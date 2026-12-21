"""Reading package and runtime versions from files in a repo.

Python: poetry.lock, uv.lock and requirements*.txt. JavaScript: package-lock.json
(and npm-shrinkwrap.json), yarn.lock (v1 and Berry) and pnpm-lock.yaml. Plus the
Python and Node runtime versions. Every Version records the file it came from.
"""

from __future__ import annotations

import json
import re
import tomllib
from collections.abc import Callable
from fnmatch import fnmatch

import yaml

from devvantage.models import Version, version_tuple

_YamlLoader = getattr(yaml, "CSafeLoader", yaml.SafeLoader)  # C loader is much faster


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


# JavaScript lockfiles: the version the project itself resolves. npm names are
# kept as written (scoped, like @babel/core).


def parse_package_lock(text: str) -> dict[str, str]:
    """package-lock.json v2 and v3: the hoisted node_modules/<name> copies."""
    data = json.loads(text)
    packages = data.get("packages") if isinstance(data, dict) else None
    if not isinstance(packages, dict):
        return {}
    prefix = "node_modules/"
    return {
        path[len(prefix):]: str(info["version"])
        for path, info in packages.items()
        if path.startswith(prefix) and prefix not in path[len(prefix):]
        and isinstance(info, dict) and "version" in info
    }


_YARN_VERSION = re.compile(r'^ {2}version:? "?([^"\s]+)"?$')


def parse_yarn_lock(text: str) -> dict[str, str]:
    """Yarn v1 and Berry. yarn.lock doesn't mark direct dependencies, so the
    highest copy of each package wins. Workspaces are skipped."""
    out: dict[str, str] = {}
    names: list[str] = []
    for line in text.splitlines():
        if line and not line[0].isspace() and not line.startswith("#"):
            names = [d.strip().strip('"') for d in line.rstrip(":").split(",")]
            names = [d[: d.find("@", 1)] for d in names if d.find("@", 1) > 0 and "@workspace:" not in d]
        elif (m := _YARN_VERSION.match(line)) and names:
            for name in names:
                if name not in out or version_tuple(m[1]) > version_tuple(out[name]):
                    out[name] = m[1]
            names = []
    return out


def parse_pnpm_lock(text: str) -> dict[str, str]:
    """pnpm-lock.yaml v6 and v9: the root project's dependency groups. pnpm 10 can
    put its own package-manager lock first, so the last YAML document is the project's."""
    docs = [d for d in yaml.load_all(text, Loader=_YamlLoader) if isinstance(d, dict)]
    if not docs:
        return {}
    root = (docs[-1].get("importers") or {}).get(".") or docs[-1]
    out = {}
    for group in ("dependencies", "devDependencies", "optionalDependencies"):
        for name, info in (root.get(group) or {}).items():
            version = re.sub(r"\(.*", "", str(info.get("version", ""))) if isinstance(info, dict) else ""
            if version[:1].isdigit():  # skips link: and file: entries
                out[str(name)] = version
    return out


PARSERS: list[tuple[str, str, Callable[[str], dict[str, str]]]] = [
    ("poetry.lock", "pypi", parse_poetry_lock),
    ("uv.lock", "pypi", parse_uv_lock),
    ("requirements*.txt", "pypi", parse_requirements),
    ("pnpm-lock.yaml", "npm", parse_pnpm_lock),
    ("yarn.lock", "npm", parse_yarn_lock),
    ("npm-shrinkwrap.json", "npm", parse_package_lock),
    ("package-lock.json", "npm", parse_package_lock),
]


def _match(path: str) -> tuple[str, Callable[[str], dict[str, str]]] | None:
    base = path.rsplit("/", 1)[-1]
    return next(((eco, fn) for pattern, eco, fn in PARSERS if fnmatch(base, pattern)), None)


def parser_for(path: str) -> Callable[[str], dict[str, str]] | None:
    m = _match(path)
    return m[1] if m else None


def ecosystem_for(path: str) -> str | None:
    """'pypi' or 'npm' for a lockfile path, None if it isn't one we read."""
    m = _match(path)
    return m[0] if m else None


def detect_lockfiles(root_names: list[str]) -> list[str]:
    """Pick lockfiles from the repo root. Python: a real lockfile beats requirements
    files. JavaScript: pnpm, then Yarn, then npm, so a stale leftover loses."""
    found = [n for n in root_names if ecosystem_for(n) == "pypi"]
    locks = [n for n in found if n in ("poetry.lock", "uv.lock")]
    js = [pattern for pattern, eco, _ in PARSERS if eco == "npm" and pattern in root_names]
    return (locks or sorted(found)) + js


def read_packages(
    read: Callable[[str], str | None], paths: list[str], ecosystem: str | None = None
) -> dict[str, Version]:
    """Read and merge lockfiles, only those of one ecosystem when given.
    The first file to name a package wins. A file that fails to parse is skipped."""
    out: dict[str, Version] = {}
    for path in paths:
        m = _match(path)
        if m is None or (ecosystem and m[0] != ecosystem):
            continue
        text = read(path)
        if text is None:
            continue
        try:
            parsed = m[1](text)
        except (ValueError, yaml.YAMLError):
            continue
        for name, value in parsed.items():
            out.setdefault(name, Version(name=name, value=value, source=path, ecosystem=m[0]))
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
