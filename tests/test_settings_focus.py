"""Where the focus goes in Settings' tabs, with the dialog shown, on Windows'
own notebook (#939): it opens on Announcements; a tab key from inside a page
lands on the new page's first setting and nowhere else first, and from the
tab strip stays on the strip, as a Windows property sheet's do; and a control
you click on keeps the focus when the dialog's first activation comes late. These show windows: run
them in the VM or CI only."""
import pytest

wx = pytest.importorskip("wx")

from thechatplace import speech  # noqa: E402
from thechatplace.ui.dialogs import SETTINGS_PAGES  # noqa: E402

import fake_env  # noqa: E402
from fake_env import pump  # noqa: E402
from markers import windows_dialogs  # noqa: E402


@pytest.fixture
def env(tmp_path, monkeypatch, app):
    return fake_env.install(tmp_path, monkeypatch.setattr)


@pytest.fixture
def settings(env):
    from thechatplace.ui.dialogs import SettingsDialog
    owner = wx.Frame(None, title="Settings focus probe")
    owner.Show()
    dialog = SettingsDialog(owner, speech.SpeechSettings(), speech.default_options(),
                            clear_recent=lambda: None)
    dialog.platform = "win32"
    dialog.Show()
    dialog.Raise()
    try:
        yield dialog
    finally:
        dialog.Destroy()
        owner.Destroy()


def _ctrl(code, shift=False):
    event = wx.KeyEvent(wx.wxEVT_CHAR_HOOK)
    event.SetKeyCode(code)
    event.SetRawControlDown(True)
    event.SetControlDown(True)
    event.SetShiftDown(shift)
    return event


def _strip_shows(dialog) -> int:
    """The tab Windows' tab strip shows (TCM_GETCURSEL)."""
    import ctypes
    return ctypes.windll.user32.SendMessageW(dialog.book.GetHandle(), 0x130B, 0, 0)


def _focus_moves(dialog):
    """Every control the focus moves to in ``dialog`` from now on, as
    (control, the tab the strip shows then), from the focus event a control
    sends its dialog. A radio box's buttons, windows of their own, send it
    too. A page told its first control while hidden (``show_page``) isn't a
    move: the focus is still elsewhere then."""
    got = []

    def moved(event):
        window, focus = event.GetWindow(), wx.Window.FindFocus()
        if window is not None and focus is not None and (
                focus is window or focus.GetParent() is window):
            got.append((window, _strip_shows(dialog)))
        event.Skip()
    dialog.Bind(wx.EVT_CHILD_FOCUS, moved)
    return got


def _focus_text(dialog) -> str:
    """Where the focus is, as wx and Windows see it, for a failure's message."""
    import ctypes
    hwnd = ctypes.windll.user32.GetFocus()
    name = ctypes.create_unicode_buffer(64)
    ctypes.windll.user32.GetClassNameW(hwnd, name, 64)
    focus = wx.Window.FindFocus()
    return (f"wx: {focus and type(focus).__name__} {focus and focus.GetLabel()!r}; "
            f"Windows: {name.value} {hwnd}; dialog active: {dialog.IsActive()}")


def _on(target) -> bool:
    """The focus is on ``target``: for a radio box, on one of its buttons,
    which wx gives as a window of their own."""
    focus = wx.Window.FindFocus()
    if focus is target:
        return True
    if isinstance(target, wx.RadioBox) and isinstance(focus, wx.RadioButton):
        return (focus.GetParent() in (target, target.GetParent())
                and focus.GetLabel() in [target.GetString(i) for i in range(target.GetCount())])
    return False


def _lands(dialog, target) -> None:
    assert pump(lambda: _on(target)), _focus_text(dialog)


@windows_dialogs
def test_settings_opens_on_announcements(settings):
    _lands(settings, settings.level)


@windows_dialogs
def test_a_tab_key_from_inside_a_page_lands_on_the_new_pages_first_setting(settings):
    """As a Windows property sheet's Ctrl+Tab: straight to the new page's
    first setting, with no stop on another control first (wxMSW's own move
    into the page went to the control the page last had, #939), and the
    strip then showing the new tab."""
    moves = _focus_moves(settings)
    for event, page in ((_ctrl(wx.WXK_TAB), "reading"),            # Ctrl+Tab
                        (_ctrl(wx.WXK_TAB, shift=True), "speech"),  # Ctrl+Shift+Tab
                        (_ctrl(wx.WXK_PAGEDOWN), "reading"),       # Ctrl+Page Down
                        (_ctrl(wx.WXK_PAGEUP), "speech"),          # Ctrl+Page Up
                        (_ctrl(ord("4")), "claude"),               # Ctrl+4
                        (_ctrl(ord("6")), "updates")):             # Ctrl+6
        # From a setting other than the first on the tab that's showing.
        controls = [child for child in settings.book.GetCurrentPage().GetChildren()
                    if child.IsShown() and child.CanAcceptFocusFromKeyboard()]
        inside = controls[1]
        inside.SetFocus()
        _lands(settings, inside)
        moves.clear()
        settings._on_char_hook(event)
        first = settings._first_control(settings.pages[page])
        _lands(settings, first)
        pump(lambda: False, timeout=0.3)
        index = [key for key, _title in SETTINGS_PAGES].index(page)
        assert len(moves) == 1, (page, [type(w).__name__ for w, _ in moves])
        window, _strip = moves[0]
        assert window is first or (isinstance(first, wx.RadioBox)
                                   and window.GetParent() in (first, first.GetParent())), page
        # The strip shows the new tab once it's done. (wxMSW moves the focus
        # into the page a moment before it, and NVDA reads the page's own
        # name then, "Reading property page", not the strip's.)
        assert _strip_shows(settings) == index, page


