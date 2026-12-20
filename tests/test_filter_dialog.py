"""View, Show Sessions, Filter Sessions (#548): the dialog itself."""
import ctypes
import sys

import pytest

from markers import atk, msaa
from thechatplace import session_filter as sf
from thechatplace.sessions import DESKTOP, IDLE, NEEDS_YOU, OWN, SessionInfo

wx = pytest.importorskip("wx")


def _info(key, state=IDLE, provider="claude", source=DESKTOP, archived=False):
    return SessionInfo(source=source, key=key, title=key, cwd="C:\\r", cli_session_id=key,
                       state=state, provider=provider, archived=archived)


CHATS = [_info("a", NEEDS_YOU), _info("b"), _info("c", provider="codex", source=OWN),
         _info("old", archived=True)]
CONTEXT = sf.Context(CHATS, ["Work"])


@pytest.fixture
def dialog(app):
    from thechatplace.ui.filter_dialog import SessionFilterDialog
    parent = wx.Frame(None)
    said = []
    flt = sf.DEFAULT.with_cleared(sf.AI, {"copilot"}).with_cleared("model", {"gpt-5"})
    made = SessionFilterDialog(parent, flt, CONTEXT, say=said.append)
    made.said = said
    yield made
    made.Destroy()
    parent.Destroy()


def _rows(checked):
    return [(item.name, checked.is_checked(i)) for i, item in enumerate(checked.items)]


def test_one_list_per_category_in_order_each_checked_as_the_filter_says(dialog):
    assert list(dialog.lists) == [c.id for c in sf.CATEGORIES]
    assert _rows(dialog.lists[sf.AI]) == [("Claude", True), ("Codex", True),
                                          ("GitHub Copilot", False)]
    assert _rows(dialog.lists[sf.SHOW]) == [("Current chats (not archived or hidden)", True),
                                            ("Archived", False), ("Hidden", False)]
    assert [name for name, _on in _rows(dialog.lists[sf.GROUP])] == ["Ungrouped", "Work"]
    assert dialog.count.GetValue() == "Shows 3 of 4 chats."


def test_each_list_is_the_platforms_own_checked_list_with_a_row_selected(dialog):
    for checked in dialog.lists.values():
        control = checked.control
        if sys.platform == "win32":
            # Windows' list view with check boxes, whose checks screen readers read.
            assert isinstance(control, wx.ListCtrl) and control.HasCheckBoxes()
            assert control.GetItemState(0, wx.LIST_STATE_FOCUSED) & wx.LIST_STATE_FOCUSED
            assert control.GetFirstSelected() == 0
        else:
            assert isinstance(control, wx.CheckListBox)
            assert control.GetSelection() == 0


def test_choices_change_the_count_and_the_filter(dialog):
    status = dialog.lists[sf.STATUS]
    for index, item in enumerate(status.items):
        status.check(index, item.id == "needs_you")
    dialog._update_count()
    assert dialog.count.GetValue() == "Shows 1 of 4 chats."
    chosen = dialog.chosen()
    assert chosen.cleared_in(sf.STATUS) == {"working", "idle"}
    assert chosen.cleared_in(sf.AI) == {"copilot"}
    # A category this release doesn't show is kept as it was.
    assert chosen.cleared_in("model") == {"gpt-5"}
    for index in range(len(status.items)):
        status.check(index, False)
    dialog._update_count()
    assert dialog.count.GetValue() == "Shows 0 chats: nothing checked under Status."


def test_reset_puts_every_list_back_and_says_so(dialog):
    dialog.lists[sf.SHOW].check(1, True)
    dialog.reset()
    assert _rows(dialog.lists[sf.AI]) == [("Claude", True), ("Codex", True),
                                          ("GitHub Copilot", True)]
    assert dialog.lists[sf.SHOW].cleared() == [sf.ARCHIVED, sf.HIDDEN]
    assert dialog.said == ["Every list is back to the default: every chat that isn't "
                           "archived or hidden."]
    assert dialog.count.GetValue() == "Shows 3 of 4 chats."
    # The default, as Clear Filter makes it: nothing kept from before that no
    # list shows (the fixture's "model", an AI with no chats just now).
    assert dialog.chosen() == sf.DEFAULT


def test_reset_counts_once_not_once_a_row(dialog, monkeypatch):
    counted = []
    real = dialog._update_count
    monkeypatch.setattr(dialog, "_update_count", lambda: counted.append(1) or real())
    for checked in dialog.lists.values():
        checked._on_change = dialog._update_count
    dialog.reset()
    assert counted == [1]


