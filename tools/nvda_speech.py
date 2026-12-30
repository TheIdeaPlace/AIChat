"""What NVDA says as you use The Chat Place (Windows), checked a key at a time.

The Windows counterpart of tools/orca_speech.py, run by CI's non-blocking
"NVDA (Windows)" job on a GitHub-hosted runner (#936), so a speech pass with
NVDA needn't wait for the test VM. It runs the same steps: orca_speech.py's
``STEPS``, every one with ``nvda=True``, each checked against
``expect_nvda``/``refuse_nvda`` where NVDA's words differ from Orca's.

    python tools/nvda_speech.py check [--repeat 3] [--json out.json] [--keep DIR] [--record]
    python tools/nvda_speech.py check --steps 2 --mismatch   the self-test: must exit 3
    python tools/nvda_speech.py desktop     what desktop this process is on

Outside CI it needs ``--here``, and only in the test VM.

It runs the app from source on the visual probe's made-up sessions, through
orca_speech.py's own ``serve`` (no real sessions, settings or claude), with
NVDA already installed (tools/nvda_ci_install.ps1) and started here with its
input/output log (``--log-level=12``), which has every utterance NVDA sends to
its synthesizer as text: "Speaking ['Session list', 'list', ...]", the same
log the sr-test rig reads in the VM. The synth is NVDA's "silence" driver, so
a runner with no sound card still logs it all. The app's own announcements
reach NVDA through its controller client, as for a user.

Keys are real keyboard input (SendInput) to whatever window has the focus.
The app's window is brought to the front once, at the start, only if Windows
didn't give it the focus as it opened (the log says so); never between
keys, which would hide the very focus bugs this is for. A step with
``reply_is`` reads the reply box's text back from the app after its keys:
typing landing there is what proves the focus was there.

A step passes when everything it expects was said, in any order, once NVDA
went quiet, nothing it refuses was, NVDA was quiet before its keys, and the
app's window is still in front. "re:" before an expectation makes it a
regular expression. Something said twice in a row fails the step unless its
``doubles_ok`` names the issue (#938) or the probe's setup that explains it.
``--repeat N`` runs the whole list N times, a fresh app each time, and fails
on any step whose pass or fail changed between runs, even if it passed once.
What's said can still differ between runs that pass: the check is what's
expected and refused, not every word.

Never on Kelly's PC: it presses keys into whatever window is in front. In
the test VM, or on a runner.
"""
from __future__ import annotations

import argparse
import ast
import ctypes
import json
import os
import re
import subprocess
import sys
import tempfile
import time
from ctypes import wintypes
from dataclasses import replace
from pathlib import Path
from typing import Dict, List, Optional

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path.insert(0, str(HERE))
import orca_speech  # noqa: E402  (its Step, STEPS and serve)
from orca_speech import Step  # noqa: E402

#: Quiet this long after a key, with all a step expects said, ends the step.
SETTLE = 1.0
#: The longest a step waits for what it expects.
STEP_TIMEOUT = 15.0
#: A step expecting nothing waits only this long for any speech to finish.
QUIET_STEP = 2.5
#: The first step waits for the app to start.
START_TIMEOUT = 60.0
#: No key until NVDA's log has been quiet this long: it has said what the
#: last step's events made it say, as anyone would have heard by then.
BEFORE_KEYS = 0.4
NVDA_EXE = Path(os.environ.get("ProgramFiles", r"C:\Program Files")) / "NVDA" / "nvda.exe"


def steps() -> List[Step]:
    """The steps NVDA runs, in order."""
    return [s for s in orca_speech.STEPS if s.nvda]


#: Orca's words for a role, as NVDA says them, for the steps written for Orca.
ROLE_WORDS = {"push button": "button"}


def _in_nvda_words(text: str) -> str:
    for orca, nvda in ROLE_WORDS.items():
        text = re.sub(re.escape(orca), nvda, text, flags=re.I)
    return text


def expected(step: Step) -> List[str]:
    """What NVDA must say for ``step``: its own list if it has one, else
    what Orca must say, in NVDA's role words, plus the app's announcements
    (Orca 50's extras are Orca's own)."""
    if step.expect_nvda is not None:
        return list(step.expect_nvda)
    return [_in_nvda_words(e) for e in step.expect] + list(step.expect_dbus)


