"""View, Show Sessions, Filter Sessions (#548): which chats the session list
shows, as one list of check boxes per category (``session_filter.CATEGORIES``).

Each category is one Tab stop, its items are arrowed through, and Space ticks
or clears one: the way a native checked list works, in the native control.
On Windows that's the list view with check boxes (a report list with one
column and no header), which JAWS and NVDA read as checked or not checked as
they do anywhere in Windows. wx's own CheckListBox isn't used there: it's an
owner-drawn list box, and nothing tells a screen reader that its rows can be
checked. On a Mac and on Linux, wx's CheckListBox is the system's own table
with a check box in each row, so it's used as it is, except that on a Mac
it doesn't take Space: the dialog adds that key itself (``_on_key``).

The count line under the lists follows the choices; OK (or Enter) keeps them,
Cancel (or Escape) leaves the filter as it was, and Reset puts every list
back to the default without closing.
"""
from __future__ import annotations

from typing import Callable, Dict, List, Optional

import wx

from .. import session_filter as sf
from . import mac_a11y
from .a11y import set_accessible_name
from .dialogs import _fit_width, press_focused_button_on_a_mac
from .sizes import dialog_size, dip_width

#: The most rows a list is tall enough for; a longer one (many groups) scrolls.
MOST_ROWS = 8


class CheckedList:
    """One category's list: the native checked list for the platform (see
    the module's docstring), with the same few calls on each."""

    def __init__(self, parent: wx.Window, name: str, items: List[sf.Item], checked: List[bool],
                 on_change: Callable[[], None], max_width: Optional[int] = None):
        """``max_width``: the widest the list may ask to be, for a dialog
        whose rows can be sentences (Muse Code's Answer, #701); a row wider
        is cut off in view, and still read whole."""
        self.items = list(items)
        self._on_change = on_change
        self._quiet = False
        names = [item.name for item in self.items]
        rows = max(1, min(len(names), MOST_ROWS))
        if wx.Platform == "__WXMSW__":
            control = wx.ListCtrl(parent, style=wx.LC_REPORT | wx.LC_NO_HEADER | wx.LC_SINGLE_SEL)
            control.EnableCheckBoxes(True)
            control.InsertColumn(0, name)
            for index, text in enumerate(names):
                control.InsertItem(index, text)
                control.CheckItem(index, checked[index])
            row_height = (control.GetItemRect(0).height if names
                          else control.GetCharHeight() + dip_width(control, 6))
            control.Bind(wx.EVT_LIST_ITEM_CHECKED, self._changed)
            control.Bind(wx.EVT_LIST_ITEM_UNCHECKED, self._changed)
            control.Bind(wx.EVT_SIZE, self._fill_width)
        else:
            control = wx.CheckListBox(parent, choices=names)
            for index, value in enumerate(checked):
                control.Check(index, value)
            row_height = control.GetCharHeight() + dip_width(control, 8)
            control.Bind(wx.EVT_CHECKLISTBOX, self._changed)
        self.control = control
        widest = max((control.GetTextExtent(text).width for text in names), default=0)
        width = max(dip_width(control, 150), widest + dip_width(control, 48))
        if max_width is not None:
            width = min(width, max_width)
        control.SetMinSize(wx.Size(width, rows * row_height + dip_width(control, 8)))
        set_accessible_name(control, name)
        self.select(0)

    def _fill_width(self, event):
        event.Skip()
        # The one column as wide as the list, so no name is cut off at its
        # edge and there's no sideways scroll bar.
        self.control.SetColumnWidth(0, max(self.control.GetClientSize().width, 1))

    def _changed(self, event):
        event.Skip()
        # Windows raises these for a check set in code too (``check``).
        if not self._quiet:
            self._on_change()

    def select(self, index: int) -> None:
        """The row a screen reader starts on when the list is reached: a list
        with nothing selected would be read as a list and no row."""
        if not 0 <= index < len(self.items):
            return
        if isinstance(self.control, wx.ListCtrl):
            both = wx.LIST_STATE_SELECTED | wx.LIST_STATE_FOCUSED
            self.control.SetItemState(index, both, both)
        else:
            self.control.SetSelection(index)

    def is_checked(self, index: int) -> bool:
        if isinstance(self.control, wx.ListCtrl):
            return self.control.IsItemChecked(index)
        return self.control.IsChecked(index)

    def check(self, index: int, value: bool) -> None:
        """Set a row's check without counting it as a change of yours."""
        self._quiet = True
        try:
            if isinstance(self.control, wx.ListCtrl):
                self.control.CheckItem(index, value)
            else:
                self.control.Check(index, value)
        finally:
            self._quiet = False

    def cleared(self) -> List[str]:
        return [item.id for index, item in enumerate(self.items) if not self.is_checked(index)]

    def toggle_selected(self) -> bool:
        """Space on a Mac (#548): tick or clear the selected row, as a click
        on its box does, raising the same event, so the count and what
        VoiceOver reads (the row's check box, 1 or 0) follow. wx's
        CheckListBox doesn't take Space on macOS (CI's VoiceOver test);
        Windows' list view takes it itself. True if there was a row to toggle;
        False for Windows' list view, which this never has to do."""
        index = self.control.GetSelection() if isinstance(self.control, wx.CheckListBox) else -1
        if not 0 <= index < len(self.items):
            return False
        self.control.Check(index, not self.control.IsChecked(index))
        event = wx.CommandEvent(wx.wxEVT_CHECKLISTBOX, self.control.GetId())
        event.SetInt(index)
        event.SetEventObject(self.control)
        self.control.GetEventHandler().ProcessEvent(event)
        return True


