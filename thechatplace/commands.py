"""Every menu command, once (#575, #635).

The menu bar is built from ``MENU_BAR``, so a command's label, access key and
key live in one place, and tests can check them without wx: no two items in a
menu share an access key, and no two commands share a key. Customizable keys
(#635) will look commands up here by ``id``, so an id is never renamed once
released, even when its command moves to another menu.

Keys use Windows names ("Ctrl+Shift+A"). wx turns Ctrl into Cmd on a Mac in a
menu accelerator; a key that's only shown in a label goes through
``ui_text.key_name`` instead.
"""
from __future__ import annotations

import re
import sys
from dataclasses import dataclass
from typing import Iterator, Optional, Tuple, Union

from .ui_text import key_name


@dataclass(frozen=True)
class Command:
    #: Stable name, used by handlers now and by ``keys.json`` later (#635).
    id: str
    #: The menu label, with "&" before its access key. "{key}" marks where
    #: ``shown_key`` goes when it isn't at the end.
    label: str
    #: A window-wide menu accelerator.
    key: str = ""
    #: A key that belongs to one part of the window (Delete in the session
    #: list, Ctrl+Shift+Enter in the reply box): a menu accelerator would be
    #: window-wide, so it's named in the label, without a tab, and handled
    #: in the window's key hook.
    shown_key: str = ""
    #: A check item (its state is the window's to set).
    check: bool = False
    #: wx's stock id, which moves Settings, About and Exit into a Mac's
    #: application menu: "preferences", "about" or "exit".
    stock: str = ""
    #: No accelerator on a Mac, where the key means something else
    #: (Cmd+Shift+Z is Redo); the window's key hook handles it there.
    not_on_mac: bool = False
    #: Its key can't be changed (#635): the window writes its label itself,
    #: so a key in it would never be an accelerator.
    fixed_key: bool = False
    #: Its default key on a Mac, where ``key`` belongs to macOS (Cmd+Shift+4
    #: takes a screenshot). Written as ``key`` is: Ctrl is Cmd, Alt is Option.
    mac_key: str = ""


def default_key(item: "Command", platform: Optional[str] = None) -> str:
    """A command's default key on ``platform``: its Mac key on a Mac, when it
    has one."""
    if item.mac_key and (platform or sys.platform) == "darwin":
        return item.mac_key
    return item.key


@dataclass(frozen=True)
class Menu:
    label: str
    items: Tuple["Item", ...] = ()
    #: A submenu the window fills itself (Sort Sessions' radio items, Show
    #: Sessions' views and groups), named so the window can find it.
    id: str = ""


#: A line between groups of items.
SEPARATOR = None

Item = Union[Command, Menu, None]


