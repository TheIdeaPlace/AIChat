"""The live-updating scenarios the prototype runs on every backing, as plain
data, so the app, the CI event tests and the native reference all do the
same thing (dev-notes/list-control.md, "Scenarios").

Rows look like The Chat Place's session list: a title, the AI, the folder
and the status.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import List

from listcontrol import Row

CHATS = [
    ("release", "Release notes for 2.3", "WeatherApp", "needs you"),
    ("flaky", "Flaky upload test", "PhotoSync", "idle"),
    ("radar", "Fix the radar loop", "WeatherApp", "working"),
    ("prompt", "Why does my prompt take two seconds to appear?", "dotfiles", "idle"),
    ("budget", "Budget check", "Claude API credits", "idle"),
    ("shopping", "Shopping list", "shopping", "idle"),
    ("review", "Code review of the sync change", "PhotoSync", "needs you"),
    ("plan", "Plan the 3.0 release", "WeatherApp", "idle"),
]

NEW_CHATS = [
    ("garden", "Garden planner", "home", "working"),
    ("tax", "Tax questions for this year", "home", "idle"),
]

#: The row each scenario starts the user on (they arrow there first).
START_ROW = 2

#: A reply, piece by piece, for the growing row.
PIECES = ["Counting now. One", "Counting now. One, two", "Counting now. One, two, three",
          "Counting now. One, two, three, four", "Counting now. One, two, three, four, five."]


@dataclass
class Chat:
    key: str
    title: str
    folder: str
    status: str
    last: str = ""
    ai: str = "Claude"

    def row(self) -> Row:
        parts = [self.title, self.ai, self.folder, self.status]
        if self.last:
            parts.append(self.last)
        return Row(self.key, ", ".join(parts))


def chats() -> List[Chat]:
    return [Chat(*c) for c in CHATS]


def new_chats() -> List[Chat]:
    return [Chat(*c) for c in NEW_CHATS]


def below_chats() -> List[Chat]:
    return [Chat("notes", "Meeting notes", "home", "idle")]


def rows(chat_list: List[Chat]) -> List[Row]:
    return [c.row() for c in chat_list]


#: What each scenario key does, for the app's menu, the testing guide and the
#: VM steps. (key, menu label, what should be heard).
SCENARIOS = [
    ("Ctrl+1", "&Load the list again (busy, then rows)",
     "The busy text, then the last row, once."),
    ("Ctrl+2", "&Two rows added above yours",
     "Nothing, or your own row once at its new place; never a neighbour."),
    ("Ctrl+3", "One row a&bove yours goes",
     "Nothing, or your own row once; say-line reads your row."),
    ("Ctrl+4", "Your row's &status changes (quietly)",
     "Nothing by itself; say-line reads the new status."),
    ("Ctrl+5", "Your row &grows, piece by piece (quietly)",
     "Nothing by itself; say-line after it ends reads the whole reply."),
    ("Ctrl+6", "Your row changes, &announced",
     "Your row, once, with its new text."),
    ("Ctrl+7", "&Filter: only WeatherApp chats, or all again",
     "Your row once if it stays, or the row you land on once."),
    ("Ctrl+8", "&Re-sort (by title, or back)",
     "Your row, once, at its new place."),
    ("Ctrl+9", "The list's &description changes",
     "Nothing by itself; the list's description on request."),
    ("Ctrl+0", "Rows below yours come and go",
     "Nothing."),
    ("Ctrl+D", "A &dialog over the list, rows rewritten while it's up",
     "On closing it: your row, once, with its new text."),
    ("Ctrl+M", "A &menu open while your row goes",
     "Nothing while the menu is open; on closing it, the row you land on, once."),
]
