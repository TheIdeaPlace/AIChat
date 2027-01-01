"""Every Chat menu command against Muse Code chats (dev-notes/muse-code-chat-menu.md).

Each command runs against four Muse cases: a chat started here that is idle,
one with a running turn, one waiting for an answer, and a chat started in
Muse Code itself. The invariants hold for every pair: nothing raises, no
Claude turn starts, a chat started elsewhere never reaches Muse's execution
host, and nothing said about a Muse chat names Claude or Codex as if it were
that chat's provider. EXPECTED then pins what each command does, so a change
in behaviour, or a new Chat menu command without an expectation, fails here.

Synthetic content only; no Muse, Claude or Codex process is started.
"""
import base64
import os
import dataclasses
from types import SimpleNamespace

import pytest

wx = pytest.importorskip("wx")
import fake_env
from test_muse_execution import NATIVE_ID, Execution, approval
from test_muse_history_ui import _MuseHistoryConnection, _muse_wire_session

from thechatplace import commands

FOREIGN_ID = "muse-foreign-1"
CASES = ("idle", "running", "waiting", "foreign")


def chat_menu_ids():
    chat = next(menu for menu in commands.MENU_BAR if menu.label == "&Chat")
    return [item.id for item in commands.walk(chat.items) if isinstance(item, commands.Command)]


class World:
    """The window, its fakes, and what each command did."""

    def __init__(self, frame, execution, owned, foreign):
        self.frame, self.execution = frame, execution
        self.owned, self.foreign = owned, foreign
        self.said, self.dialogs, self.claude_turns = [], [], []

    def reset(self):
        self.said.clear()
        self.dialogs.clear()
        self.claude_turns.clear()
        self.execution.messages.clear()


@pytest.fixture
def world(tmp_path, monkeypatch, app):
    from thechatplace.own_store import OwnSession, OwnSessionStore
    from thechatplace.providers.claude import ClaudeConversations
    from thechatplace.providers.muse import MuseProvider, session_from_muse
    from thechatplace.session_controller import SessionController
    from thechatplace.ui.main_frame import MainFrame

    fake_env.install(tmp_path, monkeypatch.setattr)
    # Claude installed, whatever this computer has: Send Reply to Another Chat
    # offers a new Claude chat only then, and CI's machines have no Claude.
    from thechatplace import platform_paths
    monkeypatch.setattr(platform_paths, "find_claude",
                        lambda *a, **k: platform_paths.ClaudeLookup(str(tmp_path / "claude.exe")))
    frame = MainFrame(store=OwnSessionStore(tmp_path / "own.json"), check_updates_at_start=False)
    frame._list_timer.Stop()
    execution = Execution()
    # A chat started here reads its history through the execution host.
    answer_read = execution.request
    def request(method, params, *, limit=None):
        result = answer_read(method, params)
        if method == "session/read" and not params.get("excludeItems"):
            result["history"] = {"mode": "inline", "snapshot": None, "items": [
                {"kind": "userMessage", "itemId": "u", "revision": 1, "status": "completed",
                 "text": "Synthetic question."},
                {"kind": "agentMessage", "itemId": "a", "revision": 1, "status": "completed",
                 "text": "Synthetic reply."}]}
        return result
    execution.request = request
    provider = MuseProvider(connection=_MuseHistoryConnection(), execution=execution)
    provider.set_owned_persistence(lambda record: frame.store.update(
        record.cli_session_id, provider="muse", provider_options=dict(record.provider_options)))
    frame.sessions = SessionController([ClaudeConversations(), provider])
    record = OwnSession(NATIVE_ID, "Muse chat here", str(tmp_path), provider="muse", started=True)
    frame.store.add(record)
    owned = record.to_info()
    foreign = session_from_muse(_muse_wire_session(FOREIGN_ID))
    snapshot = dataclasses.replace(frame._snapshot, sessions=[owned, foreign])
    frame._apply_snapshot(snapshot, [], {}, False)
    w = World(frame, execution, owned, foreign)

    # What is said, and which dialogs open (each closes itself unanswered).
    monkeypatch.setattr(frame, "_feedback", lambda text, *a, **k: w.said.append(str(text)))
    monkeypatch.setattr(frame, "_say", lambda text, *a, **k: w.said.append(str(text)))
    def modal(self, *a, **k):
        w.dialogs.append(type(self).__name__)
        return wx.ID_CANCEL
    for cls in (wx.Dialog, wx.MessageDialog, wx.SingleChoiceDialog, wx.TextEntryDialog,
                wx.FileDialog, wx.DirDialog):
        monkeypatch.setattr(cls, "ShowModal", modal)
    def box(message, *a, **k):
        w.dialogs.append("MessageBox")
        w.said.append(str(message))
        return wx.CANCEL
    monkeypatch.setattr(wx, "MessageBox", box)
    # A Claude turn starting for a Muse chat is the worst wrong route.
    monkeypatch.setattr(frame, "_start_turn", lambda *a, **k: w.claude_turns.append(a))
    # Background work runs at once; monitoring is tested in test_muse_ui.
    monkeypatch.setattr(frame._pool, "submit", lambda fn, *a, **k: fn(*a, **k))
    monkeypatch.setattr(frame._image_pool, "submit", lambda fn, *a, **k: fn(*a, **k))
    for pool in (frame._muse_pool, frame._muse_stop_pool):
        monkeypatch.setattr(pool, "submit", lambda fn, *a, **k: fn(*a, **k))
    monkeypatch.setattr(wx, "CallAfter", lambda fn, *a, **k: fn(*a, **k))
    monkeypatch.setattr(frame, "_poll_muse_owned", lambda record, started=False: None)
    yield w
    frame.stop_timers()
    frame._pool.shutdown(wait=True)
    wx.GetApp().ProcessPendingEvents()
    frame.Destroy()
    wx.GetApp().ProcessPendingEvents()


def put_in_case(w, case):
    """Select and open the chat for ``case``, with Muse's state to match."""
    frame, execution = w.frame, w.execution
    info = w.foreign if case == "foreign" else w.owned
    execution.session.update(status="idle", activeTurnId=None)
    execution.approvals = []
    frame._muse_runtime.clear()
    frame._muse_approvals.clear()
    if case in ("running", "waiting"):
        turn = "019a84c2-a1f0-7e3b-9c1e-000000000001"
        execution.session.update(status="running" if case == "running" else "needsInput",
                                 activeTurnId=turn)
        record = frame.store.get(NATIVE_ID, provider="muse")
        record.provider_options["muse_command"] = {"command_id": turn, "turn_id": turn, "state": "running"}
        frame.sessions.capabilities(info)  # provider already registered
        pending = ()
        if case == "waiting":
            execution.approvals = [approval()]
            from thechatplace.providers.muse import approvals_from_muse
            pending = approvals_from_muse({"approvals": [approval()], "userInputs": []}, NATIVE_ID)
            for request in pending:
                frame._muse_approvals[(NATIVE_ID, request.request_id)] = request
        frame._muse_runtime[NATIVE_ID] = {"state": case, "pending": pending, "notice": ""}
    frame.open_session(info)
    assert fake_env.pump(lambda: frame._chat_loaded and not frame._reader_busy)
    frame._selected_session = lambda: info
    w.reset()
    return info


def run(w, command_id, case, text=""):
    info = put_in_case(w, case)
    w.frame.reply_text.SetValue(text)
    error = None
    try:
        w.frame._command_handlers()[command_id](wx.CommandEvent())
    except Exception as exc:  # recorded, then asserted on
        error = exc
    foreign_calls = [m for m, p in w.execution.messages if p.get("sessionId") == FOREIGN_ID]
    return {"error": error, "said": list(w.said), "dialogs": list(w.dialogs),
            "claude_turns": len(w.claude_turns), "execution": [m for m, _ in w.execution.messages],
            "foreign_calls": foreign_calls, "info": info}


#: The refusal a capability check gives a Muse chat.
NOT_YET = "isn't available for Muse Code chats yet"


def said(text):
    return ("said", text)


def dialog(name):
    return ("dialog", name)


def sent(method):
    return ("exec", method)


def not_said(text, reason):
    """Known wrong (dev-notes/muse-code-chat-menu.md step 2): ``text`` is said
    now and must not be. Run as a strict xfail, so a fix makes it fail until
    the expectation is updated to the new behaviour."""
    return ("not_said", text, reason)


def every(outcome):
    return {case: outcome for case in CASES}


#: What a chat started in Muse Code itself is told: true for every command,
#: where "not available yet" would suggest it might be one day.
READ_ONLY = "was started in Muse Code, so it's read-only here. Do that in Muse Code."


def owned(outcome, foreign=None):
    """``outcome`` for the three chats started here, the read-only refusal
    (or ``foreign``) for the chat started in Muse Code."""
    return {"idle": outcome, "running": outcome, "waiting": outcome,
            "foreign": foreign or said(READ_ONLY)}


#: What each Chat menu command does for each Muse case. Change it only with
#: the behaviour (dev-notes/muse-code-chat-menu.md).
EXPECTED = {
    "answer": {**every(said("No session is waiting for an answer.")),
               "waiting": dialog("MuseApprovalDialog"),
               # A read-only chat says where to reply instead (#814).
               "foreign": said("No request is waiting here. This is a Muse Code chat")},
    "ask_aside": owned(dialog("AskAsideDialog")),
    "stop_running_turn": {
        "idle": said("Nothing is running in Muse chat here."),
        "running": sent("turn/cancel"), "waiting": sent("turn/cancel"),
        # As for a Codex or Copilot chat started elsewhere.
        "foreign": said("was started outside The Chat Place, so it can't be stopped here.")},
    "stop_background_task": owned(said("No background work is running in Muse chat here.")),
    "turn_status": {
        "idle": said("Muse chat here: Ready."),
        "running": said("Muse chat here: Muse Code is working."),
        "waiting": said("Muse chat here: Muse Code is waiting for you."),
        "foreign": said("was started outside The Chat Place, so it can't be followed here.")},
    "insert_command": owned(dialog("CommandPickerDialog")),
    "attach_files": owned(dialog("FileDialog")),
    "prompts": every(dialog("PromptsDialog")),
    "send_and_save_prompt": owned(said("Type a message first."),
                                  said("read-only here. Reply in Muse Code.")),
    # Steer goes into a running turn; waiting for you, answer first.
    "steer": {**owned(said("Type a message first.")),
              "waiting": said("answer it first")},
    "send_reply_to_another_chat": every(dialog("RelayDialog")),
    "retry_from_here": owned(said("Choose one of your own messages")),
    # The reply is selected when a chat opens, so Branch asks before copying.
    "branch_from_here": owned(said("Branch here?")),
    "change_model": owned(dialog("SingleChoiceDialog")),
    "change_effort": owned(dialog("SingleChoiceDialog")),
    "change_permission_mode": owned(dialog("SingleChoiceDialog")),
    "chat_permissions": owned(dialog("ChatPermissionsDialog"),
                              said("was started in Muse Code, so it's read-only here. "
                                   "Muse Code decides what it may do.")),
    # Muse Code 1.4.20 has no agent, instructions or output style, and refuses
    # extra folders (dev-notes/muse-code-chat-menu.md): say that, not "yet".
    "chat_options": owned(said("Muse Code doesn't offer chat options yet: it has no agent, "
                               "instructions or output style for its chats, and doesn't accept "
                               "more folders.")),
    # Continue on API Credits is Claude's (#658). Muse Code would bill a
    # stored key ahead of the sign-in, so it isn't said it can't (#701).
    "continue_on_api_credits": every(said("Continue on API Credits is for Claude chats")),
    # Its way back (#707) is for a Claude chat charged to your key.
    "continue_on_subscription": every(said("isn't on API credits, so there's nothing to change")),
    # Topics (#780) are for Claude chats started here. A Muse Code chat has the
    # one, as a Codex chat does.
    "new_topic": every(said("Topics are only for Claude chats")),
    "reply_in_topic": every(said("Topics are only for Claude chats")),
    "delete_topic": every(said("Topics are only for Claude chats")),
    "next_topic": every(said("This chat has only one topic.")),
    "previous_topic": every(said("This chat has only one topic.")),
    "go_to_topic": every(said("This chat has only one topic.")),
    "rename_topic": every(said("This chat has only one topic.")),
    "export_topic": every(said("This chat has only one topic.")),
}

