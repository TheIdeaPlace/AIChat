"""What Orca says as you use The Chat Place (Linux), checked a key at a time.

The Windows counterpart is the sr-test skill, which listens to NVDA in a test
VM. On Linux Orca can run with no desktop at all: a virtual screen (Xvfb), an
accessibility bus and Orca's debug log, which records every string it would
speak ("SPEECH OUTPUT: '...'"). So this needs no person, no sound and no VM,
and runs in CI (#230).

    tools/orca_speech.sh                    run the steps, report, exit 1 on a failure
    tools/orca_speech.sh --record           say what each step spoke, check nothing
    tools/orca_speech.sh --json out.json    and save every step's speech
    tools/orca_speech.sh --keep DIR         and keep Orca's debug log and the app's output

Orca 46 took new objects for dead ones now and then, and said nothing about
them, which failed a different step on each run; tools/orca-customizations.py
puts that right, and the report says how often it did (#579). It also stops
Orca 46 quietly moving its focus into a dialog a key has just opened, which
left the dialog's first control unsaid now and then (#751).

``orca_speech.sh`` makes the session bus, virtual screen and accessibility bus
and then runs ``check`` here. ``check`` starts Orca with a debug log, starts
the app (``serve``) on the visual probe's made-up sessions (``tools/ui_probe.py``,
``tests/fake_env.py``: no real sessions, settings or claude), and presses each
step's keys with xdotool. A step passes when everything it expects was
spoken, in any order, before speech went quiet.

The app's own speech isn't faked, unlike the window tests': announcements go
to Orca as they would for a user, through D-Bus on Orca 49 and later.

Orca runs one copy per user, so on a PC where you use Orca, run this as
another user (the test VM has ``tcptest``). It refuses to start beside an
Orca it didn't start.

Needs: Orca, xdotool, Xvfb, at-spi2-core, dbus and a window manager
(``sudo apt install orca xdotool xvfb at-spi2-core dbus-x11 openbox``), and
``.venv`` (``linuxsetup.sh``).
"""
from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import List, Optional

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent

#: Orca's debug log line for each string it speaks: the text in quotes, then
#: the voice (50) or nothing (older), and the next line's time. The text can
#: run over several lines (a message with line breaks).
_SPOKEN = re.compile(r"SPEECH OUTPUT: '(.*?)'(?:[ \t][^\n]*)?(?:\n(?=\d\d:\d\d:\d\d)|\n?\Z)",
                     re.S)
#: Orca echoing a key you pressed: not what the app said.
_KEY_ECHO = {"tab", "escape", "return", "enter", "down", "up", "left", "right", "space",
             "left control", "right control", "left alt", "right alt", "left shift",
             "right shift", "f1", "f5", "f10", "home", "end"}
#: Quiet this long after a key, and its speech is taken as finished.
SETTLE = 1.2
#: The longest a step waits for what it expects to be said.
STEP_TIMEOUT = 15.0
#: The first step waits for the app to start, which a slow runner takes a while over.
START_TIMEOUT = 60.0
#: Once Orca's debug log has been quiet this long, Orca has handled the events
#: the app sent it, and a key can be pressed (#754). It logs every event it
#: takes off its queue, and while idle only a line about every 1.5 seconds.
#: The app's events reach it within milliseconds.
TRIGGER_QUIET = 0.5
#: What a step's report says when Orca never went quiet before its keys.
UNSETTLED = "Orca hadn't caught up with the app's events when the keys were pressed"
#: What tools/orca-customizations.py writes in Orca's debug log as it loads,
#: and each time it puts right a live object Orca 46 took for dead (#579).
LOADED = "TCP #579: dead objects are asked again"
CORRECTED = "TCP #579: an object Orca had taken for dead answers"
#: What it writes as it loads its other correction, and each time that one
#: acts: Orca 46 had a window for the focus while handling a key, and was kept
#: from quietly moving to the control focused in it, which then went unsaid
#: (#751).
KEY_LOADED = "TCP #751: no quiet move of the focus from a window on a key"
KEY_KEPT = "TCP #751: the focus stays on the window while Orca handles a key"
#: More corrections than this in one step is warned about. Six runs of every
#: step (#605) made 16 to 27 a run, none more than 8 in a step (Backup
#: Schedule), nearly all as a dialog opened: three times that is a real change.
CORRECTIONS_CEILING = 25


@dataclass
class Step:
    name: str
    #: xdotool's names; "hold:ctrl+4" holds one for a second, repeating.
    keys: List[str]
    #: Each must be in what's spoken (case-insensitive), in any order.
    expect: List[str] = field(default_factory=list)
    #: None of these may be.
    refuse: List[str] = field(default_factory=list)
    #: Only with Orca 49 and later, which take announcements from the app
    #: through D-Bus whatever window is active.
    expect_dbus: List[str] = field(default_factory=list)
    #: Only with Orca 50 and later, which say the window's and the list's
    #: name as the app starts; 46 says only the row it lands on.
    expect_50: List[str] = field(default_factory=list)
    #: Something to happen in the app before the keys: "question" has Claude
    #: ask one in the open chat, as a turn would; "copilot" opens a Copilot
    #: chat of the app's own that asks to run a command (``serve`` watches
    #: for them, TRIGGERS).
    trigger: str = ""
    #: Press the keys only once the trigger has finished (``serve`` writes
    #: <name>.done), not straight away, and then, as before every key, once
    #: Orca has caught up (``OrcaLog.wait_idle``), its quiet counted from
    #: then. Not for one that opens a dialog, which finishes only when the
    #: dialog closes.
    after_trigger: bool = False
    #: What NVDA must say instead (tools/nvda_speech.py), when it isn't
    #: ``expect`` plus ``expect_dbus`` (the app's own announcements, which
    #: reach NVDA through its controller client): a role in NVDA's words
    #: ("button", not Orca's "push button"), or [] for a step whose speech is
    #: GTK's and only its keys matter on Windows. Say why beside it.
    expect_nvda: Optional[List[str]] = None
    #: What NVDA mustn't say, when it isn't ``refuse``.
    refuse_nvda: Optional[List[str]] = None
    #: The keys on Windows, where its own controls take different ones: an
    #: open menu that Escape closes back to the menu bar, which takes another
    #: Escape; OK before Cancel; an editable dropdown that's one Tab stop.
    keys_nvda: Optional[List[str]] = None
    #: After the keys, the reply box must hold exactly this, read from the
    #: app (the "reply-text" trigger): typing landing there proves the focus
    #: was there, which speech alone doesn't.
    reply_is: Optional[str] = None
    #: Each must be said exactly once in the step, not twice and not never:
    #: a row read once as the focus lands on it (the session list's Alt+L,
    #: #876, where NVDA read it twice before the list control, #933).
    once: List[str] = field(default_factory=list)
    #: The issue that explains something said twice in a row in this step,
    #: under NVDA; anywhere else that fails the step (tools/nvda_speech.py).
    doubles_ok: str = ""
    #: Which screen readers run the step. A step one of them can't check is
    #: left out of its run only where that leaves the app as the next step
    #: expects (a Tab walk inside a dialog that's closed by Escape after it).
    orca: bool = True
    nvda: bool = True


