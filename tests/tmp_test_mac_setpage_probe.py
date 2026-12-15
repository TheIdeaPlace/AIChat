"""Temporary (removed before the pull request is final): under wxPython 4.4.0
on a Mac the formatted page's document was empty, though a bare web view
takes SetPage well. Which of the web view's events the dialog's own handlers
see, in order, and what each does. Run with -s."""
import pytest

wx = pytest.importorskip("wx")

import fake_env  # noqa: E402
from markers import voiceover  # noqa: E402
from test_mac_voiceover import _activate, active  # noqa: E402,F401

pytestmark = voiceover


def test_the_dialogs_events(active, monkeypatch):
    from thechatplace.rendering import message_page
    from thechatplace.ui.dialogs import FormattedMessageDialog
    seen = []

    def wrap(name):
        original = getattr(FormattedMessageDialog, name)

        def wrapper(self, event):
            url = event.GetURL()
            before = self._loaded
            try:
                title = self.view.GetCurrentTitle()
            except Exception as error:  # noqa: BLE001
                title = f"<{error}>"
            original(self, event)
            allowed = f", allowed {event.IsAllowed()}" if name == "_on_navigating" else ""
            seen.append(f"{name} {url!r}, document title {title!r}, _loaded {before} -> "
                        f"{self._loaded}{allowed}")
        monkeypatch.setattr(FormattedMessageDialog, name, wrapper)
    for name in ("_on_navigating", "_on_navigated", "_on_loaded", "_on_error"):
        wrap(name)
    owner = wx.Frame(None)
    dialog = FormattedMessageDialog(owner, "Claude", message_page(
        "Claude", "## Result\n\nThe build **passes**.", heading="Claude"))
    try:
        print(f"PROBE wx: {wx.version()}", flush=True)
        print(f"PROBE events seen while the dialog was being made: {len(seen)}", flush=True)
        _activate(dialog)
        fake_env.pump(lambda: dialog._loaded, timeout=10)
        fake_env.pump(lambda: False, timeout=2)
        for number, line in enumerate(seen, 1):
            print(f"PROBE event {number}: {line}", flush=True)
        print(f"PROBE title at the end: {dialog.view.GetCurrentTitle()!r}", flush=True)
        print("PROBE body child nodes at the end: "
              f"{dialog.view.RunScript('document.body.childNodes.length')!r}", flush=True)
    finally:
        dialog.Destroy()
        owner.Destroy()
