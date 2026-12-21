"""Links to other tools (Datadog, docs, a wiki) built from URL templates in the config."""

from typing import Any
from urllib.parse import quote

from devvantage.config import ConfigError, Project


def fill(
    label: str, template: Any, values: dict[str, str], key: str = "links"
) -> dict[str, str]:
    """One {label, url}, with {repo}, {owner} and {name} filled in."""
    try:
        url = str(template).format_map(values)
    except (KeyError, IndexError, ValueError):
        msg = f"`{key}` entry {label}: use only {{repo}}, {{owner}} and {{name}}"
        raise ConfigError(msg) from None
    if not url.startswith(("https://", "http://")):
        msg = f"`{key}` entry {label} should start with https://"
        raise ConfigError(msg)
    return {"label": str(label), "url": url}


def url_values(project: Project) -> dict[str, str]:
    """The URL-encoded {repo}, {owner} and {name} for a project."""
    values = {
        "repo": project["repo"],
        "owner": project["owner"],
        "name": project["repo"].split("/")[1],
    }
    return {key: quote(value, safe="/") for key, value in values.items()}


def pills(templates: dict[str, Any], project: Project) -> list[dict[str, str]]:
    """The chips beside the Project title as [{label, url}], one per `pills` entry."""
    safe = url_values(project)
    return [fill(label, url, safe, "pills") for label, url in templates.items()]


def links(groups: dict[str, Any], project: Project) -> list[dict[str, Any]]:
    """The Project page's links as [{group, links: [{label, url}]}], one group per config key."""
    safe = url_values(project)
    out = []
    for group, entries in groups.items():
        if not isinstance(entries, dict):
            msg = f"`links` entry {group} should list label: url pairs"
            raise ConfigError(msg)
        found = [fill(label, url, safe) for label, url in entries.items()]
        out.append({"group": str(group), "links": found})
    return out
