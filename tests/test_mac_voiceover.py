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


def test_sound_tutorial_opens_with_voiceover_on_its_events(active, tmp_path, monkeypatch):
    # Help, Sound Tutorial, shown for real: nothing in it gives the focus out
    # before it's shown (#951), so showing it must put the focus, and
    # VoiceOver, on its list of events, the first control.
    from thechatplace.ui import mac_a11y
    from thechatplace.ui.sounds_dialog import SoundTutorialDialog
    env = ui_probe.build_world(tmp_path, monkeypatch.setattr, formatted_view=False)
    frame = ui_probe.build_frame(env)
    seen = {"tries": 0}
    timer = {}

    def on_events(element):
        # The list or its first row: the main window's messages list is named
        # too, and VoiceOver would still be there if the dialog weren't key.
        name = (element or {}).get("name") or ""
        return "Sound events" in name or "Tool ran" in name

    def look():
        dialogs = [w for w in wx.GetTopLevelWindows() if isinstance(w, SoundTutorialDialog)]
        if not dialogs:
            seen["tries"] += 1
            if seen["tries"] < 50:  # five seconds, then the test fails rather than waits
                timer["look"] = wx.CallLater(100, look)
            return
        dialog = dialogs[0]
        try:  # whatever happens, the modal loop ends, or the test would hang
            fake_env.pump(lambda: wx.Window.FindFocus() is dialog.events, timeout=2)
            seen["focus"] = wx.Window.FindFocus() is dialog.events
            fake_env.pump(lambda: on_events(mac_a11y.focused_element()), timeout=2)
            seen["element"] = mac_a11y.focused_element()
        finally:
            dialog.EndModal(wx.ID_CANCEL)
    try:
        _activate(frame)
        timer["look"] = wx.CallLater(300, look)
        frame.on_sound_tutorial()
        assert seen.get("focus"), "the tutorial didn't open with the focus on its events"
        assert on_events(seen["element"]), seen["element"]
        assert _problem(seen["element"]) is None, seen["element"]
    finally:
        if timer["look"].IsRunning():
            timer["look"].Stop()
        ui_probe.close_frame(frame)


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


def test_voiceover_lands_in_the_session_list_on_the_row_asked_for(active, tmp_path, monkeypatch):
    """The session list on the one list control (#876): back from the
    messages to the open chat's row (``focus_sessions`` with its key, as
    Escape from Express and Alt+L do), VoiceOver lands on the list, named by
    its label, with what the filter shows as its help, never in its name."""
    env = ui_probe.build_world(tmp_path, monkeypatch.setattr, formatted_view=False)
    frame = ui_probe.build_frame(env)
    frame.SetSize(ui_probe.DEFAULT_SIZE)
    from thechatplace.ui import mac_a11y
    try:
        _activate(frame)
        frame.focus_sessions()
        frame.on_open_session()
        assert fake_env.pump(lambda: frame._chat_loaded, timeout=5)
        open_key = frame._open.key
        other = next(k for k in frame._list_keys if k != open_key)
        frame.session_list.SetSelection(frame._list_keys.index(other))
        frame.focus_messages()
        fake_env.pump(lambda: False, timeout=0.3)
        before = mac_a11y.focused_element()
        frame.focus_sessions(open_key)
        element = _landed(before and before["id"])
        assert _problem(element) is None, element
        assert wx.Window.FindFocus() is frame.session_list
        assert frame.session_rows.focused_key == open_key
        assert (mac_a11y.get_help(frame.session_list) or "") == frame.session_list_description
        assert "Session list" in (element["name"] or ""), element
    finally:
        ui_probe.close_frame(frame)


def _focus_is(control) -> bool:
    """The focus is on ``control``, or, for a spin control, on the text box
    inside it, a window of its own, where a Mac puts it."""
    focus = wx.Window.FindFocus()
    return focus is control or (isinstance(control, wx.SpinCtrl)
                                and isinstance(focus, wx.TextCtrl)
                                and focus.GetParent() is control)


