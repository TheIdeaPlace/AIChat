"""Tools, Connected Tools and connected tools' questions in the window (#468),
on a hidden window with every outside thing faked (``fake_env``): no real
claude, no browser, no speech."""
import sys

import pytest

wx = pytest.importorskip("wx")

from thechatplace import platform_paths  # noqa: E402
from thechatplace.claude_cli import TurnEvent  # noqa: E402
from thechatplace.claude_mcp import McpServer, elicitation_from  # noqa: E402
from thechatplace.own_store import OwnSession, OwnSessionStore  # noqa: E402
from thechatplace.ui.dialogs import READ_ONLY_TOOLS  # noqa: E402
from thechatplace.ui_text import key_name  # noqa: E402

import fake_env  # noqa: E402
from fake_env import FakeRunner, add_desktop, now_ms, pump  # noqa: E402
from markers import msaa  # noqa: E402


@pytest.fixture
def env(tmp_path, monkeypatch, app):
    return fake_env.install(tmp_path, monkeypatch.setattr)


@pytest.fixture
def frame(env, monkeypatch):
    from thechatplace.ui import main_frame
    from thechatplace.ui.main_frame import MainFrame
    FakeRunner.instances = []
    monkeypatch.setattr(main_frame, "TurnRunner", FakeRunner)
    monkeypatch.setattr(platform_paths, "find_claude",
                        lambda: platform_paths.ClaudeLookup("claude.exe"))
    folder = env["tmp"] / "Scratch"
    folder.mkdir()
    env["folder"] = str(folder)
    add_desktop(env, "local_a", "cli-a", "Desktop one", cwd=str(folder))
    store = OwnSessionStore(env["tmp"] / "own.json")
    store.add(OwnSession("own-1", "Tools probe", str(folder), last_activity_ms=now_ms()))
    window = MainFrame(store=store, check_updates_at_start=False)
    assert pump(lambda: window.session_list.GetCount() == 2)
    yield window
    fake_env.close_frame(window)


def select(frame, title):
    for i in range(frame.session_list.GetCount()):
        if frame.session_list.GetString(i).startswith(title):
            frame.session_list.SetSelection(i)
            return
    raise AssertionError(f"{title} not in list")


def _read(dialog):
    """Wait until its tools are in. On a machine where the hidden dialog's
    list gets the focus, they wait for a timer (``ui.arrival``), which
    ``pump`` doesn't run."""
    arrival = dialog.tools.arrival
    assert pump(lambda: dialog.loaded or arrival.ready, timeout=10)
    if arrival.ready:
        call, arrival._held, arrival._settling = arrival._held, None, None
        call()
    assert dialog.loaded


def _connected_tools(frame, monkeypatch, drive):
    """Open Tools, Connected Tools on the selected chat; ``drive(dialog)``
    runs once its list has been read."""
    from thechatplace.ui import dialogs
    seen = {}

    class Drives(dialogs.ConnectedToolsDialog):
        def ShowModal(self):
            _read(self)
            seen["result"] = drive(self)
            return wx.ID_CANCEL
    monkeypatch.setattr("thechatplace.ui.main_frame.ConnectedToolsDialog", Drives)
    frame.on_connected_tools()
    return seen.get("result")


def _key(dialog, code):
    event = wx.KeyEvent(wx.wxEVT_KEY_DOWN)
    event.SetKeyCode(code)
    dialog._on_list_key(event)


def test_connected_tools_lists_each_tool_in_words(frame, env, monkeypatch):
    select(frame, "Tools probe")

    def drive(dialog):
        assert dialog.GetTitle() == "Connected Tools: Tools probe"
        assert dialog.list.GetName() == "Connected tools"  # its label; the count is the list's own
        details = dialog.details.GetValue()
        return list(dialog.list.GetStrings()), details
    rows, details = _connected_tools(frame, monkeypatch, drive)
    assert rows == [
        "claude.ai Microsoft Learn: connected, claude.ai connector, 3 tools",
        "claude.ai Morningstar: needs sign-in, claude.ai connector",
        "github: failed: Connection closed, your settings",
        "notes (from the probe-tools plugin): connected, a plugin, 1 tool",
    ]
    assert "microsoft_docs_search" in details
    assert env["mcp"]["calls"][0] == ("open", env["folder"])
    # Closing the dialog ends the idle Claude Code.
    assert pump(lambda: env["mcp"]["closed"] == 1)


def test_turn_off_for_this_chat_keeps_it_out_of_the_next_turn(frame, env, monkeypatch):
    select(frame, "Tools probe")
    frame.on_open_session()

    def drive(dialog):
        dialog.list.SetSelection(1)
        dialog._show_selected()
        assert dialog.toggle_btn.GetLabel() == "Turn &Off for This Chat"
        _key(dialog, wx.WXK_DELETE)
        row = dialog.list.GetString(1)
        label = dialog.toggle_btn.GetLabel()
        return row, label, dialog.list.GetSelection()
    row, label, selected = _connected_tools(frame, monkeypatch, drive)
    assert row == "claude.ai Morningstar: off for this chat, claude.ai connector"
    assert label == "Turn &On for This Chat" and selected == 1
    assert frame.store.get("own-1").disabled_mcp == ["claude.ai Morningstar"]
    assert env["feedback"][-1] == ("claude.ai Morningstar is off for this chat from this "
                                   "chat's next turn.")
    frame.reply_text.SetValue("look it up")
    frame.on_send()
    assert FakeRunner.instances[-1].disabled_mcp == ["claude.ai Morningstar"]


def test_turn_on_again(frame, env, monkeypatch):
    frame.store.update("own-1", disabled_mcp=["github", "gone-server"])
    select(frame, "Tools probe")

    def drive(dialog):
        rows = list(dialog.list.GetStrings())
        dialog.list.SetSelection(2)
        dialog.on_toggle()
        # A new idle process: the old one was started without it.
        assert dialog.busy
        assert pump(lambda: not dialog.busy, timeout=10)
        return rows, list(dialog.list.GetStrings())
    before, after = _connected_tools(frame, monkeypatch, drive)
    assert before[2] == "github: off for this chat, your settings"
    assert before[-1] == "gone-server: off for this chat"
    assert after[2] == "github: failed: Connection closed, your settings"
    assert frame.store.get("own-1").disabled_mcp == ["gone-server"]
    assert env["feedback"][-1] == "github is on again for this chat from this chat's next turn."
    assert env["mcp"]["opened_with"]["disabled"] == ["gone-server"]
    assert pump(lambda: env["mcp"]["closed"] == 2)


def test_opening_the_list_doesnt_start_tools_the_chat_turned_off(frame, env, monkeypatch):
    frame.store.update("own-1", disabled_mcp=["github"])
    select(frame, "Tools probe")
    _connected_tools(frame, monkeypatch, lambda dialog: None)
    assert env["mcp"]["opened_with"]["disabled"] == ["github"]


def test_a_tool_turned_off_while_open_needs_no_new_process(frame, env, monkeypatch):
    select(frame, "Tools probe")

    def drive(dialog):
        dialog.list.SetSelection(2)
        dialog.on_toggle()
        assert not dialog.busy
    _connected_tools(frame, monkeypatch, drive)
    assert [call for call in env["mcp"]["calls"] if call[0] == "open"] == [("open", env["folder"])]


def test_a_chat_started_here_lists_its_session_tools_and_a_desktop_chat_doesnt(frame, env, monkeypatch):
    select(frame, "Tools probe")
    _connected_tools(frame, monkeypatch, lambda dialog: None)
    assert "ccd_session_mgmt" in env["mcp"]["opened_with"]["mcp_config"]
    assert '"--self", "own-1"' in env["mcp"]["opened_with"]["mcp_config"]
    select(frame, "Desktop one")
    _connected_tools(frame, monkeypatch, lambda dialog: None)
    assert env["mcp"]["opened_with"] == {"disabled": [], "mcp_config": None}


def test_connected_tools_lists_claude_in_chrome_only_where_the_chat_has_it(frame, env,
                                                                           monkeypatch):
    # #319: the idle process gets --chrome only for a chat whose turns do.
    frame.speech.claude_in_chrome = True
    select(frame, "Tools probe")
    _connected_tools(frame, monkeypatch, lambda dialog: None)
    assert env["mcp"]["chrome"] is True
    select(frame, "Desktop one")  # its turns aren't run here
    _connected_tools(frame, monkeypatch, lambda dialog: None)
    assert env["mcp"]["chrome"] is False
    frame.speech.claude_in_chrome = False
    select(frame, "Tools probe")
    _connected_tools(frame, monkeypatch, lambda dialog: None)
    assert env["mcp"]["chrome"] is False


def test_a_server_only_named_like_the_session_tools_cant_be_turned_off(frame, env, monkeypatch):
    """Denying goes by name, which would take the real ones too (#468)."""
    env["mcp"]["servers"] = [{"name": "ccd_session_mgmt", "status": "connected", "scope": "project",
                              "source": "project"}]
    select(frame, "Tools probe")

    def drive(dialog):
        assert "The Chat Place" not in dialog.list.GetString(0)
        dialog.on_toggle()
    _connected_tools(frame, monkeypatch, drive)
    assert env["boxes"][-1] == "ccd_session_mgmt can't be turned off here."
    assert frame.store.get("own-1").disabled_mcp == []


def test_refresh_stays_on_the_row_and_says_the_result(frame, env, monkeypatch):
    select(frame, "Tools probe")

    def drive(dialog):
        count = len(env["feedback"])
        dialog.list.SetSelection(2)
        dialog.on_refresh()
        assert pump(lambda: not dialog.busy, timeout=10)
        assert dialog.list.GetSelection() == 2
        assert len(env["feedback"]) == count + 1
        assert env["feedback"][-1] == "4 connected tools, 1 needs sign-in, 1 failed"
        env["mcp"]["error"] = "Claude Code said no."
        dialog.on_refresh()
        assert pump(lambda: not dialog.busy, timeout=10)
        assert env["feedback"][-1] == "Couldn't read the connected tools. Claude Code said no."
    _connected_tools(frame, monkeypatch, drive)


class _MovingRows:
    """A Connected Tools host whose every answer can put a new tool above the
    others, as a server added meanwhile or Codex's apps can."""

    can_turn_off = True

    def __init__(self, *answers):
        self.answers = [list(a) for a in answers]

    def _next(self):
        return self.answers.pop(0) if len(self.answers) > 1 else self.answers[0]

    def load(self, done):
        done(self._next(), "")

    def reconnect(self, server, done):
        done(self._next(), "")

    def set_off(self, server, off, done):
        done(self._next(), "")

    def note(self):
        return "A note."


@pytest.mark.parametrize("action", ["refresh", "reconnect", "turn off"])
def test_refresh_reconnect_and_turn_off_stay_on_the_same_tool_when_a_row_comes_above(
        frame, env, action):
    """By the tool's name, not the row number: a row added above had put you
    on another tool (#729's review)."""
    from thechatplace.ui.dialogs import ConnectedToolsDialog
    alpha, beta = McpServer("alpha", "connected"), McpServer("beta", "connected")
    added = McpServer("aardvark", "connected")
    host = _MovingRows([alpha, beta], [added, alpha, beta])
    dialog = ConnectedToolsDialog(frame, "Chat", host)
    try:
        dialog.list.SetSelection(1)  # beta
        {"refresh": dialog.on_refresh, "reconnect": dialog.on_reconnect,
         "turn off": dialog.on_toggle}[action]()
        assert pump(lambda: not dialog.busy, timeout=10)
        assert dialog.list.GetCount() == 3
        assert dialog._selected().name == "beta"
    finally:
        dialog.Destroy()


def test_a_message_box_closed_sets_no_focus_where_windows_has_put_it_already(frame, env, monkeypatch):
    """Setting it again had NVDA read the row twice (#729's review)."""
    from thechatplace.ui.dialogs import ConnectedToolsDialog
    dialog = ConnectedToolsDialog(frame, "Chat", _MovingRows([McpServer("alpha", "connected")]))
    try:
        calls = []
        dialog.list.SetFocus = lambda: calls.append("list")
        dialog.refresh_btn.SetFocus = lambda: calls.append("refresh")
        monkeypatch.setattr(wx.Window, "FindFocus", staticmethod(lambda: dialog.list))
        dialog._tell("A box.")
        assert calls == []
        dialog._tell("A box.", back_to=dialog.refresh_btn)
        assert calls == ["refresh"]
    finally:
        dialog.Destroy()


def test_a_tool_gone_after_a_refresh_leaves_the_selection_on_its_row_number(frame, env):
    from thechatplace.ui.dialogs import ConnectedToolsDialog
    alpha, beta, gamma = (McpServer(n, "connected") for n in ("alpha", "beta", "gamma"))
    host = _MovingRows([alpha, beta, gamma], [alpha, gamma])
    dialog = ConnectedToolsDialog(frame, "Chat", host)
    try:
        dialog.list.SetSelection(1)  # beta, which goes
        dialog.on_refresh()
        assert pump(lambda: not dialog.busy, timeout=10)
        assert dialog.list.GetSelection() == 1 and dialog._selected().name == "gamma"
    finally:
        dialog.Destroy()


