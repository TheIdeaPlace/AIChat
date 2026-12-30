"""``AccessibleList``: the app's one list control (dev-notes/list-control.md, #876).

Every list gives it whole rows, every time, by key (``list_model.Row``); it
works out what changed (``list_model.plan``) and writes only that, with the
accessibility contract's events. What each list used to do for itself is here,
once:

- **The focus is a key.** Rows coming, going or sorted around it leave you on
  your row (#822, #853, #856); if your row goes, you're on its neighbour.
- **Without the focus, nothing is reported.** Rows are written and the
  selection moved at once, and no screen reader hears of it: the row is read
  once, by the list's own report, when the focus arrives. So a caller only
  says which row (``update``, ``focus_on``, ``remove``); the order of
  selecting and focusing can't be got wrong (#933).
- **The row you're on, changed.** With the focus in it, Windows' list box can't
  change a row's text without reporting focus on it again, so its new text is
  held as it was until you leave it or the list, or until a menu over the list
  is done; announced once instead when the list's ``Policy`` or the update says
  so. Elsewhere the row is written quietly: GTK's tree view and a Mac's table
  take new text with no event, and the next question gets it.
- **Menus** (``Policy.menus``, for lists with commands that act on their row).
  A list box keeps Windows' focus under an open menu, and what it reports
  then is read over the menu. So while one is open the newest rows wait, and
  nothing is told; they're written, once, as it closes. A command acts on
  the chat you were on as its menu started (``command_key``, ``list_target``,
  #826).
- **Loading.** ``set_busy`` says the rows are coming as the list's own state,
  without a placeholder row a screen reader could land on and then read late as
  whatever real row 1 is by then (#858, #861). Any update ends it. The app
  brings the focus with ``focus_when_ready``: after the rows, never before
  (``arrival``, #954).
- **Threads.** ``update`` is for the window's thread only. ``post`` takes rows
  from any thread; the newest are written once through ``wx.CallAfter``.
- **Its own name.** The label, which never changes under you; what changes goes
  in the description (#372, #797).

The widget is a ``wx.ListBox`` everywhere: Windows' LISTBOX, NSTableView on a
Mac, GtkTreeView on Linux. On Windows each row also answers screen readers as
an object of its own (``list_accessible``): the prototype's backing 2, approved
by ear in bld05. Its name reaches VoiceOver through ``mac_a11y`` and Orca
through ``gtk_a11y``, as the app's other lists' do.

Size (R13): rows are found by key through a map, never by scanning, so a screen
reader's questions and each update cost what the diff costs, which is linear in
the list's length.
"""
from __future__ import annotations

import threading
from dataclasses import dataclass, replace
from typing import Callable, Dict, Hashable, Iterable, List, Optional, Sequence

import wx

from .. import platform_paths
from ..list_model import KEEP, Landing, ListState, Plan, Row, plan
from ..list_target import CommandTarget
from . import a11y, gtk_a11y, list_accessible, mac_a11y, row_drawing
from .arrival import Arrival

IS_WINDOWS = wx.Platform == "__WXMSW__"
IS_MAC = wx.Platform == "__WXMAC__"

#: How often the list's timer looks at menus while a command's chat is captured.
MENU_TICK_MS = 50
#: A Mac: how long a capture outlives its menu. Nothing says which comes first
#: once a menu closes, its command or the list's next tick.
MAC_MENU_GRACE_S = 0.3
#: Windows: how long after Windows says a menu has ended the list stays as it
#: was (``_after_menu``). JAWS reads the row it held before the menu in answer
#: to that event, and must have done so first. A margin measured in the test
#: VM (#954), not anything Windows says.
MENU_END_REPORT_MS = 80


@dataclass(frozen=True)
class Policy:
    """A list's choices, where the contract leaves one.

    - ``focused_row``: what a change to the row you're on does. "quiet"
      (written with no event, or held where it can't be) or "announce" (read
      once).
    - ``renumber``: rows come or go above yours. "report" (focus reported on its
      new place once, 0.6.7 P5, so say-line follows your row) or "silent"
      (for rows going, until a menu over the list closes: ``_after_menu``).
      Rows coming in above yours report it once either way: Windows' caret
      stays behind, and only selecting your row again brings it along.
    - ``menus``: the list has menus (the menu bar's or its own context menu)
      whose commands act on its row: watch them, so ``command_key`` gives the
      chat you were on as the menu started (#826), and nothing in the list
      changes under an open menu. Off for a dialog's list with no menus.
    - ``steady_description``: the description changes often while you're in
      the list (a chat's state: working, done). On Linux ATK tells Orca of
      every new description, which it may say for the control you're on, so
      there a change waits while the list has the focus, and is made as the
      focus next arrives. Another list in its place (``switch``) or loading
      is told at once. Elsewhere nothing is told of it anyway.
    """
    focused_row: str = "quiet"
    renumber: str = "report"
    menus: bool = False
    steady_description: bool = False


def notify(window: wx.Window, event: int, child: int) -> None:
    """A WinEvent for ``window``'s client area, child ``child`` (0 the list,
    rows 1 up). Windows only."""
    if not IS_WINDOWS or not window:
        return
    platform_paths.notify_win_event(event, window.GetHandle(), wx.OBJID_CLIENT, child)


