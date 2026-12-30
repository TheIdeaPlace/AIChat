"""Name controls for Orca, which wx can't do on Linux, and make announcements
through Orca from the app's own window.

Measured with wxPython 4.2.3 / wxWidgets 3.2.7 (Debian 13) and Orca 48:
``SetName()`` reaches nothing native and ``SetAccessible()`` raises
``NotImplementedError`` (``wx.Accessible`` is Windows-only). wxGTK does link
a label to the control after it (``labelled-by``), but to the control's outer
widget. A ``wx.ListBox`` is a ``GtkScrolledWindow`` around a ``GtkTreeView``,
and a multi-line ``wx.TextCtrl`` one around a ``GtkTextView``; Orca lands on
the inner one, which had no name, so the session list was read as "table
with 0 rows 1 column". A control drawn by wx itself (the status bar's text
parts) was read as "panel".

So, as ``mac_a11y`` does for VoiceOver, the name goes on the native widget,
here through ATK (GTK 3's accessibility layer, which at-spi2 hands to Orca),
with ctypes rather than PyGObject, which isn't a dependency. The widget is
``GetGtkWidget()``, not ``GetHandle()``: on GTK that's an X window id, and
0 until the window is shown.

``announce`` sends text to Orca as an ATK notification (Orca 45.2 and later
present it). Orca only presents those from the active window, so the main
window uses it (for orca.py) only while The Chat Place is active.

A list row's accessible name doesn't help (#11): Orca 48 reads a row's
displayed text. It reads the row's description after it, so the messages
list's rows get the rest of the message there (``set_row_description``).
See dev-notes/linux-port.md.

This module doesn't import wx, so its logic can be tested anywhere, and
everything in it is a no-op off Linux or without GTK 3.
"""
from __future__ import annotations

import ctypes
import re
import sys

IS_LINUX = sys.platform.startswith("linux")

_libs = None  # (gtk, atk, gobject, glib), or False once loading has failed


class _GList(ctypes.Structure):
    """GLib's doubly linked list, as GTK hands back children and labels."""


_GList._fields_ = [("data", ctypes.c_void_p), ("next", ctypes.POINTER(_GList)),
                   ("prev", ctypes.POINTER(_GList))]


