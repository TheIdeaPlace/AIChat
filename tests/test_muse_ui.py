"""Muse Code sign-in UI behavior (tests precede implementation)."""

import time

import pytest

pytest_plugins = ["test_ui_hidden"]

wx = pytest.importorskip("wx")

import fake_env  # noqa: E402
from markers import atk  # noqa: E402


def test_muse_sign_in_is_available_from_tools_sign_in_submenu(frame, monkeypatch):
    """Setup stays available alongside the other providers even when Muse is absent."""
    from thechatplace.ui import main_frame

    called = []
    monkeypatch.setattr(frame, "_check_muse_sign_in", lambda: called.append(True))
    bar = frame.GetMenuBar()
    tools_index = next(i for i in range(bar.GetMenuCount()) if bar.GetMenuLabelText(i) == "Tools")
    tools = bar.GetMenu(tools_index)
    sign_in = next(item.GetSubMenu() for item in tools.GetMenuItems()
                   if item.GetItemLabelText() == "Sign In")
    assert [item.GetItemLabelText() for item in sign_in.GetMenuItems()] == [
        "Claude Code...", "Codex...", "Copilot...", "Muse Code..."]
    assert frame.menu_items["muse_sign_in"].GetMenu() is sign_in
    frame.on_muse_sign_in()
    assert called == [True]


def test_muse_missing_status_uses_the_same_ok_message_box_as_copilot(frame, monkeypatch):
    from thechatplace.ui import main_frame
    from thechatplace import muse_signin

    shown = []
    monkeypatch.setattr(wx, "MessageBox",
                        lambda *args, **kwargs: shown.append((args, kwargs)) or wx.OK)
    monkeypatch.setattr(main_frame, "MessageDialog",
                        lambda *args, **kwargs: pytest.fail("missing Muse must use the native OK dialog"))
    status = muse_signin.SignIn(False, signed_in=False, missing=True,
                                problem="Muse Code wasn't found")
    status_text = "Muse Code wasn't found. Install Muse Code, then choose Muse Code Sign-in again."
    monkeypatch.setattr(main_frame.muse_signin, "describe", lambda value: status_text)
    frame._on_muse_sign_in_result(status)

    assert shown
    args, kwargs = shown[-1]
    assert args[1] == "Muse Code Sign-in"
    assert status_text in args[0]
    assert "muse --version" in args[0]
    assert args[2] == wx.OK | wx.ICON_WARNING
    assert args[3] is frame


def test_muse_sign_in_starts_device_flow_only_after_confirmation(frame, monkeypatch):
    from thechatplace.ui import main_frame
    from thechatplace import muse_signin

    answers = [wx.NO, wx.YES]
    monkeypatch.setattr(wx, "MessageBox", lambda *args, **kwargs: answers.pop(0))
    started = []
    monkeypatch.setattr(frame, "_start_muse_device_login", lambda status: started.append(status))
    status = muse_signin.SignIn(True, signed_in=False, credential_required=True,
                                account_state="loggedOut", executable="muse.exe")
    monkeypatch.setattr(main_frame.muse_signin, "describe", lambda value: "Muse Code isn't signed in.")

    frame._on_muse_sign_in_result(status)
    assert started == []
    frame._on_muse_sign_in_result(status)
    assert len(started) == 1 and started[0] is status


def test_muse_sign_in_check_ignores_results_after_close(frame, monkeypatch):
    from thechatplace.ui import main_frame

    frame._closing = True
    shown = []
    monkeypatch.setattr(wx, "MessageBox", lambda *args, **kwargs: shown.append(args))
    from thechatplace import muse_signin
    status = muse_signin.SignIn(False, signed_in=False, missing=True,
                                problem="Muse Code wasn't found")
    frame._on_muse_sign_in_result(status)
    assert shown == []


def test_muse_login_dialog_names_selectable_code_and_actions(app):
    from thechatplace.ui.dialogs import MuseLoginDialog

    opened = []
    dialog = MuseLoginDialog(None, "https://example.test/device", "ABCD-EFGH",
                             lambda: opened.append(True))
    try:
        assert dialog.url.GetValue() == "https://example.test/device"
        assert dialog.code.GetValue() == "ABCD-EFGH"
        assert dialog.url.GetName() == "Browser address"
        assert dialog.code.GetName() == "Device code"
        assert dialog.open_button.GetLabelText() == "Open Browser"
        assert dialog.cancel_button.GetLabelText() == "Cancel"
        for _ in range(2):  # it stays on: a page closed by mistake opens again
            dialog.open_button.ProcessEvent(wx.CommandEvent(wx.wxEVT_BUTTON,
                                                            dialog.open_button.GetId()))
            assert dialog.open_button.IsEnabled()
        assert opened == [True, True]
    finally:
        dialog.Destroy()


def test_open_browser_is_never_turned_off_under_the_focus(app, monkeypatch):
    """A button turned off while it has the focus leaves a screen reader
    nowhere (#701, second review)."""
    from thechatplace.ui.dialogs import MuseLoginDialog
    dialog = MuseLoginDialog(None, "https://example.test/device", "ABCD-EFGH", lambda: True)
    turned = []  # recorded: wx swallows a failure raised in a button's handler
    try:
        monkeypatch.setattr(dialog.open_button, "Disable", lambda: turned.append("off"))
        monkeypatch.setattr(dialog.open_button, "Enable", lambda on=True: turned.append(on))
        dialog.open_button.ProcessEvent(wx.CommandEvent(wx.wxEVT_BUTTON,
                                                        dialog.open_button.GetId()))
        assert turned == []
    finally:
        dialog.Destroy()


@atk
def test_a_drop_down_reached_by_tab_scrolls_into_view_on_linux(app):
    """GTK tells wx nothing when a drop-down gets the focus, so a lower
    question's stayed out of sight, with its label (#701). Not when only the
    mouse wheel moves the page: that's you looking elsewhere."""
    from thechatplace.ui.dialogs import MuseApprovalDialog
    options = [{"label": "One"}, {"label": "Two"}]
    dialog = MuseApprovalDialog(None, "Synthetic", "Questions need answers", "", "question",
                                questions=[{"id": str(n), "question": f"Synthetic question {n}?",
                                            "options": options} for n in range(4)])
    body = dialog.summary.GetParent()

    def in_view(pick):
        label = pick.GetPrevSibling()
        return (label.GetPosition().y >= 0
                and pick.GetPosition().y + pick.GetSize().height <= body.GetClientSize().height)
    try:
        dialog.Show()
        fake_env.pump(lambda: body.GetVirtualSize().height > body.GetClientSize().height)
        dialog.summary.SetFocus()
        dialog.ProcessWindowEvent(wx.IdleEvent())
        first, last = dialog.answer_controls[0][0], dialog.answer_controls[-1][0]
        assert in_view(first) and not in_view(last)
        for pick in (last, first):  # down to it, and back up
            pick.SetFocus()
            assert wx.Window.FindFocus() is pick
            dialog.ProcessWindowEvent(wx.IdleEvent())
            assert in_view(pick)
        body.Scroll(0, 1000)
        dialog.ProcessWindowEvent(wx.IdleEvent())
        assert not in_view(first)
    finally:
        dialog.Destroy()


def _labels_and_names(dialog):
    """(each control's name, the label shown just before it), in order."""
    body = dialog.summary.GetParent()
    pairs, before = [], None
    for child in body.GetChildren():
        if isinstance(child, wx.StaticText):
            before = child.GetLabelText()
        elif isinstance(child, (wx.TextCtrl, wx.Choice, wx.CheckListBox, wx.ListCtrl)):
            pairs.append((child.GetName(), before))
            before = None
    return pairs


@pytest.mark.parametrize("questions, names", [
    ([{"id": "a", "question": "Which synthetic scope?", "options": [{"label": "One"}]}],
     ["Question", "Choices", "Your own answer"]),
    ([{"id": "a", "question": "Which synthetic checks?", "options": [{"label": "One"}],
       "selection": {"mode": "multiple"}},
      {"id": "b", "question": "Name this fixture", "options": []}],
     ["Question 1", "Choices for question 1", "Your own answer to question 1",
      "Question 2", "Your answer to question 2"])])
