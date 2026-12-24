"""Tests for link templates."""

import re

import pytest
from test_project import gh

from devvantage.config import ConfigError, load
from devvantage.links import links, team_links

PROJECT = {"repo": "acme/web portal", "owner": "acme"}


def test_fills_in_repo_owner_and_name():
    """Placeholders are filled in and URL-encoded."""
    card, pills = links(
        {"Docs": {"Wiki": "https://w/{owner}/{name}?r={repo}"}}, PROJECT, {}
    )
    url = "https://w/acme/web%20portal?r=acme/web%20portal"
    assert card == [{"group": "Docs", "links": [{"label": "Wiki", "url": url}]}]
    assert pills == []


def test_unknown_placeholder_is_a_config_error():
    """A typo in a placeholder says which link is wrong."""
    with pytest.raises(ConfigError, match="Wiki"):
        links({"Docs": {"Wiki": "https://w/{nmae}"}}, PROJECT, {})


def test_only_web_links():
    """No javascript: or other schemes."""
    with pytest.raises(ConfigError, match="https://"):
        links({"Docs": {"Bad": "javascript:alert(1)"}}, PROJECT, {})


def test_group_must_hold_label_url_pairs():
    """A flat label: url entry names the group that is wrong."""
    with pytest.raises(ConfigError, match="Docs"):
        links({"Docs": "https://d"}, PROJECT, {})


def test_links_shown_on_project_page(client):
    """Configured links appear grouped on the Project page, escaped."""
    config = 'projects: [{repo: acme/web}]\nlinks: {Docs: {Wiki: "https://d/{name}?a=1&b=<2>"}}'
    page = client(config, gh()).get("/project/acme/web").data.decode()
    assert 'href="https://d/web?a=1&amp;b=&lt;2&gt;"' in page
    assert "<h3>Docs</h3>" in page


def test_pill_flag_moves_a_link_out_of_the_card():
    """`pill: true` makes a header pill; a group left empty is skipped."""
    groups = {"Datadog": {"datadog": {"url": "https://d/{name}", "pill": True}}}
    assert links(groups, PROJECT, {}) == (
        [],
        [{"label": "datadog", "url": "https://d/web%20portal"}],
    )


def test_pill_needs_a_url():
    """A mapping without `url` names the link that is wrong."""
    with pytest.raises(ConfigError, match="datadog"):
        links({"Datadog": {"datadog": {"pill": True}}}, PROJECT, {})


def test_pills_shown_after_repo_pill(client):
    """The repo pill comes first, then the pills, escaped; the card keeps the rest."""
    config = (
        "projects: [{repo: acme/web}]\n"
        'links: {Docs: {Wiki: "https://w", dd: {url: "https://d/{name}?a=1&b=<2>", pill: true}}}'
    )
    page = client(config, gh()).get("/project/acme/web").data.decode()
    assert page.index("repo:") < page.index('href="https://d/web?a=1&amp;b=&lt;2&gt;"')
    assert "<h3>Docs</h3>" in page


def test_team_links_shown_on_home(client):
    """`team_links` make a Links card on Home with fixed URLs, escaped; none without it."""
    config = 'projects: [{repo: acme/web}]\nteam_links: {Tools: {Status: "https://s.example/?a=1&b=<2>"}}'
    page = client(config, gh()).get("/").data.decode()
    assert 'href="https://s.example/?a=1&amp;b=&lt;2&gt;"' in page
    assert "<h3>Tools</h3>" in page
    page = client("projects: [{repo: acme/web}]", gh()).get("/").data.decode()
    assert 'class="links team"' not in page


def test_team_links_reject_placeholders():
    """Home links have no repo to fill in, so a placeholder is a config error."""
    with pytest.raises(ConfigError, match="Wiki"):
        team_links({"Docs": {"Wiki": "https://w/{name}"}})


