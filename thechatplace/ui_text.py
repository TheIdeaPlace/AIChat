"""Text the UI shows that is worth testing without wx."""
from __future__ import annotations

import functools
import re
import sys
from typing import List


#: The menu bar's menus by access key (#575), for naming a menu on a Mac.
MENU_NAMES = {"F": "File", "S": "Session", "C": "Chat", "V": "View", "T": "Tools", "H": "Help"}


def key_name(shortcut: str, platform=None) -> str:
    """Translate app-authored key names, before inserting any chat/user text."""
    if (platform or sys.platform) != "darwin":
        return shortcut
    # A command's key as the app's text writes it (Windows'), and its own
    # default key on a Mac, where that one belongs to macOS: Usage and
    # Spending's (commands.Command.mac_key), as Cmd+Shift+4 takes a
    # screenshot. Only a whole key is changed, and no command may be given
    # Cmd+Shift+3, 4 or 5 on a Mac (keymap.refusal), so no other key is ever
    # said as this one.
    if shortcut == "Ctrl+Shift+4":
        return "Cmd+Option+4"
    # A Mac has no access keys: "(Attach Files button, Alt+I)" names the button.
    shortcut = shortcut.replace(", Alt+I)", ")")
    shortcut = shortcut.replace("Alt+F4", "Cmd+Q").replace("Alt+Tab", "Cmd+Tab").replace("Applications key / ", "")
    shortcut = re.sub(r"Alt\+([FSCVTH]),\s*[A-Za-z]",
                      lambda match: MENU_NAMES[match.group(1)] + " menu (VO+M)", shortcut)
    text = re.sub(r"\bEnter\b", "Return", shortcut.replace("Ctrl+", "Cmd+").replace("Alt+", "Option+"))
    return (text.replace("Win+Shift+S", "Control+Cmd+Shift+4")
            .replace(" Option+Return on a Mac", "")
            .replace(MAC_USAGE_KEY_NOTE, ""))


#: Said after Usage and Spending's key where every platform reads the same
#: text (the published shortcuts pages); dropped on a Mac, which is told the key.
MAC_USAGE_KEY_NOTE = " (Cmd+Option+4 on a Mac)"


#: The first choice of a Codex chat's model or effort, and how Properties
#: names it: whatever Codex itself is set to use. One name everywhere (#596),
#: not "Configured Codex model" here and "Configured effort" there.
CODEX_DEFAULT = "Codex's default"


def typed_text(text: str) -> str:
    """Text typed in a box (``ui.typing_box.TypingBox``), as the app reads it:
    with a line break wherever Shift+Enter started a new line (#841).

    Shift+Enter in a Windows rich edit box starts the line with U+000B, a
    vertical tab, not a line break (checked with real keys in the test VM: a
    TE_RICH2 box gave "a\\vb\\nc" where a plain one gave "a\\nb\\nc"), and it
    went to the AI, a saved prompt or a setting as that hidden character. One
    character for one, so a position in the box is the same in its text."""
    return text.replace("\v", "\n") if text else text


#: Your keys for the defaults you changed, by the default's normalized name
#: ("Ctrl+/"): (your key as said, or "" if you took it away; the command's
#: place, "Chat, Answer"). Set by the window whenever its keys change (#635).
_YOUR_KEYS: dict = {}


def set_your_keys(keys: dict) -> None:
    """The window's keys changed: ``keys`` maps each changed default
    (normalized) to (your key as said, or ""; the command's place)."""
    _YOUR_KEYS.clear()
    _YOUR_KEYS.update(keys)


def _changed(default: str):
    from .keymap import normalize  # keymap needs this module first
    try:
        return _YOUR_KEYS.get(normalize(default))
    except ValueError:
        return None


def your_key(default: str) -> str:
    """What to say for a command's default key, written any way ("Ctrl+/",
    "Ctrl+Slash"): your key if you changed it, the command's place if you
    took it away, else the default as given. Put it through key_name for a
    Mac."""
    changed = _changed(default)
    if changed is None:
        return default
    now, place = changed
    return now or place


def with_stop_key(text: str, platform=None, key=None) -> str:
    """A provider's "Press Stop to ..." with Stop's key added, the first time
    it's named (#596): the provider says what Stop does, and the window,
    which owns the keys, names the key: yours, if you changed it (#635), and
    none if you took it away."""
    if key is None:
        changed = _changed("Ctrl+Period")
        key = "Ctrl+Period" if changed is None else changed[0]
    if not text or not key or "Press Stop (" in text:
        return text
    return text.replace("Press Stop ", f"Press Stop ({key_name(key, platform)}) ", 1)


SHORTCUTS_PLATFORM_NOTE = (
    "This guide uses Windows key names. On a Mac, use Command (Cmd) for Ctrl, "
    "Option for Alt and Return for Enter. Open menus from the menu bar (VoiceOver: VO+M), "
    "rather than Windows Alt menu sequences."
)

CODEX_SAVED_RULES_NOTE = (
    "Commands you've told Codex to always allow will run without asking and outside this folder's limits, including the network. "
    "Project-supplied command rules are refused."
)


