"""Throwaway: one walk through the two main lists with real keys, writing down
all NVDA or JAWS says, to compare before and after rows are drawn."""
import json, os, sys, tempfile, time
from pathlib import Path
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import nvda_speech as speech
from orca_speech import Step

def S(name, keys=(), trigger="", **k):
    return Step(name, list(keys), trigger=trigger, after_trigger=bool(trigger), **k)

STEPS = [S("start"), S("world", trigger="rows-world"),
    S("list: home", ["ctrl+1", "Home"])] + [S(f"list: {k} {n}", [k]) for n, k in enumerate(
        ["Down", "Down", "Down", "Next", "Next", "Prior", "Up", "End", "Prior", "Home", "Next", "hold:Next", "hold:Prior", "Home"])] + [
    S("list: say line", ["insert+Up"]),
    S("list: letter w", ["w"]), S("list: letter w again", ["w"]),
    S("on the long chat", trigger="rows-on-long"),
    S("open it", ["Return"])] + [S(f"messages: {k} {n}", [k]) for n, k in enumerate(
        ["Up", "Up", "Prior", "Prior", "Prior", "Next", "Home", "Up", "Down", "Next", "Next", "shift+Next", "End", "Down", "Prior", "hold:Prior", "End"])] + [
    S("messages: say line", ["insert+Up"]),
    S("the last reply grows under you", trigger="reply-grows"),
    S("Up from it", ["Up"]), S("Down to it", ["Down"]),
    S("as it was", trigger="reply-as-it-was")] + [S(f"tab {n}", ["Tab"]) for n in range(9)] + [
    S(f"shift tab {n}", ["shift+Tab"]) for n in range(9)] + [
    S("alt+l", ["alt+l"]), S("alt+m", ["alt+m"]), S("alt+y", ["alt+y"]), S("ctrl+1", ["ctrl+1"]),
    S("express on", ["ctrl+1", "Home"], "express-on"), S("open express", ["Return"])] + [
    S(f"express: {k} {n}", [k]) for n, k in enumerate(["Down", "Down", "Next", "Prior", "End", "Home"])] + [
    S("express off", trigger="express-off"),
    S("topics", trigger="topics")] + [S(f"topics: {k} {n}", [k]) for n, k in enumerate(["Home", "Down", "Down", "End"])]

if os.environ.get("WALK") == "holds":
    STEPS = [S("start"), S("world", trigger="rows-world"), S("home", ["ctrl+1", "Home"])]
    for n in range(6):
        STEPS += [S(f"hold down {n}", ["hold:Next"]), S(f"hold up {n}", ["hold:Prior"])]
    for n in range(6):
        STEPS += [S(f"list shift down {n}", ["shift+Next"]), S(f"list shift up {n}", ["shift+Prior"])]
    STEPS += [S("on the long chat", trigger="rows-on-long"), S("open it", ["Return"])]
    for n in range(6):
        STEPS += [S(f"messages, hold up {n}", ["hold:Prior"]), S(f"messages, hold down {n}", ["hold:Next"])]
    STEPS += [S("messages home", ["Home"])]
    for n in range(5):
        STEPS += [S(f"messages shift down {n}", ["shift+Next"])]
    for n in range(5):
        STEPS += [S(f"messages shift up {n}", ["shift+Prior"])]

if os.environ.get("WALK") == "singles":
    STEPS = [S("start"), S("world", trigger="rows-world"), S("home", ["ctrl+1", "Home"])]
    for n in range(30):
        STEPS += [S(f"page down {n}", ["Next"]), S(f"home {n}", ["Home"], "rows-where")]

class JawsLog(speech.NvdaLog):
    def since_mark(self):
        if not self.path.exists():
            return []
        with self.path.open("rb") as log:
            log.seek(self.offset)
            text = log.read().decode("utf-16-le", "replace").lstrip("\ufeff")
        lines = (" ".join(line.split()) for line in text.splitlines())
        return [line for line in lines if line and not line.startswith("===")]

def main():
    if not os.environ.get("GITHUB_ACTIONS"):
        raise SystemExit("Only on a hosted runner")
    reader = sys.argv[1]
    print(speech.desktop(), flush=True)
    work = Path(tempfile.mkdtemp(prefix="walk-"))
    if reader == "jaws":
        speech.SETTLE, speech.BEFORE_KEYS = 1.5, 0.8
        log = JawsLog(Path(os.environ["LOCALAPPDATA"]) / "JAWS Speech Log" / f"{time.strftime('%Y-%m-%d')}.txt")
    else:
        path = work / "nvda.log"
        speech.start_nvda(path)
        log = speech.NvdaLog(path)
    results = speech.run_once(log, STEPS, True, work / "world", work / "app.log")
    for r in results:
        print("WALK " + json.dumps([r["step"], r["spoken"], r["app_in_front"]]), flush=True)
    print((work / "app.log").read_text(errors="replace")[-9000:])
main()
