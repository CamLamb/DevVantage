import json
import urllib.error
from datetime import date
from pathlib import Path

import pytest

from devvantage import core, rules, views
from devvantage.eol import EndOfLife, find_cycle
from devvantage.models import Version

RECORDED = Path(__file__).parent / "recorded" / "endoflife"
TODAY = date(2026, 12, 21)  # the day the responses were recorded


class RecordedEOL(EndOfLife):
    """Serves the recorded responses; unknown products are a 404, as on the real site."""

    def __init__(self, fail=False):
        super().__init__()
        self.calls, self.fail = [], fail

    def _request(self, product):
        self.calls.append(product)
        path = RECORDED / f"{product}.json"
        if self.fail:
            raise urllib.error.URLError("offline")
        if not path.exists():
            raise urllib.error.HTTPError("", 404, "Not Found", None, None)
        return json.loads(path.read_text())

    def today(self):
        return TODAY


@pytest.fixture
def eol():
    return RecordedEOL()


def check(eol, name, value, minimum=None):
    return rules.evaluate(Version(name, value, "test"), minimum, cycle=eol.lookup(name, value), today=TODAY)


def test_find_cycle_takes_longest_match(eol):
    cycles = eol.cycles("python")
    assert find_cycle(cycles, "3.12.4").cycle == "3.12"
    assert find_cycle(cycles, "3.1").cycle == "3.1"  # not 3.10 or 3.12
    assert find_cycle(eol.cycles("nodejs"), "24.1.0").cycle == "24"
    assert find_cycle(cycles, "nonsense") is None
    c = eol.lookup("django", "5.2.3")
    assert (c.eol, c.support, c.latest) == (date(2028, 4, 30), date(2025, 12, 3), "5.2.20")


def test_rules(eol):
    s = check(eol, "python", "3.10.4")
    assert (s.level, s.label) == ("bad", "Past end of life")
    assert s.reason.startswith("Past end of life: python 3.10 reached end of life on 1 Oct 2026")
    s = check(eol, "wagtail", "8.0.2")
    assert (s.level, s.label) == ("warn", "End of life soon") and "2 Feb 2027 (in 43 days)" in s.reason
    assert check(eol, "wagtail", "8.1.1").level == "ok"  # EOL 134 days away
    s = check(eol, "python", "3.12")
    assert (s.level, s.label) == ("note", "Security fixes only")
    s = check(eol, "python", "3.14.2")
    assert (s.level, s.label) == ("note", "Patch behind") and "latest 3.14 release, 3.14.11" in s.reason
    assert check(eol, "python", "3.14").level == "ok"  # no patch number, no patch note
    s = check(eol, "python", "3.14.11", minimum="3.12")
    assert s.reason == "OK: At or above the team minimum of 3.12; python 3.14 is supported until 31 Oct 2030"
    assert rules.evaluate(Version("rabbitmq", "3.13", "x")).level == "unknown"


def test_stricter_rule_wins_and_tooltip_names_it(eol):
    s = check(eol, "python", "3.13.2", minimum="3.14")  # also security-only and patch-behind
    assert (s.level, s.label) == ("bad", "Below minimum")
    assert s.reason.startswith("Below minimum: Below the team minimum of 3.14. Also: security fixes only")
    s = check(eol, "python", "3.10.22", minimum="3.10")  # meets the minimum, but past EOL
    assert s.label == "Past end of life"


def test_config_products_and_switches(eol, config):
    c = config({"eol": {"postgres": "amazon-rds-postgresql", "django": False}, "security_only": "amber"})
    assert c.eol_products["postgres"] == "amazon-rds-postgresql" and "django" not in c.eol_products
    assert core.status(Version("django", "4.2.1", "x"), None, config=c, eol=eol).level == "unknown"
    s = core.status(Version("python", "3.12", "x"), None, config=c, eol=eol)
    assert (s.level, s.label) == ("warn", "Security fixes only")
    assert core.status(Version("python", "3.12", "x"), None, config=config({}), eol=eol).level == "note"
    assert core.status(Version("python", "3.9", "x"), None, config=config({"eol": False}), eol=eol).level == "unknown"
    assert "django" not in eol.calls


def test_cached_for_the_day_and_site_down(eol):
    eol.lookup("python", "3.12")
    eol.lookup("python", "3.13")
    eol.lookup("nosuchproduct", "1.0")
    eol.lookup("nosuchproduct", "1.0")
    assert eol.calls == ["python", "nosuchproduct"]
    down = RecordedEOL(fail=True)
    assert down.lookup("python", "3.9") is None
    assert down.lookup("python", "3.9") is None and down.calls == ["python", "python"]  # retried, not cached


def test_views(fake, config, eol):
    gh = fake(
        routes={"/repos/acme/web": {"default_branch": "main"}, "/repos/acme/web/pulls": []},
        files={"acme/web": {".python-version": "3.10.4\n", "poetry.lock": '[[package]]\nname = "wagtail"\nversion = "8.0.2"\n'}},
    )
    c = config({"github": {"org": "acme"}, "watch": {"pypi": ["wagtail"]}, "projects": [{"repo": "web"}]})
    report = core.build_report(gh, c, c.projects[0], detail=True, eol=eol)
    html = views.project(c, report, list(c.projects))
    assert "<th>End of life</th>" in html
    assert 'class="eol-date bad" href="https://endoflife.date/python"' in html
    assert 'class="eol-date warn" href="https://endoflife.date/wagtail"' in html
    assert report.below_minimum == 1 and "Below minimum or past EOL" in views.summary_cards([report])

    # Only rows needing action get a chip; notes are quiet on the Project page and invisible on Home
    assert 'class="chip bad"' in views.status_cell(check(eol, "python", "3.10.4"))
    assert views.status_cell(check(eol, "python", "3.14.11", minimum="3.12")).startswith('<span class="ok-text"')
    assert ">–<" in views.status_cell(rules.evaluate(Version("rabbitmq", "3.13", "x")))
    patch = check(eol, "python", "3.14.2")
    assert ">3.14.11 available<" in views.status_cell(patch) and 'class="chip ok"' in views.version_chip(patch)
    assert '<span class="muted"' in views.status_cell(check(eol, "python", "3.12"))