def codex_saved_rules_text(count):
    if type(count) is int and count >= 0:
        # No trailing space with none, or the next sentence follows two (#368).
        return f"Saved user/system rule files in effect: {count}." + (
            " " + CODEX_SAVED_RULES_NOTE if count else "")
    return "Saved command rules have not been checked. " + CODEX_SAVED_RULES_NOTE


#: What an Unrestricted Muse Code chat's commands can reach, said by its
#: warning, Chat Permissions and New Session alike. Checked by hand on
#: Windows (2026-12-10): they run outside Muse Code's sandbox, as you, and
#: reach every Credential Manager entry. Not checked on a Mac or Linux, so it
#: says what they can reach, not "run as you" (only on Windows do sandboxed
#: commands run as a separate account).
MUSE_UNRESTRICTED_REACH = ("can use anything your account can, including the sign-ins and "
                           "passwords your computer has saved")

#: What a Muse Code profile without your review means, asked before a chat
#: is started on it (New Session) or changed to it (Change Permission Mode).
MUSE_MODE_WARNINGS = {
    ":auto-review": ("With Auto-review, an AI reviewer, and any trusted permission hooks, may "
                     "approve restricted actions in {title} without asking you. Use Auto-review?"),
    ":unrestricted": ("With Unrestricted, nothing asks you: {title} runs with no file sandbox and "
                      "no approval prompts, and its commands get direct network access. "
                      "They " + MUSE_UNRESTRICTED_REACH + ". Use Unrestricted?"),
}


#: The window, in Tab order. The Help dialog and the README both describe it.
LAYOUT = (
    "One window, three parts, in Tab order: the session list; the messages of the "
    "loaded session; and the reply box with Send and Stop (for a desktop app or "
    "terminal session, a read-only note saying where you reply, with provider-specific actions "
    "and Continue Here as they apply, in the same place). "
    "Shift+Tab goes back the same way. Provider (which AI) and Kind (where the session started) "
    "are default session-list columns; View, Session List Columns can remove or reorder them."
)

#: The group of the main window's access keys, which a Mac doesn't have.
ACCESS_KEYS_GROUP = ("Access keys, from anywhere in the window, the status bar included "
                     "(Windows and Linux)")

