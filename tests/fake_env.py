"""A made-up world for the window to run in: every path, the clipboard,
speech, sign-in, notifications and the web view replaced, so nothing touches
the real %APPDATA%, the real claude, the desktop app's files or the speakers.

Shared by the hidden-window tests (``test_ui_hidden.py``'s ``env`` fixture)
and the visual probe (``tools/ui_probe.py``, #155), so what the probe shows
is the window the tests check. ``patch`` is pytest's
``monkeypatch.setattr`` in the tests, and the built-in ``setattr`` in the probe.
"""
import json
import os
import time
from pathlib import Path

import wx

from thechatplace import platform_paths, speech

import yes_no_stand_in
from records import lines

FAKE_COMMANDS = [
    {"name": "blog-publish", "description": "Publish a post to the blog", "argumentHint": ""},
    {"name": "compact", "description": "Clear history but keep a summary", "builtin": True,
     "argumentHint": "<optional instructions>"},
    {"name": "context", "description": "Show what's using the context", "builtin": True},
]


#: A folder's connected tools as mcp_status answers (#468), made up.
FAKE_MCP_SERVERS = [
    {"name": "claude.ai Microsoft Learn", "status": "connected", "scope": "claudeai",
     "source": "claudeai", "tools": [{"name": "microsoft_docs_search"},
                                     {"name": "microsoft_docs_fetch"},
                                     {"name": "microsoft_code_sample_search"}]},
    {"name": "claude.ai Morningstar", "status": "needs-auth", "scope": "claudeai",
     "source": "claudeai"},
    {"name": "github", "status": "failed", "scope": "user", "source": "user",
     "error": "Connection closed"},
    {"name": "plugin:probe-tools:notes", "status": "connected", "scope": "dynamic",
     "source": "plugin", "tools": [{"name": "add_note"}]},
]


def fake_chat_choices():
    """A folder's agents and output styles, as Claude Code lists them (#468)."""
    from thechatplace.chat_options import choices_from_init
    return choices_from_init({
        "agents": [{"name": "code-reviewer", "description": "Independent review of a change.",
                    "model": "opus"},
                   {"name": "Explore", "description": "Read-only search agent."}],
        "available_output_styles": ["default", "Concise", "Explanatory"],
        "output_style": "default"})


class RecordingPlayer:
    """Stands in for app-kit's SoundPlayer, so no test or probe ever makes a sound."""

    def __init__(self, played, previews, stops):
        self.played, self.previews, self.stops = played, previews, stops

    def play(self, path, *, key=None, priority="normal", volume=1.0, fallback=None):
        self.played.append(key)
        self.last = dict(path=path, key=key, priority=priority, volume=volume, fallback=fallback)
        return True

    def preview(self, path, *, volume=1.0, fallback=None):
        self.previews.append((path, volume))
        self.preview_fallback = fallback

    def stop(self):
        self.stops.append("stop")

    def stop_preview(self):
        self.stops.append("stop_preview")

    def close(self):
        pass


def now_ms():
    return int(time.time() * 1000)


