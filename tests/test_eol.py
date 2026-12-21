import json
import urllib.error
from datetime import date
from pathlib import Path

from devvantage import core, rules, views
from devvantage.eol import EndOfLife, find_cycle
from devvantage.models import ProjectReport, Version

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
        if self.fail or not path.exists():
            raise urllib.error.URLError("offline")
        return json.loads(path.read_text())


EOL = RecordedEOL()


def check(name, value, minimum=None, note=None, amber=False):
    cycle = find_cycle(EOL.cycles(name), value)
    return rules.evaluate(Version(name, value, "test"), minimum, note, cycle, TODAY, amber)


def test_find_cycle_takes_longest_match():
    cycles = EOL.cycles("python")
    assert find_cycle(cycles, "3.12.4").cycle == "3.12"
    assert find_cycle(cycles, "3.1").cycle == "3.1"  # not 3.10
    assert find_cycle(cycles, "nonsense") is None
    c = find_cycle(EOL.cycles("django"), "5.2.3")
    assert (c.eol, c.is_security_only, c.latest) == (date(2028, 4, 30), True, "5.2.20")


def test_rules_strictest_first():
    cases = [
        (check("python", "3.9.1", minimum="3.12"), "bad", "Below minimum"),
        (check("python", "3.10.22", minimum="3.10"), "bad", "Past end of life"),
        (check("wagtail", "8.0.2"), "warn", "End of life soon"),
        (check("python", "3.12", note="Sources disagree: x"), "warn", "Sources disagree"),
        (check("django", "5.2.3"), "note", "Security fixes only"),  # LTS in maintenance: quiet
        (check("django", "5.2.3", amber=True), "warn", "Security fixes only"),
        (check("python", "3.14.2"), "note", "Patch behind"),
        (check("python", "3.14"), "ok", "OK"),  # no patch number, no patch note
        (check("wagtail", "8.1.1"), "ok", "OK"),  # EOL 134 days away
        (rules.evaluate(Version("rabbitmq", "3", "x"), None, None, None, TODAY), "unknown", "–"),
    ]
    assert [(s.level, s.label) for s, *_ in cases] == [(lvl, lab) for _, lvl, lab in cases]
    assert check("python", "3.10.4").reason == "Past end of life: python 3.10 reached end of life on 1 Oct 2026"
    assert check("python", "3.14.2").reason == "Patch behind: 3.14.11 is available"


def test_cached_and_site_down():
    eol = RecordedEOL()
    eol.cycles("python")
    eol.cycles("python")
    assert eol.calls == ["python"]
    down = RecordedEOL(fail=True)
    assert down.cycles("python") == [] == down.cycles("python")
    assert down.calls == ["python"]  # the failure is remembered for a few minutes


def test_eol_false_skips_the_site(fake, config):
    gh = fake(files={"acme/web": {".python-version": "3.9\n"}})
    eol = RecordedEOL()
    c = config({"github": {"org": "acme"}, "eol": False, "projects": [{"repo": "web"}]})
    assert [v.level for v in core.fetch_versions(gh, c.projects[0], c, eol)] == ["unknown"]
    assert eol.calls == []


def test_views(config):
    c = config({"github": {"org": "acme"}, "projects": [{"repo": "web"}]})
    report = ProjectReport(project=c.projects[0], versions=[check("python", "3.10.4"), check("wagtail", "8.0.2")])
    html = views.project(c, report, list(c.projects))
    assert "<th>End of life</th>" in html
    assert 'class="eol-date bad" href="https://endoflife.date/python"' in html
    assert 'class="eol-date warn" href="https://endoflife.date/wagtail"' in html
    assert "Below minimum or past EOL" in views.summary_cards([report])
    # Only rows needing action get a chip; notes are quiet on the Project page and plain on Home
    assert views.status_cell(check("python", "3.14.11")).startswith('<span class="ok-text"')
    assert ">3.14.11 available<" in views.status_cell(check("python", "3.14.2"))
    assert ">Security fixes only<" in views.status_cell(check("django", "5.2.3"))
    assert 'class="chip ok"' in views.version_chip(check("django", "5.2.3"))
