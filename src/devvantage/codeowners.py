"""A repo's CODEOWNERS file: which owners each path pattern has."""

from devvantage.github import GitHub

LOCATIONS = ["CODEOWNERS", ".github/CODEOWNERS", "docs/CODEOWNERS"]


def owner_url(owner: str) -> str | None:
    """Where an owner lives on GitHub: a user or a team. Emails have no page."""
    if owner.startswith("@") and "/" in owner:
        org, team = owner[1:].split("/", 1)
        return f"https://github.com/orgs/{org}/teams/{team}"
    return f"https://github.com/{owner[1:]}" if owner.startswith("@") else None


def parse(text: str) -> list[dict]:
    """Rules in file order. Comments and rules without owners are skipped."""
    rules = []
    for line in text.splitlines():
        pattern, *owners = line.split("#")[0].split() or [""]
        if owners:
            rules.append({"pattern": pattern, "owners": owners})
    return rules


def codeowners(gh: GitHub, repo: str) -> dict | None:
    """The first CODEOWNERS file GitHub would use: its path and rules, or None."""
    for path in LOCATIONS:
        text = gh.read_file(repo, path)
        if text is not None:
            return {"path": path, "rules": parse(text)}
    return None
