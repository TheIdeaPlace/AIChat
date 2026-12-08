"""When the focus arrives in a list, against when its rows do (#857, #858,
#803): a list isn't focused on rows about to be replaced. These construct
windows: run them in the VM or CI only."""
import pytest

wx = pytest.importorskip("wx")

from test_ui_hidden import env, frame, select  # noqa: F401,E402
from fake_env import add_transcript, pump  # noqa: E402
from records import assistant_block, text_block, user_text  # noqa: E402
from thechatplace.ui import main_frame  # noqa: E402


@pytest.fixture
def focus(frame, monkeypatch):
    """Where the keyboard is, as the hidden window is told, and each control
    given it (``set``)."""
    state = {"window": None, "set": []}

    def give(name):
        state["window"] = getattr(frame, name)
        state["set"].append(name)
    for name in ("session_list", "chat_list"):
        monkeypatch.setattr(getattr(frame, name), "SetFocus", lambda n=name: give(n))
    monkeypatch.setattr(wx.Window, "FindFocus", staticmethod(lambda: state["window"]))
    return state


def _chat(env):
    add_transcript(env, "C:\\G\\Repo", "cli-a", [
        user_text("First question"), assistant_block(text_block("First answer"), "m1"),
        user_text("Second question"), assistant_block(text_block("Second answer"), "m2")])


def test_opening_a_chat_goes_into_its_messages_once_theyre_in(frame, env, focus):
    """#858, #803: focused on "Loading messages…", the rows changed under the
    focus and NVDA read the first message, "not selected". The focus goes in
    once they're there, on the newest, once."""
    _chat(env)
    focus["window"] = frame.session_list
    select(frame, "Quiet one")
    frame.on_open_session()
    assert focus["set"] == []  # not into "Loading messages…"
    assert pump(lambda: focus["set"] == ["chat_list"])
    assert frame.chat_list.GetStringSelection().endswith("Second answer")
    pump(lambda: False, timeout=0.3)
    assert focus["set"] == ["chat_list"]  # and not again


def test_a_chat_slow_to_load_is_gone_into_anyway(frame, env, focus, monkeypatch):
    _chat(env)
    monkeypatch.setattr(main_frame, "CHAT_LOAD_FOCUS_WAIT_MS", 20)
    monkeypatch.setattr(frame, "_refresh_chat", lambda: None)  # it never loads
    focus["window"] = frame.session_list
    select(frame, "Quiet one")
    frame.on_open_session()
    assert pump(lambda: focus["set"] == ["chat_list"])
    assert frame.chat_list.GetString(0) == "Loading messages\u2026"


def test_moving_on_while_a_chat_loads_isnt_undone(frame, env, focus, monkeypatch):
    _chat(env)
    other = wx.Button(frame, label="Elsewhere")
    focus["window"] = frame.session_list
    select(frame, "Quiet one")
    frame.on_open_session()
    focus["window"] = other  # Tab, say, before it loaded
    pump(lambda: frame._chat_loaded)
    pump(lambda: False, timeout=0.2)
    assert focus["set"] == [] and focus["window"] is other


def test_a_chat_opened_in_the_focused_list_shows_loading_unselected(frame, env, focus,
                                                                    monkeypatch):
    """Opened from Express, in its own list: "Loading messages…" isn't
    selected, so no focus event is sent for a row about to go (#858)."""
    _chat(env)
    focus["window"] = frame.chat_list
    monkeypatch.setattr(frame, "_refresh_chat", lambda: None)
    select(frame, "Quiet one")
    frame.on_open_session()
    assert list(frame.chat_list.GetStrings()) == ["Loading messages\u2026"]
    assert frame.chat_list.GetSelection() == wx.NOT_FOUND


def test_the_window_shows_once_its_session_list_is_read(env, monkeypatch):
    """#857: shown first, the window focused the empty list and the rows came
    in under it; the first was read three times."""
    from fake_env import add_desktop, close_frame
    from thechatplace.ui.main_frame import MainFrame
    add_desktop(env, "local_a", "cli-a", "Quiet one")
    window = MainFrame(check_updates_at_start=False)
    seen = []
    monkeypatch.setattr(window, "Show", lambda show=True: seen.append(
        window.session_list.GetCount()) or True)
    try:
        then = []
        window.show_when_listed(then=lambda: then.append(True))
        assert pump(lambda: then == [True])
        assert seen == [1]  # with its row, not before
        pump(lambda: False, timeout=0.2)
        assert seen == [1] and then == [True]  # once
    finally:
        close_frame(window)


def test_a_slow_session_list_shows_the_window_anyway(env, monkeypatch):
    from fake_env import close_frame
    from thechatplace.ui.main_frame import MainFrame
    monkeypatch.setattr(main_frame, "START_SHOW_WAIT_MS", 20)
    window = MainFrame(check_updates_at_start=False)
    shown = []
    monkeypatch.setattr(window, "Show", lambda show=True: shown.append(True) or True)
    try:
        window._first_snapshot = True  # as if the first read never came
        window._apply_snapshot = lambda *a, **k: None
        window.show_when_listed()
        assert pump(lambda: shown == [True])
    finally:
        close_frame(window)
