"""What Orca says for each scenario on each backing (Linux), with real Orca
in a desktop of its own (tools/linux_a11y_session.sh), as the app's own Orca
check does (tools/orca_speech.py, whose Orca and key helpers this uses).

    tools/linux_a11y_session.sh .venv/bin/python tools/listproto/orca_run.py --out orca.json

It records; it checks nothing. The comparison table in
dev-notes/list-control.md is made from what it records.
"""
from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import tempfile
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent.parent
sys.path.insert(0, str(ROOT / "tools"))

import orca_speech as orca  # noqa: E402

#: (step, keys, seconds to wait after them). The scenario keys act a second
#: after they're pressed; KP_Up is Orca's say current line (desktop layout).
STEPS = [
    ("arrive", ["shift+Tab", "Tab"], 2.5),
    ("down", ["Down"], 2.0),
    ("up", ["Up"], 2.0),
    ("load", ["ctrl+1"], 3.5),
    ("back-to-start", ["Home", "Down", "Down"], 2.5),
    ("add-above", ["ctrl+2"], 2.5),
    ("say-line", ["KP_Up"], 2.0),
    ("remove-above", ["ctrl+3"], 2.5),
    ("say-line", ["KP_Up"], 2.0),
    ("status", ["ctrl+4"], 2.5),
    ("say-line", ["KP_Up"], 2.0),
    ("stream", ["ctrl+5"], 4.5),
    ("say-line", ["KP_Up"], 2.0),
    ("announced", ["ctrl+6"], 2.5),
    ("filter", ["ctrl+7"], 2.5),
    ("unfilter", ["ctrl+7"], 2.5),
    ("sort", ["ctrl+8"], 2.5),
    ("unsort", ["ctrl+8"], 2.5),
    ("description", ["ctrl+9"], 2.5),
    ("below", ["ctrl+0"], 2.5),
    ("menu-return", ["alt+v", "Escape", "Escape"], 2.5),
    ("sort-by-menu", ["alt+v", "t"], 2.5),
    ("dialog", ["ctrl+d"], 2.5),
    ("dialog-closed", ["Escape"], 2.5),
    ("context-menu", ["ctrl+m"], 2.0),
    ("context-closed", ["Escape"], 2.5),
]

BACKINGS = ["listbox", "listbox-rows", "listctrl", "listctrl-virtual", "dataview"]


def run_backing(log: orca.OrcaLog, backing: str, python: str) -> list:
    app = subprocess.Popen([python, str(HERE / "app.py"), "--backing", backing],
                           stdout=subprocess.DEVNULL, stderr=subprocess.STDOUT)
    results = []
    try:
        log.mark()
        time.sleep(6.0)
        results.append({"step": "start", "said": log.since_mark()})
        for name, keys, wait in STEPS:
            log.wait_idle(timeout=5.0)
            log.mark()
            orca.press(keys)
            time.sleep(wait)
            said = [s for s in log.since_mark() if s.strip().lower() not in orca._KEY_ECHO]
            results.append({"step": name, "keys": keys, "said": said})
    finally:
        app.terminate()
        try:
            app.wait(10)
        except subprocess.TimeoutExpired:
            app.kill()
        time.sleep(1.0)
    return results


def main(argv=None) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--out", required=True)
    parser.add_argument("--keep", help="folder for Orca's debug log")
    parser.add_argument("--backing", action="append")
    args = parser.parse_args(argv)
    folder = Path(args.keep or tempfile.mkdtemp())
    folder.mkdir(parents=True, exist_ok=True)
    log_path = folder / "orca-debug.log"
    process = orca.start_orca(log_path)
    log = orca.OrcaLog(log_path)
    everything = {"orca": ".".join(map(str, orca.orca_version()))}
    try:
        for backing in args.backing or BACKINGS:
            everything[backing] = run_backing(log, backing, sys.executable)
    finally:
        process.terminate()
    with open(args.out, "w", encoding="utf-8") as f:
        json.dump(everything, f, indent=1)
    return 0


if __name__ == "__main__":
    os.environ.setdefault("GDK_BACKEND", "x11")
    sys.exit(main())
