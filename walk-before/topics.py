"""Topics (#780): one long-lived chat whose earlier questions stay readable but
aren't sent to the AI.

Each topic is a native session of its own. The chat's record
(``own_store.OwnSession``) always names the current one, so everything that
sends, stops, prices or resumes a chat works on the current topic without
knowing there are others. The others are kept beside it in
``OwnSession.topics``, and are only read until you send to one again, which
makes it the current one (``OwnSessionStore.return_to_topic``).

**The current topic is always the last.** The others are in the order they
were last current, as the session list has its chats by their last activity.
So the end of the messages list is always the newest message, and always the
topic a message goes to. A topic keeps its number, wherever it is in the list
and whatever is deleted: it's what you call it by.

An older release keeps the field without reading it (own_store's unknown
fields), so there the chat is its current topic and nothing is lost.

``TopicsReader`` joins them into one history. Nothing here imports wx.
"""
from __future__ import annotations

from dataclasses import dataclass, replace
from datetime import datetime
from typing import Callable, Iterable, List, Optional, Sequence, Tuple

from . import platform_paths
from .transcript import TOPIC, USER, ChatMessage, Transcript

#: The longest name a topic keeps, and the most of a first message used as one.
MAX_TOPIC_TITLE = 80
#: The most of a topic's name in the reply box's own: it's heard every time
#: you arrive there, and its label mustn't widen the window.
MAX_REPLY_NAME = 32
KEY_PREFIX = "topic:"

_MONTHS = ("January", "February", "March", "April", "May", "June", "July", "August",
           "September", "October", "November", "December")


@dataclass(frozen=True)
class Topic:
    """One topic of a chat. ``title`` is the name you gave it, "" for one
    named from its first message."""
    native_id: str
    cwd: str = ""
    title: str = ""
    started_ms: int = 0
    #: What it's called by ("Topic 3"). It never changes. 0 until ``of_record``
    #: gives it one, for a chat saved before topics had numbers.
    number: int = 0


@dataclass(frozen=True)
class Aim:
    """Where the reply box's message goes when that isn't the current topic:
    one you've gone back to, or a new one (``native_id`` ""), which isn't in
    the chat until its first message is sent."""
    number: int
    title: str = ""
    native_id: str = ""

    @property
    def new(self) -> bool:
        return not self.native_id


def suggested_name(number: int) -> str:
    """What New Topic offers as a name. Left as it is, the topic is named from
    its first message, so its row never says "Topic 3: Topic 3"."""
    return f"Topic {number}"


def given_title(text, number: int) -> str:
    """A name as you gave it, "" for the one that was offered."""
    title = clean_title(text)
    return "" if title.casefold() == suggested_name(number).casefold() else title


def clean_title(text) -> str:
    """A topic's name as it's kept: one line, not too long."""
    if not isinstance(text, str):
        return ""
    line = " ".join(text.split())
    return line if len(line) <= MAX_TOPIC_TITLE else line[:MAX_TOPIC_TITLE - 1].rstrip() + "…"


def clean(items) -> List[dict]:
    """``OwnSession.topics`` as read from disk: entries that can't name a
    transcript are dropped, and none is listed twice."""
    kept, seen = [], set()
    for item in items if isinstance(items, list) else []:
        if not isinstance(item, dict):
            continue
        native = item.get("native_id")
        if not isinstance(native, str) or not platform_paths.is_safe_id(native) or native in seen:
            continue
        seen.add(native)
        started, number = item.get("started_ms"), item.get("number")
        kept.append({"native_id": native,
                     "cwd": item["cwd"] if isinstance(item.get("cwd"), str) else "",
                     "title": clean_title(item.get("title")),
                     "started_ms": started if type(started) is int and started > 0 else 0,
                     "number": number if type(number) is int and number > 0 else 0})
    return kept


def every(own) -> Tuple[Topic, ...]:
    """Every topic of a chat, numbered, the current one last: one for a chat
    that has never had another."""
    found = (*(Topic(**item) for item in own.topics),
             Topic(own.cli_session_id, own.cwd, own.topic_title,
                   own.topic_started_ms or own.created_ms, own.topic_number))
    # A number of its own for each: the one it has, else (saved before they
    # were kept, or by a build that didn't keep them) the first that's free.
    taken, kept = set(), []
    for topic in found:
        number = topic.number if topic.number not in taken else 0
        taken.add(number)
        kept.append(replace(topic, number=number))
    numbered, free = [], 1
    for topic in kept:
        if not topic.number:
            while free in taken:
                free += 1
            taken.add(free)
            topic = replace(topic, number=free)
        numbered.append(topic)
    return tuple(numbered)


def of_record(own) -> Tuple[Topic, ...]:
    """A chat's topics as its messages show them (``every``); () for a chat
    with only one, unless you gave that one a name."""
    return every(own) if own.topics or own.topic_title else ()


def next_number(own) -> int:
    """What a new topic in this chat is called by."""
    return max(topic.number for topic in every(own)) + 1


def started_text(started_ms: int, now: Optional[datetime] = None) -> str:
    """"Started November 27.", with the year when it isn't this one."""
    try:
        if started_ms <= 0:
            return ""
        moment = datetime.fromtimestamp(started_ms / 1000)
    except (OSError, OverflowError, ValueError):
        return ""
    year = "" if moment.year == (now or datetime.now()).year else f", {moment.year}"
    return f"Started {_MONTHS[moment.month - 1]} {moment.day}{year}."


