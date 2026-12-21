"""Fetching and combining everything shown for a project. The views never call GitHub."""

from __future__ import annotations

from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone

from devvantage import lockfiles, rules
from devvantage.config import Config, DiscoverRule
from devvantage.eol import EndOfLife, EOLError
from devvantage.github import GitHub, GitHubError
from devvantage.models import (
    SEVERITIES,
    Alert,
    CIRun,
    Project,
    ProjectReport,
    PullRequest,
    Version,
    VersionStatus,
)

WORKERS = 8


def _when(value: str | None) -> datetime:
    if not value:
        return datetime.now(timezone.utc)
    return datetime.fromisoformat(value.replace("Z", "+00:00"))


def _days(since: datetime, now: datetime | None = None) -> int:
    return max(0, ((now or datetime.now(timezone.utc)) - since).days)


def describe_error(e: GitHubError) -> str:
    if e.status == 403 and "dependabot" in e.path:
        return "No access to Dependabot alerts (needs admin or security manager, and the security_events scope)"
    if e.status == 403:
        return "No access (403)"
    if e.status == 404:
        return "Not found, or no access (404)"
    if e.status == 401:
        return "GitHub token was refused (401)"
    return e.message


def fetch_alerts(gh: GitHub, project: Project, sla_days: dict[str, int]) -> list[Alert]:
    raw = gh.paginate(f"/repos/{project.repo}/dependabot/alerts", state="open")
    now = datetime.now(timezone.utc)
    alerts = []
    for a in raw:
        adv = a.get("security_advisory") or {}
        vuln = a.get("security_vulnerability") or {}
        dep = (a.get("dependency") or {}).get("package") or {}
        severity = str(adv.get("severity") or vuln.get("severity") or "low").lower()
        if severity == "moderate":
            severity = "medium"
        created = _when(a.get("created_at"))
        alerts.append(
            Alert(
                severity=severity if severity in SEVERITIES else "low",
                package=dep.get("name") or "?",
                ecosystem=dep.get("ecosystem") or "",
                advisory=adv.get("ghsa_id") or adv.get("cve_id") or "",
                summary=adv.get("summary") or "",
                url=a.get("html_url") or "",
                created_at=created,
                days_open=_days(created, now),
                sla_days=sla_days.get(severity),
            )
        )
    order = {s: i for i, s in enumerate(SEVERITIES)}
    alerts.sort(key=lambda x: (order[x.severity], -x.days_open))
    return alerts


def _reader(gh: GitHub, repo: str) -> Callable[[str], str | None]:
    """Read files, skipping root-level names that the root listing shows are missing."""
    root = set(gh.list_dir(repo, ""))

    def read(path: str) -> str | None:
        if "/" not in path and path not in root:
            return None
        return gh.read_file(repo, path)

    read.root_names = sorted(root)  # type: ignore[attr-defined]
    return read


def fetch_versions(gh: GitHub, project: Project, config: Config, eol: EndOfLife | None = None) -> list[VersionStatus]:
    read = _reader(gh, project.repo)
    found: list[tuple[Version, str | None]] = []

    for name, candidates in (
        ("python", lockfiles.python_candidates(read)),
        ("node", lockfiles.node_candidates(read)),
    ):
        version, note = lockfiles.pick_runtime(name, candidates)
        if version:
            found.append((version, note))

    paths = list(project.lockfiles)
    if not paths and config.lockfiles_default == "auto":
        paths = lockfiles.detect_lockfiles(read.root_names)  # type: ignore[attr-defined]
    packages = lockfiles.read_packages(read, paths)
    for name in config.watch_pypi:
        if v := packages.get(lockfiles.normalise(name)):
            found.append((v, None))

    return [status(v, config.minimums.get(v.name), note, config, eol) for v, note in found]


def status(
    version: Version,
    minimum: str | None,
    note: str | None = None,
    config: Config | None = None,
    eol: EndOfLife | None = None,
) -> VersionStatus:
    """Compare a version with the team minimum and, when there's a client and a product, endoflife.date."""
    cycle, error = None, None
    product = config.eol_products.get(version.name.lower()) if (config and eol) else None
    if product and eol:
        try:
            cycle = eol.lookup(product, version.value)
        except EOLError as e:
            error = str(e)
    return rules.evaluate(version, minimum, note, cycle, today=eol.today() if eol else None, eol_error=error)


