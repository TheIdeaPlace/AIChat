"""The box a message, a prompt or a setting is typed in: a multi-line rich
edit box whose text, as the app reads it, has a line break wherever a line
was started (#841).

Every editable rich box is one of these (tests/test_typed_text.py checks
there's no other). Read-only rich boxes are left as they are: the app put
their text in. Plain multi-line boxes (the Answer dialog's) never had the
vertical tab.
"""
from __future__ import annotations

import wx

from ..ui_text import typed_text


class TypingBox(wx.TextCtrl):
    """A ``wx.TextCtrl`` that is always ``TE_MULTILINE | TE_RICH2``.

    Rich (RICHEDIT50W on Windows) on purpose: checked in the vmtest VM
    (wxPython 4.3.1), a plain multi-line EDIT reports its contents as its
    accessible name, while a rich edit box takes its name from the label
    before it.

    Shift+Enter in a rich edit box starts the line with a vertical tab
    (``"\\v"``), not a line break, so the text is read through ``typed_text``:
    ``GetValue`` (and ``Value``) and ``GetStringSelection`` (and
    ``StringSelection``) give a line break there. Nothing in the box itself
    changes: what Enter and Shift+Enter do, the caret, and what a screen
    reader is given (``a11y._TextBoxAccessible`` reads ``raw_value``) are
    Windows' own. The replacement is one character for one, so a position the
    box reports (the caret, a selection, ``GetLastPosition``) is the same in
    the text read.

    ``GetRange`` and ``GetLineText`` are left as wx's: anything that reads
    them passes the text through ``typed_text`` itself (``ui/paste.py``
    does), and wxMSW builds a rich box's whole text from ``GetRange``, which C++
    could call on an override here and so hand ``raw_value`` (and a screen
    reader) the changed text.

    Text put in (``SetValue``, ``ChangeValue``, ``WriteText``) is the box's
    own as ever. Text read and put back (a draft, a queued message given
    back) has a paragraph break where Shift+Enter was, which reads the same;
    an older draft that still has a vertical tab shows as the line it was,
    and reads as a line break."""

    def __init__(self, parent, value: str = "", style: int = 0, **kwargs):
        super().__init__(parent, value=value, style=style | wx.TE_MULTILINE | wx.TE_RICH2,
                         **kwargs)

    def raw_value(self) -> str:
        """The box's text as the control has it, vertical tabs and all: what
        a screen reader is given, as for Windows' own box."""
        return wx.TextCtrl.GetValue(self)

    def GetValue(self):
        return typed_text(wx.TextCtrl.GetValue(self))

    def GetStringSelection(self):
        return typed_text(wx.TextCtrl.GetStringSelection(self))

    Value = property(GetValue, wx.TextCtrl.SetValue)
    StringSelection = property(GetStringSelection)
