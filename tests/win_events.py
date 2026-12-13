"""What Windows tells a screen reader about one window: its accessibility
events (WinEvents) caught with a hook, as JAWS and NVDA catch them, so a test
can count what would be read. Windows only; the tests that use it are marked
``msaa``.

No event loop runs in the tests, so ``deliver`` takes the events straight from
Windows' queue (they reach a hook in this process as messages to this thread)."""
from __future__ import annotations

import ctypes
import time

FOCUS = 0x8005
SELECTION = 0x8006
NAME_CHANGE = 0x800C
STATE_CHANGE = 0x800A
VALUE_CHANGE = 0x800E
CREATE = 0x8000
DESTROY = 0x8001
SHOW = 0x8002
HIDE = 0x8003
REORDER = 0x8004
SELECTION_ADD = 0x8007
SELECTION_REMOVE = 0x8008
SELECTION_WITHIN = 0x8009

NAMES = {FOCUS: "focus", SELECTION: "selection", NAME_CHANGE: "name", STATE_CHANGE: "state",
         VALUE_CHANGE: "value", CREATE: "create", DESTROY: "destroy", SHOW: "show",
         HIDE: "hide", REORDER: "reorder", SELECTION_ADD: "selection+",
         SELECTION_REMOVE: "selection-", SELECTION_WITHIN: "within"}


class Recorder:
    """Every object event Windows sends for the windows in ``handles()``, as
    (name, child id) pairs: child 0 is the control itself, a list box's rows
    are 1 up. Use as a context manager."""

    def __init__(self, handles):
        from ctypes import wintypes
        self._wintypes = wintypes
        self._handles = handles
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
            # OBJID_CLIENT (-4) only: the caret's and the scroll bars' are no row.
            if hwnd and hwnd in self._handles() and object_id == -4:
                self.heard.append((NAMES.get(event, hex(event)), child))
        self._proc = proc  # kept alive while hooked
        self._hook = None

    def __enter__(self):
        self._hook = self._user32.SetWinEventHook(0x8000, 0x800E, None, self._proc, 0, 0, 0)
        assert self._hook
        return self

    def __exit__(self, *_exc):
        self._user32.UnhookWinEvent(self._hook)

    def deliver(self, seconds: float = 0.3):
        wintypes = self._wintypes
        message = wintypes.MSG()
        end = time.monotonic() + seconds
        while time.monotonic() < end:
            while self._user32.PeekMessageW(ctypes.byref(message), None, 0, 0, 1):
                self._user32.TranslateMessage(ctypes.byref(message))
                self._user32.DispatchMessageW(ctypes.byref(message))
            time.sleep(0.005)

    def take(self, kinds=("focus", "selection")):
        """What was heard since the last take, of these kinds, and forget it all."""
        self.deliver()
        got = [e for e in self.heard if kinds is None or e[0] in kinds]
        self.heard.clear()
        return got

    def in_front(self, frame) -> bool:
        return self._user32.GetForegroundWindow() == frame.GetHandle()
