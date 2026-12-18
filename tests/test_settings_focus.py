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


@windows_dialogs
def test_settings_opens_on_announcements(settings):
    assert pump(lambda: wx.Window.FindFocus() is settings.level)


@windows_dialogs
def test_a_tab_key_from_inside_a_page_lands_on_the_tab_only(settings):
    assert pump(lambda: wx.Window.FindFocus() is settings.level)
    stops = _focused_on([child for page in settings.pages.values()
                         for child in page.GetChildren()])
    for event, page in ((_ctrl(wx.WXK_TAB), "reading"),            # Ctrl+Tab
                        (_ctrl(wx.WXK_TAB, shift=True), "speech"),  # Ctrl+Shift+Tab
                        (_ctrl(wx.WXK_PAGEDOWN), "reading"),       # Ctrl+Page Down
                        (_ctrl(wx.WXK_PAGEUP), "speech"),          # Ctrl+Page Up
                        (_ctrl(ord("4")), "claude"),               # Ctrl+4
                        (_ctrl(ord("6")), "updates")):             # Ctrl+6
        # From a setting on the tab that's showing, as when you've tabbed in.
        inside = settings._first_control(settings.book.GetCurrentPage())
        inside.SetFocus()
        assert pump(lambda: wx.Window.FindFocus() is inside)
        stops.clear()
        settings._on_char_hook(event)
        assert settings.current_page() == page
        assert wx.Window.FindFocus() is settings.book, page
        # No stop on the new tab's first setting on the way (#939).
        assert stops == [], page


@windows_dialogs
def test_a_late_first_activation_leaves_a_clicked_control_alone(settings):
    assert pump(lambda: wx.Window.FindFocus() is settings.level)
    settings.all_sessions.SetFocus()  # where a click put it, before any key
    assert pump(lambda: wx.Window.FindFocus() is settings.all_sessions)
    settings._settle_focus()
    assert wx.Window.FindFocus() is settings.all_sessions
    settings.book.SetFocus()  # where the toolkit put it: corrected
    settings._settle_focus()
    assert wx.Window.FindFocus() is settings.level
