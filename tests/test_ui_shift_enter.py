"""Shift+Enter in a box you type in, with real keys (#841): what's sent or
saved has a line break there. A Windows rich edit box starts the line with a
vertical tab ("\\v") instead, and that went to the chat. These tests build
windows and post keys: run them in the VM or CI only."""
import sys

import pytest

wx = pytest.importorskip("wx")

from test_ui_hidden import env, fake_runner, frame, select  # noqa: F401,E402
from fake_env import pump  # noqa: E402
from thechatplace.ui import mac_a11y  # noqa: E402

#: A Mac's CI runner may not let a test post keys (that needs Accessibility
#: permission), and a Mac's box never had the vertical tab.
real_keys = pytest.mark.skipif(sys.platform == "darwin",
                               reason="a Mac's CI runner may not let a test post keys")


def raw(box):
    """The box's own text, vertical tabs and all, to wait on: what arrived."""
    return wx.TextCtrl.GetValue(box)


def shown(frame):
    frame.Show()
    frame.Raise()
    mac_a11y.activate_app()
    pump(lambda: False, timeout=0.2)


#: Type, Shift+Enter, type: (what to wait for, given the box; the key then
#: pressed). Each key only once the last has arrived, so a slow machine is
#: waited for rather than guessed at.
def typing_steps(box):
    return [
        (lambda: wx.Window.FindFocus() is box, (ord("A"), 0)),
        (lambda: len(raw(box)) == 1, (wx.WXK_RETURN, wx.MOD_SHIFT)),
        (lambda: len(raw(box)) == 2, (ord("B"), 0)),
    ]


@real_keys
def test_shift_enter_in_the_reply_box_sends_a_line_break(frame, env, fake_runner):
    shown(frame)
    select(frame, "Hub probe")
    frame.on_open_session()
    box = frame.reply_text
    box.SetFocus()
    keys = wx.UIActionSimulator()
    for ready, (key, modifiers) in typing_steps(box):
        assert pump(ready), (raw(box), wx.Window.FindFocus())
        keys.Char(key, modifiers)
    assert pump(lambda: len(raw(box)) == 3), repr(raw(box))
    if sys.platform == "win32":
        # Shift arrived, and the box has its own character, as typed by hand;
        # a screen reader is still given it, as by Windows' own box.
        assert raw(box).lower() == "a\vb"
        assert box.GetAccessible().GetValue(0) == (wx.ACC_OK, raw(box))
    # What's read out of the box, and so sent and kept as a draft.
    assert box.GetValue().lower() == "a\nb"
    frame.on_send()
    runner = fake_runner.instances[-1]
    assert runner.prompt.lower() == "a\nb"
    assert "\v" not in env["feedback"][-1]


@real_keys
def test_shift_enter_in_a_prompts_text_saves_a_line_break(frame):
    """New Prompt's Text, saved with Ctrl+Enter, as a dialog's box stands for
    the rest: each is the same kind of box."""
    from thechatplace.ui.dialogs import PromptEditDialog
    shown(frame)
    dialog = PromptEditDialog(frame, "New Prompt", name="Two lines", focus_name=False)
    steps = typing_steps(dialog.text) + [
        (lambda: len(raw(dialog.text)) == 3, (wx.WXK_RETURN, wx.MOD_CONTROL))]
    keys = wx.UIActionSimulator()
    seen = {}

    def run(tries=200):
        if seen.get("over"):
            return
        ready, (key, modifiers) = steps[0]
        if not ready():
            if not tries:
                seen["stuck"] = (len(steps), raw(dialog.text), wx.Window.FindFocus())
                dialog.EndModal(wx.ID_ABORT)  # nothing more is pressed
            else:
                wx.CallLater(25, run, tries - 1)
            return
        steps.pop(0)
        keys.Char(key, modifiers)
        if steps:
            wx.CallLater(50, run)
    wx.CallLater(50, run)
    guard = wx.CallLater(30000, lambda: dialog.EndModal(wx.ID_ABORT))
    try:
        result = dialog.ShowModal()
        values, typed = dialog.values(), raw(dialog.text)
    finally:
        seen["over"] = True
        guard.Stop()
        dialog.Destroy()
    assert "stuck" not in seen, seen
    assert not steps and result == wx.ID_OK
    if sys.platform == "win32":
        assert typed.lower() == "a\vb"  # Shift arrived: the box's own character
    assert (values[0], values[1].lower()) == ("Two lines", "a\nb")