#: Every shortcut, grouped. The Help dialog and the README both list these.
SHORTCUTS = [
    ("Moving around", [
        ("Tab, Shift+Tab", "Session list, messages, reply box, and back"),
        ("Ctrl+1", "Go to the session list"),
        ("Ctrl+2", "Go to the messages"),
        ("Ctrl+3", "Go to the reply box (or the note, for a read-only session)"),
        ("Ctrl+4", "Go to Express, or from Express back to where you were"),
        ("F6, Shift+F6", "Next or previous part of the window: session list, messages, "
                         "reply box (when a session is loaded), status bar, and round again"),
        ("Ctrl+9", "Go to the status bar: what was last said, the loaded session, and "
                   "buttons for how full the context is, sessions that need you and an "
                   "update; Left and Right move between them, Tab leaves"),
        ("Escape in the messages or the reply box",
         "Back to the session list, on the same session"),
        ("Backspace in the messages", "Also back to the session list"),
    ]),
    # The window's own access keys (#795): window_keys.KEYS. Left out of the
    # list on a Mac, which has none.
    (ACCESS_KEYS_GROUP, [
        ("Alt+L", "Go to the session list, on the chat you have open"),
        ("Alt+M", "Go to the messages"),
        ("Alt+Y", "Go to the reply box; in a chat you can't reply to here, it says so"),
        ("Alt+D, Alt+P", "Send, Stop; you stay where you were"),
        ("Alt+O, Alt+I", "Commands, Attach Files (Open in Claude in a desktop app chat)"),
        ("Alt+E", "Continue Here, in a chat you reply to somewhere else"),
        ("Alt+A", "Show or hide tool activity, as Ctrl+T does; you stay where you were"),
        ("Alt+N, Alt+R", "New Session, Refresh"),
    ]),
    ("Session list", [
        ("Enter", "Load that session and move to its messages"),
        ("Ctrl+O", "Open the selected session in the Claude desktop app"),
        ("Ctrl+Shift+L", "Copy Session Link (Claude chats): Enter copies a Markdown link that "
                         "opens the session in The Chat Place; the list also has the bare link, and "
                         "where they apply its Open in Claude link and claude.ai address"),
        ("Ctrl+Shift+N", "Continue the selected chat from the desktop app, a terminal or "
                         "another app here, as a copy you can reply to (the original isn't "
                         "changed)"),
        ("Ctrl+Shift+O", "Change Permission Mode: Claude permission modes, Codex file access, "
                         "approval reviewer or Plan mode, or Copilot agent mode, plan mode or Auto for the "
                         "selected (or loaded) Chat Place session (in Chat, Chat Settings, with "
                         "Change Model and Change Effort)"),
        ("Ctrl+Shift+W", "Read the loaded chat as one page, starting at the selected message: 2 "
                         "moves from message to message; Alt+P reads it as plain text instead"),
        ("Ctrl+Shift+H", "Chat Permissions: the selected (or loaded) Chat Place chat's permission "
                         "mode, and the commands and tools it may use without asking: for a "
                         "Claude chat, those it keeps and the rules from Claude Code's own "
                         "settings for its folder; for a Copilot chat, the commands allowed for it "
                         "and your rules for Copilot (Delete or Remove takes one back, and Remove "
                         "All takes them all)"),
        ("F5", "Refresh the list now and put it back in order (it also refreshes itself "
               "every few seconds, without moving rows while you're in it)"),
        ("Alt+V, O", "Sort Sessions: by status, newest first, oldest first, by title or "
                     "by folder; the choice is remembered"),
        ("Ctrl+Shift+V", "Filter Sessions: choose which sessions are listed, by AI, session "
                         "type, status, new reply, Remote Control, favorites, group, and whether "
                         "archived or hidden ones show; the "
                         "choice is remembered"),
        ("Alt+V, H", "Show Sessions: Filter Sessions (F), or Clear Filter (C) to list every "
                     "session that isn't archived or hidden"),
        ("Alt+V, C", "Session List Columns: choose what each session's line says and in "
                     "what order, such as status first; in the dialog, Enter adds, Delete "
                     "removes, and Alt+Up, Alt+Down, Alt+Home and Alt+End move"),
        ("Alt+V, U", "Message List Columns: choose what each message's line says (who sent "
                     "it, the message, its cost, its time) and in what order"),
        ("Ctrl+E", "Export the selected (or loaded) session as Markdown, a web page or "
                   "plain text"),
        ("F2", "Rename the selected session (a desktop app or terminal session's new name "
               "shows only in The Chat Place)"),
        ("Applications key / Shift+F10", "The session's menu: load, provider-specific actions, copy "
                                         "its link, rename, Remote Control, groups, export, "
                                         "hide or delete"),
        ("Alt+C, N", "Chat Settings: the selected (or loaded) chat's Change Model (M), Change "
                     "Effort (E), Change Permission Mode (P), Chat Permissions (C) and Chat "
                     "Options (O)"),
        ("Alt+S, C", "Remote Control (Claude chats): reach the selected session from "
                     "claude.ai and your phone (a desktop app session can be continued here "
                     "with it on)"),
        ("Ctrl+G", "Add the selected session to a group (or a new one); Remove from "
                   "Group and Manage Groups are on the Session menu"),
        ("Delete", "Hide the selected session; check Hidden under Show in Filter Sessions to "
                   "list hidden sessions, and Session, Bring Back Session returns one"),
        ("Shift+Delete", "Delete a Claude or Codex chat started here permanently, conversation and "
                         "all, after you confirm, or The Chat Place's copy of a restored or kept chat "
                         "(other chats can only be hidden); on an agent "
                         "conversation, delete the conversation and keep its chats"),
        ("Ctrl+D", "Favorite: make the selected (or loaded) session a favorite, or take that "
                   "back; Filter Sessions can list only favorites"),
        ("Ctrl+F", "Show only sessions whose title, folder or what they need contains some "
                   "text; Escape in the list shows them all again"),
    ]),
    # Express (#737): off until turned on.
    ("Express", [
        ("Alt+V, X", "Express on or off: one row at the top of the session list that lists "
                     "what each chat the list is showing is doing, for the chats with the "
                     "newest activity (Settings sets how many)"),
        ("Alt+V, P", "Sort Express: the same as the session list, or any order the session "
                     "list has"),
        ("Ctrl+4", "Go to Express from anywhere in the window; in Express, back to where you were"),
        ("Enter on the Express row", "Open Express in the messages, on its first chat"),
        ("Up, Down, Home and End in Express", "Move between the chats, each read with what "
                                              "it's doing and its newest line"),
        ("Enter in Express", "Open that chat"),
        ("Applications key / Shift+F10 in Express", "Open the selected chat's menu"),
        ("Delete in Express", "Hide the selected chat"),
        ("Shift+Delete in Express", "Confirm permanent deletion of the selected chat"),
        ("Shift+Enter in Express", "Read that chat's whole latest reply"),
        ("R in Express", "Reply to that chat, in a box named for it: Ctrl+Enter sends, Enter "
                         "starts a new line, and you stay in Express"),
        ("Ctrl+C in Express", "Copy that chat's latest reply"),
        ("Alt+Enter in Express", "That chat's Properties"),
        ("Ctrl+D in Express", "Make that chat a favorite, or take that back"),
        ("Escape in Express", "Back to the session list, on the Express row"),
    ]),
    ("Messages", [
        ("Enter, or Applications key / Shift+F10 then Read Full Message",
         "Read the whole message as a formatted page (move by heading, table, list and "
         "code block); Alt+P reads it as plain text instead; Escape comes back to it"),
        ("Ctrl+C", "Copy the whole message"),
        ("Ctrl+Shift+C", "Copy the message's last code block"),
        ("Ctrl+D on a message", "Favorite: make the message a favorite, or take that back"),
        ("Ctrl+Enter on a queued message", "Send it now: Claude interrupts to answer it; Codex steers it "
                                           "into the running turn without interruption"),
        ("Ctrl+Alt+Enter on a queued message", "Steer it: into the running turn now, without "
                                               "stopping it"),
        ("Ctrl+Shift+Z on one of your messages", "Retry from Here (Claude and Codex chats): start a new "
                                                 "chat just before it, with your message ready to change "
                                                 "and send. Claude can also restore files changed with "
                                                 "its edit tools in chats started here; Codex doesn't. "
                                                 "The new chat keeps the original's settings, and the "
                                                 "original chat is kept. Branch from Here (Alt+C, F, or on "
                                                 "a message's menu) "
                                                 "starts a new chat from that point; in Codex it includes "
                                                 "the whole turn containing that message"),
        ("Ctrl+Shift+B, or Applications key / Shift+F10 then Code Blocks",
         "Lists, on Code Blocks for this message: read and copy each code block"),
        ("Ctrl+F, then F3 and Shift+F3", "Find a message containing some text (its whole "
                                         "text, not just the first line), then the next or "
                                         "previous one"),
        ("End", "Newest message"),
        ("Ctrl+Shift+I", "Lists: code blocks, links, changed files, commands, decisions, "
                         "tasks, subagents and auto approvals, for this message or the whole chat; it opens on the kind you used last, and "
                         "the Kinds list (Alt+K) chooses another. From anywhere in it, Ctrl+Page Down "
                         "and Ctrl+Page Up change the kind (also Cmd+Shift+] and Cmd+Shift+[ on a "
                         "Mac, and Control+Tab on Windows); Enter reads an item in full "
                         "(a link opens, a subagent's conversation opens), Ctrl+C copies, typing narrows the list (also from the "
                         "session list and the reply box)"),
        ("Ctrl+L", "Lists, on Links for the whole chat: web, email, session and local file links; "
                   "Enter opens a link, Ctrl+C copies its address (also from the session list and the "
                   "reply box)"),
        ("Ctrl+Shift+J", "Lists, on Tasks for the whole chat: the task list, each step "
                         "with whether it's to do, in progress or done"),
        ("Ctrl+T", "Show or hide tool activity in the loaded session, and in Codex chats "
                   "started here, the requests allowed for it"),
        ("Ctrl+O", "Open the loaded session in the Claude desktop app"),
    ]),
    ("Reply box", [
        ("Ctrl+Enter", "Send (Chat Place sessions only); you stay in the reply box. "
                       "During a turn it queues the message and sends it when the turn ends"),
        ("Ctrl+Shift+Enter", "Send and save as a prompt: asks for the prompt's name (its "
                             "first words to start with), saves it, then sends as Ctrl+Enter "
                             "does; Escape at the name neither saves nor sends"),
        ("Ctrl+Alt+Enter", "Steer: during a turn, send the message into it without stopping "
                           "it; the AI takes it in at its next step and carries on. With no "
                           "turn running, it sends as Ctrl+Enter does"),
        ("Ctrl+Period", "Stop the running turn; a queued message goes back in the reply box. "
                        "Chat, Stop Background Task, just below it, ends one background task "
                        "and lets the turn carry on"),
        ("Ctrl+/", "Insert a command or skill (Claude and Codex chats; type to search); it goes at "
                   "the start of the reply box. Codex offers enabled skills and chat controls "
                   "such as /plan and /compact"),
        ("Ctrl+Shift+F", "Attach files or images to your next Claude or Codex message (Attach Files button, Alt+I); "
                         "Delete in the attachments list removes one"),
        ("Ctrl+V with a picture or files copied", "Attach the picture (a screenshot from Win+Shift+S, say), "
                                                  "or files copied in File Explorer or the Finder, to a "
                                                  "Claude or Codex message"),
        ("Ctrl+Shift+E", "Send Reply to Another Chat: the selected reply (or the latest one) "
                         "goes to another Chat Place chat, Claude, Codex or Copilot, or a new "
                         "one, labelled with who wrote it; read and change it first, then Enter "
                         "sends and you go to that chat. In an agent conversation, hands the "
                         "waiting reply to the other agent"),
        ("Ctrl+Shift+G", "New Agent Conversation: two chats, Claude, Codex or Copilot, new or "
                         "your own, that pass replies to each other; you approve each hand-off, "
                         "or, once "
                         "Settings allows it, let them go automatically up to a turn limit"),
        ("Ctrl+Shift+D", "Lists, on Changed Files (Claude, Codex and Copilot chats): what changed in the selected "
         "message's turn (your latest, if none is selected) or in the whole chat; Enter on a file "
         "reads its changes line by line"),
        ("Ctrl+Shift+U", "Usage and context: read the active provider's reported context and "
                         "account allowances and reset times; Ctrl+C copies a line"),
        ("Ctrl+Shift+T", "Turn status: how long the provider has been working, on what, what "
                         "is still running in the background, whether a message "
                         "is queued, and how far along the task list is"),
    ]),
    ("Anywhere", [
        ("Ctrl+Shift+S", "Find in All Sessions: search the messages of every session in the "
                         "list; Enter on a result loads that session on that message. Pressed "
                         "again while it searches, it stops"),
        ("Ctrl+B", "Favorite Messages: every message you've made a favorite, from every chat; "
                         "Enter goes to it in its chat, Ctrl+C copies it, Delete takes it out"),
        ("Ctrl+N", "New Session: start a chat here, from anywhere in the window"),
        ("Ctrl+Shift+M", "New Topic, in a Claude chat started here: name it, then send its "
                         "first message, which starts it. Earlier messages stay in the list for "
                         "you but aren't sent to Claude any more"),
        ("F8, Shift+F8", "Next or previous topic in the loaded chat. On a topic's title, Tab "
                         "goes to the reply box for that topic, and Shift+Delete deletes the "
                         "topic. Chat, Topics (Alt+C, O) also has Go to Topic, Reply in This "
                         "Topic, Rename Topic, Export Topic and Delete Topic"),
        ("Ctrl+Shift+4", "Usage and Spending" + MAC_USAGE_KEY_NOTE + ": every provider's plan limits and API spending in "
                         "one list, whichever chat is loaded, each with how old it is; "
                         "Ctrl+C copies a line"),
        ("Ctrl+Shift+A", "Answer: approve or deny a tool, answer the provider's questions, or "
                         "approve its plan (the loaded session first, then another chat "
                         "waiting for an answer). Escape in the dialog answers later. In "
                         "your own answer, a plan's note, or a reason for Deny, Enter "
                         "starts a new line and Ctrl+Enter sends"),
        ("Ctrl+Shift+Y", "Ask Aside (Claude and Codex chats): a quick question about the selected (or "
                         "loaded) chat, answered without the question or answer being added "
                         "to it; Ctrl+Enter asks, and the answer is read and goes in the "
                         "Answer box"),
        ("Ctrl+Shift+K", "What AI knows about you: choose Claude or Codex, then read "
                         "local instructions, memories, skills and settings, or open "
                         "them in your editor"),
        ("Ctrl+Shift+P", "Prompts: your saved prompts, to use (Enter puts one in the reply "
                         "box), add, edit, reorder or delete"),
        ("Alt+Enter", "Properties: what can be known about the selected session (or, in the "
                      "messages, the selected message, and in Express, the chat you're on), one "
                      "line each; Ctrl+C copies a line. "
                      "Option+Return on a Mac"),
        ("F1", "This list of shortcuts"),
        ("Alt+H, G", "The user guide, read by heading"),
        ("Ctrl+Comma", "Settings, in seven tabs: Speech, Reading, Chats, Claude, API Credits, "
                       "Updates and Codex. Ctrl+Page Down and Ctrl+Page Up change the tab (also "
                       "Cmd+Shift+] and Cmd+Shift+[ on a Mac)"),
        ("Ctrl+Shift+R", "Repeat the last announcement"),
        ("Ctrl+Shift+X", "Mute All Sounds: silence every sound at once, or bring them back "
                         "(Tools, Sounds chooses them)"),
        ("Alt+F4", "Quit"),
    ]),
]


