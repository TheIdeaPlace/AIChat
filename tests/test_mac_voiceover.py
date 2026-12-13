"""What VoiceOver lands on, on a Mac, asked of macOS itself (#726).

wx's FindFocus says where the keyboard is; it said the status bar on Go to
Status Bar while VoiceOver, finding no accessibility element there, stayed
where it was. So these tests move the focus as a key would and ask the app
for its focused accessibility element, the one VoiceOver reads: it must be
something other than the window, with a role and words to read. That proves
VoiceOver has something to read, not that it reads well: how it sounds is
still Kelly's to hear.

Every surface the visual probe opens is walked (``tools/ui_probe.py``), so a
new dialog is covered as soon as it has a surface, as it must (#155). The
windows are shown and the app made active: VoiceOver's focus follows only an
active app's key window.

Also here: a real formatted page in WebKit, copied from (#725). The other UI
tests replace the web view, so none of them met the page's own rules.
"""
import re
import sys
from pathlib import Path

import pytest

wx = pytest.importorskip("wx")

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))

import fake_env  # noqa: E402
import ui_probe  # noqa: E402
from markers import voiceover  # noqa: E402

pytestmark = voiceover

#: surface -> [(pattern matching one problem, issue)], as in test_layout's
#: KNOWN: a new problem fails, and so does a known one that has gone.
KNOWN = {}

#: Roles VoiceOver has nothing to say for: focus that lands on one is lost.
_NOWHERE = {None, "", "AXWindow", "AXUnknown", "AXApplication"}

#: Containers wx lets take the focus, which hand it on to a child, and a
#: panel's scroll bars, which no key reaches on a Mac.
_CONTAINERS = (wx.Panel, wx.StatusBar, wx.ScrolledWindow, wx.Notebook, wx.Simplebook,
               wx.ScrollBar)


def _activate(window):
    from thechatplace.ui import mac_a11y
    window.Show()
    window.Raise()
    mac_a11y.activate_app()
    fake_env.pump(lambda: False, timeout=0.3)


def _focusable(window):
    """The controls under ``window`` a key can reach, in tree order."""
    for child in window.GetChildren():
        if isinstance(child, wx.TopLevelWindow):
            continue
        if (child.IsShownOnScreen() and child.IsEnabled() and child.AcceptsFocus()
                and not isinstance(child, _CONTAINERS)):
            yield child
        yield from _focusable(child)


def _describe(control) -> str:
    label = control.GetLabel() if not isinstance(control, wx.TextCtrl) else ""
    return f"{type(control).__name__} {(label or control.GetName())!r}"


def _landed(before_id, timeout=1.0):
    """VoiceOver's element once the focus has moved off ``before_id``."""
    from thechatplace.ui import mac_a11y
    found = {}

    def moved():
        found["element"] = mac_a11y.focused_element()
        return found["element"] and found["element"]["id"] != before_id
    fake_env.pump(moved, timeout=timeout)
    return found["element"]


def _problem(element):
    if element is None:
        return "no accessibility focus at all"
    if element["role"] in _NOWHERE:
        return f"VoiceOver lands on {element['role'] or 'nothing'} ({element['class']})"
    if not (element["name"] or "").strip():
        return f"VoiceOver lands on an unnamed {element['role']} ({element['class']})"
    return None


def voiceover_problems(window) -> list:
    """Each focusable control under ``window`` focused in turn; what's wrong
    with what VoiceOver lands on."""
    from thechatplace.ui import mac_a11y
    problems = []
    for control in list(_focusable(window)):
        if not control:
            continue
        before = mac_a11y.focused_element()
        before_wx = wx.Window.FindFocus()
        control.SetFocus()
        element = _landed(before and before["id"])
        after_wx = wx.Window.FindFocus()
        if after_wx is None or after_wx == before_wx:
            continue  # the control turned the focus down: no key reaches it either
        if element and before and element["id"] == before["id"]:
            problems.append(f"{_describe(control)}: VoiceOver stayed where it was "
                            f"({element['role']} {element['name']!r})")
            continue
        problem = _problem(element)
        if problem:
            problems.append(f"{_describe(control)}: {problem}")
    return problems


