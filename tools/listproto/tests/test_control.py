"""The list control in a real window: updates during a menu, the chat a menu
command acts on, re-sorts, and announced changes. These build windows: CI or
the test VM only. Menus are driven through the control's own handlers (wx's
menu events, Windows' menu mode, PopupMenu), not its internals."""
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
IS_MAC = wx.Platform == "__WXMAC__"
not_mac_menu_bar = pytest.mark.skipif(IS_MAC, reason="a Mac's menu bar isn't watched (target.py)")


def rows(*keys):
    return [Row(k, k) for k in keys]


def keys(lst):
    return [r.key for r in lst.shown_rows()]


@pytest.fixture
def make(app):
    made = []

    def build(policy=None, backing="listbox-rows"):
        frame = wx.Frame(None, size=(400, 300))
        lst = AccessibleList(frame, ListState("Chats"), backing, policy or Policy())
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


def on_row(lst, row):
    """Focus in the list, on ``row``; skips where the window can't be in front."""
    lst.focus()
    move_to(lst, row)
    measure.pump(0.3)
    if not (lst.has_focus() and lst.window.GetTopLevelParent().IsActive()):
        pytest.skip("the window couldn't take the focus here")


def menu_opened(lst):
    lst._menu_opened(wx.MenuEvent(wx.wxEVT_MENU_OPEN))


def menu_closed(lst):
    lst._menu_closed(wx.MenuEvent(wx.wxEVT_MENU_CLOSE))


def menu_mode(lst, on):
    lst._menu_mode(on, lst.window.GetTopLevelParent().GetHandle())


def _child_focus(rec):
    return [e["child"] for e in rec.heard if e["event"] == "focus" and e["child"]]


def _names(rec):
    return [e["child"] for e in rec.heard if e["event"] == "name"]


# -- updates during a menu ----------------------------------------------------------


def test_a_reload_rows_and_a_description_during_a_menu_are_live(make):
    """The default since bld03: rows change under a menu, as Windows' own
    list box does, in the order they come."""
    lst = make()
    lst.update(rows("a", "b", "c"))
    menu_opened(lst)
    lst.set_busy("Loading…")
    assert keys(lst) == [] and lst.state.busy_text
    lst.update(rows("x", "y"))
    assert keys(lst) == ["x", "y"] and not lst.state.busy_text
    lst.set_description("2 working")
    assert lst.state.description == "2 working"
    menu_closed(lst)
    assert keys(lst) == ["x", "y"]


@not_mac_menu_bar
def test_with_the_hold_they_wait_and_are_written_once_in_order(make):
    """The hold is still a policy: a reload, its rows, then a description
    wait for the menu, and the release writes the rows (not busy) with the
    description."""
    lst = make(Policy(hold_during_menus=True))
    lst.update(rows("a", "b", "c"))
    menu_opened(lst)
    lst.set_busy("Loading…")
    lst.update(rows("x", "y"))
    lst.set_description("2 working")
    assert keys(lst) == ["a", "b", "c"]
    menu_closed(lst)
    lst._tick(None)
    assert keys(lst) == ["x", "y"]
    assert not lst.state.busy_text and lst.state.description == "2 working"


@not_mac_menu_bar
def test_with_the_hold_a_reload_after_rows_drops_them(make):
    """Rows that waited, then a new reload: those rows are older than it."""
    lst = make(Policy(hold_during_menus=True))
    lst.update(rows("a", "b"))
    menu_opened(lst)
    lst.update(rows("old1", "old2"))
    lst.set_busy("Loading…")
    menu_closed(lst)
    lst._tick(None)
    assert keys(lst) == [] and lst.state.busy_text


# -- the chat a menu command acts on ------------------------------------------------


