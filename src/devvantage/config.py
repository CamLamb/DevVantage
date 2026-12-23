"""Reading devvantage.yaml and finding the repos it describes."""

from pathlib import Path
from typing import Any

import yaml

from devvantage.github import GitHub, GitHubError

Project = dict[str, Any]
SECTIONS: dict[str, type] = {
    "discover": list,
    "projects": list,
    "exclude": list,
    "watch": list,
    "minimums": dict,
    "hide": list,
    "groups": dict,
    "links": dict,
    "team_links": dict,
    "vars": dict,
}


# Feature names a `hide:` list may hold. Other code refers to them by these constants.
RELEASE, CODE, SECRETS = "release", "code", "secrets"
PULLS, CODEOWNERS, CI, DEPLOYMENTS = "pulls", "codeowners", "ci", "deployments"
PYTHON = "python"
HIDEABLE = {RELEASE, CODE, SECRETS, PULLS, CODEOWNERS, CI, DEPLOYMENTS}


class ConfigError(Exception):
    """A problem with devvantage.yaml, shown on the Setup page."""


def load(path: str) -> dict[str, Any]:
    """Read the config, fresh on every call so edits show on refresh."""
    try:
        data = yaml.safe_load(Path(path).read_text()) or {}
    except FileNotFoundError:
        msg = f"No config file at {path}"
        raise ConfigError(msg) from None
    except yaml.YAMLError as e:
        msg = f"{path} is not valid YAML: {e}"
        raise ConfigError(msg) from None
    if not isinstance(data, dict):
        msg = f"{path} should be a mapping"
        raise ConfigError(msg)
    for key, kind in SECTIONS.items():
        data.setdefault(key, kind())
        if not isinstance(data[key], kind):
            msg = f"`{key}` should be a {kind.__name__}"
            raise ConfigError(msg)
    data["groups"], data["group_hide"], data["group_links"] = split_groups(data)
    for p in data["projects"]:
        if isinstance(p, dict) and "hide" in p:
            check_hide(p["hide"], f"projects `{p.get('repo')}` hide", data)
    check_hide(data["hide"], "hide", data)
    return data


def split_groups(data: dict[str, Any]) -> tuple[dict, dict, dict]:
    """Each group is a list of repos, or a mapping with `repos:`, `hide:` and `links:`."""
    repos, hide, links = {}, {}, {}
    for name, group in data["groups"].items():
        mapping = group if isinstance(group, dict) else {"repos": group}
        found, hidden_names = mapping.get("repos", []), mapping.get("hide", [])
        if not isinstance(found, list):
            msg = f"Group `{name}` should be a list of repo names"
            raise ConfigError(msg)
        if not isinstance(mapping.get("links", {}), dict):
            msg = f"Group `{name}` `links` should be groups of label: url pairs"
            raise ConfigError(msg)
        check_hide(hidden_names, f"groups `{name}` hide", data)
        repos[name], hide[name] = found, hidden_names
        links[name] = mapping.get("links", {})
    return repos, hide, links


def check_hide(names: list, key: str, config: dict[str, Any]) -> None:
    """Every name must be a feature, `python` or a `watch` package."""
    if not isinstance(names, list):
        msg = f"`{key}` should be a list"
        raise ConfigError(msg)
    allowed = HIDEABLE | {PYTHON, *map(str, config["watch"])}
    for name in names:
        if name not in allowed:
            msg = f"`{key}` has an unknown feature `{name}`. Use one of: {', '.join(sorted(allowed))}"
            raise ConfigError(msg)


def group_of(groups: dict[str, list], project: Project) -> str | None:
    """The first group that lists this project, by short name or owner/name."""
    keys = {project["name"].lower(), project["repo"].lower()}
    for name, repos in groups.items():
        if keys & {str(r).lower() for r in repos}:
            return name
    return None


def hidden(config: dict[str, Any], project: Project) -> set[str]:
    """The features to hide for one project: top level, its group and its own entry."""
    group = group_of(config["groups"], project)
    return {
        *config["hide"],
        *config["group_hide"].get(group, []),
        *project.get("hide", []),
    }


def rule_path(rule: dict[str, str], me: str) -> str:
    if rule.get("user", "").lower() == me.lower():
        return "/user/repos"  # your own account, so private repos are included
    if "user" in rule:
        return f"/users/{rule['user']}/repos"
    if "team" in rule:
        return f"/orgs/{rule['org']}/teams/{rule['team']}/repos"
    return f"/orgs/{rule['org']}/repos"


def discovered(gh: GitHub, rule: Any, exclude: list[str]) -> list[Project]:
    """The repos one `discover` rule finds, minus archived repos, forks and `exclude`."""
    if not isinstance(rule, dict) or not ({"org", "user"} & rule.keys()):
        msg = "Each `discover` entry needs an org (and optional team) or a user"
        raise ConfigError(msg)
    path = rule_path(rule, gh.get("/user")["login"])
    extra = {"affiliation": "owner"} if path == "/user/repos" else {}
    topics = set(rule.get("topics", []))
    return [
        {"repo": r["full_name"]}
        for r in gh.get(path, per_page=100, **extra)
        if not (r.get("archived") or r.get("fork") or r["name"] in exclude)
        and (not topics or topics & set(r.get("topics", [])))
    ]


def projects(gh: GitHub, config: dict[str, Any]) -> tuple[list[Project], list[str]]:
    """Every repo to show: those `discover` finds, plus any in `projects`.

    Returns (projects, errors). Each project has at least a name and a repo.
    """
    found: dict[str, Project] = {}
    errors: list[str] = []
    for rule in config["discover"]:
        try:
            repos = discovered(gh, rule, config["exclude"])
        except GitHubError as e:
            errors.append(f"Couldn't list repos for {rule}: {e}")
            continue
        found.update({p["repo"].lower(): p for p in repos})
    for p in config["projects"]:
        if not isinstance(p, dict) or "/" not in str(p.get("repo", "")):
            msg = "Each `projects` entry needs `repo: owner/name`"
            raise ConfigError(msg)
        found[p["repo"].lower()] = {**found.get(p["repo"].lower(), {}), **p}
    for p in found.values():
        p["owner"], repo_name = p["repo"].split("/")
        p.setdefault("name", repo_name)
    return sorted(found.values(), key=lambda p: p["name"].lower()), errors
