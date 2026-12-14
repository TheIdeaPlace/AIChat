"""Copied text stays on the clipboard after the app quits (``ui/clipboard.py``).

0.6.7 bld12's acceptance test copied a session link, pressed Alt+F4 and found
the clipboard empty: wx takes back what it copied as the app exits unless
``wx.TheClipboard.Flush()`` was called. These stand in for the clipboard, so
they need no window: they show that the flush is asked for, in the right
order, on each platform. That the text is really there after the app has gone
is something only a run of the real app shows."""
import re
from pathlib import Path
from types import SimpleNamespace

import pytest

wx = pytest.importorskip("wx")

from thechatplace.ui import clipboard  # noqa: E402

APP = Path(__file__).resolve().parent.parent / "thechatplace"


class FakeClipboard:
    """wx.TheClipboard, writing down what's asked of it."""

    def __init__(self, opens=True, takes=True, flush_fails=False):
        self.calls = []
        self.opens, self.takes, self.flush_fails = opens, takes, flush_fails

    def Open(self):
        self.calls.append("Open")
        return self.opens

    def SetData(self, data):
        self.calls.append(("SetData", data.GetText()))
        return self.takes

    def Close(self):
        self.calls.append("Close")

    def Flush(self):
        self.calls.append("Flush")
        if self.flush_fails:
            raise RuntimeError("another program has the clipboard")
        return True


@pytest.fixture
def on(monkeypatch):
    """``on(platform, **how)``: a stand-in clipboard, on that platform."""
    def choose(platform, **how):
        fake = FakeClipboard(**how)
        monkeypatch.setattr(clipboard.wx, "TheClipboard", fake)
        monkeypatch.setattr(clipboard, "sys", SimpleNamespace(platform=platform))
        monkeypatch.setattr(clipboard, "_owed", False)
        return fake
    return choose


def test_windows_flushes_each_copy_once_the_clipboard_is_closed(on):
    fake = on("win32")
    assert clipboard.copy_text("thechatplace://session/abc") is True
    assert fake.calls == ["Open", ("SetData", "thechatplace://session/abc"), "Close", "Flush"]
    clipboard.keep_after_quit()  # nothing more to do as the app quits
    assert fake.calls.count("Flush") == 1


def test_a_failed_flush_is_still_a_copy(on):
    """Another program holding the clipboard open: the text is there to
    paste while the app runs, so Copy doesn't say it failed."""
    fake = on("win32", flush_fails=True)
    assert clipboard.copy_text("text") is True
    assert fake.calls[-1] == "Flush"


@pytest.mark.parametrize("how", [{"opens": False}, {"takes": False}])
def test_a_copy_that_failed_is_not_flushed(on, how):
    for platform in ("win32", "linux", "darwin"):
        fake = on(platform, **how)
        assert clipboard.copy_text("text") is False
        clipboard.keep_after_quit()
        assert "Flush" not in fake.calls
        # Closed again if it was opened, whatever happened.
        assert ("Close" in fake.calls) == fake.opens


def test_a_mac_needs_no_flush(on):
    """wx writes the pasteboard as it copies there, and its Flush insists
    the clipboard is open."""
    fake = on("darwin")
    assert clipboard.copy_text("text") is True
    clipboard.keep_after_quit()
    assert fake.calls == ["Open", ("SetData", "text"), "Close"]


def test_linux_flushes_once_as_the_app_quits(on):
    """GTK's flush waits on the clipboard manager in a loop of its own, so
    it isn't run inside every Copy: once, at the end, if anything was copied."""
    fake = on("linux")
    clipboard.keep_after_quit()
    assert fake.calls == []  # nothing copied: nothing to keep
    assert clipboard.copy_text("one") is True
    assert clipboard.copy_text("two") is True
    assert "Flush" not in fake.calls
    clipboard.keep_after_quit()
    clipboard.keep_after_quit()
    assert fake.calls.count("Flush") == 1 and fake.calls[-1] == "Flush"


def test_the_windows_own_copy_is_that_one(on):
    """MainFrame._copy_text is what every Copy command and every dialog is
    given; the tests' ``env`` stands in for it, so this calls the real one."""
    from thechatplace.ui.main_frame import MainFrame
    fake = on("win32")
    assert MainFrame._copy_text(None, "a reply") is True
    assert fake.calls == ["Open", ("SetData", "a reply"), "Close", "Flush"]


def test_nothing_else_in_the_app_puts_data_on_the_clipboard():
    """One path that flushes: a second place that copies would lose its text
    when the app quits, as all of them did."""
    setters = re.compile(r"TheClipboard\s*\.\s*(SetData|AddData)|wx\.Clipboard\(")
    found = [str(path.relative_to(APP)) for path in sorted(APP.rglob("*.py"))
             if setters.search(path.read_text(encoding="utf-8"))
             and path.name != "clipboard.py"]
    assert found == []


def test_quitting_and_restarting_for_an_update_both_keep_what_was_copied():
    source = (APP / "ui" / "main_frame.py").read_text(encoding="utf-8")
    closing = source[source.index("    def _on_close(self"):]
    closing = closing[:closing.index("\n    def ", 10)]
    assert "clipboard.keep_after_quit()" in closing
    applying = source[source.index("    def _apply_update_when_quiet(self"):]
    applying = applying[:applying.index("\n    def ", 10)]
    assert applying.index("clipboard.keep_after_quit()") < applying.index("apply_and_restart()")
