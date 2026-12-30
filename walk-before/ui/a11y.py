"""Screen reader naming helpers (from Image Description Toolkit's chat app)."""
from __future__ import annotations

import re
from contextlib import contextmanager

import wx

from .. import platform_paths
from . import default_button, gtk_a11y, mac_a11y


def set_row_text(listbox, row: int, text: str) -> None:
    """Row ``row`` of ``listbox`` rewritten as ``text``, every list's one way
    of doing it. On Windows, wx rewrites a list box's row by deleting it and
    inserting it again; with the last row selected, deleting a row above it
    leaves the list one row short for a moment, and Windows pulls the caret
    (its focus) back onto the row above, where it stayed while the selection
    didn't. Measured in the test VM and on CI: only with the last row
    selected, whatever row above is rewritten (bld02's acceptance test heard
    the row above read on Express's last row, and Enter act on the last).
    Selecting the row again would put the caret back (``select_row``), but
    here it's never let move, so there's no focus change to be read: for that
    one case a blank row is added after the last while the row is rewritten,
    and taken away again, so the selected row is never the last one. Any
    other control, or any other system, just has its text set."""
    last = (wx.Platform == "__WXMSW__" and isinstance(listbox, wx.ListBox)
            and row < listbox.GetSelection() == listbox.GetCount() - 1)
    if isinstance(listbox, wx.ListBox) and row == listbox.GetSelection():
        # wx selects a rewritten selected row again, which reports focus on
        # it: nothing more to report for its new place (``delete_rows``).
        listbox._hub_row_moved = None
    if not last:
        listbox.SetString(row, text)
        return
    listbox.Freeze()
    try:
        spare = listbox.Append("")
        listbox.SetString(row, text)
        listbox.Delete(spare)
    finally:
        listbox.Thaw()


def delete_rows(listbox, rows) -> None:
    """``rows`` taken out of ``listbox``, with Windows' caret kept on the
    selected row, so the focus never moves to another row; your row is
    reported once at its new place (last paragraph). A row deleted above yours leaves the caret on the row
    below it (``select_row``); selecting yours again puts it right but sends
    a focus event. With yours the last row, Windows keeps the caret on it. So
    the rows below yours come out first, then the ones above go, and the ones
    below go back: Windows says rows went and came, never that the focus
    moved. Measured on a focused list on CI, events and Down included
    (``test_a_row_gone_from_above_sends_one_focus_event_for_its_new_place``).
    Windows' own list view sends no focus event either when a row above the
    focused one goes (measured once, on a throwaway CI branch, #741); but
    see the last paragraph.

    For lists without client data: the rows below yours come back as their
    text alone.

    If the selected row itself goes, or on another system, the rows are just
    deleted, and the caller selects (``select_row``).

    Rows gone from above yours give your row a new number, its child id in
    MSAA, with no event to say so: NVDA kept the old one, and its say-line
    read the row now there, the one below yours (0.6.7 bld01's acceptance
    test, #822). So focus is reported again on your row at its new number,
    once, by the ``select_row`` every caller makes after its other row
    writes (``_focus_row_again``): reported here, before your own row is
    rewritten in the same refresh, it would be read twice, once perhaps with
    the old text. If your row is rewritten (``set_row_text``), wx selects it
    again, which reports focus itself, so nothing more is reported. So a
    caller must call ``select_row`` on your row once its writes are done."""
    going = set(rows)
    listbox._hub_row_moved = None  # nothing owed from an earlier call
    on = listbox.GetSelection()
    last = listbox.GetCount() - 1
    windows = wx.Platform == "__WXMSW__" and isinstance(listbox, wx.ListBox)
    above = sum(1 for r in going if r < on) if on != wx.NOT_FOUND and on not in going else 0
    if not windows or on in (wx.NOT_FOUND, last) or on in going or not above:
        for row in sorted(going, reverse=True):
            listbox.Delete(row)
        if windows and above:
            listbox._hub_row_moved = on - above  # yours was the last row
        return
    below = [listbox.GetString(row) for row in range(on + 1, last + 1) if row not in going]
    top = listbox.GetTopItem()
    listbox.Freeze()
    try:
        for row in range(last, on, -1):
            listbox.Delete(row)
        for row in sorted((r for r in going if r < on), reverse=True):
            listbox.Delete(row)
        if below:
            listbox.Append(below)
        # The same rows in sight as before, less any gone from above them; the
        # last row when all of those have gone (past it, wx raises).
        first = top - sum(1 for r in going if r < top)
        listbox.SetFirstItem(min(max(0, first), listbox.GetCount() - 1))
    finally:
        listbox.Thaw()
    listbox._hub_row_moved = on - above


def _focus_row_again(listbox, row: int) -> None:
    """Focus reported on ``row`` of a focused Windows list box, whose number
    has just changed under the caret (``delete_rows``): EVENT_OBJECT_FOCUS
    for its new child id, as MSAA asks when the focused object changes, and
    the list's accFocus answering that child until the focus leaves the
    list (``ListAccessible.focus_row``). Only when the caret is on ``row``,
    as it is after ``delete_rows``: never focus reported where it isn't."""
    if wx.Window.FindFocus() is not listbox or listbox.GetSelection() != row:
        return
    if platform_paths.list_box_caret(listbox.GetHandle()) not in (None, row):
        return
    accessible = getattr(listbox, "_hub_accessible", None)
    if isinstance(accessible, ListAccessible):
        accessible.focus_row(row + 1)
    try:
        wx.Accessible.NotifyEvent(wx.ACC_EVENT_OBJECT_FOCUS, listbox, wx.OBJID_CLIENT, row + 1)
    except (NotImplementedError, AttributeError):
        pass


