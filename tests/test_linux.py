"""Linux: where things are, the terminal window, the desktop entry, speech
through speech-dispatcher, and what Orca reads (ATK). Most of it is plain
logic and runs everywhere; reading names back through ATK needs Linux."""
import os
import stat
import sys

import pytest

from thechatplace import platform_paths, speech
from thechatplace.ui import gtk_a11y

from markers import atk


# -- the terminal window (Claude Code Sign-in, installing Claude Code) --------------------

def found(*names):
    return lambda name: f"/usr/bin/{name}" if name in names else None


def test_a_screen_reader_friendly_terminal_comes_before_xterm():
    command = platform_paths.linux_terminal("/s.sh", found("xterm", "gnome-terminal"), "GNOME")
    assert command == ["/usr/bin/gnome-terminal", "--", "/s.sh"]
    assert platform_paths.linux_terminal("/s.sh", found("xterm"), "") == ["/usr/bin/xterm", "-e",
                                                                          "/s.sh"]
    assert platform_paths.linux_terminal("/s.sh", found(), "") is None


def test_the_desktops_own_terminal_comes_first():
    which = found("gnome-terminal", "konsole", "mate-terminal")
    assert platform_paths.linux_terminal("/s.sh", which, "KDE")[0] == "/usr/bin/konsole"
    assert platform_paths.linux_terminal("/s.sh", which, "MATE")[:2] == ["/usr/bin/mate-terminal",
                                                                         "-x"]
    # The user's own choice, where xdg-terminal-exec is set up, before all of them.
    assert platform_paths.linux_terminal(
        "/s.sh", found("xdg-terminal-exec", "konsole"), "KDE") == ["/usr/bin/xdg-terminal-exec",
                                                                   "/s.sh"]


def test_a_linux_terminal_window_waits_to_be_read(tmp_path, monkeypatch):
    started = []
    monkeypatch.setattr(platform_paths.sys, "platform", "linux")
    monkeypatch.setattr(platform_paths, "app_data_dir", lambda: tmp_path)
    monkeypatch.setattr(platform_paths, "linux_terminal",
                        lambda script: ["/usr/bin/gnome-terminal", "--", script])
    import subprocess
    monkeypatch.setattr(subprocess, "Popen", lambda argv, **k: started.append(argv))
    assert platform_paths.run_in_terminal(["/home/k/.local/bin/claude", "auth", "login"],
                                          "sign-in.command", "Signing in.",
                                          clear=["ANTHROPIC_API_KEY"]) is None
    script = (tmp_path / "sign-in.command").read_text()
    assert started == [["/usr/bin/gnome-terminal", "--", str(tmp_path / "sign-in.command")]]
    assert "unset ANTHROPIC_API_KEY" in script
    assert "/home/k/.local/bin/claude auth login" in script
    # Linux terminals close when the command ends: the result waits for Enter.
    assert script.rstrip().endswith("read -r -p 'Press Enter to close this window.' _")


def test_no_terminal_says_so_and_what_to_run(tmp_path, monkeypatch):
    monkeypatch.setattr(platform_paths.sys, "platform", "linux")
    monkeypatch.setattr(platform_paths, "app_data_dir", lambda: tmp_path)
    monkeypatch.setattr(platform_paths, "linux_terminal", lambda script: None)
    with pytest.raises(OSError, match="claude auth login"):
        platform_paths.run_in_terminal(["claude", "auth", "login"], "s.command", "Signing in.")


# -- processes, from /proc ----------------------------------------------------------------

@pytest.mark.skipif(sys.platform == "win32", reason="POSIX owners")
def test_processes_are_this_users_only(tmp_path, monkeypatch):
    for pid, name in (("10", "orca"), ("11", "bash"), ("12", "orca")):
        (tmp_path / pid).mkdir()
        (tmp_path / pid / "comm").write_text(name + "\n")
    (tmp_path / "stat").write_text("cpu 1 2 3\n")
    (tmp_path / "self").mkdir()
    real_stat = os.stat

    class Owner:
        def __init__(self, uid):
            self.st_uid = uid
    # Process 12 is someone else's: another user's Orca can't speak to us.
    monkeypatch.setattr(os, "stat", lambda path, *a, **k: Owner(-2 if str(path).endswith("/12")
                                                                else os.getuid())
                        if str(path).startswith(str(tmp_path)) else real_stat(path, *a, **k))
    assert platform_paths._linux_processes(str(tmp_path)) == {10: "orca", 11: "bash"}


