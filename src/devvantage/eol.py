"""endoflife.date client: https://endoflife.date/api/<product>.json, cached in memory for a day.

Only the product name is sent. If the site can't be reached, versions simply show no EOL data.
"""

from __future__ import annotations

import json
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass
from datetime import date
from typing import Any

from devvantage.github import _Cache
from devvantage.models import version_tuple

API = "https://endoflife.date/api"

# Component names DevVantage reads -> endoflife.date products. The `eol:` config key adds or changes these.
DEFAULT_PRODUCTS = {
    "python": "python",
    "node": "nodejs",
    "django": "django",
    "wagtail": "wagtail",
    "postgres": "postgresql",
    "redis": "redis",
    "opensearch": "opensearch",
}


def _date(value: Any) -> date | bool | None:
    """The API gives a date string, or true/false when there is no date."""
    if isinstance(value, bool) or value is None:
        return value
    try:
        return date.fromisoformat(str(value))
    except ValueError:
        return None


@dataclass(frozen=True)
class Cycle:
    product: str
    cycle: str
    eol: date | bool | None  # a date, True (EOL, no date given) or False (no EOL yet)
    support: date | bool | None  # end of active support; security fixes only after it
    latest: str | None

    @property
    def url(self) -> str:
        return f"https://endoflife.date/{urllib.parse.quote(self.product)}"

    def eol_by(self, day: date) -> bool:
        return self.eol is True or (isinstance(self.eol, date) and self.eol <= day)

    def support_ended_by(self, day: date) -> bool:
        return self.support is False or (isinstance(self.support, date) and self.support <= day)


def find_cycle(cycles: list[Cycle], value: str) -> Cycle | None:
    """The cycle a version belongs to: '3.12.4' -> 3.12, '24.1.0' -> 24. Longest match wins."""
    have = version_tuple(value)
    matches = [c for c in cycles if (need := version_tuple(c.cycle)) and have[: len(need)] == need]
    return max(matches, key=lambda c: len(version_tuple(c.cycle)), default=None)


class EndOfLife:
    def __init__(self, api: str = API):
        self.api = api.rstrip("/")
        self.cache = _Cache(24 * 60 * 60)

    def _request(self, product: str) -> Any:
        url = f"{self.api}/{urllib.parse.quote(product, safe='')}.json"
        req = urllib.request.Request(url, headers={"User-Agent": "devvantage"})
        with urllib.request.urlopen(req, timeout=5) as resp:
            return json.loads(resp.read())

    def cycles(self, product: str) -> list[Cycle]:
        """Every cycle of a product. Empty if the product is unknown or the site can't be reached."""
        hit, value = self.cache.get(product)
        if hit:
            return value
        try:
            raw = self._request(product)
        except urllib.error.HTTPError as e:
            raw = [] if e.code == 404 else None
        except (urllib.error.URLError, OSError, ValueError):
            raw = None
        if raw is None:
            return []  # not cached, so the next page load tries again
        cycles = [
            Cycle(product, str(r["cycle"]), _date(r.get("eol")), _date(r.get("support")), r.get("latest"))
            for r in raw
            if isinstance(r, dict) and r.get("cycle")
        ]
        self.cache.put(product, cycles)
        return cycles

    def lookup(self, product: str, value: str) -> Cycle | None:
        return find_cycle(self.cycles(product), value)

    def today(self) -> date:
        """The date rules are judged against; tests pin it."""
        return date.today()
