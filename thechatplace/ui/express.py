"""Express (#737): the window's side of ``express.py``.

The Express row is the session list's first row while Settings (or View,
Express) has it on. Enter on it shows, in the messages list, one row per
chat the session list is showing: its name, provider, status and newest line. In
that list Enter opens the chat, Shift+Enter reads its whole latest reply,
R replies to it by name and Escape goes back to the session list. The
Applications key or Shift+F10 opens its menu. Delete hides it and
Shift+Delete asks to delete a supported chat permanently. Go to
Express (#824) goes there from anywhere in the window, and back again.

Nothing here knows a provider: rows are the snapshot's ``SessionInfo``s,
and a reply goes through the same sends as the reply box (``_send_claude``,
``_send_codex_owned``, ``_agent_send_from_box``), which take the chat they
send to rather than the open one. A Codex or Copilot chat that isn't ready
yet is got ready first, as Send Reply to Another Chat's are, with the
message waiting in ``_relay_waiting`` (so quitting warns about it, and a
failure puts it in that chat's reply box).
"""
from __future__ import annotations

import time
from dataclasses import dataclass, replace
from types import SimpleNamespace
from typing import List, Optional, Tuple

import wx

from .. import express, lists
from ..agents import AGENTS
from ..providers.imported import IMPORTED
from ..express import EXPRESS_KEY, ExpressRow
from ..sessions import (EXPRESS_FIELD_IDS, EXPRESS_FIELDS, DEFAULT_EXPRESS_FIELDS,
                        FIELD_ACTIVITY, FIELD_LAST_MESSAGE, FIELD_LAST_REPLY,
                        RUNTIME_PROVIDERS, WORKING,
                        SessionInfo,
                        clean_express_fields,
                        field_short_name)
from .. import session_filter as sf
from ..relay import provider_name
from ..transcript import ASSISTANT, ChatMessage
from . import gtk_a11y, mac_a11y
from .a11y import delete_rows, refresh_list_item, select_row, set_accessible_name, set_row_text
from .dialogs import (ContinueHereQuestionDialog, ExpressReplyDialog, ListsDialog,
                      SessionColumnsDialog)

#: Not a chat's open generation (they count up from 0): a chat Express got
#: ready isn't taken for the open one's (``_prepare_codex_owned``).
_EXPRESS_PREPARING = -1


@dataclass
class _Place:
    """Where Go to Express was pressed (#824), for the next press in Express
    to go back to."""
    #: The control with the focus, and the session list's row.
    control: Optional[wx.Window]
    row: Optional[str]
    #: The open chat as it was, None if there was none, and since then:
    #: deleted (``_leave_list``), the snapshot perhaps not saying so yet.
    chat: Optional[SessionInfo] = None
    deleted: bool = False
    #: The message you were on (``_message_here``), and the reply box's text
    #: with its selection, if the chat has a reply box.
    message: Optional[tuple] = None
    reply: Optional[Tuple[str, Tuple[int, int]]] = None
    #: The control was the reply area's, where the reply box or the note is.
    in_reply: bool = False


