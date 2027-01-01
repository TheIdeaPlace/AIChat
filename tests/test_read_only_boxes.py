"""Read-only boxes and a dialog's default button, as in Windows' own dialogs
(bld12's acceptance test): Enter in a read-only box presses the default button,
the default button stays the default as focus moves, and a read-only box
reports the role, state and value of one, with its label as its name."""
import ctypes
import sys

import pytest

wx = pytest.importorskip("wx")

from thechatplace import platform_paths  # noqa: E402
from thechatplace.ui import default_button  # noqa: E402
from thechatplace.ui.a11y import is_read_only_box, set_accessible_name  # noqa: E402

import fake_env  # noqa: E402
from fake_env import FakeRunner, now_ms, pump  # noqa: E402
from markers import msaa, windows_dialogs  # noqa: E402


@pytest.fixture
def env(tmp_path, monkeypatch, app):
    return fake_env.install(tmp_path, monkeypatch.setattr)


@pytest.fixture
def frame(env, monkeypatch):
    from thechatplace.own_store import OwnSession, OwnSessionStore
    from thechatplace.ui import main_frame
    from thechatplace.ui.main_frame import MainFrame
    FakeRunner.instances = []
    monkeypatch.setattr(main_frame, "TurnRunner", FakeRunner)
    monkeypatch.setattr(platform_paths, "find_claude",
                        lambda: platform_paths.ClaudeLookup("claude.exe"))
    folder = env["tmp"] / "Scratch"
    folder.mkdir()
    store = OwnSessionStore(env["tmp"] / "own.json")
    store.add(OwnSession("own-1", "Boxes probe", str(folder), last_activity_ms=now_ms()))
    window = MainFrame(store=store, check_updates_at_start=False)
    assert pump(lambda: window.session_list.GetCount() == 1)
    yield window
    fake_env.close_frame(window)


class _Plan:
    def plan(self):
        return "## Plan\n1. Open README.md.\n2. Add one line & test it."


def _plan_dialog(frame):
    from thechatplace.ui.dialogs import PlanDialog
    return PlanDialog(frame, "Probe", _Plan(), [("acceptEdits", "Accept edits")], "acceptEdits")


def _key_down(window, code=wx.WXK_RETURN, shift=False, control=False):
    """A key pressed in ``window``, as wx gives it the box after the dialog's
    own key hook passes it on. True if something took it."""
    event = wx.KeyEvent(wx.wxEVT_KEY_DOWN)
    event.SetKeyCode(code)
    event.SetShiftDown(shift)
    event.SetControlDown(control)
    event.SetEventObject(window)
    window.GetEventHandler().ProcessEvent(event)
    return not event.GetSkipped()


def _closes(dialog, monkeypatch):
    closed = []
    monkeypatch.setattr(dialog, "EndModal", lambda code: closed.append(code))
    return closed


# -- Enter in a read-only box ------------------------------------------------------------------

def test_enter_in_the_plan_box_presses_keep_planning(frame, monkeypatch):
    """Enter in the Plan box, where the plan dialog opens, did nothing: wx told
    Windows the read-only box wanted Enter for itself."""
    from thechatplace.ui.dialogs import PLAN_KEEP
    dialog = _plan_dialog(frame)
    try:
        closed = _closes(dialog, monkeypatch)
        assert dialog.GetDefaultItem() is dialog.keep_button
        # Shift or Ctrl with it doesn't, as in Windows' own read-only box.
        assert not _key_down(dialog.plan_text, shift=True)
        assert not _key_down(dialog.plan_text, control=True)
        assert closed == []
        assert _key_down(dialog.plan_text)
        assert closed == [wx.ID_OK] and dialog.result == PLAN_KEEP and not dialog.approved
        assert _key_down(dialog.plan_text, code=wx.WXK_NUMPAD_ENTER) and len(closed) == 2
        # Other keys are the box's own: Down still reads the next line.
        assert not _key_down(dialog.plan_text, code=wx.WXK_DOWN) and len(closed) == 2
    finally:
        dialog.Destroy()


