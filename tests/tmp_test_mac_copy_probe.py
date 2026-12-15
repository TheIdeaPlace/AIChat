"""Temporary (removed before the pull request is final): what each step of
copying from a formatted page does on a Mac, under each wxPython, printed.
Run with -s."""
import re

import pytest

wx = pytest.importorskip("wx")

import fake_env  # noqa: E402
from markers import voiceover  # noqa: E402
from test_mac_voiceover import _activate, active  # noqa: E402,F401

pytestmark = voiceover


def _clip():
    if not wx.TheClipboard.Open():
        return "<couldn't open>"
    data = wx.TextDataObject()
    got = wx.TheClipboard.GetData(data)
    wx.TheClipboard.Close()
    return repr(data.GetText()) if got else "<no text>"


def _say(which, what, call):
    try:
        print(f"PROBE {which}: {what}: {call()!r}", flush=True)
    except Exception as error:  # noqa: BLE001
        print(f"PROBE {which}: {what}: raised {type(error).__name__}: {error}", flush=True)


@pytest.mark.parametrize("which", ["app-page", "page-without-rules"])
def test_probe(active, which):
    import wx.html2
    from thechatplace.rendering import message_page
    from thechatplace.ui.dialogs import FormattedMessageDialog
    logged = []

    class Recorder(wx.Log):
        def DoLogTextAtLevel(self, level, message):
            logged.append((level, message))
    old = wx.Log.SetActiveTarget(Recorder())
    owner = wx.Frame(None)
    page = message_page("Claude", "## Result\n\nThe build **passes**.", heading="Claude")
    if which == "page-without-rules":
        page, count = re.subn(r'<meta http-equiv="Content-Security-Policy"[^>]*>', "", page)
        assert count == 1
    dialog = FormattedMessageDialog(owner, "Claude", page)
    view = dialog.view
    try:
        _activate(dialog)
        _say(which, "wx", wx.version)
        _say(which, "backend", lambda: wx.html2.WebView.GetBackendVersionInfo().ToString())
        _say(which, "loaded", lambda: fake_env.pump(lambda: dialog._loaded, timeout=10))
        if wx.TheClipboard.Open():
            wx.TheClipboard.SetData(wx.TextDataObject("before"))
            wx.TheClipboard.Close()
        _say(which, "clipboard at the start", _clip)
        _say(which, "dialog active", dialog.IsActive)
        _say(which, "wx focus", lambda: type(wx.Window.FindFocus()).__name__)
        _say(which, "RunScript 1+1", lambda: view.RunScript("1+1"))
        _say(which, "RunScript document.hasFocus()", lambda: view.RunScript("document.hasFocus()"))
        _say(which, "CanCopy before SelectAll", view.CanCopy)
        _say(which, "SelectAll", view.SelectAll)
        _say(which, "HasSelection", view.HasSelection)
        _say(which, "GetSelectedText", view.GetSelectedText)
        _say(which, "CanCopy after SelectAll", view.CanCopy)
        _say(which, "RunScript selection length",
             lambda: view.RunScript("window.getSelection().toString().length"))
        _say(which, "logged so far", lambda: list(logged))
        _say(which, "Copy", view.Copy)
        fake_env.pump(lambda: False, timeout=1.5)
        _say(which, "clipboard after Copy", _clip)
        _say(which, "logged after Copy", lambda: list(logged))
        _say(which, "RunScript execCommand copy",
             lambda: view.RunScript("document.execCommand('copy')"))
        fake_env.pump(lambda: False, timeout=1.5)
        _say(which, "clipboard after execCommand", _clip)
        _say(which, "SetFocus on the view", view.SetFocus)
        fake_env.pump(lambda: False, timeout=0.5)
        _say(which, "wx focus now", lambda: type(wx.Window.FindFocus()).__name__)
        _say(which, "SelectAll again", view.SelectAll)
        _say(which, "Copy again", view.Copy)
        fake_env.pump(lambda: False, timeout=1.5)
        _say(which, "clipboard after focus and Copy", _clip)
        _say(which, "logged at the end", lambda: list(logged))
    finally:
        wx.Log.SetActiveTarget(old)
        dialog.Destroy()
        owner.Destroy()
