"""Where the focus goes in Settings' tabs, with the dialog shown, on Windows'
own notebook (#939): it opens on Announcements; changing tabs from inside a
page lands on the tab without stopping on the new page's first control, which
a screen reader read before the tab; and a control you click on keeps the
focus when the dialog's first activation comes late. These show windows: run
them in the VM or CI only."""
import pytest

wx = pytest.importorskip("wx")

from thechatplace import speech  # noqa: E402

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


def _focused_on(windows):
    """Every window of ``windows`` that's given the focus from now on."""
    got = []
    for window in windows:
        window.Bind(wx.EVT_SET_FOCUS, lambda e, w=window: (got.append(w), e.Skip()))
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
def test_a_tab_key_from_inside_a_page_lands_on_the_tab_only(settings):
    stops = _focused_on([child for page in settings.pages.values()
                         for child in page.GetChildren()])
    for event, page in ((_ctrl(wx.WXK_TAB), "reading"),            # Ctrl+Tab
                        (_ctrl(wx.WXK_TAB, shift=True), "speech"),  # Ctrl+Shift+Tab
                        (_ctrl(wx.WXK_PAGEDOWN), "reading"),       # Ctrl+Page Down
                        (_ctrl(wx.WXK_PAGEUP), "speech"),          # Ctrl+Page Up
                        (_ctrl(ord("4")), "claude"),               # Ctrl+4
                        (_ctrl(ord("6")), "updates")):             # Ctrl+6
        # From a setting on the tab that's showing, as when you've tabbed in.
        # (Speech's check box, not its radio box, whose buttons are windows
        # of their own.)
        inside = (settings.all_sessions if settings.current_page() == "speech"
                  else settings._first_control(settings.book.GetCurrentPage()))
        inside.SetFocus()
        _lands(settings, inside)
        stops.clear()
        settings._on_char_hook(event)
        assert settings.current_page() == page
        assert wx.Window.FindFocus() is settings.book, (page, _focus_text(settings))
        # No stop on the new tab's first setting on the way (#939).
        assert stops == [], page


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