def test_enter_in_the_request_box_presses_deny(frame, monkeypatch):
    from thechatplace.claude_cli import PermissionRequest
    from thechatplace.ui.dialogs import DENY, PermissionDialog
    dialog = PermissionDialog(frame, "Probe", PermissionRequest(
        "r1", "Bash", {"command": "git push"}, suggestions=[]))
    try:
        closed = _closes(dialog, monkeypatch)
        assert _key_down(dialog.request_text)
        assert closed == [wx.ID_OK] and dialog.choice == DENY
    finally:
        dialog.Destroy()


def test_enter_in_the_price_warning_presses_cancel_never_send(frame, monkeypatch):
    """The price warning had an Enter of its own that ended on Cancel; the
    shared one presses Cancel, its default, the same way."""
    from thechatplace.ui.dialogs import UnpricedApiDialog
    dialog = UnpricedApiDialog(frame, "gpt-probe", 1.5)
    try:
        # Cancel is wx's own: shown modally it ends the dialog, as Escape does.
        pressed = []
        dialog.Bind(wx.EVT_BUTTON, lambda e: pressed.append(e.GetId()))
        assert is_read_only_box(dialog.warning)  # named without saying so: found anyway
        assert dialog.GetDefaultItem() is dialog.cancel
        assert _key_down(dialog.warning)
        assert pressed == [wx.ID_CANCEL]
    finally:
        dialog.Destroy()


def test_enter_in_a_read_only_box_with_no_default_button_does_nothing(frame, monkeypatch):
    from thechatplace.ui.dialogs import MessageDialog
    dialog = MessageDialog(frame, "Claude", "Line one\nLine two")
    try:
        closed = _closes(dialog, monkeypatch)
        assert dialog.GetDefaultItem() is None
        assert not _key_down(dialog.text) and closed == []
    finally:
        dialog.Destroy()


def _char_hook_enter(dialog, hook, focus, monkeypatch):
    """Enter pressed with ``focus`` focused, through the dialog's key hook.
    True if the hook took it: wx runs a dialog's EVT_CHAR_HOOK before the
    box's own EVT_KEY_DOWN, so a key it takes never reaches the box's Enter,
    which presses the default button (default_button.read_only_box_keys)."""
    monkeypatch.setattr(wx.Window, "FindFocus", staticmethod(lambda: focus))
    if hasattr(dialog, "_focus"):
        monkeypatch.setattr(dialog, "_focus", lambda: focus)
    event = wx.KeyEvent(wx.wxEVT_CHAR_HOOK)
    event.SetKeyCode(wx.WXK_RETURN)
    hook(event)
    return not event.GetSkipped()


def test_enter_in_new_sessions_about_permissions_says_where_to_go(frame, env, monkeypatch):
    """Start begins work, so Enter in About permissions doesn't press it, as in
    Retry from Here (Kelly, on #785): it says where to go."""
    from thechatplace.ui.dialogs import NewSessionDialog
    said = []
    dialog = NewSessionDialog(frame, str(env["tmp"]), feedback=said.append)
    try:
        started = []
        monkeypatch.setattr(dialog, "_on_ok", lambda event: started.append(1))
        assert _char_hook_enter(dialog, dialog._on_char_hook, dialog.note, monkeypatch)
        assert said == ["Tab to First message, or on to Start."] and started == []
        # Ctrl+Enter still starts it from there, as from anywhere.
        event = wx.KeyEvent(wx.wxEVT_CHAR_HOOK)
        event.SetKeyCode(wx.WXK_RETURN)
        event.SetControlDown(True)
        dialog._on_char_hook(event)
        assert started == [1]
        # Not one pressed in a dialog open over it and passed up (#894):
        # that goes on, and nothing starts under the dialog.
        over = wx.Dialog(dialog, title="Over New Session")
        try:
            inner = wx.Button(over, label="In it")
            passed_up = wx.KeyEvent(wx.wxEVT_CHAR_HOOK)
            passed_up.SetKeyCode(wx.WXK_RETURN)
            passed_up.SetControlDown(True)
            passed_up.SetEventObject(inner)
            dialog._on_char_hook(passed_up)
            assert passed_up.GetSkipped() and started == [1]
            own = wx.KeyEvent(wx.wxEVT_CHAR_HOOK)
            own.SetKeyCode(wx.WXK_RETURN)
            own.SetControlDown(True)
            own.SetEventObject(dialog.title_text)
            dialog._on_char_hook(own)
            assert started == [1, 1]
        finally:
            over.Destroy()
        # Elsewhere Enter goes on as before.
        assert not _char_hook_enter(dialog, dialog._on_char_hook, dialog.title_text, monkeypatch)
    finally:
        dialog.Destroy()


