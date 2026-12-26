"""Favorites (#312): the chats and the single messages you've marked to come
back to.

Kept in ``favorites.json`` in The Chat Place's own folder, so they last across
restarts and are in Back Up Now. Nothing is written to a provider's files.

A favorite chat is its key, and its provider's own id, which finds it when its
key has changed. A favorite message has a copy of its text as well: Claude Code deletes old transcripts, and a chat can
be deleted here, and the message is then still there to read and copy.

A message is found again by its key in its chat (``locate``): a Claude
record's uuid, a Codex turn and item, a Copilot event. Several messages can
share one key (the text either side of a tool call is one reply's), so its
text, and its place among them, say which.

Nothing here imports wx, so it's tested without a window.
"""
from __future__ import annotations

import json
import time
import uuid
from dataclasses import asdict, dataclass, fields, replace
from datetime import datetime
from pathlib import Path
from typing import Dict, Iterable, List, Optional, Sequence, Tuple, Union

from . import platform_paths
from .announce import first_spoken_line
from .codeblocks import CodeBlock, find_code_blocks
from .provider_storage import atomic_write_json
from .search import describe_moment
from .sessions import SessionInfo, end_sentence
from .transcript import RELAY, ChatMessage

VERSION = 1
#: Where the list of them is, as a sentence names it.
WHERE = "Tools, Favorite Messages"


@dataclass(frozen=True)
class FavoriteChat:
    """As a favorite message's own chat is kept: see ``FavoriteMessage``."""
    chat_key: str
    provider: str = ""
    native_id: str = ""


@dataclass(frozen=True)
class FavoriteMessage:
    #: Its own, made as it's marked: two favorites are never the same one.
    id: str
    #: The chat: its row's key, and its provider and that provider's own id,
    #: which find it when its key has changed (a chat first seen in a
    #: terminal can be in the desktop app's list later).
    chat_key: str
    provider: str
    native_id: str
    #: The chat's name when last seen here, for when it's gone.
    title: str
    message_key: str
    #: Its place among the chat's messages with the same key.
    part: int = 0
    kind: str = ""
    #: Who said it, as its row does ("Claude", "You, to Codex").
    who: str = ""
    text: str = ""
    #: More that Copy and reading in full have (``ChatMessage.detail``).
    detail: str = ""
    timestamp: str = ""
    added_ms: int = 0
    #: In a chat with topics (#780): the native session of the one it's in, ""
    #: in any other chat. ``native_id`` is the topic that was current then.
    topic: str = ""
    #: Its chat was deleted here. False says nothing: a chat can go without
    #: The Chat Place having done it.
    chat_deleted: bool = False

    @property
    def whole(self) -> str:
        """The message as it was written: what Copy Message copies."""
        return f"{self.text}\n\n{self.detail}" if self.detail else self.text

    @property
    def session_id(self) -> str:
        """The provider's own id of the session it was said in."""
        return self.topic if self.topic and self.provider == "claude" else self.native_id

    @property
    def origin(self) -> Tuple[str, str, str, int, str]:
        """The message it is, whatever the favorite's own id."""
        return self.provider, self.session_id, self.message_key, self.part, self.text

    def code_blocks(self) -> List[CodeBlock]:
        return find_code_blocks(self.text)

    def row(self, title: str = "", now: Optional[datetime] = None, gone: bool = False,
            topic_gone: bool = False) -> str:
        """Its line in the list: how it starts, its chat, who said it and when.
        ``title``: the chat's name now; ``gone``: it can't be gone to;
        ``topic_gone``: nor can it, as only its topic (#780) was deleted."""
        start = first_spoken_line(self.text, 120) or "(empty)"
        when = describe_moment(self.timestamp, now)
        parts = [title or self.title or "Untitled session", self.who, when,
                 "chat gone" if gone else "topic deleted" if topic_gone else ""]
        return f"{end_sentence(start)} {', '.join(p for p in parts if p)}"


def message_favorite(info: SessionInfo, messages: Sequence[ChatMessage],
                     message: ChatMessage) -> FavoriteMessage:
    """``message``, one of ``messages`` in the chat ``info``, as a favorite."""
    sharing = [m for m in messages if m.key == message.key]
    part = next((i for i, m in enumerate(sharing) if m is message), 0)
    provider, native_id = info.identity
    return FavoriteMessage(
        id=uuid.uuid4().hex, chat_key=info.key, provider=provider, native_id=native_id,
        title=info.title, message_key=message.key, part=part, kind=message.kind,
        who=message.label, text=message.text, detail=message.detail,
        timestamp=message.timestamp, added_ms=int(time.time() * 1000), topic=message.topic)