class _Key:
    def __init__(self, code, modifiers=False):
        self.code, self.modifiers, self.skipped = code, modifiers, False

    def GetKeyCode(self):
        return self.code

    def HasAnyModifiers(self):
        return self.modifiers

    def Skip(self):
        self.skipped = True


def test_enter_in_a_list_keeps_the_choices(dialog, monkeypatch):
    ended = []
    monkeypatch.setattr(dialog, "EndModal", ended.append)
    monkeypatch.setattr(wx.Window, "FindFocus",
                        staticmethod(lambda: dialog.lists[sf.AI].control))
    dialog.lists[sf.AI].check(0, False)
    dialog._on_key(_Key(wx.WXK_RETURN))
    assert ended == [wx.ID_OK]
    assert dialog.result.cleared_in(sf.AI) == {"claude", "copilot"}


def test_space_in_a_list_is_the_lists_own_off_a_mac(dialog, monkeypatch):
    """Windows' list view and GTK's take Space themselves: it's handed on."""
    monkeypatch.setattr(wx, "Platform", "__WXMSW__")
    monkeypatch.setattr(wx.Window, "FindFocus",
                        staticmethod(lambda: dialog.lists[sf.AI].control))
    space = _Key(wx.WXK_SPACE)
    dialog._on_key(space)
    assert space.skipped


def _mac_list(app, monkeypatch, changes):
    """A CheckedList as a Mac builds it (wx's CheckListBox), on any system."""
    from thechatplace.ui.filter_dialog import CheckedList
    monkeypatch.setattr(wx, "Platform", "__WXMAC__")
    parent = wx.Frame(None)
    items = sf.BY_ID[sf.AI].items(CONTEXT)
    checked = CheckedList(parent, "AI", items, [True, True, False],
                          lambda: changes.append(checked.cleared()))
    return parent, checked


def test_toggle_selected_flips_the_row_and_raises_a_clicks_event(app, monkeypatch):
    changes = []
    parent, checked = _mac_list(app, monkeypatch, changes)
    try:
        assert checked.toggle_selected() is True  # row 0, Claude, selected
        assert checked.is_checked(0) is False
        assert changes == [["claude", "copilot"]]  # the click's event, so the count follows
        assert checked.toggle_selected() is True
        assert checked.is_checked(0) is True and changes[-1] == ["copilot"]
        checked.control.SetSelection(wx.NOT_FOUND)
        assert checked.toggle_selected() is False and len(changes) == 2
    finally:
        parent.Destroy()


def test_space_on_a_mac_ticks_the_focused_list_once_per_press(dialog, monkeypatch):
    """The Mac branch of _on_key, with the list as a Mac builds it: Space
    toggles, a held-down repeat doesn't, and Space with a modifier, or on a
    button or the Count box, is handed on."""
    from thechatplace.ui import filter_dialog, mac_a11y
    changes = []
    parent, checked = _mac_list(dialog, monkeypatch, changes)
    try:
        monkeypatch.setitem(dialog.lists, sf.AI, checked)
        repeating = [False]
        monkeypatch.setattr(mac_a11y, "key_is_repeating", lambda: repeating[0])
        focus = [checked.control]
        monkeypatch.setattr(wx.Window, "FindFocus", staticmethod(lambda: focus[0]))
        monkeypatch.setattr(filter_dialog, "press_focused_button_on_a_mac", lambda e: False)
        space = _Key(wx.WXK_SPACE)
        dialog._on_key(space)
        assert not space.skipped and checked.is_checked(0) is False
        repeating[0] = True
        held = _Key(wx.WXK_SPACE)
        dialog._on_key(held)
        assert not held.skipped and checked.is_checked(0) is False  # not again
        repeating[0] = False
        shifted = _Key(wx.WXK_SPACE, modifiers=True)
        dialog._on_key(shifted)
        assert shifted.skipped and checked.is_checked(0) is False
        for elsewhere in (dialog.reset_btn, dialog.count):
            focus[0] = elsewhere
            other = _Key(wx.WXK_SPACE)
            dialog._on_key(other)
            assert other.skipped, elsewhere  # a button is still pressed by Space
    finally:
        parent.Destroy()


