"""The local server. It binds to 127.0.0.1 and only answers requests addressed to it."""

import argparse
import os

from flask import Flask, abort, redirect, render_template, request
from werkzeug.wrappers import Response

from devvantage import config as cfg
from devvantage.github import GitHub, GitHubError, find_token

PORT = 8765
Check = tuple[str, bool, str]
app = Flask(__name__)


@app.before_request
def only_localhost() -> None:
    # Stops DNS rebinding: another site's page can't reach us under its own host name.
    if request.host.split(":")[0] not in ("127.0.0.1", "localhost"):
        abort(400)


def checks() -> tuple[dict | None, list[Check]]:
    """Returns (config if everything is ready, else None; what the Setup page lists)."""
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
    return render_template(
        "setup.html", checks=results, config_path=app.config["CONFIG"]
    )


@app.route("/setup")
def setup() -> str:
    return setup_page(checks()[1])


@app.route("/")
def home() -> str:
    config, results = checks()
    if config is None:
        return setup_page(results)
    projects, errors = cfg.projects(app.config["GH"], config)
    return render_template("home.html", projects=projects, errors=errors)


@app.route("/refresh")
def refresh() -> Response:
    if app.config["GH"]:
        app.config["GH"].clear()
    back = request.referrer or "/"
    return redirect(back if back.startswith(request.host_url) else "/")


@app.errorhandler(cfg.ConfigError)
def config_error(e: cfg.ConfigError) -> str:
    return setup_page([("Config", False, str(e))])


def main() -> None:
    parser = argparse.ArgumentParser(prog="devvantage")
    parser.add_argument(
        "--config", default=os.environ.get("DEVVANTAGE_CONFIG", "devvantage.yaml")
    )
    parser.add_argument("--port", type=int, default=PORT)
    args = parser.parse_args()
    token = find_token()
    app.config.update(CONFIG=args.config, GH=GitHub(token) if token else None)
    app.run(host="127.0.0.1", port=args.port)