def _check(name, found):
    known = KNOWN.get(name, [])
    new = [p for p in found if not any(re.search(pattern, p) for pattern, _ in known)]
    gone = [f"{pattern} (#{issue})" for pattern, issue in known
            if not any(re.search(pattern, p) for p in found)]
    assert new == [], f"{name}: VoiceOver can't follow the focus"
    assert gone == [], f"{name}: fixed? remove these from KNOWN and close their issues"


@pytest.fixture
def active(app):
    """Fails, rather than skips, if the app can't be made active: then
    nothing here would be tested, and CI would say it was."""
    import ctypes
    from thechatplace.ui import mac_a11y
    frame = wx.Frame(None)
    _activate(frame)
    nsapp = ctypes.c_void_p(mac_a11y._send(
        mac_a11y._runtime().objc_getClass(b"NSApplication"), "sharedApplication"))
    is_active = fake_env.pump(
        lambda: mac_a11y._send(nsapp, "isActive", restype=ctypes.c_bool), timeout=5)
    frame.Destroy()
    assert is_active, "the test app couldn't be made the active app"
    return app


@pytest.mark.parametrize("name", list(ui_probe.SURFACES))
def test_voiceover_follows_the_focus_on_each_surface(name, active, tmp_path, monkeypatch):
    kind, function, _about = ui_probe.SURFACES[name]
    found = []

    def walk(dialog):
        _activate(dialog)
        fake_env.pump(lambda: False, timeout=0.3)  # its own background loading
        found.append(voiceover_problems(dialog))
        dialog.Hide()
        return wx.ID_CANCEL

    def native_message_box(_dialog):
        pytest.fail("Native wx.MessageDialog must not be a probe surface")
    monkeypatch.setattr(wx.MessageDialog, "ShowModal", native_message_box)
    for cls in (wx.Dialog, wx.TextEntryDialog, wx.SingleChoiceDialog):
        monkeypatch.setattr(cls, "ShowModal", walk)
    empty = name in ui_probe.EMPTY_WORLD
    env = ui_probe.build_world(tmp_path, monkeypatch.setattr, empty=empty, formatted_view=False)
    frame = ui_probe.build_frame(env, empty=empty)
    frame.SetSize(ui_probe.DEFAULT_SIZE)
    try:
        _activate(frame)
        if kind == "window":
            function(frame, env)
            frame.Layout()
            fake_env.pump(lambda: False, timeout=0.2)
            found.append(voiceover_problems(frame))
        else:
            function(frame, env)()
            assert fake_env.pump(lambda: found, timeout=10), f"{name} opened no dialog"
    finally:
        ui_probe.close_frame(frame)
    _check(name, found[0])


def test_a_key_that_isnt_held_down_isnt_repeating(active):
    # The real call (#824). No key is down here, so Go to Express would act.
    from thechatplace.ui import mac_a11y
    assert mac_a11y.key_is_repeating() is False


