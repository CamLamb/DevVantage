"""Tests for dependabot."""

from datetime import UTC, datetime, timedelta

from conftest import FakeGitHub

from devvantage.data import alerts
from devvantage.github import GitHubError


def alert(sev, days):
    """Alert."""
    created = (
        (datetime.now(UTC) - timedelta(days=days)).isoformat().replace("+00:00", "Z")
    )
    return {"created_at": created, "security_advisory": {"severity": sev}}


def gh():
    """Gh."""
    return FakeGitHub(
        {
            "/repos/acme/calm/dependabot/alerts": [alert("low", 3)],
            "/repos/acme/hot/dependabot/alerts": [
                alert("high", 40),
                alert("moderate", 2),
            ],
            "/repos/acme/locked/dependabot/alerts": GitHubError(403, "Forbidden"),
            "/repos/acme/off/dependabot/alerts": GitHubError(
                403, "Dependabot alerts are disabled for this repository."
            ),
        }
    )


CONFIG = "projects: [{repo: acme/calm}, {repo: acme/locked}, {repo: acme/hot}]"


def test_counts_and_sorting(client):
    """Counts and sorting."""
    page = client(CONFIG, gh()).get("/").data.decode()
    # High alerts first, then the rest, and the repo we can't read at the bottom.
    assert page.index("acme/hot") < page.index("acme/calm") < page.index("acme/locked")
    assert '<span class="sev medium">1</span>' in page  # "moderate" counts as medium
    assert "No access" in page


def test_alert_order_and_sla():
    """Alert order and sla."""
    found = alerts(gh(), "acme/hot", {"high": 30})
    assert [a["severity"] for a in found] == ["high", "medium"]
    assert found[0]["days_open"] == 40
    assert found[0]["sla"] == 30


def test_dependabot_off_is_not_no_access(client):
    """A 403 that says alerts are disabled gets its own chip."""
    page = client("projects: [{repo: acme/off}]", gh()).get("/").data.decode()
    assert "Dependabot off" in page
    assert "No access" not in page
