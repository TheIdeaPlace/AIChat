"""The messages list's columns: which parts of a message's row are read, and
in what order, chosen in View, Message List Columns (#845) as the session list's are
in View, Session List Columns (#134).

A row is one line a screen reader reads whole ("Claude: Done. Cost: 19
cents"), so a column is a part of that line. Who said it can go, when every
reply is from the same AI, and a chat on API credits can read its cost first.

Windowless, so it's tested without wx. The ids are saved in settings.json;
never rename one.
"""
from __future__ import annotations

from datetime import datetime, timezone
from typing import Dict, List, Optional, Sequence

MESSAGE_FIELD_FAVORITE = "favorite"
MESSAGE_FIELD_SPEAKER = "speaker"
MESSAGE_FIELD_TEXT = "message"
MESSAGE_FIELD_COST = "cost"
MESSAGE_FIELD_TIME = "time"

MESSAGE_FIELDS = [
    # First (#312): after a long message, you'd have moved on before hearing
    # it, and F goes to the next favorite in the list.
    (MESSAGE_FIELD_FAVORITE, "Favorite (whether you've marked it)"),
    (MESSAGE_FIELD_SPEAKER, "Who (you, the AI, a tool)"),
    (MESSAGE_FIELD_TEXT, "Message"),
    (MESSAGE_FIELD_COST, "Cost (what a reply on API credits cost)"),
    (MESSAGE_FIELD_TIME, "Time (when it was sent)"),
]
MESSAGE_FIELD_IDS = [field_id for field_id, _name in MESSAGE_FIELDS]
#: What rows read until you choose otherwise: what they always read before,
#: and "Favorite" on the ones that are.
DEFAULT_MESSAGE_FIELDS = [MESSAGE_FIELD_FAVORITE, MESSAGE_FIELD_SPEAKER, MESSAGE_FIELD_TEXT, MESSAGE_FIELD_COST]
#: A row with no message would say only who and when, so it can't be removed.
REQUIRED_MESSAGE_FIELDS = (MESSAGE_FIELD_TEXT,)


def clean_message_fields(raw) -> List[str]:
    """Saved message columns made safe: known ids only, each once, in the
    saved order, with the message always among them (added at the end if a
    hand-edited file left it out). Anything unusable is the default."""
    if not isinstance(raw, list):
        return list(DEFAULT_MESSAGE_FIELDS)
    fields: List[str] = []
    for value in raw:
        if isinstance(value, str) and value in MESSAGE_FIELD_IDS and value not in fields:
            fields.append(value)
    if not fields:
        return list(DEFAULT_MESSAGE_FIELDS)
    for required in REQUIRED_MESSAGE_FIELDS:
        if required not in fields:
            fields.append(required)
    return fields


_MONTHS = ("Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec")


def spoken_time(stamp: str, now: Optional[datetime] = None) -> str:
    """When a message was sent, in local time: "3:42 PM" today, "Dec 2, 3:42
    PM" earlier this year, "Dec 2, 2025, 3:42 PM" before that. A clock time,
    not "5 minutes ago", so a row changes only once, at midnight, when today's
    time gains its day. A stamp without a time zone is read as UTC, as the
    transcripts write theirs. "" when there's no usable time (none, a date
    with no time of day, or the zero time, 1970-01-01T00:00:00Z): a bad stamp
    must never stop the list being written."""
    if not isinstance(stamp, str) or not stamp:
        return ""
    stamp = stamp.strip()
    if len(stamp) < 11 or stamp[10] not in "T ":
        return ""  # a date alone would read as midnight UTC, a time nobody gave
    try:
        moment = datetime.fromisoformat(stamp.replace("Z", "+00:00"))
        if moment.tzinfo is None:
            moment = moment.replace(tzinfo=timezone.utc)
        if not 1970 <= moment.year < 9999 or moment.timestamp() <= 0:
            return ""  # a zero or junk stamp, on every platform alike
        # Windows can't convert times before 1970 or far ahead (OSError).
        moment = moment.astimezone()
        today = (now or datetime.now()).astimezone().date()
    except (ValueError, OverflowError, OSError):
        return ""
    hour = moment.hour % 12 or 12
    clock = f"{hour}:{moment.minute:02d} {'AM' if moment.hour < 12 else 'PM'}"
    if moment.date() == today:
        return clock
    # English month names, as the rest is: strftime's follow the locale.
    day = f"{_MONTHS[moment.month - 1]} {moment.day}"
    if moment.year == today.year:
        return f"{day}, {clock}"
    return f"{day}, {moment.year}, {clock}"


def join_row(parts: Dict[str, str], fields: Sequence[str]) -> str:
    """One row from its parts, in the order of ``fields``: who said it ends
    with a colon when something follows ("Claude: Done."); any other part
    ends with a full stop unless it ends in punctuation already. Parts with
    nothing to say (no cost, no time) are left out. With the default columns
    this is exactly the row as it always was."""
    said = [(field, parts.get(field, "").strip()) for field in fields]
    said = [(field, text) for field, text in said if text]
    out = ""
    for index, (field, text) in enumerate(said):
        if not out:
            out = text
        elif out.endswith(":"):
            out = f"{out} {text}"
        else:
            out = f"{out}{'' if out.endswith(('.', '!', '?', '…')) else '.'} {text}"
        if field == MESSAGE_FIELD_SPEAKER and index < len(said) - 1:
            out += ":"
    return out
