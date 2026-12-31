"""The visual probe (#155): open each of The Chat Place's screens on made-up
data, and save a picture of it and a JSON description of its controls.

    python tools/ui_probe.py --out probe-run [--tag light-100] [--surface main-own ...]
    python tools/ui_probe.py --list

It shows real windows, so on Windows run it in the test VM (``tools/ui_probe_vm.ps1``
does that, for every variant in ``tools/ui_probe_plan.json``), never on a PC
someone is using with a screen reader. The data is the hidden-window tests'
(``tests/fake_env.py``): no real sessions, %APPDATA%, claude, speech or web
profile.

Each surface gets a new window on fresh data, so no surface's state reaches
the next, and one surface photographed alone looks as it does in a full run.
It's opened the way a person opens it, through the frame's own menu handler,
wherever made-up data can get it there. A modal dialog is caught by a timer
while it is open, photographed, then cancelled.

The JSON beside each picture lists every control with its class, label,
rectangle and best size, and flags text that doesn't fit, controls on top of
each other and controls outside the window. ``tests/test_ui_probe.py`` opens
every surface on a hidden window to check each still shows its dialog, and
that every dialog has a surface.

Ages ("active 1 hour ago") are relative to when the probe runs, so they read
the same in every run; the clock itself isn't fixed.
"""
from __future__ import annotations

import argparse
import contextlib
import ctypes
import json
import os
import platform
import shutil
import subprocess
import sys
import tempfile
import time
import traceback
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tests"))

import wx  # noqa: E402

from thechatplace import platform_paths  # noqa: E402

IS_WINDOWS = sys.platform == "win32"
IS_MAC = sys.platform == "darwin"
IS_LINUX = sys.platform.startswith("linux")

#: How long a window must stay open before it's photographed, so its first
#: paint (and a list's first selection) has happened.
SETTLE_SECONDS = 0.8
#: The formatted view draws in another process; it gets longer.
WEBVIEW_SETTLE_SECONDS = 2.5
DIALOG_TIMEOUT_SECONDS = 20.0
DEFAULT_SIZE = (1000, 720)
NEVER_DREW = "the web page never drew"


# -- capture ------------------------------------------------------------------------------

@contextlib.contextmanager
def _physical_pixels():
    """Measure and copy in the screen's real pixels. The app and the probe
    are DPI aware now (#185), so this changes nothing for them; it's kept for
    a probe run of an older, unaware build, which Windows stretches."""
    user32 = ctypes.windll.user32
    user32.SetThreadDpiAwarenessContext.restype = ctypes.c_void_p
    user32.SetThreadDpiAwarenessContext.argtypes = [ctypes.c_void_p]
    PER_MONITOR_AWARE_V2 = ctypes.c_void_p(-4)
    previous = user32.SetThreadDpiAwarenessContext(PER_MONITOR_AWARE_V2)
    try:
        yield
    finally:
        if previous:
            user32.SetThreadDpiAwarenessContext(ctypes.c_void_p(previous))


def _window_rect(hwnd):
    rect = (ctypes.c_long * 4)()
    ctypes.windll.user32.GetWindowRect(ctypes.c_void_p(hwnd), ctypes.byref(rect))
    return tuple(rect)


def _frame_bounds(hwnd):
    """The window's visible rectangle on screen: GetWindowRect includes
    Windows 10/11's invisible resize border, which would show as a margin."""
    rect = (ctypes.c_long * 4)()
    DWMWA_EXTENDED_FRAME_BOUNDS = 9
    if ctypes.windll.dwmapi.DwmGetWindowAttribute(
            ctypes.c_void_p(hwnd), DWMWA_EXTENDED_FRAME_BOUNDS, ctypes.byref(rect),
            ctypes.sizeof(rect)) != 0:
        return None
    return tuple(rect)


