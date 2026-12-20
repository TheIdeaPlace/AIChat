"""The one way the app puts text on the clipboard.

What an app copies should still be there after the app has gone: copy a
session link, quit, paste it. wx doesn't do that on its own. On Windows it
puts a promise of the text on the clipboard and takes the promise back when
the app exits, so anything copied was lost when The Chat Place quit, or
restarted for an update (0.6.7 bld12's acceptance test; 0.6.6 did the same).
``wx.TheClipboard.Flush()`` is what makes the text stay, and what it does
differs on each platform, so it's asked for here and nowhere else:

- Windows: ``OleFlushClipboard``, which hands Windows the text itself. Done
  with every copy, so a restart for an update, or a crash, keeps it too. If
  it fails (another program has the clipboard open just then) the text is
  still there to paste while the app runs: the copy itself worked.
- macOS: nothing to do. wx writes the text to the pasteboard as it's copied,
  and its ``Flush`` insists the clipboard is open.
- Linux: GTK hands the text to the desktop's clipboard manager and waits for
  it in an event loop of its own, for up to ten seconds if the manager
  doesn't answer. That isn't something to run inside every Copy, so it's
  done once, as the app quits (when GTK's own apps do it), and only if
  something was copied. With no clipboard manager it returns at once.
"""
from __future__ import annotations

import sys

import wx

#: Linux only: something was copied in this run and hasn't been handed to
#: the clipboard manager yet.
_owed = False


def copy_text(text: str) -> bool:
    """Put ``text`` on the clipboard, to stay there after the app quits.
    False if the clipboard couldn't be opened or wouldn't take it."""
    global _owed
    clipboard = wx.TheClipboard
    if not clipboard.Open():
        return False
    try:
        copied = bool(clipboard.SetData(wx.TextDataObject(text)))
    finally:
        clipboard.Close()
    if copied:
        if sys.platform == "win32":
            _flush(clipboard)
        elif sys.platform.startswith("linux"):
            _owed = True
    return copied


def keep_after_quit(window=None) -> None:
    """Called once as the app quits: what was copied stays on the clipboard
    (Linux; Windows did it at each copy and a Mac needs nothing).
    ``window``: the app's window, hidden first if there is a flush to do, so
    keys pressed while GTK waits on the clipboard manager don't reach a
    window whose chats are already closed."""
    global _owed
    if _owed:
        _owed = False
        if window is not None:
            window.Hide()
        _flush(wx.TheClipboard)


def _flush(clipboard) -> bool:
    """Whether the clipboard says it kept the text. After Close: GTK can
    only flush a closed clipboard, and on Windows Open and Close mean nothing
    to OLE's clipboard. Its answer isn't the copy's: the text is on the
    clipboard either way."""
    try:
        return bool(clipboard.Flush())
    except Exception:  # noqa: BLE001 - keeping it is a nicety, never a failed copy
        return False
