"""The window's side of favorites (#312): marking the message or the chat
you're on, what their rows say, the list of favorite messages and going to one
in its chat. What's kept is ``thechatplace.favorites``'.
"""
from __future__ import annotations

from dataclasses import replace
from typing import Callable, Dict, Hashable, List, Optional, Set, Tuple

import wx

from .. import favorites
from ..agents import AGENTS, provider_name
from ..favorites import FavoriteMessage, FavoritesStore
from ..express import EXPRESS_KEY
from ..provider_storage import why as save_problem
from ..providers.claude import each_topic
from ..providers.imported import IMPORTED
from ..search import Match
from ..sessions import SessionInfo, end_sentence
from ..transcript import TAIL_KINDS, TOPIC, ChatMessage
from . import gtk_a11y
from .favorites_dialog import FavoriteMessagesDialog, FavoriteRow

#: Providers of The Chat Place's own, listed whether or not they have a chat:
#: one of theirs that isn't there is gone, not unavailable.
_ALWAYS_LISTED = frozenset({IMPORTED, AGENTS})

#: Linux: GTK tells Orca of the row a list is put on whether or not the list
#: has the focus, and Orca asks which has it when it comes to that. Favorite
#: Messages stays open this long after its chat is there, so Orca knows
#: you're not in the messages yet, and doesn't read the row twice.
ORCA_HEARS_MS = 250

#: Why a favorite can't be gone to when its chat is there without its topic.
TOPIC_GONE = ("The topic this message was in is gone from this computer. The message is kept here "
              "to read and copy.")


def _as_in_conversation(favorite: FavoriteMessage, member: int) -> FavoriteMessage:
    """``favorite`` as an agent conversation has it (``agents.combine``): the
    key of each message starts with which member's chat it's from."""
    return replace(favorite, message_key=f"{member}:{favorite.message_key}")


