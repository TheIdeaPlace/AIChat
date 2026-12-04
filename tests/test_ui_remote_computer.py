"""File, Connect to Computer (#171, prototype): another computer's chats,
read-only, in a window of their own. A fake host stands in for ssh and the
other computer, so nothing here starts a process. These tests construct
windows: run them in the VM or CI only."""
import dataclasses
import json
import threading

import pytest

wx = pytest.importorskip("wx")

import fake_env  # noqa: E402
from fake_env import pump  # noqa: E402
from test_ui_hidden import env, frame  # noqa: F401,E402
from thechatplace import remote_host  # noqa: E402
from thechatplace.remote_client import RemoteError  # noqa: E402
from thechatplace.ui import remote_computer  # noqa: E402
from thechatplace.ui.remote_computer import RemoteComputerDialog  # noqa: E402

SESSIONS = [
    {"id": "a1" * 8, "title": "Plan the garden beds", "provider": "claude",
     "kind": "Claude desktop app", "state": "idle", "readable": True, "archived": False},
    {"id": "c3" * 8, "title": "Sort the holiday photos", "provider": "codex",
     "kind": "The Chat Place", "state": "status unavailable", "readable": False,
     "archived": False},
]
MESSAGES = [
    {"kind": "user", "text": "How deep should the beds be?", "timestamp": "", "assistant": "Claude"},
    {"kind": "tool", "text": "Read garden.md", "timestamp": "", "assistant": "Claude"},
    {"kind": "assistant", "text": "About thirty centimeters.\n\nCarrots like forty.",
     "timestamp": "", "assistant": "Claude", "cut": True},
]


class FakeHost:
    """The client of a made-up computer. ``gate``: hello waits for it.
    ``fail_hello`` / ``fail_read``: raised there."""

    def __init__(self, gate=None, fail_hello=None, fail_read=None, stderr=""):
        self.gate, self.fail_hello, self.fail_read = gate, fail_hello, fail_read
        self.stderr_text = stderr
        self.closed = threading.Event()
        self.reads = []

    def hello(self):
        if self.gate is not None:
            self.gate.wait(10)
        if self.fail_hello is not None:
            raise self.fail_hello
        return {"protocol": 1, "computer": "STUDIO-PC"}

    def list_sessions(self):
        return [dict(s) for s in SESSIONS]

    def read_session(self, session_id, limit=None):
        self.reads.append((session_id, limit))
        if self.fail_read is not None:
            raise self.fail_read
        return {"session": session_id, "title": "Plan the garden beds", "total": 5,
                "omitted": 2, "messages": [dict(m) for m in MESSAGES]}

    def close(self):
        self.closed.set()


@pytest.fixture
def window(app):
    """A dialog on its own, with a fake host and recorders."""
    made = {"hosts": [], "said": [], "interrupting": [], "read": [], "remembered": [],
            "copied": []}

    def build(host=None, **kwargs):
        def connect(name):
            made["hosts"].append((name, host))
            return host
        dialog = RemoteComputerDialog(
            None, kwargs.pop("recent", ["studio-pc", "lab-mac.local"]), connect=connect,
            say=lambda text, window: made["said"].append(text) or made["interrupting"].append(text),
            feedback=lambda text, window: made["said"].append(text),
            read_message=lambda message, window: made["read"].append(message),
            copy=lambda text: made["copied"].append(text) or True,
            remember=made["remembered"].append, **kwargs)
        made["dialog"] = dialog
        return dialog
    made["build"] = build
    yield made
    dialog = made.get("dialog")
    if dialog:
        dialog.Destroy()
    fake_env.delete_destroyed()


def _connect(made, host):
    dialog = made["build"](host)
    focused = []
    dialog.chats.SetFocus = lambda: focused.append("chats")
    dialog.messages.SetFocus = lambda: focused.append("messages")
    dialog.computer.SetFocus = lambda: focused.append("computer")
    dialog.connect()
    return dialog, focused