#: The probe's sessions (tools/ui_probe.py build_world): "Fix the flaky upload
#: test" first, as it needs you, then "Visual probe", the app's own, whose
#: messages are the user's request and Claude's long reply.
#: The Copilot chat "copilot" opens (tools/ui_probe.py s_main_copilot's).
COPILOT_TITLE = "Copilot history preview"
#: The chat just above "Visual probe", which the "above-..." triggers take
#: out of the list and bring back (#954).
NEIGHBOUR = "Fix the flaky upload test"
#: Visual probe's row, not the window's title, which has its name too.
YOUR_ROW = "Visual probe, Claude"

STEPS = [
    Step("start", [], expect=["Fix the flaky upload test", "needs you"]),
    Step("next session", ["Down"], expect=["Visual probe"]),
] + [step for n in range(12) for step in (
    Step(f"open and in {n}", ["Return", "ctrl+2"], expect=["LAST WORDS"],
         refuse=["Make the uploader"], once=["LAST WORDS"], expect_dbus=["Loaded Visual probe"]),
    Step(f"escape {n}", ["Escape"], expect=["Visual probe"]),
    Step(f"up {n}", ["Up"], expect=["Fix the flaky upload test"]),
    Step(f"other {n}", ["Return"], expect=["Messages in Fix the flaky"]),
    Step(f"escape b {n}", ["Escape"], expect=["Fix the flaky upload test"]),
    Step(f"down {n}", ["Down"], expect=["Visual probe"]))]

#: The question "question" asks (STEPS above).
QUESTION = {"questions": [{
    "header": "Linux notes", "question": "How should it read?",
    "options": [{"label": "Keep it as is", "description": "As drafted",
                 "preview": "Linux (preview). The Chat Place now runs on Linux."},
                {"label": "Shorter", "description": "Just the essentials"}]}]}

#: The question "question-checks" asks: one of check boxes (#943).
QUESTION_CHECKS = {"questions": [{
    "header": "Checks", "question": "Which checks should run first?", "multiSelect": True,
    "options": [{"label": "Lint", "description": "Style only"},
                {"label": "Tests", "description": "The whole suite"}]}]}


# -- the app --------------------------------------------------------------------------------

def serve(root: Path) -> int:
    """The app on the probe's made-up sessions, shown and focused, until it's
    closed. Its speech is real, so Orca gets the announcements."""
    if sys.platform != "win32":
        # A crash in GTK or ATK says where, in app.log. Not on Windows: there
        # faulthandler dumps every thread's stack on each first-chance SEH
        # exception, even one COM goes on to handle (0x8001010d, as NVDA asks
        # the window something while the speech thread imports comtypes), and
        # a dump reading a thread's frames as they changed hit an access
        # violation that killed the app in two NVDA runs of three (#936). The
        # app itself never turns it on; the NVDA job keeps Windows Error
        # Reporting's crash dumps instead.
        import faulthandler
        faulthandler.enable()
    global _WORLD
    _WORLD = root
    sys.path.insert(0, str(ROOT))
    sys.path.insert(0, str(ROOT / "tests"))
    sys.path.insert(0, str(HERE))
    import wx
    from thechatplace import speech
    app = wx.App(False)
    import ui_probe

    def patch(target, name, value):
        # fake_env records speech for the window tests; here it must reach Orca.
        if target is speech.speaker and name == "speak":
            return
        setattr(target, name, value)
    env = ui_probe.build_world(root, patch, formatted_view=False)
    frame = ui_probe.build_frame(env)
    frame.SetSize((1000, 720))
    frame.Show()
    frame.Raise()
    frame.session_list.SetFocus()

    def watch(_event):
        # A step's trigger: check writes ROOT/<name>.trigger before its keys.
        for name, action in TRIGGERS.items():
            trigger = root / f"{name}.trigger"
            if trigger.exists():
                trigger.unlink()
                action(frame, env)
                (root / f"{name}.done").write_text("", encoding="utf-8")
    timer = wx.Timer(frame)
    frame.Bind(wx.EVT_TIMER, watch, timer)
    timer.Start(200)
    app.MainLoop()
    return 0


def ask_question(frame, question=None, said="Here's the draft release note for Linux.") -> None:
    """Claude, in the probe's own session (open by then), writes a line and
    asks QUESTION (or ``question``), as a turn reports them
    (tools/ui_probe.py's _waiting)."""
    import fake_env
    from thechatplace.claude_cli import PermissionRequest, TurnEvent
    frame._pending.clear()
    frame._runners["own-1"] = fake_env.FakeRunner([], "", "", None)
    for kind, text in [("text", said), ("tool", "AskUserQuestion")]:
        frame._on_turn_event({"id": "own-1"}, "Visual probe", TurnEvent(kind, text=text))
    request = PermissionRequest("q1", "AskUserQuestion", question or QUESTION, suggestions=[])
    frame._on_turn_event({"id": "own-1"}, "Visual probe",
                         TurnEvent("permission", text=request.summary(), request=request))


_STAND_IN_BOX = []


def real_message_boxes(real: bool) -> None:
    """Real message boxes from now (``real``), or the probe's stand-in back,
    which answers Yes at once so a box is never shown or read. The Answer
    dialog's "Choose an answer" has to be seen and closed by a key (#946)."""
    import wx
    import wx._core
    if real:
        if not _STAND_IN_BOX:
            _STAND_IN_BOX.append(wx.MessageBox)
        wx.MessageBox = wx._core.MessageBox
    elif _STAND_IN_BOX:
        wx.MessageBox = _STAND_IN_BOX.pop()


#: The plan "plan" has Claude send (STEPS above).
PLAN = "Add a note for Linux to the README.\n\n1. Write it.\n2. Run the tests."


