import pytest

from devvantage.config import ConfigError, ConfigLoader


def test_minimal(config):
    c = config({"github": {"org": "acme"}, "projects": [{"repo": "web"}]})
    assert c.projects[0].repo == "acme/web"
    assert c.projects[0].name == "web"
    assert c.discover == ()


def test_repo_needs_owner(config):
    with pytest.raises(ConfigError, match="no owner"):
        config({"projects": [{"repo": "web"}]})


def test_discover_forms(config):
    c = config({"github": {"org": "acme"}, "discover": [{"org": "acme"}, {"team": "platform"}, {"user": "someone", "topic": "Web"}]})
    assert [r.label for r in c.discover] == ["org acme", "team acme/platform", "user someone with topic web"]
    assert config({"github": {"org": "acme"}, "discover": True}).discover[0].org == "acme"
    assert config({"discover": {"org": "acme"}}).discover[0].org == "acme"


def test_discover_errors(config):
    with pytest.raises(ConfigError):
        config({"discover": [{"team": "platform"}]})
    with pytest.raises(ConfigError):
        config({"discover": [{"user": "a", "org": "b"}]})


def test_bad_severity(config):
    with pytest.raises(ConfigError, match="unknown severity"):
        config({"sla_days": {"urgent": 3}})


def test_duplicate_names(config):
    with pytest.raises(ConfigError, match="twice"):
        config({"github": {"org": "a"}, "projects": [{"repo": "x"}, {"repo": "y", "name": "x"}]})


def test_loader_rereads_on_change(tmp_path):
    path = tmp_path / "devvantage.yaml"
    path.write_text("github: {org: one}\n")
    loader = ConfigLoader(path)
    assert loader.load().org == "one"
    path.write_text("github: {org: two}\n")
    import os

    os.utime(path, (path.stat().st_atime, path.stat().st_mtime + 5))
    assert loader.load().org == "two"


def test_loader_missing(tmp_path):
    with pytest.raises(ConfigError, match="no config file"):
        ConfigLoader(tmp_path / "nope.yaml").load()


def test_example_config_parses():
    from pathlib import Path

    loader = ConfigLoader(Path(__file__).parent.parent / "devvantage.example.yaml")
    c = loader.load()
    assert c.discover and c.projects[0].repo == "your-org/web-portal"
