"""Text typed in a box, as the app reads it (#841), and that every box you
type in reads that way. No wx: these run anywhere."""
import re
from pathlib import Path

import pytest

from thechatplace.ui_text import typed_text

UI = Path(__file__).resolve().parent.parent / "thechatplace" / "ui"


@pytest.mark.parametrize("raw, read", [
    ("a\vb", "a\nb"),
    ("a\vb\nc", "a\nb\nc"),            # as the VM's TE_RICH2 box gave it
    ("\v\vtwo first\v", "\n\ntwo first\n"),
    ("one line", "one line"),
    ("a\nb", "a\nb"),
    ("", ""),
])
def test_shift_enters_vertical_tab_reads_as_a_line_break(raw, read):
    assert typed_text(raw) == read


@pytest.mark.parametrize("raw", ["a\vb\vc", "\v", "x\v\ny", "tab\there\fform feed"])
def test_one_character_for_one_so_positions_hold(raw):
    read = typed_text(raw)
    assert len(read) == len(raw) and "\v" not in read


def test_only_the_vertical_tab_changes():
    # Other control characters, tabs and Unicode line separators are the
    # text's own: only Shift+Enter's character is the box's doing.
    raw = "a\tb\fc d\x1fe"
    assert typed_text(raw) == raw


def test_nothing_read_is_left_as_none():
    assert typed_text(None) is None


def _calls(source: str):
    """Each ``wx.TextCtrl(...)`` call in ``source``, whole, however many
    lines it takes."""
    for match in re.finditer(r"wx\.TextCtrl\(", source):
        depth, end = 0, match.end() - 1
        for end in range(match.end() - 1, len(source)):
            depth += {"(": 1, ")": -1}.get(source[end], 0)
            if depth == 0:
                break
        yield source[match.start():end + 1]


def test_every_box_you_type_in_is_a_typing_box():
    """A new editable rich box made as a plain wx.TextCtrl would bring the
    vertical tab back: rich ones you can type in are TypingBoxes.

    It reads the source, so it finds only literal ``wx.TextCtrl(...)`` calls
    and lines setting a style with TE_RICH: not a read-only rich box made
    editable later with ``SetEditable(True)`` (there's none today), nor a
    style built some other way."""
    found = []
    for path in sorted(UI.glob("*.py")):
        if path.name == "typing_box.py":
            continue
        source = path.read_text(encoding="utf-8")
        for call in _calls(source):
            if "TE_RICH" in call and "TE_READONLY" not in call:
                found.append(f"{path.name}: {call}")
        # A style worked out first ("style = ... TE_RICH2 ...", or a constant
        # such as ANSWER_BOX_STYLE) and passed in.
        for line in source.splitlines():
            if (re.search(r"style\s*=.*TE_RICH", line, re.IGNORECASE)
                    and "TE_READONLY" not in line
                    and not line.lstrip().startswith("#")):
                found.append(f"{path.name}: {line.strip()}")
    assert found == []


def test_the_boxes_are_typing_boxes():
    dialogs = (UI / "dialogs.py").read_text(encoding="utf-8")
    for made in ("self.message = TypingBox(self, value=message)",  # New Session
                 "control = TypingBox(self) if multiline",           # Report a Bug
                 "self.text = TypingBox(self, value=text)",          # prompt, Express, relay
                 "self.message = TypingBox(body)",                   # agent conversation
                 "self.instructions = TypingBox(self",               # Chat Options
                 "self.question = TypingBox(self)"):                 # Ask Aside
        assert made in dialogs, made
    assert dialogs.count("self.text = TypingBox(self, value=text)") == 3
    main = (UI / "main_frame.py").read_text(encoding="utf-8")
    assert "self.reply_text = TypingBox(self.own_reply)" in main
