"""The main window's access keys work from every control in it (bld12's
acceptance test): Alt+L and Alt+M did nothing from the reply area, a panel of
its own whose dialog manager knew only its own labels."""
import pytest

wx = pytest.importorskip("wx")

from thechatplace import platform_paths  # noqa: E402

import fake_env  # noqa: E402
from fake_env import FakeRunner, now_ms, pump  # noqa: E402
from markers import windows_dialogs  # noqa: E402

#: The Alt bit of a key's flags, as Windows gives them with the key.
ALT_FLAG = 0x20000000


@pytest.fixture
def env(tmp_path, monkeypatch, app):
    return fake_env.install(tmp_path, monkeypatch.setattr)


@pytest.fixture
def frame(env, monkeypatch):
    from thechatplace.own_store import OwnSession, OwnSessionStore
    from thechatplace.ui import main_frame
    from thechatplace.ui.main_frame import MainFrame
    FakeRunner.instances = []
    monkeypatch.setattr(main_frame, "TurnRunner", FakeRunner)
    monkeypatch.setattr(platform_paths, "find_claude",
                        lambda: platform_paths.ClaudeLookup("claude.exe"))
    folder = env["tmp"] / "Scratch"
    folder.mkdir()
    store = OwnSessionStore(env["tmp"] / "own.json")
    store.add(OwnSession("own-1", "Keys probe", str(folder), last_activity_ms=now_ms()))
    window = MainFrame(store=store, check_updates_at_start=False)
    assert pump(lambda: window.session_list.GetCount() == 1)
    yield window
    fake_env.close_frame(window)


def _event(char, control=False, shift=False, kind=wx.wxEVT_CHAR):
    event = wx.KeyEvent(kind)
    code = ord(char) if isinstance(char, str) else char
    event.SetKeyCode(code)
    # As wx gives them: the arrows, F keys and the like have no character.
    event.SetUnicodeKey(code if code < wx.WXK_START else wx.WXK_NONE)
    event.SetAltDown(True)
    event.SetControlDown(control)
    event.SetShiftDown(shift)
    return event


def _alt(frame, focus, char, control=False, shift=False):
    """Alt+``char`` reaching ``focus`` as a character, as it does once the
    reply area's own dialog manager has no access key for it. True if it was
    taken there."""
    event = _event(char, control, shift)
    event.SetEventObject(focus)
    focus.GetEventHandler().ProcessEvent(event)
    return not event.GetSkipped()


def _taken_as_access_key(frame, focus, char, control=False):
    """Whether the reply area's access key handling takes Alt+``char`` (only
    that, so a key of another job, such as Alt+Enter's Properties, isn't run)."""
    return frame._window_access_key(_event(char, control), focus)


@pytest.fixture
def asked(monkeypatch):
    """What Windows' dialog manager was asked to do, instead of doing it."""
    calls = []

    def press(container, focus, char, flags):
        calls.append((container, focus, char))
        return True
    monkeypatch.setattr(platform_paths, "press_access_key", press)
    monkeypatch.setattr(wx, "Platform", "__WXMSW__")
    # The test's window is never shown: as if it were.
    monkeypatch.setattr(wx.Window, "IsShownOnScreen", lambda self: True)
    return calls


def test_a_hidden_or_disabled_control_or_a_panel_leaves_the_key_to_wx(frame, monkeypatch, asked):
    """wx won't ask the dialog manager then, which can loop for ever looking for a
    control (MSWSafeIsDialogMessage), and neither does this."""
    assert not _taken_as_access_key(frame, frame.own_reply, "L")
    frame.send_btn.Disable()
    assert not _taken_as_access_key(frame, frame.send_btn, "L")
    frame.send_btn.Enable()
    monkeypatch.setattr(wx.Window, "IsShownOnScreen", lambda self: self is not frame.stop_btn)
    assert not _taken_as_access_key(frame, frame.stop_btn, "L")
    assert _taken_as_access_key(frame, frame.send_btn, "L")
    assert len(asked) == 1


def test_an_access_key_in_the_reply_area_goes_to_the_whole_windows_dialog_manager(
        frame, monkeypatch, asked):
    root = frame.session_view.GetHandle()
    # A text box: the character its area's dialog manager passes on.
    for control in (frame.reply_text, frame.desktop_note):
        assert _alt(frame, control, "l")
        assert asked[-1] == (root, control.GetHandle(), "l")
    # A button or the list: the key as it goes down, in the window's key hook.
    for control in (frame.send_btn, frame.stop_btn, frame.commands_btn, frame.attach_btn,
                    frame.attach_list, frame.reply_claude_btn, frame.continue_btn):
        assert _hook(frame, monkeypatch, control, "M")
        assert asked[-1] == (root, control.GetHandle(), "M")
    # Shift with it is still an access key, as Windows has it; so are numbers.
    assert _alt(frame, frame.reply_text, "M", shift=True)
    assert _alt(frame, frame.reply_text, "7")
    assert len(asked) == 11