@pytest.mark.skipif(sys.platform == "win32", reason="POSIX owners")
def test_a_process_start_is_on_claude_codes_clock(tmp_path):
    (tmp_path / "42").mkdir()
    # Field 22 (starttime) is 500 ticks after boot; the name has a space and a bracket.
    fields = ["S"] + ["0"] * 18 + ["500"] + ["0"] * 10
    (tmp_path / "42" / "stat").write_text("42 (claude (x)) " + " ".join(fields) + "\n")
    (tmp_path / "stat").write_text("cpu 1\nbtime 1790000000\n")
    ticks = os.sysconf("SC_CLK_TCK")
    expected = int((1790000000 + 500 / ticks + 11_644_473_600) * 10_000_000)
    assert platform_paths._linux_process_start(42, str(tmp_path)) == expected
    assert platform_paths._linux_process_start(43, str(tmp_path)) is None


@pytest.mark.skipif(sys.platform == "win32", reason="POSIX owners")
def test_a_linux_pid_file_is_matched_to_its_process(tmp_path):
    """Claude Code 2.1.302 on Linux and the Mac writes procStart as
    ``LC_ALL=C TZ=UTC ps -o lstart= -p <pid>``, not a FILETIME as on
    Windows. A pid file shaped like one (made-up values) matches the process
    that started that second, and not one that reused its pid later."""
    import calendar
    import json
    from thechatplace.sessions import load_live_status

    proc, sessions = tmp_path / "proc", tmp_path / "sessions"
    sessions.mkdir()
    ticks = os.sysconf("SC_CLK_TCK")
    boot = calendar.timegm((2026, 10, 26, 9, 0, 0, 0, 0, 0))
    (proc / "stat").parent.mkdir()
    (proc / "stat").write_text(f"cpu 1\nbtime {boot}\n")

    def process(pid, seconds_after_boot):
        (proc / str(pid)).mkdir()
        fields = ["S"] + ["0"] * 18 + [str(int(seconds_after_boot * ticks))] + ["0"] * 10
        (proc / str(pid) / "stat").write_text(f"{pid} (claude) " + " ".join(fields) + "\n")

    def pid_file(pid, session):
        (sessions / f"{pid}.json").write_text(json.dumps({
            "pid": pid, "sessionId": session, "status": "busy", "kind": "interactive",
            "procStart": "Mon Oct 26 16:29:20 2026", "startedAt": (boot + 26960) * 1000 + 900}))
    seven_hours_29_20 = 7 * 3600 + 29 * 60 + 20
    process(100, seven_hours_29_20 + 0.4)  # the Claude Code that wrote it
    process(200, seven_hours_29_20 + 12)   # its pid, reused 12 seconds later
    pid_file(100, "cli-1")
    pid_file(200, "cli-2")
    live = load_live_status(sessions, alive=lambda pid: True,
                            started=lambda pid: platform_paths._linux_process_start(pid, str(proc)))
    assert set(live) == {"cli-1"}


# -- a built copy's children get the system's libraries ------------------------------------

def test_the_bundled_library_path_isnt_passed_on(monkeypatch):
    monkeypatch.setattr(platform_paths.sys, "platform", "linux")
    monkeypatch.setattr(platform_paths.sys, "frozen", True, raising=False)
    monkeypatch.setenv("LD_LIBRARY_PATH", "/tmp/_MEI123")
    monkeypatch.setenv("LD_LIBRARY_PATH_ORIG", "/opt/lib")
    platform_paths.restore_system_library_path()
    assert os.environ["LD_LIBRARY_PATH"] == "/opt/lib"
    assert "LD_LIBRARY_PATH_ORIG" not in os.environ
    monkeypatch.setenv("LD_LIBRARY_PATH", "/tmp/_MEI123")
    platform_paths.restore_system_library_path()  # none before: none after
    assert "LD_LIBRARY_PATH" not in os.environ


# -- the desktop entry: the menu, and thechatplace:// links ---------------------------------

def test_the_desktop_entry_runs_the_appimage_with_the_link(tmp_path, monkeypatch):
    monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path))
    monkeypatch.setattr(platform_paths, "find_tool", lambda name: None)
    command = '"/home/k/Apps/TheChatPlace.AppImage" %u'
    platform_paths.write_desktop_entry(command)
    entry = tmp_path / "applications" / "thechatplace.desktop"
    text = entry.read_text()
    assert f"Exec={command}\n" in text
    assert "MimeType=x-scheme-handler/thechatplace;\n" in text
    assert "StartupWMClass=thechatplace\n" in text
    assert (tmp_path / "icons" / "hicolor" / "512x512" / "apps" / "thechatplace.png").is_file()
    assert platform_paths._desktop_entry_exec(entry) == command
    monkeypatch.setattr(platform_paths.sys, "platform", "linux")
    assert platform_paths.url_scheme_command() == command
    platform_paths.unregister_url_scheme()
    assert not entry.exists() and platform_paths.url_scheme_command() is None


