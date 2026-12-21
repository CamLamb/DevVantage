"""Save the Home page as a PNG, using Playwright (the optional `png` extra)."""

from pathlib import Path
from threading import Thread

from flask import Flask
from werkzeug.serving import make_server

WIDTH = 1440
INSTALL = "uv tool install 'devvantage[png]' && uvx playwright install chromium"


def export_png(app: Flask, path: Path) -> None:
    """Render Home to `path` with headless Chromium. Writes the file and nothing else."""
    try:
        from playwright.sync_api import Error, sync_playwright
    except ImportError:
        raise SystemExit(f"PNG export needs Playwright:\n  {INSTALL}") from None
    server = make_server("127.0.0.1", 0, app)
    Thread(target=server.serve_forever, daemon=True).start()
    try:
        with sync_playwright() as p:
            browser = p.chromium.launch()
            page = browser.new_page(viewport={"width": WIDTH, "height": 900})
            # Home fetches every repo before it renders, so allow a slow first load.
            page.goto(f"http://127.0.0.1:{server.server_port}/", timeout=120_000)
            page.screenshot(path=path, full_page=True)
            browser.close()
    except Error as e:
        raise SystemExit(
            f"PNG export failed: {e.message.splitlines()[0]}\n"
            f"If Chromium isn't installed, run: uvx playwright install chromium"
        ) from None
    finally:
        server.shutdown()
