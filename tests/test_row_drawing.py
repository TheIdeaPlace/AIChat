"""The main lists' drawn rows (ui/row_drawing.py) on Windows: what a screen
reader is given, what the keys do and what Windows reports are a plain list
box's, and only the look differs. These show windows: CI or the VM only."""
import ctypes
import random
import sys
import time
from pathlib import Path

import pytest

wx = pytest.importorskip("wx")

from markers import msaa  # noqa: E402
from test_list_control import on_row, pump, recorder  # noqa: E402
from thechatplace import platform_paths, row_look  # noqa: E402
from thechatplace.list_model import Landing, ListState, Row  # noqa: E402
from thechatplace.ui import row_drawing  # noqa: E402
from thechatplace.ui.list_control import AccessibleList, Policy  # noqa: E402

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
pytestmark = msaa

VK = {"down": 0x28, "up": 0x26, "pagedown": 0x22, "pageup": 0x21, "home": 0x24, "end": 0x23}


def look(text, kind=row_look.AI):
    name, _, rest = text.partition(": ")
    return row_look.Look(kind, name, body=rest)


def lines(count, extra=""):
    return [Row(n, f"Claude: Message {n}{extra}", look=look(f"Claude: Message {n}{extra}"))
            for n in range(count)]


@pytest.fixture
def make(app, monkeypatch):
    monkeypatch.setattr(platform_paths, "high_contrast", lambda: False)
    made = []

    def build(drawn=3, size=(420, 520), **kwargs):
        frame = wx.Frame(None, size=size)
        lst = AccessibleList(frame, ListState("Messages"), Policy(), lines=drawn, **kwargs)
        sizer = wx.BoxSizer(wx.VERTICAL)
        sizer.Add(lst.window, 1, wx.EXPAND)
        frame.SetSizer(sizer)
        frame.Show()
        frame.Raise()
        pump(0.3)
        made.append(frame)
        return lst
    yield build
    for frame in made:
        if frame:
            frame.Destroy()
    pump(0.2)


def drawing(lst):
    return lst._backing.drawing


def send(lst, message, wparam=0, lparam=0):
    return row_drawing._user.SendMessageW(lst.window.GetHandle(), message, wparam, lparam)


def press(lst, key):
    send(lst, 0x0100, VK[key], 1)
    send(lst, 0x0101, VK[key], 1)
    return lst.window.GetSelection()


def picture(lst, tmp_path, name="rows.png"):
    import ui_probe
    pump(0.2)
    target = tmp_path / name
    ui_probe.capture(lst.window.GetTopLevelParent(), target)
    return wx.Image(str(target))


def colours(image):
    data = bytes(image.GetData())
    return {tuple(data[i:i + 3]) for i in range(0, len(data), 3)}


def test_a_drawn_list_has_a_plain_ones_text_and_names(make):
    drawn, plain = make(3), make(1)
    assert drawing(drawn) and drawing(plain) is None
    for lst in (drawn, plain):
        lst.update(lines(40))
        lst.update(lines(41, " more"))
        lst.update(lines(41, " more")[5:])
    read = [[lst.window.GetString(i) for i in range(lst.window.GetCount())]
            for lst in (drawn, plain)]
    assert read[0] == read[1] and len(read[0]) == 36
    for index in (0, 17, 35):
        names = [lst._backing.acc.GetName(index + 1) for lst in (drawn, plain)]
        assert names[0] == names[1] == (wx.ACC_OK, read[0][index])
    assert drawn.selected_key == plain.selected_key
    assert drawn.window.IsSorted() == plain.window.IsSorted() is False
    assert not drawing(drawn).failures


def test_rows_are_two_or_three_lines_high_and_fill_no_more(make):
    two, three, plain = make(2), make(3), make(1)
    heights = [send(lst, row_drawing.LB_GETITEMHEIGHT) for lst in (two, three, plain)]
    assert heights[2] < heights[0] < heights[1] < 5 * heights[2]
    # What one press of Page Down is measured by is a plain list's row.
    assert drawing(three).plain_height() == heights[2]


