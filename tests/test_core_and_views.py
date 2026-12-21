from datetime import datetime, timedelta, timezone

from devvantage import core, views
from devvantage.config import ConfigLoader
from devvantage.github import GitHubError
from devvantage.server import App


def iso(days_ago):
    return (datetime.now(timezone.utc) - timedelta(days=days_ago)).isoformat().replace("+00:00", "Z")


def alert(sev, pkg, days):
    return {
        "html_url": f"https://github.com/acme/web/security/dependabot/{pkg}",
        "created_at": iso(days),
        "dependency": {"package": {"name": pkg, "ecosystem": "pip"}},
        "security_advisory": {"severity": sev, "ghsa_id": f"GHSA-{pkg}", "summary": f"<b>{pkg}</b> bug"},
    }


BASE = {
    "github": {"org": "acme"},
    "watch": {"pypi": ["django"]},
    "minimums": {"python": "3.12", "django": "5.2"},
    "sla_days": {"critical": 7, "high": 30},
}


def make_gh(fake):
    gh = fake(
        routes={
            "/user": {"login": "me"},
            "/orgs/acme/repos": [
                {"full_name": "acme/web", "topics": ["web"]},
                {"full_name": "acme/api", "topics": []},
                {"full_name": "acme/old", "archived": True},
                {"full_name": "acme/forked", "fork": True},
            ],
            "/orgs/acme/teams/platform/repos": [{"full_name": "acme/api"}],
            "/repos/acme/web/dependabot/alerts": [alert("critical", "django", 10), alert("moderate", "pillow", 3)],
            "/repos/acme/api/dependabot/alerts": GitHubError(403, "Forbidden", "/repos/acme/api/dependabot/alerts"),
            "/repos/acme/web": {"default_branch": "main"},
            "/repos/acme/web/pulls": [
                {"number": 7, "title": "Bump <x>", "user": {"login": "dependabot"}, "html_url": "https://github.com/acme/web/pull/7", "created_at": iso(2)}
            ],
            "/repos/acme/web/actions/runs": {"workflow_runs": [
                {"name": "CI", "status": "completed", "conclusion": "success", "html_url": "https://github.com/acme/web/actions/runs/1", "created_at": iso(1)}
            ]},
        },
        files={
            "acme/web": {".python-version": "3.11.9\n", "poetry.lock": '[[package]]\nname = "Django"\nversion = "5.2.3"\n'},
            "acme/api": {"uv.lock": '[[package]]\nname = "django"\nversion = "4.2.1"\n'},
        },
    )
    return gh


def test_discover_org_skips_archived_and_forks(fake, config):
    gh = make_gh(fake)
    projects, errors = core.discover(gh, config({**BASE, "discover": [{"org": "acme"}]}))
    assert sorted(p.repo for p in projects) == ["acme/api", "acme/web"]
    assert errors == []


def test_discover_team_and_topic(fake, config):
    gh = make_gh(fake)
    team, _ = core.discover(gh, config({**BASE, "discover": [{"team": "platform"}]}))
    assert [p.repo for p in team] == ["acme/api"]
    topic, _ = core.discover(gh, config({**BASE, "discover": [{"org": "acme", "topics": ["web"]}]}))
    assert [p.repo for p in topic] == ["acme/web"]


def test_config_detail_merges_with_discovered(fake, config):
    gh = make_gh(fake)
    c = config({**BASE, "discover": [{"org": "acme"}], "exclude": ["api"],
                "projects": [{"name": "Web portal", "repo": "web", "environments": [{"name": "Production", "url": "https://x"}]}]})
    projects, _ = core.discover(gh, c)
    assert [(p.name, p.repo) for p in projects] == [("Web portal", "acme/web")]
    assert projects[0].environments[0].name == "Production"


def test_discover_error_is_reported(fake, config):
    gh = make_gh(fake)
    projects, errors = core.discover(gh, config({**BASE, "discover": [{"org": "nobody"}]}))
    assert projects == [] and "org nobody" in errors[0]


