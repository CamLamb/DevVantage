"""Tests for project."""

from datetime import UTC, datetime, timedelta

from conftest import FakeGitHub
from test_dependabot import alert

from devvantage.github import GitHubError

CONFIG = "projects: [{repo: acme/web}, {repo: acme/locked}]\nsla_days: {high: 30}"


def gh():
    """Gh."""
    return FakeGitHub(
        {
            "/repos/acme/web": {"default_branch": "main"},
            "/repos/acme/web/dependabot/alerts": [
                {
                    **alert("high", 40),
                    "dependency": {"package": {"name": "django"}},
                    "html_url": "https://x",
                },
            ],
            "/repos/acme/web/pulls": [
                {
                    "number": 7,
                    "title": "Bump <x>",
                    "user": {"login": "bot"},
                    "html_url": "https://x",
                    "draft": False,
                }
            ],
            "/repos/acme/web/actions/runs": {
                "workflow_runs": [
                    {
                        "name": "CI",
                        "conclusion": "success",
                        "status": "completed",
                        "html_url": "https://x",
                    }
                ]
            },
            "/repos/acme/locked/dependabot/alerts": GitHubError(403, "Forbidden"),
        }
    )


def test_project_page(client):
    """Project page."""
    page = client(CONFIG, gh()).get("/project/acme/web").data.decode()
    assert "Over by 10 days" in page
    assert "Bump &lt;x&gt;" in page  # escaped
    assert "Latest CI on main" in page
    assert "Success" in page


def test_project_page_without_access(client):
    """Project page without access."""
    page = client(CONFIG, gh()).get("/project/acme/locked").data.decode()
    assert "No access" in page
    assert "Couldn't load pull requests" in page


def test_unknown_project_is_404(client):
    """Unknown project is 404."""
    assert client(CONFIG, gh()).get("/project/acme/nope").status_code == 404


def test_picker_opens_project(client):
    """Picker opens project."""
    response = client(CONFIG, gh()).get("/go?repo=acme/web")
    assert response.headers["Location"] == "/project/acme/web"


def release_gh(published, ahead=3):
    """A FakeGitHub whose repo has a release published at the given time."""
    return FakeGitHub(
        {
            "/repos/acme/web": {"default_branch": "main"},
            "/repos/acme/web/releases/latest": {
                "tag_name": "v1.2",
                "html_url": "https://github.com/acme/web/releases/tag/v1.2",
                "published_at": published,
            },
            "/repos/acme/web/compare/v1.2...HEAD": {"ahead_by": ahead},
        }
    )


def test_release_freshness(client):
    """Days since the latest release and commits since, linked to release and compare."""
    published = (datetime.now(UTC) - timedelta(days=12)).isoformat()
    http = client(CONFIG, release_gh(published))
    page = http.get("/project/acme/web").data.decode()
    assert "12 days ago" in page
    assert "3 commits since" in page
    assert "releases/tag/v1.2" in page
    assert "/compare/v1.2...HEAD" in page
    home = http.get("/").data.decode()
    assert ">12d<" in home
    assert "+3" in home


def test_release_none(client):
    """A repo without releases shows a dash, not an error."""
    page = client(CONFIG, gh()).get("/project/acme/web").data.decode()
    assert "No releases" in page