def refused(step: Step) -> List[str]:
    if step.refuse_nvda is not None:
        return list(step.refuse_nvda)
    return [_in_nvda_words(r) for r in step.refuse]


def keys(step: Step) -> List[str]:
    return list(step.keys_nvda if step.keys_nvda is not None else step.keys)


# -- keys -----------------------------------------------------------------------------------

MODIFIERS = {"ctrl": 0x11, "control": 0x11, "shift": 0x10, "alt": 0x12, "super": 0x5B}
#: xdotool's key names (orca_speech.py's steps) as virtual keys.
NAMED = {"return": 0x0D, "enter": 0x0D, "tab": 0x09, "escape": 0x1B, "space": 0x20,
         "backspace": 0x08, "delete": 0x2E, "insert": 0x2D, "home": 0x24, "end": 0x23,
         "prior": 0x21, "next": 0x22, "page_up": 0x21, "page_down": 0x22,
         "left": 0x25, "up": 0x26, "right": 0x27, "down": 0x28, "comma": 0xBC,
         "period": 0xBE, "apps": 0x5D, "menu": 0x5D}
NAMED.update({f"f{n}": 0x6F + n for n in range(1, 13)})
#: Keys Windows sends with the extended flag (the arrows' own block and so on).
EXTENDED = {0x2E, 0x2D, 0x24, 0x23, 0x21, 0x22, 0x25, 0x26, 0x27, 0x28, 0x5B, 0x5D}
#: A held key's repeats, as a keyboard sends them: after half a second, about
#: 30 a second. SendInput's own key-down doesn't repeat.
HOLD_SECONDS, REPEAT_DELAY, REPEAT_EVERY = 1.2, 0.5, 0.033


def vk(name: str) -> int:
    """The virtual key for one of xdotool's key names."""
    low = name.lower()
    if low in MODIFIERS:
        return MODIFIERS[low]
    if low in NAMED:
        return NAMED[low]
    if len(name) == 1 and name.isascii() and name.isalnum():
        return ord(name.upper())
    raise ValueError(f"No virtual key for {name!r}")


def chord(key: str) -> List[int]:
    """A step's key ("ctrl+shift+v", "hold:ctrl+4") as its virtual keys,
    modifiers first."""
    if key.startswith("hold:"):
        key = key[len("hold:"):]
    return [vk(part) for part in key.split("+")]


user32 = ctypes.WinDLL("user32", use_last_error=True) if sys.platform == "win32" else None
kernel32 = ctypes.WinDLL("kernel32", use_last_error=True) if sys.platform == "win32" else None
ULONG_PTR = ctypes.c_size_t


class KEYBDINPUT(ctypes.Structure):
    _fields_ = [("wVk", wintypes.WORD), ("wScan", wintypes.WORD), ("dwFlags", wintypes.DWORD),
                ("time", wintypes.DWORD), ("dwExtraInfo", ULONG_PTR)]


class MOUSEINPUT(ctypes.Structure):
    _fields_ = [("dx", wintypes.LONG), ("dy", wintypes.LONG), ("mouseData", wintypes.DWORD),
                ("dwFlags", wintypes.DWORD), ("time", wintypes.DWORD),
                ("dwExtraInfo", ULONG_PTR)]


class _INPUTUNION(ctypes.Union):
    _fields_ = [("ki", KEYBDINPUT), ("mi", MOUSEINPUT)]


class INPUT(ctypes.Structure):
    _fields_ = [("type", wintypes.DWORD), ("u", _INPUTUNION)]


KEYEVENTF_EXTENDEDKEY, KEYEVENTF_KEYUP = 0x1, 0x2


def _event(code: int, up: bool) -> INPUT:
    flags = (KEYEVENTF_KEYUP if up else 0) | (KEYEVENTF_EXTENDEDKEY if code in EXTENDED else 0)
    scan = user32.MapVirtualKeyW(code, 0)
    return INPUT(type=1, u=_INPUTUNION(ki=KEYBDINPUT(code, scan, flags, 0, 0)))


