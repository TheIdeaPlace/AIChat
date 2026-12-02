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


def _list_with(row, tmp_path):
    """A picture of a list whose first row is ``row``, the window's size, and
    on Linux how wide the list's content is against the part that shows."""
    import ui_probe
    frame = wx.Frame(None, title="Rows", size=(500, 200))
    try:
        listbox = wx.ListBox(frame, choices=[row, "b"])
        listbox.SetSelection(1)
        frame.Show()
        pump(lambda: False, timeout=0.3)
        target = tmp_path / "rows.png"
        ui_probe.capture(frame, target)
        return wx.Image(str(target)), frame.GetSize(), _across(listbox)
    finally:
        frame.Destroy()


def _across(listbox):
    if not sys.platform.startswith("linux"):
        return None
    import ctypes
    gtk = ctypes.CDLL("libgtk-3.so.0")
    gtk.gtk_scrolled_window_get_hadjustment.restype = ctypes.c_void_p
    gtk.gtk_scrolled_window_get_hadjustment.argtypes = [ctypes.c_void_p]
    numbers = []
    for name in ("gtk_adjustment_get_upper", "gtk_adjustment_get_page_size"):
        ask = getattr(gtk, name)
        ask.restype, ask.argtypes = ctypes.c_double, [ctypes.c_void_p]
        numbers.append(ask(gtk.gtk_scrolled_window_get_hadjustment(
            ctypes.c_void_p(int(listbox.GetGtkWidget())))))
    return numbers


def _different(one, other):
    assert one.GetSize() == other.GetSize()
    first, second = bytes(one.GetData()), bytes(other.GetData())
    return sum(a != b for a, b in zip(first, second))


@pictures
def test_the_longest_row_is_drawn(tmp_path):
    app = wx.GetApp() or wx.App(False)
    empty, size, across = _list_with(" ", tmp_path)
    found = [f"empty: {size} {across}"]
    for piece in ("word ", "i", "W"):
        for length in (300, 10_000, 20_000, 30_000, 32_760, 33_000, 40_000, 50_000, 60_000, 65_500,
                       66_000):
            row = (piece * length)[:length]
            picture, shown_size, across = _list_with(row, tmp_path)
            found.append(f"{piece!r} x {length}: {_different(picture, empty)} bytes differ, "
                         f"{shown_size}, {across}, "
                         f"{wx.ScreenDC().GetTextExtent(row[:1000]).width} per 1000")
    assert app and not found, "\n".join(found)
