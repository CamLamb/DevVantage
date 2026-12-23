"""Tests for the `hide:` list: hidden features are not shown and not fetched."""

import pytest
from conftest import FakeGitHub

from devvantage import config as cfg

REPO = "/repos/acme/a"
ROUTES = {
    f"{REPO}/dependabot/alerts": [],
    f"{REPO}/code-scanning/alerts": [{}],
    f"{REPO}/secret-scanning/alerts": [],
    f"{REPO}/releases/latest": {
        "tag_name": "v1",
        "published_at": "2026-01-01T00:00:00Z",
        "html_url": "https://github.com/acme/a/releases/v1",
    },
    f"{REPO}/pulls": [],
    f"{REPO}/contents/.github/CODEOWNERS": {"content": ""},
    REPO: {"default_branch": "main"},
    f"{REPO}/actions/runs": {"workflow_runs": []},
}


def calls(client, hide, page):
    """Paths fetched for a page with this `hide:` list."""
    gh = FakeGitHub(ROUTES)
    text = f"hide: {hide}\nprojects: [{{repo: acme/a}}]"
    client(text, gh).get(page)
    return " ".join(gh.calls)


def test_nothing_hidden_by_default(client):
    """With no `hide:`, every feature is fetched."""
    seen = calls(client, "[]", "/project/acme/a")
    for part in ("releases", "code-scanning", "secret-scanning", "pulls", "actions"):
        assert part in seen


@pytest.mark.parametrize(
    ("name", "part"),
    [
        ("release", "releases"),
        ("code", "code-scanning"),
        ("secrets", "secret-scanning"),
        ("pulls", "/pulls"),
        ("codeowners", "CODEOWNERS"),
        ("ci", "actions"),
    ],
)
def test_hidden_features_make_no_calls(client, name, part):
    """A hidden feature's GitHub endpoint is never asked for."""
    assert part not in calls(client, f"[{name}]", "/project/acme/a")
    if name in ("release", "code", "secrets"):
        assert part not in calls(client, f"[{name}]", "/")


def test_project_page_drops_hidden_sections(client):
    """Hidden cards are gone from the Project page; Dependabot stays."""
    gh = FakeGitHub(ROUTES)
    c = client("hide: [release, ci, secrets]\nprojects: [{repo: acme/a}]", gh)
    page = c.get("/project/acme/a").data.decode()
    assert "Latest release" not in page
    assert "Latest CI" not in page
    assert "Secret scanning" not in page
    assert "Code scanning" in page
    assert "Dependabot alerts" in page


def test_home_column_goes_only_when_every_row_hides_it(client):
    """A column disappears when all rows hide it; with one repo it is gone."""
    gh = FakeGitHub({**ROUTES, "/repos/acme/b/dependabot/alerts": []})
    c = client("hide: [release]\nprojects: [{repo: acme/a}, {repo: acme/b}]", gh)
    home = c.get("/").data.decode()
    assert "<th>Release</th>" not in home
    assert "<th>Code</th>" in home


def test_unknown_name_is_a_config_error(tmp_path):
    """The error names the key and the bad name."""
    path = tmp_path / "c.yaml"
    path.write_text("hide: [dependabot]")
    with pytest.raises(cfg.ConfigError, match="`hide`.*dependabot"):
        cfg.load(str(path))


def test_watch_names_can_be_hidden(tmp_path):
    """`python` and `watch:` names are valid."""
    path = tmp_path / "c.yaml"
    path.write_text("watch: [django]\nhide: [python, django]")
    assert cfg.load(str(path))["hide"] == ["python", "django"]


def test_versions_section_goes_when_every_version_is_hidden(client):
    """No empty Versions table when python and all watched packages are hidden."""
    gh = FakeGitHub(ROUTES)
    c = client("hide: [python]\nprojects: [{repo: acme/a}]", gh)
    assert "<h2>Versions" not in c.get("/project/acme/a").data.decode()
