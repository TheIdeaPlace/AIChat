"""Start The Chat Place."""
from __future__ import annotations

import getpass
import os
import sys
import threading
import time
import traceback
from pathlib import Path
from typing import Optional

from . import __version__, build_info, platform_paths
from .ui_text import key_name

APP_TITLE = "The Chat Place"


def error_log_path() -> Path:
    return platform_paths.app_data_dir() / "error.log"


def log_exception(exc_type, exc, tb, where: str = "", path: Optional[Path] = None) -> None:
    """Append an unhandled exception to error.log. Never raises."""
    path = path or error_log_path()
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        with open(path, "a", encoding="utf-8") as handle:
            stamp = time.strftime("%Y-%m-%d %H:%M:%S")
            handle.write(f"--- {stamp} The Chat Place {build_info.describe()} {where}\n")
            handle.write("".join(traceback.format_exception(exc_type, exc, tb)))
    except Exception:  # noqa: BLE001
        pass


def install_error_logging() -> None:
    """Unhandled exceptions (main thread, worker threads, wx handlers) go to
    error.log in The Chat Place's folder as well as stderr, which pythonw drops."""
    previous = sys.excepthook

    def hook(exc_type, exc, tb):
        log_exception(exc_type, exc, tb, "main thread")
        try:
            previous(exc_type, exc, tb)
        except Exception:  # noqa: BLE001
            pass

    def thread_hook(args):
        log_exception(args.exc_type, args.exc_value, args.exc_traceback,
                      f"thread {getattr(args.thread, 'name', '?')}")

    sys.excepthook = hook
    threading.excepthook = thread_hook


def is_hub_window_title(title: str) -> bool:
    return title == APP_TITLE or title.endswith(f" — {APP_TITLE}")