def _key_down(characters, key_code, flags, repeat):
    """A key-down event as the keyboard sends it, posted and taken off the
    app's queue, so it's the event being handled now."""
    import ctypes
    from thechatplace.ui.mac_a11y import _nsstring, _runtime, _send

    class Point(ctypes.Structure):
        _fields_ = [("x", ctypes.c_double), ("y", ctypes.c_double)]
    vp, ul = ctypes.c_void_p, ctypes.c_ulong
    objc = _runtime()
    app = vp(_send(objc.objc_getClass(b"NSApplication"), "sharedApplication"))
    window = _send(app, "keyWindow")
    number = _send(vp(window), "windowNumber", restype=ctypes.c_long) if window else 0
    text = _nsstring(characters)
    event = _send(
        objc.objc_getClass(b"NSEvent"),
        "keyEventWithType:location:modifierFlags:timestamp:windowNumber:context:characters:"
        "charactersIgnoringModifiers:isARepeat:keyCode:",
        10, Point(0, 0), flags, 0.0, number, None, text, text, repeat, key_code,
        argtypes=(ul, Point, ul, ctypes.c_double, ctypes.c_long, vp, vp, vp, ctypes.c_bool,
                  ctypes.c_ushort))
    _send(app, "postEvent:atStart:", event, True, restype=None, argtypes=(vp, ctypes.c_bool))
    past = _send(objc.objc_getClass(b"NSDate"), "distantPast")
    taken = _send(app, "nextEventMatchingMask:untilDate:inMode:dequeue:", 1 << 10, past,
                  _nsstring("kCFRunLoopDefaultMode"), True,
                  argtypes=(ul, vp, vp, ctypes.c_bool))
    assert taken, "the key never reached the app's queue"
    return app, vp(taken)


def test_a_held_key_is_seen_repeating(active):
    from thechatplace.ui import mac_a11y
    _key_down("4", 21, 0, False)
    assert mac_a11y.key_is_repeating() is False
    _key_down("4", 21, 0, True)
    assert mac_a11y.key_is_repeating() is True


def test_command_4_held_goes_to_express_once(active, tmp_path, monkeypatch):
    # Through the menu bar, as AppKit sends it (#824): the press goes there,
    # its repeats do nothing, and the next press comes back.
    import ctypes
    from thechatplace.ui.mac_a11y import _send
    env = ui_probe.build_world(tmp_path, monkeypatch.setattr, formatted_view=False)
    frame = ui_probe.build_frame(env)
    command = 1 << 20

    def press(repeat):
        app, event = _key_down("4", 21, command, repeat)
        _send(app, "sendEvent:", event, restype=None, argtypes=(ctypes.c_void_p,))
    try:
        _activate(frame)
        frame._express_set(True, say=False)
        assert fake_env.pump(lambda: not frame._snapshot_busy and frame._pending_refresh is None)
        frame.focus_sessions()
        press(False)
        assert fake_env.pump(lambda: frame._express_open, timeout=3)
        assert fake_env.pump(lambda: wx.Window.FindFocus() is frame.chat_list, timeout=3)
        for _ in range(3):
            press(True)
            fake_env.pump(lambda: False, timeout=0.1)
        assert wx.Window.FindFocus() is frame.chat_list
        press(False)
        assert fake_env.pump(lambda: wx.Window.FindFocus() is frame.session_list, timeout=3)
    finally:
        ui_probe.close_frame(frame)


def test_voiceover_follows_every_go_to_command_and_f6(active, tmp_path, monkeypatch):
    # Command+1, 2, 3 and 9, and each F6 stop, as the keys run them; then
    # Command+4, to Express and back to the session list (#824).
    env = ui_probe.build_world(tmp_path, monkeypatch.setattr, formatted_view=False)
    frame = ui_probe.build_frame(env)
    frame.SetSize(ui_probe.DEFAULT_SIZE)
    from thechatplace.ui import mac_a11y
    try:
        _activate(frame)
        frame.focus_sessions()
        frame.on_open_session()
        assert fake_env.pump(lambda: frame._chat_loaded, timeout=5)
        frame.focus_sessions()  # opening it went to the messages
        fake_env.pump(lambda: False, timeout=0.3)
        problems = []
        moves = [("Go to Messages", frame.focus_messages), ("Go to Reply", frame.focus_reply),
                 ("Go to Status Bar", frame.focus_status), ("Go to Sessions", frame.focus_sessions)]
        moves += [(f"F6 stop {n + 1}", frame.cycle_focus) for n in range(4)]
        frame._express_set(True, say=False)
        assert fake_env.pump(lambda: not frame._snapshot_busy and frame._pending_refresh is None)
        moves += [("Go to Express", frame.go_to_express),
                  ("Go to Express, back to the session list", frame.go_to_express)]
        for what, move in moves:
            before = mac_a11y.focused_element()
            move()
            element = _landed(before and before["id"])
            if element and before and element["id"] == before["id"] \
                    and not what.startswith("F6"):
                problems.append(f"{what}: VoiceOver stayed on {element['role']} {element['name']!r}")
                continue
            problem = _problem(element)
            if problem:
                problems.append(f"{what}: {problem}")
        assert problems == []
    finally:
        ui_probe.close_frame(frame)


