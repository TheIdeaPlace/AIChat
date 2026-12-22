"""Layout checks that need no pictures (#155): every surface the visual
probe photographs, opened the same way on a hidden window, with no text
cut off, no controls on top of each other and nothing outside the window.

The surfaces and the measuring are the probe's (``tools/ui_probe.py``), so
what fails here is what the probe flags in its pictures. A failure names the
control and the problem; ``tools/ui_probe_vm.ps1`` in the test VM shows what
it looks like.

Problems already filed are listed in ``KNOWN`` with their issue. Each
surface's test expects exactly its known problems: a new one fails, and so
does a known one that has gone, so its entry is removed when the issue is
fixed. Windows only: what's cut off depends on the controls' and fonts'
sizes, and the probe's baseline is Windows.
"""
import ctypes
import re
import sys
from pathlib import Path

import pytest

wx = pytest.importorskip("wx")

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))

import fake_env  # noqa: E402
import ui_probe  # noqa: E402
from markers import windows_layout  # noqa: E402
from thechatplace.ui.a11y import WX_PANEL_TEXT  # noqa: E402

pytestmark = windows_layout

#: surface -> [(pattern matching one problem, issue)]. Each pattern names
#: the problem it excuses, so it can't hide another on the same control.
KNOWN = {}


def _problems(window) -> list:
    window.Layout()
    info = ui_probe.describe(window)
    return ([f"{c['class']} {c['label'] or c['name']!r}: {p}"
             for c in info["controls"] for p in c["problems"]] + _panels_named_by_wx(window)
            + _number_boxes_framed_wrongly(window))


def _number_boxes_framed_wrongly(window) -> list:
    """Number boxes whose edit box isn't framed as a Windows dialog's is
    (#118): JAWS read the end of a number again in one without the sunken
    edge, and one with wx's border too has two frames. Every surface is
    looked through, so a new number box can't be missed."""
    from native_dialog import number_box_frame_problem
    found = []
    for child in window.GetChildren():
        if child.IsTopLevel():
            continue
        if isinstance(child, wx.SpinCtrl):
            problem = number_box_frame_problem(child.GetHandle())
            if problem:
                found.append(f"SpinCtrl {child.GetName()!r}: {problem}")
        found += _number_boxes_framed_wrongly(child)
    return found


def _panels_named_by_wx(window) -> list:
    """Panels and scrolling areas with a name nobody gave them (#829): wx's
    "panel", where no named control is inside to have it taken away, or a
    label's. In a dialog, Windows names a window with no text from the label
    before it, past any hidden control and any shown one that isn't a Tab
    stop. So Windows is asked, rather than its rule written out again."""
    found = []
    for child in window.GetChildren():
        if child.IsTopLevel():
            continue
        if isinstance(child, wx.Panel):
            name, text = _msaa_name(child), child.GetLabel()
            if name and (name != text or text == WX_PANEL_TEXT):
                found.append(f"{type(child).__name__}: Windows names it {name!r}")
        found += _panels_named_by_wx(child)
    return found


def _msaa_name(window) -> str:
    """``window``'s name, as Windows gives it to a screen reader."""
    from comtypes.client import GetModule
    oleacc = GetModule("oleacc.dll")
    accessible = ctypes.POINTER(oleacc.IAccessible)()
    assert ctypes.oledll.oleacc.AccessibleObjectFromWindow(
        ctypes.c_void_p(window.GetHandle()), ctypes.c_uint(0xFFFFFFFC),  # OBJID_CLIENT
        ctypes.byref(oleacc.IAccessible._iid_), ctypes.byref(accessible)) == 0
    return accessible.accName(0) or ""