class ExpressView:
    """Mixed into ``MainFrame``; ``_express_init`` sets its state up."""

    def _express_init(self):
        #: The messages list is showing Express rather than a chat.
        self._express_open = False
        #: Lists is open on a reply (``express_lists``), so it isn't opened twice.
        self._express_lists_open = False
        #: The chats in the list, in its order, and each row's chat.
        self._express_keys: List[str] = []
        self._express_rows = {}
        #: The session list's view and filter when the rows were last filled.
        self._express_view = None
        #: The chat the view no longer shows that's kept as you're on it
        #: (``_express_shown``), and whether the selection has moved to a chat
        #: you haven't been read yet (``_express_selected``).
        self._express_kept: Optional[str] = None
        self._express_unheard = False
        #: What each row should say now, and the chats and their bases as
        #: they are now (``_express_fill``, ``_express_on_select``).
        self._express_lines = {}
        self._express_fresh = ({}, {})
        self._express_select_bound = False
        #: View, Sort Express's radio items, by order (``_fill_express_sort_menu``).
        self.express_sort_items = {}
        #: The selected row's text without its clock, so a tick doesn't make
        #: a screen reader read it again (as the session list does).
        self._express_steady = {}
        #: Where Go to Express was pressed (#824). Only while Express is open,
        #: and not once it's been opened by its row.
        self._express_place: Optional[_Place] = None
        #: Linux: Go to Express's key while it's down (_express_key_held).
        self._express_held: Optional[int] = None

    def _express_build_note(self, parent, sizer):
        """Where the reply box would be while Express is open: "About
        replying:" and a one-line read-only box saying how to reply. A box,
        not a label, so Tab and F6 stop on it and a screen reader reads it,
        as the desktop chats' note; one line, as that's all it says, so the
        list keeps the room (#737).

        A multi-line box sized to one line, not a one-line box: on Windows a
        read-only one-line box isn't a Tab stop (wx's
        AcceptsFocusFromKeyboard says no), so Tab went from the list straight
        to Show tool activity. The desktop chats' note is multi-line too."""
        self.express_note_panel = wx.Panel(parent)
        row = wx.BoxSizer(wx.HORIZONTAL)
        row.Add(wx.StaticText(self.express_note_panel, label="About replying:"), 0,
                wx.ALIGN_CENTER_VERTICAL | wx.RIGHT, 6)
        self.express_note = wx.TextCtrl(
            self.express_note_panel, value=express.REPLY_NOTE,
            style=wx.TE_MULTILINE | wx.TE_READONLY | wx.TE_RICH2 | wx.TE_NO_VSCROLL)
        set_accessible_name(self.express_note, "About replying")
        one_line = self.express_note.GetSizeFromTextSize(
            self.express_note.GetTextExtent(express.REPLY_NOTE))
        self.express_note.SetMinSize((-1, one_line.height))
        row.Add(self.express_note, 1, wx.ALIGN_CENTER_VERTICAL)
        self.express_note_panel.SetSizer(row)
        sizer.Add(self.express_note_panel, 0, wx.EXPAND | wx.LEFT | wx.RIGHT | wx.TOP, 8)
        self.express_note_panel.Hide()

    # -- the session list's row -----------------------------------------------

    def _express_listed(self, shown) -> List[SessionInfo]:
        """Every chat Express could show, newest first, each as the snapshot
        has it now (nothing held back: Express is what each chat is doing);
        the first ``express_count`` are the list."""
        rows = [s for s in shown if s.key != EXPRESS_KEY]
        return express.chats(rows, len(rows))

    def _express_sorted(self, rows) -> List[SessionInfo]:
        """``rows`` in View, Sort Express's order."""
        return express.sort(rows, self.speech.express_order, self.speech.session_order)

    def _with_express_row(self, sessions):
        """``sessions`` with the Express row first, when Express is on."""
        if not self.speech.express_enabled:
            return list(sessions)
        rows = self._express_listed(sessions)[:self.speech.express_count]
        return [ExpressRow(express.summary(rows))] + [s for s in sessions if s.key != EXPRESS_KEY]

    # -- opening and leaving ----------------------------------------------------

    def open_express(self):
        """Enter on the Express row: the list in the messages list, on the
        newest chat. Coming back to it puts it in order again."""
        if not self.speech.express_enabled:
            self._feedback("Express is off. View, Express turns it on.")
            return
        self._express_place = None  # go_to_express sets it once this is done
        if self._express_open:
            self._express_fill(frozen=False, select_first=True)
            self.chat_list.SetFocus()
            self._feedback(f"Back in {express.heading(len(self._express_keys))}.")
            return
        if self._open is not None:
            # Leaving a chat for Express, as for another chat: what's in its
            # reply box is kept, and a message waiting for it to get ready
            # goes in there too.
            self._save_draft()
            self._drop_waiting_relay(going_to=SimpleNamespace(key=EXPRESS_KEY))
            # Express's rows go straight in below, so "No session loaded"
            # isn't read on the way from the chat's messages (#824).
            self.unload_session(show_nothing=False)
        if not self._express_select_bound:
            self.chat_list.Bind(wx.EVT_LISTBOX, self._express_on_select)
            self._express_select_bound = True
        self._express_open = True
        self._express_keys = []
        self._express_rows = {}
        self._express_steady = {}
        self.session_heading.set_text("Express: what each chat is doing. "
                                      "Enter opens a chat, R replies to it.")
        self.SetTitle(f"Express — {self._app_name()}")
        try:
            self._express_fill(frozen=False, select_first=True, status=False)
        finally:
            # Even if the rows couldn't all be written (the next refresh does
            # it): no chat is open now, so you mustn't be left in its reply box.
            self._express_arrive()

    def _express_arrive(self):
        """The focus goes straight to the rows, and only then is what you came
        from changed (#824): hiding the reply box or the status bar's button
        you were on would drop the focus on something else on the way, and
        moving the session list's row with you on it would read that row
        first. From a chat's messages the focus is there already; setting it
        again can be read twice (#468)."""
        if wx.Window.FindFocus() is not self.chat_list:
            self.chat_list.SetFocus()
        self._express_select_row(EXPRESS_KEY)
        self._update_status_session()
        self._update_status_context()
        self.own_reply.Hide()
        self.desktop_reply.Hide()
        self.express_note_panel.Show()
        self.session_view.Layout()

    @staticmethod
    def _app_name():
        from .main_frame import APP_NAME  # imported by now: it mixes this in
        return APP_NAME

    def _express_select_row(self, key: Optional[str]):
        """The session list on ``key``'s row, if it has one and isn't there."""
        self._select_session_row(key)

    def _express_close(self, show_nothing=False, hide_note=True):
        """Express leaves the messages list: a chat is being opened, or
        Express was turned off (``show_nothing``). ``hide_note`` False leaves
        the note for ``_express_land`` to hide once the focus is off it."""
        if not self._express_open:
            return
        self._express_open = False
        self._express_place = None  # you've left: the next press starts afresh
        self._express_keys = []
        self._express_rows = {}
        self._express_steady = {}
        if hide_note:
            self._hide_once_left(self.express_note_panel)  # the chat opening lays the window out
        if show_nothing:
            self.SetTitle(self._app_name())
            self._show_no_session()

    def _express_back_to_list(self):
        """Escape (or Backspace) in Express: the session list, on its row."""
        self.focus_sessions(EXPRESS_KEY)

    # -- Go to Express, and back (#824) -----------------------------------------

    # One command, both ways. In Express (its list, or the note on replying)
    # it goes back; anywhere else it opens Express as Enter on its row does,
    # and remembers where you were. The place belongs to this visit: opening a
    # chat, opening Express by its row and turning it off all forget it, so
    # nothing can take you somewhere you left two visits ago.
    #
    # One order, both ways, so nothing you're on changes under you and nothing
    # is read on the way: if the focus is staying in the messages list, or
    # going to it, the list's name, then its rows, then the focus; otherwise
    # the focus first. Everything else (what's hidden, the title, the status
    # bar) comes after (open_express, _express_land).
    #
    # Going back, the focus is put back once, at once: the reply box takes what
    # you type while the messages load. Only the messages list waits for the
    # chat, as any chat opened does (Arrival, #954): from the note, you stay
    # there until the message to land on is in, and if you've moved or typed
    # meanwhile the focus isn't taken. Another chat opened drops it.

    def go_to_express(self):
        """View, Go to Express: there, or back to where you were."""
        if self._gone() or self._closing or self._modal_open():
            return  # on a Mac the menu bar's keys work over a dialog
        if mac_a11y.key_is_repeating():
            return  # held down: one press, one way (elsewhere, _on_char_hook)
        focus = wx.Window.FindFocus()
        if self._express_open and focus in (self.chat_list, self.express_note):
            self._express_go_back()
            return
        if not self.speech.express_enabled:
            self.open_express()  # says it's off, and how to turn it on
            return
        # Express open and the focus in nothing of ours: nowhere new to remember.
        place = (self._express_place if self._express_open and focus is None
                 else self._express_here(focus))
        try:
            self.open_express()
        finally:
            self._express_place = place  # the way back, whatever the rows did

    def _express_key_held(self, event) -> bool:
        """Whether this press of Go to Express's key is a held key repeating.
        wxGTK never says so, so on Linux the key is asked after until it's
        let go (under Wayland it can't be, and each repeat counts). Nor is
        IsAutoRepeat asked there, as in ``_window_key_held``: an event made
        in a test has it unset, and one came back as a repeat on CI (#977)."""
        if ((not gtk_a11y.IS_LINUX and event.IsAutoRepeat())
                or self._express_held is not None):
            return True
        if gtk_a11y.IS_LINUX:
            self._express_held = event.GetKeyCode()
            self._later(50, self._express_check_held)
        return False

    def _express_check_held(self):
        if self._gone():
            return
        try:
            down = self._express_held is not None and wx.GetKeyState(self._express_held)
        except Exception:  # noqa: BLE001 - wx can't tell here: taken as let go
            down = False
        if down:
            self._later(50, self._express_check_held)
        else:
            self._express_held = None

    def _express_here(self, focus) -> _Place:
        """Where you are, before Express takes the chat's place."""
        place = _Place(focus, self._session_row_key())
        if self._open is not None:
            # A copy: the window changes its own in place.
            place.chat = replace(self._open, hidden=self._open.key in self.hidden)
            place.message = self._message_here()
            if self._can_edit(self._open):
                place.reply = (self.reply_text.GetValue(), self.reply_text.GetSelection())
            window = focus
            while window and window not in (self, self.own_reply, self.desktop_reply):
                window = window.GetParent()
            place.in_reply = window in (self.own_reply, self.desktop_reply)
        return place

    def _express_left(self, key: str):
        """``key``'s chat has left the list for good, unless it was hidden
        (``_express_go_back`` asks about that itself, as it can come back)."""
        place = self._express_place
        if place is not None and place.chat is not None and place.chat.key == key \
                and key not in self.hidden:
            place.deleted = True

    def _express_renamed(self, old: str, new: str):
        """Claude gave one of the app's own chats another id."""
        old_key, new_key = f"own:{old}", f"own:{new}"
        place = self._express_place
        if place is not None:
            if place.row == old_key:
                place.row = new_key
            if place.chat is not None and place.chat.key == old_key:
                place.chat = replace(place.chat, key=new_key, cli_session_id=new)
        if self._land_on_load is not None and self._land_on_load[0] == old_key:
            self._land_on_load = (new_key,) + self._land_on_load[1:]

    def _express_place_chat(self, place: _Place) -> Optional[SessionInfo]:
        """The chat to go back to as it is now, None if it's gone. One the
        snapshot doesn't have (too new, or in an agent conversation, whose
        members aren't rows) and a conversation are asked for where they're
        kept."""
        chat = place.chat
        if place.deleted:
            return None
        current = self._current_info(chat.key)
        if chat.provider == AGENTS:
            return (current or chat) if self.agents.by_key(chat.key) is not None else None
        if current is None and chat.is_own:
            record = self.store.get(chat.cli_session_id, provider=chat.provider)
            return record.to_info() if record is not None else None
        return current

    def _express_go_back(self):
        """Go to Express, pressed in Express: where it was pressed before, or
        the session list when there's nowhere to go back to."""
        place, self._express_place = self._express_place, None
        if place is None:
            self._express_back_to_list()
            return
        if place.chat is None:
            # No chat was loaded, so Express stays in the messages, as after
            # Escape. The messages themselves are Express now.
            if place.control is self.chat_list or not self._express_can_focus(place.control):
                self._express_back_to_list()
                return
            if place.control is self.session_list:
                self.focus_sessions(place.row)  # the row read once (#876)
            else:
                self._express_select_row(place.row)
                place.control.SetFocus()
            return
        info = self._express_place_chat(place)
        if info is None:
            self._express_back_to_list()
            self._feedback(f"{place.chat.title} isn't in the session list any more.")
            return
        if info.key in self.hidden and not place.chat.hidden:
            # Hiding a chat that's open closes it, so it isn't opened again.
            self._express_back_to_list()
            self._feedback(f"{info.title} is hidden now. To list it, check Hidden under Show in "
                           "Filter Sessions.")
            return
        self.open_session(info, land=lambda load: self._express_land(place, load))
        if place.message is not None:
            self._land_on_load = (info.key,) + tuple(place.message)

    def _express_land(self, place: _Place, show_loading):
        """The chat is open again: the session list's row, the reply box's
        cursor and the focus as they were. The message waits for the chat to
        load (``_landing_row``). ``show_loading`` puts the chat in the
        messages list, which is still Express's: before the focus goes there,
        but after it has gone anywhere else, where it isn't read."""
        # One move: NVDA read the open chat's row, then yours, when the list went
        # to one and then the other on the way back to it.
        self._express_select_row(place.row if place.row in self._list_keys else self._open.key)
        if place.reply is not None and self.own_reply.IsShown():
            text, (start, end) = place.reply
            now = self.reply_text.GetValue()
            # The same draft, or more added after it; not a new suggestion,
            # or a message that came back unsent before it.
            if now == text or (text and now.startswith(text)):
                if start == end:
                    self.reply_text.SetInsertionPoint(start)
                else:
                    self.reply_text.SetSelection(start, end)
        target = place.control
        if not self._express_can_focus(target):
            # A button or list that's gone, or not there until the chat has
            # loaded, or a chat that can't be replied to any more: the
            # nearest thing to it.
            if self.status_parts.contains(target):
                target = self.status_parts.shown()[0]
            elif place.in_reply:
                target = self.reply_text if self.own_reply.IsShown() else self.desktop_note
            else:
                target = self.chat_list
        if target is self.chat_list:
            show_loading()
        if target is self.session_list:
            self.session_rows.focus()  # on the row chosen above, read once (#876)
        elif target is self.chat_list:
            self._chat_arrival.ask()  # once the message is there to land on (#954)
        elif wx.Window.FindFocus() is not target:
            target.SetFocus()
        if target is not self.chat_list:
            show_loading()
        # Only once the focus is off it (see open_express).
        self._hide_once_left(self.express_note_panel)
        self.session_view.Layout()

    def _express_can_focus(self, window) -> bool:
        """Whether ``window`` is still there to take the focus: its own
        IsShown says nothing of a hidden panel around it."""
        if not window or not window.IsEnabled():
            return False
        while window and window is not self:
            if not window.IsShown():
                return False
            window = window.GetParent()
        return True

    # -- the rows -----------------------------------------------------------------

    # The chat you're on, and the focus. Enter, R and the rest act on the
    # selected row, so which chat that is doesn't depend on where the focus is
    # at the moment, with one exception (below). A refresh can land with a
    # dialog open, another app in front, or focus in no window of ours, and
    # you come back to that row.
    #
    # - Which chat is selected: not the focus. It stays selected, and in the
    #   list, until it's gone (_express_shown) or ``select_first``. The
    #   exception: a chat that only its status took out of the view (answered,
    #   in Needs You) goes when the focus is in the session list.
    #   If it goes while you're elsewhere, the selection has to move: the new
    #   row is read as you come back to the list, and until then no command
    #   means it (_express_selected), so nothing acts on a chat you haven't
    #   heard.
    # - Rewriting its row: the selection, never the focus (``hold``), so it
    #   isn't read again for a clock tick as you come back from a dialog.
    # - The order: held while you're in the list or a dialog is open over it,
    #   as you come straight back to your place. With another app in front,
    #   or you elsewhere in the window, it's put in its order (Sort Express)
    #   for when you return; your chat is still the one selected.
    # - The list's name: the focus, rightly. A screen reader says a focused
    #   control's new name at once, so it waits for you to leave.

    def _express_order_held(self) -> bool:
        return wx.Window.FindFocus() is self.chat_list or self._modal_open()

    def _express_shown(self, selected, let_go=False) -> List[SessionInfo]:
        """The chats the session list shows, and the one you're on if only
        its status took it out of the filter (with only Needs you ticked,
        it's been answered).
        It stays while you're in Express, in a dialog of ours or in another
        app, and on the window's other controls (the note on replying, the
        check box, the buttons, the status bar), which are steps away from
        the list and back. It goes at the next refresh once you've moved to
        another row, as soon as the focus is in the session list, and on F5
        or Refresh (``let_go``). Hidden, archived, deleted, moved out of the
        groups shown, or a filter or search you've changed: it goes at once."""
        sessions = list(self._snapshot.sessions)
        shown = self._in_current_view(sessions)
        flt = self._current_filter()
        same = (flt, self._session_search) == self._express_view
        self._express_view = (flt, self._session_search)
        self._express_kept = None
        if (selected is None or not same or any(s.key == selected for s in shown)
                or let_go or wx.Window.FindFocus() is self.session_list):
            return shown
        # Status is the one category a chat leaves by itself (#548).
        besides_status = sf.without(flt, sf.STATUS)
        kept = [s for s in sessions if s.key == selected and sf.matches(s, besides_status)]
        if kept:
            self._express_kept = selected
        return shown + kept

    def _express_session_list_focused(self, event):
        """Back in the session list: a chat kept only because you were on it
        goes now, not at some later refresh that could find you back on it.
        Once the focus has settled, as it can pass through here on its way
        (the window coming forward)."""
        event.Skip()
        if self._express_open and self._express_kept is not None:
            wx.CallAfter(self._express_let_go)

    def _express_let_go(self):
        if (not self._gone() and self._express_open and self._express_kept is not None
                and wx.Window.FindFocus() is self.session_list):
            self._express_fill()

    def _express_focused(self, event):
        """In the list: its selected row is read as you land on it."""
        event.Skip()
        self._express_unheard = False

    def _express_fill(self, frozen=None, select_first=False, let_go=False, status=True):
        """Bring the list up to date. ``frozen`` (by default,
        ``_express_order_held``): rows stay where they are and new chats go at
        the end, so the row you're on never moves; it's put in order when you
        come back. Frozen or not, the chat you're on stays the one you're on,
        even when it's no longer one of the newest (above), unless
        ``select_first``. ``status`` False leaves the status bar to the
        caller."""
        if not self._express_open:
            return
        if frozen is None:
            frozen = self._express_order_held()
        index = self.chat_list.GetSelection()
        selected = (self._express_keys[index]
                    if 0 <= index < len(self._express_keys) else None)
        keep = None if select_first else selected
        listed = self._express_listed(self._express_shown(keep, let_go))
        newest = listed[:self.speech.express_count]
        if keep is not None and all(r.key != keep for r in newest):
            newest = newest + [r for r in listed if r.key == keep]
        rows = express.ordered(self._express_keys, self._express_sorted(newest), listed, frozen)
        fields = self.speech.express_fields
        now = int(time.time() * 1000)
        keys = [r.key for r in rows]
        # Each row's text is what a screen reader reads for it (#816, as the
        # messages list's is, #799): with Settings reading messages whole, as
        # much of the latest reply as Express keeps, not the line cut short.
        whole = self.speech.full_messages_in_list
        lines = [express.row_text(r, fields, now, whole=whole) for r in rows]
        # The row you're on isn't rewritten for its age, nor, while its chat
        # works, for each new line on the way (a screen reader would read it
        # again at every step); it is when its status changes, as the
        # session list's line is. Every other row changes at once.
        # The hold is against what was last written to the row (``held``
        # keeps that), and leaving the row writes it (_express_on_select).
        steady_fields = [f for f in fields if f != FIELD_ACTIVITY]
        working_steady = [f for f in steady_fields
                          if f not in (FIELD_LAST_MESSAGE, FIELD_LAST_REPLY)]
        steady = {r.key: express.row_text(
            r, working_steady if r.state == WORKING else steady_fields, now) for r in rows}
        held = set()
        # "Messages in", as a chat's list is named, so Alt+M still reaches it.
        # The label only: how many chats is what a screen reader says for a
        # list itself, and the status bar shows it; in the name it changed
        # under you as chats came and went (#870).
        label = "Messages in Express"
        if select_first:
            # Before the rows: coming from a chat's messages the focus is in
            # this list already, and the first row mustn't be read as one of
            # that chat's (#824).
            self._set_messages_label(label)

        def hold(key):
            if key == selected and self._express_steady.get(key) == steady[key]:
                held.add(key)
                return True
            return False
        try:
            self._express_write_rows(keys, lines, selected, index, frozen, select_first, hold)
        except Exception:
            # Some rows written and not others: no key says which chat a row
            # is, so nothing may act on one. The next refresh writes them all.
            self._express_keys = []
            raise
        self._express_keys = keys
        row = self.chat_list.GetSelection()
        if wx.Window.FindFocus() is self.chat_list or select_first:
            self._express_unheard = False
        elif (keys[row] if 0 <= row < len(keys) else None) != selected:
            self._express_unheard = True  # until you're back in the list
        # What each row should say now, and the chats as they are now; a
        # held row keeps what it was written with (its line, what a screen
        # reader reads for it, and its basis) until you leave it.
        self._express_lines = dict(zip(keys, lines))
        self._express_fresh = ({r.key: r for r in rows}, dict(steady))
        rows_now = {r.key: r for r in rows}
        for key in held:
            rows_now[key] = self._express_rows.get(key, rows_now[key])
            steady[key] = self._express_steady[key]
        self._express_rows = rows_now
        self._express_steady = steady
        self._set_messages_label(label)
        if status:
            self._update_status_session()
        refresh_list_item(self.chat_list)  # Linux: the row's whole text, for Orca

    def _express_write_rows(self, keys, lines, selected, index, frozen, select_first, hold):
        """The list's rows made ``keys``'s ``lines`` (``_express_fill``), from
        ``_express_keys``'s, touching as few as it can. ``hold(key)``: leave
        this row as it is."""
        if not keys and list(self.chat_list.GetStrings()) == [express.EMPTY_LINE]:
            pass  # still empty: setting it again would make it read again
        elif keys and keys == self._express_keys and not select_first:
            for i, (key, line) in enumerate(zip(keys, lines)):
                if self.chat_list.GetString(i) == line:
                    continue
                if hold(key):
                    continue  # nothing that matters changed: don't make it read again
                self._express_set_row(i, line)
        elif frozen and keys and self._express_keys and not select_first:
            # Vanished rows out, the rest rewritten where changed, new ones
            # added at the end (as the session list does). Out by delete_rows,
            # so the caret stays on yours when one goes from above it, and
            # select_row below reports its new place once (#822).
            delete_rows(self.chat_list, [i for i, key in enumerate(self._express_keys)
                                         if key not in keys])
            kept = [k for k in self._express_keys if k in keys]
            for i, key in enumerate(kept):
                if self.chat_list.GetString(i) != lines[i] and not hold(key):
                    self._express_set_row(i, lines[i])
            if len(keys) > len(kept):
                self.chat_list.Append(lines[len(kept):])
            # Yours is selected, with the caret on it, already on Windows; GTK
            # and a Mac drop the selection, and a row that's gone needs another.
            select_row(self.chat_list, keys.index(selected) if selected in keys
                       else min(max(index, 0), len(keys) - 1))
        elif (keys and not select_first and set(keys) == set(self._express_keys)
                and len(keys) == len(self._express_keys) and selected in keys):
            # The same chats in another order (Sort Express, or the session
            # list's sort it follows): every row set at once, then your chat
            # selected on its new row, once, as a native list re-sorted in
            # place does and as the messages list does for its columns
            # (#846). Rewriting the rows one at a time with yours selected
            # left JAWS reading the chat that used to be on your new row
            # (#853); rewriting your old row while it was still selected
            # would select it again (wx on Windows) and read another chat.
            self.chat_list.Set(lines)
            self.chat_list.SetSelection(keys.index(selected))
        else:
            self.chat_list.Set(lines or [express.EMPTY_LINE])
            if select_first or selected not in keys:
                self.chat_list.SetSelection(0)
            else:
                self.chat_list.SetSelection(keys.index(selected))

    def _express_on_select(self, event):
        """The selection moved in Express: every row but the one you're on
        now that was held (its chat working, _express_fill) is written as it
        is now. None of them is selected, so nothing reads them again, and
        arrowing back to one reads its newest line. Every row, not just the
        one left: the selection also moves without this event (a right-click,
        or the window's own SetSelection)."""
        event.Skip()
        if not self._express_open:
            return
        self._express_unheard = False  # you chose the row
        index = self.chat_list.GetSelection()
        fresh_rows, fresh_steady = self._express_fresh
        for row, key in enumerate(self._express_keys):
            line = self._express_lines.get(key)
            if row == index or line is None or self.chat_list.GetString(row) == line:
                continue
            self._express_set_row(row, line)
            if key in fresh_rows:
                self._express_rows[key] = fresh_rows[key]
                self._express_steady[key] = fresh_steady[key]

    def _express_set_row(self, row: int, line: str):
        """Row ``row`` rewritten as ``line``, the way every list is
        (``a11y.set_row_text``, which keeps Windows' caret on the selection)."""
        set_row_text(self.chat_list, row, line)

    def _express_command_target(self):
        """Does a session command act on the chat selected in Express?"""
        return self._express_open and wx.Window.FindFocus() is not self.session_list

    def _express_selected(self) -> Optional[SessionInfo]:
        """The chat on the selected row, as the snapshot has it now. None when
        the chat you were on went while you were elsewhere and you haven't
        been back: a command would act on a chat you've not been read."""
        if self._express_unheard and wx.Window.FindFocus() is not self.chat_list:
            return None
        index = self.chat_list.GetSelection()
        if not 0 <= index < len(self._express_keys):
            return None
        key = self._express_keys[index]
        return self._current_info(key) or self._express_rows.get(key)

    # -- what the keys do ---------------------------------------------------------

    def _express_menu(self, info):
        menu = wx.Menu()
        actions = {}

        def add(label, handler):
            item = menu.Append(wx.ID_ANY, label)
            actions[item.GetId()] = handler

        add("Op&en Chat\tEnter", self.express_open_chat)
        add("Read &Latest Reply\tShift+Enter", self.express_read_reply)
        add("&Reply...\tR", self.express_reply)
        add("&Copy Latest Reply\tCtrl+C", self._express_copy)
        menu.AppendSeparator()
        if info.key in self.hidden:
            add("&Bring Back Session", self.on_unhide)
        else:
            add("&Hide Session\tDelete", self.on_hide)
        if info.is_own or info.source == "kept" or info.provider in (AGENTS, IMPORTED):
            add("Delete Session &Permanently...\tShift+Delete", self._express_delete)
        add(self._keyed("Pr&operties...", "properties"), self.on_properties)
        return menu, actions

    def _express_show_menu(self, event):
        info = self._express_selected()
        if info is None:
            self._feedback("No chat selected.")
            return
        menu, actions = self._express_menu(info)
        self._popups_open += 1
        try:
            try:
                chosen = self.chat_list.GetPopupMenuSelectionFromUser(
                    menu, self._message_menu_position(event))
            finally:
                menu.Destroy()
                self._popups_open -= 1
            handler = actions.get(chosen)
            if handler is None:
                return
            selected = self._express_selected()
            if selected is None or selected.key != info.key:
                self._feedback("The selected chat changed. Open its menu again.")
                return
            self._express_focus_back(self.chat_list)
            handler()
        finally:
            self._release_lists_after_menu()

    def _express_delete(self):
        self.on_delete_permanently()
        if self._express_open:
            self._express_focus_back(self.chat_list)

    def _express_key(self, event, key, ctrl) -> bool:
        """Express's keys in its list; True if the key was taken."""
        alt, shift = event.AltDown(), event.ShiftDown()
        if key == wx.WXK_DELETE and not (ctrl or alt):
            if shift:
                self._express_delete()
            else:
                self.on_hide()
            return True
        if key in (wx.WXK_RETURN, wx.WXK_NUMPAD_ENTER) and not ctrl and not alt:
            if shift:
                self.express_read_reply()
            else:
                self.express_open_chat()
            return True
        if key in (ord("R"), ord("r")) and not (ctrl or alt or shift):
            self.express_reply()
            return True
        if key in (wx.WXK_ESCAPE, wx.WXK_BACK) and not (ctrl or alt or shift):
            self._express_back_to_list()
            return True
        if key in (ord("C"), ord("c")) and ctrl and not alt and not shift:
            self._express_copy()
            return True
        return False

    def _express_activated(self, _event):
        """A double-click in the messages list: the message, or in Express
        the latest reply, read in full. On Linux it's also how every Enter
        arrives, whatever is held with it, as GTK's list takes the key before
        the window's hook: in Express, Enter read the reply there instead of
        opening the chat (#824). So there it does what Enter does, and so
        does a double-click. Space, which GTK's list takes as one too, does
        nothing, as on Windows."""
        if not (self._express_open and gtk_a11y.IS_LINUX):
            self.on_read_message()
            return
        how, held = gtk_a11y.activated_by() or ("mouse", ())
        if how == "key":
            return
        if "Ctrl" in held or "Alt" in held:
            # Properties (Alt+Enter), or a command you gave such a key.
            command_id = self.keymap.command_for("+".join(held + ("Enter",)))
            if command_id is not None:
                self._run_command(command_id)
        elif held:
            self.express_read_reply()
        else:
            self.express_open_chat()

    def express_open_chat(self):
        """Enter: the chat, opened as Enter on it in the session list opens it."""
        info = self._express_selected()
        if info is None:
            self._feedback("No chat selected.")
            return
        self.open_session(info)

    def _express_copy(self):
        info = self._express_selected()
        if info is None or not info.last_reply:
            self._feedback("No reply to copy." if info is not None else "No chat selected.")
            return
        # The whole reply, read from the chat off this thread.
        self._express_whole_reply(info, lambda text: self._feedback(
            "Latest reply copied." if self._copy_text(text) else "Couldn't open the clipboard."))

    def express_read_reply(self):
        """Shift+Enter: the chat's whole latest reply, as Read Full Message
        shows a message. The row is cut short; the whole one is read from
        the chat itself, off the window's thread."""
        info = self._express_selected()
        if info is None:
            self._feedback("No chat selected.")
            return
        if not info.last_reply:
            self._feedback(f"{info.title} has no reply yet.")
            return

        def show(text):
            message = ChatMessage(kind=ASSISTANT, text=text,
                                  speaker=f"Latest reply in {info.title}")
            self._read_whole_message(message, cwd=info.cwd or "")
            if self._express_open:
                self._express_focus_back(self.chat_list)
        self._express_whole_reply(info, show)

    def express_lists(self, category: Optional[str] = None):
        """Lists, Links and Code Blocks in Express (#971): what's in the
        latest reply on the row you're on, read whole as Shift+Enter reads it.
        The other kinds need the chat's whole history, so they say to open it."""
        info = self._express_selected()
        if info is None:
            self._feedback("No chat selected.")
            return
        if category not in (None, *lists.IN_ONE_MESSAGE):
            self._feedback(f"Open {info.title} first to list its {lists.TITLES[category].lower()}.")
            return
        if not info.last_reply:
            self._feedback(f"{info.title} has no reply yet.")
            return
        if category is None:
            category = (self._lists_category if self._lists_category in lists.IN_ONE_MESSAGE
                        else lists.LINKS)

        def show(text):
            if self._express_lists_open:
                return  # pressed twice before the reply was read: one dialog
            if self._open_modal() is not None:
                # Another dialog opened while the reply was read (R's, say).
                self._feedback(f"{lists.TITLES[category]}: another window is open. Close it and "
                               "try again.")
                return
            if not text:
                # Only the row's one line is kept, without its links and code.
                self._feedback(f"Open {info.title} first to list its "
                               f"{lists.TITLES[category].lower()}.")
                return
            # Before the dialog has the focus: the session list, or Express.
            came_from = wx.Window.FindFocus()
            message = ChatMessage(kind=ASSISTANT, text=text,
                                  assistant_name=provider_name(info.provider))
            cwd = info.cwd or ""
            chosen, containing = None, False

            def build(kind, scope):
                return lists.build(kind, scope, [message], message, (), (), None, cwd=cwd)
            dialog = ListsDialog(
                self, f"Latest reply in {info.title}", build, self._copy_text, self._feedback,
                category=category, scope=lists.SCOPE_MESSAGE, only_message=True,
                unavailable={kind: f"Open {info.title} first to list its "
                                   f"{lists.TITLES[kind].lower()}."
                             for kind in lists.CATEGORY_IDS if kind not in lists.IN_ONE_MESSAGE})
            self._express_lists_open = True
            try:
                self._show_lists(dialog)
                chosen, containing = dialog.chosen_link, dialog.chosen_containing_folder
                self._lists_category = dialog.category
            finally:
                self._express_lists_open = False
                dialog.Destroy()
            if self._express_open:
                self._express_focus_back(came_from)
            if chosen is not None:
                self._open_found_link(chosen, containing=containing)
        self._express_whole_reply(info, show, or_line=False)

    def _express_whole_reply(self, info, then, or_line: bool = True):
        """``then(text)`` with ``info``'s whole latest reply, or the line the
        snapshot has when the chat can't say (an agent conversation, a read
        that failed), once it's read, if Express is still on the same row.
        ``or_line`` False: "" then instead, for what that line leaves out.
        A working chat's is its latest so far, as the end of the chat shows."""
        key = info.key
        kept = info.last_reply

        def work():
            try:
                text = self.sessions.last_reply(info) or ""
            except Exception:  # noqa: BLE001 - what Express kept will do
                text = ""
            wx.CallAfter(done, text)

        def done(text):
            if self._gone() or not self._express_open:
                return
            selected = self._express_selected()
            if selected is None or selected.key != key:
                return  # you've moved on: not a dialog for another row
            then(text.strip() or (kept if or_line else ""))
        self._pool.submit(work)

    # -- replying -----------------------------------------------------------------

    def express_reply(self):
        """R: a reply box addressed to the selected chat by name. Send sends
        it as the reply box would, and you're back on the same row; a chat
        that can't be sent to says why, and offers Continue Here if it can."""
        info = self._express_selected()
        if info is None:
            self._feedback("No chat selected.")
            return
        if not self._can_edit(info):
            self._express_cannot_reply(info)
            return
        key = info.key
        # The dialog's box, as the reply box is to on_send: a Codex chat
        # control typed in it leaves the rest there, its pickers open over
        # the dialog, and a skill picked with /skills goes with this message
        # (#742).
        where = SimpleNamespace(box=None, over=None, skills={})
        dialog = ExpressReplyDialog(self, express.reply_title(info),
                                    lambda text: self._express_send(key, text, where),
                                    say=self._feedback)
        where.box, where.over = dialog.text, dialog
        try:
            dialog.ShowModal()
        finally:
            dialog.Destroy()
        if self._express_open:
            # Not again if Windows has put it back as the dialog closed: a
            # second SetFocus can read the row twice (#805).
            self._express_focus_back(self.chat_list)

    def _express_cannot_reply(self, info):
        note = self._read_only_note(info)
        try:
            can_continue = bool(self.sessions.capabilities(info).fork)
        except ValueError:
            can_continue = False
        if not can_continue:
            wx.MessageBox(note, express.reply_title(info), wx.OK | wx.ICON_INFORMATION, self)
            self._express_focus_back(self.chat_list)
            return
        # The app's own dialog: Escape closes it, and Cancel is the default
        # and focused on every platform (ContinueHereQuestionDialog, bld02).
        question = ContinueHereQuestionDialog(
            self, express.reply_title(info),
            f"{note}\n\nContinue it here, as a copy you can reply to?")
        try:
            answer = question.ShowModal()
        finally:
            question.Destroy()
        if answer == wx.ID_OK:
            self.on_continue_here(source=info)
        elif self._express_open:
            self._express_focus_back(self.chat_list)

    def _express_send(self, key, text, where=None) -> bool:
        """Send ``text`` to the chat ``key`` through the reply box's own
        sends, with its checks. True once it's on its way (the dialog
        closes); False keeps it in the dialog, with why already said, or
        what's left of it after a Codex chat control was done (#742).
        ``where``: the dialog's box (``_typed_elsewhere``)."""
        info = self._current_info(key)
        if info is None:
            self._feedback("That chat is no longer in the list, so nothing was sent.")
            return False
        if info.key in self._codex_deleting:
            self._feedback('This chat is being deleted. Wait for it to finish first.')
            return False
        if not self._can_edit(info):
            self._feedback(self._read_only_note(info))
            return False
        if info.provider == AGENTS:
            return bool(self._agent_send_from_box(info, text))
        if info.provider in RUNTIME_PROVIDERS:
            return self._express_send_runtime(
                info, text, where or SimpleNamespace(box=None, over=None, skills={}))
        if info.provider != "claude" or not info.is_own:
            # Only Claude's runner is left, and another provider's ID must
            # never reach it (CLAUDE.md).
            self._feedback(f"The Chat Place can't send to {info.title} yet.")
            return False
        return bool(self._send_claude(info, text, []))

    def _express_send_runtime(self, info, text, where) -> bool:
        """A Codex, Codex API or Copilot chat: handled as its reply box
        handles a message (``_typed_elsewhere``, #742), then sent, or sent
        once the chat is ready."""
        record = self.store.get(info.cli_session_id, provider=info.provider)
        if record is None:
            self._feedback(f"Couldn't find {info.title} in The Chat Place's chats, so the "
                           "message wasn't sent.")
            return False
        try:
            ready = bool(self.sessions.owned_action("ready", record))
        except Exception:  # noqa: BLE001 - not known to be ready
            ready = False
        ready = ready and info.key not in self._codex_preparation_running
        typed = self._typed_elsewhere(info, text, where, ready=ready)
        if typed.not_ready:
            # A chat control needs the chat ready, as in its reply box: it's
            # got ready now, and the command stays here to send again.
            self._express_get_ready(info)
            self._feedback(f"Getting {info.title} ready. Send the command again once it is.")
            return False
        if typed.problem:
            self._feedback(typed.problem)
            return False
        if typed.message is None:
            return False  # a chat control was done; what followed it stays here
        message = typed.message
        # After a chat control, as in on_send: those don't change files.
        if self._files_going_back_in(getattr(record, 'cwd', '')):
            self._feedback('Still putting files back in this folder. Send again in a moment.')
            return False
        if ready:
            # On API credits, a refusal before anything goes (no key, a
            # limit, Cancel at "Send on API credits?") keeps the text here,
            # in the reply dialog, as a Claude chat's does.
            refusals = []
            self._send_codex_owned(record, message, refused=refusals.append)
            if refusals:
                self._feedback(refusals[0] or "Not sent.")
                return False
            return True
        if info.key in self._relay_waiting:
            self._feedback(f"A message is already waiting for {info.title} to get ready. "
                           "Send this one once it's gone.")
            return False
        # Got ready first, as a chat opened in the window is; the message
        # waits for it (_relay_prepared sends it, or puts it in the chat's
        # reply box if that fails).
        self._relay_waiting[info.key] = message
        self._express_get_ready(info)
        self._feedback(f"Getting {info.title} ready. The message goes as soon as it is.")
        return True

    def _express_get_ready(self, info):
        """Get a chat that isn't open ready to take a message (or a command)."""
        self._codex_preparing.setdefault(info.key, _EXPRESS_PREPARING)
        self._prepare_runtime_chat(info)

    # -- turning it on and off, and its columns -----------------------------------

    def on_express_toggle(self, _event=None):
        """View, Express: the row at the top of the session list, on or off."""
        item = self.menu_items.get("express_toggle")
        on = item.IsChecked() if item is not None else not self.speech.express_enabled
        self._express_set(on)

    def _express_set(self, on: bool, say: bool = True):
        was = self.speech.express_enabled
        self.speech.express_enabled = on
        self._express_sync_menu()
        if on == was:
            return
        try:
            self.speech.save()
        except OSError as exc:
            self._status(f"Couldn't save Express's setting: {exc}")
        if not on:
            self._express_close(show_nothing=True)
        self._refresh_list_in_place()
        if on:
            self.refresh_sessions()  # the chats' latest replies are read from now
        if say:
            self._feedback("Express is on: it's the first row in the session list."
                           if on else "Express is off.")

    def _express_sync_menu(self):
        item = getattr(self, "menu_items", {}).get("express_toggle")
        if item is not None and item.IsChecked() != self.speech.express_enabled:
            item.Check(self.speech.express_enabled)

    def _express_settings_changed(self, before):
        """Settings has saved: Express turned on or off, or its count changed."""
        on, count = self.speech.express_enabled, self.speech.express_count
        self._express_sync_menu()
        if before.express_enabled and not on:
            self._express_close(show_nothing=True)
        if (on, count) != (before.express_enabled, before.express_count):
            self._refresh_list_in_place()
            self._express_fill(frozen=False)
        elif (self._express_open
              and before.full_messages_in_list != self.speech.full_messages_in_list):
            # A row's text is whole or cut short as this says (#816): every
            # row written again, the one you're on too, as for its columns.
            self._express_steady = {}
            self._express_fill(frozen=True)

    def _fill_express_sort_menu(self, menu):
        """View, Sort Express: radio items, so a screen reader says which
        order is checked, as Sort Sessions' do."""
        self.express_sort_items = {}
        for order, label in express.ORDERS:
            item = menu.AppendRadioItem(wx.ID_ANY, label)
            item.Check(order == self.speech.express_order)
            self.Bind(wx.EVT_MENU, lambda e, o=order: self.on_sort_express(o), item)
            self.express_sort_items[order] = item

    def on_sort_express(self, order: str):
        """View, Sort Express: Express's rows in ``order`` now, on the same
        chat, and the choice remembered. Which chats are in it doesn't
        change: they're always the newest (``express.sort``)."""
        if order == self.speech.express_order:
            self._feedback(f"Express is already sorted {express.ORDER_SPOKEN[order]}.")
            return
        self.speech.express_order = order
        item = self.express_sort_items.get(order)
        if item is not None and not item.IsChecked():
            item.Check(True)
        spoken = f"Express sorted {express.ORDER_SPOKEN[order]}."
        try:
            self.speech.save()
        except OSError as exc:
            spoken = (f"{spoken[:-1]}, but couldn't be saved, so it lasts until you close "
                      f"The Chat Place: {exc}")
        # Put in order now even with the list focused, keeping you on your chat.
        self._express_fill(frozen=False)
        self._feedback(spoken)

    def _express_focus_back(self, came_from):
        """Focus to ``came_from``, which had it when a dialog opened, or to
        the messages list if that can't take it any more: the status bar's
        button you were on has gone, or a chat that was getting ready opened
        in Express's place and hid the note's panel. Not if it's there
        already, as Windows may have put it: setting it again can be read
        twice (#468)."""
        if self._gone():
            return
        if not self._express_can_focus(came_from):
            came_from = self.chat_list
        if wx.Window.FindFocus() is not came_from:
            came_from.SetFocus()

    def on_express_columns(self):
        """View, Session List Columns while Express is open: Express's own
        columns, with the same dialog. OK and Cancel go back to where it was
        opened from, the session list as much as Express (#802)."""
        # Now, before the dialog has the focus. A menu doesn't take it from
        # the control you were on.
        came_from = wx.Window.FindFocus()
        sample = self._express_selected() or next(iter(self._express_rows.values()), None)
        before = list(self.speech.express_fields)

        def write(fields):
            """The rows in the new columns. Every row is written, the one
            you're on too, this once, even if only a column it's held for
            changed (Last activity; a working chat's newest line): the columns
            changed, not the clock. The fill keeps its new basis, so it's held
            again from here. Done as OK is pressed, while the dialog still has
            the focus, so the row you go back to is read once, as it is now:
            written after, under the focus Windows had put back, JAWS read it
            twice (#857)."""
            if self._gone() or fields == self.speech.express_fields:
                return
            self.speech.express_fields = [f for f in fields if f in EXPRESS_FIELD_IDS]
            self._express_steady = {}
            self._express_fill(frozen=True)
        dialog = SessionColumnsDialog(
            self, self.speech.express_fields, sample, self._feedback,
            columns=EXPRESS_FIELDS, defaults=DEFAULT_EXPRESS_FIELDS,
            clean=clean_express_fields, title="Express Columns",
            intro=("Each chat in Express is read as one line. Choose what it says, and in "
                   "what order."),
            preview_label="&Preview of the selected chat's line:",
            # As the row reads it (#816): whole, when Settings reads whole messages.
            line=lambda info, fields: express.row_text(
                info, fields, whole=self.speech.full_messages_in_list),
            on_ok=write)
        try:
            fields = dialog.fields() if dialog.ShowModal() == wx.ID_OK else None
        finally:
            dialog.Destroy()
        if self._gone():
            return
        changed = fields is not None and fields != before
        if changed:
            write(fields)  # if OK's press didn't (it did unless it was never pressed)
        self._express_focus_back(came_from)
        if fields is None:
            return
        if not changed:
            self._feedback("Express columns unchanged.")
            return
        names = ", ".join(field_short_name(f, EXPRESS_FIELDS) for f in fields)
        try:
            self.speech.save()
        except OSError as exc:
            self._feedback(f"Express columns changed to {names}, but couldn't be saved, so "
                           f"they last until you close The Chat Place: {exc}")
            return
        self._feedback(f"Express columns saved. Each chat reads: {names}.")
