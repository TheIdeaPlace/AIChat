"""When a list waits for a menu, and what it does when the menu is done
(dev-notes/list-control.md, "Menus"). Plain Python, so every case is tested
without a window (tests/test_hold.py).

The third local fix to this in the prototype (114fa2c8, 74650ebe, 822b6c26)
made a design review due; this is its result: one state machine in place of
flags. Two states:

- **Idle.** Updates are written as they come.
- **Menu.** A menu is over the list: updates wait (#826), merged into one.

It enters Menu when wx says a menu opened (EVT_MENU_OPEN: a drop-down, a
context menu, or a menu item's accelerator key, which Windows announces as a
menu opening) or Windows' menu mode starts (the menu bar, F10 with no
drop-down). It leaves when both have ended, at the next ``tick`` (the list's
timer, whose tick Windows delivers only when no other message waits, so after
the menu's command), when a dialog takes the focus (a command opened one: the
list is written under it), or at a failsafe deadline.

Context menus (``popup``) are counted apart from wx's menu-opens. Once a real
menu has been seen (menu mode, or a context menu), a wx menu-open still
counted is an accelerator's, whose close comes later, and doesn't keep the
hold. The failsafe is for a close that never comes: it doesn't apply while
Windows says a menu is really open.

Leaving gives a ``Release``: whatever waited is written once, with the
command's own update merged in (it came while still in Menu), and the row
you're on written even if held only when a real menu was seen (Windows' menu
mode, or a context menu): an accelerator's menu-open alone doesn't end a
hold (bld02's review, finding 3).
"""
from __future__ import annotations

import time
from dataclasses import dataclass
from typing import Callable, Optional

IDLE = "idle"
MENU = "menu"

#: The longest a menu holds a list's updates (#826, #869's failsafe).
MENU_HOLD_MAX_S = 60.0


@dataclass(frozen=True)
class Release:
    """The hold has ended. ``write_held``: write the row you're on even if
    held (a real menu was seen). ``why``: for the log."""
    write_held: bool
    why: str


class MenuHold:
    """The state, its inputs and the one clock. ``clock`` is replaceable for tests."""

    def __init__(self, clock: Callable[[], float] = time.monotonic):
        self._clock = clock
        self.state = IDLE
        self._wx_menus = 0
        self._popups = 0
        self._mode_on = False
        self._real = False    # Windows' menu mode or a context menu seen in this hold
        self._since = 0.0

    # -- inputs -------------------------------------------------------------------

    def menu_opened(self) -> None:
        """wx's EVT_MENU_OPEN (a drop-down, or an accelerator's)."""
        self._wx_menus += 1
        self._enter()

    def menu_closed(self) -> None:
        """wx's EVT_MENU_CLOSE. Leaving waits for the next tick."""
        self._wx_menus = max(0, self._wx_menus - 1)

    def menu_mode(self, on: bool) -> None:
        """Windows' menu mode started or ended (EVENT_SYSTEM_MENUSTART/END, or
        GetGUIThreadInfo sampled at a tick)."""
        if on:
            self._mode_on = True
            self._real = True
            self._enter()
        else:
            self._mode_on = False

    def popup(self, opening: bool) -> None:
        """A context menu of the list's own (``popup_menu``): a real menu,
        counted apart from wx's menu-opens (an accelerator that opened it has
        its own, whose close comes only after its handler returns)."""
        if opening:
            self._real = True
            self._popups += 1
            self._enter()
        else:
            self._popups = max(0, self._popups - 1)

    def dialog_took_focus(self) -> Optional[Release]:
        """The focus went to another window (a dialog a command opened) while
        in Menu: leave now, so the list is written under the dialog."""
        if self.state == MENU:
            return self._leave("a dialog took the focus")
        return None

    def tick(self) -> Optional[Release]:
        """The list's timer: leave once every menu and menu mode has ended,
        or at the failsafe."""
        if self.state != MENU:
            return None
        if self._mode_on or self._popups:
            return None  # a menu is really open: no failsafe for that
        if self._wx_menus == 0 or self._real:
            # Every menu is done. After a real menu, a wx menu-open still
            # counted is an accelerator's, whose close comes later.
            return self._leave("menu ended")
        if self._clock() - self._since > MENU_HOLD_MAX_S:
            return self._leave("failsafe")  # a close that never came
        return None

    # -- state ---------------------------------------------------------------------

    @property
    def holding(self) -> bool:
        return self.state == MENU

    @property
    def real(self) -> bool:
        """A real menu (Windows' menu mode, or a context menu) was seen in
        this hold: its release will write the row you're on even if held."""
        return self.state == MENU and self._real

    def _enter(self) -> None:
        if self.state == IDLE:
            self.state = MENU
            self._since = self._clock()

    def _leave(self, why: str) -> Release:
        release = Release(self._real, why)
        self.state = IDLE
        self._wx_menus = 0
        self._popups = 0
        self._mode_on = False
        self._real = False
        self._since = 0.0
        return release
