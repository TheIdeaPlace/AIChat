"""The main window's access keys, from one table, from anywhere in the window
(#795, dev-notes/main-window-access-keys.md): Alt+L on the open chat's row
(#830), Alt+A in place (#812), the status bar (#870), and a line saying why
when a key's control isn't there. These tests construct windows: run them in
the VM or CI only. The table itself is checked in test_window_keys_table.py."""
import pytest

wx = pytest.importorskip("wx")

from thechatplace import window_keys  # noqa: E402
from test_ui_hidden import _key, env, frame, select, settle  # noqa: F401,E402
from thechatplace import platform_paths  # noqa: E402
from thechatplace.express import EXPRESS_KEY  # noqa: E402
from thechatplace.ui.a11y import access_key  # noqa: E402

#: A Mac has no access keys.
windows_and_linux = pytest.mark.skipif(wx.Platform == "__WXMAC__", reason="no access keys on a Mac")


@pytest.fixture
def seen(frame, monkeypatch):
    """What the window's controls were told: ("focus", control) for each
    SetFocus, ("pressed", button) for each button's own handler (which then
    doesn't run), and the session list's selections."""
    told = []
    for name in ("session_list", "chat_list", "reply_text", "activity_check", "send_btn",
                 "stop_btn", "commands_btn", "attach_btn", "reply_claude_btn", "continue_btn",
                 "new_btn", "refresh_btn", "desktop_note"):
        control = getattr(frame, name)
        monkeypatch.setattr(control, "SetFocus", lambda c=control: told.append(("focus", c)))
        if isinstance(control, wx.Button):
            control.Bind(wx.EVT_BUTTON, lambda e, c=control: told.append(("pressed", c)))
    # The three buttons whose keys call their handlers for the open chat
    # rather than pressing them (#795's review): what each was given.
    monkeypatch.setattr(frame, "on_open_in_claude", lambda _event=None, info=None: told.append(
        ("pressed", frame.reply_claude_btn, info)))
    monkeypatch.setattr(frame, "on_continue_here", lambda _event=None, source=None, **k: told.append(
        ("pressed", frame.continue_btn, source)))
    monkeypatch.setattr(frame, "on_attach_files", lambda return_to=None: told.append(
        ("pressed", frame.attach_btn, return_to)))
    real = frame.session_list.SetSelection
    monkeypatch.setattr(frame.session_list, "SetSelection",
                        lambda row: (told.append(("row", row)), real(row)))
    return told


@pytest.fixture
def later(frame, monkeypatch):
    """The delays the window asked for (``_later``), each call run at once."""
    asked = []

    def run(milliseconds, call, *args):
        asked.append(milliseconds)
        call(*args)

    monkeypatch.setattr(frame, "_later", run)
    return asked


def alt_l_order(row, frame):
    """What Alt+L tells the session list from outside it, in order (the list
    control's ``focus_on``, #876): the row, which nothing hears of without
    the focus, then the focus (on Linux GTK's cursor may have selected the
    row already, leaving wx nothing to select)."""
    whole = [("row", row), ("focus", frame.session_list)]
    return [whole, whole[1:]] if wx.Platform == "__WXGTK__" else [whole]


def assert_on_row(frame, row):
    """The session list is on ``row``: its selection, the row a screen reader
    and the arrow keys are on (Windows' caret, GTK's cursor), and its key."""
    from thechatplace.ui import gtk_a11y
    box = frame.session_list
    assert box.GetSelection() == row
    assert platform_paths.list_box_caret(box.GetHandle()) in (None, row)
    assert gtk_a11y.list_cursor(box) in (None, row)
    assert frame.session_rows.focused_key == frame._list_keys[row]


def pressed(seen):
    """The buttons pressed, without what they were given."""
    return [s[:2] for s in seen if s[0] == "pressed"]


def alt(frame, monkeypatch, focus, letter, **keys):
    """Alt+``letter`` going down with ``focus`` focused. True if the window
    took it (it isn't skipped on to the dialog manager, GTK or the menus)."""
    return not _key(frame, monkeypatch, focus, ord(letter.upper()), alt=True, **keys)