@windows_dialogs
def test_a_tab_key_on_the_tab_strip_stays_there(settings):
    """From the tab strip itself the focus stays on it, which says the new
    tab, as Windows' own property sheet does."""
    moves = _focus_moves(settings)
    settings.book.SetFocus()
    _lands(settings, settings.book)
    moves.clear()
    settings._on_char_hook(_ctrl(wx.WXK_TAB))
    pump(lambda: False, timeout=0.3)
    assert settings.current_page() == "reading"
    assert wx.Window.FindFocus() is settings.book and moves == []


@windows_dialogs
def test_a_late_first_activation_leaves_a_clicked_control_alone(settings):
    _lands(settings, settings.level)
    settings.all_sessions.SetFocus()  # where a click put it, before any key
    _lands(settings, settings.all_sessions)
    settings._settle_focus()
    assert wx.Window.FindFocus() is settings.all_sessions
    settings.book.SetFocus()  # where the toolkit put it: corrected
    settings._settle_focus()
    _lands(settings, settings.level)


def _dialog_key(dialog, char, alt=True):
    """A letter as Windows' dialog keys see it: WM_SYSCHAR (Alt and the
    letter) or WM_CHAR (the letter alone) from the window with the focus,
    given to IsDialogMessage over the whole dialog, the widest search a
    typed key can get (#939's reviews). (The char hook, which sees the
    key's WM_SYSKEYDOWN first, is tested on its own; this is what happens
    to a key it lets go.)"""
    import ctypes
    from ctypes import wintypes
    user32 = ctypes.windll.user32
    user32.IsDialogMessageW.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.MSG)]
    msg = wintypes.MSG()
    msg.hWnd = user32.GetFocus()
    msg.message = 0x0106 if alt else 0x0102  # WM_SYSCHAR, WM_CHAR
    msg.wParam = ord(char)
    msg.lParam = (1 << 29) if alt else 0
    user32.IsDialogMessageW(dialog.GetHandle(), ctypes.byref(msg))
    pump(lambda: False, timeout=0.3)


@windows_dialogs
def test_only_the_showing_tab_is_enabled(settings):
    """Windows' dialog keys pass over disabled controls, so a hidden tab's
    are, and come back as their tab shows; a control's own disabled state
    (Speaking rate, with a screen reader speaking) is kept (#939's review)."""
    import ctypes
    is_enabled = ctypes.windll.user32.IsWindowEnabled
    pages = list(settings.pages.values())
    assert [page.IsThisEnabled() for page in pages] == [True] + [False] * 5
    assert not is_enabled(settings.remote_control.GetHandle())
    rate = settings.rate_choice.IsThisEnabled()
    settings.show_page(3)  # Claude
    assert [page.IsThisEnabled() for page in pages] == [False] * 3 + [True] + [False] * 2
    assert is_enabled(settings.remote_control.GetHandle())
    settings.book.SetSelection(0)  # as Ctrl+1 does
    assert [page.IsThisEnabled() for page in pages] == [True] + [False] * 5
    assert settings.rate_choice.IsThisEnabled() is rate


def _hidden_letters(settings):
    """From the last check box on Chats, the letters of two settings on the
    hidden Claude tab, alone and with Alt: T (Turn on Remote Control) and K
    (keep a task list). Chats has neither, so Windows' search for them goes
    on past Chats' controls. Which of the two changed."""
    settings.show_page(2)
    settings.agent_auto.SetFocus()
    _lands(settings, settings.agent_auto)
    before = settings.remote_control.GetValue(), settings.task_list.GetValue()
    for char, alt in (("t", False), ("k", False), ("t", True), ("k", True)):
        if wx.Window.FindFocus() is not settings.agent_auto:
            break
        _dialog_key(settings, char, alt)
    return [name for name, was, now in (
        ("remote control", before[0], settings.remote_control.GetValue()),
        ("task list", before[1], settings.task_list.GetValue())) if was != now]


@windows_dialogs
def test_a_hidden_tabs_letter_changes_nothing(settings):
    assert _hidden_letters(settings) == []
    assert settings.current_page() == "chats"


@windows_dialogs
def test_with_every_tab_enabled_a_hidden_tabs_letter_would_reach_it(settings):
    """Why hidden tabs are disabled: with them enabled, Windows' dialog keys
    find a hidden tab's control by its letter (#939's reviews)."""
    settings.disable_hidden_tabs = False
    for page in settings.pages.values():
        page.Enable()
    assert _hidden_letters(settings) != []


@windows_dialogs
def test_a_letter_on_the_showing_tab_works_as_windows_does(settings):
    """Windows' own dialog keys, on the tab showing: a check box's letter
    changes it; a label's letter puts the focus in its box; a letter on two
    controls moves between them and changes neither (#939's decision). (The
    box's number selected, so typing replaces it, is in the VM walk,
    testing/settings-tabs-939.md: it needs real keys.)"""
    was = settings.own_messages.GetValue()
    _dialog_key(settings, "m")
    _lands(settings, settings.own_messages)
    assert settings.own_messages.GetValue() is (not was)
    settings.show_page(2)  # Chats
    _dialog_key(settings, "f")
    box = settings.recent_limit
    focus = wx.Window.FindFocus()
    assert focus is box or focus.GetParent() is box
    # Two on one tab: Settings has none, so one is made.
    settings.show_page(0)
    settings.all_sessions.SetLabel("Announce &messages from any listed session")
    values = (settings.all_sessions.GetValue(), settings.own_messages.GetValue())
    stops = []
    for _ in range(3):
        _dialog_key(settings, "m")
        stops.append(wx.Window.FindFocus())
    assert stops == [settings.all_sessions, settings.own_messages, settings.all_sessions]
    assert (settings.all_sessions.GetValue(), settings.own_messages.GetValue()) == values
