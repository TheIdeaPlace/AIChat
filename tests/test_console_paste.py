"""Console output pasted into a message goes in as a code block (#701).
Synthetic console text only, shaped like what a Windows console copies."""
import pytest

from thechatplace.codeblocks import find_code_blocks
from thechatplace.console_paste import as_code_block, is_console, line_count

PAD = " " * 60

POWERSHELL_ERROR = "\n".join([
    r"PS C:\work\demo> .\tools\build-demo.ps1" + PAD,
    r".\tools\build-demo.ps1 : The term '.\tools\build-demo.ps1' is not recognized." + PAD,
    "At line:1 char:1" + PAD,
    r"+ .\tools\build-demo.ps1" + PAD,
    "+ ~~~~~~~~~~~~~~~~~~~~~~" + PAD,
    "    + CategoryInfo          : ObjectNotFound: (.\\tools\\build-demo.ps1:String) []" + PAD,
    "",
    r"PS C:\work\demo>" + PAD,
])


@pytest.mark.parametrize("text", [
    POWERSHELL_ERROR,
    "C:\\work>dir /b\nnotes.txt\nreport.md",
    "me@box:~/work$ ls\nnotes.txt\nreport.md",
    "me@mac work % ls\nnotes.txt\nreport.md",
    'Traceback (most recent call last):\n  File "demo.py", line 1, in <module>\nNameError: x',
    "\n".join(f"setting_{n} = on" + PAD for n in range(4)),  # padded, with no prompt
])
def test_console_output_is_recognized(text):
    assert is_console(text)


@pytest.mark.parametrize("text", [
    "",
    "PS C:\\work> one line only",
    "Please look at this.\nIt has two lines of ordinary prose.",
    "A list:\n- one\n- two\n- three",
    "```\nPS C:\\work> already fenced\n```",
    "~~~\nC:\\work>dir\n~~~",
    "Two padded lines" + PAD + "\nare not enough" + PAD + "\nfor a console",
    "> quoted\n> text",
    # Prose that only looks like a prompt at the start of a line:
    "kelly@example.com said prices rose 5% this year.\nCan you check?",
    "kelly@example.com: the total was $ 40.\nCan you check?",
    "C:\\Users\\me\\old.txt -> D:\\new.txt\nplease move these",
    "PS the build takes > 5 minutes\nthanks",
])
def test_ordinary_text_is_left_alone(text):
    assert not is_console(text)


@pytest.mark.parametrize("text", [
    "PS /home/me> ls\nnotes.txt",
    "PS HKLM:\\> dir\nSoftware",
    "C:\\Program Files\\Demo>dir /b\nreadme.txt",
    "me@box:~/my-work$ ls\nnotes.txt",
])
def test_other_real_prompts_are_still_recognized(text):
    assert is_console(text)


class _Box:
    """A text box as wx's rich box reads: Shift+Enter is a vertical tab."""

    def __init__(self, text, start, end=None):
        self.text, self.selection, self.edits = text, (start, start if end is None else end), []

    def GetSelection(self):
        return self.selection

    def GetRange(self, start, end):
        return self.text[start:end]

    def GetLastPosition(self):
        return len(self.text)

    def Replace(self, start, end, value):
        # As wx's box does: the caret ends after what went in, counted as the
        # box counts (Windows' rich box and a Mac's count UTF-16 units).
        self.edits.append("Replace")
        self.text = self.text[:start] + value + self.text[end:]
        at = start + len(value.encode("utf-16-le")) // 2
        self.selection = (at, at)

    def GetInsertionPoint(self):
        return self.selection[0]

    def Remove(self, start, end):
        self.edits.append("Remove")
        self.text = self.text[:start] + self.text[end:]

    def SetInsertionPoint(self, at):
        self.selection = (at, at)

    def WriteText(self, value):
        self.edits.append("WriteText")
        at = self.selection[0]
        self.text = self.text[:at] + value + self.text[at:]


def _paste(monkeypatch, box, pasted):
    pytest.importorskip("wx")
    from thechatplace.ui import paste
    monkeypatch.setattr(paste, "clipboard_text", lambda: pasted)
    heard = []
    assert paste.paste_console_as_code(box, heard.append)
    return heard


def test_after_shift_enter_no_blank_line_comes_before_the_block(monkeypatch):
    """Shift+Enter leaves a vertical tab, which is a line break as you read it."""
    box = _Box("It said:\v", 9)
    _paste(monkeypatch, box, "C:\\work>dir /b\nnotes.txt")
    assert box.text == "It said:\v```console\nC:\\work>dir /b\nnotes.txt\n```\n"


