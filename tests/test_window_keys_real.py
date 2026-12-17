"""The window's key hook can take an access key before Windows' dialog
manager or GTK acts on it (#795, step 1 of dev-notes/main-window-access-keys.md),
with real keys. A window shaped like the main one: a panel with a label and
a list, a panel inside it with a label, a box and a button (the reply area),
and a focusable control in the status bar. Each case presses Alt+letter for
real: with the hook leaving the key alone, the platform moves the focus or
presses the button, which shows the key really reached it; with the hook
taking it, nothing happens, and no character (WM_SYSCHAR on Windows, which
would beep at the menu bar) arrives either. These tests build windows and
post keys: run them in the VM or CI only."""
import sys

import pytest

wx = pytest.importorskip("wx")

from fake_env import pump  # noqa: E402
from thechatplace.ui import mac_a11y  # noqa: E402
from thechatplace.ui.a11y import set_accessible_name  # noqa: E402

#: A Mac has no access keys, and its CI runner may not let a test post keys.
real_alt_keys = pytest.mark.skipif(sys.platform == "darwin",
                                   reason="a Mac has no access keys")


class Probe(wx.Frame):
    """The main window's shape, with a key hook that takes Alt+``taken``."""

    def __init__(self):
        super().__init__(None, title="Window keys probe", size=(500, 400))
        root = wx.Panel(self)
        self.first = wx.ListBox(root, choices=["One", "Two"])
        self.list_label = wx.StaticText(root, label="&Zed list:")
        self.second = wx.ListBox(root, choices=["Three"])
        # As the main window names its lists: on Linux this also points the
        # label's mnemonic at the list's tree view, not its scroll pane (#786).
        set_accessible_name(self.first, "One list")
        set_accessible_name(self.second, "Zed list")
        reply = wx.Panel(root)
        box_label = wx.StaticText(reply, label="&Yours:")
        self.box = wx.TextCtrl(reply, value="draft", style=wx.TE_MULTILINE)
        self.button = wx.Button(reply, label="&Go")
        inner = wx.BoxSizer(wx.VERTICAL)
        for window in (box_label, self.box, self.button):
            inner.Add(window, 1, wx.EXPAND)
        reply.SetSizer(inner)
        sizer = wx.BoxSizer(wx.VERTICAL)
        for window in (self.first, self.list_label, self.second, reply):
            sizer.Add(window, 1, wx.EXPAND)
        root.SetSizer(sizer)
        bar = self.CreateStatusBar(1)
        self.part = wx.Button(bar, label="Status part")
        self.pressed = []
        self.chars = []
        self.hooked = []
        self.taken = set()
        self.button.Bind(wx.EVT_BUTTON, lambda e: self.pressed.append(1))
        for window in (self.first, self.second, self.box, self.button, self.part):
            window.Bind(wx.EVT_CHAR, self._on_char)
        self.Bind(wx.EVT_CHAR_HOOK, self._on_char_hook)

    def _on_char(self, event):
        if event.AltDown():
            self.chars.append(event.GetUnicodeKey())
        event.Skip()

    def _on_char_hook(self, event):
        char = event.GetUnicodeKey()
        if (event.AltDown() and not event.ControlDown() and char != wx.WXK_NONE
                and chr(char).lower() in self.taken):
            self.hooked.append(chr(char).lower())
            return  # taken: not skipped
        event.Skip()


@pytest.fixture
def probe(app):
    frame = Probe()
    frame.Show()
    frame.Raise()
    mac_a11y.activate_app()
    pump(lambda: False, timeout=0.3)
    yield frame
    frame.Destroy()
    pump(lambda: False, timeout=0.1)


def _press_alt(frame, start, letter):
    """Focus ``start``, wait until it has it, press Alt+``letter`` for real,
    and let the window take it in."""
    start.SetFocus()
    assert pump(lambda: wx.Window.FindFocus() is start), wx.Window.FindFocus()
    # From a timer in a running event loop, as test_ui_shift_enter.py found:
    # pumped by hand, Windows' timers never fired and no key was pressed.
    loop = wx.GUIEventLoop()
    pressed = []

    def press():
        wx.UIActionSimulator().Char(ord(letter.upper()), wx.MOD_ALT)
        pressed.append(1)
        wx.CallLater(400, loop.Exit)
    wx.CallLater(50, press)
    guard = wx.CallLater(10000, loop.Exit)
    try:
        loop.Run()
    finally:
        guard.Stop()
    assert pressed == [1]


@real_alt_keys
@pytest.mark.parametrize("start", ["first", "box", "button", "part"])
def test_left_alone_the_platform_moves_to_the_label_s_control(probe, start):
    """The baseline: the key reaches the platform's own handling from each
    place, so the next test's "nothing happened" means something. From the
    reply area and the status bar this is where the main window failed on
    Windows (#785, #870): the platform found nothing, and the test says so."""
    begin = getattr(probe, start)
    _press_alt(probe, begin, "z")
    moved = wx.Window.FindFocus() is probe.second
    if sys.platform == "win32" and start in ("box", "button", "part"):
        # Windows asks the innermost panel's dialog manager, or none for the
        # status bar: the label isn't found. This is why the app takes them.
        assert not moved
    else:
        assert moved, (start, wx.Window.FindFocus())


@real_alt_keys
@pytest.mark.parametrize("start", ["first", "second", "box", "button", "part"])
def test_taken_by_the_hook_the_platform_does_nothing(probe, start):
    """The hook takes Alt+Z and Alt+G: the focus stays, the button isn't
    pressed, and no Alt character arrives (on Windows, the WM_SYSCHAR that
    the dialog manager or the menu bar's beep would act on)."""
    probe.taken = {"z", "g"}
    begin = getattr(probe, start)
    for letter in ("z", "g"):
        _press_alt(probe, begin, letter)
        assert wx.Window.FindFocus() is begin, (start, letter, wx.Window.FindFocus())
    assert probe.hooked == ["z", "g"]
    assert probe.pressed == []
    assert probe.chars == []
    assert probe.box.GetValue() == "draft"


@real_alt_keys
def test_left_alone_the_platform_presses_the_button(probe):
    """The baseline for the button: Alt+G from inside its own panel presses it."""
    _press_alt(probe, probe.box, "g")
    assert pump(lambda: probe.pressed == [1])
