"""wx.ListCtrl in report mode: Windows' own list view (SysListView32), with
its own MSAA and UI Automation support (Explorer's, Task Manager's and the
Filter Sessions dialog's control, #872). On a Mac and on Linux wx has no
native list view: wx.ListCtrl is wx's generic one, drawn by wx, which has no
NSAccessibility or ATK support (measured in this prototype's CI tests).

Two ways of holding the rows:

- ``ListCtrlBacking``: the list view keeps each row's text and state. A row
  keeps its focus and selection when rows come or go above it, as an item of
  its own; its text is set with LVM_SETITEMTEXT.
- ``VirtualListCtrlBacking`` (``LC_VIRTUAL``, owner data): the list view asks
  for a row's text when it draws it or a screen reader asks
  (``OnGetItemText``). A row's text changes with no event at all, and the
  next question gets the new text; focus and selection are by number, so rows
  coming or going above yours mean moving them, which is reported.
"""
from __future__ import annotations

from typing import Optional, Sequence

import wx

from ..model import ListState, Plan, Row
from . import accessible
from .base import COLUMNS, IS_WINDOWS, QUIET_REWRITE, Backing, notify

BOTH = wx.LIST_STATE_FOCUSED | wx.LIST_STATE_SELECTED


class _ListCtrlBase(Backing):
    style = wx.LC_REPORT | wx.LC_SINGLE_SEL | wx.LC_NO_HEADER

    def _make(self, parent, cls=wx.ListCtrl):
        self.window = self.container = cls(parent, style=self.style)
        self.window.InsertColumn(0, "Rows")
        self.window.Bind(wx.EVT_SIZE, self._fit_column)
        self.acc = accessible.install(self.window, self)
        owner = self.owner
        self.window.Bind(wx.EVT_LIST_ITEM_FOCUSED, lambda e: (e.Skip(), owner._user_moved()))
        self.window.Bind(wx.EVT_KILL_FOCUS, lambda e: (e.Skip(), owner._user_moved(arrowed=False)))
        self.window.Bind(wx.EVT_LIST_ITEM_ACTIVATED, lambda e: owner._activated())

    def _fit_column(self, event):
        event.Skip()
        self.window.SetColumnWidth(0, max(self.window.GetClientSize().width, 1))

    def row_at(self, index: int) -> Optional[Row]:
        return self.rows[index] if 0 <= index < len(self.rows) else None

    def index_of(self, key) -> Optional[int]:
        return self.owner.index_of(key)

    def focus_index(self) -> Optional[int]:
        index = self.window.GetFocusedItem()
        return None if index < 0 or index >= len(self.rows) else index

    def selected_index(self) -> Optional[int]:
        index = self.window.GetFirstSelected()
        return None if index < 0 else index

    def row_visible(self, index: int) -> bool:
        return True

    def row_rect(self, index: int) -> wx.Rect:
        rect = self.window.GetItemRect(index)
        corner = self.window.ClientToScreen(rect.GetTopLeft())
        return wx.Rect(corner.x, corner.y, rect.width, rect.height)

    def _focus_row(self, row: Optional[int]) -> bool:
        """``row`` focused and selected; nothing if it already is. True if
        it moved (Windows reports focus on it)."""
        if row is None:
            return False
        lc = self.window
        if lc.GetFocusedItem() == row and lc.GetFirstSelected() == row:
            return False
        lc.SetItemState(row, BOTH, BOTH)
        lc.EnsureVisible(row)
        return True

    def set_state(self, state: ListState) -> None:
        super().set_state(state)
        self.window.SetName(state.label)


class ListCtrlBacking(_ListCtrlBase):
    name = "listctrl"
    title = "wx.ListCtrl report (Windows SysListView32)"
    caps = frozenset({COLUMNS})

    def __init__(self, parent, owner):
        super().__init__(parent, owner)
        self._make(parent)

    def fill(self, rows: Sequence[Row], focus: Optional[int]) -> None:
        lc = self.window
        self.rows = list(rows)
        lc.Freeze()
        try:
            lc.DeleteAllItems()
            for i, row in enumerate(self.rows):
                lc.InsertItem(i, row.text)
        finally:
            lc.Thaw()
        self._focus_row(focus)

    def apply(self, plan: Plan, announce_focused: bool, report_renumber: bool) -> None:
        lc = self.window
        if plan.kind == "reorder":
            # Refilled, then your row focused once. Rewriting the rows in
            # place reports a name change on every row, the focused one
            # included, with another chat's text (measured on CI): a screen
            # reader reading that is #853's wrong chat.
            self.fill(plan.rows, plan.focus)
            return
        for i in sorted(plan.removed, reverse=True):
            lc.DeleteItem(i)
        for i in plan.inserted:
            lc.InsertItem(i, plan.rows[i].text)
        self.rows = list(plan.rows)
        for i in plan.changed:
            if lc.GetItemText(i) != plan.rows[i].text:
                lc.SetItemText(i, plan.rows[i].text)
        moved = self._focus_row(plan.focus)
        if not moved and plan.focus_renumbered and report_renumber and self.has_focus():
            # P5: the row kept its focus as an item, but its child id changed.
            if self.acc is not None:
                self.acc.reported = plan.focus
            notify(lc, wx.ACC_EVENT_OBJECT_FOCUS, plan.focus + 1)


class _Virtual(wx.ListCtrl):
    def __init__(self, parent, style):
        super().__init__(parent, style=style | wx.LC_VIRTUAL)
        self.backing = None

    def OnGetItemText(self, item, column):
        row = self.backing.row_at(item) if self.backing else None
        return row.text if row is not None else ""


class VirtualListCtrlBacking(_ListCtrlBase):
    name = "listctrl-virtual"
    title = "wx.ListCtrl report, virtual (owner data)"
    caps = frozenset({COLUMNS, QUIET_REWRITE})

    def __init__(self, parent, owner):
        super().__init__(parent, owner)
        self._make(parent, lambda p, style: _Virtual(p, style))
        self.window.backing = self

    def fill(self, rows: Sequence[Row], focus: Optional[int]) -> None:
        self.rows = list(rows)
        self.window.SetItemCount(len(self.rows))
        self.window.Refresh()
        self._focus_row(focus)

    def apply(self, plan: Plan, announce_focused: bool, report_renumber: bool) -> None:
        lc = self.window
        count_changed = len(plan.rows) != len(self.rows)
        self.rows = list(plan.rows)
        if count_changed:
            lc.SetItemCount(len(self.rows))
        if plan.removed or plan.inserted or plan.kind == "reorder":
            lc.Refresh()
        else:
            for i in plan.changed:
                lc.RefreshItem(i)
        moved = self._focus_row(plan.focus)
        if (announce_focused and not moved and plan.focus is not None and self.has_focus()):
            # Asked to be read: one name change, as Windows' own list view
            # reports a changed item's text.
            notify(lc, wx.ACC_EVENT_OBJECT_NAMECHANGE, plan.focus + 1)


__all__ = ["ListCtrlBacking", "VirtualListCtrlBacking", "IS_WINDOWS"]