#: The same commands with text in the reply box, where it changes the outcome.
EXPECTED_WITH_TEXT = {
    ("steer", "idle"): sent("turn/start"),
    ("steer", "running"): sent("turn/steer"),
    ("steer", "waiting"): said("answer it first"),
}

PAIRS = [(command_id, case) for command_id in chat_menu_ids() for case in CASES]


def check(result, expected):
    kind = expected[0]
    if kind == "said":
        assert any(expected[1] in text for text in result["said"]), result["said"]
    elif kind == "dialog":
        assert expected[1] in result["dialogs"], result["dialogs"]
    elif kind == "exec":
        assert expected[1] in result["execution"], result["execution"]
    else:
        assert not any(expected[1] in text for text in result["said"]), result["said"]


def known_wrong(expected):
    return [pytest.mark.xfail(strict=True, reason=expected[2])] if expected[0] == "not_said" else []


def test_every_chat_menu_command_has_a_muse_expectation():
    """A new Chat menu command needs a row here, as a new dialog needs a probe surface."""
    assert set(EXPECTED) == set(chat_menu_ids())
    assert all(set(row) == set(CASES) for row in EXPECTED.values())


@pytest.mark.parametrize("command_id,case", PAIRS)
def test_no_command_misroutes_a_muse_chat(world, command_id, case):
    result = run(world, command_id, case)
    assert result["error"] is None
    assert result["claude_turns"] == 0
    assert result["foreign_calls"] == []
    if case == "foreign":
        assert result["execution"] == []  # a chat started elsewhere never reaches execution


@pytest.mark.parametrize("command_id,case", [
    pytest.param(command_id, case, marks=known_wrong(EXPECTED[command_id][case]))
    for command_id, case in PAIRS])
def test_chat_menu_command_does_what_is_expected(world, command_id, case):
    check(run(world, command_id, case), EXPECTED[command_id][case])


@pytest.mark.parametrize("command_id,case", [
    pytest.param(command_id, case, marks=known_wrong(expected))
    for (command_id, case), expected in EXPECTED_WITH_TEXT.items()])
def test_chat_menu_command_with_text_typed(world, command_id, case):
    check(run(world, command_id, case, text="Synthetic follow-up"),
          EXPECTED_WITH_TEXT[(command_id, case)])


def test_steer_clears_the_reply_box_once_muse_takes_it(world):
    run(world, "steer", "running", text="Synthetic change of plan")
    assert world.frame.reply_text.GetValue() == ""
    assert "turn/steer" in [m for m, _ in world.execution.messages]


def test_a_refused_steer_puts_the_text_back_with_why(world):
    from thechatplace.providers.muse_connection import MuseRequestError
    world.execution.error = ("turn/steer", MuseRequestError(-32030))
    result = run(world, "steer", "running", text="Synthetic change of plan")
    assert world.frame.reply_text.GetValue() == "Synthetic change of plan"
    assert any("already ended" in text and "back in the reply box" in text for text in result["said"])


def test_change_model_switches_to_the_chosen_muse_model(world, monkeypatch):
    put_in_case(world, "idle")
    chooser = []
    def choose(title, prompt, choices, selection=None, list_name=""):
        chooser.append((title, prompt, list(choices), selection))
        return 0  # the first model, not this chat's
    monkeypatch.setattr(world.frame, "_choose", choose)
    world.frame._command_handlers()["change_model"](wx.CommandEvent())
    title, prompt, choices, selection = chooser[0]
    assert title == "Change Model" and prompt == "Model for Muse chat here:"
    assert choices == ["synthetic-model-a", "synthetic-model-b (now)"] and selection == 1
    assert world.execution.session["modelId"] == "synthetic-model-a"
    assert any("now uses synthetic-model-a" in text for text in world.said), world.said


def test_change_effort_sets_the_chosen_muse_tier(world, monkeypatch):
    put_in_case(world, "idle")
    chooser = []
    def choose(title, prompt, choices, selection=None, list_name=""):
        chooser.append((title, prompt, list(choices), selection))
        return 0
    monkeypatch.setattr(world.frame, "_choose", choose)
    world.frame._command_handlers()["change_effort"](wx.CommandEvent())
    title, prompt, choices, selection = chooser[0]
    assert title == "Change Effort" and prompt == "Effort for Muse chat here:"
    assert choices == ["low", "medium", "high", "maximum (now)"] and selection == 3
    assert any("effort is now low" in text for text in world.said), world.said


def test_insert_skill_puts_it_before_your_draft(world, monkeypatch):
    from thechatplace.ui import dialogs
    put_in_case(world, "idle")
    world.frame.reply_text.SetValue("Outline it briefly.")
    shown = []
    def pick(self):
        shown.append([row["name"] for row in self._all])
        self.chosen = next(row for row in self._all if row["name"] == "acme:deploy")
        return wx.ID_OK
    monkeypatch.setattr(dialogs.CommandPickerDialog, "ShowModal", pick)
    world.frame._command_handlers()["insert_command"](wx.CommandEvent())
    # Its chat control first, as Codex's are (#701), then its skills.
    assert shown == [["compact", "synthetic-plan", "acme:deploy"]]
    assert world.frame.reply_text.GetValue() == "/acme:deploy Outline it briefly."


def test_insert_compact_puts_it_on_a_line_of_its_own(world, monkeypatch):
    from thechatplace.ui import dialogs
    put_in_case(world, "idle")
    world.frame.reply_text.SetValue("Then summarise.")
    def pick(self):
        self.chosen = next(row for row in self._all if row["name"] == "compact")
        return wx.ID_OK
    monkeypatch.setattr(dialogs.CommandPickerDialog, "ShowModal", pick)
    world.frame._command_handlers()["insert_command"](wx.CommandEvent())
    assert world.frame.reply_text.GetValue() == "/compact\nThen summarise."


def test_a_side_chat_ask_aside_made_is_hidden_here(world):
    """Muse keeps each side chat as an ordinary chat; the window hides it."""
    put_in_case(world, "idle")
    world.frame._hide_muse_aside("019a84c2-a1f0-7e3b-9c1e-0000000000aa")
    assert "muse:019a84c2-a1f0-7e3b-9c1e-0000000000aa" in world.frame.hidden


def test_attached_files_go_with_the_next_muse_message(world, tmp_path, monkeypatch):
    from test_muse_input import png
    from thechatplace.providers.muse_input import MuseInput
    put_in_case(world, "idle")
    picture = png(tmp_path / "synthetic.png")
    monkeypatch.setattr(wx.FileDialog, "ShowModal", lambda self: wx.ID_OK)
    monkeypatch.setattr(wx.FileDialog, "GetPaths", lambda self: [str(picture)])
    world.frame._command_handlers()["attach_files"](wx.CommandEvent())
    sent = []
    real = world.frame.sessions.owned_action
    def spy(action, record, *args, **kwargs):
        if action == "send":
            sent.append(args[0])
        return real(action, record, *args, **kwargs)
    monkeypatch.setattr(world.frame.sessions, "owned_action", spy)
    world.frame.reply_text.SetValue("What is this?")
    world.frame.on_send()
    assert isinstance(sent[0], MuseInput) and len(sent[0].images) == 1
    assert "Attached image: synthetic.png" in str(sent[0])
    assert not world.frame._attachments.get(world.frame._attachment_key(world.owned))


def _choose_mode(world, monkeypatch, profile_label, answer=wx.YES):
    put_in_case(world, "idle")
    asked = []
    def choose(title, prompt, choices, selection=None, list_name=""):
        asked.append(("choose", title, prompt, list(choices), selection))
        return [c.replace(" (now)", "") for c in choices].index(profile_label)
    def box(message, caption="", style=0, *a, **k):
        asked.append(("box", caption, message, style))
        return answer
    monkeypatch.setattr(world.frame, "_choose", choose)
    monkeypatch.setattr(wx, "MessageBox", box)
    world.frame._command_handlers()["change_permission_mode"](wx.CommandEvent())
    return asked


def test_change_mode_offers_muses_profiles_and_switches(world, monkeypatch):
    asked = _choose_mode(world, monkeypatch, "Read only")
    _kind, title, prompt, choices, selection = asked[0]
    assert title == "Change Permission Mode" and prompt == "Permission mode for Muse chat here:"
    assert choices == ["Read only", "Ask me (now)", "Auto-review", "Unrestricted"] and selection == 1
    assert len(asked) == 1  # no warning for a profile you still review
    assert world.execution.session["permissionState"]["profileId"] == ":read-only"
    assert any("Read only" in text for text in world.said), world.said


@pytest.mark.parametrize("label,profile,warns", [
    ("Auto-review", ":auto-review", "an AI reviewer"),
    ("Unrestricted", ":unrestricted", "nothing asks you"),
])
def test_a_mode_without_your_review_warns_first_and_no_keeps_it(world, monkeypatch, label, profile, warns):
    asked = _choose_mode(world, monkeypatch, label, answer=wx.NO)
    kind, caption, message, style = asked[1]
    assert kind == "box" and warns in message and style & wx.NO_DEFAULT
    assert world.execution.session["permissionState"]["profileId"] == ":ask-me"
    asked = _choose_mode(world, monkeypatch, label, answer=wx.YES)
    assert world.execution.session["permissionState"]["profileId"] == profile


