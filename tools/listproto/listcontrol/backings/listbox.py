"""wx.ListBox, with the contract enforced: Windows' own LISTBOX (MSAA through
its standard proxy, UI Automation through the MSAA proxy), NSTableView on a
Mac, GtkTreeView on Linux. Native on all three.

What Windows' list box can't do, and what this does instead (each measured
on CI, #822, #870):

- **No "row text changed".** wx rewrites a row by deleting and inserting it;
  the selected row comes back selected, which reports focus on it again. So a
  change to the row you're on can't be quiet: the control holds it until you
  leave (``caps`` has no QUIET_REWRITE), or announces it once.
- **The caret stays put when rows come or go above it.** Rows going are
  taken out so the caret never moves (``_delete``); rows coming need the row
  selected again, which reports focus once at its new place.
- **The last row.** Rewriting a row above a selected last row drops the
  caret onto the row above; a spare row stops it (``_set_row_text``).

``row_objects``: the "rows as objects" variant (backing 2). Since bld05 its
rows are Windows' own child ids, as on backing 1; accFocus answers the focused
row, and a row's name is its text as last given (``accessible``).
"""
from __future__ import annotations

import os
from typing import Optional, Sequence

import wx

from ..model import ListState, Plan, Row
from . import accessible
from .base import (IS_MAC, IS_WINDOWS, QUIET_REWRITE, ROW_OBJECTS, STEADY_IDS, Backing, gtk_a11y,
                   mac_a11y, notify)

#: How your row going is told when the row taking its place has the same
#: child id. "none" (the default, the contract): only the list box's own
#: focus report on the row now in its place, as Windows' list box gives it.
#: The others are kept for measuring in the VM, not used: "list" (the list,
#: then the row again a moment later), "reorder".
#:
#: bld04's acceptance: on backing 2 NVDA said nothing and its say-line read
#: "blank". Measured for bld05: the same delete on the plain list box (wx's
#: own accessible, LISTPROTO_NO_ACC=1) sends the same events, and NVDA
#: reads the new row there (5 of 5). The fault was in backing 2's
#: accessible (accChild handed out row objects: see
#: ``accessible.ListAccessible.GetChild``), fixed there in bld05; "list" got
#: NVDA to read the row but added speech while a context menu is open
#: (steps 14, 23 to 25).
GOES = os.environ.get("LISTPROTO_GOES", "none")
#: The moment between the list's focus report and the row's when your row
#: goes (``_report_in_place``); NVDA takes its focus reports a burst at a
#: time. For measuring in the VM: $LISTPROTO_GOES_GAP_MS.
GOES_GAP_MS = int(os.environ.get("LISTPROTO_GOES_GAP_MS", "100"))

LB_GETCARETINDEX = 0x019F
LB_GETITEMRECT = 0x0198
LB_GETTOPINDEX = 0x018E


def _send(hwnd, message, wparam=0, lparam=0):
    import ctypes
    from ctypes import wintypes
    user32 = ctypes.WinDLL("user32")
    user32.SendMessageW.restype = ctypes.c_ssize_t
    user32.SendMessageW.argtypes = (wintypes.HWND, wintypes.UINT, ctypes.c_size_t,
                                    ctypes.c_ssize_t)
    return user32.SendMessageW(hwnd, message, wparam, lparam)


