"""The app's number boxes against a dialog of Windows' own controls built the
same way (native_dialog), walked with real Tab and Shift+Tab presses: the
app's boxes tell a screen reader nothing Windows' own don't, and their edit
box is made as a dialog's is. JAWS said a lone "0" on Shift+Tab into a box
whose edit box had no sunken edge, with every event the same as a native
dialog's (#118). These build windows and post keys: run them in the VM or CI
only."""
import ctypes
import os
import time
from collections import Counter

import pytest

wx = pytest.importorskip("wx")

import win_events  # noqa: E402
from markers import msaa  # noqa: E402
from test_ui_hidden import env, frame  # noqa: F401,E402
from test_ui_shift_enter import shown  # noqa: E402
from thechatplace import speech  # noqa: E402

UDM_GETBUDDY = 0x046A


def _user32():
    from ctypes import wintypes
    user32 = ctypes.WinDLL("user32")
    user32.GetFocus.restype = wintypes.HWND
    user32.GetForegroundWindow.restype = wintypes.HWND
    user32.SendMessageW.restype = ctypes.c_ssize_t
    user32.SendMessageW.argtypes = [wintypes.HWND, wintypes.UINT, wintypes.WPARAM,
                                    wintypes.LPARAM]
    return user32


def kind_of(control) -> str:
    for cls, kind in ((wx.SpinCtrl, "box"), (wx.CheckBox, "check"), (wx.Button, "button"),
                      (wx.Choice, "choice")):
        if isinstance(control, cls):
            return kind
    raise AssertionError(f"No native control to compare {control!r} with")


def buddy(spin) -> int:
    """A wx.SpinCtrl's window is the up-down; the edit box is its buddy."""
    return _user32().SendMessageW(spin.GetHandle(), UDM_GETBUDDY, 0, 0)


def focus_handle(control) -> int:
    """The window Windows gives the focus to for a control."""
    return buddy(control) if isinstance(control, wx.SpinCtrl) else control.GetHandle()


def moves(count: int) -> list:
    """Tab from the first control to the last, then Shift+Tab back: every
    box is entered and left both ways."""
    return ([("Tab", at, at + 1) for at in range(count - 1)]
            + [("Shift+Tab", at, at - 1) for at in range(count - 1, 0, -1)])


def press(key: str) -> None:
    wx.UIActionSimulator().Char(wx.WXK_TAB, wx.MOD_SHIFT if key == "Shift+Tab" else wx.MOD_NONE)


def told(heard, parts) -> list:
    """A move's events as (which window, object, child id, event). ``parts``
    names the handles of the boxes it left and reached; any other window is
    named by its class and text, to be read in a failure."""
    def named(hwnd):
        text = ctypes.create_unicode_buffer(64)
        ctypes.WinDLL("user32").GetClassNameW(ctypes.c_void_p(hwnd), text, 64)
        return f"{text.value} {window_title(hwnd)[:30]!r}"
    return [(parts.get(hwnd) or named(hwnd), part, child, event)
            for hwnd, part, child, event in heard]


def blink(event) -> bool:
    """The caret going off and on as it blinks: how many there are depends on
    how long was waited, not on the box."""
    return event[1] == "caret" and event[3] in ("show", "hide")


def of_boxes(events) -> Counter:
    """The events about a number box's own windows, the caret's blinking
    apart."""
    return Counter(event for event in events
                   if event[0].startswith(("left ", "reached ")) and not blink(event))


#: A move's events are all in once nothing but the caret's blinking has come
#: for this long; and however busy, after the ceiling.
QUIET, CEILING = 0.3, 3.0


def heard_so_far(watcher) -> int:
    return sum(1 for hwnd, part, _child, event in watcher.heard
               if not blink((hwnd, part, 0, event)))