def test_home_report_sorted_and_flagged(fake, config):
    gh = make_gh(fake)
    c = config({**BASE, "discover": [{"org": "acme"}]})
    projects, _ = core.discover(gh, c)
    reports = core.build_home(gh, c, projects)
    web, api = reports
    assert web.project.repo == "acme/web"  # critical alert sorts first
    assert web.count("critical") == 1 and web.count("medium") == 1
    assert {v.version.name: v.level for v in web.versions} == {"python": "bad", "django": "ok"}
    assert api.alerts_error.startswith("No access to Dependabot")
    assert {v.version.name: v.level for v in api.versions} == {"django": "bad"}
    assert web.alerts[0].over_sla  # 10 days open, 7 day SLA

    html = views.home(c, reports)
    assert "No access" in html and "python 3.11.9" in html


def test_project_page_escapes_and_links(fake, config):
    gh = make_gh(fake)
    c = config({**BASE, "projects": [{"repo": "web", "links": [{"name": "Docs", "url": "javascript:alert(1)"}]}]})
    report = core.build_report(gh, c, c.projects[0], detail=True)
    html = views.project(c, report, list(c.projects))
    assert "Bump &lt;x&gt;" in html
    assert "&lt;b&gt;django&lt;/b&gt; bug" in html
    assert "javascript:" not in html
    assert "Success" in html and "Over by 3 days" in html


def test_app_shows_setup_without_token(tmp_path):
    from devvantage.github import GitHub

    path = tmp_path / "devvantage.yaml"
    path.write_text("github: {org: acme}\n")
    app = App(ConfigLoader(path), GitHub(None), "none")
    status, _, body = app.page("/f/home")
    assert status == 200 and b"set up" in body and b"No token" in body


def test_app_routes(fake, tmp_path):
    path = tmp_path / "devvantage.yaml"
    path.write_text("github: {org: acme}\ndiscover: true\nminimums: {python: '3.12'}\n")
    app = App(ConfigLoader(path), make_gh(fake), "test")
    assert b"Projects" in app.page("/f/home")[2]
    assert b"Open pull requests" in app.page("/f/project/web")[2]
    assert b"No project called" in app.page("/f/project/nope")[2]
    page = app.page("/project/web")[2]
    assert b'hx-get="/f/project/web"' in page
    assert app.page("/static/../server.py")[0] == 404


def test_token_not_in_repr():
    from devvantage.github import GitHub

    assert "secret" not in repr(GitHub("secret"))


def test_projects_tab_opens_first_project(fake, tmp_path):
    path = tmp_path / "devvantage.yaml"
    path.write_text("github: {org: acme}\ndiscover: true\n")
    app = App(ConfigLoader(path), make_gh(fake), "test")
    body = app.page("/f/projects")[2]
    assert b'<h2>api</h2>' in body and b"project-picker" in body
    assert b'data-tab="projects"' in app.page("/projects")[2]


def test_project_page_loads_shell_then_panels(fake, tmp_path):
    path = tmp_path / "devvantage.yaml"
    path.write_text("github: {org: acme}\ndiscover: true\nminimums: {python: '3.12'}\nsla_days: {critical: 7}\n")
    gh = make_gh(fake)
    app = App(ConfigLoader(path), gh, "test")
    gh.calls.clear()
    shell = app.page("/f/project/web")[2].decode()
    assert not any("dependabot" in c or "pulls" in c or "contents" in c for c in gh.calls)
    for part in ("status", "alerts", "versions", "pulls"):
        assert f'hx-get="/f/project/web/{part}"' in shell
    assert "Success" in app.page("/f/project/web/status")[2].decode()
    assert "Over by 3 days" in app.page("/f/project/web/alerts")[2].decode()
    assert "Below minimum" in app.page("/f/project/web/versions")[2].decode()
    assert "Bump &lt;x&gt;" in app.page("/f/project/web/pulls")[2].decode()
    assert "No access to Dependabot" in app.page("/f/project/api/alerts")[2].decode()
    assert "Could not load pull requests" in app.page("/f/project/api/pulls")[2].decode()
