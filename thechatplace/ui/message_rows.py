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

from typing import Callable, Dict, Iterable, List, Optional, Sequence

import wx

from .. import announce
from ..transcript import TOOL, ChatMessage
from ..ui_text import one_line
from .a11y import set_row_text


def _key(message: ChatMessage) -> tuple:
    """What a message's words are made from. The label too: a steering row's
    says where it is, and changes while its text doesn't (#238)."""
    return message.label, message.text, message.cost, message.kind == TOOL


def prepare_words(messages: Iterable[ChatMessage], known: Dict[tuple, str]) -> str:
    """The messages' words, added to ``known``; returns the last one's. Run
    where a chat is read, off the window's thread: a long chat's take seconds,
    and its rows need them all at once."""
    said = ""
    for message in messages:
        key = _key(message)
        said = known.get(key, "")
        if not said:
            # A command isn't a sentence: it gets no stop of ours at its end.
            spoken = announce.spoken_markdown(message.text, describe_code=True,
                                              end_stop=message.kind != TOOL) or message.first_line()
            said = known[key] = _with_cost(f"{message.label}: {spoken}", message)
    return said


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
        #: The words of each message shown, so a long chat isn't worked out
        #: again with every piece of a reply (``prepare_words`` fills it).
        self.known: Dict[tuple, str] = {}
        listbox.Bind(wx.EVT_LISTBOX, self._moved)
        listbox.Bind(wx.EVT_KILL_FOCUS, self._moved)

    # -- what a row says -----------------------------------------------------

    def words(self, message: ChatMessage) -> str:
        """The whole message as one line of words, with who said it."""
        return prepare_words([message], self.known)

    def row(self, message: ChatMessage) -> str:
        """A message's row: the same words as its name, or, with Settings
        reading only first lines, the first line without its markdown marks."""
        if self._whole():
            return self.words(message)
        first = message.first_line()
        return _with_cost(f"{message.label}: {one_line(first, 300) or first}", message)

    def lines(self, messages: Sequence[ChatMessage]) -> List[str]:
        """Every message's row. Words no longer shown are forgotten."""
        before, self.known = self.known, {}
        for message in messages:
            key = _key(message)
            if key in before:
                self.known[key] = before[key]
        return [self.row(message) for message in messages]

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

    def rewrite_all(self) -> None:
        """Hold nothing the next time: what rows say was changed in Settings."""
        self._basis, self.held = [], None

    def clear(self) -> None:
        """The list shows no messages now: another chat is loading, say."""
        self.rewrite_all()
        self.known = {}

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