@pytest.mark.parametrize("count, height", [(200, 520), (200, 333), (12, 520), (45, 700), (3, 520)])
def test_the_keys_move_as_far_as_in_a_plain_list(make, count, height):
    drawn, plain = make(3, size=(420, height)), make(1, size=(420, height))
    for lst in (drawn, plain):
        lst.update(lines(count))
    keys = ["pagedown"] * 4 + ["pageup"] * 2 + ["end", "pageup", "pageup", "home", "pagedown"]
    chance = random.Random(7)
    keys += chance.choices(list(VK), weights=[4, 4, 5, 5, 1, 1], k=120)
    went = [[press(lst, key) for key in keys] for lst in (drawn, plain)]
    differ = [(n, key, a, b) for n, (key, a, b) in enumerate(zip(keys, *went)) if a != b]
    print("differ:", differ[:12], "of", len(keys))
    assert not differ
    row = drawn.window.GetSelection()
    client = drawn.window.GetClientSize().height
    rect = drawn._backing.row_rect(row)
    top = drawn.window.ScreenToClient(rect.GetTopLeft()).y
    assert 0 <= top and top + rect.height <= client  # your row is on screen, whole


def test_a_page_is_reported_as_a_plain_list_reports_it(make):
    heard = []
    for drawn in (3, 1):
        lst = make(drawn)
        lst.update(lines(100))
        on_row(lst, 0)
        with recorder(lst) as rec:
            rec.take(None)
            for key in ("pagedown", "pagedown", "pageup", "down", "end", "pagedown"):
                press(lst, key)
                heard.append((drawn, key, rec.take(None)))
    half = len(heard) // 2
    assert [h[1:] for h in heard[:half]] == [h[1:] for h in heard[half:]]


def test_a_row_asked_for_as_a_page_is_reported_is_where_it_will_be(make):
    """A screen reader in this process asks where the row is from inside the
    report of it, before the page is done."""
    asked = []
    lst = make(3, on_move=lambda key: asked.append(
        (key, tuple(lst._backing.row_rect(key)), lst.window.GetTopItem())))
    lst.update(lines(100))
    asked.clear()
    for key in ("pagedown", "pagedown", "pageup", "pageup"):
        press(lst, key)
        row, rect, top = asked[-1]
        assert row == lst.window.GetSelection()
        assert rect == tuple(lst._backing.row_rect(row))
        assert top == lst.window.GetTopItem()
    assert len(asked) == 4


def test_the_window_hears_of_a_page_as_ever(make):
    moved = []
    lst = make(3, on_move=moved.append)
    lst.update(lines(100))
    press(lst, "pagedown")
    assert moved[-1] == lst.window.GetSelection() > 10


def test_your_row_stays_on_screen_as_the_window_gets_smaller(make):
    lst = make(3)
    lst.update(lines(60), Landing.on(59))
    lst.window.GetTopLevelParent().SetSize((420, 240))
    pump(0.2)
    top = lst.window.ScreenToClient(lst._backing.row_rect(59).GetTopLeft()).y
    height = lst._backing.row_rect(59).height
    assert 0 <= top and top + height <= lst.window.GetClientSize().height


def test_the_focused_row_and_the_unfocused_one_look_different(make, tmp_path):
    lst = make(3)
    lst.update(lines(30))
    on_row(lst, 2)
    highlight = tuple(wx.SystemSettings.GetColour(wx.SYS_COLOUR_HIGHLIGHT).Get(False))
    assert highlight in colours(picture(lst, tmp_path))  # JAWS finds your row by it
    other = make(1)
    other.focus()
    pump(0.3)
    shown = colours(picture(lst, tmp_path, "left.png"))
    assert row_drawing.CHOSEN_BACK in shown and highlight not in shown
    assert not drawing(lst).failures