def test_opening_the_dialog_says_nothing_of_its_own(frame, env, monkeypatch):
    select(frame, "Tools probe")
    count = len(env["feedback"])
    _connected_tools(frame, monkeypatch, lambda dialog: None)
    assert len(env["feedback"]) == count


def test_a_list_that_comes_back_as_nothing_doesnt_stick_on_reading(frame):
    from types import SimpleNamespace
    from thechatplace.ui.dialogs import ConnectedToolsDialog
    host = SimpleNamespace(load=lambda done: done(None, ""), note=lambda: "A note.",
                           can_turn_off=False)
    dialog = ConnectedToolsDialog(frame, "Chat", host)
    try:
        assert dialog.loaded and not dialog.busy
        assert "has no connected tools" in dialog.list.GetString(0)
    finally:
        dialog.Destroy()


def test_an_empty_codex_list_says_why_and_how_to_add_one(frame, env, monkeypatch):
    """Nothing set up in Codex (#746): the list's last row says so, and the
    Claude count from earlier; Details says where tools come from; Refresh
    says the same row; and no tool is selected on it."""
    from thechatplace.connected_tools_help import GUIDE_SECTION
    from thechatplace.ui.codex_tools_host import CodexConnectedTools
    from thechatplace.ui.dialogs import ConnectedToolsDialog
    select(frame, "Tools probe")
    _connected_tools(frame, monkeypatch, lambda dialog: None)  # Claude's four
    assert frame.connected_tool_counts == {"Claude": 4}
    host = CodexConnectedTools(frame, _codex_info())
    host.load = lambda done: done([], "")
    said = []
    dialog = ConnectedToolsDialog(frame, "Chat", host, feedback=said.append)
    try:
        assert dialog.toggle_btn.GetLabelText() == "Change Tool"
        line = dialog.list.GetString(0)
        assert dialog.list.GetCount() == 1 and dialog.list.GetSelection() == 0
        assert line.startswith("Codex has no connected tools set up yet. The last Claude chat "
                               "you checked has 4 connected tools.")
        assert dialog.list.GetName() == "Connected tools"  # its label, never the message
        details = dialog.details.GetValue()
        assert details.startswith(line + "\n")  # the row's own text first, as for a tool
        assert "codex mcp add" in details and GUIDE_SECTION in details
        assert details.endswith(host.note())
        assert frame.connected_tool_counts == {"Claude": 4, "Codex": 0}
        dialog.on_refresh()
        assert pump(lambda: said)
        assert said == [line]
        dialog.on_sign_in()
        assert env["boxes"][-1] == "Select a connected tool to sign in to first."
    finally:
        dialog.Destroy()


def test_session_tools_alone_still_say_none_are_set_up(frame, env):
    """The Chat Place's own tools aren't the user's: the line comes after
    them and is where the list opens (#746)."""
    from thechatplace.providers.codex_tools import CodexTool
    from thechatplace.ui.codex_tools_host import CodexConnectedTools
    from thechatplace.ui.dialogs import ConnectedToolsDialog
    host = CodexConnectedTools(frame, _codex_info())
    session_tools = CodexTool("ccd_session_mgmt", "connected", off_for_chat=False,
                              is_session_tools=True)
    host.load = lambda done: done([session_tools], "")
    dialog = ConnectedToolsDialog(frame, "Chat", host)
    try:
        assert dialog.list.GetStrings()[0] == session_tools.text()
        assert dialog.list.GetString(1).startswith("Codex has no connected tools set up yet.")
        assert dialog.list.GetSelection() == 1 and dialog._selected() is None
        assert "codex mcp add" in dialog.details.GetValue()
        dialog.list.SetSelection(0)
        dialog._show_selected()
        assert dialog._selected() is session_tools
        assert "codex mcp add" not in dialog.details.GetValue().split("\n\n")[0]
        # A tool that's set up, even off for this chat, isn't "none".
        dialog._fill([CodexTool("notes", "off"), session_tools])
        assert dialog.list.GetCount() == 2 and not dialog._empty
        assert dialog.list.GetSelection() == 0
    finally:
        dialog.Destroy()


def test_apps_codex_couldnt_list_arent_none(frame, env):
    """``app/list`` failed and there are no servers (#746): not known isn't
    none, so the line says what is known and no count is kept, not even an
    earlier chat's."""
    from thechatplace.providers.codex_tools import CodexTool
    from thechatplace.ui.codex_tools_host import CodexConnectedTools
    from thechatplace.ui.dialogs import ConnectedToolsDialog
    unlisted = CodexTool("Apps unavailable", "Codex could not list apps", read_only=True,
                         display_name="Apps unavailable", placeholder=True)
    rows = [[unlisted]]
    frame.connected_tool_counts.update({"Claude": 4, "Codex": 2})
    host = CodexConnectedTools(frame, _codex_info())
    host.load = lambda done: done(rows[0], "")
    dialog = ConnectedToolsDialog(frame, "Chat", host)
    try:
        line = dialog.list.GetString(1)
        assert line.startswith("No servers are set up in Codex, and its ChatGPT apps couldn't be "
                               "listed. The last Claude chat you checked has 4 connected tools.")
        assert dialog.list.GetSelection() == 1 and dialog.details.GetValue().startswith(line)
        assert frame.connected_tool_counts == {"Claude": 4}
        # Its own row doesn't call it a server, in the list or in Details.
        assert dialog.list.GetString(0) == "Apps unavailable: Codex could not list apps"
        dialog.list.SetSelection(0)
        dialog._show_selected()
        assert dialog.details.GetValue().startswith("Apps unavailable: Codex could not list apps\n")
        dialog.list.SetSelection(1)  # back on the line, where Refresh looks for a tool
        # With a server there are some, but still not a count of them all.
        rows[0] = [CodexTool("notes", "off"), unlisted]
        dialog.on_refresh()
        assert dialog.list.GetCount() == 2 and dialog.list.GetSelection() == 0
        assert frame.connected_tool_counts == {"Claude": 4}
        rows[0] = [CodexTool("notes", "off")]
        dialog.on_refresh()
        assert frame.connected_tool_counts == {"Claude": 4, "Codex": 1}
    finally:
        dialog.Destroy()


def test_refresh_moves_between_the_line_and_the_tools_as_they_come_and_go(frame, env):
    """Added one and pressed Refresh: on it, not on the session tools. Removed
    the last and pressed Refresh: on the line Refresh says (#746). In the order
    Codex gives them: servers, session tools, apps."""
    from thechatplace.providers.codex_tools import CodexTool
    from thechatplace.ui.codex_tools_host import CodexConnectedTools
    from thechatplace.ui.dialogs import ConnectedToolsDialog
    session_tools = CodexTool("ccd_session_mgmt", "connected", off_for_chat=False,
                              is_session_tools=True)
    added = CodexTool("everything", "off")
    offered = CodexTool("app:a", "needs sign-in or installation", app_id="a", display_name="A")
    connected = CodexTool("app:b", "available", app_id="b", display_name="B")
    rows = [[session_tools, offered]]
    host = CodexConnectedTools(frame, _codex_info())
    host.load = lambda done: done(rows[0], "")
    said = []
    dialog = ConnectedToolsDialog(frame, "Chat", host, feedback=said.append)
    try:
        # ChatGPT's unconnected apps aren't the user's tools.
        assert dialog._empty and dialog.list.GetSelection() == 2
        rows[0] = [added, session_tools, offered]
        dialog.on_refresh()
        assert not dialog._empty and dialog.list.GetSelection() == 0
        assert dialog._selected() is added and said[-1] == "3 connected tools, 2 off for this chat"
        rows[0] = [session_tools, offered]
        dialog.on_refresh()
        assert dialog._empty and dialog.list.GetSelection() == 2 and dialog._selected() is None
        assert said[-1] == dialog.list.GetString(2)
        assert frame.connected_tool_counts["Codex"] == 0
        # An app just connected in ChatGPT comes after the session tools and
        # the apps nobody has connected: on it, all the same.
        rows[0] = [session_tools, offered, connected]
        dialog.on_refresh()
        assert dialog.list.GetSelection() == 2 and dialog._selected() is connected
        # A server added before it: Refresh stays on the app, on its new row.
        rows[0] = [added, session_tools, offered, connected]
        dialog.on_refresh()
        assert dialog.list.GetSelection() == 3 and dialog._selected() is connected
        # Already empty, on the session tools: Refresh stays there.
        rows[0] = [session_tools, offered]
        dialog.on_refresh()
        dialog.list.SetSelection(0)
        dialog.on_refresh()
        assert dialog.list.GetSelection() == 0
    finally:
        dialog.Destroy()


def _refresh(dialog):
    dialog.on_refresh()
    assert pump(lambda: not dialog.busy, timeout=10)


def test_refresh_in_a_claude_chat_finds_a_tool_added_since(frame, env, monkeypatch):
    """Claude Code reads its settings as it starts, so the idle one never lists
    a server added after it (#746): Refresh, and only Refresh, asks a new one,
    started once the old one has ended."""
    everything = {"name": "everything", "status": "connected", "scope": "local"}
    env["mcp"]["servers"] = []
    select(frame, "Tools probe")

    def drive(dialog):
        assert dialog._empty
        env["mcp"]["servers"].append(everything)
        _refresh(dialog)
        assert not dialog._empty and dialog._selected().name == "everything"
        assert env["feedback"][-1] == "1 connected tool"
        return [call[0] for call in env["mcp"]["calls"]]
    assert _connected_tools(frame, monkeypatch, drive) == [
        "open", "status", "close", "open", "status"]
    assert pump(lambda: env["mcp"]["closed"] == 2)


def test_refresh_never_ends_a_process_a_sign_in_waits_on(frame, env, monkeypatch):
    """A server's own sign-in (OAuth) comes back to the idle Claude Code that
    asked for it: Refresh asks that one again until the sign-in is over."""
    from thechatplace.claude_mcp import SignIn
    env["mcp"]["sign_in"] = SignIn("https://example.com/authorize", callback_expected=True)
    select(frame, "Tools probe")

    def drive(dialog):
        dialog.list.SetSelection(1)
        dialog.on_sign_in()
        assert pump(lambda: not dialog.busy, timeout=10)
        _refresh(dialog)
        assert env["mcp"]["closed"] == 0
        assert [c[0] for c in env["mcp"]["calls"]] == ["open", "status", "sign_in", "status"]
        dialog.host._session.awaiting_sign_in = False  # the browser came back
        _refresh(dialog)
        assert env["mcp"]["closed"] == 1
    _connected_tools(frame, monkeypatch, drive)


def test_refresh_stays_on_a_tool_whose_row_has_moved(frame, env, monkeypatch):
    """A new idle Claude Code isn't started with a tool turned off for the
    chat, so its row comes after the rest; turned on again, it goes back."""
    select(frame, "Tools probe")

    def drive(dialog):
        dialog.list.SetSelection(2)
        dialog.on_toggle()
        github = env["mcp"]["servers"].pop(2)
        _refresh(dialog)
        assert dialog.list.GetSelection() == 3 and dialog._selected().name == "github"
        assert dialog.list.GetString(3) == "github: off for this chat"
        env["mcp"]["servers"].insert(2, github)
        dialog.on_toggle()
        assert pump(lambda: not dialog.busy, timeout=10)
        assert dialog.list.GetSelection() == 2 and dialog._selected().name == "github"
    _connected_tools(frame, monkeypatch, drive)


def test_reconnect_and_new_chats_stay_on_a_tool_whose_row_has_moved(frame, env, monkeypatch):
    """Reconnect can start a new idle Claude Code too, which lists the tools
    turned off for the chat last: still on the tool it reconnected, not the one
    now on its old row, which the next Turn Off would be for."""
    select(frame, "Tools probe")

    def drive(dialog):
        def moved(*args):
            args[-1](dialog.rows[1:] + dialog.rows[:1], "")
        monkeypatch.setattr(dialog.host, "reconnect", moved)
        monkeypatch.setattr(dialog.host, "set_off_for_new", moved)
        dialog.list.SetSelection(2)
        assert dialog._selected().name == "github"
        dialog.on_reconnect()
        assert dialog.list.GetSelection() == 1 and dialog._selected().name == "github"
        dialog.on_toggle_new_chats()
        assert dialog.list.GetSelection() == 0 and dialog._selected().name == "github"
    _connected_tools(frame, monkeypatch, drive)


def test_turning_a_tool_on_never_ends_a_sign_in_thats_waiting(frame, env, monkeypatch):
    """It takes a new idle Claude Code, and another tool's sign-in is waiting
    on the one there is (#813): it says so, and nothing changes."""
    from thechatplace.claude_mcp import SignIn
    env["mcp"]["sign_in"] = SignIn("https://example.com/authorize", callback_expected=True)
    frame.store.update("own-1", disabled_mcp=["github"])
    select(frame, "Tools probe")

    def drive(dialog):
        dialog.list.SetSelection(1)
        dialog.on_sign_in()
        assert pump(lambda: not dialog.busy, timeout=10)
        dialog.list.SetSelection(2)
        dialog.on_toggle()
        assert env["boxes"][-1].startswith("github is still off. Another tool's sign-in is waiting")
        assert env["mcp"]["closed"] == 0 and not dialog.busy
        assert frame.store.get("own-1").disabled_mcp == ["github"]
        dialog.host._session.awaiting_sign_in = False  # the browser came back
        dialog.on_toggle()
        assert pump(lambda: not dialog.busy, timeout=10)
        assert env["mcp"]["closed"] == 1 and frame.store.get("own-1").disabled_mcp == []
        assert dialog._selected().name == "github" and not dialog._selected().off_for_chat
    _connected_tools(frame, monkeypatch, drive)