def ask_plan(frame) -> None:
    """Claude, in the probe's own session, sends PLAN for approval, as a turn
    in plan mode reports it."""
    import fake_env
    from thechatplace.claude_cli import PermissionRequest, TurnEvent
    frame._pending.clear()
    frame._runners["own-1"] = fake_env.FakeRunner([], "", "", None)
    request = PermissionRequest("p1", "ExitPlanMode", {"plan": PLAN}, suggestions=[])
    frame._on_turn_event({"id": "own-1"}, "Visual probe",
                         TurnEvent("permission", text=request.summary(), request=request))


#: What the "elicitation" trigger's connected tool asks (#468), shaped as
#: Claude Code 2.1.296 sends it.
ELICITATION = {
    "subtype": "elicitation", "mcp_server_name": "trip-planner",
    "message": "Where would you like to go, and for how long?", "mode": "form",
    "requested_schema": {"type": "object", "required": ["city"], "properties": {
        "city": {"type": "string", "title": "City"},
        "pets": {"type": "boolean", "title": "Bringing pets"},
        "budget": {"type": "string", "title": "Budget", "enum": ["low", "high"]}}}}


def ask_elicitation(frame) -> None:
    """A connected tool asks for input in the probe's own session, as a turn
    reports it."""
    import fake_env
    from thechatplace.claude_cli import TurnEvent
    from thechatplace.claude_mcp import elicitation_from
    frame._pending.clear()
    frame._runners["own-1"] = fake_env.FakeRunner([], "", "", None)
    request = elicitation_from("e1", ELICITATION)
    frame._on_turn_event({"id": "own-1"}, "Visual probe",
                         TurnEvent("permission", text=request.summary(), request=request))


def stop_background_task(frame) -> None:
    """The probe's own session's turn, with two background tasks running,
    and Chat, Stop Background Task opened on it (#468)."""
    import wx
    import fake_env
    frame._pending.clear()
    runner = fake_env.FakeRunner([], "", "", None)
    runner.background_entries = [{"task_id": "b1", "description": "Windows build", "since": 0.0},
                                 {"task_id": "b2", "description": "Watch CI", "since": 60.0}]
    runner.background_tasks = ["Windows build", "Watch CI"]
    frame._runners["own-1"] = runner
    frame._update_send_state()
    wx.CallAfter(frame.on_stop_background_task)


def chat_options(frame) -> None:
    """Chat, Chat Settings, Chat Options on the probe's own session, open by
    then (#468, #596). After the timer's call, as the dialog is modal."""
    import wx
    wx.CallAfter(frame.on_chat_options)


def new_session_start_from(frame, in_use: bool = False) -> None:
    """New Session on a made-up repository with a remote (#561): A new
    worktree chosen and a new branch typed, so Start from is on, and the
    focus on Branch, one Tab before it. Opened once the folder is read.
    ``in_use``: main is checked out in a worktree of its own and chosen
    instead (#587), so Branch shows it saying so. The remote also has a
    branch of its own, listed as on origin (#622)."""
    import subprocess
    import tempfile
    import wx
    from thechatplace.ui.dialogs import NewSessionDialog, WORK_IN_WORKTREE
    base = Path(tempfile.mkdtemp(prefix="tcp-orca-"))
    origin, clone = base / "Origin", base / "Clone"
    origin.mkdir()
    author = ["-c", "user.name=probe", "-c", "user.email=probe@example.invalid"]
    for args, folder in ((["init", "-q", "-b", "main"], origin),
                         ([*author, "commit", "-q", "--allow-empty", "-m", "first"], origin),
                         (["branch", "release/next"], origin),
                         (["clone", "-q", str(origin), str(clone)], base),
                         (["checkout", "-q", "-b", "work"], clone)):
        subprocess.run(["git", *args], cwd=folder, check=True, capture_output=True)
    if in_use:
        subprocess.run(["git", "worktree", "add", "-q", str(base / "MainTree"), "main"],
                       cwd=clone, check=True, capture_output=True)
    dialog = NewSessionDialog(frame, str(clone), feedback=frame._feedback)

    def ready(tries=100):
        if not dialog._repo_known and tries:
            wx.CallLater(100, ready, tries - 1)
            return
        dialog.work_in.SetSelection(WORK_IN_WORKTREE)
        # The clone was just made, so no fetch (#622): one finishing later
        # would list Branch again while Orca is reading it.
        dialog._fetches[dialog._repo_for] = None
        dialog._on_work_in()
        if in_use:
            dialog.branch.SetStringSelection("main (in use in another worktree)")
        else:
            dialog.branch.SetValue("fix/orca")
        dialog._sync_start_from()
        dialog.branch.SetFocus()
        frame._modal(dialog)
    wx.CallAfter(ready)


def _codex_dialog(name, frame, env) -> None:
    """Opens one of the probe's Codex dialogs (#467)."""
    import ui_probe
    getattr(ui_probe, name)(frame, env)()


def codex_delete_confirmation(frame, env) -> None:
    """A synthetic chat: exercise only the native confirmation's No path.
    Its message box is real while it's open, as Connected Tools' are: the
    probe's stand-in answers Yes at once, so the confirmation was never shown
    or read (#634 CI). Nothing is sent to Codex even if Yes were pressed."""
    import wx
    import wx._core
    from thechatplace.own_store import OwnSession
    record = OwnSession('orca-delete-preview', 'Codex deletion preview', str(env['tmp']),
                        provider='codex', started=True)
    frame.store.add(record)
    stand_in, work = wx.MessageBox, frame._codex_work
    wx.MessageBox = wx._core.MessageBox
    frame._codex_work = lambda action, done: None
    try:
        frame._delete_codex(record.to_info())
    finally:
        wx.MessageBox, frame._codex_work = stand_in, work
        frame._codex_deleting.discard(record.to_info().key)
        frame.store.remove(record.cli_session_id, provider='codex')


def codex_tools(frame, env, elsewhere: bool = False, empty: bool = False) -> None:
    """Connected Tools for a Codex chat started here (#596), over the window
    without opening a Codex chat in it, so the steps after still have the
    probe's sessions as they were. Its message boxes are real while it's
    open: Delete says, in one, which button makes a copy. ``elsewhere``: a
    chat started elsewhere, whose tools can't be turned off here. ``empty``:
    nothing set up in Codex, only The Chat Place's session tools (#746)."""
    from types import SimpleNamespace
    import wx
    import wx._core
    from thechatplace.providers.codex_tools import CodexTool
    from thechatplace.ui.codex_tools_host import CodexConnectedTools
    from thechatplace.ui.dialogs import ConnectedToolsDialog
    host = CodexConnectedTools(frame, SimpleNamespace(cli_session_id="codex-orca", is_own=False,
                                                      title="Codex review"))
    host.record = SimpleNamespace(cli_session_id="codex-orca", provider_options={})
    host.can_turn_off = not elsewhere
    row = (CodexTool("ccd_session_mgmt", "connected", off_for_chat=False, is_session_tools=True) if empty
           else CodexTool("project-notes", "connected", ("find_notes",), False))
    host.load = lambda done: done([row], "")
    stand_in = wx.MessageBox
    wx.MessageBox = wx._core.MessageBox
    try:
        frame._modal(ConnectedToolsDialog(frame, "Codex review", host))
    finally:
        wx.MessageBox = stand_in


