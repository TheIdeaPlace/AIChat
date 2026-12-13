"""A plain Win32 dialog made of Windows' own controls, to measure the app's
against: a real ``msctls_updown32`` with an ``Edit`` buddy for a number box,
and Windows' own Tab handling (``IsDialogMessage``). Windows only; it opens a
window, so use it in the VM or CI only."""
from __future__ import annotations

import ctypes
import struct
import time
from ctypes import wintypes

WS_VISIBLE, WS_CHILD, WS_TABSTOP, WS_BORDER = 0x10000000, 0x40000000, 0x00010000, 0x00800000
WS_POPUP, WS_CAPTION, WS_SYSMENU, WS_VSCROLL = 0x80000000, 0x00C00000, 0x00080000, 0x00200000
DS_SETFONT, DS_MODALFRAME = 0x40, 0x80
ES_NUMBER, ES_AUTOHSCROLL = 0x2000, 0x0080
BS_AUTOCHECKBOX, CBS_DROPDOWNLIST = 0x0003, 0x0003
# Buddy's number kept, right of its buddy, the control before it, arrow keys,
# no thousands separator, and hot tracking: what wx gives its own.
UDS = 0x0002 | 0x0004 | 0x0010 | 0x0020 | 0x0080 | 0x0100
UDM_SETRANGE32, UDM_SETPOS32, UDM_GETBUDDY = 0x046F, 0x0471, 0x046A
CB_ADDSTRING, CB_SETCURSEL, WM_CLOSE = 0x0143, 0x014E, 0x0010
BUTTON, EDIT, STATIC, COMBOBOX = 0x0080, 0x0081, 0x0082, 0x0085

_DLGPROC = ctypes.WINFUNCTYPE(ctypes.c_ssize_t, wintypes.HWND, wintypes.UINT, wintypes.WPARAM,
                              wintypes.LPARAM)


def _user32():
    user32 = ctypes.WinDLL("user32")
    user32.CreateDialogIndirectParamW.restype = wintypes.HWND
    user32.CreateDialogIndirectParamW.argtypes = [wintypes.HINSTANCE, ctypes.c_void_p,
                                                  wintypes.HWND, _DLGPROC, wintypes.LPARAM]
    user32.GetDlgItem.restype = wintypes.HWND
    user32.GetDlgItem.argtypes = [wintypes.HWND, ctypes.c_int]
    user32.SendMessageW.restype = ctypes.c_ssize_t
    user32.SendMessageW.argtypes = [wintypes.HWND, wintypes.UINT, wintypes.WPARAM,
                                    ctypes.c_void_p]
    user32.GetFocus.restype = wintypes.HWND
    user32.SetFocus.argtypes = [wintypes.HWND]
    user32.GetForegroundWindow.restype = wintypes.HWND
    user32.SetForegroundWindow.argtypes = [wintypes.HWND]
    user32.DestroyWindow.argtypes = [wintypes.HWND]
    user32.IsDialogMessageW.argtypes = [wintypes.HWND, ctypes.c_void_p]
    user32.GetClassLongPtrW.restype = ctypes.c_void_p
    user32.GetClassLongPtrW.argtypes = [wintypes.HWND, ctypes.c_int]
    return user32


def class_module(hwnd: int) -> str:
    """The file that holds a window's class's procedure: comctl32 for the
    controls an app with visual styles gets, so the app's and this dialog's
    are checked to be the same make."""
    kernel32 = ctypes.WinDLL("kernel32")
    kernel32.GetModuleHandleExW.argtypes = [wintypes.DWORD, ctypes.c_void_p,
                                            ctypes.POINTER(wintypes.HMODULE)]
    kernel32.GetModuleFileNameW.argtypes = [wintypes.HMODULE, wintypes.LPWSTR, wintypes.DWORD]
    procedure = _user32().GetClassLongPtrW(hwnd, -24)  # GCLP_WNDPROC
    module = wintypes.HMODULE()
    # FROM_ADDRESS | UNCHANGED_REFCOUNT
    if not procedure or not kernel32.GetModuleHandleExW(0x4 | 0x2, procedure,
                                                        ctypes.byref(module)):
        return ""
    name = ctypes.create_unicode_buffer(512)
    kernel32.GetModuleFileNameW(module, name, 512)
    return name.value.rsplit("\\", 1)[-1].lower()


def has_sunken_edge(hwnd: int) -> bool:
    """Whether a window has the sunken edge (WS_EX_CLIENTEDGE) a dialog gives
    its edit boxes."""
    user32 = _user32()
    user32.GetWindowLongPtrW.restype = ctypes.c_ssize_t
    user32.GetWindowLongPtrW.argtypes = [wintypes.HWND, ctypes.c_int]
    return bool(user32.GetWindowLongPtrW(hwnd, -20) & 0x0200)  # GWL_EXSTYLE


def _text(value: str) -> bytes:
    return value.encode("utf-16-le") + b"\0\0"