def test_an_answer_controls_name_is_the_short_label_shown(app, questions, names):
    """The question has its own box: repeating it, and how to answer, in the
    name of every control is a lot to hear at each Tab (#701)."""
    from thechatplace.ui.dialogs import MuseApprovalDialog
    dialog = MuseApprovalDialog(None, "Synthetic", "Questions need answers", "", "question",
                                questions=questions)
    try:
        assert _labels_and_names(dialog)[1:] == [(name, name) for name in names]
    finally:
        dialog.Destroy()


def test_muse_status_check_does_not_start_a_duplicate_worker(frame, monkeypatch):
    frame._muse_signin_busy = True
    submitted = []
    monkeypatch.setattr(frame._pool, "submit", lambda *args, **kwargs: submitted.append(True))
    frame._check_muse_sign_in()
    assert submitted == []


def test_muse_dialog_restores_the_control_that_invoked_it(frame, monkeypatch):
    from thechatplace.ui import main_frame

    class Focus:
        def __init__(self):
            self.restored = False
        def IsShown(self): return True
        def IsEnabled(self): return True
        def SetFocus(self): self.restored = True

    focus = Focus()
    monkeypatch.setattr(wx.Window, "FindFocus", staticmethod(lambda: focus))
    monkeypatch.setattr(frame, "_modal", lambda dialog: wx.ID_OK)
    frame._muse_modal(object())
    assert focus.restored


def test_muse_login_completion_rechecks_without_reprompting(frame, monkeypatch):
    checks = []
    monkeypatch.setattr(frame, "_check_muse_sign_in",
                        lambda report_only=False: checks.append(report_only))
    monkeypatch.setattr(wx, "CallAfter", lambda fn, *args: fn(*args))

    import threading
    operation = {"cancel": threading.Event(), "flow": None, "dialog": None}
    frame._muse_login_operation = operation
    frame._on_muse_login_done("granted", operation)
    assert checks == [True]


@pytest.mark.parametrize("state,method", [("apiKey", "an API key"), ("envKey", "META_API_KEY")])
def test_muse_key_states_show_guidance_without_a_login_offer(frame, monkeypatch, state, method):
    from thechatplace import muse_signin
    shown = []
    monkeypatch.setattr(wx, "MessageBox", lambda *args: shown.append(args) or wx.OK)
    monkeypatch.setattr(frame, "_muse_modal", lambda dialog: pytest.fail("read-only status dialog"))
    frame._on_muse_sign_in_result(muse_signin.SignIn(True, signed_in=False,
        account_state=state, method=method, credential_required=True))
    assert len(shown) == 1
    assert shown[0][2] == wx.OK | wx.ICON_WARNING


def test_muse_unknown_account_does_not_show_installation_commands(frame, monkeypatch):
    from thechatplace import muse_signin
    shown = []

    monkeypatch.setattr(wx, "MessageBox", lambda *args: shown.append(args[0]) or wx.OK)
    monkeypatch.setattr(frame, "_muse_modal", lambda dialog: pytest.fail("read-only status dialog"))
    frame._on_muse_sign_in_result(muse_signin.SignIn(False, problem="Update Muse Code and retry"))
    assert "Update Muse Code" in shown[0] and "install.ps1" not in shown[0]


@pytest.mark.parametrize("known,signed_in,state,required,report_only,icon", [
    (True, True, "accountLogin", True, False, wx.ICON_INFORMATION),
    (False, None, "", False, False, wx.ICON_WARNING),
    (True, False, "loggedOut", True, True, wx.ICON_WARNING),
    (True, False, "loggedOut", False, False, wx.ICON_INFORMATION),
])
def test_muse_status_notices_use_native_ok_and_restore_focus(
        frame, monkeypatch, known, signed_in, state, required, report_only, icon):
    from thechatplace import muse_signin
    from thechatplace.ui import main_frame
    shown, restored = [], []
    monkeypatch.setattr(wx, "MessageBox", lambda *args: shown.append(args) or wx.OK)
    monkeypatch.setattr(main_frame, "MessageDialog", lambda *a, **k: pytest.fail("read-only status dialog"))
    monkeypatch.setattr(frame, "_restore_muse_focus", lambda: restored.append(True))
    frame._on_muse_sign_in_result(muse_signin.SignIn(
        known, signed_in=signed_in, account_state=state, credential_required=required), report_only)
    assert len(shown) == 1 and shown[0][1:] == ("Muse Code Sign-in", wx.OK | icon, frame)
    assert restored == [True]


def test_muse_unavailable_before_login_uses_native_ok_warning(frame, monkeypatch):
    from thechatplace import muse_signin
    from thechatplace.ui import main_frame
    shown, restored = [], []
    monkeypatch.setattr(wx, "MessageBox", lambda *args: shown.append(args) or wx.OK)
    monkeypatch.setattr(main_frame, "MessageDialog", lambda *a, **k: pytest.fail("read-only error dialog"))
    monkeypatch.setattr(frame, "_restore_muse_focus", lambda: restored.append(True))
    frame._start_muse_device_login(muse_signin.SignIn(True))
    assert "no longer available" in shown[0][0]
    assert shown[0][2] == wx.OK | wx.ICON_WARNING
    assert restored == [True]


def test_muse_browser_failure_ok_notice_belongs_to_device_dialog(frame, monkeypatch):
    from thechatplace import platform_paths
    parent = object()
    shown = []

    def fail(url): raise OSError("private browser failure")

    monkeypatch.setattr(platform_paths, "open_url", fail)
    monkeypatch.setattr(wx, "MessageBox", lambda *args: shown.append(args) or wx.OK)
    assert frame._open_muse_browser("https://example.test/device", parent) is False
    assert shown[0][2] == wx.OK | wx.ICON_WARNING and shown[0][3] is parent
    assert "private" not in shown[0][0]


def test_open_browser_can_be_pressed_again_after_a_failure(app, monkeypatch):
    from thechatplace.ui.dialogs import MuseLoginDialog
    dialog = MuseLoginDialog(None, "https://example.test/device", "ABC", lambda: False)
    try:
        dialog.open_button.ProcessEvent(wx.CommandEvent(wx.wxEVT_BUTTON, dialog.open_button.GetId()))
        assert dialog.open_button.IsEnabled()
    finally:
        dialog.Destroy()


def test_muse_duplicate_activation_does_not_replace_focus_or_announce(frame, env, monkeypatch):
    import threading
    frame._muse_login_operation = {"cancel": threading.Event(), "flow": None, "dialog": None}
    calls = []
    monkeypatch.setattr(frame, "_check_muse_sign_in", lambda: calls.append(True))
    before = list(env["feedback"])
    frame.on_muse_sign_in()
    assert calls == [] and env["feedback"] == before


def test_muse_late_completion_after_cancel_rechecks_and_clears_operation(frame, monkeypatch):
    import threading
    checks = []
    monkeypatch.setattr(frame, "_check_muse_sign_in", lambda report_only=False: checks.append(report_only))
    monkeypatch.setattr(wx, "CallAfter", lambda fn, *args: fn(*args))

    class DestroyedDialog:
        def IsModal(self): raise RuntimeError("wrapped C/C++ object has been deleted")

    operation = {"cancel": threading.Event(), "flow": None, "dialog": DestroyedDialog()}
    frame._muse_login_operation = operation
    frame._on_muse_login_done("cancelled", operation)
    assert frame._muse_login_operation is None and checks == [True]


def test_muse_host_is_reachable_for_cleanup_before_prompt_callback_runs(frame, monkeypatch):
    import threading
    from thechatplace import muse_signin
    queued, callbacks = [], []
    closed = threading.Event()

    class Flow:
        def start(self): return muse_signin.LoginPrompt("https://example.test/device", "ABC")
        def close(self): closed.set()

    flow = Flow()
    monkeypatch.setattr(muse_signin, "LoginFlow", lambda executable: flow)
    monkeypatch.setattr(frame._pool, "submit", lambda fn: queued.append(fn))
    monkeypatch.setattr(wx, "CallAfter", lambda fn, *args: callbacks.append((fn, args)))
    status = muse_signin.SignIn(True, signed_in=False, credential_required=True,
                                account_state="loggedOut", executable="synthetic")
    frame._start_muse_device_login(status)
    queued.pop()()
    assert callbacks  # prompt is queued but its UI callback has not run
    frame._cancel_muse_login()
    assert closed.wait(2)
    assert frame._muse_login_operation["cancel"].is_set()