def test_a_panel_windows_names_is_found(app):
    """The check itself, against Windows' rule: a label names the panel after
    it even with a hidden box between them; a shown one stops it."""
    def found(*between):
        dialog = wx.Dialog(None, title="Panels probe")
        try:
            wx.StaticText(dialog, label="Before:")
            for shown in between:
                wx.TextCtrl(dialog).Show(shown)
            wx.Panel(dialog).SetLabel("")
            return _panels_named_by_wx(dialog)
        finally:
            dialog.Destroy()
    named = ["Panel: Windows names it 'Before:'"]
    assert found() == named
    assert found(False) == named
    assert found(True) == []
    dialog = wx.Dialog(None, title="Panels probe")
    try:
        wx.Panel(dialog)
        assert _panels_named_by_wx(dialog) == ["Panel: Windows names it 'panel'"]
    finally:
        dialog.Destroy()


def test_a_list_whose_rows_must_fit_is_found_cutting_one_off(app):
    """The check itself: a row wider than its list is found, only in a list
    marked rows_must_fit, and not once the list is wide enough."""
    def cut(dialog):
        return [p for p in _problems(dialog) if "row cut off" in p]
    dialog = wx.Dialog(None, title="Rows probe", size=(800, 400))
    try:
        rows = wx.ListBox(dialog, pos=(0, 0), size=(120, 100),
                          choices=["A row much too long to fit in a list this narrow"])
        # A dialog's only child is stretched to fill it, so a second control
        # keeps the list at the narrow size the check has to catch.
        wx.StaticText(dialog, label="x", pos=(400, 0))
        assert cut(dialog) == []
        rows.rows_must_fit = True
        assert ui_probe.widest_row(rows) > rows.GetClientSize().width
        assert len(cut(dialog)) == 1, _problems(dialog)
        rows.SetClientSize(ui_probe.widest_row(rows) + 2, 80)
        assert cut(dialog) == []
    finally:
        dialog.Destroy()


def _check(name, found):
    """``found`` is exactly the surface's known problems, each seen once or
    more (a pattern can match a control on several surfaces' windows)."""
    known = KNOWN.get(name, [])
    new = [p for p in found if not any(re.search(pattern, p) for pattern, _ in known)]
    gone = [f"{pattern} (#{issue})" for pattern, issue in known
            if not any(re.search(pattern, p) for p in found)]
    assert new == [], f"{name}: new layout problems"
    assert gone == [], f"{name}: fixed? remove these from KNOWN and close their issues"


@pytest.mark.parametrize("name", list(ui_probe.SURFACES))
def test_each_surface_lays_out_cleanly(name, app, tmp_path, monkeypatch):
    kind, function, _about = ui_probe.SURFACES[name]
    measured = []

    def measure(dialog):
        # A dialog's own background loading (From GitHub's list) lands first.
        fake_env.pump(lambda: False, timeout=0.3)
        measured.append(_problems(dialog))
        return wx.ID_CANCEL
    # Native common dialogs override ShowModal rather than inheriting the
    # patched wx.Dialog method. Intercept each one or CI opens a real modal.
    # Native message boxes bypass wx.Dialog's interception and hang the
    # capture loop. They are OS controls, not app-defined probe surfaces.
    def native_message_box(_dialog):
        pytest.fail("Native wx.MessageDialog must not be a probe surface")
    monkeypatch.setattr(wx.MessageDialog, "ShowModal", native_message_box)
    for cls in (wx.Dialog, wx.TextEntryDialog, wx.SingleChoiceDialog):
        monkeypatch.setattr(cls, "ShowModal", measure)
    empty = name in ui_probe.EMPTY_WORLD
    env = ui_probe.build_world(tmp_path, monkeypatch.setattr, empty=empty, formatted_view=False)
    frame = ui_probe.build_frame(env, empty=empty)
    frame.SetSize(ui_probe.DEFAULT_SIZE)
    try:
        if kind == "window":
            function(frame, env)
            measured.append(_problems(frame))
        else:
            function(frame, env)()
            assert fake_env.pump(lambda: measured, timeout=10), f"{name} opened no dialog"
    finally:
        ui_probe.close_frame(frame)
    _check(name, measured[0])


