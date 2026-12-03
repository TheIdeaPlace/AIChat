"""Alt+L lands on the open chat's row in the session list, selected (#830).
These tests construct windows: run them in the VM or CI only."""
import pytest

wx = pytest.importorskip("wx")

from test_ui_hidden import _key, env, frame, select, settle  # noqa: F401,E402
from thechatplace import platform_paths  # noqa: E402
from thechatplace.express import EXPRESS_KEY  # noqa: E402
from thechatplace.ui.a11y import access_key  # noqa: E402

#: A Mac has no access keys.
pytestmark = pytest.mark.skipif(wx.Platform == "__WXMAC__", reason="no access keys on a Mac")


@pytest.fixture
def moves(frame, monkeypatch):
    """What the session list was told: each row selected, and "focus"."""
    told = []
    real = frame.session_list.SetSelection
    monkeypatch.setattr(frame.session_list, "SetSelection",
                        lambda row: (told.append(row), real(row)))
    monkeypatch.setattr(frame.session_list, "SetFocus", lambda: told.append("focus"))
    return told


def open_chat(frame, title):
    select(frame, title)
    frame.on_open_session()
    settle(frame)
    return frame._list_keys.index(frame._open.key)


def alt_l(frame, monkeypatch, focus, **keys):
    """Alt+L with ``focus`` focused. True if it was left to go on to Windows'
    dialog manager or GTK, which move the focus."""
    return _key(frame, monkeypatch, focus, ord("L"), alt=True, **keys)


def away(frame, moves, row):
    """On another row than ``row``, as if arrowed to."""
    other = next(i for i in range(frame.session_list.GetCount()) if i != row)
    frame.session_list.SetSelection(other)
    moves.clear()
    return other


def test_from_anywhere_it_selects_the_open_chats_row_and_the_key_goes_on(
        frame, env, monkeypatch, moves):
    # The reply area's buttons pass the key on themselves (test_access_keys.py).
    asked = []
    monkeypatch.setattr(frame, "_access_key_from_reply_area",
                        lambda event, focus: asked.append(focus))
    row = open_chat(frame, "Hub probe")
    for place in (frame.chat_list, frame.reply_text, frame.send_btn, frame.activity_check,
                  frame.session_list):
        away(frame, moves, row)
        assert alt_l(frame, monkeypatch, place), place
        # One selection, and the focus is never set here: it's read once.
        assert moves == [row] and frame.session_list.GetSelection() == row, place
        moves.clear()
        # There already: nothing is selected again, so nothing's read again.
        assert alt_l(frame, monkeypatch, place), place
        assert moves == [], place
    assert frame.send_btn in asked


def test_a_chat_thats_read_only_here_too(frame, env, monkeypatch, moves):
    row = open_chat(frame, "Blocked one")
    away(frame, moves, row)
    assert alt_l(frame, monkeypatch, frame.chat_list)
    assert frame.session_list.GetSelection() == row


def test_with_no_chat_open_or_its_row_not_listed_your_row_stays(frame, env, monkeypatch, moves):
    select(frame, "Quiet one")
    mine = frame.session_list.GetSelection()
    moves.clear()
    assert alt_l(frame, monkeypatch, frame.chat_list)
    assert moves == [] and frame.session_list.GetSelection() == mine
    open_chat(frame, "Hub probe")
    frame._set_session_filter("one")  # leaves the open chat out
    assert frame._open.key not in frame._list_keys
    frame.session_list.SetSelection(1)
    moves.clear()
    assert alt_l(frame, monkeypatch, frame.chat_list)
    assert moves == [] and frame.session_list.GetSelection() == 1


def test_with_express_open_its_row(frame, env, monkeypatch, moves):
    frame._express_set(True, say=False)
    settle(frame)
    frame.session_list.SetSelection(frame._list_keys.index(EXPRESS_KEY))
    frame.on_open_session()
    assert frame._express_open
    away(frame, moves, 0)
    assert alt_l(frame, monkeypatch, frame.chat_list)
    assert moves == [0] and frame._list_keys[0] == EXPRESS_KEY


def test_windows_caret_on_another_row_is_put_right(frame, env, monkeypatch, moves):
    """bld13: the open chat's row was selected, with Windows' caret on the row
    below, which is what was read, as "not selected"."""
    if wx.Platform != "__WXMSW__":
        pytest.skip("Windows' list box caret")
    open_chat(frame, "Hub probe")
    row = frame._list_keys.index(frame._open.key)
    monkeypatch.setattr(platform_paths, "list_box_caret", lambda hwnd: row + 1)
    moves.clear()
    assert alt_l(frame, monkeypatch, frame.chat_list)
    assert moves == [row]


def test_other_keys_leave_the_list_alone(frame, env, monkeypatch, moves):
    row = open_chat(frame, "Hub probe")
    other = away(frame, moves, row)
    for code, keys in ((ord("L"), {}), (ord("M"), {"alt": True}),
                       (ord("L"), {"alt": True, "ctrl": True}),  # AltGr on many keyboards
                       (ord("L"), {"ctrl": True})):
        _key(frame, monkeypatch, frame.chat_list, code, **keys)
        assert moves == [] and frame.session_list.GetSelection() == other
    # Ctrl+1 and Go to Sessions are as they were: the row you were on.
    frame.focus_sessions()
    assert moves == ["focus"] and frame.session_list.GetSelection() == other
    # The letter is the label's own.
    assert access_key(frame.sessions_label.GetLabel()) == "l"


def test_shift_with_it_only_where_windows_takes_it(frame, env, monkeypatch, moves):
    row = open_chat(frame, "Hub probe")
    away(frame, moves, row)
    alt_l(frame, monkeypatch, frame.chat_list, shift=True)
    assert moves == ([row] if wx.Platform == "__WXMSW__" else [])