def _load():
    """GTK 3, ATK, GObject and GLib, or None. Loaded by soname, so a built
    app gets the copies wx already loaded."""
    global _libs
    if _libs is None:
        _libs = False
        if IS_LINUX:
            try:
                gtk = ctypes.CDLL("libgtk-3.so.0")
                atk = ctypes.CDLL("libatk-1.0.so.0")
                gobject = ctypes.CDLL("libgobject-2.0.so.0")
                glib = ctypes.CDLL("libglib-2.0.so.0")
            except OSError:
                return None
            vp, cp, i, b = ctypes.c_void_p, ctypes.c_char_p, ctypes.c_int, ctypes.c_bool
            gtk.gtk_widget_get_accessible.restype = vp
            gtk.gtk_widget_get_accessible.argtypes = [vp]
            gtk.gtk_scrolled_window_get_type.restype = ctypes.c_size_t
            gtk.gtk_bin_get_child.restype = vp
            gtk.gtk_bin_get_child.argtypes = [vp]
            gtk.gtk_container_get_type.restype = ctypes.c_size_t
            gtk.gtk_container_get_children.restype = vp
            gtk.gtk_container_get_children.argtypes = [vp]
            gtk.gtk_widget_grab_focus.argtypes = [vp]
            gtk.gtk_get_current_event.restype = vp
            gtk.gtk_get_current_event.argtypes = []
            gtk.gtk_menu_bar_get_type.restype = ctypes.c_size_t
            gobject.g_signal_connect_data.restype = ctypes.c_ulong
            gobject.g_signal_connect_data.argtypes = [vp, cp, vp, vp, vp, i]
            gtk.gtk_key_snooper_install.restype = ctypes.c_uint
            gtk.gtk_key_snooper_install.argtypes = [vp, vp]
            gtk.gtk_widget_get_toplevel.restype = vp
            gtk.gtk_widget_get_toplevel.argtypes = [vp]
            gtk.gtk_window_get_focus.restype = vp
            gtk.gtk_window_get_focus.argtypes = [vp]
            gtk.gtk_widget_is_ancestor.restype = i
            gtk.gtk_widget_is_ancestor.argtypes = [vp, vp]
            gtk.gtk_widget_list_mnemonic_labels.restype = vp
            gtk.gtk_widget_list_mnemonic_labels.argtypes = [vp]
            gtk.gtk_widget_remove_mnemonic_label.argtypes = [vp, vp]
            gtk.gtk_label_get_type.restype = ctypes.c_size_t
            gtk.gtk_widget_get_can_focus.restype = b
            gtk.gtk_widget_get_can_focus.argtypes = [vp]
            gtk.gtk_widget_set_can_focus.argtypes = [vp, b]
            gtk.gtk_label_get_mnemonic_widget.restype = vp
            gtk.gtk_label_get_mnemonic_widget.argtypes = [vp]
            glib.g_list_free.argtypes = [vp]
            gobject.g_type_check_instance_is_a.restype = b
            gobject.g_type_check_instance_is_a.argtypes = [vp, ctypes.c_size_t]
            gobject.g_signal_lookup.restype = ctypes.c_uint
            gobject.g_signal_lookup.argtypes = [cp, ctypes.c_size_t]
            atk.atk_object_set_name.argtypes = [vp, cp]
            atk.atk_object_set_description.argtypes = [vp, cp]
            atk.atk_object_get_description.restype = cp
            atk.atk_object_get_description.argtypes = [vp]
            atk.atk_object_get_name.restype = cp
            atk.atk_object_get_name.argtypes = [vp]
            atk.atk_object_set_role.argtypes = [vp, i]
            atk.atk_object_get_role.restype = i
            atk.atk_object_get_role.argtypes = [vp]
            atk.atk_role_for_name.restype = i
            atk.atk_role_for_name.argtypes = [cp]
            atk.atk_object_get_type.restype = ctypes.c_size_t
            atk.atk_table_ref_at.restype = vp
            atk.atk_table_ref_at.argtypes = [vp, i, i]
            atk.atk_table_get_type.restype = ctypes.c_size_t
            gobject.g_object_unref.argtypes = [vp]
            gtk.gtk_tree_view_get_type.restype = ctypes.c_size_t
            gtk.gtk_tree_view_get_cursor.restype = None
            gtk.gtk_tree_view_get_cursor.argtypes = [vp, ctypes.POINTER(vp), vp]
            gtk.gtk_tree_view_set_cursor.restype = None
            gtk.gtk_tree_view_set_cursor.argtypes = [vp, vp, vp, i]
            gtk.gtk_tree_path_new_from_string.restype = vp
            gtk.gtk_tree_path_new_from_string.argtypes = [cp]
            gtk.gtk_tree_path_get_indices.restype = ctypes.POINTER(i)
            gtk.gtk_tree_path_get_indices.argtypes = [vp]
            gtk.gtk_tree_path_free.restype = None
            gtk.gtk_tree_path_free.argtypes = [vp]
            # Variadic: its arguments are given types at each call.
            gobject.g_signal_emit_by_name.restype = None
            _libs = (gtk, atk, gobject, glib)
    return _libs or None


def _list_items(glist) -> list:
    """The pointers in a GList GTK handed over, which is then freed (its
    items belong to GTK)."""
    items = []
    node = ctypes.cast(glist, ctypes.POINTER(_GList))
    while node:
        items.append(node.contents.data)
        node = node.contents.next
    if glist:
        _load()[3].g_list_free(glist)
    return items


def _widget(window):
    """`window`'s GtkWidget pointer, or None."""
    try:
        pointer = window.GetGtkWidget()
    except (AttributeError, RuntimeError, NotImplementedError):
        return None
    try:
        value = int(pointer)
    except (TypeError, ValueError):
        return None
    return ctypes.c_void_p(value) if value else None


def _target(window):
    """The widget Orca lands on: the one inside a scrolled window (a list's
    tree view, a multi-line text box's text view), else the widget itself."""
    libs = _load()
    widget = _widget(window) if libs else None
    if widget is None:
        return None
    gtk, _atk, gobject, _glib = libs
    if gobject.g_type_check_instance_is_a(widget, gtk.gtk_scrolled_window_get_type()):
        inner = gtk.gtk_bin_get_child(widget)
        if inner:
            return ctypes.c_void_p(inner)
    return widget


def _accessible(window, inner: bool = True):
    libs = _load()
    widget = _target(window) if inner else (_widget(window) if libs else None)
    if widget is None:
        return None
    accessible = libs[0].gtk_widget_get_accessible(widget)
    return ctypes.c_void_p(accessible) if accessible else None


