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


# ROW_LIMIT is the longest row known to be drawn on Windows: measured on CI, 40,000
# characters drew and 50,000 came out blank, for "word ", "i" and "W" alike.
# GTK drew 66,000, and its list scrolls across to the widest row, as it
# already did for a first line of 300 characters.


def _list_with(row, tmp_path):
    """A picture of a list whose first row is ``row``, and the window's size."""
    import ui_probe
    frame = wx.Frame(None, title="Rows", size=(500, 200))
    try:
        listbox = wx.ListBox(frame, choices=[row, "b"])
        listbox.SetSelection(1)
        frame.Show()
        pump(lambda: False, timeout=0.3)
        target = tmp_path / "rows.png"
        ui_probe.capture(frame, target)
        return wx.Image(str(target)), frame.GetSize()
    finally:
        frame.Destroy()


def _different(one, other):
    assert one.GetSize() == other.GetSize()
    first, second = bytes(one.GetData()), bytes(other.GetData())
    return sum(a != b for a, b in zip(first, second))


@pictures
def test_a_long_row_is_drawn_and_makes_the_window_no_wider(tmp_path):
    app = wx.GetApp() or wx.App(False)
    empty, size = _list_with(" ", tmp_path)
    for length in (300, 10_000, ROW_LIMIT):
        picture, shown_size = _list_with(("word " * length)[:length], tmp_path)
        assert app and shown_size == size
        assert _different(picture, empty) > 300, f"a row of {length} characters drew nothing"
