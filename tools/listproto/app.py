"""The list prototype: one window, one list of chats, and the same
live-updating scenarios on whichever backing is chosen
(dev-notes/list-control.md). Not part of The Chat Place.

    python tools/listproto/app.py [--backing listbox|listbox-rows|listctrl|listctrl-virtual|dataview]

Every scenario is a key (the Scenario menu lists them). Each change happens a
second after its key, as a live update would, so the key itself is quiet and
what you hear is the list. Backing, on the menu bar, swaps the list's backing
in place, keeping the rows and your row.
"""
from __future__ import annotations

import argparse
import os
import sys
from typing import Dict, List, Optional

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

import wx  # noqa: E402

from listcontrol import BACKINGS, AccessibleList, Landing, ListState, Policy  # noqa: E402
from listcontrol.model import LAST  # noqa: E402
import scenarios as sc  # noqa: E402

#: How long after a scenario's key its change happens.
DELAY_MS = 1000
STREAM_MS = 400

ORDER = ["listbox", "listbox-rows", "listctrl", "listctrl-virtual", "dataview"]
LABELS = {
    "listbox": "&1 List box (today's control, contract enforced)",
    "listbox-rows": "&2 List box, rows as objects",
    "listctrl": "&3 List view (Windows' own)",
    "listctrl-virtual": "&4 List view, virtual",
    "dataview": "&5 Data view",
}


class ColumnsDialog(wx.Dialog):
    """Stands in for View, Session List Columns: a dialog over the list."""

    def __init__(self, parent):
        super().__init__(parent, title="Columns")
        sizer = wx.BoxSizer(wx.VERTICAL)
        sizer.Add(wx.StaticText(self, label="The rows are rewritten while this is open."), 0,
                  wx.ALL, 10)
        buttons = self.CreateStdDialogButtonSizer(wx.OK | wx.CANCEL)
        sizer.Add(buttons, 0, wx.ALL | wx.ALIGN_RIGHT, 10)
        self.SetSizerAndFit(sizer)
        self.FindWindow(wx.ID_OK).SetFocus()


