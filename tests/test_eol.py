import json
import threading
from datetime import date
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest

from devvantage import core, rules, views
from devvantage.eol import Cycle, EndOfLife, EOLError, find_cycle
from devvantage.models import Version

RECORDED = Path(__file__).parent / "recorded" / "endoflife"
TODAY = date(2026, 12, 21)  # the day the responses were recorded


class RecordedEOL(EndOfLife):
    """Serves the recorded responses; unknown products are a 404, as on the real site."""

    def __init__(self, fail=False):
        super().__init__(api="https://endoflife.invalid/api")
        self.calls = []
        self.fail = fail

    def _request(self, product):
        self.calls.append(product)
        if self.fail:
            raise EOLError("could not reach endoflife.date: offline")
        path = RECORDED / f"{product}.json"
        return json.loads(path.read_text()) if path.exists() else None

    def today(self):
        return TODAY


@pytest.fixture
def eol():
    return RecordedEOL()


def check(eol, name, value, minimum=None, product=None):
    cycle = eol.lookup(product or name, value)
    return rules.evaluate(Version(name, value, "test"), minimum, cycle=cycle, today=TODAY)


# Matching a version to its cycle --------------------------------------------


def test_find_cycle_takes_longest_match(eol):
    cycles = eol.cycles("python")
    assert find_cycle(cycles, "3.12.4").cycle == "3.12"
    assert find_cycle(cycles, "3.1").cycle == "3.1"  # not 3.10 or 3.12
    assert find_cycle(cycles, "3.10.2").cycle == "3.10"
    assert find_cycle(eol.cycles("nodejs"), "24.1.0").cycle == "24"
    assert find_cycle(cycles, "python:3.13-slim").cycle == "3.13"
    assert find_cycle(cycles, "nonsense") is None


def test_recorded_fields_parse(eol):
    c = eol.lookup("django", "5.2.3")
    assert c.eol == date(2028, 4, 30) and c.support == date(2025, 12, 3)
    assert c.latest == "5.2.20" and c.lts
    assert c.url == "https://endoflife.date/django"


def test_boolean_dates():
    c = Cycle.from_api("x", {"cycle": "1", "eol": True, "support": False, "latest": "1.0"})
    assert c.eol_on_or_before(TODAY) and c.support_ended(TODAY)
    c = Cycle.from_api("x", {"cycle": "2", "eol": False, "support": True})
    assert not c.eol_on_or_before(TODAY) and not c.support_ended(TODAY)
    # The site's own data names active support "eoas"
    assert Cycle.from_api("x", {"cycle": "3", "eoas": "2020-01-01"}).support == date(2020, 1, 1)


# The rules -------------------------------------------------------------------


def test_past_eol_is_red(eol):
    s = check(eol, "python", "3.10.4")
    assert s.level == "bad" and s.label == "Past end of life"
    assert "python 3.10 reached end of life on 1 Oct 2026" in s.reason


def test_eol_within_90_days_is_amber(eol):
    s = check(eol, "wagtail", "8.0.2")
    assert s.level == "warn" and s.label == "End of life soon"
    assert "2 Feb 2027 (in 43 days)" in s.reason


def test_eol_more_than_90_days_away_is_not_soon(eol):
    s = check(eol, "wagtail", "8.1.1")  # EOL in 134 days, still in active support
    assert s.level == "ok"


def test_security_only_is_amber(eol):
    s = check(eol, "python", "3.12")
    assert s.level == "warn" and s.label == "Security fixes only"
    assert "since 2 Apr 2025, until 31 Oct 2028" in s.reason


def test_behind_on_patches_is_a_note(eol):
    s = check(eol, "python", "3.14.2")
    assert s.level == "note" and s.label == "Patch behind"
    assert "3.14.2 is behind the latest 3.14 release, 3.14.11" in s.reason


def test_no_patch_note_without_a_patch_number(eol):
    assert check(eol, "python", "3.14").level == "ok"


def test_up_to_date_is_ok_and_says_until_when(eol):
    s = check(eol, "python", "3.14.11", minimum="3.12")
    assert s.level == "ok"
    assert "At or above the team minimum of 3.12" in s.reason
    assert "python 3.14 is supported until 31 Oct 2030" in s.reason


def test_stricter_rule_wins_and_tooltip_names_it(eol):
    # Django 5.2.3 is security-only (amber) and patch-behind (note), but below a 6.0 minimum (red).
    s = check(eol, "django", "5.2.3", minimum="6.0")
    assert s.level == "bad" and s.label == "Below minimum"
    assert s.reason.startswith("Below minimum: Below the team minimum of 6.0")
    assert "Also: security fixes only" in s.reason and "patch behind" in s.reason


