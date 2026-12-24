"""What a Mac says itself, where wx can't: the files on the clipboard (#653)
and whether the app is in front (#143). The real calls, on a real Mac."""
import ctypes
import os
import sys

import pytest

wx = pytest.importorskip("wx")

import fake_env  # noqa: E402
from markers import mac  # noqa: E402
from thechatplace.ui import mac_a11y  # noqa: E402

#: A pasteboard of the tests' own, so they never touch the Mac's clipboard.
BOARD = "net.theideaplace.thechatplace.tests"


def _class(name):
    return mac_a11y._runtime().objc_getClass(name)


def _copy(paths, name=BOARD, references=True, text=""):
    """Put files on a pasteboard as the Finder does: a file reference URL for
    each, and the name as text."""
    pointer = ctypes.c_void_p
    send, string = mac_a11y._send, mac_a11y._nsstring
    board = (send(_class(b"NSPasteboard"), "pasteboardWithName:", string(name),
                  argtypes=(pointer,)) if name else send(_class(b"NSPasteboard"), "generalPasteboard"))
    send(board, "clearContents", restype=ctypes.c_long)
    items = send(_class(b"NSMutableArray"), "array")
    for path in paths:
        url = send(_class(b"NSURL"), "fileURLWithPath:", string(str(path)), argtypes=(pointer,))
        if references:
            url = send(url, "fileReferenceURL")
            assert url, f"no reference for {path}"
            assert "/.file/id=" in mac_a11y._to_str(send(url, "absoluteString"))
        item = send(send(_class(b"NSPasteboardItem"), "alloc"), "init")
        assert send(item, "setString:forType:", send(url, "absoluteString"),
                    string("public.file-url"), restype=ctypes.c_bool, argtypes=(pointer, pointer))
        assert send(item, "setString:forType:", string(path.name),
                    string("public.utf8-plain-text"), restype=ctypes.c_bool,
                    argtypes=(pointer, pointer))
        send(items, "addObject:", item, restype=None, argtypes=(pointer,))
    if text:
        item = send(send(_class(b"NSPasteboardItem"), "alloc"), "init")
        send(item, "setString:forType:", string(text), string("public.utf8-plain-text"),
             restype=ctypes.c_bool, argtypes=(pointer, pointer))
        send(items, "addObject:", item, restype=None, argtypes=(pointer,))
    assert send(board, "writeObjects:", items, restype=ctypes.c_bool, argtypes=(pointer,))


@mac
@pytest.mark.parametrize("references", [True, False], ids=["reference", "path"])
def test_files_copied_in_the_finder_are_read_by_path(tmp_path, references):
    note, folder = tmp_path / "Notes für später.txt", tmp_path / "GHManage"
    note.write_text("hello")
    folder.mkdir()
    _copy([note, folder], references=references)
    read = mac_a11y.pasteboard_files(BOARD)
    assert [os.path.realpath(p) for p in read] == [
        os.path.realpath(p) for p in (note, folder)]


@mac
def test_a_copied_file_thats_gone_and_plain_text_are_no_files(tmp_path):
    gone = tmp_path / "gone.txt"
    gone.write_text("x")
    _copy([gone])
    gone.unlink()
    assert mac_a11y.pasteboard_files(BOARD) == []
    _copy([], text="only words")
    assert mac_a11y.pasteboard_files(BOARD) == []


@mac
def test_the_app_is_in_front_only_with_a_window_that_has_the_keyboard(app):
    """wx.GetActiveWindow says None whatever has the keyboard."""
    from thechatplace.ui.main_frame import MainFrame
    fake_env.pump(lambda: not mac_a11y.app_is_in_front(), timeout=5)
    assert mac_a11y.app_is_in_front() is False
    window = wx.Frame(None, title="In front")
    dialog = wx.Dialog(window, title="A dialog")
    try:
        for shown in (window, dialog):
            shown.Show()
            shown.Raise()
            mac_a11y.activate_app()
            assert fake_env.pump(lambda: mac_a11y.app_is_in_front(), timeout=5), shown.GetTitle()
            assert MainFrame._app_is_active()
    finally:
        dialog.Destroy()
        window.Destroy()


@pytest.mark.skipif(sys.platform == "darwin", reason="off a Mac")
def test_elsewhere_neither_is_asked():
    assert mac_a11y.app_is_in_front() is None
    assert mac_a11y.pasteboard_files() == []