def _by_key(messages: Sequence[ChatMessage]) -> Dict[str, List[int]]:
    places: Dict[str, List[int]] = {}
    for index, message in enumerate(messages):
        places.setdefault(message.key, []).append(index)
    return places


def locate(messages: Sequence[ChatMessage], favorite: FavoriteMessage,
           places: Optional[Dict[str, List[int]]] = None) -> int:
    """Where ``favorite`` is in its chat's ``messages``, or -1. ``places``:
    ``_by_key(messages)``, when several are looked for at once."""
    places = _by_key(messages) if places is None else places
    sharing = places.get(favorite.message_key, []) if favorite.message_key else []
    if len(sharing) == 1 and favorite.part == 0:
        # Its words may have changed since, but not if they're elsewhere: then
        # the key has been given to another message.
        if messages[sharing[0]].text.startswith(favorite.text):
            return sharing[0]
        moved = _by_words(messages, favorite)
        return moved if moved >= 0 else sharing[0]
    if sharing:
        # Its own words, or those it has grown from (marked while the reply
        # was still being written). Of several alike, the one in its place.
        for same in ([i for i in sharing if messages[i].text == favorite.text],
                     [i for i in sharing if favorite.text
                      and messages[i].text.startswith(favorite.text)]):
            if same:
                own = sharing[favorite.part] if favorite.part < len(sharing) else None
                return own if own in same else same[0]
        return -1
    # A message with no key, or a provider that has numbered its messages again.
    return _by_words(messages, favorite)


def _by_words(messages: Sequence[ChatMessage], favorite: FavoriteMessage) -> int:
    """The only message that says the same, at the same time, or -1."""
    same = [i for i, m in enumerate(messages)
            if m.text == favorite.text and m.kind == favorite.kind
            and m.timestamp == favorite.timestamp]
    return same[0] if len(same) == 1 and favorite.text else -1


def find_all(messages: Sequence[ChatMessage],
             favorites: Iterable[FavoriteMessage]) -> Dict[int, FavoriteMessage]:
    """Each of ``favorites`` that's among ``messages``, by its place there."""
    favorites = list(favorites)
    if not favorites:
        return {}
    places = _by_key(messages)
    found = {}
    for favorite in favorites:
        index = locate(messages, favorite, places)
        if index >= 0:
            found.setdefault(index, favorite)
    return found


