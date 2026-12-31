"""View, Filter Sessions (#548): which chats the session list shows.

The filter replaced View, Show Sessions, a menu of 17 views of which only one
could be chosen, whose "All Sessions" left archived and hidden chats out
without saying so (#542). Now each category (which AI, what type of session,
its status, its group, whether it's a favorite, and whether it's archived or hidden) is a list of
items you tick. A chat is shown when it matches at least one ticked item in
every category: "Claude or Codex, needing you" can be asked, "Claude needing
you and Codex idle" can't, by design.

Built to grow, so a new provider, session type or group works without anyone
coming back here:

- The items come from what the app knows and what the chats say, not from a
  list written out once. A provider this module has never heard of appears
  under AI as soon as one of its chats is listed, named from its id.
- A filter remembers what you *cleared*, never what you ticked, so an item
  that appears later starts ticked: "every AI but Copilot", saved today, still
  lists tomorrow's new provider. Show is the one category whose default
  leaves items out (Archived and Hidden).
- A category with nothing cleared doesn't narrow the list at all, so a chat
  that fits none of its items (a status that's unavailable, a type with no
  name yet) is still listed by default.
- ``CATEGORIES`` is itself a list: a new category (Model, Folder) is one more
  entry, and the dialog, the session list's description, what's said and the saved filter
  all follow it.

Nothing here imports wx, so all of it is tested directly
(``tests/test_session_filter.py``).
"""

from dataclasses import dataclass, field
from typing import Callable, Dict, FrozenSet, Iterable, List, Mapping, Optional, Sequence, Tuple

from .sessions import (IDLE, KEPT, NEEDS_YOU, STATUS_UNAVAILABLE,
                       WORKING, SessionInfo)

AI = "ai"
TYPE = "type"
STATUS = "status"
#: Things a chat has or hasn't, on top of its type and status: each its own
#: list of two, so it combines like any other (#548 review). Favorites: #312.
NEW_REPLY = "new_reply"
REMOTE = "remote"
FAVORITE = "favorite"
GROUP = "group"
SHOW = "show"

#: The AIs listed even before any of their chats are: the ones The Chat
#: Place starts chats with. Any other provider id is listed once a chat has it.
KNOWN_AIS = (("claude", "Claude"), ("codex", "Codex"), ("copilot", "GitHub Copilot"))
#: Names for AIs listed once a chat has them, said as their apps say them
#: ("Muse Code", not "Muse", #701).
AI_NAMES = {"muse": "Muse Code"}
#: Provider ids that aren't an AI of their own: an agent conversation's and an
#: imported chat's AIs are their ``member_providers``.
_NOT_AN_AI = frozenset({"agents", "imported"})
#: Provider ids that are another's AI: an API-credits Codex chat is Codex.
_SAME_AI = {"codex-api": "codex"}

#: Session types listed even before any chat has them: where a chat started.
KNOWN_TYPES = (("desktop", "Desktop app"), ("cowork", "Cowork"), ("own", "Chat Place"),
               ("terminal", "Terminal"))
#: Names for the other sources a provider can advertise; one not here is
#: named from its id ("command_line" is "Command line").
_OTHER_TYPES = {"agents": "Agent conversation", "imported": "Imported",
                "editor": "Editor", "command_line": "Command line",
                "app_server": "Other app", KEPT: "Kept chat"}

STATUSES = (("needs_you", "Needs you"), ("working", "Working"), ("idle", "Idle"))

#: (id, name in the dialog, as it's said) for New reply and Remote Control.
NEW_REPLIES = (("with", "With a new reply", "with a new reply"),
               ("without", "Without a new reply", "without a new reply"))
REMOTES = (("on", "On Remote Control", "on Remote Control"),
           ("off", "Not on Remote Control", "not on Remote Control"))
FAVORITES = (("yes", "Favorites", "favorites"),
             ("no", "Not favorites", "chats that aren't favorites"))

UNGROUPED = "ungrouped"
#: A group's item id is this and its name in lower case, so a group can be
#: called "Ungrouped" and the two still differ.
GROUP_PREFIX = "group:"

CURRENT = "current"
ARCHIVED = "archived"
HIDDEN = "hidden"
SHOWS = ((CURRENT, "Current chats (not archived or hidden)"), (ARCHIVED, "Archived"),
         (HIDDEN, "Hidden"))


@dataclass(frozen=True)
class Item:
    """One tickable item: its id (what a saved filter holds), its name in
    the dialog, and how it's said in a sentence ("needs you", "group Work").
    ``bare`` is how it's said after "every group except" ("Work"), when
    that differs."""
    id: str
    name: str
    spoken: str
    bare: str = ""