def copilot_chat(frame, env) -> None:
    """A Copilot chat of the app's own (tools/ui_probe.py's made-up Copilot
    session), open in agent mode, with npm run lint allowed for it and Copilot
    asking to run npm test, as copilot_runtime reports a request. Copilot is a
    stand-in: nothing is run. The Chat Place's own record of the commands
    allowed for a chat (in the made-up app data folder) is real, so Allow for
    This Chat keeps npm test and Chat Permissions lists it."""
    import dataclasses
    from types import SimpleNamespace
    import wx
    import fake_env
    import ui_probe
    from thechatplace.own_store import OwnSession
    from thechatplace.providers import copilot_auto_store
    from thechatplace.providers.copilot_runtime import AGENT_MODE, CopilotChatState
    from thechatplace.sessions import IDLE, NEEDS_YOU, WORKING

    # The real message box from here on (these steps are last): the probe's
    # stand-in answers Yes at once, so Auto's warning would never be shown
    # or read, and Return couldn't take its default, No.
    import wx._core
    wx.MessageBox = wx._core.MessageBox
    # Opening it moves the focus to its messages, which Orca says.
    frame.session_list.SetFocus()
    ui_probe.s_main_copilot(frame, env, title=COPILOT_TITLE)
    info = frame._open
    native = info.cli_session_id
    record = OwnSession(native, info.title, info.cwd, provider="copilot", started=True)
    frame.store.add(record)
    copilot_auto_store.add(native, "npm run lint")
    request = ui_probe._copilot_request({
        "toolCallId": "call-1", "kind": "execute", "title": "Run the tests",
        "rawInput": {"command": "npm test",
                     "commands": [{"identifier": "npm test", "readOnly": False}]}})
    now = {"state": CopilotChatState(native, IDLE, "1", "completed", mode=AGENT_MODE)}
    allowed = set()

    def answer(_native, _request_id, _choice):
        # Copilot goes on with its turn, the request answered.
        now["state"] = dataclasses.replace(now["state"], state=WORKING, requests=())
        wx.CallAfter(frame._on_owned_update, "copilot", now["state"])

    def keep_allowed(_native, commands):
        allowed.clear()
        allowed.update(commands)

    # Warned about once, as if another chat then finished.
    warnings = ["1 other Copilot chat is running a turn or a program. Restarting Copilot ends "
                "them, and what they were doing isn't picked up again. Restart it anyway?"]

    frame.sessions._providers["copilot"].runtime = SimpleNamespace(
        known=lambda: [(native, info.cwd)], snapshot=lambda _native: now["state"],
        ready=lambda _native: True, adopt=lambda _native: None,
        prepare=lambda _native, _cwd: None, close=lambda: None,
        chat_candidate=lambda _native, _request_id: request.command,
        allowed_here=lambda _native: set(allowed), keep_allowed=keep_allowed, answer=answer,
        set_mode=lambda _native, mode: mode, set_auto=lambda _native, on: None,
        restart_warning=lambda _native: warnings.pop() if warnings else "",
        restart=lambda: True)
    frame._codex_states[info.key] = now["state"]
    frame.open_session(dataclasses.replace(record.to_info(), state=IDLE))
    fake_env.pump(lambda: frame._chat_loaded and not frame._reader_busy
                  and not frame._codex_preparing, timeout=10)
    # The row is the app's own from the next refresh (as
    # ui_probe.s_main_copilot_owned), which the Session and Chat menus' items go by.
    frame.refresh_sessions(force=True)
    fake_env.pump(lambda: not frame._snapshot_busy and frame._pending_refresh is None,
                  timeout=10)
    # Opened twice and refreshed, the messages were filled three times in
    # half a second with the focus in them, which no one opening a chat
    # does: Orca was often still on a row already replaced, and read none
    # (#579). So the focus goes there again now that they're settled, as
    # Ctrl+2 would, and Copilot asks in a step of its own ("copilot-asks").
    frame.session_list.SetFocus()
    fake_env.pump(lambda: False, timeout=0.3)
    frame.focus_messages()

    def asks():
        now["state"] = dataclasses.replace(now["state"], state=NEEDS_YOU, turn_id="2",
                                           outcome="inProgress", requests=(request,))
        frame._on_owned_update("copilot", now["state"])
    env["copilot_asks"] = asks


def refresh(frame) -> None:
    """The session list refreshed, as its timer does, wherever the focus is,
    and finished before the step's keys (#579): the messages, updated in
    place, must keep the row Orca is on."""
    import fake_env
    frame.refresh_sessions(force=True)
    fake_env.pump(lambda: not frame._snapshot_busy and frame._pending_refresh is None,
                  timeout=10)


def turn(frame, running: bool) -> None:
    """The open chat's turn started or over, as the session list's next read
    finds it: its status only, with nothing said for the turn itself, so
    anything a step hears is the list's."""
    import fake_env
    before = list(frame.session_list.GetStrings())
    session = frame._open_claude_id()
    if running:
        frame._runners[session] = fake_env.FakeRunner([], "", "", None)
    else:
        frame._runners.pop(session, None)
    frame.refresh_sessions()
    fake_env.pump(lambda: not frame._snapshot_busy and frame._pending_refresh is None,
                  timeout=10)
    if list(frame.session_list.GetStrings()) == before:
        raise RuntimeError("the turn didn't change the session list's rows")


#: What lets the chats held by "slow-load" be read, and the real reader.
_SLOW = {}


def slow_load(frame, slow: bool) -> None:
    """Chats take as long to read as the test says (#954): with ``slow``, no
    chat opened is read until the "slow-load-done" trigger."""
    import threading
    if not slow:
        frame.sessions.open_reader = _SLOW.pop("real")
        _SLOW.pop("gate").set()
        return
    gate, real = threading.Event(), frame.sessions.open_reader
    _SLOW.update(gate=gate, real=real)

    def open_reader(info):
        gate.wait(60)
        return real(info)
    frame.sessions.open_reader = open_reader


