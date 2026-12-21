# Copyright 2026 Cameron Lamb. MIT licence, see LICENSE.
"""Reading devvantage.yaml and finding the repos it describes."""

from pathlib import Path
from typing import Any

import yaml

from devvantage.github import GitHub, GitHubError

Project = dict[str, Any]
SECTIONS: dict[str, type] = {"discover": list, "projects": list, "exclude": list}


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
    return data


def _rule_path(rule: dict[str, str], me: str) -> str:
    if rule.get("user", "").lower() == me.lower():
        return "/user/repos"  # your own account, so private repos are included
    if "user" in rule:
        return f"/users/{rule['user']}/repos"
    if "team" in rule:
        return f"/orgs/{rule['org']}/teams/{rule['team']}/repos"
    return f"/orgs/{rule['org']}/repos"


def projects(gh: GitHub, config: dict[str, Any]) -> tuple[list[Project], list[str]]:
    """Every repo to show: those `discover` finds, plus any in `projects`.

    Returns (projects, errors). Each project has at least a name and a repo.
    """
    found: dict[str, Project] = {}
    errors: list[str] = []
    for rule in config["discover"]:
        if not isinstance(rule, dict) or not ({"org", "user"} & rule.keys()):
            msg = "Each `discover` entry needs an org (and optional team) or a user"
            raise ConfigError(msg)
        try:
            path = _rule_path(rule, gh.get("/user")["login"])
            extra = {"affiliation": "owner"} if path == "/user/repos" else {}
            repos = gh.get(path, per_page=100, **extra)
        except GitHubError as e:
            errors.append(f"Couldn't list repos for {rule}: {e}")
            continue
        topics = set(rule.get("topics", []))
        for r in repos:
            skip = r.get("archived") or r.get("fork") or r["name"] in config["exclude"]
            if not skip and (not topics or topics & set(r.get("topics", []))):
                found[r["full_name"].lower()] = {"repo": r["full_name"]}
    for p in config["projects"]:
        if not isinstance(p, dict) or "/" not in str(p.get("repo", "")):
            msg = "Each `projects` entry needs `repo: owner/name`"
            raise ConfigError(msg)
        found[p["repo"].lower()] = {**found.get(p["repo"].lower(), {}), **p}
    for p in found.values():
        p.setdefault("name", p["repo"].split("/")[1])
    return sorted(found.values(), key=lambda p: p["name"].lower()), errors