def open_chat(frame, title):
    select(frame, title)
    frame.on_open_session()
    settle(frame)
    return frame._list_keys.index(frame._open.key)


def places(frame):
    """Everywhere a key can be pressed from in the window: the lists, the
    reply area's box and buttons, the check box, New and Refresh, and each
    part of the status bar."""
    return [frame.session_list, frame.chat_list, frame.reply_text, frame.send_btn,
            frame.stop_btn, frame.attach_list, frame.desktop_note, frame.continue_btn,
            frame.activity_check, frame.new_btn, frame.refresh_btn, frame.status_text,
            frame.status_session, frame.status_parts.get("needs_you")]


@windows_and_linux
def test_the_table_is_the_labels(frame):
    """Each letter is its control's own, so a screen reader is given the
    same key as its shortcut, and every labelled control in the window is
    in the table."""
    for key in window_keys.KEYS:
        holder = getattr(frame, key.label or key.control)
        assert access_key(holder.GetLabel()).lower() == key.letter, key
        if key.label:  # the label is just before its control, as Windows reads it
            control = getattr(frame, key.control)
            siblings = list(control.GetParent().GetChildren())
            assert siblings.index(holder) == siblings.index(control) - 1, key


@windows_and_linux
def test_alt_l_m_and_y_move_the_focus_from_everywhere_in_an_own_chat(frame, env, monkeypatch, seen, later):
    open_chat(frame, "Hub probe")
    for place in places(frame):
        for letter, target in (("l", frame.session_list), ("m", frame.chat_list),
                               ("y", frame.reply_text)):
            seen.clear()
            env["feedback"].clear()
            assert alt(frame, monkeypatch, place, letter), (place, letter)
            if place is target and letter in "lm":
                # Already there: nothing is moved, so nothing's read again.
                assert ("focus", target) not in seen, (place, letter, seen)
            else:
                assert ("focus", target) in seen, (place, letter, seen)
            assert not [s for s in seen if s[0] == "pressed"]
            assert env["feedback"] == [], (place, letter)


@windows_and_linux
def test_a_buttons_key_presses_it_and_the_focus_stays(frame, env, monkeypatch, seen):
    open_chat(frame, "Hub probe")
    for letter, button in (("p", frame.stop_btn),
                           ("o", frame.commands_btn), ("i", frame.attach_btn),
                           ("n", frame.new_btn), ("r", frame.refresh_btn)):
        for place in places(frame):
            seen.clear()
            assert alt(frame, monkeypatch, place, letter), (place, letter)
            assert pressed(seen) == [("pressed", button)], (place, letter, seen)
            assert not [s for s in seen if s[0] == "focus"], (place, letter, seen)
    # Attach Files is told where the key was pressed, to go back there if
    # the file picker is cancelled.
    seen.clear()
    assert alt(frame, monkeypatch, frame.status_text, "i")
    assert seen == [("pressed", frame.attach_btn, frame.status_text)]


@windows_and_linux
def test_alt_d_sends_and_the_focus_stays(frame, env, monkeypatch, seen):
    """Alt+D runs Send itself, not a stand-in: Send's own handler put the
    focus in the reply box, with the box empty and after a send, so the key
    moved you from wherever you were (found by the JAWS and NVDA key walk).
    Ctrl+Enter, pressed in the box, still ends there."""
    open_chat(frame, "Hub probe")
    sent = []
    monkeypatch.setattr(frame, "_send_claude", lambda info, message, attached, **k: (
        sent.append(message), True)[1])
    for place in places(frame):
        seen.clear()
        env["feedback"].clear()
        frame.reply_text.SetValue("")
        assert alt(frame, monkeypatch, place, "d"), place
        assert env["feedback"] == ["Type a message first."], place
        assert not [s for s in seen if s[0] == "focus"], (place, seen)
        assert not pressed(seen), (place, seen)  # Send's handler, not a click on it
        frame.reply_text.SetValue("hello")
        seen.clear()
        assert alt(frame, monkeypatch, place, "d"), place
        assert sent[-1] == "hello" and frame.reply_text.GetValue() == ""
        assert not [s for s in seen if s[0] == "focus"], (place, seen)
    frame.reply_text.SetValue("from the box")
    seen.clear()
    frame.on_send()  # Ctrl+Enter and the button
    assert sent[-1] == "from the box"
    assert seen == [("focus", frame.reply_text)]


