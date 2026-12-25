"""What Connected Tools says when a chat has no tools of its own (#746).

An empty list used to say only "Codex has no connected tools in this chat's
folder", with nothing about why or what to do, so someone who had never set a
Codex server up had a dead end. This says where each provider's tools come
from, how to add one, and where the user guide's getting-started section is.
It can also say how many another provider's chat had when it was last looked
at, as the same kind of tool (MCP) works in both.

Plain text, no wx, so it's tested on every platform without a window. The
dialog (``ui.dialogs.ConnectedToolsDialog``) shows it: the short line as the
list's last row, after any of The Chat Place's session tools, which is what's
read when the list takes focus, and the same line and the rest in Details.
"""
from __future__ import annotations

import sys

from .ui_text import key_name

#: The user guide section the empty state points to. ``tests`` check that the
#: guide has a heading with this name, so the two can't drift apart.
GUIDE_SECTION = "Getting started with connected tools"

#: Where each provider's tools come from, and how to add one. The Chat Place
#: can't add one itself yet (#534).
WHERE = {
    "Claude": ("Claude's connected tools come from Claude Code's settings (claude mcp add in a "
               "terminal), the project's .mcp.json file, Claude Code plugins, and the connectors "
               "you add on claude.ai (Settings, Connectors)."),
    "Codex": ("Codex's connected tools come from Codex's own settings, which you add to with "
              "codex mcp add in a terminal, and from apps you connect in ChatGPT."),
}


def own_tools(rows) -> list:
    """The rows that are tools the user set up: not The Chat Place's own
    session tools, not a Claude tool listed only because it's off for new
    chats in another folder (``not_in_folder``), and, for Codex, not a row
    saying apps couldn't be listed or a ChatGPT app nobody has connected
    (``CodexTool.is_users_own``). None of them isn't always none: see
    ``not_all_listed``."""
    return [r for r in rows or ()
            if getattr(r, "is_users_own", True)
            and not getattr(r, "is_session_tools", False)
            and not getattr(r, "not_in_folder", False)]


def not_all_listed(rows) -> bool:
    """Whether a row says something couldn't be listed (Codex's "Apps
    unavailable"), so how many tools there are isn't known."""
    return any(getattr(r, "placeholder", False) for r in rows or ())


def _elsewhere(provider: str, counts) -> str:
    """ "The last Claude chat you checked has 4." for each other provider
    with any, from what this run of the app has seen."""
    said = []
    for other, count in (counts or {}).items():
        if (other == provider or not isinstance(count, int) or isinstance(count, bool)
                or count <= 0):
            continue
        tools = "connected tool" if count == 1 else "connected tools"
        said.append(f"The last {other} chat you checked has {count} {tools}.")
    return " ".join(said)


def empty_line(provider: str, counts=None, platform=None, not_known: bool = False) -> str:
    """The list's last row when it has no tools of the user's: why, and where
    to read more. ``counts`` is each provider's tool count, from the last time
    its Connected Tools was read. ``not_known``: the list isn't all there
    (``not_all_listed``), so it says what is known and not that there are none."""
    if provider == "Codex":
        first = ("No servers are set up in Codex, and its ChatGPT apps couldn't be listed."
                 if not_known else "Codex has no connected tools set up yet.")
    else:
        first = f"{provider} has no connected tools in this chat's folder."
    details = "Details" if (platform or sys.platform) == "darwin" else f"Details ({key_name('Alt+D', platform)})"
    return " ".join(part for part in (first, _elsewhere(provider, counts),
                                      f"{details} says how to add one.") if part)


def empty_help(provider: str) -> str:
    """What Details says after that line: where the tools come from, what to
    do after adding one, and the user guide's section, which has a test server
    to try."""
    where = WHERE.get(provider, f"{provider}'s connected tools are set up in {provider} itself.")
    return (f"{where} The Chat Place can't add one for you yet. Once you've added one, press "
            f"Refresh here. The user guide's \"{GUIDE_SECTION}\" section (Help, User Guide) "
            "explains what a connected tool is, and walks through adding a test server to "
            "try, and removing it afterwards.")
