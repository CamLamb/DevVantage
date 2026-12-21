"""Tests for link templates."""

import pytest
from test_project import gh

from devvantage.config import ConfigError
from devvantage.links import links, pills

PROJECT = {"repo": "acme/web portal", "owner": "acme"}


def test_fills_in_repo_owner_and_name():
    """Placeholders are filled in and URL-encoded."""
    found = links({"Docs": {"Wiki": "https://w/{owner}/{name}?r={repo}"}}, PROJECT)
    url = "https://w/acme/web%20portal?r=acme/web%20portal"
    assert found == [{"group": "Docs", "links": [{"label": "Wiki", "url": url}]}]


def test_unknown_placeholder_is_a_config_error():
    """A typo in a placeholder says which link is wrong."""
    with pytest.raises(ConfigError, match="Wiki"):
        links({"Docs": {"Wiki": "https://w/{nmae}"}}, PROJECT)


def test_only_web_links():
    """No javascript: or other schemes."""
    with pytest.raises(ConfigError, match="https://"):
        links({"Docs": {"Bad": "javascript:alert(1)"}}, PROJECT)


def test_group_must_hold_label_url_pairs():
    """A flat label: url entry names the group that is wrong."""
    with pytest.raises(ConfigError, match="Docs"):
        links({"Docs": "https://d"}, PROJECT)


def test_links_shown_on_project_page(client):
    """Configured links appear grouped on the Project page, escaped."""
    config = 'projects: [{repo: acme/web}]\nlinks: {Docs: {Wiki: "https://d/{name}?a=1&b=<2>"}}'
    page = client(config, gh()).get("/project/acme/web").data.decode()
    assert 'href="https://d/web?a=1&amp;b=&lt;2&gt;"' in page
    assert "<h3>Docs</h3>" in page


def test_pills_fill_placeholders_and_check_scheme():
    """Pills use the same placeholders and https check as links."""
    assert pills({"datadog": "https://d/{name}"}, PROJECT) == [
        {"label": "datadog", "url": "https://d/web%20portal"}
    ]
    with pytest.raises(ConfigError, match="`pills` entry bad"):
        pills({"bad": "javascript:alert(1)"}, PROJECT)


def test_pills_shown_after_repo_pill(client):
    """The repo pill comes first, then the configured ones, escaped."""
    config = (
        'projects: [{repo: acme/web}]\npills: {datadog: "https://d/{name}?a=1&b=<2>"}'
    )
    page = client(config, gh()).get("/project/acme/web").data.decode()
    assert page.index("repo:") < page.index('href="https://d/web?a=1&amp;b=&lt;2&gt;"')