def install(root: Path, patch, formatted_view: bool = False) -> dict:
    """Point the app at folders under ``root`` and replace everything that
    would reach outside it. ``formatted_view`` leaves the real web view in
    (the probe photographs it); the tests keep it out, because it opens
    modal and waits."""
    patch(platform_paths, "find_codex", lambda: None)
    patch(platform_paths, "find_muse", lambda *args, **kwargs: platform_paths.MuseLookup())
    # Never this computer's own Copilot CLI sessions (#352).
    patch(platform_paths, "copilot_sessions_dir", lambda: root / "copilot" / "session-state")
    # Nor its Copilot CLI, settings, hooks or organisation policy.
    patch(platform_paths, "find_copilot", lambda *args, **kwargs: None)
    patch(platform_paths, "copilot_home", lambda: root / "copilot")
    patch(platform_paths, "copilot_policy_texts", lambda: [])
    desktop = root / "desktop"
    live = root / "live"
    projects = root / "projects"
    cowork = root / "cowork"
    for folder in (desktop, live, projects, cowork):
        folder.mkdir(parents=True, exist_ok=True)
    patch(platform_paths, "desktop_sessions_dirs", lambda: [desktop])
    patch(platform_paths, "cowork_sessions_dirs", lambda: [cowork])
    patch(platform_paths, "live_sessions_dir", lambda: live)
    patch(platform_paths, "projects_dir", lambda: projects)
    patch(speech, "DEFAULT_SETTINGS_PATH", root / "speech.json")
    # The Chat Place's own files (groups.json) go here, never in the real %APPDATA%.
    patch(platform_paths, "app_data_dir", lambda: root / "appdata")
    # Nor the real home folder, where New Session's folder picker starts.
    patch(platform_paths, "default_projects_root", lambda: root / "Projects")
    # No real claude --version (bug reports) or clipboard.
    from thechatplace import bugreport
    from thechatplace.ui import dialogs, main_frame
    patch(main_frame.mac_a11y, "queue_announcement", lambda *args: False)
    patch(bugreport, "claude_code_version", lambda: "2.1.286 (Claude Code)")
    patch(bugreport, "cli_version", lambda provider: {
        "claude": "2.1.286 (Claude Code)", "codex": "0.163.0", "copilot": "1.0.105"}[provider])
    # Pasting reads env["pasted"], never the real clipboard (#701).
    from thechatplace.ui import paste
    pasted = {"text": ""}
    patch(paste, "clipboard_text", lambda: pasted["text"])
    copied = []
    patch(main_frame.MainFrame, "_copy_text",
            lambda self, text: copied.append(text) or True)
    # Nor the real claude for its sign-in (#52): signed in, unless a test says not.
    from thechatplace import codex_signin, copilot_signin, muse_signin, signin
    patch(signin, "check", lambda *a, **k: signin.SignIn(
        True, signed_in=True, method="claude.ai", plan="max", email="k@example.com"))
    patch(signin, "check_with_ending", lambda *a, **k: signin.check())
    patch(codex_signin, "check", lambda *a, **k: codex_signin.SignIn(
        True, signed_in=True, method="ChatGPT"))
    patch(copilot_signin, "check", lambda *a, **k: copilot_signin.SignIn(
        True, signed_in=True, login="synthetic-user", host="https://github.com"))
    patch(muse_signin, "check", lambda *a, **k: muse_signin.SignIn(
        False, signed_in=False, missing=True,
        problem="Muse Code wasn't found", install_help=platform_paths.muse_install_help()))
    # Nor the real claude for a folder's slash commands (#23).
    patch(main_frame, "fetch_commands", lambda exe, cwd: list(FAKE_COMMANDS))
    # Nor for its agents and output styles (#468).
    patch(main_frame, "fetch_chat_choices", lambda exe, cwd: fake_chat_choices())
    spoken = []
    feedback = []
    #: What was spoken kept, so an interruption can't lose it (#663).
    kept = []
    #: (text, about) for everything said about a chat, and (text, again)
    #: for each kept one (#663).
    about = []
    again = []

    def speak(text, settings, interrupt=True, keep=False, about_="", again_=""):
        (spoken if interrupt else feedback).append(text)
        if keep:
            kept.append(text)
            again.append((text, again_))
        if about_:
            about.append((text, about_))

    #: What was said with ``resay=False`` (Repeat Last Announcement, #663).
    no_resay = []

    def speak_kw(text, settings, interrupt=True, keep=False, about="", again="", resay=True):
        speak(text, settings, interrupt, keep, about, again)
        if not resay:
            no_resay.append(text)
    patch(speech.speaker, "speak", speak_kw)
    forgotten = []
    patch(speech.speaker, "forget", forgotten.append)
    # The frame points the shared speaker at itself (#98); put it back after,
    # so no later test reaches a destroyed frame through it.
    patch(speech.speaker, "on_problem", None)
    # And on Linux announces through the window (#757 review): the same.
    patch(speech.speaker, "window_announcer", None)
    patch(speech.speaker, "last_problem", "")
    patch(main_frame, "list_speech_options", lambda: speech.default_options())
    if formatted_view:
        # WebView2's profile goes under root too, not beside the real app's.
        os.environ.setdefault("WEBVIEW2_USER_DATA_FOLDER", str(root / "webview2"))
    else:
        # No real web page: it would open modal and wait. Tests that want the
        # formatted view put a fake in.
        patch(main_frame, "formatted_view_available", lambda: False)
        patch(dialogs, "formatted_view_available", lambda: False)
    from thechatplace.ui import sound_host
    sounds, previews, sound_stops, players = [], [], [], []

    def make_player():
        players.append(RecordingPlayer(sounds, previews, sound_stops))
        return players[-1]
    patch(sound_host, "SoundPlayer", make_player)
    patch(sound_host, "quiet_now", lambda: False)
    opened = []
    patch(platform_paths, "open_url", lambda url: opened.append(url))
    # Nor real Claude Code files, an editor or Explorer (#92).
    patch(platform_paths, "claude_home", lambda: root / "claude")
    # ~/.claude.json too: whether the Chrome extension is installed (#319)
    # mustn't depend on the machine the tests run on.
    patch(platform_paths, "claude_config_file", lambda: root / "claude.json")
    patch(platform_paths, "codex_home", lambda: root / "codex")
    patch(platform_paths, "agents_skills_dir", lambda: root / "agents-skills")
    patch(platform_paths, "edit_file", lambda path: opened.append(("edit", path)))
    # Nor the real keychain or keyring (#442): a kept passphrase in memory.
    secret = {}
    patch(platform_paths, "backup_secret_available", lambda: True)
    patch(platform_paths, "has_backup_secret", lambda: "pw" in secret)
    patch(platform_paths, "load_backup_secret", lambda: secret.get("pw"))
    patch(platform_paths, "save_backup_secret", lambda text: secret.__setitem__("pw", text))
    patch(platform_paths, "delete_backup_secret", lambda: secret.pop("pw", None))
    # Nor a real API key (#658): named secrets in memory too.
    named = {}
    from thechatplace import spend_ledger
    patch(spend_ledger, '_DEFAULT', None)
    patch(spend_ledger, '_OPENAI_DEFAULT', None)
    patch(platform_paths, "secrets_available", lambda: True)
    patch(platform_paths, "has_secret", lambda name: name in named)
    patch(platform_paths, "load_secret", lambda name: named.get(name))
    patch(platform_paths, "save_secret", lambda name, text: named.__setitem__(name, text))
    patch(platform_paths, "delete_secret", lambda name: named.pop(name, None))
    patch(platform_paths, "show_in_folder", lambda path: opened.append(("show", path)))
    patch(platform_paths, "open_local_folder", lambda path: opened.append(("folder", path)))
    boxes = []
    patch(wx, "MessageBox", lambda *a, **k: boxes.append(a[0]) or wx.YES)
    yes_no_stand_in.install(patch)  # the app's Yes or No questions, answered there too
    # No real Windows notifications (#20): they're recorded. The hidden test
    # window is never the active one, so every notification would show.
    notified = []

    class FakeNotifier:
        def __init__(self, on_click, tooltip):
            self.on_click = on_click

        def show(self, title, message, key, silent=False):
            notified.append((title, message, key))
            return True

        def close(self):
            pass
    patch(main_frame, "Notifier", FakeNotifier)
    # No real connection for the session tools (#165): a turn's --mcp-config
    # is still made, and tests call the window's answers directly.
    from thechatplace import session_tools

    class FakeSessionToolsHost:
        def __init__(self, handle, data_dir=None):
            self.handle = handle
            self.closed = False

        def start(self):
            pass

        def close(self):
            self.closed = True
    patch(session_tools, "Host", FakeSessionToolsHost)
    # Nor the real claude for a folder's connected tools (#468).
    from thechatplace import claude_mcp
    mcp = {"servers": [dict(s) for s in FAKE_MCP_SERVERS], "calls": [], "closed": 0,
           "error": "", "sign_in": claude_mcp.SignIn(
               "https://claude.ai/api/organizations/org/mcp/start-auth/srv")}

    class FakeMcpSession:
        closed = False
        awaiting_sign_in = False

        def __init__(self, exe, cwd, disabled=(), mcp_config=None, chrome=False):
            # As Claude Code does, it has the servers set up when it starts and
            # never hears of one added later (#746).
            self._servers = list(mcp["servers"])
            mcp["calls"].append(("open", cwd))
            mcp["opened_with"] = {"disabled": list(disabled), "mcp_config": mcp_config}
            mcp["chrome"] = chrome  # Claude in Chrome listed too (#319)

        def _check(self):
            if mcp["error"]:
                raise claude_mcp.McpError(mcp["error"])

        def status(self):
            mcp["calls"].append(("status",))
            self._check()
            return claude_mcp.parse_servers({"mcpServers": self._servers})

        def sign_in(self, name):
            mcp["calls"].append(("sign_in", name))
            self._check()
            self.awaiting_sign_in = mcp["sign_in"].callback_expected
            return mcp["sign_in"]

        def reconnect(self, name):
            mcp["calls"].append(("reconnect", name))
            self._check()
            for server in self._servers:
                if server["name"] == name:
                    server.update(status="connected", error=None)

        def close(self):
            mcp["calls"].append(("close",))
            mcp["closed"] += 1
    patch(claude_mcp, "open_session", FakeMcpSession)
    # Nor take the Mac's menu bar from the app you're using.
    activated = []
    from thechatplace.ui import mac_a11y
    patch(mac_a11y, "activate_app", lambda: activated.append(True) or True)
    return {"desktop": desktop, "cowork": cowork, "projects": projects, "spoken": spoken,
            "kept": kept, "about": about, "again": again, "forgotten": forgotten,
            "no_resay": no_resay,
            "copied": copied, "pasted": pasted, "feedback": feedback, "opened": opened, "boxes": boxes, "tmp": root,
            "live": live, "notified": notified, "activated": activated, "mcp": mcp,
            "sounds": sounds, "previews": previews, "sound_stops": sound_stops, "players": players}