class SessionFilterDialog(wx.Dialog):
    """``flt``: the filter now. ``context``: the chats and groups the lists
    and the count are built from. ``say(text)`` speaks (Reset says what it
    did, since pressing a button otherwise says nothing). After OK,
    ``result`` is the filter chosen. ``apply(flt)``, if given, is called with
    it before the dialog closes, so the window behind is already right when
    Windows gives it the focus back: changed after, JAWS read an old chat,
    as it does Windows' own controls in the same order (bld02's acceptance
    test)."""

    def __init__(self, parent, flt: sf.SessionFilter, context: sf.Context,
                 say: Optional[Callable[[str], None]] = None,
                 apply: Optional[Callable[[sf.SessionFilter], None]] = None):
        super().__init__(parent, title="Filter Sessions", size=dialog_size(parent, 720, 520),
                         style=wx.DEFAULT_DIALOG_STYLE | wx.RESIZE_BORDER)
        self._start = flt
        self._was_reset = False
        self._context = context
        self._say = say or (lambda text: None)
        self._apply = apply
        self.result: Optional[sf.SessionFilter] = None
        self.lists: Dict[str, CheckedList] = {}
        sizer = wx.BoxSizer(wx.VERTICAL)
        columns = wx.WrapSizer(wx.HORIZONTAL)
        for category in sf.CATEGORIES:
            items = category.items(context)
            cleared = flt.cleared_in(category.id)
            column = wx.BoxSizer(wx.VERTICAL)
            # The label just before its list, which Windows names the list from.
            column.Add(wx.StaticText(self, label=category.label), 0, wx.BOTTOM, 4)
            checked = CheckedList(self, category.name, items,
                                  [item.id not in cleared for item in items], self._update_count)
            column.Add(checked.control, 1, wx.EXPAND)
            columns.Add(column, 0, wx.EXPAND | wx.ALL, 8)
            self.lists[category.id] = checked
        sizer.Add(columns, 1, wx.EXPAND)
        sizer.Add(wx.StaticText(self, label="&Count:"), 0, wx.LEFT | wx.RIGHT, 8)
        # Windows' own read-only box, named by the label just before it, with
        # no accessible of the app's: JAWS read the app's read-only rich box
        # (``_read_only_text``) as "Contains text" and never the count, where
        # it reads Windows' own box's text every time (bld02's acceptance test).
        self.count = wx.TextCtrl(self, style=wx.TE_MULTILINE | wx.TE_READONLY | wx.TE_NO_VSCROLL)
        self.count.SetMinSize(wx.Size(-1, dip_width(self, 28)))
        if wx.Platform == "__WXMSW__":
            self.count.SetName("Count")
        else:
            set_accessible_name(self.count, "Count")
        sizer.Add(self.count, 0, wx.EXPAND | wx.LEFT | wx.RIGHT, 8)
        buttons = wx.BoxSizer(wx.HORIZONTAL)
        self.reset_btn = wx.Button(self, label="&Reset")
        self.reset_btn.Bind(wx.EVT_BUTTON, lambda e: self.reset())
        buttons.Add(self.reset_btn, 0)
        buttons.AddStretchSpacer()
        ok = wx.Button(self, wx.ID_OK, "OK")
        ok.SetDefault()
        ok.Bind(wx.EVT_BUTTON, lambda e: self.accept())
        buttons.Add(ok, 0, wx.RIGHT, 6)
        buttons.Add(wx.Button(self, wx.ID_CANCEL, "Cancel"), 0)
        sizer.Add(buttons, 0, wx.EXPAND | wx.ALL, 8)
        self.SetSizer(sizer)
        self.SetEscapeId(wx.ID_CANCEL)
        self.Bind(wx.EVT_CHAR_HOOK, self._on_key)
        self._update_count()
        _fit_width(self)
        first = self.lists[sf.CATEGORIES[0].id].control
        wx.CallAfter(lambda: first and first.SetFocus())

    def chosen(self) -> sf.SessionFilter:
        """The filter the lists say now. What's cleared that no list shows
        (a category or an item this release doesn't know, an AI with no chats
        just now) is kept, unless Reset was pressed: then it's the default,
        as Clear Filter makes it."""
        start = sf.DEFAULT if self._was_reset else self._start
        flt = start
        for category_id, checked in self.lists.items():
            shown = {item.id for item in checked.items}
            unseen = start.cleared_in(category_id) - shown
            flt = flt.with_cleared(category_id, unseen | set(checked.cleared()))
        return flt

    def _update_count(self):
        self.count.SetValue(sf.count_line(self.chosen(), self._context))

    def reset(self):
        self._was_reset = True
        for category_id, checked in self.lists.items():
            cleared = sf.DEFAULT.cleared_in(category_id)
            for index, item in enumerate(checked.items):
                checked.check(index, item.id not in cleared)
        self._update_count()
        self._say("Every list is back to the default: every chat that isn't archived or hidden.")

    def accept(self):
        self.result = self.chosen()
        if self._apply is not None:
            self._apply(self.result)
        self.EndModal(wx.ID_OK)

    def _on_key(self, event):
        if press_focused_button_on_a_mac(event):
            return
        focus = wx.Window.FindFocus()
        if (event.GetKeyCode() in (wx.WXK_RETURN, wx.WXK_NUMPAD_ENTER)
                and not event.HasAnyModifiers() and not isinstance(focus, wx.Button)):
            # Enter in a list keeps the choices, as in any dialog, rather
            # than activating the row.
            self.accept()
            return
        if (wx.Platform == "__WXMAC__" and event.GetKeyCode() == wx.WXK_SPACE
                and not event.HasAnyModifiers()):
            # Only the key: a row has to be tickable from the keyboard
            # without a screen reader, and on a Mac wx's list doesn't do it.
            checked = next((c for c in self.lists.values() if c.control is focus), None)
            if checked is not None:
                if mac_a11y.key_is_repeating():
                    return  # held down: once per press, as a native box changes
                if checked.toggle_selected():
                    return
        event.Skip()
