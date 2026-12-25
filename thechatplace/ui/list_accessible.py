"""The MSAA accessible over the one list control's list box on Windows
(``list_control``, dev-notes/list-control.md, #876). UI Automation reads a list
box through its MSAA proxy, so this is what Narrator gets too.

- ``ListAccessible``: the list's own name (its label), description, busy state
  and empty text. Rows are Windows' own simple children (child ids): accChild
  never hands out a row object (see ``GetChild``). accFocus answers the focused
  row as an object of its own (``RowAccessible``), so a screen reader reads the
  row after a menu closes (#800, #854), and a row's name is its text as last
  given, so say-line is right while a change to the row you're on is held on
  screen.
- ``RowAccessible``: one row, found by key, what accFocus answers.

This is the prototype's backing 2 ("the list box with rows as objects"), as
approved by ear in bld05.

Asked from another process the way JAWS and NVDA ask, every answer must be a
string or a number: with None, wxPython can't build the answer and the screen
reader gets an error (0x80010105) instead of the row. And an answer must never
raise: the list box can be gone (its dialog closed) while a screen reader
still holds a row, so every answer checks ``dead`` first.
"""
from __future__ import annotations

import time
from typing import Dict, Hashable, Optional

import wx

#: MSAA's busy state, which wx doesn't name.
STATE_BUSY = getattr(wx, "ACC_STATE_SYSTEM_BUSY", 0x800)

#: A screen reader that has asked nothing about the list for this long is done
#: with it. NVDA's longest pause on its way to the row was 0.13 seconds.
QUIET_S = 0.25

#: How long the empty row still answers as it did, for a screen reader that was
#: told of it and hasn't read it yet, once the list has rows (``keep_empty_row``).
#: NVDA took 5.1 to 6.8 seconds in the test VM (0.6.9 bld04).
EMPTY_KEPT_S = 15.0


def _say(text):
    import os
    with open(os.path.join(os.environ.get("GITHUB_WORKSPACE", "."), "hold.log"), "a") as f:
        f.write(f"{time.monotonic():.3f} {text}\n")


def _hold_up(acc):
    """NVDA stopped for three seconds, once for each arrival."""
    if getattr(acc, "_held_at", None) == acc._told_token:
        return
    acc._held_at = acc._told_token
    import ctypes, subprocess, threading
    global _PID
    if _PID is None:
        out = subprocess.run(["tasklist", "/fi", "imagename eq nvda.exe", "/fo", "csv", "/nh"],
                             capture_output=True, text=True).stdout
        _PID = int(out.split('","')[1])
    k, nt = ctypes.WinDLL("kernel32"), ctypes.WinDLL("ntdll")
    k.OpenProcess.restype = ctypes.c_void_p
    handle = ctypes.c_void_p(k.OpenProcess(0x0800, False, _PID))
    _say(f"SUSPEND {_PID} {handle} {nt.NtSuspendProcess(handle) & 0xffffffff:x}")
    threading.Timer(3, lambda: _say(f"RESUME {nt.NtResumeProcess(handle)}")).start()


_PID = None


