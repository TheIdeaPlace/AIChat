"""Every scenario on every backing, measured on this platform
(``measure.py``). It builds windows: CI or the test VM only.

The measurements are written to $LISTPROTO_OUT (or the test's temporary
folder) for ``report.py``'s comparison table. What's asserted is what every
backing must give whatever it tells a screen reader: the focus stays on the
user's key through every change, and the focused row is the selected one."""
import json
import os
import sys

import pytest

wx = pytest.importorskip("wx")
HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.dirname(os.path.dirname(HERE)))  # the repo, for thechatplace.ui

import measure  # noqa: E402
import app as proto  # noqa: E402

#: Steps after which the focus is on the user's own row (the one they
#: arrowed to at the start), wherever it now is.
KEEPS_YOURS = {"add-above", "remove-above", "filter", "status", "stream", "announced", "leave-held",
               "unfilter", "sort", "unsort", "description", "below", "dialog", "held-dialog"}


def _generic_off_windows(backing):
    return backing.startswith("listctrl") and wx.Platform != "__WXMSW__"


@pytest.mark.parametrize("backing", proto.ORDER)
def test_every_scenario(app, backing, tmp_path):
    results = measure.measure(backing)
    out = os.environ.get("LISTPROTO_OUT") or str(tmp_path)
    os.makedirs(out, exist_ok=True)
    platform = {"__WXMSW__": "windows", "__WXMAC__": "macos"}.get(wx.Platform, "linux")
    with open(os.path.join(out, f"{platform}-{backing}.json"), "w", encoding="utf-8") as f:
        json.dump(results, f, indent=1)
    if not results[0]["in_front"]:
        pytest.skip("the window couldn't take the focus here")
    steps = {r["step"]: r for r in results}
    yours = steps["back-to-start"]["focused_key"]
    for name in KEEPS_YOURS:
        assert steps[name]["focused_key"] == yours, (name, steps[name])
    for r in results:
        if r["focused_key"] is not None and not _generic_off_windows(backing):
            assert r["focused_key"] == r["selected_key"], r
    # Your row went: you're on its neighbour, which is a real row.
    assert steps["yours-goes"]["focused_key"] not in (None, yours)
    # Once you've left a held row, nothing is held and every row is as given.
    assert steps["leave-held"]["held"] is None
    # A dialog closing writes a held row (bld01's acceptance test: JAWS read
    # the old text after one): nothing held, and the row shows what was given.
    held = steps["held-dialog"]
    assert held["held"] is None, held
    if wx.Platform == "__WXMSW__" and backing.startswith("listbox"):
        if not held["focused_before"]:
            # This part needs the window back after the "dialog" step. CI's
            # runner gives it back, so there it's a failure; a process the
            # test VM's harness starts doesn't get it, so there it's a skip.
            assert not os.environ.get("CI"), ("no focus back after a dialog", held)
            pytest.skip("the window didn't get the focus back after a dialog here")
        # It really was held (a list box can't write it quietly), and it's
        # written now, with one focus report on your row at most.
        assert held["held_before"] == yours, held
        assert held["focused_text"] == held["wanted_text"], held
        assert held.get("focus_events", 0) <= 2, held