def test_settings_tab_keys_land_on_each_tabs_first_setting(active, tmp_path, monkeypatch):
    # Cmd+Shift+] round every tab of Settings (#939): a Mac's tab strip takes
    # no focus, so each lands on its tab's first setting, which VoiceOver
    # reads, never on nothing or a control on a tab that's hidden. Every
    # tab is checked.
    from thechatplace import speech
    from thechatplace.ui import mac_a11y
    from thechatplace.ui.dialogs import SETTINGS_PAGES, SettingsDialog
    fake_env.install(tmp_path, monkeypatch.setattr)
    owner = wx.Frame(None)
    dialog = SettingsDialog(owner, speech.SpeechSettings(), speech.default_options(),
                            clear_recent=lambda: None)
    try:
        _activate(owner)
        _activate(dialog)
        problems, checked = [], 0
        for step in range(len(SETTINGS_PAGES)):
            before = mac_a11y.focused_element()
            event = wx.KeyEvent(wx.wxEVT_CHAR_HOOK)
            event.SetKeyCode(ord("]"))
            event.SetControlDown(True)  # Command
            event.SetShiftDown(True)
            dialog._on_char_hook(event)
            page = dialog.book.GetCurrentPage()
            first = dialog._first_control(page)
            tab = dialog.current_page()
            if first is None:
                # Nothing on the tab takes the focus here (keyboard access
                # to controls off, as on CI's Mac): it mustn't stay on a tab
                # that's hidden.
                fake_env.pump(lambda: False, timeout=0.5)
                focus = wx.Window.FindFocus()
                on = focus
                while on is not None and on not in dialog.pages.values():
                    on = on.GetParent()
                if on is not None and on is not page:
                    problems.append(f"{tab}: focus left on {_describe(focus)}, on a hidden tab")
                checked += 1
                continue
            if not fake_env.pump(lambda: _focus_is(first), timeout=2):
                focus = wx.Window.FindFocus()
                problems.append(f"{tab}: focus on "
                                f"{_describe(focus) if focus else 'nothing'}, not {_describe(first)}")
                continue
            problem = _problem(_landed(before and before["id"]))
            checked += 1
            if problem:
                problems.append(f"{tab}: {problem}")
        assert dialog.current_page() == "speech"  # round to the first again
        assert problems == []
        assert checked == len(SETTINGS_PAGES)  # every tab checked, none passed over
    finally:
        dialog.Destroy()
        owner.Destroy()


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
        # Under wxPython 4.4.0 the page took the web view's first blank page
        # for the message and turned the message away, and this test said
        # only that nothing was copied (refs #922).
        assert "The build passes." in dialog.view.GetPageText(), "the message isn't in the page"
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


def _ax_value(element, name="AXValue"):
    """An element's attribute in words: a check box's AXValue is a number (1
    checked, 0 not), a text's a string; None if it has none."""
    import ctypes
    from thechatplace.ui import mac_a11y as m
    value = m._attribute(element, name)
    if not value:
        return None
    value = ctypes.c_void_p(value)
    number = m._runtime().objc_getClass(b"NSNumber")
    if m._send(value, "isKindOfClass:", ctypes.c_void_p(number), restype=ctypes.c_bool,
               argtypes=(ctypes.c_void_p,)):
        return m._send(value, "intValue", restype=ctypes.c_int)
    string = m._runtime().objc_getClass(b"NSString")
    if m._send(value, "isKindOfClass:", ctypes.c_void_p(string), restype=ctypes.c_bool,
               argtypes=(ctypes.c_void_p,)):
        return m._to_str(value)
    return f"<{m._to_str(m._send(value, 'className'))}>"


def _count(array) -> int:
    import ctypes
    from thechatplace.ui import mac_a11y as m
    return m._send(ctypes.c_void_p(array), "count", restype=ctypes.c_ulong) if array else 0


def _at(array, index):
    """``array[index]``, checked first: an index past the end would raise an
    Objective-C exception through ctypes, ending the whole test run."""
    import ctypes
    from thechatplace.ui import mac_a11y as m
    assert index < _count(array), f"asked for item {index} of {_count(array)}"
    return ctypes.c_void_p(m._send(ctypes.c_void_p(array), "objectAtIndex:", index,
                                   argtypes=(ctypes.c_ulong,)))


