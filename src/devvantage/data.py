"""What each page shows, worked out from GitHub's responses."""

import tomllib
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime
from typing import Any

from devvantage import deployments
from devvantage.codeowners import codeowners
from devvantage.config import (
    CI,
    CODEOWNERS,
    DEPLOYMENTS,
    PULLS,
    RELEASE,
    Project,
    group_of,
    hidden,
)
from devvantage.github import GitHub, GitHubError
from devvantage.links import links
from devvantage.release import freshness
from devvantage.scanning import scanning
from devvantage.versions import versions

SEVERITIES = ["critical", "high", "medium", "low"]
Row = dict[str, Any]


def alerts(gh: GitHub, repo: str, sla_days: dict[str, int]) -> list[dict[str, Any]]:
    """Open Dependabot alerts, most severe and oldest first, with days open and SLA."""
    now, out = datetime.now(UTC), []
    for a in gh.get(f"/repos/{repo}/dependabot/alerts", state="open", per_page=100):
        sev = a["security_advisory"]["severity"].replace("moderate", "medium")
        days = (now - datetime.fromisoformat(a["created_at"])).days
        out.append({**a, "severity": sev, "days_open": days, "sla": sla_days.get(sev)})
    return sorted(out, key=lambda a: (SEVERITIES.index(a["severity"]), -a["days_open"]))


def alerts_error(e: GitHubError) -> str:
    """Say why alerts can't be read: switched off for the repo, or we lack permission."""
    if e.status == 403 and "disabled" in e.message:
        return "Dependabot alerts are turned off for this repo"
    if e.status in (403, 404):
        return "No access to Dependabot alerts"
    return str(e)


def safe_versions(
    gh: GitHub, project: Project, config: dict[str, Any]
) -> tuple[list, str | None]:
    """Versions, or an error message. One odd repo (bad TOML, API error) mustn't break a page."""
    try:
        return versions(gh, project, config), None
    except (GitHubError, tomllib.TOMLDecodeError, KeyError, ValueError) as e:
        return [], f"Couldn't read versions: {e}"


def summary(gh: GitHub, project: Project, config: dict[str, Any]) -> Row:
    """One Home row: alert counts and versions, or why we couldn't read them."""
    hide = hidden(config, project)
    found, versions_error = safe_versions(gh, project, config)
    row: Row = {
        "project": project,
        "hide": hide,
        "counts": None,
        "error": None,
        "versions_error": versions_error,
        "release": None if RELEASE in hide else freshness(gh, project["repo"]),
        "scanning": scanning(gh, project["repo"], hide),
    }
    row["versions"] = {v["name"]: v for v in found if v["name"] not in hide}
    row["graph"] = next((v["graph"] for v in found if v.get("graph")), "")
    try:
        found_alerts = alerts(gh, project["repo"], config.get("sla_days") or {})
        row["counts"] = {
            s: sum(a["severity"] == s for a in found_alerts) for s in SEVERITIES
        }
    except GitHubError as e:
        row["error"] = alerts_error(e)
        row["off"] = "disabled" in e.message
    return row


def urgency(row: Row) -> tuple[int, ...]:
    """Sort key (highest first): repos we could read, by severity; repos we couldn't read last."""
    c = row["counts"] or dict.fromkeys(SEVERITIES, 0)
    below = sum(v["level"] == "bad" for v in row["versions"].values())
    return (
        int(row["error"] is None),
        int(c["critical"] + c["high"] > 0),
        c["critical"],
        c["high"],
        below,
        c["medium"],
        c["low"],
    )


def home(gh: GitHub, projects: list[Project], config: dict[str, Any]) -> list[Row]:
    """All Home rows, fetched in parallel, most urgent first."""
    with ThreadPoolExecutor(max_workers=8) as pool:
        rows = list(pool.map(lambda p: summary(gh, p, config), projects))
    return sorted(rows, key=urgency, reverse=True)


def project(gh: GitHub, project: Project, config: dict[str, Any]) -> Row:
    """Everything the Project page shows. Each part fails on its own, with a reason."""
    repo = project["repo"]
    hide = hidden(config, project)
    found, versions_error = safe_versions(gh, project, config)
    in_group = config["group_links"].get(group_of(config["groups"], project), {})
    card, pills = links(
        config["links"],
        project,
        config["vars"],
        in_group,
        lambda: latest_sha(gh, repo),
    )
    urls = deployments.environment_urls(project)
    page: Row = {
        "project": project,
        "hide": hide,
        "versions": [v for v in found if v["name"] not in hide],
        "versions_error": versions_error,
        "alerts": [],
        "alerts_error": None,
        "scanning": scanning(gh, repo, hide),
        "pulls": [],
        "pulls_error": None,
        "ci": None,
        "deployments": None,
        "environments": [{"label": n, "url": u} for n, u in urls.items()],
        "release": None if RELEASE in hide else freshness(gh, repo),
        "links": card,
        "pills": pills,
        "codeowners": None,
        "codeowners_error": None,
    }
    try:
        page["alerts"] = alerts(gh, repo, config.get("sla_days") or {})
    except GitHubError as e:
        page["alerts_error"] = alerts_error(e)
        page["alerts_off"] = "disabled" in e.message
    if PULLS not in hide:
        try:
            page["pulls"] = gh.get(f"/repos/{repo}/pulls", state="open", per_page=100)
        except GitHubError as e:
            page["pulls_error"] = str(e)
    if config.get("deployments") and DEPLOYMENTS not in hide:
        try:
            page["deployments"] = deployments.latest(gh, repo, urls)
        except GitHubError as e:
            page["deployments_error"] = str(e)
    if CODEOWNERS not in hide:
        try:
            page["codeowners"] = codeowners(gh, repo)
        except GitHubError as e:
            page["codeowners_error"] = str(e)
    if CI not in hide:
        page.update(ci_run(gh, repo))
    return page


def latest_sha(gh: GitHub, repo: str) -> str | None:
    """The full sha of the default branch's latest commit, or None if we can't read it."""
    try:
        return gh.get(f"/repos/{repo}/commits/HEAD")["sha"]
    except (GitHubError, KeyError, TypeError):
        return None


def ci_run(gh: GitHub, repo: str) -> Row:
    """The latest CI run on the default branch, or why we couldn't read it."""
    try:
        branch = gh.get(f"/repos/{repo}")["default_branch"]
        runs = gh.get(f"/repos/{repo}/actions/runs", branch=branch, per_page=1)[
            "workflow_runs"
        ]
    except GitHubError as e:
        return {"ci_error": str(e)}
    return {"ci": {"branch": branch, "run": runs[0] if runs else None}}