def test_enter_in_about_codex_permissions_says_where_to_go(frame, env, monkeypatch):
    from thechatplace.ui.dialogs import AgentConversationDialog
    said = []
    dialog = AgentConversationDialog(frame, [], ["claude", "codex"], folders=[str(env["tmp"])],
                                     feedback=said.append)
    try:
        started = []
        monkeypatch.setattr(dialog, "_start", lambda: started.append(1))
        assert _char_hook_enter(dialog, dialog._on_key, dialog.codex_note, monkeypatch)
        assert said == ["Tab to the folder for new chats, or on to Start."] and started == []
        # Ctrl+Enter still starts it from there, as from anywhere.
        event = wx.KeyEvent(wx.wxEVT_CHAR_HOOK)
        event.SetKeyCode(wx.WXK_RETURN)
        event.SetControlDown(True)
        dialog._on_key(event)
        assert started == [1]
        assert not _char_hook_enter(dialog, dialog._on_key, dialog.message, monkeypatch)
        assert len(said) == 1
    finally:
        dialog.Destroy()


def test_enter_in_continue_heres_about_continuing_says_where_to_go(frame, env, monkeypatch):
    """Continue Here's New Session has About continuing in the same place:
    Start begins work there too."""
    from thechatplace.ui.dialogs import NewSessionDialog
    said = []
    dialog = NewSessionDialog(frame, str(env["tmp"]), continue_from="Desk", feedback=said.append)
    try:
        assert _char_hook_enter(dialog, dialog._on_char_hook, dialog.note, monkeypatch)
        assert said == ["Tab to First message, or on to Start."]
    finally:
        dialog.Destroy()


def test_continue_here_starts_in_first_message_before_it_shows(frame, env, monkeypatch):
    """Moved there only once it was up, JAWS read Folder first and never said
    the dialog's title."""
    from thechatplace.ui import dialogs
    focused = []
    monkeypatch.setattr(dialogs.TypingBox, "SetFocus", lambda self: focused.append(self))
    dialog = dialogs.NewSessionDialog(frame, str(env["tmp"]), continue_from="Desk")
    try:
        assert focused == [dialog.message]  # the later move hasn't run yet
    finally:
        dialog.Destroy()


def test_enter_presses_only_a_default_button_that_can_be_pressed(frame):
    dialog = wx.Dialog(frame)
    try:
        box = wx.TextCtrl(dialog, value="Text to read",
                          style=wx.TE_MULTILINE | wx.TE_READONLY | wx.TE_RICH2)
        set_accessible_name(box, "Notes")
        go = wx.Button(dialog, label="Go")
        go.SetDefault()
        pressed = []
        go.Bind(wx.EVT_BUTTON, lambda e: pressed.append(e.GetId()))
        assert _key_down(box) and pressed == [go.GetId()]
        go.Disable()
        assert not _key_down(box)
        go.Enable()
        go.Hide()
        assert not _key_down(box)
        go.Show()
        # A box made editable has Enter back, for a new line.
        box.SetEditable(True)
        assert not _key_down(box)
        assert pressed == [go.GetId()]
    finally:
        dialog.Destroy()


