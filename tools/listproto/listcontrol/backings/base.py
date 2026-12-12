"""What every backing does (dev-notes/list-control.md, "The backing").

A backing is one native (or wx-generic) control and what it takes to make it
keep the list control's accessibility contract. The control
(``control.AccessibleList``) works out *what* changes (``model.plan``); the
backing does it with the fewest, and the right, events for its platform.

Each backing:

- shows ``rows`` (``model.Row``) and says where the keyboard focus row is;
- applies a ``Plan`` with the focus kept on ``plan.focus``;
- reports what it can do (``caps``), so the control knows when a change to
  the row you're on can be written quietly and when it must be held;
- names and describes the list (``set_state``).
"""
from __future__ import annotations

from typing import List, Optional, Sequence

import wx

from ..model import ListState, Plan, Row

IS_WINDOWS = wx.Platform == "__WXMSW__"
IS_MAC = wx.Platform == "__WXMAC__"
IS_GTK = wx.Platform == "__WXGTK__"

#: Capabilities.
QUIET_REWRITE = "quiet-rewrite"   # a row's text can change with no event at all
NAME_CHANGE = "name-change"       # ...or with a name-change event, nothing else
ROW_OBJECTS = "row-objects"       # rows are accessible objects of their own (stable identity)
COLUMNS = "columns"
CHECKS = "checks"
STEADY_IDS = "steady-ids"         # renumbering a row needs no report: identity isn't its index


def notify(window: wx.Window, event: int, child: int) -> None:
    """A WinEvent for ``window``'s client area, child ``child`` (0 is the
    control, rows are 1 up). Windows only; nothing elsewhere."""
    if not IS_WINDOWS or not window:
        return
    try:
        wx.Accessible.NotifyEvent(event, window, wx.OBJID_CLIENT, child)
    except (NotImplementedError, AttributeError):
        pass


def _optional(module: str):
    """The app's own Mac and Linux naming helpers, when the repo is there
    (they are: the prototype lives in it). The prototype runs without them."""
    try:
        return __import__(f"thechatplace.ui.{module}", fromlist=[module])
    except Exception:  # noqa: BLE001
        return None


mac_a11y = _optional("mac_a11y") if IS_MAC else None
gtk_a11y = _optional("gtk_a11y") if IS_GTK else None


class Backing:
    """The base: what the control may call. Subclasses fill these in."""

    #: Short name, as the app's --backing takes it.
    name = "base"
    #: What it is, for the comparison table.
    title = "base"
    caps: frozenset = frozenset()

    def __init__(self, parent: wx.Window, owner):
        self.owner = owner           # the AccessibleList, for row lookups
        self.rows: List[Row] = []    # what the control shows now
        self.state = ListState("")
        self.window: wx.Window = None    # what gets keyboard focus
        self.container: wx.Window = None  # what goes in a sizer

    # -- what the list shows ---------------------------------------------------

    def focus_index(self) -> Optional[int]:
        """The row with the keyboard focus (Windows' caret), or None."""
        raise NotImplementedError

    def selected_index(self) -> Optional[int]:
        raise NotImplementedError

    def has_focus(self) -> bool:
        focus = wx.Window.FindFocus()
        while focus is not None:
            if focus is self.window:
                return True
            if focus is self.container:
                return True
            focus = focus.GetParent() if not focus.IsTopLevel() else None
        return False

    # -- changes ------------------------------------------------------------------

    def fill(self, rows: Sequence[Row], focus: Optional[int]) -> None:
        """The whole list replaced by ``rows``, with ``focus`` focused and
        selected: one focus report if the list has focus, none if not."""
        raise NotImplementedError

    def apply(self, plan: Plan, announce_focused: bool, report_renumber: bool) -> None:
        """``plan`` carried out. The rows that stay keep their identity; the
        focus ends on ``plan.focus``, focused and selected.

        - ``announce_focused``: the row you're on changed and it should be
          read (once). Otherwise its change is written quietly (``QUIET_REWRITE``)
          or, where the backing can't, the control has held it back already.
        - ``report_renumber``: rows came or went above yours; report focus on
          its new place once (0.6.7 P5), unless the backing's rows have
          ``STEADY_IDS``."""
        raise NotImplementedError

    def set_state(self, state: ListState) -> None:
        """The list's name, description, empty text and busy text."""
        self.state = state

    def description(self) -> str:
        """What the list's description says now: the busy text while it's
        busy (the list's state, never a row), else its description."""
        return self.state.busy_text or self.state.description

    def state_changed(self) -> None:
        """The list's busy state changed: one state change on the list
        itself (MSAA child 0), never a report on a row."""
        notify(self.window, wx.ACC_EVENT_OBJECT_STATECHANGE, 0)

    def announce_row(self, index: int) -> None:
        """Tell of a change to row ``index``'s name, once (MSAA's name
        change), with nothing rewritten."""
        notify(self.window, wx.ACC_EVENT_OBJECT_NAMECHANGE, index + 1)

    def caret_moved(self) -> None:
        """The user moved the focus: anything kept about an earlier move
        is out of date."""
        acc = getattr(self, "acc", None)
        if acc is not None:
            acc.reported = None

    def row_rect(self, index: int) -> wx.Rect:
        return wx.Rect()

    def destroy(self) -> None:
        acc = getattr(self, "acc", None)
        if acc is not None:
            # A row object a screen reader still holds answers as gone.
            acc.forget_rows([])
            acc.dead = True
        if self.container:
            self.container.Destroy()
