"""The menu-mode hook's dispatch (listcontrol/menumode.py), with no window:
only a menu bar's start and end go through, with the root window they're for."""
import os
import sys

import pytest

pytest.importorskip("wx")
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from listcontrol import menumode  # noqa: E402


class FakeUser32:
    def GetAncestor(self, hwnd, how):
        return hwnd + 1000  # "the root" of window n is n + 1000


@pytest.fixture
def heard(monkeypatch):
    got = []
    monkeypatch.setattr(menumode, "_user32", FakeUser32(), raising=False)  # not made off Windows
    monkeypatch.setattr(menumode, "in_menu_mode", lambda: False)
    monkeypatch.setattr(menumode, "_watchers", [lambda on, root: got.append((on, root))])
    return got


def test_a_menu_bars_start_and_end_go_through_with_their_root(heard):
    menumode._event(None, menumode.EVENT_SYSTEM_MENUSTART, 5, 0, 0, 0, 0)
    menumode._event(None, menumode.EVENT_SYSTEM_MENUEND, 5, 0, 0, 0, 0)
    assert heard == [(True, 1005), (False, 1005)]


def test_popup_events_are_left_to_popup_menu(heard):
    menumode._event(None, menumode.EVENT_SYSTEM_MENUPOPUPSTART, 5, 0, 0, 0, 0)
    menumode._event(None, menumode.EVENT_SYSTEM_MENUPOPUPEND, 5, 0, 0, 0, 0)
    assert heard == []


def test_an_end_while_still_in_menu_mode_says_so(heard, monkeypatch):
    monkeypatch.setattr(menumode, "in_menu_mode", lambda: True)
    menumode._event(None, menumode.EVENT_SYSTEM_MENUEND, 5, 0, 0, 0, 0)
    assert heard == [(True, 1005)]
