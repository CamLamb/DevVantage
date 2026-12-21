"""Reading package and runtime versions from files in a repo.

v0.1 reads poetry.lock, uv.lock and requirements*.txt, plus the Python and Node
runtime versions. Every Version records the file it came from.
"""

from __future__ import annotations

import json
import re
import tomllib
from collections.abc import Callable
from fnmatch import fnmatch

from devvantage.models import Version, version_tuple


def normalise(name: str) -> str:
    """PEP 503 name normalisation, so Django, django and DJANGO match."""
    return re.sub(r"[-_.]+", "-", name).lower()


# Lockfile parsers: text -> {normalised name: version}


def parse_poetry_lock(text: str) -> dict[str, str]:
    data = tomllib.loads(text)
    return {normalise(p["name"]): str(p["version"]) for p in data.get("package", []) if "version" in p}


def parse_uv_lock(text: str) -> dict[str, str]:
    data = tomllib.loads(text)
    return {normalise(p["name"]): str(p["version"]) for p in data.get("package", []) if "version" in p}


_REQ = re.compile(r"^\s*([A-Za-z0-9][A-Za-z0-9._-]*)\s*(?:\[[^\]]*\])?\s*===?\s*([^\s;#\\]+)")


def parse_requirements(text: str) -> dict[str, str]:
    out = {}
    for line in text.splitlines():
        m = _REQ.match(line)
        if m:
            out[normalise(m.group(1))] = m.group(2)
    return out


PARSERS: list[tuple[str, Callable[[str], dict[str, str]]]] = [
    ("poetry.lock", parse_poetry_lock),
    ("uv.lock", parse_uv_lock),
    ("requirements*.txt", parse_requirements),
]


def parser_for(path: str) -> Callable[[str], dict[str, str]] | None:
    base = path.rsplit("/", 1)[-1]
    for pattern, fn in PARSERS:
        if fnmatch(base, pattern):
            return fn
    return None


def detect_lockfiles(root_names: list[str]) -> list[str]:
    """Pick lockfiles from the repo root. A real lockfile beats requirements files."""
    found = [n for n in root_names if parser_for(n)]
    locks = [n for n in found if n in ("poetry.lock", "uv.lock")]
    return locks or sorted(found)


def read_packages(read: Callable[[str], str | None], paths: list[str]) -> dict[str, Version]:
    """Read and merge lockfiles. The first file to name a package wins."""
    out: dict[str, Version] = {}
    for path in paths:
        fn = parser_for(path)
        text = read(path)
        if fn is None or text is None:
            continue
        for name, value in fn(text).items():
            out.setdefault(name, Version(name=name, value=value, source=path))
    return out


# Runtime versions: each returns (value, source) pairs in priority order.

_FROM_PY = re.compile(r"^\s*FROM\s+(?:\S+/)?python:(\d+(?:\.\d+)*)", re.I | re.M)
_FROM_NODE = re.compile(r"^\s*FROM\s+(?:\S+/)?node:(\d+(?:\.\d+)*)", re.I | re.M)
_REQUIRES_PY = re.compile(r"^\s*requires-python\s*=\s*[\"']([^\"']+)[\"']", re.M)
_TOOL_VERSIONS = re.compile(r"^\s*(python|nodejs|node)\s+(\S+)", re.M)


def _lower_bound(spec: str) -> str | None:
    """'>=3.12,<4' -> '3.12'; '^3.11' -> '3.11'; '~=3.10' -> '3.10'."""
    m = re.search(r"(?:>=|\^|~=|==|~)?\s*(\d+(?:\.\d+)*)", spec)
    return m.group(1) if m else None


def python_candidates(read: Callable[[str], str | None]) -> list[tuple[str, str]]:
    out = []
    if (text := read(".python-version")) and text.strip():
        out.append((text.strip().splitlines()[0].strip(), ".python-version"))
    if (text := read("pyproject.toml")) and (m := _REQUIRES_PY.search(text)):
        if value := _lower_bound(m.group(1)):
            out.append((value, "pyproject.toml requires-python"))
    if (text := read("runtime.txt")) and (m := re.search(r"python-(\d+(?:\.\d+)*)", text)):
        out.append((m.group(1), "runtime.txt"))
    if (text := read("Dockerfile")) and (m := _FROM_PY.search(text)):
        out.append((m.group(1), "Dockerfile FROM"))
    if text := read(".tool-versions"):
        for tool, value in _TOOL_VERSIONS.findall(text):
            if tool == "python":
                out.append((value, ".tool-versions"))
    return out


def node_candidates(read: Callable[[str], str | None]) -> list[tuple[str, str]]:
    out = []
    for name in (".nvmrc", ".node-version"):
        if (text := read(name)) and text.strip():
            out.append((text.strip().lstrip("v"), name))
    if text := read("package.json"):
        try:
            engines = (json.loads(text).get("engines") or {}).get("node")
        except ValueError:
            engines = None
        if engines and (value := _lower_bound(str(engines))):
            out.append((value, "package.json engines.node"))
    if text := read(".tool-versions"):
        for tool, value in _TOOL_VERSIONS.findall(text):
            if tool in ("nodejs", "node"):
                out.append((value, ".tool-versions"))
    if (text := read("Dockerfile")) and (m := _FROM_NODE.search(text)):
        out.append((m.group(1), "Dockerfile FROM"))
    return out


def pick_runtime(name: str, candidates: list[tuple[str, str]]) -> tuple[Version | None, str | None]:
    """First match wins. Returns the Version and a mismatch note if sources disagree on major.minor."""
    if not candidates:
        return None, None
    value, source = candidates[0]
    first = version_tuple(value)[:2]

    def agrees(other: str) -> bool:
        theirs = version_tuple(other)[:2]
        n = min(len(first), len(theirs))
        return first[:n] == theirs[:n]

    others = [f"{s} says {v}" for v, s in candidates[1:] if not agrees(v)]
    note = "Sources disagree: " + "; ".join(others) if others else None
    return Version(name=name, value=value, source=source), note
