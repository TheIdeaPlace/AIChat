"""Express (#737): what every chat is doing, in one list.

One row pinned at the top of the session list opens a list with a row per
chat: its name, provider, what it's doing now (needs you, working, idle) and
its newest line, as the session list's Last message column and the end of the
chat itself say it. It's built only from what the session list already has
(``SessionInfo``s from the snapshot, with ``last_message`` and ``last_reply``
filled in by each provider), so it works the same for every provider and
needs nothing of their own.

Plain data and words, no wx: ``ui/express.py`` is the window's side.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Iterable, List, Optional, Sequence, Tuple

from .sessions import (FIELD_LAST_MESSAGE, FIELD_LAST_REPLY, FIELD_TITLE, NEEDS_YOU, SORT_ORDERS,
                       SORT_SPOKEN, SORT_TITLE, WORKING, SessionInfo, sort_sessions)

#: Express's own orders (View, Sort Express), as (value, menu label): the
#: session list's, or any order Sort Sessions has (#848), whose values are
#: ``sessions.SORT_VALUES``. Saved as ``SpeechSettings.express_order``; never
#: rename a value.
ORDER_LIST = "list"
ORDERS = [(ORDER_LIST, "Same as the Session &List")] + list(SORT_ORDERS)
ORDER_VALUES = [value for value, _label in ORDERS]
#: Express follows the order already chosen for the session list until
#: another is chosen for it.
DEFAULT_ORDER = ORDER_LIST
#: Said after choosing one: "Express sorted newest first."
ORDER_SPOKEN = {ORDER_LIST: "the same as the session list", **SORT_SPOKEN}
#: Orders saved by 0.6.5's test builds, before #848: Needs You First was the
#: default, and settings are saved whole, so it says nothing about a choice;
#: By Name is By Title now.
_OLD_ORDERS = {"needs_you": ORDER_LIST, "name": SORT_TITLE}

#: The Express row's key in the session list. Never a chat's: no provider's
#: keys look like this ("claude:...", "codex:...", a bare UUID), so nothing
#: that takes a chat's key ever finds it in the snapshot.
EXPRESS_KEY = "express"


@dataclass
class ExpressRow:
    """The session list's Express row, standing in for a ``SessionInfo``
    where the list writes its rows: it has a key and a line, nothing else.
    It's never in the snapshot, so ``MainFrame._current_info`` never finds
    it, and no chat command can act on it."""

    text: str
    key: str = EXPRESS_KEY
    state: str = ""
    last_message: str = ""

    def list_line(self, now_ms: Optional[int] = None, fields=None) -> str:
        return self.text

    def list_parts(self, now_ms: Optional[int] = None, fields=None) -> List[Tuple[str, str]]:
        """Its words (``summary``) as a chat's columns, to draw it as one."""
        name, *rest = self.text.split(", ")
        return [(FIELD_TITLE, name)] + [("", text) for text in rest]


def has_something(info: SessionInfo) -> bool:
    """A chat with something in it yet: a reply, or at least a message."""
    return bool(info.last_reply or info.last_message)


def chats(shown: Iterable[SessionInfo], count: int) -> List[SessionInfo]:
    """The chats Express lists: those the session list shows (its view,
    groups, hidden chats and filter already applied), with something in
    them, the ``count`` with the newest activity, newest first. ``sort``
    puts them in the order chosen."""
    rows = [s for s in shown if s.key != EXPRESS_KEY and has_something(s)]
    rows.sort(key=lambda s: s.last_activity_ms, reverse=True)
    return rows[:max(count, 0)]


def sort(rows: Sequence[SessionInfo], order: str, list_order: str) -> List[SessionInfo]:
    """``rows`` in Express's ``order``; ``list_order`` is the session list's
    (``SpeechSettings.session_order``), for "Same as the Session List". Which
    chats are in Express doesn't depend on the order: they're always the
    newest (``chats``), so sorting by title never pushes out a busy chat."""
    return sort_sessions(rows, list_order if order == ORDER_LIST else order)


def clean_order(raw) -> str:
    """A saved Express order made safe: an old one as it is called now, and
    an unknown one the default."""
    if isinstance(raw, str):
        raw = _OLD_ORDERS.get(raw, raw)
    return raw if raw in ORDER_VALUES else DEFAULT_ORDER