def holds_focus(window) -> bool:
    """Whether the focus in `window`'s own window is on it, by GTK's word. A
    drop-down's focus is on a button inside it, and wx says nothing has the
    focus when you came to one with Tab. False off Linux."""
    if not IS_LINUX:
        return False
    try:
        widget = _widget(window) if _load() else None
        if widget is None:
            return False
        gtk = _load()[0]
        top = gtk.gtk_widget_get_toplevel(widget)
        focus = gtk.gtk_window_get_focus(top) if top else None
        return bool(focus) and (focus == widget.value
                                or bool(gtk.gtk_widget_is_ancestor(focus, widget)))
    except Exception:  # noqa: BLE001 - never break the window over its focus
        return False


def set_label(window, label: str) -> bool:
    """Give `window` the name Orca reads. True if it was applied. False,
    never an exception, off Linux or without a native widget."""
    if not IS_LINUX or not label:
        return False
    try:
        accessible = _accessible(window)
        if accessible is None:
            return False
        atk = _load()[1]
        if (atk.atk_object_get_name(accessible) or b"").decode("utf-8", "replace") != label:
            atk.atk_object_set_name(accessible, label.encode("utf-8"))
        return True
    except Exception:  # noqa: BLE001 - never break the window over a name
        return False


def set_description(window, text: str) -> bool:
    """Give `window` a description Orca reads after its name and role. True
    if it was applied. False, never an exception, off Linux or without a
    native widget."""
    if not IS_LINUX:
        return False
    try:
        accessible = _accessible(window)
        if accessible is None:
            return False
        # Empty text clears it: a description that's no longer true, such as
        # the session list's filter once cleared (#548), must go.
        _load()[1].atk_object_set_description(accessible, (text or "").encode("utf-8"))
        return True
    except Exception:  # noqa: BLE001 - never break the window over a description
        return False


def get_description(window) -> str | None:
    """The description Orca would read for `window`, or None. For tests."""
    if not IS_LINUX:
        return None
    try:
        accessible = _accessible(window)
        if accessible is None:
            return None
        text = _load()[1].atk_object_get_description(accessible)
        return text.decode("utf-8", "replace") if text is not None else None
    except Exception:  # noqa: BLE001
        return None


def get_label(window) -> str | None:
    """The name Orca would read for `window`, or None. For tests."""
    if not IS_LINUX:
        return None
    try:
        accessible = _accessible(window)
        if accessible is None:
            return None
        name = _load()[1].atk_object_get_name(accessible)
        return name.decode("utf-8", "replace") if name is not None else None
    except Exception:  # noqa: BLE001
        return None


def set_role(window, role: str) -> bool:
    """Give `window` an ATK role by ATK's name for it ("label",
    "statusbar"). For controls wx draws itself, which GTK calls "panel"."""
    if not IS_LINUX:
        return False
    try:
        accessible = _accessible(window, inner=False)
        if accessible is None:
            return False
        atk = _load()[1]
        value = atk.atk_role_for_name(role.encode("ascii"))
        if value <= 0:
            return False
        atk.atk_object_set_role(accessible, value)
        return True
    except Exception:  # noqa: BLE001
        return False


def get_role(window) -> int | None:
    """The ATK role number, for tests."""
    if not IS_LINUX:
        return None
    try:
        accessible = _accessible(window, inner=False)
        return None if accessible is None else _load()[1].atk_object_get_role(accessible)
    except Exception:  # noqa: BLE001
        return None


def role_number(role: str) -> int | None:
    libs = _load()
    return libs[1].atk_role_for_name(role.encode("ascii")) if libs else None


def _gtk_label(window):
    """`window`'s GtkLabel (a wx.StaticText's widget is one), or None."""
    libs = _load()
    widget = _widget(window) if libs else None
    if widget is None:
        return None
    gtk, _atk, gobject, _glib = libs
    if gobject.g_type_check_instance_is_a(widget, gtk.gtk_label_get_type()):
        return widget
    return None


def focus_inside(window) -> bool:
    """A list takes focus on the tree view inside its scrolled window, the
    widget Orca reads, never on the scrolled window itself (#786). GTK 3 lets
    a scrolled window take focus, and wxGTK points the access key of the
    label before a control at the control's outer widget whenever that can
    take focus. (A multi-line text box's scrolled window wxGTK already makes
    unfocusable, so this changes nothing for one.) It does so again at
    idle, each time the tab order changes (a control enabled, added or
    removed: wxWindowGTK::RealizeTabOrder), so pointing it elsewhere once
    doesn't last. With the outer widget unable to take focus, wxGTK itself
    picks the inner one every time. Tab is unchanged: GTK passes focus from
    the scrolled window to its child. True if it applied. False, never an
    exception, off Linux or for any other widget."""
    if not IS_LINUX:
        return False
    try:
        libs = _load()
        outer = _widget(window) if libs else None
        if outer is None:
            return False
        gtk, _atk, gobject, _glib = libs
        if not gobject.g_type_check_instance_is_a(outer, gtk.gtk_scrolled_window_get_type()):
            return False
        inner = gtk.gtk_bin_get_child(outer)
        if not inner or not gtk.gtk_widget_get_can_focus(ctypes.c_void_p(inner)):
            return False
        gtk.gtk_widget_set_can_focus(outer, False)
        return True
    except Exception:  # noqa: BLE001 - never break the window over an access key
        return False


