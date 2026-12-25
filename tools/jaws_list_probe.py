"""What JAWS makes of a list that's still loading (#861): the real Connected
Tools dialog with one thing changed at a time, and everything a screen reader
asks the list, and everything Windows reports, in a log beside the speech.

    python tools/jaws_list_probe.py [LOG]          open each by its button
    python tools/jaws_list_probe.py --auto [LOG]   open each in turn, then quit

A throwaway, for the test VM: nothing here is shipped. Nothing outside is
touched: the tools are made up, and no Claude Code runs."""
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT), str(ROOT / "tests")]

import wx  # noqa: E402

from thechatplace.list_model import Landing, Row  # noqa: E402
from thechatplace.ui import dialogs, list_accessible, list_control  # noqa: E402

SLOW, QUICK, STEP = 4000, 300, 2000
START = time.monotonic()
LOG = None
NAMES_OF = {}


def log(text):
    now = time.time()
    clock = time.strftime("%H:%M:%S", time.localtime(now)) + f".{int(now % 1 * 1000):03d}"
    LOG.write(f"{clock}  {text}\n")
    LOG.flush()


# -- what's asked of the list, and what's reported --------------------------------

def _listen(cls, who):
    for name in ("GetName", "GetDescription", "GetRole", "GetState", "GetValue", "GetFocus",
                 "GetChild", "GetChildCount", "GetParent", "GetLocation", "GetSelections"):
        if name not in cls.__dict__:
            continue

        def wrapped(self, *args, _real=cls.__dict__[name], _name=name):
            answer = _real(self, *args)
            child = args[0] if args else ""
            shown = answer
            if _name in ("GetFocus", "GetChild", "GetParent"):
                shown = tuple(type(a).__name__ if isinstance(a, wx.Accessible) else a
                              for a in answer) if isinstance(answer, tuple) else answer
            log(f"    asked {who} {_name}({child}) -> {shown}")
            return answer
        setattr(cls, name, wrapped)


class _Heard(list):
    def append(self, event):
        hwnd, part, child, name = event
        if name != "location" and part != "caret":
            log(f"  event {name}, {NAMES_OF.get(hwnd, hex(hwnd))}, {part}, child {child}")


# -- the variants -------------------------------------------------------------------

class Host:
    """Four made-up tools, after ``delay`` milliseconds."""
    can_turn_off = True

    def __init__(self, delay):
        self.delay = delay

    def load(self, done):
        from thechatplace.claude_mcp import parse_servers
        import fake_env
        rows = parse_servers({"mcpServers": fake_env.FAKE_MCP_SERVERS})

        def ready():
            log("ROWS READY")
            done(rows, "")
            log("ROWS DONE")
        wx.CallLater(self.delay, ready)

    def note(self):
        return "These tools belong to this chat."

    def close(self):
        pass


class Base(dialogs.ConnectedToolsDialog):
    def __init__(self, parent, title, host):
        super().__init__(parent, title, host, feedback=lambda text: log(f"THE APP SAYS {text}"))


class Quiet(Base):
    """The buttons and the Details box don't change as the rows come."""

    def _show_selected(self):
        pass


class SecondRow(Base):
    def _fill(self, rows, select=None, **kwargs):
        super()._fill(rows, 1, **kwargs)


class After(Base):
    """The focus waits on Close, and comes to the list after its rows."""

    def __init__(self, *args):
        super().__init__(*args)
        self.list.Disable()  # or the dialog gives it the focus as it opens
        self.close_btn.SetFocus()

        def go():
            self.close_btn.SetFocus()
            self.list.Enable()
            self.tools.focus_when_ready()
        self.tools.focus = go


class Placeholder(Base):
    """"Reading..." is a real row, replaced by the tools' (0.6.8's way)."""

    def reload(self, *args, **kwargs):
        tools = self.tools
        tools.set_busy = lambda text: tools.update([Row(("reading",), text, inert=True)],
                                                   Landing.on(("reading",)))
        super().reload(*args, **kwargs)

    def _fill(self, *args, **kwargs):
        super()._fill(*args, **kwargs)
        self._listed()


class Steps(Quiet):
    """Each step on its own, two seconds apart: the rows go in, one is
    selected, the list stops being loading, the rest of the dialog changes."""

    def _fill(self, rows, select=None, **kwargs):
        self.rows = list(rows)
        lines, backing = self._tool_rows(), self.tools._backing

        def put():
            log("STEP 1: the rows go in")
            backing.window.Set([row.text for row in lines])
            backing._set_rows(lines)

        def choose():
            log("STEP 2: the first row is selected")
            backing.window.SetSelection(0)

        def ready():
            log("STEP 3: the list isn't loading any more")
            backing.set_state(dialogs.ListState("Connected tools"))

        def rest():
            log("STEP 4: the buttons and the Details box change")
            self.loaded = True
            Base._show_selected(self)
        for i, step in enumerate((put, choose, ready, rest)):
            wx.CallLater(1 + i * STEP, lambda step=step: self and step())


