"""Tests for project."""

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


def test_ci_status_is_readable_and_cards_open_in_new_tab(client):
    """CI status is readable and cards open in a new tab."""
    routes = gh().routes
    routes["/repos/acme/web/actions/runs"]["workflow_runs"][0].update(
        conclusion="startup_failure"
    )
    page = client(CONFIG, FakeGitHub(routes)).get("/project/acme/web").data.decode()
    assert "Startup failure" in page
    assert "startup_failure" not in page
    assert page.count("noopener") >= 2


def test_codeowners(client):
    """Owners are listed with links to users and teams, and the file is linked."""
    files = {
        ".github/CODEOWNERS": "# c\n*.py @alice @acme/core  # x\ndocs/ dev@x.io\nlone\n"
    }
    fake = gh()
    fake.routes["/repos/acme/web/contents/.github/CODEOWNERS"] = FakeGitHub(
        files={"acme/web": files}
    ).routes["/repos/acme/web/contents/.github/CODEOWNERS"]
    page = client(CONFIG, fake).get("/project/acme/web").data.decode()
    assert 'href="https://github.com/alice"' in page
    assert 'href="https://github.com/orgs/acme/teams/core"' in page
    assert "dev@x.io" in page
    assert "blob/HEAD/.github/CODEOWNERS" in page
    assert "lone" not in page


def test_no_codeowners(client):
    """A repo without the file says so."""
    page = client(CONFIG, gh()).get("/project/acme/web").data.decode()
    assert "No CODEOWNERS file." in page
