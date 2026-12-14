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


def test_the_window_is_hidden_before_linux_waits_on_the_clipboard_manager(on):
    """GTK's flush runs an event loop of its own: keys pressed meanwhile
    mustn't reach a window whose chats are already closed. Hidden only when
    there's a flush to do."""
    fake = on("linux")
    window = SimpleNamespace(Hide=lambda: fake.calls.append("Hide"))
    clipboard.keep_after_quit(window)
    assert fake.calls == []  # nothing copied: the window is left alone
    assert clipboard.copy_text("one") is True
    clipboard.keep_after_quit(window)
    assert fake.calls[-2:] == ["Hide", "Flush"]
    for platform in ("win32", "darwin"):
        fake = on(platform)
        clipboard.copy_text("one")
        clipboard.keep_after_quit(SimpleNamespace(Hide=lambda: fake.calls.append("Hide")))
        assert "Hide" not in fake.calls


def test_the_flush_says_whether_the_clipboard_kept_the_text(on):
    assert clipboard._flush(on("win32")) is True
    assert clipboard._flush(on("win32", flush_fails=True)) is False
    refuses = on("win32")
    refuses.Flush = lambda: False
    assert clipboard._flush(refuses) is False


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
    assert _clipboard_setters(APP) == []


def _clipboard_setters(folder: Path) -> list:
    """The files under ``folder``, other than clipboard.py, that put data on
    the clipboard: by name, or with any ``.SetData(`` or ``.AddData(`` in a
    file that gets hold of the clipboard at all (``cb = wx.TheClipboard``,
    ``wx.Clipboard.Get()``, a clipboard of its own)."""
    direct = re.compile(r"TheClipboard\s*\.\s*(SetData|AddData)|wx\.Clipboard\(")
    reaches = re.compile(r"TheClipboard|Clipboard\s*\.\s*Get\b|wx\.Clipboard\b")
    sets = re.compile(r"\.\s*(SetData|AddData)\s*\(")
    found = []
    for path in sorted(folder.rglob("*.py")):
        text = path.read_text(encoding="utf-8")
        if path.name != "clipboard.py" and (
                direct.search(text) or (reaches.search(text) and sets.search(text))):
            found.append(str(path.relative_to(folder)).replace("\\", "/"))
    return found


def test_the_check_for_other_copies_sees_the_clipboard_under_another_name(tmp_path):
    for name, text in (
            ("named.py", "wx.TheClipboard.SetData(data)\n"),
            ("alias.py", "cb = wx.TheClipboard\ncb.Open()\ncb.SetData(data)\n"),
            ("getter.py", "board = wx.Clipboard.Get()\nboard.AddData(data)\n"),
            ("own.py", "board = wx.Clipboard()\n"),
            ("reads.py", "if wx.TheClipboard.Open():\n    wx.TheClipboard.GetData(data)\n"),
            ("other.py", "event.SetData(3)\n"),
            ("clipboard.py", "wx.TheClipboard.SetData(data)\n")):
        (tmp_path / name).write_text(text, encoding="utf-8")
    assert _clipboard_setters(tmp_path) == ["alias.py", "getter.py", "named.py", "own.py"]


def test_quitting_and_restarting_for_an_update_both_keep_what_was_copied():
    source = (APP / "ui" / "main_frame.py").read_text(encoding="utf-8")
    closing = source[source.index("    def _on_close(self"):]
    closing = closing[:closing.index("\n    def ", 10)]
    assert "clipboard.keep_after_quit(self)" in closing
    applying = source[source.index("    def _apply_update_when_quiet(self"):]
    applying = applying[:applying.index("\n    def ", 10)]
    assert applying.index("clipboard.keep_after_quit(self)") < applying.index("apply_and_restart()")