def add_desktop(env, local, cli, title, cwd="C:\\G\\Repo", ago=60_000, **extra):
    folder = env["desktop"] / local / "org"
    folder.mkdir(parents=True, exist_ok=True)
    data = {"sessionId": local, "cliSessionId": cli, "cwd": cwd, "title": title,
            "isArchived": False, "lastActivityAt": now_ms() - ago}
    data.update(extra)
    (folder / f"{local}.json").write_text(json.dumps(data), encoding="utf-8")


def add_transcript(env, cwd, cli, records):
    folder = env["projects"] / platform_paths.encode_cwd(cwd)
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / f"{cli}.jsonl"
    path.write_text("\n".join(lines(*records)) + "\n", encoding="utf-8")
    return path


#: wx's own, kept before any test replaces them: a test that fakes the list
#: of windows (to stand in a modal dialog) still has its frame closed, after
#: it, by these.
top_level_windows = wx.GetTopLevelWindows
_yield_if_needed = wx.YieldIfNeeded


def delete_destroyed(rounds: int = 20) -> bool:
    """Do what wx's event loop would do between events once a window is
    destroyed: run the queued calls, then its idle time, when it deletes each
    window ``Destroy()`` only scheduled for deletion. The tests run no event
    loop, so without this a closed window lived on into the tests after it
    (#757). Nothing is run when nothing is scheduled: a test with no windows
    mustn't run calls queued for another test's. True once nothing is left
    scheduled."""
    app = wx.GetApp()
    if app is None:
        return True

    def scheduled():
        return any(app.IsScheduledForDestruction(w) for w in top_level_windows())
    for _ in range(rounds):
        if not scheduled():
            return True
        app.ProcessPendingEvents()
        _yield_if_needed()
    return not scheduled()


