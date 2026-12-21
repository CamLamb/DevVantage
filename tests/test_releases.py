from devvantage import releases
from devvantage.github import GitHubError
from devvantage.releases import PyPI, PyPIError


class FakePyPI(PyPI):
    def __init__(self, projects):
        super().__init__()
        self.projects = projects
        self.calls = []

    def _request(self, path):
        self.calls.append(path)
        name = path.split("/")[2]
        if name not in self.projects:
            raise PyPIError(404, "Not Found", path)
        return self.projects[name]


WAGTAIL = {
    "info": {
        "name": "wagtail",
        "version": "7.4.1",
        "home_page": "",
        "project_urls": {
            "Changelog": "https://github.com/wagtail/wagtail/blob/main/CHANGELOG.txt",
            "Funding": "https://github.com/sponsors/wagtail",
            "Source": "https://github.com/wagtail/wagtail",
        },
    },
    "urls": [
        {"upload_time_iso_8601": "2026-11-03T10:05:00.000000Z"},
        {"upload_time_iso_8601": "2026-11-03T10:00:00.123456Z"},
    ],
}


def test_github_repo_from_urls_prefers_source_keys():
    assert releases.github_repo_from_urls(WAGTAIL["info"]["project_urls"]) == "wagtail/wagtail"
    assert releases.github_repo_from_urls({"Docs": "https://example.com"}, "https://github.com/a/b.git") == "a/b"
    assert releases.github_repo_from_urls({"Funding": "https://github.com/sponsors/x"}) is None
    assert releases.github_repo_from_urls(None) is None


def test_pypi_latest_uses_earliest_upload_and_caches():
    pypi = FakePyPI({"wagtail": WAGTAIL})
    r = pypi.latest("wagtail")
    assert (r.version, r.repo) == ("7.4.1", "wagtail/wagtail")
    assert r.released_at.isoformat() == "2026-11-03T10:00:00.123456+00:00"
    assert r.url == "https://pypi.org/project/wagtail/7.4.1/"
    pypi.latest("wagtail")
    assert len(pypi.calls) == 1


def gh_routes(**extra):
    return {
        "/repos/wagtail/wagtail": {"default_branch": "main"},
        "/repos/wagtail/wagtail/releases/latest": {
            "tag_name": "v7.4.1", "name": "Wagtail 7.4.1", "published_at": "2026-11-03T09:58:00Z",
            "html_url": "https://github.com/wagtail/wagtail/releases/tag/v7.4.1",
        },
        "/repos/wagtail/wagtail/compare/v7.4.1...main": {"ahead_by": 42},
        **extra,
    }


def test_fetch_release_combines_pypi_and_github(fake):
    r = releases.fetch_release(fake(routes=gh_routes()), FakePyPI({"wagtail": WAGTAIL}), "wagtail")
    assert r.pypi.version == "7.4.1" and r.github.tag == "v7.4.1"
    assert (r.branch, r.commits_since) == ("main", 42)
    assert r.compare_url == "https://github.com/wagtail/wagtail/compare/v7.4.1...main"
    assert r.errors == []


def test_fetch_release_without_github_releases(fake):
    routes = gh_routes()
    del routes["/repos/wagtail/wagtail/releases/latest"]
    r = releases.fetch_release(fake(routes=routes), FakePyPI({"wagtail": WAGTAIL}), "wagtail")
    assert r.github is None and r.commits_since is None and r.errors == []


def test_fetch_release_reports_each_source_error(fake):
    routes = gh_routes(**{"/repos/acme/lib/releases/latest": GitHubError(403, "Forbidden", "x")})
    r = releases.fetch_release(fake(routes=routes), FakePyPI({}), "acme-lib", repo="acme/lib")
    assert r.pypi is None and r.pypi_error == "Not on PyPI"
    assert r.github_error == "No access to this repo's releases"
    assert r.errors == ["Not on PyPI", "No access to this repo's releases"]
