"""TypingBox (#841): every box you type in reads with a line break where
Shift+Enter, in a Windows rich edit box, puts a vertical tab, and nothing in
the box itself changes. These tests build windows: run them in the VM or CI
only. tests/test_ui_shift_enter.py types into them with real keys."""
import sys

import pytest

wx = pytest.importorskip("wx")

from test_ui_hidden import env, frame  # noqa: F401,E402
from markers import msaa  # noqa: E402
from thechatplace.ui.a11y import is_rich_box, set_accessible_name  # noqa: E402
from thechatplace.ui.typing_box import TypingBox  # noqa: E402

#: As the VM's TE_RICH2 box gave it for "a", Shift+Enter, "b", Enter, "c".
TYPED = "a\vb\nc"


@pytest.fixture
def box(frame):
    made = TypingBox(frame, value=TYPED)
    yield made
    made.Destroy()


def test_its_a_multi_line_rich_box_whatever_style_its_given(frame):
    made = TypingBox(frame, style=wx.TE_PROCESS_TAB)
    try:
        assert isinstance(made, wx.TextCtrl) and made.IsMultiLine() and made.IsEditable()
        style = made.GetWindowStyleFlag()
        assert style & wx.TE_RICH2 and style & wx.TE_PROCESS_TAB
        assert is_rich_box(made)
    finally:
        made.Destroy()


def test_its_text_reads_with_line_breaks(box):
    assert box.GetValue() == "a\nb\nc"
    assert box.Value == "a\nb\nc"
    box.SetSelection(1, 4)
    assert box.GetStringSelection() == "\nb\n" == box.StringSelection
    # The box's own text is as it was: only what's read changes.
    assert box.raw_value().replace("\v", "\n") == box.GetValue()
    if sys.platform != "win32":
        assert box.raw_value() == TYPED  # GTK and Cocoa keep the character as given


def test_reading_it_moves_nothing(box):
    box.SetInsertionPoint(2)
    box.GetValue()
    assert box.GetInsertionPoint() == 2
    assert box.GetLastPosition() == len(box.GetValue())
    box.SetSelection(1, 3)
    box.GetStringSelection()
    assert box.GetSelection() == (1, 3)


def test_text_read_and_put_back_is_the_same_length_and_caret(box):
    """A draft kept and put back, a queued message given back: what's read
    goes back in, and the caret goes where it was."""
    text, end = box.GetValue(), box.GetLastPosition()
    box.SetInsertionPoint(3)
    where = box.GetInsertionPoint()
    box.ChangeValue(text)
    box.SetInsertionPoint(where)
    assert box.GetValue() == text and box.GetLastPosition() == end
    assert box.GetInsertionPoint() == 3
    box.SetValue(text)
    assert box.GetValue() == text and "\v" not in box.raw_value()


def test_an_older_draft_with_the_character_reads_as_a_line_break(box):
    box.ChangeValue("kept\vfrom before")
    assert box.GetValue() == "kept\nfrom before"
    box.ChangeValue("")
    assert box.GetValue() == "" and box.raw_value() == ""


def test_the_reply_box_and_the_dialogs_boxes_are_typing_boxes(frame):
    from thechatplace.ui.dialogs import AskAsideDialog, ExpressReplyDialog, PromptEditDialog
    assert isinstance(frame.reply_text, TypingBox)
    for dialog, box in ((PromptEditDialog(frame, "New Prompt"), "text"),
                        (ExpressReplyDialog(frame, "Reply to Probe (Claude)", lambda text: True),
                         "text"),
                        (AskAsideDialog(frame, "Probe", lambda question, on_event: "no"),
                         "question")):
        try:
            assert isinstance(getattr(dialog, box), TypingBox), type(dialog).__name__
        finally:
            dialog.Destroy()


def test_the_reply_box_reads_line_breaks(frame):
    frame.reply_text.ChangeValue("first\vsecond")
    assert frame.reply_text.GetValue() == "first\nsecond"


@msaa
def test_a_screen_reader_is_given_the_boxs_own_text(frame):
    """What MSAA reports stays Windows' own box's text, the vertical tab
    included: the line break is only for what the app reads."""
    box = TypingBox(frame)
    try:
        wx.StaticText(frame, label="Notes:")
        set_accessible_name(box, "Notes")
        box.ChangeValue(TYPED)
        value = box.GetAccessible().GetValue(0)
        assert value == (wx.ACC_OK, box.raw_value().replace("\n", "\r"))
        if "\v" in box.raw_value():
            assert "\v" in value[1]
    finally:
        box.Destroy()