def agent_conversation(frame, env, there: bool) -> None:
    """The probe's agent conversation in the list, or, once it's been
    deleted, its members' chats out of it again."""
    import fake_env
    import ui_probe
    if there:
        ui_probe._agents_world(frame, env, pending=False)
    else:
        for native in ("probe-builder", "probe-review"):
            frame.store.remove(native)
        frame.refresh_sessions()
    fake_env.pump(lambda: not frame._snapshot_busy and frame._pending_refresh is None,
                  timeout=10)


def usage_credits(frame) -> None:
    """"Use usage credits?" (#722), asked as Send asks it, through the app's
    own ``_ask_overage``, then its answer said ("credits", "model" or
    "cancel"), so a step can check which button a key pressed."""
    answer = frame._ask_overage("Visual probe", "fable")
    frame._say(f"Usage credits answer: {answer}", force=True)


#: The neighbour's key, kept as it's hidden.
_ABOVE = {}


def above(frame, there: bool, yours_working: bool = False,
          soon: bool = True) -> None:
    """NEIGHBOUR out of the session list (hidden) or back in, and with
    ``yours_working``, Visual probe's row changed too (a turn running or
    not, the other way round from now, until it comes back), as the list's
    next read finds them (#954). ``soon``: about 0.6 s
    from now, so under a menu the step's keys open; else now, read before
    the step's keys."""
    import fake_env
    import wx

    def change():
        sessions = {info.title: info for info in frame._snapshot.sessions}
        if NEIGHBOUR in sessions:
            _ABOVE["key"] = sessions[NEIGHBOUR].key
        if there:
            frame.hidden.show(_ABOVE["key"])
        else:
            frame.hidden.hide(_ABOVE["key"])
        session = sessions["Visual probe"].cli_session_id
        if yours_working:
            # Its status the other way round, put back as NEIGHBOUR comes back.
            _ABOVE["runner"] = frame._runners.pop(session, None)
            if _ABOVE["runner"] is None:
                frame._runners[session] = fake_env.FakeRunner([], "", "", None)
        elif there and "runner" in _ABOVE:
            runner = _ABOVE.pop("runner")
            if runner is None:
                frame._runners.pop(session, None)
            else:
                frame._runners[session] = runner
        # Re-sorted, as F5 does: a list with the focus keeps its order
        # otherwise, and the chat would come back last, not above yours.
        # Not forced: that says the totals.
        frame.refresh_sessions(resort=True)
    if soon:
        wx.CallLater(600, change)
        return
    change()
    fake_env.pump(lambda: not frame._snapshot_busy and frame._pending_refresh is None,
                  timeout=10)


def grow_reply(frame, on: bool) -> None:
    """The open chat's last message, a reply being written, grows by a few
    pieces, each as a read of its history brings it; or is as it was."""
    import dataclasses
    message = frame._chat_messages[-1]
    if on:
        _GROWN["was"] = message
        frame._chat_still_writing = lambda: True
        for piece in ("One more thing.", "I counted", "the pineapples."):
            message = dataclasses.replace(message, text=f"{message.text}\n\n{piece}")
            frame._chat_messages[-1] = message
            frame._rebuild_chat_list()
        return
    del frame._chat_still_writing
    frame._chat_messages[-1] = _GROWN.pop("was")
    frame._rebuild_chat_list()


#: The reply before ``grow_reply``.
_GROWN: dict = {}


def express(frame, on: bool) -> None:
    """Express (#737) on or off, as View, Express does, and on, the chats'
    latest replies read before the step's keys."""
    import fake_env
    frame._express_set(on)
    fake_env.pump(lambda: not frame._snapshot_busy and frame._pending_refresh is None,
                  timeout=10)


def express_ages(frame) -> None:
    """Every chat in Express two hours older, about 0.6 s from now, under the
    menu the step's keys open, as a minute going by changes their rows."""
    import wx
    from unittest import mock
    from thechatplace import express as rows
    real = rows.row_text

    def change():
        with mock.patch.object(rows, "row_text", lambda row, fields, now, **how: real(
                row, fields, now + 2 * 60 * 60 * 1000, **how)):
            frame._express_fill()
    wx.CallLater(600, change)


def restore_express_chat(frame, env):
    """Restore the fixture chat hidden by Delete before the next session-list steps."""
    real_message_boxes(False)
    frame.hidden.show("local_a")
    frame._refresh_list_in_place()


def suggestion(frame) -> None:
    """The open chat's last reply came with a suggested next message (#474)."""
    frame._suggestions[frame._open_claude_id()] = "Write the script"
    frame._place_suggestion(sound=False)


def suggestion_done(frame) -> None:
    """Put things back as they were before ``suggestion``: no draft, no
    suggestion, and the focus on the message it started from."""
    frame._suggestions.clear()
    frame.reply_text.ChangeValue("")
    frame.chat_list.SetFocus()


#: The world ``serve`` is running on, for triggers that write a file back.
_WORLD: Optional[Path] = None


def reply_text(frame) -> None:
    """The reply box's text, written for a step's ``reply_is`` to read."""
    (_WORLD / "reply-text.value").write_text(frame.reply_text.GetValue(), encoding="utf-8")


def read_reply(world: Path) -> Optional[str]:
    """What's in the reply box now, asked of ``serve`` through its trigger,
    or None if it didn't answer within the step timeout."""
    value, done = world / "reply-text.value", world / "reply-text.done"
    value.unlink(missing_ok=True)
    done.unlink(missing_ok=True)
    (world / "reply-text.trigger").write_text("", encoding="utf-8")
    end = time.time() + STEP_TIMEOUT
    while not done.exists() and time.time() < end:
        time.sleep(0.1)
    return value.read_text("utf-8") if value.exists() else None


def filter_needs(frame, on: bool) -> None:
    """The list narrowed to chats that need you (on), or every chat but
    archived and hidden (off), as Filter Sessions and Clear Filter leave it,
    without saying anything: the step's F5 says it (#908)."""
    from thechatplace import session_filter as sf
    frame._apply_filter(sf.DEFAULT.with_cleared(sf.STATUS, {"working", "idle"}) if on
                        else sf.DEFAULT)