def walk_app(dialog, controls, watcher) -> list:
    """Each move's events in the app's dialog, shown as the app shows it and
    walked from timers, so the keys go through its own event loop. Fails if
    the dialog isn't in front or a key doesn't land where a person's would."""
    user32, plan, steps, seen = _user32(), moves(len(controls)), [], {}

    def finish():
        if dialog.IsModal():
            dialog.EndModal(wx.ID_CANCEL)

    def begin(tries=20):
        if user32.GetForegroundWindow() != dialog.GetHandle():
            if not tries:
                seen["behind"] = window_title(user32.GetForegroundWindow())
                return finish()
            dialog.Raise()
            wx.CallLater(150, begin, tries - 1)
            return
        controls[0].SetFocus()
        wx.CallLater(300, next_move)

    def next_move():
        watcher.take()
        if seen.get("over") or not plan:
            return finish()
        press(plan[0][0])
        arrive(200)

    def arrive(tries):
        if seen.get("over"):
            return
        key, src, dst = plan[0]
        if user32.GetFocus() != focus_handle(controls[dst]):
            if not tries:
                seen["stuck"] = (f"{key} from {controls[src].GetName()!r} didn't reach "
                                 f"{controls[dst].GetName()!r}: focus is on "
                                 f"{wx.Window.FindFocus()!r}")
                return finish()
            wx.CallLater(25, arrive, tries - 1)
            return
        settle(heard_so_far(watcher), time.monotonic(), time.monotonic())

    def settle(count, quiet_since, started):
        # Whatever follows the focus change belongs to this move: wait until
        # nothing more has come for a while, so a slow machine's late event
        # isn't counted against the next move.
        if seen.get("over"):
            return
        now, heard = time.monotonic(), heard_so_far(watcher)
        if heard != count:
            count, quiet_since = heard, now
        if now - quiet_since >= QUIET or now - started >= CEILING:
            return collect()
        wx.CallLater(50, settle, count, quiet_since, started)

    def collect():
        key, src, dst = plan.pop(0)
        parts = {}
        for control, where in ((controls[src], "left"), (controls[dst], "reached")):
            if isinstance(control, wx.SpinCtrl):
                parts[buddy(control)] = f"{where} edit box"
                parts[control.GetHandle()] = f"{where} up-down"
        steps.append((key, kind_of(controls[src]), kind_of(controls[dst]),
                      told(watcher.take(), parts)))
        next_move()

    wx.CallLater(300, begin)
    guard = wx.CallLater(90000, finish)
    try:
        dialog.ShowModal()
    finally:
        seen["over"] = True
        guard.Stop()
    if "behind" in seen:
        _not_in_front(seen["behind"])
    assert "stuck" not in seen, seen["stuck"]
    assert not plan
    return steps


def walk_native(kinds, numbers, watcher) -> list:
    """The same moves in a dialog of Windows' own controls."""
    from native_dialog import NativeDialog, class_module, frame_bits, native_edit_frame
    dialog = NativeDialog(kinds, numbers)
    try:
        if not dialog.to_front():
            _not_in_front(window_title(_user32().GetForegroundWindow()))
        stops, steps = dialog.stops, []
        for stop in stops:
            if dialog.updown(stop):
                # The same make of control as the app's (comctl32 version 6),
                # with the edge a dialog gives an edit box.
                assert class_module(stop) == class_module(dialog.updown(stop)) == "comctl32.dll"
                assert frame_bits(stop) == native_edit_frame()[0]
        dialog.focus(stops[0])
        dialog.run(0.3)
        for key, src, dst in moves(len(stops)):
            watcher.take()
            press(key)
            assert dialog.run(5, lambda: dialog.focused() == stops[dst]), (key, src, dst)
            count, quiet_since, started = heard_so_far(watcher), time.monotonic(), time.monotonic()
            while (time.monotonic() - quiet_since < QUIET
                   and time.monotonic() - started < CEILING):
                dialog.run(0.05)
                if heard_so_far(watcher) != count:
                    count, quiet_since = heard_so_far(watcher), time.monotonic()
            parts = {}
            for stop, where in ((stops[src], "left"), (stops[dst], "reached")):
                if dialog.updown(stop):
                    parts[stop] = f"{where} edit box"
                    parts[dialog.updown(stop)] = f"{where} up-down"
            steps.append((key, kinds[src], kinds[dst], told(watcher.take(), parts)))
        return steps
    finally:
        dialog.close()


def window_title(hwnd) -> str:
    text = ctypes.create_unicode_buffer(256)
    ctypes.WinDLL("user32").GetWindowTextW(ctypes.c_void_p(hwnd), text, 256)
    return text.value


def _not_in_front(in_front: str):
    """No focus, so no keys: a failure where the test must run (CI), a skip
    on a desk where something else has the screen."""
    why = f"the dialog couldn't come to the front ({in_front!r} is there)"
    if os.environ.get("CI"):
        pytest.fail(f"{why}, so nothing was measured")
    pytest.skip(why)