class _ListBox:
    """The list box and what it takes to keep the contract with it. The
    control works out *what* changes; this does it with the fewest, and the
    right, events.

    What Windows' list box can't do, and what this does instead (measured on
    CI, #822, #870, and in the prototype):

    - **No "row text changed".** wx rewrites a row by deleting and inserting
      it, and the selected row comes back selected, which reports focus on it
      again. So a change to the row you're on is held (``quiet``) or announced.
    - **A row selected or rewritten without the focus is reported too** (#933):
      ``a11y.unheard`` stops that. A selection that moved is told as a
      selection alone (``tell_selected``); the focus is reported as it arrives.
    - **The caret stays put when rows come or go above it.** Rows going are
      taken out so the caret never moves (``_delete``); then your row's focus is
      reported once at its new child id (P5; not with ``renumber="silent"``), or
      the next focus report repeats the old one and is dropped. Rows coming in
      leave the caret on a row above yours, so yours is selected again
      (``_select_row``), which reports it once at its new place.
    - **The last row.** Rewriting a row above a selected last row drops the
      caret onto the row above; a spare row stops it (``_set_row_text``).
    """

    def __init__(self, parent: wx.Window, owner: "AccessibleList", style: int, lines: int = 1):
        self.owner = owner
        self.rows: List[Row] = []
        #: Key to index, made again when next asked after the rows change.
        self._index: Optional[Dict[Hashable, int]] = {}
        self.state = ListState("")
        #: The index your row was last reported at, None if it wasn't.
        self.told_index: Optional[int] = None
        lines = lines if IS_WINDOWS else 1
        self.window = wx.ListBox(parent, style=wx.LB_SINGLE | style
                                 | (row_drawing.STYLE if lines > 1 else 0))
        #: What draws the rows, where they have more than one line (Windows).
        self.drawing = (row_drawing.RowDrawing(self.window, lines, self._look_at)
                        if lines > 1 else None)
        self.quiet_rewrite = not IS_WINDOWS
        self.acc = list_accessible.install(self.window, self)
        self.window.Bind(wx.EVT_LISTBOX, self._selected)
        self.window.Bind(wx.EVT_KILL_FOCUS, self._lost_focus)
        self.window.Bind(wx.EVT_SET_FOCUS, self._got_focus)
        #: A row of this list has had a description (Linux: ``describe_row``).
        self._described = False
        self.window.Bind(wx.EVT_LISTBOX_DCLICK, lambda e: owner._activated())
        # Before the dialog's own key handling, which would press its default
        # button on Enter, and before a window's EVT_CHAR_HOOK above the list.
        self.window.Bind(wx.EVT_CHAR_HOOK, self._key)
        self.window.Bind(wx.EVT_WINDOW_DESTROY, self._destroyed)

    def _selected(self, event):
        event.Skip()
        self.told_index = self.selected_index()
        self.describe_row()
        self.owner._user_moved()

    def _got_focus(self, event):
        event.Skip()
        if self.acc is not None:
            self.acc.arrived()
        self._told(self.focus_index())  # what the arrival reports
        self._show_description()  # what waited for you to leave (Linux)
        self.describe_row()

    def _lost_focus(self, event):
        event.Skip()
        self.owner._user_moved(arrowed=False)
        # A command's dialog: what waited for the menu is written now, unheard.
        wx.CallAfter(self.owner._after_menu_now)

    def _told(self, index: Optional[int]) -> None:
        """Your row was reported at ``index``. Not in menu mode: a screen
        reader goes back to the row it held before the menu as it ends, so
        a report made then isn't the one it has (#954)."""
        if not platform_paths.in_menu_mode():
            self.told_index = index

    def _key(self, event):
        if (event.GetKeyCode() in (wx.WXK_RETURN, wx.WXK_NUMPAD_ENTER)
                and not event.HasAnyModifiers() and self.owner._takes_enter):
            self.owner._activated()
            return
        event.Skip()

    def _destroyed(self, event):
        event.Skip()
        if event.GetEventObject() is not self.window:
            return  # a child's, passed up
        if self.acc is not None:
            # A row object a screen reader still holds answers as gone, and
            # nothing asks the gone list box anything.
            self.acc.dead = True
            self.acc.forget_rows([])
        self.owner._gone()

    # -- lookups --------------------------------------------------------------------

    def _set_rows(self, rows: Sequence[Row]) -> None:
        before, self.rows = self.rows, list(rows)
        self._index = None
        if self.drawing is not None and self.window:
            self.drawing.rows_changed(before, self.rows)

    def _look_at(self, index: int):
        row = self.row_at(index)
        return None if row is None else (row.text, row.look)

    def _keys(self) -> Dict[Hashable, int]:
        if self._index is None:
            self._index = {row.key: i for i, row in enumerate(self.rows)}
        return self._index

    def row_at(self, index: int) -> Optional[Row]:
        return self.rows[index] if 0 <= index < len(self.rows) else None

    def index_of(self, key) -> Optional[int]:
        return self._keys().get(key)

    def given_text(self, row: Row) -> str:
        """``row``'s text as last given (a held row's new text), else as shown."""
        given = self.owner._given.get(row.key)
        return given.text if given is not None else row.text

    def activates(self) -> bool:
        return self.owner._on_activate is not None

    def activate_if_alive(self, key: Hashable) -> None:
        if self.window:
            self.owner._activate(key)

    def has_focus(self) -> bool:
        return bool(self.window) and wx.Window.FindFocus() is self.window

    def selected_index(self) -> Optional[int]:
        index = self.window.GetSelection()
        return None if index == wx.NOT_FOUND else index

    def focus_index(self) -> Optional[int]:
        """The row with the keyboard focus: Windows' caret, which a screen
        reader reads and isn't always the selected row; elsewhere the selection."""
        if not self.rows:
            return None
        if IS_WINDOWS:
            if self.selected_index() is None:
                # Nothing selected (the list does that only when told): no
                # row is yours, whatever the caret's index says.
                return None
            caret = platform_paths.list_box_caret(self.window.GetHandle())
            return caret if caret is not None and 0 <= caret < len(self.rows) else None
        return self.selected_index()

    def row_rect(self, index: int) -> wx.Rect:
        found = platform_paths.list_box_item_rect(self.window.GetHandle(), index)
        if found is None:
            return wx.Rect()
        left, top, right, bottom = found
        corner = self.window.ClientToScreen(wx.Point(left, top))
        return wx.Rect(corner.x, corner.y, right - left, bottom - top)

    def row_visible(self, index: int) -> bool:
        rect = self.row_rect(index)
        return bool(rect.height) and self.window.GetScreenRect().Intersects(rect)

    def description(self) -> str:
        """The busy text while busy (the list's state, never a row), else its
        description."""
        return self.state.busy_text or self.state.description

    # -- the list's own name and state -----------------------------------------------

    def set_state(self, state: ListState) -> None:
        old = self.state
        self.state = state
        if state.label != old.label:
            # As every control is named: SetName, VoiceOver's and Orca's names,
            # the label before it tied to it (#616), the panels around it left
            # unnamed (#829). Its MSAA name is the accessible's (``state.label``):
            # a11y leaves this list's accessible as it is.
            a11y.set_accessible_name(self.window, state.label)
        description = self.description()
        if description != (old.busy_text or old.description) or not old.label:
            if IS_MAC:
                mac_a11y.set_help(self.window, description)
            elif (not self.owner.policy.steady_description or state.label != old.label
                    or state.busy_text != old.busy_text or not self.has_focus()):
                self._show_description()

    def _show_description(self) -> None:
        """Linux: the list's description as it is now. Never set to what it
        is: ATK reports every set as a change, and Orca may say it for the
        control you're on."""
        if not gtk_a11y.IS_LINUX or not self.window:
            return
        description = self.description()
        if (gtk_a11y.get_description(self.window) or "") != description:
            gtk_a11y.set_description(self.window, description)

    def describe_row(self) -> None:
        """Linux: the selected row's ``description`` where Orca reads it,
        after the row's own text (``gtk_a11y.set_row_description``, #11). Set
        as you arrive on a row, since GTK makes a row's accessible only when
        it's asked for. On Windows the accessible answers it; on a Mac it isn't
        given yet (the messages list's move adds it)."""
        if not gtk_a11y.IS_LINUX or not self.window:
            return
        index = self.selected_index()
        row = self.row_at(index) if index is not None else None
        if row is None or not (row.description or self._described):
            return
        self._described = self._described or bool(row.description)
        gtk_a11y.set_row_description(self.window, index, row.description)

    def unread(self) -> bool:
        """A screen reader is on its way to reading the empty row (``arrival``)."""
        return self.acc is not None and self.acc.unread()

    def was_read(self) -> bool:
        """A screen reader has read the empty row, or there's none to ask
        (``arrival`` asks only on Windows)."""
        return self.acc is None or self.acc.was_read()

    def announce_row(self, index: int) -> None:
        """A change to row ``index``'s name, told once, nothing rewritten."""
        notify(self.window, wx.ACC_EVENT_OBJECT_NAMECHANGE, index + 1)

    def tell_selected(self) -> None:
        """Another row was selected while the list hasn't the focus: one
        selection event, as Windows' list box sends, without the focus report
        it sends with it (#933)."""
        index = self.selected_index()
        if index is not None and self.window.IsShownOnScreen():
            notify(self.window, wx.ACC_EVENT_OBJECT_SELECTION, index + 1)

    # -- changes --------------------------------------------------------------------

    def fill(self, rows: Sequence[Row], focus: Optional[int],
             ready: Optional[ListState] = None) -> None:
        """Set, then one SetSelection: one focus report, on that row only,
        whatever was there before (measured, #870). No rows: no report on a row
        that isn't there; the empty or busy text is the list's state.

        ``ready``: the list was busy, and this is its state now, taken on once
        its rows are in and before one is selected. JAWS asks from inside this
        process, while they're still going in: it was told an 8,000-message
        chat had no messages (0.6.9 bld03). Until then the list is loading."""
        lb = self.window
        if ready is None:
            self._set_rows(rows)
        if self.acc is not None:
            self.acc.forget_rows([])  # every row re-created
        if not rows:
            lb.Clear()
        else:
            # Not painted, nor its scroll bar worked out, for each row as it
            # goes in: 8,000 took 1.9 seconds and take 0.02 (#312). With a
            # screen reader hearing of each row, 4.2 seconds and 0.7 (NVDA).
            if IS_WINDOWS:
                lb.Freeze()
            try:
                lb.Set([row.text for row in rows])
            finally:
                if IS_WINDOWS:
                    lb.Thaw()
        if ready is not None:
            if self.acc is not None:
                self.acc.keep_empty_row(self.state.busy_text if focus and self.has_focus()
                                        else "")
            self._set_rows(rows)
            self.set_state(ready)
        if not self.rows:
            return
        self._select_row(focus if focus is not None else 0)
        self._forget()

    def _in_place(self, plan: Plan) -> bool:
        """A sort that leaves your row where it was, and no row come or gone."""
        return (plan.focus is not None and not plan.removed and not plan.inserted
                and len(plan.rows) == len(self.rows) and self.focus_index() == plan.focus)

    def refills(self, plan: Plan) -> bool:
        """``plan`` writes every row, with one report on yours at the end."""
        return plan.kind == "fill" or (plan.kind == "reorder" and not self._in_place(plan))

    def apply(self, plan: Plan, announce_focused: bool, report_renumber: bool) -> None:
        lb = self.window
        if plan.kind == "reorder":
            if self._in_place(plan) and self.rows[plan.focus] == plan.rows[plan.focus]:
                # A sort that leaves your row where it was, unchanged: the other
                # rows rewritten in place, yours untouched, so nothing is reported
                # (the owner's decision after bld02). Rewriting rows that aren't
                # selected sends no focus.
                self._set_rows(plan.rows)
                for i, row in enumerate(plan.rows):
                    if i != plan.focus and lb.GetString(i) != row.text:
                        self._set_row_text(i, row.text, key=row.key)
                self._forget()
                return
            # A sort: every row written at once, one selection (#853, #869):
            # Windows reports focus on the row at its new place only.
            self.fill(plan.rows, plan.focus)
            return
        if not plan.rows:
            self.fill([], None)
            return
        # Kept in step with the list box as it changes, so a screen reader
        # asking during a delete or insert event gets the row that's there.
        if plan.removed:
            going = set(plan.removed)
            self._delete(plan.removed)
            self._set_rows([row for i, row in enumerate(self.rows) if i not in going])
        for i in plan.inserted:
            lb.Insert(plan.rows[i].text, i)
            self.rows.insert(i, plan.rows[i])
            self._index = None
        self._set_rows(plan.rows)
        rewrote_focus = False
        for i in plan.changed:
            if lb.GetString(i) != plan.rows[i].text:
                rewrote_focus = rewrote_focus or (i == plan.focus and lb.GetSelection() == i)
                announced = announce_focused and i == plan.focus
                # An announced change keeps the row's object, which accFocus may
                # have handed out, and is told as a name change on it (bld03).
                self._set_row_text(i, plan.rows[i].text, key=plan.rows[i].key,
                                   renew=not announced)
                if announced:
                    notify(lb, wx.ACC_EVENT_OBJECT_NAMECHANGE, i + 1)
        # Rewriting the selected row reselects it, which reports focus on it at
        # its place now: P5's report would be a second.
        fired = self._select_row(plan.focus) or rewrote_focus
        if (not fired and plan.focus_renumbered and report_renumber and IS_WINDOWS
                and self.has_focus()):
            # P5: your row's child id changed and Windows said nothing.
            self.report_place(plan.focus)
        self._forget()

    def lost(self) -> None:
        """The list box isn't as ``rows`` says: something raised part way."""
        self._set_rows([])
        self._forget()

    def report_place(self, index: int) -> None:
        """Focus reported on row ``index``, yours, where it is now."""
        self._told(index)
        notify(self.window, wx.ACC_EVENT_OBJECT_FOCUS, index + 1)

    def _forget(self) -> None:
        if self.acc is not None:
            self.acc.forget_rows(self._keys().keys())

    def _select_row(self, row: Optional[int]) -> bool:
        """``row`` selected with the caret on it; nothing if both already are
        (selecting a row again is read again). True if it selected. Reported
        only with the focus in the list."""
        if row is None:
            return False
        moved = self.place_cursor(row)
        if self.window.GetSelection() == row and (not IS_WINDOWS or self.focus_index() == row):
            return moved
        with a11y.unheard(self.window):
            self.window.SetSelection(row)
        self._selected_by_us(row)
        return True

    def _selected_by_us(self, row: int) -> None:
        """Selecting puts the caret there too, and with the focus reports it."""
        if self.has_focus():
            self._told(row)

    def place_cursor(self, row: Optional[int]) -> bool:
        """Linux: GTK's cursor on ``row``, which selects it too; nothing if
        it's there. wx's selection leaves the cursor behind, and it's what
        Orca reads as the list gets the focus and what the arrow keys go on
        from (#830). Before the selection, so Orca never gets the old row.
        True if it moved."""
        return row is not None and gtk_a11y.set_list_cursor(self.window, row)

    def _set_row_text(self, row: int, text: str, key: Hashable, renew: bool = True) -> None:
        lb = self.window
        if renew and self.acc is not None:
            self.acc.renew(key)
        if IS_WINDOWS and row == lb.GetSelection():
            with a11y.unheard(self.window):  # wx selects it again
                lb.SetString(row, text)
            self._selected_by_us(row)
            return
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
        """Rows out with the caret kept on the selected row and no focus event:
        the rows below yours out first, then the ones above, then those below
        back (as ``a11y.delete_rows``, measured on CI)."""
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