def test_ok_applies_the_filter_before_the_dialog_closes(app, monkeypatch):
    """So the window behind is right when focus goes back to it (bld02)."""
    from thechatplace.ui.filter_dialog import SessionFilterDialog
    parent = wx.Frame(None)
    order = []
    made = SessionFilterDialog(parent, sf.DEFAULT, CONTEXT,
                               apply=lambda flt: order.append(("applied", flt)))
    try:
        monkeypatch.setattr(made, "EndModal", lambda code: order.append(("closed", code)))
        made.lists[sf.AI].check(0, False)
        made.accept()
        assert order == [("applied", made.result), ("closed", wx.ID_OK)]
        assert made.result.cleared_in(sf.AI) == {"claude"}
    finally:
        made.Destroy()
        parent.Destroy()


@msaa
def test_the_count_is_windows_own_read_only_box_read_with_its_text(dialog):
    """JAWS read the app's own read-only rich box as "Contains text" and
    never the count (bld02), where it reads Windows' own box's text: so it's
    Windows' box, with no accessible of the app's, named by its label."""
    from comtypes.client import GetModule
    oleacc = GetModule("oleacc.dll")
    assert getattr(dialog.count, "_hub_accessible", None) is None
    accessible = ctypes.POINTER(oleacc.IAccessible)()
    objid_client = 0xFFFFFFFC
    assert ctypes.oledll.oleacc.AccessibleObjectFromWindow(
        ctypes.c_void_p(dialog.count.GetHandle()), ctypes.c_uint(objid_client),
        ctypes.byref(oleacc.IAccessible._iid_), ctypes.byref(accessible)) == 0
    role_system_text, state_system_readonly = 0x2A, 0x40
    assert accessible.accRole(0) == role_system_text
    assert accessible.accState(0) & state_system_readonly
    assert accessible.accName(0) == "Count:"
    assert accessible.accValue(0) == "Shows 3 of 4 chats."
    assert accessible.accKeyboardShortcut(0) == "Alt+c"


def test_the_labels_access_keys_are_all_different(dialog):
    labels = [w.GetLabel() for w in dialog.GetChildren()
              if isinstance(w, (wx.StaticText, wx.Button)) and "&" in w.GetLabel()]
    keys = [label[label.index("&") + 1].lower() for label in labels]
    assert len(keys) == len(set(keys)) and "r" in keys


def test_each_list_follows_its_label_in_tab_order(dialog):
    """Windows names a list from the label just before it."""
    children = list(dialog.GetChildren())
    for category in sf.CATEGORIES:
        control = dialog.lists[category.id].control
        before = children[children.index(control) - 1]
        assert isinstance(before, wx.StaticText) and before.GetLabel() == category.label


@msaa
def test_screen_readers_read_each_row_checked_or_not_through_msaa(dialog):
    """Asked as JAWS and NVDA ask, through oleacc: the list named from its
    label, and each row, as Windows' own list view with check boxes reports
    it, a check box (0x2C) that's checked (0x10) only when ticked, so it's
    read as checked or not checked."""
    from comtypes.client import GetModule
    oleacc = GetModule("oleacc.dll")
    control = dialog.lists[sf.AI].control
    accessible = ctypes.POINTER(oleacc.IAccessible)()
    objid_client = 0xFFFFFFFC
    assert ctypes.oledll.oleacc.AccessibleObjectFromWindow(
        ctypes.c_void_p(control.GetHandle()), ctypes.c_uint(objid_client),
        ctypes.byref(oleacc.IAccessible._iid_), ctypes.byref(accessible)) == 0
    role_system_list, role_system_checkbutton, state_system_checked = 0x21, 0x2C, 0x10
    assert accessible.accRole(0) == role_system_list
    # Windows' own name from the label before it, as for the app's other lists
    # Windows names ("Session list:").
    assert accessible.accName(0) == "AI:"
    assert accessible.accKeyboardShortcut(0) == "Alt+a"
    # The child count also has the list view's own (hidden) column header.
    rows = [(accessible.accName(i), accessible.accRole(i),
             bool(accessible.accState(i) & state_system_checked)) for i in (1, 2, 3)]
    assert rows == [("Claude", role_system_checkbutton, True),
                    ("Codex", role_system_checkbutton, True),
                    ("GitHub Copilot", role_system_checkbutton, False)]
    # Ticking one is reported as it changes.
    dialog.lists[sf.AI].check(2, True)
    assert accessible.accState(3) & state_system_checked


@atk
def test_orca_reads_each_list_by_its_name(dialog):
    from thechatplace.ui import gtk_a11y
    for category in sf.CATEGORIES:
        assert gtk_a11y.get_label(dialog.lists[category.id].control) == category.name