def _send(events: List[INPUT], what: str) -> None:
    array = (INPUT * len(events))(*events)
    sent = user32.SendInput(len(events), array, ctypes.sizeof(INPUT))
    if sent != len(events):
        raise SystemExit(f"SendInput sent {sent} of {len(events)} events for {what!r} "
                         f"(error {ctypes.get_last_error()}): is there an input desktop?")


def press(keys: List[str]) -> None:
    for key in keys:
        codes = chord(key)
        if key.startswith("hold:"):
            *mods, main = codes
            _send([_event(c, False) for c in mods] + [_event(main, False)], key)
            time.sleep(REPEAT_DELAY)
            end = time.time() + HOLD_SECONDS - REPEAT_DELAY
            while time.time() < end:
                _send([_event(main, False)], key)
                time.sleep(REPEAT_EVERY)
            _send([_event(main, True)] + [_event(c, True) for c in reversed(mods)], key)
        else:
            _send([_event(c, False) for c in codes] + [_event(c, True) for c in reversed(codes)],
                  key)
        time.sleep(0.3)


# -- windows --------------------------------------------------------------------------------

def foreground_pid() -> int:
    hwnd = user32.GetForegroundWindow()
    pid = wintypes.DWORD()
    user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
    return pid.value


def window_text(hwnd) -> str:
    buf = ctypes.create_unicode_buffer(512)
    user32.GetWindowTextW(hwnd, buf, 512)
    return buf.value


def app_window(pid: int) -> int:
    """The app's visible main window, or 0."""
    found = []
    proc = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)

    def each(hwnd, _):
        owner = wintypes.DWORD()
        user32.GetWindowThreadProcessId(hwnd, ctypes.byref(owner))
        if owner.value == pid and user32.IsWindowVisible(hwnd) and \
                "The Chat Place" in window_text(hwnd):
            found.append(hwnd)
        return True
    user32.EnumWindows(proc(each), 0)
    return found[0] if found else 0


def bring_forward_once(hwnd) -> None:
    """The one time the window may be brought to the front: Windows'
    foreground lock lets a process do it just after it has sent a key."""
    _send([_event(0x12, False), _event(0x12, True)], "alt")
    user32.SetForegroundWindow(hwnd)


def desktop() -> Dict[str, object]:
    """What kind of desktop this process is on (a hosted runner's: session 2,
    input desktop "Default", 1024x768)."""
    session = wintypes.DWORD()
    kernel32.ProcessIdToSessionId(os.getpid(), ctypes.byref(session))
    name = "(none)"
    handle = user32.OpenInputDesktop(0, False, 0x0001)
    if handle:
        buf = ctypes.create_unicode_buffer(256)
        need = wintypes.DWORD()
        user32.GetUserObjectInformationW(handle, 2, buf, ctypes.sizeof(buf), ctypes.byref(need))
        name = buf.value
        user32.CloseDesktop(handle)
    fg = user32.GetForegroundWindow()
    return {"user": os.environ.get("USERNAME"), "session": session.value,
            "input_desktop": name,
            "screen": [user32.GetSystemMetrics(0), user32.GetSystemMetrics(1)],
            "foreground": window_text(fg) if fg else "(none)"}


# -- NVDA -----------------------------------------------------------------------------------

def speech_strings(seq: str) -> List[str]:
    """The spoken strings in NVDA's logged speech sequence (Python's repr of
    a list mixing strings with commands such as LangChangeCommand ('en_US')):
    only string literals at the list's own level are speech. As the sr-test
    rig's speechlog.py reads it."""
    out, depth, i, n = [], 0, 0, len(seq)
    while i < n:
        c = seq[i]
        if c in "([{":
            depth += 1
        elif c in ")]}":
            depth -= 1
        elif c in "'\"":
            j = i + 1
            while j < n and seq[j] != c:
                j += 2 if seq[j] == "\\" else 1
            literal = seq[i:j + 1]
            if depth == 1:
                try:
                    out.append(ast.literal_eval(literal))
                except (ValueError, SyntaxError):
                    out.append(literal[1:-1])
            i = j
        i += 1
    return [s for s in (" ".join(x.split()) for x in out) if s]


_SPEAKING = re.compile(r"^Speaking (\[.*\])\s*$", re.M)