def test_the_desktop_entry_is_made_the_links_handler(tmp_path, monkeypatch):
    import subprocess
    monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path))
    monkeypatch.setattr(platform_paths, "find_tool", lambda name: f"/usr/bin/{name}")
    ran = []
    monkeypatch.setattr(subprocess, "run", lambda argv, **k: ran.append(argv))
    platform_paths.write_desktop_entry('"/a/TheChatPlace.AppImage" %u')
    assert ["/usr/bin/xdg-mime", "default", "thechatplace.desktop",
            "x-scheme-handler/thechatplace"] in ran


# -- speech: speech-dispatcher voices ------------------------------------------------------

SPD_LIST = """\
                     NAME                 LANGUAGE                  VARIANT
                Afrikaans                       af                     none
        English (America)                    en-US                     none
   English (America)+Alex                    en-US                     Alex
   English (Great Britain)                   en-GB                     none
                   German                       de                     none
"""


def test_speech_dispatcher_voices_in_your_language_without_variants():
    options = speech._parse_speechd_voices(SPD_LIST, "en")
    assert [o.voice for o in options] == ["English (America)", "English (Great Britain)"]
    assert all(o.engine == "speechd" and o.has_rate for o in options)
    assert [o.voice for o in speech._parse_speechd_voices(SPD_LIST, "de")] == ["German"]


def test_the_voice_language_is_yours_or_english(monkeypatch):
    for name in ("LC_ALL", "LC_MESSAGES", "LANG"):
        monkeypatch.delenv(name, raising=False)
    assert speech._voice_language() == "en"
    monkeypatch.setenv("LANG", "de_DE.UTF-8")
    assert speech._voice_language() == "de"
    monkeypatch.setenv("LC_ALL", "C.UTF-8")
    assert speech._voice_language() == "en"


def test_linux_offers_orca_and_speech_dispatcher(monkeypatch):
    monkeypatch.setattr(speech.sys, "platform", "linux")
    monkeypatch.setattr(speech, "IS_LINUX", True)
    engines = [o.engine for o in speech.default_options()]
    assert engines == ["auto", "orca", "speechd"]
    assert speech.engine_script_names() == ["speak-engine-linux.sh"]
    assert (speech._script_dir() / "speak-engine-linux.sh").is_file()


@pytest.mark.skipif(sys.platform == "win32", reason="the file mode is POSIX's")
def test_the_linux_speech_script_can_be_run():
    script = speech._script_dir() / "speak-engine-linux.sh"
    assert script.stat().st_mode & stat.S_IXUSR
    assert script.read_bytes().startswith(b"#!/usr/bin/env bash\n")


@pytest.mark.skipif(sys.platform == "win32", reason="POSIX owners and modes")
def test_speech_files_are_in_the_users_own_runtime_folder(tmp_path, monkeypatch):
    """Not /tmp/thechatplace-speak, which is every user's: the first user's
    speech owned it, so no one else's could speak, and whoever made it could
    read the announcements (#230)."""
    monkeypatch.setattr(speech, "IS_LINUX", True)
    runtime = tmp_path / "run"
    runtime.mkdir(mode=0o700)
    monkeypatch.setenv("XDG_RUNTIME_DIR", str(runtime))
    path = speech.Speaker().workdir
    assert path == runtime / "thechatplace-speak"
    assert stat.S_IMODE(path.stat().st_mode) == 0o700


@pytest.mark.skipif(sys.platform == "win32", reason="POSIX owners and modes")
def test_without_a_runtime_folder_speech_files_are_in_a_folder_of_the_users_id(
        tmp_path, monkeypatch):
    monkeypatch.setattr(speech, "IS_LINUX", True)
    monkeypatch.delenv("XDG_RUNTIME_DIR", raising=False)
    monkeypatch.setattr(speech.tempfile, "gettempdir", lambda: str(tmp_path))
    path = speech.Speaker().workdir
    assert path == tmp_path / f"thechatplace-speak-{os.getuid()}"
    assert stat.S_IMODE(path.stat().st_mode) == 0o700


