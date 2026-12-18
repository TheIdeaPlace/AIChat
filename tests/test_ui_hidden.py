"""The window's logic, exercised on a frame that is never shown.

No window appears on screen: the frame is created hidden and destroyed at the
end, and speech is replaced by a recorder. The real look and sound with JAWS
and NVDA is checked by hand (see DEVELOPING.md).
"""
import ctypes
import dataclasses
import datetime
import json
import os
import sys
import threading
import time

import pytest

from thechatplace.ui_text import key_name

wx = pytest.importorskip("wx")

from thechatplace import announce, hub, platform_paths, speech  # noqa: E402
from thechatplace.claude_cli import REMOTE_WAKE, TurnEvent  # noqa: E402
from thechatplace.own_store import OwnSession, OwnSessionStore  # noqa: E402
from thechatplace.providers import copilot_runtime  # noqa: E402
from thechatplace.scheduled_waits import Wait  # noqa: E402
from thechatplace.sessions import IDLE, NEEDS_YOU  # noqa: E402

from records import (assistant_block, lines, text_block, tool_result, tool_use_block,  # noqa: E402
                     user_text)
from markers import atk, msaa, voiceover, windows_layout, windows_paths  # noqa: E402
from old_views import show_view  # noqa: E402
from thechatplace import session_filter as sf  # noqa: E402
import fake_env  # noqa: E402
from fake_env import (FAKE_COMMANDS, FakeRunner, add_desktop, add_transcript,  # noqa: E402,F401
                      now_ms, pump, status_field)


def test_window_close_starts_provider_cleanup_off_ui_thread(frame):
    from thechatplace.session_controller import SessionController

    entered, release = threading.Event(), threading.Event()
    threads = []

    class Backend:
        provider_id = "codex"

        def close(self):
            threads.append(threading.current_thread())
            entered.set()
            assert release.wait(5)

    class CloseEvent:
        skipped = False

        def CanVeto(self):
            return False

        def Skip(self):
            self.skipped = True

    frame.sessions = SessionController([Backend()])
    event = CloseEvent()
    try:
        frame._on_close(event)
        assert event.skipped
        assert entered.wait(2)
        assert threads == [frame._provider_cleanup]
        assert threads[0] is not threading.current_thread()
        assert not threads[0].daemon
        frame._close_providers()
        assert len(threads) == 1
    finally:
        release.set()
        frame._provider_cleanup.join(5)
    assert not frame._provider_cleanup.is_alive()
    assert not frame._provider_cleanup_failed


def test_provider_cleanup_failure_does_not_skip_other_backends(frame):
    from thechatplace.session_controller import SessionController

    closed = []

    class Backend:
        def __init__(self, provider_id):
            self.provider_id = provider_id

        def close(self):
            closed.append(self.provider_id)
            if self.provider_id == "codex":
                raise RuntimeError("private backend diagnostic")

    frame.sessions = SessionController([Backend("codex"), Backend("claude")])
    frame._close_providers()
    frame._provider_cleanup.join(5)
    assert not frame._provider_cleanup.is_alive()
    assert closed == ["codex", "claude"]
    assert frame._provider_cleanup_failed


def test_stale_provider_refresh_and_recovery_do_not_announce_finished_chat(frame, monkeypatch):
    from thechatplace.sessions import IDLE, WORKING, SessionInfo
    from thechatplace.ui import main_frame

    settle(frame)
    codex = SessionInfo("external", "codex:one", "Codex chat", "", "one",
                        provider="codex", state=IDLE)
    snapshots = [hub.Snapshot(sessions=[codex], stale_providers={"codex"}),
                 hub.Snapshot(sessions=[codex])]
    frame._previous_states = {codex.key: WORKING}
    frame._first_snapshot = False
    frame.speech.announce_all_sessions = True
    replies = []
    monkeypatch.setattr(frame.sessions, "collect", lambda *args, **kwargs: snapshots.pop(0))
    monkeypatch.setattr(frame.sessions, "last_reply", lambda info: replies.append(info.key) or "Done")
    frame.refresh_sessions()
    assert pump(lambda: not frame._snapshot_busy)
    assert codex.key not in frame._previous_states
    frame.refresh_sessions()
    assert pump(lambda: not frame._snapshot_busy)
    assert frame._previous_states == {codex.key: IDLE}
    assert replies == []


def test_reader_factory_runs_off_ui_thread_and_preserves_backend_speaker(frame, monkeypatch):
    from thechatplace.transcript import ASSISTANT, ChatMessage, Transcript
    from thechatplace.session_controller import SessionController

    threads = []

    class Reader:
        transcript = Transcript(messages=[ChatMessage(ASSISTANT, "A reply", key="reply",
                                                     assistant_name="Codex")])

        def refresh(self):
            return True

    class Backend:
        provider_id = "codex"

        def open_reader(self, info):
            threads.append(threading.current_thread())
            return Reader()

    # Use the controller without opening a foreign session's Claude-specific
    # reply UI: this tests the read boundary while that UI is still being built.
    frame.sessions = SessionController([Backend()])
    frame._open = dataclasses.replace(frame._snapshot.sessions[0], provider="codex")
    frame._reader = None
    frame._chat_loaded = False
    frame._refresh_chat()
    assert pump(lambda: frame._chat_loaded and not frame._reader_busy)
    assert threads and threads[0] is not threading.main_thread()
    assert frame._chat_messages[0].label == "Codex"


def test_unloaded_export_uses_backend_availability_not_claude_files(frame, monkeypatch):
    from thechatplace.session_controller import SessionController

    class Backend:
        provider_id = "codex"

        def has_history(self, info):
            return True

    frame.sessions = SessionController([Backend()])
    info = dataclasses.replace(frame._snapshot.sessions[0], provider="codex")
    assert info.transcript_path() is None
    assert frame._export_source(info) == (None, info)


@pytest.mark.parametrize("missing", [False, True])
def test_switch_session_while_reader_factory_is_blocked(frame, monkeypatch, missing):
    from thechatplace.transcript import ASSISTANT, ChatMessage, Transcript

    entered, release = threading.Event(), threading.Event()
    first, second = frame._snapshot.sessions[:2]

    class Reader:
        def __init__(self, text):
            self.transcript = Transcript(messages=[ChatMessage(ASSISTANT, text, key=text)])

        def refresh(self):
            return True

    def open_reader(info):
        if info.key == first.key:
            entered.set()
            assert release.wait(5)
            return None if missing else Reader("Stale reply")
        return Reader("Current reply")

    monkeypatch.setattr(frame.sessions, "open_reader", open_reader)
    frame._open = first
    frame._reader = None
    frame._refresh_chat()
    try:
        assert entered.wait(5)
        frame._open = second
        frame._open_generation += 1
        frame._reader = None
        frame._chat_loaded = False
        frame._refresh_chat()  # busy: the old callback must schedule this load
    finally:
        release.set()
    assert pump(lambda: frame._chat_loaded and not frame._reader_busy)
    assert [m.text for m in frame._chat_messages] == ["Current reply"]
    assert frame._reader.transcript.last_reply().text == "Current reply"


@pytest.fixture
def env(tmp_path, monkeypatch, app):
    return fake_env.install(tmp_path, monkeypatch.setattr)


def settle(frame):
    """Let any background list refresh land."""
    pump(lambda: not frame._snapshot_busy and frame._pending_refresh is None)


@pytest.fixture
def frame(env):
    from thechatplace.ui.main_frame import MainFrame
    add_desktop(env, "local_a", "cli-a", "Quiet one")
    add_desktop(env, "local_b", "cli-b", "Blocked one",
                postTurnSummary={"status_category": "blocked", "needs_action": "Pick a name"})
    store = OwnSessionStore(env["tmp"] / "own.json")
    store.add(OwnSession("own-1", "Hub probe", "C:\\G\\Scratch", last_activity_ms=now_ms()))
    window = MainFrame(store=store, check_updates_at_start=False)
    assert not window.IsShown()
    assert pump(lambda: window.session_list.GetCount() == 3)
    yield window
    # Every timer stopped, as closing does: a delayed call left running (the
    # sign-in check, 4 seconds in) would fire into this destroyed window
    # during a later test, which crashes wx on a Mac.
    fake_env.close_frame(window)


def messages_state(frame):
    """What the messages list says about its chat (#870): its description,
    never its name ("idle, read-only"; "working, on the default model")."""
    from thechatplace.ui.a11y import list_state
    return list_state(frame.chat_list)


def select(frame, title):
    for i in range(frame.session_list.GetCount()):
        if frame.session_list.GetString(i).startswith(title):
            frame.session_list.SetSelection(i)
            return i
    raise AssertionError(f"{title} not in list")


@pytest.fixture
def fake_runner(monkeypatch):
    from thechatplace.ui import main_frame
    FakeRunner.instances = []
    monkeypatch.setattr(main_frame, "TurnRunner", FakeRunner)
    monkeypatch.setattr(platform_paths, "find_claude",
                        lambda: platform_paths.ClaudeLookup("claude.exe"))
    return FakeRunner


# -- list ------------------------------------------------------------------------------


def test_list_order_and_lines(frame):
    items = list(frame.session_list.GetStrings())
    assert items[0].startswith("Blocked one, Claude, Repo, needs you: Pick a name")
    assert items[1].startswith("Hub probe, Claude, Claude subscription, Scratch, idle")
    assert items[1].endswith("Chat Place session")
    assert items[2].startswith("Quiet one, Claude, Repo, idle, active 1 minute ago")
    assert frame.session_list.GetSelection() == 0


def test_refresh_keeps_selection_on_same_session(frame, env):
    select(frame, "Quiet one")
    add_desktop(env, "local_c", "cli-c", "Newcomer",
                postTurnSummary={"status_category": "blocked"})
    frame.refresh_sessions(force=True)
    assert pump(lambda: frame.session_list.GetCount() == 4)
    assert frame.session_list.GetStringSelection().startswith("Quiet one")


def _caret_with_selection(listbox) -> bool:
    """Windows' caret (the row a screen reader reads, #822) is on the selected
    row; there's no such caret elsewhere."""
    caret = platform_paths.list_box_caret(listbox.GetHandle())
    return caret is None or caret == listbox.GetSelection()


def test_a_session_gone_from_above_leaves_the_caret_on_yours(frame, env, monkeypatch):
    """#822: Windows moves the selection with its row when a row above it is
    deleted, but not the caret, so Enter and the screen reader meant
    different sessions. A refresh in place and Hide (_leave_list) alike."""
    monkeypatch.setattr(wx.Window, "FindFocus", staticmethod(lambda: frame.session_list))
    monkeypatch.setattr(frame, "refresh_sessions", lambda **kwargs: None)
    by_key = {s.key: s for s in frame._snapshot.sessions}
    rows = [by_key[k] for k in frame._list_keys]
    assert len(rows) == 3
    frame.session_list.SetSelection(2)
    mine = frame._list_keys[2]
    frame._write_session_rows(rows[1:], keep_order=True)
    assert frame._list_keys == [r.key for r in rows[1:]]
    assert frame._list_keys[frame.session_list.GetSelection()] == mine
    assert _caret_with_selection(frame.session_list)
    frame._leave_list(rows[1])
    assert frame._list_keys == [mine] and frame.session_list.GetSelection() == 0
    assert _caret_with_selection(frame.session_list)


def test_a_message_added_above_your_queued_one_leaves_the_caret_on_it(frame, env, monkeypatch):
    """#822: new messages go in above the queued ones; on a queued one, the
    caret was left on the row it was, a message, while Enter meant yours."""
    from thechatplace.transcript import ASSISTANT, QUEUED, ChatMessage
    _load_code(frame, env)
    queued = [ChatMessage(QUEUED, "Next thing", key="queued:a:0")]
    monkeypatch.setattr(frame, "_queued_rows", lambda: list(queued))
    frame._rebuild_chat_list()
    frame.chat_list.SetSelection(3)
    frame._chat_messages.append(ChatMessage(ASSISTANT, "One more.", key="m-new"))
    frame._rebuild_chat_list()
    assert frame.chat_list.GetCount() == 5
    assert frame._chat_keys[frame.chat_list.GetSelection()] == "queued:a:0"
    assert _caret_with_selection(frame.chat_list)


def test_the_lists_wait_while_a_menu_is_open(frame, env, monkeypatch):
    """#826: a refresh landing while a menu is open could take the selection
    to the next chat, and the command chosen would act on that one. The lists
    are brought up to date once every menu has closed."""
    select(frame, "Quiet one")
    before = list(frame.session_list.GetStrings())
    frame._on_menu_open_close(wx.MenuEvent(wx.wxEVT_MENU_OPEN), True)
    add_desktop(env, "local_c", "cli-c", "Newcomer",
                postTurnSummary={"status_category": "blocked"})
    frame.refresh_sessions(force=True)
    settle(frame)
    assert list(frame.session_list.GetStrings()) == before
    assert frame.session_list.GetStringSelection().startswith("Quiet one")
    frame._on_menu_open_close(wx.MenuEvent(wx.wxEVT_MENU_CLOSE), False)
    assert pump(lambda: frame.session_list.GetCount() == 4)
    assert frame.session_list.GetStringSelection().startswith("Quiet one")
    # A context menu holds them too, and lets go once its command has run.
    seen = []

    def choose(menu, position):
        add_desktop(env, "local_d", "cli-d", "Later one")
        frame.refresh_sessions()
        settle(frame)
        seen.append(frame.session_list.GetCount())
        return wx.ID_NONE
    monkeypatch.setattr(frame.session_list, "GetPopupMenuSelectionFromUser", choose)
    frame._on_session_menu()
    assert seen == [4] and frame._popups_open == 0
    assert pump(lambda: frame.session_list.GetCount() == 5)


def test_focused_list_keeps_its_order_until_f5(frame, env, monkeypatch):
    monkeypatch.setattr(wx.Window, "FindFocus", staticmethod(lambda: frame.session_list))
    select(frame, "Quiet one")
    before = [s.split(",")[0] for s in frame.session_list.GetStrings()]
    # Quiet one now needs Kelly, which would sort it first.
    add_desktop(env, "local_a", "cli-a", "Quiet one",
                postTurnSummary={"status_category": "blocked", "needs_action": "Look"})
    add_desktop(env, "local_d", "cli-d", "Brand new")
    frame.refresh_sessions()
    assert pump(lambda: frame.session_list.GetCount() == 4)
    settle(frame)
    rows = [s.split(",")[0] for s in frame.session_list.GetStrings()]
    assert rows == before + ["Brand new"]           # nothing moved, new one at the end
    assert frame.session_list.GetStringSelection().startswith("Quiet one, Claude, Repo, needs you")
    frame.refresh_sessions(force=True, resort=True)  # F5
    assert pump(lambda: frame.session_list.GetString(0).startswith("Quiet one"))
    assert frame.session_list.GetStringSelection().startswith("Quiet one")


def test_focused_list_removes_vanished_rows_in_place(frame, env, monkeypatch):
    monkeypatch.setattr(wx.Window, "FindFocus", staticmethod(lambda: frame.session_list))
    index = select(frame, "Hub probe")
    frame.store.remove("own-1")
    frame.refresh_sessions()
    assert pump(lambda: frame.session_list.GetCount() == 2)
    assert frame.session_list.GetSelection() == min(index, 1)


# -- session view ----------------------------------------------------------------------


def tab_order(frame):
    """The focusable controls in Tab order, as the window would visit them."""
    order = []

    def walk(window):
        for child in window.GetChildren():
            if isinstance(child, wx.TopLevelWindow) or not child.IsShown():
                continue
            if isinstance(child, wx.Panel):
                walk(child)  # a container: its controls are the Tab stops
            elif child.AcceptsFocusFromKeyboard() and child.IsEnabled():
                order.append(child)
            else:
                walk(child)
    walk(frame)
    return order


def test_desktop_session_loads_in_the_same_window(frame, env):
    frame.speech.full_messages_in_list = False  # rows are first lines (#799)
    add_transcript(env, "C:\\G\\Repo", "cli-a", [
        user_text("Please check the build"),
        assistant_block(text_block("It passes.\nAll green."), "m1"),
    ])
    select(frame, "Quiet one")
    frame.on_open_session()
    assert pump(lambda: frame.chat_list.GetCount() == 2 and frame._chat_loaded)
    assert list(frame.chat_list.GetStrings()) == ["You: Please check the build",
                                                  "Claude: It passes."]
    assert frame.chat_list.GetSelection() == 1
    # The session list is still there, on the same session.
    assert frame.session_list.IsShown()
    assert frame.session_list.GetStringSelection().startswith("Quiet one")
    assert not frame.own_reply.IsShown() and frame.desktop_reply.IsShown()
    # The list's label is its accessible name; state and read-only are its
    # description (#870).
    assert frame.messages_label.GetLabel() == "&Messages in Quiet one:"
    assert frame.chat_list.GetName() == "Messages in Quiet one"
    assert messages_state(frame) == "idle, read-only"
    assert env["feedback"][-1] == "Loaded Quiet one, 2 messages."
    frame.on_send()  # must do nothing for a desktop session
    assert frame._runners == {}
    frame.on_open_in_claude()
    assert env["opened"] == ["claude://claude.ai/epitaxy/local_a"]
    assert env["feedback"][-1] == "Opened Quiet one in Claude."


def test_tab_order_own_session(frame):
    select(frame, "Hub probe")
    frame.on_open_session()
    order = tab_order(frame)
    assert order == [frame.session_list, frame.chat_list, frame.reply_text, frame.send_btn,
                     frame.stop_btn, frame.commands_btn, frame.attach_btn, frame.activity_check,
                     frame.new_btn, frame.refresh_btn]
    frame._runners["own-1"] = FakeRunner([], "", "", None)
    frame._update_send_state()
    # Issue #175: a running turn doesn't move anything. Tab, Enter from the
    # reply box is Send, never Stop.
    assert tab_order(frame) == order


def test_tab_order_desktop_session_puts_the_note_where_the_reply_box_is(frame):
    select(frame, "Quiet one")
    frame.on_open_session()
    order = tab_order(frame)
    assert order == [frame.session_list, frame.chat_list, frame.desktop_note,
                     frame.reply_claude_btn, frame.continue_btn, frame.activity_check,
                     frame.new_btn, frame.refresh_btn]


def test_nothing_loaded_at_start(frame):
    assert frame._open is None
    assert frame.chat_list.GetString(0).startswith("No session loaded")
    assert not frame.own_reply.IsShown() and not frame.desktop_reply.IsShown()


def test_arrowing_the_session_list_does_not_load(frame):
    select(frame, "Quiet one")
    frame.session_list.SetSelection(0)
    wx.GetApp().ProcessPendingEvents()
    assert frame._open is None


def test_escape_and_ctrl_shortcuts_move_between_the_three_parts(frame, monkeypatch):
    select(frame, "Hub probe")
    frame.on_open_session()
    focused = []
    for name in ("session_list", "chat_list", "reply_text", "desktop_note"):
        control = getattr(frame, name)
        monkeypatch.setattr(control, "SetFocus",
                            lambda n=name: focused.append(n), raising=False)
    frame.focus_sessions()
    frame.focus_messages()
    frame.focus_reply()
    assert focused == ["session_list", "chat_list", "reply_text"]
    # Escape from the reply box goes to the session list, still on Hub probe.
    monkeypatch.setattr(wx.Window, "FindFocus", staticmethod(lambda: frame.reply_text))
    event = wx.KeyEvent(wx.wxEVT_CHAR_HOOK)
    event.SetKeyCode(wx.WXK_ESCAPE)
    frame._on_char_hook(event)
    assert focused[-1] == "session_list"
    assert frame.session_list.GetStringSelection().startswith("Hub probe")
    assert frame._open is not None  # still loaded


def test_enter_on_a_message_opens_its_full_text_and_returns_to_it(frame, env, monkeypatch):
    from thechatplace.ui import main_frame
    add_transcript(env, "C:\\G\\Repo", "cli-a", [
        user_text("First"), assistant_block(text_block("Line one\nLine two"), "m1"),
        user_text("Third")])
    select(frame, "Quiet one")
    frame.on_open_session()
    assert pump(lambda: frame._chat_loaded)
    frame.chat_list.SetSelection(1)
    shown = []

    class FakeMessageDialog:
        def __init__(self, parent, label, text):
            shown.append((label, text))

        def ShowModal(self):
            return wx.ID_CANCEL  # Escape

        def Destroy(self):
            pass
    monkeypatch.setattr(main_frame, "MessageDialog", FakeMessageDialog)
    monkeypatch.setattr(wx.Window, "FindFocus", staticmethod(lambda: frame.chat_list))
    event = wx.KeyEvent(wx.wxEVT_CHAR_HOOK)
    event.SetKeyCode(wx.WXK_RETURN)
    frame._on_char_hook(event)
    assert shown == [("Claude", "Line one\nLine two")]
    assert frame.chat_list.GetSelection() == 1  # same message


def test_return_on_a_focused_button_presses_it_on_a_mac(frame, monkeypatch):
    # On a Mac, Return on Send did nothing; only Space pressed it.
    monkeypatch.setattr(wx, "Platform", "__WXMAC__")
    pressed = []
    for button in (frame.send_btn, frame.attach_btn):
        button.Bind(wx.EVT_BUTTON, lambda e, b=button: pressed.append(b))

    def press(focus, key=wx.WXK_RETURN, shift=False):
        monkeypatch.setattr(wx.Window, "FindFocus", staticmethod(lambda: focus))
        event = wx.KeyEvent(wx.wxEVT_CHAR_HOOK)
        event.SetKeyCode(key)
        event.SetShiftDown(shift)
        frame._on_char_hook(event)
        return event.GetSkipped()

    assert not press(frame.send_btn) and pressed == [frame.send_btn]
    assert not press(frame.attach_btn, wx.WXK_NUMPAD_ENTER) and pressed[-1] is frame.attach_btn
    assert press(frame.send_btn, shift=True) and len(pressed) == 2  # modified: left alone
    monkeypatch.setattr(wx, "Platform", "__WXMSW__")
    press(frame.send_btn)
    assert len(pressed) == 2  # Windows presses the button itself


def test_message_dialog_is_a_labelled_read_only_rich_edit(frame):
    from thechatplace.ui.dialogs import MessageDialog
    dialog = MessageDialog(frame, "Claude", "Line one\nLine two")
    try:
        assert dialog.text.GetValue() == "Line one\nLine two"
        assert not dialog.text.IsEditable()
        assert dialog.text.GetWindowStyle() & wx.TE_RICH2
        assert dialog.text.GetName() == "Claude"
        assert dialog.GetEscapeId() == wx.ID_CANCEL
    finally:
        dialog.Destroy()


def test_live_refresh_keeps_the_selected_message(frame, env):
    path = add_transcript(env, "C:\\G\\Repo", "cli-a", [
        user_text("Go"), assistant_block(text_block("Line one\nLine two"), "m1")])
    select(frame, "Quiet one")
    frame.on_open_session()
    assert pump(lambda: frame._chat_loaded)
    frame.chat_list.SetSelection(0)
    with open(path, "a", encoding="utf-8") as handle:
        handle.write(json.dumps(assistant_block(text_block("Line three"), "m1")) + "\n")
        handle.write(json.dumps(user_text("Another")) + "\n")
    frame._refresh_chat()
    assert pump(lambda: frame.chat_list.GetCount() == 3)
    assert frame.chat_list.GetSelection() == 0


def test_needs_you_state_is_in_the_lists_description(frame):
    select(frame, "Blocked one")
    frame.on_open_session()
    assert messages_state(frame) == "needs you: Pick a name, read-only"
    assert frame.chat_list.GetName() == "Messages in Blocked one"


def test_new_message_in_open_session_is_announced(frame, env):
    path = add_transcript(env, "C:\\G\\Repo", "cli-a", [user_text("Go")])
    select(frame, "Quiet one")
    frame.on_open_session()
    assert pump(lambda: frame._chat_loaded)
    frame.chat_list.SetSelection(0)
    with open(path, "a", encoding="utf-8") as handle:
        handle.write(json.dumps(assistant_block(text_block("Finished the job."), "m2")) + "\n")
    frame._refresh_chat()
    assert pump(lambda: frame.chat_list.GetCount() == 2)
    assert env["spoken"][-1] == "Quiet one replied. Finished the job."
    assert frame.chat_list.GetSelection() == 0  # the reader stays put


def test_missing_transcript_says_so(frame):
    select(frame, "Blocked one")
    frame.on_open_session()
    assert pump(lambda: frame._chat_loaded)
    assert frame.chat_list.GetString(0).startswith("No transcript")


def test_tool_activity_toggle_keeps_the_place(frame, env):
    frame.speech.full_messages_in_list = False  # rows are first lines (#799)
    add_transcript(env, "C:\\G\\Repo", "cli-a", [
        user_text("q"),
        assistant_block(tool_use_block("Bash", {"command": "ls"}, "t1"), "m1"),
        assistant_block(text_block("done"), "m2"),
        user_text("thanks"),
    ])
    select(frame, "Quiet one")
    frame.on_open_session()
    assert pump(lambda: frame._chat_loaded)
    assert frame.chat_list.GetCount() == 3
    frame.chat_list.SetSelection(0)  # "You: q"
    frame._set_activity(True)
    assert list(frame.chat_list.GetStrings()) == ["You: q", "Tool: Bash: ls",
                                                  "Claude: done", "You: thanks"]
    assert frame.chat_list.GetStringSelection() == "You: q"
    assert env["feedback"][-1] == "Tool activity shown in Quiet one."
    frame.chat_list.SetSelection(1)  # on the tool call, then hide tools
    frame._set_activity(False)
    assert frame.chat_list.GetCount() == 3
    assert frame.chat_list.GetStringSelection() == "You: q"  # nearest before it


def test_tool_activity_is_each_sessions_own_and_remembered(frame, env):
    """#162: turning it on for one session leaves the others as they were,
    and it's back on when the session is loaded again, even after a restart."""
    from thechatplace.hidden import ToolActivityStore
    add_transcript(env, "C:\\G\\Repo", "cli-a", [
        user_text("q"), assistant_block(tool_use_block("Bash", {"command": "ls"}, "t1"), "m1"),
        assistant_block(text_block("done"), "m2")])
    select(frame, "Quiet one")
    frame.on_open_session()
    assert pump(lambda: frame._chat_loaded)
    frame._set_activity(True)
    assert frame.chat_list.GetCount() == 3
    quiet = frame._open.key
    select(frame, "Hub probe")
    frame.on_open_session()
    assert not frame._show_activity
    assert not frame.activity_item.IsChecked() and not frame.activity_check.GetValue()
    select(frame, "Quiet one")
    frame.on_open_session()
    assert pump(lambda: frame._chat_loaded)
    assert frame._show_activity and frame.activity_item.IsChecked()
    assert frame.activity_check.GetValue()
    assert frame.chat_list.GetCount() == 3  # the tool call is shown again
    assert ToolActivityStore().keys() == [quiet]  # kept on disk for next time
    frame._set_activity(False)
    assert ToolActivityStore().keys() == []
    assert env["feedback"][-1] == "Tool activity hidden in Quiet one."


def test_tool_activity_with_no_session_loaded_says_so(frame, env):
    frame._set_activity(True)
    assert not frame._show_activity and not frame.activity_item.IsChecked()
    assert not frame.activity_check.GetValue()
    assert env["feedback"][-1] == ("No session loaded. Show Tool Activity is set for "
                                   "each session.")


def test_tool_activity_from_the_menu_with_no_session_stays_unchecked(frame, env):
    """wx checks the item before the handler runs; the handler must win."""
    frame.activity_item.Check(True)
    frame.on_toggle_activity_menu(None)
    assert not frame.activity_item.IsChecked() and not frame.activity_check.GetValue()
    frame.activity_check.SetValue(True)
    frame.on_toggle_activity_check(None)
    assert not frame.activity_check.GetValue() and not frame.activity_item.IsChecked()


def test_unloading_a_session_unchecks_tool_activity(frame, env):
    select(frame, "Hub probe")
    frame.on_open_session()
    frame._set_activity(True)
    frame.unload_session()
    assert not frame._show_activity
    assert not frame.activity_item.IsChecked() and not frame.activity_check.GetValue()
    assert "own:own-1" in frame.tool_activity  # still kept for next time


def test_tool_activity_follows_a_session_given_a_new_id(frame, env, fake_runner):
    select(frame, "Hub probe")
    frame.on_open_session()
    frame._set_activity(True)
    frame.reply_text.SetValue("go")
    frame.on_send()
    frame._on_turn_event({"id": "own-1"}, "Hub probe",
                         TurnEvent("started", session_id="own-9"))
    assert frame.tool_activity.keys() == ["own:own-9"]
    assert frame._show_activity and frame.activity_check.GetValue()


def test_deleting_a_session_forgets_its_tool_activity(frame, env):
    add_transcript(env, "C:\\G\\Scratch", "own-1", [user_text("hi")])
    select(frame, "Hub probe")
    frame.on_open_session()
    frame._set_activity(True)
    frame.on_delete_permanently()  # MessageBox stub answers Yes
    assert "own:own-1" not in frame.tool_activity


def test_export_of_a_session_not_loaded_uses_its_own_tool_activity(frame, env, monkeypatch):
    add_transcript(env, "C:\\G\\Repo", "cli-a", [
        user_text("q"), assistant_block(tool_use_block("Bash", {"command": "ls"}, "t1"), "m1"),
        assistant_block(text_block("done"), "m2")])
    select(frame, "Quiet one")  # selected, not loaded
    target = env["tmp"] / "plain.md"
    _fake_save_dialog(monkeypatch, target)
    frame.on_export()
    assert pump(lambda: env["feedback"][-1].startswith("Exported"))
    assert "ls" not in target.read_text(encoding="utf-8")
    frame.tool_activity.add(frame._list_keys[frame.session_list.GetSelection()])
    target = env["tmp"] / "tools.md"
    _fake_save_dialog(monkeypatch, target)
    frame.on_export()
    assert pump(lambda: "tools.md" in env["feedback"][-1])
    assert "ls" in target.read_text(encoding="utf-8")


def test_tool_activity_that_cant_be_saved_still_shows_and_says_so(frame, env, monkeypatch):
    select(frame, "Hub probe")
    frame.on_open_session()

    def refuse(_key):
        raise OSError("disk full")
    monkeypatch.setattr(frame.tool_activity, "add", refuse)
    frame._set_activity(True)
    assert frame._show_activity
    assert env["feedback"][-1] == ("Tool activity shown in Hub probe. The Chat Place couldn't "
                                   "save this, so it won't be remembered.")


# -- own sessions ------------------------------------------------------------------------


def test_own_session_turn_finish_with_denials(frame, env):
    select(frame, "Hub probe")
    frame.on_open_session()
    assert frame.own_reply.IsShown() and not frame.desktop_reply.IsShown()
    frame._runners["own-1"] = FakeRunner([], "", "", None)
    frame._denials["own-1"] = []
    frame._on_turn_event({"id": "own-1"}, "Hub probe", TurnEvent(
        "finished", text="I couldn't write the file.",
        denials=["Write was refused: C:/x/probe.txt"]))
    assert frame._runners == {}
    session = frame.store.get("own-1")
    assert session.state == NEEDS_YOU and session.detail == "1 tool was refused"
    assert not session.unread  # it was open
    assert env["spoken"][-1] == ("Hub probe replied. I couldn't write the file. 1 tool was "
                                 "refused: Write was refused: C:/x/probe.txt")
    assert frame.send_btn.IsEnabled()


def test_open_in_claude_refused_for_own_session(frame, env):
    select(frame, "Hub probe")
    frame.on_open_in_claude()
    assert env["opened"] == []
    assert "started by The Chat Place" in env["boxes"][0]


def test_send_speaks_confirmation_and_one_turn_at_a_time(frame, env, fake_runner):
    select(frame, "Hub probe")
    frame.on_open_session()
    frame.reply_text.SetValue("Next step please")
    frame.on_send()
    runner = fake_runner.instances[0]
    assert runner.command[-2:] == ["--resume", "own-1"]
    assert (runner.cwd, runner.prompt) == ("C:\\G\\Scratch", "Next step please")
    assert env["feedback"][-1] == "Sent to Hub probe: Next step please."
    assert frame.send_btn.IsEnabled() and frame.stop_btn.IsEnabled()
    assert frame.turn_status.GetLabel() == "Claude is working (1 minute 15 seconds)."
    frame.reply_text.SetValue("again")
    frame.on_send()
    assert len(fake_runner.instances) == 1  # queued, not a second turn
    assert env["feedback"][-1] == "Queued for Hub probe: again."
    frame.on_turn_status()
    assert env["feedback"][-1] == ("Hub probe: 1 message queued. Claude has been working for "
                                   "1 minute 15 seconds, last starting.")


def test_send_refused_when_busy_elsewhere(frame, env, fake_runner, monkeypatch):
    (env["live"] / "4242.json").write_text(json.dumps(
        {"pid": 4242, "sessionId": "own-1", "status": "busy"}))
    original = hub.load_live_status
    monkeypatch.setattr(hub, "load_live_status",
                        lambda directory=None, alive=None, started=None: original(
                            directory, alive=lambda pid: True, started=lambda pid: None))
    frame.refresh_sessions(force=True)
    assert pump(lambda: "own-1" in frame._snapshot.live)
    select(frame, "Hub probe")
    frame.on_open_session()
    frame.reply_text.SetValue("hello")
    frame.on_send()
    assert fake_runner.instances == []
    assert "running somewhere else" in env["boxes"][-1]


def test_send_refused_for_a_desktop_id_even_in_own_store(frame, env, fake_runner):
    # A corrupted store claims a desktop session's id as its own.
    frame.store.add(OwnSession("cli-a", "Imposter", "C:\\G\\Repo", last_activity_ms=1))
    frame.refresh_sessions(force=True)
    assert pump(lambda: frame.session_list.GetCount() == 4)
    select(frame, "Imposter")
    frame.on_open_session()
    frame.reply_text.SetValue("hello")
    frame.on_send()
    assert fake_runner.instances == []
    assert "desktop app" in env["boxes"][-1]
    assert frame.reply_text.GetValue() == "hello"  # nothing lost


def test_first_turn_failure_restores_message_and_starts_again(frame, env, fake_runner):
    frame.store.add(OwnSession("new-1", "Fresh", "C:\\G\\Scratch", started=False,
                               last_activity_ms=now_ms(), model="sonnet"))
    frame.refresh_sessions(force=True)
    assert pump(lambda: frame.session_list.GetCount() == 4)
    select(frame, "Fresh")
    frame.on_open_session()
    assert frame.chat_list.GetName() == "Messages in Fresh"
    assert messages_state(frame) == "idle, on Sonnet"
    frame.reply_text.SetValue("Build the thing")
    frame.on_send()
    first = fake_runner.instances[0]
    assert "--session-id" in first.command and "--resume" not in first.command
    # Starting it again keeps the model too.
    assert first.command[first.command.index("--model") + 1] == "sonnet"
    assert frame.reply_text.GetValue() == ""
    # It fails before Claude ever created the session.
    frame._on_turn_event({"id": "new-1"}, "Fresh", TurnEvent(
        "failed", text="Claude exited (exit code 1). Not logged in.", is_error=True))
    assert frame.reply_text.GetValue() == "Build the thing"
    assert frame.send_btn.IsEnabled()
    frame.on_send()
    second = fake_runner.instances[1]
    assert "--session-id" in second.command and "--resume" not in second.command
    # This time it starts: the next send resumes.
    frame._on_turn_event({"id": "new-1"}, "Fresh", TurnEvent("started", session_id="new-1"))
    assert frame.store.get("new-1").started
    frame._on_turn_event({"id": "new-1"}, "Fresh", TurnEvent("finished", text="ok"))
    frame.reply_text.SetValue("more")
    frame.on_send()
    assert fake_runner.instances[2].command[-2:] == ["--resume", "new-1"]


def test_renamed_session_id_resets_the_reader(frame, env, fake_runner):
    select(frame, "Hub probe")
    frame.on_open_session()
    frame.reply_text.SetValue("go")
    frame.on_send()
    frame._reader = object()  # stand-in for a reader on the old id
    generation = frame._open_generation
    frame._on_turn_event({"id": "own-1"}, "Hub probe",
                         TurnEvent("started", session_id="own-9"))
    assert frame._reader is None and frame._open_generation == generation + 1
    assert frame._open.cli_session_id == "own-9" and "own-9" in frame._runners
    assert frame.store.get("own-9") is not None


def test_stop_cancels_and_stopped_turn_is_reported(frame, env, fake_runner):
    select(frame, "Hub probe")
    frame.on_open_session()
    frame.reply_text.SetValue("long job")
    frame.on_send()
    frame.on_stop()
    runner = fake_runner.instances[0]
    assert runner.cancelled
    assert env["feedback"][-1] == "Stopping."
    frame._on_turn_event({"id": "own-1"}, "Hub probe",
                         TurnEvent("failed", text="Stopped.", is_error=True))
    assert env["spoken"][-1] == "Hub probe: the turn failed. Stopped."
    assert frame.reply_text.GetValue() == ""  # Kelly stopped it: don't refill the box
    assert frame.send_btn.IsEnabled()


def test_close_during_turn_asks_and_stops(frame, env, fake_runner):
    select(frame, "Hub probe")
    frame.on_open_session()
    frame.reply_text.SetValue("long job")
    frame.on_send()
    event = wx.CloseEvent(wx.wxEVT_CLOSE_WINDOW)
    event.SetCanVeto(True)
    frame._on_close(event)
    assert "Quit anyway" in env["boxes"][-1]
    assert fake_runner.instances[0].cancelled
    assert frame._closing  # no context menu opens from here on


def _quit_during_a_turn(frame, fake_runner):
    """Quit with a turn running and a message queued behind it. Returns the
    chat's id."""
    select(frame, "Hub probe")
    frame.on_open_session()
    frame.reply_text.SetValue("long job")
    frame.on_send()
    session_id = frame._open.cli_session_id
    frame._queued[session_id] = ["queued behind it"]
    frame.store.update(session_id, last_activity_ms=1)
    event = wx.CloseEvent(wx.wxEVT_CLOSE_WINDOW)
    event.SetCanVeto(True)
    frame._on_close(event)
    assert fake_runner.instances[0].cancelled
    assert fake_runner.instances[0].joined is not None  # its last event gets queued
    return session_id


def test_a_turn_ending_as_the_app_quits_is_saved_and_starts_nothing(frame, env, fake_runner):
    # #545: this raised "Session controller closed", which lost the save. It
    # also must not reach the queued message: the quit question says it won't
    # be sent.
    session_id = _quit_during_a_turn(frame, fake_runner)
    frame._on_turn_event({"id": session_id}, "Hub probe",
                         TurnEvent("finished", text="Done.", session_id=session_id))
    assert len(fake_runner.instances) == 1
    assert session_id not in frame._runners
    saved = frame.store.get(session_id)
    assert saved.last_activity_ms > 1
    assert (saved.state, saved.detail) == (IDLE, "")


def test_a_turn_stopped_by_quitting_says_so_next_time(frame, env, fake_runner):
    session_id = _quit_during_a_turn(frame, fake_runner)
    frame._on_turn_event({"id": session_id}, "Hub probe",
                         TurnEvent("failed", text="Stopped.", session_id=session_id))
    assert len(fake_runner.instances) == 1
    saved = frame.store.get(session_id)
    assert saved.state == NEEDS_YOU and "Stopped" in saved.detail


def test_other_turn_events_while_quitting_do_nothing(frame, env, fake_runner):
    session_id = _quit_during_a_turn(frame, fake_runner)
    for kind in ("text", "tool", "steer_taken", "waiting"):
        frame._on_turn_event({"id": session_id}, "Hub probe",
                             TurnEvent(kind, text="More.", session_id=session_id))
    assert session_id in frame._runners
    assert frame.store.get(session_id).last_activity_ms == 1
    assert frame._queued[session_id] == ["queued behind it"]
    assert len(fake_runner.instances) == 1


def test_a_turn_starting_as_the_app_quits_saves_that_and_says_nothing(frame, env, fake_runner,
                                                                      monkeypatch):
    session_id = _quit_during_a_turn(frame, fake_runner)
    frame.store.update(session_id, started=False)
    said = []
    monkeypatch.setattr(frame, "_say_mcp_problems", lambda *a: said.append(a))
    monkeypatch.setattr(frame, "_check_model", lambda *a: said.append(a))
    frame._on_turn_event({"id": session_id}, "Hub probe",
                         TurnEvent("started", session_id=session_id))
    assert frame.store.get(session_id).started
    assert not said


def test_late_callbacks_after_quitting_reach_nothing_closed(frame, env, fake_runner, monkeypatch):
    _quit_during_a_turn(frame, fake_runner)
    frame.sessions.close()
    monkeypatch.setattr(frame._pool, "submit",
                        lambda *a, **k: pytest.fail("the pool is shut"))
    frame._update_send_state()
    frame.refresh_sessions(force=True)


def test_a_steered_message_not_taken_in_is_in_the_quit_question(frame, env, fake_runner):
    select(frame, "Hub probe")
    frame.on_open_session()
    frame.reply_text.SetValue("long job")
    frame.on_send()
    fake_runner.instances[0].steer("not that file")
    event = wx.CloseEvent(wx.wxEVT_CLOSE_WINDOW)
    event.SetCanVeto(True)
    frame._on_close(event)
    assert "messages still waiting will not be sent" in env["boxes"][-1]


def test_a_cancelled_quit_leaves_the_window_working(frame, env, fake_runner, monkeypatch):
    # Answering No to "Quit anyway?" keeps the window, so its menus must
    # still open: the closing flag is set only past the question.
    select(frame, "Hub probe")
    frame.on_open_session()
    frame.reply_text.SetValue("long job")
    frame.on_send()
    monkeypatch.setattr(wx, "MessageBox", lambda *a, **k: wx.NO)
    event = wx.CloseEvent(wx.wxEVT_CLOSE_WINDOW)
    event.SetCanVeto(True)
    frame._on_close(event)
    assert event.GetVeto() and not frame._closing
    assert not fake_runner.instances[0].cancelled
    assert frame._provider_cleanup is None
    # The synthetic runner has no transcript yet, but routing remains usable.
    assert frame.sessions.has_history(frame._open) is False


def test_store_write_failure_is_reported_and_send_state_still_updates(frame, env,
                                                                       monkeypatch):
    select(frame, "Hub probe")
    frame.on_open_session()
    frame._runners["own-1"] = FakeRunner([], "", "", None)

    def broken(*a, **k):
        raise OSError("disk full")
    monkeypatch.setattr(frame.store, "update", broken)
    frame._on_turn_event({"id": "own-1"}, "Hub probe", TurnEvent("finished", text="Done."))
    assert frame.send_btn.IsEnabled()
    assert any("disk full" in s for s in env["spoken"])


def test_reply_draft_stays_with_its_session(frame, env):
    frame.store.add(OwnSession("own-2", "Second", "C:\\G\\Two", last_activity_ms=now_ms() - 5))
    frame.refresh_sessions(force=True)
    assert pump(lambda: frame.session_list.GetCount() == 4)
    select(frame, "Hub probe")
    frame.on_open_session()
    frame.reply_text.SetValue("draft for one")
    frame.focus_sessions()
    settle(frame)
    select(frame, "Second")
    frame.on_open_session()
    assert frame.reply_text.GetValue() == ""
    frame.focus_sessions()
    settle(frame)
    select(frame, "Hub probe")
    frame.on_open_session()
    assert frame.reply_text.GetValue() == "draft for one"
    frame.focus_sessions()
    settle(frame)
    select(frame, "Quiet one")
    frame.on_open_session()
    assert frame.reply_text.GetValue() == ""


def test_silent_level_still_puts_the_reply_in_the_status_bar(frame, env):
    frame.speech.announce = speech.ANNOUNCE_SILENT
    frame._runners["own-1"] = FakeRunner([], "", "", None)
    frame._on_turn_event({"id": "own-1"}, "Hub probe",
                         TurnEvent("finished", text="All good. More text."))
    assert env["spoken"] == []
    assert status_field(frame.GetStatusBar()) == "Hub probe finished. All good."


# -- hide --------------------------------------------------------------------------------


def test_hide_keeps_the_place_and_bring_back_returns_it(frame, env):
    index = select(frame, "Hub probe")
    frame.on_hide()
    assert env["boxes"] == []  # no question: nothing is lost
    assert frame.store.get("own-1") is not None  # still a session, just hidden
    assert "own:own-1" in frame.hidden
    assert frame.session_list.GetSelection() == index
    assert frame.session_list.GetStringSelection().startswith("Quiet one")
    assert env["feedback"][-1].startswith("Hid Hub probe.")
    # A desktop app session can be hidden too.
    select(frame, "Blocked one")
    frame.on_hide()
    assert any(k.startswith("local_") for k in frame.hidden.keys())
    # The Hidden view lists them; Bring Back returns one.
    show_view(frame, "hidden")
    settle(frame)
    rows = list(frame.session_list.GetStrings())
    assert len(rows) == 2 and all("hidden" in r for r in rows)
    select(frame, "Hub probe")
    frame.on_unhide()
    assert "own:own-1" not in frame.hidden
    assert env["feedback"][-1] == "Hub probe is back in the list."


def test_delete_permanently_works_from_the_list_without_hiding_first(frame, env):
    # Hiding first and then finding it in the Hidden view was a hunt nobody
    # could guess: delete it right where it is.
    path = add_transcript(env, "C:\\G\\Scratch", "own-1", [user_text("hi")])
    select(frame, "Hub probe")
    frame.on_delete_permanently()  # MessageBox stub answers Yes
    assert frame.store.get("own-1") is None and not path.exists()
    assert env["feedback"][-1] == "Deleted Hub probe permanently."
    assert not any(s.startswith("Hub probe") for s in frame.session_list.GetStrings())


@pytest.mark.parametrize("from_messages", [False, True])
def test_claude_permanent_delete_leaves_the_right_row_selected(frame, env, monkeypatch,
                                                              from_messages):
    # _leave_list moves the selection only when the deleted row was the
    # selected one (#634): from the list, the neighbour takes its place; from
    # the messages, with another row selected, that row stays selected.
    add_transcript(env, "C:\\G\\Scratch", "own-1", [user_text("hi")])
    settle(frame)
    # Only _leave_list's own reselection, not the refresh after it.
    monkeypatch.setattr(frame, "refresh_sessions", lambda *a, **k: None)
    index = select(frame, "Hub probe")
    count = frame.session_list.GetCount()
    if from_messages:
        frame.on_open_session()
        other = next(frame.session_list.GetString(i) for i in range(count) if i != index)
        select(frame, other)
        monkeypatch.setattr(wx.Window, "FindFocus", staticmethod(lambda: frame.chat_list))
    frame.on_delete_permanently()
    assert env["feedback"][-1] == "Deleted Hub probe permanently."
    assert frame.session_list.GetCount() == count - 1
    selected = frame.session_list.GetStringSelection()
    assert selected and not selected.startswith("Hub probe")
    if from_messages:
        assert selected == other
    else:
        assert frame.session_list.GetSelection() == min(index, count - 2)


def test_delete_permanently_a_hidden_session(frame, env):
    path = add_transcript(env, "C:\\G\\Scratch", "own-1", [user_text("hi")])
    select(frame, "Hub probe")
    frame.on_hide()
    show_view(frame, "hidden")
    settle(frame)
    select(frame, "Hub probe")
    frame.on_delete_permanently()
    assert frame.store.get("own-1") is None and not path.exists()
    assert "own:own-1" not in frame.hidden
    assert env["feedback"][-1] == "Deleted Hub probe permanently."


def test_delete_permanently_refuses_a_desktop_session(frame, env):
    select(frame, "Blocked one")
    frame.on_delete_permanently()
    assert env["feedback"][-1].startswith("Blocked one is a desktop app session")
    frame.on_hide()
    show_view(frame, "hidden")
    settle(frame)
    select(frame, "Blocked one")
    frame.on_delete_permanently()
    assert env["feedback"][-1].startswith("Blocked one is a desktop app session")


def test_delete_permanently_asks_and_no_keeps_it(frame, env, monkeypatch):
    from thechatplace.ui import main_frame
    path = add_transcript(env, "C:\\G\\Scratch", "own-1", [user_text("hi")])
    asked = []
    monkeypatch.setattr(main_frame.wx, "MessageBox",
                        lambda message, *a, **k: asked.append(message) or main_frame.wx.NO)
    select(frame, "Hub probe")
    frame.on_delete_permanently()
    assert asked and "permanently" in asked[0]
    assert frame.store.get("own-1") is not None and path.exists()


def test_shift_delete_in_the_list_deletes_permanently(frame, env, monkeypatch):
    calls = []
    monkeypatch.setattr(frame, "on_delete_permanently", lambda: calls.append("delete"))
    monkeypatch.setattr(frame, "on_hide", lambda: calls.append("hide"))
    monkeypatch.setattr(wx.Window, "FindFocus", staticmethod(lambda: frame.session_list))
    for shift, ctrl in ((True, False), (False, False), (False, True)):
        event = wx.KeyEvent(wx.wxEVT_CHAR_HOOK)
        event.SetKeyCode(wx.WXK_DELETE)
        event.SetShiftDown(shift)
        event.SetControlDown(ctrl)
        frame._on_char_hook(event)
    assert calls == ["delete", "hide"]  # Ctrl+Delete does neither


def test_no_menu_accelerator_takes_delete(frame):
    # As accelerators, Delete and Shift+Delete fired from every control:
    # Delete in the attachments list hid the loaded session, and Shift+Delete
    # in the messages asked to delete it. The session list's char hook owns them.
    def items(menu):
        for item in menu.GetMenuItems():
            yield item
            if item.GetSubMenu():
                yield from items(item.GetSubMenu())

    bar = frame.GetMenuBar()
    for i in range(bar.GetMenuCount()):
        for item in items(bar.GetMenu(i)):
            accel = item.GetAccel()
            assert accel is None or accel.GetKeyCode() != wx.WXK_DELETE, item.GetItemLabel()


def test_delete_permanently_defaults_to_no(frame, env, monkeypatch):
    from thechatplace.ui import main_frame
    styles = []
    monkeypatch.setattr(main_frame.wx, "MessageBox",
                        lambda message, caption, style, *a: styles.append(style) or wx.NO)
    select(frame, "Hub probe")
    frame.on_delete_permanently()
    assert styles and styles[0] & wx.NO_DEFAULT


def test_delete_permanently_refuses_while_a_turn_runs(frame, env):
    path = add_transcript(env, "C:\\G\\Scratch", "own-1", [user_text("hi")])
    frame._runners["own-1"] = FakeRunner([], "", "", None)
    select(frame, "Hub probe")
    frame.on_delete_permanently()
    assert env["feedback"][-1] == "A turn is running in that session. Stop it first."
    assert frame.store.get("own-1") is not None and path.exists()


def test_delete_permanently_refuses_an_own_session_with_a_desktop_id(frame, env):
    # Desktop sessions are read-only: an own session claiming a desktop id
    # (found in any project folder) must never take the desktop transcript with it.
    desktop = add_transcript(env, "C:\\G\\Repo", "cli-b", [user_text("theirs")])
    frame.store.add(OwnSession("cli-b", "Collider", "C:\\G\\Elsewhere", last_activity_ms=1))
    frame.refresh_sessions(force=True)
    assert pump(lambda: frame.session_list.GetCount() == 4)
    select(frame, "Collider")
    frame.on_delete_permanently()
    assert desktop.exists() and frame.store.get("cli-b") is not None
    assert "shares its id with a desktop app session" in env["feedback"][-1]


def test_delete_permanently_refuses_a_session_working_elsewhere(frame, env):
    from thechatplace.sessions import WORKING
    path = add_transcript(env, "C:\\G\\Scratch", "own-1", [user_text("hi")])
    select(frame, "Hub probe")
    next(s for s in frame._snapshot.sessions if s.key == "own:own-1").state = WORKING
    frame.on_delete_permanently()
    assert env["feedback"][-1] == ("Hub probe is working outside The Chat Place. "
                                   "Let it finish first.")
    assert path.exists() and frame.store.get("own-1") is not None


def test_delete_permanently_says_so_when_the_files_stay(frame, env, monkeypatch):
    from thechatplace.ui import main_frame

    def refuse(path, tries=5):
        raise PermissionError("in use")

    monkeypatch.setattr(main_frame, "_delete_transcript", refuse)
    select(frame, "Hub probe")
    frame.on_delete_permanently()
    assert "couldn't all be deleted" in env["boxes"][-1]
    assert env["feedback"][-1] == ("Removed Hub probe from The Chat Place; its files are "
                                   "still on this computer.")
    assert frame.store.get("own-1") is None


def test_delete_permanently_forgets_its_draft(frame, env):
    select(frame, "Hub probe")
    frame.on_open_session()
    frame._drafts["own-1"] = "half a reply"
    frame._queued["own-1"] = ["later"]
    select(frame, "Hub probe")
    frame.on_delete_permanently()
    assert not frame._unsent_text()
    assert "own-1" not in frame._drafts and "own-1" not in frame._queued


def test_deleting_the_loaded_session_focuses_the_list_after_its_row_goes(frame, env,
                                                                        monkeypatch):
    # A screen reader reads the row that has focus: it should be the
    # neighbour, never the session just deleted.
    select(frame, "Hub probe")
    frame.on_open_session()
    rows_at_focus = []
    monkeypatch.setattr(frame.session_list, "SetFocus",
                        lambda: rows_at_focus.append(list(frame.session_list.GetStrings())))
    monkeypatch.setattr(wx.Window, "FindFocus", staticmethod(lambda: frame.chat_list))
    frame.on_delete_permanently()  # from the messages: it means the loaded one
    assert rows_at_focus
    assert not any(row.startswith("Hub probe") for row in rows_at_focus[0])


def test_delete_transcript_retries_while_windows_holds_it(tmp_path, monkeypatch):
    from pathlib import Path
    from thechatplace.ui import main_frame
    monkeypatch.setattr(main_frame.time, "sleep", lambda s: None)
    path = tmp_path / "own-1.jsonl"
    path.write_text("{}\n")
    real_unlink, refusals = Path.unlink, [1]

    def unlink(self, *a, **k):
        if refusals:
            refusals.pop()
            raise PermissionError("in use")
        real_unlink(self, *a, **k)

    monkeypatch.setattr(Path, "unlink", unlink)
    main_frame._delete_transcript(path)  # refused once, then deleted
    assert not path.exists()
    path.write_text("{}\n")
    refusals[:] = [1] * 5
    with pytest.raises(PermissionError):
        main_frame._delete_transcript(path)  # refused every time: reported
    assert path.exists()


def test_delete_permanently_the_loaded_session_unloads_it(frame, env):
    path = add_transcript(env, "C:\\G\\Scratch", "own-1", [user_text("hi")])
    (path.with_suffix("") / "subagents").mkdir(parents=True)
    select(frame, "Hub probe")
    frame.on_open_session()
    assert frame._open is not None and frame._open.key == "own:own-1"
    select(frame, "Hub probe")
    frame.on_delete_permanently()
    assert frame._open is None
    assert not path.exists() and not path.with_suffix("").exists()
    assert frame.session_list.GetSelection() != wx.NOT_FOUND


def test_new_session_view_says_claude_is_starting(frame, env, fake_runner, monkeypatch):
    from thechatplace.ui import main_frame

    class FakeDialog:
        def __init__(self, parent, folder, **kwargs):
            pass

        def ShowModal(self):
            return wx.ID_OK

        def values(self):
            return ("C:/G/Brand", "Brand new work", "auto", "Start the thing", "opus")

        def effort(self):
            return ""

        def Destroy(self):
            pass
    monkeypatch.setattr(main_frame, "NewSessionDialog", FakeDialog)
    frame.on_new_session()
    runner = fake_runner.instances[0]
    assert "--session-id" in runner.command and runner.prompt == "Start the thing"
    assert runner.command[runner.command.index("--model") + 1] == "opus"
    session_id = runner.command[runner.command.index("--session-id") + 1]
    assert frame.store.get(session_id).model == "opus"
    assert frame.session_heading.GetLabel().endswith("Chat Place session on Opus.")
    # Read back first, then the new session's view is announced after it.
    assert pump(lambda: len(env["feedback"]) >= 2 and
                env["feedback"][-1] == "Loaded Brand new work. No messages yet. Claude is starting this session.")
    assert env["feedback"][-2:] == [
        "Sent to Brand new work: Start the thing.",
        "Loaded Brand new work. No messages yet. Claude is starting this session."]
    assert frame._open is not None
    assert frame._open.title == "Brand new work"
    frame._refresh_chat()
    assert frame.chat_list.GetString(0) == "No messages yet. Claude is starting this session."
    assert not frame._chat_loaded          # keeps looking for the transcript
    assert frame.send_btn.IsEnabled()  # its first turn is running; Send would queue
    # Before the transcript exists, later ticks don't rewrite (and re-read) the list.
    frame.chat_list.SetSelection(0)
    frame._refresh_chat()
    assert frame.chat_list.GetSelection() == 0
    # The first turn fails before Claude creates the session.
    frame._on_turn_event({"id": runner.command[runner.command.index("--session-id") + 1]},
                         "Brand new work",
                         TurnEvent("failed", text="Not logged in.", is_error=True))
    frame._refresh_chat()
    assert pump(lambda: frame.chat_list.GetString(0).startswith(
        "No messages yet. The first message didn't reach Claude"))
    assert frame.reply_text.GetValue() == "Start the thing"


def test_focus_stays_in_the_reply_box_after_sending(frame, env, fake_runner, monkeypatch):
    select(frame, "Hub probe")
    frame.on_open_session()
    calls = []
    monkeypatch.setattr(frame.reply_text, "SetFocus", lambda: calls.append("reply"))
    frame.reply_text.SetValue("hello")
    frame.on_send()
    assert fake_runner.instances and calls[-1] == "reply"
    assert frame.reply_text.GetValue() == ""


def test_loading_another_session_announces_it(frame, env):
    add_transcript(env, "C:\\G\\Repo", "cli-a", [user_text("Hi")])
    select(frame, "Blocked one")
    frame.on_open_session()
    assert pump(lambda: frame._chat_loaded)
    assert env["feedback"][-1].startswith("Loaded Blocked one. No transcript")
    select(frame, "Quiet one")
    frame.on_open_session()
    assert pump(lambda: frame._chat_loaded and frame._open.title == "Quiet one")
    assert env["feedback"][-1] == "Loaded Quiet one, 1 message."


# -- review of PR #172 ---------------------------------------------------------------------


def test_enter_on_the_loaded_session_goes_back_without_reloading(frame, env, monkeypatch):
    add_transcript(env, "C:\\G\\Repo", "cli-a", [
        user_text("One"), assistant_block(text_block("Two"), "m1"), user_text("Three")])
    select(frame, "Quiet one")
    frame.on_open_session()
    assert pump(lambda: frame._chat_loaded)
    frame.chat_list.SetSelection(0)  # Kelly was reading the first message
    generation = frame._open_generation
    focused = []
    monkeypatch.setattr(frame.chat_list, "SetFocus", lambda: focused.append("messages"))
    frame.on_open_session()          # Enter on the same session again
    assert frame._open_generation == generation   # not reloaded
    assert frame.chat_list.GetSelection() == 0
    assert frame.chat_list.GetCount() == 3
    assert focused == ["messages"]
    assert env["feedback"][-1] == "Back in Quiet one."


def test_hiding_the_loaded_session_moves_focus_to_the_session_list(frame, env,
                                                                       monkeypatch):
    select(frame, "Hub probe")
    frame.on_open_session()
    focused = []
    monkeypatch.setattr(frame.session_list, "SetFocus", lambda: focused.append("sessions"))
    frame.on_hide()
    assert frame._open is None
    assert not frame.own_reply.IsShown()
    assert focused == ["sessions"]


def test_message_menu_binds_on_the_menu_and_opens_at_the_message(frame, env, monkeypatch):
    add_transcript(env, "C:\\G\\Repo", "cli-a", [user_text("Hello")])
    select(frame, "Quiet one")
    frame.on_open_session()
    assert pump(lambda: frame._chat_loaded)
    read = []
    monkeypatch.setattr(frame, "on_read_message", lambda: read.append(True))
    menu = frame._message_menu()
    try:
        item = menu.FindItemByPosition(0)
        assert item.GetItemLabelText() == "Read Full Message"
        # The id is kept, not the item: an item goes with its menu. Asked for
        # its id afterwards, wxPython 4.3.2 read freed memory and gave some
        # other number, so the check below proved nothing; 4.4.0 raises.
        item_id = item.GetId()
        menu.ProcessEvent(wx.CommandEvent(wx.wxEVT_MENU, item_id))
        assert read == [True]
    finally:
        menu.Destroy()
    # Nothing was bound on the frame, so repeated menus don't pile up handlers.
    frame.ProcessEvent(wx.CommandEvent(wx.wxEVT_MENU, item_id))
    assert read == [True]
    # Opened from the keyboard: at the selected message, not wherever the mouse is.
    keyboard = wx.ContextMenuEvent(wx.wxEVT_CONTEXT_MENU, frame.chat_list.GetId(),
                                   wx.DefaultPosition)
    point = frame._message_menu_position(keyboard)
    size = frame.chat_list.GetClientSize()
    assert 0 <= point.x <= max(size.width, 8) and 0 <= point.y <= max(size.height, 40)


def test_a_stale_load_starts_the_current_one_straight_away(frame, monkeypatch):
    select(frame, "Quiet one")
    frame.on_open_session()
    calls = []
    monkeypatch.setattr(frame, "_refresh_chat", lambda: calls.append(True))
    frame._apply_chat(frame._open_generation - 1, True, [], 0, None)
    assert calls == [True]


def test_a_turn_ending_in_an_unloaded_session_marks_it_and_leaves_the_loaded_one(
        frame, env, fake_runner, monkeypatch):
    frame.store.add(OwnSession("own-2", "Second", "C:\\G\\Two", started=False,
                               last_activity_ms=now_ms()))
    frame.refresh_sessions(force=True)
    assert pump(lambda: frame.session_list.GetCount() == 4)
    # Start a turn in Second, then load Hub probe and type there.
    select(frame, "Second")
    frame.on_open_session()
    frame.reply_text.SetValue("first message for Second")
    frame.on_send()
    select(frame, "Hub probe")
    frame.on_open_session()
    frame.reply_text.SetValue("typing in Hub probe")
    refreshed = []
    monkeypatch.setattr(frame, "_refresh_chat", lambda: refreshed.append(True))
    # Second's first turn fails before reaching Claude.
    frame._on_turn_event({"id": "own-2"}, "Second",
                         TurnEvent("failed", text="Not logged in.", is_error=True))
    second = frame.store.get("own-2")
    assert second.unread and second.state == NEEDS_YOU
    assert frame._drafts["own-2"] == "first message for Second"   # kept for Second
    assert frame.reply_text.GetValue() == "typing in Hub probe"   # Hub probe untouched
    assert refreshed == []                                        # loaded chat not reloaded
    assert frame._open.title == "Hub probe"


# -- updates ---------------------------------------------------------------------------------


class FakeUpdates:
    def __init__(self, result, download_ok=True, apply_ok=True, during_download=None):
        self.result = result
        self.download_ok = download_ok
        self.apply_ok = apply_ok
        self.during_download = during_download
        self.calls = []

    def check(self, manual=True):
        self.calls.append("check" if manual else "quiet check")
        return self.result

    def download(self):
        self.calls.append("download")
        if self.during_download:
            wx.CallAfter(self.during_download)
            # Let the UI thread run it before the download "finishes".
            import time
            time.sleep(0.3)
        return self.download_ok

    def apply_and_restart(self):
        self.calls.append("apply")
        return self.apply_ok


def run_check(frame, manual=True):
    frame.check_for_updates(manual)
    assert pump(lambda: not frame._update_busy)


def test_manual_check_with_no_releases_says_so(frame, env):
    from thechatplace.updater import NO_RELEASES, CheckResult
    frame.updates = FakeUpdates(CheckResult(NO_RELEASES, "0.1.0"))
    run_check(frame)
    assert env["spoken"][-1].startswith("No release of The Chat Place has been published yet.")
    assert frame._last_announcement == env["spoken"][-1]    # Ctrl+Shift+R repeats it
    assert env["boxes"] == []


def test_manual_check_result_is_spoken_even_when_announcements_are_silent(frame, env):
    from thechatplace.speech import ANNOUNCE_SILENT
    from thechatplace.updater import FAILED, CheckResult
    frame.speech.announce = ANNOUNCE_SILENT
    frame.updates = FakeUpdates(CheckResult(FAILED, "0.1.0", detail="GitHub couldn't be reached"))
    run_check(frame)
    assert env["spoken"][-1].startswith("Couldn't check for updates: GitHub couldn't be reached")


def test_startup_check_is_quiet_unless_there_is_an_update(frame, env):
    from thechatplace.updater import CURRENT, FAILED, NO_RELEASES, NOT_INSTALLED, CheckResult
    for status in (CURRENT, NO_RELEASES, NOT_INSTALLED, FAILED):
        frame.updates = FakeUpdates(CheckResult(status, "0.1.0", "0.1.0"))
        before = (list(env["feedback"]), list(env["spoken"]))
        run_check(frame, manual=False)
        assert (env["feedback"], env["spoken"]) == before
        assert frame.updates.calls == ["quiet check"]


def test_startup_check_announces_an_update_but_never_opens_a_dialog(frame, env):
    from thechatplace.updater import AVAILABLE, CheckResult
    frame.updates = FakeUpdates(CheckResult(AVAILABLE, "0.1.0", "0.2.0"))
    run_check(frame, manual=False)
    assert env["spoken"][-1] == ("The Chat Place 0.2.0 is available. You have 0.1.0. "
                                 "Help, Update to 0.2.0 Available installs it, or the Update button "
                                 "on the status bar.")
    assert env["boxes"] == []
    button = frame.status_parts.get("update")
    assert button.IsShown() and button.GetLabel() == "Update available: 0.2.0"
    assert frame.updates.calls == ["quiet check"]


def test_available_update_is_asked_about_with_no_as_the_default(frame, env, monkeypatch):
    from thechatplace.updater import AVAILABLE, CheckResult
    frame.updates = FakeUpdates(CheckResult(AVAILABLE, "0.1.0", "0.2.0"))
    asked = []
    monkeypatch.setattr(wx, "MessageBox",
                        lambda text, caption, style, *a, **k: asked.append((text, style)) or wx.NO)
    spoken_before = list(env["spoken"])
    run_check(frame)
    text, style = asked[-1]
    assert text.startswith("The Chat Place 0.2.0 is available. You have 0.1.0.")
    assert "Install it now?" in text and "sessions and settings are kept" in text
    assert style & wx.NO_DEFAULT
    assert env["spoken"] == spoken_before     # the dialog is read; nothing said over it
    assert frame.updates.calls == ["check"]   # No: nothing downloaded
    assert env["feedback"][-1].startswith("Not now.")


def test_yes_downloads_then_applies(frame, env, monkeypatch):
    from thechatplace.updater import AVAILABLE, CheckResult
    frame.updates = FakeUpdates(CheckResult(AVAILABLE, "0.1.0", "0.2.0"))
    monkeypatch.setattr(wx, "MessageBox", lambda *a, **k: wx.YES)
    run_check(frame)
    assert pump(lambda: frame.updates.calls == ["check", "download", "apply"])
    assert env["spoken"][-1] == "Installing The Chat Place 0.2.0 and restarting."


def test_failed_apply_restarts_the_timers_and_says_so(frame, env, monkeypatch):
    from thechatplace.updater import AVAILABLE, CheckResult
    frame.updates = FakeUpdates(CheckResult(AVAILABLE, "0.1.0", "0.2.0"), apply_ok=False)
    monkeypatch.setattr(wx, "MessageBox", lambda *a, **k: wx.YES)
    run_check(frame)
    assert pump(lambda: "apply" in frame.updates.calls and not frame._update_busy)
    assert env["spoken"][-1].startswith("Couldn't install the update.")
    assert frame._list_timer.IsRunning()


def test_unsent_text_is_warned_about(frame, env, monkeypatch):
    from thechatplace.updater import AVAILABLE, CheckResult
    select(frame, "Hub probe")
    frame.on_open_session()
    frame.reply_text.SetValue("half a thought")
    frame.updates = FakeUpdates(CheckResult(AVAILABLE, "0.1.0", "0.2.0"))
    asked = []
    monkeypatch.setattr(wx, "MessageBox", lambda text, *a, **k: asked.append(text) or wx.NO)
    run_check(frame)
    assert "haven't sent" in asked[-1]


def test_text_typed_during_the_download_is_asked_about_again(frame, env, monkeypatch):
    from thechatplace.updater import AVAILABLE, CheckResult
    select(frame, "Hub probe")
    frame.on_open_session()
    frame.updates = FakeUpdates(CheckResult(AVAILABLE, "0.1.0", "0.2.0"),
                                during_download=lambda: frame.reply_text.SetValue("typing"))
    asked = []

    def box(text, *a, **k):
        asked.append(text)
        return wx.YES if len(asked) == 1 else wx.NO
    monkeypatch.setattr(wx, "MessageBox", box)
    run_check(frame)
    assert pump(lambda: "download" in frame.updates.calls and not frame._update_busy)
    assert len(asked) == 2 and "Restart now to install it?" in asked[1]
    assert "apply" not in frame.updates.calls
    assert "installed the next time The Chat Place starts" in env["spoken"][-1]


def test_a_turn_started_during_the_download_postpones_the_install(frame, env, monkeypatch):
    from thechatplace.updater import AVAILABLE, CheckResult

    def start_turn():
        frame._runners["own-1"] = FakeRunner([], "", "", None)
    frame.updates = FakeUpdates(CheckResult(AVAILABLE, "0.1.0", "0.2.0"),
                                during_download=start_turn)
    monkeypatch.setattr(wx, "MessageBox", lambda *a, **k: wx.YES)
    run_check(frame)
    assert pump(lambda: "download" in frame.updates.calls and not frame._update_busy)
    assert "apply" not in frame.updates.calls
    assert "installed the next time The Chat Place starts" in env["spoken"][-1]
    frame._runners.clear()


def test_a_turn_started_while_the_install_is_announced_postpones_it(frame, env, monkeypatch):
    from thechatplace import speech
    from thechatplace.updater import AVAILABLE, CheckResult
    busy = iter([True])

    def still_speaking():
        # The announcement is playing; Kelly sends a reply meanwhile.
        frame._runners["own-1"] = FakeRunner([], "", "", None)
        return next(busy, False)
    monkeypatch.setattr(speech.speaker, "busy", still_speaking)
    # pump() doesn't run wx timers; the 200 ms re-check runs straight away here.
    monkeypatch.setattr(wx, "CallLater", lambda ms, fn, *args: wx.CallAfter(fn, *args))
    frame.updates = FakeUpdates(CheckResult(AVAILABLE, "0.1.0", "0.2.0"))
    monkeypatch.setattr(wx, "MessageBox", lambda *a, **k: wx.YES)
    run_check(frame)
    assert pump(lambda: "installed the next time" in (env["spoken"] or [""])[-1])
    assert "apply" not in frame.updates.calls
    assert frame._list_timer.IsRunning()
    frame._runners.clear()


def test_no_update_is_applied_while_claude_is_working(frame, env, monkeypatch):
    from thechatplace.updater import AVAILABLE, CheckResult
    frame._runners["own-1"] = FakeRunner([], "", "", None)
    frame.updates = FakeUpdates(CheckResult(AVAILABLE, "0.1.0", "0.2.0"))
    monkeypatch.setattr(wx, "MessageBox", lambda *a, **k: pytest.fail("must not ask"))
    spoken_before = len(env["spoken"])
    run_check(frame)
    assert frame.updates.calls == ["check"]
    assert "once the running turns finish" in env["spoken"][-1]
    assert len(env["spoken"]) == spoken_before + 1     # said once, not twice
    frame._runners.clear()


def test_failed_download_is_reported_and_nothing_applied(frame, env, monkeypatch):
    from thechatplace.updater import AVAILABLE, CheckResult
    frame.updates = FakeUpdates(CheckResult(AVAILABLE, "0.1.0", "0.2.0"), download_ok=False)
    monkeypatch.setattr(wx, "MessageBox", lambda *a, **k: wx.YES)
    run_check(frame)
    assert pump(lambda: "download" in frame.updates.calls and not frame._update_busy)
    assert "apply" not in frame.updates.calls
    assert env["spoken"][-1].startswith("Couldn't download The Chat Place 0.2.0.")

# -- queued messages (issue #175) -----------------------------------------------------------


def _start(frame, fake_runner, text="first"):
    select(frame, "Hub probe")
    frame.on_open_session()
    frame.reply_text.SetValue(text)
    frame.on_send()
    return fake_runner.instances[-1]


def _start_steering(frame, fake_runner, text="first"):
    """_start, for a test that steers. Hub probe has no transcript here, so
    whether its history counts as known depends on whether the first read
    lands before or after the send; Steer waits for it (#410). This makes it
    known, and test_steer_is_allowed_once_the_history_is_read covers a real
    read."""
    runner = _start(frame, fake_runner, text)
    frame._history_known = True
    return runner


def test_a_queued_message_you_are_on_stays_your_row_once_it_is_sent(frame, env, fake_runner):
    """0.6.7 bld01 (#822): on a queued message as the turn ended and it was
    sent, you were left on the reply above it, the row's place once the
    queued row had gone, and stayed there once your message came in under
    it. Now its row stays as it was until the chat has your message, then
    you're on your message, with Windows' caret too."""
    from thechatplace.transcript import USER
    path = add_transcript(env, "C:\\G\\Scratch", "own-1", [
        user_text("first"), assistant_block(text_block("Working on it."), "m1")])
    _start(frame, fake_runner)
    assert pump(lambda: frame._chat_loaded and frame.chat_list.GetCount() == 2)
    frame.reply_text.SetValue("second")
    frame.on_send()
    row = frame._chat_keys.index("queued:own-1:0")
    frame.chat_list.SetSelection(row)
    before = list(frame.chat_list.GetStrings())
    frame._on_turn_event({"id": "own-1"}, "Hub probe", TurnEvent("finished", text="Done."))
    assert fake_runner.instances[-1].prompt == "second"
    pump(lambda: False, timeout=0.5)  # the chat read after the turn lands
    # Sent, and not in the chat yet: the same row, still yours, but no
    # longer one that Delete or Edit acts on as queued.
    assert list(frame.chat_list.GetStrings()) == before
    assert frame.chat_list.GetSelection() == row
    assert frame._chat_keys[row] == "sent:own-1"
    assert frame._selected_queued() is None
    assert frame._queued == {}
    _append(path, [user_text("second")])
    frame._refresh_chat()
    assert pump(lambda: "sent:own-1" not in frame._chat_keys)
    message = frame._selected_message()
    assert message is not None and message.kind == USER and message.text == "second"
    assert frame.chat_list.GetCount() == len(before)
    assert _caret_with_selection(frame.chat_list)


def test_a_sent_queued_row_goes_if_its_own_turn_ends_without_it(frame, env, fake_runner):
    """Review: the sent message's own turn failing before Claude Code wrote
    it (a limit, say) gave it back, and its kept row stayed for good."""
    add_transcript(env, "C:\\G\\Scratch", "own-1", [
        user_text("first"), assistant_block(text_block("Working on it."), "m1")])
    _start(frame, fake_runner)
    assert pump(lambda: frame._chat_loaded and frame.chat_list.GetCount() == 2)
    frame.reply_text.SetValue("second")
    frame.on_send()
    frame.chat_list.SetSelection(frame._chat_keys.index("queued:own-1:0"))
    frame._on_turn_event({"id": "own-1"}, "Hub probe", TurnEvent("finished", text="Done."))
    assert "sent:own-1" in frame._chat_keys
    frame._on_turn_event({"id": "own-1"}, "Hub probe",
                         TurnEvent("failed", text="Usage limit reached.", is_error=True))
    for _ in range(3):  # the reads after its turn: it isn't in any of them
        frame._refresh_chat()
        pump(lambda: False, timeout=0.3)
    assert frame._sent_queued is None
    assert not any(key.startswith(("queued:", "sent:")) for key in frame._chat_keys)


def test_a_sent_queued_row_waits_for_the_read_after_a_short_turn(frame, env, fake_runner):
    """Review: a quick reply can end the sent message's turn before the
    chat's next read brings your message in; you still land on it."""
    from thechatplace.transcript import USER
    path = add_transcript(env, "C:\\G\\Scratch", "own-1", [
        user_text("first"), assistant_block(text_block("Working on it."), "m1")])
    _start(frame, fake_runner)
    assert pump(lambda: frame._chat_loaded and frame.chat_list.GetCount() == 2)
    frame.reply_text.SetValue("second")
    frame.on_send()
    frame.chat_list.SetSelection(frame._chat_keys.index("queued:own-1:0"))
    real_refresh = frame._refresh_chat
    frame._refresh_chat = lambda: None  # the turns end before any read lands
    frame._on_turn_event({"id": "own-1"}, "Hub probe", TurnEvent("finished", text="Done."))
    frame._on_turn_event({"id": "own-1"}, "Hub probe", TurnEvent("finished", text="Yes."))
    assert "sent:own-1" in frame._chat_keys  # its turn is over, but no read has had it yet
    frame._refresh_chat = real_refresh
    _append(path, [user_text("second"), assistant_block(text_block("Yes."), "m2")])
    frame._refresh_chat()
    assert pump(lambda: "sent:own-1" not in frame._chat_keys)
    message = frame._selected_message()
    assert message is not None and message.kind == USER and message.text == "second"


def test_stop_on_a_queued_row_keeps_no_sent_row(frame, env, fake_runner):
    """Review: Stop gives a queued message back, it doesn't send it."""
    _start(frame, fake_runner)
    frame.reply_text.SetValue("queued words")
    frame.on_send()
    frame.chat_list.SetSelection(frame._chat_keys.index("queued:own-1:0"))
    frame.on_stop()
    assert frame._sent_queued is None
    assert not any(key.startswith(("queued:", "sent:")) for key in frame._chat_keys)


def test_a_queued_message_that_doesnt_go_takes_its_row_with_it(frame, env, fake_runner):
    _start(frame, fake_runner)
    frame.reply_text.SetValue("follow up")
    frame.on_send()
    frame.chat_list.SetSelection(frame._chat_keys.index("queued:own-1:0"))
    frame._on_turn_event({"id": "own-1"}, "Hub probe",
                         TurnEvent("finished", text="API error", is_error=True))
    assert frame.reply_text.GetValue() == "follow up"
    assert frame._sent_queued is None
    assert not any(key.startswith(("queued:", "sent:")) for key in frame._chat_keys)


def test_send_during_a_turn_queues_and_goes_when_it_ends(frame, env, fake_runner):
    _start(frame, fake_runner)
    frame.reply_text.SetValue("second")
    frame.on_send()
    assert frame.reply_text.GetValue() == ""
    assert frame._queued == {"own-1": ["second"]}
    assert frame.turn_status.GetLabel().startswith("1 message queued. Claude is working")
    frame.reply_text.SetValue("third")
    frame.on_send()
    assert env["feedback"][-1] == "Also queued for Hub probe: third."
    assert len(fake_runner.instances) == 1
    frame._on_turn_event({"id": "own-1"}, "Hub probe", TurnEvent("finished", text="Done."))
    # The reply is announced first, then the queued message goes as one turn.
    assert env["spoken"][-1] == "Hub probe replied. Done."
    assert len(fake_runner.instances) == 2
    assert fake_runner.instances[1].prompt == "second\n\nthird"
    assert env["feedback"][-1] == "Sent your queued message. Hub probe is working."
    assert frame._queued == {}
    assert "own-1" in frame._runners
    assert env["boxes"] == []


def test_queued_message_goes_despite_the_lists_stale_busy_status(frame, env, fake_runner,
                                                                 monkeypatch):
    # During the turn, The Chat Place's own `claude -p` writes a busy pid file
    # for the session, and the list's snapshot keeps it up to 5 seconds after
    # the process has exited.
    _start(frame, fake_runner)
    (env["live"] / "4242.json").write_text(json.dumps(
        {"pid": 4242, "sessionId": "own-1", "status": "busy"}))
    claude_running = {"yes": True}
    original = hub.load_live_status
    monkeypatch.setattr(hub, "load_live_status",
                        lambda directory=None, alive=None, started=None: original(
                            directory, alive=lambda pid: claude_running["yes"],
                            started=lambda pid: None))
    frame.refresh_sessions(force=True)
    assert pump(lambda: "own-1" in frame._snapshot.live)
    frame.reply_text.SetValue("second")
    frame.on_send()
    claude_running["yes"] = False  # the turn's process has exited
    frame._on_turn_event({"id": "own-1"}, "Hub probe", TurnEvent("finished", text="Done."))
    assert "own-1" in frame._snapshot.live  # the snapshot is still stale
    assert env["boxes"] == []
    assert fake_runner.instances[-1].prompt == "second"


def test_stop_gives_the_queued_message_back(frame, env, fake_runner):
    runner = _start(frame, fake_runner)
    frame.reply_text.SetValue("queued words")
    frame.on_send()
    frame.reply_text.SetValue("half typed")
    frame.reply_text.SetInsertionPointEnd()
    frame.on_stop()
    assert runner.cancelled
    assert frame._queued == {}
    # In the order written, with the caret still where Kelly was typing.
    assert frame.reply_text.GetValue() == "queued words\n\nhalf typed"
    assert frame.reply_text.GetInsertionPoint() == frame.reply_text.GetLastPosition()
    assert env["feedback"][-1] == "Stopping. Your queued message is back in the message box."
    frame._on_turn_event({"id": "own-1"}, "Hub probe",
                         TurnEvent("failed", text="Stopped.", is_error=True))
    assert len(fake_runner.instances) == 1  # nothing sent after a stop


def test_send_while_stopping_keeps_the_text(frame, env, fake_runner):
    _start(frame, fake_runner)
    frame.on_stop()
    frame.reply_text.SetValue("do this instead")
    frame.on_send()
    assert frame._queued == {}
    assert frame.reply_text.GetValue() == "do this instead"
    assert env["feedback"][-1] == "Still stopping. Send again in a moment."
    frame._on_turn_event({"id": "own-1"}, "Hub probe",
                         TurnEvent("failed", text="Stopped.", is_error=True))
    frame.on_send()
    assert fake_runner.instances[-1].prompt == "do this instead"


def test_queued_message_is_not_sent_after_a_failed_turn(frame, env, fake_runner):
    _start(frame, fake_runner)
    frame.reply_text.SetValue("follow up")
    frame.on_send()
    frame._on_turn_event({"id": "own-1"}, "Hub probe",
                         TurnEvent("finished", text="API error", is_error=True))
    assert len(fake_runner.instances) == 1
    assert frame.reply_text.GetValue() == "follow up"
    assert env["feedback"][-1] == ("Your queued message for Hub probe wasn't sent: the turn "
                                   "before it failed. It's back in the message box.")


def test_queued_message_refused_at_send_time_is_spoken_and_goes_to_its_draft(
        frame, env, fake_runner, monkeypatch):
    _start(frame, fake_runner)
    frame.reply_text.SetValue("later")
    frame.on_send()
    frame._drafts["own-1"] = "typed elsewhere"
    frame._open = None  # Kelly has moved on to another session
    monkeypatch.setattr(platform_paths, "find_claude",
                        lambda: platform_paths.ClaudeLookup(None, "Claude Code isn't installed."))
    frame._on_turn_event({"id": "own-1"}, "Hub probe", TurnEvent("finished", text="ok"))
    assert len(fake_runner.instances) == 1
    assert env["boxes"] == []  # no dialog he didn't ask for
    assert env["feedback"][-1] == ("Your queued message for Hub probe wasn't sent: Claude "
                                   "Code isn't installed. To install it, choose Tools, Sign In, "
                                   "Claude Code. It's back in the message box.")
    assert frame._drafts["own-1"] == "later\n\ntyped elsewhere"
    assert frame._last_announcement == env["feedback"][-1]  # Ctrl+Shift+R repeats it


def test_queued_send_leaves_the_open_sessions_reply_box_alone(frame, env, fake_runner):
    frame.store.add(OwnSession("own-2", "Second", "C:\\G\\Two", last_activity_ms=now_ms() - 5))
    frame.refresh_sessions(force=True)
    assert pump(lambda: frame.session_list.GetCount() == 4)
    _start(frame, fake_runner)
    frame.reply_text.SetValue("queued")
    frame.on_send()
    frame.focus_sessions()
    settle(frame)
    select(frame, "Second")
    frame.on_open_session()
    frame.reply_text.SetValue("for second")
    frame._on_turn_event({"id": "own-1"}, "Hub probe", TurnEvent("finished", text="ok"))
    assert fake_runner.instances[-1].prompt == "queued"
    assert fake_runner.instances[-1].cwd == "C:\\G\\Scratch"
    assert frame.reply_text.GetValue() == "for second"


def test_failed_first_turn_gives_back_both_messages_in_order(frame, env, fake_runner):
    frame.store.add(OwnSession("new-1", "Fresh", "C:\\G\\Scratch", started=False,
                               last_activity_ms=now_ms()))
    frame.refresh_sessions(force=True)
    assert pump(lambda: frame.session_list.GetCount() == 4)
    select(frame, "Fresh")
    frame.on_open_session()
    frame.reply_text.SetValue("first")
    frame.on_send()
    frame.reply_text.SetValue("queued")
    frame.on_send()
    frame.reply_text.SetValue("typing more")
    frame._on_turn_event({"id": "new-1"}, "Fresh", TurnEvent(
        "failed", text="Not logged in.", is_error=True))
    assert frame.reply_text.GetValue() == "first\n\nqueued\n\ntyping more"
    assert len(fake_runner.instances) == 1


def test_failed_first_turn_with_the_session_closed_keeps_its_draft(frame, env, fake_runner):
    frame.store.add(OwnSession("new-1", "Fresh", "C:\\G\\Scratch", started=False,
                               last_activity_ms=now_ms()))
    frame.refresh_sessions(force=True)
    assert pump(lambda: frame.session_list.GetCount() == 4)
    select(frame, "Fresh")
    frame.on_open_session()
    frame.reply_text.SetValue("first")
    frame.on_send()
    frame._open = None
    frame._drafts["new-1"] = "draft text"
    frame._on_turn_event({"id": "new-1"}, "Fresh", TurnEvent(
        "failed", text="Not logged in.", is_error=True))
    assert frame._drafts["new-1"] == "first\n\ndraft text"


def test_turn_status_mentions_a_queued_message(frame, env, fake_runner):
    _start(frame, fake_runner)
    frame.reply_text.SetValue("more")
    frame.on_send()
    frame.on_turn_status()
    assert env["feedback"][-1] == ("Hub probe: 1 message queued. Claude has been working for "
                                   "1 minute 15 seconds, last starting.")


def test_queued_message_follows_a_renamed_session_id(frame, env, fake_runner):
    _start(frame, fake_runner)
    frame.reply_text.SetValue("next")
    frame.on_send()
    frame._on_turn_event({"id": "own-1"}, "Hub probe", TurnEvent("started", session_id="own-9"))
    assert frame._queued == {"own-9": ["next"]}
    frame._on_turn_event({"id": "own-9"}, "Hub probe", TurnEvent("finished", text="ok"))
    assert fake_runner.instances[-1].prompt == "next"
    assert fake_runner.instances[-1].command[-2:] == ["--resume", "own-9"]


def test_stop_with_nothing_running_says_so(frame, env):
    select(frame, "Hub probe")
    frame.on_open_session()
    assert frame.stop_btn.IsEnabled()
    frame.on_stop()
    assert env["feedback"][-1] == "Nothing is running."


def test_quit_prompt_mentions_queued_messages(frame, env, fake_runner):
    _start(frame, fake_runner)
    frame.reply_text.SetValue("pending")
    frame.on_send()
    event = wx.CloseEvent(wx.wxEVT_CLOSE_WINDOW)
    event.SetCanVeto(True)
    frame._on_close(event)
    assert "messages still waiting will not be sent" in env["boxes"][-1]


# -- reading your own messages back (issue #178) ------------------------------------------


def test_own_messages_not_read_back_when_turned_off(frame, env, fake_runner):
    frame.speech.announce_own = False
    _start(frame, fake_runner, "private words")
    assert env["feedback"][-1] == "Sent. Hub probe is working."
    frame.reply_text.SetValue("more private words")
    frame.on_send()
    assert env["feedback"][-1] == "Queued. It will be sent when Hub probe finishes."


def test_summary_level_reads_back_the_first_sentence(frame, env, fake_runner):
    frame.speech.announce = speech.ANNOUNCE_SUMMARY
    _start(frame, fake_runner, "Fix the build. Then run every test and report back.")
    assert env["feedback"][-1] == "Sent to Hub probe: Fix the build."


def test_silent_level_reads_nothing_back(frame, env, fake_runner):
    frame.speech.announce = speech.ANNOUNCE_SILENT
    _start(frame, fake_runner, "quiet please")
    assert env["feedback"] == []  # silent speaks no confirmations at all
    assert status_field(frame.GetStatusBar()) == "Sent. Hub probe is working."


def test_queued_message_is_read_once(frame, env, fake_runner):
    _start(frame, fake_runner)
    frame.reply_text.SetValue("the follow up")
    frame.on_send()
    assert env["feedback"][-1] == "Queued for Hub probe: the follow up."
    frame._on_turn_event({"id": "own-1"}, "Hub probe", TurnEvent("finished", text="ok"))
    assert env["feedback"][-1] == "Sent your queued message. Hub probe is working."
    assert sum("the follow up" in f for f in env["feedback"]) == 1


def test_settings_dialog_has_the_read_back_checkbox(frame):
    from thechatplace.ui.dialogs import SettingsDialog
    settings = speech.SpeechSettings(announce_own=False)
    dialog = SettingsDialog(frame, settings, speech.default_options())
    try:
        box = dialog.own_messages
        assert box.GetLabel() == "Read your own &messages back when they're sent"
        assert not box.GetValue() and not dialog.get_settings().announce_own
        box.SetValue(True)
        assert dialog.get_settings().announce_own
    finally:
        dialog.Destroy()


def test_settings_dialog_lines_up_its_check_boxes(frame):
    """The agent check box once sat 4 pixels left of the rest (#368)."""
    from thechatplace.ui.dialogs import SettingsDialog
    # Copilot on, so its check box is there to line up too.
    dialog = SettingsDialog(frame, speech.SpeechSettings(copilot_enabled=True),
                            speech.default_options())
    try:
        dialog._body.Layout()  # the check boxes live in the scrolled body, not the dialog
        boxes = [dialog.own_messages, dialog.remote_control, dialog.task_list, dialog.chrome,
                 dialog.codex_enabled, dialog.copilot_enabled, dialog.agent_auto,
                 dialog.update_notice]
        assert {box.GetPosition().x for box in boxes} == {10}
    finally:
        dialog.Destroy()


# -- choosing the model (issue #180) --------------------------------------------------------


def test_a_later_turn_keeps_the_sessions_model(frame, env, fake_runner):
    frame.store.update("own-1", model="sonnet")
    select(frame, "Hub probe")
    frame.on_open_session()
    assert frame.session_heading.GetLabel().endswith("Chat Place session on Sonnet.")
    frame.reply_text.SetValue("next")
    frame.on_send()
    command = fake_runner.instances[-1].command
    assert command[-2:] == ["--resume", "own-1"]
    assert command[command.index("--model") + 1] == "sonnet"
    # The session's name goes too, so other sessions can keep reaching it (#123).
    assert command[command.index("--name") + 1] == "Hub probe"


def test_an_old_session_without_a_model_uses_the_default(frame, env, fake_runner):
    select(frame, "Hub probe")
    frame.on_open_session()
    assert frame.session_heading.GetLabel().endswith("Chat Place session on the default model.")
    frame.reply_text.SetValue("next")
    frame.on_send()
    assert "--model" not in fake_runner.instances[-1].command


def test_new_session_dialog_offers_the_models(frame):
    from thechatplace.ui.dialogs import NewSessionDialog
    dialog = NewSessionDialog(frame, "C:\\G")
    try:
        assert dialog.model.GetStringSelection() == "Default (your Claude Code setting)"
        assert dialog.model.GetCount() == 4
        assert "Fable" not in dialog.model.GetStrings()
        dialog.message.SetValue("hello")
        assert dialog.values()[4] == ""
        dialog.model.SetStringSelection("Opus")
        assert dialog.values()[4] == "opus"
        # Its label (and Alt+D) comes right before it, after Title.
        labels = [c for c in dialog.GetChildren() if isinstance(c, wx.StaticText)]
        assert "Mo&del:" in [c.GetLabel() for c in labels]
        order = list(dialog.GetChildren())
        assert order.index(dialog.title_text) < order.index(dialog.model) < \
            order.index(dialog.mode)
    finally:
        dialog.Destroy()


# -- answering Claude (#187, #188) ------------------------------------------------------


def _request(request_id="r1", tool="Bash", tool_input=None, suggestions=None):
    from thechatplace.claude_cli import PermissionRequest
    return PermissionRequest(request_id, tool, tool_input or {"command": "git push"},
                             suggestions=suggestions or [])


def _waiting_turn(frame, *requests):
    select(frame, "Hub probe")
    frame.on_open_session()
    runner = FakeRunner([], "", "", None)
    frame._runners["own-1"] = runner
    for request in requests:
        frame._on_turn_event({"id": "own-1"}, "Hub probe",
                             TurnEvent("permission", text=request.summary(), request=request))
    return runner


def test_permission_request_is_announced_and_the_session_needs_you(frame, env):
    _waiting_turn(frame, _request())
    assert env["spoken"][-1] == (key_name("Hub probe needs you. Claude wants to run git push. "
                                 "Ctrl+Shift+A answers."))
    assert frame.turn_status.GetLabel() == (key_name("Waiting for you: Claude wants to run git push. "
                                            "Ctrl+Shift+A answers."))
    settle(frame)
    row = [s for s in frame.session_list.GetStrings() if s.startswith("Hub probe")][0]
    assert "needs you: Claude wants to run git push" in row
    frame.on_turn_status()
    assert env["feedback"][-1].startswith("Hub probe is waiting for you: Claude wants to run")


def _question(request_id, text):
    return _request(request_id, "AskUserQuestion", {"questions": [{"question": text}]})


def test_a_question_waiting_has_one_mark_after_it_wherever_its_said(frame, env, monkeypatch):
    """0.6.7 bld12's acceptance test: Turn Status said "…on every push?.
    Ctrl+Shift+A answers.", and so did the announcement and the notification;
    the line under the reply box, which the status bar shows, was right.
    They're one wording now (``ui_text.answer_words``)."""
    monkeypatch.setattr(frame, "_app_is_active", lambda: False)  # so it notifies too
    _waiting_turn(frame, _question("q1", "Which test should run on every push?"))
    asked = key_name("Claude asks: Which test should run on every push? Ctrl+Shift+A answers.")
    assert env["spoken"][-1] == f"Hub probe needs you. {asked}"
    assert env["notified"][-1][:2] == ("Hub probe needs you", asked)
    assert frame.turn_status.GetLabel() == f"Waiting for you: {asked}"
    assert frame.status_parts.get("session").latest() == f"Hub probe: Waiting for you: {asked}"
    frame.on_turn_status()
    assert env["feedback"][-1] == f"Hub probe is waiting for you: {asked}"
    assert not any("?." in said for said in env["spoken"] + env["feedback"])


def test_a_command_cut_short_keeps_its_ellipsis_and_gets_no_full_stop(frame, env):
    _waiting_turn(frame, _request(tool_input={"command": "echo " + "word " * 80}))
    answers = key_name("Ctrl+Shift+A answers.")
    assert env["spoken"][-1].endswith(f"word… {answers}")
    frame.on_turn_status()
    assert env["feedback"][-1].endswith(f"word… {answers}")
    assert frame.turn_status.GetLabel().endswith(f"word… {answers}")


def test_the_next_question_after_an_answer_has_one_mark_too(frame, env, monkeypatch):
    from thechatplace.claude_cli import allow_response
    _waiting_turn(frame, _question("q1", "Which test?"), _question("q2", "Run it now?"))
    monkeypatch.setattr(frame, "_ask", lambda title, request, own: (
        allow_response(request), "Answer sent.", {}))
    frame.on_answer()
    assert env["feedback"][-1] == key_name("Answer sent. Next: Claude asks: Run it now? "
                                           "Ctrl+Shift+A answers.")


def test_answering_sends_the_response_and_announces_the_next(frame, env, monkeypatch):
    from thechatplace.claude_cli import allow_response
    first, second = _request("r1"), _request("r2", tool_input={"command": "git tag v1"})
    runner = _waiting_turn(frame, first, second)
    monkeypatch.setattr(frame, "_ask", lambda title, request, own: (
        allow_response(request), "Allowed.", {}))
    frame.on_answer()
    assert runner.responses == [("r1", {"behavior": "allow", "updatedInput": first.input})]
    assert env["feedback"][-1] == (key_name("Allowed. Next: Claude wants to run git tag v1. "
                                   "Ctrl+Shift+A answers."))
    frame.on_answer()
    assert [r[0] for r in runner.responses] == ["r1", "r2"]
    assert frame._pending["own-1"] == []
    frame.on_answer()
    assert env["feedback"][-1] == NOTHING_TO_ANSWER


#: Answer with nothing waiting, where a reply box is or would be (#814).
NOTHING_TO_ANSWER = key_name("No session is waiting for an answer. If a chat asked you something "
                             "in its reply, type your answer in the reply box (Ctrl+3).")


def test_nothing_to_answer_with_no_chat_open_says_to_open_it(frame, env):
    settle(frame)
    assert frame._open is None
    frame.on_answer()
    # No reply box is on screen, so it says to open the chat first.
    assert env["feedback"][-1] == key_name(
        "No session is waiting for an answer. If a chat asked you something in its reply, open "
        "it and type your answer in the reply box (Ctrl+3).")


def test_nothing_to_answer_in_a_read_only_chat_says_where_to_reply(frame, env):
    """A desktop app chat has no reply box here: it says no request is
    waiting, then where that chat is replied to, the note in its place (#814)."""
    select(frame, "Quiet one")
    frame.on_open_session()
    assert not frame.own_reply.IsShown()
    frame.on_answer()
    said = env["feedback"][-1]
    assert said == "No request is waiting here. " + frame._read_only_note(frame._open)
    assert "belongs to the Claude desktop app" in said and "reply box" not in said


def test_nothing_to_answer_in_a_copilot_cli_chat_says_to_reply_in_copilot_cli(frame, env,
                                                                              monkeypatch):
    from thechatplace.sessions import SessionInfo, home_app
    settle(frame)
    chat = SessionInfo("external", "copilot:cli-1", "Copilot CLI work", "C:/w", "cli-1",
                       provider="copilot")
    monkeypatch.setattr(frame, "_open", chat)
    frame.on_answer()
    said = env["feedback"][-1]
    assert said.startswith("No request is waiting here. ")
    assert f"Reply in {home_app('copilot')}." in said and "reply box" not in said


def test_nothing_to_answer_in_an_owned_codex_chat_points_to_the_reply_box(frame, env, tmp_path,
                                                                          monkeypatch):
    from test_codex_runtime import policy_runtime
    from thechatplace.providers.claude import ClaudeConversations
    from thechatplace.providers.codex import CodexProvider
    from thechatplace.session_controller import SessionController
    settle(frame)
    service, connection, record = policy_runtime(tmp_path)
    try:
        frame.store.add(record)
        frame.sessions = SessionController([ClaudeConversations(),
                                            CodexProvider(connection, runtime=service)])
        info = record.to_info()
        assert frame._can_edit(info)
        monkeypatch.setattr(frame, "_open", info)
        frame.on_answer()
        assert env["feedback"][-1] == NOTHING_TO_ANSWER
    finally:
        service.close()


def test_a_request_whose_chat_is_gone_is_not_called_nothing(frame, env):
    """A runtime chat's request with no chat record to open it by: something
    is waiting, so Answer doesn't say nothing is (#814)."""
    from types import SimpleNamespace
    settle(frame)
    frame._codex_states["copilot:gone"] = SimpleNamespace(native_id="gone", requests=(object(),))
    try:
        frame.on_answer()
        assert env["feedback"][-1] == "A chat is waiting for you, but it can't be opened here."
    finally:
        frame._codex_states.clear()


def test_answer_later_leaves_it_waiting(frame, env, monkeypatch):
    runner = _waiting_turn(frame, _request())
    monkeypatch.setattr(frame, "_ask", lambda *a: None)
    frame.on_answer()
    assert not hasattr(runner, "responses")
    assert len(frame._pending["own-1"]) == 1
    assert "still waiting" in env["feedback"][-1]


def test_after_an_answer_the_messages_list_says_working_not_needs_you(frame, env, monkeypatch):
    """Orca, coming back to the messages from the Answer dialog, read
    "needs you": the state came with the next snapshot, after you were
    back in the list (#596).
    With another request still waiting, it still needs you."""
    from thechatplace.claude_cli import allow_response
    # Away from the list while the request comes (on Linux the hidden list
    # can really have focus).
    monkeypatch.setattr(frame.chat_list, "HasFocus", lambda: False)
    _waiting_turn(frame, _request("r1"), _request("r2", tool_input={"command": "git tag v1"}))
    settle(frame)
    assert frame._open.state == "needs you"
    assert "needs you" in messages_state(frame)
    monkeypatch.setattr(frame.chat_list, "HasFocus", lambda: True)  # back in the list
    monkeypatch.setattr(frame, "_ask", lambda title, request, own: (
        allow_response(request), "Allowed.", {}))
    frame.on_answer()
    assert "needs you" in messages_state(frame)  # r2 is still waiting
    frame.on_answer()
    label = messages_state(frame)
    assert "needs you" not in label and label.startswith("working"), label
    assert frame._open.state == "working"
    settle(frame)  # the snapshot agrees
    assert messages_state(frame).startswith("working")


def test_answer_later_leaves_the_messages_list_saying_needs_you(frame, env, monkeypatch):
    monkeypatch.setattr(frame.chat_list, "HasFocus", lambda: False)
    _waiting_turn(frame, _request())
    settle(frame)
    monkeypatch.setattr(frame.chat_list, "HasFocus", lambda: True)
    monkeypatch.setattr(frame, "_ask", lambda *a: None)
    frame.on_answer()
    assert "needs you" in messages_state(frame)


def test_allow_for_session_keeps_the_rule_for_later_turns(frame, env, fake_runner, monkeypatch):
    from thechatplace.ui import dialogs
    request = _request(suggestions=[{"type": "addRules", "behavior": "allow",
                                     "destination": "localSettings",
                                     "rules": [{"toolName": "Bash",
                                                "ruleContent": "git push:*"}]}])
    runner = _waiting_turn(frame, request)

    class Picks(dialogs.PermissionDialog):
        def ShowModal(self):
            self.choice = dialogs.ALLOW_SESSION
            return wx.ID_OK
    monkeypatch.setattr("thechatplace.ui.main_frame.PermissionDialog", Picks)
    frame.on_answer()
    response = runner.responses[0][1]
    assert response["updatedPermissions"][0]["destination"] == "session"
    assert frame.store.get("own-1").allowed_tools == ["Bash(git push:*)"]
    # The turn ends; the next one is given the rule.
    frame._on_turn_event({"id": "own-1"}, "Hub probe", TurnEvent("finished", text="Pushed."))
    frame.reply_text.SetValue("and tag it")
    frame.on_send()
    command = fake_runner.instances[-1].command
    assert command[command.index("--allowedTools") + 1] == "Bash(git push:*)"


def test_allow_for_this_chat_keeps_when_each_rule_was_allowed(frame, env, monkeypatch):
    from thechatplace.ui import dialogs
    request = _request(suggestions=[{"type": "addRules", "behavior": "allow",
                                     "rules": [{"toolName": "Bash", "ruleContent": "git push:*"}]}])
    _waiting_turn(frame, request)

    class Picks(dialogs.PermissionDialog):
        def ShowModal(self):
            assert self.session_button.GetLabel() == "Allow for This &Chat"
            self.choice = dialogs.ALLOW_SESSION
            return wx.ID_OK
    monkeypatch.setattr("thechatplace.ui.main_frame.PermissionDialog", Picks)
    before = int(time.time() * 1000)
    frame.on_answer()
    own = frame.store.get("own-1")
    assert before <= own.allowed_tools_at["Bash(git push:*)"] <= int(time.time() * 1000)
    assert env["feedback"][-1] == "Allowed for the rest of this chat."


def test_allow_for_this_chat_keeps_the_rule_and_folder_claude_code_suggests(frame, env, fake_runner,
                                                                        monkeypatch):
    """The shape real Claude Code 2.1 sends for mkdir (#332): a rule, its folder
    and a mode switch. The rule and folder are kept, not the mode, and the next
    turn is given both (without both, Claude Code asks again)."""
    from thechatplace.ui import dialogs
    folder = str(env["tmp"])
    request = _request(tool_input={"command": "mkdir capture-dir"}, suggestions=[
        {"type": "addRules", "rules": [{"toolName": "Bash", "ruleContent": "mkdir capture-dir *"}],
         "behavior": "allow", "destination": "localSettings"},
        {"type": "addDirectories", "directories": [folder], "destination": "session"},
        {"type": "setMode", "mode": "acceptEdits", "destination": "session"}])
    runner = _waiting_turn(frame, request)

    class Picks(dialogs.PermissionDialog):
        def ShowModal(self):
            assert self.session_button.GetName() == (
                f"Allow, and don't ask again in this chat for Bash(mkdir capture-dir *), "
                f"and let Claude work in the folder {folder}")
            self.choice = dialogs.ALLOW_SESSION
            return wx.ID_OK
    monkeypatch.setattr("thechatplace.ui.main_frame.PermissionDialog", Picks)
    frame.on_answer()
    updates = runner.responses[0][1]["updatedPermissions"]
    assert [u["type"] for u in updates] == ["addRules", "addDirectories"]
    own = frame.store.get("own-1")
    assert own.allowed_tools == ["Bash(mkdir capture-dir *)"] and own.allowed_dirs == [folder]
    assert own.permission_mode != "acceptEdits" and folder in own.allowed_dirs_at
    frame._on_turn_event({"id": "own-1"}, "Hub probe", TurnEvent("finished", text="Made it."))
    frame.reply_text.SetValue("again")
    frame.on_send()
    command = fake_runner.instances[-1].command
    assert command[command.index("--allowedTools") + 1] == "Bash(mkdir capture-dir *)"
    assert command[command.index("--add-dir") + 1] == folder


def test_allow_for_this_chat_keeps_a_read_rule_for_a_folder_outside_the_chat(frame, env,
                                                                         fake_runner, monkeypatch):
    """Captured from Claude Code 2.1.296: a PowerShell command that lists a
    folder outside the chat's own suggests only a Read rule for that folder.
    Allow for This Chat is offered, keeps it, lists it, and the next turn gets it."""
    from thechatplace import chat_permissions
    from thechatplace.ui import dialogs
    request = _request(tool="PowerShell",
                       tool_input={"command": "Get-ChildItem C:/Users/probe/GitHub -Directory"},
                       suggestions=[{"type": "addRules", "behavior": "allow", "destination": "session",
                                     "rules": [{"toolName": "Read",
                                                "ruleContent": "//c/Users/probe/GitHub/**"}]}])
    _waiting_turn(frame, request)

    class Picks(dialogs.PermissionDialog):
        def ShowModal(self):
            assert self.session_button is not None
            assert self.session_button.GetName() == (
                "Allow, and don't ask again in this chat for Read(//c/Users/probe/GitHub/**)")
            # As a click on the button does.
            self.session_button.Command(wx.CommandEvent(wx.wxEVT_BUTTON, self.session_button.GetId()))
            return wx.ID_OK
    monkeypatch.setattr("thechatplace.ui.main_frame.PermissionDialog", Picks)
    frame.on_answer()
    own = frame.store.get("own-1")
    assert own.allowed_tools == ["Read(//c/Users/probe/GitHub/**)"]
    from thechatplace.ui.permission_hosts import ClaudePermissions
    rows = []
    ClaudePermissions(frame, own.to_info()).load(lambda found, error: rows.extend(found or []))
    assert [r.text().split(" Allowed ")[0] for r in rows] == [
        "Read //c/Users/probe/GitHub/**. Read(//c/Users/probe/GitHub/**)."]
    frame._on_turn_event({"id": "own-1"}, "Hub probe", TurnEvent("finished", text="Listed."))
    frame.reply_text.SetValue("again")
    frame.on_send()
    command = fake_runner.instances[-1].command
    assert command[command.index("--allowedTools") + 1] == "Read(//c/Users/probe/GitHub/**)"


def _chat_permissions(frame, monkeypatch, drive, answers=()):
    """Open Chat, Chat Settings, Chat Permissions on the selected chat; ``drive(dialog)``
    runs while it's open. Confirmations answer from ``answers`` in turn."""
    from thechatplace.ui import dialogs
    asked, replies = [], list(answers)

    def message_box(text, title, style, parent=None):
        asked.append((text, style))
        return replies.pop(0) if replies else wx.OK
    monkeypatch.setattr(dialogs.wx, "MessageBox", message_box)
    seen = {}

    class Drives(dialogs.ChatPermissionsDialog):
        def ShowModal(self):
            seen["result"] = drive(self)
            return wx.ID_CANCEL
    monkeypatch.setattr("thechatplace.ui.main_frame.ChatPermissionsDialog", Drives)
    frame.on_chat_permissions()
    return seen.get("result"), asked


def _permission_delete_key(dialog):
    event = wx.KeyEvent(wx.wxEVT_KEY_DOWN)
    event.SetKeyCode(wx.WXK_DELETE)
    dialog._on_list_key(event)


def test_chat_permissions_lists_rules_and_delete_removes_after_confirming(frame, env,
                                                                          fake_runner, monkeypatch):
    frame.store.update("own-1", allowed_tools=["Bash(git push:*)", "WebSearch", "Bash(npm test)"],
                       allowed_tools_at={"WebSearch": 1_792_400_000_000})
    select(frame, "Hub probe")
    frame.on_open_session()

    def drive(dialog):
        rows = list(dialog.list.GetStrings())
        assert dialog.GetTitle() == "Chat Permissions: Hub probe"
        assert rows[0] == "Run git push (any arguments). Bash(git push:*). Allowed: time not recorded."
        assert rows[1].startswith("Search the web. WebSearch. Allowed ")
        assert dialog.list.GetName() == "Allowed for this chat, 3"
        dialog.list.SetSelection(1)
        _permission_delete_key(dialog)      # answered No: nothing goes
        assert dialog.list.GetCount() == 3
        _permission_delete_key(dialog)      # answered Yes
        # The row that took its place is selected.
        return list(dialog.list.GetStrings()), dialog.list.GetSelection(), dialog.mode.GetValue()
    (after, selected, mode), asked = _chat_permissions(frame, monkeypatch, drive, [wx.NO, wx.YES])
    assert mode
    assert [text for text, _style in asked] == [
        "Remove this rule? Search the web. Claude will ask again from the next turn."] * 2
    assert all(style & wx.NO_DEFAULT for _text, style in asked)
    assert after == ["Run git push (any arguments). Bash(git push:*). Allowed: time not recorded.",
                     "Run npm test. Bash(npm test). Allowed: time not recorded."]
    assert selected == 1
    assert frame.store.get("own-1").allowed_tools == ["Bash(git push:*)", "Bash(npm test)"]
    assert env["feedback"][-1] == "Removed. Claude will ask again from the next turn."
    # The next turn is given only what's left.
    frame.reply_text.SetValue("and tag it")
    frame.on_send()
    command = fake_runner.instances[-1].command
    start = command.index("--allowedTools") + 1
    assert command[start:start + 2] == ["Bash(git push:*)", "Bash(npm test)"]
    assert "WebSearch" not in command


def test_chat_permissions_remove_all_then_the_empty_sentence(frame, env, fake_runner, monkeypatch):
    from thechatplace import chat_permissions
    frame.store.update("own-1", allowed_tools=["Bash(git push:*)", "WebSearch"])
    select(frame, "Hub probe")
    frame.on_open_session()

    def drive(dialog):
        dialog.on_remove_all()
        rows = list(dialog.list.GetStrings())
        dialog.on_remove()   # nothing left: says so, asks nothing
        return rows, dialog.list.GetName()
    (rows, name), asked = _chat_permissions(frame, monkeypatch, drive, [wx.YES])
    assert rows == [chat_permissions.EMPTY] and name == "Allowed for this chat, 0"
    assert asked[0][0] == "Remove all 2 rules from this chat? Claude will ask again from the next turn."
    assert asked[1][0] == "There's no rule to remove. " + chat_permissions.EMPTY
    assert frame.store.get("own-1").allowed_tools == []
    frame.reply_text.SetValue("again")
    frame.on_send()
    assert "--allowedTools" not in fake_runner.instances[-1].command


def test_chat_permissions_says_a_running_turn_keeps_its_rules(frame, env, monkeypatch):
    from thechatplace import chat_permissions
    _waiting_turn(frame)
    note, _asked = _chat_permissions(frame, monkeypatch, lambda dialog: dialog.note.GetValue())
    assert note.startswith(chat_permissions.CLAUDE_RUNNING)


def test_chat_permissions_shows_claude_codes_own_rules_for_the_folder(frame, env, monkeypatch):
    """Read only, on a worker, after the chat's own rules (#336)."""
    from thechatplace import claude_settings
    folder_rules = [claude_settings.SettingsRule("allow", "Bash(npm test)", "your settings",
                                                 "C:/probe/.claude/settings.json"),
                    claude_settings.SettingsRule("allow", "Bash(make)", "this folder's shared settings",
                                                 "C:/probe/work/.claude/settings.json", applied=False)]
    asked = []
    monkeypatch.setattr(claude_settings, "rules_for", lambda folder: asked.append(folder) or (folder_rules, []))
    select(frame, "Hub probe")

    def drive(dialog):
        pump(lambda: "From Claude Code's own settings" in dialog.note.GetValue())
        return dialog.note.GetValue(), list(dialog.list.GetStrings())
    (note, rows), _asked = _chat_permissions(frame, monkeypatch, drive)
    assert asked == [frame.store.get("own-1").cwd]
    assert "Allowed without asking: Run npm test. Bash(npm test). From your settings" in note
    assert "Not applied until this exact folder is trusted in Claude Code" in note
    # Read only: never rows of the chat's own list, so never removed here.
    assert not any("npm test" in row for row in rows)


def test_chat_permissions_is_for_chats_started_here(frame, env, monkeypatch):
    select(frame, "Quiet one")
    result, _asked = _chat_permissions(frame, monkeypatch, lambda dialog: "opened")
    assert result is None
    assert "read-only here" in env["feedback"][-1]


def test_chat_permissions_change_uses_change_permission_mode(frame, env, monkeypatch):
    select(frame, "Hub probe")
    monkeypatch.setattr(frame, "_change_setting", lambda *args, **kwargs: "acceptEdits")

    def drive(dialog):
        dialog.on_change()
        return dialog.mode.GetValue()
    mode, _asked = _chat_permissions(frame, monkeypatch, drive)
    assert mode.startswith("Accept edits")
    assert frame.store.get("own-1").permission_mode == "acceptEdits"


def test_chat_permissions_reads_native_rules_again_after_a_mode_change(frame):
    """What a Codex rule means can depend on the mode (never-ask refuses a
    rule that says to ask), so Change re-reads the rules (#307)."""
    from types import SimpleNamespace
    from thechatplace.ui.dialogs import ChatPermissionsDialog
    state = {"mode": "Asks"}
    host = SimpleNamespace(mode_text=lambda: state["mode"], can_change_mode=lambda: (True, ""),
                           change_mode=lambda done: (state.update(mode="Never asks"), done()),
                           note=lambda: "Note.", load=lambda done: done([], None),
                           native_pending="Checking...",
                           native=lambda done: done("Rules while " + state["mode"]))
    dialog = ChatPermissionsDialog(frame, "Probe", host)
    try:
        assert dialog.note.GetValue() == "Note.\n\nRules while Asks"
        dialog.on_change()
        assert dialog.mode.GetValue() == "Never asks"
        assert dialog.note.GetValue() == "Note.\n\nRules while Never asks"
    finally:
        dialog.Destroy()


def test_chat_permissions_shows_a_worker_failure_and_never_claims_removal(frame, monkeypatch):
    from types import SimpleNamespace
    from thechatplace import chat_permissions
    from thechatplace.ui.dialogs import ChatPermissionsDialog
    rows = chat_permissions.claude_rows(["WebSearch"])
    pending = {}
    host = SimpleNamespace(mode_text=lambda: "Auto", can_change_mode=lambda: (False, "Busy now."),
                           change_mode=lambda done: done(), note=lambda: "Note.",
                           load=lambda done: done(rows, None),
                           remove=lambda rule_id, done: pending.setdefault("done", done))
    told = []
    monkeypatch.setattr("thechatplace.ui.dialogs.wx.MessageBox",
                        lambda text, *a, **k: told.append(text) or wx.YES)
    dialog = ChatPermissionsDialog(frame, "Probe", host)
    try:
        dialog.on_remove()
        assert dialog.busy and dialog.list.GetCount() == 1
        dialog.on_remove()   # still waiting on the first: no second removal
        assert told[-1].startswith("Still finishing the last change")
        pending["done"](None, "It couldn't be saved.")
        assert told[-1] == "Couldn't remove it. It couldn't be saved."
        assert list(dialog.list.GetStrings()) == [rows[0].text()]
        dialog.on_change()
        assert told[-1] == "Busy now."
    finally:
        dialog.Destroy()
    failing = SimpleNamespace(**{**vars(host), "load": lambda done: done(None, "The store is unreadable.")})
    dialog = ChatPermissionsDialog(frame, "Probe", failing)
    try:
        assert list(dialog.list.GetStrings()) == [
            "Couldn't read this chat's permissions. The store is unreadable."]
        # Unknown isn't "nothing allowed": no count, and Remove says why.
        assert dialog.list.GetName() == "Allowed for this chat"
        dialog.on_remove()
        assert told[-1].startswith("Couldn't read this chat's permissions.")
        dialog.on_remove_all()
        assert "Nothing is allowed" not in told[-1]
    finally:
        dialog.Destroy()
    loading = {}
    slow = SimpleNamespace(**{**vars(host), "load": lambda done: loading.setdefault("done", done)})
    dialog = ChatPermissionsDialog(frame, "Probe", slow)
    try:
        dialog.on_remove()
        assert told[-1].startswith("Still checking what this chat allows")
        loading["done"](rows, None)
        assert dialog.list.GetName() == "Allowed for this chat, 1"
    finally:
        dialog.Destroy()


def test_chat_permissions_for_a_codex_chat_shows_empty_remembered_list(frame, env, monkeypatch):
    from thechatplace import chat_permissions
    record = OwnSession("codex-own", "Codex chat", str(env["tmp"]), provider="codex",
                        provider_options={"sandbox": "read-only", "approval_policy": "on-request"})
    frame.store.add(record)
    monkeypatch.setattr(frame, "_selected_session", lambda: record.to_info())
    from thechatplace.codex_saved_rules import SavedRule
    monkeypatch.setattr(frame, "_load_codex_saved_rules", lambda folder, done: done(
        ([SavedRule("allow", "git push", "/codex/rules/default.rules")], [], 0, ""), False))
    monkeypatch.setattr(frame, '_codex_work', lambda action, done: done((), False))

    def drive(dialog):
        return (list(dialog.list.GetStrings()), dialog.list.GetName(), dialog.remove_btn,
                dialog.remove_all_btn, dialog.mode.GetValue(), dialog.note.GetValue())
    (rows, name, remove, remove_all, mode, note), asked = _chat_permissions(frame, monkeypatch, drive)
    assert rows == ['No command approvals are remembered for this chat.'] and name == "Allowed for this chat, 0"
    assert remove is not None and remove_all is not None and not asked
    assert mode == "Read-only; asks before allowing changes"
    assert note.startswith('Selected reviewer: human review.')
    assert 'Removal applies before the next approval is sent' in note
    assert "From Codex's own saved rules." in note
    assert "Allowed without asking: commands starting with git push." in note
    assert "Nothing is allowed beyond the permission mode" not in note


def test_chat_permissions_codex_removal_uses_backend_and_restores_selection(frame, env, monkeypatch):
    from thechatplace.providers.codex_permissions import CodexChatRule
    record = OwnSession('codex-own', 'Codex chat', str(env['tmp']), provider='codex')
    frame.store.add(record)
    rules = [CodexChatRule('a' * 32, ('git', 'commit'), record.cwd, ('direct',), 1792400000000),
             CodexChatRule('b' * 32, ('git', 'push'), record.cwd, ('direct',), 1792400000000)]
    def action(name, target, *args):
        assert target is record
        if name == 'remove_chat_rule':
            rules[:] = [r for r in rules if r.rule_id != args[0]]
        return tuple(rules)
    monkeypatch.setattr(frame.sessions, 'owned_action', action)
    monkeypatch.setattr(frame, '_selected_session', lambda: record.to_info())
    monkeypatch.setattr(frame, '_load_codex_saved_rules', lambda folder, done: done(([], [], 0, ""), False))
    def drive(dialog):
        pump(lambda: dialog.loaded)
        dialog.list.SetSelection(0)
        _permission_delete_key(dialog)
        pump(lambda: len(dialog.rows) == 1)
        return dialog.list.GetSelection(), dialog.list.GetString(0)
    (selection, text), asked = _chat_permissions(frame, monkeypatch, drive, [wx.YES])
    assert selection == 0 and text.startswith('Run git push')
    assert 'Codex will ask again on the next matching request' in asked[0][0]
    assert [r.prefix for r in rules] == [('git', 'push')]


def test_chat_permissions_backspace_is_a_macs_delete(frame, env, monkeypatch):
    frame.store.update("own-1", allowed_tools=["WebSearch"])
    select(frame, "Hub probe")

    def drive(dialog):
        event = wx.KeyEvent(wx.wxEVT_KEY_DOWN)
        event.SetKeyCode(wx.WXK_BACK)
        dialog._on_list_key(event)
        return list(dialog.list.GetStrings())
    rows, asked = _chat_permissions(frame, monkeypatch, drive, [wx.YES])
    assert asked[0][0] == "Remove this rule? Search the web. Claude will ask again from the next turn."
    assert frame.store.get("own-1").allowed_tools == []


def test_change_permission_mode_for_chat_permissions_changes_that_chat(frame, env, monkeypatch):
    other = OwnSession("own-2", "Second chat", str(env["tmp"]), last_activity_ms=now_ms())
    frame.store.add(other)
    select(frame, "Hub probe")
    frame.on_open_session()          # Hub probe is loaded...
    monkeypatch.setattr(frame, "_change_setting", lambda *args, **kwargs: "plan")
    frame.on_change_permission_mode(other.to_info())   # ...but Chat Permissions shows Second chat
    assert frame.store.get("own-2").permission_mode == "plan"
    assert frame.store.get("own-1").permission_mode != "plan"


def test_plan_approval_keeps_the_new_mode(frame, env, monkeypatch):
    from thechatplace.ui import dialogs
    frame.store.update("own-1", permission_mode="plan")
    runner = _waiting_turn(frame, _request("p1", "ExitPlanMode", {"plan": "# Plan\n1. Go"}))
    assert "plan is ready" in env["spoken"][-1]

    class Approves(dialogs.PlanDialog):
        def ShowModal(self):
            assert self.plan_text.GetValue() == "# Plan\n1. Go"
            assert self.mode.GetStringSelection().startswith("Accept edits")
            self.result = dialogs.PLAN_APPROVE
            return wx.ID_OK
    monkeypatch.setattr("thechatplace.ui.main_frame.PlanDialog", Approves)
    frame.on_answer()
    assert runner.responses[0][1]["updatedPermissions"] == [
        {"type": "setMode", "mode": "acceptEdits", "destination": "session"}]
    assert frame.store.get("own-1").permission_mode == "acceptEdits"
    assert env["feedback"][-1] == "Plan approved. Claude is carrying on in accept edits mode."


def test_approve_dont_start_approves_the_plan_and_stays_in_plan_mode(frame, env, monkeypatch):
    """#738: the button sends ExitPlanMode's deny with the fixed message and
    the note, and the chat's mode stays plan, so nothing starts by accident."""
    from thechatplace import claude_cli
    from thechatplace.ui import dialogs
    frame.store.update("own-1", permission_mode="plan")
    runner = _waiting_turn(frame, _request("p1", "ExitPlanMode", {"plan": "# Plan\n1. Go"}))

    class HoldsIt(dialogs.PlanDialog):
        def EndModal(self, code):
            self.ended = code

        def ShowModal(self):
            # Between Approve and Keep Planning, and Keep Planning is still
            # the default, so Enter never approves anything.
            buttons = [c for c in self.GetChildren() if isinstance(c, wx.Button)]
            assert [b.GetLabel() for b in buttons][-4:] == [
                "&Approve", "Approve, &Don't Start", "&Keep Planning", "Answer &Later"]
            assert self.GetDefaultItem() is self.keep_button
            self.note.SetValue("File it as an issue.")
            event = wx.CommandEvent(wx.wxEVT_BUTTON, self.hold_button.GetId())
            event.SetEventObject(self.hold_button)
            self.hold_button.ProcessWindowEvent(event)
            assert self.ended == wx.ID_OK and self.result == dialogs.PLAN_HOLD
            assert not self.approved
            return wx.ID_OK
    monkeypatch.setattr("thechatplace.ui.main_frame.PlanDialog", HoldsIt)
    frame.on_answer()
    sent = runner.responses[0][1]
    assert sent == {"behavior": "deny",
                    "message": claude_cli.PLAN_HELD_MESSAGE + "\n\nFile it as an issue."}
    assert frame.store.get("own-1").permission_mode == "plan"
    assert env["feedback"][-1] == "Plan approved. Claude won't start on it."


def test_question_answers_go_back_to_claude(frame, env, monkeypatch):
    from thechatplace.ui import dialogs
    questions = [{"question": "Which color?", "header": "Color",
                  "options": [{"label": "Red", "description": "Warm"}, {"label": "Blue"}]},
                 {"question": "Which toppings?", "multiSelect": True,
                  "options": [{"label": "Cheese"}, {"label": "Olives"}]}]
    request = _request("q1", "AskUserQuestion", {"questions": questions})
    runner = _waiting_turn(frame, request)

    class Answers(dialogs.QuestionDialog):
        def ShowModal(self):
            color, toppings = self._controls
            assert [c.GetLabel() for c in color[1]] == ["Red: Warm", "Blue",
                                                        "Other (type below)"]
            color[1][1].SetValue(True)
            toppings[1][0].SetValue(True)
            toppings[2].SetValue("anchovies")  # typing ticks Other
            assert toppings[1][2].GetValue()
            return wx.ID_OK
    monkeypatch.setattr("thechatplace.ui.main_frame.QuestionDialog", Answers)
    frame.on_answer()
    sent = runner.responses[0][1]
    assert sent["updatedInput"]["answers"] == {"Which color?": "Blue",
                                               "Which toppings?": "Cheese, anchovies"}
    assert env["feedback"][-1] == "Answer sent."


def test_a_question_carries_what_claude_wrote_just_before_asking(frame, env):
    """#415: the draft Claude asks about is in its text before the question.
    Only the text since its last other tool goes with it; AskUserQuestion's
    own tool event comes before the question and doesn't clear it."""
    select(frame, "Hub probe")
    frame.on_open_session()
    frame._runners["own-1"] = FakeRunner([], "", "", None)

    def turn(kind, text="", request=None):
        frame._on_turn_event({"id": "own-1"}, "Hub probe", TurnEvent(kind, text=text,
                                                                     request=request))
    turn("text", "Reading the notes.")
    turn("tool", "Bash")
    turn("text", "Started the build in the background.")
    turn("waiting", "Waiting for the build.")  # a pause ends the run of text too
    turn("text", "Here's the post:")
    turn("text", "The Chat Place 0.3.2 is out.")
    turn("tool", "AskUserQuestion")
    question = _request("q1", "AskUserQuestion", {"questions": [{"question": "Post it?"}]})
    turn("permission", question.summary(), question)
    assert question.said == "Here's the post:\n\nThe Chat Place 0.3.2 is out."
    # A new turn starts with nothing said.
    turn("finished", "Done.")
    frame._runners["own-1"] = FakeRunner([], "", "", None)
    turn("started")
    later = _request("q2", "AskUserQuestion", {"questions": [{"question": "Again?"}]})
    turn("permission", later.summary(), later)
    assert later.said == ""


def test_question_dialog_opens_on_the_question_and_shows_previews(frame):
    """#415: a read-only Question box first, with what was said before the
    question and each question in full; a Preview box for the option you're on."""
    from types import SimpleNamespace
    from thechatplace.ui.dialogs import QuestionDialog
    request = SimpleNamespace(said="Here's the post:\n\nThe Chat Place 0.3.2 is out.",
                              questions=lambda: [
        {"header": "Mastodon", "question": "Post this?",
         "options": [{"label": "Post it", "preview": "The Chat Place 0.3.2 is out."},
                     {"label": "Don't post"}]},
        {"header": "When", "question": "Now or later?", "options": [{"label": "Now"}]}])
    dialog = QuestionDialog(frame, "Probe", request)
    try:
        assert dialog.question_text.GetValue() == (
            "Here's the post:\n\nThe Chat Place 0.3.2 is out.\n\n"
            "Mastodon: Post this?\nWhen: Now or later?")
        assert dialog.question_text.HasFlag(wx.TE_READONLY)
        assert dialog.question_text.HasFlag(wx.TE_MULTILINE)
        # Starts on the first option's preview; follows the option you're on.
        (_kind, (post, dont, other), _text), _when = dialog._controls
        assert dialog.preview_text.GetValue() == "The Chat Place 0.3.2 is out."
        dialog._show_preview(dont)
        assert dialog.preview_text.GetValue() == "Don't post has no preview."
        dialog._show_preview(post)
        assert dialog.preview_text.GetValue() == "The Chat Place 0.3.2 is out."
        # In Tab order: the question, the options, then the preview.
        order = list(dialog.GetChildren())
        assert order.index(dialog.question_text) < order.index(dialog.preview_text)
    finally:
        dialog.Destroy()
    # No previews, no Preview box; no text before it, just the questions.
    plain = QuestionDialog(frame, "Probe", _Questions())
    try:
        assert plain.preview_text is None
        assert plain.question_text.GetValue().startswith("One: First?\nTwo: Second?")
    finally:
        plain.Destroy()


def test_turn_end_clears_waiting_and_a_late_answer_says_so(frame, env, monkeypatch):
    from thechatplace.claude_cli import allow_response
    runner = _waiting_turn(frame, _request())
    request = frame._pending["own-1"][0]
    frame._on_turn_event({"id": "own-1"}, "Hub probe", TurnEvent("failed", text="Stopped.",
                                                                 is_error=True))
    assert "own-1" not in frame._pending
    runner.ended = True
    frame._runners["own-1"] = runner
    frame._apply_answer("own-1", request, allow_response(request), "Allowed.", {})
    assert env["feedback"][-1] == "That isn't waiting any more: the turn has ended."


def test_permission_dialog_buttons(frame):
    from thechatplace.ui.dialogs import PermissionDialog
    plain = PermissionDialog(frame, "Hub probe", _request(tool="WebFetch",
                                                          tool_input={"url": "https://x"}))
    try:
        assert plain.session_button is None
        assert plain.request_text.GetValue().startswith("Claude wants to fetch https://x.")
        default = plain.GetDefaultItem()
        assert default.GetLabel() == "&Deny"
    finally:
        plain.Destroy()
    with_rule = PermissionDialog(frame, "Hub probe", _request(suggestions=[
        {"type": "addRules", "behavior": "allow",
         "rules": [{"toolName": "Bash", "ruleContent": "git push:*"}]}]))
    try:
        assert with_rule.session_button.GetName() == (
            "Allow, and don't ask again in this chat for Bash(git push:*)")
    finally:
        with_rule.Destroy()


# -- Continue Here (#189) ------------------------------------------------------------------


def _continue(frame, env, monkeypatch, message="Carry on from here"):
    from thechatplace.ui import dialogs
    seen = {}

    class Fills(dialogs.NewSessionDialog):
        def ShowModal(self):
            seen["title"] = self.GetTitle()
            seen["folder_editable"] = self.folder.IsEditable()
            seen["name"] = self.title_text.GetValue()
            self.message.SetValue(message)
            return wx.ID_OK
    monkeypatch.setattr("thechatplace.ui.main_frame.NewSessionDialog", Fills)
    frame.on_continue_here()
    return seen


def test_continue_here_forks_a_desktop_session(frame, env, fake_runner, monkeypatch):
    folder = env["tmp"] / "repo"
    folder.mkdir()
    add_desktop(env, "local_c", "cli-c", "Desktop work", cwd=str(folder))
    add_transcript(env, str(folder), "cli-c", [user_text("Earlier question")])
    frame.refresh_sessions(force=True, resort=True)
    settle(frame)
    select(frame, "Desktop work")
    frame.on_open_session()
    assert frame.continue_btn.IsShown()
    seen = _continue(frame, env, monkeypatch)
    assert seen == {"title": "Continue Here: Desktop work", "folder_editable": False,
                    "name": "Desktop work (continued)"}
    runner = fake_runner.instances[-1]
    command = runner.command
    assert command[command.index("--resume") + 1] == "cli-c"
    assert "--fork-session" in command
    new_id = command[command.index("--session-id") + 1]
    assert new_id != "cli-c"
    assert runner.cwd == str(folder) and runner.prompt == "Carry on from here"
    own = frame.store.get(new_id)
    assert own.fork_source == "cli-c" and own.forked_from == "Desktop work"
    assert frame._open.cli_session_id == new_id
    assert frame.session_heading.GetLabel().endswith(", continued from Desktop work.")
    # If that first turn never got going, Send copies the session again.
    frame._on_turn_event({"id": new_id}, "Desktop work (continued)",
                         TurnEvent("failed", text="not signed in", is_error=True))
    frame.reply_text.SetValue("again")
    frame.on_send()
    again = fake_runner.instances[-1].command
    assert again[again.index("--resume") + 1] == "cli-c" and "--fork-session" in again
    assert again[again.index("--session-id") + 1] == new_id


def test_continue_here_starts_with_the_tools_off_for_new_chats(frame, env, fake_runner,
                                                               monkeypatch):
    folder = env["tmp"] / "repo"
    folder.mkdir()
    add_desktop(env, "local_c", "cli-c", "Desktop work", cwd=str(folder))
    add_transcript(env, str(folder), "cli-c", [user_text("Earlier question")])
    frame.refresh_sessions(force=True, resort=True)
    settle(frame)
    select(frame, "Desktop work")
    frame.on_open_session()
    frame.speech.mcp_off_for_new_chats = ["claude.ai Shop"]
    _continue(frame, env, monkeypatch)
    assert frame.store.get(frame._open.cli_session_id).disabled_mcp == ["claude.ai Shop"]
    assert fake_runner.instances[-1].disabled_mcp == ["claude.ai Shop"]


def test_continue_here_keeps_showing_tool_activity(frame, env, fake_runner, monkeypatch):
    """#162: carried on here, the tool calls you were following stay shown."""
    folder = env["tmp"] / "repo"
    folder.mkdir()
    add_desktop(env, "local_c", "cli-c", "Desktop work", cwd=str(folder))
    add_transcript(env, str(folder), "cli-c", [user_text("Earlier question")])
    frame.refresh_sessions(force=True, resort=True)
    settle(frame)
    select(frame, "Desktop work")
    frame.on_open_session()
    frame._set_activity(True)
    _continue(frame, env, monkeypatch)
    assert frame._open.cli_session_id != "cli-c"
    assert frame._show_activity and frame.activity_check.GetValue()
    assert frame._open.key in frame.tool_activity


def test_continue_here_needs_a_transcript_and_a_desktop_session(frame, env, fake_runner,
                                                                monkeypatch):
    select(frame, "Quiet one")  # no transcript on disk
    frame.on_continue_here()
    assert "no longer on disk" in env["boxes"][-1]
    select(frame, "Hub probe")
    frame.on_continue_here()
    assert env["feedback"][-1] == ("Hub probe is already a Chat Place session; "
                                   "reply to it here.")
    assert fake_runner.instances == []


# -- the desktop app's Cowork sessions (#91) ----------------------------------------------


def add_cowork(env, local, cli, title, *records):
    """A Cowork session, laid out as the desktop app does: metadata, and a
    folder beside it that is the session's own Claude Code home."""
    folder = env["cowork"] / "acct" / "org"
    folder.mkdir(parents=True, exist_ok=True)
    cwd = str(folder / local / "outputs")
    (folder / f"{local}.json").write_text(json.dumps(
        {"sessionId": local, "cliSessionId": cli, "cwd": cwd, "title": title,
         "isArchived": False, "lastActivityAt": now_ms() - 30_000}), encoding="utf-8")
    projects = (platform_paths.long_path(folder / local / ".claude") / "projects"
                / platform_paths.encode_cwd(cwd))
    projects.mkdir(parents=True)
    (projects / f"{cli}.jsonl").write_text("\n".join(lines(*records)) + "\n", encoding="utf-8")


def test_cowork_session_reads_opens_in_claude_and_wont_continue(frame, env, fake_runner,
                                                                monkeypatch):
    add_cowork(env, "local_cw", "cli-cw", "Sort the receipts",
               user_text("Total these"), assistant_block(text_block("It's 42 dollars."), "m1"))
    frame.refresh_sessions(force=True, resort=True)
    settle(frame)
    row = select(frame, "Sort the receipts")
    assert frame.session_list.GetString(row).endswith("Cowork session")
    frame.on_open_session()
    assert pump(lambda: frame._chat_loaded and frame.chat_list.GetCount() == 2)
    assert "It's 42 dollars." in frame.chat_list.GetString(1)
    assert frame.session_heading.GetLabel().endswith(
        "Claude desktop app Cowork session, read-only.")
    assert frame.desktop_reply.IsShown() and not frame.own_reply.IsShown()
    assert not frame.continue_btn.IsShown()
    assert "Cowork" in frame.desktop_note.GetValue()
    frame.on_send()  # read-only, like any desktop app session
    assert frame._runners == {}
    frame.on_open_in_claude()
    assert env["opened"] == ["claude://claude.ai/cowork/local_cw"]
    frame.on_continue_here()
    assert "can't be continued here" in env["boxes"][-1]
    assert fake_runner.instances == []
    # A Code session after it gets its note and Continue Here back.
    select(frame, "Quiet one")
    frame.on_open_session()
    assert frame.continue_btn.IsShown()
    assert "Continue Here starts" in frame.desktop_note.GetValue()


def test_cowork_missing_transcript_and_bug_report_count(frame, env, monkeypatch):
    folder = env["cowork"] / "acct" / "org"
    folder.mkdir(parents=True)
    (folder / "local_gone.json").write_text(json.dumps(
        {"sessionId": "local_gone", "cliSessionId": "cli-gone", "cwd": "C:\\x\\outputs",
         "title": "Gone one", "isArchived": False, "lastActivityAt": now_ms()}),
        encoding="utf-8")
    frame.refresh_sessions(force=True, resort=True)
    settle(frame)
    select(frame, "Gone one")
    frame.on_open_session()
    assert pump(lambda: frame._chat_loaded)
    assert frame.chat_list.GetString(0).startswith("No transcript: this Cowork session's")
    fills = _fake_bug_dialog(monkeypatch, "open", ("T", "W", "E", ""))
    _report_bug(frame)
    assert any(line.startswith("Sessions listed: Claude: 2 desktop app Code, 1 desktop app "
                               "Cowork, 1 Chat Place") for line in fills.seen)


def test_cowork_view_shows_only_cowork_sessions(frame, env):
    from old_views import VIEW_COWORK
    add_cowork(env, "local_cw", "cli-cw", "Sort the receipts", user_text("Hi"))
    frame.refresh_sessions(force=True, resort=True)
    settle(frame)
    show_view(frame, VIEW_COWORK)
    assert [frame.session_list.GetString(i).split(",")[0]
            for i in range(frame.session_list.GetCount())] == ["Sort the receipts"]


# -- sessions started in a terminal (#158) ---------------------------------------------------


def add_terminal(env, monkeypatch, cli, cwd, *records):
    """A session started by typing claude in a terminal: a transcript whose
    records say so, and no metadata file. The list looks for them in the
    env's projects folder."""
    monkeypatch.setattr(hub, "terminal_projects_dir", lambda: env["projects"])
    stamped = [dict(r, entrypoint="cli", cwd=cwd) if r.get("type") in ("user", "assistant")
               else r for r in records]
    return add_transcript(env, cwd, cli, stamped)


def test_terminal_session_reads_is_read_only_and_continues(frame, env, fake_runner,
                                                           monkeypatch):
    folder = env["tmp"] / "notes"
    folder.mkdir()
    add_terminal(env, monkeypatch, "term-1", str(folder), user_text("Tidy my notes"),
                 assistant_block(text_block("Sorted them by date."), "m1"))
    frame.refresh_sessions(force=True, resort=True)
    settle(frame)
    row = select(frame, "Tidy my notes")
    assert "terminal session" in frame.session_list.GetString(row)
    frame.on_open_session()
    assert pump(lambda: frame._chat_loaded and frame.chat_list.GetCount() == 2)
    assert "Sorted them by date." in frame.chat_list.GetString(1)
    assert frame.session_heading.GetLabel().endswith("Terminal session, read-only.")
    assert frame.desktop_reply.IsShown() and not frame.own_reply.IsShown()
    assert frame.continue_btn.IsShown() and not frame.reply_claude_btn.IsShown()
    assert "typing claude in a terminal" in frame.desktop_note.GetValue()
    frame.on_send()  # read-only
    assert frame._runners == {}
    frame.on_open_in_claude()
    assert "started in a terminal" in env["boxes"][-1] and env["opened"] == []
    frame.on_delete_permanently()
    assert env["feedback"][-1] == ("Tidy my notes is a terminal session: The Chat Place "
                                   "doesn't delete it. Here it can only be hidden.")
    seen = _continue(frame, env, monkeypatch)
    assert seen["name"] == "Tidy my notes (continued)"
    command = fake_runner.instances[-1].command
    assert command[command.index("--resume") + 1] == "term-1" and "--fork-session" in command
    new_id = command[command.index("--session-id") + 1]
    assert frame.store.get(new_id).forked_from == "Tidy my notes"
    # A desktop app session after it gets its Open in Claude button back.
    select(frame, "Quiet one")
    frame.on_open_session()
    assert frame.reply_claude_btn.IsShown()
    assert "belongs to the Claude desktop app" in frame.desktop_note.GetValue()


def test_terminal_session_waiting_on_you_is_announced(frame, env, monkeypatch):
    """A permission or question up in the terminal: Claude Code's live file
    says "waiting", and the session needs you, not "finished"."""
    add_terminal(env, monkeypatch, "term-1", "C:\\T\\Docs", user_text("Clean the drive"))
    original = hub.load_live_status
    monkeypatch.setattr(hub, "load_live_status",
                        lambda directory=None, alive=None, started=None: original(
                            directory, alive=lambda pid: True, started=lambda pid: None))
    monkeypatch.setattr(frame, "_app_is_active", lambda: False)
    live = env["live"] / "4242.json"
    live.write_text(json.dumps({"pid": 4242, "sessionId": "term-1", "status": "busy"}))
    frame.refresh_sessions(force=True, resort=True)
    settle(frame)
    assert next(s for s in frame._snapshot.sessions if s.is_terminal).state == "working"
    live.write_text(json.dumps({"pid": 4242, "sessionId": "term-1", "status": "waiting",
                                "waitingFor": "dialog open"}))
    frame.refresh_sessions(force=True, resort=True)
    settle(frame)
    assert env["notified"][-1] == ("Clean the drive needs you", "dialog open", "terminal:term-1")
    row = select(frame, "Clean the drive")
    assert "needs you: dialog open" in frame.session_list.GetString(row)


def test_terminal_view_menu_filter_and_bug_report(frame, env, monkeypatch):
    from old_views import VIEW_DESKTOP, VIEW_TERMINAL
    add_terminal(env, monkeypatch, "term-1", "C:\\T\\Docs", user_text("Plan the trip"))
    frame.refresh_sessions(force=True, resort=True)
    settle(frame)
    show_view(frame, VIEW_TERMINAL)
    assert [frame.session_list.GetString(i).split(",")[0]
            for i in range(frame.session_list.GetCount())] == ["Plan the trip"]
    show_view(frame, VIEW_DESKTOP)
    assert "Plan the trip" not in [frame.session_list.GetString(i).split(",")[0]
                                   for i in range(frame.session_list.GetCount())]
    show_view(frame, "all")
    assert frame._filter_text(next(s for s in frame._snapshot.sessions
                                   if s.is_terminal)).endswith(" terminal")
    monkeypatch.setattr(wx.Window, "FindFocus", staticmethod(lambda: frame.session_list))
    select(frame, "Plan the trip")
    menu, _actions = frame._session_menu()
    assert _enabled(menu, "Con&tinue Here") and not _enabled(menu, "Open in &Claude")
    fills = _fake_bug_dialog(monkeypatch, "open", ("T", "W", "E", ""))
    _report_bug(frame)
    assert any(line.startswith("Sessions listed: Claude: 2 desktop app, 1 Chat Place, 1 terminal")
               for line in fills.seen)


def test_cowork_session_menu_remote_control_and_filter(frame, env, monkeypatch):
    add_cowork(env, "local_cw", "cli-cw", "Sort the receipts", user_text("Hi"))
    frame.refresh_sessions(force=True, resort=True)
    settle(frame)
    assert frame._snapshot.cowork_cli_ids == {"cli-cw"}
    monkeypatch.setattr(wx.Window, "FindFocus", staticmethod(lambda: frame.session_list))
    select(frame, "Sort the receipts")
    menu, _actions = frame._session_menu()
    # Listed, but heard as unavailable, as its button is hidden.
    assert "Con&tinue Here..." in _labels(menu) and not _enabled(menu, "Con&tinue Here")
    menu.Destroy()
    offered = []
    monkeypatch.setattr(frame, "_choose",
                        lambda title, prompt, choices, **_: offered.extend(choices) or None)
    frame.on_remote_control()
    assert offered and not any("Continue it here" in choice for choice in offered)
    # Ctrl+F finds it by "Cowork", though its folder has another name.
    frame._set_session_search("cowork receipts")
    assert [frame.session_list.GetString(i).split(",")[0]
            for i in range(frame.session_list.GetCount())] == ["Sort the receipts"]


# -- full messages as a formatted page (#190) ----------------------------------------------


def _load_reply(frame, env, text):
    frame.speech.formatted_messages = True  # the setting's own default is off on Linux
    add_transcript(env, "C:\\G\\Repo", "cli-a", [
        user_text("Show me"), assistant_block(text_block(text), "m1")])
    select(frame, "Quiet one")
    frame.on_open_session()
    assert pump(lambda: frame._chat_loaded and frame.chat_list.GetCount() == 2)


def _fake_viewer(monkeypatch, result):
    from thechatplace.ui import main_frame
    shown = []

    class FakeViewer:
        def __init__(self, parent, title, page):
            shown.append((title, page))

        def ShowModal(self):
            return result

        def Destroy(self):
            pass
    monkeypatch.setattr(main_frame, "formatted_view_available", lambda: True)
    monkeypatch.setattr(main_frame, "FormattedMessageDialog", FakeViewer)
    return shown


def test_full_message_opens_as_a_formatted_page(frame, env, monkeypatch):
    _load_reply(frame, env, "## Result\n\n| a | b |\n|---|---|\n| 1 | 2 |")
    shown = _fake_viewer(monkeypatch, wx.ID_CANCEL)
    plain = []
    monkeypatch.setattr("thechatplace.ui.main_frame.MessageDialog",
                        lambda *a: plain.append(a) or pytest.fail("plain text opened"))
    frame.on_read_message()
    title, page = shown[0]
    assert title == "Message: Claude"
    # The speaker is heading 1 and the message's "## Result" moves under it (#341).
    assert "<h1>Claude</h1>\n<h3>Result</h3>" in page and "<th>a</th>" in page and "<td>2</td>" in page


def test_read_as_plain_text_and_the_setting_open_the_text_box(frame, env, monkeypatch):
    from thechatplace.ui.dialogs import ID_PLAIN_TEXT, MessageDialog
    _load_reply(frame, env, "## Result")
    shown = _fake_viewer(monkeypatch, ID_PLAIN_TEXT)
    opened = []

    class Plain(MessageDialog):
        def ShowModal(self):
            opened.append(self.text.GetValue())
            return wx.ID_CANCEL
    monkeypatch.setattr("thechatplace.ui.main_frame.MessageDialog", Plain)
    frame.on_read_message()
    assert len(shown) == 1 and opened == ["## Result"]
    frame.speech.formatted_messages = False
    frame.on_read_message()
    assert len(shown) == 1 and len(opened) == 2  # straight to the text box


def test_a_formatted_page_that_never_loads_opens_as_plain_text_and_says_why(frame, env,
                                                                           monkeypatch):
    # #693: WebView2 157 crashed again and again, and every page was blank.
    # A page that gives up says why once, and the message opens as text.
    from thechatplace.ui import main_frame
    from thechatplace.ui.dialogs import FORMATTED_BROKEN_TEXT, ID_PLAIN_TEXT, MessageDialog
    _load_reply(frame, env, "## Result")

    class Dead:
        failed = True

        def __init__(self, parent, title, page):
            pass

        def ShowModal(self):
            return ID_PLAIN_TEXT

        def Destroy(self):
            pass
    monkeypatch.setattr(main_frame, "formatted_view_available", lambda: True)
    monkeypatch.setattr(main_frame, "FormattedMessageDialog", Dead)
    opened = []

    class Plain(MessageDialog):
        def ShowModal(self):
            opened.append(self.text.GetValue())
            return wx.ID_CANCEL
    monkeypatch.setattr(main_frame, "MessageDialog", Plain)
    # Real timers don't fire in these tests; the delay is recorded instead.
    delays = []
    monkeypatch.setattr(main_frame.wx, "CallLater",
                        lambda ms, fn, *args: delays.append(ms) or wx.CallAfter(fn, *args))
    frame.on_read_message()
    assert opened == ["## Result"]
    # Said a moment after the text box opens, so it isn't cut off by it.
    assert delays and delays[-1] >= 1000
    assert pump(lambda: env["feedback"] and env["feedback"][-1] == FORMATTED_BROKEN_TEXT)


def test_settings_dialog_has_the_formatted_page_choice(frame):
    from thechatplace.ui.dialogs import SettingsDialog
    dialog = SettingsDialog(frame, speech.SpeechSettings(formatted_messages=False),
                            speech.default_options())
    try:
        assert not dialog.formatted.GetValue()
        dialog.formatted.SetValue(True)
        assert dialog.get_settings().formatted_messages
    finally:
        dialog.Destroy()


def test_f1_shows_the_shortcuts_page_or_the_text_box(frame, env, monkeypatch):
    from thechatplace.ui.dialogs import ID_PLAIN_TEXT
    shown = _fake_viewer(monkeypatch, wx.ID_CANCEL)
    texts = []
    monkeypatch.setattr(frame, "_modal", lambda dialog: texts.append(dialog) or dialog.Destroy())
    frame.on_shortcuts()
    assert shown[0][0] == "Keyboard Shortcuts"
    assert ">Session list</h2>" in shown[0][1] and texts == []
    shown2 = _fake_viewer(monkeypatch, ID_PLAIN_TEXT)
    frame.on_shortcuts()
    assert len(shown2) == 1 and len(texts) == 1  # Read as Plain Text: the text box


def test_help_user_guide_shows_the_guide_page_or_the_text_box(frame, env, monkeypatch):
    # #104: the guide shipped in assets, as a page read by heading, or the
    # text box on Read as Plain Text or without the formatted view.
    from thechatplace.ui.dialogs import ID_PLAIN_TEXT, MessageDialog
    texts = []
    monkeypatch.setattr(frame, "_modal", lambda dialog: texts.append(dialog) or dialog.Destroy())
    shown = _fake_viewer(monkeypatch, wx.ID_CANCEL)
    frame.on_user_guide()
    assert shown[0][0] == "User Guide"
    assert "<h1>The Chat Place User Guide</h1>" in shown[0][1]
    assert ">Permissions and questions</h2>" in shown[0][1] and texts == []
    _fake_viewer(monkeypatch, ID_PLAIN_TEXT)
    frame.on_user_guide()
    assert len(texts) == 1 and isinstance(texts[0], MessageDialog)


def test_help_user_guide_text_box_has_no_markdown(frame, env, monkeypatch):
    # Without the formatted view (a Mac, or no WebView2): straight to the text
    # box, as clean text.
    seen = []
    monkeypatch.setattr(frame, "_modal",
                        lambda dialog: seen.append(dialog.text.GetValue()) or dialog.Destroy())
    frame.on_user_guide()
    assert seen and seen[0].startswith("The Chat Place User Guide")
    assert "**" not in seen[0] and "](" not in seen[0]


def test_help_user_guide_says_so_when_the_guide_is_missing(frame, env, monkeypatch, tmp_path):
    from thechatplace.ui import main_frame
    boxes = []
    monkeypatch.setattr(main_frame.wx, "MessageBox",
                        lambda message, caption, *a: boxes.append((message, caption)))
    monkeypatch.setattr(platform_paths, "user_guide_path", lambda: tmp_path / "missing.md")
    frame.on_user_guide()
    assert boxes and boxes[0][0].startswith("Couldn't open the user guide")
    assert boxes[0][1] == "The Chat Place"


def test_no_menu_repeats_an_access_letter(frame):
    # A letter two items share only moves between them (#104: User Guide
    # first took Check for Updates' U). Each menu, and each submenu, on its own.
    def letter(label):
        label = label.replace("&&", "")
        at = label.find("&")
        return label[at + 1].lower() if 0 <= at < len(label) - 1 else None

    def check(menu, where):
        letters = {}
        for item in menu.GetMenuItems():
            if item.IsSeparator():
                continue
            label = item.GetItemLabel().split("\t")[0]
            key = letter(label)
            if key:
                assert key not in letters, f"{where}: {label!r} and {letters[key]!r} share {key}"
                letters[key] = label
            if item.GetSubMenu():
                check(item.GetSubMenu(), f"{where}, {item.GetItemLabelText()}")

    bar = frame.GetMenuBar()
    for i in range(bar.GetMenuCount()):
        check(bar.GetMenu(i), bar.GetMenuLabelText(i))


def test_shortcuts_and_messages_fall_back_to_the_text_box(frame, env, monkeypatch):
    from thechatplace.ui import main_frame
    texts = []
    monkeypatch.setattr(frame, "_modal", lambda dialog: texts.append(dialog) or dialog.Destroy())
    # No WebView2 (the fixture's default): straight to the text box.
    frame.on_shortcuts()
    assert len(texts) == 1

    class Broken:
        def __init__(self, *args):
            raise RuntimeError("Couldn't show the formatted page: no runtime")
    monkeypatch.setattr(main_frame, "formatted_view_available", lambda: True)
    monkeypatch.setattr(main_frame, "FormattedMessageDialog", Broken)
    frame.on_shortcuts()
    assert len(texts) == 2
    assert status_field(frame.GetStatusBar()) == "Couldn't show the formatted page: no runtime"
    # Read Full Message takes the same way back to its text box.
    from thechatplace.ui.dialogs import MessageDialog
    _load_reply(frame, env, "## Result")
    opened = []

    class Plain(MessageDialog):
        def ShowModal(self):
            opened.append(self.text.GetValue())
            return wx.ID_CANCEL
    monkeypatch.setattr(main_frame, "MessageDialog", Plain)
    frame.on_read_message()
    assert opened == ["## Result"]


# -- sorting the session list ---------------------------------------------------------------


def test_sort_sessions_menu_reorders_keeps_place_and_remembers(frame, env):
    from thechatplace.speech import SpeechSettings
    assert frame.sort_items["status"].IsChecked()
    # Idle and a day old: last by status, first by title and by age.
    add_desktop(env, "local_z", "cli-z", "Aardvark", ago=86_400_000)
    frame.refresh_sessions(resort=True)
    settle(frame)
    titles = lambda: [s.split(",")[0] for s in frame.session_list.GetStrings()]  # noqa: E731
    assert titles() == ["Blocked one", "Hub probe", "Quiet one", "Aardvark"]
    select(frame, "Quiet one")
    frame.on_sort("title")
    settle(frame)
    assert titles() == ["Aardvark", "Blocked one", "Hub probe", "Quiet one"]
    assert frame.session_list.GetStringSelection().startswith("Quiet one")  # same session
    frame.on_sort("oldest")
    settle(frame)
    assert titles()[0] == "Aardvark" and titles()[-1] == "Hub probe"  # oldest first, newest last
    assert frame.session_list.GetStringSelection().startswith("Quiet one")  # same session
    assert frame.sort_items["oldest"].IsChecked() and not frame.sort_items["title"].IsChecked()
    assert env["feedback"][-1] == "Sessions sorted oldest first."
    assert SpeechSettings.load().session_order == "oldest"
    frame.on_sort("oldest")
    assert env["feedback"][-1] == "Sessions are already sorted oldest first."


def test_settings_dialog_keeps_the_sort_order(frame):
    from thechatplace.ui.dialogs import SettingsDialog
    dialog = SettingsDialog(frame, speech.SpeechSettings(session_order="folder"),
                            speech.default_options())
    try:
        assert dialog.get_settings().session_order == "folder"
    finally:
        dialog.Destroy()


def test_saved_sort_order_is_used_and_checked_at_start(env):
    from thechatplace.ui.main_frame import MainFrame
    speech.SpeechSettings(session_order="folder").save()
    add_desktop(env, "local_a", "cli-a", "Quiet one", cwd="C:\\G\\Zeta")
    add_desktop(env, "local_b", "cli-b", "Other", cwd="C:\\G\\Alpha")
    window = MainFrame(store=OwnSessionStore(env["tmp"] / "own.json"),
                       check_updates_at_start=False)
    try:
        assert pump(lambda: window.session_list.GetCount() == 2)
        assert [o for o, item in window.sort_items.items() if item.IsChecked()] == ["folder"]
        assert window.session_list.GetString(0).startswith("Other, Claude, Alpha")
    finally:
        fake_env.close_frame(window)


# -- F6, Shift+F6 and the status bar (#10) ---------------------------------------------------


def _walk(frame, monkeypatch, start, steps, forward=True):
    """Press F6 (or Shift+F6) ``steps`` times from ``start``; the panes visited."""
    focused = {"window": start}
    monkeypatch.setattr(wx.Window, "FindFocus", staticmethod(lambda: focused["window"]))
    targets = {frame.PANE_SESSIONS: frame.session_list, frame.PANE_MESSAGES: frame.chat_list,
               frame.PANE_STATUS: frame.status_text}
    visited = []

    def focus_pane(pane):
        visited.append(pane)
        focused["window"] = targets.get(pane, frame.reply_text)
    monkeypatch.setattr(frame, "focus_pane", focus_pane)
    for _ in range(steps):
        frame.cycle_focus(forward)
    return visited


def test_f6_with_nothing_loaded_skips_the_reply(frame, monkeypatch):
    assert _walk(frame, monkeypatch, frame.session_list, 3) == [
        frame.PANE_MESSAGES, frame.PANE_STATUS, frame.PANE_SESSIONS]
    assert _walk(frame, monkeypatch, frame.session_list, 3, forward=False) == [
        frame.PANE_STATUS, frame.PANE_MESSAGES, frame.PANE_SESSIONS]


def test_f6_with_a_session_loaded_visits_every_part(frame, monkeypatch):
    select(frame, "Hub probe")
    frame.on_open_session()
    assert _walk(frame, monkeypatch, frame.session_list, 4) == [
        frame.PANE_MESSAGES, frame.PANE_REPLY, frame.PANE_STATUS, frame.PANE_SESSIONS]
    # From Send (or any control after the messages), forward is the status bar.
    assert _walk(frame, monkeypatch, frame.send_btn, 1) == [frame.PANE_STATUS]
    assert _walk(frame, monkeypatch, frame.send_btn, 1, forward=False) == [frame.PANE_MESSAGES]


def test_f6_key_and_shift_f6_reach_cycle_focus(frame, monkeypatch):
    calls = []
    monkeypatch.setattr(frame, "cycle_focus", lambda forward=True: calls.append(forward))
    for shift in (False, True):
        event = wx.KeyEvent(wx.wxEVT_CHAR_HOOK)
        event.SetKeyCode(wx.WXK_F6)
        event.SetShiftDown(shift)
        frame._on_char_hook(event)
    assert calls == [True, False]


@msaa
def test_status_bar_parts_are_read_only_text_and_buttons(frame):
    frame._status("Hub probe: Claude is using Bash.")
    bar = frame.GetStatusBar()
    assert frame.status_text.GetLabel() == "Hub probe: Claude is using Bash."
    assert status_field(bar, 0) == "Hub probe: Claude is using Bash."  # read-status-bar key
    # Information: focusable static text, no caret, never a Tab stop.
    assert frame.status_text.GetParent() is bar
    assert not isinstance(frame.status_text, wx.TextCtrl)
    role = frame.status_text.GetAccessible().GetRole(0)
    assert role == (wx.ACC_OK, wx.ROLE_SYSTEM_STATICTEXT)
    assert frame.status_text.GetAccessible().GetName(0) == (
        wx.ACC_OK, "Hub probe: Claude is using Bash.")
    assert frame.status_text not in tab_order(frame)
    assert frame.status_session.GetAccessible().GetName(0) == (wx.ACC_OK, "No session loaded")
    # Buttons only when they have something to say.
    assert not frame.status_parts.get("update").IsShown()
    select(frame, "Hub probe")
    frame.on_open_session()
    assert frame.status_session.GetLabel().startswith("Hub probe: ")
    assert status_field(bar, 1) == frame.status_session.GetLabel()


def test_needs_you_button_goes_to_the_session(frame, env, monkeypatch):
    settle(frame)
    button = frame.status_parts.get("needs_you")
    assert button.IsShown() and button.GetLabel() == "1 session needs you"
    went = []
    monkeypatch.setattr(frame, "focus_sessions", lambda: went.append(True))
    frame._go_to_needs_you()
    assert went == [True]
    assert frame.session_list.GetStringSelection().startswith("Blocked one")
    assert frame.status_parts.shown()[2] is button  # message, session, then it


def test_arrows_move_between_status_bar_parts(frame, monkeypatch):
    settle(frame)
    parts = frame.status_parts.shown()
    assert len(parts) >= 3
    focused = {"window": parts[0]}
    monkeypatch.setattr(wx.Window, "FindFocus", staticmethod(lambda: focused["window"]))
    for part in parts:
        monkeypatch.setattr(part, "SetFocus", lambda p=part: focused.update(window=p))

    def press(key):
        event = wx.KeyEvent(wx.wxEVT_CHAR_HOOK)
        event.SetKeyCode(key)
        frame._on_char_hook(event)
    press(wx.WXK_RIGHT)
    assert focused["window"] is parts[1]
    press(wx.WXK_LEFT)
    press(wx.WXK_LEFT)  # stops at the first
    assert focused["window"] is parts[0]
    press(wx.WXK_END)
    assert focused["window"] is parts[-1]
    press(wx.WXK_RIGHT)  # and at the last
    assert focused["window"] is parts[-1]
    press(wx.WXK_HOME)
    assert focused["window"] is parts[0]
    assert frame._current_pane() == frame.PANE_STATUS


def test_an_open_menu_keeps_escape_on_linux(frame, monkeypatch):
    """GTK gives the window a key before its open menu bar: Escape, meant to
    close the menu, went back to the session list and left the menu open
    (#230, found by tools/orca_speech.py). Elsewhere the menu takes the keys
    itself and the window never sees them, so nothing changes there."""
    from thechatplace.ui import gtk_a11y
    monkeypatch.setattr(wx.Window, "FindFocus", staticmethod(lambda: frame.chat_list))
    moved = []
    monkeypatch.setattr(frame, "focus_sessions", lambda *a, **k: moved.append(True))

    def escape():
        event = wx.KeyEvent(wx.wxEVT_CHAR_HOOK)
        event.SetKeyCode(wx.WXK_ESCAPE)
        frame._on_char_hook(event)
        return event
    monkeypatch.setattr(gtk_a11y, "IS_LINUX", True)
    monkeypatch.setattr(frame, "_menu_open", True)
    assert escape().GetSkipped() and moved == []
    monkeypatch.setattr(frame, "_menu_open", False)
    escape()
    assert moved == [True]  # with no menu open, Escape goes back as before
    monkeypatch.setattr(gtk_a11y, "IS_LINUX", False)
    monkeypatch.setattr(frame, "_menu_open", True)
    escape()
    assert moved == [True, True]


def test_a_menu_is_still_open_after_its_submenu_closes_on_linux(frame, monkeypatch):
    """GTK sends an open and a close for each submenu too: one menu closing
    mustn't look like all of them closing, or Escape reaches the window
    while a menu is still open (#230)."""
    from thechatplace.ui import gtk_a11y
    monkeypatch.setattr(gtk_a11y, "IS_LINUX", True)

    class Event:
        def Skip(self):
            pass
    for is_open, expect in ((True, True), (True, True), (False, True), (False, False),
                            (False, False)):  # an extra close can't go below none
        frame._on_menu_open_close(Event(), is_open)
        assert frame._menu_open is expect
    assert frame._menus_open == 0


def test_ctrl_9_goes_to_the_status_bar(frame, monkeypatch):
    focused = []
    monkeypatch.setattr(frame.status_text, "SetFocus", lambda: focused.append(True))
    labels = [item.GetItemLabel() for item in frame.GetMenuBar().GetMenu(frame.GetMenuBar().FindMenu("View")).GetMenuItems()]
    assert "Go to Status &Bar\tCtrl+9" in labels
    frame.focus_status()
    assert focused == [True]


def test_tab_and_shift_tab_leave_the_status_bar(frame, monkeypatch):
    monkeypatch.setattr(wx.Window, "FindFocus", staticmethod(lambda: frame.status_text))
    went = []
    monkeypatch.setattr(frame, "focus_sessions", lambda: went.append("sessions"))
    monkeypatch.setattr(frame.refresh_btn, "SetFocus", lambda: went.append("refresh"))
    for shift in (False, True):
        event = wx.KeyEvent(wx.wxEVT_CHAR_HOOK)
        event.SetKeyCode(wx.WXK_TAB)
        event.SetShiftDown(shift)
        frame._on_char_hook(event)
    assert went == ["sessions", "refresh"]


# -- announcing tool activity (#12) ----------------------------------------------------------


def test_own_session_tool_calls_and_notes_are_spoken_together(frame, env):
    select(frame, "Hub probe")
    frame.on_open_session()
    frame._runners["own-1"] = FakeRunner([], "", "", None)
    frame._set_activity(True)
    for event in (TurnEvent("text", text="Let me check the **build**."),
                  TurnEvent("tool", text="Bash", detail="Bash: git status"),
                  TurnEvent("tool", text="Read", detail="Read: C:\\r\\main.py")):
        frame._on_turn_event({"id": "own-1"}, "Hub probe", event)
    assert frame._activity_timer is not None
    frame._activity_timer.Stop()
    frame._flush_activity()
    assert env["feedback"][-1] == ("Let me check the build. Using Bash: git status; "
                                   "Read: C:\\r\\main.py.")


def test_activity_is_quiet_with_tool_activity_off_or_another_session(frame, env):
    select(frame, "Hub probe")
    frame.on_open_session()
    frame._runners["own-1"] = FakeRunner([], "", "", None)
    frame._on_turn_event({"id": "own-1"}, "Hub probe", TurnEvent("tool", text="Bash"))
    assert frame._activity == []  # Show Tool Activity is off
    frame._set_activity(True)
    frame._on_turn_event({"id": "own-2"}, "Other", TurnEvent("tool", text="Bash"))
    assert frame._activity == []  # not the open session


def test_finishing_the_turn_drops_unspoken_activity(frame, env):
    select(frame, "Hub probe")
    frame.on_open_session()
    frame._runners["own-1"] = FakeRunner([], "", "", None)
    frame._set_activity(True)
    frame._on_turn_event({"id": "own-1"}, "Hub probe", TurnEvent("text", text="All done."))
    frame._on_turn_event({"id": "own-1"}, "Hub probe", TurnEvent("finished", text="All done."))
    assert frame._activity == [] and frame._activity_timer is None
    assert env["spoken"][-1].startswith("Hub probe replied. All done")  # said once, as the reply


def test_desktop_session_tool_calls_are_spoken(frame, env):
    from records import tool_use_block
    add_transcript(env, "C:\\G\\Repo", "cli-a", [user_text("Build it")])
    select(frame, "Quiet one")
    frame.on_open_session()
    assert pump(lambda: frame._chat_loaded)
    frame._set_activity(True)
    add_transcript(env, "C:\\G\\Repo", "cli-a", [
        user_text("Build it"),
        assistant_block(tool_use_block("Bash", {"command": "make"}), "m1")])
    frame._refresh_chat()
    assert pump(lambda: frame._activity)
    frame._activity_timer.Stop()
    frame._flush_activity()
    assert env["feedback"][-1] == "Using Bash: make."


def test_last_note_waits_for_a_tool_call_so_a_slow_finish_says_the_reply_once(frame, env):
    select(frame, "Hub probe")
    frame.on_open_session()
    frame._runners["own-1"] = FakeRunner([], "", "", None)
    frame._set_activity(True)
    frame._on_turn_event({"id": "own-1"}, "Hub probe", TurnEvent("tool", text="Bash", detail="Bash: make"))
    frame._on_turn_event({"id": "own-1"}, "Hub probe", TurnEvent("text", text="All built."))
    frame._activity_timer.Stop()
    frame._flush_activity()
    assert env["feedback"][-1] == "Using Bash: make."  # the note is held back
    assert frame._activity == [("text", "All built.")]
    frame._on_turn_event({"id": "own-1"}, "Hub probe", TurnEvent("finished", text="All built."))
    assert frame._activity == []
    assert sum("All built" in said for said in env["feedback"] + env["spoken"]) == 1


def test_a_desktop_reply_drops_tool_calls_still_waiting(frame, env):
    select(frame, "Quiet one")
    frame.on_open_session()
    frame._set_activity(True)
    frame._queue_activity("tool", "Bash: npm test")
    from thechatplace.transcript import ASSISTANT, ChatMessage
    frame._chat_loaded = True
    frame._apply_chat(frame._open_generation, True,
                      [ChatMessage(ASSISTANT, "Tests pass.", "", "r1")], 0, None)
    assert frame._activity == [] and frame._activity_timer is None
    assert env["spoken"][-1].startswith("Quiet one replied. Tests pass")
# -- whole messages in the messages list (#11) -----------------------------------------------


@msaa
def test_screen_reader_reads_whole_messages_in_the_list(frame, env):
    add_transcript(env, "C:\\G\\Repo", "cli-a", [
        user_text("Check the build"),
        assistant_block(text_block("## Result\nIt **passes**.\n\n- tests: 352\n\n```py\nx = 1\n```\nShip it."),
                        "m1")])
    select(frame, "Quiet one")
    frame.on_open_session()
    assert pump(lambda: frame._chat_loaded and frame.chat_list.GetCount() == 2)
    assert frame.chat_list.GetString(1) == (  # the same words as its name (#799)
        "Claude: Result. It passes. tests: 352. Code block, Python, 1 line. Ship it.")
    accessible = frame.chat_list._hub_accessible
    assert accessible.GetName(2) == (wx.ACC_OK, "Claude: Result. It passes. tests: 352. "
                                                "Code block, Python, 1 line. Ship it.")
    assert accessible.GetName(0) == (wx.ACC_OK, "Messages in Quiet one")
    assert accessible.GetDescription(0) == (wx.ACC_OK, "idle, read-only")  # (#870)
    # The row's own text: the name must still be a string, or MSAA errors.
    assert accessible.GetName(9) == (wx.ACC_NOT_IMPLEMENTED, "")  # no such row
    frame.speech.full_messages_in_list = False
    assert accessible.GetName(2) == (wx.ACC_NOT_IMPLEMENTED, "")


def _shown_for_voiceover(window):
    """Show `window` (the fixture destroys it at the end): in a hidden
    window a table row's accessibility parent is the window, not the table, so the rows of
    no list can be told apart. VoiceOver only reads shown windows."""
    window.Show()
    wx.SafeYield()


@voiceover
def test_voiceover_reads_whole_messages_in_the_list(frame, env):
    # VoiceOver read only a row's own text, a message's first line, as wx's
    # accessible is Windows-only.
    from thechatplace.ui import mac_a11y
    add_transcript(env, "C:\\G\\Repo", "cli-a", [
        user_text("Check the build"),
        assistant_block(text_block("## Result\nIt **passes**.\n\n- tests: 352\n\n```py\nx = 1\n```\nShip it."),
                        "m1")])
    select(frame, "Quiet one")
    frame.on_open_session()
    assert pump(lambda: frame._chat_loaded and frame.chat_list.GetCount() == 2)
    assert frame.chat_list.GetString(1) == (  # the same words as its name (#799)
        "Claude: Result. It passes. tests: 352. Code block, Python, 1 line. Ship it.")
    _shown_for_voiceover(frame)
    assert mac_a11y.row_text(frame.chat_list, 1) == ("Claude: Result. It passes. tests: 352. "
                                                     "Code block, Python, 1 line. Ship it.")
    frame.speech.full_messages_in_list = False
    frame._rebuild_chat_list(keep_key=frame._chat_keys[1])  # as Settings does (#799)
    assert mac_a11y.row_text(frame.chat_list, 1) == "Claude: Result."


@voiceover
def test_voiceover_row_text_only_for_live_lists_that_ask(frame):
    from thechatplace.ui import mac_a11y
    from thechatplace.ui.a11y import set_list_items_accessible
    # Another list box reads its rows as shown.
    other = wx.ListBox(frame, choices=["one", "two"])
    _shown_for_voiceover(frame)
    assert mac_a11y.row_text(other, 1) == "two"
    # Most dialogs' lists register with no text of their own: they read as shown.
    set_list_items_accessible(other, lambda: "Other", lambda index: None)
    assert mac_a11y.row_text(other, 1) == "two"
    set_list_items_accessible(other, lambda: "Other", lambda index: f"row {index} in full")
    assert mac_a11y.row_text(other, 1) == "row 1 in full"
    # A destroyed list is forgotten, so a new view at its address isn't read as the old list.
    address = mac_a11y._target_view(other).value
    assert address in mac_a11y._row_texts
    other.Destroy()
    assert address not in mac_a11y._row_texts


def test_mac_row_text_does_nothing_off_macos(monkeypatch):
    from thechatplace.ui import mac_a11y
    monkeypatch.setattr(mac_a11y, "IS_MACOS", False)
    assert mac_a11y.set_row_text(object(), lambda index: "x") is False
    assert mac_a11y.row_text(object(), 0) is None


@msaa
def test_rows_that_are_not_messages_read_as_shown(frame):
    accessible = frame.chat_list._hub_accessible
    assert frame.chat_list.GetString(0).startswith("No session loaded")
    assert accessible.GetName(1) == (wx.ACC_NOT_IMPLEMENTED, "")


@msaa
def test_an_empty_session_list_reads_no_sessions_not_unknown(frame, monkeypatch):
    # Windows reports focus on row 1 of an empty list box, which doesn't exist, so NVDA read
    # "unknown" (#621). While the list is empty its accessible answers for that row; with rows,
    # the rows are Windows' as before.
    from thechatplace.ui.a11y import ListAccessible
    accessible = frame.session_list.GetAccessible()
    assert isinstance(accessible, ListAccessible)
    assert accessible is frame.session_list._hub_accessible
    monkeypatch.setattr(wx.Window, "FindFocus", staticmethod(lambda: frame.session_list))
    assert frame.session_list.GetCount() == 3
    assert accessible.GetName(0) == (wx.ACC_NOT_IMPLEMENTED, "")  # the label names the list
    assert accessible.GetName(1) == (wx.ACC_NOT_IMPLEMENTED, "")  # the row's own text
    assert accessible.GetRole(1)[0] == wx.ACC_NOT_IMPLEMENTED
    assert accessible.GetState(1)[0] == wx.ACC_NOT_IMPLEMENTED
    assert accessible.GetLocation(1)[0] == wx.ACC_NOT_IMPLEMENTED

    frame._set_session_search("nothing matches this")
    assert frame.session_list.GetCount() == 0
    assert accessible.GetName(1) == (wx.ACC_OK, 'No sessions matching "nothing matches this"')
    assert accessible.GetRole(1) == (wx.ACC_OK, wx.ROLE_SYSTEM_LISTITEM)
    assert accessible.GetState(1) == (wx.ACC_OK, wx.ACC_STATE_SYSTEM_FOCUSED)
    assert accessible.GetFocus() == (wx.ACC_OK, 0, accessible)
    # "Where is this" on the empty row: the list's own rectangle, on the screen.
    assert accessible.GetLocation(1) == (wx.ACC_OK, frame.session_list.GetScreenRect())
    assert accessible.GetLocation(0)[0] == wx.ACC_NOT_IMPLEMENTED  # the list: Windows'
    # The list's own name is still Windows', from its label; what's shown is
    # in its description (#548).
    assert accessible.GetName(0) == (wx.ACC_NOT_IMPLEMENTED, "")
    assert frame.sessions_label.GetLabel() == "Session &list:"
    assert accessible.GetDescription(0)[1].startswith("matching")
    assert accessible.GetName(2) == (wx.ACC_NOT_IMPLEMENTED, "")  # only Windows' row 1
    # Without focus, Windows answers for the list, and the row isn't focused.
    monkeypatch.setattr(wx.Window, "FindFocus", staticmethod(lambda: frame.chat_list))
    assert accessible.GetFocus() == (wx.ACC_NOT_IMPLEMENTED, 0, None)
    assert accessible.GetState(1) == (wx.ACC_OK, 0)

    frame._set_session_search("")
    assert frame.session_list.GetCount() == 3
    assert accessible.GetName(1) == (wx.ACC_NOT_IMPLEMENTED, "")
    # Describing the list again (what the filter shows) keeps the same accessible.
    frame._update_list_description(1)
    assert frame.session_list.GetAccessible() is accessible


@msaa
def test_the_session_list_with_rows_says_it_has_focus_so_nvda_reads_the_row_once(frame,
                                                                                 monkeypatch):
    # Windows reports focus on the list, then on its row, and NVDA read the row for both
    # (#647). While the list has focus, its accessible says the list itself has it, as the
    # dialogs' lists do (#616); without focus, Windows answers.
    accessible = frame.session_list.GetAccessible()
    monkeypatch.setattr(wx.Window, "FindFocus", staticmethod(lambda: frame.session_list))
    assert frame.session_list.GetCount() == 3
    assert accessible.GetFocus() == (wx.ACC_OK, 0, accessible)
    monkeypatch.setattr(wx.Window, "FindFocus", staticmethod(lambda: frame.chat_list))
    assert accessible.GetFocus() == (wx.ACC_NOT_IMPLEMENTED, 0, None)


@msaa
def test_every_list_in_the_main_window_reads_its_row_once_and_says_when_empty(frame):
    # #648: one accessible for every list box, with each list's own words for empty.
    from thechatplace.ui.a11y import EMPTY_LIST_TEXT, ListAccessible

    def lists(window):
        for child in window.GetChildren():
            if isinstance(child, wx.ListBox):
                yield child
            yield from lists(child)

    found = {box: box.GetAccessible() for box in lists(frame)}
    assert len(found) >= 3
    for box, accessible in found.items():
        assert isinstance(accessible, ListAccessible), box.GetName()
        assert accessible._empty_text != EMPTY_LIST_TEXT, box.GetName()
    assert frame.chat_list.GetAccessible()._empty_text == "No messages"
    assert frame.attach_list.GetAccessible()._empty_text == "No attachments"
    # The messages list keeps its own name and rows' text alongside the empty text.
    assert frame.chat_list.GetAccessible().GetName(0)[0] == wx.ACC_OK


def _empty_snapshot(frame):
    return dataclasses.replace(frame._snapshot, sessions=[])


@msaa
def test_the_session_list_emptying_under_you_says_no_sessions(frame, monkeypatch):
    # A refresh that takes the last session from the view while you're in the list: Windows
    # says nothing, so the screen reader is told focus is on the empty row (#649).
    from thechatplace.ui import main_frame
    told = []
    monkeypatch.setattr(main_frame, "announce_list_emptied", told.append)
    monkeypatch.setattr(wx.Window, "FindFocus", staticmethod(lambda: frame.session_list))
    frame._apply_snapshot(_empty_snapshot(frame), [], {}, False)
    assert frame.session_list.GetCount() == 0
    assert told == [frame.session_list]
    # Still empty on the next refresh: nothing more to say.
    frame._apply_snapshot(_empty_snapshot(frame), [], {}, False)
    assert told == [frame.session_list]


@msaa
def test_the_session_list_emptying_elsewhere_says_nothing(frame, monkeypatch):
    from thechatplace.ui import main_frame
    told = []
    monkeypatch.setattr(main_frame, "announce_list_emptied", told.append)
    monkeypatch.setattr(wx.Window, "FindFocus", staticmethod(lambda: frame.chat_list))
    frame._apply_snapshot(_empty_snapshot(frame), [], {}, False)
    assert frame.session_list.GetCount() == 0
    assert told == []
    # Find Sessions says so itself, so it isn't told twice.
    frame._apply_snapshot(hub.collect(frame.store.all(), set()), [], {}, False)
    assert frame.session_list.GetCount()
    monkeypatch.setattr(wx.Window, "FindFocus", staticmethod(lambda: frame.session_list))
    frame._set_session_search("nothing matches this")
    assert frame.session_list.GetCount() == 0
    assert told == []


@msaa
def test_f5_emptying_the_list_leaves_it_to_the_count_it_says(frame, monkeypatch):
    from thechatplace.ui import main_frame
    told = []
    monkeypatch.setattr(main_frame, "announce_list_emptied", told.append)
    monkeypatch.setattr(wx.Window, "FindFocus", staticmethod(lambda: frame.session_list))
    frame._apply_snapshot(_empty_snapshot(frame), [], {}, True)
    assert frame.session_list.GetCount() == 0
    assert told == []


@msaa
def test_a_tool_hiding_the_last_session_under_you_says_no_sessions(frame, monkeypatch):
    # A session tool takes the row out at once and refreshes after, so the refresh finds the
    # list already empty (#649): it says so itself. Your own Hide says "Hid ..." instead.
    from thechatplace.ui import main_frame
    told = []
    monkeypatch.setattr(main_frame, "announce_list_emptied", told.append)
    monkeypatch.setattr(wx.Window, "FindFocus", staticmethod(lambda: frame.session_list))
    frame._set_session_search("Quiet one")
    assert frame.session_list.GetCount() == 1
    select(frame, "Quiet one")
    frame.on_hide()
    assert frame.session_list.GetCount() == 0
    settle(frame)
    assert told == []

    frame._set_session_search("Blocked one")
    assert frame.session_list.GetCount() == 1
    select(frame, "Blocked one")
    assert frame._session_tools_hide(frame._selected_session()) is None
    assert frame.session_list.GetCount() == 0
    assert told == [frame.session_list]
    settle(frame)
    assert told == [frame.session_list]  # the refresh after doesn't say it again


@msaa
def test_announce_list_emptied_reports_focus_on_the_empty_row(frame, monkeypatch):
    from thechatplace.ui import a11y
    sent = []
    monkeypatch.setattr(wx.Accessible, "NotifyEvent",
                        staticmethod(lambda *args: sent.append(args)))
    a11y.announce_list_emptied(frame.session_list)
    assert sent == []  # it has rows: nothing to say
    frame._set_session_search("nothing matches this")
    a11y.announce_list_emptied(frame.session_list)
    assert sent == [(wx.ACC_EVENT_OBJECT_FOCUS, frame.session_list, wx.OBJID_CLIENT, 1)]


def test_whole_message_setting_round_trips_and_is_in_settings(frame, tmp_path):
    from thechatplace.ui.dialogs import SettingsDialog
    path = tmp_path / "s.json"
    assert speech.SpeechSettings.load(path).full_messages_in_list  # on by default
    speech.SpeechSettings(full_messages_in_list=False).save(path)
    assert not speech.SpeechSettings.load(path).full_messages_in_list
    dialog = SettingsDialog(frame, speech.SpeechSettings(), speech.default_options())
    try:
        assert dialog.whole_in_list.GetValue()
        dialog.whole_in_list.SetValue(False)
        assert not dialog.get_settings().full_messages_in_list
    finally:
        dialog.Destroy()


# -- export (#33) ---------------------------------------------------------------------------


def _fake_save_dialog(monkeypatch, path, filter_index=0):
    class Save:
        def __init__(self, parent, message, defaultDir="", defaultFile="", wildcard="", style=0):
            Save.default_file = defaultFile
            Save.wildcard = wildcard

        def ShowModal(self):
            return wx.ID_OK

        def GetPath(self):
            return str(path)

        def GetFilterIndex(self):
            return filter_index

        def Destroy(self):
            pass
    monkeypatch.setattr(wx, "FileDialog", Save)
    return Save


def test_export_the_loaded_session_as_markdown(frame, env, monkeypatch):
    add_transcript(env, "C:\\G\\Repo", "cli-a", [
        user_text("Check the build"),
        assistant_block(text_block("## Result\nIt passes."), "m1")])
    select(frame, "Quiet one")
    frame.on_open_session()
    assert pump(lambda: frame._chat_loaded)
    target = env["tmp"] / "out.md"
    dialog = _fake_save_dialog(monkeypatch, target)
    frame.on_export()
    assert env["feedback"][-1] == "Exporting Quiet one."  # done in the background
    assert pump(lambda: env["feedback"][-1].startswith("Exported"))
    assert dialog.default_file.startswith("Quiet one ") and dialog.default_file.endswith(".md")
    assert "Web page (*.html)" in dialog.wildcard
    text = target.read_text(encoding="utf-8")
    assert text.startswith("# Quiet one\n")
    assert "## Claude, " in text and "\n#### Result\nIt passes." in text  # its ## moved down two
    assert env["feedback"][-1] == f"Exported Quiet one, 2 messages, to out.md in {env['tmp']}."
    assert env["boxes"] == []  # no box to dismiss afterwards


def test_export_asks_before_replacing_a_file_whose_extension_it_added(frame, env, monkeypatch):
    add_transcript(env, "C:\\G\\Repo", "cli-a", [user_text("Hello")])
    select(frame, "Quiet one")
    (env["tmp"] / "notes.v2.md").write_text("keep me", encoding="utf-8")
    _fake_save_dialog(monkeypatch, env["tmp"] / "notes.v2", filter_index=0)
    monkeypatch.setattr(wx, "MessageBox", lambda *a, **k: env["boxes"].append(a[0]) or wx.NO)
    frame.on_export()
    assert "notes.v2.md already exists" in env["boxes"][-1]
    assert (env["tmp"] / "notes.v2.md").read_text(encoding="utf-8") == "keep me"


def test_export_an_unloaded_session_reads_its_transcript_and_the_extension_wins(frame, env,
                                                                                monkeypatch):
    add_transcript(env, "C:\\G\\Repo", "cli-a", [user_text("Hello")])
    select(frame, "Quiet one")  # selected, not loaded
    target = env["tmp"] / "page.html"
    _fake_save_dialog(monkeypatch, target, filter_index=0)  # Markdown chosen, .html typed
    frame.on_export()
    assert pump(lambda: env["feedback"][-1].startswith("Exported"))
    assert target.read_text(encoding="utf-8").startswith("<!DOCTYPE html>")


def test_export_with_no_transcript_says_so(frame, env, monkeypatch):
    select(frame, "Quiet one")
    monkeypatch.setattr(wx, "FileDialog", lambda *a, **k: pytest.fail("no dialog"))
    frame.on_export()
    assert "no messages to export" in env["boxes"][-1]
# -- views and groups in the window (#31, #32) ------------------------------------------------


def _titles(frame):
    return [s.split(",")[0] for s in frame.session_list.GetStrings()]


class _Chooses:
    """Filter Sessions' dialog, answering with ``result`` (None: Cancel)."""
    result = None
    opened_with = None
    #: As the real dialog has it: Reset was pressed before Cancel.
    _was_reset = False

    def __init__(self, parent, flt, context, say=None, apply=None):
        _Chooses.opened_with = (flt, context)
        self._apply = apply

    def ShowModal(self):
        if _Chooses.result is None:
            return wx.ID_CANCEL
        if self._apply is not None:
            self._apply(_Chooses.result)  # OK applies it before the dialog closes
        return wx.ID_OK

    def Destroy(self):
        pass


def _choose_filter(frame, monkeypatch, flt):
    monkeypatch.setattr("thechatplace.ui.main_frame.SessionFilterDialog", _Chooses)
    _Chooses.result = flt
    frame.on_filter_sessions()


def test_filter_sessions_filters_describes_the_list_and_remembers(frame, env, monkeypatch):
    add_desktop(env, "local_z", "cli-z", "Old work", isArchived=True)
    frame.refresh_sessions(resort=True)
    settle(frame)
    assert "Old work" not in _titles(frame)  # archived: left out by default
    # ... and the list says so, so it doesn't look lost (#542).
    assert frame.session_list_description == "3 of 4, 1 archived or hidden not shown"
    needs = sf.DEFAULT.with_cleared(sf.STATUS, {"working", "idle"})
    _choose_filter(frame, monkeypatch, needs)
    assert _titles(frame) == ["Blocked one"]
    # The name stays the label; what's shown is the description (#548).
    assert frame.session_list.GetName() == "Session list"
    assert frame.sessions_label.GetLabel() == "Session &list:"
    assert frame.session_list_description == (
        "needs you, 1 of 4, 1 archived or hidden not shown")
    assert env["feedback"][-1] == ("Showing needs you: 1 of 4 chats, "
                                   "1 archived or hidden not shown.")
    assert frame.session_list.GetSelection() == 0  # on the first chat it shows
    assert speech.SpeechSettings.load().session_filter == needs.to_json()
    _choose_filter(frame, monkeypatch, sf.DEFAULT.with_cleared(sf.SHOW, {sf.CURRENT, sf.HIDDEN}))
    assert _titles(frame) == ["Old work"]
    assert frame.session_list.GetString(0).endswith(", archived")
    # Cancel leaves it as it was.
    _choose_filter(frame, monkeypatch, None)
    assert _titles(frame) == ["Old work"]
    frame.on_clear_filter()
    assert sorted(_titles(frame)) == ["Blocked one", "Hub probe", "Quiet one"]
    assert env["feedback"][-1] == "Showing all chats except archived and hidden: 3 of 4 chats."
    assert speech.SpeechSettings.load().session_filter == sf.DEFAULT.to_json()


def test_filter_sessions_opens_on_the_filter_and_every_chat(frame, monkeypatch):
    flt = sf.DEFAULT.with_cleared(sf.AI, {"copilot"})
    frame._set_filter(flt)
    _choose_filter(frame, monkeypatch, None)
    opened, context = _Chooses.opened_with
    assert opened == flt
    assert sorted(s.title for s in context.sessions) == ["Blocked one", "Hub probe", "Quiet one"]


def test_reset_then_cancel_puts_the_status_bar_back(frame, monkeypatch):
    """Reset's words in the status bar went with a filter Cancel threw away."""
    frame._status("Before the filter.")
    monkeypatch.setattr(_Chooses, "_was_reset", True)
    frame._status_latest = "Before the filter."

    def reset_said(*a, **k):
        frame._status("Every list is back to the default.")
        return wx.ID_CANCEL
    monkeypatch.setattr(_Chooses, "ShowModal", lambda self: reset_said())
    _choose_filter(frame, monkeypatch, None)
    assert frame._status_latest == "Before the filter."


def _descriptions_when_rows_change(frame, monkeypatch):
    """The list's description at each moment its rows are written."""
    seen = []
    write = frame._write_session_rows
    monkeypatch.setattr(frame, "_write_session_rows", lambda *a, **k: (
        seen.append(frame.session_list_description), write(*a, **k))[1])
    return seen


def _platform_description(frame, listbox=None) -> str:
    """A list's description (the session list's unless ``listbox`` is given)
    as each platform's screen readers get it, not the app's own copy: MSAA on
    Windows, AXHelp on a Mac, ATK on Linux."""
    from thechatplace.ui import gtk_a11y, mac_a11y
    listbox = listbox or frame.session_list
    if sys.platform == "win32":
        return listbox.GetAccessible().GetDescription(0)[1] or ""
    if sys.platform == "darwin":
        return mac_a11y.get_help(listbox) or ""
    return gtk_a11y.get_description(listbox) or ""


def test_what_the_filter_shows_is_the_lists_description_not_its_name(frame, env, monkeypatch):
    """The name stays its label; the summary is the description, changed
    quietly on a refresh, and said once only when the filter changes (#548)."""
    assert frame.session_list.GetName() == "Session list"
    show_view(frame, "needs")
    assert frame.session_list.GetName() == "Session list"
    assert frame.session_list_description == "needs you, 1 of 3"
    assert _platform_description(frame) == "needs you, 1 of 3"
    spoken = len(env["feedback"])
    interrupting = len(env["spoken"])
    add_desktop(env, "local_c", "cli-c", "Third", postTurnSummary={
        "status_category": "blocked", "needs_action": "Pick"})
    frame.refresh_sessions()
    settle(frame)
    assert frame.session_list_description == "needs you, 2 of 4"
    assert _platform_description(frame) == "needs you, 2 of 4"
    # A count changing by itself isn't said, in either kind of speech.
    assert len(env["feedback"]) == spoken
    assert not any("Showing" in str(said) for said in env["spoken"][interrupting:])
    # Back to every chat: the description goes, on every platform (it
    # couldn't be cleared on a Mac or Linux at first).
    frame.on_clear_filter()
    assert frame.session_list_description == ""
    assert _platform_description(frame) == ""


def _find_boxes_as_they_open(monkeypatch):
    """The real Find dialog, never shown: its box's text and selection as
    ShowModal is reached, then Cancel."""
    seen = []

    class Entry(wx.TextEntryDialog):
        def ShowModal(self):
            box = next(c for c in self.GetChildren() if isinstance(c, wx.TextCtrl))
            seen.append((self.GetTitle(), box.GetValue(), tuple(box.GetSelection())))
            return wx.ID_CANCEL
    monkeypatch.setattr(wx, "TextEntryDialog", Entry)
    return seen


def test_a_find_box_opens_with_its_old_word_selected(frame, env, monkeypatch):
    """0.6.7 bld12's acceptance test: Find Sessions opened again on "radar"
    with nothing selected, so "loop" typed there made "loopradar". Windows'
    own Find boxes select the old word, so typing replaces it. All three
    Find boxes, which are one dialog. On Windows only Find Sessions fails
    this without the change (its prompt is wider than the box, and the
    resize drops the selection a new box has); the other two pass either way."""
    seen = _find_boxes_as_they_open(monkeypatch)
    monkeypatch.setattr(wx.Window, "FindFocus", staticmethod(lambda: frame.session_list))
    frame.on_find()
    assert seen[-1] == ("Find Sessions", "", (0, 0))  # nothing to select
    frame._set_session_search("radar")
    frame.on_find()
    assert seen[-1] == ("Find Sessions", "radar", (0, 5))
    assert frame._session_search == "radar"  # Cancel left the find as it was
    frame._set_session_search("")
    select(frame, "Hub probe")
    frame.on_open_session()
    monkeypatch.setattr(wx.Window, "FindFocus", staticmethod(lambda: frame.chat_list))
    frame._find_text = "the fix"
    frame.on_find()
    assert seen[-1] == ("Find in Messages", "the fix", (0, 7))
    frame._find_all_text = "needle"
    frame.on_find_all()
    assert seen[-1] == ("Find in All Sessions", "needle", (0, 6))


def test_a_find_box_is_selected_once_and_never_after_youve_typed(frame, env, monkeypatch):
    """Keys pressed straight after Ctrl+F are in the box before anything
    queued for later could run: selecting then would have the next letter
    replace what you'd typed ("l" over "radar", then "oop" over "l"). The box
    is selected once, before the dialog is shown, and not again."""
    seen = []

    class Entry(wx.TextEntryDialog):
        def ShowModal(self):
            box = next(c for c in self.GetChildren() if isinstance(c, wx.TextCtrl))
            asked = []
            box.SetValue("l")  # typed over the selected word
            box.SelectAll = lambda: asked.append(box.GetValue())
            wx.GetApp().ProcessPendingEvents()  # the dialog is up: anything queued runs
            seen.append((box.GetValue(), asked, tuple(box.GetSelection())))
            return wx.ID_CANCEL
    monkeypatch.setattr(wx, "TextEntryDialog", Entry)
    monkeypatch.setattr(wx.Window, "FindFocus", staticmethod(lambda: frame.session_list))
    frame._set_session_search("radar")
    wx.GetApp().ProcessPendingEvents()
    frame.on_find()
    assert seen[-1][:2] == ("l", [])
    if sys.platform != "darwin":  # where a box never shown says where its caret is
        assert seen[-1][2] != (0, 1)
    # Nor is anything left queued that would look at a closed dialog.
    import inspect
    assert "CallAfter" not in inspect.getsource(type(frame)._ask_text)


def test_find_changes_the_rows_before_its_dialog_closes(frame, env, monkeypatch):
    """With the real Find dialog: what's typed is applied on OK, while the
    dialog is still up, so the rows are right when focus comes back to the
    list (wx's own OK handler, which copies the box into GetValue's answer,
    runs after ours)."""
    monkeypatch.setattr(wx.Window, "FindFocus", staticmethod(lambda: frame.session_list))
    seen = _descriptions_when_rows_change(frame, monkeypatch)
    open_now = []

    class Entry(wx.TextEntryDialog):
        """The real dialog, never shown: OK is pressed in ShowModal, and the
        click stops after the app's own handler, before wx's would end a
        modal loop that isn't running (which GTK asserts on)."""

        def __init__(self, *a, **k):
            super().__init__(*a, **k)
            # Bound first, so it runs last: wx runs the newest handler first.
            self.Bind(wx.EVT_BUTTON, lambda event: None, id=wx.ID_OK)

        def ShowModal(self):
            box = next(c for c in self.GetChildren() if isinstance(c, wx.TextCtrl))
            box.SetValue("quiet")  # typed, not what it opened with
            open_now.append(True)
            click = wx.CommandEvent(wx.wxEVT_BUTTON, wx.ID_OK)
            click.SetEventObject(self.FindWindow(wx.ID_OK))
            self.GetEventHandler().ProcessEvent(click)
            open_now.append(False)
            return wx.ID_OK

        def GetValue(self):
            return "quiet"  # wx's OK handler, which would copy the box, was stopped
    monkeypatch.setattr(wx, "TextEntryDialog", Entry)
    frame.on_find()
    # Written once, for what was typed, while the dialog was open.
    assert seen == ['matching "quiet", 1 of 3']
    assert open_now == [True, False]
    assert _titles(frame) == ["Quiet one"]
    assert env["feedback"][-1].startswith("1 session matching")


def test_hide_updates_the_lists_description_at_once(frame, env, monkeypatch):
    select(frame, "Hub probe")
    frame.on_hide()
    assert frame.session_list_description == "2 of 3, 1 archived or hidden not shown"


def test_delete_permanently_leaves_the_chat_out_of_the_description(frame, env, monkeypatch):
    add_desktop(env, "local_z", "cli-z", "Old work", isArchived=True)
    add_transcript(env, "C:\\G\\Scratch", "own-1", [user_text("hi")])
    frame.refresh_sessions(force=True, resort=True)
    settle(frame)
    assert frame.session_list_description == "3 of 4, 1 archived or hidden not shown"
    select(frame, "Hub probe")
    frame.on_delete_permanently()  # MessageBox stub answers Yes
    # Gone for good: no longer counted, not counted as hidden either.
    assert frame.session_list_description == "2 of 3, 1 archived or hidden not shown"


def _saved_filter_frame(env, flt):
    from thechatplace.ui.main_frame import MainFrame
    settings = speech.SpeechSettings()
    settings.session_filter = flt.to_json()
    settings.save()
    return MainFrame(store=OwnSessionStore(env["tmp"] / "own.json"),
                     check_updates_at_start=False)


def test_the_saved_filter_is_described_before_the_first_read_and_said_after(env):
    """A list that leaves chats out says so once at start-up (#548): the
    description from the start, then what's shown, said once it's read."""
    add_desktop(env, "local_b", "cli-b", "Blocked one",
                postTurnSummary={"status_category": "blocked", "needs_action": "Pick a name"})
    add_desktop(env, "local_a", "cli-a", "Quiet one")
    window = _saved_filter_frame(env, sf.DEFAULT.with_cleared(sf.STATUS, {"working", "idle"}))
    try:
        assert window._first_snapshot  # nothing read yet
        assert window.session_list.GetName() == "Session list"
        assert window.session_list_description == "needs you"
        assert pump(lambda: not window._first_snapshot and window.session_list.GetCount() == 1)
        assert window.session_list_description == "needs you, 1 of 2"
        assert env["feedback"][-1] == "Showing needs you: 1 of 2 chats."
        # The status bar keeps its whole line, not just what was said.
        assert window._status_latest.startswith("2 sessions: 1 needs you")
    finally:
        fake_env.close_frame(window)


def test_the_default_filter_isnt_said_at_start_up(env):
    add_desktop(env, "local_a", "cli-a", "Quiet one")
    window = _saved_filter_frame(env, sf.DEFAULT)
    try:
        assert pump(lambda: not window._first_snapshot and window.session_list.GetCount() == 1)
        assert not any(text.startswith("Showing") for text in env["feedback"])
    finally:
        fake_env.close_frame(window)


def test_before_the_first_read_a_desktop_group_filter_isnt_called_nothing_ticked(env):
    """Only a desktop app group is ticked, and the desktop app's groups
    aren't known before the first read: Group isn't described until then,
    rather than as "nothing checked under Group"."""
    window = _saved_filter_frame(env, sf.DEFAULT.with_cleared(sf.GROUP, {sf.UNGROUPED}))
    try:
        assert window._first_snapshot
        assert window.session_list_description == ""
    finally:
        fake_env.close_frame(window)


def test_a_view_saved_by_an_older_release_becomes_its_filter(env):
    from thechatplace.ui.main_frame import MainFrame
    add_desktop(env, "local_a", "cli-a", "Quiet one")
    add_desktop(env, "local_b", "cli-b", "Blocked one",
                postTurnSummary={"status_category": "blocked", "needs_action": "Pick a name"})
    settings = speech.SpeechSettings()
    settings.session_view = "needs"
    settings.save()
    window = MainFrame(store=OwnSessionStore(env["tmp"] / "own.json"),
                       check_updates_at_start=False)
    try:
        assert pump(lambda: window._filter is not None and window.session_list.GetCount() == 1)
        assert _titles(window) == ["Blocked one"]
        assert window._current_filter() == sf.DEFAULT.with_cleared(
            sf.STATUS, {"working", "idle"})
        saved = speech.SpeechSettings.load()
        assert saved.session_filter == window._current_filter().to_json()
        assert saved.session_view == "needs"  # left for the older release
    finally:
        fake_env.close_frame(window)


def test_a_refresh_keeps_the_filter(frame, env):
    show_view(frame, "own")
    frame.refresh_sessions(force=True, resort=True)
    settle(frame)
    assert _titles(frame) == ["Hub probe"]
    assert env["feedback"][-1].endswith("Showing Chat Place: 1 of 3 chats.")


def test_add_to_a_new_group_then_show_it_then_remove(frame, env, monkeypatch):
    select(frame, "Quiet one")
    picks = iter([0, 0])  # "New group..." (the only choice so far), then the group
    monkeypatch.setattr(frame, "_choose", lambda title, prompt, choices, **_: next(picks))
    monkeypatch.setattr(frame, "_ask_group_name", lambda title, value="": "Work")
    frame.on_add_to_group()
    assert env["feedback"][-1] == "Added Quiet one to Work."
    assert frame.groups.names() == ["Work"] and frame.groups.members("Work") == ["local_a"]
    row = [s for s in frame.session_list.GetStrings() if s.startswith("Quiet one")][0]
    assert row.endswith(", group Work")
    show_view(frame, "group:Work")
    assert _titles(frame) == ["Quiet one"]
    select(frame, "Quiet one")
    frame.on_remove_from_group()
    assert env["feedback"][-1] == "Removed Quiet one from Work."
    assert _titles(frame) == []
    assert frame.session_list_description == "group Work, 0 of 3"


def test_deleting_the_only_group_shown_goes_back_to_every_group(frame, env, monkeypatch):
    frame.groups.create("Temp")
    show_view(frame, "group:Temp")

    class Deletes:
        renamed = {}

        def __init__(self, parent, groups, counts):
            groups.delete("Temp")

        def ShowModal(self):
            return wx.ID_CANCEL

        def Destroy(self):
            pass
    monkeypatch.setattr("thechatplace.ui.main_frame.ManageGroupsDialog", Deletes)
    frame.on_manage_groups()
    assert frame._current_filter() == sf.DEFAULT
    assert speech.SpeechSettings.load().session_filter == sf.DEFAULT.to_json()
    assert sorted(_titles(frame)) == ["Blocked one", "Hub probe", "Quiet one"]


def test_deleting_a_group_the_filter_left_out_keeps_the_rest(frame, monkeypatch):
    frame.groups.create("Work")
    frame.groups.create("Old")
    frame._set_filter(sf.DEFAULT.with_cleared(sf.GROUP, {sf.group_id("Old")}))

    class Deletes:
        renamed = {}

        def __init__(self, parent, groups, counts):
            groups.delete("Old")

        def ShowModal(self):
            return wx.ID_CANCEL

        def Destroy(self):
            pass
    monkeypatch.setattr("thechatplace.ui.main_frame.ManageGroupsDialog", Deletes)
    frame.on_manage_groups()
    # Old stays cleared: it hides nothing now, and Work is still ticked.
    assert frame._current_filter() == sf.DEFAULT.with_cleared(sf.GROUP, {sf.group_id("Old")})
    assert sorted(_titles(frame)) == ["Blocked one", "Hub probe", "Quiet one"]


def test_manage_groups_dialog_lists_renames_and_deletes(frame, env, monkeypatch):
    from thechatplace.ui.dialogs import ManageGroupsDialog
    frame.groups.create("Work")
    frame.groups.add("Work", "local_a")
    frame.groups.create("Home")
    dialog = ManageGroupsDialog(frame, frame.groups, {"Work": 1, "Home": 0})
    try:
        assert list(dialog.list.GetStrings()) == ["Work, 1 session", "Home, 0 sessions"]
        monkeypatch.setattr(dialog, "_ask", lambda title, value="": "Jobs")
        dialog.list.SetSelection(0)
        dialog.on_rename()
        assert frame.groups.names() == ["Jobs", "Home"]
        assert dialog.list.GetString(0) == "Jobs, 1 session"
        dialog.list.SetSelection(1)
        dialog.on_delete()  # wx.MessageBox is patched to say yes
        assert frame.groups.names() == ["Jobs"]
        monkeypatch.setattr(dialog, "_ask", lambda title, value="": "jobs")
        dialog.on_new()  # same name, other case: refused, says why
        assert frame.groups.names() == ["Jobs"]
        assert "already a group" in env["boxes"][-1]
    finally:
        dialog.Destroy()


def test_the_session_lists_label_and_name_stay_whatever_the_filter(frame):
    assert frame.sessions_label.GetLabel() == "Session &list:"
    frame.groups.create("R&D")
    show_view(frame, "group:R&D")
    assert frame.sessions_label.GetLabel() == "Session &list:"
    assert frame.session_list.GetName() == "Session list"
    assert frame.session_list_description == "group R&D, 0 of 3"


def test_a_session_leaving_the_filter_stays_while_you_are_on_it(frame, env, monkeypatch):
    show_view(frame, "needs")
    select(frame, "Blocked one")
    monkeypatch.setattr(wx.Window, "FindFocus", staticmethod(lambda: frame.session_list))
    add_desktop(env, "local_b", "cli-b", "Blocked one")  # it no longer needs you
    frame.refresh_sessions()
    settle(frame)
    assert frame.session_list.GetStringSelection().startswith("Blocked one, Claude, Repo, idle")
    frame.refresh_sessions(resort=True)  # F5: the list is put right
    settle(frame)
    assert frame.session_list.GetCount() == 0


def test_deleting_a_session_takes_it_out_of_its_groups(frame, env):
    frame.groups.create("Work")
    frame.groups.add("Work", "own:own-1")
    select(frame, "Hub probe")
    frame.on_delete_permanently()  # wx.MessageBox is patched to say yes
    assert frame.groups.members("Work") == []


def test_renaming_a_group_the_filter_left_out_keeps_it_out(frame, monkeypatch):
    frame.groups.create("Work")
    frame.groups.create("Home")
    show_view(frame, "group:Work")  # Ungrouped and Home cleared

    class Renames:
        renamed = {}

        def __init__(self, parent, groups, counts):
            groups.rename("Home", "House")
            Renames.renamed = {"Home": "House"}

        def ShowModal(self):
            return wx.ID_CANCEL

        def Destroy(self):
            pass
    monkeypatch.setattr("thechatplace.ui.main_frame.ManageGroupsDialog", Renames)
    frame.on_manage_groups()
    assert frame._current_filter().cleared_in(sf.GROUP) == {sf.UNGROUPED, sf.group_id("House")}
    assert speech.SpeechSettings.load().session_filter["group"] == sorted(
        [sf.UNGROUPED, sf.group_id("House")])
    assert frame.session_list_description == "group Work, 0 of 3"


# -- reporting a bug (#28) -------------------------------------------------------------------


def _report_bug(frame):
    """Report a Bug asks each provider's sign-in in the background first
    (#464); wait for the dialog."""
    frame.on_report_bug()
    assert pump(lambda: not frame._bug_report_busy)


def _fake_bug_dialog(monkeypatch, action, values):
    class Fills:
        seen = None

        def __init__(self, parent, lines):
            Fills.seen = lines
            self.action = action

        def ShowModal(self):
            return wx.ID_OK

        def values(self):
            return values

        def Destroy(self):
            pass
    monkeypatch.setattr("thechatplace.ui.main_frame.BugReportDialog", Fills)
    return Fills


def test_report_a_bug_opens_github_with_the_report(frame, env, monkeypatch):
    fills = _fake_bug_dialog(monkeypatch, "open",
                             ("Sort resets", "It went back to status.", "Stay sorted", ""))
    _report_bug(frame)
    assert any(line.startswith("Sessions listed: Claude: 2 desktop app, 1 Chat Place")
               for line in fills.seen)
    # Each provider's version and sign-in, in the app's words, never the account (#464).
    assert "Claude Code: 2.1.286 (Claude Code); signed in (Max plan)" in fills.seen
    assert any(line.startswith("Copilot CLI: 1.0.105; preview off; signed in")
               for line in fills.seen)
    everything = "\n".join(fills.seen)
    assert "synthetic-user" not in everything and "k@example.com" not in everything
    assert env["opened"][-1].startswith("https://github.com/TheIdeaPlace/AIChat/issues/new?")
    assert "title=Sort+resets" in env["opened"][-1]
    assert env["feedback"][-1].startswith("Opened GitHub's new issue page")


def test_a_second_press_while_gathering_opens_no_second_report(frame, env, monkeypatch):
    fills = _fake_bug_dialog(monkeypatch, "copy", ("x", "y", "", ""))
    opened = []
    real = fills.__init__

    def counting(self, parent, lines):
        opened.append(lines)
        real(self, parent, lines)
    monkeypatch.setattr(fills, "__init__", counting)
    frame.on_report_bug()
    frame.on_report_bug()
    assert env["feedback"][-1] == "Still gathering the details for your report."
    assert pump(lambda: not frame._bug_report_busy)
    assert len(opened) == 1


def test_a_report_gathered_behind_another_dialog_waits(frame, env, monkeypatch):
    """Gathering takes seconds: the report never opens on top of a dialog
    opened meanwhile (#464), and choosing it again uses what was gathered."""
    fills = _fake_bug_dialog(monkeypatch, "copy", ("x", "y", "", ""))
    other = wx.Dialog(frame, title="Settings")
    monkeypatch.setattr(other, "IsModal", lambda: True)
    other.Show()
    try:
        frame.on_report_bug()
        assert pump(lambda: not frame._bug_report_busy)
        assert fills.seen is None
        assert env["feedback"][-1].startswith("The details for your report are ready.")
    finally:
        # Hidden first, as a closed dialog is: Destroy alone takes effect at
        # idle time on Windows and Linux.
        other.Hide()
        other.Destroy()
    monkeypatch.setattr("thechatplace.bugreport.gather_sign_ins",
                        lambda *a, **k: pytest.fail("gathered twice"))
    frame.on_report_bug()  # no gathering this time: it opens at once
    assert fills.seen is not None and frame._bug_report_ready is None


def test_copy_report_only_copies(frame, env, monkeypatch):
    _fake_bug_dialog(monkeypatch, "copy", ("Sort resets", "It went back.", "", ""))
    _report_bug(frame)
    assert env["opened"] == []
    assert env["feedback"][-1] == "Report copied. Email it to support@theideaplace.net."
    assert env["copied"][-1].startswith("Sort resets\n\n### What happened\nIt went back.")


def test_bug_dialog_needs_a_summary_and_what_happened(frame, env):
    from thechatplace.ui.dialogs import BugReportDialog
    dialog = BugReportDialog(frame, ["The Chat Place: 0.1.0"])
    try:
        assert dialog.included.GetValue() == "The Chat Place: 0.1.0"
        assert dialog.GetDefaultItem() is dialog.open_btn
        dialog._finish("open")
        assert "write a summary" in env["boxes"][-1] and dialog.action == ""
        dialog.summary.SetValue("  Two   words ")
        dialog._finish("open")
        assert "write what happened" in env["boxes"][-1]
        dialog.happened.SetValue("It broke.")
        assert dialog.values()[0] == "Two words"
    finally:
        dialog.Destroy()


def test_bug_report_never_names_a_group(frame, env, monkeypatch):
    frame.groups.create("Acme client work")
    show_view(frame, "group:Acme client work")
    fills = _fake_bug_dialog(monkeypatch, "copy", ("x", "y", "", ""))
    _report_bug(frame)
    assert "Acme" not in "\n".join(fills.seen) and "Acme" not in env["copied"][-1]
    assert "Session list: filtered by Group, sorted status" in fills.seen


# -- inserting a command or skill (#23) -------------------------------------------------------


def test_insert_command_is_for_own_sessions(frame, env):
    select(frame, "Quiet one")
    frame.on_open_session()
    frame.on_insert_command()
    assert env["feedback"][-1].startswith("Commands and skills are for The Chat Place")


def test_commands_are_fetched_when_an_own_session_loads_and_inserted(frame, env, monkeypatch):
    # A claude to find, as on Kelly's PC; the fetch itself is faked by the fixture.
    monkeypatch.setattr(platform_paths, "find_claude",
                        lambda: platform_paths.ClaudeLookup("claude.exe"))
    from thechatplace.ui import dialogs
    select(frame, "Hub probe")
    frame.on_open_session()
    assert pump(lambda: _folder_key("C:\\G\\Scratch") in frame._commands)
    seen = {}

    class Picks(dialogs.CommandPickerDialog):
        def ShowModal(self):
            seen["rows"] = list(self.list.GetStrings())
            self.search.SetValue("summary")  # filters by description too
            seen["filtered"] = list(self.list.GetStrings())
            self.chosen = self._shown[0]
            return wx.ID_OK
    monkeypatch.setattr("thechatplace.ui.main_frame.CommandPickerDialog", Picks)
    frame.reply_text.SetValue("/context please keep the tests")
    frame.on_insert_command()
    assert seen["rows"][0] == "/blog-publish: Publish a post to the blog"
    assert seen["rows"][1].startswith("/compact <optional instructions>, Claude Code: ")
    assert seen["filtered"] == [Picks.row(FAKE_COMMANDS[1])]
    assert frame.reply_text.GetValue() == "/compact please keep the tests"  # replaced, kept rest
    assert env["feedback"][-1] == "Inserted /compact."


@windows_paths
def test_a_turn_keeps_the_folder_commands_current(frame, env):
    from thechatplace.claude_cli import StreamParser
    select(frame, "Hub probe")
    frame.on_open_session()
    runner = FakeRunner([], "C:\\G\\Scratch", "", None)
    runner.parser = StreamParser()
    runner.parser.commands = [{"name": "fresh-skill"}]
    frame._runners["own-1"] = runner
    frame._on_turn_event({"id": "own-1"}, "Hub probe", TurnEvent("finished", text="ok"))
    assert [c["name"] for c in frame._commands[_folder_key("c:\\g\\scratch\\")]] == \
        ["fresh-skill"]  # one key per folder, whatever the case or a trailing slash


def _folder_key(cwd):
    from thechatplace.ui.main_frame import _folder_key as key
    return key(cwd)


def test_commands_never_open_by_themselves(frame, env, monkeypatch):
    # A claude to find, as on Kelly's PC; the fetch itself is faked by the fixture.
    monkeypatch.setattr(platform_paths, "find_claude",
                        lambda: platform_paths.ClaudeLookup("claude.exe"))
    from thechatplace.ui import main_frame
    select(frame, "Hub probe")
    frame.on_open_session()
    # Reader creation is asynchronous (#184): finish the load announcement
    # before checking the command-fetch announcement in isolation.
    assert pump(lambda: frame._chat_loaded and not frame._reader_busy)
    assert pump(lambda: frame._commands)
    frame._commands.clear()
    monkeypatch.setattr("thechatplace.ui.main_frame.CommandPickerDialog",
                        lambda *a: pytest.fail("opened by itself"))
    frame.on_insert_command()
    assert env["feedback"][-1] == "Getting the commands for this folder."
    assert pump(lambda: env["feedback"][-1] == key_name("Commands are ready: press Ctrl+/ or Commands."))
    frame._commands.clear()
    monkeypatch.setattr(main_frame, "fetch_commands", lambda exe, cwd: [])
    frame.on_insert_command()
    assert pump(lambda: env["feedback"][-1] == "Couldn't get the commands from Claude Code.")


def test_inserting_keeps_line_breaks_and_leaves_paths_alone(frame):
    select(frame, "Hub probe")
    frame.on_open_session()
    frame.reply_text.SetValue("/context\n\nSecond paragraph.")
    frame._insert_command("compact", FAKE_COMMANDS)
    assert frame.reply_text.GetValue() == "/compact \n\nSecond paragraph."
    frame.reply_text.SetValue("/path/x is broken")
    frame._insert_command("compact", FAKE_COMMANDS)
    assert frame.reply_text.GetValue() == "/compact /path/x is broken"


def test_picker_with_nothing_matching_chooses_nothing(frame):
    from thechatplace.ui.dialogs import CommandPickerDialog
    dialog = CommandPickerDialog(frame, FAKE_COMMANDS)
    try:
        dialog.search.SetValue("zzz")
        assert list(dialog.list.GetStrings()) == ["Nothing matches."]
        assert dialog.list.GetName() == "Commands and skills, 0 of 3"
        dialog._choose()
        assert dialog.chosen is None
    finally:
        dialog.Destroy()


def test_ctrl_slash_is_on_the_chat_menu(frame):
    items = frame.GetMenuBar().GetMenu(frame.GetMenuBar().FindMenu("Chat")).GetMenuItems()
    item = [i for i in items if i.GetItemLabelText().startswith("Insert Command")][0]
    assert item.GetAccel() is not None and item.GetAccel().GetKeyCode() == ord("/")


# -- attachments (#22) -----------------------------------------------------------------------

TINY_PNG = ("iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNkYAAAAAYAAjCB0C8"
            "AAAAASUVORK5CYII=")


def _files(env):
    import base64
    image = env["tmp"] / "screen shot.png"
    image.write_bytes(base64.b64decode(TINY_PNG))
    note = env["tmp"] / "log.txt"
    note.write_text("error 42", encoding="utf-8")
    return image, note


def test_attach_then_send_puts_images_inline_and_files_as_mentions(frame, env, fake_runner):
    image, note = _files(env)
    select(frame, "Hub probe")
    frame.on_open_session()
    assert not frame.attach_list.IsShown()
    frame._add_attachments("own-1", [str(image), str(note)])
    assert frame.attach_list.IsShown()
    assert list(frame.attach_list.GetStrings()) == ["screen shot.png", "log.txt"]
    # Its name is "Attachments", the name screen readers get (on Windows
    # through its accessible, not the text before it); the files are its
    # rows, and the hint its description (bld13).
    assert frame.attach_list.GetName() == "Attachments"
    if wx.Platform == "__WXMSW__":
        accessible = frame.attach_list.GetAccessible()
        assert accessible.GetName(0) == (wx.ACC_OK, "Attachments")
        assert accessible.GetDescription(0) == (wx.ACC_OK, "Delete removes one")
    from thechatplace.ui import gtk_a11y
    if gtk_a11y.IS_LINUX:
        assert gtk_a11y.get_description(frame.attach_list) == "Delete removes one"
    assert env["feedback"][-1].startswith("Attached screen shot.png, log.txt.")
    frame.reply_text.SetValue("What went wrong?")
    frame.on_send()
    runner = fake_runner.instances[-1]
    assert runner.prompt == f'What went wrong?\n\nAttached: @"{note}"'
    assert [b["type"] for b in runner.images] == ["image"]
    assert env["feedback"][-1].endswith("With 1 image.")
    assert "Attached:" not in env["feedback"][-1]  # read back as typed
    assert not frame.attach_list.IsShown() and frame._attachments == {}


def test_an_attachment_alone_can_be_sent(frame, env, fake_runner):
    image, _note = _files(env)
    select(frame, "Hub probe")
    frame.on_open_session()
    frame._add_attachments("own-1", [str(image)])
    frame.on_send()
    assert fake_runner.instances[-1].images and fake_runner.instances[-1].prompt == ""


def test_queued_message_takes_attachments_as_mentions(frame, env):
    image, _note = _files(env)
    select(frame, "Hub probe")
    frame.on_open_session()
    frame._runners["own-1"] = FakeRunner([], "", "", None)
    frame._add_attachments("own-1", [str(image)])
    frame.reply_text.SetValue("And this")
    frame.on_send()
    assert frame._queued["own-1"] == [f'And this\n\nAttached: @"{image}"']
    assert frame._attachments == {}


def test_delete_removes_an_attachment(frame, env):
    image, note = _files(env)
    select(frame, "Hub probe")
    frame.on_open_session()
    frame._add_attachments("own-1", [str(image), str(note)])
    frame.attach_list.SetSelection(0)
    event = wx.KeyEvent(wx.wxEVT_KEY_DOWN)
    event.SetKeyCode(wx.WXK_DELETE)
    frame._on_attach_key(event)
    assert frame._attachments["own-1"] == [str(note)]
    assert env["feedback"][-1] == "Removed screen shot.png. 1 attachment: log.txt."


def test_pasting_a_picture_attaches_it(frame, env, monkeypatch):
    select(frame, "Hub probe")
    frame.on_open_session()
    monkeypatch.setattr(frame, "_clipboard_image", lambda: wx.Bitmap(4, 4))

    class Paste:
        skipped = False

        def Skip(self):
            Paste.skipped = True
    frame._on_reply_paste(Paste())
    paths = frame._attachments["own-1"]
    assert len(paths) == 1 and paths[0].endswith(".png") and not Paste.skipped
    assert "pasted images" in paths[0]
    monkeypatch.setattr(frame, "_clipboard_image", lambda: None)
    frame._on_reply_paste(Paste())
    assert Paste.skipped  # text pastes as usual


class _Paste:
    def __init__(self):
        self.skipped = False

    def Skip(self):
        self.skipped = True


def test_pasting_copied_files_attaches_them(frame, env, monkeypatch):
    # Kelly copied a .jpg in File Explorer: a file on the clipboard, not a
    # picture, and Ctrl+V did nothing.
    image, note = _files(env)
    select(frame, "Hub probe")
    frame.on_open_session()
    monkeypatch.setattr(frame, "_clipboard_files", lambda: ([str(image), str(note)], []))
    monkeypatch.setattr(frame, "_clipboard_image", lambda: pytest.fail("files come first"))
    paste = _Paste()
    frame._on_reply_paste(paste)
    assert frame._attachments["own-1"] == [str(image), str(note)]
    assert not paste.skipped


def test_pasting_only_a_folder_says_it_cant_be_attached(frame, env, monkeypatch):
    select(frame, "Hub probe")
    frame.on_open_session()
    monkeypatch.setattr(frame, "_clipboard_files", lambda: ([], [str(env["tmp"])]))
    said = []
    monkeypatch.setattr(frame, "_feedback", lambda text, *a, **k: said.append(text))
    paste = _Paste()
    frame._on_reply_paste(paste)
    assert not frame._attachments.get("own-1")
    assert said and "folder can't be attached" in said[-1]


def test_pasting_files_into_a_chat_not_started_here_pastes_as_usual(frame, env, monkeypatch):
    image, _note = _files(env)
    select(frame, "Quiet one")
    frame.on_open_session()
    monkeypatch.setattr(frame, "_clipboard_files", lambda: ([str(image)], []))
    paste = _Paste()
    frame._on_reply_paste(paste)
    assert paste.skipped


def test_attachments_are_for_own_sessions_and_follow_the_session(frame, env):
    image, _note = _files(env)
    select(frame, "Quiet one")
    frame.on_open_session()
    frame.on_attach_files()
    assert env["feedback"][-1].startswith("Attachments are for The Chat Place")
    select(frame, "Hub probe")
    frame.on_open_session()
    frame._add_attachments("own-1", [str(image)])
    select(frame, "Quiet one")
    frame.on_open_session()
    assert not frame.attach_list.IsShown()
    select(frame, "Hub probe")
    frame.on_open_session()
    assert frame.attach_list.IsShown()  # still waiting for this session's next message


def test_a_turn_that_never_starts_gives_back_your_words_and_attachments(frame, env, fake_runner):
    image, note = _files(env)
    select(frame, "Hub probe")
    frame.on_open_session()
    frame._add_attachments("own-1", [str(image), str(note)])
    frame.reply_text.SetValue("Why does this fail?")
    frame.on_send()
    assert frame._attachments == {}
    runner = fake_runner.instances[-1]
    runner.session_started = False
    frame._on_turn_event({"id": "own-1"}, "Hub probe",
                         TurnEvent("failed", text="Not signed in.", is_error=True))
    assert frame.reply_text.GetValue() == "Why does this fail?"  # as typed, no Attached: line
    assert frame._attachments["own-1"] == [str(image), str(note)]  # the image too
    assert frame.attach_list.IsShown()


def test_shift_insert_pastes_through_the_same_path(frame, monkeypatch):
    select(frame, "Hub probe")
    frame.on_open_session()
    pasted = []
    monkeypatch.setattr(frame.reply_text, "Paste", lambda: pasted.append(True))
    monkeypatch.setattr(wx.Window, "FindFocus", staticmethod(lambda: frame.reply_text))
    event = wx.KeyEvent(wx.wxEVT_CHAR_HOOK)
    event.SetKeyCode(wx.WXK_INSERT)
    event.SetShiftDown(True)
    frame._on_char_hook(event)
    assert pasted == [True]


# -- search (#21) -----------------------------------------------------------------------------


def test_find_sessions_filters_by_text_and_escape_clears(frame, env, monkeypatch):
    monkeypatch.setattr(wx.Window, "FindFocus", staticmethod(lambda: frame.session_list))
    monkeypatch.setattr(frame, "_ask_text", lambda title, prompt, value, on_ok=None: "pick NAME")
    frame.on_find()
    assert [s.split(",")[0] for s in frame.session_list.GetStrings()] == ["Blocked one"]
    assert frame.session_list_description == 'matching "pick NAME", 1 of 3'
    assert env["feedback"][-1] == '1 session matching "pick NAME". Escape shows them all.'
    event = wx.KeyEvent(wx.wxEVT_CHAR_HOOK)
    event.SetKeyCode(wx.WXK_ESCAPE)
    frame._on_char_hook(event)
    assert frame.session_list.GetCount() == 3 and frame.session_list_description == ""
    assert _platform_description(frame) == ""  # cleared for screen readers too


def test_find_sessions_works_with_a_view_and_says_nothing_found(frame, env, monkeypatch):
    monkeypatch.setattr(wx.Window, "FindFocus", staticmethod(lambda: frame.session_list))
    show_view(frame, "desktop")
    monkeypatch.setattr(frame, "_ask_text", lambda title, prompt, value, on_ok=None: "probe")
    frame.on_find()  # "Hub probe" is a Chat Place session, not in this view
    assert frame.session_list.GetCount() == 0
    assert frame.session_list_description == ('desktop app or Cowork, '
                                              'matching "probe", 0 of 3')
    assert env["feedback"][-1] == 'No sessions matching "probe". Escape shows them all.'


def _load_three(frame, env):
    add_transcript(env, "C:\\G\\Repo", "cli-a", [
        user_text("First question"),
        assistant_block(text_block("Short line\nThe word GIRAFFE is hidden here."), "m1"),
        user_text("Second about giraffe"),
        assistant_block(text_block("No animals."), "m2")])
    select(frame, "Quiet one")
    frame.on_open_session()
    assert pump(lambda: frame._chat_loaded and frame.chat_list.GetCount() == 4)


def test_find_says_the_message_found_in_words_not_markdown(frame, env, monkeypatch):
    """#816: Find said the raw first line, a heading with its "##"."""
    add_transcript(env, "C:\\G\\Repo", "cli-a", [
        user_text("Who won?"),
        assistant_block(text_block("## Results\n\nThe **giraffe** won."), "m1")])
    select(frame, "Quiet one")
    frame.on_open_session()
    assert pump(lambda: frame._chat_loaded and frame.chat_list.GetCount() == 2)
    monkeypatch.setattr(wx.Window, "FindFocus", staticmethod(lambda: frame.chat_list))
    monkeypatch.setattr(frame, "_ask_text", lambda title, prompt, value: "giraffe")
    frame.chat_list.SetSelection(0)
    frame.on_find()
    assert env["feedback"][-1] == "Found in message 2 of 2: Claude: Results."


def test_find_in_messages_searches_whole_text_and_moves_with_f3(frame, env, monkeypatch):
    _load_three(frame, env)
    monkeypatch.setattr(wx.Window, "FindFocus", staticmethod(lambda: frame.chat_list))
    monkeypatch.setattr(frame, "_ask_text", lambda title, prompt, value, on_ok=None: "giraffe")
    frame.chat_list.SetSelection(0)
    frame.on_find()
    assert frame.chat_list.GetSelection() == 1  # found past the first line
    assert env["feedback"][-1] == "Found in message 2 of 4: Claude: Short line."
    frame.find_again(True)
    assert frame.chat_list.GetSelection() == 2
    frame.find_again(True)
    assert frame.chat_list.GetSelection() == 1
    assert env["feedback"][-1].endswith("Searched round from the other end.")
    frame.find_again(False)
    assert frame.chat_list.GetSelection() == 2
    assert env["feedback"][-1].endswith("Searched round from the other end.")
    frame.find_again(False)
    assert frame.chat_list.GetSelection() == 1
    assert not env["feedback"][-1].endswith("other end.")


def test_find_in_messages_says_when_nothing_matches(frame, env, monkeypatch):
    _load_three(frame, env)
    monkeypatch.setattr(wx.Window, "FindFocus", staticmethod(lambda: frame.chat_list))
    monkeypatch.setattr(frame, "_ask_text", lambda title, prompt, value, on_ok=None: "zebra")
    frame.on_find()
    assert env["feedback"][-1] == 'No message contains "zebra".'
# -- usage and context (#19) -----------------------------------------------------------------


def _limits(seven, *, now=None):
    import time
    now = time.time() if now is None else now
    return {"status": "allowed", "unifiedWindows": {
        "five_hour": {"utilization": 0.1, "resetsAt": now + 3600},
        "seven_day": {"utilization": seven, "resetsAt": now + 86400}}}


def test_limits_are_kept_and_a_near_limit_is_said_once(frame, env):
    import time
    now = time.time()  # All reports describe the same reset window, even across a second boundary.
    frame._runners["own-1"] = FakeRunner([], "", "", None)
    frame._on_turn_event({"id": "own-1"}, "Hub probe", TurnEvent("limits", data=_limits(0.5, now=now)))
    assert frame._limits["unifiedWindows"]["seven_day"]["utilization"] == 0.5
    said = len(env["spoken"])
    frame._on_turn_event({"id": "own-1"}, "Hub probe", TurnEvent("limits", data=_limits(0.92, now=now)))
    frame._on_turn_event({"id": "own-1"}, "Hub probe", TurnEvent("limits", data=_limits(0.93, now=now)))
    warnings = [s for s in env["spoken"][said:] if "weekly limit" in s]
    assert len(warnings) == 1 and warnings[0].startswith("You've used 92% of your weekly limit")


def _usage_dialog(frame, monkeypatch, act=None):
    """Ctrl+Shift+U with the dialog never shown: what it lists, its title,
    the list's name, and what's selected."""
    seen = {}

    def modal(dialog):
        seen.update(title=dialog.GetTitle(), name=dialog.list.GetName(),
                    selected=dialog.list.GetSelection(), escape=dialog.GetEscapeId(),
                    rows=[dialog.list.GetString(i) for i in range(dialog.list.GetCount())])
        if act:
            act(dialog)
        dialog.Destroy()
    monkeypatch.setattr(frame, "_modal", modal)
    frame.on_usage()
    return seen


def test_usage_and_context_command(frame, env, monkeypatch):
    add_transcript(env, "C:\\G\\Repo", "cli-a", [user_text("Hi"), {
        "type": "assistant", "uuid": "a1", "timestamp": "2026-10-07T03:00:00Z", "message": {
            "role": "assistant", "id": "m1", "model": "claude-opus-5-5",
            "content": [{"type": "text", "text": "Hello"}],
            "usage": {"input_tokens": 100, "cache_read_input_tokens": 170_000,
                      "output_tokens": 900}}}])
    select(frame, "Quiet one")
    frame.on_open_session()
    assert pump(lambda: frame._chat_loaded and frame._reader is not None)
    spoken, feedback = len(env["spoken"]), len(env["feedback"])
    seen = _usage_dialog(frame, monkeypatch)
    # A list to read (#130), the first line selected; nothing spoken over it.
    assert seen["title"] == "Usage and Context" and seen["name"] == "Usage and context"
    assert seen["selected"] == 0 and seen["escape"] == wx.ID_CANCEL
    # The window isn't known yet: no percentage, and no warning.
    assert seen["rows"][0].startswith("Quiet one: Context: 171,000 tokens used; the "
                                      "window's size isn't known")
    assert seen["rows"][1:] == ["Usage limits: not known until a Chat Place session runs a turn."]
    assert len(env["spoken"]) == spoken and len(env["feedback"]) == feedback
    # A turn of ours reported this model's window and the limits: now there's
    # a percentage, a line for each limit, and over 80% it's said once, unasked.
    frame._model_windows["claude-opus-5-5"] = 200_000
    frame._limits = _limits(0.34)
    seen = _usage_dialog(frame, monkeypatch)
    assert seen["rows"][0].startswith("Quiet one: Context 86% full: 171,000 of 200,000")
    assert seen["rows"][1].startswith("5-hour limit 10% used, resets ")
    assert seen["rows"][2].startswith("Weekly limit 34% used, resets ")
    assert len(seen["rows"]) == 3
    frame._check_context()
    frame._check_context()
    assert sum("Context 86% full" in s for s in env["spoken"]) == 1


def _hook(dialog, code, ctrl=False, shift=False):
    """A key as the dialog's char hook sees it (Escape, Ctrl+C)."""
    event = wx.KeyEvent(wx.wxEVT_CHAR_HOOK)
    event.SetKeyCode(code)
    event.SetControlDown(ctrl)
    event.SetShiftDown(shift)
    event.SetEventObject(dialog.list)
    dialog.GetEventHandler().ProcessEvent(event)


def test_usage_dialog_with_no_session_copies_and_closes_on_escape(frame, env, monkeypatch):
    frame._limits = _limits(0.5)
    closed = []

    def act(dialog):
        dialog.Bind(wx.EVT_BUTTON, lambda e: closed.append(e.GetId()), id=wx.ID_CANCEL)
        monkeypatch.setattr(wx.Window, "FindFocus", staticmethod(lambda: dialog.list))
        dialog.list.SetSelection(1)
        _hook(dialog, ord("C"), ctrl=True)  # Ctrl+C in the list: the selected line
        copies = len(env["copied"])
        _hook(dialog, ord("C"), ctrl=True, shift=True)  # not Ctrl+Shift+C
        assert len(env["copied"]) == copies
        dialog.copy_all()  # Copy All: every line
        _hook(dialog, wx.WXK_ESCAPE)
    seen = _usage_dialog(frame, monkeypatch, act)
    assert seen["rows"][0] == ("Context: no session is loaded. Load one to see how full its "
                               "context is.")
    assert [r.split(" used")[0] for r in seen["rows"][1:]] == ["5-hour limit 10%",
                                                               "Weekly limit 50%"]
    assert env["copied"][-2] == seen["rows"][1]
    assert env["copied"][-1] == "\n".join(seen["rows"])
    assert env["feedback"][-2:] == ["Copied the line.", "Copied usage and context."]
    assert closed == [wx.ID_CANCEL]  # Escape presses Close


def test_usage_dialog_says_when_the_clipboard_fails(frame, env, monkeypatch):
    monkeypatch.setattr(type(frame), "_copy_text", lambda self, text: False)
    _usage_dialog(frame, monkeypatch, lambda dialog: dialog.copy_selected())
    assert env["feedback"][-1] == "Couldn't open the clipboard."


def test_usage_dialog_is_named_for_screen_readers(frame):
    from thechatplace.ui.dialogs import UsageDialog
    dialog = UsageDialog(frame, ["Context: not known."], lambda text, one: None)
    try:
        assert dialog.GetTitle() == "Usage and Context"
        assert dialog.list.GetName() == "Usage and context"
        close = dialog.FindWindow(wx.ID_CANCEL)
        assert close is not None and close.GetLabel() == "C&lose"
        assert dialog.GetDefaultItem() is close
        labels = [c.GetLabel() for c in dialog.GetChildren() if isinstance(c, wx.Button)]
        assert labels == ["&Copy", "Copy &All", "C&lose"]
    finally:
        dialog.Destroy()


def test_a_usage_limit_failure_is_said_plainly(frame, env):
    import time
    select(frame, "Hub probe")
    frame.on_open_session()
    frame._runners["own-1"] = FakeRunner([], "", "", None)
    reset = int(time.time() + 3600)
    frame._on_turn_event({"id": "own-1"}, "Hub probe", TurnEvent(
        "finished", text=f"Claude AI usage limit reached|{reset}", is_error=True))
    assert "You've reached your Claude usage limit. It resets" in env["spoken"][-1]


def test_compaction_is_said(frame, env):
    frame._runners["own-1"] = FakeRunner([], "", "", None)
    frame._on_turn_event({"id": "own-1"}, "Hub probe", TurnEvent("compacted"))
    assert env["feedback"][-1] == "Hub probe: Conversation compacted."


def test_find_says_when_it_goes_round_at_either_end(frame, env, monkeypatch):
    _load_three(frame, env)  # matches at rows 1 and 2 (of 0-3)
    monkeypatch.setattr(wx.Window, "FindFocus", staticmethod(lambda: frame.chat_list))
    frame._find_text = "giraffe"
    frame.chat_list.SetSelection(3)  # the last message
    frame.find_again(True)
    assert frame.chat_list.GetSelection() == 1
    assert env["feedback"][-1].endswith("Searched round from the other end.")
    frame.chat_list.SetSelection(0)  # the first message
    frame.find_again(False)
    assert frame.chat_list.GetSelection() == 2
    assert env["feedback"][-1].endswith("Searched round from the other end.")
    frame.chat_list.SetSelection(3)
    monkeypatch.setattr(frame, "_ask_text", lambda title, prompt, value, on_ok=None: "giraffe")
    frame.on_find()  # a new search from the last message goes round too
    assert frame.chat_list.GetSelection() == 1
    assert env["feedback"][-1].endswith("Searched round from the other end.")


def test_find_with_a_single_match_says_so_both_ways(frame, env, monkeypatch):
    _load_three(frame, env)
    monkeypatch.setattr(wx.Window, "FindFocus", staticmethod(lambda: frame.chat_list))
    frame._find_text = "No animals"
    frame.chat_list.SetSelection(3)
    frame.find_again(True)
    assert frame.chat_list.GetSelection() == 3
    assert env["feedback"][-1].endswith("It's the only message that matches.")
    frame.find_again(False)
    assert env["feedback"][-1].endswith("It's the only message that matches.")


def test_shift_f3_with_nothing_selected_starts_from_the_last(frame, env, monkeypatch):
    _load_three(frame, env)
    monkeypatch.setattr(wx.Window, "FindFocus", staticmethod(lambda: frame.chat_list))
    frame._find_text = "No animals"  # the last message
    frame.chat_list.SetSelection(wx.NOT_FOUND)
    frame.find_again(False)
    assert frame.chat_list.GetSelection() == 3
    assert not env["feedback"][-1].endswith("other end.")


def test_f5_mentions_the_filter(frame, env, monkeypatch):
    monkeypatch.setattr(wx.Window, "FindFocus", staticmethod(lambda: frame.session_list))
    frame._set_session_search("quiet")
    frame.refresh_sessions(force=True, resort=True)
    settle(frame)
    assert env["feedback"][-1].endswith('Showing all chats except archived and hidden, matching "quiet": 1 of 3 chats.')


def _load_code(frame, env):
    fence = "`" * 3
    add_transcript(env, "C:\\G\\Repo", "cli-a", [
        user_text("Show me"),
        assistant_block(text_block(f"Two ways:\n\n{fence}python\nprint(1)\n{fence}\n\n"
                                   f"or\n\n~~~bash\necho hi\necho there\n~~~\nDone."), "m1"),
        user_text("Thanks")])
    select(frame, "Quiet one")
    frame.on_open_session()
    assert pump(lambda: frame._chat_loaded and frame.chat_list.GetCount() == 3)


def test_a_message_rows_text_and_name_are_the_same_words(frame, env):
    """#799: JAWS read a row's text, the raw first line ("## Results"), on
    arriving in a chat, and its name, the whole message in words, on arrowing.
    They're one text now; with only first lines read, the first line clean."""
    add_transcript(env, "C:\\G\\Repo", "cli-a", [
        user_text("How did it go?"),
        assistant_block(text_block("## Test results\n\n**12 of 12** passed."), "m1")])
    select(frame, "Quiet one")
    frame.on_open_session()
    assert pump(lambda: frame._chat_loaded and frame.chat_list.GetCount() == 2)
    words = "Claude: Test results. 12 of 12 passed."
    assert frame.chat_list.GetString(1) == frame._message_item_text(1) == words
    frame.speech.full_messages_in_list = False
    frame._rebuild_chat_list(keep_key=frame._chat_keys[1])
    assert frame._message_item_text(1) is None  # its name is its own text
    assert "#" not in frame.chat_list.GetString(1)
    assert frame.chat_list.GetString(1).startswith("Claude: Test results")


def _grow(frame, row, text="\n\nAnd more."):
    """A piece more of the reply in ``row``, as a read of its history brings it."""
    frame._chat_messages[row] = dataclasses.replace(
        frame._chat_messages[row], text=frame._chat_messages[row].text + text)
    frame._rebuild_chat_list()


def _moved(listbox):
    """What an arrow key sends once the selection has moved."""
    event = wx.CommandEvent(wx.wxEVT_LISTBOX, listbox.GetId())
    event.SetEventObject(listbox)
    listbox.GetEventHandler().ProcessEvent(event)


def _held_row(frame, env, monkeypatch):
    """A reply growing under you: its row, held as it was, while its chat
    works (#851)."""
    _load_code(frame, env)
    monkeypatch.setattr(frame, "_chat_still_writing", lambda: True)
    monkeypatch.setattr(frame.chat_list, "HasFocus", lambda: True)
    frame.chat_list.SetSelection(1)
    before = frame.chat_list.GetString(1)
    _grow(frame, 1)
    assert frame.chat_list.GetString(1) == before and frame._message_rows.held == 1
    return before


def test_the_message_you_are_on_isnt_rewritten_as_it_grows(frame, env, monkeypatch):
    """#799: a row holds its whole message, so a reply being written would
    change the row under focus with every piece, and be read each time. It's
    held until you leave it; another row changes at once, and so does yours
    when its first line changes."""
    before = _held_row(frame, env, monkeypatch)
    assert frame._message_item_text(1).endswith("And more.")  # read afresh on arrowing
    # The session list being refreshed doesn't end the hold: its rows once kept
    # what they were written from in the same place, and each wiped the other's.
    sessions = dict(frame._row_basis)
    frame.refresh_sessions(force=True)
    settle(frame)
    assert frame._row_basis.keys() >= sessions.keys() and sessions
    _grow(frame, 1)
    assert frame.chat_list.GetString(1) == before
    _grow(frame, 2)
    assert frame.chat_list.GetString(2).endswith("And more.")  # not the one you're on
    frame.chat_list.SetSelection(0)
    _moved(frame.chat_list)
    assert pump(lambda: frame.chat_list.GetString(1).endswith("And more."))
    assert frame._message_rows.held is None and frame.chat_list.GetSelection() == 0
    frame.chat_list.SetSelection(1)
    frame._chat_messages[1] = dataclasses.replace(frame._chat_messages[1], text="Rewritten.")
    frame._rebuild_chat_list()
    assert frame.chat_list.GetString(1) == "Claude: Rewritten."


def test_a_held_row_is_written_when_find_takes_you_off_it(frame, env, monkeypatch):
    """#799: Find moves the selection itself, with no event from the list."""
    before = _held_row(frame, env, monkeypatch)
    frame._find_text = "Thanks"
    frame.find_again()
    assert frame.chat_list.GetSelection() == 2
    assert frame.chat_list.GetString(1) != before
    assert frame.chat_list.GetString(1).endswith("And more.")


def test_a_held_row_is_written_when_a_search_result_takes_you_off_it(frame, env, monkeypatch):
    from thechatplace.search import Match
    _held_row(frame, env, monkeypatch)
    thanks = frame._chat_messages[2]
    frame._go_to_match(Match(frame._open.key, "Quiet one", thanks.key, "You", "", "Thanks", 2))
    assert frame.chat_list.GetSelection() == 2
    assert frame.chat_list.GetString(1).endswith("And more.")


def test_a_held_row_is_written_when_a_right_click_takes_you_off_it(frame, env, monkeypatch):
    _held_row(frame, env, monkeypatch)
    monkeypatch.setattr(frame.chat_list, "HitTest", lambda point: 2)
    monkeypatch.setattr(frame.chat_list, "SetFocus", lambda: None)
    seen = []
    monkeypatch.setattr(frame.chat_list, "PopupMenu",
                        lambda menu, position: seen.append(frame.chat_list.GetString(1)))
    frame._on_message_menu(_RightClick())
    assert len(seen) == 1 and seen[0].endswith("And more.")  # before the menu opens


def test_a_held_row_is_written_when_the_list_loses_focus(frame, env, monkeypatch):
    before = _held_row(frame, env, monkeypatch)
    monkeypatch.setattr(frame.chat_list, "HasFocus", lambda: False)
    event = wx.FocusEvent(wx.wxEVT_KILL_FOCUS, frame.chat_list.GetId())
    event.SetEventObject(frame.chat_list)
    frame.chat_list.GetEventHandler().ProcessEvent(event)
    assert frame.chat_list.GetString(1) == before  # once the focus has finished moving
    assert pump(lambda: frame.chat_list.GetString(1).endswith("And more."))
    assert frame.chat_list.GetSelection() == 1


def test_a_held_row_is_written_on_the_next_refresh_if_you_left_it_quietly(frame, env, monkeypatch):
    _held_row(frame, env, monkeypatch)
    frame._on_chat_timer()
    assert frame._message_rows.held == 1  # still on it
    frame.chat_list.SetSelection(0)  # no event
    frame._on_chat_timer()
    assert frame.chat_list.GetString(1).endswith("And more.")


def test_a_held_row_is_written_once_its_reply_is_finished(frame, env, monkeypatch):
    """#851: the row you're on was held while the reply grew and written only
    on leaving it, so say-line read an older piece of a finished reply. Once
    the turn has ended it's written, once, where you are; and a row that
    changes after that isn't held."""
    writing = [True]
    _held_row(frame, env, monkeypatch)
    monkeypatch.setattr(frame, "_chat_still_writing", lambda: writing[0])
    frame._on_chat_timer()
    assert frame._message_rows.held == 1  # still being written
    writing[0] = False
    frame._on_chat_timer()
    assert frame.chat_list.GetString(1).endswith("And more.")
    assert frame._message_rows.held is None and frame.chat_list.GetSelection() == 1
    _grow(frame, 1, "\n\nLater.")
    assert frame.chat_list.GetString(1).endswith("Later.") and frame._message_rows.held is None


def test_the_status_bar_shows_a_reply_in_words_not_markdown(frame, env, fake_runner):
    """#859: speech dropped the marks; the status bar (and Ctrl+9) showed
    "You sent **2 lines**"."""
    shown = []
    real = frame._status

    def status(text):
        real(text)
        shown.append(frame._status_latest)
    frame._status = status
    _start(frame, fake_runner)
    frame._on_turn_event({"id": "own-1"}, "Hub probe",
                         TurnEvent("finished", text="Got it. You sent **2 lines** in `one` go."))
    assert "Hub probe replied. Got it. You sent 2 lines in one go." in shown
    assert not any("*" in text or "`" in text for text in shown)


def test_a_read_begun_before_a_turn_ended_is_read_again_once(frame, env, fake_runner,
                                                             monkeypatch):
    """#855: a read that began before one of our turns ended (or began) says
    that chat is still working, beside its finished reply; Express wrote its
    row "working" and read it again by itself. It's read again instead, once
    in a row, keeping F5's force and resort, and a provider whose discovery
    failed in it is still said."""
    _start(frame, fake_runner)
    settle(frame)
    snap = frame._snapshot
    calls = []
    monkeypatch.setattr(frame, "refresh_sessions",
                        lambda force=False, resort=False: calls.append((force, resort)))
    stale = dataclasses.replace(snap, newly_failed_providers={"codex"})
    frame._apply_snapshot(stale, [], {}, True, True, running=set())  # own-1 runs now
    assert calls == [(True, True)] and frame._snapshot is snap
    # The read after it is used whatever, and says what the first one found.
    again = dataclasses.replace(snap, newly_failed_providers=set())
    frame._apply_snapshot(again, [], {}, True, True, running=set())
    assert calls == [(True, True)] and frame._snapshot is again
    assert any(text.startswith("Codex session discovery is unavailable")
               for text in env["feedback"])
    # The same turns running as when it began: used at once.
    same = dataclasses.replace(snap, newly_failed_providers=set())
    frame._apply_snapshot(same, [], {}, False, running=set(frame._runners))
    assert calls == [(True, True)] and frame._snapshot is same


def test_the_loaded_chat_is_writing_only_while_its_turn_runs(frame, env, fake_runner):
    """#851: what MessageRows asks before holding the row you're on."""
    assert not frame._chat_still_writing()  # nothing loaded
    _start(frame, fake_runner)
    assert frame._chat_still_writing()
    frame._on_turn_event({"id": "own-1"}, "Hub probe", TurnEvent("finished", text="Done."))
    assert not frame._chat_still_writing()


def test_a_held_row_is_forgotten_when_another_chat_loads(frame, env, monkeypatch):
    """#799: the write still owed for it must not put "No messages yet." over
    the chat that's loading."""
    _held_row(frame, env, monkeypatch)
    frame._message_rows._moved(wx.CommandEvent())  # one is already on its way
    monkeypatch.setattr(frame, "_refresh_chat", lambda: None)  # still loading
    frame.open_session(frame._open)
    assert frame._message_rows.held is None
    wx.Yield()
    assert list(frame.chat_list.GetStrings()) == ["Loading messages\u2026"]


def test_messages_sharing_a_key_are_held_by_their_own_first_line(frame, env, monkeypatch):
    """#799: text either side of a tool call is one reply's, with one key. The
    first one's row must not be held by the other's first line."""
    _load_code(frame, env)
    for row, text in ((1, "One."), (2, "Two.")):
        frame._chat_messages[row] = dataclasses.replace(
            frame._chat_messages[row], key="shared", text=text)
    frame._rebuild_chat_list()
    monkeypatch.setattr(frame.chat_list, "HasFocus", lambda: True)
    frame.chat_list.SetSelection(1)
    frame._chat_messages[1] = dataclasses.replace(frame._chat_messages[1], text="Changed.")
    frame._rebuild_chat_list()
    assert frame.chat_list.GetString(1) == "Claude: Changed."


def test_a_queued_row_stays_put_while_the_reply_above_it_grows(frame, env, monkeypatch):
    """#799: the queue's rows come after the conversation, and aren't rewritten
    for it; nor is the row you're on held once a queued one goes."""
    before = _held_row(frame, env, monkeypatch)
    from thechatplace.transcript import QUEUED, ChatMessage
    queued = [ChatMessage(QUEUED, "**Next** thing", key="queued:a:0")]
    monkeypatch.setattr(frame, "_queued_rows", lambda: list(queued))
    frame._rebuild_chat_list()
    assert frame.chat_list.GetString(3) == "Queued: Next thing."
    assert frame.chat_list.GetString(1) == before and frame._message_rows.held == 1
    queued.clear()
    frame._rebuild_chat_list()
    assert frame.chat_list.GetCount() == 3 and frame._message_rows.held == 1


def _words_by_thread(monkeypatch):
    """Which thread worked out each message's words."""
    import threading
    from thechatplace import announce
    worked, real = [], announce.spoken_markdown

    def spoken(text, *args, **kwargs):
        if kwargs.get("describe_code"):
            worked.append((text, threading.current_thread() is threading.main_thread()))
        return real(text, *args, **kwargs)
    monkeypatch.setattr(announce, "spoken_markdown", spoken)
    return worked


def test_a_chats_words_are_worked_out_where_its_read(frame, env, monkeypatch):
    """#799: never on the window's thread, as it loads, as tool activity is
    turned on and off, or as Settings changes what a row is. Settings sets the
    rows once and keeps your place."""
    from thechatplace.ui import main_frame
    worked = _words_by_thread(monkeypatch)
    add_transcript(env, "C:\\G\\Repo", "cli-a", [
        user_text("The question"),
        assistant_block(tool_use_block("Bash", {"command": "pytest -q"}, "t1"), "m1"),
        tool_result("t1", "12 passed"),
        assistant_block(text_block("## Result\n\nPassed"), "m2"), user_text("Last words")])
    select(frame, "Quiet one")
    frame.on_open_session()
    assert pump(lambda: frame._chat_loaded and frame.chat_list.GetCount() == 3)
    texts = ("The question", "12 passed", "## Result\n\nPassed", "Last words")

    def ours():
        return [entry for entry in worked if entry[0].endswith(texts)]
    assert len(ours()) == 4  # the hidden tool result's too
    frame._set_activity(True)
    assert frame.chat_list.GetCount() == 5
    frame._set_activity(False)
    frame._set_activity(True)
    frame._set_activity(False)
    frame.chat_list.SetSelection(1)

    class Picks(main_frame.SettingsDialog):
        def ShowModal(self):
            self.whole_in_list.SetValue(not self.whole_in_list.GetValue())
            return wx.ID_OK
    monkeypatch.setattr(main_frame, "SettingsDialog", Picks)
    rewritten = []
    monkeypatch.setattr(frame.chat_list, "SetString", lambda *a: rewritten.append(a))
    frame.on_settings()
    assert list(frame.chat_list.GetStrings()) == ["You: The question", "Claude: Result.",
                                                  "You: Last words"]
    assert frame.chat_list.GetSelection() == 1
    frame.on_settings()
    assert frame.chat_list.GetString(1) == "Claude: Result. Passed."
    assert frame.chat_list.GetSelection() == 1 and rewritten == []
    assert len(ours()) == 4 and not any(main for _text, main in ours())


def test_settings_keeps_your_row_when_two_messages_share_a_key(frame, env, monkeypatch):
    """#799: text either side of a tool call is one reply's, with one key."""
    from thechatplace.ui import main_frame
    _load_code(frame, env)
    frame._chat_timer.Stop()
    for row, text in ((1, "One."), (2, "Two.")):
        frame._chat_messages[row] = dataclasses.replace(
            frame._chat_messages[row], key="shared", text=text)
    frame._rebuild_chat_list()
    frame.chat_list.SetSelection(2)

    class Picks(main_frame.SettingsDialog):
        def ShowModal(self):
            self.whole_in_list.SetValue(not self.whole_in_list.GetValue())
            return wx.ID_OK
    monkeypatch.setattr(main_frame, "SettingsDialog", Picks)
    frame.on_settings()
    assert not frame.speech.full_messages_in_list
    assert frame.chat_list.GetSelection() == 2
    frame.on_settings()
    assert frame.chat_list.GetSelection() == 2


def test_a_read_fills_a_dict_of_its_own(frame, env, monkeypatch):
    """#799: a real read, stopped with its words worked out and not yet handed
    over. The list's own dict mustn't have them, nor lose them when it's
    refilled meanwhile; they arrive with the read, worked out once."""
    from thechatplace.ui import main_frame
    path = add_transcript(env, "C:\\G\\Repo", "cli-a", [
        user_text("q"), assistant_block(text_block("First"), "m1")])
    select(frame, "Quiet one")
    frame.on_open_session()
    assert pump(lambda: frame._chat_loaded and not frame._reader_busy)
    frame._chat_timer.Stop()
    worked = _words_by_thread(monkeypatch)
    ready, release, real = threading.Event(), threading.Event(), main_frame.prepare_words

    def prepare(messages, words):
        real(messages, words)
        ready.set()
        assert release.wait(20)
    monkeypatch.setattr(main_frame, "prepare_words", prepare)
    with open(path, "a", encoding="utf-8") as handle:
        handle.write("\n".join(lines(assistant_block(text_block("Brand new"), "m2"))) + "\n")
    frame._refresh_chat()
    try:
        assert ready.wait(20)
        listed = frame._message_rows.known

        def has_it(known):
            return any("Brand new" in key for key in known)
        assert not has_it(listed)
        frame._rebuild_chat_list()
        assert not has_it(frame._message_rows.known) and frame.chat_list.GetCount() == 2
    finally:
        release.set()
    assert pump(lambda: frame.chat_list.GetCount() == 3)
    assert frame.chat_list.GetString(2) == "Claude: Brand new."
    assert has_it(frame._message_rows.known) and not has_it(listed)
    assert [main for text, main in worked if text == "Brand new"] == [False]


def test_words_worked_out_as_the_list_changes_arent_lost(frame, env, monkeypatch):
    """#799: the read has a dict of its own, as filling the list makes a new one."""
    from thechatplace.transcript import ASSISTANT, ChatMessage
    from thechatplace.ui.message_rows import prepare_words
    _load_code(frame, env)
    worked = _words_by_thread(monkeypatch)
    new = ChatMessage(ASSISTANT, "Brand new", key="new")
    words = dict(frame._message_rows.known)
    frame._rebuild_chat_list()  # while the read is still going
    prepare_words([new], words)
    frame._apply_chat(frame._open_generation, True, [*frame._chat_messages, new], 0, None,
                      words=words)
    assert frame.chat_list.GetString(3) == "Claude: Brand new."
    assert [text for text, _main in worked].count("Brand new") == 1


def test_a_very_long_message_is_cut_in_its_row_and_whole_in_its_name(frame, env):
    """#799: Windows draws a very long row as a blank one."""
    from thechatplace.ui.message_rows import ROW_LIMIT, shown_text
    add_transcript(env, "C:\\G\\Repo", "cli-a", [
        user_text("q"), assistant_block(text_block("word " * 15_000 + "end"), "m1")])
    select(frame, "Quiet one")
    frame.on_open_session()
    assert pump(lambda: frame._chat_loaded and frame.chat_list.GetCount() == 2)
    row, name = frame.chat_list.GetString(1), frame._message_item_text(1)
    assert len(row) <= ROW_LIMIT and row.endswith("word…") and name.endswith("word end.")
    assert name.startswith(row[:-1])
    # As Windows counts them: an emoji is two.
    emoji = shown_text("\U0001F600" * 40_000)
    assert len(emoji.encode("utf-16-le")) // 2 <= ROW_LIMIT and emoji.endswith("\U0001F600…")
    assert shown_text("a" * ROW_LIMIT) == "a" * ROW_LIMIT
    # The same row again isn't a change: nothing is rewritten.
    written = []
    frame.chat_list.SetString = lambda *args: written.append(args)
    frame._rebuild_chat_list()
    del frame.chat_list.SetString
    assert written == []


def test_a_tool_rows_command_is_exactly_as_it_was_run(frame, env):
    """#799: a stop after it, and no star in it, as if that's what was run."""
    add_transcript(env, "C:\\G\\Repo", "cli-a", [
        user_text("q"), assistant_block(tool_use_block("Bash", {"command": "pytest -q *.py"}, "t1"), "m1"),
        assistant_block(text_block("Passed"), "m2")])
    select(frame, "Quiet one")
    frame.on_open_session()
    assert pump(lambda: frame._chat_loaded and frame.chat_list.GetCount() == 2)
    frame._set_activity(True)
    rows = list(frame.chat_list.GetStrings())
    assert rows[1:] == ["Tool: Bash: pytest -q *.py", "Claude: Passed."]
    assert frame._message_item_text(1) == rows[1]


def test_code_blocks_are_described_listed_and_copied(frame, env, monkeypatch):
    _load_code(frame, env)
    assert frame._message_item_text(1) == ("Claude: Two ways. Code block, Python, 1 line. or. "
                                           "Code block, Bash, 2 lines. Done.")
    frame.chat_list.SetSelection(1)
    frame.copy_last_code_block()  # Ctrl+Shift+C: the last block
    assert env["copied"][-1] == "echo hi\necho there"
    assert env["feedback"][-1] == "Copied: Code block, Bash, 2 lines."
    # Ctrl+Shift+B: Tools, Lists on its Code Blocks tab, for this message (#279).
    seen = _lists_dialog(frame, monkeypatch, lambda page: page.copy_selected())
    frame.on_code_blocks()
    assert (seen["category"], seen["scope"]) == ("code", "message")
    assert seen["rows"] == ["Python, 1 line: print(1)", "Bash, 2 lines: echo hi"]
    assert seen["detail"] == "print(1)"
    assert env["copied"][-1] == "print(1)"
    assert env["feedback"][-1] == "Copied Code block, Python, 1 line."
    menu = frame._message_menu()
    labels = {item.GetItemLabelText(): item.IsEnabled() for item in menu.GetMenuItems()}
    assert labels["Code Blocks..."] and labels["Copy Last Code Block"]
    menu.Destroy()


def test_messages_without_code_say_so(frame, env, monkeypatch):
    _load_code(frame, env)
    frame.chat_list.SetSelection(2)  # "Thanks"
    frame.copy_last_code_block()
    assert env["feedback"][-1] == "This message has no code blocks."
    # The list always opens (#279), saying there's nothing in this message.
    seen = _lists_dialog(frame, monkeypatch, lambda page: None)
    frame.on_code_blocks()
    assert seen["rows"] == ["No code blocks in this message."]
    menu = frame._message_menu()
    labels = {item.GetItemLabelText(): item.IsEnabled() for item in menu.GetMenuItems()}
    assert labels["Code Blocks..."] and not labels["Copy Last Code Block"]
    menu.Destroy()


def test_ctrl_c_copies_the_message_and_ctrl_shift_c_its_code(frame, env, monkeypatch):
    _load_code(frame, env)
    frame.chat_list.SetSelection(1)
    monkeypatch.setattr(wx.Window, "FindFocus", staticmethod(lambda: frame.chat_list))
    for shift, expected in ((False, "Claude:\nTwo ways:"), (True, "echo hi\necho there")):
        event = wx.KeyEvent(wx.wxEVT_CHAR_HOOK)
        event.SetKeyCode(ord("C"))
        event.SetControlDown(True)
        event.SetShiftDown(shift)
        frame._on_char_hook(event)
        assert env["copied"][-1].startswith(expected)


@windows_paths
def test_changed_files_view_and_turn_end_summary(frame, env, monkeypatch):
    patch = [{"oldStart": 3, "oldLines": 1, "newStart": 3, "newLines": 2,
              "lines": ["-old", "+new", "+more"]}]
    path = add_transcript(env, "C:\\G\\Repo", "cli-a", [
        user_text("Fix it"),
        assistant_block(tool_use_block("Edit", {"file_path": "C:\\G\\Repo\\src\\a.py"}, "t1"),
                        "m1"),
        tool_result("t1", "Updated.", toolUseResult={"filePath": "C:\\G\\Repo\\src\\a.py",
                                                     "structuredPatch": patch}),
        assistant_block(text_block("Fixed."), "m2")])
    select(frame, "Quiet one")
    frame.on_open_session()
    assert pump(lambda: frame._chat_loaded)
    shown = []

    def act(page):
        shown.append((page.owner.scope, list(page.list.GetStrings()), page.detail.GetValue()))
    _lists_dialog(frame, monkeypatch, act)
    frame.on_changes()
    assert shown[0][0] == "message"  # your latest message
    assert shown[0][1] == ["a.py, 2 lines added, 1 removed, in src"]
    assert "Removed: old\nAdded: new\nAdded: more" in shown[0][2]
    # Changes there when the session loaded are old news; a turn's new ones
    # are said after its reply, without cutting it off.
    frame._changes_due = True
    frame._refresh_chat()
    pump(lambda: not frame._changes_due)
    assert not any("Changed" in t for t in env["spoken"] + env["feedback"])
    with open(path, "a", encoding="utf-8") as handle:
        handle.write(json.dumps(user_text("And the docs")) + "\n")
        handle.write(json.dumps(assistant_block(tool_use_block(
            "Write", {"file_path": "C:\\G\\Repo\\README.md", "content": "Hi\n"}, "t2"),
            "m3")) + "\n")
        handle.write(json.dumps(tool_result("t2", "Created.", toolUseResult={
            "type": "create", "filePath": "C:\\G\\Repo\\README.md", "content": "Hi\n",
            "structuredPatch": []})) + "\n")
        handle.write(json.dumps(assistant_block(text_block("All done."), "m4")) + "\n")
    frame._changes_due = True
    frame._refresh_chat()
    assert pump(lambda: any("Changed 1 file" in t for t in env["feedback"]))
    assert env["spoken"][-1] == "Quiet one replied. All done."
    assert env["feedback"][-1] == (key_name("Quiet one: Changed 1 file: README.md, created, 1 line. "
                                   "Ctrl+Shift+D shows the changes."))
    assert not frame._changes_due
    # Another turn with no changes (a background task's, say): nothing again.
    count = len(env["feedback"])
    with open(path, "a", encoding="utf-8") as handle:
        handle.write(json.dumps(assistant_block(text_block("Task finished."), "m5")) + "\n")
    frame._changes_due = True
    frame._refresh_chat()
    pump(lambda: not frame._changes_due)
    assert not any("Changed" in t for t in env["feedback"][count:])
    # A new message with no changes yet: the view starts on the whole session.
    with open(path, "a", encoding="utf-8") as handle:
        handle.write(json.dumps(user_text("Thanks")) + "\n")
    frame._refresh_chat()
    assert pump(lambda: frame._chat_turns == 3)
    # With an older message selected, its turn's files (#279)...
    frame.chat_list.SetSelection(1)
    frame.on_changes()
    assert shown[-1][0] == "message" and len(shown[-1][1]) == 1
    # ...and with the newest selected, whose turn changed nothing, the whole chat.
    frame.chat_list.SetSelection(frame.chat_list.GetCount() - 1)
    frame.on_changes()
    assert shown[-1][0] == "chat" and len(shown[-1][1]) == 2
    # A summary due for a session that's no longer loaded isn't said.
    frame._say_changes(frame._open_generation - 1)
    assert frame._changes_due is False


@windows_paths
def test_changed_files_mark_lines_as_settings_say(frame, env, monkeypatch):
    """#174: Settings chooses how Changed Files marks each line, and the
    list's text, which is what's copied, follows it."""
    from thechatplace.ui.dialogs import SettingsDialog
    patch = [{"oldStart": 3, "oldLines": 2, "newStart": 3, "newLines": 2,
              "lines": [" keep", "-old", "+new"]}]
    add_transcript(env, "C:\\G\\Repo", "cli-a", [
        user_text("Fix it"),
        assistant_block(tool_use_block("Edit", {"file_path": "C:\\G\\Repo\\a.py"}, "t1"),
                        "m1"),
        tool_result("t1", "Updated.", toolUseResult={"filePath": "C:\\G\\Repo\\a.py",
                                                     "structuredPatch": patch}),
        assistant_block(text_block("Fixed."), "m2")])
    select(frame, "Quiet one")
    frame.on_open_session()
    assert pump(lambda: frame._chat_loaded)
    details = []
    _lists_dialog(frame, monkeypatch, lambda page: details.append(page.detail.GetValue()))
    frame.on_changes()
    assert details[-1].endswith("Unchanged: keep\nRemoved: old\nAdded: new")
    for style, expected in [("short", "Same keep\nDel old\nAdd new"),
                            ("symbols", "= keep\n- old\n+ new"),
                            ("changed", "= keep\n!- old\n!+ new")]:
        frame.speech.change_marks = style
        frame.on_changes()
        assert details[-1].endswith(expected), style
    # The Settings choice: moving onto symbols from words says the punctuation
    # note once, as it's chosen; between the two symbol styles, not again.
    said = []
    dialog = SettingsDialog(frame, speech.SpeechSettings(), speech.default_options(),
                            say=said.append)
    try:
        assert dialog.marks_choice.GetSelection() == 0
        assert dialog.marks_choice.GetName() == "Mark changed lines with"
        for index, count in [(1, 0), (2, 1), (3, 1), (0, 1), (3, 2)]:
            dialog.marks_choice.SetSelection(index)
            event = wx.CommandEvent(wx.wxEVT_CHOICE, dialog.marks_choice.GetId())
            event.SetInt(index)
            dialog.marks_choice.GetEventHandler().ProcessEvent(event)
            assert len(said) == count, index
        assert said[0] == ("Symbols are spoken only if your screen reader's punctuation "
                           "level reads them.")
    finally:
        dialog.Destroy()
    # Opened on a symbol style: nothing said until it's moved off and back.
    said.clear()
    dialog = SettingsDialog(frame, speech.SpeechSettings(change_marks="changed"),
                            speech.default_options(), say=said.append)
    try:
        assert dialog.marks_choice.GetSelection() == 3
        dialog.marks_choice.SetSelection(2)
        dialog.marks_choice.GetEventHandler().ProcessEvent(
            wx.CommandEvent(wx.wxEVT_CHOICE, dialog.marks_choice.GetId()))
        assert said == []
    finally:
        dialog.Destroy()


def test_settings_ok_saves_how_changed_lines_are_marked(frame, env, monkeypatch):
    from thechatplace.ui import main_frame

    class Picks(main_frame.SettingsDialog):
        def ShowModal(self):
            self.marks_choice.SetSelection(3)
            return wx.ID_OK
    monkeypatch.setattr(main_frame, "SettingsDialog", Picks)
    frame.on_settings()
    assert frame.speech.change_marks == "changed"
    assert speech.SpeechSettings.load().change_marks == "changed"


def test_change_marks_setting_round_trips(tmp_path):
    path = tmp_path / "s.json"
    assert speech.SpeechSettings.load(path).change_marks == "words"
    speech.SpeechSettings(change_marks="changed").save(path)
    assert speech.SpeechSettings.load(path).change_marks == "changed"
    # A style this version doesn't know (or junk) reads as the default.
    for junk in ('"emoji"', "3", "null", '["words"]'):
        path.write_text('{"change_marks": %s}' % junk, encoding="utf-8")
        assert speech.SpeechSettings.load(path).change_marks == "words"


def test_changed_files_with_nothing_changed(frame, env, monkeypatch):
    add_transcript(env, "C:\\G\\Repo", "cli-a", [user_text("Hi"),
                                                 assistant_block(text_block("Hello."), "m1")])
    select(frame, "Quiet one")
    frame.on_open_session()
    assert pump(lambda: frame._chat_loaded)
    seen = _lists_dialog(frame, monkeypatch, lambda page: None)
    frame.on_changes()
    # The list always opens (#279), on the whole chat, saying there's nothing.
    assert (seen["category"], seen["scope"]) == ("files", "chat")
    assert seen["rows"] == ["No files in this chat."]


def test_notifications_when_another_window_is_active(frame, env, monkeypatch):
    select(frame, "Hub probe")
    frame.on_open_session()
    monkeypatch.setattr(frame, "_app_is_active", lambda: False)
    frame._runners["own-1"] = FakeRunner([], "", "", None)
    frame._denials["own-1"] = []
    frame._on_turn_event({"id": "own-1"}, "Hub probe", TurnEvent("finished", text="All done."))
    assert env["notified"][-1] == ("Hub probe finished", "All done.", "own:own-1")
    # Only when it needs you: a finished turn says nothing, a failure does.
    frame.speech.notifications = speech.NOTIFY_NEEDS_YOU
    frame._runners["own-1"] = FakeRunner([], "", "", None)
    frame._on_turn_event({"id": "own-1"}, "Hub probe", TurnEvent("finished", text="Again."))
    assert len(env["notified"]) == 1
    frame._runners["own-1"] = FakeRunner([], "", "", None)
    frame._on_turn_event({"id": "own-1"}, "Hub probe",
                         TurnEvent("failed", text="Stopped.", is_error=True))
    assert env["notified"][-1][0] == "Hub probe: the turn failed"
    # Off, or while The Chat Place is the active window: nothing.
    count = len(env["notified"])
    frame.speech.notifications = speech.NOTIFY_OFF
    frame._runners["own-1"] = FakeRunner([], "", "", None)
    frame._on_turn_event({"id": "own-1"}, "Hub probe",
                         TurnEvent("failed", text="Stopped.", is_error=True))
    frame.speech.notifications = speech.NOTIFY_ALL
    monkeypatch.setattr(frame, "_app_is_active", lambda: True)
    frame._runners["own-1"] = FakeRunner([], "", "", None)
    frame._on_turn_event({"id": "own-1"}, "Hub probe", TurnEvent("finished", text="Here."))
    assert len(env["notified"]) == count


def test_choosing_a_notification_loads_its_session(frame, env):
    select(frame, "Quiet one")
    frame.on_open_session()
    hub_key = next(s.key for s in frame._snapshot.sessions if s.title == "Hub probe")
    frame._go_to_session(hub_key)
    assert frame._open is not None and frame._open.key == hub_key
    # The app becomes active, not just its window, so VO+M finds its menus.
    assert env["activated"] == [True]
    frame._go_to_session("gone")  # forgotten since: just comes forward
    assert frame._open.key == hub_key


def test_notification_setting_is_saved_and_checked(tmp_path):
    path = tmp_path / "speech.json"
    path.write_text(json.dumps({"notifications": "needs_you"}), encoding="utf-8")
    assert speech.SpeechSettings.load(path).notifications == speech.NOTIFY_NEEDS_YOU
    path.write_text(json.dumps({"notifications": "loud"}), encoding="utf-8")
    assert speech.SpeechSettings.load(path).notifications == speech.NOTIFY_ALL


def test_notifications_for_permissions_desktop_sessions_and_stops(frame, env, monkeypatch):
    import dataclasses
    monkeypatch.setattr(frame, "_app_is_active", lambda: False)
    _waiting_turn(frame, _request("r1"), _request("r2"))
    # One notification for the first request; the second waits behind it.
    assert env["notified"] == [("Hub probe needs you",
                                key_name("Claude wants to run git push. Ctrl+Shift+A answers."),
                                "own:own-1")]
    # Stopping it yourself isn't news.
    runner = frame._runners["own-1"]
    runner.cancelled = True
    frame._on_turn_event({"id": "own-1"}, "Hub probe",
                         TurnEvent("failed", text="Stopped.", is_error=True))
    assert len(env["notified"]) == 1
    # A desktop session that starts needing you, and the loaded one finishing.
    quiet = next(s for s in frame._snapshot.sessions if s.title == "Quiet one")
    needs = dataclasses.replace(quiet, state=NEEDS_YOU, detail="Pick a name")
    frame._apply_snapshot(frame._snapshot, [needs], {}, False)
    assert env["notified"][-1] == ("Quiet one needs you", "Pick a name", quiet.key)
    idle = dataclasses.replace(quiet, state="idle")
    frame._apply_snapshot(frame._snapshot, [idle], {}, False)
    assert len(env["notified"]) == 2  # not loaded: its finishing isn't notified
    select(frame, "Quiet one")
    frame.on_open_session()
    frame._apply_snapshot(frame._snapshot, [idle], {quiet.key: "Done it."}, False)
    assert env["notified"][-1] == ("Quiet one finished", "Done it.", quiet.key)


def test_choosing_a_notification_with_a_dialog_open_leaves_the_session(frame, env, monkeypatch):
    select(frame, "Quiet one")
    frame.on_open_session()
    loaded = frame._open.key
    hub_key = next(s.key for s in frame._snapshot.sessions if s.title == "Hub probe")

    class Modal:
        raised = False

        def IsModal(self):
            return True

        def IsEnabled(self):
            return True

        def Raise(self):
            Modal.raised = True
    monkeypatch.setattr(wx, "GetTopLevelWindows", lambda: [frame, Modal()])
    monkeypatch.setattr(wx, "Dialog", Modal)
    frame._go_to_session(hub_key)
    assert Modal.raised and frame._open.key == loaded
    frame._go_to_session(None)  # the icon itself: just come forward
    assert frame._open.key == loaded


def test_settings_keep_the_notification_choice(frame, env):
    from thechatplace.ui.dialogs import SettingsDialog
    frame.speech.notifications = speech.NOTIFY_NEEDS_YOU
    dialog = SettingsDialog(frame, frame.speech, speech.default_options())
    try:
        assert dialog.notify_choice.GetSelection() == 1
        dialog.notify_choice.SetSelection(2)
        assert dialog.get_settings().notifications == speech.NOTIFY_OFF
    finally:
        dialog.Destroy()


def test_a_different_model_is_said_once(frame, env):
    select(frame, "Hub probe")
    frame.on_open_session()
    frame.store.update("own-1", model="opus")
    frame._runners["own-1"] = FakeRunner([], "", "", None)
    started = TurnEvent("started", session_id="own-1", data={"model": "claude-sonnet-5-5"})
    frame._on_turn_event({"id": "own-1"}, "Hub probe", started)
    assert env["spoken"][-1] == ("Hub probe is using Sonnet 5.5 instead of Opus, the model "
                                 "this session chose.")
    count = len(env["spoken"])
    frame._on_turn_event({"id": "own-1"}, "Hub probe", started)
    assert len(env["spoken"]) == count  # once
    frame._on_turn_event({"id": "own-1"}, "Hub probe", TurnEvent(
        "started", session_id="own-1", data={"model": "claude-opus-5-5"}))
    assert len(env["spoken"]) == count  # the chosen one: nothing to say
    # No model chosen: nothing to compare (a Fable default never gets here,
    # its turn is stopped first, #58).
    frame.store.update("own-1", model="")
    count = len(env["spoken"])
    frame._on_turn_event({"id": "own-1"}, "Hub probe", TurnEvent(
        "started", session_id="own-1", data={"model": "claude-opus-5-5"}))
    assert len(env["spoken"]) == count
    # A turn for a session no longer in the store: nothing.
    count = len(env["spoken"])
    frame._check_model("gone", "Gone", "claude-fable-5-1")
    assert len(env["spoken"]) == count


def test_enter_presses_a_status_bar_button(frame, monkeypatch):
    pressed = []
    monkeypatch.setattr(frame, "check_for_updates", lambda manual=True: pressed.append(manual))
    frame.status_parts.set("update", "Update available: 0.2.0")
    button = frame.status_parts.get("update")
    event = wx.KeyEvent(wx.wxEVT_KEY_DOWN)
    event.SetKeyCode(wx.WXK_RETURN)
    button._on_key(event)
    assert pressed == [True]


def test_a_part_you_are_reading_waits_for_you(frame, monkeypatch):
    frame._status("First.")
    monkeypatch.setattr(wx.Window, "FindFocus", staticmethod(lambda: frame.status_text))
    frame._status("Second.")
    assert frame.status_text.GetLabel() == "First."  # not read out under you
    assert status_field(frame.GetStatusBar(), 0) == "Second."  # the read key has it
    frame.status_text._on_focus_change(wx.FocusEvent(wx.wxEVT_KILL_FOCUS))
    assert frame.status_text.GetLabel() == "Second."  # caught up on leaving


def test_empty_parts_and_the_update_button_going_away(frame, env):
    from thechatplace.updater import AVAILABLE, CheckResult, CURRENT
    bar = frame.GetStatusBar()
    assert status_field(bar, 1) == "No session loaded"
    frame.updates = FakeUpdates(CheckResult(AVAILABLE, "0.1.0", "0.2.0"))
    run_check(frame, manual=False)
    assert frame.status_parts.get("update").IsShown()
    frame.updates = FakeUpdates(CheckResult(CURRENT, "0.2.0", "0.2.0"))
    run_check(frame, manual=False)
    assert not frame.status_parts.get("update").IsShown()
    assert bar.GetFieldsCount() == len(frame.status_parts.shown())


def test_queued_messages_are_in_the_list_to_edit_or_remove(frame, env, fake_runner, monkeypatch):
    frame.speech.full_messages_in_list = False  # rows are first lines (#799)
    _start(frame, fake_runner)
    for text in ("second", "third"):
        frame.reply_text.SetValue(text)
        frame.on_send()
    rows = list(frame.chat_list.GetStrings())
    assert rows[-2:] == ["Queued: second", "Queued: third"]
    sounds = []
    monkeypatch.setattr(frame, "_sound", lambda event, *a, **k: sounds.append(event))
    # Delete on a queued row removes it, with its own sound (Withdraw, dev-notes/sound-design.md).
    frame.chat_list.SetSelection(len(rows) - 2)
    monkeypatch.setattr(wx.Window, "FindFocus", staticmethod(lambda: frame.chat_list))
    event = wx.KeyEvent(wx.wxEVT_CHAR_HOOK)
    event.SetKeyCode(wx.WXK_DELETE)
    frame._on_char_hook(event)
    assert frame._queued == {"own-1": ["third"]}
    assert list(frame.chat_list.GetStrings())[-1] == "Queued: third"
    assert env["feedback"][-1] == "Queued message removed. 1 still queued."
    assert sounds == ["queued_deleted"]
    # The context menu offers Edit and Remove for a queued row.
    frame.chat_list.SetSelection(frame.chat_list.GetCount() - 1)
    menu = frame._message_menu()
    labels = [item.GetItemLabelText() for item in menu.GetMenuItems()]
    assert "Edit Queued Message" in labels and "Remove Queued Message" in labels
    menu.Destroy()
    # Edit takes it back into the reply box, ahead of anything typed.
    frame.reply_text.SetValue("draft")
    frame.edit_queued()
    assert frame._queued == {}
    assert frame.reply_text.GetValue() == "third\n\ndraft"
    assert not any(r.startswith("Queued:") for r in frame.chat_list.GetStrings())
    assert sounds == ["queued_deleted"]  # editing takes it back to change, not to delete
    # Delete on an ordinary message does nothing to it.
    frame.chat_list.SetSelection(0)
    count = frame.chat_list.GetCount()
    frame._on_char_hook(event)
    assert frame.chat_list.GetCount() == count


def test_queued_rows_go_when_the_turn_fails_and_find_still_works(frame, env, fake_runner):
    _start(frame, fake_runner)
    frame.reply_text.SetValue("second")
    frame.on_send()
    frame._on_turn_event({"id": "own-1"}, "Hub probe",
                         TurnEvent("failed", text="Broke.", is_error=True))
    assert not any(r.startswith("Queued:") for r in frame.chat_list.GetStrings())
    assert frame._chat_keys == [m.key for m in frame._visible_messages()]


def test_queued_before_the_transcript_exists_is_not_acted_on(frame, env, fake_runner):
    _start(frame, fake_runner)  # no transcript yet: "Claude is starting"
    frame.reply_text.SetValue("second")
    frame.on_send()
    frame._chat_loaded = False  # the next tick: still no transcript
    frame._show_missing_transcript(frame._open)
    frame.chat_list.SetSelection(0)
    assert frame._selected_message() is None
    frame.remove_queued()
    assert frame._queued == {"own-1": ["second"]}


def test_new_messages_go_in_above_the_queue_without_rewriting_the_list(
        frame, env, fake_runner, monkeypatch):
    frame.speech.full_messages_in_list = False  # rows are first lines (#799)
    path = add_transcript(env, "C:\\G\\Scratch", "own-1", [user_text("first")])
    _start(frame, fake_runner)
    frame._refresh_chat()
    assert pump(lambda: frame.chat_list.GetCount() >= 1 and frame._chat_loaded)
    frame.reply_text.SetValue("second")
    frame.on_send()
    frame.chat_list.SetSelection(0)
    sets = []
    monkeypatch.setattr(frame.chat_list, "Set", lambda lines: sets.append(lines))
    with open(path, "a", encoding="utf-8") as handle:
        handle.write(json.dumps(assistant_block(text_block("Working on it."), "m1")) + "\n")
    frame._refresh_chat()
    assert pump(lambda: "Claude: Working on it." in frame.chat_list.GetStrings())
    assert sets == []
    rows = list(frame.chat_list.GetStrings())
    assert rows[-2:] == ["Claude: Working on it.", "Queued: second"]
    assert frame.chat_list.GetSelection() == 0


def test_export_leaves_out_queued_messages(frame, env, fake_runner):
    _start(frame, fake_runner)
    frame.reply_text.SetValue("second")
    frame.on_send()
    frame._chat_loaded = True
    messages, _path = frame._export_source(frame._open)
    assert all(m.kind != "queued" for m in messages)


def test_the_desktop_apps_groups_show_in_the_list_and_views(frame, env, monkeypatch):
    quiet = next(s for s in frame._snapshot.sessions if s.title == "Quiet one")
    prefs = {"preferences": {"epitaxyPrefs": {"dframe-group-scopes": {"a/o": {
        "groups": [{"id": "cg-1", "name": "IDT"}],
        "assignments": {f"code:{quiet.key}": "cg-1"}}}}}}
    (env["desktop"] / "a" / "o").mkdir(parents=True, exist_ok=True)
    config = env["desktop"].parent / "claude_desktop_config.json"
    config.write_text(json.dumps(prefs), encoding="utf-8")
    frame.refresh_sessions(force=True)
    assert pump(lambda: "IDT" in frame._group_names())
    row = next(r for r in frame.session_list.GetStrings() if r.startswith("Quiet one"))
    assert "group IDT" in row
    show_view(frame, "group:IDT")
    settle(frame)
    assert [r.split(",")[0] for r in frame.session_list.GetStrings()] == ["Quiet one"]
    # Removing is for the desktop app; adding a Chat Place session joins it.
    select(frame, "Quiet one")
    monkeypatch.setattr(wx.Window, "FindFocus", staticmethod(lambda: frame.session_list))
    frame.on_remove_from_group()
    assert env["feedback"][-1] == ("Quiet one is in the desktop app's group IDT; change that "
                                   "in the desktop app.")
    show_view(frame, "all")
    settle(frame)
    select(frame, "Hub probe")
    monkeypatch.setattr(frame, "_choose", lambda title, prompt, choices, **_: choices.index("IDT"))
    frame.on_add_to_group()
    assert env["feedback"][-1] == "Added Hub probe to IDT."
    show_view(frame, "group:IDT")
    settle(frame)
    assert sorted(r.split(",")[0] for r in frame.session_list.GetStrings()) == [
        "Hub probe", "Quiet one"]

    # Already in it (the desktop app's group): said, nothing made.
    select(frame, "Quiet one")
    monkeypatch.setattr(frame, "_choose", lambda title, prompt, choices, **_: next(
        i for i, c in enumerate(choices) if c.startswith("IDT")))
    frame.on_add_to_group()
    assert env["feedback"][-1] == "Quiet one is already in IDT."


def test_a_bad_read_of_the_desktop_apps_groups_keeps_your_view(frame, env):
    quiet = next(s for s in frame._snapshot.sessions if s.title == "Quiet one")
    (env["desktop"] / "a" / "o").mkdir(parents=True, exist_ok=True)
    config = env["desktop"].parent / "claude_desktop_config.json"
    config.write_text(json.dumps({"preferences": {"epitaxyPrefs": {"dframe-group-scopes": {
        "a/o": {"groups": [{"id": "cg-1", "name": "IDT"}],
                "assignments": {f"code:{quiet.key}": "cg-1"}}}}}}), encoding="utf-8")
    frame.refresh_sessions(force=True)
    assert pump(lambda: "IDT" in frame._snapshot.desktop_groups.names)
    show_view(frame, "group:IDT")
    config.write_text('{"preferences": {"epit', encoding="utf-8")  # mid-rewrite
    frame.refresh_sessions(force=True)
    settle(frame)
    only_idt = frame._current_filter()
    assert "IDT" in frame._snapshot.desktop_groups.names  # the last good read kept
    assert frame._current_filter() == only_idt  # a bad read changes nothing
    assert [r.split(",")[0] for r in frame.session_list.GetStrings()] == ["Quiet one"]
    # Gone from a later read (deleted, or missing for a moment): the filter
    # stays as you set it between refreshes, so a group back at the next read
    # is as it was (#548 review). It's only checked at start-up and after
    # Manage Groups; the empty list says how to widen it meanwhile.
    config.write_text(json.dumps({"preferences": {"epitaxyPrefs": {"dframe-group-scopes": {
        "a/o": {"groups": [], "assignments": {}}}}}}), encoding="utf-8")
    frame.refresh_sessions(force=True)
    settle(frame)
    assert frame._current_filter() == only_idt
    # Quiet one, out of IDT now, is no longer what the filter lets through (its
    # row may stay while you're on it, as any leaving the list does).
    assert not frame._in_current_view(list(frame._snapshot.sessions))


def test_sign_in_is_checked_and_offered(frame, env, monkeypatch):
    from thechatplace import signin
    from thechatplace.ui import main_frame
    shown = []
    monkeypatch.setattr(wx, "MessageBox", lambda text, title, style, parent=None: (
        shown.append((text, style)), wx.YES)[1])
    frame._on_sign_in_result(signin.SignIn(True, True, "claude.ai", plan="max", email="k@example.com"),
                             manual=True)
    assert shown[-1][0] == "Claude Code is signed in to your Claude Max plan as k@example.com."
    started = []
    monkeypatch.setattr(signin, "login_command", lambda: ["claude", "auth", "login"])

    class Process:
        def wait(self):
            return 0
    monkeypatch.setattr(main_frame.platform_paths, "run_in_terminal",
                        lambda command, *a, **k: started.append((command, k)) or Process())
    frame._on_sign_in_result(signin.SignIn(True, signed_in=False), manual=True)
    assert shown[-1][0].startswith("Claude Code isn't signed in.")
    assert started[0][0] == ["claude", "auth", "login"]
    assert "ANTHROPIC_API_KEY" not in started[0][1]["env"]
    # At start-up only a problem is said, and without cutting off the list.
    frame._sign_in_asked = False
    count = len(env["feedback"])
    frame._on_sign_in_result(signin.SignIn(True, True, "claude.ai", plan="max"), manual=False)
    frame._on_sign_in_result(signin.SignIn(False, problem="no answer"), manual=False)
    assert len(env["feedback"]) == count
    frame._on_sign_in_result(signin.SignIn(True, signed_in=False), manual=False)
    assert env["feedback"][-1].endswith(
        "To sign in, choose Tools, Sign In, Claude Code.")
    # Asked from the menu meanwhile: the start-up answer isn't said as well.
    frame._sign_in_asked = True
    count = len(env["feedback"])
    frame._on_sign_in_result(signin.SignIn(True, signed_in=False), manual=False)
    assert len(env["feedback"]) == count
    # The sign-in can't start: said.
    monkeypatch.setattr(signin, "login_command", lambda: None)
    frame._on_sign_in_result(signin.SignIn(True, signed_in=False), manual=True)
    assert shown[-1][0].startswith("Couldn't start the sign-in")


def test_codex_sign_in_is_checked_and_offered(frame, env, monkeypatch):
    from thechatplace import codex_signin
    from thechatplace.ui import main_frame
    shown = []
    monkeypatch.setattr(wx, "MessageBox", lambda text, title, style, parent=None: (
        shown.append((text, title, style)), wx.YES)[1])
    frame._on_codex_sign_in_result(codex_signin.SignIn(True, True, "ChatGPT"))
    assert shown[-1][0] == "Codex is signed in to ChatGPT."
    frame._on_codex_sign_in_result(
        codex_signin.SignIn(True, True, "ChatGPT", settings_problem=True))
    assert "settings use a different model provider" in shown[-1][0]
    assert shown[-1][2] & wx.ICON_WARNING

    started = []
    monkeypatch.setattr(codex_signin, "login_command", lambda: ["codex", "login"])

    class Process:
        def wait(self):
            return 0
    monkeypatch.setattr(main_frame.platform_paths, "run_in_terminal",
                        lambda command, *a, **k: started.append((command, k)) or Process())
    frame._on_codex_sign_in_result(codex_signin.SignIn(True))
    assert shown[-1][0].startswith("Codex isn't signed in.")
    assert started[0][0] == ["codex", "login"]
    assert "OPENAI_API_KEY" not in started[0][1]["env"]
    assert started[0][1]["clear"] == main_frame.platform_paths.CODEX_BILLING_VARS
    assert started[0][1]["clear_prefixes"] == ("OPENAI_", "AZURE_OPENAI_")
    assert started[0][1]["export"] == ("CODEX_HOME",)

    frame._on_codex_sign_in_result(codex_signin.SignIn(False, missing=True,
        problem="Codex isn't installed. Install the Codex app or CLI, then restart."))
    assert shown[-1][1] == "Codex Sign-in"
    assert "Install the Codex app or CLI" in shown[-1][0]


def test_copilot_sign_in_is_checked_and_offered(frame, env, monkeypatch):
    """Tools, Sign In, Copilot (#391), as Codex's: said when signed in, missing
    or unknown, and offered when not, with the app's own chats' environment."""
    from thechatplace import copilot_signin
    from thechatplace.ui import main_frame
    shown = []
    monkeypatch.setattr(wx, "MessageBox", lambda text, title, style, parent=None: (
        shown.append((text, title, style)), wx.YES)[1])
    frame._on_copilot_sign_in_result(copilot_signin.SignIn(
        True, True, "synthetic-user", "https://github.com"))
    assert shown[-1][:2] == ("Copilot CLI is signed in to github.com as synthetic-user.",
                             "Copilot Sign-in")
    assert shown[-1][2] & wx.ICON_INFORMATION

    started = []
    monkeypatch.setattr(copilot_signin, "login_command", lambda: ["copilot", "login"])
    monkeypatch.setenv("GH_TOKEN", "synthetic")

    class Process:
        def wait(self):
            return 0
    monkeypatch.setattr(main_frame.platform_paths, "run_in_terminal",
                        lambda command, *a, **k: started.append((command, k)) or Process())
    frame._on_copilot_sign_in_result(copilot_signin.SignIn(True))
    assert shown[-1][0].startswith("Copilot CLI isn't signed in.")
    assert "Sign in now?" in shown[-1][0]
    assert started[0][0] == ["copilot", "login"]
    assert "GH_TOKEN" not in started[0][1]["env"]
    assert started[0][1]["clear"] == main_frame.platform_paths.COPILOT_OVERRIDE_VARS
    assert started[0][1]["clear_prefixes"] == main_frame.platform_paths.COPILOT_OVERRIDE_PREFIXES
    assert started[0][1]["export"] == ("COPILOT_HOME", "GH_HOST")

    frame._on_copilot_sign_in_result(copilot_signin.SignIn(False, missing=True))
    assert shown[-1][0].startswith("Copilot CLI isn't installed.")
    assert shown[-1][2] & wx.ICON_WARNING
    frame._on_copilot_sign_in_result(copilot_signin.SignIn(False, problem="synthetic reason"))
    assert "synthetic reason" in shown[-1][0]
    assert len(started) == 1  # offered only when not signed in


def test_install_is_offered_when_claude_is_missing(frame, env, monkeypatch):
    """No claude The Chat Place can use: said at start-up, and Claude Code
    Sign-in offers to run its installer, then checks again."""
    from thechatplace import signin
    from thechatplace.ui import main_frame
    missing = signin.SignIn(False, missing=True,
                            problem="Claude Code isn't installed. The desktop app's isn't for "
                                    "other programs.",
                            install_help="To install it, run its native installer. In …")
    frame._sign_in_asked = False
    frame._on_sign_in_result(missing, manual=False)
    # Spoken short: the first sentence, without the commands.
    assert env["feedback"][-1] == ("Claude Code isn't installed. To install it, choose Tools, "
                                   "Sign In, Claude Code.")
    shown, answers = [], [wx.NO, wx.YES]
    monkeypatch.setattr(wx, "MessageBox", lambda text, title, style, parent=None: (
        shown.append(text), answers.pop(0))[1])
    installs, checks = [], []

    class Process:
        def wait(self):
            return 0
    monkeypatch.setattr(main_frame.platform_paths, "start_claude_install",
                        lambda **kwargs: installs.append(kwargs) or Process())
    monkeypatch.setattr(main_frame.wx, "CallAfter", lambda fn, *a, **k: checks.append(k))
    frame._on_sign_in_result(missing, manual=True)  # No: nothing runs
    assert shown[-1].startswith("Claude Code isn't installed.")
    assert "To install it, run its native installer." in shown[-1]
    assert "Install Claude Code now?" in shown[-1] and installs == []
    frame._on_sign_in_result(missing, manual=True)  # Yes
    assert len(installs) == 1 and "ANTHROPIC_API_KEY" not in installs[0]["env"]
    assert env["feedback"][-1].startswith("Installing Claude Code, in a new window.")
    for _ in range(100):
        if checks:
            break
        time.sleep(0.02)
    assert checks == [{"manual": True}]  # checked again once the window closed


def test_change_model_for_the_next_turns(frame, env, monkeypatch):
    select(frame, "Hub probe")
    frame.on_open_session()
    monkeypatch.setattr(wx.Window, "FindFocus", staticmethod(lambda: frame.chat_list))
    offered = []

    def choose(title, prompt, choices, selection=None, **_):
        offered.append((choices, selection, prompt))
        return [c.split(" (")[0] for c in choices].index("Sonnet")
    monkeypatch.setattr(frame, "_choose", choose)
    frame.on_change_model()
    assert frame.store.get("own-1").model == "sonnet"
    assert env["feedback"][-1] == "Hub probe now uses Sonnet, from its next turn."
    choices, selection, prompt = offered[0]
    assert "Sonnet" in choices and choices[selection].endswith("(now)")
    assert prompt == "Model for Hub probe:"  # the list marks the current one (now)
    # A desktop app session's model isn't The Chat Place's to change.
    select(frame, "Quiet one")
    frame.on_open_session()
    frame.on_change_model()
    assert env["feedback"][-1] == ("Quiet one is a desktop app session: its model is set "
                                   "in the desktop app.")


def test_a_turn_stopped_before_claude_answered_gives_the_message_back(frame, env, fake_runner):
    _start(frame, fake_runner, text="Fix the build")
    runner = fake_runner.instances[-1]
    runner.session_started = True  # init came, then the stop
    runner.stopped_before_answer = True
    frame._on_turn_event({"id": "own-1"}, "Hub probe", TurnEvent(
        "failed", text="Claude Code would have used Fable…", is_error=True))
    assert frame.reply_text.GetValue() == "Fix the build"


class _Questions:
    def questions(self):
        return [{"header": "One", "question": "First?", "options": [{"label": "Red"},
                                                                    {"label": "Blue"}]},
                {"header": "Two", "question": "Second?", "multiSelect": True,
                 "options": [{"label": "M"}]},
                {"header": "Three", "question": "Third?", "options": []},
                {"header": "Four", "question": "Fourth?", "options": [{"label": "S"}]}]


def _boxes_and_their_controls(parent, sizer):
    """Each group box (found through its sizer) with the controls that come
    after it among the window's children, up to the next box."""
    boxes = []

    def walk(s):
        for item in s.GetChildren():
            inner = item.GetSizer()
            if isinstance(inner, wx.StaticBoxSizer):
                boxes.append(inner.GetStaticBox())
            if inner is not None:
                walk(inner)
    walk(sizer)
    children = list(parent.GetChildren())
    # The id as well as the handle: on Linux a window that hasn't been shown
    # has no handle yet (0 for all of them).
    handles = [(c.GetHandle(), c.GetId()) for c in children]
    groups = []
    for box in boxes:
        start = handles.index((box.GetHandle(), box.GetId()))
        later = [handles.index((b.GetHandle(), b.GetId())) for b in boxes
                 if handles.index((b.GetHandle(), b.GetId())) > start]
        end = min(later) if later else len(handles)
        controls = [c for c in list(parent.GetChildren())[start + 1:end]
                    if isinstance(c, (wx.RadioButton, wx.CheckBox, wx.TextCtrl))]
        groups.append((box, controls))
    return groups


def test_each_question_is_a_group_box_its_options_follow(frame):
    from thechatplace.ui.dialogs import QuestionDialog
    dialog = QuestionDialog(frame, "Probe", _Questions())
    try:
        dialog.Layout()
        panel = dialog.questions_panel
        groups = _boxes_and_their_controls(panel, panel.GetSizer())
        assert [box.GetLabel() for box, _ in groups] == [
            "One: First?", "Two: Second?", "Three: Third?", "Four: Fourth?"]
        for box, controls in groups:
            # Siblings after the box, inside it: how screen readers find the label.
            assert controls and all(c.GetParent() is panel for c in controls)
            assert all(box.GetRect().Contains(c.GetRect()) for c in controls)
            radios = [c for c in controls if isinstance(c, wx.RadioButton)]
            if radios:  # one radio group per question
                assert radios[0].HasFlag(wx.RB_GROUP)
                assert not any(r.HasFlag(wx.RB_GROUP) for r in radios[1:])
        # Answers in two questions both stay chosen.
        first, fourth = groups[0][1][0], groups[3][1][0]
        first.SetValue(True)
        fourth.SetValue(True)
        assert first.GetValue() and fourth.GetValue()
    finally:
        dialog.Destroy()


def test_arrow_keys_move_through_a_question_s_options(frame):
    # #121: on a Mac the arrows did nothing in the answer dialog's radio group.
    from thechatplace.ui.dialogs import RADIO_ARROW_STEPS, QuestionDialog
    assert RADIO_ARROW_STEPS == {wx.WXK_UP: -1, wx.WXK_LEFT: -1, wx.WXK_DOWN: 1, wx.WXK_RIGHT: 1}
    dialog = QuestionDialog(frame, "Probe", _Questions())
    try:
        fired = []
        dialog.Bind(wx.EVT_RADIOBUTTON, lambda e: fired.append(e.GetEventObject()._hub_label))
        (_k1, first, _t1), (_k2, multi, _t2), _third, (_k4, fourth, _t4) = dialog._controls
        red, blue, other = first
        fourth[0].SetValue(True)
        assert dialog.move_in_radio_group(red, 1)
        assert blue.GetValue() and not red.GetValue()
        assert dialog.move_in_radio_group(blue, 1) and other.GetValue()
        assert dialog.move_in_radio_group(other, 1) and red.GetValue()  # wraps, as Windows does
        assert dialog.move_in_radio_group(red, -1) and other.GetValue()
        assert fired == ["Blue", "Other", "Red", "Other"]
        assert fourth[0].GetValue()  # another question's answer is untouched
        assert not dialog.move_in_radio_group(multi[0], 1)  # check boxes aren't a radio group
    finally:
        dialog.Destroy()


def test_only_plain_arrows_on_a_radio_are_taken(frame, monkeypatch):
    # #121's key hook keeps every other key, and arrows anywhere else, working.
    # Arrows are the Mac's only; Windows moves through a radio group itself.
    from thechatplace.ui.dialogs import QuestionDialog
    monkeypatch.setattr(wx, "Platform", "__WXMAC__")
    dialog = QuestionDialog(frame, "Probe", _Questions())
    try:
        (_k1, first, other_text), (_k2, multi, _t2), _third, _fourth = dialog._controls
        red, blue, _other = first
        red.SetValue(True)

        def press(focus, key, control=False):
            monkeypatch.setattr(wx.Window, "FindFocus", staticmethod(lambda: focus))
            event = wx.KeyEvent(wx.wxEVT_CHAR_HOOK)
            event.SetKeyCode(key)
            event.SetControlDown(control)
            dialog._on_char_hook(event)
            return event.GetSkipped()

        assert not press(red, wx.WXK_DOWN) and blue.GetValue()  # taken: moves the choice
        for focus, key, control in [(blue, wx.WXK_RETURN, False), (blue, wx.WXK_ESCAPE, False),
                                    (blue, wx.WXK_TAB, True), (blue, wx.WXK_DOWN, True),
                                    (other_text, wx.WXK_DOWN, False), (multi[0], wx.WXK_DOWN, False),
                                    (None, wx.WXK_DOWN, False)]:
            assert press(focus, key, control), (focus, key, control)
        assert blue.GetValue()  # none of those moved it
        monkeypatch.setattr(wx, "Platform", "__WXMSW__")
        assert press(red, wx.WXK_DOWN)  # Windows' own, as before
    finally:
        dialog.Destroy()


def test_tab_reaches_every_question_while_none_is_answered(frame, monkeypatch):
    """The options start with none chosen, and Windows' Tab goes only to a
    group's chosen option, so from the question's text (#415) Tab skipped
    every option and landed in the first question's answer box. The dialog
    keeps its own Tab order: each question once, on its chosen option, or its
    first while none is."""
    from thechatplace.ui.dialogs import QuestionDialog
    dialog = QuestionDialog(frame, "Probe", _Questions())
    try:
        (_k1, first, t1), (_k2, multi, t2), (_k3, third, t3), (_k4, fourth, t4) = dialog._controls
        red, blue, _other1 = first
        send, decline, later = dialog._buttons
        assert dialog.tab_stops() == [dialog.question_text, red, t1, *multi, t2, third[0], t3,
                                      fourth[0], t4, send, decline, later]
        press = _tab_presser(dialog, monkeypatch)
        assert press(dialog.question_text) is red  # the bug: this was the answer box
        assert press(red) is t1
        assert press(t1, shift=True) is red
        assert press(dialog.question_text, shift=True) is later  # wraps, as Windows does
        assert press(later) is dialog.question_text
        blue.SetValue(True)  # once chosen, the question's stop is its answer
        assert press(dialog.question_text) is blue
        assert press(red) is t1  # an option that isn't the stop still leaves the group
        assert press(t1, shift=True) is blue
        assert press(red, shift=True) is dialog.question_text  # and back out of it too
        # Focus that isn't the dialog's own: Tab goes on as the system has it.
        assert press(None) is _SKIPPED and press(dialog) is _SKIPPED
    finally:
        dialog.Destroy()


_SKIPPED = object()


def _tab_presser(dialog, monkeypatch, refuse=()):
    """press(focus, shift) -> where Tab put the focus, or _SKIPPED when the
    dialog left the key to the system. ``refuse`` won't take focus from the
    keyboard, as radio buttons and buttons on a Mac without Full Keyboard
    Access."""
    state = {"focus": None}
    windows = {dialog.question_text, *dialog._buttons}
    if dialog.preview_text is not None:
        windows.add(dialog.preview_text)
    for _kind, controls, other_text in dialog._controls:
        windows.update(controls)
        windows.add(other_text)
    for window in windows:
        monkeypatch.setattr(window, "SetFocusFromKbd",
                            lambda w=window: state.update(focus=w))
        monkeypatch.setattr(window, "CanAcceptFocusFromKeyboard",
                            lambda w=window: w not in refuse)
    monkeypatch.setattr(wx.Window, "FindFocus", staticmethod(lambda: state["focus"]))

    def press(focus, shift=False):
        state["focus"] = focus
        event = wx.KeyEvent(wx.wxEVT_CHAR_HOOK)
        event.SetKeyCode(wx.WXK_TAB)
        event.SetShiftDown(shift)
        dialog._on_char_hook(event)
        return _SKIPPED if event.GetSkipped() else state["focus"]
    return press


def test_tab_passes_over_what_wont_take_focus(frame, monkeypatch):
    """On a Mac with Full Keyboard Access off, radio buttons and push buttons
    refuse keyboard focus: Tab goes on to the next stop that takes it, and
    with none, is left to the system rather than going nowhere (#428)."""
    from thechatplace.ui.dialogs import QuestionDialog
    dialog = QuestionDialog(frame, "Probe", _Questions())
    try:
        (_k1, first, t1), (_k2, _multi, t2), (_k3, _third, t3), (_k4, fourth, t4) = dialog._controls
        refuse = {c for _k, controls, _t in dialog._controls for c in controls} | set(dialog._buttons)
        press = _tab_presser(dialog, monkeypatch, refuse)
        assert press(dialog.question_text) is t1
        assert press(t1) is t2
        assert press(dialog.question_text, shift=True) is t4
        everything = refuse | {dialog.question_text, t1, t2, t3, t4}
        press = _tab_presser(dialog, monkeypatch, everything)
        assert press(dialog.question_text) is _SKIPPED
    finally:
        dialog.Destroy()


def test_a_codex_question_s_tab_stops_include_its_preview(frame):
    """Codex's question without Other has no answer box to stop at, and a
    choice with a preview adds the Preview box before the buttons."""
    from thechatplace.ui.dialogs import QuestionDialog

    class Codex:
        def questions(self):
            return [{"id": "q", "header": "Mode", "question": "Which mode?", "isOther": False,
                     "options": [{"label": "Fast", "preview": "Runs the quick checks"},
                                 {"label": "Full"}]}]
    dialog = QuestionDialog(frame, "Probe", Codex(), provider="Codex")
    try:
        ((_kind, controls, other_text),) = dialog._controls
        assert not other_text.IsShown() and len(controls) == 2
        assert dialog.tab_stops() == [dialog.question_text, controls[0], dialog.preview_text,
                                      *dialog._buttons]
    finally:
        dialog.Destroy()


def _enter_presser(dialog, monkeypatch):
    """press(focus, ...) -> True when the dialog's key hook took the key.
    Closing is recorded in ``closed`` rather than done."""
    closed = []

    def press(focus, shift=False, control=False, alt=False, key=wx.WXK_RETURN):
        monkeypatch.setattr(wx.Window, "FindFocus", staticmethod(lambda: focus))
        event = wx.KeyEvent(wx.wxEVT_CHAR_HOOK)
        event.SetKeyCode(key)
        event.SetShiftDown(shift)
        event.SetControlDown(control)
        event.SetAltDown(alt)
        dialog._on_char_hook(event)
        return not event.GetSkipped()
    monkeypatch.setattr(dialog, "EndModal", lambda code: closed.append(code))
    return press, closed


def test_enter_starts_a_new_line_in_an_own_answer_and_ctrl_enter_sends(frame, monkeypatch):
    """Enter and Shift+Enter in a question's own answer start a new line, as
    in the reply box; Enter used to send the answers. Ctrl+Enter sends."""
    from thechatplace.ui.dialogs import QuestionDialog
    dialog = QuestionDialog(frame, "Probe", _Questions())
    try:
        (_k1, first, t1), (_k2, multi, _t2), (_k3, _third, t3), (_k4, fourth, _t4) = dialog._controls
        assert t1.IsMultiLine() and not t1.HasFlag(wx.TE_PROCESS_TAB)
        # Plain, not rich: a rich box gives UI Automation "RichEdit Control"
        # as its name rather than this one.
        assert not t1.HasFlag(wx.TE_RICH2) and not t1.HasFlag(wx.TE_RICH)
        assert t1.GetName() == "One: your own answer"
        assert dialog._answer_boxes == [t for _k, _c, t in dialog._controls]
        press, closed = _enter_presser(dialog, monkeypatch)
        # Enter goes on to the box, which starts the line itself (as typed,
        # so it's echoed); nothing is sent.
        assert not press(t1, shift=True) and not closed
        assert not press(t1) and not press(t1, key=wx.WXK_NUMPAD_ENTER) and not closed
        t1.SetValue("Green\nwith stripes")
        assert first[-1].GetValue()  # typing chose Other
        multi[0].SetValue(True)
        t3.SetValue("Third")
        fourth[0].SetValue(True)
        # Ctrl+Enter sends, through Send Answers.
        assert press(t1, control=True) and closed == [wx.ID_OK]
        assert press(t3, control=True) and len(closed) == 2
        assert press(t1, key=wx.WXK_NUMPAD_ENTER, control=True) and len(closed) == 3
        # With Shift or Alt too it's taken and only beeps: left alone, Windows
        # would press Send Answers for it.
        beeps = []
        monkeypatch.setattr(wx, "Bell", lambda: beeps.append(1))
        assert press(t1, control=True, shift=True) and press(t1, control=True, alt=True)
        assert len(closed) == 3 and beeps == [1, 1]
        # The lines reach the answer; Claude's is tidied a line at a time.
        t1.SetValue("  Green   and\n\n with   stripes \n")
        assert dialog.answers()["First?"] == "Green and\n\nwith stripes"
        # Several choices are joined with commas; an answer of several lines
        # starts on a line of its own rather than after a comma.
        _t2.SetValue("Fast\nthen slow")
        assert multi[0].GetValue() and multi[-1].GetValue()  # M, and Other by typing
        assert dialog.answers()["Second?"] == "M\nFast\nthen slow"
        _t2.SetValue("Fast")
        assert dialog.answers()["Second?"] == "M, Fast"
        # Enter anywhere else, Alt+Enter and other keys are left to the system.
        assert not press(first[0])
        assert not press(dialog.question_text)
        assert not press(t1, alt=True)
        assert not press(t1, key=ord("A"))
        assert len(closed) == 3
    finally:
        dialog.Destroy()


def test_a_secret_answer_stays_one_line(frame, monkeypatch):
    from types import SimpleNamespace
    from thechatplace.ui.dialogs import QuestionDialog
    request = SimpleNamespace(questions=lambda: [
        {"id": "pin", "header": "PIN", "question": "Your PIN?", "isOther": True,
         "isSecret": True, "options": []},
        {"id": "note", "header": "Note", "question": "Anything else?", "isOther": True,
         "options": []}])
    dialog = QuestionDialog(frame, "Probe", request, provider="Codex")
    try:
        ((_k1, _c1, pin), (_k2, _c2, note)) = dialog._controls
        assert pin.HasFlag(wx.TE_PASSWORD) and not pin.IsMultiLine()
        assert dialog._answer_boxes == [note] and note.IsMultiLine()
        press, closed = _enter_presser(dialog, monkeypatch)
        beeps = []
        monkeypatch.setattr(wx, "Bell", lambda: beeps.append(1))
        # Shift+Enter in the one-line secret box is taken, so Windows doesn't
        # press Send Answers for it; it beeps. Enter still goes on to send.
        assert press(pin, shift=True) and not closed and beeps == [1]
        assert not press(pin) and beeps == [1]
        # Codex's answer goes exactly as typed, its lines and all.
        note.SetValue("First line\nSecond line")
        pin.SetValue("1234")
        assert dialog.answers() == {"pin": "1234", "note": "First line\nSecond line"}
    finally:
        dialog.Destroy()


def test_enter_starts_a_new_line_in_a_plan_s_note(frame, monkeypatch):
    from thechatplace.ui.dialogs import PlanDialog

    class Plan:
        def plan(self):
            return "# Plan\n1. Go"
    dialog = PlanDialog(frame, "Probe", Plan(), [("acceptEdits", "Accept edits")], "acceptEdits")
    try:
        note = dialog.note
        assert note.IsMultiLine() and not note.HasFlag(wx.TE_PROCESS_TAB)
        assert note.GetName() == "Note (for Keep Planning or Don't Start)"
        assert dialog.GetDefaultItem() is dialog.keep_button
        press, closed = _enter_presser(dialog, monkeypatch)
        # The box's own new line.
        assert not press(note, shift=True) and not press(note) and not closed
        note.SetValue("Fewer steps\nand tests first\n")
        assert dialog.note_text() == "Fewer steps\nand tests first"
        assert press(note, control=True) and closed == [wx.ID_OK]
        assert not dialog.approved  # Keep Planning
        assert not press(dialog.plan_text) and not press(dialog.mode)
        assert len(closed) == 1
    finally:
        dialog.Destroy()


def test_enter_starts_a_new_line_in_a_reason_for_deny(frame, monkeypatch):
    from thechatplace.ui.dialogs import DENY, PermissionDialog
    dialog = PermissionDialog(frame, "Hub probe", _request(tool="WebFetch",
                                                           tool_input={"url": "https://x"}))
    try:
        reason = dialog.reason
        assert reason.IsMultiLine() and not reason.HasFlag(wx.TE_PROCESS_TAB)
        assert reason.GetName() == "Reason to give Claude if you deny (optional)"
        press, closed = _enter_presser(dialog, monkeypatch)
        # The box's own new line.
        assert not press(reason, shift=True) and not press(reason) and not closed
        reason.SetValue("Not that site\nuse the docs")
        assert dialog.reason_text() == "Not that site\nuse the docs"
        assert press(reason, control=True) and closed == [wx.ID_OK] and dialog.choice == DENY
        assert not press(dialog.request_text) and len(closed) == 1
    finally:
        dialog.Destroy()


def test_a_multi_line_answer_reaches_claude(frame, env, monkeypatch):
    from thechatplace.ui import dialogs
    request = _request("q1", "AskUserQuestion", {"questions": [
        {"question": "Which color?", "header": "Color", "options": [{"label": "Red"}]}]})
    runner = _waiting_turn(frame, request)

    class Answers(dialogs.QuestionDialog):
        def ShowModal(self):
            ((_kind, _controls, other_text),) = self._controls
            other_text.SetValue("Green\nwith stripes")
            return wx.ID_OK
    monkeypatch.setattr("thechatplace.ui.main_frame.QuestionDialog", Answers)
    frame.on_answer()
    assert runner.responses[0][1]["updatedInput"]["answers"] == {
        "Which color?": "Green\nwith stripes"}


def test_settings_reading_messages_options_follow_their_group_box(frame):
    from thechatplace.ui.dialogs import SettingsDialog
    dialog = SettingsDialog(frame, speech.SpeechSettings(), speech.default_options())
    try:
        dialog.Layout()
        groups = dict((box.GetLabel(), controls)
                      for box, controls in _boxes_and_their_controls(dialog._body,
                                                                     dialog._body.GetSizer()))
        reading = groups["Reading messages"]
        assert dialog.formatted in reading and dialog.whole_in_list in reading
        # The settings live in the scrolling body (#231), as the box's siblings.
        assert all(c.GetParent() is dialog._body for c in (dialog.formatted, dialog.whole_in_list))
    finally:
        dialog.Destroy()


def test_remote_control_follows_the_setting_and_each_session(frame, env, fake_runner, monkeypatch):
    _start(frame, fake_runner)
    assert fake_runner.instances[-1].remote_control is None  # off by default
    frame._on_turn_event({"id": "own-1"}, "Hub probe", TurnEvent("finished", text="Done."))
    frame.speech.remote_control = True
    frame.reply_text.SetValue("again")
    frame.on_send()
    # Its name on claude.ai is marked as The Chat Place's (#118).
    assert fake_runner.instances[-1].remote_control == {"name": "Hub probe (The Chat Place)",
                                                        "reattach": ""}
    # Its answer is remembered, and joined again next turn.
    frame._on_turn_event({"id": "own-1"}, "Hub probe", TurnEvent("remote_control", data={
        "bridge_session_id": "cse_1", "session_url": "https://claude.ai/code/session_1"}))
    assert frame.store.get("own-1").bridge_session_id == "cse_1"
    frame._on_turn_event({"id": "own-1"}, "Hub probe", TurnEvent("finished", text="Done."))
    # This session says off, whatever the setting.
    monkeypatch.setattr(wx.Window, "FindFocus", staticmethod(lambda: frame.chat_list))
    monkeypatch.setattr(frame, "_choose", lambda title, prompt, choices, selection=None, **_:
                        choices.index("Off for this session"))
    frame.on_remote_control()
    assert frame.store.get("own-1").remote_control == "off"
    assert env["feedback"][-1] == "Remote Control off for Hub probe, from its next turn."
    frame.reply_text.SetValue("third")
    frame.on_send()
    assert fake_runner.instances[-1].remote_control is None
    # Turned on for the session: the same Remote Control session is joined.
    frame._on_turn_event({"id": "own-1"}, "Hub probe", TurnEvent("finished", text="Done."))
    monkeypatch.setattr(frame, "_choose", lambda title, prompt, choices, selection=None, **_:
                        choices.index("On for this session"))
    frame.speech.remote_control = False
    frame.on_remote_control()
    frame.reply_text.SetValue("fourth")
    frame.on_send()
    assert fake_runner.instances[-1].remote_control == {"name": "Hub probe (The Chat Place)",
                                                        "reattach": "cse_1"}


def test_remote_control_refused_is_said_on_the_status_bar(frame, env):
    frame._on_turn_event({"id": "own-1"}, "Hub probe", TurnEvent(
        "remote_control", data={"error": "Remote Control is turned off by your organization"}))
    assert env["spoken"][-1].startswith("Hub probe: couldn't turn on Remote Control")


def test_a_question_answered_elsewhere_is_no_longer_waiting(frame, env):
    _waiting_turn(frame, _request("r1"))
    assert frame._pending.get("own-1")
    frame._on_turn_event({"id": "own-1"}, "Hub probe",
                         TurnEvent("permission_cancelled", text="r1"))
    assert "own-1" not in frame._pending
    assert frame.status_text.GetLabel() == "Hub probe: answered elsewhere."


def test_remote_control_address_copied_and_a_refusal_said_once(frame, env, monkeypatch):
    frame._on_turn_event({"id": "own-1"}, "Hub probe", TurnEvent("remote_control", data={
        "bridge_session_id": "cse_9", "session_url": "https://claude.ai/code/session_9"}))
    assert env["spoken"][-1].startswith("Hub probe is on Remote Control.")
    select(frame, "Hub probe")
    monkeypatch.setattr(wx.Window, "FindFocus", staticmethod(lambda: frame.session_list))
    monkeypatch.setattr(frame, "_choose", lambda title, prompt, choices, selection=None, **_: next(
        i for i, c in enumerate(choices) if c.startswith("Copy its claude.ai address")))
    frame.on_remote_control()
    assert env["copied"][-1] == "https://claude.ai/code/session_9"
    refused = TurnEvent("remote_control", data={"error": "Remote Control is turned off"})
    count = len(env["spoken"])
    frame._on_turn_event({"id": "own-1"}, "Hub probe", refused)
    frame._on_turn_event({"id": "own-1"}, "Hub probe", refused)
    assert len(env["spoken"]) == count + 1


def test_send_now_takes_a_queued_message_into_the_running_turn(frame, env, fake_runner):
    runner = _start(frame, fake_runner)
    for text in ("second", "third"):
        frame.reply_text.SetValue(text)
        frame.on_send()
    frame.chat_list.SetSelection(frame.chat_list.GetCount() - 1)  # "Queued: third"
    menu = frame._message_menu()
    labels = [item.GetItemLabelText() for item in menu.GetMenuItems()]
    assert "Send Now" in labels
    menu.Destroy()
    frame.send_queued_now()
    assert runner.sent_now == ["third"]
    assert frame._queued == {"own-1": ["second"]}
    assert env["feedback"][-1] == ("Sent now. Hub probe is stopping what it was doing to "
                                   "answer it.")
    # The turn just ended: it stays queued, to go as usual.
    runner.ended = True
    frame.chat_list.SetSelection(frame.chat_list.GetCount() - 1)
    frame.send_queued_now()
    assert frame._queued == {"own-1": ["second"]}


def _steer_key(frame, monkeypatch, focus):
    """Ctrl+Alt+Enter (Cmd+Option+Return) with ``focus`` focused."""
    monkeypatch.setattr(wx.Window, "FindFocus", staticmethod(lambda: focus))
    event = wx.KeyEvent(wx.wxEVT_CHAR_HOOK)
    event.SetKeyCode(wx.WXK_RETURN)
    event.SetControlDown(True)
    event.SetAltDown(True)
    frame._on_char_hook(event)


def test_steer_sends_into_the_running_turn_without_stopping_it(frame, env, fake_runner,
                                                               monkeypatch):
    runner = _start_steering(frame, fake_runner)
    sounds = []
    monkeypatch.setattr(frame, "_sound", lambda event, *a, **k: sounds.append(event))
    frame.reply_text.SetValue("Also update the README")
    _steer_key(frame, monkeypatch, frame.reply_text)
    assert sounds == ["steered"]  # its own sound, not the send's (dev-notes/sound-design.md)
    assert runner.steered == ["Also update the README"]
    assert not getattr(runner, "sent_now", None)  # nothing stopped
    assert frame._queued == {}
    assert frame.reply_text.GetValue() == ""
    assert env["feedback"][-1].startswith("Steering Hub probe")
    assert frame.turn_status.GetLabel().startswith("1 steered message not taken in yet. ")
    frame.on_turn_status()
    assert "1 steered message not taken in yet." in env["feedback"][-1]
    # Taken in: said without cutting off what's being read.
    frame._on_turn_event({"id": "own-1"}, "Hub probe", TurnEvent(
        "steer_taken", text="Also update the README", data={"late": False}))
    assert env["feedback"][-1] == "Hub probe has your message."
    assert sounds[-1] == "steer_taken"
    frame._on_turn_event({"id": "own-1"}, "Hub probe", TurnEvent(
        "steer_taken", text="And the docs", data={"late": True}))
    assert env["feedback"][-1] == "Hub probe had finished, and is answering your message now."
    assert len(fake_runner.instances) == 1


def test_steer_with_no_turn_running_is_a_plain_send(frame, env, fake_runner, monkeypatch):
    select(frame, "Hub probe")
    frame.on_open_session()
    frame.reply_text.SetValue("hello")
    _steer_key(frame, monkeypatch, frame.reply_text)
    assert len(fake_runner.instances) == 1
    assert fake_runner.instances[0].prompt == "hello"


def test_steer_into_a_turn_that_just_ended_keeps_the_text(frame, env, fake_runner):
    runner = _start_steering(frame, fake_runner)
    runner.ended = True
    frame.reply_text.SetValue("too late")
    frame.on_steer()
    assert frame.reply_text.GetValue() == "too late"
    assert env["feedback"][-1].startswith("The turn has just ended.")
    assert frame._queued == {}


def test_steer_on_a_queued_message_takes_it_into_the_turn(frame, env, fake_runner,
                                                          monkeypatch):
    runner = _start_steering(frame, fake_runner)
    for text in ("second", "third"):
        frame.reply_text.SetValue(text)
        frame.on_send()
    frame.chat_list.SetSelection(frame.chat_list.GetCount() - 1)  # "Queued: third"
    menu = frame._message_menu()
    labels = [item.GetItemLabelText() for item in menu.GetMenuItems()]
    assert "Send Now" in labels and "Steer" in labels
    menu.Destroy()
    sounds = []
    monkeypatch.setattr(frame, "_sound", lambda event, *a, **k: sounds.append(event))
    _steer_key(frame, monkeypatch, frame.chat_list)
    assert sounds == ["steered"]
    assert runner.steered == ["third"]
    assert not getattr(runner, "sent_now", None)
    assert frame._queued == {"own-1": ["second"]}
    # Read back when it was queued, so not again.
    assert env["feedback"][-1] == "Steering Hub probe. It takes your message at its next step."
    runner.ended = True
    frame.chat_list.SetSelection(frame.chat_list.GetCount() - 1)
    frame.steer_queued()
    assert frame._queued == {"own-1": ["second"]}
    assert env["feedback"][-1].startswith("The turn is already ending")


def test_steer_is_on_the_chat_menu_with_its_key(frame):
    bar = frame.GetMenuBar()
    labels = [item.GetItemLabelText() for item in bar.GetMenu(bar.FindMenu("Chat")).GetMenuItems()]
    assert any(label.startswith("Steer: Send into the Running Turn (") for label in labels)


# VoiceOver names (macOS). wx's SetName never reaches VoiceOver, so without
# ui/mac_a11y.py every edit box, list and choice was read with no label.

def _unlabelled(window):
    """Edit boxes, lists and choices under `window` that VoiceOver can't name."""
    from thechatplace.ui import mac_a11y
    missing = []
    for child in window.GetChildren():
        if isinstance(child, (wx.TextCtrl, wx.ListBox, wx.Choice, wx.ComboBox)):
            if not mac_a11y.get_label(child):
                missing.append(f"{type(child).__name__} {child.GetName()!r}")
        missing.extend(_unlabelled(child))
    return missing


@voiceover
def test_voiceover_reads_the_main_window_labels(frame):
    from thechatplace.ui import mac_a11y
    assert mac_a11y.get_label(frame.reply_text) == "Your message"
    assert mac_a11y.get_label(frame.desktop_note) == "About replying"
    assert mac_a11y.get_label(frame.session_list)
    assert _unlabelled(frame) == []


@voiceover
def test_voiceover_can_land_on_the_status_bar_text(frame):
    # A plain wx view is no accessibility element: on Command+9 VoiceOver
    # found nothing focused and stayed where it was (#726).
    from thechatplace.ui import mac_a11y
    part = frame.status_parts.get("message")
    view = mac_a11y._target_view(part)
    assert mac_a11y._send(view, "isAccessibilityElement", restype=ctypes.c_bool)
    assert mac_a11y._to_str(mac_a11y._send(view, "accessibilityRole")) == "AXStaticText"
    assert mac_a11y._to_str(mac_a11y._send(view, "accessibilityValue")) == part.GetLabel()
    part.SetLabel("Message copied.")
    assert mac_a11y._to_str(mac_a11y._send(view, "accessibilityValue")) == "Message copied."


@voiceover
def test_voiceover_follows_a_changing_name(frame):
    from thechatplace.ui import mac_a11y
    from thechatplace.ui.a11y import set_accessible_name
    set_accessible_name(frame.chat_list, "Messages, Hub probe, idle")
    assert mac_a11y.get_label(frame.chat_list) == "Messages, Hub probe, idle"


@voiceover
def test_voiceover_gets_the_messages_lists_state_as_its_help_not_its_name(frame):
    """#870: the list's name is its label; the chat's state is its help,
    which VoiceOver reads after the name, and goes when there's none."""
    from thechatplace.ui import mac_a11y
    from thechatplace.ui.a11y import set_accessible_name, set_list_state
    set_accessible_name(frame.chat_list, "Messages in Hub probe")
    set_list_state(frame.chat_list, "working, on Opus")
    assert mac_a11y.get_label(frame.chat_list) == "Messages in Hub probe"
    assert _platform_description(frame, frame.chat_list) == "working, on Opus"
    set_list_state(frame.chat_list, "idle, on Opus")
    assert _platform_description(frame, frame.chat_list) == "idle, on Opus"
    assert mac_a11y.get_label(frame.chat_list) == "Messages in Hub probe"
    set_list_state(frame.chat_list, "")
    assert _platform_description(frame, frame.chat_list) == ""


def _voiceover_actions(listbox):
    import ctypes
    from thechatplace.ui import mac_a11y
    names = mac_a11y._send(mac_a11y._target_view(listbox), "accessibilityActionNames")
    count = mac_a11y._send(ctypes.c_void_p(names), "count", restype=ctypes.c_ulong)
    return [mac_a11y._to_str(mac_a11y._send(ctypes.c_void_p(names), "objectAtIndex:", i,
                                            argtypes=(ctypes.c_ulong,)))
            for i in range(count)]


def _voiceover_show_menu(listbox):
    """What VO+Shift+M does: perform AXShowMenu on the list's table."""
    import ctypes
    from thechatplace.ui import mac_a11y
    mac_a11y._send(mac_a11y._target_view(listbox), "accessibilityPerformAction:",
                   ctypes.c_void_p(mac_a11y._nsstring("AXShowMenu")),
                   restype=None, argtypes=(ctypes.c_void_p,))


@voiceover
def test_voiceover_opens_the_lists_context_menus(frame, env, monkeypatch):
    # A wx list box's table offered VoiceOver no AXShowMenu, so VO+Shift+M
    # did nothing in either list.
    assert "AXShowMenu" in _voiceover_actions(frame.session_list)
    assert "AXShowMenu" in _voiceover_actions(frame.chat_list)
    monkeypatch.setattr(wx.Window, "FindFocus", staticmethod(lambda: frame.session_list))
    select(frame, "Quiet one")
    shown = []
    monkeypatch.setattr(frame.session_list, "GetPopupMenuSelectionFromUser",
                        lambda menu, position: shown.append(_labels(menu)) or wx.ID_NONE)
    _voiceover_show_menu(frame.session_list)
    assert shown == []  # not inside VoiceOver's request, which it would hold up
    assert pump(lambda: shown)
    assert "H&ide Session" in shown[0]
    popped = []
    monkeypatch.setattr(frame.chat_list, "PopupMenu",
                        lambda menu, position: popped.append(menu) or True)
    _voiceover_show_menu(frame.chat_list)
    assert pump(lambda: popped)


@voiceover
def test_voiceover_menu_by_the_newer_call_and_only_for_live_lists(frame, monkeypatch):
    import ctypes
    from thechatplace.ui import mac_a11y
    popped = []
    monkeypatch.setattr(frame.chat_list, "PopupMenu",
                        lambda menu, position: popped.append(menu) or True)
    view = mac_a11y._target_view(frame.chat_list)
    assert mac_a11y._send(view, "accessibilityPerformShowMenu", restype=ctypes.c_bool)
    assert pump(lambda: popped)
    # Another list box is left as it was, and a destroyed one is forgotten,
    # so a new view at its address doesn't open the old list's menu.
    other = wx.ListBox(frame, choices=["one"])
    assert "AXShowMenu" not in _voiceover_actions(other)
    from thechatplace.ui.a11y import set_voiceover_menu
    opened = []
    set_voiceover_menu(other, lambda: opened.append(True))
    address = mac_a11y._target_view(other).value
    assert address in mac_a11y._menu_handlers
    # VO+Shift+M, then the list goes before the menu's turn comes: nothing
    # opens and nothing raises.
    mac_a11y._menu_handlers[address]()
    other.Destroy()
    assert address not in mac_a11y._menu_handlers
    wx.GetApp().ProcessPendingEvents()
    assert opened == []


@voiceover
def test_voiceover_reads_dialog_labels(frame):
    from thechatplace.ui.dialogs import (BugReportDialog, CommandPickerDialog, ListsDialog,
                                         NewSessionDialog, SettingsDialog, UsageDialog)
    dialogs = [
        NewSessionDialog(frame, "/tmp"),
        SettingsDialog(frame, speech.SpeechSettings(), speech.default_options()),
        BugReportDialog(frame, ["The Chat Place: 0.1.0"]),
        CommandPickerDialog(frame, FAKE_COMMANDS),
        ListsDialog(frame, "Hub probe", lambda tab, scope: [], lambda text: True, str),
        UsageDialog(frame, ["Context: not known."], lambda text, one: None),
    ]
    try:
        for dialog in dialogs:
            assert _unlabelled(dialog) == [], dialog.GetTitle()
    finally:
        for dialog in dialogs:
            dialog.Destroy()


def test_mac_naming_does_nothing_off_macos(monkeypatch):
    from thechatplace.ui import mac_a11y
    monkeypatch.setattr(mac_a11y, "IS_MACOS", False)
    assert mac_a11y.set_label(object(), "Your message") is False
    assert mac_a11y.get_label(object()) is None


def test_a_control_without_a_native_view_is_not_an_error():
    from thechatplace.ui import mac_a11y
    assert mac_a11y.set_label(object(), "Your message") is False
    assert mac_a11y.get_label(object()) is None


def test_activating_does_nothing_off_macos(monkeypatch):
    from thechatplace.ui import mac_a11y
    monkeypatch.setattr(mac_a11y, "IS_MACOS", False)
    assert mac_a11y.activate_app() is False


def test_the_reply_box_grows_with_the_window(frame):
    """It was held at its minimum (about four lines) however big the window
    was, with all the extra height going to the messages list."""
    def heights(size):
        frame.SetSize(size)
        frame.Layout()
        frame.own_reply.Layout()
        return frame.GetSize().height, frame.reply_text.GetSize().height

    select(frame, "Hub probe")
    frame.on_open_session()
    # The window may not get as tall as asked (CI's Windows screen is small),
    # so measure what it actually grew by.
    (small_frame, small), (large_frame, large) = heights((1000, 720)), heights((1440, 900))
    assert small >= 120
    assert large_frame > small_frame
    # The reply's panel is the larger of its minimum and a third of the
    # height it shares with the messages list, so it grows once that third
    # passes its minimum. Linux's taller buttons give it a larger minimum
    # (210 with Adwaita), which a 900-pixel window doesn't reach (#230).
    panel_min = frame.own_reply.GetSizer().GetMinSize().height
    shared_large = frame.chat_list.GetSize().height + frame.own_reply.GetSize().height
    if shared_large / 3 > panel_min + 4:
        assert large > small
    else:
        assert abs(frame.own_reply.GetSize().height - panel_min) <= 4
    # At 720 the reply box is at its minimum (#179 gave the turn status a
    # line of its own), so the first few dozen pixels go to the messages
    # list until the reply's share passes it; after that about a third goes
    # to the reply. CI's screen may let the window grow only a little.
    if large_frame - small_frame >= 150:
        # Or already a third of the height it shares: Linux's taller buttons
        # give the reply's panel a larger minimum, so it grows later.
        shared = frame.chat_list.GetSize().height + frame.own_reply.GetSize().height
        assert (large - small >= (large_frame - small_frame) / 5
                or frame.own_reply.GetSize().height >= shared / 3 - 4)
    assert frame.chat_list.GetSize().height > frame.own_reply.GetSize().height


def test_long_session_titles_leave_the_reply_box_its_width(env):
    """A list box's minimum width was its longest row. With real session
    titles the session list took nearly the whole window, the reply box was
    one point wide, and VoiceOver read it one letter per line."""
    from thechatplace.ui.main_frame import MainFrame
    long_title = "A session whose title goes on and on " * 12
    add_desktop(env, "local_a", "cli-a", long_title)
    store = OwnSessionStore(env["tmp"] / "own.json")
    store.add(OwnSession("own-1", "Hub probe " + long_title, "/tmp", last_activity_ms=now_ms()))
    window = MainFrame(store=store, check_updates_at_start=False)
    try:
        assert pump(lambda: window.session_list.GetCount() == 2)
        select(window, "Hub probe")
        window.on_open_session()
        window.SetSize((1000, 720))
        window.Layout()
        window.own_reply.Layout()
        assert window.reply_text.GetSize().width > 300
        assert window.session_list.GetSize().width < window.GetSize().width / 2
    finally:
        fake_env.close_frame(window)


def test_a_hidden_session_is_not_said_counted_or_notified(frame, env, monkeypatch):
    import dataclasses
    settle(frame)
    blocked = next(s for s in frame._snapshot.sessions if s.title == "Blocked one")
    select(frame, "Blocked one")
    frame.on_hide()
    settle(frame)
    assert not frame.status_parts.get("needs_you").IsShown()
    monkeypatch.setattr(frame, "_app_is_active", lambda: False)
    spoken = len(env["spoken"])
    again = dataclasses.replace(blocked, state="needs you", detail="Pick a name")
    frame._apply_snapshot(frame._snapshot, [again], {}, False)
    assert env["notified"] == [] and len(env["spoken"]) == spoken


# -- rename (#93) ------------------------------------------------------------------------


def test_rename_an_own_session_renames_it_in_its_store(frame, env):
    select(frame, "Hub probe")
    frame.session_list.SetFocus()
    frame.rename_session(frame._selected_session(), "  Probe  two ")
    assert frame.store.get("own-1").title == "Probe two"
    assert not (env["tmp"] / "appdata" / "titles.json").exists()  # never needed for our own
    assert any(r.startswith("Probe two") for r in frame.session_list.GetStrings())
    assert env["feedback"][-1] == "Renamed Hub probe to Probe two."
    frame.refresh_sessions(force=True)
    settle(frame)
    assert any(r.startswith("Probe two") for r in frame.session_list.GetStrings())


def test_rename_an_own_session_to_nothing_is_refused(frame, env):
    select(frame, "Hub probe")
    frame.rename_session(frame._selected_session(), "   ")
    assert frame.store.get("own-1").title == "Hub probe"
    assert "needs a name" in env["feedback"][-1]


def test_rename_a_desktop_session_only_here(frame, env):
    metadata = env["desktop"] / "local_a" / "org" / "local_a.json"
    before = metadata.read_bytes()
    select(frame, "Quiet one")
    frame.rename_session(frame._selected_session(), "Calm one")
    assert metadata.read_bytes() == before  # the desktop app's file is never written
    saved = json.loads((env["tmp"] / "appdata" / "titles.json").read_text(encoding="utf-8"))
    assert saved["titles"] == {"local_a": "Calm one"}
    assert env["feedback"][-1] == "Renamed Quiet one to Calm one."
    # It survives the next read of the desktop app's files.
    frame.refresh_sessions(force=True)
    settle(frame)
    rows = list(frame.session_list.GetStrings())
    assert any(r.startswith("Calm one") for r in rows)
    assert not any(r.startswith("Quiet one") for r in rows)
    # Empty goes back to the desktop app's name.
    select(frame, "Calm one")
    frame.rename_session(frame._selected_session(), "")
    assert env["feedback"][-1] == "Calm one goes back to the desktop app's name."
    settle(frame)
    frame.refresh_sessions(force=True)
    settle(frame)
    assert any(r.startswith("Quiet one") for r in frame.session_list.GetStrings())


def test_renaming_a_terminal_session_names_claude_codes_name(frame, env, monkeypatch):
    add_terminal(env, monkeypatch, "term-1", "C:\\T\\Docs", user_text("Clean the drive"))
    frame.refresh_sessions(force=True)
    settle(frame)
    select(frame, "Clean the drive")
    frame.rename_session(frame._selected_session(), "")
    assert env["feedback"][-1] == "Clean the drive already has Claude Code's name."
    frame.rename_session(frame._selected_session(), "Tidy")
    settle(frame)
    select(frame, "Tidy")
    frame.rename_session(frame._selected_session(), "")
    assert env["feedback"][-1] == "Tidy goes back to Claude Code's name."


def test_clearing_a_name_never_given_says_so(frame, env):
    select(frame, "Quiet one")
    frame.rename_session(frame._selected_session(), "")
    assert env["feedback"][-1] == "Quiet one already has the desktop app's name."


def test_a_read_begun_before_a_rename_doesnt_bring_the_old_name_back(frame, env):
    # The list's own refresh copies the store when it starts; one that lands
    # after the rename must still show the new name.
    stale = hub.collect(frame.store.all(), set())
    select(frame, "Hub probe")
    frame.rename_session(frame._selected_session(), "Probe two")
    frame._apply_snapshot(stale, [], {}, False)
    rows = list(frame.session_list.GetStrings())
    assert any(r.startswith("Probe two") for r in rows)
    assert not any(r.startswith("Hub probe") for r in rows)


def test_rename_the_loaded_session_updates_its_heading(frame, env):
    select(frame, "Quiet one")
    frame.on_open_session()
    assert pump(lambda: frame._open is not None)
    assert frame.GetTitle() == "Quiet one — The Chat Place"
    frame.rename_session(frame._open, "Calm one")
    assert frame._open.title == "Calm one"
    assert frame.session_heading.GetLabel().startswith("Calm one,")
    # The window title follows (#553): what Alt+Tab and read-title say.
    assert frame.GetTitle() == "Calm one — The Chat Place"


def test_a_heading_shows_an_ampersand_as_written(frame, env):
    """The heading is a paragraph, not a label: "&" isn't an access key (#539)."""
    select(frame, "Quiet one")
    frame.on_open_session()
    assert pump(lambda: frame._open is not None)
    frame.rename_session(frame._open, "Salt & pepper && more")
    assert frame.session_heading.GetLabel().startswith("Salt & pepper && more,")
    shown = frame.session_heading.GetLabelText().replace("\n", " ")
    assert shown.startswith("Salt & pepper && more,"), shown
    # The label above the messages too, keeping only its own Alt+M.
    assert frame.messages_label.GetLabelText() == "Messages in Salt & pepper && more:"
    assert frame.messages_label.GetLabel() == "&Messages in Salt && pepper &&&& more:"
    assert frame.chat_list.GetName() == "Messages in Salt & pepper && more"
    # Closing the chat puts the window title back.
    frame.unload_session()
    assert frame.GetTitle() == "The Chat Place"


def test_rename_says_so_when_titles_cant_be_saved(frame, env, monkeypatch):
    def fail(key, title):
        raise OSError("disk full")
    monkeypatch.setattr(frame.titles, "set", fail)
    select(frame, "Quiet one")
    frame.rename_session(frame._selected_session(), "Calm one")
    assert env["boxes"] and "disk full" in env["boxes"][-1]
    assert any(r.startswith("Quiet one") for r in frame.session_list.GetStrings())


def test_rename_asks_for_the_name_with_the_old_one_filled_in(frame, env, monkeypatch):
    asked = []

    class FakeEntry:
        def __init__(self, parent, prompt, title, value):
            asked.append((prompt, title, value))

        def SetMaxLength(self, n):
            self.max = n

        def ShowModal(self):
            return wx.ID_OK

        def GetValue(self):
            return "Calm one"

        def Destroy(self):
            pass
    from thechatplace.ui import main_frame
    monkeypatch.setattr(main_frame.wx, "TextEntryDialog", FakeEntry)
    select(frame, "Quiet one")
    frame.session_list.SetFocus()
    frame.on_rename()
    prompt, title, value = asked[0]
    assert title == "Rename Session" and value == "Quiet one"
    assert "only in The Chat Place" in prompt
    assert frame.titles.get("local_a") == "Calm one"


def test_f2_is_rename_on_the_session_menu(frame):
    labels = [item.GetItemLabel() for item in frame.GetMenuBar().GetMenu(frame.GetMenuBar().FindMenu("Session")).GetMenuItems()]
    assert "Re&name Session...\tF2" in labels


# -- the session menu and Shift+F10 (#89) ---------------------------------------------------


def _menu_key(code, shift=False, kind=None):
    event = wx.KeyEvent(kind or wx.wxEVT_CHAR_HOOK)
    event.SetKeyCode(code)
    event.SetShiftDown(shift)
    return event


@pytest.mark.parametrize("code,shift", [(wx.WXK_F10, True), (wx.WXK_WINDOWS_MENU, False)])
def test_menu_keys_open_the_lists_menus_themselves(frame, monkeypatch, code, shift):
    calls = []
    monkeypatch.setattr(frame, "_on_session_menu", lambda event=None: calls.append("sessions"))
    monkeypatch.setattr(frame, "_on_message_menu", lambda event=None: calls.append("messages"))
    for focus in (frame.session_list, frame.chat_list):
        monkeypatch.setattr(wx.Window, "FindFocus", staticmethod(lambda f=focus: f))
        event = _menu_key(code, shift)
        event.Skip(False)
        frame._on_char_hook(event)
        # Not handed on to Windows, which took Shift+F10 as F10 and started the menu bar.
        assert not event.GetSkipped()
    assert calls == ["sessions", "messages"]


def test_plain_f10_and_ctrl_shift_f10_are_left_alone(frame, monkeypatch):
    calls = []
    monkeypatch.setattr(frame, "_on_session_menu", lambda event=None: calls.append("menu"))
    monkeypatch.setattr(wx.Window, "FindFocus", staticmethod(lambda: frame.session_list))
    plain = _menu_key(wx.WXK_F10)  # F10 alone is the menu bar, as ever
    frame._on_char_hook(plain)
    assert plain.GetSkipped()
    event = _menu_key(wx.WXK_F10, shift=True)
    event.SetControlDown(True)
    frame._on_char_hook(event)
    assert calls == []


def _labels(menu):
    return [i.GetItemLabel().split("\t")[0] for i in menu.GetMenuItems() if not i.IsSeparator()]


def _enabled(menu, label):
    return next(i for i in menu.GetMenuItems() if i.GetItemLabel().startswith(label)).IsEnabled()


def test_session_menu_for_an_own_and_a_desktop_session(frame, monkeypatch):
    monkeypatch.setattr(wx.Window, "FindFocus", staticmethod(lambda: frame.session_list))
    select(frame, "Hub probe")
    menu, actions = frame._session_menu()
    own = _labels(menu)
    assert "Re&name Session..." in own and "Delete Session &Permanently..." in own
    assert "Con&tinue Here..." not in own
    assert not _enabled(menu, "Open in &Claude")  # never opened in the desktop app
    assert not _enabled(menu, "Remove from Gro&up")  # in no group
    menu.Destroy()
    select(frame, "Quiet one")
    menu, actions = frame._session_menu()
    desktop = _labels(menu)
    assert "Con&tinue Here..." in desktop and "Delete Session &Permanently..." not in desktop
    assert "H&ide Session" in desktop and _enabled(menu, "Open in &Claude")
    menu.Destroy()


def test_session_menu_with_nothing_selected_says_so(frame, env, monkeypatch):
    monkeypatch.setattr(wx.Window, "FindFocus", staticmethod(lambda: frame.session_list))
    frame.session_list.SetSelection(wx.NOT_FOUND)
    shown = []
    monkeypatch.setattr(frame.session_list, "GetPopupMenuSelectionFromUser",
                        lambda menu, position: shown.append(menu) or wx.ID_NONE)
    frame._on_session_menu()
    assert shown == [] and env["feedback"][-1] == "No session selected."


def test_session_menu_runs_the_choice_on_the_highlighted_session(frame, env, monkeypatch):
    monkeypatch.setattr(wx.Window, "FindFocus", staticmethod(lambda: frame.session_list))
    select(frame, "Quiet one")

    def pick(menu, position):
        return next(i.GetId() for i in menu.GetMenuItems()
                    if i.GetItemLabel().startswith("H&ide Session"))
    monkeypatch.setattr(frame.session_list, "GetPopupMenuSelectionFromUser", pick)
    frame._on_session_menu()
    assert "local_a" in frame.hidden
    # Dismissing the menu does nothing.
    monkeypatch.setattr(frame.session_list, "GetPopupMenuSelectionFromUser",
                        lambda menu, position: wx.ID_NONE)
    frame._on_session_menu()
    assert frame.hidden.keys() == ["local_a"]


class _RightClick:
    def GetPosition(self):
        return wx.Point(40, 40)


def test_a_right_click_means_the_row_under_the_mouse(frame, env, monkeypatch):
    # A list box neither selects the row right-clicked nor takes focus: with
    # Quiet one highlighted and focus in the messages, right-clicking Blocked
    # one must hide Blocked one.
    select(frame, "Quiet one")
    target = next(i for i in range(frame.session_list.GetCount())
                  if frame.session_list.GetString(i).startswith("Blocked one"))
    monkeypatch.setattr(frame.session_list, "HitTest", lambda point: target)
    focus = {"on": frame.chat_list}
    monkeypatch.setattr(wx.Window, "FindFocus", staticmethod(lambda: focus["on"]))
    monkeypatch.setattr(frame.session_list, "SetFocus",
                        lambda: focus.update(on=frame.session_list))

    def pick(menu, position):
        return next(i.GetId() for i in menu.GetMenuItems()
                    if i.GetItemLabel().startswith("H&ide Session"))
    monkeypatch.setattr(frame.session_list, "GetPopupMenuSelectionFromUser", pick)
    frame._on_session_menu(_RightClick())
    assert "local_b" in frame.hidden and "local_a" not in frame.hidden


def test_a_right_click_in_the_messages_means_the_message_under_the_mouse(frame, monkeypatch):
    # The messages list didn't select the row right-clicked either, so the
    # menu acted on the highlighted message, not the one clicked.
    frame.chat_list.Set(["first", "second", "third"])
    frame.chat_list.SetSelection(0)
    monkeypatch.setattr(frame.chat_list, "HitTest", lambda point: 2)
    focus = {"on": frame.reply_text}
    monkeypatch.setattr(frame.chat_list, "SetFocus", lambda: focus.update(on=frame.chat_list))
    seen = []
    monkeypatch.setattr(frame.chat_list, "PopupMenu",
                        lambda menu, position: seen.append(frame.chat_list.GetSelection()))
    frame._on_message_menu(_RightClick())
    assert seen == [2] and focus["on"] is frame.chat_list
    # Below the last message, nothing opens and the highlight stays.
    monkeypatch.setattr(frame.chat_list, "HitTest", lambda point: wx.NOT_FOUND)
    frame._on_message_menu(_RightClick())
    assert seen == [2] and frame.chat_list.GetSelection() == 2


def test_the_messages_menu_from_the_keyboard_keeps_the_highlight(frame, monkeypatch):
    # The Applications key and VO+Shift+M (no mouse position) use the
    # highlighted message and move focus to the list, even from the reply box.
    frame.chat_list.Set(["first", "second"])
    frame.chat_list.SetSelection(1)
    focus = {"on": frame.reply_text}
    monkeypatch.setattr(frame.chat_list, "SetFocus", lambda: focus.update(on=frame.chat_list))
    seen = []
    monkeypatch.setattr(frame.chat_list, "PopupMenu",
                        lambda menu, position: seen.append(frame.chat_list.GetSelection()))
    frame._on_message_menu()
    assert seen == [1] and focus["on"] is frame.chat_list


def test_no_menu_opens_once_the_window_is_closing(frame, monkeypatch):
    # A menu scheduled by VO+Shift+M can come due after Cmd+Q, before the
    # window is destroyed.
    shown = []
    monkeypatch.setattr(frame.chat_list, "PopupMenu",
                        lambda menu, position: shown.append(menu))
    monkeypatch.setattr(frame.session_list, "GetPopupMenuSelectionFromUser",
                        lambda menu, position: shown.append(menu) or wx.ID_NONE)
    select(frame, "Quiet one")
    frame._closing = True
    frame._on_message_menu()
    frame._on_session_menu()
    assert shown == []


def test_a_right_click_below_the_rows_does_nothing(frame, env, monkeypatch):
    monkeypatch.setattr(frame.session_list, "HitTest", lambda point: wx.NOT_FOUND)
    shown = []
    monkeypatch.setattr(frame.session_list, "GetPopupMenuSelectionFromUser",
                        lambda menu, position: shown.append(menu) or wx.ID_NONE)
    frame._on_session_menu(_RightClick())
    assert shown == []


# -- what Claude knows about you (#92) ------------------------------------------------------


def _about_you_home(env):
    home = env["tmp"] / "claude"
    (home / "agents").mkdir(parents=True)
    (home / "CLAUDE.md").write_text("# Be brief\n", encoding="utf-8")
    (home / "agents" / "reviewer.md").write_text(
        "---\nname: code-reviewer\ndescription: Reviews code\n---\nBody text\n",
        encoding="utf-8")
    return home


def _dialog(frame, env, home, edit=None, show=None):
    from thechatplace import about_you
    from thechatplace.ui.dialogs import AboutYouDialog

    def collect():
        return about_you.collect([], home=home, user_home="")
    return AboutYouDialog(frame, collect(), lambda done: done(collect()),
                          edit or platform_paths.edit_file,
                          show or platform_paths.show_in_folder, env["copied"].append)


def test_about_you_dialog_lists_kinds_items_and_reads_a_file(frame, env):
    home = _about_you_home(env)
    dialog = _dialog(frame, env, home)
    try:
        # Each kind says what it is: focus never reaches a label.
        assert dialog.kinds.GetString(0).startswith("Instructions, 1 item: What you've told")
        assert dialog.items.GetString(0).startswith("Your instructions for every session")
        assert dialog.text.GetValue() == "# Be brief\n"
        assert dialog.location.GetValue() == str(home / "CLAUDE.md")
        dialog.kinds.SetSelection(3)  # Subagents
        dialog._fill_items()
        assert dialog.items.GetString(0) == "code-reviewer — Reviews code"
        assert "Body text" in dialog.text.GetValue()
        dialog.edit_selected()
        dialog.show_selected()
        dialog.copy_selected()
        path = home / "agents" / "reviewer.md"
        assert env["opened"][-2:] == [("edit", path), ("show", path)]
        assert env["copied"][-1] == str(path)
        # Reload keeps your place and shows the change.
        path.write_text("---\nname: code-reviewer\ndescription: Changed\n---\n",
                        encoding="utf-8")
        dialog.reload()
        assert dialog.kinds.GetSelection() == 3 and dialog.reload_btn.IsEnabled()
        assert dialog.items.GetString(0) == "code-reviewer — Changed"
        # An empty kind says so and has nothing to edit.
        dialog.kinds.SetSelection(1)
        dialog._fill_items()
        assert dialog.items.GetString(0) == "Nothing here yet."
        assert not dialog.edit_btn.IsEnabled() and dialog.selected_item() is None
    finally:
        dialog.Destroy()


def test_about_you_dialog_says_why_a_file_cant_be_opened(frame, env):
    home = _about_you_home(env)

    def fail(path):
        raise OSError("no editor")
    dialog = _dialog(frame, env, home, edit=fail, show=fail)
    try:
        dialog.edit_selected()
        dialog.show_selected()
        assert len(env["boxes"]) == 2 and "no editor" in env["boxes"][0]
        (home / "CLAUDE.md").unlink()
        dialog._show()
        assert dialog.text.GetValue().startswith("Couldn't read this file")
    finally:
        dialog.Destroy()


def test_about_you_reads_in_the_background_with_the_sessions_folders(frame, env, monkeypatch):
    import threading
    from thechatplace import about_you
    from thechatplace.ui import main_frame
    _about_you_home(env)
    seen = {}
    real = about_you.collect

    def collect(cwds):
        seen["cwds"] = list(cwds)
        seen["thread"] = threading.current_thread()
        return real(cwds)
    monkeypatch.setattr(main_frame.about_you, "collect", collect)
    shown = []

    def modal(self, dialog):
        shown.append(dialog.kinds.GetString(0))
        dialog.reload()  # Reload reads again, also in the background
        assert pump(lambda: dialog.reload_btn.IsEnabled())
        dialog.Destroy()
    monkeypatch.setattr(main_frame.MainFrame, "_modal", modal)
    frame.on_about_you()
    assert env["feedback"][-1] == "Reading Claude's customization files…"
    assert pump(lambda: shown)
    assert seen["thread"] is not threading.main_thread()
    assert seen["cwds"] == ["C:\\G\\Repo", "C:\\G\\Scratch"]
    assert shown[0].startswith("Instructions, 1 item")
    assert env["feedback"][-1].startswith("Claude: Found: Instructions 1")
    labels = [i.GetItemLabel() for i in frame.GetMenuBar().GetMenu(frame.GetMenuBar().FindMenu("Tools")).GetMenuItems()]
    assert "What AI Knows &About You...\tCtrl+Shift+K" in labels


def test_about_you_says_so_when_reading_fails(frame, env, monkeypatch):
    from thechatplace.ui import main_frame

    def broken(cwds):
        raise RuntimeError("bad disk")
    monkeypatch.setattr(main_frame.about_you, "collect", broken)
    opened = []
    monkeypatch.setattr(main_frame.MainFrame, "_modal", lambda self, dialog: opened.append(dialog))
    frame.on_about_you()
    assert pump(lambda: "bad disk" in env["feedback"][-1])
    assert env["feedback"][-1] == "Couldn't read Claude customization files: bad disk"
    assert not opened


def test_about_you_provider_switch_discards_stale_results_and_recovers(frame, env):
    from thechatplace import about_you
    from thechatplace.ui.dialogs import AboutYouDialog
    home = _about_you_home(env)
    kinds = about_you.collect(home=home, user_home="")
    pending = []
    dialog = AboutYouDialog(frame, kinds, lambda done: done(kinds),
                            platform_paths.edit_file, platform_paths.show_in_folder,
                            env["copied"].append,
                            lambda provider, done: pending.append((provider, done)))
    try:
        dialog.provider.SetSelection(1)
        dialog._change_provider(None)
        assert pending[-1][0] == "codex"
        assert dialog.selected_item() is None
        assert not dialog.edit_btn.IsEnabled()
        assert dialog.text.GetValue() == ""
        dialog.provider.SetSelection(0)
        dialog._change_provider(None)
        pending[1][1](kinds)
        pending[0][1]([])
        assert dialog.selected_item().path == home / "CLAUDE.md"
        dialog.reload()
        pending[-1][1](None)
        assert dialog.reload_btn.IsEnabled()
        assert dialog.selected_item().path == home / "CLAUDE.md"
    finally:
        dialog.Destroy()


@windows_layout  # 510 is Windows' own measurement
def test_about_you_contents_keeps_room_on_a_short_screen(frame, env):
    """At 175% the dialog's inside is 510 high (892 pixels at 168 dpi), and
    Contents was left two lines tall there (#368)."""
    dialog = _dialog(frame, env, _about_you_home(env))
    try:
        dialog.SetClientSize(dialog.GetClientSize().width, 510)
        dialog.Layout()
        # Four lines, plus the box's own border.
        assert dialog.text.GetSize().height >= 4 * dialog.text.GetCharHeight() + 4
    finally:
        dialog.Destroy()


def test_about_you_lists_say_when_reading_or_unreadable(frame, env):
    from thechatplace import about_you
    from thechatplace.ui.dialogs import AboutYouDialog
    kinds = about_you.collect(home=_about_you_home(env), user_home="")
    pending = []
    dialog = AboutYouDialog(frame, kinds, lambda done: done(kinds),
                            platform_paths.edit_file, platform_paths.show_in_folder,
                            env["copied"].append,
                            lambda provider, done: pending.append(done))
    try:
        # Alt+V, since Copy Path has Alt+P.
        assert wx.Window.FindWindowByLabel("Pro&vider:", dialog) is not None
        assert wx.Window.FindWindowByLabel("&Provider:", dialog) is None
        dialog.provider.SetSelection(1)
        dialog._change_provider(None)
        # Empty while reading mustn't sound like nothing was found.
        assert dialog.kinds.GetStrings() == ["Reading…"]
        assert dialog.items.GetStrings() == ["Reading…"]
        assert pending[-1](None) is True
        assert dialog.kinds.GetStrings() == ["Couldn't read these files."]
        assert dialog.selected_item() is None and not dialog.edit_btn.IsEnabled()
        dialog.reload()
        assert dialog.kinds.GetStrings() == ["Reading…"]
        pending[-1](kinds)
        assert dialog.kinds.GetString(0).startswith("Instructions, 1 item")
        dialog.kinds.SetSelection(1)
        dialog._fill_items()
        assert dialog.items.GetStrings() == ["Nothing here yet."]
    finally:
        dialog.Destroy()


def _codex_window_session(frame):
    import dataclasses
    frame._list_timer.Stop()  # a refresh would replace the snapshot and drop this session
    first = frame._snapshot.sessions[0]
    codex = dataclasses.replace(first, key="codex-1", provider="codex", cwd="C:\\G\\CodexWork")
    frame._snapshot.sessions.append(codex)


def test_about_you_switches_to_codex_through_the_window(frame, env, monkeypatch):
    from thechatplace import about_you
    from thechatplace.ui import main_frame
    _about_you_home(env)
    _codex_window_session(frame)
    home = env["tmp"] / "codex"
    home.mkdir()
    (home / "AGENTS.md").write_text("# Synthetic Codex instructions\n", encoding="utf-8")
    seen = {}
    real = about_you.collect_codex

    def collect_codex(cwds):
        seen["cwds"] = list(cwds)
        return real(cwds)
    monkeypatch.setattr(main_frame.about_you, "collect_codex", collect_codex)
    shown = {}

    def modal(self, dialog):
        dialog.provider.SetSelection(1)
        dialog._change_provider(None)
        assert pump(lambda: dialog.reload_btn.IsEnabled())
        shown["row"] = dialog.items.GetString(0)
        shown["path"] = dialog.selected_item().path
        dialog.Destroy()
    monkeypatch.setattr(main_frame.MainFrame, "_modal", modal)
    frame.on_about_you()
    assert pump(lambda: shown)
    # Only the Codex sessions' folders, never the Claude ones.
    assert seen["cwds"] == ["C:\\G\\CodexWork"]
    assert shown["path"] == home / "AGENTS.md"
    assert env["feedback"][-1] == "Codex: Found: Instructions 1."


def test_about_you_codex_failure_is_said_unless_the_dialog_moved_on(frame, env, monkeypatch):
    from thechatplace.ui import main_frame
    _about_you_home(env)
    _codex_window_session(frame)

    def broken(cwds):
        raise RuntimeError("bad disk")
    monkeypatch.setattr(main_frame.about_you, "collect_codex", broken)
    read_about_you = main_frame.MainFrame._read_about_you
    shown = {}

    def modal(self, dialog):
        # Codex fails while it's still the provider shown: said, and Reload is back.
        dialog.provider.SetSelection(1)
        dialog._change_provider(None)
        assert pump(lambda: "bad disk" in env["feedback"][-1])
        assert dialog.reload_btn.IsEnabled()
        assert dialog.kinds.GetStrings() == ["Couldn't read these files."]
        # Switched back to Claude before Codex's failure came in: the dialog
        # turns it down (and the window then keeps quiet, checked below).
        env["feedback"].clear()
        loads = []
        monkeypatch.setattr(main_frame.MainFrame, "_read_about_you",
                            lambda self, cwds, done, provider="claude": loads.append(done))
        dialog.provider.SetSelection(1)
        dialog._change_provider(None)
        dialog.provider.SetSelection(0)
        dialog._change_provider(None)
        assert loads[0](None) is False
        shown["done"] = True
        dialog.Destroy()
    monkeypatch.setattr(main_frame.MainFrame, "_modal", modal)
    frame.on_about_you()
    assert pump(lambda: shown)
    monkeypatch.setattr(main_frame.MainFrame, "_read_about_you", read_about_you)
    # The window itself stays quiet about a failure the dialog no longer wants.
    env["feedback"].clear()
    calls = []
    frame._read_about_you([], lambda kinds: calls.append(kinds) or False, "codex")
    assert pump(lambda: calls) and calls == [None]
    assert not any("bad disk" in line for line in env["feedback"])


# -- Remote Control, easier to find (#96) ----------------------------------------------------


def test_a_remote_control_session_says_so_in_its_row():
    from thechatplace.sessions import SessionInfo
    info = SessionInfo(source="desktop", key="local_a", title="Work", cwd="/r", cli_session_id="c",
                       last_activity_ms=1, remote=True)
    assert ", Remote Control" in info.list_line(now_ms=1)
    info.remote = False
    assert "Remote Control" not in info.list_line(now_ms=1)


def test_turning_remote_control_on_shows_in_the_row_heading_and_view(frame, env, monkeypatch):
    select(frame, "Hub probe")
    frame.on_open_session()
    assert pump(lambda: frame._open is not None)
    monkeypatch.setattr(wx.Window, "FindFocus", staticmethod(lambda: frame.chat_list))
    monkeypatch.setattr(frame, "_choose", lambda title, prompt, choices, selection=None, **_:
                        choices.index("On for this session"))
    frame.on_remote_control()
    assert frame.session_heading.GetLabel().endswith(", Remote Control on.")
    assert any(r.startswith("Hub probe") and "Remote Control" in r
               for r in frame.session_list.GetStrings())
    # Still so after the next read, and in View, Show Sessions, Remote Control Sessions.
    frame.refresh_sessions(force=True)
    settle(frame)
    show_view(frame, "remote")
    settle(frame)
    assert [r.split(",")[0] for r in frame.session_list.GetStrings()] == ["Hub probe"]
    # Turning it off takes it out of the row.
    show_view(frame, "all")
    settle(frame)
    select(frame, "Hub probe")
    monkeypatch.setattr(frame, "_choose", lambda title, prompt, choices, selection=None, **_:
                        choices.index("Off for this session"))
    frame.on_remote_control()
    assert not any(r.startswith("Hub probe") and "Remote Control" in r
                   for r in frame.session_list.GetStrings())
    assert not frame.session_heading.GetLabel().endswith(", Remote Control on.")


def _hub_row(frame):
    return next(r for r in frame.session_list.GetStrings() if r.startswith("Hub probe"))


def test_with_only_the_default_on_a_row_says_remote_control_once_connected(frame, env):
    # Every row saying so would be noise when it's true of them all.
    frame.speech.remote_control = True
    frame.refresh_sessions(force=True)
    settle(frame)
    assert "Remote Control" not in _hub_row(frame)
    frame.store.update("own-1", bridge_session_id="cse_1")
    frame.refresh_sessions(force=True)
    settle(frame)
    assert "Remote Control" in _hub_row(frame)
    frame.speech.remote_control = False  # the default off: not used, so not said
    frame.refresh_sessions(force=True)
    settle(frame)
    assert "Remote Control" not in _hub_row(frame)


def test_a_linked_desktop_session_is_said_to_be_on_remote_control(frame, env, monkeypatch):
    add_desktop(env, "local_r", "cli-r", "Linked one", bridgeSessionIds=["cse_7"])
    add_transcript(env, "C:\\G\\Repo", "cli-r", [user_text("hi")])
    frame.refresh_sessions(force=True, resort=True)
    settle(frame)
    assert "Remote Control" in next(r for r in frame.session_list.GetStrings()
                                    if r.startswith("Linked one"))
    select(frame, "Linked one")
    frame.on_open_session()
    assert pump(lambda: frame._open is not None)
    assert frame.session_heading.GetLabel().endswith(
        ", on Remote Control in the desktop app.")
    # Its dialog says nothing more is needed, rather than offering to turn it on.
    monkeypatch.setattr(wx.Window, "FindFocus", staticmethod(lambda: frame.chat_list))
    asked = []
    monkeypatch.setattr(frame, "_choose", lambda title, prompt, choices, selection=None, **_:
                        asked.append((prompt, choices)))
    frame.on_remote_control()
    prompt, choices = asked[-1]
    assert "already on Remote Control" in prompt and "nothing more is needed" in prompt
    assert not any("to turn on Remote Control" in c for c in choices)


def test_desktop_remote_control_offers_only_what_can_work(frame, env, monkeypatch):
    # No transcript: Continue Here can't work, so only Open is offered; with
    # neither, it says why instead of showing an empty choice.
    add_desktop(env, "local_n", "cli-n", "No transcript")
    frame.refresh_sessions(force=True, resort=True)
    settle(frame)
    select(frame, "No transcript")
    monkeypatch.setattr(wx.Window, "FindFocus", staticmethod(lambda: frame.session_list))
    asked = []
    monkeypatch.setattr(frame, "_choose", lambda title, prompt, choices, selection=None, **_:
                        asked.append(choices))
    frame.on_remote_control()
    assert asked[-1] == ["Open it in the Claude desktop app, to turn on Remote Control there"]
    monkeypatch.setattr(type(frame._selected_session()), "can_open_in_claude",
                        property(lambda self: False))
    count = len(asked)
    frame.on_remote_control()
    assert len(asked) == count and "can't use Remote Control" in env["feedback"][-1]


def test_remote_control_is_on_the_session_menu(frame, monkeypatch):
    monkeypatch.setattr(wx.Window, "FindFocus", staticmethod(lambda: frame.session_list))
    for title in ("Hub probe", "Quiet one"):
        select(frame, title)
        menu, actions = frame._session_menu()
        assert "&Remote Control..." in _labels(menu)
        menu.Destroy()


def test_remote_control_for_a_desktop_session_offers_both_ways(frame, env, fake_runner,
                                                                monkeypatch):
    folder = env["tmp"] / "repo"
    folder.mkdir()
    add_desktop(env, "local_c", "cli-c", "Desktop work", cwd=str(folder))
    add_transcript(env, str(folder), "cli-c", [user_text("Earlier question")])
    frame.refresh_sessions(force=True, resort=True)
    settle(frame)
    select(frame, "Desktop work")
    monkeypatch.setattr(wx.Window, "FindFocus", staticmethod(lambda: frame.session_list))
    asked = []

    def choose(title, prompt, choices, selection=None, **_):
        asked.append((prompt, list(choices)))
        return next(i for i, c in enumerate(choices) if c.startswith("Open it in"))
    monkeypatch.setattr(frame, "_choose", choose)
    frame.on_remote_control()
    prompt, choices = asked[-1]
    assert "doesn't change" in prompt
    assert choices == ["Open it in the Claude desktop app, to turn on Remote Control there",
                       "Continue it here as a copy, with Remote Control on"]
    assert env["opened"][-1].startswith("claude://")
    # Continuing it here starts the copy on Remote Control from its first turn.
    monkeypatch.setattr(frame, "_choose", lambda title, prompt, choices, selection=None, **_:
                        choices.index("Continue it here as a copy, with Remote Control on"))
    from thechatplace.ui import dialogs

    class Fills(dialogs.NewSessionDialog):
        def ShowModal(self):
            self.message.SetValue("Carry on")
            return wx.ID_OK
    monkeypatch.setattr("thechatplace.ui.main_frame.NewSessionDialog", Fills)
    frame.on_remote_control()
    runner = fake_runner.instances[-1]
    new_id = runner.command[runner.command.index("--session-id") + 1]
    assert frame.store.get(new_id).remote_control == "on"
    assert runner.remote_control == {"name": "Desktop work (continued) (The Chat Place)",
                                     "reattach": ""}
    assert "starts on Remote Control" in env["feedback"][-1]
    # The desktop app's session is untouched.
    assert (env["desktop"] / "local_c" / "org" / "local_c.json").is_file()


def test_remote_control_for_a_desktop_session_cancelled_does_nothing(frame, env, monkeypatch):
    select(frame, "Quiet one")
    monkeypatch.setattr(wx.Window, "FindFocus", staticmethod(lambda: frame.session_list))
    monkeypatch.setattr(frame, "_choose", lambda title, prompt, choices, selection=None, **_: None)
    frame.on_remote_control()
    assert env["opened"] == [] and len(frame.store.all()) == 1


def test_ctrl_shift_b_opens_code_blocks_from_the_messages(frame, monkeypatch):
    calls = []
    monkeypatch.setattr(frame, "on_code_blocks", lambda: calls.append("blocks"))
    # AltGr arrives as Ctrl+Alt on Windows, so Ctrl+Alt+Shift+B must do nothing.
    for focus, shift, alt in ((frame.chat_list, True, False), (frame.chat_list, False, False),
                              (frame.session_list, True, False), (frame.chat_list, True, True)):
        monkeypatch.setattr(wx.Window, "FindFocus", staticmethod(lambda f=focus: f))
        event = wx.KeyEvent(wx.wxEVT_CHAR_HOOK)
        event.SetKeyCode(ord("B"))
        event.SetControlDown(True)
        event.SetShiftDown(shift)
        event.SetAltDown(alt)
        frame._on_char_hook(event)
    assert calls == ["blocks"]  # only Ctrl+Shift+B, only in the messages
    menu = frame._message_menu()
    labels = [i.GetItemLabel() for i in menu.GetMenuItems()]
    menu.Destroy()
    assert "Code &Blocks...\tCtrl+Shift+B" in labels


# -- coming back with a dialog open (#103) ---------------------------------------------------


class _FakeModal(wx.Dialog):
    raised = 0
    enabled = True

    def IsModal(self):
        return True

    def IsEnabled(self):
        return self.enabled

    def Raise(self):
        self.raised += 1


def _activate(frame, monkeypatch, active=True):
    """Through the frame's own event handling, so a lost Bind fails the test.
    The fix runs from a timer, which a hidden test window never fires, so the
    timer runs at once here; the real one is checked by hand (#103)."""
    from thechatplace.ui import main_frame
    timers = []
    monkeypatch.setattr(main_frame.wx, "CallLater",
                        lambda ms, fn, *a: timers.append(ms) or fn(*a))
    event = wx.ActivateEvent(wx.wxEVT_ACTIVATE, active)
    event.SetEventObject(frame)
    frame.GetEventHandler().ProcessEvent(event)
    return timers


@pytest.fixture
def behind_a_dialog(frame, monkeypatch):
    """The main window active but disabled, as it is behind a modal dialog."""
    monkeypatch.setattr(wx, "GetActiveWindow", lambda: frame)
    monkeypatch.setattr(frame, "IsEnabled", lambda: False)
    popups = []
    monkeypatch.setattr(platform_paths, "bring_last_popup_forward",
                        lambda hwnd: popups.append(hwnd) and False)
    return popups


def test_coming_back_to_the_main_window_brings_its_dialog_forward(frame, behind_a_dialog,
                                                                 monkeypatch):
    dialog = _FakeModal(frame)
    try:
        # A timer, which a native message box's loop still runs; CallAfter wouldn't.
        assert _activate(frame, monkeypatch) == [1]
        assert behind_a_dialog == [frame.GetHandle()]  # Windows asked first
        assert dialog.raised == 1  # and wx's own dialog when Windows had none
        _activate(frame, monkeypatch, active=False)  # leaving: nothing to do
        assert dialog.raised == 1
    finally:
        dialog.Destroy()


def test_with_a_dialog_over_a_dialog_the_inner_one_comes_forward(frame, behind_a_dialog,
                                                                 monkeypatch):
    outer, inner = _FakeModal(frame), _FakeModal(frame)
    outer.enabled = False  # disabled under the inner one
    try:
        _activate(frame, monkeypatch)
        assert (outer.raised, inner.raised) == (0, 1)
    finally:
        inner.Destroy()
        outer.Destroy()


def test_when_windows_finds_the_popup_wx_isnt_asked(frame, behind_a_dialog, monkeypatch):
    monkeypatch.setattr(platform_paths, "bring_last_popup_forward", lambda hwnd: True)
    dialog = _FakeModal(frame)
    try:
        _activate(frame, monkeypatch)
        assert dialog.raised == 0  # a native message box, say, came forward
    finally:
        dialog.Destroy()


def test_nothing_happens_unless_the_disabled_main_window_is_active(frame, monkeypatch):
    calls = []
    monkeypatch.setattr(platform_paths, "bring_last_popup_forward",
                        lambda hwnd: calls.append(hwnd) or True)
    dialog = _FakeModal(frame)
    try:
        # The dialog came forward properly (or you switched away again).
        monkeypatch.setattr(wx, "GetActiveWindow", lambda: dialog)
        monkeypatch.setattr(frame, "IsEnabled", lambda: False)
        _activate(frame, monkeypatch)
        # No dialog at all: the main window is enabled; wx restores its focus.
        monkeypatch.setattr(wx, "GetActiveWindow", lambda: frame)
        monkeypatch.setattr(frame, "IsEnabled", lambda: True)
        _activate(frame, monkeypatch)
        assert calls == [] and dialog.raised == 0
    finally:
        dialog.Destroy()


def test_activation_is_still_skipped_for_wx(frame):
    event = wx.ActivateEvent(wx.wxEVT_ACTIVATE, True)
    frame._on_activate(event)
    assert event.GetSkipped()  # wx still restores the last focus itself


def test_ungrouped_shows_sessions_in_no_group_yours_or_the_desktop_apps(frame, env):
    quiet = next(s for s in frame._snapshot.sessions if s.title == "Quiet one")
    prefs = {"preferences": {"epitaxyPrefs": {"dframe-group-scopes": {"a/o": {
        "groups": [{"id": "cg-1", "name": "IDT"}],
        "assignments": {f"code:{quiet.key}": "cg-1"}}}}}}
    (env["desktop"] / "a" / "o").mkdir(parents=True, exist_ok=True)
    (env["desktop"].parent / "claude_desktop_config.json").write_text(json.dumps(prefs),
                                                                      encoding="utf-8")
    frame.groups.create("Work")
    frame.groups.add("Work", "own:own-1")
    frame.refresh_sessions(force=True)
    settle(frame)
    show_view(frame, "ungrouped")
    settle(frame)
    assert [r.split(",")[0] for r in frame.session_list.GetStrings()] == ["Blocked one"]
    assert frame.session_list_description == "ungrouped, 1 of 3"
    # Taken out of its group, it's ungrouped again.
    frame.groups.remove("Work", "own:own-1")
    frame.refresh_sessions(force=True)
    settle(frame)
    assert sorted(r.split(",")[0] for r in frame.session_list.GetStrings()) == [
        "Blocked one", "Hub probe"]
    assert frame._current_filter().cleared_in(sf.GROUP) == {sf.group_id("Work"),
                                                             sf.group_id("IDT")}


def test_filing_a_session_takes_it_out_of_ungrouped(frame, env, monkeypatch):
    # With only Ungrouped ticked, Work is cleared: a group made later would
    # start ticked, as every new item does (#548).
    frame.groups.create("Work")
    show_view(frame, "ungrouped")
    settle(frame)
    assert len(_titles(frame)) == 3  # nothing is in a group yet
    index = select(frame, "Quiet one")
    next_title = frame.session_list.GetString(index + 1).split(",")[0] \
        if index + 1 < frame.session_list.GetCount() else None
    monkeypatch.setattr(wx.Window, "FindFocus", staticmethod(lambda: frame.session_list))
    monkeypatch.setattr(frame, "_choose", lambda title, prompt, choices, **_: 0)  # Work
    frame.on_add_to_group()
    assert env["feedback"][-1] == "Added Quiet one to Work."
    assert "Quiet one" not in _titles(frame)
    if next_title:
        assert frame.session_list.GetStringSelection().startswith(next_title)


# -- status views and the session list's columns (#134) --------------------------------------


def _session(frame, title):
    return next(s for s in frame._snapshot.sessions if s.title == title)


def test_filtering_by_status_keeps_you_on_the_same_session(frame, env):
    from thechatplace.sessions import WORKING
    _session(frame, "Quiet one").state = WORKING
    _session(frame, "Hub probe").unread = True
    select(frame, "Hub probe")
    show_view(frame, "idle")
    assert _titles(frame) == ["Hub probe"]
    assert frame.session_list.GetStringSelection().startswith("Hub probe")
    assert frame.session_list_description == "idle, 1 of 3"
    show_view(frame, "new_reply")
    assert _titles(frame) == ["Hub probe"]
    assert frame.session_list_description == "with a new reply, 1 of 3"
    show_view(frame, "working")
    assert _titles(frame) == ["Quiet one"]
    assert speech.SpeechSettings.load().session_filter["status"] == [
        "idle", "needs_you"]
    show_view(frame, "all")
    assert frame.session_list.GetCount() == 3


def test_session_list_columns_reorder_the_rows_at_once_and_are_remembered(frame, env,
                                                                         monkeypatch):
    from thechatplace.ui import main_frame
    select(frame, "Blocked one")
    seen = {}

    class Chooses:
        def __init__(self, parent, fields, sample, say):
            seen["fields"], seen["sample"] = list(fields), sample

        def ShowModal(self):
            return wx.ID_OK

        def fields(self):
            return ["status", "title"]

        def Destroy(self):
            pass
    monkeypatch.setattr(main_frame, "SessionColumnsDialog", Chooses)
    frame.on_session_columns()
    assert seen["sample"].title == "Blocked one"  # the preview shows the selected session
    assert seen["fields"][:5] == ["title", "provider", "charged", "cost", "folder"]
    assert frame.session_list.GetStringSelection() == "needs you: Pick a name, Blocked one"
    assert sorted(frame.session_list.GetStrings()) == [
        "idle, Hub probe", "idle, Quiet one", "needs you: Pick a name, Blocked one"]
    assert env["feedback"][-1] == ("Session list columns saved. Each session reads: "
                                   "Status, Title.")
    assert speech.SpeechSettings.load().session_fields == ["status", "title"]
    # A refresh keeps them.
    frame.refresh_sessions(force=True, resort=True)
    settle(frame)
    assert frame.session_list.GetStringSelection() == "needs you: Pick a name, Blocked one"
    frame.on_session_columns()  # the same again
    assert env["feedback"][-1] == "Session list columns unchanged."


def _choose_columns(monkeypatch, fields):
    from thechatplace.ui import main_frame

    class Chooses:
        def __init__(self, *a):
            pass

        def ShowModal(self):
            return wx.ID_OK

        def fields(self):
            return list(fields)

        def Destroy(self):
            pass
    monkeypatch.setattr(main_frame, "SessionColumnsDialog", Chooses)


def test_moving_only_last_activity_still_rewrites_the_row_you_are_on(frame, env,
                                                                     monkeypatch):
    # A row differing only in its age is normally left alone (a clock tick);
    # a change of columns is not one.
    from thechatplace.sessions import DEFAULT_FIELDS
    select(frame, "Blocked one")
    monkeypatch.setattr(wx.Window, "FindFocus", staticmethod(lambda: frame.session_list))
    _choose_columns(monkeypatch, ["activity"] + [f for f in DEFAULT_FIELDS if f != "activity"])
    frame.on_session_columns()
    assert frame.session_list.GetStringSelection().startswith("active ")
    _choose_columns(monkeypatch, [f for f in DEFAULT_FIELDS if f != "activity"])
    frame.on_session_columns()
    assert "active " not in frame.session_list.GetStringSelection()


def test_columns_that_cannot_be_saved_say_so_and_still_apply(frame, env, monkeypatch):
    select(frame, "Blocked one")
    _choose_columns(monkeypatch, ["status", "title"])

    def fails(*a, **k):
        raise OSError("disk full")
    monkeypatch.setattr(frame.speech, "save", fails)
    frame.on_session_columns()
    assert frame.session_list.GetStringSelection() == "needs you: Pick a name, Blocked one"
    assert "couldn't be saved" in env["feedback"][-1] and "disk full" in env["feedback"][-1]
    assert not any(said.startswith("Session list columns saved") for said in env["feedback"])


def test_session_list_columns_cancel_changes_nothing(frame, env, monkeypatch):
    from thechatplace.ui import main_frame
    before = list(frame.session_list.GetStrings())

    class Cancels:
        def __init__(self, *a):
            pass

        def ShowModal(self):
            return wx.ID_CANCEL

        def fields(self):
            raise AssertionError("not asked after Cancel")

        def Destroy(self):
            pass
    monkeypatch.setattr(main_frame, "SessionColumnsDialog", Cancels)
    frame.on_session_columns()
    assert list(frame.session_list.GetStrings()) == before
    assert frame.speech.session_fields[0] == "title"


def _columns_dialog(frame, fields=None, sample=None):
    from thechatplace.sessions import DEFAULT_FIELDS
    from thechatplace.ui.dialogs import SessionColumnsDialog
    said = []
    dialog = SessionColumnsDialog(frame, fields or DEFAULT_FIELDS,
                                  sample or _session(frame, "Blocked one"), said.append)
    focused = []
    for name in ("shown", "available"):
        control = getattr(dialog, name)
        control.SetFocus = lambda n=name: focused.append(n)
    return dialog, said, focused


def _key(dialog, monkeypatch, focus, code, alt=False):
    monkeypatch.setattr(wx.Window, "FindFocus", staticmethod(lambda: focus))
    event = wx.KeyEvent(wx.wxEVT_CHAR_HOOK)
    event.SetKeyCode(code)
    event.SetAltDown(alt)
    dialog._on_char_hook(event)


def test_columns_dialog_tabs_in_reading_order_and_says_enter_adds(frame):
    """#860: Tab goes round in reading order: Available, Add, Shown, the
    buttons for Shown, the preview, OK, Cancel (Add came after Shown, though
    it acts on Available). Focus still starts on Shown. Enter in Available adds (a Mac has no
    Alt+A), and its description says so, as a hint after its name. The same
    dialog is Session List, Message List and Express Columns."""
    from thechatplace.ui.a11y import _list_accessible
    dialog, _said, _focused = _columns_dialog(frame)
    try:
        order = tab_order(dialog)
        assert order[:3] == [dialog.available, dialog.add_btn, dialog.shown]
        assert order[3:9] == [dialog.remove_btn, dialog.up_btn, dialog.down_btn,
                              dialog.top_btn, dialog.bottom_btn, dialog.reset_btn]
        # OK and Cancel last (GTK puts Cancel first, OK last).
        assert {w.GetId() for w in order[-2:]} == {wx.ID_OK, wx.ID_CANCEL}
        # Each list's label just before it, so its Alt key still reaches it.
        children = list(dialog.GetChildren())
        for start, box in (("Available", dialog.available), ("Shown", dialog.shown)):
            label = next(w for w in children if isinstance(w, wx.StaticText)
                         and w.GetLabelText().startswith(start))
            assert children.index(box) == children.index(label) + 1
        if wx.Platform == "__WXMSW__":  # MSAA's description; AXHelp and ATK elsewhere
            accessible = _list_accessible(dialog.available)
            assert accessible.GetDescription(0) == (wx.ACC_OK, "Enter adds one")
            assert dialog.available.GetName() != "Enter adds one"
    finally:
        dialog.Destroy()


def test_columns_dialog_moves_says_where_and_stays_on_the_column(frame, monkeypatch):
    dialog, said, focused = _columns_dialog(frame)
    try:
        assert dialog.shown.GetString(0) == "Title"
        # Started (#209) and Last message (#146) aren't shown by default;
        # Charged to (#658) is, just after Provider, and Cost (#692) after it.
        assert list(dialog.available.GetStrings()) == [
            "Started (when the session began)", "Last message"]
        assert dialog.preview.GetValue().startswith("Blocked one, Claude, ")
        dialog.shown.SetSelection(5)  # Status
        dialog.move_to_end(top=True)
        assert said[-1] == "Status moved to top, 1 of 13."
        assert dialog.fields()[:4] == ["status", "title", "provider", "charged"]
        assert dialog.shown.GetSelection() == 0 and focused[-1] == "shown"
        assert dialog.preview.GetValue().startswith("needs you: Pick a name, Blocked one")
        dialog.move(-1)
        assert said[-1] == "Status is already at the top."
        dialog.move(1)
        assert said[-1] == "Status moved down, 2 of 13." and dialog.shown.GetSelection() == 1
        dialog.move_to_end(top=False)
        assert said[-1] == "Status moved to bottom, 13 of 13."
        assert dialog.fields()[-1] == "status" and dialog.shown.GetSelection() == 12
        dialog.move(1)
        assert said[-1] == "Status is already at the bottom."
        # The keys do the same, in the Shown list only.
        _key(dialog, monkeypatch, dialog.shown, wx.WXK_HOME, alt=True)
        assert said[-1] == "Status moved to top, 1 of 13."
        _key(dialog, monkeypatch, dialog.shown, wx.WXK_DOWN, alt=True)
        assert said[-1] == "Status moved down, 2 of 13."
        _key(dialog, monkeypatch, dialog.shown, wx.WXK_UP, alt=True)
        _key(dialog, monkeypatch, dialog.shown, wx.WXK_END, alt=True)
        assert dialog.fields()[-1] == "status"
        count = len(said)
        _key(dialog, monkeypatch, dialog.available, wx.WXK_UP, alt=True)
        assert len(said) == count  # not in Available
    finally:
        dialog.Destroy()


def test_columns_dialog_add_remove_and_reset(frame, monkeypatch):
    dialog, said, focused = _columns_dialog(frame, ["title", "status"])
    try:
        assert dialog.available.GetString(0) == "Provider (Claude, Codex, Copilot or Muse Code)"
        dialog.shown.SetSelection(0)
        _key(dialog, monkeypatch, dialog.shown, wx.WXK_DELETE)
        assert said[-1] == "Title removed. 1 column shown."
        assert dialog.fields() == ["status"] and focused[-1] == "shown"
        _key(dialog, monkeypatch, dialog.shown, wx.WXK_BACK)  # a Mac's Delete key
        assert said[-1] == "At least one column has to be shown."  # the last one stays
        assert dialog.fields() == ["status"]
        assert dialog.available.GetString(0) == "Title"  # back in catalog order
        dialog.available.SetSelection(0)
        _key(dialog, monkeypatch, dialog.available, wx.WXK_RETURN)  # Enter adds
        assert said[-1] == "Title added, 2 of 2."
        assert dialog.fields() == ["status", "title"]
        assert focused[-1] == "available"  # stays, to add more
        assert dialog.shown.GetSelection() == 1  # on what it added
        assert dialog.available.GetString(0) == "Provider (Claude, Codex, Copilot or Muse Code)"
        dialog.reset()
        assert said[-1] == "Columns reset to the default: 13 shown, title first."
        assert dialog.fields()[0] == "title" and len(dialog.fields()) == 13
        assert list(dialog.available.GetStrings()) == [
            "Started (when the session began)", "Last message"]
        dialog.shown.SetSelection(dialog.fields().index("provider"))
        dialog.remove()
        assert said[-1] == "Provider removed. 12 columns shown."
        dialog.available.SetSelection(0)
        dialog.add()
        assert said[-1] == "Provider added, 13 of 13."
        dialog.available.SetSelection(0)
        dialog.add()
        assert said[-1] == "Started added, 14 of 14."
        # Adding the last one left moves you to Shown, on it.
        dialog.available.SetSelection(0)
        focused.clear()
        dialog.add()
        assert said[-1] == "Last message added, 15 of 15."
        assert focused[-1] == "shown" and dialog.shown.GetSelection() == 14
        assert list(dialog.available.GetStrings()) == ["Every column is shown."]
        dialog.add()
        assert said[-1] == "Every column is shown already."
    finally:
        dialog.Destroy()


def test_columns_dialog_drops_unknown_columns_and_names_its_controls(frame):
    dialog, said, focused = _columns_dialog(frame, ["from_the_future", "status"])
    try:
        assert dialog.fields() == ["status"]
        assert dialog.shown.GetName() == "Shown columns, in the order they're read"
        assert dialog.available.GetName() == "Available columns"
        assert dialog.preview.GetName() == "Preview of the selected session's line"
        assert dialog.GetEscapeId() == wx.ID_CANCEL
    finally:
        dialog.Destroy()


def test_columns_preview_has_a_sample_when_nothing_is_selected(frame, env, monkeypatch):
    from thechatplace.ui import main_frame
    monkeypatch.setattr(frame, "_selected_session", lambda: None)
    seen = {}

    class Looks:
        def __init__(self, parent, fields, sample, say):
            seen["line"] = sample.list_line(fields=fields)

        def ShowModal(self):
            return wx.ID_CANCEL

        def Destroy(self):
            pass
    monkeypatch.setattr(main_frame, "SessionColumnsDialog", Looks)
    frame.on_session_columns()
    assert seen["line"].startswith("Example session, Claude, Claude subscription, Example, needs you: Choose a version "
                                   "number, new reply, active 2 minutes ago")


# -- saved prompts (#131) -------------------------------------------------------------


class _FakePromptEdit:
    """Stands in for the New/Edit Prompt dialog: answers come from ``answers``
    in turn, None meaning Cancel."""
    answers = []
    asked = []

    def __init__(self, parent, title, name="", text="", focus_name=None):
        _FakePromptEdit.asked.append((title, name, text))
        _FakePromptEdit.focus_name = focus_name

    def ShowModal(self):
        self._answer = _FakePromptEdit.answers.pop(0)
        return wx.ID_CANCEL if self._answer is None else wx.ID_OK

    def values(self):
        return self._answer

    def Destroy(self):
        pass


class _FakeNameEntry:
    """wx.TextEntryDialog for Send and Save as Prompt: ``answers`` in turn,
    None meaning Cancel; what it was offered is kept in ``offered``."""
    answers = []
    offered = []

    def __init__(self, parent, prompt, title, value=""):
        _FakeNameEntry.offered.append(value)

    def SetMaxLength(self, n):
        _FakeNameEntry.max_length = n

    def ShowModal(self):
        self._answer = _FakeNameEntry.answers.pop(0)
        return wx.ID_CANCEL if self._answer is None else wx.ID_OK

    def GetValue(self):
        return self._answer

    def Destroy(self):
        pass


@pytest.fixture
def name_entry(monkeypatch):
    from thechatplace.ui import main_frame
    _FakeNameEntry.answers, _FakeNameEntry.offered = [], []
    monkeypatch.setattr(main_frame.wx, "TextEntryDialog", _FakeNameEntry)
    return _FakeNameEntry


def _press_enter(frame, monkeypatch, focus, ctrl=True, shift=False):
    monkeypatch.setattr(wx.Window, "FindFocus", staticmethod(lambda: focus))
    event = wx.KeyEvent(wx.wxEVT_CHAR_HOOK)
    event.SetKeyCode(wx.WXK_RETURN)
    event.SetControlDown(ctrl)
    event.SetShiftDown(shift)
    frame._on_char_hook(event)


def test_prompts_are_kept_in_the_apps_own_folder(frame, env):
    assert frame.prompts.path == env["tmp"] / "appdata" / "prompts.json"


def test_prompts_dialog_new_edit_move_delete_and_use(frame, env, monkeypatch):
    from thechatplace.ui import dialogs
    monkeypatch.setattr(dialogs, "PromptEditDialog", _FakePromptEdit)
    _FakePromptEdit.asked = []
    said = []
    dialog = dialogs.PromptsDialog(frame, frame.prompts, said.append)
    try:
        assert list(dialog.list.GetStrings()) == ["No prompts yet. New makes one."]
        assert dialog.list.GetName() == "Prompts, 0"
        dialog.on_delete()  # nothing to delete: says so, changes nothing
        assert "no prompt to delete" in env["boxes"][-1]

        # New, refused for an empty name, asked again keeping the text.
        _FakePromptEdit.answers = [("", "Review the change"), ("Review", "Review the change")]
        dialog.on_new()
        assert "needs a name" in env["boxes"][-1]
        assert _FakePromptEdit.asked[-1] == ("New Prompt", "", "Review the change")
        assert _FakePromptEdit.focus_name is True  # asked again at the field at fault
        assert frame.prompts.names() == ["Review"]
        assert said[-1] == "Prompt saved: Review."
        assert dialog.list.GetName() == "Prompts, 1"
        assert dialog.text.GetValue() == "Review the change"

        _FakePromptEdit.answers = [("Tests", "Run the tests\nand fix them")]
        dialog.on_new()
        _FakePromptEdit.answers = [("Plan", "Make a plan")]
        dialog.on_new()
        assert frame.prompts.names() == ["Review", "Tests", "Plan"]
        assert dialog.list.GetSelection() == 2  # the new one is selected

        # Cancel in New changes nothing.
        _FakePromptEdit.answers = [None]
        dialog.on_new()
        assert frame.prompts.names() == ["Review", "Tests", "Plan"]

        # Edit starts from the selected prompt, and keeps its place.
        dialog.list.SetSelection(1)
        _FakePromptEdit.answers = [("Tests", "Run all the tests")]
        dialog.on_edit()
        assert _FakePromptEdit.asked[-1] == ("Edit Prompt", "Tests",
                                             "Run the tests\nand fix them")
        assert frame.prompts.get(1).text == "Run all the tests"
        assert dialog.list.GetSelection() == 1

        # Move Up, and already first.
        dialog.on_move(-1)
        assert frame.prompts.names() == ["Tests", "Review", "Plan"]
        assert said[-1] == "Moved up: Tests, 1 of 3."
        assert dialog.list.GetSelection() == 0
        dialog.on_move(-1)
        assert said[-1] == "Tests is already first."

        # Delete asks first (No keeps it), and the next prompt takes its place.
        monkeypatch.setattr(wx, "MessageBox",
                            lambda *a, **k: env["boxes"].append(a[0]) or wx.NO)
        dialog.on_delete()
        assert env["boxes"][-1] == "Delete the prompt Tests?"
        assert len(frame.prompts) == 3
        monkeypatch.setattr(wx, "MessageBox", lambda *a, **k: wx.YES)
        dialog.on_delete()
        assert frame.prompts.names() == ["Review", "Plan"]
        assert said[-1] == "Prompt deleted: Tests."
        assert dialog.list.GetStringSelection() == "Review"
        dialog.list.SetSelection(1)
        dialog.on_delete()  # the last one: the one before it is selected
        assert dialog.list.GetStringSelection() == "Review"

        # Use chooses the selected prompt and closes.
        ended = []
        monkeypatch.setattr(dialog, "EndModal", ended.append)
        dialog.on_use()
        assert ended == [wx.ID_OK] and dialog.chosen.name == "Review"
        # Saved as they're made.
        from thechatplace.prompts import PromptStore
        assert PromptStore(frame.prompts.path).names() == ["Review"]
    finally:
        dialog.Destroy()


def test_prompts_dialog_keys(frame, monkeypatch):
    from thechatplace.ui import dialogs
    frame.prompts.add("Review", "Review it")
    dialog = dialogs.PromptsDialog(frame, frame.prompts, lambda text: None)
    try:
        assert dialog.GetEscapeId() == wx.ID_CANCEL
        assert dialog.use_btn.GetId() == wx.ID_OK  # the default: Enter is Use
        assert dialog.text.GetName() == "Prompt text" and not dialog.text.IsEditable()
        calls = []
        monkeypatch.setattr(dialog, "on_use", lambda: calls.append("use"))
        monkeypatch.setattr(dialog, "on_delete", lambda: calls.append("delete"))
        for key in (wx.WXK_RETURN, wx.WXK_DELETE):
            event = wx.KeyEvent(wx.wxEVT_KEY_DOWN)
            event.SetKeyCode(key)
            dialog._on_list_key(event)
        assert calls == ["use", "delete"]
    finally:
        dialog.Destroy()


def test_prompt_edit_dialog_is_named_and_ctrl_enter_saves(frame, monkeypatch):
    from thechatplace.ui.dialogs import PromptEditDialog
    dialog = PromptEditDialog(frame, "Edit Prompt", "Review", "Line one\nLine two")
    try:
        assert dialog.name.GetName() == "Prompt name"
        assert dialog.text.GetName() == "Prompt text"
        assert dialog.values() == ("Review", "Line one\nLine two")
        ended = []
        monkeypatch.setattr(dialog, "EndModal", ended.append)
        event = wx.KeyEvent(wx.wxEVT_CHAR_HOOK)
        event.SetKeyCode(wx.WXK_RETURN)
        event.SetControlDown(True)
        dialog._on_key(event)
        assert ended == [wx.ID_OK]
    finally:
        dialog.Destroy()


class _UsesPrompt:
    """PromptsDialog that picks the first prompt, as Use would."""
    use_refused = None

    def __init__(self, parent, store, say, use_refused=""):
        _UsesPrompt.use_refused = use_refused
        self.chosen = store.get(0)

    def ShowModal(self):
        return wx.ID_OK

    def Destroy(self):
        pass


def test_use_puts_the_prompt_in_the_reply_box(frame, env, monkeypatch):
    from thechatplace.ui import main_frame
    monkeypatch.setattr(main_frame, "PromptsDialog", _UsesPrompt)
    frame.prompts.add("Review", "Review the change.")
    select(frame, "Hub probe")
    frame.on_open_session()
    frame.on_prompts()
    assert _UsesPrompt.use_refused == ""
    assert frame.reply_text.GetValue() == "Review the change."
    assert frame.reply_text.GetInsertionPoint() == len("Review the change.")
    assert env["feedback"][-1] == "Inserted the prompt Review."
    # With something typed, it goes in at the cursor.
    frame.reply_text.SetValue("Hi. Thanks.")
    frame.reply_text.SetInsertionPoint(4)
    frame.on_prompts()
    assert frame.reply_text.GetValue() == "Hi. Review the change.Thanks."


def test_use_says_why_not_without_one_of_our_sessions(frame, env, monkeypatch):
    from thechatplace.ui import main_frame
    monkeypatch.setattr(main_frame, "PromptsDialog", _UsesPrompt)
    frame.prompts.add("Review", "Review the change.")
    frame.on_prompts()  # nothing loaded
    assert "Load one of The Chat Place's own sessions" in _UsesPrompt.use_refused
    select(frame, "Quiet one")
    frame.on_open_session()
    frame.on_prompts()
    assert "only reads" in _UsesPrompt.use_refused
    assert "only reads" in env["feedback"][-1]  # and nothing was put anywhere


def test_ctrl_shift_enter_saves_the_message_as_a_prompt_and_sends_it(
        frame, env, fake_runner, monkeypatch, name_entry):
    select(frame, "Hub probe")
    frame.on_open_session()
    frame.reply_text.SetValue("Please review the tests and fix what fails\nThanks")
    name_entry.answers = ["Fix tests"]
    _press_enter(frame, monkeypatch, frame.reply_text, shift=True)
    assert name_entry.offered == ["Please review the tests and fix"]  # its first words
    assert frame.prompts.names() == ["Fix tests"]
    assert frame.prompts.get(0).text == "Please review the tests and fix what fails\nThanks"
    runner = fake_runner.instances[0]
    assert runner.prompt == "Please review the tests and fix what fails\nThanks"
    assert frame.reply_text.GetValue() == ""
    assert env["feedback"][-2] == "Prompt saved: Fix tests."
    assert env["feedback"][-1].startswith("Sent to Hub probe:")


def test_ctrl_shift_enter_cancelled_neither_saves_nor_sends(
        frame, env, fake_runner, monkeypatch, name_entry):
    select(frame, "Hub probe")
    frame.on_open_session()
    frame.reply_text.SetValue("Keep me")
    name_entry.answers = [None]
    _press_enter(frame, monkeypatch, frame.reply_text, shift=True)
    assert fake_runner.instances == [] and len(frame.prompts) == 0
    assert frame.reply_text.GetValue() == "Keep me"
    assert env["feedback"][-1] == "Not saved or sent."


def test_ctrl_shift_enter_asks_again_for_a_taken_name(
        frame, env, fake_runner, monkeypatch, name_entry):
    frame.prompts.add("Review", "Older")
    select(frame, "Hub probe")
    frame.on_open_session()
    frame.reply_text.SetValue("Review")
    name_entry.answers = ["review", "Review again"]
    frame.on_send_and_save()
    assert name_entry.offered == ["Review (2)", "review"]  # unique first, then what you typed
    assert "already a prompt called Review" in env["boxes"][-1]
    assert frame.prompts.names() == ["Review", "Review again"]
    assert fake_runner.instances[0].prompt == "Review"


def test_ctrl_shift_enter_that_cannot_save_does_not_send(
        frame, env, fake_runner, monkeypatch, name_entry):
    select(frame, "Hub probe")
    frame.on_open_session()
    frame.reply_text.SetValue("Important")

    def fail():
        raise OSError("disk full")
    monkeypatch.setattr(frame.prompts, "save", fail)
    name_entry.answers = ["Important"]
    frame.on_send_and_save()
    assert fake_runner.instances == [] and frame.reply_text.GetValue() == "Important"
    assert "disk full" in env["boxes"][-1] and "wasn't sent" in env["boxes"][-1]


def test_ctrl_shift_enter_with_nothing_typed_is_send(frame, env, fake_runner, monkeypatch,
                                                     name_entry):
    select(frame, "Hub probe")
    frame.on_open_session()
    frame.on_send_and_save()
    assert name_entry.offered == []  # not asked
    assert env["feedback"][-1] == "Type a message first."


def test_ctrl_enter_still_just_sends(frame, env, fake_runner, monkeypatch, name_entry):
    select(frame, "Hub probe")
    frame.on_open_session()
    frame.reply_text.SetValue("Plain send")
    _press_enter(frame, monkeypatch, frame.reply_text)
    assert name_entry.offered == [] and len(frame.prompts) == 0
    assert fake_runner.instances[0].prompt == "Plain send"


@msaa
def test_prompts_list_says_how_many_to_jaws_and_nvda(frame):
    from thechatplace.ui import dialogs
    frame.prompts.add("Review", "Review it")
    dialog = dialogs.PromptsDialog(frame, frame.prompts, lambda text: None)
    try:
        assert dialog.list.GetAccessible().GetName(0) == (wx.ACC_OK, "Prompts, 1")
        frame.prompts.add("Plan", "Plan it")
        dialog._fill(1)
        assert dialog.list.GetAccessible().GetName(0) == (wx.ACC_OK, "Prompts, 2")
    finally:
        dialog.Destroy()


def test_prompt_editor_keeps_what_was_typed_when_the_save_fails(frame, env, monkeypatch):
    from thechatplace.ui import dialogs
    monkeypatch.setattr(dialogs, "PromptEditDialog", _FakePromptEdit)
    _FakePromptEdit.asked = []
    dialog = dialogs.PromptsDialog(frame, frame.prompts, lambda text: None)
    try:
        def fail():
            raise OSError("disk full")
        monkeypatch.setattr(frame.prompts, "save", fail)
        _FakePromptEdit.answers = [("Long", "A long prompt"), None]
        dialog.on_new()
        assert "disk full" in env["boxes"][-1]
        assert _FakePromptEdit.asked[-1] == ("New Prompt", "Long", "A long prompt")
        assert len(frame.prompts) == 0
    finally:
        dialog.Destroy()


def test_ctrl_shift_enter_whose_send_fails_says_the_prompt_is_saved(
        frame, env, fake_runner, monkeypatch, name_entry):
    select(frame, "Hub probe")
    frame.on_open_session()
    monkeypatch.setattr(platform_paths, "find_claude",
                        lambda: platform_paths.ClaudeLookup(None, reason="No Claude Code."))
    frame.reply_text.SetValue("Important")
    name_entry.answers = ["Important"]
    frame.on_send_and_save()
    assert fake_runner.instances == [] and frame.prompts.names() == ["Important"]
    assert "No Claude Code." in env["boxes"][-1]
    assert env["feedback"][-1] == key_name("The prompt Important is saved; press Ctrl+Enter to send.")


def test_ctrl_shift_enter_when_the_reply_changes_meanwhile(
        frame, env, fake_runner, monkeypatch, name_entry):
    select(frame, "Hub probe")
    frame.on_open_session()
    frame.reply_text.SetValue("Mine")

    class GivesBack(_FakeNameEntry):
        def ShowModal(self):
            frame.reply_text.SetValue("Queued one\n\nMine")  # a queued send given back
            return super().ShowModal()
    from thechatplace.ui import main_frame
    monkeypatch.setattr(main_frame.wx, "TextEntryDialog", GivesBack)
    name_entry.answers = ["Mine"]
    frame.on_send_and_save()
    assert fake_runner.instances == [] and len(frame.prompts) == 0
    assert "changed" in env["boxes"][-1]


def test_prompts_are_on_the_chat_menu(frame):
    labels = [item.GetItemLabel() for item in frame.GetMenuBar().GetMenu(frame.GetMenuBar().FindMenu("Chat")).GetMenuItems()]
    assert "&Prompts...\tCtrl+Shift+P" in labels
    keys = "Cmd+Shift+Return" if wx.Platform == "__WXMAC__" else "Ctrl+Shift+Enter"
    assert f"Send and Sa&ve as Prompt... ({keys})" in labels


# -- screen reader can't be reached (issue #98) -------------------------------------------


def test_an_unreachable_screen_reader_is_reported_beside_the_announcement(frame, env):
    frame._say("Hub probe replied.")
    reason = "not spoken: NVDA is running but didn't answer (error 1722)"
    speech.speaker.on_problem(reason)
    wx.Yield()
    assert frame._status_latest == ("Hub probe replied. (Speech: Not spoken: NVDA is running "
                                    "but didn't answer (error 1722).)")
    assert env["notified"][-1] == ("Announcements aren't being spoken",
                                   "Not spoken: NVDA is running but didn't answer (error 1722).",
                                   None)


def test_no_notification_about_speech_when_notifications_are_off(frame, env):
    frame.speech.notifications = speech.NOTIFY_OFF
    before = len(env["notified"])
    frame._on_speech_problem("not spoken: JAWS is running but refused the text")
    assert len(env["notified"]) == before
    assert frame._status_latest.endswith(
        "(Speech: Not spoken: JAWS is running but refused the text.)")


def test_a_speech_problem_after_the_window_closed_is_ignored(env):
    from thechatplace.ui.main_frame import MainFrame
    closed = MainFrame()
    report = closed._on_speech_problem
    fake_env.close_frame(closed)  # its delayed calls must not reach it once it's gone
    report("not spoken: NVDA is running but didn't answer (error 1722)")  # no error


def test_settings_says_why_the_last_announcement_was_not_spoken(frame, monkeypatch):
    """In a read-only box after the speech engine, so Tab reaches it: the
    note under the engine choice is static text no Tab ever lands on."""
    from thechatplace.ui.dialogs import SettingsDialog
    monkeypatch.setattr(speech.speaker, "last_problem",
                        "not spoken: JAWS is running but refused the text")
    dialog = SettingsDialog(frame, speech.SpeechSettings(), speech.default_options())
    try:
        box = dialog.speech_problem
        assert box.GetValue() == ("Last announcement not spoken: JAWS is running but refused "
                                  "the text.")
        assert box.GetName() == "Speech problem" and box.IsEditable() is False
        assert box.AcceptsFocusFromKeyboard()
        children = list(dialog._body.GetChildren())
        assert children.index(box) == children.index(dialog.rate_choice) + 2  # after the note
    finally:
        dialog.Destroy()
    monkeypatch.setattr(speech.speaker, "last_problem", "")
    dialog = SettingsDialog(frame, speech.SpeechSettings(), speech.default_options())
    try:
        assert dialog.speech_problem is None
    finally:
        dialog.Destroy()


def test_a_speech_problem_goes_beside_what_the_status_bar_says_now(frame, env):
    """Not beside an older announcement: a confirmation can be what failed."""
    frame._say("Hub probe replied.")
    frame._feedback("Sent. Hub probe is working.")
    frame._on_speech_problem("not spoken: JAWS is running but refused the text")
    assert frame._status_latest == ("Sent. Hub probe is working. (Speech: Not spoken: JAWS is "
                                    "running but refused the text.)")


# -- Help's update item and "Update Installed" (#141) ----------------------------------------


def help_update_label(frame):
    return frame.update_item.GetItemLabel()


def test_help_update_item_names_the_running_version_then_the_update(frame, env, monkeypatch):
    from thechatplace import __version__
    from thechatplace.updater import (AVAILABLE, CURRENT, FAILED, NO_RELEASES, NOT_INSTALLED,
                                      CheckResult)
    running = f"Check for &Updates (running {__version__})..."
    assert help_update_label(frame) == running
    frame.updates = FakeUpdates(CheckResult(AVAILABLE, __version__, "9.0.0"))
    run_check(frame, manual=False)
    assert help_update_label(frame) == "&Update to 9.0.0 Available..."
    assert env["spoken"][-1].endswith("Help, Update to 9.0.0 Available installs it, or the "
                                      "Update button on the status bar.")
    # A failed check doesn't make the update vanish.
    frame.updates = FakeUpdates(CheckResult(FAILED, __version__, detail="offline"))
    run_check(frame, manual=False)
    assert help_update_label(frame) == "&Update to 9.0.0 Available..."
    # Choosing it offers the update; No leaves it on the menu.
    asked = []
    monkeypatch.setattr(wx, "MessageBox", lambda text, *a, **k: asked.append(text) or wx.NO)
    frame.updates = FakeUpdates(CheckResult(AVAILABLE, __version__, "9.0.0"))
    run_check(frame)
    assert asked and "Install it now?" in asked[-1]
    assert env["feedback"][-1] == "Not now. Help, Update to 9.0.0 Available installs it later."
    assert help_update_label(frame) == "&Update to 9.0.0 Available..."
    # Nothing newer after all: back to the running version.
    for status in (CURRENT, NO_RELEASES, NOT_INSTALLED):
        frame.updates = FakeUpdates(CheckResult(AVAILABLE, __version__, "9.0.0"))
        run_check(frame, manual=False)
        frame.updates = FakeUpdates(CheckResult(status, __version__, __version__))
        run_check(frame, manual=False)
        assert help_update_label(frame) == running


class NoticeUpdates:
    def __init__(self, installed):
        self.can_update = installed


def run_notice(frame, installed=True):
    frame.updates = NoticeUpdates(installed)
    frame.check_update_installed()
    frame._pool.submit(lambda: None).result()
    pump(lambda: False, timeout=0.2)


@pytest.fixture
def notice(frame, monkeypatch):
    """The frame running 0.1.4, with the dialog recorded instead of shown."""
    from thechatplace.ui import main_frame
    monkeypatch.setattr(main_frame, "__version__", "0.1.4")
    shown = []
    monkeypatch.setattr(frame, "_show_update_installed_when_free",
                        lambda version, tries: shown.append(version))
    return shown


@pytest.mark.parametrize("previous,installed,enabled,shown,recorded", [
    ("0.1.3", True, True, ["0.1.4"], "0.1.4"),     # updated
    ("", True, True, [], "0.1.4"),                 # first run
    ("0.1.4", True, True, [], "0.1.4"),            # same version
    ("0.1.5", True, True, [], "0.1.4"),            # downgrade
    ("junk", True, True, [], "0.1.4"),             # unreadable record
    ("0.1.3", False, True, [], "0.1.3"),           # portable copy or source run
    ("0.1.3", True, False, [], "0.1.4"),           # turned off in Settings
])
def test_update_installed_notice_decision(frame, env, notice, previous, installed, enabled,
                                          shown, recorded):
    from thechatplace.speech import SpeechSettings
    frame.speech.last_run_version = previous
    frame.speech.update_installed_notice = enabled
    run_notice(frame, installed)
    assert notice == shown
    assert frame.speech.last_run_version == recorded
    if recorded != previous:
        assert SpeechSettings.load(env["tmp"] / "speech.json").last_run_version == recorded


def test_update_installed_notice_survives_a_failed_settings_save(frame, env, notice,
                                                                 monkeypatch):
    def refuse(*a, **k):
        raise OSError("disk full")
    monkeypatch.setattr(frame.speech, "save", refuse)
    frame.speech.last_run_version = "0.1.3"
    run_notice(frame, True)
    assert notice == ["0.1.4"]
    # Kept in memory, so the next save (Settings, OK) records it.
    assert frame.speech.last_run_version == "0.1.4"


def test_update_installed_waits_for_a_free_main_window(frame, env, monkeypatch):
    from thechatplace.ui import main_frame
    shown = []
    monkeypatch.setattr(frame, "show_update_installed", lambda version: shown.append(version))
    later = []
    monkeypatch.setattr(main_frame.wx, "CallLater", lambda ms, fn, *args: later.append(
        (ms, fn, args)))
    # The hidden test window is never free: it tries again a second later...
    frame._show_update_installed_when_free("0.1.4", 3)
    assert later == [(main_frame.UPDATE_NOTICE_RETRY_MS, frame._show_update_installed_when_free,
                      ("0.1.4", 2, False))]
    assert shown == []
    # ...and on its last try says so on the status bar instead.
    frame._show_update_installed_when_free("0.1.4", 1)
    assert status_field(frame.GetStatusBar()) == "The Chat Place was updated to 0.1.4."
    assert shown == [] and len(later) == 1
    # Shown, in front, nothing over it: free, but only shown once it was
    # free at the try before too (not the moment you switch back).
    monkeypatch.setattr(frame, "IsShown", lambda: True)
    monkeypatch.setattr(frame, "IsActive", lambda: True)
    monkeypatch.setattr(frame, "_modal_open", lambda: False)
    later.clear()
    frame._show_update_installed_when_free("0.1.4", 3)
    assert shown == [] and later[-1][2] == ("0.1.4", 2, True)
    frame._show_update_installed_when_free("0.1.4", 2, True)
    assert shown == ["0.1.4"]
    # Not stacked on a dialog, over an open menu, or while you're in another app.
    for name, value in (("_modal_open", lambda: True), ("IsActive", lambda: False),
                        ("IsEnabled", lambda: False)):
        shown.clear()
        with monkeypatch.context() as m:
            m.setattr(frame, name, value)
            frame._show_update_installed_when_free("0.1.4", 3, True)
        assert shown == [], name
    frame._menu_open = True
    frame._show_update_installed_when_free("0.1.4", 3, True)
    assert shown == []
    frame._menu_open = False


def test_update_installed_notice_is_never_written_over_unreadable_settings(frame, env, notice):
    from thechatplace.speech import SpeechSettings
    path = env["tmp"] / "speech.json"
    path.write_text("{not json", encoding="utf-8")
    frame.speech = SpeechSettings.load(path)
    assert frame.speech.unreadable
    run_notice(frame, True)
    assert path.read_text(encoding="utf-8") == "{not json"
    assert notice == []


def test_update_installed_notice_when_installed_cannot_be_told(frame, env, notice):
    class Broken:
        @property
        def can_update(self):
            raise RuntimeError("no velopack")
    frame.speech.last_run_version = "0.1.3"
    frame.updates = Broken()
    frame.check_update_installed()
    frame._pool.submit(lambda: None).result()
    pump(lambda: False, timeout=0.2)
    assert notice == [] and frame.speech.last_run_version == "0.1.3"


def test_update_installed_notice_does_nothing_once_closing(frame, env, notice):
    frame.speech.last_run_version = "0.1.3"
    frame._closing = True
    try:
        frame._on_update_installed_known(True)
    finally:
        frame._closing = False
    assert notice == [] and frame.speech.last_run_version == "0.1.3"


def test_startup_schedules_the_notice_and_close_stops_it(env, monkeypatch):
    from thechatplace.ui import main_frame
    store = OwnSessionStore(env["tmp"] / "own.json")
    window = main_frame.MainFrame(store=store, check_updates_at_start=True)
    try:
        assert window._startup_update_notice.IsRunning()
        window._update_notice_wait = wx.CallLater(60_000, lambda: None)
        window._startup_update_check.Stop()
        window.Close(force=True)
        assert not window._startup_update_notice.IsRunning()
        assert not window._update_notice_wait.IsRunning()
    finally:
        fake_env.close_frame(window)


def test_update_installed_dialog(frame, env):
    from thechatplace.ui.dialogs import UpdateInstalledDialog
    opened = []
    dialog = UpdateInstalledDialog(frame, "0.1.4", lambda: opened.append(True))
    try:
        assert dialog.GetTitle() == "The Chat Place Update Installed"
        assert dialog.message.GetLabel() == "The Chat Place was updated to 0.1.4."
        assert dialog.whats_new.GetLabel() == "See &what's new in 0.1.4"
        assert dialog.whats_new.GetName() == "See what's new in 0.1.4"
        assert dialog.close_button.GetId() == wx.ID_CANCEL and dialog.GetEscapeId() == wx.ID_CANCEL
        # Tab order: See What's New first, then Close.
        buttons = [c for c in dialog.GetChildren() if isinstance(c, wx.Button)]
        assert buttons == [dialog.whats_new, dialog.close_button]
        dialog.see_whats_new()
        assert opened == [True]
    finally:
        dialog.Destroy()


def test_update_installed_dialog_opens_the_release_notes(frame, env, monkeypatch):
    seen = []

    def fake_modal(dialog):
        seen.append(dialog.GetTitle())
        dialog.see_whats_new()
        dialog.Destroy()
    monkeypatch.setattr(frame, "_modal", fake_modal)
    frame.show_update_installed("0.1.4")
    assert seen == ["The Chat Place Update Installed"]
    assert env["opened"] == ["https://github.com/TheIdeaPlace/AIChat/releases/tag/v0.1.4"]
    assert env["feedback"][-1] == "Opening what's new in The Chat Place 0.1.4."

    def broken(url):
        raise OSError("no browser")
    monkeypatch.setattr(platform_paths, "open_url", broken)
    frame.show_update_installed("0.1.4")
    assert env["boxes"][-1].startswith("Couldn't open the release notes: no browser")
    assert "releases/tag/v0.1.4" in env["boxes"][-1]


def test_settings_has_the_update_installed_choice(frame, env):
    from thechatplace.ui.dialogs import SettingsDialog
    frame.speech.last_run_version = "0.1.3"
    dialog = SettingsDialog(frame, frame.speech, speech.default_options())
    try:
        assert dialog.update_notice.GetValue() is True
        assert dialog.update_notice.GetLabel().startswith(
            "&Tell me when an update has been installed")
        dialog.update_notice.SetValue(False)
        got = dialog.get_settings()
        assert got.update_installed_notice is False
        assert got.last_run_version == "0.1.3"   # passes through untouched
    finally:
        dialog.Destroy()


def test_settings_has_the_startup_update_check_choice(frame, env):
    from thechatplace.ui.dialogs import SettingsDialog
    assert frame.speech.check_updates_at_start is True
    dialog = SettingsDialog(frame, frame.speech, speech.default_options())
    try:
        box = dialog.check_updates
        assert box.GetLabel() == "Check for up&dates when The Chat Place starts"
        assert box.GetValue() is True
        # Just before the update-installed choice, so Tab goes from one to the other.
        boxes = [c for c in dialog._body.GetChildren() if isinstance(c, wx.CheckBox)]
        assert boxes.index(dialog.update_notice) == boxes.index(box) + 1
        box.SetValue(False)
        assert dialog.get_settings().check_updates_at_start is False
    finally:
        dialog.Destroy()
    frame.speech.check_updates_at_start = False
    dialog = SettingsDialog(frame, frame.speech, speech.default_options())
    try:
        assert dialog.check_updates.GetValue() is False   # reopened, it's kept
    finally:
        dialog.Destroy()


def test_settings_access_keys_are_all_different(frame, env, monkeypatch):
    import re
    from thechatplace.ui.dialogs import SettingsDialog
    # Every optional control shown, so none is missed.
    monkeypatch.setattr(platform_paths, "copilot_has_sessions", lambda: True)
    monkeypatch.setattr(platform_paths, "offers_muse_git_options", lambda: True)
    dialog = SettingsDialog(frame, frame.speech, speech.default_options(),
                            clear_recent=lambda: None)
    try:
        # GTK's stock OK and Cancel take O and C (on Windows they have none).
        keys = ["o", "c"] if wx.Platform == "__WXGTK__" else []
        for control in dialog._body.GetChildren():
            if isinstance(control, (wx.CheckBox, wx.Button, wx.StaticText, wx.RadioBox)):
                found = re.search(r"&(\w)", control.GetLabel())
                if found:
                    keys.append(found.group(1).lower())
        assert "d" in keys and len(keys) == len(set(keys)), keys
    finally:
        dialog.Destroy()


def test_turning_the_check_off_stops_the_one_still_waiting(frame, env, monkeypatch):
    from thechatplace.ui import dialogs
    frame._startup_update_check = wx.CallLater(60_000, lambda: None)
    try:
        monkeypatch.setattr(dialogs.SettingsDialog, "ShowModal", lambda self: wx.ID_OK)
        monkeypatch.setattr(dialogs.SettingsDialog, "get_settings",
                            lambda self: dataclasses.replace(self._original,
                                                             check_updates_at_start=False))
        frame.on_settings()
        assert not frame._startup_update_check.IsRunning()
        assert speech.SpeechSettings.load().check_updates_at_start is False
    finally:
        frame._startup_update_check.Stop()


@pytest.mark.parametrize("on", [True, False])
def test_startup_update_check_follows_the_setting(env, on):
    from thechatplace.ui import main_frame
    from thechatplace.updater import AVAILABLE, CURRENT, CheckResult
    saved = speech.SpeechSettings()
    saved.check_updates_at_start = on
    saved.save()
    updates = FakeUpdates(CheckResult(AVAILABLE, "0.1.0", "0.2.0"))
    store = OwnSessionStore(env["tmp"] / "own.json")
    window = main_frame.MainFrame(store=store, updates=updates, check_updates_at_start=True)
    try:
        # The first start after an update still says so either way.
        assert window._startup_update_notice.IsRunning()
        window._startup_update_notice.Stop()
        timer = getattr(window, "_startup_update_check", None)
        if on:
            # Scheduled as the quiet check; run now rather than waiting for
            # the timer, which a hidden window on a CI runner may not get.
            assert timer.IsRunning()
            timer.Stop()
            assert timer.callable == window.check_for_updates and timer.args == (False,)
            timer.callable(*timer.args)
            assert pump(lambda: not window._update_busy)
            assert updates.calls == ["quiet check"]
            assert window.status_parts.get("update").IsShown()
        else:
            assert timer is None
            assert updates.calls == []
            assert not window.status_parts.get("update").IsShown()
            # Help, Check for Updates still looks.
            updates.result = CheckResult(CURRENT, "0.1.0", "0.1.0")
            window.check_for_updates(True)
            assert pump(lambda: not window._update_busy)
            assert updates.calls == ["check"]
    finally:
        fake_env.close_frame(window)


# -- links to sessions (#144) --------------------------------------------------------------


def _links_focus(frame, monkeypatch):
    """Where focus was sent (the hidden window can't really take it)."""
    focused = []
    monkeypatch.setattr(frame.chat_list, "SetFocus", lambda: focused.append("messages"))
    monkeypatch.setattr(frame, "_come_forward",
                        lambda: focused.append("forward") or frame._open_modal())
    return focused


def test_copy_session_link_on_both_menus_with_its_own_key(frame):
    bar = frame.GetMenuBar()
    labels = []
    keys = []

    def walk(menu):
        for item in menu.GetMenuItems():
            if item.GetSubMenu() is not None:
                walk(item.GetSubMenu())
                continue
            labels.append(item.GetItemLabelText())
            accel = item.GetAccel()
            if accel is not None:
                keys.append(accel.ToString())
    for index in range(bar.GetMenuCount()):
        walk(bar.GetMenu(index))
    assert "Copy Session Link..." in labels
    assert "Ctrl+Shift+L" in keys
    assert len(keys) == len(set(keys)), "two menu items share a key"
    select(frame, "Quiet one")
    menu, _actions = frame._session_menu()
    assert "Copy Session Link..." in [i.GetItemLabelText() for i in menu.GetMenuItems()]
    menu.Destroy()


def test_copy_session_link_for_a_desktop_session(frame, env, monkeypatch):
    select(frame, "Quiet one")
    monkeypatch.setattr(wx.Window, "FindFocus", staticmethod(lambda: frame.session_list))
    offered = []

    def choose(title, prompt, choices, selection=None, **_):
        offered.append((title, prompt, list(choices), selection))
        return selection
    monkeypatch.setattr(frame, "_choose", choose)
    frame.on_copy_session_link()
    title, prompt, choices, selection = offered[0]
    assert (title, prompt, selection) == ("Copy Session Link", "Copy a link to Quiet one:", 0)
    assert choices[0] == "Open in The Chat Place, as a Markdown link"
    assert choices[1] == "Open in Claude, as a Markdown link"
    assert env["copied"][-1] == "[Quiet one](thechatplace://session/local_a)"
    assert env["feedback"][-1] == ("Copied a Markdown link to Quiet one, to open it in The "
                                   "Chat Place.")
    monkeypatch.setattr(frame, "_choose", lambda title, prompt, choices, selection=None, **_: next(
        i for i, c in enumerate(choices) if c.startswith("Open in Claude, the link only")))
    frame.on_copy_session_link()
    assert env["copied"][-1] == "claude://claude.ai/epitaxy/local_a"
    monkeypatch.setattr(frame, "_choose", lambda *a, **k: None)
    count = len(env["copied"])
    frame.on_copy_session_link()  # Escape: nothing copied
    assert len(env["copied"]) == count


def test_copy_session_link_for_an_own_session_on_remote_control(frame, env, monkeypatch):
    frame.store.update("own-1", remote_url="https://claude.ai/code/session_9")
    select(frame, "Hub probe")
    monkeypatch.setattr(wx.Window, "FindFocus", staticmethod(lambda: frame.session_list))
    offered = []
    monkeypatch.setattr(frame, "_choose", lambda title, prompt, choices, selection=None, **_:
                        offered.append(list(choices)) or len(choices) - 1)
    frame.on_copy_session_link()
    assert [c.split(",")[0] for c in offered[0]] == [
        "Open in The Chat Place", "Its claude.ai address",
        "Open in The Chat Place", "Its claude.ai address"]
    assert env["copied"][-1] == "https://claude.ai/code/session_9"
    assert env["feedback"][-1] == "Copied Hub probe's claude.ai address."


def test_a_link_selects_and_loads_its_session(frame, env, monkeypatch):
    add_transcript(env, "C:\\G\\Repo", "cli-a", [user_text("hi"),
                                                  assistant_block(text_block("Hello."), "m1")])
    focused = _links_focus(frame, monkeypatch)
    frame.open_link("thechatplace://session/local_a")
    assert frame._open is not None and frame._open.key == "local_a"
    assert frame._list_keys[frame.session_list.GetSelection()] == "local_a"
    assert "messages" in focused
    assert pump(lambda: any(t.startswith("Loaded Quiet one") for t in env["feedback"]))
    # Again, while it's loaded: back to it, not reloaded.
    frame.open_link("thechatplace://session/LOCAL_A/")
    assert env["feedback"][-1] == "Back in Quiet one."
    # The Chat Place's own session, by its Claude Code id.
    frame.open_link("thechatplace://session/own-1")
    assert frame._open.key == "own:own-1"


def test_bad_and_unknown_links_change_nothing(frame, env, monkeypatch):
    _links_focus(frame, monkeypatch)
    frame.open_link("thechatplace://session/../own.json")
    assert env["feedback"][-1] == "That link isn't one The Chat Place knows."
    frame.open_link("thechatplace://session/nobody")
    assert env["feedback"][-1] == "No session with that link."
    assert frame._open is None
    assert frame._pending_link is None


def test_a_link_to_a_session_the_filter_leaves_out_widens_it_just_enough(frame, env,
                                                                         monkeypatch):
    _links_focus(frame, monkeypatch)
    from old_views import VIEW_NEEDS_YOU
    show_view(frame, VIEW_NEEDS_YOU)
    assert "local_a" not in frame._list_keys
    frame.open_link("thechatplace://session/local_a")
    # Idle is ticked for it; Working and New reply stay cleared (#548).
    assert frame._current_filter().cleared_in(sf.STATUS) == {"working"}
    assert "local_a" in frame._list_keys
    assert ("Including idle, to show Quiet one. Showing needs you or idle: 3 of 3 chats."
            in env["feedback"])
    assert frame._open.key == "local_a"


def test_a_link_to_a_hidden_session_includes_hidden(frame, env, monkeypatch):
    _links_focus(frame, monkeypatch)
    frame.hidden.hide("local_a")
    frame._refresh_list_in_place()
    frame.open_link("thechatplace://session/local_a")
    assert frame._current_filter().cleared_in(sf.SHOW) == {sf.ARCHIVED}
    assert ("Including hidden chats, to show Quiet one. Showing all chats, including hidden: "
            "3 of 3 chats.") in env["feedback"]
    assert frame._open.key == "local_a"


def test_a_link_waits_for_the_list_and_for_a_dialog(frame, env, monkeypatch):
    focused = _links_focus(frame, monkeypatch)
    frame._first_snapshot = True  # as if just started
    frame.open_link("thechatplace://session/local_a")
    assert frame._open is None and frame._pending_link
    frame.refresh_sessions(force=True)
    assert pump(lambda: frame._open is not None)
    assert frame._open.key == "local_a"
    raised = []
    dialog = type("Dialog", (), {"Raise": lambda self: raised.append(True)})()
    monkeypatch.setattr(frame, "_open_modal", lambda: dialog)
    focused.clear()
    frame.open_link("thechatplace://session/local_b")
    for _tick in range(3):
        frame._check_link_inbox()
    assert env["feedback"].count("The link opens when you close this dialog.") == 1
    # It came forward once, not on every tick of the timer.
    assert focused.count("forward") == 1
    assert frame._open.key == "local_a"
    monkeypatch.setattr(frame, "_open_modal", lambda: None)
    frame._check_link_inbox()
    assert frame._open.key == "local_b"
    assert focused.count("forward") == 1


def test_a_link_waits_behind_a_native_message_box(frame, env, monkeypatch):
    _links_focus(frame, monkeypatch)
    # A native message box disables the window without being a wx dialog.
    monkeypatch.setattr(frame, "IsEnabled", lambda: False)
    frame.open_link("thechatplace://session/local_a")
    frame._check_link_inbox()
    assert frame._open is None
    assert env["feedback"].count("The link opens when you close this dialog.") == 1
    monkeypatch.setattr(frame, "IsEnabled", lambda: True)
    frame._check_link_inbox()
    assert frame._open.key == "local_a"


def test_a_link_to_an_archived_session_includes_archived(frame, env, monkeypatch):
    _links_focus(frame, monkeypatch)
    add_desktop(env, "local_old", "cli-old", "Old one", isArchived=True)
    frame.refresh_sessions(force=True, resort=True)
    settle(frame)
    assert "local_old" not in frame._list_keys
    frame.open_link("thechatplace://session/local_old")
    assert frame._current_filter().cleared_in(sf.SHOW) == {sf.HIDDEN}
    assert frame._open.key == "local_old"


def test_a_link_from_another_copy_is_opened(frame, env, monkeypatch):
    _links_focus(frame, monkeypatch)
    platform_paths.drop_link("thechatplace://session/local_b")
    assert (env["tmp"] / "appdata" / "links").is_dir()
    frame._check_link_inbox()
    assert frame._open.key == "local_b"
    assert list((env["tmp"] / "appdata" / "links").iterdir()) == []


def test_a_session_link_in_the_formatted_view_opens_here(frame, env, monkeypatch):
    from thechatplace.ui import dialogs, main_frame

    class FakePage:
        def __init__(self, parent, title, page):
            self.app_link = None

        def ShowModal(self):
            self.app_link = "thechatplace://session/local_a"
            return wx.ID_CANCEL

        def Destroy(self):
            pass
    monkeypatch.setattr(main_frame, "formatted_view_available", lambda: True)
    monkeypatch.setattr(main_frame, "FormattedMessageDialog", FakePage)
    _links_focus(frame, monkeypatch)
    assert frame._show_page("t", "<p>x</p>")
    assert pump(lambda: frame._open is not None)
    assert frame._open.key == "local_a"
    assert env["opened"] == []  # never handed to the shell
    # The page itself: a session link closes it with the link; a web link
    # goes to the browser; anything else goes nowhere.
    ended = []
    page = type("Page", (), {})()
    page.app_link = None
    page.EndModal = lambda code: ended.append(code)
    page._open_url = lambda url: env["opened"].append(url)
    page.GetTitle = lambda: 'Reply'
    dialogs.FormattedMessageDialog._follow(page, "thechatplace://session/x")
    assert page.app_link == "thechatplace://session/x"
    assert pump(lambda: ended == [wx.ID_CANCEL])
    dialogs.FormattedMessageDialog._follow(page, "https://example.com")
    dialogs.FormattedMessageDialog._follow(page, "file:///C:/x")
    assert env["opened"] == ["https://example.com"]
    assert "Couldn't open the file" in env['boxes'][-1]


# -- the Last message column (#146) ---------------------------------------------------


def _last_message_transcripts(env):
    from records import assistant_block, text_block, user_text
    add_transcript(env, "C:\\G\\Repo", "cli-a", [user_text("Is it fixed?"),
                                                 assistant_block(text_block("**Yes**, it's fixed."),
                                                                 "m1")])
    add_transcript(env, "C:\\G\\Scratch", "own-1", [user_text("Try the probe again")])


def test_last_message_column_is_off_and_nothing_is_read(frame, env, monkeypatch):
    from thechatplace import hub
    from thechatplace.transcript import LastMessages
    cache = LastMessages()
    monkeypatch.setattr(hub, "LAST_MESSAGES", cache)
    _last_message_transcripts(env)
    frame.refresh_sessions(force=True, resort=True)
    settle(frame)
    assert "last_message" not in frame.speech.session_fields
    assert not any("Claude:" in row or "You:" in row for row in frame.session_list.GetStrings())
    assert cache.reads == 0  # no transcript is opened while the column is off


def test_adding_last_message_fills_the_rows(frame, env, monkeypatch):
    from thechatplace import hub
    from thechatplace.transcript import LastMessages
    from thechatplace.ui import main_frame
    monkeypatch.setattr(hub, "LAST_MESSAGES", LastMessages())
    _last_message_transcripts(env)
    select(frame, "Quiet one")
    seen = {}

    class Chooses:
        def __init__(self, parent, fields, sample, say):
            seen["sample"] = sample

        def ShowModal(self):
            return wx.ID_OK

        def fields(self):
            return ["title", "last_message", "status"]

        def Destroy(self):
            pass
    monkeypatch.setattr(main_frame, "SessionColumnsDialog", Chooses)
    frame.on_session_columns()
    # The preview has the selected session's last message although the
    # column was off; the session in the list isn't changed by it.
    assert seen["sample"].last_message == "Claude: Yes, it's fixed."
    assert seen["sample"] is not _session(frame, "Quiet one")
    settle(frame)
    rows = sorted(frame.session_list.GetStrings())
    assert rows == ["Blocked one, needs you: Pick a name",
                    "Hub probe, You: Try the probe again, idle",
                    "Quiet one, Claude: Yes, it's fixed., idle"]
    assert frame.session_list.GetStringSelection().startswith("Quiet one, Claude:")
    assert env["feedback"][-1] == ("Session list columns saved. Each session reads: "
                                   "Title, Last message, Status.")
    assert speech.SpeechSettings.load().session_fields == ["title", "last_message", "status"]


def test_a_new_last_message_on_your_row_waits_while_it_works(frame, env, monkeypatch):
    """The row under the reader is rewritten (and so read again) when its
    status changes, as before, but not for each message Claude writes while
    working; other rows change at once."""
    from thechatplace.sessions import IDLE, WORKING
    frame.speech.session_fields = ["title", "status", "last_message", "activity"]
    quiet, blocked = _session(frame, "Quiet one"), _session(frame, "Blocked one")
    quiet.last_message, blocked.last_message = "Claude: one", "You: a"
    select(frame, "Quiet one")
    monkeypatch.setattr(wx.Window, "FindFocus", staticmethod(lambda: frame.session_list))
    frame._refresh_list_in_place(rewrite=True)
    assert frame.session_list.GetStringSelection().startswith("Quiet one, idle, Claude: one,")
    # No patching of the list itself: an attribute put on a wx control can
    # outlive the window, and the row's text shows whether it was rewritten
    # (each change below also changes its age, so a rewrite would show).

    def row():
        return frame.session_list.GetStringSelection()
    quiet.state = WORKING
    frame._refresh_list_in_place()
    assert row().startswith("Quiet one, working, Claude: one,")  # a status change
    before = row()
    quiet.last_message = "Claude: two"
    blocked.last_message = "You: b"
    quiet.last_activity_ms -= 3 * 60_000
    frame._refresh_list_in_place()
    assert row() == before  # left alone, age and all
    assert any(r.startswith("Blocked one") and "You: b" in r
               for r in frame.session_list.GetStrings())  # another row: at once
    quiet.state = IDLE
    frame._refresh_list_in_place()
    assert row().startswith("Quiet one, idle, Claude: two,")
    # Idle, a new message (a turn that ended between refreshes): rewritten.
    quiet.last_message = "You: three"
    frame._refresh_list_in_place()
    assert row().startswith("Quiet one, idle, You: three,")
    before = row()
    quiet.last_activity_ms -= 3 * 60_000  # a clock tick alone: left alone
    frame._refresh_list_in_place()
    assert row() == before


def test_the_started_column_is_a_clock_too_and_never_rereads_your_row(frame, env,
                                                                     monkeypatch):
    """#209 review: Started moves with the clock ("started 5 minutes ago",
    then 6), and the row you're on mustn't be read again for that."""
    select(frame, "Quiet one")
    monkeypatch.setattr(wx.Window, "FindFocus", staticmethod(lambda: frame.session_list))
    quiet = _session(frame, "Quiet one")
    quiet.created_ms = int(time.time() * 1000) - 5 * 60_000
    _choose_columns(monkeypatch, ["title", "status", "started"])
    frame.on_session_columns()  # rewrites the rows, with the new column
    before = frame.session_list.GetStringSelection()
    assert before.endswith("started 5 minutes ago")
    quiet.created_ms -= 3 * 60_000  # three minutes on
    frame._refresh_list_in_place()
    assert frame.session_list.GetStringSelection() == before


def test_adding_last_message_on_a_working_session_fills_your_row_at_once(frame, env,
                                                                        monkeypatch):
    """The row you're on gets its message with the columns, in the one
    rewrite OK makes, even while its session works (when later messages
    wait for the status to change)."""
    from thechatplace.sessions import WORKING
    _last_message_transcripts(env)
    select(frame, "Quiet one")
    _session(frame, "Quiet one").state = WORKING
    monkeypatch.setattr(wx.Window, "FindFocus", staticmethod(lambda: frame.session_list))
    _choose_columns(monkeypatch, ["title", "status", "last_message"])
    frame.on_session_columns()
    assert frame.session_list.GetStringSelection() == \
        "Quiet one, working, Claude: Yes, it's fixed."
    settle(frame)
    assert "Claude: Yes, it's fixed." in frame.session_list.GetStringSelection()


def test_removing_last_message_forgets_what_was_read(frame, env, monkeypatch):
    from thechatplace import hub
    _last_message_transcripts(env)
    _choose_columns(monkeypatch, ["title", "last_message"])
    frame.on_session_columns()
    settle(frame)
    assert hub.LAST_MESSAGES.reads >= 1
    hub._NO_TRANSCRIPT["own:somewhere"] = (1, 0.0)
    _choose_columns(monkeypatch, ["title", "status"])
    frame.on_session_columns()
    assert hub.LAST_MESSAGES._entries == {} and hub._NO_TRANSCRIPT == {}
    assert not any("Claude:" in r for r in frame.session_list.GetStrings())


def test_your_working_row_waits_in_a_kept_order_and_changes_for_a_rename(frame, env,
                                                                          monkeypatch):
    """The same rule when a row leaves the list in the same refresh (rows
    kept in place), and a change other than the message, such as a new
    name, rewrites the row with the newest message."""
    from thechatplace.sessions import WORKING
    frame.speech.session_fields = ["title", "status", "last_message"]
    quiet = _session(frame, "Quiet one")
    quiet.state, quiet.last_message = WORKING, "Claude: one"
    select(frame, "Quiet one")
    monkeypatch.setattr(wx.Window, "FindFocus", staticmethod(lambda: frame.session_list))
    frame._refresh_list_in_place(rewrite=True)
    assert frame.session_list.GetStringSelection() == "Quiet one, working, Claude: one"
    quiet.last_message = "Claude: two"
    blocked = _session(frame, "Blocked one")
    frame._snapshot.sessions.remove(blocked)  # gone in the same refresh
    frame._refresh_list_in_place()
    assert frame.session_list.GetCount() == 2
    assert frame.session_list.GetStringSelection() == "Quiet one, working, Claude: one"
    quiet.title = "Quieter one"
    frame._refresh_list_in_place()
    assert frame.session_list.GetStringSelection() == "Quieter one, working, Claude: two"


# -- where a new session works (#154) ---------------------------------------------------

def _git_repo(folder):
    import shutil
    import subprocess
    git = shutil.which("git")
    if not git:
        pytest.skip("git isn't installed")
    folder.mkdir()
    for args in (["init", "-q", "-b", "main"],
                 ["-c", "user.name=t", "-c", "user.email=t@example.com", "commit", "-q",
                  "--allow-empty", "-m", "first"],
                 ["branch", "older"]):
        subprocess.run([git, *args], cwd=folder, check=True, capture_output=True)
    return folder


def _read(dialog):
    """Wait for the background read of the dialog's folder."""
    assert pump(lambda: dialog._repo_known, timeout=15)


def test_new_session_offers_recent_folders(frame, env, fake_runner, monkeypatch):
    from thechatplace.ui import main_frame
    old, new = env["tmp"] / "old", env["tmp"] / "new"
    old.mkdir()
    new.mkdir()
    frame.store.add(OwnSession("own-old", "Old", str(old), last_activity_ms=1000))
    frame.store.add(OwnSession("own-new", "New", str(new), last_activity_ms=now_ms() + 5000))
    monkeypatch.setattr(platform_paths, "default_projects_root", lambda: env["tmp"])
    monkeypatch.setattr(platform_paths, "clone_root", lambda: env["tmp"] / "GitHub")
    seen = {}

    class Fills(main_frame.NewSessionDialog):
        def ShowModal(self):
            seen["choices"] = list(self.folder.GetStrings())
            seen["value"] = self.folder.GetValue()
            seen["roots"] = (self._projects_root, self._clone_root)
            return wx.ID_CANCEL
    monkeypatch.setattr(main_frame, "NewSessionDialog", Fills)
    frame.on_new_session()
    # Newest first; C:\G\Scratch (the frame's own) doesn't exist, so isn't offered.
    assert seen["choices"] == [str(new), str(old)]
    assert seen["value"] == str(new)
    assert seen["roots"] == (str(env["tmp"]), str(env["tmp"] / "GitHub"))


def test_recent_folders_are_offered_unchecked_if_checking_is_slow(frame, env, fake_runner,
                                                                   monkeypatch):
    """The check of which folders still exist hangs (a network drive that's
    gone): New Session opens without waiting for it to end. By what
    happened, not by the clock (#296): the check is held until the dialog
    has been shown, and the dialog must be shown while it's still held. A
    time limit here (2.5 seconds, for a wait of 1.5 and then building the
    dialog) failed on a busy PC and a slow CI machine."""
    from thechatplace import workplaces
    from thechatplace.ui import main_frame
    real = workplaces.recent_folders
    gate, checking, checked = threading.Event(), threading.Event(), threading.Event()

    def slow(sessions, exists=None, **kwargs):
        if exists is None:
            checking.set()
            try:
                gate.wait(30)  # a network drive that's gone
            finally:
                checked.set()
            return []
        return real(sessions, exists=exists, **kwargs)
    monkeypatch.setattr(workplaces, "recent_folders", slow)
    seen = {}

    class Fills(main_frame.NewSessionDialog):
        def ShowModal(self):
            seen["choices"] = list(self.folder.GetStrings())
            seen["value"] = self.folder.GetValue()
            seen["still_checking"] = checking.is_set() and not checked.is_set()
            return wx.ID_CANCEL
    monkeypatch.setattr(main_frame, "NewSessionDialog", Fills)
    try:
        frame.on_new_session()
    finally:
        # The pool's thread ends before the test does.
        gate.set()
        if checking.is_set():
            assert checked.wait(30)
    assert seen["still_checking"] is True  # shown without waiting for the check
    assert "C:\\G\\Scratch" in seen["choices"]  # not checked, so offered
    # ...but not started at, as it may be gone: the projects folder is there.
    assert seen["value"] == str(platform_paths.default_projects_root())


def test_arrowing_through_recent_folders_reads_only_the_one_stopped_on(frame, tmp_path,
                                                                       monkeypatch):
    from thechatplace.ui import dialogs
    from thechatplace.ui.dialogs import NewSessionDialog
    folders = [str(tmp_path / name) for name in ("a", "b", "c")]
    dialog = NewSessionDialog(frame, "C:\\G", recent=folders)
    try:
        _read(dialog)
        read, timers = [], []

        class Timer:
            def __init__(self, ms, fn):
                self.ms, self.fn, self.running = ms, fn, True
                timers.append(self)

            def Stop(self):
                self.running = False
        monkeypatch.setattr(dialogs.wx, "CallLater", Timer)
        monkeypatch.setattr(dialog, "refresh_repo",
                            lambda: read.append(dialog.folder.GetValue()))
        for index in (1, 2):
            dialog.folder.SetSelection(index)
            dialog.folder.GetEventHandler().ProcessEvent(
                wx.CommandEvent(wx.wxEVT_COMBOBOX, dialog.folder.GetId()))
        assert read == []  # not yet: still arrowing
        assert [x.running for x in timers] == [False, True] and timers[-1].ms >= 200
        timers[-1].fn()
        assert read == [folders[2]]
    finally:
        dialog.Destroy()


def test_new_session_without_recent_folders_starts_at_the_root(frame):
    from thechatplace.ui.dialogs import NewSessionDialog, WORK_IN_FOLDER
    dialog = NewSessionDialog(frame, "C:\\G")
    try:
        assert dialog.folder.GetValue() == "C:\\G" and dialog.folder.GetCount() == 0
        _read(dialog)
        assert dialog.work_in.GetSelection() == WORK_IN_FOLDER
        assert dialog.work_in.GetString(WORK_IN_FOLDER) == \
            "The folder as it is (not a git repository, so no worktree)"
        assert not dialog.branch.IsEnabled()
        # Tab order: folder, Browse, From GitHub, Work in, Branch, Start from, Title.
        order = list(dialog.GetChildren())
        assert order.index(dialog.folder) < order.index(dialog.github_btn) < \
            order.index(dialog.work_in) < order.index(dialog.branch) < \
            order.index(dialog.start_from) < order.index(dialog.title_text)
        assert not dialog.start_from.IsEnabled()
    finally:
        dialog.Destroy()


def _delete_key(dialog):
    """Delete pressed in the Folder box; True if it went on to the box's
    own editing (wx skipped it)."""
    event = wx.KeyEvent(wx.wxEVT_KEY_DOWN)
    event.SetKeyCode(wx.WXK_DELETE)
    event.SetEventObject(dialog.folder)
    return not dialog.folder.GetEventHandler().ProcessEvent(event)


def test_delete_takes_a_recent_folder_off_the_list_and_goes_to_the_next(frame, env,
                                                                        monkeypatch):
    """#215: Delete on a recent folder removes it, for good, and the next
    one takes its place; the last one gives way to the one before."""
    import os
    from thechatplace.ui.dialogs import NewSessionDialog
    # This system's own paths: what's spoken is the last part of one.
    root = str(env["tmp"])
    a, b, c = (os.path.join(root, name) for name in "abc")
    gone = []
    dialog = NewSessionDialog(frame, root, recent=[a, b, c], projects_root=root,
                              feedback=env["feedback"].append,
                              remove_recent=lambda f: gone.append(f) or True)
    monkeypatch.setattr(dialog, "refresh_repo", lambda: None)
    try:
        dialog.folder.SetSelection(1)
        dialog.folder.SelectAll()  # as arrowing leaves it
        assert not _delete_key(dialog)
        assert gone == [b]
        assert list(dialog.folder.GetStrings()) == [a, c]
        assert dialog.folder.GetValue() == c
        assert dialog.folder.GetSelection() == 1
        assert dialog.folder.GetTextSelection() == (0, len(c))
        # Just what happened: the screen reader reads the folder now there.
        assert env["feedback"][-1] == "Removed b from recent folders."
        # The last one: the one before it comes up.
        assert not _delete_key(dialog)
        assert dialog.folder.GetValue() == a
        assert not _delete_key(dialog)
        assert dialog.folder.GetCount() == 0 and dialog.folder.GetValue() == root
        assert env["feedback"][-1] == "Removed a from recent folders. None left."
        assert gone == [b, c, a]
        # Nothing left to remove: Delete is the box's own again.
        assert _delete_key(dialog)
    finally:
        dialog.Destroy()


def test_delete_still_edits_a_folder_being_typed(frame, env, monkeypatch):
    from thechatplace.ui.dialogs import NewSessionDialog
    gone = []
    dialog = NewSessionDialog(frame, "C:\\G", recent=["C:\\G\\a", "C:\\G\\b"],
                              feedback=env["feedback"].append,
                              remove_recent=lambda f: gone.append(f) or True)
    monkeypatch.setattr(dialog, "refresh_repo", lambda: None)
    try:
        dialog.folder.SetSelection(0)
        dialog.folder.SetInsertionPoint(2)  # in the middle of the folder
        assert _delete_key(dialog)
        # At the end (End to read a long path's end): nothing, as ever.
        dialog.folder.SetInsertionPointEnd()
        assert _delete_key(dialog)
        dialog.folder.SetValue("C:\\G\\typed")  # not one of the list's
        dialog.folder.SelectAll()
        assert _delete_key(dialog)
        # Shift+Delete (cut) and the like are the box's own.
        dialog.folder.SetSelection(0)
        dialog.folder.SelectAll()
        event = wx.KeyEvent(wx.wxEVT_KEY_DOWN)
        event.SetKeyCode(wx.WXK_DELETE)
        event.SetShiftDown(True)
        assert not dialog.folder.GetEventHandler().ProcessEvent(event)
        assert gone == [] and dialog.folder.GetCount() == 2
    finally:
        dialog.Destroy()


def test_delete_in_the_open_list_removes_the_folder_it_is_on(frame, env, monkeypatch):
    """With the list open (Alt+Down), the folder highlighted is the current
    selection, which can differ from the one chosen when it opened."""
    from thechatplace.ui.dialogs import NewSessionDialog
    gone = []
    dialog = NewSessionDialog(frame, "C:\\G", recent=["C:\\G\\a", "C:\\G\\b", "C:\\G\\c"],
                              feedback=env["feedback"].append,
                              remove_recent=lambda f: gone.append(f) or True)
    monkeypatch.setattr(dialog, "refresh_repo", lambda: None)
    dismissed = []
    monkeypatch.setattr(dialog.folder, "GetCurrentSelection", lambda: 2)
    monkeypatch.setattr(dialog.folder, "Dismiss", lambda: dismissed.append(True))
    try:
        dialog.folder.SetSelection(0)
        dialog.folder.ChangeValue("C:\\G\\c")  # as the open list shows it
        dialog.folder.SelectAll()
        assert not _delete_key(dialog)
        assert gone == ["C:\\G\\c"] and dismissed == [True]
        assert list(dialog.folder.GetStrings()) == ["C:\\G\\a", "C:\\G\\b"]
    finally:
        dialog.Destroy()


def test_a_removal_that_cannot_be_saved_keeps_the_folder(frame, env, monkeypatch):
    from thechatplace.ui.dialogs import NewSessionDialog
    dialog = NewSessionDialog(frame, "C:\\G", recent=["C:\\G\\a"],
                              remove_recent=lambda f: False)
    try:
        dialog.folder.SetSelection(0)
        dialog.folder.SelectAll()
        assert not _delete_key(dialog)
        assert list(dialog.folder.GetStrings()) == ["C:\\G\\a"]
        assert dialog.folder.GetValue() == "C:\\G\\a"
    finally:
        dialog.Destroy()


def test_the_frame_says_when_a_removal_cannot_be_saved(frame, env):
    from thechatplace import workplaces
    path = env["tmp"] / "appdata" / workplaces.RemovedFolders.FILE
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("not json", encoding="utf-8")
    frame.recent_removed = workplaces.RemovedFolders()
    assert frame.recent_removed.load_error
    assert frame._remove_recent_folder("C:\\G\\a") is False
    assert env["feedback"][-1].startswith("Couldn't remove that folder from recent folders:")
    frame._clear_recent_folders()
    assert env["feedback"][-1].startswith("Couldn't clear recent folders:")
    assert path.read_text(encoding="utf-8") == "not json"


def test_new_session_falls_back_unchecked_with_the_setting_and_removals(frame, env,
                                                                       fake_runner,
                                                                       monkeypatch):
    """The timed-out path (#154) keeps to the limit and the removals too."""
    from concurrent.futures import Future
    from thechatplace.ui import main_frame
    for n, name in enumerate(["one", "two"]):
        frame.store.add(OwnSession(f"own-{name}", name, f"C:\\Gone\\{name}",
                                   last_activity_ms=1000 + n))
    frame.recent_removed.remove("C:\\Gone\\two", now_ms=5000)

    def timed_out(*args, **kwargs):
        future = Future()
        future.set_exception(TimeoutError())
        return future
    monkeypatch.setattr(frame._pool, "submit", timed_out)
    seen = []

    class Fills(main_frame.NewSessionDialog):
        def ShowModal(self):
            seen.append(list(self.folder.GetStrings()))
            return wx.ID_CANCEL
    monkeypatch.setattr(main_frame, "NewSessionDialog", Fills)
    root = str(platform_paths.default_projects_root())
    frame.on_new_session()
    assert seen[0][0] == root and "C:\\Gone\\one" in seen[0]
    assert "C:\\Gone\\two" not in seen[0]
    frame.speech.recent_folder_limit = 0
    frame.on_new_session()
    assert seen[1] == []


def test_new_session_leaves_out_removed_folders_and_keeps_to_the_setting(frame, env,
                                                                         fake_runner,
                                                                         monkeypatch):
    """#215, through the frame: Delete saves the removal, the next New
    Session leaves the folder out, and Settings' number limits the list."""
    from thechatplace import workplaces
    from thechatplace.ui import main_frame
    names = ["one", "two", "three"]
    for n, name in enumerate(names):
        (env["tmp"] / name).mkdir()
        frame.store.add(OwnSession(f"own-{name}", name, str(env["tmp"] / name),
                                   last_activity_ms=now_ms() + 5000 + n))
    seen = []

    class Fills(main_frame.NewSessionDialog):
        def ShowModal(self):
            seen.append(list(self.folder.GetStrings()))
            if len(seen) == 1:
                assert self._remove_recent(str(env["tmp"] / "three"))
            return wx.ID_CANCEL
    monkeypatch.setattr(main_frame, "NewSessionDialog", Fills)
    frame.on_new_session()
    assert seen[0][:3] == [str(env["tmp"] / n) for n in ("three", "two", "one")]
    assert (env["tmp"] / "appdata" / workplaces.RemovedFolders.FILE).exists()
    # Taken off now, though it was last used "later": the clock is the only
    # thing a removal can go by, so make it later still.
    frame.recent_removed.remove(str(env["tmp"] / "three"), now_ms=now_ms() + 10_000)
    frame.on_new_session()
    assert seen[1][:2] == [str(env["tmp"] / "two"), str(env["tmp"] / "one")]
    assert str(env["tmp"] / "three") not in seen[1]
    frame.speech.recent_folder_limit = 1
    frame.on_new_session()
    assert seen[2] == [str(env["tmp"] / "two")]
    frame.speech.recent_folder_limit = 0
    frame.on_new_session()
    assert seen[3] == []


def test_settings_sets_how_many_recent_folders_and_clears_them(frame, env, monkeypatch):
    from thechatplace.ui import dialogs
    from thechatplace.ui.dialogs import SettingsDialog
    asked = []
    answer = [wx.NO]
    monkeypatch.setattr(dialogs.wx, "MessageBox",
                        lambda text, *a, **k: asked.append(text) or answer[0])
    dialog = SettingsDialog(frame, speech.SpeechSettings(recent_folder_limit=7),
                            speech.default_options(), clear_recent=frame._clear_recent_folders)
    try:
        assert dialog.recent_limit.GetValue() == 7
        assert dialog.recent_limit.GetMax() == 100 and dialog.recent_limit.GetMin() == 0
        dialog.recent_limit.SetValue(3)
        assert dialog.get_settings().recent_folder_limit == 3
        button = dialog.clear_recent_btn
        assert button.GetLabel() == "C&lear Recent Folders"
        children = list(dialog._body.GetChildren())
        assert children.index(dialog.recent_limit) < children.index(button) < \
            children.index(dialog.remote_control)
        # Asked first: No leaves them.
        button.GetEventHandler().ProcessEvent(
            wx.CommandEvent(wx.wxEVT_BUTTON, button.GetId()))
        assert asked and asked[-1].startswith("Clear all of New Session's recent folders?")
        assert frame.recent_removed.cleared_ms == 0
        answer[0] = wx.YES
        button.GetEventHandler().ProcessEvent(
            wx.CommandEvent(wx.wxEVT_BUTTON, button.GetId()))
        assert frame.recent_removed.cleared_ms > 0
        assert env["feedback"][-1].startswith("Recent folders cleared.")
    finally:
        dialog.Destroy()
    # Without a way to clear (as other callers make it), no button.
    dialog = SettingsDialog(frame, speech.SpeechSettings(), speech.default_options())
    try:
        assert dialog.clear_recent_btn is None
    finally:
        dialog.Destroy()


def test_settings_ok_saves_how_many_recent_folders(frame, env, monkeypatch):
    from thechatplace.ui import main_frame

    class Picks(main_frame.SettingsDialog):
        def ShowModal(self):
            self.recent_limit.SetValue(4)
            return wx.ID_OK
    monkeypatch.setattr(main_frame, "SettingsDialog", Picks)
    frame.on_settings()
    assert frame.speech.recent_folder_limit == 4
    assert speech.SpeechSettings.load().recent_folder_limit == 4


def test_the_recent_folder_setting_is_saved_and_checked(tmp_path):
    path = tmp_path / "speech.json"
    speech.SpeechSettings(recent_folder_limit=5).save(path)
    assert speech.SpeechSettings.load(path).recent_folder_limit == 5
    for bad in (-1, 101, "7", True, None):
        path.write_text(json.dumps({"recent_folder_limit": bad}), encoding="utf-8")
        assert speech.SpeechSettings.load(path).recent_folder_limit == 20
    path.write_text("{}", encoding="utf-8")
    assert speech.SpeechSettings.load(path).recent_folder_limit == 20


def test_a_worktree_is_refused_at_once_outside_a_repository(frame, env):
    from thechatplace.ui.dialogs import NewSessionDialog, WORK_IN_FOLDER, WORK_IN_WORKTREE
    plain = env["tmp"] / "plain"
    plain.mkdir()
    dialog = NewSessionDialog(frame, str(plain), feedback=env["feedback"].append)
    try:
        _read(dialog)
        dialog.work_in.SetSelection(WORK_IN_WORKTREE)
        dialog._on_work_in()
        assert dialog.work_in.GetSelection() == WORK_IN_FOLDER
        assert not dialog.branch.IsEnabled()
        assert env["feedback"][-1] == ("That folder isn't in a git repository, so it can't "
                                       "have a worktree.")
    finally:
        dialog.Destroy()


def test_a_stale_read_of_another_folder_is_dropped(frame, env):
    from thechatplace.ui.dialogs import NewSessionDialog
    from thechatplace.workplaces import RepoInfo
    plain = env["tmp"] / "plain"
    plain.mkdir()
    dialog = NewSessionDialog(frame, str(plain))
    try:
        _read(dialog)
        stale = RepoInfo(top="x", main="x", common="x/.git", rel="", branch="old",
                         branches=["old"], busy=[], remotes=[])
        dialog._repo_read("C:\\some\\other\\folder", stale)
        assert dialog._repo is None and dialog.branch.GetCount() == 0
    finally:
        dialog.Destroy()
    dialog._repo_read(str(plain), None)  # after it closed: nothing happens


def test_new_session_in_a_new_worktree(frame, env, fake_runner, monkeypatch):
    from thechatplace.ui import main_frame
    repo = _git_repo(env["tmp"] / "Repo")
    monkeypatch.setattr(platform_paths, "default_projects_root", lambda: env["tmp"])
    seen = {}

    class Fills(main_frame.NewSessionDialog):
        def ShowModal(self):
            self.set_folder(str(repo))
            _read(self)
            seen["here"] = self.work_in.GetString(0)
            seen["branches"] = list(self.branch.GetStrings())
            self.work_in.SetSelection(1)
            self._on_work_in()
            seen["branch_enabled"] = self.branch.IsEnabled()
            self.branch.SetValue("fix/the-thing")
            self.message.SetValue("Fix it")
            self._on_ok(None)
            seen["start_while_making"] = self.start_btn.IsEnabled()
            assert pump(lambda: self.GetReturnCode() == wx.ID_OK, timeout=30)
            return self.GetReturnCode()
    monkeypatch.setattr(main_frame, "NewSessionDialog", Fills)
    frame.on_new_session()
    # main is checked out in the folder itself, so it comes last, saying so (#587).
    assert seen == {"here": "The folder as it is, on main",
                    "branches": ["older", "main (checked out in this folder)"],
                    "branch_enabled": True, "start_while_making": False}
    assert env["feedback"][0] == "Making the worktree."
    worktree = repo / ".claude" / "worktrees" / "fix-the-thing"
    assert worktree.is_dir()
    # What was made is said (#561). With no remote, Start from is already on
    # the current branch, so there's nothing more to explain.
    assert pump(lambda: any(f.startswith("Made worktree fix-the-thing on new branch "
                                         "fix/the-thing, from main.") for f in env["feedback"]))
    runner = fake_runner.instances[-1]
    assert runner.cwd == str(worktree) and runner.prompt == "Fix it"
    session_id = runner.command[runner.command.index("--session-id") + 1]
    assert frame.store.get(session_id).cwd == str(worktree)


def _cloned_repo(env):
    """A repository with a remote whose main is ahead, on a branch of its own."""
    import subprocess
    origin = _git_repo(env["tmp"] / "Origin")
    clone = env["tmp"] / "Clone"
    subprocess.run(["git", "clone", "-q", str(origin), str(clone)], check=True,
                   capture_output=True)
    subprocess.run(["git", "checkout", "-q", "-b", "work"], cwd=clone, check=True,
                   capture_output=True)
    subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@example.com", "commit",
                    "-q", "--allow-empty", "-m", "newer on main"], cwd=origin, check=True,
                   capture_output=True)
    return origin, clone


def _start_from_name(dialog):
    return dialog.start_from.GetName()


def test_start_from_is_only_for_a_new_branch_and_says_why_not(frame, env, monkeypatch):
    # #561: an existing branch is used as it is, so Start from is off then.
    from thechatplace.ui.dialogs import NewSessionDialog, START_FROM_REMOTE, START_FROM_HERE
    _origin, clone = _cloned_repo(env)
    dialog = NewSessionDialog(frame, str(clone), feedback=env["feedback"].append)
    try:
        _read(dialog)
        assert not dialog.start_from.IsEnabled()
        assert "for a new branch in a new worktree" in _start_from_name(dialog)
        assert dialog.start_label.GetLabel() == "Start from:"   # no Alt key while it's off
        dialog.work_in.SetSelection(1)
        dialog._on_work_in()
        dialog.branch.SetValue("fix/new")
        dialog._sync_start_from()
        assert dialog.start_from.IsEnabled() and dialog.start_label.GetLabel() == "St&art from:"
        assert _start_from_name(dialog) == "Start from"
        assert dialog.start_from.GetString(START_FROM_REMOTE) == "origin/main, fetched first"
        assert dialog.start_from.GetString(START_FROM_HERE) == "work, what the folder has checked out"
        assert dialog.start_from.GetSelection() == START_FROM_REMOTE
        dialog.branch.SetValue("main")         # only the remote has it: tracked as it is
        dialog._sync_start_from()
        assert not dialog.start_from.IsEnabled()
        assert "that branch exists" in _start_from_name(dialog)
    finally:
        dialog.Destroy()


def test_start_from_follows_claude_codes_base_ref(frame, env, monkeypatch):
    from thechatplace import claude_settings
    from thechatplace.ui.dialogs import NewSessionDialog, START_FROM_REMOTE, START_FROM_HERE
    _origin, clone = _cloned_repo(env)
    monkeypatch.setattr(claude_settings, "worktree_base_ref", lambda folder: "head")
    dialog = NewSessionDialog(frame, str(clone), feedback=env["feedback"].append)
    try:
        _read(dialog)
        dialog.work_in.SetSelection(1)
        dialog._on_work_in()
        dialog.branch.SetValue("fix/new")
        dialog._sync_start_from()
        assert dialog.start_from.GetSelection() == START_FROM_HERE
        # Your own choice stays.
        dialog.start_from.SetSelection(START_FROM_REMOTE)
        dialog._on_start_from()
        dialog.branch.SetValue("fix/newer")
        dialog._sync_start_from()
        assert dialog.start_from.GetSelection() == START_FROM_REMOTE
    finally:
        dialog.Destroy()


def test_a_worktree_started_from_the_remote_says_so(frame, env):
    import subprocess
    from thechatplace.ui.dialogs import NewSessionDialog
    origin, clone = _cloned_repo(env)
    dialog = NewSessionDialog(frame, str(clone), feedback=env["feedback"].append)
    try:
        _read(dialog)
        dialog.message.SetValue("hi")
        dialog.work_in.SetSelection(1)
        dialog._on_work_in()
        dialog.branch.SetValue("fix/fresh")
        dialog._sync_start_from()
        dialog._on_ok(None)
        assert pump(lambda: dialog.GetReturnCode() == wx.ID_OK, timeout=30)
        assert dialog.worktree_said == ("Made worktree fix-fresh on new branch fix/fresh, "
                                        "from origin/main.")
        head = subprocess.run(["git", "rev-parse", "HEAD"], cwd=dialog.values()[0],
                              capture_output=True, text=True).stdout.strip()
        main = subprocess.run(["git", "rev-parse", "main"], cwd=origin,
                              capture_output=True, text=True).stdout.strip()
        assert head == main
    finally:
        dialog.Destroy()


def test_worktree_problems_are_said_and_cancel_waits_for_one_being_made(frame, env, monkeypatch):
    from thechatplace.ui.dialogs import NewSessionDialog
    boxes = []
    monkeypatch.setattr(wx, "MessageBox", lambda text, *a, **k: boxes.append(text) or wx.OK)
    repo = _git_repo(env["tmp"] / "Repo")
    dialog = NewSessionDialog(frame, str(repo), feedback=env["feedback"].append)
    try:
        _read(dialog)
        dialog.message.SetValue("hi")
        dialog.work_in.SetSelection(1)
        dialog._on_work_in()
        dialog.branch.SetValue("-bad")
        dialog._on_ok(None)
        assert pump(lambda: boxes, timeout=15)
        assert "can't be a branch name" in boxes[-1] and dialog.start_btn.IsEnabled()
        assert dialog.GetReturnCode() != wx.ID_OK
        dialog.branch.SetValue("main")   # typed: refused, naming the folder (#587)
        dialog._on_ok(None)
        assert pump(lambda: len(boxes) == 2, timeout=15)
        here = dialog._repo.busy_at["main"]
        assert os.path.samefile(here, repo)
        assert len(boxes) == 2 and boxes[-1].startswith(
            f"main is checked out in this folder, {here}, so a new worktree can't use it.")
        assert "choose The folder as it is" in boxes[-1] and dialog.start_btn.IsEnabled()
        assert not (repo / ".claude").exists()
        # While one is being made, Cancel says so and stays.
        dialog._making = True
        event = wx.CommandEvent(wx.wxEVT_BUTTON, wx.ID_CANCEL)
        skipped = []
        event.Skip = lambda skip=True: skipped.append(skip)
        dialog._on_cancel(event)
        assert env["feedback"][-1] == "Still making the worktree." and not skipped
        dialog._making = False
        # The folder as it is: no worktree, the folder itself.
        dialog.work_in.SetSelection(0)
        dialog._on_ok(None)
        assert dialog.GetReturnCode() == wx.ID_OK
        assert dialog.values()[0] == str(repo)
    finally:
        dialog.Destroy()


def test_a_branch_in_use_in_another_worktree_is_listed_and_explained(frame, env, monkeypatch):
    # #587: main checked out in a worktree of its own isn't missing from
    # Branch; it's listed last, saying why, and Start says where it is.
    import subprocess
    from thechatplace.ui.dialogs import NewSessionDialog
    boxes = []
    monkeypatch.setattr(wx, "MessageBox", lambda text, *a, **k: boxes.append(text) or wx.OK)
    origin, clone = _cloned_repo(env)        # the clone is on work, with a local main
    elsewhere = clone / ".claude" / "worktrees" / "main"
    subprocess.run(["git", "worktree", "add", "-q", str(elsewhere), "main"], cwd=clone,
                   check=True, capture_output=True)
    dialog = NewSessionDialog(frame, str(clone), feedback=env["feedback"].append)
    focused = []
    monkeypatch.setattr(dialog.branch, "SetFocus", lambda: focused.append("branch"))
    try:
        _read(dialog)
        items = list(dialog.branch.GetStrings())
        # older is only on origin (#622): after the local ones, before those in use.
        assert items == ["older (on origin)", "work (checked out in this folder)",
                         "main (in use in another worktree)"]
        assert not any(str(clone) in item for item in items)   # the path is for the message
        dialog.message.SetValue("hi")
        dialog.work_in.SetSelection(1)
        dialog._on_work_in()
        fetch = dialog._fetches[str(clone)]
        assert pump(lambda: not fetch.is_alive(), timeout=30)
        pump(lambda: False, timeout=0.3)   # Branch listed again once fetched
        assert list(dialog.branch.GetStrings()) == items
        dialog.branch.SetSelection(2)
        dialog._sync_start_from()
        # Arrowing to it, Start from says why it's off, with no path.
        assert not dialog.start_from.IsEnabled()
        assert _start_from_name(dialog) == ("Start from (not used: main is in use in another "
                                            "worktree, so a new worktree can't use it)")
        dialog._on_ok(None)
        assert pump(lambda: boxes, timeout=15)
        at = dialog._repo.busy_at["main"]
        assert os.path.samefile(at, elsewhere)
        refused = (f"main is in use in another worktree, at {at}, so a new worktree "
                   "can't use it. Type a new branch name, and Start from origin/main, "
                   "to work from main.")
        assert boxes == [refused]
        assert focused == ["branch"] and dialog.start_btn.IsEnabled()
        assert dialog.GetReturnCode() != wx.ID_OK and not dialog._making
        assert "Making the worktree." not in env["feedback"]   # nothing was made
        # Typed as the remote's name, it means the same branch.
        dialog.branch.SetValue("origin/main")
        dialog._sync_start_from()
        assert _start_from_name(dialog).startswith("Start from (not used: main is in use")
        dialog._on_ok(None)
        assert pump(lambda: len(boxes) == 2, timeout=15)
        assert boxes[-1] == refused
        # The folder's own branch says so, and names the folder.
        dialog.branch.SetSelection(1)
        dialog._sync_start_from()
        assert "work is checked out in this folder" in _start_from_name(dialog)
        dialog._on_ok(None)
        assert pump(lambda: len(boxes) == 3, timeout=15)
        assert os.path.samefile(dialog._repo.busy_at["work"], clone)
        assert boxes[-1].startswith(
            f"work is checked out in this folder, {dialog._repo.busy_at['work']}, so")
        # A new name: Start from is on, offering the remote's main.
        dialog.branch.SetValue("from-main")
        dialog._sync_start_from()
        assert dialog.start_from.IsEnabled() and _start_from_name(dialog) == "Start from"
        assert dialog.start_from.GetStringSelection() == "origin/main, fetched first"
    finally:
        dialog.Destroy()


def test_a_new_worktree_fetches_so_branch_lists_whats_on_the_remote_now(frame, env):
    # #622: a branch pushed after the last fetch is listed once A new
    # worktree is chosen, and one deleted from the remote goes.
    import subprocess
    from thechatplace.ui.dialogs import NewSessionDialog
    origin, clone = _cloned_repo(env)
    dialog = NewSessionDialog(frame, str(clone), feedback=env["feedback"].append)
    try:
        _read(dialog)
        assert "older (on origin)" in dialog.branch.GetStrings()
        assert dialog._fetches == {}             # nothing fetched for The folder as it is
        subprocess.run(["git", "branch", "pushed-since"], cwd=origin, check=True,
                       capture_output=True)
        subprocess.run(["git", "branch", "-D", "older"], cwd=origin, check=True,
                       capture_output=True)
        dialog.branch.ChangeValue("typed")
        dialog.work_in.SetSelection(1)
        dialog._on_work_in()
        assert pump(lambda: "pushed-since (on origin)" in dialog.branch.GetStrings(), timeout=30)
        assert "older (on origin)" not in dialog.branch.GetStrings()
        assert dialog.branch.GetValue() == "typed"       # what you typed stays
        # Once per folder: choosing it again doesn't fetch again.
        first = dict(dialog._fetches)
        dialog.work_in.SetSelection(0)
        dialog._on_work_in()
        dialog.work_in.SetSelection(1)
        dialog._on_work_in()
        assert dialog._fetches == first and len(first) == 1
        assert not any("Couldn't fetch" in said for said in env["feedback"])
    finally:
        dialog.Destroy()


def test_listing_branch_again_keeps_your_place(frame, env):
    # #622 review: the fetch can finish while you're in Branch. Nothing new
    # leaves the list alone; something new keeps the item you're on, or
    # the caret in what you're typing; an open list waits until it shuts.
    from thechatplace.ui.dialogs import NewSessionDialog
    _origin, clone = _cloned_repo(env)
    dialog = NewSessionDialog(frame, str(clone), feedback=env["feedback"].append)
    try:
        _read(dialog)
        items = list(dialog.branch.GetStrings())
        dialog.branch.SetSelection(1)
        sets = []
        real_set = dialog.branch.Set
        dialog.branch.Set = lambda choices: sets.append(list(choices)) or real_set(choices)
        dialog._list_branches(items)
        assert sets == [] and dialog.branch.GetSelection() == 1
        newer = ["aaa (on origin)", *items]
        dialog._list_branches(newer)
        assert dialog.branch.GetSelection() == 2
        assert dialog.branch.GetValue() == items[1]
        dialog.branch.ChangeValue("fix/half")
        dialog.branch.SetInsertionPoint(3)
        dialog._list_branches(items)
        assert dialog.branch.GetValue() == "fix/half"
        assert dialog.branch.GetInsertionPoint() == 3
        # With the list open, nothing changes until it shuts.
        dialog._on_branch_open(wx.CommandEvent())
        dialog._list_branches(newer)
        assert list(dialog.branch.GetStrings()) == items
        dialog._on_branch_shut(wx.CommandEvent())
        assert pump(lambda: list(dialog.branch.GetStrings()) == newer)
    finally:
        dialog.Destroy()


def test_a_remote_branch_gone_after_the_fetch_is_said(frame, env):
    import subprocess
    from thechatplace.ui.dialogs import NewSessionDialog
    origin, clone = _cloned_repo(env)
    dialog = NewSessionDialog(frame, str(clone), feedback=env["feedback"].append)
    try:
        _read(dialog)
        dialog.branch.SetStringSelection("older (on origin)")
        subprocess.run(["git", "branch", "-D", "older"], cwd=origin, check=True,
                       capture_output=True)
        dialog.work_in.SetSelection(1)
        dialog._on_work_in()
        said = "older is no longer on the remote, so it would be a new branch."
        assert pump(lambda: said in env["feedback"], timeout=30)
        assert dialog.branch.GetValue() == "older"
        assert dialog.start_from.IsEnabled()       # a new branch: Start from is on
    finally:
        dialog.Destroy()


def test_start_during_the_fetch_says_it_waits_for_it(frame, env, monkeypatch):
    import threading
    from thechatplace import workplaces
    from thechatplace.ui.dialogs import NewSessionDialog
    _origin, clone = _cloned_repo(env)
    release = threading.Event()
    real_fetch = workplaces.fetch_remotes
    monkeypatch.setattr(workplaces, "fetch_remotes",
                        lambda git, info: release.wait(20) and real_fetch(git, info))
    dialog = NewSessionDialog(frame, str(clone), feedback=env["feedback"].append)
    try:
        _read(dialog)
        dialog.message.SetValue("hi")
        dialog.work_in.SetSelection(1)
        dialog._on_work_in()
        dialog.branch.SetValue("fix/waited")
        dialog._on_ok(None)
        waiting = "Getting the remote branches, then making the worktree."
        assert pump(lambda: waiting in env["feedback"], timeout=10)
        assert dialog._making and not dialog.start_btn.IsEnabled()
        release.set()
        assert pump(lambda: dialog.GetReturnCode() == wx.ID_OK, timeout=30)
        assert dialog.worktree_said.startswith("Made worktree fix-waited on new branch")
    finally:
        release.set()
        dialog.Destroy()


def test_a_fetch_for_a_folder_left_or_a_closed_dialog_is_dropped(frame, env):
    from thechatplace.ui.dialogs import NewSessionDialog
    from thechatplace.workplaces import RepoInfo
    plain = env["tmp"] / "plain"
    plain.mkdir()
    dialog = NewSessionDialog(frame, str(plain), feedback=env["feedback"].append)
    stale = RepoInfo(top="x", main="x", common="x/.git", rel="", branch="old",
                     branches=["old"], busy=[], remotes=["origin/gone"])
    try:
        _read(dialog)
        dialog._remotes_fetched("C:\\some\\other\\folder", stale, "", "Couldn't fetch")
        assert dialog.branch.GetCount() == 0 and "Couldn't fetch" not in env["feedback"]
    finally:
        dialog.Destroy()
    dialog._remotes_fetched(str(plain), stale, "", "Couldn't fetch")   # closed: nothing


def test_a_failed_fetch_is_said_and_branch_keeps_what_it_had(frame, env):
    import subprocess
    from thechatplace.ui.dialogs import NewSessionDialog
    _origin, clone = _cloned_repo(env)
    subprocess.run(["git", "remote", "set-url", "origin", str(env["tmp"] / "gone")], cwd=clone,
                   check=True, capture_output=True)
    dialog = NewSessionDialog(frame, str(clone), feedback=env["feedback"].append)
    try:
        _read(dialog)
        dialog.work_in.SetSelection(1)
        dialog._on_work_in()
        said = ("Couldn't fetch from origin, so Branch lists its branches as they were at the "
                "last fetch.")
        assert pump(lambda: said in env["feedback"], timeout=30)
        assert "older (on origin)" in dialog.branch.GetStrings()
    finally:
        dialog.Destroy()


def test_start_goes_by_what_git_says_now_not_when_the_dialog_opened(frame, env, monkeypatch):
    # #587 review: worktrees made or removed in a terminal after the dialog
    # read the folder. Start reads git again, and Branch is brought up to date.
    import subprocess
    from thechatplace.ui.dialogs import NewSessionDialog
    boxes = []
    monkeypatch.setattr(wx, "MessageBox", lambda text, *a, **k: boxes.append(text) or wx.OK)
    repo = _git_repo(env["tmp"] / "Repo")             # on main, with older
    subprocess.run(["git", "checkout", "-q", "-b", "work"], cwd=repo, check=True,
                   capture_output=True)
    elsewhere = env["tmp"] / "MainTree"
    subprocess.run(["git", "worktree", "add", "-q", str(elsewhere), "main"], cwd=repo,
                   check=True, capture_output=True)
    dialog = NewSessionDialog(frame, str(repo), feedback=env["feedback"].append)
    try:
        _read(dialog)
        assert list(dialog.branch.GetStrings()) == [
            "older", "work (checked out in this folder)", "main (in use in another worktree)"]
        dialog.message.SetValue("hi")
        dialog.work_in.SetSelection(1)
        dialog._on_work_in()
        # older is taken after the read: refused, and Branch now says so.
        subprocess.run(["git", "worktree", "add", "-q", str(env["tmp"] / "OlderTree"), "older"],
                       cwd=repo, check=True, capture_output=True)
        dialog.branch.SetValue("older")
        dialog._on_ok(None)
        assert pump(lambda: boxes, timeout=15)
        assert boxes[0].startswith("older is in use in another worktree, at ")
        assert "older (in use in another worktree)" in dialog.branch.GetStrings()
        assert dialog.branch.GetValue() == "older"       # what you chose stays
        # main is freed after the read: Start uses it rather than refusing.
        subprocess.run(["git", "worktree", "remove", str(elsewhere)], cwd=repo, check=True,
                       capture_output=True)
        dialog.branch.SetValue("main (in use in another worktree)")
        dialog._on_ok(None)
        assert pump(lambda: dialog.GetReturnCode() == wx.ID_OK, timeout=30)
        assert len(boxes) == 1
        assert dialog.worktree_said == "Made worktree main on existing branch main."
    finally:
        dialog.Destroy()


def test_continue_here_has_no_folder_choices(frame):
    from thechatplace.ui.dialogs import NewSessionDialog
    dialog = NewSessionDialog(frame, "C:\\G\\Repo", continue_from="Work")
    try:
        assert not dialog.folder.IsEditable()
        for control in (dialog.github_btn, dialog.work_in, dialog.branch, dialog.start_from):
            assert not control.IsShown()
    finally:
        dialog.Destroy()


def _repo_dialog(frame, root, said):
    from thechatplace.ui.dialogs import GitHubRepoDialog
    return GitHubRepoDialog(frame, "gh", str(root), said.append)


def test_from_github_lists_filters_and_uses_a_clone(frame, env, monkeypatch):
    import sys
    from pathlib import Path
    from thechatplace import workplaces
    monkeypatch.setattr(workplaces, "_gh", lambda gh: [
        sys.executable, str(Path(__file__).resolve().parent / "fake_gh.py")])
    monkeypatch.setattr(workplaces, "list_github_repos", lambda gh: [])
    said = []
    dialog = _repo_dialog(frame, env["tmp"], said)
    try:
        assert pump(lambda: said == ["0 repositories."])  # the background list
        assert dialog.search.GetName().endswith(f"Clones go into {env['tmp']}")
        dialog._loaded = False
        dialog._filter()
        assert dialog.list.GetString(0) == "Loading your repositories…"
        said.clear()
        dialog.loaded([workplaces.GitHubRepo("me/Alpha", "First tool"),
                       workplaces.GitHubRepo("me/Beta", "Second, like me/Alpha", True)])
        assert said == ["2 repositories."]
        assert dialog.list.GetStrings() == ["me/Alpha: First tool",
                                            "me/Beta, private: Second, like me/Alpha"]
        dialog.search.SetValue("second")
        assert dialog.list.GetStrings() == ["me/Beta, private: Second, like me/Alpha"]
        assert dialog.list_label.GetLabel() == "&Repositories (1 of 2):"
        # owner/name is that repository, not one that mentions it.
        dialog.search.SetValue("me/alpha")
        assert dialog.list.GetStrings() == ["me/Alpha: First tool"]
        dialog.search.SetValue("someone/Else")
        assert dialog.list.GetString(0) == key_name("Not one of yours: Enter uses someone/Else.")
        assert dialog.chosen_repo() == "someone/Else"
        dialog.search.SetValue("nothing here")
        dialog.choose()
        assert said[-1] == "Type owner/name, or choose one of your repositories."
        said.clear()
        dialog.search.SetValue("beta")
        dialog.choose()
        assert not dialog.search.IsEnabled()  # cloning
        assert pump(lambda: dialog.folder is not None, timeout=30)
        assert dialog.folder == env["tmp"] / "Beta" and dialog.GetReturnCode() == wx.ID_OK
        assert said == [f"Cloning me/Beta into {env['tmp'] / 'Beta'}. Cancel stops it.",
                        "Cloned me/Beta."]
    finally:
        dialog.Destroy()
    # Again: already there, so it's used as it is.
    said.clear()
    dialog = _repo_dialog(frame, env["tmp"], said)
    try:
        dialog.loaded([workplaces.GitHubRepo("me/Beta")])
        dialog.choose()
        assert dialog.folder == env["tmp"] / "Beta"
        assert said[-1] == f"me/Beta is already in {env['tmp'] / 'Beta'}."
    finally:
        dialog.Destroy()


def test_from_github_cancel_stops_the_clone(frame, env, monkeypatch):
    import sys
    from pathlib import Path
    from thechatplace import workplaces
    monkeypatch.setattr(workplaces, "_gh", lambda gh: [
        sys.executable, str(Path(__file__).resolve().parent / "fake_gh.py")])
    monkeypatch.setattr(workplaces, "list_github_repos", lambda gh: [])
    monkeypatch.setenv("FAKE_GH_MODE", "hang")
    dialog = _repo_dialog(frame, env["tmp"], [])
    try:
        dialog.loaded([workplaces.GitHubRepo("me/Slow")])
        dialog.choose()
        clone = dialog._clone
        event = wx.CommandEvent(wx.wxEVT_BUTTON, wx.ID_CANCEL)
        dialog._on_cancel(event)
        assert dialog._clone is None and dialog.GetReturnCode() == wx.ID_CANCEL
        clone.wait(15)
        assert not clone.staging.exists() and not (env["tmp"] / "Slow").exists()
    finally:
        dialog.Destroy()
    wx.GetApp().ProcessPendingEvents()  # the cancelled clone's answer, to a closed dialog


def test_from_github_never_touches_a_folder_that_is_something_else(frame, env, monkeypatch):
    from thechatplace import workplaces
    monkeypatch.setattr(workplaces, "list_github_repos", lambda gh: [])
    boxes = []
    monkeypatch.setattr(wx, "MessageBox", lambda text, *a, **k: boxes.append(text) or wx.OK)
    (env["tmp"] / "Taken").mkdir()
    dialog = _repo_dialog(frame, env["tmp"], [])
    try:
        dialog.loaded([], "To get started with GitHub CLI, please run: gh auth login")
        assert "gh auth login" in dialog.status.GetLabel()
        assert dialog.list.GetStrings() == [
            "Couldn't list your repositories. To get started with GitHub CLI, please run: "
            "gh auth login"]
        dialog.search.SetValue("me/Taken")
        dialog.choose()
        assert dialog.folder is None and "isn't a clone of me/Taken" in boxes[-1]
        assert list((env["tmp"] / "Taken").iterdir()) == []
    finally:
        dialog.Destroy()


def test_from_github_without_gh_says_how_to_get_it(frame, monkeypatch):
    from thechatplace import workplaces
    from thechatplace.ui.dialogs import NewSessionDialog
    monkeypatch.setattr(workplaces, "find_gh", lambda: None)
    boxes = []
    monkeypatch.setattr(wx, "MessageBox", lambda text, *a, **k: boxes.append(text) or wx.OK)
    dialog = NewSessionDialog(frame, "C:\\G")
    try:
        dialog.on_github()
        assert "cli.github.com" in boxes[-1]
    finally:
        dialog.Destroy()


# -- background work keeps the turn open (#161) ----------------------------------------------


def _answered_with_background(frame, runner, text="Started the build.", tasks=("Windows build",),
                              denials=()):
    runner.waiting_on_background = True
    runner.background_tasks = list(tasks)
    frame._on_turn_event({"id": "own-1"}, "Hub probe", TurnEvent(
        "waiting", text=text, denials=list(denials), data={"tasks": list(tasks)}))


def test_a_reply_with_background_work_is_said_and_the_turn_stays_open(frame, env, fake_runner):
    runner = _start(frame, fake_runner)
    _answered_with_background(frame, runner)
    assert env["spoken"][-1] == ("Hub probe replied. Started the build. "
                                 "Still running in the background: Windows build.")
    assert frame._runners["own-1"] is runner  # still running: Stop still ends it
    assert frame.turn_status.GetLabel() == (
        "Claude answered. Still running in the background: Windows build. "
        "What you send goes to Claude now.")
    frame.on_turn_status()
    assert env["feedback"][-1] == (
        "Hub probe: Claude answered. Still running in the background: Windows build. "
        "The turn has run for 1 minute 15 seconds; Claude carries on when the work finishes.")
    # When Claude carries on and finishes, the turn ends as any turn does.
    runner.waiting_on_background = False
    frame._on_turn_event({"id": "own-1"}, "Hub probe", TurnEvent("finished", text="Built."))
    assert env["spoken"][-1] == "Hub probe replied. Built."
    assert "own-1" not in frame._runners


def test_background_work_ending_with_no_new_answer_isnt_notified_again(frame, env, fake_runner,
                                                                      monkeypatch):
    monkeypatch.setattr(frame, "_app_is_active", lambda: False)
    runner = _start(frame, fake_runner)
    _answered_with_background(frame, runner)
    before = len(env["notified"])
    runner.waiting_on_background = False
    frame._on_turn_event({"id": "own-1"}, "Hub probe", TurnEvent(
        "finished", data={"after_background": True}))
    assert "own-1" not in frame._runners
    assert len(env["notified"]) == before
    # A turn that ends with an answer is still notified.
    runner = _start(frame, fake_runner)
    frame._on_turn_event({"id": "own-1"}, "Hub probe", TurnEvent("finished", text="Built."))
    assert env["notified"][-1] == ("Hub probe finished", "Built.", "own:own-1")


def test_send_while_waiting_on_background_work_goes_straight_to_claude(frame, env, fake_runner):
    runner = _start(frame, fake_runner)
    _answered_with_background(frame, runner)
    frame.reply_text.SetValue("Meanwhile, tidy the README")
    frame.on_send()
    assert runner.follow_ups == [("Meanwhile, tidy the README", [])]
    assert frame._queued == {}
    assert frame.reply_text.GetValue() == ""
    assert env["feedback"][-1] == "Sent to Hub probe: Meanwhile, tidy the README."
    assert len(fake_runner.instances) == 1
    # Claude is on it now: the next message queues as usual.
    frame.reply_text.SetValue("And then this")
    frame.on_send()
    assert frame._queued == {"own-1": ["And then this"]}


def test_messages_queued_before_the_reply_go_in_when_claude_waits(frame, env, fake_runner):
    runner = _start(frame, fake_runner)
    frame.reply_text.SetValue("second")
    frame.on_send()
    assert frame._queued == {"own-1": ["second"]}
    _answered_with_background(frame, runner)
    assert runner.follow_ups == [("second", None)]
    assert frame._queued == {}
    assert env["feedback"][-1] == "Sent your queued message. Hub probe is working."


def test_a_queued_message_stays_queued_if_claude_already_moved_on(frame, env, fake_runner):
    runner = _start(frame, fake_runner)
    frame.reply_text.SetValue("second")
    frame.on_send()
    runner.send_follow_up = lambda prompt, images=None: False
    _answered_with_background(frame, runner)
    assert frame._queued == {"own-1": ["second"]}


def test_refusals_said_with_background_work_are_not_said_again(frame, env, fake_runner):
    runner = _start(frame, fake_runner)
    _answered_with_background(frame, runner, denials=["Write a"])
    assert "1 tool was refused: Write a" in env["spoken"][-1]
    assert env["spoken"][-1].endswith("Still running in the background: Windows build.")
    runner.waiting_on_background = False
    frame._on_turn_event({"id": "own-1"}, "Hub probe", TurnEvent("finished", text="Built."))
    assert env["spoken"][-1] == "Hub probe replied. Built."
    # Not said again, but the session is still left needing you.
    own = frame.store.get("own-1")
    assert own.state == "needs you" and own.detail == "1 tool was refused"


def test_the_list_says_a_session_answered_and_is_waiting_on_background_work(frame, env,
                                                                         fake_runner):
    runner = _start(frame, fake_runner)
    _answered_with_background(frame, runner)

    def row():
        return next((frame.session_list.GetString(i)
                     for i in range(frame.session_list.GetCount())
                     if frame.session_list.GetString(i).startswith("Hub probe")), "")
    assert pump(lambda: "answered, background work running" in row())


def test_a_background_update_changes_the_turn_status(frame, env, fake_runner):
    runner = _start(frame, fake_runner)
    _answered_with_background(frame, runner, tasks=("Build", "Watch CI"))
    assert "Build; Watch CI." in frame.turn_status.GetLabel()
    runner.background_tasks = ["Watch CI"]
    frame._on_turn_event({"id": "own-1"}, "Hub probe",
                         TurnEvent("background", data={"tasks": ["Watch CI"]}))
    assert "background: Watch CI. What" in frame.turn_status.GetLabel()


# -- Claude's timers and watches end with the turn (#749) --------------------------------------

#: A Friday afternoon, 1:00 PM local time, for the waits' times.
WAITS_NOW = datetime.datetime(2026, 11, 27, 13, 0)
LOST_2PM = ("This chat ends when Claude's reply does, so the check Claude set for 2:00 PM "
            "won't run.")


def _waits_data(*waits, **more):
    return {"waits": [w.to_dict() for w in waits] or [Wait(
        "cron", set_at=WAITS_NOW.timestamp(), cron="0 14 27 11 *").to_dict()], **more}


@pytest.fixture
def waits_now(monkeypatch):
    from thechatplace import scheduled_waits
    monkeypatch.setattr(scheduled_waits, "local_now", lambda: WAITS_NOW)


def test_a_timer_lost_with_the_turn_is_said_after_the_reply(frame, env, fake_runner, waits_now,
                                                            monkeypatch):
    monkeypatch.setattr(frame, "_app_is_active", lambda: False)
    _start(frame, fake_runner)
    frame._on_turn_event({"id": "own-1"}, "Hub probe", TurnEvent(
        "finished", text="I'll check again at 2:00 PM.", data=_waits_data()))
    assert env["spoken"][-1] == f"Hub probe replied. I'll check again at 2:00 PM. {LOST_2PM}"
    assert frame._last_announcement == env["spoken"][-1]  # Repeat says it all
    assert env["notified"][-1] == ("Hub probe finished",
                                   f"I'll check again at 2:00 PM. {LOST_2PM}", "own:own-1")
    # Once a turn: a turn after it that sets nothing says nothing of it.
    _start(frame, fake_runner)
    frame._on_turn_event({"id": "own-1"}, "Hub probe", TurnEvent("finished", text="Done."))
    assert env["spoken"][-1] == "Hub probe replied. Done."


def test_a_turn_without_waits_says_nothing_of_them(frame, env, fake_runner, waits_now):
    _start(frame, fake_runner)
    frame._on_turn_event({"id": "own-1"}, "Hub probe", TurnEvent("waits", data=_waits_data()))
    # One Claude Code wrote to disk is its own to run.
    kept = _waits_data(Wait("cron", set_at=WAITS_NOW.timestamp(), cron="0 14 27 11 *",
                            durable=True))
    frame._on_turn_event({"id": "own-1"}, "Hub probe", TurnEvent("finished", text="Done.",
                                                                 data=kept))
    assert env["spoken"][-1] == "Hub probe replied. Done."
    assert frame.store.get("own-1").reply_notes == {}


def test_a_failed_or_stopped_turn_says_its_lost_timer_too(frame, env, fake_runner, waits_now):
    _start(frame, fake_runner)
    frame._on_turn_event({"id": "own-1"}, "Hub probe", TurnEvent(
        "failed", text="Stopped.", is_error=True, data=_waits_data()))
    assert env["spoken"][-1].endswith(f"Stopped. {LOST_2PM}")
    assert env["spoken"][-1].count("This chat ends") == 1


def test_a_lost_timer_after_background_work_is_said_with_the_chats_name(frame, env, fake_runner,
                                                                       waits_now):
    runner = _start(frame, fake_runner)
    _answered_with_background(frame, runner)
    assert "This chat ends" not in env["spoken"][-1]  # still running: not lost yet
    runner.waiting_on_background = False
    frame._on_turn_event({"id": "own-1"}, "Hub probe", TurnEvent(
        "finished", data=_waits_data(after_background=True)))
    # Queued behind whatever is being said, not cutting it off.
    assert env["feedback"][-1] == f"Hub probe: {LOST_2PM}"
    assert frame._last_announcement == f"Hub probe: {LOST_2PM}"


def test_a_lost_timer_is_kept_after_its_reply_in_the_messages_list(frame, env, fake_runner,
                                                                   waits_now):
    add_transcript(env, "C:\\G\\Scratch", "own-1", [
        user_text("Check the PR at 2"),
        assistant_block(text_block("I'll check again at 2:00 PM."), "m1")])
    _start(frame, fake_runner)
    frame._on_turn_event({"id": "own-1"}, "Hub probe", TurnEvent(
        "finished", text="I'll check again at 2:00 PM.",
        data=_waits_data(reply_message_id="m1", reply_uuid="u1")))
    # Kept with its date, as it's read on a later day.
    kept = LOST_2PM.replace("2:00 PM", "2:00 PM on Friday, November 27")
    assert frame.store.get("own-1").reply_notes == {"m1": kept}
    row = f"Claude: I'll check again at 2:00 PM. {kept}"
    assert pump(lambda: row in list(frame.chat_list.GetStrings()))
    reply = next(m for m in frame._chat_messages if m.key == "m1")
    assert reply.whole == f"I'll check again at 2:00 PM.\n\n{kept}"
    frame.speech.full_messages_in_list = True
    assert frame._message_item_text(frame._chat_keys.index("m1")) == row
    # Kept in The Chat Place's own store, so it's there after a restart.
    again = OwnSessionStore(env["tmp"] / "own.json")
    again.load()
    assert again.get("own-1").reply_notes == {"m1": kept}


def test_an_agent_conversation_member_says_its_lost_timer_after_the_conversation_does(
        frame, env, fake_runner, waits_now, monkeypatch):
    said = []
    monkeypatch.setattr(frame, "_agent_quiet", lambda provider, session_id: True)
    monkeypatch.setattr(frame, "_agent_turn_ended",
                        lambda *a, **k: said.append(("conversation", frame._last_announcement)))
    _start(frame, fake_runner)
    frame._on_turn_event({"id": "own-1"}, "Hub probe", TurnEvent(
        "finished", text="I'll check again at 2:00 PM.", data=_waits_data()))
    assert said and "This chat ends" not in said[0][1]  # not before the conversation's word
    assert pump(lambda: frame._last_announcement == f"Hub probe: {LOST_2PM}")
    assert env["feedback"][-1] == f"Hub probe: {LOST_2PM}"


def test_a_long_replys_notification_still_has_the_lost_timer(frame, env, fake_runner, waits_now,
                                                             monkeypatch):
    monkeypatch.setattr(frame, "_app_is_active", lambda: False)
    _start(frame, fake_runner)
    long_reply = "I'll check again at 2:00 PM. " + "Here is a lot more about it. " * 20
    frame._on_turn_event({"id": "own-1"}, "Hub probe", TurnEvent(
        "finished", text=long_reply, data=_waits_data()))
    assert env["notified"][-1][1] == f"I'll check again at 2:00 PM. {LOST_2PM}"
    assert env["spoken"][-1].endswith(LOST_2PM)
    # A first sentence too long to leave room is cut, never the line.
    _start(frame, fake_runner)
    frame._on_turn_event({"id": "own-1"}, "Hub probe", TurnEvent(
        "finished", text="word " * 80, data=_waits_data()))
    shown = env["notified"][-1][1]
    assert shown.endswith(LOST_2PM) and len(shown) <= 250


def test_quitting_mid_turn_keeps_the_lost_timer_after_its_reply(frame, env, fake_runner,
                                                                waits_now):
    _start(frame, fake_runner)
    frame._save_turn_end_while_closing("own-1", TurnEvent(
        "failed", text="Stopped.", is_error=True, data=_waits_data(reply_message_id="m1")))
    assert frame.store.get("own-1").reply_notes == {
        "m1": LOST_2PM.replace("2:00 PM", "2:00 PM on Friday, November 27")}


# -- #749 Part 2: the chat stays open for Claude's checks --------------------------------------

def _two_pm():
    return Wait("cron", tool_use_id="t1", set_at=WAITS_NOW.timestamp(), cron="0 14 27 11 *")


@pytest.fixture
def kept_now(monkeypatch, waits_now):
    from thechatplace import scheduled_waits
    monkeypatch.setattr(scheduled_waits, "wall_clock", lambda: WAITS_NOW.timestamp())


def _kept_open(frame, runner, text="I'll check again at 2:00 PM.", far=(), **more):
    """The runner kept the turn open for a check at 2:00 PM, and said so."""
    runner.waiting_for_waits = True
    runner.held = [_two_pm()]
    frame._on_turn_event({"id": "own-1"}, "Hub probe", TurnEvent("waiting", text=text, data={
        "tasks": [], "scheduled": True, "waits": [_two_pm().to_dict()],
        "far": [w.to_dict() for w in far], "reply_message_id": "m1", **more}))


def test_a_chat_kept_open_for_a_check_says_so_with_its_reply(frame, env, fake_runner, kept_now,
                                                             monkeypatch):
    monkeypatch.setattr(frame, "_app_is_active", lambda: False)
    runner = _start(frame, fake_runner)
    _kept_open(frame, runner)
    assert env["spoken"][-1] == ("Hub probe replied. I'll check again at 2:00 PM. "
                                 "Scheduled check at 2:00 PM.")
    assert env["notified"][-1][:2] == ("Hub probe answered",
                                       "I'll check again at 2:00 PM. Scheduled check at 2:00 PM.")
    assert frame._runners["own-1"] is runner  # still open: Stop still ends it
    assert frame.turn_status.GetLabel() == (
        "Claude answered. Scheduled check at 2:00 PM. What you send goes to Claude now.")
    frame.on_turn_status()
    assert env["feedback"][-1] == (
        "Hub probe: Claude answered. Scheduled check at 2:00 PM. The chat stays open for it, "
        "and what you send goes to Claude now.")
    # The row: working, with the next check.
    assert frame._kept_open_detail(runner) == "answered, next check at 2:00 PM"
    assert frame.store.get("own-1").reply_notes == {}  # nothing lost


def test_a_check_too_far_away_is_said_and_kept_after_the_reply(frame, env, fake_runner, kept_now):
    runner = _start(frame, fake_runner)
    far = Wait("cron", tool_use_id="t9", set_at=WAITS_NOW.timestamp(), cron="0 14 10 12 *")
    _kept_open(frame, runner, far=[far])
    line = ("That's more than 7 days away, too long to keep the chat open, so the check Claude "
            "set for 2:00 PM on Thursday, December 10 won't run.")
    assert env["spoken"][-1].endswith(f"Scheduled check at 2:00 PM. {line}")
    assert frame.store.get("own-1").reply_notes == {"m1": line}


def test_a_scheduled_checks_answer_is_said_as_one(frame, env, fake_runner, kept_now, monkeypatch):
    monkeypatch.setattr(frame, "_app_is_active", lambda: False)
    runner = _start(frame, fake_runner)
    _kept_open(frame, runner)
    # Claude Code starts the check by itself: the chat is working again.
    runner.waiting_for_waits = False
    frame._on_turn_event({"id": "own-1"}, "Hub probe", TurnEvent(
        "woke", data={"source": "schedule_wakeup"}))
    assert frame.turn_status.GetLabel().startswith("Claude is working")
    assert not frame._kept_open(runner)
    # A repeating one: its answer, and it stays open for the next.
    _kept_open(frame, runner, text="The checks passed.", woke="schedule_wakeup")
    assert env["spoken"][-1] == ("Hub probe, scheduled check: The checks passed. "
                                 "Scheduled check at 2:00 PM.")
    assert env["notified"][-1][0] == "Hub probe, scheduled check"
    # The last one: its answer ends the turn as any reply does.
    runner.waiting_for_waits = False
    frame._on_turn_event({"id": "own-1"}, "Hub probe", TurnEvent(
        "finished", text="All green.", data={"woke": "schedule_wakeup"}))
    assert env["spoken"][-1] == "Hub probe, scheduled check: All green."
    assert env["notified"][-1][:2] == ("Hub probe, scheduled check", "All green.")
    assert "own-1" not in frame._runners


def test_a_message_sent_while_kept_open_goes_straight_in(frame, env, fake_runner, kept_now):
    runner = _start(frame, fake_runner)
    _kept_open(frame, runner)
    frame.reply_text.SetValue("Any news?")
    frame.on_send()
    assert runner.follow_ups == [("Any news?", [])]
    assert len(fake_runner.instances) == 1  # the same process: Claude Code keeps its timer


def test_stop_on_a_chat_kept_open_says_first_which_checks_it_ends(frame, env, fake_runner,
                                                                  kept_now):
    runner = _start(frame, fake_runner)
    _kept_open(frame, runner)
    said = len(env["spoken"])
    frame.on_stop()
    assert runner.cancelled
    assert env["feedback"][-1] == "Stopping ends the check Claude set for 2:00 PM too."
    # The runner's end for a chat that was only waiting: no turn was
    # running, so none failed (0.6.7 bld12's real run).
    runner.waiting_for_waits = False
    frame._on_turn_event({"id": "own-1"}, "Hub probe", TurnEvent(
        "finished", data={"after_background": True, "idle_end": True,
                          "waits": [_two_pm().to_dict()], "held": True,
                          "reply_message_id": "m1"}))
    # Not said twice, but kept after the reply: "stopped waiting".
    assert not any("won't run" in text or "failed" in text for text in env["spoken"][said:])
    assert not any("failed" in text for text in env["feedback"])
    own = frame.store.get("own-1")
    assert (own.state, own.detail) == (IDLE, "") and "own-1" not in frame._runners
    assert frame.store.get("own-1").reply_notes == {
        "m1": "This chat stopped waiting, so the check Claude set for 2:00 PM on Friday, "
              "November 27 won't run."}


def test_quitting_names_chats_kept_open_in_the_work_is_running_question(frame, env, fake_runner,
                                                                       kept_now, monkeypatch):
    runner = _start(frame, fake_runner)
    _kept_open(frame, runner)
    asked = []
    monkeypatch.setattr(wx, "MessageBox",
                        lambda text, caption, style, *a, **k: asked.append((text, style)) or wx.NO)
    event = wx.CloseEvent(wx.wxEVT_CLOSE_WINDOW)
    event.SetCanVeto(True)
    frame._on_close(event)
    text, style = asked[-1]
    assert text == "1 chat is waiting for checks Claude set, which won't run if you quit. Quit anyway?"
    assert style & wx.NO_DEFAULT and style & wx.YES_NO
    assert event.GetVeto() and not runner.cancelled
    # With work running too, it's added to the same question.
    frame._runners["own-2"] = fake_runner(["claude"], "C:\\G\\Scratch", "go", lambda e: None)
    frame._on_close(event)
    assert asked[-1][0].startswith("Work is running in 1 Chat Place session. Quit anyway?")
    assert asked[-1][0].endswith(" 1 chat is waiting for checks Claude set, which won't run if you quit.")


def test_an_update_isnt_held_back_by_chats_kept_open_but_says_they_end(frame, env, fake_runner,
                                                                       kept_now, monkeypatch):
    from thechatplace.updater import AVAILABLE, CheckResult
    runner = _start(frame, fake_runner)
    _kept_open(frame, runner)
    frame.updates = FakeUpdates(CheckResult(AVAILABLE, "0.1.0", "0.2.0"))
    asked = []
    monkeypatch.setattr(wx, "MessageBox",
                        lambda text, caption, style, *a, **k: asked.append((text, style)) or wx.NO)
    run_check(frame)
    text, style = asked[-1]
    assert text.endswith("1 chat is waiting for checks Claude set, which won't run if you "
                         "install it now.")
    assert style & wx.NO_DEFAULT


def test_installing_an_update_ends_waiting_chats_and_keeps_their_line(frame, env, fake_runner,
                                                                      kept_now, monkeypatch):
    from types import SimpleNamespace
    from thechatplace.updater import AVAILABLE, CheckResult
    runner = _start(frame, fake_runner)
    _kept_open(frame, runner)
    runner.parser = SimpleNamespace(reply_message_id="m1", reply_uuid="")
    frame.updates = FakeUpdates(CheckResult(AVAILABLE, "0.1.0", "0.2.0"))
    monkeypatch.setattr(wx, "MessageBox", lambda *a, **k: wx.YES)
    run_check(frame)
    assert pump(lambda: frame.updates.calls == ["check", "download", "apply"])
    assert runner.cancelled
    assert frame.store.get("own-1").reply_notes == {
        "m1": "This chat stopped waiting, so the check Claude set for 2:00 PM on Friday, "
              "November 27 won't run."}


def test_a_chat_that_starts_waiting_after_the_update_question_holds_it_back(frame, env,
                                                                           fake_runner,
                                                                           kept_now):
    runner = _start(frame, fake_runner)
    _kept_open(frame, runner)
    frame._update_scheduled_ok = 0            # the question named none
    assert frame._update_blocked_by_turns()
    frame._update_scheduled_ok = 1
    assert not frame._update_blocked_by_turns()


def test_a_setting_changed_while_kept_open_says_it_waits_for_the_checks(frame, env, fake_runner,
                                                                        kept_now):
    runner = _start(frame, fake_runner)
    _kept_open(frame, runner)
    runner.held_for_waits = True
    own = frame.store.get("own-1")
    assert frame._from_next_turn(own) == (
        "from its next turn; it's waiting for checks Claude set, and until they end, they and "
        "what you send keep the old settings. Stop ends them")


def test_the_limit_on_chats_kept_open_is_a_setting(frame, env):
    from thechatplace.ui.dialogs import SettingsDialog
    assert speech.SpeechSettings().wait_limit == 3
    dialog = SettingsDialog(frame, speech.SpeechSettings(wait_limit=2), speech.default_options())
    try:
        assert dialog.wait_limit.GetValue() == 2
        assert dialog.wait_limit.GetMax() == 20 and dialog.wait_limit.GetMin() == 0
        dialog.wait_limit.SetValue(0)
        assert dialog.get_settings().wait_limit == 0
    finally:
        dialog.Destroy()
    path = env["tmp"] / "limit.json"
    speech.SpeechSettings(wait_limit=3).save(path)
    assert speech.SpeechSettings.load(path).wait_limit == 3
    for bad in (-1, 21, True, "5", None):
        path.write_text(json.dumps({"wait_limit": bad}), encoding="utf-8")
        assert speech.SpeechSettings.load(path).wait_limit == 3
    # The window's slots follow it.
    frame.speech.wait_limit = 1
    assert frame._wait_slots.take("a") and not frame._wait_slots.take("b")
    frame._wait_slots.release("a")


# -- #118: a Remote Control chat stays online between turns ----------------------------------

#: When a chat online since WAITS_NOW (1:00 PM) goes offline, three hours on.
ONLINE_UNTIL = datetime.datetime(2026, 11, 27, 16, 0).timestamp()
ONLINE_WORDS = ("Online on Remote Control until 4:00 PM: a message sent from claude.ai or "
                "the Claude app starts a turn.")


def test_how_long_a_chat_stays_online_is_a_setting(frame, env):
    from thechatplace.ui.dialogs import SettingsDialog
    assert speech.SpeechSettings().online_hours == 3
    dialog = SettingsDialog(frame, speech.SpeechSettings(online_hours=5), speech.default_options())
    try:
        assert dialog.online_hours.GetValue() == 5
        assert dialog.online_hours.GetMax() == 24 and dialog.online_hours.GetMin() == 0
        assert dialog.online_hours.GetName() == "Hours a Remote Control chat stays online"
        assert dialog.wait_limit.GetName() == "Claude chats kept open at once"
        # On one row, the limit first: Tab goes from one to the other.
        assert dialog.wait_limit.GetContainingSizer() is dialog.online_hours.GetContainingSizer()
        dialog.online_hours.SetValue(0)
        assert dialog.get_settings().online_hours == 0
    finally:
        dialog.Destroy()
    path = env["tmp"] / "online.json"
    speech.SpeechSettings(online_hours=12).save(path)
    assert speech.SpeechSettings.load(path).online_hours == 12
    for bad in (-1, 25, True, "3", None):
        path.write_text(json.dumps({"online_hours": bad}), encoding="utf-8")
        assert speech.SpeechSettings.load(path).online_hours == 3


def test_a_remote_control_turn_asks_to_stay_online_for_the_settings_hours(frame, env,
                                                                         fake_runner):
    _start(frame, fake_runner)
    assert fake_runner.instances[-1].online_seconds == 0  # Remote Control off: never
    frame._on_turn_event({"id": "own-1"}, "Hub probe", TurnEvent("finished", text="Done."))
    frame.speech.remote_control = True
    frame.reply_text.SetValue("again")
    frame.on_send()
    hours = fake_runner.instances[-1].online_seconds
    assert hours() == 3 * 3600
    # Read each time: a change counts for the chat already online.
    frame.speech.online_hours = 0
    assert hours() == 0


def _info(frame, title):
    return next(s for s in frame._snapshot.sessions if s.title == title)


def _online(frame, runner, text="Done.", **more):
    """The runner kept the turn open, idle, only to stay online for Remote
    Control until 4:00 PM, and said its reply."""
    runner.waiting_for_waits = True
    runner.held = []
    runner.online_until = ONLINE_UNTIL
    frame._on_turn_event({"id": "own-1"}, "Hub probe", TurnEvent("waiting", text=text, data={
        "tasks": [], "scheduled": True, "waits": [], "far": [], "online_until": ONLINE_UNTIL,
        "reply_message_id": "m1", **more}))


def test_a_chat_online_for_remote_control_is_idle_and_says_until_when(frame, env, fake_runner,
                                                                      kept_now, monkeypatch):
    monkeypatch.setattr(frame, "_app_is_active", lambda: False)
    frame.speech.remote_control = True
    runner = _start(frame, fake_runner)
    _online(frame, runner)
    # Said as any reply, with nothing added about staying online.
    assert env["spoken"][-1] == "Hub probe replied. Done."
    assert env["notified"][-1][:2] == ("Hub probe answered", "Done.")
    assert frame._runners["own-1"] is runner and frame._online_only(runner)
    assert frame.turn_status.GetLabel() == (
        f"Claude answered. {ONLINE_WORDS} What you send goes to Claude now.")
    frame.on_turn_status()
    assert env["feedback"][-1] == (
        f"Hub probe: Claude answered. {ONLINE_WORDS} What you send here goes to Claude now too.")
    # The row: idle, not working, and until when it's online.
    assert frame._online_detail(runner) == "Remote Control, online until 4:00 PM"
    frame.refresh_sessions()
    assert pump(lambda: not frame._snapshot_busy
                and _info(frame, "Hub probe").detail == "Remote Control, online until 4:00 PM")
    assert _info(frame, "Hub probe").state == IDLE
    # Not work running: quitting and updating don't ask about it.
    assert frame._running_turn_count() == 0 and frame._scheduled_chat_count() == 0
    assert frame._active_owned_turn_count() == 0
    assert frame._running_refusal("own-1", "busy") == (
        "That chat is online for Remote Control. Stop takes it offline.")
    # A message sent here goes straight in, to the same process.
    frame.reply_text.SetValue("Any news?")
    frame.on_send()
    assert runner.follow_ups == [("Any news?", [])]
    assert len(fake_runner.instances) == 1


def test_a_chat_online_and_waiting_for_a_check_says_both(frame, env, fake_runner, kept_now):
    frame.speech.remote_control = True
    runner = _start(frame, fake_runner)
    _kept_open(frame, runner)
    runner.online_until = ONLINE_UNTIL
    assert not frame._online_only(runner)  # a check holds it: still Claude's work
    assert frame._scheduled_chat_count() == 1
    assert frame._waits_words(runner) == f"Scheduled check at 2:00 PM. {ONLINE_WORDS}"
    assert frame._kept_open_detail(runner) == "answered, next check at 2:00 PM"


def test_a_message_from_remote_control_is_answered_and_said_as_a_reply(frame, env, fake_runner,
                                                                       kept_now, monkeypatch):
    monkeypatch.setattr(frame, "_app_is_active", lambda: False)
    frame.speech.remote_control = True
    runner = _start(frame, fake_runner)
    _online(frame, runner)
    # A message typed on claude.ai: the chat is working on it.
    runner.waiting_for_waits = False
    frame._on_turn_event({"id": "own-1"}, "Hub probe", TurnEvent(
        "woke", data={"source": REMOTE_WAKE}))
    assert frame._status_latest == "Hub probe: a message came in over Remote Control."
    assert frame.turn_status.GetLabel().startswith("Claude is working")
    assert not frame._online_only(runner)
    # Its answer, and it stays online.
    _online(frame, runner, text="Pong.", woke=REMOTE_WAKE)
    assert env["spoken"][-1] == "Hub probe replied over Remote Control. Pong."
    assert env["notified"][-1][:2] == ("Hub probe replied over Remote Control", "Pong.")
    # When the turn ends with that answer, it's said the same way.
    runner.waiting_for_waits = False
    frame._on_turn_event({"id": "own-1"}, "Hub probe", TurnEvent(
        "finished", text="Bye.", data={"woke": REMOTE_WAKE}))
    assert env["spoken"][-1] == "Hub probe replied over Remote Control. Bye."
    assert env["notified"][-1][:2] == ("Hub probe replied over Remote Control", "Bye.")
    assert "own-1" not in frame._runners


def test_turning_remote_control_off_takes_a_chat_online_offline_at_once(frame, env,
                                                                       fake_runner, kept_now,
                                                                       monkeypatch):
    frame.speech.remote_control = True
    runner = _start(frame, fake_runner)
    _online(frame, runner)
    monkeypatch.setattr(wx.Window, "FindFocus", staticmethod(lambda: frame.chat_list))
    monkeypatch.setattr(frame, "_choose", lambda title, prompt, choices, selection=None, **_:
                        choices.index("Off for this session"))
    frame.on_remote_control()
    # On a thread of its own: it takes the runner's lock (#663).
    assert pump(lambda: getattr(runner, "went_offline", 0) == 1)
    # Said as it's turned off; the chat's own load may be said after it.
    assert "Remote Control off for Hub probe. It's offline now." in env["feedback"]


def _went_offline(frame, runner):
    """The runner's end for a chat that was only kept open, idle."""
    runner.waiting_for_waits = False
    frame._on_turn_event({"id": "own-1"}, "Hub probe", TurnEvent(
        "finished", data={"after_background": True, "idle_end": True}))


def test_stop_on_a_chat_only_online_takes_it_offline_and_nothing_failed(frame, env, fake_runner,
                                                                       kept_now, monkeypatch):
    """0.6.7 bld12's real run: Stop on a chat that had answered and was only
    online said "the turn failed. Stopped.", left its row "needs you:
    Stopped" and counted it in the status bar's sessions that need you."""
    from thechatplace import sound_events as se
    monkeypatch.setattr(frame, "_app_is_active", lambda: False)
    frame.speech.remote_control = True
    frame.speech.sounds_on = True
    runner = _start(frame, fake_runner)
    _online(frame, runner)
    before = frame.store.get("own-1")
    said, notified, sounds = len(env["spoken"]), len(env["notified"]), len(env["sounds"])
    frame.on_stop()
    assert runner.cancelled
    # In Remote Control off's words, without "Remote Control off": it stays
    # on for the chat's next turn.
    assert env["feedback"][-1] == "Hub probe is offline now."
    assert _info(frame, "Hub probe").detail == ""
    _went_offline(frame, runner)
    assert "own-1" not in frame._runners
    assert not any("failed" in text or "Stopped" in text
                   for text in env["spoken"][said:] + env["feedback"])
    assert frame._status_latest == "Hub probe is offline now."
    assert len(env["notified"]) == notified
    assert env["sounds"][sounds:] == []
    # Left as it was: idle, not in Needs you, not unread, its last activity
    # its reply's.
    own = frame.store.get("own-1")
    assert (own.state, own.detail, own.unread) == (IDLE, "", before.unread)
    assert own.last_activity_ms == before.last_activity_ms
    assert own.remote_control == before.remote_control
    frame.refresh_sessions()
    assert pump(lambda: not frame._snapshot_busy)
    assert (_info(frame, "Hub probe").state, _info(frame, "Hub probe").detail) == (IDLE, "")
    assert frame._going_offline == set()


def test_stop_as_a_message_wakes_an_online_chat_is_a_turn_stopped(frame, env, fake_runner,
                                                                  kept_now):
    """The chat looked only online as Stop was pressed, but a message had
    just woken it: the runner stops a turn, so Stop says "Stopping.", never
    "is offline now." before "the turn failed"."""
    frame.speech.remote_control = True
    runner = _start(frame, fake_runner)
    _online(frame, runner)
    runner.wakes_at_stop = True
    frame.on_stop()
    assert runner.cancelled and not getattr(runner, "idle_end", False)
    assert env["feedback"][-1] == "Stopping."
    assert not any("offline now" in text for text in env["feedback"])
    assert frame._going_offline == set()
    frame._on_turn_event({"id": "own-1"}, "Hub probe", TurnEvent(
        "failed", text="Stopped.", is_error=True))
    assert env["spoken"][-1] == "Hub probe: the turn failed. Stopped."


def test_a_chat_woken_as_remote_control_is_turned_off_isnt_shown_idle(frame, env, fake_runner,
                                                                      kept_now, monkeypatch):
    """Being taken offline hides a chat's "online until" and keeps it from
    looking at work while its process ends. A message that wakes it at that
    moment is a turn at work, and if that turn then waits for a check, the
    row says so."""
    from thechatplace.sessions import WORKING
    frame.speech.remote_control = True
    runner = _start(frame, fake_runner)
    _online(frame, runner)
    monkeypatch.setattr(wx.Window, "FindFocus", staticmethod(lambda: frame.chat_list))
    monkeypatch.setattr(frame, "_choose", lambda title, prompt, choices, selection=None, **_:
                        choices.index("Off for this session"))
    frame.on_remote_control()
    assert frame._going_offline == {"own-1"} and frame._leaving("own-1", runner)
    # A message woke it first: at work, before the runner has said so.
    runner.waiting_for_waits = False
    assert not frame._leaving("own-1", runner)
    frame.refresh_sessions()
    assert pump(lambda: not frame._snapshot_busy and _info(frame, "Hub probe").state == WORKING)
    frame._on_turn_event({"id": "own-1"}, "Hub probe", TurnEvent(
        "woke", data={"source": REMOTE_WAKE}))
    assert frame._going_offline == set()
    # Its turn sets a check, and the chat is kept open for that.
    _kept_open(frame, runner)
    frame.refresh_sessions()
    assert pump(lambda: not frame._snapshot_busy
                and _info(frame, "Hub probe").detail == "answered, next check at 2:00 PM")
    # And held for a check with the mark still set (no "woke" ever came):
    # the check is what the row says.
    frame._going_offline.add("own-1")
    assert not frame._leaving("own-1", runner)


def test_quitting_leaves_a_chat_that_was_only_online_as_it_was(frame, env, fake_runner,
                                                              kept_now):
    frame.speech.remote_control = True
    runner = _start(frame, fake_runner)
    _online(frame, runner)
    frame._open = None  # read, and you've moved on
    before = frame.store.get("own-1")
    frame._save_turn_end_while_closing("own-1", TurnEvent(
        "finished", data={"after_background": True, "idle_end": True}))
    own = frame.store.get("own-1")
    assert (own.state, own.unread, own.last_activity_ms) == (
        IDLE, before.unread, before.last_activity_ms)
    assert not own.unread


def test_quitting_leaves_a_chat_waiting_for_a_check_idle_with_what_wont_run(frame, env,
                                                                           fake_runner,
                                                                           kept_now):
    """The quit question says the checks "won't run if you quit". Next time
    the chat is idle, not "needs you: Stopped", and the line after its
    reply says which check didn't run."""
    runner = _start(frame, fake_runner)
    _kept_open(frame, runner)
    frame._save_turn_end_while_closing("own-1", TurnEvent(
        "finished", data={"after_background": True, "idle_end": True,
                          "waits": [_two_pm().to_dict()], "held": True,
                          "reply_message_id": "m1"}))
    own = frame.store.get("own-1")
    assert (own.state, own.detail) == (IDLE, "")
    assert own.reply_notes == {
        "m1": "This chat stopped waiting, so the check Claude set for 2:00 PM on Friday, "
              "November 27 won't run."}


def test_a_chat_that_goes_offline_by_itself_leaves_the_status_bar_alone(frame, env,
                                                                        fake_runner, kept_now):
    """Its time up, or its place given to a check: "<chat> finished." used
    to replace what the status bar said of it going offline."""
    frame.speech.remote_control = True
    runner = _start(frame, fake_runner)
    _online(frame, runner)
    frame._on_turn_event({"id": "own-1"}, "Hub probe", TurnEvent(
        "offline", data={"reason": "check"}))
    said = frame._status_latest
    assert said.startswith("Hub probe went offline for Remote Control, to keep a check")
    _went_offline(frame, runner)
    assert frame._status_latest == said and "own-1" not in frame._runners


def test_an_answer_to_another_chats_message_is_spoken_in_an_agent_conversation(
        frame, env, fake_runner, kept_now, monkeypatch):
    """A member of an agent conversation is quiet while the conversation
    waits for it. A reply to a message another chat sent it is nobody's
    there to say, so it's said as an ordinary reply."""
    monkeypatch.setattr(frame, "_app_is_active", lambda: False)
    frame.speech.remote_control = True
    runner = _start(frame, fake_runner)
    _online(frame, runner)
    monkeypatch.setattr(frame, "_agent_quiet", lambda provider, native_id: True)
    said = len(env["spoken"])
    _online(frame, runner, text="Quiet one.")
    assert env["spoken"][said:] == []  # the conversation's to say
    _online(frame, runner, text="It is.", peer="Review chat")
    assert env["spoken"][-1] == "Hub probe replied. It is."
    runner.waiting_for_waits = False
    frame._on_turn_event({"id": "own-1"}, "Hub probe", TurnEvent(
        "finished", text="All green.", data={"peer": "Review chat"}))
    assert env["spoken"][-1] == "Hub probe replied. All green."


def test_stop_during_a_turn_in_a_chat_on_remote_control_is_still_stopped(frame, env,
                                                                        fake_runner, kept_now):
    frame.speech.remote_control = True
    runner = _start(frame, fake_runner)
    frame.on_stop()
    assert env["feedback"][-1] == "Stopping."
    frame._on_turn_event({"id": "own-1"}, "Hub probe", TurnEvent(
        "failed", text="Stopped.", is_error=True))
    assert env["spoken"][-1] == "Hub probe: the turn failed. Stopped."
    assert frame.store.get("own-1").state == NEEDS_YOU and runner.cancelled


def test_a_chat_whose_time_online_is_up_isnt_left_unread_or_moved(frame, env, fake_runner,
                                                                  kept_now):
    """Nothing happened in it: no "new reply" for a chat you've read, and
    its last activity is still its reply's."""
    frame.speech.remote_control = True
    runner = _start(frame, fake_runner)
    _online(frame, runner)
    frame._open = None  # reading another chat by the time it goes offline
    before = frame.store.get("own-1")
    assert not before.unread
    _went_offline(frame, runner)
    own = frame.store.get("own-1")
    assert not own.unread and own.last_activity_ms == before.last_activity_ms
    assert own.state == IDLE


def test_turning_remote_control_off_rewrites_the_chats_row_once(frame, env, fake_runner,
                                                                kept_now, monkeypatch):
    """0.6.7 bld12's real run: the row was written twice, first without
    "Remote Control" at its end but still "online until 8:37 AM", then
    again at the turn's end, and a screen reader read both."""
    from thechatplace.ui import main_frame
    frame.speech.remote_control = True
    runner = _start(frame, fake_runner)
    _online(frame, runner)
    frame.refresh_sessions()
    assert pump(lambda: not frame._snapshot_busy
                and _info(frame, "Hub probe").detail == "Remote Control, online until 4:00 PM")

    def row():
        return next(frame.session_list.GetString(i)
                    for i in range(frame.session_list.GetCount())
                    if frame.session_list.GetString(i).startswith("Hub probe"))
    assert pump(lambda: "online until 4:00 PM" in row())
    written = []
    real = main_frame.set_row_text

    def set_row_text(listbox, index, text):
        if listbox is frame.session_list and text.startswith("Hub probe"):
            written.append(text)
        real(listbox, index, text)
    monkeypatch.setattr(main_frame, "set_row_text", set_row_text)
    monkeypatch.setattr(wx.Window, "FindFocus", staticmethod(lambda: frame.session_list))
    select(frame, "Hub probe")
    monkeypatch.setattr(frame, "_choose", lambda title, prompt, choices, selection=None, **_:
                        choices.index("Off for this session"))
    frame.on_remote_control()
    assert "Remote Control off for Hub probe. It's offline now." in env["feedback"]
    # Written at once as it stays: no "online until", no "Remote Control".
    assert len(written) == 1 and "online until" not in written[0]
    assert "Remote Control" not in written[0]
    # A refresh while its process is still ending leaves it idle: not
    # online again, and not working.
    frame.refresh_sessions()
    assert pump(lambda: not frame._snapshot_busy)
    assert (_info(frame, "Hub probe").state, _info(frame, "Hub probe").detail) == (IDLE, "")
    assert pump(lambda: getattr(runner, "went_offline", 0) == 1)
    _went_offline(frame, runner)
    assert pump(lambda: not frame._snapshot_busy and "own-1" not in frame._runners)
    frame.refresh_sessions()
    assert pump(lambda: not frame._snapshot_busy)
    assert len(written) == 1 and row() == written[0]


def test_a_message_from_another_chat_starts_a_turn_and_is_said_as_one(frame, env, fake_runner,
                                                                      kept_now, monkeypatch):
    """0.6.7 bld12's real run: another chat's message to a chat that was
    only online was announced as "replied over Remote Control"."""
    from thechatplace import sound_events as se
    monkeypatch.setattr(frame, "_app_is_active", lambda: False)
    frame.speech.remote_control = True
    frame.speech.sounds_on = True
    runner = _start(frame, fake_runner)
    _online(frame, runner)
    runner.waiting_for_waits = False
    frame._on_turn_event({"id": "own-1"}, "Hub probe", TurnEvent(
        "woke", data={"source": REMOTE_WAKE}))
    said = len(env["spoken"])
    # Loaded: the messages list says the message as it arrives there, so
    # here it's only the status bar's.
    frame._on_turn_event({"id": "own-1"}, "Hub probe", TurnEvent(
        "peer", text="Is the build green?", data={"sender": "Review chat"}))
    assert frame._status_latest == "Hub probe: message from Review chat."
    assert env["spoken"][said:] == []
    # Its reply is a reply like any other, not one "over Remote Control".
    _online(frame, runner, text="It is.")
    assert env["spoken"][-1] == "Hub probe replied. It is."
    assert env["notified"][-1][:2] == ("Hub probe answered", "It is.")
    # Not loaded: said here, as a message from another chat is, with its sound.
    frame._open = None
    runner.waiting_for_waits = False
    frame._on_turn_event({"id": "own-1"}, "Hub probe", TurnEvent(
        "woke", data={"source": REMOTE_WAKE}))
    sounds = len(env["sounds"])
    frame._on_turn_event({"id": "own-1"}, "Hub probe", TurnEvent(
        "peer", text="And the tests?", data={"sender": "Review chat"}))
    assert env["spoken"][-1] == "Hub probe: message from Review chat. And the tests?"
    assert env["sounds"][sounds:] == [se.PEER]
    frame._on_turn_event({"id": "own-1"}, "Hub probe", TurnEvent(
        "peer", text="Who is this?", data={"sender": ""}))
    assert env["spoken"][-1] == "Hub probe: message from another session. Who is this?"


def test_the_session_count_agrees_in_number():
    assert announce.session_counts(1, 0, 0) == "1 session: 0 need you, 0 working."
    assert announce.session_counts(0, 0, 0) == "0 sessions: 0 need you, 0 working."
    assert announce.session_counts(12, 1, 1) == "12 sessions: 1 needs you, 1 working."
    assert announce.session_counts(2, 2, 3) == "2 sessions: 2 need you, 3 working."
    assert announce.counted(1, "session file") == "1 session file"
    assert announce.counted(3, "chat") == "3 chats"


def test_settings_turning_remote_control_off_takes_chats_offline(frame, env, fake_runner,
                                                                 kept_now, monkeypatch):
    from thechatplace.ui import main_frame
    frame.speech.remote_control = True
    runner = _start(frame, fake_runner)
    _online(frame, runner)

    class Dialog:
        def __init__(self, *a, **k):
            pass

        def ShowModal(self):
            return wx.ID_OK

        def get_settings(self):
            return dataclasses.replace(frame.speech, remote_control=False)

        def Destroy(self):
            pass
    monkeypatch.setattr(main_frame, "SettingsDialog", Dialog)
    monkeypatch.setattr(speech.SpeechSettings, "save", lambda self, path=None: None)
    frame.on_settings()
    assert pump(lambda: getattr(runner, "went_offline", 0) == 1)
    # Still on: its time is counted again from Settings' hours instead.
    runner.online_until = ONLINE_UNTIL
    monkeypatch.setattr(Dialog, "get_settings",
                        lambda self: dataclasses.replace(frame.speech, remote_control=True,
                                                         online_hours=1))
    frame.on_settings()
    assert pump(lambda: getattr(runner, "refreshed", 0) == 1)
    assert getattr(runner, "went_offline", 0) == 1


def test_what_a_chat_online_for_remote_control_says_elsewhere(frame, env, fake_runner,
                                                              kept_now):
    frame.speech.remote_control = True
    runner = _start(frame, fake_runner)
    _online(frame, runner)
    own = frame.store.get("own-1")
    assert frame._running_turn_note(own) == (
        "; it's online for Remote Control, and until it goes offline, what you or claude.ai "
        "send keeps the old settings. Stop takes it offline")
    # Turn Status with no chat loaded lists it apart from work and checks.
    frame._open = None
    frame.on_turn_status()
    assert "Online for Remote Control: Hub probe, online until 4:00 PM." in env["feedback"][-1]
    assert "Waiting for checks" not in env["feedback"][-1]
    assert "Working:" not in env["feedback"][-1]


def test_a_chat_that_gave_its_place_to_a_check_says_so(frame, env, fake_runner, kept_now):
    frame.speech.remote_control = True
    runner = _start(frame, fake_runner)
    _online(frame, runner)
    frame._on_turn_event({"id": "own-1"}, "Hub probe", TurnEvent("offline",
                                                                  data={"reason": "check"}))
    assert frame._status_latest == ("Hub probe went offline for Remote Control, to keep a "
                                    "check Claude set in another chat.")


@msaa
def test_the_remote_control_list_is_named_for_what_it_is_not_its_prompt(frame):
    # A prompt that explains (#118 acceptance): on Windows the list took all of
    # it as its name, and JAWS read it twice. The list is "Remote Control"; the
    # prompt stays the dialog's text. Without a list name, as before.
    from thechatplace.ui.dialogs import single_choice_dialog
    prompt = ("PR 118 was started in a terminal, which The Chat Place doesn't change; to "
              "reach it from claude.ai as it is, type /remote-control in that terminal. Or here:")
    dialog = single_choice_dialog(frame, prompt, "Remote Control", ["Continue it here"],
                                  list_name="Remote Control")
    plain = single_choice_dialog(frame, "Choose a mode:", "Change Permission Mode", ["A"])
    try:
        [listbox] = [c for c in dialog.GetChildren() if isinstance(c, wx.ListBox)]
        assert listbox.GetAccessible().GetName(0) == (wx.ACC_OK, "Remote Control")
        assert listbox.GetAccessible().GetName(1)[1] in ("", "Continue it here")
        # wx may split the prompt into a text control per line.
        said = " ".join(c.GetLabel() for c in dialog.GetChildren()
                        if isinstance(c, wx.StaticText))
        assert "/remote-control" in said
        [other] = [c for c in plain.GetChildren() if isinstance(c, wx.ListBox)]
        assert other.GetAccessible().GetName(0) == (wx.ACC_NOT_IMPLEMENTED, "")
    finally:
        dialog.Destroy()
        plain.Destroy()


@msaa
def test_a_number_box_reports_a_change_only_when_its_number_changes(frame, monkeypatch):
    # wx set a number box's value again each time focus left it, and its
    # up-down reported a value change a native one doesn't: JAWS said a lone
    # "0" (#118 acceptance). Nothing to put right: wx's handler doesn't run.
    # Something to put right, or a typed number not yet reported: it does.
    from thechatplace.ui.a11y import set_accessible_name
    told = []
    real = platform_paths.spin_edit_lost_focus
    monkeypatch.setattr(platform_paths, "spin_edit_lost_focus",
                        lambda hwnd, gained=0: told.append(hwnd) or real(hwnd, gained))
    spin = wx.SpinCtrl(frame, min=0, max=20, initial=3)
    try:
        set_accessible_name(spin, "Claude chats kept open at once")

        def leave() -> bool:
            event = wx.FocusEvent(wx.wxEVT_KILL_FOCUS, spin.GetId())
            event.SetEventObject(spin)
            spin.GetEventHandler().ProcessEvent(event)
            return event.GetSkipped()
        assert not leave()                      # unchanged: nothing set again
        # ...but its edit box still hears it lost focus, so it stops drawing
        # its selection (bld08 left every box it passed through highlighted).
        assert told == [spin.GetHandle()]
        spin.SetValue("99")                      # typed past the end
        assert leave()                           # wx puts it right, as before
        assert len(told) == 1                    # and wx tells the edit box itself
        set_accessible_name(spin, "Claude chats kept open at once")  # set up once only
        spin.SetValue(7)                         # set from code, never reported
        assert leave()                           # ...so wx's handler runs once
        arrive = wx.FocusEvent(wx.wxEVT_SET_FOCUS, spin.GetId())
        arrive.SetEventObject(spin)
        spin.SetValue(9)                         # set from code, then focus arrives
        spin.GetEventHandler().ProcessEvent(arrive)
        assert not leave()                       # known on arrival: nothing set again
    finally:
        spin.Destroy()


def test_stop_takes_a_chat_offline_and_says_nothing_is_lost(frame, env, fake_runner, kept_now):
    frame.speech.remote_control = True
    runner = _start(frame, fake_runner)
    _online(frame, runner)
    frame.on_stop()
    assert runner.cancelled
    frame._on_turn_event({"id": "own-1"}, "Hub probe", TurnEvent(
        "failed", text="Stopped.", is_error=True, data={"reply_message_id": "m1"}))
    assert "won't run" not in env["spoken"][-1]
    assert frame.store.get("own-1").reply_notes == {}


def test_send_now_on_a_queued_message_while_waiting_sends_it_without_stopping(frame, env,
                                                                          fake_runner):
    runner = _start(frame, fake_runner)
    frame.reply_text.SetValue("second")
    frame.on_send()
    runner.waiting_on_background = True
    frame.chat_list.SetSelection(frame.chat_list.GetCount() - 1)
    frame.send_queued_now()
    assert runner.follow_ups == [("second", None)]
    assert not hasattr(runner, "sent_now")
    assert frame._queued == {}
    assert env["feedback"][-1] == "Sent now to Hub probe."



# -- permission mode and effort (#189) --------------------------------------------------------


def _chooser(monkeypatch, frame, pick):
    offered = []

    def choose(title, prompt, choices, selection=None, **_):
        offered.append((title, prompt, choices, selection))
        if pick is None:
            return None
        return [c.split(" (now)")[0] for c in choices].index(pick)
    monkeypatch.setattr(frame, "_choose", choose)
    return offered


def test_a_setting_list_says_the_current_choice_where_it_cant_mark_it(frame, monkeypatch):
    """The prompt is the list's label alone, and the current choice is the
    one selected and marked "(now)" (bld13). When the current value isn't one
    of the choices (Copilot's own model, a mode it's in that isn't offered,
    or blocked), nothing can be marked, so the label says it."""
    offered = _chooser(monkeypatch, frame, None)
    choices = (("a", "Alpha"), ("b", "Beta"))
    frame._change_setting("Change Model", "Model for X:", choices, "b", now_label="Beta")
    _title, prompt, labels, selection = offered[-1]
    assert prompt == "Model for X:" and labels[selection] == "Beta (now)"
    frame._change_setting("Change Model", "Model for X:", choices, "c", now_label="Gamma")
    _title, prompt, labels, selection = offered[-1]
    assert prompt == "Model for X, now Gamma:" and selection is None
    assert not any(label.endswith("(now)") for label in labels)
    # A prompt that isn't a label ending in a colon is left as it is.
    frame._change_setting("Change Effort", "Effort for X. Note.", choices, "c", now_label="Gamma")
    assert offered[-1][1] == "Effort for X. Note."


def test_change_permission_mode_for_the_next_turns(frame, env, fake_runner, monkeypatch):
    from thechatplace.claude_cli import PERMISSION_MODES
    select(frame, "Hub probe")
    frame.on_open_session()
    plan = dict(PERMISSION_MODES)["plan"]
    offered = _chooser(monkeypatch, frame, plan)
    frame.on_change_permission_mode()
    assert frame.store.get("own-1").permission_mode == "plan"
    assert env["feedback"][-1] == "Permission mode for Hub probe: plan, from its next turn."
    title, prompt, choices, selection = offered[0]
    assert title == "Change Permission Mode"
    assert prompt == "Permission mode for Hub probe:"
    assert choices[selection].startswith("Auto:") and choices[selection].endswith("(now)")
    assert frame.session_heading.GetLabel().endswith("on the default model, plan mode.")
    frame.reply_text.SetValue("next")
    frame.on_send()
    command = fake_runner.instances[-1].command
    assert command[command.index("--permission-mode") + 1] == "plan"


def test_a_change_during_a_turn_says_it_waits_for_the_next(frame, env, monkeypatch):
    select(frame, "Hub probe")
    frame.on_open_session()
    frame._runners["own-1"] = FakeRunner([], "", "", None)
    _chooser(monkeypatch, frame, "High")
    frame.on_change_effort()
    assert frame.store.get("own-1").effort == "high"
    assert env["feedback"][-1] == ("Effort for Hub probe: high effort, from its next turn; the "
                                   "turn running now carries on as it started.")


def test_choosing_the_same_mode_or_cancelling_changes_nothing(frame, env, monkeypatch):
    from thechatplace.claude_cli import PERMISSION_MODES
    select(frame, "Hub probe")
    frame.on_open_session()
    before = list(env["feedback"])
    _chooser(monkeypatch, frame, dict(PERMISSION_MODES)["auto"])
    frame.on_change_permission_mode()
    _chooser(monkeypatch, frame, None)
    frame.on_change_permission_mode()
    frame.on_change_effort()
    assert frame.store.get("own-1").permission_mode == "auto"
    assert frame.store.get("own-1").effort == ""
    assert env["feedback"] == before


def test_change_effort_goes_on_every_turn(frame, env, fake_runner, monkeypatch):
    select(frame, "Hub probe")
    frame.on_open_session()
    offered = _chooser(monkeypatch, frame, "Extra high")
    frame.on_change_effort()
    assert frame.store.get("own-1").effort == "xhigh"
    assert env["feedback"][-1] == "Effort for Hub probe: extra high effort, from its next turn."
    _title, prompt, choices, selection = offered[0]
    assert prompt.startswith("Effort for Hub probe. ")  # the list marks the current one (now)
    assert choices[selection] == "Default (your Claude Code setting) (now)"
    assert frame.session_heading.GetLabel().endswith(
        "on the default model at extra high effort.")
    frame.reply_text.SetValue("next")
    frame.on_send()
    command = fake_runner.instances[-1].command
    assert command[command.index("--effort") + 1] == "xhigh"
    # Back to the default: no --effort at all.
    _chooser(monkeypatch, frame, "Default (your Claude Code setting)")
    frame.on_change_effort()
    assert frame.store.get("own-1").effort == ""


def test_mode_and_effort_of_a_desktop_or_terminal_session_are_set_there(frame, env, monkeypatch):
    offered = _chooser(monkeypatch, frame, "High")
    select(frame, "Quiet one")
    frame.on_open_session()
    frame.on_change_permission_mode()
    assert env["feedback"][-1] == ("Quiet one is a desktop app session: its permission mode "
                                   "is set in the desktop app.")
    frame.on_change_effort()
    assert env["feedback"][-1] == ("Quiet one is a desktop app session: its effort is set in "
                                   "the desktop app.")
    assert offered == []


def test_new_session_dialog_offers_effort(frame):
    from thechatplace.claude_cli import EFFORTS
    from thechatplace.ui.dialogs import NewSessionDialog
    dialog = NewSessionDialog(frame, "C:\\G")
    try:
        assert dialog.effort_choice.GetStringSelection() == "Default (your Claude Code setting)"
        assert list(dialog.effort_choice.GetStrings()) == [label for _v, label in EFFORTS]
        assert dialog.effort() == ""
        dialog.effort_choice.SetStringSelection("Max")
        assert dialog.effort() == "max"
        labels = [c.GetLabel() for c in dialog.GetChildren() if isinstance(c, wx.StaticText)]
        assert "&Effort:" in labels
        order = list(dialog.GetChildren())
        assert order.index(dialog.model) < order.index(dialog.effort_choice) < \
            order.index(dialog.mode)
    finally:
        dialog.Destroy()


def test_new_session_starts_with_the_chosen_effort(frame, env, fake_runner, monkeypatch):
    from thechatplace.ui import main_frame
    seen = {}

    class Dialog:
        def __init__(self, *a, **k):
            pass

        def ShowModal(self):
            return wx.ID_OK

        def values(self):
            return "C:\\G\\New", "Effortful", "auto", "hello", ""

        def effort(self):
            return "low"

        def Destroy(self):
            pass
    monkeypatch.setattr(main_frame, "NewSessionDialog", Dialog)
    frame.on_new_session()
    command = fake_runner.instances[-1].command
    assert command[command.index("--effort") + 1] == "low"
    own = [s for s in frame.store.all() if s.title == "Effortful"][0]
    assert own.effort == "low"



def test_a_new_id_while_the_list_is_open_still_saves_the_change(frame, env, fake_runner,
                                                                 monkeypatch):
    """#189 review: Claude can give a new session another id while Change
    Effort's list is open; the change must go to the session, renamed."""
    select(frame, "Hub probe")
    frame.on_open_session()
    frame.reply_text.SetValue("go")
    frame.on_send()

    def choose(title, prompt, choices, selection=None, **_):
        frame._on_turn_event({"id": "own-1"}, "Hub probe",
                             TurnEvent("started", session_id="own-9"))
        return [c.split(" (now)")[0] for c in choices].index("Low")
    monkeypatch.setattr(frame, "_choose", choose)
    frame.on_change_effort()
    assert frame.store.get("own-9").effort == "low"
    assert env["feedback"][-1].endswith("the turn running now carries on as it started.")


def test_an_old_default_mode_reads_as_manual(frame, env, monkeypatch):
    frame.store.update("own-1", permission_mode="default", effort="high")
    select(frame, "Hub probe")
    frame.on_open_session()
    assert frame.session_heading.GetLabel().endswith(
        "on the default model at high effort, manual mode.")
    offered = _chooser(monkeypatch, frame, None)
    frame.on_change_permission_mode()
    _title, prompt, choices, selection = offered[0]
    assert prompt == "Permission mode for Hub probe:"
    assert choices[selection].startswith("Manual:") and choices[selection].endswith("(now)")


def test_approving_a_plan_starts_on_the_mode_chosen_for_the_session(frame, env, monkeypatch):
    from thechatplace.ui import main_frame
    frame.store.update("own-1", permission_mode="manual")
    seen = []

    class Plan:
        def __init__(self, parent, title, request, modes, default):
            seen.append(default)

        def ShowModal(self):
            return wx.ID_CANCEL

        def Destroy(self):
            pass
    monkeypatch.setattr(main_frame, "PlanDialog", Plan)
    request = type("R", (), {"is_question": False, "is_plan": True})()
    frame._ask("Hub probe", request, frame.store.get("own-1"))
    frame.store.update("own-1", permission_mode="plan")
    frame._ask("Hub probe", request, frame.store.get("own-1"))
    assert seen == ["manual", "acceptEdits"]


def test_continue_here_keeps_the_chosen_effort(frame, env, fake_runner, monkeypatch):
    folder = env["tmp"] / "repo"
    folder.mkdir()
    add_desktop(env, "local_c", "cli-c", "Desktop work", cwd=str(folder))
    add_transcript(env, str(folder), "cli-c", [user_text("Earlier question")])
    frame.refresh_sessions(force=True, resort=True)
    settle(frame)
    select(frame, "Desktop work")
    frame.on_open_session()
    from thechatplace.ui import dialogs

    class Fills(dialogs.NewSessionDialog):
        def ShowModal(self):
            self.message.SetValue("Carry on")
            self.effort_choice.SetStringSelection("Max")
            return wx.ID_OK
    monkeypatch.setattr("thechatplace.ui.main_frame.NewSessionDialog", Fills)
    frame.on_continue_here()
    command = fake_runner.instances[-1].command
    assert command[command.index("--effort") + 1] == "max"
    new_id = command[command.index("--session-id") + 1]
    assert frame.store.get(new_id).effort == "max"
    # A first turn that never got going is started again with it.
    frame._on_turn_event({"id": new_id}, "Desktop work (continued)",
                         TurnEvent("failed", text="not signed in", is_error=True))
    frame.reply_text.SetValue("again")
    frame.on_send()
    again = fake_runner.instances[-1].command
    assert "--fork-session" in again and again[again.index("--effort") + 1] == "max"


# -- Tools, Links (#190) --------------------------------------------------------------------------


def _links_session(frame, env, records=None):
    add_transcript(env, "C:\\G\\Repo", "cli-a", records or [
        user_text("Where are the notes? https://example.com/old"),
        assistant_block(text_block("Here: [release notes](https://example.com/notes) and "
                                   "[a file](file:///C:/secret.txt)."), "m1"),
        user_text("thanks")])
    select(frame, "Quiet one")
    frame.on_open_session()
    assert pump(lambda: frame._chat_loaded)


def _lists_dialog(frame, monkeypatch, act):
    """Tools, Lists (#279), shown modally by doing ``act(page)`` on its
    current tab instead."""
    seen = {}

    def show(dialog):
        page = dialog.current()
        seen.update(dialog=dialog, title=dialog.GetTitle(), category=dialog.category,
                    scope=dialog.scope, rows=list(page.list.GetStrings()),
                    label=page.list_label.GetLabel(), detail=page.detail.GetValue())
        act(page)
        return dialog.GetReturnCode()
    monkeypatch.setattr(frame, "_show_lists", show)
    return seen


def test_links_lists_newest_first_and_opens_one(frame, env, monkeypatch):
    _links_session(frame, env)
    opened = []
    monkeypatch.setattr(main_frame_paths(), "open_url", opened.append)
    seen = _lists_dialog(frame, monkeypatch, lambda d: d.open_selected())
    frame.on_links()
    assert seen["title"] == "Lists: Quiet one"
    assert (seen["category"], seen["scope"]) == ("links", "chat")
    assert seen["label"] == "&List: Links (3):"
    assert seen["rows"] == [
        "release notes, example.com/notes. Claude, 1 message ago",
        "a file, C:\\secret.txt. Claude, 1 message ago, file, File not found. Copy only.",
        "example.com/old. You, 2 messages ago"]
    assert opened == ["https://example.com/notes"]
    assert env["feedback"][-1] == "Opening example.com/notes."


def test_a_link_that_cant_open_says_why_and_can_be_copied(frame, env, monkeypatch):
    _links_session(frame, env)
    opened, copied = [], []
    monkeypatch.setattr(main_frame_paths(), "open_url", opened.append)
    monkeypatch.setattr(frame, "_copy_text", lambda text: copied.append(text) or True)

    def act(dialog):
        dialog.list.SetSelection(1)
        dialog.open_selected()
        assert dialog.owner.chosen_link is None  # stays open
        dialog.copy_selected()
        dialog.copy_selected(markdown=True)
    _lists_dialog(frame, monkeypatch, act)
    frame.on_links()
    assert opened == []
    assert env["feedback"][-3] == "File not found. Copy only."
    assert env["feedback"][-2] == "Copied C:\\secret.txt."
    assert env["feedback"][-1] == "Copied C:\\secret.txt as Markdown."
    assert copied == ["C:\\secret.txt", "[a file](C:\\secret.txt)"]


@pytest.mark.parametrize('kind', ['file', 'script', 'folder', 'missing'])
def test_local_link_buttons_and_folder_action(frame, env, monkeypatch, kind):
    path = env['tmp'] / ('script.ps1' if kind == 'script' else 'notes.txt')
    if kind == 'folder':
        path.mkdir()
    elif kind != 'missing':
        path.touch()
    _links_session(frame, env, [assistant_block(text_block(f'`{path}`'), 'm1')])

    def act(page):
        assert page.open_btn.IsEnabled() == (kind == 'file')
        assert page.folder_btn.IsShown()
        assert page.folder_btn.IsEnabled() == (kind != 'missing')
        assert page.copy_btn.IsEnabled()
        if kind == 'folder':
            assert page.folder_btn.GetLabel() == 'Open folde&r'
        if kind != 'missing':
            page.open_selected(containing=True)
    _lists_dialog(frame, monkeypatch, act)
    frame.on_links()
    expected = [('folder', str(path))] if kind == 'folder' else [('show', path)]
    assert env['opened'] == ([] if kind == 'missing' else expected)


def test_single_path_code_block_offers_file_actions_without_changing_enter(frame, env, monkeypatch):
    path = env['tmp'] / 'my notes.txt'
    path.touch()
    _links_session(frame, env, [assistant_block(text_block(f'```text\n{path}\n```'), 'm1')])

    def act(page):
        assert page.open_btn.IsShown() and page.open_btn.IsEnabled()
        assert page.folder_btn.IsShown() and page.folder_btn.IsEnabled()
        focused = []
        monkeypatch.setattr(page.detail, 'SetFocus', lambda: focused.append(True))
        page.activate()
        assert focused == [True]
        assert page.owner.chosen_link is None
        page.open_selected()
    _lists_dialog(frame, monkeypatch, act)
    frame.on_code_blocks()
    assert env['opened'] == [str(path)]


def test_typing_narrows_the_links(frame, env, monkeypatch):
    _links_session(frame, env)

    def act(dialog):
        dialog.filter.SetValue("old")
        assert list(dialog.list.GetStrings()) == ["example.com/old. You, 2 messages ago"]
        assert dialog.list_label.GetLabel() == "&List: Links (1 of 3):"
        dialog.filter.SetValue("nothing like it")
        assert list(dialog.list.GetStrings()) == ["No links match."]
        dialog.open_selected()
    _lists_dialog(frame, monkeypatch, act)
    frame.on_links()
    assert env["feedback"][-1] == "No links match."


def test_links_with_none_or_nothing_loaded_say_so(frame, env, monkeypatch):
    seen = _lists_dialog(frame, monkeypatch, lambda page: None)
    frame.on_links()
    assert env["feedback"][-1] == "No session loaded." and not seen
    _links_session(frame, env, [user_text("no links here"),
                                assistant_block(text_block("none at all"), "m1")])
    frame.on_links()
    # The list always opens (#279), saying there's nothing.
    assert seen["rows"] == ["No links in this chat."]


def test_links_in_tool_results_count_only_with_tool_activity(frame, env, monkeypatch):
    _links_session(frame, env, [
        user_text("look"),
        assistant_block(tool_use_block("WebFetch", {"url": "https://tool.example.com/x"}, "t1"),
                        "m1"),
        assistant_block(text_block("done"), "m2")])
    seen = _lists_dialog(frame, monkeypatch, lambda d: None)
    frame.on_links()
    assert seen["rows"] == ["No links in this chat."]
    frame._set_activity(True)
    frame.on_links()
    assert any("tool.example.com/x" in row for row in seen["rows"])


def test_a_session_link_opens_here_not_in_the_browser(frame, env, monkeypatch):
    _links_session(frame, env, [
        user_text("see [Build](thechatplace://session/own-1)")])
    monkeypatch.setattr(main_frame_paths(), "open_url",
                        lambda url: pytest.fail("not the browser"))
    followed = []
    monkeypatch.setattr(frame, "open_link", followed.append)
    _lists_dialog(frame, monkeypatch, lambda d: d.open_selected())
    frame.on_links()
    assert followed == ["thechatplace://session/own-1"]


def main_frame_paths():
    from thechatplace.ui import main_frame
    return main_frame.platform_paths



def test_links_keys_in_the_list(frame, env, monkeypatch):
    """Typing in the list goes to the filter; Enter opens; Ctrl+C and
    Ctrl+Shift+C copy; Down in the filter comes back to the list."""
    _links_session(frame, env)
    opened, copied = [], []
    monkeypatch.setattr(main_frame_paths(), "open_url", opened.append)
    monkeypatch.setattr(frame, "_copy_text", lambda text: copied.append(text) or True)

    def key(dialog, code, control=False, shift=False, char=False):
        event = wx.KeyEvent(wx.wxEVT_CHAR if char else wx.wxEVT_KEY_DOWN)
        event.SetControlDown(control)
        event.SetShiftDown(shift)
        if char:
            event.SetUnicodeKey(code)
            dialog._on_list_char(event)
        else:
            event.SetKeyCode(code)
            dialog._on_list_key(event)

    def act(dialog):
        key(dialog, ord("C"), control=True)
        key(dialog, ord("C"), control=True, shift=True)
        key(dialog, ord("o"), char=True)
        assert dialog.filter.GetValue() == "o"
        down = wx.KeyEvent(wx.wxEVT_KEY_DOWN)
        down.SetKeyCode(wx.WXK_DOWN)
        dialog._on_filter_key(down)
        key(dialog, wx.WXK_RETURN)
    _lists_dialog(frame, monkeypatch, act)
    frame.on_links()
    assert copied == ["https://example.com/notes", "[release notes](https://example.com/notes)"]
    assert opened == ["https://example.com/notes"]  # "o" still matches it


def test_a_link_the_system_refuses_is_said_not_raised(frame, env, monkeypatch):
    _links_session(frame, env)

    def refuse(url):
        raise ValueError("embedded null character")
    monkeypatch.setattr(main_frame_paths(), "open_url", refuse)
    _lists_dialog(frame, monkeypatch, lambda d: d.open_selected())
    frame.on_links()
    assert "Couldn't open the link: embedded null character" in env["boxes"][-1]


# -- Find in All Sessions (#109) ------------------------------------------------------------------


def _find_all(frame, monkeypatch, text, act=None):
    """Run Find in All Sessions for ``text``; ``act(dialog)`` stands in for
    the results dialog (closing it if it doesn't choose)."""
    from thechatplace.ui import dialogs, main_frame
    seen = {}

    class Shown(dialogs.FindResultsDialog):
        def ShowModal(self):
            seen["title"] = self.GetTitle()
            seen["rows"] = list(self.list.GetStrings())
            seen["summary"] = self.summary.GetValue()
            if act:
                act(self)
            return self.GetReturnCode()
    monkeypatch.setattr(main_frame, "FindResultsDialog", Shown)
    monkeypatch.setattr(frame, "_ask_text", lambda *a: text)
    frame.on_find_all()
    assert pump(lambda: not frame._find_all_busy)
    if frame._find_all_waiting is not None:
        # A hidden window isn't active, so the results wait for Ctrl+Shift+S.
        assert env_said(frame).endswith(key_name("Press Ctrl+Shift+S to see them."))
        frame.on_find_all()
    return seen


def env_said(frame):
    return frame._last_announcement


def test_find_in_all_sessions_lists_matches_and_goes_to_one(frame, env, monkeypatch):
    add_transcript(env, "C:\\G\\Repo", "cli-a", [
        user_text("Start the database migration"),
        assistant_block(text_block("Done."), "m1"),
        user_text("thanks")])
    add_transcript(env, "C:\\G\\Scratch", "own-1", [user_text("no match here")])
    seen = _find_all(frame, monkeypatch, "database MIGRATION", lambda d: d.go())
    assert seen["title"] == ('The Chat Place: 1 result for "database MIGRATION", '
                             "Find in All Sessions")
    assert len(seen["rows"]) == 1 and seen["rows"][0].startswith("Quiet one, You, ")
    assert seen["rows"][0].endswith(": Start the database migration")
    assert 'contains "database MIGRATION". Searched ' in seen["summary"]
    assert "had no transcript to read" in seen["summary"]  # not on disk
    assert pump(lambda: frame._chat_loaded and frame._open.title == "Quiet one")
    assert frame.chat_list.GetSelection() == 0
    assert env["feedback"][-1] == ("Loaded Quiet one. Message 1 of 3: You: Start the "
                                   "database migration")
    # Already loaded: it moves to the message without loading again.
    frame.chat_list.SetSelection(2)
    _find_all(frame, monkeypatch, "migration", lambda d: d.go())
    assert frame.chat_list.GetSelection() == 0


def test_find_in_all_sessions_with_no_match_says_so_without_a_dialog(frame, env, monkeypatch):
    add_transcript(env, "C:\\G\\Repo", "cli-a", [user_text("hello")])
    monkeypatch.setattr("thechatplace.ui.main_frame.FindResultsDialog",
                        lambda *a, **k: pytest.fail("no dialog"))
    monkeypatch.setattr(frame, "_ask_text", lambda *a: "zebra")
    frame.on_find_all()
    assert env["feedback"][-1].startswith('Searching ')
    assert pump(lambda: not frame._find_all_busy)
    assert frame._last_announcement.startswith('No messages contain "zebra". Searched 1 session.')


def test_find_in_all_sessions_searches_only_the_listed_view(frame, env, monkeypatch):
    add_transcript(env, "C:\\G\\Repo", "cli-a", [user_text("needle in a desktop session")])
    add_transcript(env, "C:\\G\\Scratch", "own-1", [user_text("needle in my own")])
    frame._set_session_search("Hub probe")  # only that one listed
    seen = _find_all(frame, monkeypatch, "needle")
    assert [row.split(",")[0] for row in seen["rows"]] == ["Hub probe"]


def test_find_in_all_sessions_cancelled_or_busy(frame, env, monkeypatch):
    monkeypatch.setattr(frame, "_ask_text", lambda *a: None)
    before = list(env["feedback"])
    frame.on_find_all()
    assert env["feedback"] == before and not frame._find_all_busy
    frame._find_all_busy = True
    frame.on_find_all()  # pressed again while searching: it stops
    assert frame._find_all_cancel and env["feedback"][-1] == "Stopped searching."


def test_a_match_after_a_tool_call_in_the_same_reply_is_the_one_selected(frame, env,
                                                                         monkeypatch):
    """Text either side of a tool call is one reply, with one key: the
    result is found by its place, not its key (#109 review)."""
    add_transcript(env, "C:\\G\\Repo", "cli-a", [
        user_text("go"),
        assistant_block(text_block("before the tool"), "m2"),
        assistant_block(tool_use_block("Bash", {"command": "ls"}, "t1"), "m2"),
        assistant_block(text_block("after: the needle"), "m2")])
    _find_all(frame, monkeypatch, "needle", lambda d: d.go())
    assert pump(lambda: frame._chat_loaded and frame._open.title == "Quiet one")
    assert frame.chat_list.GetStringSelection().startswith("Claude: after: the needle")


def test_results_that_arrive_while_you_are_elsewhere_wait(frame, env, monkeypatch):
    add_transcript(env, "C:\\G\\Repo", "cli-a", [user_text("the needle")])
    monkeypatch.setattr("thechatplace.ui.main_frame.FindResultsDialog",
                        lambda *a, **k: pytest.fail("not until asked"))
    monkeypatch.setattr(frame, "IsActive", lambda: False)  # gone to another app
    monkeypatch.setattr(frame, "_ask_text", lambda *a: "needle")
    frame.on_find_all()
    assert pump(lambda: not frame._find_all_busy)
    assert frame._find_all_waiting is not None
    assert frame._last_announcement == (key_name('1 message in 1 session contains "needle". Searched 1 '
                                        "session. 2 had no transcript to read. Press "
                                        "Ctrl+Shift+S to see them."))



def test_results_open_at_once_when_you_are_still_there(frame, env, monkeypatch):
    add_transcript(env, "C:\\G\\Repo", "cli-a", [user_text("the needle")])
    monkeypatch.setattr(frame, "IsActive", lambda: True)
    monkeypatch.setattr(frame, "_modal_open", lambda: False)
    monkeypatch.setattr(wx.Window, "FindFocus", staticmethod(lambda: frame.session_list))
    opened = []
    monkeypatch.setattr(frame, "_open_find_results", opened.append)
    monkeypatch.setattr(frame, "_ask_text", lambda *a: "needle")
    frame.on_find_all()
    assert pump(lambda: not frame._find_all_busy)
    assert len(opened) == 1 and frame._find_all_waiting is None


def test_results_wait_while_a_dialog_is_up_and_go_stale(frame, env, monkeypatch):
    from thechatplace.ui import main_frame
    add_transcript(env, "C:\\G\\Repo", "cli-a", [user_text("the needle")])
    monkeypatch.setattr(frame, "IsActive", lambda: True)
    monkeypatch.setattr(frame, "_modal_open", lambda: True)  # Settings, say
    monkeypatch.setattr(wx.Window, "FindFocus", staticmethod(lambda: frame.session_list))
    opened = []
    monkeypatch.setattr(frame, "_open_find_results", opened.append)
    monkeypatch.setattr(frame, "_ask_text", lambda *a: "needle")
    frame.on_find_all()
    assert pump(lambda: not frame._find_all_busy)
    assert opened == [] and frame._find_all_waiting is not None
    # Long after, Ctrl+Shift+S asks for a new search instead of showing them.
    when, results = frame._find_all_waiting
    frame._find_all_waiting = (when - main_frame.FIND_ALL_KEEP_S - 1, results)
    asked = []
    monkeypatch.setattr(frame, "_ask_text", lambda *a: asked.append(a) or None)
    frame.on_find_all()
    assert opened == [] and len(asked) == 1


def test_changing_the_filter_drops_waiting_results(frame, env):
    frame._find_all_waiting = (0.0, object())
    show_view(frame, "needs")
    assert frame._find_all_waiting is None


def test_stopping_drops_the_results_and_a_late_error(frame, env, monkeypatch):
    add_transcript(env, "C:\\G\\Repo", "cli-a", [user_text("the needle")])
    monkeypatch.setattr("thechatplace.ui.main_frame.FindResultsDialog",
                        lambda *a, **k: pytest.fail("stopped"))
    monkeypatch.setattr(frame, "_ask_text", lambda *a: "needle")
    started = threading.Event()
    release = threading.Event()
    real = main_frame_module().search_sessions

    def slow(*args, **kwargs):
        started.set()
        release.wait(5)
        return real(*args, **kwargs)
    monkeypatch.setattr(main_frame_module(), "search_sessions", slow)
    frame.on_find_all()
    assert started.wait(5)
    frame.on_find_all()  # Ctrl+Shift+S again
    assert env["feedback"][-1] == "Stopped searching."
    frame.on_find_all()
    assert env["feedback"][-1] == "Stopping. It ends after the session it's reading."
    release.set()
    assert pump(lambda: not frame._find_all_busy)
    assert frame._find_all_waiting is None
    said = frame._last_announcement
    frame._find_all_failed(OSError("late"))
    assert frame._last_announcement == said  # nothing said after a stop


def test_progress_is_said_only_for_the_search_running_now(frame, env):
    frame._find_all_busy, frame._find_all_cancel = True, False
    frame._find_all_run, frame._find_all_done = 2, 7
    frame._say_find_all_progress(1, 30)  # an earlier search's timer
    assert not env["feedback"] or "Searched" not in env["feedback"][-1]
    assert frame._find_all_timer is None
    frame._say_find_all_progress(2, 30)
    assert env["feedback"][-1] == "Searched 7 of 30 sessions."
    assert frame._find_all_timer is not None
    frame.stop_timers()


def test_a_result_thats_a_hidden_tool_call_says_so(frame, env, monkeypatch):
    from thechatplace.search import Match
    add_transcript(env, "C:\\G\\Repo", "cli-a", [
        user_text("go"),
        assistant_block(tool_use_block("Bash", {"command": "grep needle"}, "t1"), "m1")])
    select(frame, "Quiet one")
    frame.on_open_session()
    assert pump(lambda: frame._chat_loaded)
    tool = frame._chat_messages[1]
    frame._go_to_match(Match(frame._open.key, "Quiet one", tool.key, "Tool", "", "grep needle", 1))
    assert env["feedback"][-1] == (key_name("1 message. The message found isn't in the list now; if it "
                                   "was a tool call, Ctrl+T shows them."))


def test_a_result_in_a_session_without_its_transcript_forgets_the_target(frame, env):
    from thechatplace.search import Match
    frame._go_to_match(Match(frame._list_keys[0], "x", "k", "You", "", "", 0))
    assert pump(lambda: frame._chat_loaded or frame._select_on_load is None)
    assert frame._select_on_load is None


def main_frame_module():
    from thechatplace.ui import main_frame
    return main_frame


# -- long labels wrap (#176) ----------------------------------------------------------


def test_a_wrapping_label_wraps_to_its_width_and_keeps_its_text(frame):
    from thechatplace.ui.dialogs import WrappingText
    dialog = wx.Dialog(frame, size=(400, 300))
    try:
        sizer = wx.BoxSizer(wx.VERTICAL)
        text = "A sentence long enough that it needs more than one line in a narrow dialog. " * 3
        note = WrappingText(dialog, text)
        sizer.Add(note, 0, wx.EXPAND | wx.ALL, 8)
        dialog.SetSizer(sizer)
        dialog.Layout()
        one_line = note.GetTextExtent("Ag").height
        assert note.GetSize().width <= 400
        assert note.GetBestSize().width <= note.GetSize().width + 1
        assert note.GetSize().height >= 2 * one_line  # wrapped onto several lines
        assert note.GetLabel() == text  # without the breaks Wrap put in
        note.set_text("Short.")
        dialog.Layout()
        assert note.GetLabel() == "Short." and note.GetSize().height < 2 * one_line
    finally:
        dialog.Destroy()


def test_remote_control_wraps_but_says_all_it_says(frame):
    from thechatplace.ui.dialogs import SettingsDialog
    dialog = SettingsDialog(frame, speech.SpeechSettings(), speech.default_options())
    try:
        dialog.Layout()
        label = dialog.remote_control.GetLabel()
        # Several lines, so it fits; the same words, so it's read the same.
        assert label.count("\n") >= 1
        assert " ".join(label.split()) == (
            "T&urn on Remote Control for The Chat Place's sessions, so you can reach them "
            "from claude.ai and other devices. Their conversations are copied to claude.ai "
            "and kept there. (Session, Remote Control changes one session.)")
        box = dialog.remote_control
        assert box.GetBestSize().width <= box.GetSize().width + 1
        assert box.GetRect().GetRight() <= dialog.GetClientSize().width
    finally:
        dialog.Destroy()


def test_usage_is_wide_enough_for_its_longest_line(frame):
    from thechatplace.ui.dialogs import UsageDialog
    long_line = ("Visual probe: Context: 1 tokens used; the window's size isn't known until "
                 "this session or another on the same model runs a turn here.")
    dialog = UsageDialog(frame, [long_line, "Five-hour limit: 12% used."], lambda t, o: None)
    try:
        dialog.Layout()
        needed = dialog.GetTextExtent(long_line).width
        screen = wx.Display(0).GetClientArea().width
        assert dialog.list.GetSize().width >= min(needed, screen - 100)
    finally:
        dialog.Destroy()


def test_settings_is_no_taller_than_its_controls(frame):
    from thechatplace.ui.dialogs import SettingsDialog
    dialog = SettingsDialog(frame, speech.SpeechSettings(), speech.default_options())
    try:
        dialog.Layout()
        # There is no empty band above the buttons. A shorter body scrolls
        # when the current display cannot fit all settings (#231, #438).
        body = dialog._body
        spare = body.GetClientSize().height - body.GetSizer().GetMinSize().height
        assert spare <= 2
    finally:
        dialog.Destroy()


def _questions(count):
    from thechatplace.claude_cli import PermissionRequest
    return PermissionRequest("q1", "AskUserQuestion", {"questions": [
        {"header": f"Q{n}", "question": f"Question number {n}?",
         "options": [{"label": "Yes"}, {"label": "No"}]} for n in range(count)]},
        suggestions=[])


def test_a_few_questions_leave_no_empty_band(frame):
    from thechatplace.ui.dialogs import QuestionDialog
    dialog = QuestionDialog(frame, "Probe", _questions(2))
    try:
        dialog.Layout()
        panel = dialog.questions_panel
        content = panel.GetSizer().GetMinSize().height
        # The panel is as tall as its questions (with the sizer's border).
        assert 0 <= panel.GetSize().height - content <= 10
        assert dialog.GetSize().height < 600
    finally:
        dialog.Destroy()


def test_many_questions_keep_the_size_and_scroll(frame):
    from thechatplace.ui.dialogs import QuestionDialog
    dialog = QuestionDialog(frame, "Probe", _questions(12))
    try:
        dialog.Layout()
        panel = dialog.questions_panel
        assert dialog.GetSize().height == 600
        assert panel.GetVirtualSize().height > panel.GetClientSize().height  # it scrolls
        buttons = [c for c in dialog.GetChildren() if isinstance(c, wx.Button)]
        assert all(b.GetRect().GetBottom() <= dialog.GetClientSize().height for b in buttons)
    finally:
        dialog.Destroy()


def test_the_messages_label_keeps_its_whole_text_and_key(env):
    from thechatplace.ui.main_frame import MainFrame
    long_title = "A session whose title goes on and on " * 6
    add_desktop(env, "local_a", "cli-a", long_title)
    window = MainFrame(store=OwnSessionStore(env["tmp"] / "own.json"),
                       check_updates_at_start=False)
    try:
        assert pump(lambda: window.session_list.GetCount() == 1)
        select(window, "A session")
        window.on_open_session()
        assert pump(lambda: window._chat_loaded)
        label = window.messages_label.GetLabel()
        # Shown with "..." when it doesn't fit, but the label (what screen
        # readers read, and the Alt+M key) is whole.
        assert label.startswith("&Messages in " + long_title.strip())
        assert window.messages_label.HasFlag(wx.ST_ELLIPSIZE_END)
        heading = window.session_heading
        assert heading.GetLabel().startswith(long_title.strip())
        window.SetSize((1000, 720))
        window.Layout()
        assert heading.GetSize().width <= window.GetClientSize().width
    finally:
        fake_env.close_frame(window)


# -- a first run (#182) -----------------------------------------------------------------


def test_with_no_sessions_the_messages_say_how_to_start_one(env):
    from thechatplace.ui.main_frame import NO_SESSIONS_YET, MainFrame
    store = OwnSessionStore(env["tmp"] / "own.json")
    window = MainFrame(store=store, check_updates_at_start=False)
    try:
        assert pump(lambda: not window._first_snapshot)
        settle(window)
        assert window.session_list.GetCount() == 0
        assert window.chat_list.GetStrings() == [NO_SESSIONS_YET]
        assert "File, New Session (" in NO_SESSIONS_YET
        # The first session arrives: the usual line again.
        add_desktop(env, "local_a", "cli-a", "First one")
        window.refresh_sessions(force=True)
        assert pump(lambda: window.session_list.GetCount() == 1)
        assert window.chat_list.GetStrings() == [
            key_name("No session loaded. Choose one in the session list and press Enter.")]
    finally:
        fake_env.close_frame(window)




def test_hiding_every_session_is_not_a_first_run(frame, env, monkeypatch):
    from thechatplace.ui.main_frame import NO_SESSIONS_YET
    settle(frame)
    usual = frame.chat_list.GetStrings()
    for title in ("Blocked one", "Hub probe", "Quiet one"):
        select(frame, title)
        frame.on_hide()
        settle(frame)
    frame.refresh_sessions(force=True)
    assert pump(lambda: frame.session_list.GetCount() == 0)
    settle(frame)
    # The list is empty, but there are sessions: hidden ones.
    assert frame.chat_list.GetStrings() == usual != [NO_SESSIONS_YET]


def test_a_loaded_session_is_left_alone_when_the_sessions_go(frame, env):
    from thechatplace.ui.main_frame import NO_SESSIONS_YET
    _load_reply(frame, env, "Only one message here.")
    before = frame.chat_list.GetStrings()
    frame._snapshot = dataclasses.replace(frame._snapshot, sessions=[])
    frame._sync_no_session_line()
    assert frame.chat_list.GetStrings() == before != [NO_SESSIONS_YET]


def test_when_the_last_session_goes_the_first_run_line_comes_back(env):
    import shutil
    from thechatplace.ui.main_frame import NO_SESSIONS_YET, MainFrame
    add_desktop(env, "local_a", "cli-a", "Only one")
    window = MainFrame(store=OwnSessionStore(env["tmp"] / "own.json"),
                       check_updates_at_start=False)
    try:
        assert pump(lambda: window.session_list.GetCount() == 1)
        assert window.chat_list.GetStrings() != [NO_SESSIONS_YET]
        shutil.rmtree(env["desktop"] / "local_a")  # deleted in the desktop app
        window.refresh_sessions(force=True)
        assert pump(lambda: window.session_list.GetCount() == 0)
        settle(window)
        assert window.chat_list.GetStrings() == [NO_SESSIONS_YET]
    finally:
        fake_env.close_frame(window)


def test_the_first_run_line_names_this_platform_s_key():
    from thechatplace.ui.main_frame import NO_SESSIONS_YET
    key = "Cmd+N" if wx.Platform == "__WXMAC__" else "Ctrl+N"
    assert f"File, New Session ({key})" in NO_SESSIONS_YET


# -- New Session and Continue Here fields (#178) ------------------------------------------


def test_new_session_folder_is_as_wide_as_the_other_fields(frame, tmp_path):
    from thechatplace.ui.dialogs import NewSessionDialog
    dialog = NewSessionDialog(frame, str(tmp_path))
    try:
        dialog.Layout()
        # Browse and From GitHub moved under it, so it isn't squeezed.
        assert dialog.folder.GetSize().width == dialog.title_text.GetSize().width
    finally:
        dialog.Destroy()


def test_continue_here_shows_the_start_of_its_title_and_all_its_note(frame, tmp_path):
    from thechatplace.ui.dialogs import NewSessionDialog
    dialog = NewSessionDialog(frame, str(tmp_path), continue_from="Fix the flaky upload test")
    try:
        assert dialog.title_text.GetValue() == "Fix the flaky upload test (continued)"
        # Laid out before it's shown, so the title box has its full width
        # when it's first drawn: at its first small size (110 pixels) it
        # showed only the title's end.
        assert dialog.title_text.GetSize().width == dialog.folder.GetSize().width
        assert dialog.title_text.GetSize().width > dialog.title_text.GetTextExtent(
            dialog.title_text.GetValue()).width
        note = dialog.note
        if wx.Platform == "__WXMSW__":  # elsewhere it counts paragraphs, not lines
            lines = note.GetNumberOfLines()
            assert lines >= 6  # two paragraphs, wrapped
            assert note.GetClientSize().height >= lines * note.GetCharHeight()
    finally:
        dialog.Destroy()


def test_the_turn_status_is_one_line_and_keeps_its_ampersands(frame):
    # #179: a command's line breaks would show only its first line on the
    # single-line status (and stop Windows ending it in "..."), and an "&"
    # was taken as an access key, so screen readers didn't hear it.
    _waiting_turn(frame, _request(tool_input={"command": "npm i &&\nnpm test"}))
    shown = frame.turn_status.GetLabelText()
    assert "\n" not in shown and "npm i && npm test" in shown
    assert frame.turn_status.GetLabel() == shown.replace("&", "&&")
    session_part = frame.status_session.latest()
    assert "\n" not in session_part and "npm i && npm test" in session_part


# -- Session, Properties (#214) ---------------------------------------------------------------


def _properties(frame, monkeypatch, act=None):
    """Dialogs Properties opens, never shown: title, list name, rows."""
    seen = []

    def modal(dialog):
        seen.append(dict(title=dialog.GetTitle(), name=dialog.list.GetName(),
                         selected=dialog.list.GetSelection(),
                         rows=[dialog.list.GetString(i)
                               for i in range(dialog.list.GetCount())]))
        if act:
            act(dialog)
        dialog.Destroy()
    monkeypatch.setattr(frame, "_modal", modal)
    return seen


def _alt_enter(frame, monkeypatch, focus):
    monkeypatch.setattr(wx.Window, "FindFocus", staticmethod(lambda: focus))
    event = wx.KeyEvent(wx.wxEVT_CHAR_HOOK)
    event.SetKeyCode(wx.WXK_RETURN)
    event.SetAltDown(True)
    frame._on_char_hook(event)
    return event.GetSkipped()


def _key(frame, monkeypatch, focus, code, alt=False, ctrl=False, shift=False):
    monkeypatch.setattr(wx.Window, "FindFocus", staticmethod(lambda: focus))
    event = wx.KeyEvent(wx.wxEVT_CHAR_HOOK)
    event.SetKeyCode(code)
    event.SetUnicodeKey(code if code < wx.WXK_START else 0)
    event.SetAltDown(alt)
    event.SetControlDown(ctrl)
    event.SetShiftDown(shift)
    frame._on_char_hook(event)
    return event.GetSkipped()


def _key_up(frame, control):
    event = wx.KeyEvent(wx.wxEVT_KEY_UP)
    event.SetEventObject(control)
    frame._on_list_key_up(event)


def test_alt_y_and_ctrl_enter_in_a_chat_with_no_reply_box_say_so(frame, env, monkeypatch):
    """bld13: in a chat that can't be replied to here, Alt+Y went to the
    messages list's type-ahead and Ctrl+Enter did nothing. Both now say
    there's no reply box and where to find why, and leave focus be: from
    the messages and from anything in About replying's area, once per press.
    Alt+Y only where there are access keys (not a Mac)."""
    said = frame.no_reply_box_text()
    assert ("Cmd+3" if wx.Platform == "__WXMAC__" else "Ctrl+3") in said
    select(frame, "Blocked one")  # a desktop app session: read-only here
    frame.on_open_session()
    settle(frame)
    assert not frame._can_edit(frame._open)
    alt_y = wx.Platform != "__WXMAC__"
    buttons = [frame.reply_claude_btn, frame.continue_btn]
    for place in [frame.chat_list, frame.desktop_note] + buttons:
        if place not in buttons:
            env["feedback"].clear()
            assert not _key(frame, monkeypatch, place, wx.WXK_RETURN, ctrl=True), place
            assert env["feedback"] == [said], place
            _key_up(frame, place)
        if alt_y:
            env["feedback"].clear()
            assert not _key(frame, monkeypatch, place, ord("Y"), alt=True), place
            assert env["feedback"] == [said], place
            _key_up(frame, place)
    # Ctrl+Enter on a button is the button's: a button takes it as Enter.
    for button in buttons:
        env["feedback"].clear()
        _key(frame, monkeypatch, button, wx.WXK_RETURN, ctrl=True)
        assert said not in env["feedback"], button
    # Held down, it's said once; let go, or move away, and it's said again.
    # On a Mac no key-up comes while Command is held, so each press is said.
    once = wx.Platform != "__WXMAC__"
    env["feedback"].clear()
    for _ in range(3):
        _key(frame, monkeypatch, frame.chat_list, wx.WXK_RETURN, ctrl=True)
    assert env["feedback"] == ([said] if once else [said] * 3)
    _key_up(frame, frame.chat_list)
    env["feedback"].clear()
    _key(frame, monkeypatch, frame.chat_list, wx.WXK_RETURN, ctrl=True)
    frame._forget_no_reply_box_key()  # focus moved before the key-up came
    _key(frame, monkeypatch, frame.chat_list, wx.WXK_RETURN, ctrl=True)
    assert env["feedback"] == [said, said]
    _key_up(frame, frame.chat_list)
    # Other keys on Enter and Y aren't taken: Steer's, Send and Save's,
    # Alt+Shift+Y and Ctrl+Alt+Y (AltGr).
    env["feedback"].clear()
    _key(frame, monkeypatch, frame.chat_list, wx.WXK_RETURN, ctrl=True, alt=True)
    _key(frame, monkeypatch, frame.chat_list, wx.WXK_RETURN, ctrl=True, shift=True)
    _key(frame, monkeypatch, frame.chat_list, ord("Y"), alt=True, shift=True)
    _key(frame, monkeypatch, frame.chat_list, ord("Y"), alt=True, ctrl=True)
    assert said not in env["feedback"]
    # Not from the session list, whose row may be another chat.
    _key(frame, monkeypatch, frame.session_list, wx.WXK_RETURN, ctrl=True)
    assert said not in env["feedback"]
    # A chat you can reply to: Alt+Y and Ctrl+Enter are as ever.
    select(frame, "Hub probe")
    frame.on_open_session()
    settle(frame)
    _key(frame, monkeypatch, frame.chat_list, ord("Y"), alt=True)
    _key(frame, monkeypatch, frame.chat_list, wx.WXK_RETURN, ctrl=True)
    assert said not in env["feedback"]
    # No chat open at all.
    frame.unload_session()
    _key(frame, monkeypatch, frame.chat_list, wx.WXK_RETURN, ctrl=True)
    assert said not in env["feedback"]


@atk
def test_alt_l_and_alt_m_go_to_the_lists_not_their_scroll_panes(frame, env):
    """On Linux the list labels' access keys go to the lists' tree views,
    the widgets Orca reads, as Ctrl+1 and Ctrl+2 do (#786); wxGTK pointed
    them at the scrolled windows. Still so after idle, once a chat is open
    (its name in the label, Send and the rest enabled), and after a turn's
    controls change. Your message is a guard: wxGTK already gets it right."""
    from thechatplace.ui import gtk_a11y
    settle(frame)
    assert gtk_a11y.label_target_is_inner(frame.sessions_label, frame.session_list) is True
    assert gtk_a11y.label_target_is_inner(frame.messages_label, frame.chat_list) is True
    select(frame, "Hub probe")
    frame.on_open_session()
    settle(frame)
    assert "Hub probe" in frame.messages_label.GetLabel()
    reply_label = next(c for c in frame.reply_text.GetParent().GetChildren()
                       if isinstance(c, wx.StaticText) and "Your message" in c.GetLabel())
    frame.send_btn.Disable()
    settle(frame)
    frame.send_btn.Enable()
    settle(frame)
    assert gtk_a11y.label_target_is_inner(frame.sessions_label, frame.session_list) is True
    assert gtk_a11y.label_target_is_inner(frame.messages_label, frame.chat_list) is True
    assert gtk_a11y.label_target_is_inner(reply_label, frame.reply_text) is True


def test_alt_enter_in_the_session_list_shows_the_session_properties(frame, env, monkeypatch):
    add_transcript(env, "C:\\G\\Repo", "cli-a", [
        user_text("See https://example.com/a"),
        assistant_block(text_block("Done"), message_id="m1"),
        assistant_block(tool_use_block("Read", {"file_path": "a.py"}), message_id="m2"),
        tool_result("toolu_1", "text")])
    seen = _properties(frame, monkeypatch)
    opened = []
    monkeypatch.setattr(frame, "on_open_session", lambda *a: opened.append(True))
    focused = []
    monkeypatch.setattr(frame.session_list, "SetFocus", lambda: focused.append(True))
    select(frame, "Quiet one")
    assert not _alt_enter(frame, monkeypatch, frame.session_list)
    assert pump(lambda: seen)
    assert not opened  # Alt+Enter isn't Enter: the session isn't loaded
    dialog = seen[0]
    assert dialog["title"] == "Properties of Quiet one"
    assert dialog["name"] == "Properties" and dialog["selected"] == 0
    rows = dialog["rows"]
    assert rows[0] == "Title: Quiet one"
    assert "Kind: Desktop app session" in rows
    assert "Messages: 2" in rows and "Tool calls: 1" in rows and "Links: 1" in rows
    assert "Subagents: 0" in rows  # #468
    assert "Session ID: cli-a" in rows
    assert any(r.startswith("Transcript: ") and r.endswith("cli-a.jsonl") for r in rows)
    assert focused  # back on the list it came from
    assert not frame._properties_busy


def test_session_properties_without_a_transcript(frame, env, monkeypatch):
    seen = _properties(frame, monkeypatch)
    select(frame, "Blocked one")
    _alt_enter(frame, monkeypatch, frame.session_list)
    assert pump(lambda: seen)
    rows = seen[0]["rows"]
    assert "Status: Needs you: Pick a name" in rows
    assert "Transcript: not on disk" in rows
    assert not any(r.startswith("Messages") for r in rows)


def test_session_properties_survive_a_failing_read(frame, env, monkeypatch):
    add_transcript(env, "C:\\G\\Repo", "cli-a", [user_text("Hi")])

    def broken(path):
        raise OSError("locked")
    from thechatplace.transcript import TranscriptReader
    monkeypatch.setattr(TranscriptReader, "refresh", broken)
    seen = _properties(frame, monkeypatch)
    select(frame, "Quiet one")
    _alt_enter(frame, monkeypatch, frame.session_list)
    assert pump(lambda: seen)
    rows = seen[0]["rows"]
    # There but unreadable (locked, say): never "not on disk".
    assert any(r.startswith("Transcript: ") and r.endswith("cli-a.jsonl") for r in rows)
    assert "Transcript read: failed (locked)" in rows
    assert not frame._properties_busy  # Alt+Enter works again


def test_a_second_alt_enter_while_reading_is_ignored(frame, env, monkeypatch):
    add_transcript(env, "C:\\G\\Repo", "cli-a", [user_text("Hi")])
    release = threading.Event()
    real = frame.sessions.open_reader_with_facts

    def slow(path):
        release.wait(5)
        return real(path)
    monkeypatch.setattr(frame.sessions, "open_reader_with_facts", slow)
    seen = _properties(frame, monkeypatch)
    select(frame, "Quiet one")
    _alt_enter(frame, monkeypatch, frame.session_list)
    assert frame._properties_busy
    _alt_enter(frame, monkeypatch, frame.session_list)  # ignored, not queued
    release.set()
    assert pump(lambda: seen and not frame._properties_busy)
    pump(lambda: False, timeout=0.3)
    assert len(seen) == 1
    _alt_enter(frame, monkeypatch, frame.session_list)  # and works again
    assert pump(lambda: len(seen) == 2)


def test_session_properties_not_shown_over_another_dialog_or_once_closing(frame, env,
                                                                           monkeypatch):
    seen = _properties(frame, monkeypatch)
    select(frame, "Quiet one")
    monkeypatch.setattr(frame, "_open_modal", lambda: frame)
    _alt_enter(frame, monkeypatch, frame.session_list)
    assert pump(lambda: not frame._properties_busy)
    assert not seen
    assert env["feedback"][-1].startswith("Properties: another window is open.")
    monkeypatch.setattr(frame, "_open_modal", lambda: None)
    frame._closing = True
    try:
        _alt_enter(frame, monkeypatch, frame.session_list)
        assert pump(lambda: not frame._properties_busy)
        pump(lambda: False, timeout=0.3)
        assert not seen
    finally:
        frame._closing = False


def test_alt_enter_in_the_messages_shows_the_message_properties(frame, env, monkeypatch):
    add_transcript(env, "C:\\G\\Repo", "cli-a", [
        user_text("Hello there"), assistant_block(text_block("Hi\nback"), message_id="m1")])
    select(frame, "Quiet one")
    frame.on_open_session()
    assert pump(lambda: frame._chat_loaded)
    read = []
    monkeypatch.setattr(frame, "on_read_message", lambda: read.append(True))
    seen = _properties(frame, monkeypatch)
    frame.chat_list.SetSelection(1)
    assert not _alt_enter(frame, monkeypatch, frame.chat_list)
    assert not read  # Alt+Enter isn't Enter: the message isn't opened
    rows = seen[0]["rows"]
    assert seen[0]["title"] == "Properties of message 2 of 2"
    assert rows[0] == "From: Claude"
    assert "Position: 2 of 2" in rows and "Lines: 2" in rows and "Words: 2" in rows
    # In the reply box it's the loaded session's.
    _alt_enter(frame, monkeypatch, frame.reply_text)
    assert pump(lambda: len(seen) == 2)
    assert seen[1]["title"] == "Properties of Quiet one"
    # The message menu's Properties is the message's.
    monkeypatch.setattr(wx.Window, "FindFocus", staticmethod(lambda: frame.chat_list))
    menu = frame._message_menu()
    try:
        item = menu.GetMenuItems()[-1]
        assert item.IsEnabled()
        menu.ProcessEvent(wx.CommandEvent(wx.wxEVT_MENU, item.GetId()))
    finally:
        menu.Destroy()
    assert seen[2]["title"] == "Properties of message 2 of 2"


def test_other_enter_keys_in_the_messages_are_not_properties(frame, env, monkeypatch):
    add_transcript(env, "C:\\G\\Repo", "cli-a", [user_text("Hello there")])
    select(frame, "Quiet one")
    frame.on_open_session()
    assert pump(lambda: frame._chat_loaded)
    read, props = [], []
    monkeypatch.setattr(frame, "on_read_message", lambda: read.append(True))
    monkeypatch.setattr(frame, "on_properties", lambda: props.append(True))
    monkeypatch.setattr(wx.Window, "FindFocus", staticmethod(lambda: frame.chat_list))

    def press(key=wx.WXK_RETURN, alt=False, ctrl=False, shift=False):
        event = wx.KeyEvent(wx.wxEVT_CHAR_HOOK)
        event.SetKeyCode(key)
        event.SetAltDown(alt)
        event.SetControlDown(ctrl)
        event.SetShiftDown(shift)
        frame._on_char_hook(event)
    press(wx.WXK_NUMPAD_ENTER, alt=True)
    assert props == [True] and not read  # Alt with the keypad's Enter too
    press(alt=True, shift=True)  # reads the message, as it always did
    press(alt=True, ctrl=True)  # AltGr+Enter on many keyboards
    assert props == [True] and read == [True]
    press()
    assert read == [True, True]


def test_properties_with_nothing_selected(frame, env, monkeypatch):
    seen = _properties(frame, monkeypatch)
    monkeypatch.setattr(wx.Window, "FindFocus", staticmethod(lambda: frame.chat_list))
    frame.on_properties()
    assert env["feedback"][-1] == "No message selected."
    frame.session_list.SetSelection(wx.NOT_FOUND)
    monkeypatch.setattr(wx.Window, "FindFocus", staticmethod(lambda: frame.session_list))
    frame.on_properties()
    assert env["feedback"][-1] == "No session selected."
    assert not seen


def test_properties_copies_lines_and_is_on_the_menus(frame, env, monkeypatch):
    def act(dialog):
        dialog.list.SetSelection(1)
        dialog.copy_selected()
        dialog.copy_all()
    seen = _properties(frame, monkeypatch, act)
    select(frame, "Quiet one")
    _alt_enter(frame, monkeypatch, frame.session_list)
    assert pump(lambda: seen)
    assert env["copied"][-2] == seen[0]["rows"][1]
    assert env["copied"][-1] == "\n".join(seen[0]["rows"])
    assert env["feedback"][-2:] == ["Copied the line.", "Copied the properties."]
    view = [item.GetItemLabel() for item in frame.GetMenuBar().GetMenu(frame.GetMenuBar().FindMenu("Session")).GetMenuItems()]
    assert "&Properties...\tAlt+Enter" in view
    menu, actions = frame._session_menu()
    try:
        labels = [i.GetItemLabel() for i in menu.GetMenuItems()]
        assert labels[-1] == "Pr&operties...\tAlt+Enter"
        assert actions[menu.GetMenuItems()[-1].GetId()] == frame.on_properties
    finally:
        menu.Destroy()
    menu = frame._message_menu()
    try:
        item = menu.GetMenuItems()[-1]
        assert item.GetItemLabel() == "&Properties...\tAlt+Enter"
        assert not item.IsEnabled()  # no message selected
    finally:
        menu.Destroy()


def test_properties_dialog_is_named_for_screen_readers(frame):
    from thechatplace.ui.dialogs import PropertiesDialog
    dialog = PropertiesDialog(frame, "Properties of Quiet one", ["Title: Quiet one"],
                              lambda text, one: None)
    try:
        assert dialog.GetTitle() == "Properties of Quiet one"
        assert dialog.list.GetName() == "Properties"
        labels = [c.GetLabel() for c in dialog.GetChildren() if isinstance(c, wx.StaticText)]
        assert labels == ["&Properties:"]
        assert dialog.GetEscapeId() == wx.ID_CANCEL
    finally:
        dialog.Destroy()


@pytest.mark.parametrize("handler", ["on_send", "on_stop", "on_continue_here",
    "on_remote_control", "on_usage", "on_changes", "on_copy_session_link",
    "on_delete_permanently", "on_attach_files", "on_insert_command", "on_turn_status",
    "remove_queued", "send_queued_now", "edit_queued", "on_steer", "steer_queued"])
def test_codex_commands_never_reach_claude_with_colliding_id(frame, monkeypatch, handler):
    from types import SimpleNamespace
    from thechatplace.providers.claude import ClaudeConversations
    from thechatplace.providers.codex import CodexProvider
    from thechatplace.session_controller import SessionController

    settle(frame)
    owned = next(s for s in frame._snapshot.sessions if s.is_own)
    foreign = dataclasses.replace(owned, provider="codex", key=f"codex:{owned.cli_session_id}")
    calls = []

    class NeverConnect:
        def request(self, *args):
            raise AssertionError("Command guard must not perform RPC")

    frame.sessions = SessionController([ClaudeConversations(), CodexProvider(NeverConnect())])
    frame._open = foreign
    monkeypatch.setattr(frame, "_selected_session", lambda: foreign)
    frame._runners[owned.cli_session_id] = SimpleNamespace(cancel=lambda: calls.append("cancel"))
    frame._pending[owned.cli_session_id] = [object()]
    monkeypatch.setattr(frame, "_feedback", calls.append)
    getattr(frame, handler)()
    if handler == 'on_usage':
        assert pump(lambda: calls)
        assert len(calls) == 1 and 'Could not read Codex usage' in calls[0]
    elif handler == 'on_changes':
        # Codex supports this read-only command now, but this fixture hasn't
        # loaded a chat. It still must not reach the colliding Claude runner.
        assert calls == ["The messages are still loading."]
    else:
        assert len(calls) == 1 and "isn't available for Codex" in calls[0]
    assert frame.store.get(owned.cli_session_id).title == owned.title
    frame._runners.clear()
    frame._pending.clear()


def test_codex_drafts_and_queues_do_not_reuse_claude_native_id(frame):
    settle(frame)
    owned = next(s for s in frame._snapshot.sessions if s.is_own)
    frame._open = dataclasses.replace(owned, provider="codex", key=f"codex:{owned.cli_session_id}")
    frame._drafts[owned.cli_session_id] = "Claude draft"
    frame._queued[owned.cli_session_id] = ["Claude queued prompt"]
    frame.reply_text.SetValue("Foreign text")
    frame._save_draft()
    assert frame._drafts[owned.cli_session_id] == "Claude draft"
    assert frame._queued_rows() == []
    frame._update_send_state()
    assert not frame.send_btn.IsEnabled() and not frame.stop_btn.IsEnabled()


def test_owned_codex_rename_uses_provider_identity(frame):
    from thechatplace.own_store import OwnSession

    settle(frame)
    owned = next(s for s in frame._snapshot.sessions if s.is_own)
    codex = OwnSession(owned.cli_session_id, "Owned Codex", owned.cwd, provider="codex")
    frame.store.add(codex)
    frame.rename_session(codex.to_info(), "Renamed Codex")
    assert frame.store.get(owned.cli_session_id).title == owned.title
    assert frame.store.get(owned.cli_session_id, "codex").title == "Renamed Codex"


@pytest.mark.parametrize("owned", [False, True])
def test_codex_history_uses_read_only_panel_and_own_provider_metadata(frame, monkeypatch, owned):
    from thechatplace.providers.claude import ClaudeConversations
    from thechatplace.providers.codex import CodexProvider
    from thechatplace.session_controller import SessionController
    from thechatplace.sessions import OWN

    settle(frame)
    claude = next(s for s in frame._snapshot.sessions if s.is_own)
    foreign = dataclasses.replace(claude, provider="codex", key=f"codex:{claude.cli_session_id}",
                                  source=OWN if owned else "external", unread=True)

    class Connection:
        def request(self, method, params):
            if method == "thread/read":
                assert params["includeTurns"] is False
                return {"thread": {"id": foreign.cli_session_id, "updatedAt": 1}}
            assert method in ("thread/turns/list", "thread/items/list")
            return {"data": []}

    frame.sessions = SessionController([ClaudeConversations(), CodexProvider(Connection())])
    original_unread = frame.store.get(claude.cli_session_id).unread
    frame._drafts[claude.cli_session_id] = "Claude draft"
    frame.open_session(foreign)
    assert pump(lambda: frame._chat_loaded and not frame._reader_busy)
    assert not frame.own_reply.IsShown()
    assert frame.desktop_reply.IsShown()
    assert "Reply in Codex" in frame.desktop_note.GetValue()
    assert not frame.continue_btn.IsShown() and not frame.reply_claude_btn.IsShown()
    assert not frame.send_btn.IsEnabled() and not frame.stop_btn.IsEnabled()
    assert not frame.reply_text.GetValue()
    assert "read-only" in messages_state(frame)
    assert frame._prompt_refused()
    assert frame.store.get(claude.cli_session_id).unread == original_unread


@pytest.mark.parametrize("owned", [False, True])
def test_codex_history_announces_new_reply_once_without_a_claude_runner(frame, env, owned):
    from thechatplace.sessions import OWN
    from thechatplace.transcript import ASSISTANT, ChatMessage

    settle(frame)
    claude = next(s for s in frame._snapshot.sessions if s.is_own)
    frame._open = dataclasses.replace(claude, provider="codex", title="Codex history",
                                     key="codex:synthetic", source=OWN if owned else "external")
    frame._chat_loaded = True
    message = ChatMessage(ASSISTANT, "The Codex result.", "", "codex-reply")
    env["spoken"].clear()
    frame._apply_chat(frame._open_generation, True, [message], 0, None)
    frame._apply_chat(frame._open_generation, True, [message], 0, None)
    assert sum("The Codex result" in text for text in env["spoken"]) == 1


def test_window_refresh_uses_shared_discovery_and_preserves_rows_during_codex_outage(frame, monkeypatch):
    from thechatplace.providers.base import Snapshot
    from thechatplace.providers.claude import ClaudeConversations
    from thechatplace.session_controller import SessionController
    from thechatplace.sessions import SessionInfo

    settle(frame)
    threads = []

    class Backend:
        provider_id = "codex"
        failed = False

        def collect(self):
            threads.append(threading.current_thread())
            if self.failed:
                raise RuntimeError("private backend details")
            return Snapshot(sessions=[SessionInfo("external", "codex:synthetic",
                "Synthetic Codex", "", "synthetic", provider="codex")])

    backend = Backend()
    frame.sessions = SessionController([ClaudeConversations(), backend])
    frame.refresh_sessions()
    assert pump(lambda: not frame._snapshot_busy)
    claude_keys = {s.key for s in frame._snapshot.sessions if s.provider == "claude"}
    assert claude_keys and "codex:synthetic" in frame._list_keys
    backend.failed = True
    frame.refresh_sessions()
    assert pump(lambda: not frame._snapshot_busy)
    assert "codex:synthetic" in frame._list_keys
    assert {s.key for s in frame._snapshot.sessions if s.provider == "claude"} == claude_keys
    assert frame._snapshot.stale_providers == {"codex"}
    assert frame._snapshot.newly_failed_providers == {"codex"}
    assert "private" not in str(frame._snapshot.provider_errors)
    backend.failed = False
    frame.refresh_sessions()
    assert pump(lambda: not frame._snapshot_busy)
    assert not frame._snapshot.stale_providers
    assert all(t is not threading.main_thread() for t in threads)


def test_claude_discovery_failure_preserves_rows_groups_and_first_summary(frame, monkeypatch):
    from thechatplace.ui import main_frame
    settle(frame)
    previous = frame._snapshot
    keys = list(frame._list_keys)
    first = frame._first_snapshot
    statuses = []
    monkeypatch.setattr(frame, "_status", statuses.append)
    def broken(*args, **kwargs):
        raise OSError("synthetic discovery failure")
    monkeypatch.setattr(main_frame, "collect", broken)
    frame.refresh_sessions()
    assert pump(lambda: not frame._snapshot_busy)
    assert frame._snapshot is previous
    assert frame._list_keys == keys
    assert frame._first_snapshot == first
    assert statuses == ["Couldn't read the session list: synthetic discovery failure"]


def test_settings_codex_option_is_named_and_requires_restart(frame):
    from thechatplace.ui.dialogs import SettingsDialog

    dialog = SettingsDialog(frame, speech.SpeechSettings(), speech.default_options())
    try:
        assert "Codex" in dialog.codex_enabled.GetLabelText()
        assert "restart required" in dialog.codex_enabled.GetLabelText()
        assert dialog.get_settings().codex_enabled is None
        dialog.codex_enabled.SetValue(True)
        assert dialog.get_settings().codex_enabled
    finally:
        dialog.Destroy()


@pytest.mark.parametrize("enabled", [None, False, True])
@pytest.mark.parametrize("installed", [False, True])
def test_opt_in_startup_lists_and_opens_synthetic_codex_history(env, monkeypatch, enabled, installed):
    from thechatplace.providers import codex
    from thechatplace.ui.main_frame import MainFrame

    calls = []
    real_provider = codex.CodexProvider
    thread = {"id": "synthetic", "name": "Codex fixture", "cwd": "/synthetic",
        "status": {"type": "notLoaded"}, "turns": [{"id": "turn", "items": [
            {"type": "agentMessage", "id": "answer", "text": "Synthetic reply"}]}]}

    class Connection:
        def request(self, method, params):
            calls.append(method)
            if method == "thread/list":
                return {"data": [] if params["archived"] else [thread], "nextCursor": None}
            if method == "thread/read":
                assert params["includeTurns"] is False
                return {"thread": {k: v for k, v in thread.items() if k != "turns"}}
            if method == "thread/turns/list":
                return {"data": [{"id": "turn", "items": [], "itemsView": "notLoaded"}]}
            assert method == "thread/items/list"
            return {"data": [{"turnId": "turn", "item": thread["turns"][0]["items"][0]}]}

    monkeypatch.setattr(codex, "CodexProvider", lambda **kwargs: real_provider(Connection()))
    monkeypatch.setattr(platform_paths, "find_codex", lambda: "synthetic-codex" if installed else None)
    effective = installed and enabled is not False
    speech.SpeechSettings(codex_enabled=enabled).save()
    add_desktop(env, "local_a", "cli-a", "Claude fixture")
    window = MainFrame(store=OwnSessionStore(env["tmp"] / "own.json"), check_updates_at_start=False)
    try:
        assert pump(lambda: not window._first_snapshot and not window._snapshot_busy)
        assert any(s.provider == "claude" for s in window._snapshot.sessions)
        foreign = [s for s in window._snapshot.sessions if s.provider == "codex"]
        assert bool(foreign) is effective
        if effective:
            assert "Codex" in window.session_list.GetString(window._list_keys.index("codex:synthetic"))
            window.speech.session_fields = ["title", "provider", "status"]
            show_view(window, "provider:codex")
            assert window._list_keys == ["codex:synthetic"]
            assert ", Codex," in window.session_list.GetString(0)
            show_view(window, "provider:claude")
            assert window._list_keys == ["local_a"]
            show_view(window, "provider:codex")
            window.open_session(foreign[0])
            assert pump(lambda: window._chat_loaded and not window._reader_busy)
            assert window.chat_list.GetString(0).startswith("Codex:")
            assert window.desktop_reply.IsShown() and not window.own_reply.IsShown()
        else:
            assert not calls
    finally:
        fake_env.close_frame(window)


@pytest.mark.parametrize('state,heard', [('status unavailable', False), ('idle', True)])
def test_codex_messages_name_preserves_read_only_and_known_status(frame, state, heard):
    settle(frame)
    info = next(iter(frame._snapshot.sessions))
    frame._open = dataclasses.replace(info, provider='codex', state=state,
                                     detail='', title='Codex reading', key='codex:fixture')
    frame._update_messages_label()
    assert frame.messages_label.GetLabelText() == 'Messages in Codex reading:'
    state = messages_state(frame)
    assert 'read-only' in state
    assert ('status unavailable' in state) is False
    assert ('idle' in state) is heard


def test_codex_read_failure_is_plain_and_hides_private_backend_error(frame):
    settle(frame)
    info = next(iter(frame._snapshot.sessions))
    frame._open = dataclasses.replace(info, provider='codex', key='codex:fixture')
    frame._chat_loaded = False
    frame._apply_chat(frame._open_generation, False, [], 0,
                     ValueError('private payload transcript pagination'))
    line = frame.chat_list.GetString(0)
    assert line == "Couldn't load this Codex chat. Try again, or open it in Codex to read it."


def test_codex_question_dialog_uses_ids_and_masks_secret_answers(frame):
    from types import SimpleNamespace
    from thechatplace.ui.dialogs import QuestionDialog
    request = SimpleNamespace(questions=lambda: [
        {'id': 'first', 'header': 'First', 'question': 'Same question', 'isSecret': True},
        {'id': 'second', 'header': 'Second', 'question': 'Same question'}])
    dialog = QuestionDialog(frame, 'Owned Codex', request, provider='Codex')
    try:
        for index, (_kind, controls, text) in enumerate(dialog._controls):
            controls[-1].SetValue(True)
            text.SetValue('  exact secret  ' if index == 0 else 'Second answer')
        assert dialog._controls[0][2].GetWindowStyle() & wx.TE_PASSWORD
        assert dialog.answers() == {'first': '  exact secret  ', 'second': 'Second answer'}
    finally:
        dialog.Destroy()


def test_codex_file_approval_requires_matching_details_and_rejects_scope_grants(frame):
    from thechatplace.providers.codex_requests import CodexRequest, FILES
    from thechatplace.ui.dialogs import CodexPermissionDialog
    request = CodexRequest(1, FILES, 'owned', 'turn', 'item')
    for detail, grant, allowed in [('', '', False), ('Update: file\n+line', '', True),
                                  ('Update: file\n+line', '/workspace', False)]:
        dialog = CodexPermissionDialog(frame, 'Owned', dataclasses.replace(request, grant_root=grant), detail)
        try:
            # A session write grant isn't offered at all, not just disabled.
            assert (dialog.allow is not None and dialog.allow.IsEnabled()) is allowed
            assert (dialog.allow is None) is bool(grant)
            assert dialog.GetDefaultItem() is dialog.buttons['decline']
        finally:
            dialog.Destroy()


def test_codex_command_approval_offers_only_listed_choices_and_reads_extra_access(frame):
    from thechatplace.providers.codex_requests import COMMAND, SAVED_RULE_NOTE, decode_request
    from thechatplace.ui.dialogs import CodexPermissionDialog
    base = dict(threadId='owned', turnId='turn', itemId='item', environmentId='local')
    # The captured sandbox escalation (#284): no decline, and a saved rule offered.
    escalation = decode_request(1, COMMAND, dict(base, command='synthetic branch', cwd='/workspace',
        additionalPermissions={'fileSystem': {'write': ['/workspace/.git']}},
        availableDecisions=['accept', {'acceptWithExecpolicyAmendment': {'execpolicy_amendment': ['x']}}, 'cancel']))
    dialog = CodexPermissionDialog(frame, 'Owned', escalation)
    try:
        assert list(dialog.buttons) == ['accept', 'cancel']
        assert [b.GetLabel() for b in dialog.buttons.values()] == ['&Allow Once', 'Deny and &Stop Turn']
        # No Deny on offer: a stray Enter answers later rather than stopping the turn.
        assert dialog.GetDefaultItem().GetId() == wx.ID_CANCEL
        text = dialog.request_text.GetValue()
        assert 'This also needs:\nWrite access to /workspace/.git' in text and SAVED_RULE_NOTE in text
        # Why there's no Allow for This Chat (#307).
        from thechatplace.ui.dialogs import CODEX_NOT_KEPT
        assert SAVED_RULE_NOTE + ' ' + CODEX_NOT_KEPT in text and dialog.chat_rule_button is None
        dialog.buttons['cancel'].Command(wx.CommandEvent(wx.wxEVT_BUTTON))
        assert dialog.choice == 'cancel'
    finally:
        dialog.Destroy()
    network = decode_request(2, COMMAND, dict(base, command=None, cwd=None,
        networkApprovalContext={'host': 'github.com', 'protocol': 'https'},
        availableDecisions=['accept', 'acceptForSession', 'decline', 'cancel']))
    dialog = CodexPermissionDialog(frame, 'Owned', network)
    try:
        # Allow for This Session is never offered (#298).
        assert list(dialog.buttons) == ['accept', 'decline', 'cancel']
        assert dialog.allow.IsEnabled() and dialog.GetDefaultItem() is dialog.buttons['decline']
        assert dialog.request_text.GetValue().startswith('Codex wants network access to:\ngithub.com (HTTPS)')
        # Escape is Answer Later: nothing chosen, nothing sent.
        assert dialog.GetEscapeId() == wx.ID_CANCEL and dialog.choice == ''
    finally:
        dialog.Destroy()
    blank = decode_request(3, COMMAND, dict(base, command='   ', cwd='/workspace',
                                            networkApprovalContext={'host': 'h.example', 'protocol': 'http'}))
    unreviewable = dataclasses.replace(blank, network_host='')
    dialog = CodexPermissionDialog(frame, 'Owned', unreviewable)
    try:
        assert not dialog.allow.IsEnabled()
    finally:
        dialog.Destroy()


def test_codex_provider_switch_restores_claude_choices(frame):
    from thechatplace.ui.dialogs import NewSessionDialog
    dialog = NewSessionDialog(frame, '', providers=('claude', 'codex'))
    try:
        dialog.model.SetSelection(1)
        dialog.provider_choice.SetSelection(1)
        dialog._on_provider()
        assert not dialog.model.IsEnabled() and dialog.provider() == 'codex'
        dialog.provider_choice.SetSelection(0)
        dialog._on_provider()
        assert dialog.model.IsEnabled() and dialog.model.GetSelection() == 1
    finally:
        dialog.Destroy()


def test_codex_kept_approval_button_names_its_scope_and_has_safe_default(frame, tmp_path):
    from thechatplace.providers.codex_permissions import candidate
    from thechatplace.providers.codex_requests import COMMAND, decode_request, SAVED_RULE_NOTE
    from thechatplace.ui.dialogs import CodexPermissionDialog
    request = decode_request(1, COMMAND, dict(threadId='owned', turnId='turn', itemId='item',
        command='git commit -m first', cwd=str(tmp_path), proposedExecpolicyAmendment=['git', 'commit'],
        availableDecisions=['accept', {'acceptWithExecpolicyAmendment': {'execpolicy_amendment': ['git', 'commit']}}, 'cancel']))
    dialog = CodexPermissionDialog(frame, 'Owned', request, chat_rule=candidate(request, str(tmp_path)))
    try:
        assert dialog.chat_rule_button is not None
        assert 'git commit' in dialog.chat_rule_button.GetToolTipText()
        assert 'outside the sandbox' in dialog.request_text.GetValue()
        assert SAVED_RULE_NOTE not in dialog.request_text.GetValue()
        assert 'only in this chat' in dialog.request_text.GetValue()
        assert 'If you choose Allow for This Chat' in dialog.request_text.GetValue()
        assert 'Allow Once keeps no approval' in dialog.request_text.GetValue()
        assert dialog.GetDefaultItem().GetId() == wx.ID_CANCEL
        assert dialog.GetEscapeId() == wx.ID_CANCEL
    finally:
        dialog.Destroy()


@pytest.mark.parametrize('old_key', [None, 'missing-message'])
def test_opening_chat_selects_latest_reply_before_permission_notices(frame, monkeypatch, old_key):
    from thechatplace.transcript import ChatMessage, ASSISTANT, PERMISSION_NOTICE, QUEUED
    visible = [ChatMessage(ASSISTANT, 'Latest reply', key='reply'),
               ChatMessage(PERMISSION_NOTICE, 'Allowed git commit', key='notice:commit'),
               ChatMessage(QUEUED, 'Queued prompt', key='queued:prompt')]
    frame._chat_messages = visible[:1]
    monkeypatch.setattr(frame, '_visible_messages', lambda: visible)
    frame._rebuild_chat_list(focus_newest=old_key is None, keep_key=old_key)
    assert frame._chat_keys[frame.chat_list.GetSelection()] == 'reply'


@pytest.mark.parametrize('count,noun', [(1, 'request'), (2, 'requests')])
def test_codex_turn_status_remembered_approval_count(frame, count, noun):
    from thechatplace.providers.codex_runtime import CodexChatState
    notices = tuple(('turn', i, 'Allowed git commit, as you said for this chat.') for i in range(count))
    state = CodexChatState('owned', 'working', 'turn', 'inProgress', permission_notices=notices)
    text = frame._codex_status_text(state)
    assert f'{count} {noun} allowed automatically.' in text
    # Counts only: the commands are in Lists, Approvals (#564).
    assert 'as you said for this chat' not in text and 'git commit' not in text


def _heavy_turn(count=40):
    """A turn whose automatic review allowed ``count`` commands, one saved
    rule allowed another, and one request was denied (#564)."""
    from thechatplace.providers.codex_events import decode_event
    notices = []
    for number in range(count):
        status = 'denied' if number == count // 2 else 'approved'
        event = decode_event('item/autoApprovalReview/completed', {
            'threadId': 'owned', 'turnId': 'turn', 'reviewId': str(number),
            'action': {'type': 'command', 'command': f'synthetic-command {number}'},
            'review': {'status': status, 'rationale': 'Synthetic reason.'}})
        notices.append(('turn', event.item_id, event.text))
    notices.append(('turn', 7, 'Allowed git status, as you said for this chat.'))
    return tuple(notices)


@pytest.mark.parametrize('activity', [False, True])
def test_a_heavy_turn_says_and_shows_only_what_wasnt_allowed(frame, monkeypatch, activity):
    """Kelly's #564: dozens of automatic approvals buried the chat. Allowed
    requests are said and shown only with the chat's tool activity on; the
    denial is said once and always shown."""
    from thechatplace.providers.codex_runtime import CodexChatState
    from thechatplace.transcript import PERMISSION_NOTICE
    settle(frame)
    spoken = []
    monkeypatch.setattr(frame, "_say", lambda text, **kw: spoken.append(text))
    monkeypatch.setattr(frame, "_notify", lambda *a, **kw: None)
    monkeypatch.setattr(frame, "refresh_sessions", lambda *a, **kw: None)
    frame.store.add(OwnSession("owned", "Heavy chat", "C:/w", provider="codex", started=True))
    info = frame.store.get("owned", provider="codex").to_info()
    if activity:
        frame.tool_activity.add(info.key)
    notices = _heavy_turn()
    state = CodexChatState("owned", "working", "turn", "inProgress", permission_notices=notices)
    for _ in range(3):  # the same state arrives again and again while the turn runs
        frame._on_owned_update("codex", state)
    said = [text for text in spoken if 'synthetic-command' in text or 'as you said' in text]
    # With tool activity on, each is said once, as tool calls are.
    assert len(said) == (len(notices) if activity else 1)
    assert sum('denied the request' in text for text in said) == 1
    frame.tool_activity.discard(info.key)
    monkeypatch.setattr(frame, "_open", info)
    monkeypatch.setattr(frame, "_can_edit", lambda i: True)
    frame._show_activity = activity
    frame._codex_states[info.key] = state
    rows = [m for m in frame._queued_rows() if m.kind == PERMISSION_NOTICE]
    assert len(rows) == (len(notices) if activity else 1)
    assert any('denied the request' in m.text for m in rows)
    frame._codex_states.clear()


def test_lists_approvals_has_the_history_and_this_runs_saved_rule(frame, monkeypatch):
    """Lists, Approvals (#564): the review history from disk, then what this
    run allowed by saved rule, newest first, each once."""
    from thechatplace import lists
    from thechatplace.providers.codex_runtime import CodexChatState
    frame.store.add(OwnSession("owned", "Heavy chat", "C:/w", provider="codex", started=True))
    info = frame.store.get("owned", provider="codex").to_info()
    notices = _heavy_turn(4)
    # The history has an earlier turn's decision this run no longer holds.
    earlier = ('turn-0', 'auto-review:old', 'Codex automatic review allowed the request.' + chr(10) + 'Command: git fetch')
    saved = (earlier,) + tuple((t, i, x) for t, i, x in notices if str(i).startswith('auto-review:'))
    asked = []
    monkeypatch.setattr(frame.sessions, "owned_action",
                        lambda action, record: asked.append((action, record.provider)) or saved)
    frame._codex_states[info.key] = CodexChatState("owned", "idle", "turn", "completed",
                                                   permission_notices=notices)
    rows, problem = frame._approvals_for(info)
    assert asked == [("review_history", "codex")]
    assert problem == "" and len(rows) == 6 and rows[0] == earlier and rows[-1][1] == 'saved-rule:7'
    items = lists.approval_items(rows)
    assert items[0].row == 'Allowed: git status. You allowed it for this chat.'
    frame._codex_states.clear()


@pytest.mark.parametrize("provider,is_own,expected", [
    ("claude", True, "Auto approvals aren't listed for Claude chats yet."),
    ("codex", False, "Auto approvals are listed only for Codex chats run in The Chat Place.")])
def test_lists_approvals_says_why_when_it_cant_list(frame, provider, is_own, expected):
    from types import SimpleNamespace
    assert frame._approvals_for(SimpleNamespace(provider=provider, is_own=is_own)) == ([], expected)


def test_owned_codex_ui_creates_sends_queues_and_recovers_stopped_text(frame):
    from test_codex_runtime import Connection
    from thechatplace.providers.codex import CodexProvider
    from thechatplace.providers.codex_runtime import CodexChatRuntime
    from thechatplace.providers.codex_events import CodexEvent
    from thechatplace.providers.claude import ClaudeConversations
    from thechatplace.session_controller import SessionController

    settle(frame)
    connection = Connection()
    original_request = connection.request
    def request(method, params):
        if method == 'thread/list':
            return {'data': [], 'nextCursor': None}
        if method == 'thread/read':
            return {'thread': {'id': params['threadId'], 'cwd': '/workspace',
                              'turns': [], 'status': {'type': 'idle'}}}
        return original_request(method, params)
    connection.request = request
    runtime = CodexChatRuntime(lambda state: wx.CallAfter(frame._on_codex_update, state),
                               factory=lambda exe: connection)
    frame.sessions = SessionController([ClaudeConversations(), CodexProvider(connection, runtime=runtime)])
    try:
        frame._create_codex_owned('/workspace', 'Owned UI', 'First')
        assert pump(lambda: connection.turns == 1 and frame._open.provider == 'codex'
                    and not frame._codex_send_pending and not frame._codex_preparing)
        record = frame.store.get(frame._open.cli_session_id, provider='codex')
        assert record is not None and frame.own_reply.IsShown()
        frame.reply_text.SetValue('Queued')
        frame.on_send()
        assert pump(lambda: frame._codex_states[frame._open.key].queued == ('Queued',))
        frame.reply_text.SetValue('Draft typed later')
        frame.on_stop()
        assert pump(lambda: frame.reply_text.GetValue() == 'Queued\n\nDraft typed later')
        assert connection.turns == 1
        connection.events.append(CodexEvent('turn_completed', record.cli_session_id, 'turn-1', status='interrupted'))
        assert pump(lambda: frame._codex_states[frame._open.key].outcome == 'interrupted')
        assert any(method == 'turn/interrupt' for method, _params in connection.calls)
    finally:
        runtime.close()


def test_new_owned_codex_chat_can_send_before_history_is_available(frame):
    from test_codex_runtime import Connection
    from thechatplace.providers.codex import CodexProvider
    from thechatplace.providers.codex_runtime import CodexChatRuntime
    from thechatplace.providers.claude import ClaudeConversations
    from thechatplace.session_controller import SessionController

    settle(frame)
    connection = Connection()
    original_request = connection.request
    def request(method, params):
        if method == 'thread/list':
            return {'data': [], 'nextCursor': None}
        if method == 'thread/read':
            raise RuntimeError('Empty history is not available yet')
        return original_request(method, params)
    connection.request = request
    runtime = CodexChatRuntime(lambda state: wx.CallAfter(frame._on_codex_update, state),
                               factory=lambda exe: connection)
    frame.sessions = SessionController([ClaudeConversations(), CodexProvider(connection, runtime=runtime)])
    try:
        frame._create_codex_owned('/workspace', 'Empty owned UI', '')
        assert pump(lambda: frame._open is not None and frame._open.provider == 'codex'
                    and frame._chat_loaded and not frame._reader_busy)
        assert not frame._codex_preparing
        frame.reply_text.SetValue('First explicit message')
        frame.on_send()
        assert pump(lambda: connection.turns == 1 and not frame._codex_send_pending)
        assert [params['input'][0]['text'] for method, params in connection.calls
                if method == 'turn/start'] == ['First explicit message']
    finally:
        runtime.close()


@pytest.mark.parametrize('reselect', [False, True])
def test_stop_recovers_an_empty_codex_chat_after_permission_save_fails(frame, env, tmp_path, reselect):
    from test_codex_auto_review import SavedHistoryConnection
    from thechatplace.providers.codex import CodexProvider
    from thechatplace.providers.codex_runtime import CodexChatRuntime
    from thechatplace.providers.claude import ClaudeConversations
    from thechatplace.session_controller import SessionController

    settle(frame)
    other = frame._snapshot.sessions[0]
    connection = SavedHistoryConnection()
    request = connection.request

    def discovery(method, params):
        if method == 'thread/list':
            return {'data': [], 'nextCursor': None}
        return request(method, params)

    connection.request = discovery
    runtime = CodexChatRuntime(lambda state: wx.CallAfter(frame._on_codex_update, state),
                               factory=lambda exe: connection)
    frame.sessions = SessionController([ClaudeConversations(), CodexProvider(connection, runtime=runtime)])
    try:
        record = runtime.create(str(tmp_path), 'Synthetic recovery chat')
        frame.store.add(record)
        frame.open_session(record.to_info())
        assert pump(lambda: frame._chat_loaded and not frame._reader_busy)
        change = runtime.prepare_policy(record, 'workspace-write', 'on-request', 'auto_review')
        runtime.finish_policy(change, False)
        assert not runtime.ready(record)
        if reselect:
            frame.open_session(other)
            assert pump(lambda: frame._chat_loaded and not frame._reader_busy)
            frame.open_session(record.to_info())
            assert pump(lambda: frame._chat_loaded and not frame._reader_busy and not frame._codex_preparing)
        frame.on_stop()
        assert pump(lambda: runtime.ready(record) and any('permissions rechecked' in text for text in env['feedback']))
        assert not any('reconnected' in text for text in env['feedback'])
        frame.reply_text.SetValue('Deliberate message after failed-save recovery')
        frame.on_send()
        assert pump(lambda: connection.turns == 1 and not frame._codex_send_pending)
        turns = [params for method, params in connection.calls if method == 'turn/start']
        assert turns[0]['approvalsReviewer'] == 'user'
        assert turns[0]['sandboxPolicy']['type'] == 'readOnly'
        assert not any(method == 'thread/resume' for method, _ in connection.calls)
        assert frame.store.get(record.cli_session_id, provider='codex').provider_options == record.provider_options
    finally:
        runtime.close()


def test_stop_of_an_active_codex_turn_with_a_problem_does_not_attempt_reopen(frame, env, monkeypatch, tmp_path):
    from test_codex_auto_review import SavedHistoryConnection
    from thechatplace.providers.codex import CodexProvider
    from thechatplace.providers.codex_runtime import CodexChatRuntime
    from thechatplace.session_controller import SessionController

    settle(frame)
    connection = SavedHistoryConnection()
    runtime = CodexChatRuntime(factory=lambda exe: connection)
    frame.sessions = SessionController([CodexProvider(connection, runtime=runtime)])
    try:
        record = runtime.create(str(tmp_path), 'Synthetic active chat')
        frame.store.add(record)
        runtime.send(record, 'Initial synthetic turn')
        runtime._problems[record.cli_session_id] = 'Synthetic approval storage failure'
        frame._on_codex_update(runtime.snapshot(record.cli_session_id))
        reopened = []
        monkeypatch.setattr(runtime, '_reopen', lambda record: reopened.append(record))  # reopen and recover
        frame._stop_codex_owned(record.to_info())
        assert pump(lambda: any('Stop requested' in text for text in env['feedback']))
        assert any(method == 'turn/interrupt' for method, _ in connection.calls)
        assert reopened == []
        assert not runtime.ready(record)
    finally:
        runtime.close()


def refuse_codex_creation(frame, monkeypatch):
    from thechatplace.providers.codex_rpc import CodexTurnRejected
    def refuse(*args, **options):
        raise CodexTurnRejected('sandbox_unavailable')
    monkeypatch.setattr(frame.sessions, 'create_owned', refuse)
    monkeypatch.setattr(frame.sessions, 'fork_owned', refuse)
    stores = []
    monkeypatch.setattr(frame.store, 'add', lambda record: stores.append(record))
    return stores


def wait_for_loaded(frame, env, title):
    """Wait until the opened chat's history has arrived and "Loaded <title>"
    has been said. Opening a chat sets ``_open`` at once but reads its history
    on the pool, and that read ends with a feedback line of its own. A test
    that then waits for the last feedback line to be something else races it:
    on a busy runner both land in the same batch of pending events, "Loaded"
    second, and the line waited for is never last (#736)."""
    assert pump(lambda: frame._open is not None and frame._open.title == title
                and any(text.startswith(f'Loaded {title}') for text in env["feedback"]))


@pytest.mark.parametrize('source', [None, 'continue'])
def test_refused_new_codex_chat_with_no_editable_chat_copies_the_first_message(frame, env, monkeypatch, source):
    from thechatplace.sessions import SessionInfo
    # New Session (or Continue Here) is closed by the time Codex refuses, and
    # with no editable chat open the message box is hidden, so the first
    # message goes to the clipboard, said first, before the reason (#257).
    settle(frame)
    stores = refuse_codex_creation(frame, monkeypatch)
    assert not frame.own_reply.IsShown()
    frame._create_codex_owned('/workspace', 'Refused', 'My first message',
                              source=SessionInfo('external', 'codex:source', 'Source', '/workspace', 'source', provider='codex')
                              if source else None, sandbox='workspace-write')
    assert pump(lambda: env["feedback"] and 'first message' in env["feedback"][-1])
    said = env["feedback"][-1]
    assert said.startswith('No Codex chat was started. Your first message is copied to the clipboard. '
                           "Codex reported this chat as read-only")
    assert said.endswith('No new turn was sent.')
    assert env["copied"][-1] == 'My first message'
    assert not stores


def test_refused_new_codex_chat_while_a_desktop_chat_is_open_copies_the_first_message(frame, env, monkeypatch):
    settle(frame)
    select(frame, "Quiet one")
    frame.on_open_session()
    wait_for_loaded(frame, env, "Quiet one")
    refuse_codex_creation(frame, monkeypatch)
    frame._create_codex_owned('/workspace', 'Refused', 'My first message', sandbox='workspace-write')
    assert pump(lambda: env["feedback"] and 'first message' in env["feedback"][-1])
    assert 'copied to the clipboard' in env["feedback"][-1]
    assert env["copied"][-1] == 'My first message'


def test_refused_new_codex_chat_puts_the_first_message_in_the_open_chat_and_names_it(frame, env, monkeypatch):
    settle(frame)
    select(frame, "Hub probe")
    frame.on_open_session()
    wait_for_loaded(frame, env, "Hub probe")
    assert frame._open.cli_session_id == 'own-1'
    assert frame.own_reply.IsShown()
    frame.reply_text.SetValue('Typed since')
    refuse_codex_creation(frame, monkeypatch)
    copied_before = list(env["copied"])
    frame._create_codex_owned('/workspace', 'Refused', 'My first message', sandbox='workspace-write')
    assert pump(lambda: env["feedback"] and 'first message' in env["feedback"][-1])
    assert env["feedback"][-1].startswith(
        'No Codex chat was started. Your first message is in the message box of Hub probe. ')
    assert frame.reply_text.GetValue() == 'My first message\n\nTyped since'
    assert env["copied"] == copied_before
    # It is that chat's draft now, so it survives opening another chat.
    select(frame, "Quiet one")
    frame.on_open_session()
    assert pump(lambda: frame._open.title == "Quiet one")
    select(frame, "Hub probe")
    frame.on_open_session()
    assert pump(lambda: frame._open.cli_session_id == 'own-1')
    assert frame.reply_text.GetValue() == 'My first message\n\nTyped since'


def test_refused_new_codex_chat_says_when_the_first_message_could_not_be_kept(frame, env, monkeypatch):
    settle(frame)
    refuse_codex_creation(frame, monkeypatch)
    monkeypatch.setattr(frame, '_copy_text', lambda text: False)
    frame._create_codex_owned('/workspace', 'Refused', 'My first message', sandbox='workspace-write')
    assert pump(lambda: env["feedback"] and 'first message' in env["feedback"][-1])
    assert env["feedback"][-1].startswith(
        "No Codex chat was started, and your first message couldn't be kept. Codex reported")


def test_saved_folder_editing_codex_chat_reopened_read_only_says_to_use_stop(frame, env, monkeypatch):
    # Reopening a saved folder-editing chat runs prepare, not New Session, so
    # the refusal there says how to try again (#257).
    from types import SimpleNamespace
    from thechatplace.providers.codex_rpc import CodexTurnRejected
    from thechatplace.ui_text import key_name
    settle(frame)
    info = SimpleNamespace(key='codex:own-x', cli_session_id='own-x')
    def refuse(action, record):
        raise CodexTurnRejected('sandbox_unavailable')
    monkeypatch.setattr(frame.sessions, 'owned_action', refuse)
    monkeypatch.setattr(frame.store, 'get', lambda *args, **kw: object())
    monkeypatch.setattr(frame, '_update_send_state', lambda: None)
    monkeypatch.setattr(frame, '_open', info)
    frame._codex_preparing[info.key] = 7
    frame._prepare_codex_owned(7)
    assert pump(lambda: env["feedback"] and 'read-only' in env["feedback"][-1])
    assert env["feedback"][-1].startswith("Codex reported this chat as read-only")
    assert env["feedback"][-1].endswith(f'No new turn was sent. Once that\'s fixed, use Stop ({key_name("Ctrl+Period")}) to open this chat again.')


def test_refused_new_codex_chat_without_a_message_says_only_why(frame, env, monkeypatch):
    settle(frame)

    def fail(*args, **options):
        raise RuntimeError('private detail')
    monkeypatch.setattr(frame.sessions, 'create_owned', fail)
    frame.reply_text.SetValue('')
    frame._create_codex_owned('/workspace', 'Refused', '')
    assert pump(lambda: env["feedback"] and 'Codex' in env["feedback"][-1])
    assert env["feedback"][-1] == 'Could not create this Codex chat. Check Codex sign-in and configuration.'
    assert frame.reply_text.GetValue() == ''


def test_codex_continue_note_names_source_uncertainty_and_runtime_policy(frame):
    from thechatplace.ui.dialogs import NewSessionDialog
    dialog = NewSessionDialog(frame, '', continue_from='Active Codex',
                              providers=('codex',), provider='codex', source_state='working')
    try:
        note = dialog.note.GetValue()
        assert 'may still be working in Codex' in note
        assert 'last saved point' in note and 'permissions selected here' in note
        assert 'Your saved always-allow commands still apply' in note
        assert "without asking and outside this folder's limits, including the network" in note
        assert dialog.codex_policy()['sandbox'] == 'read-only'
    finally:
        dialog.Destroy()


def test_codex_turn_status_key_reports_elapsed_and_current_command(frame, monkeypatch):
    from thechatplace.providers.codex import CodexProvider
    from thechatplace.providers.codex_runtime import CodexChatState
    from thechatplace.session_controller import SessionController
    from thechatplace.ui import codex_chats
    from types import SimpleNamespace
    settle(frame)
    connection = SimpleNamespace(close=lambda: None)
    frame.sessions = SessionController([CodexProvider(connection, runtime=SimpleNamespace(close=lambda: None))])
    frame._open = OwnSession('status-owned', 'Codex status', '/workspace', provider='codex').to_info()
    frame._codex_states[frame._open.key] = CodexChatState('status-owned', 'working', 'turn', 'inProgress',
        started_at=10, activity='Running command: git status')
    monkeypatch.setattr(codex_chats.time, 'monotonic', lambda: 75)
    said = []
    monkeypatch.setattr(frame, '_feedback', said.append)
    frame.on_turn_status()
    assert '1 minute 5 seconds' in said[-1] and 'git status' in said[-1]


@pytest.mark.parametrize('phase', ['working', 'waiting', 'sending'])
def test_codex_work_blocks_updates_and_quit_can_be_cancelled(frame, env, monkeypatch, phase):
    from types import SimpleNamespace
    from thechatplace.providers.codex_runtime import CodexChatState
    from thechatplace.updater import AVAILABLE, CheckResult
    from thechatplace.sessions import WORKING, NEEDS_YOU
    key = 'codex:synthetic'
    if phase == 'sending':
        frame._codex_send_pending[key] = 1
    else:
        frame._codex_states[key] = CodexChatState('synthetic', NEEDS_YOU if phase == 'waiting' else WORKING,
            outcome='inProgress', requests=(object(),) if phase == 'waiting' else (), queued=('synthetic text',))
    assert frame._active_owned_turn_count() == 1
    result = CheckResult(AVAILABLE, '0.1.0', '0.2.0')
    frame.updates = FakeUpdates(result)
    frame._on_update_result(result, manual=True)
    assert 'once the running turns finish' in env['spoken'][-1]
    frame._on_update_downloaded(result, True)
    assert 'apply' not in frame.updates.calls
    asked, vetoed = [], []
    monkeypatch.setattr(wx, 'MessageBox', lambda text, *a, **k: asked.append(text) or wx.NO)
    event = SimpleNamespace(CanVeto=lambda: True, Veto=lambda: vetoed.append(True))
    frame._on_close(event)
    assert vetoed == [True] and 'Work is running in 1 Chat Place session' in asked[0]
    assert not frame._closing
    frame._codex_send_pending.clear()
    frame._codex_states.clear()


def test_updates_warn_about_codex_drafts(frame):
    frame._drafts.clear()
    frame._codex_drafts['codex:synthetic'] = 'Synthetic unsent draft'
    assert frame._unsent_text()
    frame._codex_drafts.clear()
    assert not frame._unsent_text()


@pytest.mark.parametrize('provider', ['Claude', 'Codex', 'Ollama'])
def test_message_dialogs_use_equal_provider_labels(frame, monkeypatch, provider):
    from thechatplace.transcript import ASSISTANT, ChatMessage
    from thechatplace.ui.dialogs import MessageDialog
    dialog = MessageDialog(frame, provider, 'Synthetic text')
    try:
        assert dialog.GetTitle() == f'Message: {provider}'
        assert dialog.text.GetName() == provider
    finally:
        dialog.Destroy()
    shown = []
    monkeypatch.setattr(frame, '_show_page', lambda title, page, parent=None: shown.append((title, page)) or True)
    frame._show_formatted(ChatMessage(ASSISTANT, 'Synthetic text', assistant_name=provider))
    assert [title for title, _page in shown] == [f'Message: {provider}']
    # The page starts with who wrote it as heading 1 (#341).
    assert f'<body><h1>{provider}</h1>' in shown[0][1]


@pytest.mark.parametrize('source', ['terminal', 'editor', 'app_server'])
def test_external_codex_rename_and_desktop_shortcut_never_claim_claude_ownership(frame, env, monkeypatch, source):
    from thechatplace.sessions import SessionInfo
    info = SessionInfo(source, 'codex:synthetic', 'Synthetic Codex chat', '/synthetic',
                       'synthetic', provider='codex')
    monkeypatch.setattr(frame, '_selected_session', lambda: info)
    prompts = []
    class Rename:
        def __init__(self, parent, prompt, caption, title):
            prompts.append(prompt)
        def SetMaxLength(self, length):
            pass
        def ShowModal(self):
            return wx.ID_CANCEL
        def Destroy(self):
            pass
    monkeypatch.setattr(wx, 'TextEntryDialog', Rename)
    frame.on_rename()
    assert 'Codex keeps its own name' in prompts[0] and 'Claude' not in prompts[0]
    frame.rename_session(info, '')
    assert "Codex's name" in env['feedback'][-1]
    frame.on_open_in_claude()
    assert env['feedback'][-1] == "Open in Claude isn't available for Codex chats."


def test_active_work_counts_each_provider_and_each_codex_chat_once(frame):
    from thechatplace.providers.codex_runtime import CodexChatState
    from thechatplace.sessions import WORKING
    frame._runners['synthetic'] = object()
    frame._codex_states['codex:synthetic'] = CodexChatState('synthetic', WORKING, outcome='inProgress')
    frame._codex_send_pending['codex:synthetic'] = 1
    assert frame._active_owned_turn_count() == 2
    frame._runners.clear()
    frame._codex_states.clear()
    frame._codex_send_pending.clear()


def _synthetic_codex_models():
    from thechatplace.providers.codex_models import CodexModel
    return (CodexModel('synthetic-one', 'Synthetic one', ('low', 'future-effort'), 'low', True),
            CodexModel('synthetic-two', 'Synthetic two', ('high',), 'high', True))


def test_codex_model_picker_keeps_defaults_and_restores_provider_choices(frame):
    from thechatplace.ui.dialogs import NewSessionDialog
    dialog = NewSessionDialog(frame, '/', providers=('claude', 'codex'), provider='codex')
    try:
        dialog.message.SetValue('Synthetic prompt')
        dialog._set_codex_models(_synthetic_codex_models(), False)
        assert dialog.values()[-1] == '' and dialog.effort() == ''
        assert not dialog.effort_choice.IsEnabled()  # no effort detached from a model
        dialog.model.SetSelection(1)
        dialog._on_model()
        dialog.effort_choice.SetSelection(2)
        assert dialog.values()[-1] == 'synthetic-one' and dialog.effort() == 'future-effort'
        dialog.provider_choice.SetSelection(0)
        dialog._on_provider()
        dialog.model.SetSelection(2)
        dialog.provider_choice.SetSelection(1)
        dialog._on_provider()
        assert dialog.values()[-1] == 'synthetic-one' and dialog.effort() == 'future-effort'
        dialog.model.SetSelection(2)
        dialog._on_model()
        assert dialog.effort() == '' and list(dialog.effort_choice.GetStrings()) == ["Codex's default", 'High']
        dialog.provider_choice.SetSelection(0)
        dialog._on_provider()
        assert dialog.model.GetSelection() == 2
    finally:
        dialog.Destroy()


def test_codex_model_catalog_failure_and_late_callback_are_safe(frame):
    from thechatplace.ui.dialogs import NewSessionDialog
    callbacks = []
    dialog = NewSessionDialog(frame, '/', providers=('codex',), provider='codex', load_models=callbacks.append)
    assert pump(lambda: callbacks)
    callbacks[0](None, True)
    assert 'could not be loaded' in dialog.note.GetValue()
    assert not dialog.model.IsEnabled() and dialog.values()[-1] == ''
    dialog.Destroy()
    callbacks[0](_synthetic_codex_models(), False)  # cannot resurrect a cancelled native dialog


@pytest.mark.parametrize('sandbox', ['read-only', 'workspace-write'])
@pytest.mark.parametrize('reviewer', ['user', 'auto_review'])
def test_codex_create_and_fork_forward_selected_options_through_controller(frame, monkeypatch, sandbox, reviewer):
    from thechatplace.providers.codex import CodexProvider
    from thechatplace.providers.claude import ClaudeConversations
    from thechatplace.session_controller import SessionController
    from thechatplace.own_store import OwnSession
    from thechatplace.sessions import SessionInfo
    calls = []
    class Runtime:
        def create(self, cwd, title, **options):
            calls.append(('create', options))
            return OwnSession('synthetic', title, cwd, provider='codex')
        def fork(self, source, title, **options):
            calls.append(('fork', options))
            return OwnSession('synthetic-fork', title, source.cwd, provider='codex')
    frame.sessions = SessionController([ClaudeConversations(), CodexProvider(object(), runtime=Runtime())])
    monkeypatch.setattr(frame, '_codex_work', lambda action, done: action())
    source = SessionInfo('external', 'codex:source', 'Source', '/', 'source', provider='codex')
    policy = {'sandbox': sandbox, 'approval_policy': 'on-request', 'approvals_reviewer': reviewer}
    chat_options = {'instructions': None, 'extra_roots': ()}
    frame._create_codex_owned('/', 'Synthetic', '', model='synthetic-one', effort='future-effort', **policy)
    frame._create_codex_owned('/', 'Synthetic', '', source=source, model='synthetic-two', effort='high', **policy)
    assert calls == [('create', {'model': 'synthetic-one', 'effort': 'future-effort', **chat_options, **policy}),
                     ('fork', {'model': 'synthetic-two', 'effort': 'high', **chat_options, **policy})]


@pytest.mark.parametrize('continuing', [False, True])
def test_window_new_and_continue_pass_codex_model_effort_selection(frame, monkeypatch, continuing):
    from thechatplace.providers.codex import CodexProvider
    from thechatplace.providers.claude import ClaudeConversations
    from thechatplace.session_controller import SessionController
    from thechatplace.sessions import SessionInfo
    from thechatplace.ui import main_frame
    settle(frame)
    frame.sessions = SessionController([ClaudeConversations(), CodexProvider(object(), runtime=object())])
    source = SessionInfo('external', 'codex:source', 'Synthetic source', '/', 'source', provider='codex')
    monkeypatch.setattr(frame, '_selected_session', lambda: source)
    class Selection:
        def __init__(self, *args, **kwargs):
            assert callable(kwargs['load_models'])
            assert kwargs['feedback'] == frame._feedback
        def ShowModal(self):
            return wx.ID_OK
        def values(self):
            return '/', 'Synthetic', '', 'Synthetic prompt', 'synthetic-one'
        def provider(self):
            return 'codex'
        def effort(self):
            return 'future-effort'
        def Destroy(self):
            pass
    monkeypatch.setattr(main_frame, 'NewSessionDialog', Selection)
    calls = []
    monkeypatch.setattr(frame, '_create_codex_owned', lambda *args, **options: calls.append((args, options)))
    if continuing:
        frame.on_continue_here()
    else:
        frame.on_new_session()
    args, options = calls[0]
    assert args == ('/', 'Synthetic', 'Synthetic prompt')
    assert options['model'] == 'synthetic-one' and options['effort'] == 'future-effort'
    assert options.get('source') is (source if continuing else None)
    assert options['provider'] == 'codex'  # legacy selection has no billing(), so stays on subscription


def test_codex_catalog_availability_is_announced_without_moving_focus(frame, monkeypatch):
    from thechatplace.ui.dialogs import NewSessionDialog
    said, focused = [], []
    dialog = NewSessionDialog(frame, '/', providers=('claude', 'codex'), provider='codex', feedback=said.append)
    try:
        monkeypatch.setattr(dialog, 'IsShown', lambda: True)
        for control in (dialog.model, dialog.effort_choice, dialog.message, dialog.note):
            monkeypatch.setattr(control, 'SetFocus', lambda: focused.append(True))
        dialog._set_codex_models(_synthetic_codex_models(), False)
        assert said == ['Codex model choices are available.'] and not focused
        dialog.provider_choice.SetSelection(0)
        dialog._on_provider()
        dialog.model.SetSelection(2)
        dialog._set_codex_models(None, True)
        assert dialog.model.GetSelection() == 2 and len(said) == 1 and not focused
    finally:
        dialog.Destroy()


def test_store_validation_failure_is_reported_without_escaping_event_handler(frame, env):
    def invalid():
        raise ValueError('synthetic duplicate session identity')
    assert frame._store_write(invalid) is False
    assert any('synthetic duplicate session identity' in line for line in env['spoken'])


@pytest.mark.parametrize('provider', ['codex', 'muse'])  # Muse Code too (#701)
def test_codex_usage_reads_on_worker_and_uses_existing_dialog(frame, monkeypatch, provider):
    from types import SimpleNamespace
    from thechatplace.ui import main_frame
    info = dataclasses.replace(frame._snapshot.sessions[0], provider=provider)
    frame._open = info
    monkeypatch.setattr(frame, '_require_capability', lambda *args: True)
    threads, shown = [], []
    def read(session):
        threads.append(threading.current_thread())
        assert session is info
        return ['Codex account usage', '5-hour limit: 25% used, 75% remaining.']
    monkeypatch.setattr(frame.sessions, 'usage_lines', read)
    monkeypatch.setattr(main_frame, 'UsageDialog', lambda parent, lines, copy:
                        SimpleNamespace(lines=lines))
    monkeypatch.setattr(frame, '_modal', lambda dialog: shown.append(dialog.lines))
    frame.on_usage()
    assert pump(lambda: shown)
    assert threads[0] is not threading.main_thread()
    assert '75% remaining' in shown[0][1]


def test_reading_a_providers_usage_is_said_and_a_second_press_is_answered(frame, monkeypatch):
    """Copilot's report starts Copilot CLI, so there's a wait to say something about."""
    frame._open = dataclasses.replace(frame._snapshot.sessions[0], provider='copilot')
    monkeypatch.setattr(frame, '_require_capability', lambda *args: True)
    callbacks, said, status = [], [], []
    monkeypatch.setattr(frame, '_codex_work', lambda action, done: callbacks.append(done))
    monkeypatch.setattr(frame, '_feedback', said.append)
    monkeypatch.setattr(frame, '_status', status.append)
    frame.on_usage()
    assert status == ['Reading Copilot usage.'] and not said
    frame.on_usage()
    assert said == ['Still reading Copilot usage.'] and len(callbacks) == 1
    frame._open = frame._snapshot.sessions[1]
    callbacks[0](['Stale usage'], False)
    assert not frame._codex_usage_busy


def test_codex_usage_does_not_open_over_a_different_chat(frame, monkeypatch):
    frame._open = dataclasses.replace(frame._snapshot.sessions[0], provider='codex')
    monkeypatch.setattr(frame, '_require_capability', lambda *args: True)
    callbacks = []
    monkeypatch.setattr(frame, '_codex_work', lambda action, done: callbacks.append(done))
    monkeypatch.setattr(frame, '_modal', lambda *_: pytest.fail('Stale usage dialog'))
    frame.on_usage()
    frame.on_usage()
    assert len(callbacks) == 1
    frame._open = frame._snapshot.sessions[1]
    callbacks[0](['Stale usage'], False)
    assert not frame._codex_usage_busy


def test_unknown_provider_export_does_not_reach_claude_paths(frame, monkeypatch):
    info = dataclasses.replace(frame._snapshot.sessions[0], provider='missing')
    monkeypatch.setattr(type(info), 'transcript_path', lambda *_: pytest.fail('Foreign path lookup'))
    assert frame._export_source(info) == (None, None)


def test_codex_new_permissions_default_and_provider_switch_preserve_selection(frame):
    from thechatplace.ui.dialogs import NewSessionDialog
    dialog = NewSessionDialog(frame, '/', providers=('claude', 'codex'), provider='codex')
    try:
        assert dialog.mode.IsEnabled()
        assert dialog.codex_policy() == {'sandbox': 'workspace-write', 'approval_policy': 'on-request'}
        dialog.mode.SetSelection(0)
        dialog._set_codex_models(_synthetic_codex_models(), False)
        assert dialog.codex_policy()['sandbox'] == 'read-only'
        dialog.provider_choice.SetSelection(0)
        dialog._on_provider()
        dialog.provider_choice.SetSelection(1)
        dialog._on_provider()
        assert dialog.codex_policy()['sandbox'] == 'read-only'
    finally:
        dialog.Destroy()


def test_codex_automatic_review_choices_are_opt_in_and_survive_provider_switch(frame):
    from thechatplace.ui.dialogs import NewSessionDialog
    dialog = NewSessionDialog(frame, '/', providers=('claude', 'codex'), provider='codex')
    try:
        assert dialog.codex_policy().get('approvals_reviewer', 'user') == 'user'
        dialog.mode.SetSelection(3)
        assert dialog.codex_policy() == {'sandbox': 'workspace-write', 'approval_policy': 'on-request',
                                         'approvals_reviewer': 'auto_review'}
        dialog.provider_choice.SetSelection(0)
        dialog._on_provider()
        dialog.provider_choice.SetSelection(1)
        dialog._on_provider()
        assert dialog.codex_policy()['approvals_reviewer'] == 'auto_review'
        assert 'can deny requests' in dialog.note.GetValue()
        dialog.mode.SetSelection(2)
        assert dialog.codex_policy()['sandbox'] == 'read-only'
    finally:
        dialog.Destroy()


@pytest.mark.parametrize('failed_save', [False, True])
def test_codex_permission_command_saves_then_confirms_or_restores_old_grant(frame, tmp_path, monkeypatch, failed_save):
    from test_codex_runtime import policy_runtime
    from thechatplace.providers.codex import CodexProvider
    from thechatplace.providers.claude import ClaudeConversations
    from thechatplace.session_controller import SessionController
    service, connection, record = policy_runtime(tmp_path)
    frame.store.add(record)
    frame.sessions = SessionController([ClaudeConversations(), CodexProvider(connection, runtime=service)])
    info = record.to_info()
    monkeypatch.setattr(frame, '_selected_session', lambda: info)
    monkeypatch.setattr(frame, '_change_setting', lambda *args: ('workspace-write', 'on-request'))
    monkeypatch.setattr(frame, 'refresh_sessions', lambda *args, **kwargs: None)
    if failed_save:
        monkeypatch.setattr(frame.store, 'save', lambda: (_ for _ in ()).throw(OSError('synthetic failed save')))
    try:
        frame.on_change_permission_mode()
        assert pump(lambda: not frame._codex_policy_pending)
        if failed_save:
            assert record.provider_options['sandbox'] == 'read-only'
            assert not service.ready(record)
            restored = service.reopen(record)
            assert restored.provider_options['sandbox'] == 'read-only'
        else:
            assert record.provider_options['sandbox'] == 'workspace-write'
            assert service.ready(record)
            assert frame.store.get(record.cli_session_id, 'codex').provider_options['workspace_root'] == str(tmp_path.resolve())
    finally:
        service.close()


def test_answer_targets_waiting_claude_chat_while_reading_codex(frame, monkeypatch):
    settle(frame)
    owned = next(info for info in frame._snapshot.sessions if info.is_own)
    frame._open = dataclasses.replace(owned, provider='codex', key='codex:' + owned.cli_session_id)
    request = _request()
    frame._pending[owned.cli_session_id] = [request]
    asked, answered = [], []
    def ask(title, actual_request, record):
        asked.append((actual_request, record.provider))
        return {}, 'Answered', {}
    monkeypatch.setattr(frame, '_ask', ask)
    monkeypatch.setattr(frame, '_apply_answer', lambda native_id, *args: answered.append(native_id))
    frame.on_answer()
    assert asked == [(request, 'claude')] and answered == [owned.cli_session_id]
    frame._pending.clear()


def test_codex_pending_refresh_preserves_completion_without_blocking_history_read(frame, monkeypatch):
    from thechatplace.sessions import SessionInfo, WORKING, IDLE
    settle(frame)
    codex = SessionInfo("external", "codex:pending", "Pending fixture", "", "pending",
                        provider="codex", state=WORKING)
    snapshots = [hub.Snapshot(sessions=[codex], stale_providers={"codex"},
                             pending_providers={"codex"}),
                 hub.Snapshot(sessions=[dataclasses.replace(codex, state=IDLE)])]
    frame._previous_states = {codex.key: WORKING}
    frame._first_snapshot = False
    frame._open = codex
    frame.speech.announce_all_sessions = True
    notices, reads = [], []
    monkeypatch.setattr(frame.sessions, "collect", lambda *a, **kw: snapshots.pop(0))
    monkeypatch.setattr(frame.sessions, "last_reply", lambda info: reads.append(info.key))
    monkeypatch.setattr(frame, "_notify", lambda *a, **kw: notices.append(a))
    monkeypatch.setattr(frame, "_refresh_chat", lambda: None)
    frame.refresh_sessions()
    assert pump(lambda: not frame._snapshot_busy)
    assert frame._previous_states == {codex.key: WORKING}
    assert not notices
    frame.refresh_sessions()
    assert pump(lambda: not frame._snapshot_busy)
    assert frame._previous_states == {codex.key: IDLE}
    assert any("finished" in notice[1] for notice in notices)
    assert not reads


@pytest.mark.parametrize("provider", ["codex", "ollama"])
def test_foreign_prompt_refusal_names_its_provider(frame, provider):
    settle(frame)
    info = frame._snapshot.sessions[0]
    frame._open = dataclasses.replace(info, provider=provider)
    assert frame._prompt_refused() == f"This chat is read-only here. Reply in {provider.capitalize()}."



@pytest.mark.parametrize("provider", ["codex", "ollama"])
def test_foreign_rename_names_provider_in_dialog_and_feedback(frame, monkeypatch, env, provider):
    from thechatplace.ui import main_frame
    settle(frame)
    info = dataclasses.replace(frame._snapshot.sessions[0], provider=provider,
                               key=f"{provider}:synthetic", source="external")
    prompts = []
    class Entry:
        def __init__(self, parent, prompt, title, value): prompts.append(prompt)
        def SetMaxLength(self, size): pass
        def ShowModal(self): return wx.ID_CANCEL
        def Destroy(self): pass
    monkeypatch.setattr(main_frame.wx, "TextEntryDialog", Entry)
    monkeypatch.setattr(frame, "_selected_session", lambda: info)
    frame.on_rename()
    assert f"{provider.capitalize()} keeps its own name" in prompts[0]
    assert "Claude desktop" not in prompts[0]
    frame.rename_session(info, "")
    assert f"{provider.capitalize()}'s name" in env["feedback"][-1]



def test_owned_codex_background_reply_is_not_reannounced_by_discovery(frame, monkeypatch):
    from thechatplace.providers.codex_runtime import CodexChatState
    from thechatplace.own_store import OwnSession
    settle(frame)
    record = OwnSession('codex-background', 'Codex background', '/workspace', provider='codex')
    frame.store.add(record)
    info = record.to_info()
    frame._previous_states = {info.key: 'working'}
    frame._first_snapshot = False
    frame.speech.announce_all_sessions = True
    spoken, notices = [], []
    monkeypatch.setattr(frame, '_say', lambda text, **kw: spoken.append((text, kw)))
    monkeypatch.setattr(frame, '_notify', lambda *a, **kw: notices.append((a, kw)))
    monkeypatch.setattr(frame, 'refresh_sessions', lambda *a, **kw: None)
    monkeypatch.setattr(frame, '_check_codex_usage', lambda info: None)
    frame._on_codex_update(CodexChatState(record.cli_session_id, 'idle', 'turn', 'completed',
                                        replies=(('reply', 'A complete reply'),)))
    frame._apply_snapshot(hub.Snapshot(sessions=[info]), [info], {}, False)
    assert len(spoken) == 1 and spoken[0][1] == {'interrupt': False}
    assert 'A complete reply' in spoken[0][0]
    assert len(notices) == 1


def test_codex_permission_picker_wraps_long_names_without_breaking_new_session_note(frame):
    from thechatplace.ui.dialogs import codex_permission_prompt
    from thechatplace.ui.sizes import dip_width, screen_area
    from thechatplace.ui_text import CODEX_SAVED_RULES_NOTE
    text = codex_permission_prompt(frame, 'Synthetic long title ' * 8,
                                   '/synthetic/' + 'long-project-folder/' * 15)
    dc = wx.ClientDC(frame)
    dc.SetFont(wx.SystemSettings.GetFont(wx.SYS_DEFAULT_GUI_FONT))
    width = min(dip_width(frame, 560), screen_area(frame).width - dip_width(frame, 80))
    assert all(dc.GetTextExtent(line).width <= width + 1 for line in text.splitlines())
    assert '\n' not in CODEX_SAVED_RULES_NOTE


@windows_layout  # sizes measured against Windows' own controls
def test_new_codex_session_keeps_four_lines_of_first_message_on_a_short_screen(
        frame, tmp_path, monkeypatch):
    """At 175% New Session is as tall as the screen allows, and Codex's whole
    permissions note left First message one line (#368)."""
    from thechatplace.ui import dialogs
    dialog = dialogs.NewSessionDialog(frame, str(tmp_path), providers=("claude", "codex"),
                                      provider="codex")
    try:
        dialog.SetClientSize(dialog.GetClientSize().width, 900)
        dialog._fit_note()
        whole = dialog.note.GetMinSize().height
        needed = dialog.GetSizer().GetMinSize().height
        char = dialog.note.GetCharHeight()
        padding = dialogs.dip_width(dialog, 12)  # the box's own, as _fit_note has it
        width = dialog.GetClientSize().width

        def fit_at(client_height, spare):
            """Fit the note in a dialog this tall, on a screen with this much
            room below it."""
            dialog.SetClientSize(width, client_height)
            monkeypatch.setattr(dialogs, "screen_area", lambda window: wx.Rect(
                0, 0, 1920, dialog.GetSize().height + dialogs.SCREEN_MARGIN + spare))
            dialog._fit_note()

        def buttons_in_view():
            return dialog.start_btn.GetRect().GetBottom() <= dialog.GetClientSize().height

        # Room on the screen: the dialog grows by what it lacks, whole note shown.
        fit_at(needed - 30, spare=200)
        assert dialog.GetClientSize().height == needed
        assert dialog.note.GetMinSize().height == whole and buttons_in_view()

        # No room: the note gives up whole lines, at least the 30, and scrolls.
        fit_at(needed - 30, spare=0)
        note = dialog.note.GetMinSize().height
        assert note <= whole - 30 and (note - padding) % char == 0 and note >= 3 * char
        assert dialog.message.GetSize().height >= 4 * dialog.message.GetCharHeight()
        assert buttons_in_view()

        # Already open (a provider change): no growing, the note gives way.
        monkeypatch.setattr(dialog, "IsShown", lambda: True)
        fit_at(needed - 30, spare=200)
        assert dialog.GetClientSize().height == needed - 30
        assert dialog.note.GetMinSize().height == note

        # Too short even for three lines of note: First message gives way
        # down to one line, and Start and Cancel stay in the window.
        fit_at(needed - (whole - 3 * char - padding) - 40, spare=0)
        assert dialog.note.GetMinSize().height == 3 * char + padding
        assert dialog.message.GetCharHeight() <= dialog.message.GetSize().height
        assert dialog.message.GetSize().height < 4 * dialog.message.GetCharHeight()
        assert buttons_in_view()

        # With room to spare, the whole note shows again.
        fit_at(900, spare=0)
        assert dialog.note.GetMinSize().height == whole
    finally:
        dialog.Destroy()


def test_codex_properties_open_before_rule_check_and_show_refusal(frame, monkeypatch):
    import threading
    from thechatplace.own_store import OwnSession
    from thechatplace.providers.codex_rpc import CodexTurnRejected
    entered, release = threading.Event(), threading.Event()
    def check(provider, folder):
        entered.set()
        assert release.wait(5)
        error = CodexTurnRejected('project_rules')
        error.rules_folder = '/synthetic/project/.codex/rules'
        raise error
    monkeypatch.setattr(frame.sessions, 'saved_rule_count', check)
    def modal(dialog):
        assert any('checking...' in row for row in dialog._lines)
        assert entered.wait(2)  # The dialog already exists while the count is blocked.
        release.set()
        assert pump(lambda: any('saved command rules' in row for row in dialog._lines))
        assert any('/synthetic/project/.codex/rules' in row for row in dialog._lines)
        assert not any('not checked' in row for row in dialog._lines)
        dialog.Destroy()
    monkeypatch.setattr(frame, '_modal', modal)
    info = OwnSession('synthetic-rule-properties', 'Synthetic', '/synthetic', provider='codex').to_info()
    try:
        frame._session_properties_read(info, None, '', 0, '', None)
    finally:
        release.set()


def test_closed_codex_properties_ignore_late_rule_result(frame, monkeypatch):
    callbacks = []
    monkeypatch.setattr(frame, '_load_codex_rules', lambda folder, done: callbacks.append(done))
    monkeypatch.setattr(frame, '_modal', lambda dialog: dialog.Destroy())
    from thechatplace.own_store import OwnSession
    info = OwnSession('synthetic-closed-properties', 'Synthetic', '/synthetic', provider='codex').to_info()
    frame._session_properties_read(info, None, '', 0, '', None)
    assert len(callbacks) == 1
    callbacks[0](4, False)  # No deleted native control is touched.

def test_permission_hint_translates_only_authored_keys(frame, env):
    frame._runners['own-1'] = FakeRunner([], '', '', None)
    request = _request(tool_input={'command': 'echo Ctrl+N'})
    frame._on_turn_event({'id': 'own-1'}, 'Title Ctrl+N',
                         TurnEvent('permission', text=request.summary(), request=request))
    spoken = env['spoken'][-1]
    assert 'Title Ctrl+N' in spoken and 'echo Ctrl+N' in spoken
    assert key_name('Ctrl+Shift+A') + ' answers.' in spoken

@pytest.mark.parametrize('stream_order', ['before', 'after', 'none'])
@pytest.mark.parametrize('activity', [False, True])
def test_compaction_is_visible_and_spoken_once_with_or_without_stream(frame, env, stream_order, activity):
    from records import compact_boundary, command_stdout, lines
    from thechatplace.transcript import COMPACTION, COMMAND_OUTPUT
    path = add_transcript(env, r'C:\G\Scratch', 'own-1', [user_text('Start here')])
    select(frame, 'Hub probe')
    frame.on_open_session()
    assert pump(lambda: frame._chat_loaded and frame._reader is not None)
    frame._show_activity = activity
    frame._runners['own-1'] = FakeRunner([], '', '', None)
    env['spoken'].clear()
    event = TurnEvent('compacted', text='Conversation compacted (you asked), from 968,000 to 9,000 tokens.',
                      data={'post_tokens': 9000})
    if stream_order == 'before':
        frame._on_turn_event({'id': 'own-1'}, 'Hub probe', event)
    path.write_text('\n'.join(lines(compact_boundary(), command_stdout('Compacted'))) + '\n')
    frame._refresh_chat()
    assert pump(lambda: any(m.kind == COMPACTION for m in frame._chat_messages))
    if stream_order == 'after':
        frame._on_turn_event({'id': 'own-1'}, 'Hub probe', event)
    frame._on_turn_event({'id': 'own-1'}, 'Hub probe', TurnEvent('finished'))
    assert [m.kind for m in frame._visible_messages()] == [COMPACTION, COMMAND_OUTPUT]
    notices = [s for s in env['spoken'] + env['feedback'] if 'Conversation compacted' in s]
    assert len(notices) == 1 and '968,000 to 9,000 tokens' in notices[0]
    assert frame._context(frame._open)[0] == 9000


def test_later_compact_stdout_does_not_repeat_the_boundary_announcement(frame, env):
    from records import compact_boundary, command_stdout, lines
    from thechatplace.transcript import COMPACTION, COMMAND_OUTPUT
    path = add_transcript(env, r'C:\G\Scratch', 'own-1', [user_text('Start here')])
    select(frame, 'Hub probe')
    frame.on_open_session()
    assert pump(lambda: frame._chat_loaded and frame._reader is not None)
    frame._runners['own-1'] = FakeRunner([], '', '', None)
    path.write_text(lines(compact_boundary())[0] + '\n')
    frame._refresh_chat()
    assert pump(lambda: any(m.kind == COMPACTION for m in frame._chat_messages))
    before = len(env['feedback'])
    with path.open('a') as output:
        output.write(lines(command_stdout('Compacted'))[0] + '\n')
    frame._refresh_chat()
    assert pump(lambda: any(m.kind == COMMAND_OUTPUT for m in frame._chat_messages))
    assert not any('Compacted' in s for s in env['feedback'][before:])


def test_compaction_refresh_requested_during_old_read_is_retried(frame, env, monkeypatch):
    import threading
    from records import compact_boundary, command_stdout, lines
    from thechatplace.transcript import COMPACTION
    path = add_transcript(env, r'C:\G\Scratch', 'own-1', [user_text('Start here')])
    select(frame, 'Hub probe')
    frame.on_open_session()
    assert pump(lambda: frame._chat_loaded and frame._reader is not None and not frame._reader_busy)
    entered, release = threading.Event(), threading.Event()
    original = frame._reader.refresh
    first = [True]
    def old_snapshot():
        if first[0]:
            first[0] = False
            entered.set()
            assert release.wait(5)
            return False
        return original()
    monkeypatch.setattr(frame._reader, 'refresh', old_snapshot)
    try:
        frame._refresh_chat()
        assert entered.wait(2)
        path.write_text('\n'.join(lines(compact_boundary(), command_stdout('Compacted'))) + '\n')
        frame._refresh_chat()  # Must survive the first worker's busy reservation.
        release.set()
        assert pump(lambda: any(m.kind == COMPACTION for m in frame._chat_messages))
    finally:
        release.set()


def test_queued_chat_refresh_does_not_restart_work_while_closing(frame, monkeypatch):
    def unexpected(*args, **kwargs):
        raise AssertionError('A queued refresh tried to submit after closing')
    monkeypatch.setattr(frame._pool, 'submit', unexpected)
    frame._closing = True
    try:
        frame._refresh_chat()
    finally:
        frame._closing = False


@pytest.mark.parametrize('order', ['result-first', 'reader-first'])
@pytest.mark.parametrize('level', ['full', 'summary', 'silent'])
def test_command_output_and_matching_result_speak_once_with_a_bounded_summary(frame, env, order, level):
    from records import command_stdout, lines
    from thechatplace.transcript import COMMAND_OUTPUT
    path = add_transcript(env, r'C:\G\Scratch', 'own-1', [user_text('Start here')])
    select(frame, 'Hub probe')
    frame.on_open_session()
    assert pump(lambda: frame._chat_loaded and frame._reader is not None and not frame._reader_busy)
    frame.speech.announce = level
    frame._runners['own-1'] = FakeRunner([], '', '/cost', None)
    env['spoken'].clear(); env['feedback'].clear()
    output = '\x1b[1mCost report is ready.\x1b[0m ' + 'x' * 100000
    if order == 'result-first':
        frame._on_turn_event({'id': 'own-1'}, 'Hub probe', TurnEvent('finished', text=output))
    path.write_text(lines(command_stdout(output))[0] + '\n')
    frame._refresh_chat()
    assert pump(lambda: any(m.kind == COMMAND_OUTPUT for m in frame._chat_messages))
    if order == 'reader-first':
        frame._on_turn_event({'id': 'own-1'}, 'Hub probe', TurnEvent('finished', text=output))
    notices = [text for text in env['spoken'] + env['feedback'] if 'Cost report' in text]
    assert len(notices) == (0 if level == 'silent' else 1)
    assert all(len(text) < 300 and '\x1b' not in text for text in notices)


@pytest.mark.parametrize('order', [('stream', 'reader'), ('reader', 'stream')])
@pytest.mark.parametrize('same_key', [False, True])
def test_compaction_pairs_unmatched_sources_with_any_uuid_and_no_stale_credit(frame, env, order, same_key):
    env['feedback'].clear()
    for number in (1, 2):
        for source in order:
            key = f'boundary-{number}' if same_key else f'{source}-{number}'
            frame._announce_compaction('own-1', 'Hub probe', 'Conversation compacted.', source, key)
    assert sum('Conversation compacted.' in text for text in env['feedback']) == 2


def test_command_stderr_is_visible_and_a_failed_compact_result_does_not_claim_success(frame, env):
    from records import lines
    from thechatplace.transcript import COMMAND_ERROR
    path = add_transcript(env, r'C:\G\Scratch', 'own-1', [user_text('Start here')])
    select(frame, 'Hub probe')
    frame.on_open_session()
    assert pump(lambda: frame._chat_loaded and frame._reader is not None and not frame._reader_busy)
    frame._runners['own-1'] = FakeRunner([], '', '/compact', None)
    env['feedback'].clear()
    output = 'Compacted failed: synthetic error.'
    path.write_text(lines(user_text('<local-command-stderr>' + output + '</local-command-stderr>'))[0] + '\n')
    frame._refresh_chat()
    assert pump(lambda: any(m.kind == COMMAND_ERROR for m in frame._visible_messages()))
    frame._on_turn_event({'id': 'own-1'}, 'Hub probe', TurnEvent('finished', text=output, is_error=True))
    assert not any('Conversation compacted' in text for text in env['feedback'])


def test_read_only_command_rows_repeat_even_without_an_owned_sdk_turn(frame, env):
    env['feedback'].clear()
    for _ in range(2):
        frame._announce_command_output('foreign-command', 'Read-only chat', 'Command output.', deduplicate=False)
    assert sum('Command output.' in text for text in env['feedback']) == 2


# -- Tools, Lists (#279) -----------------------------------------------------------------------


def _lists_for_test(frame):
    from thechatplace import lists
    from thechatplace.ui.dialogs import ListsDialog
    built = []

    def build(tab, scope):
        built.append((tab, scope))
        return [lists.ListItem(row=f"{tab} one", detail=f"{tab} detail", copy_text=tab,
                               copy_what=f"the {tab}")]
    dialog = ListsDialog(frame, "Synthetic", build, lambda text: True, lambda text: None,
                         category=lists.LINKS, scope=lists.SCOPE_CHAT)
    focused = []
    for page in dialog.pages:
        page.list.SetFocus = lambda page=page: focused.append(page.category)
    return dialog, built, focused


def _tab_key(dialog, code, control=True, shift=False, command=False):
    """A key in the Lists dialog: ``control`` is the Control key (Ctrl on
    Windows), ``command`` wx's ControlDown (Command on a Mac, Ctrl elsewhere)."""
    event = wx.KeyEvent(wx.wxEVT_CHAR_HOOK)
    event.SetKeyCode(code)
    event.SetRawControlDown(control)
    event.SetControlDown(command)
    event.SetShiftDown(shift)
    dialog._on_char_hook(event)


def test_lists_kinds_are_a_list_with_counts_and_every_kind_is_built(frame):
    dialog, built, _focused = _lists_for_test(frame)
    try:
        assert dialog.category == "links"
        assert sorted(b[0] for b in built) == sorted(["code", "links", "files", "commands",
                                                      "decisions", "tasks", "subagents", "approvals"])
        assert list(dialog.kinds.GetStrings()) == ["Code Blocks (1)", "Links (1)",
                                                   "Changed Files (1)", "Commands (1)",
                                                   "Decisions (1)", "Tasks (1)",
                                                   "Subagents (1)", "Auto Approvals (1)"]
        assert dialog.kinds.GetSelection() == 1
        # Arrowing the Kinds list shows that kind below it.
        dialog.kinds.SetSelection(3)
        dialog.kinds.ProcessEvent(wx.CommandEvent(wx.wxEVT_LISTBOX, dialog.kinds.GetId()))
        assert dialog.category == "commands" and dialog.book.GetSelection() == 3
    finally:
        dialog.Destroy()


def _lists_with_two_of_each(frame):
    from thechatplace import lists
    from thechatplace.ui.dialogs import ListsDialog
    said = []

    def build(tab, scope):
        return [lists.ListItem(row=f"{tab} {name}", detail=f"{tab} {name} detail", copy_text=tab,
                               copy_what=f"the {tab}") for name in ("alpha", "beta")]
    return ListsDialog(frame, "Synthetic", build, lambda text: True, said.append,
                       category=lists.CODE, scope=lists.SCOPE_CHAT), said


def _after_the_pause(page):
    """The wait after the last letter is over (dialogs.NO_MATCH_SAY_MS)."""
    timer = page._no_match_timer
    assert timer is not None and timer.IsRunning()
    timer.Stop()
    timer.Notify()


def test_lists_says_once_when_the_filter_finds_nothing(frame):
    """0.6.7 bld12's acceptance test: a filter word that matched nothing
    changed the list to "No code blocks match.", but nothing was said while
    you typed. Said once after a pause in the typing, not again while the
    list stays empty, and nothing when matches come back."""
    dialog, said = _lists_with_two_of_each(frame)
    try:
        page = dialog.current()
        page.filter.SetValue("alp")
        assert list(page.list.GetStrings()) == ["code alpha"]
        assert page._no_match_timer is None and said == []
        page.filter.SetValue("alpz")
        # The list and its label are what they were before this change.
        assert list(page.list.GetStrings()) == ["No code blocks match."]
        assert page.list_label.GetLabel() == "&List: Code Blocks (0 of 2):"
        assert said == []  # not over the letter just typed
        first = page._no_match_timer
        page.filter.SetValue("alpzz")  # still typing: the pause starts again
        assert not first.IsRunning() and page._no_match_timer is not first
        _after_the_pause(page)
        assert said == ["No code blocks match."]
        page.filter.SetValue("alpzzz")  # still nothing: not said again
        page.filter.SetValue("alpzzzz")
        assert page._no_match_timer is None and said == ["No code blocks match."]
        page.filter.SetValue("alp")  # matches again: nothing said
        assert said == ["No code blocks match."]
        page.filter.SetValue("alpq")  # and none again: said again, once
        _after_the_pause(page)
        assert said == ["No code blocks match."] * 2
    finally:
        dialog.Destroy()


def test_lists_says_nothing_if_matches_come_back_before_the_pause_ends(frame):
    dialog, said = _lists_with_two_of_each(frame)
    try:
        page = dialog.current()
        page.filter.SetValue("q")
        waiting = page._no_match_timer
        assert waiting.IsRunning()
        page.filter.SetValue("")  # a slip, taken back at once
        assert not waiting.IsRunning() and page._no_match_timer is None
        waiting.Notify()  # even if it had already been on its way
        assert said == []
    finally:
        dialog.Destroy()


def test_lists_says_it_for_every_kind_in_that_kinds_words(frame):
    from thechatplace import lists
    dialog, said = _lists_with_two_of_each(frame)
    try:
        for index, page in enumerate(dialog.pages):
            dialog._show_kind(index)
            page.filter.SetValue("zzzz")
            _after_the_pause(page)
            assert said[-1] == f"No {lists.NOUNS[page.category]} match."
            assert said[-1] == page.list.GetString(0)  # the list's own line
        assert len(said) == len(lists.CATEGORY_IDS) == len(set(said))
    finally:
        dialog.Destroy()


def test_lists_says_nothing_for_a_kind_you_left_or_one_with_nothing_in_it(frame):
    from thechatplace import lists
    from thechatplace.ui.dialogs import ListsDialog
    dialog, said = _lists_with_two_of_each(frame)
    try:
        page = dialog.current()
        page.filter.SetValue("zzzz")
        dialog._show_kind(1)  # on to Links before the pause ended
        _after_the_pause(page)
        assert said == []
    finally:
        dialog.Destroy()
    empty = ListsDialog(frame, "Synthetic", lambda tab, scope: [], lambda text: True, said.append,
                        category=lists.CODE, scope=lists.SCOPE_CHAT)
    try:
        page = empty.current()
        page.filter.SetValue("zzzz")
        # Its line says there are none in this chat, which isn't news.
        assert list(page.list.GetStrings()) == ["No code blocks in this chat."]
        assert page._no_match_timer is None and said == []
    finally:
        empty.Destroy()


def test_lists_closed_before_the_pause_ends_says_nothing(frame):
    dialog, said = _lists_with_two_of_each(frame)
    page = dialog.current()
    page.filter.SetValue("zzzz")
    waiting = page._no_match_timer
    assert waiting.IsRunning()
    dialog.Destroy()
    assert not waiting.IsRunning() and page._no_match_timer is None
    pump(lambda: True)
    assert said == []


def test_lists_keys_change_kind_and_stay_on_the_list(frame):
    dialog, _built, focused = _lists_for_test(frame)
    dialog.platform = "win32"
    try:
        _tab_key(dialog, wx.WXK_TAB, command=True)  # Ctrl+Tab
        assert dialog.category == "files" and focused[-1] == "files"
        _tab_key(dialog, wx.WXK_TAB, command=True, shift=True)
        _tab_key(dialog, wx.WXK_TAB, command=True, shift=True)
        assert dialog.category == "code"
        _tab_key(dialog, wx.WXK_TAB, command=True, shift=True)  # wraps to the last
        assert dialog.category == "approvals"
        _tab_key(dialog, wx.WXK_PAGEDOWN, control=False, command=True)  # Ctrl+Page Down
        assert dialog.category == "code"
        # A Mac's Cmd+Shift+] and Cmd+Shift+[ (the key may come shifted).
        _tab_key(dialog, ord("}"), control=False, command=True, shift=True)
        assert dialog.category == "links"
        _tab_key(dialog, ord("["), control=False, command=True, shift=True)
        assert dialog.category == "code"
        # Ctrl+1 to Ctrl+8 go straight to a kind on Windows.
        _tab_key(dialog, ord("4"), control=False, command=True)
        assert dialog.category == "commands" and focused[-1] == "commands"
        assert dialog.kinds.GetSelection() == 3
        _tab_key(dialog, ord("6"), control=False, command=True)
        assert dialog.category == "tasks" and focused[-1] == "tasks"
        _tab_key(dialog, ord("7"), control=False, command=True)
        assert dialog.category == "subagents" and focused[-1] == "subagents"
        _tab_key(dialog, ord("8"), control=False, command=True)  # last, #564
        assert dialog.category == "approvals" and focused[-1] == "approvals"
        _tab_key(dialog, ord("4"), control=False, command=True)
        # A plain digit is just typing.
        _tab_key(dialog, ord("2"), control=False)
        assert dialog.category == "commands"
    finally:
        dialog.Destroy()


def test_lists_leave_control_tab_to_macos(frame):
    """On a Mac, Control+Tab is the system's own "next group of controls"
    key, which a list takes before the dialog sees it; it's left to macOS
    everywhere rather than working only sometimes (#280). Cmd+Shift+] and
    [ switch kinds instead."""
    dialog, _built, _focused = _lists_for_test(frame)
    dialog.platform = "darwin"
    try:
        for command in (False, True):  # the Control key, or Command
            _tab_key(dialog, wx.WXK_TAB, control=True, command=command)
            assert dialog.category == "links"
        _tab_key(dialog, ord("]"), control=False, command=True, shift=True)
        assert dialog.category == "files"
        # Cmd+1 to Cmd+3 are the main window's keys, which the menu bar takes
        # first on a Mac, so no digits switch kinds there (#282).
        _tab_key(dialog, ord("1"), control=False, command=True)
        assert dialog.category == "files"
    finally:
        dialog.Destroy()


def test_lists_altgr_and_other_digits_are_typing(frame):
    """AltGr arrives as Ctrl+Alt on Windows: it types, and never switches."""
    dialog, _built, _focused = _lists_for_test(frame)
    dialog.platform = "win32"
    try:
        for code in (ord("2"), wx.WXK_TAB, ord("]")):
            event = wx.KeyEvent(wx.wxEVT_CHAR_HOOK)
            event.SetKeyCode(code)
            event.SetControlDown(True)
            event.SetAltDown(True)
            dialog._on_char_hook(event)
        _tab_key(dialog, ord("9"), control=False, command=True)  # no ninth kind
        assert dialog.category == "links"
    finally:
        dialog.Destroy()


def test_lists_a_kind_a_chat_cant_fill_says_so_in_kinds(frame):
    from thechatplace import lists
    from thechatplace.ui.dialogs import ListsDialog
    dialog = ListsDialog(frame, "Synthetic", lambda tab, scope: [], lambda text: True,
                         lambda text: None, unavailable={lists.COMMANDS: "Not for this chat."})
    try:
        assert dialog.kinds.GetString(3) == "Commands, not available"
        assert dialog.kinds.GetString(0) == "Code Blocks (0)"
    finally:
        dialog.Destroy()


def test_lists_arrowing_kinds_keeps_focus_on_kinds(frame, monkeypatch):
    dialog, _built, _focused = _lists_for_test(frame)
    try:
        refocused = []
        monkeypatch.setattr(wx.Window, "FindFocus", staticmethod(lambda: dialog.kinds))
        monkeypatch.setattr(dialog.kinds, "SetFocus", lambda: refocused.append(True))
        dialog._show_kind(2)
        assert dialog.category == "files" and dialog.book.GetSelection() == 2
    finally:
        dialog.Destroy()


def test_lists_build_each_kind_once_per_scope(frame):
    dialog, built, _focused = _lists_for_test(frame)
    try:
        dialog.set_scope("message")
        dialog.set_scope("chat")  # already built for the chat
        assert built.count(("links", "chat")) == 1 and built.count(("links", "message")) == 1
    finally:
        dialog.Destroy()


def test_lists_enter_on_a_kind_goes_to_its_list(frame):
    dialog, _built, focused = _lists_for_test(frame)
    try:
        event = wx.KeyEvent(wx.wxEVT_KEY_DOWN)
        event.SetKeyCode(wx.WXK_RETURN)
        dialog._on_kinds_key(event)
        assert focused == ["links"]
    finally:
        dialog.Destroy()


def test_lists_scope_rebuilds_every_kind(frame):
    dialog, built, _focused = _lists_for_test(frame)
    try:
        built.clear()
        dialog.set_scope("message")
        assert sorted(built) == sorted((c, "message") for c in
                                       ("code", "links", "files", "commands", "decisions",
                                        "tasks", "subagents", "approvals"))
    finally:
        dialog.Destroy()


def test_lists_reopen_on_the_tab_used_last(frame, env, monkeypatch):
    _links_session(frame, env)

    def act(page):
        page.owner.select_category(3, focus_list=False)  # Commands
    _lists_dialog(frame, monkeypatch, act)
    frame.on_links()
    seen = _lists_dialog(frame, monkeypatch, lambda page: None)
    frame.on_lists()  # Ctrl+Shift+I
    assert seen["category"] == "commands" and seen["scope"] == "chat"
    assert seen["rows"] == ["No commands in this chat."]


def test_lists_ctrl_shift_c_is_markdown_only_on_links(frame):
    dialog, _built, _focused = _lists_for_test(frame)
    copied = []
    dialog.copy = lambda text: copied.append(text) or True
    said = []
    dialog.feedback = said.append
    try:
        dialog.select_category(0, focus_list=False)  # Code Blocks
        event = wx.KeyEvent(wx.wxEVT_KEY_DOWN)
        event.SetKeyCode(ord("C"))
        event.SetControlDown(True)
        event.SetShiftDown(True)
        dialog.current()._on_list_key(event)
        assert copied == ["code"] and said == ["Copied the code."]
    finally:
        dialog.Destroy()


def test_lists_say_what_a_codex_chat_cant_list_yet(frame, env, monkeypatch):
    _links_session(frame, env)
    monkeypatch.setattr(frame._open, "provider", "codex")
    monkeypatch.setattr(frame.sessions, "capabilities",
                        lambda info: type("Caps", (), {"changes": False})())
    seen = _lists_dialog(frame, monkeypatch, lambda page: None)
    for tab, line in (("files", "Changed files aren't listed for Codex chats yet."),
                      ("commands", "Commands aren't listed for Codex chats yet."),
                      ("decisions", "Decisions aren't listed for Codex chats yet.")):
        frame.on_lists(tab)
        assert seen["rows"] == [line]


@pytest.mark.parametrize("choice", [None, False, True])
@pytest.mark.parametrize("installed", [False, True])
def test_codex_settings_show_effective_state_and_preserve_automatic(frame, monkeypatch, choice, installed):
    from thechatplace.ui.dialogs import SettingsDialog
    monkeypatch.setattr(platform_paths, "find_codex", lambda: "synthetic-codex" if installed else None)
    dialog = SettingsDialog(frame, speech.SpeechSettings(codex_enabled=choice), speech.default_options())
    try:
        assert dialog.codex_enabled.GetValue() is (installed and choice is not False)
        assert dialog.get_settings().codex_enabled is choice
        label = " ".join(dialog.codex_enabled.GetLabelText().split())
        assert ("Codex isn't installed on this computer" in label) is (not installed)
        if not installed:
            assert "install the Codex app or CLI, then restart" in label
        dialog.codex_enabled.SetValue(not dialog.codex_enabled.GetValue())
        assert dialog.get_settings().codex_enabled is (not (installed and choice is not False))
    finally:
        dialog.Destroy()



# -- Claude's task list (#231) ----------------------------------------------------------------


def _task_records():
    from records import task_create, task_update
    return [user_text("Fix the flaky test"),
            *task_create(1, "Find the cause", "toolu_c1", active_form="Finding the cause"),
            *task_create(2, "Run the tests", "toolu_c2", active_form="Running the tests"),
            *task_update(1, "toolu_u1", status="in_progress")]


def _tasks_session(frame, env, records=None):
    path = add_transcript(env, "C:\\G\\Repo", "cli-a", _task_records() if records is None else records)
    select(frame, "Quiet one")
    frame.on_open_session()
    assert pump(lambda: frame._chat_loaded)
    return path


def _append(path, records):
    with open(path, "a", encoding="utf-8") as handle:
        handle.write("\n".join(lines(*records)) + "\n")


def test_tools_tasks_is_ctrl_shift_j_and_opens_lists_on_tasks(frame, env, monkeypatch):
    bar = frame.GetMenuBar()
    labels = [item.GetItemLabel() for item in bar.GetMenu(bar.FindMenu("Tools")).GetMenuItems()]
    assert "&Tasks...\tCtrl+Shift+J" in labels
    _tasks_session(frame, env)
    seen = _lists_dialog(frame, monkeypatch, lambda page: None)
    frame.on_tasks()
    assert (seen["category"], seen["scope"]) == ("tasks", "chat")
    assert seen["label"] == "&List: Tasks (2):"
    assert seen["rows"] == ["Find the cause. In progress", "Run the tests. To do"]
    assert seen["detail"] == "Find the cause\n\nIn progress. Task 1 of 2.\n\nNow: Finding the cause"
    assert frame._lists_category == "tasks"  # Ctrl+Shift+I opens here next


def test_a_chat_without_a_task_list_says_so_on_the_tab(frame, env, monkeypatch):
    _tasks_session(frame, env, [user_text("hello"), assistant_block(text_block("hi"), "m1")])
    seen = _lists_dialog(frame, monkeypatch, lambda page: None)
    frame.on_tasks()
    assert seen["rows"] == ["No tasks in this chat."]


def test_turn_status_says_how_far_along_the_task_list_is(frame, env):
    _tasks_session(frame, env)
    frame.on_turn_status()
    # Idle here and in the desktop app: where Claude stopped, by the step's name.
    assert env["feedback"][-1] == ("No turns are running. Quiet one: Stopped at task 1 of 2: "
                                   "Find the cause. 0 done.")
    # Working in the desktop app: what Claude is doing now.
    frame._open = dataclasses.replace(frame._open, state="working")
    frame.on_turn_status()
    assert env["feedback"][-1] == ("No turns are running. Quiet one: Task 1 of 2: "
                                   "Finding the cause. 0 done.")


def test_turn_status_without_a_task_list_is_unchanged(frame, env):
    _tasks_session(frame, env, [user_text("hello")])
    frame.on_turn_status()
    assert env["feedback"][-1] == "No turns are running."


def test_a_task_marked_done_is_announced_once(frame, env):
    from records import task_update
    path = _tasks_session(frame, env)
    # Said without cutting anything off, so it's in the "feedback" recorder.
    done = lambda: [s for s in env["spoken"] + env["feedback"] if s.startswith("Done:")]  # noqa: E731
    assert not done()  # loading says nothing of the list
    _append(path, task_update(1, "toolu_u2", status="completed"))
    frame._refresh_chat()
    assert pump(done)
    assert "Done: Find the cause. 1 of 2." in env["feedback"]
    _append(path, [assistant_block(text_block("Carrying on"), "m9")])
    frame._refresh_chat()
    assert pump(lambda: frame._chat_messages and frame._chat_messages[-1].text == "Carrying on")
    assert done() == ["Done: Find the cause. 1 of 2."]
    frame.on_turn_status()
    assert env["feedback"][-1].endswith("Quiet one: 1 of 2 tasks done. Next: Run the tests.")


def test_a_task_marked_done_is_only_announced_at_full(frame, env):
    from records import task_update
    path = _tasks_session(frame, env)
    frame.speech.announce = speech.ANNOUNCE_SUMMARY
    _append(path, task_update(1, "toolu_u2", status="completed"))
    frame._refresh_chat()
    assert pump(lambda: frame._chat_tasks and frame._chat_tasks[0].done)
    assert not any(s.startswith("Done:") for s in env["spoken"] + env["feedback"])


def test_session_properties_say_where_the_task_list_is(frame, env, monkeypatch):
    add_transcript(env, "C:\\G\\Repo", "cli-a", _task_records())
    seen = _properties(frame, monkeypatch)
    select(frame, "Quiet one")
    frame.session_list.SetFocus()
    frame.on_properties()
    assert pump(lambda: seen)
    assert "Tasks: Stopped at task 1 of 2: Find the cause. 0 done." in seen[0]["rows"]


def test_settings_has_the_task_list_box(frame):
    from thechatplace.ui.dialogs import SettingsDialog
    dialog = SettingsDialog(frame, speech.SpeechSettings(), speech.default_options())
    try:
        box = dialog.task_list
        assert " ".join(box.GetLabel().split()).startswith("Let Claude &keep a task list")
        assert box.GetValue() and dialog.get_settings().task_list
        box.SetValue(False)
        assert dialog.get_settings().task_list is False
    finally:
        dialog.Destroy()


def test_settings_claude_in_chrome_box_keeps_only_a_change(frame, monkeypatch):
    # #319: unchanged, the setting keeps following whether Claude Code has
    # found the extension; a change is kept as a choice.
    from thechatplace.ui.dialogs import SettingsDialog
    monkeypatch.setattr(platform_paths, "claude_chrome_extension_installed", lambda: True)
    dialog = SettingsDialog(frame, speech.SpeechSettings(), speech.default_options())
    try:
        box = dialog.chrome
        assert " ".join(box.GetLabel().split()).startswith("Let Claude use Chrome in Claude chats")
        assert box.GetValue() and dialog.get_settings().claude_in_chrome is None
        box.SetValue(False)
        assert dialog.get_settings().claude_in_chrome is False
    finally:
        dialog.Destroy()
    dialog = SettingsDialog(frame, speech.SpeechSettings(claude_in_chrome=False),
                            speech.default_options())
    try:
        assert not dialog.chrome.GetValue()
        assert dialog.get_settings().claude_in_chrome is False
        dialog.chrome.SetValue(True)
        assert dialog.get_settings().claude_in_chrome is True
    finally:
        dialog.Destroy()


def test_own_turns_get_the_task_list_unless_it_is_turned_off(frame, env, fake_runner):
    assert _start(frame, fake_runner).task_list is True
    frame._runners.clear()
    frame.speech.task_list = False
    frame.reply_text.SetValue("again")
    frame.on_send()
    assert fake_runner.instances[-1].task_list is False


def test_turn_status_leaves_out_an_old_or_finished_list(frame, env):
    from records import task_update
    _tasks_session(frame, env, [*_task_records(), user_text("Something else")])
    frame.on_turn_status()
    assert env["feedback"][-1] == "No turns are running."  # the list is from an earlier turn
    _tasks_session(frame, env, [*_task_records(), *task_update(1, "toolu_d1", status="completed"),
                                *task_update(2, "toolu_d2", status="completed")])
    frame.on_turn_status()
    assert env["feedback"][-1] == "No turns are running."  # every step is done


def test_turn_status_gives_the_list_while_waiting_on_you_or_background_work(frame, env, fake_runner):
    from thechatplace.tasklist import TaskStep
    from thechatplace.claude_cli import PermissionRequest
    runner = _start(frame, fake_runner)
    frame._chat_tasks = [TaskStep("1", "Write the fix", status="in_progress",
                                    active_form="Writing the fix")]
    frame.on_turn_status()
    assert env["feedback"][-1].endswith("last starting. Task 1 of 1: Writing the fix. 0 done.")
    runner.waiting_on_background = True
    frame.on_turn_status()
    assert env["feedback"][-1].endswith(
        "Claude carries on when the work finishes. Task 1 of 1: Writing the fix. 0 done.")
    runner.waiting_on_background = False
    frame._pending["own-1"] = [PermissionRequest("r1", "Bash", {"command": "ls"})]
    frame.on_turn_status()
    assert env["feedback"][-1].endswith("answers. Task 1 of 1: Writing the fix. 0 done.")
    frame._pending.clear()


def test_a_failed_first_read_doesnt_announce_the_whole_list_later(frame, env):
    from thechatplace.tasklist import TaskStep
    _tasks_session(frame, env, [user_text("hello")])  # loaded, with no list yet
    done = [TaskStep(str(i), f"Step {i}", status="completed") for i in range(1, 6)]
    frame._apply_tasks(done, first_load=False)  # the first read that finds a list
    assert not any(s.startswith("Done:") for s in env["spoken"] + env["feedback"])
    frame._apply_tasks(done + [TaskStep("6", "Step 6", status="completed")], first_load=False)
    assert "Done: Step 6. 6 of 6." in env["feedback"]


def test_settings_scroll_on_a_short_screen_and_keep_ok_and_cancel_whole(frame, monkeypatch):
    """#231: at 175% on a 1080-pixel screen the task-list check box pushed
    OK and Cancel into a sliver. Too short a screen now scrolls the settings
    instead, with the buttons their full size below them."""
    from thechatplace.ui import dialogs
    from thechatplace.ui.dialogs import SettingsDialog
    monkeypatch.setattr(dialogs, "screen_area", lambda window: wx.Rect(0, 0, 1920, 400))
    dialog = SettingsDialog(frame, speech.SpeechSettings(), speech.default_options())
    try:
        assert dialog.GetSize().height <= 400
        client = dialog.GetClientSize().height
        for button in (dialog.FindWindowById(wx.ID_OK), dialog.FindWindowById(wx.ID_CANCEL)):
            assert button.GetSize().height >= button.GetBestSize().height
            assert button.GetPosition().y + button.GetSize().height <= client
        body = dialog._body
        assert body.GetVirtualSize().height > body.GetClientSize().height  # it scrolls
        assert dialog.task_list.GetParent() is body
    finally:
        dialog.Destroy()


def test_settings_that_fit_dont_scroll(frame, monkeypatch):
    from thechatplace.ui import dialogs
    from thechatplace.ui.dialogs import SettingsDialog
    monkeypatch.setattr(dialogs, 'screen_area', lambda window: wx.Rect(0, 0, 1920, 1200))
    dialog = SettingsDialog(frame, speech.SpeechSettings(), speech.default_options())
    try:
        body = dialog._body
        assert body.GetVirtualSize().height <= body.GetClientSize().height
    finally:
        dialog.Destroy()




def test_codex_tasks_share_lists_status_and_properties(frame, env, monkeypatch):
    from dataclasses import replace
    from types import SimpleNamespace
    from thechatplace import lists
    from thechatplace.providers.codex_runtime import CodexChatState
    from thechatplace.providers.codex import CodexProvider, transcript_from_thread
    from thechatplace.session_controller import SessionController
    from thechatplace.tasklist import TaskStep
    from test_codex_provider import history
    _links_session(frame, env)
    frame.sessions = SessionController([CodexProvider(SimpleNamespace(close=lambda: None),
        runtime=SimpleNamespace(close=lambda: None))])
    frame._open = OwnSession('tasks-owned', 'Codex tasks', '/workspace', provider='codex').to_info()
    transcript = transcript_from_thread(history('tasks-owned'))
    frame._chat_messages, frame._chat_turns = transcript.messages, transcript.turns
    tasks = (TaskStep('first', 'Find the cause', status='completed', turn=1, changed_turn=1),
             TaskStep('second', 'Run the tests', status='in_progress', turn=1, changed_turn=1))
    state = CodexChatState('tasks-owned', 'working', 'turn', 'inProgress', tasks=tasks, plan_received=True)
    frame._codex_states[frame._open.key] = state
    frame._apply_tasks(list(tasks), first_load=True)
    seen = _lists_dialog(frame, monkeypatch, lambda page: None)
    frame.on_tasks()
    assert seen['rows'] == ['Find the cause. Done', 'Run the tests. In progress']
    said = []
    monkeypatch.setattr(frame, '_feedback', said.append)
    frame.on_turn_status()
    assert 'Task 2 of 2: Run the tests. 1 done.' in said[-1]
    frame._codex_states[frame._open.key] = replace(state, state='idle', outcome='interrupted')
    frame.on_turn_status()
    assert 'Stopped at task 2 of 2: Run the tests. 1 done.' in said[-1]
    properties = []
    monkeypatch.setattr(frame, '_show_properties', lambda title, rows, *a, **k: properties.extend(rows))
    frame._session_properties_read(frame._open, transcript, '', 0, '', None)
    assert 'Tasks: Stopped at task 2 of 2: Run the tests. 1 done.' in properties


def test_codex_tasks_explain_when_no_list_was_captured(frame, env, monkeypatch):
    _links_session(frame, env)
    monkeypatch.setattr(frame._open, 'provider', 'codex')
    seen = _lists_dialog(frame, monkeypatch, lambda page: None)
    frame.on_tasks()
    assert seen['rows'] == ["No task list. Task lists are kept only for Codex chats run in The Chat Place."]



def _codex_task_review_chat(frame, env, monkeypatch):
    from types import SimpleNamespace
    from thechatplace.providers.codex import CodexProvider
    from thechatplace.session_controller import SessionController
    _links_session(frame, env)
    frame.sessions = SessionController([CodexProvider(SimpleNamespace(close=lambda: None),
        runtime=SimpleNamespace(close=lambda: None))])
    record = OwnSession('tasks-owned', 'Codex tasks', '/workspace', provider='codex')
    frame.store.add(record)
    frame._open = record.to_info()
    monkeypatch.setattr(frame, '_refresh_chat', lambda: None)
    monkeypatch.setattr(frame, 'refresh_sessions', lambda *a, **k: None)
    return record


def test_no_plan_in_later_turn_preserves_tasks_in_reader_properties_and_announcements(frame, env, monkeypatch):
    from dataclasses import replace
    from thechatplace.providers.codex_runtime import CodexChatState
    from thechatplace.providers.codex import transcript_from_thread
    from thechatplace.tasklist import TaskStep
    from test_codex_provider import history
    _codex_task_review_chat(frame, env, monkeypatch)
    data = history('tasks-owned')
    first = transcript_from_thread(data)
    state = CodexChatState('tasks-owned', 'working', 'turn-1', 'inProgress',
        tasks=(TaskStep('test', 'Run the tests', status='in_progress'),), plan_received=True)
    frame._chat_messages, frame._chat_turns = first.messages, first.turns
    frame._on_codex_update(state)
    captured = frame._chat_tasks[:]
    baseline = frame._task_statuses.copy()
    data['turns'].append({**data['turns'][0], 'id': 'turn-2'})
    second = transcript_from_thread(data)
    second.tasks = captured
    no_plan = CodexChatState('tasks-owned', 'idle', 'turn-2', 'completed')
    frame._on_codex_update(no_plan)
    frame._apply_chat(frame._open_generation, True, second.messages, 0, None,
                      edits=[], turns=second.turns, commands=[], tasks=second.tasks)
    assert frame._chat_tasks == captured and frame._task_statuses == baseline
    seen = _lists_dialog(frame, monkeypatch, lambda page: None)
    frame.on_tasks()
    assert seen['rows'] == ['Run the tests. In progress']
    frame.on_turn_status()
    assert env['feedback'][-1] == 'Codex tasks: No Codex turn is running in this chat.'
    rows = []
    monkeypatch.setattr(frame, '_show_properties', lambda title, lines, *a, **k: rows.extend(lines))
    frame._session_properties_read(frame._open, second, '', 0, '', None)
    assert 'Tasks: Stopped at task 1 of 1: Run the tests. 0 done.' in rows
    frame._on_codex_update(replace(no_plan, turn_id='turn-3', plan_received=True, tasks=()))
    frame._apply_chat(frame._open_generation, True, second.messages, 0, None,
                      edits=[], turns=second.turns, commands=[], tasks=second.tasks)
    assert not frame._chat_tasks  # an explicit empty update really clears it


@pytest.mark.parametrize('done,latest,heard', [(False, True, True), (True, True, False), (False, False, False)])
def test_codex_idle_turn_status_reports_only_current_unfinished_tasks(frame, env, monkeypatch, done, latest, heard):
    from thechatplace.providers.codex_runtime import CodexChatState
    from thechatplace.tasklist import TaskStep
    _codex_task_review_chat(frame, env, monkeypatch)
    frame._chat_turns = 2
    frame._chat_tasks = [TaskStep('test', 'Run the tests',
        status='completed' if done else 'in_progress', turn=2 if latest else 1,
        changed_turn=2 if latest else 1)]
    frame._codex_states[frame._open.key] = CodexChatState('tasks-owned', 'idle', 'turn-2', 'completed')
    frame.on_turn_status()
    assert ('task' in env['feedback'][-1].split(': ', 1)[1].lower()) == heard


def test_owned_codex_chat_without_tasks_uses_shared_empty_text(frame, env, monkeypatch):
    from thechatplace.sessions import OWN
    _links_session(frame, env)
    monkeypatch.setattr(frame._open, 'provider', 'codex')
    monkeypatch.setattr(frame._open, 'source', OWN)
    seen = _lists_dialog(frame, monkeypatch, lambda page: None)
    frame.on_tasks()
    assert seen['rows'] == ['No tasks in this chat.']


# -- Send Reply to Another Chat (#248) ---------------------------------------------------


def _two_own_chats(frame, env):
    """Hub probe and a second own chat, "Builder", whose transcript ends in
    Claude's reply; Builder is loaded."""
    cwd = "C:\\G\\Scratch"
    add_transcript(env, cwd, "own-2", [user_text("Build the uploader."),
                                       assistant_block(text_block("Built it. Tests pass."), "m1")])
    frame.store.add(OwnSession("own-2", "Builder", cwd, last_activity_ms=now_ms(), started=True))
    frame.refresh_sessions(force=True)
    assert pump(lambda: frame.session_list.GetCount() == 4)
    settle(frame)
    select(frame, "Builder")
    frame.on_open_session()
    assert pump(lambda: frame._chat_loaded and frame._chat_messages)


class _RelayAnswer:
    """RelayDialog, with the real dialog's check, answered by ``pick``."""
    pick = None
    seen = None

    joint = None  # an agent conversation's title (#378), or None to just send

    def __init__(self, parent, source_title, choices, text, check, working=False, joint=None):
        from thechatplace.ui.dialogs import RelayDialog
        real = RelayDialog(parent, source_title, choices, text, check, working=working,
                           joint=joint)
        _RelayAnswer.seen = (list(real.targets.GetStrings()), real.text.GetValue(),
                             real.GetTitle())
        # As the dialog asked it, before anything was sent.
        _RelayAnswer.problems = ([joint.problem(i) for i in range(len(choices))]
                                 if joint else None)
        real.Destroy()
        self.chosen = _RelayAnswer.pick(text) if _RelayAnswer.pick else None
        self.joint_chosen = _RelayAnswer.joint is not None
        self.joint_title = _RelayAnswer.joint or ""

    def ShowModal(self):
        return wx.ID_OK if self.chosen else wx.ID_CANCEL

    def Destroy(self):
        pass


@pytest.fixture
def relay_dialog(monkeypatch):
    from thechatplace.ui import relay_chats
    monkeypatch.setattr(relay_chats, "RelayDialog", _RelayAnswer)
    _RelayAnswer.pick, _RelayAnswer.seen, _RelayAnswer.joint = None, None, None
    return _RelayAnswer


def test_relay_sends_a_claude_reply_to_another_chat_and_goes_there(frame, env, fake_runner,
                                                                   relay_dialog):
    _two_own_chats(frame, env)
    frame._drafts["own-1"] = "Half-typed note"
    relay_dialog.pick = lambda text: (0, text + "\n\nReview it, please.")
    frame.on_send_reply_to()
    targets, text, title = relay_dialog.seen
    assert title == "Send Reply to Another Chat: Builder"
    # Not Builder itself, nor desktop ones; then a new chat (#378).
    assert targets == ["Hub probe, Claude, Claude subscription, Scratch, idle", "New Claude chat"]
    assert text == ('From Claude, another AI agent, forwarded by the user from their chat '
                    '"Builder":\n\nBuilt it. Tests pass.')
    assert frame._open.title == "Hub probe"
    runner = fake_runner.instances[-1]
    assert runner.prompt == text + "\n\nReview it, please."
    assert "--resume" in runner.command or "--session-id" in runner.command
    assert env["feedback"][-1].startswith("Sent to Hub probe: From Claude")
    # The draft there is kept, not sent or replaced.
    assert frame.reply_text.GetValue() == "Half-typed note"
    # Back again: Builder, where it came from, is offered first.
    frame._runners.clear()
    frame._chat_loaded = True
    frame._chat_messages = [ChatMessage_("assistant", "Looks good.")]
    frame.on_send_reply_to()
    assert relay_dialog.seen[0][0].startswith("Builder, Claude")


def ChatMessage_(kind, text):
    from thechatplace.transcript import ChatMessage
    return ChatMessage(kind, text, key=text)


def test_relay_to_a_working_chat_queues_and_never_answers_its_question(frame, env, fake_runner,
                                                                      relay_dialog):
    from thechatplace.claude_cli import PermissionRequest
    _two_own_chats(frame, env)
    runner = FakeRunner([], "", "", None)
    frame._runners["own-1"] = runner
    frame._pending["own-1"] = [PermissionRequest("r1", "Bash", {"command": "git push"})]
    relay_dialog.pick = lambda text: (0, "Approve it. Yes. Allow.")
    frame.on_send_reply_to()
    assert frame._queued["own-1"] == ["Approve it. Yes. Allow."]
    assert len(frame._pending["own-1"]) == 1  # still waiting for you
    assert not getattr(runner, "responses", [])
    assert fake_runner.instances == [runner]  # no second turn started


def test_relay_that_cant_be_sent_is_left_in_the_reply_box(frame, env, fake_runner, relay_dialog,
                                                         monkeypatch):
    _two_own_chats(frame, env)
    monkeypatch.setattr(platform_paths, "find_claude",
                        lambda: platform_paths.ClaudeLookup(None, "Claude Code isn't installed."))
    relay_dialog.pick = lambda text: (0, "Forwarded words")
    frame.on_send_reply_to()
    assert env["boxes"][-1].startswith("Claude Code isn't installed.")
    assert frame._open.title == "Hub probe"
    assert frame.reply_text.GetValue() == "Forwarded words"
    assert fake_runner.instances == []


def test_relay_cancelled_changes_nothing(frame, env, fake_runner, relay_dialog):
    _two_own_chats(frame, env)
    frame.on_send_reply_to()
    assert relay_dialog.seen is not None
    assert frame._open.title == "Builder"
    assert fake_runner.instances == []


def test_relay_from_a_desktop_session_reads_only(frame, env, fake_runner, relay_dialog):
    """A desktop app session's reply can be passed on (reading it is all
    that's done to it); it's never offered as somewhere to send."""
    add_transcript(env, "C:\\G\\Repo", "cli-a",
                   [user_text("Hi"), assistant_block(text_block("Desktop answer"), "m1")])
    select(frame, "Quiet one")
    frame.on_open_session()
    assert pump(lambda: frame._chat_loaded and frame._chat_messages)
    relay_dialog.pick = lambda text: (0, text)
    frame.on_send_reply_to()
    assert relay_dialog.seen[0] == ["Hub probe, Claude, Claude subscription, Scratch, idle", "New Claude chat"]
    # A desktop session can't be in an agent conversation (#378).
    assert relay_dialog.problems[0].short == "this chat wasn't started here"
    assert fake_runner.instances[-1].prompt.endswith("Desktop answer")
    assert all("cli-a" not in part for part in fake_runner.instances[-1].command)


def test_relay_dialog_checks_before_closing(app, monkeypatch):
    from thechatplace.ui import dialogs
    boxes = []
    monkeypatch.setattr(dialogs.wx, "MessageBox", lambda text, *a, **k: boxes.append(text))
    frame = wx.Frame(None)
    try:
        dialog = dialogs.RelayDialog(frame, "Builder", ["Reviewer, Codex", "Hub, Claude"],
                                     "From Claude: hi", lambda i, t: "Too long" if i == 0 else None)
        ended = []
        monkeypatch.setattr(dialog, "EndModal", lambda code: ended.append(code))
        assert dialog.targets.GetSelection() == 0
        dialog._send()
        assert boxes == ["Too long"] and ended == [] and dialog.chosen is None
        dialog.targets.SetSelection(1)
        dialog.text.SetValue("   ")
        dialog._send()
        assert boxes[-1] == "There's nothing to send: the message is empty."
        dialog.text.SetValue("  Over to you.  ")
        dialog._send()
        assert dialog.chosen == (1, "Over to you.") and ended == [wx.ID_OK]
        dialog.Destroy()
    finally:
        frame.Destroy()


def test_relay_leaves_the_target_chats_own_attachments(frame, env, fake_runner, relay_dialog,
                                                       tmp_path):
    _two_own_chats(frame, env)
    picture = tmp_path / "plan.txt"
    picture.write_text("notes", encoding="utf-8")
    frame._attachments["own-1"] = [str(picture)]
    relay_dialog.pick = lambda text: (0, "Forwarded words")
    frame.on_send_reply_to()
    assert fake_runner.instances[-1].prompt == "Forwarded words"  # not attached to it
    assert frame._attachments["own-1"] == [str(picture)]


def test_relay_to_a_chat_still_stopping_keeps_the_message(frame, env, fake_runner, relay_dialog):
    _two_own_chats(frame, env)
    stopping = FakeRunner([], "", "", None)
    stopping.cancelled = True
    frame._runners["own-1"] = stopping
    frame._drafts["own-1"] = "Mine"
    relay_dialog.pick = lambda text: (0, "Forwarded words")
    frame.on_send_reply_to()
    assert not frame._queued.get("own-1")
    assert frame.reply_text.GetValue() == "Forwarded words\n\nMine"
    assert env["feedback"][-1] == "Not sent to Hub probe. The message is in its reply box."


def test_quit_prompt_names_a_forwarded_message_still_waiting(frame, env, fake_runner,
                                                              monkeypatch):
    """Only a reply forwarded to a Codex chat still getting ready (#248):
    no turn is running, and that message is what would be lost."""
    from thechatplace.ui import main_frame
    boxes = []
    # No, so the window stays open for the second question.
    monkeypatch.setattr(main_frame.wx, "MessageBox", lambda text, *a, **k: boxes.append(text) or wx.NO)
    frame._relay_waiting["codex:gone"] = "Forwarded words"
    event = wx.CloseEvent(wx.wxEVT_CLOSE_WINDOW)
    event.SetCanVeto(True)
    frame._on_close(event)
    assert event.GetVeto()
    assert boxes[-1] == ("The message forwarded to a Codex chat is waiting for that chat "
                                "to be ready. Quit anyway? It will not be sent.")
    _start(frame, fake_runner)
    frame._on_close(event)
    assert boxes[-1] == ("Work is running in 1 Chat Place session. Quit anyway? The "
                                "running turn will be stopped. The message forwarded to a Codex "
                                "chat will not be sent.")
    frame._relay_waiting.clear()


# -- agent conversations (#248, phase 2) ----------------------------------------------------


def _agent_conversation(frame, env, mode="approve"):
    """Builder (own-2, with a reply) and Hub probe (own-1) in one agent
    conversation, loaded."""
    from thechatplace import agents
    cwd = "C:\\G\\Scratch"
    add_transcript(env, cwd, "own-2", [user_text("Build the uploader."),
                                       assistant_block(text_block("Built it."), "m1")])
    frame.store.add(OwnSession("own-2", "Builder", cwd, last_activity_ms=now_ms(), started=True))
    members = [agents.Member("claude", "own-2", "Claude 1", "Build"),
               agents.Member("claude", "own-1", "Claude 2", "Review")]
    conversation = agents.new_conversation("Fix 247", members, mode=mode, turn_limit=2)
    frame.agents.add(conversation)
    frame.refresh_sessions(force=True)
    assert pump(lambda: any(k.startswith("agents:") for k in frame._list_keys))
    settle(frame)
    select(frame, "Fix 247")
    frame.on_open_session()
    assert pump(lambda: frame._chat_loaded and frame._open.provider == "agents")
    return conversation


def _finish(frame, session_id, text):
    frame._on_turn_event({"id": session_id}, "x", TurnEvent("finished", text=text))


def test_agent_conversation_is_one_row_and_its_members_leave_the_list(frame, env):
    _agent_conversation(frame, env)
    rows = list(frame.session_list.GetStrings())
    assert not any(r.startswith(("Builder,", "Hub probe,")) for r in rows)
    row = next(r for r in rows if r.startswith("Fix 247"))
    assert row.startswith("Fix 247, Claude, Scratch, idle")
    assert row.endswith("agent conversation")
    # Its messages are the members', each speaker named.
    texts = [frame.chat_list.GetString(i) for i in range(frame.chat_list.GetCount())]
    assert any(t.startswith("You, to Claude 1: Build the uploader.") for t in texts)
    assert any(t.startswith("Claude 1: Built it.") for t in texts)


def test_agent_conversation_send_hand_off_and_reply(frame, env, fake_runner, monkeypatch):
    from thechatplace.ui import agent_chats
    conversation = _agent_conversation(frame, env)
    frame.reply_text.SetValue("Review the uploader change.")
    frame.on_send()
    runner = fake_runner.instances[-1]
    assert runner.prompt.startswith("[The Chat Place: agent conversation setup]")
    assert runner.prompt.endswith("Review the uploader change.")
    assert frame.reply_text.GetValue() == ""
    assert env["feedback"][-1] == "Sent to Claude 1."
    # Not the member chat's own "Sent to Builder: ..." read-back.
    assert not any(f.startswith("Sent to Builder") for f in env["feedback"])
    _finish(frame, "own-2", "Reviewed: one bug in the lock.")
    saved = frame.agents.get(conversation.conversation_id)
    assert saved.pending.text == "Reviewed: one bug in the lock."
    # A reply is news queued behind what you're hearing, not cutting it off.
    assert env["feedback"][-1].endswith(key_name("Ctrl+Shift+E") + " hands it to Claude 2.")
    assert env["feedback"][-1].startswith("Claude 1 in Fix 247 replied.")
    assert not any(s.startswith("Builder replied") for s in env["spoken"] + env["feedback"])
    seen = {}

    class Dialog:
        def __init__(self, parent, source, choices, text, check, title=""):
            seen.update(text=text, title=title)
            self.chosen = (0, text)

        def ShowModal(self):
            return wx.ID_OK

        def Destroy(self):
            pass
    monkeypatch.setattr(agent_chats, "RelayDialog", Dialog)
    frame.on_send_reply_to()  # Ctrl+Shift+E in a conversation hands the reply on
    assert seen["title"] == "Hand Off: Fix 247"
    second = fake_runner.instances[-1]
    assert second is not runner
    assert ('From Claude 1 (agent conversation "Fix 247"):\n\nReviewed: one bug in the lock.'
            in second.prompt)
    assert frame.agents.get(conversation.conversation_id).pending is None


def test_agent_conversation_automatic_mode_runs_to_its_limit(frame, env, fake_runner):
    conversation = _agent_conversation(frame, env, mode="auto")
    frame.speech.agent_auto_mode = True
    frame.reply_text.SetValue("Build it.")
    frame.on_send()
    _finish(frame, "own-2", "Built v1.")
    assert fake_runner.instances[-1].prompt.endswith("Built v1.")
    _finish(frame, "own-1", "Bug in v1.")
    assert fake_runner.instances[-1].prompt.endswith("Bug in v1.")
    _finish(frame, "own-2", "Fixed in v2.")
    saved = frame.agents.get(conversation.conversation_id)
    assert saved.exchanges == 2 and saved.paused and saved.pending.text == "Fixed in v2."
    assert len(fake_runner.instances) == 3
    frame.on_turn_status()
    assert "Stopped after 2 exchanges" in env["feedback"][-1]


def test_agent_conversation_sounds_each_hand_off_once_and_the_limit_as_a_reply(frame, env,
                                                                               fake_runner):
    """Your message is Message sent. Each reply that goes on by itself is Agent reply handed
    on, with no Reply finished and no Message sent for the hand-off's own send; the reply
    that waits for you at the turn limit is Reply finished (#250, #248)."""
    from thechatplace import sound_events as se
    frame.speech.sounds_on = True
    _agent_conversation(frame, env, mode="auto")
    frame.speech.agent_auto_mode = True
    frame.reply_text.SetValue("Build it.")
    frame.on_send()
    assert env["sounds"] == [se.SENT]
    _finish(frame, "own-2", "Built v1.")
    assert env["sounds"] == [se.SENT, se.HANDED_ON]
    _finish(frame, "own-1", "Bug in v1.")
    _finish(frame, "own-2", "Fixed in v2.")
    assert env["sounds"] == [se.SENT, se.HANDED_ON, se.HANDED_ON, se.FINISHED]
    assert not frame._agent_sound_owed and not frame._sound_hushed_sends


@pytest.mark.parametrize("explicit_none", [False, True])
def test_agent_conversation_hand_offs_sound_as_before_without_pass_in_the_scheme(
        frame, env, fake_runner, explicit_none):
    """A scheme of your own from before Agent reply handed on (no entry), or with None for
    it: a hand-off is never quieter than it was, so it's the reply and then the send."""
    from thechatplace import sound_events as se
    sid = "user-" + "d" * 32
    events = {e.key: se.built_in_ref(e.sound, "wood") for e in se.EVENTS if e.id != se.HANDED_ON}
    if explicit_none:
        events["ReplyHandedOn"] = "none"
    frame.speech.sound_schemes = {sid: {"name": "Mine", "events": events}}
    frame.speech.sound_scheme = sid
    frame.speech.sounds_on = True
    _agent_conversation(frame, env, mode="auto")
    frame.speech.agent_auto_mode = True
    frame.reply_text.SetValue("Build it.")
    frame.on_send()
    _finish(frame, "own-2", "Built v1.")
    assert env["sounds"] == [se.SENT, se.FINISHED, se.SENT]
    assert not frame._agent_sound_owed and not frame._sound_hushed_sends


def test_agent_conversation_sounds_when_you_approve_each_hand_off(frame, env, fake_runner,
                                                                  monkeypatch):
    """Approving each hand-off: every reply waits for you, so it's Reply finished, and your
    Ctrl+Shift+E is Message sent. Agent reply handed on never plays."""
    from thechatplace import sound_events as se
    from thechatplace.ui import agent_chats
    frame.speech.sounds_on = True
    _agent_conversation(frame, env)
    frame.reply_text.SetValue("Build it.")
    frame.on_send()
    _finish(frame, "own-2", "Built it.")
    assert env["sounds"] == [se.SENT, se.FINISHED]

    class Dialog:
        def __init__(self, parent, source, choices, text, check, title=""):
            self.chosen = (0, text)

        def ShowModal(self):
            return wx.ID_OK

        def Destroy(self):
            pass
    monkeypatch.setattr(agent_chats, "RelayDialog", Dialog)
    frame.on_send_reply_to()
    assert env["sounds"] == [se.SENT, se.FINISHED, se.SENT]


def test_agent_conversation_member_failing_sounds_failed_once(frame, env, fake_runner):
    from thechatplace import sound_events as se
    frame.speech.sounds_on = True
    _agent_conversation(frame, env, mode="auto")
    frame.speech.agent_auto_mode = True
    frame.reply_text.SetValue("Build it.")
    frame.on_send()
    frame._on_turn_event({"id": "own-2"}, "x",
                         TurnEvent("failed", text="It broke", is_error=True))
    assert env["sounds"] == [se.SENT, se.FAILED]


def test_agent_conversation_answer_with_background_work_handed_on_once(frame, env, fake_runner):
    """Claude answered and left work running (#161): the answer is handed on then, with its
    own sound, and the turn's later end adds none."""
    from thechatplace import sound_events as se
    frame.speech.sounds_on = True
    _agent_conversation(frame, env, mode="auto")
    frame.speech.agent_auto_mode = True
    frame.reply_text.SetValue("Build it.")
    frame.on_send()
    frame._answered_with_background("own-2", "x", TurnEvent("waiting", text="Built v1."), False)
    assert env["sounds"] == [se.SENT, se.HANDED_ON]
    frame._on_turn_event({"id": "own-2"}, "x",
                         TurnEvent("finished", text="Built v1.", data={"after_background": True}))
    assert env["sounds"] == [se.SENT, se.HANDED_ON]


def test_answering_a_member_says_the_agent_conversation_is_working(frame, env, fake_runner,
                                                                   monkeypatch):
    """The answer is the member's, the open chat the conversation's: the
    conversation's messages say working too, unless another member still
    waits on you (#596)."""
    from thechatplace.claude_cli import allow_response
    monkeypatch.setattr(frame.chat_list, "HasFocus", lambda: False)
    _agent_conversation(frame, env)
    frame.reply_text.SetValue("Build it.")
    frame.on_send()
    assert "own-2" in frame._runners
    frame._runners["own-1"] = FakeRunner([], "", "", None)
    for session_id, request_id in (("own-2", "r1"), ("own-1", "r2")):
        request = _request(request_id)
        frame._on_turn_event({"id": session_id}, "x",
                             TurnEvent("permission", text=request.summary(), request=request))
    settle(frame)
    assert frame._open.provider == "agents" and frame._open.state == "needs you"
    assert "needs you" in messages_state(frame)
    monkeypatch.setattr(frame.chat_list, "HasFocus", lambda: True)  # back in the list
    monkeypatch.setattr(frame, "_ask", lambda title, request, own: (
        allow_response(request), "Allowed.", {}))
    frame.on_answer()  # the first member's: the second still waits
    assert len(frame._pending["own-2"]) + len(frame._pending["own-1"]) == 1
    assert "needs you" in messages_state(frame)
    frame.on_answer()
    label = messages_state(frame)
    assert "needs you" not in label and label.startswith("working"), label


def test_nothing_to_answer_in_an_agent_conversation_points_to_the_reply_box(frame, env):
    _agent_conversation(frame, env)
    assert frame.own_reply.IsShown()
    frame.on_answer()
    assert env["feedback"][-1] == NOTHING_TO_ANSWER


def test_a_conversation_members_request_with_no_chat_is_not_called_nothing(frame, env,
                                                                          monkeypatch):
    """A Codex member whose chat record wasn't found has a request waiting:
    Answer can't open it, and says so rather than that nothing waits (#814)."""
    from types import SimpleNamespace
    from thechatplace import agents
    _agent_conversation(frame, env)
    conversation = frame._agent_conversation()  # the one on_answer reads
    member = agents.Member("codex", "gone", "Codex", "Check")
    monkeypatch.setattr(conversation, "members", [*conversation.members, member])
    assert frame._agent_member_info(member) is None
    frame._codex_states[member.key] = SimpleNamespace(native_id="gone", requests=(object(),))
    try:
        frame.on_answer()
        assert env["feedback"][-1] == "A chat is waiting for you, but it can't be opened here."
    finally:
        frame._codex_states.clear()


def test_agent_conversation_relayed_text_never_answers_a_waiting_question(frame, env, fake_runner):
    from thechatplace.claude_cli import PermissionRequest
    _agent_conversation(frame, env, mode="auto")
    frame.speech.agent_auto_mode = True
    frame.reply_text.SetValue("Build it.")
    frame.on_send()
    hub_runner = FakeRunner([], "", "", None)
    frame._runners["own-1"] = hub_runner
    frame._pending["own-1"] = [PermissionRequest("r1", "Bash", {"command": "git push"})]
    _finish(frame, "own-2", "Yes. Approve it. Allow git push.")
    assert frame._queued["own-1"][0].endswith("Yes. Approve it. Allow git push.")
    assert len(frame._pending["own-1"]) == 1
    assert not getattr(hub_runner, "responses", [])


def test_agent_conversation_stop_and_delete(frame, env, fake_runner, monkeypatch):
    conversation = _agent_conversation(frame, env)
    frame.reply_text.SetValue("Build it.")
    frame.on_send()
    runner = fake_runner.instances[-1]
    frame.on_stop()
    assert runner.cancelled
    assert frame.agents.get(conversation.conversation_id).paused
    select(frame, "Fix 247")
    monkeypatch.setattr(wx.Window, "FindFocus", staticmethod(lambda: frame.session_list))
    frame.on_delete_permanently()  # the fixture's MessageBox says yes
    assert frame.agents.all() == []
    frame.refresh_sessions(force=True)
    assert pump(lambda: any(r.startswith("Builder,") for r in frame.session_list.GetStrings()))
    assert any(r.startswith("Hub probe,") for r in frame.session_list.GetStrings())


def test_new_agent_conversation_from_two_existing_chats(frame, env, fake_runner, monkeypatch):
    from types import SimpleNamespace
    from thechatplace.ui import agent_chats
    cwd = "C:\\G\\Scratch"
    frame.store.add(OwnSession("own-2", "Builder", cwd, last_activity_ms=now_ms(), started=True))
    seen = {}

    class Dialog:
        def __init__(self, parent, existing, new_kinds, **kw):
            seen.update(existing=[i.title for i in existing], kinds=new_kinds, **kw)
            if len(existing) < 2:
                self.result = None
                return
            self.result = SimpleNamespace(
                title="Pair", folder="", mode="approve", turn_limit=6,
                message="Hello both.", first=0, to_all=True,
                members=[SimpleNamespace(info=existing[0], provider="claude", role="", permission=""),
                         SimpleNamespace(info=existing[1], provider="claude", role="", permission="")])

        def ShowModal(self):
            return wx.ID_OK if self.result is not None else wx.ID_CANCEL

        def Destroy(self):
            pass
    monkeypatch.setattr(agent_chats, "AgentConversationDialog", Dialog)
    frame.on_new_agent_conversation()
    assert set(seen["existing"]) == {"Builder", "Hub probe"}
    assert seen["auto_allowed"] is False
    [conversation] = frame.agents.all()
    assert conversation.title == "Pair"
    assert [m.name for m in conversation.members] == ["Claude 1", "Claude 2"]
    assert len(fake_runner.instances) == 2  # to both
    assert frame._open.key == conversation.key
    # Both chats are taken now: not offered for another conversation.
    seen.clear()
    frame.on_new_agent_conversation()
    assert "Builder" not in seen.get("existing", [])


def test_new_agent_conversation_with_a_new_claude_chat(frame, env, fake_runner, monkeypatch,
                                                       tmp_path):
    from types import SimpleNamespace
    from thechatplace.ui import agent_chats

    class Dialog:
        def __init__(self, parent, existing, new_kinds, **kw):
            self.result = SimpleNamespace(
                title="Fresh pair", folder=str(tmp_path), mode="approve", turn_limit=6,
                message="Start.", first=1, to_all=False,
                members=[SimpleNamespace(info=existing[0], provider="claude", role="", permission=""),
                         SimpleNamespace(info=None, provider="claude", role="Critic",
                                         permission="plan")])

        def ShowModal(self):
            return wx.ID_OK

        def Destroy(self):
            pass
    monkeypatch.setattr(agent_chats, "AgentConversationDialog", Dialog)
    frame.on_new_agent_conversation()
    [conversation] = frame.agents.all()
    new = conversation.members[1]
    record = frame.store.get(new.native_id)
    assert record.title == "Fresh pair: Claude 2" and record.cwd == str(tmp_path)
    assert record.permission_mode == "plan" and record.started is False
    assert new.role == "Critic"
    runner = fake_runner.instances[-1]
    assert "--session-id" in runner.command and "Your role: Critic" in runner.prompt


def test_agent_conversation_dialog_checks_and_result(app, monkeypatch, tmp_path):
    from thechatplace.sessions import SessionInfo, OWN
    from thechatplace.ui import dialogs
    boxes = []
    monkeypatch.setattr(dialogs.wx, "MessageBox", lambda text, *a, **k: boxes.append(text))
    existing = [SessionInfo(OWN, "own:a", "Builder", str(tmp_path), "a"),
                SessionInfo(OWN, "codex:b", "Reviewer", str(tmp_path), "b", provider="codex")]
    parent = wx.Frame(None)
    try:
        dialog = dialogs.AgentConversationDialog(parent, existing, ["claude", "codex"],
                                                 folders=[str(tmp_path)], auto_allowed=True)
        ended = []
        monkeypatch.setattr(dialog, "EndModal", lambda code: ended.append(code))
        assert list(dialog.chats[0].GetStrings())[:2] == ["New Claude chat", "New Codex chat"]
        assert dialog.chats[0].GetStringSelection() == "New Claude chat"
        assert dialog.chats[1].GetStringSelection() == "New Codex chat"
        assert dialog.permissions[0].IsShown() and dialog.folder.IsShown()
        assert not dialog.limit.IsShown()
        dialog.mode.SetSelection(1)
        dialog._sync()
        assert dialog.limit.IsShown()
        # The same existing chat twice is refused.
        dialog.chats[0].SetSelection(2)
        dialog.chats[1].SetSelection(2)
        dialog._sync()
        dialog._start()
        assert boxes[-1] == "Each agent needs a different chat." and not ended
        assert not dialog.permissions[0].IsShown() and not dialog.folder.IsShown()
        dialog.chats[1].SetSelection(1)  # a new Codex chat needs a folder that exists
        dialog._sync()
        dialog.folder.SetValue(str(tmp_path / "missing"))
        dialog._start()
        assert boxes[-1] == "Choose a folder that exists for the new chats."
        dialog.folder.SetValue(str(tmp_path))
        dialog.roles[1].SetValue("  Review   each change ")
        dialog.permissions[1].SetSelection(1)
        dialog.message.SetValue("Start here.\nMore.")
        dialog._start()
        result = dialog.result
        assert ended == [wx.ID_OK]
        assert result.title == "Start here."
        assert result.members[0].info.key == "own:a" and result.members[0].permission == ""
        assert (result.members[1].info, result.members[1].provider,
                result.members[1].role, result.members[1].permission) == (
            None, "codex", "Review each change", "workspace-write")
        assert result.mode == "auto" and result.first == 0 and not result.to_all
        assert len(result.members) == 2  # no third agent unless you choose one
        dialog.Destroy()
    finally:
        parent.Destroy()


@pytest.mark.parametrize("slot", range(3))
@pytest.mark.parametrize("sandbox, reviewer, selection", [
    ("read-only", "user", 0), ("workspace-write", "user", 1),
    ("read-only", "auto_review", 2), ("workspace-write", "auto_review", 3)])
def test_agent_conversation_codex_permission_choices(env, app, monkeypatch, tmp_path,
                                                    slot, sandbox, reviewer, selection):
    from thechatplace.ui.dialogs import AgentConversationDialog
    parent = wx.Frame(None)
    try:
        dialog = AgentConversationDialog(parent, [], ["claude", "codex"],
                                         folders=[str(tmp_path)], auto_allowed=True)
        monkeypatch.setattr(dialog, "EndModal", lambda code: None)
        dialog.chats[slot].SetSelection(2 if slot == 2 else 1)
        dialog._sync()
        assert list(dialog.permissions[slot].GetStrings()) == [
            "Read-only; asks before allowing changes",
            "Can edit files in this folder; asks before anything else",
            "Read-only; automatic approval review",
            "Can edit files in this folder; automatic approval review"]
        assert dialog.permissions[slot].GetSelection() == 0
        dialog.permissions[slot].SetSelection(selection)
        # Changing hand-offs must preserve the independently selected reviewer.
        dialog.mode.SetSelection(1)
        dialog._sync()
        dialog._start()
        choice = dialog.result.members[slot]
        assert (choice.permission, choice.approval_policy, choice.approvals_reviewer) == (
            sandbox, "on-request", reviewer)
        dialog.Destroy()
    finally:
        parent.Destroy()


def test_agent_templates_keep_human_review(env, app, monkeypatch, tmp_path):
    from thechatplace.agents import TEMPLATES
    from thechatplace.ui.dialogs import AgentConversationDialog
    parent = wx.Frame(None)
    try:
        dialog = AgentConversationDialog(parent, [], ["codex"], folders=[str(tmp_path)])
        monkeypatch.setattr(dialog, "EndModal", lambda code: None)
        dialog.chats[2].SetSelection(1)
        dialog._sync()
        for index, template in enumerate(TEMPLATES):
            for permission in dialog.permissions:
                permission.SetSelection(3)
            dialog.template.SetSelection(index + 1)
            dialog._apply_template()
            dialog._start()
            assert [m.permission for m in dialog.result.members] == [
                permission[1] for permission in template.permissions] + ["read-only"]
            assert all(m.approvals_reviewer == "user" for m in dialog.result.members)
        dialog.Destroy()
    finally:
        parent.Destroy()


def test_agent_conversation_with_a_new_copilot_chat(env, app, monkeypatch, tmp_path):
    """#369: a new Copilot chat is offered, its one permission choice says it
    asks before it acts, and a template doesn't change that."""
    from thechatplace.agents import TEMPLATES
    from thechatplace.ui.dialogs import AgentConversationDialog
    parent = wx.Frame(None)
    try:
        dialog = AgentConversationDialog(parent, [], ["claude", "codex", "copilot"],
                                         folders=[str(tmp_path)])
        monkeypatch.setattr(dialog, "EndModal", lambda code: None)
        assert dialog.chats[1].GetString(2) == "New Copilot chat"
        dialog.chats[1].SetSelection(2)
        dialog._sync()
        assert dialog.permissions[1].IsShown()
        assert list(dialog.permissions[1].GetStrings()) == [
            "Asks you before it changes files or runs commands"]
        assert not dialog.codex_note.IsShown()
        dialog.template.SetSelection([t.key for t in TEMPLATES].index("build-review") + 1)
        dialog._apply_template()
        assert dialog.permissions[1].GetSelection() == 0
        dialog._start()
        copilot = dialog.result.members[1]
        assert (copilot.info, copilot.provider, copilot.permission) == (None, "copilot", "")
        dialog.Destroy()
    finally:
        parent.Destroy()


@pytest.mark.parametrize("answer", ["yes", "no"])
def test_agent_conversation_with_a_new_muse_code_chat(env, app, monkeypatch, tmp_path, answer):
    """#701: a new Muse Code chat offers New Session's four profiles, on Ask
    me; a template's reviewer starts on Read only, as its Codex chat can't
    write; and a profile you don't review is confirmed at Start, No the
    default and going back to the permission."""
    from thechatplace.agents import TEMPLATES
    from thechatplace.ui.dialogs import AgentConversationDialog
    parent = wx.Frame(None)
    try:
        dialog = AgentConversationDialog(parent, [], ["claude", "codex", "muse"],
                                         folders=[str(tmp_path)])
        ended = []
        monkeypatch.setattr(dialog, "EndModal", ended.append)
        assert dialog.chats[1].GetString(2) == "New Muse Code chat"
        dialog.chats[1].SetSelection(2)
        dialog._sync()
        assert dialog.permissions[1].IsShown()
        assert list(dialog.permissions[1].GetStrings()) == [
            "Read only", "Ask me", "Auto-review", "Unrestricted"]
        assert dialog.permissions[1].GetStringSelection() == "Ask me"
        template = next(t for t in TEMPLATES if t.key == "build-review")
        dialog.template.SetSelection(TEMPLATES.index(template) + 1)
        dialog._apply_template()
        reviewer_reads_only = template.permissions[1][1] == "read-only"
        assert dialog.permissions[1].GetStringSelection() == (
            "Read only" if reviewer_reads_only else "Ask me")
        dialog.permissions[1].SetStringSelection("Unrestricted")
        asked = []
        monkeypatch.setattr(wx, "MessageBox", lambda text, *a, **k: (
            asked.append(text), wx.YES if answer == "yes" else wx.NO)[1])
        dialog._start()
        assert len(asked) == 1 and "the second agent's new chat runs with no file sandbox" in asked[0]
        if answer == "yes":
            muse = dialog.result.members[1]
            assert (muse.info, muse.provider, muse.permission) == (None, "muse", ":unrestricted")
        else:
            assert dialog.result is None and not ended
        dialog.Destroy()
    finally:
        parent.Destroy()


def test_agent_conversation_names_an_existing_muse_code_chat_as_the_list_does(env, app, tmp_path):
    from thechatplace.ui.dialogs import AgentConversationDialog
    existing = [OwnSession("muse-existing", "Existing Muse", str(tmp_path),
                           provider="muse").to_info()]
    parent = wx.Frame(None)
    try:
        dialog = AgentConversationDialog(parent, existing, ["claude"], folders=[str(tmp_path)])
        strings = list(dialog.chats[0].GetStrings())
        assert any(s.startswith("Existing Muse, Muse Code,") for s in strings)
        dialog.Destroy()
    finally:
        parent.Destroy()


def test_agent_codex_permission_explanation_follows_new_chats(env, app, tmp_path):
    from thechatplace.ui.dialogs import AgentConversationDialog
    from thechatplace.ui.permission_hosts import CODEX_REVIEW_NOTE
    existing = [OwnSession("codex-existing", "Existing Codex", str(tmp_path),
                           provider="codex").to_info()]
    parent = wx.Frame(None)
    try:
        dialog = AgentConversationDialog(parent, existing, ["claude", "codex"],
                                         folders=[str(tmp_path)])
        assert dialog.codex_note.IsShown() and dialog.codex_note_label.IsShown()
        assert dialog.codex_note.GetValue() == CODEX_REVIEW_NOTE
        assert dialog.codex_note.GetName() == "About Codex permissions"
        assert not dialog.codex_note.IsEditable()
        # An existing Codex chat keeps its settings; only new ones show the explanation.
        dialog.chats[1].SetSelection(2)
        dialog._sync()
        assert not dialog.codex_note.IsShown() and not dialog.codex_note_label.IsShown()
        dialog.chats[0].SetSelection(1)
        dialog._sync()
        assert dialog.codex_note.IsShown()
        dialog.chats[0].SetSelection(0)
        dialog.chats[2].SetSelection(2)
        dialog._sync()
        assert dialog.codex_note.IsShown()
        dialog.chats[2].SetSelection(0)
        dialog._sync()
        assert not dialog.codex_note.IsShown()
        dialog.Destroy()
    finally:
        parent.Destroy()


def test_agent_conversation_dialog_template_and_third_agent(app, monkeypatch, tmp_path):
    """Phase 3: a template fills in roles, new chats' permissions and who
    goes first; a third agent is optional, and brings its role and
    permission, and "Everyone" to who goes first."""
    from thechatplace.agents import TEMPLATES
    from thechatplace.sessions import SessionInfo, OWN
    from thechatplace.ui import dialogs
    existing = [SessionInfo(OWN, "own:a", "Builder", str(tmp_path), "a")]
    parent = wx.Frame(None)
    try:
        dialog = dialogs.AgentConversationDialog(parent, existing, ["claude", "codex"],
                                                 folders=[str(tmp_path)])
        monkeypatch.setattr(dialog, "EndModal", lambda code: None)
        assert dialog.template.GetStringSelection() == "Your own roles"
        assert not dialog.roles[2].IsShown() and not dialog.permissions[2].IsShown()
        assert list(dialog.first.GetStrings()) == [
            "First agent", "Second agent", "Both (their replies aren't passed on)"]
        review = [t.key for t in TEMPLATES].index("build-review")
        dialog.template.SetSelection(review + 1)
        dialog._apply_template()
        assert dialog.roles[0].GetValue() == TEMPLATES[review].roles[0]
        assert dialog.roles[1].GetValue() == TEMPLATES[review].roles[1]
        # A new Claude builder may edit; a new Codex reviewer is read-only.
        assert dialog.permissions[0].GetStringSelection().startswith("Accept edits")
        assert dialog.permissions[1].GetStringSelection().startswith("Read-only")
        dialog.chats[2].SetSelection(1)  # a third agent: a new Claude chat
        dialog._sync()
        assert dialog.roles[2].IsShown() and dialog.permissions[2].IsShown()
        assert list(dialog.first.GetStrings())[2:] == [
            "Third agent", "Everyone (their replies aren't passed on)"]
        dialog.roles[2].SetValue("Check the facts")
        dialog.first.SetSelection(3)
        dialog._start()
        result = dialog.result
        assert [m.provider for m in result.members] == ["claude", "codex", "claude"]
        assert result.members[2].role == "Check the facts"
        assert result.to_all and result.first == 0
        dialog.Destroy()
    finally:
        parent.Destroy()


def test_agent_conversation_dialog_keeps_choices_as_chats_change(app, monkeypatch, tmp_path):
    """The review's cases: a template's read-only reviewer stays read-only
    when its chat becomes a new Claude chat; a third agent under a template
    starts read-only; Both becomes Everyone and back; the duplicate check
    goes to the later of the two chats."""
    from thechatplace.agents import TEMPLATES
    from thechatplace.sessions import SessionInfo, OWN
    from thechatplace.ui import dialogs
    boxes = []
    monkeypatch.setattr(dialogs.wx, "MessageBox", lambda text, *a, **k: boxes.append(text))
    existing = [SessionInfo(OWN, "own:a", "Builder", str(tmp_path), "a")]
    parent = wx.Frame(None)
    try:
        dialog = dialogs.AgentConversationDialog(parent, existing, ["claude", "codex"],
                                                 folders=[str(tmp_path)])
        monkeypatch.setattr(dialog, "EndModal", lambda code: None)
        dialog.template.SetSelection([t.key for t in TEMPLATES].index("build-review") + 1)
        dialog._apply_template()
        dialog.chats[1].SetSelection(0)  # the reviewer: a new Claude chat now
        dialog._sync()
        assert dialog.permissions[1].GetStringSelection().startswith("Plan")
        dialog.chats[2].SetSelection(1)  # a new Claude third agent
        dialog._sync()
        assert dialog.permissions[2].GetStringSelection().startswith("Plan")
        dialog.chats[2].SetSelection(0)
        dialog._sync()
        dialog.first.SetSelection(2)  # Both
        dialog.chats[2].SetSelection(1)
        dialog._sync()
        assert dialog.first.GetStringSelection().startswith("Everyone")
        dialog.chats[2].SetSelection(0)
        dialog._sync()
        assert dialog.first.GetStringSelection().startswith("Both")
        dialog.first.SetSelection(1)
        dialog.chats[2].SetSelection(1)
        dialog._sync()
        assert dialog.first.GetStringSelection() == "Second agent"
        # First and third the same existing chat: focus goes to the third.
        dialog.chats[0].SetSelection(2)
        dialog.chats[2].SetSelection(3)
        dialog._sync()
        focused = []
        monkeypatch.setattr(dialog.chats[2], "SetFocus", lambda: focused.append(2))
        dialog._start()
        assert boxes[-1] == "Each agent needs a different chat." and focused == [2]
        dialog.Destroy()
    finally:
        parent.Destroy()
def test_copilot_history_opens_read_only_from_its_session_folder(frame, tmp_path):
    frame.speech.full_messages_in_list = False  # rows are first lines (#799)
    import json
    from thechatplace.providers.claude import ClaudeConversations
    from thechatplace.providers.copilot import CopilotProvider
    from thechatplace.session_controller import SessionController

    settle(frame)
    folder = tmp_path / "copilot-synthetic"
    folder.mkdir()
    (folder / "workspace.yaml").write_text(
        "id: copilot-synthetic\ncwd: C:/work/example\nname: Copilot history\n", encoding="utf-8")
    events = [("user.message", {"content": "Synthetic question"}),
              ("assistant.turn_start", {"turnId": "0"}),
              ("assistant.message", {"content": "Synthetic Copilot answer"}),
              ("assistant.turn_end", {"turnId": "0"})]
    (folder / "events.jsonl").write_text("".join(
        json.dumps({"type": kind, "data": data, "id": f"e{n}"}) + "\n"
        for n, (kind, data) in enumerate(events)), encoding="utf-8")
    provider = CopilotProvider(tmp_path)
    frame.sessions = SessionController([ClaudeConversations(), provider])
    info = provider.collect().sessions[0]
    frame.open_session(info)
    assert pump(lambda: frame._chat_loaded and not frame._reader_busy)
    rows = [frame.chat_list.GetString(i) for i in range(frame.chat_list.GetCount())]
    assert rows == ["You: Synthetic question", "Copilot: Synthetic Copilot answer"]
    assert not frame.own_reply.IsShown() and frame.desktop_reply.IsShown()
    assert "Reply in Copilot" in frame.desktop_note.GetValue()
    assert not frame.continue_btn.IsShown() and not frame.reply_claude_btn.IsShown()
    assert not frame.send_btn.IsEnabled()
    assert "read-only" in messages_state(frame)
    assert "Reply in Copilot" in frame._prompt_refused()


@pytest.mark.parametrize("sessions, enabled, shown", [
    (False, False, False), (True, False, True), (False, True, True)])
def test_copilot_setting_shows_once_copilot_has_sessions(frame, env, sessions, enabled, shown):
    from thechatplace.ui.dialogs import SettingsDialog
    if sessions:
        folder = env["tmp"] / "copilot" / "session-state" / "synthetic"
        folder.mkdir(parents=True)
        (folder / "events.jsonl").touch()
    settings = speech.SpeechSettings()
    settings.copilot_enabled = enabled
    dialog = SettingsDialog(frame, settings, speech.default_options())
    try:
        assert (dialog.copilot_enabled is not None) == shown
        # Hidden keeps the saved choice; shown saves what the box says.
        assert dialog.get_settings().copilot_enabled == enabled
        if shown:
            dialog.copilot_enabled.SetValue(not enabled)
            assert dialog.get_settings().copilot_enabled == (not enabled)
    finally:
        dialog.Destroy()


@pytest.mark.parametrize("offered", [False, True])
def test_settings_has_no_github_sign_in_option_for_muse_code(frame, monkeypatch, offered):
    """Muse Code chats never get your GitHub sign-in (#701): any command in
    any chat could read it. Settings doesn't offer it, Muse Code installed or not."""
    from thechatplace.ui.dialogs import SettingsDialog
    monkeypatch.setattr(platform_paths, "offers_muse_git_options", lambda: offered)
    dialog = SettingsDialog(frame, speech.SpeechSettings(), speech.default_options())
    try:
        assert not hasattr(dialog, "muse_github_sign_in")
        def boxes(window):
            for child in window.GetChildren():
                if isinstance(child, wx.CheckBox):
                    yield child.GetLabel().replace("\n", " ")
                yield from boxes(child)
        labels = list(boxes(dialog))
        assert labels and not any("GitHub sign-in" in label for label in labels)
    finally:
        dialog.Destroy()


@pytest.mark.parametrize("offered, enabled, shown", [
    (False, True, False), (True, True, True), (False, False, True), (True, False, True)])
def test_muse_openssl_setting_shows_where_it_can_work(frame, monkeypatch, offered, enabled, shown):
    """On by default. Shown on Windows with Muse Code installed, or once off
    so it can be turned on again; elsewhere never (its key, C, is GTK's
    Cancel there), and a hidden one keeps its saved choice."""
    from thechatplace.ui.dialogs import SettingsDialog
    monkeypatch.setattr(platform_paths, "offers_muse_git_options", lambda: offered)
    shown = shown and sys.platform == "win32"
    settings = speech.SpeechSettings()
    settings.muse_git_openssl = enabled
    dialog = SettingsDialog(frame, settings, speech.default_options())
    try:
        box = dialog.muse_git_openssl
        assert (box is not None) == shown
        assert dialog.get_settings().muse_git_openssl == enabled
        if shown:
            label = box.GetLabel().replace("\n", " ")
            assert "OpenSSL" in label and "Muse Code" in label and "&c" in label.lower()
            box.SetValue(not enabled)
            assert dialog.get_settings().muse_git_openssl == (not enabled)
    finally:
        dialog.Destroy()


@pytest.mark.skipif(sys.platform != "win32", reason="the option is Windows-only")
def test_putting_muse_openssl_back_as_it_started_needs_no_restart(frame, monkeypatch):
    """The restart message is about what the running Muse process has, not
    what was saved last: back to how it started, there's nothing to restart."""
    from thechatplace.ui import main_frame
    monkeypatch.setattr(platform_paths, "offers_muse_git_options", lambda: True)
    frame.speech.muse_git_openssl = False         # saved since the app started
    frame._muse_git_started = True                # what the Muse process got
    heard = []
    monkeypatch.setattr(frame, "_feedback", lambda text, *a, **k: heard.append(text))

    class Picks(main_frame.SettingsDialog):
        def ShowModal(self):
            self.muse_git_openssl.SetValue(True)
            return wx.ID_OK
    monkeypatch.setattr(main_frame, "SettingsDialog", Picks)
    frame.on_settings()
    assert "Restart" not in " ".join(heard)


@pytest.mark.skipif(sys.platform != "win32", reason="the option is Windows-only")
@pytest.mark.parametrize("change", [False, True])
def test_changing_muse_openssl_says_it_needs_a_restart(frame, monkeypatch, change):
    from thechatplace.ui import main_frame
    monkeypatch.setattr(platform_paths, "offers_muse_git_options", lambda: True)
    heard = []
    monkeypatch.setattr(frame, "_feedback", lambda text, *a, **k: heard.append(text))

    class Picks(main_frame.SettingsDialog):
        def ShowModal(self):
            if change:
                self.muse_git_openssl.SetValue(not self.muse_git_openssl.GetValue())
            return wx.ID_OK
    monkeypatch.setattr(main_frame, "SettingsDialog", Picks)
    frame.on_settings()
    said = " ".join(heard)
    assert ("OpenSSL" in said and "Restart" in said) is change


@pytest.mark.parametrize("enabled", [False, True])
def test_copilot_off_means_no_provider_and_no_rows(env, enabled):
    """With the preview off, Copilot isn't registered and its sessions aren't
    listed, even with sessions on disk (#355 review); on, they are."""
    import json
    from thechatplace.ui.main_frame import MainFrame
    folder = env["tmp"] / "copilot" / "session-state" / "copilot-off-test"
    folder.mkdir(parents=True)
    (folder / "workspace.yaml").write_text(
        "id: copilot-off-test\ncwd: C:/work/example\nname: Copilot row\n", encoding="utf-8")
    (folder / "events.jsonl").write_text(json.dumps(
        {"type": "user.message", "data": {"content": "Synthetic"}, "id": "e1"}) + "\n",
        encoding="utf-8")
    (env["tmp"] / "speech.json").write_text(json.dumps({"copilot_enabled": enabled}),
                                            encoding="utf-8")
    # A Claude row too, so a finished refresh is visible either way.
    add_desktop(env, "local_off", "cli-off", "Claude row")
    store = OwnSessionStore(env["tmp"] / "own.json")
    window = MainFrame(store=store, check_updates_at_start=False)
    try:
        assert ("copilot" in window.sessions._providers) is enabled
        assert pump(lambda: not window._snapshot_busy and window._snapshot.sessions is not None)
        found = lambda: any(s.provider == "copilot" for s in window._snapshot.sessions)
        if enabled:
            assert pump(found)
        else:
            # A whole fresh snapshot, not one already in flight.
            assert pump(lambda: not window._snapshot_busy and window._pending_refresh is None)
            window.refresh_sessions()
            assert pump(lambda: not window._snapshot_busy and window._pending_refresh is None)
            assert window._snapshot.sessions and not found()
    finally:
        fake_env.close_frame(window)


# -- the owned-chat path is shared by every runtime provider (#352) --------


def _other_runtime_chat(frame, monkeypatch, calls):
    """A made-up provider with a runtime, routed like Codex."""
    from types import SimpleNamespace
    from thechatplace.ui import main_frame
    from thechatplace.sessions import OWN, SessionInfo
    monkeypatch.setattr(main_frame, "RUNTIME_PROVIDERS", ("codex", "otherai"))
    info = SessionInfo(OWN, "otherai:x1", "Other chat", "C:/work", "x1", provider="otherai")
    record = SimpleNamespace(cli_session_id="x1", title="Other chat", provider="otherai",
                             to_info=lambda: info)
    monkeypatch.setattr(frame.store, "get", lambda native, provider=None, **kw:
                        record if (native, provider) == ("x1", "otherai") else None)
    monkeypatch.setattr(frame, "_can_edit", lambda chat: chat is not None and chat.key == info.key)
    def owned_action(action, rec, *args):
        calls.append((action, rec.provider, args))
        return False if action == "send" else True
    monkeypatch.setattr(frame.sessions, "owned_action", owned_action)
    monkeypatch.setattr(frame, "_open", info)
    return info, record


def test_a_runtime_chats_queue_is_not_deleted_while_it_runs_and_makes_no_sound(
        frame, env, monkeypatch):
    _other_runtime_chat(frame, monkeypatch, [])
    sounds = []
    monkeypatch.setattr(frame, "_sound", lambda event, *a, **k: sounds.append(event))
    frame.remove_queued()
    assert env["feedback"][-1].startswith("Stop this ")
    assert sounds == []  # Withdraw is for a message really deleted


def test_send_and_stop_route_any_runtime_providers_chat(frame, env, monkeypatch):
    settle(frame)
    calls = []
    _other_runtime_chat(frame, monkeypatch, calls)
    frame.reply_text.SetValue("Hello other")
    frame.on_send()
    assert pump(lambda: ("send", "otherai", ("Hello other",)) in calls)
    frame.on_stop()
    assert pump(lambda: any(c[0] == "stop" and c[1] == "otherai" for c in calls))
    # Its queue rows come from its own runtime state, by its own key.
    from thechatplace.providers.codex_runtime import CodexChatState
    frame._codex_states["otherai:x1"] = CodexChatState("x1", "working", "t", "inProgress",
                                                       queued=("Waiting text",))
    assert [m.text for m in frame._queued_rows()] == ["Waiting text"]


def test_a_runtime_providers_update_is_announced_by_its_own_name(frame, env, monkeypatch):
    from thechatplace.providers.codex_runtime import CodexChatState
    settle(frame)
    calls = []
    info, _record = _other_runtime_chat(frame, monkeypatch, calls)
    monkeypatch.setattr(frame, "_store_write", lambda *a, **kw: True)
    spoken = []
    monkeypatch.setattr(frame, "_say", lambda text, **kw: spoken.append(text))
    monkeypatch.setattr(frame, "_notify", lambda *a, **kw: None)
    monkeypatch.setattr(frame, "refresh_sessions", lambda *a, **kw: None)
    monkeypatch.setattr(frame, "_check_codex_usage", lambda chat: None)
    frame._on_owned_update("otherai", CodexChatState(
        "x1", "idle", "turn-1", "completed"))
    assert "Other chat: Otherai answered." in spoken
    assert frame._codex_states["otherai:x1"].outcome == "completed"


def test_unlisted_providers_never_take_the_runtime_path(frame, env, monkeypatch):
    from thechatplace.sessions import OWN, SessionInfo
    settle(frame)
    calls = []
    monkeypatch.setattr(frame.sessions, "owned_action", lambda *a: calls.append(a))
    monkeypatch.setattr(frame, "_codex_work", lambda action, done: calls.append(action))
    other = SessionInfo(OWN, "notlisted:y", "Unlisted", "C:/w", "y", provider="notlisted")
    monkeypatch.setattr(frame, "_open", other)
    monkeypatch.setattr(frame, "_can_edit", lambda chat: True)
    frame.reply_text.SetValue("Hello")
    frame.on_send()  # refused at once by the capability check, not routed
    assert calls == []


def test_each_runtime_providers_usage_check_keeps_its_own_slot(frame, monkeypatch):
    from types import SimpleNamespace
    settle(frame)
    started = []
    monkeypatch.setattr(frame.sessions, "usage_warnings", lambda info: (), raising=False)
    monkeypatch.setattr(frame, "_codex_work", lambda action, done: started.append(done))
    codex = SimpleNamespace(provider="codex", key="codex:a")
    other = SimpleNamespace(provider="otherai", key="otherai:b")
    frame._check_codex_usage(codex)
    frame._check_codex_usage(other)  # not swallowed by Codex's pending check
    assert len(started) == 2
    frame._check_codex_usage(SimpleNamespace(provider="codex", key="codex:c"))
    assert frame._codex_usage_check_again.key == "codex:c"
    assert frame._runtime_usage_checks["otherai"]["again"] is None


# -- Send Reply to Another Chat: a new chat, or an agent conversation (#378) ----------


def test_relay_dialog_offers_an_agent_conversation(app, monkeypatch):
    from types import SimpleNamespace
    from thechatplace.ui import dialogs
    boxes = []
    monkeypatch.setattr(dialogs.wx, "MessageBox", lambda text, *a, **k: boxes.append(text))
    frame = wx.Frame(None)
    try:
        from thechatplace.relay import Problem
        taken = Problem("that chat is already in one",
                        "R&D is already in an agent conversation")
        joint = SimpleNamespace(problem=lambda i: taken if i == 0 else None, title="Builder")
        dialog = dialogs.RelayDialog(frame, "Builder", ["Reviewer, Codex", "New Claude chat"],
                                     "From Claude: hi", lambda i, t: None, joint=joint)
        ended = []
        monkeypatch.setattr(dialog, "EndModal", lambda code: ended.append(code))
        # Just send is chosen; the other says why it can't be done with Reviewer.
        assert dialog.just_send.GetValue() and not dialog.joint_option.GetValue()
        # Briefly, without a title (whose "&" would be an access key).
        assert dialog.joint_option.GetLabel() == (
            "Start an agent &conversation with both chats (unavailable: that chat is "
            "already in one)")
        assert not dialog.joint_title_box.IsEnabled()
        assert dialog.joint_title_box.GetValue() == "Builder"
        dialog.joint_option.SetValue(True)
        dialog._sync_joint()
        assert dialog.joint_title_box.IsEnabled()
        dialog._send()
        assert boxes[-1].startswith("An agent conversation can't be started: R&D is "
                                    "already in an agent conversation.")
        assert ended == [] and dialog.chosen is None
        dialog.targets.SetSelection(1)
        dialog._sync_joint()
        assert dialog.joint_option.GetLabel() == dialogs.RelayDialog.JOINT
        dialog.joint_title_box.SetValue("  Build   and review ")
        dialog._send()
        assert dialog.chosen == (1, "From Claude: hi") and ended == [wx.ID_OK]
        assert dialog.joint_chosen and dialog.joint_title == "Build and review"
        dialog.Destroy()
        # Without ``joint`` (an agent conversation's own hand-off) there's no choice.
        plain = dialogs.RelayDialog(frame, "Builder", ["Codex"], "hi", lambda i, t: None)
        assert plain.joint_option is None
        plain.Destroy()
    finally:
        frame.Destroy()


def _fills_new_session(monkeypatch, seen, accept=True):
    from thechatplace.ui import main_frame

    class Fills(main_frame.NewSessionDialog):
        def ShowModal(self):
            seen["folder"] = self.folder.GetValue()
            seen["title"] = self.title_text.GetValue()
            seen["message"] = self.message.GetValue()
            seen["providers"] = self._providers
            return wx.ID_OK if accept else wx.ID_CANCEL
    monkeypatch.setattr(main_frame, "NewSessionDialog", Fills)


def test_relay_to_a_new_claude_chat_starts_it_with_the_reply(frame, env, fake_runner,
                                                             relay_dialog, monkeypatch):
    _two_own_chats(frame, env)
    seen = {}
    _fills_new_session(monkeypatch, seen)
    relay_dialog.pick = lambda text: (1, text)  # after Hub probe: New Claude chat
    frame.on_send_reply_to()
    assert relay_dialog.seen[0][-1] == "New Claude chat"
    assert seen["folder"] == "C:\\G\\Scratch"
    assert seen["title"] == "Forwarded from Builder"
    assert seen["message"].startswith('From Claude, another AI agent, forwarded by the user '
                                      'from their chat "Builder":')
    assert seen["providers"] == ("claude",)
    runner = fake_runner.instances[-1]
    assert runner.prompt == seen["message"]
    assert frame._open.title == "Forwarded from Builder"
    # Sending back offers Builder first.
    assert frame._relay_partners[frame._open.key] == "own:own-2"
    assert frame.agents.all() == []


def test_relay_to_a_new_chat_cancelled_starts_nothing(frame, env, fake_runner, relay_dialog,
                                                      monkeypatch):
    _two_own_chats(frame, env)
    _fills_new_session(monkeypatch, {}, accept=False)
    count = len(frame.store.all())
    relay_dialog.pick = lambda text: (1, text)
    frame.on_send_reply_to()
    assert fake_runner.instances == [] and len(frame.store.all()) == count
    assert frame._open.title == "Builder"


def test_relay_as_an_agent_conversation_with_an_existing_chat(frame, env, fake_runner,
                                                              relay_dialog):
    from thechatplace import agents
    _two_own_chats(frame, env)
    relay_dialog.joint = "Build and review"
    relay_dialog.pick = lambda text: (0, text)  # Hub probe
    frame.on_send_reply_to()
    assert relay_dialog.problems == [None, None]
    [conversation] = frame.agents.all()
    assert conversation.title == "Build and review"
    assert [m.native_id for m in conversation.members][0] == "own-2"
    assert conversation.mode == agents.MODE_APPROVE
    assert frame._open.provider == "agents" and frame._open.key == conversation.key
    runner = fake_runner.instances[-1]
    # Hub probe gets the setup, then Builder's reply as a hand-off.
    assert runner.prompt.startswith(agents.SETUP_START)
    assert 'From Claude 1 (agent conversation "Build and review"):\n\nBuilt it. Tests pass.' \
        in runner.prompt
    # A chat in a conversation is offered no second one.
    frame._runners.clear()
    # Its members are out of the list (the conversation's row stands for
    # them), but each can still be opened.
    frame.open_session(frame.store.get("own-2").to_info())
    assert pump(lambda: frame._chat_loaded and frame._chat_messages)
    relay_dialog.joint, relay_dialog.pick = None, None
    frame.on_send_reply_to()
    assert relay_dialog.problems[0].full == "Builder is already in an agent conversation"


def test_relay_as_an_agent_conversation_with_a_new_claude_chat(frame, env, fake_runner,
                                                               relay_dialog, monkeypatch):
    from thechatplace import agents
    _two_own_chats(frame, env)
    seen = {}
    _fills_new_session(monkeypatch, seen)
    relay_dialog.joint = "Second look"
    relay_dialog.pick = lambda text: (1, text)  # New Claude chat
    frame.on_send_reply_to()
    assert seen["title"] == "Second look: Claude 2"  # as the conversation names it
    [conversation] = frame.agents.all()
    new_id = conversation.members[1].native_id
    assert frame.store.get(new_id).title == "Second look: Claude 2"
    assert conversation.next_index == 0  # it answered first; Builder is next
    assert frame._open.key == conversation.key
    runner = fake_runner.instances[-1]
    assert len(fake_runner.instances) == 1  # the conversation's send, not New Session's too
    assert runner.prompt.startswith(agents.SETUP_START)
    assert "Built it. Tests pass." in runner.prompt


def test_an_unlisted_provider_is_told_why_nothing_was_sent(frame, env, monkeypatch):
    """Kelly's note on #370: what the person hears, not only that nothing
    was routed."""
    from thechatplace.sessions import OWN, SessionInfo
    settle(frame)
    monkeypatch.setattr(frame.sessions, "owned_action", lambda *a: None)
    other = SessionInfo(OWN, "notlisted:y", "Unlisted", "C:/w", "y", provider="notlisted")
    monkeypatch.setattr(frame, "_open", other)
    monkeypatch.setattr(frame, "_can_edit", lambda chat: True)
    env["feedback"].clear()
    frame.reply_text.SetValue("Hello")
    frame.on_send()
    assert env["feedback"] and frame.reply_text.GetValue() == "Hello"


def test_the_waiting_list_answer_finds_another_providers_request_by_its_key(frame, monkeypatch):
    """Kelly's note on #370: on_answer's fallback reads the provider from
    the state's key ("copilot:<id>") to find its record."""
    from types import SimpleNamespace
    settle(frame)
    record = OwnSession("cp-1", "Waiting Copilot", "C:/w", provider="copilot", started=True)
    frame.store.add(record)
    state = SimpleNamespace(native_id="cp-1", requests=(object(),))
    frame._codex_states["copilot:cp-1"] = state
    frame._open = None
    seen = []
    monkeypatch.setattr(frame, "_answer_codex_owned", lambda info, st: seen.append((info.key, st)))
    frame.on_answer()
    assert seen == [("copilot:cp-1", state)]
    frame._codex_states.clear()


def test_permission_notices_are_kept_apart_by_provider(frame, monkeypatch):
    """Kelly's note on #370: the same turn and notice in two providers'
    chats are each said once."""
    from thechatplace.providers.codex_runtime import CodexChatState
    settle(frame)
    spoken = []
    monkeypatch.setattr(frame, "_say", lambda text, **kw: spoken.append(text))
    monkeypatch.setattr(frame, "_notify", lambda *a, **kw: None)
    monkeypatch.setattr(frame, "refresh_sessions", lambda *a, **kw: None)
    for provider in ("codex", "copilot"):
        frame.store.add(OwnSession("same", f"{provider} chat", "C:/w", provider=provider, started=True))
    notice = (("t1", "n1", "Ran a command"),)
    for provider in ("codex", "copilot", "codex", "copilot"):
        frame._on_owned_update(provider, CodexChatState(
            "same", "working", "t1", "inProgress", permission_notices=notice))
    said = [text for text in spoken if "Ran a command" in text]
    assert len(said) == 2
    frame._codex_states.clear()


@pytest.mark.parametrize("provider", ["codex", "copilot"])
@pytest.mark.parametrize("supported", [False, True])
def test_a_finished_provider_turn_says_what_it_changed_when_supported(frame, monkeypatch, provider, supported):
    """Files follow the reply when the provider can report changes."""
    from thechatplace.providers.codex_runtime import CodexChatState
    from thechatplace.sessions import OWN, SessionInfo
    settle(frame)
    monkeypatch.setattr(frame, "_say", lambda text, **kw: None)
    monkeypatch.setattr(frame, "_notify", lambda *a, **kw: None)
    monkeypatch.setattr(frame, "refresh_sessions", lambda *a, **kw: None)
    monkeypatch.setattr(frame, "_refresh_chat", lambda *a, **kw: None)
    # Provider tests check the actual capabilities; here exercise both answers.
    from thechatplace.providers.base import SessionCapabilities
    monkeypatch.setattr(frame.sessions, "capabilities", lambda info: SessionCapabilities(
        changes=supported))
    native = f"{provider}-done"
    frame.store.add(OwnSession(native, f"{provider} chat", "C:/w", provider=provider,
                               started=True))
    info = SessionInfo(OWN, f"{provider}:{native}", f"{provider} chat", "C:/w", native,
                       provider=provider)
    monkeypatch.setattr(frame, "_open", info)
    frame._changes_due = False
    frame._on_owned_update(provider, CodexChatState(native, "idle", "t1", "completed"))
    assert frame._changes_due is supported
    frame._codex_states.clear()
    frame._changes_due = False


@pytest.mark.parametrize("owned", [False, True])
def test_codex_changed_files_use_the_shared_viewer_scopes_and_copy(frame, env, monkeypatch, owned):
    from thechatplace import lists
    from thechatplace.providers.codex import CodexProvider
    from thechatplace.session_controller import SessionController
    from thechatplace.sessions import SessionInfo, OWN
    from test_codex_provider import Connection, file_change, history, history_pages

    settle(frame)
    data = history()
    data["turns"][0]["items"].append(file_change())
    data["turns"].append({"id": "turn-2", "items": [
        {"id": "u2", "type": "userMessage", "content": [{"type": "text", "text": "Now the docs"}]},
        file_change("docs", changes=[{"path": "README.md", "kind": {"type": "add"}, "diff": "Hello\n"}]),
        file_change("declined", status="declined"),
        {"id": "a2", "type": "agentMessage", "text": "Documented."}]})
    pages = history_pages(data)

    class HistoryConnection(Connection):
        def request(self, method, params):
            if method == "thread/read" and not self.responses:
                return pages[0]
            return super().request(method, params)

    frame.sessions = SessionController([CodexProvider(HistoryConnection(pages))])
    info = SessionInfo(OWN if owned else "external", "codex:one", "Codex files", "/example", "one", provider="codex")
    frame.open_session(info)
    assert pump(lambda: frame._chat_loaded and not frame._reader_busy)
    assert len(frame._chat_edits) == 2
    assert info.key not in frame.tool_activity
    seen = _lists_dialog(frame, monkeypatch, lambda page: page.copy_selected())
    frame.on_changes()
    assert (seen["category"], seen["scope"]) == ("files", "message")
    assert seen["rows"] == ["README.md, created, 1 line"]
    assert "Added: Hello" in seen["detail"] and env["copied"][-1] == "README.md"
    frame.chat_list.SetSelection(0)
    frame.on_changes()
    assert seen["scope"] == "message" and len(seen["rows"]) == 1
    assert "Removed: old\nAdded: new\nAdded: more" in seen["detail"]
    frame.on_lists(lists.FILES, lists.SCOPE_CHAT)
    assert len(seen["rows"]) == 2
    # Opening existing history never announces its edits as new changes.
    assert not any("Changed 2 files" in text for text in env["spoken"] + env["feedback"])


def test_codex_completion_refresh_announces_only_new_file_changes_once(frame, env, monkeypatch):
    from thechatplace.providers.codex import CodexProvider
    from thechatplace.providers.codex_runtime import CodexChatState
    from thechatplace.session_controller import SessionController
    from test_codex_provider import file_change, history, history_pages

    settle(frame)
    data = history()
    data["turns"][0]["items"].append(file_change())

    class Connection:
        def request(self, method, params):
            return history_pages(data)[{"thread/read": 0, "thread/turns/list": 1, "thread/items/list": 2}[method]]

    frame.sessions = SessionController([CodexProvider(Connection())])
    monkeypatch.setattr(frame, "refresh_sessions", lambda *a, **kw: None)
    monkeypatch.setattr(frame, "_check_codex_usage", lambda *a: None)
    record = OwnSession("one", "Codex files", "/example", provider="codex", started=True)
    frame.store.add(record)
    frame.open_session(record.to_info())
    assert pump(lambda: frame._chat_loaded and not frame._reader_busy)
    assert frame._edits_said == 1
    data["turns"].append({"id": "turn-2", "items": [
        file_change("docs", changes=[{"path": "README.md", "kind": {"type": "add"}, "diff": "Hello\n"}]),
        {"id": "reply", "type": "agentMessage", "text": "Documented."}]})
    state = CodexChatState("one", "idle", "turn-2", "completed", replies=(("reply", "Documented."),))
    frame._on_owned_update("codex", state)
    expected = key_name("Codex files: Changed 1 file: README.md, created, 1 line. Ctrl+Shift+D shows the changes.")
    assert pump(lambda: expected in env["feedback"])
    frame._on_owned_update("codex", state)
    assert pump(lambda: not frame._reader_busy)
    assert env["feedback"].count(expected) == 1
    assert not any("Changed 2 files" in text for text in env["feedback"])
    frame._codex_states.clear()


# -- owned GitHub Copilot CLI chats (#352) -------------------------------------


#: The fake Copilot is a separate process: a slow machine (the macOS
#: release build's) can take well over 10 seconds to start it and answer.
COPILOT_WAIT = 45


def _copilot_window(frame, env, monkeypatch, mode="answer"):
    """The window with a real Copilot runtime, talking to the fake Copilot."""
    import os
    from test_copilot_runtime import Process
    from thechatplace.providers.claude import ClaudeConversations
    from thechatplace.providers.copilot import CopilotProvider
    from thechatplace.providers.copilot_runtime import CopilotChatRuntime
    from thechatplace.session_controller import SessionController
    settle(frame)
    sessions = platform_paths.copilot_sessions_dir()
    sessions.mkdir(parents=True, exist_ok=True)
    child_env = dict(os.environ, FAKE_COPILOT_SESSIONS=str(sessions),
                     FAKE_COPILOT_LOG=str(env["tmp"] / "copilot-received.jsonl"))
    monkeypatch.setattr(platform_paths, "find_copilot", lambda *a, **kw: "C:/synthetic/copilot.exe")
    runtime = CopilotChatRuntime(lambda state: wx.CallAfter(frame._on_owned_update, "copilot", state),
                                 start=lambda: Process(mode, child_env), sessions_dir=sessions,
                                 billing_wait=1.0)
    frame.sessions = SessionController([ClaudeConversations(), CopilotProvider(sessions, runtime=runtime)])
    folder = env["tmp"] / "copilot-work"
    folder.mkdir(exist_ok=True)
    return runtime, str(folder)


def _copilot_state(frame):
    return frame._codex_states.get(frame._open.key) if frame._open is not None else None


def _received_prompts(env):
    path = env["tmp"] / "copilot-received.jsonl"
    if not path.exists():
        return []
    return [m["params"]["prompt"][0]["text"] for m in map(json.loads, path.read_text(
        encoding="utf-8").splitlines()) if m.get("method") == "session/prompt"]


def test_a_new_copilot_chat_is_started_sent_to_and_kept_in_its_own_file(frame, env, monkeypatch):
    runtime, folder = _copilot_window(frame, env, monkeypatch)
    said = []
    real_say = frame._say
    monkeypatch.setattr(frame, "_say", lambda text, **kw: (said.append(text), real_say(text, **kw)))
    try:
        frame._create_codex_owned(folder, "Owned Copilot", "Say hello", provider="copilot")
        assert pump(lambda: _copilot_state(frame) is not None
                    and _copilot_state(frame).outcome == "completed", timeout=COPILOT_WAIT)
        assert frame._open.provider == "copilot" and frame.own_reply.IsShown()
        record = frame.store.get(frame._open.cli_session_id, provider="copilot")
        assert record is not None and record.cwd == folder
        assert [text for _id, text in _copilot_state(frame).replies] == ["Hello there"]
        assert _received_prompts(env) == ["Say hello"]
        assert (env["tmp"] / "provider-own-copilot.json").exists()
        assert "copilot" not in (env["tmp"] / "own.json").read_text(encoding="utf-8")
        assert any("Hello there" in text for text in said), said
        # Sending again goes to the same chat.
        frame.reply_text.SetValue("Again")
        frame.on_send()
        assert pump(lambda: _received_prompts(env) == ["Say hello", "Again"]
                    and _copilot_state(frame).turn_id == "2"
                    and _copilot_state(frame).outcome == "completed", timeout=COPILOT_WAIT)
        # Only the new turn's reply is announced, not the first one again.
        assert said[-1].count("Hello there") == 1, said
    finally:
        runtime.close()


def test_nothing_to_answer_in_an_owned_copilot_chat_points_to_the_reply_box(frame, env,
                                                                            monkeypatch):
    """Copilot's finished turn left no request: Answer says where a reply
    in words goes, the reply box this chat has (#814)."""
    runtime, folder = _copilot_window(frame, env, monkeypatch)
    try:
        frame._create_codex_owned(folder, "Owned Copilot", "Say hello", provider="copilot")
        assert pump(lambda: _copilot_state(frame) is not None
                    and _copilot_state(frame).outcome == "completed", timeout=COPILOT_WAIT)
        assert frame._open.provider == "copilot" and frame.own_reply.IsShown()
        assert not _copilot_state(frame).requests
        frame.on_answer()
        assert env["feedback"][-1] == NOTHING_TO_ANSWER
    finally:
        runtime.close()


def test_answering_a_copilot_request_asks_in_copilots_name_and_denies(frame, env, monkeypatch):
    from thechatplace.ui import codex_chats
    runtime, folder = _copilot_window(frame, env, monkeypatch, "ask")
    shown = []

    class Dialog:
        def __init__(self, parent, title, request, detail="", *, chat_rule=None, provider="Codex"):
            shown.append((provider, request.offered(), chat_rule))
            self.choice = "reject_once"

        def ShowModal(self):
            return wx.ID_OK

        def Destroy(self):
            pass
    monkeypatch.setattr(codex_chats, "CodexPermissionDialog", Dialog)
    try:
        frame._create_codex_owned(folder, "Asking Copilot", "Run it", provider="copilot")
        assert pump(lambda: _copilot_state(frame) is not None and _copilot_state(frame).requests,
                    timeout=COPILOT_WAIT)
        frame.on_answer()
        assert pump(lambda: _copilot_state(frame).outcome == "completed", timeout=COPILOT_WAIT)
        # echo synthetic can be kept for the chat, so Allow for This Chat is
        # offered with it (#426).
        assert [(name, offered) for name, offered, _rule in shown] == [
            ("Copilot", ("allow_once", "reject_once"))]
        assert shown[0][2].command == "echo synthetic"
        assert _copilot_state(frame).replies[-1][1] == "Denied"
        assert "Answer sent to Copilot." in env["feedback"]
    finally:
        runtime.close()


def test_after_answering_a_runtime_chat_the_messages_list_says_working(frame, env, monkeypatch):
    """As for Claude (#596): the answer goes in the background and the state
    that says it was taken comes later, with you back in the list, where a
    change waits until you leave. The list says working as the dialog closes."""
    from thechatplace.ui import codex_chats
    runtime, folder = _copilot_window(frame, env, monkeypatch, "ask")
    shown, seen = [], []

    class Dialog:
        def __init__(self, parent, title, request, detail="", *, chat_rule=None, provider="Codex"):
            shown.append(request)
            self.choice = "allow_once"

        def ShowModal(self):
            return wx.ID_OK

        def Destroy(self):
            pass
    monkeypatch.setattr(codex_chats, "CodexPermissionDialog", Dialog)
    original = frame._codex_work

    def work(action, done):
        # What the list says as the answer is handed to the background.
        seen.append((len(shown), messages_state(frame)))
        return original(action, done)
    monkeypatch.setattr(frame, "_codex_work", work)
    # Away from the list while the request comes (on Linux the hidden list
    # can really have focus).
    monkeypatch.setattr(frame.chat_list, "HasFocus", lambda: False)
    try:
        frame._create_codex_owned(folder, "Asking Copilot", "Run it", provider="copilot")
        assert pump(lambda: _copilot_state(frame) is not None and _copilot_state(frame).requests,
                    timeout=COPILOT_WAIT)
        assert pump(lambda: frame._open.state == "needs you"), frame._open.state
        assert pump(lambda: "needs you" in messages_state(frame)), \
            messages_state(frame)
        monkeypatch.setattr(frame.chat_list, "HasFocus", lambda: True)  # back in the list
        frame.on_answer()
        assert pump(lambda: any(count == 1 for count, _label in seen), timeout=COPILOT_WAIT)
        label = next(label for count, label in seen if count == 1)
        assert "needs you" not in label and label.startswith("working"), label
        assert pump(lambda: _copilot_state(frame).outcome == "completed", timeout=COPILOT_WAIT)
    finally:
        runtime.close()


def _answer_copilot_in_the_list(frame, env, monkeypatch, fail=False, second=False):
    """A Copilot chat asks; Answer allows it with you back in the messages.
    ``fail``: the answer never reaches Copilot (the background work reports
    an error). ``second``: another request is waiting too. Returns the
    runtime (to close) and what the list says once the answer was handled."""
    import dataclasses
    from thechatplace.ui import codex_chats
    runtime, folder = _copilot_window(frame, env, monkeypatch, "ask")
    shown = []

    class Dialog:
        def __init__(self, parent, title, request, detail="", *, chat_rule=None, provider="Codex"):
            shown.append(request)
            self.choice = "allow_once"

        def ShowModal(self):
            return wx.ID_OK

        def Destroy(self):
            pass
    monkeypatch.setattr(codex_chats, "CodexPermissionDialog", Dialog)
    original = frame._codex_work
    handled = []

    def work(action, done):
        if shown and fail:
            done(None, RuntimeError("Copilot has gone"))
            handled.append(True)
            return None
        if shown:
            handled.append(True)
        return original(action, done)
    monkeypatch.setattr(frame, "_codex_work", work)
    monkeypatch.setattr(frame.chat_list, "HasFocus", lambda: False)
    frame._create_codex_owned(folder, "Asking Copilot", "Run it", provider="copilot")
    assert pump(lambda: _copilot_state(frame) is not None and _copilot_state(frame).requests,
                timeout=COPILOT_WAIT)
    assert pump(lambda: "needs you" in messages_state(frame)), \
        messages_state(frame)
    if second:
        state = _copilot_state(frame)
        other = dataclasses.replace(state.requests[0], request_id="other-request")
        frame._codex_states[frame._open.key] = dataclasses.replace(
            state, requests=(*state.requests, other))
    monkeypatch.setattr(frame.chat_list, "HasFocus", lambda: True)  # back in the list
    frame.on_answer()
    assert pump(lambda: handled, timeout=COPILOT_WAIT)
    return runtime, messages_state(frame)


def test_a_runtime_answer_that_fails_puts_needs_you_back(frame, env, monkeypatch):
    """The list said working as the dialog closed; the answer never went, so
    it says needs you again, at once (#596)."""
    runtime, label = _answer_copilot_in_the_list(frame, env, monkeypatch, fail=True)
    try:
        assert "needs you" in label, label
        assert frame._open.state == "needs you"
        assert any("could not be answered" in text for text in env["feedback"])
    finally:
        runtime.close()


def test_a_runtime_chat_with_another_request_waiting_still_needs_you(frame, env, monkeypatch):
    runtime, label = _answer_copilot_in_the_list(frame, env, monkeypatch, second=True)
    try:
        assert "needs you" in label and not label.startswith("working"), label
    finally:
        runtime.close()


def test_stopping_a_copilot_chat_gives_back_its_waiting_message(frame, env, monkeypatch):
    runtime, folder = _copilot_window(frame, env, monkeypatch, "hang")
    try:
        frame._create_codex_owned(folder, "Long Copilot", "Long job", provider="copilot")
        assert pump(lambda: _copilot_state(frame) is not None and _copilot_state(frame).replies,
                    timeout=COPILOT_WAIT)
        frame.reply_text.SetValue("Then this")
        frame.on_send()
        assert pump(lambda: _copilot_state(frame).queued == ("Then this",))
        frame.reply_text.SetValue("Typed later")
        frame.on_stop()
        assert pump(lambda: frame.reply_text.GetValue() == "Then this\n\nTyped later", timeout=COPILOT_WAIT)
        assert pump(lambda: any("back in the message box" in text for text in env["feedback"]))
        # Built from CANCEL_GRACE_SECONDS, not written out by hand.
        assert any("within 15 seconds" in text for text in env["feedback"])
        assert pump(lambda: _copilot_state(frame).outcome == "interrupted", timeout=COPILOT_WAIT)
        assert _received_prompts(env) == ["Long job"]
    finally:
        runtime.close()


def test_a_copilot_refusal_is_said_in_its_own_words(frame, env, monkeypatch):
    runtime, folder = _copilot_window(frame, env, monkeypatch)
    try:
        frame._create_codex_owned(folder, "Refusing Copilot", "", provider="copilot")
        assert pump(lambda: frame._open is not None and frame._open.provider == "copilot"
                    and not frame._codex_preparing, timeout=COPILOT_WAIT)
        env["feedback"].clear()
        frame.reply_text.SetValue("/allow-all on")
        frame.on_send()
        assert pump(lambda: any("starting with /" in text for text in env["feedback"]), timeout=COPILOT_WAIT)
        assert frame.reply_text.GetValue() == "/allow-all on" or "/allow-all on" in frame._codex_drafts.get(
            frame._open.key, "/allow-all on")
        assert _received_prompts(env) == []
        from thechatplace import codex_diagnostics
        # The reason the app wrote goes into the log for bug reports (#464).
        assert codex_diagnostics.last_failure().startswith(
            "Copilot CopilotChatError: Copilot commands starting with /")
    finally:
        runtime.close()


def test_a_copilot_chat_is_reopened_after_a_restart_from_its_record(frame, env, monkeypatch):
    """Kelly's note on #370: preparing goes through another provider too,
    and the runtime is told the chat is the app's only from the record."""
    runtime, folder = _copilot_window(frame, env, monkeypatch)
    try:
        frame._create_codex_owned(folder, "Kept Copilot", "Say hello", provider="copilot")
        assert pump(lambda: _copilot_state(frame) is not None
                    and _copilot_state(frame).outcome == "completed", timeout=COPILOT_WAIT)
        native = frame._open.cli_session_id
    finally:
        runtime.close()
    frame._codex_states.clear()
    frame._open = None
    runtime, _ = _copilot_window(frame, env, monkeypatch)  # a new run: a new runtime
    try:
        record = frame.store.get(native, provider="copilot")
        frame.open_session(record.to_info())
        assert pump(lambda: frame.sessions.owned_action("ready", record), timeout=COPILOT_WAIT)
        frame.reply_text.SetValue("Again")
        frame.on_send()
        sent = pump(lambda: _received_prompts(env)[-1:] == ["Again"]
                    and _copilot_state(frame) is not None
                    and _copilot_state(frame).outcome == "completed", timeout=COPILOT_WAIT)
        # What it saw, so a failure on CI says why (it failed there on macOS
        # and Windows, never locally).
        state = _copilot_state(frame)
        assert sent, (_received_prompts(env), env["feedback"][-6:],
                      state and (state.state, state.turn_id, state.outcome, state.notice,
                                 state.problem, state.queued, state.unsent),
                      frame.reply_text.GetValue(),
                      runtime.ready(native), dict(frame._codex_preparing))
    finally:
        runtime.close()


def test_a_chat_opened_before_its_runtime_was_ready_sends_once_it_is(frame, env, monkeypatch):
    """#430: a reopened chat opened before its runtime had it ready is marked
    as getting ready until the window next looks. A message sent after the
    runtime was ready but before that was refused with "still getting ready";
    in CI, where the runtime is slower, the test above failed so. Here that
    moment is made by hand: ready, still marked, and sent at once."""
    runtime, folder = _copilot_window(frame, env, monkeypatch)
    try:
        frame._create_codex_owned(folder, "Kept Copilot", "Say hello", provider="copilot")
        assert pump(lambda: _copilot_state(frame) is not None
                    and _copilot_state(frame).outcome == "completed", timeout=COPILOT_WAIT)
        native = frame._open.cli_session_id
    finally:
        runtime.close()
    frame._codex_states.clear()
    frame._open = None
    runtime, _ = _copilot_window(frame, env, monkeypatch)
    try:
        record = frame.store.get(native, provider="copilot")
        info = record.to_info()
        frame.open_session(info)
        assert pump(lambda: frame.sessions.owned_action("ready", record), timeout=COPILOT_WAIT)
        frame._codex_preparing[info.key] = frame._open_generation  # as a slow runtime leaves it
        frame.reply_text.SetValue("Again")
        frame.on_send()  # with no event in between to clear the mark
        assert "This Copilot chat is still getting ready." not in env["feedback"]
        assert pump(lambda: _received_prompts(env)[-1:] == ["Again"], timeout=COPILOT_WAIT)
    finally:
        runtime.close()


def test_a_reopened_chat_whose_mode_wasnt_kept_isnt_sent_to_once_ready(frame, env, monkeypatch):
    """#430's check asks the runtime whether a chat being got ready is ready;
    one reopened in another mode than the one chosen for it, which Copilot
    won't switch back, never is (MODE_NOT_KEPT), so a message sent while it
    is still marked, or after, doesn't go (#424)."""
    from thechatplace.providers.copilot_runtime import MODE_NOT_KEPT, PLAN_MODE
    runtime, folder = _copilot_window(frame, env, monkeypatch)
    try:
        frame._create_codex_owned(folder, "Planned Copilot", "Plan it", provider="copilot",
                                  copilot_mode=PLAN_MODE)
        assert pump(lambda: _copilot_state(frame) is not None
                    and _copilot_state(frame).outcome == "completed", timeout=COPILOT_WAIT)
        native = frame._open.cli_session_id
    finally:
        runtime.close()
    frame._codex_states.clear()
    frame._open = None
    runtime, _ = _copilot_window(frame, env, monkeypatch, mode="nomode")
    try:
        record = frame.store.get(native, provider="copilot")
        info = record.to_info()
        frame.open_session(info)
        assert pump(lambda: _copilot_state(frame) is not None
                    and _copilot_state(frame).problem == MODE_NOT_KEPT
                    and info.key not in frame._codex_preparing, timeout=COPILOT_WAIT)
        # Said once, as the chat's opening ends with it still set (an
        # announcement that doesn't interrupt is recorded as feedback).
        assert sum(MODE_NOT_KEPT in text for text in env["feedback"]) == 1
        assert not frame.sessions.owned_action("ready", record)
        frame._codex_preparing[info.key] = frame._open_generation  # as a slow runtime leaves it
        frame.reply_text.SetValue("Again")
        frame.on_send()
        assert env["feedback"][-1] == "This Copilot chat is still getting ready."
        frame._codex_preparing.pop(info.key, None)
        frame.reply_text.SetValue("Again")
        frame.on_send()
        assert pump(lambda: sum("another mode than the one chosen" in text
                                for text in env["feedback"]) == 2, timeout=COPILOT_WAIT)
        assert _received_prompts(env) == ["Plan it"]
    finally:
        runtime.close()


def test_a_reopened_chat_put_back_in_its_mode_says_no_mode_problem(frame, env, monkeypatch):
    """Copilot reopens a plan-mode chat in agent mode ("forgetmode") and
    agrees to switch it back: nothing says it couldn't be switched back
    (#424)."""
    from thechatplace.providers.copilot_runtime import MODE_PROBLEMS, PLAN_MODE
    runtime, folder = _copilot_window(frame, env, monkeypatch)
    try:
        frame._create_codex_owned(folder, "Kept Plan", "Plan it", provider="copilot",
                                  copilot_mode=PLAN_MODE)
        assert pump(lambda: _copilot_state(frame) is not None
                    and _copilot_state(frame).outcome == "completed", timeout=COPILOT_WAIT)
        native = frame._open.cli_session_id
    finally:
        runtime.close()
    frame._codex_states.clear()
    frame._open = None
    runtime, _ = _copilot_window(frame, env, monkeypatch, mode="forgetmode")
    try:
        record = frame.store.get(native, provider="copilot")
        info = record.to_info()
        env["spoken"].clear()
        env["feedback"].clear()
        frame.open_session(info)
        assert pump(lambda: frame.sessions.owned_action("ready", record)
                    and info.key not in frame._codex_preparing, timeout=COPILOT_WAIT)
        pump(lambda: False, timeout=0.3)  # any update still on its way
        assert _copilot_state(frame).mode == PLAN_MODE
        said = env["spoken"] + env["feedback"]
        assert not [text for text in said if any(problem in text for problem in MODE_PROBLEMS)]
        assert not [text for text in said if "Copilot switched to" in text]
    finally:
        runtime.close()


def test_a_copilot_chat_started_elsewhere_stays_read_only(frame, env, monkeypatch):
    runtime, folder = _copilot_window(frame, env, monkeypatch)
    try:
        sessions = platform_paths.copilot_sessions_dir() / "aaaaaaaa-bbbb-cccc-dddd-eeeeeeeeeeee"
        sessions.mkdir(parents=True)
        (sessions / "workspace.yaml").write_text(
            f"id: aaaaaaaa-bbbb-cccc-dddd-eeeeeeeeeeee\ncwd: {folder}\nclient_name: github/cli\n"
            "name: Terminal chat\n", encoding="utf-8")
        (sessions / "events.jsonl").write_text(json.dumps(
            {"type": "user.message", "data": {"content": "Hi"}}) + "\n", encoding="utf-8")
        info = next(i for i in frame.sessions._providers["copilot"].collect().sessions)
        frame.open_session(info)
        assert pump(lambda: frame._chat_loaded and not frame._reader_busy)
        assert not frame.own_reply.IsShown() and "Reply in Copilot CLI" in frame.desktop_note.GetValue()
    finally:
        runtime.close()


def test_chat_permissions_says_when_a_copilot_chat_has_gone(frame, env, monkeypatch):
    from thechatplace.sessions import OWN, SessionInfo
    settle(frame)
    info = SessionInfo(OWN, "copilot:cp", "My Copilot", "C:/w", "cp", provider="copilot")
    monkeypatch.setattr(frame, "_selected_session", lambda: info)
    frame.on_chat_permissions()
    assert env["feedback"][-1] == "This Copilot chat is no longer in The Chat Place."


def test_new_session_offers_copilot_with_its_own_note(frame):
    from thechatplace.ui.dialogs import COPILOT_NOTE, NewSessionDialog
    dialog = NewSessionDialog(frame, "C:/w", providers=("claude", "codex", "copilot"),
                              provider="copilot")
    try:
        assert dialog.provider() == "copilot"
        assert dialog.note.GetValue() == COPILOT_NOTE
        assert not dialog.model.IsEnabled()
        # Agent or plan mode (#352): agent unless plan is chosen.
        assert dialog.mode.IsEnabled() and dialog.mode.GetCount() == 2
        _folder, _title, _mode, _message, model = dialog.values()
        from thechatplace.providers.copilot_runtime import AGENT_MODE, PLAN_MODE
        # Agent is asked for too: Copilot's own default needn't be (#424).
        assert model == "" and dialog.effort() == "" and dialog.copilot_mode() == AGENT_MODE
        dialog.mode.SetSelection(1)
        assert dialog.copilot_mode() == PLAN_MODE
        dialog.provider_choice.SetSelection(0)  # back to Claude: its controls return
        dialog._on_provider()
        assert dialog.model.IsEnabled() and dialog.note.GetValue() != COPILOT_NOTE
    finally:
        dialog.Destroy()


def test_change_permission_mode_switches_a_copilot_chat_to_plan(frame, env, monkeypatch):
    from thechatplace.providers.copilot_runtime import AGENT_MODE, PLAN_MODE, CopilotChatState
    from thechatplace.sessions import OWN, SessionInfo
    settle(frame)
    frame.store.add(OwnSession("cp-p", "Planning Copilot", "C:/w", provider="copilot", started=True))
    info = SessionInfo(OWN, "copilot:cp-p", "Planning Copilot", "C:/w", "cp-p", provider="copilot")
    monkeypatch.setattr(frame, "_selected_session", lambda: info)
    monkeypatch.setattr(frame, "_can_edit", lambda chat: True)
    try:
        frame.on_change_permission_mode()
        assert "isn't open in Copilot yet" in env["feedback"][-1]
        frame._codex_states[info.key] = CopilotChatState("cp-p", "idle", mode=AGENT_MODE)
        asked, calls = [], []

        def change_setting(title, prompt, choices, now, now_label=''):
            asked.append((prompt, [value for value, _label in choices], now))
            return PLAN_MODE
        monkeypatch.setattr(frame, "_change_setting", change_setting)
        recorded = [PLAN_MODE]
        monkeypatch.setattr(frame.sessions, "owned_action",
                            lambda action, record, *args: (calls.append((action, args)),
                                                           recorded[0])[1])
        frame.on_change_permission_mode()
        # Auto is the third choice (#426), and choosing a mode turns it off
        # at once, before the switch goes to Copilot.
        assert asked == [("Mode for Planning Copilot:",
                          [AGENT_MODE, PLAN_MODE, "auto"], AGENT_MODE)]
        assert pump(lambda: calls == [("set_mode", (PLAN_MODE,))]
                    and env["feedback"][-1:] == ["Planning Copilot: plan mode."])
        # What's said is the mode Copilot then reports, not the one asked for.
        recorded[0] = AGENT_MODE
        frame.on_change_permission_mode()
        assert pump(lambda: env["feedback"][-1] == "Copilot didn't switch Planning Copilot to "
                    "plan mode; it's in agent mode.")
    finally:
        frame._codex_states.clear()


def test_change_permission_mode_unblocks_a_chat_plan_mode_was_refused_for(frame, env, monkeypatch):
    """Plan mode refused at the start (PLAN_NOT_SET): choosing agent mode,
    the one the chat is in, isn't "unchanged", so it goes through (#424)."""
    from thechatplace.providers.copilot_runtime import (AGENT_MODE, PLAN_NOT_SET,
                                                         CopilotChatState)
    from thechatplace.sessions import OWN, SessionInfo
    settle(frame)
    frame.store.add(OwnSession("cp-b", "Blocked Copilot", "C:/w", provider="copilot", started=True))
    info = SessionInfo(OWN, "copilot:cp-b", "Blocked Copilot", "C:/w", "cp-b", provider="copilot")
    monkeypatch.setattr(frame, "_selected_session", lambda: info)
    monkeypatch.setattr(frame, "_can_edit", lambda chat: True)
    frame._codex_states[info.key] = CopilotChatState("cp-b", "idle", mode=AGENT_MODE,
                                                     problem=PLAN_NOT_SET)
    nows, calls = [], []

    def change_setting(title, prompt, choices, now, now_label=''):
        nows.append(now)
        # As _change_setting: the current value chosen again is no change.
        return None if now == AGENT_MODE else AGENT_MODE
    monkeypatch.setattr(frame, "_change_setting", change_setting)
    monkeypatch.setattr(frame.sessions, "owned_action",
                        lambda action, record, *args: (calls.append((action, args)), AGENT_MODE)[1])
    try:
        frame.on_change_permission_mode()
        assert nows == [""]
        assert pump(lambda: calls == [("set_mode", (AGENT_MODE,))]
                    and env["feedback"][-1:] == ["Blocked Copilot: agent mode."])
    finally:
        frame._codex_states.clear()


def test_a_real_switch_clears_plan_not_set_in_the_window(frame, env, monkeypatch):
    """With the fake Copilot: plan mode accepted but not confirmed, so the
    chat sends nothing and says why; Change Permission Mode to agent lets
    it send."""
    from thechatplace.providers.copilot_runtime import AGENT_MODE, PLAN_MODE, PLAN_NOT_SET
    runtime, folder = _copilot_window(frame, env, monkeypatch, "keepagent")
    said = []
    real_say = frame._say
    monkeypatch.setattr(frame, "_say", lambda text, **kw: (said.append(text), real_say(text, **kw)))
    try:
        frame._create_codex_owned(folder, "Unconfirmed Plan", "", provider="copilot",
                                  copilot_mode=PLAN_MODE)
        assert pump(lambda: _copilot_state(frame) is not None
                    and _copilot_state(frame).problem == PLAN_NOT_SET, timeout=COPILOT_WAIT)
        assert pump(lambda: any(PLAN_NOT_SET in text for text in said), timeout=COPILOT_WAIT)
        # Opening it tries plan mode again (still unconfirmed); wait for that.
        assert pump(lambda: frame._open is not None and not frame._codex_preparing,
                    timeout=COPILOT_WAIT)
        assert _copilot_state(frame).problem == PLAN_NOT_SET
        info = frame._open
        monkeypatch.setattr(frame, "_selected_session", lambda: info)
        monkeypatch.setattr(frame, "_choose", lambda title, prompt, labels, selection=None, **_: 0)
        frame.on_change_permission_mode()
        assert pump(lambda: _copilot_state(frame).problem == ""
                    and env["feedback"][-1:] == ["Unconfirmed Plan: agent mode."],
                    timeout=COPILOT_WAIT), (_copilot_state(frame).problem, env["feedback"][-3:])
        assert _copilot_state(frame).mode == AGENT_MODE
    finally:
        runtime.close()


def test_a_plan_mode_copilot_chat_says_so_in_its_heading(frame, env, monkeypatch):
    from thechatplace.providers.copilot import chosen_mode
    from thechatplace.providers.copilot_runtime import PLAN_MODE
    runtime, folder = _copilot_window(frame, env, monkeypatch)
    try:
        frame._create_codex_owned(folder, "Planner", "", provider="copilot",
                                  copilot_mode=PLAN_MODE)
        assert pump(lambda: _copilot_state(frame) is not None
                    and _copilot_state(frame).mode == PLAN_MODE, timeout=COPILOT_WAIT)
        assert pump(lambda: frame.session_heading.GetLabel().endswith(", plan mode."),
                    timeout=COPILOT_WAIT)
        # Kept for the next time it's opened (#424).
        assert chosen_mode(frame._open.cli_session_id) == (PLAN_MODE, "")
    finally:
        runtime.close()


def test_copilot_switching_its_own_mode_is_said_once(frame, env, monkeypatch):
    """A switch nobody here asked for (Copilot's current_mode_update) is
    said; one asked for with Change Permission Mode says its own."""
    from thechatplace.providers.copilot_runtime import (AGENT_MODE, MODE_NOT_KEPT, PLAN_MODE,
                                                         CopilotChatState)
    settle(frame)
    frame.store.add(OwnSession("cp-s", "Self Switch", "C:/w", provider="copilot", started=True))
    said = []
    monkeypatch.setattr(frame, "_say", lambda text, **kw: said.append(text))
    try:
        frame._on_owned_update("copilot", CopilotChatState("cp-s", "idle", mode=AGENT_MODE))
        frame._on_owned_update("copilot", CopilotChatState("cp-s", "idle", mode=PLAN_MODE))
        frame._on_owned_update("copilot", CopilotChatState("cp-s", "idle", mode=PLAN_MODE))
        assert [t for t in said if "switched" in t] == [
            "Self Switch: Copilot switched to plan mode."]
        frame._copilot_mode_pending = {"copilot:cp-s"}
        frame._on_owned_update("copilot", CopilotChatState("cp-s", "idle", mode=AGENT_MODE))
        assert len([t for t in said if "switched" in t]) == 1
        frame._copilot_mode_pending = set()
        # Nor while the chat is being opened (it may be switched back), nor
        # with a mode problem, which is said instead.
        frame._codex_preparing["copilot:cp-s"] = 1
        frame._on_owned_update("copilot", CopilotChatState("cp-s", "idle", mode=PLAN_MODE))
        frame._codex_preparing.pop("copilot:cp-s")
        frame._on_owned_update("copilot", CopilotChatState("cp-s", "idle", mode=AGENT_MODE,
                                                           problem=MODE_NOT_KEPT))
        assert len([t for t in said if "switched" in t]) == 1
    finally:
        frame._codex_preparing.pop("copilot:cp-s", None)
        frame._copilot_mode_pending = set()
        frame._codex_states.clear()


def test_new_session_keeps_the_copilot_mode_across_provider_switches(frame):
    from thechatplace.providers.copilot_runtime import PLAN_MODE
    from thechatplace.ui.dialogs import NewSessionDialog
    dialog = NewSessionDialog(frame, "C:/w", providers=("claude", "copilot"), provider="copilot")
    try:
        dialog.mode.SetSelection(1)
        dialog.provider_choice.SetSelection(0)
        dialog._on_provider()
        assert dialog.copilot_mode() == ""
        dialog.provider_choice.SetSelection(1)
        dialog._on_provider()
        assert dialog.mode.GetSelection() == 1 and dialog.copilot_mode() == PLAN_MODE
    finally:
        dialog.Destroy()


def test_a_copilot_chat_for_an_agent_conversation_is_offered_agent_mode_only(frame):
    from thechatplace.providers.copilot_runtime import AGENT_MODE
    from thechatplace.ui.dialogs import NewSessionDialog
    dialog = NewSessionDialog(frame, "C:/w", providers=("copilot",), provider="copilot",
                              copilot_plan=False)
    try:
        assert dialog.mode.GetCount() == 1 and not dialog.mode.IsEnabled()
        assert dialog.copilot_mode() == AGENT_MODE
    finally:
        dialog.Destroy()


def test_continue_here_on_a_copilot_chat_makes_a_copy_with_its_history(frame, env, monkeypatch,
                                                                       tmp_path):
    """#352: Copilot can't copy a chat, so the copy is a new Copilot chat of
    the app's own, and the dialog says what it gets."""
    from thechatplace.sessions import SessionInfo, TERMINAL
    from thechatplace.ui import main_frame as mf
    from thechatplace.ui.dialogs import COPILOT_CONTINUE_NOTE, NewSessionDialog
    settle(frame)
    dialog = NewSessionDialog(frame, str(tmp_path), continue_from="CLI chat",
                              providers=("copilot",), provider="copilot")
    try:
        assert dialog.note.GetValue().startswith(COPILOT_CONTINUE_NOTE)
        # The copy can start in plan mode too (#424).
        assert dialog.mode.IsEnabled() and dialog.mode.GetCount() == 2
    finally:
        dialog.Destroy()
    from thechatplace.providers.copilot_runtime import PLAN_MODE
    info = SessionInfo(TERMINAL, "copilot:cli-1", "CLI chat", str(tmp_path), "cli-1",
                       provider="copilot")
    monkeypatch.setattr(frame, "_selected_session", lambda: info)
    monkeypatch.setattr(frame, "_require_capability", lambda what, chat: True)

    class Answered:
        def __init__(self, *args, **kwargs):
            self.kwargs = kwargs

        def ShowModal(self):
            return wx.ID_OK

        def values(self):
            return str(tmp_path), "CLI chat (continued)", "default", "Carry on", ""

        def copilot_mode(self):
            return PLAN_MODE

        def Destroy(self):
            pass
    monkeypatch.setattr(mf, "NewSessionDialog", Answered)
    made = []
    monkeypatch.setattr(frame, "_create_codex_owned",
                        lambda folder, title, message, **kw: made.append((folder, title, message, kw)))
    frame.on_continue_here()
    assert made == [(str(tmp_path), "CLI chat (continued)", "Carry on",
                     {"source": info, "provider": "copilot", "model": "",
                      "copilot_mode": PLAN_MODE})]


def test_new_session_offers_the_models_copilot_last_offered(frame):
    from thechatplace.ui.dialogs import NewSessionDialog
    offered = (("auto", "Auto (1x)"), ("gpt-mini", "GPT Mini (0.33x)"))
    dialog = NewSessionDialog(frame, "C:/w", providers=("claude", "copilot"), provider="copilot",
                              copilot_models=offered)
    try:
        # Model and Permission mode (agent or plan, #424) are both chosen.
        assert dialog.model.IsEnabled() and dialog.mode.IsEnabled()
        assert list(dialog.model.GetStrings()) == ["Copilot's configured model", "Auto (1x)",
                                                   "GPT Mini (0.33x)"]
        assert dialog.values()[4] == ""  # Copilot's own, unless one is chosen
        dialog.model.SetSelection(2)
        assert dialog.values()[4] == "gpt-mini"
        # Over to Claude and back, the choice is kept.
        dialog.provider_choice.SetSelection(0)
        dialog._on_provider()
        dialog.provider_choice.SetSelection(1)
        dialog._on_provider()
        assert dialog.values()[4] == "gpt-mini"
    finally:
        dialog.Destroy()


def test_change_model_in_a_copilot_chat(frame, env, monkeypatch):
    from thechatplace.providers.copilot_runtime import CopilotChatState
    from thechatplace.sessions import OWN, SessionInfo
    settle(frame)
    frame.store.add(OwnSession("cp-m", "Model Copilot", "C:/w", provider="copilot", started=True))
    info = SessionInfo(OWN, "copilot:cp-m", "Model Copilot", "C:/w", "cp-m", provider="copilot")
    monkeypatch.setattr(frame, "_selected_session", lambda: info)
    monkeypatch.setattr(frame, "_can_edit", lambda chat: True)
    # Not open in Copilot yet: its models aren't known.
    frame.on_change_model()
    assert "isn't open in Copilot yet" in env["feedback"][-1]
    frame._codex_states[info.key] = CopilotChatState(
        "cp-m", "idle", model="auto",
        models=(("auto", "Auto (1x)"), ("gpt-mini", "GPT Mini (0.33x)")))
    asked, calls = [], []

    def change_setting(title, prompt, choices, now, now_label=''):
        asked.append((prompt, tuple(choices), now))
        return "gpt-mini"
    monkeypatch.setattr(frame, "_change_setting", change_setting)
    monkeypatch.setattr(frame.sessions, "owned_action",
                        lambda action, record, *args: calls.append((action, args)))
    frame.on_change_model()
    assert asked == [("Model for Model Copilot:",
                      (("auto", "Auto (1x)"), ("gpt-mini", "GPT Mini (0.33x)")), "auto")]
    assert pump(lambda: calls == [("set_model", ("gpt-mini",))] and env["feedback"][-1] ==
                "Model Copilot now uses GPT Mini (0.33x), from its next turn.")
    frame._codex_states.clear()


def test_auto_in_a_copilot_chat_comes_with_a_warning(frame, env, monkeypatch):
    from thechatplace.providers.copilot_runtime import AGENT_MODE, PLAN_MODE, CopilotChatState
    from thechatplace.sessions import OWN, SessionInfo
    from thechatplace.ui import codex_chats
    from thechatplace.ui.dialogs import COPILOT_AUTO
    settle(frame)
    frame.store.add(OwnSession("cp-f", "Auto Copilot", "C:/w", provider="copilot", started=True))
    info = SessionInfo(OWN, "copilot:cp-f", "Auto Copilot", "C:/w", "cp-f", provider="copilot")
    monkeypatch.setattr(frame, "_selected_session", lambda: info)
    monkeypatch.setattr(frame, "_can_edit", lambda chat: True)
    frame._codex_states[info.key] = CopilotChatState("cp-f", "idle", mode=PLAN_MODE)
    monkeypatch.setattr(frame, "_change_setting", lambda title, prompt, choices, now, now_label='': COPILOT_AUTO)
    calls, warned = [], []
    # Copilot confirms the mode asked for (#424 says what it reports).
    monkeypatch.setattr(frame.sessions, "owned_action",
                        lambda action, record, *args: (calls.append((action, args)),
                                                       AGENT_MODE)[1])
    # Declined: nothing changes.
    monkeypatch.setattr(codex_chats.wx, "MessageBox",
                        lambda text, *a, **k: warned.append(text) or wx.NO)
    frame.on_change_permission_mode()
    assert "C:/w" in warned[-1] and "not a lock" in warned[-1] and ".git" in warned[-1]
    assert calls == [] and env["feedback"][-1] == "Auto Copilot still asks before Copilot acts."
    # Accepted: agent mode first, then on.
    monkeypatch.setattr(codex_chats.wx, "MessageBox", lambda text, *a, **k: wx.YES)
    frame.on_change_permission_mode()
    assert pump(lambda: calls == [("set_mode", (AGENT_MODE,)), ("set_auto", (True,))]
                and env["feedback"][-1].startswith("Auto Copilot: Auto. It reads"))
    # Each request answered for you goes on the status bar, with what allowed it.
    statuses = []
    monkeypatch.setattr(frame, "_status", lambda text: statuses.append(text))
    frame._on_owned_update("copilot", CopilotChatState(
        "cp-f", "working", "1", "inProgress", mode=AGENT_MODE, auto=True,
        auto_allowed=((1, "Command: Get-Item notes.txt"),)))
    frame._on_owned_update("copilot", CopilotChatState(
        "cp-f", "working", "1", "inProgress", mode=AGENT_MODE, auto=True,
        auto_allowed=((1, "Command: Get-Item notes.txt"),
                      (2, "Command: npm test (your rule)"))))
    assert [t for t in statuses if "allowed for you" in t] == [
        "Auto Copilot: allowed for you: Command: Get-Item notes.txt",
        "Auto Copilot: allowed for you: Command: npm test (your rule)"]
    # Already in Auto, choosing it again asks no second time.
    warned.clear()
    frame._codex_states[info.key] = CopilotChatState("cp-f", "idle", mode=AGENT_MODE, auto=True)
    monkeypatch.setattr(codex_chats.wx, "MessageBox",
                        lambda text, *a, **k: warned.append(text) or wx.NO)
    frame.on_change_permission_mode()
    assert warned == []
    pump(lambda: not getattr(frame, "_copilot_mode_pending", set()))
    frame._codex_states.clear()


def test_a_failed_copilot_model_switch_is_said(frame, env, monkeypatch):
    from thechatplace.providers.copilot_runtime import CopilotChatError, CopilotChatState
    from thechatplace.sessions import OWN, SessionInfo
    settle(frame)
    frame.store.add(OwnSession("cp-f", "Failing Copilot", "C:/w", provider="copilot", started=True))
    info = SessionInfo(OWN, "copilot:cp-f", "Failing Copilot", "C:/w", "cp-f", provider="copilot")
    monkeypatch.setattr(frame, "_selected_session", lambda: info)
    monkeypatch.setattr(frame, "_can_edit", lambda chat: True)
    frame._codex_states[info.key] = CopilotChatState(
        "cp-f", "idle", model="auto",
        models=(("auto", "Auto (1x)"), ("gpt-mini", "GPT Mini (0.33x)")))
    monkeypatch.setattr(frame, "_change_setting", lambda *a, **k: "gpt-mini")

    def refuse(action, record, *args):
        raise CopilotChatError("Copilot couldn't switch to that model.")
    monkeypatch.setattr(frame.sessions, "owned_action", refuse)
    env["feedback"].clear()
    try:
        frame.on_change_model()
        assert pump(lambda: env["feedback"] == ["Copilot couldn't switch to that model."])
    finally:
        frame._codex_states.clear()


def test_change_model_says_copilot_isnt_available_for_a_chat_started_here(frame, env, monkeypatch):
    """Started here, but Copilot isn't running here now: not "wasn't started
    in The Chat Place" (#422 review)."""
    from thechatplace.sessions import OWN, SessionInfo
    settle(frame)
    frame.store.add(OwnSession("cp-u", "Offline Copilot", "C:/w", provider="copilot", started=True))
    owned = SessionInfo(OWN, "copilot:cp-u", "Offline Copilot", "C:/w", "cp-u", provider="copilot")
    monkeypatch.setattr(frame, "_selected_session", lambda: owned)
    monkeypatch.setattr(frame, "_can_edit", lambda chat: False)
    frame.on_change_model()
    assert env["feedback"][-1] == ("Copilot isn't available here now, so Offline Copilot is "
                                   "read-only and its model can't be changed.")
    foreign = SessionInfo("copilot", "copilot:cp-x", "Their Copilot", "C:/w", "cp-x",
                          provider="copilot")
    monkeypatch.setattr(frame, "_selected_session", lambda: foreign)
    frame.on_change_model()
    assert "wasn't started in The Chat Place" in env["feedback"][-1]


def test_new_session_starts_a_copilot_chat_on_the_model_chosen(frame, env, monkeypatch):
    """New Session's Model reaches Copilot before anything is sent, and the
    chat's heading then says it."""
    from thechatplace.ui import main_frame
    runtime, folder = _copilot_window(frame, env, monkeypatch)
    given = {}

    class Dialog:
        def __init__(self, *a, **k):
            given.update(k)

        def ShowModal(self):
            return wx.ID_OK

        def values(self):
            return folder, "Chosen Copilot", "auto", "", "gpt-mini"

        def effort(self):
            return ""

        def provider(self):
            return "copilot"

        def Destroy(self):
            pass
    monkeypatch.setattr(main_frame, "NewSessionDialog", Dialog)
    try:
        frame.on_new_session()
        assert pump(lambda: _copilot_state(frame) is not None
                    and _copilot_state(frame).model == "gpt-mini", timeout=COPILOT_WAIT)
        assert "copilot" in given["providers"] and given["copilot_models"] == ()
        sent = [json.loads(line) for line in (env["tmp"] / "copilot-received.jsonl").read_text(
            encoding="utf-8").splitlines()]
        assert [m["params"]["value"] for m in sent
                if m.get("method") == "session/set_config_option"] == ["gpt-mini"]
        assert pump(lambda: frame.session_heading.GetLabel().endswith(
            "Copilot chat on GPT Mini (0.33x)."), timeout=COPILOT_WAIT)
        # The next New Session offers what this chat was offered.
        assert [value for value, _label in frame._copilot_models()] == [
            "auto", "gpt-test", "gpt-mini"]
    finally:
        runtime.close()


def test_a_model_copilot_wont_switch_a_new_chat_to_is_said_once(frame, env, monkeypatch):
    """#422 review: Copilot's refusal arrives before the window has the new
    chat's record, so it's said once the record is stored, and only once."""
    runtime, folder = _copilot_window(frame, env, monkeypatch, "nomodel")
    said = []
    real_say = frame._say
    monkeypatch.setattr(frame, "_say", lambda text, **kw: (said.append(text), real_say(text, **kw)))
    try:
        frame._create_codex_owned(folder, "Refused Model", "", provider="copilot",
                                  model="gpt-test")
        assert pump(lambda: any("couldn't switch this chat" in text for text in said),
                    timeout=COPILOT_WAIT)
        assert pump(lambda: frame._open is not None and not frame._codex_preparing,
                    timeout=COPILOT_WAIT)
        pump(lambda: False, timeout=1)  # let any later updates arrive
        notices = [text for text in said if "couldn't switch this chat" in text]
        assert notices == ["Refused Model: Copilot couldn't switch this chat to the model "
                           "chosen, so it uses Copilot's own. Chat, Chat Settings, Change Model "
                           "chooses another."]
        assert _copilot_state(frame).model == "auto"
    finally:
        runtime.close()


def test_leaving_auto_says_so_and_the_heading_says_auto(frame, env, monkeypatch):
    """The reviews of #426: turning Auto off says so on every outcome, a
    second switch waits for the first, and the heading says the chat is in
    Auto."""
    from thechatplace.providers.copilot_runtime import AGENT_MODE, PLAN_MODE, CopilotChatState
    from thechatplace.sessions import OWN, SessionInfo
    settle(frame)
    frame.store.add(OwnSession("cp-o", "Off Copilot", "C:/w", provider="copilot", started=True))
    info = SessionInfo(OWN, "copilot:cp-o", "Off Copilot", "C:/w", "cp-o", provider="copilot")
    monkeypatch.setattr(frame, "_selected_session", lambda: info)
    monkeypatch.setattr(frame, "_can_edit", lambda chat: True)
    frame._codex_states[info.key] = CopilotChatState("cp-o", "idle", mode=AGENT_MODE, auto=True)
    try:
        monkeypatch.setattr(frame, "_open", info)
        frame._update_heading()
        heading = getattr(frame.session_heading, "text", "") or frame.session_heading.GetLabel()
        assert ", Auto." in heading
        # Off to plan mode: it says the chat is no longer in Auto.
        calls = []
        monkeypatch.setattr(frame, "_change_setting", lambda *a, **k: PLAN_MODE)
        monkeypatch.setattr(frame.sessions, "owned_action",
                            lambda action, record, *args: (calls.append((action, args)),
                                                           PLAN_MODE)[1])
        frame.on_change_permission_mode()
        # A second switch while the first is on its way waits.
        frame.on_change_permission_mode()
        assert "still being switched" in env["feedback"][-1]
        assert pump(lambda: env["feedback"][-1] == "Off Copilot: plan mode. Auto is off; "
                    "Copilot asks before it acts.")
        assert calls == [("set_auto", (False,)), ("set_mode", (PLAN_MODE,))]
    finally:
        frame._codex_states.clear()


def test_chat_permissions_lists_a_copilot_chats_commands_and_removes_one(frame, env, monkeypatch):
    """#426: the commands allowed for a Copilot chat are rows to read and
    remove; what was answered for you, and your rules, are in the note."""
    from thechatplace.providers.copilot_auto_store import Kept
    from thechatplace.providers.copilot_runtime import AGENT_MODE, CopilotChatState
    from thechatplace.sessions import OWN, SessionInfo
    settle(frame)
    frame.store.add(OwnSession("cp-p", "Kept Copilot", "C:/w", provider="copilot", started=True))
    info = SessionInfo(OWN, "copilot:cp-p", "Kept Copilot", "C:/w", "cp-p", provider="copilot")
    monkeypatch.setattr(frame, "_selected_session", lambda: info)
    frame._codex_states[info.key] = CopilotChatState(
        "cp-p", "idle", mode=AGENT_MODE, auto=True,
        auto_allowed=((1, "Command: Get-Item notes.txt"), (2, "File change: C:/w/a.txt")))
    kept = [Kept("npm test", 0), Kept("npm run build", 0)]
    calls = []

    def owned_action(action, record, *args):
        calls.append((action, args))
        if action == "remove_chat_rule":
            kept[:] = [k for k in kept if k.command != args[0]]
        return tuple(kept)
    monkeypatch.setattr(frame.sessions, "owned_action", owned_action)
    try:
        def drive(dialog):
            assert pump(lambda: dialog.loaded)
            rows = list(dialog.list.GetStrings())
            mode = dialog.mode.GetValue()
            note = dialog.note.GetValue()
            dialog.list.SetSelection(0)
            _permission_delete_key(dialog)
            assert pump(lambda: dialog.list.GetCount() == 1)
            return rows, mode, note, list(dialog.list.GetStrings())
        (rows, mode, note, after), asked = _chat_permissions(frame, monkeypatch, drive, [wx.YES])
        assert rows == ["Exactly this command: npm test. Allowed: time not recorded.",
                        "Exactly this command: npm run build. Allowed: time not recorded."]
        assert mode.startswith("Auto")
        assert "copilot-rules.json" in note
        assert "File change: C:/w/a.txt\nCommand: Get-Item notes.txt" in note  # newest first
        assert after == ["Exactly this command: npm run build. Allowed: time not recorded."]
        assert ("remove_chat_rule", ("npm test",)) in calls
    finally:
        frame._codex_states.clear()


def test_allow_for_this_chat_is_offered_for_a_copilot_command(frame, env, monkeypatch):
    """#426: Answer offers Allow for This Chat for a Copilot command the
    provider says can be kept, and sends allow_for_chat when it's chosen."""
    from thechatplace.providers.copilot_auto_store import Kept
    from thechatplace.providers.copilot_runtime import (AGENT_MODE, COMMAND, CopilotChatState,
                                                         CopilotRequest)
    from thechatplace.sessions import OWN, SessionInfo
    from thechatplace.ui import codex_chats
    settle(frame)
    frame.store.add(OwnSession("cp-a", "Asking Copilot", "C:/w", provider="copilot", started=True))
    info = SessionInfo(OWN, "copilot:cp-a", "Asking Copilot", "C:/w", "cp-a", provider="copilot")
    request = CopilotRequest("perm-1", COMMAND, "call-1", title="Run a command",
                             command="npm test", choices=(("allow_once", "allow_once"),
                                                          ("reject_once", "reject_once")))
    state = CopilotChatState("cp-a", "needs_you", "1", "inProgress", mode=AGENT_MODE,
                             requests=(request,))
    frame._codex_states[info.key] = state
    calls, shown = [], []

    def owned_action(action, record, *args):
        calls.append(action)
        return Kept("npm test") if action == "chat_rule_candidate" else None
    monkeypatch.setattr(frame.sessions, "owned_action", owned_action)

    class Choosing(codex_chats.CodexPermissionDialog):
        def ShowModal(self):
            shown.append((self.chat_rule_button is not None
                          and self.chat_rule_button.IsEnabled(),
                          self.request_text.GetValue()))
            self.choice = "tcp_chat_rule"
            return wx.ID_OK
    monkeypatch.setattr(codex_chats, "CodexPermissionDialog", Choosing)
    try:
        frame._answer_codex_owned(info, state)
        assert pump(lambda: "allow_for_chat" in calls)
        assert shown and shown[0][0], "Allow for This Chat is there and enabled"
        assert "exactly this command: npm test" in shown[0][1]
        assert pump(lambda: env["feedback"][-1] == "Approval kept for this chat and answer "
                    "sent to Copilot.")
    finally:
        frame._codex_states.clear()


def test_auto_isnt_offered_where_copilot_is_managed(frame, env, monkeypatch):
    from thechatplace.providers.copilot_runtime import AGENT_MODE, CopilotChatState
    from thechatplace.sessions import OWN, SessionInfo
    settle(frame)
    frame.store.add(OwnSession("cp-m2", "Managed Copilot", "C:/w", provider="copilot", started=True))
    info = SessionInfo(OWN, "copilot:cp-m2", "Managed Copilot", "C:/w", "cp-m2", provider="copilot")
    monkeypatch.setattr(frame, "_selected_session", lambda: info)
    monkeypatch.setattr(frame, "_can_edit", lambda chat: True)
    monkeypatch.setattr(platform_paths, "copilot_policy_texts", lambda: [("org.json", "{}")])
    frame._codex_states[info.key] = CopilotChatState("cp-m2", "idle", mode=AGENT_MODE)
    offered = []
    monkeypatch.setattr(frame, "_change_setting",
                        lambda title, prompt, choices, now, now_label='': offered.append(
                            [value for value, _label in choices]))
    try:
        frame.on_change_permission_mode()
        assert offered and "auto" not in offered[-1]
    finally:
        frame._codex_states.clear()


def test_copilot_is_offered_only_once_its_cli_is_installed(frame, env, monkeypatch):
    from thechatplace.providers.claude import ClaudeConversations
    from thechatplace.providers.copilot import CopilotProvider
    from thechatplace.session_controller import SessionController
    from types import SimpleNamespace
    settle(frame)
    frame.sessions = SessionController([ClaudeConversations(), CopilotProvider(
        runtime=SimpleNamespace(close=lambda: None, known=lambda: []))])
    assert not frame.sessions.can_create("copilot")  # fake_env: no Copilot CLI here
    monkeypatch.setattr(platform_paths, "find_copilot", lambda *a, **kw: "C:/synthetic/copilot.exe")
    assert frame.sessions.can_create("copilot")


def test_the_copilot_permission_dialog_defaults_to_deny(frame):
    from thechatplace.providers.copilot_runtime import CopilotRequest
    from thechatplace.ui.dialogs import CodexPermissionDialog
    request = CopilotRequest.decode(1, {"toolCall": {"kind": "execute", "title": "Run",
                                                     "rawInput": {"command": "echo synthetic"}},
        "options": [{"optionId": "a", "kind": "allow_once"}, {"optionId": "r", "kind": "reject_once"}]})
    dialog = CodexPermissionDialog(frame, "Owned", request, provider="Copilot")
    try:
        assert dialog.GetTitle() == "Copilot needs permission: Owned"
        assert dialog.allow is dialog.buttons["allow_once"] and dialog.allow.IsEnabled()
        assert dialog.buttons["reject_once"].IsThisEnabled()
        assert dialog.GetDefaultItem() is dialog.buttons["reject_once"]  # Enter denies
    finally:
        dialog.Destroy()
    empty = CopilotRequest.decode(2, {"toolCall": {"kind": "execute", "rawInput": {}},
        "options": [{"optionId": "a", "kind": "allow_once"}, {"optionId": "r", "kind": "reject_once"}]})
    dialog = CodexPermissionDialog(frame, "Owned", empty, provider="Copilot")
    try:
        assert not dialog.allow.IsEnabled()  # nothing to review, nothing to allow
    finally:
        dialog.Destroy()


def test_a_copilot_chats_unsent_message_comes_back_once(frame, env, monkeypatch):
    """The review of the window PR: unsent text is in one update only, so
    later updates (a reopen, Copilot exiting) don't add it to the draft again."""
    runtime, folder = _copilot_window(frame, env, monkeypatch, "flip")
    try:
        frame._create_codex_owned(folder, "Flipping Copilot", "First", provider="copilot")
        assert pump(lambda: _copilot_state(frame) is not None
                    and _copilot_state(frame).outcome == "inProgress", timeout=COPILOT_WAIT)
        frame.reply_text.SetValue("Second")
        frame.on_send()
        assert pump(lambda: _copilot_state(frame).outcome not in ("", "inProgress"), timeout=COPILOT_WAIT)
        assert pump(lambda: frame.reply_text.GetValue() == "Second")
        chat = runtime._chats[frame._open.cli_session_id]
        runtime._notify(chat)  # any later update
        runtime._notify(chat)
        pump(lambda: False, timeout=0.5)
        assert frame.reply_text.GetValue() == "Second"
        assert runtime.snapshot(chat.native_id).unsent == ("Second",)  # still there to read
    finally:
        runtime.close()


def test_a_copilot_chat_with_no_messages_yet_is_still_opened(frame, env, monkeypatch):
    """Copilot writes no log until a chat's first message: after a restart
    such a chat still gets ready, rather than waiting for ever."""
    runtime, folder = _copilot_window(frame, env, monkeypatch)
    try:
        frame._create_codex_owned(folder, "Empty Copilot", "", provider="copilot")
        assert pump(lambda: frame._open is not None and frame._open.provider == "copilot"
                    and not frame._codex_preparing, timeout=COPILOT_WAIT)
        native = frame._open.cli_session_id
    finally:
        runtime.close()
    frame._codex_states.clear()
    frame._open = None
    runtime, _ = _copilot_window(frame, env, monkeypatch)
    try:
        record = frame.store.get(native, provider="copilot")
        frame.open_session(record.to_info())
        assert pump(lambda: frame.sessions.owned_action("ready", record)
                    and not frame._codex_preparing, timeout=COPILOT_WAIT)
    finally:
        runtime.close()


def test_stop_on_a_copilot_chat_with_nothing_running_says_so(frame, env, monkeypatch):
    """Kelly's review of #386: Stop asks the runtime even when the window's
    state says the turn is over. That state can lag: with messages queued,
    the finished turn reaches the window before the next one's start does."""
    from thechatplace.providers.copilot_runtime import CopilotChatState, Stopped
    from thechatplace.sessions import OWN, SessionInfo
    settle(frame)
    frame.store.add(OwnSession("cp-idle", "Idle Copilot", "C:/w", provider="copilot", started=True))
    info = SessionInfo(OWN, "copilot:cp-idle", "Idle Copilot", "C:/w", "cp-idle", provider="copilot")
    frame._codex_states[info.key] = CopilotChatState("cp-idle", "idle", "1", "completed")
    calls = []

    def owned_action(action, record, *args):
        calls.append(action)
        return Stopped()
    monkeypatch.setattr(frame.sessions, "owned_action", owned_action)
    frame._stop_codex_owned(info)
    assert pump(lambda: calls == ["stop"] and any(
        t == "Idle Copilot: Copilot isn't answering, so there's nothing to stop." for t in env["feedback"]))
    frame._codex_states.clear()


def test_copilot_chats_are_offered_as_reply_targets(frame, monkeypatch):
    """A reply can go into a Copilot chat started here (#369)."""
    from thechatplace import relay
    from thechatplace.sessions import OWN, SessionInfo
    from thechatplace.ui import relay_chats
    settle(frame)
    source = SessionInfo(OWN, "own:a", "Source", "C:/w", "a")
    copilot = SessionInfo(OWN, "copilot:b", "Copilot target", "C:/w", "b", provider="copilot")
    claude = SessionInfo(OWN, "own:c", "Claude target", "C:/w", "c")
    frame._open, frame._chat_loaded = source, True
    monkeypatch.setattr(relay, "reply_to_send", lambda messages, selected: object())
    monkeypatch.setattr(frame, "_can_edit", lambda chat: True)
    monkeypatch.setattr(frame._snapshot, "sessions", [source, copilot, claude])
    offered = []

    class Dialog:
        def __init__(self, parent, title, choices, *args, **kwargs):
            offered.extend(choices)

        def ShowModal(self):
            return wx.ID_CANCEL

        def Destroy(self):
            pass
    monkeypatch.setattr(relay_chats, "RelayDialog", Dialog)
    monkeypatch.setattr(relay, "message_text", lambda message, title: "text")
    monkeypatch.setattr(relay, "describe", lambda target: target.title)
    frame.on_send_reply_to()
    # New chats of each provider may follow (#378).
    assert offered[:2] == ["Copilot target", "Claude target"]


def test_the_messages_lists_name_is_only_its_label_and_its_state_is_its_description(
        frame, monkeypatch):
    """#870: the list's name is "Messages in <chat>" and nothing else, so it
    never changes under you. JAWS showed each new name ("Messages in …
    (idle, on Copilot)") on the braille display in place of the reply
    (#372); held back while you were in the list, the name said "working"
    long after the reply (0.6.7 bld01's acceptance test) or "idle" through a
    whole turn, and JAWS read the old one (bld04's). The state is the list's
    description, changed whenever it changes, in the list or out of it, and
    the name is made again only for another chat or a new title."""
    import dataclasses
    from thechatplace.ui import main_frame
    settle(frame)
    owned = next(info for info in frame._snapshot.sessions if info.is_own)
    frame._open = dataclasses.replace(owned, state="idle", detail="")
    frame._update_messages_label()
    name = f"Messages in {owned.title}"
    assert frame.chat_list.GetName() == name
    assert frame.messages_label.GetLabelText() == f"{name}:"
    assert messages_state(frame).startswith("idle")
    named = []
    real = main_frame.set_accessible_name
    monkeypatch.setattr(main_frame, "set_accessible_name",
                        lambda control, label, *a, **k: (named.append(label),
                                                         real(control, label, *a, **k)))
    labelled = []
    set_label = frame.messages_label.SetLabel
    monkeypatch.setattr(frame.messages_label, "SetLabel",
                        lambda text: (labelled.append(text), set_label(text)))
    # In the list or out of it, through a turn and its end.
    for in_list in (True, False):
        monkeypatch.setattr(frame.chat_list, "HasFocus", lambda: in_list)
        for state, detail, heard in (("working", "", "working"),
                                     ("working", "running Bash", "working: running Bash"),
                                     ("needs you", "Pick a name", "needs you: Pick a name"),
                                     ("idle", "", "idle")):
            frame._open.state, frame._open.detail = state, detail
            frame._update_messages_label()
            assert messages_state(frame).startswith(heard), (in_list, messages_state(frame))
            assert frame.chat_list.GetName() == name
            assert frame.messages_label.GetLabelText() == f"{name}:"
    # A snapshot behind the app's own turn changes nothing in the name either.
    monkeypatch.setattr(frame, "_chat_still_writing", lambda: True)
    frame._update_messages_label()
    assert named == [] and labelled == []  # never named again, so no name change to say
    # Leaving the list puts nothing back: no name was held.
    left = wx.FocusEvent(wx.wxEVT_KILL_FOCUS, frame.chat_list.GetId())
    left.SetEventObject(frame.chat_list)
    frame.chat_list.GetEventHandler().ProcessEvent(left)
    assert named == [] and messages_state(frame).startswith("idle")
    # Another chat: named at once, even with you in the list.
    monkeypatch.setattr(frame.chat_list, "HasFocus", lambda: True)
    frame._open = dataclasses.replace(owned, key="own:other", title="Another chat",
                                      state="working", detail="")
    frame._update_messages_label()
    assert named == ["Messages in Another chat"]
    assert frame.chat_list.GetName() == "Messages in Another chat"
    assert messages_state(frame).startswith("working")


@msaa
def test_the_messages_lists_state_is_msaas_description_not_its_name(frame, monkeypatch):
    """What a screen reader is given on Windows (#870): accName is the
    label, accDescription the state, asked for each time, so it's right
    whenever it's read and no event is needed to say it changed."""
    import dataclasses
    settle(frame)
    owned = next(info for info in frame._snapshot.sessions if info.is_own)
    frame._open = dataclasses.replace(owned, state="working", detail="")
    frame._update_messages_label()
    accessible = frame.chat_list._hub_accessible
    assert accessible.GetName(0) == (wx.ACC_OK, f"Messages in {owned.title}")
    status, described = accessible.GetDescription(0)
    assert status == wx.ACC_OK and described == messages_state(frame)
    assert _platform_description(frame, frame.chat_list) == described
    assert described.startswith("working") and owned.title not in described
    events = []
    monkeypatch.setattr(wx.Accessible, "NotifyEvent",
                        staticmethod(lambda *args: events.append(args)))
    frame._open.state = "idle"
    frame._update_messages_label()
    assert accessible.GetDescription(0)[1].startswith("idle")
    assert accessible.GetName(0) == (wx.ACC_OK, f"Messages in {owned.title}")
    assert events == []
    # A row's description is still its own, never the list's state.
    assert accessible.GetDescription(1) == (wx.ACC_NOT_IMPLEMENTED, "")
    # With no chat, nothing is left of the last one's state.
    frame._show_no_session()
    assert accessible.GetDescription(0) == (wx.ACC_NOT_IMPLEMENTED, "")
    assert _platform_description(frame, frame.chat_list) == ""
    assert accessible.GetName(0) == (wx.ACC_OK, "Messages")


@atk
def test_the_messages_lists_state_is_orcas_description_made_as_focus_arrives(frame, monkeypatch):
    """Linux (#870): the ATK description, where Orca reads it after the name.
    ATK tells Orca of a new one itself, so it isn't made on the list you're
    in: it waits for focus to arrive there again."""
    import dataclasses
    from thechatplace.ui import gtk_a11y
    settle(frame)
    owned = next(info for info in frame._snapshot.sessions if info.is_own)
    monkeypatch.setattr(wx.Window, "FindFocus", staticmethod(lambda: frame.session_list))
    frame._open = dataclasses.replace(owned, state="working", detail="")
    frame._update_messages_label()
    assert gtk_a11y.get_label(frame.chat_list) == f"Messages in {owned.title}"
    assert _platform_description(frame, frame.chat_list).startswith("working")
    monkeypatch.setattr(wx.Window, "FindFocus", staticmethod(lambda: frame.chat_list))
    frame._open.state = "idle"
    frame._update_messages_label()
    assert messages_state(frame).startswith("idle")
    assert _platform_description(frame, frame.chat_list).startswith("working")  # not under you
    arrived = wx.FocusEvent(wx.wxEVT_SET_FOCUS, frame.chat_list.GetId())
    arrived.SetEventObject(frame.chat_list)
    frame.chat_list.GetEventHandler().ProcessEvent(arrived)
    assert _platform_description(frame, frame.chat_list).startswith("idle")
    assert gtk_a11y.get_label(frame.chat_list) == f"Messages in {owned.title}"
    # Never set to what it already is: ATK reports every set as a change.
    sets = []
    real = gtk_a11y.set_description
    monkeypatch.setattr(gtk_a11y, "set_description",
                        lambda window, text: (sets.append(text), real(window, text))[1])
    frame._update_messages_label()
    frame.chat_list.GetEventHandler().ProcessEvent(arrived)
    assert sets == []
    # Another chat in the list you're in (opened from Express, or Express
    # itself with Ctrl+4: the focus never moves): its state at once, not the
    # last chat's until you leave and come back (#870's review).
    frame._open = dataclasses.replace(owned, key="own:other", title="Another chat",
                                      state="working", detail="")
    frame._update_messages_label()
    assert gtk_a11y.get_label(frame.chat_list) == "Messages in Another chat"
    assert _platform_description(frame, frame.chat_list).startswith("working")
    assert len(sets) == 1
    frame._set_messages_label("Messages in Express")  # as Express names it
    assert _platform_description(frame, frame.chat_list) == ""
    frame._show_no_session()
    assert _platform_description(frame, frame.chat_list) == ""
    assert len(sets) == 2


def test_a_runtime_chats_status_isnt_rewritten_on_every_tick(frame, monkeypatch):
    """JAWS showed "Messages in …" and part of a message in braille, now and
    then, while arrowing through an idle Copilot chat: the turn status was
    set again on every tick, as a name change, though it hadn't changed."""
    from thechatplace.providers.copilot_runtime import CopilotChatState
    from thechatplace.sessions import OWN, SessionInfo
    settle(frame)
    frame.store.add(OwnSession("cp-tick", "Ticking Copilot", "C:/w", provider="copilot", started=True))
    info = SessionInfo(OWN, "copilot:cp-tick", "Ticking Copilot", "C:/w", "cp-tick", provider="copilot")
    monkeypatch.setattr(frame, "_open", info)
    monkeypatch.setattr(frame, "_can_edit", lambda chat: True)
    frame._codex_states[info.key] = CopilotChatState("cp-tick", "idle", "1", "completed")
    frame._update_send_state()
    assert frame.turn_status.GetLabelText() == "Ready."
    set_calls = []
    real = frame.turn_status.SetLabelText
    monkeypatch.setattr(frame.turn_status, "SetLabelText",
                        lambda text: (set_calls.append(text), real(text)))
    for _ in range(5):
        frame._update_send_state()
    assert set_calls == []
    frame._codex_states.clear()


def test_the_lists_state_goes_when_the_chat_is_unloaded(frame, monkeypatch):
    """With no chat open the list is "Messages", and says nothing of the
    last chat's state (#870), in the list or out of it."""
    import dataclasses
    settle(frame)
    owned = next(info for info in frame._snapshot.sessions if info.is_own)
    frame._open = dataclasses.replace(owned, state="working", detail="running Bash")
    frame._update_messages_label()
    assert messages_state(frame).startswith("working: running Bash")
    monkeypatch.setattr(frame.chat_list, "HasFocus", lambda: True)
    frame._show_no_session()
    assert frame.messages_label.GetLabel() == "&Messages:"
    assert frame.chat_list.GetName() == "Messages"
    assert messages_state(frame) == ""


def test_both_replies_are_announced_when_a_message_waited(frame, env, monkeypatch):
    """Kelly's review of #372: a turn that ends with a message waiting is
    announced before the next one starts, so each reply is said once, in order."""
    runtime, folder = _copilot_window(frame, env, monkeypatch, "slow")
    said = []
    real_say = frame._say
    monkeypatch.setattr(frame, "_say", lambda text, **kw: (said.append(text), real_say(text, **kw)))
    try:
        frame._create_codex_owned(folder, "Two turns", "First", provider="copilot")
        assert pump(lambda: _copilot_state(frame) is not None
                    and _copilot_state(frame).outcome == "inProgress", timeout=COPILOT_WAIT)
        frame.reply_text.SetValue("Second")
        frame.on_send()
        assert pump(lambda: _copilot_state(frame).turn_id == "2"
                    and _copilot_state(frame).outcome == "completed", timeout=COPILOT_WAIT)
        pump(lambda: False, timeout=0.5)
        replies = [text for text in said if "Hello there" in text]
        assert len(replies) == 2, said
        assert "First" in replies[0] and "Second" in replies[1]  # each once, in order
        assert _received_prompts(env) == ["First", "Second"]
    finally:
        runtime.close()


def test_a_chat_that_becomes_yours_says_so_even_while_in_the_list(frame, monkeypatch):
    """Review of #372: the list went on saying "read-only" for a chat you
    can send to. What it is and its state are the list's description (#870),
    right at once, in the list or out of it; its name is never touched."""
    from thechatplace.sessions import OWN, SessionInfo
    settle(frame)
    info = SessionInfo(OWN, "copilot:cp-own", "Owned Copilot", "C:/w", "cp-own", provider="copilot",
                       state="idle")
    monkeypatch.setattr(frame, "_open", info)
    monkeypatch.setattr(frame, "_can_edit", lambda chat: False)
    frame._update_messages_label()
    assert messages_state(frame) == "idle, read-only"
    monkeypatch.setattr(frame.chat_list, "HasFocus", lambda: True)
    monkeypatch.setattr(frame, "_can_edit", lambda chat: True)  # loaded as yours
    frame._update_messages_label()
    assert "read-only" not in messages_state(frame) and "on Copilot" in messages_state(frame)
    info.state = "working"
    frame._update_messages_label()
    assert messages_state(frame).startswith("working") and "on Copilot" in messages_state(frame)
    assert frame.chat_list.GetName() == "Messages in Owned Copilot"


def test_stop_says_when_copilot_has_already_answered(frame, env, monkeypatch):
    from thechatplace.providers.copilot_runtime import CopilotChatState, Stopped
    from thechatplace.sessions import OWN, SessionInfo
    settle(frame)
    frame.store.add(OwnSession("cp-chk", "Checking Copilot", "C:/w", provider="copilot", started=True))
    info = SessionInfo(OWN, "copilot:cp-chk", "Checking Copilot", "C:/w", "cp-chk", provider="copilot")
    calls = []

    def owned_action(action, record, *args):
        calls.append(action)
        return Stopped((), copilot_runtime.CHECKING)
    monkeypatch.setattr(frame.sessions, "owned_action", owned_action)
    frame._codex_states[info.key] = CopilotChatState("cp-chk", "working", "1", "inProgress", checking=True)
    frame._stop_codex_owned(info)
    # Neutral: the prompt also returns for a cancel, a refusal or Copilot
    # ending, and only the checks after it say which (Kelly, #386).
    assert pump(lambda: calls == ["stop"] and any(
        t == "Checking Copilot: The Chat Place is checking how Copilot's turn ended, so there's nothing to stop."
        for t in env["feedback"]))
    frame._codex_states.clear()


def test_stop_doesnt_say_answered_when_copilot_has_gone(frame, env, monkeypatch):
    """The independent review of the #372 follow-ups: nothing cancelled
    isn't the same as answered. Copilot's process may have gone mid-turn, or
    the turn ended since the window last heard."""
    from thechatplace.providers.copilot_runtime import CopilotChatState, Stopped
    from thechatplace.sessions import OWN, SessionInfo
    settle(frame)
    frame.store.add(OwnSession("cp-gone", "Gone Copilot", "C:/w", provider="copilot", started=True))
    info = SessionInfo(OWN, "copilot:cp-gone", "Gone Copilot", "C:/w", "cp-gone", provider="copilot")
    frame._codex_states[info.key] = CopilotChatState("cp-gone", "working", "1", "inProgress")
    monkeypatch.setattr(frame, "_open", info)
    monkeypatch.setattr(frame, "_can_edit", lambda chat: True)
    monkeypatch.setattr(frame.sessions, "owned_action", lambda action, record, *args: Stopped())
    frame._stop_codex_owned(info)
    assert pump(lambda: any("isn't answering, so there's nothing to stop" in t for t in env["feedback"]))
    assert not any("answered" in t or "checking how" in t or "within 15 seconds" in t
                   for t in env["feedback"])
    # With a message back, something did happen: not "nothing to stop" (#386).
    monkeypatch.setattr(frame.sessions, "owned_action", lambda action, record, *args: Stopped(("Two",)))
    frame.reply_text.SetValue("")
    frame._stop_codex_owned(info)
    assert pump(lambda: frame.reply_text.GetValue() == "Two" and env["feedback"][-1] == (
        "Gone Copilot: Copilot isn't answering. 1 waiting message is back in the message box, unsent."))
    frame._codex_states.clear()


def test_stop_before_the_message_went_says_so(frame, env, monkeypatch):
    """#405: stopped before the turn sent its message, nothing went to
    Copilot and nothing will be closed; not "isn't answering" either."""
    from thechatplace.providers.copilot_runtime import CopilotChatState, Stopped
    from thechatplace.sessions import OWN, SessionInfo
    settle(frame)
    frame.store.add(OwnSession("cp-early", "Early Copilot", "C:/w", provider="copilot", started=True))
    info = SessionInfo(OWN, "copilot:cp-early", "Early Copilot", "C:/w", "cp-early",
                       provider="copilot")
    frame._codex_states[info.key] = CopilotChatState("cp-early", "working", "1", "inProgress")
    monkeypatch.setattr(frame, "_open", info)
    monkeypatch.setattr(frame, "_can_edit", lambda chat: True)
    monkeypatch.setattr(frame.sessions, "owned_action",
                        lambda action, record, *args: Stopped(report=copilot_runtime.BEFORE_SENDING))
    frame._stop_codex_owned(info)
    assert pump(lambda: "Early Copilot: Stopped before your message went to Copilot."
                in env["feedback"])
    assert not any("isn't answering" in t or "within 15 seconds" in t for t in env["feedback"])
    frame._codex_states.clear()


def test_stop_again_says_copilot_was_already_asked(frame, env, monkeypatch):
    """#414 review: a second Stop keeps the first Stop's timer, so it mustn't
    promise a fresh 15 seconds before Copilot is closed."""
    from thechatplace.providers.copilot_runtime import CopilotChatState, Stopped
    from thechatplace.sessions import OWN, SessionInfo
    settle(frame)
    frame.store.add(OwnSession("cp-again", "Again Copilot", "C:/w", provider="copilot", started=True))
    info = SessionInfo(OWN, "copilot:cp-again", "Again Copilot", "C:/w", "cp-again",
                       provider="copilot")
    frame._codex_states[info.key] = CopilotChatState("cp-again", "working", "1", "inProgress")
    monkeypatch.setattr(frame, "_open", info)
    monkeypatch.setattr(frame, "_can_edit", lambda chat: True)
    monkeypatch.setattr(frame.sessions, "owned_action",
                        lambda action, record, *args: Stopped(report=copilot_runtime.ALREADY_ASKED))
    frame._stop_codex_owned(info)
    assert pump(lambda: "Again Copilot: Already asked Copilot to stop; "
                "The Chat Place closes it if it doesn't." in env["feedback"])
    assert not any("within 15 seconds" in t for t in env["feedback"])
    frame._codex_states.clear()


def test_stop_is_worded_from_what_the_runtime_saw_not_the_windows_state(frame, env, monkeypatch):
    """Kelly's review of #372: the window's state can say Copilot has
    answered when the next waiting message has already started. Stop then
    cancels it, and says so, with the 15-second warning."""
    from thechatplace.providers.copilot_runtime import CopilotChatState, Stopped
    from thechatplace.sessions import OWN, SessionInfo
    settle(frame)
    frame.store.add(OwnSession("cp-race", "Racing Copilot", "C:/w", provider="copilot", started=True))
    info = SessionInfo(OWN, "copilot:cp-race", "Racing Copilot", "C:/w", "cp-race", provider="copilot")
    monkeypatch.setattr(frame, "_open", info)
    monkeypatch.setattr(frame, "_can_edit", lambda chat: True)
    # Stale: "One" was being checked with "Two" and "Three" waiting, but
    # "Two" has started since; the runtime cancels it and returns "Three".
    frame._codex_states[info.key] = CopilotChatState("cp-race", "working", "1", "inProgress",
                                                     checking=True, queued=("Two", "Three"))
    monkeypatch.setattr(frame.sessions, "owned_action",
                        lambda action, record, *args: Stopped(("Three",), copilot_runtime.CANCELLED))
    frame.reply_text.SetValue("")
    frame._stop_codex_owned(info)
    assert pump(lambda: frame.reply_text.GetValue() == "Three")
    assert pump(lambda: any("within 15 seconds" in t and "1 waiting message is back" in t
                            for t in env["feedback"]))
    assert not any("already answered" in t for t in env["feedback"])
    frame._codex_states.clear()



def test_stop_while_checking_gives_back_a_waiting_message(frame, env, monkeypatch):
    """Kelly's review of #372: Stop goes to the runtime, which gives the
    waiting message back; "nothing to stop" only when nothing came back."""
    from thechatplace.providers.copilot_runtime import CopilotChatState, Stopped
    from thechatplace.sessions import OWN, SessionInfo
    settle(frame)
    frame.store.add(OwnSession("cp-q", "Queued Copilot", "C:/w", provider="copilot", started=True))
    info = SessionInfo(OWN, "copilot:cp-q", "Queued Copilot", "C:/w", "cp-q", provider="copilot")
    monkeypatch.setattr(frame, "_open", info)
    monkeypatch.setattr(frame, "_can_edit", lambda chat: True)
    frame._codex_states[info.key] = CopilotChatState("cp-q", "working", "1", "inProgress",
                                                     checking=True, queued=("Two",))
    calls = []

    def owned_action(action, record, *args):
        calls.append(action)
        return Stopped(("Two",), copilot_runtime.CHECKING) if action == "stop" else None
    monkeypatch.setattr(frame.sessions, "owned_action", owned_action)
    frame.reply_text.SetValue("")
    frame._stop_codex_owned(info)
    assert pump(lambda: calls == ["stop"] and frame.reply_text.GetValue() == "Two")
    assert pump(lambda: any(t == "Queued Copilot: The Chat Place is checking how Copilot's turn ended. "
                            "1 waiting message is back in the message box, unsent." for t in env["feedback"]))
    frame._codex_states.clear()


def test_a_steer_never_taken_in_comes_back_when_the_turn_ends(frame, env, fake_runner):
    # #238: Stop (or the turn ending) before Claude took it in.
    runner = _start_steering(frame, fake_runner)
    frame.reply_text.SetValue("Also update the README")
    frame.on_steer()
    frame.reply_text.SetValue("half typed")
    frame.on_stop()
    frame._on_turn_event({"id": "own-1"}, "Hub probe",
                         TurnEvent("failed", text="Stopped.", is_error=True))
    assert frame.reply_text.GetValue() == "Also update the README\n\nhalf typed"
    # Said once the turn's ending has been, so that doesn't cut it off (#663).
    assert pump(lambda: any("steered message for Hub probe wasn't taken in" in text
                            for text in env["feedback"]))


def test_a_late_steer_says_the_reply_it_follows(frame, env, fake_runner):
    _start_steering(frame, fake_runner)
    frame._on_turn_event({"id": "own-1"}, "Hub probe", TurnEvent(
        "steer_taken", text="And the docs", data={"late": True, "reply": "Fixed."}))
    assert env["feedback"][-1] == ("Hub probe replied. Fixed. Hub probe had finished, "
                                   "and is answering your message now.")


def test_steer_on_a_queued_message_after_the_turn_ended_says_so(frame, env, fake_runner):
    _start_steering(frame, fake_runner)
    frame.reply_text.SetValue("second")
    frame.on_send()
    frame._runners.pop("own-1")
    frame.chat_list.SetSelection(frame.chat_list.GetCount() - 1)
    frame.steer_queued()
    assert env["feedback"][-1] == "The turn has ended: the queued message goes next."
    assert frame._queued == {"own-1": ["second"]}


def test_a_steered_message_is_a_row_until_the_chat_has_it(frame, env, fake_runner):
    # Readable once sent, like a queued message (#238).
    frame.speech.full_messages_in_list = False  # rows are first lines (#799)
    from thechatplace.transcript import USER, ChatMessage
    _start_steering(frame, fake_runner)
    frame.reply_text.SetValue("Also update the README")
    frame.on_steer()
    last = frame.chat_list.GetString(frame.chat_list.GetCount() - 1)
    assert last == "Steering, waiting for Claude: Also update the README"
    frame._on_turn_event({"id": "own-1"}, "Hub probe", TurnEvent(
        "steer_taken", text="Also update the README", data={"late": False}))
    last = frame.chat_list.GetString(frame.chat_list.GetCount() - 1)
    assert last == "Steering, taken in by Claude: Also update the README"
    # Read with its new status, not the old one (the spoken name is cached).
    row = frame.chat_list.GetCount() - 1
    if frame.speech.full_messages_in_list:
        assert frame._message_item_text(row).startswith("Steering, taken in by Claude:")
    # The transcript now has it: the row goes, so it isn't there twice.
    frame._chat_loaded = True
    frame._chat_messages = frame._chat_messages + [ChatMessage(USER, "Also update the README")]
    assert frame._drop_steers_in_history()
    frame._rebuild_chat_list()
    assert not [frame.chat_list.GetString(i) for i in range(frame.chat_list.GetCount())
                if frame.chat_list.GetString(i).startswith("Steering")]
    assert frame._steered == {}


def test_steering_rows_go_when_the_turn_ends(frame, env, fake_runner):
    runner = _start_steering(frame, fake_runner)
    frame.reply_text.SetValue("Also update the README")
    frame.on_steer()
    assert frame._steered.get("own-1")  # it really was steered
    runner.steered = []  # taken in, as far as the runner knows
    frame._on_turn_event({"id": "own-1"}, "Hub probe", TurnEvent("finished", text="Done."))
    assert frame._steered == {}


def test_two_steers_saying_the_same_go_one_at_a_time(frame, env, fake_runner):
    from thechatplace.transcript import USER, ChatMessage
    _start_steering(frame, fake_runner)
    frame._chat_loaded = True
    for _ in range(2):
        frame.reply_text.SetValue("yes")
        frame.on_steer()
    # Each taken-in moves on the one still waiting, not the same one twice.
    for _ in range(2):
        frame._on_turn_event({"id": "own-1"}, "Hub probe", TurnEvent(
            "steer_taken", text="yes", data={"late": False}))
    assert [e[1] for e in frame._steered["own-1"]] == ["taken in by Claude"] * 2
    frame._chat_messages = frame._chat_messages + [ChatMessage(USER, "yes")]
    frame._drop_steers_in_history()
    assert len(frame._steered["own-1"]) == 1


def test_a_steer_waiting_isnt_taken_for_an_earlier_message_saying_the_same(frame, env,
                                                                         fake_runner):
    from thechatplace.transcript import USER, ChatMessage
    _start_steering(frame, fake_runner)
    frame._chat_loaded = True
    frame.reply_text.SetValue("yes")
    frame.on_steer()
    assert frame._steered.get("own-1")  # it really was steered
    frame._chat_messages = frame._chat_messages + [ChatMessage(USER, "yes")]
    assert not frame._drop_steers_in_history()  # not taken in yet


def test_another_chats_steer_news_leaves_this_list_alone(frame, env, fake_runner,
                                                       monkeypatch):
    _start_steering(frame, fake_runner)
    calls = []
    monkeypatch.setattr(frame, "_rebuild_chat_list", lambda *a, **k: calls.append(a))
    frame._steer_row("other-chat", "Also the docs", "waiting for Claude")
    frame._steer_status("other-chat", "Also the docs", "taken in by Claude")
    frame._steers_ended("other-chat")
    assert calls == []


def test_a_steering_row_keeps_new_messages_inserted_above_it(frame, env, fake_runner,
                                                              monkeypatch):
    # A tail row like a queued one: the list isn't reset under the reader.
    from thechatplace.transcript import ASSISTANT, ChatMessage
    _start_steering(frame, fake_runner)
    frame.reply_text.SetValue("Also update the README")
    frame.on_steer()
    calls = []
    monkeypatch.setattr(frame.chat_list, "Set", lambda lines: calls.append(lines))
    frame._chat_messages = frame._chat_messages + [ChatMessage(ASSISTANT, "Working on it.",
                                                               key="new-1")]
    frame._rebuild_chat_list()
    assert calls == []
    last = frame.chat_list.GetString(frame.chat_list.GetCount() - 1)
    assert last.startswith("Steering, waiting for Claude:")


def test_a_steer_already_in_the_history_goes_when_its_news_comes(frame, env, fake_runner):
    # The transcript was read before steer_taken arrived: no second copy.
    from thechatplace.transcript import USER, ChatMessage
    _start_steering(frame, fake_runner)
    frame._chat_loaded = True
    frame.reply_text.SetValue("Also update the README")
    frame.on_steer()
    assert frame._steered.get("own-1")  # it really was steered
    frame._chat_messages = frame._chat_messages + [ChatMessage(USER, "Also update the README")]
    frame._on_turn_event({"id": "own-1"}, "Hub probe", TurnEvent(
        "steer_taken", text="Also update the README", data={"late": False}))
    assert frame._steered == {}


def test_a_codex_steer_accepted_then_stopped_comes_back_if_the_history_lacks_it(frame, env):
    # Codex can accept a steer and be interrupted before using it (#410).
    import dataclasses
    from thechatplace.transcript import USER, ChatMessage
    settle(frame)
    owned = next(s for s in frame._snapshot.sessions if s.is_own)
    info = dataclasses.replace(owned, provider="codex", key=f"codex:{owned.cli_session_id}")
    frame._open = info
    frame._chat_loaded = True
    frame._history_known = True
    frame._restore_codex_text = lambda key, texts: restored.extend(texts)
    restored = []
    frame._steer_row(info.key, "Also the docs", "waiting for Codex")
    frame._steer_status(info.key, "Also the docs", "accepted by Codex")
    frame._refresh_chat = lambda: None
    frame._steers_turn_over(info.key)
    assert not frame._drop_steers_in_history()  # no history read since: it stays
    frame._history_reads += 1  # read after the turn ended, and it isn't there
    assert frame._drop_steers_in_history()
    assert restored == ["Also the docs"] and info.key not in frame._steered
    assert "back in the reply box" in env["feedback"][-1]
    # Had the history had it, it would simply go.
    frame._steer_row(info.key, "And the tests", "accepted by Codex")
    frame._steers_turn_over(info.key)
    frame._chat_messages = frame._chat_messages + [ChatMessage(USER, "And the tests")]
    frame._history_reads += 1
    assert frame._drop_steers_in_history()
    assert restored == ["Also the docs"]


def test_an_unchanged_history_read_still_settles_an_ended_steer(frame, env, monkeypatch):
    # The read after Stop often finds nothing new: it must still count.
    import dataclasses
    settle(frame)
    owned = next(s for s in frame._snapshot.sessions if s.is_own)
    info = dataclasses.replace(owned, provider="codex", key=f"codex:{owned.cli_session_id}")
    frame._open = info
    frame._chat_loaded = True
    frame._history_known = True
    restored = []
    frame._restore_codex_text = lambda key, texts: restored.extend(texts)
    frame._refresh_chat = lambda: None
    frame._steer_row(info.key, "Also the docs", "accepted by Codex")
    frame._steers_turn_over(info.key)
    frame._apply_chat(frame._open_generation, False, list(frame._chat_messages), 0, None)
    assert restored == ["Also the docs"]


def test_steer_waits_for_the_chat_to_load(frame, env, fake_runner):
    runner = _start_steering(frame, fake_runner)
    frame._history_known = False
    frame._chat_loaded = False
    frame.reply_text.SetValue("Also the docs")
    frame.on_steer()
    assert frame.reply_text.GetValue() == "Also the docs"
    assert not getattr(runner, "steered", None)
    assert env["feedback"][-1] == "This chat is still loading. Steer again in a moment."


def test_several_stopped_codex_steers_come_back_together(frame, env):
    import dataclasses
    settle(frame)
    owned = next(s for s in frame._snapshot.sessions if s.is_own)
    info = dataclasses.replace(owned, provider="codex", key=f"codex:{owned.cli_session_id}")
    frame._open = info
    frame._chat_loaded = True
    frame._history_known = True
    restored = []
    frame._restore_codex_text = lambda key, texts: restored.extend(texts)
    frame._refresh_chat = lambda: None
    for text in ("Also the docs", "And the tests"):
        frame._steer_row(info.key, text, "accepted by Codex")
    frame._steers_turn_over(info.key)
    frame._history_reads += 1
    assert frame._drop_steers_in_history()
    assert restored == ["Also the docs", "And the tests"]
    assert "accepted 2 steered messages" in env["feedback"][-1]


def test_steer_with_no_turn_running_sends_even_before_the_history_is_read(frame, env,
                                                                          fake_runner):
    # Never "still loading" instead of a plain Send (a chat that never loads).
    select(frame, "Hub probe")
    frame.on_open_session()
    frame._history_known = False
    frame.reply_text.SetValue("hello")
    frame.on_steer()
    assert len(fake_runner.instances) == 1 and fake_runner.instances[0].prompt == "hello"


def test_steer_is_allowed_once_the_history_is_read(frame, env, fake_runner):
    from records import user_text
    add_transcript(env, "C:\\G\\Scratch", "own-1", [user_text("Earlier message")])
    select(frame, "Hub probe")
    frame.on_open_session()
    assert pump(lambda: frame._history_known)
    frame.reply_text.SetValue("first")
    frame.on_send()
    runner = fake_runner.instances[-1]
    frame.reply_text.SetValue("Also the docs")
    frame.on_steer()
    assert runner.steered == ["Also the docs"]


def test_a_chat_whose_history_cant_be_read_says_so_rather_than_loading(frame, env,
                                                                     fake_runner):
    select(frame, "Hub probe")
    frame.on_open_session()
    # Hub probe has no transcript: "No transcript found", loaded but unread.
    assert pump(lambda: frame._chat_loaded)
    assert not frame._history_known
    frame.reply_text.SetValue("first")
    frame.on_send()
    runner = fake_runner.instances[-1]
    frame.reply_text.SetValue("Also the docs")
    frame.on_steer()
    assert "history couldn't be read" in env["feedback"][-1]
    assert frame.reply_text.GetValue() == "Also the docs"
    assert not getattr(runner, "steered", None)


# -- session tools (#165) ----------------------------------------------------------------


def test_a_turn_gets_the_session_tools_for_its_own_session(frame, env, fake_runner):
    select(frame, "Hub probe")
    frame.on_open_session()
    frame.reply_text.SetValue("Wrap up")
    frame.on_send()
    runner = fake_runner.instances[0]
    assert runner.command[-2:] == ["--resume", "own-1"]  # the session's own command
    server = json.loads(runner.mcp_config)["mcpServers"]["ccd_session_mgmt"]
    assert server["args"][server["args"].index("--self") + 1] == "own-1"
    assert server["args"][server["args"].index("--data-dir") + 1] == str(env["tmp"] / "appdata")
    frame._runners.clear()


def test_the_session_tools_answer_from_the_windows_list(frame):
    from thechatplace import session_tools
    view = frame._session_tools_view("own-1")
    assert view.current is not None and view.current.key == "own:own-1"
    listed = json.loads(session_tools.call_tool("list_sessions", {}, view, None).text)
    # This session is left out, as the desktop app leaves out its own.
    assert sorted(item["title"] for item in listed) == ["Blocked one", "Quiet one"]
    # A session not in the list yet comes from the store.
    frame.store.add(OwnSession("own-new", "Brand new", r"C:\G\New", last_activity_ms=now_ms()))
    assert frame._session_tools_view("own-new").current.title == "Brand new"


def test_archiving_from_a_session_hides_it_in_the_window(frame, env):
    from thechatplace import session_tools
    from thechatplace.hidden import HiddenStore
    frame.store.add(OwnSession("own-2", "Finished work", r"C:\G\Done", last_activity_ms=now_ms()))
    frame.refresh_sessions(force=True)
    assert pump(lambda: frame.session_list.GetCount() == 4)
    view = frame._session_tools_view("own-1")
    result = session_tools.call_tool("archive_session",
                                     {"session_id": "own:own-2", "reason": "PR merged"},
                                     view, frame._session_tools_hide)
    assert not result.is_error, result.text
    # As Session, Hide Session: kept in hidden.json, and out of the list now.
    assert "own:own-2" in frame.hidden
    assert "own:own-2" in HiddenStore(env["tmp"] / "appdata" / "hidden.json")
    assert pump(lambda: frame.session_list.GetCount() == 3)
    assert not any(frame.session_list.GetString(i).startswith("Finished work")
                   for i in range(frame.session_list.GetCount()))
    # A desktop app session is never changed.
    refused = session_tools.call_tool("archive_session", {"session_id": "local_a"},
                                      frame._session_tools_view("own-1"),
                                      frame._session_tools_hide)
    assert refused.is_error and "local_a" not in frame.hidden


def test_a_session_with_a_turn_running_is_not_hidden(frame, fake_runner):
    from thechatplace import session_tools
    select(frame, "Hub probe")
    frame.on_open_session()
    frame.reply_text.SetValue("Still going")
    frame.on_send()
    # Asked from another session, while own-1's turn runs.
    result = session_tools.call_tool("archive_session", {"session_id": "own:own-1"},
                                     frame._session_tools_view("other"),
                                     frame._session_tools_hide)
    assert result.is_error and "a turn is running" in result.text
    assert "own:own-1" not in frame.hidden
    # Even if the view were stale, the window checks again.
    info = frame._current_info("own:own-1")
    assert frame._session_tools_hide(info) == "a turn is running in it."
    frame._runners.clear()


def test_the_window_answers_a_tool_call_from_another_thread(frame):
    answers = []
    thread = threading.Thread(target=lambda: answers.append(frame._session_tools_answer(
        {"tool": "get_session", "arguments": {"session_id": "self"}, "self": "own-1"})),
        daemon=True)
    thread.start()
    assert pump(lambda: bool(answers))
    assert not answers[0]["is_error"]
    assert json.loads(answers[0]["text"])["title"] == "Hub probe"


def test_the_connection_starts_with_the_first_turn_and_closes_with_the_window(frame):
    assert frame._session_tools is None  # nothing until a Claude turn needs it
    assert frame._session_tools_config("own-1")
    host = frame._session_tools
    frame._close_session_tools()
    assert host.closed and frame._session_tools is False
    assert frame._session_tools_config("own-1") is None


def test_archiving_from_a_session_never_moves_you_in_the_list(frame, env):
    from thechatplace import session_tools
    frame.store.add(OwnSession("own-2", "Finished work", r"C:\G\Done", last_activity_ms=now_ms()))
    frame.refresh_sessions(force=True)
    assert pump(lambda: frame.session_list.GetCount() == 4)
    select(frame, "Quiet one")
    result = session_tools.call_tool("archive_session", {"session_id": "own:own-2"},
                                     frame._session_tools_view("own-1"),
                                     frame._session_tools_hide)
    assert not result.is_error, result.text
    assert frame.session_list.GetCount() == 3
    assert frame.session_list.GetString(frame.session_list.GetSelection()).startswith("Quiet one")


def test_the_chat_you_have_open_is_not_archived_from_a_session(frame, env):
    from thechatplace import session_tools
    select(frame, "Hub probe")
    frame.on_open_session()
    frame.reply_text.SetValue("half a reply")
    result = session_tools.call_tool("archive_session", {"session_id": "own:own-1"},
                                     frame._session_tools_view("other"),
                                     frame._session_tools_hide)
    assert result.is_error and "open in The Chat Place's window" in result.text
    assert "own:own-1" not in frame.hidden
    assert frame._open is not None and frame.reply_text.GetValue() == "half a reply"


def test_self_follows_an_id_claude_changed(frame):
    frame._session_tools_renamed = {"asked-for": "own-1"}
    assert frame._session_tools_view("asked-for").current.key == "own:own-1"


# File, Backup, Back Up Now and Check Backup (#433) ----------------------------------

from thechatplace import backup  # noqa: E402
import zipfile  # noqa: E402


def _fake_dir_dialog(monkeypatch, folder, answer=None):
    class Folder:
        messages = []

        def __init__(self, parent, message, defaultPath="", style=0):
            Folder.messages.append(message)

        def ShowModal(self):
            return wx.ID_OK if answer is None else answer

        def GetPath(self):
            return str(folder)

        def Destroy(self):
            pass
    monkeypatch.setattr(wx, "DirDialog", Folder)
    return Folder


def _fake_open_dialog(monkeypatch, path):
    class Open:
        def __init__(self, *args, **kwargs):
            pass

        def ShowModal(self):
            return wx.ID_OK

        def GetPath(self):
            return str(path)

        def Destroy(self):
            pass
    monkeypatch.setattr(wx, "FileDialog", Open)


@pytest.fixture
def backup_boxes(monkeypatch):
    shown = []
    monkeypatch.setattr(wx, "MessageBox",
                        lambda text, *a, **k: shown.append(text) or wx.OK)
    return shown


@pytest.fixture
def passphrases(monkeypatch):
    """Answers for wx.PasswordEntryDialog, in order (None is Cancel); empty
    by default, which is "no encryption" at Back Up Now (#435)."""
    class Box:
        answers = []
        messages = []

        def __init__(self, parent, message, caption=""):
            Box.messages.append(message)
            self.answer = Box.answers.pop(0) if Box.answers else ""

        def GetChildren(self):
            return []

        def ShowModal(self):
            return wx.ID_CANCEL if self.answer is None else wx.ID_OK

        def GetValue(self):
            return self.answer or ""

        def Destroy(self):
            pass
    monkeypatch.setattr(wx, "PasswordEntryDialog", Box)
    return Box


def test_back_up_now_writes_a_checked_backup_and_says_so(frame, env, monkeypatch, backup_boxes, passphrases):
    (env["tmp"] / "claude" / "projects" / "p").mkdir(parents=True, exist_ok=True)
    (env["tmp"] / "claude" / "projects" / "p" / "s.jsonl").write_text("x\n", encoding="utf-8")
    dest = env["tmp"] / "backups"
    dest.mkdir()
    dialog = _fake_dir_dialog(monkeypatch, dest)
    frame.on_back_up_now()
    assert "You can encrypt it next." in dialog.messages[-1]
    assert "leave it empty for no encryption" in passphrases.messages[-1]
    assert "No backup made here yet." in dialog.messages[-1]
    assert env["feedback"][-1].startswith("Backing up.")
    assert pump(lambda: backup_boxes, timeout=20)
    assert backup_boxes[-1].startswith("Backed up ")
    assert frame._backup_job is None
    made = list(dest.glob("TheChatPlace-backup-*.zip"))
    assert len(made) == 1 and backup.verify(made[0]).ok
    with zipfile.ZipFile(made[0]) as z:
        assert "claude/home/projects/p/s.jsonl" in z.namelist()
    # Remembered for next time.
    frame.on_back_up_now()
    assert "Last backup:" in dialog.messages[-1]


def test_back_up_now_cancelled_at_the_folder_does_nothing(frame, env, monkeypatch, backup_boxes, passphrases):
    _fake_dir_dialog(monkeypatch, env["tmp"], answer=wx.ID_CANCEL)
    frame.on_back_up_now()
    assert getattr(frame, "_backup_job", None) is None and backup_boxes == []


def test_back_up_now_into_a_copied_folder_explains(frame, env, monkeypatch, backup_boxes, passphrases):
    inside = env["tmp"] / "claude" / "here"
    inside.mkdir(parents=True)
    _fake_dir_dialog(monkeypatch, inside)
    frame.on_back_up_now()
    assert pump(lambda: backup_boxes, timeout=20)
    assert backup_boxes[-1].startswith("Couldn't back up:") and "Nothing was saved" in backup_boxes[-1]
    assert list(inside.iterdir()) == []


def test_back_up_now_again_offers_to_stop(frame, env, monkeypatch):
    frame._backup_job = {"cancel": False, "progress": (5, 10), "said": 0}
    asked = []
    monkeypatch.setattr(wx, "MessageBox", lambda text, *a, **k: asked.append(text) or wx.YES)
    frame.on_back_up_now()
    assert asked == ["A backup is running, 50% done. Stop it?"]
    assert frame._backup_job["cancel"] is True
    frame._backup_done(None, InterruptedError("Backup cancelled."))
    assert env["feedback"][-1] == "Backup stopped. Nothing was saved."
    assert frame._backup_job is None


def test_check_backup_good_and_damaged(frame, env, monkeypatch, backup_boxes, passphrases):
    data = env["tmp"] / "appdata"
    data.mkdir(parents=True, exist_ok=True)
    (data / "groups.json").write_text("{}", encoding="utf-8")
    dest = env["tmp"] / "out"
    dest.mkdir()
    made = backup.create(dest, collectors=[backup.tcp_inventory]).path
    _fake_open_dialog(monkeypatch, made)
    frame.on_check_backup()
    assert pump(lambda: backup_boxes, timeout=20)
    assert " is good: " in backup_boxes[-1]
    junk = env["tmp"] / "junk.zip"
    junk.write_bytes(b"not a zip")
    _fake_open_dialog(monkeypatch, junk)
    frame.on_check_backup()
    assert pump(lambda: len(backup_boxes) == 2, timeout=20)
    assert "has problems" in backup_boxes[-1]


def test_check_backup_always_answers_even_if_checking_crashes(frame, env, monkeypatch, backup_boxes, passphrases):
    junk = env["tmp"] / "x.zip"
    junk.write_bytes(b"x")
    _fake_open_dialog(monkeypatch, junk)

    def crash(_path, **_kwargs):
        raise MemoryError("boom")   # not caught by verify itself

    monkeypatch.setattr(backup, "verify", crash)
    frame.on_check_backup()
    assert pump(lambda: backup_boxes, timeout=20)
    assert "Couldn't check it" in backup_boxes[-1]


def test_back_up_now_with_a_passphrase_typed_twice(frame, env, monkeypatch, backup_boxes,
                                                   passphrases):
    (env["tmp"] / "appdata").mkdir(parents=True, exist_ok=True)
    (env["tmp"] / "appdata" / "groups.json").write_text("{}", encoding="utf-8")
    dest = env["tmp"] / "enc"
    dest.mkdir()
    _fake_dir_dialog(monkeypatch, dest)
    # A mismatch first: told, and asked again.
    passphrases.answers = ["one", "two", "secret", "secret"]
    frame.on_back_up_now()
    assert pump(lambda: any(t.startswith("Backed up") for t in backup_boxes), timeout=20)
    assert backup_boxes[0] == "The two passphrases are different. Type it again."
    assert "encrypted with your passphrase" in backup_boxes[-1]
    made = next(dest.glob("TheChatPlace-backup-*.zip"))
    assert backup.is_encrypted(made) and backup.verify(made, passphrase="secret").ok
    assert "secret" not in (env["tmp"] / "appdata" / "backup.json").read_text(encoding="utf-8")


def test_back_up_now_cancelled_at_the_passphrase_does_nothing(frame, env, monkeypatch,
                                                              backup_boxes, passphrases):
    _fake_dir_dialog(monkeypatch, env["tmp"])
    passphrases.answers = [None]
    frame.on_back_up_now()
    assert getattr(frame, "_backup_job", None) is None and backup_boxes == []


def test_check_backup_asks_for_the_passphrase_until_its_right(frame, env, monkeypatch,
                                                              backup_boxes, passphrases):
    (env["tmp"] / "appdata").mkdir(parents=True, exist_ok=True)
    (env["tmp"] / "appdata" / "groups.json").write_text("{}", encoding="utf-8")
    dest = env["tmp"] / "out"
    dest.mkdir()
    made = backup.create(dest, collectors=[backup.tcp_inventory], passphrase="pw").path
    _fake_open_dialog(monkeypatch, made)
    passphrases.answers = ["wrong", "pw"]
    frame.on_check_backup()
    assert pump(lambda: backup_boxes, timeout=20)
    assert "is encrypted. Type its passphrase." in passphrases.messages[0]
    assert passphrases.messages[1] == "That passphrase is wrong. Type it again."
    assert " is good: " in backup_boxes[-1] and "It's encrypted." in backup_boxes[-1]


def test_check_backup_cancelled_at_the_passphrase(frame, env, monkeypatch, backup_boxes,
                                                  passphrases):
    (env["tmp"] / "appdata").mkdir(parents=True, exist_ok=True)
    (env["tmp"] / "appdata" / "groups.json").write_text("{}", encoding="utf-8")
    dest = env["tmp"] / "out"
    dest.mkdir()
    made = backup.create(dest, collectors=[backup.tcp_inventory], passphrase="pw").path
    _fake_open_dialog(monkeypatch, made)
    passphrases.answers = [None]
    said = []
    monkeypatch.setattr(frame, "_status", said.append)
    frame.on_check_backup()
    assert pump(lambda: "Check Backup cancelled." in said, timeout=20)
    assert backup_boxes == []


# Backup Schedule (#437) ---------------------------------------------------------

def test_backup_schedule_dialog_round_trip_and_folder_check(frame, env, monkeypatch, backup_boxes):
    from thechatplace.ui.dialogs import BackupScheduleDialog
    monkeypatch.setattr(backup, "same_drive_as_home", lambda folder: False)
    dialog = BackupScheduleDialog(frame, backup.Schedule("off", "", 5), "No backup made here yet.")
    try:
        # Off: the folder and count are greyed out.
        assert not dialog.folder.IsEnabled() and not dialog.keep.IsEnabled()
        dialog.every.SetSelection(1)
        dialog._sync()
        assert dialog.folder.IsEnabled() and dialog.keep.IsEnabled()
        assert "Encrypted, they need the passphrase" in dialog.about.GetValue()
        assert "No backup made here yet." in dialog.about.GetValue()
        # Saving with no folder is refused, with a reason.
        event = wx.CommandEvent(wx.wxEVT_BUTTON, wx.ID_OK)
        skipped = []
        event.Skip = lambda skip=True: skipped.append(skip)
        dialog._on_save(event)
        assert backup_boxes[-1] == "Choose a folder for the backups." and not skipped
        dialog.folder.SetValue(str(env["tmp"]))
        dialog.keep.SetValue(7)
        dialog._on_save(event)
        assert skipped
        assert dialog.value() == backup.Schedule("daily", str(env["tmp"]), 7)
    finally:
        dialog.Destroy()


def test_backup_schedule_saves_and_runs_a_due_backup_quietly(frame, env, monkeypatch,
                                                            backup_boxes):
    from thechatplace.ui import main_frame
    (env["tmp"] / "appdata").mkdir(parents=True, exist_ok=True)
    (env["tmp"] / "appdata" / "groups.json").write_text("{}", encoding="utf-8")
    dest = env["tmp"] / "scheduled"
    dest.mkdir()

    class Fake:
        def __init__(self, parent, schedule, status="", **kwargs):
            Fake.status = status
            self.new_passphrase = None

        def ShowModal(self):
            return wx.ID_OK

        def value(self):
            return backup.Schedule("daily", str(dest), 3)

        def Destroy(self):
            pass
    monkeypatch.setattr(main_frame, "BackupScheduleDialog", Fake)
    spoken = []
    monkeypatch.setattr(frame, "_say", lambda text, *a, **k: spoken.append(text))
    frame.on_backup_schedule()
    assert env["feedback"][-1].startswith(f"Backing up every day to {dest}, keeping 3.")
    assert backup.load_schedule().every == "daily"
    # Never backed up, so one is due and starts straight away, in the background.
    assert pump(lambda: spoken, timeout=20)
    assert spoken[-1].startswith("Scheduled backup finished.")
    assert backup_boxes == []        # no message box for a scheduled one
    assert len(list(dest.glob("TheChatPlace-backup-*.zip"))) == 1
    # Not due again straight after.
    frame._run_scheduled_backup_if_due()
    assert getattr(frame, "_backup_job", None) is None


def test_a_failing_scheduled_backup_is_said_once_a_day(frame, env, monkeypatch):
    backup.save_schedule(backup.Schedule("daily", str(env["tmp"] / "unplugged"), 3))
    spoken, status = [], []
    monkeypatch.setattr(frame, "_say", lambda text, *a, **k: spoken.append(text))
    monkeypatch.setattr(frame, "_status", status.append)
    frame._run_scheduled_backup_if_due()
    assert pump(lambda: spoken, timeout=20)
    assert spoken[-1].startswith("The scheduled backup didn't work:")
    assert "isn't a folder" in spoken[-1]
    # The next failure within a day goes to the status bar only.
    state = backup.load_state()
    state.pop("schedule_tried", None)
    backup._save_state(state)
    frame._run_scheduled_backup_if_due()
    assert pump(lambda: any("didn't work" in s for s in status), timeout=20)
    assert len(spoken) == 1


def test_scheduled_backup_doesnt_start_while_one_is_running(frame, env, monkeypatch):
    backup.save_schedule(backup.Schedule("daily", str(env["tmp"]), 3))
    frame._backup_job = {"cancel": False, "progress": (0, 0), "said": 0}
    started = []
    monkeypatch.setattr(backup, "run_scheduled", lambda **k: started.append(1))
    frame._run_scheduled_backup_if_due()
    assert started == []
    frame._backup_job = None


def test_backup_schedule_asks_about_a_folder_on_the_same_disk(frame, env, monkeypatch):
    """#443 review: said before saving, as a question; No goes back to the folder."""
    from thechatplace.ui.dialogs import BackupScheduleDialog
    monkeypatch.setattr(backup, "same_drive_as_home", lambda folder: True)
    asked = []
    answer = [wx.NO]
    monkeypatch.setattr(wx, "MessageBox", lambda text, *a, **k: asked.append(text) or answer[0])
    dialog = BackupScheduleDialog(frame, backup.Schedule("daily", str(env["tmp"]), 5))
    try:
        event = wx.CommandEvent(wx.wxEVT_BUTTON, wx.ID_OK)
        skipped = []
        event.Skip = lambda skip=True: skipped.append(skip)
        dialog._on_save(event)
        assert "same disk" in asked[-1] and not skipped
        answer[0] = wx.YES
        dialog._on_save(event)
        assert skipped
    finally:
        dialog.Destroy()


def test_scheduled_backup_progress_reaches_the_status_bar(frame, env, monkeypatch):
    backup.save_schedule(backup.Schedule("daily", str(env["tmp"]), 3))
    status = []
    monkeypatch.setattr(frame, "_status", status.append)
    monkeypatch.setattr(frame, "_say", lambda *a, **k: None)

    def fake_run(cancelled=None, progress=None, **_kwargs):
        progress(0, 4, "a")
        time.sleep(3.1)   # the status bar is updated every few seconds, not every file
        progress(2, 4, "b")
        raise InterruptedError("Backup cancelled.")

    monkeypatch.setattr(backup, "run_scheduled", fake_run)
    frame._run_scheduled_backup_if_due()
    assert pump(lambda: any("50%" in s for s in status), timeout=20)
    assert pump(lambda: frame._backup_job is None, timeout=20)
    assert status[-1] == "Scheduled backup stopped. It will try again later."


def test_quitting_during_a_scheduled_backup_says_so(frame, env, monkeypatch):
    frame._backup_job = {"cancel": False, "progress": (0, 0), "said": 0, "scheduled": True,
                         "thread": threading.Thread(target=lambda: None)}
    frame._backup_job["thread"].start()
    asked = []
    monkeypatch.setattr(wx, "MessageBox", lambda text, *a, **k: asked.append(text) or wx.NO)

    class Close:
        vetoed = False

        def CanVeto(self):
            return True

        def Veto(self):
            Close.vetoed = True

        def Skip(self):
            pass
    monkeypatch.setattr(frame, "_running_turn_count", lambda: 0)
    monkeypatch.setattr(frame, "_relay_waiting_text", lambda: "")
    frame._on_close(Close())
    assert asked == ["A scheduled backup is running. Quit anyway? It will be stopped, "
                     "and nothing saved."]
    assert Close.vetoed
    frame._backup_job = None


# Restore from Backup (#436) ------------------------------------------------------

def _backup_with_a_claude_chat(env, title_words="Restored question"):
    from records import assistant_block, text_block, user_text
    source = env["tmp"] / "old-claude"
    project = source / "projects" / "C--old"
    project.mkdir(parents=True)
    records = [user_text(title_words, entrypoint="cli", cwd="/old/workspace"),
               assistant_block(text_block("Restored reply"))]
    (project / "old-native-id.jsonl").write_text(
        "".join(json.dumps(r) + "\n" for r in records), encoding="utf-8")
    dest = env["tmp"] / "backups"
    dest.mkdir(exist_ok=True)

    def collector():
        return backup.Inventory("claude", "Claude", items=backup.walk(source, "claude/home"))
    return backup.create(dest, collectors=[collector]).path


def _fake_chooser(monkeypatch, answer=None, pick=None):
    """Restore's chooser (#450) without a window: records what it's shown and
    answers OK with every chat (or ``pick``), or ``answer``."""
    from thechatplace.ui import main_frame

    class Chooser:
        headings, rows = [], []

        def __init__(self, parent, heading, rows, say=None):
            Chooser.headings.append(heading)
            Chooser.rows.append(list(rows))
            self._count = len(rows)

        def ShowModal(self):
            return wx.ID_OK if answer is None else answer

        def chosen_indexes(self):
            return list(range(self._count)) if pick is None else pick

        def Destroy(self):
            pass
    monkeypatch.setattr(main_frame, "RestoreChooserDialog", Chooser)
    return Chooser


def test_restore_from_backup_asks_then_lists_read_only_chats(frame, env, monkeypatch):
    from thechatplace.providers.imported import IMPORTED
    made = _backup_with_a_claude_chat(env)
    _fake_open_dialog(monkeypatch, made)
    chooser = _fake_chooser(monkeypatch)
    asked = []
    monkeypatch.setattr(wx, "MessageBox", lambda text, *a, **k: asked.append(text) or wx.YES)
    frame.on_restore_backup()
    # It ends with a message box, as Back Up Now and Check Backup do.
    assert pump(lambda: any(f.startswith("Restore finished") for f in asked), timeout=30)
    assert frame._status_latest.startswith("Restore finished")   # kept to read back
    heading = chooser.headings[0]
    assert heading.startswith("Restore 1 chat from ") and "Claude 1" in heading
    assert "read-only" in heading
    assert chooser.rows[0][0].startswith("Restored question, Claude, workspace")
    assert frame._backup_job is None
    frame.refresh_sessions(force=True)
    assert pump(lambda: any(frame._current_info(k) is not None
                            and frame._current_info(k).provider == IMPORTED
                            for k in frame._list_keys), timeout=20)
    key = next(k for k in frame._list_keys if frame._current_info(k).provider == IMPORTED)
    info = frame._current_info(key)
    assert info.provider_label == "Claude" and info.kind_label == "imported chat"
    frame.session_list.SetSelection(frame._list_keys.index(key))
    frame.on_open_session()
    assert pump(lambda: frame._chat_loaded, timeout=20)
    assert "restored from a backup" in frame.desktop_note.GetValue()
    assert any("Restored reply" in m.text for m in frame._chat_messages)
    # Nothing a restored chat can't do is offered or reachable.
    menu, actions = frame._session_menu()
    labels = {menu.FindItemById(i).GetItemLabelText(): menu.FindItemById(i).IsEnabled()
              for i in actions}
    menu.Destroy()
    assert not labels.get("Copy Session Link...", False)
    assert not labels.get("Remote Control...", False)
    assert "Continue Here..." not in labels
    assert "Delete Session Permanently..." in labels
    frame.on_continue_here()
    assert env["feedback"][-1].endswith("was restored from a backup: it's read-only.")
    # Restoring the same backup again adds nothing.
    asked.clear()
    frame.on_restore_backup()
    assert pump(lambda: any(f.startswith("Restore finished") for f in asked), timeout=30)
    assert "1 already here" in asked[-1]


def test_restore_answered_no_restores_nothing(frame, env, monkeypatch):
    made = _backup_with_a_claude_chat(env)
    _fake_open_dialog(monkeypatch, made)
    _fake_chooser(monkeypatch, answer=wx.ID_CANCEL)
    frame.on_restore_backup()
    assert pump(lambda: env["feedback"][-1] == "Restore cancelled. Nothing was restored.",
                timeout=30)
    assert frame._imported.store.all() == []


def test_restore_of_a_damaged_backup_says_so(frame, env, monkeypatch):
    junk = env["tmp"] / "junk.zip"
    junk.write_bytes(b"not a zip")
    _fake_open_dialog(monkeypatch, junk)
    shown = []
    monkeypatch.setattr(wx, "MessageBox", lambda text, *a, **k: shown.append(text) or wx.OK)
    frame.on_restore_backup()
    assert pump(lambda: shown, timeout=20)
    assert "has problems" in shown[-1] and "Nothing was restored." in shown[-1]


def test_deleting_a_restored_chat_removes_only_its_copy(frame, env, monkeypatch):
    from thechatplace.imported_store import ImportedChat, chat_key
    from thechatplace.providers.imported import IMPORTED
    from thechatplace.transcript import ASSISTANT, ChatMessage, Transcript
    # A restored chat whose native id is also one of this computer's own.
    native = "same-native-id"
    frame._imported.store.save(
        ImportedChat(chat_key("claude", native, "other-pc"), "claude", native, "other-pc",
                     "Other PC", "Restored copy", last_activity_ms=1),
        Transcript(messages=[ChatMessage(ASSISTANT, "hi")]))
    frame.refresh_sessions(force=True)
    assert pump(lambda: any(frame._current_info(k) is not None
                            and frame._current_info(k).provider == IMPORTED
                            for k in frame._list_keys), timeout=20)
    key = next(k for k in frame._list_keys if frame._current_info(k).provider == IMPORTED)
    frame.session_list.SetSelection(frame._list_keys.index(key))
    removed_own = []
    monkeypatch.setattr(frame.store, "remove", lambda *a, **k: removed_own.append(a))
    asked = []
    monkeypatch.setattr(wx, "MessageBox", lambda text, *a, **k: asked.append(text) or wx.YES)
    frame.on_delete_permanently()
    assert asked[0].startswith("Delete Restored copy, restored from a backup?")
    assert frame._imported.store.all() == [] and removed_own == []
    assert env["feedback"][-1] == "Deleted Restored copy."


def test_restore_of_an_encrypted_backup_asks_for_its_passphrase(frame, env, monkeypatch,
                                                                 passphrases):
    from records import assistant_block, text_block, user_text
    source = env["tmp"] / "enc-claude"
    project = source / "projects" / "C--old"
    project.mkdir(parents=True)
    (project / "enc-native.jsonl").write_text("".join(json.dumps(r) + "\n" for r in [
        user_text("Encrypted question", entrypoint="cli", cwd="/old"),
        assistant_block(text_block("Encrypted reply"))]), encoding="utf-8")
    dest = env["tmp"] / "enc-backups"
    dest.mkdir()
    made = backup.create(dest, collectors=[lambda: backup.Inventory(
        "claude", "Claude", items=backup.walk(source, "claude/home"))], passphrase="pw").path
    _fake_open_dialog(monkeypatch, made)
    _fake_chooser(monkeypatch)
    passphrases.answers = ["wrong", "pw"]
    frame.on_restore_backup()
    assert pump(lambda: any(f.startswith("Restore finished") for f in env["boxes"]), timeout=30)
    assert "is encrypted. Type its passphrase." in passphrases.messages[0]
    assert passphrases.messages[1] == "That passphrase is wrong. Type it again."
    assert frame._backup_job is None


def test_restore_holds_the_backup_slot_while_it_checks(frame, env, monkeypatch, passphrases):
    """#449 review: a scheduled backup must not start while a restore is
    being checked, and cancelling the passphrase frees the slot."""
    made = _backup_with_a_claude_chat(env)
    encrypted = backup.create(env["tmp"] / "backups", filename="e.zip", passphrase="pw",
                              collectors=[lambda: backup.Inventory(
                                  "claude", "Claude",
                                  items=backup.walk(env["tmp"] / "old-claude",
                                                    "claude/home"))]).path
    _fake_open_dialog(monkeypatch, encrypted)
    started = []
    monkeypatch.setattr(backup, "schedule_due", lambda *a, **k: True)
    monkeypatch.setattr(backup, "run_scheduled", lambda **k: started.append(1))
    passphrases.answers = [None]          # cancel at the passphrase
    frame.on_restore_backup()
    assert frame._backup_job is not None and frame._backup_job.get("restore")
    frame._run_scheduled_backup_if_due()
    assert started == []
    assert pump(lambda: frame._backup_job is None, timeout=20)
    assert env["feedback"][-1] == "Restore cancelled. Nothing was restored."
    assert made.exists()



# Encrypted scheduled backups (#442) ------------------------------------------------

def test_backup_schedule_asks_for_a_passphrase_when_encrypting(frame, env, monkeypatch,
                                                               backup_boxes, passphrases):
    from thechatplace.ui.dialogs import BackupScheduleDialog
    monkeypatch.setattr(backup, "same_drive_as_home", lambda folder: False)
    dialog = BackupScheduleDialog(frame, backup.Schedule("daily", str(env["tmp"]), 5),
                                  can_encrypt=True, has_passphrase=False)
    try:
        assert dialog.encrypt.IsEnabled() and not dialog.change_passphrase.IsEnabled()
        dialog.encrypt.SetValue(True)
        dialog._sync()
        event = wx.CommandEvent(wx.wxEVT_BUTTON, wx.ID_OK)
        skipped = []
        event.Skip = lambda skip=True: skipped.append(skip)
        passphrases.answers = ["one", "two", "pw", "pw"]   # a mismatch first
        dialog._on_save(event)
        assert skipped and dialog.new_passphrase == "pw"
        assert backup_boxes == ["The two passphrases are different. Type it again."]
        assert dialog.value().encrypt is True
        assert dialog.change_passphrase.IsEnabled()
        # Cancel at the passphrase keeps the dialog open.
        dialog.new_passphrase = None
        passphrases.answers = [None]
        skipped.clear()
        dialog._on_save(event)
        assert not skipped
    finally:
        dialog.Destroy()


# Restore: choose chats, and their groups (#450) ---------------------------------------

def test_restore_chooser_switches_rows_by_space_and_names_its_state(frame, env, monkeypatch):
    from thechatplace.ui.dialogs import RestoreChooserDialog
    said = []
    dialog = RestoreChooserDialog(frame, "Restore 3 chats from PC?", ["A, Claude", "B, Codex",
                                                                    "C, Claude"], say=said.append)
    try:
        assert dialog.list.GetString(0) == "Restore: A, Claude"
        assert dialog.restore.GetLabel().replace("&", "") == "Restore 3 Chats"
        dialog.toggle(1)
        assert dialog.list.GetString(1) == "Skip: B, Codex"
        assert said[-1] == "Skip, 2 of 3 chosen."
        assert dialog.chosen_indexes() == [0, 2]
        dialog._set_all(False)
        assert dialog.chosen_indexes() == [] and said[-1] == "0 of 3 chosen."
        assert dialog.restore.GetLabel().replace("&", "") == "Restore 0 Chats"
        shown = []
        monkeypatch.setattr(wx, "MessageBox", lambda text, *a, **k: shown.append(text) or wx.OK)
        event = wx.CommandEvent(wx.wxEVT_BUTTON, wx.ID_OK)
        skipped = []
        event.Skip = lambda skip=True: skipped.append(skip)
        dialog._on_go(event)
        assert shown and not skipped
        dialog._set_all(True)
        dialog._on_go(event)
        assert skipped
        # Space on the list switches the selected row.
        dialog.list.SetSelection(2)
        monkeypatch.setattr(wx.Window, "FindFocus", staticmethod(lambda: dialog.list))
        key = wx.KeyEvent(wx.wxEVT_CHAR_HOOK)
        key.SetKeyCode(wx.WXK_SPACE)
        dialog._on_list_key(key)
        assert dialog.list.GetString(2) == "Skip: C, Claude"
        assert dialog.list.GetName() == "Chats"
        # Enter on the list presses Restore, never switching the row (GTK
        # activates a row on Enter): with none chosen, it says so.
        dialog._set_all(False)
        enter = wx.KeyEvent(wx.wxEVT_CHAR_HOOK)
        enter.SetKeyCode(wx.WXK_RETURN)
        dialog._on_list_key(enter)
        assert len(shown) == 2 and dialog.chosen_indexes() == []
    finally:
        dialog.Destroy()


def test_backup_schedule_without_a_protected_store_cant_encrypt(frame, env):
    from thechatplace.ui.dialogs import BackupScheduleDialog
    dialog = BackupScheduleDialog(frame, backup.Schedule("daily", str(env["tmp"]), 5, True),
                                  can_encrypt=False)
    try:
        # Disabled, but an encrypted schedule stays encrypted (#452 review).
        assert not dialog.encrypt.IsEnabled() and dialog.value().encrypt
        assert "install secret-tool" in dialog.about.GetValue()
    finally:
        dialog.Destroy()


def test_saving_an_encrypted_schedule_keeps_the_passphrase_first(frame, env, monkeypatch,
                                                                 backup_boxes):
    from thechatplace.ui import main_frame
    dest = env["tmp"] / "enc-sched"
    dest.mkdir()
    kept = []

    class Fake:
        def __init__(self, parent, schedule, status="", **kwargs):
            self.new_passphrase = "pw"

        def ShowModal(self):
            return wx.ID_OK

        def value(self):
            return backup.Schedule("weekly", str(dest), 3, True)

        def Destroy(self):
            pass
    monkeypatch.setattr(main_frame, "BackupScheduleDialog", Fake)
    monkeypatch.setattr(platform_paths, "backup_secret_available", lambda: True)
    monkeypatch.setattr(platform_paths, "load_backup_secret", lambda: kept[-1] if kept else None)
    monkeypatch.setattr(platform_paths, "save_backup_secret", kept.append)
    monkeypatch.setattr(frame, "_run_scheduled_backup_if_due", lambda: None)
    frame.on_backup_schedule()
    assert kept == ["pw"] and backup.load_schedule().encrypt is True
    assert env["feedback"][-1].startswith("Backing up every week, encrypted to ")
    assert "enc-sched" in env["feedback"][-1]
    assert "pw" not in (env["tmp"] / "appdata" / "backup.json").read_text(encoding="utf-8")
    # The store refusing leaves the schedule as it was.
    def refuse(_text):
        raise OSError("no keychain")
    monkeypatch.setattr(platform_paths, "save_backup_secret", refuse)
    before = backup.load_schedule()
    frame.on_backup_schedule()
    assert "Couldn't keep the passphrase" in backup_boxes[-1]
    assert backup.load_schedule() == before


def test_an_empty_scheduled_passphrase_is_asked_for_again(frame, env, monkeypatch,
                                                           backup_boxes, passphrases):
    from thechatplace.ui.dialogs import BackupScheduleDialog
    dialog = BackupScheduleDialog(frame, backup.Schedule("daily", str(env["tmp"]), 5),
                                  can_encrypt=True)
    try:
        passphrases.answers = ["", "pw", "pw"]
        assert dialog._ask_passphrase() is True and dialog.new_passphrase == "pw"
        assert backup_boxes == ["Type a passphrase, or uncheck Encrypt."]
        passphrases.answers = ["x", "x"]
        dialog._ask_passphrase(changing=True)
        assert passphrases.messages[-2].startswith("Backups already made keep the passphrase")
    finally:
        dialog.Destroy()


def test_restore_brings_back_groups_and_hidden_for_chosen_chats(frame, env, monkeypatch):
    from records import assistant_block, text_block, user_text
    from thechatplace.groups import GroupStore
    from thechatplace.hidden import HiddenStore
    source = env["tmp"] / "grp-claude"
    data = env["tmp"] / "grp-tcp"
    for name in ("one", "two"):
        project = source / "projects" / f"C--{name}"
        project.mkdir(parents=True)
        (project / f"{name}-id.jsonl").write_text("".join(json.dumps(r) + "\n" for r in [
            user_text(f"Question {name}", entrypoint="cli", cwd=f"/old/{name}"),
            assistant_block(text_block("Reply"))]), encoding="utf-8")
    # The old computer's Chat Place had "one" in a group and "two" hidden.
    data.mkdir()
    old_groups = GroupStore(data / "groups.json")
    old_groups.create("Old work")
    old_groups.add("Old work", "terminal:one-id")
    HiddenStore(data / "hidden.json").hide("terminal:two-id")
    dest = env["tmp"] / "grp-backups"
    dest.mkdir()
    made = backup.create(dest, collectors=[
        lambda: backup.Inventory("claude", "Claude", items=backup.walk(source, "claude/home")),
        lambda: backup.Inventory("thechatplace", "TCP", items=backup.walk(data, "thechatplace/data"))]).path
    _fake_open_dialog(monkeypatch, made)
    chooser = _fake_chooser(monkeypatch)
    frame.on_restore_backup()
    assert pump(lambda: any(f.startswith("Restore finished") for f in env["boxes"]), timeout=30)
    keys = {c.native_id: c.key for c in frame._imported.store.all()}
    assert set(keys) == {"one-id", "two-id"}
    assert frame.groups.groups_of(keys["one-id"]) == ["Old work"]
    assert keys["two-id"] in frame.hidden and keys["one-id"] not in frame.hidden


def test_restore_of_only_the_chosen_chats(frame, env, monkeypatch):
    made = _backup_with_a_claude_chat(env)
    _fake_open_dialog(monkeypatch, made)
    _fake_chooser(monkeypatch, pick=[])          # chose none: nothing restored
    frame.on_restore_backup()
    assert pump(lambda: env["feedback"][-1] == "Restore cancelled. Nothing was restored.",
                timeout=30)
    assert frame._imported.store.all() == []



@msaa
def test_restore_chooser_list_is_named_for_screen_readers(frame):
    from thechatplace.ui.dialogs import RestoreChooserDialog
    dialog = RestoreChooserDialog(frame, "Restore 1 chat?", ["A, Claude"])
    try:
        status, name = dialog.list.GetAccessible().GetName(0)
        assert name == "Chats"
    finally:
        dialog.Destroy()


def test_an_encrypted_schedule_stays_encrypted_when_the_store_is_unavailable(frame, env):
    """#452 review: saving never quietly turns encryption off."""
    from thechatplace.ui.dialogs import BackupScheduleDialog
    dialog = BackupScheduleDialog(frame, backup.Schedule("daily", str(env["tmp"]), 5, True),
                                  can_encrypt=False)
    try:
        assert dialog.value().encrypt is True
    finally:
        dialog.Destroy()


def test_a_second_restore_doesnt_put_back_what_you_changed(frame, env, monkeypatch):
    from records import assistant_block, text_block, user_text
    from thechatplace.groups import GroupStore
    from thechatplace.hidden import HiddenStore
    source = env["tmp"] / "again-claude"
    data = env["tmp"] / "again-tcp"
    project = source / "projects" / "C--one"
    project.mkdir(parents=True)
    (project / "again-id.jsonl").write_text("".join(json.dumps(r) + "\n" for r in [
        user_text("Question", entrypoint="cli", cwd="/old/one"),
        assistant_block(text_block("Reply"))]), encoding="utf-8")
    data.mkdir()
    old = GroupStore(data / "groups.json")
    old.create("Old work")
    old.add("Old work", "terminal:again-id")
    HiddenStore(data / "hidden.json").hide("terminal:again-id")
    dest = env["tmp"] / "again-backups"
    dest.mkdir()
    made = backup.create(dest, collectors=[
        lambda: backup.Inventory("claude", "Claude", items=backup.walk(source, "claude/home")),
        lambda: backup.Inventory("thechatplace", "TCP", items=backup.walk(data, "thechatplace/data"))]).path
    _fake_open_dialog(monkeypatch, made)
    _fake_chooser(monkeypatch)
    frame.on_restore_backup()
    assert pump(lambda: any(f.startswith("Restore finished") for f in env["boxes"]), timeout=30)
    assert "1 of them hidden, as it was" in [f for f in env["boxes"] if f.startswith("Restore finished")][-1]
    key = frame._imported.store.all()[0].key
    # You take it out of the group and unhide it; restoring again leaves that alone.
    frame.groups.remove("Old work", key)
    frame.hidden.show(key)
    env["boxes"].clear()
    frame.on_restore_backup()
    assert pump(lambda: any(f.startswith("Restore finished") for f in env["boxes"]), timeout=30)
    assert frame.groups.groups_of(key) == [] and key not in frame.hidden


def _copilot_chat(frame, monkeypatch, native, title, **state):
    """An owned Copilot chat in agent mode, selected, for the tests below."""
    from thechatplace.providers.copilot_runtime import AGENT_MODE, CopilotChatState
    from thechatplace.sessions import OWN, SessionInfo
    settle(frame)
    frame.store.add(OwnSession(native, title, "C:/w", provider="copilot", started=True))
    info = SessionInfo(OWN, f"copilot:{native}", title, "C:/w", native, provider="copilot")
    monkeypatch.setattr(frame, "_selected_session", lambda: info)
    monkeypatch.setattr(frame, "_can_edit", lambda chat: True)
    frame._codex_states[info.key] = CopilotChatState(native, "idle", mode=AGENT_MODE, **state)
    return info


def test_a_copilot_mode_change_calls_after_once_however_it_ends(frame, env, monkeypatch):
    """Kelly's review of 8345ddd: Chat Permissions waits on after(), so it's
    called exactly once when the list is cancelled, when Auto's warning is
    answered No, and when Copilot confirms a switch."""
    from thechatplace.providers.copilot_runtime import AGENT_MODE, PLAN_MODE
    from thechatplace.ui import codex_chats
    from thechatplace.ui.dialogs import COPILOT_AUTO
    info = _copilot_chat(frame, monkeypatch, "cp-af", "After Copilot")
    monkeypatch.setattr(frame.sessions, "owned_action",
                        lambda action, record, *args: PLAN_MODE if action == "set_mode" else None)
    try:
        for chosen, box in ((None, wx.NO), (COPILOT_AUTO, wx.NO), (PLAN_MODE, wx.NO)):
            monkeypatch.setattr(frame, "_change_setting",
                                lambda title, prompt, choices, now, now_label='', chosen=chosen: chosen)
            monkeypatch.setattr(codex_chats.wx, "MessageBox", lambda *a, box=box, **k: box)
            called = []
            frame._change_copilot_mode(info, after=lambda: called.append(1))
            assert pump(lambda: called == [1]), chosen
            pump(lambda: False, timeout=0.3)
            assert called == [1], chosen
    finally:
        frame._codex_states.clear()


def test_chat_permissions_shows_auto_once_the_switch_is_done(frame, env, monkeypatch):
    """Kelly's review of 8345ddd: after choosing Auto from Chat Permissions,
    its mode reads Auto, not the agent mode it was in."""
    import dataclasses
    from thechatplace.providers.copilot_runtime import AGENT_MODE
    from thechatplace.ui import codex_chats
    from thechatplace.ui.dialogs import COPILOT_AUTO
    from thechatplace.ui.permission_hosts import CopilotPermissions
    info = _copilot_chat(frame, monkeypatch, "cp-cp", "Switching Copilot")
    record = frame.store.get("cp-cp", provider="copilot")

    def owned_action(action, record, *args):
        if action == "set_auto" and args == (True,):
            frame._codex_states[info.key] = dataclasses.replace(
                frame._codex_states[info.key], auto=True)
        return AGENT_MODE if action == "set_mode" else None
    monkeypatch.setattr(frame.sessions, "owned_action", owned_action)
    monkeypatch.setattr(frame, "_change_setting", lambda *args, **kwargs: COPILOT_AUTO)
    monkeypatch.setattr(codex_chats.wx, "MessageBox", lambda *a, **k: wx.YES)
    host = CopilotPermissions(frame, info, record)
    seen = []
    try:
        host.change_mode(lambda: seen.append(host.mode_text()))
        assert pump(lambda: seen)
        assert seen[0].startswith("Auto")
    finally:
        frame._codex_states.clear()


def test_answer_says_when_a_command_couldnt_be_kept_for_the_chat(frame, env, monkeypatch):
    """Kelly's review of 58c5f03: a command the store couldn't save is allowed
    once but not kept, and Answer says so rather than "kept"."""
    from thechatplace.providers.copilot import NOT_KEPT, AllowedNotKept
    from thechatplace.providers.copilot_auto_store import Kept
    from thechatplace.providers.copilot_runtime import (AGENT_MODE, COMMAND, CopilotChatState,
                                                         CopilotRequest)
    from thechatplace.ui import codex_chats
    info = _copilot_chat(frame, monkeypatch, "cp-nk", "Unsaved Copilot")
    request = CopilotRequest("perm-1", COMMAND, "call-1", title="Run a command",
                             command="npm test", choices=(("allow_once", "allow_once"),
                                                          ("reject_once", "reject_once")))
    state = CopilotChatState("cp-nk", "needs_you", "1", "inProgress", mode=AGENT_MODE,
                             requests=(request,))
    frame._codex_states[info.key] = state

    def owned_action(action, record, *args):
        if action == "chat_rule_candidate":
            return Kept("npm test")
        return AllowedNotKept(NOT_KEPT) if action == "allow_for_chat" else None
    monkeypatch.setattr(frame.sessions, "owned_action", owned_action)

    class Choosing(codex_chats.CodexPermissionDialog):
        def ShowModal(self):
            self.choice = "tcp_chat_rule"
            return wx.ID_OK
    monkeypatch.setattr(codex_chats, "CodexPermissionDialog", Choosing)
    try:
        frame._answer_codex_owned(info, state)
        assert pump(lambda: env["feedback"] and env["feedback"][-1] == NOT_KEPT)
    finally:
        frame._codex_states.clear()


def test_a_broken_rules_file_is_said_once(frame, env, monkeypatch):
    """Kelly's review of 58c5f03: the runtime puts RULES_PROBLEM in the chat's
    notice once a run; the window says a notice when it changes."""
    import dataclasses
    from thechatplace.providers.copilot_runtime import RULES_PROBLEM
    info = _copilot_chat(frame, monkeypatch, "cp-rp", "Rules Copilot")
    said = RULES_PROBLEM.format(problem="isn't JSON")
    try:
        state = dataclasses.replace(frame._codex_states[info.key], notice=said)
        before = len([s for s in env["feedback"] if said in s])
        frame._on_owned_update("copilot", state)
        frame._on_owned_update("copilot", state)
        assert pump(lambda: len([s for s in env["feedback"] if said in s]) == before + 1)
        pump(lambda: False, timeout=0.3)
        assert len([s for s in env["feedback"] if said in s]) == before + 1
    finally:
        frame._codex_states.clear()


# Export Chats (#461) ----------------------------------------------------------------------

def _fake_export_dialogs(monkeypatch, folder, pick=lambda rows: [0], fmt="md", ok=True):
    """Export Chats' chooser answers with ``pick(rows)``; the folder dialog
    with ``folder``."""
    from thechatplace.ui import main_frame

    class Chooser:
        made = []

        def __init__(self, parent, heading, rows, say=None, fmt=""):
            self.heading, self.rows, self.start_format = heading, list(rows), fmt
            Chooser.made.append(self)

        def ShowModal(self):
            return wx.ID_OK if ok else wx.ID_CANCEL

        def chosen_indexes(self):
            return pick(self.rows)

        def chosen_format(self):
            return fmt

        def Destroy(self):
            pass

    class Folders:
        asked = []

        def __init__(self, parent, message, defaultPath="", style=0):
            Folders.asked.append(message)

        def ShowModal(self):
            return wx.ID_OK

        def GetPath(self):
            return str(folder)

        def Destroy(self):
            pass

    monkeypatch.setattr(main_frame, "ExportChatsDialog", Chooser)
    monkeypatch.setattr(wx, "DirDialog", Folders)
    return Chooser, Folders


def test_export_chats_writes_only_the_chosen_ones(frame, env, monkeypatch):
    add_transcript(env, "C:\\G\\Repo", "cli-a", [user_text("Check the build"),
                                                 assistant_block(text_block("It passes."), "m1")])
    add_transcript(env, "C:\\G\\Repo", "cli-b", [user_text("Pick a name")])
    out = env["tmp"] / "exported"
    out.mkdir()
    chooser, folders = _fake_export_dialogs(
        monkeypatch, out, pick=lambda rows: [i for i, r in enumerate(rows) if r.startswith("Quiet one")],
        fmt="html")
    frame.on_export_chats()
    assert pump(lambda: chooser.made, timeout=20)   # found off the window's thread
    made = chooser.made[-1]
    # Only chats with a history are listed (Hub probe has none).
    assert sorted(r.split(",")[0] for r in made.rows) == ["Blocked one", "Quiet one"]
    assert any(r.startswith("Quiet one, Claude, Repo, last active ") for r in made.rows)
    assert made.heading.startswith("2 chats in the session list as it's filtered now")
    assert folders.asked[-1] == "Export 1 chat to which folder?"
    assert env["feedback"][-1] == "Exporting 1 chat. Progress is in the status bar."
    assert pump(lambda: any(b.startswith("Exported 1 chat to ") for b in env["boxes"]), timeout=20)
    files = sorted(p.name for p in out.iterdir())
    assert len(files) == 1 and files[0].startswith("Quiet one ") and files[0].endswith(".html")
    assert "It passes." in (out / files[0]).read_text(encoding="utf-8")
    assert frame._status_latest.startswith("Exported 1 chat to ")
    assert frame._export_many_job is None
    # The format and folder are offered again next time.
    frame.on_export_chats()
    assert pump(lambda: len(chooser.made) == 2, timeout=20)
    assert chooser.made[-1].start_format == "html"


def test_export_chats_offers_hidden_chats_only_when_the_list_shows_them(frame, env,
                                                                       monkeypatch):
    add_transcript(env, "C:\\G\\Repo", "cli-a", [user_text("Hello")])
    add_transcript(env, "C:\\G\\Repo", "cli-b", [user_text("Hello")])
    select(frame, "Blocked one")
    frame.on_hide()
    chooser, _folders = _fake_export_dialogs(monkeypatch, env["tmp"], ok=False)
    frame.on_export_chats()
    assert pump(lambda: chooser.made, timeout=20)
    assert [r.split(",")[0] for r in chooser.made[-1].rows] == ["Quiet one"]
    # Hidden ticked under Show: it's listed, so it's offered (#548).
    frame._apply_filter(sf.DEFAULT.with_cleared(sf.SHOW, {sf.ARCHIVED}))
    frame.on_export_chats()
    assert pump(lambda: len(chooser.made) == 2, timeout=20)
    assert sorted(r.split(",")[0] for r in chooser.made[-1].rows) == [
        "Blocked one", "Quiet one"]


def test_export_chats_with_nothing_to_export_says_so(frame, env, monkeypatch):
    chooser, _folders = _fake_export_dialogs(monkeypatch, env["tmp"])
    frame.on_export_chats()
    assert pump(lambda: env["boxes"], timeout=20)
    assert chooser.made == []
    assert env["boxes"][-1] == "There are no chats in the session list to export."
    assert frame._export_many_job is None


def test_export_chats_again_while_running_offers_to_stop(frame, env, monkeypatch):
    job = {"cancel": False}
    frame._export_many_job = job
    frame.on_export_chats()   # env's MessageBox answers Yes
    assert env["boxes"][-1] == "Chats are being exported. Stop?"
    assert job["cancel"] and env["feedback"][-1] == "Stopping the export."
    # It finished while the question was open: nothing to stop, nothing said.
    finished = {"cancel": False}
    frame._export_many_job = finished
    def answer(*a, **k):
        frame._export_many_job = None
        return wx.YES
    monkeypatch.setattr(wx, "MessageBox", answer)
    env["feedback"].clear()
    frame.on_export_chats()
    assert not finished["cancel"] and env["feedback"] == []


def test_export_chats_follows_each_chats_tool_activity_and_the_loaded_view(frame, env,
                                                                         monkeypatch):
    for cli in ("cli-a", "cli-b"):
        add_transcript(env, "C:\\G\\Repo", cli, [
            user_text("q"), assistant_block(tool_use_block("Bash", {"command": "ls"}, "t1"), "m1"),
            assistant_block(text_block(f"done {cli}"), "m2")])
    select(frame, "Blocked one")
    frame.tool_activity.add(frame._list_keys[frame.session_list.GetSelection()])
    # Quiet one is loaded, showing no tool activity: its export is the list as shown.
    select(frame, "Quiet one")
    frame.on_open_session()
    assert pump(lambda: frame._chat_loaded)
    out = env["tmp"] / "activity"
    out.mkdir()
    _fake_export_dialogs(monkeypatch, out, pick=lambda rows: list(range(len(rows))))
    frame.on_export_chats()
    assert pump(lambda: any(b.startswith("Exported 2 chats") for b in env["boxes"]), timeout=20)
    texts = {p.name.split(" ")[0]: p.read_text(encoding="utf-8") for p in out.iterdir()}
    assert "done cli-a" in texts["Quiet"] and "ls" not in texts["Quiet"]
    assert "done cli-b" in texts["Blocked"] and "ls" in texts["Blocked"]


def test_export_chats_dialog_starts_with_none_chosen(frame, env, monkeypatch):
    from thechatplace.ui.dialogs import ExportChatsDialog
    said = []
    dialog = ExportChatsDialog(frame, "2 chats.", ["A, Claude", "B, Codex"], say=said.append,
                               fmt="txt")
    try:
        assert dialog.GetTitle() == "Export Chats"
        assert dialog.list.GetString(0) == "Skip: A, Claude"
        assert dialog.go.GetLabel().replace("&", "") == "Export 0 Chats"
        assert dialog.chosen_format() == "txt"
        dialog.format.SetSelection(1)
        assert dialog.chosen_format() == "html"
        dialog.toggle(1)
        assert dialog.list.GetString(1) == "Export: B, Codex"
        assert said[-1] == "Export, 1 of 2 chosen." and dialog.chosen_indexes() == [1]
        assert dialog.go.GetLabel().replace("&", "") == "Export 1 Chat"
        dialog._set_all(False)
        event = wx.CommandEvent(wx.wxEVT_BUTTON, wx.ID_OK)
        skipped = []
        event.Skip = lambda skip=True: skipped.append(skip)
        dialog._on_go(event)
        assert env["boxes"][-1] == "Choose at least one chat to export, or Cancel." and not skipped
        assert dialog.format.GetName() == "Format"
    finally:
        dialog.Destroy()


def _restart_copilot(frame, monkeypatch, *, warning="", result=True, failed=False):
    """What Restart Copilot asks of the provider, recorded; ``failed`` raises."""
    from thechatplace.ui import permission_hosts  # noqa: F401
    calls = []

    def owned_action(action, record, *args):
        calls.append(action)
        if action == "restart_warning":
            return warning
        if action == "restart":
            if failed:
                raise ValueError("Copilot couldn't be stopped.")
            return result
        if action == "ready":
            return True
        return []
    monkeypatch.setattr(frame.sessions, "owned_action", owned_action)
    return calls


def test_restart_copilot_warns_first_with_no_the_default(frame, env, monkeypatch):
    """Kelly's review of 5d378b4: the way out of a stuck chat, without closing
    The Chat Place, that ends other chats' work only if you say so."""
    _copilot_chat(frame, monkeypatch, "cp-rs", "Restart Copilot")
    warning = "1 other Copilot chat is running a turn or a program. Restart it anyway?"
    calls = _restart_copilot(frame, monkeypatch, warning=warning)

    def drive(dialog):
        assert pump(lambda: not dialog.busy)         # its list has been read
        assert dialog.restart_btn.GetLabelText() == "Restart Copilot"
        dialog.on_restart()
        assert pump(lambda: not dialog.busy)
        assert "restart" not in calls               # answered No
        dialog.on_restart()
        assert pump(lambda: not dialog.busy and "restart" in calls)
        return True
    try:
        result, asked = _chat_permissions(frame, monkeypatch, drive, [wx.NO, wx.YES])
    finally:
        frame._codex_states.clear()
    assert result
    assert [text for text, _style in asked] == [warning, warning]
    assert all(style & wx.NO_DEFAULT and style & wx.YES_NO for _text, style in asked)
    assert any("Copilot stopped" in said for said in env["feedback"])


def test_restart_copilot_with_nothing_to_warn_about_just_does_it(frame, env, monkeypatch):
    _copilot_chat(frame, monkeypatch, "cp-rn", "Restart Copilot")
    calls = _restart_copilot(frame, monkeypatch)

    def drive(dialog):
        assert pump(lambda: not dialog.busy)
        dialog.on_restart()
        assert pump(lambda: not dialog.busy and "restart" in calls)
        return dialog.note.GetValue()
    try:
        note, asked = _chat_permissions(frame, monkeypatch, drive)
    finally:
        frame._codex_states.clear()
    assert asked == []
    assert "Restart Copilot" in note
    assert any("Copilot stopped" in said for said in env["feedback"])


def test_restart_copilot_says_when_copilot_wasnt_running(frame, env, monkeypatch):
    _copilot_chat(frame, monkeypatch, "cp-rw", "Restart Copilot")
    calls = _restart_copilot(frame, monkeypatch, result=False)

    def drive(dialog):
        assert pump(lambda: not dialog.busy)
        dialog.on_restart()
        return pump(lambda: not dialog.busy and "restart" in calls)
    try:
        _chat_permissions(frame, monkeypatch, drive)
    finally:
        frame._codex_states.clear()
    assert any("wasn't running" in said for said in env["feedback"])


def test_restart_copilot_says_if_it_failed(frame, env, monkeypatch):
    _copilot_chat(frame, monkeypatch, "cp-rf", "Restart Copilot")
    calls = _restart_copilot(frame, monkeypatch, failed=True)

    def drive(dialog):
        assert pump(lambda: not dialog.busy)
        dialog.on_restart()
        return pump(lambda: not dialog.busy and "restart" in calls)
    try:
        _result, asked = _chat_permissions(frame, monkeypatch, drive)
    finally:
        frame._codex_states.clear()
    assert any("couldn't be stopped" in text for text, _style in asked)
    assert not any("Copilot stopped" in said for said in env["feedback"])


def test_restart_copilot_says_a_failure_when_the_dialog_has_closed(frame, env, monkeypatch):
    from thechatplace.ui.permission_hosts import CopilotPermissions
    info = _copilot_chat(frame, monkeypatch, "cp-rg", "Restart Copilot")
    record = frame.store.get("cp-rg", provider="copilot")
    _restart_copilot(frame, monkeypatch, failed=True)
    told = []
    host = CopilotPermissions(frame, info, record)
    try:
        host.restart(lambda problem: told.append(problem) or False)   # False: it's gone
        assert pump(lambda: told)
        assert env["feedback"][0] == "Restarting Copilot." or "Restarting Copilot." in env["feedback"]
        assert any("couldn't be stopped" in said for said in env["feedback"])
    finally:
        frame._codex_states.clear()


def test_restart_copilot_opens_the_open_chat_again(frame, env, monkeypatch):
    info = _copilot_chat(frame, monkeypatch, "cp-ro", "Restart Copilot")
    monkeypatch.setattr(frame, "_open", info)
    prepared = []
    monkeypatch.setattr(frame, "_prepare_codex_owned", prepared.append)
    ready = [False]
    monkeypatch.setattr(frame.sessions, "owned_action",
                        lambda action, record, *args: ready[0] if action == "ready" else None)
    try:
        frame._reopen_copilot_chat()
        assert prepared == [frame._open_generation]
        assert frame._codex_preparing[info.key] == frame._open_generation
        frame._codex_preparing.clear()
        prepared.clear()
        ready[0] = True                              # already opened
        frame._reopen_copilot_chat()
        assert prepared == [] and not frame._codex_preparing
    finally:
        frame._codex_states.clear()


def test_restart_copilot_says_to_wait_while_its_list_is_read(frame, env, monkeypatch):
    # Pressed before the list is in: says so, on the button, and does nothing.
    _copilot_chat(frame, monkeypatch, "cp-rb", "Restart Copilot")
    calls = _restart_copilot(frame, monkeypatch)

    def drive(dialog):
        dialog.busy = "Still checking what this chat allows. Try again in a moment."
        dialog.on_restart()
        return list(calls)
    try:
        seen, asked = _chat_permissions(frame, monkeypatch, drive)
    finally:
        frame._codex_states.clear()
    assert "restart" not in seen and "restart_warning" not in seen
    assert asked and asked[0][0].startswith("Still checking")


def test_only_a_copilot_chat_gets_restart_copilot(frame, env, fake_runner, monkeypatch):
    select(frame, "Hub probe")
    frame.on_open_session()
    result, _asked = _chat_permissions(frame, monkeypatch, lambda dialog: dialog.restart_btn)
    assert result is None


def _copilot_permissions_host(frame, tmp_path, monkeypatch, rules_text):
    from thechatplace.own_store import OwnSession
    from thechatplace.providers import copilot_auto_store
    from thechatplace.ui.permission_hosts import CopilotPermissions
    path = tmp_path / "copilot-rules.json"
    path.write_text(rules_text, encoding="utf-8")
    monkeypatch.setattr(copilot_auto_store, "rules_file", lambda: path)
    record = OwnSession("probe", "Copilot preview", str(tmp_path), provider="copilot", started=True)
    return CopilotPermissions(frame, record.to_info(), record)


def test_chat_permissions_says_why_when_every_copilot_rule_is_unusable(frame, tmp_path, monkeypatch):
    host = _copilot_permissions_host(frame, tmp_path, monkeypatch,
                                     '{"allow": ["npm *", "git commit -m x"]}')
    said = []
    host.native(said.append)
    assert pump(lambda: said)
    assert "You have no rules" not in said[0]
    assert "npm *" in said[0] and "isn't used" in said[0] and "git commit -m x" in said[0]


def test_chat_permissions_removal_names_copilot_and_comes_first_with_what_asks(frame, tmp_path, monkeypatch):
    from thechatplace import chat_permissions
    from thechatplace.providers.copilot_runtime import AGENT_MODE, CopilotChatState
    host = _copilot_permissions_host(frame, tmp_path, monkeypatch, "{}")
    row = chat_permissions.PermissionRow("x", "Exactly this command: npm test.", "", 0)
    text = chat_permissions.confirm_text(row, [row], after=host.removal_effect)
    assert "Copilot asks again" in text and "Claude" not in text
    frame._codex_states[host.info.key] = CopilotChatState(
        "probe", "idle", mode=AGENT_MODE, auto=True, location_changed=True,
        auto_allowed=((1, "Command: Get-ChildItem"),))
    assert host.note().startswith("Commands in this chat ask until you use Restart Copilot")
    assert "Get-ChildItem" not in host.note() and "Get-ChildItem" in host.note_last()


def test_a_backup_that_finished_behind_its_stop_question_isnt_stopped(frame, monkeypatch):
    """Yes, to a question about a backup that's already done, said "Stopping
    the backup." with nothing running, and it stayed in the status bar."""
    import wx
    job = {"progress": (92, 100), "cancel": False}
    frame._backup_job = job
    said = []
    monkeypatch.setattr(frame, '_feedback', said.append)

    def finished_meanwhile(*args, **kwargs):
        frame._backup_job = None
        return wx.YES

    monkeypatch.setattr(wx, 'MessageBox', finished_meanwhile)
    frame.on_back_up_now()
    assert not job["cancel"] and not said


def test_reading_usage_leaves_the_status_bar_when_its_done(frame, monkeypatch):
    frame._open = dataclasses.replace(frame._snapshot.sessions[0], provider='copilot')
    monkeypatch.setattr(frame, '_require_capability', lambda *args: True)
    callbacks = []
    monkeypatch.setattr(frame, '_codex_work', lambda action, done: callbacks.append(done))
    monkeypatch.setattr(frame, '_modal', lambda *_: None)
    frame.on_usage()
    assert frame._status_latest == 'Reading Copilot usage.'
    callbacks[0](['Line'], False)
    assert frame._status_latest != 'Reading Copilot usage.'
    frame.on_usage()
    frame._status('Something newer.')
    callbacks[1](['Line'], False)
    assert frame._status_latest == 'Something newer.'


def test_a_chat_claude_moves_into_a_worktree_follows_it_and_says_so(frame, env):
    # #561: Claude Code carries on in the worktree in later turns, so the
    # chat's folder follows it, and you hear where it went.
    import json as _json
    from records import user_text
    start = env["tmp"] / "Start"
    start.mkdir()
    moved = start / ".claude" / "worktrees" / "wt1"
    moved.mkdir(parents=True)
    frame.store.add(OwnSession("moving-1", "Mover", str(start), last_activity_ms=1))
    path = platform_paths.direct_transcript_path(str(start), "moving-1")
    path.parent.mkdir(parents=True, exist_ok=True)
    # The record Claude Code writes, then ordinary records in the worktree.
    records = [user_text("Make a worktree", cwd=str(start), entrypoint="sdk-cli"),
               {"type": "relocated", "sessionId": "moving-1", "relocatedCwd": str(moved)},
               user_text("next", cwd=str(moved), entrypoint="sdk-cli")]
    path.write_text("".join(_json.dumps(r) + "\n" for r in records), encoding="utf-8")
    frame._note_worktree_move("moving-1", "Mover")
    assert pump(lambda: frame.store.get("moving-1").cwd == str(moved), timeout=15)
    assert frame._last_announcement.startswith("Mover moved to worktree wt1")
    # Once it's there, nothing more is said.
    frame._last_announcement = ""
    frame._note_worktree_move("moving-1", "Mover")
    pump(lambda: False, timeout=1)
    assert frame._last_announcement == ""


def test_a_chat_started_in_a_worktree_subfolder_stays_there(frame, env):
    # #561 review: a subfolder's cwd isn't a move to the worktree's top.
    import json as _json
    from records import user_text
    folder = env["tmp"] / "Repo" / ".claude" / "worktrees" / "wt1" / "src"
    folder.mkdir(parents=True)
    frame.store.add(OwnSession("sub-1", "In a subfolder", str(folder), last_activity_ms=1))
    path = platform_paths.direct_transcript_path(str(folder), "sub-1")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(_json.dumps(user_text("hi", cwd=str(folder), entrypoint="sdk-cli")) + "\n",
                    encoding="utf-8")
    frame._note_worktree_move("sub-1", "In a subfolder")
    pump(lambda: False, timeout=1)
    assert frame.store.get("sub-1").cwd == str(folder)


@pytest.mark.parametrize("snapshot,said", [
    # Still refreshing after discovery's brief wait: shown from the last list, not unavailable.
    (hub.Snapshot(stale_providers={"codex", "muse"}, pending_providers={"codex", "muse"}), None),
    # A refresh of an earlier outage that hasn't finished yet is still an outage.
    (hub.Snapshot(stale_providers={"codex", "muse"}, provider_errors={"muse": "Session discovery unavailable"}),
     "Muse Code discovery unavailable; listed chats may be out of date."),
])
def test_f5_names_only_providers_whose_discovery_failed(frame, monkeypatch, snapshot, said):
    """Every F5 found Codex and Muse still refreshing (they take a second or
    two; discovery waits 0.05) and called them unavailable."""
    settle(frame)
    frame._first_snapshot = False
    told = []
    monkeypatch.setattr(frame, "_feedback", told.append)
    monkeypatch.setattr(frame.sessions, "collect", lambda *args, **kwargs: snapshot)
    frame.refresh_sessions(force=True)
    assert pump(lambda: not frame._snapshot_busy) and told
    if said is None:
        assert "discovery unavailable" not in told[-1]
    else:
        assert told[-1].endswith(said)



def test_an_outage_that_says_why_is_announced_with_its_reason(frame, monkeypatch):
    """Muse Code updated itself to a build the app hadn't checked, and all it
    said was "discovery is unavailable" (#701). The reason is the app's own
    words, so it's said, on the outage and on F5."""
    settle(frame)
    frame._first_snapshot = False
    told = []
    monkeypatch.setattr(frame, "_feedback", told.append)
    reason = "Muse Code 1.4.99 isn't compatible with this version of The Chat Place yet."
    snapshot = hub.Snapshot(stale_providers={"muse"}, provider_errors={"muse": reason},
                            newly_failed_providers={"muse"})
    monkeypatch.setattr(frame.sessions, "collect", lambda *args, **kwargs: snapshot)
    frame.refresh_sessions(force=True)
    assert pump(lambda: not frame._snapshot_busy) and told
    assert told[-1] == reason + " Its listed chats may be out of date."
    assert any(line.endswith(" " + reason + " Its listed chats may be out of date.")
               for line in told[:-1])
    told.clear()
    snapshot.newly_failed_providers = set()
    frame.refresh_sessions(force=True)
    assert pump(lambda: not frame._snapshot_busy) and told
    assert told[-1].endswith(" " + reason + " Its listed chats may be out of date.")
    assert "discovery unavailable" not in told[-1]


# -- prompt suggestions (#474) ---------------------------------------------------------------


def _suggested(frame, fake_runner, text="write the script"):
    """A turn on Hub probe that ends with a suggestion, as Claude Code sends
    one: after the result, before the turn's end."""
    runner = _start(frame, fake_runner)
    frame._on_turn_event({"id": "own-1"}, "Hub probe", TurnEvent("suggestion", text=text))
    frame._on_turn_event({"id": "own-1"}, "Hub probe", TurnEvent("finished", text="Done."))
    return runner


def test_turns_ask_for_suggestions_only_when_settings_say(frame, fake_runner):
    assert _start(frame, fake_runner).suggestions is False
    frame._runners.clear()
    frame.speech.prompt_suggestions = True
    frame.reply_text.SetValue("again")
    frame.on_send()
    assert fake_runner.instances[-1].suggestions is True


def test_a_suggestion_goes_in_the_empty_box_selected_with_its_sound(frame, env, fake_runner):
    frame.speech.sounds_on = True
    _suggested(frame, fake_runner)
    assert frame.reply_text.GetValue() == "write the script"
    # Selected, so typing replaces it.
    # All of it: a Windows rich edit box's select-all takes in its closing
    # paragraph mark too, so the end can be one past the text.
    start, end = frame.reply_text.GetSelection()
    assert start == 0 and end >= frame.reply_text.GetLastPosition()
    assert env["sounds"][-1] == "suggested"
    # Nothing is said about it: the reply only (Kelly, 2026-11-23).
    assert env["spoken"][-1] == "Hub probe replied. Done."
    assert not any("write the script" in s for s in env["feedback"])
    assert announce.PROMPT_SUGGESTED not in env["feedback"] + env["spoken"]


def test_with_sounds_off_a_suggestion_is_said_by_its_event_name(frame, env, fake_runner):
    """Kelly, 0.6.3 review: no sound to tell you, so its words, never the
    suggestion itself (#550 will settle this for every event)."""
    frame.speech.sounds_on = False
    _suggested(frame, fake_runner)
    assert frame.reply_text.GetValue() == "write the script"
    assert "suggested" not in env["sounds"]
    assert env["feedback"][-1] == announce.PROMPT_SUGGESTED
    assert not any("write the script" in s for s in env["feedback"] + env["spoken"])


def test_muted_sounds_say_the_suggestion_too(frame, env, fake_runner):
    frame.speech.sounds_on = True
    frame.speech.sounds_muted = True
    _suggested(frame, fake_runner)
    assert "suggested" not in env["sounds"]
    assert env["feedback"][-1] == announce.PROMPT_SUGGESTED
    assert not any("write the script" in s for s in env["feedback"] + env["spoken"])


@pytest.mark.parametrize("explicit_none", [False, True])
def test_a_scheme_without_the_sound_says_the_suggestion(frame, env, fake_runner, explicit_none):
    """A scheme of your own from before Prompt suggested (no entry), or with
    None chosen for it: no sound will tell you, so its words do."""
    from thechatplace import sound_events as se
    sid = "user-" + "e" * 32
    events = {e.key: se.built_in_ref(e.sound, "wood") for e in se.EVENTS if e.id != se.SUGGESTED}
    if explicit_none:
        events["PromptSuggested"] = "none"
    frame.speech.sound_schemes = {sid: {"name": "Mine", "events": events}}
    frame.speech.sound_scheme = sid
    frame.speech.sounds_on = True
    _suggested(frame, fake_runner)
    assert "suggested" not in env["sounds"]
    assert env["feedback"][-1] == announce.PROMPT_SUGGESTED


def test_during_a_presentation_the_suggestion_is_said(frame, env, fake_runner, monkeypatch):
    """Its sound holds back in a presentation or full-screen program, as
    sounds that just happen do; the reply is still said, so this is too."""
    from thechatplace.ui import sound_host
    monkeypatch.setattr(sound_host, "quiet_now", lambda: True)
    frame.speech.sounds_on = True
    _suggested(frame, fake_runner)
    assert "suggested" not in env["sounds"]
    assert env["feedback"][-1] == announce.PROMPT_SUGGESTED


def test_silent_announcements_say_nothing_but_fill_the_box(frame, env, fake_runner):
    frame.speech.sounds_on = False
    frame.speech.announce = speech.ANNOUNCE_SILENT
    _suggested(frame, fake_runner)
    assert frame.reply_text.GetValue() == "write the script"
    assert announce.PROMPT_SUGGESTED not in env["feedback"] + env["spoken"]


def test_coming_back_with_sounds_off_stays_quiet(frame, env, fake_runner):
    frame.speech.sounds_on = False
    _suggested(frame, fake_runner)
    said = list(env["feedback"])
    frame._save_draft()
    frame.reply_text.ChangeValue("")
    frame._place_suggestion(sound=False)
    assert frame.reply_text.GetValue() == "write the script"
    assert env["feedback"] == said


def test_a_box_with_text_in_it_is_never_touched(frame, env, fake_runner):
    frame.speech.sounds_on = True
    _start(frame, fake_runner)
    frame.reply_text.SetValue("my own draft")
    frame._on_turn_event({"id": "own-1"}, "Hub probe", TurnEvent("suggestion", text="other"))
    frame._on_turn_event({"id": "own-1"}, "Hub probe", TurnEvent("finished", text="Done."))
    assert frame.reply_text.GetValue() == "my own draft"
    assert "suggested" not in env["sounds"]


def test_no_suggestion_nothing_in_the_box(frame, fake_runner):
    _start(frame, fake_runner)
    frame._on_turn_event({"id": "own-1"}, "Hub probe", TurnEvent("finished", text="Done."))
    assert frame.reply_text.GetValue() == ""


def test_a_failed_turn_offers_nothing(frame, fake_runner):
    _start(frame, fake_runner)
    frame._on_turn_event({"id": "own-1"}, "Hub probe", TurnEvent("suggestion", text="retry"))
    frame._on_turn_event({"id": "own-1"}, "Hub probe",
                         TurnEvent("failed", text="Stopped.", is_error=True))
    # Your own message may come back to the box, as it always has; the
    # suggestion doesn't.
    assert "retry" not in frame.reply_text.GetValue()
    assert "own-1" not in frame._suggestions


def test_more_work_after_a_suggestion_drops_it(frame, fake_runner):
    # A reply with a suggestion, then a steered message taken in and answered:
    # the suggestion was for the first reply, not the turn's last.
    _start(frame, fake_runner)
    for event in (TurnEvent("suggestion", text="old idea"), TurnEvent("steer_taken", data={}),
                  TurnEvent("finished", text="Done.")):
        frame._on_turn_event({"id": "own-1"}, "Hub probe", event)
    assert frame.reply_text.GetValue() == ""


def test_nothing_offered_after_background_work(frame, fake_runner):
    _start(frame, fake_runner)
    frame._on_turn_event({"id": "own-1"}, "Hub probe", TurnEvent("suggestion", text="go on"))
    frame._on_turn_event({"id": "own-1"}, "Hub probe",
                         TurnEvent("finished", data={"after_background": True}))
    assert frame.reply_text.GetValue() == ""


def test_an_api_chat_never_takes_one(frame, fake_runner):
    # How a chat is charged is fixed when it's made (#658).
    frame.store.add(OwnSession("api-1", "On credits", frame.store.get("own-1").cwd,
                               billing="api"))
    frame._runners["api-1"] = fake_runner([], "", "", None)
    frame._on_turn_event({"id": "api-1"}, "On credits", TurnEvent("suggestion", text="go on"))
    assert "api-1" not in frame._suggestion_due


def test_slash_commands_dont_ask(frame, fake_runner):
    frame.speech.prompt_suggestions = True
    assert _start(frame, fake_runner, text="/compact").suggestions is False


def test_sending_the_suggestion_as_it_is_clears_it(frame, fake_runner):
    _suggested(frame, fake_runner)
    frame.on_send()
    assert fake_runner.instances[-1].prompt == "write the script"
    assert frame._suggestions == {} and frame.reply_text.GetValue() == ""


def test_an_untouched_suggestion_isnt_your_draft_and_comes_back(frame, env, fake_runner):
    _suggested(frame, fake_runner)
    frame._save_draft()  # as leaving the chat does
    assert frame._drafts["own-1"] == ""
    frame.reply_text.ChangeValue("")
    frame._place_suggestion()
    assert frame.reply_text.GetValue() == "write the script"


def test_a_changed_suggestion_is_your_draft_and_isnt_put_back(frame, fake_runner):
    _suggested(frame, fake_runner)
    frame.reply_text.SetValue("write the script, with tests")
    frame._save_draft()
    assert frame._drafts["own-1"] == "write the script, with tests"
    assert "own-1" not in frame._suggestions


def test_a_cleared_suggestion_is_gone(frame, fake_runner):
    _suggested(frame, fake_runner)
    frame.reply_text.SetValue("")
    frame._save_draft()
    assert "own-1" not in frame._suggestions


def test_another_chats_suggestion_waits_for_it(frame, env, fake_runner):
    _start(frame, fake_runner)
    frame._open = None  # the user went elsewhere
    frame._on_turn_event({"id": "own-1"}, "Hub probe", TurnEvent("suggestion", text="go on"))
    frame._on_turn_event({"id": "own-1"}, "Hub probe", TurnEvent("finished", text="Done."))
    assert frame._suggestions == {"own-1": "go on"}
    select(frame, "Hub probe")
    frame.on_open_session()
    assert frame.reply_text.GetValue() == "go on"


def test_turning_the_setting_off_takes_it_out_of_the_box(frame, fake_runner):
    _suggested(frame, fake_runner)
    frame.drop_all_suggestions()
    assert frame.reply_text.GetValue() == "" and frame._suggestions == {}


def test_the_whole_suggestion_goes_in_line_breaks_and_all(frame, fake_runner):
    _suggested(frame, fake_runner, text="write it\nthen test it")
    assert frame.reply_text.GetValue() == "write it\nthen test it"


def test_settings_has_the_suggestions_box(frame):
    from thechatplace.ui.dialogs import SettingsDialog
    dialog = SettingsDialog(frame, speech.SpeechSettings(), speech.default_options())
    try:
        box = dialog.suggestions
        assert " ".join(box.GetLabel().split()).startswith("Suggest what to send next")
        assert not box.GetValue() and dialog.get_settings().prompt_suggestions is False
        box.SetValue(True)
        assert dialog.get_settings().prompt_suggestions is True
    finally:
        dialog.Destroy()


def test_said_once_when_claude_code_isnt_offering_them(frame, env, fake_runner, monkeypatch):
    # #709: with the account's flag off, none ever come; say so once a run.
    from thechatplace import announce
    monkeypatch.setattr(platform_paths, "claude_offers_prompt_suggestions", lambda: False)
    frame.speech.prompt_suggestions = True
    for text in ("first", "second"):
        _start(frame, fake_runner, text=text)
        frame._on_turn_event({"id": "own-1"}, "Hub probe", TurnEvent("finished", text="Done."))
    assert env["feedback"].count(announce.SUGGESTIONS_NOT_OFFERED) == 1


def test_not_said_when_the_flag_is_on_or_unknown(frame, env, fake_runner, monkeypatch):
    from thechatplace import announce
    frame.speech.prompt_suggestions = True
    for flag in (True, None):
        monkeypatch.setattr(platform_paths, "claude_offers_prompt_suggestions", lambda f=flag: f)
        _start(frame, fake_runner, text=f"try {flag}")
        frame._on_turn_event({"id": "own-1"}, "Hub probe", TurnEvent("finished", text="Done."))
    assert announce.SUGGESTIONS_NOT_OFFERED not in env["feedback"]


def test_not_said_when_the_setting_is_off(frame, env, fake_runner, monkeypatch):
    from thechatplace import announce
    monkeypatch.setattr(platform_paths, "claude_offers_prompt_suggestions", lambda: False)
    _start(frame, fake_runner)
    frame._on_turn_event({"id": "own-1"}, "Hub probe", TurnEvent("finished", text="Done."))
    assert announce.SUGGESTIONS_NOT_OFFERED not in env["feedback"]


def test_settings_says_when_claude_code_isnt_offering_them(frame, monkeypatch):
    from thechatplace.ui.dialogs import SettingsDialog
    monkeypatch.setattr(platform_paths, "claude_offers_prompt_suggestions", lambda: False)
    dialog = SettingsDialog(frame, speech.SpeechSettings(), speech.default_options())
    try:
        label = " ".join(dialog.suggestions.GetLabel().split())
        assert "isn't offering suggestions to your account yet" in label
    finally:
        dialog.Destroy()


def test_a_message_given_back_replaces_an_untouched_suggestion(frame, fake_runner):
    # #709 review: it went in front of the suggestion, which then went with it.
    _suggested(frame, fake_runner)
    frame._give_back("own-1", "my steered message", True)
    assert frame.reply_text.GetValue() == "my steered message"
    assert "own-1" not in frame._suggestions


def test_a_message_given_back_still_goes_before_your_own_text(frame, fake_runner):
    _start(frame, fake_runner)
    frame.reply_text.SetValue("typed since")
    frame._give_back("own-1", "my steered message", True)
    assert frame.reply_text.GetValue() == "my steered message\n\ntyped since"


def test_a_command_put_in_replaces_an_untouched_suggestion(frame, fake_runner):
    # #709 review: "/compact write the script".
    _suggested(frame, fake_runner)
    frame._insert_command("compact")
    assert frame.reply_text.GetValue().strip() == "/compact"
    assert "own-1" not in frame._suggestions


def test_going_back_to_a_chat_puts_it_back_quietly(frame, env, fake_runner):
    frame.speech.sounds_on = True
    _suggested(frame, fake_runner)
    before = env["sounds"].count("suggested")
    frame._save_draft()
    frame.reply_text.ChangeValue("")
    frame._place_suggestion(sound=False)
    assert frame.reply_text.GetValue() == "write the script"
    assert env["sounds"].count("suggested") == before


# -- the end of a list (#714) ----------------------------------------------------------------


def _edge_key(code, **mods):
    event = wx.KeyEvent(wx.wxEVT_CHAR_HOOK)
    event.SetKeyCode(code)
    for name, down in mods.items():
        getattr(event, f"Set{name}Down")(down)
    return event


def test_the_edge_sound_at_the_top_and_bottom_of_the_session_list(frame, env):
    from thechatplace import sound_events as se
    frame.speech.sounds_on = True
    listing = frame.session_list
    listing.SetSelection(0)
    frame._list_end_cue(_edge_key(wx.WXK_UP), wx.WXK_UP, listing)
    assert env["sounds"] == [se.LIST_END]
    frame._list_end_held = None  # let go
    frame._list_end_cue(_edge_key(wx.WXK_HOME), wx.WXK_HOME, listing)
    listing.SetSelection(listing.GetCount() - 1)
    frame._list_end_held = None
    frame._list_end_cue(_edge_key(wx.WXK_DOWN), wx.WXK_DOWN, listing)
    frame._list_end_held = None
    frame._list_end_cue(_edge_key(wx.WXK_END), wx.WXK_END, listing)
    assert env["sounds"] == [se.LIST_END] * 4


def test_no_edge_sound_away_from_the_ends_or_with_a_modifier(frame, env):
    frame.speech.sounds_on = True
    listing = frame.session_list
    listing.SetSelection(1)  # a middle row: Up and Down move
    for code in (wx.WXK_UP, wx.WXK_DOWN):
        frame._list_end_cue(_edge_key(code), code, listing)
    listing.SetSelection(0)
    frame._list_end_cue(_edge_key(wx.WXK_UP, Shift=True), wx.WXK_UP, listing)
    frame._list_end_cue(_edge_key(wx.WXK_DOWN), wx.WXK_DOWN, listing)  # Down at the top moves
    # Not in the message box either.
    frame._list_end_cue(_edge_key(wx.WXK_UP), wx.WXK_UP, frame.reply_text)
    assert env["sounds"] == []


def test_a_held_key_plays_the_edge_once(frame, env):
    from thechatplace import sound_events as se
    frame.speech.sounds_on = True
    listing = frame.session_list
    listing.SetSelection(0)
    for _repeat in range(4):  # Up held: the key repeats
        frame._list_end_cue(_edge_key(wx.WXK_UP), wx.WXK_UP, listing)
    assert env["sounds"] == [se.LIST_END]
    frame._on_list_key_up(wx.KeyEvent(wx.wxEVT_KEY_UP))  # let go
    frame._list_end_cue(_edge_key(wx.WXK_UP), wx.WXK_UP, listing)
    assert env["sounds"] == [se.LIST_END] * 2


def test_the_edge_sound_in_the_messages_list_and_not_in_an_empty_one(frame, env, fake_runner):
    from thechatplace import sound_events as se
    frame.speech.sounds_on = True
    frame.chat_list.Clear()
    frame._list_end_cue(_edge_key(wx.WXK_UP), wx.WXK_UP, frame.chat_list)
    assert env["sounds"] == []  # empty: it says so already
    frame.chat_list.Append("one")
    frame.chat_list.Append("two")
    frame.chat_list.SetSelection(1)
    frame._list_end_cue(_edge_key(wx.WXK_END), wx.WXK_END, frame.chat_list)
    assert env["sounds"] == [se.LIST_END]


def test_the_edge_sound_through_the_real_key_path(frame, env, monkeypatch):
    """The window's char hook plays it, and a real key-up on the list lets the
    next press play it again (#714 review): not just the helper called directly."""
    from thechatplace import sound_events as se
    frame.speech.sounds_on = True
    listing = frame.session_list
    listing.SetSelection(0)
    monkeypatch.setattr(wx.Window, "FindFocus", staticmethod(lambda: listing))
    for _repeat in range(3):
        frame._on_char_hook(_edge_key(wx.WXK_UP))
    assert env["sounds"] == [se.LIST_END]
    up = wx.KeyEvent(wx.wxEVT_KEY_UP)
    up.SetEventObject(listing)
    listing.GetEventHandler().ProcessEvent(up)
    frame._on_char_hook(_edge_key(wx.WXK_UP))
    assert env["sounds"] == [se.LIST_END] * 2
    assert listing.GetSelection() == 0


def test_the_numpad_arrows_play_the_edge_sound_too(frame, env):
    from thechatplace import sound_events as se
    frame.speech.sounds_on = True
    listing = frame.session_list
    listing.SetSelection(0)
    frame._list_end_cue(_edge_key(wx.WXK_NUMPAD_UP), wx.WXK_NUMPAD_UP, listing)
    frame._list_end_held = None
    frame._list_end_cue(_edge_key(wx.WXK_NUMPAD_HOME), wx.WXK_NUMPAD_HOME, listing)
    listing.SetSelection(listing.GetCount() - 1)
    frame._list_end_held = None
    frame._list_end_cue(_edge_key(wx.WXK_NUMPAD_DOWN), wx.WXK_NUMPAD_DOWN, listing)
    frame._list_end_held = None
    frame._list_end_cue(_edge_key(wx.WXK_NUMPAD_END), wx.WXK_NUMPAD_END, listing)
    assert env["sounds"] == [se.LIST_END] * 4


def _choose_message_columns(frame, monkeypatch, fields, seen=None):
    """View, Message List Columns with ``fields`` chosen and OK pressed."""
    from thechatplace.ui import dialogs

    def show(self):
        if seen is not None:
            seen["title"] = self.GetTitle()
            seen["available"] = list(self.available.GetStrings())
            seen["shown"] = list(self.shown.GetStrings())
            seen["preview"] = self.preview.GetValue()
        self._shown = list(fields)
        return wx.ID_OK
    monkeypatch.setattr(dialogs.SessionColumnsDialog, "ShowModal", show)
    frame.on_message_columns()


def test_message_list_columns_take_who_off_every_row(frame, env, monkeypatch):
    """View, Message List Columns: who sent each message can go, and the rows,
    their names and the row you're on are rewritten at once and saved."""
    add_transcript(env, "C:\G\Repo", "cli-a", [
        user_text("How did it go?"),
        assistant_block(text_block("All **12** passed."), "m1")])
    select(frame, "Quiet one")
    frame.on_open_session()
    assert pump(lambda: frame._chat_loaded and frame.chat_list.GetCount() == 2)
    frame.chat_list.SetSelection(1)
    # The row you're on is written at once, not held as a growing reply's is.
    monkeypatch.setattr(frame.chat_list, "HasFocus", lambda: True)
    seen = {}
    _choose_message_columns(frame, monkeypatch, ["message"], seen)
    assert frame._message_rows.held is None
    assert seen["title"] == "Message List Columns"
    assert seen["shown"] == ["Who (you, the AI, a tool)", "Message",
                             "Cost (what a reply on API credits cost)"]
    assert seen["available"] == ["Time (when it was sent)"]
    assert seen["preview"] == "Claude: All 12 passed."  # the selected message, as it reads now
    assert [frame.chat_list.GetString(i) for i in range(2)] == [
        "How did it go?", "All 12 passed."]
    assert frame._message_item_text(1) == "All 12 passed."
    assert frame.chat_list.GetSelection() == 1
    assert frame.speech.message_fields == ["message"]
    saved = json.loads((env["tmp"] / "speech.json").read_text(encoding="utf-8"))
    assert saved["message_fields"] == ["message"]
    assert env["feedback"][-1] == "Message list columns saved. Each message reads: Message."


def test_message_list_columns_put_cost_first(frame, env, monkeypatch):
    """A chat on API credits can read a reply's cost before its words; your
    own messages, with no cost, read as before."""
    from thechatplace.transcript import ASSISTANT, ChatMessage
    _load_code(frame, env)
    priced = ChatMessage(ASSISTANT, "Priced reply", key="priced", cost="Cost: 19 cents")
    frame._apply_chat(frame._open_generation, True, [*frame._chat_messages, priced], 0, None)
    assert frame.chat_list.GetString(3) == "Claude: Priced reply. Cost: 19 cents"
    _choose_message_columns(frame, monkeypatch, ["cost", "speaker", "message"])
    assert frame.chat_list.GetString(3) == "Cost: 19 cents. Claude: Priced reply."
    assert frame.chat_list.GetString(0) == "You: Show me."
    # Find says the message as its row reads, with the chosen columns.
    assert frame._message_rows.short_line(priced) == "Cost: 19 cents. Claude: Priced reply"


def test_message_list_columns_unchanged_says_so(frame, env, monkeypatch):
    _load_code(frame, env)
    _choose_message_columns(frame, monkeypatch, list(frame.speech.message_fields))
    assert env["feedback"][-1] == "Message list columns unchanged."


def test_message_list_columns_with_no_chat_preview_a_made_up_reply(frame, env, monkeypatch):
    seen = {}
    _choose_message_columns(frame, monkeypatch, ["cost", "message"], seen)
    assert seen["preview"] == "Claude: Done. The tests pass. Cost: 19 cents"
    assert frame.speech.message_fields == ["cost", "message"]


def test_the_message_column_cant_be_removed(frame, env):
    from thechatplace.ui.dialogs import SessionColumnsDialog
    from thechatplace.message_columns import (DEFAULT_MESSAGE_FIELDS, MESSAGE_FIELDS,
                                              REQUIRED_MESSAGE_FIELDS, clean_message_fields)
    said = []
    dialog = SessionColumnsDialog(frame, DEFAULT_MESSAGE_FIELDS, None, said.append,
                                  columns=MESSAGE_FIELDS, defaults=DEFAULT_MESSAGE_FIELDS,
                                  clean=clean_message_fields, required=REQUIRED_MESSAGE_FIELDS)
    try:
        dialog.shown.SetSelection(1)
        dialog.remove()
        assert dialog.fields() == DEFAULT_MESSAGE_FIELDS
        assert said[-1] == "Message is always shown; move it to change where it's read."
        dialog.shown.SetSelection(0)
        dialog.remove()
        assert dialog.fields() == ["message", "cost"]
        assert said[-1] == "Who removed. 2 columns shown."
    finally:
        dialog.Destroy()


def test_message_list_columns_in_first_line_mode(frame, env, monkeypatch):
    # Settings' "whole message in the list" off: rows are first lines, and the
    # chosen columns go around them too (#845).
    frame.speech.full_messages_in_list = False
    _load_code(frame, env)
    assert frame.chat_list.GetString(1) == "Claude: Two ways:"
    _choose_message_columns(frame, monkeypatch, ["message", "speaker"])
    assert frame.chat_list.GetString(1) == "Two ways: Claude"
    assert frame.chat_list.GetString(0) == "Show me. You"


def test_message_list_columns_time_in_a_real_row(frame, env, monkeypatch):
    from thechatplace.message_columns import spoken_time
    from thechatplace.transcript import ASSISTANT, ChatMessage
    _load_code(frame, env)
    stamp = "2026-12-03T20:15:00Z"
    timed = ChatMessage(ASSISTANT, "Timed reply", stamp, key="timed")
    frame._apply_chat(frame._open_generation, True, [*frame._chat_messages, timed], 0, None)
    _choose_message_columns(frame, monkeypatch, ["speaker", "message", "time"])
    assert frame.chat_list.GetString(3) == f"Claude: Timed reply. {spoken_time(stamp)}"


def test_message_list_columns_rebuild_the_list_at_once_and_keep_your_place(
        frame, env, monkeypatch):
    # Every row changes, so the list is set at once (as Settings does), not
    # rewritten row by row: each rewrite is a delete and insert a screen
    # reader hears (#845 review).
    _load_code(frame, env)
    frame.chat_list.SetSelection(1)
    rewritten = []
    from thechatplace.ui import message_rows
    monkeypatch.setattr(message_rows, "set_row_text",
                        lambda *args: rewritten.append(args))
    _choose_message_columns(frame, monkeypatch, ["message"])
    assert rewritten == []
    assert frame.chat_list.GetSelection() == 1
    assert frame.chat_list.GetString(1).startswith("Two ways. Code block")


def test_message_list_columns_that_cant_be_saved_say_so(frame, env, monkeypatch):
    _load_code(frame, env)

    def fail():
        raise OSError("disk full")
    monkeypatch.setattr(frame.speech, "save", fail)
    _choose_message_columns(frame, monkeypatch, ["message"])
    assert frame.speech.message_fields == ["message"]
    assert env["feedback"][-1] == ("Message list columns changed to Message, but couldn't be "
                                   "saved, so they last until you close The Chat Place: disk full")


def test_message_list_columns_preview_names_the_selected_chats_provider(frame, env, monkeypatch):
    from thechatplace.ui import main_frame as mf
    assert mf._sample_message("codex").label == "Codex"
    assert mf._sample_message("").label == "Claude"


# -- finding and changing agent members (#885) -----------------------------------------


def test_agent_members_announce_location_and_offer_whole_conversation(frame, env, monkeypatch):
    conversation = _agent_conversation(frame, env)
    asked = []

    def choose(title, prompt, choices, selection=None, **_):
        asked.append((title, prompt, choices, selection))
        return 0

    monkeypatch.setattr(frame, "_choose", choose)
    monkeypatch.setattr(wx.Window, "FindFocus", staticmethod(lambda: frame.reply_text))
    frame.on_agent_members()
    assert pump(lambda: frame._chat_loaded and frame._open.cli_session_id == "own-2")
    sentence = "Claude 1's own chat, in Fix 247."
    assert any(text.startswith(sentence) for text in env["feedback"])
    assert asked[0][2] == ["Claude 1: Builder, role: Build", "Claude 2: Hub probe, role: Review"]
    frame.on_turn_status()
    assert env["feedback"][-1].startswith(sentence + " ")
    shown = []
    monkeypatch.setattr(frame, "_show_properties", lambda title, lines, *a, **k: shown.extend(lines))
    frame.on_properties()
    assert pump(lambda: "Agent conversation: Fix 247, as Claude 1." in shown)
    # With what kind of chat it is, near the top.
    assert shown[shown.index("Agent conversation: Fix 247, as Claude 1.") - 1].startswith("Kind: ")
    frame.on_agent_members()
    assert asked[-1] == (
        "Members: Fix 247", "Go to the whole conversation, or another member's own chat?",
        ["The whole conversation: Fix 247", "Claude 1: Builder (you're here), role: Build",
         "Claude 2: Hub probe, role: Review"], None)
    assert pump(lambda: frame._chat_loaded and frame._open.key == conversation.key)
    assert frame._list_keys[frame.session_list.GetSelection()] == conversation.key


@pytest.mark.parametrize("place", ["session_list", "chat_list", "reply_text"])
@pytest.mark.parametrize("what", ["model", "effort"])
def test_agent_setting_question_changes_chosen_claude(frame, env, monkeypatch, place, what):
    conversation = _agent_conversation(frame, env)
    frame.store.update("own-2", model="sonnet", effort="high")
    monkeypatch.setattr(wx.Window, "FindFocus", staticmethod(lambda: getattr(frame, place)))
    asked = []

    def choose(title, prompt, choices, **_):
        asked.append((title, prompt, choices))
        if prompt.endswith("for which agent?"):
            # A hand-off advances during the question. It must not change the target.
            conversation.next_index = 1
            frame.agents.put(conversation)
            return 0
        return next(i for i, label in enumerate(choices)
                    if label.split(" (")[0] == ("Haiku" if what == "model" else "Low"))

    monkeypatch.setattr(frame, "_choose", choose)
    getattr(frame, "on_change_" + what)()
    assert asked[0][0:2] == (f"Change {what.title()}: Fix 247", f"{what.title()} for which agent?")
    assert asked[0][2] == [
        "Claude 1: Builder, now " + ("Sonnet, high" if what == "model" else "high"),
        "Claude 2: Hub probe, now " + ("the default model, the default effort" if what == "model"
                                       else "the default effort")]
    assert getattr(frame.store.get("own-2"), what) == ("haiku" if what == "model" else "low")
    assert getattr(frame.store.get("own-1"), what) == ""
    assert "Builder" in env["feedback"][-1]
    assert frame._open.key == conversation.key


@pytest.mark.parametrize("what", ["model", "effort"])
@pytest.mark.parametrize("cancel_at", [0, 1])
def test_agent_setting_cancel_at_either_question(frame, env, monkeypatch, what, cancel_at):
    _agent_conversation(frame, env)
    monkeypatch.setattr(wx.Window, "FindFocus", staticmethod(lambda: frame.reply_text))
    asked = []

    def choose(*a, **k):
        asked.append(a)
        return None if len(asked) == cancel_at + 1 else 0

    monkeypatch.setattr(frame, "_choose", choose)
    getattr(frame, "on_change_" + what)()
    assert len(asked) == cancel_at + 1
    assert getattr(frame.store.get("own-2"), what) == ""
    assert getattr(frame.store.get("own-1"), what) == ""


@pytest.mark.parametrize("what", ["model", "effort"])
def test_agent_setting_missing_chat(frame, env, monkeypatch, what):
    _agent_conversation(frame, env)
    monkeypatch.setattr(wx.Window, "FindFocus", staticmethod(lambda: frame.reply_text))

    def choose(*a, **k):
        frame.store.remove("own-2")
        return 0

    monkeypatch.setattr(frame, "_choose", choose)
    getattr(frame, "on_change_" + what)()
    assert env["feedback"][-1] == "That chat is gone."


@pytest.mark.parametrize("accepted", [True, False])
def test_agent_change_model_reaches_running_member(frame, env, fake_runner, monkeypatch, accepted):
    _agent_conversation(frame, env)
    monkeypatch.setattr(wx.Window, "FindFocus", staticmethod(lambda: frame.reply_text))
    frame.reply_text.SetValue("Check the synthetic change.")
    frame.on_send()
    runner = fake_runner.instances[-1]
    runner.live, runner.live_ok = True, accepted
    monkeypatch.setattr(frame, "_choose", lambda title, prompt, choices, **k:
                        0 if prompt.endswith("for which agent?") else
                        next(i for i, c in enumerate(choices) if c.split(" (")[0] == "Sonnet"))
    frame.on_change_model()
    assert runner.controls == [("set_model", "sonnet")]
    expected = ("Builder now uses Sonnet, now and for later turns." if accepted else
                "Builder now uses Sonnet, from its next turn; the turn running now carries on as it started.")
    assert pump(lambda: env["feedback"][-1] == expected)


@pytest.mark.parametrize("what", ["model", "effort"])
def test_settings_work_in_members_own_chat(frame, env, monkeypatch, what):
    _agent_conversation(frame, env)
    monkeypatch.setattr(wx.Window, "FindFocus", staticmethod(lambda: frame.reply_text))
    monkeypatch.setattr(frame, "_choose", lambda *a, **k: 0)
    frame.on_agent_members()
    assert pump(lambda: frame._chat_loaded and frame._open.cli_session_id == "own-2")
    calls = []

    def change(title, prompt, choices, now, **k):
        calls.append(prompt)
        return "sonnet" if what == "model" else "high"

    monkeypatch.setattr(frame, "_change_setting", change)
    getattr(frame, "on_change_" + what)()
    assert len(calls) == 1 and "Builder" in calls[0]
    assert getattr(frame.store.get("own-2"), what) == ("sonnet" if what == "model" else "high")


def _agent_three_providers(frame, env):
    from thechatplace import agents
    conversation = _agent_conversation(frame, env)
    frame.store.add(OwnSession("cx-885", "Synthetic review", "C:/w", provider="codex",
                               provider_options={"model": "gpt-test", "effort": "high"}))
    frame.store.add(OwnSession("cp-885", "Synthetic check", "C:/w", provider="copilot"))
    conversation.members = [conversation.members[0], agents.Member("codex", "cx-885", "Codex"),
                            agents.Member("copilot", "cp-885", "Copilot")]
    frame.agents.put(conversation)
    return conversation


def test_agent_setting_three_providers_and_properties(frame, env, monkeypatch):
    conversation = _agent_three_providers(frame, env)
    monkeypatch.setattr(wx.Window, "FindFocus", staticmethod(lambda: frame.reply_text))
    asked, reached = [], []
    monkeypatch.setattr(frame, "_choose", lambda title, prompt, choices, **k:
                        asked.append((prompt, choices)) or 1)
    monkeypatch.setattr(frame, "_change_codex_settings", lambda info, what: reached.append((info, what)))
    frame.on_change_model()
    frame.on_change_effort()
    assert len(asked[0][1]) == 3 and len(asked[1][1]) == 2
    assert asked[0][1][1] == "Codex: Synthetic review, now gpt-test, high"
    assert asked[1][1][1] == "Codex: Synthetic review, now high"
    assert [(info.key, what) for info, what in reached] == [("codex:cx-885", "model"), ("codex:cx-885", "effort")]
    rows = frame._agent_properties(frame._open)
    assert "Claude 1: the default model, the default effort" in rows
    assert "Codex: gpt-test, effort high" in rows
    assert "Copilot: not known" in rows  # Copilot hasn't reported on this chat
    # Only one agent has effort now; its question is skipped.
    conversation.members = conversation.members[1:]
    frame.agents.put(conversation)
    frame.on_change_effort()
    assert len(asked) == 2
    assert reached[-1][0].key == "codex:cx-885"
    conversation.members = conversation.members[1:]
    frame.agents.put(conversation)
    frame.on_change_effort()
    assert env["feedback"][-1] == "No agent in Fix 247 has an effort setting."


@pytest.mark.parametrize("unavailable", [False, True])
def test_copilot_model_from_conversation_prepares_without_leaving(frame, env, monkeypatch, unavailable):
    from thechatplace.providers.copilot_runtime import CopilotChatState
    conversation = _agent_three_providers(frame, env)
    conversation.members = conversation.members[2:]
    frame.agents.put(conversation)
    monkeypatch.setattr(wx.Window, "FindFocus", staticmethod(lambda: frame.reply_text))
    monkeypatch.setattr(frame, "_can_edit", lambda info: not unavailable)
    calls = []

    def action(what, record, *args):
        calls.append((what, record.cli_session_id, args))
        if what == "prepare":
            # A runtime update arrives before prepare completes, as the real runtime does.
            wx.CallAfter(frame._codex_states.__setitem__, "copilot:cp-885", CopilotChatState(
                "cp-885", "idle", model="auto", models=(("auto", "Auto"), ("test", "Test model"))))

    monkeypatch.setattr(frame.sessions, "owned_action", action)
    monkeypatch.setattr(frame, "_change_setting", lambda *a, **k: "test")
    frame.on_change_model()
    if unavailable:
        assert "Copilot isn't available here now" in env["feedback"][-1]
        assert calls == []
    else:
        assert pump(lambda: len(calls) == 2 and "now uses Test model" in env["feedback"][-1])
        assert calls == [("prepare", "cp-885", ()), ("set_model", "cp-885", ("test",))]
        assert "Getting Copilot's models." in env["feedback"]  # said before the wait
    assert frame._open.key == conversation.key
    frame._codex_states.clear()


def test_copilot_member_with_no_models_after_preparing_says_so(frame, env, monkeypatch):
    """Never the list for a new chat, which isn't this chat's."""
    conversation = _agent_three_providers(frame, env)
    conversation.members = conversation.members[2:]
    frame.agents.put(conversation)
    monkeypatch.setattr(wx.Window, "FindFocus", staticmethod(lambda: frame.reply_text))
    monkeypatch.setattr(frame, "_can_edit", lambda info: True)
    calls = []
    monkeypatch.setattr(frame.sessions, "owned_action",
                        lambda what, record, *args: calls.append(what))
    monkeypatch.setattr(frame, "_copilot_models", lambda: (("new", "A new chat's model"),))
    monkeypatch.setattr(frame, "_change_setting", lambda *a, **k: pytest.fail("no list to show"))
    frame.on_change_model()
    assert pump(lambda: "isn't open in Copilot yet" in env["feedback"][-1])
    assert calls == ["prepare"]
    assert "Getting Copilot's models." in env["feedback"]


def test_agent_settings_are_said_as_the_app_says_them(frame, env):
    from thechatplace.providers.copilot_runtime import CopilotChatState
    conversation = _agent_three_providers(frame, env)
    claude, codex, copilot = conversation.members
    said = frame._agent_setting
    # Claude: nothing chosen is the default, and an effort by its name.
    assert said(claude, "model") == "the default model, the default effort"
    frame.store.update("own-2", effort="xhigh")
    assert said(claude, "model") == "the default model, extra high"
    assert said(claude, "effort") == "extra high"
    assert said(claude, "model", properties=True) == "the default model, effort extra high"
    # Codex: the model chosen, never the one last used.
    frame.store.update("cx-885", provider="codex", provider_options={"effort": "xhigh"})
    assert said(codex, "model") == "Codex's default, extra high"
    frame.store.update("cx-885", provider="codex", provider_options={})
    assert said(codex, "model") == "Codex's default, Codex's default effort"
    assert said(codex, "effort") == "Codex's default"
    # Copilot: a model only; its own until one is chosen.
    assert said(copilot, "model") == "not known"
    frame._codex_states[copilot.key] = CopilotChatState(
        "cp-885", "idle", model="", models=(("test", "Test model"),))
    assert said(copilot, "model") == "Copilot's own"
    frame._codex_states[copilot.key] = CopilotChatState(
        "cp-885", "idle", model="test", models=(("test", "Test model"),))
    assert said(copilot, "model", properties=True) == "Test model"
    frame._codex_states.clear()
    # A chat that's gone is the one thing the app can't say.
    frame.store.remove("own-2")
    assert said(claude, "model") == "not known"
    assert said(claude, "effort") == "not known"


def test_codex_model_list_opens_after_the_which_agent_question(frame, env, monkeypatch):
    """The real question and the real Codex path, with no stand-in for where
    the focus is: the model list must open, not "you've moved on" (#885)."""
    from thechatplace.providers.codex_models import CodexModel
    _agent_three_providers(frame, env)
    monkeypatch.setattr(frame.sessions, "model_choices", lambda provider: (
        CodexModel("gpt-test", "GPT Test", ("high",), "high", True),), raising=False)
    shown = []

    def modal(dialog):
        shown.append(dialog.GetTitle())
        if len(shown) == 1:
            dialog.SetSelection(1)  # Codex
            return wx.ID_OK
        return wx.ID_CANCEL

    monkeypatch.setattr(wx.SingleChoiceDialog, "ShowModal", modal)
    frame.on_change_model()
    assert pump(lambda: len(shown) == 2), env["feedback"][-3:]
    assert shown == ["Change Model: Fix 247", "Change Model"]
    assert not any("moved on" in text for text in env["feedback"])


def test_which_agent_question_puts_the_focus_back_before_the_next_list(frame, env, monkeypatch):
    """GTK and macOS give the focus back a moment after a dialog closes, and
    the Codex and Copilot lists open only if it's where it was when they were
    asked for. So the question puts it back itself (#885)."""
    _agent_three_providers(frame, env)
    focus = {"on": frame.reply_text}
    monkeypatch.setattr(wx.Window, "FindFocus", staticmethod(lambda: focus["on"]))
    monkeypatch.setattr(frame.reply_text, "SetFocus", lambda: focus.update(on=frame.reply_text))

    def choose(title, prompt, choices, **_):
        focus["on"] = None  # the question has closed, and the focus isn't back yet
        return 1

    monkeypatch.setattr(frame, "_choose", choose)
    marks = []
    monkeypatch.setattr(frame, "_change_codex_settings",
                        lambda info, what: marks.append(frame._codex_mark()[0]))
    frame.on_change_model()
    assert marks == [frame.reply_text]


def test_members_from_another_row_while_a_members_chat_is_loaded(frame, env, monkeypatch):
    conversation = _agent_conversation(frame, env)
    focus = {"on": frame.reply_text}
    monkeypatch.setattr(wx.Window, "FindFocus", staticmethod(lambda: focus["on"]))
    monkeypatch.setattr(frame, "_choose", lambda *a, **k: 0)
    frame.on_agent_members()
    assert pump(lambda: frame._chat_loaded and frame._open.cli_session_id == "own-2")
    # In the session list, on a row that is neither the conversation nor a member.
    other = next(i for i, key in enumerate(frame._list_keys)
                 if key != conversation.key and frame._current_info(key) is not None)
    frame.session_list.SetSelection(other)
    focus["on"] = frame.session_list
    asked = []
    monkeypatch.setattr(frame, "_choose", lambda title, prompt, choices, **k: asked.append(choices))
    frame.on_agent_members()
    assert asked == [["The whole conversation: Fix 247",
                      "Claude 1: Builder (you're here), role: Build",
                      "Claude 2: Hub probe, role: Review"]]


def test_members_choosing_the_chat_you_are_in_stays_put(frame, env, monkeypatch):
    _agent_conversation(frame, env)
    monkeypatch.setattr(wx.Window, "FindFocus", staticmethod(lambda: frame.reply_text))
    monkeypatch.setattr(frame, "_choose", lambda *a, **k: 0)
    frame.on_agent_members()
    assert pump(lambda: frame._chat_loaded and frame._open.cli_session_id == "own-2")
    monkeypatch.setattr(frame, "_choose", lambda *a, **k: 1)  # "(you're here)"
    frame.on_agent_members()
    assert env["feedback"][-1] == "You're already in Claude 1's own chat."
    assert frame._chat_loaded and frame._open.cli_session_id == "own-2"  # not loaded again


def test_find_in_all_sessions_says_whose_chat_it_landed_in(frame, env, monkeypatch):
    from thechatplace.search import Match
    _agent_conversation(frame, env)
    monkeypatch.setattr(wx.Window, "FindFocus", staticmethod(lambda: frame.reply_text))
    monkeypatch.setattr(frame, "_choose", lambda *a, **k: 0)
    frame.on_agent_members()
    assert pump(lambda: frame._chat_loaded and frame._open.cli_session_id == "own-2")
    match = Match(frame._open.key, "Builder", frame._chat_messages[0].key, "You", "", "", 0)
    frame._select_match(match, loaded=True)
    assert env["feedback"][-1].startswith("Claude 1's own chat, in Fix 247. Loaded Builder. ")


@pytest.mark.parametrize("provider", ["claude", "codex", "copilot"])
def test_empty_member_chat_announces_location(frame, env, monkeypatch, provider):
    from thechatplace import agents
    _agent_conversation(frame, env)
    conversation = frame.agents.all()[0]
    record = OwnSession("empty-885", "Empty synthetic chat", "C:/w", provider=provider)
    frame.store.add(record)
    conversation.members.append(agents.Member(provider, record.cli_session_id, "Empty agent"))
    frame.agents.put(conversation)
    info = record.to_info()
    # Exercise the actual missing-transcript load path without starting a provider.
    frame._open = info
    frame._chat_loaded = False
    frame._announce_load = True
    frame._show_missing_transcript(info)
    assert env["feedback"][-1].startswith("Empty agent's own chat, in Fix 247. Loaded Empty synthetic chat.")
    monkeypatch.setattr(frame, "_can_edit", lambda info: True)
    frame.on_turn_status()
    assert env["feedback"][-1].startswith("Empty agent's own chat, in Fix 247.")


def test_members_native_dialog_selects_whole_conversation(frame, env, monkeypatch):
    conversation = _agent_conversation(frame, env)
    frame.open_session(frame._agent_member_info(conversation.members[0]))
    assert pump(lambda: frame._chat_loaded)
    monkeypatch.setattr(wx.Window, "FindFocus", staticmethod(lambda: frame.reply_text))
    seen = []

    def modal(dialog):
        # The row the list itself has selected, which is what a screen reader
        # reads when the dialog opens. wx fills the dialog's own
        # GetStringSelection only once it's accepted, so before then it's
        # empty on every platform.
        box = next(c for c in dialog.GetChildren() if isinstance(c, wx.ListBox))
        seen.append((dialog.GetSelection(), box.GetSelection(), box.GetString(box.GetSelection())))
        return wx.ID_OK

    monkeypatch.setattr(wx.SingleChoiceDialog, "ShowModal", modal)
    frame.on_agent_members()
    assert seen == [(0, 0, "The whole conversation: Fix 247")]
    assert pump(lambda: frame._chat_loaded and frame._open.key == conversation.key)


@pytest.mark.parametrize("what", ["model", "effort"])
def test_setting_target_survives_automatic_handoff(frame, env, fake_runner, monkeypatch, what):
    _agent_conversation(frame, env, mode="auto")
    frame.speech.agent_auto_mode = True
    monkeypatch.setattr(wx.Window, "FindFocus", staticmethod(lambda: frame.reply_text))
    frame.reply_text.SetValue("Check this synthetic change.")
    frame.on_send()
    asked = []

    def choose(title, prompt, choices, **_):
        asked.append(prompt)
        if prompt == f"{what.title()} for which agent?":
            # Claude 1's reply goes to Claude 2 while the question is open.
            _finish(frame, "own-2", "Synthetic review is ready.")
            assert frame._runners.get("own-1") is not None
            return 0
        return next(i for i, c in enumerate(choices)
                    if c.split(" (")[0] == ("Sonnet" if what == "model" else "Low"))

    monkeypatch.setattr(frame, "_choose", choose)
    getattr(frame, "on_change_" + what)()
    assert len(asked) == 2
    assert getattr(frame.store.get("own-2"), what) == ("sonnet" if what == "model" else "low")
    assert getattr(frame.store.get("own-1"), what) == ""


def test_members_choice_survives_automatic_handoff(frame, env, fake_runner, monkeypatch):
    _agent_conversation(frame, env, mode="auto")
    frame.speech.agent_auto_mode = True
    monkeypatch.setattr(wx.Window, "FindFocus", staticmethod(lambda: frame.reply_text))
    frame.reply_text.SetValue("Check this synthetic change.")
    frame.on_send()
    asked = []

    def choose(title, prompt, choices, **_):
        asked.append(choices)
        # Claude 1's reply goes to Claude 2 while the Members dialog is open.
        _finish(frame, "own-2", "Synthetic review is ready.")
        assert frame._runners.get("own-1") is not None
        return 0

    monkeypatch.setattr(frame, "_choose", choose)
    frame.on_agent_members()
    assert asked == [["Claude 1: Builder, role: Build", "Claude 2: Hub probe, role: Review"]]
    assert pump(lambda: frame._chat_loaded and frame._open.cli_session_id == "own-2")
    assert any(text.startswith("Claude 1's own chat, in Fix 247.") for text in env["feedback"])


def test_members_cancel_in_a_members_own_chat_stays_there(frame, env, monkeypatch):
    _agent_conversation(frame, env)
    monkeypatch.setattr(wx.Window, "FindFocus", staticmethod(lambda: frame.reply_text))
    monkeypatch.setattr(frame, "_choose", lambda *a, **k: 0)
    frame.on_agent_members()
    assert pump(lambda: frame._chat_loaded and frame._open.cli_session_id == "own-2")
    said = len(env["feedback"])
    monkeypatch.setattr(frame, "_choose", lambda *a, **k: None)
    frame.on_agent_members()
    settle(frame)
    assert frame._open.cli_session_id == "own-2"
    assert env["feedback"][said:] == []


@pytest.mark.parametrize("provider", ["codex", "copilot"])
def test_unavailable_member_turn_status_still_says_where_you_are(frame, env, monkeypatch, provider):
    conversation = _agent_three_providers(frame, env)
    member = next(m for m in conversation.members if m.provider == provider)
    frame._open = frame._agent_member_info(member)
    monkeypatch.setattr(frame, "_can_edit", lambda info: False)
    frame.on_turn_status()
    assert env["feedback"][-1].startswith(f"{member.name}'s own chat, in Fix 247.")
    assert "isn't available here now" in env["feedback"][-1]
