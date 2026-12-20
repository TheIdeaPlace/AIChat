"""The panels and scrolling areas around controls have no name, as a
container in a Windows dialog has none (#829). ``test_layout.py`` checks every
probe surface for one left named by wx. This asks Windows, as a screen reader
does. These tests construct windows: run them in the VM or CI only."""
import ctypes
import threading
import time

import pytest

wx = pytest.importorskip("wx")

from markers import msaa  # noqa: E402
from test_ui_hidden import env, frame  # noqa: F401,E402
from thechatplace.ui.a11y import set_accessible_name  # noqa: E402


def _asked_from_outside(hwnds):
    """{hwnd: (MSAA role, MSAA name, UI Automation control type, its name)},
    asked from a thread of its own while the windows' thread answers."""
    # Here, not in the thread: its first import makes the importing thread's
    # COM single-threaded, and then the thread couldn't be what it needs to be.
    import comtypes
    import comtypes.client
    found, failed = {}, []

    def ask():
        try:
            comtypes.CoInitializeEx(comtypes.COINIT_MULTITHREADED)
            oleacc = comtypes.client.GetModule("oleacc.dll")
            uia = comtypes.client.GetModule("UIAutomationCore.dll")
            automation = comtypes.client.CreateObject(
                "{ff48dba4-60ef-4201-aa87-54103eef594e}", interface=uia.IUIAutomation)
            for hwnd in hwnds:
                accessible = ctypes.POINTER(oleacc.IAccessible)()
                ctypes.oledll.oleacc.AccessibleObjectFromWindow(
                    ctypes.c_void_p(hwnd), ctypes.c_uint(0xFFFFFFFC),  # OBJID_CLIENT
                    ctypes.byref(oleacc.IAccessible._iid_), ctypes.byref(accessible))
                element = automation.ElementFromHandle(ctypes.c_void_p(hwnd))
                found[hwnd] = (accessible.accRole(0), accessible.accName(0) or "",
                               element.CurrentControlType, element.CurrentName or "")
        except Exception as exc:  # noqa: BLE001 - reported by the test
            failed.append(repr(exc))
    worker = threading.Thread(target=ask, daemon=True)
    worker.start()
    assert _dispatch_until(lambda: not worker.is_alive(), timeout=60), "Windows didn't answer"
    assert failed == []
    return found


def _dispatch_until(condition, timeout):
    """Run every Windows message for this thread until ``condition()``.
    A page with an accessible object of its own (a property page, #939)
    answers through COM, whose calls into this thread come as messages to
    its OleMainThreadWndClass window. In the tests' wx, with no event loop
    running, ``pump`` left them in the queue (seen in the test VM: 0x400
    messages to that window, with timers and others, still waiting after
    5 seconds), so the asking thread hung in ``AccessibleObjectFromWindow``;
    dispatching them answered it at once. The app's event loop runs them."""
    from ctypes import wintypes
    user32 = ctypes.windll.user32
    message = wintypes.MSG()
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        while user32.PeekMessageW(ctypes.byref(message), None, 0, 0, 1):  # PM_REMOVE
            user32.TranslateMessage(ctypes.byref(message))
            user32.DispatchMessageW(ctypes.byref(message))
        if condition():
            return True
        time.sleep(0.01)
    return condition()


CLIENT, PANE = 10, 50033  # ROLE_SYSTEM_CLIENT, UIA_PaneControlTypeId
PROPERTY_PAGE = 38  # ROLE_SYSTEM_PROPERTYPAGE


@msaa
def test_the_main_windows_panels_have_no_name_in_msaa_or_ui_automation(frame):
    panels = [frame.session_view, frame.own_reply, frame.desktop_reply, frame.express_note_panel]
    found = _asked_from_outside([p.GetHandle() for p in panels])
    assert list(found.values()) == [(CLIENT, "", PANE, "")] * len(panels)


@msaa
def test_settings_tabs_pages_are_named_as_their_tabs(frame):
    """A tab's page is a property page named as its tab, so opening Settings
    says which is showing ("Speech property page"), as a Windows property
    sheet's page is (#939), and never "panel" (#829)."""
    from thechatplace import speech
    from thechatplace.ui.dialogs import SETTINGS_PAGES, SettingsDialog
    dialog = SettingsDialog(frame, speech.SpeechSettings(), speech.default_options(),
                            clear_recent=lambda: None)
    try:
        pages = [dialog.pages[key] for key, _title in SETTINGS_PAGES]
        found = _asked_from_outside([page.GetHandle() for page in pages])
        # MSAA's role and name, and UI Automation's name (its control type
        # is the one Windows gives a property page, whatever that is).
        assert [found[page.GetHandle()][:2] + found[page.GetHandle()][3:] for page in pages] == [
            (PROPERTY_PAGE, title, title) for _key, title in SETTINGS_PAGES]
    finally:
        dialog.Destroy()


@msaa
def test_naming_a_box_unnames_every_panel_around_it_but_not_the_dialog(app):
    dialog = wx.Dialog(None, title="Panels probe")
    try:
        area = wx.ScrolledWindow(dialog)
        inner = wx.Panel(area)
        titled = wx.Panel(inner)
        titled.SetLabel("Named on purpose")
        box = wx.TextCtrl(titled, style=wx.TE_MULTILINE | wx.TE_RICH2)
        # What wx does, so the reason for this stays true.
        assert (area.GetLabel(), inner.GetLabel()) == ("panel", "panel")
        set_accessible_name(box, "Notes")
        assert (area.GetLabel(), inner.GetLabel()) == ("", "")
        assert dialog.GetTitle() == "Panels probe" and titled.GetLabel() == "Named on purpose"
        found = _asked_from_outside([area.GetHandle(), inner.GetHandle()])
        assert [names[1::2] for names in found.values()] == [("", ""), ("", "")]
    finally:
        dialog.Destroy()


@msaa
@pytest.mark.parametrize("between, name", [(None, "Before:"), ("hidden", "Before:"),
                                           ("shown", "")])
def test_windows_names_a_panel_with_no_text_from_a_label_before_it(app, between, name):
    """Windows' own rule in a dialog, and why ``test_layout.py`` asks it of
    every panel: a hidden control between the label and the panel doesn't
    stop it; a shown Tab stop does."""
    dialog = wx.Dialog(None, title="Panels probe")
    try:
        wx.StaticText(dialog, label="Before:")
        if between:
            wx.TextCtrl(dialog).Show(between == "shown")
        panel = wx.Panel(dialog)
        set_accessible_name(wx.TextCtrl(panel), "Notes")
        found = _asked_from_outside([panel.GetHandle()])
        assert found[panel.GetHandle()][1::2] == (name, name)
    finally:
        dialog.Destroy()