def test_muse_start_failure_closes_host_before_reporting_result(frame, monkeypatch):
    from thechatplace import muse_signin
    queued, closed_when_reported = [], []

    class Flow:
        closed = False
        def start(self): raise OSError("private failure")
        def close(self): self.closed = True

    flow = Flow()
    monkeypatch.setattr(muse_signin, "LoginFlow", lambda executable: flow)
    monkeypatch.setattr(frame._pool, "submit", lambda fn: queued.append(fn))
    monkeypatch.setattr(wx, "CallAfter", lambda *args: closed_when_reported.append(flow.closed))
    frame._start_muse_device_login(muse_signin.SignIn(True, executable="synthetic"))
    queued.pop()()
    assert closed_when_reported == [True]


def test_muse_permission_starts_review_on_request_and_uses_native_choice(app, monkeypatch):
    from thechatplace.ui.dialogs import MuseApprovalDialog
    queued, ended = [], []
    monkeypatch.setattr(wx, "CallAfter", lambda fn, *args: queued.append((fn, args)))
    dialog = MuseApprovalDialog(None, "Synthetic", "Run a synthetic command", "Details", "approval",
        choices=({"choiceId": "native-deny", "label": "Deny this request"},),
        heading="Muse Code wants to run a command, using powershell")
    try:
        monkeypatch.setattr(dialog, "EndModal", lambda result: ended.append(result))
        assert queued[0][0] == dialog.summary.SetFocus
        # Named by its heading, which says what the request would do (#701).
        assert dialog.summary.GetName() == "Muse Code wants to run a command, using powershell"
        assert dialog.decision is None
        dialog.choice_buttons[0].ProcessEvent(wx.CommandEvent(
            wx.wxEVT_BUTTON, dialog.choice_buttons[0].GetId()))
        assert dialog.decision == "native-deny" and ended == [wx.ID_OK]
    finally:
        dialog.Destroy()


def test_muse_questions_submit_only_actual_answers(app, monkeypatch):
    from thechatplace.ui.dialogs import MuseApprovalDialog
    monkeypatch.setattr(wx, "CallAfter", lambda *args: None)
    questions = (
        {"id": "single", "question": "Choose a scope", "selection": {"mode": "single"},
         "options": [{"label": "Focused", "description": "Run a few tests"}, {"label": "All"}]},
        {"id": "multiple", "question": "Choose platforms", "selection": {
            "mode": "multiple", "minSelections": 1, "maxSelections": 2},
         "options": [{"label": "Windows"}, {"label": "Mac"}]},
        {"id": "text", "question": "What name?", "selection": {"mode": "single"},
         "options": []},
    )
    dialog = MuseApprovalDialog(None, "Synthetic", "Questions need answers", "", "question",
                                questions=questions)
    try:
        ended = []
        monkeypatch.setattr(dialog, "EndModal", lambda result: ended.append(result))
        assert dialog.answer_controls[0][0].GetSelection() == wx.NOT_FOUND
        dialog.answer_controls[0][0].SetSelection(0)
        dialog.answer_controls[1][0].check(1, True)
        dialog.answer_controls[2][1].SetValue("Synthetic answer")
        dialog._send_answers(None)
        assert dialog.answers == [
            {"questionId": "single", "selectedLabel": "Focused"},
            {"questionId": "multiple", "selectedLabels": ["Mac"]},
            {"questionId": "text", "freeText": "Synthetic answer"},
        ]
        assert dialog.decision == "answer" and ended == [wx.ID_OK]
    finally:
        dialog.Destroy()


SEVERAL = ({"id": "platforms", "question": "Choose platforms", "selection": {
    "mode": "multiple", "minSelections": 1, "maxSelections": 2},
    "options": [{"label": "Windows"}, {"label": "Mac"}]},)


def test_a_question_with_several_answers_uses_the_checked_list(app, monkeypatch):
    """wx's CheckListBox doesn't tell a screen reader on Windows that its rows
    can be checked, and on a Mac ignores Space (#701 review, December 30,
    point 6): the filter dialog's CheckedList is the native checked list on
    each, named as the choices are. On Windows it's the list view with check
    boxes."""
    from thechatplace.ui.dialogs import MuseApprovalDialog
    from thechatplace.ui.filter_dialog import CheckedList
    monkeypatch.setattr(wx, "CallAfter", lambda *args: None)
    dialog = MuseApprovalDialog(None, "Synthetic", "Choose", "", "question", questions=SEVERAL)
    try:
        pick = dialog.answer_controls[0][0]
        assert isinstance(pick, CheckedList)
        assert pick.control.GetName() == "Choices"
        if wx.Platform == "__WXMSW__":
            assert isinstance(pick.control, wx.ListCtrl)
    finally:
        dialog.Destroy()


def test_long_choices_dont_widen_the_dialog_past_its_window(app, monkeypatch):
    """Each row is an option and its description, which can be a sentence:
    the list is no wider than the dialog, whose body scrolls only up and down."""
    from thechatplace.ui.dialogs import MuseApprovalDialog
    monkeypatch.setattr(wx, "CallAfter", lambda *args: None)
    long = "a synthetic description long enough to run well past the dialog's edge " * 3
    questions = ({"id": "many", "question": "Choose", "selection": {"mode": "multiple"},
                  "options": [{"label": "One", "description": long}, {"label": "Two"}]},)
    dialog = MuseApprovalDialog(None, "Synthetic", "Choose", "", "question", questions=questions)
    try:
        dialog.Layout()
        pick = dialog.answer_controls[0][0]
        assert pick.control.GetMinSize().width <= dialog.GetClientSize().width
        body = dialog.summary.GetParent()
        assert body.GetVirtualSize().width <= body.GetClientSize().width + 1
    finally:
        dialog.Destroy()


def test_space_ticks_a_choice_on_a_mac(app, monkeypatch):
    """As in the filter dialog: on a Mac wx's list doesn't take Space, so the
    dialog does, for the list that has the focus."""
    from thechatplace.ui.dialogs import MuseApprovalDialog

    class Key:
        skipped = False
        def GetKeyCode(self):
            return wx.WXK_SPACE
        def HasAnyModifiers(self):
            return False
        def Skip(self):
            self.skipped = True

    monkeypatch.setattr(wx, "CallAfter", lambda *args: None)
    monkeypatch.setattr(wx, "Platform", "__WXMAC__")
    dialog = MuseApprovalDialog(None, "Synthetic", "Choose", "", "question", questions=SEVERAL)
    try:
        pick = dialog.answer_controls[0][0]
        monkeypatch.setattr(wx.Window, "FindFocus", staticmethod(lambda: pick.control))
        key = Key()
        dialog._on_key(key)
        assert pick.is_checked(0) and not key.skipped
    finally:
        dialog.Destroy()


def test_a_choice_and_typed_text_send_the_choice_with_the_text_as_its_note(app, monkeypatch):
    """Muse Code takes an optional note with a chosen option (1.5.5's
    UserInputAnswer), so neither is dropped (#701 review, December 30,
    point 7). Typed text alone, with nothing chosen, is still the answer."""
    from thechatplace.ui.dialogs import MuseApprovalDialog
    monkeypatch.setattr(wx, "CallAfter", lambda *args: None)
    questions = (
        {"id": "single", "question": "Choose a scope", "selection": {"mode": "single"},
         "options": [{"label": "Focused"}, {"label": "All"}]},
        {"id": "multiple", "question": "Choose platforms", "selection": {
            "mode": "multiple", "minSelections": 1, "maxSelections": 2},
         "options": [{"label": "Windows"}, {"label": "Mac"}]},
        {"id": "typed", "question": "Choose a name", "selection": {"mode": "single"},
         "options": [{"label": "Alpha"}]},
    )
    dialog = MuseApprovalDialog(None, "Synthetic", "Questions need answers", "", "question",
                                questions=questions)
    try:
        monkeypatch.setattr(dialog, "EndModal", lambda result: None)
        dialog.answer_controls[0][0].SetSelection(1)
        dialog.answer_controls[0][1].SetValue("Synthetic note on the scope")
        dialog.answer_controls[1][0].check(0, True)
        dialog.answer_controls[1][1].SetValue("Synthetic note on platforms")
        dialog.answer_controls[2][1].SetValue("Synthetic own name")
        dialog._send_answers(None)
        assert dialog.answers == [
            {"questionId": "single", "selectedLabel": "All", "note": "Synthetic note on the scope"},
            {"questionId": "multiple", "selectedLabels": ["Windows"],
             "note": "Synthetic note on platforms"},
            {"questionId": "typed", "freeText": "Synthetic own name"},
        ]
    finally:
        dialog.Destroy()