def set_rows(listbox, lines, row: int) -> None:
    """``listbox`` made ``lines``, all at once, with ``row`` selected, once:
    every list's way of writing all its rows. On a focused Windows list box
    that tells a screen reader of the new rows and of focus and selection on
    ``row``, and nothing else: no focus on the first row first, whichever
    row it is and whatever was there before (measured on CI,
    ``test_set_rows_tells_of_one_row``). Selecting one row and then another,
    as some lists did (a subagent's conversation on Ctrl+T, #828), is two
    focus changes, each read.

    What this can't help: a focus event sent for a row a moment before its
    text changes may be read by the screen reader after, as the new text
    ("not selected", if that row isn't the one selected now). That's what
    focusing a "Loading..." row that's replaced at once does."""
    listbox.Set(list(lines))
    if lines:
        listbox.SetSelection(row)


#: Room a list box's row takes beyond its text, at 96 DPI: Windows' text
#: margin and the focus rectangle on both sides.
ROW_MARGIN = 8


def widest_row(listbox) -> int:
    """How wide ``listbox``'s inside (its client area) has to be to show every
    row whole. Measured row by row: wx's best size for a list box doesn't
    always go by its rows (seen in tests/test_layout.py)."""
    widths = [listbox.GetTextExtent(listbox.GetString(i)).width
              for i in range(listbox.GetCount())]
    return max(widths, default=0) + listbox.FromDIP(ROW_MARGIN)


@contextmanager
def unheard(listbox):
    """No focus or selection report for what's selected or rewritten in here
    while ``listbox`` doesn't have the focus: Windows' list box reports it all
    the same (#933), and no other system's does. With the focus, reported as
    ever."""
    if wx.Platform != "__WXMSW__" or wx.Window.FindFocus() is listbox:
        yield
        return
    with platform_paths.list_box_unheard(listbox.GetHandle()):
        yield


def select_row(listbox, row: int) -> bool:
    """``row`` selected, with Windows' caret (its focus, what a screen reader
    reads) on it too, and nothing done if both already are: selecting a row
    again can be read twice. For after rows are deleted or added: deleting a
    row above the selected one, or adding one, moves Windows' selection with
    its row but leaves the caret where it was, on a neighbour, so GetSelection
    alone says all is well. Selecting the same row again puts the caret back;
    LB_SETCARETINDEX does nothing to a single-selection list box. All measured
    on CI (``test_select_row_puts_windows_caret_back``). GTK and a Mac have no
    such caret: there only the selection is looked at (#634).

    After ``delete_rows`` gave your row a new number, with nothing else
    reporting focus on it since, focus is reported on it here, once.

    True if the row was selected now (and Windows told screen readers so),
    False if it already was."""
    moved = getattr(listbox, "_hub_row_moved", None)
    listbox._hub_row_moved = None
    if listbox.GetSelection() == row:
        caret = (platform_paths.list_box_caret(listbox.GetHandle())
                 if isinstance(listbox, wx.ListBox) else None)
        if caret is None or caret == row:
            if moved == row:
                _focus_row_again(listbox, row)
            return False
    listbox.SetSelection(row)
    return True


class _NamedAccessible(wx.Accessible):
    """Give a text control a name that reaches MSAA.

    childId 0 is the control itself; children (list items) defer to wx so a
    screen reader reads the item, not the control's label, on every arrow.
    """

    def __init__(self, window: wx.Window, label: str):
        super().__init__(window)
        self._label = label

    def set_label(self, label: str) -> None:
        self._label = label

    def GetName(self, childId):
        if childId:
            return (wx.ACC_NOT_IMPLEMENTED, "")
        return (wx.ACC_OK, self._label)


class _DescribedAccessible(wx.Accessible):
    """A description for a button; the rest is Windows' own."""

    def __init__(self, window: wx.Window, text: str):
        super().__init__(window)
        self.text = text

    def GetDescription(self, childId):
        if childId or not self.text:
            return (wx.ACC_NOT_IMPLEMENTED, "")
        return (wx.ACC_OK, self.text)


def describe_button(button: wx.Button, text: str) -> None:
    """What ``button`` does with this very request, read after its name, which
    stays its label (#941): MSAA's description, VoiceOver's help, Orca's
    description, and a tooltip."""
    button.SetToolTip(text)  # first: a Mac and GTK take their help from it
    mac_a11y.set_help(button, text)
    gtk_a11y.set_description(button, text)
    if wx.Platform != "__WXMSW__":
        return
    existing = getattr(button, "_hub_accessible", None)
    if isinstance(existing, _DescribedAccessible):
        existing.text = text
        return
    try:
        accessible = _DescribedAccessible(button, text)
        button.SetAccessible(accessible)
        button._hub_accessible = accessible  # keep it alive
    except (NotImplementedError, AttributeError):
        pass


