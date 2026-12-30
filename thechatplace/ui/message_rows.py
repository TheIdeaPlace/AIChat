"""A messages list's rows (#799), the main window's and a subagent's
conversation's alike: what each says (``MessageWords``), and in a subagent's
conversation when the one you're on is rewritten (``MessageRows``). The main
window's list leaves that to the one list control (``list_control``, #876).

A row had two texts: the raw first line on screen ("Claude: ## Results") and,
as its accessible name, the whole message in words. A screen reader that reads
the one on arriving and the other on arrowing read two things. Now the row's
text is its name.

A row that holds its whole message changes with every piece of a reply being
written, and a rewritten row under focus is read again. So the row you're on
is held: while it only grows past its first line it stays as it was, and it's
written once you leave it, or once the reply is finished (#851).
"""
from __future__ import annotations

from datetime import date
from typing import Callable, Dict, Iterable, List, Optional, Sequence, Tuple

import wx

from .. import announce, row_look
from ..message_columns import (DEFAULT_MESSAGE_FIELDS, MESSAGE_FIELD_COST, MESSAGE_FIELD_FAVORITE,
                               MESSAGE_FIELD_SPEAKER, MESSAGE_FIELD_TEXT, MESSAGE_FIELD_TIME, join_row, spoken_time)
from ..transcript import TOOL, ChatMessage
from .a11y import set_row_text


#: The most of a message its row shows, in characters as Windows counts them
#: (UTF-16). Windows draws a very long list box row as a blank one: on CI
#: 40,000 characters drew and 50,000 didn't, whatever the letters
#: (tests/test_message_rows.py).
ROW_LIMIT = 40_000


def _key(message: ChatMessage) -> tuple:
    """What a message's words are made from. Only its text: who said it, its
    cost and its time are put around the words as the row is made, in the
    order View, Message List Columns chose, so a change of columns (or a
    steering row's label, #238) has nothing to work out again."""
    return message.text, message.kind == TOOL


def row_text(message: ChatMessage, text: str, fields: Sequence[str],
             said_time: Callable[[str], str] = spoken_time, favorite: bool = False) -> str:
    """A row with ``text`` as its message and the other ``fields`` around it.
    The time is worked out only when it's shown, by ``said_time``. ``favorite``:
    it's one of your favorites (#312)."""
    return join_row(row_parts(message, text, fields, said_time, favorite), fields)


def row_parts(message: ChatMessage, text: str, fields: Sequence[str],
              said_time: Callable[[str], str] = spoken_time,
              favorite: bool = False) -> Dict[str, str]:
    """What ``row_text`` joins, by column; also how the row is drawn."""
    if message.note:
        # A reply's note (#749), such as which of Claude's checks won't run,
        # is said after its words and before its cost, wherever the columns
        # put the text.
        text = text.rstrip()
        text = f"{text}{'' if text.endswith(('.', '!', '?', '…', ':')) else '.'} {message.note}"
    parts = {MESSAGE_FIELD_SPEAKER: message.label, MESSAGE_FIELD_TEXT: text,
             MESSAGE_FIELD_COST: message.cost,
             MESSAGE_FIELD_FAVORITE: "Favorite" if favorite else ""}
    if MESSAGE_FIELD_TIME in fields:
        parts[MESSAGE_FIELD_TIME] = said_time(message.timestamp)
    return parts


def prepare_words(messages: Iterable[ChatMessage], known: Dict[tuple, Tuple[str, str]]) -> None:
    """Each message's words, whole and as a first line, added to ``known``. Run
    where a chat is read, off the window's thread: its rows need them all at
    once. Tool activity's too, shown or not, and whichever Settings reads, so
    turning either on or off has nothing to work out."""
    for message in messages:
        key = _key(message)
        if key in known:
            continue
        if message.kind == TOOL:
            # A tool row's text is as the transcript's reader made it (a Claude
            # command's description or the command, cut short): its stars, underscores, pipes
            # and backticks aren't markdown, and it isn't a sentence. Only its
            # line breaks go, as a row is one line.
            whole = " ".join(filter(None, map(str.strip, message.text.splitlines())))
            first = message.first_line()
        else:
            whole = announce.spoken_markdown(message.text, describe_code=True)
            first = announce.first_spoken_line(message.text)
        known[key] = (whole or message.first_line(), first or message.first_line())


