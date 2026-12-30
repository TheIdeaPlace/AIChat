"""Draws a list box's rows on two or three lines, a name in bold with the rest
under it (``row_look``), on Windows. The main window's two lists were one line
a row, every part of it run together in one weight.

Only the drawing is ours. The list box is still Windows' own, with the same
rows and the same text in them: what it reports, what a screen reader is given
(``list_accessible``), the keys and the scroll bar are Windows' as before.
It's an owner-drawn list box that keeps its text (``STYLE``), so Windows asks
the list's parent to draw each row that needs it (WM_DRAWITEM), and the parent
is subclassed to answer. wx has no event for that.

- **High Contrast**, or colours of your own that aren't dark on light: rows go
  back to one plain line each, in Windows' colours, as they were; and back
  again when it's turned off, while the app runs.
- **Page Up and Page Down** move as many rows as they did when a row was one
  line (``_page``). Taller rows fit fewer in the list, and a chat of 200
  messages took five times the presses.
- **Which list has the focus** shows (#181): its row is in Windows' own
  highlight colours, the other list's is grey. They have to be Windows': JAWS
  finds what's selected by them for Insert+Shift+Down Arrow, and for the row
  Shift+Page Down goes to. On a pale blue of ours it said "Nothing selected".

These are window messages and drawing calls on this list's own handle, so
they're here and not in ``platform_paths``, as ``mac_a11y``'s are.
"""
from __future__ import annotations

import sys
from typing import Callable, Dict, List, Optional, Tuple

import wx

from .. import platform_paths, row_look
from ..row_look import Look

#: wx.LB_OWNERDRAW, which wxPython doesn't name: LBS_OWNERDRAWFIXED with
#: LBS_HASSTRINGS, so the list box keeps each row's text.
STYLE = 0x0100

Colour = Tuple[int, int, int]
#: Dark on light, measured in tests/test_row_look.py: words are at least
#: 4.5:1 on every background they can be on, and the bar 3:1.
INK: Colour = (27, 27, 27)
SOFT: Colour = (92, 92, 92)
ACCENT: Colour = (0, 84, 148)
ALERT: Colour = (157, 60, 0)
YOURS_BACK: Colour = (245, 245, 245)
DIVIDER_BACK: Colour = (233, 233, 233)
CHOSEN_BACK: Colour = (228, 228, 228)
CHOSEN_BAR: Colour = (110, 110, 110)

#: Design pixels (``sizes.dip``).
LEFT, RIGHT, TOP, BOTTOM, BAR, GAP = 14, 10, 6, 7, 4, 2
#: The most of a row's text given to Windows to draw: far more than fits.
MOST = 1200
#: Windows' limit on a fixed row's height.
TALLEST = 255

WM_NCDESTROY, WM_DRAWITEM, WM_KEYDOWN = 0x0082, 0x002B, 0x0100
WM_SETREDRAW, WM_SETFONT, WM_GETFONT, WM_SIZE = 0x000B, 0x0030, 0x0031, 0x0005
WM_SETFOCUS, WM_KILLFOCUS = 0x0007, 0x0008
WM_SYSCOLORCHANGE, WM_THEMECHANGED, WM_DPICHANGED_AFTERPARENT = 0x0015, 0x031A, 0x02E3
LB_GETTEXT, LB_GETTEXTLEN, LB_GETCURSEL, LB_GETCOUNT = 0x0189, 0x018A, 0x0188, 0x018B
LB_GETTOPINDEX, LB_SETTOPINDEX, LB_GETITEMRECT = 0x018E, 0x0197, 0x0198
LB_SETITEMHEIGHT, LB_GETITEMHEIGHT, LB_GETCARETINDEX = 0x01A0, 0x01A1, 0x019F
VK_PRIOR, VK_NEXT = 0x21, 0x22
ODS_SELECTED, ODS_FOCUS, ODS_NOFOCUSRECT = 0x0001, 0x0010, 0x0200
DT_WORDBREAK, DT_SINGLELINE, DT_EXPANDTABS, DT_NOPREFIX = 0x0010, 0x0020, 0x0040, 0x0800
DT_CALCRECT, DT_EDITCONTROL, DT_END_ELLIPSIS = 0x0400, 0x2000, 0x8000
COLOR_WINDOW, COLOR_WINDOWTEXT, COLOR_HIGHLIGHT, COLOR_HIGHLIGHTTEXT = 5, 8, 13, 14