REACH = ("can use anything your account can, including the sign-ins and passwords your "
         "computer has saved")


def test_the_unrestricted_warning_says_what_its_commands_can_reach():
    """Checked by hand on Windows (2026-12-10): an Unrestricted chat's commands
    run outside Muse Code's sandbox and reach every sign-in your Credential
    Manager holds. The warning says what they can reach, in words true on every
    platform: not "run as you", which is only a difference on Windows, where
    sandboxed commands run as a separate account."""
    from thechatplace.ui_text import MUSE_MODE_WARNINGS
    warning = MUSE_MODE_WARNINGS[":unrestricted"].format(title="the new chat")
    assert "They " + REACH + "." in warning
    assert "run as you" not in warning
    assert "Windows" not in warning and "Credential Manager" not in warning
    assert warning.endswith("Use Unrestricted?")


def test_chat_permissions_says_what_an_unrestricted_chat_can_reach(world):
    """The screen that explains a chat's permissions says what the warning said."""
    from thechatplace.ui.permission_hosts import MusePermissions
    put_in_case(world, "idle")
    world.frame.store.update(world.owned.cli_session_id, provider="muse",
                             provider_options={"muse_profile": ":unrestricted"})
    record = world.frame.store.get(world.owned.cli_session_id, provider="muse")
    host = MusePermissions(world.frame, world.owned, record)
    assert host.mode_text() == "Muse Code: Unrestricted"
    assert REACH in host.note()


def test_new_session_says_what_an_unrestricted_chat_can_reach():
    from thechatplace.ui.dialogs import muse_note
    assert REACH in muse_note()


@pytest.mark.parametrize("path", ["README.md", "thechatplace/assets/user-guide.md"])
def test_the_guide_says_what_an_unrestricted_chat_can_reach(path):
    """The same words as the warning, so the guide can't drift from it."""
    from pathlib import Path
    text = (Path(__file__).resolve().parents[1] / path).read_text(encoding="utf-8")
    assert REACH in " ".join(text.split())


def test_chat_permissions_names_the_chats_profile_and_can_change_it(world):
    from thechatplace.ui.permission_hosts import MusePermissions
    put_in_case(world, "idle")
    record = world.frame.store.get(world.owned.cli_session_id, provider="muse")
    host = MusePermissions(world.frame, world.owned, record)
    assert host.mode_text() == "Muse Code: Ask me"
    assert host.can_change_mode()[0] is True


@pytest.mark.parametrize("answer,expected", [(wx.NO, False), (wx.YES, True)])
def test_confirm_muse_mode_says_the_chat_keeps_its_profile_on_no(world, monkeypatch, answer, expected):
    put_in_case(world, "idle")
    shown = []
    def box(message, caption="", style=0, *a, **k):
        shown.append((message, caption, style))
        return answer
    monkeypatch.setattr(wx, "MessageBox", box)
    assert world.frame._confirm_muse_mode("Muse chat here", ":unrestricted", "Ask me") is expected
    message, caption, style = shown[0]
    assert caption == "Change Permission Mode" and style & wx.NO_DEFAULT
    assert ("Muse chat here keeps Ask me." in world.said) is (not expected)
    assert world.frame._confirm_muse_mode("Muse chat here", ":read-only", "Ask me") is True
    assert len(shown) == 1  # a profile you still review asks nothing


def test_retry_from_here_opens_the_copy_with_your_message_to_change(world, monkeypatch):
    from thechatplace.transcript import USER
    from thechatplace.ui import dialogs
    put_in_case(world, "idle")
    message = next(m for m in world.frame._chat_messages if m.kind == USER)
    monkeypatch.setattr(world.frame, "_selected_message", lambda: message)
    made = []
    real = world.frame.sessions.owned_action
    def spy(action, record, *args, **kwargs):
        if action == "retry":
            made.append(args)
            from thechatplace.own_store import OwnSession
            return OwnSession("019a84c2-a1f0-7e3b-9c1e-0000000000f0", args[1], record.cwd,
                              provider="muse", started=True)
        return real(action, record, *args, **kwargs)
    monkeypatch.setattr(world.frame.sessions, "owned_action", spy)
    monkeypatch.setattr(dialogs.RewindDialog, "ShowModal", lambda self: wx.ID_OK)
    world.frame._command_handlers()["retry_from_here"](wx.CommandEvent())
    assert made == [(message.key, "Muse chat here (retry)")]
    copy_ = world.frame.store.get("019a84c2-a1f0-7e3b-9c1e-0000000000f0", provider="muse")
    assert copy_ is not None and copy_.forked_from == "Muse chat here"
    assert world.frame._codex_drafts[copy_.to_info().key] == message.text
    assert any("The original chat is kept" in text for text in world.said), world.said


@pytest.mark.parametrize("kind,retry,branch", [("user", True, True), ("assistant", False, True)])
def test_the_messages_menu_offers_retry_and_branch_for_a_muse_chat(world, kind, retry, branch):
    from thechatplace.transcript import ASSISTANT, USER
    put_in_case(world, "idle")
    wanted = USER if kind == "user" else ASSISTANT
    message = next(m for m in world.frame._chat_messages if m.kind == wanted)
    world.frame._selected_message = lambda: message
    menu = world.frame._message_menu()
    try:
        labels = {item.GetItemLabelText(): item.IsEnabled() for item in menu.GetMenuItems()}
    finally:
        menu.Destroy()
    assert labels.get("Retry from Here...") is retry
    assert labels.get("Branch from Here") is branch


@pytest.mark.parametrize("answer", [wx.YES, wx.NO])
def test_branch_from_here_asks_then_opens_the_copy(world, monkeypatch, answer):
    from thechatplace.own_store import OwnSession
    from thechatplace.transcript import ASSISTANT
    put_in_case(world, "idle")
    message = next(m for m in world.frame._chat_messages if m.kind == ASSISTANT)
    monkeypatch.setattr(world.frame, "_selected_message", lambda: message)
    asked, made = [], []
    def box(text, caption="", style=0, *a, **k):
        asked.append((text, caption, style))
        return answer
    monkeypatch.setattr(wx, "MessageBox", box)
    real = world.frame.sessions.owned_action
    def spy(action, record, *args, **kwargs):
        if action == "branch":
            made.append(args)
            return OwnSession("019a84c2-a1f0-7e3b-9c1e-0000000000f1", args[1], record.cwd,
                              provider="muse", started=True)
        return real(action, record, *args, **kwargs)
    monkeypatch.setattr(world.frame.sessions, "owned_action", spy)
    world.frame._command_handlers()["branch_from_here"](wx.CommandEvent())
    text, caption, style = asked[0]
    assert caption == "Branch from Here" and style & wx.NO_DEFAULT and "this chat is kept" in text
    copy_ = world.frame.store.get("019a84c2-a1f0-7e3b-9c1e-0000000000f1", provider="muse")
    if answer == wx.NO:
        assert made == [] and copy_ is None
        return
    assert made == [(message.key, "Muse chat here (branch)")]
    assert copy_.forked_from == "Muse chat here"
    assert world.frame._codex_drafts.get(copy_.to_info().key) is None  # nothing to change: a new message
    assert any("The original chat is kept" in t for t in world.said), world.said


@pytest.mark.parametrize("answer", [wx.YES, wx.NO])
def test_stop_background_task_chooses_confirms_and_stops(world, monkeypatch, answer):
    put_in_case(world, "running")
    tasks = [{"id": "task-1", "label": "powershell: synthetic-build --watch"}]
    calls = []
    real = world.frame.sessions.owned_action
    def spy(action, record, *args, **kwargs):
        if action == "tasks":
            return tasks
        if action == "stop_task":
            calls.append(args)
            return "stopping"
        return real(action, record, *args, **kwargs)
    monkeypatch.setattr(world.frame.sessions, "owned_action", spy)
    chosen = []
    monkeypatch.setattr(world.frame, "_choose",
                        lambda title, prompt, choices, selection=None: chosen.append((title, list(choices))) or 0)
    asked = []
    def box(text, caption="", style=0, *a, **k):
        asked.append((text, caption, style))
        return answer
    monkeypatch.setattr(wx, "MessageBox", box)
    world.frame._command_handlers()["stop_background_task"](wx.CommandEvent())
    assert chosen == [("Stop Background Task", ["powershell: synthetic-build --watch"])]
    text, caption, style = asked[0]
    assert caption == "Stop Background Task" and style & wx.NO_DEFAULT and "carry on" in text
    if answer == wx.NO:
        assert calls == []
        return
    assert calls == [("task-1",)]
    assert any("Stopping powershell: synthetic-build --watch" in t for t in world.said), world.said


@pytest.mark.parametrize("case", ["idle", "running", "waiting"])
@pytest.mark.parametrize("command_id", ["stop_running_turn", "stop_background_task"])
def test_the_stop_menu_items_are_on_for_a_muse_chat_started_here(world, case, command_id):
    """The sweep calls handlers directly; this checks the menu bar itself, as
    you reach it. Stop Background Task was greyed out for Muse chats."""
    put_in_case(world, case)
    world.frame._update_send_state()
    item = world.frame.menu_items[command_id]
    assert item is not None and item.IsEnabled(), command_id


def test_a_muse_chat_started_here_announces_its_own_turns_once(world):
    """Its rows now show Working and Needs you, so the list's own "finished"
    and "needs you" notices would repeat what the Muse monitor says."""
    assert world.frame._runtime_announces(world.owned) is True
    assert world.frame._runtime_announces(world.foreign) is False


# -- several screenshots at once (#701) ------------------------------------------------------

def _attach(world, monkeypatch, paths):
    monkeypatch.setattr(wx.FileDialog, "ShowModal", lambda self: wx.ID_OK)
    monkeypatch.setattr(wx.FileDialog, "GetPaths", lambda self: [str(p) for p in paths])
    world.frame._command_handlers()["attach_files"](wx.CommandEvent())


def test_a_refused_muse_send_keeps_your_text_and_attachments(world, tmp_path, monkeypatch):
    """Refused, the message came back as built, its "Attached image" lines
    and all, with the attachments gone: sent again, only the names went."""
    from test_muse_input import png
    from thechatplace.providers.muse_connection import MuseHistoryError
    put_in_case(world, "idle")
    pictures = [png(tmp_path / f"Screenshot ({n}).png") for n in (12, 13)]
    _attach(world, monkeypatch, pictures)
    real = world.frame.sessions.owned_action

    def refuse(action, record, *args, **kwargs):
        if action == "send":
            raise MuseHistoryError("These attachments are too large to send together.")
        return real(action, record, *args, **kwargs)
    monkeypatch.setattr(world.frame.sessions, "owned_action", refuse)
    world.frame.reply_text.SetValue("What went wrong?")
    world.frame.on_send()
    assert world.frame.reply_text.GetValue() == "What went wrong?"
    kept = world.frame._attachments.get(world.frame._attachment_key(world.owned))
    assert kept == [str(p) for p in pictures]


