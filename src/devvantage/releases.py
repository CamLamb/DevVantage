"""Latest releases of a package: PyPI, its GitHub releases, and commits since.

PyPI's JSON API needs no token. GitHub calls go through the shared GitHub client,
so they use its token and cache. PyPI answers are cached the same way.
"""

from __future__ import annotations

import json as jsonlib
import re
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any

from devvantage.github import CACHE_SECONDS, USER_AGENT, GitHub, GitHubError, _Cache

PYPI = "https://pypi.org"


class PyPIError(Exception):
    def __init__(self, status: int, message: str, name: str):
        super().__init__(f"{status} {message} ({name})")
        self.status = status
        self.message = message
        self.name = name


@dataclass(frozen=True)
class PyPIRelease:
    name: str  # as PyPI spells it
    version: str
    released_at: datetime | None
    url: str  # the release's page on pypi.org
    repo: str | None  # "owner/name" on GitHub, from the project's URLs


@dataclass(frozen=True)
class GitHubRelease:
    tag: str
    name: str
    published_at: datetime | None
    url: str


@dataclass
class PackageRelease:
    """Everything the Package page needs about releases. Errors are per source."""

    name: str
    pypi: PyPIRelease | None = None
    pypi_error: str | None = None
    repo: str | None = None
    github: GitHubRelease | None = None
    github_error: str | None = None
    branch: str | None = None
    commits_since: int | None = None
    compare_url: str | None = None
    errors: list[str] = field(default_factory=list)


def _when(value: Any) -> datetime | None:
    if not value:
        return None
    try:
        return datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except ValueError:
        return None


# Keys PyPI projects use for their source repo, best first.
_REPO_KEYS = ("source", "source code", "repository", "code", "github", "homepage")
_GITHUB_REPO = re.compile(r"^https?://(?:www\.)?github\.com/([\w.-]+)/([\w.-]+?)(?:\.git)?(?:[/#?].*)?$", re.I)


def github_repo_from_urls(project_urls: dict[str, str] | None, home_page: str | None = None) -> str | None:
    """Pick 'owner/name' from a PyPI project's URLs, preferring source-like keys."""
    urls = {str(k).lower(): str(v) for k, v in (project_urls or {}).items() if v}
    ordered = [urls[k] for k in _REPO_KEYS if k in urls] + list(urls.values()) + [home_page or ""]
    for url in ordered:
        if (m := _GITHUB_REPO.match(url.strip())) and m.group(1).lower() not in ("sponsors", "orgs"):
            return f"{m.group(1)}/{m.group(2)}"
    return None


class PyPI:
    """Read-only PyPI JSON API client with an in-memory cache."""

    def __init__(self, base: str = PYPI, cache_seconds: float = CACHE_SECONDS):
        self.base = base.rstrip("/")
        self.cache = _Cache(cache_seconds)

    def _request(self, path: str) -> Any:
        req = urllib.request.Request(f"{self.base}{path}", method="GET")
        req.add_header("Accept", "application/json")
        req.add_header("User-Agent", USER_AGENT)
        try:
            with urllib.request.urlopen(req, timeout=20) as resp:
                return jsonlib.loads(resp.read())
        except urllib.error.HTTPError as e:
            raise PyPIError(e.code, str(e.reason), path) from None
        except urllib.error.URLError as e:
            raise PyPIError(0, f"network error: {e.reason}", path) from None

    def project(self, name: str) -> Any:
        path = f"/pypi/{urllib.parse.quote(name)}/json"
        hit, value = self.cache.get(path)
        if hit:
            return value
        value = self._request(path)
        self.cache.put(path, value)
        return value

    def latest(self, name: str) -> PyPIRelease:
        """The newest release PyPI shows for a project (its info.version)."""
        data = self.project(name)
        info = data.get("info") or {}
        version = str(info.get("version") or "")
        files = data.get("urls") or (data.get("releases") or {}).get(version) or []
        times = [t for f in files if (t := _when(f.get("upload_time_iso_8601") or f.get("upload_time")))]
        canonical = str(info.get("name") or name)
        return PyPIRelease(
            name=canonical,
            version=version,
            released_at=min(times) if times else None,
            url=f"{PYPI}/project/{canonical}/{version}/",
            repo=github_repo_from_urls(info.get("project_urls"), info.get("home_page")),
        )


def latest_github_release(gh: GitHub, repo: str) -> GitHubRelease | None:
    """The repo's latest published release (not drafts or prereleases), or None."""
    try:
        data = gh.json(f"/repos/{repo}/releases/latest")
    except GitHubError as e:
        if e.status == 404:
            return None
        raise
    return GitHubRelease(
        tag=str(data.get("tag_name") or ""),
        name=str(data.get("name") or data.get("tag_name") or ""),
        published_at=_when(data.get("published_at")),
        url=str(data.get("html_url") or f"https://github.com/{repo}/releases"),
    )


def commits_since(gh: GitHub, repo: str, tag: str, branch: str) -> int:
    """How many commits the branch is ahead of the tag."""
    base = urllib.parse.quote(tag, safe="")
    head = urllib.parse.quote(branch, safe="")
    return int(gh.json(f"/repos/{repo}/compare/{base}...{head}").get("ahead_by", 0))


def _github_error(e: GitHubError) -> str:
    if e.status in (401, 403):
        return "No access to this repo's releases"
    if e.status == 0:
        return "Could not reach GitHub"
    return f"GitHub said {e.status} {e.message}"


def fetch_release(gh: GitHub, pypi: PyPI, name: str, repo: str | None = None) -> PackageRelease:
    """PyPI's latest release, the GitHub repo's latest release, and commits on the
    default branch since it. `repo` overrides the one found in PyPI's URLs."""
    out = PackageRelease(name=name, repo=repo)
    try:
        out.pypi = pypi.latest(name)
        out.name = out.pypi.name
        out.repo = out.repo or out.pypi.repo
    except PyPIError as e:
        out.pypi_error = "Not on PyPI" if e.status == 404 else f"PyPI said {e.status} {e.message}"
        out.errors.append(out.pypi_error)

    if not out.repo:
        return out
    try:
        out.github = latest_github_release(gh, out.repo)
        out.branch = str(gh.json(f"/repos/{out.repo}").get("default_branch") or "main")
        if out.github and out.github.tag:
            out.commits_since = commits_since(gh, out.repo, out.github.tag, out.branch)
            out.compare_url = f"https://github.com/{out.repo}/compare/{out.github.tag}...{out.branch}"
    except GitHubError as e:
        out.github_error = _github_error(e)
        out.errors.append(out.github_error)
    return out
