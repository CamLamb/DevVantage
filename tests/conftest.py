# Copyright 2026 Cameron Lamb. MIT licence, see LICENSE.
"""Shared test helpers: a fake GitHub and a Flask test client."""

import base64

import pytest

from devvantage.app import app
from devvantage.github import GitHub, GitHubError


class FakeGitHub(GitHub):
    """Canned responses by path. Anything else is a 404."""

    def __init__(self, routes=None, files=None):
        """Serve routes as given, and files as contents API responses."""
        super().__init__("test-token")
        self.routes = {"/user": {"login": "me"}, **(routes or {})}
        for repo, tree in (files or {}).items():
            self.routes[f"/repos/{repo}/contents/"] = [{"name": n} for n in tree]
            for name, text in tree.items():
                content = base64.b64encode(text.encode()).decode()
                self.routes[f"/repos/{repo}/contents/{name}"] = {"content": content}

    def get(self, path, **_params):
        """Return the canned response for path."""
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
