"""TEMPORARY (the macOS hang of a dialog finished under another, #894): the
real tests' scenario, many times in one process, with a watchdog that says
where it stuck and ends the process. Removed before the PR is final."""
import os
import sys
import threading
import time

import pytest
import wx

from tests import test_ui_kept_page as kept
from thechatplace.ui import dialogs

RUNS = int(os.environ.get("TCP_LAB_RUNS", "50"))

pytestmark = pytest.mark.skipif("TCP_LAB_VARIANT" not in os.environ,
                                reason="the temporary lab runs only in its own workflow")


def _say(text):
    sys.__stderr__.write(text + chr(10))
    sys.__stderr__.flush()


@pytest.mark.parametrize("when", ["open", "closing"])
def test_lab(app, monkeypatch, when):
    monkeypatch.setattr(dialogs, "END_MODAL_AGAIN_MS", 20)
    state = {"run": -1, "seen": None}

    def bail():
        _say(f"LAB HANG when={when} run={state['run']}")
        os._exit(7)

    slowest = 0.0
    for run in range(RUNS):
        state["run"] = run
        watchdog = threading.Timer(15, bail)
        watchdog.daemon = True
        watchdog.start()
        start = time.monotonic()
        frame = kept._frame()
        try:
            seen, result = kept._dialog_under_another(
                frame, (lambda first, loop: dialogs._end_modal(first, wx.ID_OK))
                if os.environ["TCP_LAB_VARIANT"] == "old" else
                (lambda first, loop: dialogs._end_modal_on_top(first, wx.ID_OK, loop)), when)
        finally:
            frame.Destroy()
            watchdog.cancel()
        slowest = max(slowest, time.monotonic() - start)
        assert result == wx.ID_OK and seen["first_modal_after_finish"] and seen["loop_back"], (run, seen)
        assert seen["loop_is_firsts"] is False, (run, seen)
    _say(f"LAB OK when={when} runs={RUNS} slowest={slowest:.2f}s last={seen}")