@dataclass
class Context:
    """What the items are built from: every chat the app has (each told
    whether it's hidden, whether it's a favorite and its groups, as the window does before filtering)
    and every group's name."""
    sessions: Sequence[SessionInfo] = ()
    groups: Sequence[str] = ()


@dataclass(frozen=True)
class Category:
    id: str
    #: The dialog's label for its list, with its access key.
    label: str
    #: The list's name without the key, and the word for one of its items
    #: ("every status except idle").
    name: str
    noun: str
    items: Callable[[Context], List[Item]]
    #: The ids of the items a chat matches; empty when it fits none.
    values: Callable[[SessionInfo], FrozenSet[str]]


def _ai_values(info: SessionInfo) -> FrozenSet[str]:
    ids = {_SAME_AI.get(p, p) for p in (info.provider, *info.member_providers) if p}
    return frozenset(ids - _NOT_AN_AI)


def ai_name(ai_id: str) -> str:
    return (dict(KNOWN_AIS).get(ai_id) or AI_NAMES.get(ai_id)
            or ai_id.replace("_", " ").replace("-", " ").capitalize())


def _seen(context: Context, values, known: Iterable[str]) -> List[str]:
    """Ids the chats have that ``known`` doesn't, in a steady order."""
    known = set(known)
    return sorted({v for info in context.sessions for v in values(info)} - known)


def _ai_items(context: Context) -> List[Item]:
    ids = [i for i, _name in KNOWN_AIS] + _seen(context, _ai_values, dict(KNOWN_AIS))
    return [Item(i, ai_name(i), ai_name(i)) for i in ids]


def _type_values(info: SessionInfo) -> FrozenSet[str]:
    # A kept chat (#438) is still the type it was before its transcript went.
    source = (info.kept_from or KEPT) if info.source == KEPT else info.source
    return frozenset({"cowork" if info.cowork else source} if (info.cowork or source) else ())


def type_name(type_id: str) -> str:
    return (dict(KNOWN_TYPES).get(type_id) or _OTHER_TYPES.get(type_id)
            or type_id.replace("_", " ").replace("-", " ").capitalize())


def _type_spoken(type_id: str) -> str:
    name = type_name(type_id)
    # Proper names keep their capitals; "desktop app" doesn't.
    return name if type_id in ("cowork", "own") else name.lower()


def _type_items(context: Context) -> List[Item]:
    ids = [i for i, _name in KNOWN_TYPES] + _seen(context, _type_values, dict(KNOWN_TYPES))
    return [Item(i, type_name(i), _type_spoken(i)) for i in ids]


def _status_values(info: SessionInfo) -> FrozenSet[str]:
    found = set()
    if info.state == NEEDS_YOU:
        found.add("needs_you")
    elif info.state == WORKING:
        found.add("working")
    elif info.state != STATUS_UNAVAILABLE and (info.provider == "claude" or info.state == IDLE):
        # As the Idle view had it: a Claude chat that isn't busy is idle; any
        # other AI's only when it says so.
        found.add("idle")
    return frozenset(found)


def _status_items(_context: Context) -> List[Item]:
    return [Item(i, name, name.lower()) for i, name in STATUSES]


def _new_reply_values(info: SessionInfo) -> FrozenSet[str]:
    return frozenset({"with" if info.unread else "without"})


def _remote_values(info: SessionInfo) -> FrozenSet[str]:
    return frozenset({"on" if info.remote else "off"})


def _favorite_values(info: SessionInfo) -> FrozenSet[str]:
    return frozenset({"yes" if info.favorite else "no"})


def _pair_items(pairs):
    return lambda _context: [Item(i, name, spoken) for i, name, spoken in pairs]


def group_id(name: str) -> str:
    return GROUP_PREFIX + name.casefold()


def _group_values(info: SessionInfo) -> FrozenSet[str]:
    return frozenset(group_id(g) for g in info.groups) if info.groups else frozenset({UNGROUPED})


def _group_items(context: Context) -> List[Item]:
    items = [Item(UNGROUPED, "Ungrouped", "ungrouped")]
    seen = set()
    for name in context.groups:
        if group_id(name) not in seen:
            seen.add(group_id(name))
            items.append(Item(group_id(name), name, f"group {name}", name))
    return items


def _show_values(info: SessionInfo) -> FrozenSet[str]:
    # Hidden first: a chat both archived and hidden counts as hidden, as the
    # Hidden view had it.
    return frozenset({HIDDEN if info.hidden else ARCHIVED if info.archived else CURRENT})