def test_high_contrast_goes_back_to_one_plain_line_and_returns(make, monkeypatch, tmp_path):
    lst, plain = make(3), make(1)
    lst.update(lines(30))
    tall = send(lst, row_drawing.LB_GETITEMHEIGHT)
    monkeypatch.setattr(platform_paths, "high_contrast", lambda: True)
    send(lst, row_drawing.WM_THEMECHANGED)
    assert send(lst, row_drawing.LB_GETITEMHEIGHT) == send(plain, row_drawing.LB_GETITEMHEIGHT)
    shown = colours(picture(lst, tmp_path))
    assert not shown & {row_drawing.CHOSEN_BACK, row_drawing.YOURS_BACK}
    assert press(lst, "pagedown") > 10
    monkeypatch.setattr(platform_paths, "high_contrast", lambda: False)
    send(lst, row_drawing.WM_THEMECHANGED)
    assert send(lst, row_drawing.LB_GETITEMHEIGHT) == tall
    assert not drawing(lst).failures


def test_rows_with_no_look_nothing_or_everything_in_them_are_drawn(make, tmp_path):
    lst = make(3)
    picture(lst, tmp_path)  # none at all
    lst.focus()
    odd = ["No messages yet.", "", "a & b && c", "word " * 8000, "x" * 40_000,
           "\u05e9\u05dc\u05d5\u05dd \u4f60\u597d \U0001f600", "Ends in \ud83d"]
    lst.update([Row(n, text) for n, text in enumerate(odd)])
    full = row_look.Look(row_look.CHAT, "T" * 500, (("needs you", row_look.ALERT),
                                                    ("new reply", row_look.NEWS),
                                                    ("soft " * 100, row_look.SOFT),
                                                    ("never seen", row_look.SOFT)), "b " * 900)
    lst.update([Row(n, text, look=full if n == 2 else None) for n, text in enumerate(odd)])
    for n in range(len(odd)):
        lst.window.SetSelection(n)
        lst.window.EnsureVisible(n)
        picture(lst, tmp_path)
    assert drawing(lst).failures == []


def test_a_row_that_only_looks_different_is_drawn_again(make, tmp_path):
    lst = make(3)
    lst.update(lines(4))
    assert row_drawing.YOURS_BACK not in colours(picture(lst, tmp_path))
    lst.update([Row(r.key, r.text, look=look(r.text, row_look.YOURS)) for r in lst.rows])
    assert row_drawing.YOURS_BACK in colours(picture(lst, tmp_path, "yours.png"))


def test_a_change_to_your_row_is_reported_as_in_a_plain_list(make):
    heard = []
    for drawn in (3, 1):
        lst = make(drawn)
        lst.update(lines(20))
        on_row(lst, 5)
        with recorder(lst) as rec:
            rec.take(None)
            for rows, announce in ((lines(20, " growing"), ()), (lines(20, " done"), {5}),
                                   (lines(21, " done"), ()), (lines(21, " done")[2:], ())):
                lst.update(rows, announce=announce)
                heard.append((rec.take(None), lst.focused_key, lst.window.GetString(3)))
    half = len(heard) // 2
    assert heard[:half] == heard[half:]


def test_a_long_chat_goes_in_about_as_fast(make):
    rows = [Row(n, f"Claude: Message {n} " + "word " * 40, look=look(f"Claude: Message {n}"))
            for n in range(8000)]
    took = {}
    for drawn in (1, 3, 1, 3):
        lst = make(drawn)
        began = time.perf_counter()
        lst.update(rows, Landing.on(7999))
        took.setdefault(drawn, []).append(time.perf_counter() - began)
    print("8,000 rows:", took)
    assert min(took[3]) < min(took[1]) + 0.25


def test_closing_the_window_leaves_nothing_behind(make):
    lst = make(3)
    lst.update(lines(10))
    hwnd = lst.window.GetHandle()
    assert hwnd in row_drawing._drawn
    lst.window.GetTopLevelParent().Destroy()
    pump(0.3)
    assert hwnd not in row_drawing._drawn
    assert ctypes.windll.user32.IsWindow(hwnd) == 0
