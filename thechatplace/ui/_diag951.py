"""TEMPORARY diagnostics for #951, to be removed before merge: every accessibility event this
process sends around the Sound Tutorial's opening, and what its list answers to accFocus, printed
to stdout (the NVDA job keeps it as app<n>.log)."""
import ctypes
import datetime
import os
import sys
from ctypes import wintypes

import wx

ACTIVE = sys.platform == "win32"
_hook = None
_proc = None
NAMES = {0x8005: "FOCUS", 0x8006: "SELECTION", 0x8002: "SHOW", 0x8003: "HIDE",
         0x0003: "FOREGROUND", 0x0004: "MENUSTART", 0x0005: "MENUEND",
         0x0006: "POPUPSTART", 0x0007: "POPUPEND", 0x800A: "STATE", 0x800C: "NAME",
         0x8000: "CREATE"}


def say(text: str) -> None:
    if not ACTIVE:
        return
    now = datetime.datetime.now().strftime("%H:%M:%S.%f")[:-3]
    print(f"diag951 {now} {text}", flush=True)


def describe(hwnd) -> str:
    buf = ctypes.create_unicode_buffer(64)
    ctypes.windll.user32.GetClassNameW(wintypes.HWND(hwnd), buf, 64)
    text = ctypes.create_unicode_buffer(40)
    ctypes.windll.user32.GetWindowTextW(wintypes.HWND(hwnd), text, 40)
    return f"{hwnd:#x} {buf.value} '{text.value}'"


def focus_now() -> str:
    if not ACTIVE:
        return ""
    w = wx.Window.FindFocus()
    win32 = ctypes.windll.user32.GetFocus()
    return f"wxfocus={type(w).__name__ if w else None}:{w.GetName() if w else ''} win32focus={win32:#x}"


def start() -> None:
    global _hook, _proc
    if not ACTIVE or _hook:
        return
    user32 = ctypes.WinDLL("user32")
    proc_type = ctypes.WINFUNCTYPE(None, wintypes.HANDLE, wintypes.DWORD, wintypes.HWND,
                                   wintypes.LONG, wintypes.LONG, wintypes.DWORD, wintypes.DWORD)
    user32.SetWinEventHook.restype = wintypes.HANDLE
    user32.SetWinEventHook.argtypes = [wintypes.DWORD, wintypes.DWORD, wintypes.HMODULE,
                                       proc_type, wintypes.DWORD, wintypes.DWORD, wintypes.DWORD]

    @proc_type
    def proc(_h, event, hwnd, obj, child, _thread, _when):
        if event in NAMES and hwnd and (event < 0x8000 or obj in (-4, 0)):
            try:
                say(f"event {NAMES[event]} obj={obj} child={child} on {describe(hwnd)} | {focus_now()}")
            except Exception as exc:  # noqa: BLE001
                say(f"event error {exc}")
    _proc = proc
    _hook = user32.SetWinEventHook(0x0003, 0x800C, None, proc, os.getpid(), 0, 0)
    say(f"hook {_hook}")
