"""Run every scenario on a backing and record what the platform's
accessibility layer was told and what it would answer afterwards
(dev-notes/list-control.md, "Measurements").

- Windows: the WinEvents a screen reader hooks (``win_events.Recorder``),
  what accFocus answers, and the name of the object the last focus event
  points at, which is what NVDA's say-line reads (it keeps that object).
- macOS: what VoiceOver lands on (the focused accessibility element), and
  the list's rows and selected row as the AX API gives them.
- Linux: the ATK object GTK gives the list, its rows and selected row.

It builds windows: run it on CI or in the test VM, never on a PC in use.

    python tools/listproto/measure.py --out results.json [--backing NAME ...]
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import time
from typing import Dict, List

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

import wx  # noqa: E402

import app as proto  # noqa: E402
import scenarios as sc  # noqa: E402
from listcontrol.backings.base import IS_GTK, IS_MAC, IS_WINDOWS  # noqa: E402

#: (step name, what it does). Each runs on the same frame, in order.
STEPS = [
    ("arrive", "focus moves from a button into the list"),
    ("load", "busy, then rows, while focused (Ctrl+1)"),
    ("back-to-start", "the user's row selected again (arrowing back)"),
    ("add-above", "two rows added above yours (Ctrl+2)"),
    ("remove-above", "one row above yours goes (Ctrl+3)"),
    ("status", "your row's status changes, quietly (Ctrl+4)"),
    ("stream", "your row grows in five pieces, quietly (Ctrl+5)"),
    ("announced", "your row changes, announced (Ctrl+6)"),
    ("leave-held", "you arrow off a held row; it's written"),
    ("filter", "filter: only WeatherApp chats (Ctrl+7)"),
    ("unfilter", "the filter off again"),
    ("sort", "re-sort by title (Ctrl+8)"),
    ("unsort", "back to the first order"),
    ("description", "the list's description changes (Ctrl+9)"),
    ("below", "rows below yours come and go (Ctrl+0)"),
    ("dialog", "rows rewritten under a dialog, then it closes (Ctrl+D)"),
    ("held-dialog", "your row changes while you're on it (held), then a dialog opens and closes"),
    ("yours-goes", "your own row goes"),
]


def pump(seconds: float = 0.25) -> None:
    """Windows' messages and wx's pending calls, with no main loop running."""
    end = time.monotonic() + seconds
    app = wx.GetApp()
    while time.monotonic() < end:
        if IS_WINDOWS:
            import ctypes
            from ctypes import wintypes
            user32 = ctypes.WinDLL("user32")
            message = wintypes.MSG()
            while user32.PeekMessageW(ctypes.byref(message), None, 0, 0, 1):
                user32.TranslateMessage(ctypes.byref(message))
                user32.DispatchMessageW(ctypes.byref(message))
        else:
            wx.YieldIfNeeded() if hasattr(wx, "YieldIfNeeded") else wx.Yield()
        app.ProcessPendingEvents()
        time.sleep(0.01)


def _move_to(frame, row: int) -> None:
    """The user arrowing to ``row``: selection and focus moved as the key would."""
    backing = frame.lst.backing
    if frame.lst.backing.name.startswith("listbox"):
        backing.window.SetSelection(row)
        evt = wx.CommandEvent(wx.wxEVT_LISTBOX, backing.window.GetId())
        evt.SetInt(row)
        evt.SetEventObject(backing.window)
        backing.window.GetEventHandler().ProcessEvent(evt)
    elif frame.lst.backing.name.startswith("listctrl"):
        backing._focus_row(row)
    else:
        backing._focus_row(row)
    frame.lst._user_moved()


def run_step(frame, name: str) -> None:
    lst = frame.lst
    if name == "arrive":
        frame.before.SetFocus()
        pump()
        probe.mark()
        lst.focus()
    elif name == "load":
        frame.s_load()
    elif name == "back-to-start":
        _move_to(frame, sc.START_ROW)
    elif name == "add-above":
        frame.s_add_above()
    elif name == "remove-above":
        frame.s_remove_above()
    elif name == "status":
        frame.s_status()
    elif name == "stream":
        frame.s_stream()
    elif name == "announced":
        frame.s_announced()
    elif name == "leave-held":
        index = lst.backing.focus_index() or 0
        _move_to(frame, index - 1 if index else index + 1)
        pump()
        _move_to(frame, index)
    elif name in ("filter", "unfilter"):
        frame.filter_now()
    elif name in ("sort", "unsort"):
        frame.sort_now()
    elif name == "description":
        frame.s_description()
    elif name == "below":
        frame.s_below()
    elif name == "dialog":
        frame.dialog_closes_after = 1600
        frame.s_dialog()
    elif name == "held-dialog":
        # A row is held only while you're on it in the active window. In the
        # test VM a process started by the harness doesn't get its window
        # back after the "dialog" step's modal closes (CI's runner does), so
        # whether this step could hold at all is recorded for the test.
        pump(0.3)
        frame._focused_before = frame.lst.has_focus() and frame.IsActive()
        frame.s_status()  # held where the backing can't write it quietly
        pump(0.3)
        frame._held_before = frame.lst.held
        dialog = proto.ColumnsDialog(frame)
        wx.CallLater(800, dialog.EndModal, wx.ID_OK)
        try:
            dialog.ShowModal()
        finally:
            dialog.Destroy()
        # Time for the window to be given back after the dialog (a guess for
        # Linux under Xvfb, where 0.5 s left the row held: unconfirmed).
        pump(1.5)
    elif name == "yours-goes":
        frame._hide()


class Probe:
    """What the platform says; one per run."""

    def __init__(self, frame):
        self.frame = frame

    def mark(self):
        pass

    def take(self) -> Dict:
        return {}

    def close(self):
        pass


class WindowsProbe(Probe):
    def __init__(self, frame):
        super().__init__(frame)
        sys.path.insert(0, os.path.join(HERE, "tests"))
        import win_events
        self.win_events = win_events
        self.rec = win_events.ProcessRecorder()
        self.rec.__enter__()

    def mark(self):
        pump()
        self.rec.heard.clear()

    def take(self) -> Dict:
        pump(0.4)
        heard = list(self.rec.heard)
        self.rec.heard.clear()
        lst = self.frame.lst
        mine = {lst.focus_window.GetHandle(), lst.window.GetHandle()}
        mine.update(child.GetHandle() for child in lst.window.GetChildren())
        kinds = ("focus", "selection", "name", "state", "create", "destroy", "reorder",
                 "selection+", "selection-", "description", "value")
        events = [e for e in heard if e["event"] in kinds and e["hwnd"] in mine]
        # Other windows' events (the button, the dialog, the status bar), by class.
        others = [f"{e['class']}:{e['event']}:{e['child']}" for e in heard
                  if e["event"] in ("focus", "name") and e["hwnd"] not in mine]
        focus_events = [e for e in events if e["event"] == "focus"]
        out = {"events": [f"{e['event']}:{e['child']}" for e in events], "others": others,
               "focus_events": len([e for e in focus_events if e["child"]]),
               "list_focus_events": len([e for e in focus_events if not e["child"]])}
        # NVDA keeps the object the last focus report pointed at, from step
        # to step, and say-line asks it: so it's asked after every step, the
        # quiet ones too (review of #875), with the last report from any step.
        if focus_events:
            self.last = focus_events[-1]
        last = getattr(self, "last", None)
        out["say_line"] = (self.win_events.name_from_event(last["hwnd"], last["child"])
                           if last else None)
        out["say_line_new"] = bool(focus_events)
        out["acc_focus"] = self.win_events.acc_focus(lst.focus_window.GetHandle())
        return out

    def close(self):
        self.rec.__exit__()


class MacProbe(Probe):
    def take(self) -> Dict:
        from thechatplace.ui import mac_a11y
        pump(0.3)
        focused = mac_a11y.focused_element() or {}
        return {"role": focused.get("role"), "name": focused.get("name"),
                "class": focused.get("class"),
                "rows": _mac_rows(self.frame.lst.focus_window)}


def _mac_rows(window):
    """The list's rows as the AX API gives them, and the selected row's text."""
    try:
        from thechatplace.ui import mac_a11y
        count = 0
        texts = []
        for index in range(40):
            text = mac_a11y.row_text(window, index)
            if text is None:
                break
            count += 1
            texts.append(text)
        return {"count": count, "first": texts[:1]}
    except Exception as exc:  # noqa: BLE001
        return {"error": repr(exc)}


class GtkProbe(Probe):
    """ATK, through GTK's own accessible for the list's widget (ctypes, as
    the app's gtk_a11y does): its role, name, how many children it has, the
    selected child's name, and the name of the cell at the focused row."""

    def take(self) -> Dict:
        pump(0.3)
        try:
            import ctypes
            from thechatplace.ui import gtk_a11y
            libs = gtk_a11y._load()
            if not libs:
                return {"atk": None}
            atk = libs[1]
            vp = ctypes.c_void_p
            atk.atk_role_get_name.restype = ctypes.c_char_p
            atk.atk_role_get_name.argtypes = [ctypes.c_int]
            atk.atk_object_get_n_accessible_children.restype = ctypes.c_int
            atk.atk_object_get_n_accessible_children.argtypes = [vp]
            atk.atk_selection_get_type.restype = ctypes.c_size_t
            atk.atk_selection_ref_selection.restype = vp
            atk.atk_selection_ref_selection.argtypes = [vp, ctypes.c_int]
            gobject = libs[2]
            accessible = gtk_a11y._accessible(self.frame.lst.focus_window)
            if accessible is None:
                return {"atk": None}

            def text(pointer):
                value = atk.atk_object_get_name(pointer)
                return value.decode("utf-8", "replace") if value else None
            role = atk.atk_role_get_name(atk.atk_object_get_role(accessible))
            out = {"role": role.decode() if role else None, "name": text(accessible),
                   "children": atk.atk_object_get_n_accessible_children(accessible)}
            if gobject.g_type_check_instance_is_a(accessible, atk.atk_selection_get_type()):
                child = atk.atk_selection_ref_selection(accessible, 0)
                out["selected"] = text(child) if child else None
            if gobject.g_type_check_instance_is_a(accessible, atk.atk_table_get_type()):
                index = self.frame.lst.backing.focus_index()
                if index is not None:
                    cell = atk.atk_table_ref_at(accessible, index, 0)
                    out["focused_cell"] = text(cell) if cell else None
            return out
        except Exception as exc:  # noqa: BLE001
            return {"error": repr(exc)}


def measure(backing: str) -> List[Dict]:
    global probe
    frame = proto.ProtoFrame(backing)
    frame.immediate = True
    frame.Show()
    frame.Raise()
    if IS_MAC:
        # The app made active, as tests/test_mac_voiceover.py does, so the
        # window can take the keyboard (and VoiceOver's focus).
        try:
            from thechatplace.ui import mac_a11y
            mac_a11y.activate_app()
        except Exception:  # noqa: BLE001
            pass
    pump(0.6)
    probe = (WindowsProbe if IS_WINDOWS else MacProbe if IS_MAC else GtkProbe if IS_GTK
             else Probe)(frame)
    results = []
    try:
        frame.lst.focus()
        pump(0.5)
        in_front = frame.lst.has_focus()
        for name, what in STEPS:
            probe.mark()
            run_step(frame, name)
            got = probe.take()
            lst = frame.lst
            got.update({"step": name, "what": what, "backing": backing, "in_front": in_front,
                        "hold_state": lst.menus.state, "queued": lst._queued is not None,
                        "held_before": getattr(frame, "_held_before", None),
                        "focused_before": getattr(frame, "_focused_before", None),
                        "focused_key": lst.focused_key, "selected_key": lst.selected_key,
                        "held": lst.held,
                        "focused_text": (lst.backing.row_at(lst.backing.focus_index()).text
                                         if lst.backing.focus_index() is not None else None),
                        "wanted_text": (lst.row(lst.focused_key).text
                                        if lst.focused_key is not None
                                        and lst.row(lst.focused_key) else None)})
            results.append(got)
    finally:
        probe.close()
        frame.Destroy()
        pump(0.2)
    return results


probe: Probe = None
_APP = None


def main(argv=None) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--out", required=True)
    parser.add_argument("--backing", action="append")
    args = parser.parse_args(argv)
    global _APP
    _APP = wx.App()  # wx needs one for the windows, kept while they exist
    names = args.backing or proto.ORDER
    everything = {name: measure(name) for name in names}
    with open(args.out, "w", encoding="utf-8") as f:
        json.dump(everything, f, indent=1)
    return 0


if __name__ == "__main__":
    sys.exit(main())
