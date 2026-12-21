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

try:  # the C loader is much faster on big pnpm lockfiles
    _YamlLoader = yaml.CSafeLoader
except AttributeError:  # pragma: no cover
    _YamlLoader = yaml.SafeLoader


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


# JavaScript lockfiles. npm names are kept as written (they are case-sensitive
# and scoped, like @babel/core). When a lockfile holds several copies of one
# package, the copy the project itself depends on wins; failing that, the highest.


def _keep_highest(out: dict[str, str], name: str, value: str) -> None:
    if name not in out or version_tuple(value) > version_tuple(out[name]):
        out[name] = value


def _npm_name_from_path(path: str) -> str | None:
    """'node_modules/a/node_modules/@s/b' -> '@s/b'. Workspace folders -> None."""
    i = path.rfind("node_modules/")
    return path[i + len("node_modules/"):] if i >= 0 else None


def parse_package_lock(text: str) -> dict[str, str]:
    data = json.loads(text)
    out: dict[str, str] = {}
    if isinstance(data.get("packages"), dict):  # lockfileVersion 2 and 3
        top: dict[str, str] = {}
        for path, info in data["packages"].items():
            name = _npm_name_from_path(path)
            if not name or not isinstance(info, dict) or info.get("link") or "version" not in info:
                continue
            name = info.get("name") or name  # aliases: "my-react": "npm:react@18"
            value = str(info["version"])
            if path.startswith("node_modules/") and path.count("node_modules/") == 1:  # hoisted
                _keep_highest(top, name, value)
            else:
                _keep_highest(out, name, value)
        out.update(top)
        return out

    def walk(deps: dict, depth: int) -> None:  # lockfileVersion 1
        for name, info in deps.items():
            if not isinstance(info, dict):
                continue
            value = info.get("version")
            if value and not str(value).startswith(("file:", "link:", "git")):
                if depth == 0:
                    top[name] = str(value)
                else:
                    _keep_highest(out, name, str(value))
            walk(info.get("dependencies") or {}, depth + 1)

    top = {}
    walk(data.get("dependencies") or {}, 0)
    out.update(top)
    return out


def _descriptor_name(descriptor: str) -> str | None:
    """'@babel/core@^7.0.0' or '@babel/core@npm:^7.0.0' -> '@babel/core'."""
    descriptor = descriptor.strip().strip('"').strip()
    at = descriptor.find("@", 1)
    return descriptor[:at] if at > 0 else None


def parse_yarn_lock(text: str) -> dict[str, str]:
    """Yarn v1 and Berry (v2+). Both put each entry's descriptors at column 0 and
    an indented version line under them, so one line reader covers both."""
    out: dict[str, str] = {}
    names: list[str] = []
    for line in text.splitlines():
        if not line.strip() or line.lstrip().startswith("#"):
            continue
        if not line[0].isspace():
            header = line.rstrip().rstrip(":")
            if header.startswith("__metadata") or "@workspace:" in header or "@link:" in header:
                names = []
                continue
            names = [n for d in header.split(",") if (n := _descriptor_name(d))]
            continue
        m = re.match(r"^ {2}version:?\s+\"?([^\"\s]+)\"?\s*$", line)
        if m and names:
            value = m.group(1)
            if value != "0.0.0-use.local":
                for name in dict.fromkeys(names):
                    _keep_highest(out, name, value)
            names = []
    return out


_PNPM_PEERS = re.compile(r"[(_].*$")


def _pnpm_version(value: object) -> str | None:
    """'18.2.0(react@18.2.0)' or '1.0.0_react@18' -> the bare version; links -> None."""
    if isinstance(value, dict):
        value = value.get("version")
    if value is None:
        return None
    value = _PNPM_PEERS.sub("", str(value))
    return value if value[:1].isdigit() else None


