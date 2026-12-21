from datetime import date

import pytest

from devvantage import eol
from devvantage.versions import check

TODAY = date(2026, 12, 21)  # the day the responses were recorded


@pytest.mark.parametrize(
    ("name", "value", "amber", "level", "reason"),
    [
        (
            "python",
            "3.10.4",
            False,
            "bad",
            "Past end of life: python 3.10 reached end of life on 1 Oct 2026",
        ),
        (
            "wagtail",
            "8.0.2",
            False,
            "warn",
            "End of life soon: wagtail 8.0 reaches end of life on 2 Feb 2027",
        ),
        (
            "django",
            "5.2.20",
            False,
            "ok",
            "Security fixes only: django 5.2 gets security fixes only, until 30 Apr 2028",
        ),
        (
            "django",
            "5.2.20",
            True,
            "warn",
            "Security fixes only: django 5.2 gets security fixes only, until 30 Apr 2028",
        ),
        ("python", "3.14.2", False, "ok", "Patch behind: 3.14.11 is available"),
        (
            "python",
            "3.14",
            False,
            "ok",
            "Supported until 31 Oct 2030",
        ),  # no patch number
        (
            "python",
            "3.1.5",
            False,
            "bad",
            "Past end of life: python 3.1 reached end of life on 9 Apr 2012",
        ),  # not 3.10
        (
            "wagtail",
            "8.1.1",
            False,
            "ok",
            "Supported until 4 May 2027",
        ),  # EOL 134 days away
    ],
)
def test_rules(name, value, amber, level, reason):
    assert eol.rule(name, value, amber=amber, today=TODAY) == (level, reason)


def test_unknown_products_and_cycles():
    assert eol.rule("rabbitmq", "3.13", today=TODAY) is None
    assert eol.rule("python", "1.0", today=TODAY) is None


def test_minimum_is_checked_first_then_eol(monkeypatch):
    monkeypatch.setattr(eol, "rule", lambda *a, **k: ("bad", "Past end of life: x"))
    assert (
        check("python", "3.11.9", "x", "3.12", eol_rules={})["reason"]
        == "Below the team minimum of 3.12"
    )
    assert (
        check("python", "3.12.4", "x", "3.12", eol_rules={})["reason"]
        == "Past end of life: x"
    )
    assert check("python", "3.12.4", "x", "3.12")["level"] == "ok"  # eol: false


def test_cached_and_site_down(monkeypatch):
    calls = []
    monkeypatch.setattr(eol, "_fetch", lambda p: calls.append(p) or [])
    eol.releases("python")
    eol.releases("python")
    monkeypatch.setattr(eol, "_fetch", lambda p: (_ for _ in ()).throw(OSError("down")))
    assert eol.releases("django") == [] == eol.releases("django")
    assert calls == ["python"]
