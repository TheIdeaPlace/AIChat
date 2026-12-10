"""wx.dataview.DataViewCtrl with a list model: the control behind
wx.dataview.DataViewListCtrl, with the prototype's rows as its model instead
of DataViewListCtrl's store, so a row's text can change with or without
telling the control.

Native on a Mac (NSOutlineView) and Linux (GtkTreeView). On Windows it's
wx's generic data view, drawn by wx, whose MSAA support is wx's own
(wxDataViewCtrlAccessible, wx 3.1.1 and later): it reports focus, selection,
name changes, rows added and removed, through the control's window. UI
Automation reads it through the MSAA proxy.

A row's text changed quietly is just redrawn: the next question about it gets
the new text (``GetValueByRow``). Told to the model (``RowChanged``), wx
reports a name change.
"""
from __future__ import annotations

from typing import Optional, Sequence

import wx
import wx.dataview as dv

from ..model import ListState, Plan, Row
from .base import COLUMNS, IS_MAC, IS_WINDOWS, QUIET_REWRITE, Backing, gtk_a11y, mac_a11y, notify


class _Model(dv.DataViewIndexListModel):
    def __init__(self, backing):
        super().__init__(0)
        self.backing = backing

    def GetColumnCount(self):
        return 1

    def GetColumnType(self, col):
        return "string"

    def GetValueByRow(self, row, col):
        rows = self.backing.rows
        return rows[row].text if 0 <= row < len(rows) else ""

    def SetValueByRow(self, value, row, col):
        return False

    def GetAttrByRow(self, row, col, attr):
        return False


class DataViewBacking(Backing):
    name = "dataview"
    title = "wx.dataview.DataViewCtrl, list model (generic on Windows)"
    caps = frozenset({COLUMNS, QUIET_REWRITE})

    def __init__(self, parent, owner):
        super().__init__(parent, owner)
        self.container = dv.DataViewCtrl(parent, style=dv.DV_SINGLE | dv.DV_NO_HEADER)
        self.model = _Model(self)
        self.container.AssociateModel(self.model)
        self.model.DecRef()  # the control holds it now; the Python reference is ours
        self.column = self.container.AppendTextColumn("Rows", 0, width=600)
        # What gets the keyboard: the control's main window on Windows and
        # Linux (wx's generic, and GTK's tree view), the control on a Mac.
        main = self.container.GetMainWindow() if hasattr(self.container, "GetMainWindow") else None
        self.window = main or self.container
        self.container.Bind(dv.EVT_DATAVIEW_SELECTION_CHANGED, lambda e: (e.Skip(), owner._user_moved()))
        self.window.Bind(wx.EVT_KILL_FOCUS, lambda e: (e.Skip(), owner._user_moved()))
        self.container.Bind(dv.EVT_DATAVIEW_ITEM_ACTIVATED, lambda e: owner._activated())

    def row_at(self, index: int) -> Optional[Row]:
        return self.rows[index] if 0 <= index < len(self.rows) else None

    def index_of(self, key) -> Optional[int]:
        return self.owner.index_of(key)

    def _row_of(self, item) -> Optional[int]:
        if not item or not item.IsOk():
            return None
        row = self.model.GetRow(item)
        return row if 0 <= row < len(self.rows) else None

    def focus_index(self) -> Optional[int]:
        return self._row_of(self.container.GetCurrentItem())

    def selected_index(self) -> Optional[int]:
        return self._row_of(self.container.GetSelection())

    def row_visible(self, index: int) -> bool:
        return True

    def row_rect(self, index: int) -> wx.Rect:
        rect = self.container.GetItemRect(self.model.GetItem(index))
        corner = self.window.ClientToScreen(rect.GetTopLeft())
        return wx.Rect(corner.x, corner.y, rect.width, rect.height)

    def _focus_row(self, row: Optional[int]) -> bool:
        if row is None:
            return False
        if self.focus_index() == row and self.selected_index() == row:
            return False
        item = self.model.GetItem(row)
        self.container.Select(item)
        self.container.SetCurrentItem(item)
        self.container.EnsureVisible(item)
        return True

    def fill(self, rows: Sequence[Row], focus: Optional[int]) -> None:
        self.rows = list(rows)
        self.model.Reset(len(self.rows))
        self._focus_row(focus)

    def apply(self, plan: Plan, announce_focused: bool, report_renumber: bool) -> None:
        if plan.kind == "reorder":
            self.fill(plan.rows, plan.focus)
            return
        focused = self.has_focus()
        working = list(self.rows)
        for i in sorted(plan.removed, reverse=True):
            del working[i]
            self.rows = working
            self.model.RowDeleted(i)
        for i in plan.inserted:
            working.insert(i, plan.rows[i])
            self.rows = working
            self.model.RowInserted(i)
        self.rows = list(plan.rows)
        quiet = False
        for i in plan.changed:
            if i == plan.focus and focused and not announce_focused:
                quiet = True  # redrawn below; asked again, it says the new text
                continue
            self.model.RowChanged(i)
        if quiet:
            self.window.Refresh()
        moved = self._focus_row(plan.focus)
        if (not moved and plan.focus_renumbered and report_renumber and focused
                and IS_WINDOWS):
            notify(self.container, wx.ACC_EVENT_OBJECT_FOCUS, plan.focus + 1)

    def set_state(self, state: ListState) -> None:
        super().set_state(state)
        self.container.SetName(state.label)
        self.window.SetName(state.label)
        if IS_MAC and mac_a11y is not None:
            mac_a11y.set_label(self.container, state.label)
        if gtk_a11y is not None:
            gtk_a11y.set_label(self.container, state.label)