def test_many_team_links_start_collapsed(client):
    """A long list starts closed, with a count, so it doesn't push the page down."""
    few = 'team_links: {T: {A: "https://a", B: "https://b"}}'
    many = (
        "team_links: {T: {"
        + ", ".join(f'L{i}: "https://x/{i}"' for i in range(9))
        + "}}"
    )
    page = client(f"projects: [{{repo: acme/web}}]\n{few}", gh()).get("/").data.decode()
    assert "<details open>" in page
    assert "(2)" in page
    page = (
        client(f"projects: [{{repo: acme/web}}]\n{many}", gh()).get("/").data.decode()
    )
    assert "<details>" in page
    assert "(9)" in page


def test_project_links_join_the_shared_ones():
    """A project's own links add to the shared ones; a shared group name holds both."""
    own = {"Docs": {"Runbook": "https://r/{name}"}, "Ops": {"Pager": "https://p"}}
    card, _ = links({"Docs": {"Wiki": "https://w"}}, {**PROJECT, "links": own}, {})
    assert [(g["group"], [x["label"] for x in g["links"]]) for g in card] == [
        ("Docs", ["Wiki", "Runbook"]),
        ("Ops", ["Pager"]),
    ]


def test_project_links_must_be_groups():
    """A project's `links` that isn't groups of label: url pairs is a config error."""
    with pytest.raises(ConfigError, match="project's `links`"):
        links({}, {**PROJECT, "links": ["https://x"]}, {})


def test_project_links_shown_on_that_project_only(client):
    """A project's own links appear on its page and not on another project's."""
    config = 'projects: [{repo: acme/web, links: {Docs: {Runbook: "https://r"}}}, {repo: acme/api}]'
    app = client(config, gh())
    assert 'href="https://r"' in app.get("/project/acme/web").data.decode()
    assert 'href="https://r"' not in app.get("/project/acme/api").data.decode()


def test_var_falls_back_to_shared_value_and_can_be_overridden():
    """A shared `vars` value (can use {name}) applies unless the project sets its own."""
    groups = {"Ops": {"Svc": "https://s/{service}"}}
    shared = {"service": "{name}"}
    plain = links(groups, PROJECT, shared)[0][0]["links"][0]["url"]
    own = links(groups, {**PROJECT, "vars": {"service": "new-value"}}, shared)
    assert plain == "https://s/web%20portal"
    assert own[0][0]["links"][0]["url"] == "https://s/new-value"


def test_var_can_use_a_var_defined_above_it():
    """A variable follows another one, including a project's override of it."""
    groups = {"Ops": {"Svc": "https://s/{web}"}}
    shared = {"service": "{name}", "web": "{service}-web"}
    plain = links(groups, PROJECT, shared)[0][0]["links"][0]["url"]
    own = links(groups, {**PROJECT, "vars": {"service": "svc-1"}}, shared)
    assert plain == "https://s/web%20portal-web"
    assert own[0][0]["links"][0]["url"] == "https://s/svc-1-web"


def test_var_using_one_defined_below_it_is_an_error_naming_it():
    """The error names the variable at fault."""
    with pytest.raises(ConfigError, match="`vars` entry web"):
        links({}, PROJECT, {"web": "{service}", "service": "x"})


def test_var_with_no_value_for_a_project_is_a_config_error():
    """A variable only some projects define is an error on the others, naming the link."""
    with pytest.raises(ConfigError, match="Svc"):
        links({"Ops": {"Svc": "https://s/{service}"}}, PROJECT, {})


def test_var_on_project_page(client):
    """A project's `vars` override the shared default on its own page only."""
    config = (
        'vars: {service: "{name}"}\n'
        'links: {Ops: {Svc: "https://s/{service}"}}\n'
        "projects: [{repo: acme/web, vars: {service: new-value}}, {repo: acme/api}]"
    )
    app = client(config, gh())
    assert 'href="https://s/new-value"' in app.get("/project/acme/web").data.decode()
    assert 'href="https://s/api"' in app.get("/project/acme/api").data.decode()


@pytest.mark.parametrize("path", ["/", "/project/acme/web"])
def test_outside_links_open_in_new_tab(client, path):
    """Links open in a new tab by default; DevVantage's own pages stay in this one."""
    config = 'projects: [{repo: acme/web, links: {Docs: {Wiki: "https://w"}}}]'
    page = client(config, gh()).get(path).data.decode()
    assert '<base target="_blank">' in page
    for tag in re.findall(r"<a\b[^>]*>", page):
        assert ('href="/' in tag) == ('target="_self"' in tag), tag