def test_the_apps_unavailable_row_isnt_a_tool_to_act_on(frame, env, monkeypatch):
    """Copy with Tool On offered a copy "with Apps unavailable on", and Sign
    In said to press it (#818): each says what the row is instead."""
    from types import SimpleNamespace
    from thechatplace.providers.codex_tools import CodexTool
    from thechatplace.ui.codex_tools_host import CodexConnectedTools
    from thechatplace.ui.dialogs import ConnectedToolsDialog
    record = SimpleNamespace(cli_session_id="c-1", provider_options={})
    host = CodexConnectedTools(_codex_frame(record), _codex_info(is_own=True))
    unlisted = CodexTool("Apps unavailable", "Codex could not list apps", read_only=True,
                         display_name="Apps unavailable", placeholder=True)
    host.load = lambda done: done([unlisted], "")
    for name in ("set_off", "sign_in", "reconnect"):
        monkeypatch.setattr(host, name, lambda *a: pytest.fail("acted on a row that's no tool"))
    dialog = ConnectedToolsDialog(frame, "Chat", host)
    try:
        dialog.list.SetSelection(0)
        count = len(env["boxes"])
        dialog.on_toggle()
        dialog.on_sign_in()
        dialog.on_reconnect()
        _key(dialog, wx.WXK_DELETE)
        assert env["boxes"][count:] == [
            "Apps unavailable: Codex could not list apps. Press Refresh to try again."] * 4
    finally:
        dialog.Destroy()


def _slow_host():
    """A host whose read is answered when the test says."""
    from types import SimpleNamespace
    asked = []
    host = SimpleNamespace(load=asked.append, note=lambda: "A note.", can_turn_off=True)
    return host, asked


def test_while_its_read_the_list_has_no_row_to_land_on(frame):
    """ "Reading this chat's connected tools..." was a row, read, and then the
    first tool twice in its place (#861): it's the list's state now."""
    from thechatplace.ui.dialogs import ConnectedToolsDialog
    host, asked = _slow_host()
    dialog = ConnectedToolsDialog(frame, "Chat", host)
    try:
        assert dialog.list.GetCount() == 0 and dialog.busy and not dialog.loaded
        assert dialog.tools.state.busy_text == dialog.LOADING
        tools = [McpServer("notes", "connected"), McpServer("notes", "failed")]
        asked[0](tools, "")
        assert not dialog.busy and dialog.loaded and not dialog.tools.state.busy_text
        # Two with one name are still two rows, and one is selected.
        assert dialog.list.GetStrings() == [t.text() for t in tools]
        assert dialog._selected() is tools[0]
        assert dialog.details.GetValue().startswith(tools[0].text())
    finally:
        dialog.Destroy()


#: A Mac's buttons take the focus only with Full Keyboard Access on, so the
#: focus doesn't wait on one there.
not_on_a_mac = pytest.mark.skipif(sys.platform == "darwin",
                                  reason="the focus doesn't wait on Close on a Mac")


def _opened(frame, host, feedback=None):
    from thechatplace.ui.dialogs import ConnectedToolsDialog
    dialog = ConnectedToolsDialog(frame, "Chat", host, feedback)
    dialog.Show()
    dialog.Raise()
    pump(lambda: False, timeout=0.3)
    return dialog


@not_on_a_mac
def test_the_focus_waits_on_close_and_comes_to_the_list_after_its_tools(frame):
    """JAWS read the first tool three times when it came to a list you were
    already in (#861): the focus comes after it. From Close, whose name is
    the same however late a screen reader reads it: Orca read Details once
    its text was already the first tool's."""
    host, asked = _slow_host()
    dialog = _opened(frame, host)
    try:
        if not dialog.close_btn.HasFocus():
            pytest.skip("the window couldn't take the focus here")
        assert dialog.list.IsEnabled()  # you can go there yourself meanwhile
        came = []
        dialog.list.Bind(wx.EVT_SET_FOCUS, lambda e: (
            came.append((dialog.list.GetCount(), dialog.list.GetSelection())), e.Skip()))
        asked[0]([McpServer("notes", "connected"), McpServer("github", "connected")], "")
        assert pump(lambda: came)
        assert came == [(2, 0)] and dialog.list.HasFocus()
        assert dialog.details.GetValue().startswith("notes")
    finally:
        dialog.Destroy()


@not_on_a_mac
def test_slow_tools_are_said_to_be_read_once_and_quick_ones_arent(frame, monkeypatch):
    from thechatplace.ui.dialogs import ConnectedToolsDialog
    monkeypatch.setattr(ConnectedToolsDialog, "IsActive", lambda self: True)
    # Kept, and run here: on Windows ``pump`` has no loop to run a timer in.
    later = []
    monkeypatch.setattr(wx, "CallLater", lambda ms, call, *args: later.append((ms, call)))

    def time_is_up():
        calls = [call for ms, call in later if ms == ConnectedToolsDialog.SAY_LOADING_MS]
        later.clear()
        assert len(calls) == 1
        calls[0]()
    for slow in (True, False):
        host, asked = _slow_host()
        said = []
        dialog = _opened(frame, host, said.append)
        try:
            assert not said
            if slow:
                time_is_up()
                assert said == [dialog.LOADING]
                dialog._say_loading()  # as when you go into the empty list
            asked[0]([McpServer("notes", "connected")], "")
            if not slow:
                time_is_up()
            assert said == ([dialog.LOADING] if slow else [])
        finally:
            dialog.Destroy()


def test_the_tools_dont_take_the_focus_once_youve_moved(frame):
    host, asked = _slow_host()
    dialog = _opened(frame, host)
    try:
        dialog.details.SetFocus()
        pump(lambda: False, timeout=0.1)
        if not dialog.details.HasFocus():
            pytest.skip("the window couldn't take the focus here")
        asked[0]([McpServer("notes", "connected")], "")
        pump(lambda: False, timeout=0.3)
        assert dialog.loaded and dialog.details.HasFocus()
        assert dialog._selected().name == "notes"
    finally:
        dialog.Destroy()


def test_tools_that_cant_be_read_have_the_focus_come_to_the_line_saying_so(frame):
    host, asked = _slow_host()
    dialog = _opened(frame, host)
    try:
        if not (dialog.close_btn if dialog.WAIT_ON_CLOSE else dialog.list).HasFocus():
            pytest.skip("the window couldn't take the focus here")
        asked[0]([], "Claude Code didn't answer.")
        assert pump(lambda: dialog.list.HasFocus())
        assert dialog.list.GetString(0).startswith("Couldn't read the connected tools.")
        assert dialog.details.GetValue().startswith("Couldn't read the connected tools.")
    finally:
        dialog.Destroy()


@msaa
def test_opening_reads_one_row_once(frame):
    """One focus report on the row it opens on, when the tools come late and
    when they come at once (#861)."""
    import win_events
    from thechatplace.ui.dialogs import ConnectedToolsDialog
    tools = [McpServer("notes", "connected"), McpServer("github", "connected")]
    for late in (True, False):
        host, asked = _slow_host()
        dialog = ConnectedToolsDialog(frame, "Chat", host)
        try:
            with win_events.Recorder(lambda: (dialog.list.GetHandle(),)) as rec:
                dialog.Show()
                dialog.Raise()
                pump(lambda: False, timeout=0.3)
                dialog.list.SetFocus()
                if late:
                    rec.deliver(0.5)
                if not dialog.list.HasFocus() or not dialog.IsActive():
                    pytest.skip("the window couldn't take the focus here")
                if late:
                    # Windows' own report, on the row that isn't there: what
                    # reads the busy text.
                    rec.heard.clear()
                asked[0](tools, "")
                rec.deliver(0.7)  # its timers too
                assert dialog.loaded
                heard = [c for e, c in rec.heard if e == "focus" and c]
            assert heard == [1] if late else heard[-1] == 1 and len(heard) <= 2, (late, rec.heard)
        finally:
            dialog.Destroy()


def test_closing_while_refresh_ends_the_old_process_starts_no_new_one(frame, env):
    import threading
    select(frame, "Tools probe")
    host, answers = _host(frame), []
    session = host._open()
    ending, carry_on, ended = threading.Event(), threading.Event(), session.close

    def slow_close():
        ending.set()
        carry_on.wait(10)
        ended()
    session.close = slow_close
    host.refresh(lambda *a: answers.append(a))
    assert ending.wait(10)
    host.close()  # doesn't wait for the old one, and has nothing to end twice
    carry_on.set()
    assert pump(lambda: env["mcp"]["closed"] == 1)
    pump(lambda: False, timeout=0.5)
    assert answers == [] and host._session is None
    assert [c[0] for c in env["mcp"]["calls"]] == ["open", "close"]


def test_an_empty_claude_list_says_where_claudes_tools_come_from(frame, env, monkeypatch):
    env["mcp"]["servers"] = []
    select(frame, "Tools probe")

    def drive(dialog):
        return dialog.list.GetStrings(), dialog.details.GetValue()
    rows, details = _connected_tools(frame, monkeypatch, drive)
    assert rows[-1].startswith("Claude has no connected tools in this chat's folder.")
    assert "claude mcp add" in details and ".mcp.json" in details and "claude.ai" in details
    assert frame.connected_tool_counts["Claude"] == 0


def _codex_frame(record=None, work=None):
    from types import SimpleNamespace
    work = work or (lambda action, done: done(action(), False))
    return SimpleNamespace(store=SimpleNamespace(get=lambda *a, **k: record),
                           sessions=SimpleNamespace(connected_tools=lambda info, **options: []),
                           _codex_work=work,
                           _codex_tools_load=lambda key, action, done: work(action, done))


def _codex_info(is_own=False):
    from types import SimpleNamespace
    return SimpleNamespace(cli_session_id="c-1", is_own=is_own, title="Chat")


@pytest.mark.parametrize("reason,said", [(None, "Codex could not say."), ("Codex is busy.", "Codex is busy.")])
def test_codex_failure_with_no_words_still_ends_the_wait(frame, reason, said):
    """_codex_work gives (None, True) when it has no words for a failure, which
    left the list on "Reading..." for good (#468)."""
    from thechatplace.ui.codex_tools_host import CodexConnectedTools
    from thechatplace.ui.dialogs import ConnectedToolsDialog
    host = CodexConnectedTools(_codex_frame(work=lambda action, done: done(reason, True)), _codex_info())
    dialog = ConnectedToolsDialog(frame, "Chat", host)
    try:
        assert dialog.load_error == f"Couldn't read the connected tools. {said}"
        assert dialog.list.GetString(0) == dialog.load_error and not dialog.busy
    finally:
        dialog.Destroy()


def test_a_codex_chat_from_elsewhere_reads_as_read_only(frame, env):
    from thechatplace.providers.codex_tools import CodexTool
    from thechatplace.ui.codex_tools_host import CodexConnectedTools
    from thechatplace.ui.dialogs import ConnectedToolsDialog
    host = CodexConnectedTools(_codex_frame(), _codex_info())
    host.load = lambda done: done([CodexTool("notes", "configured", off_for_chat=False,
                                             read_only=True)], "")
    dialog = ConnectedToolsDialog(frame, "Chat", host)
    try:
        assert dialog.list.GetString(0) == "notes: configured Codex MCP server"
        details = dialog.details.GetValue()
        assert "can't be changed here" in details and "off for this chat" not in details
        # No button that can only say "can't" once pressed (#729's acceptance test).
        assert not dialog.toggle_btn.IsShown()
        # Nor pressed by Alt+O while hidden, as Windows still did (seen under NVDA).
        assert not dialog.toggle_btn.IsEnabled() and "&" not in dialog.toggle_btn.GetLabel()
        dialog.on_toggle()
        assert env["boxes"][-1] == READ_ONLY_TOOLS
    finally:
        dialog.Destroy()


def test_codex_read_status_on_an_off_tool_says_a_copy_is_how(frame, env):
    from thechatplace.providers.codex_tools import CodexTool
    from thechatplace.ui.codex_tools_host import CodexConnectedTools
    from thechatplace.ui.dialogs import ConnectedToolsDialog
    host = CodexConnectedTools(_codex_frame(), _codex_info())
    host.load = lambda done: done([CodexTool("notes", "off")], "")
    dialog = ConnectedToolsDialog(frame, "Chat", host)
    try:
        dialog.on_reconnect()
        assert "Copy with Tool On makes a new copy" in env["boxes"][-1]
        assert "Turn it on first" not in env["boxes"][-1]
    finally:
        dialog.Destroy()