@pytest.mark.skipif(sys.platform == "win32", reason="POSIX owners and modes")
def test_a_speech_folder_someone_else_made_isnt_used(tmp_path, monkeypatch):
    monkeypatch.setattr(speech, "IS_LINUX", True)
    monkeypatch.delenv("XDG_RUNTIME_DIR", raising=False)
    monkeypatch.setattr(speech.tempfile, "gettempdir", lambda: str(tmp_path))
    monkeypatch.setattr(speech, "_PRIVATE_SPEECH_DIR", None)
    someone = os.getuid() + 1
    planted = tmp_path / f"thechatplace-speak-{someone}"
    planted.mkdir()
    monkeypatch.setattr(speech.os, "getuid", lambda: someone)
    path = speech.Speaker().workdir
    assert path != planted and path.name.startswith("thechatplace-speak-")
    assert speech.Speaker().workdir == path  # the same one for the rest of the run


@pytest.mark.skipif(sys.platform == "win32", reason="POSIX links")
def test_a_link_planted_as_the_speech_folder_isnt_followed(tmp_path, monkeypatch):
    """A link in /tmp pointing at a folder of yours would have had the
    announcements written, and old files swept, there."""
    monkeypatch.setattr(speech, "IS_LINUX", True)
    monkeypatch.delenv("XDG_RUNTIME_DIR", raising=False)
    monkeypatch.setattr(speech.tempfile, "gettempdir", lambda: str(tmp_path))
    monkeypatch.setattr(speech, "_PRIVATE_SPEECH_DIR", None)
    yours = tmp_path / "your-files"
    yours.mkdir(mode=0o755)
    (tmp_path / f"thechatplace-speak-{os.getuid()}").symlink_to(yours)
    path = speech.Speaker().workdir
    assert path.resolve() != yours.resolve()
    assert stat.S_IMODE(yours.stat().st_mode) == 0o755  # not made 0700 either


@pytest.mark.skipif(sys.platform == "win32", reason="runs the bash script")
def test_a_line_starting_like_a_command_is_spoken_not_run(tmp_path):
    """``spd-say -e`` sends a line starting with ``!-!`` to speech-dispatcher
    as a command, so a reply line like "!-!CANCEL all" could silence every
    voice, Orca's too. The script gives such a line a space in front (#230)."""
    import subprocess
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    heard = tmp_path / "heard.txt"
    fake = bin_dir / "spd-say"
    fake.write_text(f'#!/bin/sh\ncat > "{heard}"\n', encoding="utf-8")
    fake.chmod(0o755)
    text = tmp_path / "say.txt"
    text.write_text("First line.\n!-!CANCEL all\nLast !-! line.\n", encoding="utf-8")
    script = speech._script_dir() / "speak-engine-linux.sh"
    env = dict(os.environ, PATH=f"{bin_dir}{os.pathsep}/usr/bin{os.pathsep}/bin")
    subprocess.run(["bash", str(script), "--path", str(text)], env=env, check=True, timeout=10)
    assert heard.read_text(encoding="utf-8") == "First line.\n !-!CANCEL all\nLast !-! line.\n"


def fgets_pieces(data: bytes, size: int = 16384):
    """What ``spd-say -e`` reads each time: ``fgets(line, 16384, stdin)``
    (MAX_LINELEN in speech-dispatcher's say.c), a line or 16383 bytes of it."""
    for line in data.splitlines(keepends=True):
        while line:
            yield line[:size - 1]
            line = line[size - 1:]


@pytest.mark.skipif(sys.platform == "win32", reason="runs the bash script")
def test_no_piece_spd_say_reads_of_a_long_line_starts_like_a_command(tmp_path):
    """A piece starting with !-! in the middle of a long line was still run
    as a command: the escape only sees the start of each line (#418)."""
    import subprocess
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    heard = tmp_path / "heard.txt"
    fake = bin_dir / "spd-say"
    fake.write_text(f'#!/bin/sh\ncat > "{heard}"\n', encoding="utf-8")
    fake.chmod(0o755)
    reply = "word " * 3276 + "abc!-!CANCEL all" + " more" * 4000
    assert any(piece.startswith(b"!-!") for piece in fgets_pieces(reply.encode()))
    text = tmp_path / "say.txt"
    text.write_text(speech._speechd_lines(reply), encoding="utf-8")
    script = speech._script_dir() / "speak-engine-linux.sh"
    env = dict(os.environ, PATH=f"{bin_dir}{os.pathsep}/usr/bin{os.pathsep}/bin")
    subprocess.run(["bash", str(script), "--path", str(text)], env=env, check=True, timeout=10)
    pieces = list(fgets_pieces(heard.read_bytes()))
    assert not any(piece.startswith(b"!-!") for piece in pieces)
    assert all(piece.endswith(b"\n") for piece in pieces[:-1])  # each line read whole


# -- what Orca reads for a message row (#11) -----------------------------------------------