class AccessibleList:
    """One list. ``window`` is what goes in a sizer and takes the focus.

    ``on_activate(key)``: Enter, a double click or a screen reader's default
    action on a row (not an inert one). With none, Enter is left to the dialog
    (its default button). ``takes_enter`` False: Enter is left to the window's
    own keys, which open the row themselves (the main window's, where Enter
    can belong to an open menu on Linux).
    ``on_move(key)``: the focus moved to another row, by the user or by an
    update (your row went, or a landing moved you), once per move.
    ``on_ready()``: called once a busy list's rows are in, in place of the
    focus going to them if it was asked for (``arrival.land``), for a window
    with more to do then; it calls that itself.
    ``style``: more wx.ListBox styles (wx.LB_HSCROLL).
    ``lines``: draw each row on this many lines, on Windows (``row_drawing``,
    from ``Row.look``); what a row says is its ``text`` all the same."""

    def __init__(self, parent: wx.Window, state: ListState, policy: Policy = Policy(),
                 on_activate: Optional[Callable[[Hashable], None]] = None,
                 on_move: Optional[Callable[[Hashable], None]] = None, style: int = 0,
                 takes_enter: bool = True, on_ready: Optional[Callable[[], None]] = None,
                 on_unheard: Callable[[], None] = lambda: None, lines: int = 1):
        self.policy = policy
        self._on_ready = on_ready
        self._takes_enter = takes_enter and on_activate is not None
        self.state = state
        self._on_activate = on_activate
        self._on_move = on_move
        self._backing = _ListBox(parent, self, style, lines)
        #: The rows last given (``update``), whatever is shown, and by key.
        self._wanted: List[Row] = []
        self._given: Dict[Hashable, Row] = {}
        #: The key whose new text is held back while you're on it.
        self.held: Optional[Hashable] = None
        self._applying = False
        self._posted = None
        self._post_lock = threading.Lock()
        self._last_key = None
        self._alive = True
        self._top = parent.GetTopLevelParent()
        self._top.Bind(wx.EVT_ACTIVATE, self._activated_window)
        #: The newest rows given while a menu is open, until it closes.
        self._under_menu = None
        #: The list it's to become once the menu closes (``switch``).
        self._switch_due: Optional[ListState] = None
        self._empty_due = False  # ``report_empty`` asked for meanwhile
        self._empty_told = False  # and said, since the list last had rows
        #: The focus on its way here while the list is busy (``arrival``).
        #: ``on_unheard``: you came into the busy list, and nothing read its
        #: busy text.
        self.arrival = Arrival(self.window, unread=self._backing.unread,
                               was_read=self._backing.was_read, unheard=on_unheard)
        self._ready_rows = None  # rows waiting for ``arrival``
        self._place_due = None  # the timer for ``_after_menu``
        self._top.Bind(wx.EVT_CHAR_HOOK, self._key_in_window)
        self._popup: Optional[wx.Menu] = None  # the list's context menu, while open
        #: The chat a menu's command acts on (#826), under ``Policy.menus``.
        self.target = CommandTarget(watch_wx=not platform_paths.MENU_MODE_KNOWN and not IS_MAC,
                                    grace_s=MAC_MENU_GRACE_S if IS_MAC else 0.0)
        self._timer = None
        if policy.menus:
            self._timer = wx.Timer()
            self._timer.Bind(wx.EVT_TIMER, self._tick)
            self._top.Bind(wx.EVT_MENU_OPEN, self._menu_opened)
            self._top.Bind(wx.EVT_MENU_CLOSE, self._menu_closed)
            platform_paths.watch_menu_mode(self._menu_mode)
        self._backing.set_state(state)

    def _gone(self) -> None:
        """The list box was destroyed (its window closed): stop everything
        that could still call into it."""
        if not self._alive:
            return
        self._alive = False
        self.arrival.end()
        for timer in (self._timer, self._place_due):
            if timer is not None:
                timer.Stop()
        if self.policy.menus:
            platform_paths.unwatch_menu_mode(self._menu_mode)
            if self._top:
                self._top.Unbind(wx.EVT_MENU_OPEN, handler=self._menu_opened)
                self._top.Unbind(wx.EVT_MENU_CLOSE, handler=self._menu_closed)
        if self._top:
            self._top.Unbind(wx.EVT_ACTIVATE, handler=self._activated_window)
            self._top.Unbind(wx.EVT_CHAR_HOOK, handler=self._key_in_window)

    def _live(self) -> bool:
        return self._alive and bool(self._backing.window)

    # -- the window ---------------------------------------------------------------

    @property
    def window(self) -> wx.ListBox:
        return self._backing.window

    @property
    def drawn(self) -> bool:
        """Its rows are drawn from ``Row.look`` (``lines``, on Windows)."""
        return self._backing.drawing is not None

    def has_focus(self) -> bool:
        return self._backing.has_focus()

    def focus(self) -> None:
        """Keyboard focus into the list, unless it's there already: code that
        also selects or rewrites as it focuses sends a second report (#805, #828)."""
        if not self.has_focus():
            self.window.SetFocus()

    def focus_when_ready(self) -> None:
        """The app's own move into the list: as ``focus``, but while the list
        is busy the focus stays where it is until the rows are in, and then
        comes to the row landed on, read once. Not if you've moved, typed or
        left the window meanwhile. (Your own move, by Tab or a key for the
        list, is ``focus``: at once, into a list whose state is its busy text.)"""
        if self._live():
            self.arrival.ask()

    def _key_in_window(self, event) -> None:
        event.Skip()
        self.arrival.key(event)

    def focus_on(self, key: Hashable) -> None:
        """Keyboard focus into the list on ``key``'s row, read once (the
        session list's Alt+L, #830, #876). ``key`` None, or not in the list:
        the row you're on.

        In the list already, the row moves, and that's the one report. From
        elsewhere the row is selected first, which nothing hears of without
        the focus (GTK's cursor goes with it), and then the focus goes in: the
        list's own report is on the right row, as when you Tab to it. #933's
        two orders each went wrong on Windows: selected first, the row was
        reported twice; focused first, the old row was reported as well."""
        if not self._live():
            return
        if key is not None and self.will_have(key):
            self.update(self._wanted, Landing.on(key))
        self.focus()
        if self.target.active and not self._menu_is_open():
            # Moved by the menu's command, or since: what you do next is about
            # this row (a Mac's capture outlasts its menu, #954).
            self.target.finish()

    def remove(self, key: Hashable, focus: bool = False) -> None:
        """Row ``key`` out now, not at the next ``update``: you stay on your
        row, or if it was yours, on the one that takes its place. ``focus``:
        then the focus into the list, if it isn't there. Read once either way."""
        if not self._live():
            return
        if key in self._given:
            self.update([row for row in self._wanted if row.key != key])  # before the focus
        if focus:
            self.focus()

    def report_empty(self) -> None:
        """The list, focused, has just lost its last row: focus reported on
        Windows' empty row, which answers as the list's empty text (#649).
        Windows' list box says nothing when it empties, and a screen reader
        stays on the row that went. Sent through ``NotifyWinEvent``, which
        reaches a screen reader's hook (#942). Nothing on a Mac or Linux."""
        if self._holding():
            self._empty_due = True  # it empties, if it does, as the menu's over
            return
        if (self._live() and not self._backing.rows and self.has_focus()
                and not self._empty_told):
            self._empty_told = True
            notify(self.window, wx.ACC_EVENT_OBJECT_FOCUS, 1)

    # -- what it shows -------------------------------------------------------------

    @property
    def rows(self) -> List[Row]:
        """The rows as last given (a held row as it is now, not as shown)."""
        return list(self._wanted)

    def shown_rows(self) -> List[Row]:
        return list(self._backing.rows)

    def row(self, key: Hashable) -> Optional[Row]:
        """The row for ``key`` as last given."""
        return self._given.get(key)

    def index_of(self, key: Hashable) -> Optional[int]:
        return self._backing.index_of(key)

    def will_have(self, key: Hashable) -> bool:
        """``key``'s row is shown, or is waiting for a menu to be written
        (a command run as its menu closes, landing on a chat it added)."""
        return self.index_of(key) is not None or (self._waiting() and key in self._given)

    def _key_at(self, index: Optional[int]) -> Hashable:
        row = self._backing.row_at(index) if index is not None else None
        return row.key if row is not None else None

    @property
    def focused_key(self) -> Hashable:
        return self._key_at(self._backing.focus_index()) if self._live() else None

    @property
    def place_key(self) -> Hashable:
        """The row you'll be on once what waits for a menu is written: the one
        it's to land on, if it says; else the one you're on."""
        waiting = self._under_menu
        if waiting is not None and waiting[1].how == "key" and waiting[1].key in self._given:
            return waiting[1].key
        return self.selected_key

    @property
    def selected_key(self) -> Hashable:
        return self._key_at(self._backing.selected_index()) if self._live() else None

    def command_key(self) -> Hashable:
        """The row a command should act on: under ``Policy.menus``, the one you
        were on when the menu (or shortcut key) that runs it started, until the
        command has finished, a dialog it opens included; else the row you're
        on (#826). It may be gone from the list: a command says so rather than
        act on another. Read it as the command runs, not from a CallAfter."""
        return self.target.key if self.target.active else self.focused_key

    # -- changing it ----------------------------------------------------------------

    def set_state(self, state: ListState) -> None:
        """The list's label, description, empty and busy texts. Starting to be
        busy empties the list."""
        if not self._live():
            return
        if self._switch_due is not None:
            self.state = self._switch_due = state  # shown with the rest, as the menu's over
            return
        was_busy = bool(self.state.busy_text)
        self.state = state
        self._backing.set_state(state)
        if state.busy_text and not was_busy:
            self._forget_waiting()
            self.arrival.begin()
            self._empty()
        if was_busy and not state.busy_text:
            self._ready_rows = None
            self._land()

    def _forget_waiting(self) -> None:
        """What was given for the rows it has, and hasn't been written, is
        for nothing now."""
        self._wanted, self._given = [], {}
        self.held = self._under_menu = self._ready_rows = None
        self._empty_due = False  # it's loading, or another list, not empty
        self._empty_told = False  # and if it's empty after, that's news

    def _empty(self) -> None:
        self._applying = True  # emptying it isn't you arrowing
        try:
            self._backing.fill([], None)
        finally:
            self._applying = False

    def _land(self) -> None:
        """The rows are in, unheard: now the focus, if it was asked for."""
        if self._on_ready is not None:
            self._on_ready()
        else:
            self.arrival.land()

    def switch(self, state: ListState, rows: Sequence[Row] = (),
               landing: Landing = Landing()) -> None:
        """The list becomes another one, in place: a chat's messages, another
        chat's, Express. Its label and state first, so its first row isn't
        read as one of the last list's (#824), then every row at once: one
        report, on the row landed on, if you're in it. With ``busy_text``
        there are no rows yet: the next ``update`` brings them.

        Nothing given for the last list is written after this. Just after a
        menu over the list (the command that opens a chat is often one), it
        waits with everything else until a screen reader has read the row it
        held before the menu (``_after_menu``).

        ``arrival`` starts loading here unless it already is: a window that
        starts it itself, to know what it dropped, does so first."""
        if not wx.IsMainThread():
            raise RuntimeError("AccessibleList.switch is for the window's thread")
        if not self._live():
            return
        self._forget_waiting()
        rows = [] if state.busy_text else list(rows)
        if state.busy_text and not self.arrival.loading:
            self.arrival.begin()
        if self._holding():
            self.state = self._switch_due = state
            self._wanted, self._given = rows, {r.key: r for r in rows}
            if not state.busy_text:
                self._under_menu = (rows, landing, frozenset(), True)
            self._start_ticking()
            return
        self._switch_now(state)
        if not state.busy_text:
            self._apply(rows, landing, frozenset(), fresh=True)

    def _switch_now(self, state: ListState) -> None:
        self._switch_due = None
        self.state = state
        self._backing.set_state(state)
        if state.busy_text:
            self._empty()

    def set_busy(self, text: str) -> None:
        """The rows are on their way ("Loading messages…"): no rows, and the
        list says so in its state and description. The next ``update`` ends it,
        with rows or without."""
        self.set_state(replace(self.state, busy_text=text))

    def set_description(self, text: str) -> None:
        self.set_state(replace(self.state, description=text))

    def update(self, rows: Sequence[Row], landing: Landing = Landing(),
               announce: Iterable[Hashable] = (), fresh: bool = False) -> Optional[Plan]:
        """Show ``rows``. ``landing``: where the focus goes (KEEP: on your key).
        ``announce``: keys whose change should be read if you're on them.
        ``fresh``: write every row at once, with one report on yours if
        you're in the list, rather than work out what changed: for a change
        to most of them (other columns, tool activity shown).
        Returns what was done; None once the list is gone, or while a menu is
        open (``Policy.menus``) or just after one (``_holding``), when it
        waits."""
        if not wx.IsMainThread():
            raise RuntimeError("AccessibleList.update is for the window's thread: use post()")
        if not self._live():
            return None
        given = _merge(self._under_menu, (list(rows), landing, frozenset(announce), fresh))
        if self._holding():
            self._under_menu = given
            self._wanted, self._given = given[0], {r.key: r for r in given[0]}
            self._start_ticking()  # in case nothing else says it closed
            return None
        if self._switch_due is not None:
            self._switch_now(self._switch_due)  # the menu closed, and nothing has said so yet
        given = _merge(self._ready_rows, given)
        if self.state.busy_text and self.arrival.hold(self._apply_ready):
            self._ready_rows = given  # you've only just come into the empty list
            return None
        self._under_menu = self._ready_rows = None
        result = self._apply(*given)
        self._report_empty_due()
        return result

    def _apply_ready(self) -> None:
        ready, self._ready_rows = self._ready_rows, None
        if ready is not None and self._live():
            self.update(*ready)

    def _report_empty_due(self) -> None:
        """``report_empty``, asked for while a menu was open, now that what
        waited for the menu is written, whichever way it was."""
        due, self._empty_due = self._empty_due, False
        if due:
            self.report_empty()

    def post(self, rows: Sequence[Row], landing: Landing = Landing(),
             announce: Iterable[Hashable] = ()) -> None:
        """``update`` from any thread: the newest rows posted are written, once,
        on the window's thread. Announcements and a landing on a key aren't
        lost to a newer post (``_merge``)."""
        with self._post_lock:
            first = self._posted is None
            self._posted = _merge(self._posted,
                                  (list(rows), landing, frozenset(announce), False))
        if first:
            wx.CallAfter(self._flush_posted)

    def _flush_posted(self) -> None:
        with self._post_lock:
            posted, self._posted = self._posted, None
        if posted is not None and self._live():
            self.update(*posted)

    def write_held(self) -> None:
        """Write the held row's text now, though you're on it: a dialog over the
        list is done, and a screen reader reads your row as it comes back,
        from the list box's own text (JAWS read the old text, bld01). By key,
        at the row's place now. Nothing if nothing is held."""
        if self.held is None or not self._live() or self._holding():
            return  # a menu is open, or just over: nothing changes yet
        self._apply(self._wanted, Landing(), frozenset(), write=True)

    def _apply(self, rows: List[Row], landing: Landing, announce: frozenset,
               fresh: bool = False, write: bool = False) -> Plan:
        """``write``: hold nothing, not even the row you're on. ``fresh``:
        see ``update``."""
        backing = self._backing
        # Only while its window is the active one: on Windows has_focus is false
        # under a dialog anyway; this covers a toolkit that keeps the list
        # focused in an inactive window.
        focused = backing.has_focus() and bool(self._top) and self._top.IsActive()
        focused_key = self.focused_key
        before_key = self._last_key
        shown = backing.rows
        was_busy = bool(self.state.busy_text)
        if was_busy:
            # Any update ends busy, with rows or with none (an empty chat):
            # told to the list box as its rows go in (``fill``), and reported
            # to nobody. A state change on the list you're in had JAWS read
            # the list and your row again (0.6.9 bld03).
            self.state = replace(self.state, busy_text="")
        if rows:
            self._empty_told = False
        anew = not shown or was_busy or (fresh and bool(rows))
        previous_given = self._given
        selected_before = self.selected_key
        self._wanted = rows
        self._given = {r.key: r for r in rows}
        self.held = None
        wanted = rows
        announce_all = self.policy.focused_row == "announce"
        if (focused and not write and focused_key is not None and not backing.quiet_rewrite
                and not announce_all and focused_key not in announce):
            index = backing.index_of(focused_key)
            before = shown[index] if index is not None else None
            after = self._given.get(focused_key)
            if (before is not None and after is not None and before.text != after.text
                    # A sort that moves your row writes them all and reports
                    # yours once anyway: its new text goes with it.
                    and not backing.refills(plan(shown, rows, focused_key, landing,
                                                 was_empty=anew))):
                # Held as it is until you leave it, whatever the landing, so
                # a row being left isn't rewritten (and read) while selected.
                wanted = [replace(after, text=before.text, cells=before.cells, look=before.look)
                          if r.key == focused_key else r for r in rows]
                self.held = focused_key
        result = plan(shown, wanted, focused_key, landing, was_empty=anew)
        announce_focused = focused and result.focused_row_changed and (
            announce_all or result.focus_key in announce)
        # An announced change ends any hold on its row: if the row was held
        # showing what's now given, the screen doesn't change, but the change
        # from what was given before is told, once, as a name change (bld03).
        # Not on a fill (a sort): its one focus report reads the row.
        before_given = previous_given.get(result.focus_key)
        told_anyway = (not announce_focused and result.focus_key in announce
                       and result.kind != "fill" and not result.focus_moved_key
                       and before_given is not None and result.focus is not None
                       and before_given.text != result.rows[result.focus].text)
        self._applying = True
        try:
            if result.kind == "same" and backing.drawing is not None:
                backing._set_rows(result.rows)  # the same words, but maybe drawn differently
            if result.kind == "fill":
                backing.fill(result.rows, result.focus, self.state if was_busy else None)
            elif result.kind != "same":
                backing.apply(result, announce_focused, self.policy.renumber == "report")
            elif landing.how != KEEP:
                backing._select_row(result.focus)  # Windows' caret or GTK's cursor was elsewhere
            else:
                backing.place_cursor(result.focus)
        except Exception:
            # Half written: which row is whose isn't known, so none is
            # anyone's, and the next update writes them all.
            backing.lost()
            raise
        finally:
            self._applying = False
            if was_busy and backing.state is not self.state:
                backing.set_state(self.state)
        if self.selected_key != selected_before and not backing.has_focus():
            backing.tell_selected()
        if told_anyway and focused:
            backing.announce_row(result.focus)
        if result.kind != "same":
            backing.describe_row()
        if self.held is not None and result.focus_key != self.held:
            wx.CallAfter(self._settle)  # landed elsewhere: the held row can be written
        after_key = self.focused_key
        self._last_key = after_key
        if was_busy:
            self._land()
        if after_key != before_key and after_key is not None and self._on_move is not None:
            self._on_move(after_key)
        return result

    # -- menus (Policy.menus) ------------------------------------------------------------

    def _start_ticking(self) -> None:
        if (self._timer is not None and not self._timer.IsRunning() and self._live()
                and (self.target.active or self._waiting())):
            self._timer.Start(MENU_TICK_MS)

    def _waiting(self) -> bool:
        """Something is to be written once a menu is over."""
        return self._under_menu is not None or self._switch_due is not None

    def _menu_is_open(self) -> bool:
        return self.policy.menus and self.target.menu_open(platform_paths.in_menu_mode())

    def _holding(self) -> bool:
        """The list box mustn't change now: a menu is open, or on Windows one
        has just ended over the focused list (``_after_menu``)."""
        return self._menu_is_open() or (self._place_due is not None and self.has_focus())

    def _menu_done(self) -> None:
        """A menu has closed, or is just closing: what waited for it is
        written. If that moves you, or the rows above yours, your row is
        reported once, so its new text goes with it, held or not. If not, a
        change to your row that isn't to be heard stays held as it always is:
        a screen reader has just read your row as the menu ended, and Windows
        can't write it without reporting it, so it was read twice. Nothing if
        nothing waited."""
        waiting, self._under_menu = self._under_menu, None
        switch, self._switch_due = self._switch_due, None
        if not self._live():
            return
        if switch is not None:
            self._switch_now(switch)
        if waiting is None:
            return
        rows, landing, announce, fresh = waiting
        index = self._backing.focus_index()
        stays = (landing.how == KEEP and not fresh and index is not None
                 and [r.key for r in rows[:index + 1]]
                 == [r.key for r in self._backing.rows[:index + 1]])
        self._apply(rows, landing, announce, fresh=fresh, write=not stays)
        self._report_empty_due()

    def _after_menu_soon(self) -> None:
        """A menu has ended: ``_after_menu`` in a moment. Windows only:
        elsewhere what waited is written at the next tick with no menu open."""
        if not IS_WINDOWS or not self._live():
            return
        if self._place_due is not None:
            self._place_due.Stop()
        self._place_due = wx.CallLater(MENU_END_REPORT_MS, self._after_menu)

    def menu_wait_over(self) -> None:
        """Another menu is opening, or a row is being chosen for one (a
        right-click): what waits for the last menu is written now, so the
        rows, and the row the new menu captures, are as they are, not as they
        were before the last menu (#954's review of 74641e76)."""
        if self._place_due is not None and self._live() and not self._menu_is_open():
            self._place_due.Stop()
            self._after_menu()

    def _after_menu_now(self, left_window: bool = False) -> None:
        """The focus has left the list (a command's dialog) or its window:
        nothing waits for a screen reader here now."""
        if (self._place_due is not None and self._live()
                and (left_window or not self.has_focus())):
            self._place_due.Stop()
            self._after_menu()

    def _after_menu(self) -> None:
        """A moment after a menu ended (#954). From the menu's start until
        now the list box hasn't changed at all: as the menu ends, a screen
        reader reads the row it held before it, by its number, which a
        change would have given to another row. Now what waited for the menu
        is written once, and if your row's number is still not the one last
        reported (rows went from above it, which reports nothing), focus is
        reported on it where it is."""
        self._place_due = None
        if not self._live() or self._menu_is_open():
            return
        self._menu_done()
        backing = self._backing
        if not backing.rows or not (backing.has_focus() and self._top and self._top.IsActive()):
            return
        index = backing.focus_index()
        if index is not None and index != backing.told_index:
            backing.report_place(index)

    def _menu_opened(self, event) -> None:
        event.Skip()
        # A Mac sends menu-open for a menu that opens, and when it only checks
        # its items for a key, with no close to match. So it only captures;
        # whether a menu is still open is what the run loop says (_tick).
        self.target.wx_menu_opened(self.focused_key, platform_paths.in_menu_mode())
        self._start_ticking()

    def _menu_closed(self, event) -> None:
        event.Skip()
        if not IS_MAC:
            self.target.wx_menu_closed()

    def _menu_mode(self, on: bool, root=None) -> None:
        """Windows' menu mode started or ended, for a menu of this list's window."""
        if not self._live() or (root is not None and self._top
                                and root != self._top.GetHandle()):
            return
        if on:
            self.target.menu_mode_started(self.focused_key, platform_paths.in_menu_mode())
        else:
            self.target.menu_mode_ended()
            self._after_menu_soon()
        self._start_ticking()

    def _ready(self) -> bool:
        """No dialog of a command's is up: no modal wx dialog but the list's
        own window, and on Windows (where a native message box is invisible to
        wx) the list's window is the active one."""
        if any(isinstance(w, wx.Dialog) and w.IsModal() and w is not self._top
               for w in wx.GetTopLevelWindows()):
            return False
        return bool(self._top) and (self._top.IsActive() if platform_paths.MENU_MODE_KNOWN
                                    else True)

    def _tick(self, _event) -> None:
        """The list's timer while a command's chat is captured. Windows delivers
        its tick only when no other message waits, so after a menu's command.
        A Mac promises no such order: ``MAC_MENU_GRACE_S``."""
        if not self._live():
            if self._timer is not None:
                self._timer.Stop()
            return
        menu_mode = platform_paths.in_menu_mode()
        if IS_MAC and menu_mode and self.target.active:
            # Seen open, so the next menu along the bar goes on with this
            # capture (menu-open came before AppKit started tracking it).
            self.target.real = True
        if self._waiting() and not self._holding():
            self._menu_done()
        self.target.tick(menu_mode, self._ready())
        if not self.target.active and not self._waiting() and self._timer is not None:
            self._timer.Stop()

    def popup_menu(self, menu: wx.Menu, position=wx.DefaultPosition) -> None:
        """A context menu over the list. A command chosen from it runs inside
        PopupMenu, and acts on ``command_key``: the row you were on as it
        opened, under ``Policy.menus``."""
        self.menu_wait_over()
        if self.policy.menus:
            self.target.popup(True, self.focused_key, platform_paths.in_menu_mode())
            self._start_ticking()
            self._popup = menu
        try:
            self.window.PopupMenu(menu, position)
        finally:
            self._popup = None
            if self.policy.menus and self._live():
                self.target.popup(False)
                self._after_menu_soon()  # wx has run the command by now
            elif self._live():
                self.write_held()

    def menu_choice(self, menu: wx.Menu, position=wx.DefaultPosition) -> int:
        """A context menu over the list whose choice the caller runs itself
        once it has closed (``GetPopupMenuSelectionFromUser``): the chosen id,
        or wx.ID_NONE. Under ``Policy.menus`` the row you're on as it opens
        stays ``command_key`` while the caller runs the command (#826): the
        capture ends at the list's next timer tick, which comes after it."""
        self.menu_wait_over()
        if self.policy.menus:
            self.target.popup(True, self.focused_key, platform_paths.in_menu_mode())
            self._start_ticking()
            self._popup = menu
        try:
            return self.window.GetPopupMenuSelectionFromUser(menu, position)
        finally:
            self._popup = None
            if self.policy.menus and self._live():
                self.target.popup(False)
                self._after_menu_soon()  # after the caller's command, too
            elif self._live():
                self.write_held()

    # -- events from the list box ------------------------------------------------------

    def _user_moved(self, arrowed: bool = True) -> None:
        """The selection moved (``arrowed``), or the list lost the focus."""
        if self._applying or not self._live():
            return  # _apply reports the move once, at its end
        key = self.focused_key
        if arrowed:
            self.target.moved_to(key)  # no menu is open while you arrow
        if key != self._last_key:
            self._last_key = key
            if self._on_move is not None and key is not None:
                self._on_move(key)
        if self.held is not None:
            wx.CallAfter(self._settle)  # once the list has finished moving

    def _settle(self) -> None:
        """Write the held row once you've left it."""
        if self.held is None or not self._live():
            return
        if self.has_focus() and self.focused_key == self.held:
            return
        self.update(self._wanted)

    def _activated(self) -> None:
        self._activate(self.focused_key)

    def _activate(self, key: Hashable) -> None:
        row = self.row(key) if key is not None else None
        if row is not None and not row.inert and self._on_activate is not None:
            self._on_activate(key)

    def _activated_window(self, event) -> None:
        """The list's window activated again (a dialog over it closed, or
        Alt+Tab back): the held row written before wx gives the list its focus
        back, which happens after this, in the default handler. The list hasn't
        the focus yet, so nothing is reported but its arrival."""
        event.Skip()
        self._after_menu_now(left_window=True)
        if event.GetActive():
            self.write_held()
        else:
            self.arrival.cancel()


def _merge(older, newer):
    """Two waiting updates as one: the newer rows; every announcement of both;
    the newer landing, unless it's KEEP and the older asked for a place (a new
    chat to land on) that a routine refresh mustn't undo. Written anew if
    either was to be."""
    if older is None:
        return newer
    rows, landing, announce, fresh = newer
    if landing.how == KEEP and older[1].how != KEEP:
        landing = older[1]
    return rows, landing, frozenset(older[2]) | frozenset(announce), fresh or older[3]


__all__ = ["AccessibleList", "Policy", "Row", "ListState", "Landing"]
