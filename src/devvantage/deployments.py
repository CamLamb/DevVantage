"""The latest deployment of each environment, from GitHub's Deployments API."""

from typing import Any

from devvantage.github import GitHub


def latest(
    gh: GitHub, repo: str, urls: dict[str, str] | None = None
) -> list[dict[str, Any]]:
    """One deployment per environment, newest first: its date, ref, and a link to its commit.

    `urls` maps an environment name to the address you gave for it in the config.
    """
    newest: dict[str, dict[str, Any]] = {}
    for d in gh.get(f"/repos/{repo}/deployments", per_page=100):
        newest.setdefault(d["environment"], d)  # GitHub lists newest first
    return [
        {
            "environment": env,
            "site": site(urls, env),
            "ref": d["ref"],
            "date": d["created_at"][:10],
            "url": f"https://github.com/{repo}/commit/{d['sha']}",
        }
        for env, d in sorted(
            newest.items(), key=lambda e: e[1]["created_at"], reverse=True
        )
    ]


def site(urls: dict[str, str] | None, environment: str) -> str | None:
    """The configured web address of an environment, if it is an http(s) link."""
    url = str((urls or {}).get(environment, ""))
    return url if url.startswith(("https://", "http://")) else None