def list_cursor(listbox) -> int | None:
    """The row GTK's cursor is on in `listbox`: the one the arrow keys move
    from and Orca follows, and not always the selected one
    (``set_list_cursor``). None off Linux, or with no cursor."""
    if not IS_LINUX:
        return None
    try:
        libs = _load()
        tree = _target(listbox) if libs else None
        if tree is None or not libs[2].g_type_check_instance_is_a(
                tree, libs[0].gtk_tree_view_get_type()):
            return None
        path = ctypes.c_void_p()
        libs[0].gtk_tree_view_get_cursor(tree, ctypes.byref(path), None)
        if not path:
            return None
        try:
            return libs[0].gtk_tree_path_get_indices(path)[0]
        finally:
            libs[0].gtk_tree_path_free(path)
    except Exception:  # noqa: BLE001 - never break the window over a cursor
        return None


def set_list_cursor(listbox, row: int) -> bool:
    """GTK's cursor on `row`, already selected. wx's SetSelection moves only
    the selection, so the arrow keys went on from the row you'd left, and in
    a list with the focus Orca said nothing (#830). Nothing is done if it's
    there already. True if it was moved."""
    if not IS_LINUX or row < 0 or list_cursor(listbox) == row:
        return False
    return _put_cursor(listbox, row)


def _put_cursor(listbox, row: int) -> bool:
    try:
        libs = _load()
        tree = _target(listbox) if libs else None
        if tree is None or not libs[2].g_type_check_instance_is_a(
                tree, libs[0].gtk_tree_view_get_type()):
            return False
        path = ctypes.c_void_p(libs[0].gtk_tree_path_new_from_string(str(row).encode()))
        try:
            libs[0].gtk_tree_view_set_cursor(tree, path, None, 0)
        finally:
            libs[0].gtk_tree_path_free(path)
        return True
    except Exception:  # noqa: BLE001
        return False


def report_row(listbox, row: int) -> bool:
    """Focus reported on `row` of a list you're already in, whose rows have
    just come (#954). GTK reports its cursor's move on the row's accessible,
    which it makes only when something asks for that row, and nothing has asked
    for a row this new: Orca heard only that the list's selection changed, and
    read nothing. So the row is asked for, then the cursor put on it. True if
    it was."""
    if not IS_LINUX or row < 0:
        return False
    try:
        accessible = _accessible(listbox)
        libs = _load()
        if accessible is None or not libs[2].g_type_check_instance_is_a(
                accessible, libs[1].atk_table_get_type()):
            return False
        cell = libs[1].atk_table_ref_at(accessible, row, 0)
        if not cell:
            return False
        libs[2].g_object_unref(ctypes.c_void_p(cell))  # the list keeps it
    except Exception:  # noqa: BLE001 - never break the window over a report
        return False
    return _put_cursor(listbox, row)


def label_target_is_inner(label, control) -> bool | None:
    """Whether `label`'s access key goes to `control`'s inner widget (the one
    Orca reads), or None off Linux or without native widgets. For tests."""
    if not IS_LINUX:
        return None
    try:
        gtk_label = _gtk_label(label)
        target = _target(control)
        if gtk_label is None or target is None:
            return None
        pointed = _load()[0].gtk_label_get_mnemonic_widget(gtk_label)
        return bool(pointed) and pointed == target.value
    except Exception:  # noqa: BLE001
        return None


def clear_focus(window) -> bool:
    """Take the keyboard focus off every widget in `window`'s top-level
    window, for the moment before Settings changes tab (#939). GtkNotebook,
    switching pages while a page has the focus, gives it to the control the
    new page last had, and Orca said that before the page's first setting;
    with nothing focused it leaves the focus alone. True if done, never an
    exception."""
    if not IS_LINUX:
        return False
    try:
        libs = _load()
        widget = _widget(window) if libs else None
        if widget is None:
            return False
        gtk = libs[0]
        toplevel = gtk.gtk_widget_get_toplevel(widget)
        if not toplevel:
            return False
        gtk.gtk_window_set_focus.argtypes = [ctypes.c_void_p, ctypes.c_void_p]
        gtk.gtk_window_set_focus(ctypes.c_void_p(toplevel), None)
        return True
    except Exception:  # noqa: BLE001
        return False


