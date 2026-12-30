"""A dialog's default button, as Windows' own dialogs have it (bld12's acceptance test).

Two things a native dialog does that wx's didn't:

- **Enter in a read-only box presses the default button.** wx tells Windows that
  every multi-line text box wants Enter for itself, read-only or not
  (``wxTextCtrl``'s WM_GETDLGCODE), so a read-only one took the key and did
  nothing: Enter in the plan dialog's Plan box never pressed Keep Planning.
  ``read_only_box_keys`` gives such a box's Enter to the default button, as
  Windows does for its own read-only box. Every read-only box named with
  ``a11y.set_accessible_name`` gets it, so each dialog doesn't need its own.
  A dialog's own Enter handling (in its EVT_CHAR_HOOK) still comes first.
- **The default button stays the default after focus moves.** A button takes
  the default while it has focus and gives it back when focus leaves. Giving it
  back, wx sets the dialog's default button again and then tells Windows the
  button it's leaving is no longer the default (DM_SETDEFID -1), which Windows
  takes as no default at all. So after a Tab round through the buttons and back
  to a box, no button was the default, to a screen reader or to the eye.
  ``install`` makes it the default again whenever focus moves to anything but
  a button. Windows only: elsewhere wx has no DM_SETDEFID.
"""
from __future__ import annotations

import logging

import wx

from .. import platform_paths

_log = logging.getLogger(__name__)
_installed_on = None  # the app the focus handler is bound to


def press(window) -> bool:
    """Press the default button of ``window``'s dialog, as Enter does, through
    the button's own handler. False, and nothing done, if it has none, or the
    button is hidden or off."""
    try:
        top = wx.GetTopLevelParent(window)
    except (RuntimeError, AttributeError):
        return False
    button = top.GetDefaultItem() if isinstance(top, wx.TopLevelWindow) else None
    if not isinstance(button, wx.Button) or not button or not button.IsShown() \
            or not button.IsEnabled():
        return False
    click = wx.CommandEvent(wx.wxEVT_BUTTON, button.GetId())
    click.SetEventObject(button)
    button.GetEventHandler().ProcessEvent(click)
    return True


def _on_read_only_box_key(event):
    box = event.GetEventObject()
    # Plain Enter only, as in Windows' own dialogs: Shift or Ctrl with it
    # doesn't press the default button from a read-only box.
    if (event.GetKeyCode() in (wx.WXK_RETURN, wx.WXK_NUMPAD_ENTER)
            and not event.HasAnyModifiers() and isinstance(box, wx.TextCtrl)
            and box.IsMultiLine() and not box.IsEditable() and press(box)):
        return
    event.Skip()


def read_only_box_keys(box: wx.TextCtrl) -> None:
    """Enter in ``box``, a read-only multi-line box, presses its dialog's
    default button. Once per box; it asks whether the box is read-only at each
    key, so a box made editable later keeps its Enter."""
    if getattr(box, "_hub_enter_presses_default", False):
        return
    box.Bind(wx.EVT_KEY_DOWN, _on_read_only_box_key)
    box._hub_enter_presses_default = True


def on_child_focus(event) -> None:
    """Focus moved in a dialog: unless it's on a button (which is the default
    while it has focus), the dialog's own default button is made the default
    again, in case leaving a button took it away (see the module docstring)."""
    event.Skip()
    try:
        focus = wx.Window.FindFocus() or event.GetWindow()
        if focus is None or isinstance(focus, wx.Button):
            return
        top = wx.GetTopLevelParent(focus)
        if not isinstance(top, wx.Dialog) or top.GetTmpDefaultItem() is not None:
            return
        button = top.GetDefaultItem()
        if not isinstance(button, wx.Button) or not button \
                or platform_paths.has_default_button_look(button.GetHandle()):
            return
        app = wx.GetApp()
        # wx gives no button the default look while the app is in the
        # background, and would take it off this one if asked now.
        if app is not None and app.IsActive():
            button.SetDefault()
    except Exception:  # noqa: BLE001 - never break moving the focus
        _log.exception("restoring the default button")


def install(app) -> bool:
    """Keep each dialog's default button the default as focus moves, for every
    dialog, in one place. True if it's done; False off Windows, where nothing is."""
    global _installed_on
    if wx.Platform != "__WXMSW__" or app is None:
        return False
    if _installed_on is app:
        return True
    app.Bind(wx.EVT_CHILD_FOCUS, on_child_focus)
    _installed_on = app
    return True
