"""Tests for versions."""

import pytest
from conftest import FakeGitHub

from devvantage.github import GitHub, GitHubError
from devvantage.versions import below, bounds, packages, python_version, versions

SBOM = {
    "sbom": {
        "packages": [
            {"name": "pip:django", "versionInfo": "5.1.4"},
            {"name": "pip:wagtail", "versionInfo": ">=7.0"},
            {"name": "pip:requests"},
            {"name": "pip:celery", "versionInfo": ">=4.2,<6,!=5.1"},
            {"name": "pip:junk", "versionInfo": "latest!"},
        ]
    }
}
CONFIG = "projects: [{repo: acme/web}, {repo: acme/bad}]\nwatch: [django, wagtail]\nminimums: {python: '3.12', django: '5.2'}"


def gh():
    """Gh."""
    return FakeGitHub(
        {
            "/repos/acme/web/dependency-graph/sbom": SBOM,
            "/repos/acme/web/dependabot/alerts": [],
            "/repos/acme/bad/dependency-graph/sbom": GitHubError(404, "Not Found"),
            "/repos/acme/bad/dependabot/alerts": [],
        },
        files={
            "acme/web": {".python-version": "3.11.9\n"},
            "acme/bad": {"pyproject.toml": "not [valid toml"},
        },
    )


@pytest.mark.parametrize(
    ("value", "minimum", "expected"),
    [
        ("3.11.9", "3.12", True),
        ("3.12.0", "3.12", False),
        ("3.13", "3.12", False),
        ("v22.1", "24", True),
        ("latest", "3.12", False),
    ],
)
def test_below(value, minimum, expected):
    """Below."""
    assert below(value, minimum) is expected


def test_requires_python_takes_the_lower_bound():
    """Requires python takes the lower bound."""
    fake = FakeGitHub(
        files={"a/b": {"pyproject.toml": '[project]\nrequires-python = "<4,>=3.12"\n'}}
    )
    assert python_version(fake, "a/b") == ("3.12", "pyproject.toml requires-python")


def test_python_source_order():
    """pyproject.toml wins, then .python-version, then .tool-versions."""
    pyproject = '[project]\nrequires-python = ">=3.12"\n'
    pin = "3.11.9\n"
    tools = "nodejs 20.1.0\npython 3.10.4\n"

    def found(**files):
        return python_version(FakeGitHub(files={"a/b": files}), "a/b")

    assert found(**{"pyproject.toml": pyproject, ".python-version": pin}) == (
        "3.12",
        "pyproject.toml requires-python",
    )
    assert found(**{".python-version": pin, ".tool-versions": tools}) == (
        "3.11.9",
        ".python-version",
    )
    assert found(**{".tool-versions": tools}) == ("3.10.4", ".tool-versions")


def test_sbom_marks_inexact_versions():
    """A range or blank version counts as present but unknown."""
    assert packages(gh(), "acme/web") == {
        "django": "5.1.4",
        "wagtail": ">=7.0",
        "requests": None,
        "celery": ">=4.2,<6,!=5.1",
        "junk": None,
    }


def test_unused_packages_show_a_dash(client):
    """Watched packages the repo doesn't use show a dash, not unknown."""
    yaml = "projects: [{repo: acme/web}]\nwatch: [django, flask]"
    page = client(yaml, gh()).get("/").data.decode()
    assert 'title="Not used by this repo"><span class="muted">–</span>' in page


def test_ranges_show_as_written(client):
    """A range shows its ends in the cell; the specifier and what it skips are in the tooltip."""
    page = client(CONFIG.replace("wagtail", "celery"), gh()).get("/").data.decode()
    assert '<span class="mono range">≥ 4.2, &lt; 6</span>' in page
    assert "Range from the dependency graph: &gt;=4.2,&lt;6,!=5.1\nSkips 5.1\n" in page
    assert "unknown" not in page.split("<tbody>")[1]


@pytest.mark.parametrize(
    ("spec", "shown"),
    [
        (">=7.0", "≥ 7.0"),
        (">=4.2,<6,!=5.1", "≥ 4.2, < 6"),
        (">3,<=4", "> 3, ≤ 4"),
        ("~=4.2", "≥ 4.2, < 5"),
        ("~=4.2.1", "≥ 4.2.1, < 4.3"),
        ("<6", "< 6"),
        ("==5.1.*", "==5.1.*"),
    ],
)
def test_bounds(spec, shown):
    """A range is boiled down to its ends."""
    assert bounds(spec) == shown


def test_range_is_checked_against_the_minimum(client):
    """A range is red if it rules out the team minimum, fine if it allows it."""
    config = "projects: [{repo: acme/web}]\nwatch: [wagtail, celery]\nminimums: {wagtail: '5.2', celery: '5.2'}"
    page = client(config, gh()).get("/").data.decode()
    assert "Range &gt;=7.0 doesn&#39;t allow the team minimum of 5.2" in page
    assert '<span class="flag mono red range">≥ 7.0</span>' in page
    assert "Range &gt;=4.2,&lt;6,!=5.1 allows the team minimum of 5.2" in page
    assert '<span class="mono range">≥ 4.2, &lt; 6</span>' in page


def test_blank_versions_show_a_dash(client):
    """A package without any version shows a dash with the reason, not amber unknown."""
    page = client(CONFIG.replace("wagtail", "requests"), gh()).get("/").data.decode()
    assert (
        'title="No exact version in the dependency graph"><span class="muted">–</span>'
        in page
    )


