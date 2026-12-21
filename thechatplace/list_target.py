"""The chat a menu command acts on, whatever becomes of its row meanwhile
(dev-notes/list-control.md, #826, #876).
Plain Python, so every case is tested without a window
(tests/test_list_target.py). ``ui.list_control`` feeds it, for a list whose
``Policy`` has ``menus`` on.

Two questions:

- **Which chat does a command act on?** The one you were on as the menu
  started (#826). A menu starting afresh captures afresh: one that isn't a
  drop-down or submenu of a menu still open, or one starting after the last
  menu was over. The capture lasts until the command has finished: the
  list's next timer tick with no menu open and no dialog of the command's up
  (``ready``). A dialog the command opens keeps it, so a command that asks
  first still acts on your chat. Arrowing to another row ends it at once (a
  menu can't be open then). A command reads it as it runs, not later.
- **When is a held row written?** After a real menu (Windows' menu mode, or a
  context menu): once the menu is over, by the first update after it (the
  command's own, usually: ``command_running``, then ``wrote``), else when the
  capture ends. A menu item's shortcut key alone is no real menu and writes
  nothing.

Where Windows' menu mode can't be read, wx's balanced menu-open and close
say a menu is open (Linux), with a failsafe for a close that never comes. A
Mac sends menu-open with no close, also when it only checks items for a key:
there menu-open captures, and AppKit's run loop says whether a menu is still
open, given as ``menu_mode_on`` (``platform_paths.in_menu_mode``). Nothing there
says a tick can't come between a menu closing and its command, or between
menu-open and the menu, so a capture lasts ``grace_s`` more, counted from the
first tick that finds no menu open and no dialog up: counted from when a menu
was last seen open, a stall longer than that ended it before its command ran.
"""
from __future__ import annotations

import time
from typing import Callable, Hashable, Optional

#: The longest a capture lasts on wx's menu events alone (no menu mode to read).
WX_MENU_MAX_S = 60.0


