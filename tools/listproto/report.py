"""The comparison tables in dev-notes/list-control.md, from the measurements
CI keeps (the listproto-Windows, -macOS and -Linux artifacts).

    python tools/listproto/report.py FOLDER     # FOLDER holds the downloaded artifacts

Windows: for each step, the focus reports on rows (F), selection reports (S),
name changes (N), whether the list itself got a focus report (L), and whether
the object the last focus report points at, asked afterwards, is your row as
it is now (say-line: ok, stale, wrong row, or - when there was no report).
"""
from __future__ import annotations

import json
import os
import sys

STEPS = ["arrive", "load", "add-above", "remove-above", "status", "stream", "announced",
         "leave-held", "filter", "sort", "description", "below", "dialog", "yours-goes"]
ORDER = ["listbox", "listbox-rows", "listctrl", "listctrl-virtual", "dataview"]


def _load(folder, platform, backing):
    for root, _dirs, files in os.walk(folder):
        name = f"{platform}-{backing}.json"
        if name in files:
            with open(os.path.join(root, name), encoding="utf-8") as f:
                return json.load(f)
    return None


def windows_cell(step):
    events = step.get("events", [])
    count = lambda kind: sum(1 for e in events if e.startswith(kind + ":") and not e.endswith(":0"))
    focus, selection, names = count("focus"), count("selection"), count("name")
    listed = any(e == "focus:0" for e in events)
    say = step.get("say_line")
    # Your row as last given (wanted_text), not as shown: a held row's shown
    # text is out of date, which say-line should not give.
    now = step.get("wanted_text") or step.get("focused_text")
    if say is None:
        verdict = "-"
    elif say == now:
        verdict = "ok"
    elif now and say.split(",")[0] == now.split(",")[0]:
        verdict = "stale"
    else:
        verdict = "WRONG"
    parts = [f"F{focus}"]
    if selection:
        parts.append(f"S{selection}")
    if names:
        parts.append(f"N{names}")
    if listed:
        parts.append("L")
    return " ".join(parts) + f", {verdict}"


def table(folder):
    lines = ["| Step | " + " | ".join(ORDER) + " |", "|---|" + "---|" * len(ORDER)]
    data = {b: _load(folder, "windows", b) for b in ORDER}
    for step in STEPS:
        row = [step]
        for backing in ORDER:
            steps = {s["step"]: s for s in (data[backing] or [])}
            row.append(windows_cell(steps[step]) if step in steps else "n/a")
        lines.append("| " + " | ".join(row) + " |")
    return "\n".join(lines)


def orca_table(folder):
    path = None
    for root, _dirs, files in os.walk(folder):
        if "orca.json" in files:
            path = os.path.join(root, "orca.json")
    if path is None:
        return "(no Orca run)"
    with open(path, encoding="utf-8") as f:
        data = json.load(f)
    steps = [s["step"] for s in data[ORDER[0]]]
    lines = [f"Orca {data.get('orca')}", "",
             "| Step | " + " | ".join(ORDER) + " |", "|---|" + "---|" * len(ORDER)]
    for i, step in enumerate(steps):
        row = [step]
        for backing in ORDER:
            said = data.get(backing, [])
            text = " / ".join(said[i]["said"]) if i < len(said) else "n/a"
            row.append(text.replace("|", "/")[:90] or "(nothing)")
        lines.append("| " + " | ".join(row) + " |")
    return "\n".join(lines)


def main(argv=None) -> int:
    folder = (argv or sys.argv[1:])[0]
    print("## Windows\n")
    print(table(folder))
    print("\n## Orca\n")
    print(orca_table(folder))
    return 0


if __name__ == "__main__":
    sys.exit(main())
