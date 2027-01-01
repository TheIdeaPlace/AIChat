"""What Windows tells a screen reader about a focused list box as the app
writes and selects its rows (win_events), so the counts behind set_rows,
select_row and the focus guards are measured, not assumed. These build a
window: run them in the VM or CI only."""
import pytest

wx = pytest.importorskip("wx")

import win_events  # noqa: E402
from markers import msaa  # noqa: E402
from thechatplace.ui.a11y import (delete_rows, select_row, set_list_items_accessible,  # noqa: E402
                                  set_row_text, set_rows)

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


def _acc_focus(listbox):
    """accFocus asked as JAWS and NVDA ask it, through oleacc."""
    import ctypes
    from comtypes.client import GetModule
    oleacc = GetModule("oleacc.dll")
    accessible = ctypes.POINTER(oleacc.IAccessible)()
    assert ctypes.oledll.oleacc.AccessibleObjectFromWindow(
        ctypes.c_void_p(listbox.GetHandle()), ctypes.c_uint(0xFFFFFFFC),
        ctypes.byref(oleacc.IAccessible._iid_), ctypes.byref(accessible)) == 0
    return accessible.accFocus


@msaa
@pytest.mark.parametrize("on, going, now", [(3, [0, 5], 2), (5, [0], 4)],
                         ids=["rows-below-too", "yours-the-last"])
def test_rows_gone_from_above_tell_of_focus_on_your_rows_new_place(focused, on, going, now):
    """0.6.7 bld01 (#822): rows going from above yours gave your row a new
    child id with nothing said, and NVDA's say-line read the old one, the row
    below yours. Now focus is reported on your row at its new place, once,
    and accFocus says that row, until the focus leaves the list."""
    listbox, rec, other = focused
    set_list_items_accessible(listbox, lambda: "Rows", lambda index: None)
    listbox.Set(LINES)
    listbox.SetSelection(on)
    rec.take(None)
    from thechatplace.platform_paths import list_box_caret
    delete_rows(listbox, going)
    assert listbox.GetSelection() == list_box_caret(listbox.GetHandle()) == now
    # Told once, by the select_row every list makes after its writes, in the
    # same handler; delete_rows itself tells of nothing.
    focused_then = wx.Window.FindFocus() is listbox
    moved = getattr(listbox, "_hub_row_moved", "unset")
    select_row(listbox, now)
    assert rec.take() == [("focus", now + 1)], (focused_then, moved)
    assert listbox.GetStringSelection() == f"Row {on}"
    assert _acc_focus(listbox) == now + 1
    select_row(listbox, now)  # again: nothing more to tell
    assert rec.take() == []
    other.SetFocus()
    listbox.SetFocus()
    rec.take(None)
    assert _acc_focus(listbox) == 0  # arriving again, the list itself (#616)


@msaa
def test_your_row_rewritten_as_one_above_goes_is_told_of_once(focused):
    """Review of P5: a row above yours going in the same refresh as your
    row's own text changing (its status) is one focus report, not two."""
    listbox, rec, _other = focused
    set_list_items_accessible(listbox, lambda: "Rows", lambda index: None)
    listbox.Set(LINES)
    listbox.SetSelection(3)
    rec.take(None)
    delete_rows(listbox, [0])
    set_row_text(listbox, 2, "Row 3, working")
    select_row(listbox, 2)
    assert [e for e in rec.take() if e[0] == "focus"] == [("focus", 3)]
    assert listbox.GetStringSelection() == "Row 3, working"


@msaa
def test_rows_gone_from_below_tell_nothing(focused):
    """Rows below yours going leave its number as it was: nothing to tell."""
    listbox, rec, _other = focused
    set_list_items_accessible(listbox, lambda: "Rows", lambda index: None)
    listbox.Set(LINES)
    listbox.SetSelection(2)
    rec.take(None)
    delete_rows(listbox, [4, 5])
    select_row(listbox, 2)
    assert rec.take() == []
    assert _acc_focus(listbox) == 0


def _through_a_dialog(frame, during):
    """A modal dialog over the window, as View, Session List Columns is,
    with ``during()`` run as its OK is pressed, then closed with OK."""
    dialog = wx.Dialog(frame, title="Columns")
    wx.Button(dialog, wx.ID_OK, "OK").SetFocus()

    def press():
        during()
        dialog.EndModal(wx.ID_OK)
    wx.CallLater(300, press)
    try:
        dialog.ShowModal()
    finally:
        dialog.Destroy()


@msaa
def test_rows_rewritten_under_a_dialog_tell_of_your_row_before_it_closes(focused):
    """Measured for 0.6.7 bld01's P3 (NVDA read your Express row twice after
    Express Columns' OK with the order changed, once with nothing changed).
    Kept as a record of what Windows sends; the fix is a question for the
    owner (PR #870). Rewriting your row, though the dialog has the focus,
    tells of focus and selection on it (wx selects a rewritten selected row
    again), and then the focus coming back tells of it again: two reports
    of the row, where with nothing rewritten there's one."""
    listbox, rec, _other = focused
    frame = listbox.GetParent()
    listbox.Set(LINES)
    listbox.SetSelection(2)
    rec.take(None)
    _through_a_dialog(frame, lambda: None)
    unchanged = rec.take()

    def rewrite():
        for row in range(len(LINES)):
            set_row_text(listbox, row, f"{LINES[row]}, new")
    _through_a_dialog(frame, rewrite)
    rewritten = rec.take(None)
    assert unchanged == [("focus", 0), ("focus", 3)], (unchanged, rewritten)
    assert [e for e in rewritten if e[0] in ("focus", "selection")] == [
        ("focus", 3), ("selection", 3), *unchanged], (unchanged, rewritten)
