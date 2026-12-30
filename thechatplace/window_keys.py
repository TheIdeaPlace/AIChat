"""The main window's access keys, in one table (#795).

Every Alt+letter a control in the main window has is listed here: which
control it belongs to, and what kind of thing it does. ``MainFrame`` takes
these letters itself, wherever the focus is in the window (the reply area and
the status bar included), rather than leaving them to Windows' dialog manager
or GTK, which find a label only from some places and act differently on a
check box than its menu command does. The design, the states and the reasons
are in ``dev-notes/main-window-access-keys.md``.

- A **focus** key moves the focus to its control, as the label before it
  says (Alt+L, Alt+M, Alt+Y).
- A **toggle** key changes its setting in place and says the new state, as
  its menu command does; the focus stays (Alt+A, #812).
- A **press** key presses its button and the focus stays where it was; a
  dialog it opens gives the focus back there when it closes.
- When the control isn't there in this state, the key says why in one line
  (``reason``) and the focus stays.

The letters are still each control's own: every label keeps its "&", so it's
underlined and given to screen readers as the control's keyboard shortcut.
``tests/test_window_keys.py`` checks the table against the labels. Nothing
here imports wx. A Mac has no access keys, so none of this runs there.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Optional, Tuple

FOCUS, TOGGLE, PRESS = "focus", "toggle", "press"

#: What's in the messages list: no chat, Express, a chat you can reply to
#: here, or one you can't (the desktop app's, a terminal's, a kept chat).
NO_CHAT, EXPRESS, OWN, READ_ONLY = "none", "express", "own", "read_only"


@dataclass(frozen=True)
class WindowKey:
    letter: str  # lower case, as ``a11y.access_key`` gives it lowered
    #: The ``MainFrame`` attribute of the control it acts on.
    control: str
    kind: str
    #: What it's called when it isn't there ("Open in Claude isn't available").
    name: str
    #: The ``MainFrame`` attribute of the label that carries the letter, for a
    #: control whose own label doesn't (a list or a box); "" for a button or
    #: check box, whose label is its own.
    label: str = ""


KEYS: Tuple[WindowKey, ...] = (
    WindowKey("l", "session_list", FOCUS, "Session list", "sessions_label"),
    WindowKey("m", "chat_list", FOCUS, "Messages", "messages_label"),
    WindowKey("y", "reply_text", FOCUS, "Your message", "reply_label"),
    WindowKey("d", "send_btn", PRESS, "Send"),
    WindowKey("p", "stop_btn", PRESS, "Stop"),
    WindowKey("o", "commands_btn", PRESS, "Commands"),
    # Alt+I is two buttons, never shown together (#575): Attach Files in a
    # chat you can reply to, Open in Claude in a desktop app chat.
    WindowKey("i", "attach_btn", PRESS, "Attach Files"),
    WindowKey("i", "reply_claude_btn", PRESS, "Open in Claude"),
    WindowKey("e", "continue_btn", PRESS, "Continue Here"),
    WindowKey("a", "activity_check", TOGGLE, "Show tool activity"),
    WindowKey("n", "new_btn", PRESS, "New Session"),
    WindowKey("r", "refresh_btn", PRESS, "Refresh"),
)

#: Every letter the window takes.
LETTERS = frozenset(key.letter for key in KEYS)

NO_SESSION_LINE = "No session loaded."
EXPRESS_NO_REPLY_LINE = ("Express has no reply box. Press R on a chat in Express to reply "
                         "to it.")
EXPRESS_NO_CHAT_LINE = ("No chat is open. Press Enter on a chat in Express to open it.")
OPEN_IN_CLAUDE_LINE = "Open in Claude isn't available for this chat."
CONTINUE_HERE_LINE = "Continue Here isn't available for this chat."


def entries(letter: str) -> Tuple[WindowKey, ...]:
    """The table's entries for ``letter`` (two for "i"), or none."""
    letter = letter.lower()
    return tuple(key for key in KEYS if key.letter == letter)


def letter_for(key_code: int, alt: bool, ctrl: bool, shift: bool,
               windows: bool) -> Optional[str]:
    """The window's letter for a key, or None if it isn't one of them. Alt
    and the letter; Alt+Shift too on Windows, which takes it as the same key
    in any dialog, but not on Linux, where GTK doesn't. Never with Ctrl:
    Ctrl+Alt is AltGr on many keyboards, which types a character."""
    if not alt or ctrl or (shift and not windows) or not 32 < key_code < 127:
        return None
    letter = chr(key_code).lower()
    return letter if letter in LETTERS else None


def reason(letter: str, chat: str, no_reply_box: str) -> str:
    """What's said for ``letter`` when its control isn't there: ``chat`` is
    one of NO_CHAT, EXPRESS, OWN or READ_ONLY, and ``no_reply_box`` is the
    line a read-only chat's Alt+Y has said since #794."""
    letter = letter.lower()
    if chat == NO_CHAT:
        return NO_SESSION_LINE
    if chat == EXPRESS:
        return EXPRESS_NO_REPLY_LINE if letter in ("y", "d") else EXPRESS_NO_CHAT_LINE
    if chat == READ_ONLY and letter in ("y", "d", "p", "o"):
        return no_reply_box
    if letter == "i":
        return OPEN_IN_CLAUDE_LINE
    if letter == "e":
        return CONTINUE_HERE_LINE
    names = {key.letter: key.name for key in KEYS}
    return f"{names.get(letter, letter.upper())} isn't available for this chat."