def _ax_tree(element, depth=0, limit=4):
    """Each of ``element``'s descendants: its depth, role, value, title,
    description and role description, and the element."""
    from thechatplace.ui import mac_a11y as m
    found = []
    children = m._attribute(element, "AXChildren")
    if not children or depth >= limit:
        return found
    for i in range(_count(children)):
        child = _at(children, i)
        found.append({"depth": depth, "role": _ax_value(child, "AXRole"),
                      "value": _ax_value(child), "title": _ax_value(child, "AXTitle"),
                      "description": _ax_value(child, "AXDescription"),
                      "roledescription": _ax_value(child, "AXRoleDescription"),
                      "element": child})
        found += _ax_tree(child, depth + 1, limit)
    return found


def _rows(control):
    """The checked list's table rows, as VoiceOver reaches them."""
    from thechatplace.ui import mac_a11y as m
    view = m._target_view(control)
    assert view is not None, "no native table view for the list"
    return view, m._send(view, "accessibilityRows")


def _row_check(control, index):
    """(checked as VoiceOver reads it, the row's text, the check box element,
    a dump of everything under the row for the failure message)."""
    _view, rows = _rows(control)
    tree = _ax_tree(_at(rows, index))
    checks = [node for node in tree if node["role"] == "AXCheckBox"]
    texts = [node["value"] for node in tree
             if node["role"] in ("AXStaticText", "AXTextField", "AXCell")
             and isinstance(node["value"], str)]
    texts += [node["title"] for node in checks if isinstance(node["title"], str)]
    dump = [{k: v for k, v in node.items() if k != "element"} for node in tree]
    return (checks[0]["value"] if checks else None, texts[0] if texts else None,
            checks[0]["element"] if checks else None,
            {"rows": _count(rows), "under row": dump})


def _key_window_and_responder():
    """(the key window's address, its first responder's address)."""
    import ctypes
    from thechatplace.ui.mac_a11y import _runtime, _send
    app = ctypes.c_void_p(_send(_runtime().objc_getClass(b"NSApplication"),
                                "sharedApplication"))
    window = _send(app, "keyWindow")
    responder = _send(ctypes.c_void_p(window), "firstResponder") if window else None
    return window, responder


def _press_space(control):
    """Space, sent through AppKit to the key window, as the keyboard does.
    The dialog has to be the key window with the table first responder, or
    Space goes elsewhere and a failure would wrongly blame the list."""
    import ctypes
    from thechatplace.ui import mac_a11y as m

    class Point(ctypes.Structure):
        _fields_ = [("x", ctypes.c_double), ("y", ctypes.c_double)]
    vp, ul = ctypes.c_void_p, ctypes.c_ulong
    view, _rows_ = _rows(control)
    table_window = m._send(view, "window")
    key_window, responder = _key_window_and_responder()
    assert key_window == table_window and responder == view.value, (
        "Space wouldn't reach the list: the dialog isn't the key window with the table "
        f"first responder (key window {key_window}, the list's {table_window}; "
        f"first responder {responder}, the table {view.value})")
    objc = m._runtime()
    app = vp(m._send(objc.objc_getClass(b"NSApplication"), "sharedApplication"))
    number = m._send(vp(table_window), "windowNumber", restype=ctypes.c_long)
    text = m._nsstring(" ")
    for kind in (10, 11):  # key down, then key up
        event = m._send(
            objc.objc_getClass(b"NSEvent"),
            "keyEventWithType:location:modifierFlags:timestamp:windowNumber:context:characters:"
            "charactersIgnoringModifiers:isARepeat:keyCode:",
            kind, Point(0, 0), 0, 0.0, number, None, text, text, False, 49,
            argtypes=(ul, Point, ul, ctypes.c_double, ctypes.c_long, vp, vp, vp, ctypes.c_bool,
                      ctypes.c_ushort))
        m._send(app, "sendEvent:", vp(event), restype=None, argtypes=(vp,))
    fake_env.pump(lambda: False, timeout=0.3)


def _ax_press(element):
    """VO+Space on ``element``: VoiceOver's own way to tick a check box."""
    import ctypes
    from thechatplace.ui import mac_a11y as m
    m._send(element, "accessibilityPerformAction:", ctypes.c_void_p(m._nsstring("AXPress")),
            restype=None, argtypes=(ctypes.c_void_p,))
    fake_env.pump(lambda: False, timeout=0.3)