@windows_and_linux
def test_a_read_only_chats_buttons_and_what_the_rest_say(frame, env, monkeypatch, seen):
    open_chat(frame, "Blocked one")
    assert frame.desktop_reply.IsShown() and not frame.own_reply.IsShown()
    no_box = frame.no_reply_box_text()
    for place in places(frame):
        for letter, button in (("i", frame.reply_claude_btn), ("e", frame.continue_btn)):
            seen.clear()
            assert alt(frame, monkeypatch, place, letter)
            # For the open chat, whatever row of the session list you're on.
            assert seen == [("pressed", button, frame._open)], (place, letter, seen)
        for letter in "ydpo":
            seen.clear()
            env["feedback"].clear()
            assert alt(frame, monkeypatch, place, letter), (place, letter)
            assert seen == [] and env["feedback"] == [no_box], (place, letter)
    # The buttons hidden, as for a chat the desktop app doesn't list.
    frame.reply_claude_btn.Hide()
    frame.continue_btn.Hide()
    env["feedback"].clear()
    assert alt(frame, monkeypatch, frame.chat_list, "i")
    assert alt(frame, monkeypatch, frame.chat_list, "e")
    assert env["feedback"] == [window_keys.OPEN_IN_CLAUDE_LINE, window_keys.CONTINUE_HERE_LINE]
    assert not [s for s in seen if s[0] == "pressed"]


@windows_and_linux
def test_with_no_chat_open_the_reply_areas_keys_say_so(frame, env, monkeypatch, seen):
    assert frame._open is None
    for place in (frame.session_list, frame.chat_list, frame.status_text):
        for letter in "ydpoie":
            seen.clear()
            env["feedback"].clear()
            held = frame._window_held
            down = None if held is None else wx.GetKeyState(held)
            assert alt(frame, monkeypatch, place, letter)
            assert seen == [] and env["feedback"] == ["No session loaded."], (
                place.GetName(), letter, seen, env["feedback"], held, down, frame._window_held)
        # New Session and Refresh are always there.
        seen.clear()
        assert alt(frame, monkeypatch, place, "n")
        assert pressed(seen) == [("pressed", frame.new_btn)]


@windows_and_linux
def test_in_express_alt_m_is_its_list_and_alt_y_says_where_to_reply(frame, env, monkeypatch, seen, later):
    frame._express_set(True, say=False)
    settle(frame)
    frame.session_list.SetSelection(frame._list_keys.index(EXPRESS_KEY))
    frame.on_open_session()
    assert frame._express_open and frame._open is None
    seen.clear()
    assert alt(frame, monkeypatch, frame.session_list, "m")
    assert ("focus", frame.chat_list) in seen
    env["feedback"].clear()
    assert alt(frame, monkeypatch, frame.chat_list, "y")
    assert env["feedback"] == [window_keys.EXPRESS_NO_REPLY_LINE]
    # Alt+L: Express's row, from another one.
    frame.session_list.SetSelection(
        next(i for i, key in enumerate(frame._list_keys) if key != EXPRESS_KEY))
    seen.clear()
    assert alt(frame, monkeypatch, frame.chat_list, "l")
    express_row = frame._list_keys.index(EXPRESS_KEY)
    assert_on_row(frame, express_row)
    assert seen in alt_l_order(express_row, frame), seen


@windows_and_linux
def test_alt_a_toggles_in_place_and_says_so_as_ctrl_t_does(frame, env, monkeypatch, seen):
    """#812: it changed the check box and moved the focus to it."""
    open_chat(frame, "Hub probe")
    for place in (frame.chat_list, frame.reply_text, frame.status_text):
        before = frame.activity_check.GetValue()
        seen.clear()
        env["feedback"].clear()
        assert alt(frame, monkeypatch, place, "a")
        assert frame.activity_check.GetValue() is (not before)
        assert frame.activity_item.IsChecked() is (not before)
        assert seen == [], seen  # the focus stays where it was
        word = "hidden" if before else "shown"
        assert env["feedback"] == [f"Tool activity {word} in Hub probe."]