def _hook(frame, monkeypatch, focus, char):
    """Alt+``char`` going down with ``focus`` focused, through the window's
    key hook. True if the hook took it."""
    monkeypatch.setattr(wx.Window, "FindFocus", staticmethod(lambda: focus))
    event = _event(char, kind=wx.wxEVT_CHAR_HOOK)
    frame._on_char_hook(event)
    return not event.GetSkipped()


def test_a_text_boxs_key_going_down_is_left_alone(frame, monkeypatch, asked):
    """In a text box only the character its area's dialog manager passes on
    is asked about: the key down still reaches Your message, whose Alt+X
    turns a character code into the character (it didn't while the key down
    was taken in the window's key hook)."""
    for box in (frame.reply_text, frame.desktop_note):
        for code in ("X", "L"):
            assert not _hook(frame, monkeypatch, box, code)
    assert asked == []


def test_with_no_access_key_anywhere_the_character_goes_on_to_the_menus(frame, monkeypatch):
    """Windows' dialog manager hands an unknown character straight back to the
    control: then it goes on, so Alt+F still opens the File menu."""
    monkeypatch.setattr(wx, "Platform", "__WXMSW__")
    monkeypatch.setattr(wx.Window, "IsShownOnScreen", lambda self: True)
    passed_on = []

    def press(container, focus, char, flags):
        # As Windows does with no match: the character back to the control.
        passed_on.append(_alt(frame, frame.reply_text, char))
        return True
    monkeypatch.setattr(platform_paths, "press_access_key", press)
    assert _alt(frame, frame.reply_text, "f")
    assert passed_on == [False]  # skipped: on to wx, and the menu bar
    assert frame._passing_access_key is False


def test_keys_that_arent_access_keys_or_come_from_elsewhere_go_on_as_before(
        frame, monkeypatch, asked):
    # Already the whole window's dialog manager's, from the lists and the rest.
    for control in (frame.session_list, frame.chat_list, frame.new_btn, frame.activity_check,
                    frame.refresh_btn):
        assert not _taken_as_access_key(frame, control, "L")
    # Ctrl+Alt is AltGr on many keyboards, which types a character.
    assert not _taken_as_access_key(frame, frame.reply_text, "L", control=True)
    # Alt+Space is the window's menu; Alt+Enter (Properties), Alt+Backspace
    # and the arrows are keys of their own.
    for code in (wx.WXK_SPACE, wx.WXK_RETURN, wx.WXK_BACK, wx.WXK_UP, wx.WXK_F4):
        assert not _taken_as_access_key(frame, frame.reply_text, code)
    assert not _taken_as_access_key(frame, None, "L")
    # Plain typing in Your message goes on as typing.
    plain = wx.KeyEvent(wx.wxEVT_CHAR)
    plain.SetKeyCode(ord("l"))
    plain.SetUnicodeKey(ord("l"))
    plain.SetEventObject(frame.reply_text)
    frame.reply_text.GetEventHandler().ProcessEvent(plain)
    assert plain.GetSkipped()
    assert asked == []


def test_off_windows_access_keys_are_left_to_the_system(frame, monkeypatch, asked):
    monkeypatch.setattr(wx, "Platform", "__WXGTK__")
    assert not _taken_as_access_key(frame, frame.reply_text, "L")
    assert asked == []


def test_an_access_key_from_the_status_bar_goes_to_the_windows_dialog_manager(
        frame, monkeypatch, asked):
    """0.6.7 bld04's acceptance test (#870): after Go to Status Bar, Alt+L,
    Alt+M and Alt+Y did nothing. The status bar is the window's own child,
    outside the panel whose dialog manager knows the labels, so the key is
    given to that as if it came from the session list, which is in it."""
    root = frame.session_view.GetHandle()
    inside = frame.session_list.GetHandle()
    parts = frame.status_parts.shown()
    assert frame.status_text in parts and frame.status_session in parts
    for part in (frame.status_text, frame.status_session):
        for char in ("L", "M"):
            assert _hook(frame, monkeypatch, part, char)
            assert asked[-1] == (root, inside, char)
    assert len(asked) == 4
    # A button in the status bar, as its text parts.
    button = frame.status_parts.get("needs_you")
    button.SetLabel("1 session needs you")
    button.Show()
    assert _hook(frame, monkeypatch, button, "L")
    assert asked[-1] == (root, inside, "L")
    # A button's own key in the panel is one too (New, Refresh).
    key = _access_key_of(frame.refresh_btn)
    assert key and _hook(frame, monkeypatch, frame.status_text, key.upper())
    assert asked[-1] == (root, inside, key.upper())


