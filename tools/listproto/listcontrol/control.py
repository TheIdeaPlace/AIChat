"""``AccessibleList``: the one list control (dev-notes/list-control.md).

Every list gives it whole rows, every time, by key; it works out what changed
(``model.plan``) and has its backing make the change with the contract's
events. What every list used to do for itself is here, once:

- **The focus is a key.** Rows coming, going or sorted around it leave you on
  your row (#822, #853, #856); if your row goes, you're on its neighbour.
- **The row you're on, changed.** Written quietly where the backing can
  (``QUIET_REWRITE``): no event, and the next question gets the new text, so
  say-line is right (#851). Where it can't (Windows' list box), held as it
  was until you leave it, as the messages list holds a growing reply (#799).
  Announced once instead when the list's ``Policy`` or the update says so.
- **Menus.** While a menu is open over the list, updates wait, and the
  newest is written once the menu has closed and its command has run (#826).
- **Loading.** ``set_busy`` says the rows are coming without a placeholder
  row for the focus to land on and be replaced under the screen reader
  (#858, #861); the first rows are one focus report.
- **Threads.** ``update`` is for the window's thread only. ``post`` takes
  rows from any thread; the newest are written through ``wx.CallAfter``.
- **Its own name.** The label, which never changes under you; what changes
  goes in the description (P2, #372).
"""
from __future__ import annotations

import threading
import time
from dataclasses import dataclass, replace
from typing import Callable, Hashable, Iterable, List, Optional, Sequence

import wx

from .backings import BACKINGS
from .backings.base import QUIET_REWRITE
from .model import KEEP, Landing, ListState, Plan, Row, plan


#: The longest a menu holds a list's updates (#826, #869's failsafe).
MENU_HOLD_MAX_S = 60.0


@dataclass(frozen=True)
class Policy:
    """A list's choices, where the contract leaves one (each is an open
    question for the owner, dev-notes/list-control.md).

    - ``focused_row``: what a change to the row you're on does. "quiet"
      (written with no event, or held where it can't be) or "announce"
      (read once).
    - ``renumber``: rows come or go above yours. "report" (focus reported on
      its new place once, 0.6.7 P5) or "silent" (as Windows' own list does).
    - ``hold_during_menus``: wait while a menu is open (#826).
    """
    focused_row: str = "quiet"
    renumber: str = "report"
    hold_during_menus: bool = True