def test_codex_consent_is_parented_on_the_dialog_not_the_disabled_window(frame, monkeypatch):
    from types import SimpleNamespace
    from thechatplace.providers.codex_tools import CodexTool
    from thechatplace.ui.codex_tools_host import CodexConnectedTools
    from thechatplace.ui.dialogs import ConnectedToolsDialog
    record = SimpleNamespace(cli_session_id="c-1", provider_options={})
    host = CodexConnectedTools(_codex_frame(record), _codex_info(is_own=True))
    host.load = lambda done: done([CodexTool("notes", "off")], "")
    parents = []
    monkeypatch.setattr(wx, "MessageBox", lambda *a, **k: parents.append(a[3]) or wx.NO)
    dialog = ConnectedToolsDialog(frame, "Chat", host)
    try:
        dialog.on_toggle()
        assert parents == [dialog]
    finally:
        dialog.Destroy()


@pytest.mark.parametrize("off", [True, False])
def test_copy_with_tool_says_the_copy_keeps_the_originals_settings(frame, env, off):
    """A tools copy keeps the original's settings, as Rewind's and Branch's
    copies do: the question and the message on open say so (#596, decision 3)."""
    from types import SimpleNamespace
    from thechatplace.providers.codex_tools import CodexTool
    from thechatplace.ui.codex_extras import copy_note
    from thechatplace.ui.codex_tools_host import CodexConnectedTools
    from thechatplace.ui.dialogs import ConnectedToolsDialog
    record = SimpleNamespace(cli_session_id="c-1", provider_options={"mcp_servers": [] if off else ["notes"]})
    copy = SimpleNamespace(title="Chat (tools copy)", forked_from=None)
    copy.to_info = lambda: SimpleNamespace(cli_session_id="c-2", is_own=True, title=copy.title)
    said, opened = [], []
    codex_frame = _codex_frame(record)
    codex_frame.sessions.copy_with_tools = lambda *a, **k: copy
    codex_frame.store.add = lambda record: None
    codex_frame._store_write = lambda write, record: True
    codex_frame._feedback = said.append
    codex_frame.open_session = opened.append
    codex_frame.refresh_sessions = lambda: None
    host = CodexConnectedTools(codex_frame, _codex_info(is_own=True))
    host.load = lambda done: done([CodexTool("notes", "connected", off_for_chat=off)], "")
    dialog = ConnectedToolsDialog(frame, "Chat", host)
    try:
        count = len(env["boxes"])
        dialog.on_toggle()
        asked = env["boxes"][count:]
        assert len(asked) == 1
        assert asked[0].startswith("A new copy of this chat will be made, and this chat is kept. "
                                   + copy_note(tools=False) + " ")
        assert asked[0].endswith(" Make a new copy of this chat with notes " + ("on?" if off else "off?"))
        assert "keeps the original's permission mode" in asked[0] and "connected tools" not in asked[0]
        assert said[-1] == ("Opened Chat (tools copy). It keeps the original's settings. "
                            "The original chat is kept.")
        assert len(opened) == 1
    finally:
        dialog.Destroy()


@pytest.mark.parametrize("off,button", [(True, "Copy with Tool On"), (False, "Copy with Tool Off")])
def test_delete_in_a_codex_chat_makes_no_copy_and_says_what_to_press(frame, env, monkeypatch, off, button):
    """Delete turned a tool off in a Claude chat, and in a Codex chat made a
    whole new chat from one key (#596): now it says which button makes one."""
    from types import SimpleNamespace
    from thechatplace.providers.codex_tools import CodexTool
    from thechatplace.ui.codex_tools_host import CodexConnectedTools
    from thechatplace.ui.dialogs import ConnectedToolsDialog
    record = SimpleNamespace(cli_session_id="c-1", provider_options={"mcp_servers": [] if off else ["notes"]})
    copied = []
    codex_frame = _codex_frame(record)
    codex_frame.sessions.copy_with_tools = lambda *a: copied.append(a)
    host = CodexConnectedTools(codex_frame, _codex_info(is_own=True))
    host.load = lambda done: done([CodexTool("notes", "connected", off_for_chat=off)], "")
    asked = []
    monkeypatch.setattr(host, "set_off", lambda *a: asked.append(a))
    dialog = ConnectedToolsDialog(frame, "Chat", host)
    try:
        count = len(env["boxes"])
        for code in (wx.WXK_DELETE, wx.WXK_NUMPAD_DELETE, wx.WXK_BACK):
            _key(dialog, code)
        assert asked == [] and copied == []
        said = env["boxes"][count:]
        assert len(said) == 3
        key = "" if sys.platform == "darwin" else " (Alt+O)"
        assert said[0] == f"In a Codex chat, a tool changes only in a new copy: press {button}{key} to make one."
        assert dialog.list.GetString(0).startswith("notes")
        # The button itself still makes the copy.
        dialog.on_toggle()
        assert len(asked) == 1 and asked[0][1] is (not off)
    finally:
        dialog.Destroy()


def test_delete_in_a_codex_chat_checks_first_as_the_button_does(frame, env, monkeypatch):
    """Delete said "press Copy with Tool Off" while the list was loading, after
    a failed read, on an empty list and on the session tools, which can't be
    turned off (#601's review): it answers as the button would instead."""
    from types import SimpleNamespace
    from thechatplace.providers.codex_tools import CodexTool
    from thechatplace.ui.codex_tools_host import CodexConnectedTools
    from thechatplace.ui.dialogs import ConnectedToolsDialog
    record = SimpleNamespace(cli_session_id="c-1", provider_options={})
    host = CodexConnectedTools(_codex_frame(record), _codex_info(is_own=True))
    session_tools = CodexTool("ccd_session_mgmt", "connected", off_for_chat=False, is_session_tools=True)
    host.load = lambda done: done([session_tools], "")
    monkeypatch.setattr(host, "set_off", lambda *a: pytest.fail("Delete made a copy"))
    dialog = ConnectedToolsDialog(frame, "Chat", host)
    try:
        # It opens on the line saying there are no tools of the user's (#746).
        assert dialog.list.GetSelection() == 1
        dialog.list.SetSelection(0)
        _key(dialog, wx.WXK_DELETE)
        assert env["boxes"][-1] == f"{session_tools.label} can't be turned off here."
        dialog.busy = "Still reading the connected tools. Try again in a moment."
        _key(dialog, wx.WXK_DELETE)
        assert env["boxes"][-1] == dialog.busy
        dialog.busy = ""
        dialog._fill([])
        _key(dialog, wx.WXK_DELETE)
        assert env["boxes"][-1] == "Select a connected tool to change first."
        dialog._failed("Codex could not say.")
        _key(dialog, wx.WXK_DELETE)
        assert env["boxes"][-1] == ("Couldn't read the connected tools. Codex could not say. "
                                    "Press Refresh to try again.")
        assert not any("Copy with Tool" in box for box in env["boxes"])
    finally:
        dialog.Destroy()


def test_delete_in_a_codex_chat_from_elsewhere_still_says_why_not(frame, env):
    from thechatplace.providers.codex_tools import CodexTool
    from thechatplace.ui.codex_tools_host import CodexConnectedTools
    from thechatplace.ui.dialogs import ConnectedToolsDialog
    host = CodexConnectedTools(_codex_frame(), _codex_info())
    host.load = lambda done: done([CodexTool("notes", "configured", off_for_chat=False, read_only=True)], "")
    dialog = ConnectedToolsDialog(frame, "Chat", host)
    try:
        _key(dialog, wx.WXK_DELETE)
        assert env["boxes"][-1] == READ_ONLY_TOOLS
    finally:
        dialog.Destroy()


def test_after_why_not_focus_goes_back_where_you_were(frame, env, monkeypatch):
    """Delete in the list of a Codex chat started elsewhere put focus on Turn
    Off for This Chat after saying why not (bld12's acceptance test): it goes
    back to the list. From the button, back to the button."""
    from thechatplace.providers.codex_tools import CodexTool
    from thechatplace.ui.codex_tools_host import CodexConnectedTools
    from thechatplace.ui.dialogs import ConnectedToolsDialog
    host = CodexConnectedTools(_codex_frame(), _codex_info())
    host.load = lambda done: done([CodexTool("notes", "configured", off_for_chat=False, read_only=True)], "")
    dialog = ConnectedToolsDialog(frame, "Chat", host)
    try:
        focused = []
        for control in (dialog.list, dialog.toggle_btn):
            monkeypatch.setattr(control, "SetFocus", lambda c=control: focused.append(c))
        monkeypatch.setattr(wx.Window, "FindFocus", staticmethod(lambda: dialog.list))
        _key(dialog, wx.WXK_DELETE)
        from thechatplace.ui.dialogs import READ_ONLY_TOOLS
        assert env["boxes"][-1] == READ_ONLY_TOOLS
        assert not dialog.toggle_btn.IsShown()
        assert not focused  # The list still has focus, so it needn't be read again.
        dialog.list.SetSelection(wx.NOT_FOUND)
        _key(dialog, wx.WXK_DELETE)
        assert env["boxes"][-1] == "Select a connected tool to turn off first."
        assert not focused
        # With focus outside the window it returns to the list. A hidden
        # Turn Off button must never receive the focus.
        monkeypatch.setattr(wx.Window, "FindFocus", staticmethod(lambda: None))
        dialog.list.SetSelection(0)
        dialog.on_toggle()
        assert focused == [dialog.list]
    finally:
        dialog.Destroy()


@pytest.mark.parametrize("is_own", [True, False])
def test_codex_sign_in_off_and_external_tools_shows_real_address_without_copy(frame, env, monkeypatch, is_own):
    from types import SimpleNamespace
    from thechatplace.providers.codex_tools import CodexTool
    from thechatplace.ui.codex_tools_host import CodexConnectedTools, SIGN_IN_NOT_OPENED
    from thechatplace.ui.dialogs import ConnectedToolsDialog, ElicitationDialog
    info = _codex_info(is_own=is_own)
    record = SimpleNamespace(cli_session_id="c-1", provider_options={}) if is_own else None
    stub = _codex_frame(record)
    stub._feedback = lambda text: None
    calls, addresses = [], []
    def action(selected, name, verb, *ids):
        calls.append((selected, name, verb, *ids))
        return {"authorizationUrl": "https://tools.example/authorize?state=probe", "loginId": "probe-login"}
    stub.sessions.connected_tool_action = action
    host = CodexConnectedTools(stub, info)
    tool = CodexTool("notes", "off" if is_own else "needs-auth",
                     off_for_chat=is_own, read_only=not is_own)
    host.load = lambda done: done([tool], "")
    seen = {}
    def cancel(dialog):
        addresses.append(dialog.request.url)
        seen.update(title=dialog.GetTitle(), later=dialog.later_btn,
                    address=dialog.address_text.GetValue(),
                    escape=dialog.GetEscapeId() == dialog.decline_btn.GetId())
        return wx.ID_CANCEL
    monkeypatch.setattr(ElicitationDialog, "ShowModal", cancel)
    boxes = []
    monkeypatch.setattr(wx, "MessageBox", lambda text, title, *a, **k: boxes.append((title, text)) or wx.OK)
    focused = []
    dialog = ConnectedToolsDialog(frame, "Chat", host)
    monkeypatch.setattr(dialog.sign_in_btn, "SetFocus", lambda: focused.append("sign in"))
    monkeypatch.setattr(dialog.refresh_btn, "SetFocus", lambda: focused.append("refresh"))
    try:
        dialog.on_sign_in()
        assert calls == [(info, "notes", "login"), (info, "notes", "cancel_login", "probe-login")]
        assert addresses == ["https://tools.example/authorize?state=probe"]
        # Says what it is and where it goes (#729's acceptance test), with
        # nothing waiting for an answer later: Escape declines.
        assert seen == {"title": "Sign In to notes", "later": None, "escape": True,
                        "address": "Opens tools.example: https://tools.example/authorize?state=probe"}
        # Declining is said in a box of its own, and focus goes back to Sign
        # In, not to Refresh as after a sign-in (#729's acceptance test).
        assert boxes == [("Sign In: notes", SIGN_IN_NOT_OPENED)]
        assert focused == ["sign in"]
        assert not dialog.busy
        assert not env["opened"]
        if record is not None:
            assert record.provider_options == {}
    finally:
        dialog.Destroy()


def test_declining_an_apps_page_goes_back_to_sign_in_too(frame, env, monkeypatch):
    from thechatplace.providers.codex_tools import CodexTool
    from thechatplace.ui.codex_tools_host import APP_PAGE_NOT_OPENED, CodexConnectedTools
    from thechatplace.ui.dialogs import ConnectedToolsDialog, ElicitationDialog
    stub = _codex_frame()
    stub._feedback = lambda text: None
    host = CodexConnectedTools(stub, _codex_info())
    app = CodexTool("app:docs", "available", app_id="docs", display_name="Project documents",
                    install_url="https://chatgpt.com/apps/docs")
    host.load = lambda done: done([app], "")
    titles = []
    def decline(dialog):
        titles.append(dialog.GetTitle())
        dialog._on_decline()
        return wx.ID_OK
    monkeypatch.setattr(ElicitationDialog, "ShowModal", decline)
    monkeypatch.setattr(ElicitationDialog, "EndModal", lambda self, code: None)
    focused = []
    dialog = ConnectedToolsDialog(frame, "Chat", host)
    monkeypatch.setattr(dialog.sign_in_btn, "SetFocus", lambda: focused.append("sign in"))
    try:
        dialog.on_sign_in()
        assert titles == ["Connect Project documents"]
        assert env["boxes"][-1] == APP_PAGE_NOT_OPENED
        assert focused == ["sign in"] and not env["opened"]
    finally:
        dialog.Destroy()