def test_pasting_over_a_selection_is_one_edit(monkeypatch):
    """One edit, as a native paste is, so one Ctrl+Z undoes it."""
    box = _Box("Before. REPLACE ME", 8, 18)
    _paste(monkeypatch, box, "C:\\work>dir /b\nnotes.txt")
    assert box.edits == ["Replace"]
    assert box.text == "Before. \n```console\nC:\\work>dir /b\nnotes.txt\n```\n"


def test_the_block_is_trimmed_fenced_and_found_as_code():
    block = as_code_block("\n\n" + POWERSHELL_ERROR + "\n\n")
    lines = block.split("\n")
    assert lines[0] == "```console" and lines[-1] == "```"
    assert all(line == line.rstrip() for line in lines)  # the padding's gone
    assert lines[1].startswith("PS C:\\work\\demo>")
    assert line_count(block) == 8
    found = find_code_blocks("Here's the error:\n" + block + "\nWhat went wrong?")
    assert len(found) == 1 and found[0].language == "console" and found[0].lines == 8
    assert found[0].describe() == "Code block, Console, 8 lines"


def test_backticks_inside_never_close_the_block_early():
    block = as_code_block("PS C:\\work> echo ````\n````\nPS C:\\work>")
    assert block.startswith("`````console\n") and block.endswith("\n`````")
    assert len(find_code_blocks(block)) == 1


def test_a_modern_python_traceback_is_console_output():
    """Python 3.11 and later underline the failing code with ~ and ^, which
    isn't a code fence."""
    text = ('Traceback (most recent call last):\n  File "x.py", line 3, in <module>\n'
            '    foo()["a"]\n    ~~~~~^^^^^\nKeyError: \'a\'')
    assert is_console(text)


@pytest.mark.parametrize("text", [
    "Hi all, see you Friday.\nPS Note: tickets are > $20 now",
    "Notes for today\nC:\\Users holds it all (size>2GB)",
])
def test_more_prose_is_left_alone(text):
    assert not is_console(text)


def test_what_you_type_after_a_paste_goes_after_the_block(monkeypatch):
    """A line break already follows the caret: the caret still ends below
    the closing fence, never on it, so typing doesn't spoil the fence."""
    box = _Box("abc\ndef", 3)
    _paste(monkeypatch, box, "C:\\work>dir /b\nnotes.txt")
    assert box.text == "abc\n```console\nC:\\work>dir /b\nnotes.txt\n```\ndef"
    assert box.selection[0] == box.text.index("```\ndef") + 4


def test_pasting_inside_a_code_block_you_typed_pastes_as_it_is(monkeypatch):
    """A fence inside an open block would close it early: the box pastes the
    text itself instead."""
    pytest.importorskip("wx")
    from thechatplace.ui import paste
    monkeypatch.setattr(paste, "clipboard_text", lambda: "C:\\work>dir /b\nnotes.txt")
    box = _Box("```\nmy code\n\n```", 13)
    assert not paste.paste_console_as_code(box, lambda _said: None)
    assert box.edits == []


def test_the_caret_ends_below_the_block_with_emoji_in_it(monkeypatch):
    """Positions are the box's own (an emoji is two there), not Python's."""
    box = _Box("abc\ndef", 3)
    _paste(monkeypatch, box, "PS C:\\work> npm run build\n\U0001F4E6 done\n\U0001F680 shipped")
    after_fence = box.text.index("```\ndef") + 4
    emoji = 2  # two characters outside the BMP: one place further each in the box
    assert box.selection[0] == after_fence + emoji


@pytest.mark.parametrize("draft, caret_after", [
    ("- step\n    ```python\n    x = 1\n", "x = 1\n"),   # a block in a list item
    ("Run this: ```python\nx = 1\n", "x = 1\n"),        # a fence after text
])
def test_pasting_inside_any_block_the_app_reads_as_open_pastes_as_it_is(monkeypatch, draft, caret_after):
    pytest.importorskip("wx")
    from thechatplace.ui import paste
    monkeypatch.setattr(paste, "clipboard_text", lambda: "C:\\work>dir /b\nnotes.txt")
    box = _Box(draft, draft.index(caret_after) + len(caret_after))
    assert not paste.paste_console_as_code(box, lambda _said: None)
    assert box.edits == []


@pytest.mark.parametrize("text", [
    "C:\\old\\a.txt => D:\\new\\a.txt\nplease move it",
    "PS ~ is home, PS / is root> right?\nok",
])
def test_arrows_and_ps_notes_are_left_alone(text):
    assert not is_console(text)
