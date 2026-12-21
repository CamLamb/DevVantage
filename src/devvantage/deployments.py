"""The latest deployment of each environment, from GitHub's Deployments API."""

from datetime import date
from typing import Any

from devvantage.config import ConfigError, Project
from devvantage.eol import day
from devvantage.github import GitHub


def latest(
    gh: GitHub, repo: str, urls: dict[str, str] | None = None
) -> list[dict[str, Any]]:
    """One deployment per environment, newest first: its date, ref, and a link to its commit.

    `urls` maps an environment name to the address you gave for it in the config.
    If it is not empty, only those environments are listed.
    """
    newest: dict[str, dict[str, Any]] = {}
    for d in gh.get(f"/repos/{repo}/deployments", per_page=100):
        if not urls or d["environment"] in urls:
            newest.setdefault(d["environment"], d)  # GitHub lists newest first
    return [
        {
            "environment": env,
            "site": (urls or {}).get(env),
            "ref": d["ref"],
            "date": day(date.fromisoformat(d["created_at"][:10])),
            "url": f"https://github.com/{repo}/commit/{d['sha']}",
        }
        for env, d in sorted(
            newest.items(), key=lambda e: e[1]["created_at"], reverse=True
        )
    ]


def environment_urls(project: Project) -> dict[str, str]:
    """A project's `environments:` (name -> web address), checked to be http(s) links."""
    urls = {str(k): str(v) for k, v in (project.get("environments") or {}).items()}
    for name, url in urls.items():
        if not url.startswith(("https://", "http://")):
            msg = f"`environments` entry {name} should start with http(s)://"
            raise ConfigError(msg)
    return urls
