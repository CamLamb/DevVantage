"""The local server. Binds to 127.0.0.1 only and returns HTML fragments to one HTMX page."""

from __future__ import annotations

import argparse
import sys
import threading
import webbrowser
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from importlib import resources
from urllib.parse import unquote, urlsplit

from devvantage import __version__, core, views
from devvantage.config import ConfigError, ConfigLoader
from devvantage.github import GitHub, GitHubError, find_token

HOST = "127.0.0.1"
PORT = 8765


class App:
    """Everything a request needs. Kept separate from the HTTP handler so it can be tested."""

    def __init__(self, loader: ConfigLoader, gh: GitHub, token_source: str):
        self.loader = loader
        self.gh = gh
        self.token_source = token_source

    def checks(self) -> tuple[bool, list[tuple[str, bool, str]]]:
        out: list[tuple[str, bool, str]] = []
        try:
            config = self.loader.load()
            out.append(("Config", True, f"Read {config.path}"))
        except ConfigError as err:
            out.append(("Config", False, str(err)))
            config = None
        if not self.gh.has_token:
            out.append(("GitHub sign-in", False, "No token from `gh auth token` or GITHUB_TOKEN"))
            return False, out
        try:
            login = self.gh.json("/user").get("login", "?")
            out.append(("GitHub sign-in", True, f"Signed in as {login} (from {self.token_source})"))
        except GitHubError as err:
            out.append(("GitHub sign-in", False, core.describe_error(err)))
            return False, out
        return config is not None, out

    def page(self, path: str) -> tuple[int, str, bytes]:
        if path in ("/", "/projects", "/setup") or path.startswith("/project/"):
            html = resources.files("devvantage").joinpath("index.html").read_text(encoding="utf-8")
            html = html.replace("{{main_url}}", views.e("/f" + (path if path != "/" else "/home")))
            html = html.replace("{{version}}", __version__)
            return 200, "text/html; charset=utf-8", html.encode()
        if path.startswith("/static/"):
            name = path.removeprefix("/static/")
            if name not in ("htmx.min.js", "style.css", "app.js"):
                return 404, "text/plain", b"Not found"
            body = resources.files("devvantage").joinpath("static", name).read_bytes()
            kind = "text/css" if name.endswith(".css") else "text/javascript"
            return 200, f"{kind}; charset=utf-8", body
        if path.startswith("/f/"):
            return 200, "text/html; charset=utf-8", self.fragment(path.removeprefix("/f")).encode()
        return 404, "text/plain", b"Not found"

    def fragment(self, path: str) -> str:
        ok, checks = self.checks()
        if not ok or path == "/setup":
            return views.setup(checks, str(self.loader.path))
        config = self.loader.load()
        if path == "/refresh":
            self.gh.cache.clear()
            path = "/home"
        projects, errors = core.discover(self.gh, config)
        if path == "/home":
            return views.home(config, core.build_home(self.gh, config, projects), errors)
        if path == "/projects":
            if not projects:
                return views.home(config, [], errors)
            # The Projects tab opens on the first project; the picker switches between them.
            path = "/project/" + sorted(projects, key=lambda p: p.name.lower())[0].name
        if path.startswith("/project/"):
            name = unquote(path.removeprefix("/project/"))
            project = next((p for p in projects if p.name == name), None)
            if project is None:
                return views.not_found(name)
            report = core.build_report(self.gh, config, project, detail=True)
            return views.project(config, report, projects)
        return views.not_found(path)


def make_handler(app: App) -> type[BaseHTTPRequestHandler]:
    class Handler(BaseHTTPRequestHandler):
        server_version = f"devvantage/{__version__}"

        def do_GET(self) -> None:  # noqa: N802
            path = urlsplit(self.path).path
            try:
                status, kind, body = app.page(path)
            except ConfigError as err:
                status, kind = 200, "text/html; charset=utf-8"
                body = f'<div class="warning"><p>{views.e(err)}</p></div>'.encode()
            except Exception as err:  # show it in the page rather than drop the request
                status, kind = 500, "text/html; charset=utf-8"
                body = f'<div class="warning"><p>Something went wrong: {views.e(type(err).__name__)}: {views.e(err)}</p></div>'.encode()
            self.send_response(status)
            self.send_header("Content-Type", kind)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("Referrer-Policy", "no-referrer")
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, fmt: str, *args: object) -> None:
            sys.stderr.write(f"{self.address_string()} {fmt % args}\n")

    return Handler


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(prog="devvantage", description=__doc__)
    parser.add_argument("--config", help="path to devvantage.yaml (default: ./devvantage.yaml or $DEVVANTAGE_CONFIG)")
    parser.add_argument("--port", type=int, default=PORT)
    parser.add_argument("--no-browser", action="store_true", help="don't open a browser tab")
    parser.add_argument("--version", action="version", version=f"devvantage {__version__}")
    args = parser.parse_args(argv)

    token, source = find_token()
    app = App(ConfigLoader(args.config), GitHub(token), source)
    httpd = ThreadingHTTPServer((HOST, args.port), make_handler(app))
    url = f"http://{HOST}:{args.port}/"
    print(f"DevVantage {__version__} running at {url} (Ctrl+C to stop)")
    if not args.no_browser:
        threading.Timer(0.5, webbrowser.open, args=(url,)).start()
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        httpd.server_close()


if __name__ == "__main__":
    main()