#: What each step's trigger does in ``serve`` (Step.trigger).
TRIGGERS = {
    "reply-text": lambda frame, env: reply_text(frame),
    "filter-needs": lambda frame, env: filter_needs(frame, True),
    "filter-clear": lambda frame, env: filter_needs(frame, False),
    "agent-members-own": lambda frame, env: _codex_dialog("d_agent_members_own", frame, env),
    "suggestion": lambda frame, env: suggestion(frame),
    "suggestion-done": lambda frame, env: suggestion_done(frame),
    'local-file-links': lambda frame, env: _codex_dialog('d_local_file_links', frame, env),
    'openai-unpriced-confirm': lambda frame, env: _codex_dialog('d_openai_unpriced', frame, env),
    "usage-credits": lambda frame, env: usage_credits(frame),
    "question": lambda frame, env: ask_question(frame),
    "real-boxes": lambda frame, env: real_message_boxes(True),
    "stand-in-boxes": lambda frame, env: real_message_boxes(False),
    "question-checks": lambda frame, env: ask_question(
        frame, QUESTION_CHECKS, said="Before the release, some checks."),
    "elicitation": lambda frame, env: ask_elicitation(frame),
    "background": lambda frame, env: stop_background_task(frame),
    "codex-change-mode": lambda frame, env: _codex_dialog("d_codex_mode", frame, env),
    "codex-change-mode-plan": lambda frame, env: _codex_dialog("d_codex_mode_plan", frame, env),
    "codex-chat-options": lambda frame, env: _codex_dialog("d_codex_chat_options", frame, env),
    "chat-options": lambda frame, env: chat_options(frame),
    "sounds": lambda frame, env: frame.on_sounds(),
    "start-from": lambda frame, env: new_session_start_from(frame),
    "branch-in-use": lambda frame, env: new_session_start_from(frame, in_use=True),
    "codex-commands": lambda frame, env: _codex_dialog("d_codex_commands", frame, env),
    "codex-aside": lambda frame, env: _codex_dialog("d_codex_aside", frame, env),
    "codex-tools": codex_tools,
    "codex-tools-elsewhere": lambda frame, env: codex_tools(frame, env, elsewhere=True),
    "codex-tools-empty": lambda frame, env: codex_tools(frame, env, empty=True),
    "find-all": lambda frame, env: _codex_dialog("d_find_all", frame, env),
    "plan": lambda frame, env: ask_plan(frame),
    "codex-delete": codex_delete_confirmation,
    "copilot": copilot_chat,
    "copilot-asks": lambda frame, env: env.pop("copilot_asks")(),
    "refresh": lambda frame, env: refresh(frame),
    "turn-starts": lambda frame, env: turn(frame, True),
    "turn-ends": lambda frame, env: turn(frame, False),
    "slow-load": lambda frame, env: slow_load(frame, True),
    "slow-load-done": lambda frame, env: slow_load(frame, False),
    "agents": lambda frame, env: agent_conversation(frame, env, True),
    "agents-gone": lambda frame, env: agent_conversation(frame, env, False),
    "express-on": lambda frame, env: express(frame, True),
    "express-ages-soon": lambda frame, env: express_ages(frame),
    "above-goes-soon": lambda frame, env: above(frame, False),
    "above-goes-yours-changes-soon": lambda frame, env: above(frame, False, yours_working=True),
    "above-comes-soon": lambda frame, env: above(frame, True),
    "above-comes": lambda frame, env: above(frame, True, soon=False),
    "restore-express-chat": restore_express_chat,
    "reply-grows": lambda frame, env: grow_reply(frame, True),
    "reply-as-it-was": lambda frame, env: grow_reply(frame, False),
    "express-off": lambda frame, env: express(frame, False),
}


# -- Orca -----------------------------------------------------------------------------------

class OrcaLog:
    """What Orca spoke, read from its debug log as it grows."""

    def __init__(self, path: Path):
        self.path = path
        self.offset = 0

    def size(self) -> int:
        return self.path.stat().st_size if self.path.exists() else 0

    def mark(self) -> None:
        self.offset = self.size()

    def count_since(self, offset: int, needle: str) -> int:
        """How many times ``needle`` is in the log after ``offset``."""
        if not self.path.exists():
            return 0
        with self.path.open("rb") as log:
            log.seek(offset)
            return log.read().decode("utf-8", "replace").count(needle)

    def since_mark(self) -> List[str]:
        if not self.path.exists():
            return []
        with self.path.open("rb") as log:
            log.seek(self.offset)
            text = log.read().decode("utf-8", "replace")
        return [m.group(1) for m in _SPOKEN.finditer(text)]

    def wait_quiet(self, done, timeout: float = STEP_TIMEOUT,
                   settle: float = SETTLE) -> List[str]:
        """Speech since the mark, once ``done(speech)`` and Orca has been quiet
        for ``settle`` seconds, or at ``timeout``. Waiting for what a step
        expects, rather than for the first quiet, lets a slow runner take its
        time without the speech landing in the next step."""
        end = time.time() + timeout
        seen, quiet_since = [], time.time()
        while time.time() < end:
            now = self.since_mark()
            if len(now) != len(seen):
                seen, quiet_since = now, time.time()
            elif time.time() - quiet_since >= settle and done(seen):
                break
            time.sleep(0.1)
        return seen

    def modified(self) -> float:
        return self.path.stat().st_mtime if self.path.exists() else 0.0

    def wait_idle(self, quiet: float = TRIGGER_QUIET, timeout: float = STEP_TIMEOUT,
                  from_now: bool = True, clock=time.monotonic, sleep=time.sleep,
                  wall=time.time) -> bool:
        """Wait until the log hasn't grown for ``quiet`` seconds: Orca has
        taken every event the app sent before now off its queue. True then,
        False at ``timeout``. ``from_now``: the quiet is counted from now,
        for events that may still be on their way; otherwise from the log's
        last change, so an Orca already quiet doesn't wait at all.

        Orca 46 handles events in turn, and a key ahead of the ones before
        it. A text box's caret move, made while the box wasn't focused but
        handled after a Tab had focused it, made Orca take the box for its
        focus quietly (default.onCaretMoved asks whether the box is focused
        now, not when it moved), so the box's own focus event was then
        ignored and the box went unsaid (#754)."""
        end = clock() + timeout
        size = self.size()
        # The log's age is read once, against the wall clock its time is
        # kept in; the waiting itself is timed on ``clock``, which a change
        # to the system's time can't stretch.
        age = 0.0 if from_now else max(0.0, wall() - self.modified())
        since = clock() - age
        while True:
            if clock() - since >= quiet:
                return True
            if clock() >= end:
                return False
            sleep(0.05)
            now = self.size()
            if now != size:
                size, since = now, clock()


def orca_version() -> tuple:
    out = subprocess.run(["orca", "--version"], capture_output=True, text=True).stdout
    match = re.search(r"(\d+)\.(\d+)", out)
    return (int(match.group(1)), int(match.group(2))) if match else (0, 0)