_HEADING = re.compile(r"^#{1,6}\s+", re.M)
_LINK = re.compile(r"\[([^\]]+)\]\(([^)\s]+)\)")
_EMPHASIS = re.compile(r"(\*\*|__)(.+?)\1")
_CODE = re.compile(r"`([^`]+)`")
#: A Markdown heading line, up to three spaces in, with any closing #s
#: (which need a space before them, so "C#" keeps its #).
_HEADING_LINE = re.compile(r"^[ \t]{0,3}#{1,6}[ \t]+(.*?)(?:[ \t]+#+)?[ \t]*(\r?)$")
#: A code fence's opening or closing line: what's between isn't Markdown.
_FENCE_LINE = re.compile(r"^[ \t]{0,3}(```|~~~)")
#: What a heading may already end with, so it isn't given a second stop.
_ENDS_SENTENCE = (".", "?", "!", ":", "…")


def headings_as_sentences(text: str) -> str:
    """Each Markdown heading line as a sentence, without its #s: "## What
    changed" is "What changed." (#744). Flattened to one line, a heading
    otherwise runs into the text after it ("What changed The upload test…"),
    and a screen reader reads the two as one sentence. A heading already
    ending in a stop, a question mark or a colon is left as it is, and a
    "# comment" in a code block isn't a heading. Lines keep their places,
    so what reads by line still does."""
    def sentence(match: "re.Match[str]") -> str:
        words, end = match.group(1).rstrip(), match.group(2)
        # A heading that's all bold: the stop goes inside the marks
        # ("**What changed.**"), so taking the marks off leaves it. Marks
        # that only end it (inline code, "*args*", "snake_case_") keep the
        # stop after them, never inside a code span.
        plain = words.rstrip("*_`").rstrip()
        if not plain or plain.endswith(_ENDS_SENTENCE):
            return words + end
        marks = words[len(plain):]
        if marks and "`" not in marks and marks == marks.strip() \
                and words.startswith(marks) and len(words) > 2 * len(marks):
            return plain + "." + marks + end
        return words + "." + end

    lines = text.split("\n")
    fence = None
    for i, line in enumerate(lines):
        opened = _FENCE_LINE.match(line)
        if fence is not None:
            if opened and opened.group(1) == fence:
                fence = None
            continue
        if opened:
            fence = opened.group(1)
            continue
        lines[i] = _HEADING_LINE.sub(sentence, line)
    return "\n".join(lines)


