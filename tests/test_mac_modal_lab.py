"""TEMPORARY (the macOS hang of test_a_dialog_finished_under_another...):
the same scenario, traced stage by stage, with a watchdog that prints the
trace and ends the process if it sticks. Removed before the PR is final."""
import os
import sys
import threading
import time

import pytest
import wx

from thechatplace.ui import dialogs

RUNS = int(os.environ.get("TCP_LAB_RUNS", "1"))
VARIANT = os.environ.get("TCP_LAB_VARIANT", "guard")

pytestmark = pytest.mark.skipif("TCP_LAB_VARIANT" not in os.environ,
                                reason="the temporary lab runs only in its own workflow")


def _say(text):
    sys.__stderr__.write(text + "\n")
    sys.__stderr__.flush()


@pytest.mark.parametrize("run", range(RUNS))
def test_lab(app, monkeypatch, run):
    start = time.monotonic()
    trace = []

    def note(what):
        trace.append(f"{time.monotonic() - start:7.3f} {what}")

    def bail():
        _say(f"LAB HANG run={run} variant={VARIANT}\n  " + "\n  ".join(trace))
        os._exit(7)

    watchdog = threading.Timer(15, bail)
    watchdog.daemon = True
    watchdog.start()
    monkeypatch.setattr(dialogs, "END_MODAL_AGAIN_MS", 20)
    frame = wx.Frame(None, title="Main")
    wx.TextCtrl(frame)
    frame.Show()
    first = wx.Dialog(frame, title="First")
    over = wx.Dialog(frame, title="Over it")
    ticks = [0]
    beat = wx.Timer(frame)
    frame.Bind(wx.EVT_TIMER, lambda e: ticks.__setitem__(0, ticks[0] + 1), beat)
    beat.Start(100)

    real_above = dialogs._modal_above
    checks = [0]

    def above(dialog):
        answer = real_above(dialog)
        checks[0] += 1
        if checks[0] <= 3 or not answer:
            note(f"_modal_above -> {answer} (check {checks[0]}; over shown={over.IsShown()} "
                 f"modal={over.IsModal()}; first shown={first.IsShown()} modal={first.IsModal()})")
        return answer
    monkeypatch.setattr(dialogs, "_modal_above", above)
    real_end = dialogs._end_modal

    def end_modal(dialog, code):
        note(f"_end_modal: first modal before={dialog.IsModal()} shown={dialog.IsShown()} "
             f"ticks={ticks[0]}")
        real_end(dialog, code)
        note(f"_end_modal done: first modal after={dialog.IsModal()} shown={dialog.IsShown()}")
    monkeypatch.setattr(dialogs, "_end_modal", end_modal)

    def close_over():
        note(f"over.EndModal: over modal before={over.IsModal()} ticks={ticks[0]}")
        over.EndModal(wx.ID_OK)
        note(f"over.EndModal done: over modal after={over.IsModal()} shown={over.IsShown()}")

    def ending():
        note(f"ending: first modal={first.IsModal()} over modal={over.IsModal()}")
        try:
            if VARIANT == "guard":
                dialogs._end_modal_on_top(first, wx.ID_OK)
            elif VARIANT == "after":
                # No guard: end the first only after the second has returned.
                pass
        except Exception as exc:  # noqa: BLE001
            note(f"ending raised {type(exc).__name__}: {exc}")
        wx.CallLater(50, close_over)

    def open_over():
        note("open_over (CallAfter fired)")
        wx.CallLater(50, ending)
        code = over.ShowModal()
        note(f"over.ShowModal returned {code}; first modal={first.IsModal()} ticks={ticks[0]}")
        if VARIANT == "after":
            wx.CallLater(50, lambda: (note("late first.EndModal"), first.EndModal(wx.ID_OK),
                                      note(f"late EndModal done modal={first.IsModal()}")))
        elif VARIANT == "after-direct":
            note("direct first.EndModal")
            first.EndModal(wx.ID_OK)
            note(f"direct EndModal done modal={first.IsModal()}")

    def net():
        note(f"net at 3s: first modal={first.IsModal()} shown={first.IsShown()} "
             f"over modal={over.IsModal()} shown={over.IsShown()} ticks={ticks[0]}")

    def late():
        note(f"late look at 6s: first modal={first.IsModal()} shown={first.IsShown()} "
             f"ticks={ticks[0]}")

    wx.CallAfter(open_over)
    wx.CallLater(3000, net)
    wx.CallLater(6000, late)
    note("first.ShowModal")
    result = first.ShowModal()
    note(f"first.ShowModal returned {result} ticks={ticks[0]}")
    watchdog.cancel()
    beat.Stop()
    took = time.monotonic() - start
    over.Destroy()
    first.Destroy()
    frame.Destroy()
    slow = took > 2.5
    _say(f"LAB {'SLOW' if slow else 'OK'} run={run} variant={VARIANT} took={took:.2f}s"
         + ("\n  " + "\n  ".join(trace) if slow or run == 0 else ""))
    assert result == wx.ID_OK
