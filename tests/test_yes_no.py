"""The one dialog every Yes or No question is asked with (#774): its answers,
by real keys where a runner has them, what a screen reader is given, and that
nothing asks one any other way."""
import ast
import sys
from pathlib import Path

import pytest

UI = Path(__file__).resolve().parent.parent / "thechatplace"


def test_every_yes_or_no_question_is_asked_with_the_shared_dialog():
    """A Yes/No box of Windows' or a Mac's own ignores Escape. One with Cancel
    too is answered by it, so those may be wx's."""
    own = []
    for path in sorted(UI.rglob("*.py")):
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            if not isinstance(node, ast.Call):
                continue
            names = {n.attr for arg in [*node.args, *(k.value for k in node.keywords)]
                     for n in ast.walk(arg) if isinstance(n, ast.Attribute)}
            called = node.func.attr if isinstance(node.func, ast.Attribute) else ""
            if called in ("MessageBox", "MessageDialog") and (
                    names & {"YES_NO", "YES"} and "CANCEL" not in names):
                own.append(f"{path.name}:{node.lineno}")
    assert own == [], "ask with dialogs.ask_yes_no, which Escape answers"


wx = pytest.importorskip("wx")

from markers import atk, mac, msaa  # noqa: E402
from test_ui_hidden import env, frame  # noqa: F401,E402
from test_ui_shift_enter import shown  # noqa: E402

LONG = ("Its conversation is deleted from this computer and can't be brought back. " * 6).strip()

#: A Mac's CI runner may not let a test post keys, and gives buttons no focus
#: with Full Keyboard Access off: Return is checked there by its key equivalent.
real_keys = pytest.mark.skipif(sys.platform == "darwin", reason="no real keys on a Mac's runner")


@pytest.fixture
def ask(frame, monkeypatch):  # noqa: F811
    """``ask(act, **options)``: the real dialog, shown over the window;
    ``act(dialog)`` once it's up. Returns its answer."""
    from thechatplace.ui import dialogs
    real = getattr(dialogs.YesNoDialog, "real", dialogs.YesNoDialog)
    up = []

    class Watched(real):
        def __init__(self, *args, **kwargs):
            super().__init__(*args, **kwargs)
            up.append(self)
    monkeypatch.setattr(dialogs, "YesNoDialog", Watched)

    def ask(act, text="Delete it?", title="Delete Session", **options):
        shown(frame)
        late, errors = [], []

        def drive():
            try:
                act(up[-1])
            except Exception as error:  # noqa: BLE001 - wx swallows a timer's
                errors.append(error)
                up[-1].EndModal(wx.ID_ABORT)

        def give_up():
            if up and up[-1] and up[-1].IsModal():
                late.append(True)
                up[-1].EndModal(wx.ID_ABORT)
        wx.CallLater(500, drive)
        guard = wx.CallLater(10000, give_up)
        try:
            answer = dialogs.ask_yes_no(text, title, frame, **options)
        finally:
            guard.Stop()
        if errors:
            raise errors[0]
        assert not late, "nothing closed it"
        return answer
    return ask


def key(code, modifiers=wx.MOD_NONE):
    return lambda dialog: wx.UIActionSimulator().Char(code, modifiers)


@real_keys
@pytest.mark.parametrize("default_yes", [False, True])
@pytest.mark.parametrize("code, answer", [
    (wx.WXK_ESCAPE, False), (ord("Y"), True), (ord("N"), False), (wx.WXK_RETURN, None)],
    ids=["Escape", "Y", "N", "Return"])
def test_keys_answer_it(ask, code, answer, default_yes):
    """Escape is always No. Return is the default button."""
    assert ask(key(code), default_yes=default_yes) is (
        default_yes if answer is None else answer)


@real_keys
def test_alt_f4_or_the_close_button_is_no(ask):
    assert ask(lambda dialog: dialog.Close(), default_yes=True) is False


@pytest.mark.parametrize("button, answer", [("yes", True), ("no", False)])
def test_its_buttons_answer_it(ask, button, answer):
    def press(dialog):
        target = getattr(dialog, button)
        click = wx.CommandEvent(wx.wxEVT_BUTTON, target.GetId())
        click.SetEventObject(target)
        target.GetEventHandler().ProcessEvent(click)
    assert ask(press) is answer


