"""Loading devvantage.yaml. The file is re-read whenever it changes, so edits show without a restart."""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import yaml

from devvantage.models import SEVERITIES, Link, Project

DEFAULT_PATH = "devvantage.yaml"


class ConfigError(Exception):
    pass


@dataclass(frozen=True)
class DiscoverRule:
    """Find repos from GitHub instead of listing them: a whole org, an org's team, or a user."""

    org: str | None = None
    team: str | None = None
    user: str | None = None
    topics: tuple[str, ...] = ()

    @property
    def label(self) -> str:
        if self.user:
            base = f"user {self.user}"
        elif self.team:
            base = f"team {self.org}/{self.team}"
        else:
            base = f"org {self.org}"
        return base + (f" with topic {', '.join(self.topics)}" if self.topics else "")


@dataclass
class Config:
    path: Path
    org: str | None = None
    watch_pypi: tuple[str, ...] = ()
    watch_npm: tuple[str, ...] = ()
    minimums: dict[str, str] = field(default_factory=dict)
    sla_days: dict[str, int] = field(default_factory=dict)
    link_templates: dict[str, str] = field(default_factory=dict)
    team_links: tuple[Link, ...] = ()
    lockfiles_default: str = "auto"
    projects: tuple[Project, ...] = ()
    discover: tuple[DiscoverRule, ...] = ()
    exclude: tuple[str, ...] = ()
    include_archived: bool = False
    include_forks: bool = False
    eol_products: dict[str, str] = field(default_factory=dict)  # component name -> endoflife.date product
    security_only_amber: bool = False  # `security_only: amber` shows security-only releases amber, not as a note

    def project(self, name: str) -> Project | None:
        return next((p for p in self.projects if p.name == name), None)


def _links(raw: Any, where: str) -> tuple[Link, ...]:
    if raw is None:
        return ()
    if not isinstance(raw, list):
        raise ConfigError(f"{where} should be a list of {{name, url}}")
    out = []
    for item in raw:
        if not isinstance(item, dict) or "name" not in item or "url" not in item:
            raise ConfigError(f"each entry in {where} needs a name and a url")
        out.append(Link(str(item["name"]), str(item["url"])))
    return tuple(out)


def _full_repo(name: str, org: str | None, where: str) -> str:
    name = str(name).strip()
    if "/" in name:
        return name
    if not org:
        raise ConfigError(f"{where}: '{name}' has no owner; write owner/name or set github.org")
    return f"{org}/{name}"


def _discover(raw: Any, org: str | None) -> tuple[DiscoverRule, ...]:
    if raw is None:
        return ()
    if raw is True:
        if not org:
            raise ConfigError("discover: true needs github.org")
        raw = [{"org": org}]
    if isinstance(raw, dict):
        raw = [raw]
    if not isinstance(raw, list):
        raise ConfigError("discover should be a mapping or a list of mappings")
    rules = []
    for i, item in enumerate(raw):
        where = f"discover[{i}]"
        if not isinstance(item, dict):
            raise ConfigError(f"{where} should be a mapping such as {{org: your-org}}")
        user = item.get("user")
        rule_org = item.get("org") or (None if user else org)
        team = item.get("team")
        if user and (item.get("org") or team):
            raise ConfigError(f"{where}: use either user, or org (with an optional team)")
        if not user and not rule_org:
            raise ConfigError(f"{where} needs an org, an org and a team, or a user")
        topics = item.get("topics") or item.get("topic") or ()
        if isinstance(topics, str):
            topics = [topics]
        rules.append(
            DiscoverRule(
                org=str(rule_org) if rule_org else None,
                team=str(team) if team else None,
                user=str(user) if user else None,
                topics=tuple(str(t).lower() for t in topics),
            )
        )
    return tuple(rules)