def test_screenshots_too_large_together_are_sent_smaller_and_you_hear_so(world, tmp_path, monkeypatch):
    from test_muse_input import png
    from thechatplace.providers import muse_input
    from thechatplace.ui import image_shrink
    put_in_case(world, "idle")
    pictures = [png(tmp_path / f"Screenshot ({n}).png", size=40) for n in (12, 13, 14)]
    one = len(base64.b64encode(pictures[0].read_bytes()))
    monkeypatch.setattr(muse_input, "MUSE_INPUT_LIMIT", muse_input.MESSAGE_ROOM + 2 * one)
    monkeypatch.setattr(image_shrink, "Shrinker", lambda **kw: (lambda path, scale: b"\xff\xd8\xff" + b"j" * 20))
    _attach(world, monkeypatch, pictures)
    assert any("smaller" in text for text in world.said)  # said when attached
    sent = []
    real = world.frame.sessions.owned_action

    def spy(action, record, *args, **kwargs):
        if action == "send":
            sent.append(args[0])
        return real(action, record, *args, **kwargs)
    monkeypatch.setattr(world.frame.sessions, "owned_action", spy)
    world.said.clear()
    world.frame.reply_text.SetValue("What do these show?")
    world.frame.on_send()
    assert len(sent[0].images) == 3 and sent[0].shrunk >= 1
    assert any("sent smaller" in text for text in world.said)


def test_the_window_makes_a_smaller_jpeg_copy_of_a_screenshot(tmp_path, app):
    """wx re-saves it as a JPEG in memory, at full size or scaled; the
    original isn't touched."""
    from thechatplace.ui.image_shrink import shrink_image
    image = wx.Image(320, 200)
    for x in range(320):
        for y in range(0, 200, 4):
            image.SetRGB(x, y, x % 256, y % 256, 128)
    path = tmp_path / "Screenshot (1).png"
    assert image.SaveFile(str(path), wx.BITMAP_TYPE_PNG)
    before = path.read_bytes()
    full = shrink_image(str(path), 1.0)
    half = shrink_image(str(path), 0.5)
    assert full[:3] == b"\xff\xd8\xff" and half[:3] == b"\xff\xd8\xff"
    import io
    read = wx.Image(io.BytesIO(half), wx.BITMAP_TYPE_JPEG)
    assert (read.GetWidth(), read.GetHeight()) == (160, 100)
    assert path.read_bytes() == before
    assert shrink_image(str(tmp_path / "missing.png"), 1.0) is None


# -- the attachment review (#701): tests written before the fixes ---------------------------

def test_a_transparent_part_of_an_image_comes_out_white(tmp_path, app):
    """A Mac window screenshot's shadow is transparent: in the JPEG copy it's
    on white, not black (#701)."""
    import io
    from thechatplace.ui.image_shrink import shrink_image
    image = wx.Image(80, 60)
    image.SetData(bytes(80 * 60 * 3))  # black under it
    image.InitAlpha()
    for x in range(80):
        for y in range(60):
            image.SetAlpha(x, y, 0)  # all of it transparent
    path = tmp_path / "Window screenshot.png"
    assert image.SaveFile(str(path), wx.BITMAP_TYPE_PNG)
    copy = wx.Image(io.BytesIO(shrink_image(str(path), 1.0)), wx.BITMAP_TYPE_JPEG)
    assert min(copy.GetRed(40, 30), copy.GetGreen(40, 30), copy.GetBlue(40, 30)) > 240


def test_images_are_made_smaller_off_the_windows_thread_and_you_hear_so(world, tmp_path, monkeypatch):
    """Shrinking many screenshots takes seconds: it isn't done on the
    window's thread, and you hear that it's happening (#701)."""
    from test_muse_input import png
    from thechatplace.providers import muse_input
    from thechatplace.ui import image_shrink
    put_in_case(world, "idle")
    pictures = [png(tmp_path / f"Screenshot ({n}).png", size=40) for n in (12, 13, 14)]
    one = len(base64.b64encode(pictures[0].read_bytes()))
    monkeypatch.setattr(muse_input, "MUSE_INPUT_LIMIT", muse_input.MESSAGE_ROOM + 2 * one)
    shrunk = []
    monkeypatch.setattr(image_shrink, "Shrinker",
                        lambda **kw: (lambda path, scale: shrunk.append(path) or b"\xff\xd8\xff" + b"j" * 20))
    _attach(world, monkeypatch, pictures)
    queued = []
    monkeypatch.setattr(world.frame, "_codex_work", lambda action, done, **kw: queued.append((action, done)))
    world.said.clear()
    world.frame.reply_text.SetValue("What do these show?")
    world.frame.on_send()
    assert not shrunk and queued  # waiting for a worker, not done here
    assert any("smaller" in text for text in world.said)


def test_attachments_given_back_never_pass_twenty(world, monkeypatch):
    put_in_case(world, "idle")
    key = world.frame._attachment_key(world.owned)
    world.frame._attachments[key] = [f"C:/synthetic/new {n}.png" for n in range(10)]
    note = world.frame._give_back_attachments(key, [f"C:/synthetic/sent {n}.png" for n in range(15)])
    kept = world.frame._attachments[key]
    assert len(kept) == 20 and kept[:15] == [f"C:/synthetic/sent {n}.png" for n in range(15)]
    assert "again" in note and "new 9.png" in note  # the ones left out, for the caller to say


# -- the attachment review, second round (#701): tests written before the fixes ------------

def test_a_muse_chats_attachments_are_in_the_attachments_list(world, tmp_path, monkeypatch):
    """Under the reply box, to arrow through and Delete, as Claude's and
    Codex's are: unseen, they could go with the next message by surprise."""
    from test_muse_input import png
    put_in_case(world, "idle")
    world.frame._open = world.owned
    _attach(world, monkeypatch, [png(tmp_path / "Screenshot (12).png")])
    assert world.frame.attach_list.IsShown()
    assert world.frame.attach_list.GetString(0) == "Screenshot (12).png"


def test_why_a_message_cant_be_sent_is_said_as_it_is(world, tmp_path, monkeypatch):
    """Built on a worker, its refusal still reaches you in its own words,
    not as a missing file (#701)."""
    from test_muse_input import png
    from thechatplace.providers import muse_input
    put_in_case(world, "idle")
    _attach(world, monkeypatch, [png(tmp_path / "Screenshot (12).png")])

    def refuse(*args, **kwargs):
        raise muse_input.MuseInputRefused("These images are too large for one Muse Code message, "
                                          "even made smaller.")  # the builder's own kind
    monkeypatch.setattr(muse_input, "build_input", refuse)
    world.said.clear()
    world.frame.reply_text.SetValue("What do these show?")
    world.frame.on_send()
    assert any("too large for one Muse Code message" in text for text in world.said), world.said
    assert not any("no longer there" in text for text in world.said)
    assert world.frame.reply_text.GetValue() == "What do these show?"


def _building(world, tmp_path, monkeypatch):
    """A Muse Code message with images, its build waiting for a worker."""
    from test_muse_input import png
    put_in_case(world, "idle")
    _attach(world, monkeypatch, [png(tmp_path / "Screenshot (12).png")])
    queued = []
    monkeypatch.setattr(world.frame, "_codex_work", lambda action, done, **kw: queued.append((action, done)))
    sent = []
    real = world.frame.sessions.owned_action

    def spy(action, record, *args, **kwargs):
        if action == "send":
            sent.append(args[0])
        return real(action, record, *args, **kwargs)
    monkeypatch.setattr(world.frame.sessions, "owned_action", spy)
    world.frame.reply_text.SetValue("What do these show?")
    world.frame.on_send()
    assert len(queued) == 1
    return queued, sent


def test_stop_while_the_images_are_got_ready_stops_the_message(world, tmp_path, monkeypatch):
    """Nothing had gone yet: Stop keeps it from going, and gives it back."""
    queued, sent = _building(world, tmp_path, monkeypatch)
    world.frame._open = world.owned
    world.frame.on_stop()
    action, done = queued.pop()
    _run_as_worker(action, done)  # as the worker does: a stopped build raises
    assert not sent
    assert world.frame.reply_text.GetValue() == "What do these show?"
    assert world.frame._attachments.get(world.frame._attachment_key(world.owned))


def test_another_message_waits_while_the_images_are_got_ready(world, tmp_path, monkeypatch):
    queued, sent = _building(world, tmp_path, monkeypatch)
    world.said.clear()
    world.frame.reply_text.SetValue("And another thing")
    world.frame.on_send()
    assert world.frame.reply_text.GetValue() == "And another thing"  # kept, not sent
    assert any("images ready" in text for text in world.said)
    assert len(queued) == 1 and not sent


def test_a_chat_deleted_while_its_images_are_got_ready_isnt_sent_to(world, tmp_path, monkeypatch):
    queued, sent = _building(world, tmp_path, monkeypatch)
    world.frame.store.remove(world.owned.cli_session_id, provider="muse")
    action, done = queued.pop()
    done(action(), False)
    assert not sent


def test_a_part_transparent_pixel_is_blended_onto_white(tmp_path, app):
    """Not cut at half: a soft shadow's darker half isn't left black (#701)."""
    import io
    from thechatplace.ui.image_shrink import shrink_image
    image = wx.Image(40, 40)
    image.SetData(bytes(40 * 40 * 3))  # black
    image.InitAlpha()
    for x in range(40):
        for y in range(40):
            image.SetAlpha(x, y, 200)  # mostly opaque black
    path = tmp_path / "shadow.png"
    assert image.SaveFile(str(path), wx.BITMAP_TYPE_PNG)
    copy = wx.Image(io.BytesIO(shrink_image(str(path), 1.0)), wx.BITMAP_TYPE_JPEG)
    assert 30 < copy.GetRed(20, 20) < 90  # 255 - 200, about: blended, not black


def test_each_image_is_read_once_however_many_sizes_are_tried(tmp_path, app, monkeypatch):
    from thechatplace.ui import image_shrink
    image = wx.Image(64, 48)
    path = tmp_path / "Screenshot (1).png"
    assert image.SaveFile(str(path), wx.BITMAP_TYPE_PNG)
    loads = []
    real = image_shrink._load
    monkeypatch.setattr(image_shrink, "_load", lambda p: loads.append(p) or real(p))
    shrink = image_shrink.Shrinker()
    for scale in (1.0, 0.75, 0.5):
        assert shrink(str(path), scale)[:3] == b"\xff\xd8\xff"
    assert loads == [str(path)]


# -- the attachment review, third round (#701): tests written before the fixes -------------