def test_a_key_no_label_has_goes_on_to_the_menus_from_the_status_bar(frame, monkeypatch, asked):
    """Alt+V (View) and the other menus, and a letter nothing has, are left
    to wx as before: the dialog manager would give the character to the
    panel, not the status bar. So is the key of a label that isn't showing."""
    for char in ("V", "F", "Q", "7"):
        assert not frame._panel_has_access_key(char)
        assert not _hook(frame, monkeypatch, frame.status_text, char)
    assert frame._panel_has_access_key("m") and frame._panel_has_access_key("M")
    # Your message's Alt+Y, only while a reply box is showing.
    frame.own_reply.Show()
    assert _hook(frame, monkeypatch, frame.status_text, "Y")
    frame.own_reply.Hide()
    frame.desktop_reply.Hide()
    count = len(asked)
    assert not frame._panel_has_access_key("Y")
    assert not _hook(frame, monkeypatch, frame.status_text, "Y")
    assert len(asked) == count
    # Arrows and Tab in the status bar are its own keys, Alt or not.
    assert not _taken_as_access_key(frame, frame.status_text, wx.WXK_LEFT)


def _access_key_of(control):
    from thechatplace.ui.a11y import access_key
    return access_key(control.GetLabel())


@windows_dialogs
def test_windows_dialog_manager_finds_a_label_from_outside_the_panel(env):
    """The real call, for the status bar (#870): with focus on a control that
    isn't in the panel at all, the key given as coming from a list in the
    panel reaches the list whose label has it (that same list, as Alt+L from
    the status bar, or another), and presses a button that has it."""
    frame = wx.Frame(None, title="Status bar access keys probe")
    try:
        root = wx.Panel(frame)
        label = wx.StaticText(root, label="&Zed list:")
        listing = wx.ListBox(root, choices=["One", "Two"])
        second_label = wx.StaticText(root, label="&Messages:")
        second = wx.ListBox(root, choices=["Three"])
        button = wx.Button(root, label="&Go")
        sizer = wx.BoxSizer(wx.VERTICAL)
        for window in (label, listing, second_label, second, button):
            sizer.Add(window, 1, wx.EXPAND)
        root.SetSizer(sizer)
        bar = frame.CreateStatusBar(1)
        outside = wx.Button(bar, label="Outside")
        frame.Show()
        frame.Raise()
        outside.SetFocus()
        assert pump(lambda: wx.Window.FindFocus() is outside)
        inside = listing.GetHandle()
        # The key of the label before the list it's given as coming from.
        assert platform_paths.press_access_key(root.GetHandle(), inside, "Z", ALT_FLAG)
        assert pump(lambda: wx.Window.FindFocus() is listing)
        outside.SetFocus()
        assert pump(lambda: wx.Window.FindFocus() is outside)
        assert platform_paths.press_access_key(root.GetHandle(), inside, "M", ALT_FLAG)
        assert pump(lambda: wx.Window.FindFocus() is second)
        outside.SetFocus()
        assert pump(lambda: wx.Window.FindFocus() is outside)
        pressed = []
        button.Bind(wx.EVT_BUTTON, lambda e: pressed.append(1))
        assert platform_paths.press_access_key(root.GetHandle(), inside, "G", ALT_FLAG)
        assert pump(lambda: pressed == [1])
    finally:
        frame.Destroy()


@windows_dialogs
def test_windows_dialog_manager_finds_a_label_outside_the_panel_with_focus(env):
    """The real call: Alt+Z from a box in a panel of its own reaches the list
    whose label has Z, outside that panel, as Alt+L reaches the session list."""
    frame = wx.Frame(None, title="Access keys probe")
    try:
        root = wx.Panel(frame)
        label = wx.StaticText(root, label="&Zed list:")
        listing = wx.ListBox(root, choices=["One", "Two"])
        inner = wx.Panel(root)
        box = wx.TextCtrl(inner, style=wx.TE_MULTILINE | wx.TE_RICH2)
        button = wx.Button(inner, label="&Go")
        inner_sizer = wx.BoxSizer(wx.VERTICAL)
        inner_sizer.Add(box, 1, wx.EXPAND)
        inner_sizer.Add(button)
        inner.SetSizer(inner_sizer)
        sizer = wx.BoxSizer(wx.VERTICAL)
        for window in (label, listing, inner):
            sizer.Add(window, 1, wx.EXPAND)
        root.SetSizer(sizer)
        frame.Show()
        frame.Raise()
        box.SetFocus()
        assert pump(lambda: wx.Window.FindFocus() is box)
        # Lower case, as a text box passes on the character Windows made;
        # a button's key, from the key hook, comes upper case (below).
        assert platform_paths.press_access_key(root.GetHandle(), box.GetHandle(), "z", ALT_FLAG)
        assert pump(lambda: wx.Window.FindFocus() is listing)
        # One inside the panel is still found from outside it.
        pressed = []
        button.Bind(wx.EVT_BUTTON, lambda e: pressed.append(1))
        assert platform_paths.press_access_key(root.GetHandle(), listing.GetHandle(), "G", ALT_FLAG)
        assert pump(lambda: pressed == [1])
    finally:
        frame.Destroy()
