"""Temporary (removed before the pull request is final): under wxPython 4.4.0
on a Mac the formatted page's document was empty after SetPage. Which of the
things the dialog does before SetPage, if any, makes the difference. Run
with -s."""
import pytest

wx = pytest.importorskip("wx")

import fake_env  # noqa: E402
from markers import voiceover  # noqa: E402
from test_mac_voiceover import _activate, active  # noqa: E402,F401

pytestmark = voiceover

SIMPLE = "<!DOCTYPE html><html><head><title>Simple</title></head><body><p>Hello there.</p></body></html>"


def _say(which, what, call):
    try:
        print(f"PROBE {which}: {what}: {call()!r}", flush=True)
    except Exception as error:  # noqa: BLE001
        print(f"PROBE {which}: {what}: raised {type(error).__name__}: {error}", flush=True)


@pytest.mark.parametrize("which", [
    "bare", "base-about-blank", "message-handler-first", "user-script-first",
    "devtools-off-first", "all-three-first", "app-page-bare", "set-page-after-first-load",
])
def test_set_page(active, which):
    import wx.html2
    from thechatplace.rendering import message_page
    frame = wx.Frame(None, title="probe")
    view = wx.html2.WebView.New(frame)
    seen = []
    for name, binder in (("navigating", wx.html2.EVT_WEBVIEW_NAVIGATING),
                         ("navigated", wx.html2.EVT_WEBVIEW_NAVIGATED),
                         ("loaded", wx.html2.EVT_WEBVIEW_LOADED),
                         ("error", wx.html2.EVT_WEBVIEW_ERROR)):
        view.Bind(binder, lambda event, name=name: seen.append((name, event.GetURL())))
    try:
        if which in ("message-handler-first", "all-three-first"):
            _say(which, "AddScriptMessageHandler", lambda: view.AddScriptMessageHandler("hub"))
        if which in ("user-script-first", "all-three-first"):
            _say(which, "AddUserScript", lambda: view.AddUserScript("var probe = 1;"))
        if which in ("devtools-off-first", "all-three-first"):
            _say(which, "EnableAccessToDevTools", lambda: view.EnableAccessToDevTools(False))
        page = SIMPLE
        if which == "app-page-bare":
            page = message_page("Claude", "## Result\n\nThe build **passes**.", heading="Claude")
        if which == "set-page-after-first-load":
            _activate(frame)
            fake_env.pump(lambda: False, timeout=1.5)
            _say(which, "events before SetPage", lambda: list(seen))
        _say(which, "SetPage", lambda: view.SetPage(
            page, "about:blank" if which == "base-about-blank" else ""))
        _activate(frame)
        fake_env.pump(lambda: any(name == "loaded" for name, _ in seen), timeout=10)
        fake_env.pump(lambda: False, timeout=1.5)
        _say(which, "wx", wx.version)
        _say(which, "events", lambda: list(seen))
        _say(which, "title", view.GetCurrentTitle)
        _say(which, "url", view.GetCurrentURL)
        _say(which, "body child nodes", lambda: view.RunScript("document.body.childNodes.length"))
        _say(which, "body text", lambda: view.RunScript("document.body.innerText"))
        _say(which, "page source length", lambda: len(view.GetPageSource()))
    finally:
        frame.Destroy()
