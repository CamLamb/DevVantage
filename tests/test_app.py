"""Sign-in, setup, host checks and repo discovery."""

import datetime
import io
import urllib.error
import urllib.request
from importlib.metadata import version

import pytest
from conftest import FakeGitHub

from devvantage import app as app_module
from devvantage.github import GitHub, GitHubError

ORG = {
    "/orgs/acme/repos": [
        {"name": "web", "full_name": "acme/web", "topics": ["web"]},
        {"name": "api", "full_name": "acme/api"},
        {"name": "old", "full_name": "acme/old", "archived": True},
        {"name": "fork", "full_name": "acme/fork", "fork": True},
    ],
    "/orgs/acme/teams/platform/repos": [{"name": "api", "full_name": "acme/api"}],
}


class FakeResponse(io.BytesIO):
    """An HTTP response with an empty JSON body."""

    def __init__(self):
        """Hold an empty JSON object."""
        super().__init__(b"{}")
        self.headers = {}

    def __enter__(self):
        """Act as a context manager."""
        return self


def test_setup_without_token(client):
    """Setup without token."""
    assert b"No token" in client("").get("/").data


def test_rejects_other_hosts(client):
    """Rejects other hosts."""
    c = client("", FakeGitHub())
    assert c.get("/", headers={"Host": "evil.example:8765"}).status_code == 400
    assert c.get("/", headers={"Host": "localhost:8765"}).status_code == 200


def test_discover_org_skips_archived_and_forks(client):
    """Discover org skips archived and forks."""
    page = client("discover: [{org: acme}]", FakeGitHub(ORG)).get("/").data
    assert b"acme/web" in page
    assert b"acme/api" in page
    assert b"acme/old" not in page
    assert b"acme/fork" not in page


def test_discover_team_plus_projects(client):
    """Discover team plus projects."""
    yaml = "discover: [{org: acme, team: platform}]\nprojects: [{repo: other/x}]"
    page = client(yaml, FakeGitHub(ORG)).get("/").data
    assert b"acme/api" in page
    assert b"other/x" in page
    assert b"acme/web" not in page


def test_discover_topic(client):
    """Discover topic."""
    page = (
        client("discover: [{org: acme, topics: [web]}]", FakeGitHub(ORG)).get("/").data
    )
    assert b"acme/web" in page
    assert b"acme/api" not in page


def test_discover_error_is_shown(client):
    """Discover error is shown."""
    gh = FakeGitHub({"/orgs/nobody/repos": GitHubError(404, "Not Found")})
    assert b"Couldn" in client("discover: [{org: nobody}]", gh).get("/").data


def test_bad_config_is_explained(client):
    """Bad config is explained."""
    assert b"should be a list" in client("discover: acme", FakeGitHub()).get("/").data
    assert (
        b"owner/name" in client("projects: [{repo: web}]", FakeGitHub()).get("/").data
    )
    assert b"needs an org" in client("discover: [acme]", FakeGitHub()).get("/").data


def test_own_user_includes_private_repos(client):
    """Own user includes private repos."""
    gh = FakeGitHub(
        {
            "/user/repos": [{"name": "secret", "full_name": "me/secret"}],
            "/users/someone/repos": [{"name": "pub", "full_name": "someone/pub"}],
        }
    )
    page = client("discover: [{user: me}, {user: someone}]", gh).get("/").data
    assert b"me/secret" in page
    assert b"someone/pub" in page


def test_offline_is_explained(client, monkeypatch):
    """Offline is explained."""

    def offline(*_args, **_kwargs):
        reason = "no network"
        raise urllib.error.URLError(reason)

    monkeypatch.setattr(urllib.request, "urlopen", offline)
    page = client("", GitHub("token")).get("/").data
    assert b"no network" in page


def test_home_has_one_table_per_owner(client):
    """Home has one table per owner."""
    cfg = "projects: [{repo: acme/web}, {repo: me/tool}, {repo: acme/api}]"
    page = client(cfg, FakeGitHub()).get("/").data
    assert page.count(b'<table class="home">') == 2
    assert b"<h2>acme</h2>" in page
    assert b"<h2>me</h2>" in page


def test_config_dir_flag(monkeypatch, tmp_path):
    """--config-dir picks the folder holding devvantage.yaml; the default is ~/.devvantage."""
    monkeypatch.setattr(app_module.app, "run", lambda **_: None)
    monkeypatch.setattr(app_module, "find_token", lambda: None)
    monkeypatch.setattr("sys.argv", ["devvantage", "--config-dir", str(tmp_path)])
    app_module.main()
    assert app_module.app.config["CONFIG"] == str(tmp_path / "devvantage.yaml")
    monkeypatch.setattr("sys.argv", ["devvantage"])
    app_module.main()
    assert app_module.app.config["CONFIG"].endswith("/.devvantage/devvantage.yaml")