def test_readying_counts_as_a_send_on_its_way(world, tmp_path, monkeypatch):
    """So the Send button, agent conversations and Rewind see the chat busy,
    as they do any send on its way (#701)."""
    queued, _sent = _building(world, tmp_path, monkeypatch)
    assert world.frame._codex_send_pending.get(world.owned.key)
    action, done = queued.pop()
    done(action(), False)  # readied: now the message itself is on its way
    assert world.owned.key not in world.frame._codex_readying
    assert world.frame._codex_send_pending.get(world.owned.key) == 1
    action, done = queued.pop()  # the send
    done(action(), False)
    assert not world.frame._codex_send_pending.get(world.owned.key)


def test_a_send_from_anywhere_waits_while_a_chats_images_are_readied(world, tmp_path, monkeypatch):
    """Express, agent conversations and relays send through the same place
    as the reply box: none goes ahead of a message still being readied."""
    queued, sent = _building(world, tmp_path, monkeypatch)
    record = world.frame.store.get(world.owned.cli_session_id, provider="muse")
    world.said.clear()
    refused = []
    world.frame._send_codex_owned(record, "From Express", restore=False,
                                  on_result=lambda reason, error: refused.append((reason, error)))
    assert not sent and refused and refused[0][1] and "images ready" in refused[0][0]


def test_stop_while_images_are_readied_also_stops_the_running_turn(world, tmp_path, monkeypatch):
    """A turn was running when the message with images was sent: Stop keeps
    that message from going and stops the turn too (#701)."""
    from test_muse_input import png
    put_in_case(world, "running")
    _attach(world, monkeypatch, [png(tmp_path / "Screenshot (12).png")])
    queued = []
    monkeypatch.setattr(world.frame, "_codex_work", lambda action, done, **kw: queued.append((action, done)))
    world.frame.reply_text.SetValue("What do these show?")
    world.frame._send_muse_with_attachments(world.owned, "What do these show?",
        list(world.frame._attachments.get(world.frame._attachment_key(world.owned), [])) or
        [str(tmp_path / "Screenshot (12).png")])
    stops = []
    real = world.frame.sessions.owned_action

    def spy(action, record, *args, **kwargs):
        if action == "stop":
            stops.append(record.cli_session_id)
        return real(action, record, *args, **kwargs)
    monkeypatch.setattr(world.frame.sessions, "owned_action", spy)
    monkeypatch.setattr(world.frame, "_codex_work", lambda action, done, **kw: done(action(), False))
    world.frame._open = world.owned
    world.frame.on_stop()
    assert stops == [world.owned.cli_session_id]


def test_the_worker_passes_on_a_refusal_in_its_own_words(world):
    """No wrapper type needed: the worker says why a refusal was given
    when it's one meant to be said (#701)."""
    from thechatplace.ui import main_frame
    got = []

    def refuse():
        raise ValueError("These images are too large for one Muse Code message.")
    world.frame._codex_work(refuse, lambda result, error: got.append((result, error)),
                            plain=(ValueError,))
    assert got == [("These images are too large for one Muse Code message.", True)]
    assert not hasattr(main_frame, "_Refused")


def test_a_masked_transparency_comes_out_white(tmp_path, app):
    """Some PNGs keep transparency as a mask colour, not alpha: flattened
    onto white too, not left as that colour (#701)."""
    from thechatplace.ui.image_shrink import _flatten
    image = wx.Image(20, 20)
    image.SetData(bytes([1, 0, 0]) * 400)  # all the mask colour
    image.SetMaskColour(1, 0, 0)
    flat = _flatten(image)
    assert not flat.HasMask() and not flat.HasAlpha()
    assert (flat.GetRed(10, 10), flat.GetGreen(10, 10), flat.GetBlue(10, 10)) == (255, 255, 255)


# -- the attachment review, fourth round (#701): tests written before the fixes ------------

@pytest.mark.parametrize("runtime", [{"state": "idle", "background": True}, {"state": "submitting"},
                                     {"state": "unknown"}])
def test_stop_while_images_are_readied_stops_anything_else_at_work(world, tmp_path, monkeypatch, runtime):
    """Background work, an earlier send still going, or a state not known:
    Stop stops those too, not only the message being readied (#701)."""
    queued, _sent = _building(world, tmp_path, monkeypatch)
    world.frame._muse_runtime[world.owned.cli_session_id] = dict(runtime, pending=(), notice="")
    stops = []
    real = world.frame.sessions.owned_action
    monkeypatch.setattr(world.frame.sessions, "owned_action",
                        lambda action, record, *a, **k: (stops.append(action) if action == "stop" else None)
                        or real(action, record, *a, **k))
    monkeypatch.setattr(world.frame, "_codex_work", lambda action, done, **kw: done(action(), False))
    world.frame._open = world.owned
    world.frame.on_stop()
    assert stops == ["stop"]


def test_a_steer_waits_while_a_chats_images_are_readied(world, tmp_path, monkeypatch):
    queued, sent = _building(world, tmp_path, monkeypatch)
    world.frame._muse_runtime[world.owned.cli_session_id] = {"state": "running", "pending": (), "notice": ""}
    steered = []
    real = world.frame.sessions.owned_action
    monkeypatch.setattr(world.frame.sessions, "owned_action",
                        lambda action, record, *a, **k: (steered.append(action) if action == "steer" else None)
                        or real(action, record, *a, **k))
    world.said.clear()
    world.frame.reply_text.SetValue("And look at this too")
    world.frame._steer_muse_owned(world.owned)
    assert not steered and world.frame.reply_text.GetValue() == "And look at this too"
    assert any("images ready" in text for text in world.said)


def test_attachments_left_out_are_said_with_the_reason_not_over_it(world, tmp_path, monkeypatch):
    """One message says both: why it wasn't sent, and which files weren't
    attached again, so neither is talked over (#701)."""
    put_in_case(world, "idle")
    key = world.frame._attachment_key(world.owned)
    world.frame._attachments[key] = [f"C:/synthetic/new {n}.png" for n in range(10)]
    record = world.frame.store.get(world.owned.cli_session_id, provider="muse")
    from thechatplace.providers.muse_connection import MuseHistoryError

    def refuse(action, record, *args, **kwargs):
        raise MuseHistoryError("Refused for a reason.")  # certain: before anything went
    monkeypatch.setattr(world.frame.sessions, "owned_action", refuse)
    world.said.clear()
    world.frame._send_codex_owned(record, "Hi", attached=[f"C:/synthetic/sent {n}.png" for n in range(15)],
                                  typed="Hi")
    last = world.said[-1]
    assert "Refused for a reason." in last and "Not attached" in last and "new 9.png" in last


def test_nothing_is_said_about_making_images_smaller_when_none_can_be(world, tmp_path, monkeypatch):
    from thechatplace.providers import muse_input
    put_in_case(world, "idle")
    gifs = []
    for n in range(3):
        gif = tmp_path / f"moving {n}.gif"
        gif.write_bytes(b"GIF89a" + os.urandom(800))
        gifs.append(gif)
    monkeypatch.setattr(muse_input, "MUSE_INPUT_LIMIT", muse_input.MESSAGE_ROOM + 2000)
    _attach(world, monkeypatch, gifs)
    monkeypatch.setattr(world.frame, "_codex_work", lambda action, done, **kw: None)
    world.said.clear()
    world.frame.reply_text.SetValue("Look")
    world.frame.on_send()
    assert not any("Making the images smaller" in text for text in world.said)


def test_the_status_says_the_images_are_being_readied(world, tmp_path, monkeypatch):
    """Not "Ready." while a message's images are got ready (#701)."""
    _building(world, tmp_path, monkeypatch)
    assert "images" in world.frame._muse_state_text(world.owned)


def test_images_are_readied_on_a_worker_of_their_own(world, tmp_path, monkeypatch):
    """Not on the three the session list, chat loading and polls share."""
    from test_muse_input import png
    put_in_case(world, "idle")
    _attach(world, monkeypatch, [png(tmp_path / "Screenshot (12).png")])
    used = []
    monkeypatch.setattr(world.frame._pool, "submit", lambda fn, *a, **k: used.append("shared"))
    monkeypatch.setattr(world.frame._image_pool, "submit", lambda fn, *a, **k: used.append("images"))
    world.frame.reply_text.SetValue("What is this?")
    world.frame.on_send()
    assert used and used[0] == "images"


def test_the_shrinker_keeps_decoded_images_within_its_budget(tmp_path, app):
    """Twenty 4K screenshots never sit in memory together, but within the
    budget each image is decoded once however many sizes are tried, even
    when every image is tried at one size before the next (#701)."""
    from thechatplace.ui import image_shrink
    paths = []
    for n in range(3):
        path = tmp_path / f"Screenshot ({n}).png"
        assert wx.Image(64, 48).SaveFile(str(path), wx.BITMAP_TYPE_PNG)
        paths.append(str(path))
    loads = []
    real = image_shrink._load
    image_shrink_load = lambda p: loads.append(p) or real(p)  # noqa: E731
    import pytest as _pytest
    mp = _pytest.MonkeyPatch()
    mp.setattr(image_shrink, "_load", image_shrink_load)
    try:
        roomy = image_shrink.Shrinker()
        for scale in (1.0, 0.75, 0.5):
            for path in paths:
                assert roomy(path, scale)[:3] == b"\xff\xd8\xff"
        assert sorted(loads) == sorted(paths)  # each decoded once
        tight = image_shrink.Shrinker(max_pixels=64 * 48 * 2)
        for path in paths:
            tight(path, 1.0)
        assert len(tight._images) <= 2
    finally:
        mp.undo()


# -- the attachment review, fifth round (#701): tests written before the fixes -------------

def test_whether_webp_can_be_made_smaller_is_what_wx_can_read(app):
    from thechatplace.ui.image_shrink import can_shrink
    readable = bool(wx.Image.FindHandlerMime("image/webp"))
    assert can_shrink("image/webp") == readable
    assert can_shrink("image/png") and can_shrink("image/jpeg") and not can_shrink("image/gif")


def test_a_message_readied_goes_with_the_chat_as_it_is_now(world, tmp_path, monkeypatch):
    """Its settings changed while the images were readied: the send takes
    the chat as it is then, not as it was (#701)."""
    queued, sent = _building(world, tmp_path, monkeypatch)
    import copy
    newer = copy.deepcopy(world.frame.store.get(world.owned.cli_session_id, provider="muse"))
    real_get = world.frame.store.get
    monkeypatch.setattr(world.frame.store, "get",
                        lambda native_id, provider=None: newer if native_id == world.owned.cli_session_id
                        else real_get(native_id, provider=provider))
    records = []
    real = world.frame.sessions.owned_action
    monkeypatch.setattr(world.frame.sessions, "owned_action",
                        lambda action, record, *a, **k: (records.append(record) if action == "send" else None)
                        or real(action, record, *a, **k))
    action, done = queued.pop()
    done(action(), False)
    action, done = queued.pop()  # the send
    done(action(), False)
    assert records and records[0] is newer


