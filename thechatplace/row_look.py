"""How a list row is laid out for the eye: its name in bold, the rest beside
or under it. The words are the row's own (``list_model.Row.text``), split into
the pieces they were joined from, so what's drawn and what a screen reader
reads can't come to say different things (#799). Only the order can differ: a
row is drawn on two or three short lines, so what you'd look for first (needs
you, a new reply) comes first there, and what is the same on most rows
(Claude subscription, idle) last, where it's cut off when there's no room.

Windowless, so it's tested without wx; ``ui/row_drawing.py`` draws it, on
Windows. A Mac's and Linux's own lists show the row's text as ever.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Dict, Optional, Sequence, Tuple

from .message_columns import MESSAGE_FIELD_SPEAKER, MESSAGE_FIELD_TEXT
from .sessions import (FIELD_CHARGED, FIELD_KIND, FIELD_LAST_MESSAGE, FIELD_LAST_REPLY,
                       FIELD_NEW_REPLY, FIELD_STATUS, FIELD_TITLE, NEEDS_YOU, WORKING)
from .transcript import QUEUED, STEERING, TOPIC, USER, ChatMessage

# What a row is, which says how its name and its background are drawn.
CHAT = "chat"          # a chat in the session list or in Express
AI = "ai"              # a reply, or anything else that isn't yours
YOURS = "yours"        # your message, sent, queued or steered
QUIET = "quiet"        # tool activity and thinking
DIVIDER = "divider"    # a topic starts here

# How a detail stands out.
SOFT = "soft"
ALERT = "alert"        # it needs you
NEWS = "news"          # working now, or a reply you haven't read

#: Session details with something to tell you, first; the ones most rows
#: share, last. The rest keep the order chosen in the columns.
_LAST = (FIELD_CHARGED, FIELD_KIND)
_YOUR_KINDS = frozenset({USER, QUEUED, STEERING})


@dataclass(frozen=True)
class Look:
    """``title`` is the bold line, ``details`` the words with it, each with how
    it stands out, and ``body`` the text under them, over the lines left."""
    kind: str
    title: str = ""
    details: Tuple[Tuple[str, str], ...] = ()
    body: str = ""


def _tone(field: str, text: str) -> str:
    if field == FIELD_STATUS and text.startswith(NEEDS_YOU):
        return ALERT
    if field == FIELD_NEW_REPLY or (field == FIELD_STATUS and text.startswith(WORKING)):
        return NEWS
    return SOFT


def _rank(field: str, tone: str) -> int:
    if tone != SOFT:
        return 0
    if field == FIELD_STATUS:
        return 2  # idle, which most chats are
    return 3 if field in _LAST else 1


def chat(parts: Sequence[Tuple[str, str]], lines: int = 2) -> Look:
    """A chat's row from its columns, ``(field, words)`` in the chosen order
    (``SessionInfo.list_parts``). ``lines``: with a third, the newest line or
    reply has it to itself."""
    title = next((text for field, text in parts if field == FIELD_TITLE), "")
    rest = [(field, text) for field, text in parts if field != FIELD_TITLE]
    body = ""
    if lines > 2:
        said = [text for field, text in rest if field in (FIELD_LAST_MESSAGE, FIELD_LAST_REPLY)]
        body = "  ".join(said)
        rest = [(f, text) for f, text in rest if f not in (FIELD_LAST_MESSAGE, FIELD_LAST_REPLY)]
    if not title and rest:
        title, rest = rest[0][1], rest[1:]
    details = [(field, text, _tone(field, text)) for field, text in rest]
    details.sort(key=lambda d: _rank(d[0], d[2]))  # stable: ties keep your order
    return Look(CHAT, title, tuple((text, tone) for _field, text, tone in details), body)


def message(said: ChatMessage, parts: Dict[str, str], fields: Sequence[str]) -> Look:
    """A message's row from the parts its text was joined from
    (``message_columns.join_row``)."""
    kind = (DIVIDER if said.kind == TOPIC else YOURS if said.kind in _YOUR_KINDS
            else QUIET if said.is_activity else AI)
    shown = {field: parts.get(field, "").strip() for field in fields}
    return Look(kind, shown.pop(MESSAGE_FIELD_SPEAKER, ""),
                tuple((text, SOFT) for field, text in shown.items()
                      if text and field != MESSAGE_FIELD_TEXT),
                shown.get(MESSAGE_FIELD_TEXT, ""))


def plain(text: str) -> Look:
    """A row that is only its text ("No messages yet.")."""
    return Look(AI, body=text)


def words(look: Optional[Look]) -> Tuple[str, ...]:
    """Every piece it shows, for the tests that hold it to the row's text."""
    if look is None:
        return ()
    return tuple(p for p in (look.title, *(text for text, _tone_ in look.details), look.body) if p)
