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


#: Which part of a window an event is about (its object id).
OBJECTS = {0: "window", -4: "client", -8: "caret", -5: "vertical scroll bar",
           -6: "horizontal scroll bar", -2: "title bar", -1: "system menu"}

#: More of the events a screen reader acts on, for ``Watcher``.
MORE_NAMES = {0x800B: "location", 0x800D: "description", 0x800F: "parent",
              0x8010: "help", 0x8011: "default action", 0x8012: "accelerator",
              0x8013: "invoked", 0x8014: "text selection", 0x8015: "scrolled",
              0x0003: "foreground"}


class Watcher:
    """Every accessibility event this process sends, about any part of any
    window (the caret too), as (window handle, part, child id, event) in the
    order sent: what a screen reader could act on. ``Recorder`` keeps to a
    list box's rows. Events arrive as the thread's messages are run, by an
    event loop or ``Recorder.deliver``'s kind of loop. Use as a context
    manager."""

    def __init__(self):
        import os
        from ctypes import wintypes
        self.heard = []
        self._pid = os.getpid()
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
            if hwnd:
                name = NAMES.get(event) or MORE_NAMES.get(event) or hex(event)
                self.heard.append((hwnd, OBJECTS.get(object_id, str(object_id)), child, name))
        self._proc = proc  # kept alive while hooked
        self._hook = None

    def __enter__(self):
        # Every event there is (1 to 0x7FFFFFFF), from this process only.
        self._hook = self._user32.SetWinEventHook(1, 0x7FFFFFFF, None, self._proc,
                                                  self._pid, 0, 0)
        assert self._hook
        return self

    def __exit__(self, *_exc):
        self._user32.UnhookWinEvent(self._hook)

    def settle(self, hwnd, seconds: float = 5.0):
        """Run messages until everything sent so far has been heard. Events arrive in the order
        they were sent, so an event of our own, sent now about ``hwnd``, comes after them all.
        Straight from Windows' queue, as ``Recorder.deliver`` does: wx's Yield alone didn't
        always bring it (#951)."""
        from ctypes import wintypes
        marker = (hwnd, "window", 951, "help")
        self._user32.NotifyWinEvent(0x8010, wintypes.HWND(hwnd), 0, 951)
        message = wintypes.MSG()
        end = time.monotonic() + seconds
        while marker not in self.heard:
            assert time.monotonic() < end, f"the marker event never came: {self.heard}"
            while self._user32.PeekMessageW(ctypes.byref(message), None, 0, 0, 1):
                self._user32.TranslateMessage(ctypes.byref(message))
                self._user32.DispatchMessageW(ctypes.byref(message))
            time.sleep(0.005)
        self.heard.remove(marker)

    def take(self):
        """What was heard since the last take."""
        got, self.heard = self.heard, []
        return got


# -- asked as a screen reader asks (the list control, #876) ------------------------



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
