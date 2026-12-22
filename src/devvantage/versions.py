"""Which versions a repo runs, compared against the team's minimums.

Python comes from pyproject.toml, .python-version or .tool-versions. Packages come from
GitHub's dependency graph (SBOM): an exact version, or the range as written. Where the graph
is inexact or blank, uv.lock or poetry.lock (same `[[package]]` layout) fills in the exact version.
"""

import re
import tomllib
from typing import Any

from packaging.specifiers import InvalidSpecifier, SpecifierSet

from devvantage import eol
from devvantage.config import Project
from devvantage.github import GitHub, GitHubError

Version = dict[str, Any]
GRAPH = "GitHub dependency graph"


def name_key(name: str) -> str:
    """Normalise a package name the PEP 503 way: Django_Extensions -> django-extensions."""
    return re.sub(r"[-_.]+", "-", name).lower()


def parts(value: str) -> tuple[int, ...]:
    """Turn "v3.12.4" into (3, 12, 4)."""
    m = re.match(r"v?(\d+(?:\.\d+)*)", value.strip())
    return tuple(int(n) for n in m.group(1).split(".")) if m else ()


def below(value: str, minimum: str) -> bool:
    """3.11.9 is below 3.12; 3.12.4 isn't. Compares as many parts as the minimum has."""
    have, need = parts(value), parts(minimum)
    return bool(have and need) and (have + (0,) * len(need))[: len(need)] < need


def python_version(gh: GitHub, repo: str) -> tuple[str, str] | None:
    """Find the Python version and the file it came from.

    pyproject.toml requires-python wins if set, then .python-version, then .tool-versions.
    """
    if text := gh.read_file(repo, "pyproject.toml"):
        spec = tomllib.loads(text).get("project", {}).get("requires-python", "")
        if m := re.search(r"(?:>=|~=|==)\s*(\d+(?:\.\d+)*)", spec):
            return m.group(1), "pyproject.toml requires-python"
    if text := gh.read_file(repo, ".python-version"):
        return text.split()[0], ".python-version"
    if m := re.search(
        r"^python\s+(\S+)", gh.read_file(repo, ".tool-versions") or "", re.MULTILINE
    ):
        return m.group(1), ".tool-versions"
    return None


def exact_or_range(value: str) -> bool:
    """True for "5.1.4" or a valid range such as ">=4.2,<6,!=5.1"."""
    try:
        return bool(re.fullmatch(r"\d[\w.+-]*", value) or SpecifierSet(value))
    except InvalidSpecifier:
        return False


def bounds(spec: str) -> str:
    """Boil a range down to its ends: ">=4.2,<6,!=5.1" is "≥ 4.2, < 6". Exclusions go in the tooltip."""
    low = high = ""
    for s in SpecifierSet(spec):
        v = s.version
        if s.operator in (">=", ">"):
            low = f"{'≥' if s.operator == '>=' else '>'} {v}"
        elif s.operator in ("<", "<="):
            high = f"{'≤' if s.operator == '<=' else '<'} {v}"
        elif s.operator == "~=":  # ~=4.2 means >=4.2,<5
            release = parts(v)[:-1]
            low = f"≥ {v}"
            high = "< " + ".".join(map(str, (*release[:-1], release[-1] + 1)))
    return ", ".join(x for x in (low, high) if x) or spec


def range_level(spec: str, minimum: str | None) -> tuple[str, str]:
    """A range passes if it allows the team minimum, and is red if it doesn't."""
    if not minimum:
        return "note", f"Range {spec}, no team minimum to compare"
    if SpecifierSet(spec).contains(minimum, prereleases=True):
        return "ok", f"Range {spec} allows the team minimum of {minimum}"
    return "bad", f"Range {spec} doesn't allow the team minimum of {minimum}"


def range_tip(spec: str, reason: str) -> str:
    """Hover text for a range: the specifier as GitHub gives it, what it skips, and the verdict."""
    skips = [s.version for s in SpecifierSet(spec) if s.operator == "!="]
    lines = [f"Range from the dependency graph: {spec}"]
    lines += [f"Skips {', '.join(skips)}"] if skips else []
    return "\n".join([*lines, reason])


