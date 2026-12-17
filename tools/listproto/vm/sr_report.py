"""What JAWS and NVDA said for each scenario on each target, from a VM run
(``batch.ps1``): NVDA's speech per step from ``drive.ps1``'s report, and
JAWS's Speech History split at the scenario marks ``drive.ps1`` speaks
through JAWS's API.

    python tools/listproto/vm/sr_report.py OUT_FOLDER [--json results.json]

For each scenario it lists which chats were read, in order, so a row read
twice, a neighbour read, or nothing read stands out.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import sys
from collections import OrderedDict

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
import scenarios as sc  # noqa: E402

TITLES = [c[1] for c in sc.CHATS + sc.NEW_CHATS] + ["Meeting notes"]
_MARK = re.compile(r"^\[\d+\] MARK (\S+)")
_SAID = re.compile(r"^\s+said: (.*)$")


def _read(path: str) -> str:
    """A report as PowerShell wrote it: UTF-16 with a BOM (``*>``), or UTF-8."""
    data = open(path, "rb").read()
    if data[:2] in (bytes([0xFF, 0xFE]), bytes([0xFE, 0xFF])):
        return data.decode("utf-16")
    return data.decode("utf-8-sig", "replace")


#: NVDA's log has its speech commands around the words; only the words matter here.
_NOISE = re.compile(r"LangChangeCommand \('[^']*'\),?\s*|,?\s*CancellableSpeech \(still valid\)|"
                    r"CharacterModeCommand\((True|False)\),?\s*")


def _words(said: str) -> str:
    return " ".join(part.strip(" '") for part in _NOISE.sub("", said).split("', '"))


def nvda_scenarios(text: str) -> "OrderedDict[str, list]":
    out, current = OrderedDict(), None
    for line in text.splitlines():
        mark = _MARK.match(line)
        if mark:
            current = mark.group(1)
            out.setdefault(current, [])
            continue
        said = _SAID.match(line)
        if said and current is not None:
            out[current].append(_words(said.group(1).strip()))
    return out


def jaws_scenarios(text: str, target: str) -> "OrderedDict[str, list]":
    lines = [l.strip() for l in text.splitlines() if l.strip()]
    start = max((i for i, l in enumerate(lines) if l == f"MARK target-{target}"), default=None)
    out, current = OrderedDict(), None
    if start is None:
        return out
    for line in lines[start + 1:]:
        if line.startswith("MARK target-"):
            break  # the next target's part
        if line.startswith("MARK "):
            current = line[5:]
            out.setdefault(current, [])
        elif current is not None:
            out[current].append(line)
    return out


def chats_read(utterances) -> list:
    """The chat titles in what was said, in order: each utterance names at
    most one row (the first title in it)."""
    read = []
    for said in utterances:
        found = [(said.find(t), t) for t in TITLES if t in said]
        if found:
            read.append(min(found)[1])
    return read


def short(title: str) -> str:
    return title.split()[0] if title else title


def main(argv=None) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("folder")
    parser.add_argument("--json")
    args = parser.parse_args(argv)
    results = {}
    # JAWS: every capture of a run, as Speech History read after one target can
    # lag behind it; each target's part is taken from whichever capture has it whole.
    captures = {}
    for name in sorted(os.listdir(args.folder)):
        m = re.match(r"jaws-(\d+)-.+\.jaws-full\.txt$", name)
        if m:
            captures.setdefault(m.group(1), []).append(_read(os.path.join(args.folder, name)))
    for name in sorted(os.listdir(args.folder)):
        m = re.match(r"(nvda|jaws)-(\d+)-(.+?)(\.jaws-full)?\.txt$", name)
        if not m:
            continue
        sr, run, target, jaws_file = m.groups()
        text = _read(os.path.join(args.folder, name))
        if sr == "nvda" and not jaws_file:
            scen = nvda_scenarios(text)
        elif sr == "jaws" and not jaws_file and not target.startswith("zz-"):
            scen = max((jaws_scenarios(t, target) for t in captures.get(run, [])),
                       key=lambda s: (s.get("end") is not None, len(s)), default={})
        else:
            continue
        results.setdefault(target, {}).setdefault(sr, {})[run] = {
            k: {"said": v, "read": chats_read(v)} for k, v in scen.items()}
    if args.json:
        with open(args.json, "w", encoding="utf-8") as f:
            json.dump(results, f, indent=1)
    for target, by_sr in results.items():
        print(f"## {target}")
        for sr, runs in by_sr.items():
            for run, scen in sorted(runs.items()):
                print(f"### {sr} run {run}")
                for k, v in scen.items():
                    print(f"- {k}: {', '.join(v['read']) or '(no row)'}  [{' / '.join(v['said'])[:200]}]")
    return 0


if __name__ == "__main__":
    sys.exit(main())