def _show_items(_context: Context) -> List[Item]:
    return [Item(CURRENT, SHOWS[0][1], "current chats"), Item(ARCHIVED, "Archived", "archived chats"),
            Item(HIDDEN, "Hidden", "hidden chats")]


CATEGORIES: Tuple[Category, ...] = (
    Category(AI, "&AI:", "AI", "AI", _ai_items, _ai_values),
    Category(TYPE, "Session &type:", "Session type", "session type", _type_items, _type_values),
    Category(STATUS, "&Status:", "Status", "status", _status_items, _status_values),
    Category(NEW_REPLY, "New re&ply:", "New reply", "chat", _pair_items(NEW_REPLIES),
             _new_reply_values),
    Category(REMOTE, "Re&mote Control:", "Remote Control", "chat", _pair_items(REMOTES),
             _remote_values),
    Category(FAVORITE, "&Favorites:", "Favorites", "chat", _pair_items(FAVORITES),
             _favorite_values),
    Category(GROUP, "&Group:", "Group", "group", _group_items, _group_values),
    Category(SHOW, "Sho&w:", "Show", "kind of chat", _show_items, _show_values),
)
BY_ID = {c.id: c for c in CATEGORIES}

_DEFAULT_CLEARED = {SHOW: frozenset({ARCHIVED, HIDDEN})}


@dataclass(frozen=True)
class SessionFilter:
    """What's cleared in each category. A category missing from ``cleared``
    has nothing cleared, except Show, which leaves out archived and hidden
    chats unless it's said otherwise."""
    cleared: Mapping[str, FrozenSet[str]] = field(default_factory=dict)

    def cleared_in(self, category: str) -> FrozenSet[str]:
        if category in self.cleared:
            return frozenset(self.cleared[category])
        return _DEFAULT_CLEARED.get(category, frozenset())

    def with_cleared(self, category: str, ids: Iterable[str]) -> "SessionFilter":
        cleared = dict(self.cleared)
        cleared[category] = frozenset(ids)
        return SessionFilter(cleared)

    def __eq__(self, other) -> bool:
        if not isinstance(other, SessionFilter):
            return NotImplemented
        names = {c.id for c in CATEGORIES} | set(self.cleared) | set(other.cleared)
        return all(self.cleared_in(n) == other.cleared_in(n) for n in names)

    def __hash__(self) -> int:
        return hash(tuple(sorted((c.id, tuple(sorted(self.cleared_in(c.id))))
                                 for c in CATEGORIES)))

    @property
    def is_default(self) -> bool:
        return self == DEFAULT

    def to_json(self) -> Dict[str, List[str]]:
        """Every category, so a default that changes later doesn't change a
        saved choice; and any category this release doesn't know, kept for
        the release that does."""
        saved = {c.id: sorted(self.cleared_in(c.id)) for c in CATEGORIES}
        for key, ids in self.cleared.items():
            saved.setdefault(key, sorted(ids))
        return saved

    @classmethod
    def from_json(cls, raw) -> Optional["SessionFilter"]:
        """None for anything that isn't a saved filter."""
        if not isinstance(raw, dict):
            return None
        cleared = {}
        for key, ids in raw.items():
            if isinstance(key, str) and isinstance(ids, list):
                cleared[key] = frozenset(i for i in ids if isinstance(i, str))
        return cls(cleared)


DEFAULT = SessionFilter()
#: Every chat, archived and hidden ones too.
EVERYTHING = SessionFilter({SHOW: frozenset()})


def matches(info: SessionInfo, flt: SessionFilter) -> bool:
    """Whether the list shows ``info``: in every category with something
    cleared, it has an item that isn't."""
    for category in CATEGORIES:
        cleared = flt.cleared_in(category.id)
        if cleared and not (category.values(info) - cleared):
            return False
    return True


def without(flt: SessionFilter, category: str) -> SessionFilter:
    """``flt`` with nothing cleared in ``category`` (Express keeps the chat
    you're on when only its status has taken it out, #737)."""
    return flt.with_cleared(category, ())


def ticked(category: Category, flt: SessionFilter, context: Context) -> List[Item]:
    cleared = flt.cleared_in(category.id)
    return [i for i in category.items(context) if i.id not in cleared]


def _narrowed(category: Category, flt: SessionFilter, items: List[Item]) -> bool:
    return bool(flt.cleared_in(category.id) & {i.id for i in items})


def and_list(words: List[str], joiner: str) -> str:
    if len(words) <= 2:
        return f" {joiner} ".join(words)
    return ", ".join(words[:-1]) + f" {joiner} " + words[-1]