def _filter_dialog():
    """Filter Sessions over one chat, Copilot cleared, shown and active, with
    the AI list focused; (owner, dialog, AI list control)."""
    from thechatplace import session_filter as sf
    from thechatplace.sessions import DESKTOP, SessionInfo
    from thechatplace.ui.filter_dialog import SessionFilterDialog
    # A Claude chat and a Copilot one, so ticking or clearing either AI changes the count.
    chats = [SessionInfo(source=DESKTOP, key="a", title="a", cwd="/r", cli_session_id="a"),
             SessionInfo(source="command_line", key="c", title="c", cwd="/r",
                         cli_session_id="c", provider="copilot")]
    owner = wx.Frame(None)
    dialog = SessionFilterDialog(owner, sf.DEFAULT.with_cleared(sf.AI, {"copilot"}),
                                 sf.Context(chats, []))
    _activate(dialog)
    fake_env.pump(lambda: False, timeout=0.3)
    ai = dialog.lists[sf.AI].control
    ai.SetFocus()
    return owner, dialog, ai


def test_filter_sessions_checked_lists_are_named_and_their_rows_checked_for_voiceover(active):
    """Every list named, and each row's checked state exposed, read through the
    AX API as VoiceOver reads it (#548). Every list is also reached in the
    surface walk (ui_probe's filter-sessions)."""
    from thechatplace import session_filter as sf
    from thechatplace.ui import mac_a11y
    owner, dialog, ai = _filter_dialog()
    try:
        for category in sf.CATEGORIES:
            control = dialog.lists[category.id].control
            assert mac_a11y.get_label(control) == category.name, category.name
        element = _landed(None)
        assert element and element["role"] not in _NOWHERE, element
        assert element["name"] == "AI" or element["role"] in ("AXRow", "AXCell", "AXCheckBox"), (
            "VoiceOver isn't on the AI list", element)
        rows = [_row_check(ai, i) for i in range(3)]
        assert [(check, text) for check, text, _e, _dump in rows] == [
            (1, "Claude"), (1, "Codex"), (0, "GitHub Copilot")], [r[3] for r in rows]
    finally:
        dialog.Destroy()
        owner.Destroy()


def test_filter_sessions_vo_space_ticks_a_row(active):
    """VO+Space, VoiceOver's own way to tick a check box (AXPress on the row's
    check box), ticks it, VoiceOver sees it, and the dialog's count does too."""
    from thechatplace import session_filter as sf
    owner, dialog, ai = _filter_dialog()
    try:
        _check, _text, copilot_box, dump = _row_check(ai, 2)
        assert copilot_box is not None, ("no check box for VO+Space", dump)
        count_before = dialog.count.GetValue()
        _ax_press(copilot_box)
        after, _text, _e, dump = _row_check(ai, 2)
        assert after == 1, ("VoiceOver doesn't see VO+Space's change", dump)
        assert dialog.lists[sf.AI].is_checked(2), ("wx didn't see VO+Space's change", dump)
        assert dialog.count.GetValue() != count_before, "the dialog's count didn't follow VO+Space"
    finally:
        dialog.Destroy()
        owner.Destroy()


def test_filter_sessions_space_ticks_a_row(active):
    """Space on the selected row, as the keyboard sends it, ticks or clears it,
    as it does on Windows and Linux (#548)."""
    from thechatplace import session_filter as sf
    owner, dialog, ai = _filter_dialog()
    try:
        count_before = dialog.count.GetValue()
        _press_space(ai)
        after, _text, _e, dump = _row_check(ai, 0)
        assert dialog.lists[sf.AI].is_checked(0) is False, ("Space didn't change the check", dump)
        assert after == 0, ("VoiceOver doesn't see Space's change", dump)
        assert dialog.count.GetValue() != count_before, "the dialog didn't see Space's change"
        # And back: once per press, never twice.
        _press_space(ai)
        after, _text, _e, dump = _row_check(ai, 0)
        assert dialog.lists[sf.AI].is_checked(0) is True and after == 1, (
            "a second Space didn't tick it again", dump)
        assert dialog.count.GetValue() == count_before
    finally:
        dialog.Destroy()
        owner.Destroy()