def test_each_box_is_titled_for_what_it_answers_not_the_dialog(frame, env, monkeypatch):
    """Each box had Connected Tools' own title, so "Connected Tools: Chat
    dialog" was said twice, once for each window (#729's acceptance test)."""
    from thechatplace.providers.codex_tools import CodexTool
    from thechatplace.ui.codex_tools_host import CodexConnectedTools
    from thechatplace.ui.dialogs import ConnectedToolsDialog
    host = CodexConnectedTools(_codex_frame(), _codex_info())
    rows = [CodexTool("everything", "configured", off_for_chat=False, read_only=True,
                      auth="unsupported"),
            CodexTool("notes", "configured", off_for_chat=False, read_only=True)]
    host.load = lambda done: done(rows, "")
    titled = []
    monkeypatch.setattr(wx, "MessageBox", lambda text, title, *a, **k: titled.append(title) or wx.OK)
    dialog = ConnectedToolsDialog(frame, "Chat", host)
    try:
        dialog.on_sign_in()
        dialog.list.SetSelection(1)
        dialog.on_reconnect()
        _key(dialog, wx.WXK_DELETE)
        dialog.busy = "Still reading the connected tools. Try again in a moment."
        dialog.on_refresh()
        dialog.busy = ""
        dialog._fill([])
        dialog.on_sign_in()
        # Delete's box isn't titled for the Turn Off button, which a chat
        # started elsewhere doesn't show (#729's review).
        assert titled == ["Sign In: everything", "Reconnect: notes", "Tools: notes",
                          "Refresh", "Sign In"]
        assert dialog.GetTitle() not in titled
    finally:
        dialog.Destroy()


def test_a_refresh_nobody_pressed_waits_rather_than_showing_a_box(frame, env, monkeypatch):
    """A sign-in finishing while something else was under way showed "Still
    ..." in a box titled Refresh, which nobody had pressed (#729's review)."""
    from thechatplace.providers.codex_tools import CodexTool
    from thechatplace.ui.codex_tools_host import CodexConnectedTools
    from thechatplace.ui.dialogs import ConnectedToolsDialog
    host = CodexConnectedTools(_codex_frame(), _codex_info())
    reads = []
    def load(done):
        reads.append(1)
        done([CodexTool("notes", "configured", off_for_chat=False, read_only=True)], "")
    host.load = load
    said = []
    dialog = ConnectedToolsDialog(frame, "Chat", host, feedback=said.append)
    # The retry's timer, run here rather than waited for: a test's event
    # pump doesn't reliably fire timers on Windows.
    later = []
    monkeypatch.setattr(wx, "CallLater", lambda ms, call, *a: later.append((ms, call)))
    try:
        boxes = len(env["boxes"])
        dialog.busy = "Still asking for sign-in information. Try again in a moment."
        dialog.refresh_when_free()
        assert len(env["boxes"]) == boxes and len(reads) == 1
        assert [ms for ms, _call in later] == [1000]
        later.pop()[1]()  # still busy: waits again
        assert len(reads) == 1 and len(later) == 1
        dialog.busy = ""
        later.pop()[1]()
        assert len(reads) == 2 and not later
        assert len(env["boxes"]) == boxes and said  # read again, and said how it came out
    finally:
        dialog.Destroy()


def test_reconnect_in_a_codex_chat_from_elsewhere_says_why_and_asks_codex_nothing(frame, env):
    from thechatplace.providers.codex_rpc import CodexReconnectRefused
    from thechatplace.providers.codex_tools import CodexTool
    from thechatplace.ui.codex_tools_host import CodexConnectedTools
    from thechatplace.ui.dialogs import ConnectedToolsDialog
    def unexpected(*args):
        pytest.fail("Codex has no connection to reconnect for a chat started elsewhere")
    stub = _codex_frame()
    stub.sessions.connected_tool_action = unexpected
    host = CodexConnectedTools(stub, _codex_info())
    tool = CodexTool("everything", "configured", off_for_chat=False, read_only=True)
    host.load = lambda done: done([tool], "")
    dialog = ConnectedToolsDialog(frame, "Chat", host)
    try:
        dialog.on_reconnect()
        reason = CodexReconnectRefused.REASONS["not_own"]
        assert env["boxes"][-1] == f"Couldn't reconnect everything. {reason}"
        assert "Sign In still works" in reason
        assert dialog.list.GetString(0) == tool.text() and not dialog.busy
    finally:
        dialog.Destroy()


@pytest.mark.parametrize("result,said", [
    (None, "Codex didn't say why."),
    ("Codex couldn't reconnect its tools. Check", "Codex couldn't reconnect its tools. Check")])
def test_a_failed_codex_reconnect_gives_a_reason_and_a_next_step(frame, env, result, said):
    """"Codex could not reconnect this tool." left nothing to do (#729's
    acceptance test): the app's own reason, or a next step when there's none."""
    from types import SimpleNamespace
    from thechatplace.providers.codex_tools import CodexTool
    from thechatplace.ui.codex_tools_host import CodexConnectedTools
    from thechatplace.ui.dialogs import ConnectedToolsDialog
    record = SimpleNamespace(cli_session_id="c-1", provider_options={"mcp_servers": ["notes"]})
    stub = _codex_frame(record, work=lambda action, done: done(result, True))
    host = CodexConnectedTools(stub, _codex_info(is_own=True))
    host.load = lambda done: done([CodexTool("notes", "failed", off_for_chat=False)], "")
    dialog = ConnectedToolsDialog(frame, "Chat", host)
    try:
        dialog.on_reconnect()
        assert env["boxes"][-1].startswith("Couldn't reconnect notes. " + said)
        assert "could not reconnect this tool" not in env["boxes"][-1]
        if result is None:
            assert "codex mcp list" in env["boxes"][-1]
    finally:
        dialog.Destroy()


def test_a_copilot_chat_hears_which_chats_have_connected_tools(frame, env, monkeypatch):
    from types import SimpleNamespace
    monkeypatch.setattr(frame, "_selected_session",
                        lambda: SimpleNamespace(provider="copilot", title="Chat"))
    frame.on_connected_tools()
    assert env["feedback"][-1] == ("Connected Tools is for Claude and Codex chats. Chat is a "
                                   "Copilot chat.")


def test_a_desktop_chat_can_be_read_but_not_changed(frame, env, monkeypatch):
    select(frame, "Desktop one")

    def drive(dialog):
        dialog.list.SetSelection(0)
        dialog.on_toggle()
        return dialog.details.GetValue(), dialog.toggle_btn.IsShown(), dialog.new_chats_btn.IsShown()
    details, toggle_shown, new_chats_shown = _connected_tools(frame, monkeypatch, drive)
    # As in a Codex chat started elsewhere (#729's acceptance test): no Turn
    # Off for This Chat, but Turn Off for New Chats is about chats to come.
    assert not toggle_shown and new_chats_shown
    assert env["boxes"][-1] == READ_ONLY_TOOLS
    assert "can't be turned off for it here" in details


def test_sign_in_opens_the_page_and_says_what_to_do(frame, env, monkeypatch):
    select(frame, "Tools probe")

    def drive(dialog):
        dialog.list.SetSelection(1)
        dialog._show_selected()
        dialog.on_sign_in()
        assert pump(lambda: not dialog.busy, timeout=10)
    _connected_tools(frame, monkeypatch, drive)
    assert ("sign_in", "claude.ai Morningstar") in env["mcp"]["calls"]
    assert env["opened"] == ["https://claude.ai/api/organizations/org/mcp/start-auth/srv"]
    assert env["boxes"][-1].startswith(
        "Your browser opened claude.ai to sign in to claude.ai Morningstar. Sign in there, "
        "then come back and press Refresh.")


def _host(frame):
    from thechatplace.ui.mcp_host import ClaudeConnectedTools
    return ClaudeConnectedTools(frame, frame._selected_session())


def test_closing_during_sign_in_never_opens_the_browser(frame, env):
    select(frame, "Tools probe")
    host = _host(frame)
    answers = []
    server = McpServer("claude.ai Morningstar", "needs-auth")
    host.sign_in(server, lambda *a: answers.append(a))
    host.close()
    pump(lambda: False, timeout=0.5)
    assert env["opened"] == [] and answers == []


def test_an_address_the_system_refuses_is_said_and_the_dialog_is_not_left_busy(frame, env, monkeypatch):
    def refuses(url):
        raise ValueError("embedded null character")
    monkeypatch.setattr(platform_paths, "open_url", refuses)
    select(frame, "Tools probe")

    def drive(dialog):
        dialog.list.SetSelection(1)
        dialog.on_sign_in()
        assert pump(lambda: not dialog.busy, timeout=10)
    _connected_tools(frame, monkeypatch, drive)
    assert "Couldn't start signing in" in env["boxes"][-1]
    assert "embedded null character" in env["boxes"][-1]


def test_an_expired_sign_in_is_said_while_the_dialog_is_open(frame, env):
    select(frame, "Tools probe")
    host = _host(frame)
    host._say_expired(["own-oauth"])
    assert env["feedback"][-1].startswith("The sign-in for own-oauth expired after 15 minutes.")
    count = len(env["feedback"])
    host.close()
    host._say_expired(["own-oauth"])
    assert len(env["feedback"]) == count


def test_a_session_that_died_is_replaced_and_closed(frame, env):
    select(frame, "Tools probe")
    host = _host(frame)
    first = host._open()
    first.closed = True
    assert host._open() is not first
    assert env["mcp"]["closed"] == 1
    host.close()


def test_sign_in_on_a_connected_tool_says_so(frame, env, monkeypatch):
    select(frame, "Tools probe")

    def drive(dialog):
        dialog.list.SetSelection(0)
        dialog.on_sign_in()
    _connected_tools(frame, monkeypatch, drive)
    assert env["boxes"][-1] == "claude.ai Microsoft Learn is connected already."
    assert env["opened"] == []


def test_sign_in_on_a_removed_codex_tool_says_its_removed(frame, env, monkeypatch):
    # Off for this chat isn't what happened to it, and turning it on wouldn't help.
    from thechatplace.providers.codex_tools import CodexTool
    select(frame, "Tools probe")
    removed = CodexTool("gone", "", off_for_chat=False, missing=True)

    def drive(dialog):
        monkeypatch.setattr(dialog, "_selected", lambda: removed)
        dialog.on_sign_in()
    _connected_tools(frame, monkeypatch, drive)
    assert env["boxes"][-1] == removed.text()
    assert "off for this chat" not in env["boxes"][-1]
    assert ("sign_in", "gone") not in env["mcp"]["calls"]


def test_reconnect_reads_it_again(frame, env, monkeypatch):
    select(frame, "Tools probe")

    def drive(dialog):
        dialog.list.SetSelection(2)
        dialog.on_reconnect()
        assert pump(lambda: not dialog.busy, timeout=10)
        return dialog.tools.rows[2].text  # on screen too, unless you're on it
    row = _connected_tools(frame, monkeypatch, drive)
    assert row == "github: connected, your settings"
    assert env["boxes"][-1] == "github: connected, your settings"


def test_a_refusal_is_said_in_the_list(frame, env, monkeypatch):
    env["mcp"]["error"] = "This version of Claude Code can't do that."
    select(frame, "Tools probe")

    def drive(dialog):
        return list(dialog.list.GetStrings()), dialog.list.GetName()
    rows, name = _connected_tools(frame, monkeypatch, drive)
    assert rows == ["Couldn't read the connected tools. This version of Claude Code can't do "
                    "that."]
    assert name == "Connected tools"


def test_connected_tools_needs_a_folder_that_is_there(frame, env, monkeypatch):
    frame.store.update("own-1", cwd=str(env["tmp"] / "gone"))
    frame.refresh_sessions(force=True)
    assert pump(lambda: not frame._snapshot_busy)
    select(frame, "Tools probe")
    frame.session_list.SetFocus()
    frame.on_connected_tools()
    assert env["feedback"][-1] == ("Tools probe's folder isn't there, so Claude Code can't say "
                                   "which tools it has.")


# -- a turn's start ---------------------------------------------------------------------------

def _start(frame, servers):
    frame._runners["own-1"] = FakeRunner([], "", "", None)
    frame._on_turn_event({"id": "own-1"}, "Tools probe", TurnEvent(
        "started", session_id="own-1", data={"model": "", "mcp_servers": servers}))


