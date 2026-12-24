"""Tests for deployments."""

import re
from datetime import date

from conftest import FakeGitHub

from devvantage.deployments import latest
from devvantage.github import GitHubError

CONFIG = "projects: [{repo: acme/web}]\n"


def deployment(env, created, ref="main", sha="abc123"):
    """A deployment as GitHub returns it."""
    return {"environment": env, "created_at": created, "ref": ref, "sha": sha}


def gh(deployments):
    """A repo with no alerts, pulls or CI, and these deployments."""
    return FakeGitHub(
        {
            "/repos/acme/web": {"default_branch": "main"},
            "/repos/acme/web/deployments": deployments,
        }
    )


def test_latest_deployment_per_environment(client):
    """Only the newest deployment of each environment is shown, linked to its commit."""
    rows = [
        deployment("production", "2026-12-01T10:00:00Z", "v2", "new"),
        deployment("staging", "2026-12-10T10:00:00Z", "main", "stg"),
        deployment("production", "2026-11-01T10:00:00Z", "v1", "old"),
    ]
    page = (
        client(CONFIG + "deployments: true", gh(rows))
        .get("/project/acme/web")
        .data.decode()
    )
    assert "1 Dec 2026" in page
    assert "1 Nov 2026" not in page
    assert "https://github.com/acme/web/commit/new" in page
    assert "https://github.com/acme/web/commit/old" not in page
    assert page.index("staging") < page.index("production")  # newest first


def test_off_unless_configured(client):
    """Without `deployments: true` the section is absent."""
    rows = [deployment("production", "2026-12-01T10:00:00Z")]
    page = client(CONFIG, gh(rows)).get("/project/acme/web").data.decode()
    assert "Deployments" not in page


def test_ref_drops_refs_prefix_but_keeps_it_in_tooltip(client):
    """Tags and branches show `v1.2.0` and `main`; the title keeps the full ref."""
    rows = [
        deployment("production", "2026-12-01T10:00:00Z", ref="refs/tags/v1.2.0"),
        deployment("staging", "2026-12-01T10:00:00Z", ref="refs/heads/main"),
    ]
    page = client(CONFIG + "deployments: true", gh(rows)).get("/project/acme/web")
    html = page.data.decode()
    assert 'title="refs/tags/v1.2.0">v1.2.0</a>' in html
    assert 'title="refs/heads/main">main</a>' in html


def test_unnamed_environment_shows_dash(client):
    """A deployment with no environment name shows "-", not a blank."""
    rows = [deployment("", "2026-12-01T10:00:00Z")]
    page = client(CONFIG + "deployments: true", gh(rows)).get("/project/acme/web")
    assert re.search(r'class="env">\s*-\s*<', page.data.decode())


def test_error_is_shown(client):
    """A failed request shows a notice, not a broken page."""
    fake = gh(GitHubError(403, "Forbidden"))
    page = (
        client(CONFIG + "deployments: true", fake)
        .get("/project/acme/web")
        .data.decode()
    )
    assert "Couldn't load deployments" in page


def test_environments_show_as_pills_and_link_deployments(client):
    """Configured environments are pills at the top, with deployments on or off."""
    config = (
        "projects:\n"
        "  - repo: acme/web\n"
        "    environments: {production: 'https://portal.acme.com'}\n"
    )
    rows = [deployment("production", "2026-12-01T10:00:00Z")]
    off = client(config, gh(rows)).get("/project/acme/web").data.decode()
    assert 'href="https://portal.acme.com"' in off
    assert "Deployments" not in off
    on = client(config + "deployments: true", gh(rows)).get("/project/acme/web")
    assert on.data.decode().count('href="https://portal.acme.com"') == 2  # pill + card


def test_environment_url_must_be_http(client):
    """A javascript: address is refused, not rendered."""
    config = "projects:\n  - repo: acme/web\n    environments: {staging: 'javascript:alert(1)'}"
    page = client(config, gh([])).get("/project/acme/web").data.decode()
    assert "javascript:" not in page
    assert "should start with http(s)://" in page


def test_only_listed_environments_are_shown(client):
    """With `environments:` set, other environments (e.g. github-pages) are hidden."""
    rows = [
        deployment("production", "2026-12-01T10:00:00Z", sha="prod"),
        deployment("github-pages", "2026-12-02T10:00:00Z", sha="pages"),
        deployment("", "2026-12-03T10:00:00Z", sha="none"),
    ]
    config = (
        "projects: [{repo: acme/web, environments: {production: 'https://a.com'}}]\n"
        "deployments: true"
    )
    page = client(config, gh(rows)).get("/project/acme/web").data.decode()
    assert "commit/prod" in page
    assert "commit/pages" not in page
    assert "commit/none" not in page


def test_cards_follow_config_order_and_show_days_ago(client):
    """Cards are in `environments:` order, not date order, each with its age."""
    rows = [
        deployment("production", "2026-12-01T10:00:00Z", sha="prod"),
        deployment("staging", "2026-12-10T10:00:00Z", sha="stg"),
    ]
    config = (
        "projects: [{repo: acme/web, environments: "
        "{production: 'https://a.com', staging: 'https://b.com'}}]\n"
        "deployments: true"
    )
    today = date(2026, 12, 11)
    found = latest(gh(rows), "acme/web", {"production": "x", "staging": "y"}, today)
    assert [d["environment"] for d in found] == ["production", "staging"]
    assert [d["ago"] for d in found] == ["10 days ago", "1 day ago"]
    page = client(config, gh(rows)).get("/project/acme/web").data.decode()
    assert page.index("production") < page.index("staging")


def test_configured_environment_without_deployments(client):
    """It still gets a card, saying there are no deployments."""
    config = (
        "projects: [{repo: acme/web, environments: {production: 'https://a.com'}}]\n"
        "deployments: true"
    )
    page = client(config, gh([])).get("/project/acme/web").data.decode()
    assert "No deployments" in page


def test_deployed_today():
    """A deployment on the same day reads "today"."""
    rows = [deployment("production", "2026-12-11T10:00:00Z")]
    found = latest(gh(rows), "acme/web", None, date(2026, 12, 11))
    assert found[0]["ago"] == "today"