def test_a_menu_bar_command_acts_on_the_chat_you_opened_the_menu_on(make, monkeypatch):
    """#826 with live rows: Alt+V, your chat goes while the menu is open; the
    row you're on is now another chat, and the command still acts on yours.
    The tick after the command ends it."""
    from listcontrol import menumode
    lst = make()
    lst.update(rows("a", "b", "c", "d"))
    on_row(lst, 2)
    assert lst.command_key() == "c"
    monkeypatch.setattr(menumode, "in_menu_mode", lambda: True)  # as Windows says, menu up
    if IS_WINDOWS:
        menu_mode(lst, True)          # Alt: the menu bar
    else:
        menu_opened(lst)              # no menu mode to read: the first drop-down
    lst.update(rows("a", "b", "d"))
    menu_opened(lst)                  # a drop-down opened after the rows moved
    assert lst.focused_key != "c"
    assert lst.command_key() == "c"
    menu_closed(lst)
    if not IS_WINDOWS:
        menu_closed(lst)
    monkeypatch.setattr(menumode, "in_menu_mode", lambda: False)
    menu_mode(lst, False)
    assert lst.command_key() == "c"   # the command runs now
    lst._tick(None)
    assert lst.command_key() == lst.focused_key and not lst.target.active


@not_mac_menu_bar
def test_a_dialog_the_command_opens_keeps_the_chat_it_acts_on(make):
    """A command that asks first (bld04's review, finding 3): the list loses
    the focus to the dialog, your chat goes under it, and after the dialog the
    command still acts on yours. Ended at the tick after the command returns."""
    lst = make()
    lst.update(rows("a", "b", "c", "d"))
    on_row(lst, 1)
    menu_opened(lst)                  # a menu item's shortcut key
    frame = lst.window.GetTopLevelParent()
    dialog = wx.Dialog(frame, title="Hide this chat?")
    seen = []

    def inside():
        lst.update(rows("a", "c", "d"))
        seen.append(lst.command_key())
        wx.CallLater(300, dialog.EndModal, wx.ID_OK)  # ticks run meanwhile
    wx.CallLater(300, inside)
    dialog.ShowModal()
    seen.append(lst.command_key())
    dialog.Destroy()
    menu_closed(lst)                  # the shortcut's menu-close, after its command
    assert seen == ["b", "b"]
    measure.pump(0.4)
    if lst.window.GetTopLevelParent().IsActive():
        assert not lst.target.active


def test_arrowing_ends_a_capture(make):
    lst = make()
    lst.update(rows("a", "b", "c", "d"))
    move_to(lst, 1)
    menu_mode(lst, True)
    menu_mode(lst, False)
    assert lst.target.active and lst.command_key() == "b"
    move_to(lst, 3)
    assert not lst.target.active and lst.command_key() == "d"


def test_losing_the_focus_doesnt_end_a_capture(make):
    lst = make()
    lst.update(rows("a", "b", "c"))
    move_to(lst, 1)
    menu_mode(lst, True)
    lst.update(rows("a", "c"))        # your chat went: the caret moved
    lst._user_moved(arrowed=False)    # the list lost the focus
    assert lst.command_key() == "b"


def test_a_context_menu_command_acts_on_the_chat_you_opened_it_on(make, monkeypatch):
    lst = make()
    lst.update(rows("a", "b", "c", "d"))
    on_row(lst, 1)
    seen = []

    def popup(_menu):
        lst.update(rows("a", "c", "d"))  # "b" goes while the menu is up
        seen.append((lst.focused_key, lst.command_key()))
        return True
    monkeypatch.setattr(lst.backing.window, "PopupMenu", popup)
    lst.popup_menu(wx.Menu())
    assert len(seen) == 1 and seen[0][1] == "b" and seen[0][0] != "b"
    assert not lst.target.active      # ended as PopupMenu returned


# -- re-sorts ----------------------------------------------------------------------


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


# -- held rows and announced changes (Windows' list box) ----------------------------

windows_only = pytest.mark.skipif(not IS_WINDOWS, reason="held rows are Windows' list box's")