def smoke_test(out_path: str) -> int:
    """Check a packaged build has everything it needs, without opening a
    window, and write what was found as JSON. CI runs the built exe with
    ``--smoke-test <file>`` to catch a missing module or data file before
    anything is signed or published."""
    import json

    from . import speech, updater

    # "build": which build this is, so a smoke report names its commit.
    report = {"version": __version__, "build": build_info.describe(),
              "frozen": bool(getattr(sys, "frozen", False))}
    problems = []
    try:
        import wx

        report["wx"] = wx.version()
        from .ui import main_frame  # noqa: F401 - imported to prove it's bundled
        from .ui import mac_keys  # noqa: F401 - imported only in main(), before the window
        from .providers.codex import CodexProvider  # noqa: F401 - no process on import
        report["codex_reader"] = True
        from .providers.codex_runtime import CodexChatRuntime  # noqa: F401
        report["codex_execution"] = True
        from .providers.codex_api import CodexApiProvider  # noqa: F401
        from . import openai_billing, openai_prices  # noqa: F401
        from .model_details import describe_models  # noqa: F401 - bundled chooser explanations
        report["model_details"] = True
        report["codex_api"] = True
        from .providers.codex_aside import CodexAsideRunner  # noqa: F401
        from .ui.codex_tools_host import CodexConnectedTools  # noqa: F401
        report['codex_features'] = True
        from .providers.codex_permissions import CodexPermissionStore  # noqa: F401
        report["codex_permissions"] = True
        from .providers.copilot import CopilotProvider  # noqa: F401 - no process on import
        report["copilot_reader"] = True
        from .providers.copilot_runtime import CopilotChatRuntime  # noqa: F401 - no process on import
        report["copilot_execution"] = True
        from .muse_account import AccountConnection  # noqa: F401 - no process on import
        from .muse_signin import check as check_muse  # noqa: F401
        report["muse_setup"] = True
        from .providers.muse import MuseProvider  # noqa: F401 - no process on import
        from .providers.muse_connection import HistoryConnection  # noqa: F401
        from .providers.muse_input import build_input  # noqa: F401 - imported when attaching
        from .ui.image_shrink import shrink_image  # noqa: F401 - imported when sending images
        report["muse_reader"] = True
        # Usage and Spending: imported only when it opens or a figure is saved.
        from .providers import usage_sources  # noqa: F401
        from .claude_usage_check import run_check  # noqa: F401
        from .ui.usage_spending_dialog import UsageSpendingDialog  # noqa: F401
        report["usage_and_spending"] = True
    except Exception as exc:  # noqa: BLE001
        problems.append(f"wx/ui: {exc}")
    try:
        # Back Up Now (#433): its collectors, tomllib, and SQLite's backup
        # API (the Linux build uses the system's libsqlite3).
        from . import backup
        assert len(backup.default_collectors()) == 4
        from .backup_reader import BackupReader, ImportedSession
        from .providers.codex_archive import CodexArchive
        report['backup_reader'] = bool(BackupReader and ImportedSession and CodexArchive)
        from .history_keeper import HistoryKeeper  # noqa: F401
        from .retention import describe as describe_retention
        assert 'Claude' in describe_retention()
        report['kept_history'] = True
        import sqlite3
        source, copy = sqlite3.connect(":memory:"), sqlite3.connect(":memory:")
        source.execute("create table t(v)")
        source.backup(copy)
        report["backup"] = copy.execute("select count(*) from t").fetchone() == (0,)
        # Encrypted backups (#435): pyzipper and Cryptodome's compiled AES,
        # which a build could leave behind.
        import io
        import pyzipper
        buffer = io.BytesIO()
        with pyzipper.AESZipFile(buffer, "w", encryption=pyzipper.WZ_AES) as archive:
            archive.setpassword(b"smoke")
            archive.writestr("a", b"backup")
        with pyzipper.AESZipFile(buffer) as archive:
            archive.setpassword(b"smoke")
            report["backup_encryption"] = archive.read("a") == b"backup"
        if not report["backup_encryption"]:
            problems.append("backup: an encrypted round trip read back the wrong bytes")
    except Exception as exc:  # noqa: BLE001
        problems.append(f"backup: {exc}")
    try:
        # Formatted full messages (#190): markdown and its extensions, and
        # wx's WebView2 loader, which a build can leave behind.
        from .rendering import message_page
        report["markdown"] = "<h2>" in message_page("t", "## x")
        import wx.html2

        if sys.platform.startswith("linux"):
            # Informational: WebKitGTK is the system's, when it's installed.
            report["webkit_available"] = bool(
                wx.html2.WebView.IsBackendAvailable(wx.html2.WebViewBackendWebKit))
        elif sys.platform == "win32":
            loader = Path(wx.html2.__file__).parent / "WebView2Loader.dll"
            report["webview2_loader"] = loader.is_file()
            if not loader.is_file():
                problems.append(f"missing {loader}")
            # Informational: the runtime itself is the PC's, not the build's.
            report["webview2_available"] = bool(
                wx.html2.WebView.IsBackendAvailable(wx.html2.WebViewBackendEdge))
        else:
            # The Mac's WebKit is part of the system, and the formatted page
            # uses it (#119), so a build without it is broken.
            report["webkit_available"] = bool(
                wx.html2.WebView.IsBackendAvailable(wx.html2.WebViewBackendWebKit))
            if not report["webkit_available"]:
                problems.append("WebKit web view not available")
    except Exception as exc:  # noqa: BLE001
        problems.append(f"formatted messages: {exc}")
    try:
        import velopack  # noqa: F401

        report["velopack"] = True
    except Exception as exc:  # noqa: BLE001
        report["velopack"] = False
        if report["frozen"]:  # every built copy updates through it
            problems.append(f"velopack: {exc}")
    if report["frozen"] and report["velopack"]:
        # Informational: whether Velopack finds this copy's updater. Only a
        # packed app has one (on a Mac, Contents/MacOS/UpdateMac), so a
        # PyInstaller build that isn't packed yet says why not; build_macos.sh
        # requires a version here for the app that goes in the disk image.
        try:
            manager = updater._velopack_manager(updater.feed_url(__version__))
            report["updater"] = str(manager.get_current_version())
        except Exception as exc:  # noqa: BLE001
            report["updater"] = f"unavailable: {exc}"
    from . import sound_events
    from theideaplace_appkit import sounds as appkit_sounds  # noqa: F401 - that it's bundled
    for name in sound_events.missing_built_ins():
        problems.append(f"missing sound {name}")
    # Sound schemes need app-kit's apps.json, and the gallery needs its signature check (#250).
    try:
        from . import sound_gallery
        from .ui import sound_gallery_dialog  # noqa: F401 - imported to prove it's bundled

        report["sound_schemes"] = ([(e.key, e.sound) for e in sound_events.APP.events]
                                   == [(e.key, e.sound) for e in sound_events.EVENTS])
        report["sound_gallery"] = sound_gallery.check()
    except Exception as exc:  # noqa: BLE001 - reported, not raised
        report["sound_schemes"] = report["sound_gallery"] = False
        problems.append(f"sound schemes: {exc}")
    if not (report["sound_schemes"] and report["sound_gallery"]):
        problems.append("sound schemes or the sound gallery can't work in this build")
    # Finding and running claude and codex is app-kit's (#910): bundled, and
    # its native-program check takes this very program for one.
    try:
        import theideaplace_appkit
        from theideaplace_appkit import cli_agents, codex_app_server  # noqa: F401
        report["cli_agents"] = theideaplace_appkit.__version__
        if report["frozen"] and not cli_agents.is_native_program(sys.executable):
            problems.append("cli_agents doesn't take this program for a native one")
    except Exception as exc:  # noqa: BLE001 - reported, not raised
        report["cli_agents"] = ""
        problems.append(f"cli_agents: {exc}")
    scripts = speech._script_dir()
    for name in speech.engine_script_names():
        if not (scripts / name).is_file():
            problems.append(f"missing speech script {scripts / name}")
    if sys.platform == "win32":
        # NVDA speech (#98): NV Access's client, a data file, and comtypes for
        # JAWS, imported only when JAWS is asked to speak.
        from . import screen_readers
        client = screen_readers.nvda_client_path()
        report["nvda_client"] = client.is_file()
        if not client.is_file():
            problems.append(f"missing NVDA controller client {client}")
        try:
            import comtypes.client  # noqa: F401
            report["comtypes"] = True
        except Exception as exc:  # noqa: BLE001
            report["comtypes"] = False
            problems.append(f"comtypes: {exc}")
    if not platform_paths.app_icon_path().is_file():
        # A build that left out the assets would fall back to a stock icon
        # without a word; the smoke test says so instead (#64).
        problems.append(f"missing icon {platform_paths.app_icon_path()}")
    if not platform_paths.user_guide_path().is_file():
        # Help, User Guide reads it (#104).
        problems.append(f"missing user guide {platform_paths.user_guide_path()}")
    # Links to sessions (#144): the parser, and (informational) what this
    # user's thechatplace:// links run on Windows, "" if nothing.
    from . import links

    report["links"] = links.parse_link(links.PREFIX + "smoke-test") == "smoke-test"
    if not report["links"]:
        problems.append("thechatplace:// links don't parse")
    if sys.platform == "win32" or sys.platform.startswith("linux"):
        report["link_registration"] = platform_paths.url_scheme_command() or ""
    if sys.platform.startswith("linux"):
        # Orca's way in for names and announcements (ui/gtk_a11y.py, orca.py).
        from . import orca  # noqa: F401 - imported lazily by the speaker
        from .ui import gtk_a11y
        report["atk"] = gtk_a11y._load() is not None
        if not report["atk"]:
            problems.append("GTK 3 and ATK can't be loaded, so Orca gets no names")
    # The session tools' server (#165): the app started as Claude Code starts
    # it, answering over its stdin and stdout.
    try:
        from . import session_tools_mcp
        report["session_tools"] = session_tools_mcp.self_test()
    except Exception as exc:  # noqa: BLE001
        problems.append(f"session tools server: {exc}")
    lookup = platform_paths.find_claude()
    report["claude"] = lookup.path or lookup.problem
    report["data_outside_install"] = updater.data_is_outside_install_dir()
    report["problems"] = problems
    try:
        Path(out_path).write_text(json.dumps(report, indent=2), encoding="utf-8")
    except OSError:
        return 2
    return 1 if problems else 0


