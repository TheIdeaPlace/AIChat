"""The list control in a real window: the order of updates during a menu,
the chat a menu command acts on, a re-sort that leaves your row in place,
and an announced change to a held row. These build windows: CI or the test
VM only."""
import os
import sys

import pytest

wx = pytest.importorskip("wx")
HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(HERE, "tests"))
sys.path.insert(0, os.path.dirname(os.path.dirname(HERE)))

import measure  # noqa: E402
from listcontrol import AccessibleList, ListState, Policy, Row  # noqa: E402

IS_WINDOWS = wx.Platform == "__WXMSW__"


def rows(*keys):
    return [Row(k, k) for k in keys]


def keys(lst):
    return [r.key for r in lst.shown_rows()]


@pytest.fixture(scope="module")
def app():
    yield wx.GetApp() or wx.App()


@pytest.fixture
def make(app):
    made = []

    def build(policy=None):
        frame = wx.Frame(None, size=(400, 300))
        lst = AccessibleList(frame, ListState("Chats"), "listbox-rows", policy or Policy())
        sizer = wx.BoxSizer(wx.VERTICAL)
        sizer.Add(lst.window, 1, wx.EXPAND)
        frame.SetSizer(sizer)
        frame.Show()
        frame.Raise()
        measure.pump(0.3)
        made.append((frame, lst))
        return lst
    yield build
    for frame, lst in made:
        lst.destroy()
        frame.Destroy()
    measure.pump(0.2)


def move_to(lst, row):
    """The user arrowing to ``row``, as measure.py does it."""
    lb = lst.backing.window
    lb.SetSelection(row)
    evt = wx.CommandEvent(wx.wxEVT_LISTBOX, lb.GetId())
    evt.SetInt(row)
    evt.SetEventObject(lb)
    lb.GetEventHandler().ProcessEvent(evt)
    lst._user_moved()


def on_row(lst, row):
    """Focus in the list, on ``row``; skips where the window can't be in front."""
    lst.focus()
    move_to(lst, row)
    measure.pump(0.3)
    if not (lst.has_focus() and lst.window.GetTopLevelParent().IsActive()):
        pytest.skip("the window couldn't take the focus here")


# -- updates during a menu ----------------------------------------------------------


def test_a_reload_rows_and_a_description_during_a_menu_are_live(make):
    """The default since bld03: rows change under a menu, as Windows' own
    list box does, in the order they come."""
    lst = make()
    lst.update(rows("a", "b", "c"))
    lst._capture()
    lst.menus.menu_opened()
    lst.set_busy("Loading…")
    assert keys(lst) == [] and lst.state.busy_text
    lst.update(rows("x", "y"))
    assert keys(lst) == ["x", "y"] and not lst.state.busy_text
    lst.set_description("2 working")
    assert lst.state.description == "2 working"
    lst.menus.menu_closed()
    lst._tick(None)
    assert keys(lst) == ["x", "y"] and lst.menu_key is None


def test_with_the_hold_they_wait_and_are_written_once_in_order(make):
    """The hold is still a policy: a reload, its rows, then a description
    wait for the menu, and the release writes the rows (not busy) with the
    description."""
    lst = make(Policy(hold_during_menus=True))
    lst.update(rows("a", "b", "c"))
    lst._capture()
    lst.menus.menu_opened()
    lst.set_busy("Loading…")
    lst.update(rows("x", "y"))
    lst.set_description("2 working")
    assert keys(lst) == ["a", "b", "c"]
    lst.menus.menu_closed()
    lst._tick(None)
    assert keys(lst) == ["x", "y"]
    assert not lst.state.busy_text and lst.state.description == "2 working"


def test_with_the_hold_a_reload_after_rows_drops_them(make):
    """Rows that waited, then a new reload: those rows are older than it."""
    lst = make(Policy(hold_during_menus=True))
    lst.update(rows("a", "b"))
    lst._capture()
    lst.menus.menu_opened()
    lst.update(rows("old1", "old2"))
    lst.set_busy("Loading…")
    lst.menus.menu_closed()
    lst._tick(None)
    assert keys(lst) == [] and lst.state.busy_text


# -- the chat a menu command acts on ------------------------------------------------


def test_a_menu_command_acts_on_the_chat_you_opened_the_menu_on(make):
    """#826 with live rows: your chat goes while the menu is open; the row
    you're on is now another chat, and the command still acts on yours."""
    lst = make()
    lst.update(rows("a", "b", "c", "d"))
    move_to(lst, 2)
    assert lst.focused_key == "c" and lst.command_key() == "c"
    lst._capture()
    lst.menus.menu_opened()
    lst.update(rows("a", "b", "d"))
    assert lst.focused_key != "c"
    assert lst.command_key() == "c"
    # A second menu event while the menu is up doesn't take the new row.
    lst._capture()
    assert lst.command_key() == "c"
    lst.menus.menu_closed()
    lst._tick(None)
    assert lst.command_key() == lst.focused_key


def test_a_context_menu_command_acts_on_the_chat_you_opened_it_on(make, monkeypatch):
    lst = make()
    lst.update(rows("a", "b", "c", "d"))
    move_to(lst, 1)
    seen = []

    def popup(_menu):
        lst.update(rows("a", "c", "d"))  # "b" goes while the menu is up
        seen.append((lst.focused_key, lst.command_key()))
        return True
    monkeypatch.setattr(lst.backing.window, "PopupMenu", popup)
    lst.popup_menu(wx.Menu())
    assert seen == [(seen[0][0], "b")] and seen[0][0] != "b"
    assert lst.menu_key is None


