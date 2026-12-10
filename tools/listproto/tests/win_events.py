"""What Windows tells a screen reader: the WinEvents JAWS and NVDA hook,
caught the way they catch them (a copy of PR #870's tests/win_events.py,
widened to every window of this process, since a data view reports events
on its outer window while its inner window has the keyboard). Windows only.

No event loop runs in the tests: ``measure.pump`` takes the events from
Windows' queue (they reach an out-of-context hook as messages to this thread).
"""
from __future__ import annotations

import ctypes
import os

NAMES = {0x8005: "focus", 0x8006: "selection", 0x800C: "name", 0x800A: "state",
         0x800E: "value", 0x8000: "create", 0x8001: "destroy", 0x8002: "show",
         0x8003: "hide", 0x8004: "reorder", 0x8007: "selection+", 0x8008: "selection-",
         0x8009: "within", 0x800D: "description"}


def _class_name(hwnd) -> str:
    buf = ctypes.create_unicode_buffer(256)
    ctypes.windll.user32.GetClassNameW(hwnd, buf, 256)
    return buf.value


class ProcessRecorder:
    """Every object event (0x8000 to 0x800E) Windows sends for this
    process's windows' client areas, as dicts: event, child (0 is the control
    itself, rows are 1 up), hwnd and window class."""

    def __init__(self):
        from ctypes import wintypes
        self.heard = []
        self._user32 = ctypes.WinDLL("user32")
        proc_type = ctypes.WINFUNCTYPE(None, wintypes.HANDLE, wintypes.DWORD, wintypes.HWND,
                                       wintypes.LONG, wintypes.LONG, wintypes.DWORD,
                                       wintypes.DWORD)
        self._user32.SetWinEventHook.restype = wintypes.HANDLE
        self._user32.SetWinEventHook.argtypes = [
            wintypes.DWORD, wintypes.DWORD, wintypes.HMODULE, proc_type, wintypes.DWORD,
            wintypes.DWORD, wintypes.DWORD]
        self._user32.UnhookWinEvent.argtypes = [wintypes.HANDLE]

        @proc_type
        def proc(_hook, event, hwnd, object_id, child, _thread, _when):
            if hwnd and object_id == -4:  # OBJID_CLIENT: not the caret or scroll bars
                self.heard.append({"event": NAMES.get(event, hex(event)), "child": child,
                                   "hwnd": hwnd, "class": _class_name(hwnd)})
        self._proc = proc
        self._hook = None

    def __enter__(self):
        self._hook = self._user32.SetWinEventHook(0x8000, 0x800E, None, self._proc,
                                                  os.getpid(), 0, 0)
        assert self._hook
        return self

    def __exit__(self, *_exc):
        if self._hook:
            self._user32.UnhookWinEvent(self._hook)
            self._hook = None


def _oleacc():
    from comtypes.client import GetModule
    return GetModule("oleacc.dll")


def _name(accessible, child) -> str:
    try:
        return accessible.accName(child)
    except Exception:  # noqa: BLE001
        try:
            return accessible._IAccessible__com__get_accName(child)
        except Exception as exc:  # noqa: BLE001
            return f"<error {exc}>"


def name_from_event(hwnd, child) -> str:
    """The name of the object a focus event points at, asked now, as NVDA's
    say-line asks the object it took from the last focus event."""
    import comtypes
    from comtypes.automation import VARIANT
    oleacc = _oleacc()
    accessible = ctypes.POINTER(oleacc.IAccessible)()
    var = VARIANT()
    hr = ctypes.oledll.oleacc.AccessibleObjectFromEvent(
        ctypes.c_void_p(hwnd), ctypes.c_long(-4), ctypes.c_long(child),
        ctypes.byref(accessible), ctypes.byref(var))
    if hr != 0 or not accessible:
        return f"<no object {hr}>"
    del comtypes
    return _name(accessible, var.value)


def acc_focus(hwnd) -> str:
    """What accFocus on the list answers: "self", a child id, or a row
    object's name."""
    oleacc = _oleacc()
    accessible = ctypes.POINTER(oleacc.IAccessible)()
    if ctypes.oledll.oleacc.AccessibleObjectFromWindow(
            ctypes.c_void_p(hwnd), ctypes.c_uint(0xFFFFFFFC),
            ctypes.byref(oleacc.IAccessible._iid_), ctypes.byref(accessible)) != 0:
        return "<no accessible>"
    try:
        answer = accessible.accFocus
    except Exception as exc:  # noqa: BLE001
        return f"<error {exc}>"
    if answer is None:
        return "none"
    if isinstance(answer, int):
        return "self" if answer == 0 else f"child {answer}: {_name(accessible, answer)}"
    try:
        row = answer.QueryInterface(oleacc.IAccessible)
        return f"object: {_name(row, 0)}"
    except Exception as exc:  # noqa: BLE001
        return f"<object {exc}>"