class FavoritesHost:
    """Mixed into MainFrame."""

    favorites: FavoritesStore
    #: The open chat's favorite messages, by ``id`` of the message, as its
    #: rows were last written.
    _favorite_ids: Set[int] = frozenset()
    #: The messages list's row you marked, and its line: it isn't read again
    #: for that, as what was said has told you.
    _favorite_said: Optional[Tuple[Hashable, str]] = None
    #: The chat being marked, while its rows are written: the same.
    _favorite_quiet: Optional[str] = None
    #: Favorite Messages is open, and what to say once it has closed.
    _favorites_up = False
    _favorite_place = ""
    #: Called once the chat being opened has its messages in the list.
    _when_arrived: Optional[Callable[[], None]] = None

    # -- what rows say --------------------------------------------------------

    def _is_favorite_message(self, message: ChatMessage) -> bool:
        # The Message List Columns preview's made-up message has every column.
        return id(message) in self._favorite_ids or message.key == "sample"

    def _favorites_in_open_chat(self) -> Dict[int, FavoriteMessage]:
        """The open chat's favorite messages, by their place in it. In an agent
        conversation, those marked in its members' own chats too."""
        if self._open is None:
            return {}
        ours = self.favorites.in_chat(self._open)
        if self._open.provider == AGENTS:
            conversation = self._agent_conversation(self._open)
            for favorite in self.favorites.messages() if conversation is not None else ():
                index = conversation.member_index(*self._favorite_identity(favorite))
                if index is not None:
                    ours.append(_as_in_conversation(favorite, index))
        return favorites.find_all(self._chat_messages, ours)

    def _favorite_identity(self, favorite: FavoriteMessage) -> Tuple[str, str]:
        """Its chat as an agent conversation knows it: by its current topic
        (#780), which may not be the one the favorite is in."""
        if favorite.provider == "claude":
            for own in self.store.all():
                if own.topics and favorite.session_id in own.native_ids():
                    return favorite.provider, own.cli_session_id
        return favorite.provider, favorite.native_id

    def _find_favorite_rows(self) -> None:
        """Which of the open chat's messages are favorites, before its rows are
        written: nearly nothing to do in a chat with none."""
        self._favorite_ids = {id(self._chat_messages[index])
                              for index in self._favorites_in_open_chat()}

    def _favorites_keep_up(self) -> None:
        """The saved copies of the open chat's favorites, once it's stopped
        writing: a reply marked half-written is kept whole."""
        if self._open is None or self._chat_still_writing():
            return
        try:
            self.favorites.keep_up(self._open, self._chat_messages)
        except OSError:
            pass  # the copy stays as it was; the chat still has the rest

    # -- marking --------------------------------------------------------------

    def _favorite_in_messages(self) -> bool:
        """Favorite is about a message: you're in a chat's messages. Anywhere
        else it's the chat ``_selected_session`` gives, as for Properties."""
        return wx.Window.FindFocus() is self.chat_list and not self._express_open

    def _favorite_of(self, message: Optional[ChatMessage]) -> Optional[FavoriteMessage]:
        if message is None:
            return None
        return next((favorite for index, favorite in self._favorites_in_open_chat().items()
                     if self._chat_messages[index] is message), None)

    def _favorite_now(self) -> bool:
        """Whether what Favorite would change is one: the menu item's check."""
        if self._favorite_in_messages():
            return self._favorite_of(self._selected_message()) is not None
        info = self._selected_session()
        return info is not None and self.favorites.has_chat(info)

    def _sync_favorite_item(self) -> None:
        """As a menu opens, and after a change: the check is for what you're
        on now."""
        self.menu_items["favorite"].Check(self._favorite_now())

    def on_favorite(self, _event=None) -> None:
        """Session, Favorite (Ctrl+D): the message you're on in the messages
        list, or the chat you're on, is a favorite, or isn't any more."""
        try:
            if self._favorite_in_messages():
                self._toggle_favorite_message()
            else:
                self._toggle_favorite_chat()
        except OSError as exc:
            wx.MessageBox(f"Couldn't save your favorites: {save_problem(exc)}", "The Chat Place",
                          wx.OK | wx.ICON_WARNING, self)
        finally:
            # wx turned the check over as the item was chosen; the store decides.
            self._sync_favorite_item()

    def _toggle_favorite_message(self) -> None:
        message = self._selected_message()
        if message is None or self._open is None:
            self._feedback("No message selected.")
            return
        if message.kind == TOPIC:
            self._feedback("This is where a topic starts, not a message, so it can't be a favorite.")
            return
        if message.kind in TAIL_KINDS or not any(m is message for m in self._chat_messages):
            self._feedback("This isn't one of the chat's messages yet, so it can't be a favorite.")
            return
        favorite = self._favorite_of(message)
        if favorite is None:
            self.favorites.add(favorites.message_favorite(
                self._open, self._chat_messages, message))
        else:
            self.favorites.remove(favorite.id)
        self._favorite_rows_changed()
        self._feedback("Message added to favorites." if favorite is None
                       else "Message removed from favorites.")

    def _favorite_rows_changed(self) -> None:
        """The open chat's rows, now its favorites have changed. The one
        you're on isn't read again for it: it can be a whole long message."""
        if self._open is None or self._express_open or not self._chat_row_keys:
            return
        self._find_favorite_rows()
        here = self.chat_rows.place_key
        message = self._chat_shown.get(here)
        self._favorite_said = ((here, self._message_rows.row(message))
                               if message is not None else None)
        self._rebuild_chat_list()

    def _toggle_favorite_chat(self) -> None:
        info = self._selected_session()
        if info is None:
            self._feedback("No session selected.")
            return
        on = not self.favorites.has_chat(info)
        listed = any(key != EXPRESS_KEY for key in self._list_keys)
        self.favorites.set_chat(info, on)
        self._favorite_quiet = info.key
        try:
            self._refresh_list_in_place()
        finally:
            self._favorite_quiet = None
        if not on:
            self._announce_if_list_emptied()  # listing only favorites, and that was the last
        text = f"{info.title} {'added to' if on else 'removed from'} favorites."
        if listed and self._list_keys == [EXPRESS_KEY]:
            # Express's row is left, and says nothing of why it's alone.
            text += " " + end_sentence(self.session_rows.state.empty_text)
        self._feedback(text)

    # -- a chat that goes, or changes its key ---------------------------------

    def _favorites_kept_note(self, info: SessionInfo) -> str:
        """For the question before ``info`` is deleted (" Its 2 favorite
        messages stay in Tools, Favorite Messages.")."""
        return favorites.kept_note(len(self.favorites.in_chat(info)))

    def _favorites_chat_deleted(self, info: SessionInfo) -> None:
        try:
            self.favorites.chat_deleted(info)
        except OSError:
            pass  # its messages are still there; only what's said of the chat isn't as good

    def _favorites_to_members(self, info: SessionInfo, conversation) -> None:
        """The agent conversation ``info`` was deleted; its members' chats, and
        what was marked in it, are still there."""
        try:
            self.favorites.conversation_deleted(info, [m.identity for m in conversation.members])
        except OSError:
            pass  # still listed, as from a chat that's gone

    # -- the list of them -----------------------------------------------------

    def _favorite_chat(self, favorite: FavoriteMessage
                       ) -> Tuple[Optional[SessionInfo], FavoriteMessage]:
        """The chat ``favorite`` is in as it's listed now, and the favorite as
        it's found there. A chat that has joined an agent conversation is
        read in the conversation, where each message's key says whose it is."""
        info = self._current_info(favorite.chat_key) or next(
            (s for s in self._snapshot.sessions if favorites.is_in(favorite, s)), None)
        if info is not None:
            return info, favorite
        identity = self._favorite_identity(favorite)
        conversation = self.agents.containing(*identity)
        if conversation is not None:
            index = conversation.member_index(*identity)
            info = self._current_info(conversation.key)
            if info is not None:
                return info, _as_in_conversation(favorite, index)
        return None, favorite

    def _favorite_unlisted(self, favorite: FavoriteMessage) -> bool:
        """Its chat isn't listed because no chat of its AI is (turned off in
        Settings, signed out, or not read yet), which says nothing of whether
        it's still there."""
        return (self._first_snapshot or not favorite.chat_deleted
                and favorite.provider not in _ALWAYS_LISTED
                and all(s.provider != favorite.provider for s in self._snapshot.sessions))

    def _favorite_problem(self, favorite: FavoriteMessage) -> str:
        """Why ``favorite`` can't be gone to in its chat, or ""."""
        info, _there = self._favorite_chat(favorite)
        title = favorite.title or "That chat"
        if info is None:
            if self._first_snapshot:
                return "Your chats are still being read. Try again in a moment."
            if self._favorite_unlisted(favorite):
                return (f"{title} can't be opened: no {provider_name(favorite.provider)} chats "
                        "are listed just now. The message is kept here to read and copy.")
            return f"{title} is gone. The message is kept here to read and copy."
        if self._favorite_topic_gone(info, favorite):
            return TOPIC_GONE
        if (info.provider == "claude" and not self._favorite_still_there(info, favorite)
                and not (self._open is not None and self._open.key == info.key)):
            # Claude Code deletes old transcripts, and the row can outlive one.
            if info.topics:
                return TOPIC_GONE
            return (f"The messages of {info.title} are gone from this computer. This one is "
                    "kept here to read and copy.")
        return ""

    def _favorite_topic_gone(self, info: SessionInfo, favorite: FavoriteMessage) -> bool:
        """The chat ``info`` is there, but not the topic (#780) the favorite
        was in: its copy may be the only one, even with the chat open."""
        if info.provider != "claude":
            return False
        own = self.store.get(info.cli_session_id)
        # Marked before the chat had a second topic, a favorite names none; the
        # chat can be back to one, without the topic it was in.
        if not (info.topics or favorite.topic or own is not None and own.topic_key):
            return False
        return favorite.session_id not in {info.cli_session_id, *(t.native_id for t in info.topics)}

    def _favorite_still_there(self, info: SessionInfo, favorite: FavoriteMessage) -> bool:
        """The chat ``info`` has messages to go to: those of the favorite's own
        topic, in a chat with several (#780). Its current one may not have any
        yet, and an earlier one can be read from its kept copy."""
        if not info.topics:
            return info.transcript_path() is not None
        parts = [replace(part) for part in each_topic(info)]  # looking marks a kept one
        return any(self.sessions.has_history(part) for part in
                   [p for p in parts if p.cli_session_id == favorite.session_id] or parts)

    def _favorite_rows(self) -> List[FavoriteRow]:
        rows = []
        for favorite in self.favorites.messages():
            info, _there = self._favorite_chat(favorite)
            gone = info is None and not self._favorite_unlisted(favorite)
            rows.append(FavoriteRow(favorite, favorite.row(
                title=info.title if info is not None else "", gone=gone,
                topic_gone=info is not None and self._favorite_topic_gone(info, favorite))))
        return rows

    def _remove_favorite(self, favorite: FavoriteMessage) -> bool:
        try:
            self.favorites.remove(favorite.id)
        except OSError as exc:
            wx.MessageBox(f"Couldn't save your favorites: {save_problem(exc)}", "The Chat Place",
                          wx.OK | wx.ICON_WARNING, self._open_modal() or self)
            return False
        self._favorite_rows_changed()
        return True

    def on_favorite_messages(self, _event=None) -> None:
        """Tools, Favorite Messages (Ctrl+B): every message you've
        marked, from every chat. Enter goes to it in its chat."""
        returning_to = wx.Window.FindFocus()
        # Said from the dialog, which VoiceOver needs while it's in front.
        dialog = FavoriteMessagesDialog(
            self, self._favorite_rows(), problem=self._favorite_problem, go=self._go_from_favorites,
            copy=self._copy_text, remove=self._remove_favorite, choose=self._choose,
            say=lambda text: self._feedback(text, window=dialog))
        self._favorites_up, self._favorite_place = True, ""
        try:
            dialog.ShowModal()
            chosen = dialog.chosen
        finally:
            self._favorites_up, self._when_arrived = False, None
            dialog.Destroy()
        if chosen is None:
            if returning_to and wx.Window.FindFocus() is not returning_to:
                returning_to.SetFocus()
            return
        if self._messages_on_return and self._here():
            # Windows has done this as the window became active again.
            self._messages_on_return = False
            self._to_messages()
        place, self._favorite_place = self._favorite_place, ""
        if place:
            self._feedback(place)

    def _go_from_favorites(self, favorite: FavoriteMessage, done: Callable[[], None]) -> None:
        """Enter in Favorite Messages: its chat opens on it behind the dialog,
        and ``done`` closes it. The focus then goes to the messages, whatever
        had it before, and never by way of the chat you came from."""
        self._messages_on_return = True
        self._when_arrived = done
        # Linux: the messages kept GTK's focus in the window behind, so Orca
        # read the row there as it was selected (and see ORCA_HEARS_MS).
        gtk_a11y.clear_focus(self)
        self._go_to_favorite(favorite)
        if not self._chat_arrival.loading:
            self._chat_has_arrived()  # it was open already, or can't be

    def _chat_has_arrived(self) -> None:
        """The chat being opened has its messages in the list. After what
        follows the rows: where you are in it. And after any key pressed as
        they went in, which can be seconds in a very long chat: a timer comes
        only when no key waits, so Escape reaches the dialog, not the messages
        once it has closed, where it went on to the session list (bld10)."""
        done = self._when_arrived

        def close():
            if done is not None and self._when_arrived is done:
                self._when_arrived = None
                done()
        if done is not None:
            self._later(ORCA_HEARS_MS if gtk_a11y.IS_LINUX else 1, close)

    def _say_favorite_place(self, text: str) -> None:
        """Where the message gone to is. The message itself is read as the
        focus lands on it, so it isn't said as well (#312)."""
        if self._favorites_up:
            self._favorite_place = text  # said once the dialog has closed, and it's been read
        else:
            self._feedback(text)

    def _go_to_favorite(self, favorite: FavoriteMessage) -> None:
        """Its chat, on the message, as from Find in All Sessions. An archived
        or hidden chat opens without coming back to the list."""
        info, there = self._favorite_chat(favorite)
        if info is None:
            self._feedback(self._favorite_problem(favorite))
            return
        self._go_to_match(Match(info.key, info.title, there.message_key, there.who,
                                there.timestamp, "", index=-1, favorite=there))

    @staticmethod
    def _match_is_in(match: Match, messages) -> bool:
        """Whether ``messages``, not yet the open chat's, have a match."""
        if match.favorite is None:
            return any(m.key == match.message_key for m in messages)
        return favorites.locate(messages, match.favorite) >= 0

    def _match_place(self, match: Match) -> Tuple[int, str]:
        """Where a match is among the open chat's messages, and its key: a
        favorite's is worked out from the messages as they are now."""
        if match.favorite is None:
            return match.index, match.message_key
        index = favorites.locate(self._chat_messages, match.favorite)
        return (index, self._chat_messages[index].key) if index >= 0 else (-1, "")
