"""Throwaway (#1028), never merged: what's on screen while NVDA says nothing at Add Folder's picker."""
import ctypes, os, sys, tempfile, threading, time
from ctypes import wintypes
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
import nvda_speech as speech  # noqa: E402

user32 = ctypes.WinDLL("user32")


class GUI(ctypes.Structure):
    _fields_ = [("cbSize", wintypes.DWORD), ("flags", wintypes.DWORD)] + [
        (n, wintypes.HWND) for n in ("active", "focus", "capture", "menu", "move", "caret")] + [
        ("rc", wintypes.RECT)]


def name(h):
    if not h:
        return "-"
    c = ctypes.create_unicode_buffer(128)
    user32.GetClassNameW(h, c, 128)
    return f"{c.value}:{speech.window_text(h)[:50]!r}"


def now():
    fg = user32.GetForegroundWindow()
    info = GUI(cbSize=ctypes.sizeof(GUI))
    tid = user32.GetWindowThreadProcessId(fg, None) if fg else 0
    user32.GetGUIThreadInfo(tid, ctypes.byref(info))
    return f"front {name(fg)} | focus {name(info.focus)}"


class Watch(threading.Thread):
    def __init__(self):
        super().__init__(daemon=True)
        self.seen, self.key, self.on = [], 0.0, True

    def run(self):
        last = None
        while self.on:
            s = now()
            if s != last:
                self.seen.append((time.time(), s))
                last = s
            time.sleep(0.02)


def main():
    log_path = Path(tempfile.mkdtemp()) / "nvda.log"
    speech.start_nvda(log_path)
    log = speech.NvdaLog(log_path)
    every = speech.steps()
    names = [s.name for s in every]
    a, b = names.index("Chat Options"), names.index("picker closed, back on Add Folder")
    steps = every[:3] + every[a:b + 1] + every[b - 1:b + 1] * 2
    watch = Watch()
    watch.start()
    keys = []
    real = speech.press

    def press(k):
        keys.append((time.time(), list(k), log.size()))
        real(k)
    speech.press = press
    work = Path(tempfile.mkdtemp())
    for n in range(int(sys.argv[1])):
        print(f"== Run {n + 1}", flush=True)
        keys.clear()
        watch.seen.clear()
        results = speech.run_once(log, steps, False, work / f"w{n}", work / f"app{n}.log")
        time.sleep(0.3)
        pressed = [k for k in keys]
        for i, r in enumerate(results):
            if r["step"] != "Add Folder's picker":
                continue
            t0, _k, at = pressed[i]
            t1 = pressed[i + 1][0] if i + 1 < len(pressed) else t0 + 20
            print(f"-- picker, run {n + 1}, step {i + 1}: {'ok' if r['passed'] else 'MISSED'} after {r['seconds']}s, said {r['spoken']}")
            for t, s in list(watch.seen):
                if t0 - 0.1 <= t <= t1 + 1:
                    print(f"   {t - t0:+7.2f} {s}")
            if not r["passed"]:
                end = pressed[i + 1][2] if i + 1 < len(pressed) else log.size()
                print("   NVDA's log:\n" + log_path.read_bytes()[at:end].decode("utf-8", "replace")[-5000:])
        print(flush=True)
    watch.on = False
    speech.stop_nvda()


main()
