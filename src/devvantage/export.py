"""Save the Home page as a PNG, using Playwright (the optional `png` extra)."""

from pathlib import Path
from threading import Thread

from flask import Flask
from werkzeug.serving import make_server

WIDTH = 1440


def export_png(app: Flask, path: Path) -> None:
    """Render Home to `path` with headless Chromium. Writes the file and nothing else."""
    try:
        from playwright.sync_api import sync_playwright
    except ImportError:
        raise SystemExit(
            "PNG export needs Playwright:\n"
            "  pip install 'devvantage[png]' && playwright install chromium"
        ) from None
    server = make_server("127.0.0.1", 0, app)
    Thread(target=server.serve_forever, daemon=True).start()
    try:
        with sync_playwright() as p:
            browser = p.chromium.launch()
            page = browser.new_page(viewport={"width": WIDTH, "height": 900})
            page.goto(f"http://127.0.0.1:{server.server_port}/")
            page.screenshot(path=path, full_page=True)
            browser.close()
    finally:
        server.shutdown()