_CHANGES_LOOK = frozenset({WM_SETFONT, WM_SYSCOLORCHANGE, WM_THEMECHANGED,
                           WM_DPICHANGED_AFTERPARENT})
_REDRAWS = frozenset({WM_SETFOCUS, WM_KILLFOCUS, WM_SIZE})
#: Where rows are, which a screen reader or our accessible can ask mid-page.
_PLACES = frozenset({LB_GETITEMRECT, LB_GETTOPINDEX, LB_GETITEMHEIGHT})
_LISTENED = _CHANGES_LOOK | _REDRAWS | _PLACES | {WM_NCDESTROY, WM_KEYDOWN}


def _light(colour: Colour) -> bool:
    return min(colour) >= 225


def _dark(colour: Colour) -> bool:
    return max(colour) <= 80


if sys.platform == "win32":
    import ctypes
    from ctypes import wintypes

    class _DrawItem(ctypes.Structure):
        _fields_ = [("kind", wintypes.UINT), ("control", wintypes.UINT), ("item", wintypes.UINT),
                    ("action", wintypes.UINT), ("state", wintypes.UINT), ("hwnd", wintypes.HWND),
                    ("hdc", wintypes.HDC), ("rect", wintypes.RECT),
                    ("data", ctypes.c_size_t)]

    class _LogFont(ctypes.Structure):
        _fields_ = [("height", wintypes.LONG), ("width", wintypes.LONG),
                    ("escapement", wintypes.LONG), ("orientation", wintypes.LONG),
                    ("weight", wintypes.LONG), ("flags", wintypes.BYTE * 8),
                    ("face", wintypes.WCHAR * 32)]

    class _TextMetric(ctypes.Structure):
        _fields_ = [("height", wintypes.LONG), ("rest", ctypes.c_byte * 64)]

    _PROC = ctypes.WINFUNCTYPE(ctypes.c_ssize_t, wintypes.HWND, wintypes.UINT, ctypes.c_size_t,
                               ctypes.c_ssize_t, ctypes.c_size_t, ctypes.c_size_t)

    def _calls():
        """Windows' calls, typed for 64-bit handles, in libraries of our own
        so these types are no one else's."""
        user, gdi = ctypes.WinDLL("user32"), ctypes.WinDLL("gdi32")
        shell = ctypes.WinDLL("comctl32")
        hwnd, hdc, handle = wintypes.HWND, wintypes.HDC, wintypes.HANDLE
        whole, count = ctypes.c_int, wintypes.UINT
        rect = ctypes.POINTER(wintypes.RECT)
        for call, back, takes in (
                (user.SendMessageW, ctypes.c_ssize_t,
                 (hwnd, count, ctypes.c_size_t, ctypes.c_ssize_t)),
                (user.InvalidateRect, whole, (hwnd, rect, whole)),
                (user.GetClientRect, whole, (hwnd, rect)),
                (user.GetFocus, hwnd, ()),
                (user.GetParent, hwnd, (hwnd,)),
                (user.GetDC, hdc, (hwnd,)),
                (user.ReleaseDC, whole, (hwnd, hdc)),
                (user.GetSysColor, wintypes.DWORD, (whole,)),
                (user.FillRect, whole, (hdc, rect, handle)),
                (user.DrawFocusRect, whole, (hdc, rect)),
                (user.DrawTextW, whole, (hdc, wintypes.LPCWSTR, whole, rect, count)),
                (gdi.CreateSolidBrush, handle, (wintypes.DWORD,)),
                (gdi.CreateFontIndirectW, handle, (ctypes.POINTER(_LogFont),)),
                (gdi.GetObjectW, whole, (handle, whole, ctypes.c_void_p)),
                (gdi.GetStockObject, handle, (whole,)),
                (gdi.DeleteObject, whole, (handle,)),
                (gdi.SelectObject, handle, (hdc, handle)),
                (gdi.GetTextMetricsW, whole, (hdc, ctypes.POINTER(_TextMetric))),
                (gdi.SetTextColor, wintypes.DWORD, (hdc, wintypes.DWORD)),
                (gdi.SetBkMode, whole, (hdc, whole)),
                (gdi.TextOutW, whole, (hdc, whole, whole, wintypes.LPCWSTR, whole)),
                (gdi.GetTextExtentPoint32W, whole, (hdc, wintypes.LPCWSTR, whole,
                                                    ctypes.POINTER(wintypes.SIZE))),
                (gdi.CreateCompatibleDC, hdc, (hdc,)),
                (gdi.CreateCompatibleBitmap, handle, (hdc, whole, whole)),
                (gdi.DeleteDC, whole, (hdc,)),
                (gdi.BitBlt, whole, (hdc, whole, whole, whole, whole, hdc, whole, whole,
                                     wintypes.DWORD)),
                (shell.SetWindowSubclass, whole, (hwnd, _PROC, ctypes.c_size_t, ctypes.c_size_t)),
                (shell.RemoveWindowSubclass, whole, (hwnd, _PROC, ctypes.c_size_t)),
                (shell.DefSubclassProc, ctypes.c_ssize_t,
                 (hwnd, count, ctypes.c_size_t, ctypes.c_ssize_t))):
            call.restype, call.argtypes = back, takes
        return user, gdi, shell

    _user, _gdi, _shell = _calls()

    #: The drawing of each list box that has one, by its handle, which is
    #: also its subclasses' id. Windows keeps only that id, and the two
    #: procedures below are never freed, so no window can call a gone one.
    _drawn: Dict[int, "RowDrawing"] = {}

    @_PROC
    def _parent_proc(hwnd, message, wparam, lparam, list_hwnd, _data):
        if message == WM_DRAWITEM:
            drawing = _drawn.get(list_hwnd)
            if drawing is not None and drawing._draw_item(lparam):
                return 1
        return _shell.DefSubclassProc(hwnd, message, wparam, lparam)

    @_PROC
    def _list_proc(hwnd, message, wparam, lparam, list_hwnd, _data):
        # A long chat's rows come through here one message each: straight on.
        if message not in _LISTENED:
            return _shell.DefSubclassProc(hwnd, message, wparam, lparam)
        drawing = _drawn.get(list_hwnd)
        if drawing is None:
            return _shell.DefSubclassProc(hwnd, message, wparam, lparam)
        if message in _PLACES:
            if drawing._paging_from is not None:
                return drawing._place(message, wparam, lparam)
        elif message == WM_NCDESTROY:
            drawing._remove()
        elif message == WM_KEYDOWN:
            if wparam in (VK_PRIOR, VK_NEXT) and drawing.laid_out:
                return drawing._page(message, wparam, lparam)
        result = _shell.DefSubclassProc(hwnd, message, wparam, lparam)
        if message in _CHANGES_LOOK:
            drawing.refresh()
        elif message == WM_SIZE:
            drawing._resized()
        elif message in _REDRAWS:
            drawing._redraw(only_chosen=True)
        return result