def test_group_links_join_between_shared_and_own():
    """Shared, then the group's, then the project's; a repeated label shows once, the last winning."""
    shared = {"Docs": {"Wiki": "https://w", "Runbook": "https://shared"}}
    group = {"Docs": {"Runbook": "https://group"}, "Ops": {"Pager": "https://p"}}
    own = {"Docs": {"Runbook": "https://own"}}
    card, _ = links(shared, {**PROJECT, "links": own}, {}, group)
    assert [
        (g["group"], [(x["label"], x["url"]) for x in g["links"]]) for g in card
    ] == [
        ("Docs", [("Wiki", "https://w"), ("Runbook", "https://own")]),
        ("Ops", [("Pager", "https://p")]),
    ]


def test_group_links_shown_for_that_group_only(client):
    """A group's links appear on its repos' pages and not on other repos', and Home is unchanged."""
    config = (
        "projects: [{repo: acme/web}, {repo: acme/api}]\n"
        'groups: {Platform: {repos: [web], links: {Docs: {Runbook: "https://r/{name}"}}}}'
    )
    app = client(config, gh())
    assert 'href="https://r/web"' in app.get("/project/acme/web").data.decode()
    assert "https://r/" not in app.get("/project/acme/api").data.decode()
    assert "https://r/" not in app.get("/").data.decode()


def test_group_links_must_be_groups(tmp_path):
    """A group's `links` that isn't groups of label: url pairs is a config error."""
    path = tmp_path / "devvantage.yaml"
    path.write_text("groups: {Platform: {repos: [web], links: [x]}}")
    with pytest.raises(ConfigError, match="Platform"):
        load(str(path))


SHA = "a" * 40
SHA_LINKS = {"Build": {"Commit": "https://c/{repo}/{sha}", "Docs": "https://d/{name}"}}


def test_sha_is_the_latest_commit_on_the_default_branch():
    """{sha} is filled in, and works inside a var."""
    card, _ = links(SHA_LINKS, PROJECT, {"build": "b-{sha}"}, None, lambda: SHA)
    assert card[0]["links"][0]["url"] == f"https://c/acme/web%20portal/{SHA}"
    shared = {"Build": {"X": "https://x/{build}"}}
    assert links(shared, PROJECT, {"build": "b-{sha}"}, None, lambda: SHA)[0] == [
        {"group": "Build", "links": [{"label": "X", "url": f"https://x/b-{SHA}"}]}
    ]


def test_sha_is_fetched_only_when_used():
    """No {sha} anywhere means no fetch."""

    def boom():
        raise AssertionError

    links({"Docs": {"Wiki": "https://w/{name}"}}, PROJECT, {}, None, boom)


def test_links_using_sha_are_dropped_when_unreadable():
    """Only the links (and vars) that use {sha} go; the rest stay."""
    card, _ = links(SHA_LINKS, PROJECT, {"build": "b-{sha}"}, None)
    assert [x["label"] for x in card[0]["links"]] == ["Docs"]


def test_sha_on_project_page_and_404(client):
    """The page fetches HEAD once; a 404 drops the link without a 500."""
    config = 'projects: [{repo: acme/web}]\nlinks: {Build: {Commit: "https://c/{sha}"}}'
    ok = gh()
    ok.routes["/repos/acme/web/commits/HEAD"] = {"sha": SHA}
    assert (
        f'href="https://c/{SHA}"'
        in client(config, ok).get("/project/acme/web").data.decode()
    )
    page = client(config, gh()).get("/project/acme/web")
    assert page.status_code == 200
    assert b"https://c/" not in page.data


def test_home_makes_no_commits_call(client):
    """Home never asks for the latest commit."""
    config = 'projects: [{repo: acme/web}]\nlinks: {Build: {Commit: "https://c/{sha}"}}'
    fake = gh()
    client(config, fake).get("/")
    assert not any("/commits/" in c for c in fake.calls)
