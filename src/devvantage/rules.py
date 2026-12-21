"""Version status rules, strictest first. The first that matches wins and its label names it.

Red: below the team minimum, past end of life. Amber: sources disagree, EOL within 90 days.
Note: security fixes only (amber with `security_only: amber`), behind the latest patch.
"""

from __future__ import annotations

from datetime import date

from devvantage.eol import Cycle
from devvantage.models import Version, VersionStatus, below, version_tuple

EOL_SOON_DAYS = 90


def _day(d: date) -> str:
    return f"{d.day} {d:%b %Y}"


def evaluate(
    v: Version, minimum: str | None, note: str | None, cycle: Cycle | None, today: date, security_only_amber: bool = False
) -> VersionStatus:
    def out(level: str, label: str, reason: str) -> VersionStatus:
        return VersionStatus(v, minimum, level, f"{label}: {reason}", label, cycle)

    name = f"{v.name} {cycle.cycle}" if cycle else v.name
    if minimum and below(v.value, minimum):
        return out("bad", "Below minimum", f"below the team minimum of {minimum}")
    if cycle and (cycle.is_eol or (cycle.eol and cycle.eol <= today)):
        return out("bad", "Past end of life", f"{name} reached end of life" + (f" on {_day(cycle.eol)}" if cycle.eol else ""))
    if note:
        return out("warn", "Sources disagree", note)
    if cycle and cycle.eol and (cycle.eol - today).days <= EOL_SOON_DAYS:
        return out("warn", "End of life soon", f"{name} reaches end of life on {_day(cycle.eol)}")
    if cycle and cycle.is_security_only:
        return out("warn" if security_only_amber else "note", "Security fixes only", f"{name} gets security fixes only")
    have = version_tuple(v.value)
    if cycle and cycle.latest and len(have) > len(version_tuple(cycle.cycle)) and have < version_tuple(cycle.latest):
        return out("note", "Patch behind", f"{cycle.latest} is available")
    if minimum or cycle:
        until = f"supported until {_day(cycle.eol)}" if cycle and cycle.eol else "supported"
        return out("ok", "OK", f"at or above {minimum}" if minimum and not cycle else (f"{name} is {until}"))
    return VersionStatus(v, None, "unknown", "No minimum set and no end-of-life data", "–")
