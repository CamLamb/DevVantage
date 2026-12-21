"""What each page shows, worked out from GitHub's responses."""

from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime
from typing import Any

from devvantage.config import Project
from devvantage.github import GitHub, GitHubError

Row = dict[str, Any]

SEVERITIES = ["critical", "high", "medium", "low"]


def alerts(gh: GitHub, repo: str, sla_days: dict[str, int]) -> list[dict[str, Any]]:
    """Open Dependabot alerts, most severe and oldest first, with days open and SLA."""
    now, out = datetime.now(UTC), []
    for a in gh.get(f"/repos/{repo}/dependabot/alerts", state="open", per_page=100):
        sev = a["security_advisory"]["severity"].replace("moderate", "medium")
        days = (now - datetime.fromisoformat(a["created_at"])).days
        out.append({**a, "severity": sev, "days_open": days, "sla": sla_days.get(sev)})
    return sorted(out, key=lambda a: (SEVERITIES.index(a["severity"]), -a["days_open"]))


def summary(gh: GitHub, project: Project, config: dict[str, Any]) -> Row:
    """One Home row: alert counts, or why we couldn't read them."""
    row: Row = {"project": project, "counts": None, "error": None}
    try:
        found = alerts(gh, project["repo"], config.get("sla_days") or {})
        row["counts"] = {s: sum(a["severity"] == s for a in found) for s in SEVERITIES}
    except GitHubError as e:
        row["error"] = (
            "No access to Dependabot alerts" if e.status in (403, 404) else str(e)
        )
    return row


def urgency(row: Row) -> tuple[int, ...]:
    """Sort key: critical or high alerts first, then repos we couldn't read, then the rest."""
    c = row["counts"] or dict.fromkeys(SEVERITIES, 0)
    return (
        int(c["critical"] + c["high"] > 0),
        int(row["error"] is not None),
        *(c[s] for s in SEVERITIES),
    )


def home(gh: GitHub, projects: list[Project], config: dict[str, Any]) -> list[Row]:
    """All Home rows, fetched in parallel, most urgent first."""
    with ThreadPoolExecutor(max_workers=8) as pool:
        rows = list(pool.map(lambda p: summary(gh, p, config), projects))
    return sorted(rows, key=urgency, reverse=True)


def project(gh: GitHub, project: Project, config: dict[str, Any]) -> Row:
    """Everything the Project page shows. Each part fails on its own, with a reason."""
    repo = project["repo"]
    page: Row = {
        "project": project,
        "alerts": [],
        "alerts_error": None,
        "pulls": [],
        "pulls_error": None,
        "ci": None,
    }
    try:
        page["alerts"] = alerts(gh, repo, config.get("sla_days") or {})
    except GitHubError as e:
        page["alerts_error"] = str(e)
    try:
        page["pulls"] = gh.get(f"/repos/{repo}/pulls", state="open", per_page=100)
    except GitHubError as e:
        page["pulls_error"] = str(e)
    try:
        branch = gh.get(f"/repos/{repo}")["default_branch"]
        runs = gh.get(f"/repos/{repo}/actions/runs", branch=branch, per_page=1)[
            "workflow_runs"
        ]
        page["ci"] = {"branch": branch, "run": runs[0] if runs else None}
    except GitHubError as e:
        page["ci_error"] = str(e)
    return page