def _item(style: int, x: int, y: int, cx: int, cy: int, ident: int, cls, text: str) -> bytes:
    made = struct.pack("<IIhhhhH", style | WS_CHILD | WS_VISIBLE, 0, x, y, cx, cy, ident)
    made += struct.pack("<HH", 0xFFFF, cls) if isinstance(cls, int) else _text(cls)
    return made + _text(text) + struct.pack("<H", 0)


class NativeDialog:
    """A dialog of ``kinds`` in Tab order: "box" (a label, an edit box and
    its up-down), "check", "button" or "choice". ``numbers`` are the boxes'
    values, in order. ``stops`` are the handles Tab stops on, in order; for a
    box that's its edit box, and ``updown(stop)`` is its up-down."""

    def __init__(self, kinds, numbers, title="Native number boxes"):
        self._user32 = user32 = _user32()
        numbers = list(numbers)
        items, self._ids, row, ident = [], [], 0, 100
        for kind in kinds:
            y = 8 + 18 * row
            row += 1
            ident += 10
            if kind == "box":
                number = numbers.pop(0)
                items.append(_item(0, 7, y + 2, 130, 9, ident + 1, STATIC, f"Number {row}:"))
                items.append(_item(WS_TABSTOP | WS_BORDER | ES_NUMBER | ES_AUTOHSCROLL,
                                   140, y, 40, 12, ident, EDIT, str(number)))
                items.append(_item(UDS, 0, 0, 0, 0, ident + 2, "msctls_updown32", ""))
                self._ids.append((ident, ident + 2, number))
            elif kind == "check":
                items.append(_item(WS_TABSTOP | BS_AUTOCHECKBOX, 7, y, 170, 12, ident, BUTTON,
                                   f"Check box {row}"))
                self._ids.append((ident, None, None))
            elif kind == "button":
                items.append(_item(WS_TABSTOP, 7, y, 90, 14, ident, BUTTON, f"Button {row}"))
                self._ids.append((ident, None, None))
            elif kind == "choice":
                items.append(_item(WS_TABSTOP | WS_VSCROLL | CBS_DROPDOWNLIST, 7, y, 170, 60,
                                   ident, COMBOBOX, ""))
                self._ids.append((ident, None, "choice"))
            else:
                raise ValueError(f"No native control for {kind!r}")
        template = struct.pack("<IIHhhhh", DS_SETFONT | DS_MODALFRAME | WS_POPUP | WS_CAPTION
                               | WS_SYSMENU | WS_VISIBLE, 0, len(items), 40, 40, 200,
                               16 + 18 * row)
        template += struct.pack("<HH", 0, 0) + _text(title) + struct.pack("<H", 9)
        template += _text("Segoe UI")
        for item in items:
            template += b"\0" * (-len(template) % 4) + item
        self._template = ctypes.create_string_buffer(template)
        self._procedure = _DLGPROC(lambda *_message: 0)  # kept alive with the dialog
        instance = ctypes.WinDLL("kernel32").GetModuleHandleW
        instance.restype = wintypes.HINSTANCE
        self.handle = user32.CreateDialogIndirectParamW(instance(None), self._template, None,
                                                        self._procedure, 0)
        if not self.handle:
            raise OSError("Windows wouldn't make the native dialog")
        self.stops, self._updowns = [], {}
        for stop, updown, number in self._ids:
            hwnd = user32.GetDlgItem(self.handle, stop)
            self.stops.append(hwnd)
            if updown:
                up = user32.GetDlgItem(self.handle, updown)
                assert user32.SendMessageW(up, UDM_GETBUDDY, 0, 0) == hwnd
                user32.SendMessageW(up, UDM_SETRANGE32, 0, 100)
                user32.SendMessageW(up, UDM_SETPOS32, 0, number)
                self._updowns[hwnd] = up
            elif number == "choice":
                user32.SendMessageW(hwnd, CB_ADDSTRING, 0, ctypes.c_wchar_p("First choice"))
                user32.SendMessageW(hwnd, CB_SETCURSEL, 0, 0)

    def updown(self, stop: int):
        return self._updowns.get(stop)

    def to_front(self) -> bool:
        self._user32.SetForegroundWindow(self.handle)
        self.run(0.3)
        return self._user32.GetForegroundWindow() == self.handle

    def focus(self, stop: int) -> None:
        self._user32.SetFocus(stop)

    def focused(self):
        return self._user32.GetFocus()

    def run(self, seconds: float, until=None) -> bool:
        """Run this thread's messages as a dialog's loop does, Tab included
        (IsDialogMessage), for ``seconds`` or until ``until()``."""
        user32, message = self._user32, wintypes.MSG()
        end = time.monotonic() + seconds
        while True:
            while user32.PeekMessageW(ctypes.byref(message), None, 0, 0, 1):
                if not user32.IsDialogMessageW(self.handle, ctypes.byref(message)):
                    user32.TranslateMessage(ctypes.byref(message))
                    user32.DispatchMessageW(ctypes.byref(message))
            if until is not None and until():
                return True
            if time.monotonic() >= end:
                return until is None
            time.sleep(0.005)

    def close(self) -> None:
        if self.handle:
            self._user32.DestroyWindow(self.handle)
            self.handle = None
            self.run(0.1)
