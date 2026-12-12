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
  reply (#799), or until a menu or dialog over the list is done. Announced
  once instead when the list's ``Policy`` or the update says so.
- **Menus.** Rows change live under a menu, as in Windows' own list box. A
  command acts on the chat you were on as its menu started (``command_key``,
  ``target.CommandTarget``, #826), and a held row is written once a real menu
  is over. Holding rows while a menu is open (``hold.MenuHold``) is a policy,
  off by default since bld03.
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

from . import menumode
from .backings import BACKINGS
from .backings.base import IS_MAC, QUIET_REWRITE
from .hold import MENU_HOLD_MAX_S, MenuHold, Release
from .model import KEEP, Landing, ListState, Plan, Row, plan
from .target import CommandTarget

#: How often the list's timer looks at menus while one may be open.
MENU_TICK_MS = 50


@dataclass(frozen=True)
class Policy:
    """A list's choices, where the contract leaves one (each is an open
    question for the owner, dev-notes/list-control.md).

    - ``focused_row``: what a change to the row you're on does. "quiet"
      (written with no event, or held where it can't be) or "announce"
      (read once).
    - ``renumber``: rows come or go above yours. "report" (focus reported on
      its new place once, 0.6.7 P5) or "silent" (as Windows' own list does).
    - ``hold_during_menus``: rows wait while a menu is open (``MenuHold``).
      Off by default: the owner's decision after bld03 is that rows change
      live under a menu, as Windows' own list box does, and #826's safety
      comes from the command acting on the chat captured as the menu started
      (``command_key``), which happens under either policy.
    """
    focused_row: str = "quiet"
    renumber: str = "report"
    hold_during_menus: bool = False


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
        #: Whatever waits for the menu hold: rows and a state.
        self._queued = None
        self._queued_state: Optional[ListState] = None
        #: Fed only under ``hold_during_menus``.
        self.menus = MenuHold()
        #: The chat a menu's command acts on (#826).
        self.target = CommandTarget(watch_wx=not menumode.KNOWN)
        self._timer = wx.Timer()
        self._timer.Bind(wx.EVT_TIMER, self._tick)
        self._applying = False
        self._posted = None
        self._post_lock = threading.Lock()
        self._last_key = None
        self._top = parent.GetTopLevelParent()
        self._top.Bind(wx.EVT_MENU_OPEN, self._menu_opened)
        self._top.Bind(wx.EVT_MENU_CLOSE, self._menu_closed)
        self._top.Bind(wx.EVT_ACTIVATE, self._activated_window)
        menumode.watch(self._menu_mode)
        self.backing.set_state(state)

    def destroy(self) -> None:
        """The list and its window gone (a list swapped for another)."""
        if self._top:
            self._top.Unbind(wx.EVT_MENU_OPEN, handler=self._menu_opened)
            self._top.Unbind(wx.EVT_MENU_CLOSE, handler=self._menu_closed)
            self._top.Unbind(wx.EVT_ACTIVATE, handler=self._activated_window)
        menumode.unwatch(self._menu_mode)
        self._timer.Stop()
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
        """The rows as last given (the held row as it is now, not as shown),
        including any waiting for a menu."""
        if self._queued_state is not None and self._queued_state.busy_text and self._queued is None:
            return []  # a reload waits: the list will be empty
        return list(self._queued[0] if self._queued is not None else self._wanted)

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

    def command_key(self) -> Hashable:
        """The chat a command should act on: the one you were on when the
        menu (or shortcut key) that runs it started, until the command has
        finished, a dialog it opens included; else the row you're on. Rows
        change live under a menu, so the row selected when the command runs
        may be another chat's (#826). The chat may no longer be in the list
        (it went while the menu was open): a command says so rather than act
        on another. Read it as the command runs, not from a CallAfter or a
        CallLater, by when the capture has ended. Not on a Mac's menu bar,
        which isn't watched (``target``)."""
        return self.target.key if self.target.active else self.focused_key

    def _menu_mode_now(self) -> bool:
        return menumode.in_menu_mode() if menumode.KNOWN else False

    def _ready(self) -> bool:
        """No dialog of a command's is up: no modal wx dialog, and on Windows
        (where a native message box is invisible to wx) the list's window is
        the active one."""
        if any(isinstance(w, wx.Dialog) and w.IsModal() and w is not self._top
               for w in wx.GetTopLevelWindows()):
            return False  # not the list's own window, if that's a modal dialog
        return bool(self._top) and (self._top.IsActive() if menumode.KNOWN else True)

    def row(self, key: Hashable) -> Optional[Row]:
        """The row for ``key`` as last given (waiting for a menu included)."""
        return next((r for r in self.rows if r.key == key), None)

    # -- changing it ----------------------------------------------------------------

    def _holding(self) -> bool:
        return self.policy.hold_during_menus and self.menus.holding

    def set_state(self, state: ListState) -> None:
        """The list's label, description, empty and busy texts. Starting to
        be busy empties the list. Held while a menu is over the list, as rows are."""
        if self._holding():
            starts_busy = bool(state.busy_text) and not self._latest_state().busy_text
            self._queued_state = state
            if starts_busy:
                self._queued = None  # a new reload: rows that waited are older than it
            return
        self._set_state_now(state)

    def _set_state_now(self, state: ListState) -> None:
        was_busy = bool(self.state.busy_text)
        self.state = state
        self.backing.set_state(state)
        if state.busy_text and not was_busy:
            self._wanted = []
            self.held = None
            self._applying = True  # emptying it isn't you arrowing (a menu's capture stays)
            try:
                self.backing.fill([], None)
            finally:
                self._applying = False
        if bool(state.busy_text) != was_busy:
            self.backing.state_changed()

    def _latest_state(self) -> ListState:
        """The state as it will be: what waits for a menu, else what's shown."""
        return self._queued_state if self._queued_state is not None else self.state

    def set_busy(self, text: str) -> None:
        """The rows are on their way ("Loading messages…"): no rows, and the
        list says so in its state and description. The next ``update`` ends
        it, with rows or without."""
        self.set_state(replace(self._latest_state(), busy_text=text))

    def set_description(self, text: str) -> None:
        self.set_state(replace(self._latest_state(), description=text))

    def update(self, rows: Sequence[Row], landing: Landing = Landing(),
               announce: Iterable[Hashable] = ()) -> Optional[Plan]:
        """Show ``rows``. ``landing``: where the focus goes (KEEP: on your
        key). ``announce``: keys whose change should be read if you're on
        them. Returns what was done, or None if it's waiting for a menu."""
        if not wx.IsMainThread():
            raise RuntimeError("AccessibleList.update is for the window's thread: use post()")
        if self._holding():
            # Merged: a menu command's own update (it comes before the hold
            # ends) and what waited are written once, the newest rows winning.
            self._queued = _merge(self._queued, (list(rows), landing, frozenset(announce)))
            return None
        return self._apply(list(rows), landing, frozenset(announce))

    def write_held(self, why: str) -> None:
        """Write the held row's text now, though you're on it: a menu or
        dialog over the list is done, and a screen reader reads your row as it
        comes back, from the list box's own text (JAWS read the old text in
        bld01's acceptance test). The rows as last given, so it's by key, at
        the row's place now. Nothing if nothing is held, or a menu still holds."""
        if self.held is None or not self.backing.container or self._holding():
            return
        _log(f"write_held ({why}): {self.held!r}")
        self._apply(self._wanted, Landing(), frozenset(), write=True)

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
        (``write_held``, or a menu that's done)."""
        # A real menu is over: the first update that changes the row you're on
        # (its command's own, usually) writes it rather than hold it, wherever
        # the update puts it. Left to the capture's end just after, it was a
        # second report of the same row (bld03's step 22). Only once: later
        # updates hold again. An update that doesn't touch your row, or comes
        # while a dialog is up, doesn't use it up (bld04's review).
        menu_over = (not write and not self.policy.hold_during_menus and menumode.KNOWN
                     and self.target.command_running(menumode.in_menu_mode()))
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
        previous_given = {r.key: r for r in self._wanted}
        self._wanted = rows
        self.held = None
        wanted = rows
        announce_all = self.policy.focused_row == "announce"
        if (focused and not write and focused_key is not None
                and QUIET_REWRITE not in backing.caps
                and not announce_all and focused_key not in announce):
            before = next((r for r in shown if r.key == focused_key), None)
            after = next((r for r in rows if r.key == focused_key), None)
            if before is not None and after is not None and before.text != after.text \
                    and menu_over:
                self.target.wrote()  # written now, not held
            elif before is not None and after is not None and before.text != after.text:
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
        # An announced change ends any hold on its row (the owner's decision
        # after bld03): if the row was held showing what's now given (Ctrl+R's
        # reset held, then Ctrl+6), the screen doesn't change, but the change
        # from what was given before is still told, once, as a name change.
        before_given = previous_given.get(result.focus_key)
        # Not on a fill (a sort): its one focus report already reads the row.
        told_anyway = (not announce_focused and result.focus_key in announce
                       and result.kind != "fill"
                       and not result.focus_moved_key and before_given is not None
                       and result.focus is not None
                       and before_given.text != result.rows[result.focus].text)
        self._applying = True
        try:
            if result.kind == "fill":
                backing.fill(result.rows, result.focus)
            elif result.kind != "same":
                backing.apply(result, announce_focused, self.policy.renumber == "report")
        finally:
            self._applying = False
        if told_anyway and focused:
            backing.announce_row(result.focus)
        if self.held is not None and result.focus_key != self.held:
            wx.CallAfter(self._settle)  # landed elsewhere: the held row can be written
        after_key = self.focused_key
        self._last_key = after_key
        if after_key != before_key and after_key is not None and self._on_move is not None:
            self._on_move(after_key)
        return result

    # -- the menu hold ------------------------------------------------------------------

    def _start_ticking(self) -> None:
        if ((self.menus.holding or self.target.active) and not self._timer.IsRunning()
                and self.backing.container):
            self._timer.Start(MENU_TICK_MS)

    def _menu_opened(self, event) -> None:
        event.Skip()
        if IS_MAC:
            # A Mac sends menu-open when it checks a menu's items, with no
            # close to match (measured on CI: every update waited). There only
            # context menus (popup_menu) hold; the menu bar's command runs
            # after AppKit has closed the menu.
            return
        _log("menu opened")
        self.target.wx_menu_opened(self.focused_key, self._menu_mode_now())
        _log(f"target {self.target.key!r}")
        if self.policy.hold_during_menus:
            self.menus.menu_opened()
        self._start_ticking()

    def _menu_closed(self, event) -> None:
        event.Skip()
        if not IS_MAC:
            _log("menu closed")
            self.target.wx_menu_closed()
            if self.policy.hold_during_menus:
                self.menus.menu_closed()

    def _menu_mode(self, on: bool, root=None) -> None:
        """Windows' menu mode started or ended (``menumode``), for a menu of
        this list's window (another frame's menus aren't this list's)."""
        if root is not None and self._top and root != self._top.GetHandle():
            return
        _log(f"menu mode {'on' if on else 'off'}")
        if on:
            self.target.menu_mode_started(self.focused_key, self._menu_mode_now())
            _log(f"target {self.target.key!r}")
        else:
            self.target.menu_mode_ended()
        if self.policy.hold_during_menus:
            self.menus.menu_mode(on)
        self._start_ticking()

    def _tick(self, _event) -> None:
        """The list's timer, while holding. Windows delivers its tick only
        when no other message waits, so it comes after a menu's command; a
        wx.CallAfter came before it (bld02's acceptance test)."""
        if not self.backing.container:
            self._timer.Stop()
            return
        mode = self._menu_mode_now()
        if self.policy.hold_during_menus and self.menus.holding:
            if menumode.KNOWN:
                self.menus.menu_mode(mode)  # a missed event, caught
            # The focus check at the tick is for native dialogs on Windows; off
            # Windows a popup menu may leave wx with no focus while it's up.
            release = (self._dialog_release() if menumode.KNOWN else None) or self.menus.tick()
            if release is not None:
                self._release(release)
        write = self.target.tick(mode, self._ready())
        if write is not None:
            _log(f"target ended (write={write}) held={self.held!r}")
            if write and self.held is not None and not self.policy.hold_during_menus:
                # A real menu is over with no update since: the row you're on
                # is written now (acceptance proposal 1 of bld01).
                self._apply(self._wanted, Landing(), frozenset(), write=True)
        if not self.menus.holding and not self.target.active:
            self._timer.Stop()

    def _release(self, release: Release) -> None:
        """What waited for the menu, written once. With a real menu, the row
        you're on is written even if held (acceptance proposal 1); after an
        accelerator's menu-open alone, it stays held (bld02's review)."""
        _log(f"release ({release.why}): write_held={release.write_held} held={self.held!r}")
        if not self.backing.container:
            return
        state, self._queued_state = self._queued_state, None
        if state is not None:
            self._set_state_now(state)
        queued, self._queued = self._queued, None
        if queued is not None:
            self._apply(*queued, write=release.write_held)
        elif self.held is not None and release.write_held:
            self._apply(self._wanted, Landing(), frozenset(), write=True)
        if self.held is not None:
            self._settle()  # moved off a held row while the menu held it

    def popup_menu(self, menu: wx.Menu) -> None:
        """A context menu over the list. A wx command chosen from it runs
        inside PopupMenu, and acts on the chat you were on as it opened
        (``command_key``); under ``hold_during_menus`` rows wait meanwhile."""
        self.target.popup(True, self.focused_key, self._menu_mode_now())
        if self.policy.hold_during_menus:
            self.menus.popup(True)
        self._start_ticking()
        try:
            self.backing.window.PopupMenu(menu)
        finally:
            self.target.popup(False)
            if self.policy.hold_during_menus:
                self.menus.popup(False)
            # wx has run the command chosen by the time PopupMenu returns, and
            # the menu is gone: release now, not at the next tick. The trace
            # of bld02's step 14 showed JAWS reading the chat that went, as the
            # menu ended, in the ~50 ms before the tick wrote the change.
            self._tick(None)

    # -- events from the backing ------------------------------------------------------

    def _user_moved(self, arrowed: bool = True) -> None:
        """The backing's selection moved (``arrowed``), or the list lost the
        focus."""
        if self._applying:
            return  # _apply reports the move once, at its end
        self.backing.caret_moved()
        if self.menus.holding:
            wx.CallAfter(self._focus_left_for_dialog)
        key = self.focused_key
        if arrowed:
            self.target.moved_to(key)  # no menu is open while you arrow
        if key != self._last_key:
            self._last_key = key
            if self._on_move is not None and key is not None:
                self._on_move(key)
        if self.held is not None:
            wx.CallAfter(self._settle)  # once the list has finished moving

    def _dialog_release(self) -> Optional[Release]:
        """The focus is outside this list's window while a menu holds it: a
        dialog a menu command opened (a wx one, or a native message box or
        file dialog, where wx sees no focus at all), another app (Alt+Tab), or
        a non-wx child. The hold ends, so the list is written under the dialog,
        not after it with its focus back. Focus doesn't move while the menu
        bar or a popup menu is up, so this can't end a real menu early."""
        if not self.menus.holding or menumode.in_menu_mode():
            return None
        focus = wx.Window.FindFocus()
        top = focus.GetTopLevelParent() if focus is not None else None
        if top is self._top:
            return None
        return self.menus.dialog_took_focus()

    def _focus_left_for_dialog(self) -> None:
        """After the list lost the focus: the same check, at once for a wx
        dialog (its loop runs wx.CallAfter); the tick does it under a native
        one, whose loop runs only timers."""
        release = self._dialog_release()
        if release is not None:
            self._release(release)

    def _settle(self) -> None:
        """Write the held row once you've left it (through ``update``, so a
        menu still holds it)."""
        if self.held is None or not self.backing.container or self._holding():
            return  # holding: the release writes it, with the newer rows
        if self.has_focus() and self.focused_key == self.held:
            return
        self.update(self._wanted)

    def _activated(self) -> None:
        key = self.focused_key
        row = self.row(key) if key is not None else None
        if row is not None and not row.inert and self._on_activate is not None:
            self._on_activate(key)

    def _activated_window(self, event) -> None:
        """The list's window activated again (a dialog over it closed, or
        Alt+Tab back): the held row written before wx gives the list its
        focus back, which happens after this, in the default handler."""
        event.Skip()
        if event.GetActive():
            self.write_held("window activated")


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