@windows_and_linux
def test_alt_a_with_no_chat_says_why_and_leaves_the_box(frame, env, monkeypatch, seen):
    assert frame._open is None
    env["feedback"].clear()
    assert alt(frame, monkeypatch, frame.session_list, "a")
    assert not frame.activity_check.GetValue() and seen == []
    assert env["feedback"] == ["No session loaded. Show Tool Activity is set for each session."]


@windows_and_linux
def test_keys_that_arent_the_windows_go_on(frame, env, monkeypatch, seen):
    open_chat(frame, "Hub probe")
    seen.clear()  # opening it focused and selected its row
    for place in (frame.reply_text, frame.chat_list, frame.status_text):
        for code, keys in ((ord("X"), {"alt": True}),  # the reply box's own Alt+X
                           (ord("F"), {"alt": True}),  # the File menu
                           (ord("L"), {"alt": True, "ctrl": True}),  # AltGr
                           (ord("L"), {})):
            assert _key(frame, monkeypatch, place, code, **keys), (place, code, keys)
    assert seen == []


@windows_and_linux
def test_shift_with_it_only_where_windows_takes_it(frame, env, monkeypatch, seen):
    open_chat(frame, "Hub probe")
    taken = alt(frame, monkeypatch, frame.chat_list, "l", shift=True)
    assert taken is (wx.Platform == "__WXMSW__")


@windows_and_linux
def test_a_held_key_acts_once(frame, env, monkeypatch, seen):
    """Windows says a key is repeating; Linux is the test below."""
    from thechatplace.ui import gtk_a11y
    open_chat(frame, "Blocked one")
    monkeypatch.setattr(gtk_a11y, "IS_LINUX", False)
    monkeypatch.setattr(wx.KeyEvent, "IsAutoRepeat", lambda self: True)
    seen.clear()
    env["feedback"].clear()
    assert alt(frame, monkeypatch, frame.chat_list, "y")
    assert alt(frame, monkeypatch, frame.chat_list, "i")
    assert env["feedback"] == [] and seen == []


@windows_and_linux
def test_a_held_key_acts_once_on_linux_where_wxgtk_never_says_it_repeats(
        frame, env, monkeypatch, seen):
    """#795's review: on GTK IsAutoRepeat is always False, and a held Alt+A
    turned tool activity on and off at the repeat rate. The key is asked
    after until it's let go, as Go to Express's is."""
    from thechatplace.ui import gtk_a11y
    open_chat(frame, "Hub probe")
    monkeypatch.setattr(gtk_a11y, "IS_LINUX", True)
    monkeypatch.setattr(frame, "_later", lambda ms, call, *args: None)
    down = {"yes": True}
    monkeypatch.setattr(wx, "GetKeyState", lambda code: down["yes"])
    before = frame.activity_check.GetValue()
    for _ in range(3):  # pressed, then two repeats with no word of it
        assert alt(frame, monkeypatch, frame.chat_list, "a")
    assert frame.activity_check.GetValue() is (not before)
    down["yes"] = False  # let go
    frame._window_check_held()
    assert frame._window_held is None
    assert alt(frame, monkeypatch, frame.chat_list, "a")
    assert frame.activity_check.GetValue() is before
    # Let go before the timer noticed: the next press still counts.
    down["yes"] = False
    assert alt(frame, monkeypatch, frame.chat_list, "a")
    assert frame.activity_check.GetValue() is (not before)
    # wxGTK's repeat flag isn't asked: a first press that says it repeats
    # (as made-up ones on CI now and then did) still acts.
    frame._window_held = None
    monkeypatch.setattr(wx.KeyEvent, "IsAutoRepeat", lambda self: True)
    assert alt(frame, monkeypatch, frame.chat_list, "a")
    assert frame.activity_check.GetValue() is before