def test_stop_during_readying_with_a_turn_running_says_it_once(world, tmp_path, monkeypatch):
    """One message: the turn's Stop, and that the message with images wasn't
    sent and is back (#701)."""
    queued, _sent = _building(world, tmp_path, monkeypatch)
    world.frame._muse_runtime[world.owned.cli_session_id] = {"state": "running", "pending": (), "notice": ""}
    monkeypatch.setattr(world.frame, "_codex_work", lambda action, done, **kw: done(action(), False))
    world.said.clear()
    world.frame._open = world.owned
    world.frame.on_stop()
    action, done = queued.pop()
    _run_as_worker(action, done)  # the readying ends: nothing more said
    assert not any("Stopping before it's sent" in text for text in world.said), world.said
    assert len([t for t in world.said if "wasn't sent" in t]) == 1, world.said
    assert world.frame.reply_text.GetValue() == "What do these show?"


def test_a_send_that_may_have_gone_gives_back_the_message_as_sent(world, tmp_path, monkeypatch):
    """Muse Code couldn't confirm it: it may have gone, so the images aren't
    attached again to be sent twice; the message comes back as it was sent,
    naming each one, as every provider's does (#928), and you're told (#701)."""
    from test_muse_input import png
    from thechatplace.providers.muse_connection import MuseSendUncertain
    put_in_case(world, "idle")
    _attach(world, monkeypatch, [png(tmp_path / "Screenshot (12).png")])

    def uncertain(action, record, *args, **kwargs):
        if action == "send":
            raise MuseSendUncertain()
        return None
    monkeypatch.setattr(world.frame.sessions, "owned_action", uncertain)
    world.said.clear()
    world.frame.reply_text.SetValue("What is this?")
    world.frame.on_send()
    assert world.frame.reply_text.GetValue() == (
        "What is this?\n\nAttached image: Screenshot (12).png")
    assert not world.frame._attachments.get(world.frame._attachment_key(world.owned))
    assert any("weren't attached again, as it may have gone; the message names them" in text
               for text in world.said), world.said


def test_held_back_updates_go_once_readying_ends(world, tmp_path, monkeypatch):
    """Readying counts as a send on its way, so its end does what a send's
    does: chat updates held back meanwhile are delivered (#701)."""
    queued, _sent = _building(world, tmp_path, monkeypatch)
    from thechatplace.ui import main_frame as mf
    delivered = []
    monkeypatch.setattr(world.frame, "_on_owned_update", lambda provider, state: delivered.append(state))
    monkeypatch.setattr(world.frame, "_send_codex_owned", lambda *a, **k: None)
    world.frame._codex_delayed_updates[world.owned.key] = ["held"]
    action, done = queued.pop()
    done(action(), False)
    assert delivered == ["held"]


def test_one_check_says_whether_a_muse_chat_is_at_work():
    """Shared by Stop and agent conversations, so they don't disagree; Stop
    also tries when Muse Code's state isn't known (#701)."""
    from thechatplace.ui import agent_chats, codex_chats
    assert agent_chats.muse_working is codex_chats.muse_working
    for runtime, working in (({"state": "running"}, True), ({"state": "submitting"}, True),
                             ({"state": "idle", "background": True}, True), ({"state": "idle"}, False),
                             ({"state": "unknown"}, False)):
        assert codex_chats.muse_working(runtime) is working


def test_a_muse_chat_gives_back_as_many_attachments_as_a_message_takes(monkeypatch):
    """One limit for a message's attachments, in one place (#701)."""
    from thechatplace import attachments
    from thechatplace.providers import muse_input
    from thechatplace.ui.codex_chats import CodexChats
    assert muse_input.MAX_ATTACHMENTS is attachments.MAX_ATTACHMENTS
    monkeypatch.setattr(attachments, "MAX_ATTACHMENTS", 2)

    class W(CodexChats):
        def __init__(self):
            self._attachments = {}
    w = W()
    w._give_back_attachments("muse:owned", ["/a.png", "/b.png", "/c.png"])
    assert w._attachments["muse:owned"] == ["/a.png", "/b.png"]


# -- the attachment review, sixth round (#701): tests written before the fixes -------------

def test_sending_again_after_stop_isnt_refused_as_still_readying(world, tmp_path, monkeypatch):
    """Stop ends the readying at once: the chat isn't busy, and the status
    doesn't say images are being got ready (#701)."""
    queued, _sent = _building(world, tmp_path, monkeypatch)
    world.frame._open = world.owned
    world.frame.on_stop()
    assert world.owned.key not in world.frame._codex_readying
    assert not world.frame._codex_send_pending.get(world.owned.key)
    assert "images" not in world.frame._muse_state_text(world.owned)
    action, done = queued.pop()
    _run_as_worker(action, done)  # the worker finishing later changes nothing
    assert not world.frame._codex_send_pending.get(world.owned.key)


def test_the_readying_refusal_is_one_message(world, tmp_path, monkeypatch):
    from thechatplace.ui.codex_chats import READYING_REFUSAL
    queued, _sent = _building(world, tmp_path, monkeypatch)
    world.said.clear()
    world.frame.reply_text.SetValue("And another")
    world.frame.on_send()
    world.frame._muse_runtime[world.owned.cli_session_id] = {"state": "running", "pending": (), "notice": ""}
    world.frame._steer_muse_owned(world.owned)
    record = world.frame.store.get(world.owned.cli_session_id, provider="muse")
    world.frame._send_codex_owned(record, "From Express", restore=False)
    assert sum(READYING_REFUSAL in text for text in world.said) == 3, world.said


def test_without_wxs_blend_a_transparent_image_still_comes_out_white(app, monkeypatch):
    """wxPython 4.2 (Linux's) may not have the blend: what's mostly
    transparent still goes on white, and nothing fails (#701)."""
    from thechatplace.ui import image_shrink
    monkeypatch.delattr(wx, "IMAGE_ALPHA_BLEND_COMPOSE", raising=False)
    image = wx.Image(20, 20)
    image.SetData(bytes(20 * 20 * 3))
    image.InitAlpha()
    for x in range(20):
        for y in range(20):
            image.SetAlpha(x, y, 0)
    flat = image_shrink._flatten(image)
    assert not flat.HasAlpha() and flat.GetRed(10, 10) == 255


def test_a_shrinker_stops_when_the_app_closes(tmp_path, app):
    """Closing mid-shrink: no more wx image work once told to stop (#701)."""
    import threading
    from thechatplace.ui.image_shrink import Shrinker
    path = tmp_path / "Screenshot (1).png"
    assert wx.Image(64, 48).SaveFile(str(path), wx.BITMAP_TYPE_PNG)
    stop = threading.Event()
    shrink = Shrinker(stop=stop)
    assert shrink(str(path), 1.0)
    stop.set()
    assert shrink(str(path), 0.5) is None


def test_closing_tells_the_image_worker_to_stop_and_drops_what_waits(world, monkeypatch):
    """Told to stop, its queued jobs dropped; waited for only a moment (the
    eleventh round's test below), not for a slow file (#701)."""
    calls = []
    real = world.frame._image_pool.shutdown
    monkeypatch.setattr(world.frame._image_pool, "shutdown",
                        lambda wait=True, cancel_futures=False: calls.append((wait, cancel_futures)))
    world.frame._stop_image_work()
    assert world.frame._image_stop.is_set() and calls == [(False, True)]
    real(wait=True)


# -- the attachment review, seventh round (#701): tests written before the fixes -----------

def test_a_muse_command_waits_for_a_message_being_readied(world, tmp_path, monkeypatch):
    """/compact typed while the last message's images are readied doesn't go
    ahead of that message (#701)."""
    from thechatplace.ui.codex_chats import READYING_REFUSAL
    queued, _sent = _building(world, tmp_path, monkeypatch)
    actions = []
    real = world.frame.sessions.owned_action
    monkeypatch.setattr(world.frame.sessions, "owned_action",
                        lambda action, record, *a, **k: actions.append(action) or real(action, record, *a, **k))
    world.said.clear()
    world.frame.reply_text.SetValue("/compact")
    world.frame.on_send()
    assert "compact" not in actions and any(READYING_REFUSAL in text for text in world.said)
    assert world.frame.reply_text.GetValue() == "/compact"


def test_an_agent_conversations_stop_leaves_your_message_being_readied(world, tmp_path, monkeypatch):
    """Only your own Stop cancels the message you're sending (#701)."""
    queued, _sent = _building(world, tmp_path, monkeypatch)
    world.frame._muse_runtime[world.owned.cli_session_id] = {"state": "running", "pending": (), "notice": ""}
    monkeypatch.setattr(world.frame, "_codex_work", lambda action, done, **kw: done(action(), False))
    world.frame._stop_codex_owned(world.owned, take_back=lambda texts: texts)
    assert world.owned.key in world.frame._codex_readying


def test_stop_tells_the_shrinking_to_stop_too(world, tmp_path, monkeypatch):
    """A stopped message's images aren't shrunk on for nothing, holding up
    the next message's (#701)."""
    from test_muse_input import png
    from thechatplace.ui import image_shrink
    put_in_case(world, "idle")
    _attach(world, monkeypatch, [png(tmp_path / "Screenshot (12).png")])
    made = []
    real = image_shrink.Shrinker
    monkeypatch.setattr(image_shrink, "Shrinker", lambda **kw: made.append(real(**kw)) or made[-1])
    monkeypatch.setattr(world.frame, "_codex_work", lambda action, done, **kw: None)
    world.frame.reply_text.SetValue("What is this?")
    world.frame.on_send()
    world.frame._open = world.owned
    world.frame.on_stop()
    assert made and made[0](str(tmp_path / "Screenshot (12).png"), 1.0) is None


def test_updates_held_while_readying_wait_for_the_send_itself(world, tmp_path, monkeypatch):
    """Readying ends as its send starts: what was held back waits for that
    send to finish, not for the gap between (#701)."""
    queued, _sent = _building(world, tmp_path, monkeypatch)
    delivered = []
    monkeypatch.setattr(world.frame, "_on_owned_update", lambda provider, state: delivered.append(state))
    world.frame._codex_delayed_updates[world.owned.key] = ["held"]
    action, done = queued.pop()
    done(action(), False)  # readied: the send is queued, not run
    assert delivered == []
    action, done = queued.pop()
    done(action(), False)  # the send finished
    assert delivered == ["held"]


def test_a_send_that_fails_to_start_still_ends_the_readying(world, tmp_path, monkeypatch):
    """Readying always ends: else every later send to the chat was refused
    as still getting the images ready (#701)."""
    queued, _sent = _building(world, tmp_path, monkeypatch)

    def broken(*args, **kwargs):
        raise RuntimeError("synthetic")
    monkeypatch.setattr(world.frame, "_send_codex_owned", broken)
    action, done = queued.pop()
    with pytest.raises(RuntimeError):
        done(action(), False)
    assert world.owned.key not in world.frame._codex_readying
    assert not world.frame._codex_send_pending.get(world.owned.key)


