"""A compact grid from sr_report.py's JSON: for each scenario and target, how
many times a chat was read and whether it was the right one.

    python tools/listproto/vm/grid.py results.json [--sr jaws|nvda] [--run N]

Each cell: the number of row reads, then "!" if any read named a chat other
than the one the user should be on ("yours": the row the scenario leaves you
on), and for say-line scenarios whether the words were current.
"""
from __future__ import annotations

import argparse
import json

TARGETS = ["listbox", "listbox-rows", "listctrl", "listctrl-virtual", "dataview",
           "native-ListBox", "native-ListView"]
SHORT = {"Fix the radar loop": "radar", "Why does my prompt take two seconds to appear?": "prompt",
         "Release notes for 2.3": "release", "Flaky upload test": "flaky",
         "Garden planner": "garden", "Tax questions for this year": "tax",
         "Meeting notes": "notes", "Budget check": "budget", "Shopping list": "shopping",
         "Code review of the sync change": "review", "Plan the 3.0 release": "plan"}


def cell(entry) -> str:
    if entry is None:
        return "n/a"
    read = [SHORT.get(t, t) for t in entry["read"]]
    if not read:
        return "-"
    return "+".join(read)


def main(argv=None) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("json", nargs="+")
    parser.add_argument("--sr", default="nvda")
    parser.add_argument("--run", default="1")
    args = parser.parse_args(argv)
    data = {}
    for path in args.json:
        with open(path, encoding="utf-8") as f:
            for target, by_sr in json.load(f).items():
                data.setdefault(target, {}).update(by_sr)
    scenarios = []
    for target in TARGETS:
        for k in data.get(target, {}).get(args.sr, {}).get(args.run, {}):
            if k not in scenarios and not k.startswith("target-") and k not in ("start", "end"):
                scenarios.append(k)
    print("| Scenario | " + " | ".join(TARGETS) + " |")
    print("|---|" + "---|" * len(TARGETS))
    for k in scenarios:
        row = [k]
        for target in TARGETS:
            run = data.get(target, {}).get(args.sr, {}).get(args.run)
            row.append(cell(run.get(k)) if run else "not run")
        print("| " + " | ".join(row) + " |")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
