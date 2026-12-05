"""Open New Session on isolated probe data for a real keyboard walkthrough.

Run only in the test VM. Focus is sampled into --out, and no provider is started.
"""
import argparse
import json
from pathlib import Path
import sys
import tempfile
import time

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT), str(ROOT / "tools"), str(ROOT / "tests")]
import wx
import ui_probe
from thechatplace.ui import default_button
from thechatplace.ui.dialogs import NewSessionDialog


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    app = wx.App(False)
    default_button.install(app)
    env = ui_probe.build_world(Path(tempfile.mkdtemp(prefix="tcp-model-keys-")), formatted_view=False)
    frame = ui_probe.build_frame(env)
    frame.Show()
    dialog = NewSessionDialog(frame, str(env["folders"]["Scratch"]), feedback=frame._feedback)
    dialog.message.SetValue("Keyboard test draft")
    samples = []
    timer = wx.Timer(frame)

    def sample(_event=None):
        focus = wx.Window.FindFocus()
        if not focus:
            return
        current = {"class": type(focus).__name__, "name": focus.GetName(),
                   "label": focus.GetLabel() if not isinstance(focus, wx.TextCtrl) else "",
                   "model": dialog._model_id(), "draft": dialog.message.GetValue()}
        if not samples or any(samples[-1].get(k) != v for k, v in current.items()):
            samples.append({"time": time.time(), **current})
            args.out.write_text(json.dumps(samples, indent=2), encoding="utf-8")
    frame.Bind(wx.EVT_TIMER, sample, timer)
    timer.Start(100)
    try:
        dialog.ShowModal()
        sample()
    finally:
        timer.Stop()
        dialog.Destroy()
        ui_probe.close_frame(frame)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
