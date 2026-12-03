"""A messages list's rows (#799), the main window's and a subagent's
conversation's alike: what each says, and when the one you're on is rewritten.

A row had two texts: the raw first line on screen ("Claude: ## Results") and,
as its accessible name, the whole message in words. A screen reader that reads
the one on arriving and the other on arrowing read two things. Now the row's
text is its name.

A row that holds its whole message changes with every piece of a reply being
written, and a rewritten row under focus is read again. So the row you're on
is held: while it only grows past its first line it stays as it was, and it's
written once you leave it.
"""
from __future__ import annotations

from typing import Callable, Dict, Iterable, List, Optional, Sequence, Tuple

import wx

from .. import announce
from ..transcript import TOOL, ChatMessage
from .a11y import set_row_text


#: The most of a message its row shows, in characters as Windows counts them
#: (UTF-16). Windows draws a very long list box row as a blank one: on CI
#: 40,000 characters drew and 50,000 didn't, whatever the letters
#: (tests/test_message_rows.py).
ROW_LIMIT = 40_000


def _key(message: ChatMessage) -> tuple:
    """What a message's words are made from. The label too: a steering row's
    says where it is, and changes while its text doesn't (#238)."""
    return message.label, message.text, message.cost, message.kind == TOOL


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
        whole, first = whole or message.first_line(), first or message.first_line()
        known[key] = (_with_cost(f"{message.label}: {whole}", message),
                      _with_cost(f"{message.label}: {first}", message))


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


class MessageRows:
    """``whole()`` is Settings' "read the whole message" as it is now.
    ``write()`` brings the list up to date; it's called when the held row can
    be written, and never once the list has gone."""

    def __init__(self, listbox: wx.ListBox, whole: Callable[[], bool],
                 write: Callable[[], None]):
        self._list = listbox
        self._whole = whole
        self._write = write
        #: Each row's raw first line when the list was last filled. By row,
        #: as two messages can share a key (text either side of a tool call).
        self._basis: List[str] = []
        #: The row waiting to be written, if one is.
        self.held: Optional[int] = None
        #: Every message's words, so a long chat isn't worked out again with
        #: every piece of a reply. Only the window's thread touches it: a
        #: read fills a dict of its own (``prepare_words``), then added here.
        self.known: Dict[tuple, Tuple[str, str]] = {}
        listbox.Bind(wx.EVT_LISTBOX, self._moved)
        listbox.Bind(wx.EVT_KILL_FOCUS, self._moved)

    # -- what a row says -----------------------------------------------------

    def words(self, message: ChatMessage) -> str:
        """The whole message as one line of words, with who said it."""
        prepare_words([message], self.known)
        return self.known[_key(message)][0]

    def row(self, message: ChatMessage) -> str:
        """A message's row: the same words as its name, or, with Settings
        reading only first lines, the first line without its markdown marks."""
        if self._whole():
            return shown_text(self.words(message))
        prepare_words([message], self.known)
        return self.known[_key(message)][1]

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

    # -- keeping them up to date ---------------------------------------------

    def update(self, messages: Sequence[ChatMessage], lines: Sequence[str],
               current: Sequence[str], count: int) -> Optional[int]:
        """The first ``count`` rows, which show these same messages, rewritten
        where they changed. The row you're on is held if its first line
        didn't change: returns which."""
        held = None
        selected = self._list.GetSelection()
        focused = self._list.HasFocus()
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
        self._basis, self.held, self.known = [], None, {}

    def settle(self) -> None:
        """Write the held row if you've left it. Called after the selection or
        focus moves, and on each refresh, as the selection also moves with no
        event (Find, a right-click)."""
        if self.held is None or not self._list or self._list.IsBeingDeleted():
            return
        if self._list.HasFocus() and self._list.GetSelection() == self.held:
            return
        self._write()

    def _moved(self, event) -> None:
        event.Skip()
        if self.held is not None:
            wx.CallAfter(self.settle)  # once the list has finished moving


def _with_cost(said: str, message: ChatMessage) -> str:
    """``said`` with a reply's cost as its last words (#692)."""
    if not message.cost:
        return said
    said = said.rstrip()
    return f"{said}{'' if said.endswith(('.', '!', '?', '…', ':')) else '.'} {message.cost}"
