"""``AccessibleList``: the one list control (dev-notes/list-control.md).

Every list gives it whole rows, every time, by key; it works out what changed
(``model.plan``) and has its backing make the change with the contract's
events. What every list used to do for itself is here, once:

- **The focus is a key.** Rows coming, going or sorted around it leave you on
  your row (#822, #853, #856); if your row goes, you're on its neighbour.
- **The row you're on, changed.** Written quietly where the backing can
  (``QUIET_REWRITE``): no event, and the next question gets the new text, so
  say-line is right (#851). Where it can't (Windows' list box), its text is
  held as it was until you leave it, as the messages list holds a growing
  reply (#799). Announced once instead when the list's ``Policy`` or the
  update says so.
- **Menus.** While a menu is open over the list, updates (and a change to
  busy) wait, and the newest is written once the menu has closed and its
  command has run (#826), or at a failsafe deadline.
- **Loading.** ``set_busy`` says the rows are coming as the list's own state,
  without a placeholder row, and without a focus report on a row that isn't
  there, which a screen reader reads late as whatever real row 1 is by then
  (#858, #861). Any update ends it.
- **Threads.** ``update`` is for the window's thread only. ``post`` takes
  rows from any thread; the newest are written through ``wx.CallAfter``,
  keeping every announcement and a landing asked for.
- **Its own name.** The label, which never changes under you; what changes
  goes in the description (P2, #372).
"""
from __future__ import annotations

import os
import threading
import time
from dataclasses import dataclass, replace
from typing import Callable, Hashable, Iterable, List, Optional, Sequence

import wx