def markdown_as_text(text: str) -> str:
    """A document's Markdown as plain text, for the text box (#104): Read as
    Plain Text, and the only view on a Mac. Headings lose their #s, bold and
    code lose their marks, and a link reads "text (address)", so a screen
    reader doesn't read out stars and brackets. A table becomes one line per
    row, "First cell: Header value; Header value", rather than pipes."""
    text = _tables_as_text(text)
    text = _HEADING.sub("", text)
    text = _LINK.sub(lambda m: m.group(1) if m.group(1) == m.group(2)
                     else f"{m.group(1)} ({m.group(2)})", text)
    text = _EMPHASIS.sub(r"\2", text)
    return _CODE.sub(r"\1", text)


def _table_cells(line: str) -> List[str]:
    line = line.strip()
    if line.startswith("|"):
        line = line[1:]
    if line.endswith("|"):
        line = line[:-1]
    return [cell.strip() for cell in line.split("|")]


def _tables_as_text(text: str) -> str:
    """Each Markdown table (a header row, then a |---| rule) as readable
    lines: the header row and the rule go, and each body row reads its first
    cell, then each other cell after its column's name. Lines that only look
    like a table, with no rule under the first, are left as they are."""
    lines = text.split("\n")
    out: List[str] = []
    i = 0
    while i < len(lines):
        line = lines[i]
        if (line.lstrip().startswith("|") and i + 1 < len(lines)
                and _TABLE_RULE.fullmatch(lines[i + 1])):
            headers = _table_cells(line)
            i += 2
            while i < len(lines) and lines[i].lstrip().startswith("|"):
                cells = _table_cells(lines[i])
                rest = [f"{headers[n]} {cell}" if n < len(headers) and headers[n] else cell
                        for n, cell in enumerate(cells[1:], start=1) if cell]
                out.append(cells[0] + (": " + "; ".join(rest) if rest else ""))
                i += 1
            continue
        out.append(line)
        i += 1
    return "\n".join(out)