def spoken_in(text: str) -> List[str]:
    """Each utterance in a stretch of NVDA's log, its strings joined."""
    said = [" ".join(speech_strings(m.group(1))) for m in _SPEAKING.finditer(text)]
    return [s for s in said if s]


class NvdaLog:
    def __init__(self, path: Path):
        self.path = path
        self.offset = 0

    def size(self) -> int:
        return self.path.stat().st_size if self.path.exists() else 0

    def mark(self) -> None:
        self.offset = self.size()

    def since_mark(self) -> List[str]:
        if not self.path.exists():
            return []
        with self.path.open("rb") as log:
            log.seek(self.offset)
            return spoken_in(log.read().decode("utf-8", "replace"))

    def wait_quiet(self, done, timeout: float) -> List[str]:
        """Speech since the mark, once ``done(speech)`` and NVDA has been
        quiet for SETTLE seconds, or at ``timeout``."""
        end = time.time() + timeout
        seen, quiet_since = [], time.time()
        while time.time() < end:
            now = self.since_mark()
            if len(now) != len(seen):
                seen, quiet_since = now, time.time()
            elif time.time() - quiet_since >= SETTLE and done(seen):
                break
            time.sleep(0.1)
        return seen

    def wait_idle(self, quiet: float = BEFORE_KEYS, timeout: float = STEP_TIMEOUT) -> bool:
        """Until the log hasn't grown for ``quiet`` seconds."""
        end, size, since = time.time() + timeout, self.size(), time.time()
        while time.time() < end:
            if time.time() - since >= quiet:
                return True
            time.sleep(0.05)
            now = self.size()
            if now != size:
                size, since = now, time.time()
        return False


def start_nvda(log_path: Path) -> None:
    if not NVDA_EXE.exists():
        raise SystemExit(f"NVDA isn't installed at {NVDA_EXE} (tools/nvda_ci_install.ps1).")
    # Installed NVDA's manifest asks for uiAccess, which CreateProcess refuses
    # (error 740, "requires elevation"); ShellExecute starts it as a user would.
    os.startfile(str(NVDA_EXE), arguments=f'--log-level=12 -f "{log_path}"')
    end = time.time() + 90
    while time.time() < end:
        if log_path.exists() and "NVDA initialized" in log_path.read_text("utf-8", "replace"):
            return
        time.sleep(0.5)
    tail = log_path.read_text("utf-8", "replace")[-3000:] if log_path.exists() else "(no log)"
    raise SystemExit(f"NVDA didn't start within 90 seconds. Its log ends:\n{tail}")


def stop_nvda() -> None:
    if NVDA_EXE.exists():
        os.startfile(str(NVDA_EXE), arguments="-q")
        time.sleep(5)


# -- the check ------------------------------------------------------------------------------

def found(needle: str, spoken: List[str]) -> bool:
    text = " ".join(" ".join(spoken).split())
    if needle.startswith("re:"):
        return re.search(needle[3:], text, re.I) is not None
    return " ".join(needle.split()).casefold() in text.casefold()


def doubled(spoken: List[str]) -> List[str]:
    """What was said again straight after itself."""
    return sorted({a for a, b in zip(spoken, spoken[1:]) if a == b})


def changed_between_runs(runs: List[dict], count: int) -> List[int]:
    """The indexes of the steps whose result wasn't the same in every run
    they ran in (names can repeat, so indexes)."""
    out = []
    for i in range(count):
        outcomes = {r["steps"][i]["passed"] for r in runs if i < len(r["steps"])}
        if len(outcomes) > 1:
            out.append(i)
    return out


#: What the self-test's last step expects, which the app never says.
NEVER_SAID = "Nothing The Chat Place ever says"
#: The self-test's exit code when the check failed on exactly that, and
#: nothing else: the job requires it, so a check that fails for another
#: reason (NVDA not starting, no window) can't pass as the self-test.
MISMATCH_CAUGHT = 3
#: A first run failing this many steps has gone wrong as a whole (a dialog
#: left open, say): the runs after it are skipped, so the report isn't lost
#: to the job's timeout.
TOO_MANY_FAILURES = 40


