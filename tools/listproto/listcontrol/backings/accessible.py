"""The accessibles the Windows backings put over their native control (MSAA,
which UI Automation reads through its MSAA proxy for these controls).

- ``ListAccessible``: the list's own name, description, busy state and empty
  text; everything about the rows is left to Windows (child ids), except, with
  ``row_objects``, accFocus answers the focused row as an object, and a row's
  name is its text as last given (say-line while a change is held).
- ``RowAccessible``: one row as an object of its own, found by its key: what
  accFocus answers with ``row_objects``. accChild doesn't hand it out
  (bld05, see ``ListAccessible.GetChild``).

Asked from another process the way JAWS and NVDA ask, every answer must be a
string or a number: with None, wxPython can't build the answer and the screen
reader gets an error (0x80010105) instead of the row.
"""
from __future__ import annotations

from typing import Dict, Hashable, Optional

import wx

from .base import IS_WINDOWS

# MSAA states wx doesn't name.
STATE_BUSY = getattr(wx, "ACC_STATE_SYSTEM_BUSY", 0x800)


class ListAccessible(wx.Accessible):
    """The list's accessible. ``backing`` supplies the rows, the label and
    which row has focus; ``row_objects`` (backing 2) makes accFocus answer the
    focused row as an object and a row's name its given text. accChild leaves
    rows as child ids."""

    def __init__(self, window: wx.Window, backing, row_objects: bool = False,
                 focus_self: bool = False):
        super().__init__(window)
        self._backing = backing
        self._row_objects = row_objects
        #: accFocus answers "the list itself" while it has focus (#647), as
        #: the app's list boxes do now. Off: Windows' own answer.
        self._focus_self = focus_self
        self._objects: Dict[Hashable, RowAccessible] = {}
        #: The list is gone (its backing destroyed): row objects answer as gone.
        self.dead = False
        #: After rows above yours went or came with no focus event from
        #: Windows, the row the focus was reported on, as accFocus answers it,
        #: until the focus leaves the list or the caret moves (0.6.7 P5).
        self.reported: Optional[int] = None

    # -- the list -----------------------------------------------------------------

    def _window(self):
        window = self.GetWindow()
        return window if window else None

    def _has_focus(self) -> bool:
        window = self._window()
        return window is not None and wx.Window.FindFocus() is window

    def _empty(self) -> bool:
        return not self._backing.rows

    def _empty_row(self, child: int) -> bool:
        return child == 1 and self._empty()

    def GetName(self, childId):
        if not childId:
            return (wx.ACC_OK, self._backing.state.label)
        if self._empty_row(childId):
            state = self._backing.state
            return (wx.ACC_OK, state.busy_text or state.empty_text)
        if self._row_objects:
            # The row's text as last given, so say-line is right while a
            # change to the row you're on is held on screen (as the row
            # objects answered before bld05; see GetChild).
            row = self._backing.row_at(childId - 1)
            if row is not None:
                given = self._backing.owner.row(row.key)
                return (wx.ACC_OK, given.text if given is not None else row.text)
        return (wx.ACC_NOT_IMPLEMENTED, "")

    def GetDescription(self, childId):
        if not childId:
            if self._backing.description():
                return (wx.ACC_OK, self._backing.description())
            return (wx.ACC_NOT_IMPLEMENTED, "")
        row = self._backing.row_at(childId - 1)
        if row is not None and row.description:
            return (wx.ACC_OK, row.description)
        return (wx.ACC_NOT_IMPLEMENTED, "")

    def GetRole(self, childId):
        if self._empty_row(childId):
            return (wx.ACC_OK, wx.ROLE_SYSTEM_LISTITEM)
        return (wx.ACC_NOT_IMPLEMENTED, wx.ROLE_NONE)

    def GetState(self, childId):
        if self._empty_row(childId):
            return (wx.ACC_OK, wx.ACC_STATE_SYSTEM_FOCUSED if self._has_focus() else 0)
        if not childId and self._backing.state.busy_text:
            state = wx.ACC_STATE_SYSTEM_FOCUSABLE | STATE_BUSY
            if self._has_focus():
                state |= wx.ACC_STATE_SYSTEM_FOCUSED
            return (wx.ACC_OK, state)
        return (wx.ACC_NOT_IMPLEMENTED, 0)

    def GetLocation(self, elementId):
        if self._empty_row(elementId):
            return (wx.ACC_OK, self._window().GetScreenRect())
        return (wx.ACC_NOT_IMPLEMENTED, wx.Rect())

    def GetChild(self, childId):
        """Rows are Windows' own simple children (child ids), never objects
        (bld05). A screen reader holding a row as an object of its own can't
        tell a new row at the same child id from the one it holds: NVDA
        takes a focus report on a reused child id as a repeat of the object
        it has, unless what it holds is a simple child, "as a childID could
        be reused if an element was deleted" (NVDA's
        IAccessible.isDuplicateIAccessibleEvent). With row objects, the row
        taking your row's place, and your row's new child id after rows went
        above it, were dropped (bld04's and bld01's acceptance tests)."""
        return (wx.ACC_NOT_IMPLEMENTED, None)

    def GetFocus(self):
        """Who has focus, as accFocus answers it.

        - The list itself while it has focus, so a screen reader arriving reads
          the row once, from the row's own focus event (#616, #647). Not with
          ``row_objects``: then the focused row, as an object.
        - The row reported after a renumbering (P5), until the caret moves.

        wxPython takes (status, child id, child accessible)."""
        if not self._has_focus():
            self.reported = None  # the focus left: arriving again is #647's case
            return (wx.ACC_NOT_IMPLEMENTED, 0, None)
        index = self._backing.focus_index()
        if self._row_objects and index is not None and not self._empty():
            # The focused row, as an object of its own: so a screen reader
            # reads the row after a menu closes (#800), without following a
            # child id here to the row the list box then reports again (bld05:
            # answered as a child id, NVDA read the row twice on arriving and
            # after a dialog). Rows asked by child id are simple (GetChild).
            row = self._backing.row_at(index)
            if row is not None:
                return (wx.ACC_OK, 0, self.row_object(row.key))
        if self.reported is not None and index == self.reported:
            return (wx.ACC_OK, index + 1, None)
        self.reported = None
        if self._focus_self:
            return (wx.ACC_OK, 0, self)
        return (wx.ACC_NOT_IMPLEMENTED, 0, None)  # Windows' own answer: the row

    # -- rows as objects ------------------------------------------------------------

    def row_object(self, key: Hashable) -> "RowAccessible":
        found = self._objects.get(key)
        if found is None:
            found = self._objects[key] = RowAccessible(self, key)
        return found

    def renew(self, key: Hashable) -> None:
        """The row for ``key`` was re-created (Windows' list box rewrites a row
        by deleting and inserting it): the next question gets a new object,
        as Windows' own list box gives a new row. Kept, NVDA took the rewritten
        row for the one it had and said nothing (bld02's acceptance test,
        step 6). Not for an announced rewrite: that keeps its object and is
        told as a name change, since a new one left NVDA's say-line reading
        "blank" (bld03's step 6, the owner's decision after it)."""
        self._objects.pop(key, None)

    def forget_rows(self, keys) -> None:
        """Row objects for keys no longer shown are let go. One a screen
        reader still holds answers as gone (wx marks it so)."""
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
        if self._parent.dead:
            return None
        try:
            return self._parent._backing.index_of(self._key)
        except RuntimeError:  # its window is gone
            return None

    def _row(self):
        index = self._index()
        return None if index is None else self._parent._backing.row_at(index)

    def GetName(self, childId):
        """The row's text as last given, so say-line is right while a
        change to the row you're on is held on screen (Windows' list box
        can't rewrite it without reporting focus). Only then does the name
        differ from the text shown, which catches up when you leave the row
        (an open question for the owner, dev-notes/list-control.md)."""
        row = self._row()
        if row is None:
            return (wx.ACC_OK, "")
        given = self._parent._backing.owner.row(self._key)
        return (wx.ACC_OK, given.text if given is not None else row.text)

    def GetDescription(self, childId):
        row = self._row()
        if row is not None and row.description:
            return (wx.ACC_OK, row.description)
        return (wx.ACC_OK, "")

    def GetRole(self, childId):
        return (wx.ACC_OK, wx.ROLE_SYSTEM_LISTITEM)

    def GetValue(self, childId):
        """Empty, as Windows' list box answers for its rows (bld02's
        acceptance test: not implemented here, where Windows' own answers)."""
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
        index = self._index()
        if index is None:
            return wx.ACC_FAIL
        wx.CallAfter(self._parent._backing.owner._activated)
        return wx.ACC_OK

    def GetFocus(self):
        backing = self._parent._backing
        if self._parent._has_focus() and backing.focus_index() == self._index():
            return (wx.ACC_OK, 0, self)
        return (wx.ACC_FALSE, 0, None)


def install(window: wx.Window, backing, row_objects: bool = False,
            focus_self: bool = False) -> Optional[ListAccessible]:
    """``window``'s ListAccessible, on Windows; None elsewhere."""
    if not IS_WINDOWS:
        return None
    try:
        accessible = ListAccessible(window, backing, row_objects, focus_self)
        window.SetAccessible(accessible)
    except (NotImplementedError, AttributeError):
        return None
    window._proto_accessible = accessible  # kept alive
    return accessible


__all__ = ["ListAccessible", "RowAccessible", "install", "STATE_BUSY"]