class ListAccessible(wx.Accessible):
    """The list's accessible. ``backing`` (``list_control._ListBox``) supplies
    the rows, the label and which row has focus."""

    def __init__(self, window: wx.Window, backing):
        super().__init__(window)
        self._backing = backing
        self._objects: Dict[Hashable, RowAccessible] = {}
        #: The list box is gone: every answer says so, and asks nothing of it.
        self.dead = False
        self.arrived()

    # -- the empty row being read (``arrival``) --------------------------------------

    def arrived(self) -> None:
        """The focus has just come into the list."""
        _say("ARRIVED")
        self._asked_at: Optional[float] = None
        self._empty_read = False
        #: Windows reports focus on the empty row as you come into it.
        self._told_empty = self._empty()
        self._told_token = object()
        #: What the empty row still says, and until when (``keep_empty_row``).
        self._kept_text = ""
        self._kept_until = 0.0

    def unread(self) -> bool:
        """A screen reader is asking about the list and hasn't read its empty
        row yet. NVDA asks the row's name as the focus arrives, then reads
        whatever is round the list, a new dialog say, and asks the name again
        as it speaks the row, then its description, which it asks for nothing
        else (measured on CI, #861). For one that never asks that, it's done
        once it has asked nothing for ``QUIET_S``."""
        return (not self._empty_read and self._asked_at is not None
                and time.monotonic() - self._asked_at < QUIET_S)

    def was_read(self) -> bool:
        """A screen reader has read the empty row since the focus came."""
        return self._empty_read

    def keep_empty_row(self, text: str) -> None:
        """The list you came into empty is getting rows, and not the first is
        to be yours. If nothing has read the empty row (``text``) yet, child 1
        goes on answering as that row until it's read, or you move there. A
        screen reader held up between being told of it and reading it otherwise
        found the first row there, and read a long chat's first message before
        the one you're on."""
        _say("FILLED")
        self._kept_text = text if self._told_empty and not self._empty_read else ""
        self._kept_until = time.monotonic() + EMPTY_KEPT_S
        self._told_empty = False

    def _kept(self) -> bool:
        import os
        if os.environ.get("TCP_FIX") == "old":
            return False
        return bool(self._kept_text and not self._empty_read
                    and time.monotonic() < self._kept_until and self._alive()
                    and self._backing.focus_index() != 0)

    # -- the list -----------------------------------------------------------------

    def _alive(self) -> bool:
        return not self.dead and bool(self._backing.window)

    def _has_focus(self) -> bool:
        return self._alive() and wx.Window.FindFocus() is self._backing.window

    def _empty(self) -> bool:
        return not self._backing.rows

    def _empty_row(self, child: int) -> bool:
        """Child 1 of an empty list: Windows' list box reports focus on it, and
        says it has focus, though it isn't there (#621, #648). It answers as a
        list item named the list's busy or empty text."""
        return child == 1 and (self._empty() or self._kept())

    def GetName(self, childId):
        self._asked_at = time.monotonic()
        if self._backing.state.label.startswith("Messages in Visual"):
            _say(f"GetName {childId} empty={self._empty()} busy={bool(self._backing.state.busy_text)} kept={self._kept()} caret={self._backing.focus_index()}")
        if self.dead:
            return (wx.ACC_OK, "")
        if not childId:
            return (wx.ACC_OK, self._backing.state.label)
        if self._empty_row(childId):
            state = self._backing.state
            if state.busy_text and self._empty():
                _hold_up(self)
            return (wx.ACC_OK, state.busy_text or state.empty_text if self._empty()
                    else self._kept_text)
        row = self._backing.row_at(childId - 1)
        if row is not None:
            # The row's text as last given: while a change to the row you're on
            # is held on screen, say-line still gets it as it is now.
            return (wx.ACC_OK, self._backing.given_text(row))
        return (wx.ACC_NOT_IMPLEMENTED, "")

    def GetDescription(self, childId):
        self._asked_at = time.monotonic()
        if self._backing.state.label.startswith("Messages in Visual"):
            _say(f"GetDescription {childId} empty={self._empty()} busy={bool(self._backing.state.busy_text)} kept={self._kept()} caret={self._backing.focus_index()}")
        if self.dead:
            return (wx.ACC_NOT_IMPLEMENTED, "")
        if self._empty_row(childId):
            self._empty_read = True
            return (wx.ACC_NOT_IMPLEMENTED, "")
        if not childId:
            # Not the busy text: the empty row says it (``_empty_row``), and
            # NVDA read both as you came into a list that was loading.
            text = self._backing.state.description
            return (wx.ACC_OK, text) if text else (wx.ACC_NOT_IMPLEMENTED, "")
        row = self._backing.row_at(childId - 1)
        if row is not None and row.description:
            return (wx.ACC_OK, row.description)
        return (wx.ACC_NOT_IMPLEMENTED, "")

    def GetRole(self, childId):
        self._asked_at = time.monotonic()
        if self._backing.state.label.startswith("Messages in Visual"):
            _say(f"GetRole {childId} empty={self._empty()} busy={bool(self._backing.state.busy_text)} kept={self._kept()} caret={self._backing.focus_index()}")
        if not self.dead and self._empty_row(childId):
            return (wx.ACC_OK, wx.ROLE_SYSTEM_LISTITEM)
        return (wx.ACC_NOT_IMPLEMENTED, wx.ROLE_NONE)

    def GetState(self, childId):
        self._asked_at = time.monotonic()
        if self._backing.state.label.startswith("Messages in Visual"):
            _say(f"GetState {childId} empty={self._empty()} busy={bool(self._backing.state.busy_text)} kept={self._kept()} caret={self._backing.focus_index()}")
        if self.dead:
            return (wx.ACC_NOT_IMPLEMENTED, 0)
        if self._empty_row(childId):
            return (wx.ACC_OK, wx.ACC_STATE_SYSTEM_FOCUSED if self._has_focus() else 0)
        if not childId and self._backing.state.busy_text:
            state = wx.ACC_STATE_SYSTEM_FOCUSABLE | STATE_BUSY
            if self._has_focus():
                state |= wx.ACC_STATE_SYSTEM_FOCUSED
            return (wx.ACC_OK, state)
        return (wx.ACC_NOT_IMPLEMENTED, 0)

    def GetLocation(self, elementId):
        if not self.dead and self._empty_row(elementId) and self._alive():
            return (wx.ACC_OK, self._backing.window.GetScreenRect())
        return (wx.ACC_NOT_IMPLEMENTED, wx.Rect())

    def GetChild(self, childId):
        """Rows are Windows' own simple children (child ids), never objects
        (bld05). A screen reader holding a row as an object of its own can't
        tell a new row at the same child id from the one it holds: NVDA takes
        a focus report on a reused child id as a repeat of the object it has,
        unless what it holds is a simple child, "as a childID could be reused
        if an element was deleted" (NVDA's IAccessible.isDuplicateIAccessibleEvent).
        With row objects here, the row taking your row's place, and your row's
        new child id after rows went above it, weren't read."""
        return (wx.ACC_NOT_IMPLEMENTED, None)

    def GetFocus(self):
        """Who has focus, as accFocus answers it. wxPython takes (status,
        child id, child accessible).

        - The focused row, as an object of its own: a screen reader reads the
          row after a menu closes (#800), without following a child id here to
          the row the list box then reports again (answered as a child id,
          NVDA read the row twice on arriving and after a dialog, bld05).
        - An empty list: the list itself. Windows' own answer is row 1, which
          isn't there, and Windows also reports focus on that row, which is
          what reads the empty or busy text (``_empty_row``): answered here
          too, NVDA read it twice."""
        if not self._has_focus():
            return (wx.ACC_NOT_IMPLEMENTED, 0, None)
        if self._empty():
            return (wx.ACC_OK, 0, self)
        index = self._backing.focus_index()
        if index is not None:
            row = self._backing.row_at(index)
            if row is not None:
                return (wx.ACC_OK, 0, self.row_object(row.key))
        return (wx.ACC_NOT_IMPLEMENTED, 0, None)

    # -- rows as objects ------------------------------------------------------------

    def row_object(self, key: Hashable) -> "RowAccessible":
        found = self._objects.get(key)
        if found is None:
            found = self._objects[key] = RowAccessible(self, key)
        return found

    def renew(self, key: Hashable) -> None:
        """The row for ``key`` was re-created (Windows' list box rewrites a row
        by deleting and inserting it): the next question gets a new object, as
        Windows' own list box gives a new row. Kept, NVDA took the rewritten
        row for the one it had and said nothing (bld02, step 6). Not for an
        announced rewrite, which keeps its object and is told as a name change
        (a new one left NVDA's say-line reading "blank", bld03)."""
        self._objects.pop(key, None)

    def forget_rows(self, keys) -> None:
        """Row objects for keys no longer shown are let go. One a screen
        reader still holds answers as gone."""
        keep = set(keys)
        for key in [k for k in self._objects if k not in keep]:
            del self._objects[key]