class ProtoFrame(wx.Frame):
    def __init__(self, backing: str = "listbox", policy: Policy = Policy(),
                 start: int = sc.START_ROW):
        super().__init__(None, size=(900, 520))
        self.policy = policy
        self.chats: Dict[str, sc.Chat] = {c.key: c for c in sc.chats() + sc.new_chats() + sc.below_chats()}
        self.order: List[str] = [c.key for c in sc.chats()]
        self.sorted = False
        self.only: Optional[str] = None
        self.described = False
        self._stream: Optional[wx.CallLater] = None
        #: Measuring: scenarios act at once, and the dialog closes itself.
        self.immediate = False
        self._in_menu = False
        self.dialog_closes_after = 0

        self.panel = wx.Panel(self)
        self.before = wx.Button(self.panel, label="&Before")
        self.label = wx.StaticText(self.panel, label="&Chats:")
        self.lst: Optional[AccessibleList] = None
        self.after = wx.Button(self.panel, label="&After")
        self.sizer = wx.BoxSizer(wx.VERTICAL)
        self.sizer.Add(self.before, 0, wx.ALL, 6)
        self.sizer.Add(self.label, 0, wx.LEFT | wx.TOP, 6)
        self.sizer.Add(self.after, 0, wx.ALL, 6)
        self.panel.SetSizer(self.sizer)
        self.CreateStatusBar()
        self._menus()
        self._make_list(backing)
        self.lst.update(self.rows(), landing=Landing.on(self.order[start]))
        self.Bind(wx.EVT_CLOSE, self._closing)

    # -- the list ----------------------------------------------------------------------

    def _make_list(self, backing: str) -> None:
        old_rows, key = None, None
        if self.lst is not None:
            old_rows, key = self.lst.rows, self.lst.focused_key
            had_focus = self.lst.has_focus()
            self.sizer.Detach(self.lst.window)
            self.lst.destroy()
        else:
            had_focus = False
        self.backing = backing
        self.lst = AccessibleList(self.panel, ListState("Chats", empty_text="No chats"),
                                  backing, self.policy, on_activate=self._opened)
        # Between its label and After, on screen and in the Tab order.
        self.sizer.Insert(2, self.lst.window, 1, wx.EXPAND | wx.ALL, 6)
        self.lst.window.MoveAfterInTabOrder(self.label)
        self.lst.focus_window.Bind(wx.EVT_CONTEXT_MENU, self._context_menu)
        self.panel.Layout()
        self.SetTitle(f"List prototype: {BACKINGS[backing].title}")
        self.SetStatusText(f"Backing: {BACKINGS[backing].title}")
        if old_rows is not None:
            self.lst.update(old_rows, landing=Landing.on(key) if key is not None else Landing())
            if had_focus:
                self.lst.focus()
        for name, item in self.backing_items.items():
            item.Check(name == backing)

    def visible(self) -> List[sc.Chat]:
        keys = [k for k in self.order if self.only is None or self.chats[k].folder == self.only]
        if self.sorted:
            keys.sort(key=lambda k: self.chats[k].title.lower())
        return [self.chats[k] for k in keys]

    def rows(self):
        return sc.rows(self.visible())

    def push(self, landing: Landing = Landing(), announce=()) -> None:
        self.lst.update(self.rows(), landing=landing, announce=announce)

    def mine(self) -> Optional[sc.Chat]:
        """The chat you're on, for a live change to it."""
        key = self.lst.focused_key
        return self.chats.get(key) if key is not None else None

    def target(self) -> Optional[sc.Chat]:
        """The chat a command acts on: the one you were on when its menu (or
        shortcut key) opened, whatever moved under the menu (#826)."""
        key = self.lst.command_key()
        return self.chats.get(key) if key is not None else None

    # -- menus ---------------------------------------------------------------------------

    def _menus(self) -> None:
        bar = wx.MenuBar()
        file_menu = wx.Menu()
        file_menu.Append(wx.ID_EXIT, "E&xit")
        self.Bind(wx.EVT_MENU, lambda e: self.Close(), id=wx.ID_EXIT)
        bar.Append(file_menu, "&File")

        scenario = wx.Menu()
        handlers = [self.s_load, self.s_add_above, self.s_remove_above, self.s_status,
                    self.s_stream, self.s_announced, self.s_filter, self.s_sort,
                    self.s_description, self.s_below, self.s_dialog, self.s_menu]
        for (key, label, _heard), handler in zip(sc.SCENARIOS, handlers):
            item = scenario.Append(wx.ID_ANY, f"{label}\t{key}")
            self.Bind(wx.EVT_MENU, lambda e, h=handler: h(), item)
        scenario.AppendSeparator()
        goes = scenario.Append(wx.ID_ANY, "Your chat goes in t&wo seconds\tCtrl+Shift+M")
        self.Bind(wx.EVT_MENU, lambda e: self.s_goes_soon(), goes)
        reset = scenario.Append(wx.ID_ANY, "R&eset the rows\tCtrl+R")
        self.Bind(wx.EVT_MENU, lambda e: self.s_reset(), reset)
        bar.Append(scenario, "&Scenario")

        view = wx.Menu()
        by_title = view.Append(wx.ID_ANY, "Sort by &Title, or back")
        self.Bind(wx.EVT_MENU, lambda e: self.sort_now(), by_title)
        weather = view.Append(wx.ID_ANY, "Show only &WeatherApp, or all")
        self.Bind(wx.EVT_MENU, lambda e: self.filter_now(), weather)
        view.AppendSeparator()
        open_it = view.Append(wx.ID_ANY, "&Open the chat you're on")
        self.Bind(wx.EVT_MENU, lambda e: self._opened(self.lst.command_key()), open_it)
        bar.Append(view, "&View")

        backing_menu = wx.Menu()
        self.backing_items = {}
        for name in ORDER:
            item = backing_menu.AppendRadioItem(wx.ID_ANY, LABELS[name])
            self.backing_items[name] = item
            self.Bind(wx.EVT_MENU, lambda e, n=name: self._make_list(n), item)
        bar.Append(backing_menu, "Bac&king")

        help_menu = wx.Menu()
        about = help_menu.Append(wx.ID_ABOUT, "&About this backing")
        self.Bind(wx.EVT_MENU, self._about, about)
        bar.Append(help_menu, "&Help")
        self.SetMenuBar(bar)

    def _about(self, _event):
        wx.MessageBox(f"Backing: {BACKINGS[self.backing].title}.\n"
                      f"Policy: your row's changes {self.policy.focused_row}; "
                      f"rows above yours {self.policy.renumber}.",
                      "About this backing", wx.OK, self)

    def _context_menu(self, _event=None):
        menu = wx.Menu()
        opened = menu.Append(wx.ID_ANY, "&Open")
        hide = menu.Append(wx.ID_ANY, "&Hide this chat")
        # Bound on the menu, so they go with it.
        menu.Bind(wx.EVT_MENU, lambda e: self._opened(self.lst.command_key()), opened)
        menu.Bind(wx.EVT_MENU, lambda e: self._hide(), hide)
        self.lst.popup_menu(menu)
        menu.Destroy()

    def _opened(self, key):
        chat = self.chats.get(key)
        if chat is None:
            return
        if chat.key not in self.order:
            # It went while the menu was open: say so; never open another.
            self.SetStatusText(f"{chat.title} isn't in the list any more")
            return
        self.SetStatusText(f"Opened {chat.title}")

    def _hide(self):
        chat = self.target()
        if chat is None:
            return
        if chat.key not in self.order:
            self.SetStatusText(f"{chat.title} isn't in the list any more")
            return
        self.order.remove(chat.key)
        self.SetStatusText(f"Hid {chat.title}")
        self.push()

    def later(self, fn, ms: int = DELAY_MS):
        """``fn`` after ``ms``, as a live update comes. Measuring
        (``measure.py``) runs it at once."""
        if self.immediate:
            fn()
            return None
        return wx.CallLater(ms, fn)

    # -- scenarios -----------------------------------------------------------------------

    def s_load(self):
        self.lst.set_busy("Loading chats…")
        self.later(lambda: self.push(landing=Landing(LAST)), 1500)

    def s_add_above(self):
        def run():
            mine = self.mine()
            at = self.order.index(mine.key) if mine and mine.key in self.order else 0
            new = [c.key for c in sc.new_chats()]
            if any(k in self.order for k in new):
                self.order = [k for k in self.order if k not in new]
            else:
                self.order[max(0, at - 1):max(0, at - 1)] = new
            self.push()
        self.later(run)

    def s_remove_above(self):
        def run():
            visible = [c.key for c in self.visible()]
            mine = self.lst.focused_key
            at = visible.index(mine) if mine in visible else 0
            if at > 0:
                self.order.remove(visible[at - 1])
                self.push()
        self.later(run)

    def s_status(self):
        def run():
            chat = self.mine()
            if chat is not None:
                cycle = ["idle", "working", "needs you"]
                chat.status = cycle[(cycle.index(chat.status) + 1) % 3 if chat.status in cycle else 0]
                self.push()
        self.later(run)

    def s_stream(self):
        chat = self.mine()
        if chat is None:
            return

        def piece(n):
            if n < len(sc.PIECES):
                chat.status, chat.last = "working", sc.PIECES[n]
                self.push()
                self._stream = self.later(lambda: piece(n + 1), STREAM_MS)
            else:
                chat.status = "idle"
                self.push()
        self.later(lambda: piece(0))

    def s_announced(self):
        def run():
            chat = self.mine()
            if chat is not None:
                chat.status = "needs you" if chat.status != "needs you" else "idle"
                self.push(announce=[chat.key])
        self.later(run)

    def filter_now(self):
        self.only = None if self.only else "WeatherApp"
        self.push()

    def s_filter(self):
        self.later(self.filter_now)

    def sort_now(self):
        self.sorted = not self.sorted
        self.push()

    def s_sort(self):
        self.later(self.sort_now)

    def s_description(self):
        def run():
            self.described = not self.described
            self.lst.set_description("2 working, 2 need you" if self.described else "")
        self.later(run)

    def s_below(self):
        def run():
            # The last chat goes and another comes at the end; pressed again,
            # the other way round. Both below yours unless you're at the end.
            if "notes" in self.order:
                self.order.remove("notes")
                self.order.append("plan")
            else:
                if "plan" in self.order:
                    self.order.remove("plan")
                self.order.append("notes")
            self.push()
        self.later(run)

    def s_dialog(self):
        def during():
            for chat in self.chats.values():
                chat.last = "" if chat.last == "checked" else "checked"
            self.push()
        wx.CallLater(800, during)
        dialog = ColumnsDialog(self)
        if self.dialog_closes_after:
            wx.CallLater(self.dialog_closes_after, dialog.EndModal, wx.ID_OK)
        try:
            dialog.ShowModal()
        finally:
            dialog.Destroy()

    def s_menu(self):
        def during():
            if not self._in_menu:
                return  # the menu was closed first: nothing goes (bld04's step 26)
            chat = self.mine()
            if chat is not None and chat.key in self.order:
                self.order.remove(chat.key)
                self.SetStatusText(f"{chat.title} went while the menu was open")
                self.push()
        wx.CallLater(800, during)
        self._in_menu = True
        try:
            self._context_menu()
        finally:
            self._in_menu = False

    def s_goes_soon(self):
        """The chat you're on goes two seconds from now: open a menu meanwhile
        and choose a command, to hear which chat it acts on."""
        key = self.lst.focused_key

        def run():
            if key in self.order:
                self.order.remove(key)
                self.SetStatusText(f"{self.chats[key].title} went")
                self.push()
        self.later(run, 2000)

    def s_reset(self):
        self.chats = {c.key: c for c in sc.chats() + sc.new_chats() + sc.below_chats()}
        self.order = [c.key for c in sc.chats()]
        self.sorted, self.only = False, None
        self.push()

    def _closing(self, event):
        if self._stream is not None and self._stream.IsRunning():
            self._stream.Stop()
        event.Skip()


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--backing", choices=ORDER, default="listbox")
    parser.add_argument("--focused-row", choices=["quiet", "announce"], default="quiet")
    parser.add_argument("--renumber", choices=["report", "silent"], default="report")
    parser.add_argument("--start", type=int, default=sc.START_ROW)
    args = parser.parse_args(argv)
    app = wx.App()
    frame = ProtoFrame(args.backing, Policy(args.focused_row, args.renumber), args.start)
    frame.Show()
    frame.lst.focus()
    app.MainLoop()
    return 0


if __name__ == "__main__":
    sys.exit(main())