MENU_BAR: Tuple[Menu, ...] = (
    # Your chats in and out of the app (#575).
    Menu("&File", (
        Command("new_session", "&New Session...", "Ctrl+N"),
        # Agent conversations (#248).
        Command("new_agent_conversation", "New &Agent Conversation...", "Ctrl+Shift+G"),
        Command("continue_here", "&Continue Here...", "Ctrl+Shift+N"),
        SEPARATOR,
        Command("export_session", "&Export Session...", "Ctrl+E"),
        # Many chats as files (#461).
        Command("export_chats", "Export C&hats..."),
        # Back up and check (#433).
        Menu("&Backup", (
            Command("back_up_now", "Back Up &Now..."),
            Command("check_backup", "&Check Backup..."),
            Command("backup_schedule", "Backup &Schedule..."),
            Command("restore_from_backup", "&Restore from Backup..."),
        )),
        SEPARATOR,
        Command("exit", "E&xit", stock="exit"),
    )),
    # The session selected in the list (#575).
    Menu("&Session", (
        # Enter is handled on the list itself (a menu accelerator for Enter
        # would steal it from every button and text box in the window).
        Command("load_session", "&Load Session"),
        Command("open_in_claude", "&Open in Claude", "Ctrl+O"),
        # Alt+Enter as in Explorer (#214): the focused session, or message.
        Command("properties", "&Properties...", "Alt+Enter"),
        # On or off (#312), for the message you're on in the messages list,
        # as Properties is; anywhere else the session. Ctrl+D is a browser's
        # bookmark key.
        Command("favorite", "Fa&vorite", "Ctrl+D", check=True),
        Command("copy_session_link", "Copy Session Lin&k...", "Ctrl+Shift+L"),
        # F2, as in Explorer (#93).
        Command("rename_session", "Re&name Session...", "F2"),
        Command("remote_control", "Remote &Control..."),
        SEPARATOR,
        Command("add_to_group", "Add to &Group...", "Ctrl+G"),
        Command("remove_from_group", "Remove from Gro&up..."),
        Command("manage_groups", "&Manage Groups..."),
        SEPARATOR,
        # Delete and Shift+Delete belong to the session list: as menu
        # accelerators they were window-wide, so Delete in the attachments
        # list hid the loaded session instead of removing the file.
        Command("hide_session", "&Hide Session", shown_key="Delete"),
        Command("bring_back_session", "&Bring Back Session"),
        Command("delete_session_permanently", "&Delete Session Permanently ({key})...",
                shown_key="Shift+Delete"),
        SEPARATOR,
        Command("agent_conversation_members", "Agent Conversation M&embers..."),
        Command("agent_conversation_handoffs", "Agent Conversation Hand-o&ffs..."),
    )),
    # The loaded chat, and replying to it (#575).
    Menu("&Chat", (
        Command("answer", "&Answer...", "Ctrl+Shift+A"),
        # A question about the chat that isn't added to it (#468).
        Command("ask_aside", "Ask As&ide...", "Ctrl+Shift+Y"),
        Command("stop_running_turn", "&Stop Running Turn", "Ctrl+."),
        # One background task ended, the turn kept (#468), beside the other
        # Stop (#596); enabled while there's work to stop.
        Command("stop_background_task", "Stop &Background Task..."),
        Command("turn_status", "&Turn Status", "Ctrl+Shift+T"),
        SEPARATOR,
        Command("insert_command", "Insert Command or S&kill...", "Ctrl+/"),
        Command("attach_files", "Attac&h Files...", "Ctrl+Shift+F"),
        # Saved prompts (#131). Ctrl+Shift+Enter belongs to the reply box.
        Command("prompts", "&Prompts...", "Ctrl+Shift+P"),
        Command("send_and_save_prompt", "Send and Sa&ve as Prompt...",
                shown_key="Ctrl+Shift+Enter"),
        # Steer (#238, #239): a reply-box key too.
        Command("steer", "Stee&r: Send into the Running Turn", shown_key="Ctrl+Alt+Enter"),
        # A reply from the loaded chat to another of yours (#248).
        Command("send_reply_to_another_chat", "Send Reply to Another &Chat...", "Ctrl+Shift+E"),
        SEPARATOR,
        # Back to a message of the loaded chat (#468), named for what each is
        # for (#596).
        Command("retry_from_here", "Retr&y from Here...", "Ctrl+Shift+Z", not_on_mac=True),
        Command("branch_from_here", "Branch &from Here"),
        # A new chat that carries on from this one, charged to the API key
        # (#658): how a chat is charged is fixed, so this is the way across.
        Command("continue_on_api_credits", "Continu&e on API Credits..."),
        # And the way back, once the plan's limit has reset (#707).
        Command("continue_on_subscription", "Continue on S&ubscription..."),
        SEPARATOR,
        # One long-lived chat, only its current topic sent (#780).
        Menu("T&opics", (
            Command("new_topic", "&New Topic", "Ctrl+Shift+M"),
            Command("next_topic", "Ne&xt Topic", "F8"),
            Command("previous_topic", "&Previous Topic", "Shift+F8"),
            Command("go_to_topic", "&Go to Topic..."),
            Command("reply_in_topic", "Reply &in This Topic"),
            Command("rename_topic", "&Rename Topic..."),
            Command("export_topic", "&Export Topic..."),
            Command("delete_topic", "&Delete Topic..."),
        )),
        # The loaded chat's own settings, together (#596). Their keys are
        # still window-wide with the submenu shut, as any menu item's are.
        Menu("Chat Setti&ngs", (
            Command("change_model", "Change &Model..."),
            Command("change_effort", "Change &Effort..."),
            Command("change_permission_mode", "Change &Permission Mode...", "Ctrl+Shift+O"),
            # What the chat may do without asking, and taking it back (#307).
            Command("chat_permissions", "&Chat Permissions...", "Ctrl+Shift+H"),
            # Agent, instructions, output style and more folders (#468).
            Command("chat_options", "Chat &Options..."),
        )),
    )),
    # Moving around, what the list shows, and reading (#575).
    Menu("&View", (
        Command("go_to_sessions", "Go to &Sessions", "Ctrl+1"),
        Command("go_to_messages", "Go to &Messages", "Ctrl+2"),
        Command("go_to_reply", "Go to &Reply", "Ctrl+3"),
        # To Express, and back to where you were (#824).
        Command("go_to_express", "&Go to Express", "Ctrl+4"),
        Command("go_to_status_bar", "Go to Status &Bar", "Ctrl+9"),
        SEPARATOR,
        # Radio items: a screen reader says which order is checked.
        Menu("S&ort Sessions", id="sort_sessions"),
        # Which sessions to list (#548): a filter of several categories that
        # combine, in place of #32's views, of which only one could be chosen.
        # A submenu, so Alt+V, H still leads there.
        Menu("S&how Sessions", (
            Command("filter_sessions", "&Filter Sessions...", "Ctrl+Shift+V"),
            Command("clear_filter", "&Clear Filter"),
        )),
        # What each row says, and in what order (#134).
        Command("session_list_columns", "Session List &Columns..."),
        # The same for the messages list (#845): who, the message, cost and time.
        Command("message_list_columns", "Message List Col&umns..."),
        # A row at the top of the list with what every chat is doing (#737).
        Command("express_toggle", "E&xpress", check=True),
        # Express's own order, apart from the session list's: radio items.
        Menu("Sort Ex&press", id="sort_express"),
        Command("show_tool_activity", "Show &Tool Activity", "Ctrl+T", check=True),
        Command("refresh", "Re&fresh", "F5"),
        SEPARATOR,
        Command("read_full_message", "R&ead Full Message"),
        Command("read_whole_chat", "Read Full Chat as a &Web Page", "Ctrl+Shift+W"),
        Command("find", "F&ind...", "Ctrl+F"),
        Command("find_next", "Find &Next", "F3"),
        Command("find_previous", "Find Pre&vious", "Shift+F3"),
        Command("find_in_all_sessions", "Find in &All Sessions...", "Ctrl+Shift+S"),
        Command("repeat_last_announcement", "Repeat &Last Announcement", "Ctrl+Shift+R"),
    )),
    # Lists and details about the chat, your AI accounts, and the app's
    # settings (#575).
    Menu("&Tools", (
        # One dialog, a tab per kind of thing in the chat (#279).
        Command("lists", "&Lists...", "Ctrl+Shift+I"),
        Command("links", "L&inks...", "Ctrl+L"),  # #190
        Command("tasks", "&Tasks...", "Ctrl+Shift+J"),  # #231
        Command("subagents", "Suba&gents..."),  # #468
        # The messages you've marked, from every chat (#312).
        Command("favorite_messages", "&Favorite Messages...", "Ctrl+B"),
        Command("changed_files", "Change&d Files...", "Ctrl+Shift+D"),
        Command("usage_and_context", "&Usage and Context...", "Ctrl+Shift+U"),
        # Every usage and spending figure for every provider, whichever chat
        # is loaded. Ctrl+Shift+4 is the $ key on a US keyboard; a Mac's
        # Cmd+Shift+4 takes a screenshot, so there it's Cmd+Option+4.
        Command("usage_and_spending", "Usag&e and Spending...", "Ctrl+Shift+4",
                mac_key="Ctrl+Alt+4"),
        SEPARATOR,
        Command("what_ai_knows", "What AI Knows &About You...", "Ctrl+Shift+K"),
        # A Claude chat's MCP servers and claude.ai connectors (#468).
        Command("connected_tools", "&Connected Tools (MCP)..."),
        Menu("Sig&n In", (
            Command("claude_sign_in", "&Claude Code..."),
            Command("codex_sign_in", "C&odex..."),
            Command("copilot_sign_in", "Co&pilot..."),
            Command("muse_sign_in", "&Muse Code..."),
        )),
        # A Claude API key and the limits on what it may spend (#658).
        Command("api_keys", "A&PI Keys..."),
        SEPARATOR,
        Command("sounds", "S&ounds..."),
        Command("mute_all_sounds", "&Mute All Sounds", "Ctrl+Shift+X", check=True),
        # Your own keys for any of these commands (#635).
        Command("customize_keyboard_shortcuts", "Customize &Keyboard Shortcuts..."),
        Command("settings", "&Settings...", "Ctrl+,", stock="preferences"),
    )),
    Menu("&Help", (
        Command("user_guide", "User &Guide"),
        Command("keyboard_shortcuts", "&Keyboard Shortcuts", "F1"),
        Command("sound_tutorial", "Sound &Tutorial..."),
        # Its label says the version running, or the update a check found
        # (#141); the window sets it (``ui_text.update_item_label``).
        Command("check_for_updates", "Check for &Updates...", fixed_key=True),
        Command("report_bug", "Report a &Bug..."),
        Command("about", "&About", stock="about"),
    )),
)