def settings_chats(frame):
    """Settings' Chats tab: Express's check box and count, then Recent
    folders' count and Clear Recent Folders, as Tab reaches them."""
    from thechatplace.ui.dialogs import SettingsDialog
    dialog = SettingsDialog(frame, speech.SpeechSettings(), speech.default_options(),
                            clear_recent=lambda: None, page="chats")
    return dialog, [dialog.express, dialog.express_count, dialog.recent_limit,
                    dialog.clear_recent_btn]


def settings_claude(frame):
    """Settings' Claude tab: the chats kept open at once and the hours
    online, on one row, then the task list's check box. Not from what's
    before them, About Remote Control's box of text (#974), which has no
    native one here to compare with."""
    from thechatplace.ui.dialogs import SettingsDialog
    dialog = SettingsDialog(frame, speech.SpeechSettings(), speech.default_options(),
                            page="claude")
    return dialog, [dialog.wait_limit, dialog.online_hours, dialog.task_list]


def backup_schedule(frame):
    from thechatplace import backup
    from thechatplace.ui.dialogs import BackupScheduleDialog
    dialog = BackupScheduleDialog(frame, backup.Schedule("daily", "C:\\Backups", 5))
    return dialog, [dialog.browse, dialog.keep, dialog.encrypt]


def agent_conversation(frame):
    from thechatplace.ui.dialogs import AgentConversationDialog
    dialog = AgentConversationDialog(frame, [], ["claude", "codex"], folders=["C:\\G"],
                                     auto_allowed=True)
    dialog.mode.SetSelection(1)  # Automatic: the turn limit is on
    dialog._sync()
    return dialog, [dialog.mode, dialog.limit, dialog.first]


def hand_offs(frame):
    from thechatplace.ui.dialogs import HandOffsDialog
    dialog = HandOffsDialog(frame, "Uploader fix", "each", 6, True)
    return dialog, [dialog.limit, dialog.ok]


@msaa
@pytest.mark.parametrize("make", [settings_chats, settings_claude, backup_schedule,
                                  agent_conversation, hand_offs],
                         ids=["settings-chats", "settings-claude", "backup-schedule",
                              "agent-conversation", "hand-offs"])
def test_a_number_box_tells_a_screen_reader_no_more_than_windows_own(frame, make):
    """Every one of the app's seven number boxes, entered and left with Tab and
    with Shift+Tab, from and to another number box, a check box, a button and
    a choice list as its dialog has them. Any event about the box that a
    native box didn't send for the same move fails, such as wx's value change
    with no change of number. So does an edit box not framed as a dialog's
    is, with the sunken edge and no other border: JAWS read a lone "0" for
    one without the edge, and no event shows it."""
    from native_dialog import class_module, frame_bits, number_box_frame_problem
    shown(frame)
    dialog, controls = make(frame)
    try:
        for control in controls:
            assert control.IsEnabled() and control.IsShown(), control.GetName()
        boxes = [c for c in controls if isinstance(c, wx.SpinCtrl)]
        assert boxes
        for box in boxes:
            assert class_module(buddy(box)) == class_module(box.GetHandle()) == "comctl32.dll"
            problem = number_box_frame_problem(box.GetHandle())
            assert not problem, f"{box.GetName()}: {problem}"
        # ...which is also the frame of the app's own text boxes.
        text_box = wx.TextCtrl(dialog)
        assert frame_bits(text_box.GetHandle()) == frame_bits(buddy(boxes[0]))
        text_box.Destroy()
        kinds = [kind_of(control) for control in controls]
        numbers = [box.GetValue() for box in boxes]
        with win_events.Watcher() as watcher:
            app = walk_app(dialog, controls, watcher)
            native = walk_native(kinds, numbers, watcher)
        assert numbers == [box.GetValue() for box in boxes]  # nothing changed a number
    finally:
        dialog.Destroy()
    extra = []
    for (key, src, dst, ours), (_key, _src, _dst, theirs) in zip(app, native, strict=True):
        print(f"{key} from a {src} to a {dst}:\n  app:    {ours}\n  native: {theirs}")
        more = of_boxes(ours) - of_boxes(theirs)
        if more:
            extra.append(f"{key} from a {src} to a {dst}: {sorted(more.elements())}")
    assert not extra, "Events a native number box doesn't send:\n" + "\n".join(extra)
