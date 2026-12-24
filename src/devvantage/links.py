"""Links to other tools (Datadog, docs, a wiki) built from URL templates in the config."""

from collections.abc import Callable
from typing import Any
from urllib.parse import quote

from devvantage.config import ConfigError, Project

UNREAD = quote("\0")  # {sha} filled in when the latest commit couldn't be read


def fill(label: str, template: Any, values: dict[str, str]) -> dict[str, str]:
    """One {label, url}, with {repo}, {owner}, {name} and any variable filled in."""
    try:
        url = str(template).format_map(values)
    except (KeyError, IndexError, ValueError):
        msg = f"`links` entry {label}: use only {{repo}}, {{owner}}, {{name}} or a variable defined for this project in `vars`"
        raise ConfigError(msg) from None
    if not url.startswith(("https://", "http://")):
        msg = f"`links` entry {label} should start with https://"
        raise ConfigError(msg)
    return {"label": str(label), "url": url}


def split(label: str, value: Any) -> tuple[Any, bool]:
    """A link's URL template and whether it is a header pill: `url` or `{url:, pill: true}`."""
    if not isinstance(value, dict):
        return value, False
    if "url" not in value:
        msg = f"`links` entry {label} needs a `url`"
        raise ConfigError(msg)
    return value["url"], bool(value.get("pill"))


def grouped(
    groups: dict[str, Any], values: dict[str, str]
) -> tuple[list[dict[str, Any]], list[dict[str, str]]]:
    """Links card as [{group, links}] and header pills as [{label, url}], placeholders filled from values."""
    safe = {key: quote(value, safe="/") for key, value in values.items()}
    card, pills = [], []
    for group, entries in groups.items():
        if not isinstance(entries, dict):
            msg = f"`links` entry {group} should list label: url pairs"
            raise ConfigError(msg)
        found = []
        for label, value in entries.items():
            template, pill = split(label, value)
            link = fill(label, template, safe)
            if UNREAD not in link["url"]:  # needs a {sha} we couldn't read
                (pills if pill else found).append(link)
        if found:
            card.append({"group": str(group), "links": found})
    return card, pills


def merged(shared: dict[str, Any], own: Any) -> dict[str, Any]:
    """The shared groups plus a project's own; a group in both holds both sets of links."""
    if not isinstance(own, dict):
        msg = "A project's `links` should be groups of label: url pairs"
        raise ConfigError(msg)
    both = {**shared, **own}
    for group in shared.keys() & own.keys():
        if isinstance(shared[group], dict) and isinstance(own[group], dict):
            both[group] = {**shared[group], **own[group]}
    return both


def variables(
    project: Project, shared: dict[str, Any], values: dict[str, str]
) -> dict[str, str]:
    """Each `vars` entry filled in, in order, so it can use the ones above it; a project's own value wins over the shared fallback."""
    own = project.get("vars", {})
    if not isinstance(own, dict):
        msg = "A project's `vars` should be name: value pairs"
        raise ConfigError(msg)
    filled = dict(values)
    for key, value in {**shared, **own}.items():
        try:
            filled[key] = str(value).format_map(filled)
        except (KeyError, IndexError, ValueError):
            msg = f'`vars` entry {key}: use only {{repo}}, {{owner}}, {{name}} or a variable defined above it (quote the value: "{{name}}")'
            raise ConfigError(msg) from None
    return {key: filled[key] for key in {**shared, **own}}


def links(
    groups: dict[str, Any],
    project: Project,
    shared_vars: dict[str, Any],
    group_links: dict[str, Any] | None = None,
    latest_sha: Callable[[], str | None] = lambda: None,
) -> tuple[list[dict[str, Any]], list[dict[str, str]]]:
    """The Project page's Links card as [{group, links}] and its header pills as [{label, url}].

    The project's group (`group_links`) and the project itself can add `links:`,
    in the same format, to the shared ones. A later layer wins if a label repeats.
    `vars` add placeholders: shared defaults, which a project can override
    (even `sha`). `{sha}` is the default branch's latest commit, fetched by
    `latest_sha` only if a link or var uses it; links that use it are left out
    when it can't be read.
    """
    values = {
        "repo": project["repo"],
        "owner": project["owner"],
        "name": project["repo"].split("/")[1],
    }
    layers = merged(merged(groups, group_links or {}), project.get("links", {}))
    if "{sha}" in str((layers, shared_vars, project.get("vars"))):
        values["sha"] = latest_sha() or "\0"
    values |= variables(project, shared_vars, values)
    return grouped(layers, values)


def team_links(groups: dict[str, Any]) -> list[dict[str, Any]]:
    """The Home page's Links card: the same groups, but fixed URLs with no placeholders."""
    return grouped(groups, {})[0]