def test_home_flags_versions(client):
    """Home flags versions."""
    page = client(CONFIG, gh()).get("/").data.decode()
    assert '<span class="flag mono red">3.11.9</span>' in page
    assert '<span class="flag mono red">5.1.4</span>' in page
    assert "min 3.12" in page


def test_one_bad_repo_does_not_break_home(client):
    """One bad repo does not break home."""
    response = client(CONFIG, gh()).get("/")
    assert response.status_code == 200
    assert "Couldn&#39;t read versions" in response.data.decode()


def test_project_versions_without_dependency_graph(client):
    """Project versions without dependency graph."""
    page = (
        client(
            CONFIG + "\nprojects: [{repo: acme/bad}]",
            FakeGitHub(
                {
                    "/repos/acme/bad/dependency-graph/sbom": GitHubError(
                        404, "Not Found"
                    )
                },
                files={"acme/bad": {".python-version": "3.13\n"}},
            ),
        )
        .get("/project/acme/bad")
        .data.decode()
    )
    assert "Couldn&#39;t read the dependency graph" in page
    assert "GitHub dependency graph" in page
    assert "unknown" not in page.split("<tbody>")[1]


def test_disabled_graph_says_off(client):
    """Only a 'disabled' reply from GitHub is called off; the row gets the note."""
    gh_off = FakeGitHub(
        {
            "/repos/acme/bad/dependency-graph/sbom": GitHubError(
                403, "Dependency graph is disabled for this repository"
            )
        },
        files={"acme/bad": {".python-version": "3.13\n"}},
    )
    page = (
        client(CONFIG + "\nprojects: [{repo: acme/bad}]", gh_off).get("/").data.decode()
    )
    assert "Graph off" in page
    assert "unknown" not in page.split("<tbody>")[1]


def test_unreadable_graph_says_no_access(client):
    """A 404 could be a token or GitHub problem, so the row note doesn't say off."""
    broken = FakeGitHub(
        {"/repos/acme/bad/dependency-graph/sbom": GitHubError(404, "Not Found")},
        files={"acme/bad": {".python-version": "3.13\n"}},
    )
    page = (
        client(CONFIG + "\nprojects: [{repo: acme/bad}]", broken).get("/").data.decode()
    )
    assert "No graph access" in page
    assert "Graph off" not in page


def test_package_names_match_the_pep_503_way():
    """Django_Extensions in the graph matches django-extensions in watch."""
    fake = FakeGitHub(
        {
            "/repos/a/b/dependency-graph/sbom": {
                "sbom": {
                    "packages": [
                        {"name": "pip:Django_Extensions", "versionInfo": "3.2.3"}
                    ]
                }
            }
        }
    )
    assert packages(fake, "a/b") == {"django-extensions": "3.2.3"}


def test_missing_files_are_cached():
    """A 404 for .python-version isn't fetched again on the next page load."""
    calls = []

    class Counting(GitHub):
        def _fetch(self, url):
            calls.append(url)
            raise GitHubError(404, "Not Found")

    fake = Counting("token")
    assert fake.read_file("a/b", ".python-version") is None
    assert fake.read_file("a/b", ".python-version") is None
    assert len(calls) == 1


def test_no_python_version_shows_a_dash(client):
    """No python file means a dash, not an amber unknown."""
    page = (
        client("projects: [{repo: acme/bare}]", FakeGitHub({})).get("/").data.decode()
    )
    assert "unknown" not in page.split("<tbody>")[1]
    assert '<span class="muted">–</span>' in page


LOCK = '[[package]]\nname = "Wagtail"\nversion = "7.1.2"\n\n[[package]]\nname = "django"\nversion = "5.0.1"\n'


@pytest.mark.parametrize("lockname", ["uv.lock", "poetry.lock"])
def test_lockfile_fills_in_ranges_and_blanks(lockname):
    """uv.lock or poetry.lock gives the exact version where the graph has a range or nothing."""
    fake = gh()
    fake.routes["/repos/acme/web/contents/" + lockname] = FakeGitHub(
        files={"acme/web": {lockname: LOCK}}
    ).routes[f"/repos/acme/web/contents/{lockname}"]
    config = {"watch": ["django", "wagtail", "requests"], "minimums": {}}
    found = {v["name"]: v for v in versions(fake, {"repo": "acme/web"}, config)}
    assert (found["wagtail"]["value"], found["wagtail"]["source"]) == (
        "7.1.2",
        lockname,
    )
    # An exact graph version wins over the lockfile.
    assert (found["django"]["value"], found["django"]["source"]) == (
        "5.1.4",
        "GitHub dependency graph",
    )
    assert found["requests"]["level"] == "none"  # not in the lockfile either


def test_malformed_lockfile_keeps_graph_versions():
    """A broken lockfile is ignored; the graph's versions still show."""
    fake = gh()
    fake.routes.update(
        FakeGitHub(files={"acme/web": {"uv.lock": "not [valid"}}).routes
        | {"/repos/acme/web/contents/": [{"name": "uv.lock"}]}
    )
    config = {"watch": ["django", "wagtail"], "minimums": {}}
    found = {v["name"]: v for v in versions(fake, {"repo": "acme/web"}, config)}
    assert found["django"]["value"] == "5.1.4"
    assert found["wagtail"]["source"] == "GitHub dependency graph"
