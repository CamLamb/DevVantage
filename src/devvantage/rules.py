"""Version status rules: one Version against the team minimum and its endoflife.date cycle.

Red (bad):     below the team minimum; past end of life.
Amber (warn):  end of life within 90 days; security fixes only; version sources disagree.
Note:          behind the latest patch in the same release cycle.

Every rule that applies is collected and the strictest wins. The tooltip names the winning
rule first and lists any others after it.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date

from devvantage.eol import Cycle
from devvantage.models import LEVELS, Version, VersionStatus, below, version_tuple

EOL_SOON_DAYS = 90

# Whether an LTS cycle past active support (e.g. Node 24, Django 5.2) is amber "Security fixes only".
# The handoff's rule says yes; set False to treat LTS maintenance as OK. Pending Cameron's call.
LTS_SECURITY_ONLY_IS_AMBER = True


@dataclass(frozen=True)
class Finding:
    level: str
    label: str
    detail: str


def _day(d: date) -> str:
    return f"{d.day} {d:%b %Y}"


def _in_days(n: int) -> str:
    return "today" if n == 0 else ("tomorrow" if n == 1 else f"in {n} days")


def eol_findings(version: Version, cycle: Cycle, today: date) -> list[Finding]:
    name = f"{version.name} {cycle.cycle}"
    out = []
    if cycle.eol_on_or_before(today):
        when = f" on {_day(cycle.eol)}" if isinstance(cycle.eol, date) else ""
        out.append(Finding("bad", "Past end of life", f"{name} reached end of life{when}"))
    elif isinstance(cycle.eol, date) and (cycle.eol - today).days <= EOL_SOON_DAYS:
        days = (cycle.eol - today).days
        out.append(Finding("warn", "End of life soon", f"{name} reaches end of life on {_day(cycle.eol)} ({_in_days(days)})"))
    elif cycle.support_ended(today) and (LTS_SECURITY_ONLY_IS_AMBER or not cycle.lts):
        since = f" since {_day(cycle.support)}" if isinstance(cycle.support, date) else ""
        until = f", until {_day(cycle.eol)}" if isinstance(cycle.eol, date) else ""
        out.append(Finding("warn", "Security fixes only", f"{name} gets security fixes only{since}{until}"))

    # Behind on patches: only when the version names a patch (3.12.4, not 3.12).
    have, base = version_tuple(version.value), version_tuple(cycle.cycle)
    if cycle.latest and len(have) > len(base):
        latest = version_tuple(cycle.latest)
        if latest and have < latest:
            out.append(Finding("note", "Patch behind", f"{version.value} is behind the latest {cycle.cycle} release, {cycle.latest}"))
    return out


def evaluate(
    version: Version,
    minimum: str | None = None,
    note: str | None = None,
    cycle: Cycle | None = None,
    today: date | None = None,
    eol_error: str | None = None,
) -> VersionStatus:
    """Apply every rule and keep the strictest. note is a sources-disagree message from the lockfile reader."""
    today = today or date.today()
    findings: list[Finding] = []
    if minimum and below(version.value, minimum):
        findings.append(Finding("bad", "Below minimum", f"Below the team minimum of {minimum}"))
    if cycle:
        findings.extend(eol_findings(version, cycle, today))
    if note:
        findings.append(Finding("warn", "Sources disagree", note))

    if findings:
        # Stable sort keeps the order above for ties: minimum before EOL, as the handoff lists them.
        findings.sort(key=lambda f: LEVELS.index(f.level))
        top, rest = findings[0], findings[1:]
        reason = f"{top.label}: {top.detail}"
        if rest:
            reason += ". Also: " + "; ".join(f"{f.label.lower()}, {f.detail}" for f in rest)
        return VersionStatus(version, minimum, top.level, reason, top.label, cycle, eol_error)

    parts = []
    if minimum:
        parts.append(f"at or above the team minimum of {minimum}")
    if cycle:
        if isinstance(cycle.eol, date):
            parts.append(f"{version.name} {cycle.cycle} is supported until {_day(cycle.eol)}")
        else:
            parts.append(f"{version.name} {cycle.cycle} has no end-of-life date yet")
    if parts:
        text = "; ".join(parts)
        return VersionStatus(version, minimum, "ok", "OK: " + text[0].upper() + text[1:], "OK", cycle, eol_error)
    reason = "No minimum set and no end-of-life data"
    if eol_error:
        reason += f" ({eol_error})"
    return VersionStatus(version, None, "unknown", reason, "–", None, eol_error)