#: About how long the session list's Last message column is (#146): enough
#: to hear where a conversation ended, short enough to arrow past.
LAST_MESSAGE_LIMIT = 150
#: How much of a chat's latest reply Express keeps (#737): its row shows
#: ``LAST_MESSAGE_LIMIT`` of it, and a screen reader can read this much of it
#: on the row; Shift+Enter reads the whole reply from the chat itself.
REPLY_LIMIT = 1000


def choose_access_key(label: str, taken: set) -> str:
    """A key for a field a server named (#468), "" if every letter in ``label``
    is taken: the first free letter or digit that starts a word, else any in
    it, lower case. It's added to ``taken``, the keys already spoken for. Only
    plain ones, as a key that isn't on the keyboard is no use."""
    plain = [c.lower() for c in label if c.isascii() and c.isalnum()]
    starts = [m.group().lower() for m in re.finditer(r"\b[A-Za-z0-9]", label)]
    for key in starts + plain:
        if key not in taken:
            taken.add(key)
            return key
    return ""


def mark_access_key(text: str, key: str) -> str:
    """A server's ``text`` as a control's label: each "&" of its own shown, not
    taken as an access key, and ``key`` marked where it first comes."""
    text = text.replace("&", "&&")
    for index, char in enumerate(text):
        if key and char.isascii() and char.lower() == key:
            return f"{text[:index]}&{text[index:]}"
    return text


def codex_effort_label(value: str) -> str:
    """Readable choices; the protocol value stays in the validated catalog."""
    return {'none': 'None', 'minimal': 'Minimal', 'low': 'Low', 'medium': 'Medium',
            'high': 'High', 'xhigh': 'Extra high', 'max': 'Maximum', 'ultra': 'Ultra'}.get(
                value, value.replace('_', ' ').replace('-', ' ').capitalize())
_FENCE = re.compile(r"^\s*(```|~~~).*$", re.M)
_LINE_MARK = re.compile(r"^\s*(?:[-*+]\s+(?:\[[ xX]\]\s+)?|\d+[.)]\s+|>\s?)+", re.M)
_SINGLE_EMPHASIS = re.compile(r"(?<![\w*_])([*_])(?=\S)([^*_\n]+?)(?<=\S)\1(?![\w*_])")
_BARE_URL = re.compile(r"<?\bhttps?://(?:www\.)?([^/?#\s<>()]+?)(?:[/?#][^\s<>()]*?)?>?(?=[.,;:!?)]*(?:\s|$))")
_TABLE_RULE = re.compile(r"^\s*\|?\s*:?-{3,}:?\s*(\|\s*:?-{3,}:?\s*)*\|?\s*$", re.M)


def one_line(text: str, limit: int = LAST_MESSAGE_LIMIT) -> str:
    """Markdown as one plain line of about ``limit`` characters: no marks,
    bullets, quote signs or code fences, all whitespace one space, and a
    long one cut at a word with "…", so a screen reader reads words, not
    stars and pipes. A heading ends with a stop, so it doesn't run into the
    text after it (#744)."""
    text = headings_as_sentences(text)
    text = _FENCE.sub("", text)
    text = _TABLE_RULE.sub("", text)
    # A link is its words, and a bare address its site: a screen reader
    # would spell out the whole address, and use up the line on it.
    text = _LINK.sub(lambda m: m.group(1), text)
    text = _BARE_URL.sub(lambda m: m.group(1), text)
    text = _LINE_MARK.sub("", markdown_as_text(text))
    text = _SINGLE_EMPHASIS.sub(r"\2", text)
    return cut_line(text.replace("|", " "), limit)


#: What already ends a sentence, so nothing is added after it: a full stop,
#: a question or exclamation mark (and the full-width ones), an ellipsis, and
#: a colon, which the next sentence follows well enough ("Pick a file:." is
#: no better than "Which file?.").
_SENTENCE_ENDS = ".?!…:。？！"
#: A quote or bracket closing after one of those: 'He asked "which file?"'.
_CLOSERS = "\"'”’»)]"


