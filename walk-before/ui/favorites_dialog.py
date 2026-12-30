"""Tools, Favorite Messages (Ctrl+B, #312): the messages you've marked,
from every chat, in one list.

Enter goes to the message in its chat. Copy Message copies it as it was
written, and Copy Code Block one of its code blocks, without opening the chat.
Everything here comes from the copy kept when it was marked, so it works for a
chat that's gone too.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Callable, Hashable, List, Optional, Sequence

import wx

from .. import announce
from ..favorites import FavoriteMessage
from ..list_model import Landing, ListState, Row
from ..ui_text import key_name, your_key
from .a11y import set_voiceover_menu
from .dialogs import (_end_modal_on_top, _read_only_text, ask_yes_no, press_focused_button_on_a_mac,
                      running_loop)
from .list_control import AccessibleList
from .sizes import dialog_size


#: The key of the list's one row when there are no favorites.
NONE_ROW: Hashable = ("no favorites",)


def empty_text() -> str:
    """The list's one row with none in it: a row, as JAWS says only "0 items"
    of an empty list and not its text. (Your own key for Favorite, or
    where it is in the menus if you took its key away.)"""
    return ("No favorite messages yet. On a message in a chat, "
            f"{key_name(your_key('Ctrl+D'))} adds it.")


@dataclass(frozen=True)
class FavoriteRow:
    favorite: FavoriteMessage
    #: What the list reads for it.
    text: str


class FavoriteMessagesDialog(wx.Dialog):
    """``problem(favorite)``: why its chat can't be gone to, or "".
    ``go(favorite, done)``: opens its chat on it, behind the dialog, and calls
    ``done`` once its messages are there. ``copy(text)``: whether it was copied. ``remove(favorite)``: whether it's
    a favorite no longer. ``choose(title, prompt, choices)``: which one, or
    None. ``say(text)`` speaks. After Go to Message, ``chosen`` is the
    favorite gone to."""

    def __init__(self, parent, rows: Sequence[FavoriteRow], *,
                 problem: Callable[[FavoriteMessage], str],
                 go: Callable[[FavoriteMessage, Callable[[], None]], None], copy: Callable[[str], bool],
                 remove: Callable[[FavoriteMessage], bool],
                 choose: Callable[[str, str, List[str]], Optional[int]],
                 say: Callable[[str], None]):
        super().__init__(parent, title="Favorite Messages", size=dialog_size(parent, 820, 560),
                         style=wx.DEFAULT_DIALOG_STYLE | wx.RESIZE_BORDER)
        self._rows = {r.favorite.id: r for r in rows}
        self._problem, self._go, self._copy, self._remove = problem, go, copy, remove
        self._choose, self._say = choose, say
        self.chosen: Optional[FavoriteMessage] = None
        sizer = wx.BoxSizer(wx.VERTICAL)
        sizer.Add(wx.StaticText(self, label="&Favorite messages:"), 0, wx.LEFT | wx.TOP, 8)
        self.favorites = AccessibleList(
            self, ListState("Favorite messages", description=self._count()),
            on_activate=lambda key: self.go(),
            on_move=lambda key: self._show())
        #: The list box itself.
        self.list = self.favorites.window
        sizer.Add(self.list, 1, wx.EXPAND | wx.LEFT | wx.RIGHT, 8)
        sizer.Add(wx.StaticText(self, label="&Message:"), 0, wx.LEFT | wx.TOP, 8)
        self.message = _read_only_text(self, "", "Message", min_height=150)
        sizer.Add(self.message, 1, wx.EXPAND | wx.LEFT | wx.RIGHT, 8)
        # Wraps rather than running past the edge at a large text size.
        # Close keeps its own width: the sizer's default stretches the last one.
        buttons = wx.WrapSizer(wx.HORIZONTAL, wx.REMOVE_LEADING_SPACES)
        self.go_btn = wx.Button(self, label="&Go to Message")
        self.go_btn.SetDefault()
        self.copy_btn = wx.Button(self, label="&Copy Message")
        self.code_btn = wx.Button(self, label="Copy Code &Block...")
        self.remove_btn = wx.Button(self, label="&Remove from Favorites")
        close = wx.Button(self, wx.ID_CANCEL, "C&lose")
        for button in (self.go_btn, self.copy_btn, self.code_btn, self.remove_btn, close):
            buttons.Add(button, 0, wx.RIGHT | wx.BOTTOM, 6)
        sizer.Add(buttons, 0, wx.EXPAND | wx.LEFT | wx.TOP, 8)
        self.SetSizer(sizer)
        self.SetEscapeId(wx.ID_CANCEL)
        self.go_btn.Bind(wx.EVT_BUTTON, lambda e: self.go())
        self.copy_btn.Bind(wx.EVT_BUTTON, lambda e: self.copy())
        self.code_btn.Bind(wx.EVT_BUTTON, lambda e: self.copy_code())
        self.remove_btn.Bind(wx.EVT_BUTTON, lambda e: self.remove())
        self.list.Bind(wx.EVT_CONTEXT_MENU, self._on_menu)
        set_voiceover_menu(self.list, self._on_menu)
        self.Bind(wx.EVT_CHAR_HOOK, self._on_key)
        self._write()
        self._show()
        wx.CallAfter(lambda: self and self.favorites.focus())

    # -- what it shows -------------------------------------------------------

    def _count(self) -> str:
        """The list's description. "" with none: its one row says so."""
        if not self._rows:
            return ""
        return f"{announce.counted(len(self._rows), 'message')}, the last one marked first"

    def _write(self):
        self.favorites.update([Row(key, r.text) for key, r in self._rows.items()]
                              or [Row(NONE_ROW, empty_text())])

    def _row(self) -> Optional[FavoriteRow]:
        return self._rows.get(self.favorites.focused_key)

    def _show(self):
        """The message you're on, in the box below the list."""
        row = self._row()
        self.message.ChangeValue(row.favorite.whole if row is not None else "")
        self.message.SetInsertionPoint(0)
        for button in (self.go_btn, self.copy_btn, self.remove_btn):
            button.Enable(row is not None)
        self.code_btn.Enable(row is not None and bool(row.favorite.code_blocks()))

    # -- what can be done ----------------------------------------------------

    def go(self):
        """Go to it in its chat, or say why not, and stay. The dialog closes
        once the chat is there behind it: closed first, the focus went back
        to the chat you came from, and JAWS read that one's message (#312).
        Escape closes it sooner, into the chat as it loads."""
        if self.chosen is not None:
            return  # on its way
        row = self._row()
        if row is None:
            self._say("No favorite message selected.")
            return
        problem = self._problem(row.favorite)
        if problem:
            self._say(problem)
            return
        self.chosen = row.favorite
        loop = running_loop()
        self._go(row.favorite, lambda: _end_modal_on_top(self, wx.ID_OK, loop))

    def copy(self):
        row = self._row()
        if row is None:
            self._say("No favorite message selected.")
            return
        self._say("Message copied." if self._copy(row.favorite.whole)
                  else "Couldn't open the clipboard.")

    def copy_code(self):
        """Its one code block, or the one you choose, exactly as written."""
        row = self._row()
        if row is None:
            self._say("No favorite message selected.")
            return
        blocks = row.favorite.code_blocks()
        if not blocks:
            self._say("This message has no code blocks.")
            return
        index = 0 if len(blocks) == 1 else self._choose(
            "Copy Code Block", "Copy which code block?", [b.row() for b in blocks])
        if index is None:
            return
        self._say(f"Copied {blocks[index].describe()}." if self._copy(blocks[index].code)
                  else "Couldn't open the clipboard.")

    def remove(self):
        row = self._row()
        if row is None:
            self._say("No favorite message selected.")
            return
        problem = self._problem(row.favorite)  # its transcript can be gone though it's listed
        if problem and not ask_yes_no(
                f"{problem} Once removed, this copy can't be brought back. "
                "Remove it from your favorites?", "Remove from Favorites", self, warning=True):
            return
        if not self._remove(row.favorite):
            return
        del self._rows[row.favorite.id]
        # From the button, the focus goes to the list: the row in its place is
        # read, and with the last one gone the button is about to be
        # unavailable.
        left = len(self._rows)
        if left:
            self.favorites.remove(row.favorite.id, focus=True)
        else:
            self.favorites.update([Row(NONE_ROW, empty_text())], Landing.on(NONE_ROW))
            self.favorites.focus()
        self.favorites.set_description(self._count())
        self._show()
        self._say(f"Removed from favorites. {left} left." if left else
                  "Removed from favorites. None left.")

    # -- keys and the menu ---------------------------------------------------

    def _on_key(self, event):
        if press_focused_button_on_a_mac(event):
            return
        key = event.GetKeyCode()
        if wx.Window.FindFocus() is self.list:
            plain = not event.HasAnyModifiers()
            # A Mac's Delete key sends Backspace.
            if key in (wx.WXK_DELETE, wx.WXK_NUMPAD_DELETE, wx.WXK_BACK) and plain:
                self.remove()
                return
            if (key in (ord("C"), ord("c")) and event.ControlDown()
                    and not event.ShiftDown() and not event.AltDown()):
                self.copy()
                return
            if (key == wx.WXK_F10 and event.ShiftDown() and not event.ControlDown()
                    and not event.AltDown()) or (key == wx.WXK_WINDOWS_MENU and plain):
                self._on_menu()
                return
        event.Skip()

    def menu(self) -> wx.Menu:
        """The list's context menu, for the row you're on."""
        menu = wx.Menu()
        row = self._row()
        for label, handler, enabled in (
                ("&Go to Message\tEnter", self.go, True),
                ("&Copy Message\tCtrl+C", self.copy, True),
                ("Copy Code &Block...", self.copy_code,
                 row is not None and bool(row.favorite.code_blocks())),
                ("&Remove from Favorites\tDelete", self.remove, True)):
            item = menu.Append(wx.ID_ANY, label)
            item.Enable(row is not None and enabled)
            menu.Bind(wx.EVT_MENU, lambda e, run=handler: run(), item)
        return menu

    def _on_menu(self, event=None):
        """A right-click, the Applications key, Shift+F10 or VO+Shift+M: for
        the row clicked, else the one you're on."""
        if not self._rows:
            self._say("No favorite messages.")
            return
        self.favorites.menu_wait_over()
        position = event.GetPosition() if event is not None else wx.DefaultPosition
        at = wx.Point(8, 8)
        if position != wx.DefaultPosition:
            at = self.list.ScreenToClient(position)
            index = self.list.HitTest(at)
            shown = self.favorites.shown_rows()
            if not 0 <= index < len(shown):
                return
            self.favorites.focus_on(shown[index].key)
        else:
            self.favorites.focus()
        menu = self.menu()
        try:
            self.favorites.popup_menu(menu, at)
        finally:
            menu.Destroy()