def shown_text(text: str) -> str:
    """``text`` as a row shows it: all of it, up to ``ROW_LIMIT``, cut at a word
    with "…". The row's accessible name isn't cut."""
    if len(text) <= ROW_LIMIT // 2:
        return text  # whatever its characters, it fits
    units = text.encode("utf-16-le", "surrogatepass")
    if len(units) <= ROW_LIMIT * 2:
        return text
    cut = units[:(ROW_LIMIT - 1) * 2].decode("utf-16-le", "ignore")
    space = cut.rfind(" ")
    return (cut[:space] if space > ROW_LIMIT // 4 else cut).rstrip(" ,.;:-") + "…"


class MessageWords:
    """What each message's row says. ``whole()`` is Settings' "read the whole
    message" as it is now; ``fields()`` View, Message List Columns' parts;
    ``favorite(message)`` whether it's one of your favorites (#312)."""

    def __init__(self, whole: Callable[[], bool],
                 fields: Callable[[], Sequence[str]] = lambda: DEFAULT_MESSAGE_FIELDS,
                 favorite: Callable[[ChatMessage], bool] = lambda message: False):
        self._whole = whole
        self._favorite = favorite
        #: View, Message List Columns as it is now: which parts a row reads.
        self._fields = fields
        #: Every message's words, so a long chat isn't worked out again with
        #: every piece of a reply. Only the window's thread touches it: a
        #: read fills a dict of its own (``prepare_words``), then added here.
        self.known: Dict[tuple, Tuple[str, str]] = {}
        #: Each time stamp as the Time column says it, for the day it was
        #: worked out on (#845): every refresh rewrites every row, and today's
        #: "3:42 PM" gains its day at midnight.
        self._times: Dict[str, str] = {}
        self._times_day = None

    # -- what a row says -----------------------------------------------------

    def _said_time(self, stamp: str) -> str:
        today = date.today()
        if today != self._times_day or len(self._times) > 100_000:
            self._times, self._times_day = {}, today
        said = self._times.get(stamp)
        if said is None:
            said = self._times[stamp] = spoken_time(stamp)
        return said

    def words(self, message: ChatMessage) -> str:
        """The whole message as one line of words, with the columns chosen
        around it (who said it, its cost, its time)."""
        prepare_words([message], self.known)
        return row_text(message, self.known[_key(message)][0], self._fields(), self._said_time,
                        self._favorite(message))

    def words_with(self, message: ChatMessage, fields: Sequence[str]) -> str:
        """The row as the columns ``fields`` would make it, whole or first
        line as Settings reads it: View, Message List Columns' preview."""
        prepare_words([message], self.known)
        return row_text(message, self.known[_key(message)][0 if self._whole() else 1], fields,
                        self._said_time,
                        self._favorite(message))

    def short_line(self, message: ChatMessage) -> str:
        """The message's first line in words, with the chosen columns around
        it: what Find says on landing on a message. Without its markdown marks
        (#816), as the row says it with Settings reading first lines: a
        heading's "##" was said."""
        prepare_words([message], self.known)
        return row_text(message, self.known[_key(message)][1], self._fields(), self._said_time,
                        self._favorite(message))

    def row(self, message: ChatMessage) -> str:
        """A message's row: the same words as its name, or, with Settings
        reading only first lines, the first line without its markdown marks."""
        if self._whole():
            return shown_text(self.words(message))
        prepare_words([message], self.known)
        return row_text(message, self.known[_key(message)][1], self._fields(), self._said_time,
                        self._favorite(message))

    def look(self, message: ChatMessage) -> row_look.Look:
        """How a message's row is drawn: the parts ``row`` joins, laid out."""
        prepare_words([message], self.known)
        fields = self._fields()
        text = self.known[_key(message)][0 if self._whole() else 1]
        return row_look.message(message, row_parts(message, text, fields, self._said_time,
                                                   self._favorite(message)), fields)

    def lines(self, shown: Sequence[ChatMessage], every: Sequence[ChatMessage]) -> List[str]:
        """The row of each message in ``shown``. Words of messages that are in
        neither it nor ``every`` (tool activity too, shown or hidden) are
        forgotten."""
        before, self.known = self.known, {}
        for message in (*every, *shown):
            key = _key(message)
            if key in before:
                self.known[key] = before[key]
        return [self.row(message) for message in shown]

    def clear(self) -> None:
        """Another chat's messages next: nothing worked out is for them."""
        self.known = {}


class MessageRows(MessageWords):
    """A list of them, kept up to date. ``write()`` brings the list up to
    date; it's called when the held row can be written, and never once the
    list has gone."""

    def __init__(self, listbox: wx.ListBox, whole: Callable[[], bool],
                 write: Callable[[], None],
                 fields: Callable[[], Sequence[str]] = lambda: DEFAULT_MESSAGE_FIELDS,
                 writing: Callable[[], bool] = lambda: True):
        super().__init__(whole, fields)
        self._list = listbox
        self._write = write
        #: Whether the chat is still writing its reply (#851). The row you're
        #: on is held only while it is: once the turn ends nothing more comes,
        #: so the row is written as it finished, once, as a native list's
        #: row says its new text, and say-line reads the finished reply.
        self._writing = writing
        #: Each row's raw first line when the list was last filled. By row,
        #: as two messages can share a key (text either side of a tool call).
        self._basis: List[str] = []
        #: The row waiting to be written, if one is.
        self.held: Optional[int] = None
        listbox.Bind(wx.EVT_LISTBOX, self._moved)
        listbox.Bind(wx.EVT_KILL_FOCUS, self._moved)

    # -- keeping them up to date ---------------------------------------------

    def update(self, messages: Sequence[ChatMessage], lines: Sequence[str],
               current: Sequence[str], count: int) -> Optional[int]:
        """The first ``count`` rows, which show these same messages, rewritten
        where they changed. The row you're on is held if its first line
        didn't change: returns which."""
        held = None
        selected = self._list.GetSelection()
        focused = self._list.HasFocus() and self._writing()
        for i in range(count):
            if current[i] == lines[i]:
                continue
            if (i == selected and focused and i < len(self._basis)
                    and self._basis[i] == messages[i].list_line()):
                held = i
                continue
            set_row_text(self._list, i, lines[i])
        return held

    def filled(self, messages: Sequence[ChatMessage], held: Optional[int] = None) -> None:
        """The list shows ``messages`` now, but for the row ``held``."""
        self.held = held
        self._basis = [message.list_line() for message in messages]

    def clear(self) -> None:
        """The list shows no messages now: another chat is loading, say."""
        super().clear()
        self._basis, self.held = [], None

    def settle(self) -> None:
        """Write the held row if you've left it, or once its chat has
        finished writing (#851). Called after the selection or focus moves,
        and on each refresh, as the selection also moves with no event (Find,
        a right-click), and the turn ends with no event here."""
        if self.held is None or not self._list or self._list.IsBeingDeleted():
            return
        if (self._list.HasFocus() and self._list.GetSelection() == self.held
                and self._writing()):
            return
        self._write()

    def _moved(self, event) -> None:
        event.Skip()
        if self.held is not None:
            wx.CallAfter(self.settle)  # once the list has finished moving