def _pnpm_key(key: str) -> tuple[str, str] | None:
    """Package keys across lockfile versions:
    v9 'react@18.2.0', v6 '/react@18.2.0(peer)', v5 '/react/18.2.0_peer'."""
    key = _PNPM_PEERS.sub("", key.lstrip("/"))
    at = key.find("@", 1)
    if at > 0:
        name, value = key[:at], key[at + 1:]
    else:
        name, _, value = key.rpartition("/")
    if not name or not value[:1].isdigit():
        return None
    return name, value


def parse_pnpm_lock(text: str) -> dict[str, str]:
    # pnpm 10+ can put its own package-manager lock in a first YAML document;
    # the project's lockfile is always the last one.
    docs = [d for d in yaml.load_all(text, Loader=_YamlLoader) if isinstance(d, dict)]
    data = docs[-1] if docs else {}
    out: dict[str, str] = {}
    for key in data.get("packages") or {}:
        if parsed := _pnpm_key(str(key)):
            _keep_highest(out, *parsed)
    # The root project's own dependencies win over other copies.
    root = (data.get("importers") or {}).get(".") or data
    for group in ("dependencies", "devDependencies", "optionalDependencies"):
        for name, value in (root.get(group) or {}).items():
            if version := _pnpm_version(value):
                out[str(name)] = version
    return out


PARSERS: list[tuple[str, Callable[[str], dict[str, str]]]] = [
    ("poetry.lock", parse_poetry_lock),
    ("uv.lock", parse_uv_lock),
    ("requirements*.txt", parse_requirements),
    ("pnpm-lock.yaml", parse_pnpm_lock),
    ("yarn.lock", parse_yarn_lock),
    ("npm-shrinkwrap.json", parse_package_lock),
    ("package-lock.json", parse_package_lock),
]

# Parsers whose names are npm packages; every other parser reads PyPI names.
NPM_PARSERS = {parse_package_lock, parse_yarn_lock, parse_pnpm_lock}

_PY_LOCKS = ("poetry.lock", "uv.lock")
# JS preference group, separate from the Python one: pnpm, then Yarn, then npm.
_JS_LOCKS = ("pnpm-lock.yaml", "yarn.lock", "npm-shrinkwrap.json", "package-lock.json")


def parser_for(path: str) -> Callable[[str], dict[str, str]] | None:
    base = path.rsplit("/", 1)[-1]
    for pattern, fn in PARSERS:
        if fnmatch(base, pattern):
            return fn
    return None


def ecosystem_for(path: str) -> str | None:
    """'pypi' or 'npm' for a lockfile path, None if it isn't one we read."""
    fn = parser_for(path)
    if fn is None:
        return None
    return "npm" if fn in NPM_PARSERS else "pypi"


def detect_lockfiles(root_names: list[str]) -> list[str]:
    """Pick lockfiles from the repo root.

    Python: a real lockfile beats requirements files. JavaScript: every lockfile
    found, pnpm then Yarn then npm, so a stale leftover from a switch loses."""
    found = [n for n in root_names if ecosystem_for(n) == "pypi"]
    locks = [n for n in found if n in _PY_LOCKS]
    js = [n for n in _JS_LOCKS if n in root_names]
    return (locks or sorted(found)) + js


def read_packages(
    read: Callable[[str], str | None], paths: list[str], ecosystem: str | None = None
) -> dict[str, Version]:
    """Read and merge lockfiles, only those of one ecosystem when given.
    The first file to name a package wins. A file that fails to parse is skipped."""
    out: dict[str, Version] = {}
    for path in paths:
        fn = parser_for(path)
        if fn is None or (ecosystem and ecosystem_for(path) != ecosystem):
            continue
        text = read(path)
        if text is None:
            continue
        try:
            parsed = fn(text)
        except (ValueError, yaml.YAMLError, AttributeError, TypeError):
            continue
        for name, value in parsed.items():
            out.setdefault(name, Version(name=name, value=value, source=path, ecosystem=ecosystem_for(path)))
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