def end_sentence(text: str) -> str:
    """``text`` with a full stop after it, unless it already ends a
    sentence: "Claude asks: Which file?" rather than "Which file?." (#291),
    and a text cut short keeps its "…" rather than "….". Every line that puts
    a sentence after someone else's words joins them with this (Turn Status
    said "…on every push?. Ctrl+Shift+A answers.", 0.6.7 bld12's acceptance
    test)."""
    text = text.rstrip()
    return text if text.rstrip(_CLOSERS).endswith(tuple(_SENTENCE_ENDS)) else f"{text}."


def answer_words(asked: str) -> str:
    """What a chat is waiting for, then the key that answers it: "Claude
    asks: Which test? Ctrl+Shift+A answers." One wording for the line under
    the reply box (which the status bar shows), Turn Status, the "needs you"
    announcement and its notification, and "Next:" after an answer, for
    every AI, so none of them puts a full stop after a question mark or
    after the "…" of a command cut short, or leaves one out."""
    return f"{end_sentence(asked)} {key_name(your_key('Ctrl+Shift+A'))} answers."


#: Where a word too long for a line breaks best: after one of these.
_WORD_BREAKS = "_-./\\"


def wrap_to_width(text: str, width: float, measure) -> str:
    """``text`` in lines no wider than ``width``, as ``measure(part)`` measures
    them (a dialog's text extent, in pixels): at spaces, then a word too long
    for a line after an underscore, hyphen, dot or slash, then between
    letters. wx's own Wrap breaks only at spaces, so a tool's name such as
    synthetic_server__write_a_file ran off a narrow dialog (#701). Nothing is
    dropped but the spaces lines break at."""
    lines: List[str] = []
    line = ""
    for word in text.split(" "):
        joined = f"{line} {word}" if line else word
        if measure(joined) <= width:
            line = joined
            continue
        if line:
            lines.append(line)
            line = ""
        # The word on lines of its own until what's left of it fits.
        while word and measure(word) > width:
            # The longest start of it that fits (at least one letter), found
            # by halving: it's rewrapped on every size change as the dialog
            # is dragged, so not one letter more at a time.
            fits, most = 1, len(word) - 1
            while fits < most:
                middle = (fits + most + 1) // 2
                if measure(word[:middle]) <= width:
                    fits = middle
                else:
                    most = middle - 1
            cut = max((index + 1 for index in range(fits) if word[index] in _WORD_BREAKS
                       and index + 1 < len(word)), default=fits)
            lines.append(word[:cut])
            word = word[cut:]
        line = word
    if line or not lines:
        lines.append(line)
    return "\n".join(lines)


def cut_line(text: str, limit: int = LAST_MESSAGE_LIMIT) -> str:
    """Plain text as one line of about ``limit`` characters: all whitespace
    one space, and a long one cut at a word with "…". Nothing else changed,
    so a word like test_upload_order keeps its underscores."""
    text = " ".join(text.split())
    if len(text) <= limit:
        return text
    cut = text[:limit]
    space = cut.rfind(" ")
    if space > limit // 2:
        cut = cut[:space]
    return cut.rstrip(" ,.;:-") + "…"


def spoken_line(text: str, limit: int = LAST_MESSAGE_LIMIT) -> str:
    """A message as one line in the words the open chat reads it in
    (``announce.spoken_markdown``): marks dropped, headings and list items
    ending sentences, a code block said as what it is ("Code block, Python,
    3 lines."), then cut to ``limit``. bld02's acceptance test heard Express
    read "*test_upload_cleanup_order*" with its stars, a code block's code
    and list items run together, where the chat read the same message as
    words. A link reads as its words and a bare web address as its site, as
    the column always has. Where nothing is left to say, the plain line.
    Remembered (``_spoken_line``): it's asked for every chat on every
    refresh of the list."""
    return _spoken_line(text or "", limit)


@functools.lru_cache(maxsize=2048)
def _spoken_line(text: str, limit: int) -> str:
    from .announce import spoken_markdown  # announce imports this module
    linked = _BARE_URL.sub(lambda m: m.group(1), _LINK.sub(lambda m: m.group(1), text))
    spoken = spoken_markdown(linked, describe_code=True).strip()
    if not spoken:
        return one_line(text, limit)
    # The words end sentences with stops. A message that ended on a word
    # keeps its own ending ("Ready", not "Ready."), and one that ended with
    # a colon or a question keeps that, not a stop; a heading's stop stays
    # (its line ends with "#" marks or a word the words end, #744).
    last = linked.rstrip(" \t\r\n*_`~>")[-1:]
    if spoken.endswith("."):
        if last in ":;!?":
            spoken = spoken[:-1] + last
        elif last.isalnum() and not _ENDS_IN_HEADING.search(text):
            spoken = spoken[:-1]
    return cut_line(spoken, limit)


#: A message whose last line is a heading: its stop is its own (#744).
_ENDS_IN_HEADING = re.compile(r"(?m)^\s{0,3}#{1,6}\s+[^\n]*\s*\Z")