def test_a_long_request_heading_wraps_inside_the_dialog(app, monkeypatch):
    """A tool's name can be long: the heading wraps rather than running off
    the dialog, and the box under it is still named by the whole of it (#701)."""
    from thechatplace.ui.dialogs import MuseApprovalDialog
    monkeypatch.setattr(wx, "CallAfter", lambda *args: None)
    heading = ("Muse Code wants to write a file, using "
               "synthetic_server__write_a_file_into_the_workspace_with_a_long_name")
    dialog = MuseApprovalDialog(None, "Synthetic", "src/synthetic.py", "", "approval",
                                heading=heading)
    try:
        dialog.Layout()
        right = dialog.heading.GetPosition().x + dialog.heading.GetSize().width
        assert right <= dialog.GetClientSize().width
        assert dialog.summary.GetName() == heading
        # Made narrower, it wraps again rather than running off the side.
        dialog.SetSize(dialog.FromDIP(wx.Size(420, 520)))
        dialog.SendSizeEvent()
        dialog.Layout()
        right = dialog.heading.GetPosition().x + dialog.heading.GetSize().width
        assert right <= dialog.GetClientSize().width
    finally:
        dialog.Destroy()


def test_the_heading_wraps_to_the_dialogs_width_before_it_is_shown(app, monkeypatch):
    """GTK and macOS can say a dialog not shown yet has no size: the heading
    wraps to the width the dialog is made at, not to that (#701)."""
    from thechatplace.ui import dialogs
    monkeypatch.setattr(wx, "CallAfter", lambda *args: None)

    class NotYetSized(dialogs.MuseApprovalDialog):
        def GetClientSize(self):
            return wx.Size(0, 0)
    # Ordinary short words, so how it wraps shows the width it used: at the
    # dialog's width, two lines at most; at the old 200-pixel fallback, five
    # or more.
    heading = ("Muse Code wants to write a file in this chat's folder, using a tool "
               "with a plain & ordinary name")
    dialog = NotYetSized(None, "Synthetic", "src/synthetic.py", "", "approval", heading=heading)
    try:
        assert dialog.heading.GetLabelText().count("\n") <= 1
        # Plain text: the "&" is kept, not taken as a shortcut marker.
        assert "plain & ordinary" in dialog.heading.GetLabelText().replace("\n", " ")
    finally:
        dialog.Destroy()


def test_a_questions_control_characters_are_shown_escaped_and_answered_as_given(app, monkeypatch):
    """The question and its choices come from the model: a control character
    is shown as an escape, but the answer goes back with Muse Code's own
    label, which it checks the answer against (#701)."""
    from thechatplace.ui.dialogs import MuseApprovalDialog
    monkeypatch.setattr(wx, "CallAfter", lambda *args: None)
    questions = ({"id": "one", "question": "Which\x1b[2J scope?", "selection": {"mode": "single"},
                  "options": [{"label": "Focused\x07"}, {"label": "All"}]},)
    dialog = MuseApprovalDialog(None, "Synthetic", "Which scope?", "", "question",
                                questions=questions)
    try:
        monkeypatch.setattr(dialog, "EndModal", lambda result: None)
        texts = [text.GetValue() for text in dialog.question_texts]
        assert any("\\x1b" in text for text in texts)
        assert not any("\x1b" in text for text in texts)
        pick = dialog.answer_controls[0][0]
        assert pick.GetString(0) == "Focused\\x07"
        pick.SetSelection(0)
        dialog._send_answers(None)
        assert dialog.answers == [{"questionId": "one", "selectedLabel": "Focused\x07"}]
    finally:
        dialog.Destroy()


def test_muse_unanswered_question_stays_pending(app, monkeypatch):
    from thechatplace.ui.dialogs import MuseApprovalDialog
    monkeypatch.setattr(wx, "CallAfter", lambda *args: None)
    notices = []
    monkeypatch.setattr(wx, "MessageBox", lambda *args: notices.append(args) or wx.OK)
    dialog = MuseApprovalDialog(None, "Synthetic", "Name this fixture", "", "question",
        questions=({"id": "name", "question": "Which name?", "selection": {"mode": "single"},
                    "options": []},))
    try:
        dialog._send_answers(None)
        assert notices and dialog.decision is None and dialog.answers is None
        assert dialog.GetEscapeId() == wx.ID_CANCEL
    finally:
        dialog.Destroy()


def test_ctrl_enter_sends_a_muse_code_questions_answers(app, monkeypatch):
    """Kelly's December 30 review: the guide says Ctrl+Enter sends the
    answers, as in the reply box and Claude's questions; Enter alone starts a
    new line in Your own answer (#701)."""
    from thechatplace.ui.dialogs import MuseApprovalDialog
    monkeypatch.setattr(wx, "CallAfter", lambda *args: None)
    dialog = MuseApprovalDialog(None, "Synthetic", "Name this fixture", "", "question",
        questions=({"id": "name", "question": "Which name?", "selection": {"mode": "single"},
                    "options": []},))
    try:
        ended = []
        monkeypatch.setattr(dialog, "EndModal", lambda result: ended.append(result))
        text = dialog.answer_controls[0][1]
        text.SetValue("Synthetic name")

        def press(control=False, key=wx.WXK_RETURN):
            event = wx.KeyEvent(wx.wxEVT_CHAR_HOOK)
            event.SetKeyCode(key)
            event.SetControlDown(control)
            event.SetEventObject(text)
            dialog._on_key(event)
            return not event.GetSkipped()
        assert not press() and ended == []  # Enter: a new line, in the box
        assert press(control=True) and ended == [wx.ID_OK]
        assert dialog.answers == [{"questionId": "name", "freeText": "Synthetic name"}]
        ended.clear()
        assert press(control=True, key=wx.WXK_NUMPAD_ENTER) and ended == [wx.ID_OK]
    finally:
        dialog.Destroy()


def test_ctrl_enter_does_nothing_in_a_muse_code_permission_request(app, monkeypatch):
    """A request isn't answered by a key that sends: Allow once and Reject
    are chosen by their buttons."""
    from thechatplace.ui.dialogs import MuseApprovalDialog
    monkeypatch.setattr(wx, "CallAfter", lambda *args: None)
    dialog = MuseApprovalDialog(None, "Synthetic", "Run a synthetic command", "Details", "approval",
                                choices=({"choiceId": "allow", "label": "Allow once"},))
    try:
        ended = []
        monkeypatch.setattr(dialog, "EndModal", lambda result: ended.append(result))
        event = wx.KeyEvent(wx.wxEVT_CHAR_HOOK)
        event.SetKeyCode(wx.WXK_RETURN)
        event.SetControlDown(True)
        dialog._on_key(event)
        assert ended == []
    finally:
        dialog.Destroy()


def test_muse_question_opens_and_says_a_typed_answer_is_too_long(app, monkeypatch):
    """The typed answer box is multi-line, which has no length limit on GTK:
    setting one asserted, so the question never opened on Linux (Orca, #701).
    Muse refuses an answer over 500 characters, so Send Answers says so."""
    from thechatplace.ui.dialogs import MUSE_ANSWER_MAX, MuseApprovalDialog
    monkeypatch.setattr(wx, "CallAfter", lambda *args: None)
    notices = []
    monkeypatch.setattr(wx, "MessageBox", lambda *args: notices.append(args) or wx.OK)
    dialog = MuseApprovalDialog(None, "Synthetic", "Name this fixture", "", "question",
        questions=({"id": "name", "question": "Which name?", "selection": {"mode": "single"},
                    "options": []},))
    try:
        ended = []
        monkeypatch.setattr(dialog, "EndModal", lambda result: ended.append(result))
        text = dialog.answer_controls[0][1]
        text.SetValue("x" * (MUSE_ANSWER_MAX + 1))
        dialog._send_answers(None)
        assert f"at most {MUSE_ANSWER_MAX} characters" in notices[-1][0]
        assert dialog.answers is None and ended == []
        text.SetValue("x" * MUSE_ANSWER_MAX)
        dialog._send_answers(None)
        assert dialog.answers == [{"questionId": "name", "freeText": "x" * MUSE_ANSWER_MAX}]
    finally:
        dialog.Destroy()