def name_of(topic: Topic, messages: Iterable[ChatMessage]) -> str:
    """Your name for it, else the start of your first message in it, else ""."""
    if topic.title:
        return topic.title
    first = next((m for m in messages if m.kind == USER), None)
    return clean_title(first.first_line(MAX_TOPIC_TITLE)) if first is not None else ""


def spoken_name(number: int, name: str, limit: int = 0) -> str:
    """"topic 3: New mail sound", or "topic 3" with no name. ``limit``: the
    most of the name to say."""
    if limit and len(name) > limit:
        cut = name[:limit]
        # At a word, unless that leaves next to nothing of a long one.
        whole = cut.rpartition(" ")[0].rstrip(" ,;:")
        name = (whole if len(whole) > limit // 2 else cut.rstrip()) + "…"
    return f"topic {number}: {name}" if name else f"topic {number}"


def divider(topic: Topic, messages: Iterable[ChatMessage],
            now: Optional[datetime] = None) -> ChatMessage:
    """The row a topic starts with: "Topic 3: New mail sound. Started
    November 27." Its key is the topic's, so a refresh never remakes it."""
    name = name_of(topic, messages)
    if name and not name.endswith((".", "!", "?", "…")):
        name += "."
    text = " ".join(part for part in (name, started_text(topic.started_ms, now)) if part)
    return ChatMessage(TOPIC, text or "New topic.", key=KEY_PREFIX + topic.native_id,
                       speaker=f"Topic {topic.number}", topic=topic.native_id)


def index_at(messages: Sequence[ChatMessage], position: int) -> Optional[int]:
    """Which divider among ``messages`` the message at ``position`` comes
    under: the divider's own position, or None."""
    for index in range(min(position, len(messages) - 1), -1, -1):
        if messages[index].kind == TOPIC:
            return index
    return None


class TopicsReader:
    """A chat's topics as one history.

    ``open_topic(topic)`` gives a reader for one topic, or None while it has
    no history (a new topic before its first message). Everything but the
    messages, files and commands is the current topic's alone: how full the
    context is, its tasks and its subagents are about what the AI sees now.

    The current topic's turns keep their own numbers, so its tasks, subagents
    and file checkpoints still match them. Earlier topics' are numbered
    below zero, which none of those can match.
    """

    def __init__(self, topics: Sequence[Topic], open_topic: Callable[[Topic], object]) -> None:
        self._topics = tuple(topics)
        self._open_topic = open_topic
        self._readers = [None] * len(self._topics)
        self._joined: Optional[Transcript] = None

    @property
    def path(self):
        """The current topic's transcript, None before its first message."""
        return getattr(self._readers[-1], "path", None)

    @property
    def transcript(self) -> Transcript:
        if self._joined is None:
            self._joined = self._join()
        return self._joined

    def part(self, native_id: str) -> Optional[Transcript]:
        """One topic's own transcript: what the AI is sent of the chat when you
        write in it. None before its first message."""
        return next((reader.transcript for topic, reader in zip(self._topics, self._readers)
                     if topic.native_id == native_id and reader is not None), None)

    def refresh(self) -> bool:
        changed = self._joined is None
        for index, topic in enumerate(self._topics):
            if self._readers[index] is None:
                self._readers[index] = self._open_topic(topic)
                changed |= self._readers[index] is not None
            if self._readers[index] is not None:
                changed |= bool(self._readers[index].refresh())
        if changed:
            self._joined = self._join()
        return changed

    def source_of(self, message: ChatMessage) -> Tuple[Transcript, ChatMessage]:
        """The one topic's transcript ``message`` is in, and the message as
        that transcript has it, with its own turn number."""
        for topic, reader in zip(self._topics, self._readers):
            if reader is not None and topic.native_id == message.topic:
                own = next((m for m in reader.transcript.messages
                            if m.key == message.key and m.uuid == message.uuid
                            and m.kind == message.kind), message)
                return reader.transcript, own
        return self.transcript, message

    def _join(self) -> Transcript:
        parts = [reader.transcript if reader is not None else Transcript()
                 for reader in self._readers]
        # What's added to each topic's turns: 0 for the current one, and for
        # each before it enough to end just below the one after.
        shifts, shift = [0] * len(parts), 0
        for index in range(len(parts) - 2, -1, -1):
            shift -= parts[index].turns + 1
            shifts[index] = shift
        messages, edits, commands = [], [], []
        for index, (topic, part) in enumerate(zip(self._topics, parts)):
            messages.append(divider(topic, part.messages))
            messages[-1].turn = shifts[index]
            if shifts[index]:
                messages += [replace(m, turn=m.turn + shifts[index], topic=topic.native_id)
                             for m in part.messages]
                edits += [replace(e, turn=e.turn + shifts[index]) for e in part.edits]
                commands += [replace(c, turn=c.turn + shifts[index]) for c in part.commands]
            else:
                messages += [replace(m, topic=topic.native_id) for m in part.messages]
                edits += part.edits
                commands += part.commands
        return replace(parts[-1], messages=messages, edits=edits, commands=commands,
                       unreadable_lines=sum(part.unreadable_lines for part in parts),
                       first_time=next((p.first_time for p in parts if p.first_time), ""),
                       last_time=next((p.last_time for p in reversed(parts) if p.last_time), ""))