class _TextBoxAccessible(_NamedAccessible):
    """A rich text box (typed in or read-only), or any read-only box of text:
    what Windows' own edit box says.

    - **Name**: its label, as for any box, never its text.
    - **Role, state and value** (bld12's acceptance test): editable text, read
      only when it is, and its text. What this accessible doesn't answer, wx
      asks Windows' stand-in accessible for the window, which knows a plain
      edit box but not the rich edit box (RICHEDIT50W) these are: it said
      "client", with no read-only state and no value, where Windows' own rich
      edit box says editable text, read only, and its text (checked in the test
      VM). The rich edit box's own accessible is never asked, as wx answers
      for the window itself. Its other answers (where it is, its parent, its
      keyboard focus) are the stand-in's, which are right.
    - **Keyboard shortcut**: its label's access key ("Alt+p" after "&Plan:"),
      as Windows' own box reports, never anything from its text: the stand-in
      took the "&" in a server's "Pick & choose" for an access key and
      reported "Alt+ " (#468). None when the label before it has no access key.

    Each answer is asked of the box each time, so one made editable, disabled
    or given new text says so. Nothing here changes with the caret or the text
    but the value, as in Windows' own box."""

    def GetKeyboardShortcut(self, childId):
        if childId:
            return (wx.ACC_NOT_IMPLEMENTED, "")
        box = self.GetWindow()
        return (wx.ACC_OK, label_shortcut(box) if box else "")

    def _box(self, childId):
        box = self.GetWindow() if not childId else None
        return box if isinstance(box, wx.TextCtrl) and box else None

    def GetRole(self, childId):
        if self._box(childId) is None:
            return (wx.ACC_NOT_IMPLEMENTED, wx.ROLE_NONE)
        return (wx.ACC_OK, wx.ROLE_SYSTEM_TEXT)

    def GetState(self, childId):
        box = self._box(childId)
        if box is None:
            return (wx.ACC_NOT_IMPLEMENTED, 0)
        return (wx.ACC_OK, text_box_state(box))

    def GetValue(self, childId):
        box = self._box(childId)
        if box is None:
            return (wx.ACC_NOT_IMPLEMENTED, "")
        # Lines as Windows' own box gives them: "\r" in a rich edit box, "\r\n"
        # in a plain one (checked in the VM). wx's GetValue has "\n".
        newline = "\r" if is_rich_box(box) else "\r\n"
        # A TypingBox's own text, as Windows' box has it: its GetValue gives
        # a line break for Shift+Enter's vertical tab (#841), which is only
        # for what the app reads, not for what a screen reader is given.
        raw = getattr(box, "raw_value", None)
        return (wx.ACC_OK, (raw() if callable(raw) else box.GetValue()).replace("\n", newline))


def text_box_state(box: wx.TextCtrl) -> int:
    """The MSAA state of a text box, as Windows gives its own: focusable (or
    unavailable when it's disabled), read only when it can't be typed in,
    focused when it has the keyboard, invisible when it isn't on screen."""
    state = wx.ACC_STATE_SYSTEM_FOCUSABLE if box.IsEnabled() else wx.ACC_STATE_SYSTEM_UNAVAILABLE
    if not box.IsEditable():
        state |= wx.ACC_STATE_SYSTEM_READONLY
    if wx.Window.FindFocus() is box:
        state |= wx.ACC_STATE_SYSTEM_FOCUSED
    if not box.IsShownOnScreen():
        state |= wx.ACC_STATE_SYSTEM_INVISIBLE
    return state


def is_read_only_box(control: wx.Window) -> bool:
    """A multi-line text box that can't be typed in: text to read, not a field."""
    return (isinstance(control, wx.TextCtrl) and control.IsMultiLine()
            and not control.IsEditable())


def is_rich_box(control: wx.Window) -> bool:
    """A rich edit text box (TE_RICH or TE_RICH2), which Windows' stand-in
    accessible doesn't know (``_TextBoxAccessible``)."""
    return (isinstance(control, wx.TextCtrl)
            and bool(control.GetWindowStyleFlag() & (wx.TE_RICH | wx.TE_RICH2)))


def access_key(label: str) -> str:
    """The access key in a label ("P" in "&Plan:"), or "" if it has none ("&&"
    is a plain "&")."""
    match = re.search(r"&([^&])", label.replace("&&", ""))
    return match.group(1) if match else ""


def label_shortcut(control: wx.Window) -> str:
    """The keyboard shortcut Windows gives a box from the label just before it
    ("Alt+p" for "&Plan:"), or "" if there's none."""
    try:
        before = control.GetPrevSibling()
    except (AttributeError, RuntimeError):
        return ""
    if not isinstance(before, wx.StaticText):
        return ""
    key = access_key(before.GetLabel())
    # In lower case, as Windows gives it ("Alt+p" for "&Plan:", checked in the VM).
    return f"Alt+{key.lower()}" if key else ""