def test_it_opens_on_the_most_recent_computer_not_connected(window):
    dialog = window["build"](None)
    assert dialog.computer.GetValue() == "studio-pc"
    assert list(dialog.computer.GetStrings()) == ["studio-pc", "lab-mac.local"]
    assert dialog.GetTitle() == "Connect to Computer"
    assert dialog.status.GetValue() == "Not connected."
    assert not dialog.read_btn.IsEnabled()
    assert dialog.GetEscapeId() == wx.ID_CANCEL  # Escape closes it
    assert window["hosts"] == []  # nothing until Connect


def test_controls_are_named_and_in_tab_order(window):
    dialog = window["build"](None)
    # Tab order is creation order; labels come just before what they name.
    order = [c for c in dialog.GetChildren() if not isinstance(c, wx.StaticText)]
    assert order == [dialog.computer, dialog.connect_btn, dialog.chats, dialog.read_btn,
                     dialog.messages, dialog.activity, dialog.status,
                     dialog.FindWindowById(wx.ID_CANCEL)]
    assert [dialog.computer.GetName(), dialog.chats.GetName(), dialog.messages.GetName(),
            dialog.status.GetName()] == ["Computer", "Chats", "Messages", "Status"]
    labels = [c.GetLabel() for c in dialog.GetChildren() if isinstance(c, wx.StaticText)]
    if wx.Platform == "__WXMAC__":
        return  # a Mac has no access keys to compare
    assert labels == ["Com&puter:", "C&hats:", "&Messages:", "&Status:"]
    keys = [lbl.split("&")[1][0].lower() for lbl in
            labels + [dialog.connect_btn.GetLabel(), dialog.read_btn.GetLabel(),
                      dialog.activity.GetLabel(), dialog.FindWindowById(wx.ID_CANCEL).GetLabel()]]
    assert len(keys) == len(set(keys))  # no access key twice


def test_connecting_lists_the_chats_and_moves_to_them(window):
    host = FakeHost()
    dialog, focused = _connect(window, host)
    assert dialog.GetTitle() == "Connect to Computer: studio-pc"
    assert window["said"] == ["Connecting to studio-pc..."]
    assert pump(lambda: dialog.chats.GetCount() == 2)
    assert list(dialog.chats.GetStrings()) == [
        "Plan the garden beds, Claude, Claude desktop app, idle",
        "Sort the holiday photos, Codex, The Chat Place, status unavailable, "
        "can't be read from here yet"]
    assert dialog.chats.GetSelection() == 0
    assert dialog.GetTitle() == "Chats on STUDIO-PC, read-only"
    assert window["said"][-1] == "Connected to STUDIO-PC: 2 chats."
    assert dialog.status.GetValue() == "Connected to STUDIO-PC: 2 chats."
    assert focused[-1] == "chats"
    assert window["remembered"] == ["studio-pc"]
    assert dialog.read_btn.IsEnabled()
    dialog.chats.SetSelection(1)
    dialog._update_buttons()
    assert not dialog.read_btn.IsEnabled()  # a Codex chat can't be read yet


def test_reading_a_chat_fills_its_messages_without_tool_activity(window):
    host = FakeHost()
    dialog, focused = _connect(window, host)
    assert pump(lambda: dialog.connected and dialog.chats.GetCount() == 2)
    dialog.read_selected_chat()
    assert pump(lambda: dialog.messages.GetCount() == 2)
    assert host.reads == [("a1" * 8, remote_computer.READ_LIMIT)]
    assert list(dialog.messages.GetStrings()) == [
        "You: How deep should the beds be?", "Claude: About thirty centimeters."]
    assert dialog.messages.GetSelection() == 1  # the newest
    assert focused[-1] == "messages"
    assert window["said"][-1] == ("Plan the garden beds: 2 messages. Only the newest 3 of its "
                                  "5 were sent.")
    dialog.set_activity(True)
    assert dialog.messages.GetCount() == 3 and dialog.messages.GetSelection() == 2
    dialog.messages.SetSelection(1)
    dialog.set_activity(False)
    assert dialog.messages.GetSelection() == 1  # the tool row's next message
    dialog.read_selected_message()
    message = window["read"][-1]
    assert message.label == "Claude" and "Carrots like forty." in message.whole
    assert "Cut short" in message.whole
    dialog.copy_selected_message()
    assert window["copied"][-1].startswith("Claude:\nAbout thirty centimeters.")