def test_a_formatted_page_copies_what_you_select(active):
    # Command+C in the page runs wx's Copy, a script it runs through eval,
    # which the page's rules refused: nothing copied, an error shown (#725).
    from thechatplace.rendering import message_page
    from thechatplace.ui.dialogs import FormattedMessageDialog
    errors = []

    class Recorder(wx.Log):
        def DoLogTextAtLevel(self, level, message):
            if level <= wx.LOG_Warning:
                errors.append(message)
    old = wx.Log.SetActiveTarget(Recorder())
    owner = wx.Frame(None)
    dialog = FormattedMessageDialog(owner, "Claude", message_page(
        "Claude", "## Result\n\nThe build **passes**.", heading="Claude"))
    try:
        _activate(dialog)
        assert fake_env.pump(lambda: dialog._loaded, timeout=10), "the page never loaded"
        if wx.TheClipboard.Open():
            wx.TheClipboard.SetData(wx.TextDataObject("before"))
            wx.TheClipboard.Close()
        dialog.view.SelectAll()
        dialog.view.Copy()

        def copied():
            if not wx.TheClipboard.Open():
                return False
            data = wx.TextDataObject()
            got = wx.TheClipboard.GetData(data)
            wx.TheClipboard.Close()
            return got and "The build passes." in data.GetText()
        assert fake_env.pump(copied, timeout=5), "nothing was copied"
        assert errors == []
    finally:
        wx.Log.SetActiveTarget(old)
        dialog.Destroy()
        owner.Destroy()


# -- Filter Sessions' checked lists (#548), as VoiceOver reads them -----------------------


def _ax_value(element):
    """An element's AXValue in words: a check box's is a number (1 checked,
    0 not), a text's a string; None if it has none."""
    import ctypes
    from thechatplace.ui import mac_a11y as m
    value = m._attribute(element, "AXValue")
    if not value:
        return None
    value = ctypes.c_void_p(value)
    number = m._runtime().objc_getClass(b"NSNumber")
    if m._send(value, "isKindOfClass:", ctypes.c_void_p(number), restype=ctypes.c_bool,
               argtypes=(ctypes.c_void_p,)):
        return m._send(value, "intValue", restype=ctypes.c_int)
    return m._to_str(value)


def _ax_tree(element, depth=0, limit=4):
    """[(depth, role, value, element)] for ``element``'s descendants."""
    import ctypes
    from thechatplace.ui import mac_a11y as m
    found = []
    children = m._attribute(element, "AXChildren")
    if not children or depth >= limit:
        return found
    for i in range(m._send(ctypes.c_void_p(children), "count", restype=ctypes.c_ulong)):
        child = ctypes.c_void_p(m._send(ctypes.c_void_p(children), "objectAtIndex:", i,
                                        argtypes=(ctypes.c_ulong,)))
        found.append((depth, m._to_str(m._attribute(child, "AXRole")), _ax_value(child), child))
        found += _ax_tree(child, depth + 1, limit)
    return found


def _row(control, index):
    """Row ``index`` of a checked list's table, as VoiceOver reaches it."""
    import ctypes
    from thechatplace.ui import mac_a11y as m
    view = m._target_view(control)
    assert view is not None, "no native table view for the list"
    rows = m._send(view, "accessibilityRows")
    assert rows, "the table has no accessibility rows"
    return ctypes.c_void_p(m._send(ctypes.c_void_p(rows), "objectAtIndex:", index,
                                   argtypes=(ctypes.c_ulong,)))