def test_a_box_named_twice_presses_the_button_once(frame):
    dialog = wx.Dialog(frame)
    try:
        box = wx.TextCtrl(dialog, style=wx.TE_MULTILINE | wx.TE_READONLY)
        set_accessible_name(box, "Notes", read_only_box=True)
        set_accessible_name(box, "Notes, renamed", read_only_box=True)
        go = wx.Button(dialog, label="Go")
        go.SetDefault()
        pressed = []
        go.Bind(wx.EVT_BUTTON, lambda e: pressed.append(1))
        _key_down(box)
        assert pressed == [1]
    finally:
        dialog.Destroy()


def test_typed_boxes_and_one_line_boxes_are_not_read_only_boxes(frame):
    dialog = wx.Dialog(frame)
    try:
        assert not is_read_only_box(wx.TextCtrl(dialog, style=wx.TE_MULTILINE | wx.TE_RICH2))
        assert not is_read_only_box(wx.TextCtrl(dialog, style=wx.TE_READONLY))
        assert is_read_only_box(wx.TextCtrl(dialog, style=wx.TE_MULTILINE | wx.TE_READONLY))
        assert not is_read_only_box(wx.Button(dialog, label="Go"))
    finally:
        dialog.Destroy()


# -- the default button stays the default ------------------------------------------------------

def test_focus_off_the_buttons_makes_the_default_button_the_default_again(frame, monkeypatch):
    """Leaving a button, wx told Windows it was no longer the default after
    making Keep Planning the default again, which Windows took as no default
    at all: after a Tab round, no button was the default."""
    dialog = _plan_dialog(frame)
    try:
        made = []
        monkeypatch.setattr(dialog.keep_button, "SetDefault", lambda: made.append(1))
        looks = {"default": False}
        monkeypatch.setattr(platform_paths, "has_default_button_look",
                            lambda handle: looks["default"])
        active = {"now": True}
        monkeypatch.setattr(type(wx.GetApp()), "IsActive", lambda self: active["now"])

        def focus_on(window):
            monkeypatch.setattr(wx.Window, "FindFocus", staticmethod(lambda: window))
            default_button.on_child_focus(wx.ChildFocusEvent(window))
        focus_on(dialog.plan_text)
        assert made == [1]
        # On a button, that button is the default while it has focus.
        focus_on(dialog.approve_button)
        assert made == [1]
        # The default looks right already: left alone.
        looks["default"] = True
        focus_on(dialog.note)
        assert made == [1]
        # In the background, wx would take the default look off instead.
        looks["default"] = False
        active["now"] = False
        focus_on(dialog.note)
        assert made == [1]
        active["now"] = True
        focus_on(dialog.mode)
        assert made == [1, 1]
    finally:
        dialog.Destroy()


def test_focus_in_the_main_window_or_a_dialog_with_no_default_changes_nothing(frame, monkeypatch):
    monkeypatch.setattr(platform_paths, "has_default_button_look", lambda handle: False)
    monkeypatch.setattr(type(wx.GetApp()), "IsActive", lambda self: True)
    for window in (frame.reply_text, frame.session_list):
        monkeypatch.setattr(wx.Window, "FindFocus", staticmethod(lambda: window))
        default_button.on_child_focus(wx.ChildFocusEvent(window))  # no dialog: nothing to do
    dialog = wx.Dialog(frame)
    try:
        box = wx.TextCtrl(dialog)
        monkeypatch.setattr(wx.Window, "FindFocus", staticmethod(lambda: box))
        default_button.on_child_focus(wx.ChildFocusEvent(box))
        assert dialog.GetDefaultItem() is None
    finally:
        dialog.Destroy()


def test_install_is_for_windows_only_and_once(app, monkeypatch):
    monkeypatch.setattr(default_button, "_installed_on", None)
    assert default_button.install(app) is (wx.Platform == "__WXMSW__")
    assert default_button.install(app) is (wx.Platform == "__WXMSW__")
    assert default_button.install(None) is False


