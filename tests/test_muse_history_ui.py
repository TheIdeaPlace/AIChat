"""Read-only Muse history presentation, registration, and UI recovery."""

import pytest

wx = pytest.importorskip("wx")
import fake_env
from old_views import in_view, show_view

VIEW_MUSE = "provider:muse"  # View, Show Sessions, Muse Code Chats, as a filter (#548)

from thechatplace.sessions import (IDLE, STATUS_UNAVAILABLE, SessionInfo,
                                    provider_label)


@pytest.fixture
def frame(tmp_path, monkeypatch, app):
    from thechatplace.own_store import OwnSessionStore
    from thechatplace.ui.main_frame import MainFrame

    env = fake_env.install(tmp_path, monkeypatch.setattr)
    fake_env.add_desktop(env, "local_muse_ui", "cli-muse-ui", "Muse UI fixture")
    window = MainFrame(store=OwnSessionStore(tmp_path / "own.json"),
                       check_updates_at_start=False)
    assert fake_env.pump(lambda: window.session_list.GetCount() == 1)
    yield window
    window.stop_timers()
    window._pool.shutdown(wait=True)
    wx.GetApp().ProcessPendingEvents()
    window.Destroy()
    wx.GetApp().ProcessPendingEvents()


def test_muse_is_a_listed_read_only_provider_with_a_named_filter():
    info = SessionInfo("external", "muse:one", "Muse task", "C:/repo", "one",
                       provider="muse", provider_label="Muse Code", state=IDLE)
    assert provider_label("muse") == "Muse Code"
    assert in_view(info, VIEW_MUSE)
    assert "Muse Code" in info.list_line(fields=["title", "provider", "kind"])


def test_muse_code_is_an_agent_conversation_member_by_its_own_name():
    """Muse Code joins agent conversations (#701), named as the list names it."""
    from thechatplace import agents

    assert agents.provider_name("muse") == "Muse Code"
    assert "muse" in agents.MEMBER_PROVIDERS


def test_properties_use_the_muse_code_display_name():
    from thechatplace.properties import session_properties

    info = SessionInfo("external", "muse:one", "Muse task", "C:/repo", "one",
                       provider="muse", state=STATUS_UNAVAILABLE)
    assert "Provider: Muse Code" in session_properties(info)


def test_muse_unavailable_rows_keep_the_status_detail():
    info = SessionInfo("external", "muse:one", "Muse task", "C:/repo", "one",
                       provider="muse", state=STATUS_UNAVAILABLE,
                       detail="Muse Code history is unavailable")
    assert "Muse Code history is unavailable" in info.list_line()


def test_muse_provider_is_not_editable_in_the_session_controller():
    from thechatplace.session_controller import SessionController

    class MuseReader:
        provider_id = "muse"
        def has_history(self, session): return True
        def open_reader(self, session): return None
        def last_reply(self, session): return ""
        def capabilities(self, session):
            from thechatplace.providers.base import SessionCapabilities
            return SessionCapabilities(read=True)

    capabilities = SessionController([MuseReader()]).capabilities(
        SessionInfo("external", "muse:one", "Muse task", "", "one", provider="muse"))
    assert capabilities.read and not capabilities.send


def _muse_wire_session(native_id="muse-ui-1"):
    return {"sessionId": native_id, "name": "Muse UI history", "workspaceRoot": "C:/muse",
            "createdAt": "2026-11-01T10:00:00Z", "updatedAt": "2026-11-02T11:00:00Z"}


class _MuseHistoryConnection:
    def __init__(self):
        self.failed = False
        self.closed = False
        #: Muse Code's noneReason, to answer with no history (#701 review).
        self.no_history = None

    def request(self, method, params, *, limit=None):
        if self.failed:
            from thechatplace.providers.muse_connection import MuseHistoryError
            raise MuseHistoryError("synthetic connection outage")
        native_id = params["sessionId"]
        if self.no_history is not None:
            return {"session": _muse_wire_session(native_id),
                    "history": {"mode": "none", "noneReason": self.no_history,
                                "items": None, "snapshot": None},
                    "viewCursor": "cursor-1", "pendingRequests": []}
        return {"session": _muse_wire_session(native_id),
                "history": {"mode": "inline", "items": [
                    {"kind": "userMessage", "itemId": "u", "revision": 1,
                     "status": "completed", "text": "Read this history."},
                    {"kind": "agentMessage", "itemId": "a", "revision": 1,
                     "status": "completed", "text": "Muse history is readable."}],
                            "snapshot": None},
                "viewCursor": "cursor-1", "pendingRequests": []}

    def close(self):
        self.closed = True


