"""The `export` command."""

import sys

import pytest

from devvantage import app as app_module
from devvantage.export import export_png


def test_export_command_passes_the_path(monkeypatch, tmp_path):
    """Export command passes the path."""
    seen = []
    monkeypatch.setattr(sys, "argv", ["devvantage", "export", "out.png"])
    monkeypatch.setattr(app_module, "find_token", lambda: None)
    monkeypatch.setattr(app_module, "export_png", lambda _app, path: seen.append(path))
    app_module.main()
    assert [str(p) for p in seen] == ["out.png"]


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
