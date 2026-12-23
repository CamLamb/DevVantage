"""Open code-scanning and secret-scanning alert counts for one repo."""

from devvantage.github import GitHub, GitHubError

KINDS = {"code": "code-scanning", "secrets": "secret-scanning"}


def scanning(gh: GitHub, repo: str, hide: set[str]) -> dict[str, int | None]:
    """Open alerts per kind, skipping hidden kinds. None means unavailable (no access, or not turned on), never zero."""
    out: dict[str, int | None] = {}
    for kind, api in KINDS.items():
        if kind in hide:
            continue
        try:
            out[kind] = len(
                gh.get(f"/repos/{repo}/{api}/alerts", state="open", per_page=100)
            )
        except GitHubError:
            out[kind] = None
    return out