@windows_and_linux
def test_alt_i_s_file_picker_cancelled_goes_back_where_you_were(frame, env, monkeypatch):
    """#795's review: the picker's Cancel always went to the reply box."""
    from thechatplace.ui import main_frame

    class Cancelled:
        def __init__(self, *args, **kwargs):
            pass

        def ShowModal(self):
            return wx.ID_CANCEL

        def Destroy(self):
            pass
    monkeypatch.setattr(main_frame.wx, "FileDialog", Cancelled)
    open_chat(frame, "Hub probe")
    focused = []
    for control in (frame.chat_list, frame.reply_text):
        monkeypatch.setattr(control, "SetFocus", lambda c=control: focused.append(c))
    assert alt(frame, monkeypatch, frame.chat_list, "i")
    assert focused == [frame.chat_list]
    # Its button and Ctrl+Shift+F are as before: the reply box.
    focused.clear()
    frame.on_attach_files()
    assert focused == [frame.reply_text]


@windows_and_linux
def test_alt_e_and_alt_i_are_the_open_chats_from_another_row(frame, env, monkeypatch, seen):
    """#795's review: from the session list on another row, Continue Here
    and Open in Claude took that row's chat, not the open one."""
    open_chat(frame, "Blocked one")
    blocked = frame._open
    select(frame, "Hub probe")
    seen.clear()
    assert alt(frame, monkeypatch, frame.session_list, "e")
    assert alt(frame, monkeypatch, frame.session_list, "i")
    assert seen == [("pressed", frame.continue_btn, blocked),
                    ("pressed", frame.reply_claude_btn, blocked)]


@windows_and_linux
def test_a_mac_has_none(frame, monkeypatch, seen):
    monkeypatch.setattr(wx, "Platform", "__WXMAC__")
    assert not alt(frame, monkeypatch, frame.chat_list, "l")
    assert seen == []


# -- Alt+L on the open chat's row (#830, from #831) ------------------------------------------------

def away(frame, seen, row):
    """On another row than ``row``, as if arrowed to."""
    other = next(i for i in range(frame.session_list.GetCount()) if i != row)
    frame.session_list.SetSelection(other)
    seen.clear()
    return other


@windows_and_linux
def test_alt_l_lands_on_the_open_chats_row_from_everywhere(frame, env, monkeypatch, seen, later):
    row = open_chat(frame, "Hub probe")
    for place in places(frame):
        away(frame, seen, row)
        later.clear()
        assert alt(frame, monkeypatch, place, "l"), place
        # One selection and one focus, with no wait between them: #933's
        # 150 ms wait is gone with the list control (#876). In the list
        # already, only the row moves.
        if place is frame.session_list:
            assert seen in ([("row", row)], []), (place, seen)
        else:
            assert seen in alt_l_order(row, frame), (place, seen)
        assert later == [] or wx.Platform == "__WXGTK__", (place, later)
        assert frame._list_keys[row] == frame._open.key
        assert_on_row(frame, row)
        seen.clear()
        # There already: nothing is selected again, so nothing's read again.
        assert alt(frame, monkeypatch, place, "l"), place
        expected = [] if place is frame.session_list else [("focus", frame.session_list)]
        assert seen == expected, (place, seen)


@windows_and_linux
def test_alt_l_in_a_read_only_chat_too(frame, env, monkeypatch, seen, later):
    row = open_chat(frame, "Blocked one")
    away(frame, seen, row)
    assert alt(frame, monkeypatch, frame.chat_list, "l")
    assert seen in alt_l_order(row, frame), seen
    assert_on_row(frame, row)


@windows_and_linux
def test_alt_l_with_no_chat_open_or_its_row_not_listed_your_row_stays(frame, env, monkeypatch, seen):
    select(frame, "Quiet one")
    mine = frame.session_list.GetSelection()
    seen.clear()
    assert alt(frame, monkeypatch, frame.chat_list, "l")
    assert seen == [("focus", frame.session_list)]
    assert frame.session_list.GetSelection() == mine
    open_chat(frame, "Hub probe")
    frame._set_session_search("Quiet")  # leaves the open chat out
    settle(frame)
    assert frame._open.key not in frame._list_keys
    mine = frame.session_list.GetSelection()
    seen.clear()
    assert alt(frame, monkeypatch, frame.chat_list, "l")
    assert seen == [("focus", frame.session_list)]
    assert frame.session_list.GetSelection() == mine


