"""The shared list of choices, opened for real on a row other than its first:
Windows reports the focus on that row, once, and on no other (#780). wx's own
dialog reported its first row and then the right one, and NVDA read both, or
the right one twice. These build windows: run them in the VM or CI only."""
import pytest

wx = pytest.importorskip("wx")

import win_events  # noqa: E402
from markers import msaa  # noqa: E402
from test_ui_hidden import env, frame  # noqa: F401,E402
from test_ui_shift_enter import shown  # noqa: E402
from thechatplace.ui.dialogs import CHOICE_DIALOG, single_choice_dialog  # noqa: E402

ROWS = ["Topic 1: Where is the log?", "Topic 2: Started today."]


def open_and_close(dialog, act=None):
    """The dialog shown for real; ``act(dialog)`` once it's up, then its
    answer, or Cancel."""
    def up():
        if act is not None:
            act(dialog)
        # Still modal until its loop ends, even once answered.
        if dialog.IsModal() and dialog.GetReturnCode() != wx.ID_OK:
            dialog.EndModal(wx.ID_CANCEL)
    wx.CallLater(500, up)
    return dialog.ShowModal()


@msaa
@pytest.mark.parametrize("row", [0, 1])
def test_a_choice_list_reports_its_row_once_as_it_opens(frame, row):  # noqa: F811
    shown(frame)
    focused = []
    with win_events.Watcher() as watcher:
        dialog = single_choice_dialog(frame, "Topics:", "Go to Topic", ROWS, selection=row)
        try:
            handles = {c.GetHandle(): c for c in dialog.GetChildren()}
            open_and_close(dialog, lambda d: focused.append(wx.Window.FindFocus()))
            watcher.settle(frame.GetHandle())
            told = [(event, type(handles[hwnd]).__name__, child)
                    for hwnd, part, child, event in watcher.take()
                    if event in ("focus", "selection") and part == "client" and hwnd in handles]
        finally:
            dialog.Destroy()
    assert isinstance(focused[0], wx.ListBox)
    # The list itself (0), then its row: what any list box reports as it gets the focus.
    assert told == [("focus", "ListBox", 0), ("focus", "ListBox", row + 1)]


@msaa
def test_a_choice_lists_tab_order_and_answers(frame):  # noqa: F811
    """Made here on Windows, so what wx's own did is checked: the order of its
    controls, OK as the default button, Cancel for Escape, a double click,
    which answers, and a row that isn't there. (Real keys: the test VM.)"""
    assert issubclass(CHOICE_DIALOG, wx.Dialog)
    dialog = single_choice_dialog(frame, "Topics:", "Go to Topic", ROWS, selection=1)
    try:
        stops = [c for c in dialog.GetChildren() if c.AcceptsFocusFromKeyboard()]
        assert [type(c) for c in stops] == [wx.ListBox, wx.Button, wx.Button]
        assert [c.GetId() for c in stops[1:]] == [wx.ID_OK, wx.ID_CANCEL]
        assert dialog.GetDefaultItem().GetId() == wx.ID_OK
        assert dialog.GetEscapeId() in (wx.ID_ANY, wx.ID_CANCEL)
        assert (dialog.GetSelection(), dialog.GetStringSelection()) == (1, ROWS[1])
        dialog.SetSelection(7)  # no such row: stays where it is
        assert dialog.GetSelection() == 1

        for wrong in (-1, 7):
            other = single_choice_dialog(frame, "Topics:", "Go to Topic", ROWS, selection=wrong)
            assert other.GetSelection() == 0  # as wx's own opens, never on no row
            other.Destroy()

        def double_click(d):
            stops[0].SetSelection(0)
            event = wx.CommandEvent(wx.wxEVT_LISTBOX_DCLICK, stops[0].GetId())
            event.SetEventObject(stops[0])
            stops[0].GetEventHandler().ProcessEvent(event)
        assert open_and_close(dialog, double_click) == wx.ID_OK
        assert dialog.GetSelection() == 0
    finally:
        dialog.Destroy()