def forget_labels(window) -> int:
    """Take away the labels wxGTK gave `window` on its own. When a control
    is made, wxGTK makes the label of the control before it (a static text,
    a group box, a radio box) its label, which is right after a static text
    but not after a radio box: Settings' first check box was read as
    "Announcements, Announce when any listed session finishes a turn". The
    control keeps its own name. Returns how many were removed."""
    if not IS_LINUX:
        return 0
    try:
        libs = _load()
        widget = _widget(window) if libs else None
        if widget is None:
            return 0
        gtk = libs[0]
        found = _list_items(gtk.gtk_widget_list_mnemonic_labels(widget))
        for label in found:
            gtk.gtk_widget_remove_mnemonic_label(widget, ctypes.c_void_p(label))
        return len(found)
    except Exception:  # noqa: BLE001
        return 0


#: ATK's AtkLive values, the "notification" signal's politeness.
_LIVE_POLITE, _LIVE_ASSERTIVE = 1, 2


def announce(window, text: str, interrupt: bool = True) -> bool:
    """Send `text` to Orca as an announcement from `window` (Orca 45.2 and
    later present it, in speech and braille). True if it was sent.

    ATK 2.50's "notification" signal, which carries a politeness: assertive
    for an announcement, which cuts off what Orca is saying, polite for a
    confirmation, which waits. Older ATK has only "announcement". Orca
    presents these only from the active window, so the caller checks that.
    Call on the UI thread."""
    if not IS_LINUX or not text:
        return False
    try:
        accessible = _accessible(window, inner=False)
        if accessible is None:
            return False
        _gtk, atk, gobject, _glib = _load()
        data = text.encode("utf-8")
        if gobject.g_signal_lookup(b"notification", atk.atk_object_get_type()):
            live = _LIVE_ASSERTIVE if interrupt else _LIVE_POLITE
            gobject.g_signal_emit_by_name(accessible, b"notification", ctypes.c_char_p(data),
                                          ctypes.c_int(live))
            return True
        if gobject.g_signal_lookup(b"announcement", atk.atk_object_get_type()):
            gobject.g_signal_emit_by_name(accessible, b"announcement", ctypes.c_char_p(data))
            return True
        return False
    except Exception:  # noqa: BLE001
        return False


def set_row_description(listbox, row: int, text: str) -> bool:
    """What Orca reads after row `row`'s own text (#11). Orca reads a list
    row's displayed text, not its accessible name, but it does read the
    description after it, so a row that shows less than it should say gets
    the rest here. "" removes it."""
    if not IS_LINUX or row < 0:
        return False
    try:
        accessible = _accessible(listbox)
        if accessible is None:
            return False
        _gtk, atk, gobject, _glib = _load()
        if not gobject.g_type_check_instance_is_a(accessible, atk.atk_table_get_type()):
            return False
        cell = atk.atk_table_ref_at(accessible, row, 0)
        if not cell:
            return False
        cell = ctypes.c_void_p(cell)
        try:
            if (atk.atk_object_get_description(cell) or b"").decode("utf-8", "replace") != text:
                atk.atk_object_set_description(cell, text.encode("utf-8"))
        finally:
            gobject.g_object_unref(cell)
        return True
    except Exception:  # noqa: BLE001
        return False


def get_row_description(listbox, row: int) -> str | None:
    """Row `row`'s description, for tests."""
    if not IS_LINUX:
        return None
    try:
        accessible = _accessible(listbox)
        if accessible is None:
            return None
        _gtk, atk, gobject, _glib = _load()
        cell = atk.atk_table_ref_at(accessible, row, 0)
        if not cell:
            return None
        cell = ctypes.c_void_p(cell)
        try:
            text = atk.atk_object_get_description(cell)
        finally:
            gobject.g_object_unref(cell)
        return text.decode("utf-8", "replace") if text is not None else None
    except Exception:  # noqa: BLE001
        return None