def _open_real_muse(frame, connection):
    from thechatplace.providers.muse import MuseProvider, session_from_muse
    from thechatplace.session_controller import SessionController

    info = session_from_muse(_muse_wire_session())
    frame.sessions = SessionController([MuseProvider(connection=connection)])
    frame.open_session(info)
    from fake_env import pump
    assert pump(lambda: frame._chat_loaded and not frame._reader_busy)
    return info


def test_muse_reader_loads_as_read_only_with_native_provider(frame):
    connection = _MuseHistoryConnection()
    info = _open_real_muse(frame, connection)
    assert info.provider == "muse"
    assert [message.text for message in frame._chat_messages] == [
        "Read this history.", "Muse history is readable."]
    assert "Muse Code" in frame.session_heading.GetLabel()
    assert not frame.own_reply.IsShown()
    assert frame.desktop_note.GetValue().startswith("This is a Muse Code chat")


def test_muse_history_failure_keeps_messages_and_announces_once_then_recovers(
        frame, monkeypatch):
    connection = _MuseHistoryConnection()
    _open_real_muse(frame, connection)
    frame.chat_list.SetFocus()
    # GTK may leave a hidden test window unfocused. Compare the observed
    # focus; a physical keyboard/screen-reader pass is recorded separately.
    prior_focus = wx.Window.FindFocus()
    feedback = []
    monkeypatch.setattr(frame, "_feedback", lambda text: feedback.append(text))
    connection.failed = True
    frame._refresh_chat()
    from fake_env import pump
    assert pump(lambda: not frame._reader_busy)
    assert [message.text for message in frame._chat_messages] == [
        "Read this history.", "Muse history is readable."]
    assert wx.Window.FindFocus() is prior_focus
    assert len(feedback) == 1
    assert "Muse Code history is unavailable" in frame._status_latest
    frame._refresh_chat()
    assert pump(lambda: not frame._reader_busy)
    assert len(feedback) == 1
    connection.failed = False
    frame._refresh_chat()
    assert pump(lambda: not frame._reader_busy)
    assert frame._muse_history_error_keys == {}
    assert not frame._status_latest


NO_HISTORY = ("Muse Code didn't give this chat's history: it couldn't build the chat's history "
              "view (projectionUnavailable). Read it in Muse Code, or try refreshing.")


def test_a_chat_muse_code_gives_no_history_for_says_why_not_empty(frame, monkeypatch):
    """The review's point 2 (#701): with history "none", the chat said only
    that it couldn't load, and Muse Code's reason was lost. Its reason is
    in the chat, said once, and the status bar says what happened."""
    connection = _MuseHistoryConnection()
    connection.no_history = "projectionUnavailable"
    feedback = []
    original = frame._feedback
    def record(text):
        feedback.append(text)
        original(text)
    monkeypatch.setattr(frame, "_feedback", record)
    _open_real_muse(frame, connection)
    assert frame.chat_list.GetCount() == 1
    assert frame.chat_list.GetString(0) == NO_HISTORY
    assert feedback.count(NO_HISTORY) == 1
    assert frame._status_latest == "Muse Code didn't give this chat's history. Try refreshing."
    frame._refresh_chat()
    assert fake_env.pump(lambda: not frame._reader_busy)
    assert feedback.count(NO_HISTORY) == 1  # once, until a read works
    connection.no_history = None
    frame._refresh_chat()
    assert fake_env.pump(lambda: not frame._reader_busy)
    assert frame._chat_messages[-1].text == "Muse history is readable."
    assert "didn't give this chat's history" not in frame._status_latest


def test_history_lost_after_reading_keeps_the_messages_and_says_why_once(frame, monkeypatch):
    connection = _MuseHistoryConnection()
    _open_real_muse(frame, connection)
    feedback = []
    monkeypatch.setattr(frame, "_feedback", feedback.append)
    connection.no_history = "projectionUnavailable"
    frame._refresh_chat()
    assert fake_env.pump(lambda: not frame._reader_busy)
    assert [message.text for message in frame._chat_messages] == [
        "Read this history.", "Muse history is readable."]
    assert feedback == [NO_HISTORY]