def close_frame(window, delete: bool = True) -> None:
    """Close a test's MainFrame the one way every test does (#757): what the
    app's own close does that needs no answer from you, and the window then
    actually deleted. In order: its pool's threads ended (a frame closed
    without that left up to three threads, and the frame they hold, alive
    for the rest of the run: 427 of them by the end on macOS), marked
    closing, timers stopped, its sounds, session tools and providers closed
    and the speaker no longer pointed at it, as ``MainFrame._on_close``
    does. Then what all that handed back is run while the window is whole
    (on a Mac a destroyed one is still half there), and only then is it
    destroyed: deleting a window before that crashed a later test on every
    platform. What ``_on_close`` (or ``_close_providers``) already did, if a
    test called it, isn't done twice: its provider cleanup is waited for.
    ``delete=False`` leaves the deleting to the caller (conftest's guard).

    Not done, unlike the app: ``speaker.stop()``, which on Linux can cancel
    the computer's own speech-dispatcher, and the tests never speak."""
    cleanup = window._provider_cleanup  # _close_providers starts it
    on_close_ran = window._closing and cleanup is not None  # set past every question
    try:
        for pool in (window._pool, window._muse_pool, window._muse_stop_pool):
            pool.shutdown(wait=True)
        if not window:  # already deleted: nothing of it is left to close
            return
        app = wx.GetApp()
        window._closing = True
        window._runners.clear()
        window.stop_timers()
        monitor = getattr(window, "_muse_monitor_thread", None)
        if monitor is not None:
            monitor.close()  # its thread watched for the rest of the run (#701)
        app.ProcessPendingEvents()  # what the pool handed back, before anything is closed
        closes = [window.sessions.close] if cleanup is None else []
        if not on_close_ran:
            closes = [window._sound_close, window._notifier.close, window._close_session_tools,
                      window._forget_long_messages] + closes
            _unpoint_speaker(window)
        for close in closes:
            try:
                close()
            except Exception:  # noqa: BLE001 - as _close_providers: one that fails
                pass           # mustn't keep the window open
        app.ProcessPendingEvents()  # and what the closes handed back
        if not app.IsScheduledForDestruction(window):
            window.Destroy()
        if delete:
            delete_destroyed()
    finally:
        _reopen_history_keepers(cleanup)