def rest_of(shown: str, full: str) -> str:
    """What `full` says beyond `shown`, the row's own text, so Orca doesn't
    read the row twice. Matched word by word, since a row may be written
    with marks ("Claude: ## Plan") that `full`, in words, leaves out
    ("Claude: Plan. ..."). A message's row is `full` itself (#799), so
    there's nothing more, but for a held one that has grown. All of `full` when it doesn't start with the
    row's words. Pure, for tests."""
    full = full.strip()
    if shown.strip() == full:
        return ""  # with nothing left over, not even an emoji or a quote mark
    shortened = shown.rstrip().endswith("…")  # a long first line, cut mid-word
    shown_words = [w.lower() for w in re.findall(r"\w+", shown.rstrip().rstrip("…"))]
    if not full or not shown_words:
        return full
    matches = list(re.finditer(r"\w+", full))

    def same(index: int, match) -> bool:
        word = match.group(0).lower()
        if shortened and index == len(shown_words) - 1:
            return word.startswith(shown_words[index])
        return word == shown_words[index]
    if len(matches) < len(shown_words) or not all(
            same(i, m) for i, m in enumerate(matches[:len(shown_words)])):
        return full
    last = matches[len(shown_words) - 1]
    # A word the "…" cut starts the rest, so it's spoken whole; a "…" after a
    # whole word (the cut fell on a word boundary, or the line ends in one)
    # cuts nothing, and the rest starts after the word.
    cut = shortened and len(last.group(0)) > len(shown_words[-1])
    start = last.start() if cut else last.end()
    return full[start:].lstrip(" .,;:!?—-…)]*_`").strip()


def _webkit_view_type(gobject):
    """WebKitGTK's WebKitWebView type, from the WebKitGTK wx already loaded.
    Loading one by name could bring in a second, incompatible WebKitGTK
    (libsoup 2 and 3 together, or GTK 4 into GTK 3), which aborts."""
    gobject.g_type_from_name.restype = ctypes.c_size_t
    gobject.g_type_from_name.argtypes = [ctypes.c_char_p]
    return gobject.g_type_from_name(b"WebKitWebView") or None


def focus_web_view(window) -> bool:
    """Put the focus in the web page of a ``wx.html2.WebView`` (#190 on
    Linux). wx's SetFocus focuses the scrolled window it wraps WebKitGTK's
    view in, and Orca read that as "scroll pane", greyed, never reaching
    the page. True if the page has the focus."""
    if not IS_LINUX:
        return False
    try:
        libs = _load()
        top = _widget(window) if libs else None
        if top is None:
            return False
        gtk, _atk, gobject, _glib = libs
        view_type = _webkit_view_type(gobject)
        if not view_type:
            return False

        def find(widget, depth=0):
            if gobject.g_type_check_instance_is_a(widget, view_type):
                return widget
            if depth > 8 or not gobject.g_type_check_instance_is_a(
                    widget, gtk.gtk_container_get_type()):
                return None
            for child in _list_items(gtk.gtk_container_get_children(widget)):
                found = find(ctypes.c_void_p(child), depth + 1)
                if found is not None:
                    return found
            return None

        view = find(top)
        if view is None:
            return False
        gtk.gtk_widget_grab_focus(view)
        return True
    except Exception:  # noqa: BLE001
        return False


# -- Alt on its own opens the menu bar ------------------------------------------------------
#
# GTK opens the menu bar with F10, or Alt and a menu's letter. On Windows a tap
# of Alt on its own does it, and that's the key people coming from Windows try
# first. Keys are watched with GTK's key snooper, which sees each key before
# any window does: wxGTK's own handler on the window stops the window's
# key-press-event before a handler connected after it, and wx's key events
# would need a Python filter on every event the app handles.

#: GDK's keyvals for the two Alt keys. AltGr (ISO_Level3_Shift) isn't one.
ALT_KEYS = frozenset({0xFFE9, 0xFFEA})
#: Shift, Control, Super (Mod4) and Super again: Alt with any of these held
#: isn't a tap of Alt on its own.
_OTHER_MODIFIERS = 0x1 | 0x4 | 0x40 | (1 << 26)


class AltTap:
    """Tells a tap of Alt on its own from Alt used with another key. Pure,
    for tests: fed GDK's key presses and releases, and focus changes."""

    def __init__(self):
        self._armed = False

    def press(self, keyval: int, state: int) -> None:
        # Holding Alt repeats its press, which keeps it armed; any other key
        # (Alt+F, Alt+Tab seen by the app) disarms it.
        self._armed = keyval in ALT_KEYS and not state & _OTHER_MODIFIERS

    def release(self, keyval: int, state: int) -> bool:
        """True when this release ends a tap of Alt."""
        tap = self._armed and keyval in ALT_KEYS and not state & _OTHER_MODIFIERS
        self._armed = False
        return tap

    def focus_changed(self) -> None:
        # Alt+Tab away and back: the press went to another window, and the
        # release that comes here mustn't open the menu.
        self._armed = False


class _GdkEventKey(ctypes.Structure):
    _fields_ = [("type", ctypes.c_int), ("window", ctypes.c_void_p),
                ("send_event", ctypes.c_int8), ("time", ctypes.c_uint32),
                ("state", ctypes.c_uint), ("keyval", ctypes.c_uint)]


