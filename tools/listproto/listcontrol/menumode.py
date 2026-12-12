"""Windows' menu mode for this process, as screen readers see it: the
EVENT_SYSTEM_MENUSTART and MENUEND events (a menu bar's), hooked out of
context (they arrive as messages on the thread that hooked) and passed on
with the root window they're for, and GetGUIThreadInfo's menu-mode flags.
A list's own context menus come through ``popup_menu`` instead. A list holds its updates while menu mode
is on (``hold.MenuHold``), including the menu bar with no drop-down open
(F10), which wx has no event for.

The hook catches a menu mode too short for any timer to see (F10 then Escape
pressed quickly; bld02's review, finding 6). Elsewhere than Windows,
``KNOWN`` is False and nothing here does anything.
"""
from __future__ import annotations

import ctypes
import os
from typing import Callable, List

import wx

KNOWN = wx.Platform == "__WXMSW__"

_watchers: List[Callable[[bool, int], None]] = []
_hook = None
_proc = None

if KNOWN:
    from ctypes import wintypes

    class _GUITHREADINFO(ctypes.Structure):
        _fields_ = [("cbSize", wintypes.DWORD), ("flags", wintypes.DWORD),
                    ("hwndActive", wintypes.HWND), ("hwndFocus", wintypes.HWND),
                    ("hwndCapture", wintypes.HWND), ("hwndMenuOwner", wintypes.HWND),
                    ("hwndMoveSize", wintypes.HWND), ("hwndCaret", wintypes.HWND),
                    ("rcCaret", wintypes.RECT)]

    _user32 = ctypes.WinDLL("user32")
    _kernel32 = ctypes.WinDLL("kernel32")
    _PROC = ctypes.WINFUNCTYPE(None, wintypes.HANDLE, wintypes.DWORD, wintypes.HWND,
                               wintypes.LONG, wintypes.LONG, wintypes.DWORD, wintypes.DWORD)
    _user32.SetWinEventHook.restype = wintypes.HANDLE
    _user32.SetWinEventHook.argtypes = [wintypes.DWORD, wintypes.DWORD, wintypes.HMODULE, _PROC,
                                        wintypes.DWORD, wintypes.DWORD, wintypes.DWORD]
    _user32.UnhookWinEvent.argtypes = [wintypes.HANDLE]
    _user32.GetAncestor.restype = wintypes.HWND
    _user32.GetAncestor.argtypes = [wintypes.HWND, wintypes.UINT]

GUI_INMENUMODE = 0x4
GUI_POPUPMENUMODE = 0x10
EVENT_SYSTEM_MENUSTART = 0x4
EVENT_SYSTEM_MENUEND = 0x5
EVENT_SYSTEM_MENUPOPUPSTART = 0x6
EVENT_SYSTEM_MENUPOPUPEND = 0x7


def in_menu_mode() -> bool:
    """This (the window's) thread is in menu mode: a menu bar or drop-down
    active, or a popup menu. False off Windows."""
    if not KNOWN:
        return False
    info = _GUITHREADINFO()
    info.cbSize = ctypes.sizeof(info)
    if not _user32.GetGUIThreadInfo(_kernel32.GetCurrentThreadId(), ctypes.byref(info)):
        return False
    return bool(info.flags & (GUI_INMENUMODE | GUI_POPUPMENUMODE))


GA_ROOT = 2


def _event(_hook, event, hwnd, _obj, _child, _thread, _time):
    if event not in (EVENT_SYSTEM_MENUSTART, EVENT_SYSTEM_MENUEND):
        return  # popups: a list's own come through popup_menu
    on = event == EVENT_SYSTEM_MENUSTART or in_menu_mode()
    root = _user32.GetAncestor(hwnd, GA_ROOT) if hwnd else None
    for watcher in list(_watchers):
        try:
            watcher(on, root)
        except Exception:  # noqa: BLE001 - an exception can't cross into Windows
            pass


def watch(callback: Callable[[bool, int], None]) -> None:
    """``callback(on, root_window)`` as a menu bar's menu mode starts and
    ends in this process. The hook is made on the first call, on the window's
    thread, whose message loop delivers its events."""
    global _hook, _proc
    if not KNOWN:
        return
    _watchers.append(callback)
    if _hook is None:
        if _proc is None:
            _proc = _PROC(_event)  # one for the life of the process
        _hook = _user32.SetWinEventHook(EVENT_SYSTEM_MENUSTART, EVENT_SYSTEM_MENUEND, None,
                                        _proc, os.getpid(), 0, 0)  # WINEVENT_OUTOFCONTEXT


def unwatch(callback: Callable[[bool, int], None]) -> None:
    global _hook
    if callback in _watchers:
        _watchers.remove(callback)
    if not _watchers and _hook:
        _user32.UnhookWinEvent(_hook)
        _hook = None
        # _proc is kept: an event Windows queued before the unhook may still
        # be delivered, and must not call into freed memory.