def mismatch_caught(runs: List[dict]) -> bool:
    """Every step but the last passed, and the last failed on NEVER_SAID
    alone, in every run."""
    for r in runs:
        *rest, last = r["steps"]
        if not all(s["passed"] for s in rest) or last["passed"]:
            return False
        if last["missing"] != [NEVER_SAID] or last["refused"] or last["app_exited"] is not None:
            return False
    return bool(runs)


def _kill(app: subprocess.Popen, pid: int) -> None:
    """The app and anything it started: from a venv, ``sys.executable`` is
    a launcher whose child is the real interpreter (and the window)."""
    for target in {app.pid, pid}:
        if target:
            subprocess.run(["taskkill", "/T", "/F", "/PID", str(target)],
                           capture_output=True)
    try:
        app.wait(10)
    except subprocess.TimeoutExpired:
        app.kill()


def run_once(log: NvdaLog, run_steps: List[Step], record: bool, world: Path,
             app_log: Path) -> List[dict]:
    log.mark()
    world.mkdir(parents=True, exist_ok=True)
    pid_file = world / "serve.pid"
    app = subprocess.Popen([sys.executable, str(Path(__file__)), "serve", "--root", str(world)],
                           cwd=str(ROOT), stdout=open(app_log, "w"), stderr=subprocess.STDOUT,
                           creationflags=0x08000000)  # CREATE_NO_WINDOW: no console to take focus
    results, pid = [], 0
    try:
        hwnd, end = 0, time.time() + START_TIMEOUT
        while not hwnd and time.time() < end and app.poll() is None:
            time.sleep(0.25)
            if not pid and pid_file.exists():
                pid = int(pid_file.read_text(encoding="utf-8") or 0)
            hwnd = app_window(pid) if pid else 0
        if not hwnd:
            raise SystemExit(f"The app's window never appeared; see {app_log}")
        time.sleep(1.0)
        forced = foreground_pid() != pid
        if forced:
            print("The app's window wasn't in front as it opened; it was brought forward "
                  "once, before the first step.", flush=True)
            bring_forward_once(hwnd)
        for index, step in enumerate(run_steps):
            expect, refuse = expected(step), refused(step)

            def done(spoken, expect=expect):
                if expect and not record:
                    return all(found(e, spoken) for e in expect)
                return True
            settled = True
            if index:
                settled = log.wait_idle() if keys(step) else True
                log.mark()
            started = time.time()
            finished = True
            if step.trigger:
                done_file = world / f"{step.trigger}.done"
                done_file.unlink(missing_ok=True)
                (world / f"{step.trigger}.trigger").write_text("", encoding="utf-8")
                t_end = time.time() + STEP_TIMEOUT
                while step.after_trigger and not done_file.exists() and time.time() < t_end:
                    time.sleep(0.1)
                finished = not step.after_trigger or done_file.exists()
                if step.after_trigger and keys(step):
                    settled = log.wait_idle() and settled
            press(keys(step))
            if index == 0:
                timeout = START_TIMEOUT
            elif expect or record:
                timeout = STEP_TIMEOUT
            else:
                timeout = QUIET_STEP
            spoken = log.wait_quiet(done, timeout=timeout)
            reply = orca_speech.read_reply(world) if step.reply_is is not None else None
            missing = [] if record else [e for e in expect if not found(e, spoken)]
            if not finished and not record:
                missing.append(orca_speech.UNFINISHED)
            said_wrong = [] if record else [r for r in refuse if found(r, spoken)]
            said_wrong += [] if record else orca_speech.not_once(step, spoken)
            if step.silent and not record:
                said_wrong += spoken  # the keys must do nothing (Alt+O, #729)
            reply_ok = record or step.reply_is is None or reply == step.reply_is
            twice = doubled(spoken)
            in_front = foreground_pid() == pid
            exited = app.poll()
            results.append({"step": step.name, "keys": keys(step), "spoken": spoken,
                            "missing": missing, "refused": said_wrong, "reply": reply,
                            "reply_expected": step.reply_is,
                            "app_in_front": in_front, "app_exited": exited,
                            "settled": settled,
                            "brought_forward_at_start": forced if index == 0 else None,
                            "doubled": twice, "doubles_ok": step.doubles_ok,
                            # Keys pressed while NVDA was still speaking, or
                            # into another window, prove nothing either way;
                            # a double read is a failure unless it's filed.
                            "passed": record or (not missing and not said_wrong and reply_ok
                                                 and exited is None and settled and in_front
                                                 and (not twice or bool(step.doubles_ok))),
                            "seconds": round(time.time() - started, 1)})
            r = results[-1]
            extra = "" if reply is None else f" [reply box: {reply!r}]"
            print(f"{index + 1}/{len(run_steps)} {'ok' if r['passed'] else 'FAIL'} "
                  f"[{r['seconds']}s{'' if in_front else ', app NOT in front'}] {step.name}: "
                  f"{' | '.join(spoken)[:240] or '(nothing)'}{extra}", flush=True)
            if exited is not None:
                # 0xC0000005 is an access violation; the job keeps a dump.
                print(f"::error::The app exited with {exited} (0x{exited & 0xFFFFFFFF:08X}) "
                      f"during {step.name!r}; the rest of this run is skipped. "
                      f"Its output is in {app_log.name}.", flush=True)
                break
    finally:
        _kill(app, pid)
    return results