def fetch_pulls(gh: GitHub, project: Project) -> list[PullRequest]:
    raw = gh.paginate(f"/repos/{project.repo}/pulls", limit=200, state="open")
    now = datetime.now(timezone.utc)
    out = []
    for p in raw:
        created = _when(p.get("created_at"))
        out.append(
            PullRequest(
                number=p["number"],
                title=p.get("title") or "",
                author=(p.get("user") or {}).get("login") or "?",
                url=p.get("html_url") or "",
                created_at=created,
                days_open=_days(created, now),
                draft=bool(p.get("draft")),
            )
        )
    return out


def fetch_ci(gh: GitHub, project: Project, branch: str) -> CIRun | None:
    data = gh.json(f"/repos/{project.repo}/actions/runs", branch=branch, per_page=1)
    runs = (data or {}).get("workflow_runs") or []
    if not runs:
        return None
    r = runs[0]
    return CIRun(
        name=r.get("name") or "",
        status=r.get("status") or "",
        conclusion=r.get("conclusion"),
        url=r.get("html_url") or "",
        branch=branch,
        created_at=_when(r.get("created_at")),
    )


def build_report(
    gh: GitHub, config: Config, project: Project, detail: bool = False, eol: EndOfLife | None = None
) -> ProjectReport:
    report = ProjectReport(project=project)
    try:
        report.alerts = fetch_alerts(gh, project, config.sla_days)
    except GitHubError as e:
        report.alerts_error = describe_error(e)
    try:
        report.versions = fetch_versions(gh, project, config, eol)
    except GitHubError as e:
        report.versions_error = describe_error(e)
    if detail:
        try:
            info = gh.json(f"/repos/{project.repo}")
            report.default_branch = info.get("default_branch") or "main"
            report.pulls = fetch_pulls(gh, project)
            report.ci = fetch_ci(gh, project, report.default_branch)
        except GitHubError:
            pass
    return report


def _rule_repos(gh: GitHub, rule: DiscoverRule) -> list[dict]:
    if rule.user:
        try:
            me = (gh.json("/user") or {}).get("login", "")
        except GitHubError:
            me = ""
        if me.lower() == rule.user.lower():
            # Your own account: include private repos too.
            return gh.paginate("/user/repos", affiliation="owner", visibility="all")
        return gh.paginate(f"/users/{rule.user}/repos", type="owner")
    if rule.team:
        return gh.paginate(f"/orgs/{rule.org}/teams/{rule.team}/repos")
    return gh.paginate(f"/orgs/{rule.org}/repos", type="all")


def discover(gh: GitHub, config: Config) -> tuple[list[Project], list[str]]:
    """All projects to show: discovered repos, with any matching projects entry adding detail.

    Returns (projects, errors). Projects listed in config always appear, even without discovery.
    """
    by_repo = {p.repo.lower(): p for p in config.projects}
    found: dict[str, str] = {}  # lowercased full name -> full name
    errors: list[str] = []
    for rule in config.discover:
        try:
            repos = _rule_repos(gh, rule)
        except GitHubError as e:
            errors.append(f"Could not list repos for {rule.label}: {describe_error(e)}")
            continue
        for r in repos:
            full = r.get("full_name") or ""
            if not full or full.lower() in found:
                continue
            if r.get("archived") and not config.include_archived:
                continue
            if r.get("fork") and not config.include_forks:
                continue
            if rule.topics and not set(rule.topics) & {t.lower() for t in r.get("topics") or ()}:
                continue
            if full.lower() in config.exclude or full.split("/", 1)[1].lower() in config.exclude:
                continue
            found[full.lower()] = full

    projects = list(config.projects)
    short_names = [f.split("/", 1)[1].lower() for f in found.values()]
    taken = {p.name for p in projects}
    for key, full in sorted(found.items()):
        if key in by_repo:
            continue
        short = full.split("/", 1)[1]
        name = short if short_names.count(short.lower()) == 1 and short not in taken else full
        taken.add(name)
        projects.append(Project(name=name, repo=full))
    return projects, errors


def build_home(
    gh: GitHub, config: Config, projects: list[Project] | None = None, eol: EndOfLife | None = None
) -> list[ProjectReport]:
    if projects is None:
        projects = list(config.projects)
    with ThreadPoolExecutor(max_workers=WORKERS) as pool:
        reports = list(pool.map(lambda p: build_report(gh, config, p, eol=eol), projects))
    reports.sort(key=lambda r: r.urgency, reverse=True)
    return reports