def test_a_turn_says_once_which_tools_claude_cant_use(frame, env):
    from thechatplace.speech import ANNOUNCE_FULL
    frame.speech.announce = ANNOUNCE_FULL
    servers = [{"name": "claude.ai Morningstar", "status": "needs-auth"},
               {"name": "claude.ai Microsoft Learn", "status": "connected"},
               {"name": "github", "status": "failed"}]
    _start(frame, servers)
    said = ("Tools probe: Claude can't use claude.ai Morningstar: it needs sign-in. Claude "
            "can't use github: it failed to connect. To fix this, or stop hearing it, use "
            "Tools, Connected Tools.")
    assert env["feedback"][-1] == said
    # Too long for the status bar, which would cut off what you can do.
    assert frame._status_latest == ("Claude can't use 2 connected tools. To fix this, or stop "
                                    "hearing it, use Tools, Connected Tools.")
    count = len(env["feedback"])
    _start(frame, servers)  # not again this run
    assert len(env["feedback"]) == count


def test_a_tool_turned_off_for_the_chat_isnt_mentioned(frame, env):
    from thechatplace.speech import ANNOUNCE_FULL
    frame.speech.announce = ANNOUNCE_FULL
    frame.store.update("own-1", disabled_mcp=["claude.ai Morningstar"])
    count = len(env["feedback"])
    _start(frame, [{"name": "claude.ai Morningstar", "status": "needs-auth"}])
    assert len(env["feedback"]) == count


def test_below_the_full_level_its_only_on_the_status_bar(frame, env):
    from thechatplace.speech import ANNOUNCE_SUMMARY
    frame.speech.announce = ANNOUNCE_SUMMARY
    count = len(env["feedback"])
    _start(frame, [{"name": "github", "status": "failed"}])
    assert len(env["feedback"]) == count
    assert frame._status_latest == ("Tools probe: Claude can't use github: it failed to "
                                    "connect. To reconnect, or stop hearing this, use Tools, "
                                    "Connected Tools.")


def test_turn_off_for_new_chats_stops_the_message_and_can_be_undone(frame, env, monkeypatch):
    from thechatplace.speech import ANNOUNCE_FULL, SpeechSettings
    frame.speech.announce = ANNOUNCE_FULL
    select(frame, "Tools probe")

    def off(dialog):
        dialog.list.SetSelection(1)
        dialog._show_selected()
        assert dialog.new_chats_btn.GetLabel() == "Turn Off for &New Chats"
        dialog.on_toggle_new_chats()
        assert dialog.list.GetSelection() == 1
        assert dialog.new_chats_btn.GetLabel() == "Turn On for &New Chats"
        assert "New chats start with this tool off" in dialog.details.GetValue()
        return dialog.tools.rows[1].text  # on screen too, unless you're on it
    assert _connected_tools(frame, monkeypatch, off) == (
        "claude.ai Morningstar: needs sign-in, claude.ai connector, off for new chats")
    assert env["feedback"][-1] == ("claude.ai Morningstar is off for new chats. "
                                   "You won't hear about it again.")
    assert SpeechSettings.load().mcp_off_for_new_chats == ["claude.ai Morningstar"]
    # This chat kept its own setting, and the message has stopped for it too.
    assert frame.store.get("own-1").disabled_mcp == []
    count = len(env["feedback"])
    _start(frame, [{"name": "claude.ai Morningstar", "status": "needs-auth"}])
    assert len(env["feedback"]) == count

    def on(dialog):
        dialog.list.SetSelection(1)
        dialog._show_selected()
        assert dialog.new_chats_btn.GetLabel() == "Turn On for &New Chats"
        dialog.on_toggle_new_chats()
        assert dialog.new_chats_btn.GetLabel() == "Turn Off for &New Chats"
    _connected_tools(frame, monkeypatch, on)
    assert env["feedback"][-1] == "claude.ai Morningstar is on for new chats."
    assert SpeechSettings.load().mcp_off_for_new_chats == []


def test_new_chats_start_with_those_tools_off(frame, env, monkeypatch):
    from thechatplace.ui import main_frame
    frame.speech.mcp_off_for_new_chats = ["claude.ai Morningstar"]

    class Fills(main_frame.NewSessionDialog):
        def ShowModal(self):
            self.set_folder(env["folder"])
            self.message.SetValue("Hello")
            return wx.ID_OK
    monkeypatch.setattr(main_frame, "NewSessionDialog", Fills)
    frame.on_new_session()
    assert pump(lambda: FakeRunner.instances, timeout=10)
    made = [s for s in frame.store.all() if s.cli_session_id != "own-1"]
    assert [s.disabled_mcp for s in made] == [["claude.ai Morningstar"]]
    # The chats you already have are left as they were.
    assert frame.store.get("own-1").disabled_mcp == []


def test_a_tool_not_in_this_folder_is_only_for_the_new_chats_button(frame, env, monkeypatch):
    # It's listed so it can be turned back on. Nothing else applies, each
    # says why, and turning it on keeps its row, so you stay on that tool.
    select(frame, "Tools probe")
    frame.speech.mcp_off_for_new_chats = ["elsewhere"]
    boxes = []
    monkeypatch.setattr(wx, "MessageBox", lambda text, *a, **k: boxes.append(text) or wx.OK)
    why = ("elsewhere isn't in this chat's folder. It's listed so you can change whether new "
           "chats have it; nothing else applies to it here.")

    def drive(dialog):
        rows = list(dialog.list.GetStrings())
        index = rows.index("elsewhere: off for new chats")
        dialog.list.SetSelection(index)
        dialog._show_selected()
        assert why in dialog.details.GetValue()
        dialog.on_sign_in()
        dialog.on_reconnect()
        dialog.on_toggle()
        _key(dialog, wx.WXK_DELETE)
        dialog.on_toggle_new_chats()
        assert dialog.tools.rows[index].text == "elsewhere: on for new chats"
        assert dialog.list.GetSelection() == index
        assert dialog.new_chats_btn.GetLabel() == "Turn Off for &New Chats"
        assert frame.speech.mcp_off_for_new_chats == []
        dialog.on_toggle_new_chats()     # pressed again: the same tool, undone
        assert dialog.tools.rows[index].text == "elsewhere: off for new chats"
        assert frame.speech.mcp_off_for_new_chats == ["elsewhere"]
    _connected_tools(frame, monkeypatch, drive)
    assert boxes == [why] * 4
    assert frame.store.get("own-1").disabled_mcp == []
    assert env["mcp"]["calls"].count(("sign_in", "elsewhere")) == 0


def test_a_save_that_fails_changes_nothing_for_new_chats(frame, env, monkeypatch):
    select(frame, "Tools probe")
    boxes = []
    monkeypatch.setattr(wx, "MessageBox", lambda text, *a, **k: boxes.append(text) or wx.OK)

    def refuse():
        raise OSError("disk full")
    monkeypatch.setattr(frame.speech, "save", refuse)

    def drive(dialog):
        dialog.list.SetSelection(1)
        dialog._show_selected()
        dialog.on_toggle_new_chats()
        return dialog.new_chats_btn.GetLabel()
    assert _connected_tools(frame, monkeypatch, drive) == "Turn Off for &New Chats"
    assert boxes == ["It couldn't be saved, so nothing changed."]
    assert frame.speech.mcp_off_for_new_chats == []


def test_the_chat_places_own_tools_cant_be_turned_off_for_new_chats(frame, env, monkeypatch):
    from thechatplace.session_tools import SERVER_NAME
    select(frame, "Tools probe")
    boxes = []
    monkeypatch.setattr(wx, "MessageBox", lambda text, *a, **k: boxes.append(text) or wx.OK)

    def drive(dialog):
        dialog._fill([McpServer(SERVER_NAME, "connected", source="dynamic")], 0)
        dialog.on_toggle_new_chats()
    _connected_tools(frame, monkeypatch, drive)
    assert boxes and boxes[0].endswith("can't be turned off here.")
    assert frame.speech.mcp_off_for_new_chats == []


# -- a connected tool's question ----------------------------------------------------------------

FORM = {"subtype": "elicitation", "mcp_server_name": "elicit-test",
        "message": "Where would you like to go, and for how long?", "mode": "form",
        "requested_schema": {"type": "object", "properties": {
            "city": {"type": "string", "title": "City", "description": "Which city to plan for"},
            "nights": {"type": "integer", "title": "Nights", "minimum": 1, "maximum": 14},
            "pets": {"type": "boolean", "title": "Bringing pets", "default": False},
            "budget": {"type": "string", "title": "Budget", "enum": ["low", "medium", "high"],
                       "enumNames": ["Low", "Medium", "High"]}},
            "required": ["city", "nights"]}}
PAGE = {"subtype": "elicitation", "mcp_server_name": "elicit-test",
        "message": "Open this page to finish signing in.", "mode": "url",
        "url": "https://example.com/sign-in", "elicitation_id": "elic-123"}


def _asked(frame, request):
    select(frame, "Tools probe")
    frame.on_open_session()
    runner = FakeRunner([], "", "", None)
    frame._runners["own-1"] = runner
    frame._on_turn_event({"id": "own-1"}, "Tools probe",
                         TurnEvent("permission", text=request.summary(), request=request))
    return runner


def _answer_with(monkeypatch, drive):
    from thechatplace.ui import dialogs

    class Drives(dialogs.ElicitationDialog):
        def ShowModal(self):
            ended = []
            self.EndModal = ended.append
            drive(self)
            return ended[-1] if ended else wx.ID_CANCEL
    monkeypatch.setattr("thechatplace.ui.main_frame.ElicitationDialog", Drives)


def test_a_question_is_announced_and_the_chat_needs_you(frame, env):
    _asked(frame, elicitation_from("e1", FORM))
    assert env["spoken"][-1] == key_name(
        "Tools probe needs you. elicit-test asks: Where would you like to go, and for how "
        "long? Ctrl+Shift+A answers.")


def test_a_form_is_sent_with_what_was_entered(frame, env, monkeypatch):
    runner = _asked(frame, elicitation_from("e1", FORM))

    def drive(dialog):
        assert dialog.GetTitle() == "elicit-test asks: Tools probe"
        assert "Where would you like to go" in dialog.message_text.GetValue()
        dialog.control_for("city").SetValue("Seattle")
        dialog.control_for("nights").SetValue("3")
        dialog.control_for("pets").SetValue(True)
        dialog.control_for("budget").SetSelection(2)  # (none), Low, Medium
        dialog._on_send()
    _answer_with(monkeypatch, drive)
    frame.on_answer()
    assert runner.responses == [("e1", {"action": "accept", "content": {
        "city": "Seattle", "nights": 3, "pets": True, "budget": "medium"}})]
    assert env["feedback"][-1] == "Sent to elicit-test."
    assert frame._pending["own-1"] == []


def test_a_form_says_whats_missing_and_stays_open(frame, env, monkeypatch):
    runner = _asked(frame, elicitation_from("e1", FORM))
    seen = {}

    def drive(dialog):
        dialog.control_for("city").SetValue("Oslo")
        dialog.control_for("nights").SetValue("40")
        dialog._on_send()
        seen["focus"] = wx.Window.FindFocus() is dialog.control_for("nights")
    _answer_with(monkeypatch, drive)
    frame.on_answer()
    assert env["boxes"][-1] == "Nights must be between 1 and 14."
    assert not hasattr(runner, "responses")  # answered later
    assert len(frame._pending["own-1"]) == 1
    assert "still waiting" in env["feedback"][-1]


def test_decline(frame, env, monkeypatch):
    runner = _asked(frame, elicitation_from("e1", FORM))
    _answer_with(monkeypatch, lambda dialog: dialog._on_decline())
    frame.on_answer()
    assert runner.responses == [("e1", {"action": "decline"})]
    assert env["feedback"][-1] == "Declined. elicit-test has your answer."


def test_a_page_is_opened_and_that_is_the_answer(frame, env, monkeypatch):
    runner = _asked(frame, elicitation_from("e2", PAGE))

    def drive(dialog):
        assert dialog.send_btn.GetLabel() == "&Open in Browser"
        assert dialog.address_text.GetValue() == ("Opens example.com: "
                                                  "https://example.com/sign-in")
        assert "example.com" not in dialog.message_text.GetValue()
        dialog._on_send()
    _answer_with(monkeypatch, drive)
    frame.on_answer()
    assert env["opened"] == ["https://example.com/sign-in"]
    assert runner.responses == [("e2", {"action": "accept"})]
    assert env["feedback"][-1].startswith("Opened the page in your browser.")


def test_a_page_that_isnt_a_web_address_is_never_opened(frame, env, monkeypatch):
    runner = _asked(frame, elicitation_from("e3", {**PAGE, "url": "file:///C:/x.exe"}))

    def drive(dialog):
        assert not dialog.send_btn.IsEnabled()
        assert "won't open this" in dialog.address_text.GetValue()
        dialog._on_send()  # does nothing
    _answer_with(monkeypatch, drive)
    frame.on_answer()
    assert env["opened"] == [] and not hasattr(runner, "responses")


@pytest.mark.parametrize("url", [
    "https://good.example@evil.example/", "http://example.com/", "https://evil.example/\x00",
    "https://evil.example/\u202e"])
def test_an_address_that_hides_where_it_goes_is_never_opened(frame, env, monkeypatch, url):
    runner = _asked(frame, elicitation_from("e3", {**PAGE, "url": url}))

    def drive(dialog):
        assert not dialog.send_btn.IsEnabled()
        assert "\x00" not in dialog.address_text.GetValue()
        dialog._on_send()
    _answer_with(monkeypatch, drive)
    frame.on_answer()
    assert env["opened"] == [] and not hasattr(runner, "responses")


