"""Compare two builds' exported schemas for everything the app uses.

When the agent updates itself, the app's schema pin refuses the new build
(Muse Code 1.4.25 to 1.4.28, December 2026). Before adding the new build to
the verified list, compare its schema with the last checked one: every
method, notification and server request the app uses, and every definition
they reach. Additions are usually fine; look hard at anything REMOVED, a
type or enum that changed, a field that became required, and a definition
the app reads that moved to another one.

Export each build's schema first, both surfaces if the agent has them
(Muse: `muse schema generate-json-schema --out DIR [--experimental]`), into
folders outside the repo.

Usage (outside the repo; read-only):

    python -I schema_diff.py OLD_SCHEMA.json NEW_SCHEMA.json USED.json

USED.json lists what the app uses, by the schema's own section names:

    {"methods": ["session/list", "session/read", "turn/start"],
     "notifications": ["account/changed"],
     "requests": ["approval/request", "userInput/request"]}

Build it from the connections' allowlists (Muse: `HistoryConnection.METHODS`,
`ExecutionConnection.METHODS`, the account connection's) plus `initialize`.
Run it once per surface (stable, experimental). A clean diff is necessary,
not sufficient: then check the new build natively through the app's own code
(README.md, "When the agent updates itself").

If the agent's schema has another shape, change `SECTIONS` and `load()`.
"""
import json
import sys

SECTIONS = ("methods", "notifications", "requests")
#: Keys that only document; a change in them changes nothing on the wire.
PROSE = ("description", "title", "examples", "x-msp-docs")


def load(path):
    with open(path, encoding="utf-8") as handle:
        return json.load(handle)


def refs(node, out):
    if isinstance(node, dict):
        ref = node.get("$ref")
        if isinstance(ref, str):
            out.add(ref.split("/")[-1])
        for value in node.values():
            refs(value, out)
    elif isinstance(node, list):
        for value in node:
            refs(value, out)


def closure(schema, entries):
    """Every definition the entries reach, through any depth of $ref."""
    defs, seen, todo = schema.get("$defs", {}), set(), set()
    for entry in entries:
        refs(entry, todo)
    while todo:
        name = todo.pop()
        if name in seen or name not in defs:
            continue
        seen.add(name)
        refs(defs[name], todo)
    return seen


def describe(old, new, path=""):
    """Structural differences between two schema nodes, one line each."""
    out = []
    if type(old) is not type(new):
        return [f"{path}: {json.dumps(old)[:120]} -> {json.dumps(new)[:120]}"]
    if isinstance(old, dict):
        for key in sorted(set(old) | set(new)):
            if key in PROSE:
                continue
            if key not in old:
                out.append(f"{path}/{key}: ADDED {json.dumps(new[key])[:160]}")
            elif key not in new:
                out.append(f"{path}/{key}: REMOVED {json.dumps(old[key])[:160]}")
            else:
                out += describe(old[key], new[key], f"{path}/{key}")
    elif isinstance(old, list):
        if all(not isinstance(x, (dict, list)) for x in old + new):
            if old != new:
                added = [x for x in new if x not in old]
                removed = [x for x in old if x not in new]
                out.append(f"{path}: +{added} -{removed}" if added or removed else f"{path}: reordered")
        elif len(old) != len(new):
            out.append(f"{path}: {len(old)} -> {len(new)} items")
        else:
            for i, (a, b) in enumerate(zip(old, new)):
                out += describe(a, b, f"{path}[{i}]")
    elif old != new:
        out.append(f"{path}: {old!r} -> {new!r}")
    return out


def main(old_path, new_path, used_path):
    old, new, used = load(old_path), load(new_path), load(used_path)
    for section in SECTIONS:
        a, b = set(old.get(section, {})), set(new.get(section, {}))
        if a - b or b - a:
            print(f"{section}: added {sorted(b - a)} removed {sorted(a - b)}")
    print("capabilities:", describe(old.get("capabilities"), new.get("capabilities"), "capabilities") or "same")
    entries_old, entries_new = [], []
    for section in SECTIONS:
        for name in sorted(used.get(section, ())):
            e_old, e_new = old.get(section, {}).get(name), new.get(section, {}).get(name)
            if e_old is None and e_new is None:
                continue
            if (e_old is None) != (e_new is None):
                print(f"USED {section} {name}: {'only in new' if e_old is None else 'GONE in new'}")
                continue
            for line in describe(e_old, e_new, f"{section}/{name}"):
                print("USED ENTRY", line)
            entries_old.append(e_old)
            entries_new.append(e_new)
    reach_old, reach_new = closure(old, entries_old), closure(new, entries_new)
    print(f"definitions reached: {len(reach_old)} -> {len(reach_new)}")
    for name in sorted(reach_new - reach_old):
        print("DEF NEW", name, json.dumps(new["$defs"][name])[:300])
    for name in sorted(reach_old - reach_new):
        print("DEF NO LONGER REACHED", name)
    for name in sorted(reach_old & reach_new):
        for line in describe(old["$defs"][name], new["$defs"][name], name):
            print("DEF", line)


if __name__ == "__main__":
    if len(sys.argv) != 4:
        sys.exit(__doc__)
    main(*sys.argv[1:])