def _stepped_monitor(frame):
    """The frame's one Muse monitor, run step by step on a made-up clock: no
    thread, no waiting. Returns (step, waits): ``step()`` runs every check due
    until none is left, and ``waits`` has each gap the monitor asked for."""
    from thechatplace.muse_monitor import MuseMonitor
    clock, waits = [0.0], []
    monitor = frame._muse_monitor_thread = MuseMonitor(
        frame._check_muse_owned,
        lambda record, update, token: wx.CallAfter(frame._apply_muse_owned_update,
                                                   record, update, token),
        clock=lambda: clock[0], start=False)

    def step():
        while True:
            monitor.run_due()
            due = monitor.next_due()
            if due is None:
                return
            waits.append(due - clock[0])
            clock[0] = due
    return step, waits


def test_muse_monitor_survives_selection_changes_and_quiet_polls(frame, monkeypatch):
    from thechatplace.own_store import OwnSession
    record = OwnSession("synthetic-muse", "Synthetic Muse", "C:\\work", provider="muse")
    frame.store.add(record)
    callbacks, reads, submitted = [], [], []
    for pool in (frame._pool, frame._muse_pool, frame._muse_stop_pool):
        monkeypatch.setattr(pool, "submit", lambda fn: submitted.append(fn))
    monkeypatch.setattr(wx, "CallAfter", lambda fn, *args: callbacks.append((fn, args)))
    step, _waits = _stepped_monitor(frame)
    def poll(action, current):
        assert action == "poll" and current is record
        reads.append(True)
        frame._open_generation += 1
        return {"state": "idle" if len(reads) == 5 else "running", "pending": ()}
    monkeypatch.setattr(frame.sessions, "owned_action", poll)
    frame._poll_muse_owned(record)
    frame._poll_muse_owned(record)  # one watch per native chat
    step()
    assert not submitted  # never one of the window's workers (#701)
    assert len(reads) == 5  # no settlement after three quiet polls
    assert frame._muse_runtime == {}  # the monitor never updates UI state
    for callback, args in callbacks:
        callback(*args)
    assert frame._muse_runtime[record.cli_session_id]["state"] == "idle"
    assert record.cli_session_id not in frame._muse_monitors


def test_muse_unknown_state_is_put_right_by_a_later_check_and_stale_tokens_are_ignored(frame, monkeypatch):
    """Unknown isn't the end of a turn: the monitor keeps asking, and its
    next answer counts (#701). An update for a watch that's been replaced
    is still ignored."""
    import threading
    from thechatplace.own_store import OwnSession
    record = OwnSession("synthetic-muse", "Synthetic Muse", "C:\\work", provider="muse")
    frame.store.add(record)
    token = threading.Event()
    frame._muse_monitors[record.cli_session_id] = token
    update = {"state": "unknown", "notice": "Muse Code's state is unknown."}
    frame._apply_muse_owned_update(record, update, token)
    assert frame._muse_runtime[record.cli_session_id] == update
    assert frame._muse_monitors.get(record.cli_session_id) is token  # still watched
    frame._apply_muse_owned_update(record, {"state": "idle"}, token)
    assert frame._muse_runtime[record.cli_session_id] == {"state": "idle"}
    frame._apply_muse_owned_update(record, {"state": "running"}, threading.Event())
    assert frame._muse_runtime[record.cli_session_id] == {"state": "idle"}


@pytest.mark.parametrize("terminal,said", [
    ("completed", "Synthetic Muse: Muse Code finished."),
    ("cancelled", "Synthetic Muse: Muse Code stopped."),
    ("failed", "Synthetic Muse: Muse Code's turn failed. Its messages so far are in the chat."),
    ("failed:modelError", "Synthetic Muse: Muse Code's turn failed: it couldn't use this chat's "
     "model, which your account may not have access to. Choose another with Chat, Chat "
     "Settings, Change Model."),
])
def test_muse_turn_end_says_how_it_ended(frame, monkeypatch, terminal, said):
    import threading
    from thechatplace.own_store import OwnSession
    record = OwnSession("synthetic-muse", "Synthetic Muse", r"C:\work", provider="muse")
    frame.store.add(record)
    token = threading.Event()
    frame._muse_monitors[record.cli_session_id] = token
    spoken = []
    monkeypatch.setattr(frame, "_say", lambda text, **kwargs: spoken.append(text))
    frame._apply_muse_owned_update(record, {"state": "running", "pending": (),
                                            "turn_id": "turn-1"}, token)
    if terminal == "cancelled":
        frame._muse_note_stop(record.to_info())  # your Stop, as you press it
    frame._apply_muse_owned_update(record, {"state": "cancelling", "pending": ()}, token)
    terminal, _, failure = terminal.partition(":")
    frame._apply_muse_owned_update(record, {"state": "idle", "pending": (), "terminal": terminal,
                                            "failure": failure}, token)
    assert spoken == [said]


def test_muse_monitor_keeps_watching_background_work_until_the_reply(frame, monkeypatch):
    """Muse 1.4.24 ends the turn that starts a workflow, its sub-agents ask
    permission afterwards, and Muse replies in a turn of its own. The monitor
    keeps going through all of that, and says "finished" only after the reply."""
    from thechatplace.own_store import OwnSession
    record = OwnSession("synthetic-muse", "Synthetic Muse", r"C:\work", provider="muse")
    frame.store.add(record)
    callbacks, spoken = [], []
    monkeypatch.setattr(wx, "CallAfter", lambda fn, *args: callbacks.append((fn, args)))
    monkeypatch.setattr(frame, "_say", lambda text, **kwargs: spoken.append(text))
    step, waits = _stepped_monitor(frame)
    updates = iter([
        {"state": "running", "pending": ()},
        {"state": "idle", "pending": (), "background": True, "terminal": "completed"},
        {"state": "waiting", "pending": (), "background": True},
        {"state": "idle", "pending": (), "background": True, "terminal": "completed"},
        {"state": "running", "pending": (), "background": False},
        {"state": "idle", "pending": (), "background": False, "terminal": "completed"},
    ])
    monkeypatch.setattr(frame.sessions, "owned_action", lambda action, current: next(updates))
    frame._poll_muse_owned(record)
    step()
    assert next(updates, None) is None  # every update was polled, then it stopped
    assert waits == [2.5, 5, 5, 5, 2.5]  # less often while only background work runs
    for callback, args in callbacks:
        callback(*args)
    assert spoken == [
        "Synthetic Muse: Muse Code is working in the background. You'll hear its reply when the work is done.",
        "Synthetic Muse: Muse Code finished."]
    assert record.cli_session_id not in frame._muse_monitors


@pytest.mark.parametrize("update,said", [
    ({"state": "idle", "background": True}, "Muse Code is working in the background."),
    ({"state": "waiting", "background": True}, "Muse Code is waiting for you."),
    ({"state": "idle"}, "Ready."),
])
def test_muse_turn_status_says_background_work(frame, update, said):
    from thechatplace.own_store import OwnSession
    record = OwnSession("synthetic-muse", "Synthetic Muse", r"C:\work", provider="muse")
    frame._muse_runtime[record.cli_session_id] = update
    assert frame._muse_state_text(record.to_info()).startswith(said)