def packages(gh: GitHub, repo: str) -> dict[str, str | None]:
    """Packages in GitHub's dependency graph: exact version, the range as written, or None if blank."""
    sbom = gh.get(f"/repos/{repo}/dependency-graph/sbom")["sbom"]
    out: dict[str, str | None] = {}
    for p in sbom.get("packages", []):
        name = name_key(p.get("name", "").split(":")[-1])
        value = p.get("versionInfo", "")
        out[name] = out.get(name) or (value if exact_or_range(value) else None)
    return out


def lockfile(gh: GitHub, repo: str) -> tuple[dict[str, str], str]:
    """Exact versions from the repo's uv.lock or poetry.lock, and which file they came from."""
    for path in ("uv.lock", "poetry.lock"):
        try:
            text = gh.read_file(repo, path)
            found = tomllib.loads(text).get("package", []) if text else []
        except (GitHubError, tomllib.TOMLDecodeError):
            return {}, ""  # unreadable lockfile: keep what the graph says
        if text:
            return {
                name_key(p["name"]): p["version"]
                for p in found
                if "name" in p and "version" in p
            }, path
    return {}, ""


def check(
    name: str,
    value: str | None,
    source: str,
    minimum: str | None,
    why_unknown: str = "",
    *,
    eol_rules: dict[str, Any] | None = None,
) -> Version:
    """The minimum is checked first; if it passes, the end-of-life rule (if any) decides.

    level is ok, note (shown like ok), warn (amber), bad (red) or unknown.
    """
    tip = None
    if value is None:
        level, reason = "unknown", why_unknown or "Not found"
    elif not value[:1].isdigit():
        # A range is fine if it allows the team minimum. Show its ends.
        level, reason = range_level(value, minimum)
        tip, value = range_tip(value, reason), bounds(value)
    elif minimum and below(value, minimum):
        level, reason = "bad", f"Below the team minimum of {minimum}"
    elif eol_rules is not None and (found := eol.rule(name, value, **eol_rules)):
        level, reason = found
    else:
        level, reason = "ok", f"At or above {minimum}" if minimum else "No minimum set"
    return {
        "name": name,
        "value": value,
        "source": source,
        "minimum": minimum,
        "level": level,
        "reason": reason,
        "tip": tip,
    }


def versions(gh: GitHub, project: Project, config: dict[str, Any]) -> list[Version]:
    """Python plus each watched package, each compared with its minimum."""
    repo, minimums = project["repo"], config["minimums"]
    # `eol: false` turns endoflife.date off; `security_only: amber` flags those releases.
    rules = (
        None
        if config.get("eol") is False
        else {"amber": config.get("security_only") == "amber"}
    )
    found = python_version(gh, repo)
    out = [
        check(
            "python",
            *(found or (None, "")),
            minimums.get("python"),
            "No .python-version or requires-python",
            eol_rules=rules,
        )
    ]
    if found is None:  # nothing to read, so show a dash rather than an amber "unknown"
        out[0].update(level="none", reason="No .python-version or requires-python")
    graph = ""  # "off" or "no access" when the dependency graph can't be read
    try:
        pkgs, why = packages(gh, repo), "No exact version in the dependency graph"
    except GitHubError as e:
        # Only a "disabled" message means it's off; anything else could be a token or GitHub problem.
        graph = "off" if "disabled" in e.message else "no access"
        pkgs, why = (
            None,
            "The dependency graph is turned off for this repo: turn it on to see package versions"
            if graph == "off"
            else f"Couldn't read the dependency graph: no access, or GitHub failed ({e})",
        )
    inexact = any(
        not ((pkgs or {}).get(name_key(n)) or "")[:1].isdigit() for n in config["watch"]
    )
    locked, lock_name = lockfile(gh, repo) if inexact else ({}, "")
    for n in config["watch"]:
        value, source = (pkgs or {}).get(name_key(n)), GRAPH
        if not (value or "")[:1].isdigit() and name_key(n) in locked:
            value, source = locked[name_key(n)], lock_name
        v = check(
            n,
            value,
            source,
            minimums.get(n),
            why,
            eol_rules=rules,
        )
        v["graph"] = graph
        # No version is a dash, never an amber pill; the reason is the tooltip.
        if v["level"] == "unknown":
            v["level"] = "none"
            if pkgs is not None and name_key(n) not in pkgs:
                v["reason"] = "Not used by this repo"
        out.append(v)
    return out
