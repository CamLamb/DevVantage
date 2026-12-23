"""The local server. It binds to 127.0.0.1 and only answers requests addressed to it."""

import argparse
import re
import sys
import tempfile
from importlib import resources
from importlib.metadata import version
from importlib.util import find_spec
from pathlib import Path

from flask import Flask, abort, redirect, render_template, request
from markupsafe import Markup, escape
from werkzeug.wrappers import Response

from devvantage import config as cfg
from devvantage import data
from devvantage.codeowners import owner_url
from devvantage.export import export_png, render
from devvantage.github import GitHub, GitHubError, find_token
from devvantage.links import team_links

PORT = 8765
Check = tuple[str, bool, str]
app = Flask(__name__)
app.jinja_env.globals.update(version=version("devvantage"))  # ty: ignore[invalid-argument-type] - Jinja types globals too narrowly
app.jinja_env.globals.update(png=find_spec("playwright") is not None)  # ty: ignore[invalid-argument-type] - Jinja types globals too narrowly


app.add_template_filter(owner_url)


@app.context_processor
def data_as_of() -> dict[str, str | None]:
    """When the GitHub data on this page was fetched, in local time."""
    at = getattr(app.config["GH"], "fetched_at", None)
    return {"as_of_text": at and at.astimezone().strftime("%a %-d %b %Y, %H:%M")}


@app.template_filter("code")
def code(text: str) -> Markup:
    """Render `backticked` parts of a message as code."""
    return Markup(re.sub(r"`([^`]+)`", r"<code>\1</code>", str(escape(text))))


@app.before_request
def only_localhost() -> None:
    """Refuse requests whose Host isn't this machine."""
    # Stops DNS rebinding: another site's page can't reach us under its own host name.
    if request.host.split(":")[0] not in ("127.0.0.1", "localhost"):
        abort(400)


def checks() -> tuple[dict | None, list[Check]]:
    """Check config and sign-in: (config if ready, else None; the Setup page's list)."""
    gh: GitHub | None = app.config["GH"]
    results: list[Check] = []
    config = None
    try:
        config = cfg.load(app.config["CONFIG"])
        results.append(("Config", True, f"Read {app.config['CONFIG']}"))
    except cfg.ConfigError as e:
        results.append(("Config", False, str(e)))
    if gh is None:
        results.append(
            ("GitHub sign-in", False, "No token from `gh auth token` or `GITHUB_TOKEN`")
        )
        return None, results
    try:
        results.append(
            ("GitHub sign-in", True, f"Signed in as {gh.get('/user')['login']}")
        )
    except GitHubError as e:
        results.append(("GitHub sign-in", False, str(e)))
        return None, results
    return config, results


def setup_page(results: list[Check]) -> str:
    """Render the Setup page."""
    return render_template(
        "setup.html", checks=results, config_path=app.config["CONFIG"]
    )


@app.route("/setup")
def setup() -> str:
    """Show what's set up and what isn't."""
    return setup_page(checks()[1])


def grouped(rows: list, groups: dict[str, list]) -> list[tuple[str, dict, list]]:
    """Split one owner's rows by group, in config order: (name, counts, rows).

    Ungrouped repos go last. Counts add up the group's alerts; repos that
    couldn't be checked add nothing.

    A repo listed in several groups stays in the first. With no groups, one
    unnamed section holds everything.
    """
    first = {}
    for name, repos in groups.items():
        for repo in repos or []:
            first.setdefault(str(repo).lower(), name)
    sections: dict[str, list] = {name: [] for name in groups}
    for r in rows:
        key = r["project"]["name"].lower()
        name = first.get(key) or first.get(r["project"]["repo"].lower())
        sections.setdefault(name or "", []).append(r)
    sections = {n: rs for n, rs in sections.items() if rs}
    if len(sections) == 1 and "" in sections:
        return [("", {}, sections.pop(""))]
    return [
        (
            n or "Other",
            {
                s: sum((r["counts"] or {}).get(s, 0) for r in rs)
                for s in data.SEVERITIES
            },
            rs,
        )
        for n, rs in sections.items()
    ]