@windows_and_linux
def test_alt_l_puts_windows_caret_right(frame, env, monkeypatch, seen, later):
    """bld13: the open chat's row was selected, with Windows' caret on the row
    below, which is what was read, as "not selected"."""
    if wx.Platform != "__WXMSW__":
        pytest.skip("Windows' list box caret")
    row = open_chat(frame, "Hub probe")
    monkeypatch.setattr(platform_paths, "list_box_caret", lambda hwnd: row + 1)
    seen.clear()
    assert alt(frame, monkeypatch, frame.chat_list, "l")
    assert seen == [("row", row), ("focus", frame.session_list)]


@windows_and_linux
def test_go_to_sessions_still_goes_to_the_row_you_were_on(frame, env, monkeypatch, seen):
    row = open_chat(frame, "Hub probe")
    other = away(frame, seen, row)
    monkeypatch.setattr(wx.Window, "FindFocus", staticmethod(lambda: frame.chat_list))
    frame.focus_sessions()
    assert seen == [("focus", frame.session_list)]
    assert frame.session_list.GetSelection() == other


def activate(frame, active):
    """The window losing or getting back the activation; True if wx's own
    handling (which gives the focus back) was left to run."""
    event = wx.ActivateEvent(wx.wxEVT_ACTIVATE, active)
    event.SetEventObject(frame)
    frame._on_activate(event)
    return event.GetSkipped()


