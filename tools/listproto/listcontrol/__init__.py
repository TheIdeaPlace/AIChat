"""A prototype of one list control for The Chat Place (dev-notes/list-control.md).

Not used by the app. ``tools/listproto/app.py`` shows the same live-updating
scenarios on each candidate backing, behind this one API:

    from listcontrol import AccessibleList, Row, ListState, Policy, Landing

    lst = AccessibleList(parent, ListState("Messages"), backing="listbox")
    lst.update([Row("m1", "You: hello"), Row("m2", "Claude: hi")], landing=Landing(LAST))

The model (``model.py``) is plain Python; the control (``control.py``) keeps
the focus on a key, holds updates while a menu is open, and hands each change
to a backing (``backings/``), which knows what its native control makes
Windows, macOS and Linux tell a screen reader.
"""
from .model import FIRST, KEEP, LAST, Landing, ListState, Plan, Row, plan  # noqa: F401

__all__ = ["AccessibleList", "BACKINGS", "FIRST", "KEEP", "LAST", "Landing", "ListState", "Plan",
           "Policy", "Row", "plan"]


def __getattr__(name):
    # The window side imports wx; the model doesn't, so it can be tested anywhere.
    if name in ("AccessibleList", "Policy", "BACKINGS"):
        from . import control
        return getattr(control, name)
    raise AttributeError(name)