@app.route("/")
def home() -> str:
    """Show every repo, most urgent first."""
    config, results = checks()
    if config is None:
        return setup_page(results)
    projects, errors = cfg.projects(app.config["GH"], config)
    rows = data.home(app.config["GH"], projects, config)
    owners: dict[str, list] = {}
    for r in rows:
        owners.setdefault(r["project"]["owner"], []).append(r)
    known = {str(r["project"][k]).lower() for r in rows for k in ("name", "repo")}
    errors += [
        f"Group {name}: no repo called {repo}"
        for name, repos in config["groups"].items()
        for repo in repos
        if str(repo).lower() not in known
    ]
    columns = [cfg.PYTHON, *config["watch"]]
    cols = {cfg.CODE, cfg.SECRETS, cfg.RELEASE, *columns}
    gone = {o: cols.intersection(*(r["hide"] for r in rs)) for o, rs in owners.items()}
    owners = {o: grouped(rs, config["groups"]) for o, rs in owners.items()}
    totals = {
        s: sum((r["counts"] or {}).get(s, 0) for r in rows) for s in data.SEVERITIES
    }
    unchecked = sum(r["error"] is not None for r in rows)
    below = sum(
        v["level"] == "bad"
        for r in rows
        if r["versions"]
        for v in r["versions"].values()
    )
    return render_template(
        "home.html",
        unchecked=unchecked,
        owners=owners,
        gone=gone,
        totals=totals,
        below=below,
        columns=columns,
        minimums=config["minimums"],
        team_links=team_links(config["team_links"]),
        errors=errors,
    )


@app.route("/project/<path:repo>")
def project(repo: str) -> str:
    """Show one repo in detail."""
    config, results = checks()
    if config is None:
        return setup_page(results)
    projects, _ = cfg.projects(app.config["GH"], config)
    match = next((p for p in projects if p["repo"].lower() == repo.lower()), None)
    if match is None:
        abort(404)
    page = data.project(app.config["GH"], match, config)
    return render_template("project.html", page=page)


@app.route("/png")
def png() -> Response:
    """The page at URL path `?page=` as a PNG, for the Copy as menu."""
    if request.headers.get("Sec-Fetch-Site") != "same-origin":
        abort(403)  # only our own page may trigger a render, not another site
    page = request.args.get("page", "/")
    if not page.startswith("/") or page.startswith("//"):
        abort(400)
    with tempfile.TemporaryDirectory() as folder:
        try:
            render(app, Path(folder) / "page.png", page)
        except SystemExit as e:  # render() explains what is missing
            print(e, file=sys.stderr)
            abort(500)
        return Response((Path(folder) / "page.png").read_bytes(), mimetype="image/png")


@app.route("/refresh")
def refresh() -> Response:
    """Drop cached GitHub data and reload the page you were on."""
    if app.config["GH"]:
        app.config["GH"].clear()
    back = request.referrer or "/"
    return redirect(back if back.startswith(request.host_url) else "/")


@app.errorhandler(cfg.ConfigError)
def config_error(e: cfg.ConfigError) -> str:
    """Explain a config problem on the Setup page."""
    return setup_page([("Config", False, str(e))])


def init_config(config: Path) -> None:
    """Copy the example config to `config`, unless a file is already there."""
    if config.exists():
        print(f"{config} already exists; left as it is.")
        return
    config.parent.mkdir(parents=True, exist_ok=True)
    example = resources.files("devvantage") / "devvantage.example.yaml"
    config.write_text(example.read_text())
    print(f"Created {config}. Edit it, then run devvantage.")


def main() -> None:
    """Start the server on 127.0.0.1, or export Home as a PNG."""
    parser = argparse.ArgumentParser(prog="devvantage")
    parser.add_argument(
        "--config-dir",
        default="~/.devvantage",
        help="folder holding devvantage.yaml; use one per set of repos",
    )
    parser.add_argument("--port", type=int, default=PORT)
    sub = parser.add_subparsers(dest="command")
    png = sub.add_parser("export", help="save the Home page as a PNG file")
    png.add_argument("path", type=Path, nargs="?")
    png.add_argument(
        "--copy",
        action="store_true",
        help="copy the image to the clipboard (without a path, nothing is saved)",
    )
    sub.add_parser(
        "init", help="create the config folder and an example config to edit"
    )
    args = parser.parse_args()
    config = Path(args.config_dir).expanduser() / "devvantage.yaml"
    if args.command == "init":
        init_config(config)
        return
    token = find_token()
    app.config.update(CONFIG=str(config), GH=GitHub(token) if token else None)
    if args.command == "export":
        if args.path is None and not args.copy:
            png.error("give a path to save to, or --copy")
        export_png(app, args.path, args.copy)
    else:
        app.run(host="127.0.0.1", port=args.port)
