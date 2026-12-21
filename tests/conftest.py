import base64
import json
from pathlib import Path

import pytest

from devvantage.config import parse
from devvantage.github import GitHub, GitHubError


class FakeGitHub(GitHub):
    """Serves canned responses by path; anything else is a 404."""

    def __init__(self, routes=None, files=None):
        super().__init__(token="test-token")
        self.routes = dict(routes or {})
        self.calls = []
        for repo, tree in (files or {}).items():
            self.add_repo_files(repo, tree)

    def add_repo_files(self, repo, tree):
        self.routes[f"/repos/{repo}/contents/"] = [{"name": n, "type": "file"} for n in tree]
        for name, text in tree.items():
            self.routes[f"/repos/{repo}/contents/{name}"] = {
                "type": "file",
                "encoding": "base64",
                "content": base64.b64encode(text.encode()).decode(),
            }

    def _request(self, path):
        self.calls.append(path)
        key = path.split("?", 1)[0]
        if key in self.routes:
            value = self.routes[key]
            if isinstance(value, GitHubError):
                raise value
            return json.loads(json.dumps(value, default=str)), {}
        raise GitHubError(404, "Not Found", path)


@pytest.fixture
def fake():
    return FakeGitHub


@pytest.fixture
def config():
    def make(data):
        return parse(data, Path("devvantage.yaml"))

    return make