@windows_dialogs
def test_the_default_button_look_is_read_from_windows(frame):
    dialog = wx.Dialog(frame)
    try:
        button = wx.Button(dialog, label="Go")
        handle = button.GetHandle()
        bm_setstyle, bs_pushbutton, bs_defpushbutton = 0x00F4, 0x00, 0x01
        send = ctypes.windll.user32.SendMessageW
        send.argtypes = (ctypes.c_void_p, ctypes.c_uint, ctypes.c_size_t, ctypes.c_ssize_t)
        send(handle, bm_setstyle, bs_pushbutton, 0)
        assert not platform_paths.has_default_button_look(handle)
        send(handle, bm_setstyle, bs_defpushbutton, 0)
        assert platform_paths.has_default_button_look(handle)
        # Not a button: no default look.
        assert not platform_paths.has_default_button_look(dialog.GetHandle())
    finally:
        dialog.Destroy()


def test_the_default_button_look_is_never_there_off_windows(monkeypatch):
    monkeypatch.setattr(sys, "platform", "linux")
    assert platform_paths.has_default_button_look(1234) is False


# -- what a read-only box reports ---------------------------------------------------------------

@msaa
def test_a_read_only_box_reports_editable_text_read_only_and_its_text(frame, monkeypatch):
    """It said "client", with no read-only state and no value: the rich edit
    box's own answers were never asked, and Windows' stand-in doesn't know it."""
    dialog = _plan_dialog(frame)
    try:
        box = dialog.plan_text
        accessible = box.GetAccessible()
        assert accessible.GetRole(0) == (wx.ACC_OK, wx.ROLE_SYSTEM_TEXT)
        # Its text, its lines split by "\r" as Windows' own rich edit box gives them.
        value = accessible.GetValue(0)
        assert value == (wx.ACC_OK, box.GetValue().replace("\n", "\r"))
        assert "\n" not in value[1] and "\r" in value[1]
        assert accessible.GetName(0) == (wx.ACC_OK, "Plan")
        # Its label's access key ("&Plan:"), never the "&" in its text.
        assert accessible.GetKeyboardShortcut(0) == (wx.ACC_OK, "Alt+p")
        status, state = accessible.GetState(0)
        assert status == wx.ACC_OK
        assert state & wx.ACC_STATE_SYSTEM_READONLY and state & wx.ACC_STATE_SYSTEM_FOCUSABLE
        assert not state & wx.ACC_STATE_SYSTEM_FOCUSED
        monkeypatch.setattr(wx.Window, "FindFocus", staticmethod(lambda: box))
        assert accessible.GetState(0)[1] & wx.ACC_STATE_SYSTEM_FOCUSED
        # New text is its value; its name stays its label.
        box.ChangeValue("Another plan")
        assert accessible.GetValue(0) == (wx.ACC_OK, "Another plan")
        assert accessible.GetName(0) == (wx.ACC_OK, "Plan")
        box.Disable()
        state = accessible.GetState(0)[1]
        assert state & wx.ACC_STATE_SYSTEM_UNAVAILABLE and not state & wx.ACC_STATE_SYSTEM_FOCUSABLE
        box.Enable()
        box.SetEditable(True)
        assert not accessible.GetState(0)[1] & wx.ACC_STATE_SYSTEM_READONLY
        # Anything but the box itself is left to Windows.
        assert accessible.GetRole(1)[0] == wx.ACC_NOT_IMPLEMENTED
        assert accessible.GetState(1)[0] == wx.ACC_NOT_IMPLEMENTED
        assert accessible.GetValue(1)[0] == wx.ACC_NOT_IMPLEMENTED
    finally:
        dialog.Destroy()