def ordered(previous_keys: Sequence[str], rows: Sequence[SessionInfo],
            listed: Sequence[SessionInfo], frozen: bool) -> List[SessionInfo]:
    """The rows in the order to show them. ``frozen`` (you're in the list, or
    in a dialog over it): the rows already shown stay where they are, even
    one that's dropped out of the newest ``count`` (``listed`` has every chat
    Express could show), and new ones go at the end, so the row you're on
    never moves. Otherwise ``rows``, as they come."""
    if not frozen or not previous_keys:
        return list(rows)
    by_key = {s.key: s for s in listed}
    by_key.update({s.key: s for s in rows})
    kept = [by_key[key] for key in previous_keys if key in by_key]
    before = set(previous_keys)
    return kept + [s for s in rows if s.key not in before]


def _chats(count: int) -> str:
    return "no chats" if count == 0 else "1 chat" if count == 1 else f"{count} chats"


def summary(rows: Sequence[SessionInfo]) -> str:
    """The session list's Express row: "Express, 7 chats, 1 needs you, 2
    working, 2 with new replies", each part only when it isn't none. New
    replies are the chats' own New reply marks, as their rows in the session
    list say "new reply"."""
    text = f"Express, {_chats(len(rows))}"
    needs = sum(1 for s in rows if s.state == NEEDS_YOU)
    if needs:
        text += f", {needs} {'needs' if needs == 1 else 'need'} you"
    working = sum(1 for s in rows if s.state == WORKING)
    if working:
        text += f", {working} working"
    new = sum(1 for s in rows if s.unread)
    if new:
        text += ", 1 with a new reply" if new == 1 else f", {new} with new replies"
    return text


def heading(count: int) -> str:
    """What the status bar and "Back in Express, 7 chats." say: "Express, 7
    chats". The list itself is named "Messages in Express" (#870)."""
    return f"Express, {_chats(count)}"


#: Where the reply box would be while Express is open.
REPLY_NOTE = "Press R to reply to the chat you're on."
#: The list with no chats in it.
EMPTY_LINE = ("No chats to show yet. Express lists the chats the session list is showing "
              "that have something in them.")


def row_text(info: SessionInfo, fields: Sequence[str], now_ms: Optional[int] = None,
             whole: bool = False) -> str:
    """One Express row: the chosen columns in order, each only when it has
    something to say, never empty. ``whole``: the latest reply as kept
    (``ui_text.REPLY_LIMIT``), for a screen reader, rather than cut short
    as the row shows it."""
    return ", ".join(text for _field, text in row_parts(info, fields, now_ms, whole))


def row_parts(info: SessionInfo, fields: Sequence[str], now_ms: Optional[int] = None,
              whole: bool = False) -> List[Tuple[str, str]]:
    """The row's columns, ``(field, words)``, as ``row_text`` joins them and
    as the row is drawn (``row_look``)."""
    values = info.field_values(now_ms)
    if whole:
        values[FIELD_LAST_REPLY] = info.last_reply
        values[FIELD_LAST_MESSAGE] = whole_newest_line(info)
    return ([(f, values[f]) for f in fields if values.get(f)]
            or [(FIELD_TITLE, values[FIELD_TITLE])])


def whole_newest_line(info: SessionInfo) -> str:
    """The newest line with as much of it as Express keeps, for a screen
    reader: when it's the AI's latest reply (the line is that reply cut
    short), "Claude: " and the reply as kept (``ui_text.REPLY_LIMIT``);
    otherwise the line itself. Your own messages are kept only as the line."""
    line = info.last_message
    label, sep, shown = line.partition(": ")
    stem = shown.rstrip("…").rstrip()
    if sep and label != "You" and stem and info.last_reply.startswith(stem):
        return f"{label}: {info.last_reply}"
    return line


def reply_title(info: SessionInfo) -> str:
    """The reply dialog's title and its box's label, naming where the text
    goes: "Reply to Release notes (Claude)"."""
    from .agents import provider_name
    # An agent conversation names its members' providers ("Claude + Codex").
    provider = info.provider_label or provider_name(info.provider)
    return f"Reply to {info.title or 'Untitled session'} ({provider})"
