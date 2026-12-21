"""The latest deployment of each environment, from GitHub's Deployments API."""

from typing import Any

from devvantage.github import GitHub


def latest(gh: GitHub, repo: str) -> list[dict[str, Any]]:
    """One deployment per environment, newest first: its date, ref, and a link to its commit."""
    newest: dict[str, dict[str, Any]] = {}
    for d in gh.get(f"/repos/{repo}/deployments", per_page=100):
        newest.setdefault(d["environment"], d)  # GitHub lists newest first
    return [
        {
            "environment": env,
            "ref": d["ref"],
            "date": d["created_at"][:10],
            "url": f"https://github.com/{repo}/commit/{d['sha']}",
        }
        for env, d in sorted(
            newest.items(), key=lambda e: e[1]["created_at"], reverse=True
        )
    ]