def test_a_rows_description_is_the_rest_of_its_message():
    rest = gtk_a11y.rest_of
    assert rest("You: first line", "You: first line, and the rest.") == "and the rest."
    # The row shows the first line as written; the spoken text has it as words.
    assert rest("Claude: ## Plan", "Claude: Plan. Step one.") == "Step one."
    # Any provider's name, and an agent conversation's role after it.
    assert rest("Codex: ## Plan", "Codex: Plan. Step one.") == "Step one."
    assert rest("GitHub Copilot: Done…", "GitHub Copilot: Done. Tests pass.") == "Tests pass."
    assert rest("Codex (reviewer): Looks right", "Codex (reviewer): Looks right. One nit.") == \
        "One nit."
    # The word the row cuts is the first one the description says.
    assert rest("Claude: abc…", "Claude: abcdef more") == "abcdef more"
    # A "…" after a whole word cuts nothing.
    assert rest("Claude: The plan has three steps…",
                "Claude: The plan has three steps and more") == "and more"
    assert rest("Claude: Let me think…", "Claude: Let me think… Now, step one") == "Now, step one"
    assert rest("You: hello", "You: hello") == ""
    # Nor the punctuation after the last word, when the row is the whole message (#799).
    for said in ("Claude: Done ✅.", 'Claude: He said "yes".', "Tool: Bash: ls *"):
        assert rest(said, said) == "" and rest(said, said + " ") == ""
    assert rest("Tool: x", "Claude: other") == "Claude: other"  # no match: all of it
    assert rest("Loading messages…", "") == ""


def test_off_linux_nothing_is_touched():
    if sys.platform.startswith("linux"):
        pytest.skip("this is Linux")
    assert gtk_a11y.set_label(object(), "x") is False
    assert gtk_a11y.set_role(object(), "label") is False
    assert gtk_a11y.announce(object(), "x") is False
    assert gtk_a11y.forget_labels(object()) == 0
    assert gtk_a11y.focus_web_view(object()) is False
    assert gtk_a11y.focus_inside(object()) is False
    assert gtk_a11y.label_target_is_inner(object(), object()) is None


# -- ATK itself (Linux) --------------------------------------------------------------------

# These use conftest's session-wide ``app``. A module of its own made a second
# wx.App and dropped it at the module's end, which left wx with no app at all
# for every later test that had the session's: invisible while nothing had
# made the session's app before this module, broken once one did (#658's
# API Keys tests, which run first).


@atk
def test_a_single_choice_list_is_named_by_its_dialogs_title(app):
    """wx's own single-choice dialog left its list without a name on Linux:
    Orca said "table" and nothing else (#230, found by the Orca audit)."""
    import wx
    from thechatplace.ui.dialogs import single_choice_dialog
    dialog = single_choice_dialog(None, "Choose a mode:", "Change Permission Mode", ["A", "B"])
    try:
        lists = [c for c in dialog.GetChildren() if isinstance(c, wx.ListBox)]
        assert lists and gtk_a11y.get_label(lists[0]) == "Change Permission Mode"
    finally:
        dialog.Destroy()


@atk
def test_a_list_is_named_where_orca_lands(app):
    import wx
    from thechatplace.ui.a11y import set_accessible_name
    frame = wx.Frame(None)
    try:
        listbox = wx.ListBox(frame, choices=["One"])
        set_accessible_name(listbox, "Session list")
        # The tree view inside the scrolled window, not the scrolled window.
        assert gtk_a11y.get_label(listbox) == "Session list"
        text = wx.TextCtrl(frame, style=wx.TE_MULTILINE)
        set_accessible_name(text, "Your message")
        assert gtk_a11y.get_label(text) == "Your message"
    finally:
        frame.Destroy()