def register_links_in_background() -> None:
    """Windows: make sure thechatplace:// links (#144) open this copy, if it's
    the installed one; Velopack's install hook does it too, but a copy
    installed before links existed, or a registration someone removed, is
    put right here. Linux: the same for an AppImage, whose desktop entry
    also puts it in the desktop's menu; nothing installs one, so this is
    where it's made. A portable copy or a source run never registers. Off
    the UI thread, and it never stops the app starting."""
    if not getattr(sys, "frozen", False):
        return
    if sys.platform.startswith("linux"):
        # The AppImage file itself, not the program inside it, which is
        # mounted somewhere new at every start.
        executable, installed = os.environ.get("APPIMAGE", ""), bool(os.environ.get("APPIMAGE"))
    elif sys.platform == "win32":
        executable, installed = sys.executable, None
    else:
        return

    def work():
        from . import links, updater
        try:
            known = installed if installed is not None else updater.is_installed_copy(__version__)
            updater.logger.info("link registration: %s",
                                links.ensure_registered(known, executable))
        except Exception as exc:  # noqa: BLE001
            updater.logger.error("link registration failed: %s", exc)

    threading.Thread(target=work, name="links", daemon=True).start()


def hand_link_to_running_copy(link: str) -> bool:
    """Leave ``link`` for the copy that's running, which looks for it every
    second (platform_paths.drop_link). False if it couldn't be left."""
    try:
        platform_paths.drop_link(link)
        return True
    except OSError:
        return False


