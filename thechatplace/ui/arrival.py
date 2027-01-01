"""``Arrival``: the keyboard focus on its way into a list whose rows are still
being read (dev-notes/list-control.md, "The focus and a list that's loading",
#954). ``list_control.AccessibleList`` has one, for its busy state; the main
window's messages list uses the same class until it moves onto that control.

Two cases, each with its own rule:

- **The app moves the focus** (``ask``): the focus stays where it is, the rows
  go in, unheard, with the right one selected, and then the focus goes to the
  list (``land``): one report, on that row. If you've moved, typed or gone to
  another window meanwhile, it stays with you. The main window doesn't wait
  when you're in a reply box another chat is taking (``_leave_reply_box``).
- **You move into the list yourself**: you're in an empty list, whose state is
  its busy text. Windows' list box reports focus on row 1 of an empty list as
  the focus arrives, and nothing stops it. A screen reader that asks about it
  late would find the first row to come there, and read it for that report and
  again for its own. So rows wait (``hold``) for a timer started as the focus
  arrived: Windows delivers a timer only when nothing else waits, the screen
  reader's questions included, so its firing means the arrival was dealt with.
  Except in a dialog that has just opened: a screen reader has the dialog to
  read first, and the row after it. So while one is still asking about the list,
  and hasn't read the empty row, the timer goes round again (``unread``).
  Rows that come after it wait for nothing, nor does a list you were in all
  along, or one you're not in.
  JAWS says "0 items" there and not the busy text (0.6.9 bld03), so if the
  timer ends with the empty row never read, ``unheard`` is called.
"""
from __future__ import annotations

from typing import Callable, Optional

import wx

from . import gtk_a11y

#: How long after you arrive in an empty, loading list its timer fires.
SETTLE_MS = 150
#: And again, while a screen reader is on its way to the empty row (``unread``),
#: up to this long after you arrived.
SETTLE_AGAIN_MS = 50
SETTLE_MOST_MS = 1000

#: Keys that move and type nothing by themselves: modifiers, and the ones a
#: screen reader uses as its own.
_IDLE_KEYS = {wx.WXK_SHIFT, wx.WXK_CONTROL, wx.WXK_RAW_CONTROL, wx.WXK_ALT, wx.WXK_CAPITAL,
              wx.WXK_NUMLOCK, wx.WXK_SCROLL, wx.WXK_INSERT, wx.WXK_NUMPAD_INSERT,
              wx.WXK_WINDOWS_LEFT, wx.WXK_WINDOWS_RIGHT}


class Arrival:
    """``window``: the list box. ``later(ms, call)``: a delayed call, as
    wx.CallLater (the main window's stops with it). ``unread()``: a screen
    reader is asking about the list and hasn't read its empty row yet.
    ``was_read()``: it has. ``unheard()``: you came into the list and nothing
    read its busy text."""

    def __init__(self, window: wx.Window, later: Callable = wx.CallLater,
                 unread: Callable[[], bool] = lambda: False,
                 was_read: Callable[[], bool] = lambda: True,
                 unheard: Callable[[], None] = lambda: None):
        self.window = window
        self._unread = unread
        self._was_read = was_read
        self._unheard = unheard
        self._later = later
        #: The rows aren't in yet.
        self.loading = False
        #: The busy text was read as you arrived in the empty list, or may
        #: yet be.
        self.heard = False
        self._pending = False
        self._was: Optional[wx.Window] = None
        self._settling: Optional[object] = None  # a token: the timer that counts
        self._held: Optional[Callable[[], None]] = None
        window.Bind(wx.EVT_SET_FOCUS, self._arrived)

    def begin(self) -> bool:
        """The list is loading, from now. What was on its way for whatever it
        loaded before is dropped; True if rows were being held for it."""
        dropped = self.end()
        self.loading = True
        return dropped

    def end(self) -> bool:
        """Nothing is loading any more, and nobody is to be moved. True if
        rows were being held."""
        dropped, self._held = self._held is not None, None
        self.loading = self.heard = self._pending = False
        self._was = self._settling = None
        return dropped

    # -- the app moving the focus ---------------------------------------------------

    def ask(self) -> None:
        """The focus into the list once its rows are in (``land``); at once if
        it isn't loading."""
        now = wx.Window.FindFocus()
        if now is self.window:
            return
        if not self.loading:
            self.window.SetFocus()
            return
        self._pending = True
        # In a dialog that's closing, or nowhere yet: where you'll be isn't
        # known, so only a key or leaving the window says you've moved.
        here = now is not None and now.GetTopLevelParent() is self.window.GetTopLevelParent()
        self._was = now if here else None

    def cancel(self) -> None:
        """You've gone somewhere else, or the app has put you there."""
        self._pending = False

    def key(self, event: wx.KeyEvent) -> None:
        """A key pressed in the window: you're doing something else now. Not
        a modifier, nor the key that asked, held a moment too long (wxGTK
        never says which keys repeat, so it isn't asked: a held Enter asks
        again there)."""
        held = wx.Platform != "__WXGTK__" and event.IsAutoRepeat()
        if self._pending and event.GetKeyCode() not in _IDLE_KEYS and not held:
            self.cancel()

    @property
    def coming(self) -> bool:
        """The focus is still to come here, and you're where you were."""
        return self._pending and (self._was is None or wx.Window.FindFocus() is self._was)

    # -- rows ready -------------------------------------------------------------------

    def hold(self, call: Callable[[], None]) -> bool:
        """The rows are ready: True if they must wait, and ``call`` is then
        run once your arrival in the empty list has been dealt with. The
        newest ``call`` is the one run."""
        if not self.loading or self._settling is None:
            return False
        if wx.Window.FindFocus() is not self.window:
            self._settling = None  # you left: nobody's listening here
            return False
        self._held = call
        return True

    @property
    def ready(self) -> bool:
        """The rows are read, only waiting to go in."""
        return self._held is not None

    def land(self, allowed: bool = True) -> None:
        """The rows are in, the right one selected: the focus after them, if
        it was asked for and you haven't moved. ``allowed`` False: something
        over the window has you now (a menu, a dialog)."""
        go = self.coming and allowed
        self.end()
        if go:
            self.window.SetFocus()
        elif wx.Window.FindFocus() is self.window:
            # You were in it already. Windows and a Mac report the row as it's
            # selected; GTK has to be made to.
            gtk_a11y.report_row(self.window, self.window.GetSelection())

    # -- you moving in ------------------------------------------------------------------

    def _arrived(self, event) -> None:
        event.Skip()
        if not self.loading or self.window.GetCount():
            return
        self._pending = False  # you're here
        if wx.Platform != "__WXMSW__":
            return
        self.heard = True
        token = self._settling = object()

        def settled(after=SETTLE_MS):
            if self._settling is not token:
                return
            if after < SETTLE_MOST_MS and self.window and self._unread():
                after += SETTLE_AGAIN_MS
                self._later(SETTLE_AGAIN_MS, lambda: settled(after))
                return
            self._settling = None
            call, self._held = self._held, None
            if call is not None:
                call()
            elif not self._was_read():
                self.heard = False
                self._unheard()
        self._later(SETTLE_MS, settled)


__all__ = ["Arrival", "SETTLE_AGAIN_MS", "SETTLE_MOST_MS", "SETTLE_MS"]