@atk
def test_a_lists_access_key_goes_to_the_list_not_its_scroll_pane(app):
    """wxGTK points a label's access key at the control after it, at idle
    and again each time the tab order changes, and for a list box that was
    the scrolled window around it: Alt+M landed on "scroll pane" (#786).
    Named through set_accessible_name, the scrolled window can't take focus,
    so wxGTK itself points the key at the list inside, every time. The
    multi-line box is a guard: wxGTK already gets it right."""
    import wx
    from thechatplace.ui.a11y import set_accessible_name

    def idle():
        # A yield runs wx's idle processing (wxEventLoopBase::YieldFor calls
        # ProcessIdle), so each window's OnInternalIdle and RealizeTabOrder.
        for _ in range(5):
            wx.GetApp().ProcessPendingEvents()
            wx.WakeUpIdle()
            wx.YieldIfNeeded()

    frame = wx.Frame(None)
    try:
        panel = wx.Panel(frame)
        plain_label = wx.StaticText(panel, label="&Plain:")
        plain = wx.ListBox(panel, choices=["One"])
        label = wx.StaticText(panel, label="&Messages:",
                              style=wx.ST_ELLIPSIZE_END | wx.ST_NO_AUTORESIZE)
        listbox = wx.ListBox(panel, choices=["One", "Two"])
        box_label = wx.StaticText(panel, label="&Your message:")
        box = wx.TextCtrl(panel, style=wx.TE_MULTILINE)
        button = wx.Button(panel, label="Send")
        set_accessible_name(listbox, "Messages")
        set_accessible_name(box, "Your message")
        frame.Show()
        idle()
        # wxGTK's own choice, for a list not named through the helper: the
        # scroll pane. This is what the fix is against.
        assert gtk_a11y.label_target_is_inner(plain_label, plain) is False
        assert gtk_a11y.label_target_is_inner(label, listbox) is True
        assert gtk_a11y.label_target_is_inner(box_label, box) is True
        # A control enabled again makes wxGTK point every label again.
        button.Disable()
        idle()
        button.Enable()
        idle()
        assert gtk_a11y.label_target_is_inner(label, listbox) is True
        assert gtk_a11y.label_target_is_inner(box_label, box) is True
        # A label set again (a chat's name in it) keeps where its key goes.
        label.SetLabel("&Messages in Visual probe:")
        idle()
        assert gtk_a11y.label_target_is_inner(label, listbox) is True
    finally:
        frame.Destroy()


@atk
def test_gtks_cursor_goes_to_the_selected_row(app):
    """wx's SetSelection leaves GTK's cursor behind, so the arrow keys went on
    from another row (#830)."""
    import wx
    frame = wx.Frame(None)
    try:
        listbox = wx.ListBox(frame, choices=["One", "Two", "Three"])
        chosen = []
        listbox.Bind(wx.EVT_LISTBOX, lambda e: chosen.append(e.GetSelection()))
        frame.Show()
        listbox.SetSelection(0)
        gtk_a11y.set_list_cursor(listbox, 0)
        assert gtk_a11y.list_cursor(listbox) == 0
        # One event came by here on CI, for row 0, as the first cursor was made;
        # moving it to the selected row, which is what Alt+L does, sends none.
        chosen.clear()
        listbox.SetSelection(2)
        assert gtk_a11y.list_cursor(listbox) == 0, "what this is against"
        assert gtk_a11y.set_list_cursor(listbox, 2)
        assert (listbox.GetSelection(), gtk_a11y.list_cursor(listbox)) == (2, 2)
        assert not gtk_a11y.set_list_cursor(listbox, 2)  # there already
        assert chosen == []
    finally:
        frame.Destroy()


@atk
def test_the_selected_row_gets_the_rest_of_its_message(app):
    import wx
    from thechatplace.ui.a11y import refresh_list_item, set_list_items_accessible
    frame = wx.Frame(None)
    try:
        listbox = wx.ListBox(frame, choices=["You: first", "Claude: ## Plan"])
        full = ["You: first, and more.", "Claude: Plan. Step one."]
        set_list_items_accessible(listbox, lambda: "Messages in Garden",
                                  lambda index: full[index])
        assert gtk_a11y.get_label(listbox) == "Messages in Garden"
        listbox.SetSelection(1)
        refresh_list_item(listbox)
        assert gtk_a11y.get_row_description(listbox, 1) == "Step one."
    finally:
        frame.Destroy()


@atk
def test_status_bar_parts_are_labels_in_a_status_bar(app):
    import wx
    from thechatplace.ui.statusbar import StatusParts
    frame = wx.Frame(None, size=(800, 300))
    try:
        bar = frame.CreateStatusBar(1)
        parts = StatusParts(bar)
        text = parts.add_text("message", "Status", -3, "Ready.")
        parts.set("message", "Loaded Garden, 4 messages.")
        assert gtk_a11y.get_role(text) == gtk_a11y.role_number("label")
        assert gtk_a11y.get_label(text) == "Loaded Garden, 4 messages."
        assert gtk_a11y.get_role(bar) == gtk_a11y.role_number("statusbar")
        assert bar.GetStatusText(0) == ""  # the field would show through a button
    finally:
        frame.Destroy()