@pytest.mark.parametrize("model_fails", [False, True])
def test_new_muse_chat_starts_on_your_profile_model_and_effort_before_sending(
        frame, monkeypatch, model_fails):
    """New Session's Muse choices: the profile at session/start, then the
    model and effort through Change Model's and Change Effort's checked calls,
    all before the first message. One not taken is said, and the chat kept."""
    from thechatplace.own_store import OwnSession
    from thechatplace.providers.muse_connection import MuseHistoryError
    record = OwnSession("synthetic-new-muse", "Synthetic new", "C:\\work", provider="muse",
                        started=True)
    calls, said = [], []
    monkeypatch.setattr(frame, "_codex_work", lambda action, done, **_on: done(action(), False))
    def create(provider, folder, title, **options):
        calls.append(("create", provider, options))
        return record
    def owned(action, current, *args):
        assert current is record
        calls.append((action, *args))
        if action == "set_model" and model_fails:
            raise MuseHistoryError("Muse Code doesn't offer that model for this chat now. "
                                   "Choose Change Model again.")
        return ("Synthetic B", "") if action == "set_model" else "high"
    monkeypatch.setattr(frame.sessions, "create_owned", create)
    monkeypatch.setattr(frame.sessions, "owned_action", owned)
    monkeypatch.setattr(frame, "open_session", lambda info: None)
    monkeypatch.setattr(frame, "_send_codex_owned",
                        lambda current, text: calls.append(("send", text)))
    monkeypatch.setattr(frame, "_feedback", said.append)
    frame._create_muse_owned("C:\\work", "Synthetic new", "First message",
                             model="synthetic-b", effort="high", profile=":read-only")
    assert calls == [("create", "muse", {"profile": ":read-only"}),
                     ("set_model", "synthetic-b"), ("set_effort", "high"),
                     ("send", "First message")]
    if model_fails:
        assert said[0] == ("Synthetic new started on Muse Code's default model, not the one "
                           "you chose. Muse Code doesn't offer that model for this chat now. "
                           "Choose Change Model again.")
    else:
        assert not any("started on" in text for text in said)
    assert frame.store.get(record.cli_session_id, provider="muse") is not None


def test_new_muse_chat_with_muse_defaults_sets_nothing_after_start(frame, monkeypatch):
    from thechatplace.own_store import OwnSession
    record = OwnSession("synthetic-plain-muse", "Plain", "C:\\work", provider="muse", started=True)
    calls = []
    monkeypatch.setattr(frame, "_codex_work", lambda action, done, **_on: done(action(), False))
    monkeypatch.setattr(frame.sessions, "create_owned",
                        lambda provider, folder, title, **options: calls.append(options) or record)
    monkeypatch.setattr(frame.sessions, "owned_action",
                        lambda *args: pytest.fail("Muse's own model and effort need no call"))
    monkeypatch.setattr(frame, "open_session", lambda info: None)
    frame._create_muse_owned("C:\\work", "Plain", "")
    assert calls == [{}]


def test_new_muse_chat_on_a_blocked_build_keeps_the_message_and_says_why(frame, monkeypatch):
    """The review's third point (#701): no chat is saved, the first message is
    kept and said where, and the block is said in its own words."""
    from thechatplace.codex_diagnostics import safe_reason
    from thechatplace.providers.muse_connection import MuseBlockedBuild
    refusal = MuseBlockedBuild("1.5.9", "it loses chats.")

    def work(action, done, **_on):
        try:
            done(action(), False)
        except Exception as exc:  # as _codex_work passes a refusal on
            done(safe_reason(exc), True)

    def create(provider, folder, title, **options):
        raise refusal
    monkeypatch.setattr(frame, "_codex_work", work)
    monkeypatch.setattr(frame.sessions, "create_owned", create)
    monkeypatch.setattr(frame, "open_session", lambda info: pytest.fail("no chat to open"))
    said = []
    monkeypatch.setattr(frame, "_feedback", said.append)
    before = [s.cli_session_id for s in frame.store.all(provider="muse")]
    frame._create_muse_owned("C:\\work", "Synthetic blocked", "First message")
    assert said[-1].startswith("No Muse Code chat was started. Your first message is ")
    assert said[-1].endswith(str(refusal))
    assert [s.cli_session_id for s in frame.store.all(provider="muse")] == before


def _muse_member(frame, monkeypatch):
    """A Muse Code chat started here, with the agent conversation's hooks
    recorded (#701)."""
    from thechatplace.own_store import OwnSession
    record = OwnSession("synthetic-member", "Synthetic member", r"C:\work", provider="muse",
                        started=True)
    frame.store.add(record)
    calls = []
    monkeypatch.setattr(frame, "_agent_quiet", lambda provider, native: True)
    monkeypatch.setattr(frame, "_agent_owe_reply_sound",
                        lambda provider, native: calls.append(("owe", provider, native)) or True)
    monkeypatch.setattr(frame, "_agent_pay_reply_sound",
                        lambda provider, native: calls.append(("pay", provider, native)))
    monkeypatch.setattr(frame, "_agent_turn_ended",
                        lambda provider, native, reply, failed, **k: calls.append(
                            ("ended", provider, native, reply, failed, k.get("detail", ""))))
    monkeypatch.setattr(frame, "_agent_answered",
                        lambda provider, native, reply, **k: calls.append(("answered", reply)))
    monkeypatch.setattr(frame, "_agent_member_asked",
                        lambda provider, native: calls.append(("asked", native)))
    token = object()
    frame._muse_monitors[record.cli_session_id] = token
    return record, calls, token


def test_a_muse_member_hands_its_reply_to_the_conversation_quietly(frame, env, monkeypatch):
    record, calls, token = _muse_member(frame, monkeypatch)
    said = list(env["spoken"])
    frame._apply_muse_owned_update(record, {"state": "running", "pending": ()}, token)
    frame._muse_monitors[record.cli_session_id] = token
    frame._apply_muse_owned_update(record, {"state": "idle", "pending": (), "terminal": "completed",
                                            "reply": "Looks right.\nDONE"}, token)
    assert calls == [("owe", "muse", "synthetic-member"), (
        "ended", "muse", "synthetic-member", "Looks right.\nDONE", False, ""),
        ("pay", "muse", "synthetic-member")]
    # The conversation says it, by its own name: the member chat doesn't.
    assert not any("Muse Code finished" in text for text in env["spoken"][len(said):])


def test_a_stopped_muse_member_is_said_as_stopped_to_the_conversation(frame, monkeypatch):
    record, calls, token = _muse_member(frame, monkeypatch)
    frame._apply_muse_owned_update(record, {"state": "running", "pending": (),
                                            "turn_id": "turn-1"}, token)
    frame._muse_monitors[record.cli_session_id] = token
    frame._muse_note_stop(record.to_info())  # the conversation's Stop
    frame._apply_muse_owned_update(record, {"state": "idle", "pending": (), "terminal": "cancelled",
                                            "reply": ""}, token)
    assert ("ended", "muse", "synthetic-member", "", True, "It was stopped.") in calls
    assert not any(call[0] == "owe" for call in calls)


def test_a_muse_member_that_works_on_in_the_background_answers_now(frame, monkeypatch):
    """Its reply goes through the conversation when the work begins (#161);
    the turn's real end comes when the work is done."""
    record, calls, token = _muse_member(frame, monkeypatch)
    frame._apply_muse_owned_update(record, {"state": "running", "pending": ()}, token)
    frame._apply_muse_owned_update(record, {"state": "idle", "pending": (), "background": True,
                                            "terminal": "completed",
                                            "reply": "Started a review."}, token)
    assert calls == [("answered", "Started a review.")]
    frame._apply_muse_owned_update(record, {"state": "idle", "pending": (), "background": False,
                                            "terminal": "completed",
                                            "reply": "Started a review.\n\nNo bugs."}, token)
    assert calls[-2][:4] == ("ended", "muse", "synthetic-member", "Started a review.\n\nNo bugs.")


def test_a_muse_members_request_and_answer_reach_the_conversation(frame, env, monkeypatch):
    from types import SimpleNamespace
    record, calls, token = _muse_member(frame, monkeypatch)
    monkeypatch.setattr(frame, "_announce_muse_approval", lambda *a: None)
    approval = SimpleNamespace(native_id=record.cli_session_id, request_id="permission-1",
                               kind="approval", summary="Run a synthetic command", details="",
                               choices=(), questions=())
    frame._apply_muse_owned_update(record, {"state": "waiting", "pending": (approval,)}, token)
    assert ("asked", record.cli_session_id) in calls
    answered = []
    monkeypatch.setattr(frame, "_agent_member_answered",
                        lambda provider, native, allowed: answered.append((provider, allowed)))

    class Dialog:
        def __init__(self, *a, **k):
            self.decision, self.answers = "deny", None

        def ShowModal(self):
            return wx.ID_OK

        def Destroy(self):
            pass
    from thechatplace.ui import dialogs
    monkeypatch.setattr(dialogs, "MuseApprovalDialog", Dialog)
    monkeypatch.setattr(frame, "_codex_work", lambda action, done, **_on: done({}, False))
    monkeypatch.setattr(frame, "_poll_muse_owned", lambda record, started=False: None)
    frame._answer_muse_owned(record.to_info(), approval)
    assert answered == [("muse", False)]  # a refusal pauses the relay