class Plain(wx.Dialog):
    """Windows' own list box and nothing of the app's: filled after the same
    wait, its first row then selected."""

    def __init__(self, parent, title, host):
        super().__init__(parent, title=title, size=(500, 300))
        sizer = wx.BoxSizer(wx.VERTICAL)
        sizer.Add(wx.StaticText(self, label="&Connected tools:"), 0, wx.ALL, 8)
        self.list = wx.ListBox(self)
        sizer.Add(self.list, 1, wx.EXPAND | wx.ALL, 8)
        self.close_btn = wx.Button(self, wx.ID_CANCEL, "Close")
        sizer.Add(self.close_btn, 0, wx.ALL, 8)
        self.SetSizer(sizer)
        self.list.SetFocus()

        def done(rows, _error):
            if self:
                self.list.Set([row.text() for row in rows])
                self.list.SetSelection(0)
        host.load(done)


def no_scrolling(on):
    class NoScroll(list_control.AccessibleList):
        def __init__(self, *args, style=0, **kwargs):
            super().__init__(*args, style=0, **kwargs)
    dialogs.AccessibleList = NoScroll if on else list_control.AccessibleList


def windows_focus(on, _real=list_accessible.ListAccessible.GetFocus):
    """accFocus on the loading list: Windows' own answer, row 1."""
    def answer(self):
        if self._empty():
            return (wx.ACC_NOT_IMPLEMENTED, 0, None)
        return list_accessible.ListAccessible._probe_focus(self)
    list_accessible.ListAccessible.GetFocus = (
        answer if on else list_accessible.ListAccessible._probe_focus)


def no_accessible(on, _real=list_accessible.install):
    list_accessible.install = (lambda window, backing: None) if on else _real


VARIANTS = [
    ("1 as it is, slow", Base, SLOW, None),
    ("2 as it is, quick", Base, QUICK, None),
    ("3 no scrolling sideways", Base, SLOW, no_scrolling),
    ("4 the second row", SecondRow, SLOW, None),
    ("5 nothing else changes", Quiet, SLOW, None),
    ("6 Windows says who has the focus", Base, SLOW, windows_focus),
    ("7 none of our answers", Base, SLOW, no_accessible),
    ("8 the focus after the rows, slow", After, SLOW, None),
    ("9 the focus after the rows, quick", After, QUICK, None),
    ("10 a row that says Reading", Placeholder, SLOW, None),
    ("11 one step at a time", Steps, SLOW, None),
    ("12 a plain list box", Plain, SLOW, None),
]


def show(parent, variant, close_after=None):
    name, kind, delay, switch = variant
    log(f"OPEN {name}")
    if switch:
        switch(True)
    try:
        dialog = kind(parent, f"Probe {name.split()[0]}", Host(delay))
        NAMES_OF[dialog.GetHandle()] = "dialog"
        for child in dialog.GetChildren():
            NAMES_OF[child.GetHandle()] = (
                "LIST" if child is dialog.list else
                f"{type(child).__name__} {child.GetLabel()[:20]!r}")
        if close_after:
            wx.CallLater(close_after, lambda: dialog and dialog.EndModal(wx.ID_CANCEL))
        dialog.ShowModal()
        rows = dialog.list.GetCount()
        dialog.Destroy()
    finally:
        if switch:
            switch(False)
    log(f"CLOSED {name}, {rows} rows, focus back")
    return rows


def main():
    global LOG
    args = sys.argv[1:]
    auto = "--auto" in args
    args = [a for a in args if a != "--auto"]
    LOG = open(args[0] if args else "jaws_list_probe.log", "a", encoding="utf-8")
    from win_events import Watcher
    app = wx.App()
    frame = wx.Frame(None, title="Loading list probe", size=(500, 600))
    panel = wx.Panel(frame)
    sizer = wx.BoxSizer(wx.VERTICAL)
    for variant in VARIANTS:
        button = wx.Button(panel, label=variant[0])
        button.Bind(wx.EVT_BUTTON, lambda e, v=variant: show(frame, v))
        sizer.Add(button, 0, wx.ALL, 3)
    panel.SetSizer(sizer)
    list_accessible.ListAccessible._probe_focus = list_accessible.ListAccessible.GetFocus
    _listen(list_accessible.ListAccessible, "list")
    _listen(list_accessible.RowAccessible, "row")
    list_accessible.ListAccessible._probe_focus = list_accessible.ListAccessible.GetFocus
    watcher = Watcher()
    watcher.heard = _Heard()
    failed = []

    def run_all():
        for variant in VARIANTS:
            wait = variant[2] + 1500 + (4 * STEP if variant[1] is Steps else 0)
            if show(frame, variant, wait) != 4:
                failed.append(variant[0])
        frame.Close()
    with watcher:
        frame.Show()
        frame.Raise()
        if auto:
            wx.CallLater(500, run_all)
        app.MainLoop()
    LOG.close()
    if failed:
        sys.exit(f"Not filled: {failed}")


if __name__ == "__main__":
    main()
