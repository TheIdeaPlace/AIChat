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
    real = frame.session_list.SetSelection
    monkeypatch.setattr(frame.session_list, "SetSelection",
                        lambda row: (told.append(("row", row)), real(row)))
    return told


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
def test_alt_l_m_and_y_move_the_focus_from_everywhere_in_an_own_chat(frame, env, monkeypatch, seen):
    open_chat(frame, "Hub probe")
    for place in places(frame):
        for letter, target in (("l", frame.session_list), ("m", frame.chat_list),
                               ("y", frame.reply_text)):
            seen.clear()
            env["feedback"].clear()
            assert alt(frame, monkeypatch, place, letter), (place, letter)
            assert ("focus", target) in seen, (place, letter, seen)
            assert not [s for s in seen if s[0] == "pressed"]
            assert env["feedback"] == [], (place, letter)


@windows_and_linux
def test_a_buttons_key_presses_it_and_the_focus_stays(frame, env, monkeypatch, seen):
    open_chat(frame, "Hub probe")
    for letter, button in (("d", frame.send_btn), ("p", frame.stop_btn),
                           ("o", frame.commands_btn), ("i", frame.attach_btn),
                           ("n", frame.new_btn), ("r", frame.refresh_btn)):
        for place in places(frame):
            seen.clear()
            assert alt(frame, monkeypatch, place, letter), (place, letter)
            assert seen == [("pressed", button)], (place, letter, seen)


@windows_and_linux
def test_a_read_only_chats_buttons_and_what_the_rest_say(frame, env, monkeypatch, seen):
    open_chat(frame, "Blocked one")
    assert frame.desktop_reply.IsShown() and not frame.own_reply.IsShown()
    no_box = frame.no_reply_box_text()
    for place in places(frame):
        for letter, button in (("i", frame.reply_claude_btn), ("e", frame.continue_btn)):
            seen.clear()
            assert alt(frame, monkeypatch, place, letter)
            assert seen == [("pressed", button)], (place, letter, seen)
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
            assert alt(frame, monkeypatch, place, letter)
            assert seen == [] and env["feedback"] == ["No session loaded."], (place, letter)
        # New Session and Refresh are always there.
        seen.clear()
        assert alt(frame, monkeypatch, place, "n")
        assert seen == [("pressed", frame.new_btn)]


@windows_and_linux
def test_in_express_alt_m_is_its_list_and_alt_y_says_where_to_reply(frame, env, monkeypatch, seen):
    frame._express_set(True, say=False)
    settle(frame)
    frame.session_list.SetSelection(frame._list_keys.index(EXPRESS_KEY))
    frame.on_open_session()
    assert frame._express_open and frame._open is None
    seen.clear()
    assert alt(frame, monkeypatch, frame.chat_list, "m")
    assert ("focus", frame.chat_list) in seen
    env["feedback"].clear()
    assert alt(frame, monkeypatch, frame.chat_list, "y")
    assert env["feedback"] == [window_keys.EXPRESS_NO_REPLY_LINE]
    # Alt+L: Express's row, from another one.
    frame.session_list.SetSelection(
        next(i for i, key in enumerate(frame._list_keys) if key != EXPRESS_KEY))
    seen.clear()
    assert alt(frame, monkeypatch, frame.chat_list, "l")
    assert ("row", frame._list_keys.index(EXPRESS_KEY)) in seen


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
    open_chat(frame, "Blocked one")
    monkeypatch.setattr(wx.KeyEvent, "IsAutoRepeat", lambda self: True)
    env["feedback"].clear()
    assert alt(frame, monkeypatch, frame.chat_list, "y")
    assert alt(frame, monkeypatch, frame.chat_list, "i")
    assert env["feedback"] == [] and seen == []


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
def test_alt_l_lands_on_the_open_chats_row_from_everywhere(frame, env, monkeypatch, seen):
    row = open_chat(frame, "Hub probe")
    for place in places(frame):
        away(frame, seen, row)
        assert alt(frame, monkeypatch, place, "l"), place
        # One selection, then the focus: it's read once, on that row.
        assert seen == [("row", row), ("focus", frame.session_list)], (place, seen)
        assert frame.session_list.GetSelection() == row
        seen.clear()
        # There already: nothing is selected again, so nothing's read again.
        assert alt(frame, monkeypatch, place, "l"), place
        assert seen == [("focus", frame.session_list)], place


@windows_and_linux
def test_alt_l_in_a_read_only_chat_too(frame, env, monkeypatch, seen):
    row = open_chat(frame, "Blocked one")
    away(frame, seen, row)
    assert alt(frame, monkeypatch, frame.chat_list, "l")
    assert frame.session_list.GetSelection() == row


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
def test_alt_l_puts_windows_caret_right(frame, env, monkeypatch, seen):
    """bld13: the open chat's row was selected, with Windows' caret on the row
    below, which is what was read, as "not selected"."""
    if wx.Platform != "__WXMSW__":
        pytest.skip("Windows' list box caret")
    row = open_chat(frame, "Hub probe")
    monkeypatch.setattr(platform_paths, "list_box_caret", lambda hwnd: row + 1)
    seen.clear()
    assert alt(frame, monkeypatch, frame.chat_list, "l")
    assert seen[0] == ("row", row)


@windows_and_linux
def test_go_to_sessions_still_goes_to_the_row_you_were_on(frame, env, monkeypatch, seen):
    row = open_chat(frame, "Hub probe")
    other = away(frame, seen, row)
    frame.focus_sessions()
    assert seen == [("focus", frame.session_list)]
    assert frame.session_list.GetSelection() == other
