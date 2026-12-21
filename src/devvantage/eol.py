"""A small endoflife.date client with a daily in-memory cache.

It reads https://endoflife.date/api/<product>.json, which lists every release cycle of a product
with its end-of-life date, the date active support ends (security fixes only after that) and
the latest patch release. Nothing is sent but the product name.
"""

from __future__ import annotations

import json as jsonlib
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass
from datetime import date
from typing import Any

from devvantage.models import version_tuple

API = "https://endoflife.date/api"
SITE = "https://endoflife.date"
CACHE_SECONDS = 24 * 60 * 60
ERROR_CACHE_SECONDS = 5 * 60  # don't retry a failing site on every page load
USER_AGENT = "devvantage"

# Component names DevVantage reads, mapped to endoflife.date products. Config can add or change these.
DEFAULT_PRODUCTS = {
    "python": "python",
    "node": "nodejs",
    "django": "django",
    "wagtail": "wagtail",
    "postgres": "postgresql",
    "postgresql": "postgresql",
    "redis": "redis",
    "opensearch": "opensearch",
}


class EOLError(Exception):
    pass


def _date_or_flag(value: Any) -> date | bool | None:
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
    eol: date | bool | None  # a date, True (already EOL, no date) or False (no EOL yet)
    support: date | bool | None  # end of active support; after this, security fixes only
    latest: str | None
    lts: bool = False

    @property
    def url(self) -> str:
        return f"{SITE}/{urllib.parse.quote(self.product)}"

    @classmethod
    def from_api(cls, product: str, raw: dict[str, Any]) -> Cycle:
        return cls(
            product=product,
            cycle=str(raw.get("cycle", "")),
            eol=_date_or_flag(raw.get("eol")),
            # The v0 API calls it "support"; the site's own data calls it "eoas".
            support=_date_or_flag(raw.get("support", raw.get("eoas"))),
            latest=str(raw["latest"]) if raw.get("latest") else None,
            lts=bool(raw.get("lts")),
        )

    def eol_on_or_before(self, day: date) -> bool:
        return self.eol is True or (isinstance(self.eol, date) and self.eol <= day)

    def support_ended(self, day: date) -> bool:
        # In the API, support: false means active support has ended (with no date given).
        return self.support is False or (isinstance(self.support, date) and self.support <= day)


def find_cycle(cycles: list[Cycle], value: str) -> Cycle | None:
    """The cycle a version belongs to: '3.12.4' -> 3.12, '24.1.0' -> 24. Longest match wins."""
    have = version_tuple(value)
    if not have:
        return None
    best: Cycle | None = None
    best_len = 0
    for c in cycles:
        need = version_tuple(c.cycle)
        if need and have[: len(need)] == need and len(need) > best_len:
            best, best_len = c, len(need)
    return best


class EndOfLife:
    """Fetches and caches endoflife.date products for a day. Safe to share between threads."""

    def __init__(self, api: str = API, cache_seconds: float = CACHE_SECONDS):
        self.api = api.rstrip("/")
        self.cache_seconds = cache_seconds
        self._data: dict[str, tuple[float, list[Cycle] | None, str | None]] = {}
        self._lock = threading.Lock()
        self._product_locks: dict[str, threading.Lock] = {}

    def _request(self, product: str) -> Any:
        """GET one product. Returns parsed JSON, or None if endoflife.date doesn't know it."""
        url = f"{self.api}/{urllib.parse.quote(product, safe='')}.json"
        req = urllib.request.Request(url, method="GET")
        req.add_header("Accept", "application/json")
        req.add_header("User-Agent", USER_AGENT)
        try:
            with urllib.request.urlopen(req, timeout=15) as resp:
                return jsonlib.loads(resp.read() or b"null")
        except urllib.error.HTTPError as e:
            if e.code == 404:
                return None
            raise EOLError(f"endoflife.date returned {e.code} for {product}") from None
        except urllib.error.URLError as e:
            raise EOLError(f"could not reach endoflife.date: {e.reason}") from None
        except ValueError:
            raise EOLError(f"endoflife.date sent a response for {product} that isn't JSON") from None

    def cycles(self, product: str) -> list[Cycle] | None:
        """All cycles of a product, newest first, or None if the product is unknown.

        Raises EOLError if the site can't be reached; that failure is remembered for a few minutes.
        """
        with self._lock:
            lock = self._product_locks.setdefault(product, threading.Lock())
        with lock:  # one fetch per product even when many projects ask at once
            hit = self._data.get(product)
            if hit and time.monotonic() < hit[0]:
                if hit[2]:
                    raise EOLError(hit[2])
                return hit[1]
            try:
                raw = self._request(product)
            except EOLError as e:
                self._data[product] = (time.monotonic() + ERROR_CACHE_SECONDS, None, str(e))
                raise
            cycles = None
            if isinstance(raw, list):
                cycles = [Cycle.from_api(product, r) for r in raw if isinstance(r, dict) and r.get("cycle")]
            self._data[product] = (time.monotonic() + self.cache_seconds, cycles, None)
            return cycles

    def today(self) -> date:
        """The date rules are judged against. Tests pin it so recorded responses stay meaningful."""
        return date.today()

    def lookup(self, product: str, value: str) -> Cycle | None:
        cycles = self.cycles(product)
        return find_cycle(cycles, value) if cycles else None

    def clear(self) -> None:
        with self._lock:
            self._data.clear()