@msaa
def test_every_read_only_box_gets_the_read_only_accessible(frame):
    """The price warning and the message box were named without saying they
    were read-only boxes, and said "client" too."""
    from thechatplace.ui.dialogs import MessageDialog, UnpricedApiDialog
    message = MessageDialog(frame, "Claude", "Pick & choose")
    warning = UnpricedApiDialog(frame, "gpt-probe", 1.5)
    try:
        # The message's label is "&Claude:"; the warning has no label before it.
        for box, name, key in ((message.text, "Claude", "Alt+c"),
                               (warning.warning, "Price unknown warning", "")):
            accessible = box.GetAccessible()
            assert accessible.GetRole(0) == (wx.ACC_OK, wx.ROLE_SYSTEM_TEXT)
            assert accessible.GetName(0) == (wx.ACC_OK, name)
            assert accessible.GetKeyboardShortcut(0) == (wx.ACC_OK, key)
    finally:
        message.Destroy()
        warning.Destroy()


@msaa
def test_a_rich_box_you_type_in_reports_editable_text_and_its_text(frame, monkeypatch):
    """Your message, First message, Instructions for this chat and the other
    rich boxes you type in said "client" with no value, for the same reason
    as the read-only ones (Kelly, on #785). A plain multi-line box keeps
    Windows' own answers, which are right."""
    reply = frame.reply_text.GetAccessible()
    frame.reply_text.ChangeValue("Typed & sent")
    assert reply.GetRole(0) == (wx.ACC_OK, wx.ROLE_SYSTEM_TEXT)
    assert reply.GetValue(0) == (wx.ACC_OK, "Typed & sent")
    assert reply.GetName(0) == (wx.ACC_OK, "Your message")
    assert reply.GetKeyboardShortcut(0) == (wx.ACC_OK, "Alt+y")
    state = reply.GetState(0)[1]
    assert state & wx.ACC_STATE_SYSTEM_FOCUSABLE and not state & wx.ACC_STATE_SYSTEM_READONLY
    dialog = wx.Dialog(frame)
    try:
        wx.StaticText(dialog, label="Plain &notes:")
        plain = wx.TextCtrl(dialog, style=wx.TE_MULTILINE)
        set_accessible_name(plain, "Plain notes")
        assert plain.GetAccessible().GetRole(0)[0] == wx.ACC_NOT_IMPLEMENTED
        wx.StaticText(dialog, label="Rich notes:")
        rich = wx.TextCtrl(dialog, style=wx.TE_MULTILINE | wx.TE_RICH2)
        set_accessible_name(rich, "Rich notes")
        assert rich.GetAccessible().GetRole(0) == (wx.ACC_OK, wx.ROLE_SYSTEM_TEXT)
        # No access key on its label: none, not one from the text.
        rich.ChangeValue("A & B")
        assert rich.GetAccessible().GetKeyboardShortcut(0) == (wx.ACC_OK, "")
    finally:
        dialog.Destroy()


def test_a_labels_access_key():
    from thechatplace.ui.a11y import access_key
    assert access_key("&Plan:") == "P"
    assert access_key("Agent descri&ption:") == "p"
    assert access_key("Fish && chips:") == ""
    assert access_key("Fish && &chips:") == "c"
    assert access_key("No key") == ""


@msaa
def test_a_read_only_box_reads_the_same_through_msaa(frame):
    """Asked as JAWS and NVDA ask, through oleacc: editable text (42), read
    only (0x40), the text as its value, and the label as its name."""
    from comtypes.client import GetModule
    oleacc = GetModule("oleacc.dll")
    dialog = _plan_dialog(frame)
    try:
        accessible = ctypes.POINTER(oleacc.IAccessible)()
        objid_client = 0xFFFFFFFC
        assert ctypes.oledll.oleacc.AccessibleObjectFromWindow(
            ctypes.c_void_p(dialog.plan_text.GetHandle()), ctypes.c_uint(objid_client),
            ctypes.byref(oleacc.IAccessible._iid_), ctypes.byref(accessible)) == 0
        role_system_text, state_system_readonly = 0x2A, 0x40
        assert accessible.accRole(0) == role_system_text
        assert accessible.accState(0) & state_system_readonly
        assert accessible.accName(0) == "Plan"
        assert accessible.accValue(0).replace("\r", "\n") == dialog.plan_text.GetValue()
        assert accessible.accKeyboardShortcut(0) == "Alt+p"
    finally:
        dialog.Destroy()