def _terminal_muse(tmp_path):
    """A chat started in Muse Code's terminal, in a folder that's there."""
    from thechatplace.providers.muse import session_from_muse
    return session_from_muse({"sessionId": "019a84c2-a1f0-7e3b-9c1e-0000000000cc",
                              "name": "Synthetic terminal chat", "workspaceRoot": str(tmp_path)})


def test_continue_here_copies_a_muse_code_chat_with_the_choices_made(frame, monkeypatch, tmp_path):
    """#701: the dialog is Muse Code's, and the copy is made from the original
    with its model, effort and profile, as a new chat would be."""
    from thechatplace.ui import main_frame
    info = _terminal_muse(tmp_path)
    monkeypatch.setattr(frame, "_require_capability", lambda *a: True)
    opened, made = [], []

    class Dialog:
        def __init__(self, parent, folder, **kwargs):
            opened.append((folder, kwargs))

        def ShowModal(self):
            return wx.ID_OK

        def values(self):
            return folder, "Synthetic chat (continued)", "default", "Carry on.", "synthetic-b"

        def effort(self):
            return "high"

        def muse_profile(self):
            return ":read-only"

        def Destroy(self):
            pass
    folder = str(tmp_path)
    monkeypatch.setattr(main_frame, "NewSessionDialog", Dialog)
    monkeypatch.setattr(frame, "_create_muse_owned",
                        lambda *a, **k: made.append((a, k)))
    frame.on_continue_here(source=info)
    assert opened[0][0] == folder
    assert opened[0][1]["continue_from"] == "Synthetic terminal chat"
    assert opened[0][1]["providers"] == ("muse",) and opened[0][1]["provider"] == "muse"
    assert made == [((folder, "Synthetic chat (continued)", "Carry on."),
                     {"model": "synthetic-b", "effort": "high", "profile": ":read-only",
                      "source": info})]


def test_continue_here_refuses_a_muse_code_chat_whose_folder_is_gone(frame, monkeypatch, tmp_path):
    from thechatplace.providers.muse import session_from_muse
    info = session_from_muse({"sessionId": "019a84c2-a1f0-7e3b-9c1e-0000000000cd",
                              "name": "Gone", "workspaceRoot": str(tmp_path / "gone")})
    monkeypatch.setattr(frame, "_require_capability", lambda *a: True)
    shown = []
    monkeypatch.setattr(wx, "MessageBox", lambda text, *a, **k: shown.append(text) or wx.OK)
    monkeypatch.setattr(frame, "_create_muse_owned", lambda *a, **k: pytest.fail("nothing made"))
    frame.on_continue_here(source=info)
    assert shown and "doesn't exist any more" in shown[0]


def test_a_continued_muse_code_chat_is_forked_then_set_and_sent(frame, monkeypatch, tmp_path):
    from thechatplace.own_store import OwnSession
    from thechatplace.providers.muse_connection import MuseHistoryError
    info = _terminal_muse(tmp_path)
    copy = OwnSession("019a84c2-a1f0-7e3b-9c1e-0000000000ce", "Copy", str(tmp_path),
                      provider="muse", started=True)
    calls, said = [], []
    monkeypatch.setattr(frame, "_codex_work", lambda action, done, **_on: done(action(), False))
    monkeypatch.setattr(frame.sessions, "fork_owned",
                        lambda source, title, **options: calls.append(("fork", source, options)) or copy)
    monkeypatch.setattr(frame.sessions, "create_owned",
                        lambda *a, **k: pytest.fail("a copy, not a new chat"))

    def owned(action, record, *args):
        calls.append((action, *args))
        if action == "set_model":
            raise MuseHistoryError("Muse Code doesn't offer that model for this chat now. "
                                   "Choose Change Model again.")
        return "high"
    monkeypatch.setattr(frame.sessions, "owned_action", owned)
    monkeypatch.setattr(frame, "open_session", lambda info: None)
    monkeypatch.setattr(frame, "_send_codex_owned", lambda record, text: calls.append(("send", text)))
    monkeypatch.setattr(frame, "_feedback", said.append)
    frame._create_muse_owned(str(tmp_path), "Copy", "Carry on.", model="synthetic-b",
                             effort="high", profile=":read-only", source=info)
    assert calls == [("fork", info, {"profile": ":read-only"}), ("set_model", "synthetic-b"),
                     ("set_effort", "high"), ("send", "Carry on.")]
    assert said[0].startswith("Copy started on the original chat's model, not the one you chose.")


def test_continue_here_dialog_for_muse_code_keeps_the_originals_model_and_effort(frame, tmp_path):
    from thechatplace.ui.dialogs import MUSE_CONTINUE_NOTE, NewSessionDialog
    choices = {"models": (("synthetic-a", "Synthetic A", ("low", "high"), "high"),),
               "profiles": ((":read-only", "Read only"), (":ask-me", "Ask me"),
                            (":auto-review", "Auto-review"), (":unrestricted", "Unrestricted"))}
    dialog = NewSessionDialog(frame, str(tmp_path), continue_from="Synthetic terminal chat",
                              providers=("muse",), provider="muse",
                              load_muse_choices=lambda done: done(choices, False))
    try:
        wx.GetApp().ProcessPendingEvents()
        assert [dialog.model.GetString(i) for i in range(dialog.model.GetCount())] == [
            "Same as the original chat", "Synthetic A"]
        assert dialog.effort_choice.GetString(0) == "Same as the original chat"
        assert dialog.mode.GetStringSelection() == "Ask me"
        assert dialog.values()[4] == "" and dialog.effort() == ""  # nothing to change
        assert MUSE_CONTINUE_NOTE in dialog.note.GetValue()
        assert "tool calls included" in MUSE_CONTINUE_NOTE
    finally:
        dialog.Destroy()



def test_a_muse_code_chats_sub_agents_are_read_with_its_own_tracker(frame, monkeypatch):
    """Tools, Subagents and Lists' Subagents tab (#701): a Muse Code chat's
    sub-agents are read on Muse Code's workers, through the chat's own connection."""
    from types import SimpleNamespace
    from thechatplace.providers.muse import session_from_muse
    from thechatplace.providers.muse_subagents import MuseSubagentTracker
    from thechatplace.transcript import Transcript
    info = session_from_muse({"sessionId": "019a84c2-a1f0-7e3b-9c1e-0000000000b0",
                              "name": "Synthetic workflow chat"})
    frame._open = info
    frame._subagent_tracker = None
    reader = SimpleNamespace(connection=object(), native_id=info.cli_session_id,
                             transcript=Transcript())
    queued = []
    monkeypatch.setattr(frame._muse_pool, "submit", queued.append)
    frame._refresh_subagents(frame._open_generation, reader)
    assert isinstance(frame._subagent_tracker, MuseSubagentTracker)
    assert frame._subagent_tracker.parent_reader is reader and len(queued) == 1
    frame._subagents_busy = False



def _compact_world(frame, monkeypatch, answer, state="completed"):
    """A Muse Code chat started here, with /compact's calls recorded (#701)."""
    from thechatplace.own_store import OwnSession
    record = OwnSession("synthetic-compact", "Synthetic compact", r"C:\work", provider="muse",
                        started=True)
    frame.store.add(record)
    calls, said, sounds = [], [], []
    monkeypatch.setattr(wx, "MessageBox", lambda text, *a, **k: (
        calls.append(("asked", text)), wx.YES if answer else wx.NO)[1])
    monkeypatch.setattr(frame, "_codex_work", lambda action, done, **_on: done(action(), False))
    monkeypatch.setattr(frame._pool, "submit", lambda fn: fn())
    monkeypatch.setattr(wx, "CallAfter", lambda fn, *args: fn(*args))
    monkeypatch.setattr(frame, "_say", lambda text, **k: said.append(text))
    monkeypatch.setattr(frame, "_sound", lambda event, key=None, **k: sounds.append(event))
    monkeypatch.setattr(frame, "_refresh_chat", lambda *a, **k: None)

    def owned(action, current, *args):
        calls.append((action, *args))
        return ("old",) if action == "compact" else state
    monkeypatch.setattr(frame.sessions, "owned_action", owned)
    # The monitor follows the compaction: checked when the test says so.
    from thechatplace.muse_monitor import MuseMonitor
    monitor = MuseMonitor(frame._check_muse_owned, lambda *a: None, start=False)
    monkeypatch.setattr(frame, "_muse_monitor_thread", monitor, raising=False)
    return record, calls, said, sounds


