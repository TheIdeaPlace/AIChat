"""Pasting console output into a message box as a code block (#701): the
window side of console_paste, shared by the reply box and New Session's
First message box."""
from __future__ import annotations

import wx

from .. import codeblocks, console_paste
from ..ui_text import typed_text


def clipboard_text() -> str:
    """The clipboard's text, or "" (tests replace this, as fake_env does)."""
    if not wx.TheClipboard.Open():
        return ""
    try:
        if not wx.TheClipboard.IsSupported(wx.DataFormat(wx.DF_UNICODETEXT)):
            return ""
        data = wx.TextDataObject()
        return data.GetText() if wx.TheClipboard.GetData(data) else ""
    finally:
        wx.TheClipboard.Close()


def paste_console_as_code(box: wx.TextCtrl, feedback) -> bool:
    """Put the clipboard's console output into ``box`` as a code block, in
    place of any selection, on lines of its own. True if it did; False
    leaves the paste to the box, as usual."""
    text = clipboard_text()
    if not console_paste.is_console(text):
        return False
    start, end = box.GetSelection()
    # Read as you'd read them: Shift+Enter leaves a vertical tab in a rich
    # box (TypingBox), which is a line break.
    before = typed_text(box.GetRange(0, start))
    after = typed_text(box.GetRange(end, box.GetLastPosition()))
    # Read as the app reads code blocks everywhere else (codeblocks).
    if codeblocks.ends_in_open_block(before):
        return False  # inside a code block you typed: its fence would close it
    block = console_paste.as_code_block(text)
    # The fences need lines of their own, and what you type next goes
    # after the block, not inside it. One edit, over any selection, as a
    # native paste is, so one Ctrl+Z undoes it.
    inserted = (("\n" if before and not before.endswith("\n") else "") + block
                + ("" if after.startswith("\n") else "\n"))
    box.Replace(start, end, inserted)
    # Below the closing fence, past the line break that ends it, whether it
    # was there already or just added: typing on the fence's line would
    # spoil it, and the block would run on to the end of the message. From
    # where the box left the caret, in its own positions: Windows' rich box
    # and a Mac's count an emoji as two, not one as Python does.
    if after.startswith("\n"):
        box.SetInsertionPoint(box.GetInsertionPoint() + 1)
    lines = console_paste.line_count(block)
    feedback(f"Pasted console output as a code block, {lines} line{'s' if lines != 1 else ''}.")
    return True
