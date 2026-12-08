"""What Windows tells a screen reader about a focused list box as the app
writes and selects its rows (win_events), so the counts behind set_rows,
select_row and the focus guards are measured, not assumed. These build a
window: run them in the VM or CI only."""
import pytest

wx = pytest.importorskip("wx")

import win_events  # noqa: E402
from markers import msaa  # noqa: E402
from thechatplace.ui.a11y import select_row, set_rows  # noqa: E402

LINES = [f"Row {n}" for n in range(6)]


@pytest.fixture
def focused(app):
    """A list box with the focus, in a window in front, and a recorder."""
    frame = wx.Frame(None, size=(400, 300))
    listbox = wx.ListBox(frame)
    other = wx.Button(frame, label="Other", pos=(0, 250))
    with win_events.Recorder(lambda: (listbox.GetHandle(),)) as rec:
        frame.Show()
        frame.Raise()
        listbox.SetFocus()
        rec.deliver()
        if not rec.in_front(frame):
            frame.Destroy()
            pytest.skip("the window couldn't come to the front, so it has no focus")
        rec.take(None)
        yield listbox, rec, other
    frame.Destroy()


@msaa
@pytest.mark.parametrize("before, row", [(["Loading messages…"], 5),
                                         (["Loading messages…"], 0),
                                         ([], 0), (LINES, 3)],
                         ids=["loading-to-last", "loading-to-first", "empty", "resorted"])
def test_set_rows_tells_of_one_row(focused, before, row):
    """The whole list written, then one row selected: one focus change, on
    that row, never on the first row first, whatever was there before."""
    listbox, rec, _other = focused
    listbox.Set(before)
    if before:
        listbox.SetSelection(0)
    rec.take(None)
    set_rows(listbox, list(reversed(LINES)) if before == LINES else LINES, row)
    assert rec.take() == [("focus", row + 1), ("selection", row + 1)]
    assert listbox.GetSelection() == row


@msaa
def test_selecting_the_selected_row_again_is_heard_but_select_row_isnt(focused):
    """Why select_row does nothing when the row's already selected: selecting
    it again tells of focus on it again, which is read again."""
    listbox, rec, _other = focused
    listbox.Set(LINES)
    listbox.SetSelection(2)
    rec.take(None)
    listbox.SetSelection(2)
    assert rec.take() == [("focus", 3), ("selection", 3)]
    select_row(listbox, 2)
    assert rec.take() == []


@msaa
def test_focus_set_again_where_it_is_tells_nothing(focused):
    """A second SetFocus on the focused list sends nothing; coming from
    another control it's the list, then its row (#805, #828)."""
    listbox, rec, other = focused
    listbox.Set(LINES)
    listbox.SetSelection(2)
    rec.take(None)
    listbox.SetFocus()
    assert rec.take() == []
    other.SetFocus()
    rec.take(None)
    listbox.SetFocus()
    assert rec.take() == [("focus", 0), ("focus", 3)]


@msaa
def test_an_empty_list_focused_then_filled_tells_of_its_first_row_twice(focused):
    """Measured for #857 (the first session row read three times at start):
    an empty list given the focus tells of focus on row 1, which isn't there
    yet, and filling it tells of row 1 again. Kept as a record of what
    Windows sends; the fix is a question for the owner (PR #870)."""
    listbox, rec, other = focused
    listbox.Set([])
    other.SetFocus()
    rec.take(None)
    listbox.SetFocus()
    set_rows(listbox, LINES, 0)
    assert rec.take() == [("focus", 0), ("focus", 1), ("focus", 1), ("selection", 1)]