def test_a_chat_gone_while_its_images_were_readied_says_nothing_went(world, tmp_path, monkeypatch):
    queued, _sent = _building(world, tmp_path, monkeypatch)
    world.said.clear()
    monkeypatch.setattr(world.frame.store, "get", lambda *a, **k: None)
    action, done = queued.pop()
    done(action(), False)
    assert any("wasn't sent" in text for text in world.said)


def test_stop_says_the_readied_message_came_back_even_when_the_chat_cant_be_found(
        world, tmp_path, monkeypatch):
    queued, _sent = _building(world, tmp_path, monkeypatch)
    world.frame._muse_runtime[world.owned.cli_session_id] = {"state": "running", "pending": (), "notice": ""}
    monkeypatch.setattr(world.frame.store, "get", lambda *a, **k: None)
    world.said.clear()
    world.frame._open = world.owned
    world.frame.on_stop()
    assert any("wasn't sent" in text for text in world.said)


def test_attaching_again_doesnt_read_the_files_already_attached(world, tmp_path, monkeypatch):
    """Each file's kind and size are read once, when it's attached, not
    again on the window's thread each time another is (#701)."""
    from test_muse_input import png
    from thechatplace.providers import muse_input
    put_in_case(world, "idle")
    first = png(tmp_path / "Screenshot (12).png")
    _attach(world, monkeypatch, [first])
    read = []
    real = muse_input.sniffed_type
    monkeypatch.setattr(muse_input, "sniffed_type", lambda path: read.append(path) or real(path))
    _attach(world, monkeypatch, [png(tmp_path / "Screenshot (13).png")])
    assert str(first) not in read


# -- the attachment review, ninth round (#701) ----------------------------------------------

def test_a_muse_send_failing_in_a_way_not_known_keeps_its_attachments_back(world, tmp_path, monkeypatch):
    """Only a known refusal gives the attachments back, as for Codex: any
    other failure may have come after the message went (#701)."""
    queued, _sent = _building(world, tmp_path, monkeypatch)
    monkeypatch.setattr(world.frame, "_codex_work",
                        lambda action, done, **kw: _run_as_worker(action, done))
    real = world.frame.sessions.owned_action

    def broken(action, record, *args, **kwargs):
        if action == "send":
            raise RuntimeError("synthetic")
        return real(action, record, *args, **kwargs)
    monkeypatch.setattr(world.frame.sessions, "owned_action", broken)
    action, done = queued.pop()
    done(action(), False)
    assert not world.frame._attachments.get(world.frame._attachment_key(world.owned))


def _run_as_worker(action, done):
    try:
        result = action()
    except Exception as error:  # noqa: BLE001 - the worker's way
        done(str(error), True)
        return
    done(result, False)


def test_sending_doesnt_read_the_attached_files_again(world, tmp_path, monkeypatch):
    """What attaching read is used: Send doesn't open each file again on the
    window's thread (#701)."""
    from test_muse_input import png
    from thechatplace.providers import muse_input
    put_in_case(world, "idle")
    first = png(tmp_path / "Screenshot (12).png")
    _attach(world, monkeypatch, [first])
    read = []
    real = muse_input.sniffed_type
    monkeypatch.setattr(muse_input, "sniffed_type", lambda path: read.append(path) or real(path))
    monkeypatch.setattr(world.frame, "_codex_work", lambda action, done, **kw: None)
    world.frame.reply_text.SetValue("What is this?")
    world.frame.on_send()
    assert str(first) not in read


def test_compact_from_anywhere_waits_for_a_message_being_readied(world, tmp_path, monkeypatch):
    """The one check covers Muse Code's /compact however it's asked (#701)."""
    from thechatplace.ui.codex_chats import READYING_REFUSAL
    queued, _sent = _building(world, tmp_path, monkeypatch)
    actions = []
    real = world.frame.sessions.owned_action
    monkeypatch.setattr(world.frame.sessions, "owned_action",
                        lambda action, record, *a, **k: actions.append(action) or real(action, record, *a, **k))
    world.said.clear()
    world.frame._muse_compact(world.owned)
    assert "compact" not in actions and any(READYING_REFUSAL in text for text in world.said)


# -- the attachment review, tenth round (#701) ----------------------------------------------

def test_only_the_builders_own_refusals_are_said_word_for_word(world, tmp_path, monkeypatch):
    """Python's own ValueError ("embedded null byte") is logged, not spoken
    (#701)."""
    from test_muse_input import png
    put_in_case(world, "idle")
    _attach(world, monkeypatch, [png(tmp_path / "Screenshot (12).png")])
    seen = []
    monkeypatch.setattr(world.frame, "_codex_work", lambda action, done, **kw: seen.append(kw))
    world.frame.reply_text.SetValue("What is this?")
    world.frame.on_send()
    assert seen and ValueError not in seen[0]["plain"]


def test_a_muse_message_carries_what_comes_back_itself(world, tmp_path, monkeypatch):
    """One source for what a refusal gives back: the message (#701)."""
    queued, _sent = _building(world, tmp_path, monkeypatch)
    calls = []
    monkeypatch.setattr(world.frame, "_send_codex_owned", lambda *a, **k: calls.append(k))
    action, done = queued.pop()
    done(action(), False)
    assert calls and "typed" not in calls[0] and "attached" not in calls[0]


# -- the attachment review, eleventh round (#701) -------------------------------------------

def test_a_message_refused_while_readied_plays_the_not_sent_sound(world, tmp_path, monkeypatch):
    from thechatplace import sound_events
    from thechatplace.providers import muse_input
    queued, _sent = _building(world, tmp_path, monkeypatch)
    played = []
    monkeypatch.setattr(world.frame, "_sound", lambda event, *a, **k: played.append(event))
    action, done = queued.pop()
    done("These images are too large for one Muse Code message.", True)
    assert sound_events.NOT_SENT in played


def test_a_muse_send_not_saved_says_to_check_the_chat_if_closed(world, monkeypatch):
    from thechatplace.providers.muse import MuseSent
    put_in_case(world, "idle")
    monkeypatch.setattr(world.frame, "_codex_work", lambda action, done, **kw: _run_as_worker(action, done))
    real = world.frame.sessions.owned_action
    monkeypatch.setattr(world.frame.sessions, "owned_action",
                        lambda action, record, *a, **k: MuseSent("k", unsaved=True) if action == "send"
                        else real(action, record, *a, **k))
    world.said.clear()
    world.frame.reply_text.SetValue("Synthetic question")
    world.frame.on_send()
    assert any("couldn't save" in text for text in world.said), world.said
    assert world.frame.reply_text.GetValue() == ""


def test_closing_waits_only_a_moment_for_image_work(world, monkeypatch):
    """A slow file on a network share doesn't hold the window open (#701)."""
    import time
    from concurrent.futures import Future
    from thechatplace.ui import main_frame
    calls = []
    real = world.frame._image_pool

    class Pool:
        def shutdown(self, **kw):
            calls.append(kw)
    monkeypatch.setattr(main_frame, "IMAGE_CLOSE_WAIT", 0.05)
    world.frame._image_pool = Pool()
    world.frame._image_futures = {Future()}  # never finishes
    started = time.monotonic()
    world.frame._stop_image_work()
    assert time.monotonic() - started < 2
    assert calls and calls[0].get("wait") is False
    real.shutdown(wait=True)


def test_another_chats_attachments_keep_their_facts(world, tmp_path, monkeypatch):
    """Attaching in one chat doesn't make another's files be read again on
    Send (#701)."""
    from test_muse_input import png
    from thechatplace.providers import muse_input
    put_in_case(world, "idle")
    first = png(tmp_path / "Screenshot (12).png")
    _attach(world, monkeypatch, [first])
    world.frame._add_attachments("muse:another", [str(png(tmp_path / "Other.png"))])
    read = []
    real = muse_input.sniffed_type
    monkeypatch.setattr(muse_input, "sniffed_type", lambda path: read.append(path) or real(path))
    monkeypatch.setattr(world.frame, "_codex_work", lambda action, done, **kw: None)
    world.frame.reply_text.SetValue("What is this?")
    world.frame.on_send()
    assert str(first) not in read


def test_the_status_asks_the_one_readying_check(world, monkeypatch):
    put_in_case(world, "idle")
    monkeypatch.setattr(world.frame, "_is_readying", lambda key: True)
    assert "images" in world.frame._muse_state_text(world.owned)


# -- the attachment review, twelfth round (#701) --------------------------------------------

def test_images_that_cant_start_being_readied_come_back(world, tmp_path, monkeypatch):
    """The image worker couldn't take it (closing had begun): the chat isn't
    left getting images ready, and your message comes back (#701)."""
    from test_muse_input import png
    put_in_case(world, "idle")
    picture = png(tmp_path / "Screenshot (12).png")
    _attach(world, monkeypatch, [picture])

    def refuse(*args, **kwargs):
        raise RuntimeError("cannot schedule new futures after shutdown")
    monkeypatch.setattr(world.frame, "_codex_work", refuse)
    world.frame.reply_text.SetValue("What is this?")
    world.frame.on_send()
    assert world.owned.key not in world.frame._codex_readying
    assert not world.frame._codex_send_pending.get(world.owned.key)
    assert world.frame.reply_text.GetValue() == "What is this?"
    assert world.frame._attachments.get(world.frame._attachment_key(world.owned)) == [str(picture)]


def test_a_send_refused_while_readying_plays_the_not_sent_sound(world, tmp_path, monkeypatch):
    from thechatplace import sound_events
    queued, _sent = _building(world, tmp_path, monkeypatch)
    played = []
    monkeypatch.setattr(world.frame, "_sound", lambda event, *a, **k: played.append(event))
    world.frame.reply_text.SetValue("And another thing")
    world.frame.on_send()
    assert sound_events.NOT_SENT in played


def test_a_conversations_send_refused_while_readying_is_said_once(world, tmp_path, monkeypatch):
    """An agent conversation says its own refusals: the chat doesn't say it
    too (#701)."""
    from thechatplace import sound_events
    from thechatplace.ui.codex_chats import READYING_REFUSAL
    queued, _sent = _building(world, tmp_path, monkeypatch)
    played, results = [], []
    monkeypatch.setattr(world.frame, "_sound", lambda event, *a, **k: played.append(event))
    world.said.clear()
    record = world.frame.store.get(world.owned.cli_session_id, provider="muse")
    world.frame._send_codex_owned(record, "From the conversation", announce_send=False,
                                  restore=False, on_result=lambda queued, error: results.append(queued))
    assert results == [READYING_REFUSAL]
    assert not any(READYING_REFUSAL in text for text in world.said)
    assert sound_events.NOT_SENT in played


