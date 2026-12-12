"""The chat a menu command acts on, with rows live under menus (the owner's
decision after bld03, dev-notes/list-control.md). Plain Python, so every case
is tested without a window (tests/test_target.py).

Why it's its own thing: the menu hold (``hold.MenuHold``) answers "may rows
change now?". With rows live, that question is gone, and two others are left
that the hold answered badly when made to carry them (bld04's review: five
local fixes after the hold's redesign, and a capture that could go stale or
end under a command's own dialog):

- **Which chat does a command act on?** The one you were on as the menu
  started (#826). It's captured when a menu starts with no menu already
  open, so a stale capture can't survive into the next menu. It lasts until
  the command has finished: the list's next timer tick with no menu open and
  the list's window active with the focus in it. A dialog the command opens
  keeps it (the window isn't active), so a command that asks first still
  acts on your chat. Arrowing to another row ends it at once (a menu can't
  be open then).
- **When is a held row written?** After a real menu (Windows' menu mode, or a
  context menu): as soon as the menu is over, by the command's own update if
  it makes one (``command_running``), else when the capture ends. A menu
  item's shortcut key alone is no real menu and writes nothing (bld02's
  review, finding 3).

Where Windows' menu mode can't be read, wx's balanced menu-open and close
say a menu is open (Linux), with a failsafe for a close that never comes. A
Mac's menu bar isn't watched at all (it sends menu-open with no close when it
checks items): there a menu-bar command acts on the row you're on.
"""
from __future__ import annotations

import time
from typing import Callable, Hashable, Optional

#: The longest a capture lasts on wx's menu events alone (no menu mode to read).
WX_MENU_MAX_S = 60.0


class CommandTarget:
    """``watch_wx``: count wx's menu-open and close as a menu being open
    (where Windows' menu mode can't be read)."""

    def __init__(self, watch_wx: bool, clock: Callable[[], float] = time.monotonic):
        self.watch_wx = watch_wx
        self._clock = clock
        self.active = False
        self.key: Hashable = None
        #: A real menu (menu mode, or a context menu) was seen in this capture.
        self.real = False
        self._wx = 0
        self._popups = 0
        self._since = 0.0

    # -- inputs -------------------------------------------------------------------

    def menu_open(self, menu_mode_on: bool) -> bool:
        """Is a menu open now, as far as this can tell (``menu_mode_on``: what
        Windows says at this moment, False where it can't be read)."""
        return menu_mode_on or self._popups > 0 or (self.watch_wx and self._wx > 0)

    def wx_menu_opened(self, key: Hashable, menu_mode_on: bool) -> None:
        """wx's EVT_MENU_OPEN: a drop-down, or a menu item's shortcut key."""
        self._start(key, menu_mode_on)
        self._wx += 1

    def wx_menu_closed(self) -> None:
        self._wx = max(0, self._wx - 1)

    def menu_mode_started(self, key: Hashable, menu_mode_on: bool) -> None:
        """Windows' menu mode started (the menu bar, F10, a context menu).
        ``menu_mode_on`` is what Windows says now: the event can come late."""
        self._start(key, menu_mode_on)
        self.real = True

    def popup(self, opening: bool, key: Hashable = None, menu_mode_on: bool = False) -> None:
        """A context menu of the list's own, opening or returned."""
        if opening:
            self._start(key, menu_mode_on)
            self.real = True
            self._popups += 1
        else:
            self._popups = max(0, self._popups - 1)

    def moved_to(self, key: Hashable) -> None:
        """You arrowed to ``key``: no menu is open, so a capture of another row
        is over."""
        if self.active and key != self.key:
            self._end()

    def tick(self, menu_mode_on: bool, ready: bool) -> Optional[bool]:
        """The list's timer. ``ready``: the list's window is active and the
        focus is in it (no dialog of the command's is up). Ends the capture
        once no menu is open and it's ready; returns ``real`` then (write a
        held row if True), else None."""
        if not self.active:
            return None
        wx_waits = self.watch_wx and self._wx > 0
        if wx_waits and self._clock() - self._since > WX_MENU_MAX_S:
            wx_waits = False  # a close that never came
            self._wx = 0
        if menu_mode_on or self._popups or wx_waits or not ready:
            return None
        return self._end()

    def command_running(self, menu_mode_on: bool) -> bool:
        """After a real menu, with no menu open now: its command is running (or
        has just run). A held row is written in the command's own update,
        once, not again by the end of the capture just after (bld03's step 22)."""
        return self.active and self.real and not self.menu_open(menu_mode_on)

    # -- state ---------------------------------------------------------------------

    def _start(self, key: Hashable, menu_mode_on: bool) -> None:
        """A menu starts: captured afresh unless a menu is already open (a
        drop-down of the menu bar that's already up)."""
        if self.active and self.menu_open(menu_mode_on):
            return
        self.active = True
        self.key = key
        self.real = False
        self._since = self._clock()

    def _end(self) -> bool:
        real = self.real
        self.active = False
        self.key = None
        self.real = False
        self._wx = 0
        self._popups = 0
        return real
