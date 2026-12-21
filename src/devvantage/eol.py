"""endoflife.date client (API v1: /api/v1/products/<product>), cached in memory for a day.

Only the product name is sent. If the site can't be reached, versions show no EOL data.
"""

from __future__ import annotations

import json
import threading
import time
import urllib.error
import urllib.request
from dataclasses import dataclass
from datetime import date

from devvantage.models import version_tuple

API = "https://endoflife.date/api/v1/products"
PRODUCTS = {"python": "python", "django": "django", "wagtail": "wagtail"}  # component -> product
DAY, ERROR_RETRY = 24 * 60 * 60, 5 * 60


@dataclass(frozen=True)
class Cycle:
    product: str
    cycle: str
    is_eol: bool
    eol: date | None
    is_security_only: bool  # past end of active support
    latest: str | None

    @property
    def url(self) -> str:
        return f"https://endoflife.date/{self.product}"


def _date(value: object) -> date | None:
    try:
        return date.fromisoformat(str(value)) if value else None
    except ValueError:
        return None


def find_cycle(cycles: list[Cycle], value: str) -> Cycle | None:
    """The cycle a version belongs to: '3.12.4' -> 3.12. Longest match wins, so '3.1' isn't 3.10."""
    have = version_tuple(value)
    matches = [c for c in cycles if (need := version_tuple(c.cycle)) and have[: len(need)] == need]
    return max(matches, key=lambda c: len(version_tuple(c.cycle)), default=None)


class EndOfLife:
    def __init__(self, api: str = API):
        self.api = api.rstrip("/")
        self._cache: dict[str, tuple[float, list[Cycle]]] = {}
        self._lock = threading.Lock()

    def _request(self, product: str) -> dict:
        req = urllib.request.Request(f"{self.api}/{product}", headers={"User-Agent": "devvantage"})
        with urllib.request.urlopen(req, timeout=5) as resp:
            return json.loads(resp.read())

    def cycles(self, product: str) -> list[Cycle]:
        """Every cycle of a product, or [] if it's unknown or the site is down (retried in 5 minutes)."""
        with self._lock:
            hit = self._cache.get(product)
            if hit and time.monotonic() < hit[0]:
                return hit[1]
            try:
                releases = self._request(product)["result"]["releases"]
                cycles = [
                    Cycle(product, str(r["name"]), bool(r.get("isEol")), _date(r.get("eolFrom")),
                          bool(r.get("isEoas")), (r.get("latest") or {}).get("name"))
                    for r in releases
                ]
                ttl = DAY
            except (urllib.error.URLError, OSError, ValueError, KeyError, TypeError):
                cycles, ttl = [], ERROR_RETRY
            self._cache[product] = (time.monotonic() + ttl, cycles)
            return cycles