def _spin_value_events_like_native(spin: wx.SpinCtrl) -> None:
    """A number box reports a value change only when its number changes, as
    Windows' own does (#118 acceptance).

    Each time focus leaves a wx.SpinCtrl on Windows, wx sets its value again
    (wxSpinCtrl::OnKillFocus, NormalizeValue, SetValue, UDM_SETPOS32), even
    when nothing changed, and its up-down reports a value change. A native
    up-down reports one only when its number changes. With this, the events
    for every move into and out of a box match a native dialog's
    (tests/test_number_box_events.py). It was first taken for what made JAWS
    say a lone "0"; that was the edit box's missing edge
    (``_spin_edit_like_a_dialogs``), which an early form of this happened to
    hide by never telling the box it had lost focus.

    wx's own handler still runs whenever there's something to put right: text
    that isn't the box's number (out of range, empty, a letter), or a typed
    number wx hasn't yet sent EVT_SPINCTRL for. Windows only; set up once.
    """
    if wx.Platform != "__WXMSW__" or getattr(spin, "_tcp_native_value_events", False):
        return
    spin._tcp_native_value_events = True
    reported = [spin.GetValue()]

    def on_spin(event) -> None:
        reported[0] = event.GetPosition()
        event.Skip()

    def on_set_focus(event) -> None:
        # What it holds as you arrive: a value set from code since counts as
        # known, so leaving doesn't set it again (#118 review).
        reported[0] = spin.GetValue()
        event.Skip()

    def on_kill_focus(event) -> None:
        value = spin.GetValue()
        if spin.GetTextValue() != str(value) or value != reported[0]:
            event.Skip()  # wx puts the text right and sends EVT_SPINCTRL, as before

            def settled() -> None:
                if spin:  # not if the dialog closed meanwhile
                    reported[0] = spin.GetValue()
            wx.CallAfter(settled)
            return
        # Otherwise wx would only set the same value again: its handler is
        # skipped. But the edit box still hears it lost focus, through its
        # own procedure, so it stops drawing its selection and caret as a
        # Windows edit box does (#118 acceptance: bld08 left every box it
        # passed through highlighted).
        gained = event.GetWindow()
        platform_paths.spin_edit_lost_focus(spin.GetHandle(),
                                            gained.GetHandle() if gained else 0)

    spin.Bind(wx.EVT_SPINCTRL, on_spin)
    spin.Bind(wx.EVT_SET_FOCUS, on_set_focus)
    spin.Bind(wx.EVT_KILL_FOCUS, on_kill_focus)


def number_box(parent: wx.Window, **kwargs) -> wx.SpinCtrl:
    """A wx.SpinCtrl whose edit box, on Windows, is framed as a dialog's edit
    box and the app's other text boxes are, once ``set_accessible_name`` has
    named it (#118). Make every number box with this.

    wx gives a number box's edit box a flat border the edit box draws itself.
    It isn't a style that can be taken off afterwards (Windows takes WS_BORDER
    out of the edit box's style as it's made), so with the sunken edge added
    the box had two frames, one inside the other. Made with no border of wx's,
    it has the edge alone. Other systems' boxes are made as before."""
    if wx.Platform == "__WXMSW__":
        style = kwargs.get("style", wx.SP_ARROW_KEYS)
        kwargs["style"] = (style & ~wx.BORDER_MASK) | wx.BORDER_NONE
    return wx.SpinCtrl(parent, **kwargs)


def _spin_edit_like_a_dialogs(spin: wx.SpinCtrl) -> None:
    """A number box's edit box has the sunken edge every edit box in a Windows
    dialog has (#118 acceptance of 0.6.7).

    wx makes it without the edge. JAWS loses track of the highlighted text of
    an edit box made that way: on Shift+Tab into a box whose number is longer
    than the last box's, it took the extra digits for newly highlighted text
    somewhere other than the focus and read them again, a lone "0" after
    "Chats Express shows at most", "10". Measured in a test VM: the
    accessibility events, the selection and the messages were the same as a
    native dialog's either way; a plain Win32 edit box and up-down made
    without the edge got the "0" too, and wx's own with the edge didn't. The
    box is made wider by what the frame takes, so its number has the room it
    had. Windows only; set up once.
    """
    if wx.Platform != "__WXMSW__" or getattr(spin, "_tcp_native_frame", False):
        return
    spin._tcp_native_frame = True
    grew = platform_paths.spin_edit_native_frame(spin.GetHandle())
    if grew:
        # The width is fixed here, as the box is named: a box whose range is
        # made wider afterwards would need this worked out again.
        best = spin.GetBestSize()
        spin.SetMinSize(wx.Size(best.width + grew, best.height))


