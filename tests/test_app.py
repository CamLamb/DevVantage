import urllib.error
import urllib.request

from conftest import FakeGitHub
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


def test_setup_without_token(client):
    assert b"No token" in client("").get("/").data


def test_rejects_other_hosts(client):
    c = client("", FakeGitHub())
    assert c.get("/", headers={"Host": "evil.example:8765"}).status_code == 400
    assert c.get("/", headers={"Host": "localhost:8765"}).status_code == 200


def test_discover_org_skips_archived_and_forks(client):
    page = client("discover: [{org: acme}]", FakeGitHub(ORG)).get("/").data
    assert b"acme/web" in page
    assert b"acme/api" in page
    assert b"acme/old" not in page
    assert b"acme/fork" not in page


def test_discover_team_plus_projects(client):
    yaml = "discover: [{org: acme, team: platform}]\nprojects: [{repo: other/x}]"
    page = client(yaml, FakeGitHub(ORG)).get("/").data
    assert b"acme/api" in page
    assert b"other/x" in page
    assert b"acme/web" not in page


def test_discover_topic(client):
    page = (
        client("discover: [{org: acme, topics: [web]}]", FakeGitHub(ORG)).get("/").data
    )
    assert b"acme/web" in page
    assert b"acme/api" not in page


def test_discover_error_is_shown(client):
    gh = FakeGitHub({"/orgs/nobody/repos": GitHubError(404, "Not Found")})
    assert b"Couldn" in client("discover: [{org: nobody}]", gh).get("/").data


def test_bad_config_is_explained(client):
    assert b"should be a list" in client("discover: acme", FakeGitHub()).get("/").data
    assert (
        b"owner/name" in client("projects: [{repo: web}]", FakeGitHub()).get("/").data
    )
    assert b"needs an org" in client("discover: [acme]", FakeGitHub()).get("/").data


def test_own_user_includes_private_repos(client):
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
    def offline(*args, **kwargs):
        raise urllib.error.URLError("no network")

    monkeypatch.setattr(urllib.request, "urlopen", offline)
    page = client("", GitHub("token")).get("/").data
    assert b"no network" in page