def test_alt_on_its_own_is_a_tap_and_alt_with_a_key_isnt():
    alt, f, ctrl_mask = 0xFFE9, ord("f"), 0x4
    tap = gtk_a11y.AltTap()
    tap.press(alt, 0)
    assert tap.release(alt, 0x8)  # Mod1 (Alt) is still in the state as it's released
    tap.press(alt, 0)
    tap.press(alt, 0x8)  # held: the press repeats
    assert tap.release(alt, 0x8)
    # Alt+F opens File itself; its release isn't a tap.
    tap.press(alt, 0)
    tap.press(f, 0x8)
    assert not tap.release(alt, 0x8)
    # Ctrl+Alt isn't Alt on its own.
    tap.press(alt, ctrl_mask)
    assert not tap.release(alt, ctrl_mask | 0x8)
    # Alt+Tab away and back: the release after the focus comes back.
    tap.press(alt, 0)
    tap.focus_changed()
    assert not tap.release(alt, 0x8)
    # AltGr isn't Alt.
    tap.press(0xFE03, 0)
    assert not tap.release(0xFE03, 0)


def _send_key(wx, frame, keyval, state, kind, keycode=0):
    """A key press (8) or release (9) given to GTK as the X server would."""
    assert gtk_a11y.send_key(frame, keyval, state, release=kind == 9)
    for _ in range(10):
        wx.Yield()


def _until_active(wx, frame, seconds=3.0):
    """Let a shown window settle: with a window manager (CI's Orca job runs
    these under openbox) it becomes active a moment later, and the focus
    arriving between a key's press and release reset the Alt tap, so the test
    failed now and then (#428)."""
    import time
    end = time.time() + seconds
    while time.time() < end and not frame.IsActive():
        wx.Yield()
        time.sleep(0.02)
    for _ in range(20):
        wx.Yield()


@atk
def test_a_tap_of_alt_is_seen_past_wxs_own_key_handling(app):
    """wxGTK's handler on the window stops its key-press-event, so the keys
    are watched with GTK's key snooper. Alt with another key isn't a tap."""
    import wx
    frame = wx.Frame(None)
    try:
        listbox = wx.ListBox(frame, choices=["One"])
        frame.Show()
        listbox.SetFocus()
        _until_active(wx, frame)
        taps = []
        assert gtk_a11y.watch_alt_tap(frame, lambda: taps.append(1))
        alt, x = 0xFFE9, ord("x")
        _send_key(wx, frame, alt, 0, 8, 64)
        _send_key(wx, frame, alt, 0x8, 9, 64)
        assert taps == [1]
        _send_key(wx, frame, alt, 0, 8, 64)
        _send_key(wx, frame, x, 0x8, 8, 53)
        _send_key(wx, frame, x, 0x8, 9, 53)
        _send_key(wx, frame, alt, 0x8, 9, 64)
        assert taps == [1]
    finally:
        frame.Destroy()
    for _ in range(10):
        wx.Yield()
    # The snooper outlives the window it watched, and does nothing then.
    other = wx.Frame(None)
    try:
        other.Show()
        for _ in range(10):
            wx.Yield()
        _send_key(wx, other, 0xFFE9, 0, 8, 64)
        _send_key(wx, other, 0xFFE9, 0x8, 9, 64)
        assert taps == [1]
    finally:
        other.Destroy()


@atk
def test_alt_puts_the_keyboard_in_the_menu_bar_as_f10_does(app):
    """The tap presses F10, GTK's key for the menu bar."""
    import ctypes
    import wx
    frame = wx.Frame(None)
    try:
        bar = wx.MenuBar()
        menu = wx.Menu()
        menu.Append(wx.ID_NEW, "&New Session")
        bar.Append(menu, "&File")
        bar.Append(wx.Menu(), "&View")
        frame.SetMenuBar(bar)
        wx.ListBox(frame, choices=["One"]).SetFocus()
        frame.Show()
        _until_active(wx, frame)
        assert gtk_a11y.watch_alt_tap(frame, lambda: gtk_a11y.press_menu_bar_key(frame))
        _send_key(wx, frame, 0xFFE9, 0, 8)
        _send_key(wx, frame, 0xFFE9, 0x8, 9)
        for _ in range(20):
            wx.Yield()
        gtk = gtk_a11y._load()[0]
        gtk.gtk_menu_shell_get_selected_item.restype = ctypes.c_void_p
        gtk.gtk_menu_shell_get_selected_item.argtypes = [ctypes.c_void_p]
        gtk.gtk_menu_item_get_label.restype = ctypes.c_char_p
        gtk.gtk_menu_item_get_label.argtypes = [ctypes.c_void_p]
        gtk.gtk_menu_shell_deactivate.argtypes = [ctypes.c_void_p]
        shell = gtk_a11y._menu_bar(bar)
        selected = gtk.gtk_menu_shell_get_selected_item(shell)
        assert selected and b"File" in gtk.gtk_menu_item_get_label(selected)
        gtk.gtk_menu_shell_deactivate(shell)
    finally:
        frame.Destroy()


