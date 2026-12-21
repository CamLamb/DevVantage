"""Links to other tools (Datadog, docs, a wiki) built from URL templates in the config."""

from urllib.parse import quote

from devvantage.config import ConfigError, Project


def links(templates: dict[str, str], project: Project) -> list[dict[str, str]]:
    """One {label, url} per template, with {repo}, {owner} and {name} filled in."""
    values = {
        "repo": project["repo"],
        "owner": project["owner"],
        "name": project["repo"].split("/")[1],
    }
    safe = {key: quote(value, safe="/") for key, value in values.items()}
    out = []
    for label, template in templates.items():
        try:
            url = str(template).format_map(safe)
        except (KeyError, IndexError, ValueError):
            msg = f"`links` entry {label}: use only {{repo}}, {{owner}} and {{name}}"
            raise ConfigError(msg) from None
        if not url.startswith(("https://", "http://")):
            msg = f"`links` entry {label} should start with https://"
            raise ConfigError(msg)
        out.append({"label": str(label), "url": url})
    return out
