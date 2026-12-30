"""The list control's model: rows by key, and the plan that takes a list from
what it shows to what it should show (dev-notes/list-control.md, #876).

Nothing here touches wx, so all of it is tested without a window
(tests/test_list_model.py). The window side is ``ui.list_control``.

A list is a sequence of ``Row``s. A row's identity is its ``key``, never its
index: the row you're on is the key you're on, wherever it goes. ``plan``
compares the rows shown with the rows wanted and says, in the fewest steps a
backing can take, what changes: which rows go, which come, whose text changed,
whether the survivors changed order, and where the focus lands.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Dict, Hashable, List, Optional, Sequence, Tuple

if TYPE_CHECKING:
    from .row_look import Look


@dataclass(frozen=True)
class Row:
    """One row.

    - ``key``: who it is. Unique within a list.
    - ``text``: what it says, on screen and as its accessible name. One text:
      a row whose name says something its text doesn't is read two ways
      (#799), so the two are never set apart.
    - ``cells``: the same words split into the list's columns, for a backing
      that shows columns. Empty for a one-column list; ``text`` is always the
      whole row, joined as the columns are chosen (#845).
    - ``description``: something more about the row that isn't its name,
      such as "sent, not in the chat yet". Read after the name, on request.
    - ``checked``: None for a row with no check box; True or False for one
      that has (Filter Sessions, #548).
    - ``inert``: a row that stands for no item, such as Connected Tools'
      line saying there are none (#746). The empty and busy texts aren't rows
      (``ListState``); an inert row is for a list that must show one as a row.
      Enter and commands skip it.
    - ``look``: the same words laid out for the eye (``row_look.Look``), for a
      list that draws its rows. Never read, and no change to it alone is one.
    """
    key: Hashable
    text: str
    cells: Tuple[str, ...] = ()
    description: str = ""
    checked: Optional[bool] = None
    inert: bool = False
    look: Optional[Look] = field(default=None, compare=False)


@dataclass(frozen=True)
class ListState:
    """What the list says about itself, apart from its rows.

    - ``label``: its name. Its visible label's words, and never anything that
      changes while you're in it (#372: JAWS showed a changed name on a
      braille display in place of the row).
    - ``description``: a hint or the state of what the list shows ("working",
      "3 of 369, 357 archived or hidden not shown"), read after the name and
      role, and on request (P2's recommendation, 0.6.7 bld04).
    - ``empty_text``: what's read while there are no rows (#648).
    - ``busy_text``: while set, the rows are on their way: read in place of
      the empty text, and the list says it's busy. Not a row, so nothing can
      take focus on it and be replaced under the screen reader (#858, #861).
    """
    label: str
    description: str = ""
    empty_text: str = "No items"
    busy_text: str = ""


#: Where the focus goes after an update.
KEEP = "keep"      # stay on the key you're on; if it's gone, its neighbour
FIRST = "first"
LAST = "last"


@dataclass(frozen=True)
class Landing:
    """Where the focus should be after an update: ``KEEP``, ``FIRST``,
    ``LAST``, or a key (``Landing.on(key)``)."""
    how: str = KEEP
    key: Hashable = None

    @staticmethod
    def on(key: Hashable) -> "Landing":
        return Landing("key", key)


@dataclass
class Plan:
    """How to go from the rows shown to the rows wanted.

    ``kind`` is the cheapest way a backing can do it:

    - ``"same"``: nothing to do.
    - ``"edit"``: rows go (``removed``, old indexes) and come (``inserted``,
      new indexes), and some keep their place but change (``changed``, new
      indexes). The rows that stay keep their order.
    - ``"reorder"``: the rows that stay change order (a sort). Written in
      place, every row, then the focus moved once.
    - ``"fill"``: there were no rows (or the list was busy) and now there
      are. One focus report, on the row landed on, if the list has focus.

    ``focus`` is the new index the focus should be on (None for no rows),
    and ``focus_key`` its key. ``focus_moved_key``: the focused key isn't the
    one it was (the old one went, or the landing asked for another).
    ``focus_renumbered``: the same key, at a new index, because rows came or
    went above it (#822 P5, #856).
    """
    kind: str
    rows: List[Row]
    removed: List[int] = field(default_factory=list)
    inserted: List[int] = field(default_factory=list)
    changed: List[int] = field(default_factory=list)
    focus: Optional[int] = None
    focus_key: Hashable = None
    focus_moved_key: bool = False
    focus_renumbered: bool = False
    focused_row_changed: bool = False

    @property
    def keys(self) -> List[Hashable]:
        return [row.key for row in self.rows]


def unique_keys(keys: Sequence[Hashable]) -> List[Hashable]:
    """``keys`` made unique where a list's items can repeat one (two tools
    with the same name): a repeat becomes ``(key, n)``, its n-th time, so
    each row still has a steady key of its own."""
    seen: Dict[Hashable, int] = {}
    out = []
    for key in keys:
        n = seen.get(key, 0)
        seen[key] = n + 1
        out.append(key if n == 0 else (key, n))
    return out


def _check_unique(rows: Sequence[Row]) -> None:
    seen = set()
    for row in rows:
        if row.key in seen:
            raise ValueError(f"two rows have the key {row.key!r}")
        seen.add(row.key)


def _neighbour(old_keys: Sequence[Hashable], old_index: int, survivors: Dict[Hashable, int]
               ) -> Optional[Hashable]:
    """The row that takes a gone row's place: the next one that stayed,
    else the one before it (every list's rule, #822)."""
    for key in old_keys[old_index + 1:]:
        if key in survivors:
            return key
    for key in reversed(old_keys[:old_index]):
        if key in survivors:
            return key
    return None


def plan(old: Sequence[Row], new: Sequence[Row], focused_key: Hashable = None,
         landing: Landing = Landing(), was_empty: bool = False) -> Plan:
    """The plan from ``old`` (what the list shows) to ``new``, with the focus
    on ``focused_key`` now. ``was_empty``: the list showed no rows, or was
    busy, so this is its first fill."""
    _check_unique(new)
    new = list(new)
    new_index = {row.key: i for i, row in enumerate(new)}
    old_keys = [row.key for row in old]
    old_index = {key: i for i, key in enumerate(old_keys)}

    # Where the focus goes.
    if not new:
        target = None
    elif landing.how == FIRST:
        target = new[0].key
    elif landing.how == LAST:
        target = new[-1].key
    elif landing.how == "key" and landing.key in new_index:
        target = landing.key
    elif focused_key in new_index:
        target = focused_key
    elif focused_key in old_index:
        target = _neighbour(old_keys, old_index[focused_key], new_index) or new[0].key
    else:
        target = new[0].key
    focus = new_index[target] if target is not None else None
    moved_key = target != focused_key

    if was_empty or not old:
        return Plan("fill" if new else "same", new, inserted=list(range(len(new))),
                    focus=focus, focus_key=target, focus_moved_key=moved_key)

    survivors_old = [k for k in old_keys if k in new_index]
    survivors_new = [row.key for row in new if row.key in old_index]
    removed = [i for i, k in enumerate(old_keys) if k not in new_index]
    inserted = [i for i, row in enumerate(new) if row.key not in old_index]
    old_rows = {row.key: row for row in old}
    changed = [i for i, row in enumerate(new) if row.key in old_rows and old_rows[row.key] != row]
    renumbered = (not moved_key and focused_key in old_index
                  and old_index[focused_key] != focus)
    focused_changed = (not moved_key and focus is not None and focus in changed)

    if survivors_old != survivors_new:
        return Plan("reorder", new, removed=removed, inserted=inserted, changed=changed,
                    focus=focus, focus_key=target, focus_moved_key=moved_key,
                    focus_renumbered=renumbered, focused_row_changed=focused_changed)
    if not removed and not inserted and not changed and not moved_key:
        return Plan("same", new, focus=focus, focus_key=target)
    return Plan("edit", new, removed=removed, inserted=inserted, changed=changed, focus=focus,
                focus_key=target, focus_moved_key=moved_key, focus_renumbered=renumbered,
                focused_row_changed=focused_changed)