def set_accessible_name(control: wx.Window, label: str, read_only_box: bool = False) -> None:
    """Name a control for JAWS and NVDA. ``read_only_box``: it's a read-only
    box of text; a multi-line text box made read-only is taken as one anyway.
    Enter in one presses the dialog's default button
    (``default_button.read_only_box_keys``), on every system. A read-only box
    and a rich text box report Windows' role, state, value and shortcut for an
    edit box (``_TextBoxAccessible``): the shortcut is the label's access key,
    never anything in the text.

    ``SetName`` doesn't reach MSAA. Text controls, check boxes and choice
    lists also get a wx.Accessible, so their name does. A list box on Windows
    gets a ``ListAccessible`` that leaves its name to Windows (from the label
    before it) but reads its row once and says when it's empty (#647, #648);
    ``set_list_items_accessible`` gives one a name of its own.

    On macOS neither reaches VoiceOver, so the name goes on the native view
    as well (``mac_a11y``), and on Linux on the GTK widget, for Orca
    (``gtk_a11y``).

    A number box (wx.SpinCtrl) on Windows is also made to tell a screen reader
    what Windows' own does and no more: its value changes
    (``_spin_value_events_like_native``) and its edit box's frame
    (``_spin_edit_like_a_dialogs``; make the box with ``number_box``).
    """
    control.SetName(label)
    mac_a11y.set_label(control, label)
    gtk_a11y.set_label(control, label)
    # On Linux, a list's label's access key goes to the list itself, not
    # the scroll pane around it (#786).
    gtk_a11y.focus_inside(control)
    _tie_label_before(control, label)
    _unname_panels_around(control)
    if mac_a11y.IS_MACOS and isinstance(control, wx.SpinCtrl):
        # On a Mac a number box is a text box and a stepper of wx's own, and
        # Tab stops on each: VoiceOver reads the part, so both are named.
        # The stepper was read as just "stepper" (#726). Windows' has no parts.
        for part in control.GetChildren():
            if isinstance(part, (wx.TextCtrl, wx.SpinButton)):
                set_accessible_name(part, label)
    if isinstance(control, wx.SpinCtrl):
        _spin_value_events_like_native(control)
        _spin_edit_like_a_dialogs(control)
    if isinstance(control, wx.ListBox):
        if wx.Platform == "__WXMSW__":
            _list_accessible(control)
        return
    # A combo box too (#154): Windows names one by the text in it, so the
    # Folder box was read as its path rather than as Folder. A check box or a
    # choice list named more fully than its visible label (#468): what a form
    # says about being required, or its description, was otherwise lost.
    if not isinstance(control, (wx.TextCtrl, wx.ComboBox, wx.CheckBox, wx.Choice)):
        return
    read_only_box = read_only_box or is_read_only_box(control)
    if read_only_box:
        default_button.read_only_box_keys(control)
    text_box = read_only_box or is_rich_box(control)
    existing = getattr(control, "_hub_accessible", None)
    if existing is not None:
        existing.set_label(label)
        return
    try:
        accessible = (_TextBoxAccessible if text_box else _NamedAccessible)(control, label)
        control.SetAccessible(accessible)
        control._hub_accessible = accessible  # keep it alive
    except (NotImplementedError, AttributeError):
        pass


class _PropertyPageAccessible(_NamedAccessible):
    """A tab's page, exposed as a Windows property sheet's page is: role
    property page, named as its tab. Everything else is Windows' own."""

    def GetRole(self, childId):
        if childId:
            return (wx.ACC_NOT_IMPLEMENTED, 0)
        return (wx.ACC_OK, wx.ROLE_SYSTEM_PROPERTYPAGE)


def make_property_page(page: wx.Window, title: str) -> None:
    """On Windows, ``page`` (a notebook's page) is a property page named
    ``title``, as each page of Windows' own tabbed dialogs is, so a screen
    reader says which tab is showing as focus enters it ("Settings dialog,
    tab control, Speech property page", #939). Named alone, as a plain
    window, it was silent: NVDA passed over a plain window's name.
    Its window text is the title too, never wx's "panel" (#829). Nothing
    elsewhere: a Mac's and GTK's tab views say their tab themselves."""
    if wx.Platform != "__WXMSW__":
        return
    page.SetLabel(title)
    try:
        accessible = _PropertyPageAccessible(page, title)
        page.SetAccessible(accessible)
        page._hub_accessible = accessible  # keep it alive
    except (NotImplementedError, AttributeError):
        pass


#: The text wx gives the window of a panel, or of a scrolling area, when the app
#: gives none: wx's own name for it, never anything meant to be read.
WX_PANEL_TEXT = "panel"


def _unname_panels_around(control: wx.Window) -> None:
    """The panels and scrolling areas ``control`` is in, with no name, as a
    container in a Windows dialog has none (#829). Each is only there to lay
    controls out, but wx makes its own name the window's text, and Windows
    takes a window's text for its name, in MSAA and UI Automation alike: the
    one around Your message was "panel", and JAWS said so. Its role is
    Windows' own for any plain window (client, or pane) and is left alone.

    Here, where every box is named, so no window has to remember it. Windows
    only: nothing has that text as its name on a Mac or Linux."""
    if wx.Platform != "__WXMSW__":
        return
    try:
        around = control.GetParent()
        while around is not None and not around.IsTopLevel():
            if isinstance(around, wx.Panel) and around.GetLabel() == WX_PANEL_TEXT:
                around.SetLabel("")
            around = around.GetParent()
    except (AttributeError, RuntimeError):
        return


def _msaa_name(control: wx.Window):
    """The name a screen reader gets for ``control`` through the accessible this module gave it,
    or None if it has none (Windows then names it from the label before it)."""
    accessible = getattr(control, "_hub_accessible", None)
    if accessible is None:
        return None
    try:
        status, name = accessible.GetName(0)
    except Exception:  # noqa: BLE001 - never break the screen reader
        return None
    return name if status == wx.ACC_OK and name else None


class _LabelAccessible(wx.Accessible):
    """A visible label whose name is its control's (#616); see ``tie_label``."""

    def __init__(self, label: wx.Window, control: wx.Window):
        super().__init__(label)
        self._control = control

    def GetName(self, childId):
        name = _msaa_name(self._control) if not childId and self._control else None
        if name:
            return (wx.ACC_OK, name)
        return (wx.ACC_NOT_IMPLEMENTED, "")