def test_a_chat_that_cant_be_read_says_so_and_asks_nothing(window):
    host = FakeHost()
    dialog, _ = _connect(window, host)
    assert pump(lambda: dialog.connected and dialog.chats.GetCount() == 2)
    dialog.chats.SetSelection(1)
    dialog.read_selected_chat()
    assert "can't be read from another computer yet" in window["said"][-1]
    assert host.reads == []


def test_hosting_off_says_what_to_do_and_closes_the_host(window):
    host = FakeHost(fail_hello=RemoteError("hosting_off", "Hosting is off on this computer."))
    dialog, focused = _connect(window, host)
    assert pump(lambda: dialog.status.GetValue().startswith("Couldn't connect"))
    text = dialog.status.GetValue()
    assert remote_host.SETTING_LABEL in text and "On studio-pc" in text
    assert window["said"][-1] == text
    assert host.closed.wait(5)
    assert not dialog.connected and dialog.chats.GetCount() == 0
    assert focused[-1] == "computer"
    assert window["remembered"] == []


def test_an_unknown_host_key_is_explained_from_what_ssh_said(window):
    host = FakeHost(fail_hello=RemoteError("host_exited", "The host ended."),
                    stderr="Host key verification failed.\r\n")
    dialog, _ = _connect(window, host)
    assert pump(lambda: dialog.status.GetValue().startswith("Couldn't connect"))
    assert "connect once with ssh studio-pc in a terminal" in dialog.status.GetValue()


def test_ssh_that_cant_start_is_a_plain_message(window):
    dialog = window["build"](None)

    def no_ssh(name):
        raise RemoteError("ssh_missing", "OpenSSH's client (ssh) isn't installed.")
    dialog._connect = no_ssh
    dialog.connect()
    assert pump(lambda: dialog.status.GetValue().startswith("Couldn't connect"))
    assert "Install OpenSSH Client" in dialog.status.GetValue()


def test_a_bad_name_is_refused_before_ssh(window):
    dialog = window["build"](None, recent=[])
    dialog.computer.SetValue("-oProxyCommand=calc")
    dialog.connect()
    assert "isn't a computer name" in dialog.status.GetValue()
    dialog.computer.SetValue("")
    dialog.connect()
    assert "Type the name or address" in dialog.status.GetValue()
    assert window["hosts"] == []


def test_losing_the_host_while_reading_says_so(window):
    host = FakeHost(fail_read=RemoteError("host_exited", "The host ended."),
                    stderr="Connection reset by peer")
    dialog, _ = _connect(window, host)
    assert pump(lambda: dialog.connected and dialog.chats.GetCount() == 2)
    dialog.read_selected_chat()
    assert pump(lambda: dialog.status.GetValue().startswith("Lost the connection"))
    assert "Connect again" in dialog.status.GetValue()
    assert host.closed.wait(5) and not dialog.connected
    assert not dialog.read_btn.IsEnabled()


@pytest.mark.parametrize("code, words", [
    ("not_supported", "no history"),
    ("internal_error", "Internal error (KeyError)"),
    ("unknown_session", "Press F5 to list its chats again"),
])
def test_a_refused_read_keeps_the_connection(window, code, words):
    message = {"not_supported": "This session has no history.",
               "internal_error": "Internal error (KeyError)."}.get(code, "No such session.")
    host = FakeHost(fail_read=RemoteError(code, message, answered=True))
    dialog, _ = _connect(window, host)
    assert pump(lambda: dialog.connected and dialog.chats.GetCount() == 2)
    dialog.read_selected_chat()
    assert pump(lambda: words in dialog.status.GetValue())
    assert dialog.connected and not host.closed.is_set()
    assert window["interrupting"] == []


def test_f5_lists_the_chats_again_on_the_same_one(window):
    host = FakeHost()
    dialog, _ = _connect(window, host)
    assert pump(lambda: dialog.connected and dialog.chats.GetCount() == 2)
    dialog.chats.SetSelection(1)
    host.list_sessions = lambda: [dict(SESSIONS[1]), dict(SESSIONS[0], id="d4" * 8),
                                  dict(SESSIONS[0], id="e5" * 8, title="A new chat")]
    event = wx.KeyEvent(wx.wxEVT_CHAR_HOOK)
    event.SetKeyCode(wx.WXK_F5)
    dialog._on_char_hook(event)
    assert pump(lambda: dialog.chats.GetCount() == 3)
    assert dialog.chats.GetSelection() == 0  # still on Sort the holiday photos
    assert window["said"][-1] == "Listed again: 3 chats."
    assert dialog.connected


