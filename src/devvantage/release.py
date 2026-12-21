"""How long since a repo's latest release, and how many commits have landed since."""

from datetime import UTC, datetime
from typing import Any

from devvantage.github import GitHub, GitHubError

# Commits since the latest release: up to and including N is that colour, more is red.
AHEAD_LEVELS = ((0, "green"), (5, "amber"), (20, "orange"))


def freshness(gh: GitHub, repo: str) -> dict[str, Any] | None:
    """Latest release with days since and commits ahead of it. None if no release."""
    try:
        latest = gh.get(f"/repos/{repo}/releases/latest")
        tag = latest["tag_name"]
        ahead = gh.get(f"/repos/{repo}/compare/{tag}...HEAD")["ahead_by"]
    except GitHubError as e:
        return None if e.status == 404 else {"error": str(e)}
    published = datetime.fromisoformat(latest["published_at"])
    return {
        "tag": tag,
        "url": latest["html_url"],
        "days": (datetime.now(UTC) - published).days,
        "ahead": ahead,
        "level": next((c for n, c in AHEAD_LEVELS if ahead <= n), "red"),
        "compare_url": f"https://github.com/{repo}/compare/{tag}...HEAD",
    }
