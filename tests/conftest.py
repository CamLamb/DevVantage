"""Shared test helpers: a fake GitHub and a Flask test client."""

import base64
import json
from pathlib import Path

import pytest

from devvantage import eol
from devvantage.app import app
from devvantage.github import GitHub, GitHubError


class FakeGitHub(GitHub):
    """Canned responses by path. Anything else is a 404."""

    def __init__(self, routes=None, files=None):
        """Serve routes as given, and files as contents API responses."""
        super().__init__("test-token")
        self.calls: list[str] = []
        self.routes = {"/user": {"login": "me"}, **(routes or {})}
        for repo, tree in (files or {}).items():
            self.routes[f"/repos/{repo}/contents/"] = [{"name": n} for n in tree]
            for name, text in tree.items():
                content = base64.b64encode(text.encode()).decode()
                self.routes[f"/repos/{repo}/contents/{name}"] = {"content": content}

    def get(self, path, **_params):
        """Return the canned response for path, and note that it was asked for."""
        self.calls.append(path)
        value = self.routes.get(path)
        if value is None:
            raise GitHubError(404, "Not Found")
        if isinstance(value, Exception):
            raise value
        return value


@pytest.fixture
def client(tmp_path):
    """Make a test client from config YAML and a FakeGitHub (or None: signed out)."""

    def make(yaml_text, gh=None):
        path = tmp_path / "devvantage.yaml"
        path.write_text(yaml_text)
        app.config.update(CONFIG=str(path), GH=gh, TESTING=True)
        return app.test_client()

    return make


@pytest.fixture(autouse=True)
def recorded_eol(monkeypatch):
    """endoflife.date answers from tests/recorded/endoflife; no test reaches the network."""

    def fetch(product):
        path = Path(__file__).parent / "recorded" / "endoflife" / f"{product}.json"
        if not path.exists():
            raise OSError("offline")
        return json.loads(path.read_text())["result"]["releases"]

    monkeypatch.setattr(eol, "fetch", fetch)
    eol._cache.clear()