def _row_check(control, index):
    """(checked as VoiceOver reads it, the row's text, everything under the row)."""
    tree = _ax_tree(_row(control, index))
    checks = [value for _d, role, value, _e in tree if role == "AXCheckBox"]
    texts = [value for _d, role, value, _e in tree
             if role in ("AXStaticText", "AXTextField", "AXCell") and isinstance(value, str)]
    return (checks[0] if checks else None, texts[0] if texts else None,
            [(d, role, value) for d, role, value, _e in tree])


def _press_space(window):
    """Space, sent through AppKit to the key window, as the keyboard does."""
    import ctypes
    from thechatplace.ui.mac_a11y import _nsstring, _runtime, _send

    class Point(ctypes.Structure):
        _fields_ = [("x", ctypes.c_double), ("y", ctypes.c_double)]
    vp, ul = ctypes.c_void_p, ctypes.c_ulong
    objc = _runtime()
    app = vp(_send(objc.objc_getClass(b"NSApplication"), "sharedApplication"))
    number = _send(vp(window.GetHandle()), "window") if window else None
    number = _send(vp(number), "windowNumber", restype=ctypes.c_long) if number else 0
    text = _nsstring(" ")
    for kind in (10, 11):  # key down, then key up
        event = _send(
            objc.objc_getClass(b"NSEvent"),
            "keyEventWithType:location:modifierFlags:timestamp:windowNumber:context:characters:"
            "charactersIgnoringModifiers:isARepeat:keyCode:",
            kind, Point(0, 0), 0, 0.0, number, None, text, text, False, 49,
            argtypes=(ul, Point, ul, ctypes.c_double, ctypes.c_long, vp, vp, vp, ctypes.c_bool,
                      ctypes.c_ushort))
        _send(app, "sendEvent:", vp(event), restype=None, argtypes=(vp,))
    fake_env.pump(lambda: False, timeout=0.3)


def test_filter_sessions_checked_lists_read_and_change_with_voiceover(active):
    """Each list reached and named, each row's checked state exposed, and
    Space changing it, all read through the AX API as VoiceOver reads them
    (#548): the Mac holds a release when a headline feature can't be used
    with VoiceOver. On failure, what the row does expose is in the message."""
    from thechatplace import session_filter as sf
    from thechatplace.sessions import DESKTOP, SessionInfo
    from thechatplace.ui import mac_a11y
    from thechatplace.ui.filter_dialog import SessionFilterDialog
    chats = [SessionInfo(source=DESKTOP, key="a", title="a", cwd="/r", cli_session_id="a")]
    owner = wx.Frame(None)
    flt = sf.DEFAULT.with_cleared(sf.AI, {"copilot"})
    dialog = SessionFilterDialog(owner, flt, sf.Context(chats, []))
    try:
        _activate(dialog)
        fake_env.pump(lambda: False, timeout=0.3)
        for category in sf.CATEGORIES:
            control = dialog.lists[category.id].control
            assert mac_a11y.get_label(control) == category.name, category.name
        ai = dialog.lists[sf.AI].control
        ai.SetFocus()
        element = _landed(None)
        assert element and element["role"] not in _NOWHERE, element
        rows = [_row_check(ai, i) for i in range(3)]
        assert [(check, text) for check, text, _tree in rows] == [
            (1, "Claude"), (1, "Codex"), (0, "GitHub Copilot")], rows
        # Space on Claude, the selected row, as the keyboard sends it.
        _press_space(ai)
        after, _text, tree = _row_check(ai, 0)
        assert dialog.lists[sf.AI].is_checked(0) is False, (
            "Space didn't change the row's check", tree)
        assert after == 0, ("VoiceOver doesn't see the change", tree)
    finally:
        dialog.Destroy()
        owner.Destroy()