@pytest.mark.skipif(wx.Platform != "__WXMSW__", reason="Windows' focus restore")
def test_back_in_the_window_the_status_bar_part_has_the_focus_again(frame, env, monkeypatch, seen):
    """Escape in Alt+I's file picker from the status bar (#795's key walk):
    wx gave the focus back to the panel's last control, and JAWS read the
    session list's row before the app put it on the status bar. Now the part
    is given it in wx's place. Elsewhere wx's own handling is left alone."""
    open_chat(frame, "Hub probe")
    monkeypatch.setattr(frame, "_later", lambda *a, **k: None)
    focus = {"now": None}
    monkeypatch.setattr(wx.Window, "FindFocus", staticmethod(lambda: focus["now"]))

    def away_and_back(part):
        """Leave with ``part`` focused; the window comes back with no focus
        in it (it was in another window, or Windows' file picker)."""
        focus["now"] = part
        assert activate(frame, False)
        focus["now"] = None
        seen.clear()
        return activate(frame, True)

    parts = [frame.status_text, frame.status_session]
    for part in parts:
        monkeypatch.setattr(part, "SetFocus", lambda p=part: seen.append(("focus", p)))
        assert not away_and_back(part)
        assert seen == [("focus", part)]
        # Once: the next time round it's wx's again.
        seen.clear()
        assert activate(frame, True) and seen == []
    # From the messages list, wx gives the focus back itself.
    assert away_and_back(frame.chat_list) and seen == []
    # Activated while disabled behind a dialog (#103): wx's, and the part is
    # kept for when the dialog closes.
    monkeypatch.setattr(frame, "IsEnabled", lambda: False)
    assert away_and_back(frame.status_text) and seen == []
    # Bringing the dialog forward deactivates the window again, with the
    # focus wx gave the panel's last control: the part is still kept.
    focus["now"] = frame.session_list
    assert activate(frame, False)
    focus["now"] = None
    monkeypatch.setattr(frame, "IsEnabled", lambda: True)
    assert not activate(frame, True)
    assert seen == [("focus", frame.status_text)]
    # Brought forward to put the focus somewhere (a notification's chat):
    # the focus already in the window stays, and the part is forgotten.
    focus["now"] = frame.status_text
    assert activate(frame, False)
    focus["now"] = frame.chat_list
    seen.clear()
    assert activate(frame, True) and seen == []
    focus["now"] = None
    assert activate(frame, True) and seen == []
    # A part hidden since is forgotten too.
    needs_you = frame.status_parts.get("needs_you")
    monkeypatch.setattr(needs_you, "IsShown", lambda: False)
    monkeypatch.setattr(needs_you, "SetFocus", lambda: seen.append(("focus", needs_you)))
    focus["now"] = needs_you
    assert activate(frame, False)
    focus["now"] = None
    seen.clear()
    assert activate(frame, True) and seen == []
    # Windows' own file picker leaves no wx control focused as it takes the
    # window's activation: the part comes from where Alt+I was pressed.
    monkeypatch.setattr(frame, "_attachment_key", lambda info: info.cli_session_id)
    monkeypatch.setattr(frame, "_feedback", lambda *a, **k: None)
    chosen = {"answer": wx.ID_CANCEL}

    class Picker:
        def __init__(self, *a, **k):
            pass

        def ShowModal(self):
            focus["now"] = None
            assert activate(frame, False)
            seen.clear()
            assert not activate(frame, True)
            assert seen == [("focus", frame.status_text)]
            return chosen["answer"]

        def GetPaths(self):
            return ["C:\\notes.txt"]

        def Destroy(self):
            pass

    monkeypatch.setattr(wx, "FileDialog", Picker)
    # The real one: ``seen`` puts a stand-in on the frame.
    type(frame).on_attach_files(frame, return_to=frame.status_text)
    assert seen[-1] == ("focus", frame.status_text) and frame._status_focus is None
    chosen["answer"] = wx.ID_OK
    type(frame).on_attach_files(frame, return_to=frame.status_text)
    assert seen[-1] == ("focus", frame.reply_text)
    # Activated while the picker is still open (#103): Windows has the window
    # disabled, though wx may not know it. The part is kept, wx's handling
    # runs, and the picker is brought forward.
    frame._status_focus = frame.status_text
    monkeypatch.setattr(platform_paths, "window_enabled", lambda hwnd: False)
    raised = []
    monkeypatch.setattr(platform_paths, "bring_last_popup_forward",
                        lambda hwnd: raised.append(hwnd) or True)
    monkeypatch.setattr("thechatplace.ui.main_frame._active_top_level", lambda: frame)
    seen.clear()
    assert activate(frame, True) and seen == []
    assert frame._status_focus is frame.status_text
    frame._raise_open_modal()
    assert raised == [frame.GetHandle()]
    monkeypatch.setattr(platform_paths, "window_enabled", lambda hwnd: True)
    frame._status_focus = None


@pytest.mark.skipif(wx.Platform != "__WXMSW__", reason="Windows' file picker")
def test_back_from_the_picker_the_focus_is_never_left_on_nothing(frame, env, monkeypatch, seen):
    """#933's review: with nothing given the focus as the picker closes, it
    must go somewhere that can take it: not a control disabled or hidden
    meanwhile."""
    open_chat(frame, "Hub probe")
    monkeypatch.setattr(frame, "_later", lambda *a, **k: None)

    class Picker:
        def __init__(self, *a, **k):
            pass

        def ShowModal(self):
            return wx.ID_CANCEL

        def Destroy(self):
            pass

    monkeypatch.setattr(wx, "FileDialog", Picker)
    monkeypatch.setattr(frame.stop_btn, "IsEnabled", lambda: False)  # a turn ended meanwhile
    seen.clear()
    type(frame).on_attach_files(frame, return_to=frame.stop_btn)
    assert seen == [("focus", frame.reply_text)]
    seen.clear()
    monkeypatch.setattr(frame.own_reply, "IsShown", lambda: False)  # can't be replied to now
    # Nothing has the focus as the picker closes (the list control focuses
    # only a list that hasn't it, #876).
    monkeypatch.setattr(wx.Window, "FindFocus", staticmethod(lambda: None))
    type(frame).on_attach_files(frame, return_to=frame.stop_btn)
    assert [s for s in seen if s[0] == "focus"] == [("focus", frame.session_list)]