def _our_orcas() -> List[int]:
    out = subprocess.run(["pgrep", "-u", str(os.getuid()), "-x", "orca"],
                         capture_output=True, text=True).stdout
    return [int(p) for p in out.split()]


def start_orca(log_path: Path) -> subprocess.Popen:
    if _our_orcas():
        raise SystemExit("Orca is already running as this user. Run this as another user "
                         "(the test VM has tcptest), so it can't take over your Orca.")
    out = log_path.with_name(log_path.name + ".out")
    orca = subprocess.Popen(["orca", "--debug-file", str(log_path)],
                            stdout=open(out, "w"), stderr=subprocess.STDOUT)
    end = time.time() + 30
    while time.time() < end:
        if log_path.exists() and "SPEECH OUTPUT" in log_path.read_text("utf-8", "replace"):
            return orca
        time.sleep(0.2)
    orca.kill()
    said = out.read_text("utf-8", "replace").strip()[-2000:]
    raise SystemExit("Orca didn't start speaking within 30 seconds. Is the accessibility "
                     "bus running? (orca_speech.sh starts one.)"
                     + (f"\nOrca said:\n{said}" if said else ""))


#: Keys xdotool can't send as themselves: it picked F10's Ctrl+Alt level
#: (switch to virtual terminal 10) on Ubuntu's keyboard map, so Orca heard
#: "left alt" and the app nothing. AT-SPI sends these by key code instead.
_KEYCODE_KEYS = {"F1", "F10"}


def _keycode(name: str) -> int:
    out = subprocess.run(["xmodmap", "-pke"], capture_output=True, text=True).stdout
    for line in out.splitlines():
        parts = line.split()
        if len(parts) > 3 and parts[3] == name:
            return int(parts[1])
    raise SystemExit(f"{name} isn't on this display's keyboard map")


def press(keys: List[str]) -> None:
    for key in keys:
        if key in _KEYCODE_KEYS:
            # The system Python, which has PyGObject; .venv may not.
            subprocess.run(["/usr/bin/python3", "-c",
                            "import sys, gi; gi.require_version('Atspi', '2.0'); "
                            "from gi.repository import Atspi; "
                            "Atspi.generate_keyboard_event(int(sys.argv[1]), None, "
                            "Atspi.KeySynthType.PRESSRELEASE)", str(_keycode(key))],
                           check=True)
        elif key.startswith("hold:"):
            held = key[len("hold:"):]
            subprocess.run(["xdotool", "keydown", held], check=True)
            try:
                time.sleep(1.2)  # X starts repeating after about two thirds of a second
            finally:
                subprocess.run(["xdotool", "keyup", held], check=True)
        else:
            subprocess.run(["xdotool", "key", key], check=True)
        time.sleep(0.3)


# -- the check ------------------------------------------------------------------------------

#: Reported as missing when a step's trigger failed or never ended: a step
#: that only refuses speech would otherwise pass with nothing having happened.
UNFINISHED = "(the step's trigger didn't finish; see the app's output)"


def said_count(needle: str, spoken: List[str]) -> int:
    """How many times ``needle`` was said in ``spoken`` (whitespace collapsed,
    case ignored), for ``Step.once``."""
    text = " ".join(" ".join(spoken).split()).casefold()
    return text.count(" ".join(needle.split()).casefold())


def not_once(step: "Step", spoken: List[str]) -> List[str]:
    """``step.once``'s phrases not said exactly once, each with its count."""
    return [f"{phrase!r} said {said_count(phrase, spoken)} times"
            for phrase in step.once if said_count(phrase, spoken) != 1]


def _found(needle: str, spoken: List[str]) -> bool:
    # Whitespace collapsed: a wrapped paragraph's label (WrappingText) has
    # line breaks wherever the font put them, which mustn't split a phrase.
    text = " ".join(" ".join(spoken).split()).casefold()
    return " ".join(needle.split()).casefold() in text


def run_steps(log: OrcaLog, steps: List[Step], version: tuple, record: bool,
              world: Path) -> List[dict]:
    results = []
    for index, step in enumerate(steps):
        expect = (step.expect + (step.expect_dbus if version >= (49, 0) else [])
                  + (step.expect_50 if version >= (50, 0) else []))

        def done(spoken, expect=expect):
            said = [s for s in spoken if s.casefold().rstrip(".") not in _KEY_ECHO]
            if expect and not record:
                return all(_found(e, said) for e in expect)
            return bool(spoken)
        if step.keys or step.trigger:
            log.mark()
        # The first step's speech is the app starting, from the mark made
        # before it was started.
        started, before = time.time(), log.size()
        settled = finished = True
        if step.trigger:
            done_file = world / f"{step.trigger}.done"
            done_file.unlink(missing_ok=True)
            (world / f"{step.trigger}.trigger").write_text("", encoding="utf-8")
            end = time.time() + STEP_TIMEOUT
            while step.after_trigger and not done_file.exists() and time.time() < end:
                time.sleep(0.1)
            finished = not step.after_trigger or done_file.exists()
        if step.keys:
            # No key until Orca has caught up with the app's events, as
            # anyone would have heard them by then (#754). After a trigger,
            # the quiet is counted from now, since its events may not have
            # reached Orca yet; otherwise from the log's last line, so an
            # Orca already quiet costs nothing.
            settled = log.wait_idle(from_now=step.after_trigger)
        press(step.keys)
        spoken = log.wait_quiet(done, timeout=START_TIMEOUT if index == 0 else STEP_TIMEOUT)
        reply = read_reply(world) if step.reply_is is not None else None
        took = time.time() - started
        said = [s for s in spoken if s.casefold().rstrip(".") not in _KEY_ECHO]
        missing = [] if record else [e for e in expect if not _found(e, said)]
        if not finished and not record:
            missing.append(UNFINISHED)
        refused = [] if record else [r for r in step.refuse if _found(r, said)]
        refused += [] if record else not_once(step, said)
        reply_ok = record or step.reply_is is None or reply == step.reply_is
        results.append({"step": step.name, "keys": step.keys, "spoken": said, "heard": spoken,
                         "missing": missing, "refused": refused,
                         "reply": reply, "reply_expected": step.reply_is,
                         # Keys pressed before Orca caught up prove nothing
                         # either way, so the step fails, saying why.
                         "passed": (not missing and not refused and reply_ok
                                    and (settled or record)),
                         "started": time.strftime("%H:%M:%S", time.localtime(started)),
                         "seconds": round(took, 1),
                         "corrected": log.count_since(before, CORRECTED),
                         "focus_kept": log.count_since(before, KEY_KEPT),
                         "settled": settled})
        # As it goes: a job that runs out of time keeps no report at the end.
        # The time it started finds the step in Orca's debug log (--keep).
        print(f"{index + 1}/{len(steps)} {'ok' if results[-1]['passed'] else 'FAIL'} "
              f"[{results[-1]['started']}, {took:.1f}s] "
              f"{step.name}: {' | '.join(said)[:200] or '(nothing)'}"
              + ("" if settled else f" ({UNSETTLED})"), flush=True)
    return results