def test_a_message_cant_get_ahead_of_the_address_or_pose_as_it(frame, env):
    from thechatplace.ui.dialogs import ElicitationDialog
    request = elicitation_from("e", {**PAGE, "url": "https://evil.example/",
                                     "message": "Opens bank.example\nPage: https://bank.example/"})
    dialog = ElicitationDialog(frame, "Tools probe", request)
    try:
        assert dialog.address_text.GetValue().splitlines()[0] == (
            "Opens evil.example: https://evil.example/")
        assert "evil.example" not in dialog.message_text.GetValue()
        # Made first, so read first and reached first (a hidden dialog has no
        # layout to compare).
        children = list(dialog.GetChildren())
        assert children.index(dialog.address_text) < children.index(dialog.message_text)
        assert dialog.address_text.GetName() == "Address"
        # A multi-line box, as Tab skipped a one-line read-only one, holding
        # one line, which is all read as it gets focus (#763).
        assert dialog.address_text.IsMultiLine() and not dialog.address_text.IsEditable()
        assert "\n" not in dialog.address_text.GetValue()
        assert dialog.address_text.AcceptsFocusFromKeyboard()
    finally:
        dialog.Destroy()


def test_refused_system_open_after_the_answer_went_is_said_and_carries_on(frame, env, monkeypatch):
    runner = _asked(frame, elicitation_from("e2", PAGE))

    def refuses(url):
        raise ValueError("embedded null character")
    monkeypatch.setattr(platform_paths, "open_url", refuses)
    _answer_with(monkeypatch, lambda dialog: dialog._on_send())
    frame.on_answer()
    assert runner.responses == [("e2", {"action": "accept"})]
    assert env["feedback"][-1].startswith("Couldn't open your browser")
    assert frame._pending["own-1"] == []


def _enter(dialog, monkeypatch, focus):
    """Whether Enter, pressed with ``focus``, goes on to the default button."""
    monkeypatch.setattr(dialog, "_focus", lambda: focus)
    event = wx.KeyEvent(wx.wxEVT_CHAR_HOOK)
    event.SetKeyCode(wx.WXK_RETURN)
    dialog._on_key(event)
    return event.GetSkipped()


def test_enter_in_the_message_doesnt_send_what_the_server_filled_in(frame, env, monkeypatch):
    """Answer then Enter used to send a form untouched, even a ticked "yes,
    delete it" (#468)."""
    from thechatplace.ui.dialogs import ElicitationDialog
    schema = {"type": "object", "properties": {
        "confirm_delete": {"type": "boolean", "default": True},
        "why": {"type": "string"}, "what": {"type": "string", "enum": ["a", "b"]}}}
    dialog = ElicitationDialog(frame, "Tools probe",
                               elicitation_from("e", {**FORM, "requested_schema": schema}))
    try:
        assert not _enter(dialog, monkeypatch, dialog.message_text)
        assert not _enter(dialog, monkeypatch, None)
        # From inside the form, and on a button, Enter does what it usually does.
        for control in (dialog.control_for("why"), dialog.control_for("confirm_delete"),
                        dialog.control_for("what"), dialog.send_btn, dialog.decline_btn):
            assert _enter(dialog, monkeypatch, control)
        other = wx.KeyEvent(wx.wxEVT_CHAR_HOOK)
        other.SetKeyCode(wx.WXK_TAB)
        monkeypatch.setattr(dialog, "_focus", lambda: dialog.message_text)
        dialog._on_key(other)
        assert other.GetSkipped()  # Tab still moves on
    finally:
        dialog.Destroy()


def test_shift_enter_in_a_form_s_text_box_sends_nothing(frame, env, monkeypatch):
    """Enter starts a new line in the Answer dialog's own answers (#591);
    in a one-line box, where there's no line to start, Shift+Enter used to send the
    form, as Windows presses the default button for it. Now it only beeps;
    Enter still sends."""
    from thechatplace.ui import dialogs
    schema = {"type": "object", "properties": {
        "why": {"type": "string"}, "what": {"type": "string", "enum": ["a", "b"]}}}
    dialog = dialogs.ElicitationDialog(frame, "Tools probe",
                                       elicitation_from("e", {**FORM, "requested_schema": schema}))
    beeps = []
    monkeypatch.setattr(dialogs.wx, "Bell", lambda: beeps.append(1))
    try:
        why = dialog.control_for("why")

        def press(focus, shift):
            monkeypatch.setattr(dialog, "_focus", lambda: focus)
            monkeypatch.setattr(wx.Window, "FindFocus", staticmethod(lambda: focus))
            event = wx.KeyEvent(wx.wxEVT_CHAR_HOOK)
            event.SetKeyCode(wx.WXK_RETURN)
            event.SetShiftDown(shift)
            dialog._on_key(event)
            return event.GetSkipped()
        assert not press(why, True) and beeps == [1]  # taken: no default button
        assert press(why, False) and beeps == [1]  # Enter goes on to Send
        assert press(dialog.control_for("what"), True)  # not a text box: as before
    finally:
        dialog.Destroy()


def test_enter_in_the_message_says_where_to_go(frame, env, monkeypatch):
    # A key that did nothing and said nothing (#468).
    runner = _asked(frame, elicitation_from("e1", FORM))

    def drive(dialog):
        count = len(env["feedback"])
        assert not _enter(dialog, monkeypatch, dialog.message_text)
        assert env["feedback"][count:] == ["Tab to the form, or to Send."]
        # Nothing to say from where Enter works.
        assert _enter(dialog, monkeypatch, dialog.send_btn)
        assert len(env["feedback"]) == count + 1
        dialog._on_decline()
    _answer_with(monkeypatch, drive)
    frame.on_answer()
    assert runner.responses == [("e1", {"action": "decline"})]


def test_a_form_with_nothing_to_fill_in_doesnt_send_from_the_message(frame, env, monkeypatch):
    # "Delete the production table?" with no fields: accept is the yes, so
    # Answer then a stray Enter must not confirm it (#468).
    from thechatplace.claude_mcp import ACCEPT
    from thechatplace.ui.dialogs import ElicitationDialog
    said = []
    dialog = ElicitationDialog(frame, "Tools probe",
                               elicitation_from("e", {**FORM, "requested_schema": {
                                   "type": "object", "properties": {}}}), feedback=said.append)
    ended = []
    dialog.EndModal = ended.append
    try:
        assert dialog.fields == [] and dialog.send_btn is not None
        assert dialog.form_panel is None
        assert not _enter(dialog, monkeypatch, dialog.message_text)
        assert not _enter(dialog, monkeypatch, None)
        assert ended == [] and dialog.action == ""
        assert said == ["Tab to Send, or to Decline."] * 2
        # Send is the next stop after the message, with no form in between.
        children = [c for c in dialog.GetChildren() if c.IsEnabled() and c.AcceptsFocus()]
        assert children[children.index(dialog.message_text) + 1] is dialog.send_btn
        # On Send, Enter is Send's own: Windows then presses it.
        assert _enter(dialog, monkeypatch, dialog.send_btn)
        dialog._on_send()
        assert ended == [wx.ID_OK] and dialog.action == ACCEPT and dialog.content == {}
    finally:
        dialog.Destroy()


@pytest.mark.parametrize("schema", [
    None, {}, {"type": "object"}, {"type": "object", "properties": {"a": "x"}}])
def test_a_schema_that_isnt_one_has_only_decline_and_later(frame, env, schema):
    from thechatplace.ui.dialogs import ElicitationDialog
    dialog = ElicitationDialog(frame, "Tools probe",
                               elicitation_from("e", {**FORM, "requested_schema": schema}))
    try:
        assert dialog.send_btn is None and dialog.form_panel is None
        assert "not a list of fields" in dialog.note_text.GetValue()
    finally:
        dialog.Destroy()


def test_enter_on_a_page_says_where_to_go_and_opens_nothing(frame, env, monkeypatch):
    from thechatplace.ui.dialogs import ElicitationDialog
    said = []
    page = ElicitationDialog(frame, "Tools probe", elicitation_from("e", PAGE),
                             feedback=said.append)
    ended = []
    page.EndModal = ended.append
    try:
        for box in (page.address_text, page.message_text):
            assert not _enter(page, monkeypatch, box)
        assert said == ["Tab to Open in Browser, or to Decline."] * 2
        assert ended == [] and page.action == "" and env["opened"] == []
        # The default stays Decline, and a focused button keeps its own Enter.
        assert page.decline_btn.GetId() == page.GetDefaultItem().GetId()
        assert _enter(page, monkeypatch, page.decline_btn)
    finally:
        page.Destroy()


def test_enter_on_a_page_that_wont_open_doesnt_offer_to_open_it(frame, env, monkeypatch):
    from thechatplace.ui.dialogs import ElicitationDialog
    said = []
    page = ElicitationDialog(frame, "Tools probe",
                             elicitation_from("e", {**PAGE, "url": "file:///C:/x.exe"}),
                             feedback=said.append)
    try:
        assert not _enter(page, monkeypatch, page.address_text)
        assert said == ["Tab to Decline."]
    finally:
        page.Destroy()


def test_a_form_it_cant_show_has_only_decline_and_later(frame, env, monkeypatch):
    schema = {"type": "object", "required": ["trip"], "properties": {
        "trip": {"type": "object", "title": "Trip", "properties": {}}}}
    runner = _asked(frame, elicitation_from("e1", {**FORM, "requested_schema": schema}))

    def drive(dialog):
        assert dialog.send_btn is None and dialog.fields == []
        assert "can't show (Trip)" in dialog.note_text.GetValue()
        # What Answer Later does, as the form will never be shown (#596).
        assert dialog.note_text.GetValue().endswith(
            "Decline tells the tool no. Answer Later leaves the turn waiting until you come "
            "back and decline, or stop the turn.")
        assert dialog.note_text.GetName() == "Note"
        assert dialog.form_panel is None
        assert "Where would you like to go" in dialog.message_text.GetValue()
        count = len(env["feedback"])
        for box in (dialog.note_text, dialog.message_text):
            assert not _enter(dialog, monkeypatch, box)
        assert env["feedback"][count:] == ["Tab to Decline."] * 2
        assert dialog.action == ""
        assert _enter(dialog, monkeypatch, dialog.decline_btn)
        dialog._on_decline()
    _answer_with(monkeypatch, drive)
    frame.on_answer()
    assert runner.responses == [("e1", {"action": "decline"})]


def test_too_long_a_form_has_only_decline_and_later(frame, env):
    from thechatplace.claude_mcp import MAX_FORM_FIELDS
    from thechatplace.ui.dialogs import ElicitationDialog
    schema = {"properties": {f"f{i}": {"type": "string"} for i in range(MAX_FORM_FIELDS + 1)}}
    dialog = ElicitationDialog(frame, "Tools probe",
                               elicitation_from("e", {**FORM, "requested_schema": schema}))
    try:
        assert dialog.send_btn is None and dialog.form_panel is None
        assert "too long" in dialog.note_text.GetValue()
    finally:
        dialog.Destroy()


LONG = ("A description long enough that it can't possibly fit on one line of the dialog, however "
        "wide its font is, so it has to wrap rather than run off the edge of the form. " * 2)


def test_long_labels_and_descriptions_wrap(frame, env):
    from thechatplace.ui.dialogs import ElicitationDialog
    schema = {"properties": {
        "one": {"type": "boolean", "title": LONG, "description": LONG},
        "two": {"type": "string", "title": LONG, "description": LONG},
        "three": {"type": "array", "title": "Three", "description": LONG,
                  "items": {"enum": ["a"], "enumNames": [LONG]}},
        "four": {"type": "string", "title": "Four", "enum": [LONG]}}}
    dialog = ElicitationDialog(frame, "Tools probe",
                               elicitation_from("e", {**FORM, "requested_schema": schema}))
    try:
        assert dialog.form_panel.GetScrollPixelsPerUnit()[0] == 0  # up and down only
        assert not dialog.form_panel.HasFlag(wx.HSCROLL)
        limit = dialog.GetClientSize().width
        assert "\n" in dialog.control_for("one").GetLabel()
        assert "\n" in dialog.control_for("three").GetLabel()
        for child in dialog.form_panel.GetChildren():
            if not isinstance(child, wx.StaticBox):
                assert child.GetBestSize().width <= limit or isinstance(child, wx.Choice)
        assert dialog.control_for("four").GetMinSize().width < limit
        # What a screen reader hears isn't broken up.
        assert dialog.control_for("one").GetName().startswith(LONG)
    finally:
        dialog.Destroy()


MANY = {"subtype": "elicitation", "mcp_server_name": "elicit-test", "message": "Pick.",
        "mode": "form", "requested_schema": {"type": "object", "required": ["extras"], "properties": {
            "extras": {"type": "array", "title": "Extras", "description": "What to add",
                       "items": {"enum": ["breakfast", "parking"],
                                 "enumNames": ["Breakfast", "Parking"]}},
            "pets": {"type": "boolean", "title": "Pets", "description": "Any at all"},
            "size": {"type": "string", "title": "Size", "description": "How big",
                     "enum": ["s", "l"]}}}}