def why(s: dict) -> str:
    parts = ([f"not said: {m!r}" for m in s["missing"]]
             + [f"said, and shouldn't be: {m!r}" for m in s["refused"]])
    if s["reply_expected"] is not None and s["reply"] != s["reply_expected"]:
        parts.append(f"the reply box holds {s['reply']!r}, not {s['reply_expected']!r}")
    if s["app_exited"] is not None:
        parts.append(f"the app exited with {s['app_exited']}")
    if not s["settled"]:
        parts.append("NVDA hadn't gone quiet when the keys were pressed")
    if not s["app_in_front"]:
        parts.append("the app's window wasn't in front after the keys")
    if s["doubled"] and not s["doubles_ok"]:
        parts.append(f"said twice in a row: {s['doubled']!r}")
    return "; ".join(parts)


def _write_report(path: Optional[str], info: dict, runs: List[dict], changed: List[int],
                  names: List[str]) -> None:
    if path:
        report = {"desktop": info, "runs": runs,
                  "changed_between_runs": [f"{i + 1} {names[i]}" for i in changed]}
        Path(path).write_text(json.dumps(report, indent=2), encoding="utf-8")


def check(args) -> int:
    if not (os.environ.get("GITHUB_ACTIONS") or args.here):
        raise SystemExit("This presses real keys into whatever window is in front and starts "
                         "NVDA. It runs on a CI runner, or in the test VM with --here; never "
                         "on a PC someone is using.")
    info = desktop()
    print(f"Desktop: {json.dumps(info)}", flush=True)
    work = Path(tempfile.mkdtemp(prefix="tcp-nvda-"))
    logs = Path(args.keep).resolve() if args.keep else work
    logs.mkdir(parents=True, exist_ok=True)
    log_path = logs / "nvda.log"
    began = time.time()
    start_nvda(log_path)
    print(f"NVDA started in {time.time() - began:.1f}s", flush=True)
    log = NvdaLog(log_path)
    run_steps = steps()[:args.steps] if args.steps else steps()
    if args.mismatch:
        # The check's own test: something the app never says must fail it.
        run_steps[-1] = replace(run_steps[-1], expect_nvda=[NEVER_SAID])
    names = [s.name for s in run_steps]
    runs = []
    try:
        for n in range(args.repeat):
            print(f"\n== Run {n + 1} of {args.repeat} ==", flush=True)
            run_began = time.time()
            results = run_once(log, run_steps, args.record, work / f"world{n}",
                               logs / f"app{n}.log")
            runs.append({"run": n + 1, "seconds": round(time.time() - run_began, 1),
                         "steps": results})
            # As it goes: a job that runs out of time still keeps the report.
            _write_report(args.json, info, runs, [], names)
            failures = sum(not s["passed"] for s in results)
            if n == 0 and failures >= TOO_MANY_FAILURES and not args.record:
                print(f"::error::Run 1 failed {failures} steps; the other runs are skipped.",
                      flush=True)
                break
    finally:
        stop_nvda()
    changed = changed_between_runs(runs, len(run_steps))
    failed = sum(not s["passed"] for r in runs for s in r["steps"])
    total = sum(len(r["steps"]) for r in runs)
    print(f"\n{total - failed} of {total} step runs passed over {len(runs)} runs "
          f"({', '.join(str(r['seconds']) + 's' for r in runs)}).")
    _write_report(args.json, info, runs, changed, names)
    if args.mismatch:
        caught = mismatch_caught(runs)
        print("The check failed on the wrong expectation alone, as it should." if caught else
              "::error::The self-test didn't fail on the wrong expectation alone.")
        return MISMATCH_CAUGHT if caught else 1
    if not args.record:
        for i in changed:
            print(f"::error::step {i + 1}/{len(names)} {names[i]}: its result changed "
                  "between runs")
        for r in runs:
            for i, s in enumerate(r["steps"]):
                if not s["passed"]:
                    print(f"::error::run {r['run']}, step {i + 1}/{len(names)} {s['step']}: "
                          f"{why(s)}")
    for i, name in enumerate(names):
        twice = [r["run"] for r in runs if i < len(r["steps"]) and r["steps"][i]["doubled"]
                 and r["steps"][i]["doubles_ok"]]
        if twice:
            print(f"::warning::step {i + 1} {name}: something was said twice in a row in "
                  f"run(s) {', '.join(map(str, twice))} of {len(runs)} "
                  f"({run_steps[i].doubles_ok})")
    summary = os.environ.get("GITHUB_STEP_SUMMARY")
    if summary:
        lines = ["## What NVDA said", "",
                 f"{total - failed} of {total} step runs passed over {len(runs)} runs. "
                 f"Desktop: session {info['session']}, input desktop {info['input_desktop']}, "
                 f"screen {info['screen'][0]}x{info['screen'][1]}.", ""]
        noted = [i for i in range(len(names))
                 if i in changed or any(i < len(r["steps"]) and
                                        (not r["steps"][i]["passed"] or r["steps"][i]["doubled"])
                                        for r in runs)]
        if noted:
            lines += ["Steps that failed, changed between runs, or said something twice:", "",
                      "| Step | " + " | ".join(f"Run {r['run']}" for r in runs) + " |",
                      "|---|" + "---|" * len(runs)]
            for i in noted:
                cells = [(("ok" if r["steps"][i]["passed"] else "FAIL")
                          + (" (said twice)" if r["steps"][i]["doubled"] else ""))
                         if i < len(r["steps"]) else "-" for r in runs]
                lines.append(f"| {i + 1} {names[i]} | " + " | ".join(cells) + " |")
        with open(summary, "a", encoding="utf-8") as out:
            out.write("\n".join(lines) + "\n")
    return 0 if args.record or (not failed and not changed) else 1