def test_groups_make_subheadings(client):
    """Groups make subheadings, the first group wins, the rest go under Other."""
    yaml = "discover: [{org: acme}]\ngroups: {Core: [web], Also: [web, api]}"
    page = client(yaml, FakeGitHub(ORG)).get("/").data.decode()
    assert page.count('<tr class="group">') == 2
    assert page.index("Core") < page.index("acme/web") < page.index("Also")
    assert page.index("Also") < page.index("acme/api")
    assert "Other" not in page


def test_no_groups_no_subheadings(client):
    """No groups means no subheading rows."""
    page = client("discover: [{org: acme}]", FakeGitHub(ORG)).get("/").data
    assert b'class="group"' not in page


def test_header_shows_version(client):
    """Every page's header shows the running version."""
    page = client("projects: [{repo: acme/web}]", FakeGitHub()).get("/").text
    assert f"v{version('devvantage')}" in page


def test_group_names_matching_no_repo_are_reported(client):
    """A group entry that matches no repo shows a notice instead of failing silently."""
    yaml = "discover: [{org: acme}]\ngroups: {Core: [web, acme/nope]}"
    page = client(yaml, FakeGitHub(ORG)).get("/").data.decode()
    assert "Group Core: no repo called acme/nope" in page
    assert "no repo called web" not in page


def test_group_must_be_a_list(client):
    """A group written as a string is a config error, not silently split into letters."""
    page = client("groups: {Core: 'web, api'}", FakeGitHub(ORG)).get("/").data
    assert b"<code>Core</code> should be a list" in page


def test_github_data_is_cached_until_refresh():
    """Going back to Home reuses what we fetched; only Refresh asks GitHub again."""
    calls = []

    class Counting(GitHub):
        def _fetch(self, url):
            calls.append(url)
            return {"login": "me"}, ""

    gh = Counting("token")
    gh.get("/user")
    gh.get("/user")
    assert len(calls) == 1
    gh.clear()
    gh.get("/user")
    assert len(calls) == 2


def test_token_only_goes_to_api_github_com():
    """A look-alike host that merely starts with the API address is refused."""
    with pytest.raises(GitHubError, match="refusing"):
        GitHub("token")._fetch("https://api.github.com.example.org/x")


def test_group_row_sums_counts_and_skips_unchecked_repos(client):
    """A group row adds up its repos' alerts; repos that couldn't be checked add nothing."""
    alerts = [
        {
            "security_advisory": {"severity": "high"},
            "created_at": "2026-12-01T00:00:00+00:00",
        }
    ] * 3
    routes = {**ORG, "/repos/acme/web/dependabot/alerts": alerts}
    yaml = "discover: [{org: acme}]\ngroups: {Core: [web, api]}"
    page = client(yaml, FakeGitHub(routes)).get("/").data.decode()
    assert '<span class="sev high">3</span>' in page.split("acme/web")[0]


def test_init_copies_example_config_once(monkeypatch, tmp_path, capsys):
    """`init` makes the config folder and copies the example in, never overwriting."""
    folder = tmp_path / "new" / "dir"
    monkeypatch.setattr("sys.argv", ["devvantage", "--config-dir", str(folder), "init"])
    app_module.main()
    assert "discover:" in (folder / "devvantage.yaml").read_text()
    (folder / "devvantage.yaml").write_text("mine: true")
    app_module.main()
    assert (folder / "devvantage.yaml").read_text() == "mine: true"
    assert "already exists" in capsys.readouterr().out


def test_client_notes_when_data_was_first_fetched(monkeypatch):
    """Client notes when data was first fetched, and forgets it on clear."""
    gh = GitHub("t")
    assert gh.fetched_at is None
    monkeypatch.setattr(urllib.request, "urlopen", lambda *_a, **_k: FakeResponse())
    gh.get("/user")
    first = gh.fetched_at
    gh.get("/other")
    assert first is not None
    assert gh.fetched_at == first
    gh.clear()
    assert gh.fetched_at is None


def test_page_says_when_data_is_from(client):
    """Page says when data is from."""
    gh = FakeGitHub()
    gh.fetched_at = datetime.datetime(2026, 12, 22, 17, 58, tzinfo=datetime.UTC)
    page = client("", gh).get("/").data
    assert b"Data from GitHub as of" in page
    assert b"Data from GitHub as of" not in client("", FakeGitHub()).get("/").data


def test_pages_have_a_copy_as_menu(client):
    """Home and Project pages offer Confluence and Markdown copies."""
    c = client("projects: [{repo: acme/web}]", FakeGitHub())
    for url in ("/", "/project/acme/web"):
        page = c.get(url).data
        assert b'data-format="confluence"' in page
        assert b'data-format="markdown"' in page
        assert b"copy.js" in page