def _show_words(flt: SessionFilter) -> str:
    shown = {CURRENT, ARCHIVED, HIDDEN} - flt.cleared_in(SHOW)
    if shown == {CURRENT}:
        return ""
    if shown == {CURRENT, ARCHIVED, HIDDEN}:
        return "including archived and hidden"
    if shown == {CURRENT, ARCHIVED}:
        return "including archived"
    if shown == {CURRENT, HIDDEN}:
        return "including hidden"
    if not shown:
        return "nothing checked under Show"
    return "only " + and_list([w for w in (ARCHIVED, HIDDEN) if w in shown], "and") + " chats"


def _categories_words(flt: SessionFilter, context: Context) -> List[str]:
    """``describe``'s words for every category but Show."""
    parts = []
    for category in CATEGORIES:
        if category.id == SHOW:
            continue
        items = category.items(context)
        if not _narrowed(category, flt, items):
            continue
        cleared = flt.cleared_in(category.id)
        on = [i.spoken for i in items if i.id not in cleared]
        off = [i.bare or i.spoken for i in items if i.id in cleared]
        if not on:
            parts.append(f"nothing checked under {category.name}")
        elif len(on) <= max(len(off), 2):
            parts.append(and_list(on, "or"))
        else:
            parts.append(f"every {category.noun} except {and_list(off, 'and')}")
    return parts


def describe(flt: SessionFilter, context: Context) -> str:
    """The filter in words, for the session list's description and what's said: "Claude or
    Codex, needs you". "" for a filter that narrows nothing beyond the
    default. A category is named only when something in it is cleared: by
    what's ticked when that's one or two items or no more than what isn't,
    otherwise by what isn't ("every status except idle")."""
    parts = _categories_words(flt, context)
    show = _show_words(flt)
    if show:
        parts.append(show)
    return ", ".join(parts)


def left_out(sessions: Iterable[SessionInfo], flt: SessionFilter) -> str:
    """What Show leaves out, as the session list's description says it: "357 archived or
    hidden not shown", "" when it leaves out none. Only archived and hidden
    chats are counted: they're what looked lost (#542)."""
    cleared = flt.cleared_in(SHOW) & {ARCHIVED, HIDDEN}
    count = sum(1 for info in sessions if _show_values(info) & cleared)
    if not count:
        return ""
    words = and_list([w for w in (ARCHIVED, HIDDEN) if w in cleared], "or")
    return f"{count} {words} not shown"


def summary(flt: SessionFilter, context: Context, shown: int, matching: str = "") -> str:
    """"Claude or Codex, needs you, 5 of 369, 357 archived or hidden not
    shown": the session list's description, and after "Showing" when
    it's said. ``matching`` is Ctrl+F's text, if any. "" when the list shows
    everything it can and leaves nothing out."""
    total = len(context.sessions)
    what = describe(flt, context)
    if matching:
        what = f'{what}, matching "{matching}"' if what else f'matching "{matching}"'
    rest = left_out(context.sessions, flt)
    if not what and not rest and shown == total:
        return ""
    parts = [p for p in (what, f"{shown} of {total}", rest) if p]
    return ", ".join(parts)


def said(flt: SessionFilter, context: Context, shown: int, matching: str = "",
         brief: bool = False) -> str:
    """What's said when a filter is chosen or cleared: "Showing Claude or
    Codex, needs you: 5 of 369 chats, 357 archived or hidden not shown."
    With nothing narrowed but Show, it says what Show lets through ("all
    chats, including archived and hidden", "only archived chats"); with
    nothing narrowed at all, that it's every chat but archived and hidden,
    without saying again that they're left out. ``matching``: Ctrl+F's
    text, if any. ``brief``: F5's form (#908), "Showing needs you: 2 of
    14.", one total and nothing about what's left out, so the counts said
    after it are the only others."""
    parts = _categories_words(flt, context)
    show = _show_words(flt)
    nothing = next((p for p in parts + [show] if p.startswith("nothing checked")), "")
    total = f"{len(context.sessions)} chat{'s' if len(context.sessions) != 1 else ''}"
    if nothing:
        return f"Nothing to show: {nothing}. 0 of {len(context.sessions) if brief else total}."
    rest = left_out(context.sessions, flt)
    if not parts and not show:
        parts, rest = ["all chats except archived and hidden"], ""
    elif not parts and show.startswith("including"):
        parts = ["all chats", show]
    elif show:
        parts.append(show)
    if matching:
        parts.append(f'matching "{matching}"')
    if brief:
        return f"Showing {', '.join(parts)}: {shown} of {len(context.sessions)}."
    return f"Showing {', '.join(parts)}: {shown} of {total}" + (f", {rest}" if rest else "") + "."


