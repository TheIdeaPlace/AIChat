"""Throwaway: what Windows tells a screen reader as Delete hides a chat."""
import pytest
wx = pytest.importorskip("wx")
import win_events  # noqa: E402
from fake_env import pump  # noqa: E402
from test_ui_express import open_express, replies, row_of, turn_on  # noqa: E402
from test_ui_hidden import env, fake_runner, frame, select, settle  # noqa: F401,E402

OUT = []


def go(rec, seconds):
    import time
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        rec.deliver(0.02)
        wx.GetApp().ProcessPendingEvents()
        wx.YieldIfNeeded()


def report(name, rec, texts):
    print(f"PROBE {name}")
    for e in rec.heard:
        print("PROBE    ", e)
    for t in texts:
        print("PROBE     row:", t[:90])
    rec.heard.clear()


@pytest.mark.parametrize("index", [0, 1, 2])
@pytest.mark.parametrize("where", ["express", "session"])
def test_hide(frame, env, monkeypatch, where, index):
    replies(env)
    turn_on(frame)
    if where == "express":
        open_express(frame)
        lb = frame.chat_list
    else:
        lb = frame.session_list
        index += 1
    frame.Show(); frame.Raise()
    with win_events.Recorder(lambda: (lb.GetHandle(),)) as rec:
        lb.SetFocus()
        go(rec, 0.5)
        print("PROBE front", rec.in_front(frame), "focus", wx.Window.FindFocus() is lb)
        lb.SetSelection(index)
        go(rec, 1.5)
        rec.heard.clear()
        real = frame._feedback
        def feedback(text, window=None):
            rec.deliver(0.05)
            rec.heard.append(("SAY", text[:40]))
            real(text, window)
        monkeypatch.setattr(frame, "_feedback", feedback)
        frame.on_hide()
        rec.deliver(0.1)
        rec.heard.append(("-- handler done --", 0))
        go(rec, 4)
        report(f"{where} {index}", rec, lb.GetStrings())


def test_plain(app):
    """The same on a bare list box, a few ways."""
    f = wx.Frame(None, size=(400, 300))
    lb = wx.ListBox(f)
    f.Show(); f.Raise(); lb.SetFocus()

    def a():
        lb.Delete(2); lb.SetSelection(2)

    def b():
        lb.SetSelection(3); lb.Delete(2)

    def c():
        lb.SetString(2, lb.GetString(3)); lb.Delete(3)

    def d():
        lb.Delete(2)

    def e():
        from thechatplace import platform_paths
        with platform_paths.list_box_unheard(lb.GetHandle()):
            lb.Delete(2)
            lb.SetSelection(2)
    with win_events.Recorder(lambda: (lb.GetHandle(),)) as rec:
        for name, act in (("delete-select", a), ("select-delete", b), ("rewrite", c),
                          ("delete only", d), ("unheard", e)):
            lb.Set([f"Row {n}" for n in range(6)])
            lb.SetSelection(2)
            rec.deliver(0.3); rec.heard.clear()
            act()
            rec.deliver(0.3)
            print("PROBE sel", lb.GetSelection())
            report("plain " + name, rec, [])
    f.Destroy()