@atk
def test_no_event_being_handled_is_no_activation():
    """The real call (#824): nothing is being pressed here. Real keys are in
    tools/orca_speech.py's Express steps."""
    pytest.importorskip("wx")
    from thechatplace.ui import gtk_a11y
    assert gtk_a11y.activated_by() is None


@atk
def test_settings_check_boxes_after_a_group_keep_their_own_label(app):
    """wxGTK makes a group box's or radio box's label the label of the
    control after it, and Orca read that instead of the control's name:
    "Reading messages check box" for Open full messages as a formatted page,
    and "Announcements, Announce when..." (#939). Settings takes them away
    at idle; none is left once it has shown."""
    import wx
    from thechatplace.ui.dialogs import SettingsDialog
    owner = wx.Frame(None)
    dialog = SettingsDialog(owner, speech.SpeechSettings(), speech.default_options(),
                            clear_recent=lambda: None)
    try:
        dialog.Show()
        for _ in range(25):
            wx.GetApp().ProcessPendingEvents()
            wx.WakeUpIdle()
            wx.YieldIfNeeded()
        assert gtk_a11y.forget_labels(dialog.formatted) == 0
        assert gtk_a11y.forget_labels(dialog.all_sessions) == 0
    finally:
        dialog.Destroy()
        owner.Destroy()


# -- the focus and the window in front --------------------------------------------------------

class _DropDown:
    """A wx.Choice as GTK has it: emptied to be refilled, it loses the focus."""
    def __init__(self, labels, focused):
        self.labels, self.focused, self.asked = list(labels), focused, 0

    def GetStrings(self):
        return self.labels

    def Set(self, labels):
        self.labels, self.focused = list(labels), False

    def SetFocus(self):
        self.focused, self.asked = True, self.asked + 1


@pytest.mark.parametrize("focused", [True, False])
def test_a_drop_down_refilled_under_you_keeps_the_focus(monkeypatch, focused):
    """New Session's Effort, as Codex's list came in (#996)."""
    from thechatplace.ui.dialogs import _refill
    monkeypatch.setattr(gtk_a11y, "holds_focus", lambda choice: choice.focused)
    choice = _DropDown(["High (remembered)"], focused)
    _refill(choice, ["Low", "High"])
    assert choice.labels == ["Low", "High"] and choice.asked == focused
    _refill(choice, ["Low", "High"])  # the same again: nothing is touched
    assert choice.asked == focused


@atk
def test_gtks_own_word_on_whether_a_drop_down_has_the_focus(app):
    """Which wx doesn't have when you came to it with Tab, and not after GTK
    took the focus from it, refilled (#996)."""
    import wx
    from thechatplace.ui.dialogs import _refill
    window = wx.Frame(None)
    try:
        panel = wx.Panel(window)
        first, second = wx.Choice(panel, choices=["a"]), wx.Choice(panel, choices=["b"])
        window.Show()
        second.SetFocus()
        assert gtk_a11y.holds_focus(second) and not gtk_a11y.holds_focus(first)
        _refill(first, ["a", "c"])
        assert gtk_a11y.holds_focus(second)
        _refill(second, ["b", "d"])
        assert gtk_a11y.holds_focus(second)
        second.Set(["e", "f"])
        assert not gtk_a11y.holds_focus(second)  # why _refill puts it back
    finally:
        window.Destroy()


def test_the_window_in_front_while_no_control_has_the_focus(monkeypatch):
    """wx.GetActiveWindow is the control with the focus on Linux, and None on a
    drop-down you came to with Tab; an announcement then went to another
    voice, as if the app were in the background (#996)."""
    import wx
    from thechatplace.ui import main_frame

    class Window(wx.TopLevelWindow):
        def __init__(self, active):  # never made: only asked
            self.active = active

        def IsActive(self):
            return self.active
    behind, front = Window(False), Window(True)
    monkeypatch.setattr(wx, "GetActiveWindow", lambda: None)
    monkeypatch.setattr(wx, "GetTopLevelWindows", lambda: [behind, object(), front])
    monkeypatch.setattr(gtk_a11y, "IS_LINUX", True)
    assert main_frame._active_top_level() is front
    front.active = False
    assert main_frame._active_top_level() is None
    monkeypatch.setattr(gtk_a11y, "IS_LINUX", False)
    assert main_frame._active_top_level() is None