def test_attachments_given_back_arent_read_again_on_send(world, tmp_path, monkeypatch):
    """Refused and given back, then sent again: what attaching read is still
    used (#701)."""
    from test_muse_input import png
    from thechatplace.providers import muse_input
    put_in_case(world, "idle")
    first = png(tmp_path / "Screenshot (12).png")
    _attach(world, monkeypatch, [first])
    key = world.frame._attachment_key(world.owned)
    world.frame._clear_attachments(key)
    world.frame._give_back_attachments(key, [str(first)])
    read = []
    real = muse_input.sniffed_type
    monkeypatch.setattr(muse_input, "sniffed_type", lambda path: read.append(path) or real(path))
    monkeypatch.setattr(world.frame, "_codex_work", lambda action, done, **kw: None)
    world.frame.reply_text.SetValue("What is this?")
    world.frame.on_send()
    assert str(first) not in read


def test_remembered_files_go_once_their_chat_has_none_attached(world, tmp_path, monkeypatch):
    """A chat with nothing attached keeps nothing remembered once you attach
    elsewhere; Muse Code chats aren't deleted here, so this is how (#701)."""
    from test_muse_input import png
    put_in_case(world, "idle")
    _attach(world, monkeypatch, [png(tmp_path / "Screenshot (12).png")])
    key = world.frame._attachment_key(world.owned)
    assert key in world.frame._attachment_facts
    world.frame._clear_attachments(key)
    world.frame._add_attachments("muse:another", [str(png(tmp_path / "Other.png"))])
    assert key not in world.frame._attachment_facts


def test_no_attachments_given_means_none_come_back():
    """An empty list is "none", not "the message's own" (#701)."""
    from types import SimpleNamespace
    from test_codex_ui import Window
    from thechatplace.own_store import OwnSession
    from thechatplace.providers.muse_connection import MuseHistoryError
    from thechatplace.providers.muse_input import MuseInput
    w = Window()
    w.record = OwnSession("owned", "My chat", "/workspace", provider="muse", started=True)
    w._open = w.record.to_info()
    w._attachments = {}
    w._closing = True  # no turn monitor in this stand-in window

    def run(action, done, **kw):
        try:
            done(action(), False)
        except Exception as error:  # noqa: BLE001 - the worker's way
            done(str(error), True)

    def not_sent(*args, **kwargs):
        raise MuseHistoryError("Muse Code isn't ready. Nothing was sent.")
    w._codex_work = run
    w.sessions = SimpleNamespace(owned_action=not_sent)
    message = MuseInput("What is this?", attached=["/workspace/shot.png"])
    w._send_codex_owned(w.record, message, attached=[], typed="What is this?")
    assert not w._attachments.get(w._open.key)


# -- the attachment review, thirteenth round (#701) -----------------------------------------

def test_images_the_worker_cant_take_while_closing_are_left_quietly(world, tmp_path, monkeypatch):
    """Closing has begun: nothing is said into a window going away, and no
    held updates are replayed (#701)."""
    from test_muse_input import png
    put_in_case(world, "idle")
    _attach(world, monkeypatch, [png(tmp_path / "Screenshot (12).png")])

    def refuse(*args, **kwargs):
        raise RuntimeError("cannot schedule new futures after shutdown")
    monkeypatch.setattr(world.frame, "_codex_work", refuse)
    delivered = []
    monkeypatch.setattr(world.frame, "_deliver_held", lambda *a: delivered.append(a))
    world.frame._image_stop.set()
    try:
        world.said.clear()
        world.frame.reply_text.SetValue("What is this?")
        world.frame.on_send()
    finally:
        world.frame._image_stop.clear()
    assert world.said == [] and delivered == []
    assert world.owned.key not in world.frame._codex_readying


def test_images_the_worker_cant_take_are_logged_and_said_once(world, tmp_path, monkeypatch):
    """Not closing: the error reaches the log, and "Making the images
    smaller" isn't said just before "Couldn't get them ready" (#701)."""
    from test_muse_input import png
    from thechatplace import codex_diagnostics
    put_in_case(world, "idle")
    big = png(tmp_path / "Screenshot (12).png", size=64)
    _attach(world, monkeypatch, [big])
    from thechatplace.providers import muse_input
    # Over the limit, and one that can be made smaller: it would be said.
    monkeypatch.setattr(muse_input, "MUSE_INPUT_LIMIT", muse_input.MESSAGE_ROOM + 100)
    assert muse_input.will_shrink([str(big)], "What is this?", lambda kind: True)
    logged = []
    monkeypatch.setattr(codex_diagnostics, "record_failure", logged.append)

    def refuse(*args, **kwargs):
        raise RuntimeError("synthetic")
    monkeypatch.setattr(world.frame, "_codex_work", refuse)
    world.said.clear()
    world.frame.reply_text.SetValue("What is this?")
    world.frame.on_send()
    assert logged
    assert not any("Making the images smaller" in text for text in world.said), world.said


# -- the attachment review, fourteenth round (#701) -----------------------------------------

def test_a_readied_message_isnt_sent_to_a_chat_being_deleted(world, tmp_path, monkeypatch):
    queued, sent = _building(world, tmp_path, monkeypatch)
    world.frame._codex_deleting.add(world.owned.key)
    try:
        world.said.clear()
        action, done = queued.pop()
        done(action(), False)
    finally:
        world.frame._codex_deleting.discard(world.owned.key)
    assert not sent
    assert any("wasn't sent" in text for text in world.said), world.said


def test_stop_with_a_turn_running_says_which_attachments_were_left_out(world, tmp_path, monkeypatch):
    """More than a message takes, once given back: named with Stop's own
    words, not dropped unsaid (#701)."""
    from test_muse_input import png
    queued, _sent = _building(world, tmp_path, monkeypatch)
    key = world.frame._attachment_key(world.owned)
    world.frame._attachments[key] = [str(png(tmp_path / f"Extra {n}.png")) for n in range(20)]
    world.frame._muse_runtime[world.owned.cli_session_id] = {"state": "running", "pending": (), "notice": ""}
    monkeypatch.setattr(world.frame, "_codex_work", lambda action, done, **kw: _run_as_worker(action, done))
    world.said.clear()
    world.frame._open = world.owned
    world.frame.on_stop()
    assert any("Not attached" in text for text in world.said), world.said


def test_the_unsaved_warning_goes_with_the_sent_message(world, monkeypatch):
    """One message, so the status line still says it was sent (#701)."""
    from thechatplace.providers.muse import MuseSent
    from thechatplace.ui.codex_chats import MUSE_UNSAVED
    put_in_case(world, "idle")
    monkeypatch.setattr(world.frame, "_codex_work", lambda action, done, **kw: _run_as_worker(action, done))
    real = world.frame.sessions.owned_action
    monkeypatch.setattr(world.frame.sessions, "owned_action",
                        lambda action, record, *a, **k: MuseSent("k", unsaved=True) if action == "send"
                        else real(action, record, *a, **k))
    world.said.clear()
    world.frame.reply_text.SetValue("Synthetic question")
    world.frame.on_send()
    assert MUSE_UNSAVED not in world.said
    assert any(MUSE_UNSAVED in text for text in world.said), world.said


def test_attachments_given_back_after_attaching_elsewhere_arent_read_again(world, tmp_path, monkeypatch):
    """Attaching in another chat while this one's message was readied doesn't
    drop what this one's attaching read (#701)."""
    from test_muse_input import png
    from thechatplace.providers import muse_input
    queued, _sent = _building(world, tmp_path, monkeypatch)
    first = world.frame._codex_readying[world.owned.key]["attached"][0]
    world.frame._add_attachments("muse:another", [str(png(tmp_path / "Other.png"))])
    action, done = queued.pop()
    done("These images are too large for one Muse Code message.", True)
    read = []
    real = muse_input.sniffed_type
    monkeypatch.setattr(muse_input, "sniffed_type", lambda path: read.append(path) or real(path))
    monkeypatch.setattr(world.frame, "_codex_work", lambda action, done, **kw: None)
    world.frame.reply_text.SetValue("What do these show?")
    world.frame.on_send()
    assert first not in read


def test_stop_during_readying_plays_the_not_sent_sound(world, tmp_path, monkeypatch):
    from thechatplace import sound_events
    queued, _sent = _building(world, tmp_path, monkeypatch)
    played = []
    monkeypatch.setattr(world.frame, "_sound", lambda event, *a, **k: played.append(event))
    world.frame._open = world.owned
    world.frame.on_stop()
    assert sound_events.NOT_SENT in played


# -- /compact typed elsewhere: Kelly's December 30 review (#701) --------------------------

class _Box:
    """Express's reply box, as _typed_elsewhere uses it."""

    def __init__(self, value=""):
        self.value = value

    def GetValue(self):
        return self.value

    def SetValue(self, value):
        self.value = value


def _compacts(world, monkeypatch):
    done = []
    monkeypatch.setattr(world.frame, "_muse_compact", lambda info: done.append(info.key))
    return done


def test_compact_sent_on_from_another_chat_is_done_not_sent(world, monkeypatch):
    """Send Reply to Another Chat: /compact on the first line compacts the
    chat, as its reply box would, and what follows goes in front of what was
    already in that box."""
    done = _compacts(world, monkeypatch)
    world.frame.reply_text.SetValue("Synthetic draft")
    typed = world.frame._typed_elsewhere(world.owned, "/compact\nSynthetic rest")
    assert typed.message is None and done == [world.owned.key]
    assert world.frame.reply_text.GetValue() == "Synthetic rest\n\nSynthetic draft"
    assert world.frame.reply_text.GetInsertionPoint() == world.frame.reply_text.GetLastPosition()  # at the end, to type on


def test_compact_typed_in_express_is_done_and_the_rest_stays_there(world, monkeypatch):
    done = _compacts(world, monkeypatch)
    world.frame.reply_text.SetValue("Synthetic draft")
    box = _Box("/compact\nSynthetic rest")
    where = SimpleNamespace(box=box, over=None, skills=None)
    typed = world.frame._typed_elsewhere(world.owned, box.GetValue(), where)
    assert typed.message is None and done == [world.owned.key]
    assert box.GetValue() == "Synthetic rest"
    assert world.frame.reply_text.GetValue() == "Synthetic draft"  # the chat's own box untouched


def test_compact_for_a_chat_not_ready_is_left_as_typed(world, monkeypatch):
    done = _compacts(world, monkeypatch)
    typed = world.frame._typed_elsewhere(world.owned, "/compact", ready=False)
    assert typed.not_ready and done == []


def test_a_plain_message_typed_elsewhere_still_goes_to_muse_code(world, monkeypatch):
    done = _compacts(world, monkeypatch)
    typed = world.frame._typed_elsewhere(world.owned, "Synthetic /compact in a sentence")
    assert typed.message == "Synthetic /compact in a sentence" and done == []