@pytest.mark.parametrize("answer", [True, False])
def test_what_yes_does_is_done_while_it_is_up(ask, answer):
    up, done = [], []

    def press(dialog):
        up.append(dialog)
        dialog._answer(wx.ID_YES if answer else wx.ID_NO)
    assert ask(press, on_yes=lambda: done.append(up[0].IsModal())) is answer
    assert done == ([True] if answer else [])


@pytest.mark.parametrize("default_yes", [False, True])
def test_it_opens_on_its_default_button(ask, default_yes):
    seen = {}

    def look(dialog):
        seen.update(default=dialog.GetDefaultItem().GetId(), escape=dialog.GetEscapeId(),
                    title=dialog.GetTitle(), text=dialog.question.GetLabel(),
                    labels=(dialog.yes.GetLabel(), dialog.no.GetLabel()),
                    order=dialog.yes.GetPosition().x < dialog.no.GetPosition().x)
        focus = wx.Window.FindFocus()
        if sys.platform != "darwin":
            assert focus is dialog.default
        dialog.EndModal(wx.ID_NO)
    ask(look, text="Salt & pepper?", default_yes=default_yes)
    assert seen == {"default": wx.ID_YES if default_yes else wx.ID_NO, "escape": wx.ID_NO,
                    "title": "Delete Session", "text": "Salt & pepper?",
                    "labels": ("&Yes", "&No"), "order": True}


def test_a_long_question_is_shown_whole(ask):
    def look(dialog):
        inside = dialog.GetClientSize()
        for child in (dialog.question, dialog.yes, dialog.no):
            box = child.GetRect()
            assert box.right <= inside.width and box.bottom <= inside.height, child
        assert dialog.question.GetSize().height >= dialog.question.GetBestSize().height
        assert dialog.question.GetRect().bottom < dialog.yes.GetRect().top
        dialog.EndModal(wx.ID_NO)
    ask(look, text=LONG)


@real_keys
def test_ctrl_c_copies_the_question_and_leaves_it_open(ask, env):  # noqa: F811
    from thechatplace.ui import clipboard
    copied = []
    real, clipboard.copy_text = clipboard.copy_text, copied.append

    def copy(dialog):
        event = wx.KeyEvent(wx.wxEVT_CHAR_HOOK)
        event.SetKeyCode(ord("C"))
        event.SetControlDown(True)
        dialog.GetEventHandler().ProcessEvent(event)
        assert dialog.IsModal()
        dialog.EndModal(wx.ID_NO)
    try:
        ask(copy)
    finally:
        clipboard.copy_text = real
    assert copied == ["Delete Session\n\nDelete it?"]


@msaa
@pytest.mark.parametrize("default_yes", [False, True])
def test_windows_reports_the_focus_on_its_button_once(ask, frame, default_yes):  # noqa: F811
    """So the question and the button are read once (#959)."""
    import win_events
    handles, told = {}, []
    with win_events.Watcher() as watcher:
        def look(dialog):
            handles.update({c.GetHandle(): c.GetLabel() for c in dialog.GetChildren()})
            watcher.settle(frame.GetHandle())
            told.extend(handles[hwnd] for hwnd, part, child, event in watcher.take()
                        if event == "focus" and part == "client" and hwnd in handles)
            dialog.EndModal(wx.ID_NO)
        ask(look, default_yes=default_yes)
    assert told == ["&Yes" if default_yes else "&No"]


@atk
def test_orca_is_given_the_question_with_the_button(ask):
    from thechatplace.ui import gtk_a11y

    def look(dialog):
        assert gtk_a11y.get_description(dialog.default) == "Delete it?"
        dialog.EndModal(wx.ID_NO)
    ask(look)


@mac
def test_a_macs_return_and_voiceover(ask):
    from thechatplace.ui import mac_a11y

    def look(dialog):
        assert mac_a11y.key_equivalent(dialog.no)[0] == "\r"
        assert mac_a11y.key_equivalent(dialog.yes)[0] != "\r"
        assert mac_a11y.get_help(dialog.no) == "Delete it?"
        dialog.EndModal(wx.ID_NO)
    ask(look)


def test_one_test_or_the_probe_can_still_answer_it_as_a_message_box(frame, monkeypatch):  # noqa: F811
    from thechatplace.ui.dialogs import ask_yes_no
    asked = []
    monkeypatch.setattr(wx, "MessageBox", lambda *args: asked.append(args) or wx.YES)
    assert ask_yes_no("Go?", "Title", frame, default_yes=True, warning=True) is True
    assert asked == [("Go?", "Title", wx.YES_NO | wx.YES_DEFAULT | wx.ICON_WARNING, frame)]