def test_a_lost_connection_leaves_no_chats_to_arrow_through(window):
    host = FakeHost(fail_read=RemoteError("timeout", "No answer in 30 seconds."))
    dialog, _ = _connect(window, host)
    assert pump(lambda: dialog.connected and dialog.chats.GetCount() == 2)
    dialog.read_selected_chat()
    assert pump(lambda: dialog.status.GetValue().startswith("Lost the connection"))
    assert dialog.chats.GetCount() == 0
    assert dialog.GetTitle() == "Connect to Computer: studio-pc, not connected"
    assert window["interrupting"][-1] == dialog.status.GetValue()


def test_a_computer_connected_to_joins_the_box_at_once(window):
    dialog = window["build"](FakeHost(), recent=["lab-mac.local"])
    dialog.computer.SetValue("studio-pc")
    dialog.connect()
    assert pump(lambda: dialog.connected and dialog.chats.GetCount() == 2)
    assert list(dialog.computer.GetStrings()) == ["studio-pc", "lab-mac.local"]
    assert dialog.computer.GetValue() == "studio-pc"


def test_its_parent_going_closes_the_host_but_a_window_over_it_does_not(window):
    host = FakeHost()
    parent = wx.Frame(None)
    try:
        dialog = RemoteComputerDialog(parent, ["studio-pc"], connect=lambda name: host)
        dialog.connect()
        assert pump(lambda: dialog.connected)
        over = wx.Dialog(dialog, title="Message")
        over.Destroy()
        fake_env.delete_destroyed()
        assert dialog.connected and not host.closed.is_set()
    finally:
        parent.Destroy()  # takes the dialog down without its Destroy
        fake_env.delete_destroyed()
    assert host.closed.wait(5)
    assert dialog.connected and not host.closed.is_set()


def test_closing_the_window_closes_its_host(window):
    host = FakeHost()
    dialog, _ = _connect(window, host)
    assert pump(lambda: dialog.connected)
    dialog.Destroy()
    assert host.closed.wait(5)


def test_closing_while_connecting_closes_the_host_when_it_answers(window):
    gate = threading.Event()
    host = FakeHost(gate=gate)
    dialog, _ = _connect(window, host)
    assert pump(lambda: window["hosts"])  # ssh started, hello waiting
    dialog.Destroy()
    fake_env.delete_destroyed()
    gate.set()
    assert host.closed.wait(5)
    # What came back afterwards went nowhere: nothing said, nothing remembered.
    pump(lambda: False, timeout=0.3)
    assert window["said"] == ["Connecting to studio-pc..."]
    assert window["remembered"] == []


def test_connecting_again_drops_the_first_host(window):
    first, second = FakeHost(), FakeHost()
    dialog, _ = _connect(window, first)
    assert pump(lambda: dialog.connected)
    dialog._connect = lambda name: second
    dialog.computer.SetValue("lab-mac.local")
    dialog.connect()
    assert first.closed.wait(5)
    assert pump(lambda: dialog.connected and dialog.host == "lab-mac.local")
    assert not second.closed.is_set()


def test_enter_reads_the_chat_and_the_message_and_connects_from_the_box(window, monkeypatch):
    host = FakeHost()
    dialog, _ = _connect(window, host)
    assert pump(lambda: dialog.connected and dialog.chats.GetCount() == 2)
    focus = {"on": dialog.chats}
    monkeypatch.setattr(wx.Window, "FindFocus", staticmethod(lambda: focus["on"]))
    event = wx.KeyEvent(wx.wxEVT_CHAR_HOOK)
    event.SetKeyCode(wx.WXK_RETURN)
    dialog._on_char_hook(event)
    assert pump(lambda: dialog.messages.GetCount() == 2)
    focus["on"] = dialog.messages
    dialog._on_char_hook(event)
    assert len(window["read"]) == 1
    copy = wx.KeyEvent(wx.wxEVT_CHAR_HOOK)
    copy.SetKeyCode(ord("C"))
    copy.SetControlDown(True)
    dialog._on_char_hook(copy)
    assert window["copied"]
    focus["on"] = dialog.computer
    dialog._on_char_hook(event)
    assert pump(lambda: len(window["hosts"]) == 2)  # Enter in the box connects again


