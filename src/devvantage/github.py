"""A small, read-only GitHub REST client with an in-memory cache.

The token is read once from `gh auth token` or GITHUB_TOKEN and kept in memory only.
"""

from __future__ import annotations

import base64
import json as jsonlib
import os
import shutil
import subprocess
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from typing import Any

API = "https://api.github.com"
CACHE_SECONDS = 300
USER_AGENT = "devvantage"


class GitHubError(Exception):
    def __init__(self, status: int, message: str, path: str):
        super().__init__(f"{status} {message} ({path})")
        self.status = status
        self.message = message
        self.path = path


def find_token() -> tuple[str | None, str]:
    """Return (token, where it came from). Never logs or stores the token."""
    if shutil.which("gh"):
        try:
            out = subprocess.run(
                ["gh", "auth", "token"], capture_output=True, text=True, timeout=10, check=False
            )
            token = out.stdout.strip()
            if out.returncode == 0 and token:
                return token, "gh auth token"
        except (OSError, subprocess.SubprocessError):
            pass
    token = os.environ.get("GITHUB_TOKEN", "").strip()
    if token:
        return token, "GITHUB_TOKEN"
    return None, "none"


class _Cache:
    def __init__(self, ttl: float):
        self.ttl = ttl
        self._data: dict[str, tuple[float, Any]] = {}
        self._lock = threading.Lock()

    def get(self, key: str) -> tuple[bool, Any]:
        with self._lock:
            hit = self._data.get(key)
            if hit and time.monotonic() - hit[0] < self.ttl:
                return True, hit[1]
            return False, None

    def put(self, key: str, value: Any) -> None:
        with self._lock:
            self._data[key] = (time.monotonic(), value)

    def clear(self) -> None:
        with self._lock:
            self._data.clear()


class GitHub:
    """Read-only helpers. Plugins get an instance of this, already authenticated."""

    def __init__(self, token: str | None, api: str = API, cache_seconds: float = CACHE_SECONDS):
        self._token = token
        self.api = api.rstrip("/")
        self.cache = _Cache(cache_seconds)

    @property
    def has_token(self) -> bool:
        return bool(self._token)

    def __repr__(self) -> str:  # keep the token out of any traceback or log
        return f"GitHub(api={self.api!r}, token={'set' if self._token else 'none'})"

    # Low level -----------------------------------------------------------

    def _request(self, path: str) -> tuple[Any, dict[str, str]]:
        url = path if path.startswith("http") else f"{self.api}{path}"
        req = urllib.request.Request(url, method="GET")
        req.add_header("Accept", "application/vnd.github+json")
        req.add_header("X-GitHub-Api-Version", "2022-11-28")
        req.add_header("User-Agent", USER_AGENT)
        if self._token:
            req.add_header("Authorization", f"Bearer {self._token}")
        try:
            with urllib.request.urlopen(req, timeout=20) as resp:
                body = resp.read()
                headers = {k.lower(): v for k, v in resp.headers.items()}
        except urllib.error.HTTPError as e:
            try:
                message = jsonlib.loads(e.read() or b"{}").get("message", e.reason)
            except ValueError:
                message = str(e.reason)
            raise GitHubError(e.code, str(message), path) from None
        except urllib.error.URLError as e:
            raise GitHubError(0, f"network error: {e.reason}", path) from None
        return (jsonlib.loads(body) if body else None), headers

    def json(self, path: str, **params: Any) -> Any:
        """GET an API path (cached). Raises GitHubError on failure."""
        if params:
            path = f"{path}?{urllib.parse.urlencode(params)}"
        hit, value = self.cache.get(path)
        if hit:
            return value
        value, _ = self._request(path)
        self.cache.put(path, value)
        return value

    def paginate(self, path: str, limit: int = 1000, **params: Any) -> list[Any]:
        """GET every page of a list endpoint, following Link headers (cached as a whole)."""
        params.setdefault("per_page", 100)
        first = f"{path}?{urllib.parse.urlencode(params)}"
        key = f"pages:{first}"
        hit, value = self.cache.get(key)
        if hit:
            return value
        items: list[Any] = []
        url: str | None = first
        while url and len(items) < limit:
            page, headers = self._request(url)
            items.extend(page or [])
            url = _next_link(headers.get("link", ""))
        self.cache.put(key, items)
        return items

    # Helpers for plugins ---------------------------------------------------

    def read_file(self, repo: str, path: str, ref: str | None = None) -> str | None:
        """Return a file's text, or None if it does not exist."""
        params = {"ref": ref} if ref else {}
        try:
            data = self.json(f"/repos/{repo}/contents/{urllib.parse.quote(path)}", **params)
        except GitHubError as e:
            if e.status == 404:
                return None
            raise
        if not isinstance(data, dict) or data.get("type") != "file":
            return None
        if data.get("encoding") == "base64" and data.get("content") is not None:
            return base64.b64decode(data["content"]).decode("utf-8", errors="replace")
        # Files over 1 MB come back without content; fetch the blob instead.
        sha = data.get("sha")
        if sha:
            blob = self.json(f"/repos/{repo}/git/blobs/{sha}")
            return base64.b64decode(blob["content"]).decode("utf-8", errors="replace")
        return None

    def list_dir(self, repo: str, path: str = "", ref: str | None = None) -> list[str]:
        """Return the names in a directory, or [] if it does not exist."""
        params = {"ref": ref} if ref else {}
        try:
            data = self.json(f"/repos/{repo}/contents/{urllib.parse.quote(path)}", **params)
        except GitHubError as e:
            if e.status == 404:
                return []
            raise
        if not isinstance(data, list):
            return []
        return [item["name"] for item in data]


def _next_link(link_header: str) -> str | None:
    for part in link_header.split(","):
        section = part.split(";")
        if len(section) >= 2 and section[1].strip() == 'rel="next"':
            return section[0].strip().strip("<>")
    return None