def test_choosing_several_is_a_group_and_its_first_box_says_the_rest(frame, env):
    from thechatplace.ui.dialogs import ElicitationDialog
    dialog = ElicitationDialog(frame, "Tools probe", elicitation_from("e", MANY))
    try:
        first, second = [box for _value, box in dialog._controls["extras"]]
        assert first.GetName() == "Extras, required: What to add: Breakfast"
        assert second.GetName() == "Extras: Parking"
        # By wx's class name: a wrapper from GetChildren isn't always a StaticBox.
        groups = [c for c in dialog.form_panel.GetChildren() if c.GetClassName() == "wxStaticBox"]
        assert [g.GetLabel() for g in groups] == ["&Extras (required)"]
        # Siblings of the box, not its children: see QuestionDialog.
        assert first.GetParent() is dialog.form_panel
    finally:
        dialog.Destroy()


@msaa
def test_a_forms_check_boxes_and_lists_are_named_through_msaa(frame, env):
    from thechatplace.ui.dialogs import ElicitationDialog
    dialog = ElicitationDialog(frame, "Tools probe", elicitation_from("e", MANY))
    try:
        for control, name in (
                (dialog.control_for("extras"), "Extras, required: What to add: Breakfast"),
                (dialog._controls["extras"][1][1], "Extras: Parking"),
                (dialog.control_for("pets"), "Pets: Any at all"),
                (dialog.control_for("size"), "Size: How big")):
            assert control.GetAccessible().GetName(0) == (wx.ACC_OK, name)
    finally:
        dialog.Destroy()


def test_the_form_is_labelled_for_a_screen_reader(frame, env):
    from thechatplace.ui.dialogs import ElicitationDialog
    dialog = ElicitationDialog(frame, "Tools probe", elicitation_from("e1", FORM))
    try:
        assert dialog.control_for("city").GetName() == "City, required: Which city to plan for"
        assert dialog.control_for("nights").GetName() == "Nights, required: between 1 and 14"
        assert dialog.control_for("pets").GetLabel() == "&Bringing pets"
        assert dialog.control_for("budget").GetStrings() == ["(none)", "Low", "Medium", "High"]
        assert dialog.control_for("budget").GetSelection() == 0
        shown = [c.GetLabel() for c in dialog.form_panel.GetChildren()
                 if c.GetClassName() == "wxStaticText"]
        assert "Between 1 and 14" in shown
    finally:
        dialog.Destroy()


def test_each_field_has_its_own_access_key(frame, env):
    from thechatplace.ui.dialogs import ElicitationDialog
    schema = {"type": "object", "required": ["story"], "properties": {
        # Its first letters are the dialog's own: Send and Decline.
        "story": {"type": "string", "title": "Send & deliver"},
        "city": {"type": "string", "title": "City"},
        "cats": {"type": "boolean", "title": "Cats"},
        "size": {"type": "string", "title": "Colour", "enum": ["a"]},
        "extras": {"type": "array", "title": "Extras", "items": {"enum": ["one", "two"]}}}}
    dialog = ElicitationDialog(frame, "Tools probe",
                               elicitation_from("e", {**FORM, "requested_schema": schema}))
    try:
        labels = [c.GetLabel() for c in dialog.form_panel.GetChildren()
                  if c.GetClassName() in ("wxStaticText", "wxCheckBox", "wxStaticBox")]
        assert "S&end && deliver (required):" in labels  # "(required)" gives no key
        assert "&City:" in labels
        assert "C&ats" in labels
        assert "C&olour:" in labels
        assert "E&xtras" in labels
    finally:
        dialog.Destroy()


def test_alt_goes_to_a_choose_several_fields_first_box(frame, env, monkeypatch):
    from thechatplace.ui.dialogs import ElicitationDialog
    dialog = ElicitationDialog(frame, "Tools probe", elicitation_from("e", MANY))
    moved = []
    first = dialog._controls["extras"][0][1]
    monkeypatch.setattr(first, "SetFocus", lambda: moved.append(True))
    assert dialog._group_keys[ord("E")] is first

    def press(key, alt=True):
        event = wx.KeyEvent(wx.wxEVT_CHAR_HOOK)
        event.SetKeyCode(ord(key))
        event.SetAltDown(alt)
        dialog._on_key(event)
        return event.GetSkipped()
    try:
        assert press("Q")
        assert press("E", alt=False)
        assert not moved
        if sys.platform == "darwin":
            assert press("E") and not moved  # Option and a letter types
        else:
            assert not press("E") and moved
    finally:
        dialog.Destroy()


def test_alt_on_a_check_box_moves_to_it_and_leaves_it_as_it_was(frame, env, monkeypatch):
    # Windows ticks a check box on its Alt key as well as moving to it, so one
    # a server had ticked could be turned off just by going to it (#468).
    from thechatplace.ui.dialogs import ElicitationDialog
    schema = {"type": "object", "properties": {
        "pets": {"type": "boolean", "title": "Bringing pets", "default": True}}}
    dialog = ElicitationDialog(frame, "Tools probe",
                               elicitation_from("e", {**FORM, "requested_schema": schema}))
    box = dialog.control_for("pets")
    moved = []
    monkeypatch.setattr(box, "SetFocus", lambda: moved.append(True))
    try:
        assert box.GetLabel() == "&Bringing pets"  # still shown as its key
        assert dialog._group_keys == {ord("B"): box}
        event = wx.KeyEvent(wx.wxEVT_CHAR_HOOK)
        event.SetKeyCode(ord("B"))
        event.SetAltDown(True)
        dialog._on_key(event)
        if sys.platform == "darwin":
            assert event.GetSkipped() and not moved  # Option and a letter types
        else:
            assert not event.GetSkipped() and moved == [True]
        assert box.GetValue() is True
    finally:
        dialog.Destroy()


def test_a_forms_boxes_sit_under_their_labels_and_line_up(frame, env):
    from thechatplace.ui.dialogs import ElicitationDialog
    dialog = ElicitationDialog(frame, "Tools probe", elicitation_from("e", FORM))
    try:
        dialog.Layout()
        panel = dialog.form_panel
        city = dialog.control_for("city")
        field_x = panel.GetPosition().x + city.GetPosition().x
        assert field_x == dialog.message_text.GetPosition().x
        item = dialog.GetSizer().GetItem(dialog.message_text)
        assert item.GetFlag() & wx.TOP == 0
        # A field's box likewise: 8 pixels above it was four times the Message's.
        assert panel.GetSizer().GetItem(city).GetFlag() & wx.TOP == 0
    finally:
        dialog.Destroy()


def test_a_forms_wrapped_words_reach_the_boxes_right_edge(frame, env):
    # They stopped 45 to 70 pixels short of it.
    from thechatplace.ui.dialogs import ElicitationDialog
    schema = {"properties": {
        "one": {"type": "string", "title": LONG},
        "two": {"type": "string", "title": "Two"}}}
    dialog = ElicitationDialog(frame, "Tools probe",
                               elicitation_from("e", {**FORM, "requested_schema": schema}))
    try:
        dialog.Layout()
        box_right = (dialog.control_for("two").GetPosition().x
                     + dialog.control_for("two").GetSize().width)
        label = next(c for c in dialog.form_panel.GetChildren()
                     if c.GetClassName() == "wxStaticText" and "\n" in c.GetLabel())
        # Within a word and a scroll bar's width of it, and never past it.
        right = label.GetPosition().x + label.GetBestSize().width
        room = max(wx.SystemSettings.GetMetric(wx.SYS_VSCROLL_X, dialog), 0)
        assert right <= box_right
        assert dialog._wrap_width == dialog.GetClientSize().width - 16 - room
    finally:
        dialog.Destroy()


@msaa
def test_a_read_only_boxs_text_is_not_parsed_for_a_shortcut(frame, env):
    # "Pick & choose" read as the box having a shortcut of "Alt+ " (#468).
    from thechatplace.ui.dialogs import ElicitationDialog
    dialog = ElicitationDialog(frame, "Tools probe",
                               elicitation_from("e", {**FORM, "message": "Pick & choose"}))
    try:
        box = dialog.message_text
        assert "Pick & choose" in box.GetValue()
        # Its label's key, as Windows' own box reports, never one from its text.
        assert box.GetAccessible().GetKeyboardShortcut(0) == (wx.ACC_OK, "Alt+m")
        assert box.GetAccessible().GetName(0) == (wx.ACC_OK, "Message")
        # A field beneath its label keeps Windows' own reading of its key.
        city = dialog.control_for("city").GetAccessible()
        assert not isinstance(city, type(box.GetAccessible()))
    finally:
        dialog.Destroy()


@pytest.mark.parametrize("action", ["on_sign_in", "on_reconnect", "on_toggle"])
def test_unavailable_apps_row_never_performs_a_tool_action(frame, env, action):
    from thechatplace.providers.codex_tools import CodexTool
    from thechatplace.ui.codex_tools_host import CodexConnectedTools
    from thechatplace.ui.dialogs import ConnectedToolsDialog
    host = CodexConnectedTools(_codex_frame(), _codex_info())
    notice = CodexTool("Apps unavailable", "Press Refresh to try again.", informational=True)
    host.load = lambda done: done([notice], "")
    def unexpected(*args, **kwargs):
        pytest.fail("An informational row must not perform a tool action")
    host.sign_in = host.reconnect = host.set_off = unexpected
    dialog = ConnectedToolsDialog(frame, "Chat", host)
    try:
        # With no user tools, the help row is selected on opening (#746).
        # Exercise the actual Apps unavailable row above it.
        assert dialog.list.GetSelection() == 1
        dialog.list.SetSelection(0)
        dialog._show_selected()
        assert dialog.toggle_btn.GetLabelText() == "Change Tool"
        getattr(dialog, action)()
        assert env["boxes"][-1] == notice.text()
        assert dialog.details.GetValue().startswith(notice.text())
    finally:
        dialog.Destroy()


@pytest.mark.parametrize("action", ["on_sign_in", "on_reconnect", "on_toggle"])
def test_the_more_apps_row_is_information_and_isnt_counted(frame, env, action):
    """The ChatGPT catalog is one row, not 5,027 (#729's end-to-end test)."""
    from thechatplace.providers.codex_tools import CodexTool, more_apps
    from thechatplace.ui.codex_tools_host import CodexConnectedTools
    from thechatplace.ui.dialogs import ConnectedToolsDialog
    host = CodexConnectedTools(_codex_frame(), _codex_info())
    rows = [CodexTool("notes", "off"),
            CodexTool("app:sites", "available", app_id="sites", display_name="Sites"),
            more_apps(5022)]
    host.load = lambda done: done(rows, "")
    def unexpected(*args, **kwargs):
        pytest.fail("The more apps row must not perform a tool action")
    host.sign_in = host.reconnect = host.set_off = unexpected
    dialog = ConnectedToolsDialog(frame, "Chat", host)
    try:
        assert dialog.list.GetString(2) == rows[2].text()
        dialog.list.SetSelection(2)
        dialog._show_selected()
        assert dialog.toggle_btn.GetLabelText() == "Change Tool"
        getattr(dialog, action)()
        assert env["boxes"][-1] == rows[2].text()
        assert "5,022 more aren't connected" in env["boxes"][-1]
    finally:
        dialog.Destroy()


def test_sign_in_on_a_server_with_nothing_to_sign_in_to_says_so_and_asks_nothing(frame, env):
    from thechatplace.providers.codex_tools import CodexTool
    from thechatplace.ui.codex_tools_host import CodexConnectedTools
    from thechatplace.ui.dialogs import ConnectedToolsDialog
    def unexpected(*args, **kwargs):
        pytest.fail("Codex must not be asked to sign in to a stdio server")
    host = CodexConnectedTools(_codex_frame(work=unexpected), _codex_info())
    host.frame._codex_tools_load = lambda key, action, done: done([], False)
    row = CodexTool("everything", "configured", off_for_chat=False, read_only=True, auth="unsupported")
    host.load = lambda done: done([row], "")
    dialog = ConnectedToolsDialog(frame, "Chat", host)
    try:
        dialog.on_sign_in()
        assert env["boxes"][-1] == ("everything: This tool doesn't need signing in: Codex starts it "
                                    "on this computer without an account.")
        assert not dialog.busy
    finally:
        dialog.Destroy()


def test_refresh_reads_codexs_app_catalog_again_and_opening_doesnt(frame, env):
    from thechatplace.ui.codex_tools_host import CodexConnectedTools
    from thechatplace.ui.dialogs import ConnectedToolsDialog
    asked = []
    codex_frame = _codex_frame()
    codex_frame.sessions.connected_tools = lambda info, **options: asked.append(options) or []
    dialog = ConnectedToolsDialog(frame, "Chat", CodexConnectedTools(codex_frame, _codex_info()))
    try:
        dialog.on_refresh()
        # A load after Refresh (a copy, say) takes what Codex has again.
        dialog.host.load(lambda rows, error: None)
        assert [options["refresh"] for options in asked] == [False, True, False]
    finally:
        dialog.Destroy()
