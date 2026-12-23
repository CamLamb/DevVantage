"""Tests for code and secret scanning counts."""

from conftest import FakeGitHub

from devvantage.github import GitHubError
from devvantage.scanning import scanning

ROUTES = {
    "/repos/acme/a/code-scanning/alerts": [{}, {}],
    "/repos/acme/a/secret-scanning/alerts": [],
    "/repos/acme/b/code-scanning/alerts": GitHubError(404, "no analysis found"),
    "/repos/acme/b/secret-scanning/alerts": GitHubError(403, "Forbidden"),
}


def test_counts_and_unavailable():
    """Zero is a real count; 403 and 404 are unavailable, never zero."""
    gh = FakeGitHub(ROUTES)
    assert scanning(gh, "acme/a", set()) == {"code": 2, "secrets": 0}
    assert scanning(gh, "acme/b", set()) == {"code": None, "secrets": None}


def test_pages_link_to_github(client):
    """Home and Project show the counts, each linked to its GitHub page."""
    c = client("projects: [{repo: acme/a}, {repo: acme/b}]", FakeGitHub(ROUTES))
    home = c.get("/").data.decode()
    assert "https://github.com/acme/a/security/code-scanning" in home
    assert "n/a" in home
    project = c.get("/project/acme/a").data.decode()
    assert "Code scanning alerts" in project
    assert "https://github.com/acme/a/security/secret-scanning" in project
    assert "Unavailable" in c.get("/project/acme/b").data.decode()