def tie_label(label: wx.StaticText, control: wx.Window) -> None:
    """Keep NVDA from reading ``label`` as loose dialog text when the dialog opens (#616).

    NVDA reads a dialog's static texts out when it opens, all as one block, except a text
    whose name is the same as that of the control straight after it (its label, NVDA
    decides). A control named here more fully than its label ("Volume" for "&Volume:", a list
    whose name has its count) breaks that match, so the label answers with the control's
    name, asked each time so it follows a name that changes. Create ``label`` just before
    ``control``: the match is with the next window in tab order. What it shows doesn't change.

    Windows only: VoiceOver and Orca don't read dialogs this way, and their names are left
    alone.
    """
    if wx.Platform != "__WXMSW__":
        return
    existing = getattr(label, "_hub_accessible", None)
    if isinstance(existing, _LabelAccessible):
        existing._control = control
        return
    try:
        accessible = _LabelAccessible(label, control)
        label.SetAccessible(accessible)
        label._hub_accessible = accessible  # keep it alive
    except (NotImplementedError, AttributeError):
        pass


def _words(text: str) -> str:
    return re.sub(r"[\W_]+", "", text.lower())


def is_label_for(text: str, name: str) -> bool:
    """Whether a visible label ``text`` ("&Volume:", "Sound events (3 of 23 ...):") says what a
    control's accessible ``name`` ("Volume", "Sound events, 3 of 23 ...") says, or begins it, so
    it is that control's label rather than a note before it. Not a label that says more than the
    name ("Role, such as Build the fix:" for "Role"): tied, its extra words would be lost."""
    label, full = _words(text.replace("&", "")), _words(name)
    return bool(label) and full.startswith(label)


def _tie_label_before(control: wx.Window, name: str) -> None:
    """``tie_label`` for the static text just before ``control``, when it is its label (#616).
    Every dialog that names its controls with ``set_accessible_name`` gets this, so NVDA doesn't
    read their labels out in a block as each dialog opens."""
    if wx.Platform != "__WXMSW__":
        return
    try:
        before = control.GetPrevSibling()
    except (AttributeError, RuntimeError):
        return
    if isinstance(before, wx.StaticText) and is_label_for(before.GetLabelText(), name):
        tie_label(before, control)


#: What a list reads while it has no rows, when it has no words of its own (#648).
EMPTY_LIST_TEXT = "No items"


class ListAccessible(wx.Accessible):
    """Every list box's accessible on Windows: one row read once, and an empty list read as
    empty (#616, #621, #647, #648).

    - **Focus** (#616, #647). Tabbing to a list box, Windows reports focus on the list, then on
      its row, and NVDA reads the row for each: on the first it asks the list which row has
      focus. While the list has focus, this says the list itself has it, which leaves the row
      to the second report, so it's read once.
    - **Empty** (#621, #648). An empty Windows list box still reports focus on its row 1, which
      doesn't exist, and says row 1 has focus when asked. Every question about that row
      failed, so NVDA read it as "unknown". While the list is empty, row 1 answers as a list
      item named ``empty_text``, with the list's own rectangle.
    - **Rows** (#11). ``item_text(index)``, when given, is the text a screen reader should read
      for that row, or None for the row's own text, as Image Description Toolkit's
      DescriptionListBox does.
    - **Name.** ``name()``, when given, is the list's own name (the messages list's says the
      session and its state). Without it Windows names the list from the label before it
      ("Session list:", with its Alt+L).

    Both callables are asked each time, so the answers follow the list as it changes.
    Everything else (child count, the rows' roles and states) is left to Windows.
    """

    def __init__(self, window: wx.Window, name=None, item_text=None,
                 empty_text: str = EMPTY_LIST_TEXT):
        super().__init__(window)
        self._name = name
        self._item_text = item_text
        self._empty_text = empty_text
        #: The list's description (``set_list_description``): a hint such as
        #: "Delete removes one", read after its name and role, never in it.
        self._description = ""
        #: The row (child id) focus was reported on again after its number
        #: changed (``focus_row``), or None.
        self._focus_child = None
        self._forgets = False

    def focus_row(self, child: int) -> None:
        """Focus has been reported on row ``child`` (1 up), whose number has
        just changed under the caret (``a11y._focus_row_again``): accFocus says
        that row from now, as it's the focused object, until the focus or the
        selection moves. Then it's the list again, as on arriving (#616)."""
        self._focus_child = child
        window = self.GetWindow()
        if window and not self._forgets:
            self._forgets = True
            window.Bind(wx.EVT_KILL_FOCUS, self._forget_row)

    def _forget_row(self, event) -> None:
        event.Skip()
        self._focus_child = None

    def GetDescription(self, childId):
        if not childId and self._description:
            return (wx.ACC_OK, self._description)
        return (wx.ACC_NOT_IMPLEMENTED, "")

    def _empty(self) -> bool:
        window = self.GetWindow()
        return bool(window) and window.GetCount() == 0

    def _has_focus(self) -> bool:
        window = self.GetWindow()
        return bool(window) and wx.Window.FindFocus() is window

    def _empty_row(self, childId) -> bool:
        return childId == 1 and self._empty()

    def GetName(self, childId):
        if not childId:
            if self._name is None:
                return (wx.ACC_NOT_IMPLEMENTED, "")
            return (wx.ACC_OK, self._name())
        if self._empty_row(childId):
            return (wx.ACC_OK, self._empty_text)
        try:
            # childId is 1-based for items.
            text = self._item_text(childId - 1) if self._item_text else None
        except Exception:  # noqa: BLE001 - never break the screen reader
            text = None
        if text:
            return (wx.ACC_OK, text)
        # The row's own text. The name must be a string even here: with None,
        # wxPython can't build the answer and the screen reader gets an error
        # (0x80010105) instead of the row, found reading it from another
        # process the way JAWS and NVDA do.
        return (wx.ACC_NOT_IMPLEMENTED, "")

    def GetRole(self, childId):
        if self._empty_row(childId):
            return (wx.ACC_OK, wx.ROLE_SYSTEM_LISTITEM)
        return (wx.ACC_NOT_IMPLEMENTED, wx.ROLE_NONE)

    def GetState(self, childId):
        if self._empty_row(childId):
            return (wx.ACC_OK, wx.ACC_STATE_SYSTEM_FOCUSED if self._has_focus() else 0)
        return (wx.ACC_NOT_IMPLEMENTED, 0)

    def GetLocation(self, elementId):
        """The empty row is where the list is, so a screen reader's "where is this" has an
        answer (Windows has none for a row that doesn't exist). Screen coordinates, as MSAA's
        accLocation wants."""
        if self._empty_row(elementId):
            return (wx.ACC_OK, self.GetWindow().GetScreenRect())
        return (wx.ACC_NOT_IMPLEMENTED, wx.Rect())

    def GetFocus(self):
        """The list itself while it has focus, not its row (see the class docstring).

        wxPython calls this with no arguments and takes (status, child id, child accessible),
        whatever its docstring says; the accessible itself is what wx gives as CHILDID_SELF.
        Checked through oleacc's accFocus in the test VM: 0 with focus, the row's id without.

        After focus was reported on a row again (``focus_row``), that row, while it's still the
        selected one and the list still has the focus."""
        if self._has_focus():
            child = self._focus_child
            window = self.GetWindow()
            if child is not None and window and window.GetSelection() + 1 == child:
                return (wx.ACC_OK, child, None)
            self._focus_child = None
            return (wx.ACC_OK, 0, self)
        self._focus_child = None
        return (wx.ACC_NOT_IMPLEMENTED, 0, None)