# -- the main window ----------------------------------------------------------------

def test_file_connect_to_computer_opens_it_and_remembers_the_computer(frame, env, monkeypatch):
    host = FakeHost()
    frame._remote_connect = lambda name: host
    frame.speech.remote_recent_computers = ["lab-mac.local"]
    seen = {}

    def show(dialog):
        seen["recent"] = list(dialog.computer.GetStrings())
        dialog.computer.SetValue("studio-pc")
        dialog.connect()
        assert pump(lambda: dialog.chats.GetCount() == 2)
        seen["said"] = list(env["spoken"])
        return wx.ID_CANCEL
    monkeypatch.setattr(RemoteComputerDialog, "ShowModal", show)
    handlers = frame._command_handlers()
    handlers["connect_to_computer"](None)
    assert seen["recent"] == ["lab-mac.local"]
    assert "Connected to STUDIO-PC: 2 chats." in seen["said"]
    assert host.closed.wait(5)  # closed with the window
    assert frame.speech.remote_recent_computers == ["studio-pc", "lab-mac.local"]
    saved = json.loads((env["tmp"] / "speech.json").read_text(encoding="utf-8"))
    assert saved["remote_recent_computers"] == ["studio-pc", "lab-mac.local"]


def test_tests_never_reach_real_ssh(frame, monkeypatch):
    statuses = []

    def show(dialog):
        dialog.computer.SetValue("studio-pc")
        dialog.connect()
        assert pump(lambda: dialog.status.GetValue().startswith("Couldn't connect"))
        statuses.append(dialog.status.GetValue())
        return wx.ID_CANCEL
    monkeypatch.setattr(RemoteComputerDialog, "ShowModal", show)
    frame.on_connect_to_computer()
    assert "OpenSSH" in statuses[0]


# -- Settings ---------------------------------------------------------------------

def test_settings_hosting_check_box_is_off_until_checked(frame, monkeypatch):
    from thechatplace.speech import default_options
    from thechatplace.ui.dialogs import HOSTING_SETTING_TEXT, SettingsDialog
    assert frame.speech.remote_hosting_enabled is False
    dialog = SettingsDialog(frame, frame.speech, default_options())
    try:
        box = dialog.remote_hosting
        assert box.GetValue() is False
        assert box.GetLabel().replace("\n", " ") == HOSTING_SETTING_TEXT
        assert "&" not in box.GetLabel()
        assert "SSH key you've added can then read all of its chats" in HOSTING_SETTING_TEXT
        assert dialog.get_settings().remote_hosting_enabled is False
        box.SetValue(True)
        assert dialog.get_settings().remote_hosting_enabled is True
    finally:
        dialog.Destroy()
    dialog = SettingsDialog(frame, dataclasses.replace(frame.speech, remote_hosting_enabled=True),
                            default_options())
    try:
        assert dialog.remote_hosting.GetValue() is True
    finally:
        dialog.Destroy()


# -- the smoke test ---------------------------------------------------------------

def test_smoke_test_reports_the_host(tmp_path, monkeypatch):
    from test_remote_host import REPO, _synthetic_computer
    from thechatplace import app as app_module
    # The host the smoke test starts reads made-up folders, never this
    # computer's own settings, and finds the source from any folder.
    for name, value in _synthetic_computer(tmp_path / "computer")["env"].items():
        monkeypatch.setenv(name, value)
    monkeypatch.setenv("PYTHONPATH", str(REPO))
    out = tmp_path / "smoke.json"
    app_module.smoke_test(str(out))
    report = json.loads(out.read_text(encoding="utf-8"))
    assert report["remote_host"]["in_process"] == "hello"
    assert report["remote_host"]["child"] in ("hello", "hosting_off")
    assert not [p for p in report["problems"] if p.startswith("remote host")]
