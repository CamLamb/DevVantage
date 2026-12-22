"""The `export` command."""

import sys

import pytest
from conftest import FakeGitHub

from devvantage import app as app_module
from devvantage import export
from devvantage.export import export_png


def test_export_command_passes_the_path(monkeypatch, tmp_path):
    """Export command passes the path."""
    seen = []
    monkeypatch.setattr(sys, "argv", ["devvantage", "export", "out.png"])
    monkeypatch.setattr(app_module, "find_token", lambda: None)
    monkeypatch.setattr(
        app_module,
        "export_png",
        lambda _app, path, copy: seen.append((str(path), copy)),
    )
    app_module.main()
    monkeypatch.setattr(sys, "argv", ["devvantage", "export", "out.png", "--copy"])
    app_module.main()
    assert seen == [("out.png", False), ("out.png", True)]


def test_export_without_playwright_says_how_to_install(monkeypatch, tmp_path):
    """Export without playwright says how to install."""
    monkeypatch.setitem(sys.modules, "playwright.sync_api", None)
    with pytest.raises(SystemExit, match=r"devvantage\[png\]"):
        export_png(app_module.app, tmp_path / "out.png")


def test_export_without_chromium_exits_with_one_line(monkeypatch, tmp_path):
    """Export without chromium exits with one line."""
    monkeypatch.setenv("PLAYWRIGHT_BROWSERS_PATH", str(tmp_path))
    with pytest.raises(SystemExit, match="playwright install chromium"):
        export_png(app_module.app, tmp_path / "out.png")


@pytest.mark.parametrize(
    ("platform", "which", "tool"),
    [
        ("darwin", None, "osascript"),
        ("win32", None, "powershell"),
        ("linux", "wl-copy", "wl-copy"),
        ("linux", "xclip", "xclip"),
    ],
)
def test_copy_picks_the_platform_tool(monkeypatch, tmp_path, platform, which, tool):
    """Copy picks the platform tool."""
    monkeypatch.setattr(sys, "platform", platform)
    monkeypatch.setattr(
        export.shutil, "which", lambda name: name if name == which else None
    )
    assert export.copy_command(tmp_path / "out.png")[0] == tool


def test_copy_on_linux_without_a_tool_says_what_to_install(monkeypatch, tmp_path):
    """Copy on linux without a tool says what to install."""
    monkeypatch.setattr(sys, "platform", "linux")
    monkeypatch.setattr(export.shutil, "which", lambda _name: None)
    with pytest.raises(SystemExit, match="xclip"):
        export.copy_command(tmp_path / "out.png")


def test_copy_feeds_the_image_to_the_tool(monkeypatch, tmp_path):
    """Copy feeds the image to the tool."""
    path = tmp_path / "out.png"
    path.write_bytes(b"png")
    calls = []
    monkeypatch.setattr(export, "copy_command", lambda _path: ["wl-copy"])
    monkeypatch.setattr(
        export.subprocess,
        "run",
        lambda cmd, stdin, **_: calls.append((cmd, stdin.read())),
    )
    export.copy_to_clipboard(path)
    assert calls == [(["wl-copy"], b"png")]


def test_copy_failure_says_what_failed(monkeypatch, tmp_path):
    """Copy failure says what failed."""
    path = tmp_path / "out.png"
    path.write_bytes(b"png")
    monkeypatch.setattr(
        export, "copy_command", lambda _path: ["no-such-clipboard-tool"]
    )
    with pytest.raises(SystemExit, match="Couldn't copy the image"):
        export.copy_to_clipboard(path)


def test_copy_without_a_path_uses_a_temporary_file(monkeypatch):
    """Copy without a path uses a temporary file."""
    seen = []

    def render(_app, path):
        path.write_bytes(b"png")

    monkeypatch.setattr(export, "render", render)
    monkeypatch.setattr(export, "copy_to_clipboard", lambda path: seen.append(path))
    export_png(app_module.app, None, copy=True)
    assert seen[0].name == "home.png"
    assert not seen[0].exists()


def test_export_needs_a_path_or_copy(monkeypatch):
    """Export needs a path or copy."""
    monkeypatch.setattr(sys, "argv", ["devvantage", "export"])
    monkeypatch.setattr(app_module, "find_token", lambda: None)
    with pytest.raises(SystemExit, match="2"):
        app_module.main()


SAME_ORIGIN = {"Sec-Fetch-Site": "same-origin"}


def test_png_route_refuses_other_sites(client):
    """Png route refuses requests that don't come from our own page."""
    c = client("", FakeGitHub())
    assert c.get("/png").status_code == 403
    assert c.get("/png", headers={"Sec-Fetch-Site": "cross-site"}).status_code == 403


def test_png_route_returns_the_rendered_page(client, monkeypatch):
    """Png route returns the rendered page."""
    seen = []

    def render(_app, path, page):
        seen.append(page)
        path.write_bytes(b"png")

    monkeypatch.setattr(app_module, "render", render)
    response = client("", FakeGitHub()).get(
        "/png?page=/project/acme/web", headers=SAME_ORIGIN
    )
    assert (response.mimetype, response.data, seen) == (
        "image/png",
        b"png",
        ["/project/acme/web"],
    )


@pytest.mark.parametrize("page", ["//evil.example", "http://evil.example", "x"])
def test_png_route_only_renders_pages_of_this_server(client, page):
    """Png route only renders pages of this server."""
    assert (
        client("", FakeGitHub())
        .get(f"/png?page={page}", headers=SAME_ORIGIN)
        .status_code
        == 400
    )


def test_png_route_reports_a_failed_render_in_the_terminal(client, monkeypatch, capsys):
    """Png route reports a failed render in the terminal."""

    def render(*_args):
        raise SystemExit("PNG export failed: no Chromium")

    monkeypatch.setattr(app_module, "render", render)
    assert client("", FakeGitHub()).get("/png", headers=SAME_ORIGIN).status_code == 500
    assert "no Chromium" in capsys.readouterr().err