# gint, as GtkKeySnoopFunc returns (and gboolean, the focus handlers', is a gint too).
_KEY_HANDLER = ctypes.CFUNCTYPE(ctypes.c_int, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p)
_GDK_KEY_PRESS, _GDK_KEY_RELEASE = 8, 9
_KEPT: list = []


#: What GTK's list activates a row with: Return, the keypad's and ISO Enter.
_ENTER_KEYVALS = (0xFF0D, 0xFF8D, 0xFE34)


def activated_by() -> tuple | None:
    """What the list event being handled came from (#824): ("enter", mods),
    ("key", mods) for any other key (GTK's lists activate a row on Space too)
    or ("mouse", ()), where mods are those of "Ctrl", "Alt" and "Shift" held
    when it was pressed, in that order. None when GTK can't say. Asked of the
    event itself, as by now the keys may have been let go."""
    libs = _load()
    if libs is None:
        return None
    event = libs[0].gtk_get_current_event()
    if not event:
        return None
    try:
        key = ctypes.cast(event, ctypes.POINTER(_GdkEventKey)).contents
        if key.type != 8:  # GDK_KEY_PRESS
            return "mouse", ()
        held = tuple(name for name, bit in (("Ctrl", 4), ("Alt", 8), ("Shift", 1))
                     if key.state & bit)
        return ("enter" if key.keyval in _ENTER_KEYVALS else "key"), held
    finally:
        gdk = _load_gdk()
        if gdk is not None:
            gdk.gdk_event_free(event)  # GTK hands over a copy


def watch_alt_tap(window, on_tap) -> bool:
    """Call ``on_tap()`` when Alt is pressed and released on its own in
    ``window`` (a top-level window). True when it's watched. The snooper
    stays installed for the app's life and does nothing once ``window`` is
    destroyed."""
    if not IS_LINUX:
        return False
    try:
        libs = _load()
        top = _widget(window) if libs else None
        if top is None:
            return False
        gtk, _atk, gobject, _glib = libs
        tap = AltTap()

        def snoop(grab_widget, event, _data):
            # Every key in the app, dialogs too: only those for this window
            # count. Alt in a dialog, then Alt here, isn't a tap.
            try:
                if not window:  # destroyed (a wx window is false then)
                    return False
                key = ctypes.cast(event, ctypes.POINTER(_GdkEventKey)).contents
                ours = grab_widget and gtk.gtk_widget_get_toplevel(grab_widget) == top.value
                if not ours:
                    tap.focus_changed()
                elif key.type == _GDK_KEY_PRESS:
                    tap.press(key.keyval, key.state)
                elif key.type == _GDK_KEY_RELEASE and tap.release(key.keyval, key.state):
                    on_tap()
            except Exception:  # noqa: BLE001 - never stop a key reaching the app
                pass
            return False  # the key goes on as usual

        def focus(_widget, _event, _data):
            tap.focus_changed()
            return False

        handlers = [_KEY_HANDLER(snoop), _KEY_HANDLER(focus), _KEY_HANDLER(focus)]
        gtk.gtk_key_snooper_install(ctypes.cast(handlers[0], ctypes.c_void_p), None)
        for signal, handler in zip((b"focus-in-event", b"focus-out-event"), handlers[1:]):
            gobject.g_signal_connect_data(top, signal, ctypes.cast(handler, ctypes.c_void_p),
                                          None, None, 0)
        _KEPT.extend(handlers)  # GTK holds them for good, so they must stay alive
        return True
    except Exception:  # noqa: BLE001
        return False


def _menu_bar(window):
    """The GtkMenuBar in ``window`` (a wx.MenuBar), or None."""
    libs = _load()
    top = _widget(window) if libs else None
    if top is None:
        return None
    gtk, _atk, gobject, _glib = libs
    bar_type = gtk.gtk_menu_bar_get_type()

    def find(widget, depth=0):
        if gobject.g_type_check_instance_is_a(widget, bar_type):
            return widget
        if depth > 4 or not gobject.g_type_check_instance_is_a(
                widget, gtk.gtk_container_get_type()):
            return None
        for child in _list_items(gtk.gtk_container_get_children(widget)):
            found = find(ctypes.c_void_p(child), depth + 1)
            if found is not None:
                return found
        return None
    return find(top)


#: GDK's keyval for F10, GTK's key for the menu bar (gtk-menu-bar-accel).
_F10 = 0xFFC7


