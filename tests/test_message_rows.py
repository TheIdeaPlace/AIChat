"""How a list box draws the longest row a message can have (#799), from pictures
of it. These tests show windows: run them in the VM or CI only."""
import sys
from pathlib import Path

import pytest

wx = pytest.importorskip("wx")

from fake_env import pump  # noqa: E402
from thechatplace.ui.message_rows import ROW_LIMIT  # noqa: E402

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))

pictures = pytest.mark.skipif(sys.platform == "darwin",
                              reason="a Mac's pictures need Screen Recording allowed")


def _list_with(length, tmp_path):
    """A picture of a list with one row of ``length`` characters, and the
    list's width, and what it can scroll across."""
    import ui_probe
    frame = wx.Frame(None, title="Rows", size=(500, 200))
    try:
        listbox = wx.ListBox(frame, choices=[("Claude: " + "word " * length)[:length] or " ", "b"])
        listbox.SetSelection(1)
        frame.Show()
        pump(lambda: False, timeout=0.5)
        target = tmp_path / f"rows-{length}.png"
        ui_probe.capture(frame, target)
        return (wx.Image(str(target)), listbox.GetClientSize().width,
                listbox.GetScrollRange(wx.HORIZONTAL), frame.GetSize())
    finally:
        frame.Destroy()


def _different(one, other):
    assert one.GetSize() == other.GetSize()
    first, second = bytes(one.GetData()), bytes(other.GetData())
    return sum(a != b for a, b in zip(first, second))


@pytest.mark.parametrize("command", [
    "cat __init__.py", "rm build/*.o dist/*.o", "a | b", "echo `date`", "python -c 'print(2**3**2)'",
    "cat [a-z](b)", "# build", "pytest -k _private_", "git add .", "echo hi,", "ls  -la", "- x"])
def test_a_command_is_exactly_as_it_was_run(command):
    """#799: markdown's marks were taken out of commands: "cat init.py"."""
    from thechatplace.transcript import ASSISTANT, TOOL, ChatMessage
    from thechatplace.ui.message_rows import prepare_words
    known = {}
    prepare_words([ChatMessage(TOOL, command)], known)
    assert list(known.values()) == [(f"Tool: {command}", f"Tool: {command}")]
    # Line breaks are the only thing that goes.
    known.clear()
    prepare_words([ChatMessage(TOOL, f"{command}\n\n  **two**\n")], known)
    assert list(known.values()) == [(f"Tool: {command} **two**", f"Tool: {command}")]
    # Not another kind of message with the same text.
    prepare_words([ChatMessage(ASSISTANT, "**done**"), ChatMessage(TOOL, "**done**")], known)
    assert [whole for whole, _first in known.values()][1:] == ["Claude: done.", "Tool: **done**"]


@pictures
def test_the_longest_row_is_drawn(tmp_path):
    app = wx.GetApp() or wx.App(False)  # noqa: F841 - kept alive
    empty, _width, _range, size = _list_with(0, tmp_path)
    for length in (300, 10_000, ROW_LIMIT):
        picture, width, across, shown_size = _list_with(length, tmp_path)
        assert shown_size == size  # the window is no wider for it
        assert _different(picture, empty) > 300, f"a row of {length} characters drew nothing"
        if sys.platform.startswith("linux"):
            # GTK's list scrolls across to the widest row, as it already did
            # for a first line of 300 characters.
            assert across > width, f"{length}: scrolls {across} across, {width} wide"