LOAD_FAILED = "Couldn't load this Muse Code chat. Try again, or open it in Muse Code to read it."
OUTAGE = "Muse Code history is unavailable. Existing messages remain available; try refreshing."


def _said(frame, monkeypatch):
    feedback = []
    original = frame._feedback
    def record(text):
        feedback.append(text)
        original(text)
    monkeypatch.setattr(frame, "_feedback", record)
    return feedback


def _refresh(frame):
    frame._refresh_chat()
    assert fake_env.pump(lambda: not frame._reader_busy)


def test_muse_codes_reason_is_said_after_an_outage_and_replaces_its_line(frame, monkeypatch):
    """An outage, then no history: the reason was neither said (each chat
    had one announcement) nor shown (the line was written on the first
    failure only). A different error is said once, and an error-only chat
    shows the latest (#701 review)."""
    connection = _MuseHistoryConnection()
    connection.failed = True
    feedback = _said(frame, monkeypatch)
    _open_real_muse(frame, connection)
    assert frame.chat_list.GetString(0) == LOAD_FAILED
    connection.failed, connection.no_history = False, "projectionUnavailable"
    _refresh(frame)
    assert frame.chat_list.GetCount() == 1 and frame.chat_list.GetString(0) == NO_HISTORY
    assert feedback.count(OUTAGE) == 1 and feedback.count(NO_HISTORY) == 1
    _refresh(frame)
    assert feedback.count(NO_HISTORY) == 1  # the same reason isn't said again


@pytest.mark.parametrize("error", ["outage", "no history"])
def test_the_same_error_leaves_its_line_alone_on_each_refresh(frame, monkeypatch, error):
    """The chat is read every two seconds: refilling the list with the same
    line each time could have it read out again and again (#701 review)."""
    connection = _MuseHistoryConnection()
    if error == "outage":
        connection.failed = True
    else:
        connection.no_history = "projectionUnavailable"
    _open_real_muse(frame, connection)
    line = frame.chat_list.GetString(0)
    filled = []
    original = frame.chat_list.Set
    monkeypatch.setattr(frame.chat_list, "Set", lambda items: (filled.append(list(items)), original(items)))
    for _ in range(3):
        _refresh(frame)
    assert filled == []
    assert frame.chat_list.GetCount() == 1 and frame.chat_list.GetString(0) == line


def test_an_outage_after_no_history_is_said_and_shown_too(frame, monkeypatch):
    connection = _MuseHistoryConnection()
    connection.no_history = "projectionUnavailable"
    feedback = _said(frame, monkeypatch)
    _open_real_muse(frame, connection)
    connection.failed = True
    _refresh(frame)
    assert frame.chat_list.GetCount() == 1 and frame.chat_list.GetString(0) == LOAD_FAILED
    assert feedback.count(NO_HISTORY) == 1 and feedback.count(OUTAGE) == 1
    assert frame._status_latest == "Muse Code history is unavailable. Try refreshing."


def test_read_messages_stay_while_each_different_error_is_said_once(frame, monkeypatch):
    connection = _MuseHistoryConnection()
    _open_real_muse(frame, connection)
    feedback = _said(frame, monkeypatch)
    connection.failed = True
    _refresh(frame)
    connection.failed, connection.no_history = False, "projectionUnavailable"
    _refresh(frame)
    _refresh(frame)
    assert [message.text for message in frame._chat_messages] == [
        "Read this history.", "Muse history is readable."]
    assert feedback == [OUTAGE, NO_HISTORY]


def test_initial_muse_history_failure_is_announced_and_recovers(frame, monkeypatch):
    connection = _MuseHistoryConnection()
    connection.failed = True
    feedback = []
    original = frame._feedback
    def record(text):
        feedback.append(text)
        original(text)
    monkeypatch.setattr(frame, "_feedback", record)
    _open_real_muse(frame, connection)
    assert "Couldn't load this Muse Code chat" in frame.chat_list.GetString(0)
    assert frame._status_latest == "Muse Code history is unavailable. Try refreshing."
    assert sum("Muse Code history is unavailable" in text for text in feedback) == 1
    frame._refresh_chat()
    assert fake_env.pump(lambda: not frame._reader_busy)
    assert sum("Muse Code history is unavailable" in text for text in feedback) == 1
    connection.failed = False
    frame._refresh_chat()
    assert fake_env.pump(lambda: not frame._reader_busy)
    assert frame._chat_messages[-1].text == "Muse history is readable."
    assert not frame._muse_history_error_keys
    assert frame._status_latest.startswith("Loaded Muse UI history, 2 messages.")