def test_the_form_surface_shows_wrapping_without_a_scroll_bar(app, tmp_path, monkeypatch):
    """Its picture is the only one of a form's long words wrapping (#468), and
    a scroll bar would leave some of them out of it."""
    seen = {}

    def measure(dialog):
        dialog.Layout()
        panel = dialog.form_panel
        seen["room"] = panel.GetClientSize().height
        seen["needs"] = panel.GetSizer().GetMinSize().height
        words = [child.GetLabel() for child in panel.GetChildren()
                 if child.GetClassName() in ("wxStaticText", "wxCheckBox")]
        seen["wrapped"] = [text for text in words if "\n" in text]
        return wx.ID_CANCEL
    monkeypatch.setattr(wx.Dialog, "ShowModal", measure)
    env = ui_probe.build_world(tmp_path, monkeypatch.setattr, formatted_view=False)
    frame = ui_probe.build_frame(env)
    frame.SetSize(ui_probe.DEFAULT_SIZE)
    try:
        ui_probe.SURFACES["elicitation-form"][1](frame, env)()
        assert fake_env.pump(lambda: seen, timeout=10)
    finally:
        ui_probe.close_frame(frame)
    assert seen["needs"] <= seen["room"]
    # The description, the check box's title and the long option.
    assert len(seen["wrapped"]) == 3, seen["wrapped"]


def test_a_long_session_title_fits_the_heading(app, tmp_path, monkeypatch):
    """Not one of the probe's pictures: the long-titled session loaded. Its
    heading and messages label used to be single lines that ran off the
    window (#176)."""
    env = ui_probe.build_world(tmp_path, monkeypatch.setattr, formatted_view=False)
    frame = ui_probe.build_frame(env)
    frame.SetSize(ui_probe.DEFAULT_SIZE)
    try:
        ui_probe._open(frame, "A session whose title")
        found = _problems(frame)
    finally:
        ui_probe.close_frame(frame)
    # The heading wraps and the messages label ends in "..." (#176), so
    # nothing here runs off the window.
    with pytest.MonkeyPatch.context() as patch:
        patch.setitem(KNOWN, "long-title", [])
        _check("long-title", found)


def test_status_bar_buttons_are_as_tall_as_their_text(app, tmp_path, monkeypatch):
    """#175: the buttons were 16 pixels in a bar whose text needs 23, which
    cut the bottoms off letters such as y ("needs vou")."""
    env = ui_probe.build_world(tmp_path, monkeypatch.setattr, formatted_view=False)
    frame = ui_probe.build_frame(env)
    frame.SetSize(ui_probe.DEFAULT_SIZE)
    try:
        frame.status_parts.set("context", "Context 42% full")
        frame.status_parts.set("update", "Update 0.2.0 ready")
        for key in ("context", "needs_you", "update"):
            button = frame.status_parts.get(key)
            assert button.IsShown()
            assert button.GetSize().height >= button.GetBestSize().height, key
    finally:
        ui_probe.close_frame(frame)


@pytest.mark.parametrize("size", [(1000, 720), (800, 600), (640, 480)])
def test_the_split_stays_put_whatever_is_loaded(app, tmp_path, monkeypatch, size):
    """#179: the session list was 378 pixels wide with an own session and
    268 while a turn ran, because the turn status beside the buttons set the
    right column's width."""
    widths = {}
    for name in ("main-own", "main-own-working", "main-desktop", "main-activity",
                 "main-attachments"):
        env = ui_probe.build_world(tmp_path / name, monkeypatch.setattr, formatted_view=False)
        frame = ui_probe.build_frame(env)
        frame.SetSize(size)
        try:
            ui_probe.SURFACES[name][1](frame, env)
            frame.Layout()
            widths[name] = frame.session_list.GetSize().width
        finally:
            ui_probe.close_frame(frame)
    assert len(set(widths.values())) == 1, widths


