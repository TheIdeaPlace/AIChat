"""The one list control (ui/list_control.py, #876) in a real window: what it
writes, where the focus stays, the chat a menu command acts on, held rows,
announced changes, loading, and what Windows tells a screen reader (counted
with win_events, as in the prototype's contract tests on #875). These build
windows: CI or the test VM only. Menus are driven through the control's own
handlers (wx's menu events, Windows' menu mode, PopupMenu)."""
import sys
import time

import pytest

wx = pytest.importorskip("wx")

from markers import atk, msaa, voiceover  # noqa: E402
from thechatplace import platform_paths  # noqa: E402
from thechatplace.list_model import Landing, ListState, Row  # noqa: E402
from thechatplace.ui.list_control import AccessibleList, Policy  # noqa: E402

IS_WINDOWS = sys.platform == "win32"
IS_MAC = sys.platform == "darwin"


def rows(*keys):
    return [Row(k, k) for k in keys]


def keys(lst):
    return [r.key for r in lst.shown_rows()]


def pump(seconds=0.25):
    """Windows' messages (a WinEvent hook's included) and wx's pending calls,
    with no main loop running."""
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        if IS_WINDOWS:
            import ctypes
            from ctypes import wintypes
            user32 = ctypes.WinDLL("user32")
            message = wintypes.MSG()
            while user32.PeekMessageW(ctypes.byref(message), None, 0, 0, 1):
                user32.TranslateMessage(ctypes.byref(message))
                user32.DispatchMessageW(ctypes.byref(message))
        wx.GetApp().ProcessPendingEvents()
        wx.YieldIfNeeded()
        time.sleep(0.01)


@pytest.fixture
def make(app):
    made = []

    def build(policy=None, **kwargs):
        frame = wx.Frame(None, size=(400, 300))
        lst = AccessibleList(frame, ListState("Chats"), policy or Policy(), **kwargs)
        lst.target.grace_s = 0.0  # a Mac's, tested in tests/test_list_target.py
        sizer = wx.BoxSizer(wx.VERTICAL)
        sizer.Add(lst.window, 1, wx.EXPAND)
        frame.SetSizer(sizer)
        frame.Show()
        frame.Raise()
        pump(0.3)
        made.append(frame)
        return lst
    yield build
    for frame in made:
        if frame:
            frame.Destroy()
    pump(0.2)


def move_to(lst, row):
    """The user arrowing to ``row``."""
    lb = lst.window
    lb.SetSelection(row)
    evt = wx.CommandEvent(wx.wxEVT_LISTBOX, lb.GetId())
    evt.SetInt(row)
    evt.SetEventObject(lb)
    lb.GetEventHandler().ProcessEvent(evt)


def on_row(lst, row):
    """Focus in the list, on ``row``; skips where the window can't be in front."""
    lst.focus()
    move_to(lst, row)
    pump(0.3)
    if not (lst.has_focus() and lst.window.GetTopLevelParent().IsActive()):
        pytest.skip("the window couldn't take the focus here")


def menu_opened(lst):
    lst._menu_opened(wx.MenuEvent(wx.wxEVT_MENU_OPEN))


def menu_closed(lst):
    lst._menu_closed(wx.MenuEvent(wx.wxEVT_MENU_CLOSE))


def menu_mode(lst, on):
    lst._menu_mode(on, lst.window.GetTopLevelParent().GetHandle())


def recorder(lst):
    import win_events
    return win_events.Recorder(lambda: (lst.window.GetHandle(),))


def focus_reports(heard):
    return [child for event, child in heard if event == "focus" and child]


def names(heard):
    return [child for event, child in heard if event == "name"]


# -- what it shows and where you stay ------------------------------------------------


def test_rows_are_written_by_key_and_you_stay_on_yours(make):
    lst = make()
    lst.update(rows("a", "b", "c", "d"))
    move_to(lst, 2)
    lst.update(rows("x", "a", "c", "d"))     # one above goes, one above comes
    assert keys(lst) == ["x", "a", "c", "d"] and lst.focused_key == "c"
    lst.update(rows("x", "a", "d"))          # yours goes: its neighbour
    assert lst.focused_key == "d"
    lst.update(rows("x", "a", "d"), landing=Landing.on("a"))
    assert lst.focused_key == "a" and lst.selected_key == "a"
    assert lst.index_of("d") == 2 and lst.row("d").text == "d"


def test_moves_are_told_once_by_key(make):
    moved = []
    lst = make(on_move=moved.append)
    lst.update(rows("a", "b", "c"))
    move_to(lst, 1)
    lst.update(rows("a", "b", "c", "d"))     # nothing moved
    lst.update(rows("a", "c", "d"))          # yours went
    assert moved == ["a", "b", "c"]


def test_enter_and_a_double_click_activate_by_key_but_not_an_inert_row(make):
    activated = []
    lst = make(on_activate=activated.append)
    lst.update([Row("a", "a"), Row("none", "Nothing here", inert=True)])
    move_to(lst, 0)
    key = wx.KeyEvent(wx.wxEVT_KEY_DOWN)
    key.SetKeyCode(wx.WXK_RETURN)
    lst._backing._key(key)
    move_to(lst, 1)
    lst._backing._key(key)
    dclick = wx.CommandEvent(wx.wxEVT_LISTBOX_DCLICK, lst.window.GetId())
    lst.window.GetEventHandler().ProcessEvent(dclick)   # on the inert row: nothing
    move_to(lst, 0)
    lst.window.GetEventHandler().ProcessEvent(dclick)
    assert activated == ["a", "a"]


@msaa
def test_real_enter_in_a_dialog_activates_the_row_not_the_default_button(app):
    """Enter pressed for real on a row of a list in a dialog with a default
    button: the list's on_activate runs, before the dialog's own handling
    of Enter (the review of #937)."""
    dialog = wx.Dialog(None, title="Enter")
    ran = []
    lst = AccessibleList(dialog, ListState("Chats"), on_activate=lambda key: ran.append(("list", key)))
    button = wx.Button(dialog, wx.ID_OK, "Go")
    button.SetDefault()
    button.Bind(wx.EVT_BUTTON, lambda e: ran.append(("button", None)))
    sizer = wx.BoxSizer(wx.VERTICAL)
    sizer.Add(lst.window, 1, wx.EXPAND)
    sizer.Add(button)
    dialog.SetSizer(sizer)
    lst.update(rows("a", "b", "c"))
    active = []

    def press():
        lst.focus()
        move_to(lst, 1)
        active.append(dialog.IsActive() and lst.has_focus())
        sim = wx.UIActionSimulator()
        sim.Char(wx.WXK_RETURN)
        wx.CallLater(400, dialog.EndModal, wx.ID_CANCEL)
    wx.CallLater(300, press)
    dialog.ShowModal()
    dialog.Destroy()
    pump(0.1)
    if active != [True]:
        pytest.skip("the dialog couldn't come to the front here")
    assert ran == [("list", "b")]


def test_update_is_for_the_windows_thread_and_post_is_for_any(make):
    import threading
    lst = make()
    failed = []

    def worker():
        try:
            lst.update(rows("a"))
        except RuntimeError:
            failed.append(True)
        lst.post(rows("a", "b"))
        lst.post(rows("a", "b", "c"), announce={"b"})
    thread = threading.Thread(target=worker)
    thread.start()
    thread.join()
    pump(0.2)
    assert failed == [True] and keys(lst) == ["a", "b", "c"]


def test_a_reload_is_busy_with_no_rows_and_any_update_ends_it(make):
    lst = make()
    lst.update(rows("a", "b"))
    lst.set_busy("Loading…")
    assert keys(lst) == [] and lst.state.busy_text == "Loading…"
    assert lst._backing.description() == "Loading…"
    lst.update([])
    assert not lst.state.busy_text and keys(lst) == []
    lst.set_busy("Loading…")
    lst.update(rows("x", "y"))
    assert keys(lst) == ["x", "y"] and lst.selected_key == "x"


def test_the_list_is_named_by_its_label_and_never_its_state(make):
    lst = make()
    lst.set_description("2 working")
    assert lst.window.GetName() == "Chats"
    assert lst.state.description == "2 working"