def test_muse_stale_or_closed_error_callbacks_do_not_announce(frame, monkeypatch):
    from thechatplace.providers.muse import session_from_muse
    info = session_from_muse(_muse_wire_session())
    frame._open = info
    frame._open_generation = 8
    frame._chat_loaded = True
    frame._chat_messages = []
    frame._reader_busy = True
    notices, refreshes = [], []
    monkeypatch.setattr(frame, "_feedback", lambda text: notices.append(text))
    monkeypatch.setattr(frame, "_status", lambda text: notices.append(text))
    monkeypatch.setattr(frame, "_refresh_chat", lambda: refreshes.append(True))
    frame._apply_chat(7, False, [], 0, RuntimeError("late"))
    assert notices == [] and refreshes == [True]
    frame._closing = True
    frame._apply_chat(8, False, [], 0, RuntimeError("closed"))
    assert notices == []


def test_muse_registration_is_lazy_and_does_not_start_a_host(frame, monkeypatch):
    from thechatplace import platform_paths
    from thechatplace.providers import muse
    from thechatplace.providers.base import Snapshot

    created = []

    class ProbeProvider:
        provider_id = "muse"

        def __init__(self, **kwargs):
            created.append(True)

        def set_owned_persistence(self, callback):
            pass

        def collect(self):
            return Snapshot()

        def close(self):
            pass

    monkeypatch.setattr(platform_paths, "find_muse",
                        lambda: platform_paths.MuseLookup("muse.exe"))
    monkeypatch.setattr(muse, "MuseProvider", ProbeProvider)
    _preview(monkeypatch, True)
    from thechatplace.ui.main_frame import MainFrame
    window = MainFrame(check_updates_at_start=False)
    try:
        assert created and "muse" in window.sessions._providers
    finally:
        window.stop_timers()
        window._pool.shutdown(wait=True)
        window.Destroy()


def test_muse_is_not_registered_when_executable_is_absent(frame):
    assert "muse" not in frame.sessions._providers


def _preview(monkeypatch, on):
    """Settings with Muse Code's preview on or off (#701)."""
    import json
    from thechatplace import speech
    speech.DEFAULT_SETTINGS_PATH.write_text(json.dumps({"muse_enabled": on}), encoding="utf-8")


def test_muse_is_not_registered_while_its_preview_is_off(frame, monkeypatch):
    """Installed, but off until turned on in Settings, as Copilot's preview
    is: nothing of Muse Code's is started or read (#701)."""
    from thechatplace import platform_paths
    from thechatplace.providers import muse
    made = []
    monkeypatch.setattr(platform_paths, "find_muse",
                        lambda: platform_paths.MuseLookup("muse.exe"))
    monkeypatch.setattr(muse, "MuseProvider", lambda **kw: made.append(kw))
    _preview(monkeypatch, False)
    from thechatplace.ui.main_frame import MainFrame
    window = MainFrame(check_updates_at_start=False)
    try:
        assert not made and "muse" not in window.sessions._providers
    finally:
        window.stop_timers()
        window._pool.shutdown(wait=True)
        window.Destroy()


@pytest.mark.parametrize("key", [wx.WXK_RETURN, wx.WXK_NUMPAD_ENTER])
def test_discovered_muse_row_opens_with_enter_from_provider_filter(frame, monkeypatch, key):
    from thechatplace.providers.base import Snapshot
    from thechatplace.providers.muse import MuseProvider
    from thechatplace.session_controller import SessionController
    from thechatplace.sessions import SORT_STATUS

    class CatalogConnection(_MuseHistoryConnection):
        def request(self, method, params, *, limit=None):
            if method == "session/list":
                return {"sessions": [_muse_wire_session()], "nextCursor": None}
            return super().request(method, params)

    frame._list_timer.Stop()
    frame.sessions = SessionController([MuseProvider(connection=CatalogConnection())])
    frame.sessions._discovery.PROVIDER_WAIT_SECONDS = 1
    snapshot = frame.sessions.collect(lambda: Snapshot(), SORT_STATUS)
    frame._apply_snapshot(snapshot, [], {}, False)
    show_view(frame, VIEW_MUSE)
    assert frame.session_list.GetCount() == 1
    frame.session_list.SetSelection(0)
    monkeypatch.setattr(wx.Window, "FindFocus", staticmethod(lambda: frame.session_list))
    event = wx.KeyEvent(wx.wxEVT_CHAR_HOOK)
    event.SetKeyCode(key)
    frame._on_char_hook(event)
    assert fake_env.pump(lambda: frame._chat_loaded and not frame._reader_busy)
    assert frame._open.identity == ("muse", "muse-ui-1")
    assert frame._chat_messages[-1].text == "Muse history is readable."