def _list_accessible(listbox: wx.ListBox):
    """``listbox``'s ListAccessible, made the first time it's asked for (None where wx has no
    accessibles). One per list, so the empty text, the name and the rows' text can each be set
    in any order without undoing the others."""
    existing = getattr(listbox, "_hub_accessible", None)
    if isinstance(existing, ListAccessible):
        return existing
    from .list_accessible import ListAccessible as ControlAccessible
    if isinstance(existing, ControlAccessible):
        # The one list control's list (#876): its name, description and empty
        # text are its ListState, set through AccessibleList. Replaced here,
        # its rows as objects (#800) and held-row names would be lost unheard.
        return None
    try:
        accessible = ListAccessible(listbox)
        listbox.SetAccessible(accessible)
    except (NotImplementedError, AttributeError):
        return None
    listbox._hub_accessible = accessible  # keep it alive
    return accessible


def set_list_description(listbox: wx.ListBox, text: str) -> None:
    """A description for ``listbox``, read after its name and role, so the
    name stays its label, as a native list's is (bld13's acceptance test): a
    hint ("Delete removes one"), or what a filter lets through ("Codex, needs
    you, 3 of 369", the session list's, #548), which the list itself can't
    say. Never the list's own count of rows or its current row: the screen
    reader says those. MSAA's accDescription on Windows, AXHelp on a Mac, the
    ATK description on Linux. Empty text clears it. On Linux it's never set
    to what it already is: ATK reports every set as a change, and Orca may
    say a change for the control you're on. ``set_list_state`` ends here too."""
    text = text or ""
    if gtk_a11y.IS_LINUX:
        if (gtk_a11y.get_description(listbox) or "") != text:
            gtk_a11y.set_description(listbox, text)
        return
    if mac_a11y.IS_MACOS:
        mac_a11y.set_help(listbox, text)
        return
    accessible = _list_accessible(listbox)
    if accessible is not None:
        accessible._description = text


def set_list_state(listbox: wx.ListBox, text: str, new_context: bool = False) -> None:
    """What ``listbox`` is showing just now ("working, on Opus"; "done") as
    its description (``set_list_description``), so its name stays its label
    and never changes under you (#870): on screen, in speech or on a braille
    display. It may change at any time, and nothing is told of the change: no
    event, nothing spoken. A screen reader can read it on arriving in the
    list, or when asked.

    On Linux ATK tells Orca of a new description itself, and Orca may say it
    for the control you're on, so there a change waits while the list has the
    focus, and is made as focus next arrives. ``new_context``: the list is
    now another chat's (its name changed too), so it's made at once even with
    you in the list: Go to Express and back, and a chat opened from Express,
    never move the focus, and the last chat's state would stay."""
    first = not hasattr(listbox, "_hub_list_state")
    listbox._hub_list_state = text
    if gtk_a11y.IS_LINUX:
        if first:
            def arriving(event):
                event.Skip()
                set_list_description(listbox, listbox._hub_list_state)
            listbox.Bind(wx.EVT_SET_FOCUS, arriving)
        if not new_context and wx.Window.FindFocus() is listbox:
            return
    set_list_description(listbox, text)