def test_the_turn_status_fits_its_line_and_the_status_bar_has_it_whole(app, tmp_path, monkeypatch):
    """Not the regression test for #179 (the split test above is): this
    checks the status's own line is wide enough to read at the usual size."""
    env = ui_probe.build_world(tmp_path, monkeypatch.setattr, formatted_view=False)
    frame = ui_probe.build_frame(env)
    frame.SetSize(ui_probe.DEFAULT_SIZE)
    try:
        ui_probe.s_main_own_working(frame, env)
        frame.Layout()
        label = frame.turn_status.GetLabel()
        assert label.startswith("1 message queued. Claude is working (")
        # On its own line, wide enough to show it all at the usual size.
        assert frame.turn_status.GetSize().width >= frame.turn_status.GetTextExtent(label).width
        # The status bar's session part says it whole too.
        assert label in frame.status_session.latest()
    finally:
        ui_probe.close_frame(frame)


def _inspect_dialog(name, tmp_path, monkeypatch, inspect):
    """Open the probe's dialog surface ``name`` hidden and give it to
    ``inspect`` while it's up."""
    _kind, function, _about = ui_probe.SURFACES[name]
    done = []

    def show(dialog):
        fake_env.pump(lambda: False, timeout=0.3)
        dialog.Layout()
        inspect(dialog)
        done.append(True)
        return wx.ID_CANCEL
    monkeypatch.setattr(wx.Dialog, "ShowModal", show)
    env = ui_probe.build_world(tmp_path, monkeypatch.setattr, formatted_view=False)
    frame = ui_probe.build_frame(env)
    frame.SetSize(ui_probe.DEFAULT_SIZE)
    try:
        function(frame, env)()
        assert fake_env.pump(lambda: done, timeout=10), f"{name} opened no dialog"
    finally:
        ui_probe.close_frame(frame)


def test_every_column_name_fits_its_list_in_session_list_columns(app, tmp_path, monkeypatch):
    """#289: a list box has no sideways scroll bar, and "Kind (desktop app,
    Cowork, terminal or The Chat Place)" ran past the Shown list's edge."""
    from thechatplace.sessions import FIELD_NAMES

    def inspect(dialog):
        scroll = wx.SystemSettings.GetMetric(wx.SYS_VSCROLL_X, dialog)
        for box in (dialog.available, dialog.shown):
            room = box.GetClientSize().width - scroll
            for name in FIELD_NAMES.values():
                assert box.GetTextExtent(name).width < room, (box.GetName(), name)
    _inspect_dialog("session-columns", tmp_path, monkeypatch, inspect)


@pytest.mark.parametrize("name", ["links", "lists-commands"])
def test_the_lists_pages_line_up_with_kinds_and_close(name, app, tmp_path, monkeypatch):
    """#288: each page's buttons ended 14 pixels left of Close, and its
    controls sat 8 pixels further in than Kinds."""
    def inspect(dialog):
        def edges(window):
            rect = window.GetScreenRect()
            return rect.x, rect.x + rect.width
        close = dialog.FindWindowById(wx.ID_CANCEL)
        page = dialog.current()
        kinds_left, kinds_right = edges(dialog.kinds)
        assert edges(page.copy_btn if page.markdown_btn is None else page.markdown_btn)[1] \
            == edges(close)[1]
        assert edges(page.filter) == (kinds_left, kinds_right)
        assert edges(page.list) == (kinds_left, kinds_right)
    _inspect_dialog(name, tmp_path, monkeypatch, inspect)


def test_an_interrupted_codex_chat_says_its_problem_with_one_full_stop(app, tmp_path, monkeypatch):
    """#291: the heading read "reconnect.. Codex chat." because
    the problem ends in a full stop and the heading adds its own."""
    env = ui_probe.build_world(tmp_path, monkeypatch.setattr, formatted_view=False)
    frame = ui_probe.build_frame(env)
    frame.SetSize(ui_probe.DEFAULT_SIZE)
    try:
        ui_probe.s_main_codex_interrupted(frame, env)
        frame._update_heading()
        heading = frame.session_heading.GetLabel()
        assert "Use Stop to reconnect. Codex chat" in heading
        for text in (heading, frame.messages_label.GetLabel(), frame.status_session.latest(),
                     frame.session_list.GetString(frame.session_list.GetSelection())):
            assert ".." not in text and "., " not in text and ".," not in text, text
    finally:
        ui_probe.close_frame(frame)