class CommandTarget:
    """``watch_wx``: count wx's menu-open and close as a menu being open
    (where Windows' menu mode can't be read). ``grace_s``: how long a capture
    lasts after a tick first finds it over, where a tick could come before the
    menu's command (a Mac)."""

    def __init__(self, watch_wx: bool, clock: Callable[[], float] = time.monotonic,
                 grace_s: float = 0.0):
        self.watch_wx = watch_wx
        self.grace_s = grace_s
        self._clock = clock
        self.active = False
        self.key: Hashable = None
        #: A real menu (menu mode, or a context menu) was seen in this capture.
        self.real = False
        self._over = False      # the captured menu is over (its command may run)
        self._written = False   # the held row was written since it ended
        self._owed = False      # a held-row write carried from the last capture
        self._wx = 0
        self._popups = 0
        self._since = 0.0
        self._over_at: Optional[float] = None  # the first tick to find no menu or dialog up

    # -- inputs -------------------------------------------------------------------

    def menu_open(self, menu_mode_on: bool) -> bool:
        """Is a menu open now, as far as this can tell (``menu_mode_on``: what
        Windows says at this moment, False where it can't be read)."""
        return menu_mode_on or self._popups > 0 or (self.watch_wx and self._wx > 0)

    def wx_menu_opened(self, key: Hashable, menu_mode_on: bool) -> None:
        """wx's EVT_MENU_OPEN: a drop-down, or a menu item's shortcut key."""
        self._start(key, menu_mode_on)
        self._over_at = None
        self._wx += 1
        if menu_mode_on:
            self.real = True  # a drop-down in menu mode: its menu-start event may come late

    def wx_menu_closed(self) -> None:
        self._wx = max(0, self._wx - 1)

    def menu_mode_started(self, key: Hashable, menu_mode_on: bool) -> None:
        """Windows' menu mode started (the menu bar, F10, a context menu).
        ``menu_mode_on`` is what Windows says now: the event can come late."""
        self._start(key, menu_mode_on)
        self.real = True

    def menu_mode_ended(self) -> None:
        """Windows' menu mode ended: unless a context menu is still running
        its command, the captured menu is over."""
        if self.active and self.real and not self._popups:
            self._over = True

    def popup(self, opening: bool, key: Hashable = None, menu_mode_on: bool = False) -> None:
        """A context menu of the list's own, opening or returned."""
        if opening:
            self._start(key, menu_mode_on)
            self.real = True
            self._popups += 1
        else:
            self._popups = max(0, self._popups - 1)
            if self.active and not self._popups:
                self._over = True

    def moved_to(self, key: Hashable) -> None:
        """You arrowed to ``key``: no menu is open, so a capture of another row
        is over."""
        if self.active and key != self.key:
            self._end()

    def finish(self) -> bool:
        """The command has moved you itself: the capture is over now, whatever
        is left of its time. True if the held row is still to be written."""
        return self._end()

    def tick(self, menu_mode_on: bool, ready: bool) -> Optional[bool]:
        """The list's timer. ``ready``: no dialog of the command's is up.
        Ends the capture once no menu is open and it's ready; returns True
        then if the held row is still to be written (a real menu, and no
        update has written it), else False; None while it lasts."""
        if not self.active:
            return None
        # Not "a menu-start event missed" from menu_mode_on: Windows' menu mode
        # is the whole thread's (another frame's menu, a dialog's edit-box
        # menu), so only this window's events make a menu real.
        if not menu_mode_on and self.real and not self._popups:
            self._over = True
        wx_waits = self.watch_wx and self._wx > 0
        if wx_waits and self._clock() - self._since > WX_MENU_MAX_S:
            wx_waits = False  # a close that never came
            self._wx = 0
        if menu_mode_on or self._popups or wx_waits or not ready:
            self._over_at = None
            return None
        if self._over_at is None:
            self._over_at = self._clock()
        if self._clock() - self._over_at < self.grace_s:
            return None
        return self._end()

    def command_running(self, menu_mode_on: bool) -> bool:
        """After a real menu, with no menu open now, and the held row not yet
        written: an update now writes it, once (``wrote``), rather than leave
        it to the end of the capture, a second report (bld03's step 22). A
        context menu's command runs inside PopupMenu, with the popup still
        counted; where menu mode can be read, that it's off is enough."""
        if not (self.active and (self.real or self._owed)) or self._written or menu_mode_on:
            return False
        if self.watch_wx:
            return not self._popups and not self._wx
        return True

    def wrote(self) -> None:
        """The held row was written by an update after the menu: later updates
        hold as usual again, and the capture's end writes nothing."""
        self._written = True

    # -- state ---------------------------------------------------------------------

    def _start(self, key: Hashable, menu_mode_on: bool) -> None:
        """A menu starts: captured afresh unless it continues the captured
        menu (a drop-down or submenu of it, or its late menu-start event)."""
        if self.active and not self._over and self._continues(menu_mode_on):
            return
        owed = self._end()
        self.active = True
        self.key = key
        self._since = self._clock()
        # The last capture's held-row write, not yet made (a real menu, then
        # Escape, then a shortcut key before the tick), carries over: apart
        # from ``real``, so a shortcut key's capture still hosts no drop-down.
        self._owed = owed

    def _continues(self, menu_mode_on: bool) -> bool:
        if self._popups:
            return True
        if self.watch_wx:
            return self._wx > 0
        # Windows: the menu bar's drop-downs come in menu mode, once a real
        # menu was seen. A shortcut key's capture never hosts a drop-down.
        return menu_mode_on and self.real

    def _end(self) -> bool:
        write = self.active and (self.real or self._owed) and not self._written
        self.active = False
        self._over_at = None
        self._owed = False
        self.key = None
        self.real = False
        self._over = False
        self._written = False
        self._wx = 0
        self._popups = 0
        return write
