"""Version status rules. Every rule that applies is collected and the strictest wins.

Red (bad):    below the team minimum; past end of life.
Amber (warn): end of life within 90 days; version sources disagree.
Note:         security fixes only (amber with `security_only: amber`); behind the latest patch.
"""

from __future__ import annotations

from datetime import date

from devvantage.eol import Cycle
from devvantage.models import LEVELS, Version, VersionStatus, below, version_tuple

EOL_SOON_DAYS = 90


def _day(d: date) -> str:
    return f"{d.day} {d:%b %Y}"


def evaluate(
    version: Version,
    minimum: str | None = None,
    note: str | None = None,
    cycle: Cycle | None = None,
    today: date | None = None,
    security_only_amber: bool = False,
) -> VersionStatus:
    """note is a sources-disagree message from the lockfile reader. The tooltip names the winning rule first."""
    today = today or date.today()
    found: list[tuple[str, str, str]] = []  # (level, label, detail)
    eol_level = ""
    if minimum and below(version.value, minimum):
        found.append(("bad", "Below minimum", f"Below the team minimum of {minimum}"))
    if cycle:
        name = f"{version.name} {cycle.cycle}"
        eol = cycle.eol if isinstance(cycle.eol, date) else None
        if cycle.eol_by(today):
            eol_level = "bad"
            found.append(("bad", "Past end of life", f"{name} reached end of life" + (f" on {_day(eol)}" if eol else "")))
        elif eol and (eol - today).days <= EOL_SOON_DAYS:
            eol_level = "warn"
            found.append(("warn", "End of life soon", f"{name} reaches end of life on {_day(eol)} (in {(eol - today).days} days)"))
        elif cycle.support_ended_by(today):
            until = f", until {_day(eol)}" if eol else ""
            found.append(("warn" if security_only_amber else "note", "Security fixes only", f"{name} gets security fixes only{until}"))
        have = version_tuple(version.value)
        if cycle.latest and len(have) > len(version_tuple(cycle.cycle)) and have < version_tuple(cycle.latest):
            found.append(("note", "Patch behind", f"{version.value} is behind the latest {cycle.cycle} release, {cycle.latest}"))
    if note:
        found.append(("warn", "Sources disagree", note))

    if found:
        found.sort(key=lambda f: LEVELS.index(f[0]))  # stable: minimum before EOL on a tie
        level, label, detail = found[0]
        reason = f"{label}: {detail}"
        if len(found) > 1:
            reason += ". Also: " + "; ".join(f"{lb.lower()}, {d}" for _, lb, d in found[1:])
        return VersionStatus(version, minimum, level, reason, label, cycle, eol_level)

    parts = [f"at or above the team minimum of {minimum}"] if minimum else []
    if cycle:
        eol = cycle.eol if isinstance(cycle.eol, date) else None
        parts.append(f"{version.name} {cycle.cycle} is supported" + (f" until {_day(eol)}" if eol else ""))
    if parts:
        text = "; ".join(parts)
        return VersionStatus(version, minimum, "ok", "OK: " + text[0].upper() + text[1:], "OK", cycle)
    return VersionStatus(version, None, "unknown", "No minimum set and no end-of-life data", "–")