def count_line(flt: SessionFilter, context: Context) -> str:
    """The dialog's line under the lists, as the choices change."""
    for category in CATEGORIES:
        if not ticked(category, flt, context) and category.items(context):
            return f"Shows 0 chats: nothing checked under {category.name}."
    shown = sum(1 for info in context.sessions if matches(info, flt))
    return f"Shows {shown} of {len(context.sessions)} chat{'s' if len(context.sessions) != 1 else ''}."


def widen_to_show(flt: SessionFilter, info: SessionInfo,
                  context: Context) -> Tuple[SessionFilter, List[str]]:
    """``flt`` changed only as much as showing ``info`` needs (a chat you
    opened from a link or a notification, or a new one), and what was ticked
    for it, in words ("Codex", "archived chats")."""
    added = []
    for category in CATEGORIES:
        cleared = flt.cleared_in(category.id)
        values = category.values(info)
        if not cleared or values - cleared:
            continue
        names = {i.id: i.spoken for i in category.items(context)}
        if values:
            flt = flt.with_cleared(category.id, cleared - values)
            added += [names.get(v, v) for v in sorted(values)]
        else:
            # It fits no item here, so only a category that narrows nothing shows it.
            flt = flt.with_cleared(category.id, ())
            added.append(f"every {category.noun}")
    return flt, added


def rename_groups(flt: SessionFilter, renamed: Mapping[str, str]) -> SessionFilter:
    """After Manage Groups: a cleared group that was renamed stays cleared."""
    cleared = flt.cleared_in(GROUP)
    ids = {group_id(old): group_id(new) for old, new in renamed.items()}
    moved = {ids.get(i, i) for i in cleared}
    return flt if moved == cleared else flt.with_cleared(GROUP, moved)


def drop_missing_groups(flt: SessionFilter, groups: Sequence[str],
                        before: Optional[Sequence[str]] = None) -> Tuple[SessionFilter, bool]:
    """``flt``, reset to every group if no group that exists is ticked any
    more because the ones that were have gone, and True when it was, which
    the window says once: a deleted group mustn't quietly hide every chat.

    Cleared groups that don't exist stay cleared. They hide nothing, and a
    desktop app group can be missing from one read and back in the next
    (#548 review): dropping it would lose your choice for good.

    ``before`` is the groups there were (Manage Groups knows). Without it (at
    start-up), a filter with nothing ticked under Group is reset, as it can't
    be told from one whose ticked group went while the app was shut."""
    present = {UNGROUPED} | {group_id(g) for g in groups}
    cleared = flt.cleared_in(GROUP)
    if not present <= cleared:
        return flt, False
    if before is not None and not ({UNGROUPED} | {group_id(g) for g in before}) - cleared:
        return flt, False  # nothing was ticked before either: that was your choice
    return flt.with_cleared(GROUP, ()), True


# ------------------------------------------------------- the old views (#32)

#: The views View, Show Sessions had, which a saved setting can still name.
_OLD_STATUS = {"active": {"needs_you", "working"}, "needs": {"needs_you"},
               "working": {"working"}, "idle": {"idle"}}
_OLD_TYPE = {"desktop": {"desktop", "cowork"}, "cowork": {"cowork"}, "own": {"own"},
             "terminal": {"terminal"}}


def _only(category: str, keep: Iterable[str], context: Context) -> SessionFilter:
    keep = set(keep)
    return DEFAULT.with_cleared(
        category, [i.id for i in BY_ID[category].items(context) if i.id not in keep])


def from_old_view(view: str, context: Context) -> SessionFilter:
    """The filter that shows what the old view ``view`` showed. ``context``
    gives the groups, which an Ungrouped or group view clears the rest of.
    Anything unknown is the default, as it was."""
    view = str(view or "")
    if view in _OLD_STATUS:
        return _only(STATUS, _OLD_STATUS[view], context)
    if view in _OLD_TYPE:
        return _only(TYPE, _OLD_TYPE[view], context)
    if view == "new_reply":
        return _only(NEW_REPLY, {"with"}, context)
    if view == "remote":
        return _only(REMOTE, {"on"}, context)
    if view.startswith("provider:"):
        return _only(AI, {view[len("provider:"):]}, context)
    if view == "ungrouped":
        return _only(GROUP, {UNGROUPED}, context)
    if view.startswith("group:") and len(view) > len("group:"):
        return _only(GROUP, {group_id(view[len("group:"):])}, context)
    if view == "archived":
        return DEFAULT.with_cleared(SHOW, {CURRENT, HIDDEN})
    if view == "hidden":
        return DEFAULT.with_cleared(SHOW, {CURRENT, ARCHIVED})
    return DEFAULT