def test_compact_in_a_muse_chat_is_done_and_its_end_said(frame, env, monkeypatch):
    """Not asked first, as Codex's /compact isn't: the tool calls from before
    are read from Muse Code's log afterwards (#701)."""
    from thechatplace import sound_events
    record, calls, said, sounds = _compact_world(frame, monkeypatch, answer=True)
    frame.reply_text.SetValue("")
    assert frame._handle_muse_command(record.to_info(), "/compact\nAnd then carry on.")
    assert frame.reply_text.GetValue() == "And then carry on."  # the rest stays in the box
    assert frame.reply_text.GetInsertionPoint() == frame.reply_text.GetLastPosition()  # at the end, to type on
    frame._muse_monitor().run_due()
    assert [c[0] for c in calls] == ["compact", "compaction_state"]  # no question
    assert calls[1][1] == ("old",)  # it follows the new compaction, not an earlier one
    assert env["feedback"][-1] == "Asking Muse Code to compact this chat."
    assert said[-1] == "Synthetic compact: context compacted."
    assert sound_events.COMPACTED in sounds


def test_a_failed_compaction_is_said(frame, env, monkeypatch):
    record, _calls, said, _sounds = _compact_world(frame, monkeypatch, answer=True, state="failed")
    frame._handle_muse_command(record.to_info(), "/compact")
    frame._muse_monitor().run_due()
    assert said[-1] == "Synthetic compact: Muse Code couldn't compact its context."


def test_other_messages_go_to_muse_as_they_are(frame, monkeypatch):
    record, calls, _said, _sounds = _compact_world(frame, monkeypatch, answer=True)
    assert not frame._handle_muse_command(record.to_info(), "/compactify this")
    assert not frame._handle_muse_command(record.to_info(), "Please /compact later")
    assert calls == []



@pytest.mark.parametrize("found, enabled, shown", [
    (False, False, False), (True, False, True), (False, True, True)])
def test_the_muse_code_preview_setting_shows_once_muse_code_is_found(
        frame, monkeypatch, found, enabled, shown):
    """In Settings once Muse Code is installed, or while it's on so it can be
    turned off; elsewhere Settings keeps its height (#701)."""
    from thechatplace import platform_paths, speech
    from thechatplace.ui.dialogs import SettingsDialog
    monkeypatch.setattr(platform_paths, "find_muse",
                        lambda *a, **k: platform_paths.MuseLookup("muse.exe" if found else None))
    settings = speech.SpeechSettings(muse_enabled=enabled)
    dialog = SettingsDialog(frame, settings, speech.default_options())
    try:
        assert (dialog.muse_enabled is not None) == shown
        assert dialog.get_settings().muse_enabled == enabled
        if shown:
            assert "preview" in dialog.muse_enabled.GetLabel()
            dialog.muse_enabled.SetValue(not enabled)
            assert dialog.get_settings().muse_enabled == (not enabled)
    finally:
        dialog.Destroy()


def test_turning_the_preview_on_says_to_restart(frame, monkeypatch):
    """It counts from the next start, as Copilot's does (#701)."""
    from thechatplace import speech
    from thechatplace.ui import dialogs

    class Chosen:
        def __init__(self, *args, **kwargs):
            pass

        def ShowModal(self):
            return wx.ID_OK

        def get_settings(self):
            return speech.SpeechSettings(muse_enabled=True)

        def Destroy(self):
            pass
    monkeypatch.setattr(dialogs, "SettingsDialog", Chosen)
    from thechatplace.ui import main_frame
    monkeypatch.setattr(main_frame, "SettingsDialog", Chosen)
    said = []
    monkeypatch.setattr(frame, "_feedback", lambda text, *a, **k: said.append(text))
    frame.speech = speech.SpeechSettings(muse_enabled=False)
    frame.on_settings()
    assert any("Restart The Chat Place to change which chats are listed" in text for text in said)


@pytest.mark.parametrize("enabled", [False, True])
def test_the_sign_in_check_says_how_to_turn_the_preview_on(frame, monkeypatch, enabled):
    """Signed in, with the preview off: the next step is Settings (#701)."""
    from thechatplace import muse_signin, speech
    shown = []
    monkeypatch.setattr(wx, "MessageBox", lambda *args: shown.append(args) or wx.OK)
    monkeypatch.setattr(frame, "_restore_muse_focus", lambda: None)
    frame.speech = speech.SpeechSettings(muse_enabled=enabled)
    frame._on_muse_sign_in_result(muse_signin.SignIn(
        True, signed_in=True, account_state="accountLogin", credential_required=True))
    assert ("Include Muse Code chats" in shown[0][0]) is (not enabled)


@pytest.fixture
def muse_at_work(frame, monkeypatch):
    """A Muse Code chat of the app's own, open, with a turn running."""
    import threading
    from thechatplace.own_store import OwnSession
    record = OwnSession("synthetic-muse", "Synthetic Muse", "C:\\work", provider="muse", started=True)
    frame.store.add(record)
    frame._open = record.to_info()
    frame._chat_messages = []
    monkeypatch.setattr(frame, "_can_edit", lambda info: True)
    monkeypatch.setattr(frame, "_can_steer", lambda info: True)
    monkeypatch.setattr(frame, "_still_preparing", lambda info: False)
    monkeypatch.setattr(frame, "_refresh_chat", lambda *args, **kwargs: None)
    token = threading.Event()
    frame._muse_monitors[record.cli_session_id] = token
    monkeypatch.setattr(frame, "_poll_muse_owned", lambda record, started=False: None)
    frame._apply_muse_owned_update(record, {"state": "running", "turn_id": "turn-1", "pending": ()},
                                   token)
    return record, token


def test_send_during_a_muse_turn_queues_and_goes_when_the_turn_ends(frame, env, monkeypatch, muse_at_work):
    """Kelly's try of 0.7.0 bld02: it was refused, where every other chat queues."""
    record, token = muse_at_work
    sent = []
    monkeypatch.setattr(frame.sessions, "owned_action",
                        lambda action, own, *args: sent.append((action, *args)))
    monkeypatch.setattr(frame, "_codex_work", lambda action, done, **kwargs: done(action(), False))
    frame.reply_text.SetValue("Run the unit tests next.")
    frame.on_send()
    assert sent == [] and frame.reply_text.GetValue() == ""
    assert env["feedback"][-1].startswith("Queued")
    assert [row.text for row in frame._queued_rows()] == ["Run the unit tests next."]
    frame.on_turn_status()
    assert env["feedback"][-1] == "Synthetic Muse: Muse Code is working. 1 message queued."
    frame._apply_muse_owned_update(record, {"state": "idle", "terminal": "completed",
                                            "pending": ()}, token)
    assert [(action, str(text)) for action, text in sent] == [("send", "Run the unit tests next.")]
    assert frame._queued_rows() == []


def test_a_queued_muse_messages_menu_acts_on_the_one_youre_on(frame, env, muse_at_work):
    record, _token = muse_at_work
    key = record.to_info().key
    for text in ("one", "two"):
        frame._muse_put(key, frame._muse_item(text, text, ()))
    frame.chat_list.SetSelection(len(frame._visible_messages()) - 1)
    assert frame._selected_queued() == 1
    menu = frame._message_menu()
    try:
        items = {item.GetItemLabelText(): item for item in menu.GetMenuItems()
                 if not item.IsSeparator()}
        assert {"Send Now", "Steer", "Edit Queued Message", "Remove Queued Message"} <= items.keys()
        # The first went meanwhile, so another is on this row.
        frame._muse_queued[key].pop(0)
        menu.ProcessEvent(wx.CommandEvent(wx.wxEVT_MENU, items["Remove Queued Message"].GetId()))
        assert "queued messages changed" in env["feedback"][-1]
    finally:
        menu.Destroy()
    frame._rebuild_chat_list()
    frame.chat_list.SetSelection(len(frame._visible_messages()) - 1)
    frame.edit_queued()
    assert frame.reply_text.GetValue() == "two" and key not in frame._muse_queued