def serve(root: Path) -> int:
    """orca_speech.py's app, its pid written first: from a venv the process
    check starts is a launcher, and this is the one with the window."""
    root.mkdir(parents=True, exist_ok=True)
    (root / "serve.pid").write_text(str(os.getpid()), encoding="utf-8")
    return orca_speech.serve(root)




def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    sub = parser.add_subparsers(dest="command", required=True)
    s = sub.add_parser("serve", help="run the app on made-up sessions (check starts it)")
    s.add_argument("--root", required=True)
    c = sub.add_parser("check", help="run the steps against NVDA")
    c.add_argument("--record", action="store_true", help="report what was said, check nothing")
    c.add_argument("--repeat", type=int, default=1, help="run the whole list this many times")
    c.add_argument("--json", help="save every step's speech here")
    c.add_argument("--keep", help="write NVDA's log and the app's output here")
    c.add_argument("--steps", type=int, default=0, help="only the first this many steps")
    c.add_argument("--mismatch", action="store_true",
                   help="self-test: the last step expects what the app never says; exits 3 "
                        "if that alone failed, else 1")
    c.add_argument("--here", action="store_true",
                   help="run outside CI (the test VM): it presses real keys and starts NVDA")
    sub.add_parser("desktop", help="print what desktop this process is on")
    args = parser.parse_args(argv)
    if args.command == "serve":
        return serve(Path(args.root))
    if args.command == "desktop":
        print(json.dumps(desktop(), indent=2))
        return 0
    return check(args)


if __name__ == "__main__":
    sys.exit(main())