class RowAccessible(wx.Accessible):
    """One row, by key. Every answer looks the key up now, so it follows the
    row wherever it is, and says unavailable once it's gone."""

    def __init__(self, parent: ListAccessible, key: Hashable):
        super().__init__(None)
        self._parent = parent
        self._key = key

    def _index(self) -> Optional[int]:
        if not self._parent._alive():
            return None
        return self._parent._backing.index_of(self._key)

    def _row(self):
        index = self._index()
        return None if index is None else self._parent._backing.row_at(index)

    def GetName(self, childId):
        """The row's text as last given (see ``ListAccessible.GetName``)."""
        row = self._row()
        return (wx.ACC_OK, "" if row is None else self._parent._backing.given_text(row))

    def GetDescription(self, childId):
        row = self._row()
        return (wx.ACC_OK, row.description if row is not None else "")

    def GetRole(self, childId):
        return (wx.ACC_OK, wx.ROLE_SYSTEM_LISTITEM)

    def GetValue(self, childId):
        """Empty, as Windows' list box answers for its rows."""
        return (wx.ACC_OK, "")

    def GetState(self, childId):
        index = self._index()
        if index is None:
            return (wx.ACC_OK, wx.ACC_STATE_SYSTEM_UNAVAILABLE)
        state = wx.ACC_STATE_SYSTEM_SELECTABLE | wx.ACC_STATE_SYSTEM_FOCUSABLE
        backing = self._parent._backing
        if backing.selected_index() == index:
            state |= wx.ACC_STATE_SYSTEM_SELECTED
        if backing.focus_index() == index and self._parent._has_focus():
            state |= wx.ACC_STATE_SYSTEM_FOCUSED
        if not backing.row_visible(index):
            state |= wx.ACC_STATE_SYSTEM_INVISIBLE | wx.ACC_STATE_SYSTEM_OFFSCREEN
        return (wx.ACC_OK, state)

    def GetLocation(self, elementId):
        index = self._index()
        if index is None:
            return (wx.ACC_FAIL, wx.Rect())
        return (wx.ACC_OK, self._parent._backing.row_rect(index))

    def GetParent(self):
        return (wx.ACC_OK, self._parent)

    def GetChildCount(self):
        return (wx.ACC_OK, 0)

    def GetChild(self, childId):
        if not childId:
            return (wx.ACC_OK, self)
        return (wx.ACC_INVALID_ARG, None)

    def GetDefaultAction(self, childId):
        return (wx.ACC_OK, "Double Click")

    def DoDefaultAction(self, childId):
        """What a double click on this row does, whichever row has the focus.
        Failed, not done, where the list does nothing with it."""
        if self._index() is None or not self._parent._backing.activates():
            return wx.ACC_FAIL
        backing = self._parent._backing
        wx.CallAfter(backing.activate_if_alive, self._key)
        return wx.ACC_OK

    def GetFocus(self):
        if self._parent._has_focus() and self._parent._backing.focus_index() == self._index():
            return (wx.ACC_OK, 0, self)
        return (wx.ACC_FALSE, 0, None)


def install(window: wx.Window, backing) -> Optional[ListAccessible]:
    """``window``'s ListAccessible, on Windows; None elsewhere, or where wx
    has no accessibles."""
    if wx.Platform != "__WXMSW__":
        return None
    try:
        accessible = ListAccessible(window, backing)
        window.SetAccessible(accessible)
    except (NotImplementedError, AttributeError):
        return None
    # Kept alive, and where a11y's tie_label finds the list's name (#616).
    window._hub_accessible = accessible
    return accessible


__all__ = ["ListAccessible", "RowAccessible", "install", "STATE_BUSY"]
