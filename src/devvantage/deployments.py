"""The latest deployment of each environment, from GitHub's Deployments API."""

from datetime import UTC, date, datetime
from typing import Any

from devvantage.config import ConfigError, Project
from devvantage.eol import day
from devvantage.github import GitHub


def latest(
    gh: GitHub, repo: str, urls: dict[str, str] | None = None, today: date | None = None
) -> list[dict[str, Any]]:
    """One deployment per environment: its date, days ago, ref, and a link to its commit.

    `urls` maps an environment name to the address you gave for it in the config.
    If it is not empty, only those environments are listed, in config order, and one
    with no deployment has no date. Otherwise every environment is listed, newest first.
    """
    today = today or datetime.now(UTC).date()
    newest: dict[str, dict[str, Any]] = {}
    for d in gh.get(f"/repos/{repo}/deployments", per_page=100):
        if not urls or d["environment"] in urls:
            newest.setdefault(d["environment"], d)  # GitHub lists newest first
    names = list(
        urls or sorted(newest, key=lambda e: newest[e]["created_at"], reverse=True)
    )
    return [
        card(repo, env, (urls or {}).get(env), newest.get(env), today) for env in names
    ]


def card(
    repo: str, env: str, site: str | None, d: dict[str, Any] | None, today: date
) -> dict[str, Any]:
    """What one environment's card shows. `d` is None if it was never deployed.

    `ref` is short for display (`main`, `v1.2.0`); `full_ref` is for the tooltip.
    """
    if d is None:
        return {"environment": env, "site": site, "date": None}
    deployed = date.fromisoformat(d["created_at"][:10])
    days = (today - deployed).days
    return {
        "environment": env,
        "site": site,
        "ref": d["ref"].removeprefix("refs/heads/").removeprefix("refs/tags/"),
        "full_ref": d["ref"],
        "date": day(deployed),
        "ago": "today" if days < 1 else f"{days} day{'s' if days > 1 else ''} ago",
        "url": f"https://github.com/{repo}/commit/{d['sha']}",
    }


def environment_urls(project: Project) -> dict[str, str]:
    """A project's `environments:` (name -> web address), checked to be http(s) links."""
    urls = {str(k): str(v) for k, v in (project.get("environments") or {}).items()}
    for name, url in urls.items():
        if not url.startswith(("https://", "http://")):
            msg = f"`environments` entry {name} should start with http(s)://"
            raise ConfigError(msg)
    return urls