class FavoritesStore:
    def __init__(self, path: Optional[Path] = None) -> None:
        self.path = Path(path) if path else platform_paths.app_data_dir() / "favorites.json"
        self._chats: Tuple[FavoriteChat, ...] = ()
        self._messages: Tuple[FavoriteMessage, ...] = ()
        self.load_error = ""
        #: Goes up with every change, so what's worked out from them is kept
        #: until one.
        self.revision = 0
        self.load()

    def load(self) -> None:
        self._chats, self._messages, self.load_error = (), (), ""
        try:
            raw = json.loads(self.path.read_text(encoding="utf-8"))
        except FileNotFoundError:
            return
        except (OSError, ValueError) as exc:
            self.load_error = f"Couldn't read your favorites ({self.path}): {exc}"
            return
        chats = raw.get("chats") if isinstance(raw, dict) else None
        messages = raw.get("messages") if isinstance(raw, dict) else None
        if (not isinstance(chats, list) or not isinstance(messages, list)
                or raw.get("version") != VERSION):
            self.load_error = (f"Your favorites file ({self.path}) isn't in the expected "
                               "format, so The Chat Place won't change it.")
            return
        read = []
        read_chats = [_from_json(FavoriteChat, entry) for entry in chats]
        if None in read_chats:
            self.load_error = (f"A favorite chat in {self.path} can't be read, so The Chat "
                               "Place won't change the file.")
        for entry in messages:
            favorite = _from_json(FavoriteMessage, entry)
            if favorite is None or any(f.id == favorite.id for f in read):
                # Saving would lose the one that can't be read.
                self.load_error = (f"A favorite message in {self.path} can't be read, so The "
                                   "Chat Place won't change the file.")
                continue
            read.append(favorite)
        self._chats = tuple(dict.fromkeys(c for c in read_chats if c is not None))
        self._messages = tuple(read)

    def _change(self, chats: Optional[Iterable[FavoriteChat]] = None,
                messages: Optional[Iterable[FavoriteMessage]] = None) -> None:
        """Save, then keep: a change that can't be saved isn't made, and is an
        OSError whatever the reason (text no file can hold, say)."""
        if self.load_error:
            raise OSError(f"Changes cannot be saved: {self.load_error}")
        chats = self._chats if chats is None else tuple(dict.fromkeys(chats))
        messages = self._messages if messages is None else tuple(messages)
        if chats == self._chats and messages == self._messages:
            return
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            atomic_write_json(self.path, {"version": VERSION, "chats": [asdict(c) for c in chats],
                                          "messages": [asdict(m) for m in messages]})
        except ValueError as exc:
            raise OSError(str(exc)) from exc
        self._chats, self._messages = chats, messages
        self.revision += 1

    # -- chats ---------------------------------------------------------------

    def chats(self) -> List[FavoriteChat]:
        return list(self._chats)

    def has_chat(self, info: SessionInfo) -> bool:
        return any(is_in(c, info) for c in self._chats)

    def set_chat(self, info: SessionInfo, on: bool) -> None:
        others = [c for c in self._chats if not is_in(c, info)]
        self._change(chats=[*others, FavoriteChat(info.key, *info.identity)] if on else others)

    # -- messages ------------------------------------------------------------

    def messages(self) -> List[FavoriteMessage]:
        """Every favorite message, the one marked last first."""
        return sorted(reversed(self._messages), key=lambda m: -m.added_ms)

    def in_chat(self, info: SessionInfo) -> List[FavoriteMessage]:
        """The favorite messages of the chat ``info``."""
        return [m for m in self._messages if is_in(m, info)]

    def add(self, favorite: FavoriteMessage) -> None:
        self._change(messages=self._messages + (favorite,))

    def remove(self, favorite_id: str) -> None:
        self._change(messages=[m for m in self._messages if m.id != favorite_id])

    # -- keeping up with the chats -------------------------------------------

    def rename_id(self, old_key: str, new_key: str, old_id: str, new_id: str) -> None:
        """Claude gave a new chat, or a chat's new topic (#780), another id
        than it was asked for. With topics its key is the same, and only what
        was in this one has the new id."""
        def renamed(favorite, **more):
            return replace(favorite, chat_key=new_key, native_id=(
                new_id if favorite.native_id == old_id else favorite.native_id), **more)
        self._change(
            chats=[renamed(c) if c.chat_key == old_key else c for c in self._chats],
            messages=[renamed(m, topic=new_id if m.topic == old_id else m.topic)
                      if m.chat_key == old_key else m for m in self._messages])

    def chat_deleted(self, info: SessionInfo) -> None:
        """The chat ``info`` was deleted: it's no favorite any more, and its
        favorite messages stay, under the name it had."""
        self._change(
            chats=[c for c in self._chats if not is_in(c, info)],
            messages=[replace(m, chat_deleted=True, title=info.title or m.title)
                      if is_in(m, info) else m for m in self._messages])

    def conversation_deleted(self, info: SessionInfo, members: Sequence[Tuple[str, str]]) -> None:
        """The agent conversation ``info`` was deleted, and its ``members``'
        chats (each (provider, native id), in its order) weren't: what was
        marked in it is a favorite of the chat it was said in."""
        already = {m.origin for m in self._messages}
        kept = []
        for favorite in self._messages:
            theirs = as_in_member(favorite, members) if is_in(favorite, info) else None
            if theirs is None:
                kept.append(favorite)
            elif theirs.origin not in already:
                already.add(theirs.origin)
                kept.append(theirs)
        self._change(messages=kept)

    def keep_up(self, info: SessionInfo, messages: Sequence[ChatMessage]) -> None:
        """Bring the saved copies up to date with the chat as it reads now: its
        name, and the rest of a reply marked while it was being written. A
        copy only grows, so nothing kept is lost to a shorter reading."""
        ours = self.in_chat(info)
        if not ours:
            return
        now = {}
        for index, favorite in find_all(messages, ours).items():
            message = messages[index]
            changed = replace(favorite, chat_key=info.key, title=info.title or favorite.title,
                              chat_deleted=False)
            if message.text != favorite.text and message.text.startswith(favorite.text):
                changed = replace(changed, text=message.text, detail=message.detail)
            now[favorite.id] = changed
        self._change(messages=[now.get(m.id, m) for m in self._messages])

    # -- a backup's ----------------------------------------------------------

    def restore(self, chats: Iterable[FavoriteChat], messages: Iterable[Tuple[FavoriteMessage,
                                                                     FavoriteMessage]]) -> int:
        """Add a restored backup's favorites: chats by the keys they have here,
        and each message as (as it was in the backup, as it is here). A message
        that's a favorite here already, in either form, isn't added again.
        How many messages were."""
        kept = list(self._messages)
        origins = {m.origin for m in kept}
        ids = {m.id for m in kept}
        added = 0
        for was, now in messages:
            if was.origin in origins or now.origin in origins:
                continue
            origins |= {was.origin, now.origin}
            kept.append(now if now.id not in ids else replace(now, id=uuid.uuid4().hex))
            ids.add(kept[-1].id)
            added += 1
        self._change(chats=[*self._chats, *chats], messages=kept)
        return added


