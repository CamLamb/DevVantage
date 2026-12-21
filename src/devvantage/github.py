"""A tiny read-only GitHub client. The token stays in memory and is never logged."""

import base64
import json
import os
import re
import shutil
import subprocess
import time
import urllib.error
import urllib.parse
import urllib.request
from typing import Any

API = "https://api.github.com"
CACHE_SECONDS = 300


class GitHubError(Exception):
    def __init__(self, status: int, message: str) -> None:
        super().__init__(f"GitHub returned {status}: {message}")
        self.status = status


def find_token() -> str | None:
    """Your `gh` sign-in, or GITHUB_TOKEN."""
    gh = shutil.which("gh")
    if gh:
        out = subprocess.run(  # noqa: S603 - fixed argv, gh found on PATH
            [gh, "auth", "token"],
            capture_output=True,
            text=True,
            timeout=10,
            check=False,
        )
        if out.returncode == 0 and out.stdout.strip():
            return out.stdout.strip()
    return os.environ.get("GITHUB_TOKEN") or None


class GitHub:
    def __init__(self, token: str) -> None:
        self._token = token
        self._cache: dict[str, tuple[float, Any]] = {}

    def __repr__(self) -> str:
        return "GitHub()"  # never show the token

    def clear(self) -> None:
        self._cache.clear()

    def _fetch(self, url: str) -> tuple[Any, str]:
        if not url.startswith(API):
            raise GitHubError(0, f"refusing to fetch {url}")
        headers = {
            "Accept": "application/vnd.github+json",
            "Authorization": f"Bearer {self._token}",
            "User-Agent": "devvantage",
        }
        req = urllib.request.Request(url, headers=headers)  # noqa: S310 - HTTPS GitHub API only, checked above
        try:
            with urllib.request.urlopen(req, timeout=20) as resp:  # noqa: S310 - same
                return json.load(resp), resp.headers.get("Link", "")
        except urllib.error.HTTPError as e:
            raise GitHubError(e.code, e.reason) from None

    def get(self, path: str, **params: str | int) -> Any:
        """GET an API path, following pages for lists. Cached for five minutes."""
        url = API + path + ("?" + urllib.parse.urlencode(params) if params else "")
        hit = self._cache.get(url)
        if hit and time.monotonic() - hit[0] < CACHE_SECONDS:
            return hit[1]
        data, link = self._fetch(url)
        while isinstance(data, list) and (
            nxt := re.search(r'<([^>]+)>; rel="next"', link)
        ):
            page, link = self._fetch(nxt.group(1))
            data += page
        self._cache[url] = (time.monotonic(), data)
        return data

    def read_file(self, repo: str, path: str) -> str | None:
        """A file's text, or None if it doesn't exist."""
        try:
            data = self.get(f"/repos/{repo}/contents/{urllib.parse.quote(path)}")
        except GitHubError as e:
            if e.status == 404:
                return None
            raise
        return base64.b64decode(data["content"]).decode() if "content" in data else None