@pytest.mark.parametrize("state,expected", [
    # You can start one here too, not only in Muse Code.
    ("empty", "No Muse Code conversations were found. Start one with File, New Session ("),
    ("pending", "Checking Muse Code conversations"),
    ("failed", "Muse Code conversations couldn't be checked"),
    # Retrying or signing in can't help a build the app hasn't been checked
    # with: say so, and where the app's updates are (#701 review).
    ("unsupported", "Muse Code 1.4.99 isn't compatible with this version of The Chat Place yet. "
                    "Its chats can be listed once an update of The Chat Place supports it: "
                    "Help, Check for Updates."),
    ("absent", "Muse Code wasn't found when this app started"),
    # Off, Muse Code isn't why the list is empty: the filter hides the rest,
    # so it reads as for any filter (#701, second review).
    ("off", "No session"),
    ("filtered", "No Muse Code conversations match the filter"),
    # A build the app hasn't checked: its warning, said once at the start,
    # is here too, where you'd look for its chats (#701).
    ("unchecked", "Muse Code 1.5.9 hasn't been checked with this version of The Chat Place"),
    ("unchecked-filtered", "Muse Code 1.5.9 hasn't been checked with this version of The Chat Place"),
    # A blocked build says so, and why, in the same place.
    ("blocked", "Muse Code 1.5.9 is known not to work with The Chat Place: it loses chats."),
])
def test_empty_muse_view_and_enter_explain_discovery_state(frame, monkeypatch, state, expected):
    from thechatplace.providers.base import Snapshot
    from thechatplace.providers.muse import MuseProvider, session_from_muse
    from thechatplace.session_controller import SessionController

    frame._list_timer.Stop()
    providers = [] if state in ("absent", "off") else [MuseProvider(connection=_MuseHistoryConnection())]
    # Not found with the preview on; off, it isn't looked for (#701).
    frame.speech.muse_enabled = state != "off"
    frame.sessions = SessionController(providers)
    snapshot = Snapshot(sessions=list(frame._snapshot.sessions))
    if state == "pending":
        snapshot.pending_providers.add("muse")
    elif state == "failed":
        snapshot.stale_providers.add("muse")
    elif state == "unsupported":
        snapshot.stale_providers.add("muse")
        snapshot.provider_errors["muse"] = (
            "Muse Code 1.4.99 isn't compatible with this version of The Chat Place yet.")
    elif state in ("filtered", "unchecked-filtered"):
        snapshot.sessions.append(session_from_muse(_muse_wire_session()))
        frame._session_search = "no matching conversation"
    if state.startswith("unchecked"):
        from thechatplace.providers.muse_connection import unverified_notice
        snapshot.provider_notices["muse"] = unverified_notice("1.5.9")
    elif state == "blocked":
        from thechatplace.providers.muse_connection import blocked_notice
        snapshot.provider_notices["muse"] = blocked_notice("1.5.9", "it loses chats.")
    frame._apply_snapshot(snapshot, [], {}, False)
    feedback = []
    monkeypatch.setattr(frame, "_feedback", lambda text: feedback.append(text))
    show_view(frame, VIEW_MUSE)
    assert frame.session_list.GetCount() == 0
    assert expected in frame.chat_list.GetString(0)
    if state == "off":
        assert "preview" not in frame.chat_list.GetString(0)
        return
    monkeypatch.setattr(wx.Window, "FindFocus", staticmethod(lambda: frame.session_list))
    event = wx.KeyEvent(wx.wxEVT_CHAR_HOOK)
    event.SetKeyCode(wx.WXK_RETURN)
    frame._on_char_hook(event)
    assert expected in feedback[-1]
    assert frame._open is None
    assert "No session selected" not in feedback[-1]