def _unpoint_speaker(window) -> None:
    """The shared speaker no longer calls into this window, as _on_close
    leaves it: its problem report is a lambda holding the window, which
    would keep it alive and call into it once deleted."""
    if speech.speaker.window_announcer == window._announce_through_window:
        speech.speaker.window_announcer = None
    report = speech.speaker.on_problem
    cells = getattr(report, "__closure__", None) or ()
    if any(cell.cell_contents is window for cell in cells):
        speech.speaker.on_problem = None


def _reopen_history_keepers(cleanup) -> None:
    """Claude's provider closes the history keepers for good, as the app
    does on exit. A test process goes on to make more windows (the probe
    makes one per surface), so they start open again, as conftest does per
    test: after the provider cleanup has finished (else its close could
    land after this), and without any keeper made closed in between."""
    from thechatplace import history_keeper
    if cleanup is not None:
        cleanup.join(timeout=10)
        if cleanup.is_alive():
            return  # still closing: leave them shut rather than race it
    history_keeper._closed_all = False
    history_keeper.close_all()  # drops a keeper made, already closed, meanwhile


def pump(condition, timeout=5.0):
    """Run the window's events until ``condition()`` is true, for up to
    ``timeout`` seconds. If it never is, say where the time went (#761), in
    the output a failing test shows. A load that didn't finish in time (#761)
    came late in a macOS run where single yields to the system were measured
    taking up to 5 s, the window server stalled by native windows piling up
    (#757): the likely cause, which this would show next time."""
    start = time.monotonic()
    end = start + timeout
    rounds, waiting, longest = 0, 0.0, 0.0
    while time.monotonic() < end:
        before = time.monotonic()
        wx.GetApp().ProcessPendingEvents()
        wx.YieldIfNeeded()
        took = time.monotonic() - before
        rounds, waiting, longest = rounds + 1, waiting + took, max(longest, took)
        if condition():
            return True
        time.sleep(0.02)
    # One last look, with what was handed back meanwhile run first: the
    # deadline may have passed while it slept.
    wx.GetApp().ProcessPendingEvents()
    if condition():
        return True
    if timeout >= 2:  # shorter pumps on a condition never met are waits on purpose
        print(f"pump: not true after {time.monotonic() - start:.1f} s of {timeout:g}: {rounds} "
              f"rounds, {waiting:.1f} s running events, the longest one {longest:.1f} s")
    return False