def _ref(colour: Colour) -> int:
    red, green, blue = colour
    return red | green << 8 | blue << 16


def _units(text: str) -> int:
    """How long Windows counts ``text``: an emoji is two."""
    return len(text.encode("utf-16-le", "surrogatepass")) // 2


class RowDrawing:
    """Draws ``window``'s rows, ``lines`` lines each. ``look_at(index)`` gives
    a row's text and its ``Look`` (None: only its text), or None for no such
    row. Windows only; make the list box with ``STYLE``."""

    def __init__(self, window: wx.ListBox, lines: int,
                 look_at: Callable[[int], Optional[Tuple[str, Optional[Look]]]]):
        #: Lines a row was asked for, and has: fewer when they'd be too tall.
        self._asked = self.lines = lines
        self._look_at = look_at
        self._hwnd = window.GetHandle()
        self._parent = _user.GetParent(self._hwnd)
        self._window = window
        #: Laid out on several lines; else one plain line, in High Contrast.
        self.laid_out = False
        self._fonts: Dict[str, int] = {}
        self._tall: Dict[str, int] = {}
        self._scale = 1.0
        #: How wide each piece of text is in each font (``_wide``).
        self._widths: Dict[Tuple[str, str], int] = {}
        #: The first row a list of one-line rows would show (``_page``).
        self._plain_top = 0
        #: The first row shown before the page being moved now, else None.
        self._paging_from: Optional[int] = None
        #: No row is drawn meanwhile (``_page``).
        self._quiet = False
        self._highlight: Optional[Colour] = None
        #: How many rows fitted when the list was last this size (``_resized``).
        self._fitted = 1
        #: What went wrong drawing a row, for the tests: it's drawn plain.
        self.failures: List[BaseException] = []
        _drawn[self._hwnd] = self
        _shell.SetWindowSubclass(self._parent, _parent_proc, self._hwnd, 0)
        _shell.SetWindowSubclass(self._hwnd, _list_proc, self._hwnd, 0)
        window.Bind(wx.EVT_SYS_COLOUR_CHANGED, self._colours_changed)
        self.refresh()

    # -- how it looks now ---------------------------------------------------------

    def _colours_changed(self, event):
        event.Skip()
        if self._hwnd in _drawn:
            self.refresh()

    def _remove(self) -> None:
        """The list box is going: nothing calls this again."""
        _drawn.pop(self._hwnd, None)
        _shell.RemoveWindowSubclass(self._parent, _parent_proc, self._hwnd)
        _shell.RemoveWindowSubclass(self._hwnd, _list_proc, self._hwnd)
        self._free_fonts()

    def _free_fonts(self) -> None:
        own = self._fonts.get("plain")  # the list box's, and any that couldn't be made
        for font in self._fonts.values():
            if font != own:
                _gdi.DeleteObject(font)
        self._fonts = {}
        self._widths.clear()

    def _send(self, message: int, wparam: int = 0, lparam: int = 0) -> int:
        return _user.SendMessageW(self._hwnd, message, wparam, lparam)

    def refresh(self) -> None:
        """Fonts, row height and whether rows are laid out, from the list
        box's font, its screen's scaling and Windows' colours as they are."""
        self.laid_out = not platform_paths.high_contrast() and self._colours_suit()
        self._scale = self._window.FromDIP(1000) / 1000
        self._make_fonts()
        height = self.row_height()
        if self._send(LB_GETITEMHEIGHT) != height:
            top = self._send(LB_GETTOPINDEX)
            self._send(LB_SETITEMHEIGHT, 0, height)
            self._send(LB_SETTOPINDEX, self._top_showing(top, height))
        self._fitted = self._fits(height)
        self._redraw()

    @staticmethod
    def _system(index: int) -> Colour:
        value = _user.GetSysColor(index)
        return value & 0xFF, value >> 8 & 0xFF, value >> 16 & 0xFF

    def _colours_suit(self) -> bool:
        return _light(self._system(COLOR_WINDOW)) and _dark(self._system(COLOR_WINDOWTEXT))

    def _make_fonts(self) -> None:
        """From the list box's own font, so the size follows Windows' text size
        and the screen's scaling: names and messages a point bigger."""
        self._free_fonts()
        own = self._send(WM_GETFONT) or _gdi.GetStockObject(17)  # DEFAULT_GUI_FONT
        base = _LogFont()
        _gdi.GetObjectW(own, ctypes.sizeof(base), ctypes.byref(base))
        fonts = {"plain": own}
        for name, bigger, weight in (("title", True, 700), ("body", True, 400),
                                     ("detail", False, 400), ("strong", False, 600)):
            made = _LogFont.from_buffer_copy(base)
            if bigger:
                made.height = round(base.height * 10 / 9)
            made.weight = weight
            fonts[name] = _gdi.CreateFontIndirectW(ctypes.byref(made)) or own
        self._fonts = fonts
        hdc = _user.GetDC(self._hwnd)
        try:
            for name, font in fonts.items():
                before = _gdi.SelectObject(hdc, font)
                metric = _TextMetric()
                _gdi.GetTextMetricsW(hdc, ctypes.byref(metric))
                _gdi.SelectObject(hdc, before)
                self._tall[name] = metric.height
        finally:
            _user.ReleaseDC(self._hwnd, hdc)

    def _px(self, size: int) -> int:
        return max(1, round(size * self._scale))

    def plain_height(self) -> int:
        """A row's height where Windows draws it: its font's."""
        return self._tall["plain"]

    def row_height(self) -> int:
        if not self.laid_out:
            return self.plain_height()
        # At 400% three lines are taller than a row can be: two, then.
        for self.lines in range(self._asked, 1, -1):
            under = (self._tall["detail"] if self._asked == 2
                     else self._tall["body"] * (self.lines - 1))
            height = self._tall["title"] + under + self._px(TOP + GAP + BOTTOM)
            if height <= TALLEST:
                break
        return min(TALLEST, height)

    def _redraw(self, only_chosen: bool = False) -> None:
        if not only_chosen:
            _user.InvalidateRect(self._hwnd, None, True)
            return
        rect = wintypes.RECT()
        chosen = self._send(LB_GETCURSEL)
        if chosen >= 0 and self._send(LB_GETITEMRECT, chosen, ctypes.addressof(rect)) >= 0:
            _user.InvalidateRect(self._hwnd, ctypes.byref(rect), False)

    def _resized(self) -> None:
        """Your row stays on screen as the list gets smaller, if it was: with
        rows this tall, a small window has room for two."""
        fitted, self._fitted = self._fitted, self._fits(self.row_height())
        top, caret = self._send(LB_GETTOPINDEX), self._send(LB_GETCARETINDEX)
        if self.laid_out and top <= caret < top + fitted and caret >= top + self._fitted:
            self._send(LB_SETTOPINDEX, self._top_showing(top, self.row_height()))
        self._redraw()

    def rows_changed(self, before, after) -> None:
        """The list's rows are ``after`` now. A row whose text changed is
        drawn again by the list box; one that only looks different isn't."""
        if len(before) == len(after) and any(
                old.look != new.look and old.text == new.text for old, new in zip(before, after)):
            _user.InvalidateRect(self._hwnd, None, False)

    # -- Page Up and Page Down ------------------------------------------------------

    def _fits(self, height: int) -> int:
        rect = wintypes.RECT()
        _user.GetClientRect(self._hwnd, ctypes.byref(rect))
        return max(1, rect.bottom // max(1, height))

    def _top_showing(self, top: int, height: int) -> int:
        """The first row to show so the caret's is on screen, moving no
        further from ``top`` than it takes."""
        fits, caret = self._fits(height), max(0, self._send(LB_GETCARETINDEX))
        return max(0, min(max(top, caret - fits + 1), caret))

    def _page(self, message: int, wparam: int, lparam: int) -> int:
        """The key, done by Windows' list box itself, as though its rows were
        still one line high: it moves as far, and reports it, as it always
        did. Nothing is painted meanwhile, and anything that asks where a row
        is gets the place it's about to have (``_place``), not the one-line one.

        What hears of the move (EVT_LISTBOX, ``on_move``) runs in here, so it
        mustn't open a dialog there and then: the list would wait behind it,
        unpainted."""
        top, plain = self._send(LB_GETTOPINDEX), self.plain_height()
        self._quiet = True
        self._send(WM_SETREDRAW, 0)
        try:
            self._send(LB_SETITEMHEIGHT, 0, plain)
            self._send(LB_SETTOPINDEX, self._top_showing(self._plain_top, plain))
            self._paging_from = top
            return _shell.DefSubclassProc(self._hwnd, message, wparam, lparam)
        finally:
            self._paging_from = None
            if self._hwnd in _drawn:  # the key hasn't closed the window
                self._plain_top = self._send(LB_GETTOPINDEX)
                height = self.row_height()
                self._send(LB_SETITEMHEIGHT, 0, height)
                self._send(LB_SETTOPINDEX, self._top_showing(top, height))
                self._send(WM_SETREDRAW, 1)
                self._quiet = False
                self._redraw()

    def _place(self, message: int, wparam: int, lparam: int) -> int:
        """Windows' answers on where rows are, as they'll be when the page
        being moved now is done: the reports of it are sent, and answered
        from inside this process, before that."""
        height = self.row_height()
        if message == LB_GETITEMHEIGHT:
            return height
        top = self._top_showing(self._paging_from, height)
        if message == LB_GETTOPINDEX:
            return top
        if not lparam or wparam >= self._send(LB_GETCOUNT):
            return -1  # LB_ERR
        rect = wintypes.RECT.from_address(lparam)
        client = wintypes.RECT()
        _user.GetClientRect(self._hwnd, ctypes.byref(client))
        rect.left, rect.right = 0, client.right
        rect.top = (wparam - top) * height
        rect.bottom = rect.top + height
        return 1

    # -- drawing a row ----------------------------------------------------------------

    def _draw_item(self, address: int) -> bool:
        """Answers Windows' request at ``address``. False: not this list's."""
        asked = _DrawItem.from_address(address)
        if asked.hwnd != self._hwnd or not self._fonts:
            return False
        if self._quiet:
            return True  # every row is drawn once the page is done
        rect = asked.rect
        width, height = rect.right - rect.left, rect.bottom - rect.top
        if width <= 0 or height <= 0:
            return True
        # Drawn off screen and put there at once, so a row never flickers.
        memory = _gdi.CreateCompatibleDC(asked.hdc)
        bitmap = _gdi.CreateCompatibleBitmap(asked.hdc, width, height)
        before = _gdi.SelectObject(memory, bitmap)
        font = _gdi.SelectObject(memory, self._fonts["plain"])
        try:
            _gdi.SetBkMode(memory, 1)  # TRANSPARENT
            self._draw(memory, width, height, asked.item, asked.state)
            _gdi.BitBlt(asked.hdc, rect.left, rect.top, width, height, memory, 0, 0, 0x00CC0020)
        except Exception as error:  # Windows is waiting: never raise into it
            self.failures.append(error)
        finally:
            _gdi.SelectObject(memory, font)
            _gdi.SelectObject(memory, before)
            _gdi.DeleteObject(bitmap)
            _gdi.DeleteDC(memory)
        return True

    def _draw(self, hdc: int, width: int, height: int, index: int, state: int) -> None:
        if index >= self._send(LB_GETCOUNT):  # an empty list with the focus
            self._fill(hdc, (0, 0, width, height), self._system(COLOR_WINDOW))
            if state & ODS_FOCUS and not state & ODS_NOFOCUSRECT:
                _user.DrawFocusRect(hdc, wintypes.RECT(0, 0, width, height))
            return
        text = self._text(index)
        if not self.laid_out:
            self._draw_plain(hdc, width, height, text, state)
            return
        found = self._look_at(index)
        # Between a row's text changing and the list knowing it: its text.
        look = found[1] if found is not None and found[0] == text else None
        try:
            self._draw_look(hdc, width, height, look or row_look.plain(text), state)
        except Exception as error:
            self.failures.append(error)
            self._draw_plain(hdc, width, height, text, state)

    def _text(self, index: int) -> str:
        length = self._send(LB_GETTEXTLEN, index)
        if length < 0:
            return ""
        buffer = ctypes.create_unicode_buffer(length + 1)
        self._send(LB_GETTEXT, index, ctypes.addressof(buffer))
        return buffer.value

    def _fill(self, hdc: int, box, colour: Colour) -> None:
        brush = _gdi.CreateSolidBrush(_ref(colour))
        _user.FillRect(hdc, wintypes.RECT(*box), brush)
        _gdi.DeleteObject(brush)

    def _write(self, hdc: int, text: str, box, font: str, colour: Colour, flags: int) -> int:
        """``text`` in ``box``, ended with "…" where it doesn't fit; the width
        it takes on one line. A line that fits is written without DrawTextW,
        which took most of a page's time (11 of 14 ms): while a key is held
        down, a screen reader asks about a row before the next one is due."""
        _gdi.SelectObject(hdc, self._fonts[font])
        _gdi.SetTextColor(hdc, _ref(self._highlight or colour))
        text = text[:MOST].replace("\t", " ")
        left, top, right, _bottom = box
        width = self._wide(hdc, text, font) if flags & DT_SINGLELINE else 0
        if width and width <= right - left:
            _gdi.TextOutW(hdc, left, top, text, _units(text))
        else:
            _user.DrawTextW(hdc, text, -1, wintypes.RECT(*box),
                            flags | DT_NOPREFIX | DT_END_ELLIPSIS)
        return width

    def _wide(self, hdc: int, text: str, font: str) -> int:
        """How wide ``text`` is on one line. Kept, as most of a list's words
        are on many rows ("Claude", "idle")."""
        text = text[:MOST]
        known = self._widths.get((font, text))
        if known is None:
            _gdi.SelectObject(hdc, self._fonts[font])
            size = wintypes.SIZE()
            _gdi.GetTextExtentPoint32W(hdc, text, _units(text), ctypes.byref(size))
            if len(self._widths) > 2000:
                self._widths.clear()
            known = self._widths[font, text] = size.cx
        return known

    def _draw_plain(self, hdc: int, width: int, height: int, text: str, state: int) -> None:
        chosen = bool(state & ODS_SELECTED)
        self._fill(hdc, (0, 0, width, height),
                   self._system(COLOR_HIGHLIGHT if chosen else COLOR_WINDOW))
        _gdi.SelectObject(hdc, self._fonts["plain"])
        _gdi.SetTextColor(hdc, _user.GetSysColor(COLOR_HIGHLIGHTTEXT if chosen
                                                 else COLOR_WINDOWTEXT))
        _user.DrawTextW(hdc, text[:MOST], -1, wintypes.RECT(self._px(2), 0, width, height),
                        DT_SINGLELINE | DT_NOPREFIX | DT_EXPANDTABS)
        if state & ODS_FOCUS and not state & ODS_NOFOCUSRECT:
            _gdi.SetTextColor(hdc, 0)
            _user.DrawFocusRect(hdc, wintypes.RECT(0, 0, width, height))

    def _draw_look(self, hdc: int, width: int, height: int, look: Look, state: int) -> None:
        chosen = bool(state & ODS_SELECTED)
        focused = chosen and _user.GetFocus() == self._hwnd
        #: All of the focused row's words are Windows' highlighted text.
        self._highlight = self._system(COLOR_HIGHLIGHTTEXT) if focused else None
        back = (self._system(COLOR_HIGHLIGHT) if focused else CHOSEN_BACK if chosen
                else YOURS_BACK if look.kind == row_look.YOURS
                else DIVIDER_BACK if look.kind == row_look.DIVIDER
                else self._system(COLOR_WINDOW))
        self._fill(hdc, (0, 0, width, height), back)
        if chosen and not focused:
            self._fill(hdc, (0, 0, self._px(BAR), height), CHOSEN_BAR)
        left, right, y = self._px(LEFT), width - self._px(RIGHT), self._px(TOP)
        quiet = look.kind == row_look.QUIET
        lines_left = self.lines
        beside = look.kind != row_look.CHAT  # a message's cost or time, by its name
        if look.title or (beside and look.details):
            x = left
            if look.title:
                name = (SOFT if quiet else ACCENT if look.kind == row_look.AI else INK)
                x += self._write(hdc, look.title, (left, y, right, y + self._tall["title"]),
                                 "title", name, DT_SINGLELINE) + self._px(12)
            if beside:
                lower = y + self._tall["title"] - self._tall["detail"]
                self._write_details(hdc, look, x, right, max(y, lower - self._px(1)))
            y += self._tall["title"] + self._px(GAP)
            lines_left -= 1
        if not beside and look.details:
            self._write_details(hdc, look, left, right, y)
            y += self._tall["detail"] + self._px(GAP)
            lines_left -= 1
        if look.body and lines_left > 0:
            flags = (DT_WORDBREAK | DT_EDITCONTROL if lines_left > 1 else DT_SINGLELINE)
            self._write(hdc, look.body, (left, y, right, y + self._tall["body"] * lines_left),
                        "body", SOFT if quiet else INK, flags)

    def _write_details(self, hdc: int, look: Look, x: int, right: int, y: int) -> None:
        tones = {row_look.ALERT: ("strong", ALERT), row_look.NEWS: ("strong", ACCENT)}
        bottom = y + self._tall["detail"]
        between = "  \u00b7  "
        for number, (text, tone) in enumerate(look.details):
            font, colour = tones.get(tone, ("detail", SOFT))
            before = self._wide(hdc, between, "detail") if number else 0
            if right - x - before < min(self._px(45), self._wide(hdc, text, font)):
                return  # no room for enough of it to say anything
            if number:
                x += self._write(hdc, between, (x, y, right, bottom), "detail", SOFT,
                                 DT_SINGLELINE)
            x += self._write(hdc, text, (x, y, right, bottom), font, colour, DT_SINGLELINE)


def match_row_text(window: wx.Window) -> None:
    """``window``'s text a point bigger, as the messages above it are drawn.
    Windows only, where they are."""
    if sys.platform == "win32":
        font = window.GetFont()
        font.SetFractionalPointSize(font.GetFractionalPointSize() + 1)
        window.SetFont(font)