# -- re-sorts ----------------------------------------------------------------------


def _child_focus(rec):
    return [e["child"] for e in rec.heard if e["event"] == "focus" and e["child"]]


def test_a_re_sort_that_leaves_your_row_in_place_tells_nothing(make):
    lst = make()
    lst.update(rows("a", "b", "c", "d", "e"))
    on_row(lst, 2)
    if IS_WINDOWS:
        import win_events
        with win_events.ProcessRecorder() as rec:
            measure.pump(0.2)
            rec.heard.clear()
            lst.update(rows("b", "a", "c", "e", "d"))
            measure.pump(0.4)
        assert _child_focus(rec) == [], rec.heard
    else:
        lst.update(rows("b", "a", "c", "e", "d"))
    lb = lst.backing.window
    assert lst.focused_key == "c" and lb.GetSelection() == 2
    assert [lb.GetString(i) for i in range(5)] == ["b", "a", "c", "e", "d"]


@pytest.mark.skipif(not IS_WINDOWS, reason="what Windows' list box reports")
def test_a_re_sort_that_moves_your_row_tells_once(make):
    lst = make()
    lst.update(rows("a", "b", "c", "d", "e"))
    on_row(lst, 2)
    import win_events
    with win_events.ProcessRecorder() as rec:
        measure.pump(0.2)
        rec.heard.clear()
        lst.update(rows("c", "a", "b", "d", "e"))
        measure.pump(0.4)
    assert lst.focused_key == "c"
    assert _child_focus(rec) == [1], rec.heard


# -- an announced change -----------------------------------------------------------


@pytest.mark.skipif(not IS_WINDOWS, reason="the held row is Windows' list box's")
def test_an_announced_change_ends_a_hold_and_is_told_as_a_name_change(make):
    """bld03's step 6: Ctrl+R's reset was held on the row showing "needs
    you"; Ctrl+6 then gave "needs you" again, announced. The screen doesn't
    change, but the change is told once, as a name change, on the same row
    object, and nothing is held after it."""
    lst = make()
    lst.update([Row("a", "a"), Row("c", "c, needs you"), Row("d", "d")])
    on_row(lst, 1)
    lst.update([Row("a", "a"), Row("c", "c, idle"), Row("d", "d")])
    assert lst.held == "c"
    acc = lst.backing.acc
    before = acc.GetChild(2)[1]
    import win_events
    with win_events.ProcessRecorder() as rec:
        measure.pump(0.2)
        rec.heard.clear()
        lst.update([Row("a", "a"), Row("c", "c, needs you"), Row("d", "d")], announce={"c"})
        measure.pump(0.4)
    assert lst.held is None
    assert [e for e in rec.heard if e["event"] == "name" and e["child"] == 2] != [], rec.heard
    assert len([e for e in rec.heard if e["event"] == "name"]) == 1, rec.heard
    assert _child_focus(rec) == [], rec.heard
    assert acc.GetChild(2)[1] is before


@pytest.mark.skipif(not IS_WINDOWS, reason="the rewrite and its row objects are Windows' list box's")
def test_an_announced_rewrite_keeps_the_row_object(make):
    """The owner's decision after bld03 (revising decision 2): an announced
    rewrite keeps the row's object, so NVDA's say-line still reads it."""
    lst = make()
    lst.update([Row("a", "a"), Row("c", "c, idle"), Row("d", "d")])
    on_row(lst, 1)
    acc = lst.backing.acc
    before = acc.GetChild(2)[1]
    lst.update([Row("a", "a"), Row("c", "c, working"), Row("d", "d")], announce={"c"})
    measure.pump(0.2)
    assert lst.backing.window.GetString(1) == "c, working"
    assert acc.GetChild(2)[1] is before
    assert before.GetName(0)[1] == "c, working"


@pytest.mark.skipif(not IS_WINDOWS, reason="the held row is Windows' list box's")
def test_a_menu_command_that_moves_a_held_row_writes_it_once(make):
    """bld03's step 22 with live rows: your row's change is held, then a menu
    command moves the rows. The command's own update writes your row, by key,
    at its new place, with its new text, reported once; the release after it
    has nothing left to write."""
    lst = make()
    lst.update(rows("a", "b", "c", "d", "e"))
    on_row(lst, 2)
    lst.update([Row(k, f"{k}, new" if k == "c" else k) for k in "abcde"])
    assert lst.held == "c"
    import win_events
    with win_events.ProcessRecorder() as rec:
        measure.pump(0.2)
        rec.heard.clear()
        lst._capture()
        lst.menus.menu_mode(True)    # Alt+V
        lst.menus.menu_mode(False)   # W chosen: the menu is over, its command runs
        lst.update([Row(k, f"{k}, new" if k == "c" else k) for k in "ace"])
        assert lst.held is None
        assert lst.backing.window.GetString(1) == "c, new"
        lst._tick(None)
        measure.pump(0.4)
    assert lst.focused_key == "c" and not lst.menus.holding
    assert _child_focus(rec) == [2], rec.heard