def test_eol_beats_minimum_when_stricter(eol):
    # 3.10 meets a 3.10 minimum, but is past EOL.
    s = check(eol, "python", "3.10.22", minimum="3.10")
    assert s.level == "bad" and s.label == "Past end of life"


def test_both_red_lists_minimum_first(eol):
    s = check(eol, "python", "3.9.1", minimum="3.12")
    assert s.label == "Below minimum" and "past end of life" in s.reason


def test_unknown_without_minimum_or_data():
    s = rules.evaluate(Version("rabbitmq", "3.13", "x"), today=TODAY)
    assert s.level == "unknown" and s.cycle is None


# Wiring through the core and views ------------------------------------------


def test_core_uses_config_products(eol, config):
    c = config({"eol": {"node": "nodejs", "postgres": "amazon-rds-postgresql", "django": False}})
    assert c.eol_products["postgres"] == "amazon-rds-postgresql"
    assert "django" not in c.eol_products
    s = core.status(Version("node", "20.11.0", ".nvmrc"), "24", config=c, eol=eol)
    assert s.level == "bad" and s.cycle.cycle == "20"
    s = core.status(Version("django", "4.2.1", "uv.lock"), None, config=c, eol=eol)
    assert s.level == "unknown" and "django" not in eol.calls


def test_eol_false_turns_it_off(eol, config):
    c = config({"eol": False})
    assert core.status(Version("python", "3.9", "x"), None, config=c, eol=eol).level == "unknown"
    assert eol.calls == []


def test_bad_eol_config(config):
    from devvantage.config import ConfigError

    with pytest.raises(ConfigError):
        config({"eol": ["python"]})


def test_site_down_degrades_to_minimum_only(config):
    eol = RecordedEOL(fail=True)
    c = config({})
    s = core.status(Version("python", "3.9", "x"), "3.12", config=c, eol=eol)
    assert s.level == "bad" and s.label == "Below minimum" and s.eol_error
    s = core.status(Version("python", "3.14", "x"), None, config=c, eol=eol)
    assert s.level == "unknown" and "offline" in s.reason
    assert eol.calls == ["python"]  # the failure is remembered, not retried per version


def test_cached_for_the_day(eol):
    eol.lookup("python", "3.12")
    eol.lookup("python", "3.13")
    eol.lookup("nosuchproduct", "1.0")
    eol.lookup("nosuchproduct", "1.0")
    assert eol.calls == ["python", "nosuchproduct"]
    eol.clear()
    eol.lookup("python", "3.12")
    assert eol.calls == ["python", "nosuchproduct", "python"]


def test_project_page_shows_eol_column(fake, config, eol):
    gh = fake(
        routes={"/repos/acme/web": {"default_branch": "main"}, "/repos/acme/web/pulls": []},
        files={"acme/web": {".python-version": "3.10.4\n", "poetry.lock": '[[package]]\nname = "wagtail"\nversion = "8.0.2"\n'}},
    )
    c = config({"github": {"org": "acme"}, "watch": {"pypi": ["wagtail"]}, "projects": [{"repo": "web"}]})
    report = core.build_report(gh, c, c.projects[0], detail=True, eol=eol)
    assert {v.version.name: v.label for v in report.versions} == {"python": "Past end of life", "wagtail": "End of life soon"}
    html = views.project(c, report, list(c.projects))
    assert "<th>End of life</th>" in html
    assert 'href="https://endoflife.date/python"' in html and "1 Oct 2026" in html
    assert 'title="Past end of life: python 3.10 reached end of life on 1 Oct 2026. Also: patch behind' in html
    assert report.below_minimum == 1
    assert "Below minimum or past EOL" in views.summary_cards([report])


# The real HTTP client, against a local server serving the recordings ---------


@pytest.fixture
def local_site():
    handler = partial(SimpleHTTPRequestHandler, directory=str(RECORDED))
    handler.log_message = lambda *a: None
    httpd = ThreadingHTTPServer(("127.0.0.1", 0), handler)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{httpd.server_address[1]}"
    httpd.shutdown()
    httpd.server_close()


def test_http_client_against_recordings(local_site):
    client = EndOfLife(api=local_site)
    assert client.lookup("python", "3.12.1").latest == "3.12.16"
    assert client.cycles("not-a-product") is None  # 404


def test_http_client_unreachable():
    client = EndOfLife(api="http://127.0.0.1:9")
    with pytest.raises(EOLError):
        client.cycles("python")
    with pytest.raises(EOLError):  # served from the short error cache
        client.cycles("python")


def test_lts_switch(eol, monkeypatch):
    assert check(eol, "django", "5.2").label == "Security fixes only"  # 5.2 is LTS
    monkeypatch.setattr(rules, "LTS_SECURITY_ONLY_IS_AMBER", False)
    assert check(eol, "django", "5.2").level == "ok"
    assert check(eol, "python", "3.12").label == "Security fixes only"  # not LTS, unchanged