class _GdkKeymapKey(ctypes.Structure):
    _fields_ = [("keycode", ctypes.c_uint), ("group", ctypes.c_int), ("level", ctypes.c_int)]


class _GdkEventKeyFull(ctypes.Structure):
    _fields_ = [("type", ctypes.c_int), ("window", ctypes.c_void_p),
                ("send_event", ctypes.c_int8), ("time", ctypes.c_uint32),
                ("state", ctypes.c_uint), ("keyval", ctypes.c_uint),
                ("length", ctypes.c_int), ("string", ctypes.c_void_p),
                ("hardware_keycode", ctypes.c_uint16), ("group", ctypes.c_uint8),
                ("is_modifier", ctypes.c_uint, 1)]


_gdk = None


def _load_gdk():
    """GDK 3 with the calls ``send_key`` makes declared, or None."""
    global _gdk
    if _gdk is None:
        _gdk = False
        if _load():
            try:
                gdk = ctypes.CDLL("libgdk-3.so.0")
            except OSError:
                return None
            vp, i = ctypes.c_void_p, ctypes.c_int
            gdk.gdk_event_new.restype = vp
            gdk.gdk_event_new.argtypes = [i]
            gdk.gdk_event_free.argtypes = [vp]
            gdk.gdk_event_set_device.argtypes = [vp, vp]
            gdk.gdk_display_get_default.restype = vp
            gdk.gdk_display_get_default_seat.restype = vp
            gdk.gdk_display_get_default_seat.argtypes = [vp]
            gdk.gdk_seat_get_keyboard.restype = vp
            gdk.gdk_seat_get_keyboard.argtypes = [vp]
            gdk.gdk_keymap_get_for_display.restype = vp
            gdk.gdk_keymap_get_for_display.argtypes = [vp]
            gdk.gdk_keymap_get_entries_for_keyval.restype = ctypes.c_bool
            gdk.gdk_keymap_get_entries_for_keyval.argtypes = [
                vp, ctypes.c_uint, ctypes.POINTER(ctypes.POINTER(_GdkKeymapKey)),
                ctypes.POINTER(i)]
            gdk.gdk_window_get_toplevel.restype = vp
            gdk.gdk_window_get_toplevel.argtypes = [vp]
            libs = _load()
            libs[0].gtk_widget_get_window.restype = vp
            libs[0].gtk_widget_get_window.argtypes = [vp]
            libs[0].gtk_main_do_event.argtypes = [vp]
            libs[2].g_object_ref.restype = vp
            libs[2].g_object_ref.argtypes = [vp]
            libs[3].g_free.argtypes = [vp]
            _gdk = gdk
    return _gdk or None


def send_key(window, keyval: int, state: int = 0, release: bool = False) -> bool:
    """Give ``window`` (a top-level window) a key press or release, through
    GTK as if from the keyboard. True when it was sent."""
    if not IS_LINUX:
        return False
    try:
        gdk = _load_gdk()
        top = _widget(window) if gdk else None
        if top is None:
            return False
        gtk, _atk, gobject, glib = _load()
        target = gtk.gtk_widget_get_window(top)
        if not target:
            return False
        display = gdk.gdk_display_get_default()
        keycode = 0
        entries, count = ctypes.POINTER(_GdkKeymapKey)(), ctypes.c_int(0)
        if gdk.gdk_keymap_get_entries_for_keyval(gdk.gdk_keymap_get_for_display(display),
                                                 keyval, ctypes.byref(entries),
                                                 ctypes.byref(count)):
            if count.value:
                keycode = entries[0].keycode
            glib.g_free(ctypes.cast(entries, ctypes.c_void_p))
        event = gdk.gdk_event_new(_GDK_KEY_RELEASE if release else _GDK_KEY_PRESS)
        key = ctypes.cast(event, ctypes.POINTER(_GdkEventKeyFull)).contents
        key.window = gobject.g_object_ref(gdk.gdk_window_get_toplevel(target))
        key.keyval, key.state, key.hardware_keycode = keyval, state, keycode
        key.is_modifier = 0xFFE1 <= keyval <= 0xFFEE
        gdk.gdk_event_set_device(event, gdk.gdk_seat_get_keyboard(
            gdk.gdk_display_get_default_seat(display)))
        gtk.gtk_main_do_event(event)
        gdk.gdk_event_free(event)  # unrefs the window
        return True
    except Exception:  # noqa: BLE001
        return False


def press_menu_bar_key(window) -> bool:
    """Press F10 in ``window``: GTK puts the keyboard in its menu bar, as
    for a real F10, and Orca reads it the same way. True when it was sent."""
    return send_key(window, _F10) and send_key(window, _F10, release=True)