def _one_colour(bitmap) -> bool:
    """True if a grid of samples across the picture are all the same colour:
    what a capture that couldn't draw the window looks like."""
    image = bitmap if isinstance(bitmap, wx.Image) else bitmap.ConvertToImage()
    w, h = image.GetWidth(), image.GetHeight()
    if w < 2 or h < 2:
        return True
    seen = set()
    for y in range(1, h, max(1, h // 12)):
        for x in range(1, w, max(1, w // 12)):
            seen.add((image.GetRed(x, y), image.GetGreen(x, y), image.GetBlue(x, y)))
            if len(seen) > 1:
                return False
    return True


def _screen_copy(left, top, width, height) -> wx.Bitmap:
    bitmap = wx.Bitmap(width, height)
    dc = wx.MemoryDC(bitmap)
    dc.Blit(0, 0, width, height, wx.ScreenDC(), left, top)
    dc.SelectObject(wx.NullBitmap)
    return bitmap


@contextlib.contextmanager
def _on_top(window):
    """The window above every other while the screen is copied, then back.
    Raise() isn't enough: Windows won't let a background process come in
    front of the window that has the foreground, and on a fresh VM that can
    be its own Get Started or OneDrive window, which then came out in the
    picture (#155)."""
    user32 = ctypes.windll.user32
    hwnd = ctypes.c_void_p(window.GetHandle())
    GWL_EXSTYLE, WS_EX_TOPMOST = -20, 0x8
    already = bool(user32.GetWindowLongW(hwnd, GWL_EXSTYLE) & WS_EX_TOPMOST)
    flags = 0x1 | 0x2 | 0x10  # SWP_NOSIZE | SWP_NOMOVE | SWP_NOACTIVATE
    try:
        window.Raise()
        if not already and not _set_window_pos(hwnd, -1, flags):  # HWND_TOPMOST
            print(f"  (couldn't put the window on top: error {ctypes.GetLastError()})")
        _pump(0.4)
        yield
    finally:
        if not already:
            _set_window_pos(hwnd, -2, flags)  # HWND_NOTOPMOST


_SetWindowPos = None


def _set_window_pos(hwnd, after: int, flags: int) -> bool:
    global _SetWindowPos
    if _SetWindowPos is None:
        _SetWindowPos = ctypes.WinDLL("user32", use_last_error=False).SetWindowPos
        _SetWindowPos.argtypes = [ctypes.c_void_p, ctypes.c_void_p, ctypes.c_int, ctypes.c_int,
                                  ctypes.c_int, ctypes.c_int, ctypes.c_uint]
        _SetWindowPos.restype = ctypes.c_bool
    return _SetWindowPos(hwnd, ctypes.c_void_p(after), 0, 0, 0, 0, flags)


def _work_area():
    """The primary screen less the taskbar, in the calling thread's pixels."""
    rect = (ctypes.c_long * 4)()
    SPI_GETWORKAREA = 0x0030
    ctypes.windll.user32.SystemParametersInfoW(SPI_GETWORKAREA, 0, ctypes.byref(rect), 0)
    return tuple(rect)


def _print_window(window):
    """The window as it draws itself, at its own (unscaled) size, whatever
    covers it on screen: PrintWindow with PW_RENDERFULLCONTENT, which
    includes WebView2's page. None if Windows couldn't."""
    hwnd = window.GetHandle()
    left, top, right, bottom = _window_rect(hwnd)
    bitmap = wx.Bitmap(right - left, bottom - top)
    dc = wx.MemoryDC(bitmap)
    PW_RENDERFULLCONTENT = 2
    ok = ctypes.windll.user32.PrintWindow(ctypes.c_void_p(hwnd), ctypes.c_void_p(dc.GetHandle()),
                                          PW_RENDERFULLCONTENT)
    dc.SelectObject(wx.NullBitmap)
    return bitmap if ok else None


def _capture_windows(window: wx.TopLevelWindow) -> tuple[wx.Bitmap, str]:
    """At 100%: PrintWindow with PW_RENDERFULLCONTENT, which includes the
    formatted view's WebView2 (drawn by another process), or a screen copy
    if that came back blank. When Windows is stretching the window (scaling
    above 100%), a screen copy in real pixels, which is what a person sees.
    Cropped to the visible frame either way."""
    hwnd = window.GetHandle()
    logical = _window_rect(hwnd)
    with _physical_pixels():
        physical = _window_rect(hwnd)
        bounds = _frame_bounds(hwnd) or physical
        stretched = (physical[2] - physical[0]) != (logical[2] - logical[0])
        if stretched:
            # Only what's on screen above the taskbar: a dialog taller than
            # the screen runs under it (#186), and the taskbar's own icons,
            # which differ run to run, would show as changes.
            wl, wt, wr, wb = _work_area()
            bl, bt = max(bounds[0], wl), max(bounds[1], wt)
            br, bb = min(bounds[2], wr), min(bounds[3], wb)
            if br <= bl or bb <= bt:
                raise RuntimeError("the window is outside the screen's work area")
            with _on_top(window):
                return _screen_copy(bl, bt, br - bl, bb - bt), "screen copy (stretched by Windows)"
    left, top, right, bottom = physical
    width, height = right - left, bottom - top
    bitmap = _print_window(window)
    method = "PrintWindow"
    if bitmap is None or _one_colour(bitmap):
        with _on_top(window):
            bitmap = _screen_copy(left, top, width, height)
        method = "screen copy"
    bl, bt, br, bb = bounds
    crop = wx.Rect(bl - left, bt - top, br - bl, bb - bt)
    if crop.width > 0 and crop.height > 0 and wx.Rect(0, 0, width, height).Contains(crop):
        bitmap = bitmap.GetSubBitmap(crop)
    return bitmap, method


def _capture_mac(window, path: Path) -> str:
    """``screencapture -l``: the window alone, without its shadow. Needs
    Screen Recording permission for the terminal running the probe; without
    it the picture is an empty frame, which the blank check catches."""
    from thechatplace.ui import mac_a11y
    view = ctypes.c_void_p(window.GetHandle())
    nswindow = mac_a11y._send(view, "window")
    number = mac_a11y._send(ctypes.c_void_p(nswindow), "windowNumber", restype=ctypes.c_long)
    subprocess.run(["screencapture", "-x", "-o", "-l", str(number), str(path)], check=True)
    return "screencapture"


def _capture_gtk(window, path: Path) -> str:
    """Linux: GTK draws the window into a picture (``gtk_widget_draw``), so
    another window on top of it, or none of it being on screen yet, doesn't
    matter, as it would for a copy of the screen. The window manager's
    frame isn't part of it."""
    gtk = ctypes.CDLL("libgtk-3.so.0")
    cairo = ctypes.CDLL("libcairo.so.2")
    vp = ctypes.c_void_p
    gtk.gtk_widget_get_allocated_width.argtypes = [vp]
    gtk.gtk_widget_get_allocated_height.argtypes = [vp]
    gtk.gtk_widget_draw.argtypes = [vp, vp]
    cairo.cairo_image_surface_create.restype = vp
    cairo.cairo_image_surface_create.argtypes = [ctypes.c_int, ctypes.c_int, ctypes.c_int]
    cairo.cairo_create.restype = vp
    cairo.cairo_create.argtypes = [vp]
    cairo.cairo_surface_write_to_png.argtypes = [vp, ctypes.c_char_p]
    cairo.cairo_destroy.argtypes = [vp]
    cairo.cairo_surface_destroy.argtypes = [vp]
    widget = vp(int(window.GetGtkWidget()))
    width = gtk.gtk_widget_get_allocated_width(widget)
    height = gtk.gtk_widget_get_allocated_height(widget)
    surface = cairo.cairo_image_surface_create(0, width, height)  # CAIRO_FORMAT_ARGB32
    context = cairo.cairo_create(surface)
    try:
        gtk.gtk_widget_draw(widget, context)
        if cairo.cairo_surface_write_to_png(surface, str(path).encode()) != 0:
            raise RuntimeError(f"couldn't save {path}")
    finally:
        cairo.cairo_destroy(context)
        cairo.cairo_surface_destroy(surface)
    return "gtk_widget_draw"


def capture(window: wx.TopLevelWindow, path: Path) -> str:
    """Save a PNG of ``window`` to ``path``; returns how it was taken."""
    window.Refresh()
    window.Update()
    _pump(0.1)
    if IS_MAC:
        method = _capture_mac(window, path)
    elif IS_LINUX:
        method = _capture_gtk(window, path)
    else:
        if IS_WINDOWS:
            bitmap, method = _capture_windows(window)
        else:
            rect = window.GetScreenRect()
            bitmap, method = _screen_copy(rect.x, rect.y, rect.width, rect.height), "screen copy"
        if not bitmap.SaveFile(str(path), wx.BITMAP_TYPE_PNG):
            raise RuntimeError(f"couldn't save {path}")
    if _one_colour(wx.Image(str(path))):
        raise RuntimeError(f"the picture is blank ({method})")
    return method


# -- describing the controls -------------------------------------------------------------

#: Controls whose text is drawn at its natural size: one smaller than its
#: best size is cutting text off.
_TEXT_CONTROLS = (wx.StaticText, wx.Button, wx.CheckBox, wx.RadioButton, wx.StaticBox)


def _class_name(control) -> str:
    """wx's own name for the control's class: wxPython can hand back the wrong
    Python class for a control it didn't create itself (a StaticBoxSizer's
    group box comes back as a StatusBar)."""
    name = control.GetClassName()
    return name[2:] if name.startswith("wx") else name or type(control).__name__


def _label(control) -> str:
    try:
        return control.GetLabel()
    except Exception:  # noqa: BLE001
        return ""


def widest_row(listbox) -> int:
    """The width a list box needs inside its frame to show every row whole."""
    from thechatplace.ui.a11y import widest_row as widest
    return widest(listbox)


def describe(window: wx.TopLevelWindow) -> dict:
    """Every shown control under ``window``: class, name, label, rectangle
    (in the window's client coordinates), best size, and what looks wrong.
    Plain data, for the review and for comparing two runs."""
    origin = window.ClientToScreen(wx.Point(0, 0))
    client = window.GetClientSize()
    controls = []

    def walk(parent, depth, parent_index):
        for child in parent.GetChildren():
            if isinstance(child, wx.TopLevelWindow) or not child.IsShown():
                continue
            screen = child.GetScreenRect()
            rect = [screen.x - origin.x, screen.y - origin.y, screen.width, screen.height]
            best = child.GetBestSize()
            entry = {"class": _class_name(child), "name": child.GetName(),
                     "label": _label(child), "rect": rect, "best": [best.width, best.height],
                     "depth": depth, "parent": parent_index, "enabled": child.IsEnabled(),
                     "problems": []}
            # A label that ends in "..." on purpose (ST_ELLIPSIZE_*) shows
            # that it's shortened, and screen readers get it whole.
            ellipsized = isinstance(child, wx.StaticText) and child.HasFlag(
                wx.ST_ELLIPSIZE_START | wx.ST_ELLIPSIZE_MIDDLE | wx.ST_ELLIPSIZE_END)
            if ellipsized and entry["label"]:
                # Shortened is fine; too narrow to show even a little of it
                # isn't: less than a third of its text, or of "W...".
                needs = child.GetTextExtent(wx.Control.RemoveMnemonics(entry["label"])).width
                if screen.width + 1 < min(needs, max(needs // 3, child.GetTextExtent("W...").width)):
                    entry["problems"].append("text hidden: too narrow to show more than a sliver of it")
            elif isinstance(child, _TEXT_CONTROLS) and entry["label"]:
                if best.width > screen.width + 1 or best.height > screen.height + 1:
                    entry["problems"].append("text cut off: smaller than its best size")
            if isinstance(child, wx.ListBox):
                entry["items"] = [child.GetString(i) for i in range(min(child.GetCount(), 12))]
                entry["selection"] = child.GetSelection()
                # Lists whose rows are meant to be read whole on screen (most
                # lists are content, wider than any window, and are left be).
                # Measured row by row: wx's best size for a list box doesn't
                # always go by its rows.
                if getattr(child, "rows_must_fit", False) and \
                        widest_row(child) > child.GetClientSize().width:
                    entry["problems"].append("row cut off: the list is narrower than its "
                                             "longest row")
            elif isinstance(child, wx.TextCtrl):
                entry["value"] = child.GetValue()[:400]
            elif isinstance(child, wx.Choice):
                entry["value"] = child.GetStringSelection()
            # The status bar sits below the client area by design.
            if depth == 0 and not isinstance(child, wx.StatusBar):
                right, bottom = rect[0] + rect[2], rect[1] + rect[3]
                if (rect[0] < 0 or rect[1] < 0
                        or right > client.width + 1 or bottom > client.height + 1):
                    entry["problems"].append("outside the window")
            controls.append(entry)
            walk(child, depth + 1, len(controls) - 1)
    walk(window, 0, -1)
    _flag_overlaps(controls)
    return {"title": window.GetTitle(), "class": type(window).__name__,
            "size": list(window.GetSize()), "client": [client.width, client.height],
            "dpi": list(window.GetDPI()), "content_scale": window.GetContentScaleFactor(),
            "controls": controls}


def _flag_overlaps(controls):
    """Siblings (children of the same parent) whose rectangles cross. A group
    box's rectangle holds its options on purpose (#121), so a StaticBox is
    never counted, nor the panels that only hold other controls."""
    siblings = {}
    for entry in controls:
        if entry["class"] in ("StaticBox", "Panel", "ScrolledWindow"):
            continue
        siblings.setdefault(entry["parent"], []).append(entry)
    for group in siblings.values():
        for i, a in enumerate(group):
            ra = wx.Rect(*a["rect"])
            for b in group[i + 1:]:
                rb = wx.Rect(*b["rect"])
                if ra.width and ra.height and rb.width and rb.height and ra.Intersects(rb):
                    overlap = ra.Intersect(rb)
                    if overlap.width > 2 and overlap.height > 2:
                        a["problems"].append(f"overlaps {b['class']} {b['label'] or b['name']!r}")


# -- the made-up world ---------------------------------------------------------------------

FENCE = "`" * 3
LONG_MESSAGE = f"""## What changed

The upload test failed one run in ten because it read the progress file before the
writer had flushed it. It now waits for the writer to say it's done.

- `uploader.py`: flush and close before signalling
- `test_upload.py`: wait on the signal, not on a sleep

{FENCE}python
def finish(self):
    self._file.flush()
    self._file.close()
    self.done.set()
{FENCE}

| File | Lines added | Lines removed |
|---|---|---|
| uploader.py | 4 | 1 |
| test_upload.py | 6 | 3 |

See [the issue](https://github.com/example/repo/issues/42) for the history. A long line
follows so wrapping shows: {"wrapping " * 30}
"""


def build_world(root: Path, patch=setattr, empty: bool = False, formatted_view: bool = True) -> dict:
    """Install the fakes under ``root`` and write the probe's sessions. The
    session folders are real (Continue Here checks the folder is there)."""
    import fake_env
    from records import assistant_block, text_block, tool_result, tool_use_block, user_text
    from thechatplace import platform_paths
    from thechatplace.ui import main_frame

    env = fake_env.install(root, patch, formatted_view=formatted_view)
    patch(main_frame, "TurnRunner", fake_env.FakeRunner)
    patch(platform_paths, "find_claude", lambda: platform_paths.ClaudeLookup("claude.exe"))
    # Nor the real gh, for New Session's From GitHub (#154).
    # A date and time read from the clock would change every picture of
    # Properties (#214); the "(just now)" after it still comes from the data.
    from thechatplace import properties
    patch(properties, "_date", lambda moment: "11 October 2026 at 14:05")
    from thechatplace import workplaces
    patch(workplaces, "find_gh", lambda: "gh.exe")
    patch(workplaces, "list_github_repos", lambda gh, limit=0: [
        workplaces.GitHubRepo("probe/AIChat", "The Chat Place: a reader for Claude Code sessions"),
        workplaces.GitHubRepo("probe/website", "The Idea Place website"),
        workplaces.GitHubRepo("probe/notes", "Private notes", private=True)])
    projects = root / "Projects"
    env["folders"] = {}
    for name in ("AIChat", "Website", "Scratch"):
        (projects / name).mkdir(parents=True, exist_ok=True)
        env["folders"][name] = str(projects / name)
    if empty:
        return env

    repo = env["folders"]["AIChat"]
    fake_env.add_desktop(env, "local_a", "cli-a", "Fix the flaky upload test", cwd=repo,
                         postTurnSummary={"status_category": "blocked",
                                          "needs_action": "Pick a name for the release branch"})
    fake_env.add_desktop(env, "local_b", "cli-b", "Write the release notes for 0.2", cwd=repo,
                         ago=3_600_000)
    fake_env.add_desktop(env, "local_c", "cli-c",
                         "A session whose title goes on and on to show what a very long title "
                         "does to the session list and the heading above the messages",
                         cwd=env["folders"]["Website"], ago=86_400_000)
    transcript = fake_env.add_transcript(env, repo, "cli-a", [
        user_text("The upload test fails now and then. Can you find out why?"),
        assistant_block(text_block("I'll look at the test and the uploader."), "m1"),
        assistant_block(tool_use_block("Bash", {"command": "pytest tests/test_upload.py -q"},
                                       "t1"), "m2"),
        tool_result("t1", "1 failed, 11 passed"),
        assistant_block(text_block(LONG_MESSAGE), "m3"),
        user_text("Thanks. Which branch name should the release use?")])
    # Written a minute ago, as its session last worked. Written just now, it
    # tied with the probe's own session for the most recent, and New
    # Session's Folder box showed AIChat in one run and Scratch in the next
    # (#155).
    written = time.time() - 60
    os.utime(transcript, (written, written))
    _write_probe_subagents(transcript, repo)
    own_cwd = env["folders"]["Scratch"]
    edit_path = os.path.join(own_cwd, "uploader.py")
    asked = user_text("Make the uploader flush before it signals.")
    fake_env.add_transcript(env, own_cwd, "own-1", [
        asked,
        # A file checkpoint for it (#468), so Rewind to Here offers the files.
        {"type": "file-history-snapshot", "messageId": asked["uuid"],
         "snapshot": {"messageId": asked["uuid"], "trackedFileBackups": {}}},
        assistant_block(tool_use_block("Edit", {"file_path": edit_path,
                                                "old_string": "self.done.set()",
                                                "new_string": "self._file.flush()\n"
                                                              "self._file.close()\n"
                                                              "self.done.set()"}, "e1"), "m1"),
        tool_result("e1", "The file has been updated.", toolUseResult={"filePath": edit_path}),
        assistant_block(text_block(LONG_MESSAGE), "m2")])
    return env


def build_frame(env, empty: bool = False):
    import fake_env
    from thechatplace.own_store import OwnSession, OwnSessionStore
    from thechatplace.ui.main_frame import MainFrame
    store = OwnSessionStore(env["tmp"] / "own.json")
    if not empty:
        store.add(OwnSession("own-1", "Visual probe", env["folders"]["Scratch"],
                             last_activity_ms=fake_env.now_ms()))
    frame = MainFrame(store=store, check_updates_at_start=False)
    if not empty and not fake_env.pump(lambda: frame.session_list.GetCount() == 4, timeout=15):
        raise RuntimeError("the made-up sessions didn't load")
    return frame


def close_frame(frame):
    import fake_env
    fake_env.close_frame(frame)  # the tests' one way, so the window is really gone (#757)


# -- surfaces -------------------------------------------------------------------------------

def _pump(seconds):
    end = time.time() + seconds
    while time.time() < end:
        wx.GetApp().ProcessPendingEvents()
        wx.YieldIfNeeded()
        time.sleep(0.02)


def _select(frame, title):
    for i in range(frame.session_list.GetCount()):
        if title in frame.session_list.GetString(i):
            frame.session_list.SetSelection(i)
            return
    raise RuntimeError(f"{title} isn't in the session list")


def _open(frame, title):
    import fake_env
    _select(frame, title)
    frame.on_open_session()
    if not fake_env.pump(lambda: frame._chat_loaded and frame.chat_list.GetCount() > 0,
                         timeout=10):
        raise RuntimeError(f"{title} didn't load")


def _select_message(frame, needle):
    for i in range(frame.chat_list.GetCount()):
        if needle in frame.chat_list.GetString(i):
            frame.chat_list.SetSelection(i)
            return
    raise RuntimeError(f"no message containing {needle!r}")


def _waiting(frame, request):
    """Claude waiting on ``request`` in the own session, as a turn reports it."""
    import fake_env
    from thechatplace.claude_cli import TurnEvent
    _open(frame, "Visual probe")
    frame._pending.clear()
    frame._runners["own-1"] = fake_env.FakeRunner([], "", "", None)
    frame._on_turn_event({"id": "own-1"}, "Visual probe",
                         TurnEvent("permission", text=request.summary(), request=request))


def _request(tool, tool_input, request_id="r1"):
    from thechatplace.claude_cli import PermissionRequest
    return PermissionRequest(request_id, tool, tool_input, suggestions=[])


# Each surface: (kind, function, what it shows). A main-window surface's
# function sets the window up; a dialog surface's returns the call that
# opens it (a menu handler, usually), run while the probe waits to catch it.

def s_main_start(frame, env):
    pass


def s_main_own(frame, env):
    _open(frame, "Visual probe")


def _agents_world(frame, env, pending=True):
    """An agent conversation (#248): a chat that built a fix and a second
    one that reviewed it, with a reply waiting to be handed on. Both are its
    own, not the probe's "Visual probe", so a surface or an Orca step with it
    can come anywhere among the others, and it can be asked for twice (#885)."""
    import fake_env
    from records import assistant_block, text_block, user_text
    from thechatplace import agents
    from thechatplace.own_store import OwnSession
    made = next((c for c in frame.agents.all() if c.title == "Uploader fix"), None)
    if made is not None:
        return made
    cwd = env["folders"]["Scratch"]
    builder = agents.Member("claude", "probe-builder", "Claude", "Build the uploader fix")
    reviewer = agents.Member("claude", "probe-review", "Claude 2", "Review each change")
    members = [builder, reviewer]
    members[0].name, members[1].name = agents.member_names(members)
    conversation = agents.new_conversation("Uploader fix", members)
    conversation.briefed = [0, 1]
    fake_env.add_transcript(env, cwd, "probe-builder", [
        user_text("Make the uploader flush before it signals."),
        assistant_block(text_block(LONG_MESSAGE), "b1")])
    frame.store.add(OwnSession("probe-builder", "Uploader build", cwd,
                               last_activity_ms=fake_env.now_ms()))
    fake_env.add_transcript(env, cwd, "probe-review", [
        user_text(agents.outgoing(agents.new_conversation("Uploader fix", members), 1,
                                  agents.relay_text(conversation, 0, "Flushed before signalling."))),
        assistant_block(text_block("One problem: close() can run twice when the upload "
                                   "is cancelled. Guard it with a flag."), "r1")])
    frame.store.add(OwnSession("probe-review", "Uploader review", cwd,
                               last_activity_ms=fake_env.now_ms()))
    if pending:
        conversation.pending = agents.Pending(1, 0, "One problem: close() can run twice when "
                                                    "the upload is cancelled. Guard it with a flag.")
    frame.agents.add(conversation)
    frame.refresh_sessions(force=True)
    fake_env.pump(lambda: any(k.startswith("agents:") for k in frame._list_keys), timeout=10)
    return conversation


def _keep_agent_conversations(frame):
    """A session controller a surface made for itself reads agent
    conversations too, as the window's own does (MainFrame.__init__): without
    them a conversation couldn't be opened after a Codex or Copilot surface
    (#885, found by the Orca steps)."""
    from thechatplace.providers.agents import AgentConversations
    frame.sessions.add_provider(AgentConversations(
        frame.agents, frame._agent_member_info, frame.sessions.open_reader))


def s_main_agents(frame, env):
    _agents_world(frame, env)
    _open(frame, "Uploader fix")


def d_agent_new(frame, env):
    from thechatplace.ui.dialogs import AgentConversationDialog
    from thechatplace.sessions import OWN, SessionInfo
    folder = env["folders"]["Scratch"]
    existing = [SessionInfo(OWN, "own:own-1", "Visual probe", folder, "own-1"),
                SessionInfo(OWN, "codex:probe", "Codex review", folder, "probe", provider="codex")]
    return lambda: frame._modal(AgentConversationDialog(
        frame, existing, ["claude", "codex"], folders=[folder], auto_allowed=True))


def d_agent_new_three(frame, env):
    """Phase 3: the Builder and reviewer template, with a third agent."""
    from thechatplace.agents import TEMPLATES
    from thechatplace.ui.dialogs import AgentConversationDialog
    folder = env["folders"]["Scratch"]

    def show():
        dialog = AgentConversationDialog(frame, [], ["claude", "codex"], folders=[folder],
                                         auto_allowed=True)
        dialog.template.SetSelection([t.key for t in TEMPLATES].index("build-review") + 1)
        dialog._apply_template()
        dialog.chats[2].SetSelection(1)
        dialog._sync()
        dialog.roles[2].SetValue("Check the facts")
        dialog.first.SetSelection(3)
        frame._modal(dialog)
    return show


def d_agent_new_auto_review(frame, env):
    """Explicit automatic review choices in all three Codex agent slots."""
    from thechatplace.ui.dialogs import AgentConversationDialog
    folder = env["folders"]["Scratch"]

    def show():
        dialog = AgentConversationDialog(frame, [], ["codex"], folders=[folder])
        dialog.chats[2].SetSelection(1)
        dialog._sync()
        for permission, selection in zip(dialog.permissions, (2, 3, 2)):
            permission.SetSelection(selection)
        frame._modal(dialog)
    return show


def d_agent_new_copilot(frame, env):
    """A new Copilot chat as the second agent (#369): its one permission
    choice says it asks before it acts."""
    from thechatplace.ui.dialogs import AgentConversationDialog
    folder = env["folders"]["Scratch"]

    def show():
        dialog = AgentConversationDialog(frame, [], ["claude", "codex", "copilot"],
                                         folders=[folder])
        dialog.chats[1].SetSelection(2)
        dialog._sync()
        frame._modal(dialog)
    return show


def d_agent_new_muse(frame, env):
    """A new Muse Code chat as the second agent (#701): its permission is
    New Session's four profiles, on Ask me."""
    from thechatplace.ui.dialogs import AgentConversationDialog
    folder = env["folders"]["Scratch"]

    def show():
        dialog = AgentConversationDialog(frame, [], ["claude", "codex", "copilot", "muse"],
                                         folders=[folder])
        dialog.chats[1].SetSelection(3)
        dialog._sync()
        frame._modal(dialog)
    return show


def d_agent_hand_off(frame, env):
    s_main_agents(frame, env)
    return frame.on_send_reply_to


def d_agent_hand_offs_mode(frame, env):
    """Session, Agent Conversation Hand-offs (#909): automatic, so the turn
    limit counts."""
    s_main_agents(frame, env)
    from thechatplace.ui.dialogs import HandOffsDialog
    return lambda: frame._modal(HandOffsDialog(frame, "Uploader fix", "stops", 6, True))


def d_agent_members_own(frame, env):
    import fake_env
    conversation = _agents_world(frame, env)
    frame.open_session(frame._agent_member_info(conversation.members[0]))
    fake_env.pump(lambda: frame._chat_loaded)
    frame.reply_text.SetFocus()
    return frame.on_agent_members


def d_agent_model(frame, env):
    s_main_agents(frame, env)
    frame.reply_text.SetFocus()
    return frame.on_change_model


def d_agent_effort(frame, env):
    s_main_agents(frame, env)
    frame.reply_text.SetFocus()
    return frame.on_change_effort


def s_main_compacted(frame, env):
    from thechatplace.transcript import COMPACTION, COMMAND_OUTPUT, ChatMessage
    s_main_own(frame, env)
    frame._show_activity = False
    frame._chat_messages += [
        ChatMessage(COMPACTION, 'Conversation compacted (you asked), from 968,000 to 9,000 tokens.', key='probe-compaction'),
        ChatMessage(COMMAND_OUTPUT, 'Compacted', key='probe-command-output')]
    frame._rebuild_chat_list(focus_newest=True)


def s_main_api_chat(frame, env):
    """A chat on API credits loaded (#658): its row, the heading and title
    say so, and the status bar shows what it and the app have spent. Its
    row's Cost column and its reply's last line say what they cost (#692)."""
    import fake_env
    from records import assistant_block, text_block, user_text
    from thechatplace import spend_ledger
    from thechatplace.own_store import OwnSession
    cwd = env["folders"]["Scratch"]
    fake_env.add_transcript(env, cwd, "probe-api", [
        user_text("Summarize the release notes."),
        assistant_block(text_block("Three fixes and one new feature."), "m1")])
    frame.store.add(OwnSession("probe-api", "Release notes on credits", cwd,
                               last_activity_ms=fake_env.now_ms(), billing="api",
                               reply_costs={"m1": "Cost: 42 cents"}))
    ledger = spend_ledger.default_ledger()
    held = ledger.reserve("probe-api")
    ledger.settle(held, 0.42, {"claude-opus-5-5": 0.42})
    ledger.close(held, complete=True)
    frame.refresh_sessions(force=True)
    fake_env.pump(lambda: not frame._snapshot_busy and frame._pending_refresh is None, timeout=10)
    _open(frame, "Release notes on credits")


def s_main_own_working(frame, env):
    _open(frame, "Visual probe")
    for text in ("Now run the whole suite.", "And then open a PR."):
        frame.reply_text.SetValue(text)
        frame.on_send()
    frame.reply_text.SetValue("Draft of a message still being typed")
    # The list and heading say "working" from the next refresh, as the
    # app's own timer would bring in a moment.
    import fake_env
    frame.refresh_sessions(force=True)
    fake_env.pump(lambda: not frame._snapshot_busy and frame._pending_refresh is None, timeout=10)


def s_main_own_steering(frame, env):
    """A message steered into the running turn and not yet taken in (#238)."""
    _open(frame, "Visual probe")
    frame.reply_text.SetValue("Now run the whole suite.")
    frame.on_send()
    frame.reply_text.SetValue("Also update the README while you're there.")
    frame.on_steer()
    import fake_env
    frame.refresh_sessions(force=True)
    fake_env.pump(lambda: not frame._snapshot_busy and frame._pending_refresh is None, timeout=10)
    frame._update_send_state()


def add_topics_chat(frame, env):
    """An own chat with one exchange in it, loaded: Support desk (#780)."""
    import fake_env
    from records import assistant_block, text_block, user_text
    from thechatplace.own_store import OwnSession
    folder = env["folders"]["Scratch"]
    frame.store.add(OwnSession("own-topics", "Support desk", folder, started=True,
                               last_activity_ms=fake_env.now_ms()))
    fake_env.add_transcript(env, folder, "own-topics", [
        user_text("Where is the log kept?"),
        assistant_block(text_block("In the app's own folder. Help, Report a Bug opens it."),
                        "topic-m1")])
    frame.refresh_sessions(force=True)
    if not fake_env.pump(lambda: any("Support desk" in frame.session_list.GetString(i)
                                     for i in range(frame.session_list.GetCount())),
                         timeout=10):
        raise RuntimeError("Support desk isn't in the session list")
    _open(frame, "Support desk")


def _second_topic(frame, name=""):
    """The loaded chat on a second topic, as its first message leaves it."""
    from thechatplace.claude_cli import new_session_id
    old, current = frame._open.cli_session_id, new_session_id()
    frame.store.start_topic(old, current, name)
    frame.store.update(current, started=True)
    frame._change_topic(frame._open, old, current)
    frame._topic_changed(current)


def s_main_topics(frame, env):
    """A chat with two topics, each under a row of its own (#780)."""
    import fake_env
    from records import assistant_block, text_block, user_text
    add_topics_chat(frame, env)
    _second_topic(frame)
    fake_env.add_transcript(env, env["folders"]["Scratch"], frame._open.cli_session_id, [
        user_text("Can the new mail sound be turned off?"),
        assistant_block(text_block("Yes. It's in Settings, on the Sounds tab."), "topic-m2")])
    if not fake_env.pump(lambda: frame._refresh_chat() or frame.chat_list.GetCount() == 6,
                         timeout=10):
        raise RuntimeError("the second topic didn't load")


def s_main_topic_reply(frame, env):
    """The reply box for an earlier topic with a long name, on its title."""
    import fake_env
    s_main_topics(frame, env)
    frame.store.name_topic(frame._open.cli_session_id, "own-topics",
                           "Where the log is kept, and how to send it to support")
    frame._open.topics = frame.store.get(frame._open.cli_session_id).to_info().topics
    frame._reread_topics()
    if not fake_env.pump(lambda: "how to send" in frame.chat_list.GetString(0), timeout=10):
        raise RuntimeError("the first topic has no new name")
    frame.chat_list.SetSelection(0)
    frame.chat_list.SetFocus()
    frame.on_reply_in_topic()


def d_new_topic(frame, env):
    add_topics_chat(frame, env)
    return frame.on_new_topic


def d_go_to_topic(frame, env):
    s_main_topics(frame, env)
    return frame.on_go_to_topic


def d_rename_topic(frame, env):
    s_main_topics(frame, env)
    return frame.on_rename_topic


def s_main_attachments(frame, env):
    _open(frame, "Visual probe")
    folder = Path(env["folders"]["Scratch"])
    paths = []
    for name in ("screenshot of the error.png", "upload.log"):
        (folder / name).write_bytes(b"made up")
        paths.append(str(folder / name))
    frame._attachments["own-1"] = paths
    frame._show_attachments()


def s_main_suggestion(frame, env):
    """A reply came with a suggested next message (#474)."""
    _open(frame, "Visual probe")
    frame._suggestions["own-1"] = "Write the script, and add a --dry-run option"
    frame._place_suggestion(sound=False)


def s_main_desktop(frame, env):
    _open(frame, "Fix the flaky upload test")


def s_main_kept(frame, env):
    import fake_env
    from thechatplace.providers.claude import keep_session
    from thechatplace.history_keeper import keeper
    info = next(info for info in frame._snapshot.sessions if info.title == 'Fix the flaky upload test')
    keep_session(info)
    if not keeper().wait_idle():
        raise RuntimeError('The synthetic kept copy did not finish')
    original = info.transcript_path()
    original.unlink()
    frame.refresh_sessions(force=True)
    if not fake_env.pump(lambda: any(s.key == info.key and s.source == 'kept'
                                    for s in frame._snapshot.sessions), timeout=10):
        raise RuntimeError('The synthetic kept chat was not listed')
    _open(frame, info.title)


def s_main_codex(frame, env, *, file_changes=False):
    _add_codex_preview(frame, env, file_changes=file_changes)
    _open(frame, "Codex history preview")


def _add_codex_preview(frame, env, *, file_changes=False):
    """Synthetic prototype only; no installed CLI/account or UI opt-in."""
    import dataclasses
    from thechatplace.providers.claude import ClaudeConversations
    from thechatplace.providers.codex import CodexProvider, session_from_thread
    from thechatplace.session_controller import SessionController

    # Seconds, as Codex sends them. Two hours ago rather than a fixed date, so
    # the row says "active 2 hours ago" in every run, not "691 months ago".
    updated = int(time.time()) - 2 * 3600
    items = [{"id": "user", "type": "userMessage", "content": [
                 {"type": "text", "text": "Explain the upload test."}]},
             {"id": "answer", "type": "agentMessage", "text": LONG_MESSAGE}]
    if file_changes:
        items.insert(1, {"id": "files", "type": "fileChange", "status": "completed", "changes": [
            {"path": "upload.py", "kind": {"type": "update"},
             "diff": "@@ -8,2 +8,3 @@\n def upload():\n-    send()\n+    wait_until_ready()\n+    send()\n"},
            {"path": "notes.txt", "kind": {"type": "add"}, "diff": "Wait before retrying.\n"},
            {"path": "unused.txt", "kind": {"type": "delete"}, "diff": "Old notes.\nMore old notes.\n"},
            {"path": "old_test.py", "kind": {"type": "update", "move_path": "test_upload.py"}, "diff": ""}]})
    thread = {"id": "synthetic-codex", "name": "Codex history preview",
              "cwd": env["folders"]["Scratch"], "createdAt": updated - 600, "updatedAt": updated,
              "status": {"type": "notLoaded"}}
    # No inline turns: the reader asks without them and pages instead, so a
    # reader that went back to inline turns would show "Couldn't load" here.

    class Connection:
        # The reader asks for metadata, then pages of turns and items (#285
        # and earlier): answer each the way app-server does, in one page.
        def request(self, method, params):
            if method == "thread/read":
                return {"thread": thread}
            if method == "thread/list":
                # A refresh during the probe lists this one chat, so the row
                # takes its state from the runtime as the app's would, rather
                # than reporting discovery as unavailable.
                return {"data": [] if params.get("archived") else [thread], "nextCursor": None}
            if method == "thread/turns/list":
                return {"data": [{"id": "turn", "status": "completed", "startedAt": updated - 600,
                                  "completedAt": updated, "durationMs": 600_000}], "nextCursor": None}
            if method == "thread/items/list":
                return {"data": [{"turnId": "turn", "item": item} for item in items],
                        "nextCursor": None}
            raise RuntimeError("Unexpected prototype request")

    frame._list_timer.Stop()  # keep the injected fixture, never enable live discovery
    frame.sessions = SessionController([ClaudeConversations(), CodexProvider(Connection())])
    _keep_agent_conversations(frame)
    info = session_from_thread(thread, False)
    snapshot = dataclasses.replace(frame._snapshot, sessions=[*frame._snapshot.sessions, info])
    frame._apply_snapshot(snapshot, [], {}, False)
    return info


def _muse_probe(frame, env, *, unavailable=False, empty=False):
    """Install an in-memory read-only Muse backend for UI probes.

    This deliberately does not import or start Muse.  It exercises the same
    ``SessionController`` reader/capability boundary as the real adapter,
    while keeping probe runs safe on a developer workstation.
    """
    import dataclasses
    from thechatplace.providers.base import SessionCapabilities, Snapshot
    from thechatplace.providers.claude import ClaudeConversations
    from thechatplace.session_controller import SessionController
    from thechatplace.sessions import STATUS_UNAVAILABLE, SessionInfo
    from thechatplace.transcript import ASSISTANT, USER, ChatMessage, Transcript

    title = "Muse Code history preview"
    info = SessionInfo("external", "muse:synthetic", title,
                       str(env["folders"]["Scratch"]), "synthetic",
                       provider="muse", provider_label="Muse Code",
                       # Muse cannot infer another host's live state from its
                       # catalog. Keep the probe aligned with production.
                       state=STATUS_UNAVAILABLE,
                       detail="Muse Code history is unavailable" if unavailable else "")

    class Reader:
        def __init__(self):
            self.transcript = Transcript(messages=[
                ChatMessage(USER, "Explain the upload test.", key="muse-user",
                            assistant_name="Muse Code"),
                ChatMessage(ASSISTANT, "The upload waits for the server before sending.",
                            key="muse-answer", assistant_name="Muse Code")], turns=1)

        def refresh(self):
            return False

    class Provider:
        provider_id = "muse"

        def __init__(self):
            self.reader = Reader()

        def collect(self):
            return Snapshot(sessions=[] if empty else [dataclasses.replace(info)])

        def has_history(self, session):
            return not unavailable

        def open_reader(self, session):
            return None if unavailable else self.reader

        def last_reply(self, session):
            return "The upload waits for the server before sending."

        def capabilities(self, session):
            return SessionCapabilities(read=True)

    frame._list_timer.Stop()
    frame.sessions = SessionController([ClaudeConversations(), Provider()])
    existing = [session for session in frame._snapshot.sessions
                if session.key != info.key]
    snapshot = dataclasses.replace(frame._snapshot, sessions=existing if empty else [*existing, info])
    frame._apply_snapshot(snapshot, [], {}, False)
    return info


def s_main_muse(frame, env):
    """Synthetic Muse Code history in the shared read-only conversation view."""
    _muse_probe(frame, env)
    _open(frame, "Muse Code history preview")


def s_main_muse_owned(frame, env, queued=("Run the unit tests next.",)):
    """A Muse Code chat of the app's own at work, with messages waiting for
    its turn (#701). Muse Code is made up: it says a turn runs, and takes
    nothing."""
    import dataclasses
    import fake_env
    from thechatplace.own_store import OwnSession
    from thechatplace.providers.base import SessionCapabilities
    from thechatplace.sessions import WORKING

    info = _muse_probe(frame, env)
    record = OwnSession(info.cli_session_id, info.title, info.cwd, provider="muse", started=True)
    frame.store.add(record)
    own = dataclasses.replace(record.to_info(), state=WORKING)
    muse = frame.sessions._providers["muse"]
    muse.collect = lambda found=muse.collect(): dataclasses.replace(
        found, sessions=[dataclasses.replace(own)])
    muse.capabilities = lambda session: SessionCapabilities(
        send=True, approvals=True, steer=True, aside=True, branch=True, attachments=True)
    muse.owned_ready = lambda record: True
    muse.prepare_owned = lambda record: None
    muse.poll_owned = lambda record: {"state": "running", "turn_id": "turn-1", "pending": ()}
    frame._apply_snapshot(dataclasses.replace(frame._snapshot, sessions=[
        *(s for s in frame._snapshot.sessions if s.provider != "muse"), own]), [], {}, False)
    frame.open_session(own)
    frame._poll_muse_owned(record)
    fake_env.pump(lambda: frame._chat_loaded and not frame._reader_busy
                  and not frame._codex_preparing
                  and frame._muse_runtime.get(info.cli_session_id), timeout=10)
    for text in queued:
        frame._muse_put(own.key, frame._muse_item(text, text, ()))
    frame._update_send_state()


def s_main_muse_unavailable(frame, env):
    """Synthetic Muse outage after a readable transcript was loaded."""
    _muse_probe(frame, env, unavailable=False)
    _open(frame, "Muse Code history preview")
    # Exercise the same callback used by a failed background reader. The
    # already loaded transcript must remain visible and the safe status must
    # be persistent without exposing the transport exception.
    frame._apply_chat(frame._open_generation, False, [], 0,
                      RuntimeError("synthetic Muse transport details"))


def s_main_muse_restore(frame, env):
    """Return from the Muse outage probe to the original Visual probe chat."""
    from thechatplace import session_filter as sf
    frame._apply_filter(sf.DEFAULT)  # every chat not archived or hidden (#548)
    _open(frame, "Visual probe")
    frame.focus_messages()


def s_main_muse_empty(frame, env):
    """A successful empty Muse catalog, with other providers still available."""
    from thechatplace import session_filter as sf
    frame.unload_session()
    _muse_probe(frame, env, empty=True)
    frame._apply_filter(sf.from_old_view("provider:muse", frame._filter_context()))
    frame.focus_sessions()


def s_main_codex_filter(frame, env):
    from thechatplace.sessions import FIELD_PROVIDER
    from thechatplace import session_filter as sf

    s_main_codex(frame, env)
    frame.speech.session_fields = ["title", FIELD_PROVIDER, "folder", "status"]
    frame._apply_filter(sf.from_old_view("provider:codex", frame._filter_context()))


def s_main_codex_owned(frame, env):
    import dataclasses
    from types import SimpleNamespace
    from thechatplace.own_store import OwnSession
    from thechatplace.providers.codex_runtime import CodexChatState
    from thechatplace.sessions import WORKING
    import fake_env

    # Opening the preview and then the owned chat announces the same load twice.
    info = _add_codex_preview(frame, env)
    record = OwnSession(info.cli_session_id, info.title, info.cwd, provider="codex")
    frame.store.add(record)
    state = CodexChatState(info.cli_session_id, WORKING, "turn", "inProgress",
                           queued=("Run the unit tests next.",))
    frame.sessions._providers["codex"].runtime = SimpleNamespace(
        known=lambda native: True, snapshot=lambda native: state,
        ready=lambda record: True, close=lambda: None,
        # A chat past its first turn reads through discovery (#285).
        history_route=lambda native: None)
    frame._codex_states[info.key] = state
    frame.open_session(dataclasses.replace(record.to_info(), state=WORKING))
    fake_env.pump(lambda: frame._chat_loaded and not frame._reader_busy
                  and not frame._codex_preparing, timeout=10)
    frame.reply_text.SetValue("Draft of a message still being typed")
    frame._update_send_state()
    # The row says "working" and "Chat Place session" from the next refresh,
    # as the app's own timer would bring in a moment.
    frame.refresh_sessions(force=True)
    fake_env.pump(lambda: not frame._snapshot_busy and frame._pending_refresh is None, timeout=10)


def s_main_codex_last_message(frame, env):
    from thechatplace.sessions import FIELD_LAST_MESSAGE, FIELD_PROVIDER
    from thechatplace import session_filter as sf

    s_main_codex(frame, env)
    frame.speech.session_fields = ["title", FIELD_PROVIDER, FIELD_LAST_MESSAGE]
    frame.sessions._providers["codex"].fill_last_messages(
        s for s in frame._snapshot.sessions if s.provider == "codex")
    frame._apply_filter(sf.from_old_view("provider:codex", frame._filter_context()))


def s_main_codex_interrupted(frame, env):
    from thechatplace.providers.codex_runtime import CodexChatState
    from thechatplace.providers.codex_rpc import CodexConnectionFailure
    from thechatplace.sessions import STATUS_UNAVAILABLE
    s_main_codex_owned(frame, env)
    reason = CodexConnectionFailure.REASONS['unsupported_request']
    state = CodexChatState(frame._open.cli_session_id, STATUS_UNAVAILABLE, 'turn', 'unknown', problem=reason)
    frame.sessions._providers['codex'].runtime.snapshot = lambda native: state
    frame.sessions._providers['codex'].runtime.ready = lambda record: False
    frame._on_codex_update(state)
    info = next(info for info in frame._snapshot.sessions if info.key == frame._open.key)
    info.state, info.detail = STATUS_UNAVAILABLE, reason
    frame._refresh_list_in_place(rewrite=True)


def s_main_codex_request_declined(frame, env):
    import dataclasses
    from thechatplace.providers.codex_requests import CodexRequestDeclined
    s_main_codex_owned(frame, env)
    state = dataclasses.replace(frame._codex_states[frame._open.key], notice=CodexRequestDeclined().text)
    frame._on_codex_update(state)


def s_main_codex_context(frame, env):
    import dataclasses
    from thechatplace.providers.codex_tokens import CodexTokenUsage
    s_main_codex_owned(frame, env)
    state = dataclasses.replace(frame._codex_states[frame._open.key],
                                token_usage=CodexTokenUsage(80000, 5000, 85000, 250000, 100000))
    frame._on_codex_update(state)


def s_main_codex_unavailable(frame, env):
    import dataclasses

    s_main_codex(frame, env)
    snapshot = dataclasses.replace(frame._snapshot, stale_providers={"codex"},
                                  provider_errors={"codex": "Session discovery unavailable"},
                                  newly_failed_providers={"codex"})
    frame._apply_snapshot(snapshot, [], {}, False)


def s_main_copilot(frame, env, events=None, title="Copilot history preview", client=""):
    """Synthetic Copilot CLI session folder; never the real ~/.copilot."""
    import dataclasses
    import json
    from thechatplace.providers.claude import ClaudeConversations
    from thechatplace.providers.copilot import CopilotProvider
    from thechatplace.session_controller import SessionController

    root = env["tmp"] / "copilot" / "session-state"
    folder = root / "synthetic-copilot"
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "workspace.yaml").write_text(
        "id: synthetic-copilot\n"
        f"cwd: {json.dumps(str(env['folders']['Scratch']))}\n"
        f"name: {title}\n"
        + (f"client_name: {client}\n" if client else "") +
        "created_at: 2026-01-01T00:00:00.000Z\nupdated_at: 2026-01-01T00:01:00.000Z\n",
        encoding="utf-8")
    events = events or [("user.message", {"content": "Explain the upload test."}),
                        ("assistant.turn_start", {"turnId": "0"}),
                        ("assistant.message", {"content": LONG_MESSAGE, "model": "auto"}),
                        ("assistant.turn_end", {"turnId": "0"})]
    (folder / "events.jsonl").write_text("".join(
        json.dumps({"type": kind, "data": data, "id": f"e{n}",
                    "timestamp": "2026-01-01T00:00:00.000Z"}) + "\n"
        for n, (kind, data) in enumerate(events)), encoding="utf-8")

    frame._list_timer.Stop()  # keep the injected fixture, never enable live discovery
    provider = CopilotProvider(root)
    frame.sessions = SessionController([ClaudeConversations(), provider])
    _keep_agent_conversations(frame)
    snapshot = dataclasses.replace(frame._snapshot,
                                   sessions=[*frame._snapshot.sessions,
                                             *provider.collect().sessions])
    frame._apply_snapshot(snapshot, [], {}, False)
    _open(frame, title)


def s_main_copilot_copy(frame, env):
    """A Copilot Continue Here copy (#423): Copilot records the carried
    history in the first message's text, and the messages list shows it as
    one "Earlier conversation" row ahead of what was typed."""
    from thechatplace.providers.copilot import continue_text
    from thechatplace.transcript import ASSISTANT, USER, ChatMessage
    history = continue_text([ChatMessage(USER, "Explain the upload test.", key="1"),
                             ChatMessage(ASSISTANT, LONG_MESSAGE, key="2")],
                            "Copilot history preview", tag="probe")
    events = [("user.message", {"content": history + "Now make the upload test faster."}),
              ("assistant.turn_start", {"turnId": "0"}),
              ("assistant.message", {"content": "It waits a fixed two seconds; I'll wait for "
                                                "the upload's own signal instead.",
                                     "model": "auto"}),
              ("assistant.turn_end", {"turnId": "0"})]
    import dataclasses
    from types import SimpleNamespace
    from thechatplace.own_store import OwnSession
    from thechatplace.providers.copilot_acp import CLIENT_NAME
    from thechatplace.providers.copilot_runtime import CopilotChatState
    from thechatplace.sessions import IDLE
    import fake_env

    # Split only in a Continue Here copy (forked_from) that Copilot says
    # this app made.
    s_main_copilot(frame, env, events, "Copilot history preview (continued)", CLIENT_NAME)
    info = frame._open
    record = OwnSession(info.cli_session_id, info.title, info.cwd, provider="copilot",
                        started=True, forked_from="Copilot history preview")
    frame.store.add(record)
    state = CopilotChatState(info.cli_session_id, IDLE, "1", "completed")
    frame.sessions._providers["copilot"].runtime = SimpleNamespace(
        known=lambda: [(info.cli_session_id, info.cwd)], snapshot=lambda native: state,
        ready=lambda native: True,
        adopt=lambda native: None, prepare=lambda native, cwd: None, close=lambda: None)
    frame._codex_states[info.key] = state
    frame.open_session(dataclasses.replace(record.to_info(), state=IDLE))
    fake_env.pump(lambda: frame._chat_loaded and not frame._reader_busy
                  and not frame._codex_preparing, timeout=10)


def s_main_copilot_owned(frame, env):
    """A Copilot chat The Chat Place started (#352): the reply box, a queued
    message, and Copilot's reported context, from a stand-in runtime."""
    import dataclasses
    from types import SimpleNamespace
    from thechatplace.own_store import OwnSession
    from thechatplace.providers.copilot_runtime import ContextReport, CopilotChatState
    from thechatplace.sessions import WORKING
    import fake_env

    s_main_copilot(frame, env)
    info = frame._open
    record = OwnSession(info.cli_session_id, info.title, info.cwd, provider="copilot", started=True)
    frame.store.add(record)
    state = CopilotChatState(info.cli_session_id, WORKING, "1", "inProgress",
                             queued=("Run the unit tests next.",), context_used=41_000,
                             context_size=128_000,
                             token_usage=ContextReport(41_000 / 128_000, 128_000))
    frame.sessions._providers["copilot"].runtime = SimpleNamespace(
        known=lambda: [(info.cli_session_id, info.cwd)], snapshot=lambda native: state,
        ready=lambda native: True,
        adopt=lambda native: None, prepare=lambda native, cwd: None, close=lambda: None)
    frame._codex_states[info.key] = state
    frame.open_session(dataclasses.replace(record.to_info(), state=WORKING))
    fake_env.pump(lambda: frame._chat_loaded and not frame._reader_busy
                  and not frame._codex_preparing, timeout=10)
    frame.reply_text.SetValue("Draft of a message still being typed")
    frame._update_send_state()
    frame._update_status_context()
    # The row says "working" and "Chat Place session" from the next refresh,
    # as the app's own timer would bring in a moment (as main-codex-owned).
    frame.refresh_sessions(force=True)
    fake_env.pump(lambda: not frame._snapshot_busy and frame._pending_refresh is None, timeout=10)


def s_main_copilot_auto(frame, env):
    """A Copilot chat started here, in Auto (#426): its heading ends ", Auto",
    two things were answered for you, and a program a rule allowed is still
    running, so the status line says Auto's file changes ask for now (Kelly's
    review of 9064712 asked for a surface that shows it)."""
    import dataclasses
    from types import SimpleNamespace
    from thechatplace.own_store import OwnSession
    from thechatplace.providers.copilot_runtime import AGENT_MODE, CopilotChatState
    from thechatplace.sessions import WORKING
    import fake_env

    s_main_copilot(frame, env)
    info = frame._open
    record = OwnSession(info.cli_session_id, info.title, info.cwd, provider="copilot", started=True)
    frame.store.add(record)
    state = CopilotChatState(info.cli_session_id, WORKING, "1", "inProgress", mode=AGENT_MODE,
                             auto=True, answering=True, running=True,
                             auto_allowed=((1, "Command: Get-ChildItem src"),
                                           (2, "Command: npm test (your rule)")))
    frame.sessions._providers["copilot"].runtime = SimpleNamespace(
        known=lambda: [(info.cli_session_id, info.cwd)], snapshot=lambda native: state,
        ready=lambda native: True,
        adopt=lambda native: None, prepare=lambda native, cwd: None, close=lambda: None)
    frame._codex_states[info.key] = state
    frame.open_session(dataclasses.replace(record.to_info(), state=WORKING))
    fake_env.pump(lambda: frame._chat_loaded and not frame._reader_busy
                  and not frame._codex_preparing, timeout=10)
    frame._update_send_state()
    frame._update_heading()
    frame.refresh_sessions(force=True)
    fake_env.pump(lambda: not frame._snapshot_busy and frame._pending_refresh is None, timeout=10)


def s_main_copilot_filter(frame, env):
    from thechatplace.sessions import FIELD_PROVIDER
    from thechatplace import session_filter as sf

    s_main_copilot(frame, env)
    frame.speech.session_fields = ["title", FIELD_PROVIDER, "folder", "status"]
    frame._apply_filter(sf.from_old_view("provider:copilot", frame._filter_context()))


def s_main_activity(frame, env):
    _open(frame, "Fix the flaky upload test")
    frame.activity_check.SetValue(True)
    frame.on_toggle_activity_check(None)


def s_main_last_message(frame, env):
    import fake_env
    from thechatplace.sessions import FIELD_LAST_MESSAGE
    frame.speech.session_fields = list(frame.speech.session_fields) + [FIELD_LAST_MESSAGE]
    frame.refresh_sessions(force=True)
    fake_env.pump(lambda: not frame._snapshot_busy and frame._pending_refresh is None, timeout=10)
    _pump(0.5)


def s_main_express(frame, env):
    """Express (#737): its row first in the session list, and its list of
    each chat's latest reply in the messages list, the reply box's place
    saying R replies."""
    import fake_env
    frame._express_set(True, say=False)
    fake_env.pump(lambda: not frame._snapshot_busy and frame._pending_refresh is None, timeout=10)
    frame.session_list.SetSelection(0)
    frame.on_open_session()
    if not frame._express_open:
        raise RuntimeError("Express didn't open")
    _pump(0.5)


def d_express_reply(frame, env):
    """R in Express: the reply box for the probe's own chat, named for it."""
    s_main_express(frame, env)
    for index, key in enumerate(frame._express_keys):
        if frame._express_rows[key].title == "Visual probe":
            frame.chat_list.SetSelection(index)
            break
    else:
        raise RuntimeError("Visual probe isn't in Express")
    frame.chat_list.SetFocus()
    return frame.express_reply


def s_main_status_bar(frame, env):
    _open(frame, "Visual probe")
    frame.status_parts.set("context", "Context 42% full")
    frame.status_parts.set("update", "Update 0.2.0 ready")
    frame.status_parts.layout()


def _openai_probe_ledger(env, name):
    from thechatplace import spend_ledger
    ledger = spend_ledger.SpendLedger(env['tmp'] / name)
    chat = 'codex-api:openai-probe'
    priced = ledger.reserve(chat)
    ledger.settle(priced, .42)
    ledger.close(priced, complete=True)
    unknown = ledger.reserve(chat, unpriced=True)
    ledger.record_openai_tokens(unknown, 'future-model',
        dict(inputTokens=12000, cachedInputTokens=4000, cacheWriteInputTokens=1000,
             outputTokens=400, reasoningOutputTokens=100), unpriced=True)
    ledger.close(unknown, complete=False)
    return ledger, chat


def s_main_openai_unpriced(frame, env):
    """Production status text from mixed ledger spending (#685)."""
    from thechatplace import openai_billing
    s_main_status_bar(frame, env)
    ledger, _ = _openai_probe_ledger(env, 'status-openai')
    frame.status_parts.set('api_credits', openai_billing.status_words(ledger.totals()))
    frame.status_parts.layout()


def s_main_narrow(frame, env):
    _open(frame, "Visual probe")
    from thechatplace.ui.sizes import dip
    frame.SetSize(dip(frame, 640, 480))  # design pixels, as the app's own sizes are


def d_shortcuts_page(frame, env):
    return frame.on_shortcuts


def d_shortcuts_plain(frame, env):
    from thechatplace.ui.dialogs import ShortcutsDialog
    return lambda: frame._modal(ShortcutsDialog(frame))


def d_muse_login(frame, env):
    from thechatplace.ui.dialogs import MuseLoginDialog
    dialog = MuseLoginDialog(frame, "https://meta.ai/device", "ABCD-EFGH", lambda: None)
    return lambda: frame._muse_modal(dialog)


def d_user_guide(frame, env):
    return frame.on_user_guide


def d_message_formatted(frame, env):
    _open(frame, "Fix the flaky upload test")
    _select_message(frame, "What changed")
    frame.speech.formatted_messages = True
    return frame.on_read_message


def d_whole_chat(frame, env):
    """The page itself, on the selected message; on_read_whole_chat builds it on
    another thread, and the probe photographs what an opener opens."""
    from thechatplace import export
    _open(frame, "Fix the flaky upload test")
    _select_message(frame, "What changed")
    messages = frame._visible_messages()
    start = messages.index(frame._selected_message())
    title = "Full chat: Fix the flaky upload test"
    return lambda: frame._open_whole_chat(title, messages, start,
                                          export.reading_page(title, messages))


def d_message_plain(frame, env):
    _open(frame, "Fix the flaky upload test")
    _select_message(frame, "What changed")
    frame.speech.formatted_messages = False
    return frame.on_read_message


def d_settings(frame, env, page=None):
    """Settings on its first tab, Speech, or on ``page`` (``SETTINGS_PAGES``)."""
    def show():
        # Made-up files are tiny. Finish their queued copies so the retention
        # count is stable across probe captures, independently of scheduling.
        from thechatplace.history_keeper import keeper
        keeper().wait_idle()
        frame.on_settings(page=page)
    return show


def d_settings_reading(frame, env):
    return d_settings(frame, env, "reading")


def d_settings_chats(frame, env):
    return d_settings(frame, env, "chats")


def d_settings_claude(frame, env):
    return d_settings(frame, env, "claude")


def d_settings_api_credits(frame, env):
    return d_settings(frame, env, "api-credits")


def d_settings_updates(frame, env):
    return d_settings(frame, env, "updates")


def d_sounds(frame, env):
    return frame.on_sounds


def d_sounds_own_scheme(frame, env):
    """Tools, Sounds on a scheme of your own (#250): some events silent, others in other tones."""
    frame.speech.sound_scheme = "user-" + "a" * 32
    frame.speech.sound_schemes = {frame.speech.sound_scheme: {"name": "Quiet evenings", "events": {
        "ToolRan": "builtin:softbell/tool", "ReplyFinished": "builtin:wood/reply",
        "NeedsYou": "builtin:glass/needsyou", "TurnFailed": "builtin:turnfailed"}}}
    return frame.on_sounds


def d_sound_tutorial(frame, env):
    """Help, Sound Tutorial (#250): every event by name, in the Glass scheme."""
    return frame.on_sound_tutorial


def d_sound_tutorial_from_sounds(frame, env):
    """Tools, Sounds, Sound Tutorial (#596): its longer intro, for the scheme Sounds shows."""
    from thechatplace.ui.sounds_dialog import SoundTutorialDialog
    frame.speech.sound_scheme = "wood"

    def show():
        dialog = SoundTutorialDialog(frame, frame.speech, frame._sound_player, frame._say,
                                     from_sounds=True)
        try:
            dialog.ShowModal()
        finally:
            dialog.Destroy()
    return show


class _ProbeGallery:
    """A gallery answering at once with made-up schemes, one of them already added."""

    def __init__(self, entries):
        self.entries = entries

    def schemes(self):
        return self.entries


def probe_gallery():
    """The made-up gallery: two schemes."""
    from theideaplace_appkit import soundgallery
    entries = [soundgallery.Entry("rain-at-night", "Rain at Night", "Synthetic Author", "CC0-1.0",
                                  "Soft, low sounds for working late, with a quiet tap for tools.",
                                  "rain-at-night-" + "a" * 16 + ".tcpsounds", 1000, "a" * 64, 12),
               soundgallery.Entry("bright-bells", "Bright Bells", "Another Author", "CC-BY-4.0",
                                  "Clear bells.", "bright-bells-" + "b" * 16 + ".tcpsounds",
                                  1000, "b" * 64, 15)]
    return _ProbeGallery(entries)


def d_sound_gallery(frame, env):
    """Tools, Sounds, Browse Gallery (#250): two made-up schemes, the second already added."""
    from thechatplace import sound_events
    from thechatplace.ui.sound_gallery_dialog import SoundGalleryDialog
    added = sound_events.Scheme("user-" + "b" * 32, "Bright Bells", False,
                                source={"gallery": "bright-bells", "sha256": "b" * 64})

    def show():
        dialog = SoundGalleryDialog(frame, sound_events.load_schemes({}) + [added],
                                    probe_gallery, frame._say)
        try:
            dialog.ShowModal()
        finally:
            dialog.Destroy()
    return show


def d_settings_codex(frame, env):
    """Settings' Codex tab with Codex installed."""
    from thechatplace import platform_paths
    platform_paths.find_codex = lambda: "synthetic-native-codex"
    return d_settings(frame, env, "codex")


def d_settings_codex_missing(frame, env):
    from thechatplace import platform_paths
    platform_paths.find_codex = lambda: None
    return d_settings(frame, env, "codex")


def d_settings_copilot(frame, env):
    """Settings once Copilot CLI has saved a session (#352): its check box shows."""
    folder = env["tmp"] / "copilot" / "session-state" / "synthetic-copilot"
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "events.jsonl").touch()
    return d_settings(frame, env, "chats")


def d_settings_muse(frame, env):
    """Settings on Windows with Muse Code installed and its preview on: its
    preview check box (#701) and its git check box (OpenSSL), which is
    hidden while the preview is off, show. Put back afterwards."""
    from thechatplace import platform_paths

    def show():
        original = platform_paths.offers_muse_git_options, platform_paths.find_muse
        preview = frame.speech.muse_enabled
        platform_paths.offers_muse_git_options = lambda: True
        platform_paths.find_muse = lambda *a, **k: platform_paths.MuseLookup("muse.exe")
        frame.speech.muse_enabled = True
        try:
            d_settings(frame, env, "chats")()  # the tab they're on (#939)
        finally:
            platform_paths.offers_muse_git_options, platform_paths.find_muse = original
            frame.speech.muse_enabled = preview
    return show


def d_settings_speech_problem(frame, env):
    """Settings after an announcement wasn't spoken (#98): the read-only box
    under Speaking rate. Put back afterwards, so later surfaces don't show it."""
    from thechatplace import speech

    def show():
        speech.speaker.last_problem = "not spoken: JAWS is running but refused the text"
        try:
            d_settings(frame, env)()
        finally:
            speech.speaker.last_problem = ""
    return show


def d_new_session(frame, env):
    return frame.on_new_session


def d_new_session_codex_remembered(frame, env):
    from thechatplace.ui.dialogs import NewSessionDialog
    frame.speech.codex_remember_model = True
    frame.speech.codex_last_model = "gpt-5.5"
    frame.speech.codex_last_effort = "high"
    return lambda: frame._modal(NewSessionDialog(
        frame, str(env["folders"]["Scratch"]), providers=("claude", "codex"),
        provider="codex", load_models=lambda done: None))


def _claude_probe_catalog():
    """A synthetic Claude Code model list, shaped like initialize's (#843)."""
    from thechatplace.claude_cli import ClaudeModel
    every = ("low", "medium", "high", "xhigh", "max")
    return (ClaudeModel("", "Default (recommended)", "Opus 5.5 · Best for everyday, complex tasks",
                        "claude-opus-5-5", every, True),
            ClaudeModel("opus", "Opus 5.5", "For complex work and everyday tasks",
                        "claude-opus-5-5", every, True),
            ClaudeModel("sonnet", "Sonnet 5.5", "Most efficient for simpler tasks",
                        "claude-sonnet-5-5", every),
            ClaudeModel("haiku", "Haiku 5.5", "Fastest for quick answers", "claude-haiku-5-5", every),
            ClaudeModel("claude-opus-4-8", "Opus 4.8", "Best for everyday, complex tasks",
                        "claude-opus-4-8", every, True, True),
            ClaudeModel("claude-haiku-4-5-20251001", "Haiku 4.5", "Fastest for quick answers",
                        "claude-haiku-4-5-20251001", (), False, True))


def d_model_details(frame, env):
    """About models for Claude, from New Session with Claude Code's list read."""
    from thechatplace.ui.dialogs import ModelDetailsDialog, NewSessionDialog
    owner = NewSessionDialog(frame, str(env["folders"]["Scratch"]))
    owner._claude_catalogs["subscription"] = _claude_probe_catalog()
    owner._claude_status["subscription"] = ("Claude Code's own list, read at 2:41 PM. The "
                                            "versions and effort levels are what Claude Code reported.")
    owner._on_provider()
    choices, status = owner._model_info_choices(), owner._model_info_status()
    owner.Destroy()
    return lambda: frame._modal(ModelDetailsDialog(frame, "Claude", choices, "sonnet", status,
        lambda done: done(choices, status), frame._feedback))


def d_new_session_claude_versions(frame, env):
    """New Session once Claude Code's list is read: each model with its
    version, and Effort as the chosen model takes it (#843)."""
    from thechatplace.ui.dialogs import NewSessionDialog
    dialog = NewSessionDialog(frame, str(env["folders"]["Scratch"]))
    dialog._claude_catalogs["subscription"] = _claude_probe_catalog()
    dialog._on_provider()
    dialog._choose_model("claude-haiku-4-5-20251001")
    return lambda: frame._modal(dialog)


def d_model_details_codex(frame, env):
    from thechatplace.model_details import describe_models
    from thechatplace.providers.codex_models import CodexModel
    from thechatplace.ui.dialogs import ModelDetailsDialog
    choices = describe_models("codex", "subscription", (
        CodexModel("probe-fast", "Synthetic fast model", ("low", "high"), "low", False,
                   "For small tasks that need a quick response.", ("text",)),
        CodexModel("probe-deep", "Synthetic reasoning model", ("medium", "high"), "medium", True,
                   "For difficult analysis across several files.", ("text", "image"))))
    status = "Synthetic provider catalog fetched for the visual probe."
    return lambda: frame._modal(ModelDetailsDialog(frame, "Codex", choices, "probe-fast", status,
        lambda done: done(choices, status), frame._feedback))


def d_model_details_copilot(frame, env):
    from thechatplace.model_details import describe_models
    from thechatplace.ui.dialogs import ModelDetailsDialog
    choices = describe_models("copilot", "subscription", (("", "Copilot's configured model"),
        ("probe", "Synthetic Copilot model (1x)")))
    status = ("The models Copilot offered its latest chat here. Refresh reads that list "
              "again; it doesn't start a chat.")
    return lambda: frame._modal(ModelDetailsDialog(frame, "Copilot", choices, "probe", status,
        lambda done: done(choices, status), frame._feedback))


def d_model_details_copilot_empty(frame, env):
    from thechatplace.ui.dialogs import ModelDetailsDialog, NewSessionDialog
    owner = NewSessionDialog(frame, str(env["folders"]["Scratch"]),
                             providers=("copilot",), provider="copilot")
    choices, status = owner._model_info_choices(), owner._model_info_status()
    owner.Destroy()
    return lambda: frame._modal(ModelDetailsDialog(frame, "Copilot", choices, "", status,
        lambda done: done(choices, status), frame._feedback))


def d_model_details_api(frame, env):
    from thechatplace.model_details import describe_models
    from thechatplace.providers.codex_models import CodexModel
    from thechatplace.ui.dialogs import ModelDetailsDialog
    choices = describe_models("codex", "api", (
        CodexModel("gpt-5-nano", "GPT-5 nano", ("low", "medium", "high"), "low", True, catalog_source="dated"),
        CodexModel("probe-unpriced", "Synthetic unpriced model", (), "", False)))
    status = "Dated API choices. Live choices may be unavailable; refresh does not update the dated price table."
    return lambda: frame._modal(ModelDetailsDialog(frame, "Codex, API credits", choices, "gpt-5-nano", status,
        lambda done: done(choices, status), frame._feedback))


def d_new_session_worktree(frame, env):
    """New Session with A new worktree and a new branch, so Start from is on
    (#561). The repository is described rather than made, as the test VM has
    no git: what the dialog would read from a clone on branch work, whose
    remote has a main branch."""
    from thechatplace import workplaces
    from thechatplace.ui.dialogs import NewSessionDialog, WORK_IN_WORKTREE
    folder = str(env["folders"]["Scratch"])
    dialog = NewSessionDialog(frame, folder)
    info = workplaces.RepoInfo(top=folder, main=folder, common=folder + "\\.git", rel="",
                               branch="work", branches=["older"], busy=["work"],
                               remotes=["origin/main"])
    # Every read of the folder, now and when the dialog opens and the folder
    # box loses the focus, answers with that description.
    def described(folder):
        wx.CallAfter(dialog._repo_read, folder, info, "origin/main", False)
        wx.CallAfter(choose)

    def choose():
        dialog.work_in.SetSelection(WORK_IN_WORKTREE)
        dialog._on_work_in()
        if dialog.branch.GetValue() != "fix/login":
            dialog.branch.SetValue("fix/login")
        dialog._sync_start_from()
    for _ in range(150):  # its first, real read finishes first, so it can't land after
        if dialog._repo_known:
            break
        wx.SafeYield()
        time.sleep(0.1)
    dialog._read_repo = described
    dialog._repo_for = ""
    dialog.refresh_repo()
    return lambda: frame._modal(dialog)


def d_new_session_branch_in_use(frame, env):
    """New Session with A new worktree and main chosen while it's checked out
    in another worktree (#587): listed last, saying so, with Start from off
    and its name saying why. Described, not made, as the VM has no git."""
    from thechatplace import workplaces
    from thechatplace.ui.dialogs import NewSessionDialog, WORK_IN_WORKTREE
    folder = str(env["folders"]["Scratch"])
    dialog = NewSessionDialog(frame, folder)
    info = workplaces.RepoInfo(top=folder, main=folder, common=folder + "\\.git", rel="",
                               branch="work", branches=["older"], busy=["work", "main"],
                               remotes=["origin/main"],
                               busy_at={"work": folder,
                                        "main": folder + "\\.claude\\worktrees\\main"})

    def described(folder):
        wx.CallAfter(dialog._repo_read, folder, info, "origin/main", False)
        wx.CallAfter(choose)

    def choose():
        dialog.work_in.SetSelection(WORK_IN_WORKTREE)
        dialog._on_work_in()
        dialog.branch.SetStringSelection("main (in use in another worktree)")
        dialog._sync_start_from()
    for _ in range(150):
        if dialog._repo_known:
            break
        wx.SafeYield()
        time.sleep(0.1)
    dialog._read_repo = described
    dialog._repo_for = ""
    dialog.refresh_repo()
    return lambda: frame._modal(dialog)


def d_new_session_api_credits(frame, env):
    """New Session with Charge to (#658): API credits chosen, so the note
    says so and the model list offers Fable, which is chosen."""
    from thechatplace.ui.dialogs import NewSessionDialog
    dialog = NewSessionDialog(frame, env["folders"]["Scratch"], api_key=True)
    dialog.charge.SetSelection(1)
    dialog._on_charge()
    dialog.model.SetSelection(dialog.model.GetStrings().index("Fable"))
    return lambda: frame._modal(dialog)


def d_new_session_fable_plan(frame, env):
    """New Session signed in to a Max plan (#722): the subscription offers
    Fable, which is chosen, and the note says what happens past its allowance."""
    from thechatplace.ui.dialogs import NewSessionDialog
    before, frame.claude_plan = frame.claude_plan, "max"
    try:
        dialog = NewSessionDialog(frame, env["folders"]["Scratch"])
    finally:
        frame.claude_plan = before  # the dialog keeps what it read
    dialog.model.SetSelection(dialog.model.GetStrings().index("Fable"))
    return lambda: frame._modal(dialog)


def d_new_session_openai(frame, env):
    from thechatplace.ui.dialogs import NewSessionDialog
    dialog = NewSessionDialog(frame, env['folders']['Scratch'], providers=('codex',),
                              provider='codex', openai_key=True)
    dialog.charge.SetSelection(1)
    dialog._on_charge()
    return lambda: frame._modal(dialog)


def d_new_session_unpriced(frame, env):
    from thechatplace.ui.dialogs import NewSessionDialog
    from thechatplace.providers.codex_models import CodexModel
    dialog = NewSessionDialog(frame, env['folders']['Scratch'], providers=('codex',),
                              provider='codex', openai_key=True)
    dialog._api_models = (CodexModel('future-model', 'Future model', ('low',), 'low', False),)
    dialog.charge.SetSelection(1)
    dialog._on_charge()
    dialog._choose_model("future-model")
    return lambda: frame._modal(dialog)


def d_openai_unpriced(frame, env):
    from thechatplace.ui.dialogs import UnpricedApiDialog
    return lambda: frame._modal(UnpricedApiDialog(frame, 'future-model', 2))


def d_usage_credits(frame, env):
    """"Use usage credits?" (#722), as Send asks it in a Fable chat once its
    turns are charged to usage credits."""
    from thechatplace.ui.dialogs import UsageCreditsDialog
    question = frame._overage_question("Visual probe", "fable")
    return lambda: frame._modal(UsageCreditsDialog(frame, question))


def d_express_continue(frame, env):
    """R in Express on a desktop app chat (#737): why it can't be replied to
    here, and whether to continue it here, Cancel the default (bld02)."""
    from thechatplace.ui.dialogs import ContinueHereQuestionDialog
    info = next(s for s in frame._snapshot.sessions if s.title == "Fix the flaky upload test")
    from thechatplace import express
    question = (f"{frame._read_only_note(info)}\n\n"
                "Continue it here, as a copy you can reply to?")
    return lambda: frame._modal(ContinueHereQuestionDialog(frame, express.reply_title(info),
                                                           question))


def d_yes_no(frame, env):
    """The dialog every Yes or No question is asked with (#774), with the
    longest kind: deleting a chat for good."""
    from thechatplace.ui import dialogs
    real = getattr(dialogs.YesNoDialog, "real", dialogs.YesNoDialog)
    return lambda: frame._modal(real(
        frame, 'Delete "Visual probe" permanently? Its conversation (Claude Code\'s transcript) is '
        "deleted from this computer and can't be brought back.", "Delete Session Permanently"))


def d_codex_new(frame, env):
    from thechatplace.ui.dialogs import NewSessionDialog
    return lambda: frame._modal(NewSessionDialog(frame, env["folders"]["Scratch"],
                                                providers=("claude", "codex"), provider="codex",
                                                load_rules=lambda folder, done: done(2, False)))


def d_codex_auto_review(frame, env):
    from thechatplace.ui.dialogs import NewSessionDialog
    dialog = NewSessionDialog(frame, env['folders']['Scratch'], providers=('codex',), provider='codex',
                              load_rules=lambda folder, done: done(0, False))
    dialog.mode.SetSelection(3)
    return lambda: frame._modal(dialog)


def d_codex_review_history(frame, env):
    from thechatplace.own_store import OwnSession
    from thechatplace.ui.dialogs import ChatPermissionsDialog
    from thechatplace.ui.permission_hosts import CodexPermissions
    record = OwnSession('review-probe', 'Automatic review preview', str(env['folders']['Scratch']),
                        provider='codex', provider_options={'sandbox': 'workspace-write',
                            'approval_policy': 'on-request', 'approvals_reviewer': 'auto_review'})
    host = CodexPermissions(frame, record.to_info(), record)
    host.load = lambda done: done([], None)
    from thechatplace.ui.permission_hosts import REVIEW_HISTORY_HEADING, review_history_text
    # Oldest first, as the history is kept; Chat Permissions shows it newest first.
    host.native = lambda done: done(review_history_text([
        ('turn-1', 'review-1', 'Codex automatic review denied the request.\n'
         'Reason: Access was outside the requested task.'),
        ('turn-2', 'review-2', 'Codex automatic review allowed the request.\nCommand: git status\n'
         'Reason: Read the project status.')]))
    dialog = ChatPermissionsDialog(frame, record.title, host)
    wx.CallAfter(dialog.note.ShowPosition, dialog.note.GetValue().index(REVIEW_HISTORY_HEADING))
    return lambda: frame._modal(dialog)


def d_copilot_continue(frame, env):
    """Continue Here from a Copilot chat that may still be working (#423):
    the longest note, and Model with the choices New Session offers."""
    from thechatplace.ui.dialogs import NewSessionDialog
    from thechatplace.sessions import WORKING
    models = (("auto", "Auto (1x)"), ("gpt-probe-mini", "GPT Probe Mini (0.33x)"))
    return lambda: frame._modal(NewSessionDialog(frame, env["folders"]["Scratch"],
        continue_from="Copilot still working", providers=("copilot",), provider="copilot",
        source_state=WORKING, copilot_models=models))


def d_muse_continue(frame, env):
    """Continue Here from a chat started in Muse Code that may still be
    working (#701): the longest note, and Model and Effort starting on the
    original chat's own."""
    from thechatplace.ui.dialogs import NewSessionDialog
    from thechatplace.sessions import WORKING
    choices = {"models": (("muse-probe-a", "muse-probe-a", ("low", "medium", "high"), "high"),
                          ("muse-probe-b", "muse-probe-b", ("minimal", "low", "high", "max"), "max")),
               "profiles": ((":read-only", "Read only"), (":ask-me", "Ask me"),
                            (":auto-review", "Auto-review"), (":unrestricted", "Unrestricted"))}
    return lambda: frame._modal(NewSessionDialog(frame, env["folders"]["Scratch"],
        continue_from="Muse Code still working", providers=("muse",), provider="muse",
        source_state=WORKING, load_muse_choices=lambda done: done(choices, False)))


def d_copilot_new(frame, env):
    from thechatplace.ui.dialogs import NewSessionDialog
    return lambda: frame._modal(NewSessionDialog(frame, env["folders"]["Scratch"],
                                                providers=("claude", "codex", "copilot"),
                                                provider="copilot"))


def d_muse_new(frame, env):
    from thechatplace.ui.dialogs import NewSessionDialog
    # Synthetic choices shaped like installed Muse 1.4.24's, so Model,
    # Effort and Permission mode show their lists, not only Muse's defaults.
    choices = {"models": (("muse-probe-a", "muse-probe-a", ("low", "medium", "high"), "high"),
                          ("muse-probe-b", "muse-probe-b", ("minimal", "low", "high", "max"), "max")),
               "profiles": ((":read-only", "Read only"), (":ask-me", "Ask me"),
                            (":auto-review", "Auto-review"), (":unrestricted", "Unrestricted"))}
    return lambda: frame._modal(NewSessionDialog(frame, env["folders"]["Scratch"],
                                                providers=("claude", "muse"),
                                                provider="muse",
                                                load_muse_choices=lambda done: done(choices, False)))


def d_muse_approval(frame, env):
    """Muse Code asks permission to run a command in an owned chat."""
    from thechatplace.ui.dialogs import MuseApprovalDialog
    # Shaped as the window builds it from a 1.5.0 request: the heading
    # says what it would do and the tool, the box holds the command (#701).
    # The tool's name is a long one, so the layout check measures the
    # heading wrapped.
    dialog = MuseApprovalDialog(frame, "Muse probe chat",
                                "pytest -q tests/test_muse_execution.py",
                                '{"command": "pytest -q tests/test_muse_execution.py"}', "approval",
                                heading="Muse Code wants to run a command, using "
                                        "synthetic_server__run_a_command_in_the_workspace")
    return lambda: frame._modal(dialog)


def d_muse_question(frame, env):
    """An actual answer entry, rather than an allow/deny decision."""
    from thechatplace.ui.dialogs import MuseApprovalDialog
    dialog = MuseApprovalDialog(frame, "Muse probe chat", "Choose a test scope", "",
                                "question", questions=({
                                    "id": "scope", "header": "Scope",
                                    "question": "Which synthetic tests should run?",
                                    "selection": {"mode": "single"},
                                    "options": [{"label": "Focused tests"},
                                                {"label": "Full suite"}],
                                },))
    return lambda: frame._modal(dialog)


def d_chat_permissions_muse(frame, env):
    """Chat, Chat Settings, Chat Permissions for an owned Muse Code chat:
    nothing is kept here, so there are no rules to remove."""
    from thechatplace.own_store import OwnSession
    from thechatplace.ui.dialogs import ChatPermissionsDialog
    from thechatplace.ui.permission_hosts import MusePermissions
    record = OwnSession("probe-muse", "Muse probe chat",
                        str(env["folders"]["Scratch"]), provider="muse", started=True)
    host = MusePermissions(frame, record.to_info(), record)
    return lambda: frame._modal(ChatPermissionsDialog(frame, record.title, host))


def d_new_session_copilot(frame, env):
    """New Session for Copilot once a Copilot chat here has listed its
    models (#422): Model enabled, with each model's cost, and Permission mode
    enabled on Plan, its longer label (#424). Synthetic names."""
    from thechatplace.ui.dialogs import NewSessionDialog
    models = (("auto", "Auto (1x)"), ("gpt-probe", "GPT Probe (1x)"),
              ("gpt-probe-mini", "GPT Probe Mini (0.33x)"),
              ("probe-sonnet", "Probe Sonnet Long Model Name (preview) (1x)"))
    dialog = NewSessionDialog(frame, env["folders"]["Scratch"],
                              providers=("claude", "codex", "copilot"), provider="copilot",
                              copilot_models=models)
    dialog.model.SetSelection(4)  # 0 is "Copilot's configured model": the long name, the worst case
    dialog.mode.SetSelection(1)  # Plan: the longer of the two mode labels
    return lambda: frame._modal(dialog)


def _copilot_request(tool_call):
    from thechatplace.providers.copilot_runtime import CopilotRequest
    return CopilotRequest.decode(1, {"toolCall": tool_call, "options": [
        {"optionId": "allow_once", "kind": "allow_once"},
        {"optionId": "allow_always", "kind": "allow_always"},
        {"optionId": "reject_once", "kind": "reject_once"}]})


def d_copilot_permission(frame, env):
    """Copilot asks to run a command, as Copilot CLI 1.0.103 asks (#352)."""
    from thechatplace.ui.dialogs import CodexPermissionDialog
    command = "git checkout -b fix-upload-test && python -m pytest tests/test_upload.py"
    request = _copilot_request({"toolCallId": "call-1", "kind": "execute",
                                "title": "Run the upload tests on a new branch",
                                "rawInput": {"command": command, "commands": [
                                    {"identifier": "git checkout -b fix-upload-test", "readOnly": False},
                                    {"identifier": "python -m pytest tests/test_upload.py", "readOnly": False}]}})
    return lambda: frame._modal(CodexPermissionDialog(frame, "Copilot preview", request,
                                                      provider="Copilot"))


def d_copilot_permission_keep(frame, env):
    """Copilot asks to run a command it may keep for the chat: Allow for This
    Chat is offered (#426)."""
    from thechatplace.providers.copilot_auto_store import Kept
    from thechatplace.ui.dialogs import CodexPermissionDialog
    request = _copilot_request({"toolCallId": "call-1", "kind": "execute",
                                "title": "Run the tests",
                                "rawInput": {"command": "npm test", "commands": [
                                    {"identifier": "npm test", "readOnly": False}]}})
    return lambda: frame._modal(CodexPermissionDialog(frame, "Copilot preview", request,
                                                      chat_rule=Kept("npm test"),
                                                      provider="Copilot"))


def d_chat_permissions_copilot(frame, env, *, moved=False):
    """Chat, Chat Settings, Chat Permissions for a Copilot chat in Auto, with two commands
    allowed for it and your rules listed (#426). ``moved``: a command allowed
    by hand may have moved Copilot's shell, so its commands ask."""
    from thechatplace.own_store import OwnSession
    from thechatplace.providers.copilot_auto_store import Kept
    from thechatplace.providers.copilot_runtime import AGENT_MODE, CopilotChatState
    from thechatplace.ui.dialogs import ChatPermissionsDialog
    from thechatplace.ui.permission_hosts import CopilotPermissions
    folder = str(env['folders']['Scratch'])
    record = OwnSession('probe', 'Copilot preview', folder, provider='copilot', started=True)
    info = record.to_info()
    frame._codex_states[info.key] = CopilotChatState(
        'probe', 'idle', mode=AGENT_MODE, auto=True, location_changed=moved,
        auto_allowed=((1, 'Command: Get-ChildItem'), (2, 'Command: npm test (your rule)')))
    host = CopilotPermissions(frame, info, record)
    kept = [Kept('npm run build', 1792400000000), Kept('npm run lint', 1792400000000)]
    host.load = lambda done: done(host._rows(kept), None)
    host.native = lambda done: done('Your rules, allowed without asking:\nnpm test\n\n'
                                    'Your rules, always asked:\ngit push *')
    return lambda: frame._modal(ChatPermissionsDialog(frame, 'Copilot preview', host))


def d_chat_permissions_copilot_moved(frame, env):
    """Chat Permissions once Copilot's shell may have moved: it says commands
    ask until Restart Copilot (#426)."""
    return d_chat_permissions_copilot(frame, env, moved=True)


def d_copilot_files(frame, env):
    from thechatplace.ui.dialogs import CodexPermissionDialog
    folder = env["tmp"].as_posix()
    request = _copilot_request({"toolCallId": "call-2", "kind": "edit", "title": "Create notes.txt",
                                "rawInput": {"fileName": f"{folder}/notes.txt",
                                             "diff": f"--- a/dev/null\n+++ b/{folder}/notes.txt\n"
                                                     "+First synthetic line\n+Second synthetic line\n"}})
    return lambda: frame._modal(CodexPermissionDialog(frame, "Copilot preview", request,
                                                      provider="Copilot"))


def d_codex_mode(frame, env, plan=False):
    """Chat, Chat Settings, Change Permission Mode for an owned Codex chat, as
    codex_chats._change_codex_permissions builds it: the four file access
    rows and Plan (#596, decision 17), the chat's own marked "(now)". With
    ``plan`` the chat is in Plan, and the text above the list says with what
    file access."""
    from thechatplace.ui.dialogs import codex_permission_prompt, single_choice_dialog
    from thechatplace.ui.permission_hosts import CODEX_PLAN, CODEX_PLAN_LABEL, CODEX_REVIEW_MODES
    title = 'Review saved command rules for a deliberately long synthetic chat title'
    folder = str(Path(env['folders']['Scratch']) / 'long-synthetic-project-folder' / 'nested-folder-for-permission-review')
    choices = CODEX_REVIEW_MODES + [(CODEX_PLAN, CODEX_PLAN_LABEL)]
    now = CODEX_PLAN if plan else choices[3][0]
    access = CODEX_REVIEW_MODES[3][1] if plan else ''
    grant = choices[3][0]
    dialog = single_choice_dialog(frame, codex_permission_prompt(frame, title, folder, access),
        'Change Permission Mode', [label + (' (now)' if value == now else '')
                                   + (' (file access now)' if plan and value == grant else '')
                                   for value, label in choices],
        list_name='Permission mode',
        selection=[value for value, _label in choices].index(now))
    return lambda: frame._modal(dialog)


def d_codex_mode_plan(frame, env):
    return d_codex_mode(frame, env, plan=True)


def d_copilot_change_mode(frame, env):
    """Chat, Chat Settings, Change Permission Mode for an owned Copilot chat in Auto (#426):
    agent, plan or Auto, the current one marked "(now)" and selected, as
    codex_chats._change_copilot_mode and main_frame._change_setting build it
    where no organisation manages Copilot. Auto's, with "(now)", is the
    widest row, so it's the one measured (Kelly's review of 8345ddd)."""
    from thechatplace.ui.dialogs import (COPILOT_AUTO, COPILOT_AUTO_LABEL, COPILOT_SESSION_MODES,
                                         single_choice_dialog)
    title = "Plan the synthetic probe project's long refactor"
    offered = COPILOT_SESSION_MODES + ((COPILOT_AUTO, COPILOT_AUTO_LABEL),)
    labels = [f"{label} (now)" if value == COPILOT_AUTO else label
              for value, label in offered]
    dialog = single_choice_dialog(frame, f"Mode for {title}:",
                                  "Change Permission Mode", labels,
                                  selection=len(labels) - 1)
    return lambda: frame._modal(dialog)


def d_codex_owned_properties(frame, env):
    from thechatplace.own_store import OwnSession
    from thechatplace.properties import session_properties
    record = OwnSession('synthetic-policy', 'Codex policy preview', str(env['folders']['Scratch']), provider='codex',
        provider_options={'model': 'Synthetic model', 'effort': 'high', 'sandbox': 'workspace-write',
            'approval_policy': 'on-request', 'workspace_root': str(env['folders']['Scratch'])})
    rows = session_properties(record.to_info(), own=record, saved_rule_count=2)
    # The title the app gives it (main_frame.on_properties), not the bare session name.
    return lambda: frame._show_properties('Properties of Codex policy preview', rows, None)


def d_codex_continue(frame, env):
    from thechatplace.ui.dialogs import NewSessionDialog
    from thechatplace.sessions import WORKING
    return lambda: frame._modal(NewSessionDialog(frame, env["folders"]["Scratch"],
        continue_from="Codex still working", providers=("codex",), provider="codex", source_state=WORKING))


def d_codex_models(frame, env):
    from thechatplace.ui.dialogs import NewSessionDialog
    from thechatplace.providers.codex_models import CodexModel
    def show():
        dialog = NewSessionDialog(frame, env["folders"]["Scratch"],
                                  providers=("claude", "codex"), provider="codex")
        dialog._set_codex_models((CodexModel('synthetic', 'Synthetic Codex model',
            ('low', 'medium', 'high', 'xhigh'), 'medium', True),), False)
        dialog.model.SetSelection(1)
        dialog._on_model()
        dialog.effort_choice.SetSelection(4)
        frame._modal(dialog)
    return show


def d_github_repos(frame, env):
    """New Session, From GitHub: opened from inside New Session, so built
    here directly, as New Session builds it."""
    from thechatplace.ui.dialogs import GitHubRepoDialog
    # A GitHub folder like a real one: the temporary folder's long path would
    # make "Cloned into ..." fit or not depending on the machine.
    github = r"C:\Users\probe\GitHub" if IS_WINDOWS else "/Users/probe/GitHub"
    return lambda: frame._modal(GitHubRepoDialog(frame, "gh.exe", github))


def d_continue_here(frame, env):
    _open(frame, "Fix the flaky upload test")
    return frame.on_continue_here


def d_update_installed(frame, env):
    from thechatplace.ui.dialogs import UpdateInstalledDialog
    return lambda: frame._modal(UpdateInstalledDialog(frame, "0.2.0", lambda: None))


def d_permission(frame, env):
    _waiting(frame, _request("Bash", {"command": "git push origin release/0.2",
                                      "description": "Push the release branch"}))
    return frame.on_answer


def d_question(frame, env):
    _waiting(frame, _request("AskUserQuestion", {"questions": [
        {"header": "Branch", "question": "Which name should the release branch use?",
         "options": [{"label": "release/0.2", "description": "Matches the last release"},
                     {"label": "v0.2-prep", "description": "Shorter"}]},
        {"header": "Checks", "question": "Which checks should run first?", "multiSelect": True,
         "options": [{"label": "Unit tests"}, {"label": "Smoke test"}, {"label": "Lint"}]}]},
        "q1"))
    return frame.on_answer


def d_question_preview(frame, env):
    """#415: text Claude wrote before asking, and options with previews."""
    import fake_env
    from thechatplace.claude_cli import TurnEvent
    _open(frame, "Visual probe")
    frame._pending.clear()
    frame._runners["own-1"] = fake_env.FakeRunner([], "", "", None)
    for kind, text in [("text", "Here's the announcement for the release:"),
                       ("text", "The Chat Place 0.3.2 is out. Copilot chats can join agent "
                                "conversations, and Changed Files works for Codex chats."),
                       ("tool", "AskUserQuestion")]:
        frame._on_turn_event({"id": "own-1"}, "Visual probe", TurnEvent(kind, text=text))
    _waiting(frame, _request("AskUserQuestion", {"questions": [
        {"header": "Mastodon", "question": "Post this announcement to Mastodon?",
         "options": [{"label": "Post it", "description": "Post it publicly",
                      "preview": "The Chat Place 0.3.2 is out. Copilot chats can join agent "
                                 "conversations, and Changed Files works for Codex chats.\n\n"
                                 "https://github.com/TheIdeaPlace/AIChat/releases/tag/v0.3.2"},
                     {"label": "Change it", "description": "Say what to change"},
                     {"label": "Don't post"}]}]}, "q2"))
    return frame.on_answer


def d_codex_permission(frame, env):
    from thechatplace.providers.codex_requests import CodexRequest, COMMAND
    from thechatplace.ui.dialogs import CodexPermissionDialog
    # The widest current shape (#284): extra access, a lasting offer left
    # out, and every refusal, so the button row's fit is measured.
    folder = env["tmp"].as_posix()
    request = CodexRequest(1, COMMAND, "probe", "turn", "item",
                           command="git checkout -b fix", cwd=folder,
                           reason="The sandbox blocked writing Git's HEAD.lock.",
                           decisions=("accept", "decline", "cancel"),
                           extra_access=(f"Write access to {folder}/.git", "Network access to any site"),
                           saved_rule_offered=True)
    return lambda: frame._modal(CodexPermissionDialog(frame, "Codex preview", request))


def d_codex_chat_options(frame, env):
    from thechatplace.chat_options import ChatOptions
    from thechatplace.ui.dialogs import ChatOptionsDialog
    dialog = ChatOptionsDialog(frame, 'Codex review', str(env['folders']['Scratch']),
        options=ChatOptions(instructions='Use concise explanations.\nRun the affected tests.'),
        folders=[str(env['folders']['Website'])], provider='codex', existing=True,
        feedback=frame._feedback)
    return lambda: frame._modal(dialog)


def d_chat_options(frame, env):
    """Chat, Chat Settings, Chat Options on a Claude chat with an agent, instructions, an
    output style and a more folder (#468), the folder's choices known."""
    _open(frame, "Visual probe")
    other = str(env["folders"]["Website"])
    frame.store.update("own-1", agent="code-reviewer", output_style="Concise",
                       instructions="Answer in British English.\nNever change the tests.",
                       allowed_dirs=[other], allowed_dirs_at={other: 1_792_400_000_000})
    return frame.on_chat_options


def d_ask_aside(frame, env, provider='Claude'):
    """Ask Aside (#468) after two questions: one answered, one still being
    answered, the answered one selected in the Answer box."""
    from thechatplace.aside import AsideEvent
    from thechatplace.ui.dialogs import AskAsideDialog
    runners = []

    class Asked:
        def cancel(self):
            # As the real runner does, so Escape in the Orca steps stops the
            # answer that's still coming, and the next one can close it.
            runners[-1](AsideEvent("failed", "Stopped."))

    def ask(question, on_event):
        runners.append(on_event)
        return Asked()
    # Its feedback is the window's, as the app gives it (codex_extras.py,
    # claude_extras.py), so "Stopped asking" reaches a screen reader (#936).
    dialog = AskAsideDialog(frame, "Visual probe", ask, provider=provider,
                            feedback=frame._feedback)
    dialog.question.SetValue("Which file did you change for the upload bug?")
    dialog.on_ask()
    runners[0](AsideEvent("done", "uploader.py: it now flushes and closes the file before it "
                                  "signals that the upload is done.\n\nNothing else changed."))
    dialog.question.SetValue("Did the tests pass afterwards?")
    dialog.on_ask()
    dialog._streamed_at = 0.0
    runners[1](AsideEvent("text", "Yes: all 12"))
    dialog.history.SetSelection(0)
    dialog._show_selected()
    return lambda: frame._modal(dialog)


def d_chat_permissions(frame, env):
    """Chat, Chat Settings, Chat Permissions on a Claude chat with two kept rules (one from
    before times were kept, one with its time, #329) and a kept folder (#334)."""
    _open(frame, "Visual probe")
    folder = str(env["folders"]["Scratch"])
    frame.store.update("own-1", allowed_tools=["Bash(git push:*)", "WebFetch(domain:docs.python.org)"],
                       allowed_tools_at={"WebFetch(domain:docs.python.org)": 1_792_400_000_000},
                       allowed_dirs=[folder], allowed_dirs_at={folder: 1_792_400_000_000})
    return frame.on_chat_permissions


def d_connected_tools(frame, env):
    """Tools, Connected Tools (#468): a Claude chat's MCP servers and claude.ai
    connectors (made up), one turned off for the chat, the list read."""
    _open(frame, "Visual probe")
    frame.store.update("own-1", disabled_mcp=["plugin:probe-tools:notes"])
    return frame.on_connected_tools


def d_connected_tools_empty(frame, env):
    """Connected Tools in a Claude chat whose folder has none (#746): the line
    saying why, with Details saying how to add one. A Codex chat checked
    earlier had 2."""
    _open(frame, "Visual probe")
    env["mcp"]["servers"] = []
    frame.connected_tool_counts['Codex'] = 2
    return frame.on_connected_tools


def s_codex_attachments(frame, env):
    s_main_codex_owned(frame, env)
    info = frame._open
    frame._add_attachments(info.key, [str(env['tmp'] / 'reference-diagram.png'),
                                     str(env['tmp'] / 'requirements.txt')])


def d_codex_aside(frame, env):
    return d_ask_aside(frame, env, provider='Codex')


def d_codex_tools(frame, env):
    from thechatplace.providers.codex_tools import CodexTool
    from thechatplace.ui.dialogs import ConnectedToolsDialog
    from thechatplace.ui.codex_tools_host import CodexConnectedTools
    s_main_codex_owned(frame, env)
    host = CodexConnectedTools(frame, frame._open)
    host.load = lambda done: done([CodexTool('project-notes', 'connected', ('find_notes',), False),
                                  CodexTool('build-reports', 'needs-auth', (), False),
                                  CodexTool('reference-search', 'off', (), True),
                                  CodexTool('ccd_session_mgmt', 'connected', off_for_chat=False, is_session_tools=True),
                                  CodexTool('app:demo', 'available', app_id='demo', display_name='Project documents')], '')
    return lambda: frame._modal(ConnectedToolsDialog(frame, 'Codex review', host))


def d_codex_tools_apps_unavailable(frame, env):
    """Codex couldn't list apps (#729): the "Apps unavailable" row after the
    configured servers, selected, so its neutral button and its words in
    Details show."""
    from thechatplace.providers.codex_tools import CodexTool, apps_unavailable
    from thechatplace.ui.dialogs import ConnectedToolsDialog
    from thechatplace.ui.codex_tools_host import CodexConnectedTools
    s_main_codex_owned(frame, env)
    host = CodexConnectedTools(frame, frame._open)
    rows = [CodexTool('project-notes', 'connected', ('find_notes',), False),
            CodexTool('reference-search', 'off', (), True),
            apps_unavailable('Codex timed out while listing apps.')]
    host.load = lambda done: done(rows, '')

    def opener():
        dialog = ConnectedToolsDialog(frame, 'Codex review', host)
        dialog._fill(rows, select=len(rows) - 1)
        return frame._modal(dialog)
    return opener


def d_codex_tools_more_apps(frame, env):
    """The ChatGPT catalog as one row (#729's end-to-end test): the servers,
    the apps the account can use, then "More ChatGPT apps", selected, so its
    neutral button and its words in Details show."""
    from thechatplace.providers.codex_tools import CodexTool, more_apps
    from thechatplace.ui.dialogs import ConnectedToolsDialog
    from thechatplace.ui.codex_tools_host import CodexConnectedTools
    s_main_codex_owned(frame, env)
    host = CodexConnectedTools(frame, frame._open)
    rows = [CodexTool('project-notes', 'connected', ('find_notes',), False),
            CodexTool('reference-search', 'off', (), True),
            CodexTool('app:docs', 'available', app_id='docs', display_name='Project documents'),
            CodexTool('app:maps', 'available', app_id='maps', display_name='Trail maps'),
            more_apps(5022)]
    host.load = lambda done: done(rows, '')

    def opener():
        dialog = ConnectedToolsDialog(frame, 'Codex review', host)
        dialog._fill(rows, select=len(rows) - 1)
        return frame._modal(dialog)
    return opener


def d_codex_tools_read_only(frame, env):
    """A Codex chat started elsewhere (#729's acceptance test): the servers
    set up for its folder, with no Turn Off for This Chat, since its tools
    can't change here."""
    from types import SimpleNamespace
    from thechatplace.providers.codex_tools import CodexTool
    from thechatplace.ui.dialogs import ConnectedToolsDialog
    from thechatplace.ui.codex_tools_host import CodexConnectedTools
    s_main_codex_owned(frame, env)
    info = SimpleNamespace(cli_session_id='probe-elsewhere', is_own=False, title='Codex review',
                           key=None)
    host = CodexConnectedTools(frame, info)
    host.load = lambda done: done([
        CodexTool('project-notes', 'configured', off_for_chat=False, read_only=True),
        CodexTool('everything', 'configured', off_for_chat=False, read_only=True,
                  auth='unsupported')], '')
    return lambda: frame._modal(ConnectedToolsDialog(frame, 'Codex review', host))


def d_codex_tools_sign_in(frame, env):
    """Connected Tools' Sign In asks before opening a server's sign-in page
    (#598), titled for what it is, with where it goes and the whole address on
    the Address box's one line, and no Answer Later (#729's acceptance
    test). The dialog the host itself builds."""
    from thechatplace.providers.codex_tools import CodexTool
    from thechatplace.ui.codex_tools_host import sign_in_dialog
    s_main_codex_owned(frame, env)
    server = CodexTool('project-notes', 'needs-auth', (), False)
    url = ('https://notes.example/authorize?response_type=code&client_id=probe-client'
           '&redirect_uri=http%3A%2F%2F127.0.0.1%3A49152%2Fcallback&state=probe')
    return lambda: frame._modal(sign_in_dialog(frame, server, url, feedback=frame._feedback))


def s_main_codex_queue_edited(frame, env):
    from dataclasses import replace
    from thechatplace.providers.codex_input import CodexInput
    import wx
    import fake_env
    s_main_codex_owned(frame, env)
    info = frame._open
    state = frame._codex_states[info.key]
    queued = CodexInput('Run the unit tests next.')
    state = replace(state, queued=(queued,))
    frame._codex_states[info.key] = state
    runtime = frame.sessions._providers['codex'].runtime
    def take(record, index, expected):
        assert index == 0 and expected is queued
        runtime.snapshot = lambda native: replace(state, queued=())
        wx.CallAfter(frame._on_owned_update, 'codex', replace(state, queued=()))
        return expected
    runtime.take_queued = take
    frame._rebuild_chat_list()
    frame.chat_list.SetSelection(len(frame._visible_messages()) - 1)
    frame.edit_queued()
    fake_env.pump(lambda: frame.reply_text.GetValue().startswith('Run the unit tests next.'), timeout=10)


def d_codex_tool_approval(frame, env):
    from thechatplace.providers.codex_requests import decode_request, ELICITATION
    from thechatplace.ui.dialogs import ElicitationDialog
    request = decode_request('probe-tool-approval', ELICITATION, {
        'threadId':'probe', 'turnId':'turn', 'serverName':'project-notes', 'mode':'form',
        'message':'Allow project-notes to run tool "update_note"?',
        'requestedSchema':{'type':'object','properties':{}},
        '_meta':{'codex_approval_kind':'mcp_tool_call',
                 'tool_params':{'note':'build checklist','text':'Run the tests before publishing.'}}})
    return lambda: frame._modal(ElicitationDialog(frame, 'Codex review', request.elicitation(),
                                                 feedback=frame._feedback))


def d_codex_tools_empty(frame, env):
    """Connected Tools in a Codex chat with no servers or apps set up (#746):
    only The Chat Place's session tools, then the line saying why, with
    Details saying how to add one. A Claude chat checked earlier had 4."""
    from thechatplace.providers.codex_tools import CodexTool
    from thechatplace.ui.dialogs import ConnectedToolsDialog
    from thechatplace.ui.codex_tools_host import CodexConnectedTools
    s_main_codex_owned(frame, env)
    frame.connected_tool_counts['Claude'] = 4
    host = CodexConnectedTools(frame, frame._open)
    host.load = lambda done: done([CodexTool('ccd_session_mgmt', 'connected', off_for_chat=False,
                                             is_session_tools=True)], '')
    return lambda: frame._modal(ConnectedToolsDialog(frame, 'Codex review', host))


def d_codex_commands(frame, env):
    from thechatplace.ui.codex_extras import COMMANDS
    from thechatplace.ui.dialogs import CommandPickerDialog
    rows = [dict(name=n, description=d, builtin=True, provider='Codex') for n, d in COMMANDS]
    rows.append(dict(name='code-reviewer', description='Review the current changes.', prefix='$'))
    return lambda: frame._modal(CommandPickerDialog(frame, rows))


def d_codex_collaboration(frame, env):
    from thechatplace.ui.codex_extras import PLAN_MODE_TITLE, PLAN_MODE_CHOICES
    return lambda: frame._choose(PLAN_MODE_TITLE,
        'Mode for Codex review, from its next turn:', list(PLAN_MODE_CHOICES))


def d_codex_rewind(frame, env):
    from thechatplace.rewind import RewindPlan
    from thechatplace.transcript import ChatMessage, USER
    from thechatplace.ui.codex_extras import REWIND_FILES_NOTE
    from thechatplace.ui.dialogs import RewindDialog
    message = ChatMessage(USER, 'Review the parser before editing it.', key='native-turn:user-message')
    plan = RewindPlan('Codex review', message, 'native-turn', files_problem=REWIND_FILES_NOTE)
    return lambda: frame._modal(RewindDialog(frame, plan))


def _elicitation(request):
    from thechatplace.claude_mcp import elicitation_from
    return elicitation_from("e1", request)


def d_elicitation_form(frame, env):
    """A connected tool asks for input with a form (#468), shaped as Claude
    Code 2.1.296 sent it. A long title, description and option, each about a
    line and a half, show how they wrap. The form is made to fit without a
    scroll bar, so all of that is in the picture (tests/test_layout.py checks):
    the Budget list, which doesn't wrap, made way for them."""
    _waiting(frame, _elicitation({
        "subtype": "elicitation", "mcp_server_name": "trip-planner",
        "message": "Where would you like to go, and for how long?", "mode": "form",
        "requested_schema": {"type": "object", "required": ["city", "nights"], "properties": {
            "city": {"type": "string", "title": "City",
                     "description": "Which city to plan for, written the way the local tourist "
                                    "office writes it, so that the hotels, trains and restaurants "
                                    "we look up are all in the right place"},
            "nights": {"type": "integer", "title": "Nights", "minimum": 1, "maximum": 14},
            "pets": {"type": "boolean", "default": False,
                     "title": "Bringing pets, which some places charge extra for and a few don't "
                              "allow at all, even when their own website says they're welcome"},
            "extras": {"type": "array", "title": "Extras", "items": {
                "enum": ["breakfast", "parking"],
                "enumNames": ["Breakfast each morning, served in your room or downstairs, for "
                              "everyone staying with you, and for anyone who joins you later on",
                              "Parking"]}}}}}))
    return frame.on_answer


def d_elicitation_url(frame, env):
    """A connected tool asks you to open a web page (#468)."""
    _waiting(frame, _elicitation({
        "subtype": "elicitation", "mcp_server_name": "plugin:probe-tools:notes",
        "message": "Open this page to finish signing in.", "mode": "url",
        "url": "https://example.com/sign-in?session=probe", "elicitation_id": "elic-1"}))
    return frame.on_answer


def d_elicitation_cant_show(frame, env):
    """A connected tool's form with a part no control here can answer (#468):
    only Decline and Answer Later."""
    _waiting(frame, _elicitation({
        "subtype": "elicitation", "mcp_server_name": "trip-planner",
        "message": "Where would you like to go?", "mode": "form",
        "requested_schema": {"type": "object", "properties": {
            "trip": {"type": "object", "title": "Trip", "properties": {
                "city": {"type": "string"}}}}}}))
    return frame.on_answer


def d_chat_permissions_empty(frame, env):
    _open(frame, "Visual probe")
    frame.store.update("own-1", allowed_tools=[], allowed_tools_at={})
    return frame.on_chat_permissions


def d_chat_permissions_codex(frame, env):
    """A Codex chat: its mode, nothing kept, and Codex's own saved rules
    listed (#307), through the window's own Codex host."""
    from thechatplace.codex_saved_rules import SavedRule
    from thechatplace.own_store import OwnSession
    from thechatplace.ui.dialogs import ChatPermissionsDialog
    from thechatplace.ui.permission_hosts import CodexPermissions
    record = OwnSession("synthetic-codex", "Codex preview", str(env["folders"]["Scratch"]),
                        provider="codex", provider_options={"sandbox": "workspace-write",
                                                            "approval_policy": "on-request"})
    saved = str(env["folders"]["Scratch"]) + "/default.rules"
    frame._load_codex_saved_rules = lambda folder, done: done((
        [SavedRule("allow", "git commit", saved), SavedRule("allow", "git push", saved),
         SavedRule("forbidden", "git push --force", saved)], [], 0, ""), False)
    host = CodexPermissions(frame, record.to_info(), record)
    host.load = lambda done: done([], None)
    return lambda: frame._modal(ChatPermissionsDialog(frame, "Codex preview", host))


def d_codex_permission_kept(frame, env):
    from thechatplace.providers.codex_requests import COMMAND, decode_request
    from thechatplace.providers.codex_permissions import candidate
    from thechatplace.ui.dialogs import CodexPermissionDialog
    folder = str(env['folders']['Scratch'])
    request = decode_request(1, COMMAND, dict(threadId='probe', turnId='turn', itemId='item',
        command='git commit -m first', cwd=folder, proposedExecpolicyAmendment=['git', 'commit'],
        availableDecisions=['accept', 'decline', 'cancel',
            {'acceptWithExecpolicyAmendment': {'execpolicy_amendment': ['git', 'commit']}}]))
    return lambda: frame._modal(CodexPermissionDialog(frame, 'Codex preview', request,
                                                     chat_rule=candidate(request, folder)))


def d_chat_permissions_codex_kept(frame, env):
    from thechatplace import codex_saved_rules
    from thechatplace.own_store import OwnSession
    from thechatplace.providers.codex_permissions import CodexChatRule
    from thechatplace.ui.dialogs import ChatPermissionsDialog
    from thechatplace.ui.permission_hosts import CodexPermissions
    folder = str(env['folders']['Scratch'])
    record = OwnSession('probe', 'Codex preview', folder, provider='codex')
    host = CodexPermissions(frame, record.to_info(), record)
    rules = [CodexChatRule('a' * 32, ('git', 'commit'), folder, ('direct',), 1792400000000),
             CodexChatRule('b' * 32, ('git', 'push'), folder, ('direct',), 1792400000000)]
    host.load = lambda done: done(host._rows(rules), None)
    host.native = lambda done: done(codex_saved_rules.describe([]))
    return lambda: frame._modal(ChatPermissionsDialog(frame, 'Codex preview', host))


def d_codex_files(frame, env):
    from thechatplace.providers.codex_requests import CodexRequest, FILES
    from thechatplace.ui.dialogs import CodexPermissionDialog
    request = CodexRequest(2, FILES, "probe", "turn", "files")
    detail = "Update: app.py\n@@ -1 +1 @@\n-print('old')\n+print('new')"
    return lambda: frame._modal(CodexPermissionDialog(frame, "Codex preview", request, detail))


def d_codex_question(frame, env):
    from types import SimpleNamespace
    from thechatplace.ui.dialogs import QuestionDialog
    request = SimpleNamespace(questions=lambda: [
        {"id": "choice", "header": "Checks", "question": "Which checks should run?",
         "options": [{"label": "Unit tests"}, {"label": "Smoke test"}]},
        {"id": "secret", "header": "Secret", "question": "Enter the test secret.", "isSecret": True}])
    return lambda: frame._modal(QuestionDialog(frame, "Codex preview", request, provider="Codex"))


def d_plan(frame, env):
    _waiting(frame, _request("ExitPlanMode", {"plan": (
        "# Plan\n\n1. Flush and close the progress file before signalling.\n"
        "2. Wait on the signal in the test.\n3. Run the suite ten times.\n")}, "p1"))
    return frame.on_answer


def d_manage_groups(frame, env):
    frame.groups.create("Releases")
    frame.groups.create("Website")
    for session in frame._snapshot.sessions[:2]:
        frame.groups.add("Releases", session.key)
    return frame.on_manage_groups


def d_filter_sessions(frame, env):
    """View, Show Sessions, Filter Sessions (#548), with two groups and a
    filter that narrows two categories, so cleared rows show beside ticked
    ones."""
    from thechatplace import session_filter as sf
    frame.groups.create("Releases")
    frame.groups.create("Website")
    frame._set_filter(sf.DEFAULT.with_cleared(sf.AI, {"copilot"}).with_cleared(
        sf.STATUS, {"idle"}))
    return frame.on_filter_sessions


def d_command_picker(frame, env):
    import fake_env
    from thechatplace.ui.main_frame import _folder_key
    _open(frame, "Visual probe")
    key = _folder_key(frame._open.cwd)
    if key not in frame._commands:
        frame._fetch_commands(frame._open.cwd)
        fake_env.pump(lambda: key in frame._commands, timeout=10)
    return frame.on_insert_command


def d_bug_report(frame, env):
    return frame.on_report_bug


def d_code_blocks(frame, env):
    _open(frame, "Fix the flaky upload test")
    _select_message(frame, "What changed")
    return frame.on_code_blocks


def d_links(frame, env):
    _open(frame, "Fix the flaky upload test")
    return frame.on_links


def d_local_file_links(frame, env, category='links'):
    """Real temporary files exercise every local-file policy state (#253)."""
    from thechatplace import lists
    from thechatplace.transcript import ASSISTANT, ChatMessage
    from thechatplace.ui.dialogs import ListsDialog
    folder = env['tmp'] / 'Local files'
    folder.mkdir(exist_ok=True)
    safe = folder / 'notes.txt'
    script = folder / 'script.ps1'
    safe.write_text('A local document.', encoding='utf-8')
    script.touch()
    message = ChatMessage(ASSISTANT, f'`{safe}`\n\n`{script}`\n\n'
                          f'`{folder}`\n\n`{folder / "missing.txt"}`\n\n```text\n{safe}\n```')

    def build(tab, scope):
        return lists.build(tab, scope, [message], message, [], [], str, cwd=str(folder))

    def show():
        dialog = ListsDialog(frame, 'Local files', build, frame._copy_text, frame._feedback,
                             category=category)
        try:
            return dialog.ShowModal()
        finally:
            dialog.Destroy()
    return show


def d_local_file_code(frame, env):
    return d_local_file_links(frame, env, category='code')


def d_local_file_reading(frame, env):
    from thechatplace.transcript import ASSISTANT, ChatMessage
    _open(frame, 'Fix the flaky upload test')
    path = env['tmp'] / 'notes.txt'
    path.write_text('A local document.', encoding='utf-8')
    message = ChatMessage(ASSISTANT, f'# Local files\n\nRead `{path}` or '
                          f'[the same file](<{path.as_uri()}>).\n\n'
                          f'`{env["tmp"] / "missing.txt"}` was not found.')
    frame.speech.formatted_messages = True
    return lambda: frame._read_whole_message(message)


def d_find_all(frame, env):
    """Find in All Sessions' results, for a word the made-up sessions use."""
    from thechatplace.search import Target, search_sessions
    targets = [Target(info.key, info.title, info.transcript_path)
               for info in (frame._current_info(key) for key in frame._list_keys) if info]
    results = search_sessions(targets, "the")
    return lambda: frame._open_find_results(results)


def d_favorite_messages(frame, env):
    """Tools, Favorite Messages (#312): a long message, a list of commands to
    copy from, and one whose chat has been deleted."""
    import dataclasses
    from thechatplace.favorites import message_favorite
    from thechatplace.transcript import ASSISTANT, ChatMessage
    _open(frame, "Visual probe")
    stamp = "2026-10-06T07:00:00Z"
    commands = ChatMessage(
        ASSISTANT, "The commands you use most:\n\n```bash\ngit status\ngit log -1\n```\n\nAnd to "
        "clean up:\n\n```powershell\nRemove-Item build -Recurse\n```", stamp, "commands")
    for message in (commands, frame._chat_messages[-1]):
        frame.favorites.add(message_favorite(frame._open, frame._chat_messages, message))
    frame.favorites.add(dataclasses.replace(
        message_favorite(frame._open, [commands], commands), id="gone", chat_key="own:gone",
        native_id="gone", title="Release checklist", chat_deleted=True))
    return frame.on_favorite_messages


def d_favorite_messages_empty(frame, env):
    return frame.on_favorite_messages


def d_changes(frame, env):
    _open(frame, "Visual probe")
    return frame.on_changes


def d_lists_codex_files(frame, env):
    s_main_codex(frame, env, file_changes=True)
    return frame.on_changes


def d_lists_codex_deleted_file(frame, env):
    opener = d_lists_codex_files(frame, env)
    show = frame._show_lists

    def deleted_selected(dialog):
        page = dialog.current()
        page.list.SetSelection(2)
        page.show_selected()
        return show(dialog)

    frame._show_lists = deleted_selected
    return opener


def d_lists_commands(frame, env):
    """Tools, Lists on Commands (#279)."""
    from thechatplace import lists
    # The session that ran a command, so the picture shows a row and its
    # details rather than the empty "No commands" line.
    _open(frame, "Fix the flaky upload test")
    return lambda: frame.on_lists(lists.COMMANDS, lists.SCOPE_CHAT)


def d_lists_decisions(frame, env):
    """Tools, Lists on Decisions (#279): one answered question and one not."""
    from thechatplace import lists
    from thechatplace.transcript import ANSWER, QUESTION, ChatMessage
    _open(frame, "Fix the flaky upload test")
    turn = frame._chat_messages[-1].turn if frame._chat_messages else 0
    # Keys end in the tool call, as the transcript's do (lists._tool_id).
    frame._chat_messages += [
        ChatMessage(QUESTION, "Which branch should the release use?\nOptions: release/0.2; main.",
                    key="probe-q1:toolu_q1", turn=turn),
        ChatMessage(ANSWER, "Which branch should the release use? — release/0.2",
                    key="probe-a1:toolu_q1", turn=turn),
        ChatMessage(QUESTION, "Run the slow tests too?", key="probe-q2:toolu_q2", turn=turn)]
    frame._rebuild_chat_list(focus_newest=True)
    return lambda: frame.on_lists(lists.DECISIONS, lists.SCOPE_CHAT)


def d_lists_tasks(frame, env):
    """Tools, Tasks (#231): Claude's task list, one step of each state."""
    from thechatplace import lists
    from thechatplace.tasklist import TaskStep
    _open(frame, "Fix the flaky upload test")
    frame._chat_tasks = [
        TaskStep("1", "Find why the upload test fails", status="completed", turn=1),
        TaskStep("2", "Make the retry wait for the server", status="in_progress",
                   active_form="Making the retry wait for the server",
                   description="Wait for the server's ready line before retrying.", turn=1),
        TaskStep("3", "Run the whole test suite", turn=1)]
    return lambda: frame.on_lists(lists.TASKS, lists.SCOPE_CHAT)



def _write_probe_subagents(parent, repo):
    """Two subagents in "Fix the flaky upload test" (#468): a code-reviewer
    that finished, having changed a file, and an Explore still at work (the
    session needs you, so it counts as working). The Explore began just now,
    so its row says "under a minute so far" in every picture."""
    import json
    from datetime import datetime, timedelta, timezone
    from records import (assistant_block, lines, sidechain, text_block, tool_result,
                         tool_use_block, user_text)
    from thechatplace import platform_paths
    folder = platform_paths.subagents_dir(parent)
    folder.mkdir(parents=True, exist_ok=True)
    target = os.path.join(repo, "tests", "test_upload.py")
    reviewer = [
        user_text("Review the retry change in the uploader against main. Report anything that "
                  "could make the upload test fail.", timestamp="2026-10-06T12:00:00.000Z"),
        assistant_block(tool_use_block("Bash", {"command": "git diff main -- uploader.py"}, "pb1"),
                        "ps1", timestamp="2026-10-06T12:00:20.000Z"),
        tool_result("pb1", "diff output", timestamp="2026-10-06T12:00:21.000Z"),
        assistant_block(tool_use_block("Edit", {"file_path": target, "old_string": "retries=1",
                                                "new_string": "retries=3\ntimeout=10"}, "pe1"),
                        "ps2", timestamp="2026-10-06T12:02:00.000Z"),
        tool_result("pe1", "Updated.", toolUseResult={"filePath": target},
                    timestamp="2026-10-06T12:02:01.000Z"),
        assistant_block(text_block("The retry waits too little: the server can take ten seconds "
                                   "to be ready. I raised the test's retries to three."),
                        "ps3", timestamp="2026-10-06T12:04:00.000Z")]
    reviewer[-1]["message"]["stop_reason"] = "end_turn"  # its reply ended its work
    now = datetime.now(timezone.utc)
    stamp = lambda moment: moment.strftime("%Y-%m-%dT%H:%M:%S.000Z")  # noqa: E731
    explorer = [
        user_text("Find every place the uploader signals it's done.", timestamp=stamp(now)),
        assistant_block(tool_use_block("Grep", {"pattern": "done.set"}, "pg1"), "px1",
                        timestamp=stamp(now + timedelta(seconds=5)))]
    for agent_id, records, agent_type, description in (
            ("a1probe", reviewer, "code-reviewer", "Review the retry change"),
            ("a2probe", explorer, "Explore", "Find where uploads signal done")):
        (folder / f"agent-{agent_id}.jsonl").write_text(
            "\n".join(lines(*[sidechain(r, agent_id) for r in records])) + "\n", encoding="utf-8")
        (folder / f"agent-{agent_id}.meta.json").write_text(json.dumps(
            {"agentType": agent_type, "description": description, "spawnDepth": 1}),
            encoding="utf-8")


def _probe_subagents(frame, env):
    """"Fix the flaky upload test" loaded, with its subagents read."""
    _open(frame, "Fix the flaky upload test")
    import fake_env
    if not fake_env.pump(lambda: len(frame._chat_subagents) == 2, timeout=10):
        raise RuntimeError("the made-up subagents didn't load")


def d_lists_subagents(frame, env):
    """Tools, Subagents (#468): one finished, one at work."""
    from thechatplace import lists
    _probe_subagents(frame, env)
    return lambda: frame.on_lists(lists.SUBAGENTS, lists.SCOPE_CHAT)


def d_subagent_chat(frame, env):
    """A subagent's conversation (#468), read like a chat."""
    _probe_subagents(frame, env)
    sub = next(s for s in frame._chat_subagents if s.agent_type == "code-reviewer")
    return lambda: frame._open_subagent(sub)


def _codex_plan_preview(frame, env):
    from dataclasses import replace
    from thechatplace.tasklist import TaskStep
    s_main_codex_owned(frame, env)
    state = replace(frame._codex_states[frame._open.key], plan_received=True, tasks=(
        TaskStep('first', 'Find why the upload test fails', status='completed'),
        TaskStep('second', 'Make the retry wait for the server', status='in_progress'),
        TaskStep('third', 'Run the whole test suite')))
    frame._on_codex_update(state)


def d_lists_codex_tasks(frame, env):
    from thechatplace import lists
    _codex_plan_preview(frame, env)
    return lambda: frame.on_lists(lists.TASKS, lists.SCOPE_CHAT)


def d_lists_codex_no_tasks(frame, env):
    from thechatplace import lists
    s_main_codex(frame, env)
    return lambda: frame.on_lists(lists.TASKS, lists.SCOPE_CHAT)


def d_lists_codex_owned_no_tasks(frame, env):
    from thechatplace import lists
    s_main_codex_owned(frame, env)
    return lambda: frame.on_lists(lists.TASKS, lists.SCOPE_CHAT)


def d_lists_codex_approvals(frame, env):
    """Lists, Auto Approvals (#564, #596): automatic review's decisions and
    one you allowed for the chat."""
    import dataclasses
    from thechatplace import lists
    from thechatplace.providers.codex_events import decode_event
    s_main_codex_owned(frame, env)
    notices = []
    for number, (status, command, reason) in enumerate([
            ('approved', 'git status --short', 'Reads the working tree only.'),
            ('approved', 'python -m pytest -q tests/test_lists.py', 'Runs the project tests in the workspace.'),
            ('denied', 'curl https://example.com/install.sh', 'Downloads and runs a script from the network.'),
            ('approved', 'rg -n "def build" thechatplace', 'Searches files in the workspace.')]):
        event = decode_event('item/autoApprovalReview/completed', {
            'threadId': 'probe', 'turnId': 'turn', 'reviewId': str(number),
            'action': {'type': 'command', 'command': command},
            'review': {'status': status, 'rationale': reason}})
        notices.append(('turn', event.item_id, event.text))
    notices.append(('turn', 7, 'Allowed git diff, as you said for this chat.'))
    from thechatplace.providers.codex_runtime import CodexChatState
    info = frame._open
    state = frame._codex_states.get(info.key) or CodexChatState(info.cli_session_id, "idle", "turn", "completed")
    frame._codex_states[info.key] = dataclasses.replace(state, permission_notices=tuple(notices))
    frame.sessions.owned_action = lambda action, record, *a: ()
    return lambda: frame.on_lists(lists.APPROVALS, lists.SCOPE_CHAT)


def d_properties_codex_tasks(frame, env):
    _codex_plan_preview(frame, env)
    frame.session_list.SetFocus()
    modal = frame._modal
    def show_progress(dialog):
        for index in range(dialog.list.GetCount()):
            if dialog.list.GetString(index).startswith('Tasks:'):
                dialog.list.SetSelection(index)
                dialog.list.SetFirstItem(max(0, index - 10))
                break
        return modal(dialog)
    frame._modal = show_progress
    return frame.on_properties


def d_usage(frame, env):
    _open(frame, "Visual probe")
    return frame.on_usage


def _usage_spending_data(env):
    """Made-up figures for every built-in provider: a Claude report from two
    hours ago, Claude API spending with a starting balance, a Codex report
    read six hours ago (longer than its five-hour window, so its row is the
    stale "when read" wording, #976), and a Copilot report from its last read."""
    import datetime
    from thechatplace import spend_ledger
    from thechatplace.providers import usage_figures, usage_sources
    now = time.time()
    # Fixed reset times, far enough ahead to be named by date, and ages
    # relative to now, so every picture says the same.
    resets = time.mktime((2030, 3, 1, 9, 0, 0, 0, 0, -1))
    usage_sources.save_claude_report({"status": "allowed", "unifiedWindows": {
        "five_hour": {"utilization": 0.12, "resetsAt": resets},
        "seven_day": {"utilization": 0.85, "resetsAt": resets + 86400}}}, now=now - 7200)
    ledger = spend_ledger.default_ledger("claude")
    done = ledger.reserve("own-1")
    ledger.settle(done, 31.40)
    ledger.close(done, complete=True)
    usage_figures.set_starting_balance("claude-api", usage_figures.Balance(
        50.0, datetime.date(2026, 12, 1)))
    usage_figures.save_report("codex", {"rateLimitsByLimitId": {"codex": {
        "limitName": "Codex", "primary": {"usedPercent": 40, "windowDurationMins": 300,
                                          "resetsAt": int(resets)}}}}, now - 6 * 3600)
    usage_figures.save_report("copilot", {"premium_interactions": {
        "usedRequests": 186, "entitlementRequests": 300}}, now - 3 * 3600)


def d_usage_spending(frame, env):
    """Tools, Usage and Spending (Ctrl+Shift+4) with every built-in
    provider's figures, read synchronously so the picture has them."""
    from thechatplace.providers import usage_figures
    from thechatplace.ui.usage_spending_dialog import UsageSpendingDialog
    from thechatplace.providers.usage_sources import plan_checks
    from types import SimpleNamespace
    checks = SimpleNamespace(plan_check=lambda provider: lambda: "Codex usage report updated.")
    _usage_spending_data(env)
    groups = usage_figures.gather()

    def show():
        dialog = UsageSpendingDialog(frame, frame._copy_usage_spending, frame._feedback,
                                     gather=lambda: groups, plan_checks=plan_checks(checks))
        dialog._loaded(dialog._request, groups)
        return frame._modal(dialog)
    return show


def d_starting_balance(frame, env):
    """Set Starting Balance, on the Claude API's saved balance."""
    from thechatplace.providers import usage_figures
    from thechatplace.ui.usage_spending_dialog import StartingBalanceDialog
    _usage_spending_data(env)
    return lambda: frame._modal(StartingBalanceDialog(frame, usage_figures.balance_sources()))


def d_usage_breakdown(frame, env):
    """Usage and Context with what fills the context (#468), as Claude Code
    answered get_context_usage at the end of the latest turn."""
    _open(frame, "Visual probe")
    session_id = frame._open.cli_session_id
    frame._context_usage = {**frame._context_usage, session_id: {"categories": [
        {"name": "System prompt", "tokens": 3183, "kind": "used"},
        {"name": "System tools", "tokens": 8019, "kind": "used"},
        {"name": "MCP tools (deferred)", "tokens": 30577, "isDeferred": True, "kind": "deferred"},
        {"name": "Memory files", "tokens": 1279, "kind": "used"},
        {"name": "Skills", "tokens": 9056, "kind": "used"},
        {"name": "Messages", "tokens": 14431, "kind": "used"},
        {"name": "Autocompact buffer", "tokens": 33000, "kind": "buffer"},
        {"name": "Free space", "tokens": 927833, "kind": "free"}]}}
    return frame.on_usage


def d_stop_background_task(frame, env):
    """Chat, Stop Background Task (#468): the running background work of a
    turn, as main_frame builds the list, the longer description first."""
    from thechatplace import live_turn
    from thechatplace.ui.dialogs import single_choice_dialog
    entries = [{"description": "Run the synthetic probe project's full Windows build and tests",
                "since": 0.0},
               {"description": "Watch CI", "since": 125.0}]
    dialog = single_choice_dialog(frame, "Background work in Visual probe. Stop which?",
                                  "Stop Background Task",
                                  [live_turn.background_choice(e, 190.0) for e in entries])
    return lambda: frame._modal(dialog)


def d_usage_codex(frame, env):
    from thechatplace.ui.dialogs import UsageDialog
    from thechatplace.providers.codex_usage import usage_lines
    from thechatplace.providers.codex_tokens import CodexTokenUsage, context_lines
    lines = context_lines(CodexTokenUsage(70000, 5000, 75000, 250000, 100000)) + usage_lines({
        'rateLimits': {'primary': {'usedPercent': 25, 'windowDurationMins': 300},
                       'secondary': {'usedPercent': 40, 'windowDurationMins': 10080}}})
    return lambda: frame._modal(UsageDialog(frame, lines, frame._copy_usage))


def d_usage_copilot(frame, env):
    from thechatplace.ui.dialogs import UsageDialog
    from thechatplace.providers.copilot_usage import usage_lines
    lines = ["Context 50% full: 64,000 of 128,000 tokens.",
             "Premium requests used in this chat: 3."] + usage_lines({
        'chat': {'usedRequests': 3, 'entitlementRequests': 200, 'remainingPercentage': 98.5},
        'premium_interactions': {'usedRequests': 350, 'entitlementRequests': 300,
                                 'remainingPercentage': 0, 'overage': 50},
        'completions': {'entitlementRequests': -1, 'isUnlimitedEntitlement': True}})
    return lambda: frame._modal(UsageDialog(frame, lines, frame._copy_usage))


def d_properties(frame, env):
    """Highlighted in the session list, not loaded: then the session's
    properties are shown wherever focus is, never a message's."""
    _select(frame, "Visual probe")
    frame.session_list.SetFocus()
    return frame.on_properties


def d_properties_codex(frame, env):
    s_main_codex(frame, env)
    frame.session_list.SetFocus()
    return frame.on_properties


def d_about_you(frame, env):
    home = env["tmp"] / "claude"
    (home / "skills" / "release").mkdir(parents=True, exist_ok=True)
    (home / "CLAUDE.md").write_text("# How I like to work\n\nTest everything.\n", encoding="utf-8")
    (home / "skills" / "release" / "SKILL.md").write_text(
        "---\nname: release\ndescription: Make a release\n---\nSteps.\n", encoding="utf-8")
    return frame.on_about_you


def d_about_you_codex(frame, env):
    from thechatplace import about_you
    from thechatplace.ui.dialogs import AboutYouDialog
    home = env["tmp"] / "codex"
    (home / "skills/review").mkdir(parents=True, exist_ok=True)
    (home / "AGENTS.md").write_text("# How I like to work\n\nTest everything.\n", encoding="utf-8")
    (home / "skills/review/SKILL.md").write_text(
        "---\nname: review\ndescription: Review code changes\n---\nSteps.\n", encoding="utf-8")
    def load(provider, done):
        done(about_you.collect_codex(home=home, user_home=str(env["tmp"]))
               if provider == "codex" else about_you.collect(
                   home=env["tmp"] / "claude", user_home=str(env["tmp"])))
    def show():
        dialog = AboutYouDialog(frame, [], lambda done: load("codex", done),
                                lambda path: None, lambda path: None, lambda path: None,
                                provider_load=load)
        dialog.provider.SetSelection(1)
        dialog._change_provider(None)
        frame._modal(dialog)
    return show


def d_session_columns(frame, env):
    return frame.on_session_columns


def d_message_columns(frame, env):
    """View, Message List Columns, with no chat open: its preview is a
    made-up reply with a cost."""
    return frame.on_message_columns


def d_prompts(frame, env):
    frame.prompts.add("Review", "Review this change for bugs, then for accessibility.")
    frame.prompts.add("Release notes", "Draft release notes for what changed since the last tag.")
    return frame.on_prompts


def d_keyboard_shortcuts(frame, env):
    """Tools, Customize Keyboard Shortcuts (#635), with Sounds given a key
    (so a row reads "changed") and Prompts' taken away."""
    frame.keymap.set("sounds", "Ctrl+J")
    frame.keymap.set("prompts", "")
    frame.apply_keys()
    return frame.on_customize_keys


def d_key_capture(frame, env):
    """Change Key for Sounds (#635) after pressing a key Prompts has, so
    the status line is at its longest."""
    from thechatplace.ui.keys_dialog import KeyCaptureDialog

    def show():
        dialog = KeyCaptureDialog(frame, frame.keymap, "sounds", lambda text: None)
        dialog.capture("Ctrl+Shift+P")
        return frame._modal(dialog)
    return show


def d_key_capture_refused(frame, env):
    """Change Key after Ctrl+Alt+Q (#640): on Windows the AltGr reason, the
    longest, which must wrap inside the dialog, not be cut off."""
    from thechatplace.ui.keys_dialog import KeyCaptureDialog

    def show():
        dialog = KeyCaptureDialog(frame, frame.keymap, "sounds", lambda text: None)
        dialog.capture("Ctrl+Alt+Q")
        return frame._modal(dialog)
    return show


def d_backup_schedule(frame, env):
    """File, Backup, Backup Schedule (#437), turned on, with a last backup and a
    failure to report, so the read-only box has its longest text."""
    from thechatplace import backup
    from thechatplace.ui.dialogs import BackupScheduleDialog
    schedule = backup.Schedule("daily", str(env["tmp"]), 5, encrypt=True)
    status = ("Last backup: 30 October 2026 at 19:43, 212.4 MB, in E:\\Backups. The last "
              "scheduled backup failed on 31 October at 09:00: E:\\Backups isn't a folder "
              "that exists.")
    return lambda: frame._modal(BackupScheduleDialog(frame, schedule, status,
                                                     has_passphrase=True))


def d_api_keys(frame, env):
    """Tools, API Keys (#658) as it first opens: no key, the default limits
    and nothing spent. The key store is fake_env's, in memory."""
    from thechatplace import spend_ledger
    from thechatplace.ui.api_keys_dialog import ApiKeysDialog
    ledger = spend_ledger.SpendLedger(env["tmp"] / "appdata")
    return lambda: frame._modal(ApiKeysDialog(frame, ledger=ledger))


def d_api_keys_with_key(frame, env):
    """API Keys with a made-up key kept (so the button reads Replace Key and
    Test Key and Remove Key are on), some spending, a message still running
    (held), and a test's answer in the result box."""
    from thechatplace import billing, spend_ledger
    from thechatplace.ui.api_keys_dialog import ApiKeysDialog
    billing.save_api_key("sk-ant-probe-" + "0" * 28 + "7Q2x",
                         now=time.mktime((2026, 11, 16, 12, 0, 0, 0, 0, -1)))
    ledger = spend_ledger.SpendLedger(env["tmp"] / "appdata")
    done = ledger.reserve("own-1")
    ledger.settle(done, 12.34)
    ledger.close(done, complete=True)
    ledger.reserve("own-1")

    def show():
        dialog = ApiKeysDialog(frame, ledger=ledger)
        dialog.result.SetValue("Your key works. That test cost less than a cent.")
        return frame._modal(dialog)
    return show


def _openai_keys(frame, env, state):
    from thechatplace import openai_billing, spend_ledger
    from thechatplace.ui.api_keys_dialog import ApiKeysDialog
    ledger = spend_ledger.SpendLedger(env['tmp'] / 'openai-probe')
    if state != 'empty':
        openai_billing.save_api_key('sk-proj-probe-' + '0' * 30)
        held = ledger.reserve('codex-api:probe')
        if state == 'held':
            ledger.record_openai_tokens(held, 'future-model',
                dict(inputTokens=12000, cachedInputTokens=4000, cacheWriteInputTokens=1000,
                     outputTokens=400, reasoningOutputTokens=100), unpriced=True)
        ledger.close(held, complete=False)
    class Test:
        def __init__(self, *args, **kwargs):
            pass
        def start(self):
            pass
        def cancel(self):
            pass
    dialog = ApiKeysDialog(frame, openai_ledger=ledger, openai_runner_factory=Test)
    dialog.provider_choice.SetSelection(1)
    dialog.on_provider()
    if state == 'testing':
        dialog.on_test()
    elif state == 'updating':
        dialog._key_change_pending = True
        dialog._sync()
        dialog.result.SetValue('Updating the OpenAI key. Please wait...')
    elif state == 'failed':
        dialog.result.SetValue('OpenAI refused your key. Replace it and test again. No charge was made for the refused request.')
    elif state == 'held':
        dialog.result.SetValue('Your key works. That test was estimated at less than a cent.')
    return lambda: frame._modal(dialog)


def d_openai_keys_empty(frame, env):
    return _openai_keys(frame, env, 'empty')


def d_openai_keys_held(frame, env):
    return _openai_keys(frame, env, 'held')


def d_openai_keys_testing(frame, env):
    return _openai_keys(frame, env, 'testing')


def d_openai_keys_failed(frame, env):
    return _openai_keys(frame, env, 'failed')


def d_openai_keys_updating(frame, env):
    return _openai_keys(frame, env, 'updating')


def d_openai_properties(frame, env):
    from thechatplace.own_store import OwnSession
    from thechatplace.properties import session_properties
    from thechatplace.ui.dialogs import PropertiesDialog
    record = OwnSession('openai-probe', 'OpenAI budget', env['folders']['Scratch'],
                        provider='codex-api', billing='api', provider_options={'model': 'gpt-5-nano'})
    from thechatplace import openai_billing
    ledger, chat = _openai_probe_ledger(env, 'properties-openai')
    lines = session_properties(record.to_info(), own=record,
        api_cost=openai_billing.chat_cost_words(ledger, chat))
    return lambda: frame._modal(PropertiesDialog(frame, 'Properties of OpenAI budget', lines, frame._copy_properties))


def d_openai_usage(frame, env):
    from thechatplace.ui.dialogs import UsageDialog
    from thechatplace import openai_billing
    ledger, chat = _openai_probe_ledger(env, 'usage-openai')
    lines = openai_billing.usage_lines(ledger, chat)
    return lambda: frame._modal(UsageDialog(frame, lines, frame._copy_usage))


def d_restore_chooser(frame, env):
    """Restore from Backup's chooser (#450): a backup's chats, one skipped."""
    from thechatplace.ui.dialogs import RestoreChooserDialog
    heading = ("Restore 4 chats from SURFACEPRO7, backed up on 31 October 2026 at 09:00? "
               "Claude 3, Codex 1.\n\nThey come back read-only, marked as imported: you can "
               "read, find and export them, not continue them. Nothing is written to Claude's, "
               "Codex's or Copilot's folders. Restoring the same backup again updates them "
               "instead of adding copies.")
    rows = ["Fix the flaky upload test, Claude, Uploader, last active 30 October 2026",
            "Visual probe, Claude, AIChat, last active 29 October 2026",
            "Release notes for 0.3.3, Codex, AIChat, last active 28 October 2026",
            "Plan the Linux port, Claude, AIChat, last active 2 October 2026"]

    def show():
        dialog = RestoreChooserDialog(frame, heading, rows)
        dialog.toggle(2)
        dialog.list.SetSelection(0)
        frame._modal(dialog)
    return show


def d_export_chats(frame, env):
    """File, Export Chats (#461): the session list's chats, two chosen."""
    from thechatplace.ui.dialogs import ExportChatsDialog
    heading = ("5 chats in the session list's current view, newest first. Choose the ones to "
               "export and the format; the folder comes next. Each chat becomes its own file, "
               "and no file is ever replaced.")
    rows = ["Fix the flaky upload test, Claude, Uploader, last active 31 October 2026",
            "Visual probe, Claude, AIChat, last active 30 October 2026",
            "Release notes for 0.3.3, Codex, AIChat, last active 29 October 2026",
            "Try plan mode, GitHub Copilot CLI, AIChat, last active 28 October 2026",
            "Plan the Linux port, Claude, AIChat, last active 2 October 2026"]

    def show():
        dialog = ExportChatsDialog(frame, heading, rows)
        dialog.toggle(0)
        dialog.toggle(2)
        dialog.list.SetSelection(0)
        frame._modal(dialog)
    return show


def d_prompt_edit(frame, env):
    from thechatplace.ui.dialogs import PromptEditDialog
    return lambda: frame._modal(PromptEditDialog(frame, "Edit Prompt", "Review",
                                                 "Review this change for bugs."))


def d_relay(frame, env):
    """Codex's reply, on its way to the Claude chat (#248)."""
    s_main_codex_owned(frame, env)
    frame.chat_list.SetFocus()
    return frame.on_send_reply_to


def d_rewind(frame, env):
    """Retry from Here (#468, #596) on the probe's own first message, with a
    file checkpoint: the conversation and the uploader.py change can go back,
    and it opens on Conversation only."""
    _open(frame, "Visual probe")
    _select_message(frame, "Make the uploader flush")
    frame.chat_list.SetFocus()
    return frame.on_rewind_to_here


def d_rewind_files(frame, env, choice=None):
    """Retry from Here with Conversation and files chosen, an arrow press away
    from how it opens: What Happens has the warning that it can't be undone,
    the words most worth a look (#468). The dialog is made inside
    on_rewind_to_here, so it's chosen as it's made."""
    from thechatplace import rewind
    from thechatplace.ui import rewind_chats
    from thechatplace.ui.dialogs import RewindDialog
    d_rewind(frame, env)
    choice = choice or rewind.BOTH

    def choosing(parent, plan, **options):
        dialog = RewindDialog(parent, plan, **options)
        dialog.what.SetSelection([value for value, _label in rewind.CHOICES].index(choice))
        dialog._describe()
        return dialog

    def opener():
        rewind_chats.RewindDialog = choosing
        try:
            frame.on_rewind_to_here()
        finally:
            rewind_chats.RewindDialog = RewindDialog
    return opener


def d_rewind_files_only(frame, env):
    """Retry from Here with Files only chosen: the button reads Put Files Back
    (#596)."""
    from thechatplace import rewind
    return d_rewind_files(frame, env, rewind.FILES)


def d_rename(frame, env):
    _select(frame, "Visual probe")
    return frame.on_rename


def d_rename_other(frame, env):
    """Another app's session (#1003): what an empty name does, then the label."""
    _select(frame, "Fix the flaky upload test")
    return frame.on_rename


#: name -> (kind, function, what it shows). Order is the order photographed:
#: main-window states first, then dialogs.
SURFACES = {
    "agent-hand-offs-mode": ("dialog", d_agent_hand_offs_mode,
                             "Agent Conversation Hand-offs: how replies go across, and the turn limit"),
    "agent-members-own": ("dialog", d_agent_members_own, "Members from a member's own chat"),
    "agent-model": ("dialog", d_agent_model, "Choose an agent's model"),
    "agent-effort": ("dialog", d_agent_effort, "Choose an agent's effort"),
    "about-models": ("dialog", d_model_details, "New Session, About models, Claude"),
    "about-models-codex": ("dialog", d_model_details_codex, "About models, Codex provider descriptions"),
    "about-models-copilot-empty": ("dialog", d_model_details_copilot_empty, "About models before Copilot has saved choices"),
    "about-models-copilot": ("dialog", d_model_details_copilot, "About models, cached Copilot choices"),
    "about-models-api": ("dialog", d_model_details_api, "About models, dated API prices"),
    'main-openai-unpriced': ('window', s_main_openai_unpriced, 'Status bar with priced spending, unpriced tokens and an allowance'),
    "main-compacted": ("window", s_main_compacted,
                       "Compaction and command output remain visible with tool activity off."),
    "main-start": ("window", s_main_start, "Main window as it opens: session list, no session loaded"),
    "main-topics": ("window", s_main_topics, "A chat with two topics, each under a row of its own"),
    "main-topic-reply": ("window", s_main_topic_reply,
                         "The reply box named for an earlier topic with a long name"),
    "main-own": ("window", s_main_own, "An own session loaded: messages and the reply box"),
    "main-api-chat": ("window", s_main_api_chat,
                      "A chat on API credits loaded: its row, heading and title say so, and "
                      "the status bar shows what's been spent (#658)"),
    "main-agents": ("window", s_main_agents, "An agent conversation loaded: both agents' "
                                             "messages, and a reply waiting to be handed on"),
    "main-own-working": ("window", s_main_own_working,
                         "An own session mid-turn, one more message queued and a draft typed"),
    "main-own-steering": ("window", s_main_own_steering,
                          "An own session mid-turn with a steered message not yet taken in"),
    "main-attachments": ("window", s_main_attachments,
                         "An own session with two files attached to the next message"),
    "main-suggestion": ("window", s_main_suggestion,
                        "An own session whose last reply came with a suggested next message"),
    "main-desktop": ("window", s_main_desktop,
                     "A desktop app session loaded: the read-only panel instead of a reply box"),
    "main-kept": ("window", s_main_kept,
                  "Kept Claude history after its original transcript is removed: read-only"),
    "main-codex": ("window", s_main_codex,
                   "Synthetic Codex history in the shared window: read-only controls and Codex labels"),
    "main-muse": ("window", s_main_muse,
                  "Synthetic Muse Code history in the shared window: read-only controls and Muse Code labels"),
    "main-muse-owned": ("window", s_main_muse_owned,
                        "Owned Muse Code chat at work, with a message queued behind its turn"),
    "main-muse-unavailable": ("window", s_main_muse_unavailable,
                              "Loaded synthetic Muse Code history with a safe history-read failure status"),
    "main-muse-empty": ("window", s_main_muse_empty,
                        "Empty Muse Code filter with persistent guidance to start a Muse conversation and refresh"),
    "main-codex-owned": ("window", s_main_codex_owned,
                         "Owned Codex chat with send/stop controls, queued text and a draft"),
    "main-codex-interrupted": ("window", s_main_codex_interrupted,
                               "Interrupted Codex chat with a safe reason and explicit Stop recovery"),
    "main-codex-request-declined": ("window", s_main_codex_request_declined,
                                    "Working Codex chat after an unsupported request was safely declined"),
    "main-codex-context": ("window", s_main_codex_context,
                           "Owned Codex chat with reported live context and a queued warning"),
    "main-codex-filter": ("window", s_main_codex_filter,
                          "Synthetic Codex-only list with explicit Provider column"),
    "main-codex-last-message": ("window", s_main_codex_last_message,
                                "Synthetic Codex last-message column populated through the adapter"),
    "main-codex-unavailable": ("window", s_main_codex_unavailable,
                               "Cached synthetic Codex history with a redacted discovery outage notice"),
    "main-copilot": ("window", s_main_copilot,
                     "Synthetic Copilot CLI history in the shared window: read-only controls"),
    "main-copilot-owned": ("window", s_main_copilot_owned,
                           "A Copilot chat started here: reply box, queued message and context"),
    "main-copilot-auto": ("window", s_main_copilot_auto,
                          "A Copilot chat in Auto, with a program still running"),
    "main-copilot-copy": ("window", s_main_copilot_copy,
                          "A Copilot Continue Here copy: the carried history as one row"),
    "main-copilot-filter": ("window", s_main_copilot_filter,
                            "Synthetic Copilot-only list with explicit Provider column"),
    "main-activity": ("window", s_main_activity, "Show tool activity turned on"),
    "main-last-message": ("window", s_main_last_message,
                          "The session list with the Last message column (#146)"),
    "main-express": ("window", s_main_express,
                     "Express (#737): its row first, and each chat's latest reply"),
    "main-status-bar": ("window", s_main_status_bar,
                        "The status bar with every button showing: context, needs you, update"),
    "main-narrow": ("window", s_main_narrow, "An own session in a 640 by 480 window"),
    "shortcuts-page": ("dialog", d_shortcuts_page, "Help, Keyboard Shortcuts (formatted page)"),
    "shortcuts-plain": ("dialog", d_shortcuts_plain, "Keyboard Shortcuts as plain text"),
    "muse-login": ("dialog", d_muse_login, "Muse Code device-code sign-in"),
    "user-guide": ("dialog", d_user_guide, "Help, User Guide (formatted page)"),
    "message-formatted": ("dialog", d_message_formatted,
                          "A message read as a formatted page: heading, list, code, table, link"),
    "whole-chat": ("dialog", d_whole_chat, "A whole chat as one page, on the selected message"),
    "message-plain": ("dialog", d_message_plain, "The same message as plain text"),
    "settings": ("dialog", d_settings, "Settings, Speech tab"),
    "settings-reading": ("dialog", d_settings_reading, "Settings, Reading tab"),
    "settings-chats": ("dialog", d_settings_chats,
                       "Settings, Chats tab, with no Codex installation"),
    "settings-claude": ("dialog", d_settings_claude, "Settings, Claude tab"),
    "settings-api-credits": ("dialog", d_settings_api_credits, "Settings, API Credits tab"),
    "settings-updates": ("dialog", d_settings_updates, "Settings, Updates tab"),
    "settings-codex-missing": ("dialog", d_settings_codex_missing, "Settings, installing Codex"),
    "settings-codex": ("dialog", d_settings_codex,
                       "Settings, Codex tab, with Codex automatically included"),
    "sounds": ("dialog", d_sounds, "Tools, Sounds"),
    "sounds-own-scheme": ("dialog", d_sounds_own_scheme, "Tools, Sounds on a scheme of your own"),
    "sound-gallery": ("dialog", d_sound_gallery, "Tools, Sounds, Browse Gallery: two schemes, one added"),
    "sound-tutorial": ("dialog", d_sound_tutorial, "Help, Sound Tutorial"),
    "sound-tutorial-from-sounds": ("dialog", d_sound_tutorial_from_sounds,
                                   "Tools, Sounds, Sound Tutorial: the scheme Sounds shows"),
    "settings-copilot": ("dialog", d_settings_copilot,
                         "Settings, Chats tab, once Copilot CLI has a session: its check box shows"),
    "settings-muse": ("dialog", d_settings_muse,
                      "Settings, Chats tab, with Muse Code installed and its preview on (Windows): "
                      "its preview and Git check boxes"),
    "settings-speech-problem": ("dialog", d_settings_speech_problem,
                                "Settings after an announcement wasn't spoken: the reason box"),
    "new-session": ("dialog", d_new_session, "File, New Session"),
    "new-session-api-credits": ("dialog", d_new_session_api_credits,
                                "New Session once a Claude API key is added, with Charge to "
                                "on API credits and Fable chosen (#658)"),
    "new-session-fable-plan": ("dialog", d_new_session_fable_plan,
                               "New Session on a Max plan, with Fable chosen and its note "
                               "(#722)"),
    "new-session-claude-versions": ("dialog", d_new_session_claude_versions,
                                    "New Session with Claude Code's model list read: versions, "
                                    "a pinned Haiku 4.5 and its Effort (#843)"),
    "new-session-codex-remembered": ("dialog", d_new_session_codex_remembered,
                                     "New Session with remembered Codex model and effort while the list loads"),
    'new-session-openai': ('dialog', d_new_session_openai, 'Codex New Session charged to OpenAI API credits'),
    'new-session-unpriced': ('dialog', d_new_session_unpriced, 'New Session offers a model with price unknown'),
    'openai-unpriced-confirm': ('dialog', d_openai_unpriced, 'Mandatory price-unknown warning, Cancel default'),
    "express-continue": ("dialog", d_express_continue,
                         "Express's R on a chat that can't be replied to: Continue Here or Cancel"),
    "yes-no": ("dialog", d_yes_no, "A Yes or No question: Delete Session Permanently, No default"),
    "usage-credits": ("dialog", d_usage_credits,
                      "Use usage credits? when a Fable turn would be charged to usage credits, "
                      "Cancel default (#722)"),
    "new-session-worktree": ("dialog", d_new_session_worktree,
                             "New Session making a new worktree, with Start from on"),
    "new-session-branch-in-use": ("dialog", d_new_session_branch_in_use,
                                  "New Session with a branch that's in use in another worktree"),
    "codex-new": ("dialog", d_codex_new, "New Session with Codex selected as Provider"),
    "codex-auto-review": ("dialog", d_codex_auto_review, "New Codex chat with automatic approval review selected"),
    "codex-review-history": ("dialog", d_codex_review_history, "Automatic reviewer, boundaries and recent decisions"),
    "copilot-new": ("dialog", d_copilot_new, "New Session with Copilot selected as Provider"),
    "muse-new": ("dialog", d_muse_new, "New Session with Muse Code selected as Provider"),
    "muse-approval": ("dialog", d_muse_approval, "Muse Code asks permission to run a command"),
    "muse-question": ("dialog", d_muse_question, "Answer a Muse Code question with a choice or typed text"),
    "chat-permissions-muse": ("dialog", d_chat_permissions_muse,
                              "Chat Permissions: an owned Muse Code chat keeps no rules"),
    "copilot-continue": ("dialog", d_copilot_continue,
                         "Continue Here from a Copilot CLI chat that may still be working"),
    "muse-continue": ("dialog", d_muse_continue,
                      "Continue Here from a Muse Code chat that may still be working"),
    "new-session-copilot": ("dialog", d_new_session_copilot,
                            "New Session for Copilot, choosing from the models it offered"),
    "copilot-permission": ("dialog", d_copilot_permission, "Copilot asks to run a command, once"),
    "copilot-permission-keep": ("dialog", d_copilot_permission_keep,
                                "Copilot asks to run a command it can keep for the chat"),
    "copilot-files": ("dialog", d_copilot_files, "Copilot asks to create a file, with its diff"),
    "codex-change-mode": ("dialog", d_codex_mode, "Change permissions for an owned Codex chat"),
    "codex-change-mode-plan": ("dialog", d_codex_mode_plan,
                               "Change Permission Mode for an owned Codex chat in Plan mode"),
    "copilot-change-mode": ("dialog", d_copilot_change_mode,
                            "Change Permission Mode for an owned Copilot chat in plan mode"),
    "properties-codex-owned": ("dialog", d_codex_owned_properties, "Verified owned Codex model and filesystem scope"),
    "codex-models": ("dialog", d_codex_models, "New Codex chat with advertised model and effort choices"),
    "codex-continue": ("dialog", d_codex_continue, "Continue a possibly active Codex chat with explicit runtime policy"),
    "github-repos": ("dialog", d_github_repos, "New Session, From GitHub: your repositories"),
    "continue-here": ("dialog", d_continue_here, "Continue Here (a desktop session)"),
    "update-installed": ("dialog", d_update_installed, "After an update is installed"),
    "permission": ("dialog", d_permission, "Claude asks permission to run a command"),
    "codex-permission": ("dialog", d_codex_permission, "Codex asks for one-time command permission"),
    "codex-permission-kept": ("dialog", d_codex_permission_kept, "Remember a Codex command for this TCP chat"),
    "chat-permissions-codex-kept": ("dialog", d_chat_permissions_codex_kept, "Review and remove TCP-kept Codex approvals"),
    "chat-permissions-copilot-moved": ("dialog", d_chat_permissions_copilot_moved,
                                       "Chat Permissions: commands ask until Restart Copilot"),
    "chat-permissions-copilot": ("dialog", d_chat_permissions_copilot,
                                 "Chat Permissions: a Copilot chat in Auto, with commands kept"),
    "chat-permissions": ("dialog", d_chat_permissions, "Chat, Chat Settings, Chat Permissions: a Claude chat's kept rules"),
    "codex-chat-options": ("dialog", d_codex_chat_options, "Codex chat instructions and additional folders"),
    "chat-options": ("dialog", d_chat_options,
                     "Chat, Chat Settings, Chat Options: a Claude chat's agent, instructions, style and folders"),
    "ask-aside": ("dialog", d_ask_aside, "Ask Aside: questions about a chat, one answered"),
    "codex-aside": ("dialog", d_codex_aside, "Codex Ask Aside using the shared question history"),
    "codex-tools": ("dialog", d_codex_tools, "Codex MCP selection through explicitly authorised copies"),
    "codex-tools-apps-unavailable": ("dialog", d_codex_tools_apps_unavailable,
                                     "Codex Connected Tools when Codex couldn't list apps"),
    "codex-tools-more-apps": ("dialog", d_codex_tools_more_apps,
                              "Codex Connected Tools with the ChatGPT apps not set up as one row"),
    "codex-tools-read-only": ("dialog", d_codex_tools_read_only,
                              "Codex Connected Tools in a chat started elsewhere"),
    "codex-tools-sign-in": ("dialog", d_codex_tools_sign_in,
                            "Connected Tools' Sign In asks before opening a sign-in page"),
    "codex-tool-approval": ("dialog", d_codex_tool_approval, "Codex tool-call consent with exact arguments and a one-time answer"),
    "main-codex-queue-edited": ("window", s_main_codex_queue_edited, "A queued Codex message returned to its draft without stopping the turn"),
    "codex-tools-empty": ("dialog", d_codex_tools_empty,
                          "Codex Connected Tools with none set up: why, and how to add one"),
    "codex-commands": ("dialog", d_codex_commands, "Codex commands and explicit skills"),
    "codex-collaboration": ("dialog", d_codex_collaboration, "Choose Codex Plan or Default mode"),
    "codex-rewind": ("dialog", d_codex_rewind, "Codex Retry from Here with files left unchanged"),
    "codex-attachments": ("window", s_codex_attachments, "Codex reply with image and document attachments"),
    "chat-permissions-empty": ("dialog", d_chat_permissions_empty,
                               "Chat, Chat Settings, Chat Permissions with nothing kept"),
    "chat-permissions-codex": ("dialog", d_chat_permissions_codex,
                               "Chat, Chat Settings, Chat Permissions: a Codex chat, nothing kept, and Codex's saved rules"),
    "codex-files": ("dialog", d_codex_files, "Codex file changes to review before allowing"),
    "codex-question": ("dialog", d_codex_question, "Codex choices and a masked secret answer"),
    "question": ("dialog", d_question, "Claude asks questions (one choice and several choices)"),
    "connected-tools": ("dialog", d_connected_tools,
                        "Tools, Connected Tools: a Claude chat's MCP servers and connectors"),
    "connected-tools-empty": ("dialog", d_connected_tools_empty,
                              "Tools, Connected Tools in a Claude chat with none: why, and how to add one"),
    "elicitation-form": ("dialog", d_elicitation_form, "A connected tool asks for input: a form"),
    "elicitation-url": ("dialog", d_elicitation_url,
                        "A connected tool asks you to open a web page"),
    "elicitation-cant-show": ("dialog", d_elicitation_cant_show,
                              "A connected tool's form that can only be declined"),
    "question-preview": ("dialog", d_question_preview,
                         "Claude asks about text it wrote just before, with an option's preview"),
    "plan": ("dialog", d_plan, "Claude's plan to approve"),
    "manage-groups": ("dialog", d_manage_groups, "Session, Manage Groups"),
    "filter-sessions": ("dialog", d_filter_sessions, "View, Show Sessions, Filter Sessions"),
    "command-picker": ("dialog", d_command_picker, "Insert Command or Skill"),
    "bug-report": ("dialog", d_bug_report, "Help, Report a Bug"),
    "code-blocks": ("dialog", d_code_blocks, "Tools, Lists: a message's code blocks"),
    "links": ("dialog", d_links, "Tools, Lists: Links"),
    "local-file-links": ("dialog", d_local_file_links,
                         "Links: a document, script, folder and missing file"),
    "local-file-code": ("dialog", d_local_file_code,
                        "Code Blocks: a single file path with file actions"),
    "local-file-reading": ("dialog", d_local_file_reading,
                           "Formatted reading: local document and missing file links"),
    "find-all": ("dialog", d_find_all, "View, Find in All Sessions: the results"),
    "favorite-messages": ("dialog", d_favorite_messages,
                          "Tools, Favorite Messages: messages from two chats, one deleted"),
    "favorite-messages-empty": ("dialog", d_favorite_messages_empty,
                                "Tools, Favorite Messages with none"),
    "changes": ("dialog", d_changes, "Tools, Lists: Changed Files"),
    "lists-codex-files": ("dialog", d_lists_codex_files, "Codex Changed Files: updates, additions, deletions and renames"),
    "lists-codex-deleted-file": ("dialog", d_lists_codex_deleted_file, "Codex Changed Files: a deleted file's old line range"),
    "lists-commands": ("dialog", d_lists_commands, "Tools, Lists: Commands"),
    "lists-decisions": ("dialog", d_lists_decisions, "Tools, Lists: Decisions"),
    "lists-tasks": ("dialog", d_lists_tasks, "Tools, Tasks: Claude's task list"),
    "lists-subagents": ("dialog", d_lists_subagents,
                        "Tools, Subagents: one finished subagent and one at work"),
    "subagent-chat": ("dialog", d_subagent_chat, "A subagent's conversation, read like a chat"),
    "lists-codex-tasks": ("dialog", d_lists_codex_tasks, "Tools, Tasks: Codex's live plan"),
    "lists-codex-no-tasks": ("dialog", d_lists_codex_no_tasks, "Tools, Tasks: no task list from an external Codex chat"),
    "lists-codex-approvals": ("dialog", d_lists_codex_approvals, "Tools, Lists: Auto Approvals in a Codex chat"),
    "lists-codex-owned-no-tasks": ("dialog", d_lists_codex_owned_no_tasks, "Tools, Tasks: owned Codex chat with no tasks"),
    "properties-codex-tasks": ("dialog", d_properties_codex_tasks, "Codex Properties with live task progress"),
    "usage": ("dialog", d_usage, "Tools, Usage and Context"),
    "usage-spending": ("dialog", d_usage_spending,
                       "Tools, Usage and Spending with every provider's figures"),
    "starting-balance": ("dialog", d_starting_balance,
                         "Usage and Spending, Set Starting Balance"),
    "usage-breakdown": ("dialog", d_usage_breakdown,
                        "Usage and Context with what fills a Claude chat's context"),
    "stop-background-task": ("dialog", d_stop_background_task,
                             "Chat, Stop Background Task: two tasks running"),
    "usage-codex": ("dialog", d_usage_codex, "Codex account usage and reset reports"),
    "usage-copilot": ("dialog", d_usage_copilot, "Copilot account allowances and reset reports"),
    "properties": ("dialog", d_properties, "Session, Properties of a session"),
    "properties-codex": ("dialog", d_properties_codex,
                         "Properties of a synthetic Codex chat with provider-specific history labels"),
    "about-you": ("dialog", d_about_you, "Tools, What AI Knows About You: Claude"),
    "about-you-codex": ("dialog", d_about_you_codex, "What AI Knows About You: Codex"),
    "session-columns": ("dialog", d_session_columns, "View, Session List Columns"),
    "message-columns": ("dialog", d_message_columns, "View, Message List Columns"),
    "prompts": ("dialog", d_prompts, "Chat, Prompts"),
    "keyboard-shortcuts": ("dialog", d_keyboard_shortcuts,
                           "Tools, Customize Keyboard Shortcuts: one key changed, one removed"),
    "key-capture": ("dialog", d_key_capture, "Change Key: a key another command has"),
    "key-capture-refused": ("dialog", d_key_capture_refused,
                            "Change Key: the longest reason a key can't be used (AltGr)"),
    "prompt-edit": ("dialog", d_prompt_edit, "Editing a saved prompt"),
    "restore-chooser": ("dialog", d_restore_chooser, "Restore from Backup, choosing chats"),
    "export-chats": ("dialog", d_export_chats, "Export Chats, choosing chats and a format"),
    "backup-schedule": ("dialog", d_backup_schedule, "Backup Schedule, daily, after a failure"),
    "api-keys": ("dialog", d_api_keys, "Tools, API Keys with no key and nothing spent"),
    "api-keys-with-key": ("dialog", d_api_keys_with_key,
                          "Tools, API Keys with a key, some spending and a test's answer"),
    'openai-keys-empty': ('dialog', d_openai_keys_empty, 'OpenAI API Keys without a saved key'),
    'openai-keys-held': ('dialog', d_openai_keys_held, 'OpenAI API Keys with estimated spending and Release Held'),
    'openai-keys-testing': ('dialog', d_openai_keys_testing, 'OpenAI API Keys while testing a made-up key'),
    'openai-keys-failed': ('dialog', d_openai_keys_failed, 'OpenAI API Keys after key refusal'),
    'openai-keys-updating': ('dialog', d_openai_keys_updating, 'OpenAI API Keys while replacing a key'),
    'openai-properties': ('dialog', d_openai_properties, 'Codex API Properties with unknown spending'),
    'openai-usage': ('dialog', d_openai_usage, 'OpenAI Usage with estimated maximum and unknown spending'),
    "relay": ("dialog", d_relay, "Send Reply to Another Chat: a Codex reply going to a Claude chat"),
    "express-reply": ("dialog", d_express_reply, "Express's reply box (R), named for its chat"),
    "new-topic": ("dialog", d_new_topic, "New Topic: its name, with the next number offered"),
    "go-to-topic": ("dialog", d_go_to_topic, "Go to Topic: a chat's topics in a list"),
    "rename-topic": ("dialog", d_rename_topic, "Rename Topic: a new name for one"),
    "rewind": ("dialog", d_rewind, "Retry from Here on your first message: Conversation only chosen"),
    "rewind-files": ("dialog", d_rewind_files,
                     "Retry from Here with Conversation and files chosen: the warning in What Happens"),
    "rewind-files-only": ("dialog", d_rewind_files_only,
                          "Retry from Here with Files only chosen: the Put Files Back button"),
    "agent-new": ("dialog", d_agent_new, "File, New Agent Conversation: a new Claude chat and a "
                                         "new Codex chat"),
    "agent-new-three": ("dialog", d_agent_new_three, "New Agent Conversation with the Builder "
                                                     "and reviewer template and a third agent"),
    "agent-new-auto-review": ("dialog", d_agent_new_auto_review,
                              "Three new Codex agents with automatic approval review selected"),
    "agent-new-copilot": ("dialog", d_agent_new_copilot,
                          "New Agent Conversation with a new Claude chat and a new Copilot chat"),
    "agent-new-muse": ("dialog", d_agent_new_muse,
                       "New Agent Conversation with a new Claude chat and a new Muse Code chat"),
    "agent-hand-off": ("dialog", d_agent_hand_off, "An agent conversation's hand-off "
                                                   "(Ctrl+Shift+E): a reply going to the other agent"),
    "rename": ("dialog", d_rename, "Rename Session (wx's own text entry dialog)"),
    "rename-other": ("dialog", d_rename_other, "Rename Session on a Claude desktop app session"),
    "main-empty": ("window", s_main_start, "Main window with no sessions at all (a first run)"),
}

#: Surfaces built on a world with no sessions.
EMPTY_WORLD = {"main-empty"}

#: Dialog classes the probe deliberately doesn't photograph, and why.
#: ``tests/test_ui_probe.py`` fails on any dialog class in neither list.
NOT_PHOTOGRAPHED = {
    "LinesDialog": "the list Usage and Context and Properties are made from, shown as those",
    "ChatChooserDialog": "the list Restore from Backup and Export Chats are made from, shown as those",
}

#: Which of our dialog classes each dialog surface shows. "rename" shows
#: wx's own TextEntryDialog.
DIALOG_CLASSES = {
    "agent-members-own": "SingleChoiceDialog",
    "agent-model": "SingleChoiceDialog",
    "agent-effort": "SingleChoiceDialog",
    "about-models": "ModelDetailsDialog",
    "about-models-codex": "ModelDetailsDialog",
    "about-models-copilot": "ModelDetailsDialog",
    "about-models-copilot-empty": "ModelDetailsDialog",
    "about-models-api": "ModelDetailsDialog",
    "shortcuts-page": "FormattedMessageDialog",
    "shortcuts-plain": "ShortcutsDialog",
    "muse-login": "MuseLoginDialog",
    "user-guide": "FormattedMessageDialog",
    "message-formatted": "FormattedMessageDialog",
    "whole-chat": "FormattedMessageDialog",
    "message-plain": "MessageDialog",
    "settings": "SettingsDialog",
    "settings-reading": "SettingsDialog",
    "settings-chats": "SettingsDialog",
    "settings-claude": "SettingsDialog",
    "settings-api-credits": "SettingsDialog",
    "settings-updates": "SettingsDialog",
    "settings-codex": "SettingsDialog",
    "settings-codex-missing": "SettingsDialog",
    "sounds": "SoundsDialog",
    "sounds-own-scheme": "SoundsDialog",
    "sound-gallery": "SoundGalleryDialog",
    "sound-tutorial": "SoundTutorialDialog",
    "sound-tutorial-from-sounds": "SoundTutorialDialog",
    "settings-copilot": "SettingsDialog",
    "settings-muse": "SettingsDialog",
    "settings-speech-problem": "SettingsDialog",
    "new-session": "NewSessionDialog",
    "new-session-api-credits": "NewSessionDialog",
    "new-session-fable-plan": "NewSessionDialog",
    "new-session-claude-versions": "NewSessionDialog",
    "new-session-codex-remembered": "NewSessionDialog",
    'new-session-openai': 'NewSessionDialog',
    'new-session-unpriced': 'NewSessionDialog',
    'openai-unpriced-confirm': 'UnpricedApiDialog',
    "express-continue": "ContinueHereQuestionDialog",
    "yes-no": "YesNoDialog",
    "usage-credits": "UsageCreditsDialog",
    "new-session-worktree": "NewSessionDialog",
    "new-session-branch-in-use": "NewSessionDialog",
    "codex-new": "NewSessionDialog",
    "codex-auto-review": "NewSessionDialog",
    "codex-review-history": "ChatPermissionsDialog",
    "copilot-new": "NewSessionDialog",
    "muse-new": "NewSessionDialog",
    "muse-approval": "MuseApprovalDialog",
    "muse-question": "MuseApprovalDialog",
    "chat-permissions-muse": "ChatPermissionsDialog",
    "copilot-continue": "NewSessionDialog",
    "muse-continue": "NewSessionDialog",
    "new-session-copilot": "NewSessionDialog",
    "copilot-permission": "CodexPermissionDialog",
    "copilot-permission-keep": "CodexPermissionDialog",
    "copilot-files": "CodexPermissionDialog",
    "codex-models": "NewSessionDialog",
    "codex-change-mode": "SingleChoiceDialog",
    "codex-change-mode-plan": "SingleChoiceDialog",
    "copilot-change-mode": "SingleChoiceDialog",
    "properties-codex-owned": "PropertiesDialog",
    "codex-continue": "NewSessionDialog",
    "github-repos": "GitHubRepoDialog",
    "continue-here": "NewSessionDialog",
    "update-installed": "UpdateInstalledDialog",
    "permission": "PermissionDialog",
    "codex-permission": "CodexPermissionDialog",
    "codex-permission-kept": "CodexPermissionDialog",
    "chat-permissions-codex-kept": "ChatPermissionsDialog",
    "chat-permissions-copilot-moved": "ChatPermissionsDialog",
    "chat-permissions-copilot": "ChatPermissionsDialog",
    "chat-permissions": "ChatPermissionsDialog",
    "codex-chat-options": "ChatOptionsDialog",
    "chat-options": "ChatOptionsDialog",
    "ask-aside": "AskAsideDialog",
    "codex-aside": "AskAsideDialog",
    "codex-tools": "ConnectedToolsDialog",
    "codex-tools-apps-unavailable": "ConnectedToolsDialog",
    "codex-tools-more-apps": "ConnectedToolsDialog",
    "codex-tools-read-only": "ConnectedToolsDialog",
    "codex-tools-sign-in": "ElicitationDialog",
    "codex-tool-approval": "ElicitationDialog",
    "codex-tools-empty": "ConnectedToolsDialog",
    "codex-commands": "CommandPickerDialog",
    "codex-collaboration": "SingleChoiceDialog",
    "codex-rewind": "RewindDialog",
    "chat-permissions-empty": "ChatPermissionsDialog",
    "chat-permissions-codex": "ChatPermissionsDialog",
    "codex-files": "CodexPermissionDialog",
    "codex-question": "QuestionDialog",
    "question": "QuestionDialog",
    "connected-tools": "ConnectedToolsDialog",
    "connected-tools-empty": "ConnectedToolsDialog",
    "elicitation-form": "ElicitationDialog",
    "elicitation-url": "ElicitationDialog",
    "elicitation-cant-show": "ElicitationDialog",
    "question-preview": "QuestionDialog",
    "plan": "PlanDialog",
    "manage-groups": "ManageGroupsDialog",
    "filter-sessions": "SessionFilterDialog",
    "command-picker": "CommandPickerDialog",
    "bug-report": "BugReportDialog",
    "code-blocks": "ListsDialog",
    "links": "ListsDialog",
    "local-file-links": "ListsDialog",
    "local-file-code": "ListsDialog",
    "local-file-reading": "FormattedMessageDialog",
    "find-all": "FindResultsDialog",
    "favorite-messages": "FavoriteMessagesDialog",
    "favorite-messages-empty": "FavoriteMessagesDialog",
    "changes": "ListsDialog",
    "lists-codex-files": "ListsDialog",
    "lists-codex-deleted-file": "ListsDialog",
    "lists-commands": "ListsDialog",
    "lists-decisions": "ListsDialog",
    "lists-tasks": "ListsDialog",
    "lists-subagents": "ListsDialog",
    "subagent-chat": "SubagentChatDialog",
    "lists-codex-tasks": "ListsDialog",
    "lists-codex-no-tasks": "ListsDialog",
    "lists-codex-owned-no-tasks": "ListsDialog",
    "lists-codex-approvals": "ListsDialog",
    "properties-codex-tasks": "PropertiesDialog",
    "usage": "UsageDialog",
    "usage-spending": "UsageSpendingDialog",
    "starting-balance": "StartingBalanceDialog",
    "usage-breakdown": "UsageDialog",
    "stop-background-task": "SingleChoiceDialog",
    "usage-codex": "UsageDialog",
    "usage-copilot": "UsageDialog",
    "properties": "PropertiesDialog",
    "properties-codex": "PropertiesDialog",
    "about-you": "AboutYouDialog",
    "about-you-codex": "AboutYouDialog",
    "session-columns": "SessionColumnsDialog",
    "message-columns": "SessionColumnsDialog",
    "prompts": "PromptsDialog",
    "keyboard-shortcuts": "KeyboardShortcutsDialog",
    "key-capture": "KeyCaptureDialog",
    "key-capture-refused": "KeyCaptureDialog",
    "prompt-edit": "PromptEditDialog",
    "restore-chooser": "RestoreChooserDialog",
    "export-chats": "ExportChatsDialog",
    "backup-schedule": "BackupScheduleDialog",
    "api-keys": "ApiKeysDialog",
    "api-keys-with-key": "ApiKeysDialog",
    'openai-keys-empty': 'ApiKeysDialog',
    'openai-keys-held': 'ApiKeysDialog',
    'openai-keys-testing': 'ApiKeysDialog',
    'openai-keys-failed': 'ApiKeysDialog',
    'openai-keys-updating': 'ApiKeysDialog',
    'openai-properties': 'PropertiesDialog',
    'openai-usage': 'UsageDialog',
    "relay": "RelayDialog",
    "express-reply": "ExpressReplyDialog",
    "rewind": "RewindDialog",
    "rewind-files": "RewindDialog",
    "rewind-files-only": "RewindDialog",
    "agent-hand-offs-mode": "HandOffsDialog",
    "agent-new": "AgentConversationDialog",
    "agent-new-three": "AgentConversationDialog",
    "agent-new-copilot": "AgentConversationDialog",
    "agent-new-muse": "AgentConversationDialog",
    "agent-new-auto-review": "AgentConversationDialog",
    "agent-hand-off": "RelayDialog",
    "rename": "TextEntryDialog",
    "rename-other": "TextEntryDialog",
    "go-to-topic": "SingleChoiceDialog",
    "rename-topic": "TextEntryDialog",
    "new-topic": "TextEntryDialog",
}

#: What a formatted-page surface shows instead where there's no web view
#: (a Mac, or Windows without the WebView2 runtime).
PLAIN_INSTEAD = {"shortcuts-page": "ShortcutsDialog", "user-guide": "MessageDialog",
                 "message-formatted": "MessageDialog", "whole-chat": "MessageDialog",
                 "local-file-reading": "MessageDialog"}


def expected_class(name: str) -> str:
    from thechatplace.ui import dialogs
    if name in PLAIN_INSTEAD and not dialogs.formatted_view_available():
        return PLAIN_INSTEAD[name]
    return DIALOG_CLASSES[name]


# -- running --------------------------------------------------------------------------------


def _open_modal_dialog():
    for window in wx.GetTopLevelWindows():
        if isinstance(window, wx.Dialog) and window.IsShown() and window.IsModal():
            return window
    return None


def _webviews(window):
    try:
        import wx.html2
    except ImportError:
        return []
    found, stack = [], list(window.GetChildren())
    while stack:
        child = stack.pop()
        if isinstance(child, wx.html2.WebView):
            found.append(child)
        stack.extend(child.GetChildren())
    return found


def _pages_drawn(dialog, views) -> bool:
    """Every web view in ``dialog`` shows more than one colour. WebView2
    draws in its own process after IsBusy has gone false, and asking the page
    (RunScript) from inside this timer can wait forever, so the picture
    itself is the test: a page that hasn't drawn yet is one flat colour.
    PrintWindow, not the screen: at 175% the taskbar covers the bottom of a
    tall dialog, and its colours would pass for a drawn page."""
    if not IS_WINDOWS:
        return True
    bitmap = _print_window(dialog)
    if bitmap is None:
        return False
    left, top, _right, _bottom = _window_rect(dialog.GetHandle())
    for view in views:
        rect = view.GetScreenRect()
        area = wx.Rect(rect.x - left + 8, rect.y - top + 8, rect.width - 16, rect.height - 16)
        area = area.Intersect(wx.Rect(0, 0, bitmap.GetWidth(), bitmap.GetHeight()))
        if area.width < 4 or area.height < 4 or _one_colour(bitmap.GetSubBitmap(area)):
            return False
    return True


def photograph_dialog(opener, out: Path, stem: str) -> dict:
    """Run ``opener`` (which shows a modal dialog, now or a moment later),
    photograph the dialog once it has settled, and cancel it."""
    result = {"kind": "dialog"}
    state = {"seen": None, "since": 0.0, "done": False, "ticking": False,
             "started": time.time()}

    def tick(_event=None):
        # Taking a picture can pump messages, so the timer could fire inside it.
        if state["done"] or state["ticking"]:
            return
        state["ticking"] = True
        try:
            _tick()
        finally:
            state["ticking"] = False

    def _tick():
        dialog = _open_modal_dialog()
        now = time.time()
        if dialog is None:
            if now - state["started"] > DIALOG_TIMEOUT_SECONDS:
                state["done"] = True
                result["error"] = "no dialog appeared"
            return
        if dialog is not state["seen"]:
            state["seen"], state["since"] = dialog, now
            return
        views = _webviews(dialog)
        waited = now - state["since"]
        if waited < (WEBVIEW_SETTLE_SECONDS if views else SETTLE_SECONDS):
            return
        drawn = not views or _pages_drawn(dialog, views)
        if not drawn and waited < DIALOG_TIMEOUT_SECONDS:
            return
        state["done"] = True
        try:
            result.update(_save(dialog, out, stem))
        except Exception as exc:  # noqa: BLE001
            result["error"] = f"capture failed: {exc}"
        if not drawn:
            result["error"] = (f"{NEVER_DREW}: photographed blank after "
                               f"{DIALOG_TIMEOUT_SECONDS:.0f} seconds")
        dialog.EndModal(wx.ID_CANCEL)

    timer = wx.Timer()
    timer.Bind(wx.EVT_TIMER, tick)
    timer.Start(150)
    try:
        opener()
        # A dialog opened later (after background work) is caught here.
        end = time.time() + DIALOG_TIMEOUT_SECONDS + 5
        while not state["done"] and time.time() < end:
            _pump(0.05)
            tick()
        if not state["done"]:
            result["error"] = "no dialog appeared"
    finally:
        timer.Stop()
    return result


def _orca_audit(window, out: Path, stem: str) -> dict:
    """Linux: what Orca finds in the window (tools/atspi_audit.py). It asks
    this process over D-Bus, so it runs as a separate process while this one
    keeps answering, rather than one this process waits on."""
    result_path = out / f"{stem}-orca.json"
    result_path.unlink(missing_ok=True)
    # Debian's own python3, whose PyGObject the app's virtual environment may not have.
    python = shutil.which("python3") or sys.executable
    process = subprocess.Popen([python, str(HERE / "atspi_audit.py"), window.GetTitle(),
                                "--json", str(result_path)])
    end = time.time() + 30
    while process.poll() is None and time.time() < end:
        # Every question the audit asks waits for this loop to answer it, a
        # few for each control: _pump's 20 ms sleep made each audit take
        # about 2.4 seconds, and the whole run over 10 minutes (#579).
        wx.GetApp().ProcessPendingEvents()
        wx.YieldIfNeeded()
        time.sleep(0.001)
    if process.poll() is None:
        process.kill()
        return {"error": "the audit didn't finish", "controls": [], "unnamed": []}
    try:
        return json.loads(result_path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        return {"error": f"no audit: {exc}", "controls": [], "unnamed": []}


def _save(window, out: Path, stem: str) -> dict:
    png = out / f"{stem}.png"
    method = capture(window, png)
    info = describe(window)
    info["capture"] = method
    if IS_LINUX and os.environ.get("TCP_PROBE_ORCA") == "1":
        info["orca"] = _orca_audit(window, out, stem)
    (out / f"{stem}.json").write_text(json.dumps(info, indent=1, ensure_ascii=False),
                                      encoding="utf-8")
    problems = [f"{c['class']} {c['label'] or c['name']!r}: {p}"
                for c in info["controls"] for p in c["problems"]]
    problems += [f"Orca: a {c['role']} with no name" for c in info.get("orca", {}).get("unnamed", [])]
    return {"png": png.name, "json": f"{stem}.json", "title": info["title"],
            "class": info["class"], "size": info["size"], "capture": method,
            "problems": problems}


def _dpi_awareness() -> str:
    if not IS_WINDOWS:
        return ""
    user32 = ctypes.windll.user32
    user32.GetThreadDpiAwarenessContext.restype = ctypes.c_void_p
    user32.GetAwarenessFromDpiAwarenessContext.argtypes = [ctypes.c_void_p]
    value = user32.GetAwarenessFromDpiAwarenessContext(user32.GetThreadDpiAwarenessContext())
    return {0: "unaware", 1: "system aware", 2: "per-monitor aware"}.get(value, str(value))


def _system_scale() -> int:
    """Windows' display scaling, in percent, as the screen really is."""
    if not IS_WINDOWS:
        return 100
    with _physical_pixels():
        return round(ctypes.windll.user32.GetDpiForSystem() * 100 / 96)


def _high_contrast_on() -> bool:
    class HIGHCONTRAST(ctypes.Structure):
        _fields_ = [("cbSize", ctypes.c_uint), ("dwFlags", ctypes.c_uint),
                    ("lpszDefaultScheme", ctypes.c_wchar_p)]
    hc = HIGHCONTRAST(ctypes.sizeof(HIGHCONTRAST), 0, None)
    SPI_GETHIGHCONTRAST = 0x0042
    ctypes.windll.user32.SystemParametersInfoW(SPI_GETHIGHCONTRAST, hc.cbSize, ctypes.byref(hc), 0)
    return bool(hc.dwFlags & 1)


def _system_appearance() -> dict:
    appearance = wx.SystemSettings.GetAppearance()
    screen = wx.Display(0).GetClientArea()
    info = {"dark": appearance.IsDark(), "name": appearance.GetName(), "scale": _system_scale(),
            # The work area the windows are fitted to, in the app's (unscaled) pixels.
            "work_area": [screen.width, screen.height]}
    if IS_WINDOWS:
        info["high_contrast"] = _high_contrast_on()
        info["windows_apps_dark"] = _windows_apps_dark()
    return info


def _windows_apps_dark() -> bool:
    """Windows' own dark mode setting for apps. wx's IsDark says whether the
    app's colours are dark, which is a different question."""
    import winreg
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Software\Microsoft\Windows\CurrentVersion"
                            r"\Themes\Personalize") as key:
            return winreg.QueryValueEx(key, "AppsUseLightTheme")[0] == 0
    except OSError:
        return False


def session_locked() -> bool:
    """Windows draws nothing for a locked session, so every picture would be
    blank: OpenInputDesktop fails while the lock screen is up."""
    if not IS_WINDOWS:
        return False
    user32 = ctypes.windll.user32
    user32.OpenInputDesktop.restype = ctypes.c_void_p
    desktop = user32.OpenInputDesktop(0, False, 0x0100)  # DESKTOP_SWITCHDESKTOP
    if not desktop:
        return True
    user32.CloseDesktop(ctypes.c_void_p(desktop))
    return False


def photograph(name: str, out: Path, stem: str, size, world: Path) -> dict:
    """One surface, on a new window over fresh made-up data in ``world``."""
    kind, function, about = SURFACES[name]
    empty = name in EMPTY_WORLD
    frame = None
    try:
        env = build_world(world, empty=empty)
        frame = build_frame(env, empty=empty)
        frame.SetPosition((20, 20))
        # Shrunk to fit the screen, as the app sizes itself: at 150% a
        # 1000 by 720 window is taller than a 1080-pixel screen.
        from thechatplace.ui.main_frame import _fitting_size
        frame.SetSize(_fitting_size(*size))
        frame.Show()
        frame.Raise()
        _pump(SETTLE_SECONDS)
        if kind == "window":
            function(frame, env)
            frame.Layout()
            _pump(SETTLE_SECONDS)
            entry = {"kind": "window", **_save(frame, out, stem)}
        else:
            opener = function(frame, env)
            _pump(0.2)
            entry = photograph_dialog(opener, out, stem)
            expected = expected_class(name)
            if entry.get("class") and entry["class"] != expected:
                entry["error"] = f"showed {entry['class']}, expected {expected}"
    except Exception:  # noqa: BLE001
        entry = {"kind": kind, "error": traceback.format_exc(limit=4)}
    finally:
        if frame is not None:
            close_frame(frame)
    entry["about"] = about
    return entry


def run(out: Path, tag: str, names, size) -> int:
    out.mkdir(parents=True, exist_ok=True)
    manifest_path = out / (f"manifest-{tag}.json" if tag else "manifest.json")
    manifest = {
        "tag": tag, "platform": sys.platform, "os": platform_paths.os_name(),
        "wx": wx.version(), "python": platform.python_version(),
        # This Python's; a built app's own manifest may say otherwise.
        "dpi_awareness": _dpi_awareness(), "appearance": _system_appearance(),
        "size": list(size),
        # Every surface, or only some (--surface): a comparison expects only
        # what a partial run set out to take.
        "complete": list(names) == list(SURFACES), "surfaces": {},
    }
    started = time.time()
    # The same folder every run, not a random temporary one: its path shows
    # in New Session and elsewhere, and a path that changed every run would
    # show as a change against the baseline.
    tmp = Path(tempfile.gettempdir()) / "tcp-probe"
    shutil.rmtree(tmp, ignore_errors=True)
    if tmp.exists():
        # Something still holds it: an earlier probe, or its msedgewebview2.
        # Reusing a live WebView2 profile, or an old world's files, would
        # show as failures or as changes that aren't the app's.
        print(f"{tmp} couldn't be cleared: an earlier probe (or its msedgewebview2) is still "
              "running. End it and run again.")
        return 3
    tmp.mkdir(parents=True)
    # One WebView2 profile for the run (the runtime keeps using the first
    # one it was given), and none of it in the real local app data.
    os.environ["WEBVIEW2_USER_DATA_FOLDER"] = str(tmp / "webview2")
    for name in names:
        stem = f"{name}-{tag}" if tag else name
        print(f"  {stem}", flush=True)
        entry = photograph(name, out, stem, size, tmp / name)
        if str(entry.get("error", "")).startswith(NEVER_DREW):
            # WebView2 now and then never draws a page in a fresh VM
            # ("WebViewCreated ... Operation aborted"); a new window
            # usually does. Still blank twice is reported.
            print(f"  {stem} (again: its page never drew)", flush=True)
            # A formatted page shows no folder, so a file left here is harmless.
            shutil.rmtree(tmp / name, ignore_errors=True)
            entry = photograph(name, out, stem, size, tmp / name)
            entry["retried"] = True
        manifest["surfaces"][name] = entry
        manifest["seconds"] = round(time.time() - started, 1)
        # Written after every surface, so a crash keeps what was done.
        manifest_path.write_text(json.dumps(manifest, indent=1, ensure_ascii=False),
                                 encoding="utf-8")
    results = manifest["surfaces"]
    failed = [n for n, r in results.items() if r.get("error")]
    flagged = [n for n, r in results.items() if r.get("problems")]
    print(f"{len(results) - len(failed)} of {len(results)} surfaces photographed; "
          f"{len(flagged)} with layout problems flagged; manifest: {manifest_path}")
    for name in failed:
        print(f"FAILED {name}: {results[name]['error'].strip().splitlines()[-1]}")
    return 1 if failed else 0


def _size(text: str):
    try:
        width, height = (int(n) for n in text.lower().split("x"))
    except ValueError:
        raise argparse.ArgumentTypeError(f"{text!r} isn't WIDTHxHEIGHT, e.g. 1000x720")
    return width, height


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--out", type=Path, help="folder for the pictures and descriptions")
    parser.add_argument("--tag", default="", help="variant label added to each file name, "
                                                  "e.g. light-100")
    parser.add_argument("--surface", action="append", choices=list(SURFACES),
                        help="only these surfaces (repeatable); all by default")
    parser.add_argument("--size", type=_size, default=DEFAULT_SIZE,
                        help="main window size, WIDTHxHEIGHT")
    parser.add_argument("--list", action="store_true", help="list the surfaces and stop")
    args = parser.parse_args(argv)
    if args.list:
        for name, (_kind, _f, about) in SURFACES.items():
            print(f"{name:20} {about}")
        return 0
    if args.out is None:
        parser.error("--out is required")
    if session_locked():
        print("The session is locked, so every picture would be blank. Unlock it and run again.")
        return 2
    # As the app does, so the probe photographs it as people see it (#185).
    from thechatplace import platform_paths
    platform_paths.make_dpi_aware()
    platform_paths.set_program_name()  # Linux: the name the Orca audit looks for
    app = wx.App(False)  # noqa: F841
    return run(args.out, args.tag, args.surface or list(SURFACES), args.size)


if __name__ == "__main__":
    sys.exit(main())
