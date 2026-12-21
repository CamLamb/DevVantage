"""Plain data types shared by the core, the views and plugins."""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import datetime
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from devvantage.eol import Cycle


@dataclass(frozen=True)
class Link:
    name: str
    url: str


@dataclass(frozen=True)
class Project:
    name: str
    repo: str  # "owner/name"
    deploy_repo: str | None = None
    datadog_service: str | None = None
    lockfiles: tuple[str, ...] = ()
    environments: tuple[Link, ...] = ()
    links: tuple[Link, ...] = ()

    @property
    def owner(self) -> str:
        return self.repo.split("/", 1)[0]

    @property
    def short_repo(self) -> str:
        return self.repo.split("/", 1)[1]


@dataclass(frozen=True)
class Version:
    """One version a project is running, and where it was read from."""

    name: str
    value: str
    source: str


@dataclass(frozen=True)
class Deploy:
    environment: str
    at: datetime
    url: str | None = None
    ref: str | None = None


@dataclass
class Alert:
    severity: str
    package: str
    ecosystem: str
    advisory: str
    summary: str
    url: str
    created_at: datetime
    days_open: int
    sla_days: int | None

    @property
    def over_sla(self) -> bool:
        return self.sla_days is not None and self.days_open > self.sla_days


@dataclass
class PullRequest:
    number: int
    title: str
    author: str
    url: str
    created_at: datetime
    days_open: int
    draft: bool


@dataclass
class CIRun:
    name: str
    status: str
    conclusion: str | None
    url: str
    branch: str
    created_at: datetime


LEVELS = ("bad", "warn", "note", "ok", "unknown")  # strictest first


@dataclass
class VersionStatus:
    """A Version compared against the team's minimum and its end-of-life dates.

    level is the strictest rule that applied, label names that rule, and reason says why
    (it becomes the tooltip). cycle is the endoflife.date release cycle, when one was found.
    """

    version: Version
    minimum: str | None
    level: str  # "bad" (red) | "warn" (amber) | "note" (subtle) | "ok" | "unknown"
    reason: str
    label: str = ""
    cycle: Cycle | None = None
    eol_error: str | None = None


SEVERITIES = ("critical", "high", "medium", "low")


@dataclass
class ProjectReport:
    project: Project
    alerts: list[Alert] = field(default_factory=list)
    alerts_error: str | None = None
    versions: list[VersionStatus] = field(default_factory=list)
    versions_error: str | None = None
    pulls: list[PullRequest] | None = None
    ci: CIRun | None = None
    default_branch: str | None = None

    def count(self, severity: str) -> int:
        return sum(1 for a in self.alerts if a.severity == severity)

    @property
    def below_minimum(self) -> int:
        """Versions shown red: below the team minimum or past end of life."""
        return sum(1 for v in self.versions if v.level == "bad")

    @property
    def urgency(self) -> tuple[int, ...]:
        """Sort key: most urgent first when sorted descending."""
        return (
            self.count("critical"),
            self.count("high"),
            self.below_minimum,
            self.count("medium"),
            self.count("low"),
        )


_NUM = re.compile(r"\d+")


def version_tuple(value: str) -> tuple[int, ...]:
    """Turn '3.12.4', 'v24', 'python:3.12-slim' into comparable integers."""
    m = re.search(r"\d+(?:\.\d+)*", value)
    if not m:
        return ()
    return tuple(int(n) for n in _NUM.findall(m.group(0)))


def below(value: str, minimum: str) -> bool:
    """True when value is older than minimum, comparing only as many parts as minimum has."""
    have, need = version_tuple(value), version_tuple(minimum)
    if not have or not need:
        return False
    have = (have + (0,) * len(need))[: len(need)]
    return have < need
