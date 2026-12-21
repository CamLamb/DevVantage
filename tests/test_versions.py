import pytest

from conftest import FakeGitHub
from devvantage.github import GitHubError
from devvantage.versions import below, packages, python_version

SBOM = {
    "sbom": {
        "packages": [
            {"name": "pip:django", "versionInfo": "5.1.4"},
            {"name": "pip:wagtail", "versionInfo": ">=7.0"},
            {"name": "pip:requests"},
        ]
    }
}
CONFIG = "projects: [{repo: acme/web}, {repo: acme/bad}]\nwatch: [django, wagtail]\nminimums: {python: '3.12', django: '5.2'}"


def gh():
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
    assert below(value, minimum) is expected


def test_requires_python_takes_the_lower_bound():
    fake = FakeGitHub(
        files={"a/b": {"pyproject.toml": '[project]\nrequires-python = "<4,>=3.12"\n'}}
    )
    assert python_version(fake, "a/b") == ("3.12", "pyproject.toml requires-python")


def test_sbom_keeps_exact_versions_only():
    assert packages(gh(), "acme/web") == {"django": "5.1.4"}


def test_home_flags_versions(client):
    page = client(CONFIG, gh()).get("/").data.decode()
    assert '<span class="flag mono red">3.11.9</span>' in page
    assert '<span class="flag mono red">5.1.4</span>' in page
    assert "min 3.12" in page


def test_one_bad_repo_does_not_break_home(client):
    response = client(CONFIG, gh()).get("/")
    assert response.status_code == 200
    assert "Couldn&#39;t read versions" in response.data.decode()


def test_project_versions_without_dependency_graph(client):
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
    assert "Turn on the dependency graph" in page
    assert "GitHub dependency graph" in page
