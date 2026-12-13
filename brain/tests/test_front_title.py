"""The front Chrome tab without Screen Recording permission.

macOS hides window titles then; Chrome is asked instead.
"""

import sys
import types

from brain import workflow_watch as ww


def _fake_quartz(monkeypatch, name):
    q = types.SimpleNamespace(
        kCGWindowListOptionOnScreenOnly=1,
        kCGWindowListExcludeDesktopElements=2,
        kCGNullWindowID=0,
        CGWindowListCopyWindowInfo=lambda *_a: [{"kCGWindowLayer": 0, "kCGWindowName": name}],
    )
    monkeypatch.setitem(sys.modules, "Quartz", q)
    monkeypatch.setattr(ww, "FRONT_FILE", None)


def test_a_hidden_window_title_is_asked_from_chrome(monkeypatch):
    _fake_quartz(monkeypatch, None)  # no Screen Recording: macOS gives no name
    monkeypatch.setattr(ww, "chrome_front_title", lambda: "Neue Rechnung · ACME Finanzen")
    assert ww.front_window_title() == "Neue Rechnung · ACME Finanzen"


def test_a_visible_window_title_is_used_as_is(monkeypatch):
    _fake_quartz(monkeypatch, "LinkedIn messages · recruit.demo")
    monkeypatch.setattr(ww, "chrome_front_title", lambda: "should not be asked")
    assert ww.front_window_title() == "LinkedIn messages · recruit.demo"