def report(results: List[dict], version: tuple, record: bool) -> str:
    lines = [f"Orca {version[0]}.{version[1]}: what The Chat Place said, step by step", ""]
    for r in results:
        mark = "    " if record else ("ok  " if r["passed"] else "FAIL")
        keys = " ".join(r["keys"]) or "(start)"
        lines.append(f"{mark} {r['step']} [{keys}]: {' | '.join(r['spoken']) or '(nothing)'}")
        for m in r["missing"]:
            lines.append(f"       not said: {m!r}")
        for m in r["refused"]:
            lines.append(f"       said, and shouldn't be: {m!r}")
        if r.get("reply_expected") is not None and r.get("reply") != r["reply_expected"]:
            lines.append(f"       the reply box holds {r.get('reply')!r}, "
                         f"not {r['reply_expected']!r}: the keys didn't land there")
        if not r.get("settled", True):
            lines.append(f"       {UNSETTLED}")
    if not record:
        failed = sum(not r["passed"] for r in results)
        lines += ["", f"{len(results) - failed} of {len(results)} steps passed."]
    return "\n".join(lines)


def orca_corrections(text: str, results: List[dict],
                     ceiling: int = CORRECTIONS_CEILING) -> List[str]:
    """What tools/orca-customizations.py did in this run (Orca's debug log,
    ``text``): how often Orca 46 took a live object for dead and was put
    right, step by step, with a warning for any step over ``ceiling``, so a
    change that makes many more of them shows (#579)."""
    if LOADED not in text:
        return ["Orca's dead objects weren't corrected: newer Orca checks them itself, and "
                "Orca 46 needs tools/orca-customizations.py to have loaded."]
    lines = [f"Orca took a live object for dead {text.count(CORRECTED)} times, and was put "
             "right each time (tools/orca-customizations.py, #579). By step:"]
    for r in results:
        count = r.get("corrected", 0)
        if count:
            lines.append(f"  {count:5}  {r['step']}")
        if count > ceiling:
            lines.append(f"::warning::{r['step']}: Orca took {count} live objects for dead, "
                         f"more than the {ceiling} any step took in testing (#579). Did the "
                         "app start replacing more of its rows or windows?")
    return lines


def key_focus_kept(text: str, results: List[dict]) -> List[str]:
    """How often tools/orca-customizations.py kept Orca 46 from quietly
    moving its focus from a window to the control in it while handling a key
    (#751), and the failed steps it did so in. Most of its acts are Escape or
    Return closing a dialog, harmless either way, so a failed step named here
    is worth a look in Orca's log, not proof of this."""
    if KEY_LOADED not in text:
        return ["Orca's quiet focus moves on a key weren't stopped: later Orca doesn't make "
                "them, and Orca 46 needs tools/orca-customizations.py to have loaded."]
    lines = [f"Orca had a window for the focus while handling a key {text.count(KEY_KEPT)} "
             "times, and was kept from moving quietly to the control in it "
             "(tools/orca-customizations.py, #751)."]
    lines += [f"  {r['focus_kept']:5}  {r['step']} (failed)" for r in results
              if r.get("focus_kept") and not r.get("passed", True)]
    return lines


def check(args) -> int:
    for tool in ("orca", "xdotool"):
        if not shutil.which(tool):
            raise SystemExit(f"{tool} isn't installed (see this file's docstring).")
    if not os.environ.get("DISPLAY"):
        raise SystemExit("No display: run this through tools/orca_speech.sh.")
    work = Path(tempfile.mkdtemp(prefix="tcp-orca-"))
    # With --keep, the logs are written there from the start, so a run that
    # fails, crashes or runs out of time still leaves them.
    logs = Path(args.keep).resolve() if args.keep else work
    logs.mkdir(parents=True, exist_ok=True)
    log_path = Path(args.orca_log) if args.orca_log else logs / "orca-debug.log"
    app_log = logs / "app.log"
    version = orca_version()
    orca = start_orca(log_path)
    log = OrcaLog(log_path)
    log.mark()
    app = subprocess.Popen([sys.executable, str(Path(__file__)), "serve", "--root",
                            str(work / "world")], cwd=str(ROOT),
                           stdout=open(app_log, "w"), stderr=subprocess.STDOUT)
    try:
        results = run_steps(log, [s for s in STEPS if s.orca], version, record=args.record,
                            world=work / "world")
    finally:
        app.terminate()
        try:
            app.wait(10)
        except subprocess.TimeoutExpired:
            app.kill()
        orca.terminate()
        try:
            orca.wait(10)
        except subprocess.TimeoutExpired:
            orca.kill()
    text = report(results, version, args.record)
    print(text)
    debug_text = log_path.read_text("utf-8", "replace") if log_path.exists() else ""
    print("\n".join(orca_corrections(debug_text, results)))
    print("\n".join(key_focus_kept(debug_text, results)))
    if args.json:
        Path(args.json).write_text(json.dumps({"orca": list(version), "steps": results},
                                              indent=2), encoding="utf-8")
    if app.returncode not in (0, None, -15) and not args.record:
        print(f"\nThe app exited with {app.returncode}; its output is in {app_log}")
        # On a runner the file is gone with the job, so the end of it goes here.
        log = app_log.read_text(encoding="utf-8", errors="replace").splitlines()
        kept = [line for line in log if "-CRITICAL **" not in line and line.strip()]
        print("\n".join(kept[-60:]))
    return 0 if args.record or all(r["passed"] for r in results) else 1


def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    sub = parser.add_subparsers(dest="command", required=True)
    s = sub.add_parser("serve", help="run the app on made-up sessions (check starts it)")
    s.add_argument("--root", required=True)
    c = sub.add_parser("check", help="run the steps against Orca")
    c.add_argument("--record", action="store_true", help="report what was said, check nothing")
    c.add_argument("--json", help="save every step's speech here")
    c.add_argument("--orca-log", help="Orca's debug log (default: a temporary file)")
    c.add_argument("--keep", help="write Orca's debug log and the app's output here")
    args = parser.parse_args(argv)
    if args.command == "serve":
        return serve(Path(args.root))
    return check(args)


if __name__ == "__main__":
    sys.exit(main())