@pytest.mark.parametrize("n", [3000])
def test_a_long_list_with_large_rows_updates_in_reasonable_time(make, n):
    """R13: thousands of rows, a few kilobytes each. A routine refresh with
    one row changed must not cost a rewrite of the list."""
    lst = make()
    big = "x" * 4000
    first = [Row(i, f"{i} {big}") for i in range(n)]
    lst.update(first)
    move_to(lst, n // 2)
    changed = list(first)
    changed[10] = Row(10, f"10 changed {big}")
    start = time.monotonic()
    for _ in range(5):
        lst.update(changed)
        lst.update(first)
    lst.update(first[1:])            # a row above yours goes: the caret trick
    lst.update(first)
    took = time.monotonic() - start
    assert lst.focused_key == n // 2
    assert took < 10, took


# -- the chat a menu command acts on (Policy.menus) ----------------------------------


def test_without_menus_the_command_key_is_the_row_you_are_on(make):
    lst = make()
    lst.update(rows("a", "b"))
    move_to(lst, 1)
    # A menu opening on its window, as wx sends it: a list without menus
    # isn't watching.
    lst.window.GetTopLevelParent().GetEventHandler().ProcessEvent(
        wx.MenuEvent(wx.wxEVT_MENU_OPEN))
    assert not lst.target.active and lst.command_key() == "b"


def test_a_menu_bar_command_acts_on_the_chat_you_opened_the_menu_on(make, monkeypatch):
    """#826: Alt+V, your chat goes while the menu is open. The list waits for
    the menu to close; the command still acts on yours, though it's gone by
    then. The tick after the command ends it."""
    lst = make(Policy(menus=True))
    lst.update(rows("a", "b", "c", "d"))
    on_row(lst, 2)
    assert lst.command_key() == "c"
    monkeypatch.setattr(platform_paths, "in_menu_mode", lambda: True)
    if IS_WINDOWS:
        menu_mode(lst, True)          # Alt: the menu bar
    else:
        menu_opened(lst)              # no menu mode to read: the first drop-down
    lst.update(rows("a", "b", "d"))
    lst._tick(None)                   # the list's timer, with the menu open
    menu_opened(lst)                  # a drop-down
    assert keys(lst) == ["a", "b", "c", "d"] and [r.key for r in lst.rows] == ["a", "b", "d"]
    assert lst.command_key() == "c"
    menu_closed(lst)
    if not IS_WINDOWS:
        menu_closed(lst)
    monkeypatch.setattr(platform_paths, "in_menu_mode", lambda: False)
    menu_mode(lst, False)
    assert lst.command_key() == "c"   # the command runs now
    pump(0.2)                         # Windows: a moment after the menu
    lst._tick(None)
    assert keys(lst) == ["a", "b", "d"]
    assert lst.command_key() == lst.focused_key == "d" and not lst.target.active


def test_a_dialog_the_command_opens_keeps_the_chat_it_acts_on(make):
    """A command that asks first: the list loses the focus to the dialog,
    your chat goes under it, and after the dialog the command still acts on
    yours."""
    lst = make(Policy(menus=True))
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
    pump(0.4)
    if lst.window.GetTopLevelParent().IsActive():
        assert not lst.target.active


def test_a_mac_menu_opened_before_its_tracking_is_seen_keeps_its_chat(make, monkeypatch):
    """A Mac says a menu is opening before AppKit tracks it, and says so too
    when it only checks the menu's items for a key, with no close either way
    (#826): the capture outlasts the menu, and the next one along the bar, and
    a key's ends at the next tick."""
    from thechatplace.ui import list_control
    monkeypatch.setattr(list_control, "IS_MAC", True)
    lst = make(Policy(menus=True))
    lst.target.watch_wx = False       # as it's made on a Mac
    lst.update(rows("a", "b", "c", "d"))
    on_row(lst, 2)
    tracking = [False]
    monkeypatch.setattr(platform_paths, "in_menu_mode", lambda: tracking[0])
    monkeypatch.setattr(lst, "_ready", lambda: True)
    menu_opened(lst)
    tracking[0] = True
    lst._tick(None)
    lst.update(rows("a", "b", "d"))   # your chat goes while it's open
    menu_opened(lst)                  # Right, to the next menu
    lst._tick(None)
    assert keys(lst) == ["a", "b", "c", "d"] and lst.command_key() == "c"
    tracking[0] = False
    assert lst.command_key() == "c"   # its command runs now
    lst._tick(None)
    assert lst.command_key() == lst.focused_key
    menu_opened(lst)                  # a key checked: no close comes
    lst._tick(None)
    assert not lst.target.active


@pytest.mark.skipif(not IS_MAC, reason="AppKit's menu tracking")
def test_a_mac_menu_really_open_is_seen(make):
    """What the test above stands on: with a real menu open, a Mac's run loop
    says so (``platform_paths.in_menu_mode``), and not once it's closed."""
    import ctypes
    from thechatplace.ui import mac_a11y as mac
    make()
    objc = mac._runtime()
    voidp = ctypes.c_void_p

    def send(target, selector, *args, types=()):
        return voidp(mac._send(target, selector, *args, argtypes=types))
    menu = send(send(voidp(objc.objc_getClass(b"NSMenu")), "alloc"), "init")
    text, none = voidp(mac._nsstring("Item")), voidp(mac._nsstring(""))
    send(menu, "addItemWithTitle:action:keyEquivalent:", text, None, none,
         types=(voidp, voidp, voidp))
    modes = send(voidp(objc.objc_getClass(b"NSArray")), "arrayWithObject:",
                 voidp(mac._nsstring("kCFRunLoopCommonModes")), types=(voidp,))
    send(menu, "performSelector:withObject:afterDelay:inModes:",
         voidp(mac._selector("cancelTracking")), None, 1.0, modes,
         types=(voidp, voidp, ctypes.c_double, voidp))
    seen = []
    timer = wx.CallLater(400, lambda: seen.append(platform_paths.in_menu_mode()))

    class Point(ctypes.Structure):
        _fields_ = [("x", ctypes.c_double), ("y", ctypes.c_double)]
    assert not platform_paths.in_menu_mode()
    mac._send(menu, "popUpMenuPositioningItem:atLocation:inView:", None, Point(200, 200), None,
              restype=ctypes.c_bool, argtypes=(voidp, Point, voidp))
    timer.Stop()
    assert seen == [True] and not platform_paths.in_menu_mode()


def test_arrowing_ends_a_capture(make):
    lst = make(Policy(menus=True))
    lst.update(rows("a", "b", "c", "d"))
    move_to(lst, 1)
    menu_mode(lst, True)
    menu_mode(lst, False)
    if IS_WINDOWS:
        assert lst.target.active and lst.command_key() == "b"
    move_to(lst, 3)
    assert not lst.target.active and lst.command_key() == "d"


def test_a_context_menu_command_acts_on_the_chat_you_opened_it_on(make, monkeypatch):
    lst = make(Policy(menus=True))
    lst.update(rows("a", "b", "c", "d"))
    on_row(lst, 1)
    seen = []

    def popup(_menu, _position):
        lst.update(rows("a", "c", "d"))  # "b" goes while the menu is up
        seen.append((lst.focused_key, lst.command_key()))
        return True
    monkeypatch.setattr(lst.window, "PopupMenu", popup)
    lst.popup_menu(wx.Menu())
    assert seen == [("b", "b")]
    pump(0.2)                         # Windows: a moment after the menu
    lst._tick(None)                   # elsewhere: the next tick
    assert keys(lst) == ["a", "c", "d"] and lst.focused_key == "c"
    assert not lst.target.active


def test_a_reload_during_a_menu_keeps_the_chat_a_command_acts_on(make):
    """Emptying the list isn't arrowing."""
    lst = make(Policy(menus=True))
    lst.update(rows("a", "b", "c"))
    move_to(lst, 1)
    menu_mode(lst, True)
    lst.set_busy("Loading…")
    if IS_WINDOWS:
        assert lst.target.active and lst.command_key() == "b"


def test_a_list_in_a_modal_dialog_ends_its_capture(app):
    """The list's own modal window isn't a dialog of the command's."""
    dialog = wx.Dialog(None, title="Columns")
    lst = AccessibleList(dialog, ListState("Columns"), Policy(menus=True))
    lst.target.grace_s = 0.0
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
    dialog.Destroy()
    pump(0.1)
    assert ended == [True]


def test_the_menu_watch_ends_with_the_list(make):
    lst = make(Policy(menus=True))
    callback = lst._menu_mode
    if IS_WINDOWS:
        assert callback in platform_paths._menu_watchers
    lst.window.GetTopLevelParent().Destroy()
    pump(0.2)
    assert callback not in platform_paths._menu_watchers
    assert lst.update(rows("a")) is None and lst.focused_key is None


# -- re-sorts ----------------------------------------------------------------------


def test_a_re_sort_that_leaves_your_row_in_place_tells_nothing(make):
    lst = make()
    lst.update(rows("a", "b", "c", "d", "e"))
    on_row(lst, 2)
    if IS_WINDOWS:
        with recorder(lst) as rec:
            rec.take(None)
            lst.update(rows("b", "a", "c", "e", "d"))
            assert focus_reports(rec.take(None)) == []
    else:
        lst.update(rows("b", "a", "c", "e", "d"))
    lb = lst.window
    assert lst.focused_key == "c" and lb.GetSelection() == 2
    assert [lb.GetString(i) for i in range(5)] == ["b", "a", "c", "e", "d"]


@msaa
def test_a_re_sort_that_moves_your_row_tells_once(make):
    lst = make()
    lst.update(rows("a", "b", "c", "d", "e"))
    on_row(lst, 2)
    with recorder(lst) as rec:
        rec.take(None)
        lst.update(rows("c", "a", "b", "d", "e"))
        assert focus_reports(rec.take(None)) == [1]
    assert lst.focused_key == "c"


# -- held rows and announced changes (Windows' list box) ----------------------------


@msaa
def test_a_change_to_your_row_is_held_until_you_leave_it(make):
    """While held, the row's name is its text as given (say-line is right);
    once you leave it, the screen catches up."""
    lst = make()
    lst.update([Row("a", "a"), Row("c", "c, idle"), Row("d", "d")])
    on_row(lst, 1)
    acc = lst._backing.acc
    with recorder(lst) as rec:
        rec.take(None)
        lst.update([Row("a", "a"), Row("c", "c, working"), Row("d", "d")])
        assert rec.take(None) == []
    assert lst.held == "c" and lst.window.GetString(1) == "c, idle"
    assert acc.GetName(2)[1] == "c, working"
    move_to(lst, 0)
    pump(0.3)
    assert lst.held is None and lst.window.GetString(1) == "c, working"


@msaa
def test_a_held_row_is_written_as_its_window_comes_back(make):
    """A dialog over the list closed: the held row written before focus is back."""
    lst = make()
    lst.update(rows("a", "b"))
    on_row(lst, 1)
    lst.update([Row("a", "a"), Row("b", "b, new")])
    assert lst.held == "b"
    import win_events
    frame = lst.window.GetTopLevelParent()
    dialog = wx.Dialog(frame, title="Over the list")
    wx.Button(dialog, wx.ID_OK, "OK")
    wx.CallLater(300, dialog.EndModal, wx.ID_OK)
    with recorder(lst) as rec:
        rec.take(None)
        dialog.ShowModal()
        dialog.Destroy()
        pump(0.5)
        heard = rec.take()
    if not (lst.has_focus() and frame.IsActive()):
        pytest.skip("the window didn't get the focus back here")
    assert lst.held is None and lst.window.GetString(1) == "b, new"
    # Only its own arrival: the list, then your row, once.
    assert heard == [("focus", 0), ("focus", 2)], heard
    # What a screen reader asking about the row reported gets: the new text.
    assert win_events.name_from_event(lst.window.GetHandle(), 2) == "b, new"


@msaa
def test_a_menu_command_that_moves_a_held_row_writes_it_once(make):
    """Your row's change is held, then a menu command moves the rows. Both
    wait for a moment after the menu, so the row a screen reader reads as it
    ends is yours as it was; then your row is reported once at its new place."""
    lst = make(Policy(menus=True))
    lst.update(rows("a", "b", "c", "d", "e"))
    on_row(lst, 2)
    lst.update([Row(k, f"{k}, new" if k == "c" else k) for k in "abcde"])
    assert lst.held == "c"
    with recorder(lst) as rec:
        rec.take(None)
        menu_mode(lst, True)          # Alt+V
        menu_mode(lst, False)         # a command chosen: the menu is over
        assert lst.held == "c"
        lst.update([Row(k, f"{k}, new" if k == "c" else k) for k in "ace"])
        assert keys(lst) == list("abcde") and lst.window.GetString(2) == "c"
        assert focus_reports(rec.take(None)) == [2]   # take runs messages: a moment after
        assert lst.held is None and lst.window.GetString(1) == "c, new"
        lst._tick(None)
        assert rec.take(None) == []
    assert lst.focused_key == "c" and not lst.target.active


@msaa
def test_a_held_row_stays_held_when_a_menu_ends(make):
    """A screen reader reads your row as the menu ends, and Windows can't write
    it without reporting it, so written then it was read twice."""
    lst = make(Policy(menus=True))
    lst.update(rows("a", "b", "c"))
    on_row(lst, 1)
    lst.update([Row("a", "a"), Row("b", "b, new"), Row("c", "c")])
    menu_mode(lst, True)
    menu_mode(lst, False)
    assert lst.command_key() == "b" and lst.target.active  # its command is to come
    with recorder(lst) as rec:
        rec.take(None)
        pump(0.2)
        lst._tick(None)
        assert rec.take(None) == []
    assert lst.held == "b" and lst.window.GetString(1) == "b"
    assert not lst.target.active
    on_row(lst, 2)
    pump(0.1)
    assert lst.held is None and lst.window.GetString(1) == "b, new"


@msaa
def test_a_shortcut_key_alone_doesnt_write_a_held_row(make):
    lst = make(Policy(menus=True))
    lst.update(rows("a", "b", "c"))
    on_row(lst, 1)
    lst.update([Row("a", "a"), Row("b", "b, new"), Row("c", "c")])
    menu_opened(lst)
    lst._tick(None)
    assert lst.held == "b" and not lst.target.active


@msaa
def test_a_change_under_a_menu_and_after_it_holds_as_usual(make, monkeypatch):
    lst = make(Policy(menus=True))
    lst.update(rows("a", "b", "c"))
    on_row(lst, 1)
    menus = [True]
    monkeypatch.setattr(platform_paths, "in_menu_mode", lambda: menus[0])
    menu_mode(lst, True)
    assert lst.update([Row("a", "a, 1"), Row("b", "b, 1"), Row("c", "c")]) is None  # it waits
    menus[0] = False
    menu_mode(lst, False)
    pump(0.2)
    lst._tick(None)
    assert lst.held == "b" and lst.window.GetStrings() == ["a, 1", "b", "c"]
    lst.update([Row("a", "a, 1"), Row("b", "b, 2"), Row("c", "c")])
    lst._tick(None)
    assert lst.held == "b" and lst.window.GetString(1) == "b"


@msaa
def test_a_context_menu_command_that_moves_a_held_row_writes_it_once(make, monkeypatch):
    lst = make(Policy(menus=True))
    lst.update(rows("a", "b", "c", "d", "e"))
    on_row(lst, 2)
    lst.update([Row(k, f"{k}, new" if k == "c" else k) for k in "abcde"])

    def popup(_menu, _position):
        lst.update([Row(k, f"{k}, new" if k == "c" else k) for k in "acde"])
        return True
    monkeypatch.setattr(lst.window, "PopupMenu", popup)
    with recorder(lst) as rec:
        rec.take(None)
        lst.popup_menu(wx.Menu())
        assert lst.held == "c" and keys(lst) == list("abcde")
        assert focus_reports(rec.take(None)) == [2]   # take runs messages: a moment after
    assert lst.held is None and lst.window.GetString(1) == "c, new"


@msaa
def test_an_announced_change_ends_a_hold_and_is_told_as_a_name_change(make):
    lst = make()
    lst.update([Row("a", "a"), Row("c", "c, needs you"), Row("d", "d")])
    on_row(lst, 1)
    lst.update([Row("a", "a"), Row("c", "c, idle"), Row("d", "d")])
    assert lst.held == "c"
    with recorder(lst) as rec:
        rec.take(None)
        lst.update([Row("a", "a"), Row("c", "c, needs you"), Row("d", "d")], announce={"c"})
        heard = rec.take(None)
    assert lst.held is None
    # Nothing else is sent here, so this is the one test that fails if the
    # name change doesn't reach a hook: sent through wx.Accessible.NotifyEvent
    # it never did on CI (#876).
    assert names(heard) == [2], heard
    assert focus_reports(heard) == [], heard


@msaa
def test_an_announced_rewrite_tells_its_name_once(make):
    lst = make()
    lst.update([Row("a", "a"), Row("c", "c, idle"), Row("d", "d")])
    on_row(lst, 1)
    acc = lst._backing.acc
    with recorder(lst) as rec:
        rec.take(None)
        lst.update([Row("a", "a"), Row("c", "c, working"), Row("d", "d")], announce={"c"})
        heard = rec.take(None)
    assert lst.window.GetString(1) == "c, working"
    assert acc.GetName(2)[1] == "c, working"
    assert names(heard).count(2) == 1, heard
    assert len(focus_reports(heard)) <= 1, heard


# -- what a screen reader is told (Windows) -------------------------------------------


@msaa
def test_rows_are_child_ids_and_accfocus_answers_the_focused_row(make):
    """bld05: accChild leaves rows as Windows' simple child ids; accFocus
    answers the focused row as an object (#800)."""
    import win_events
    lst = make()
    lst.update(rows("a", "b", "c"))
    on_row(lst, 2)
    acc = lst._backing.acc
    assert acc.GetChild(3)[0] == wx.ACC_NOT_IMPLEMENTED
    status, child, obj = acc.GetFocus()
    assert status == wx.ACC_OK and child == 0 and obj is not None
    assert win_events.acc_focus(lst.window.GetHandle()) == "object: c"
    assert acc.GetName(0) == (wx.ACC_OK, "Chats")
    assert acc.GetName(2) == (wx.ACC_OK, "b")
    assert acc.GetName(4)[0] == wx.ACC_NOT_IMPLEMENTED  # past the end


@msaa
def test_your_row_going_reports_the_row_in_its_place_once(make):
    """Your row went and the next took its place (the same child id): one
    focus report, the list box's own, and what a screen reader asking about
    it gets is the new row."""
    import win_events
    lst = make()
    lst.update(rows("a", "b", "c", "d"))
    on_row(lst, 2)
    with recorder(lst) as rec:
        rec.take(None)
        lst.update(rows("a", "b", "d"))
        heard = rec.take(None)
    assert lst.focused_key == "d"
    assert [c for e, c in heard if e == "focus"] == [3], heard
    assert win_events.name_from_event(lst.window.GetHandle(), 3) == "d"


@msaa
def test_a_row_gone_above_yours_reports_your_new_place_once(make):
    """P5: the caret stays on your row, and focus is reported once at its new
    child id, so the next report isn't taken for a repeat."""
    lst = make()
    lst.update(rows("a", "b", "c", "d"))
    on_row(lst, 2)
    with recorder(lst) as rec:
        rec.take(None)
        lst.update(rows("b", "c", "d"))
        heard = rec.take(None)
    assert lst.focused_key == "c"
    assert focus_reports(heard) == [2], heard
    assert platform_paths.list_box_caret(lst.window.GetHandle()) == 1


@msaa
def test_busy_is_the_lists_state_and_no_row(make):
    lst = make()
    lst.update(rows("a"))
    on_row(lst, 0)
    acc = lst._backing.acc
    with recorder(lst) as rec:
        rec.take(None)
        lst.set_busy("Reading…")
        heard = rec.take(None)
    assert focus_reports(heard) == [], heard
    assert heard == [] or all(e != "state" for e, _child in heard)  # JAWS reads it all again
    status, state = acc.GetState(0)
    assert status == wx.ACC_OK and state & 0x800  # busy
    assert acc.GetName(1) == (wx.ACC_OK, "Reading…")  # the row Windows says is there
    # Said there and nowhere else, or NVDA reads it again as you come in.
    assert "Reading…" not in acc.GetDescription(0)[1]
    status, child, obj = acc.GetFocus()
    assert (status, child) == (wx.ACC_OK, 0) and obj is acc


@msaa
@pytest.mark.parametrize("filled", [("a", "b", "c"), ()])
def test_a_busy_list_is_loading_until_its_rows_are_in(make, monkeypatch, filled):
    """JAWS asks from inside this process, as each row goes in: it was told a
    long chat had no messages, and the list's own state change had it read
    the list and the row again (0.6.9 bld03)."""
    lst = make()
    lst.set_busy("Reading…")
    lst.window.SetFocus()
    pump(0.4)
    acc, asked = lst._backing.acc, []

    def asking(name):
        real = getattr(lst.window, name)

        def call(*args):
            asked.append((acc.GetName(1)[1], bool(acc.GetState(0)[1] & 0x800)))
            real(*args)
            asked.append((acc.GetName(1)[1], bool(acc.GetState(0)[1] & 0x800)))
        monkeypatch.setattr(lst.window, name, call)
    asking("Set")
    asking("Clear")
    with recorder(lst) as rec:
        rec.take(None)
        lst.update(rows(*filled), Landing.on("c") if filled else Landing())
        heard = rec.take(None)
    assert set(asked) == ({("Reading…", True)} if filled else set())
    assert all(e != "state" for e, _child in heard), heard
    assert not acc.GetState(0)[1] & 0x800
    if filled:
        assert focus_reports(heard) == [3] and acc.GetName(3) == (wx.ACC_OK, "c")
    else:
        assert acc.GetName(1)[1] != "Reading…"


@msaa
def test_a_late_reader_finds_the_loading_row_not_the_first_one(make_with_button):
    """NVDA, held up for seconds after being told of the empty row, read a long
    chat's first message before the one you're on (0.6.9 bld04)."""
    lst, button = make_with_button()
    button.SetFocus()
    pump(0.1)
    if not (button.HasFocus() and button.GetTopLevelParent().IsActive()):
        pytest.skip("the window couldn't take the focus here")
    acc = lst._backing.acc

    def load(landing):
        button.SetFocus()
        lst.set_busy("Reading…")
        lst.window.SetFocus()
        pump(0.3)
        lst.update(rows("a", "b", "c"), Landing.on(landing))
        assert lst.focused_key == landing

    load("c")
    assert acc.GetName(3) == (wx.ACC_OK, "c")
    assert acc.GetName(1) == (wx.ACC_OK, "Reading…")
    assert acc.GetState(1) == (wx.ACC_OK, wx.ACC_STATE_SYSTEM_FOCUSED)
    acc.GetDescription(1)  # it's been read: the first row from now on
    assert acc.GetName(1) == (wx.ACC_OK, "a")
    load("c")
    on_row(lst, 0)  # you went there
    assert acc.GetName(1) == (wx.ACC_OK, "a")
    load("a")  # the first row is yours
    assert acc.GetName(1) == (wx.ACC_OK, "a")
    lst.set_busy("Reading…")  # in it all along: nothing was told of an empty row
    lst.update(rows("a", "b"), Landing.on("b"))
    assert acc.GetName(1) == (wx.ACC_OK, "a")


@msaa
def test_a_gone_list_answers_without_asking_its_window(make):
    """A screen reader can hold a row after the dialog closed: it answers as
    gone, and nothing raises."""
    lst = make()
    lst.update(rows("a", "b"))
    on_row(lst, 1)
    acc = lst._backing.acc
    row = acc.GetFocus()[2]
    lst.window.GetTopLevelParent().Destroy()
    pump(0.2)
    assert acc.dead
    assert row.GetState(0) == (wx.ACC_OK, wx.ACC_STATE_SYSTEM_UNAVAILABLE)
    assert row.GetName(0) == (wx.ACC_OK, "")
    assert acc.GetFocus()[0] == wx.ACC_NOT_IMPLEMENTED
    assert acc.GetName(1) == (wx.ACC_OK, "")


# -- names on a Mac and Linux -----------------------------------------------------------


@voiceover
def test_voiceover_gets_the_label_and_the_description(make):
    from thechatplace.ui import mac_a11y
    lst = make()
    lst.set_description("3 of 9")
    assert mac_a11y.get_label(lst.window) == "Chats"
    assert mac_a11y.get_help(lst.window) == "3 of 9"


@atk
def test_orca_gets_the_label_and_the_description(make):
    from thechatplace.ui import gtk_a11y
    lst = make()
    lst.set_description("3 of 9")
    assert gtk_a11y.get_label(lst.window) == "Chats"
    assert gtk_a11y.get_description(lst.window) == "3 of 9"


# -- the first list on it: Find in All Sessions' results -------------------------------


def _results(n=3):
    from thechatplace.search import Match, Results
    matches = [Match(f"s{i}", f"Chat {i}", f"m{i}", "You", "", f"needle {i}", i)
               for i in range(n)]
    return Results("needle", matches, searched=4, total=4, sessions=n)


def test_find_results_is_on_the_list_control(app):
    from thechatplace.ui.dialogs import FindResultsDialog
    frame = wx.Frame(None)
    dialog = FindResultsDialog(frame, _results())
    try:
        assert dialog.list is dialog.results.window
        assert dialog.list.GetName() == "Results"   # the label, never the summary (#797)
        assert dialog.results.state.description == dialog.summary.GetValue()
        assert list(dialog.list.GetStrings()) == ["Chat 0, You: needle 0",
                                                  "Chat 1, You: needle 1",
                                                  "Chat 2, You: needle 2"]
        assert dialog.list.GetSelection() == 0
        move_to(dialog.results, 2)
        key = wx.KeyEvent(wx.wxEVT_KEY_DOWN)
        key.SetKeyCode(wx.WXK_RETURN)
        dialog.results._backing._key(key)
        assert dialog.chosen.message_key == "m2" and dialog.GetReturnCode() == wx.ID_OK
    finally:
        dialog.Destroy()
        frame.Destroy()
        pump(0.1)


@msaa
def test_find_results_tells_a_screen_reader_its_label_and_summary(app):
    from thechatplace.ui.dialogs import FindResultsDialog
    frame = wx.Frame(None)
    dialog = FindResultsDialog(frame, _results(1))
    try:
        acc = dialog.list.GetAccessible()
        assert acc.GetName(0) == (wx.ACC_OK, "Results")
        assert acc.GetDescription(0) == (wx.ACC_OK, dialog.summary.GetValue())
        assert acc.GetName(1) == (wx.ACC_OK, "Chat 0, You: needle 0")
    finally:
        dialog.Destroy()
        frame.Destroy()
        pump(0.1)


@atk
def test_orca_gets_a_rows_description_after_its_text(make):
    from thechatplace.ui import gtk_a11y
    lst = make()
    lst.update([Row("a", "You: hi", description="sent, not in the chat yet"), Row("b", "b")])
    move_to(lst, 0)
    assert gtk_a11y.get_row_description(lst.window, 0) == "sent, not in the chat yet"
    lst.update([Row("a", "You: hi"), Row("b", "b")])
    assert gtk_a11y.get_row_description(lst.window, 0) == ""


@msaa
def test_the_old_list_helpers_leave_the_controls_accessible_alone(make):
    """a11y's list helpers, called on a list control's list box by mistake,
    must not put their own accessible over the control's (the review of #937)."""
    from thechatplace.ui import a11y
    lst = make()
    acc = lst._backing.acc
    a11y.set_list_description(lst.window, "something")
    a11y.set_empty_list_text(lst.window, "nothing")
    a11y.set_accessible_name(lst.window, "Chats")
    assert lst.window._hub_accessible is acc
    from thechatplace.ui.list_accessible import ListAccessible
    assert isinstance(lst.window.GetAccessible(), ListAccessible)


@pytest.fixture
def make_with_button(app):
    """A list with a button before it, to arrive from (``focus_on``)."""
    made = []

    def build(policy=None, **kwargs):
        frame = wx.Frame(None, size=(400, 300))
        panel = wx.Panel(frame)
        button = wx.Button(panel, label="Elsewhere")
        lst = AccessibleList(panel, ListState("Chats"), policy or Policy(), **kwargs)
        sizer = wx.BoxSizer(wx.VERTICAL)
        sizer.Add(button, 0)
        sizer.Add(lst.window, 1, wx.EXPAND)
        panel.SetSizer(sizer)
        frame.Show()
        frame.Raise()
        pump(0.3)
        made.append(frame)
        return lst, button
    yield build
    for frame in made:
        if frame:
            frame.Destroy()
    pump(0.2)


def from_button(lst, button, row):
    """On ``row``, with the focus on the button; skips where the window can't
    take the focus."""
    if row is not None:
        lst.focus()
        move_to(lst, row)
    button.SetFocus()
    pump(0.3)
    if wx.Window.FindFocus() is not button or not button.GetTopLevelParent().IsActive():
        pytest.skip("the window couldn't take the focus here")


def test_focus_on_brings_the_focus_to_the_row_asked_for(make_with_button):
    """The session list's Alt+L (#830, #876): into the list, on the open
    chat's row, wherever you were; on the row you're on for a key it hasn't;
    and in the list already, the row moves and nothing else."""
    lst, button = make_with_button()
    lst.update(rows("a", "b", "c", "d"))
    from_button(lst, button, 0)
    lst.focus_on("c")
    pump(0.2)
    assert lst.has_focus() and lst.focused_key == "c" and lst.selected_key == "c"
    lst.focus_on("b")  # in the list already
    pump(0.2)
    assert lst.has_focus() and lst.focused_key == "b"
    button.SetFocus()
    pump(0.2)
    lst.focus_on("gone")  # not listed: the row you're on
    pump(0.2)
    assert lst.has_focus() and lst.focused_key == "b"
    button.SetFocus()
    pump(0.2)
    lst.focus_on(None)
    pump(0.2)
    assert lst.has_focus() and lst.focused_key == "b"


#: What Windows' list box tells as the focus arrives by Tab: the list, then
#: the row it's on. Nothing may add to it.
def arrival(row):
    return [("focus", 0), ("focus", row)]


@msaa
def test_focus_on_from_outside_tells_what_tab_does_on_the_row_asked_for(make_with_button):
    """#933: the row was reported twice, or the old one first. Now exactly
    what a Windows list box reports as you Tab to it, on the row asked for."""
    lst, button = make_with_button()
    lst.update(rows("a", "b", "c", "d"))
    from_button(lst, button, 0)
    with recorder(lst) as rec:
        rec.take(None)
        lst.focus_on("c")
        assert rec.take() == [("selection", 3)] + arrival(3)
        button.SetFocus()
        rec.take(None)
        lst.focus_on("c")            # there already
        assert rec.take() == arrival(3)
        lst.focus_on("a")            # from within the list: the row only
        assert rec.take() == [("focus", 1), ("selection", 1)]
        lst.focus_on("a")
        assert rec.take() == []
    assert lst.focused_key == lst.selected_key == "a"


def new_text(key, *keys):
    return [Row(k, f"{k}, new" if k == key else k) for k in keys]


#: Each way of changing the row you're on, or which it is: the rows, the
#: landing, and the row (from 1) and its text after.
CHANGES = {
    "your row's text": (new_text("c", "a", "b", "c", "d"), Landing(), 3, "c, new"),
    "every text": ([Row(k, f"{k}, new") for k in "abcd"], Landing(), 3, "c, new"),
    "another row": (rows("a", "b", "c", "d"), Landing.on("a"), 1, "a"),
    "a sort": (new_text("c", "c", "b", "a", "d"), Landing(), 1, "c, new"),
    "a sort leaving yours in place": (new_text("c", "b", "a", "c", "d"), Landing(), 3, "c, new"),
    "yours goes": (rows("a", "b", "d"), Landing(), 3, "d"),
    "one above goes": (new_text("c", "b", "c", "d"), Landing(), 2, "c, new"),
    "one comes above": (new_text("c", "x", "a", "b", "c", "d"), Landing(), 4, "c, new"),
}


@msaa
@pytest.mark.parametrize("announce", [False, True], ids=["quiet", "announced"])
@pytest.mark.parametrize("change", list(CHANGES))
def test_without_the_focus_nothing_is_told_until_it_arrives(make_with_button, change, announce):
    """A list you aren't in: whatever changes is written at once, and no focus
    is reported, though Windows' own list box does. Another row selected is
    told as that alone. Arriving then tells the row as it is now, once."""
    import win_events
    lst, button = make_with_button()
    lst.update(rows("a", "b", "c", "d"))
    from_button(lst, button, 2)
    given, landing, row, text = CHANGES[change]
    with recorder(lst) as rec:
        rec.take(None)
        lst.update(given, landing, announce={"c"} if announce else ())
        heard = rec.take(None)
        moved = change in ("another row", "yours goes")
        assert [e for e in heard if e[0] in ("focus", "selection", "name")] == (
            [("selection", row)] if moved else []), heard
        assert lst.held is None
        assert [lst.window.GetString(i) for i in range(len(given))] == [r.text for r in given]
        lst.focus()
        assert rec.take() == arrival(row)
    assert lst.window.GetStringSelection() == text
    assert win_events.name_from_event(lst.window.GetHandle(), row) == text


@msaa
def test_the_last_rows_neighbour_rewritten_without_the_focus_tells_nothing(make_with_button):
    lst, button = make_with_button()
    lst.update(rows("a", "b", "c"))
    from_button(lst, button, 2)
    with recorder(lst) as rec:
        rec.take(None)
        lst.update([Row("a", "a, new"), Row("b", "b, new"), Row("c", "c, new")])
        assert rec.take() == []
        lst.focus()
        assert rec.take() == arrival(3)


@msaa
def test_a_held_row_is_written_as_you_leave_the_list_and_tells_nothing(make_with_button):
    """The other half of a hold: Tab out, and the row catches up in silence."""
    lst, button = make_with_button()
    lst.update(rows("a", "b", "c"))
    from_button(lst, button, 1)
    lst.focus()
    pump(0.2)
    lst.update(new_text("b", "a", "b", "c"))
    assert lst.held == "b" and lst.window.GetString(1) == "b"
    with recorder(lst) as rec:
        rec.take(None)
        button.SetFocus()
        pump(0.2)
        assert rec.take() == []
        assert lst.held is None and lst.window.GetString(1) == "b, new"
        lst.focus()
        assert rec.take() == arrival(2)


@msaa
def test_a_sort_that_moves_your_row_brings_its_new_text(make):
    """Every row is written and yours reported once anyway, so there's
    nothing to hold: held, the sort read the old text."""
    lst = make()
    lst.update(rows("a", "b", "c"))
    on_row(lst, 1)
    with recorder(lst) as rec:
        rec.take(None)
        lst.update(new_text("b", "b", "a", "c"))
        assert focus_reports(rec.take(None)) == [1]
    assert lst.held is None and lst.window.GetString(0) == "b, new"


@msaa
def test_writing_without_the_focus_hides_nothing(make_with_button):
    """How it's kept quiet (``list_box_unheard``) isn't itself reported, and
    leaves the list on screen; one that's hidden stays hidden."""
    import win_events
    lst, button = make_with_button()
    lst.update(rows("a", "b", "c"))
    from_button(lst, button, 1)
    handle = lst.window.GetHandle()
    with win_events.Watcher() as watcher, recorder(lst) as rec:
        rec.take(None)
        watcher.take()
        lst.update(new_text("b", "a", "b", "c"), Landing.on("c"))
        rec.deliver()
        heard = [e for e in watcher.take() if e[0] == handle]
    assert heard and not {"show", "hide", "focus"} & {e[3] for e in heard}, heard
    import ctypes
    visible = ctypes.WinDLL("user32").IsWindowVisible
    assert visible(ctypes.c_void_p(handle))
    lst.window.Hide()
    lst.update(rows("a", "b", "c"), Landing.on("a"))
    assert not visible(ctypes.c_void_p(handle))


@msaa
def test_the_list_is_back_on_screen_and_reporting_after_a_failure(make_with_button):
    """Whatever goes wrong while it's kept quiet: shown, repainted, and the
    next focus reported."""
    import ctypes
    lst, button = make_with_button()
    lst.update(rows("a", "b", "c"))
    from_button(lst, button, 1)
    handle = lst.window.GetHandle()
    user32 = ctypes.WinDLL("user32")
    user32.ValidateRect(ctypes.c_void_p(handle), None)
    with pytest.raises(RuntimeError, match="gone wrong"):
        with platform_paths.list_box_unheard(handle):
            assert not user32.IsWindowVisible(ctypes.c_void_p(handle))
            raise RuntimeError("gone wrong")
    assert user32.IsWindowVisible(ctypes.c_void_p(handle))
    assert user32.GetUpdateRect(ctypes.c_void_p(handle), None, False)  # to be painted
    with recorder(lst) as rec:
        rec.take(None)
        lst.focus()
        assert rec.take() == arrival(2)
        lst.focus_on("c")
        assert rec.take() == [("focus", 3), ("selection", 3)]


@msaa
def test_a_row_above_your_last_row_goes_without_the_focus(make_with_button):
    """Windows keeps its caret on the last row there, so that way has a path
    of its own (``_delete``)."""
    lst, button = make_with_button()
    lst.update(rows("a", "b", "c", "d"))
    from_button(lst, button, 3)
    with recorder(lst) as rec:
        rec.take(None)
        lst.update(rows("a", "c", "d"))
        assert rec.take() == []
        assert lst.selected_key == lst.focused_key == "d"
        lst.remove("a")
        assert rec.take() == []
        assert lst.selected_key == lst.focused_key == "d"
        lst.focus()
        assert rec.take() == arrival(2)
    assert keys(lst) == ["c", "d"]


def test_remove_and_focus_lands_on_the_row_that_took_its_place(make_with_button):
    lst, button = make_with_button()
    lst.update(rows("a", "b", "c", "d"))
    from_button(lst, button, 1)
    if IS_WINDOWS:
        with recorder(lst) as rec:
            rec.take(None)
            lst.remove("b", focus=True)
            assert rec.take() == [("selection", 2)] + arrival(2)
            lst.remove("c", focus=True)   # in the list: the row that took its place
            assert rec.take() == [("focus", 2), ("selection", 2)]
    else:
        lst.remove("b", focus=True)
        lst.remove("c", focus=True)
    pump(0.2)
    assert keys(lst) == ["a", "d"] and lst.has_focus() and lst.focused_key == "d"
    lst.remove("gone")
    assert keys(lst) == ["a", "d"]


@atk
def test_gtks_cursor_goes_with_the_selection(make_with_button):
    """#830: wx selects a row and leaves GTK's cursor, which Orca reads as
    the focus arrives and the arrow keys go on from."""
    from thechatplace.ui import gtk_a11y
    lst, button = make_with_button()
    lst.update(rows("a", "b", "c", "d"))
    from_button(lst, button, 0)
    lst.update(rows("a", "b", "c", "d"), Landing.on("c"))
    assert gtk_a11y.list_cursor(lst.window) == 2
    lst.update(rows("d", "c", "b", "a"))          # a sort
    assert gtk_a11y.list_cursor(lst.window) == lst.window.GetSelection() == 1
    lst.window.SetSelection(3)                    # selected by other code
    button.SetFocus()
    pump(0.2)
    lst.focus_on("a")                             # the row that's selected already
    pump(0.2)
    assert lst.has_focus() and lst.focused_key == "a"
    assert gtk_a11y.list_cursor(lst.window) == 3


@msaa
def test_a_screen_readers_default_action_opens_the_row_it_was_asked_of(make):
    """Not the row with the focus; and where the list opens nothing, or the
    row has gone, it says it failed."""
    opened = []
    lst = make(on_activate=opened.append, takes_enter=False)
    lst.update(rows("a", "b"))
    on_row(lst, 0)
    row = lst._backing.acc.row_object("b")
    assert row.DoDefaultAction(0) == wx.ACC_OK
    pump(0.1)
    assert opened == ["b"]
    lst.update(rows("a"))
    assert row.DoDefaultAction(0) == wx.ACC_FAIL
    plain = make()
    plain.update(rows("a"))
    assert plain._backing.acc.row_object("a").DoDefaultAction(0) == wx.ACC_FAIL


def test_a_menu_choice_run_after_its_menu_acts_on_the_chat_it_opened_on(make, monkeypatch):
    """The session list's context menu runs its choice once the menu has
    closed (``menu_choice``): the command still acts on the chat you were on
    as it opened, though a refresh took it away meanwhile (#826), and the
    capture ends at the list's next tick."""
    lst = make(Policy(menus=True))
    lst.update(rows("a", "b", "c", "d"))
    on_row(lst, 1)

    def choose(_menu, _position):
        lst.update(rows("a", "c", "d"))  # "b" goes while the menu is up
        return 7
    monkeypatch.setattr(lst.window, "GetPopupMenuSelectionFromUser", choose)
    assert lst.menu_choice(wx.Menu()) == 7
    assert lst.command_key() == "b"
    pump(0.2)                         # Windows: a moment after the menu
    lst._tick(None)
    assert lst.focused_key != "b"
    assert not lst.target.active and lst.command_key() == lst.focused_key


MENU_MARKS = {"0x4": "menu start", "0x5": "menu end"}

#: What changes while a menu is open over your row, "c" of a to d: the rows,
#: what's announced, and what's told a moment after it ends.
UNDER_A_MENU = {
    "your row's text": (new_text("c", "a", "b", "c", "d"), (), []),
    "your row's text, announced": (new_text("c", "a", "b", "c", "d"), ("c",), None),
    "another's text": (new_text("a", "a", "b", "c", "d"), (), []),
    "a move": (rows("c", "a", "b", "d"), (), [("focus", 1)]),
    "one above comes": (rows("a", "x", "b", "c", "d"), (), [("focus", 4)]),
    "one above goes": (rows("a", "c", "d"), (), [("focus", 2)]),
    # JAWS's first finding on 2e8faacf: rewritten at its new place as the
    # menu ended, so JAWS read the row now at yours, the neighbour.
    "one above goes, yours rewritten": (new_text("c", "a", "c", "d"), (), [("focus", 2)]),
    # Its old number past the end: "No selected item".
    "one above goes, yours last": (rows("a", "c"), (), [("focus", 2)]),
    "yours goes": (rows("a", "b", "d"), (), [("focus", 3)]),
}


def _real_menu(lst, keys_pressed, during=None, chosen=None):
    """A real context menu over the list, closed by ``keys_pressed`` (posted
    from outside: the menu's own loop runs in this thread). ``during`` runs
    while it's open; ``chosen``, given what was chosen, as the command does,
    once ``menu_choice`` returns. What the list's client and the menu sent,
    with the name a screen reader gets for the row it last heard of as the
    menu returns."""
    import ctypes
    import threading
    import win_events
    handle = lst.window.GetHandle()
    post = ctypes.WinDLL("user32").PostMessageW
    menu = wx.Menu()
    menu.Append(wx.ID_ANY, "One")
    timer = wx.CallLater(400, during) if during else None

    def press():
        for key in keys_pressed:
            post(ctypes.c_void_p(handle), 0x100, key, 0)
    keys_timer = threading.Timer(1.2, press)
    with win_events.Watcher() as watcher:
        watcher.settle(handle)
        watcher.take()
        keys_timer.start()
        choice = lst.menu_choice(menu)
        told = lst._backing.told_index
        at_return = (keys(lst), lst._backing.acc.GetName(told + 1)[1], lst.command_key())
        if chosen is not None:
            chosen(choice)
        pump(0.3)  # a moment after the end, what waited
        watcher.settle(handle)
        heard = [MENU_MARKS.get(event) or TEST_MARKS.get(child) or (event, child)
                 for hwnd, part, child, event in watcher.take()
                 if event in MENU_MARKS or (hwnd == handle and part == "client")
                 or (hwnd == handle and event == "help" and child in TEST_MARKS)]
    del timer
    return choice, at_return, heard


#: Marks a test sends among the list's events (``mark``).
TEST_MARKS = {961: "dialog focused", 962: "dialog closing"}


def mark(lst, name):
    import ctypes
    from ctypes import wintypes
    child = next(c for c, n in TEST_MARKS.items() if n == name)
    ctypes.WinDLL("user32").NotifyWinEvent(0x8010, wintypes.HWND(lst.window.GetHandle()),
                                           0, child)


def _menu_and_after(heard):
    """What came between the menu's start and end, and its focus, selection
    and name events after."""
    assert heard[0] == "menu start", heard
    ended = heard.index("menu end")
    return heard[1:ended], [e for e in heard[ended + 1:]
                            if e[0] in ("focus", "name")]


@msaa
@pytest.mark.parametrize("change", list(UNDER_A_MENU))
def test_nothing_is_told_over_an_open_context_menu(make, change):
    """A real context menu over your row (#954's walk: JAWS and NVDA read rows
    over it). Nothing at all changes in the list box from the menu's start
    until a moment after it ends: as it ends, JAWS reads the row it had
    before the menu by its number, which must still be yours. Then what
    waited is written, and your row is reported once where it is, or not at
    all if it hasn't moved and its change isn't one to be heard."""
    lst = make(Policy(menus=True, renumber="silent"))
    lst.update(rows("a", "b", "c", "d"))
    on_row(lst, 2)
    given, announce, told = UNDER_A_MENU[change]
    seen = []

    def refresh():
        lst.update(given, announce=announce)
        seen.append((platform_paths.in_menu_mode(), keys(lst), lst.command_key()))
    choice, at_return, heard = _real_menu(lst, (0x1B,), during=refresh)   # Escape
    assert choice == wx.ID_NONE
    assert seen == [(True, ["a", "b", "c", "d"], "c")]
    # As its command would run: the list as it was, and the row a screen
    # reader last heard of is yours, by the text it was last given.
    yours = next((r.text for r in given if r.key == "c"), "c")
    assert at_return == (["a", "b", "c", "d"], yours, "c")
    under, after = _menu_and_after(heard)
    assert under == [], heard
    if told is None:  # wx selects the rewritten row, and it's named once
        assert after.count(("name", 3)) == 1 and after.count(("focus", 3)) <= 1, heard
    else:
        assert after == told, heard
    assert keys(lst) == [r.key for r in given]
    assert lst.focused_key == ("d" if change == "yours goes" else "c")
    assert lst.held == ("c" if change == "your row's text" else None)
    lst._tick(None)
    assert not lst.target.active


@msaa
def test_a_command_that_only_speaks_changes_the_list_a_moment_after_its_menu(make):
    """Open in Claude, say: the command runs as the menu returns, and its
    update (a chat above yours gone) waits with the rest."""
    lst = make(Policy(menus=True, renumber="silent"))
    lst.update(rows("a", "b", "c", "d"))
    on_row(lst, 2)
    done = []

    def command(choice):
        done.append((choice != wx.ID_NONE, lst.update(rows("a", "c", "d"))))
    _choice, at_return, heard = _real_menu(lst, (0x28, 0x0D), chosen=command)  # Down, Enter
    assert done == [(True, None)]          # held, not written
    assert at_return == (["a", "b", "c", "d"], "c", "c")
    under, after = _menu_and_after(heard)
    assert under == [] and after == [("focus", 2)], heard
    assert keys(lst) == ["a", "c", "d"] and lst.focused_key == "c"


@msaa
def test_a_command_with_a_dialog_reports_nothing_under_it(make):
    """Rename: the command's dialog takes the focus a moment after the menu.
    Nothing is reported under it; back from it, the list reports its own
    focus, on your row where it is now, and nothing more."""
    lst = make(Policy(menus=True, renumber="silent"))
    lst.update(rows("a", "b", "c", "d"))
    on_row(lst, 2)
    frame = lst.window.GetTopLevelParent()
    under_dialog = []

    def ask(_choice):
        dialog = wx.Dialog(frame, title="Rename Session")
        box = wx.TextCtrl(dialog)
        box.Bind(wx.EVT_SET_FOCUS, lambda event: (mark(lst, "dialog focused"), event.Skip()))

        def close():
            under_dialog.append(lst.has_focus())
            mark(lst, "dialog closing")
            dialog.EndModal(wx.ID_OK)
        wx.CallLater(400, close)
        dialog.ShowModal()
        dialog.Destroy()
    _choice, at_return, heard = _real_menu(lst, (0x28, 0x0D), chosen=ask,
                                           during=lambda: lst.update(rows("a", "c", "d")))
    if not frame.IsActive():
        pytest.skip("the window didn't come back to the front here")
    assert under_dialog == [False]
    assert at_return == (["a", "b", "c", "d"], "c", "c")
    under, _after = _menu_and_after(heard)
    assert under == [], heard
    ended, focused = heard.index("menu end"), heard.index("dialog focused")
    closing = heard.index("dialog closing")
    # Before the dialog has the focus, the write may come first (the 80 ms
    # can pass while it's made): then it reports your row, at its place now.
    assert all(e == ("focus", 2) for e in heard[ended + 1:focused]
               if e[0] in ("focus", "name")), heard
    assert heard[focused + 1:closing] == [], heard    # nothing under the dialog
    back = [e for e in heard[closing + 1:] if e[0] in ("focus", "name") and e[1]]
    assert back == [("focus", 2)], heard              # the list's own, coming back
    assert keys(lst) == ["a", "c", "d"] and lst.has_focus()


@msaa
def test_whats_reported_in_menu_mode_isnt_taken_as_told(make, monkeypatch):
    """A screen reader goes back to the row it held before the menu as it
    ends, so a report made in menu mode isn't the one it has (#954)."""
    lst = make(Policy(renumber="silent"))
    lst.update(rows("a", "b", "c", "d"))
    on_row(lst, 2)
    told = lst._backing.told_index
    monkeypatch.setattr(platform_paths, "in_menu_mode", lambda: True)
    lst.update(rows("x", "a", "b", "c", "d"))     # reports yours at 3
    lst.focus_on("c")
    assert lst._backing.told_index == told == 2


@msaa
def test_nothing_is_told_over_the_open_menu_bar(make, monkeypatch):
    """The menu bar the same: written a moment after its menu mode is over."""
    lst = make(Policy(menus=True, renumber="silent"))
    lst.update(rows("a", "b", "c", "d"))
    on_row(lst, 2)
    menus = [True]
    monkeypatch.setattr(platform_paths, "in_menu_mode", lambda: menus[0])
    with recorder(lst) as rec:
        rec.take(None)
        menu_mode(lst, True)
        lst.update(new_text("c", "a", "b", "c", "d"), announce={"c"})
        lst.update(rows("c", "a", "b"))
        lst.report_empty()
        lst._tick(None)
        assert rec.take(None) == []
        menus[0] = False
        menu_mode(lst, False)
        lst._tick(None)
        assert keys(lst) == ["a", "b", "c", "d"]  # not yet
        assert focus_reports(rec.take(None)) == [1]   # take runs messages: a moment after
    assert keys(lst) == ["c", "a", "b"] and lst.focused_key == "c"


def test_a_menus_command_that_updates_the_list_writes_it_all_once(make, monkeypatch):
    """What waited for the menu goes with the command's own update, with the
    chat it asked to land on."""
    lst = make(Policy(menus=True))
    lst.update(rows("a", "b", "c", "d"))
    on_row(lst, 2)
    menus = [True]
    monkeypatch.setattr(platform_paths, "in_menu_mode", lambda: menus[0])
    if IS_WINDOWS:
        menu_mode(lst, True)
    lst.update(rows("a", "b", "c"), Landing.on("a"))
    assert keys(lst) == ["a", "b", "c", "d"]
    menus[0] = False
    lst.update(rows("b", "a", "c"))
    assert keys(lst) == ["b", "a", "c"] and lst.focused_key == "a"
    assert lst._under_menu is None


@msaa
def test_a_row_gone_from_above_tells_nothing_and_the_arrows_go_on_from_yours(make):
    """The session list (``renumber="silent"``): as Windows' own list box, no
    focus, selection or name. Down and Up then go to your neighbours, each
    reported once, and a screen reader asking gets your row at its place."""
    import ctypes
    import win_events
    lst = make(Policy(renumber="silent"))
    lst.update(rows("a", "b", "c", "d", "e"))
    on_row(lst, 2)
    handle = lst.window.GetHandle()
    press = ctypes.WinDLL("user32").SendMessageW
    with recorder(lst) as rec:
        rec.take(None)
        lst.update(rows("b", "c", "d", "e"))
        assert rec.take(("focus", "selection", "name")) == []
        assert lst.focused_key == lst.selected_key == "c"
        assert platform_paths.list_box_caret(handle) == lst.window.GetSelection() == 1
        assert win_events.acc_focus(handle) == "object: c"
        acc = lst._backing.acc
        row = acc.GetFocus()[2]
        assert row.GetLocation(0)[1].y == lst._backing.row_rect(1).y
        press(ctypes.c_void_p(handle), 0x100, 0x28, 0)  # Down
        assert rec.take() == [("focus", 3), ("selection", 3)]
        assert lst.focused_key == "d" and win_events.name_from_event(handle, 3) == "d"
        lst.update(rows("c", "d", "e"))
        assert rec.take(("focus", "selection", "name")) == []
        press(ctypes.c_void_p(handle), 0x100, 0x26, 0)  # Up
        assert rec.take() == [("focus", 1), ("selection", 1)]
        assert lst.focused_key == "c"


@msaa
def test_report_empty_tells_of_the_empty_list_once_it_has_emptied(make):
    """#649: Windows' list box says nothing as it loses its last row; the
    list reports focus on its empty row, which answers as its empty text,
    through NotifyWinEvent (#942). Not while it still has rows."""
    import win_events
    lst = make()
    lst.set_state(ListState("Chats", empty_text="No chats"))
    lst.update(rows("a"))
    on_row(lst, 0)
    with recorder(lst) as rec:
        rec.take(None)
        lst.report_empty()
        assert focus_reports(rec.take(None)) == []
        lst.update([])
        rec.take(None)
        lst.report_empty()
        heard = rec.take(None)
    assert focus_reports(heard) == [1], heard
    assert win_events.name_from_event(lst.window.GetHandle(), 1) == "No chats"


# -- a list that's loading, and the focus (#954) ---------------------------------------


def test_the_apps_focus_comes_after_the_rows_onto_the_right_one(make_with_button):
    lst, button = make_with_button()
    lst.set_busy("Loading…")
    from_button(lst, button, None)
    if IS_WINDOWS:
        with recorder(lst) as rec:
            rec.take(None)
            lst.focus_when_ready()
            assert button.HasFocus() and rec.take() == []
            lst.update(rows("a", "b", "c"), Landing.on("b"))
            assert rec.take() == [("selection", 2)] + arrival(2)
    else:
        lst.focus_when_ready()
        assert not lst.has_focus()
        lst.update(rows("a", "b", "c"), Landing.on("b"))
    pump(0.2)
    assert lst.has_focus() and lst.focused_key == "b"
    lst.focus_when_ready()  # not loading, and here
    assert lst.has_focus()


@pytest.mark.parametrize("how", ["key", "window", "moved"])
def test_the_focus_isnt_taken_from_you_if_you_did_something_else(make_with_button, how):
    lst, button = make_with_button()
    lst.set_busy("Loading…")
    from_button(lst, button, None)
    lst.focus_when_ready()
    event = wx.KeyEvent(wx.wxEVT_CHAR_HOOK)
    if how == "key":
        event.SetKeyCode(wx.WXK_CONTROL)
        lst._key_in_window(event)
        assert lst.arrival.coming          # a modifier does nothing
        event.SetKeyCode(ord("X"))
        lst._key_in_window(event)
    elif how == "window":
        lst._activated_window(wx.ActivateEvent(wx.wxEVT_ACTIVATE, False))
    else:
        other = wx.Button(button.GetParent(), label="Other")
        other.SetFocus()
        pump(0.1)
    lst.update(rows("a", "b"))
    pump(0.2)
    assert not lst.has_focus() and keys(lst) == ["a", "b"]


@msaa
def test_rows_wait_until_your_own_arrival_in_the_loading_list_is_dealt_with(make_with_button):
    """You Tab in while it loads: Windows reports row 1 of the empty list,
    which reads as its busy text. The rows come once that's been asked about,
    so the first can't be read for it. Later ones wait for nothing."""
    import win_events
    lst, button = make_with_button()
    lst.set_busy("Loading…")
    from_button(lst, button, None)
    with recorder(lst) as rec:
        rec.take(None)
        lst.focus()
        lst.update(rows("a", "b"))
        lst.update(rows("a", "b", "c"))          # the newest are the ones written
        assert keys(lst) == []
        assert win_events.name_from_event(lst.window.GetHandle(), 1) == "Loading…"
        assert rec.take()[:2] == [("focus", 0), ("focus", 1)]
        pump(0.3)
        assert keys(lst) == ["a", "b", "c"] and lst.focused_key == "a"
        rec.take(None)
        lst.set_busy("Loading…")
        lst.update(rows("x"))                    # in it all along
        assert keys(lst) == ["x"]
        assert focus_reports(rec.take(None)) == [1]


# -- your row's place (#954) ---------------------------------------------------------------


@msaa
def test_a_row_come_in_above_tells_your_row_once_and_the_keys_go_on_from_it(make):
    """F5 with a new chat sorted first: your row is told once, at its new
    place, with Windows' caret and the highlight both on it. So Windows' own
    Down, Up and letter keys go on from it."""
    import ctypes
    lst = make(Policy(renumber="silent"))
    handle = lst.window.GetHandle()
    send = ctypes.WinDLL("user32").SendMessageW
    down, up = (0x100, 0x28), (0x100, 0x26)
    letter = (0x102, ord("s"))
    was = rows("s1", "s2", "c", "s3")
    now = rows("n1", "n2", "s1", "s2", "c", "s3")
    # From the caret's old place, row 3, "s" would find s2, not s3.
    for (message, key), lands in ((down, "s3"), (up, "s2"), (letter, "s3")):
        lst.update(was, Landing.on("c"))
        on_row(lst, 2)
        with recorder(lst) as rec:
            rec.take(None)
            lst.update(now)
            assert focus_reports(rec.take(None)) == [5]
            assert lst.focused_key == lst.selected_key == "c"
            assert platform_paths.list_box_caret(handle) == lst.window.GetSelection() == 4
            send(ctypes.c_void_p(handle), message, key, 0)
            assert focus_reports(rec.take(None)) == [lst.index_of(lands) + 1]
            assert lst.focused_key == lst.selected_key == lands


@msaa
def test_a_row_come_in_above_as_yours_changes_is_told_once(make):
    lst = make(Policy(renumber="silent"))
    lst.update(rows("a", "b", "c"))
    on_row(lst, 1)
    with recorder(lst) as rec:
        rec.take(None)
        lst.update(new_text("b", "z", "a", "b", "c"), announce={"b"})
        assert focus_reports(rec.take(None)) == [3]
        assert platform_paths.list_box_caret(lst.window.GetHandle()) == 2


@msaa
def test_your_rows_new_place_is_told_once_after_a_menu(make, monkeypatch):
    """A chat above yours went before the menu opened, with nothing told."""
    lst = make(Policy(menus=True, renumber="silent"))
    lst.update(rows("a", "b", "c", "d"))
    on_row(lst, 3)
    with recorder(lst) as rec:
        rec.take(None)
        for told in ([3], []):       # the second time, its place is known
            lst.update(rows("a", "c", "d"))
            menu_mode(lst, True)
            menu_mode(lst, False)
            pump(0.2)
            lst._tick(None)
            assert focus_reports(rec.take(None)) == told


@atk
def test_a_row_gone_from_above_leaves_gtks_cursor_on_yours(make):
    """GTK moves its cursor with its row as one above goes: what Orca reads
    and the arrow keys go on from is still your chat (#954)."""
    from thechatplace.ui import gtk_a11y
    lst = make(Policy(menus=True, renumber="silent"))
    lst.update(rows("a", "b", "c", "d", "e"))
    lst.focus()
    lst.update(rows("a", "b", "c", "d", "e"), Landing.on("c"))
    pump(0.2)
    assert gtk_a11y.list_cursor(lst.window) == 2
    for left, row in ((rows("b", "c", "d", "e"), 1), (rows("c", "d", "e"), 0)):
        lst.update(left)
        pump(0.1)
        assert gtk_a11y.list_cursor(lst.window) == lst.window.GetSelection() == row
        assert lst.focused_key == "c"
    lst.update(rows("a", "b", "c", "d", "e"))   # and as rows come in above
    pump(0.1)
    assert gtk_a11y.list_cursor(lst.window) == lst.window.GetSelection() == 2


@atk
def test_a_row_landed_on_in_a_list_youre_in_is_reported_by_gtk(make):
    """You moved into the list as it loaded: GTK reports its cursor only on a
    row whose accessible something has asked for, and Orca read nothing."""
    from thechatplace.ui import gtk_a11y
    lst = make()
    lst.set_busy("Loading…")
    lst.window.SetFocus()
    pump(0.1)
    asked = []
    real = gtk_a11y.report_row
    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(gtk_a11y, "report_row",
                      lambda window, row: asked.append((row, real(window, row))))
        lst.update(rows("a", "b", "c"), Landing.on("b"))
        lst.update(rows("a", "b", "c", "d"))  # and never again for later rows
    assert asked == [(1, True)]
    assert gtk_a11y.list_cursor(lst.window) == lst.window.GetSelection() == 1


# -- a menu's capture and the empty list (#954) ------------------------------------------------


def test_being_moved_to_a_row_ends_a_capture_that_outlasted_its_menu(make):
    """A Mac: Cmd+a key moves you to another chat, and Delete a moment later
    is about that one."""
    lst = make(Policy(menus=True))
    lst.target.watch_wx = False
    lst.target.grace_s = 60.0
    lst.update(rows("a", "b", "c"))
    on_row(lst, 0)
    menu_opened(lst)
    assert lst.command_key() == "a"
    lst.focus_on("c")
    assert not lst.target.active and lst.command_key() == "c"


@msaa
@pytest.mark.parametrize("by", ["update", "menu end"])
def test_a_list_emptied_under_a_menu_says_so_however_its_written(make, monkeypatch, by):
    lst = make(Policy(menus=True))
    lst.update(rows("a"))
    on_row(lst, 0)
    menus = [True]
    monkeypatch.setattr(platform_paths, "in_menu_mode", lambda: menus[0])
    with recorder(lst) as rec:
        menu_mode(lst, True)
        lst.update([])
        lst.report_empty()
        rec.take(None)
        menus[0] = False
        if by == "update":
            lst.update([])
            lst.report_empty()      # its caller asks as well: said once
        else:
            menu_mode(lst, False)
            assert keys(lst) == ["a"]                 # a moment after
        assert focus_reports(rec.take(None)) == [1]


@msaa
def test_a_list_empty_again_after_loading_says_so_again(make):
    lst = make()
    lst.update(rows("a"))
    on_row(lst, 0)
    with recorder(lst) as rec:
        for _ in range(2):
            lst.set_busy("Loading…")
            lst.update([])
            rec.take(None)
            lst.report_empty()
            assert focus_reports(rec.take(None)) == [1]
            lst.report_empty()
            assert focus_reports(rec.take(None)) == []


@msaa
def test_a_list_that_starts_loading_under_a_menu_isnt_said_to_be_empty(make, monkeypatch):
    lst = make(Policy(menus=True))
    lst.update(rows("a"))
    on_row(lst, 0)
    menus = [True]
    monkeypatch.setattr(platform_paths, "in_menu_mode", lambda: menus[0])
    menu_mode(lst, True)
    lst.update([])
    lst.report_empty()
    lst.set_busy("Loading…")
    menus[0] = False
    with recorder(lst) as rec:
        lst.update([])
        assert focus_reports(rec.take(None)) == []


# -- becoming another list in place (Express and a chat's messages, #876) ------------


def test_switch_is_another_list_with_its_own_rows_and_place(make):
    moved = []
    lst = make(on_move=moved.append)
    lst.update(rows("a", "b", "c"))
    move_to(lst, 1)
    moved.clear()
    lst.switch(ListState("Express", "3 chats"), [Row("b", "another b"), Row("d", "d")])
    assert lst.state.label == "Express" == lst.window.GetName()
    assert [r.text for r in lst.shown_rows()] == ["another b", "d"] and lst.focused_key == "b"
    lst.switch(ListState("Chat", busy_text="Loading…"))
    assert keys(lst) == [] and lst.arrival.loading and lst.state.busy_text == "Loading…"
    lst.update(rows("m1", "m2"), landing=Landing.on("m2"))
    assert lst.focused_key == "m2" and not lst.state.busy_text and not lst.arrival.loading
    assert moved == ["m2"]


@msaa
def test_switch_reports_only_the_row_landed_on(make):
    lst = make()
    lst.update(rows("a", "b", "c"))
    on_row(lst, 2)
    with recorder(lst) as rec:
        rec.take(None)
        lst.switch(ListState("Express"), rows("x", "y"), Landing.on("y"))
        heard = rec.take(None)
    assert focus_reports(heard) == [2] and lst.window.GetAccessible().GetName(0)[1] == "Express"


def test_a_switch_waits_for_a_menu_and_drops_what_waited_for_the_last_list(make):
    """The menu's own command opens a chat: the list a screen reader reads as
    the menu ends is still the one the menu opened on (#954)."""
    lst = make(Policy(menus=True))
    lst.update(rows("a", "b", "c"))
    on_row(lst, 1)
    menu_opened(lst)
    menu_mode(lst, True)
    lst.target.popup(True, "b")
    lst.update(rows("a", "b", "c", "late"))   # for the list it is now
    lst.switch(ListState("Chat", busy_text="Loading…"))
    assert keys(lst) == ["a", "b", "c"] and lst.window.GetName() == "Chats"
    assert lst.rows == [] and lst.command_key() == "b"
    lst.update(rows("m1", "m2"), landing=Landing.on("m2"))
    lst.set_description("working")
    assert keys(lst) == ["a", "b", "c"]
    lst.target.popup(False)
    menu_mode(lst, False)
    menu_closed(lst)
    pump(0.3)
    lst._tick(None)
    assert keys(lst) == ["m1", "m2"] and lst.focused_key == "m2"
    assert lst.window.GetName() == "Chat" and lst.state.description == "working"
    assert not lst.state.busy_text


@msaa
def test_every_row_written_anew_reports_yours_once(make):
    """``fresh``: other columns, or tool activity shown."""
    lst = make()
    lst.update(rows("a", "b", "c"))
    on_row(lst, 1)
    with recorder(lst) as rec:
        rec.take(None)
        lst.update([Row(k, k + "!") for k in ("a", "x", "b", "y", "c")], fresh=True)
        heard = rec.take(None)
    assert focus_reports(heard) == [3] and lst.focused_key == "b" and lst.held is None
    assert lst.window.GetString(2) == "b!"
    lst.update([], fresh=True)
    assert keys(lst) == [] and lst.window.GetCount() == 0


def test_the_window_brings_the_focus_itself_if_it_asked_to(make_with_button):
    """``on_ready``: called once the rows are in, in place of the focus."""
    lst, button = make_with_button()
    ready = []
    lst._on_ready = lambda: (ready.append(keys(lst)), lst.arrival.land(allowed=False))
    lst.set_busy("Loading…")
    button.SetFocus()
    lst.focus_when_ready()
    lst.update(rows("a", "b"))
    pump()
    assert ready == [["a", "b"]] and not lst.has_focus() and not lst.arrival.loading


def test_after_a_failure_part_way_no_row_is_anyones_until_the_next_update(make, monkeypatch):
    lst = make()
    lst.update(rows("a", "b", "c"))
    move_to(lst, 1)
    delete = lst._backing._delete

    def fails(going):
        lst.window.Delete(0)
        raise RuntimeError("half written")
    monkeypatch.setattr(lst._backing, "_delete", fails)
    with pytest.raises(RuntimeError):
        lst.update(rows("a", "c"))
    assert lst.focused_key is None and lst.selected_key is None and lst.command_key() is None
    monkeypatch.setattr(lst._backing, "_delete", delete)
    lst.update(rows("a", "c"))
    assert keys(lst) == ["a", "c"] == list(lst.window.GetStrings())


@atk
def test_a_state_that_changes_often_waits_for_you_to_leave_on_linux(make):
    """ATK tells Orca of a new description, which it may say for the list
    you're in; a chat's state changes with every turn (#870)."""
    from thechatplace.ui import gtk_a11y
    lst = make(Policy(steady_description=True))
    lst.update(rows("a"))
    on_row(lst, 0)
    lst.set_description("working")
    assert not gtk_a11y.get_description(lst.window)
    lst.switch(ListState("Another chat", "idle"), rows("m1"))   # another list: at once
    assert gtk_a11y.get_description(lst.window) == "idle"
    lst.set_description("working")
    assert gtk_a11y.get_description(lst.window) == "idle"
    event = wx.FocusEvent(wx.wxEVT_SET_FOCUS, lst.window.GetId())
    event.SetEventObject(lst.window)
    lst.window.GetEventHandler().ProcessEvent(event)
    assert gtk_a11y.get_description(lst.window) == "working"


@msaa
@pytest.mark.parametrize("read", [True, False])
def test_a_busy_text_nothing_read_is_told_to_the_owner(make_with_button, read):
    """JAWS says "0 items" as you come into a loading list, not why."""
    told = []
    lst, button = make_with_button(on_unheard=lambda: told.append(True))
    button.SetFocus()
    pump(0.1)
    if not (button.HasFocus() and button.GetTopLevelParent().IsActive()):
        pytest.skip("the window couldn't take the focus here")
    lst.set_busy("Reading…")
    lst.window.SetFocus()
    pump(0.05)
    if read:
        lst._backing.acc.GetDescription(1)  # as NVDA does as it reads the row
    pump(1.2)
    assert told == ([] if read else [True])
    assert lst.arrival.heard is read