def _remove_leftover_restore_files():
    """What an earlier restore couldn't delete from the temp folder (#494)."""
    try:
        from .backup_reader import remove_leftover_scratch
        remove_leftover_scratch(older_than=0)
    except Exception:  # noqa: BLE001 - it tries again at the next start
        pass


def main(argv: Optional[list] = None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    if argv[:1] == ["--session-tools-mcp"]:
        # The session tools' MCP server (#165), started by Claude Code for a
        # turn The Chat Place runs: no window, no updater, nothing on stdout
        # but the protocol.
        from . import session_tools_mcp
        try:
            return session_tools_mcp.main(argv[1:])
        except Exception:  # noqa: BLE001 - recorded where the app's errors go
            log_exception(*sys.exc_info(), "session tools server")
            return 1
    # Linux, built app: what it starts gets the system's libraries.
    platform_paths.restore_system_library_path()
    from . import links

    # Started with a thechatplace:// link (#144): that's all this start is
    # about, and nothing else on the command line counts.
    link = links.link_argument(argv)
    if link is not None:
        argv = []
    # Velopack's install/update/uninstall hooks first: Update.exe starts the
    # app with hook arguments and expects it to exit, before anything else.
    from . import updater

    # Logging before the hooks, so a failed install or update hook is recorded.
    updater.configure_logging()
    updater.bootstrap(argv if link is None else [link])
    if "--sound-gallery" in argv:
        # Browse Gallery from a gallery of your own, for testing: a folder, or http on this
        # computer (app-kit's sounds/SCHEMES.md).
        index = argv.index("--sound-gallery")
        if index + 1 < len(argv):
            from . import sound_gallery
            sound_gallery.base_override = argv[index + 1]
    if "--smoke-test" in argv:
        index = argv.index("--smoke-test")
        target = argv[index + 1] if index + 1 < len(argv) else "smoke-test.json"
        return smoke_test(target)
    install_error_logging()
    try:
        import wx
    except ImportError:
        print("The Chat Place needs wxPython: pip install -r requirements.txt", file=sys.stderr)
        return 1
    from .ui.main_frame import MainFrame

    class ChatPlaceApp(wx.App):
        """A Mac hands a thechatplace:// link to the running app as an Apple
        event, which wx turns into MacOpenURL. One can come before the window
        exists (the app was started by the link), so it waits for it."""
        # Class attributes, not set in OnInit: wxOSX can deliver the link
        # that started the app before OnInit runs. There is only ever one
        # app object, so the class-level list isn't shared with anything.
        frame = None
        waiting: list = []

        def MacOpenURL(self, url):  # noqa: N802 - wx's name
            if self.frame is not None and self.frame:
                self.frame.open_link(url)
            else:
                self.waiting.append(url)

    # Before the first window: Windows then doesn't stretch the app (#185),
    # and Linux knows the app by its name.
    platform_paths.make_dpi_aware()
    platform_paths.set_program_name()
    app = ChatPlaceApp(False)
    app.SetAppName(APP_TITLE)
    # A Mac: no Command+letter on buttons, so Command+V and the rest always
    # do their jobs (#675), before the first button is made. Nothing elsewhere.
    from .ui import default_button, mac_keys
    mac_keys.install(app)
    # Windows: a dialog's default button stays the default as focus moves
    # through its buttons and back, as in Windows' own dialogs.
    default_button.install(app)
    # One copy at a time: two would both run turns, announce everything
    # twice, and write the same session list.
    checker = wx.SingleInstanceChecker(f"TheChatPlace-{getpass.getuser()}")
    if checker.IsAnotherRunning():
        if link is not None and hand_link_to_running_copy(link):
            # The running copy opens it and comes forward itself; bringing
            # it forward from here as well gets past Windows' focus rules.
            platform_paths.bring_window_forward(is_hub_window_title)
            return 0
        if not platform_paths.bring_window_forward(is_hub_window_title):
            wx.MessageBox(key_name("The Chat Place is already running. Switch to it with Alt+Tab."),
                          APP_TITLE, wx.OK | wx.ICON_INFORMATION)
        return 0
    threading.Thread(target=_remove_leftover_restore_files, name="restore-leftovers",
                     daemon=True).start()
    frame = MainFrame()
    app.frame = frame
    frame.Centre()
    frame.Show()
    # On a Mac, the window can be in front while another app keeps the menu
    # bar (and VO+M); see mac_a11y.activate_app. Does nothing elsewhere.
    from .ui import mac_a11y
    mac_a11y.activate_app()
    pending = ([link] if link is not None else []) + app.waiting
    app.waiting = []
    for each in pending:
        frame.open_link(each)
    register_links_in_background()
    app.MainLoop()
    del checker
    return 0


if __name__ == "__main__":
    sys.exit(main())