@windows_only
def test_a_menu_command_that_moves_a_held_row_writes_it_once(make):
    """bld03's step 22 with live rows: your row's change is held, then a menu
    command moves the rows. The command's own update writes your row, by key,
    at its new place, with its new text, reported once; the tick after has
    nothing left to write."""
    lst = make()
    lst.update(rows("a", "b", "c", "d", "e"))
    on_row(lst, 2)
    lst.update([Row(k, f"{k}, new" if k == "c" else k) for k in "abcde"])
    assert lst.held == "c"
    import win_events
    with win_events.ProcessRecorder() as rec:
        measure.pump(0.2)
        rec.heard.clear()
        menu_mode(lst, True)          # Alt+V
        menu_mode(lst, False)         # W chosen: the menu is over, its command runs
        lst.update([Row(k, f"{k}, new" if k == "c" else k) for k in "ace"])
        assert lst.held is None
        assert lst.backing.window.GetString(1) == "c, new"
        lst._tick(None)
        measure.pump(0.4)
    assert lst.focused_key == "c" and not lst.target.active
    assert _child_focus(rec) == [2], rec.heard


@windows_only
def test_a_held_row_is_written_when_a_real_menu_ends_with_no_command(make):
    """Alt+V, Escape, Escape: written once at the tick after menu mode ends."""
    lst = make()
    lst.update(rows("a", "b", "c"))
    on_row(lst, 1)
    lst.update([Row("a", "a"), Row("b", "b, new"), Row("c", "c")])
    assert lst.held == "b"
    menu_mode(lst, True)
    menu_mode(lst, False)
    assert lst.held == "b"
    lst._tick(None)
    assert lst.held is None and lst.backing.window.GetString(1) == "b, new"


@windows_only
def test_a_shortcut_key_alone_doesnt_write_a_held_row(make):
    lst = make()
    lst.update(rows("a", "b", "c"))
    on_row(lst, 1)
    lst.update([Row("a", "a"), Row("b", "b, new"), Row("c", "c")])
    menu_opened(lst)                  # Ctrl+4 again, say
    lst._tick(None)
    assert lst.held == "b" and not lst.target.active


@windows_only
def test_an_announced_change_ends_a_hold_and_is_told_as_a_name_change(make):
    """bld03's step 6: Ctrl+R's reset was held on the row showing "needs
    you"; Ctrl+6 then gave "needs you" again, announced. The screen doesn't
    change, but the change is told once, as a name change, and nothing is
    held after it."""
    lst = make()
    lst.update([Row("a", "a"), Row("c", "c, needs you"), Row("d", "d")])
    on_row(lst, 1)
    lst.update([Row("a", "a"), Row("c", "c, idle"), Row("d", "d")])
    assert lst.held == "c"
    import win_events
    with win_events.ProcessRecorder() as rec:
        measure.pump(0.2)
        rec.heard.clear()
        lst.update([Row("a", "a"), Row("c", "c, needs you"), Row("d", "d")], announce={"c"})
        measure.pump(0.4)
    assert lst.held is None
    assert _names(rec) == [2], rec.heard
    assert _child_focus(rec) == [], rec.heard


@windows_only
def test_an_announced_rewrite_tells_its_name_once(make):
    """The owner's decision after bld03 (revising decision 2): an announced
    rewrite is told as a name change on the row, so NVDA's say-line reads
    the new text. The list box's own focus report for the rewrite is at
    most one."""
    lst = make()
    lst.update([Row("a", "a"), Row("c", "c, idle"), Row("d", "d")])
    on_row(lst, 1)
    acc = lst.backing.acc
    import win_events
    with win_events.ProcessRecorder() as rec:
        measure.pump(0.2)
        rec.heard.clear()
        lst.update([Row("a", "a"), Row("c", "c, working"), Row("d", "d")], announce={"c"})
        measure.pump(0.4)
    assert lst.backing.window.GetString(1) == "c, working"
    assert acc.GetName(2)[1] == "c, working"
    assert _names(rec).count(2) == 1, rec.heard
    assert len(_child_focus(rec)) <= 1, rec.heard


@windows_only
def test_a_held_row_is_named_with_its_given_text(make):
    """While a change to your row is held on screen, its name is the text as
    given (say-line is right); once you leave it, the screen catches up."""
    lst = make()
    lst.update([Row("a", "a"), Row("c", "c, idle"), Row("d", "d")])
    on_row(lst, 1)
    acc = lst.backing.acc
    lst.update([Row("a", "a"), Row("c", "c, working"), Row("d", "d")])
    assert lst.held == "c" and lst.backing.window.GetString(1) == "c, idle"
    assert acc.GetName(2)[1] == "c, working"
    move_to(lst, 0)
    measure.pump(0.3)
    assert lst.held is None and lst.backing.window.GetString(1) == "c, working"
    assert acc.GetName(2)[1] == "c, working"


