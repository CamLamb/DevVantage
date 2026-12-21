"""End-of-life rules from endoflife.date (API v1), cached for a day.

Only the product name is sent. If the site is down, versions just get no EOL rule.
"""

import json
import threading
import time
import urllib.request
from datetime import UTC, date, datetime
from typing import Any

API = "https://endoflife.date/api/v1/products"
PRODUCTS = ("python", "django", "wagtail")
SOON_DAYS = 90
_cache: dict[str, tuple[float, list[dict[str, Any]]]] = {}
_lock = threading.Lock()


def _fetch(product: str) -> list[dict[str, Any]]:
    url = f"{API}/{product}"
    req = urllib.request.Request(url, headers={"User-Agent": "devvantage"})  # noqa: S310 - fixed https endoflife.date URL
    with urllib.request.urlopen(req, timeout=5) as resp:  # noqa: S310 - fixed https endoflife.date URL
        return json.loads(resp.read())["result"]["releases"]


def releases(product: str) -> list[dict[str, Any]]:
    """A product's release cycles, or [] for 5 minutes if the site can't be reached."""
    with _lock:
        hit = _cache.get(product)
        if hit and time.monotonic() < hit[0]:
            return hit[1]
        try:
            found, ttl = _fetch(product), 24 * 60 * 60
        except (OSError, ValueError, KeyError):
            found, ttl = [], 5 * 60
        _cache[product] = (time.monotonic() + ttl, found)
        return found


def _parts(value: str) -> tuple[int, ...]:
    return tuple(int(n) for n in value.split(".") if n.isdigit())


def _day(d: date) -> str:
    return f"{d.day} {d:%b %Y}"


def rule(
    name: str, value: str, *, amber: bool = False, today: date | None = None
) -> tuple[str, str] | None:
    """(level, reason) for the version's release cycle, or None if there's none.

    Past EOL is bad; EOL within 90 days is warn; security fixes only is a note
    (level ok) unless `amber`; behind the latest patch is a note.
    """
    if name not in PRODUCTS:
        return None
    have = _parts(value)
    cycles = [
        r for r in releases(name) if have[: len(_parts(r["name"]))] == _parts(r["name"])
    ]
    if not cycles:
        return None
    c = max(cycles, key=lambda r: len(_parts(r["name"])))  # 3.1 isn't 3.10
    today = today or datetime.now(UTC).date()
    eol = date.fromisoformat(c["eolFrom"]) if c.get("eolFrom") else None
    label = f"{name} {c['name']}"
    latest = (c.get("latest") or {}).get("name") or ""
    until = f", until {_day(eol)}" if eol else ""
    if c.get("isEol") or (eol and eol <= today):
        on = f" on {_day(eol)}" if eol else ""
        found = "bad", f"Past end of life: {label} reached end of life{on}"
    elif eol and (eol - today).days <= SOON_DAYS:
        found = "warn", f"End of life soon: {label} reaches end of life on {_day(eol)}"
    elif c.get("isEoas"):
        level = "warn" if amber else "ok"
        found = level, f"Security fixes only: {label} gets security fixes only{until}"
    elif latest and len(have) > len(_parts(c["name"])) and have < _parts(latest):
        found = "ok", f"Patch behind: {latest} is available"
    else:
        found = "ok", "Supported" + (f" until {_day(eol)}" if eol else "")
    return found
