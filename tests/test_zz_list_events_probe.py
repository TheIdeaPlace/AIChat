"""TEMPORARY probe (removed before review): what a focused wx.ListBox tells
screen readers for each way the app fills and selects it. Fails on purpose
with what was heard, so CI shows it."""
import pytest
import wx

import win_events
from markers import msaa

LINES = [f"Row {n}" for n in range(6)]


def _scenario(frame, listbox, rec, name, setup, act):
    listbox.Set([])
    setup(listbox)
    listbox.SetFocus()
    rec.take(None)
    act(listbox)
    heard = rec.take(None)
    return f"{name}: {heard} sel={listbox.GetSelection()}"


@msaa
def test_probe_list_events(app):
    frame = wx.Frame(None, size=(400, 300))
    listbox = wx.ListBox(frame)
    other = wx.Button(frame, label="Other", pos=(0, 250))
    out = []
    with win_events.Recorder(lambda: (listbox.GetHandle(),)) as rec:
        frame.Show()
        frame.Raise()
        listbox.SetFocus()
        rec.deliver()
        if not rec.in_front(frame):
            pytest.skip("not in front")

        def loading(lb):
            lb.Set(["Loading"])
            lb.SetSelection(0)

        def set_then_last(lb):
            lb.Set(LINES)
            lb.SetSelection(5)

        def set_then_first(lb):
            lb.Set(LINES)
            lb.SetSelection(0)

        def append_select_delete(lb):
            lb.Append(LINES)
            lb.SetSelection(6)
            lb.Delete(0)

        def append_select_delete_mid(lb):
            lb.Append(LINES)
            lb.SetSelection(3)
            lb.Delete(0)

        def append_select_delete_first(lb):
            lb.Append(LINES)
            lb.SetSelection(1)
            lb.Delete(0)

        def setstring_then_append_last(lb):
            lb.SetString(0, LINES[0])
            lb.Append(LINES[1:])
            lb.SetSelection(5)

        def nothing(lb):
            pass

        def filled_sel2(lb):
            lb.Set(LINES)
            lb.SetSelection(2)

        def reselect2(lb):
            lb.SetSelection(2)

        def resort(lb):
            lb.Set(list(reversed(LINES)))
            lb.SetSelection(3)

        def freeze_set_last(lb):
            lb.Freeze()
            try:
                lb.Set(LINES)
                lb.SetSelection(5)
            finally:
                lb.Thaw()

        out.append(_scenario(frame, listbox, rec, "loading->Set+Sel(last)", loading, set_then_last))
        out.append(_scenario(frame, listbox, rec, "loading->Set+Sel(0)", loading, set_then_first))
        out.append(_scenario(frame, listbox, rec, "loading->Append+Sel(last)+Del0", loading,
                             append_select_delete))
        out.append(_scenario(frame, listbox, rec, "loading->Append+Sel(mid)+Del0", loading,
                             append_select_delete_mid))
        out.append(_scenario(frame, listbox, rec, "loading->Append+Sel(first new)+Del0", loading,
                             append_select_delete_first))
        out.append(_scenario(frame, listbox, rec, "loading->SetString0+Append+Sel(last)", loading,
                             setstring_then_append_last))
        out.append(_scenario(frame, listbox, rec, "loading->Freeze Set+Sel(last)", loading,
                             freeze_set_last))
        out.append(_scenario(frame, listbox, rec, "empty->Set+Sel(0)", nothing, set_then_first))
        out.append(_scenario(frame, listbox, rec, "sel2->SetSelection(2)", filled_sel2, reselect2))
        out.append(_scenario(frame, listbox, rec, "sel2->SetFocus again", filled_sel2,
                             lambda lb: lb.SetFocus()))
        out.append(_scenario(frame, listbox, rec, "sel2->Set(reversed)+Sel(3)", filled_sel2, resort))
        out.append(_scenario(frame, listbox, rec, "sel2->SetString(2)", filled_sel2,
                             lambda lb: lb.SetString(2, "Changed")))
        out.append(_scenario(frame, listbox, rec, "sel2->SetString(1)", filled_sel2,
                             lambda lb: lb.SetString(1, "Changed")))

        # Focus arriving from elsewhere, the selection set before or after.
        def focus_from_other(prepare, after=None):
            def run():
                listbox.Set([])
                other.SetFocus()
                rec.take(None)
                prepare(listbox)
                listbox.SetFocus()
                if after:
                    after(listbox)
                return rec.take(None)
            return run
        out.append(f"other: fill+sel0 then focus: {focus_from_other(set_then_first)()}")
        out.append(f"other: fill, focus, sel0: {focus_from_other(lambda lb: lb.Set(LINES), lambda lb: lb.SetSelection(0))()}")
        out.append(f"other: fill+sel0, focus, sel0 again: {focus_from_other(set_then_first, reselect2 and (lambda lb: lb.SetSelection(0)))()}")
        out.append(f"other: fill+sel0, focus, SetFocus again: {focus_from_other(set_then_first, lambda lb: lb.SetFocus())()}")
        out.append(f"other: empty, focus, then fill+sel0: {focus_from_other(nothing, set_then_first)()}")
    frame.Destroy()
    pytest.fail("\n".join(out))
