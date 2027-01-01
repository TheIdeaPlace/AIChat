"""A one-off trial (never merged): the first of tools/nvda_speech.py's steps, heard with JAWS.

    python tools/jaws_trial.py --steps 60

JAWS is already running with the JAWS Speech Log installed (tools/jaws_trial.ps1), which appends what JAWS
says to one text file a day. Everything else is nvda_speech.py's: the same app on made-up sessions, the same
keys, and the same expectations, which were written for NVDA, so a step that fails here may only be worded
differently.
"""
from __future__ import annotations

import argparse
import os
import sys
import tempfile
import time
from pathlib import Path
from typing import List

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import nvda_speech as speech  # noqa: E402


class JawsLog(speech.NvdaLog):
    def since_mark(self) -> List[str]:
        if not self.path.exists():
            return []
        with self.path.open("rb") as log:
            log.seek(self.offset)
            text = log.read().decode("utf-16-le", "replace").lstrip("\ufeff")
        lines = (" ".join(line.split()) for line in text.splitlines())
        return [line for line in lines if line and not line.startswith("===")]


def pick(every):
    names = [step.name for step in every]

    def part(first, last):
        if first not in names or last not in names:
            print(f"not here: {first} to {last}", flush=True)
            return []
        return every[names.index(first):names.index(last) + 1]
    return (part(names[0], "retry closed, back in the messages")
            + part("Your message", "and back up again")
            + part("Muse Code sign-in", "Muse Unrestricted declined, back in the messages")
            + part("Express on, back to the session list", "Express off")
            + part("a queued Codex message", names[-1]))


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--steps", type=int, default=60)
    args = parser.parse_args()
    if not os.environ.get("GITHUB_ACTIONS"):
        raise SystemExit("Only on a hosted runner: it presses real keys.")
    # The speech log is written five times a second, not at once.
    speech.SETTLE, speech.BEFORE_KEYS = 1.5, 0.8
    print(speech.desktop(), flush=True)
    path = Path(os.environ["LOCALAPPDATA"]) / "JAWS Speech Log" / f"{time.strftime('%Y-%m-%d')}.txt"
    work = Path(tempfile.mkdtemp(prefix="tcp-jaws-"))
    began = time.time()
    every = speech.steps()
    chosen = pick(every)
    results = []
    for n in range(2):
        print(f"== Run {n + 1} ==", flush=True)
        results += speech.run_once(JawsLog(path), chosen, False, work / f"world{n}", work / "app.log")
    passed = sum(r["passed"] for r in results)
    heard = sum(bool(r["spoken"]) for r in results)
    print(f"\n{passed} of {len(results)} steps passed with NVDA's expectations; JAWS spoke in {heard}; "
          f"{time.time() - began:.0f}s.")
    for i, r in enumerate(results):
        i %= len(chosen)
        if not r["passed"]:
            print(f"step {i + 1} {r['step']}: {speech.why(r)}\n    heard: {' | '.join(r['spoken'])}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
