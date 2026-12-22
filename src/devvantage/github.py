"""A tiny read-only GitHub client. The token stays in memory and is never logged."""

import base64
import datetime as dt
import json
import os
import re
import shutil
import subprocess
import urllib.error
import urllib.parse
import urllib.request
from typing import Any

API = "https://api.github.com"


class GitHubError(Exception):
    """A failed GitHub request. status is 0 when GitHub couldn't be reached."""

    def __init__(self, status: int, message: str) -> None:
        """Keep the HTTP status so callers can tell 403 and 404 apart."""
        super().__init__(f"GitHub returned {status}: {message}")
        self.status = status
        self.message = message


def find_token() -> str | None:
    """Your `gh` sign-in, or GITHUB_TOKEN."""
    gh = shutil.which("gh")
    if gh:
        out = subprocess.run(
            [gh, "auth", "token"],
            capture_output=True,
            text=True,
            timeout=10,
            check=False,
        )
        if out.returncode == 0 and out.stdout.strip():
            return out.stdout.strip()
    return os.environ.get("GITHUB_TOKEN") or None


def reason(e: urllib.error.HTTPError) -> str:
    """GitHub's own explanation (e.g. "Dependabot alerts are disabled"), else the status text."""
    try:
        return str(json.load(e).get("message") or e.reason)
    except (ValueError, AttributeError):
        return str(e.reason)


class GitHub:
    """Read-only access to the GitHub REST API, cached in memory until `clear()`."""

    def __init__(self, token: str) -> None:
        """Hold the token in memory only."""
        self._token = token
        self._cache: dict[str, Any] = {}
        self.fetched_at: dt.datetime | None = None  # first request since clear()

    def __repr__(self) -> str:
        """Show no token."""
        return "GitHub()"  # never show the token

    def clear(self) -> None:
        """Forget cached responses."""
        self._cache.clear()
        self.fetched_at = None

    def _fetch(self, url: str) -> tuple[Any, str]:
        if not url.startswith(API + "/"):
            msg = f"refusing to fetch {url}"
            raise GitHubError(0, msg)
        headers = {
            "Accept": "application/vnd.github+json",
            "Authorization": f"Bearer {self._token}",
            "User-Agent": "devvantage",
        }
        self.fetched_at = self.fetched_at or dt.datetime.now(dt.UTC)
        req = urllib.request.Request(url, headers=headers)
        try:
            with urllib.request.urlopen(req, timeout=20) as resp:
                return json.load(resp), resp.headers.get("Link", "")
        except urllib.error.HTTPError as e:
            raise GitHubError(e.code, reason(e)) from None
        except urllib.error.URLError as e:  # offline, DNS, TLS
            raise GitHubError(0, str(e.reason)) from None

    def get(self, path: str, **params: str | int) -> Any:
        """GET an API path, following pages for lists. Cached until `clear()`."""
        url = API + path + ("?" + urllib.parse.urlencode(params) if params else "")
        if url in self._cache:
            return self._cache[url]
        data, link = self._fetch(url)
        while isinstance(data, list) and (
            nxt := re.search(r'<([^>]+)>; rel="next"', link)
        ):
            page, link = self._fetch(nxt.group(1))
            data += page
        self._cache[url] = data
        return data

    def read_file(self, repo: str, path: str) -> str | None:
        """Return a file's text, or None if it doesn't exist (also cached)."""
        url = f"/repos/{repo}/contents/{urllib.parse.quote(path)}"
        try:
            data = self.get(url)
        except GitHubError as e:
            if e.status != 404:
                raise
            data = {}
            self._cache[API + url] = data
        return (
            base64.b64decode(data["content"]).decode(errors="replace")
            if "content" in data
            else None
        )
