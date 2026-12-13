"""The views of View, Show Sessions (#32), as the filter that replaced them
(#548) sees them.

What each view listed is still worth testing (a Cowork session is a desktop
app session; a kept chat stays where it was), and every saved view becomes
its filter (``session_filter.from_old_view``), so these tests ask the filter
the old view's question.
"""
from thechatplace import session_filter as sf

VIEW_ALL = "all"
VIEW_ACTIVE = "active"
VIEW_NEEDS_YOU = "needs"
VIEW_WORKING = "working"
VIEW_NEW_REPLY = "new_reply"
VIEW_IDLE = "idle"
VIEW_DESKTOP = "desktop"
VIEW_COWORK = "cowork"
VIEW_OWN = "own"
VIEW_TERMINAL = "terminal"
VIEW_REMOTE = "remote"
VIEW_UNGROUPED = "ungrouped"
VIEW_ARCHIVED = "archived"
VIEW_HIDDEN = "hidden"
VIEW_CLAUDE = "provider:claude"
VIEW_CODEX = "provider:codex"
VIEW_COPILOT = "provider:copilot"


def in_view(info, view: str, groups=()) -> bool:
    """Whether the filter made from ``view`` lists ``info``."""
    context = sf.Context([info], list(groups) or list(info.groups))
    return sf.matches(info, sf.from_old_view(view, context))


def show_view(frame, view: str):
    """Have ``frame``'s list show what ``view`` showed, as choosing it in the
    old menu did, without saying anything; the sessions now shown."""
    return frame._apply_filter(sf.from_old_view(view, frame._filter_context()))
