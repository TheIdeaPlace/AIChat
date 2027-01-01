"""The real clipboard calls of ``ui/clipboard.py``, on the platforms whose
flush does something: ``tests/test_clipboard.py`` stands in for the clipboard
throughout, so nothing there shows wx takes these calls. They need wx's
application (and a desktop), so they run in the VM or on CI, and they replace
whatever is on that machine's clipboard.

Still only a real run of the app shows the text is there after it has gone."""
import time
import uuid

import pytest

wx = pytest.importorskip("wx")

from markers import gtk_clipboard, windows_clipboard  # noqa: E402
from thechatplace.ui import clipboard  # noqa: E402


def _clipboard_text() -> str:
    data = wx.TextDataObject()
    assert wx.TheClipboard.Open()
    try:
        assert wx.TheClipboard.GetData(data)
    finally:
        wx.TheClipboard.Close()
    return data.GetText()


@windows_clipboard
def test_a_real_copy_on_windows_is_flushed_and_reads_back(app, monkeypatch):
    """OleFlushClipboard is asked for and says yes, after which the text is
    Windows' own copy, not a promise wx takes back at exit."""
    flushed = []
    real = clipboard._flush

    def flush(board):
        flushed.append(real(board))
        return flushed[-1]
    monkeypatch.setattr(clipboard, "_flush", flush)
    text = f"thechatplace://session/{uuid.uuid4()}"
    assert clipboard.copy_text(text) is True
    assert flushed == [True]
    assert _clipboard_text() == text
    # A long one, with line breaks and non-ASCII: a whole chat copied.
    long = "\n".join(f"Line {n}: the retry timer starts in on_connect… é ü 日本" for n in range(4000))
    assert clipboard.copy_text(long) is True
    assert flushed == [True, True]
    assert _clipboard_text().replace("\r\n", "\n") == long


@gtk_clipboard
def test_keeping_a_real_copy_as_the_app_quits_on_linux_does_not_hang(app, monkeypatch):
    """GTK's flush waits on the clipboard manager for up to ten seconds; with
    none (as here, under Xvfb) it returns at once. Either way it comes back,
    and nothing is owed after it."""
    monkeypatch.setattr(clipboard, "_owed", False)
    text = f"thechatplace://session/{uuid.uuid4()}"
    assert clipboard.copy_text(text) is True
    assert clipboard._owed is True
    assert _clipboard_text() == text
    start = time.monotonic()
    clipboard.keep_after_quit()
    assert time.monotonic() - start < 15
    assert clipboard._owed is False
    assert _clipboard_text() == text  # still ours to paste while the app runs