def list_state(listbox: wx.ListBox) -> str:
    """What ``set_list_state`` last gave ``listbox``."""
    return getattr(listbox, "_hub_list_state", "")


def set_empty_list_text(listbox: wx.ListBox, empty_text: str) -> None:
    """What a screen reader reads on ``listbox`` while it has no rows (#621, #648), in place of
    "No items". Windows only: the missing row is the Windows list box's."""
    if wx.Platform != "__WXMSW__":
        return
    accessible = _list_accessible(listbox)
    if accessible is not None:
        accessible._empty_text = empty_text


def announce_list_emptied(listbox: wx.ListBox) -> None:
    """Tell the screen reader that ``listbox``, which has focus, has just lost its last row
    (#649). Windows says nothing when that happens, so NVDA stayed on the row that had gone;
    this reports focus on the empty row, which reads as the list's empty text. Windows only."""
    if wx.Platform != "__WXMSW__" or not listbox or listbox.GetCount():
        return
    try:
        wx.Accessible.NotifyEvent(wx.ACC_EVENT_OBJECT_FOCUS, listbox, wx.OBJID_CLIENT, 1)
    except (NotImplementedError, AttributeError):
        pass


def set_list_items_accessible(listbox: wx.ListBox, name, item_text,
                              empty_text: str = "") -> None:
    """The list's name, ``name()``, and each row's text, ``item_text(index)`` (see
    ``ListAccessible``); ``empty_text``, if given, for ``set_empty_list_text``."""
    if gtk_a11y.IS_LINUX:
        _describe_rows(listbox, name, item_text)
        return
    if mac_a11y.IS_MACOS:
        _read_rows_on_mac(listbox, item_text)
        return
    accessible = _list_accessible(listbox)
    if accessible is None:
        return
    accessible._name = name
    accessible._item_text = item_text
    if empty_text:
        accessible._empty_text = empty_text


def _read_rows_on_mac(listbox: wx.ListBox, item_text) -> None:
    """macOS (#11): VoiceOver reads each row as ``item_text`` says, not as it's
    drawn: a held message row (#799) is read as it is now
    (see ``mac_a11y.set_row_text``). The list's name is ``set_accessible_name``'s."""
    if not mac_a11y.set_row_text(listbox, item_text):
        return

    def forget(event):
        if event.GetEventObject() is listbox:
            mac_a11y.set_row_text(listbox, None)
        event.Skip()
    listbox.Bind(wx.EVT_WINDOW_DESTROY, forget)


def _describe_rows(listbox: wx.ListBox, name, item_text) -> None:
    """Linux (#11): Orca reads a row's own text, then its description, so
    the row you're on gets the rest of what ``item_text`` says. Set as you
    arrive on it (selection or focus), before Orca asks; GTK makes a row's
    accessible only when it's needed, so doing every row ahead would make
    them all. ``refresh_list_item`` does it after the list changes, and
    keeps the list's own name, ``name()``, as it is now ("Prompts, 3")."""
    def describe(event=None):
        if event is not None:
            event.Skip()
        refresh_list_item(listbox)

    listbox._hub_list_name = name
    listbox._hub_item_text = item_text
    gtk_a11y.set_label(listbox, name())
    listbox.Bind(wx.EVT_LISTBOX, describe)
    listbox.Bind(wx.EVT_SET_FOCUS, describe)


def refresh_list_item(listbox: wx.ListBox) -> None:
    """The selected row's description, and the list's name, after the list
    or the row changed under it (Linux; nothing elsewhere)."""
    item_text = getattr(listbox, "_hub_item_text", None)
    if item_text is None or not listbox:
        return
    try:
        gtk_a11y.set_label(listbox, listbox._hub_list_name())
    except Exception:  # noqa: BLE001 - never break the screen reader
        pass
    index = listbox.GetSelection()
    if index == wx.NOT_FOUND:
        return
    try:
        full = item_text(index)
    except Exception:  # noqa: BLE001 - never break the screen reader
        full = None
    rest = gtk_a11y.rest_of(listbox.GetString(index), full) if full else ""
    gtk_a11y.set_row_description(listbox, index, rest)


def set_voiceover_menu(listbox: wx.ListBox, open_menu) -> None:
    """Open `listbox`'s context menu with VoiceOver's VO+Shift+M, which wx
    doesn't connect to EVT_CONTEXT_MENU on a Mac. ``open_menu()`` is called
    as for the Applications key, with no event, and after VoiceOver's request
    has been answered (see ``mac_a11y.set_show_menu``). Nothing elsewhere."""
    def open_if_alive():
        # The window can close between VO+Shift+M and this call, and a menu
        # for a deleted list would end in a RuntimeError.
        if listbox:
            open_menu()

    if not mac_a11y.set_show_menu(listbox, lambda: wx.CallAfter(open_if_alive)):
        return

    def forget(event):
        if event.GetEventObject() is listbox:
            mac_a11y.set_show_menu(listbox, None)
        event.Skip()
    listbox.Bind(wx.EVT_WINDOW_DESTROY, forget)