class ListBoxBacking(Backing):
    name = "listbox"
    title = "wx.ListBox (Windows LISTBOX, contract enforced)"
    # Only Windows' list box reports focus again for a rewritten row. GTK's
    # tree view takes the new text silently, and Orca's next question gets
    # it (measured: say-line after the change, CI's Orca run); a Mac's table
    # view is reloaded with no notification VoiceOver speaks.
    caps = frozenset() if IS_WINDOWS else frozenset({QUIET_REWRITE})
    row_objects = False

    def __init__(self, parent, owner):
        super().__init__(parent, owner)
        self.window = self.container = wx.ListBox(parent, style=wx.LB_SINGLE)
        # LISTPROTO_NO_ACC=1: wx's own list box accessible, for comparing in
        # the VM what a screen reader does with ours and without it.
        self.acc = None if os.environ.get("LISTPROTO_NO_ACC") else accessible.install(
            self.window, self, row_objects=self.row_objects, focus_self=not self.row_objects)
        self.window.Bind(wx.EVT_LISTBOX, lambda e: (e.Skip(), owner._user_moved()))
        self.window.Bind(wx.EVT_KILL_FOCUS, lambda e: (e.Skip(), owner._user_moved(arrowed=False)))
        self.window.Bind(wx.EVT_LISTBOX_DCLICK, lambda e: owner._activated())
        self.window.Bind(wx.EVT_CHAR_HOOK, self._key)

    def _key(self, event):
        if event.GetKeyCode() in (wx.WXK_RETURN, wx.WXK_NUMPAD_ENTER) and not event.HasAnyModifiers():
            self.owner._activated()
            return
        event.Skip()

    # -- lookups --------------------------------------------------------------------

    def row_at(self, index: int) -> Optional[Row]:
        return self.rows[index] if 0 <= index < len(self.rows) else None

    def index_of(self, key) -> Optional[int]:
        return self.owner.index_of(key)

    def selected_index(self) -> Optional[int]:
        index = self.window.GetSelection()
        return None if index == wx.NOT_FOUND else index

    def focus_index(self) -> Optional[int]:
        if not self.rows:
            return None
        if IS_WINDOWS:
            caret = _send(self.window.GetHandle(), LB_GETCARETINDEX)
            return caret if 0 <= caret < len(self.rows) else None
        return self.selected_index()

    def row_visible(self, index: int) -> bool:
        rect = self.row_rect(index)
        return bool(rect.height) and self.window.GetScreenRect().Intersects(rect)

    def row_rect(self, index: int) -> wx.Rect:
        if not IS_WINDOWS:
            return wx.Rect()
        import ctypes
        from ctypes import wintypes
        rect = wintypes.RECT()
        if _send(self.window.GetHandle(), LB_GETITEMRECT, index, ctypes.addressof(rect)) == -1:
            return wx.Rect()
        corner = self.window.ClientToScreen(wx.Point(rect.left, rect.top))
        return wx.Rect(corner.x, corner.y, rect.right - rect.left, rect.bottom - rect.top)

    # -- changes --------------------------------------------------------------------

    def fill(self, rows: Sequence[Row], focus: Optional[int]) -> None:
        """Set, then one SetSelection: one focus report, on that row only,
        whatever was there before (measured, #870)."""
        lb = self.window
        self.rows = list(rows)
        if not self.rows:
            # No report on a row that isn't there (the review of #875: read
            # late, it's whatever real row 1 is by then, #858). The list's
            # empty or busy text is its state and description.
            lb.Clear()
            return
        if self.acc is not None:
            self.acc.forget_rows([])  # every row re-created
        lb.Set([row.text for row in self.rows])
        lb.SetSelection(focus)
        self._forget()

    def apply(self, plan: Plan, announce_focused: bool, report_renumber: bool) -> None:
        lb = self.window
        before = self.focus_index()
        if plan.kind == "reorder":
            stays = (plan.focus is not None and not plan.removed and not plan.inserted
                     and len(plan.rows) == len(self.rows)
                     and self.focus_index() == plan.focus
                     and self.rows[plan.focus] == plan.rows[plan.focus])
            if stays:
                # A sort that leaves your row where it was, unchanged: the
                # other rows rewritten in place, yours untouched, so nothing
                # is reported (the owner's decision after bld02: silent).
                # Rewriting the rows that aren't selected sends no focus.
                self.rows = list(plan.rows)
                for i, row in enumerate(plan.rows):
                    if i != plan.focus and lb.GetString(i) != row.text:
                        self._set_row_text(i, row.text)
                self._forget()
                return
            # A sort: every row written at once, one selection (#853, #869):
            # Windows reports focus on the row at its new place only.
            self.fill(plan.rows, plan.focus)
            return
        if not plan.rows:
            self.fill([], None)
            return
        took_place = (plan.focus_moved_key and plan.focus is not None and plan.focus == before
                      and IS_WINDOWS and self.has_focus())
        if plan.removed:
            self._delete(plan.removed)
            going = set(plan.removed)
            self.rows = [row for i, row in enumerate(self.rows) if i not in going]
        for i in plan.inserted:
            lb.Insert(plan.rows[i].text, i)
            self.rows.insert(i, plan.rows[i])
        self.rows = list(plan.rows)
        rewrote_focus = False
        for i in plan.changed:
            if lb.GetString(i) != plan.rows[i].text:
                rewrote_focus = rewrote_focus or (i == plan.focus and lb.GetSelection() == i)
                announced = announce_focused and i == plan.focus
                # An announced change is told as a name change on the row
                # (the owner's decision after bld03). It keeps the row's
                # object, which accFocus may have handed out (bld03: a new
                # one left NVDA's say-line reading "blank").
                self._set_row_text(i, plan.rows[i].text, renew=not announced)
                if announced:
                    notify(lb, wx.ACC_EVENT_OBJECT_NAMECHANGE, i + 1)
        # Rewriting the selected row reselects it, which reports focus on it
        # at its place now: P5's report would be a second.
        fired = self._select_row(plan.focus) or rewrote_focus
        if (not fired and plan.focus_renumbered and report_renumber
                and STEADY_IDS not in self.caps and self.has_focus()):
            # P5: your row's child id changed and Windows said nothing.
            if self.acc is not None:
                self.acc.reported = plan.focus
            notify(lb, wx.ACC_EVENT_OBJECT_FOCUS, plan.focus + 1)
        if took_place:
            self._report_in_place(plan.focus, plan.focus_key)
        self._forget()

    def _report_in_place(self, row: int, key) -> None:
        """Only with LISTPROTO_GOES set, for measuring (see ``GOES``): the
        row now at your index has your row's child id (your row went, or a
        landing put another row there). The list itself is reported, then
        the row again, a moment later.

        Measured (VM and CI): a focus report sent for the list arrives after
        the list box's own reports from the delete, on whichever side of the
        delete it's sent; and NVDA acts only on the last focus report of a
        burst, so with the list's last it stopped on the list ("Chats, list";
        say-line "Chats"). The row's report needs its own moment, after
        NVDA has taken the list's: ``GOES_GAP_MS``."""
        lb = self.window
        if GOES == "reorder":
            notify(lb, wx.ACC_EVENT_OBJECT_REORDER, 0)
            return
        if GOES != "list":
            return
        notify(lb, wx.ACC_EVENT_OBJECT_FOCUS, 0)

        def row_again():
            # Only if you're still on that row: an arrow key in the gap has
            # already reported where you are.
            if (not lb or not self.has_focus() or self.focus_index() != row
                    or row >= len(self.rows) or self.rows[row].key != key):
                return
            if self.acc is not None:
                self.acc.reported = row
            notify(lb, wx.ACC_EVENT_OBJECT_FOCUS, row + 1)
        wx.CallLater(GOES_GAP_MS, row_again)

    def _forget(self):
        if self.acc is not None:
            self.acc.forget_rows([row.key for row in self.rows])

    def _select_row(self, row: Optional[int]) -> bool:
        """``row`` selected with the caret on it; nothing if both already
        are (selecting a row again is read again). True if it selected."""
        if row is None:
            return False
        if self.window.GetSelection() == row and (not IS_WINDOWS or self.focus_index() == row):
            return False
        self.window.SetSelection(row)
        return True

    def _set_row_text(self, row: int, text: str, renew: bool = True) -> None:
        lb = self.window
        if renew and self.acc is not None and 0 <= row < len(self.rows):
            self.acc.renew(self.rows[row].key)
        last = IS_WINDOWS and row < lb.GetSelection() == lb.GetCount() - 1
        if not last:
            lb.SetString(row, text)
            return
        lb.Freeze()
        try:
            spare = lb.Append("")
            lb.SetString(row, text)
            lb.Delete(spare)
        finally:
            lb.Thaw()

    def _delete(self, rows) -> None:
        """Rows out with the caret kept on the selected row and no focus
        event: the rows below yours out first, then the ones above, then
        those below back (``a11y.delete_rows``, measured on CI)."""
        lb = self.window
        going = set(rows)
        on = lb.GetSelection()
        last = lb.GetCount() - 1
        if (not IS_WINDOWS or on in (wx.NOT_FOUND, last) or on in going
                or not any(r < on for r in going)):
            for row in sorted(going, reverse=True):
                lb.Delete(row)
            return
        below = [lb.GetString(row) for row in range(on + 1, last + 1) if row not in going]
        top = lb.GetTopItem()
        lb.Freeze()
        try:
            for row in range(last, on, -1):
                lb.Delete(row)
            for row in sorted((r for r in going if r < on), reverse=True):
                lb.Delete(row)
            if below:
                lb.Append(below)
            first = top - sum(1 for r in going if r < top)
            lb.SetFirstItem(min(max(0, first), lb.GetCount() - 1))
        finally:
            lb.Thaw()

    def set_state(self, state: ListState) -> None:
        super().set_state(state)
        self.window.SetName(state.label)
        if IS_MAC and mac_a11y is not None:
            mac_a11y.set_label(self.window, state.label)
            mac_a11y.set_help(self.window, self.description())
        if gtk_a11y is not None:
            gtk_a11y.set_label(self.window, state.label)
            gtk_a11y.set_description(self.window, self.description())


class ListBoxRowsBacking(ListBoxBacking):
    """The same list box (#800's prototype). accFocus answers the focused
    row, so NVDA reads the row after a menu closes, and a row's name is its
    text as last given, so say-line is right while a change is held. Its
    rows were objects of their own until bld05; NVDA then dropped a focus
    report on a reused child id (``accessible.ListAccessible.GetChild``).
    The name and title are kept, as the owner knows the backing by them."""
    name = "listbox-rows"
    title = "wx.ListBox, rows as accessible objects"
    # Not STEADY_IDS: a row going above yours still needs its focus reported
    # at the new child id (P5), so a screen reader's say-line follows your row
    # and not the neighbour now at the old child id. (bld01's acceptance test
    # found NVDA dropping the next Down as a repeat: the same accChild cause
    # as bld04's, fixed in bld05.)
    caps = ListBoxBacking.caps | {ROW_OBJECTS}
    row_objects = True
