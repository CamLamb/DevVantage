from devvantage import lockfiles
from devvantage.models import below, version_tuple

POETRY = """
[[package]]
name = "Django"
version = "5.1.4"

[[package]]
name = "wagtail"
version = "7.4.1"

[metadata]
lock-version = "2.1"
"""

UV = """
version = 1
[[package]]
name = "django"
version = "5.2.1"
source = { registry = "https://pypi.org/simple" }
"""

REQS = """
# comment
Django==4.2.11 ; python_version >= "3.10"
requests[socks]==2.32.3
-e ./local
gunicorn>=22
"""


def test_version_tuple():
    assert version_tuple("3.12.4") == (3, 12, 4)
    assert version_tuple("v24") == (24,)
    assert version_tuple("python-3.11.9") == (3, 11, 9)
    assert version_tuple("latest") == ()


def test_below_compares_only_minimum_parts():
    assert below("3.11.9", "3.12")
    assert not below("3.12.0", "3.12")
    assert not below("3.13", "3.12")
    assert below("22.1.0", "24")
    assert not below("anything", "3.12")


def test_poetry_and_uv_and_requirements():
    assert lockfiles.parse_poetry_lock(POETRY) == {"django": "5.1.4", "wagtail": "7.4.1"}
    assert lockfiles.parse_uv_lock(UV) == {"django": "5.2.1"}
    assert lockfiles.parse_requirements(REQS) == {"django": "4.2.11", "requests": "2.32.3"}


def test_detect_prefers_real_lockfiles():
    assert lockfiles.detect_lockfiles(["README.md", "poetry.lock", "requirements.txt"]) == ["poetry.lock"]
    assert lockfiles.detect_lockfiles(["requirements-dev.txt", "requirements.txt"]) == [
        "requirements-dev.txt",
        "requirements.txt",
    ]
    assert lockfiles.detect_lockfiles(["setup.py"]) == []


def test_read_packages_first_file_wins():
    files = {"a/poetry.lock": POETRY, "requirements.txt": REQS}
    out = lockfiles.read_packages(files.get, ["a/poetry.lock", "requirements.txt"])
    assert out["django"].value == "5.1.4"
    assert out["django"].source == "a/poetry.lock"
    assert out["requests"].source == "requirements.txt"


def test_python_first_match_wins_and_flags_mismatch():
    files = {
        ".python-version": "3.12.4\n",
        "pyproject.toml": '[project]\nrequires-python = ">=3.11,<4"\n',
        "Dockerfile": "FROM python:3.12-slim\n",
    }
    version, note = lockfiles.pick_runtime("python", lockfiles.python_candidates(files.get))
    assert version.value == "3.12.4" and version.source == ".python-version"
    assert "pyproject.toml" in note and "Dockerfile" not in note


def test_node_sources():
    files = {"package.json": '{"engines": {"node": ">=22"}}', ".nvmrc": "v24.1.0\n"}
    version, note = lockfiles.pick_runtime("node", lockfiles.node_candidates(files.get))
    assert version.value == "24.1.0" and version.source == ".nvmrc"
    assert note and "22" in note


def test_no_runtime():
    assert lockfiles.pick_runtime("python", []) == (None, None)