class FakeRunner:
    """Stands in for TurnRunner: a turn that starts and never ends by itself."""
    instances = []

    def __init__(self, command, cwd, prompt, on_event, images=None, remote_control=None,
                 task_list=False, mcp_config=None, disabled_mcp=(), context_usage=False,
                 billing="subscription", api_key_name="", ledger=None, chat_id="",
                 purpose="turn", cost_baselines=None, suggestions=False, allow_overage=False,
                 wait_slots=None, online_seconds=0):
        self.allow_overage = allow_overage  # usage credits for this turn (#722)
        # Kept open for Claude's waits (#749, Part 2): a test sets
        # ``waiting_for_waits`` and ``held`` (the waits holding it).
        self.wait_slots = wait_slots
        self.waiting_for_waits = False
        self.held = []
        self.pending_waits = []
        # Online for Remote Control after its turn (#118): how long the
        # window asked for, and, set by a test, until when it's online.
        self.online_seconds = online_seconds
        self.online_until = None
        self.command, self.cwd, self.prompt, self.on_event = command, cwd, prompt, on_event
        self.suggestions = suggestions  # prompt suggestions asked for (#474)
        # How the turn is charged (#658), as the window asked.
        self.billing, self.ledger, self.chat_id, self.purpose = billing, ledger, chat_id, purpose
        self.cost_baselines = cost_baselines
        self.mcp_config = mcp_config
        self.disabled_mcp = list(disabled_mcp or ())
        self.context_usage = context_usage
        # Live control (#468). ``live``: whether a control request can go in
        # at all (off: as a Claude Code that can't, so a change waits for
        # the next turn, said at once); ``live_ok``/``live_error``: its answer.
        self.live, self.live_ok, self.live_error = False, True, ""
        self.controls = []
        self.permission_mode = ""
        self.background_entries = []
        self.retry = None
        self.started_at = 0.0
        self.images = images or []
        self.remote_control = remote_control
        self.task_list = task_list
        self.session_started = False
        self.cancelled = False
        self.last_activity = "starting"
        self.waiting_on_background = False
        self.background_tasks = []
        FakeRunner.instances.append(self)

    def start(self):
        pass

    def elapsed(self):
        return 75.0

    def cancel(self):
        self.cancelled = True
        # As TurnRunner: stopped with no turn running, kept open and idle.
        # A test sets ``wakes_at_stop`` for a message that woke the chat
        # just before Stop reached it: a turn stopped, not an idle chat.
        if getattr(self, "wakes_at_stop", False):
            self.waiting_for_waits = False
        if self.waiting_for_waits:
            self.idle_end = True

    def join(self, timeout=None):
        self.joined = timeout

    def respond(self, request_id, response):
        self.responses = getattr(self, "responses", []) + [(request_id, response)]
        return not getattr(self, "ended", False)

    def send_now(self, prompt):
        self.sent_now = getattr(self, "sent_now", []) + [prompt]
        return not getattr(self, "ended", False)

    def steer(self, prompt):
        if getattr(self, "ended", False):
            return False
        self.steered = getattr(self, "steered", []) + [prompt]
        return True

    @property
    def steering(self):
        return list(getattr(self, "steered", []))

    #: As TurnRunner's: Claude Code's echoes say what was taken in (#663).
    echoes = True

    def untaken(self):
        """Steers, then Send Now messages a test says weren't taken in."""
        return ([("steer", text) for text in self.steering]
                + [("now", text) for text in getattr(self, "now_untaken", [])])

    @property
    def kept_open(self):
        return self.waiting_on_background or self.waiting_for_waits

    def held_waits(self):
        return list(self.held)

    def online_until_now(self):
        return self.online_until if self.waiting_for_waits else None

    def go_offline(self, reason=""):
        self.went_offline = getattr(self, "went_offline", 0) + 1
        self.online_until = None

    def refresh_online(self):
        self.refreshed = getattr(self, "refreshed", 0) + 1

    def waits_to_lose(self):
        return list(self.pending_waits or self.held)

    def send_follow_up(self, prompt, images=None):
        if not (self.waiting_on_background or self.waiting_for_waits):
            return False
        self.follow_ups = getattr(self, "follow_ups", []) + [(prompt, images)]
        self.waiting_on_background = False
        self.waiting_for_waits = False
        return True

    def _control(self, subtype, value, on_done):
        if not self.live or getattr(self, "ended", False):
            return False
        self.controls.append((subtype, value))
        on_done(self.live_ok, {}, self.live_error)  # from "the worker"; the UI defers
        return True

    def set_model(self, model, on_done):
        return self._control("set_model", model, on_done)

    def set_permission_mode(self, mode, on_done):
        return self._control("set_permission_mode", mode, on_done)

    def stop_task(self, task_id, on_done):
        if self.live and self.live_ok:
            # As Claude Code does: the list drops it before the answer.
            self.background_entries = [e for e in self.background_entries
                                       if e.get("task_id") != task_id]
            self.background_tasks = [e["description"] for e in self.background_entries]
        return self._control("stop_task", task_id, on_done)


def status_field(bar, index: int = 0) -> str:
    """Field ``index`` of the status bar as the screen reader's read-status-bar
    key gets it: the native field's text, or on Linux, where the fields stay
    empty (statusbar._FIELD_TEXT), the part's own words."""
    from thechatplace.ui import statusbar
    if statusbar._FIELD_TEXT:
        return bar.GetStatusText(index)
    assert bar.GetStatusText(index) == ""
    shown = [c for c in bar.GetChildren()
             if isinstance(c, statusbar.StatusText)
             or (isinstance(c, statusbar.StatusButton) and c.IsShown())]
    part = shown[index]
    return part.latest() if isinstance(part, statusbar.StatusText) else part.GetLabel()