class AccessibleList:
    """One list. ``backing`` is a name in ``BACKINGS``.

    ``on_activate(key)``: Enter or a double click on a row.
    ``on_move(key)``: the focus moved to another row, by the user or not."""

    def __init__(self, parent: wx.Window, state: ListState, backing: str = "listbox",
                 policy: Policy = Policy(),
                 on_activate: Optional[Callable[[Hashable], None]] = None,
                 on_move: Optional[Callable[[Hashable], None]] = None):
        self.policy = policy
        self.state = state
        self._on_activate = on_activate
        self._on_move = on_move
        self.backing = BACKINGS[backing](parent, self)
        #: The rows last given (``update``), whatever is shown.
        self._wanted: List[Row] = []
        #: The key whose new row is held back while you're on it.
        self.held: Optional[Hashable] = None
        self._queued = None
        self._menus = 0
        self._held_since = 0.0
        self._posted = None
        self._post_lock = threading.Lock()
        self._last_key = None
        self._top = parent.GetTopLevelParent()
        self._top.Bind(wx.EVT_MENU_OPEN, self._menu_opened)
        self._top.Bind(wx.EVT_MENU_CLOSE, self._menu_closed)
        self.backing.set_state(state)

    def destroy(self) -> None:
        """The list and its window gone (a list swapped for another)."""
        if self._top:
            self._top.Unbind(wx.EVT_MENU_OPEN, handler=self._menu_opened)
            self._top.Unbind(wx.EVT_MENU_CLOSE, handler=self._menu_closed)
        self.backing.destroy()

    # -- the window ---------------------------------------------------------------

    @property
    def window(self) -> wx.Window:
        """What goes in a sizer."""
        return self.backing.container

    @property
    def focus_window(self) -> wx.Window:
        """What has the keyboard when the list does."""
        return self.backing.window

    def has_focus(self) -> bool:
        return self.backing.has_focus()

    def focus(self) -> None:
        """Keyboard focus into the list, unless it's there already: a second
        SetFocus sends nothing, but code that also selects or rewrites as it
        does sends a second report (#805, #828)."""
        if not self.has_focus():
            self.backing.window.SetFocus()

    # -- what it shows -------------------------------------------------------------

    @property
    def rows(self) -> List[Row]:
        """The rows as last given (the held row as it is now, not as shown)."""
        return list(self._wanted)

    def shown_rows(self) -> List[Row]:
        return list(self.backing.rows)

    def index_of(self, key: Hashable) -> Optional[int]:
        for i, row in enumerate(self.backing.rows):
            if row.key == key:
                return i
        return None

    @property
    def focused_key(self) -> Hashable:
        index = self.backing.focus_index()
        rows = self.backing.rows
        return rows[index].key if index is not None and 0 <= index < len(rows) else None

    @property
    def selected_key(self) -> Hashable:
        index = self.backing.selected_index()
        rows = self.backing.rows
        return rows[index].key if index is not None and 0 <= index < len(rows) else None

    def row(self, key: Hashable) -> Optional[Row]:
        """The row for ``key`` as last given."""
        return next((r for r in self._wanted if r.key == key), None)

    # -- changing it ----------------------------------------------------------------

    def set_state(self, state: ListState) -> None:
        """The list's label, description, empty and busy texts."""
        was_busy = bool(self.state.busy_text)
        self.state = state
        self.backing.set_state(state)
        if state.busy_text and not was_busy:
            self._wanted = []
            self.held = None
            self.backing.fill([], None)

    def set_busy(self, text: str) -> None:
        """The rows are on their way ("Loading messages…"): no rows, and the
        list says so as its empty text, with its busy state. The next
        ``update`` with rows ends it."""
        self.set_state(replace(self.state, busy_text=text))

    def set_description(self, text: str) -> None:
        self.set_state(replace(self.state, description=text))

    def update(self, rows: Sequence[Row], landing: Landing = Landing(),
               announce: Iterable[Hashable] = ()) -> Optional[Plan]:
        """Show ``rows``. ``landing``: where the focus goes (KEEP: on your
        key). ``announce``: keys whose change should be read if you're on
        them. Returns what was done, or None if it's waiting for a menu."""
        if not wx.IsMainThread():
            raise RuntimeError("AccessibleList.update is for the window's thread: use post()")
        if self.policy.hold_during_menus and self._holding():
            self._queued = (list(rows), landing, frozenset(announce))
            return None
        return self._apply(list(rows), landing, frozenset(announce))

    def post(self, rows: Sequence[Row], landing: Landing = Landing(),
             announce: Iterable[Hashable] = ()) -> None:
        """``update`` from any thread: the newest rows posted are written,
        once, on the window's thread."""
        with self._post_lock:
            first = self._posted is None
            self._posted = (list(rows), landing, frozenset(announce))
        if first:
            wx.CallAfter(self._flush_posted)

    def _flush_posted(self):
        with self._post_lock:
            posted, self._posted = self._posted, None
        if posted is not None and self.backing.container:
            self.update(*posted)

    def _apply(self, rows: List[Row], landing: Landing, announce: frozenset) -> Plan:
        backing = self.backing
        focused = backing.has_focus()
        focused_key = self.focused_key
        shown = backing.rows
        was_busy = bool(self.state.busy_text)
        if was_busy and rows:
            self.state = replace(self.state, busy_text="")
            backing.set_state(self.state)
        self._wanted = rows
        self.held = None
        wanted = rows
        announce_all = self.policy.focused_row == "announce"
        if (focused and focused_key is not None and landing.how == KEEP
                and QUIET_REWRITE not in backing.caps
                and not announce_all and focused_key not in announce):
            before = next((r for r in shown if r.key == focused_key), None)
            after = next((r for r in rows if r.key == focused_key), None)
            if before is not None and after is not None and before != after:
                # Held as it is until you leave it: a list box can't change
                # its text without reporting focus on it again.
                wanted = [before if r.key == focused_key else r for r in rows]
                self.held = focused_key
        result = plan(shown, wanted, focused_key, landing, was_empty=(not shown) or was_busy)
        announce_focused = result.focused_row_changed and (
            announce_all or result.focus_key in announce)
        if result.kind == "fill":
            backing.fill(result.rows, result.focus)
        elif result.kind != "same":
            backing.apply(result, announce_focused, self.policy.renumber == "report")
        self._last_key = self.focused_key
        return result

    # -- events from the backing ------------------------------------------------------

    def _user_moved(self) -> None:
        key = self.focused_key
        if key != self._last_key:
            self._last_key = key
            if self._on_move is not None and key is not None:
                self._on_move(key)
        if self.held is not None:
            wx.CallAfter(self._settle)  # once the list has finished moving

    def _settle(self) -> None:
        """Write the held row once you've left it."""
        if self.held is None or not self.backing.container:
            return
        if self.has_focus() and self.focused_key == self.held:
            return
        self._apply(self._wanted, Landing(), frozenset())

    def _activated(self) -> None:
        key = self.focused_key
        if key is not None and self._on_activate is not None:
            self._on_activate(key)

    def _menu_opened(self, event) -> None:
        event.Skip()
        if not self._menus:
            self._held_since = time.monotonic()
        self._menus += 1

    def _menu_closed(self, event) -> None:
        event.Skip()
        self._menus = max(0, self._menus - 1)
        if not self._menus:
            # After the command chosen has run: it acts on the row you heard.
            wx.CallAfter(self._release)

    def _holding(self) -> bool:
        """A menu is open over the list. A Mac sends a menu-open event to
        check a menu's items with no close to match (measured: every update
        waited for ever on CI), and a close can be lost, so a hold longer
        than ``MENU_HOLD_MAX_S`` is let go (#869 has the same failsafe)."""
        if not self._menus:
            return False
        if time.monotonic() - self._held_since > MENU_HOLD_MAX_S:
            self._menus = 0
            return False
        return True

    def _release(self) -> None:
        if self._holding() or self._queued is None or not self.backing.container:
            return
        queued, self._queued = self._queued, None
        self._apply(*queued)

    def popup_menu(self, menu: wx.Menu) -> None:
        """A context menu over the list, with updates held while it's open."""
        if not self._menus:
            self._held_since = time.monotonic()
        self._menus += 1
        try:
            self.backing.window.PopupMenu(menu)
        finally:
            self._menus = max(0, self._menus - 1)
            if not self._menus:
                wx.CallAfter(self._release)


__all__ = ["AccessibleList", "Policy", "BACKINGS", "Sequence"]