@windows_only
def test_rows_are_child_ids_and_accfocus_answers_the_focused_row(make):
    """bld05: accChild leaves rows as Windows' simple child ids. NVDA drops a
    focus report on a reused child id when it holds the row as an object
    from accChild (bld04's acceptance: the row taking yours' place wasn't
    read); a simple child id it never takes for a repeat. accFocus still
    answers the focused row as an object (#800)."""
    lst = make()
    lst.update(rows("a", "b", "c"))
    on_row(lst, 2)
    acc = lst.backing.acc
    assert acc.GetChild(3)[0] == wx.ACC_NOT_IMPLEMENTED
    status, child, obj = acc.GetFocus()
    assert status == wx.ACC_OK and child == 0 and obj is not None
    import win_events
    assert win_events.acc_focus(lst.focus_window.GetHandle()) == "object: c"


@windows_only
def test_backing_1_leaves_row_names_to_windows(make):
    """Only backing 2 names rows itself (their given text)."""
    lst = make(backing="listbox")
    lst.update(rows("a", "b"))
    assert lst.backing.acc.GetName(1)[0] == wx.ACC_NOT_IMPLEMENTED
    lst2 = make()
    lst2.update(rows("a", "b"))
    assert lst2.backing.acc.GetName(2) == (wx.ACC_OK, "b")
    assert lst2.backing.acc.GetName(3)[0] == wx.ACC_NOT_IMPLEMENTED  # past the end


@windows_only
def test_a_context_menu_command_that_moves_a_held_row_writes_it_once(make, monkeypatch):
    """The review of c90c8245, finding 1: the command runs inside PopupMenu,
    after the menu is gone; its update writes the held row, once."""
    lst = make()
    lst.update(rows("a", "b", "c", "d", "e"))
    on_row(lst, 2)
    lst.update([Row(k, f"{k}, new" if k == "c" else k) for k in "abcde"])
    assert lst.held == "c"

    def popup(_menu):
        lst.update([Row(k, f"{k}, new" if k == "c" else k) for k in "acde"])  # Hide "b"
        return True
    monkeypatch.setattr(lst.backing.window, "PopupMenu", popup)
    import win_events
    with win_events.ProcessRecorder() as rec:
        measure.pump(0.2)
        rec.heard.clear()
        lst.popup_menu(wx.Menu())
        measure.pump(0.4)
    assert lst.held is None and lst.backing.window.GetString(1) == "c, new"
    assert _child_focus(rec) == [2], rec.heard


@windows_only
def test_after_a_real_menu_only_the_first_update_writes_the_held_row(make):
    """The review of c90c8245, finding 3: a reply streaming into your row
    just after a menu holds again after the first write."""
    lst = make()
    lst.update(rows("a", "b", "c"))
    on_row(lst, 1)
    lst.update([Row("a", "a"), Row("b", "b, 1"), Row("c", "c")])
    assert lst.held == "b"
    menu_mode(lst, True)
    menu_mode(lst, False)
    lst.update([Row("a", "a"), Row("b", "b, 2"), Row("c", "c")])
    assert lst.held is None and lst.backing.window.GetString(1) == "b, 2"
    lst.update([Row("a", "a"), Row("b", "b, 3"), Row("c", "c")])
    assert lst.held == "b" and lst.backing.window.GetString(1) == "b, 2"


@windows_only
def test_a_routine_update_that_writes_your_held_row_uses_up_the_write(make):
    """After a menu, the first update that changes your row writes it; the
    next change is held as usual."""
    lst = make()
    lst.update(rows("a", "b", "c"))
    on_row(lst, 1)
    lst.update([Row("a", "a"), Row("b", "b, 1"), Row("c", "c")])
    assert lst.held == "b"
    menu_mode(lst, True)
    menu_mode(lst, False)
    lst.update([Row("a", "a, x"), Row("b", "b, 1"), Row("c", "c")])  # routine: writes yours too
    assert lst.held is None
    lst.update([Row("a", "a, x"), Row("b", "b, 2"), Row("c", "c")])  # later: held again
    assert lst.held == "b"