def walk(items=MENU_BAR) -> Iterator[Item]:
    """Every menu and item, depth first, separators included."""
    for item in items:
        yield item
        if isinstance(item, Menu):
            yield from walk(item.items)


def commands() -> Iterator[Command]:
    return (item for item in walk() if isinstance(item, Command))


def command(command_id: str) -> Command:
    for item in commands():
        if item.id == command_id:
            return item
    raise KeyError(command_id)


def plain_label(item) -> str:
    """A command's or menu's name as said: no access key, no dots, no key."""
    return item.label.replace("{key}", "").replace("&", "").replace("...", "").strip()


def menu_path(command_id: str) -> str:
    """Where a command is, as said: "Chat, Chat Settings, Change Model"."""
    def find(items, trail):
        for item in items:
            if isinstance(item, Menu):
                found = find(item.items, trail + [plain_label(item)])
                if found:
                    return found
            elif item is not None and item.id == command_id:
                return ", ".join(trail + [plain_label(item)])
        return ""
    for top in MENU_BAR:
        found = find(top.items, [plain_label(top)])
        if found:
            return found
    raise KeyError(command_id)


def access_key(label: str) -> str:
    """The letter after a single "&", lower case, or "" for none."""
    match = re.search(r"(?<!&)&([^&])", label)
    return match.group(1).lower() if match else ""


def menu_label(item: Command, platform: Optional[str] = None,
               key: Optional[str] = None) -> str:
    """The label wx is given: a shown key in brackets, or a tab and the
    accelerator, which is what a screen reader reads as the item's shortcut.
    ``key`` is the key in effect (#635), "" for none; None means the
    default."""
    platform = platform or sys.platform
    label = item.label
    if item.shown_key:
        shown = key_name(item.shown_key, platform)
        if "{key}" in label:
            return label.replace("{key}", shown)
        return f"{label} ({shown})"
    key = default_key(item, platform) if key is None else key
    # The default that isn't an accelerator on a Mac stays off there; a key
    # chosen in its place is an accelerator like any other.
    if key and not (item.not_on_mac and platform == "darwin" and key == item.key):
        return f"{label}\t{key}"
    return label.replace("{key}", "")


def with_key(label: str, key: str, platform: Optional[str] = None,
             default: str = "", not_on_mac: bool = False) -> str:
    """A context menu's own label for a command (its access key can differ
    from the menu bar's) with the command's key after a tab, or none."""
    platform = platform or sys.platform
    if not key or (not_on_mac and platform == "darwin" and key == default):
        return label
    return f"{label}\t{key}"
