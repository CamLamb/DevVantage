"""Save the Home page as a PNG, using Playwright (the optional `png` extra)."""

import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path
from threading import Thread

from flask import Flask
from werkzeug.serving import make_server

WIDTH = 1440
CHROMIUM = "uv tool run --from 'devvantage[png]' playwright install chromium"
INSTALL = f"uv tool install 'devvantage[png]' && {CHROMIUM}"


def copy_command(path: Path) -> list[str]:
    """The command that puts the PNG at `path` on this machine's clipboard."""
    if sys.platform == "darwin":
        script = (
            "set the clipboard to (read (POSIX file (item 1 of argv)) as «class PNGf»)"
        )
        return [
            "osascript",
            "-e",
            "on run argv",
            "-e",
            script,
            "-e",
            "end run",
            str(path),
        ]
    if sys.platform == "win32":
        load = "Add-Type -AssemblyName System.Windows.Forms,System.Drawing;"
        image = "[Drawing.Image]::FromFile($env:DEVVANTAGE_PNG)"
        return [
            "powershell",
            "-Command",
            f"{load} [Windows.Forms.Clipboard]::SetImage({image})",
        ]
    for tool in (
        ["wl-copy", "--type", "image/png"],
        ["xclip", "-selection", "clipboard", "-t", "image/png"],
    ):
        if shutil.which(tool[0]):
            return tool
    raise SystemExit("--copy needs wl-copy (Wayland) or xclip (X11) on Linux")


def copy_to_clipboard(path: Path) -> None:
    """Copy the PNG at `path` to the clipboard."""
    command = copy_command(path.resolve())
    env = {**os.environ, "DEVVANTAGE_PNG": str(path.resolve())}
    # Linux tools read the image from stdin; the macOS and Windows ones ignore it.
    try:
        with path.open("rb") as image:
            subprocess.run(command, stdin=image, env=env, check=True)
    except (subprocess.CalledProcessError, OSError) as e:
        raise SystemExit(f"Couldn't copy the image to the clipboard: {e}") from None


def export_png(app: Flask, path: Path | None, copy: bool = False) -> None:
    """Save Home as a PNG at `path` and/or copy it to the clipboard.

    With `copy` and no `path`, the image goes through a temporary file that is deleted.
    """
    if path is not None:
        render(app, path)
    if copy:
        if path is not None:
            copy_to_clipboard(path)
        else:
            with tempfile.TemporaryDirectory() as folder:
                render(app, Path(folder) / "home.png")
                copy_to_clipboard(Path(folder) / "home.png")


def render(app: Flask, path: Path, page: str = "/") -> None:
    """Render the page at URL path `page` (Home by default) to `path` with headless Chromium."""
    try:
        from playwright.sync_api import Error, sync_playwright
    except ImportError:
        raise SystemExit(f"PNG export needs Playwright:\n  {INSTALL}") from None
    server = make_server("127.0.0.1", 0, app)
    Thread(target=server.serve_forever, daemon=True).start()
    try:
        with sync_playwright() as p:
            browser = p.chromium.launch()
            tab = browser.new_page(viewport={"width": WIDTH, "height": 900})
            # Home fetches every repo before it renders, so allow a slow first load.
            tab.goto(f"http://127.0.0.1:{server.server_port}{page}", timeout=120_000)
            tab.add_style_tag(content=".copy-as { display: none }")
            tab.screenshot(path=path, full_page=True)
            browser.close()
    except Error as e:
        raise SystemExit(
            f"PNG export failed: {e.message.splitlines()[0]}\n"
            f"If Chromium isn't installed, run: {CHROMIUM}"
        ) from None
    finally:
        server.shutdown()