from .backings import BACKINGS
from .backings.base import IS_MAC, QUIET_REWRITE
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

    ``on_activate(key)``: Enter or a double click on a row (not an inert one).
    ``on_move(key)``: the focus moved to another row, by the user or by an
    update (your row went, or a landing moved you), once per move."""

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
        #: The key whose new text is held back while you're on it.
        self.held: Optional[Hashable] = None
        self._queued = None
        self._queued_state: Optional[ListState] = None
        self._menus = 0
        self._held_since = 0.0
        #: Windows' menu mode seen on (the watch); the held row is written
        #: once it ends.
        self._menu_mode = False
        self._menu_timer: Optional[wx.Timer] = None
        self._failsafe: Optional[wx.CallLater] = None
        self._applying = False
        self._posted = None
        self._post_lock = threading.Lock()
        self._last_key = None
        self._top = parent.GetTopLevelParent()
        self._top.Bind(wx.EVT_MENU_OPEN, self._menu_opened)
        self._top.Bind(wx.EVT_MENU_CLOSE, self._menu_closed)
        self._top.Bind(wx.EVT_ACTIVATE, self._activated_window)
        self.backing.set_state(state)

    def destroy(self) -> None:
        """The list and its window gone (a list swapped for another)."""
        if self._top:
            self._top.Unbind(wx.EVT_MENU_OPEN, handler=self._menu_opened)
            self._top.Unbind(wx.EVT_MENU_CLOSE, handler=self._menu_closed)
            self._top.Unbind(wx.EVT_ACTIVATE, handler=self._activated_window)
        if self._failsafe is not None and self._failsafe.IsRunning():
            self._failsafe.Stop()
        if self._menu_timer is not None:
            self._menu_timer.Stop()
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
        """The list's label, description, empty and busy texts. Starting to
        be busy empties the list. Held while a menu is open, as rows are."""
        if self.policy.hold_during_menus and self._holding():
            self._queued_state = state
            self._arm_failsafe()
            self._watch_menus()
            return
        was_busy = bool(self.state.busy_text)
        self.state = state
        self.backing.set_state(state)
        if state.busy_text and not was_busy:
            self._wanted = []
            self.held = None
            self.backing.fill([], None)
        if bool(state.busy_text) != was_busy:
            self.backing.state_changed()

    def set_busy(self, text: str) -> None:
        """The rows are on their way ("Loading messages…"): no rows, and the
        list says so in its state and description. The next ``update`` ends
        it, with rows or without."""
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
            self._queued = _merge(self._queued, (list(rows), landing, frozenset(announce)))
            self._arm_failsafe()
            self._watch_menus()
            return None
        return self._apply(list(rows), landing, frozenset(announce))

    def write_held(self, why: str) -> None:
        """Write the held row's text now, though you're on it: a menu or
        dialog over the list has just closed, and a screen reader reads your
        row as it comes back, from the list box's own text (JAWS did, with the
        old text, in bld01's acceptance test). Only the held row: rows that
        waited for a menu are ``_release``'s, after the command chosen has run
        (#826). Nothing if nothing is held, or a menu is still open."""
        if self.held is None or not self.backing.container:
            return
        if self.policy.hold_during_menus and self._holding():
            return
        if self._queued is not None:
            return  # _release is on its way, and writes everything
        _log(f"write_held ({why}): {self.held!r}")
        # The rows as last given (only the held one differs from what's
        # shown), the focus left on your key.
        self._apply(self._wanted, Landing(), frozenset(), write=True)
        # What was given for the other rows is still to come (_settle's rows).

    def post(self, rows: Sequence[Row], landing: Landing = Landing(),
             announce: Iterable[Hashable] = ()) -> None:
        """``update`` from any thread: the newest rows posted are written,
        once, on the window's thread. Announcements and a landing on a key
        aren't lost to a newer post (``_merge``)."""
        with self._post_lock:
            first = self._posted is None
            self._posted = _merge(self._posted, (list(rows), landing, frozenset(announce)))
        if first:
            wx.CallAfter(self._flush_posted)

    def _flush_posted(self):
        with self._post_lock:
            posted, self._posted = self._posted, None
        if posted is not None and self.backing.container:
            self.update(*posted)

    def _apply(self, rows: List[Row], landing: Landing, announce: frozenset,
               write: bool = False) -> Plan:
        """``write``: hold nothing, not even the row you're on
        (``write_held``)."""
        backing = self.backing
        # Only while its window is the active one. On Windows has_focus is
        # already false then (GetFocus is the dialog's control, or nothing);
        # this says so where a toolkit keeps the list focused in an inactive
        # window.
        focused = backing.has_focus() and self._top.IsActive()
        focused_key = self.focused_key
        before_key = self._last_key
        shown = backing.rows
        was_busy = bool(self.state.busy_text)
        if was_busy:
            # Any update ends busy, with rows or with none (an empty chat).
            self.state = replace(self.state, busy_text="")
            backing.set_state(self.state)
            backing.state_changed()
        self._wanted = rows
        self.held = None
        wanted = rows
        announce_all = self.policy.focused_row == "announce"
        if (focused and not write and focused_key is not None
                and QUIET_REWRITE not in backing.caps
                and not announce_all and focused_key not in announce):
            before = next((r for r in shown if r.key == focused_key), None)
            after = next((r for r in rows if r.key == focused_key), None)
            if before is not None and after is not None and before.text != after.text:
                # Its text held as it is until you leave it: a list box can't
                # change a row's text without reporting focus on it again.
                # Held whatever the landing, so a row being left isn't
                # rewritten (and read) while it's still selected.
                wanted = [replace(after, text=before.text, cells=before.cells)
                          if r.key == focused_key else r for r in rows]
                self.held = focused_key
        result = plan(shown, wanted, focused_key, landing, was_empty=(not shown) or was_busy)
        _log(f"apply: focused={focused} write={write} key={focused_key!r} kind={result.kind} "
             f"changed={result.changed} held={self.held!r}")
        announce_focused = result.focused_row_changed and (
            announce_all or result.focus_key in announce)
        self._applying = True
        try:
            if result.kind == "fill":
                backing.fill(result.rows, result.focus)
            elif result.kind != "same":
                backing.apply(result, announce_focused, self.policy.renumber == "report")
        finally:
            self._applying = False
        if self.held is not None and result.focus_key != self.held:
            wx.CallAfter(self._settle)  # landed elsewhere: the held row can be written
        if self.held is not None:
            self._watch_menus()  # F10 enters menu mode with no menu-open event
        after_key = self.focused_key
        self._last_key = after_key
        if after_key != before_key and after_key is not None and self._on_move is not None:
            self._on_move(after_key)
        return result

    # -- events from the backing ------------------------------------------------------

    def _user_moved(self) -> None:
        if self._applying:
            return  # _apply reports the move once, at its end
        self.backing.caret_moved()
        if self._menus:
            wx.CallAfter(self._focus_left_for_dialog)
        key = self.focused_key
        if key != self._last_key:
            self._last_key = key
            if self._on_move is not None and key is not None:
                self._on_move(key)
        if self.held is not None:
            wx.CallAfter(self._settle)  # once the list has finished moving

    def _focus_left_for_dialog(self) -> None:
        """The focus went to another window while a menu held the list: a
        dialog a menu command opened. The hold ends, so the list can be
        written under the dialog, not after it with its focus back."""
        focus = wx.Window.FindFocus()
        top = focus.GetTopLevelParent() if focus is not None else None
        if self._menus and top is not None and top is not self._top:
            _log("a dialog took the focus from a menu: hold ended")
            self._menus = 0
            self._release()

    def _settle(self) -> None:
        """Write the held row once you've left it (through ``update``, so an
        open menu still holds it)."""
        if self.held is None or not self.backing.container:
            return
        if self.has_focus() and self.focused_key == self.held:
            return
        self.update(self._wanted)

    def _activated(self) -> None:
        key = self.focused_key
        row = self.row(key) if key is not None else None
        if row is not None and not row.inert and self._on_activate is not None:
            self._on_activate(key)

    def _menu_opened(self, event) -> None:
        event.Skip()
        _log(f"menu opened: {self._menus} open before")
        if IS_MAC:
            # A Mac sends menu-open when it checks a menu's items, with no
            # close to match (measured on CI: every update waited). There
            # only context menus (popup_menu) hold; the menu bar's command
            # runs after AppKit has closed the menu.
            return
        self._hold()

    def _menu_closed(self, event) -> None:
        event.Skip()
        _log(f"menu closed: {self._menus} open before")
        if not IS_MAC:
            self._unhold()

    def _activated_window(self, event) -> None:
        """The list's window activated again (a dialog over it closed, or
        Alt+Tab back): the held row written before wx gives the list its
        focus back, which happens after this, in the default handler."""
        event.Skip()
        _log(f"window active={event.GetActive()} held={self.held!r} "
             f"focus={type(wx.Window.FindFocus()).__name__}")
        if event.GetActive():
            self.write_held("window activated")

    def _hold(self) -> None:
        if not self._menus and not self._menu_mode:
            self._held_since = time.monotonic()
        self._menus += 1
        self._watch_menus()

    def _unhold(self) -> None:
        self._menus = max(0, self._menus - 1)
        if not self._menus and not _MENU_MODE_KNOWN:
            # After the command chosen has run: it acts on the row you heard.
            wx.CallAfter(self._release)
        # On Windows the watch releases once Windows' menu mode has ended:
        # a drop-down closing can leave you in the menu bar (bld02's step 18).

    def _holding(self) -> bool:
        """A menu is open over the list, or Windows' menu mode is on (the
        menu bar, F10 with no drop-down open). A close can be lost, so a hold
        longer than ``MENU_HOLD_MAX_S`` is let go (#869 has the same failsafe)."""
        if not self._menus and not _in_menu_mode():
            return False
        if self._held_since and time.monotonic() - self._held_since > MENU_HOLD_MAX_S:
            self._menus = 0
            return False
        if not self._held_since:
            self._held_since = time.monotonic()
        return True

    def _watch_menus(self) -> None:
        """Windows only: a short timer while something could wait for a menu
        (a held row, queued rows, a menu open). Its tick is a WM_TIMER, which
        Windows delivers only when nothing else is waiting, so it comes after
        the menu's command (#826); a wx.CallAfter came before it (bld02's
        acceptance test: a held row written at its old place before a View
        menu command moved it)."""
        if not _MENU_MODE_KNOWN or not self.backing.container:
            return
        if self._menu_timer is None:
            self._menu_timer = wx.Timer()
            self._menu_timer.Bind(wx.EVT_TIMER, self._menu_tick)
        if not self._menu_timer.IsRunning():
            self._menu_timer.Start(MENU_WATCH_MS)

    def _menu_tick(self, _event) -> None:
        if not self.backing.container:
            self._menu_timer.Stop()
            return
        if _in_menu_mode():
            if not self._menu_mode:
                _log("menu mode on")
                self._menu_mode = True
                self._held_since = self._held_since or time.monotonic()
            return
        if self._menus and time.monotonic() - self._held_since <= MENU_HOLD_MAX_S:
            return  # a menu-open with its close still to come (an accelerator's)
        if self._menu_mode:
            # Menu mode has ended: you've left the menu bar (Escape, F10,
            # Alt) or chosen a command, which has run by now.
            _log("menu mode off")
            self._menu_mode = False
            self._menus = 0
            self._held_since = 0.0
            self._release(write_held=True)
        elif self._queued is not None or self._queued_state is not None:
            self._menus = 0
            self._held_since = 0.0
            self._release(write_held=False)
        if self.held is None and self._queued is None and self._queued_state is None:
            self._menu_timer.Stop()

    def _arm_failsafe(self) -> None:
        """Something waits for a menu: it's written at the failsafe's
        deadline even if no close and no other update come."""
        if self._failsafe is None:
            left = max(0.0, MENU_HOLD_MAX_S - (time.monotonic() - self._held_since))
            self._failsafe = wx.CallLater(int(left * 1000) + 50, self._release)

    def _release(self, write_held: bool = True) -> None:
        """What waited for a menu, written. ``write_held``: the held row too
        (only after a real menu: an accelerator's menu-open doesn't count)."""
        if self._failsafe is not None:
            if self._failsafe.IsRunning():
                self._failsafe.Stop()
            self._failsafe = None
        if not self.backing.container:
            return
        if self._holding():
            if self._queued is not None or self._queued_state is not None:
                self._arm_failsafe()
            return
        state, self._queued_state = self._queued_state, None
        if state is not None:
            self.set_state(state)
        queued, self._queued = self._queued, None
        if queued is not None:
            self._apply(*queued, write=True)
        elif self.held is not None and write_held:
            # The menu's closed and its command has run: the held row written
            # (acceptance proposal 1), the rest as last given.
            _log(f"release writes held {self.held!r}")
            self._apply(self._wanted, Landing(), frozenset(), write=True)

    def popup_menu(self, menu: wx.Menu) -> None:
        """A context menu over the list, with updates held while it's open."""
        self._hold()
        # A real menu (an accelerator's menu-open isn't): the held row is
        # written once it's closed, even if the watch never saw it open.
        self._menu_mode = _MENU_MODE_KNOWN
        try:
            self.backing.window.PopupMenu(menu)
        finally:
            self._unhold()


#: How often the menu watch looks at Windows' menu mode.
MENU_WATCH_MS = 100

#: Windows tells whether a thread is in menu mode (GetGUIThreadInfo); there the
#: hold follows it. Elsewhere it follows wx's menu events.
_MENU_MODE_KNOWN = wx.Platform == "__WXMSW__"


def _in_menu_mode() -> bool:
    """This thread is in Windows' menu mode (a menu bar or drop-down active,
    or a popup menu). False off Windows."""
    if not _MENU_MODE_KNOWN:
        return False
    import ctypes
    from ctypes import wintypes

    class GUITHREADINFO(ctypes.Structure):
        _fields_ = [("cbSize", wintypes.DWORD), ("flags", wintypes.DWORD),
                    ("hwndActive", wintypes.HWND), ("hwndFocus", wintypes.HWND),
                    ("hwndCapture", wintypes.HWND), ("hwndMenuOwner", wintypes.HWND),
                    ("hwndMoveSize", wintypes.HWND), ("hwndCaret", wintypes.HWND),
                    ("rcCaret", wintypes.RECT)]
    info = GUITHREADINFO()
    info.cbSize = ctypes.sizeof(info)
    thread = ctypes.windll.kernel32.GetCurrentThreadId()
    if not ctypes.windll.user32.GetGUIThreadInfo(thread, ctypes.byref(info)):
        return False
    return bool(info.flags & (0x4 | 0x10))  # GUI_INMENUMODE, GUI_POPUPMENUMODE


_LOG = os.environ.get("LISTPROTO_LOG")


def _log(text: str) -> None:
    """A line in $LISTPROTO_LOG, for following what the control did in the
    VM; nothing when it isn't set."""
    if _LOG:
        try:
            with open(_LOG, "a", encoding="utf-8") as f:
                f.write(f"{time.monotonic():.3f} {text}\n")
        except OSError:
            pass


def _merge(older, newer):
    """Two waiting updates as one: the newer rows; every announcement of
    both; the newer landing, unless it's KEEP and the older asked for a place
    (a new chat to land on) that a routine refresh mustn't undo."""
    if older is None:
        return newer
    rows, landing, announce = newer
    if landing.how == KEEP and older[1].how != KEEP:
        landing = older[1]
    return rows, landing, frozenset(older[2]) | frozenset(announce)


__all__ = ["AccessibleList", "Policy", "BACKINGS", "MENU_HOLD_MAX_S"]