def last_message_line(label: str, text: str) -> str:
    """The Last message column (#146): the provider's name or "You: …", or ""
    when there's nothing to read. In the chat's own words (``spoken_line``)."""
    plain = spoken_line(text)
    return f"{label}: {plain}" if plain else ""


def reply_line(text: str) -> str:
    """A chat's latest reply as Express keeps it (#737): one line in the
    chat's own words, up to ``REPLY_LIMIT``, without a label (the row's
    Provider column says whose)."""
    return spoken_line(text, REPLY_LIMIT) if text else ""


#: A key named in the shortcuts list's key column: modifiers, then an F key,
#: a named key or one letter, digit or mark.
_KEY_IN_TEXT = re.compile(r"(?<![\w+])(?:(?:Ctrl|Alt|Shift)\+)*"
                          r"(?:F\d{1,2}|Period|Comma|Slash|Enter|Delete|[A-Z0-9/.,])(?![\w+])")


def shortcuts_with_yours(keys=None):
    """SHORTCUTS with your keys (#635): a key you changed is shown in place
    of the default, which is named after what it does; one you removed reads
    "No key"; keys you gave commands that had none are a group of their own.
    ``keys`` is a keymap.KeyMap, or None for the defaults (the README)."""
    if keys is None:
        return SHORTCUTS
    from .keymap import normalize, spoken  # keymap needs this module first
    remapped = keys.remapped()
    # Each default as this platform has it, by the key the text is written
    # with: a Mac's own (Cmd+Option+4) is what it was changed from there.
    own_defaults = {keys.written(c): keys.default(c) for c, _ in keys.items()}
    groups = []
    for group, items in SHORTCUTS:
        rows = []
        for key, action in items:
            # Each key the row names ("Ctrl+F, then F3 and Shift+F3", "Ctrl+Shift+Z
            # on one of your messages"), in place, with what it was (#639).
            was = []

            def yours(match):
                try:
                    default = normalize(match.group(0))
                except ValueError:
                    return match.group(0)
                if default not in remapped:
                    return match.group(0)
                was.append(spoken(own_defaults.get(default, default), "win32"))
                return spoken(remapped[default], "win32") if remapped[default] else "No key"

            key = _KEY_IN_TEXT.sub(yours, key)
            if was:
                action = f"{action} (changed from {', '.join(was)})"
            rows.append((key, action))
        groups.append((group, rows))
    added = keys.added()
    if added:
        groups.append(("Keys you added", [(spoken(key, "win32"), name) for key, name in added]))
    return groups


def _shown_groups(keys, platform):
    """``shortcuts_with_yours``, without the window's access keys on a Mac,
    which has none (#795). ``platform`` "all" (the published pages) keeps them."""
    mac = (platform or sys.platform) == "darwin"
    return [(group, items) for group, items in shortcuts_with_yours(keys)
            if not (mac and group == ACCESS_KEYS_GROUP)]


def shortcuts_html(*, platform=None, keys=None) -> str:
    """The same list as a page body: a heading and a table per group, with
    the keys as row headers, so a screen reader moves by heading (H) and
    reads each key with what it does as it moves through a table."""
    import html

    parts = ["<h1>Keyboard shortcuts</h1>", f"<p>{html.escape(LAYOUT)}</p>"]
    if platform == "all":
        parts.append(f"<p>{html.escape(SHORTCUTS_PLATFORM_NOTE)}</p>")
    for number, (group, items) in enumerate(_shown_groups(keys, platform), start=1):
        # The table takes its name from the heading above it, so the group
        # is named once, not as a heading and again as a separate label.
        parts.append(f'<h2 id="group{number}">{html.escape(group)}</h2>')
        parts.append(f'<table aria-labelledby="group{number}">'
                     '<thead><tr><th scope="col">Keys</th><th scope="col">What it does</th>'
                     "</tr></thead><tbody>")
        for key, action in items:
            if platform != "all":
                key, action = key_name(key, platform), key_name(action, platform)
            parts.append(f'<tr><th scope="row">{html.escape(key)}</th>'
                         f"<td>{html.escape(action)}</td></tr>")
        parts.append("</tbody></table>")
    return "\n".join(parts)


def shortcuts_text(*, platform=None, keys=None) -> str:
    lines: List[str] = [LAYOUT, ""]
    if platform == "all":
        lines += [SHORTCUTS_PLATFORM_NOTE, ""]
    for group, items in _shown_groups(keys, platform):
        lines.append(f"{group}:")
        for key, action in items:
            if platform != "all":
                key, action = key_name(key, platform), key_name(action, platform)
            lines.append(f"  {key}: {action}")
        lines.append("")
    return "\n".join(lines).rstrip()


# -- Help's update item (#141) ----------------------------------------------------------


def update_item_label(running: str, available: str = "") -> str:
    """The Help menu's update item, as QuickMail's: it always answers "what
    am I running?", and says when a check found a newer version. U is its
    access key either way, so Alt+H, U keeps working."""
    if available:
        return f"&Update to {available} Available..."
    return f"Check for &Updates (running {running})..."


def update_item_spoken(running: str, available: str = "") -> str:
    """The same item as it's named in something said ("Help, Update to
    0.1.5 Available installs it"): no access key, no dots, no version
    when there's no update, which would only be noise."""
    if available:
        return f"Update to {available} Available"
    return "Check for Updates"
