"""Tests for link templates."""

import pytest
from test_project import gh

from devvantage.config import ConfigError
from devvantage.links import links

PROJECT = {"repo": "acme/web portal", "owner": "acme"}


def test_fills_in_repo_owner_and_name():
    """Placeholders are filled in and URL-encoded."""
    found = links({"Wiki": "https://w/{owner}/{name}?r={repo}"}, PROJECT)
    assert found == [
        {"label": "Wiki", "url": "https://w/acme/web%20portal?r=acme/web%20portal"}
    ]


def test_unknown_placeholder_is_a_config_error():
    """A typo in a placeholder says which link is wrong."""
    with pytest.raises(ConfigError, match="Wiki"):
        links({"Wiki": "https://w/{nmae}"}, PROJECT)


def test_only_web_links():
    """No javascript: or other schemes."""
    with pytest.raises(ConfigError, match="https://"):
        links({"Bad": "javascript:alert(1)"}, PROJECT)


def test_links_shown_on_project_page(client):
    """Configured links appear on the Project page, escaped."""
    config = 'projects: [{repo: acme/web}]\nlinks: {Docs: "https://d/{name}?a=1&b=<2>"}'
    page = client(config, gh()).get("/project/acme/web").data.decode()
    assert 'href="https://d/web?a=1&amp;b=&lt;2&gt;"' in page
    assert "Docs ↗" in page