@windows_only
def test_a_routine_update_without_your_row_changing_keeps_the_write(make):
    lst = make()
    lst.update(rows("a", "b", "c"))
    on_row(lst, 1)
    menu_mode(lst, True)
    menu_mode(lst, False)
    lst.update([Row("a", "a, x"), Row("b", "b"), Row("c", "c")])  # not your row
    lst.update([Row("a", "a, x"), Row("b", "b, renamed"), Row("c", "c")])  # the command's
    assert lst.held is None and lst.backing.window.GetString(1) == "b, renamed"


@pytest.mark.parametrize("backing", ["listbox-rows", "listctrl", "dataview"])
def test_a_reload_during_a_menu_keeps_the_chat_a_command_acts_on(make, backing):
    """The review of c90c8245, finding 5: emptying the list isn't arrowing,
    on backings whose emptying sends selection events."""
    lst = make(backing=backing)
    lst.update(rows("a", "b", "c"))
    if backing.startswith("listbox"):
        move_to(lst, 1)
    else:
        lst.backing._focus_row(1)
        lst._user_moved()
    assert lst.focused_key == "b"
    menu_mode(lst, True)
    lst.set_busy("Loading…")
    assert lst.target.active and lst.command_key() == "b"


def test_a_list_in_a_modal_dialog_ends_its_capture(app):
    """The review of c90c8245, finding 2: the list's own modal window isn't
    a dialog of the command's."""
    dialog = wx.Dialog(None, title="Columns")
    lst = AccessibleList(dialog, ListState("Columns"), "listbox-rows", Policy())
    sizer = wx.BoxSizer(wx.VERTICAL)
    sizer.Add(lst.window, 1, wx.EXPAND)
    dialog.SetSizer(sizer)
    lst.update(rows("a", "b"))
    ended = []

    def inside():
        menu_mode(lst, True)
        menu_mode(lst, False)
        lst._top.IsActive = lambda: True  # in front or not, on CI
        lst._tick(None)
        ended.append(not lst.target.active)
        dialog.EndModal(wx.ID_OK)
    wx.CallLater(300, inside)
    dialog.ShowModal()
    lst.destroy()
    dialog.Destroy()
    assert ended == [True]


@windows_only
@pytest.mark.parametrize("backing", ["listbox", "listbox-rows"])
def test_your_row_going_reports_the_row_in_its_place_once(make, backing):
    """Your row went and the next took its place (same child id): one focus
    report, the list box's own, as Windows' list box gives it (the contract).
    bld04's acceptance found NVDA silent on backing 2 here: it held the row
    as an object from accChild, and took the report on the reused child id
    for a repeat. Fixed in the accessible (bld05), not with more reports."""
    lst = make(backing=backing)
    lst.update(rows("a", "b", "c", "d"))
    on_row(lst, 2)
    import win_events
    with win_events.ProcessRecorder() as rec:
        measure.pump(0.2)
        rec.heard.clear()
        lst.update(rows("a", "b", "d"))
        measure.pump(0.4)
    assert lst.focused_key == "d"
    focus = [e["child"] for e in rec.heard if e["event"] == "focus"]
    assert focus == [3], rec.heard
    # What a screen reader asking about that report gets: the new row.
    assert win_events.name_from_event(lst.focus_window.GetHandle(), 3) == "d"


@windows_only
def test_your_row_going_from_the_end_needs_no_list_report(make):
    """The last row went: the row now yours has another child id, read as is."""
    lst = make()
    lst.update(rows("a", "b", "c"))
    on_row(lst, 2)
    import win_events
    with win_events.ProcessRecorder() as rec:
        measure.pump(0.2)
        rec.heard.clear()
        lst.update(rows("a", "b"))
        measure.pump(0.4)
    focus = [e["child"] for e in rec.heard if e["event"] == "focus"]
    assert focus == [2], rec.heard