def as_in_member(favorite: FavoriteMessage, members: Sequence[Tuple[str, str]]
                 ) -> Optional[FavoriteMessage]:
    """``favorite``, marked in an agent conversation of ``members``, as it is
    in the chat of the member who said it: the conversation puts which one
    that is before the message's own key (``agents.combine``). None for the
    conversation's own lines, which no member's chat has as they are."""
    number, colon, key = favorite.message_key.partition(":")
    if (not colon or not number.isdecimal() or int(number) >= len(members)
            or favorite.kind == RELAY):
        return None
    provider, native_id = members[int(number)]
    return replace(favorite, provider=provider, native_id=native_id, message_key=key,
                   chat_key=f"{provider}:{native_id}")


def is_in(favorite: Union[FavoriteMessage, FavoriteChat], info: SessionInfo) -> bool:
    """Whether ``favorite`` is a message of the chat ``info``, or is it. A restored
    chat goes only by its key: its own id is another computer's, which two
    restored chats can share (#436). A chat with topics (#780) is any of its
    topics' sessions."""
    if favorite.chat_key == info.key:
        return True
    provider, native_id = info.identity
    if info.provider == "imported" or favorite.provider != provider:
        return False
    theirs = favorite.session_id if isinstance(favorite, FavoriteMessage) else favorite.native_id
    return bool(theirs) and (theirs == native_id or any(t.native_id == theirs for t in info.topics))


def _from_json(kind, entry):
    """A ``kind`` (FavoriteMessage or FavoriteChat) as it was saved, or None."""
    if not isinstance(entry, dict):
        return None
    known = {f.name: f.type for f in fields(kind)}
    kinds = {"str": str, "int": int, "bool": bool}
    values = {k: v for k, v in entry.items() if k in known}
    if any(type(v) is not kinds[known[k]] for k, v in values.items()):
        return None
    try:
        favorite = kind(**values)
    except TypeError:
        return None
    if not favorite.chat_key or kind is FavoriteMessage and (not favorite.id or favorite.part < 0):
        return None
    return favorite


def from_backup(store: FavoritesStore, sessions, added: Dict[str, str], failed: Iterable[str],
                conversations: Dict[str, Sequence[Tuple[str, str]]]
                ) -> Tuple[List[FavoriteChat], List[Tuple[FavoriteMessage, FavoriteMessage]]]:
    """What ``FavoritesStore.restore`` is given for a backup's favorites,
    ``store``. ``sessions``: every chat the backup has (``source_key``,
    ``provider``, ``native_id``). ``added``: those restored for the first
    time, by their key in the backup, and their key here. ``failed``: those
    that couldn't be. ``conversations``: the backup's agent conversations'
    members, by the conversation's key; only the members' chats are restored.

    A message whose chat is in the backup but wasn't chosen, or was here
    already, is left there. One whose chat was gone, or couldn't be restored,
    comes back: its copy is all there is."""
    by_key = {s.source_key: s for s in sessions if s.source_key}
    by_id = {(s.provider, s.native_id): s for s in sessions if s.native_id}
    failed = set(failed)

    def chat_of(favorite):
        return by_key.get(favorite.chat_key) or by_id.get((favorite.provider, favorite.native_id))

    def chat_with(message):
        # By its session first: each topic (#780) is restored as a chat of its
        # own, and the key they share is the current one's, which doesn't have
        # what was said in another.
        found = by_id.get((message.provider, message.session_id))
        return found if found is not None or message.session_id != message.native_id \
            else chat_of(message)

    chats = [FavoriteChat(added[chat.source_key], "imported") for chat in map(chat_of, store.chats())
             if chat is not None and chat.source_key in added]
    messages = []
    for favorite in store.messages():
        there = favorite
        if favorite.chat_key in conversations:
            there = as_in_member(favorite, conversations[favorite.chat_key]) or favorite
        chat = chat_with(there)
        if chat is None or chat.source_key in failed:
            messages.append((favorite, favorite))
        elif chat.source_key in added:
            messages.append((favorite, replace(there, chat_key=added[chat.source_key],
                                               provider="imported", chat_deleted=False)))
    return chats, messages


def kept_note(count: int) -> str:
    """The end of the question before a chat with favorite messages is
    deleted; "" with none."""
    if not count:
        return ""
    what = "Its favorite message stays" if count == 1 else f"Its {count} favorite messages stay"
    return f" {what} in {WHERE}."