def _eol(raw: Any) -> dict[str, str]:
    """eol: false turns end-of-life checks off; a mapping adds or changes products (false drops one)."""
    from devvantage.eol import DEFAULT_PRODUCTS

    if raw is False:
        return {}
    products = dict(DEFAULT_PRODUCTS)
    if raw is None or raw is True:
        return products
    if not isinstance(raw, dict):
        raise ConfigError("eol should be false, or a mapping of component name to endoflife.date product")
    for k, v in raw.items():
        name = str(k).lower()
        if v is False or v is None:
            products.pop(name, None)
        else:
            products[name] = str(v).strip().lower()
    return products


def parse(data: Any, path: Path) -> Config:
    if data is None:
        data = {}
    if not isinstance(data, dict):
        raise ConfigError("the top level of the config should be a mapping")

    gh = data.get("github") or {}
    org = gh.get("org")
    watch = data.get("watch") or {}
    minimums = {str(k).lower(): str(v) for k, v in (data.get("minimums") or {}).items()}
    sla = {}
    for k, v in (data.get("sla_days") or {}).items():
        k = str(k).lower()
        if k not in SEVERITIES:
            raise ConfigError(f"sla_days: unknown severity '{k}'")
        sla[k] = int(v)
    defaults = data.get("defaults") or {}

    projects = []
    seen = set()
    for i, raw in enumerate(data.get("projects") or []):
        where = f"projects[{i}]"
        if not isinstance(raw, dict) or "repo" not in raw:
            raise ConfigError(f"{where} needs at least a repo")
        name = str(raw.get("name") or raw["repo"]).strip()
        if name in seen:
            raise ConfigError(f"{where}: project name '{name}' is used twice")
        seen.add(name)
        lockfiles = []
        for lf in raw.get("lockfiles") or []:
            lockfiles.append(str(lf["path"] if isinstance(lf, dict) else lf))
        deploy_repo = raw.get("deploy_repo")
        projects.append(
            Project(
                name=name,
                repo=_full_repo(raw["repo"], org, where),
                deploy_repo=_full_repo(deploy_repo, org, where) if deploy_repo else None,
                datadog_service=raw.get("datadog_service"),
                lockfiles=tuple(lockfiles),
                environments=_links(raw.get("environments"), f"{where}.environments"),
                links=_links(raw.get("links"), f"{where}.links"),
            )
        )

    return Config(
        path=path,
        discover=_discover(data.get("discover"), org),
        exclude=tuple(str(x).lower() for x in data.get("exclude") or ()),
        include_archived=bool(data.get("include_archived", False)),
        include_forks=bool(data.get("include_forks", False)),
        org=org,
        watch_pypi=tuple(str(x).lower() for x in watch.get("pypi") or ()),
        watch_npm=tuple(str(x) for x in watch.get("npm") or ()),
        minimums=minimums,
        sla_days=sla,
        link_templates={str(k): str(v) for k, v in (data.get("link_templates") or {}).items()},
        team_links=_links(data.get("team_links"), "team_links"),
        lockfiles_default=str(defaults.get("lockfiles", "auto")),
        projects=tuple(projects),
        eol_products=_eol(data.get("eol")),
        security_only_amber=str(data.get("security_only", "ok")).lower() == "amber",
    )


class ConfigLoader:
    """Keeps the parsed config and re-reads it when the file's mtime changes."""

    def __init__(self, path: str | os.PathLike[str] | None = None):
        self.path = Path(path or os.environ.get("DEVVANTAGE_CONFIG") or DEFAULT_PATH)
        self._mtime: float | None = None
        self._config: Config | None = None

    def load(self) -> Config:
        """Return the config, or raise ConfigError (FileNotFoundError included) with a readable message."""
        try:
            mtime = self.path.stat().st_mtime
        except FileNotFoundError:
            raise ConfigError(f"no config file at {self.path}") from None
        if self._config is None or mtime != self._mtime:
            try:
                data = yaml.safe_load(self.path.read_text(encoding="utf-8"))
            except yaml.YAMLError as e:
                raise ConfigError(f"{self.path} is not valid YAML: {e}") from None
            self._config = parse(data, self.path)
            self._mtime = mtime
        return self._config
