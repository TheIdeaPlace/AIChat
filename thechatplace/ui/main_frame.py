"""The Chat Place's window: sessions, messages and reply, all in one view.

Accessibility decisions, and why
--------------------------------
* **One window, three parts, in Tab order** (issue #171): the sessions list,
  the loaded session's messages, then the reply box (or, for a desktop
  session, a read-only note and Open in Claude in the same place) and Send
  and Stop. Nothing is hidden behind a tab or a second screen: Shift+Tab
  from the messages goes back to the sessions list, still on the same
  session. Enter in the sessions list loads that session and moves to its
  messages; arrowing doesn't load anything.
* **Send and Stop never move** (issue #175). Both stay enabled, so Tab from
  the reply box is always Send, then Stop: Kelly tabs and presses Enter from
  habit, and a disabled Send once made that Tab land on Stop and cancel the
  turn. Send during a turn queues the message and sends it when the turn
  ends, as Claude Code does; Stop with nothing running just says so.
* **Both lists are ``wx.ListBox``.** One tab stop, arrow keys, and every item
  is one string a screen reader reads whole (IDT's chat app made the same
  choice). A session reads "title, repo, state, age"; a message reads
  "You:" or "Claude:" and the whole message in words, or its first line if
  Settings says so (``MessageRows``).
* **The full message opens from the list** (Enter, or the context menu) in a
  read-only multiline text box in a dialog, to read by line, word and
  character. Escape closes it, back on the same message.
* **Mnemonics stay off the menu bar's letters.** Menus are File, Session,
  Chat, View, Tools and Help (#575), so no control in the window uses Alt+F,
  S, C, V, T or H (a panel mnemonic would take the letter away from the
  menu). window_keys.KEYS lists the controls', and the window takes them
  itself from wherever the focus is (#795).
* **Refreshes do not move the reader.** The list is only rewritten where it
  changed, and the selection follows the same session, not the same row.
* **Announcements are spoken through the screen reader** (or a system
  voice) by the speech engine, never by moving focus, and also go to the
  status bar.
* **Claude waiting on you never pops up a dialog** (#187, #188). A
  permission request, question or plan is announced and the session shows
  as needing you; Ctrl+Shift+A opens it. A dialog appearing by itself would
  take keystrokes typed for the reply box, and a letter could press Allow.
  In each dialog Enter's default is the harmless choice (Deny, Send
  Answers, Keep Planning) and Escape answers later.
"""
from __future__ import annotations

import dataclasses
import os
import re
import shutil
import subprocess
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import date
from typing import Callable, Dict, Hashable, List, Optional, Set, Tuple

import wx

from ..changes import summary_text
from ..codeblocks import find_code_blocks
from .. import (__version__, about_you, announce, attachments, backup, build_info, bugreport,
               codex_signin, copilot_signin, muse_signin, signin, export, hub, links,
               platform_paths, properties, relay, usage, workplaces)
from ..commands import (MENU_BAR, Menu, command as find_command, default_key, menu_label,
                        menu_path as find_command_path, with_key)
from ..keymap import KeyMap, customizable, spoken as spoken_key
from ..claude_cli import (DEFAULT_PERMISSION_MODE, EFFORT_NOTE, EFFORTS, FILE_EDIT_TOOLS, MODELS,
                          PERMISSION_MODES, REMOTE_WAKE, PermissionRequest, remote_control_name, ResumeRefused, TurnEvent,
                          TurnRunner, allow_response, answer_questions_response,
                          build_fork_command, build_new_command, build_resume_command,
                          SESSION_INJECTED_PREFIXES, STRIPPED_VARS, child_environment,
                          deny_response, plan_held_response, is_stopped,
                          fetch_chat_choices, fetch_commands, usable_commands,
                          describe_elapsed, effort_label, mode_label, model_label,
                          model_matches, model_spoken, models_for, new_session_id,
                          normalize_permission_mode, CHROME_API, CHROME_OFF, CHROME_ON,
                          fable_in_plan, is_pinned_model, model_allowed, model_family,
                          overage_paused,
                          paused_family,
                          using_overage)
from .. import codex_long_messages, reply_costs, scheduled_waits, sound_events
from ..billing import COST_NOT_KNOWN, cost_more, cost_sentence
from .sound_host import SoundHost
from ..hub import (Snapshot, collect, fill_last_message, finished_turns,
                   forget_last_messages)
from .. import lists, subagents, tasklist
from ..session_controller import SessionController
from ..provider_storage import not_kept, why as save_problem
from ..providers.base import ConversationReader
from ..providers.discovery import UNAVAILABLE
from ..providers.claude import ClaudeConversations
from ..providers.imported import IMPORTED, ImportedChats
from .. import imported_store
from ..own_store import OwnSession, OwnSessionStore
from ..search import Target, search_sessions
from ..groups import GroupStore
from ..prompts import (MAX_NAME as PROMPT_NAME_MAX, PromptStore, clean_text as clean_prompt_text,
                       suggested_name)
from ..favorites import WHERE as FAVORITES_WHERE, FavoritesStore
from ..hidden import HiddenStore, ToolActivityStore
from ..links import claude_link
from ..titles import MAX_TITLE, TitleStore, clean_title
from ..sessions import (FIELD_ACTIVITY, FIELD_LAST_MESSAGE, FIELD_STARTED, IDLE,
                        NEEDS_YOU, OWN, SORT_ORDERS,
                        SORT_SPOKEN, STOPPED_DETAIL,
                        WORKING, STATUS_UNAVAILABLE, provider_label,
                        SessionInfo, field_short_name, end_sentence, LISTED_PROVIDERS, RUNTIME_PROVIDERS, home_app,
                        sort_sessions, state_with_detail)
from .. import session_filter as sf
from .filter_dialog import SessionFilterDialog
from ..speech import API_NOTICE_SOUND, ANNOUNCE_FULL, NOTIFY_ALL, NOTIFY_OFF, SpeechSettings, default_options, list_speech_options, speaker, strip_for_speech
from .. import window_keys, workplaces
from ..message_columns import (DEFAULT_MESSAGE_FIELDS, MESSAGE_FIELDS, REQUIRED_MESSAGE_FIELDS,
                               clean_message_fields)
from ..transcript import latest_relocation
from ..transcript import (ASSISTANT, COMPACTION, COMMAND_ERROR, COMMAND_OUTPUT, ERROR,
                          PEER, PERMISSION_NOTICE, PLAN, QUESTION, QUEUED, STEERING, TAIL_KINDS, TOOL, TOPIC, USER,
                          ChatMessage,
                          clean_command_output, turn_length_ms)
from ..updater import (AVAILABLE, FAILED, CheckResult, UpdateService, installed_notice,
                       gone_portable_folders, portable_update_record, portable_update_started,
                       release_notes_url)
from . import clipboard, gtk_a11y, mac_a11y, muse_workers, paste
from .sizes import dialog_size, dip
from .typing_box import TypingBox
from .a11y import (set_accessible_name, set_list_description, set_list_items_accessible,
                   set_voiceover_menu)
from ..list_model import Landing, ListState, Row, unique_keys
from .list_control import AccessibleList, Policy
from .notify import Notifier
from .statusbar import StatusParts
from .codex_chats import CodexChats
from .relay_chats import RelayChats
from .rewind_chats import RewindChats
from .topic_chats import TopicChats
from . import rewind_chats
from .. import rewind
from .session_tools_host import SessionToolsHost
from .agent_chats import AgentChats
from .express import ExpressView
from .favorites_host import FavoritesHost
from ..express import EXPRESS_KEY, ORDER_LIST as EXPRESS_ORDER_LIST, heading as express_heading
from .subagent_host import SubagentsHost
from .keys_dialog import KeyboardShortcutsDialog, event_key
from .live_turns import LiveTurns
from .claude_extras import ClaudeExtras
from ..aside import AsideRunner  # noqa: F401 - tests stand in for it here
from ..agents import AGENTS, AgentConversationStore, provider_name as _agent_provider_name
from ..providers.agents import AgentConversations
from .permission_hosts import ClaudePermissions, CodexPermissions, CopilotPermissions, MusePermissions
from .message_rows import MessageWords, prepare_words
from .mcp_host import ClaudeConnectedTools
from ..claude_mcp import (ElicitationRequest, elicitation_response, init_servers,
                          is_web_url, problems_short, problems_text)
from ..rendering import html_page, message_page
from ..ui_text import (answer_words, markdown_as_text, set_your_keys, shortcuts_html, update_item_label,
                       your_key,
                       update_item_spoken, key_name)
from .dialogs import (ALLOW, ALLOW_SESSION, ID_PLAIN_TEXT, PLAN_HOLD, AboutYouDialog, BackupScheduleDialog,
                      ConnectedToolsDialog, ElicitationDialog,
                      ExportChatsDialog, RestoreChooserDialog,
                      ChatPermissionsDialog,
                      FindResultsDialog,
                      FormattedMessageDialog, ListsDialog, WrappingText,
                      BugReportDialog, CommandPickerDialog, MessageDialog, MuseLoginDialog,
                      NewSessionDialog, PermissionDialog, PlanDialog,
                      ManageGroupsDialog, PromptsDialog, QuestionDialog, SessionColumnsDialog,
                      PropertiesDialog, SettingsDialog, ShortcutsDialog, UpdateInstalledDialog, UsageDialog,
                      formatted_view_available, FORMATTED_BROKEN_TEXT, show_formatted_page, press_focused_button_on_a_mac,
                      remove_whole_chat_page,
                      ask_yes_no, single_choice_dialog)

APP_NAME = "The Chat Place"
_MUSE_HISTORY_STATUS = "Muse Code history is unavailable. Try refreshing."
_MUSE_NO_HISTORY_STATUS = "Muse Code didn't give this chat's history. Try refreshing."
_MUSE_HISTORY_FEEDBACK = (
    "Muse Code history is unavailable. Existing messages remain available; try refreshing.")


def provider_name(provider: str) -> str:
    """Return the UI name for a provider, including listed Muse history."""
    return provider_label(provider) if provider == "muse" else _agent_provider_name(provider)


#: Said for Approve, Don't Start (#738), and how _apply_answer knows that
#: button was pressed: its answer is a deny, like Keep Planning's.
PLAN_HELD_SAID = "Plan approved. Claude won't start on it."
#: An API chat with no key kept (#658): the message stays in the reply box.
NO_API_KEY = ("This chat is charged to API credits, but there's no Claude API key. Add one "
              "with Tools, API Keys.")
#: Remote Control in a chat on API credits (#658): it's a claude.ai feature,
#: so it's never turned on there.
REMOTE_NOT_ON_API = ("Remote Control isn't available in chats on API credits, so {title} "
                     "can't be reached from claude.ai or your other devices. It works in chats "
                     "on your Claude subscription.")


def _dollars(amount: float) -> str:
    """Dollars as the status bar shows them (#658): "$0.42", "$12.30", and
    a whole amount, as limits usually are, without cents: "$190"."""
    cents = int(round(max(0.0, amount or 0.0) * 100))
    return f"${cents // 100:,}" if cents % 100 == 0 else f"${cents // 100:,}.{cents % 100:02d}"


# Scheduled backups (#437): how often to look whether one is due, and how
# long after starting to look first (after the first list and sign-in checks).
BACKUP_CHECK_MS = 10 * 60 * 1000
def _muse_provider(speech, store):
    """Muse Code's provider, or None while its preview is off or it isn't
    installed. A preview, off until turned on in Settings, as Copilot's is:
    off, nothing of Muse Code's is looked for, started or read (#701).

    History and execution stay on separate lazy hosts: neither starts Muse
    or requests authentication until first use. Git's OpenSSL choice goes to
    the chats' Muse process (not history's). It's taken now, so a change
    counts from the next start, as Settings says. The program found here
    isn't kept: Muse Code updates itself while the app runs and can remove
    the old one, so each host looks for the current one as it starts (one
    already running stays on its build until then). ``store()``: the app's
    own chats, where each Muse Code chat's options are kept."""
    if not speech.muse_enabled or not platform_paths.find_muse().path:
        return None
    from ..providers.muse import MuseProvider
    from ..providers.muse_connection import ManagedMuseExecution
    muse = MuseProvider(execution=ManagedMuseExecution(git_openssl=speech.muse_git_openssl))
    muse.set_owned_persistence(lambda record: store().update(
        record.cli_session_id, provider="muse",
        provider_options=dict(record.provider_options)))
    return muse


def _muse_preview_off(platform=None) -> str:
    """Said where Muse Code would be, while its preview is off (#701), with
    the tab it's on (#939) and their keys. A Mac has no access keys, and
    Option and a letter types a character there, so it names them alone."""
    if (platform or sys.platform) == "darwin":
        return ("Muse Code's chats are a preview, off until you turn it on: Tools, Settings, "
                "Chats tab, Include Muse Code chats, then restart The Chat Place.")
    return key_name("Muse Code's chats are a preview, off until you turn it on: Tools, Settings, "
                    "Chats tab (Alt+H), Include Muse Code chats (Alt+Q), then restart The Chat "
                    "Place.", platform)
#: How long closing waits for the image worker's current file (#701): long
#: enough for one screenshot, not for a slow network share.
IMAGE_CLOSE_WAIT = 2.0
BACKUP_STARTUP_DELAY_MS = 2 * 60 * 1000
LIST_REFRESH_MS = 5000
#: How often the window looks for a link another copy handed it (#144).
LINK_CHECK_MS = 1000
UPDATE_CHECK_DELAY_MS = 4000
#: Claude Code's sign-in is checked this often while the app is open (#1009).
SIGN_IN_CHECK_MS = 24 * 60 * 60 * 1000
#: How long a bug report's gathered sign-ins stay usable when they arrived
#: while another dialog was open (#464).
BUG_REPORT_FRESH_SECONDS = 120
#: The update-installed notice (#141) waits this long after the window is
#: made, then until the window is active with no dialog in front of it,
#: trying every UPDATE_NOTICE_RETRY_MS for up to UPDATE_NOTICE_TRIES times.
UPDATE_NOTICE_DELAY_MS = 1500
UPDATE_NOTICE_RETRY_MS = 1000
UPDATE_NOTICE_TRIES = 1800
APPLY_SPEECH_WAIT_S = 4.0
CHAT_REFRESH_MS = 2000
#: What an empty messages list says while its chat loads: never a row.
LOADING_MESSAGES = "Loading messages\u2026"
#: How long a chat may take to load before that's said (``_say_loading``).
LOADING_SAY_MS = 400
#: Tool calls and in-between text are gathered this long, then said together (#12).
ACTIVITY_DELAY_MS = 1200
#: How often a long Find in All Sessions says how far it's got (#109).
FIND_ALL_PROGRESS_MS = 10_000
#: How long results said but not yet looked at wait for Ctrl+Shift+S (#109).
FIND_ALL_KEEP_S = 600

_REPLY_KINDS = (ASSISTANT, QUESTION, PLAN, ERROR)


#: The read-only note where a desktop app session's reply box would be.
_DESKTOP_NOTE = (
    "This session belongs to the Claude desktop app, so you reply to it "
    "in Claude. The Chat Place only reads it: sending from here while the "
    "desktop app has it open could run two turns at once and tangle "
    "the conversation. Open in Claude switches the desktop app to it. "
    "Continue Here starts a Chat Place copy of it, with the whole "
    "conversation so far, that you can reply to here; the desktop app "
    "session isn't changed.")
#: A chat restored from a backup (#436).
_IMPORTED_NOTE = (
    "This chat was restored from a backup, so it's read-only: you can read, find, "
    "export and list its changes, not continue it. Delete Session Permanently removes "
    "The Chat Place's copy of it, nothing else.")
_KEPT_NOTE = (
    "The original Claude transcript is gone. You are reading The Chat Place's kept copy. "
    "This copy is read-only: it cannot send messages or Continue Here. If the chat was started "
    "in The Chat Place, Chat, Topics, New Topic starts a new conversation in it. Back Up Now includes "
    "it; keep a backup elsewhere to protect it if this computer is lost.")
#: The same for a Cowork session (#91), which can't be continued here.
_COWORK_NOTE = (
    "This is a Cowork session in the Claude desktop app, so you reply to it "
    "in Claude. The Chat Place only reads it. Open in Claude switches the "
    "desktop app to it. Cowork keeps its conversation inside the desktop app's "
    "own folders, so it can't be continued here.")
#: The same for a session started by typing claude in a terminal (#158).
_TERMINAL_NOTE = (
    "This session was started by typing claude in a terminal, so you reply to "
    "it there. The Chat Place only reads it: sending from here while the "
    "terminal has it open could run two turns at once and tangle the "
    "conversation. Continue Here starts a Chat Place copy of it, with the "
    "whole conversation so far, that you can reply to here; the terminal "
    "session isn't changed.")


def _no_options():
    """Chat Options of a dialog that has none (#468): nothing chosen."""
    from ..chat_options import ChatOptions
    return ChatOptions(), []


def _options_fields(options, folders) -> dict:
    """OwnSession fields for a new chat's Chat Options (#468): its agent,
    instructions and style, and its more folders kept as Allow for This Chat
    keeps folders, so Chat Permissions lists them."""
    now = int(time.time() * 1000)
    return dict(agent=options.agent, instructions=options.instructions,
                output_style=options.output_style, allowed_dirs=list(folders),
                allowed_dirs_at={folder: now for folder in folders})


def kind_name(info: SessionInfo) -> str:
    """What a session is, for "<title> is a terminal session: ...". """
    kind = info.kind_label
    article = "an" if kind[0].lower() in "aeiou" else "a"
    return f"{article} {kind}"


#: The narrowest the lists go. Without it a list's minimum is its longest row
#: (see session_list in _build_ui).
LIST_MIN_WIDTH = 200
#: The messages list's line when there are no sessions to choose (#182).
#: Short enough to fit the list at the window's usual size, as a list's rows
#: don't wrap.
def no_sessions_yet() -> str:
    """The line, with New Session's key in effect (#635)."""
    return ("No sessions yet. Start one with File, New Session ("
            + key_name(your_key("Ctrl+N"))
            + "), in a supported desktop app or in a terminal.")


#: The line with the default key, as most tests have it.
NO_SESSIONS_YET = no_sessions_yet()


#: Keys of the rows after the conversation: queued and steered messages, and
#: notices, and a queued message just sent from the row you were on, until
#: the chat has it (#822). New messages go in before them (#50, #238).
TAIL_PREFIXES = ("queued:", "steering:", "notice:", "sent:")
#: The messages list's row when it shows a line in place of messages ("No
#: messages yet."). None of the chat's, so a command on it says there's no
#: message selected.
NOTE_ROW = ("note",)
#: What the messages list says of itself with no rows.
NO_MESSAGES = "No messages"


#: Retry from Here's default key (#468, #596) is a menu accelerator, except
#: on a Mac, where Cmd+Shift+Z is Redo: there the messages list takes it
#: itself (_on_char_hook). A key you give it is an accelerator anywhere (#635).
_RETRY = find_command("retry_from_here")


def runner_online_only(runner) -> bool:
    """A Claude runner kept open, idle, only so its chat stays online for
    Remote Control (#118): nothing Claude set for later holds it."""
    if not getattr(runner, "waiting_for_waits", False):
        return False
    held = getattr(runner, "held_waits", None)
    until = getattr(runner, "online_until_now", None)
    try:
        if callable(held) and held():
            return False
        return callable(until) and until() is not None
    except Exception:  # noqa: BLE001 - a count must not fail
        return False


class MainFrame(CodexChats, RelayChats, RewindChats, AgentChats, SessionToolsHost, SubagentsHost,
                 LiveTurns, ClaudeExtras, SoundHost, ExpressView, FavoritesHost, TopicChats,
                 wx.Frame):
    def __init__(self, store: Optional[OwnSessionStore] = None,
                 updates: Optional[UpdateService] = None,
                 check_updates_at_start: bool = True,
                 sessions: Optional[SessionController] = None):
        super().__init__(None, title=APP_NAME, size=_fitting_size(1000, 720))
        self.store = store or OwnSessionStore()
        self._provider_cleanup = None
        self._provider_cleanup_failed = False
        self.groups = GroupStore()
        self.prompts = PromptStore()  # saved prompts (#131)
        self.keymap = KeyMap()  # your keyboard shortcuts (#635), before the menus
        self.hidden = HiddenStore()
        self.favorites = FavoritesStore()  # chats and messages (#312)
        # The sessions Show Tool Activity is on for: it's each session's own (#162).
        self.tool_activity = ToolActivityStore()
        # How many connected tools each provider's chat had when Connected
        # Tools last read it, so an empty list can say "The last Claude chat
        # you checked has 4" (#746). Kept for this run only.
        self.connected_tool_counts = {}
        self.titles = TitleStore()  # names given to desktop app sessions (#93)
        # Folders taken off New Session's recent list (#215).
        self.recent_removed = workplaces.RemovedFolders()
        # As packed: a test build ("0.6.4-bld05") is offered the real 0.6.4.
        self.updates = updates or UpdateService(build_info.packed_version())
        self._update_busy = False
        # The newer version the last check found, "" if none (#141): Help's
        # update item says it.
        self._update_available = ""
        self._menu_open = False  # a menu is open: no dialog over it (#141)
        self._menus_open = 0  # Linux: how many, submenus included (#230)
        #: A context menu of ours is open over a list (#826).
        self._popups_open = 0
        #: The last snapshot was dropped as read while a turn began or ended,
        #: and read again (#855); the next one is used whatever.
        self._snapshot_reread = False
        #: Providers whose discovery newly failed in a dropped snapshot, still
        #: to be said (#855).
        self._failed_owed: set = set()
        self.speech = SpeechSettings.load()
        # Which chats the session list shows (View, Show Sessions, Filter
        # Sessions, #548). None while it's still to be made from the view an
        # older release saved (#32), which waits for the first snapshot: an
        # old group view needs every group's name, the desktop app's too.
        self._filter: Optional[sf.SessionFilter] = sf.SessionFilter.from_json(
            self.speech.session_filter)
        #: The session list's description as last set (``_update_list_description``).
        self.session_list_description = ""
        self._codex_states = {}
        self._codex_drafts = {}
        self._long_message_files = {}  # key -> {temp path: entry} (#625)
        self._codex_preparing = {}
        self._codex_preparation_running = set()
        self._codex_send_pending = {}
        #: Chats whose message is having its images readied (#701): a send on
        #: its way, counted in _codex_send_pending too.
        self._codex_readying = {}
        self._codex_policy_pending = set()
        self._codex_delayed_updates = {}
        self._codex_finished = set()
        # A Stop Codex hasn't confirmed yet (#915): its check, by chat.
        self._codex_stop_watch = {}
        # Codex chats Delete Session Permanently is waiting on (#634): sends
        # and a second delete are refused until Codex answers.
        self._codex_deleting = set()
        # Send Reply to Another Chat (#248): which chat last sent a reply to
        # which (to offer sending back first), and a message waiting for a
        # Codex chat to be ready.
        self._relay_partners: Dict[str, str] = {}
        self._relay_waiting: Dict[str, str] = {}
        self._express_init()  # Express (#737)
        if sessions is None:
            # Chats restored from a backup (#436): their own read-only backend.
            self._imported = ImportedChats()
            providers = [ClaudeConversations(), self._imported]
            if self.speech.includes_codex():
                from ..providers.codex import CodexProvider
                providers.append(CodexProvider(execution=True, session_tools=True,
                    on_update=lambda state: wx.CallAfter(self._on_codex_update, state)))
                from ..providers.codex_api import CodexApiProvider
                providers.append(CodexApiProvider(
                    on_update=lambda state: wx.CallAfter(self._on_owned_update, 'codex-api', state),
                    on_event=lambda event: wx.CallAfter(self._on_codex_api_event, event)))
            if self.speech.copilot_enabled:
                from ..providers.copilot import CopilotProvider
                # Its runtime starts no Copilot until a chat is created or
                # opened; only chats this app owns can be sent to (#352).
                providers.append(CopilotProvider(execution=True,
                    on_update=lambda state: wx.CallAfter(self._on_owned_update, "copilot", state)))
            muse = _muse_provider(self.speech, lambda: self.store)
            if muse is not None:
                # What the chats' process has, for Settings' restart message.
                self._muse_git_started = self.speech.muse_git_openssl
                providers.append(muse)
            sessions = SessionController(providers)
        self.sessions = sessions
        if not hasattr(self, "_imported"):
            # A controller handed in (tests) lists no imported chats, but a
            # restore still has somewhere to keep them.
            self._imported = ImportedChats()
        # Agent conversations (#248): their record, and a backend that reads
        # their members through the controller. What each is waiting for
        # lives here, not in the record: (provider, native id) -> (conversation
        # id, hand the reply on), members that asked you something mid-turn,
        # each member's and each conversation's last reply (repeat check), and
        # messages waiting for a Codex member to be ready.
        self.agents = AgentConversationStore()
        self.sessions.add_provider(AgentConversations(
            self.agents, self._agent_member_info, self.sessions.open_reader))
        self._agent_awaiting: Dict[tuple, tuple] = {}
        self._agent_asked: set = set()
        self._agent_last_reply: Dict[tuple, str] = {}
        self._agent_last_heard: Dict[str, str] = {}
        self._agent_codex_waiting: Dict[str, list] = {}
        # Export Chats (#461): the running export, and this run's last format and folder.
        self._export_many_job: Optional[dict] = None
        self._export_many_format, self._export_many_folder = export.MARKDOWN, ""
        # The last refusal noted for each (conversation, member), until a
        # hand-off to it goes (#448).
        self._agent_send_refusals: Dict[tuple, str] = {}
        self._agent_unconfirmed: set = set()
        self._agent_last_sent: Dict[tuple, str] = {}
        #: The latest messages the conversation sent each member, so a Stop
        #: that gives waiting ones back can tell its own from yours (#369).
        self._agent_sent_texts: Dict[tuple, list] = {}
        #: Per running Claude chat: the text it wrote since its last tool,
        #: and whether a tool has come since, so a question can show what
        #: Claude said just before asking it (#415).
        self._turn_said: Dict[str, tuple] = {}
        self._agent_codex_preparing: set = set()
        self._agent_answered_early: set = set()
        #: Members whose reply's sound waits for their conversation to say
        #: whether it was handed on or waits for you (#248).
        self._agent_sound_owed: set = set()
        #: The files each member's running turn has edited (phase 3).
        self._agent_turn_files: Dict[tuple, list] = {}
        #: Members that refused you mid-turn (an approval doesn't pause
        #: automatic hand-offs; a refusal does), and which members have
        #: replied since your last message (DONE waits for them all).
        self._agent_refused: set = set()
        self._agent_spoke: Dict[str, set] = {}
        #: With three, the replies each member hasn't heard yet, which go with
        #: the next message it's sent; and what the last one carried.
        self._agent_unseen: Dict[tuple, list] = {}
        self._agent_planning: set = set()
        #: Of those, plans approved but not to be started (#738).
        self._agent_plan_held: set = set()
        self._speech_options = None
        threading.Thread(target=self._probe_speech, daemon=True).start()
        # A screen reader that's running but can't be reached is reported, not
        # covered by a Windows voice (#98).
        speaker.on_problem = lambda reason: wx.CallAfter(self._on_speech_problem, reason)
        if gtk_a11y.IS_LINUX:
            # Orca before 49 takes announcements only from the active window.
            speaker.window_announcer = self._announce_through_window
            # GTK's key for the menu bar is F10; on Windows it's Alt on its own.
            gtk_a11y.watch_alt_tap(self, lambda: wx.CallAfter(
                lambda: self and gtk_a11y.press_menu_bar_key(self)))

        self._pool = ThreadPoolExecutor(max_workers=3, thread_name_prefix="hub")
        #: Muse Code's requests, and Stop's, so one that has stopped
        #: answering holds up no other chat (#701): see muse_workers.
        self._muse_pool, self._muse_stop_pool = muse_workers.make_pools()
        #: Readying a Muse Code message's images (#701): seconds of work, kept
        #: off the shared workers.
        self._image_pool = ThreadPoolExecutor(max_workers=1, thread_name_prefix="images")
        #: Set as the app closes: image work stops, rather than run on in wx.
        self._image_stop = threading.Event()
        self._image_futures = set()  # the image worker's jobs (#701)
        self._snapshot = Snapshot()
        self._snapshot_busy = False
        self._previous_states: Dict[str, str] = {}
        self._first_snapshot = True
        #: What each row was last written from, apart from its age and last
        #: message, and that last message: so a refresh can tell when the
        #: row under the reader changed only in those (#146).
        self._row_basis: Dict[str, Tuple[str, str]] = {}
        self._runners: Dict[str, TurnRunner] = {}
        #: How many Claude chats may keep their process open for Claude's
        #: waits at once (#749, Part 2): Settings' limit, read as each asks.
        #: How many chats waiting for checks an update's question named (#749).
        self._update_scheduled_ok = 0
        self._wait_slots = scheduled_waits.WaitSlots(
            lambda: getattr(self.speech, "wait_limit", scheduled_waits.DEFAULT_WAIT_LIMIT))
        #: Chats whose Stop said already which of Claude's waits it ends
        #: (#749): the turn's end doesn't say it again.
        self._stop_said_waits: set = set()
        #: Chats only online for Remote Control that Stop, or turning Remote
        #: Control off, is taking offline (#118): idle, with no "online
        #: until", while the process ends, and said then as neither a
        #: failure nor a reply.
        self._going_offline: set = set()
        #: Chats stopped because a folder was taken away in Chat Options
        #: while they waited for Claude's checks (#749): their end is said
        #: as that, after the change's own confirmation, not as a failure.
        self._options_stopped: set = set()
        #: API chats whose first send this run was confirmed (#658), once a
        #: message really went (#663), and those confirmed with a message
        #: on its way.
        self._api_confirmed: set = set()
        self._api_confirm_pending: set = set()
        self._unpriced_confirmed = {}
        #: An API turn's cost already said (with an answer that left
        #: background work running), so its end says only what's more (#663).
        self._api_cost_said: Dict[str, float] = {}
        #: The same for the cost kept as a reply's last line (#692),
        #: whatever Settings says about saying it: (the reply, its cost).
        self._reply_cost_said: Dict[str, tuple] = {}
        #: The reply costs the loaded chat's messages last had (#692): a
        #: change shows even when the transcript itself didn't change.
        self._chat_costs_shown: Optional[tuple] = None
        self._chat_costs_pending: Optional[tuple] = None
        #: A send's read-back in an API chat, held until the runner has
        #: really written the message, then said with "on API credits" in
        #: it (#663): "Sent on API credits to Budget: …".
        self._api_read_back: Dict[str, str] = {}
        self._denials: Dict[str, List[str]] = {}
        #: What needed you (refusals, an error) in a reply said while the
        #: turn waited on background work (#161): not said again at the
        #: turn's end, but the session is still left needing you.
        self._said_problems: Dict[str, str] = {}
        self._pending_refresh: Optional[bool] = None
        # Set once the window is closing (_on_close). Its destruction waits
        # for idle time, so a menu VO+Shift+M scheduled just before Cmd+Q
        # would otherwise still open, on a hidden window that has stopped.
        self._closing = False
        #: Delayed calls made with ``_later``, which stop_timers stops (#766).
        self._delayed: set = set()
        self._properties_busy = {}  # key: chat whose history Session, Properties is reading (#214)
        # Each provider's command-line version for bug reports (#464), found
        # in the background; "checking" until then.
        self._cli_versions: Dict[str, str] = {}
        self._once_answered: Optional[List[Callable[[], None]]] = None  # _ask_then
        self._filter_unsaved = ""  # why the filter in use couldn't be saved (_filter_said)
        self._row_kept = False  # a row the view leaves out, kept as you're on it
        self._bug_report_busy = False  # gathering a report's sign-ins (#464)
        # (when, sign-ins, install) gathered while another dialog was open.
        self._bug_report_ready = None
        # Slash commands and skills per folder (#23), fetched in the background.
        self._commands: Dict[str, List[dict]] = {}  # by _folder_key
        self._commands_fetching: set = set()
        self._commands_waiting: Dict[str, list] = {}
        self._last_announcement = ""

        # Session view state.
        self._open: Optional[SessionInfo] = None
        self._open_generation = 0
        self._reader: Optional[ConversationReader] = None
        self._reader_busy = False
        #: The load (``_open_generation``) and chat key a read on Muse Code's
        #: workers is for, while it's the one that's running; None for any
        #: other read.
        self._muse_read: Optional[tuple] = None
        #: Load -> chat key of Muse Code reads still running when another
        #: chat's was started without waiting for them. Their chat isn't read
        #: again until they end, and what they end with is shown only if
        #: you're back in it (_load_read).
        self._left_reads: dict = {}
        #: (chat key, result, words) of an old read that isn't shown unless
        #: the next one fails (_load_read); then the opening it was shown in
        #: and its messages' keys, until a good read.
        self._kept_read = self._kept_shown = None
        #: The opening a Muse Code turn last ended in, its reply left to the
        #: reader to say, and whether the read running began after that.
        self._muse_turn_done, self._read_after_turn = None, False
        #: As _kept_shown, once a good read has said only how many messages
        #: it added: one may be the reply of a turn whose end isn't known yet.
        self._kept_unsaid = None
        self._chat_refresh_pending = False
        self._chat_messages: List[ChatMessage] = []
        self._chat_loaded = False
        #: The loaded chat's history has been read successfully, or is known
        #: to be empty: a steered message's row is counted against it, so
        #: Steer waits for this (#410). The session-id rename keeps it: the
        #: history is the same.
        self._history_known = False
        self._compaction_notices = {}
        self._compaction_tokens = {}
        self._command_speech = {}
        self._show_activity = False
        self._drafts: Dict[str, str] = {}  # unsent reply text, per session
        self._aims = {}  # the topic it's for, if not the current one (#780), per chat
        # Sent during a turn, in order; they go together when it ends (#50).
        self._queued: Dict[str, List[str]] = {}
        #: Queued messages just sent from the row you were on (#822): the
        #: session, the text, and how many of your messages the chat had then.
        #: Its row stays, as it was, until the chat has your message, so
        #: you're kept on it (``_sent_queued_row``).
        self._sent_queued: Optional[list] = None
        #: Steered messages not yet in the chat's own history (#238, #239),
        #: by the key its queue uses: [text, where it is, how many of your
        #: messages had that text when it was steered, and once its turn is
        #: over, the history read it ended at (else None)]. Shown as rows
        #: after the messages until the history has one more.
        self._steered: Dict[str, List[list]] = {}
        #: Chat history reads so far: a steer whose turn ended is settled by
        #: the first read after that, not one already under way (#410).
        self._history_reads = 0
        # A foreign Muse host can disappear between reads. Keep its last good
        # transcript visible, and announce each error once per session until
        # a later read succeeds: what was said, so a different one (no
        # history, with Muse Code's reason, after an outage) is said too.
        self._muse_history_error_keys: Dict[str, str] = {}
        self._attachments: Dict[str, List[str]] = {}  # per session, for its next message
        self._aside_histories: Dict[tuple, list] = {}  # Ask Aside's, while the app is open
        self._whole_chat_building = False
        self._row_usage_busy = False  # reading a chat that isn't open for Usage and Context
        # Search (#21): text the session list is filtered by, and the last
        # text looked for in the messages.
        self._session_search = ""
        self._find_text = ""
        # Find in All Sessions (#109): the last text, whether a search is
        # running, and the message to select once a session it chose loads.
        self._find_all_text = ""
        self._find_all_busy = False
        self._find_all_cancel = False
        self._find_all_done = 0
        self._find_all_focus = None
        # Results said but not yet shown: (when, results). They're kept for
        # FIND_ALL_KEEP_S, and dropped when the list's view changes.
        self._find_all_waiting = None
        self._find_all_run = 0
        self._find_all_timer = None
        self._select_on_load = None  # a search result, until its session loads
        self._key_command = False  # in _on_char_hook: a command it runs is a key's
        #: The message you were on when you left the chat Go to Express has
        #: just reopened (#824), until it loads: its key, then _message_here.
        self._land_on_load: Optional[tuple] = None
        # Usage limits and context (#19): the latest limits any turn reported
        # (they're the account's), each own session's context window, and
        # what's been warned about already, so it's said once.
        self._limits: Optional[dict] = None
        #: The latest usage report from a turn on Fable (#722): its own allowance.
        self._fable_limits: Optional[dict] = None
        #: The Claude plan Claude Code is signed in to (``subscriptionType``,
        #: #722), "" until the sign-in check says: whether Fable is offered.
        self.claude_plan = ""
        self._windows: Dict[str, int] = {}  # by session id
        self._model_windows: Dict[str, int] = {}  # by model, from any turn of ours
        self._warned: set = set()
        # The loaded session's turn ended: say what it changed once its
        # transcript has been read (#18). Its file changes and turn count,
        # copied with its messages, and how many changes have been said.
        self._changes_due = False
        self._chat_edits: list = []
        #: Shell commands Claude ran in the loaded chat (#279).
        self._chat_commands: list = []
        #: Claude's task list in the loaded chat (#231), and each task's
        #: status when last read, to tell when one is marked done.
        self._chat_tasks: list = []
        #: None until a read has found a list: that read is the baseline, so
        #: a failed first read never makes the next one announce every task.
        self._task_statuses: Optional[dict] = None
        #: The Lists tab used last, where Ctrl+Shift+I opens (#279).
        self._lists_category = lists.CODE
        self._chat_turns = 0
        self._edits_said = 0
        self._notifier = Notifier(self._go_to_session, APP_NAME)
        # What Claude is waiting for you to answer, per session, oldest first
        # (#187, #188). The turn is paused until each is answered.
        self._pending: Dict[str, List[PermissionRequest]] = {}
        # Muse Code approvals announced by the owned-chat poller, per
        # (native id, request id): answered here, in Muse Code, or by Stop.
        self._muse_approvals: Dict[tuple, object] = {}
        self._muse_monitors: Dict[str, threading.Event] = {}
        self._muse_runtime: Dict[str, dict] = {}
        #: Messages waiting for a Muse Code chat's turn, by chat (MuseQueue).
        self._muse_queued: Dict[str, list] = {}
        # For a Muse Code turn's sounds (#701): the watch that saw each chat's
        # turn at work, its turn id for your Stop, requests answered here
        # that Muse Code still lists for a moment, and requests announced
        # before a check failed, put back quietly when listed again.
        self._muse_turn_seen: Dict[str, threading.Event] = {}
        self._muse_turn_ids: Dict[str, str] = {}
        self._muse_answered: set = set()
        self._muse_announced: set = set()
        # The chats being compacted, one entry for each /compact (#701).
        self._muse_compacting: Dict[object, str] = {}
        #: Each provider warning said this run (provider_notices, #701).
        self._notices_said: Dict[str, str] = {}
        # Muse Code requests answered in The Chat Place, per native id, oldest
        # first, for Lists Approvals: (request id, decision text).
        self._muse_decisions: Dict[str, list] = {}
        #: The messages list's rows as last given: each row's message key, its
        #: row's own key (``_row_keys``), its message by that, and the first
        #: line each was last given with. All empty for a line in their place.
        self._chat_keys: List[str] = []
        self._chat_row_keys: List[Hashable] = []
        self._chat_shown: Dict[Hashable, ChatMessage] = {}
        self._chat_first_lines: Dict[Hashable, str] = {}
        self._announce_load = False  # say "Loaded X" once its chat arrives
        # Activity in the open session waiting to be said (#12).
        self._activity: List[tuple] = []
        self._activity_timer = None
        # A thechatplace:// link to open once the session list has been read
        # and no dialog is in front (#144), and whether that wait was said.
        self._pending_link: Optional[str] = None
        self._link_wait_said = False
        self._link_came_forward = False  # once per link, never every tick

        self._build_menu()
        self._build_ui()
        # The saved filter in the list's description from the start (#548).
        self._update_list_description(0)
        self._build_status_bar()
        icon = platform_paths.app_icon_path()
        if icon.is_file():
            self.SetIcons(wx.IconBundle(str(icon)))  # title bar and Alt+Tab (#64)
        self._status("Loading sessions…")
        self.Bind(wx.EVT_CHAR_HOOK, self._on_char_hook)
        self.Bind(wx.EVT_CLOSE, self._on_close)
        self.Bind(wx.EVT_ACTIVATE, self._on_activate)
        self.Bind(wx.EVT_MENU_OPEN, lambda e: self._on_menu_open_close(e, True))
        self.Bind(wx.EVT_MENU_CLOSE, lambda e: self._on_menu_open_close(e, False))

        self._list_timer = wx.Timer(self)
        self.Bind(wx.EVT_TIMER, lambda e: self.refresh_sessions(), self._list_timer)
        self._list_timer.Start(LIST_REFRESH_MS)
        self._chat_timer = wx.Timer(self)
        self.Bind(wx.EVT_TIMER, self._on_chat_timer, self._chat_timer)
        # Links another copy of The Chat Place handed over (#144).
        # The timer is its own event handler, not the window: it ticks every
        # second, so a tick already queued when the window is destroyed (a
        # Mac destroys it later, at idle time) must never be delivered to a
        # window that's gone. It stops itself once the window is.
        link_timer = wx.Timer()

        def link_tick(_event):
            if self._gone():
                link_timer.Stop()
                return
            self._check_link_inbox()
        link_timer.Bind(wx.EVT_TIMER, link_tick)
        self._link_timer = link_timer
        self._link_timer.Start(LINK_CHECK_MS)
        # Scheduled backups (#437): looked at every few minutes, and soon
        # after starting, so one that came due while the app was closed runs.
        # Its own handler, as the link timer is, for the same reason.
        backup_timer = wx.Timer()

        def backup_tick(_event):
            if self._gone():
                backup_timer.Stop()
                return
            self._run_scheduled_backup_if_due()
        backup_timer.Bind(wx.EVT_TIMER, backup_tick)
        self._backup_timer = backup_timer
        self._backup_timer.Start(BACKUP_CHECK_MS)
        self._startup_backup_check = wx.CallLater(BACKUP_STARTUP_DELAY_MS,
                                                  self._run_scheduled_backup_if_due)

        if self.agents.load_error:
            wx.CallAfter(wx.MessageBox, self.agents.load_error, APP_NAME,
                         wx.OK | wx.ICON_WARNING, self)
        if self.store.load_error:
            wx.CallAfter(wx.MessageBox, self.store.load_error, APP_NAME,
                         wx.OK | wx.ICON_WARNING, self)
        if self.groups.load_error:
            wx.CallAfter(wx.MessageBox, self.groups.load_error, APP_NAME,
                         wx.OK | wx.ICON_WARNING, self)
        if self.hidden.load_error:
            wx.CallAfter(wx.MessageBox, self.hidden.load_error, APP_NAME,
                         wx.OK | wx.ICON_WARNING, self)
        if self.favorites.load_error:
            wx.CallAfter(wx.MessageBox, self.favorites.load_error, APP_NAME,
                         wx.OK | wx.ICON_WARNING, self)
        if self.tool_activity.load_error:
            wx.CallAfter(wx.MessageBox, self.tool_activity.load_error, APP_NAME,
                         wx.OK | wx.ICON_WARNING, self)
        if self.titles.load_error:
            wx.CallAfter(wx.MessageBox, self.titles.load_error, APP_NAME,
                         wx.OK | wx.ICON_WARNING, self)
        if self.recent_removed.load_error:
            wx.CallAfter(wx.MessageBox, self.recent_removed.load_error, APP_NAME,
                         wx.OK | wx.ICON_WARNING, self)
        if self.prompts.load_error:
            wx.CallAfter(wx.MessageBox, self.prompts.load_error, APP_NAME,
                         wx.OK | wx.ICON_WARNING, self)
        if self.keymap.load_error:
            wx.CallAfter(wx.MessageBox, self.keymap.load_error, APP_NAME,
                         wx.OK | wx.ICON_WARNING, self)
        self.refresh_sessions()
        self._check_cli_versions()
        # After the session list has been read, like the update check.
        #: The Claude chats that stopped as the sign-in ran out, first one
        #: first, and the day its end was last warned of (#1009).
        self._sign_in_stopped: List[str] = []
        self._sign_in_warned = None
        #: A sign-in was started here, and its result is still to be said.
        self._sign_in_started = False
        self._startup_sign_in = wx.CallLater(UPDATE_CHECK_DELAY_MS, self._check_sign_in,
                                             manual=False)
        self._pool.submit(attachments.remove_old_pastes)  # pasted pictures over 30 days old
        self._pool.submit(remove_whole_chat_page)
        self._pool.submit(codex_long_messages.sweep_temp)  # last run's long messages (#625)
        self.session_rows.focus()
        if check_updates_at_start:
            # A few seconds in, so the list is read first. Settings can turn
            # it off: someone who went back to an older release isn't offered
            # the newer one at every start. Help, Check for Updates still looks.
            if self.speech.check_updates_at_start:
                self._startup_update_check = wx.CallLater(UPDATE_CHECK_DELAY_MS,
                                                          self.check_for_updates, False)
            # The first start after an update says so (#141), once the
            # window is up.
            self._startup_update_notice = wx.CallLater(UPDATE_NOTICE_DELAY_MS,
                                                       self.check_update_installed)

    # ------------------------------------------------------------------ menus

    def _build_menu(self):
        """The menu bar, from ``commands.MENU_BAR`` (#575): labels, access
        keys and keys are there; what each command does is here."""
        handlers = self._command_handlers()
        stock = {"preferences": wx.ID_PREFERENCES, "about": wx.ID_ABOUT, "exit": wx.ID_EXIT}
        self.menu_items = {}
        #: The label each item was given, so apply_keys changes only those
        #: whose key changed (a Mac names its stock items itself).
        self._menu_labels = {}

        def fill(menu, items):
            for entry in items:
                if entry is None:
                    menu.AppendSeparator()
                elif isinstance(entry, Menu):
                    submenu = wx.Menu()
                    if entry.id == "sort_sessions":
                        self._fill_sort_menu(submenu)
                    elif entry.id == "sort_express":
                        self._fill_express_sort_menu(submenu)  # #737
                    fill(submenu, entry.items)
                    menu.AppendSubMenu(submenu, entry.label)
                else:
                    label = menu_label(entry, key=self._key_of(entry))
                    self._menu_labels[entry.id] = label
                    if entry.check:
                        item = menu.AppendCheckItem(wx.ID_ANY, label)
                    else:
                        item = menu.Append(stock.get(entry.stock, wx.ID_ANY), label)
                    self.Bind(wx.EVT_MENU, handlers[entry.id], item)
                    self.menu_items[entry.id] = item

        bar = wx.MenuBar()
        for top in MENU_BAR:
            menu = wx.Menu()
            fill(menu, top.items)
            bar.Append(menu, top.label)
        items = self.menu_items
        self.activity_item = items["show_tool_activity"]
        self.mute_item = items["mute_all_sounds"]
        self.mute_item.Check(self.speech.sounds_muted)
        items["express_toggle"].Check(self.speech.express_enabled)  # #737
        self.stop_background_item = items["stop_background_task"]
        self.stop_background_item.Enable(False)
        # Its label says the version running, or the update a check found (#141).
        self.update_item = items["check_for_updates"]
        self.update_item.SetItemLabel(update_item_label(__version__))
        self.SetMenuBar(bar)
        self._say_your_keys()

    def _key_of(self, entry):
        """The key in effect for a menu-bar command (#635), or None for one
        whose key belongs to a part of the window and can't change."""
        return self.keymap.key(entry.id) if customizable(entry) else None

    def _keyed(self, label, command_id):
        """A context menu's label for a menu-bar command, with the key in
        effect (#635): its own access key, the same key as the menu bar."""
        entry = find_command(command_id)
        return with_key(label, self.keymap.key(command_id), default=default_key(entry),
                        not_on_mac=entry.not_on_mac)

    def _run_command(self, command_id):
        """Run a menu-bar command as its accelerator would (#639): not while
        it's unavailable, and a check item changes its check first, which
        is what its handler reads."""
        item = self.menu_items[command_id]
        if not item.IsEnabled():
            return
        if item.IsCheckable():
            item.Check(not item.IsChecked())
        event = wx.CommandEvent(wx.wxEVT_MENU, item.GetId())
        event.SetEventObject(self)
        self.GetEventHandler().ProcessEvent(event)

    def _say_your_keys(self):
        """What the window says names your keys (#635): each changed default
        to yours (as said), or "" if you took its key, with where the
        command is."""
        set_your_keys({
            self.keymap.written(c): (spoken_key(self.keymap.key(c), 'win32'),
                                     find_command_path(c))
            for c, _ in self.keymap.items()
            if self.keymap.default(c) and self.keymap.changed(c)})

    def _say_key_result(self, text: str):
        """The answer to a key pressed in Change Key (#640): said even with
        announcements silent, and over the last one, as each press is a
        question you just asked."""
        self._say(text, force=True, interrupt=True, window=wx.GetActiveWindow())

    def apply_keys(self):
        """Show and use the keys in ``self.keymap`` at once (#635): the menu
        bar's labels carry the accelerators, which is also what a screen
        reader reads as each item's shortcut."""
        self._say_your_keys()
        for command_id, item in self.menu_items.items():
            entry = find_command(command_id)
            if command_id == "check_for_updates" or not customizable(entry):
                continue
            label = menu_label(entry, key=self._key_of(entry))
            if self._menu_labels.get(command_id) != label:
                item.SetItemLabel(label)
                self._menu_labels[command_id] = label

    def _fill_sort_menu(self, menu):
        # Radio items: a screen reader says which order is checked.
        self.sort_items = {}
        for order, label in SORT_ORDERS:
            item = menu.AppendRadioItem(wx.ID_ANY, label)
            item.Check(order == self.speech.session_order)
            self.Bind(wx.EVT_MENU, lambda e, o=order: self.on_sort(o), item)
            self.sort_items[order] = item

    def _command_handlers(self):
        """What each command in ``commands.MENU_BAR`` does, by id. A test
        checks that the two name the same commands."""
        return {
            "load_session": self.on_open_session,
            "open_in_claude": self.on_open_in_claude,
            "copy_session_link": lambda e: self.on_copy_session_link(),
            "answer": lambda e: self.on_answer(),
            "ask_aside": lambda e: self.on_ask_aside(),
            "continue_here": self.on_continue_here,
            "retry_from_here": lambda e: self.on_rewind_to_here(),
            "branch_from_here": lambda e: self.on_branch_from_here(),
            "new_topic": lambda e: self.on_new_topic(),
            "next_topic": lambda e: self.on_next_topic(),
            "previous_topic": lambda e: self.on_previous_topic(),
            "go_to_topic": lambda e: self.on_go_to_topic(),
            "reply_in_topic": lambda e: self.on_reply_in_topic(),
            "rename_topic": lambda e: self.on_rename_topic(),
            "export_topic": lambda e: self.on_export_topic(),
            "delete_topic": lambda e: self.on_delete_topic(),
            "continue_on_api_credits": lambda e: self.on_continue_on_api_credits(),
            "continue_on_subscription": lambda e: self.on_continue_on_subscription(),
            "api_keys": lambda e: self.on_api_keys(),
            "new_session": self.on_new_session,
            "change_model": lambda e: self.on_change_model(),
            "change_effort": lambda e: self.on_change_effort(),
            "change_permission_mode": lambda e: self.on_change_permission_mode(),
            "chat_permissions": lambda e: self.on_chat_permissions(),
            "chat_options": lambda e: self.on_chat_options(),
            "remote_control": lambda e: self.on_remote_control(),
            "send_reply_to_another_chat": lambda e: self.on_send_reply_to(),
            "new_agent_conversation": lambda e: self.on_new_agent_conversation(),
            "agent_conversation_members": lambda e: self.on_agent_members(),
            "agent_conversation_handoffs": lambda e: self.on_agent_mode(),
            "refresh": lambda e: self.on_refresh_asked(),
            "rename_session": lambda e: self.on_rename(),
            "hide_session": lambda e: self.on_hide(),
            "bring_back_session": lambda e: self.on_unhide(),
            "delete_session_permanently": lambda e: self.on_delete_permanently(),
            "export_session": lambda e: self.on_export(),
            "insert_command": lambda e: self.on_insert_command(),
            "attach_files": lambda e: self.on_attach_files(),
            "prompts": lambda e: self.on_prompts(),
            "send_and_save_prompt": lambda e: self.on_send_and_save(),
            "steer": lambda e: self.on_steer(),
            "add_to_group": lambda e: self.on_add_to_group(),
            "remove_from_group": lambda e: self.on_remove_from_group(),
            "manage_groups": lambda e: self.on_manage_groups(),
            "settings": self.on_settings,
            "sounds": self.on_sounds,
            "back_up_now": lambda e: self.on_back_up_now(),
            "check_backup": lambda e: self.on_check_backup(),
            "backup_schedule": lambda e: self.on_backup_schedule(),
            "restore_from_backup": lambda e: self.on_restore_backup(),
            "export_chats": lambda e: self.on_export_chats(),
            "exit": lambda e: self.Close(),
            "go_to_sessions": lambda e: self.focus_sessions(),
            "go_to_messages": lambda e: self.focus_messages(),
            "go_to_reply": lambda e: self.focus_reply(),
            "go_to_express": lambda e: self.go_to_express(),
            "go_to_status_bar": lambda e: self.focus_status(),
            "filter_sessions": lambda e: self.on_filter_sessions(),
            "clear_filter": lambda e: self.on_clear_filter(),
            "session_list_columns": lambda e: self.on_session_columns(),
            "message_list_columns": lambda e: self.on_message_columns(),
            "express_toggle": self.on_express_toggle,
            "read_full_message": lambda e: self.on_read_message(),
            "read_whole_chat": lambda e: self.on_read_whole_chat(),
            "find": lambda e: self.on_find(),
            "find_next": lambda e: self.find_again(True),
            "find_previous": lambda e: self.find_again(False),
            "links": lambda e: self.on_links(),
            "lists": lambda e: self.on_lists(),
            "tasks": lambda e: self.on_tasks(),
            "subagents": lambda e: self.on_subagents(),
            "find_in_all_sessions": lambda e: self.on_find_all(),
            "properties": lambda e: self.on_properties(),
            "favorite": self.on_favorite,
            "favorite_messages": self.on_favorite_messages,
            "show_tool_activity": self.on_toggle_activity_menu,
            "mute_all_sounds": self.on_toggle_mute_sounds,
            "customize_keyboard_shortcuts": lambda e: self.on_customize_keys(),
            "stop_running_turn": self.on_stop,
            "stop_background_task": lambda e: self.on_stop_background_task(),
            "turn_status": self.on_turn_status,
            "usage_and_context": lambda e: self.on_usage(),
            "usage_and_spending": lambda e: self.on_usage_and_spending(),
            "changed_files": lambda e: self.on_changes(),
            "repeat_last_announcement": lambda e: self.on_repeat_last_announcement(),
            "what_ai_knows": lambda e: self.on_about_you(),
            "connected_tools": lambda e: self.on_connected_tools(),
            "user_guide": self.on_user_guide,
            "keyboard_shortcuts": self.on_shortcuts,
            "sound_tutorial": self.on_sound_tutorial,
            "check_for_updates": lambda e: self.check_for_updates(True),
            "claude_sign_in": lambda e: self.on_sign_in(),
            "codex_sign_in": lambda e: self.on_codex_sign_in(),
            "copilot_sign_in": lambda e: self.on_copilot_sign_in(),
            "muse_sign_in": lambda e: self.on_muse_sign_in(),
            "report_bug": lambda e: self.on_report_bug(),
            "about": self.on_about,
        }

    # --------------------------------------------------------------------- UI

    def _build_ui(self):
        """Sessions on the left, the loaded session on the right. Tab order is
        creation order: sessions list, messages, reply (or the desktop note),
        Send and Stop, then the rest."""
        root = wx.Panel(self)
        outer = wx.BoxSizer(wx.HORIZONTAL)

        left = wx.BoxSizer(wx.VERTICAL)
        self.sessions_label = wx.StaticText(root, label="Session &list:")
        left.Add(self.sessions_label, 0, wx.LEFT | wx.TOP, 8)
        # On the one list control (#876): rows by session key, the row you're
        # on kept through every refresh, a change to it held while you're on
        # it unless it should be heard (_write_session_rows), and a menu's
        # command acting on the chat you were on as it opened (#826). Named
        # by its label; what the filter shows is its description (#548).
        # A double click, or a screen reader's default action on a row, opens
        # that row; Enter is left to the window's keys (_on_char_hook).
        self.session_rows = AccessibleList(
            root, ListState("Session list", empty_text="No sessions"),
            Policy(menus=True, renumber="silent"),
            on_activate=self._open_row, takes_enter=False)
        #: The list box itself.
        self.session_list = self.session_rows.window
        # A list box's best width is its longest row, and the sizer won't go
        # below it. On a Mac, real session titles made the session list take
        # nearly the whole window and squeezed the reply box to one point
        # wide, so VoiceOver read one letter per line. Fixed minimums let the
        # lists share the width by proportion instead.
        self.session_list.SetMinSize(dip(self, LIST_MIN_WIDTH))
        left.Add(self.session_list, 1, wx.EXPAND | wx.ALL, 8)
        self.session_list.Bind(wx.EVT_SET_FOCUS, self._express_session_list_focused)
        self.session_list.Bind(wx.EVT_KILL_FOCUS, self._session_list_left)
        self.session_list.Bind(wx.EVT_CONTEXT_MENU, self._on_session_menu)
        set_voiceover_menu(self.session_list, self._on_session_menu)
        outer.Add(left, 2, wx.EXPAND)

        vsizer = wx.BoxSizer(wx.VERTICAL)
        # The heading wraps, and the messages label (which repeats the
        # session's title) ends in "..." when it doesn't fit: as single lines
        # both ran past the window's edge with a long title (#176). Screen
        # readers read both in full.
        self.session_heading = WrappingText(root)
        vsizer.Add(self.session_heading, 0, wx.EXPAND | wx.LEFT | wx.TOP | wx.RIGHT, 8)

        self.messages_label = wx.StaticText(root, label="&Messages:",
                                            style=wx.ST_ELLIPSIZE_END | wx.ST_NO_AUTORESIZE)
        self.messages_label.SetMinSize((1, -1))
        vsizer.Add(self.messages_label, 0, wx.EXPAND | wx.LEFT | wx.TOP | wx.RIGHT, 8)
        # A chat's messages, or Express: one list, on the one list control
        # (#876) as the session list is, which becomes one or the other in
        # place (``switch``). Its label is "Messages in <chat>"; the chat's
        # state is its description (#372, #870). What a double click or a
        # screen reader's default action does is the window's; Enter is left
        # to the window's keys.
        self.chat_rows = AccessibleList(
            root, ListState("Messages", empty_text=NO_MESSAGES),
            Policy(menus=True, renumber="silent", steady_description=True),
            on_activate=self._chat_activated, on_move=self._express_moved,
            takes_enter=False, on_ready=self._chat_arrived,
            on_unheard=lambda: self._later(LOADING_SAY_MS, self._say_loading,
                                           self._open_generation))
        #: The list box itself.
        self.chat_list = self.chat_rows.window
        self.chat_list.SetMinSize(dip(self, LIST_MIN_WIDTH))  # see session_list
        # Each row is the message in words, its text and its name alike (#11,
        # #799): whole, or its first line if Settings says so.
        self._message_rows = MessageWords(lambda: self.speech.full_messages_in_list,
                                          lambda: self.speech.message_fields,
                                          self._is_favorite_message)
        vsizer.Add(self.chat_list, 2, wx.EXPAND | wx.LEFT | wx.RIGHT | wx.BOTTOM, 8)
        self.chat_list.Bind(wx.EVT_CONTEXT_MENU, self._on_message_menu)
        set_voiceover_menu(self.chat_list, self._on_message_menu)
        self.chat_list.Bind(wx.EVT_SET_FOCUS, self._express_focused)
        self.chat_list.Bind(wx.EVT_LISTBOX, self._on_moved_in_messages)  # #780
        #: The focus on its way into the messages while a chat loads (#954).
        self._chat_arrival = self.chat_rows.arrival
        #: What goes once the focus has left it for them (_hide_once_left).
        self._hide_on_arrival: Set[wx.Window] = set()
        #: The control in this window that last had the focus: what it goes
        #: back to from another window or a dialog.
        self._last_focus: Optional[wx.Window] = None
        #: The reply box you left the window from is another chat's now
        #: (_leave_reply_box).
        self._leave_on_return = False
        #: Favorite Messages has taken you to a message, and is closing (#312).
        self._messages_on_return = False
        self.Bind(wx.EVT_CHILD_FOCUS, self._on_child_focus)
        # The end-of-list sound plays once per press, not on a held key's
        # repeats (#714): letting go of a key lets it play again.
        #: (list, key) of the end-of-list cue last played and still held.
        self._list_end_held = None
        #: (control, key) of the no-reply-box line last said and still held
        #: (_says_no_reply_box); cleared on key-up in the same way.
        self._no_reply_box_held = None
        #: The window access key held down on Linux (_window_key_held), until
        #: it's let go.
        self._window_held = None
        #: The status bar part that had the focus when the window last lost
        #: it, to go back to when it's active again (_on_activate).
        self._status_focus = None
        for listing in (self.session_list, self.chat_list):
            listing.Bind(wx.EVT_KEY_UP, self._on_list_key_up)

        # Where the reply goes: one panel for The Chat Place's sessions, one for
        # desktop ones, in the same place so the layout is the same.
        self.own_reply = wx.Panel(root)
        osizer = wx.BoxSizer(wx.VERTICAL)
        # The very same words as the box's name: Windows gives this label as
        # the box's name too, and JAWS read both while they differed (#980).
        self.reply_label = wx.StaticText(self.own_reply, label="&Your message")
        osizer.Add(self.reply_label, 0, wx.BOTTOM, 4)
        # A rich edit box on purpose (TypingBox says why), whose text reads
        # with a line break for Shift+Enter (#841).
        self.reply_text = TypingBox(self.own_reply)
        set_accessible_name(self.reply_text, "Your message")
        self.reply_text.SetMinSize(dip(self, -1, 120))
        osizer.Add(self.reply_text, 1, wx.EXPAND)
        orow = wx.BoxSizer(wx.HORIZONTAL)
        self.send_btn = wx.Button(self.own_reply, label="Sen&d")
        self.stop_btn = wx.Button(self.own_reply, label="Sto&p")
        # After Stop, so Tab from the reply box is still Send, then Stop (#175).
        self.commands_btn = wx.Button(self.own_reply, label="C&ommands...")
        # Alt+I (#575): Alt+A is Show tool activity, and F, S, C, V, T and H
        # are the menus'. Open in Claude has I too; the two are never shown
        # together. window_keys.KEYS lists every access key in the window.
        self.attach_btn = wx.Button(self.own_reply, label="Attach F&iles...")
        orow.Add(self.send_btn, 0, wx.RIGHT, 6)
        orow.Add(self.stop_btn, 0, wx.RIGHT, 6)
        orow.Add(self.commands_btn, 0, wx.RIGHT, 6)
        orow.Add(self.attach_btn, 0)
        osizer.Add(orow, 0, wx.EXPAND | wx.TOP, 6)
        # On its own line under the buttons, with the column's whole width,
        # and ending in "..." only when even that isn't enough, rather than
        # widening the column: beside the buttons, "1 message queued. Claude
        # is working (1 minute 15 seconds)." took the session list from 378
        # to 268 pixels wide while a turn ran (#179). Its label, which
        # screen readers read, stays whole.
        self.turn_status = wx.StaticText(self.own_reply, label="",
                                         style=wx.ST_ELLIPSIZE_END | wx.ST_NO_AUTORESIZE)
        self.turn_status.SetMinSize((1, -1))
        osizer.Add(self.turn_status, 0, wx.EXPAND | wx.TOP, 4)
        self.own_reply.SetSizer(osizer)
        self.send_btn.Bind(wx.EVT_BUTTON, self.on_send)
        self.stop_btn.Bind(wx.EVT_BUTTON, self.on_stop)
        self.commands_btn.Bind(wx.EVT_BUTTON, lambda e: self.on_insert_command())
        self.attach_btn.Bind(wx.EVT_BUTTON, lambda e: self.on_attach_files())
        # What goes with the next message (#22): shown only when there's
        # something; Delete removes the selected one.
        self.attach_list = wx.ListBox(self.own_reply, style=wx.LB_SINGLE)
        # Its name is "Attachments"; the files are its rows, and the hint its
        # description (bld13's acceptance test). Named through its accessible
        # too: it has no label of its own, and Windows otherwise named it from
        # the text before it, the turn's status.
        set_accessible_name(self.attach_list, "Attachments")
        set_list_items_accessible(self.attach_list, lambda: "Attachments", lambda index: None,
                                  empty_text="No attachments")
        set_list_description(self.attach_list, "Delete removes one")
        self.attach_list.SetMinSize(dip(self, LIST_MIN_WIDTH, 48))  # see session_list
        osizer.Add(self.attach_list, 0, wx.EXPAND | wx.TOP, 6)
        self.attach_list.Hide()
        self.attach_list.Bind(wx.EVT_KEY_DOWN, self._on_attach_key)
        # What you might send next (#474): put in the message box, selected,
        # when it's empty, so typing replaces it and Ctrl+Enter sends it. A
        # sound says it's there; nothing is said (Kelly, 2026-11-23).
        #: Chat id -> the suggestion after its latest reply.
        self._suggestions: Dict[str, str] = {}
        #: A turn's suggestion, held until its reply has been said.
        self._suggestion_due: Dict[str, str] = {}
        #: Said this run that Claude Code isn't offering them (#709).
        self._told_suggestions_not_offered = False
        self.reply_text.Bind(wx.EVT_TEXT_PASTE, self._on_reply_paste)
        self.reply_text.Bind(wx.EVT_LEFT_DOWN, self._on_reply_click)

        self.desktop_reply = wx.Panel(root)
        dsizer = wx.BoxSizer(wx.VERTICAL)
        # A read-only text box, not a static label: it is focusable, so the
        # explanation is what's heard on tabbing to where the reply box would be.
        dsizer.Add(wx.StaticText(self.desktop_reply, label="About replying:"), 0, wx.BOTTOM, 4)
        self.desktop_note = wx.TextCtrl(
            self.desktop_reply, style=wx.TE_MULTILINE | wx.TE_READONLY | wx.TE_RICH2,
            value=_DESKTOP_NOTE)
        set_accessible_name(self.desktop_note, "About replying")
        self.desktop_note.SetMinSize(dip(self, -1, 120))
        dsizer.Add(self.desktop_note, 1, wx.EXPAND)
        drow = wx.BoxSizer(wx.HORIZONTAL)
        # Alt+I and Alt+E, clear of the Chat and Tools menus' C and T (#575).
        self.reply_claude_btn = wx.Button(self.desktop_reply, label="Open &in Claude")
        drow.Add(self.reply_claude_btn, 0, wx.RIGHT, 6)
        self.continue_btn = wx.Button(self.desktop_reply, label="Continue H&ere...")
        drow.Add(self.continue_btn, 0)
        dsizer.Add(drow, 0, wx.TOP, 6)
        self.desktop_reply.SetSizer(dsizer)
        self.reply_claude_btn.Bind(wx.EVT_BUTTON, self.on_open_in_claude)
        self.continue_btn.Bind(wx.EVT_BUTTON, self.on_continue_here)
        self._bind_no_reply_box_keys()

        # The reply area grows with the window (a third of what's spare):
        # held at its minimum, the reply box was about four lines however big
        # the window was. At the default size it is at its minimum (the reply
        # box's 120 pixels, the buttons and the turn status's line), so the
        # messages list has the rest.
        vsizer.Add(self.own_reply, 1, wx.EXPAND | wx.LEFT | wx.RIGHT, 8)
        vsizer.Add(self.desktop_reply, 1, wx.EXPAND | wx.LEFT | wx.RIGHT, 8)
        # Express's one-line note in their place (#737), not growing.
        self._express_build_note(root, vsizer)

        crow = wx.BoxSizer(wx.HORIZONTAL)
        self.activity_check = wx.CheckBox(root, label="Show tool &activity")
        crow.Add(self.activity_check, 0, wx.ALIGN_CENTER_VERTICAL)
        vsizer.Add(crow, 0, wx.ALL, 8)
        self.activity_check.Bind(wx.EVT_CHECKBOX, self.on_toggle_activity_check)
        self.session_view = root

        # Session-list commands come last in the Tab order; all of them are
        # also on the menus with shortcuts.
        row = wx.BoxSizer(wx.HORIZONTAL)
        self.new_btn = new_btn = wx.Button(root, label="&New Session...")
        self.refresh_btn = refresh_btn = wx.Button(root, label="&Refresh")
        row.Add(new_btn, 0, wx.RIGHT, 6)
        row.Add(refresh_btn, 0)
        vsizer.Add(row, 0, wx.LEFT | wx.RIGHT | wx.BOTTOM, 8)
        new_btn.Bind(wx.EVT_BUTTON, self.on_new_session)
        refresh_btn.Bind(wx.EVT_BUTTON, lambda e: self.on_refresh_asked())

        outer.Add(vsizer, 3, wx.EXPAND)
        root.SetSizer(outer)
        frame_sizer = wx.BoxSizer(wx.VERTICAL)
        frame_sizer.Add(root, 1, wx.EXPAND)
        self.SetSizer(frame_sizer)
        self._show_no_session()

    # ------------------------------------------------------------ helpers

    def _modal(self, dialog):
        try:
            return dialog.ShowModal()
        finally:
            dialog.Destroy()

    def _build_status_bar(self):
        """The status bar, reachable with F6 and Ctrl+9 (#10), in parts as
        in QuickMail: what just happened, the loaded session, and buttons for
        what you can act on (how full the context is, sessions that need
        you, an update). Left and Right move between them; Tab leaves.
        Information is read-only text with no caret; actions are buttons.
        Being children of the status bar, not of the window's panel, none of
        them is in the Tab order."""
        bar = self.CreateStatusBar(1)
        self.status_parts = StatusParts(bar)
        self.status_text = self.status_parts.add_text("message", "Status", -3,
                                                      empty_text="Ready")
        self.status_session = self.status_parts.add_text("session", "Loaded session", -2,
                                                         empty_text="No session loaded")
        self.status_parts.add_button("context", 150, self.on_usage)
        # What an API chat and the app have spent (#658), shown only while
        # such a chat is loaded; pressed, it opens Tools, API Keys.
        self.status_parts.add_button("api_credits", 300, lambda: self.on_api_keys())
        self.status_parts.add_button("needs_you", 170, self._go_to_needs_you)
        self.status_parts.add_button("update", 190, lambda: self.check_for_updates(True))
        self._status_latest = ""

    def _status(self, text: str):
        text = announce.status_text(text)
        self._status_latest = text
        self.status_parts.set("message", text)

    def _update_status_session(self):
        """The loaded session's part: its name and what it's doing."""
        info = self._open
        if info is None and getattr(self, "_express_open", False):
            text = express_heading(len(self._express_keys))  # "Express, 7 chats" (#737)
        elif info is None:
            text = ""
        elif info.is_own and info.provider == "claude" and info.cli_session_id in self._runners:
            text = f"{info.title}: {self.turn_status.GetLabelText()}"
        else:
            state = state_with_detail(info.state, info.detail, ", ")
            text = f"{info.title}: {state}"
        self.status_parts.set("session", text)
        self._update_status_api()

    def _update_status_api(self):
        """The API credits part (#658): shown while an API chat is loaded."""
        info = self._open
        text = (self._api_spend_line(info.key if info.provider == 'codex-api' else info.cli_session_id)
                if self._is_api_chat(info) else "")
        self.status_parts.set("api_credits", text)

    def _update_status_context(self):
        tokens, window = self._context(self._open)
        text = ""
        if self._open is not None and self._open.provider in RUNTIME_PROVIDERS:
            state = self._codex_states.get(self._open.key)
            report = state.token_usage if state is not None and not state.problem and state.state != STATUS_UNAVAILABLE else None
            if report is not None and report.share is not None:
                text = f'Context {round(100 * report.share)}% reported'
            self.status_parts.set('context', text)
            return
        if self._open is not None and tokens and window:
            text = f"Context {round(100 * usage.context_share(tokens, window))}% full"
            if self._open.topics:  # each has its own (#780); this is the current one's
                text += f", topic {self._open.topics[-1].number}"
        self.status_parts.set("context", text)

    def _update_status_needs_you(self):
        count = sum(1 for s in self._snapshot.sessions
                    if s.state == NEEDS_YOU and not s.archived and not s.hidden)
        text = "" if not count else (
            "1 session needs you" if count == 1 else f"{count} sessions need you")
        self.status_parts.set("needs_you", text)

    def _go_to_needs_you(self):
        """The status bar's "needs you" button: the first session that needs
        you, selected in the session list (shown there if the view hid it)."""
        waiting = [s for s in self._snapshot.sessions
                   if s.state == NEEDS_YOU and not s.archived and not s.hidden]
        if not waiting:
            self._feedback("No session needs you.")
            return
        key = next((k for k in self._list_keys if k in {s.key for s in waiting}), None)
        if key is None:
            # The filter leaves them all out: widened just enough for the
            # first in the list's order, and said (#548).
            self._show_in_list(sort_sessions(waiting, self.speech.session_order)[0])
            key = next((k for k in self._list_keys if k in {s.key for s in waiting}), None)
        self.focus_sessions(key)

    def _say(self, text: Optional[str], force: bool = False, interrupt: bool = True,
             window: Optional[wx.Window] = None, about: str = "", resay: bool = True):
        """Speak an announcement (per the level) and put it in the status bar.
        ``window``: a dialog of ours that's open, so VoiceOver hears it from
        the window it's in rather than from this one behind it. ``about``:
        the chat it's about, when it says or implies that a message went in
        (its reply with its cost, "needs you", its ending, #663).
        ``resay=False``: you set it off yourself (Repeat Last Announcement),
        so a "Sent on API credits" it cuts off isn't said again after it."""
        if not text:
            return
        self._last_announcement = text
        self._status(text)
        if force or self.speech.enabled:
            self._speak_announcement(text, interrupt=interrupt, window=window, about=about,
                                     resay=resay)

    #: What Repeat Last Announcement says before anything has been announced:
    #: a key that does nothing and says nothing sounds broken (#729).
    NOTHING_TO_REPEAT = "No announcement to repeat yet."

    def on_repeat_last_announcement(self):
        """Ctrl+Shift+R: say the last announcement again, or that there's
        none yet. That answer isn't itself an announcement, so it's never
        what the next Ctrl+Shift+R repeats."""
        if self._last_announcement:
            self._say(self._last_announcement, force=True, resay=False)
            return
        self._status(self.NOTHING_TO_REPEAT)
        self._speak_announcement(self.NOTHING_TO_REPEAT, interrupt=True)

    def _speak_announcement(self, text: str, interrupt: bool, window: Optional[wx.Window] = None,
                            keep: bool = False, about: str = "", again: str = "",
                            resay: bool = True):
        """``keep``: owed until heard, so a later interruption doesn't lose
        it, said again as ``again``; ``about``: the chat it's about, which
        settles a kept "Sent on API credits" for that chat; ``resay``: as
        for ``_say`` (speech.Speaker, #663)."""
        # A Mac only: elsewhere queue_announcement declines and speech goes as before.
        source = window if window else self
        if (not interrupt and self.speech.engine in ("auto", "voiceover")
                and mac_a11y.queue_announcement(source.GetHandle(), strip_for_speech(text))):
            return
        speaker.speak(text, self.speech, interrupt=interrupt, keep=keep, about=about,
                      again=again, resay=resay)

    def _feedback(self, text: str, window: Optional[wx.Window] = None):
        """The answer to something Kelly just did: status bar, and spoken
        briefly without interrupting the screen reader (unless announcements
        are set to silent). Background news uses ``_say`` or ``_status``.
        ``window``: a dialog of ours that's open, as for ``_say``."""
        if not text:
            return
        if self._once_answered is not None:
            self._once_answered.append(lambda: self._feedback(text, window))
            return
        self._status(text)
        if self.speech.enabled:
            self._speak_announcement(text, interrupt=False, window=window)

    def _ask_then(self, text: str, title: str, act: Callable[[], None],
                  warning: bool = False) -> None:
        """A Yes or No question, and ``act`` on Yes, while the question is
        still up: a list has lost its row before the focus comes back to it.
        What ``act`` tells you, and any focus it moves (``_when_answered``),
        waits until the question has closed."""
        waiting: List[Callable[[], None]] = []

        def yes():
            self._once_answered = waiting
            try:
                act()
            finally:
                self._once_answered = None
        ask_yes_no(text, title, self, warning=warning, on_yes=yes)
        for call in waiting:
            call()

    def _when_answered(self, call: Callable[[], None]) -> None:
        """``call`` now, or once the question ``_ask_then`` asked has closed."""
        if self._once_answered is not None:
            self._once_answered.append(call)
        else:
            call()

    def _store_write(self, method, *args, **kwargs) -> bool:
        """Call a store method that writes; report a failed write instead of
        letting it escape an event handler (which would leave the UI half
        updated)."""
        problem = self._store_problem(method, *args, **kwargs)
        if problem:
            self._when_answered(lambda: self._say(problem))
        return not problem

    @staticmethod
    def _store_problem(method, *args, **kwargs) -> str:
        """As ``_store_write``, but why it failed is returned ("" if it
        didn't), to be said later: once a box that's still up has closed."""
        try:
            method(*args, **kwargs)
            return ""
        except (OSError, ValueError) as exc:
            return f"Couldn't save The Chat Place's session list: {save_problem(exc)}"

    def _on_speech_problem(self, reason: str):
        """Say why the screen reader didn't speak. The speaker calls this once
        per problem, until speech works again.

        Not spoken: the screen reader is what can't be reached, and a Windows
        voice over it is the #98 defect. So it goes beside the announcement in
        the status bar (which still has the announcement in it), and to one
        Windows notification, which screen readers read from their own
        notification handling even when they can't be reached this way.
        """
        if self._gone():
            return  # the window closed before this ran
        message = f"Speech: {reason[0].upper()}{reason[1:]}."
        # Beside whatever the status bar says now, which is what was just
        # spoken (an announcement or a confirmation), not an older one.
        current = self._status_latest
        self._status(f"{current} ({message})" if current else message)
        if self.speech.notifications != NOTIFY_OFF:
            self._notifier.show("Announcements aren't being spoken",
                                f"{reason[0].upper()}{reason[1:]}.", None)

    def _probe_speech(self):
        try:
            self._speech_options = list_speech_options()
        except Exception:  # noqa: BLE001
            self._speech_options = None

    def _selected_session(self) -> Optional[SessionInfo]:
        """The session a command means: the highlighted one in the sessions
        list while that has focus (or nothing is loaded), otherwise the
        loaded one. In Express, away from the session list, the chat on the
        Express row you're on (#737)."""
        if self._express_command_target():
            return self._express_selected()
        if self._open is not None and wx.Window.FindFocus() is not self.session_list:
            return self._current_info(self._open.key) or self._open
        key = self._session_command_key()
        return self._current_info(key) if key is not None else None

    def _command_chat(self) -> Optional[SessionInfo]:
        """The chat a command about one chat means, for the commands that used
        to know only the open one (Usage and Context, Turn Status, Stop,
        Answer): the open chat, wherever you are; in Express, where none is
        open, the one you're on."""
        if self._open is not None or not self._express_open:
            return self._open
        return self._selected_session()

    def _open_first(self, what: str, otherwise: str) -> str:
        """What a command that needs a chat's messages or its reply box says
        with none open: in Express, that the chat you're on has to be opened,
        by name, rather than that nothing is loaded; ``otherwise`` elsewhere."""
        info = self._command_chat() if self._open is None else None
        return f"Open {info.title} first {what}." if info is not None else otherwise

    @property
    def _list_keys(self) -> List[str]:
        """The session list's keys, in its order (Express's row first when
        it's on): the list control's rows (#876), as last given. While a menu
        holds them they aren't shown yet, and a refresh that keeps the order
        keeps theirs: built from the rows shown, it undid a re-sort made
        under the menu (F5's, #954's walk)."""
        rows = getattr(self, "session_rows", None)
        return [row.key for row in rows.rows] if rows is not None else []

    def _session_row_key(self) -> Optional[str]:
        """The key of the session list's row you're on: Windows' caret, which
        a screen reader reads, else the selection."""
        return self.session_rows.focused_key

    def _session_command_key(self) -> Optional[str]:
        """The session list's row a command means: the chat you were on as a
        menu opened, while its command runs, even if a refresh has moved the
        rows since (#826); else, or for a key the window took itself, the row
        you're on."""
        return (self.session_rows.focused_key if self._key_command
                else self.session_rows.command_key())

    def _select_session_row(self, key: Optional[str]) -> None:
        """The session list on ``key``'s row, if it has one and isn't on it
        already: read once if the list has the focus, and not at all if it
        doesn't or is on the row already (#822)."""
        if key is not None and key != self.session_rows.focused_key and (
                self.session_rows.will_have(key)):
            self.session_rows.update(self.session_rows.rows, Landing.on(key))

    def _current_info(self, key: str) -> Optional[SessionInfo]:
        for info in self._snapshot.sessions:
            if info.key == key:
                return info
        return None

    def _require_capability(self, capability: str, info: Optional[SessionInfo]) -> bool:
        """Keep keyboard handlers from reaching another provider's native ID.

        Context/ownership checks still run in each handler; capability support
        cannot replace the existing desktop read-only safeguards (#184) (#171).
        """
        if info is None:
            return True  # preserve the handler's existing no-session feedback
        try:
            supported = getattr(self.sessions.capabilities(info), capability, False)
        except ValueError:
            supported = False
        if not supported:
            if info.provider == IMPORTED:
                self._feedback(f"{info.title} was restored from a backup: it's read-only.")
                return supported
            if info.source == "kept":
                self._feedback(f"{info.title} is a kept copy (Claude Code removed the "
                               "original): it's read-only.")
                return supported
            if info.provider == "muse" and not info.is_own:
                # True for every action, where "not available yet" would
                # suggest it might be one day: this chat is Muse Code's.
                self._feedback(f"{info.title} was started in Muse Code, so it's read-only "
                               "here. Do that in Muse Code.")
                return supported
            kind = ("agent conversations" if info.provider == AGENTS
                    else f"{provider_label(info.provider)} chats")
            self._feedback(f"This action isn't available for {kind} yet.")
        return supported

    # ----------------------------------------------------------- session list

    def on_refresh_asked(self):
        """F5 or Refresh: providers that can catch up on chats made elsewhere
        are told first (an older Muse Code restarts its history host, #701),
        then the list is gathered and its totals said."""
        ask = getattr(getattr(self, "sessions", None), "ask_for_new_chats", None)
        if callable(ask):
            ask()
        self.refresh_sessions(force=True, resort=True)

    def refresh_sessions(self, force: bool = False, resort: bool = False):
        """Reload the list in the background.

        ``force`` reports the totals; ``resort`` puts the list back in its
        proper order even while it has focus (F5, and coming back from a
        session). Otherwise a list with focus keeps its order, so nothing moves
        under Kelly while he arrows.
        """
        if self._closing:
            return  # the pool is shut (#545)
        if self._snapshot_busy:
            # Run again when the current pass lands, so F5 is never lost.
            previous = self._pending_refresh or (False, False)
            self._pending_refresh = (force or previous[0], resort or previous[1])
            return
        self._snapshot_busy = True
        from copy import deepcopy

        owned = deepcopy(self.store.all(provider=None))
        own = [s for s in owned if s.provider == "claude"]
        # Kept open only to stay online for Remote Control (#118): idle, not
        # working, and the row says until when.
        # One on its way offline, its process ending with nothing running,
        # is neither: idle, as its row was just written.
        leaving = {sid for sid, runner in self._runners.items() if self._leaving(sid, runner)}
        online = {sid: self._online_detail(runner) for sid, runner in self._runners.items()
                  if sid not in leaving and self._online_only(runner)}
        running = set(self._runners) - set(online) - leaving
        # Answered and kept open: for background work (#161), or for
        # Claude's waits, with the next one as the row's detail (#749).
        background = {sid: self._kept_open_detail(runner)
                      for sid, runner in self._runners.items()
                      if self._kept_open(runner) and sid not in online
                      and sid not in leaving}
        waiting = self._waiting()
        order = self.speech.session_order
        # Each transcript's end is read only while the column is shown (#146),
        # or Express, which shows each chat's latest reply (#737).
        last_messages = (FIELD_LAST_MESSAGE in self.speech.session_fields
                         or self.speech.express_enabled)
        # Claude's latest replies only for Express: looking for one can mean
        # reading further back than the last message needs.
        express_replies = self.speech.express_enabled

        def work():
            try:
                snap = self.sessions.collect(
                    lambda: collect(own, running, waiting=waiting, order=order,
                                    last_messages=last_messages, background=background,
                                    replies=express_replies, online=online),
                    order, owned=owned, last_messages=last_messages)
                # The Cost column (#692): off this thread, and the ledgers
                # are read again only when they've changed.
                reply_costs.fill_api_costs(snap.sessions)
                ended = finished_turns(self._previous_states, snap.sessions,
                                       stale_providers=snap.stale_providers)
                replies = {}
                if not self._first_snapshot and self.speech.announce_all_sessions:
                    for info in ended:
                        if info.provider != "claude" or info.is_own or not info.cli_session_id:
                            continue  # own sessions announce from their own turn
                        try:
                            replies[info.key] = self.sessions.last_reply(info)
                        except Exception:
                            replies[info.key] = ""
                wx.CallAfter(self._apply_snapshot, snap, ended, replies, force, resort,
                             running=running)
            except Exception as exc:  # noqa: BLE001
                wx.CallAfter(self._snapshot_failed, exc)

        self._pool.submit(work)

    def _snapshot_failed(self, exc):
        self._snapshot_busy = False
        self._status(f"Couldn't read the session list: {exc}")
        self._run_pending_refresh()

    def _run_pending_refresh(self):
        if self._pending_refresh is not None:
            (force, resort), self._pending_refresh = self._pending_refresh, None
            self.refresh_sessions(force=force, resort=resort)

    def _runtime_announces(self, info):
        # A conversation's members announce through it (#248).
        # A Muse chat started here: its monitor says "Muse Code finished." and
        # announces each request, so the list mustn't say so again.
        return info.provider == AGENTS or (
            info.is_own and (info.provider in ('claude', 'muse') or info.key in self._codex_states))

    def _apply_snapshot(self, snap: Snapshot, ended, replies, force, resort=False,
                        running: Optional[Set[str]] = None):
        """``running``: the Claude turns of ours that were running when the
        read began, which is what it says is working."""
        self._snapshot_busy = False
        if self._gone():
            return
        if self._topics_changed_since(snap):
            # Never taken, however often: it has the chat by its last topic (#780).
            self._failed_owed |= set(snap.newly_failed_providers)
            self.refresh_sessions(force=force, resort=resort)
            return
        stale = running is not None and running != set(self._runners)
        if stale and not self._snapshot_reread:
            # A turn of ours ended (or began) while this was read: the read
            # says a chat whose reply has come and been announced is still
            # working, and Express's row would be written "working" beside
            # the finished reply, and read again by itself (#855). Read again
            # instead, once in a row, so turns ending one after another can't
            # hold the lists up. Only which providers newly failed is kept:
            # discovery won't say it again.
            self._snapshot_reread = True
            self._failed_owed |= set(snap.newly_failed_providers)
            self.refresh_sessions(force=force, resort=resort)
            return
        self._snapshot_reread = False
        if self._failed_owed:
            snap.newly_failed_providers = set(snap.newly_failed_providers) | self._failed_owed
            self._failed_owed = set()
        previous_desktop_groups = self._snapshot.desktop_groups
        # Each agent conversation is one row, its members out of the list (#248).
        snap.sessions = self._agent_rows(snap.sessions)
        self._snapshot = snap
        self._previous_states = snap.fresh_states(self._previous_states)
        # Hidden sessions (Session, Hide Session) are out of everything here:
        # counts, announcements and notifications as well as the list.
        for info in snap.sessions:
            info.hidden = info.key in self.hidden
            if not info.is_own and info.key in self.titles:
                info.original_title = info.original_title or info.title
                info.title = self.titles.get(info.key)  # your name for it (#93)
            elif info.is_own:
                # From the store as it is now: a read that began before a
                # rename would otherwise bring the old name back.
                own = self.store.get(info.cli_session_id, provider=info.provider)
                if own is not None:
                    info.title = own.title
                    if own.topics or info.topics:  # one deleted or renamed since (#780)
                        info.topics = own.to_info().topics
                    # On Remote Control (#96): in that view, and its row says so.
                    info.remote = info.provider == "claude" and self._remote_shown(own)
        ended = [info for info in ended if info.key not in self.hidden]
        if not snap.desktop_groups.read_ok:
            snap.desktop_groups = previous_desktop_groups  # keep the last good read
        if self._filter is None:
            # The view an older release saved (#32), as a filter, once the
            # groups it may name are known; saved now, so it's done once.
            self._mark_rows(snap.sessions)
            self._set_filter(sf.from_old_view(
                self.speech.session_view, sf.Context(snap.sessions, self._group_names())),
                by_you=False)
        if self._first_snapshot and snap.desktop_groups.read_ok:
            # Only now and after Manage Groups: between two refreshes a
            # desktop app group can be missing for a moment (#548 review).
            self._check_filter_groups()
        self._update_status_needs_you()
        first = self._first_snapshot
        if not first:
            for info in ended:
                if self._runtime_announces(info):
                    continue  # its own turn says so, with more to say
                if info.state == NEEDS_YOU:
                    self._notify(info.key, f"{info.title} needs you",
                                 info.detail or f"{provider_label(info.provider)} is waiting for you.", needs_you=True)
                elif self._open is not None and info.key == self._open.key:
                    self._notify(info.key, f"{info.title} finished",
                                 replies.get(info.key, "") or f"{provider_label(info.provider)} finished its turn.")
        self._first_snapshot = False
        keep_order = (not resort and not first
                      and wx.Window.FindFocus() is self.session_list)
        shown = self._in_current_view(snap.sessions)
        in_view = list(shown)  # the filter's own rows, for the counts F5 says (#908)
        if keep_order or (not resort and not first and self._row_kept
                          and not self._elsewhere_in_window()):
            # A session leaving the view (it stopped needing you) stays while
            # you're on it, so the row under you doesn't change; F5 or leaving
            # the list puts the view right. One already kept stays while
            # you're in a dialog or another window too, which isn't leaving:
            # a read there took a renamed chat away (0.6.9 bld11).
            selected = self._session_row_key()
            if selected is not None and selected not in {s.key for s in shown}:
                shown += [s for s in snap.sessions if s.key == selected]
                # In its own place too, while you're away: it went to the end
                # of the list, and you came back there (0.6.9 bld12).
                keep_order = True
        self._row_kept = len(shown) > len(in_view)
        # Both lists' controls wait for an open menu to close by themselves,
        # and a command acts on the chat you were on as the menu opened
        # (command_key, #826, #876).
        had_rows = self.session_list.GetCount() > 0
        self._update_session_list(shown, keep_order=keep_order, let_go=force)
        if had_rows and not force:  # F5 says how many sessions there are itself
            self._announce_if_list_emptied()

        if not first and self._open is not None and not (
                self._runtime_announces(self._open)) and any(
                info.key == self._open.key for info in ended):
            # The loaded desktop session announces its own messages, and
            # then what the turn changed.
            self._changes_due = True
            self._refresh_chat()
        if not first:
            for info in ended:
                if self._runtime_announces(info) or info.state == STATUS_UNAVAILABLE:
                    continue  # its own turn has its sounds
                if info.state == NEEDS_YOU:
                    self._sound(sound_events.NEEDS_YOU, info.key, own=info.is_own)
                else:
                    self._sound_turn_end(info.key, own=info.is_own)
        if not first and self.speech.announce_all_sessions:
            for info in ended:
                if self._runtime_announces(info):
                    continue
                if self._open is not None and info.key == self._open.key:
                    continue
                text = announce.turn_end_text(info.title, info.state, info.detail,
                                              replies.get(info.key, ""), self.speech.announce)
                if text:
                    self._say(text)
                else:
                    self._status(f"{info.title} finished.")

        if self._open is not None:
            current = self._current_info(self._open.key)
            if current is not None:
                self._open = self._as_aimed(current)  # #780
                self._update_heading()
        if first or force:
            flt = self._current_filter()
            if not flt.is_default or self._session_search:
                # Every count is about the chats the list shows (#908): the
                # filter's line, with one total, then how many of those need
                # you and are working.
                text = (sf.said(flt, sf.Context(snap.sessions, self._group_names()),
                                len(in_view), matching=self._session_search, brief=True)
                        + " " + announce.state_counts(
                            sum(1 for s in in_view if s.state == NEEDS_YOU),
                            sum(1 for s in in_view if s.state == WORKING)))
            else:
                current = [s for s in snap.sessions if not s.archived and not s.hidden]
                waiting = sum(1 for s in current if s.state == NEEDS_YOU)
                working = sum(1 for s in current if s.state == WORKING)
                text = announce.session_counts(len(current), waiting, working)
            if snap.unreadable_files:
                text += (" Couldn't read "
                         f"{announce.counted(snap.unreadable_files, 'session file')}.")
            # Only a provider whose discovery failed. One still refreshing is
            # stale too (its last list is shown while it finishes), and is
            # after every F5, since discovery waits only briefly for it.
            unsaid = sorted(p for p, why in snap.provider_errors.items() if why == UNAVAILABLE)
            if unsaid:
                names = ", ".join(provider_label(p) for p in unsaid)
                text += f" {names} discovery unavailable; listed chats may be out of date."
            for provider in sorted(set(snap.provider_errors) - set(unsaid)):
                # The failure said why, in the app's own words (#701).
                text += f" {snap.provider_errors[provider]} Its listed chats may be out of date."
            if force and not first:
                self._feedback(text)  # F5: Kelly asked
            elif (first and not flt.is_default
                  and (snap.desktop_groups.read_ok or not flt.cleared_in(sf.GROUP))):
                # A saved filter other than the default is said once at
                # start-up, so a list that leaves chats out says so (#548).
                # Not when it narrows groups and the desktop app's couldn't be
                # read: a group of its could look like "nothing checked".
                self._feedback(sf.said(flt, sf.Context(snap.sessions, self._group_names()),
                                       len(shown)))
                self._status(text)  # the whole line, its warnings too, after what's said
            else:
                self._status(text)
        if first and self._pending_link is not None:
            wx.CallAfter(self._open_pending_link)  # a link it was started with (#144)
        for provider in sorted(snap.newly_failed_providers):
            # The registry keeps useful cached rows; explain their freshness
            # once per outage without exposing private backend diagnostics.
            why = snap.provider_errors.get(provider, UNAVAILABLE)
            if why == UNAVAILABLE:
                self._feedback(f"{provider_label(provider)} session discovery is unavailable. "
                               "Its listed chats may be out of date.")
            else:
                self._feedback(f"{why} Its listed chats may be out of date.")
        # A provider's warning, once each run, and again only if it changes:
        # a Muse Code build the app hasn't checked yet, or one it blocks (#701).
        said = self._notices_said
        for provider, notice in sorted(getattr(snap, "provider_notices", {}).items()):
            if notice and said.get(provider) != notice:
                said[provider] = notice
                self._feedback(notice)
        self._run_pending_refresh()

    def _update_session_list(self, sessions: List[SessionInfo], keep_order: bool = False,
                             rewrite: bool = False, let_go: bool = False,
                             put_back: tuple = (), land_on: str = ""):
        """The rows for ``sessions``, with Express's first when it's on
        (#737), whatever the sort, view or filter; and Express's own list,
        if it's open, from the same sessions (``let_go``: F5 or Refresh,
        ``_express_shown``).

        The list's description, what the filter shows, is set with the rows
        (#548)."""
        self._update_list_description(len(sessions))
        rows = self._with_express_row(sessions)
        if keep_order and rows and rows[0].key == EXPRESS_KEY and (
                EXPRESS_KEY not in self._list_keys[:1]):
            # Express has just been turned on: its row goes first, not at
            # the end with the new ones.
            keep_order = False
        self._write_session_rows(rows, keep_order=keep_order, rewrite=rewrite,
                                 put_back=put_back, land_on=land_on)
        if self._express_open:
            self._express_fill(let_go=let_go)

    def _write_session_rows(self, sessions: List[SessionInfo], keep_order: bool = False,
                            rewrite: bool = False, put_back: tuple = (), land_on: str = ""):
        """The session list's rows, given whole to the list control (#876),
        which writes only what changed and keeps you on the same session.

        With ``keep_order`` the rows stay where they are (new sessions are
        added at the end, vanished ones removed), so a refresh never moves the
        row under the reader. The proper order comes back on F5, on returning
        from a session, or on a refresh while the list doesn't have focus.

        Every row's text is given as it is now; when the row you're on is
        written, and what's told of it, is the control's. This says only
        whether its change should be heard while you're in the list. Changed
        only in its clock (its age, when it started) or in a new last message
        while its chat is working (#146), it isn't: Claude can write several
        messages a turn. A change of
        status is heard (announced, once), bringing the last message with it;
        so is a new last message in a chat that isn't working (its turn ended
        between two refreshes), and any change after the columns changed
        (``rewrite``, #134: moving or removing Last activity isn't a clock
        tick).

        ``put_back``, a chat and the ones that were above it: with
        ``keep_order`` it goes back below the nearest of them still listed,
        not to the end as a new one. ``land_on``: the chat to be on, in the
        same write, so no row between is read (#1011).
        """
        now = int(time.time() * 1000)
        # One row a key, whatever discovery gave: a repeated key stopped every
        # refresh (#954). The listed chat wins over a kept copy of it.
        by_key: Dict[str, SessionInfo] = {}
        for s in sessions:
            if s.key not in by_key or (by_key[s.key].source == "kept" and s.source != "kept"):
                by_key[s.key] = s
        sessions = list(by_key.values())
        fields = self.speech.session_fields
        # Columns a clock moves: a row isn't read again for them.
        steady_fields = [f for f in fields
                         if f not in (FIELD_ACTIVITY, FIELD_STARTED, FIELD_LAST_MESSAGE)]

        def basis(info: SessionInfo) -> Tuple[str, str]:
            message = info.last_message if FIELD_LAST_MESSAGE in fields else ""
            return info.list_line(now, steady_fields), message

        if keep_order:
            listed = self._list_keys
            keys = [k for k in listed if k in by_key]
            keys += [s.key for s in sessions if s.key not in set(listed)]
            if put_back and put_back[0] in keys and put_back[0] not in listed:
                back, above = put_back
                keys.remove(back)
                keys.insert(next((keys.index(k) + 1 for k in reversed(above) if k in keys), 0),
                            back)
        else:
            keys = [s.key for s in sessions]
        # Away from the list nothing is told, and what's written is what
        # you'll hear as you come back.
        here = self._session_row_key() if self.session_rows.has_focus() else None
        announce = set()
        written: Dict[str, Tuple[str, str]] = {}
        for key in keys:
            now_basis = basis(by_key[key])
            before = self._row_basis.get(key)
            if key == here and not rewrite and before is not None and (
                    before[0] == now_basis[0]
                    and (before[1] == now_basis[1] or by_key[key].state == WORKING)):
                # Quiet: what it was last heard from is kept, so its turn
                # ending brings the new last message with it.
                written[key] = before
                continue
            if key == here and key != self._favorite_quiet:
                # Not for being marked a favorite (#312): that's been said.
                announce.add(key)
            written[key] = now_basis
        self._row_basis = written
        self.session_rows.update(
            [Row(key, by_key[key].list_line(now, fields)) for key in keys],
            *((Landing.on(land_on),) if land_on in by_key else ()), announce=announce)
        self._sync_no_session_line()  # the first, empty, list lands here too

    def _announce_if_list_emptied(self):
        """Call after the session list may have lost its last row: if it's now
        empty and has focus, it says so; Windows says nothing when a list box
        empties, and the screen reader stayed on the row that had gone (#649)."""
        self.session_rows.report_empty()

    def on_hide(self):
        """Session, Hide Session (Delete): out of the list, into View, Show
        Sessions, Hidden. Nothing about the session changes; Session, Bring
        Back Session shows it again."""
        info = self._selected_session()
        if info is None:
            self._feedback("No session selected.")
            return
        # In Express, the chat's own menu has Bring Back Session (#979).
        where = ("Bring Back Session from its menu in Express" if self._express_command_target()
                 else "Session, Bring Back Session")
        if info.key in self.hidden:
            self._feedback(f"{info.title} is already hidden. {where[0].upper()}{where[1:]} "
                           "returns it to the list.")
            return
        if info.is_own and info.cli_session_id in self._runners:
            self._feedback(self._running_refusal(
                info.cli_session_id, "A turn is running in that session. Stop it first."))
            return
        try:
            self.hidden.hide(info.key)
        except OSError as exc:
            wx.MessageBox(f"Couldn't save your hidden sessions: {save_problem(exc)}", APP_NAME,
                          wx.OK | wx.ICON_WARNING, self)
            return
        self._leave_list(info)
        self._feedback(f"Hid {info.title}. To bring it back, check Hidden under Show in Filter "
                       f"Sessions ({key_name(your_key('Ctrl+Shift+V'))}), then choose {where}.")

    def on_unhide(self):
        """Session, Bring Back Session: a hidden session back in the list."""
        info = self._selected_session()
        if info is None:
            self._feedback("No session selected.")
            return
        if info.key not in self.hidden:
            self._feedback(f"{info.title} isn't hidden.")
            return
        try:
            self.hidden.show(info.key)
        except OSError as exc:
            wx.MessageBox(f"Couldn't save your hidden sessions: {save_problem(exc)}", APP_NAME,
                          wx.OK | wx.ICON_WARNING, self)
            return
        self._feedback(f"{info.title} is back in the list.")
        self._refresh_list_in_place()

    def on_rename(self):
        """Session, Rename Session (F2, #93). One of The Chat Place's own
        sessions is renamed in its own store. A desktop app session's files
        are never written, so its new name is kept in titles.json and shows
        only here; an empty name goes back to the desktop app's."""
        info = self._selected_session()
        if info is None:
            self._feedback("No session selected.")
            return
        if info.is_own or info.provider == AGENTS:
            prompt = f"New name for {info.title}:"
        else:
            keeper = ("the backup" if info.provider == IMPORTED else
                      provider_label(info.provider) if info.provider != "claude" else
                      "Claude Code" if info.is_terminal else "the Claude desktop app")
            # The label is on the last line, the one before the box: Windows
            # names the box from it, and from nothing else (#1003). All on one
            # line, the explanation was the box's name too, and said twice.
            prompt = (f"It shows only in The Chat Place; {keeper} keeps its own name "
                      f"for it. Leave it empty to go back to that name.\n"
                      f"New name for {info.title}:")
        # _ask_text, so the old name is selected however long the prompt is.
        # Renamed on OK while the dialog is up, so the row you come back to has
        # its new name already and is read once (as #920). Changed after, the
        # old name was read and then the new one, in some openings (#1003).
        in_list = wx.Window.FindFocus() is self.session_list
        tell = []

        def rename(text):
            if not tell:
                tell.append(self._rename(info, text, in_list))
        title = self._ask_text("Rename Session", prompt, info.title, on_ok=rename,
                               max_length=MAX_TITLE)
        if title is not None:
            rename(title)
            tell[0]()

    def rename_session(self, info: SessionInfo, title: str):
        self._rename(info, title, wx.Window.FindFocus() is self.session_list)()

    def _rename(self, info: SessionInfo, title: str, in_list: bool) -> Callable[[], None]:
        """Rename it now, and return what tells you, for once the dialog has
        closed. ``in_list``: you were in the session list, so its order stays;
        while the dialog is up, the focus is there instead."""
        def say(text):
            return lambda: self._feedback(text)

        title = clean_title(title)
        old, original, said = info.title, "", ""
        if info.provider == AGENTS:
            if not title:
                return say("An agent conversation needs a name; it wasn't changed.")
            problem = self._agent_rename(info, title)
            if problem:
                return say(problem)
        elif info.is_own:
            if not title:
                return say("A Chat Place session needs a name; it wasn't changed.")
            if self.store.get(info.cli_session_id, provider=info.provider) is None:
                # Its first turn is just reporting its id; there's nothing to rename yet.
                return say(f"Couldn't rename {old} just now. Try again in a moment.")
            problem = self._store_problem(self.store.rename, info.cli_session_id, title,
                                          provider=info.provider)
            if problem:
                return lambda: self._say(problem)
        else:
            keeper = ("the backup's" if info.provider == IMPORTED else
                      f"{provider_label(info.provider)}'s" if info.provider != "claude" else
                      "Claude Code's" if info.is_terminal else "the desktop app's")
            if not title and info.key not in self.titles:
                return say(f"{old} already has {keeper} name.")
            had_yours = info.key in self.titles
            # As last read: the box may have been open while it changed.
            now = next((s for s in self._snapshot.sessions if s.key == info.key), info)
            original = now.original_title if had_yours else now.title
            try:
                self.titles.set(info.key, title)
            except OSError as exc:
                problem = f"Couldn't save your session names: {save_problem(exc)}"
                return lambda: wx.MessageBox(problem, APP_NAME, wx.OK | wx.ICON_WARNING, self)
            if not title:
                said = f"{old} goes back to {keeper} name."
                if not original:
                    # Not known here: the next read brings it.
                    self.refresh_sessions(force=False)
                    return say(said)
                # Now, as any rename is: left to the next read, the row
                # changed under you and was read twice (#1003).
                title, original = original, ""
        for each in [s for s in self._snapshot.sessions if s.key == info.key] + [info]:
            each.title, each.original_title = title, original
        if self._open is not None and self._open.key == info.key:
            self._open.title = title
            self._update_heading()
        self._refresh_list_in_place(keep_order=in_list, keep=info.key if in_list else "")
        return say(said or (f"Renamed {old} to {title}." if title != old
                           else f"{title} keeps its name."))

    def on_delete_permanently(self):
        """Session, Delete Session Permanently (Shift+Delete): one of The Chat
        Place's own supported sessions, gone for good, its transcript with
        it. It works whatever the filter, hidden or not: having to hide a
        session first and then find it among the hidden ones was a hunt nobody could
        guess, and the confirmation (No by default) is the safeguard."""
        info = self._selected_session()
        if info is not None and info.provider == AGENTS:
            self._agent_delete(info)
            return
        if info is not None and info.provider == IMPORTED:
            # Before anything else: its native id is another computer's, and
            # could be one of this computer's own chats (#436).
            self._delete_imported(info)
            return
        if info is not None and info.is_own:
            conversation = self.agents.containing(info.provider, info.cli_session_id)
            if conversation is not None:
                wx.MessageBox(f"{info.title} is in the agent conversation {conversation.title}. "
                              "Delete the conversation first (Shift+Delete on its row); its "
                              "chats come back to the list, and then this one can be deleted.",
                              APP_NAME, wx.OK | wx.ICON_INFORMATION, self)
                return
        if info is not None and info.provider != "claude" and not self._require_capability("delete", info):
            return
        if info is not None and info.provider in ('codex', 'codex-api'):
            self._delete_codex(info)
            return
        if info is None:
            self._feedback("No session selected.")
            return
        if info.source == "kept":
            # Its original is already gone: only The Chat Place's copy is
            # left to delete, and nothing else is touched (#451 review).
            self._delete_kept(info)
            return
        if info.is_terminal:
            self._feedback(f"{info.title} is a terminal session: The Chat Place doesn't "
                           "delete it. Here it can only be hidden.")
            return
        if not info.is_own:
            self._feedback(f"{info.title} is {kind_name(info)}: delete it in the desktop "
                           "app. Here it can only be hidden.")
            return
        # Desktop sessions are read-only, and this deletes files: an own
        # session whose id is one the desktop app knows (a fork that kept its
        # source's id, say) would take the desktop app's transcript with it.
        # Its earlier topics (#780) are deleted with it, so each is checked.
        natives = [t.native_id for t in info.topics] or [info.cli_session_id]
        if any(native in self._snapshot.desktop_cli_ids or native.startswith("local_")
               for native in natives):
            self._feedback(f"{info.title} shares its id with a desktop app session, so "
                           "its files aren't deleted here. It can be hidden.")
            return
        if info.cli_session_id in self._runners:
            self._feedback(self._running_refusal(
                info.cli_session_id, "A turn is running in that session. Stop it first."))
            return
        if info.cli_session_id in self._rewinding_files:
            # Claude Code has the transcript open, reading its checkpoints.
            self._feedback(f"The files in {info.title} are being put back. Wait for that to "
                           "finish first.")
            return
        if info.state == WORKING:
            # Resumed in a terminal: that claude is still writing it.
            self._feedback(f"{info.title} is working outside The Chat Place. Let it "
                           "finish first.")
            return
        self._ask_then(
            f"Delete \"{info.title}\" permanently? "
            + (f"All {len(info.topics)} of its topics (Claude Code's transcripts) are "
               if len(info.topics) > 1 else "Its conversation (Claude Code's transcript) is ")
            + "deleted from this computer and can't be brought back."
            + self._favorites_kept_note(info),
            "Delete Session Permanently", lambda: self._delete_own(info), warning=True)

    def _delete_own(self, info: SessionInfo):
        """``on_delete_permanently``, once you've said Yes."""
        from ..providers.claude import each_topic, kept_identity
        parts = each_topic(info)
        paths = [platform_paths.transcript_path(part.cwd, part.cli_session_id)
                 for part in parts]
        # Out of The Chat Place first: if that can't be saved, nothing is lost.
        if not self._store_write(self.store.remove, info.cli_session_id):
            return
        was_loaded = self._open is not None and self._open.key == info.key
        if was_loaded:
            # Stop reading it before deleting it: Windows won't delete a file
            # a background read has open.
            self.unload_session()
        failed = None
        path = None
        for each in paths:
            try:
                _delete_transcript(each)
            except OSError as exc:
                failed, path = exc, each
        # Its kept copy too, separately: a copy that can't be removed yet
        # (being read) mustn't stop the transcript going (#451 review).
        from ..history_keeper import keeper
        for part in parts:
            try:
                keeper().forget(kept_identity(part))
            except (OSError, ValueError):
                pass
        # A deleted session left in a group or the hidden list is harmless.
        try:
            self.groups.forget(info.key)
        except OSError:
            pass
        if info.key in self.hidden:
            try:
                self.hidden.show(info.key)
            except OSError:
                pass
        try:
            self.tool_activity.discard(info.key)
        except OSError:
            pass  # a key nothing has any more; harmless
        self._aims.pop(info.key, None)  # #780
        # Nothing of it may linger: an unsent draft would hold back updates
        # (_unsent_text) for a reply box that no longer exists.
        for per_session in (self._attachments, self._drafts, self._queued,
                            self._pending, self._denials):
            per_session.pop(info.cli_session_id, None)
        if self._sent_queued is not None and self._sent_queued[0] == info.cli_session_id:
            self._sent_queued = None
        self._aside_histories.pop((info.provider, info.cli_session_id), None)
        self._leave_list(info, refocus=was_loaded, deleted=True)
        if failed is not None:
            problem = (f"{info.title} is gone from The Chat Place, but its files "
                       f"couldn't all be deleted ({path}): {failed}")
            self._when_answered(lambda: wx.MessageBox(problem, APP_NAME,
                                                      wx.OK | wx.ICON_WARNING, self))
            self._feedback(f"Removed {info.title} from The Chat Place; its files are "
                           "still on this computer.")
        else:
            self._feedback(f"Deleted {info.title} permanently.")

    def _delete_kept(self, info: SessionInfo):
        """Delete a kept chat (#438): Claude Code already removed its
        transcript, so this deletes The Chat Place's copy and, for one of its
        own, its record. Never a transcript: there isn't one."""
        self._ask_then(f"Delete {info.title}? Claude Code has already removed its original; "
                       "this deletes The Chat Place's kept copy, and it leaves the list. It "
                       "can't be brought back." + self._favorites_kept_note(info),
                       "Delete Session Permanently", lambda: self._delete_kept_now(info),
                       warning=True)

    def _delete_kept_now(self, info: SessionInfo):
        try:
            from ..history_keeper import keeper
            from ..providers.claude import each_topic, kept_identity
            for part in each_topic(info):
                keeper().forget(kept_identity(part))
        except (OSError, ValueError) as exc:
            self._feedback(f"Couldn't delete {info.title}: {save_problem(exc)}")
            return
        if info.kept_from == "own" and self.store.contains(info.cli_session_id):
            self._store_write(self.store.remove, info.cli_session_id)
        for forget in (lambda: self.groups.forget(info.key),
                       lambda: self.hidden.show(info.key) if info.key in self.hidden else None,
                       lambda: self.titles.remove(info.key) if info.key in self.titles else None,
                       lambda: self.tool_activity.discard(info.key)):
            try:
                forget()
            except OSError:
                pass   # a key nothing has any more; harmless
        was_loaded = self._open is not None and self._open.key == info.key
        self._leave_list(info, refocus=was_loaded, deleted=True)
        self._feedback(f"Deleted {info.title}.")

    def _delete_imported(self, info: SessionInfo):
        """Remove The Chat Place's copy of a restored chat (#436). Nothing
        else is touched; restoring the backup again brings it back."""
        self._ask_then(f"Delete {info.title}, restored from a backup? Only The Chat Place's "
                       "copy is deleted. Restoring the backup again brings it back."
                       + self._favorites_kept_note(info), "Delete Session Permanently",
                       lambda: self._delete_imported_now(info))

    def _delete_imported_now(self, info: SessionInfo):
        try:
            removed = self._imported.remove(info)
        except (OSError, ValueError) as exc:
            self._feedback(f"Couldn't delete {info.title}: {save_problem(exc)}")
            return
        self.groups.forget(info.key)
        if info.key in self.hidden:
            self.hidden.show(info.key)
        if info.key in self.titles:
            self.titles.remove(info.key)
        self.tool_activity.discard(info.key)
        was_loaded = self._open is not None and self._open.key == info.key
        self._leave_list(info, refocus=was_loaded, deleted=True)
        self._feedback(f"Deleted {info.title}." if removed else f"{info.title} was already gone.")

    def _describe_before_removing(self, key: str, deleted: bool = False) -> None:
        """The list's description as it will be once row ``key`` is gone
        (#548): every removal of one row goes through here, so the count in
        it doesn't wait for the next read of the chats. A hidden chat still
        counts, among those not shown; one ``deleted`` for good doesn't."""
        left = sum(1 for k in self._list_keys if k not in (EXPRESS_KEY, key))
        self._update_list_description(left, without=key if deleted else None)

    def _leave_list(self, info: SessionInfo, refocus: bool = False, deleted: bool = False):
        """``info`` leaves the list: the neighbour moves into its row, and if
        it was loaded, nothing is. Focus comes to the list only once the row
        is gone, so a screen reader reads the neighbour, not the departed one.
        ``deleted``: gone for good, not hidden."""
        self._express_left(info.key)  # Go to Express won't go back to it (#824)
        if deleted:
            self._favorites_chat_deleted(info)  # its messages are kept (#312)
        if self._open is not None and self._open.key == info.key:
            self.unload_session()
            refocus = True
        if self._express_open and deleted:
            self._snapshot.sessions = [s for s in self._snapshot.sessions if s.key != info.key]
        self._drop_row(info, deleted)
        if refocus:
            # Its messages and reply box are gone: don't leave focus on them.
            # After the row went, so the neighbour's read, once.
            self._when_answered(self.session_rows.focus)
        self.refresh_sessions()

    def _drop_row(self, info: SessionInfo, deleted: bool = False) -> None:
        """Its row goes from the session list and Express, and you're on the
        neighbour if you were on it."""
        if info.key in self._list_keys:
            self._describe_before_removing(info.key, deleted=deleted)
            # The list control keeps you on your row, Windows' caret too, when
            # a row goes above it (#822), and keeps the selection on GTK and a
            # Mac (#634); if it was yours, its neighbour moves into its place.
            self.session_rows.remove(info.key)
            # Emptied by your own Hide or Delete: no focus event here (#649). What the command
            # says ("Hid ...") is the announcement, and in the test VM NVDA dropped the event's
            # "No sessions" behind it anyway; NVDA+Tab reads "No sessions" either way.
        if self._express_open:
            # Keep the neighbour in place even if a confirmation has just
            # closed and Windows has yet to return focus to the list.
            self._express_fill(frozen=True)

    # ----------------------------------------------------------- session view

    def on_open_session(self, _event=None):
        self._open_row(self._session_command_key())

    def _open_row(self, key: Optional[str]):
        """The session list's row ``key`` opened: Enter, a double click, a
        screen reader's default action, or Load Session."""
        if key == EXPRESS_KEY:
            self.open_express()  # #737
            return
        info = self._current_info(key) if key is not None else None
        if info is None:
            self._feedback(self._muse_empty_view_message()
                           if self._muse_only_filter() and not self._list_keys
                           else "No session selected.")
            return
        if self._open is not None and info.key == self._open.key:
            if info.provider in RUNTIME_PROVIDERS and info.is_own:
                record = self.store.get(info.cli_session_id, provider=info.provider)
                if record is not None and not self.sessions.owned_action("ready", record):
                    self.open_session(info)
                    return
            # Already open: go back to it as it was, without reloading.
            if self._go_to_open_chat():
                self._feedback(f"Back in {info.title}.")
            return
        self.open_session(info)

    def _on_child_focus(self, event: wx.ChildFocusEvent):
        event.Skip()
        left, self._last_focus = self._last_focus, event.GetWindow()
        if left is self.reply_text and self._last_focus is not left and self._open is not None:
            self._name_reply_box(self._is_api_chat(self._open))

    def _save_draft(self):
        # A chat gone read-only can still hold what you wrote before (#780).
        if self._open is not None and self._open.provider == "claude" and (
                self._open.is_own or self._open.kept_from == OWN and self.reply_text.GetValue()):
            text = self.reply_text.GetValue()
            suggestion = self._suggestions.get(self._open.cli_session_id)
            if suggestion is not None and text != suggestion:
                # Changed or cleared: it's yours now, or gone (#474).
                self._suggestions.pop(self._open.cli_session_id, None)
            # An untouched suggestion isn't your draft: it's put back when
            # you come back to an empty box.
            self._drafts[self._open.cli_session_id] = "" if text == suggestion else text
        elif self._open is not None and (
                (self._open.is_own and self._open.provider in RUNTIME_PROVIDERS)
                or self._open.provider == AGENTS):
            self._codex_drafts[self._open.key] = self.reply_text.GetValue()

    def _still_preparing(self, info) -> bool:
        """A chat opened before its runtime had it ready is marked as
        getting ready until its preparation's done() clears the mark, which
        comes through wx.CallAfter a moment after the runtime has the chat.
        A message sent in that moment was refused with "still getting ready"
        (#430). So the runtime is asked as well. The mark is only read here:
        done() is also what sends a message forwarded while the chat got
        ready, so it must still find the mark."""
        if info.key not in self._codex_preparing:
            return False
        record = self.store.get(info.cli_session_id, provider=info.provider)
        try:
            return record is None or not self.sessions.owned_action("ready", record)
        except ValueError:  # the provider's gone (closing): not ready
            return True

    def _can_edit(self, info):
        if info is None or not (info.is_own or info.provider == AGENTS):
            return False
        try:
            return self.sessions.capabilities(info).send
        except ValueError:
            return False

    def open_session(self, info: SessionInfo, land=None):
        """Load ``info``'s chat and go to its messages. ``land``: called in
        place of going there, to put the focus where you were (Go to
        Express, #824), with what puts the chat in the messages list, which
        it calls; it hides Express's note once the focus has left it."""
        if self._chat_arrival.begin():
            self._reader_busy = False  # what the last chat's read held is dropped: read this one
        self._express_close(hide_note=land is None)  # a chat takes Express's place (#737)
        self._land_on_load = None  # for the chat it was set for, opened once
        self._forget_no_reply_box_key()  # another chat: a new press either way
        if self._open is None or self._open.key != info.key:
            self._settle_aim()  # #780
        info = self._as_aimed(info)
        self._save_draft()
        self._drop_waiting_relay(going_to=info)
        self._clear_activity()  # another session's tool calls aren't news here
        # The chat you're replying to, opened again (Find in All Sessions,
        # a relay): you stay in its reply box (#954's review).
        reopened = self._open is not None and self._open.key == info.key
        self._open = info
        self._sync_activity_controls(info.key in self.tool_activity)
        self.reply_text.SetValue(self._drafts.get(info.cli_session_id, "")
                                 if info.is_own and info.provider == "claude" else
                                 self._codex_drafts.get(info.key, "") if self._can_edit(info) else "")
        # After the draft: SetValue leaves the caret at the start on Windows,
        # and what you typed next went in front of it (#954's walk).
        self.reply_text.SetInsertionPointEnd()
        self._topic_landing = None
        self._open_generation += 1
        self._reader = None
        self._chat_messages = []
        self._forget_rows()
        self._chat_edits, self._chat_turns, self._edits_said = [], 0, 0
        self._chat_commands = []
        self._chat_tasks, self._task_statuses = [], None
        self._reset_subagents()
        self._changes_due = False
        self._message_rows.clear()
        self._chat_loaded = False
        self._history_known = False
        self._announce_load = True
        if info.is_own and info.unread:
            self._store_write(self.store.update, info.cli_session_id,
                              provider=info.provider, unread=False)
            info.unread = False
        elif info.provider == AGENTS and info.unread:
            conversation = self._agent_conversation(info)
            if conversation is not None:
                conversation.unread = False
                self._agent_save(conversation)
            info.unread = False

        show_loading = self._empty_while_loading
        if land is None:
            show_loading()
        # Reopened from its own reply box, you stay in it: not moved now, nor
        # to its messages once they're in.
        staying = reopened and land is None and self._focus_in(self.own_reply)
        leaving = land is None and not staying and self._leave_reply_box()
        editable = self._can_edit(info)
        if editable and info.provider in RUNTIME_PROVIDERS:
            record = self.store.get(info.cli_session_id, provider=info.provider)
            # Creation already verified this connection's runtime. Its history
            # may not exist until the first message; only persisted/unbound
            # chats need successful history reconciliation before owned resume.
            if record is None or not self.sessions.owned_action("ready", record):
                self._codex_preparing[info.key] = self._open_generation
            else:
                self._codex_preparing.pop(info.key, None)
        shown, going = ((self.own_reply, self.desktop_reply) if editable
                        else (self.desktop_reply, self.own_reply))
        self._hide_on_arrival.discard(shown)
        shown.Show()
        self._hide_once_left(going)
        if not editable:
            self.desktop_note.SetValue(self._read_only_note(info))
            self.continue_btn.Show(self.sessions.capabilities(info).fork)
            # Only the desktop app's sessions can be opened in it.
            self.reply_claude_btn.Show(info.can_open_in_claude)
            self.desktop_reply.Layout()
        self.session_view.Layout()
        if land is None:
            self._update_heading()
        else:  # it names the messages list, which land does in its turn
            self._name_reply_box(self._is_api_chat(info))
        self._update_send_state()
        if land is None:  # else land's to choose
            self._select_session_row(info.key)
        self._show_attachments()
        # Put back quietly: the sound was for its coming (#709 review).
        self._place_suggestion(sound=False)
        if editable and _folder_key(info.cwd) not in self._commands:
            self._fetch_commands(info.cwd)  # ready by the time you want them
        if land is not None:
            land(show_loading)
            self._update_heading()
        elif not leaving and not staying:
            self._chat_arrival.ask()  # you stay where you are until it's read (#954)
        self._refresh_chat()
        self._chat_timer.Start(CHAT_REFRESH_MS)

    def _empty_while_loading(self):
        """The messages list while its chat loads: no rows, so the message you
        land on is the only one reported (#954). Its state is "Loading
        messages…", which is what you find if you go into it meanwhile. A chat
        slow to load is said as well (``_say_loading``)."""
        label, state = self._messages_label_now()
        self._show_messages_label(label)
        self.chat_rows.switch(ListState(label, state, NO_MESSAGES, busy_text=LOADING_MESSAGES))
        self._later(LOADING_SAY_MS, self._say_loading, self._open_generation)

    def _say_loading(self, generation: int):
        """The same chat is still being read: said once, if you're in its
        messages or waiting to be taken there, and haven't just read it there."""
        arrival = self._chat_arrival
        if (generation != self._open_generation or self._open is None or self._chat_loaded
                or not arrival.loading
                or arrival.ready or arrival.heard or self.chat_list.GetCount()):
            return
        if arrival.coming or wx.Window.FindFocus() is self.chat_list:
            arrival.heard = True
            self._feedback(LOADING_MESSAGES)

    def _go_to_open_chat(self) -> bool:
        """The app takes you to the open chat's messages: now, or once they're
        in if it's still loading (then False)."""
        loading = self._chat_arrival.loading
        self._chat_arrival.ask()
        return not loading

    def _reply_box_instead(self):
        """The focus to the reply box of the chat just opened, not to its
        messages once they're in."""
        self._chat_arrival.cancel()
        self._leave_on_return = False
        self.reply_text.SetFocus()

    def _focus_in(self, panel: wx.Window) -> bool:
        """The focus is in ``panel``, or will be: with another window active,
        or a dialog up, it goes back to what had it last."""
        focus = wx.Window.FindFocus()
        if focus is None or focus.GetTopLevelParent() is not self:
            focus = self._last_focus
        return bool(focus) and self._is_within(focus, panel)

    def _here(self) -> bool:
        """You're in this window, not another one or a dialog over it."""
        focus = wx.Window.FindFocus()
        if focus is not None:
            return focus.GetTopLevelParent() is self
        return self.IsActive() and self._open_modal() is None

    def _hide_once_left(self, panel: wx.Window):
        """Hide ``panel``, which goes as a chat opens; if the focus is in it,
        once the chat's messages are in and the focus has gone to them
        (``_chat_arrived``), so it isn't dropped on something else first."""
        if self._chat_arrival.loading and self._focus_in(panel):
            self._hide_on_arrival.add(panel)
        else:
            self._hide_on_arrival.discard(panel)
            panel.Hide()

    def _leave_reply_box(self) -> bool:
        """Another chat is taking the reply box you're in: to its messages at
        once, not when they've been read. What you type next would go into the
        new chat's box, and Ctrl+Enter would send it there. With another
        window or a dialog in front, as you come back (``_back_to_messages``).
        True if the focus is to come that way."""
        if not self._focus_in(self.own_reply):
            return False
        if self._here():
            self._to_messages()
            return False
        self._leave_on_return = True
        return True

    def _to_messages(self):
        self._leave_on_return = self._messages_on_return = False
        self.chat_rows.focus()
        self._last_focus = self.chat_list

    def _open_key(self):
        return self._open.key if self._open is not None else None

    def _back_from_dialog(self, opened_on, *controls) -> bool:
        """A dialog opened on the chat whose key was ``opened_on`` has closed.
        If another chat opened while it was up, the focus goes to that chat's
        messages and this is False: what the dialog gave (a command, files, a
        prompt's name) was for the chat that's gone, and the reply box is now
        another chat's (#954's review). Otherwise True, with the focus on the
        first of ``controls`` that can take it (any is fine), never a hidden one."""
        if self._open_key() != opened_on:
            if self._control_there(self.chat_list):
                self._to_messages()
            else:
                self.focus_sessions()
            return False
        if controls:
            self._focus_first_there(*controls)
        return True

    def _back_to_messages(self) -> bool:
        """The window is active again: if what the focus would go back to has
        gone, or is another chat's reply box now, or Favorite Messages has just
        taken you to a message (#312), to the messages instead.
        True if it went."""
        held = self._messages_on_return or (
            self._leave_on_return and self._focus_in(self.own_reply))
        self._leave_on_return = self._messages_on_return = False
        if not self._chat_arrival.loading:
            held = held or any(self._focus_in(panel) for panel in self._hide_on_arrival)
        if held:
            self._to_messages()
        self._hide_left_panels()
        return held

    def _hide_left_panels(self):
        """What goes with the last view, hidden, but for one you're still in."""
        left = [panel for panel in self._hide_on_arrival if not self._focus_in(panel)]
        for panel in left:
            self._hide_on_arrival.discard(panel)
            panel.Hide()
        if left:
            self.session_view.Layout()

    def _chat_arrived(self):
        """The chat's messages (or why there are none) are in the list, on the
        right row (the list control's ``on_ready``): the focus follows if the app was taking you there and you
        haven't moved, and what it was in goes. With another window or a dialog
        in front, that waits until you're back (``_back_to_messages``): hidden
        now, it would be hidden with the focus on its way back to it."""
        if not self._chat_arrival.loading:
            return
        # Not _menu_open on a Mac: it says so when a menu's items are only
        # checked for a key, and never says it closed (#826).
        in_menu = self._popups_open > 0 or (
            self._menu_open if gtk_a11y.IS_LINUX else platform_paths.in_menu_mode())
        held = any(self._focus_in(panel) for panel in self._hide_on_arrival)
        waits = held and not self._here()
        self._chat_arrival.land(
            allowed=not in_menu and not waits and self._open_modal() is None)
        if held and not waits:
            self._to_messages()  # it's going, whatever you pressed there
        self._hide_left_panels()
        self._chat_has_arrived()  # Favorite Messages waits for it (#312)

    @staticmethod
    def _read_only_note(info: SessionInfo) -> str:
        """Why a chat can't be replied to here, and where to reply instead:
        the note where its reply box would be, and what Express's R says
        (#737)."""
        return ("This Codex API chat is read-only here. Use Continue Here to make an owned API copy."
                if info.provider == "codex-api" else
                f"This is a {provider_name(info.provider)} chat. The Chat Place currently "
                f"reads its local history. Reply in {home_app(info.provider)}."
                if info.provider in LISTED_PROVIDERS else
                _IMPORTED_NOTE if info.provider == IMPORTED else
                _KEPT_NOTE if info.source == "kept" else
                _COWORK_NOTE if info.cowork else
                _TERMINAL_NOTE if info.is_terminal else _DESKTOP_NOTE)

    def unload_session(self, show_nothing: bool = True):
        """Nothing loaded (the loaded session was forgotten). With
        ``show_nothing`` False the window is left as it is, for Express to
        take the chat's place in it at once (``open_express``)."""
        self._chat_timer.Stop()
        if self._open is not None:
            self._settle_aim()  # #780
        self._clear_activity()
        self._message_rows.clear()
        self._select_on_load = self._land_on_load = None
        if self._chat_arrival.end():
            self._reader_busy = False
        self._hide_on_arrival.clear()  # hidden, or shown, by what comes next
        self._leave_on_return = self._messages_on_return = False
        self._drop_waiting_relay()
        self._open = None
        self._sync_activity_controls(False)
        self._topic_landing = None
        self._open_generation += 1
        self._reader = None
        self._chat_messages = []
        self._forget_rows()
        self._reset_subagents()
        self._history_known = False
        if show_nothing:
            self.SetTitle(APP_NAME)
            self._show_no_session()

    def _muse_only_filter(self) -> bool:
        """Whether Filter Sessions lists Muse Code's chats and no other AI's
        (it was View, Show Sessions, Muse Code Chats, #701). Never while Muse
        Code is off: an empty list is then down to the filter, not to Muse
        Code. Turned off in Settings, its chats stay until the restart."""
        if not (self.speech.muse_enabled or self.sessions.has_provider("muse")):
            return False
        cleared = self._current_filter().cleared_in(sf.AI)
        others = {ai for ai, _ in sf.KNOWN_AIS if ai != "muse"}
        return "muse" not in cleared and others <= cleared

    def _muse_empty_view_message(self) -> str:
        """Explain an empty filter without mistaking failed discovery for no chats."""
        if not self.sessions.has_provider("muse"):
            return ("Muse Code wasn't found when this app started. Choose Tools, Sign In, "
                    "Muse Code to check installation, then restart The Chat Place.")
        if self._first_snapshot or "muse" in self._snapshot.pending_providers:
            return "Checking Muse Code conversations. Wait for the list to refresh."
        why = self._snapshot.provider_errors.get("muse", UNAVAILABLE)
        if why != UNAVAILABLE:
            # Muse Code's only reason it says is a build the app hasn't been
            # checked with (MuseUnsupportedBuild): retrying or signing in
            # can't help, an update of the app can (#701).
            return (f"{why} Its chats can be listed once an update of The Chat Place supports it: "
                    "Help, Check for Updates.")
        if "muse" in self._snapshot.stale_providers or "muse" in self._snapshot.provider_errors:
            return (f"Muse Code conversations couldn't be checked. Press {key_name(your_key('F5'))} to retry. "
                    "Tools, Sign In, Muse Code checks installation and sign-in.")
        # A build the app hasn't checked, or one it blocks: its warning, said
        # once at the start, is here too, where you'd look for its chats (#701).
        notice = getattr(self._snapshot, "provider_notices", {}).get("muse", "")
        warning = f" {notice}" if notice else ""
        if any(info.provider == "muse" for info in self._snapshot.sessions):
            return ("No Muse Code conversations match the filter. Check the search, and "
                    f"Filter Sessions ({key_name(your_key('Ctrl+Shift+V'))})." + warning)
        return ("No Muse Code conversations were found. Start one with File, New Session "
                f"({key_name(your_key('Ctrl+N'))}), or in Muse Code and then press "
                f"{key_name(your_key('F5'))} here to refresh this list." + warning)

    def _no_session_line(self) -> str:
        """What the messages list says with no session loaded. With no
        sessions at all (a first run), it says how to start one, rather than
        to choose from an empty list (#182)."""
        # Every session, not just those the view shows: a group with none in
        # it isn't a first run.
        if self._muse_only_filter() and not self._list_keys:
            return self._muse_empty_view_message()
        if not self._first_snapshot and not self._snapshot.sessions:
            return no_sessions_yet()
        return key_name("No session loaded. Choose one in the session list and press Enter.")

    def _sync_no_session_line(self):
        """The line above, kept right as sessions come and go."""
        if self._open is None and not self._express_open and self.chat_rows.rows:
            self._show_note(self._no_session_line())

    def _show_no_session(self):
        self.messages_label.SetLabel("&Messages:")
        self._forget_rows()
        self.chat_rows.switch(ListState("Messages", empty_text=NO_MESSAGES),
                              [Row(NOTE_ROW, self._no_session_line())])
        self.session_heading.set_text("")
        if hasattr(self, "status_parts"):
            self._update_status_session()
            self._update_status_context()
        self.own_reply.Hide()
        self.desktop_reply.Hide()
        if not getattr(self, "_express_open", False) and hasattr(self, "express_note_panel"):
            self.express_note_panel.Hide()  # (#737) open_express shows it after unloading
        self.session_view.Layout()

    def focus_sessions(self, key: Optional[str] = None):
        """Back to the sessions list, still on the same session, or on
        ``key``'s row if the list has it: the focus and the row moved in the
        way that has the row read once (the list control's ``focus_on``,
        #876, #933)."""
        self._save_draft()
        self.session_rows.focus_on(key)

    def focus_messages(self):
        self.chat_rows.focus()

    def focus_reply(self):
        self._aim_from_row()  # from a topic's row, to that topic (#780)
        self._focus_reply_box()

    def _focus_reply_box(self):
        if self._open is None and self._express_open:
            self.express_note.SetFocus()  # "Press R to reply to the chat you're on." (#737)
        elif self._open is None:
            self._feedback("No session loaded.")
            self.session_list.SetFocus()
        elif self._can_edit(self._open):
            self.reply_text.SetFocus()
        else:
            self.desktop_note.SetFocus()

    # -- API credits (#658) ---------------------------------------------------

    def _api_own(self, session_id: str) -> Optional[OwnSession]:
        """The Claude chat of the app's own with this id, if it's charged to
        API credits; else None."""
        if session_id.startswith('codex-api:'):
            own = self.store.get(session_id.partition(':')[2], 'codex-api')
        else:
            own = self.store.get(session_id) if session_id else None
        return own if own is not None and own.billing == 'api' else None

    def _is_api_chat(self, info: Optional[SessionInfo]) -> bool:
        return (info is not None and info.is_own
                and self._api_own(info.key if info.provider == 'codex-api' else info.cli_session_id) is not None)

    def _name_reply_box(self, api: bool) -> None:
        """The reply box's name says which topic your message goes to, in a
        chat with several (#780), and API credits in such a chat (#658):
        heard on tabbing in, alongside the title and the send announcement.

        While you're in the box, words that only say the same topic better
        wait until you leave it (``_on_child_focus``): a new topic that's
        started, or one named from its first message. A name that changes
        under you is read again."""
        topic = self._reply_topic()
        named_for = (self._open_key(), topic[0] if topic is not None else 0, api)
        name = f"Your message{self._reply_words()}{', API credits' if api else ''}"
        if getattr(self, "_reply_name", "Your message") == name or (
                named_for == self._reply_named_for
                and wx.Window.FindFocus() is self.reply_text):
            return
        self._reply_name, self._reply_named_for = name, named_for
        # The same words (#980), an "&" in a topic's name shown as written.
        self.reply_label.SetLabel("&" + wx.Control.EscapeMnemonics(name))
        set_accessible_name(self.reply_text, name)

    @staticmethod
    def _has_api_key(provider='claude') -> bool:
        """Whether a Claude API key is kept, without reading it (#658)."""
        try:
            return platform_paths.has_secret(platform_paths.OPENAI_API_KEY_SECRET if provider == 'codex-api'
                                             else platform_paths.CLAUDE_API_KEY_SECRET)
        except Exception:  # noqa: BLE001 - unknown reads as none
            return False

    def _api_spend_line(self, session_id: str) -> str:
        """The status bar's API credits part for an API chat (#658), or ""."""
        if self._api_own(session_id) is None:
            return ""
        from ..spend_ledger import default_ledger
        api = session_id.startswith('codex-api:')
        ledger = default_ledger('openai' if api else 'claude')
        # Read again only when the ledger or the limits changed: this runs
        # with every turn status tick.
        stamp = [str(ledger.path)]
        for path in (ledger.path, ledger.limits_path):
            try:
                info = path.stat()
                stamp.append((info.st_mtime_ns, info.st_size))
            except OSError:
                stamp.append(None)
        cached = getattr(self, "_api_totals_cache", None)
        if cached is not None and cached[0] == stamp:
            totals = cached[1]
        else:
            try:
                totals = ledger.totals()
            except Exception:  # noqa: BLE001 - the status bar must never fail
                return ""
            self._api_totals_cache = (stamp, totals)
        chat = totals.chat_all_time.get(session_id, 0.0)
        if api:
            from ..openai_billing import status_words
            return status_words(totals)
        return (f"API credits: this chat {_dollars(chat)}, The Chat Place "
                f"{_dollars(totals.counted)} of {_dollars(totals.limits.overall)}")

    def _api_send_problem(self, session_id: str, ask: bool = True) -> Optional[str]:
        """Why a message can't go into this chat now because of API credits
        (#658): no key kept, the spending limit reached or the total
        damaged, or "" when you chose Cancel at "Send on API credits?". None
        for a subscription chat, or once it may go. ``ask``:
        the first send this run in the chat is confirmed (Settings can turn
        it off); a queued message going on its own isn't asked again."""
        own = self._api_own(session_id)
        if own is None:
            return None
        api = own.provider == 'codex-api'
        if not (self._has_api_key('codex-api') if api else self._has_api_key()):
            return ('Add an OpenAI key in Tools, API Keys before sending on API credits.' if api else NO_API_KEY)
        # A reached limit or a damaged total is said now, before "Send on API
        # credits?" is asked or "Sent on API credits" said, with the message
        # still in the reply box; the turn's own reservation checks again.
        from ..spend_ledger import default_ledger
        try:
            refusal = default_ledger('openai' if api else 'claude').can_spend()
        except Exception as exc:  # noqa: BLE001 - unknown is "no", never "yes"
            refusal = f"The Chat Place couldn't check its record of API spending ({exc})."
        if refusal:
            return refusal
        if api:
            from ..openai_prices import is_priced
            from ..providers.codex_rpc import CodexRpcError
            from ..codex_diagnostics import safe_reason
            try:
                model, connection = self.sessions.owned_action('api_billing', own)
            except (CodexRpcError, ValueError) as exc:
                return safe_reason(exc) or 'Reopen this API chat before sending. Nothing was sent.'
            tier = 'default'  # API lifecycle and turn boundaries pin this.
            binding = (model, tier, connection)
            if is_priced(model, tier):
                self._unpriced_confirmed.pop(session_id, None)
            elif self._unpriced_confirmed.get(session_id) != binding:
                if not ask:
                    return 'Confirm this price-unknown model before sending on API credits.'
                from .dialogs import UnpricedApiDialog
                totals = default_ledger('openai').totals()
                if self._modal(UnpricedApiDialog(self, model, min(totals.limits.per_message, totals.left))) != wx.ID_OK:
                    return ''
                try:
                    self.sessions.owned_action('api_billing', own, binding)
                except (CodexRpcError, ValueError) as exc:
                    return safe_reason(exc) or 'The API model or connection changed. Review its price before sending. Nothing was sent.'
                self._unpriced_confirmed[session_id] = binding
                # This mandatory question also answers the optional paid-send one.
                self._api_confirm_pending.add(session_id)
                return None
        # Asked once a message has really gone (#663): a "Send" here that's
        # then refused, or a turn that never sends, asks again next time.
        # Meanwhile one being sent counts, so a message queued behind it
        # isn't asked about again.
        sending = session_id in self._api_confirm_pending and (
            session_id in self._runners or session_id in getattr(self, '_codex_send_pending', {}))
        if (ask and self.speech.api_confirm_first and session_id not in self._api_confirmed
                and not sending):
            confirmed = (self._confirm_api_send(own.title, 'codex-api') if api
                         else self._confirm_api_send(own.title))
            if not confirmed:
                return ""
            self._api_confirm_pending.add(session_id)
        return None

    def _confirm_api_send(self, title: str, provider='claude') -> bool:
        """ "Send on API credits?": Enter sends, Escape cancels (#658)."""
        dialog = wx.MessageDialog(
            self, f"Send on API credits? Messages in {title} are charged to your {'OpenAI' if provider == 'codex-api' else 'Claude'} API "
            "key.", "Send on API credits?", wx.OK | wx.CANCEL | wx.OK_DEFAULT | wx.ICON_QUESTION)
        dialog.SetOKCancelLabels("&Send", "Cancel")
        try:
            return dialog.ShowModal() == wx.ID_OK
        finally:
            dialog.Destroy()

    def _claude_models(self, own=None, billing: str = "") -> list:
        """The models a Claude chat may be given (#722): Fable on API credits
        and on a plan that has it; and Fable kept for a chat that already has
        it, while the plan isn't known yet, rather than lost from the list."""
        billing = own.billing if own is not None else (billing or "subscription")
        models = models_for(billing, self.claude_plan)
        if own is not None and own.model and own.model not in dict(models) \
                and model_family(own.model) == "fable":
            # Only for Fable (#722): a pinned version of another family is
            # added below, without bringing Fable with it (#843).
            models = models_for("api")
        if own is not None and is_pinned_model(own.model) and own.model not in dict(models):
            # A pinned version chosen in About models (#843) stays on the list.
            models = list(models) + [(own.model, model_spoken(own.model))]
        return models

    def _note_limits(self, session_id: str, info: dict, model: Optional[str] = None):
        """A turn's usage report (#19). One from a turn on a model that pauses
        at usage credits (#722, Fable) is also kept as that model's own: Fable
        has a weekly allowance of its own, so another model's turn saying it
        isn't on usage credits says nothing about Fable. ``model``: the one
        it came from, when it isn't the chat's turn (an aside's)."""
        runner = self._runners.get(session_id)
        # Never from a chat on API credits: whatever such a turn reports isn't
        # the plan's limits, and mustn't be shown as them, or hide that the
        # plan's turns are on usage credits.
        own = self.store.get(session_id, provider="claude") if session_id else None
        if getattr(runner, "billing", "") == "api" or getattr(own, "billing", "") == "api":
            return
        self._limits = info
        if model is None:
            model = getattr(runner, "overage_model", "") or ""
        if not model and runner is not None:
            turn_model = getattr(runner, "_turn_model", None)
            model = turn_model() if callable(turn_model) else getattr(runner, "chosen", "")
        if overage_paused(model):
            self._fable_limits = info
        # Kept for Usage and Spending, so it outlives a restart: a small file,
        # replaced atomically, and never a reason to stop (it doesn't raise).
        from ..providers.usage_sources import save_claude_report
        save_claude_report(info, bool(overage_paused(model)))

    def on_usage_and_spending(self):
        """Tools, Usage and Spending (Ctrl+Shift+4; Cmd+Option+4 on a Mac):
        every provider's figures in one list, whichever chat is loaded."""
        from ..providers.usage_sources import plan_checks
        from .usage_spending_dialog import UsageSpendingDialog
        self._modal(UsageSpendingDialog(self, self._copy_usage_spending, self._feedback,
                                        plan_checks=plan_checks(self.sessions)))

    def _copy_usage_spending(self, text: str, one_line: bool):
        if self._copy_text(text):
            self._feedback("Copied the line." if one_line else "Copied usage and spending.")
        else:
            self._feedback("Couldn't open the clipboard.")

    def _overage_now(self) -> bool:
        """Whether the latest report from a Fable turn says turns are charged
        to usage credits (#722), and the limit it names hasn't reset since."""
        return self._still_on_overage(self._fable_limits)

    @staticmethod
    def _still_on_overage(info) -> bool:
        """``info``, a usage report, says turns are charged to usage credits,
        and the limit it names hasn't reset since."""
        if not using_overage(info):
            return False
        resets = info.get("resetsAt")
        return not (type(resets) in (int, float) and resets < time.time())

    def _fable_send_problem(self, own, ask: bool = True, plan_only: bool = False,
                            aside: bool = False):
        """Before any turn of a subscription chat on Fable (#722): the plan
        must include Fable, and once a Fable turn has said turns are charged
        to usage credits, you're asked. Returns (problem, allow): problem is
        None to send, "" when you chose not to (the message stays with you),
        or why it can't go; allow is True when you chose usage credits, for
        that one turn only. ``ask``: you pressed Send; anything else (a
        queued message, an agent conversation's relay) never goes on usage
        credits, and gets the reason instead. ``plan_only``: only whether the
        plan includes Fable. ``aside``: worded for Ask Aside's question."""
        if own is None or getattr(own, "provider", "claude") != "claude" \
                or own.billing == "api" or not overage_paused(own.model):
            return None, False
        name = model_label(paused_family(own.model))
        if not fable_in_plan(self.claude_plan):
            # Pro and the like charge every Fable message to usage credits;
            # an unknown plan is treated the same (fails closed).
            plan = signin.plan_name(self.claude_plan)
            why = (f"Your Claude {plan} plan doesn't include {name}, so every message on it "
                   "would be charged to usage credits." if plan else
                   f"The Chat Place hasn't confirmed that your Claude plan includes {name}. "
                   "Tools, Sign In, Claude Code checks it.")
            return (f"{why} Nothing was sent. To send it, choose another model with Chat, "
                    "Chat Settings, Change Model."), False
        if plan_only or not self._overage_now():
            return None, False
        if not ask:
            return (f"Turns on {name} are now charged to usage credits, so it wasn't sent. "
                    "Send it yourself to choose whether to use them."), False
        choice = self._ask_overage(own.title, own.model, aside=aside)
        if choice == "credits":
            return None, True
        if choice == "model":
            wx.CallAfter(self._change_model_of, own.cli_session_id)
        return "", False

    def _ask_overage(self, title: str, model: str, aside: bool = False) -> str:
        """ "Use usage credits?" (#722): "credits", "model" (Change Model) or
        "cancel". Only ever asked when you send, never popped up by itself,
        and never remembered. The button that spends has no access key, and
        Cancel is the default and has the focus on every platform, so a stray
        key can't spend (UsageCreditsDialog)."""
        from .dialogs import UsageCreditsDialog
        return self._overage_answer(self._modal(  # _modal destroys it
            UsageCreditsDialog(self, self._overage_question(title, model, aside))))

    @staticmethod
    def _overage_question(title: str, model: str, aside: bool = False) -> str:
        """What "Use usage credits?" asks (#722)."""
        name = model_label(paused_family(model))  # "Fable", not claude-fable-5-2
        what = (f"Ask this question about {title}" if aside
                else f"Send this message to {title}")
        return (f"Turns on {name} are now charged to usage credits, past your plan's {name} "
                f"allowance. {what} on usage credits, change the model, or cancel?")

    @staticmethod
    def _overage_answer(answer: int) -> str:
        """The answer "Use usage credits?" gave: Escape and closing it cancel."""
        return {wx.ID_YES: "credits", wx.ID_NO: "model"}.get(answer, "cancel")

    def _change_model_of(self, session_id: str):
        """Change Model for this chat, wherever the selection is (#722): a
        chat just made isn't in the list's snapshot yet."""
        info = self._current_info(self._own_key(session_id))
        if info is None:
            own = self.store.get(session_id)
            info = own.to_info() if own is not None else None
        if info is not None:
            self.on_change_model(info)

    def _running_overage_ok(self, session_id: str, runner) -> bool:
        """Whether more may go into a running turn now (a steer, Send Now, a
        message while it waits on background work), asked as Send asks
        (#722): each message is its own question, whatever was answered for
        the turn's first. A yes lets the running turn go on on usage credits
        with what it was given. It goes by the model the turn is on, too: a
        Change Model the turn couldn't take leaves it on Fable meanwhile."""
        own = self.store.get(session_id)
        turn_model = getattr(runner, "_turn_model", None)
        running_on = turn_model() if callable(turn_model) else ""
        if own is not None and overage_paused(running_on) and not overage_paused(own.model):
            own = dataclasses.replace(own, model=running_on)
        problem, allow = self._fable_send_problem(own)
        if problem:
            wx.MessageBox(problem, APP_NAME, wx.OK | wx.ICON_WARNING, self)
        elif problem == "":
            self._feedback("Not sent.")
        if problem is None and allow and runner is not None:
            runner.allow_overage = True
        return problem is None

    def _api_notice_spoken(self, session_id: str) -> bool:
        """Whether "Sent on API credits" is spoken for this chat (#663): an
        API chat, unless Settings chose the sound and this build has it."""
        return self._api_own(session_id) is not None and not (
            self.speech.api_send_notice == API_NOTICE_SOUND
            and sound_events.has_api_sent_sound())

    def _hold_read_back(self, session_id: str, said: str) -> bool:
        """A send's read-back, in an API chat whose notice is spoken: held
        until the runner says the message really went, then said with "on
        API credits" in it (#663). False to say it now, as usual."""
        if not self._api_notice_spoken(session_id):
            return False
        self._api_read_back[session_id] = said
        return True

    def _say_or_hold_read_back(self, session_id: str, said: str, api: bool,
                               announce_send: bool) -> None:
        """A send's read-back: said now, as usual, or in an API chat held
        for its "api_sent" (``_hold_read_back``). Then the status bar says
        it's going at once, unspoken, so the second or so before the
        read-back isn't nothing (#663)."""
        if not announce_send:
            return
        if api and self._hold_read_back(session_id, said):
            self._status(announce.API_SENDING)
        else:
            self._feedback(said)

    def _say_api_sent(self, session_id: str, window: Optional[wx.Window] = None,
                      kind: str = "", about: str = "") -> None:
        """A message has gone into an API chat (#658): spoken, or its own
        sound when Settings asks for one and this build has it. Said when
        the turn's runner has really written it, after the account check
        (its "api_sent" event, or an aside's "sent", #663), never as Send is
        pressed, so it's true.

        A send's read-back, held for it, says it ("Sent on API credits to
        Budget: …"); otherwise (a steer, Send Now, a queued message going on
        its own, an aside) it's said alone and names the chat ("Sent on API
        credits to Budget."), so two chats' are never taken for one. Spoken
        even with announcements set to Silent, as it's the feature's promise
        that no message is charged unheard; queued behind other speech
        rather than cutting it off, and kept (speech.Speaker): owed until
        something about the chat says or implies the send, so it's said
        once more, in its short form, after the first announcement about
        something else that cuts in before then. Not made the last
        announcement, so Repeat Last Announcement still repeats what was
        sent. ``window``: a dialog of ours that's open (Ask Aside), for
        VoiceOver. ``kind``: the runner's kind of message ("prompt",
        "follow_up", "steer", "now"). ``about``: what it's kept under, if
        not the chat's turn (an aside's ``aside:<id>``)."""
        own = self._api_own(session_id)
        if own is None:
            return
        if not self._api_notice_spoken(session_id):
            self._sound(sound_events.API_SENT, session_id if session_id.startswith('codex-api:') else self._own_key(session_id))
            return
        short = announce.api_sent_text(own.title)
        said = short
        if kind in ("prompt", "follow_up"):
            said = self._api_read_back.pop(session_id, None) or short
        self._status(said)
        self._speak_announcement(said, interrupt=False, window=window, keep=True,
                                 about=about or session_id, again=short)

    def _api_message_sent(self, session_id: str, window: Optional[wx.Window] = None,
                          kind: str = "", about: str = "") -> None:
        """A message really went into an API chat (#663): said, and the
        first-send question counts as answered from now on. ``about``: as
        for ``_say_api_sent``."""
        self._api_confirm_pending.discard(session_id)
        if self._api_own(session_id) is not None:
            self._api_confirmed.add(session_id)
        self._say_api_sent(session_id, window=window, kind=kind, about=about)

    def _api_cost_words(self, event, session_id: str = "", turn_over: bool = True) -> str:
        """What a turn on API credits cost, as said ("6 cents", "nothing",
        "at least 6 cents" when some of it isn't known), or "" for the
        subscription, a turn that sent nothing, or with Settings' "Give the
        cost of each API-credit reply" off (#658, #663). A turn that already
        said its cost (an answer with background work left) says only what
        came after, and nothing if that's nothing. ``turn_over``: the
        turn's last event, after which nothing more is said for it."""
        from ..billing import cost_words
        data = getattr(event, "data", None) or {}
        said = self._api_cost_said.pop(session_id, None) if turn_over \
            else self._api_cost_said.get(session_id)
        if data.get("billing") != "api" or not self.speech.api_say_cost \
                or not data.get("sent", True):
            return ""
        cost = data.get("cost_usd")
        if data.get('estimated'):
            return data.get('cost_words', 'cost not known')
        complete = data.get("cost_complete", True) is not False
        if not turn_over and isinstance(cost, (int, float)):
            self._api_cost_said[session_id] = cost
        if said is None or not isinstance(cost, (int, float)):
            return cost_words(cost, complete)
        more = max(0.0, cost - said)
        if more < 0.000001 and complete:
            return ""  # said already, with the answer before
        # "3 cents more", but "cost not known" alone, never "… more".
        return cost_more(cost_words(more, complete))

    def _keep_reply_cost(self, event, session_id: str, turn_over: bool = True) -> bool:
        """What a Claude turn on API credits cost, kept with its last reply
        as the reply's last line (#692), whether or not Settings has it
        said. An answer with background work left keeps its cost so far;
        the turn's end then puts what came after on its new reply, or the
        whole on the same one. True when something was kept."""
        data = getattr(event, "data", None) or {}
        earlier = (self._reply_cost_said.pop(session_id, None) if turn_over
                   else self._reply_cost_said.get(session_id))
        if data.get("billing") != "api":
            return False
        key = reply_costs.claude_reply_key(data)
        if not key:
            return False
        already = earlier[1] if earlier is not None and earlier[0] != key else None
        words = reply_costs.claude_words(data, already)
        if not words:
            return False
        cost = data.get("cost_usd")
        if not turn_over and isinstance(cost, (int, float)) and not isinstance(cost, bool):
            self._reply_cost_said[session_id] = (key, cost)
        line = reply_costs.cost_line(words)
        try:
            return self.store.add_reply_cost(session_id, key, line)
        except (OSError, ValueError):
            return False  # the reply reads without it; nothing else is lost

    def _say_turn_end(self, text: str, cost: str, title: str, session_id: str,
                      interrupt: bool = True) -> None:
        """How an API turn ended, said as usual (per the level). With
        announcements Silent, what it cost is still said, alone, with the
        chat's name, as Settings' "Give the cost of each API-credit reply"
        asks (#663)."""
        self._say(text, interrupt=interrupt, about=session_id)
        if cost and not self.speech.enabled:
            self._speak_announcement(cost_sentence(cost, title), interrupt=False,
                                     about=session_id)

    @staticmethod
    def _with_cost(text: str, cost: str) -> str:
        """A failure or a Stop, with what it cost (#663)."""
        if not cost or "It cost" in text or COST_NOT_KNOWN in text.lower():
            return text
        return f"{text.rstrip()} {cost_sentence(cost)}"

    def _first_message_held(self, own: OwnSession, message: str):
        """A new chat whose first message can't go yet: on API credits, no
        key or Cancel at "Send on API credits?" (#658); on Fable, a plan
        without it, or Cancel at "Use usage credits?" (#722). The chat is
        made and opened, with the message in its reply box. Returns (held,
        allow): allow is True when you chose usage credits for that turn."""
        problem = self._api_send_problem(own.cli_session_id)
        allow = False
        if problem is None:
            # Fable's plan, and usage credits asked about, as Send does
            # (#722). Its "allow" is the new chat's first turn's alone.
            problem, allow = self._fable_send_problem(own)
        if problem is None:
            return False, allow
        if message:
            self._drafts[own.cli_session_id] = message
        self.open_session(own.to_info())
        self.refresh_sessions()
        if problem:
            wx.MessageBox(problem, APP_NAME, wx.OK | wx.ICON_WARNING, self)
        self._feedback("Not sent. Your message is in the reply box." if message
                       else "Not sent.")
        self._reply_box_instead()
        return True, False

    def _rename_spend(self, old_id: str, new_id: str, new_topic: bool = False) -> None:
        """The ledger's record of a chat follows its new id (#663): a line
        in the ledger only for a chat on API credits (or one it already
        names), so a subscription chat never makes one; its cost baseline
        moves either way, but for a new topic (#780), whose session starts
        from nothing."""
        from ..spend_ledger import default_ledger
        api = self._api_own(new_id) is not None or self._api_own(old_id) is not None
        try:
            default_ledger().rename_chat(old_id, new_id, api_chat=api,
                                         keep_baseline=new_topic)
        except Exception:  # noqa: BLE001 - the total still counts it; only Usage's list is off
            pass

    def _billing_kwargs(self, session_id: str) -> dict:
        """What a TurnRunner for this chat is given about billing (#658): the
        route, the chat and the app's ledger for API credits; for the
        subscription (the runner's default route) only where each chat's
        last reported cost is kept, so that a copy of it made on API credits
        later counts only what it adds (spend_ledger, "What a result
        cost"). An aside takes the API kwargs without ``chat_id``."""
        from ..spend_ledger import default_ledger
        if self._api_own(session_id) is None:
            return {"cost_baselines": default_ledger()}
        return {"billing": "api", "chat_id": session_id, "ledger": default_ledger()}

    def _update_heading(self):
        info = self._open
        if info is None:
            return
        # The window title names the open chat, so it follows a rename,
        # here or elsewhere (#553): it's what Alt+Tab and a screen reader's
        # read-title key say. Set only when it changes.
        # A chat on API credits says so in the title too (#658), as it's
        # what's heard on Alt+Tab and the read-title key.
        api = self._is_api_chat(info)
        title = f"{info.title}{', API credits' if api else ''} — {APP_NAME}"
        if self.GetTitle() != title:
            self.SetTitle(title)
        self._name_reply_box(api)
        if info.provider == AGENTS:
            kind = f"Agent conversation, {info.provider_label}"
        elif info.provider != "claude":
            kind = f"{provider_name(info.provider)} chat" + ("" if self._can_edit(info) else ", read-only")
        elif info.source == "kept":
            kind = "Kept Claude chat, read-only"
        elif info.is_own:
            kind = "Chat Place session"
        elif info.cowork:
            kind = "Claude desktop app Cowork session, read-only"
        elif info.is_terminal:
            kind = "Terminal session, read-only"
        else:
            kind = "Claude desktop app session, read-only"
        if info.is_own and info.provider == "claude":
            own = self.store.get(info.cli_session_id, provider=info.provider)
            if own is not None:
                kind += f" on {model_label(own.model)}"
                if own.effort:
                    kind += f" at {effort_label(own.effort)}"
                if own.billing == "api":
                    kind += ", on API credits"  # #658
                # The agent, only if its name is short (#468).
                agent = own.chat_options().heading_part()
                if agent:
                    kind += f", {agent}"
                # Only when it isn't auto, the default: the heading must
                # still fit a narrow window.
                if normalize_permission_mode(own.permission_mode) != DEFAULT_PERMISSION_MODE:
                    kind += f", {mode_label(own.permission_mode)} mode"
                if own.forked_from:
                    kind += f", continued from {own.forked_from}"
                if self._remote_control_on(own):
                    kind += ", Remote Control on"
        elif info.is_own and info.provider in ('codex', 'codex-api'):
            if api:
                kind += ', on API credits'
            own = self.store.get(info.cli_session_id, provider=info.provider)
            if own is not None:
                if own.provider_options.get('model'):
                    kind += (', ' if api else ' on ') + own.provider_options['model']
                if own.provider_options.get('effort'):
                    kind += (', ' + own.provider_options['effort'] + ' effort' if api else ' at ' + own.provider_options['effort'])
                if (own.provider_options.get('collaboration') == 'plan' and not getattr(
                        self._codex_states.get(info.key), 'plan_unavailable', False)):
                    kind += ', plan mode'
        elif info.remote and info.provider == "claude":
            kind += ", on Remote Control in the desktop app"
        elif info.is_own and info.provider == "copilot" and self._can_edit(info):
            # The model Copilot reports for this chat, once it's open there
            # (#422): what Change Model shows as "now".
            runtime_state = self._codex_states.get(info.key)
            model = getattr(runtime_state, "model", "")
            if model:
                kind += f" on {dict(getattr(runtime_state, 'models', ()) or ()).get(model, model)}"
            # Plan mode only, as the Claude modes show only when not the
            # default: agent mode is Copilot's own (#424).
            from ..providers.copilot_runtime import PLAN_MODE
            if getattr(runtime_state, "mode", "") == PLAN_MODE:
                kind += ", plan mode"
            # Auto is said wherever the chat is read (#426).
            if getattr(runtime_state, "auto", False):
                kind += ", Auto"
        state = state_with_detail(info.state, info.detail)
        self.session_heading.set_text(f"{end_sentence(f'{info.title}, {info.repo}, {state}')} {kind}.")
        self._update_messages_label()
        self._update_status_session()

    def _update_messages_label(self):
        """The messages list's label, which is its accessible name, is only
        "Messages in <chat>": a name is the label, and never changes under
        you. The session's state, its model and whether it's read-only are
        the list's description, read on arriving there
        or when asked for, and changed whenever they change, with nothing
        said. In the name, each change was a name change a screen reader
        said again and a braille display showed over the message you were
        on (#372), and holding it back left the name stale (#870)."""
        if self._open is not None:
            self._set_messages_label(*self._messages_label_now())

    def _messages_label_now(self) -> Tuple[str, str]:
        """The open chat's messages list: its label, and its state."""
        info = self._open
        state = state_with_detail(info.state, info.detail)
        kind = ", read-only"
        if info.is_own and info.provider == "claude":
            # The model goes here too: this is what's heard on arriving in
            # the messages; the heading above is never focused.
            own = self.store.get(info.cli_session_id, provider=info.provider)
            kind = f", on {model_label(own.model)}" if own is not None else ""
            if own is not None and own.billing == "api":
                kind += ", API credits"  # #658: heard on arriving in the messages
            kind += self._reply_state()  # which topic a message goes to (#780)
        elif info.provider in RUNTIME_PROVIDERS and self._can_edit(info):
            kind = f", on {provider_name(info.provider)}"
            if self._is_api_chat(info):
                kind += ', API credits'
        elif info.provider == AGENTS:
            kind = ", agent conversation"
        if info.provider in LISTED_PROVIDERS and info.state == STATUS_UNAVAILABLE:
            state = ""
        return (f"Messages in {info.title}",
                state + kind if state else kind.lstrip(", "))

    def _answered_open_chat(self, key: str, still_waiting: bool) -> None:
        """An answer has just gone from the Answer dialog for chat ``key``.
        If it's the open chat and nothing else waits on you there, it's
        working again, and the messages list says so now, as focus comes back
        to it. Left to the next snapshot or turn event, that arrived after
        you were back in the list, so coming back from the dialog said
        "needs you" (#596)."""
        info = self._open
        if info is None or still_waiting or info.state != NEEDS_YOU:
            return
        if info.provider == AGENTS:
            # A member answered in the open agent conversation: it's working
            # again only if nothing else in it waits on you (agents.rows).
            conversation = self._agent_conversation(info)
            if conversation is None or key not in {
                    self._agent_sound_key(*m.identity) for m in conversation.members}:
                return
            if conversation.pending is not None and not conversation.pending.finished:
                return  # a hand-off waits for you
            for member in conversation.members:
                if self._agent_sound_key(*member.identity) == key:
                    continue
                state = self._codex_states.get(member.key)
                if (member.provider == "claude" and self._pending.get(member.native_id)
                        or state is not None and state.requests):
                    return
        elif info.key != key:
            return
        # A copy: the snapshot's row for it stays as read until the next
        # snapshot, rather than changing under the session list.
        self._open = dataclasses.replace(info, state=WORKING, detail="")
        self._update_messages_label()
        self._update_heading()

    @staticmethod
    def _messages_label_text(label):
        """What the label above the messages shows: Alt+M on its "M", and
        any "&" in the chat's title shown as written, not taken for a second
        access key (#539)."""
        return f"&{wx.Control.EscapeMnemonics(label)}:"

    def _set_messages_label(self, label, state=""):
        """``label``: the list's label and name. ``state``: what it's
        showing just now, its description."""
        self._show_messages_label(label)
        self.chat_rows.set_state(dataclasses.replace(
            self.chat_rows.state, label=label, description=state))

    def _show_messages_label(self, label: str) -> None:
        """The label on screen, above the list: before the list's own name,
        which looks for it there."""
        shown = self._messages_label_text(label)
        if self.messages_label.GetLabel() != shown:
            self.messages_label.SetLabel(shown)

    def _on_chat_timer(self, _event=None):
        self._sound_tick()
        self._update_send_state()
        self._write_finished_row()
        self._refresh_chat()

    def _refresh_chat(self):
        if self._gone() or self._closing:
            return
        info = self._open
        if info is None:
            return
        if self._reader_busy:
            if self._muse_read is None or self._muse_read[0] == self._open_generation:
                self._chat_refresh_pending = True
                return
            # A Muse Code chat you've left is still being read, which can take
            # until its time limit: this chat doesn't wait for it (#701).
            left, key = self._muse_read
            self._left_reads[left] = key
            self._reader_busy = False
        self._chat_refresh_pending = False
        if info.key in self._left_reads.values():
            # Back in one still being read: it's read again once that ends.
            self._chat_refresh_pending = True
            return
        generation = self._open_generation
        reader = self._reader
        if reader is None and self._kept_read is not None and self._kept_read[0] == info.key:
            self._kept_read = None  # from an earlier visit
        self._reader_busy = True
        asks_muse = muse_workers.asks_muse(info)
        self._muse_read = (generation, info.key) if asks_muse else None
        self._read_after_turn = self._muse_turn_done == generation
        # What each reply on API credits cost (#692), from the store as it
        # is now; a change shows even if the transcript didn't change.
        own = self.store.get(info.cli_session_id, provider=info.provider) if info.is_own else None
        costs = (dict(getattr(own, "reply_costs", None) or {})
                 if getattr(own, "billing", "") == "api" else {})
        # And the replies after which Claude's timers ended unrun (#749).
        notes = (dict(getattr(own, "reply_notes", None) or {})
                 if info.provider == "claude" else {})
        shown_costs = (info.key, tuple(costs.items()), tuple(notes.items()))
        costs_changed = shown_costs != self._chat_costs_shown
        self._chat_costs_pending = shown_costs  # shown once a read is applied
        # The rows' words are worked out with the read (#799), in a dict of
        # its own: the list's changes while this runs.
        words = dict(self._message_rows.known)
        if self._aim is not None:
            # A reader marks the chat it's given as read-only when its original is
            # gone, which this one isn't while your message has somewhere to go (#780).
            info = dataclasses.replace(info)

        def work():
            active_reader = reader
            if asks_muse:
                now = self._open
                if now is None or now.key != info.key:
                    # Left while it waited for a worker: not asked for (#701).
                    wx.CallAfter(self._missing_reader, generation, asked=False, reader=reader)
                    return
            try:
                active_reader = reader if reader is not None else self.sessions.open_reader(info)
                if active_reader is None:
                    wx.CallAfter(self._missing_reader, generation)
                    return
                changed = active_reader.refresh() or (costs_changed and reader is not None)
                transcript = active_reader.transcript
                copies = [dataclasses.replace(m) for m in transcript.messages]
                if info.provider in ('codex', 'codex-api'):
                    # A saved long message reads as it was written, not as
                    # the short prompt Codex was sent.
                    copies = codex_long_messages.expand_messages(copies)
                copies = reply_costs.with_costs(copies, costs, ASSISTANT)
                copies = scheduled_waits.with_notes(copies, notes, ASSISTANT)
                prepare_words(copies, words)
                wx.CallAfter(self._apply_reader_chat, generation, active_reader, changed, copies,
                             transcript.unreadable_lines, None,
                             list(transcript.edits), transcript.turns,
                             list(transcript.commands),
                             [dataclasses.replace(t) for t in transcript.tasks], words=words)
            except Exception as exc:  # noqa: BLE001
                wx.CallAfter(self._apply_reader_chat, generation, active_reader, False, [], 0, exc)

        muse_workers.pool_for(self, info).submit(work)

    def _load_read(self, generation, failed, reader=None, kept=None) -> Optional[int]:
        """The load that a read begun for ``generation`` is for, now it has
        ended: that one, or if another chat's didn't wait for it (#701), the
        one you've come back to its chat with. None when its result isn't
        used: you haven't; another read is still running, whose end is for
        that one; you're to land on a message the next read may have; or it
        didn't fail. What it read may be from before the newest reply: shown
        first, it put you on an older message, and the next read spoke that
        reply again. That it ``failed`` is shown, as the next can take as long.

        Back in its chat, the next read carries on with its ``reader``, which
        may have read a long raw log, and what it read is ``kept`` (its
        result and words) to show if the next one fails."""
        key = self._left_reads.pop(generation, None)
        if key is None:
            return generation
        if self._gone() or self._open is None or self._open.key != key:
            return None
        if reader is not None:
            self._reader = reader
        if not failed:
            self._kept_read = (key, *kept)
        if (not failed or self._reader_busy or self._select_on_load is not None
                or self._land_on_load is not None):
            self._refresh_chat()
            return None
        # As if begun for this load, until its result is applied.
        self._reader_busy, self._muse_read = True, (self._open_generation, key)
        return self._open_generation

    def _missing_reader(self, generation, asked=True, reader=None):
        """``asked`` False: its chat had been left, so it wasn't read.
        ``reader``: the one it would have been read with, to carry on with."""
        generation = self._load_read(generation, failed=True, reader=reader)
        if generation is None:
            return
        if not asked and generation == self._open_generation:
            # Left, and come back to before this was told.
            self._reader_busy = False
            self._refresh_chat()
            return
        if generation == self._open_generation and self._chat_arrival.hold(
                lambda: self._missing_reader(generation)):
            return
        self._reader_busy = False
        pending, self._chat_refresh_pending = self._chat_refresh_pending, False
        if self._gone() or self._open is None:
            return
        if generation != self._open_generation:
            self._refresh_chat()
            return
        self._show_missing_transcript(self._open)
        if (self._open.provider in RUNTIME_PROVIDERS and self._open.provider not in ('codex', 'codex-api')
                and self._can_edit(self._open)):
            # Copilot writes no log until a chat's first message: it still
            # has to be opened to be sent to (#352).
            self._prepare_codex_owned(generation)
        if pending:
            wx.CallAfter(self._refresh_chat)

    def _apply_reader_chat(self, generation, reader, *result, words=None):
        failed = len(result) > 3 and result[3] is not None
        generation = self._load_read(generation, failed, reader, (result, words))
        if generation is None:
            return
        if generation == self._open_generation and self._chat_arrival.hold(
                lambda: self._apply_reader_chat(generation, reader, *result, words=words)):
            return
        if not self._gone() and generation == self._open_generation:
            self._reader = reader
            kept = self._kept_read
            if kept is not None and self._open is not None and kept[0] == self._open.key:
                self._kept_read = None
                if failed and not self._history_known:
                    # Shown, then this failure is told as for any chat that
                    # has its messages. One you're to land on may be newer
                    # than these: it isn't said to be gone.
                    found = self._select_on_load
                    if found is not None and not self._match_is_in(found, kept[1][1]):
                        self._select_on_load = None
                    self._apply_chat(generation, *kept[1], words=kept[2])
                    self._kept_shown = (generation, frozenset(m.key for m in kept[1][1]))
                    self._refresh_subagents(generation, reader)
        self._apply_chat(generation, *result, words=words)
        if self._topic_landing is not None and not self._gone():
            self._land_on_new_topic()  # #780
        if not self._gone() and len(result) > 3 and result[3] is None:
            self._refresh_subagents(generation, reader)  # #468
        if (not self._gone() and generation == self._open_generation and self._open is not None
                and self._open.provider in RUNTIME_PROVIDERS and self._can_edit(self._open)):
            self._prepare_codex_owned(generation)

    def _show_missing_transcript(self, info: SessionInfo):
        if self._chat_loaded:
            return
        self._select_on_load = self._land_on_load = None  # nothing to find a message in
        self._chat_loaded = True
        own = self.store.get(info.cli_session_id, provider=info.provider) if info.is_own else None
        if info.provider == "copilot" and info.is_own:
            # Copilot writes a chat's log only once its first message arrives.
            line = "No messages yet."
            self._chat_loaded = False  # keep looking until it appears
        elif info.provider == IMPORTED:
            line = ("This restored chat's history is gone. Restoring the backup again "
                    "brings it back.")
        elif info.provider != "claude":
            line = f"Chat history is unavailable from {provider_label(info.provider)}. Try refreshing."
        elif info.is_own and (info.cli_session_id in self._runners
                            or (own is not None and not own.started)):
            line = ("No messages yet. Claude is starting this session."
                    if info.cli_session_id in self._runners else
                    rewind_chats.unstarted_line(own) or
                    "No messages yet. The first message didn't reach Claude; send it again "
                    "from the reply box.")
            self._chat_loaded = False  # keep looking until it appears
            self._history_known = True  # nothing in it yet
        elif info.is_own:
            line = ("No transcript found for this session. Claude Code may not have "
                    "saved it, or it was deleted.")
        elif info.cowork:
            line = ("No transcript: this Cowork session's history isn't in its folder in "
                    "the desktop app's files. Open it in Claude to see it there.")
        else:
            line = ("No transcript: this session's history is no longer on disk. Claude "
                    "Code deletes transcripts after its retention period (cleanupPeriodDays "
                    "in Claude's settings).")
        if self._announce_load:
            self._announce_load = False
            where = self._agent_own_chat_sentence(info)
            self._feedback((where + " " if where else "") + f"Loaded {info.title}. {line}")
        self._message_rows.clear()
        self._show_note(line)

    def _show_note(self, line: str) -> None:
        """The messages list shows ``line`` in place of messages: a row, so
        it's there to see and to read again, but not one of the chat's, so
        nothing acts on it. Nothing if it's showing it already: a screen
        reader isn't made to read it again every tick."""
        self._forget_rows()
        if [row.text for row in self.chat_rows.rows] != [line]:
            self.chat_rows.update([Row(NOTE_ROW, line)], fresh=True)

    def _forget_rows(self) -> None:
        """The messages list has none of the chat's messages, or won't have in
        a moment: nothing acts on a row of the last one's."""
        self._chat_keys, self._chat_row_keys = [], []
        self._chat_shown, self._chat_first_lines = {}, {}

    def _announce_compaction(self, session_id, title, text, source, key=''):
        # The SDK and transcript can assign different UUIDs to the same boundary.
        # Pair their first unmatched notices in this turn, in either order (#249).
        state = self._compaction_notices.setdefault(session_id, {
            'keys': {'stream': [], 'reader': []}, 'stream': [], 'reader': [], 'notified': False})
        other_source = 'reader' if source == 'stream' else 'stream'
        if key and key in state['keys'][source]:
            return
        if key:
            state['keys'][source] = (state['keys'][source] + [key])[-64:]
        if state[other_source]:
            state[other_source].pop(0)
            return
        if key and key in state['keys'][other_source]:
            return  # A late duplicate from an earlier turn with a known identity.
        state[source] = (state[source] + [key])[-32:]
        state['notified'] = True
        loaded = self._open is not None and self._open.cli_session_id == session_id
        self._sound(sound_events.COMPACTED, self._open.key if loaded else self._own_key(session_id),
                    own=self._open.is_own if loaded else True)
        # The chat's own news: it settles a "Sent on API credits" (#663).
        self._say(f"{title}: {text}", interrupt=False, about=session_id)

    def _command_speech_state(self, session_id):
        return self._command_speech.setdefault(session_id, {'assistant_text': False, 'spoken': []})

    def _announce_command_output(self, session_id, title, output, *, failed=False, deduplicate=True):
        output = clean_command_output(output)
        if not output:
            return
        signature = ' '.join(output.split())
        if deduplicate:
            state = self._command_speech_state(session_id)
            if signature in state['spoken']:
                return
            state['spoken'] = (state['spoken'] + [signature])[-32:]
        summary = announce.first_sentence(output, 200)
        label = 'Claude Code error: ' if failed else 'Claude Code: '
        text = announce.reply_text(title, label + summary, self.speech.announce)
        if text:
            self._say(text, interrupt=False, about=session_id)
        else:
            self._status(f"{title}: Claude Code command {'failed' if failed else 'finished'}.")

    def _report_muse_history_error(self, error=None):
        """Keep the last good Muse transcript readable during an outage.

        The transport's exception text is intentionally not surfaced here:
        it may include implementation details. A history Muse Code gave
        none of says so, with its reason (MuseNoHistory, the app's own
        words, #701 review). The status bar remains a persistent,
        keyboard-readable indication; speech is emitted once per session
        until a successful read clears it.
        """
        info = self._open
        if info is None or info.provider != "muse":
            return
        from ..providers.muse import MuseNoHistory
        none = isinstance(error, MuseNoHistory)
        said = str(error) if none else _MUSE_HISTORY_FEEDBACK
        if self._muse_history_error_keys.get(info.key) != said:
            self._muse_history_error_keys[info.key] = said
            self._feedback(said)
        # Keep the persistent status canonical even after the one-time
        # feedback announcement updates the same status bar part.
        self._status(_MUSE_NO_HISTORY_STATUS if none else _MUSE_HISTORY_STATUS)

    def _clear_muse_history_error(self):
        info = self._open
        if info is None or info.provider != "muse":
            return
        self._muse_history_error_keys.pop(info.key, None)
        if self._status_latest in (_MUSE_HISTORY_STATUS, _MUSE_NO_HISTORY_STATUS):
            self._status("")

    def _apply_chat(self, generation, changed, messages, unreadable, error,
                    edits=None, turns=0, commands=None, tasks=None, words=None):
        self._reader_busy = False
        pending, self._chat_refresh_pending = self._chat_refresh_pending, False
        if self._gone() or self._closing or self._open is None:
            return
        if generation != self._open_generation:
            # A load for a session that is no longer loaded: start the
            # current one's now rather than waiting for the next tick.
            self._refresh_chat()
            return
        if pending:
            # A stream notice or completed turn can request another read while
            # the first worker still holds the old file snapshot (#249).
            wx.CallAfter(self._refresh_chat)
        if error is not None:
            if self._open.provider == "muse":
                self._report_muse_history_error(error)
            self._select_on_load = self._land_on_load = None
            # A Muse Code chat showing only an error line shows the latest:
            # Muse Code's reason after an outage, or the other way round.
            if not self._chat_loaded or (self._open.provider == "muse" and not self._history_known):
                name = provider_name(self._open.provider)
                from ..providers.muse import MuseNoHistory
                line = (str(error) if isinstance(error, MuseNoHistory)
                        else "Couldn't load this Codex API chat. Try again, or check its key in Tools, API Keys."
                        if self._open.provider == "codex-api" else f"Couldn't load this {name} chat. Try again, or open it in "
                        f"{home_app(self._open.provider)} to read it."
                        if self._open.provider in LISTED_PROVIDERS
                        else f"Couldn't read this transcript: {error}")
                self._message_rows.clear()
                self._show_note(line)
                self._chat_loaded = True
            return
        if self._open.provider == "muse":
            self._clear_muse_history_error()
        # A displayed load-error row is not previously read Muse history.
        # Recovery must not announce its old replies as newly arrived.
        first_load = (not self._chat_loaded
                      or (self._open.provider == "muse" and not self._history_known))
        self._message_rows.known.update(words or {})
        self._history_known = True
        if edits is not None:
            self._chat_edits, self._chat_turns = edits, turns
        if commands is not None:
            self._chat_commands = commands
        if tasks is not None:
            if self._open.provider in ('codex', 'codex-api'):
                state = self._codex_states.get(self._open.key)
                if state is not None and state.plan_received:
                    tasks = self._codex_task_steps(state, turns, messages)
                elif state is not None and state.turn_id and not first_load:
                    tasks = self._chat_tasks
            self._apply_tasks(tasks, first_load)
        # The first good read after a kept one was shown: what it adds may be
        # replies you've heard, so only how many is said, and you go to the
        # newest if you're still on the last message. But the reply of a turn
        # that ended with the chat open was left to the reader to say: by the
        # first read begun after its end was known, this one or a later one.
        kept, self._kept_shown = self._kept_shown, None
        catching_up = kept is not None and kept[0] == generation
        unsaid, self._kept_unsaid = kept if catching_up else self._kept_unsaid, None
        if unsaid is not None and unsaid[0] != generation:
            unsaid = None
        reply_due = (unsaid is not None and self._read_after_turn
                     and self._muse_turn_done == generation)
        if not reply_due:
            self._kept_unsaid = unsaid
        on_last = False
        if catching_up:
            last = [m for m in self._chat_shown.values() if m.kind not in TAIL_KINDS][-1:]
            on_last = bool(last) and self._selected_message() is last[0]
        if first_load or catching_up:
            self._edits_said = len(self._chat_edits)  # what's there is old news
        if not changed and not first_load:
            # A read that found nothing new still counts: a steer whose turn
            # ended is settled by it (#410).
            self._history_reads += 1
            self._favorites_keep_up()  # its turn may have ended since
            self._settle_sent_queued()
            if self._drop_steers_in_history():
                self._rebuild_chat_list()
            if reply_due:  # in a read before this one
                self._say_newest_reply(messages, unsaid[1])
            if self._changes_due:
                self._say_changes(generation)
            return
        before_keys = {m.key for m in self._chat_messages}
        self._chat_messages = messages
        # These messages carry the reply costs read with them (#692).
        self._chat_costs_shown = getattr(self, "_chat_costs_pending", None)
        if any(m.key not in before_keys and m.kind in (ASSISTANT, COMPACTION) for m in messages):
            self._compaction_tokens.pop(self._open.cli_session_id, None)
        self._check_context()
        self._history_reads += 1
        # First, so the rows are written once: the history may have a steered
        # message now.
        self._drop_steers_in_history()
        self._rebuild_chat_list(focus_newest=first_load or on_last,
                                land_row=self._landing_row() if first_load else None)
        self._chat_loaded = True
        self._name_reply_box(self._is_api_chat(self._open))  # a topic's name is read with it
        self._favorites_keep_up()  # #312
        self._settle_sent_queued()
        if self._changes_due and not first_load:
            wx.CallAfter(self._say_changes, generation)  # after the reply
        if first_load:
            target, self._select_on_load = self._select_on_load, None
            if target is not None and target.key == self._open.key:
                # Loaded from Find in All Sessions (#109): on the message found.
                self._announce_load = False
                self._select_match(target, loaded=True)
                return
            note = f" Couldn't read {unreadable} lines." if unreadable else ""
            count = sum(1 for m in self._visible_messages()
                        if m.kind not in TAIL_KINDS and m.kind != TOPIC)
            within = f" in {len(self._open.topics)} topics" if len(self._open.topics) > 1 else ""
            if self._announce_load:
                self._announce_load = False
                where = self._agent_own_chat_sentence(self._open)
                self._feedback((where + " " if where else "") + f"Loaded {self._open.title}, {count} "
                               f"message{'s' if count != 1 else ''}{within}.{note}")
            return
        if catching_up:
            added = sum(1 for m in self._visible_messages() if m.key not in before_keys
                        and m.kind not in TAIL_KINDS and m.kind != TOPIC)
            if added:
                self._feedback(f"{self._open.title}: {added} more message{'s' if added != 1 else ''}.")
            if reply_due:
                self._say_newest_reply(messages, unsaid[1])
            return
        fresh_compactions = [m for m in messages if m.key not in before_keys and m.kind == COMPACTION]
        for message in fresh_compactions:
            self._announce_compaction(self._open.cli_session_id, self._open.title, message.text, 'reader', message.key)
        for message in messages:
            if message.key not in before_keys and message.kind in (COMMAND_OUTPUT, COMMAND_ERROR):
                noticed = self._open.is_own and self._compaction_notices.get(
                    self._open.cli_session_id, {}).get('notified', False)
                if message.kind == COMMAND_OUTPUT and (fresh_compactions or noticed) and message.text.casefold().startswith('compacted'):
                    continue  # The boundary already described this same command.
                self._announce_command_output(self._open.cli_session_id, self._open.title, message.text,
                                              failed=message.kind == COMMAND_ERROR,
                                              deduplicate=self._open.is_own)
        # A message from another session (#123) is news in any session, own
        # or not, and even mid-turn: nothing else would announce it.
        for message in messages:
            if message.key not in before_keys and message.kind == PEER:
                text = announce.peer_text(self._open.title, message.sender, message.text,
                                          self.speech.announce)
                self._sound(sound_events.PEER, self._open.key)
                if text:
                    self._say(text)
        if self._open.is_own and (self._open.provider == "claude" or self._open.key in self._codex_states):
            return  # its turn announces the reply when it finishes
        if self._open.provider == AGENTS:
            return  # each member's turn says so, through the conversation (#248)
        if any(message.key not in before_keys and message.kind == TOOL for message in messages):
            # One sound for what reached the transcript together (#250).
            self._sound(sound_events.TOOL, self._open.key, own=False)
        if self._show_activity:
            # A desktop session's tool calls, as they reach its transcript (#12).
            for message in messages:
                if message.key not in before_keys and message.kind == TOOL:
                    self._queue_activity("tool", message.text)
        fresh = [m for m in messages if m.key not in before_keys and m.kind in _REPLY_KINDS]
        if fresh or any(m.key not in before_keys and m.kind == USER for m in messages):
            self._kept_unsaid = None  # said here, or an earlier turn's
        if reply_due and not fresh:
            self._say_newest_reply(messages, unsaid[1])
        if fresh:
            # The reply is the news now; tool calls before it are old.
            self._clear_activity()
            text = announce.reply_text(self._open.title, fresh[-1].text, self.speech.announce)
            if text:
                self._say(text)
            else:
                self._status(f"{self._open.title}: new message.")

    def _say_newest_reply(self, messages, known) -> None:
        """The newest reply that isn't one of ``known`` (keys), after how many
        messages came."""
        fresh = [m for m in messages if m.key not in known and m.kind in _REPLY_KINDS]
        if fresh:
            self._say(announce.reply_text(self._open.title, fresh[-1].text, self.speech.announce),
                      interrupt=False)

    # Show Tool Activity on: tool calls (and, in The Chat Place's own sessions,
    # what Claude writes between them) are spoken for the open session (#12).
    # They're gathered for a moment and said together, without cutting off
    # the screen reader, so a run of calls is one announcement ("Using Read 4
    # times, then Bash.") and speech never falls far behind.

    def _queue_activity(self, kind: str, text: str):
        self._activity.append((kind, text))
        if self._activity_timer is None:
            self._activity_timer = wx.CallLater(ACTIVITY_DELAY_MS, self._flush_activity)

    def _flush_activity(self):
        if self._gone():
            return
        self._activity_timer = None
        items, self._activity = self._activity, []
        # What Claude wrote last waits for a tool call after it: if none comes,
        # it was the reply, which the end of the turn announces (and drops).
        held = []
        while items and items[-1][0] == "text":
            held.insert(0, items.pop())
        self._activity = held
        if self._open is None or not self._show_activity:
            return
        text = announce.activity_text(items, self.speech.announce)
        if text:
            self._feedback(text)

    def _clear_activity(self):
        """Forget activity not yet said: the session changed, or the turn
        ended and its reply is announced instead."""
        if self._activity_timer is not None:
            self._activity_timer.Stop()
            self._activity_timer = None
        self._activity = []

    def _visible_messages(self) -> List[ChatMessage]:
        if self._show_activity:
            shown = list(self._chat_messages)
        else:
            shown = [m for m in self._chat_messages if not m.is_activity]
        return shown + self._queued_rows()

    def _message_here(self) -> Optional[tuple]:
        """The message you're on in the open chat, to find again if the chat
        is left and opened again (#824): its place among the chat's messages
        (-1 for a row after them: queued or steered), its key and its text.
        While the chat loads, the one it's to land on. None for no message."""
        if self._land_on_load is not None:
            return self._land_on_load[1:]
        if self._select_on_load is not None and self._select_on_load.key == self._open.key:
            found = self._select_on_load
            return found.index, found.message_key, found.favorite.text if found.favorite else ""
        message = self._chat_shown.get(self.chat_rows.selected_key)
        if message is None:
            return None
        index = next((i for i, m in enumerate(self._chat_messages) if m is message), -1)
        return index, message.key, message.text

    def _row_of_message(self, index: int, key: str) -> Optional[int]:
        """The row of a message found earlier: by its place among the chat's
        messages, as a key can be shared (text either side of a tool call is
        one reply's), or by its key if only one row has it."""
        visible = self._visible_messages()
        if 0 <= index < len(self._chat_messages) and self._chat_messages[index].key == key:
            message = self._chat_messages[index]
            row = next((i for i, m in enumerate(visible) if m is message), None)
            if row is not None:
                return row
        keys = [m.key for m in visible]
        return keys.index(key) if key and keys.count(key) == 1 else None

    def _landing_row(self) -> Optional[int]:
        """The row to land on as a chat loads: the message Find in All Sessions
        found in it, or the one you were on as Go to Express left it (#824).
        None, its newest message, if there's none or it can't be found."""
        landing, self._land_on_load = self._land_on_load, None
        found = self._select_on_load
        if found is not None and self._open is not None and found.key == self._open.key:
            # Find in All Sessions' message (#109): on it from the first.
            return self._row_of_message(*self._match_place(found))
        if landing is None or self._open is None or landing[0] != self._open.key:
            return None
        _chat, index, key, text = landing
        row, visible = self._row_of_message(index, key), self._visible_messages()
        if key.startswith(TAIL_PREFIXES):
            # Queued messages are numbered: another may have its number now.
            return row if row is not None and visible[row].text == text else None
        sharing = [i for i, m in enumerate(visible) if m.key == key]
        if len(sharing) < 2:
            return row
        # Several have its key: its text says which, or the start of it, as a
        # reply still being written has grown. The one in its place, if it is.
        same = [i for i in sharing if visible[i].text.startswith(text)]
        return row if row in same else same[0] if len(same) == 1 else None

    def _row_keys(self, visible: List[ChatMessage]) -> List[Hashable]:
        """Each message's row key: who the row is, whatever comes or goes
        around it. A message's own key, numbered among all the chat's messages
        (hidden tool activity too) where several share one (text either side
        of a tool call is one reply's). A queued or steered message's own key
        is its place in the queue, which another takes as it goes, so its row
        is known by its words, and stays the same row once it's sent
        (``_sent_queued_row``)."""
        every = unique_keys([m.key for m in self._chat_messages])
        numbered = {id(m): key for m, key in zip(self._chat_messages, every)}

        def key_of(message: ChatMessage) -> Hashable:
            if message.key.startswith(("queued:", "steering:")):
                return message.key.rpartition(":")[0], message.text
            if message.key.startswith("sent:"):
                return "queued:" + message.key[len("sent:"):], message.text
            return numbered.get(id(message), message.key)
        return unique_keys([key_of(m) for m in visible])

    def _rebuild_chat_list(self, focus_newest: bool = False, rewrite: bool = False,
                           land_row: Optional[int] = None,
                           land_on: Optional[ChatMessage] = None):
        """Bring the list up to date without moving the reader.

        The list control (#876) writes only what changed, and keeps you on
        your message. ``rewrite``: every row reads differently, or many come
        or go (tool activity, columns), so they're all written at once, with
        your place found. ``focus_newest``: the chat's first rows, landing on
        its newest message, or on row ``land_row``. ``land_on``: the message to
        be on, where the one you were on has been deleted.
        """
        if self._express_open:
            return  # the list is Express's (#737); no chat is loaded
        if self._chat_arrival.loading and not self._chat_loaded and not focus_newest:
            return  # empty until the chat is read, which writes every row (#954)
        visible = self._visible_messages()
        self._find_favorite_rows()  # #312
        lines = self._message_rows.lines(visible, self._chat_messages)
        if not visible:
            self._show_note("No messages yet.")
            return
        keys = self._row_keys(visible)
        old_keys, was_shown = self._chat_row_keys, self._chat_shown
        old_first_lines = self._chat_first_lines
        here = self.chat_rows.place_key
        self._chat_keys = [m.key for m in visible]
        self._chat_row_keys = keys
        self._chat_shown = dict(zip(keys, visible))
        self._chat_first_lines = {key: m.list_line() for key, m in zip(keys, visible)}

        # Queued messages (#50) are a tail after the conversation: new
        # messages go in before it, so the rows above never move.
        def in_tail(message: ChatMessage) -> bool:
            return message.key.startswith(TAIL_PREFIXES)
        old_body = [key for key in old_keys if not in_tail(was_shown[key])]
        body = [key for key, m in zip(keys, visible) if not in_tail(m)]
        landing, announce = Landing(), set()
        fresh = (rewrite or focus_newest or not old_keys
                 or body[:len(old_body)] != old_body)
        if land_on is not None and here not in self._chat_shown:
            row = next((i for i, m in enumerate(visible) if m is land_on), None)
            landing = Landing.on(keys[row]) if row is not None else landing
        elif fresh:
            if focus_newest or not old_keys:
                newest = next((i for i in range(len(visible) - 1, -1, -1)
                               if visible[i].kind not in TAIL_KINDS), len(visible) - 1)
                landing = Landing.on(keys[newest if land_row is None else land_row])
            elif here not in self._chat_shown:
                was = was_shown.get(here)
                landing = Landing.on(keys[self._nearest_visible(
                    was.key if was is not None else None, self._chat_keys)])
        elif here in self._chat_shown:
            # A reply growing under you is held as it was until you leave it
            # (#851), once its first line is written and while more can come.
            # Any other change to your row is heard: the reply as it finished,
            # or what became of a message you steered or queued. Not that you
            # made it a favorite, or took that back, which was said (#312).
            if (here, lines[keys.index(here)]) != self._favorite_said and not (
                    self._chat_still_writing() and not in_tail(self._chat_shown[here])
                    and old_first_lines.get(here) == self._chat_first_lines[here]):
                announce.add(here)
        elif here in was_shown:
            sent = self._sent_queued
            landing = Landing.on(keys[self._tail_row_now(
                was_shown[here], self._chat_keys, visible, len(old_body), len(body),
                old_keys.index(here), sent[1] if sent is not None else None)])
        self.chat_rows.update([Row(key, line) for key, line in zip(keys, lines)],
                              landing, announce, fresh=fresh)

    @staticmethod
    def _tail_row_now(was: ChatMessage, keys: List[str], visible: List[ChatMessage], old_body: int,
                      body: int, index: int, sent_text: Optional[str] = None) -> int:
        """The row for the tail row ``was`` you were on (row ``index``), whose
        own row has gone, now the rows are ``keys``. A queued message that's
        been sent stays the row you're on (#822): as the row it was (``_sent_queued_row``), then as
        your message once the chat has it: among your messages new above the
        tail, the one saying ``sent_text``, or with no text known (a runtime
        chat's queue), the first. A steered one is found in the chat the same
        way. Otherwise the row in its place, or the last."""
        key = was.key
        if key.startswith("queued:") and was.text in (sent_text or ""):
            sent = "sent:" + key[len("queued:"):].rsplit(":", 1)[0]
            if sent in keys:
                return keys.index(sent)
        if key.startswith("steering:"):
            sent_text = was.text
        if key.startswith(("queued:", "sent:", "steering:")):
            yours = [row for row in range(old_body, body) if visible[row].kind == USER]
            if sent_text is not None:
                yours = [row for row in yours if visible[row].text.strip() == sent_text.strip()]
            if yours:
                return yours[0]
        return min(index, len(keys) - 1)

    def _nearest_visible(self, key: Optional[str], visible_keys: List[str]) -> int:
        """Row of the last visible message at or before ``key`` in the full
        transcript; the newest if ``key`` is unknown."""
        if not visible_keys:
            return 0
        order = [m.key for m in self._chat_messages]
        if key not in order:
            return next((row for row in range(len(visible_keys) - 1, -1, -1)
                         if not visible_keys[row].startswith(TAIL_PREFIXES)),
                        len(visible_keys) - 1)
        position = order.index(key)
        best = 0
        for row, visible_key in enumerate(visible_keys):
            if visible_key in order and order.index(visible_key) <= position:
                best = row
        return best

    def _chat_still_writing(self) -> bool:
        """Whether the loaded chat's turn is still running, so more of a reply
        can come (MessageRows holds the row you're on only until then, #851).
        Waiting on you, or answered with only background work left, it isn't."""
        return self._sound_loaded_working()

    def _write_finished_row(self):
        """The row held while you were on it, written once its chat has
        finished writing (#851): the turn ends with no event here. (Leaving
        it writes it too: the list control's doing.)"""
        if (self.chat_rows.held is not None and self._chat_row_keys
                and not self._chat_still_writing()):
            # Held only for being marked a favorite, which was said (#312): it
            # stays so until you leave it.
            held = self.chat_rows.held
            said = self._favorite_said
            if (said is None or said[0] != held or held not in self._chat_shown
                    or said[1] != self._message_rows.row(self._chat_shown[held])):
                self._rebuild_chat_list()

    def _chat_command_key(self) -> Optional[Hashable]:
        """The row a command in the messages list or Express means: as the
        session list's (``_session_command_key``)."""
        return (self.chat_rows.focused_key if self._key_command
                else self.chat_rows.command_key())

    def _chat_activated(self, key: Hashable) -> None:
        """A double click on row ``key``, or a screen reader's default action
        on it, which can be on a row you aren't on: you are then."""
        if key != self.chat_rows.focused_key:
            self.chat_rows.update(self.chat_rows.rows, Landing.on(key))
        self._express_activated()

    def _chat_row(self) -> int:
        """Which of the open chat's rows you're on, or -1."""
        key = self.chat_rows.selected_key
        return self._chat_row_keys.index(key) if key in self._chat_shown else -1

    def _selected_message(self) -> Optional[ChatMessage]:
        """The selected message, only while the list shows the messages (not
        a "No messages yet" line). From a menu, the one you opened it on, and
        None if it has gone since (a queued one that was sent, #826)."""
        message = self._chat_shown.get(self._chat_command_key())
        if message is None or not message.key.startswith(TAIL_PREFIXES):
            return message
        # Queued, sent or steered: only while it still is.
        return message if any(m.key == message.key and m.text == message.text
                              for m in self._queued_rows()) else None

    def on_read_message(self):
        """The selected message's full text, in a read-only box to read by
        line, word and character. Closing it returns to the same message."""
        if self._express_open:
            self.express_read_reply()  # the chat's whole latest reply (#737)
            return
        message = self._selected_message()
        if message is None:
            self._feedback("No message selected.")
            return
        self._read_whole_message(message)
        self.chat_rows.focus()  # not again if closing the message put it back (#805, #468)

    def _read_whole_message(self, message: ChatMessage, parent=None, cwd: Optional[str] = None):
        """One message in full, formatted or as text, over ``parent`` (a
        subagent's conversation, #468) or the window. ``cwd``: the chat's
        folder, for its file links, when it isn't the open chat's (Express,
        #737)."""
        if self.speech.formatted_messages and self._show_formatted(message, parent, cwd):
            return
        dialog = MessageDialog(parent or self, message.label, message.whole)
        try:
            dialog.ShowModal()
        finally:
            dialog.Destroy()

    def _show_formatted(self, message: ChatMessage, parent=None,
                        cwd: Optional[str] = None) -> bool:
        """The message as a formatted page (#190). False when that can't be
        shown, or Kelly chose Read as Plain Text: the caller opens the text
        box instead."""
        title = f"Message: {message.label}"
        text = message.whole
        if message.detail:
            # Exactly what was sent reads line for line, not run together
            # as soft breaks.
            text = "\n".join(line + "  " if line.strip() else line
                               for line in text.split("\n"))
        if cwd is None:
            cwd = self._open.cwd if self._open is not None else ''
        return self._show_page(title, message_page(title, text, heading=message.label, cwd=cwd), parent)

    def on_user_guide(self, _event=None):
        """Help, User Guide (#104): the guide as a page, read by heading like
        the shortcuts, or in the text box when the page can't be shown or on
        Read as Plain Text. It ships with the app, so it never needs the web."""
        try:
            text = platform_paths.user_guide_path().read_text(encoding="utf-8")
        except OSError as exc:
            # Only a broken build gets here; the smoke test checks for it.
            wx.MessageBox(f"Couldn't open the user guide: {exc}", APP_NAME,
                          wx.OK | wx.ICON_WARNING, self)
            return
        if self._show_page("User Guide", message_page("User Guide", text)):
            return
        self._modal(MessageDialog(self, "User Guide", markdown_as_text(text)))

    def on_shortcuts(self, _event=None):
        """The keyboard shortcuts as a page: a heading and a table per group.
        The text box when the page can't be shown, or on Read as Plain Text.
        Deliberately not tied to the "formatted page" setting, which is about
        Claude's messages: the shortcuts read best as tables either way."""
        if self._show_page("Keyboard Shortcuts",
                           html_page("Keyboard Shortcuts", shortcuts_html(keys=self.keymap))):
            return
        self._modal(ShortcutsDialog(self, keys=self.keymap))

    def on_read_whole_chat(self, _event=None):
        """View, Read Full Chat as a Web Page (Ctrl+Shift+W, #538): every message in
        the list, as one page to move through by heading, on the selected one. A
        snapshot: reopen it for later messages. Built off the window's thread, as
        a long chat with tool activity on measured 3 seconds."""
        info = self._open
        if info is None:
            self._feedback(self._open_first("to read it as a web page", "Load a chat first."))
            return
        if not self._chat_loaded:
            self._feedback("The messages are still loading.")
            return
        if self._whole_chat_building:
            self._feedback("Still preparing the full chat.")
            return
        messages = [m for m in self._visible_messages() if m.kind not in TAIL_KINDS]
        if not messages:
            self._feedback("This chat has no messages yet.")
            return
        selected = self._selected_message()
        start = next((i for i, m in enumerate(messages) if m is selected), len(messages) - 1)
        title = f"Full chat: {info.title}"
        key, mark = info.key, self._codex_mark()

        def work():
            try:
                page, problem = export.reading_page(title, messages, folder=info.cwd), None
            except Exception as exc:  # noqa: BLE001 - said in the window
                page, problem = None, exc
            wx.CallAfter(self._whole_chat_ready, key, mark, title, messages, start, page, problem)

        self._whole_chat_building = True
        self._feedback("Preparing the full chat.")
        try:
            self._pool.submit(work)
        except RuntimeError:  # the pool is shut down: the window is closing
            self._whole_chat_building = False

    def _whole_chat_ready(self, key, mark, title, messages, start, page, problem):
        self._whole_chat_building = False
        if self._gone() or self._closing:
            return
        self._status("")  # "Preparing" is over, one way or another
        if self._open is None or self._open.key != key:
            # By chat, not generation: a turn ending in the same chat bumps that.
            self._feedback("Another chat was opened, so the full chat didn't open.")
            return
        if problem is not None:
            self._feedback(f"Couldn't prepare the full chat: {problem}")
            return
        if self._codex_may_open(mark, "The full chat is"):
            self._open_whole_chat(title, messages, start, page)

    def _open_whole_chat(self, title, messages, start, page):
        if self._show_page(title, page, start_at=export.message_anchor(start)):
            return
        # Plain text on request, or no web view: on the same message.
        text, tail = export.reading_text(messages, start)
        self._modal(MessageDialog(self, "Full chat", text, title=title, start_tail=tail))

    def _show_page(self, title: str, page: str, parent=None, start_at: str = "") -> bool:
        """Show ``page`` in the formatted view. False when it can't be shown,
        or Kelly chose Read as Plain Text."""
        if not formatted_view_available():
            return False
        try:
            # One page kept and reused on Windows (#693): destroying a web
            # view crashed WebView2 157 while JAWS ran.
            result, link, failed = show_formatted_page(
                parent or self, title, page, start_at, factory=FormattedMessageDialog)
        except RuntimeError as exc:
            self._status(str(exc))
            return False
        shown = result != ID_PLAIN_TEXT
        if failed:
            # The web view died (#693): said once; plain text from now on.
            # The caller opens the text box next, and the screen reader reads
            # that first, so this comes a moment after, rather than cut off.
            # Not if the window has gone meanwhile (a timer on a destroyed
            # frame can crash on a Mac).
            self._later(1500, self._feedback, FORMATTED_BROKEN_TEXT)
        if link:
            wx.CallAfter(self.open_link, link)  # a link to a session in it (#144)
        return shown

    def _message_menu(self) -> wx.Menu:
        """The messages list's context menu. Its handlers are bound on the
        menu itself, so nothing accumulates on the frame."""
        menu = wx.Menu()
        message = self._selected_message()
        if message is not None and message.kind == TOPIC:
            self._add_topic_items(menu)  # #780
        read = menu.Append(wx.ID_ANY, "Read &Full Message\tEnter")
        copy = menu.Append(wx.ID_ANY, "&Copy Message\tCtrl+C")
        if message is not None and self._selected_queued() is not None and self._open is not None:
            provider, key, index = self._open.provider, self._open.key, self._selected_queued()
            codex = provider in ("codex", "codex-api")

            def occurrence():
                if provider == "muse":
                    return self._muse_selected(self._open)[1] if (
                        self._open and self._open.key == key) else None
                state = self._codex_states.get(key)
                if (state is not None and self._open and self._open.key == key
                        and self._selected_queued() == index and index < len(state.queued)):
                    return state.queued[index]
                return None

            checked = codex or provider == "muse"
            selected = occurrence() if checked else None

            def run(action):
                # Dispatch can move an identical later message onto this row
                # while the menu is open. Check identity here and at the worker.
                if checked and (selected is None or occurrence() is not selected):
                    self._feedback("The queued messages changed. Select the message again.")
                    return
                action()

            manage = provider == "claude" or (
                provider in ("codex", "codex-api", "muse") and self._can_edit(self._open))
            steer = provider == "claude" or (
                provider in RUNTIME_PROVIDERS and self._can_steer(self._open))
            if manage and steer:
                now = menu.Append(wx.ID_ANY, "Send &Now\tCtrl+Enter")
                menu.Bind(wx.EVT_MENU, lambda e: run(self.send_queued_now), now)
            if steer:
                item = menu.Append(wx.ID_ANY, "S&teer\tCtrl+Alt+Enter")
                menu.Bind(wx.EVT_MENU, lambda e: run(self.steer_queued), item)
            if manage:
                edit = menu.Append(wx.ID_ANY, "&Edit Queued Message")
                remove = menu.Append(wx.ID_ANY, "&Remove Queued Message\tDelete")
                menu.Bind(wx.EVT_MENU, lambda e: run(self.edit_queued), edit)
                menu.Bind(wx.EVT_MENU, lambda e: run(self.remove_queued), remove)
            if manage or steer:
                menu.AppendSeparator()
        has_code = message is not None and bool(find_code_blocks(message.text))
        blocks = menu.Append(wx.ID_ANY, "Code &Blocks...\tCtrl+Shift+B")
        copy_code = menu.Append(wx.ID_ANY, "Copy &Last Code Block\tCtrl+Shift+C")
        if (message is not None and message.kind not in TAIL_KINDS
                and self._subagents_in_turn(message.turn)):
            # On the Agent call and the reply of a turn that used subagents (#468).
            subs = menu.Append(wx.ID_ANY, "Suba&gents...")
            menu.Bind(wx.EVT_MENU, lambda e: self.on_message_subagents(), subs)
        relay_item = menu.Append(wx.ID_ANY, self._keyed("&Send Reply to Another Chat...",
                                                       "send_reply_to_another_chat"))
        relay_item.Enable(message is not None and message.kind in relay.RELAYABLE)
        menu.Bind(wx.EVT_MENU, lambda e: self.on_send_reply_to(), relay_item)
        # Going back to this message (#468): Claude chats only; elsewhere
        # they aren't offered rather than refused.
        if self._open is not None and self._open.provider in ('claude', 'codex'):
            try:
                can_branch = self.sessions.capabilities(self._open).branch
            except ValueError:
                can_branch = False
            rewind_item = menu.Append(wx.ID_ANY, self._keyed("Retr&y from Here...", "retry_from_here"))
            anchored = message is not None and bool(message.key if self._open.provider in ('codex', 'codex-api') else message.uuid)
            rewind_item.Enable(can_branch and anchored and message.kind == USER)
            menu.Bind(wx.EVT_MENU, lambda e: self.on_rewind_to_here(), rewind_item)
            branch_item = menu.Append(wx.ID_ANY, "Branc&h from Here")
            branch_item.Enable(can_branch and message is not None
                               and message.kind in rewind_chats.BRANCHABLE
                               and anchored)
            menu.Bind(wx.EVT_MENU, lambda e: self.on_branch_from_here(), branch_item)
        elif (self._open is not None and self._open.provider == "muse" and self._open.is_own
              and self._can_edit(self._open)):
            rewind_item = menu.Append(wx.ID_ANY, self._keyed("Retr&y from Here...", "retry_from_here"))
            rewind_item.Enable(message is not None and message.kind == USER and bool(message.key))
            menu.Bind(wx.EVT_MENU, lambda e: self.on_rewind_to_here(), rewind_item)
            branch_item = menu.Append(wx.ID_ANY, "Branc&h from Here")
            branch_item.Enable(message is not None and message.kind in rewind_chats.BRANCHABLE
                               and bool(message.key))
            menu.Bind(wx.EVT_MENU, lambda e: self.on_branch_from_here(), branch_item)
        favorite = menu.AppendCheckItem(wx.ID_ANY, self._keyed("Fa&vorite", "favorite"))  # #312
        favorite.Check(self._favorite_of(message) is not None)
        favorite.Enable(message is not None and message.kind not in TAIL_KINDS)
        menu.Bind(wx.EVT_MENU, self.on_favorite, favorite)
        # Properties stays last, as on the session list's menu.
        props = menu.Append(wx.ID_ANY, self._keyed("&Properties...", "properties"))
        read.Enable(message is not None)
        copy.Enable(message is not None)
        props.Enable(message is not None)
        menu.Bind(wx.EVT_MENU, lambda e: self.on_properties(), props)
        blocks.Enable(message is not None)
        copy_code.Enable(has_code)
        menu.Bind(wx.EVT_MENU, lambda e: self.on_read_message(), read)
        menu.Bind(wx.EVT_MENU, lambda e: self._copy_message(), copy)
        menu.Bind(wx.EVT_MENU, lambda e: self.on_code_blocks(), blocks)
        menu.Bind(wx.EVT_MENU, lambda e: self.copy_last_code_block(), copy_code)
        return menu

    def on_code_blocks(self):
        """The selected message's code blocks (#17), on the Lists dialog's
        Code Blocks tab (#279)."""
        if not self._express_open and self._selected_message() is None:
            self._feedback("No message selected.")
            return
        self.on_lists(lists.CODE, lists.SCOPE_MESSAGE)

    def on_links(self):
        """Tools, Links (Ctrl+L, #190): every link in the chat, on the Lists
        dialog's Links tab (#279)."""
        self.on_lists(lists.LINKS, lists.SCOPE_CHAT)

    def on_tasks(self):
        """Tools, Tasks (Ctrl+Shift+J, #231): the task list for the whole
        chat, on the Lists dialog's Tasks tab."""
        self.on_lists(lists.TASKS, lists.SCOPE_CHAT)

    def _apply_tasks(self, tasks, first_load: bool):
        """The loaded chat's task list as just read (#231). A task marked done
        since the last read is announced at the Full level, without cutting
        off anything being said; what's there when a chat loads is old news."""
        before = self._task_statuses
        self._chat_tasks = tasks
        # No list (none yet, or a transcript caught mid-rewrite) leaves no
        # baseline, so the read that finds the list doesn't announce it whole.
        self._task_statuses = tasklist.statuses(tasks) if tasks else None
        if before is None or first_load or self.speech.announce != ANNOUNCE_FULL:
            return
        text = tasklist.done_text(tasklist.newly_done(before, tasks), tasks)
        if text:
            self._say(text, interrupt=False)

    def on_lists(self, category: Optional[str] = None, scope: Optional[str] = None):
        """Tools, Lists (Ctrl+Shift+I, #279): code blocks, links, changed
        files, commands, decisions and tasks (#231, #318), for the selected
        message or the whole chat. It opens on the kind used last; Code
        Blocks, Links, Changed Files and Tasks open it on their own kind. The
        messages are as the list shows them (tool calls and results only with
        Show Tool Activity on). In Express, it's the latest reply you're on
        (#971)."""
        if self._express_open:
            self.express_lists(category)
            return
        info = self._open
        if info is None:
            self._feedback("No session loaded.")
            return
        if not self._chat_loaded:
            self._feedback("The messages are still loading.")
            return
        category = category or self._lists_category
        messages = [m for m in self._visible_messages() if m.kind not in TAIL_KINDS]
        selected = self._selected_message() or (messages[-1] if messages else None)
        # A queued message isn't in a turn yet: its files, commands and
        # decisions are the latest turn's.
        turn = self._chat_turns if selected is not None and selected.kind in TAIL_KINDS else None
        if scope is None:
            scope = lists.SCOPE_CHAT
        try:
            files_supported = bool(getattr(self.sessions.capabilities(info), "changes", False))
        except ValueError:
            files_supported = False
        edits = list(self._chat_edits) if files_supported else []
        # Codex's child conversations are read into the same list (#558);
        # leaving them out had Lists say "none" in a chat that has some.
        subagent_list = list(self._chat_subagents) if info.provider in ("claude", "codex", "muse") else []
        # Edits a subagent made count too, marked with who made them (#468).
        # Sorted by turn (stably), so files read in the order first changed.
        if files_supported and subagent_list:
            edits = sorted(edits + self._subagent_edits(), key=lambda e: e.turn)
        commands = list(self._chat_commands)
        tasks = list(self._chat_tasks)
        cwd = info.cwd
        # For unsupported categories, say so rather than show
        # an empty list that reads as "none" (#279).
        unavailable = {}
        provider = provider_label(info.provider)
        if not files_supported:
            unavailable[lists.FILES] = f"Changed files aren't listed for {provider} chats yet."
        if info.provider != "claude":
            # Muse Code's shell commands are read from its history (#701).
            if info.provider != "muse":
                unavailable[lists.COMMANDS] = f"Commands aren't listed for {provider} chats yet."
            unavailable[lists.DECISIONS] = f"Decisions aren't listed for {provider} chats yet."
            if info.provider in ('codex', 'codex-api'):
                if not info.is_own:
                    unavailable[lists.TASKS] = ("No task list. Task lists are kept only for Codex chats "
                                                "run in The Chat Place.")
            else:
                unavailable[lists.TASKS] = f"Tasks aren't listed for {provider} chats yet."
            if info.provider not in ('codex', 'codex-api', 'muse'):
                unavailable[lists.SUBAGENTS] = f"Subagents aren't listed for {provider} chats yet."
        approvals, approvals_problem = self._approvals_for(info)
        if approvals_problem:
            unavailable[lists.APPROVALS] = approvals_problem

        def build(tab, tab_scope):
            # Subagents as read now: after a conversation closes, its row
            # is built again with how it stands then (#468).
            current = (list(self._chat_subagents) if tab == lists.SUBAGENTS and subagent_list
                       else subagent_list)
            return lists.build(tab, tab_scope, messages, selected, edits, commands,
                               lambda f: self._describe_changed_file(f, cwd), turn, tasks,
                               marks=self.speech.change_marks, subagents=current,
                               approvals=approvals, cwd=cwd)

        returning_to = wx.Window.FindFocus()
        dialog = ListsDialog(self, info.title, build, self._copy_text, self._feedback,
                             category=category, scope=scope, unavailable=unavailable,
                             open_subagent=self._open_subagent)
        try:
            self._show_lists(dialog)
            chosen = dialog.chosen_link
            containing = dialog.chosen_containing_folder
            self._lists_category = dialog.category
        finally:
            dialog.Destroy()
        if returning_to:
            returning_to.SetFocus()
        if chosen is not None:
            self._open_found_link(chosen, containing=containing)

    def _approvals_for(self, info):
        """The loaded chat's approval decisions for Lists (#564), oldest
        first, and what to say instead when there are none to list: Codex's
        automatic review and your saved rules, in Codex chats run here. The
        history is a small local file, so it's read here, not on a thread."""
        if info.provider == "muse":
            if not info.is_own:
                return [], ("Auto approvals are listed only for Muse Code chats run in "
                            "The Chat Place.")
            from .. import approvals as approval_reader
            rows = [("", approval_reader.MUSE_PREFIX + request_id, text)
                    for request_id, text in self._muse_decisions.get(info.cli_session_id, ())]
            return rows, ""
        if info.provider not in ('codex', 'codex-api') or not info.is_own:
            if info.provider in ('codex', 'codex-api'):
                return [], "Auto approvals are listed only for Codex chats run in The Chat Place."
            return [], f"Auto approvals aren't listed for {provider_label(info.provider)} chats yet."
        from .. import approvals
        state = self._codex_states.get(info.key)
        live = getattr(state, "permission_notices", ()) if state is not None else ()
        record = self.store.get(info.cli_session_id, provider=info.provider)
        try:
            saved = self.sessions.owned_action("review_history", record) if record is not None else ()
        except Exception as exc:  # noqa: BLE001 - this run's are still worth listing
            from ..codex_diagnostics import record_failure
            record_failure(exc)
            backend = getattr(self.sessions, "_providers", {}).get("codex")
            if backend is not None and getattr(backend, "runtime", None) is None:
                return [], "Auto approvals can't be listed until Codex is available."
            if not live:
                return [], "The approval history couldn't be read. Its file was kept as it was."
            # Said once Lists has focus, so a short list isn't taken for all
            # of them; said before, a screen reader drops it as focus moves.
            self._later(700, self._feedback,
                        "The approval history couldn't be read, so only this session's "
                        "approvals are listed. Its file was kept as it was.")
            saved = ()
        return approvals.merge(saved, live), ""

    def _show_lists(self, dialog):
        """Show Tools, Lists modally. Tests replace this to act on the dialog
        without showing it."""
        return dialog.ShowModal()

    def _open_found_link(self, chosen, containing: bool = False):
        """A link chosen in Lists: The Chat Place's own links here, never the
        shell; files through the shared safety check, others in the browser."""
        if chosen.is_session_link:
            self.open_link(chosen.url)
            return
        try:
            if chosen.file_path:
                platform_paths.open_local_file(chosen.file_path, containing=containing)
            elif chosen.can_open:
                platform_paths.open_url(chosen.url)
            else:
                self._feedback(chosen.why_not())
                return
        except (OSError, ValueError) as exc:
            wx.MessageBox(f"Couldn't open the link: {exc}\n\nIt's {chosen.url}", APP_NAME,
                          wx.OK | wx.ICON_WARNING, self)
            return
        self._feedback(f"Opening {chosen.address}.")

    def on_properties(self):
        """Session, Properties (Alt+Enter, #214): the focused message's
        properties in the messages list; anywhere else, the session's
        (_selected_session: the highlighted one in the session list, else
        the loaded one, or in Express the chat you're on). A session's need its whole transcript read, so
        that's done in the background and the dialog opens when it's read."""
        returning_to = wx.Window.FindFocus()
        if returning_to is self.chat_list and not self._express_open:
            message = self._selected_message()
            if message is None:
                self._feedback("No message selected.")
                return
            position = next(i for i, m in enumerate(self._chat_shown.values(), 1) if m is message)
            total = len(self._chat_shown)
            lines = properties.message_properties(message, position, total)
            self._show_properties(f"Properties of message {position} of {total}", lines,
                                  returning_to)
            return
        info = self._selected_session()
        if info is None:
            self._feedback("No session selected.")
            return
        if info.provider == AGENTS:
            lines = self._agent_properties(info)
            if lines:
                self._show_properties(f"Properties of {info.title}", lines, returning_to)
            return
        if info.key in self._properties_busy:
            # Alt+Enter twice. Said, as a Muse Code that has stopped answering
            # can take a minute; another AI's chat doesn't wait for it (#701).
            self._feedback(f"Still reading the properties of {info.title}.")
            return
        # One at a time for each provider: if it's stuck the next would wait as
        # well, and three would take every worker its chats use.
        first = next((other for other in self._properties_busy.values()
                      if other.provider == info.provider), None)
        if first is not None:
            self._feedback(f"Still reading the properties of {first.title}. "
                           f"{provider_name(info.provider)} chats are read one at a time.")
            return
        key = info.key  # kept: Claude can give the open chat another as it starts
        self._properties_busy[key] = info
        # Read here, on the window's thread, where the store is kept.
        copied_from = (subagents.source_transcripts(self.store, info)
                       if info.provider == "claude" else [])

        def work():
            transcript, path, size, error = None, "", 0, ""
            subagent_count = None
            try:
                reader, path, size = self.sessions.open_reader_with_facts(info)
                if reader is not None:
                    reader.refresh()
                    transcript = reader.transcript
                if info.provider == "claude" and path:
                    subagent_count = subagents.count(path, copied_from, transcript)  # #468
            except Exception as exc:  # noqa: BLE001 - say what can be said without it
                transcript, error = None, str(exc) or type(exc).__name__
            # Its branch and worktree, for any provider's chat (#331, #561).
            branch_facts = []
            folder = info.cowork_folder if info.cowork else info.cwd
            if folder and os.path.isdir(folder):
                git = workplaces.find_git()
                try:
                    branch_facts = workplaces.branch_facts(git, folder) if git else []
                except Exception:  # noqa: BLE001 - Properties without them, not an error
                    branch_facts = []
            wx.CallAfter(self._session_properties_read, info, transcript, path, size, error,
                         returning_to, subagent_count, branch_facts, key)

        try:
            muse_workers.pool_for(self, info).submit(work)
        except RuntimeError:  # the pool is shut down: the window is closing
            self._properties_busy.pop(key, None)

    def _session_properties_read(self, info, transcript, path, size, error, returning_to,
                                 subagent_count=None, branch_facts=(), key=None):
        self._properties_busy.pop(key or info.key, None)
        if self._gone() or self._closing:
            return
        if self._open_modal() is not None:
            # Another dialog opened while the transcript was read: don't
            # stack this one on it and send focus behind it. It may be another
            # chat's Properties, so say whose these are.
            self._feedback(f"Properties of {info.title}: another window is open. Close it and "
                           f"press {key_name(your_key('Alt+Enter'))} on that chat again.")
            return
        own = self.store.get(info.cli_session_id, provider=info.provider) if info.is_own else None
        if transcript is not None and info.provider in ('codex', 'codex-api'):
            state = self._codex_states.get(info.key)
            if state is not None and state.plan_received:
                transcript = dataclasses.replace(transcript, tasks=self._codex_task_steps(
                    state, transcript.turns, transcript.messages))
            elif (self._open is not None and self._open.key == info.key and self._chat_loaded):
                transcript = dataclasses.replace(transcript, tasks=list(self._chat_tasks))
        model = transcript.model if transcript is not None else ""
        running = getattr(self._codex_states.get(info.key), 'model', '') if info.provider in ('codex', 'codex-api') else ''
        api_spent = None
        api_cost = ''
        if own is not None and own.billing == "api":
            from ..spend_ledger import default_ledger
            try:
                ledger = default_ledger('openai' if info.provider == 'codex-api' else 'claude')
                api_spent = ledger.totals().chat_all_time.get(
                    info.key if info.provider == 'codex-api' else info.cli_session_id, 0.0)
                if info.provider == 'codex-api':
                    from ..openai_billing import chat_cost_words
                    api_cost = chat_cost_words(ledger, info.key)
            except Exception:  # noqa: BLE001 - Properties without it, not an error
                api_spent = None
        # A Claude chat kept open for the checks Claude set (#749).
        runner = self._runners.get(info.cli_session_id) if info.provider == "claude" else None
        waits = (self._waits_words(runner)
                 if getattr(runner, "waiting_for_waits", False) else "")
        try:
            lines = properties.session_properties(
                info, transcript, path, size, own, self._reported_window(info, model),
                read_error=error, subagent_count=subagent_count, running_model=running,
                api_spent=api_spent, api_cost=api_cost, waits=waits)
        except Exception as exc:  # noqa: BLE001 - a dialog that says so, not a traceback
            lines = [f"Error: couldn't list this session's properties ({exc})"]
        membership = self._agent_membership(info)
        if membership is not None:
            # With what kind of chat it is, not after everything else (#885).
            conversation, member = membership
            after = next((i + 1 for i, line in enumerate(lines) if line.startswith("Kind: ")),
                         len(lines))
            lines.insert(after, f"Agent conversation: {conversation.title}, as {member.name}.")
        lines = properties.with_branch_facts(lines, branch_facts)
        self._show_properties(f"Properties of {info.title or 'Untitled session'}", lines,
                              returning_to, codex_info=info if info.provider in ('codex', 'codex-api') else None)

    def _show_properties(self, title, lines, returning_to, codex_info=None):
        if codex_info is not None:
            lines = self._rule_property_rows(lines, properties.saved_rule_lines(pending=True))
        dialog = PropertiesDialog(self, title, lines, self._copy_properties)
        if codex_info is not None:
            def rules_ready(result, failed):
                if not dialog or dialog.IsBeingDeleted():
                    return
                rows = properties.saved_rule_lines(
                    None if failed else result,
                    (result or 'Codex command rules could not be checked.') if failed else '')
                selected = dialog.list.GetSelection()
                dialog._lines = self._rule_property_rows(dialog._lines, rows)
                dialog.list.Set(dialog._lines)
                if dialog._lines:
                    dialog.list.SetSelection(min(max(selected, 0), len(dialog._lines) - 1))
            if codex_info.provider == 'codex-api':
                self._codex_work(lambda: self.sessions.saved_rule_count('codex-api', codex_info.cwd), rules_ready)
            else:
                self._load_codex_rules(codex_info.cwd, rules_ready)
        self._modal(dialog)
        if returning_to:
            returning_to.SetFocus()

    @staticmethod
    def _rule_property_rows(lines, rows):
        prefixes = ('Saved user/system rule files', 'Saved command rules')
        index = next((i for i, line in enumerate(lines) if line.startswith(prefixes)), len(lines))
        kept = [line for line in lines if not line.startswith(prefixes)]
        return kept[:index] + rows + kept[index:]

    def _copy_properties(self, text: str, one_line: bool):
        if self._copy_text(text):
            self._feedback("Copied the line." if one_line else "Copied the properties.")
        else:
            self._feedback("Couldn't open the clipboard.")

    def on_about_you(self):
        """View local customization files, with a provider switch (#92, #305)."""
        cwds = sorted({s.cwd for s in self._snapshot.sessions
                       if s.cwd and s.provider == "claude"})
        self._feedback("Reading Claude's customization files…")
        # On the pool: a session folder on a disconnected or network drive
        # can take seconds to answer.
        self._read_about_you(cwds, lambda kinds: self._show_about_you(kinds, cwds))

    def _read_about_you(self, cwds, done, provider="claude"):
        """The provider's ``about_you.collect`` or ``collect_codex`` in the
        background, then ``done(kinds)`` on the UI thread. If it failed,
        ``done(None)``, and the failure is said unless ``done`` returns False:
        the dialog has moved on to another provider, so it's no longer news."""
        def failed(message):
            if done(None) is not False:
                self._feedback(message)

        def work():
            try:
                kinds = (about_you.collect_codex(cwds, home=platform_paths.codex_api_home()) if provider == 'codex-api'
                         else about_you.collect_codex(cwds) if provider == 'codex'
                         else about_you.collect(cwds))
            except Exception as exc:  # noqa: BLE001
                wx.CallAfter(failed, f"Couldn't read {provider.title()} customization files: {exc}")
                return
            wx.CallAfter(done, kinds)
        self._pool.submit(work)

    def _show_about_you(self, kinds, cwds):
        if kinds is None:
            return
        def copy(path: str):
            self._feedback("Copied the file's location." if self._copy_text(path)
                           else "Couldn't open the clipboard.")

        def provider_load(provider, done):
            folders = sorted({s.cwd for s in self._snapshot.sessions
                              if s.cwd and s.provider == provider})
            def loaded(fresh):
                accepted = done(fresh)
                if accepted and fresh is not None:
                    self._feedback(provider.title() + ": " + about_you.summary(
                        fresh, provider.title()))
                return accepted
            self._read_about_you(folders, loaded, provider)
        self._modal(AboutYouDialog(self, kinds, lambda done: provider_load("claude", done), platform_paths.edit_file,
                                   platform_paths.show_in_folder, copy, provider_load))

    def copy_last_code_block(self):
        """Ctrl+Shift+C: the last code block of the selected message, usually
        the one Claude means you to run or keep."""
        message = self._selected_message()
        if message is None:
            self._feedback("No message selected.")
            return
        blocks = find_code_blocks(message.text)
        if not blocks:
            self._feedback("This message has no code blocks.")
            return
        self._copy_code_block(blocks[-1])

    def _copy_code_block(self, block):
        if self._copy_text(block.code):
            self._feedback(f"Copied: {block.describe()}.")
        else:
            self._feedback("Couldn't open the clipboard.")

    def _message_menu_position(self, event=None, listbox=None) -> wx.Point:
        """Where a list's menu opens: at the mouse for a right-click, at the
        selected row for the Applications key or Shift+F10 where wx can say
        where that row is (wxPython 4.3's ListBox can't: its top left)."""
        listbox = listbox or self.chat_list
        position = event.GetPosition() if event is not None else wx.DefaultPosition
        if position != wx.DefaultPosition:
            return listbox.ScreenToClient(position)
        index = listbox.GetSelection()
        try:
            rect = listbox.GetItemRect(max(index, 0))
            if rect.height > 0:
                return wx.Point(rect.x + 8, rect.y + rect.height)
        except (AttributeError, NotImplementedError):
            pass
        return wx.Point(8, 8)

    def _on_message_menu(self, event=None):
        """Right-click, the Applications key, Shift+F10 or VO+Shift+M in the
        messages list. As in the session list (_on_session_menu), the menu
        is for the row clicked, and focus goes to the list: VO+Shift+M can
        open it from the VoiceOver cursor while focus is elsewhere."""
        if self._closing:
            return
        self.chat_rows.menu_wait_over()  # what the last menu held is written first
        position = event.GetPosition() if event is not None else wx.DefaultPosition
        if position != wx.DefaultPosition:
            # A list box doesn't select the row right-clicked, so the menu
            # meant the old highlight while the mouse was on another message.
            row = self.chat_list.HitTest(self.chat_list.ScreenToClient(position))
            shown = [r.key for r in self.chat_rows.shown_rows()]  # what's clicked
            if not 0 <= row < len(shown):
                return
            self.chat_rows.focus_on(shown[row])
        else:
            self.chat_rows.focus()
        # A key opened it, perhaps, but its command is the menu's: it acts on
        # the row you were on as it opened (the list control's, #826).
        before, self._key_command = self._key_command, False
        try:
            if self._express_open:
                self._express_show_menu(event)
                return
            menu = self._message_menu()
            self._popups_open += 1
            try:
                self.chat_rows.popup_menu(menu, self._message_menu_position(event))
            finally:
                menu.Destroy()
                self._popups_open -= 1
        finally:
            self._key_command = before

    def _session_menu(self):
        """The session list's context menu (#89), as (menu, {item id:
        handler}). The commands for the selected row, from the Session, File
        and Chat menus."""
        info = self._selected_session()
        menu = wx.Menu()
        actions = {}
        if info is None:
            return menu, actions

        def add(label, handler, enable=True):
            item = menu.Append(wx.ID_ANY, label)
            item.Enable(enable)
            actions[item.GetId()] = handler
        add("&Load Session\tEnter", self.on_open_session)
        conversation = info.provider == AGENTS
        if conversation:
            # An agent conversation (#248): its members and hand-offs here,
            # and none of a single chat's Claude commands.
            add("Agent Conversation &Members...", self.on_agent_members)
            add("&Hand-offs...", self.on_agent_mode)
        imported = info.provider == IMPORTED
        add(self._keyed("Open in &Claude", "open_in_claude"), self.on_open_in_claude, info.can_open_in_claude)
        add(self._keyed("Copy Session Lin&k...", "copy_session_link"), self.on_copy_session_link,
            not conversation and not imported)
        if not info.is_own and not conversation and not imported:
            # Heard as unavailable for a Cowork session (#91), whose button is hidden.
            add(self._keyed("Con&tinue Here...", "continue_here"), self.on_continue_here, not info.cowork)
        # By the session's own capability, so Codex's chats have it too (#468).
        # A Claude chat without it (Cowork) is listed, heard as unavailable.
        try:
            aside = self.sessions.capabilities(info).aside
        except ValueError:
            aside = False
        if info.source != "kept" and (aside or info.provider == "claude"):
            add(self._keyed("Ask &Aside...", "ask_aside"), self.on_ask_aside, aside)
        add(self._keyed("Re&name Session...", "rename_session"), self.on_rename)
        add("&Remote Control...", self.on_remote_control, not conversation and not imported)
        menu.AppendSeparator()
        add(self._keyed("Add to &Group...", "add_to_group"), self.on_add_to_group)
        add("Remove from Gro&up...", self.on_remove_from_group,
            bool(self.groups.groups_of(info.key)))
        add(self._keyed("&Export Session...", "export_session"), self.on_export)
        favorite = menu.AppendCheckItem(wx.ID_ANY, self._keyed("Fa&vorite", "favorite"))  # #312
        favorite.Check(self.favorites.has_chat(info))
        actions[favorite.GetId()] = self.on_favorite
        menu.AppendSeparator()
        if info.key in self.hidden:
            add("&Bring Back Session", self.on_unhide)
        else:
            add("H&ide Session\tDelete", self.on_hide)
        if info.is_own or conversation or imported or info.source == "kept":
            add("Delete Session &Permanently...\tShift+Delete", self.on_delete_permanently)
        menu.AppendSeparator()
        add(self._keyed("Pr&operties...", "properties"), self.on_properties)
        return menu, actions

    def _on_session_menu(self, event=None):
        """Right-click, the Applications key or Shift+F10 in the session list.
        The choice runs once the menu has closed and focus is back on the
        list, so the command means the session you were on as the menu
        opened, not the loaded one (see _selected_session), even if a refresh
        moved the rows meanwhile (#826)."""
        if self._closing:
            return
        # Within a moment of the last menu, its rows are still waiting: they're
        # written first, so a right-click finds the row clicked, and the menu
        # captures it, not the row you were on (#954).
        self.session_rows.menu_wait_over()
        position = event.GetPosition() if event is not None else wx.DefaultPosition
        if position != wx.DefaultPosition:
            # A right-click: a list box neither selects the row clicked nor
            # takes focus, so do both first, or the menu and its command
            # would mean the loaded session or the old highlight.
            row = self.session_list.HitTest(self.session_list.ScreenToClient(position))
            shown = [r.key for r in self.session_rows.shown_rows()]  # what's clicked
            if not 0 <= row < len(shown):
                return
            self.session_rows.focus_on(shown[row])
        else:
            self.session_rows.focus()
        menu, actions = self._session_menu()
        if not actions:
            menu.Destroy()
            self._feedback("No session selected.")
            return
        # Both lists hold still while it's open (their own doing, #826). The
        # command acts on the chat you were on as it opened (menu_choice,
        # command_key), until it has finished.
        self._popups_open += 1
        try:
            chosen = self.session_rows.menu_choice(
                menu, self._message_menu_position(event, self.session_list))
        finally:
            menu.Destroy()
            self._popups_open -= 1
        # A key opened it, perhaps, but its command is the menu's.
        before, self._key_command = self._key_command, False
        try:
            handler = actions.get(chosen)
            if handler is not None:
                self.session_rows.focus()
                handler()
        finally:
            self._key_command = before

    def on_toggle_activity_menu(self, _event):
        self._set_activity(self.activity_item.IsChecked())

    def on_toggle_activity_check(self, _event):
        self._set_activity(self.activity_check.GetValue())

    def _sync_activity_controls(self, show: bool):
        """The loaded session's Show Tool Activity, on the menu and the check
        box, without saying anything (loading a session)."""
        self._show_activity = show
        self.activity_item.Check(show)
        self.activity_check.SetValue(show)

    def _set_activity(self, show: bool):
        """Show Tool Activity (Ctrl+T), for the loaded session only and kept
        with it (#162)."""
        info = self._open
        if info is None:
            self._sync_activity_controls(False)
            self._feedback(self._open_first(
                "to show its tool activity",
                "No session loaded. Show Tool Activity is set for each session."))
            return
        self._sync_activity_controls(show)
        if not show:
            self._clear_activity()
        kept = True
        try:
            if show:
                self.tool_activity.add(info.key)
            else:
                self.tool_activity.discard(info.key)
        except OSError:
            kept = False  # still shown (or hidden) now, just not remembered
        if self._chat_loaded and self._chat_messages:
            self._rebuild_chat_list(rewrite=True)
        said = (f"Tool activity shown in {info.title}." if show
                else f"Tool activity hidden in {info.title}.")
        if not kept:
            said += " The Chat Place couldn't save this, so it won't be remembered."
        self._feedback(said)

    # ------------------------------------------------------- open in Claude

    # --------------------------------------------------------- export (#33)

    def _export_source(self, info: SessionInfo):
        """What to export: the loaded session's messages as the list shows
        them, or another session's identity (read later through its backend,
        off the window's thread). (messages, None), (None, session), or
        (None, None) when the backend has no history."""
        if self._open is not None and info.key == self._open.key and self._chat_loaded:
            return [m for m in self._visible_messages() if m.kind not in TAIL_KINDS], None
        try:
            return None, info if self.sessions.has_history(info) else None
        except ValueError:
            return None, None

    def on_export(self, topic=None):
        """File, Export Session (Ctrl+E): save the conversation as
        Markdown, a web page or plain text. Reading a long transcript and
        rendering it happen in the background, so the window never stops
        answering the screen reader. ``topic``: one topic of the loaded chat
        instead (#780), as (its title, its messages)."""
        info = self._open if topic is not None else self._selected_session()
        if info is None:
            self._feedback("No session selected.")
            return
        title = info.title
        if topic is not None:
            (title, messages), transcript = topic, None
        else:
            messages, transcript = self._export_source(info)
        if not messages and transcript is None:
            note = (f"{info.title} has no messages to export. Try loading the chat again."
                    if info.provider in LISTED_PROVIDERS else
                    f"{info.title} has no messages to export (its transcript isn't on disk).")
            wx.MessageBox(note, APP_NAME, wx.OK | wx.ICON_INFORMATION, self)
            return
        documents = os.path.join(os.path.expanduser("~"), "Documents")
        dialog = wx.FileDialog(
            self, f"Export {title}", defaultDir=documents if os.path.isdir(documents) else "",
            defaultFile=export.default_filename(title),
            wildcard="|".join(part for _fmt, part in export.FORMATS),
            style=wx.FD_SAVE | wx.FD_OVERWRITE_PROMPT)
        try:
            if dialog.ShowModal() != wx.ID_OK:
                return
            path = dialog.GetPath()
            fmt = export.FORMATS[max(0, dialog.GetFilterIndex())][0]
        finally:
            dialog.Destroy()
        # The file name's extension wins over the list's choice if they differ.
        extension = os.path.splitext(path)[1].lower().lstrip(".")
        if extension in (export.MARKDOWN, export.HTML, export.TEXT):
            fmt = extension
        elif extension == "htm":
            fmt = export.HTML
        else:
            path += "." + fmt
            # The dialog asked about overwriting the name as typed, not this one.
            if os.path.exists(path) and not ask_yes_no(
                    f"{os.path.basename(path)} already exists. Replace it?", "Export Session", self):
                return
        self._feedback(f"Exporting {title}.")
        # As the screen shows it for the loaded session (even if saving the
        # setting failed); as kept, for any other.
        show_activity = (self._show_activity if self._open is not None
                         and info.key == self._open.key else info.key in self.tool_activity)
        folder = info.cwd

        def work():
            try:
                items = messages
                if items is None:
                    history = self.sessions.read(info)
                    items = [m for m in history.messages
                             if show_activity or not m.is_activity] if history else []
                if not items:
                    raise OSError("the chat has no messages" if info.provider in LISTED_PROVIDERS
                                  else "the transcript has no messages")
                text = export.render(fmt, title, items, folder=folder)
                with open(path, "w", encoding="utf-8", newline="\n") as handle:
                    handle.write(text)
                wx.CallAfter(self._export_done, title, path,
                             sum(1 for m in items if m.kind != TOPIC), None)
            except Exception as exc:  # noqa: BLE001 - said, not raised
                wx.CallAfter(self._export_done, title, path, 0, exc)

        muse_workers.pool_for(self, info).submit(work)

    def on_export_chats(self):
        """File, Export Chats (#461): choose any of the chats in the session
        list, then a format and a folder, and each becomes its own file, as
        Export Session makes it. It runs in the background with its progress
        in the status bar; choosing it again offers to stop it."""
        job = self._export_many_job
        if job is not None:
            if job.get("listing"):
                self._feedback("Still finding the chats to export.")
                return
            answer = ask_yes_no("Chats are being exported. Stop?", "Export Chats", self)
            # It may have finished while the question was open.
            if answer and self._export_many_job is job:
                job["cancel"] = True
                self._feedback("Stopping the export.")
            return
        by_key = {info.key: info for info in self._snapshot.sessions}
        # What the list shows, hidden chats too when the filter lists them (#548).
        candidates = [by_key[key] for key in self._list_keys if key in by_key]
        # Whether each has a history can mean searching Claude's project
        # folders, so it's checked off the window's thread (#462 review).
        listing = {"listing": True}
        self._export_many_job = listing

        def find():
            found = []
            for info in candidates:
                try:   # a local check, as Export Session makes
                    if self.sessions.has_history(info):
                        found.append(info)
                except Exception:  # noqa: BLE001 - not exportable, so not listed
                    continue
            wx.CallAfter(self._export_chats_choose, listing, found)

        self._pool.submit(find)

    def _export_chats_choose(self, listing, infos):
        if self._gone() or self._export_many_job is not listing:
            return
        self._export_many_job = None
        infos = sorted(infos, key=lambda info: info.last_activity_ms or 0, reverse=True)
        if not infos:
            wx.MessageBox("There are no chats in the session list to export.", "Export Chats",
                          wx.OK | wx.ICON_INFORMATION, self)
            return
        rows = [export.chat_row(info.title, info.provider_label or provider_label(info.provider),
                                info.cwd, info.last_activity_ms) for info in infos]
        heading = (f"{len(infos)} chat{'s' if len(infos) != 1 else ''} in the session list as "
                   "it's filtered now, newest first. Choose the ones to export and the format; the "
                   "folder comes next. Each chat becomes its own file, and no file is ever "
                   "replaced.")
        dialog = ExportChatsDialog(self, heading, rows, say=lambda text: self._say(text, interrupt=True),
                                   fmt=self._export_many_format)
        try:
            if dialog.ShowModal() != wx.ID_OK:
                return
            chosen = [infos[i] for i in dialog.chosen_indexes()]
            fmt = dialog.chosen_format()
        finally:
            dialog.Destroy()
        documents = os.path.join(os.path.expanduser("~"), "Documents")
        start = self._export_many_folder if os.path.isdir(self._export_many_folder) else (
            documents if os.path.isdir(documents) else "")
        folders = wx.DirDialog(self, f"Export {len(chosen)} chat{'s' if len(chosen) != 1 else ''} "
                               "to which folder?", defaultPath=start,
                               style=wx.DD_DEFAULT_STYLE)
        try:
            if folders.ShowModal() != wx.ID_OK:
                return
            folder = folders.GetPath()
        finally:
            folders.Destroy()
        self._export_many_format, self._export_many_folder = fmt, folder
        # Gathered here, on the window's thread: the loaded chat as the list
        # shows it, and each chat's own Show Tool Activity choice.
        chats = []
        for info in chosen:
            loaded = self._open is not None and info.key == self._open.key
            messages = ([m for m in self._visible_messages() if m.kind not in TAIL_KINDS]
                        if loaded and self._chat_loaded else None)
            show_activity = self._show_activity if loaded else info.key in self.tool_activity
            chats.append((info.title, info.cwd, (info, messages, show_activity)))
        job = {"cancel": False}
        self._export_many_job = job
        self._feedback(f"Exporting {len(chats)} chat{'s' if len(chats) != 1 else ''}. "
                       "Progress is in the status bar.")

        def read(source):
            info, messages, show_activity = source
            if messages:
                return messages
            history = self.sessions.read(info)
            return [m for m in history.messages if show_activity or not m.is_activity] if history else []

        def progress(done, total):
            wx.CallAfter(self._export_many_status, f"Exporting chats: {done} of {total}.")

        def work():
            try:
                result = export.export_many(chats, folder, fmt, read,
                                            cancelled=lambda: job["cancel"], progress=progress)
                wx.CallAfter(self._export_many_done, result, folder, None)
            except Exception as error:  # noqa: BLE001 - said, not raised
                wx.CallAfter(self._export_many_done, None, folder, error)

        self._pool.submit(work)

    def _export_many_status(self, text: str):
        if not self._gone() and self._export_many_job is not None:
            self._status(text)

    def _export_many_done(self, result, folder: str, error):
        self._export_many_job = None
        if self._gone():
            return
        if error is not None:
            self._status("The export didn't finish.")
            wx.MessageBox(f"Couldn't export the chats: {error}", "Export Chats",
                          wx.OK | wx.ICON_ERROR, self)
            return
        summary = export.many_summary(result, folder)
        # A message box, as the backup commands end (#458); the status bar
        # keeps its first line to read back.
        self._status(summary.splitlines()[0])
        wx.MessageBox(summary, "Export Chats",
                      wx.OK | (wx.ICON_WARNING if result.failed else wx.ICON_INFORMATION), self)

    def _export_done(self, title: str, path: str, count: int, error):
        if self._gone():
            return
        if error is not None:
            wx.MessageBox(f"Couldn't export {title} to {path}: {error}", APP_NAME,
                          wx.OK | wx.ICON_ERROR, self)
            return
        # Said, not a dialog: where it went is in the status bar to read back.
        self._feedback(f"Exported {title}, {count} message{'s' if count != 1 else ''}, to "
                       f"{os.path.basename(path)} in {os.path.dirname(path)}.")

    def on_open_in_claude(self, _event=None, info: Optional[SessionInfo] = None):
        """Open the selected chat in the desktop app, or ``info`` (the open
        chat, for its button's Alt+I from wherever the focus is, #795)."""
        info = info if info is not None else self._selected_session()
        if info is None:
            self._feedback("No session selected.")
            return
        if info.provider == IMPORTED:
            self._feedback(f"{info.title} was restored from a backup: it's read-only.")
            return
        if info.provider != "claude":
            self._feedback(f"Open in Claude isn't available for {provider_label(info.provider)} chats.")
            return
        if not info.can_open_in_claude:
            if info.is_terminal:
                text = ("This session was started in a terminal, so the Claude desktop app "
                        "doesn't list it and it can't be opened there. Reply to it in the "
                        "terminal, or use Continue Here to carry it on in The Chat Place.")
            else:
                text = ("This session was started by The Chat Place, so the Claude desktop "
                        "app doesn't list it and it can't be opened there. Read and reply "
                        "to it here.")
            wx.MessageBox(text, APP_NAME, wx.OK | wx.ICON_INFORMATION, self)
            return
        try:
            platform_paths.open_url(claude_link(info))
            self._feedback(f"Opened {info.title} in Claude.")
        except OSError as exc:
            wx.MessageBox(f"Couldn't open the Claude desktop app: {exc}", APP_NAME,
                          wx.OK | wx.ICON_ERROR, self)

    # ------------------------------------------------------------- sending

    def _update_send_state(self):
        if self._closing:
            return  # the sessions are closed (#545)
        info = self._open
        item = getattr(self, "stop_background_item", None)
        if item is not None:
            item.Enable(self._can_stop_background(info))  # (#467) (#468)
        if info is not None and info.provider == AGENTS:
            self.send_btn.Enable(True)
            self.stop_btn.Enable(True)
            label = " ".join(self._agent_send_state(info).split())
            if self.turn_status.GetLabelText() != label:
                self.turn_status.SetLabelText(label)
            self._update_status_session()
            return
        if info is not None and info.provider in RUNTIME_PROVIDERS and self._can_edit(info):
            self.send_btn.Enable(True)
            self.stop_btn.Enable(True)
            if info.provider == "muse":
                label = self._muse_state_text(info)
                if self.turn_status.GetLabelText() != label:
                    self.turn_status.SetLabelText(label)
                self._update_status_session()
                return
            state = self._codex_states.get(info.key)
            name = provider_name(info.provider)
            label = (f"Getting {name} ready." if self._still_preparing(info) else
                     state.problem if state is not None and state.problem else
                     f"{name} is waiting for you. {key_name(your_key('Ctrl+Shift+A'))} answers." if state is not None and state.requests else
                     f"{name} is working." if state is not None and state.state == WORKING else "Ready.")
            if state is not None and state.queued:
                label += " " + self._queued_words(len(state.queued))
            if state is not None and getattr(state, "steering", ()):
                label += " " + self._steering_words(len(state.steering)).strip()
            # Only when it changes, as for Claude: this runs on every tick,
            # and each new label is a name change JAWS shows again in braille
            # over the message you're on ("Messages in …" and part of it).
            if self.turn_status.GetLabelText() != label:
                self.turn_status.SetLabelText(label)
            self._update_status_session()
            return
        running = info is not None and info.cli_session_id in self._runners
        # Always enabled: a disabled button drops out of the Tab order, and
        # Send and Stop must stay where Kelly's fingers expect them.
        own = bool(info and info.is_own and info.provider == "claude"
                   and self.sessions.capabilities(info).send)
        self.send_btn.Enable(own)
        self.stop_btn.Enable(own)
        if info is not None and info.source == "kept" and (
                self.own_reply.IsShown() or self.desktop_note.GetValue() != _KEPT_NOTE):
            focused_reply = self._focus_in(self.own_reply)
            self.own_reply.Hide()
            self.desktop_reply.Show()
            self.desktop_note.SetValue(_KEPT_NOTE)
            self.continue_btn.Hide()
            self.reply_claude_btn.Hide()
            self.session_view.Layout()
            self._update_heading()
            if focused_reply:
                self.desktop_note.SetFocus()
        if own and not self.own_reply.IsShown():
            # Read-only until now: a new topic in it, or one Claude Code still has (#780).
            left = self._is_within(wx.Window.FindFocus(), self.desktop_reply)
            self.own_reply.Show()
            if left:
                self.reply_text.SetFocus()
            self.desktop_reply.Hide()
            self.session_view.Layout()
        if own:
            waiting = self._pending.get(info.cli_session_id)
            runner = self._runners.get(info.cli_session_id)
            if running and waiting:
                label = answer_words("Waiting for you: " + waiting[0].summary())
            elif running and getattr(runner, "waiting_on_background", False):
                # Answered; kept open only so the work can finish (#161).
                label = (f"Claude answered. {announce.background_text(runner.background_tasks)} "
                         "What you send goes to Claude now.")
            elif running and getattr(runner, "waiting_for_waits", False):
                # Answered; kept open for Claude's checks for later (#749).
                label = (f"Claude answered. {self._waits_words(runner)} "
                         "What you send goes to Claude now.")
            elif running:
                elapsed = describe_elapsed(self._runners[info.cli_session_id].elapsed())
                label = f"Claude is working ({elapsed})."
                waiting_count = len(self._queued.get(info.cli_session_id, []))
                if waiting_count:
                    # What's queued first: it's yours, and the news (#59).
                    label = f"{self._queued_words(waiting_count)} {label}"
                steering = self._steering_words(len(getattr(runner, "steering", ())))
                if steering:
                    label = steering + label  # yours too (#238)
            else:
                label = "Ready."
            # One line: a question's own line breaks would hide the rest of
            # it on this single-line status (#179).
            label = " ".join(label.split())
            if self.turn_status.GetLabelText() != label:
                self.turn_status.SetLabelText(label)  # an & is shown, not an access key
        self._update_status_session()

    def _transcript_of(self, info: Optional[SessionInfo]):
        """The open chat's transcript, if ``info`` is that chat; else None."""
        if (info is None or self._reader is None or self._open is None
                or info.key != self._open.key):
            return None
        return self._reader.transcript

    def _context(self, info: Optional[SessionInfo], transcript=None):
        """(tokens, window) for a session, from its transcript as read:
        ``transcript``, or the open chat's."""
        if transcript is None:
            transcript = self._transcript_of(info)
        if transcript is None or info.provider != "claude":
            return 0, 0
        tokens = self._compaction_tokens.get(info.cli_session_id, transcript.context_tokens)
        window = usage.context_window(transcript.model, tokens,
                                      self._reported_window(info, transcript.model))
        return tokens, window

    def _cache_line(self, info: Optional[SessionInfo], transcript=None,
                    whose: str = "this chat") -> List[str]:
        """Usage's line on a Claude chat's cache, from its transcript as read:
        ``transcript``, or the open chat's. ``whose``: a topic's, in a chat
        with several."""
        read = transcript if transcript is not None else self._transcript_of(info)
        if read is None or info.provider != "claude":
            return []
        return usage.cache_line(read.cache_read, read.cache_written, read.uncached_input, whose)

    def _reported_window(self, info: SessionInfo, model: str) -> int:
        """The context window Claude Code reported for this session (one of
        ours) or, failing that, for its model; 0 if neither."""
        if info.provider != "claude":
            return 0
        return (self._windows.get(info.cli_session_id, 0) if info.is_own else 0) or \
            self._model_windows.get(model, 0)

    def on_usage(self):
        """Tools, Usage and Context (Ctrl+Shift+U): how full the loaded
        session's context is, and how much of the plan's limits are used, as
        a list to arrow through (#130). It used to be only spoken, which
        left someone who can't follow the system voice (#98) nothing to
        read. The dialog's title and the focused line are what a screen
        reader says, so nothing is spoken on top. In Express, it's for the
        chat you're on."""
        info = self._command_chat()
        if info is not None and info.provider == AGENTS:
            self.on_agent_usage(info)  # both members (#248)
            return
        if not self._require_capability("usage", info):
            return
        if info is not None and info.provider in RUNTIME_PROVIDERS:
            name = provider_name(info.provider)
            if getattr(self, '_codex_usage_busy', False):
                self._feedback(f'Still reading {name} usage.')
                return
            self._codex_usage_busy = True
            # It can take a few seconds: Copilot's starts Copilot CLI.
            reading = f'Reading {name} usage.'
            self._status(reading)
            def done(lines, error):
                self._codex_usage_busy = False
                if self._status_latest == announce.status_text(reading):
                    self._status('')
                if not self._usage_still_for(info):
                    return
                if error:
                    self._feedback(f'Could not read {name} usage. Check {name} sign-in and try again.')
                else:
                    self._modal(UsageDialog(self, usage.for_chat(info.title, lines),
                                            self._copy_usage))
            self._codex_work(lambda: self.sessions.usage_lines(info), done,
                             **muse_workers.workers(self, info))
            return
        if info is None or self._open is not None:
            self._show_usage(info)
            return
        # The chat you're on, not open: its own transcript, read off the
        # window's thread.
        if self._row_usage_busy:
            return
        self._row_usage_busy = True

        def read(transcript, error):
            self._row_usage_busy = False
            if not self._usage_still_for(info):
                return
            if error:
                self._feedback(f"Couldn't read {info.title}, so its context isn't known.")
                return
            self._show_usage(info, transcript)
        self._codex_work(lambda: self.sessions.read(info), read, **muse_workers.workers(self, info))

    def _usage_still_for(self, info: SessionInfo) -> bool:
        """Whether usage just read for ``info`` is still wanted: you haven't
        gone to another chat, or opened a dialog, meanwhile."""
        now = self._command_chat()
        return now is not None and now.key == info.key and self._open_modal() is None

    def _show_usage(self, info: Optional[SessionInfo], transcript=None):
        """Usage and Context for ``info``, from ``transcript`` if it isn't the
        open chat."""
        context = None
        found = self._usage_topic(info, transcript) if info is not None else None
        if info is not None and found is None:
            context = (info.title, *self._context(info, transcript))
        # The weekly Fable limit stays listed after other models' turns (#722).
        limits = usage.with_fable_window(self._limits, self._fable_limits)
        lines = usage.usage_lines(context, limits)
        # What fills it, after the context line (#468), then how much of the
        # chat's input came from the cache (#978).
        lines[1:1] = self._context_breakdown(info) + self._cache_line(info, transcript)
        if found is not None:  # which topic it's about, and that topic's own (#780)
            lines = self._topic_usage_lines(info, found) + usage.limit_lines(limits)
        if self._is_api_chat(info):
            # Right after the context, before the plan's limits (#658);
            # then the whole API credits section, which is this chat's.
            lines.insert(1 if found is None else 2, usage.PLAN_LIMITS_NOT_FOR_API)
            lines += self._api_usage_lines(info)
        else:
            # On the subscription, the plan's limits stay last, where End
            # finds them: API credits get one line before them.
            summary = self._api_usage_lines(info, summary=True)
            plan = len(usage.limit_lines(limits))
            lines[len(lines) - plan:len(lines) - plan] = summary
        self._modal(UsageDialog(self, lines, self._copy_usage))

    def _api_usage_lines(self, info: Optional[SessionInfo], summary: bool = False) -> List[str]:
        """Usage's API credits section (#658): shown once a key has been
        added, anything spent, or ``info`` is an API chat. ``summary``: one
        line, for a chat on the subscription."""
        from ..spend_ledger import default_ledger
        try:
            totals = default_ledger().totals()
        except Exception:  # noqa: BLE001 - Usage without it, not an error
            return []
        if not (self._is_api_chat(info) or self._has_api_key() or totals.spent or totals.today
                or totals.last_7_days or totals.held or totals.problem):
            return []
        if summary:
            return [usage.api_credit_summary(totals)]
        # What a chat with topics has spent is every topic's, deleted ones too.
        names = {own.cli_session_id: own.title + (", all its topics" if own.topic_key else "")
                 for own in self.store.all() if own.provider == "claude"}
        return usage.api_credit_lines(totals, names)

    def _copy_usage(self, text: str, one_line: bool):
        if self._copy_text(text):
            self._feedback("Copied the line." if one_line else "Copied usage and context.")
        else:
            self._feedback("Couldn't open the clipboard.")

    def on_changes(self):
        """Tools, Changed Files (Ctrl+Shift+D): the files the AI changed, on
        the Lists dialog's Changed Files tab (#279): in the selected
        message's turn (your latest, if none is selected) if it changed any,
        else in the whole chat. From the transcript, so desktop sessions
        work too."""
        if self._express_open:
            self.express_lists(lists.FILES)
            return
        info = self._open
        if not self._require_capability("changes", info):
            return
        selected = self._selected_message()
        turn = selected.turn if selected is not None and selected.kind not in TAIL_KINDS else self._chat_turns
        scope = (lists.SCOPE_MESSAGE if any(e.turn == turn for e in
                                            self._chat_edits + self._subagent_edits())
                 else lists.SCOPE_CHAT)
        self.on_lists(lists.FILES, scope)

    @staticmethod
    def _describe_changed_file(changed, cwd: str) -> str:
        """"main_frame.py, 40 lines added, 12 removed, in thechatplace\\ui"."""
        name = os.path.basename(changed.path)
        folder = os.path.dirname(changed.path)
        try:
            inside = os.path.relpath(folder, cwd) if cwd else folder
            if not inside.startswith(".."):
                folder = inside  # outside the session's folder: all of it
        except ValueError:
            pass  # another drive: the full folder
        where = "" if folder in ("", ".") else f", in {folder}"
        by = f", by {changed.by}" if getattr(changed, "by", "") else ""  # a subagent (#468)
        return f"{name}, {changed.counts()}{by}{where}"

    def _say_changes(self, generation: int):
        """After a turn ends: the changes not yet said, at the full
        announcement level, after the reply rather than over it; on the
        status bar otherwise. Nothing if another session has been loaded."""
        if generation != self._open_generation or self._open is None:
            return
        self._changes_due = False
        fresh = self._chat_edits[self._edits_said:]
        self._edits_said = len(self._chat_edits)
        summary = summary_text(fresh)
        if not summary:
            return
        text = f"{self._open.title}: {summary} {key_name(your_key('Ctrl+Shift+D'))} shows the changes."
        if self.speech.announce == ANNOUNCE_FULL:
            self._feedback(text)  # queued behind the reply, not cutting it off
        else:
            self._status(text)

    def _notify(self, key: str, title: str, text: str, needs_you: bool = False):
        """A notification (#20), only while you're in another window:
        here, the announcement already said it."""
        level = self.speech.notifications
        if level == NOTIFY_OFF or (level != NOTIFY_ALL and not needs_you):
            return
        if self._app_is_active():
            return
        self._notifier.show(title, text, key,
                            silent=self.speech.sound_silent_notifications)

    @staticmethod
    def _app_is_active() -> bool:
        """Whether you're in The Chat Place: the main window or any of its
        dialogs (the frame alone says no while a dialog has the focus). A Mac
        is asked itself: wx.GetActiveWindow is always None there, so every
        finished turn sent a notification while you were in the app (#143)."""
        in_front = mac_a11y.app_is_in_front()
        return wx.GetActiveWindow() is not None if in_front is None else in_front

    def _announce_through_window(self, text: str, interrupt: bool) -> bool:
        """Linux: hand an announcement to Orca as a notification from The
        Chat Place's active window, if it has one; Orca ignores those from
        windows in the background (orca.py). Called on the speech thread: the
        check and the notification happen on the UI thread, which it waits
        for, a second at most. True if it was sent."""
        lock, done, answer = threading.Lock(), threading.Event(), {}

        def on_ui():
            with lock:
                if answer.get("too late"):
                    return  # the speech thread has moved on to another voice
                try:
                    active = _active_top_level()
                    answer["sent"] = bool(
                        active is not None and not self._gone()
                        and gtk_a11y.announce(active, text, interrupt))
                except RuntimeError:  # the window was destroyed meanwhile
                    answer["sent"] = False
            done.set()

        wx.CallAfter(on_ui)
        if not done.wait(1.0):
            with lock:
                if "sent" not in answer:
                    answer["too late"] = True
                    return False
        return answer.get("sent", False)

    @staticmethod
    def _open_modal() -> Optional[wx.Dialog]:
        """The modal wx dialog in front now (Code Blocks, Settings, a
        question from Claude…), or None. With one dialog over another, the
        inner one: the outer is still modal but disabled under it. Native
        message and file dialogs aren't wx windows and never show here."""
        modals = [w for w in wx.GetTopLevelWindows()
                  if isinstance(w, wx.Dialog) and w.IsModal()]
        return next((w for w in reversed(modals) if w.IsEnabled()), None)

    def _on_activate(self, event: wx.ActivateEvent):
        """Coming back to The Chat Place with a dialog open (#103): if
        Windows activated the main window, which is disabled behind the
        dialog, every key went nowhere and the app seemed hung. The dialog
        is brought forward instead, with focus where you left it.

        Back from a dialog or another window with the focus in the status bar
        (#795), the focus goes straight back to its part. wx gives it back
        only to what's in the window's panels, so it went to the panel's last
        control first, and JAWS read the session list's row before the status
        bar (after Escape in Alt+I's file picker, say). As wx does, only when
        the focus isn't in the window already: something that brought it
        forward to put the focus somewhere (a notification's chat) keeps it.
        Kept, not used, while the window is disabled behind a dialog (#103's
        case), for when the dialog closes; disabled as Windows has it, since
        its own dialogs (the file picker) disable the window without wx
        knowing. Windows only: elsewhere wx's own handling is left as it
        was. (Not chosen: giving nothing the focus here as the file picker
        closes, for on_attach_files to place it after. JAWS then read the
        messages and the session list twice after Escape, and still read
        the status bar before the reply box after a file was picked.)"""
        windows = wx.Platform == "__WXMSW__"
        if not event.GetActive():
            event.Skip()
            self._forget_no_reply_box_key()  # a key let go of elsewhere
            self._chat_arrival.cancel()  # you left before the chat was read
            focus = wx.Window.FindFocus()
            if focus is not None and focus.GetTopLevelParent() is self:
                self._last_focus = focus
            if windows and self.status_parts.contains(focus):
                self._status_focus = focus
            elif focus is not None and self._enabled():
                # Kept while disabled: bringing a dialog forward (#103)
                # deactivates the window with the focus wx gave the panel.
                self._status_focus = None
            return
        part = self._status_focus
        if part is not None and not (part and part.IsShown()
                                     and self.status_parts.contains(part)):
            part = self._status_focus = None  # gone or hidden since
        if self._enabled() and (self._back_to_reply() or self._back_to_messages()):
            if not windows:  # wx's own would put it back where it was (as below)
                event.Skip()
        elif part is not None and self._enabled():
            self._status_focus = None
            focus = wx.Window.FindFocus()
            if focus is None or focus.GetTopLevelParent() is not self:
                part.SetFocus()  # in place of wx's own, which would go to the panel first
            else:
                event.Skip()
        else:
            event.Skip()
        if event.GetActive():
            # A timer, not CallAfter: a native message box runs Windows' own
            # loop, which never runs wx's pending calls but does deliver timers.
            self._later(1, self._raise_open_modal)

    def _enabled(self) -> bool:
        """Enabled for wx and for Windows: Windows' own dialogs (the file
        picker) disable the window without wx knowing (#933's review)."""
        return self.IsEnabled() and platform_paths.window_enabled(self.GetHandle())

    def _raise_open_modal(self):
        # Only when the main window itself is active and disabled, which is
        # only ever the case behind a dialog: if the dialog came forward
        # properly, or you've switched away again, there is nothing to do.
        if not self or self._enabled() or _active_top_level() is not self:
            return
        # Windows knows the innermost dialog, native ones included.
        if platform_paths.bring_last_popup_forward(self.GetHandle()):
            return
        modal = self._open_modal()
        if modal is not None:
            modal.Raise()  # activating it gives focus back to its last control

    def _go_to_session(self, key: Optional[str]):
        """A notification was chosen: The Chat Place comes forward with that
        session loaded. With one of its dialogs open, the dialog comes
        forward instead, and the session is left as it is."""
        if self._gone():
            return
        modal = self._come_forward()
        if modal is not None or key is None:
            return
        info = self._current_info(key)
        if info is None:
            # A member of an agent conversation isn't in the list on its own:
            # its conversation is (#248).
            provider, _sep, native = key.partition(":")
            conversation = self.agents.containing("claude" if provider == "own" else provider, native)
            if conversation is not None:
                key = conversation.key
                info = self._current_info(key)
        if info is None:
            return
        if self._open is not None and self._open.key == key:
            self._go_to_open_chat()
        else:
            self.open_session(info)

    def _come_forward(self) -> Optional[wx.Dialog]:
        """Bring The Chat Place to the front: its dialog, if one is open
        (returned), otherwise the window."""
        if self.IsIconized():
            self.Iconize(False)
        self.Show()
        modal = self._open_modal()
        (modal or self).Raise()
        mac_a11y.activate_app()  # Raise alone leaves a Mac's menu bar with the last app
        if not self._app_is_active():
            self.RequestUserAttention()  # Windows wouldn't let it come forward
        return modal

    # ------------------------------------------------------- links (#144)

    def on_copy_session_link(self, _event=None):
        """Session, Copy Session Link (Ctrl+Shift+L, #144): the links that
        apply to the selected session, best first, each as a Markdown link
        and then bare. Enter on the first copies a Markdown link that opens
        it in The Chat Place."""
        info = self._selected_session()
        if not self._require_capability("share_link", info):
            return
        if info is None:
            self._feedback("No session selected.")
            return
        own = self.store.get(info.cli_session_id, provider=info.provider) if info.is_own else None
        # Before its first turn starts, Claude may still give it another id.
        started = not info.is_own or (own is not None and own.started)
        choices = links.copy_choices(
            info, claude_link(info) if info.can_open_in_claude else "",
            own.remote_url if own is not None else "", chat_place=started)
        if not choices:
            self._feedback(f"{info.title} has no link yet. Once Claude has started it, "
                           "it has one.")
            return
        index = self._choose("Copy Session Link", f"Copy a link to {info.title}:",
                             [choice.label for choice in choices], selection=0)
        if index is None:
            return
        if self._copy_text(choices[index].text):
            self._feedback(choices[index].spoken)

    def open_link(self, url: str):
        """Follow a thechatplace:// link (#144): from the command line, the
        system, another copy, or a message. The window comes forward and
        the session is selected and loaded, focus on its messages, as if
        you had chosen it. A link never sends or changes anything. Until the
        session list has been read, or while a dialog is open, it waits."""
        if not self or self._closing:
            return
        self._pending_link = url
        self._link_wait_said = False
        self._link_came_forward = False
        if not self._first_snapshot:
            self._open_pending_link()

    def _check_link_inbox(self):
        if not self or self._closing:
            return
        for url in platform_paths.take_dropped_links():
            self.open_link(url)
        if self._pending_link is not None and not self._first_snapshot:
            self._open_pending_link()  # waiting for a dialog to close

    def _open_pending_link(self):
        url = self._pending_link
        if url is None or not self or self._closing:
            return
        if not self._link_came_forward:
            # Once per link: the timer's retries mustn't pull The Chat Place
            # in front of the app you've gone to every second.
            self._link_came_forward = True
            self._come_forward()
        # Behind one of its dialogs, or a native message or file dialog
        # (which disables the window but isn't a wx window): wait.
        if self._open_modal() is not None or not self.IsEnabled():
            if not self._link_wait_said:
                self._link_wait_said = True
                self._feedback("The link opens when you close this dialog.")
            return
        self._pending_link = None
        session_id = links.parse_link(url)
        if session_id is None:
            self._feedback(links.NOT_OURS)
            return
        info = links.find_session(self._snapshot.sessions, session_id)
        if info is None:
            self._feedback(links.NO_SESSION)
            return
        self._show_in_list(info)
        if self._open is not None and self._open.key == info.key:
            if self._go_to_open_chat():
                self._feedback(f"Back in {info.title}.")
        else:
            self.open_session(info)

    def _show_in_list(self, info: SessionInfo):
        """Make sure ``info`` is in the session list and selected: if Ctrl+F's
        text leaves it out, that's cleared; if the filter does, it's widened
        only as much as showing it needs (#548); and either is said."""
        if info.key not in self._list_keys:
            searching = bool(self._session_search)
            self._session_search = ""
            self._mark_rows([info])
            flt = self._current_filter()
            added = []
            if not sf.matches(info, flt):
                flt, added = sf.widen_to_show(flt, info, self._filter_context())
            shown = self._apply_filter(flt)
            if added:
                # What changed, then the filter now, said once: the list's
                # description changes quietly (#548).
                self._feedback(self._filter_said(
                    f"Including {sf.and_list(added, 'and')}, to show {info.title}. "
                    + sf.said(flt, self._filter_context(), len(shown))))
            elif searching:
                self._feedback(f"Showing every session the filter shows, to show {info.title}.")
        self._select_session_row(info.key)

    def _sound_claude_turn_end(self, session_id, event, denials, runner, prompt, command_result,
                               quiet=False, stopped=False):
        """Mirrors what the turn's end says, and ``_notify_turn_end``'s reasons (#250).
        ``stopped``: the turn's end is the Stop you asked for (#915); a reply
        or a failure that came as Stop was pressed sounds as what it is."""
        key = self._own_key(session_id)
        if stopped:
            self._sound(sound_events.STOPPED, key)
        elif event.kind == "failed" or event.is_error:
            self._sound(sound_events.FAILED, key)
        elif denials:
            self._sound(sound_events.NEEDS_YOU, key)
        elif (event.data or {}).get("after_background"):
            pass  # no new answer, and the one before it had its sound (#161)
        elif (command_result and isinstance(prompt, str)
              and prompt.lstrip().split(None, 1)[:1] == ["/compact"]
              and event.text.casefold().startswith("compacted")):
            # Has its own sound, from _announce_compaction, which an agent conversation's quiet
            # member doesn't reach.
            if quiet and not self._compaction_notices.get(session_id, {}).get("notified", False):
                self._sound(sound_events.COMPACTED, key)
        elif not (quiet and self._agent_owe_reply_sound("claude", session_id)):
            self._sound_turn_end(key)

    def _notify_turn_end(self, session_id, title, event, denials, detail, stopped=False,
                         lost=""):
        """``lost``: which of Claude's timers and watches won't run (#749),
        said last in the notice, after only the first sentence of what comes
        before it: a notice is cut short, and the line mustn't be what's cut."""
        key = self._own_key(session_id)
        if stopped:
            return  # you stopped it yourself: nothing to tell you

        def body(text: str) -> str:
            if not lost:
                return text
            # Room for the line: a notice holds about 250 characters (notify.py).
            room = 250 - len(lost) - 2
            return announce.then(announce.first_sentence(text, room), lost) if room >= 40 \
                else lost
        if event.kind == "failed" or event.is_error:
            self._notify(key, f"{title}: the turn failed", body(self._turn_problem(session_id, event.text)),
                         needs_you=True)
        elif denials:
            self._notify(key, f"{title} needs you", body(f"{detail}: " + "; ".join(denials)),
                         needs_you=True)
        elif not (event.data or {}).get("after_background"):
            # After background work that brought no new answer, the answer
            # before it was already notified (#161). A check Claude set for
            # later is headed as one (#749).
            woke = (event.data or {}).get("woke")
            heading = (f"{title} {announce.REPLIED_REMOTE}" if woke == REMOTE_WAKE
                       else f"{title}, {announce.SCHEDULED_CHECK}" if woke
                       else f"{title} finished")
            self._notify(key, heading, body(event.text or "Claude finished its turn."))
        elif lost:
            self._notify(key, f"{title} finished", lost)

    def _keep_lost_waits(self, session_id: str, event, field: str = "waits",
                         start: Optional[str] = None) -> str:
        """The line saying which of Claude's timers and watches won't run
        now its process has ended (#749), kept after the reply it follows
        so it's still there when the chat is read later; "" for none. The
        times are worked out now, in local time. ``field``: the event's list
        of them ("far": those too far away to keep the chat open for, said
        with the reply, Part 2); ``start``: how the line begins, by default
        as the turn ended (with its reply, or after the chat was kept open
        for them a while)."""
        data = getattr(event, "data", None) or {}
        waits = scheduled_waits.from_dicts(data.get(field))
        if start is None:
            start = (scheduled_waits.USAGE_START
                     if data.get("waits_stop") == scheduled_waits.STOP_USAGE
                     else scheduled_waits.ENDED_START if data.get("held")
                     else scheduled_waits.LOST_START)
        now = scheduled_waits.local_now()
        lost = scheduled_waits.lost_sentence(waits, now, start=start)
        key = reply_costs.claude_reply_key(data)
        if lost and key:
            try:
                # Dated, as it's read on some later day.
                self.store.add_reply_note(session_id, key, scheduled_waits.lost_sentence(
                    waits, now, dated=True, start=start))
            except (OSError, ValueError):
                pass  # still said; only the line after the reply is lost
        return lost

    @staticmethod
    def _kept_open(runner) -> bool:
        """Claude has answered and the turn is kept open, idle: for background
        work (#161) or for Claude's waits (#749). A message goes in at once."""
        return bool(getattr(runner, "waiting_on_background", False)
                    or getattr(runner, "waiting_for_waits", False))

    def _running_refusal(self, session_id: str, default: str) -> str:
        """Why Hide, Delete or Put Files Back can't go ahead while a chat has
        a turn: ``default``, or for one waiting for Claude's checks for later
        (#749), that, and that Stop ends it."""
        runner = self._runners.get(session_id)
        if self._online_only(runner):
            return "That chat is online for Remote Control. Stop takes it offline."
        if getattr(runner, "waiting_for_waits", False):
            return "That chat is waiting for a check Claude set. Stop ends it."
        return default

    @staticmethod
    def _held_waits(runner) -> list:
        """The waits keeping a Claude turn open (#749), or none."""
        held = getattr(runner, "held_waits", None)
        try:
            return list(held()) if callable(held) else []
        except Exception:  # noqa: BLE001 - a status line must not fail
            return []

    def _kept_open_detail(self, runner) -> str:
        """The row's detail for a turn kept open (#161, #749)."""
        if getattr(runner, "waiting_for_waits", False):
            detail = scheduled_waits.row_detail(self._held_waits(runner),
                                                scheduled_waits.local_now())
            return f"answered, {detail}" if detail else "answered"
        return "answered, background work running"

    @staticmethod
    def _online_until(runner):
        """When a chat kept open for Remote Control goes offline (#118), or
        None."""
        until = getattr(runner, "online_until_now", None)
        try:
            return until() if callable(until) else None
        except Exception:  # noqa: BLE001 - a status line must not fail
            return None

    def _online_detail(self, runner) -> str:
        """The row's detail for a chat kept open only to stay online for
        Remote Control (#118): "Remote Control, online until 9:30 PM"."""
        return scheduled_waits.online_detail(self._online_until(runner),
                                             scheduled_waits.local_now())

    def _waits_words(self, runner) -> str:
        """What a turn kept open for Claude's waits waits for (#749):
        "Scheduled check at 2:00 PM." for Turn Status and Properties. Then,
        when it's online for Remote Control too, until when (#118)."""
        now = scheduled_waits.local_now()
        return announce.then(scheduled_waits.waiting_words(self._held_waits(runner), now),
                             scheduled_waits.online_words(self._online_until(runner), now))

    def _own_key(self, session_id: str) -> str:
        """The list's key for the Claude chat whose current session this is."""
        own = self.store.get(session_id)
        return own.list_key if own is not None else f"own:{session_id}"

    def _remote_control_on(self, own) -> bool:
        """This session's Remote Control: its own choice, or the default.
        Never for a chat on API credits (#658): it's a claude.ai feature, so
        it fails closed there, whatever the chat or Settings chose."""
        if getattr(own, "provider", "claude") == "claude" and getattr(own, "billing", "") == "api":
            return False
        if own.remote_control in ("on", "off"):
            return own.remote_control == "on"
        return self.speech.remote_control

    def _remote_shown(self, own) -> bool:
        """Whether an own session's row says Remote Control (#96): its turns
        use it, and you chose it for this session or it has connected. With
        only the Settings default on, every row saying so would be noise."""
        return self._remote_control_on(own) and (own.remote_control == "on"
                                                 or bool(own.bridge_session_id))

    def on_remote_control(self):
        """Session, Remote Control (#72): on, off, or as Settings says, for
        the selected session from its next turn. While a turn runs, the
        session can be reached from claude.ai and your other devices."""
        info = self._selected_session()
        if info is not None and info.is_own and self._api_own(info.cli_session_id) is not None:
            # First, so it's the reason given even where Remote Control is
            # otherwise unavailable, as on a Mac's tests (#658).
            wx.MessageBox(REMOTE_NOT_ON_API.format(title=info.title), "Remote Control",
                          wx.OK | wx.ICON_INFORMATION, self)
            return
        if not self._require_capability("remote_control", info):
            return
        if info is None:
            self._feedback("No session selected.")
            return
        if not info.is_own:
            self._desktop_remote_control(info)
            return
        own = self.store.get(info.cli_session_id, provider=info.provider)
        if own is None:
            self._feedback(f"Couldn't find {info.title} in The Chat Place's sessions.")
            return
        default = "on" if self.speech.remote_control else "off"
        values = ["", "on", "off"]
        labels = [f"As in Settings (now {default})", "On for this session",
                  "Off for this session"]
        now = values.index(own.remote_control) if own.remote_control in values else 0
        labels[now] += " (now)"
        if own.remote_url:
            values.append("copy")
            labels.append(f"Copy its claude.ai address ({own.remote_url})")
        in_list = wx.Window.FindFocus() is self.session_list
        done = {}  # the value chosen: what's said once the dialog has closed

        def change(index):
            if index not in done and values[index] not in ("copy", own.remote_control):
                done[index] = self._set_remote_control(info, values[index], in_list)
        index = self._choose("Remote Control",
                             f"Remote Control for {info.title}. When it's on, the "
                             "conversation is copied to claude.ai and kept there:",
                             labels, selection=now, list_name="Remote Control",
                             before_close=change)
        if index is None:
            return
        if values[index] == "copy":
            if self._copy_text(own.remote_url):
                self._feedback(f"Copied {info.title}'s claude.ai address.")
            return
        change(index)
        self._feedback(done.get(index, ""))

    def _set_remote_control(self, info: SessionInfo, value: str, in_list: bool) -> str:
        """``info``'s Remote Control set, and its row written, before the
        dialog that asked closes. What to say of it; "" if it couldn't be
        saved, which is said. ``in_list``: you were in the session list, so
        its rows keep their order."""
        if not self._store_write(self.store.update, info.cli_session_id,
                                 remote_control=value):
            return ""
        own = self.store.get(info.cli_session_id, provider=info.provider)
        on = self._remote_control_on(own)
        # Only online for it (#118): its process ends now, and its row is
        # written once, here, as it will be: without "online until", which
        # the turn's end would otherwise take away in a second rewrite of
        # the row, read again by a screen reader.
        offline = not on and self._take_offline(info.cli_session_id)
        was_online = info.cli_session_id in self._going_offline
        for each in self._snapshot.sessions:
            if each.key == info.key:
                each.remote = self._remote_shown(own)
                if offline and was_online:
                    each.detail = ""
        if self._open is not None and self._open.key == info.key:
            if offline and was_online:
                self._open.detail = ""
            self._update_heading()
        self._refresh_list_in_place(keep_order=in_list)
        if offline:
            # Kept online for it (#118): not reachable from claude.ai any more.
            return f"Remote Control off for {info.title}. It's offline now."
        return (f"Remote Control {'on' if on else 'off'} for {info.title}, "
                "from its next turn.")

    def _desktop_remote_control(self, info: SessionInfo):
        """Remote Control for a desktop app session (#96). The Chat Place
        never changes a desktop session, so it offers the two ways there
        are: turn it on in the desktop app, or continue the session here as
        a copy with Remote Control on from its first turn."""
        choices, actions = [], []
        if info.can_open_in_claude:
            choices.append("Open it in the Claude desktop app, where Remote Control is "
                           "turned on and off" if info.remote else
                           "Open it in the Claude desktop app, to turn on Remote Control there")
            actions.append(self.on_open_in_claude)
        # A Cowork session (#91) can't be continued here, so only the desktop app is offered.
        if not info.cowork and info.cli_session_id and info.transcript_path():
            choices.append("Continue it here as a copy, with Remote Control on")
            actions.append(lambda: self.on_continue_here(remote_control="on"))
        if not choices:
            self._feedback(f"{info.title} is {kind_name(info)} that can't be opened in "
                           "the desktop app or continued here, so it can't use Remote Control.")
            return
        if info.is_terminal:
            prompt = (f"{info.title} was started in a terminal, which The Chat Place doesn't "
                      "change; to reach it from claude.ai as it is, type /remote-control in "
                      "that terminal. Or here:")
        elif info.remote:
            prompt = (f"{info.title} is already on Remote Control in the desktop app, so you "
                      "can reach it from claude.ai now; nothing more is needed. The Chat "
                      "Place doesn't change desktop app sessions. Other ways:")
        else:
            prompt = (f"{info.title} is a Claude desktop app session, which The Chat Place "
                      "doesn't change. How do you want to reach it from claude.ai?")
        # Named "Remote Control": the prompt explains, so it isn't the list's
        # name (#118 acceptance).
        index = self._choose("Remote Control", prompt, choices, list_name="Remote Control")
        if index is not None:
            actions[index]()

    def _on_remote_control(self, session_id: str, title: str, data: dict):
        """A turn's Remote Control answer: remembered, so the next turn joins
        the same Remote Control session; said the first time, or if it failed."""
        if data.get("error"):
            key = ("remote control", session_id, data["error"])
            if key not in self._warned:  # once, not every turn
                self._warned.add(key)
                self._say(f"{title}: couldn't turn on Remote Control: {data['error']}")
            return
        bridge = str(data.get("bridge_session_id") or "")
        url = str(data.get("session_url") or "")
        own = self.store.get(session_id)
        if own is None or not bridge:
            return
        first = own.bridge_session_id != bridge
        self._store_write(self.store.update, session_id, bridge_session_id=bridge,
                          remote_url=url)
        if first:
            self._say(f"{title} is on Remote Control. Session, Remote Control copies its "
                      "claude.ai address." if url else f"{title} is on Remote Control.")

    @staticmethod
    def _queued_words(count: int) -> str:
        return "1 message queued." if count == 1 else f"{count} messages queued."

    @staticmethod
    def _steering_words(count: int) -> str:
        """Steered messages not yet taken in (#238), for turn status."""
        if not count:
            return ""
        return ("1 steered message not taken in yet. " if count == 1
                else f"{count} steered messages not taken in yet. ")

    def _own_for_setting(self, what: str, info: Optional[SessionInfo] = None):
        """The selected session (or ``info``) and its stored record, for a
        Chat Settings item; None (and why, said) for a session whose ``what``
        is set elsewhere."""
        info = info if info is not None else self._selected_session()
        if info is not None and info.provider != "claude" and not self._require_capability("options", info):
            return None
        if info is None:
            self._feedback("No session selected.")
            return None
        if not info.is_own:
            where = "terminal" if info.is_terminal else "desktop app"
            self._feedback(f"{info.title} is {kind_name(info)}: its {what} is set in the "
                           f"{where}.")
            return None
        own = self.store.get(info.cli_session_id, provider=info.provider)
        if own is None:
            self._feedback(f"Couldn't find {info.title} in The Chat Place's sessions.")
            return None
        return info, own

    def _change_setting(self, title: str, prompt: str, choices, now: str, now_label: str = "",
                        list_name: str = ""):
        """The value chosen from ``choices`` ((value, label) pairs), with the
        current one marked "(now)" and selected; None if cancelled or
        unchanged. ``prompt`` is the list's label alone ("Model for X:"):
        when the current value isn't one of the choices, so nothing can be
        marked, ``now_label`` is added to it ("Model for X, now Copilot's
        own:"), as that's the one place left to say it (bld13). ``list_name``:
        the list's own name, for a prompt that explains instead (Codex's)."""
        values = [value for value, _label in choices]
        if now not in values and now_label and prompt.endswith(":"):
            prompt = f"{prompt[:-1]}, now {now_label}:"
        labels = [f"{label} (now)" if value == now else label for value, label in choices]
        index = self._choose(title, prompt, labels,
                             selection=values.index(now) if now in values else None,
                             list_name=list_name)
        if index is None or values[index] == now:
            return None
        return values[index]

    def _from_next_turn(self, own: OwnSession) -> str:
        """When a change to a session's setting starts to count."""
        return "from its next turn" + self._running_turn_note(own)

    def _running_turn_note(self, own: OwnSession) -> str:
        """What a settings change says of the chat's turn still running: a
        chat kept open for Claude's checks for later (#749) keeps its old
        settings for them, and for what you send meanwhile, until Stop."""
        runner = self._runners.get(own.cli_session_id)
        if runner is None:
            return ""
        if self._online_only(runner):
            # Only online for Remote Control (#118).
            return ("; it's online for Remote Control, and until it goes offline, what you or "
                    "claude.ai send keeps the old settings. Stop takes it offline")
        if getattr(runner, "held_for_waits", False) or getattr(runner, "waiting_for_waits",
                                                              False):
            return ("; it's waiting for checks Claude set, and until they end, they and what "
                    "you send keep the old settings. Stop ends them")
        return "; the turn running now carries on as it started"

    def _copilot_models(self):
        """The models a new Copilot chat can start with: a small file read,
        never Copilot started (copilot.model_choices)."""
        try:
            return tuple(self.sessions.model_choices("copilot"))
        except Exception:  # noqa: BLE001 - none to offer, Copilot's own is
            return ()

    def on_change_model(self, info: Optional[SessionInfo] = None):
        """Chat, Chat Settings, Change Model: the model for this session's next turns, and
        the running turn's if Claude Code takes it (#468). A session's model
        goes with every turn, so it can change at any time. ``info``: the
        chat to change, when it isn't the selected one ("Use usage
        credits?" offers it for the chat it's about, #722)."""
        selected = info if info is not None else self._selected_session()
        selected = self._agent_setting_target(selected, "model")
        if selected is None:
            return
        if selected.provider in ('codex', 'codex-api'):
            self._change_codex_settings(selected, 'model')
            return
        if selected.provider == "copilot":
            self._change_copilot_model(selected)
            return
        if selected is not None and selected.provider == "muse":
            self._change_muse_model(selected)
            return
        found = self._own_for_setting("model", selected)
        if found is None:
            return
        info, own = found
        model = self._change_setting("Change Model",
                                     f"Model for {info.title}:",
                                     # Fable too for a chat on API credits
                                     # (#658), and on a plan with Fable (#722).
                                     self._claude_models(own), own.model,
                                     now_label=self._model_said(own.model))
        if model is None:
            return
        # own's id, not info's: Claude may have given the session another id
        # while the list was open (rename_id changes own itself).
        if not self._store_write(self.store.update, own.cli_session_id, model=model):
            return
        self._update_heading()
        runner = self._runners.get(own.cli_session_id)
        if runner is not None and not runner.cancelled:
            # A running turn moved to Fable goes through Fable's checks
            # first, as Send does (#722); if they say no, it's from the next
            # turn, which checks again.
            problem, allow = self._fable_send_problem(self.store.get(own.cli_session_id))
            if problem is not None:
                if problem:
                    wx.MessageBox(problem, APP_NAME, wx.OK | wx.ICON_WARNING, self)
                self._feedback(f"{info.title} now uses {self._model_said(model)}, from its next turn.")
                return
            if allow:
                runner.allow_overage = True
        # A running turn changes model too, if Claude Code takes it (#468).
        self._live_change(info, own, lambda runner, done: runner.set_model(model, done),
                          f"{info.title} now uses {self._model_said(model)}, now and for later turns.",
                          f"{info.title} now uses {self._model_said(model)}, "
                          f"{self._from_next_turn(own)}.",
                          f"{info.title} now uses {self._model_said(model)}, from its next turn.")

    @staticmethod
    def _model_said(model: str) -> str:
        """A chat's model as Change Model says it: a pinned version by its
        name ("Opus 4.8", #843), as New Session lists it."""
        return model_spoken(model) if is_pinned_model(model) else model_label(model)

    def on_change_permission_mode(self, info: Optional[SessionInfo] = None):
        """Chat, Chat Settings, Change Permission Mode (Ctrl+Shift+O, #189): the mode this
        session's next turns start in. Every turn is given its stored mode,
        as approving a plan already relies on. ``info`` is the chat Chat
        Permissions is showing (#329): focus is in that dialog then, so the
        selected session could be another chat."""
        selected = info if info is not None else self._selected_session()
        if selected is not None and selected.provider in ('codex', 'codex-api'):
            self._change_codex_permissions(selected)
            return
        if selected is not None and selected.provider == 'copilot':
            self._change_copilot_mode(selected)
            return
        if (selected is not None and selected.provider == 'muse' and not selected.is_own
                and not self._require_capability("options", selected)):
            return  # Muse Code's own chat: read-only here
        if selected is not None and selected.provider == 'muse':
            self._change_muse_mode(selected)
            return
        found = self._own_for_setting("permission mode", selected)
        if found is None:
            return
        info, own = found
        now = normalize_permission_mode(own.permission_mode)
        mode = self._change_setting(
            "Change Permission Mode",
            f"Permission mode for {info.title}:",
            PERMISSION_MODES, now, now_label=mode_label(now))
        if mode is None:
            return
        if not self._store_write(self.store.update, own.cli_session_id, permission_mode=mode):
            return
        self._forget_mode_before_plan(own.cli_session_id)  # your choice now (#468)
        self._update_heading()
        # A running turn switches too, if Claude Code takes it (#468).
        self._live_change(info, own, self._change_mode_now(own.cli_session_id, mode),
                          f"Permission mode for {info.title}: {mode_label(mode)}, now and for "
                          "later turns.",
                          f"Permission mode for {info.title}: {mode_label(mode)}, "
                          f"{self._from_next_turn(own)}.",
                          f"Permission mode for {info.title}: {mode_label(mode)}, from its "
                          "next turn.")

    def on_chat_permissions(self):
        """Chat, Chat Settings, Chat Permissions (Ctrl+Shift+H, #307, #329): the permission
        mode, and the rules kept with a chat started here, to read and remove:
        Claude's tool rules, Codex's remembered approvals, and the commands
        allowed for a Copilot chat (#426)."""
        info = self._selected_session()
        if info is None:
            self._feedback("No session selected.")
            return
        if info.provider == "muse" and not info.is_own:
            self._feedback(f"{info.title} was started in Muse Code, so it's read-only here. "
                           "Muse Code decides what it may do.")
            return
        if not info.is_own or info.provider not in ("claude", "codex", "codex-api", "copilot", "muse"):
            where = "terminal" if info.is_terminal else "desktop app"
            self._feedback(f"{info.title} is {kind_name(info)}: it's read-only here, so it keeps "
                           f"no permissions in The Chat Place. Its {where} decides what it may do.")
            return
        if info.provider in ("codex", "codex-api", "copilot", "muse"):
            record = self.store.get(info.cli_session_id, provider=info.provider)
            if record is None:
                self._feedback(f"This {provider_name(info.provider)} chat is no longer in The "
                               "Chat Place.")
                return
            if info.provider == "muse":
                host = MusePermissions(self, info, record)
            else:
                host = (CodexPermissions if info.provider in ('codex', 'codex-api') else CopilotPermissions)(
                    self, info, record)
        else:
            if self.store.get(info.cli_session_id) is None:
                self._feedback("This chat is no longer in The Chat Place.")
                return
            host = ClaudePermissions(self, info)
        returning_to = wx.Window.FindFocus()
        self._modal(ChatPermissionsDialog(self, info.title, host))
        if returning_to:
            returning_to.SetFocus()

    def on_connected_tools(self):
        """Tools, Connected Tools (#468): the MCP servers and claude.ai
        connectors Claude can use in the chat's folder, how each is doing,
        with Sign In, Reconnect and Turn Off for This Chat."""
        info = self._selected_session()
        if info is None:
            self._feedback("No session selected.")
            return
        if info.provider == 'codex-api':
            self._feedback('Connected services have no API-credit price in the table, so they cannot be enabled for this OpenAI chat.')
            return
        if info.provider in ('codex', 'codex-api'):
            from .codex_tools_host import CodexConnectedTools
            host = CodexConnectedTools(self, info)
            focus = wx.Window.FindFocus()
            try:
                self._modal(ConnectedToolsDialog(self, info.title, host, feedback=self._feedback))
            finally:
                host.close()
            if focus and wx.Window.FindFocus() is not focus:
                focus.SetFocus()
            return
        if info.provider != "claude":
            self._feedback(f"Connected Tools is for Claude and Codex chats. {info.title} is a "
                           f"{provider_name(info.provider)} chat.")
            return
        if not info.cwd or not os.path.isdir(info.cwd):
            self._feedback(f"{info.title}'s folder isn't there, so Claude Code can't say which "
                           "tools it has.")
            return
        lookup = platform_paths.find_claude()
        if not lookup.path:
            self._feedback(lookup.problem or "Claude Code isn't installed.")
            return
        returning_to = wx.Window.FindFocus()
        host = ClaudeConnectedTools(self, info)
        try:
            self._modal(ConnectedToolsDialog(self, info.title, host, feedback=self._feedback))
        finally:
            host.close()  # the idle Claude Code ends with the dialog
        # Only if Windows hasn't put it back already: setting it again had a
        # screen reader say the message twice (#468).
        if returning_to and wx.Window.FindFocus() is not returning_to:
            returning_to.SetFocus()

    def _say_mcp_problems(self, session_id: str, title: str, servers) -> None:
        """At a turn's start: the connected tools Claude can't use (they need
        sign-in or failed), said once per tool each time The Chat Place runs,
        on the status bar, and spoken at the full level without cutting
        anything off (#468). A tool the chat turned off isn't mentioned, nor
        one turned off for new chats: that's how you say you don't want to
        hear about it, in the chats you already have too."""
        own = self.store.get(session_id)
        listed = init_servers(servers)
        skip = {name for name, status in listed if ("mcp", name, status) in self._warned}
        skip |= set(own.disabled_mcp if own is not None else ())
        skip |= set(self.speech.mcp_off_for_new_chats)
        text = problems_text(listed, skip)
        if not text:
            return
        for name, status in listed:
            self._warned.add(("mcp", name, status))
        text = f"{title}: {text}"
        if self.speech.announce == ANNOUNCE_FULL:
            self._feedback(text)
        else:
            self._status(text)
        if announce.status_text(text) != text:
            # The status bar would cut off the end, which says what to do.
            self._status(problems_short(listed, skip))

    def on_change_effort(self):
        """Chat, Chat Settings, Change Effort (#189): how hard Claude thinks in this
        session's next turns, given as ``--effort`` on every turn."""
        selected = self._agent_setting_target(self._selected_session(), "effort")
        if selected is None:
            return
        if selected.provider in ('codex', 'codex-api'):
            self._change_codex_settings(selected, 'effort')
            return
        if selected.provider == "muse":
            self._change_muse_effort(selected)
            return
        found = self._own_for_setting("effort", selected)
        if found is None:
            return
        info, own = found
        effort = self._change_setting(
            "Change Effort",
            f"Effort for {info.title}. {EFFORT_NOTE}",
            EFFORTS, own.effort)
        if effort is None:
            return
        if not self._store_write(self.store.update, own.cli_session_id, effort=effort):
            return
        self._update_heading()
        self._feedback(f"Effort for {info.title}: {effort_label(effort)}, "
                       f"{self._from_next_turn(own)}.")

    def _check_model(self, session_id: str, title: str, actual: str):
        """Say once if Claude Code runs another model than the session chose
        (it falls back to its default when a model isn't allowed, #8). A turn
        that would run on Fable unchosen never gets here: it's stopped (#58)."""
        own = self.store.get(session_id)
        if own is None or not actual:
            return
        key = ("model", session_id, actual)
        if key in self._warned:
            return
        if not own.model or model_matches(own.model, actual):
            return
        text = (f"{title} is using {model_spoken(actual)} instead of "
                f"{model_label(own.model)}, the model this session chose.")
        self._warned.add(key)
        self._say(text, about=session_id)  # the chat's own news (#663)

    def _check_context(self):
        """Say once when the loaded session's context passes 80%."""
        self._update_status_context()
        info = self._open
        tokens, window = self._context(info)
        if info is None:
            return
        if info.provider in RUNTIME_PROVIDERS:
            state = self._codex_states.get(info.key)
            report = state.token_usage if state is not None and not state.problem and state.state != STATUS_UNAVAILABLE else None
            if report is None or report.share is None or report.share < usage.CONTEXT_WARNING:
                return
            key = (f'{info.provider}-context', info.key, state.context_epoch, report.context_window)
            if key not in self._warned:
                self._warned.add(key)
                self._sound(sound_events.LIMIT)
                self._say(f'{info.title}: {provider_name(info.provider)}\'s latest reported model request uses '
                          f'{round(100 * report.share)}% of its context window.', interrupt=False)
            return
        compactions = self._reader.transcript.compactions if self._reader else 0
        # A new key after each compaction, so it can be said again.
        key = ("context", info.cli_session_id, compactions)
        if not window or usage.context_share(tokens, window) < usage.CONTEXT_WARNING:
            return
        if key in self._warned:
            return
        self._warned.add(key)
        self._sound(sound_events.LIMIT)
        which = f", topic {info.topics[-1].number}" if info.topics else ""
        self._say(f"{info.title}{which}: {usage.context_text(tokens, window)} Claude Code will "
                  "compact the conversation when it's full; /compact does it now.",
                  about=info.cli_session_id)  # the chat's own news (#663)

    def _not_run_here(self, info: Optional[SessionInfo], so: str) -> bool:
        """Whether ``info`` is a Codex or Copilot chat whose turns The Chat
        Place doesn't run, having said so and what follows from it (``so``)."""
        if (info is None or info.provider not in RUNTIME_PROVIDERS or info.source == "kept"
                or self._can_edit(info)):
            return False
        if info.is_own:
            self._feedback(f"{info.title}: {provider_name(info.provider)} isn't available here "
                           "now, so this chat is read-only.")
        else:
            self._feedback(f"{info.title} was started outside The Chat Place, so {so}.")
        return True

    def _last_turn_words(self, info, start: str = "") -> str:
        """" The last turn took 2 hours 15 minutes." for the open chat with
        nothing running in it, for Turn Status (#1014). "" for any other chat,
        one that's working, or when it isn't known. ``start`` ends the
        sentence before it."""
        if info is None or self._open is None or info.key != self._open.key:
            return ""
        state = self._codex_states.get(info.key)
        if (not self._chat_loaded or info.state == WORKING
                or info.is_own and info.cli_session_id in self._runners
                or state is not None and state.outcome == "inProgress"):
            return ""
        transcript = getattr(self._reader, "transcript", None)
        took = (getattr(transcript, "turn_ms", 0)
                or turn_length_ms(self._chat_messages, self._chat_turns))
        if took < 1000:
            return ""
        return f"{start} The last turn took {describe_elapsed(took / 1000)}."


    def _muse_state_text(self, info) -> str:
        """What a Muse chat started here is doing, from Muse's own state as
        last read: the turn-status line and Turn Status both say this."""
        update = self._muse_runtime.get(info.cli_session_id, {})
        if self._is_readying(info.key):
            return "Getting the images ready to send."
        labels = {
            "waiting": f"Muse Code is waiting for you. {key_name(your_key('Ctrl+Shift+A'))} answers.",
            "cancelling": "Muse Code is cancelling the turn.",
            "running": "Muse Code is working.",
            "submitting": "Sending to Muse Code.",
            "unknown": "Muse Code's running state is unknown. Check the chat before sending again.",
        }
        if update.get("background") and update.get("state", "idle") == "idle":
            # The turn has ended, but a workflow or command it started is
            # still running.
            labels["idle"] = "Muse Code is working in the background."
        text = update.get("notice") or labels.get(update.get("state", "idle"), "Ready.")
        waiting = len(self._muse_waiting(info.key))
        return f"{text} {self._queued_words(waiting)}" if waiting else text

    def on_turn_status(self, _event=None):
        """How long the running turn has taken, and what it is doing: the open
        chat's, or in Express, that of the chat you're on."""
        info = self._command_chat()
        # The task list and its place are the open chat's only.
        tasks_read = self._chat_tasks if self._open is not None else []
        prefix = self._agent_own_chat_sentence(info)

        def feedback(text):
            self._feedback((prefix + " " if prefix else "") + text)

        if info is not None and info.provider == AGENTS:
            feedback(self._agent_status_text(info))
            return
        if (prefix and info.provider in RUNTIME_PROVIDERS and not self._can_edit(info)):
            feedback(f"{info.title}: {provider_name(info.provider)} isn't available here now, "
                     "so this chat is read-only.")
            return
        if info is not None and info.provider == "muse" and self._can_edit(info):
            # Muse's state is its own (_muse_runtime), not Codex's.
            self._feedback(f"{info.title}: {self._muse_state_text(info)}")
            return
        if info is not None and info.provider in RUNTIME_PROVIDERS and self._can_edit(info):
            state = self._codex_states.get(info.key)
            text = self._codex_status_text(state, info.provider)
            working = state is not None and state.outcome == 'inProgress'
            text += self._last_turn_words(info)
            if tasks_read and (working or tasklist.is_current(tasks_read, self._chat_turns)):
                text += ' ' + tasklist.progress(tasks_read, working)
            feedback(f"{info.title}: {text}")
            return
        if self._not_run_here(info, "it can't be followed here"
                              + self._last_turn_words(info, start=".").rstrip(".")):
            return
        if info is not None and info.provider != "claude" and not self._require_capability("send", info):
            return
        runner = self._runners.get(info.cli_session_id) if info else None
        # Where Claude is on its task list in the loaded chat (#231):
        # "Task 3 of 7: Running the tests. 2 done." while a turn runs here.
        progress = tasklist.progress(tasks_read) if runner is not None else ""
        tasks = f" {progress}" if progress else ""
        if runner is not None and self._pending.get(info.cli_session_id):
            request = self._pending[info.cli_session_id][0]
            feedback(f"{info.title} is waiting for you: "
                     f"{answer_words(request.summary())}{tasks}")
            return
        if runner is not None and getattr(runner, "waiting_on_background", False):
            feedback(f"{info.title}: Claude answered. "
                           f"{announce.background_text(runner.background_tasks)} "
                           f"The turn has run for {describe_elapsed(runner.elapsed())}; "
                           f"Claude carries on when the work finishes.{tasks}")
            return
        if runner is not None and self._online_only(runner):
            # Kept open only to stay online for Remote Control (#118).
            feedback(f"{info.title}: Claude answered. {self._waits_words(runner)} "
                           f"What you send here goes to Claude now too.{tasks}")
            return
        if runner is not None and getattr(runner, "waiting_for_waits", False):
            # Kept open for Claude's checks for later (#749).
            feedback(f"{info.title}: Claude answered. {self._waits_words(runner)} "
                           "The chat stays open for it, and what you send goes to Claude "
                           f"now.{tasks}")
            return
        if runner is not None:
            count = len(self._queued.get(info.cli_session_id, []))
            waiting = f"{self._queued_words(count)} " if count else ""
            waiting += self._steering_words(len(getattr(runner, "steering", ())))
            feedback(f"{info.title}: {waiting}Claude has been working for "
                           f"{describe_elapsed(runner.elapsed())}, last {runner.last_activity}."
                           f"{self._retry_words(runner)}{tasks}")
            return
        # Not running here: a desktop app session at work says where it is;
        # an idle one only if its list is unfinished and from its latest
        # turn, as where Claude stopped. Named, since the rest is about
        # other sessions.
        loaded = ""
        if info is not None and tasks_read:
            working = info.state == WORKING
            if working or tasklist.is_current(tasks_read, self._chat_turns):
                loaded = f" {info.title}: {tasklist.progress(tasks_read, working)}"
        took = self._last_turn_words(info).strip()
        if took:
            loaded = (f"{loaded} {took}" if loaded else f" {info.title}: {took}")
        # In Express nothing else says which chat you asked about.
        here = (f"Nothing is running here in {info.title}."
                if info is not None and self._open is None else "")
        if not self._runners:
            feedback(f"{here or 'No turns are running.'}{loaded}")
            return
        parts, kept, online = [], [], []
        for session_id, other in self._runners.items():
            own = self.store.get(session_id)
            name = own.title if own else "A session"
            if self._online_only(other):
                # Idle, online for Remote Control (#118).
                detail = self._online_detail(other).replace("Remote Control, ", "")
                online.append(f"{name}, {detail}" if detail else name)
            elif getattr(other, "waiting_for_waits", False):
                # Idle, open for Claude's checks for later (#749).
                detail = scheduled_waits.row_detail(self._held_waits(other),
                                                    scheduled_waits.local_now())
                kept.append(f"{name}, {detail}" if detail else name)
            else:
                parts.append(f"{name}, {describe_elapsed(other.elapsed())}")
        said = [here] if here else []
        if parts:
            said.append("Working: " + "; ".join(parts) + ".")
        if kept:
            said.append("Waiting for checks Claude set: " + "; ".join(kept) + ".")
        if online:
            said.append("Online for Remote Control: " + "; ".join(online) + ".")
        feedback(" ".join(said) + loaded)

    # ------------------------------------------- answering Claude (#187, #188)

    def _waiting(self) -> Dict[str, str]:
        """Sessions whose turn is paused on you, and what for."""
        return {sid: queue[0].summary() for sid, queue in self._pending.items() if queue}

    def _next_waiting_session(self) -> Optional[str]:
        """The loaded session if it is waiting (in Express, the one you're
        on), otherwise the one that has waited longest."""
        info = self._command_chat()
        if (info is not None and info.is_own and info.provider == "claude"
                and self._pending.get(info.cli_session_id)):
            return info.cli_session_id
        return next((sid for sid, queue in self._pending.items() if queue), None)

    def on_answer(self):
        here = self._command_chat()
        conversation = self._agent_conversation(here)
        if conversation is not None:
            for member in conversation.members:
                if member.provider == "claude" and self._pending.get(member.native_id):
                    self._answer_claude(member.native_id)
                    return
                if member.provider == "muse":
                    # Its requests are its monitor's, not runtime state (#701).
                    waiting = [approval for (native_id, *_), approval in self._muse_approvals.items()
                               if native_id == member.native_id]
                    info = self._agent_member_info(member)
                    if waiting and info is not None:
                        self._answer_muse_owned(info, waiting[0])
                        return
                    continue
                state = self._codex_states.get(member.key)
                if member.provider in RUNTIME_PROVIDERS and state is not None and state.requests:
                    info = self._agent_member_info(member)
                    if info is not None:
                        self._answer_codex_owned(info, state)
                        return
        if here is not None and here.provider in RUNTIME_PROVIDERS:
            state = self._codex_states.get(here.key)
            if state is not None and state.requests:
                self._answer_codex_owned(here, state)
                return
        if here is not None and here.provider == "muse":
            waiting = [approval for (native_id, *_), approval in self._muse_approvals.items()
                       if native_id == here.cli_session_id]
            if waiting:
                self._answer_muse_owned(here, waiting[0])
                return
            # A different Muse chat may be waiting; do not strand its request
            # just because the person is reading this conversation.
        if (here is not None and here.is_own and here.provider == "claude"
                and self._pending.get(here.cli_session_id)):
            # This chat's own request first, before another chat's (#701).
            self._answer_claude(here.cli_session_id)
            return
        for (native_id, *_), approval in tuple(self._muse_approvals.items()):
            record = self.store.get(native_id, provider="muse")
            if record is not None:
                self._answer_muse_owned(record.to_info(), approval)
                return
        session_id = self._next_waiting_session()
        if session_id is None:
            for key, state in self._codex_states.items():
                if state.requests:
                    # The key names the provider ("codex:<id>").
                    record = self.store.get(state.native_id, provider=key.split(":", 1)[0])
                    if record is not None:
                        self._answer_codex_owned(record.to_info(), state)
                        return
            self._feedback(self._nothing_to_answer())
            return
        self._answer_claude(session_id)

    def _nothing_to_answer(self) -> str:
        """What Answer says when it found no request it could open. A
        question asked in a reply's text isn't a request: the AI decides
        which it is, and people took "nothing waiting" for a fault (#814).
        So it says where an answer in words goes, which depends on what's on
        screen: Express has no reply box (R on a row replies), and a chat
        that can't be sent to here says where it can."""
        if any(state.requests for state in self._codex_states.values()):
            # A runtime chat's request whose chat record wasn't found (on its
            # own, or as a member of the open conversation): something is
            # waiting, so "nothing is waiting" would be false.
            return "A chat is waiting for you, but it can't be opened here."
        nothing = "No session is waiting for an answer."
        if self._express_open:
            return f"{nothing} If a chat asked you something in its reply, press R on its row to reply."
        if self._open is not None and not self._can_edit(self._open):
            return f"No request is waiting here. {self._read_only_note(self._open)}"
        # With no chat open there's no reply box on screen: open it first.
        opening = "open it and " if self._open is None else ""
        return key_name(f"{nothing} If a chat asked you something in its reply, {opening}type "
                        f"your answer in the reply box ({your_key('Ctrl+3')}).")

    def _answer_claude(self, session_id: str):
        request = self._pending[session_id][0]
        own = self.store.get(session_id)
        title = own.title if own else "A session"
        decision = self._ask(title, request, own)
        if decision is None:
            self._feedback(key_name(f"Not answered yet. Claude is still waiting; {your_key('Ctrl+Shift+A')} answers."))
            return
        response, said, changes = decision
        self._apply_answer(session_id, request, response, said, changes)

    def _ask(self, title: str, request: PermissionRequest, own: Optional[OwnSession]):
        """Show the dialog for ``request``. Returns (response for Claude Code,
        what to say, changes to keep with the session), or None to answer
        later."""
        if isinstance(request, ElicitationRequest):
            return self._ask_elicitation(title, request)
        if request.is_question:
            dialog = QuestionDialog(self, title, request)
            try:
                if dialog.ShowModal() != wx.ID_OK:
                    return None
                if dialog.declined:
                    return (deny_response("The user chose not to answer these questions. "
                                          "Carry on without the answers, or ask in your "
                                          "reply."), "Declined to answer.", {})
                return answer_questions_response(request, dialog.answers()), "Answer sent.", {}
            finally:
                dialog.Destroy()
        if request.is_plan:
            modes = [(value, label) for value, label in PERMISSION_MODES if value != "plan"]
            # It starts on the mode chosen for the session (Change
            # Permission Mode, #189), unless that's plan itself.
            stored = normalize_permission_mode(own.permission_mode) if own is not None else ""
            if own is not None:
                # Claude entered plan mode itself: the mode before it (#468).
                stored = self._mode_to_offer_after_plan(own.cli_session_id, stored)
            dialog = PlanDialog(self, title, request, modes,
                                stored if stored in dict(modes) else "acceptEdits")
            try:
                if dialog.ShowModal() != wx.ID_OK:
                    return None
                if dialog.approved:
                    mode = dialog.chosen_mode()
                    name = dict(modes)[mode].split(":")[0].lower()
                    # Kept with the session too: every turn is started with
                    # its stored mode, and it must not go back to planning.
                    return (allow_response(request, mode=mode),
                            f"Plan approved. Claude is carrying on in {name} mode.",
                            {"permission_mode": mode})
                note = dialog.note_text()
                if dialog.result == PLAN_HOLD:
                    # Approve, Don't Start (#738): a deny, since allow starts
                    # the work, and no mode change, so it stays in plan mode.
                    return plan_held_response(note), PLAN_HELD_SAID, {}
                return (deny_response(note or "Keep planning: the plan isn't approved yet."),
                        "Claude will keep planning.", {})
            finally:
                dialog.Destroy()
        dialog = PermissionDialog(self, title, request)
        try:
            if dialog.ShowModal() != wx.ID_OK:
                return None
            if dialog.choice == ALLOW:
                return allow_response(request), "Allowed.", {}
            if dialog.choice == ALLOW_SESSION:
                changes = {}
                rules, dirs, mode = request.kept_for_chat()
                if mode:
                    changes["permission_mode"] = mode
                else:
                    # The rule and the folders suggested with it: a command
                    # that writes needs both on later turns (#332). When each
                    # was allowed, for Chat, Chat Settings, Chat Permissions (#329).
                    now = int(time.time() * 1000)
                    kept = list(own.allowed_tools) if own is not None else []
                    times = dict(own.allowed_tools_at) if own is not None else {}
                    for rule in rules:
                        if rule not in kept:
                            kept.append(rule)
                            times[rule] = now
                    folders = list(own.allowed_dirs) if own is not None else []
                    folder_times = dict(own.allowed_dirs_at) if own is not None else {}
                    for folder in dirs:
                        if folder not in folders:
                            folders.append(folder)
                            folder_times[folder] = now
                    changes.update(allowed_tools=kept, allowed_tools_at=times,
                                   allowed_dirs=folders, allowed_dirs_at=folder_times)
                return (allow_response(request, for_session=True),
                        "Allowed for the rest of this chat.", changes)
            reason = dialog.reason_text()
            return deny_response(reason), "Refused." + (" Claude has your reason." if reason
                                                         else ""), {}
        finally:
            dialog.Destroy()

    def _ask_elicitation(self, title: str, request: ElicitationRequest):
        """A connected tool asking for input (#468): a form to fill in, or a
        web page to open. Opening the page is the answer it asks for; the
        tool carries on once it's done there."""
        dialog = ElicitationDialog(self, title, request, feedback=self._feedback)
        try:
            if dialog.ShowModal() != wx.ID_OK or not dialog.action:
                return None
            action, content = dialog.action, dialog.content
        finally:
            dialog.Destroy()
        name = request.server_label
        if action != "accept":
            return elicitation_response(action), f"Declined. {name} has your answer.", {}
        if request.is_url:
            # Opened by _apply_answer, once the answer has gone.
            return (elicitation_response(action),
                    f"Opened the page in your browser. Finish there; {name} carries on "
                    "when it's done.", {})
        return elicitation_response(action, content), f"Sent to {name}.", {}

    def _apply_answer(self, session_id: str, request: PermissionRequest, response: dict,
                      said: str, changes: dict):
        queue = self._pending.get(session_id) or []
        if request in queue:
            queue.remove(request)
        runner = self._runners.get(session_id)
        if runner is None or not runner.respond(request.request_id, response):
            self._feedback("That isn't waiting any more: the turn has ended.")
            self._update_send_state()
            return
        # Any answer you send, a refusal too (#250). No chat key: it answers your key press, so
        # "Other sounds play for" doesn't hold it back when the chat isn't the open one.
        self._sound(sound_events.ANSWER_SENT)
        # Claude carries on with the turn whatever the answer, a refusal too.
        self._answered_open_chat(self._own_key(session_id), bool(queue))
        if (isinstance(request, ElicitationRequest) and request.is_url
                and response.get("action") == "accept" and is_web_url(request.url)):
            try:
                platform_paths.open_url(request.url)
            except (OSError, ValueError) as exc:
                # The answer has gone, so this still has to say so and carry on.
                said = (f"Couldn't open your browser ({exc}). The page is {request.url}")
        if response.get("behavior") == "allow" or response.get("action") == "accept":
            # An approval with more still waiting doesn't count until
            # they're answered too. A connected tool's question answered
            # (#468) lets the turn go on, as an approval does.
            if not queue:
                self._agent_member_answered("claude", session_id, True)
        else:
            # Keeping a plan going isn't a refusal, but it isn't approved;
            # a plan approved but not to be started (#738) isn't either.
            # Told apart by what _ask said for the button you pressed, never
            # by the message, which carries your note.
            held = request.is_plan and said == PLAN_HELD_SAID
            self._agent_member_answered("claude", session_id, False,
                                        planning=request.is_plan, held=held)
        if changes:
            self._store_write(self.store.update, session_id, **changes)
            self._update_heading()
        if queue:
            said += f" Next: {answer_words(queue[0].summary())}"
        self._feedback(said)
        self._update_send_state()
        self.refresh_sessions()

    def on_new_session(self, _event=None, forward=None):
        """File, New Session. ``forward`` (#378): a reply going on to a new
        chat, with its ``provider``, ``folder``, ``message`` and ``title``
        filled in; ``made(info, message)`` hears of the chat once it exists.
        With ``forward.joint`` the message isn't sent here: ``made`` makes
        the agent conversation, which sends it."""
        lookup = platform_paths.find_claude()
        codex_available = self.sessions.can_create("codex")
        copilot_available = self.sessions.can_create("copilot")
        muse_available = self.sessions.can_create("muse")
        if forward is not None and not (lookup.path if forward.provider == "claude"
                                        else codex_available if forward.provider in ('codex', 'codex-api')
                                        else copilot_available if forward.provider == "copilot"
                                        else muse_available):
            self._relay_kept(forward.message, f"{provider_label(forward.provider)} isn't "
                                              "available, so no chat was started.")
            return
        if not lookup.path and not codex_available and not copilot_available and not muse_available:
            wx.MessageBox(lookup.problem, APP_NAME, wx.OK | wx.ICON_ERROR, self)
            return
        exe = lookup.path
        root = str(platform_paths.default_projects_root())
        # The folders sessions have used (#154): the store's too, as the
        # snapshot may not have the newest of them yet.
        sessions = list(self._snapshot.sessions) + [s.to_info() for s in self.store.all()]
        # Whether each folder still exists is asked off the UI thread, with a
        # limit: a folder on a network drive that's gone can take a long time
        # to answer, and then the list is offered without that check.
        # As many as Settings says, leaving out any taken off the list (#215).
        limit, removed = self.speech.recent_folder_limit, self.recent_removed
        try:
            recent = self._pool.submit(workplaces.recent_folders, sessions, limit=limit,
                                       removed=removed).result(timeout=1.5)
        except Exception:  # noqa: BLE001 - timed out, or the pool is closing
            # Unchecked, so the Folder box starts at the projects folder
            # rather than at one that may be gone (asking again could hang).
            same = workplaces.folder_key
            recent = [folder for folder in workplaces.recent_folders(
                sessions, limit=limit, exists=lambda folder: True, removed=removed)
                if same(folder) != same(root)]
            recent = [root] + recent if limit else []
        prefill = {}
        if forward is not None:
            # The folder of the chat it came from first, and only the
            # provider chosen in Send Reply to Another Chat (#378).
            same = workplaces.folder_key
            if forward.folder:
                recent = [forward.folder] + [f for f in recent
                                             if same(f) != same(forward.folder)]
            prefill = {"title_text": forward.title, "message": forward.message,
                       "providers": (forward.provider,), "provider": forward.provider}
            if forward.joint:
                # An agent conversation hands work between its chats, so a
                # new Copilot one starts in agent mode (#424).
                prefill["copilot_plan"] = False
            codex_available = codex_available and forward.provider in ('codex', 'codex-api')
            copilot_available = copilot_available and forward.provider == "copilot"
            muse_available = muse_available and forward.provider == "muse"
        offered = tuple(p for p, ok in (("claude", bool(lookup.path)), ("codex", codex_available),
                                        ("copilot", copilot_available), ("muse", muse_available)) if ok)
        provider_options = ({"providers": offered,
                             "provider": self.speech.new_session_provider,
                             "load_models": self._load_codex_models if codex_available else None,
                             "load_api_models": self._load_codex_api_models if codex_available else None,
                             "load_rules": self._load_codex_rules if codex_available else None,
                             "copilot_models": self._copilot_models() if copilot_available else (),
                             "load_copilot_models": lambda done: self._codex_work(self._copilot_models, done),
                             "load_muse_choices": self._load_muse_choices if muse_available else None}
                            if codex_available or copilot_available or muse_available else {})
        dialog = NewSessionDialog(self, root, recent=recent, projects_root=root,
                                  feedback=self._feedback,
                                  clone_root=str(platform_paths.clone_root()),
                                  remove_recent=self._remove_recent_folder,
                                  load_chat_choices=self._load_chat_choices,
                                  load_claude_models=self._load_claude_models,
                                  # Charge to, once a key exists (#658); never
                                  # for an agent conversation's chat, which is
                                  # always on the subscription for now.
                                  api_key=self._has_api_key() and not (
                                      forward is not None and forward.joint),
                                  openai_key=self._has_api_key('codex-api') and not (
                                      forward is not None and forward.joint),
                                  **{**provider_options, **prefill})
        try:
            if dialog.ShowModal() != wx.ID_OK:
                if forward is not None and forward.edited:
                    # Your changes to the forwarded reply (#378) aren't lost.
                    self._relay_kept(forward.message, "No chat was started.")
                return
            folder, title, mode, message, model = dialog.values()
            effort = dialog.effort()
            provider = getattr(dialog, "provider", lambda: "claude")()
            policy = getattr(dialog, 'codex_policy', lambda: {})() if provider in ('codex', 'codex-api') else {}
            copilot_mode = getattr(dialog, "copilot_mode", lambda: "")()
            muse_profile = getattr(dialog, "muse_profile", lambda: "")()
            chat_options, more_folders = getattr(dialog, "chat_options", _no_options)()
            # What New Session made, said once the chat has started (#561).
            worktree_said = getattr(dialog, "worktree_said", "")
            billing = getattr(dialog, "billing", lambda: "subscription")()  # #658
        finally:
            dialog.Destroy()
        if forward is not None and forward.joint:
            billing = "subscription"  # agent conversations stay on it (#658)
        if worktree_said:
            # Queued, so the chat's own announcements don't cut it off.
            wx.CallAfter(self._feedback, worktree_said)
        if forward is None:
            self.speech.new_session_provider = provider
            if provider == "codex" and billing == "subscription" and self.speech.codex_remember_model:
                self.speech.codex_last_model = model or ""
                self.speech.codex_last_effort = effort or ""
            try:
                self.speech.save()
            except OSError:
                pass
        made = forward.made if forward is not None else None
        joint = forward is not None and forward.joint
        if provider in ('codex', 'codex-api'):
            options = {key: value for key, value in (('model', model), ('effort', effort)) if value}
            self._create_codex_owned(folder, title, message, **options, **policy,
                                     provider='codex-api' if billing == 'api' else 'codex',
                                     made=made, joint=joint, instructions=chat_options.instructions,
                                     extra_roots=more_folders)
            return
        if provider == "copilot":
            self._create_codex_owned(folder, title, message, made=made, joint=joint,
                                     provider="copilot", model=model, copilot_mode=copilot_mode)
            return
        if provider == "muse":
            self._create_muse_owned(folder, title, message, made=made, joint=joint,
                                    model=model, effort=effort, profile=muse_profile)
            return
        if not lookup.path:
            wx.MessageBox(lookup.problem, APP_NAME, wx.OK | wx.ICON_ERROR, self)
            return
        # Codex and Copilot are checked as they send (_send_codex_owned), and
        # keep the message in the new chat's reply box. This starts its turn here.
        if self._keep_for_files_going_back(folder, message, "no chat was started."):
            return
        session_id = new_session_id()
        chrome = self._chrome_state(billing)
        try:
            command = build_new_command(exe, session_id, title, mode, model, effort=effort,
                                        allowed_dirs=more_folders, options=chat_options,
                                        chrome=chrome)
        except (ResumeRefused, ValueError) as exc:
            # The dialog has gone, with the first message you typed in it.
            self._relay_kept(message, f"No chat was started: {exc} Your message wasn't sent.")
            return
        own = OwnSession(cli_session_id=session_id, title=title, cwd=folder,
                         permission_mode=mode, started=False, model=model, effort=effort,
                         disabled_mcp=list(self.speech.mcp_off_for_new_chats),
                         billing=billing,  # fixed from now on (#658)
                         prompt_note=chrome,
                         **_options_fields(chat_options, more_folders))
        if not self._store_write(self.store.add, own):
            return
        if joint:
            # The agent conversation sends the first message (#378).
            self.refresh_sessions()
            made(own.to_info(), message)
            return
        held, allow = self._first_message_held(own, message)
        if held:
            return  # said why: API credits (#658) or Fable (#722)
        # Start the turn first, so the session view sees it running.
        self._start_turn(own.cli_session_id, command, folder, message, title,
                         allow_overage=allow)
        self.open_session(own.to_info())
        self.refresh_sessions()
        if made is not None:
            made(own.to_info(), message)

    # ------------------------------------------------- attachments (#22)

    def on_attach_files(self, return_to: Optional[wx.Window] = None):
        """Attach files or images to the next message (Ctrl+Shift+F).
        Cancelled, the focus goes to the reply box, or to ``return_to``
        (where Alt+I was pressed, #795); files attached are shown there."""
        info = self._open
        if info is not None and info.provider != "claude" and not self._require_capability("attachments", info):
            return
        if info is None or not info.is_own:
            self._feedback(self._open_first(
                "to attach files to it",
                "Attachments are for The Chat Place's own sessions: load one first."))
            return
        opened_on = info.key
        wildcard = ("All files (*.*)|*.*|Images (*.png;*.jpg;*.jpeg;*.gif;*.webp)|"
                    "*.png;*.jpg;*.jpeg;*.gif;*.webp")
        dialog = wx.FileDialog(self, "Attach Files", defaultDir=info.cwd or "",
                               wildcard=wildcard,
                               style=wx.FD_OPEN | wx.FD_MULTIPLE | wx.FD_FILE_MUST_EXIST)
        if wx.Platform == "__WXMSW__" and self.status_parts.contains(return_to):
            # Back there as the window comes back, not after the panel's last
            # control (_on_activate): the window may have no focus to note as
            # Windows' own file picker takes it.
            self._status_focus = return_to
        paths = None
        try:
            if dialog.ShowModal() == wx.ID_OK:
                paths = list(dialog.GetPaths())
        finally:
            dialog.Destroy()
            if paths is None:
                # Cancelled (or the picker failed): back where you were, if
                # it's still there to take the focus (a status bar button can
                # go, or Stop be disabled, while the picker is open).
                self._back_from_dialog(opened_on, return_to, self.reply_text)
        if paths is None:
            return
        if not self._back_from_dialog(opened_on):
            self._feedback("Another chat opened, so nothing was attached.")
            return
        self._add_attachments(self._attachment_key(info), paths)
        if not self._control_there(self.reply_text):
            # The chat can't be replied to any more (it changed meanwhile).
            self._focus_first_there(return_to)

    def _control_there(self, control) -> bool:
        """Whether ``control`` can take the focus: there, enabled, and shown
        with every panel it's in. Not IsShownOnScreen: that's False for the
        whole window while it's hidden, as in the tests."""
        if not control or not control.IsEnabled():
            return False
        window = control
        while window is not None and window is not self:
            if not window.IsShown():
                return False
            window = window.GetParent()
        return True

    def _focus_first_there(self, *controls) -> None:
        """The focus to the first of ``controls`` that can take it, else
        the session list: never left on nothing (#933's review)."""
        for control in controls:
            if self._control_there(control):
                control.SetFocus()
                return
        self.focus_sessions()

    @staticmethod
    def _attachment_key(info):
        return info.cli_session_id if info.provider == 'claude' else info.key

    def _send_muse_with_attachments(self, info, typed, attached):
        """A Muse Code message with attachments: built on a worker, as making
        many screenshots smaller takes seconds (#701), then sent. Refused
        there, your text and attachments come back as they were."""
        from ..providers import muse_input
        from . import image_shrink
        # What attaching read, not read again on the window's thread (#701).
        shrinking = muse_input.will_shrink(attached, typed, image_shrink.can_shrink,  # not when none can be
                                           known=getattr(self, "_attachment_facts", {}).get(
                                               self._attachment_key(info)))

        def refuse_back(message=None):
            # As every refusal is: the sound, and all of it given back (#701).
            self._sound(sound_events.NOT_SENT, info.key)
            note = self._give_back_refused(info.key, typed, attached)
            self._feedback((message or "Couldn't get the images ready. "
                                       "Your message is back in the reply box.") + note)
        # A send on its way, as far as the rest of the window knows: the Send
        # button, agent conversations, Rewind and every send path (#701).
        state = self._start_readying(info.key, typed, attached)
        # Stopped by the app closing, or by Stop for this message (#701).
        shrink = image_shrink.Shrinker(stop=(self._image_stop, state["cancel"]))

        def build():
            try:
                return muse_input.build_input(typed, attached, shrink=shrink)
            except OSError:
                raise muse_input.MuseInputRefused("An attached file is no longer there. "
                                                  "Attach it again.") from None

        def built(message, error):
            # Readying ends whatever happens, a send that fails to start
            # included: else every later send to the chat is refused as
            # still readying (#701).
            try:
                ready(message, error)
            finally:
                self._end_readying(info.key, state)

        def ready(message, error):
            # The chat as it is now: its settings may have changed meanwhile.
            current = self.store.get(info.cli_session_id, provider="muse")
            if state["stopped"]:
                return  # stopped: given back already
            if current is None or info.key in self._codex_deleting:
                # Gone, or going, meanwhile: there's no reply box to give it
                # back to, as Send refuses a chat being deleted (#701).
                self._sound(sound_events.NOT_SENT, info.key)
                self._feedback("Your message with images wasn't sent, as its chat is gone."
                               if current is None else
                               "Your message with images wasn't sent, as its chat is being deleted.")
                return
            if error:
                refuse_back(message)
                return
            # Sent before readying ends, so what was held back for it waits
            # for the send itself, not just the gap between (#701).
            # The message carries what you typed and attached, given back
            # if it's refused: one source for both (#701).
            self._send_codex_owned(current, message, readied=True)
        # A refusal (too large, too many) is said in its own words; on a
        # worker of its own, as the shared three serve the session list,
        # chat loading and polls (#701).
        try:
            job = self._codex_work(build, built, plain=(muse_input.MuseInputRefused,), pool=self._image_pool)
        except RuntimeError as error:
            if self._image_stop.is_set():
                # Closing has begun: nothing said into a window going away,
                # nor held updates replayed (#701).
                state["ended"] = True
                self._codex_readying.pop(info.key, None)
                return
            # Not left readying for ever, nothing lost, and logged (#701).
            from .. import codex_diagnostics
            codex_diagnostics.record_failure(error)
            self._end_readying(info.key, state)
            refuse_back()
            return
        if shrinking:  # said once it's on its way, not before a refusal
            self._feedback("Making the images smaller to fit what Muse Code takes in one message.")
        if job is not None:  # waited for, a moment, at close
            self._image_futures.add(job)
            job.add_done_callback(self._image_futures.discard)

    def _start_readying(self, key, typed="", attached=()) -> dict:
        state = {"stopped": False, "typed": typed, "attached": list(attached),
                 "cancel": threading.Event()}
        self._codex_readying[key] = state
        self._codex_send_pending[key] = self._codex_send_pending.get(key, 0) + 1
        self._update_send_state()
        return state

    def _end_readying(self, key, state) -> None:
        """Once per readying: when its worker finishes, or Stop ends it first."""
        if state.get("ended"):
            return
        state["ended"] = True
        if self._codex_readying.get(key) is state:
            del self._codex_readying[key]
        # As a send on its way ends (_send_pending_done, _deliver_held).
        if not self._send_pending_done(key):
            self._deliver_held(key, "muse")
        if self._muse_waiting(key):
            # What's queued waited for it too, and may be free to go (#701).
            record = self.store.get(key.partition(":")[2], provider="muse")
            if record is not None:
                self._poll_muse_owned(record)
        self._update_send_state()

    def _stop_image_work(self) -> None:
        """At close: image work is told to stop, and waited for a moment
        (one image at most, usually), not for as long as a slow file on a
        network share takes: the window doesn't hang while it's read (#701)."""
        from concurrent.futures import wait
        self._image_stop.set()
        self._image_pool.shutdown(wait=False, cancel_futures=True)
        running = set(getattr(self, "_image_futures", ()))
        if running:
            wait(running, timeout=IMAGE_CLOSE_WAIT)

    def _stop_readying(self, key, quiet=False):
        """Stop a Muse Code message whose images are still being readied:
        nothing has gone, so it's kept from going and given back now. Said
        here, or (``quiet``) with the turn's own Stop, which says the note
        returned (attachments left out, if any; "" else). None when there was
        nothing being readied (#701)."""
        state = self._codex_readying.get(key)
        if state is None:  # none, or stopped already (it's ended then)
            return None
        state["stopped"] = True
        state["cancel"].set()  # no more shrinking for it (#701)
        # Ended now, not when the worker finishes: sending again isn't
        # refused as still readying, nor the status left saying so (#701).
        self._end_readying(key, state)
        note = self._give_back_refused(key, state["typed"], state["attached"])
        if not quiet:
            self._sound(sound_events.NOT_SENT, key)  # as every refusal (#701)
            self._feedback("Not sent, as you pressed Stop. It's back in the reply box." + note)
        return note

    def _add_attachments(self, session_id: str, paths: List[str]):
        current = self._attachments.setdefault(session_id, [])
        added = [p for p in paths if p not in current]
        current.extend(added)
        self._show_attachments()
        if self._control_there(self.reply_text):
            self.reply_text.SetFocus()
        if added:
            names = ", ".join(os.path.basename(p) for p in added)
            note = ""
            if session_id.startswith("muse:"):
                # Said now, not only once sent: over Muse Code's limit
                # together, the images will go smaller (#701).
                from ..providers.muse_input import too_large_note
                from . import image_shrink
                # Each file's kind and size read once, as it's attached, not
                # again for every file already there (#701).
                # Per chat: attaching in one doesn't lose another's (#701).
                every = getattr(self, "_attachment_facts", None)
                if every is None:
                    every = self._attachment_facts = {}
                facts = every.get(session_id, {})
                # A chat with nothing attached keeps nothing: Muse Code chats
                # aren't deleted here, so this is how theirs go (#701).
                for other in [k for k in every if k != session_id and not self._attachments.get(k)
                              and not self._codex_send_pending.get(k)]:  # its may come back
                    del every[other]
                facts = every[session_id] = {p: facts[p] for p in current if p in facts}
                note = too_large_note(current, self.reply_text.GetValue(), image_shrink.can_shrink,
                                      known=facts)
            self._feedback(f"Attached {names}. {attachments.describe(current)}.{note}")

    def _clear_attachments(self, session_id: str):
        self._attachments.pop(session_id, None)
        self._show_attachments()

    def _open_claude_id(self) -> str:
        """The open chat's id if it's a Claude chat of The Chat Place's own."""
        info = self._open
        if info is None or not info.is_own or info.provider != "claude":
            return ""
        return info.cli_session_id

    def _typed_text(self) -> str:
        """The message box's text, with an untouched suggestion counted as
        an empty box (#709 review): it's Claude's, not yours, so nothing
        built on what you typed (a message given back, a command put in)
        takes it along. Taking it this way drops it."""
        text = self.reply_text.GetValue()
        session_id = self._open_claude_id()
        if session_id and text and text == self._suggestions.get(session_id):
            self._suggestions.pop(session_id, None)
            self.reply_text.ChangeValue("")
            return ""
        return text

    def _place_suggestion(self, sound: bool = True) -> bool:
        """The open chat's suggestion into its message box, selected, if the
        box is empty: typing replaces it, and Ctrl+Enter sends it as it is.
        A box with anything in it is never touched. True if placed; the
        sound plays then (#474). The focus stays where it is."""
        session_id = self._open_claude_id()
        text = self._suggestions.get(session_id)
        if not text or self.reply_text.GetValue().strip() or self._aim is not None:
            return False  # it's about the current topic, not one you've gone back to (#780)
        # ChangeValue: no text event, so it isn't taken for your typing.
        self.reply_text.ChangeValue(text)
        # As the box holds it: a Windows rich edit box can change its line
        # endings, and an exact match is what says it's untouched.
        self._suggestions[session_id] = self.reply_text.GetValue()
        self.reply_text.SetSelection(-1, -1)
        if sound:
            key = self._own_key(session_id)
            if self._sound_would_play(sound_events.SUGGESTED, key):
                self._sound(sound_events.SUGGESTED, key)
            elif self.speech.enabled:
                # No sound to tell you (sounds off or muted, a scheme with
                # none for it, or held back during a presentation): its words
                # instead, never the suggestion itself, queued after the reply
                # (Kelly, 0.6.3 review; #550 settles this for every event).
                self._speak_announcement(announce.PROMPT_SUGGESTED, interrupt=False)
        return True

    def _clear_suggestions(self, session_id: str):
        """A new turn has started: what was suggested after the last one is
        out of date. One still sitting untouched in the box goes with it."""
        self._suggestion_due.pop(session_id, None)
        text = self._suggestions.pop(session_id, None)
        if (text is not None and session_id == self._open_claude_id()
                and self.reply_text.GetValue() == text):
            self.reply_text.ChangeValue("")

    def _offer_suggestion(self, session_id: str, title: str):
        """After a reply has been said: its suggestion, if one came, kept for
        the chat and put in its message box if it's open with the box empty.
        True if one came (#474)."""
        text = self._suggestion_due.pop(session_id, None)
        if not text:
            return False
        self._suggestions[session_id] = text
        if session_id == self._open_claude_id() and self._place_suggestion():
            # The suggestion isn't read out (Kelly, 2026-11-23): its sound
            # tells you, or with none, _place_suggestion says "Prompt suggested."
            self._status(f"{title}: a suggested message is in your message box.")
        return True

    def _say_suggestions_not_offered(self, session_id: str):
        """A turn asked for a suggestion and none came, and Claude Code's own
        flag says it isn't offering them to this account (#709): said once a
        run, for the open chat, so the setting isn't taken to be broken. Not
        when the flag is on or unknown: then a reply without one is just a
        reply with nothing likely to suggest."""
        if (self._told_suggestions_not_offered or session_id != self._open_claude_id()
                or platform_paths.claude_offers_prompt_suggestions() is not False):
            return
        self._told_suggestions_not_offered = True
        self._feedback(announce.SUGGESTIONS_NOT_OFFERED)

    def drop_all_suggestions(self):
        """Settings turned suggestions off: none shown, none waiting."""
        session_id = self._open_claude_id()
        text = self._suggestions.get(session_id)
        if text is not None and self.reply_text.GetValue() == text:
            self.reply_text.ChangeValue("")
        self._suggestions.clear()
        self._suggestion_due.clear()

    def _show_attachments(self):
        """The loaded session's attachments, under the reply box."""
        info = self._open
        paths = (self._attachments.get(self._attachment_key(info), [])
                 if info and info.is_own and info.provider in ('claude', 'codex', 'codex-api', 'muse')
                 else [])
        if paths:
            self.attach_list.Set([os.path.basename(p) for p in paths])
            self.attach_list.SetSelection(0)
        if self.attach_list.IsShown() != bool(paths):
            self.attach_list.Show(bool(paths))
            self.own_reply.Layout()
            self.session_view.Layout()

    def _on_attach_key(self, event):
        if event.GetKeyCode() not in (wx.WXK_DELETE, wx.WXK_BACK) or self._open is None:
            event.Skip()
            return
        if self._open.provider != "claude" and not self._require_capability("attachments", self._open):
            return
        paths = self._attachments.get(self._attachment_key(self._open), [])
        index = self.attach_list.GetSelection()
        if not (0 <= index < len(paths)):
            return
        gone = paths.pop(index)
        if self._open.provider in ("codex", "codex-api"):
            # Removing a restored skill must unbind its native input even
            # when the text of the draft still mentions it by name.
            skills = getattr(self, "_codex_skills", {}).get(self._open.key, {})
            for name, path in list(skills.items()):
                if path == gone:
                    del skills[name]
        if not paths:
            self.reply_text.SetFocus()  # before the list hides, never after
        self._show_attachments()
        self._feedback(f"Removed {os.path.basename(gone)}. {attachments.describe(paths)}.")
        if paths:
            self.attach_list.SetSelection(min(index, len(paths) - 1))
            self.attach_list.SetFocus()

    def _on_reply_paste(self, event):
        """Ctrl+V with files copied in File Explorer or the Finder attaches
        them, and so does a picture on the clipboard (a screenshot from
        Win+Shift+S, say); console output goes in as a code block (#701), and
        other text pastes as usual."""
        info = self._open
        own = info is not None and info.is_own and info.provider in ('claude', 'codex', 'codex-api')
        copied, folders = self._clipboard_files() if own else ([], [])
        if copied:
            self._add_attachments(self._attachment_key(info), copied)
            return
        if folders:
            # Nothing would paste into the box, so say why rather than nothing.
            self._feedback("A folder can't be attached. Copy the files in it instead.")
            return
        bitmap = self._clipboard_image() if own else None
        if bitmap is None:
            if not paste.paste_console_as_code(self.reply_text, self._feedback):
                event.Skip()
            return
        path = attachments.pasted_image_path()
        try:
            path.parent.mkdir(parents=True, exist_ok=True)
            if not bitmap.SaveFile(str(path), wx.BITMAP_TYPE_PNG):
                raise OSError("the picture couldn't be saved")
        except OSError as exc:
            self._feedback(f"Couldn't attach the pasted picture: {exc}")
            return
        self._add_attachments(self._attachment_key(info), [str(path)])

    def _clipboard_files(self):
        """Files copied in File Explorer or the Finder, as ``(files, folders)``.
        A copied picture file is a file, not a picture: without this Ctrl+V
        did nothing with it. A Mac is asked itself: wx crashed on what the
        Finder copies (#653)."""
        if mac_a11y.IS_MACOS:
            names = mac_a11y.pasteboard_files()
        else:
            if not wx.TheClipboard.Open():
                return [], []
            try:
                if not wx.TheClipboard.IsSupported(wx.DataFormat(wx.DF_FILENAME)):
                    return [], []
                data = wx.FileDataObject()
                if not wx.TheClipboard.GetData(data):
                    return [], []
                names = list(data.GetFilenames())
            finally:
                wx.TheClipboard.Close()
        files = [name for name in names if os.path.isfile(name)]
        return files, [name for name in names if os.path.isdir(name)]

    def _clipboard_image(self):
        """The clipboard's picture, when it holds a picture and no text."""
        if not wx.TheClipboard.Open():
            return None
        try:
            if wx.TheClipboard.IsSupported(wx.DataFormat(wx.DF_UNICODETEXT)) or \
                    not wx.TheClipboard.IsSupported(wx.DataFormat(wx.DF_BITMAP)):
                return None
            data = wx.BitmapDataObject()
            if not wx.TheClipboard.GetData(data):
                return None
            bitmap = data.GetBitmap()
            return bitmap if bitmap.IsOk() else None
        finally:
            wx.TheClipboard.Close()

    def on_continue_here(self, _event=None, remote_control: str = "",
                         source: Optional[SessionInfo] = None):
        """Carry on a desktop app or terminal session (#158) in The Chat Place,
        as a copy (#189).
        ``remote_control`` "on" puts the copy on Remote Control from its
        first turn (#96). ``source``: the chat to copy, when it isn't the
        selected one (Express's R, #737)."""
        info = source if source is not None else self._selected_session()
        if (info is not None and (info.provider != "claude" or info.source == "kept")
                and not self._require_capability("fork", info)):
            return
        if info is None:
            self._feedback("No session selected.")
            return
        if info.is_own:
            self._feedback(f"{info.title} is already a Chat Place session; reply to it here.")
            return
        if info.provider in ('codex', 'codex-api'):
            if self._other_provider_said(info):
                return
            dialog = NewSessionDialog(self, info.cwd, continue_from=info.title,
                                      providers=("codex",), provider="codex", source_state=info.state,
                                      openai_key=self._has_api_key('codex-api'),
                                      load_models=self._load_codex_models, load_api_models=self._load_codex_api_models,
                                      load_rules=self._load_codex_rules, feedback=self._feedback)
            try:
                if dialog.ShowModal() != wx.ID_OK:
                    return
                _folder, title, _mode, message, model = dialog.values()
                effort = getattr(dialog, 'effort', lambda: '')()
                policy = getattr(dialog, 'codex_policy', lambda: {})()
                chat_options, more_folders = getattr(dialog, 'chat_options', _no_options)()
                route = getattr(dialog, "billing", lambda: "subscription")()
            finally:
                dialog.Destroy()
            options = {key: value for key, value in (('model', model), ('effort', effort)) if value}
            self._create_codex_owned(info.cwd, title, message, source=info, **options, **policy,
                                     provider='codex-api' if route == 'api' else 'codex',
                                     instructions=chat_options.instructions, extra_roots=more_folders)
            return
        if info.provider == "copilot":
            # A new Copilot chat with the conversation so far ahead of your
            # first message: Copilot can't copy a chat (#352).
            if not info.cwd or not os.path.isdir(info.cwd):
                wx.MessageBox(f"This chat's folder ({info.cwd or 'unknown'}) doesn't exist any "
                              "more, so it can't be continued here.", APP_NAME,
                              wx.OK | wx.ICON_WARNING, self)
                return
            dialog = NewSessionDialog(self, info.cwd, continue_from=info.title,
                                      providers=("copilot",), provider="copilot",
                                      source_state=info.state, feedback=self._feedback,
                                      copilot_models=self._copilot_models(),
                                      load_copilot_models=lambda done: self._codex_work(self._copilot_models, done))
            try:
                if dialog.ShowModal() != wx.ID_OK:
                    return
                _folder, title, _mode, message, model = dialog.values()
                # Agent or plan mode, held unsent until Copilot confirms it,
                # as for a new chat (#424).
                copilot_mode = dialog.copilot_mode()
            finally:
                dialog.Destroy()
            self._create_codex_owned(info.cwd, title, message, source=info, provider="copilot",
                                     model=model, copilot_mode=copilot_mode)
            return
        if info.provider == "muse":
            # A copy of the whole chat, Muse Code's tool calls included, made
            # with Muse Code's own fork; the original is never resumed or sent
            # to (#701). Its folder must still be there for the copy to work in.
            if not info.cwd or not os.path.isdir(info.cwd):
                wx.MessageBox(f"This chat's folder ({info.cwd or 'unknown'}) doesn't exist any "
                              "more, so it can't be continued here.", APP_NAME,
                              wx.OK | wx.ICON_WARNING, self)
                return
            dialog = NewSessionDialog(self, info.cwd, continue_from=info.title,
                                      providers=("muse",), provider="muse",
                                      source_state=info.state, feedback=self._feedback,
                                      load_muse_choices=self._load_muse_choices)
            try:
                if dialog.ShowModal() != wx.ID_OK:
                    return
                _folder, title, _mode, message, model = dialog.values()
                effort = dialog.effort()
                profile = dialog.muse_profile()
            finally:
                dialog.Destroy()
            self._create_muse_owned(info.cwd, title, message, model=model, effort=effort,
                                    profile=profile, source=info)
            return
        if info.cowork:
            # Its transcript is in the session's own Claude Code home, where
            # claude -p on this PC can't resume it (#91).
            wx.MessageBox("A Cowork session can't be continued here. Open it in Claude "
                          "to carry on there.", APP_NAME,
                          wx.OK | wx.ICON_INFORMATION, self)
            return
        if info.transcript_path() is None:
            wx.MessageBox("This session's conversation is no longer on disk, so there is "
                          "nothing to continue from.", APP_NAME, wx.OK | wx.ICON_INFORMATION,
                          self)
            return
        if not info.cwd or not os.path.isdir(info.cwd):
            wx.MessageBox(f"This session's folder ({info.cwd or 'unknown'}) doesn't exist "
                          "any more, so it can't be continued here.", APP_NAME,
                          wx.OK | wx.ICON_WARNING, self)
            return
        lookup = platform_paths.find_claude()
        if not lookup.path:
            wx.MessageBox(lookup.problem, APP_NAME, wx.OK | wx.ICON_ERROR, self)
            return
        dialog = NewSessionDialog(self, info.cwd, continue_from=info.title,
                                  load_chat_choices=self._load_chat_choices,
                                  load_claude_models=self._load_claude_models,
                                  feedback=self._feedback,
                                  api_key=self._has_api_key())  # Charge to (#658)
        try:
            if dialog.ShowModal() != wx.ID_OK:
                return
            _folder, title, mode, message, model = dialog.values()
            effort = dialog.effort()
            chat_options, more_folders = getattr(dialog, "chat_options", _no_options)()
            billing = getattr(dialog, "billing", lambda: "subscription")()
        finally:
            dialog.Destroy()
        if self._keep_for_files_going_back(info.cwd, message, "no copy was made."):
            return
        new_id = new_session_id()
        chrome = self._chrome_state(billing)
        try:
            command = build_fork_command(
                lookup.path, info.cli_session_id, new_id, title, mode, model,
                taken_ids={s.cli_session_id for s in self.store.all()}
                | set(self._snapshot.desktop_cli_ids),
                cowork_ids=self._snapshot.cowork_cli_ids, effort=effort,
                allowed_dirs=more_folders,
                options=dataclasses.replace(chat_options, fresh=True), chrome=chrome)
        except (ResumeRefused, ValueError) as exc:
            # The dialog has gone, with the first message you typed in it.
            self._relay_kept(message, f"No copy was made: {exc} Your message wasn't sent.")
            return
        own = OwnSession(cli_session_id=new_id, title=title, cwd=info.cwd,
                         permission_mode=mode, started=False, model=model, effort=effort,
                         fork_source=info.cli_session_id, forked_from=info.title,
                         remote_control=remote_control,
                         # The copy carries the source's recorded system
                         # prompt (checked: instructions given to a fork were
                         # ignored), so it's made afresh: for its own options,
                         # and for what this chat can't do (#319), which the
                         # source's record may not have.
                         prompt_fresh=True, prompt_note=chrome,
                         disabled_mcp=list(self.speech.mcp_off_for_new_chats),
                         billing=billing,  # fixed from now on (#658)
                         **_options_fields(chat_options, more_folders))
        if not self._store_write(self.store.add, own):
            return
        if info.key in self.tool_activity:
            # Carried on here, it shows the tool calls you were following.
            try:
                self.tool_activity.add(own.to_info().key)
            except OSError:
                pass
        held, allow = self._first_message_held(own, message)
        if held:
            return  # said why: API credits (#658) or Fable (#722)
        self._start_turn(new_id, command, info.cwd, message, title,
                         allow_overage=allow)
        self.open_session(own.to_info())
        self.refresh_sessions()
        if remote_control == "on":
            self._feedback(f"{title} starts on Remote Control; it's said once it connects.")

    def on_api_keys(self):
        """Tools, API Keys (#658): the Claude API key and the spending limits."""
        from .api_keys_dialog import ApiKeysDialog
        # Said from the dialog's own window, so VoiceOver doesn't drop it
        # for coming from the window behind (#663), as Sounds does.
        dialog = ApiKeysDialog(self, speak=lambda text: self._feedback(text, window=dialog))
        self._modal(dialog)
        # The key or the total may have changed: what's shown follows.
        self._api_totals_cache = None
        self._update_status_api()

    # -- Continue on API Credits (#658) -----------------------------------------

    def _continue_on_api_problem(self, info: Optional[SessionInfo]) -> str:
        """Why Chat, Continue on API Credits can't be used on ``info``, or "".
        Like the app's other items it stays on the menu and says why."""
        if info is None:
            return "No session selected."
        if info.provider == "muse":
            # Not "can't use API credits": Muse Code bills a stored API key
            # ahead of its sign-in, which is why each send checks first and
            # refuses one (#701). Say what this command is, and what the chat
            # runs on, rather than suggest Claude's Continue Here.
            return (f"{info.title} is a Muse Code chat. Continue on API Credits is for Claude "
                    "chats. Muse Code chats send only on your Muse Code sign-in, and refuse to "
                    "send while Muse Code is set to use an API key.")
        if not info.is_own or info.provider != "claude":
            return (f"{info.title} isn't a Claude chat started in The Chat Place, so it can't "
                    "be continued on API credits. Continue Here makes a copy of a desktop or "
                    "terminal session, and it can be charged to API credits there.")
        own = self.store.get(info.cli_session_id)
        if own is None:
            return f"Couldn't find {info.title} in The Chat Place's sessions."
        if own.billing == "api":
            return f"{info.title} is already on API credits."
        if not self._has_api_key():
            return "There's no Claude API key. Add one with Tools, API Keys, then try again."
        if not self._session_exists(own):
            return (f"{info.title} has no conversation yet to carry on from. Start a new chat on "
                    "API credits with File, New Session instead.")
        if not own.cwd or not os.path.isdir(own.cwd):
            return (f"{info.title}'s folder ({own.cwd or 'unknown'}) doesn't exist any more, so "
                    "a new chat can't be started in it.")
        return ""

    def _confirm_continue_on_api(self, title: str, topics: bool = False) -> bool:
        """The question before Continue on API Credits, Cancel focused (#658)."""
        dialog = wx.MessageDialog(
            self, f"This makes a new chat, charged to your Claude API key, that carries on "
            f"from {title}. Its first message sends the whole "
            f"{'current topic' if topics else 'conversation'} again, so it costs "
            "more than later ones. Claude.ai connectors aren't available on API credits.",
            "Continue on API Credits", wx.OK | wx.CANCEL | wx.CANCEL_DEFAULT | wx.ICON_QUESTION)
        dialog.SetOKCancelLabels("&Continue", "Cancel")
        try:
            return dialog.ShowModal() == wx.ID_OK
        finally:
            dialog.Destroy()

    def on_continue_on_api_credits(self):
        """Chat, Continue on API Credits: a new chat, charged to the API key,
        that carries on from a subscription chat of the app's own (#658). How
        a chat is charged never changes, so this is a copy, made as Continue
        Here's are (its first Send forks the whole conversation); the
        original is left as it was."""
        info = self._selected_session()
        if info is not None and info.provider in ('codex', 'codex-api'):
            if info.provider == 'codex-api':
                self._feedback('This chat is already charged to OpenAI API credits.')
                return
            if not self._has_api_key('codex-api'):
                self._feedback('Add an OpenAI key in Tools, API Keys first.')
                return
            if not info.cwd or not os.path.isdir(info.cwd):
                self._feedback(f"{info.title}'s folder ({info.cwd or 'unknown'}) doesn't exist any more, so a new chat can't be started in it.")
                return
            question = wx.MessageDialog(self,
                'Make a new chat charged to your OpenAI key? Its first message sends a text copy '
                'of this conversation. Costs are estimated and may be higher for that first message.',
                'Continue on API Credits', wx.OK | wx.CANCEL | wx.CANCEL_DEFAULT | wx.ICON_QUESTION)
            question.SetOKCancelLabels('&Continue', 'Cancel')
            try:
                if question.ShowModal() != wx.ID_OK:
                    return
            finally:
                question.Destroy()
            self._create_codex_owned(info.cwd, info.title + ' (continued)', '', source=info,
                                     provider='codex-api', model='gpt-5-nano')
            return
        problem = self._continue_on_api_problem(info)
        if problem:
            self._feedback(problem)
            return
        source = self.store.get(info.cli_session_id)
        if not (self._confirm_continue_on_api(info.title, topics=True) if info.topics
                else self._confirm_continue_on_api(info.title)):
            self._feedback("No new chat was made.")
            return
        self._continue_charged_to(info, source, "api", "API credits")

    def _continue_on_subscription_problem(self, info: Optional[SessionInfo]) -> str:
        """Why Chat, Continue on Subscription can't be used on ``info``, or ""."""
        if info is None:
            return "No session selected."
        if info.provider == "codex-api":
            return ("Continue on Subscription is for Claude chats on API credits. A Codex chat on "
                    "API credits can't be continued on your ChatGPT subscription yet.")
        own = (self.store.get(info.cli_session_id)
               if info.is_own and info.provider == "claude" else None)
        if own is None or own.billing != "api":
            return (f"{info.title} isn't on API credits, so there's nothing to change. Continue on "
                    "Subscription is for a Claude chat that's charged to your API key.")
        if not self._session_exists(own):
            return (f"{info.title} has no conversation yet to carry on from. Start a new chat on "
                    "your subscription with File, New Session instead.")
        if not own.cwd or not os.path.isdir(own.cwd):
            return (f"{info.title}'s folder ({own.cwd or 'unknown'}) doesn't exist any more, so "
                    "a new chat can't be started in it.")
        return ""

    def _continue_on_subscription_question(self, source: OwnSession) -> str:
        """What Continue on Subscription asks. The way back is taken when a
        plan has run out, so what a plan that hasn't reset would cost is part
        of it: only Fable's turns are stopped before usage credits (#722)."""
        text = (f"This makes a new chat, on your Claude subscription, that carries on from "
                f"{source.title}. Its first message sends the whole "
                f"{'current topic' if source.topics else 'conversation'} again, so it uses "
                "more of your plan's limits than later ones. ")
        if self._still_on_overage(self._limits):
            text += ("Your plan's last report said messages are being charged to usage credits, so "
                     "this one would be too until the limit resets.")
        else:
            text += ("If your plan's limit hasn't reset and usage credits are on in your Claude "
                     "account, it's charged to those.")
        on_plan = dataclasses.replace(source, billing="subscription")
        if self._fable_send_problem(on_plan, plan_only=True)[0]:
            text += (f"\n\nThe new chat keeps the model, {model_label(paused_family(source.model))}, "
                     "which isn't confirmed in your plan, so messages on it won't be sent. Choose "
                     "another with Chat, Chat Settings, "
                     "Change Model before you send.")
        return text

    def _confirm_continue_on_subscription(self, question: str) -> bool:
        """The question before Continue on Subscription, Cancel focused."""
        dialog = wx.MessageDialog(
            self, question, "Continue on Subscription",
            wx.OK | wx.CANCEL | wx.CANCEL_DEFAULT | wx.ICON_QUESTION)
        dialog.SetOKCancelLabels("&Continue", "Cancel")
        try:
            return dialog.ShowModal() == wx.ID_OK
        finally:
            dialog.Destroy()

    def on_continue_on_subscription(self):
        """Chat, Continue on Subscription (#707): the way back from API
        credits, once your plan has room again. A new chat, as Continue on
        API Credits makes, since how a chat is charged never changes."""
        info = self._selected_session()
        problem = self._continue_on_subscription_problem(info)
        if problem:
            self._feedback(problem)
            return
        source = self.store.get(info.cli_session_id)
        if not self._confirm_continue_on_subscription(
                self._continue_on_subscription_question(source)):
            self._feedback("No new chat was made.")
            return
        self._continue_charged_to(info, source, "subscription", "your Claude subscription")

    def _continue_charged_to(self, info: SessionInfo, source: OwnSession, billing: str,
                             spoken: str) -> None:
        """A new chat that carries on from ``source``, charged to ``billing``."""
        now = int(time.time() * 1000)
        # Named as Continue Here names a copy: the row and the window title
        # already say "API credits", so it isn't in the name too. Going there
        # and back numbers them, so no two chats have one name.
        name = re.sub(r" \(continued(?: \d+)?\)$", "", info.title)
        taken = {session.title for session in self.store.all()} | {info.title}
        title, count = f"{name} (continued)"[:MAX_TITLE], 2
        while title in taken and count < 100:
            title, count = f"{name[:MAX_TITLE - 16]} (continued {count})", count + 1
        own = OwnSession(cli_session_id=new_session_id(), title=title, cwd=source.cwd,
                         permission_mode=source.permission_mode, started=False,
                         # Fable is kept: on API credits it's charged like
                         # any model (#658), and back on a plan its sends have
                         # their own checks (_fable_send_problem).
                         model=source.model, effort=source.effort,
                         fork_source=source.cli_session_id, forked_from=info.title,
                         created_ms=now, last_activity_ms=now, billing=billing,
                         # The copy carries the source's recorded system
                         # prompt, so its Chat Options come with it (#468).
                         agent=source.agent, instructions=source.instructions,
                         # Made afresh, so the copy has #319's note too.
                         output_style=source.output_style, prompt_fresh=True,
                         disabled_mcp=list(source.disabled_mcp),
                         allowed_dirs=list(source.allowed_dirs),
                         allowed_dirs_at=dict(source.allowed_dirs_at))
        if not self._store_write(self.store.add, own):
            return
        if info.key in self.tool_activity:
            try:
                self.tool_activity.add(own.to_info().key)
            except OSError:
                pass
        self.open_session(own.to_info())
        self.refresh_sessions()
        self._reply_box_instead()
        self._feedback(f"Made {title}, on {spoken}. Type your message to carry on from "
                       f"{info.title}.")

    def on_send(self, _event=None, keep_focus: bool = False):
        """Send (Ctrl+Enter, the Send button). A Claude chat's send, and an
        agent conversation's, put the focus in the reply box, where
        Ctrl+Enter is pressed anyway; ``keep_focus`` (Alt+D from elsewhere in
        the window, #795) leaves it where it was, as the window's other
        button keys do. A Codex or Copilot chat's never moved it."""
        to_reply = (lambda: None) if keep_focus else self.reply_text.SetFocus
        info = self._open
        if info is not None and info.key in self._codex_deleting:
            self._feedback('This chat is being deleted. Wait for it to finish first.')
            return
        if info is not None and info.provider == AGENTS:
            message = self.reply_text.GetValue().strip()
            if not message:
                self._feedback("Type a message first.")
                return
            if self._agent_send_from_box(info, message):
                self.reply_text.SetValue("")
                self._codex_drafts.pop(info.key, None)
            to_reply()
            return
        if info is not None and info.provider in RUNTIME_PROVIDERS and self._can_edit(info):
            if self._still_preparing(info):
                self._feedback(f"This {provider_name(info.provider)} chat is still getting ready.")
                return
            message = self.reply_text.GetValue().strip()
            if info.provider in ('codex', 'codex-api') and self._handle_codex_command(info, message):
                if self.reply_text.GetValue().strip() == message:
                    self.reply_text.SetValue('')
                return
            if self._refuse_while_readying(info.key):
                # Ahead of /compact too, which would otherwise go first (#701).
                return
            if info.provider == "muse" and self._handle_muse_command(info, message):
                return  # /compact, done instead of sent (#701)
            if not message and not (info.provider in ('codex', 'codex-api', 'muse')
                                    and self._attachments.get(self._attachment_key(info))):
                self._feedback("Type a message first.")
                return
            record = self.store.get(info.cli_session_id, provider=info.provider)
            if record is not None:
                if self._files_going_back_in(getattr(record, 'cwd', '')):
                    # Here, before anything's cleared: refused later on, the
                    # attachments went and the box had a text path instead of
                    # the picture, so sending again gave Codex the path (#468).
                    self._feedback('Still putting files back in this folder. Send again in a moment.')
                    return
                typed = message
                if info.provider in ('codex', 'codex-api'):
                    try:
                        message = self._codex_message(info, message)
                    except (ValueError, OSError) as error:
                        self._feedback(str(error))  # too long, too many, or a file gone
                        return
                attached = list(self._attachments.get(self._attachment_key(info), []))
                self.reply_text.SetValue("")
                self._codex_drafts.pop(info.key, None)
                if info.provider in ('codex', 'codex-api', 'muse'):
                    # Cleared before it goes: a send refused gives them back.
                    self._clear_attachments(self._attachment_key(info))
                    getattr(self, '_codex_skills', {}).pop(info.key, None)
                if info.provider == 'muse' and attached:
                    self._send_muse_with_attachments(info, message, attached)
                    return
                self._send_codex_owned(record, message, attached=attached, typed=typed)
            return
        if info is not None and info.provider != "claude" and not self._require_capability("send", info):
            return
        if info is None or not info.is_own:
            return
        message = self.reply_text.GetValue().strip()
        session_id = info.cli_session_id
        attached = list(self._attachments.get(session_id, []))
        if not message and not attached:
            self._feedback("Type a message first.")
            to_reply()
            return
        aim = self._aim
        if (self._send_claude(info, message, attached) if aim is None else
                self._send_to_aim(info, aim, message, attached)):  # #780
            self.reply_text.SetValue("")
            for sent_to in (session_id, self._open.cli_session_id):  # another topic's now (#780)
                self._drafts.pop(sent_to, None)
        # Stay in the reply box; new messages arrive at the end of the list.
        to_reply()

    def _send_claude(self, info: SessionInfo, message: str, attached: List[str],
                     announce_send: bool = True) -> bool:
        """Send ``message`` (and ``attached``) into an own Claude chat, as
        Send does: a follow-up, queued, or a new turn. True once it's on its
        way, so the caller can clear what it came from; False when it stays
        with the caller (still stopping, or a problem shown). Send Reply to
        Another Chat (#248) uses it too, and agent conversations, which say
        what was sent themselves (``announce_send``)."""
        from ..providers.claude import check_kept_before_send
        check_kept_before_send(info, active=info.cli_session_id in self._runners)
        if not self._require_capability('send', info):
            return False

        session_id = info.cli_session_id
        if session_id in self._rewinding_files or self._files_going_back_in(info.cwd):
            # Rewind to Here is putting files back (#468): a turn now would
            # change them under it, or have its edits overwritten.
            self._feedback("Still putting the files back. Send again in a moment.")
            return False
        # A chat on API credits: a key is needed, and the first send this
        # run is confirmed (#658). Either way the message stays with you.
        problem = self._api_send_problem(session_id)
        if problem is not None:
            if problem:
                wx.MessageBox(problem, APP_NAME, wx.OK | wx.ICON_WARNING, self)
            else:
                self._feedback("Not sent.")
            return False
        runner = self._runners.get(session_id)
        if runner is not None and runner.cancelled:
            # Queuing behind a stopped turn would only bounce back when the
            # stop lands, so keep the text and say why.
            self._feedback("Still stopping. Send again in a moment.")
            return False
        allow_overage = False
        if runner is None or self._kept_open(runner):
            # A message that goes now, on Fable (#722): only on a plan that
            # includes it, and on usage credits only if you say so, asked
            # each time you press Send. An agent conversation's relay
            # (``announce_send`` off) isn't asked: it gets the reason. A
            # message queued now is checked when it goes.
            problem, allow_overage = self._fable_send_problem(self.store.get(session_id),
                                                              ask=announce_send)
            if problem is not None:
                if problem and announce_send:
                    wx.MessageBox(problem, APP_NAME, wx.OK | wx.ICON_WARNING, self)
                elif problem:
                    self._feedback(problem)
                else:
                    self._feedback("Not sent.")
                return False
        if runner is not None and self._kept_open(runner):
            # Claude has answered and is only waiting for background work
            # (#161), or for its checks for later (#749): the message goes in
            # now, as the next one, rather than waiting for work that may take
            # an hour. Claude Code keeps its timers.
            if allow_overage:
                runner.allow_overage = True  # you said yes for this one (#722)
            prompt, images = attachments.build(message, attached)
            if runner.send_follow_up(prompt, images):
                if attached:  # a relayed message leaves the chat's own attachments
                    self._clear_attachments(session_id)
                self._update_send_state()
                api = announce_send and self._api_notice_spoken(session_id)
                said = announce.sent_text(info.title, message, self.speech.announce,
                                          self.speech.announce_own, api=api)
                if images:
                    said += f" With {len(images)} image{'s' if len(images) != 1 else ''}."
                self._sound(sound_events.SENT, self._own_key(session_id),
                            on_its_own=not announce_send)
                # On API credits, said once the runner has written it (#663).
                self._say_or_hold_read_back(session_id, said, api, announce_send)
                return True  # on API credits, the runner's "api_sent" says so (#663)
            # Claude started on the finished work just now: queue it.
        if runner is not None:
            # Queue it rather than refuse: the turn's reply comes first, then
            # this goes. More while one waits joins it as one message.
            waiting = bool(self._queued.get(session_id))
            # Queued text carries attachments as @"path": images included.
            queued_text, _images = attachments.build(message, attached, images_inline=False)
            self._queued.setdefault(session_id, []).append(queued_text)
            if attached:
                self._clear_attachments(session_id)
            self._update_send_state()
            self._rebuild_chat_list()  # the queued message joins the list
            self._sound(sound_events.QUEUED, self._own_key(session_id),
                        on_its_own=not announce_send)
            # Only the newly added words are read back, not the whole queue.
            if announce_send:
                self._feedback(announce.queued_text(info.title, message, self.speech.announce,
                                                    self.speech.announce_own,
                                                    added=bool(waiting)))
            return True
        prompt, images = attachments.build(message, attached)
        problem = self._send_now(session_id, prompt, images=images, spoken=message,
                                 attached=attached, announce_send=announce_send,
                                 allow_overage=allow_overage)
        if problem:
            wx.MessageBox(problem, APP_NAME, wx.OK | wx.ICON_WARNING, self)
            return False
        if attached:
            self._clear_attachments(session_id)
        return True

    def _send_now(self, session_id: str, message: str, queued: bool = False,
                  images: Optional[List[dict]] = None, spoken: Optional[str] = None,
                  attached: Optional[List[str]] = None,
                  announce_send: bool = True, allow_overage: bool = False) -> Optional[str]:
        """Start a turn with ``message``. Returns why it can't, or None once
        sent; the caller decides how to say it (a dialog when Kelly pressed
        Send, speech for a queued message going out on its own).
        ``allow_overage``: you chose usage credits for this turn (#722)."""
        own = self.store.get(session_id)
        if session_id in self._rewinding_files or (own is not None
                                                   and self._files_going_back_in(own.cwd)):
            # Every way a turn starts into an existing chat (such as a
            # queued message) waits for Rewind to Here's files (#468). New
            # Session and Continue Here check before making their chat.
            return ("Retry from Here is still putting files back in this chat's folder. Send "
                    "again in a moment.")
        # Read fresh, not from the list's snapshot: up to 5 seconds old, it
        # still shows The Chat Place's own just-finished turn as busy.
        live = hub.load_live_status().get(session_id)
        if live is not None and live.status == "busy":
            return ("This session is running somewhere else right now, so "
                    "The Chat Place won't send into it.")
        lookup = platform_paths.find_claude()
        if not lookup.path:
            return lookup.problem
        exe = lookup.path
        own = self.store.get(session_id)
        if own is None:
            return "That session is no longer in The Chat Place's list."
        # A queued message going on its own still needs the key (#658); it
        # was confirmed when it was queued.
        problem = self._api_send_problem(session_id, ask=False)
        if problem:
            return problem
        if not allow_overage:
            # Nothing goes on Fable without the plan for it, or on usage
            # credits without your say (#722): Send asked already; a queued
            # message going on its own gets the reason.
            problem, _allow = self._fable_send_problem(own, ask=False)
            if problem:
                return problem
        chrome, own = self._chrome_for_turn(own)
        try:
            if self._session_exists(own):
                command = build_resume_command(
                    exe, own.cli_session_id, own.permission_mode,
                    own_ids={s.cli_session_id for s in self.store.all()},
                    desktop_ids=self._snapshot.desktop_cli_ids, model=own.model,
                    allowed_tools=own.allowed_tools, title=own.title, effort=own.effort,
                    allowed_dirs=own.allowed_dirs, options=own.chat_options(),
                    chrome=chrome)
            else:
                # The first turn never got as far as creating the session:
                # start it again rather than resume something that isn't there.
                if own.cli_session_id in self._snapshot.desktop_cli_ids:
                    raise ResumeRefused("That id belongs to a Claude desktop app session.")
                if own.fork_source:
                    # A copy of another session whose first turn didn't get
                    # going: copy it again.
                    # A branch (#468) is made this way on its first Send,
                    # cut where Rewind to Here or Branch from Here chose.
                    command = build_fork_command(exe, own.fork_source, own.cli_session_id,
                                                 own.title, own.permission_mode, own.model,
                                                 taken_ids=self._snapshot.desktop_cli_ids,
                                                 cowork_ids=self._snapshot.cowork_cli_ids,
                                                 effort=own.effort, resume_at=own.fork_at,
                                                 allowed_dirs=own.allowed_dirs,
                                                 options=own.chat_options(),
                                                 chrome=chrome)
                else:
                    command = build_new_command(exe, own.cli_session_id, own.title,
                                                own.permission_mode, own.model,
                                                allowed_tools=own.allowed_tools,
                                                effort=own.effort,
                                                allowed_dirs=own.allowed_dirs,
                                                options=own.chat_options(),
                                                chrome=chrome)
        except (ResumeRefused, ValueError) as exc:
            return str(exc)
        self._start_turn(own.cli_session_id, command, own.cwd, message, own.title,
                         queued=queued, images=images, spoken=spoken, attached=attached,
                         announce_send=announce_send, allow_overage=allow_overage)
        return None

    def _chrome_state(self, billing: str) -> str:
        """Whether a Claude chat charged this way gets Claude in Chrome
        (#319). Never on API credits: Claude Code keeps it off with an API
        key even when asked, so the chat is told why instead."""
        if billing == "api":
            return CHROME_API
        return CHROME_ON if self.speech.chrome_on() else CHROME_OFF

    def _chrome_for_turn(self, own: OwnSession) -> Tuple[str, OwnSession]:
        """The Claude in Chrome state for ``own``'s next turn, and the chat
        as it is after noting it. When it isn't what the chat's recorded
        system prompt was made with (Settings changed, or a chat from before
        #319, recorded without --chrome), the prompt is made afresh from now
        on: Claude Code would otherwise keep telling it Chrome isn't there.

        Only when Chrome itself comes or goes: a prompt made afresh stays so
        for the rest of the chat, and the notes for off and for API credits
        say near enough what a chat recorded before #319 was told (no
        Chrome), so those chats keep their recorded prompt."""
        state = self._chrome_state(own.billing)
        if own.prompt_note == state:
            return state, own
        changes = {"prompt_note": state}
        if (CHROME_ON in (state, own.prompt_note) and not own.prompt_fresh
                and self._session_exists(own)):
            changes["prompt_fresh"] = True
        if self._store_write(self.store.update, own.cli_session_id, **changes):
            own = self.store.get(own.cli_session_id) or own
        elif "prompt_fresh" in changes:
            # Not saved, but this turn still mustn't keep the old note.
            own = dataclasses.replace(own, **changes)
        return state, own

    def _session_exists(self, own: OwnSession) -> bool:
        if own.started:
            return True
        return platform_paths.transcript_path(own.cwd, own.cli_session_id) is not None

    def _start_turn(self, session_id: str, command, cwd: str, prompt: str, title: str,
                    queued: bool = False, images: Optional[List[dict]] = None,
                    spoken: Optional[str] = None, attached: Optional[List[str]] = None,
                    announce_send: bool = True, allow_overage: bool = False):
        """``spoken`` is what's read back (what you typed, without the
        attachment lines added to ``prompt``)."""
        holder = {"id": session_id}
        self._command_speech.pop(session_id, None)
        notices = self._compaction_notices.get(session_id)
        if notices:
            notices['stream'].clear()
            notices['reader'].clear()
            notices['notified'] = False

        def on_event(event: TurnEvent):
            wx.CallAfter(self._on_turn_event, holder, title, event)

        own = self.store.get(session_id)
        # Marked as The Chat Place's on claude.ai and in session lists (#118).
        remote = ({"name": remote_control_name(title), "reattach": own.bridge_session_id}
                  if own is not None and self._remote_control_on(own) else None)
        # The session tools (#165): /wrap and the like work here too.
        runner = TurnRunner(command, cwd, prompt, on_event, images=images,
                            remote_control=remote, task_list=self.speech.task_list,
                            mcp_config=self._session_tools_config(session_id),
                            # Tools turned off for this chat (#468).
                            disabled_mcp=list(own.disabled_mcp) if own is not None else [],
                            context_usage=True,  # for Usage and Context (#468)
                            # A suggested next message (#474), as Settings
                            # chose; the runner never asks on API credits.
                            # Not for a slash command or an agent conversation's
                            # turn, which never show one: a request for nothing.
                            suggestions=(self.speech.prompt_suggestions
                                         and not prompt.lstrip().startswith("/")
                                         and not self._agent_quiet("claude", session_id)),
                            allow_overage=allow_overage,  # this turn only (#722)
                            # Kept open for Claude's waits, up to Settings'
                            # limit (#749); never on API credits.
                            wait_slots=self._wait_slots,
                            # How long it stays online for Remote Control
                            # after each turn (#118), as Settings says.
                            # Read each time, so a change in Settings
                            # counts for a chat already online too.
                            online_seconds=(self._online_seconds if remote else 0),
                            # Charged as the chat was made to be (#658).
                            **self._billing_kwargs(session_id))
        # What came after the last reply is out of date once a turn starts.
        self._clear_suggestions(session_id)
        # What you typed and attached, to give back if the turn never starts.
        runner.typed = spoken if spoken is not None else prompt
        runner.attached = list(attached or [])
        self._runners[session_id] = runner
        self._denials[session_id] = []
        runner.start()
        self._update_send_state()
        api = announce_send and self._api_notice_spoken(session_id)
        said = announce.sent_text(title, spoken if spoken is not None else prompt,
                                  self.speech.announce, self.speech.announce_own,
                                  queued=queued, api=api)
        if images:
            said += f" With {len(images)} image{'s' if len(images) != 1 else ''}."
        self._sound(sound_events.SENT, self._own_key(session_id),
                    on_its_own=queued or not announce_send)
        # Every send on API credits says so, a queued one going too (#658),
        # once the runner has really written it: its "api_sent" (#663),
        # which says this read-back then, with "on API credits" in it.
        self._api_read_back.pop(session_id, None)
        self._say_or_hold_read_back(session_id, said, api, announce_send)
        self._api_cost_said.pop(session_id, None)
        self._store_write(self.store.update, session_id, state=IDLE, detail="",
                          last_activity_ms=int(time.time() * 1000))

    def _note_turn_text(self, session_id: str, event: TurnEvent) -> None:
        """Keep what Claude wrote since its last tool (#415). AskUserQuestion
        is a tool too, and its tool event comes before the question, so a
        tool only marks the text as finished: the next text starts again."""
        if event.kind in ("started", "finished", "failed"):
            self._turn_said.pop(session_id, None)
        elif event.kind in ("tool", "waiting", "steer_taken"):
            # So does a pause for background work, or a steered message.
            texts, _closed = self._turn_said.get(session_id, ([], False))
            self._turn_said[session_id] = (texts, True)
        elif event.kind == "text" and event.text.strip():
            texts, closed = self._turn_said.get(session_id, ([], False))
            self._turn_said[session_id] = (([] if closed else texts) + [event.text.strip()], False)

    def _on_turn_event(self, holder, title, event: TurnEvent):
        if self._gone():
            return
        session_id = holder["id"]
        self._note_turn_text(session_id, event)
        if event.kind == "started":
            reported = event.session_id
            if reported and reported != session_id and session_id in self._runners:
                # Claude chose a different id than the one we asked for.
                old_key = self._own_key(session_id)
                self._store_write(self.store.rename_id, session_id, reported)
                new_key = self._own_key(reported)
                # The same key for a chat with topics (#780). A failure costs it
                # its groups, its hiding or its tool activity, nothing else.
                for keyed in (self.groups, self.hidden, self.tool_activity):
                    try:
                        if new_key != old_key:
                            keyed.rename_key(old_key, new_key)
                    except OSError:
                        pass
                try:
                    self.favorites.rename_id(old_key, new_key, session_id, reported)
                except OSError:
                    pass  # its favorites lose it; nothing else does
                self._agent_rename_member("claude", session_id, reported)
                # This turn's session tools still name the old id (#165).
                self._session_tools_renamed = {**self._session_tools_renamed,
                                               session_id: reported}
                self._runners[reported] = self._runners.pop(session_id)
                self._denials[reported] = self._denials.pop(session_id, [])
                for per_session in (self._drafts, self._queued, self._steered, self._pending,
                                    self._said_problems):
                    if session_id in per_session:
                        per_session[reported] = per_session.pop(session_id)
                if session_id in self._api_confirmed:  # #658: asked once is once
                    self._api_confirmed.add(reported)
                if session_id in self._api_confirm_pending:
                    self._api_confirm_pending.add(reported)
                if session_id in self._api_cost_said:
                    self._api_cost_said[reported] = self._api_cost_said.pop(session_id)
                if session_id in self._api_read_back:
                    self._api_read_back[reported] = self._api_read_back.pop(session_id)
                # A "Sent on API credits" still owed is about the new id now.
                # (An aside's stays under the key its dialog forgets it by.)
                speaker.rename(session_id, reported)
                # Its spending and cost baseline go with it (#663), so Usage
                # doesn't list them under a chat no longer listed.
                self._rename_spend(session_id, reported)
                if ("claude", session_id) in self._aside_histories:
                    self._aside_histories[("claude", reported)] = self._aside_histories.pop(
                        ("claude", session_id))
                self._express_renamed(old_key, new_key, reported)  # (#824)
                if (self._open is not None and self._open.provider == "claude"
                        and self._open.cli_session_id == session_id):
                    self._open.cli_session_id = reported
                    self._open.key = new_key
                    renamed = self.store.get(reported)
                    if renamed is not None:
                        self._open.topics = renamed.to_info().topics
                    # The old reader points at the old id's transcript.
                    self._reader = None
                    self._open_generation += 1
                    self._chat_loaded = False
                holder["id"] = reported
                session_id = reported
            if not self._closing:
                self._check_model(session_id, title, (event.data or {}).get("model", ""))
            own = self.store.get(session_id)
            if own is not None and not own.started:
                self._store_write(self.store.update, session_id, started=True)
            if self._closing:
                return
            self._status(f"{title}: Claude is working.")
            self._say_mcp_problems(session_id, title, (event.data or {}).get("mcp_servers"))
            return
        if self._closing:
            # Quitting stopped this turn, and the sessions and speech are
            # already closed. How it ended is saved and nothing else happens:
            # a queued message would otherwise start a new turn on the way
            # out, when the quit question promised it wouldn't be sent (#545).
            if event.kind in ("finished", "failed"):
                self._save_turn_end_while_closing(session_id, event)
            return
        is_open_now = (self._open is not None and self._open.provider == "claude"
                       and self._open.cli_session_id == session_id)
        if event.kind == "suggestion":
            # After the result, before the turn ends (#474): offered once the
            # reply has been said, so it never comes first. Never in a chat
            # on API credits, whose turns don't ask: one that came anyway
            # (a variable of the user's own) would be an uncounted request.
            own = self.store.get(session_id)
            if own is None or own.billing != "api":
                self._suggestion_due[session_id] = event.text
            return
        if event.kind in ("text", "tool", "steer_taken"):
            # More work after a reply that came with a suggestion (a steered
            # message, Send Now, a follow-up): that suggestion was for the
            # reply before, not for what comes next (#709 review).
            self._suggestion_due.pop(session_id, None)
        if event.kind == "api_sent":
            # The runner wrote a message on API credits, after its account
            # check (#663): every way one goes in (Send, a queued message,
            # Steer, Send Now, a follow-up) is said here.
            self._api_message_sent(session_id, kind=(event.data or {}).get("kind", ""))
            return
        if self._live_turn_event(session_id, title, event, is_open_now):
            return  # retries, fallbacks, memories, mode and context (#468)
        if event.kind == "edited":
            self._sound(sound_events.FILE_CHANGED, self._own_key(session_id))
            # An agent conversation passes the files it edited on (phase 3).
            self._agent_tool_used("claude", session_id, (event.data or {}).get("file_path", ""))
            return
        if event.kind == "tool":
            if event.text not in FILE_EDIT_TOOLS:  # those sound when the edit has worked
                self._sound(sound_events.TOOL, self._own_key(session_id))
            self._status(f"{title}: Claude is using {event.text}.")
            if is_open_now and self._show_activity:
                self._queue_activity("tool", event.detail or event.text)
            return
        if event.kind == "text":
            self._command_speech_state(session_id)['assistant_text'] = True
            self._status(f"{title}: {announce.reply_sentence(event.text)}")
            if is_open_now and self._show_activity:
                self._queue_activity("text", event.text)
            return
        if event.kind == "limits" and event.data is not None:
            self._note_limits(session_id, event.data)
            warning = usage.limit_warning(event.data)
            key = ("limit", usage.limit_warning_key(event.data))
            if warning and key not in self._warned:
                self._warned.add(key)
                self._sound(sound_events.LIMIT)
                self._say(warning, about=session_id)  # from its turn (#663)
            return
        if event.kind == "remote_control":
            self._on_remote_control(session_id, title, event.data or {})
            return
        if event.kind == "compacted":
            post = (event.data or {}).get('post_tokens')
            self._compaction_tokens[session_id] = post if type(post) is int and post >= 0 else 0
            self._announce_compaction(session_id, title, event.text or "Conversation compacted.",
                                      'stream', (event.data or {}).get('message_key', ''))
            if is_open_now:
                self._update_status_context()
                self._refresh_chat()
            return
        if event.kind == "denied":
            self._denials.setdefault(session_id, []).append(event.text)
            self._status(f"{title}: permission denied, {event.text}")
            return
        if event.kind == "permission_cancelled":
            queue = self._pending.get(session_id, [])
            kept = [r for r in queue if r.request_id != event.text]
            if len(kept) != len(queue):
                if kept:
                    self._pending[session_id] = kept
                else:
                    self._pending.pop(session_id, None)
                self._status(f"{title}: answered elsewhere.")
                self._update_send_state()
                self.refresh_sessions()
            return
        if event.kind == "permission" and event.request is not None:
            if event.request.is_question:
                # What Claude wrote just before asking goes with the
                # question: often it's what the question is about (#415).
                event.request.said = "\n\n".join(self._turn_said.get(session_id, ([], False))[0])
            self._agent_member_asked("claude", session_id)
            if session_id not in self._runners:
                return  # the turn already ended; nothing is waiting
            queue = self._pending.setdefault(session_id, [])
            queue.append(event.request)
            if len(queue) == 1:
                self._sound(sound_events.NEEDS_YOU, self._own_key(session_id))
                # It settles a "Sent on API credits" (#663): Claude is
                # working on what went, and the notice after it would sound
                # as if the answer were charged.
                asked = answer_words(event.request.summary())
                self._say(f"{title} needs you. {asked}", about=session_id)
                self._notify(self._own_key(session_id), f"{title} needs you", asked,
                             needs_you=True)
            else:
                self._status(f"{title}: {len(queue)} things are waiting for you.")
            self._update_send_state()
            self.refresh_sessions()
            return
        if event.kind == "background":
            if is_open_now:
                self._update_send_state()  # what's still running
            return
        if event.kind == "waiting":
            self._answered_with_background(session_id, title, event, is_open_now)
            return
        if event.kind == "waits":
            # Claude set a timer or a watch (#749). The runner keeps the
            # list; what it means is said with the reply.
            return
        if event.kind == "offline":
            # Its place went to a chat with a check of Claude's (#118).
            self._status(f"{title} went offline for Remote Control, to keep a check Claude set "
                         "in another chat.")
            self.refresh_sessions()
            return
        if event.kind == "woke":
            # Claude Code started a turn by itself, for a check Claude set
            # (#749, Part 2): the chat is working again, and its answer is
            # said like any reply when it comes. Or a message sent to it
            # over Remote Control (#118), from claude.ai or the Claude app.
            # At work, whatever was taking it offline (#118): not idle.
            self._going_offline.discard(session_id)
            if (event.data or {}).get("source") == REMOTE_WAKE:
                self._status(f"{title}: a message came in over Remote Control.")
            else:
                self._status(f"{title}: Claude is doing a scheduled check.")
            if is_open_now:
                self._update_send_state()
            self.refresh_sessions()
            return
        if event.kind == "peer":
            # The message that started that turn is another chat's (#123),
            # not one sent over Remote Control: said as a message from
            # another chat is, with its sound. In the loaded chat the
            # messages list says it as the message arrives there, so here
            # it's only the status bar's.
            sender = str((event.data or {}).get("sender") or "") or "another session"
            if is_open_now:
                self._status(f"{title}: message from {sender}.")
            else:
                self._sound(sound_events.PEER, self._own_key(session_id))
                text = announce.peer_text(title, sender, event.text, self.speech.announce)
                if text:
                    self._say(text)
                else:
                    self._status(f"{title}: message from {sender}.")
            if is_open_now:
                self._update_send_state()
            return
        if event.kind == "steer_taken":
            data = event.data or {}
            self._steer_status(session_id, event.text, "taken in by Claude")
            said = announce.steer_taken_text(title, bool(data.get("late")))
            self._sound(sound_events.STEER_TAKEN, self._own_key(session_id), on_its_own=True)
            # Late, the reply Claude had just finished is said first: the
            # steered message's answer becomes the turn's (#238).
            reply = announce.reply_text(title, data.get("reply") or "", self.speech.announce)
            if reply:
                said = f"{reply} {said}"
            # Background news, so it doesn't cut off what's being read.
            self._say(said, interrupt=False, about=session_id)
            if is_open_now:
                self._update_send_state()
            return
        if event.kind in ("finished", "failed"):
            command_state = self._command_speech_state(session_id)
            active_runner = self._runners.get(session_id)
            prompt = getattr(active_runner, 'prompt', '')
            command_result = (isinstance(prompt, str) and prompt.lstrip().startswith('/')
                              and not command_state['assistant_text'])
            if command_result:
                event = dataclasses.replace(event, text=clean_command_output(event.text))
            signature = ' '.join(clean_command_output(event.text).split())
            duplicate_output = bool(signature) and signature in command_state['spoken']
            # On API credits, what the turn cost, however it ended (#663);
            # "" when nothing went, or Settings turned it off.
            cost = self._api_cost_words(event, session_id)
            # The first-send question counts only once a message went
            # (#663): its "api_sent" made it so; otherwise it's asked again.
            self._api_confirm_pending.discard(session_id)
            # A read-back held for a message that never went isn't said: the
            # turn's ending says what happened (#663).
            self._api_read_back.pop(session_id, None)
            # Nothing can be waiting once the turn is over.
            self._pending.pop(session_id, None)
            parser = getattr(self._runners.get(session_id), "parser", None)
            if parser is not None and getattr(parser, "context_window", 0):
                self._windows[session_id] = parser.context_window
                if self._reader is not None and self._reader.transcript.model:
                    self._model_windows[self._reader.transcript.model] = parser.context_window
            if parser is not None and parser.commands:
                self._commands[_folder_key(self._runners[session_id].cwd)] = \
                    usable_commands(parser.commands)
            if parser is not None and getattr(parser, "init_body", None):
                # Its agents and output styles too, for Chat Options (#468).
                self._remember_chat_choices(self._runners[session_id].cwd, parser.init_body)
                # And its models, for New Session (#843), by how it's charged.
                try:
                    self._remember_claude_models(
                        getattr(self._runners[session_id], "billing", "subscription"),
                        parser.init_body)
                except Exception:  # noqa: BLE001 - never at the cost of the reply
                    pass
            if is_open_now:
                # The reply is announced next; activity not yet spoken is
                # older news, and its last text is that same reply.
                self._clear_activity()
            # UI first, store writes after: a failed write must not leave the
            # session looking busy for good.
            runner = self._runners.pop(session_id, None)
            denials = event.denials or self._denials.pop(session_id, [])
            self._denials.pop(session_id, None)
            is_open = (self._open is not None and self._open.provider == "claude"
                       and self._open.cli_session_id == session_id)
            self._update_send_state()
            # Text to give back, oldest first: a first message that never
            # reached Claude, then anything queued behind it.
            unsent = []
            if (event.kind == "failed" and runner is not None
                    and (not runner.cancelled or self._unstarted_topic(session_id))
                    and (not runner.session_started
                         or getattr(runner, "stopped_before_answer", False))):
                typed = getattr(runner, "typed", runner.prompt)
                if typed:
                    unsent.append(typed)
                attached_back = getattr(runner, "attached", [])
                if attached_back:
                    # Images lived only in the turn: put them all back.
                    waiting_now = self._attachments.get(session_id, [])
                    self._attachments[session_id] = attached_back + [
                        p for p in waiting_now if p not in attached_back]
                    if is_open:
                        self._show_attachments()
            self._steers_ended(session_id)
            # Steered or sent with Send Now but never taken in (Stop, or the
            # turn ended first): it comes back rather than being lost (#238,
            # #663). Without Claude Code's echoes that's a guess, and said so.
            untaken = self._untaken_messages(runner)
            if untaken:
                unsent.extend(text for _kind, text in untaken)
                self._sound(sound_events.NOT_SENT, self._own_key(session_id), on_its_own=True)
                note = announce.untaken_text(title, [kind for kind, _text in untaken],
                                             sure=bool(getattr(runner, "untaken_sure",
                                                               getattr(runner, "echoes", True))))
                # Said after the turn's own ending ("…: stopped."), which
                # interrupts and would otherwise cut it
                # off; and the last announcement then, so Repeat brings it
                # back (#663 review 5).
                wx.CallAfter(self._say_untaken, note)
            queued = self._take_queued(session_id, sending=True)
            if queued and is_open:
                self._rebuild_chat_list()  # sent, or given back: no longer queued
            # A turn you stopped (#915): Stop, or Chat Options taking a
            # folder away, ended it, not a failure. Only the event a cancel
            # makes counts: a turn that ended some other way as Stop was
            # pressed (its reply, or an error) is said as it ended.
            stopped = runner is not None and runner.cancelled and is_stopped(event)
            state, detail = self._turn_end_state(session_id, event, denials, stopped=stopped)
            # A chat only kept open, idle, that went offline (its time was
            # up, Remote Control was turned off, Stop): nothing happened in
            # it, so it isn't unread, and its last activity is its reply's.
            self._going_offline.discard(session_id)
            idle_end = self._idle_end(event, denials)
            # When it was stopped, so a turn run elsewhere after it clears
            # the row's "stopped" (providers/claude.py).
            stopped_ms = int(time.time() * 1000) if detail == STOPPED_DETAIL else 0
            if idle_end or stopped:
                # Stopped, it stays where it was in the list (#915): you
                # were there, and nothing new needs you in it.
                self._store_write(self.store.update, session_id, state=state, detail=detail,
                                  stopped_ms=stopped_ms)
            else:
                self._store_write(self.store.update, session_id, state=state, detail=detail,
                                  unread=not is_open, stopped_ms=stopped_ms,
                                  last_activity_ms=int(time.time() * 1000))
            # What it cost, as its reply's last line (#692), before the chat
            # is read again below.
            self._keep_reply_cost(event, session_id)
            # Claude's timers and watches end with the process (#749): which
            # won't run is said once, after however the turn ended, and kept
            # after the reply it follows.
            lost = self._keep_lost_waits(session_id, event)
            if session_id in self._stop_said_waits:
                # Stop said which it ends as you pressed it (#749): kept
                # after the reply, but not said twice.
                self._stop_said_waits.discard(session_id)
                lost = ""
            options_stopped = session_id in self._options_stopped
            self._options_stopped.discard(session_id)
            lost_said = False
            self._note_worktree_move(session_id, title)
            # A check Claude set for later is said in the chat's own name,
            # even for an agent conversation's member (#749).
            # So is the answer to another chat's message (#123): the
            # conversation didn't ask for it, and wouldn't say it.
            quiet = (self._agent_quiet("claude", session_id)
                     and not (event.data or {}).get("woke")
                     and not (event.data or {}).get("peer"))
            if not idle_end:
                # Offline with no turn running: no turn's end to sound.
                self._sound_claude_turn_end(session_id, event, denials, runner, prompt,
                                            command_result, quiet, stopped=stopped)
            if not quiet:
                # No notice for what you stopped, or for a reply that came as
                # you pressed Stop; a failure that came then is still news
                # (#915).
                failed = event.kind == "failed" or event.is_error
                self._notify_turn_end(
                    session_id, title, event, denials, detail,
                    stopped=stopped or (runner is not None and runner.cancelled and not failed),
                    lost=lost)
            if quiet:
                pass  # the agent conversation says what happened (#248)
            elif command_result:
                if (prompt.lstrip().split(None, 1)[0] == '/compact'
                        and event.kind == 'finished' and not event.is_error
                        and event.text.casefold().startswith('compacted')):
                    if not self._compaction_notices.get(session_id, {}).get('notified', False):
                        self._announce_compaction(session_id, title, 'Conversation compacted.', 'stream')
                else:
                    self._announce_command_output(session_id, title, event.text,
                                                  failed=event.kind == 'failed' or event.is_error)
                if cost and cost != "nothing":
                    # A slash command on API credits can cost too (#663);
                    # one run by Claude Code itself costs nothing, and says
                    # nothing about it.
                    self._speak_announcement(cost_sentence(cost, title), interrupt=False,
                                             about=session_id)
            elif duplicate_output:
                if cost:
                    # The text was said already; what it cost wasn't (#663).
                    # Queued, so it doesn't cut off that text being read.
                    self._say_turn_end(f"{title} finished{announce.cost_after(cost)}.", cost,
                                       title, session_id, interrupt=False)
                else:
                    self._status(f"{title} finished.")
            elif options_stopped and runner is not None and runner.cancelled:
                # Stopped as a folder was taken away in Chat Options (#749):
                # not a failure, and queued behind the change's confirmation.
                spoken = f"{title} stopped for its new chat options."
                if lost:
                    spoken, lost_said = announce.then(spoken, lost), True
                self._say(spoken, interrupt=False, about=session_id)
            elif stopped:
                # You asked for it (#915): said as stopped, not failed, with
                # what it cost (#663).
                spoken = self._with_cost(announce.stopped_text(title), cost)
                if lost:
                    spoken, lost_said = announce.then(spoken, lost), True
                self._say_turn_end(spoken, cost, title, session_id)
            elif event.kind == "failed" or event.is_error:
                # A failure says what it cost too (#663).
                spoken = self._with_cost(
                    f"{title}: the turn failed. {self._turn_problem(session_id, event.text)}", cost)
                if lost:
                    spoken, lost_said = announce.then(spoken, lost), True
                self._say_turn_end(spoken, cost, title, session_id)
            else:
                # On API credits, what the reply cost (#658), unless
                # Settings turned that off. A check Claude set for later is
                # said as one (#749).
                woke = (event.data or {}).get("woke")
                text = announce.reply_text(title, event.text, self.speech.announce, cost=cost,
                                           woke=bool(woke) and woke != REMOTE_WAKE,
                                           remote=woke == REMOTE_WAKE)
                if denials and self.speech.enabled:
                    text = ((text or f"{title} finished{announce.cost_after(cost)}.")
                            + f" {detail}: " + "; ".join(denials))
                if text and lost:
                    text, lost_said = announce.then(text, lost), True
                if text:
                    # With its cost, the reply says the send was charged and
                    # settles a "Sent on API credits" still owed; without
                    # (Settings turned the cost off), it doesn't, so that is
                    # said once more after it if the reply cut it off (#663).
                    self._say(text, about=session_id if cost else "")
                elif idle_end:
                    # No turn finished: it went offline, said as it was taken
                    # offline, or (its place given to a check) as it went.
                    pass
                else:
                    reply = announce.reply_sentence(event.text) if event.text else ""
                    said = f"{title} finished{announce.cost_after(cost)}."
                    self._status(f"{said} {reply}".strip())
                    if cost:
                        # Silent, or nothing new to say but its cost: the
                        # cost is still said, as Settings asks (#663).
                        self._speak_announcement(said, interrupt=False, about=session_id)
            if lost and not lost_said:
                # The ending said nothing it could go with (a slash command's
                # output, an agent conversation's member, background work's
                # end with no new answer): said on its own, with the chat's
                # name, after whatever was. Once a turn, as with the reply.
                # An agent conversation says what its member did below, and
                # may interrupt to say it, so then it waits until after.
                if quiet:
                    wx.CallAfter(self._say_lost_waits, f"{title}: {lost}")
                else:
                    self._say(f"{title}: {lost}", interrupt=False)
            if (event.kind == "finished" and not event.is_error and not command_result
                    and not quiet and not queued and session_id not in self._runners
                    and not (event.data or {}).get("after_background")):
                if not self._offer_suggestion(session_id, title) and \
                        getattr(runner, "suggestions", False) is True:
                    self._say_suggestions_not_offered(session_id)
            else:
                self._suggestion_due.pop(session_id, None)
            # The turn is over: a "Sent on API credits" still owed for it
            # would be stale news now (speech.Speaker, #663).
            speaker.forget(session_id)
            self._api_totals_cache = None  # the total changed (#658)
            if is_open:
                self._update_status_api()
            if signature and signature not in command_state['spoken']:
                command_state['spoken'] = (command_state['spoken'] + [signature])[-32:]
            if is_open:
                self._changes_due = True
                self._refresh_chat()
            if queued:
                # After a failure the queued message goes back instead: what
                # it follows didn't happen. Before the list refresh, so the
                # list sees the new turn running.
                problem = "the turn before it failed"
                if event.kind != "failed" and not event.is_error:
                    problem = self._send_now(session_id, queued, queued=True)
                if problem:
                    unsent.append(queued)
                    self._drop_sent_queued(session_id, is_open)  # it never went
                    # Spoken, not a dialog: this send wasn't Kelly pressing a
                    # key, and he may be in another session or another app.
                    # Feedback queues behind the reply instead of cutting it
                    # off; Ctrl+Shift+R must still repeat it if a keypress
                    # silenced it.
                    self._sound(sound_events.NOT_SENT, self._own_key(session_id), on_its_own=True)
                    refused = (f"Your queued message for {title} wasn't sent: "
                               f"{problem.rstrip('.')}. It's back in the message box.")
                    self._feedback(refused)
                    self._last_announcement = refused
            if unsent and not self._agent_take_unsent("claude", session_id,
                                                      "\n\n".join(unsent)):
                self._give_back(session_id, "\n\n".join(unsent), is_open)
            if (event.kind == "failed" and runner is not None
                    and not getattr(runner, "session_started", True)):
                wx.CallAfter(self._undo_unstarted_topic, session_id)  # #780
            self._update_send_state()
            failed_turn = event.kind == "failed" or event.is_error
            if not failed_turn and getattr(self.store.get(session_id), "billing", "") != "api":
                self._sign_in_stopped = []  # it works, wherever you signed in
            try:
                self._agent_turn_ended(
                    "claude", session_id, event.text, failed_turn,
                    more_queued=session_id in self._runners,
                    queued_ours=self._agent_queued_is_ours("claude", session_id, [queued or ""]),
                    detail=(self._turn_problem(session_id, event.text) if failed_turn
                            else f"{detail}: " + "; ".join(denials) if denials else ""))
            finally:
                # Whatever happened there, a held-back reply sound isn't lost.
                self._agent_pay_reply_sound("claude", session_id)
            self.refresh_sessions()

    def _say_lost_waits(self, text: str) -> None:
        """Which of Claude's timers won't run, said after an agent
        conversation has said its member's turn (#749)."""
        if not self._gone():
            self._say(text, interrupt=False)

    def _say_untaken(self, note: str) -> None:
        """A message given back at a turn's end, said once the ending has
        been (see the call in the turn's end)."""
        self._feedback(note)
        self._last_announcement = note

    @staticmethod
    def _untaken_messages(runner) -> List[tuple]:
        """A finished runner's steers and Send Now messages not taken in, as
        (kind, text), oldest first (#238, #663); a runner without
        ``untaken`` lists its steers."""
        if runner is None:
            return []
        untaken = getattr(runner, "untaken", None)
        if callable(untaken):
            return list(untaken())
        return [("steer", text) for text in getattr(runner, "steering", ()) or ()]

    def _answered_with_background(self, session_id: str, title: str, event: TurnEvent,
                                  is_open: bool):
        """Claude answered and left work running in the background (#161).
        The turn stays open so the work can finish and Claude can carry on;
        the reply is said now, as a finished turn's is, with what's still
        running, and anything queued goes in now rather than after the work.

        Or kept open for the checks Claude set for later (#749, Part 2): the
        reply is said with what's next ("Scheduled check at 2:00 PM."), and
        any too far away to keep the chat open for, kept after the reply.
        Each answer Claude gives by itself meanwhile (a check's, a watch's)
        comes here too; a check's is said as one ("…, scheduled check: …")."""
        data = event.data or {}
        # A message sent over Remote Control (#118) is answered as a reply,
        # said as one: not a check Claude set.
        remote = data.get("woke") == REMOTE_WAKE
        woke = bool(data.get("woke")) and not remote
        if data.get("scheduled"):
            background = scheduled_waits.waiting_words(
                scheduled_waits.from_dicts(data.get("waits")), scheduled_waits.local_now())
            far = self._keep_lost_waits(session_id, event, field="far",
                                        start=scheduled_waits.far_start())
            background = announce.then(background, far) if far else background
            if far and (self._open is not None and self._open.provider == "claude"
                        and self._open.cli_session_id == session_id):
                self._refresh_chat()  # the line after the reply
        else:
            background = announce.background_text(data.get("tasks") or [])
        # What the answer cost so far, on API credits (#663); the turn's end
        # says only what came after.
        cost = self._api_cost_words(event, session_id, turn_over=False)
        if self._keep_reply_cost(event, session_id, turn_over=False) and (
                self._open is not None and self._open.provider == "claude"
                and self._open.cli_session_id == session_id):
            self._refresh_chat()  # the answer's cost line (#692)
        denials = event.denials or self._denials.get(session_id, [])
        self._denials[session_id] = []  # said now, not again at the turn's end
        quiet = self._agent_quiet("claude", session_id)
        key = self._own_key(session_id)
        if event.is_error:
            self._sound(sound_events.FAILED, key)
        elif denials:
            self._sound(sound_events.NEEDS_YOU, key)
        elif not (quiet and self._agent_owe_reply_sound("claude", session_id)):
            # The turn's end, later, has no new answer to sound (#161). In an agent
            # conversation, the conversation sounds it as it's handed on or waits (#248).
            self._sound_turn_end(key)
        try:
            self._agent_answered(
                "claude", session_id, event.text, event.is_error,
                detail=(self._turn_problem(session_id, event.text) if event.is_error else
                        f"{len(denials)} tool{'s were' if len(denials) != 1 else ' was'} refused: "
                        + "; ".join(denials) if denials else ""),
                more_queued=bool(self._queued.get(session_id)),
                queued_ours=self._agent_queued_is_ours("claude", session_id,
                                                       self._queued.get(session_id) or ()))
        finally:
            # Whatever happened there, a held-back reply sound isn't lost.
            self._agent_pay_reply_sound("claude", session_id)
        if event.is_error:
            self._said_problems[session_id] = announce.status_text(event.text or "error", 120)
        elif denials:
            count = len(denials)
            self._said_problems[session_id] = (
                f"{count} tool{'s were' if count != 1 else ' was'} refused")
        if is_open:
            self._clear_activity()
        self._store_write(self.store.update, session_id, unread=not is_open,
                          last_activity_ms=int(time.time() * 1000))
        if quiet and not (woke or remote or data.get("peer")):
            pass  # its conversation says it when the turn ends (#248)
        elif event.is_error:
            # A check Claude set for later is said in the member's name even
            # in an agent conversation, which isn't waiting for it (#749).
            self._notify(key, f"{title}: something failed",
                         f"{self._turn_problem(session_id, event.text)} {background}", needs_you=True)
            self._say_turn_end(self._with_cost(
                f"{title}: something failed. {self._turn_problem(session_id, event.text)}", cost)
                + f" {background}", cost, title, session_id)
        else:
            count = len(denials)
            detail = (f"{count} tool{'s were' if count != 1 else ' was'} refused"
                      if denials else "")
            if denials:
                self._notify(key, f"{title} needs you", f"{detail}: " + "; ".join(denials),
                             needs_you=True)
            else:
                heading = (f"{title}, {announce.SCHEDULED_CHECK}" if woke
                           else f"{title} {announce.REPLIED_REMOTE}" if remote
                           else f"{title} answered")
                self._notify(key, heading,
                             announce.then(event.text or "Claude answered.", background))
            text = announce.reply_text(title, event.text, self.speech.announce, cost=cost,
                                       woke=woke, remote=remote)
            if denials and self.speech.enabled:
                text = ((text or f"{title} answered{announce.cost_after(cost)}.")
                        + f" {detail}: " + "; ".join(denials))
            if text:
                # Settles a "Sent on API credits" only with its cost (#663).
                self._say(announce.then(text, background), about=session_id if cost else "")
            else:
                reply = announce.reply_sentence(event.text) if event.text else ""
                said = f"{title} answered{announce.cost_after(cost)}."
                self._status(f"{said} {reply} {background}".strip())
                if cost:
                    # Silent: the cost is still said, as Settings asks (#663).
                    self._speak_announcement(said, interrupt=False, about=session_id)
        queued = self._take_queued(session_id, sending=True)
        runner = self._runners.get(session_id)
        if queued:
            # A queued message going in on its own still needs the key and
            # room under the limits, on API credits, as at a turn's end
            # (#663); it was confirmed when it was queued. If it can't go,
            # it waits, and the turn's end gives it back saying why.
            problem = self._api_send_problem(session_id, ask=False)
            if problem is None and self._fable_send_problem(self.store.get(session_id),
                                                            ask=False)[0]:
                # Not on usage credits without asking (#722): it comes back at
                # the turn's end instead, saying why.
                problem = "usage credits"
            if problem is None and runner is not None and runner.send_follow_up(queued):
                self._sound(sound_events.QUEUED_SENT, key, on_its_own=True)
                self._feedback(f"Sent your queued message. {title} is working.")
            else:
                # Claude moved on already: it goes when the turn ends.
                self._queued.setdefault(session_id, []).insert(0, queued)
                self._drop_sent_queued(session_id, False)  # queued again, its row as before
            if is_open:
                self._rebuild_chat_list()
        if is_open:
            self._changes_due = True
            self._refresh_chat()
        self._update_send_state()
        self.refresh_sessions()

    def _note_worktree_move(self, session_id: str, title: str) -> None:
        """A Claude chat of yours that Claude moved into a worktree, or back
        out of one, during the turn (#561). Claude Code carries on there in
        later turns whatever folder it's resumed from (checked with a real
        claude -p run), so the chat's folder follows it, for the list,
        Changed Files and Rewind, and you hear where it went: the folder,
        the branch and, if git can tell, what the branch started from."""
        own = self.store.get(session_id)
        if own is None:
            return
        info, before = own.to_info(), own.cwd
        quiet = self._agent_quiet("claude", session_id)

        def work():
            path = info.transcript_path()
            moved = latest_relocation(path) if path is not None else ""
            if (not moved or os.path.normcase(os.path.normpath(moved))
                    == os.path.normcase(os.path.normpath(before)) or not os.path.isdir(moved)):
                return
            git = workplaces.find_git()
            repo = workplaces.repo_info(git, moved) if git else None
            branch = repo.branch if repo else ""
            start = workplaces.branch_start(git, repo) if repo and branch else ""
            wx.CallAfter(self._worktree_moved, session_id, title, before, moved, branch, start,
                         quiet)

        try:
            self._pool.submit(work)
        except RuntimeError:
            pass  # closing: the pool is shut

    def _worktree_moved(self, session_id, title, before, moved, branch, start, quiet=False):
        if self._gone() or self._closing:
            return
        own = self.store.get(session_id)
        if own is None or own.cwd != before:
            return  # changed again since, or gone
        if not self._store_write(self.store.update, session_id, cwd=moved):
            return
        name = os.path.basename(moved.rstrip("\\/"))
        inside = workplaces.WORKTREE_FOLDER_PATTERN.search(moved) is not None
        text = (f"{title} moved to worktree {name}" if inside
                else f"{title} moved back to {moved}")
        if branch:
            text += f", on branch {branch}"
            if start and inside:
                text += f", from {start}"
        if quiet:
            self._status(text + ".")  # the conversation says what happened (#248)
        else:
            self._say(text + ".", interrupt=False)  # news, after the reply
        self.refresh_sessions()

    def _turn_end_state(self, session_id: str, event: TurnEvent, denials,
                        stopped: bool = False) -> tuple:
        """The state and detail a chat is left in when its turn ends.
        ``stopped``: you stopped it (#915), so it's idle, "stopped", and not
        waiting on you. Quitting with a turn running isn't that: the chat
        says next time that it was stopped and needs you."""
        if stopped:
            # A problem Claude's answer already reported (refused tools, an
            # error) while background work kept the turn open (#161) still
            # needs you: Stop ended the work, not the problem.
            said_problem = self._said_problems.pop(session_id, "")
            return (NEEDS_YOU, said_problem) if said_problem else (IDLE, STOPPED_DETAIL)
        if event.kind == "failed" or event.is_error:
            state, detail = NEEDS_YOU, announce.status_text(event.text or "error", 120)
        elif denials:
            count = len(denials)
            state = NEEDS_YOU
            detail = f"{count} tool{'s were' if count != 1 else ' was'} refused"
        else:
            state, detail = IDLE, ""
        said_problem = self._said_problems.pop(session_id, "")
        if state == IDLE and said_problem:
            # Said when Claude answered; still needs you (#161).
            state, detail = NEEDS_YOU, said_problem
        return state, detail

    @staticmethod
    def _idle_end(event: TurnEvent, denials) -> bool:
        """A chat only kept open, idle, went offline (its time was up, its
        place went to a check, Remote Control was turned off, Stop, quit):
        no turn ended and nothing happened in it. Not when checks of
        Claude's ended with it: that's news, kept after its reply."""
        data = event.data or {}
        return (event.kind == "finished" and not event.is_error and not denials
                and bool(data.get("idle_end")) and not data.get("waits"))

    def _save_turn_end_while_closing(self, session_id: str, event: TurnEvent) -> None:
        """Save how a turn ended as the app quits (#545), so the chat keeps its
        place and state in the list next time. A failed write has nowhere to
        be said now."""
        self._runners.pop(session_id, None)
        denials = event.denials or self._denials.pop(session_id, [])
        state, detail = self._turn_end_state(session_id, event, denials)
        is_open = (self._open is not None and self._open.provider == "claude"
                   and self._open.cli_session_id == session_id)
        try:
            if self._idle_end(event, denials):
                # Only online as you quit: nothing happened in it, so it
                # isn't new or moved up next time.
                self.store.update(session_id, state=state, detail=detail)
            else:
                self.store.update(session_id, state=state, detail=detail, unread=not is_open,
                                  last_activity_ms=int(time.time() * 1000))
            # Quitting ends Claude's timers too (#749): nothing can be said
            # now, but the line after the reply is there next time.
            self._keep_lost_waits(session_id, event)
            self._agent_stopped_by_quit("claude", session_id)
            if self._unstarted_topic(session_id):  # nothing was ever said in it (#780)
                self.store.delete_topic(session_id, session_id)
        except (OSError, ValueError):
            pass

    def _take_queued(self, session_id: str, sending: bool = False) -> Optional[str]:
        """All of a session's queued messages, as the one message they're
        sent as, and the queue emptied. ``sending``: it's going to Claude now
        (a turn's end, or into the running turn), not back to you (Stop), so
        if you're on its row the row stays yours (``_sent_queued_row``)."""
        waiting = self._queued.pop(session_id, None)
        sent = self._sent_queued
        if sent is not None and sent[0] == session_id and sent[3] is None:
            # A row kept for an earlier one: its turn is over, so the chat
            # has it, or never will (it came back to you). It goes once a read
            # of the chat since has had its chance (_settle_sent_queued): a
            # short turn can end before the read that brings your message.
            sent[3] = self._history_reads
        if not waiting:
            return None
        text = "\n\n".join(waiting)
        info = self._open
        selected = self._chat_selected_key()
        if (sending and info is not None and info.provider == "claude"
                and info.cli_session_id == session_id and self._chat_loaded
                and selected is not None and selected.startswith(f"queued:{session_id}:")):
            # [session, text, your messages saying it now, the history read
            # its turn ended at (None while it runs)]
            self._sent_queued = [session_id, text, self._your_messages_saying(text), None]
        return text

    def _settle_sent_queued(self) -> None:
        """After a read of the chat: a kept row whose turn ended before the
        read before this one goes, if it's still there (#822). Two reads, as
        one may have started before the turn ended."""
        sent = self._sent_queued
        if sent is None or sent[3] is None or self._history_reads <= sent[3] + 1:
            return
        showing = f"sent:{sent[0]}" in self._chat_keys
        self._sent_queued = None
        if showing:
            self._rebuild_chat_list()

    def _drop_sent_queued(self, session_id: str, rebuild: bool) -> None:
        """The row kept for a queued message sent from it goes: it didn't go,
        or its turn is over. ``rebuild``: the list loses the row now, if it's
        this chat's (nothing else may rewrite the list for a while)."""
        if self._sent_queued is not None and self._sent_queued[0] == session_id:
            self._sent_queued = None
            info = self._open
            if (rebuild and info is not None and info.provider == "claude"
                    and info.cli_session_id == session_id):
                self._rebuild_chat_list()

    def _chat_selected_key(self) -> Optional[str]:
        """The key of the message you're on in the messages list."""
        message = self._chat_shown.get(self.chat_rows.selected_key)
        return message.key if message is not None else None

    def _sent_queued_row(self) -> List[ChatMessage]:
        """The queued message sent from the row you were on, as that row,
        until the chat has your message (#822). Without it, the row went as
        the message was sent, before the chat had it, and you were left on
        the reply above, still there once your message came in under it
        (0.6.7 bld01's acceptance test). Its key isn't a queued one: nothing
        acts on it as on a message still waiting. It goes once the chat has
        one more of your messages saying its text, as a steered row does."""
        sent, info = self._sent_queued, self._open
        if (sent is None or info is None or info.provider != "claude"
                or info.cli_session_id != sent[0] or self._your_messages_saying(sent[1]) > sent[2]):
            return []
        return [ChatMessage(QUEUED, sent[1], key=f"sent:{sent[0]}")]

    def _queued_rows(self) -> List[ChatMessage]:
        """The loaded session's queued messages, as rows after its messages."""
        info = self._open
        if info is not None and info.is_own and info.provider == "muse":
            return [ChatMessage(QUEUED, self._muse_row_text(item), key=f"queued:{info.key}:{i}")
                    for i, item in enumerate(self._muse_waiting(info.key))]
        if info is not None and info.is_own and info.provider in RUNTIME_PROVIDERS:
            state = self._codex_states.get(info.key)
            if state is None:
                return []
            # Allowed requests can number dozens a turn: they're shown with
            # tool activity, and listed in Lists, Approvals (#564). One that
            # wasn't allowed changed what the turn could do, so it's shown.
            from ..approvals import is_routine
            notices = [ChatMessage(PERMISSION_NOTICE, text, key=f"notice:{info.key}:{turn}:{identity}")
                       for turn, identity, text in getattr(state, 'permission_notices', ())
                       if turn == state.turn_id and (self._show_activity or not is_routine(identity, text))]
            return notices + self._steered_rows(info.key) + [
                self._queued_row(text, f"queued:{info.key}:{i}")
                for i, text in enumerate(state.queued)]
        if info is None or not info.is_own or info.provider != "claude":
            return []
        return self._steered_rows(info.cli_session_id) + self._sent_queued_row() + [
            ChatMessage(QUEUED, text, key=f"queued:{info.cli_session_id}:{i}")
            for i, text in enumerate(self._queued.get(info.cli_session_id, []))]

    @staticmethod
    def _queued_row(text: str, key: str) -> ChatMessage:
        """A queued Codex message; one going as a file (#625) reads as
        written, not as the short prompt that names the file."""
        written = codex_long_messages.original(text)
        if codex_long_messages.saved_path(text) is None:
            return ChatMessage(QUEUED, text, key=key)
        return ChatMessage(QUEUED, written if written is not None else text, key=key,
                           speaker="Queued, sent as a file")

    def _your_messages_saying(self, text: str) -> int:
        """How many of your messages in the loaded chat say ``text``."""
        text = text.strip()
        return sum(1 for m in self._chat_messages if m.kind == USER and m.text.strip() == text)

    def _steered_rows(self, key: str) -> List[ChatMessage]:
        """Steered messages as rows, readable like any other (#238, #239)."""
        return [ChatMessage(STEERING, text, key=f"steering:{key}:{i}", sender=where)
                for i, (text, where, *_rest) in enumerate(self._steered.get(key, ()))]

    def _drop_steers_in_history(self) -> bool:
        """A steered message's row goes once the loaded chat's history has
        it: one more of your messages with its text than when it was
        steered. Two steers saying the same go one at a time. Counted only
        after a successful history read, so a failed or unread history can't
        make one look missing."""
        key = self._open_steer_key()
        if key is None or not self._history_known:
            return False
        entries = self._steered.get(key)
        if not entries:
            return False
        kept, earlier, missing = [], {}, []
        for entry in entries:
            text = entry[0]
            ahead = earlier.get(text, 0)
            earlier[text] = ahead + 1
            # Only once it's known to be on its way (taken in, accepted):
            # the history can be catching up on an earlier message saying
            # the same thing.
            if self._steer_waiting(entry):
                kept.append(entry)
            elif self._your_messages_saying(text) - entry[2] > ahead:
                pass  # the history has it
            elif entry[3] is not None and self._history_reads > entry[3]:
                # Its turn is over and the history read since doesn't have
                # it: accepted, then stopped before it was used (#410).
                missing.append(text)
            else:
                kept.append(entry)
        if len(kept) == len(entries):
            return False
        if kept:
            self._steered[key] = kept
        else:
            self._steered.pop(key, None)
        if missing:
            self._restore_codex_text(key, missing)
            name = provider_name(self._open.provider)
            if len(missing) == 1:
                self._feedback(f"{name} accepted your steered message, but the turn ended and "
                               "the chat's history doesn't show it. It's back in the reply box: "
                               "check the history before sending it again.")
            else:
                self._feedback(f"{name} accepted {len(missing)} steered messages, but the turn "
                               "ended and the chat's history doesn't show them. They're back in "
                               "the reply box: check the history before sending them again.")
        return True

    def _steers_turn_over(self, key: str) -> None:
        """A runtime chat's turn is over (#239). A steer it accepted stays
        until the history is read again: there, or back to the reply box."""
        entries = self._steered.get(key)
        if not entries:
            return
        marked = False
        for entry in entries:
            if not self._steer_waiting(entry) and entry[3] is None:
                entry[3] = self._history_reads
                marked = True
        if marked and key == self._open_steer_key():
            self._refresh_chat()

    def _open_steer_key(self) -> Optional[str]:
        """The key the loaded chat's steered messages are kept under: as its
        queue's (Claude's session id, or a runtime chat's own key)."""
        info = self._open
        if info is None:
            return None
        return info.cli_session_id if info.provider == "claude" else info.key

    @staticmethod
    def _steer_waiting(entry: list) -> bool:
        return entry[1].startswith("waiting for")

    def _steers_changed(self, key: str) -> None:
        """Show the change, only in the chat it belongs to: another chat's
        list (or its "Loading messages…") must stay as it is."""
        if key == self._open_steer_key():
            # The history may have it already (read before this news came).
            self._drop_steers_in_history()
            self._rebuild_chat_list()

    def _steer_row(self, key: str, text: str, where: str) -> None:
        """Show a steered message at once, until its chat's history has it."""
        # Steering waits for the chat to load (on_steer), so this count is
        # of the history as it was before the message went.
        self._steered.setdefault(key, []).append(
            [text, where, self._your_messages_saying(text), None])
        self._steers_changed(key)

    def _steer_status(self, key: str, text: str, where: Optional[str]) -> None:
        """Say where a steered message is now, or (``where`` None) drop its
        row: it came back to you, or the history has it. With two saying the
        same, it's the one still waiting that moves on, or goes."""
        entries = self._steered.get(key, [])
        same = [e for e in entries if e[0] == text]
        entry = next((e for e in same if self._steer_waiting(e)), same[0] if same else None)
        if entry is not None:
            if where is None:
                entries.remove(entry)
            else:
                entry[1] = where
        if not entries:
            self._steered.pop(key, None)
        self._steers_changed(key)

    def _steers_ended(self, key: str) -> None:
        """The turn is over: its history shows what it took in, and any it
        didn't came back to you, so the rows go."""
        if self._steered.pop(key, None) is not None:
            self._steers_changed(key)

    def _selected_queued(self) -> Optional[int]:
        """Which queued message is selected in the messages list, if one is."""
        message = self._selected_message()
        if message is None or message.kind != QUEUED or not message.key.startswith("queued:"):
            return None  # not one, or one already sent (_sent_queued_row)
        return int(message.key.rsplit(":", 1)[1])

    def remove_queued(self):
        """Remove the selected queued message (Delete, or the context menu)."""
        info = self._open
        if info is not None and info.provider in ('codex', 'codex-api') and self._can_edit(info):
            self._take_codex_queued(info, editing=False)
            return
        if info is not None and info.provider == "muse" and self._can_edit(info):
            self._take_muse_queued(info, editing=False)
            return
        if info is not None and info.provider in RUNTIME_PROVIDERS and self._can_edit(info):
            self._feedback(f"Stop this {provider_name(info.provider)} turn to return its queued "
                           "messages for editing.")
            return
        if info is not None and info.provider != "claude" and not self._require_capability("send", info):
            return
        index = self._selected_queued()
        if index is None or info is None:
            return
        waiting = self._queued.get(info.cli_session_id, [])
        if not 0 <= index < len(waiting):
            return
        del waiting[index]
        if not waiting:
            self._queued.pop(info.cli_session_id, None)
        self._sound(sound_events.QUEUED_DELETED, info.key)
        self._rebuild_chat_list()  # you're on the one that takes its place
        self._update_send_state()
        self._feedback("Queued message removed. " + (
            f"{len(waiting)} still queued." if waiting else "Nothing is queued now."))

    def _history_unknown(self) -> bool:
        """True, and said, while the chat's history hasn't been read: a
        steered message's row is counted against it (#410). The text stays."""
        if self._history_known:
            return False
        if self._chat_loaded:
            # Loaded, but its history couldn't be read (or isn't there).
            self._feedback("This chat's history couldn't be read yet, so it can't be steered. "
                           "Try again in a moment, or "
                           f"{key_name('Ctrl+Enter')} queues your message for after the turn.")
        else:
            self._feedback("This chat is still loading. Steer again in a moment.")
        return True

    def _steer_muse_owned(self, info):
        """Steer for a Muse chat started here, from Muse's own state
        (_muse_runtime). Muse refuses a steer for a turn that has ended
        (expectedTurnId), so it never lands in the next one; refused or
        unconfirmed, the text comes back to the reply box, never resent."""
        if self._refuse_while_readying(info.key):
            return  # it would go ahead of the message being readied (#701)
        state = self._muse_runtime.get(info.cli_session_id, {}).get("state", "idle")
        if state not in ("running", "waiting", "cancelling", "submitting"):
            self.on_send()  # nothing running to steer (unknown: Send explains)
            return
        if state == "waiting":
            self._feedback("Muse Code is waiting for you: answer it first with "
                           f"{key_name(your_key('Ctrl+Shift+A'))}, or press "
                           f"{key_name('Ctrl+Enter')} to queue your message.")
            return
        if state != "running":
            self._feedback("Muse Code can't take a message while its turn is starting or "
                           "stopping. Send it once the turn has ended.")
            return
        message = self.reply_text.GetValue().strip()
        # A steer takes text only: files stay for your next message, said so
        # they aren't thought to have gone with it (#701).
        files = len(self._attachments.get(self._attachment_key(info), []))
        waiting = (f"{files} attachment{'s are' if files != 1 else ' is'} still waiting for "
                   "your next message.") if files else ""
        if not message:
            self._feedback("Type a message first." + (
                f" Files can't go into a running Muse Code turn: {waiting}" if files else ""))
            return
        record = self.store.get(info.cli_session_id, provider="muse")
        if record is None:
            self._feedback("That chat is no longer in The Chat Place's list.")
            return
        self.reply_text.SetValue("")
        self._codex_drafts.pop(info.key, None)

        def done(result, error):
            if error:
                self._restore_codex_text(info.key, (message,))
                self._sound(sound_events.NOT_SENT, info.key)
                reason = result or "Muse Code could not confirm your message."
                self._feedback(f"{reason} Your message is back in the reply box.")
            else:
                self._sound(sound_events.STEERED, info.key)
                self._feedback(announce.steered_text(record.title, message, self.speech.announce,
                                                     self.speech.announce_own, accepted=True)
                               + (f" Only your text went. {waiting}" if files else ""))
                self._poll_muse_owned(record)
            self._update_send_state()
        self._codex_work(lambda: self.sessions.owned_action("steer", record, message), done,
                         **muse_workers.workers(self, "muse"))

    def _can_steer(self, info: Optional[SessionInfo]) -> bool:
        """Whether this chat's provider can take a message into a running turn
        (#238, #239)."""
        if info is None or not info.is_own:
            return False
        try:
            return bool(getattr(self.sessions.capabilities(info), "steer", False))
        except ValueError:
            return False

    def on_steer(self):
        """Steer (Ctrl+Alt+Enter, #238, #239): send the reply box's message
        into the running turn without stopping it; the AI takes it in at its
        next step and carries on. With no turn running, it's a plain Send."""
        info = self._open
        if info is None or info.provider == AGENTS or not info.is_own:
            self.on_send()
            return
        if info.provider == "muse" and self._can_edit(info):
            self._steer_muse_owned(info)
            return
        if info.provider in RUNTIME_PROVIDERS and self._can_edit(info):
            state = self._codex_states.get(info.key)
            if state is None or state.outcome != 'inProgress':
                self.on_send()  # nothing running to steer
                return
            name = provider_name(info.provider)
            if not self._can_steer(info):
                self._feedback(f"{name} can't take a message during its turn. "
                               f"{key_name('Ctrl+Enter')} queues it for after.")
                return
            message = self.reply_text.GetValue().strip()
            if not message and not (info.provider in ('codex', 'codex-api') and self._attachments.get(self._attachment_key(info))):
                self._feedback("Type a message first.")
                return
            record = self.store.get(info.cli_session_id, provider=info.provider)
            if record is None:
                self._feedback("That chat is no longer in The Chat Place's list.")
                return
            if self._history_unknown():
                return
            if info.provider not in ('codex', 'codex-api'):
                self.reply_text.SetValue("")
                self._codex_drafts.pop(info.key, None)
                self._steer_codex_owned(record, message)
                return
            typed = message
            try:
                message = self._codex_message(info, message)
            except (ValueError, OSError) as error:
                self._feedback(str(error))
                return
            attached = list(self._attachments.get(self._attachment_key(info), []))
            self.reply_text.SetValue("")
            self._codex_drafts.pop(info.key, None)
            # Cleared before it goes, as for Send: a refusal gives them back.
            self._clear_attachments(self._attachment_key(info))
            getattr(self, '_codex_skills', {}).pop(info.key, None)
            self._steer_codex_owned(record, message, attached=attached, typed=typed)
            return
        if info.provider != "claude":
            self.on_send()
            return
        session_id = info.cli_session_id
        runner = self._runners.get(session_id)
        if runner is None or self._aim is not None:  # another topic's (#780): Send says
            self.on_send()
            return
        if runner.cancelled:
            self._feedback("Still stopping. Send again in a moment.")
            return
        message = self.reply_text.GetValue().strip()
        attached = list(self._attachments.get(session_id, []))
        if not message and not attached:
            self._feedback("Type a message first.")
            self.reply_text.SetFocus()
            return
        if self._history_unknown():
            return
        # Attachments go as @"path", as a queued message's do.
        text, _images = attachments.build(message, attached, images_inline=False)
        if not self._running_overage_ok(session_id, runner):
            return  # a turn allowed on usage credits took only its own message (#722)
        if not runner.steer(text):
            self._sound(sound_events.NOT_SENT, self._own_key(session_id))
            self._feedback(f"The turn has just ended. {key_name('Ctrl+Enter')} sends your "
                           "message.")
            return
        self.reply_text.SetValue("")
        self._drafts.pop(session_id, None)
        if attached:
            self._clear_attachments(session_id)
        self._steer_row(session_id, text, "waiting for Claude")
        self._update_send_state()
        self._sound(sound_events.STEERED, info.key)
        self._feedback(announce.steered_text(info.title, message, self.speech.announce,
                                             self.speech.announce_own))
        self.reply_text.SetFocus()  # on API credits, the runner's "api_sent" says so (#663)

    def steer_queued(self):
        """Steer the selected queued message (Ctrl+Alt+Enter on it, #238,
        #239): into the running turn now, without stopping it. It stays
        queued if the turn can't take it."""
        info = self._open
        if info is None:
            return
        if info.provider == "muse" and self._can_edit(info):
            self._steer_muse_queued(info)
            return
        runtime = info.provider in RUNTIME_PROVIDERS and self._can_edit(info)
        if not runtime and info.provider != "claude":
            self._require_capability("steer", info)  # says it isn't available
            return
        index = self._selected_queued()
        if index is None:
            return
        if runtime:
            if not self._can_steer(info):
                self._feedback(f"{provider_name(info.provider)} can't take a message during "
                               "its turn. It stays queued.")
                return
            state = self._codex_states.get(info.key)
            record = self.store.get(info.cli_session_id, provider=info.provider)
            if state is None or record is None or not 0 <= index < len(state.queued):
                return
            if self._history_unknown():
                return
            self._steer_codex_owned(record, state.queued[index], index=index)
            return
        runner = self._runners.get(info.cli_session_id)
        waiting = self._queued.get(info.cli_session_id, [])
        if not 0 <= index < len(waiting):
            return
        if runner is None:
            self._feedback("The turn has ended: the queued message goes next.")
            return
        text = waiting[index]
        if self._history_unknown():
            return
        if not self._running_overage_ok(info.cli_session_id, runner):
            return  # a turn allowed on usage credits took only its own message (#722)
        if not runner.steer(text):
            self._feedback("The turn is already ending: the message stays queued and goes "
                           "when it's done.")
            return
        del waiting[index]
        if not waiting:
            self._queued.pop(info.cli_session_id, None)
        self._steer_row(info.cli_session_id, text, "waiting for Claude")
        self._update_send_state()
        # It was read back when it was queued.
        self._sound(sound_events.STEERED, info.key)
        self._feedback(announce.steered_text(info.title, text, self.speech.announce, False))

    def send_queued_now(self):
        """Send the selected queued message now: Claude stops what it's doing
        and takes it straight away, in the same turn, as the desktop app's
        Send Now does."""
        info = self._open
        if info is not None and info.provider in ('codex', 'codex-api', 'muse') and self._can_edit(info):
            # Codex and Muse Code accept input at the next step, without interruption (#526).
            self.steer_queued()
            return
        if info is not None and info.provider in RUNTIME_PROVIDERS and self._can_edit(info):
            self._feedback(f"{provider_name(info.provider)} sends queued messages after its reply. "
                           "Stop returns them for editing.")
            return
        if info is not None and info.provider != "claude" and not self._require_capability("send", info):
            return
        index = self._selected_queued()
        if index is None or info is None:
            return
        runner = self._runners.get(info.cli_session_id)
        waiting = self._queued.get(info.cli_session_id, [])
        if runner is None or not 0 <= index < len(waiting):
            return
        text = waiting[index]
        if not self._running_overage_ok(info.cli_session_id, runner):
            return  # Fable on usage credits: asked as Send asks (#722)
        if self._kept_open(runner) and runner.send_follow_up(text):
            # Claude is idle, waiting on background work (#161) or for its
            # checks for later (#749): nothing to stop, so it simply goes as
            # the next message.
            del waiting[index]
            if not waiting:
                self._queued.pop(info.cli_session_id, None)
            self._rebuild_chat_list()
            self._update_send_state()
            self._sound(sound_events.SENT, info.key)
            self._feedback(f"Sent now to {info.title}.")
            return
        if not runner.send_now(text):
            self._feedback("The turn is already ending: the message stays queued and goes "
                           "when it's done.")
            return
        self._sound(sound_events.STEERED, info.key)
        del waiting[index]
        if not waiting:
            self._queued.pop(info.cli_session_id, None)
        self._rebuild_chat_list()
        self._update_send_state()
        self._feedback(f"Sent now. {info.title} is stopping what it was doing to answer it.")

    def edit_queued(self):
        """Take the selected queued message back into the reply box, to
        change it and send it again."""
        info = self._open
        if info is not None and info.provider in ('codex', 'codex-api') and self._can_edit(info):
            self._take_codex_queued(info, editing=True)
            return
        if info is not None and info.provider == "muse" and self._can_edit(info):
            self._take_muse_queued(info, editing=True)
            return
        if info is not None and info.provider in RUNTIME_PROVIDERS and self._can_edit(info):
            self._feedback(f"Stop this {provider_name(info.provider)} turn to return its queued "
                           "messages for editing.")
            return
        if info is not None and info.provider != "claude" and not self._require_capability("send", info):
            return
        index = self._selected_queued()
        if index is None or info is None:
            return
        waiting = self._queued.get(info.cli_session_id, [])
        if not 0 <= index < len(waiting):
            return
        text = waiting.pop(index)
        if not waiting:
            self._queued.pop(info.cli_session_id, None)
        self._rebuild_chat_list()
        self._give_back(info.cli_session_id, text, True)
        self._update_send_state()
        self.reply_text.SetFocus()
        self._feedback("Queued message back in the message box. Send queues it again, "
                       "after any others still queued.")

    def _give_back(self, session_id: str, message: str, is_open: bool):
        """Put ``message`` back in the session's reply box, before anything
        typed since (it was written first), so nothing is lost. The caret
        stays at the end, where Kelly was typing."""
        if is_open:
            typed = self._typed_text()
            if self._aim is not None and not typed.strip():
                self._set_aim(None)  # it was for the current topic (#780)
            elif self._aim is not None:
                wx.CallAfter(self._feedback, "Your message box also has what you wrote for topic "
                                             f"{self._aim.number}, and sends to that topic.")
            self.reply_text.SetValue(f"{message}\n\n{typed.lstrip()}" if typed.strip()
                                     else message)
            self.reply_text.SetInsertionPointEnd()
        else:
            typed = self._drafts.get(session_id, "")
            self._drafts[session_id] = (f"{message}\n\n{typed.lstrip()}" if typed.strip()
                                        else message)

    def on_stop(self, _event=None):
        """Stop (Ctrl+Period): the open chat's running turn, or in Express,
        that of the chat you're on, named as it's stopped."""
        info = self._command_chat()
        is_open = self._open is not None
        if info is not None and info.provider == AGENTS:
            self._agent_stop(info)
            return
        if info is not None and info.provider in RUNTIME_PROVIDERS and self._can_edit(info):
            self._stop_codex_owned(info, yours=True)
            return
        if self._not_run_here(info, "it can't be stopped here"):
            return
        if info is not None and info.provider != "claude" and not self._require_capability("send", info):
            return
        runner = self._runners.get(info.cli_session_id) if info else None
        if runner is None:
            self._feedback("Nothing is running." if is_open or info is None
                           else f"Nothing is running here in {info.title}.")
            return
        # Stop ends the process, and every check Claude set in it (#749):
        # said first, and not again when the turn ends. There's no stopping
        # one check alone: that would take a turn asking Claude to.
        # Every wait the turn's end would name, so not saying it then loses
        # nothing (read without the runner's lock: Stop must never wait).
        to_lose = getattr(runner, "waits_to_lose", None)
        try:
            losing = list(to_lose()) if callable(to_lose) else []
        except Exception:  # noqa: BLE001 - Stop must still stop
            losing = []
        ends = scheduled_waits.stop_words(losing, scheduled_waits.local_now())
        if ends:
            self._stop_said_waits.add(info.cli_session_id)
        # Only online for Remote Control (#118): no turn is running, so
        # there's none to stop. It goes offline, as when Remote Control is
        # turned off for it, and is said so; Remote Control stays on for its
        # next turn.
        # Stop first, then the words from what the runner found as it was
        # stopped (``idle_end``): a message waking the chat as Stop is
        # pressed is either a turn stopped, said as one, or came too late,
        # and what's said here and how the process ends always agree.
        online_only = self._online_only(runner)
        runner.cancel()
        offline = online_only and getattr(runner, "idle_end", False) is True
        stopping = (f"{info.title} is offline now." if offline
                    else "Stopping." if is_open else f"Stopping {info.title}.")
        if offline:
            self._going_offline.add(info.cli_session_id)
        queued = self._take_queued(info.cli_session_id)
        if queued:
            if is_open:
                self._rebuild_chat_list()
            self._give_back(info.cli_session_id, queued, is_open)
            self._update_send_state()
            self._feedback(announce.then(ends or stopping,
                                         "Your queued message is back in the message box."
                                         if is_open else
                                         "Your queued message is back in its message box."))
            return
        self._feedback(ends or stopping)
        if offline:
            # Its row now, once, as it stays: idle, without "online until".
            for each in self._snapshot.sessions:
                if each.key == info.key:
                    each.detail = ""
            info.detail = ""
            self._refresh_list_in_place()

    # ------------------------------------------------------- settings, about

    # ------------------------------------------------- views and groups (#31, #32)

    def _group_names(self) -> List[str]:
        """Every group: The Chat Place's own, then the desktop app's (#51). A
        desktop group with the name of one of ours (in any case) is the same
        group here."""
        names = list(self.groups.names())
        known = {n.casefold() for n in names}
        names += [n for n in self._snapshot.desktop_groups.names if n.casefold() not in known]
        return names

    def _current_filter(self) -> sf.SessionFilter:
        """The filter in effect (#548): the default until a view an older
        release saved has been made into one (see ``_filter`` in __init__)."""
        return self._filter if self._filter is not None else sf.DEFAULT

    def _set_filter(self, flt: sf.SessionFilter, by_you: bool = True) -> None:
        """Use ``flt`` from now on and remember it, without saying anything:
        ``_filter_said`` adds that it couldn't be saved, when it couldn't.
        ``by_you`` False: nothing's said of it, so the status bar says that."""
        self._filter = flt
        self.speech.session_filter = flt.to_json()
        try:
            self.speech.save()
            self._filter_unsaved = ""
        except OSError as exc:
            if by_you:
                self._filter_unsaved = not_kept(exc)
            else:
                self._status(f"Couldn't save which sessions to show: {save_problem(exc)}")

    def _filter_said(self, text: str) -> str:
        """What's said of the filter just set, and that it couldn't be saved."""
        unsaved, self._filter_unsaved = self._filter_unsaved, ""
        return f"{text.rstrip('.')}{unsaved}" if unsaved else text

    def _keep_filter_in(self, settings) -> None:
        """Put the filter in use into ``settings``, a copy a dialog (Settings,
        Sounds) made when it opened: snapshots keep arriving under a dialog,
        and one may have changed the filter since."""
        if self._filter is not None:
            settings.session_filter = self._filter.to_json()

    def _check_filter_groups(self, before: Optional[List[str]] = None,
                             renamed: Optional[dict] = None) -> None:
        """Keep the filter's groups in step with the groups there are (#548),
        at start-up and after Manage Groups: a renamed group stays ticked or
        cleared as it was. If no group that exists is ticked any more, the
        filter goes back to every group and the status bar says so once,
        rather than the list quietly showing nothing. ``before``: the groups
        there were before Manage Groups (none at start-up)."""
        if getattr(self.groups, "load_error", None):
            # groups.json can't be read: its groups look gone but aren't.
            return
        flt = self._current_filter()
        if renamed:
            flt = sf.rename_groups(flt, renamed)
        flt, reset = sf.drop_missing_groups(flt, self._group_names(), before)
        if flt != self._current_filter():
            self._set_filter(flt, by_you=False)
        if reset:
            self._status("The filter had no group left to show, so it shows every group again.")

    def _mark_rows(self, sessions: List[SessionInfo]) -> None:
        """Tell each session whether it's hidden or a favorite and which groups it's in,
        for its row and for the filter."""
        desktop = self._snapshot.desktop_groups.by_session
        for info in sessions:
            info.hidden = info.key in self.hidden
            info.favorite = self.favorites.has_chat(info)
            groups = list(self.groups.groups_of(info.key))
            if info.key in desktop:
                theirs = desktop[info.key]
                ours = self.groups.find(theirs)
                if (ours or theirs) not in groups:
                    groups.append(ours or theirs)
            info.groups = tuple(groups)

    def _filter_context(self) -> sf.Context:
        """Every chat, marked, and every group: what the filter's lists, its
        counts and what it says are made from."""
        sessions = list(self._snapshot.sessions)
        self._mark_rows(sessions)
        return sf.Context(sessions, self._group_names())

    def _in_current_view(self, sessions: List[SessionInfo]) -> List[SessionInfo]:
        """The sessions the list shows now, each told its groups for its row."""
        self._mark_rows(sessions)
        flt = self._current_filter()
        # One Codex is deleting has gone from here already (_delete_codex).
        shown = [s for s in sessions
                 if sf.matches(s, flt) and s.key not in self._codex_deleting]
        words = self._session_search.casefold().split()
        if words:
            shown = [s for s in shown
                     if all(w in self._filter_text(s) for w in words)]
        return shown

    @staticmethod
    def _filter_text(info: SessionInfo) -> str:
        """What Ctrl+F in the list searches: its title, folder and what it
        needs, whichever columns its row shows (#134), with "Cowork" for a
        Cowork session whose folder has another name (#91)."""
        kind = " Cowork" if info.cowork else " terminal" if info.is_terminal else ""
        return f"{info.title} {info.repo} {info.detail}{kind}".casefold()

    def _update_list_description(self, shown: int, without: Optional[str] = None):
        """The list's description says what the filter shows and what it
        leaves out (#548): "Codex, needs you, 3 of 369, 357 archived or hidden
        not shown"; "" when it shows every chat there is. The list's name stays
        its label, "Session list": what it shows is content, not its name.
        The description is read after the name and role, and it changes
        quietly: what's said when the filter changes is ``sf.said``, spoken
        once by whatever changed it. Before the first read of the chats, just
        what the filter is ("needs you"). ``without``: a session's key that's
        gone from the list but not yet from the last read (one just
        deleted)."""
        context = self._filter_context()
        if without is not None:
            context.sessions = [s for s in context.sessions if s.key != without]
        if self._first_snapshot and not context.sessions:
            # Before the first read, the desktop app's groups and the AIs and
            # types only chats name aren't known: a list with nothing known
            # ticked may have its ticked item among them, so it isn't named
            # ("nothing checked under Group" would be wrong) until then.
            flt = self._current_filter()
            for category in sf.CATEGORIES:
                if not sf.ticked(category, flt, context):
                    flt = flt.with_cleared(category.id, ())
            rest = sf.describe(flt, context)
        else:
            rest = sf.summary(self._current_filter(), context, shown,
                              matching=self._session_search)
        if rest != self.session_list_description:
            self.session_list_description = rest
            self.session_rows.set_description(rest)
        if not shown:
            # Set before the rows go: the list is about to be empty.
            self.session_rows.set_state(dataclasses.replace(
                self.session_rows.state, empty_text=self._empty_list_text(context)))

    def _empty_list_text(self, context: sf.Context) -> str:
        """What the list reads while it shows no chat (#204): when the filter
        is why, what it's showing and how to widen it."""
        flt = self._current_filter()
        if self._session_search:
            return f'No sessions matching "{self._session_search}"'
        if self._muse_only_filter():
            # Why none are listed, not mistaking failed discovery for none (#701).
            return self._muse_empty_view_message()
        what = sf.describe(flt, context)
        if not context.sessions or not what and not sf.left_out(context.sessions, flt):
            return "No sessions"
        what = what or "the filter"
        return (f"No chats match {what}. Filter Sessions "
                f"({key_name(your_key('Ctrl+Shift+V'))}) changes this; Clear Filter shows "
                "all but archived and hidden.")

    def on_filter_sessions(self):
        """View, Show Sessions, Filter Sessions (#548): choose what the list
        shows, then land on its first chat, told what it shows."""
        context = self._filter_context()
        shown = []

        def apply(chosen):
            # While the dialog is still up, so the rows, and the selection on
            # the first chat, are right when focus comes back to the list:
            # changed after, JAWS read an old chat (bld02).
            shown[:] = self._apply_filter(chosen)
            # The first chat, not Express's row above it (#737).
            self._select_session_row(next(
                (key for key in self._list_keys if key != EXPRESS_KEY), None))

        # Said from the dialog, which VoiceOver needs while it's in front
        # (as API Keys does); ``dialog`` is set by the time Reset says anything.
        dialog = SessionFilterDialog(self, self._current_filter(), context,
                                     say=lambda text: self._feedback(text, window=dialog),
                                     apply=apply)
        status_before = getattr(self, "_status_latest", "")
        try:
            chosen = dialog.result if dialog.ShowModal() == wx.ID_OK else None
            reset_then_cancelled = chosen is None and dialog._was_reset
        finally:
            dialog.Destroy()
        if chosen is None:
            # Cancel: the filter, and where you were, as they were; and the
            # status bar too, which Reset's words would otherwise still fill.
            if reset_then_cancelled:
                self._status(status_before)
            return
        self.session_list.SetFocus()
        self._feedback(self._filter_said(sf.said(chosen, context, len(shown))))

    def on_clear_filter(self):
        """View, Show Sessions, Clear Filter (#548): back to every chat that
        isn't archived or hidden, from wherever you are."""
        shown = self._apply_filter(sf.DEFAULT)
        self._find_all_waiting = None
        self._feedback(self._filter_said(
            sf.said(sf.DEFAULT, self._filter_context(), len(shown))))

    def _apply_filter(self, flt: sf.SessionFilter) -> List[SessionInfo]:
        """Show what ``flt`` lets through and remember it, without saying
        anything; the sessions now shown."""
        if flt != self._current_filter():
            self._find_all_waiting = None  # they were for the sessions listed before
        self._set_filter(flt)
        shown = self._in_current_view(list(self._snapshot.sessions))
        self._update_session_list(shown)
        return shown

    # ----------------------------------------------------------- search (#21)

    def on_find(self):
        """Ctrl+F: in the session list, show only sessions matching some text;
        anywhere else, find text in the loaded session's messages."""
        if wx.Window.FindFocus() is self.session_list:
            self._find_sessions()
        else:
            self._find_in_messages()

    def _ask_text(self, title: str, prompt: str, value: str,
                  on_ok: Optional[Callable[[str], None]] = None,
                  max_length: int = 0) -> Optional[str]:
        """The text typed, or None for Cancel. ``on_ok(text)``, if given, runs
        on OK while the dialog is still up, so what it changes behind is right
        when focus comes back there (Find Sessions, #548).

        A box that opens with text in it (the word you last looked for) has
        all of it selected, as Windows' own Find boxes do, so typing puts the
        new word in its place. On Windows a new text box with text in it is
        selected already, but loses that when it's resized: the dialog makes
        its box 300 pixels wide and then as wide as its prompt, and of the
        Find boxes only Find Sessions' prompt is wider than that (so are most
        of Rename Session's, and Send and Save as Prompt's). So Find in Messages and
        Find in All Sessions opened selected and Find Sessions didn't: "loop"
        typed there over "radar" made "loopradar" (0.6.7 bld12's acceptance
        test; measured in the test VM, where nothing changed the selection
        once the dialog was made). Selected here, after the dialog has laid
        itself out and before it's shown, so it's selected when focus arrives
        and nothing is done later that could select what you've typed."""
        dialog = wx.TextEntryDialog(self, prompt, title, value)
        box = next((c for c in dialog.GetChildren() if isinstance(c, wx.TextCtrl)), None)
        if max_length:
            dialog.SetMaxLength(max_length)
        if value and box is not None:
            box.SelectAll()
        if on_ok is not None:
            def ok(event):
                # From the box itself: wx's own OK handler, which copies the
                # box into GetValue's answer, hasn't run yet when this does.
                if box is not None:
                    typed = box.GetValue()
                else:
                    dialog.TransferDataFromWindow()
                    typed = dialog.GetValue()
                # First, so an error in on_ok can't keep the box open.
                event.Skip()
                on_ok(" ".join(typed.split()))
            dialog.Bind(wx.EVT_BUTTON, ok, id=wx.ID_OK)
        try:
            if dialog.ShowModal() != wx.ID_OK:
                return None
            return " ".join(dialog.GetValue().split())
        finally:
            dialog.Destroy()

    def _find_sessions(self):
        applied = {}

        def apply(text):
            # The rows changed while the dialog is still up, so they're right
            # when focus comes back to the list, as OK in Filter Sessions does.
            applied[text] = self._apply_session_search(text)

        text = self._ask_text("Find Sessions", "Show sessions whose title, folder or what they "
                              "need contains (empty shows them all):", self._session_search,
                              on_ok=apply)
        if text is None:
            self.session_list.SetFocus()
            return
        shown = applied[text] if text in applied else self._apply_session_search(text)
        self._said_session_search(text, shown)

    def _apply_session_search(self, text: str) -> List[SessionInfo]:
        """Show only the sessions matching ``text`` among those the filter
        shows, without saying anything; the sessions now shown."""
        self._session_search = text
        shown = self._in_current_view(list(self._snapshot.sessions))
        self._update_session_list(shown)
        return shown

    def _set_session_search(self, text: str):
        self._said_session_search(text, self._apply_session_search(text))

    def _said_session_search(self, text: str, shown: List[SessionInfo]):
        self.session_list.SetFocus()
        if not text:
            self._feedback("Showing "
                           + (f"all {len(shown)} sessions" if len(shown) != 1
                              else "the 1 session")
                           + " the filter shows.")
        elif shown:
            self._feedback(f'{len(shown)} session{"s" if len(shown) != 1 else ""} matching '
                           f'"{text}". Escape shows them all.')
        else:
            self._feedback(f'No sessions matching "{text}". Escape shows them all.')

    def _find_in_messages(self):
        if self._open is None:
            self._feedback(self._open_first("to find text in its messages", key_name(
                f"No session loaded. In the session list, {your_key('Ctrl+F')} finds sessions.")))
            return
        returning_to = wx.Window.FindFocus()
        text = self._ask_text("Find in Messages", "Find messages containing:", self._find_text)
        if not text:
            (returning_to or self.chat_list).SetFocus()
            return
        self._find_text = text
        self.find_again(True, starting=True)

    def on_find_all(self):
        """View, Find in All Sessions (Ctrl+Shift+S, #109): search every
        session the list shows (its filter and any Ctrl+F text)
        in the background, then list the messages found; Enter loads that
        session on that message. Pressed while searching, it stops; pressed
        when results are waiting, it shows them."""
        if self._find_all_busy:
            if not self._find_all_cancel:
                self._find_all_cancel = True
                self._stop_find_all_timer()
                self._feedback("Stopped searching.")
            else:
                self._feedback("Stopping. It ends after the session it's reading.")
            return
        waiting, self._find_all_waiting = self._find_all_waiting, None
        if waiting is not None and time.monotonic() - waiting[0] < FIND_ALL_KEEP_S:
            self._open_find_results(waiting[1])
            return
        returning_to = wx.Window.FindFocus()
        text = self._ask_text("Find in All Sessions",
                              "Find messages, in every session in the list, containing:",
                              self._find_all_text)
        if returning_to:
            returning_to.SetFocus()
        if not text:
            return
        self._find_all_text = text
        targets = []
        for key in self._list_keys:
            info = self._current_info(key)
            if info is not None:
                targets.append(Target(info.key, info.title, info.transcript_path,
                                      info.key in self.tool_activity,
                                      lambda session=info: self.sessions.read(session)))
        if not targets:
            self._feedback("No sessions in the list to search.")
            return
        self._find_all_busy = True
        self._find_all_cancel = False
        self._find_all_done = 0
        # Which search this is: a progress timer of an earlier one says nothing.
        self._find_all_run += 1
        run = self._find_all_run
        # Where you were: the results open there only if you still are.
        self._find_all_focus = returning_to
        count = len(targets)
        self._feedback(f'Searching {count} session{"s" if count != 1 else ""} for "{text}". '
                       f'{key_name(your_key("Ctrl+Shift+S"))} again stops.')
        self._stop_find_all_timer()
        self._find_all_timer = wx.CallLater(FIND_ALL_PROGRESS_MS, self._say_find_all_progress,
                                            run, count)

        def progress(done):
            self._find_all_done = done  # an int, read on the window's thread

        def work():
            try:
                results = search_sessions(
                    targets, text, progress=progress,
                    cancelled=lambda: self._closing or self._find_all_cancel)
            except Exception as exc:  # noqa: BLE001 - said, not raised
                wx.CallAfter(self._find_all_failed, exc)
                return
            wx.CallAfter(self._find_all_finished, results)
        # A thread of its own, not the pool's: a long search mustn't hold up
        # the snapshots and chat loads the pool's few threads are for.
        threading.Thread(target=work, name="find-all", daemon=True).start()

    def _stop_find_all_timer(self):
        if self._find_all_timer is not None:
            self._find_all_timer.Stop()
            self._find_all_timer = None

    def _say_find_all_progress(self, run: int, count: int):
        """A long search says how far it's got, now and then, so it isn't
        silent. Only the search running now: ``run`` is the one this timer
        was started for."""
        self._find_all_timer = None
        if (self._gone() or run != self._find_all_run or not self._find_all_busy
                or self._find_all_cancel):
            return
        self._feedback(f"Searched {self._find_all_done} of "
                       f"{announce.counted(count, 'session')}.")
        self._find_all_timer = wx.CallLater(FIND_ALL_PROGRESS_MS, self._say_find_all_progress,
                                            run, count)

    def _find_all_failed(self, exc):
        self._find_all_busy = False
        self._stop_find_all_timer()
        if not self._gone() and not self._find_all_cancel:
            self._say(f"Couldn't search the sessions: {exc}")

    def _find_all_finished(self, results):
        """The search ended. Its results open at once only if you're where
        you were when it began, with nothing else open; otherwise they're
        said and wait for Ctrl+Shift+S, so a list never jumps in front of
        what you've gone on to do."""
        self._find_all_busy = False
        self._stop_find_all_timer()
        if self._gone() or self._find_all_cancel:
            return
        if not results.matches:
            self._say(results.summary())
            return
        here = (self.IsActive() and self.IsEnabled() and not self._modal_open()
                and self._find_all_focus is not None
                and wx.Window.FindFocus() is self._find_all_focus)
        if here:
            self._open_find_results(results)
            return
        self._find_all_waiting = (time.monotonic(), results)
        self._say(f"{results.summary()} Press {key_name(your_key('Ctrl+Shift+S'))} to see them.")

    def _open_find_results(self, results):
        returning_to = wx.Window.FindFocus()
        dialog = FindResultsDialog(self, results, app_name=APP_NAME)
        try:
            dialog.ShowModal()
            chosen = dialog.chosen
        finally:
            dialog.Destroy()
        if chosen is None:
            if returning_to:
                returning_to.SetFocus()
            return
        self._go_to_match(chosen)

    def _go_to_match(self, match):
        """Load the session a Find in All Sessions result is in, on that
        message."""
        info = self._current_info(match.key)
        if info is None:
            self._feedback(f"{match.title} isn't in the session list any more.")
            return
        if self._open is not None and self._open.key == info.key and self._chat_loaded:
            self._select_match(match, loaded=False)
            return
        self._select_on_load = match
        self.open_session(info)

    def _select_match(self, match, loaded: bool) -> bool:
        """Select the message a result found, and say which it is (and, just
        loaded, which session)."""
        visible = self._visible_messages()
        index, message_key = self._match_place(match)
        row = self._row_of_message(index, message_key)
        where = f"Loaded {match.title}. " if loaded else ""
        if loaded:
            own_chat = self._agent_own_chat_sentence(self._open)  # as any load says (#885)
            where = (own_chat + " " if own_chat else "") + where
        if row is None or row >= len(self._chat_row_keys):
            count = sum(1 for m in visible if m.kind not in TAIL_KINDS and m.kind != TOPIC)
            if match.favorite is not None and index < 0:
                self._say_favorite_place(
                    f"{where}Your favorite message isn't in this chat any more. "
                    f"{FAVORITES_WHERE} still has it.")
                return False
            if match.favorite is not None:
                self._say_favorite_place(
                    f"{where}Your favorite message is hidden, as it's tool activity. "
                    f"{key_name(your_key('Ctrl+T'))} shows it.")
                return False
            self._feedback(f"{where}{count} message{('s' if count != 1 else '')}. The message found isn't in the list now; if it was a tool call, {key_name(your_key('Ctrl+T'))} shows them.")
            return False
        key = self._chat_row_keys[row]
        if not loaded and match.favorite is None:
            self.chat_rows.focus_on(key)
        elif self.chat_rows.selected_key != key:
            # Just loaded, the focus has come if it was to (_chat_arrived).
            # (Favorite Messages, open over the window, brings it as it closes.)
            self.chat_rows.update(self.chat_rows.rows, Landing.on(key))
        if match.favorite is not None:
            # Only where it is: the focus reads the message, and its chat's
            # name is the window's and the list's (#312).
            self._say_favorite_place((own_chat + " " if loaded and own_chat else "")
                                     + f"Message {row + 1} of {len(self._chat_row_keys)}.")
            return True
        self._feedback(f"{where}Message {row + 1} of {len(self._chat_row_keys)}: "
                       f"{self._message_rows.short_line(visible[row])}")
        return True

    def find_again(self, forward: bool = True, starting: bool = False):
        """F3 and Shift+F3: the next or previous message containing the text,
        searching the whole text of each message, going round from the other
        end (and saying so). A new search (``starting``) begins with the
        message you're on."""
        if not self._find_text:
            self._find_in_messages()
            return
        visible = self._visible_messages()
        keys = self._chat_keys
        # The rows the list shows, and only while they match the messages.
        if not keys or len(visible) < len(keys) or any(
                visible[i].key != key for i, key in enumerate(keys)):
            self._feedback("No messages to search.")
            return
        count = len(keys)
        words = self._find_text.casefold()
        current = self._chat_row()
        if not 0 <= current < count:
            # Nothing selected: start from the end you're searching from.
            current = -1 if forward else count
            starting = False
        step = 1 if forward else -1
        first = current if starting else current + step
        for offset in range(count):
            index = (first + step * offset) % count
            if words not in visible[index].full_text().casefold():
                continue
            if not starting and index == current:
                note = " It's the only message that matches."
            elif (forward and index < first) or (not forward and index > first):
                note = " Searched round from the other end."
            else:
                note = ""
            self.chat_rows.focus_on(self._chat_row_keys[index])
            # One stop: the first line in words can end in one already (a
            # heading's, #816).
            line = end_sentence(self._message_rows.short_line(visible[index]))
            self._feedback(f"Found in message {index + 1} of {count}: {line}{note}")
            return
        self._feedback(f'No message contains "{self._find_text}".')

    def _group_target(self) -> Optional[SessionInfo]:
        info = self._selected_session()
        if info is None:
            self._feedback("No session selected.")
        return info

    def _choose(self, title: str, prompt: str, choices: List[str],
                selection: Optional[int] = None, list_name: str = "",
                before_close=None) -> Optional[int]:
        """A standard single-choice list (``single_choice_dialog``). The chosen index, or None. ``list_name``: the
        list's own name, for a prompt that explains rather than labels.
        ``before_close(index)``: run on OK while the dialog is still up, for
        a change to the row you come back to: made after, its old text is
        read as the focus returns, and then the new (#920)."""
        # Over the dialog it was chosen from (Chat Permissions' Change, #329),
        # so closing it returns there rather than to the disabled window.
        dialog = single_choice_dialog(self._open_modal() or self, prompt, title, choices,
                                      list_name=list_name,
                                      # on the current choice, not the first
                                      selection=selection or 0)
        if before_close is not None:
            box = next(c for c in dialog.GetChildren() if isinstance(c, wx.ListBox))

            def chosen(event):
                # The list's row: the dialog takes its own answer from it after this.
                if box.GetSelection() != wx.NOT_FOUND:
                    before_close(box.GetSelection())
                event.Skip()  # on to the dialog, which closes
            dialog.Bind(wx.EVT_BUTTON, chosen, id=wx.ID_OK)
            box.Bind(wx.EVT_LISTBOX_DCLICK, chosen)
        try:
            if dialog.ShowModal() != wx.ID_OK:
                return None
            index = dialog.GetSelection()
            return None if index == wx.NOT_FOUND else index  # OK on no row chooses nothing
        finally:
            dialog.Destroy()

    def _ask_group_name(self, title: str, value: str = "") -> Optional[str]:
        dialog = wx.TextEntryDialog(self, "Group name:", title, value)
        try:
            if dialog.ShowModal() != wx.ID_OK:
                return None
            return dialog.GetValue()
        finally:
            dialog.Destroy()

    def on_add_to_group(self):
        info = self._group_target()
        if info is None:
            return
        names = self._group_names()
        current = set(info.groups) | set(self.groups.groups_of(info.key))
        choices = [f"{n} (already in it)" if n in current else n for n in names]
        choices.append("New group...")
        index = self._choose("Add to Group", f"Add {info.title} to:", choices)
        if index is None:
            return
        try:
            if index == len(names):
                name = self._ask_group_name("New Group")
                if name is None:
                    return
                name = self.groups.create(name)
            else:
                name = names[index]
                if name in current:
                    self._feedback(f"{info.title} is already in {name}.")
                    return
                if self.groups.find(name) is None:
                    # A desktop app group: The Chat Place keeps its own of the
                    # same name, so the two show as one.
                    name = self.groups.create(name)
                else:
                    name = self.groups.find(name)
            added = self.groups.add(name, info.key)
        except (ValueError, OSError) as exc:
            wx.MessageBox(str(exc), APP_NAME, wx.OK | wx.ICON_WARNING, self)
            return
        self._feedback(f"Added {info.title} to {name}." if added
                       else f"{info.title} is already in {name}.")
        self._refresh_list_in_place()

    def on_remove_from_group(self):
        info = self._group_target()
        if info is None:
            return
        names = self.groups.groups_of(info.key)
        if not names:
            desktop = self._snapshot.desktop_groups.by_session.get(info.key)
            self._feedback(
                f"{info.title} is in the desktop app's group {desktop}; change that in the "
                "desktop app." if desktop else f"{info.title} is not in any group.")
            return
        index = self._choose("Remove from Group", f"Remove {info.title} from:", names)
        if index is None:
            return
        try:
            self.groups.remove(names[index], info.key)
        except OSError as exc:
            wx.MessageBox(f"Couldn't save your groups: {save_problem(exc)}", APP_NAME,
                          wx.OK | wx.ICON_WARNING, self)
            return
        still = self._snapshot.desktop_groups.by_session.get(info.key)
        note = (f" It's still in the desktop app's group {still}."
                if still and still.casefold() == names[index].casefold() else "")
        self._feedback(f"Removed {info.title} from {names[index]}.{note}")
        self._refresh_list_in_place()

    def on_manage_groups(self):
        present = {s.key for s in self._snapshot.sessions}
        counts = {name: sum(1 for k in self.groups.members(name) if k in present)
                  for name in self.groups.names()}
        before = self._group_names()
        dialog = ManageGroupsDialog(self, self.groups, counts)
        try:
            dialog.ShowModal()
            renamed = dict(dialog.renamed)
        finally:
            dialog.Destroy()
        # A renamed group keeps its place in the filter; a deleted one leaves
        # it, and if it was the only one ticked, the filter shows every group.
        self._check_filter_groups(before=before, renamed=renamed)
        self._refresh_list_in_place()

    def _refresh_list_in_place(self, rewrite: bool = False, keep_order: Optional[bool] = None,
                               keep: str = "", put_back: tuple = (), land_on: str = ""):
        """The rows and the view again, from the sessions already read: their
        groups (or the columns, ``rewrite``) changed, not the sessions.
        ``keep_order`` None: if you're in the list. ``keep``: a chat whose row
        stays though the view leaves it out now, as a read keeps the one
        you're on: renamed, it may no longer match the find (#1004)."""
        if keep_order is None:
            keep_order = wx.Window.FindFocus() is self.session_list
        shown = self._in_current_view(list(self._snapshot.sessions))
        self._row_kept = bool(keep) and keep not in {s.key for s in shown}
        if self._row_kept:
            shown += [s for s in self._snapshot.sessions if s.key == keep]
        self._update_session_list(shown,
                                  keep_order=keep_order,
                                  rewrite=rewrite, put_back=put_back, land_on=land_on)

    def _session_list_left(self, event):
        """A chat the view leaves out now, kept because you were on it, goes
        as you leave the list for another control. Left to the next read, it
        was still there if you came back first (0.6.9 bld10). A dialog or
        another window isn't leaving: you come back to the row you were on."""
        event.Skip()
        if self._row_kept:
            wx.CallAfter(self._let_go_of_row)

    def _elsewhere_in_window(self) -> bool:
        """You're on another control of this window than the session list.
        Not so in a dialog or another window, from which you come back to
        the control you were on."""
        focus = wx.Window.FindFocus()
        return (focus is not None and focus is not self.session_list
                and wx.GetTopLevelParent(focus) is self)

    def _let_go_of_row(self):
        if not self._gone() and self._row_kept and self._elsewhere_in_window():
            self._refresh_list_in_place()

    def on_sort(self, order: str):
        """View, Sort Sessions: put the list in ``order`` now, keeping you on
        the same session, and remember the choice."""
        if order == self.speech.session_order:
            self._feedback(f"Sessions are already sorted {SORT_SPOKEN[order]}.")
            return
        self.speech.session_order = order
        self.sort_items[order].Check(True)
        spoken = f"Sessions sorted {SORT_SPOKEN[order]}."
        try:
            self.speech.save()
        except OSError as exc:
            spoken = spoken[:-1] + not_kept(exc)
        self.refresh_sessions(resort=True)
        if self._express_open and self.speech.express_order == EXPRESS_ORDER_LIST:
            # Express follows this order (#848): put it in order now, on the
            # same chat, as Sort Express does, even while you're in its list,
            # where a refresh holds the order still.
            self._express_fill(frozen=False)
        self._feedback(spoken)

    def on_session_columns(self):
        """View, Session List Columns (#134): choose which parts each session
        row reads and in what order; OK saves the choice and rewrites the rows
        at once, on the same session. While Express is open, Express's own
        columns (#737), unless you're in the session list (#820)."""
        # A menu doesn't take the focus from the control you were on.
        if self._express_open and wx.Window.FindFocus() is not self.session_list:
            self.on_express_columns()
            return
        selected = self._selected_session()
        sample = selected or _sample_session()
        if selected is not None and FIELD_LAST_MESSAGE not in self.speech.session_fields:
            # Not read while the column is off, so the preview reads this
            # one session's now. It's the one transcript read on this thread:
            # one file's end, usually its last 64 KB, once.
            sample = dataclasses.replace(selected, last_message=fill_last_message(selected))
        dialog = SessionColumnsDialog(self, self.speech.session_fields, sample, self._feedback)
        try:
            if dialog.ShowModal() != wx.ID_OK:
                return
            fields = dialog.fields()
        finally:
            dialog.Destroy()
        if fields == self.speech.session_fields:
            self._feedback("Session list columns unchanged.")
            return
        added_message = (FIELD_LAST_MESSAGE in fields
                         and FIELD_LAST_MESSAGE not in self.speech.session_fields)
        self.speech.session_fields = fields
        if added_message and selected is not None:
            # The row you're on has its message from the start, so it's
            # rewritten once, now, not again when the others' arrive.
            for info in self._snapshot.sessions:
                if info.key == selected.key:
                    info.last_message = sample.last_message
        self._refresh_list_in_place(rewrite=True)
        if added_message:
            # The transcripts' ends aren't read while the column is off:
            # read them now, so the rows say their last messages at once.
            self.refresh_sessions()
        elif FIELD_LAST_MESSAGE not in fields and not self.speech.express_enabled:
            forget_last_messages()  # nothing to keep them for (Express does, #737)
        names = ", ".join(field_short_name(f) for f in fields)
        try:
            self.speech.save()
        except OSError as exc:
            self._feedback(f"Session list columns changed to {names}{not_kept(exc, True)}")
            return
        self._feedback(f"Session list columns saved. Each session reads: {names}.")

    def on_message_columns(self):
        """View, Message List Columns: which parts each message's row reads
        (who said it, the message, a reply's cost, when it was sent) and in
        what order, with the session list's dialog. OK saves the choice and
        rewrites the rows at once; the selection stays on the same message."""
        selected = None if self._express_open else self._selected_message()
        # With no message to show, a made-up reply from the selected chat's
        # provider: shared text names the provider, not always Claude.
        session = self._selected_session()
        sample = selected or _sample_message(session.provider if session is not None else "")
        dialog = SessionColumnsDialog(
            self, self.speech.message_fields, sample, self._feedback,
            columns=MESSAGE_FIELDS, defaults=DEFAULT_MESSAGE_FIELDS,
            clean=clean_message_fields, title="Message List Columns",
            intro=("Each message in the messages list is read as one line. Choose what it "
                   "says, and in what order: remove Who if you don't need to hear who sent "
                   "each one, or put Cost first."),
            preview_label=("&Preview of the selected message's line:" if selected is not None
                           else "&Preview of a message's line:"),
            line=lambda message, fields: self._message_rows.words_with(message, fields),
            required=REQUIRED_MESSAGE_FIELDS)
        try:
            fields = dialog.fields() if dialog.ShowModal() == wx.ID_OK else None
        finally:
            dialog.Destroy()
        if fields is None or self._gone():
            return
        if fields == self.speech.message_fields:
            self._feedback("Message list columns unchanged.")
            return
        self.speech.message_fields = fields
        if not self._express_open and self._open is not None and self._chat_keys:
            # Every row reads differently: set at once and your place found,
            # as Settings does for whole messages, not rewritten one by one
            # (each a delete and insert a screen reader hears).
            self._rebuild_chat_list(rewrite=True)
        names = ", ".join(field_short_name(f, MESSAGE_FIELDS) for f in fields)
        try:
            self.speech.save()
        except OSError as exc:
            self._feedback(f"Message list columns changed to {names}{not_kept(exc, True)}")
            return
        self._feedback(f"Message list columns saved. Each message reads: {names}.")

    def _remove_recent_folder(self, folder: str) -> bool:
        """Delete on a recent folder in New Session (#215)."""
        try:
            self.recent_removed.remove(folder)
        except OSError as exc:
            self._feedback(f"Couldn't remove that folder from recent folders: "
                           f"{save_problem(exc)}")
            return False
        return True

    def _clear_recent_folders(self):
        """Settings, Clear Recent Folders (#215)."""
        try:
            self.recent_removed.clear()
        except OSError as exc:
            self._feedback(f"Couldn't clear recent folders: {save_problem(exc)}")
            return
        self._feedback("Recent folders cleared. A folder comes back when a session works "
                       "in it again.")

    def on_back_up_now(self):
        """File, Backup, Back Up Now (#433): one zip of every provider's history,
        memory and settings, and The Chat Place's own data, in a folder the
        user picks. Choosing it again while one runs offers to stop it."""
        running = getattr(self, "_backup_job", None)
        if running is not None:
            done, total = running["progress"]
            percent = f", {done * 100 // total}% done" if total else ""
            kind = ("A restore" if running.get("restore") else
                    "A scheduled backup" if running.get("scheduled") else "A backup")
            answer = ask_yes_no(f"{kind} is running{percent}. Stop it?", "Back Up Now", self)
            # It may have finished while the question was open.
            if answer and self._backup_job is running:
                running["cancel"] = True
                self._feedback("Stopping the restore." if running.get("restore")
                               else "Stopping the backup.")
            return
        state = backup.load_state()
        start = state.get("folder") or os.path.join(os.path.expanduser("~"), "Documents")
        dialog = wx.DirDialog(
            self, "Back up to which folder? Another drive or a cloud folder is best. "
                  "You can encrypt it next. " + backup.last_backup_text(state),
            defaultPath=start if os.path.isdir(start) else "",
            style=wx.DD_DEFAULT_STYLE | wx.DD_DIR_MUST_EXIST)
        try:
            if dialog.ShowModal() != wx.ID_OK:
                return
            folder = dialog.GetPath()
        finally:
            dialog.Destroy()
        passphrase = self._ask_new_passphrase()
        if passphrase is None:
            return
        job = {"cancel": False, "progress": (0, 0), "said": time.monotonic()}
        self._backup_job = job
        self._feedback("Backing up. This can take a few minutes, and the window stays usable. "
                       "Choose Back Up Now again to stop it.")

        def progress(done, total, _name):
            job["progress"] = (done, total)
            # The status bar every few seconds, not every file.
            now = time.monotonic()
            if total and now - job["said"] >= 3:
                job["said"] = now
                wx.CallAfter(self._backup_progress, done, total)

        def work():
            # Listing the files comes first and can take a while on a big
            # ~/.claude; the status bar says so rather than nothing.
            wx.CallAfter(self._backup_status, "Backing up: finding files.")
            try:
                result = backup.create(folder, progress=progress,
                                       cancelled=lambda: job["cancel"],
                                       passphrase=passphrase or None)
                backup.record(result)
                wx.CallAfter(self._backup_done, result, None)
            except Exception as exc:  # noqa: BLE001 - said, not raised
                wx.CallAfter(self._backup_done, None, exc)

        job["thread"] = threading.Thread(target=work, name="back-up", daemon=True)
        job["thread"].start()

    def on_backup_schedule(self):
        """File, Backup, Backup Schedule (#437): every day or week, to a folder,
        keeping so many."""
        state = backup.load_state()
        status = " ".join(t for t in (backup.last_backup_text(state),
                                      backup.failure_text(state)) if t)
        can_encrypt = platform_paths.backup_secret_available()
        has_passphrase = can_encrypt and platform_paths.has_backup_secret()
        dialog = BackupScheduleDialog(self, backup.load_schedule(state), status,
                                      can_encrypt=can_encrypt, has_passphrase=has_passphrase)
        try:
            if dialog.ShowModal() != wx.ID_OK:
                return
            schedule = dialog.value()
            passphrase = dialog.new_passphrase
        finally:
            dialog.Destroy()
        # The passphrase goes to the system's protected store first: a
        # schedule saved as encrypted with no passphrase would only fail.
        try:
            if schedule.encrypt and passphrase:
                platform_paths.save_backup_secret(passphrase)
            elif not schedule.encrypt and has_passphrase:
                platform_paths.delete_backup_secret()
        except OSError as exc:
            wx.MessageBox(f"Couldn't keep the passphrase: {save_problem(exc)}\n\n"
                          "The schedule wasn't changed.",
                          APP_NAME, wx.OK | wx.ICON_ERROR, self)
            return
        try:
            backup.save_schedule(schedule)
        except OSError as exc:
            wx.MessageBox(f"Couldn't save the backup schedule: {save_problem(exc)}", APP_NAME,
                          wx.OK | wx.ICON_ERROR, self)
            return
        if not schedule.on:
            self._feedback("Scheduled backups are off.")
            return
        every = "every day" if schedule.every == "daily" else "every week"
        locked = ", encrypted" if schedule.encrypt else ""
        self._feedback(f"Backing up {every}{locked} to {schedule.folder}, keeping {schedule.keep}.")
        self._run_scheduled_backup_if_due()

    def _run_scheduled_backup_if_due(self):
        """Start a scheduled backup in the background if one is due and no
        backup is running. Quiet: the status bar, then a word when it ends
        (a failure is said even with announcements off, once a day)."""
        if self._gone() or getattr(self, "_backup_job", None) is not None:
            return
        try:
            due = backup.schedule_due()
        except Exception:  # noqa: BLE001 - a bad backup.json must not break the timer
            return
        if not due:
            return
        job = {"cancel": False, "progress": (0, 0), "said": time.monotonic(),
               "scheduled": True}
        self._backup_job = job
        self._status("Scheduled backup: finding files.")

        def progress(done, total, _name):
            job["progress"] = (done, total)
            now = time.monotonic()
            if total and now - job["said"] >= 3:
                job["said"] = now
                wx.CallAfter(self._backup_status,
                             f"Scheduled backup: {done * 100 // total}% ({done} of {total} "
                             "files).")

        def work():
            try:
                result = backup.run_scheduled(cancelled=lambda: job["cancel"],
                                              progress=progress)
                wx.CallAfter(self._scheduled_backup_done, result, None)
            except Exception as exc:  # noqa: BLE001 - said, not raised
                wx.CallAfter(self._scheduled_backup_done, None, exc)

        job["thread"] = threading.Thread(target=work, name="scheduled-backup", daemon=True)
        job["thread"].start()

    def _scheduled_backup_done(self, result, error):
        self._backup_job = None
        if self._gone():
            return
        if isinstance(error, InterruptedError):
            self._status("Scheduled backup stopped. It will try again later.")
            return
        if error is not None:
            reason = str(error) or type(error).__name__
            # Said even with announcements off, at most once a day, but never
            # over what the screen reader is reading: it's background news.
            if backup.note_scheduled_failure(reason):
                self._say(f"The scheduled backup didn't work: {reason}", force=True,
                          interrupt=False)
            else:
                self._status(f"The scheduled backup didn't work: {reason}")
            return
        said = ("Scheduled backup finished." if result.complete
                else "Scheduled backup finished, incomplete; its manifest says what's missing.")
        # The file name and any notes (older ones removed, same disk) go to
        # the status bar to read back, not into speech.
        self._say(said, interrupt=False)
        self._status(" ".join([said, f"Saved as {result.path.name}.", *result.notes]))

    def _ask_passphrase(self, message: str, title: str,
                        name: str = "Passphrase") -> Optional[str]:
        """One passphrase from a password box, or None if cancelled. wx makes
        each line of the message its own label and the box takes the nearest
        one, so the box is named here (#441: with the question first, it was
        read as the warning line)."""
        dialog = wx.PasswordEntryDialog(self, message, title)
        for child in dialog.GetChildren():
            if isinstance(child, wx.TextCtrl):
                set_accessible_name(child, name)
        try:
            if dialog.ShowModal() != wx.ID_OK:
                return None
            return dialog.GetValue()
        finally:
            dialog.Destroy()

    def _ask_new_passphrase(self) -> Optional[str]:
        """Back Up Now's passphrase (#435): typed twice, never kept. "" means
        no encryption; None, cancelled."""
        while True:
            first = self._ask_passphrase(
                "If you forget the passphrase, the backup can't be opened, by you or anyone "
                "else.\nPassphrase to encrypt the backup, or leave it empty for no encryption:",
                "Back Up Now", "Passphrase, or empty for no encryption")
            if not first:
                return first
            again = self._ask_passphrase("Type the passphrase again:", "Back Up Now",
                                         "Passphrase again")
            if again is None:
                return None
            if again == first:
                return first
            wx.MessageBox("The two passphrases are different. Type it again.", "Back Up Now",
                          wx.OK | wx.ICON_WARNING, self)

    def _backup_progress(self, done: int, total: int):
        self._backup_status(f"Backing up: {done * 100 // total}% ({done} of {total} files).")

    def _backup_status(self, text: str):
        if self._gone() or getattr(self, "_backup_job", None) is None:
            return
        self._status(text)

    def _backup_done(self, result, error):
        self._backup_job = None
        if self._gone():
            return
        if isinstance(error, InterruptedError):
            self._feedback("Backup stopped. Nothing was saved.")
            return
        if error is not None:
            self._status("The backup didn't finish.")
            wx.MessageBox(f"Couldn't back up: {error}\n\nNothing was saved.", APP_NAME,
                          wx.OK | wx.ICON_ERROR, self)
            return
        # Said by the message box itself; the status bar keeps it to read back.
        self._status("Backup finished." if result.complete else "Backup finished, incomplete.")
        wx.MessageBox(backup.summary(result), "Back Up Now",
                      wx.OK | (wx.ICON_INFORMATION if result.complete else wx.ICON_WARNING),
                      self)

    def on_check_backup(self):
        """File, Backup, Check Backup (#433): read a backup back and compare every
        file with its manifest, so a copy on another drive can be trusted
        before it's needed."""
        start = backup.load_state().get("folder") or ""
        dialog = wx.FileDialog(self, "Check which backup?",
                               defaultDir=start if os.path.isdir(start) else "",
                               wildcard="Chat Place backups (*.zip)|*.zip|All files|*.*",
                               style=wx.FD_OPEN | wx.FD_FILE_MUST_EXIST)
        try:
            if dialog.ShowModal() != wx.ID_OK:
                return
            path = dialog.GetPath()
        finally:
            dialog.Destroy()
        self._check_backup(path, None)

    def _check_backup(self, path: str, passphrase: Optional[str]):
        self._feedback(f"Checking {os.path.basename(path)}.")

        def work():
            try:
                check = backup.verify(path, passphrase=passphrase)
            except Exception as exc:  # noqa: BLE001 - always answered, never silent
                check = backup.Check(ok=False, problems=[f"Couldn't check it: {exc}"])
            wx.CallAfter(self._check_done, path, check, passphrase)

        threading.Thread(target=work, name="check-backup", daemon=True).start()

    def _check_done(self, path, check, passphrase=None):
        if self._gone():
            return
        if check.needs_passphrase:
            # Encrypted (#435): ask, and check again; a wrong one asks again.
            message = (f"{os.path.basename(path)} is encrypted. Type its passphrase."
                       if passphrase is None else
                       "That passphrase is wrong. Type it again.")
            again = self._ask_passphrase(message, "Check Backup")
            if again:
                self._check_backup(path, again)
            else:
                self._status("Check Backup cancelled.")
            return
        self._status("The backup is good." if check.ok else "The backup has problems.")
        wx.MessageBox(backup.check_text(path, check), "Check Backup",
                      wx.OK | (wx.ICON_INFORMATION if check.ok else wx.ICON_ERROR), self)

    def on_restore_backup(self):
        """File, Backup, Restore from Backup (#436): every chat in a backup comes
        back as a read-only imported chat, after a question saying how many
        and from where. Nothing is written to any provider's folder."""
        if getattr(self, "_backup_job", None) is not None:
            self._feedback("A backup or restore is running. Wait for it to finish, or choose "
                           "Back Up Now to stop it.")
            return
        start = backup.load_state().get("folder") or ""
        dialog = wx.FileDialog(self, "Restore which backup?",
                               defaultDir=start if os.path.isdir(start) else "",
                               wildcard="Chat Place backups (*.zip)|*.zip|All files|*.*",
                               style=wx.FD_OPEN | wx.FD_FILE_MUST_EXIST)
        try:
            if dialog.ShowModal() != wx.ID_OK:
                return
            path = dialog.GetPath()
        finally:
            dialog.Destroy()
        # Held from here, through the check and any passphrase question, so a
        # scheduled backup or Back Up Now can't start beside it (#449 review).
        if getattr(self, "_backup_job", None) is not None:
            self._feedback("A backup started meanwhile. Restore when it has finished.")
            return
        self._backup_job = {"cancel": False, "progress": (0, 0), "said": time.monotonic(),
                            "restore": True}
        self._restore_check(path, None)

    def _restore_job(self):
        job = getattr(self, "_backup_job", None)
        return job if job is not None and job.get("restore") else None

    def _restore_stop(self, said: str):
        """The restore ends before reading anything: free the slot, say why."""
        self._backup_job = None
        self._feedback(said)

    def _restore_check(self, path: str, passphrase: Optional[str]):
        """Check the backup first, asking for its passphrase if it has one,
        as Check Backup does: nothing is read from a backup that's damaged."""
        self._feedback(f"Checking {os.path.basename(path)}.")
        job = self._restore_job()

        def work():
            try:
                check = backup.verify(path, passphrase=passphrase,
                                      cancelled=lambda: bool(job and job["cancel"]))
            except InterruptedError:
                check = None
            except Exception as exc:  # noqa: BLE001 - always answered
                check = backup.Check(ok=False, problems=[f"Couldn't check it: {exc}"])
            wx.CallAfter(self._restore_checked, path, check, passphrase)

        if job is not None:
            job["thread"] = threading.Thread(target=work, name="restore-check", daemon=True)
            job["thread"].start()
        else:
            threading.Thread(target=work, name="restore-check", daemon=True).start()

    def _restore_checked(self, path, check, passphrase):
        if self._gone():
            return
        job = self._restore_job()
        if job is None or job["cancel"] or check is None:
            self._restore_stop("Restore stopped. Nothing was restored.")
            return
        if check.needs_passphrase:
            message = (f"{os.path.basename(path)} is encrypted. Type its passphrase."
                       if passphrase is None else "That passphrase is wrong. Type it again.")
            again = self._ask_passphrase(message, "Restore from Backup")
            if again and not job["cancel"]:
                self._restore_check(path, again)
            else:
                self._restore_stop("Restore cancelled. Nothing was restored.")
            return
        if not check.ok:
            self._backup_job = None
            self._status("The backup can't be restored.")
            wx.MessageBox(backup.check_text(path, check) + "\n\nNothing was restored.",
                          "Restore from Backup", wx.OK | wx.ICON_ERROR, self)
            return
        self._restore_run(path, check.manifest, passphrase, job)

    def _ask_from_worker(self, ask, job=None):
        """Run ``ask`` on the window's thread and wait for its answer, so a
        worker can ask a question while it holds open what it's reading.
        None, without asking, if the window is closing or the job was
        stopped meanwhile: a question must never open over Quit's (#449)."""
        done, answer = threading.Event(), []

        def on_ui():
            try:
                stopped = job is not None and job.get("cancel")
                answer.append(None if (self._gone() or self._closing or stopped) else ask())
            finally:
                done.set()
        wx.CallAfter(on_ui)
        while not done.wait(0.5):
            if self._gone():
                return None
        return answer[0] if answer else None

    def _restore_run(self, path, manifest, passphrase, job):
        job["said"] = time.monotonic()
        self._feedback("Reading the backup's chats.")

        def confirm(plan, sessions):
            # Which chats (#450): all of them chosen to start with.
            def ask():
                dialog = RestoreChooserDialog(
                    self, imported_store.describe_plan(plan),
                    imported_store.chooser_rows(sessions),
                    say=lambda text: self._say(text, interrupt=True))
                try:
                    if dialog.ShowModal() != wx.ID_OK:
                        return None
                    return [sessions[i] for i in dialog.chosen_indexes()]
                finally:
                    dialog.Destroy()
            return self._ask_from_worker(ask, job)

        def progress(done, total, _title):
            job["progress"] = (done, total)
            job["importing"] = True
            now = time.monotonic()
            if total and now - job["said"] >= 2:
                job["said"] = now
                wx.CallAfter(self._backup_status,
                             f"Restoring: {done * 100 // total}% "
                             f"({done} of {announce.counted(total, 'chat')}).")

        def work():
            try:
                outcome = imported_store.restore_backup(
                    path, manifest, passphrase, confirm=confirm,
                    store=self._imported.store, cancelled=lambda: job["cancel"],
                    progress=progress)
                wx.CallAfter(self._restore_done, outcome, None, job)
            except Exception as exc:  # noqa: BLE001 - said, not raised
                wx.CallAfter(self._restore_done, None, exc, job)

        job["thread"] = threading.Thread(target=work, name="restore", daemon=True)
        job["thread"].start()

    def _restore_done(self, outcome, error, job):
        self._backup_job = None
        if self._gone():
            return
        if isinstance(error, InterruptedError):
            self._feedback("Restore stopped. Chats already restored stay, and restoring the "
                           "backup again finishes the rest." if job.get("importing")
                           else "Restore stopped. Nothing was restored.")
            self.refresh_sessions(resort=True)
            return
        if error is not None:
            self._status("The restore didn't finish.")
            wx.MessageBox(f"Couldn't restore the backup: {error}", "Restore from Backup",
                          wx.OK | wx.ICON_ERROR, self)
            return
        if outcome is None:
            self._feedback("Restore cancelled. Nothing was restored.")
            return
        self._apply_restored_metadata(outcome)
        self.refresh_sessions(resort=True)
        # A message box, as Back Up Now and Check Backup end with: the work ran
        # in the background with nothing taking focus, so finishing is said
        # by something that does. It reads itself; the status bar keeps it.
        summary = imported_store.restore_summary(outcome)
        self._status(summary)
        wx.MessageBox(summary, "Restore from Backup",
                      wx.OK | (wx.ICON_WARNING if outcome.counts.get("failed")
                               or not outcome.counts.get("added") and outcome.notes
                               else wx.ICON_INFORMATION), self)

    def _apply_restored_metadata(self, outcome):
        """The restored chats' groups, hidden state and favorites from the backup (#450, #312):
        a group of the same name is used, or made; this computer's own groups
        and hidden chats are otherwise untouched."""
        for key, names in (getattr(outcome, "groups", None) or {}).items():
            for name in names:
                try:
                    group = self.groups.find(name) or self.groups.create(name)
                    self.groups.add(group, key)
                except (OSError, ValueError):
                    continue   # groups off (damaged file) or a bad name: skipped
        hidden = []
        for key in getattr(outcome, "hidden", None) or []:
            try:
                self.hidden.hide(key)
            except (OSError, ValueError):
                continue
            hidden.append(key)
        if isinstance(getattr(outcome, "hidden", None), list):
            outcome.hidden[:] = hidden   # the summary says only what was hidden
        try:
            outcome.favorites_added = self.favorites.restore(  # #312
                getattr(outcome, "favorite_chats", None) or [],
                getattr(outcome, "favorite_messages", None) or [])
        except OSError:
            pass  # favorites off (damaged file) or not saved: none were added

    def _muse_git_settings_note(self, before) -> str:
        """What Settings' Muse Code git option needs, said after saving. The
        running Muse process keeps what it started with until the app restarts,
        so a restart is asked for only when the choice now differs from that."""
        started = getattr(self, "_muse_git_started", before.muse_git_openssl)
        openssl = self.speech.muse_git_openssl
        if openssl != before.muse_git_openssl and openssl != started:
            return (" Restart The Chat Place for Muse Code chats' git to "
                    + ("use OpenSSL." if openssl else "stop using OpenSSL."))
        return ""

    def on_settings(self, _event=None, page=None, focus=None):
        """Tools, Settings. ``page`` opens it on that tab (``SETTINGS_PAGES``),
        for the visual probe, and ``focus`` on that setting (an attribute of
        the dialog's, such as "agent_auto"); the menu and Ctrl+Comma open it
        on Speech."""
        previous_providers = (self.speech.includes_codex(), self.speech.copilot_enabled,
                              self.speech.muse_enabled)
        before = self.speech
        options = self._speech_options or default_options()
        dialog = SettingsDialog(self, self.speech, options,
                                clear_recent=self._clear_recent_folders, say=self._feedback,
                                page=page, focus=focus)
        try:
            if dialog.ShowModal() != wx.ID_OK:
                return
            self.speech = dialog.get_settings()
            # A filter changed while Settings was open (a link, the first
            # run's migration) stays: the dialog's copy is from before (#548).
            self._keep_filter_in(self.speech)
        finally:
            dialog.Destroy()
        if not self.speech.prompt_suggestions:
            self.drop_all_suggestions()  # off means none shown, from now (#474)
        if not self.speech.check_updates_at_start:
            # Turned off in the first seconds after starting: the check still
            # waiting doesn't run either.
            pending = getattr(self, "_startup_update_check", None)
            if pending is not None:
                pending.Stop()
        try:
            self.speech.save()
        except OSError as exc:
            wx.MessageBox("Your settings couldn't be saved, so they last until you close The Chat "
                          f"Place: {save_problem(exc)}", APP_NAME, wx.OK | wx.ICON_WARNING, self)
        else:
            self._feedback("Settings saved." + (
                " Restart The Chat Place to change which chats are listed."
                if previous_providers != (self.speech.includes_codex(), self.speech.copilot_enabled,
                                          self.speech.muse_enabled)
                else "") + self._muse_git_settings_note(before))
        self._express_settings_changed(before)  # Express on, off, or its count (#737)
        if (before.full_messages_in_list != self.speech.full_messages_in_list
                and self._open is not None and self._chat_keys):
            # Every row changes: set at once and your place found, as Show
            # Tool Activity does, not rewritten one by one.
            self._rebuild_chat_list(rewrite=True)
        # Chats kept online for Remote Control (#118): offline at once if
        # it's now off for them, and their time counted again from Settings.
        for session_id, runner in list(self._runners.items()):
            own = self.store.get(session_id)
            if own is not None and not self._remote_control_on(own):
                self._take_offline(session_id)
            elif callable(getattr(runner, "refresh_online", None)):
                # It takes the runner's lock: never on this thread (#663).
                threading.Thread(target=runner.refresh_online, daemon=True).start()
        # The Remote Control default shows in rows and the heading (#96).
        self.refresh_sessions()
        self._update_heading()

    # ------------------------------------------------------------- updates

    def check_for_updates(self, manual: bool = True):
        """Look for a newer release in the background.

        At start (``manual=False``) an available update is only announced,
        never asked about: a dialog popping up seconds after launch would take
        a keystroke meant for something else. "Up to date", "no releases yet"
        and errors go to the status bar. From Help, every outcome is spoken,
        even with announcements set to silent, because Kelly asked.
        """
        if self._update_busy:
            if manual:
                self._feedback("Already checking for updates.")
            return
        self._update_busy = True
        if manual:
            self._feedback("Checking for updates.")

        def work():
            result = self.updates.check(manual=manual)
            wx.CallAfter(self._on_update_result, result, manual)

        self._pool.submit(work)

    def _on_update_result(self, result: CheckResult, manual: bool):
        self._update_busy = False
        if self._gone():
            return
        text = result.describe()
        if result.status != AVAILABLE:
            # A failed check says nothing about whether the update found
            # before is still there, so Help and the status bar keep it.
            if result.status != FAILED:
                self.status_parts.set("update", "")
                self._set_update_available("")
            if manual:
                self._say(text, force=True)
            elif result.status == FAILED:
                self._status(text)
            return
        self.status_parts.set("update", f"Update available: {result.version}")
        self._set_update_available(result.version)
        item = self._update_item_spoken()
        if not manual:
            self._say(f"{text} Help, {item} installs it, or the Update "
                      "button on the status bar.")
            return
        scheduled = self._scheduled_chat_count()
        if self._running_turn_count() - scheduled:
            self._say(f"{text} It can be installed once the running turns finish; use Help, "
                      f"{item} then.", force=True)
            return
        if self._relay_waiting_text():
            self._say(f"{text} It can be installed once {self._relay_waiting_text()} has "
                      f"gone; use Help, {item} then.", force=True)
            return
        # The dialog says it all; the screen reader reads it, so nothing is
        # spoken first. No is the default, so a stray Enter installs nothing.
        question = (f"{text}\n\nInstall it now? The Chat Place downloads it, closes, and "
                    "starts the new version. Your sessions and settings are kept.")
        if self._unsent_text():
            question += ("\n\nText you haven't sent in a reply box will be lost, so "
                         "you may want to send or copy it first.")
        if scheduled:
            # A chat kept open for Claude's checks can wait for days (#749):
            # it doesn't hold the update back, but you're told it ends.
            question += "\n\n" + scheduled_waits.quit_words(scheduled, "install it now")
        answer = ask_yes_no(question, "Update The Chat Place", self)
        if not answer:
            self._feedback(f"Not now. Help, {item} installs it later.")
            return
        # The chats waiting for checks that the question named (#749).
        self._update_scheduled_ok = scheduled
        self._update_busy = True
        self._feedback(f"Downloading The Chat Place {result.version}.")

        def work():
            ok = self.updates.download()
            # Asked here, off the window's thread: the portable folder check
            # makes and lists files, slow on a USB stick or a network share.
            blocker = self._update_blocker() if ok else ""
            wx.CallAfter(self._on_update_downloaded, result, ok, blocker)

        self._pool.submit(work)

    def _on_menu_open_close(self, event, is_open: bool):
        event.Skip()
        if is_open and not self._popups_open:
            self._sync_favorite_item()  # checked for what you're on (#312)
        if gtk_a11y.IS_LINUX:
            # GTK sends an open and a close for each menu, submenus too, and
            # a submenu's close could come while its menu is still open. A
            # count keeps one menu closing from looking like all of them
            # closing, which would let Escape reach the window again (#230).
            self._menus_open = max(0, self._menus_open + (1 if is_open else -1))
            self._menu_open = self._menus_open > 0
        else:
            self._menu_open = is_open

    def _set_update_available(self, version: str):
        """Help's update item names the version running, or the newer one
        a check found (#141). The label changes only while the menu is
        closed, so a screen reader reads the new one the next time Help
        opens; nothing is said about the change itself."""
        self._update_available = version
        label = update_item_label(__version__, version)
        if self.update_item.GetItemLabel() != label:
            self.update_item.SetItemLabel(label)

    def _update_item_spoken(self) -> str:
        return update_item_spoken(__version__, self._update_available)

    # The first start after an update (#141).

    def check_update_installed(self):
        """Decide, once at start, whether to show "The Chat Place Update
        Installed". Whether this copy is an installed one is asked off the
        UI thread (it makes a Velopack manager); the decision and the
        record are made on it, where the settings live."""
        if not self or self._closing:
            return

        def work():
            try:
                installed = bool(self.updates.installed_copy)
            except Exception:  # noqa: BLE001 - can't tell: not an installed copy
                installed = False
            try:
                # Known once installed_copy has worked out what this copy is.
                folder = str(self.updates.portable_folder or "")
            except Exception:  # noqa: BLE001 - can't tell: not a portable copy
                folder = ""
            try:
                # Records of portable folders since deleted (#747), looked
                # for here: the disk may be slow, a network share say.
                gone = gone_portable_folders(dict(records))
            except Exception:  # noqa: BLE001 - tidied another time
                gone = []
            wx.CallAfter(self._on_update_installed_known, installed, folder, gone)
        records = self.speech.portable_updates
        try:
            self._pool.submit(work)
        except RuntimeError:
            pass  # closing

    def _on_update_installed_known(self, installed: bool, folder: str = "",
                                   gone: Optional[list] = None):
        """``folder``: this copy's, if it's a portable zip that updates
        itself, whose own update record (#747) is the only one it reads.
        ``gone``: recorded portable folders that no longer exist."""
        if not self or self._closing:
            return
        updated_here, done = portable_update_started(self.speech.portable_updates, folder,
                                                     __version__)
        decision = installed_notice(self.speech.last_run_version, __version__, installed,
                                    self.speech.update_installed_notice, updated_here)
        drop = {where.casefold() for where in gone or []}
        if done:
            drop.add(folder.casefold())
        drop &= {where.casefold() for where in self.speech.portable_updates}
        if (decision.record or drop) and not self.speech.unreadable:
            # Never over a settings file that couldn't be read: that would
            # replace every setting with the defaults. Recorded before anything is shown, so it's shown once even if
            # The Chat Place is closed before the dialog appears.
            if decision.record:
                self.speech.last_run_version = __version__
            if drop:
                self.speech.portable_updates = {
                    where: version for where, version in self.speech.portable_updates.items()
                    if where.casefold() not in drop}
            try:
                self.speech.save()
            except OSError:
                pass  # not shown again this run; tried again next start
        if decision.show:
            self._show_update_installed_when_free(__version__, UPDATE_NOTICE_TRIES)

    def _show_update_installed_when_free(self, version: str, tries: int,
                                         free_before: bool = False):
        """Only over the main window, active, with nothing else in front of
        it: never stacked on a startup warning, a sign-in question or a
        dialog you've opened, never over an open menu, and never popping up
        while you're in another app. It must have been free at the last try
        too, so it doesn't arrive the moment you switch back and start
        typing. If that moment doesn't come, the status bar says it instead.

        IsActive, not wx.GetActiveWindow: on a Mac the latter is always
        None. A native message box (the startup warnings) makes the frame
        inactive on Windows, and a wx dialog disables it."""
        if not self or self._closing:
            return
        free = (self.IsShown() and not self.IsIconized() and self.IsActive()
                and self.IsEnabled() and not self._menu_open and not self._modal_open())
        if free and free_before:
            self.show_update_installed(version)
            return
        if tries <= 1:
            self._status(f"The Chat Place was updated to {version}.")
            return
        self._update_notice_wait = wx.CallLater(UPDATE_NOTICE_RETRY_MS,
                                                self._show_update_installed_when_free,
                                                version, tries - 1, free)

    def show_update_installed(self, version: str):
        def open_notes():
            url = release_notes_url(version)
            try:
                platform_paths.open_url(url)
            except OSError as exc:
                wx.MessageBox(f"Couldn't open the release notes: {exc}\n\nThey're at {url}",
                              APP_NAME, wx.OK | wx.ICON_WARNING, self)
                return
            self._feedback(f"Opening what's new in The Chat Place {version}.")
        self._modal(UpdateInstalledDialog(self, version, open_notes))

    def _unsent_text(self) -> bool:
        self._save_draft()
        return (any(text.strip() for drafts in (self._drafts, self._codex_drafts, self._relay_waiting)
                    for text in drafts.values())
                or any(text.strip() for items in getattr(self, "_agent_codex_waiting", {}).values()
                       for _cid, _index, text in items))

    def _running_codex_keys(self) -> set:
        keys = set(self._codex_send_pending)
        keys.update(key for key, state in self._codex_states.items()
                    if state.state == WORKING or state.outcome == 'inProgress' or state.requests)
        # Muse Code's state is its monitor's, not in _codex_states (#701).
        keys.update(getattr(self, "_running_muse_keys", set)())
        return keys

    def _online_seconds(self) -> float:
        """How long a Remote Control chat stays online after each turn
        (#118), as Settings says now."""
        return 3600.0 * getattr(self.speech, "online_hours",
                                scheduled_waits.DEFAULT_ONLINE_HOURS)

    def _take_offline(self, session_id: str) -> bool:
        """Remote Control is now off for a chat whose process has it on
        (#118): it's turned off there at once, rather than the chat staying
        reachable from claude.ai for hours. On a thread of its own: it takes
        the runner's lock and writes to Claude Code, which the window's
        thread never does (#663). True if it was on there.

        One only online for it ends now: until it has, it's in
        ``_going_offline``, so no list refresh meanwhile writes its row as
        still online, or as working."""
        runner = self._runners.get(session_id)
        offline = getattr(runner, "go_offline", None)
        if runner is None or not getattr(runner, "remote_control", None) or not callable(offline):
            return False
        if self._online_only(runner):
            self._going_offline.add(session_id)
        threading.Thread(target=offline, daemon=True).start()
        return True

    def _leaving(self, session_id: str, runner) -> bool:
        """A chat's process is ending from idle, with no turn running: it's
        idle, neither online nor working. ``_going_offline`` counts only
        while the runner is still idle or ending that way: a message that
        woke the chat just as it was taken offline is a turn at work, and
        if that turn then waits for a check, the chat is waiting for it."""
        if getattr(runner, "idle_end", False) is True:
            return True
        return (session_id in self._going_offline
                and getattr(runner, "waiting_for_waits", False) is True
                and not self._held_waits(runner))

    def _online_only(self, runner) -> bool:
        """A Claude chat kept open, idle, only so it stays online for Remote
        Control (#118): nothing Claude set for later holds it. It isn't work
        running, so quitting or updating doesn't ask about it; it just goes
        offline until its next turn."""
        return runner_online_only(runner)

    def _turn_runners(self) -> list:
        """The Claude runners doing work, or waiting for it: all but those
        only online for Remote Control (#118). From ``_runners`` alone, so the
        counts work for any window with runners."""
        return [r for r in self._runners.values() if not runner_online_only(r)]

    def _running_turn_count(self) -> int:
        return len(MainFrame._turn_runners(self)) + len(self._running_codex_keys())

    def _scheduled_chat_count(self) -> int:
        """Claude chats kept open only for Claude's checks for later (#749):
        among the running turns, but idle, and able to wait for days."""
        return sum(1 for runner in MainFrame._turn_runners(self)
                   if getattr(runner, "waiting_for_waits", False))

    def _update_blocked_by_turns(self) -> bool:
        """Whether running work holds an update back. Chats waiting for
        Claude's checks don't, as long as no more are waiting than the
        update's question named (#749): one that began waiting since
        wasn't asked about."""
        scheduled = self._scheduled_chat_count()
        allowed = min(scheduled, getattr(self, "_update_scheduled_ok", 0))
        return self._active_owned_turn_count() - allowed > 0

    def _end_waiting_chats_for_update(self) -> None:
        """Installing an update exits at once, with no quit to save how each
        chat ended: the chats waiting for Claude's checks are stopped first,
        and the line saying which won't run kept after each one's reply, as
        quitting keeps it (#749)."""
        now = scheduled_waits.local_now()
        waiting = [(sid, r) for sid, r in self._runners.items()
                   if getattr(r, "waiting_for_waits", False)]
        for session_id, runner in waiting:
            parser = getattr(runner, "parser", None)
            key = (getattr(parser, "reply_message_id", "") or getattr(parser, "reply_uuid", "")
                   if parser is not None else "")
            to_lose = getattr(runner, "waits_to_lose", None)
            line = scheduled_waits.lost_sentence(list(to_lose()) if callable(to_lose) else [],
                                                 now, dated=True,
                                                 start=scheduled_waits.ENDED_START)
            if line and key:
                try:
                    self.store.add_reply_note(session_id, key, line)
                except (OSError, ValueError):
                    pass  # the update still goes ahead; only the line is lost
            runner.cancel()
        deadline = time.monotonic() + 1.0
        for _session_id, runner in waiting:
            runner.join(max(0.0, deadline - time.monotonic()))

    def _active_owned_turn_count(self) -> int:
        """Protect quits and updates for every currently supported runtime.
        A reply forwarded to a Codex chat that is still getting ready (#248)
        counts: it's on its way, and quitting would lose it."""
        agent_waiting = {key for key, items in getattr(self, "_agent_codex_waiting", {}).items()
                         if items}
        return len(MainFrame._turn_runners(self)) + len(self._running_codex_keys()
                                                    | set(self._relay_waiting) | agent_waiting)

    def _modal_open(self) -> bool:
        """A dialog of ours is open. A native message box isn't among wx's
        windows, but it is the active window while it's up. A Mac's
        is asked for itself, as wx never says which window is active there
        (#143): an update could restart the app under one."""
        if any(isinstance(w, wx.Dialog) and w.IsShown() and w.IsModal()
               for w in wx.GetTopLevelWindows()) or mac_a11y.native_alert_open():
            return True
        active = _active_top_level()
        return active is not None and active is not self

    def _on_update_downloaded(self, result: CheckResult, ok: bool,
                              blocker: Optional[str] = None):
        """``blocker`` is why the update can't be installed, worked out by
        the download's worker ("" if it can); None asks now."""
        self._update_busy = False
        if self._gone():
            return
        if not ok:
            self._say(f"Couldn't download The Chat Place {result.version}. Try Help, "
                      f"{self._update_item_spoken()} again later.", force=True)
            return
        self._record_update_applied(result.version)
        if blocker is None:
            blocker = self._update_blocker()
        later = self._install_later_text(result, blocker)
        # Known now that it can't be installed (the portable folder changed
        # since the check, say): say why and stop, rather than asking to
        # restart or saying it's installing, only to refuse after (#747).
        if blocker:
            self._update_refused(later)
            return
        # The download took a while; things may have changed since the yes.
        # Chats only waiting for Claude's checks were in the question (#749).
        if self._update_blocked_by_turns() or self._modal_open():
            self._say(later, force=True)
            return
        if self._unsent_text():
            answer = ask_yes_no(
                f"The Chat Place {result.version} is downloaded. Restart now to install it? "
                "Text you haven't sent in a reply box will be lost.",
                "Update The Chat Place", self)
            if not answer or self._update_blocked_by_turns():
                self._say(later, force=True)
                return
        self._say(f"Installing The Chat Place {result.version} and restarting.", force=True)
        self._list_timer.Stop()
        self._chat_timer.Stop()
        self._update_busy = True
        # Let the announcement finish (a few seconds at most), then stop the
        # speech process so nothing of ours is left running in the install
        # folder Velopack replaces. Applying exits the process.
        self._apply_update_when_quiet(time.monotonic() + APPLY_SPEECH_WAIT_S, result)

    def _record_update_applied(self, version: str):
        """Record the version about to be applied, now or at the next start,
        so the portable zip's first start on it says it was updated (#747).
        Only a portable copy that updates itself keeps one, under its folder;
        the check that found the update has already worked that out."""
        if self.speech.unreadable:
            return  # never over a settings file that couldn't be read
        try:
            folder = str(self.updates.portable_folder or "")
        except Exception:  # noqa: BLE001 - can't tell: not a portable copy
            folder = ""
        if not folder:
            return
        self.speech.portable_updates = portable_update_record(self.speech.portable_updates,
                                                              folder, version)
        try:
            self.speech.save()
        except OSError:
            pass  # the update still installs; only its notice is lost

    def _update_blocker(self) -> str:
        """Why the downloaded update can't be installed, or "" (#747)."""
        try:
            return str(self.updates.install_blocker() or "")
        except Exception:  # noqa: BLE001 - installing says so itself if it can't
            return ""

    @staticmethod
    def _install_later_text(result: CheckResult, blocker: str = "") -> str:
        """Never promises an install at the next start that would be refused
        then, silently: it says why instead (#747)."""
        if blocker:
            return (f"The Chat Place {result.version} is downloaded, but can't be installed: "
                    f"{blocker}.")
        return (f"The Chat Place {result.version} is downloaded. It will be installed the "
                "next time The Chat Place starts.")

    def _restart_timers(self):
        self._list_timer.Start(LIST_REFRESH_MS)
        if self._open is not None:
            self._chat_timer.Start(CHAT_REFRESH_MS)

    def _apply_update_when_quiet(self, deadline: float, result: CheckResult):
        if self._gone():
            return
        if speaker.busy() and time.monotonic() < deadline:
            self._later(200, self._apply_update_when_quiet, deadline, result)
            return
        self._update_busy = False
        # Applying exits at once; a turn sent, a dialog opened or a reply begun
        # while the announcement played would be lost.
        if self._update_blocked_by_turns() or self._modal_open() or self._unsent_text():
            self._restart_timers()
            blocker = self._update_blocker()
            later = self._install_later_text(result, blocker)
            if blocker:
                self._update_refused(later)
            else:
                self._say(later, force=True)
            return
        # Asked again before anything is ended: something put in the portable
        # folder while "Installing" was said would be refused anyway, and the
        # chats waiting for checks would have been ended for nothing (#747).
        blocker = self._update_blocker()
        if blocker:
            self._restart_timers()
            self._update_refused(f"Couldn't install the update: {blocker}.")
            return
        self._end_waiting_chats_for_update()
        speaker.stop()
        shown = self.IsShown()
        clipboard.keep_after_quit(self)  # applying exits without closing the window
        if not self.updates.apply_and_restart():
            if shown and not self.IsShown():
                self.Show()  # hidden for the clipboard's wait (Linux), and still here
            self._restart_timers()
            # Why it refused, as it worked it out, rather than asking again.
            blocker = str(getattr(self.updates, "refusal", "") or "")
            if blocker:
                self._update_refused(f"Couldn't install the update: {blocker}.")
            else:
                self._say("Couldn't install the update. It will be tried again the next "
                          "time The Chat Place starts.", force=True)

    def _update_refused(self, text: str):
        """Why a downloaded update can't be installed, in a message box as
        well as on the status bar: after a long download, speech alone is
        easy to miss (#955). As for the app's other message boxes, nothing is
        spoken over it; the screen reader reads the box as it opens, and
        Repeat Last Announcement still has the text. With a dialog of ours
        already open, a box would stack on it, so the reason is spoken
        instead, as before. On a Mac an open native alert isn't among wx's
        windows and wx has no active window, so there the window not being
        active counts as a dialog being open.

        With the app behind another one, the box can't come to the front,
        and a screen reader reads a box only when it does: the reason is
        spoken as well, once, and the box is read when you come back."""
        active = self.IsActive() and not self.IsIconized()
        if self._modal_open() or (sys.platform == "darwin" and not active):
            self._say(text, force=True)
            return
        if active:
            self._last_announcement = text
            self._status(text)
        else:
            self._say(text, force=True)
        wx.MessageBox(text, "Update The Chat Place", wx.OK | wx.ICON_WARNING, self)
        # The box's modal loop goes on delivering announcements; the reason
        # stays the last thing on the status bar and for Repeat Last.
        if not self._gone():
            self._last_announcement = text
            self._status(text)

    # ------------------------------------------- slash commands and skills (#23)

    def _fetch_commands(self, cwd: str, then=None):
        """Get the folder's commands in the background (no turn, no cost).
        ``then`` runs when they've arrived (or the fetch gave up)."""
        key = _folder_key(cwd)
        if then is not None:
            self._commands_waiting.setdefault(key, []).append(then)
        if not cwd or key in self._commands_fetching:
            return
        lookup = platform_paths.find_claude()
        if not lookup.path:
            self._commands_fetched(key, [])
            return
        self._commands_fetching.add(key)

        def work():
            commands = fetch_commands(lookup.path, cwd)
            wx.CallAfter(self._commands_fetched, key, commands)
        self._pool.submit(work)

    def _commands_fetched(self, key: str, commands: List[dict]):
        self._commands_fetching.discard(key)
        if self._gone():
            return
        if commands:
            self._commands[key] = commands
        for then in self._commands_waiting.pop(key, []):
            then()

    def on_insert_command(self):
        """Chat, Insert Command or Skill (Ctrl+/): choose one of Claude
        Code's slash commands or your skills; it goes at the start of the
        reply box, ready to finish and send."""
        info = self._open
        if info is not None and info.provider in ('codex', 'codex-api'):
            if self._require_capability('send', info):
                self._codex_commands(info)
            return
        if (info is not None and info.provider == "muse" and not info.is_own
                and not self._require_capability("send", info)):
            return  # Muse Code's own chat: read-only here
        if info is not None and info.provider == "muse" and info.is_own and self._can_edit(info):
            self._muse_skills(info)
            return
        if info is not None and info.provider in RUNTIME_PROVIDERS:
            self._feedback("The command and skill picker isn't available for "
                           f"{provider_name(info.provider)} chats yet.")
            return
        if info is not None and info.provider != "claude" and not self._require_capability("send", info):
            return
        if info is None or not info.is_own:
            self._feedback(self._open_first(
                "to put a command or skill in its reply box",
                "Commands and skills are for The Chat Place's own sessions: load one first."))
            return
        commands = self._commands.get(_folder_key(info.cwd))
        if commands is None:
            self._feedback("Getting the commands for this folder.")

            def when_ready():
                # Said, never opened by itself: a dialog appearing a moment
                # later would take keys you were typing elsewhere.
                if _folder_key(info.cwd) in self._commands:
                    self._feedback(key_name(f"Commands are ready: press {your_key('Ctrl+/')} or Commands."))
                else:
                    self._feedback("Couldn't get the commands from Claude Code.")
            self._fetch_commands(info.cwd, then=when_ready)
            return
        returning_to = wx.Window.FindFocus()
        opened_on = info.key
        dialog = CommandPickerDialog(self, commands)
        try:
            if dialog.ShowModal() != wx.ID_OK or dialog.chosen is None:
                if returning_to is not None:
                    self._back_from_dialog(opened_on, returning_to)
                else:
                    self._back_from_dialog(opened_on)
                return
            chosen = dialog.chosen
        finally:
            dialog.Destroy()
        if not self._back_from_dialog(opened_on):
            self._feedback(f"Another chat opened, so /{chosen['name']} wasn't inserted.")
            return
        self._insert_command(chosen["name"], commands)

    def _insert_command(self, name: str, commands: Optional[List[dict]] = None):
        """Put ``/name `` at the start of the reply, replacing a command
        that's already there (only a real one: "/path/x is broken" stays),
        keeping the rest of what you typed, line breaks and all."""
        rest = self._typed_text().lstrip(" \t")
        known = {c["name"] for c in commands or []}
        match = re.match(r"/(\S*)[ \t]*", rest)
        if match and (match.group(1) in known or not commands):
            rest = rest[match.end():]
        command = f"/{name} "
        self.reply_text.SetValue(command + rest)
        self._focus_first_there(self.reply_text)
        self.reply_text.SetInsertionPoint(len(command))
        self._feedback(f"Inserted /{name}.")

    # ------------------------------------------------------------ prompts

    def _prompt_refused(self) -> str:
        """Why a prompt can't go into a reply box now, or ""."""
        if self._open is None:
            return self._open_first(
                "to put a prompt in its reply box",
                "Load one of The Chat Place's own sessions first: a prompt goes into "
                "its reply box.")
        if self._open.provider != "claude" and not self._can_edit(self._open):
            return f"This chat is read-only here. Reply in {provider_label(self._open.provider)}."
        if not self._open.is_own:
            return (f"This is {kind_name(self._open)}, which The Chat Place only reads. "
                    "Load one of The Chat Place's own sessions to use a prompt in its reply "
                    "box.")
        return ""

    def on_customize_keys(self):
        """Tools, Customize Keyboard Shortcuts (#635): changes are saved
        and shown in the window as they're made."""
        self._modal(KeyboardShortcutsDialog(self, self.keymap, self._feedback, self.apply_keys,
                                            say_key=self._say_key_result))

    def on_prompts(self):
        """Chat, Prompts (#131): look after your saved prompts, and Use one
        to put it in the reply box."""
        returning_to = wx.Window.FindFocus()
        opened_on = self._open_key()
        dialog = PromptsDialog(self, self.prompts, self._feedback, self._prompt_refused())
        try:
            chosen = dialog.chosen if dialog.ShowModal() == wx.ID_OK else None
        finally:
            dialog.Destroy()
        if chosen is None:
            if returning_to:
                self._back_from_dialog(opened_on, returning_to)
            else:
                self._back_from_dialog(opened_on)
            return
        if not self._back_from_dialog(opened_on):
            self._feedback(f"Another chat opened, so the prompt {chosen.name} wasn't inserted.")
            return
        self._insert_prompt(chosen)

    def _insert_prompt(self, prompt):
        """Put a prompt's text in the reply box: in place of nothing, or at
        the cursor in what's already typed, and the cursor after it."""
        refused = self._prompt_refused()
        if refused:
            self._feedback(refused)
            return
        reply = self.reply_text
        if not reply.GetValue().strip():
            reply.SetValue(prompt.text)
            reply.SetInsertionPointEnd()
        else:
            # WriteText goes in at the cursor and leaves it after the text,
            # in the control's own positions (a line break isn't always one
            # position on Windows, so no slicing of GetValue here).
            reply.WriteText(prompt.text)
        reply.SetFocus()
        self._feedback(f"Inserted the prompt {prompt.name}.")

    def on_send_and_save(self):
        """Ctrl+Shift+Enter in the reply box (#131): ask for a name, save
        the message as a prompt, then send it as Ctrl+Enter does. Cancel
        (Escape) at the name does neither and leaves the text where it was,
        so a slip onto Shift never sends something you meant to look at."""
        refused = self._prompt_refused()
        if refused:
            self._feedback(refused)
            return
        session_id = self._open.cli_session_id
        text = clean_prompt_text(self.reply_text.GetValue())
        runner = self._runners.get(session_id)
        if not text or (runner is not None and runner.cancelled):
            # Nothing to save, or it can't go now: Send says why, as ever
            # (with only attachments they're sent; there's no text to keep).
            self.on_send()
            return
        name = self.prompts.unique_name(suggested_name(text))
        opened_on = self._open_key()
        while True:
            asked = self._ask_text("Send and Save as Prompt",
                                   "This saves your message as a prompt, then sends it.\n"
                                   "Prompt name:",
                                   name, max_length=PROMPT_NAME_MAX)
            if asked is None:
                self._feedback("Not saved or sent.")
                self._back_from_dialog(opened_on, self.reply_text)
                return
            name = asked
            if not self._back_from_dialog(opened_on):
                self._feedback("Another chat opened, so nothing was saved or sent.")
                return
            if clean_prompt_text(self.reply_text.GetValue()) != text:
                # Something came into the reply box while the name was asked
                # (a queued message given back when its send failed): what
                # would be sent is no longer what would be saved.
                wx.MessageBox(key_name("The reply box changed while the name was being asked, so "
                              "nothing was saved or sent. Check it, then press "
                              "Ctrl+Shift+Enter again."), "Send and Save as Prompt",
                              wx.OK | wx.ICON_INFORMATION, self)
                self.reply_text.SetFocus()
                return
            try:
                index = self.prompts.add(name, text)
                break
            except ValueError as exc:
                # Asked again, with the name that was refused to change.
                wx.MessageBox(str(exc), "Send and Save as Prompt",
                              wx.OK | wx.ICON_WARNING, self)
            except OSError as exc:
                wx.MessageBox(f"Couldn't save your prompts: {save_problem(exc)}\n\nThe message wasn't "
                              "sent either; it's still in the reply box.",
                              "Send and Save as Prompt", wx.OK | wx.ICON_WARNING, self)
                self.reply_text.SetFocus()
                return
        saved = self.prompts.get(index).name
        self._feedback(f"Prompt saved: {saved}.")
        self.on_send()
        if clean_prompt_text(self.reply_text.GetValue()) == text:
            # Send refused (it said why) and left the text: pressing
            # Ctrl+Shift+Enter again would save the prompt twice.
            self._feedback(f"The prompt {saved} is saved; press {key_name('Ctrl+Enter')} to send.")

    def on_report_bug(self):
        """Help, Report a Bug (#28): what happened, plus non-sensitive facts
        about the app, to a GitHub issue (see bugreport.py). Each provider's
        sign-in is asked first, in the background (#464), so the report says
        whether it was signed in when the bug happened."""
        if self._bug_report_busy:
            self._feedback("Still gathering the details for your report.")
            return
        ready = self._bug_report_ready
        self._bug_report_ready = None
        if ready is not None and time.monotonic() - ready[0] < BUG_REPORT_FRESH_SECONDS:
            # Gathered while another dialog was open: it's still fresh.
            self._show_bug_report(*ready[1:])
            return
        self._bug_report_busy = True
        self._feedback("Gathering the details for your report.")
        codex_on = self.speech.includes_codex()
        muse_on = self.speech.muse_enabled
        muse = getattr(self.sessions, "_providers", {}).get("muse")

        def work():
            try:
                sign_ins = bugreport.gather_sign_ins(codex_on)
            except Exception:  # noqa: BLE001 - the report still opens
                sign_ins = {}
            try:
                install = bugreport.install_kind()
            except Exception:  # noqa: BLE001
                install = ""
            if muse_on:  # off, nothing of Muse Code's is looked for (#701)
                version = bugreport.muse_version(muse)
                wx.CallAfter(self._cli_versions.__setitem__, "muse", version)
            wx.CallAfter(self._show_bug_report, sign_ins, install)
        try:
            self._pool.submit(work)
        except RuntimeError:
            self._bug_report_busy = False  # closing

    def _display_fact(self) -> str:
        """The display scale and High Contrast, which matter for layout bugs."""
        try:
            scale = f"scale {round(self.GetDPIScaleFactor() * 100)}%"
        except Exception:  # noqa: BLE001 - older wx
            scale = ""
        contrast = platform_paths.high_contrast()
        parts = [scale] + ([] if contrast is None
                           else ["High Contrast " + ("on" if contrast else "off")])
        return ", ".join(part for part in parts if part)

    def _show_bug_report(self, sign_ins, install):
        self._bug_report_busy = False
        if self._gone():
            return
        if any(isinstance(w, wx.Dialog) and w.IsShown() and w.IsModal()
               for w in wx.GetTopLevelWindows()):
            # Gathering takes a few seconds, and you may have opened Settings
            # or the like meanwhile: never stack the report on top of it.
            self._bug_report_ready = (time.monotonic(), sign_ins, install)
            self._feedback("The details for your report are ready. Choose Report a Bug "
                           "again when you've finished here.")
            return
        versions = {provider: self._cli_versions.get(provider, "checking")
                    for provider in bugreport.CLI_NAMES}
        if "muse" in self._cli_versions:
            versions["muse"] = self._cli_versions["muse"]
        facts = bugreport.environment(self.speech,
                                      bugreport.session_counts(self._snapshot.sessions),
                                      speech_route=speaker.last_route, versions=versions,
                                      sign_ins=sign_ins, install=install,
                                      display=self._display_fact())
        dialog = BugReportDialog(self, [f"{label}: {value}" for label, value in facts])
        try:
            if dialog.ShowModal() != wx.ID_OK:
                return
            summary, happened, expected, steps = dialog.values()
            action = dialog.action
        finally:
            dialog.Destroy()
        report = bugreport.BugReport(summary, happened, expected, steps, facts)
        copied = self._copy_text(f"{summary}\n\n{bugreport.report_text(report)}")
        if action == "copy":
            self._feedback("Report copied. Email it to support@theideaplace.net." if copied
                           else "Couldn't copy the report.")
            return
        try:
            platform_paths.open_url(bugreport.new_issue_url(report))
        except OSError as exc:
            wx.MessageBox(f"Couldn't open the browser: {exc}. The report is on your clipboard: "
                          "email it to support@theideaplace.net.",
                          APP_NAME, wx.OK | wx.ICON_WARNING, self)
            return
        self._feedback("Opened GitHub's new issue page with your report filled in"
                       + (", and copied it." if copied else "."))

    def _copy_text(self, text: str) -> bool:
        """Every Copy in the app comes here, the dialogs' too (they're given
        this method): the text stays on the clipboard after the app quits
        (``ui/clipboard.py``)."""
        return clipboard.copy_text(text)

    def _check_cli_versions(self):
        """Each provider's command-line version for bug reports (#464), found
        once in the background: asking takes a second or more each, too long
        to wait for in a dialog."""
        def work():
            # One after another in one task: they aren't needed until Report
            # a Bug, and the shared pool has other work at start-up.
            for provider in bugreport.CLI_NAMES:
                version = bugreport.cli_version(provider)
                wx.CallAfter(self._cli_versions.__setitem__, provider, version)
        self._pool.submit(work)

    def on_sign_in(self):
        """Tools, Sign In, Claude Code (#52): whether Claude Code is signed in,
        to which plan, and a way to sign in if it isn't."""
        self._feedback("Checking Claude Code's sign-in.")
        self._sign_in_asked = True  # this answer replaces the start-up one
        self._check_sign_in(manual=True)

    def on_codex_sign_in(self):
        """Tools, Sign In, Codex (#301): check and offer ChatGPT sign-in."""
        self._feedback("Checking Codex's sign-in.")
        self._check_codex_sign_in()

    def _check_codex_sign_in(self):
        if self._gone():
            return

        def work():
            try:
                status = codex_signin.check()
            except Exception as exc:  # noqa: BLE001 - always answer
                status = codex_signin.SignIn(False, problem=str(exc) or "it failed")
            wx.CallAfter(self._on_codex_sign_in_result, status)
        try:
            self._pool.submit(work)
        except RuntimeError:
            pass  # closing

    def _on_codex_sign_in_result(self, status):
        if self._gone():
            return
        text = codex_signin.describe(status)
        if status.missing or not status.known:
            wx.MessageBox(text, "Codex Sign-in", wx.OK | wx.ICON_WARNING, self)
            return
        if status.usable:
            wx.MessageBox(text, "Codex Sign-in", wx.OK | wx.ICON_INFORMATION, self)
            return
        if status.settings_problem:
            wx.MessageBox(text, "Codex Sign-in", wx.OK | wx.ICON_WARNING, self)
            return
        answer = ask_yes_no(
            f"{text}\n\nSign in now? A window opens, and your browser shows ChatGPT's sign-in "
            "page. When you've finished, The Chat Place checks again and says so.",
            "Codex Sign-in", self, default_yes=True)
        if not answer:
            return
        command = codex_signin.login_command()
        try:
            if command is None:
                raise OSError("Codex wasn't found")
            process = platform_paths.run_in_terminal(
                command, "sign-in-codex.command", "Signing in to Codex.",
                env=platform_paths.codex_child_environment(),
                clear=platform_paths.CODEX_BILLING_VARS,
                clear_prefixes=platform_paths.CODEX_BILLING_PREFIXES, export=("CODEX_HOME",))
        except OSError as exc:
            wx.MessageBox(f"Couldn't start the sign-in: {exc}", APP_NAME,
                          wx.OK | wx.ICON_ERROR, self)
            return
        self._feedback("Signing in, in a new window. The Chat Place checks again when you've "
                       "finished.")
        self._check_sign_in_after(
            process, lambda: codex_signin.check().usable,
            check=self._check_codex_sign_in)

    def on_copilot_sign_in(self):
        """Tools, Sign In, Copilot (#391): whether GitHub Copilot CLI is
        installed and signed in, and a way to sign in if it isn't. Shown
        whether or not the Copilot preview is on: it's where you'd look
        before turning it on."""
        self._feedback("Checking Copilot CLI's sign-in.")
        self._check_copilot_sign_in()

    def _muse_setup_busy(self):
        return (getattr(self, "_muse_signin_busy", False)
                or getattr(self, "_muse_login_operation", None) is not None)

    def on_muse_sign_in(self):
        """Check setup without starting a session or taking over another login."""
        if self._gone() or self._closing or self._muse_setup_busy():
            return
        self._muse_signin_focus = wx.Window.FindFocus()
        self._feedback("Checking Muse Code's sign-in.")
        self._check_muse_sign_in()

    def _check_muse_sign_in(self, report_only=False):
        if self._gone() or self._closing or self._muse_setup_busy():
            return
        self._muse_signin_busy = True

        def work():
            try:
                status = muse_signin.check()
            except Exception:  # always return a safe, reviewable result
                status = muse_signin.SignIn(False, problem="Muse Code's sign-in status could not be checked")
            wx.CallAfter(self._on_muse_sign_in_result, status, report_only)
        try:
            self._pool.submit(work)
        except RuntimeError:
            self._muse_signin_busy = False

    def _muse_modal(self, dialog):
        """Return keyboard focus after the interactive device-code dialog."""
        returning_to = (getattr(self, "_muse_signin_focus", None)
                        or wx.Window.FindFocus())
        try:
            return self._modal(dialog)
        finally:
            self._restore_muse_focus(returning_to)

    def _restore_muse_focus(self, returning_to=None):
        returning_to = returning_to or getattr(self, "_muse_signin_focus", None)
        try:
            if returning_to and returning_to.IsShown() and returning_to.IsEnabled():
                returning_to.SetFocus()
        except RuntimeError:
            pass
        if getattr(self, "_muse_signin_focus", None) is returning_to:
            self._muse_signin_focus = None

    def _muse_notice(self, text, icon=wx.ICON_INFORMATION):
        """Match the other providers' native OK notices and restore focus."""
        try:
            return wx.MessageBox(text, "Muse Code Sign-in", wx.OK | icon, self)
        finally:
            self._restore_muse_focus()

    def _on_muse_sign_in_result(self, status, report_only=False):
        if self._gone() or self._closing:
            return
        self._muse_signin_busy = False
        text = muse_signin.describe(status)
        if not (status.missing or status.unusable) and not self.speech.muse_enabled:
            text += "\n\n" + _muse_preview_off()  # the next step, once it's here (#701)
        if status.missing or status.unusable:
            guidance = status.install_help or platform_paths.muse_install_help()
            if guidance and guidance not in text:
                text += "\n\n" + guidance
            self._muse_notice(text, wx.ICON_WARNING)
            return
        if report_only or not status.known or not status.needs_login:
            information = status.known and (status.signed_in is True or (
                status.account_state == "loggedOut" and not status.credential_required))
            self._muse_notice(text, wx.ICON_INFORMATION if information else wx.ICON_WARNING)
            return
        answer = ask_yes_no(
            f"{text}\n\nSign in now? The next dialog shows a browser address and device "
            "code. Open Browser starts your browser; Cancel stops waiting. "
            "The Chat Place checks the account again afterward.",
            "Muse Code Sign-in", self)
        if not answer:
            self._restore_muse_focus()
            return
        self._start_muse_device_login(status)

    def _start_muse_device_login(self, status):
        if self._gone() or self._closing or self._muse_setup_busy():
            return
        if not status.executable:
            self._muse_notice("Muse Code is no longer available. Choose Tools, Sign In, "
                              "Muse Code again to check it.", wx.ICON_WARNING)
            return
        # Retain the host before posting any callback: app shutdown can happen
        # after the worker finishes but before the UI receives its prompt.
        operation = {"cancel": threading.Event(), "flow": None, "dialog": None}
        self._muse_login_operation = operation

        def start():
            flow = None
            delivered = False
            failed = False
            try:
                if operation["cancel"].is_set():
                    return
                flow = muse_signin.LoginFlow(status.executable)
                operation["flow"] = flow
                if operation["cancel"].is_set():
                    return
                prompt = flow.start()
                if operation["cancel"].is_set():
                    return
                wx.CallAfter(self._on_muse_login_prompt, operation, prompt)
                delivered = True
            except Exception:
                failed = True
            finally:
                if flow is not None and not delivered:
                    flow.close()
            if failed:
                wx.CallAfter(self._on_muse_login_done, "failed", operation)
        try:
            self._pool.submit(start)
        except RuntimeError:
            operation["cancel"].set()
            self._muse_login_operation = None

    def _on_muse_login_prompt(self, operation, prompt):
        if (self._gone() or self._closing
                or getattr(self, "_muse_login_operation", None) is not operation
                or operation["cancel"].is_set()):
            threading.Thread(target=operation["flow"].close,
                             name="muse-sign-in-close", daemon=True).start()
            return
        dialog = MuseLoginDialog(self, prompt.verification_url, prompt.user_code,
                                lambda: self._open_muse_browser(prompt.verification_url, dialog))
        operation["dialog"] = dialog

        def wait_for_login():
            outcome = "failed"
            try:
                outcome = operation["flow"].wait(cancel_event=operation["cancel"], timeout=600.)
            except Exception:
                pass
            finally:
                operation["flow"].close()
            wx.CallAfter(self._on_muse_login_done, outcome, operation)

        threading.Thread(target=wait_for_login, name="muse-sign-in-wait", daemon=True).start()
        try:
            self._muse_modal(dialog)
        finally:
            operation["dialog"] = None
            operation["cancel"].set()
            # The operation remains active until its worker has cancelled and
            # closed the host. A second login must not race that cleanup.

    def _cancel_muse_login(self):
        operation = getattr(self, "_muse_login_operation", None)
        if operation is not None:
            operation["cancel"].set()
            flow = operation["flow"]
            if flow is not None:
                threading.Thread(target=flow.close, name="muse-sign-in-close", daemon=True).start()

    def _open_muse_browser(self, url, parent=None):
        try:
            platform_paths.open_url(url)
        except OSError:
            wx.MessageBox("Couldn't open your browser. Use the address shown in the Muse Code "
                          "sign-in dialog.", "Muse Code Sign-in", wx.OK | wx.ICON_WARNING,
                          parent if parent is not None else self)
            return False
        self._feedback("Muse Code's sign-in page opened in your browser.")
        return True

    def _on_muse_login_done(self, outcome, operation):
        if (self._gone() or self._closing
                or getattr(self, "_muse_login_operation", None) is not operation):
            return
        dialog = operation["dialog"]
        try:
            if dialog is not None and dialog.IsModal():
                dialog.EndModal(wx.ID_OK)
        except RuntimeError:
            pass  # the user closed it before the worker delivered its result
        self._muse_login_operation = None
        messages = {
            "granted": "Muse Code sign-in finished. Checking the account again.",
            "denied": "Muse Code sign-in was declined.",
            "cancelled": "Muse Code sign-in cancelled.",
            "expired": "Muse Code's sign-in code expired. Choose Tools, Sign In, Muse Code to try again.",
            "timeout": "Muse Code sign-in timed out. Choose Tools, Sign In, Muse Code to try again.",
        }
        self._feedback(messages.get(outcome, "Muse Code sign-in did not finish. Choose Tools, "
                                            "Sign In, Muse Code to try again."))
        wx.CallAfter(self._check_muse_sign_in, True)

    def _check_copilot_sign_in(self):
        if self._gone():
            return

        def work():
            try:
                status = copilot_signin.check()
            except Exception as exc:  # noqa: BLE001 - always answer
                status = copilot_signin.SignIn(False, problem=str(exc) or "it failed")
            wx.CallAfter(self._on_copilot_sign_in_result, status)
        try:
            self._pool.submit(work)
        except RuntimeError:
            pass  # closing

    def _on_copilot_sign_in_result(self, status):
        if self._gone():
            return
        text = copilot_signin.describe(status)
        title = "Copilot Sign-in"
        if status.missing or not status.known:
            wx.MessageBox(text, title, wx.OK | wx.ICON_WARNING, self)
            return
        if status.signed_in:
            wx.MessageBox(text, title, wx.OK | wx.ICON_INFORMATION, self)
            return
        answer = ask_yes_no(
            f"{text}\n\nSign in now? A window opens with Copilot's sign-in steps, which may give "
            "you a code to enter on GitHub's sign-in page. When you've finished, The Chat Place "
            "checks again and says so.",
            title, self, default_yes=True)
        if not answer:
            return
        command = copilot_signin.login_command()
        try:
            if command is None:
                raise OSError("Copilot CLI wasn't found")
            # The environment the app's own Copilot chats get, so the account
            # signed in is theirs: no GH_TOKEN or other override can make it
            # look signed in when they aren't (#352).
            process = platform_paths.run_in_terminal(
                command, "sign-in-copilot.command", "Signing in to GitHub Copilot CLI.",
                env=platform_paths.copilot_child_environment(),
                clear=platform_paths.COPILOT_OVERRIDE_VARS,
                clear_prefixes=platform_paths.COPILOT_OVERRIDE_PREFIXES,
                export=("COPILOT_HOME", "GH_HOST"))
        except OSError as exc:
            wx.MessageBox(f"Couldn't start the sign-in: {exc}", APP_NAME,
                          wx.OK | wx.ICON_ERROR, self)
            return
        self._feedback("Signing in, in a new window. The Chat Place checks again when you've "
                       "finished.")
        self._check_sign_in_after(
            process, lambda: copilot_signin.check().signed_in,
            check=self._check_copilot_sign_in)

    def _turn_problem(self, session_id: str, text: str) -> str:
        """A Claude turn's error in plain words. When the sign-in runs out,
        every chat that's working stops with it: the first says what to do,
        the others only that they stopped too (#1009)."""
        if not signin.ran_out(text):
            return usage.friendly_error(text)
        stopped = self._sign_in_stopped
        if session_id not in stopped:
            stopped.append(session_id)
        return (usage.friendly_error(text) if stopped[0] == session_id
                else "It stopped too, as your Claude Code sign-in has ended.")

    def _sign_in_stopped_words(self) -> str:
        """The chats that stopped as the sign-in ran out, for once you've
        signed in again. Nothing is sent again by itself: part of the work
        may be done."""
        titles = [own.title for own in map(self.store.get, self._sign_in_stopped) if own]
        self._sign_in_stopped = []
        if not titles:
            return ""
        return ("\n\nStopped when your sign-in ended: " + "; ".join(titles) + ".\n"
                + ("Load it" if len(titles) == 1 else "Load each one")
                + " and send a message to carry on.")

    def _warn_sign_in_ends(self, status):
        """Once a day, from a few days ahead (#1009)."""
        today = date.today()
        if status.ending is None or not status.ending.near(today) or self._sign_in_warned == today:
            return
        self._sign_in_warned = today
        self._feedback(f"{status.ending.words(today)} To renew it, choose Tools, Sign In, "
                       "Claude Code.")

    def _check_sign_in(self, manual: bool):
        if self._gone():
            return
        if not manual:
            # And once a day while The Chat Place stays open, for its end.
            self._startup_sign_in = wx.CallLater(SIGN_IN_CHECK_MS, self._check_sign_in,
                                                 manual=False)

        def work():
            try:
                status = signin.check_with_ending()
            except Exception as exc:  # noqa: BLE001 - always answer
                status = signin.SignIn(False, problem=str(exc) or "it failed")
            wx.CallAfter(self._on_sign_in_result, status, manual)
        try:
            self._pool.submit(work)
        except RuntimeError:
            pass  # closing

    def _on_sign_in_result(self, status, manual: bool):
        if self._gone():
            return
        text = signin.describe(status)
        if status.known:
            # Which models are offered (#722): Fable on a plan that has it.
            self.claude_plan = (status.plan if status.signed_in and status.subscription
                                else "")
        if not manual:
            # At start-up, only a problem is news, and not over the list.
            if getattr(self, "_sign_in_asked", False):
                return
            if status.missing:
                first = re.split(r"(?<=\.) ", status.problem, maxsplit=1)[0]
                self._feedback(f"{first} To install it, choose "
                               "Tools, Sign In, Claude Code.")
            elif status.known and not (status.signed_in and status.subscription):
                self._feedback(f"{text} To sign in, choose "
                               "Tools, Sign In, Claude Code.")
            else:
                self._warn_sign_in_ends(status)
            return
        self._sign_in_asked = False
        if status.missing:
            self._offer_install(text)
            return
        if not status.known:
            wx.MessageBox(text, "Claude Code Sign-in", wx.OK | wx.ICON_WARNING, self)
            return
        started, self._sign_in_started = self._sign_in_started, False
        if status.signed_in and status.subscription:
            ending, today = status.ending, date.today()
            # Claude Code can still call itself signed in once it has run out,
            # so a chat that stopped for it counts for more.
            ended = bool(self._sign_in_stopped) and not started
            if ended:
                text = "Your Claude Code sign-in has ended."
            elif ending is not None:
                text += f"\n\n{ending.words(today)}"
            if not ended and (ending is None or not ending.near(today)):
                wx.MessageBox(text + self._sign_in_stopped_words(), "Claude Code Sign-in",
                              wx.OK | wx.ICON_INFORMATION, self)
                return
        answer = ask_yes_no(
            f"{text}\n\nSign in {'again ' if status.signed_in and status.subscription else ''}"
            "now? A window opens, and your browser shows Claude's sign-in "
            "page. When you've finished, The Chat Place checks again and says so.",
            "Claude Code Sign-in", self, default_yes=True)
        if not answer:
            return
        command = signin.login_command()
        try:
            if command is None:
                raise OSError("Claude Code wasn't found")
            process = platform_paths.run_in_terminal(
                command, "sign-in-claude-code.command", "Signing in to Claude Code.",
                env=child_environment(), clear=STRIPPED_VARS,
                clear_prefixes=SESSION_INJECTED_PREFIXES)
        except OSError as exc:
            wx.MessageBox(f"Couldn't start the sign-in: {exc}", APP_NAME,
                          wx.OK | wx.ICON_ERROR, self)
            return
        self._feedback("Signing in, in a new window. The Chat Place checks again when you've "
                       "finished.")

        self._sign_in_started = True
        renewing = status.signed_in and status.subscription

        def signed_in():
            if renewing:  # signed in already: done once its end, if known, has moved
                return signin.check_with_ending().ending != status.ending
            status = signin.check()
            return status.signed_in and status.subscription
        self._check_sign_in_after(process, signed_in)

    def _offer_install(self, text: str):
        """Claude Code isn't there, or isn't one The Chat Place can use:
        offer to run its native installer in a window of its own."""
        answer = ask_yes_no(
            f"{text}\n\nInstall Claude Code now? A window opens and runs its native installer "
            "from claude.ai. When it's finished, The Chat Place checks the sign-in again.",
            "Claude Code Sign-in", self, default_yes=True)
        if not answer:
            return
        try:
            process = platform_paths.start_claude_install(env=child_environment())
        except OSError as exc:
            wx.MessageBox(f"Couldn't start the installer: {exc}", APP_NAME,
                          wx.OK | wx.ICON_ERROR, self)
            return
        self._feedback("Installing Claude Code, in a new window. The Chat Place checks again "
                       "when it's finished.")
        self._check_sign_in_after(process, lambda: bool(platform_paths.find_claude().path))

    def _check_sign_in_after(self, process, done, check=None):
        """Check the sign-in again, and say the result, once a window The
        Chat Place opened is finished: when its process ends on Windows, or
        on a Mac (where Terminal runs it, out of reach) once ``done()`` says
        so, for up to ten minutes. Its own thread, not the pool's: a wait
        this long would hold up the list's refreshes."""
        def closing():
            try:
                return not self or self._closing
            except RuntimeError:
                return True  # the window is already gone

        def wait():
            if process is not None:
                process.wait()
            else:
                deadline = time.monotonic() + 600
                while not closing() and time.monotonic() < deadline:
                    time.sleep(5)
                    if not closing() and done():
                        break
            # Said even when it never finished, so the promise to check is kept.
            if not closing():
                if check is None:
                    wx.CallAfter(self._check_sign_in, manual=True)  # the result, said
                else:
                    wx.CallAfter(check)
        threading.Thread(target=wait, name="sign-in-wait", daemon=True).start()

    def on_about(self, _event=None):
        wx.MessageBox(
            # Which build too ("0.6.4, build bld05 (commit 487a6d67 on …)"),
            # so one test build is never taken for another.
            f"{APP_NAME} version {build_info.describe()}\n\nA home for your AI chats: keyboard and "
            "screen reader friendly, with Claude, Codex, GitHub Copilot and Muse Code in one session list. "
            "Replies use your sign-in with the selected provider.\n\n"
            "An independent project by Kelly Ford and other contributors, not made, sponsored or endorsed by "
            "Anthropic, OpenAI, Microsoft, GitHub or Meta. Claude and Claude Code are trademarks of Anthropic; "
            "ChatGPT and Codex are OpenAI products; GitHub Copilot is a product of GitHub, a Microsoft company; "
            "Muse Code is a product of Meta.\n\n"
            "Questions and bug reports: support@theideaplace.net",
            f"About {APP_NAME}", wx.OK | wx.ICON_INFORMATION, self)

    # ------------------------------------------------------------- keyboard

    #: Keys that go to the top or bottom of a list, and which end each means.
    _LIST_END_KEYS = {wx.WXK_UP: "top", wx.WXK_HOME: "top",
                      wx.WXK_DOWN: "bottom", wx.WXK_END: "bottom",
                      # The numpad's, with Num Lock off (#714 review).
                      wx.WXK_NUMPAD_UP: "top", wx.WXK_NUMPAD_HOME: "top",
                      wx.WXK_NUMPAD_DOWN: "bottom", wx.WXK_NUMPAD_END: "bottom"}

    def _list_end_cue(self, event: wx.KeyEvent, key: int, focus) -> None:
        """The Reached the end of a list sound (#714), as QuickMail has it:
        Up or Home on the first row of the session list or the messages list,
        Down or End on the last, unmodified, moves nothing, and without a
        sound sounded like a key that didn't register. Once per press: a key
        held down repeats, and the cue waits for it to be let go
        (_on_list_key_up). An empty list says it's empty already."""
        end = self._LIST_END_KEYS.get(key)
        if (end is None or focus not in (self.session_list, self.chat_list)
                or event.HasAnyModifiers()):
            self._list_end_held = None
            return
        count, row = focus.GetCount(), focus.GetSelection()
        if count == 0 or row == wx.NOT_FOUND or row != (0 if end == "top" else count - 1):
            self._list_end_held = None
            if focus is self.chat_list and row != wx.NOT_FOUND:
                self._topic_cue(key, row)  # it moves: into another topic, say (#780)
            return
        if self._list_end_held == (focus, key):
            return  # the same key, still held
        self._list_end_held = (focus, key)
        self._sound(sound_events.LIST_END)

    def _on_list_key_up(self, event: wx.KeyEvent):
        self._list_end_held = None
        self._no_reply_box_held = None
        event.Skip()

    #: What Shift makes of each digit key on a US keyboard.
    _SHIFTED_DIGITS = dict(zip(map(ord, ")!@#$%^&*("), "0123456789"))

    def _shifted_digit_command(self, event: wx.KeyEvent, key: int) -> bool:
        """Ctrl+Shift with a digit (Usage and Spending's Ctrl+Shift+4) on
        Linux. GTK's accelerator compares what Shift makes of the key ("$"),
        so the menu's Ctrl+Shift+4 never matched, and the "$" was typed into
        the reply box instead (found by tools/orca_speech.py). Windows and a
        Mac match the accelerator themselves. Keyboards that put other
        characters on the digits' shifted keys aren't covered.

        Ctrl+Shift+U (Usage and Context) too: in a text box, GTK takes it to
        type a character by its number, and typed a "u" (found the same way)."""
        if not (gtk_a11y.IS_LINUX and event.ControlDown() and event.ShiftDown()
                and not event.AltDown()):
            return False
        # wxGTK usually reports a key down by the unshifted key ("4"), and
        # GTK's own accelerator then misses it because Shift made it "$";
        # some setups report the "$" itself. Either way it's the digit.
        typed = "U" if key in (ord("U"), ord("u"), wx.WXK_CONTROL_U) else (
            chr(key) if ord("0") <= key <= ord("9") else self._SHIFTED_DIGITS.get(key))
        # Joined, not written out: the key as the keymap names it, never said.
        command_id = self.keymap.command_for("+".join(("Ctrl", "Shift", typed))) if typed else None
        if not command_id:
            return False
        self._run_command(command_id)
        return True

    #: Keys a GTK list takes for itself: its quick search (Ctrl+F), and the
    #: next and previous row (Ctrl+N, Ctrl+P). With Shift too, so that Caps
    #: Lock or a command there can't fall to the list either.
    _GTK_LIST_KEYS = frozenset("FNP")

    def _gtk_list_command(self, event: wx.KeyEvent, focus) -> bool:
        """A command whose key a GTK list would take before the menu's
        accelerator (#1012): in the session list, Ctrl+F opened GTK's own
        search box, not Find Sessions. By the keymap, so a key you've chosen
        for a command works there too; a key with no command is the list's."""
        if not (gtk_a11y.IS_LINUX and focus is not None
                and (focus is self.session_list or focus is self.chat_list)):
            return False
        pressed = event_key(event)
        if not (event.ControlDown() and pressed.rpartition("+")[2] in self._GTK_LIST_KEYS):
            return False
        command_id = self.keymap.command_for(pressed)
        if command_id is None:
            return False
        self._run_command(command_id)
        return True

    def _on_char_hook(self, event: wx.KeyEvent):
        """A key anywhere in the window. A command it runs in the session list
        acts on the row you're on: no menu is involved, whatever chat one
        captured a moment ago (a Mac's capture outlasts its menu, #954)."""
        self._chat_arrival.key(event)
        before, self._key_command = self._key_command, True
        try:
            self._window_key(event)
        finally:
            self._key_command = before

    def _window_key(self, event: wx.KeyEvent):
        if self._menu_open and gtk_a11y.IS_LINUX:
            # A menu has the keyboard. On Windows it never gets here, but
            # GTK passes the window its keys first: Escape, meant to close
            # the menu bar, went back to the session list instead and the
            # menu bar stayed open (#230, found by tools/orca_speech.py).
            event.Skip()
            return
        key = event.GetKeyCode()
        focus = wx.Window.FindFocus()
        ctrl = event.ControlDown()
        in_session = focus is not None and focus is not self.session_list and \
            self._is_in_session_view(focus)
        # Go to Express goes one way and then the other, so a key held a
        # moment too long would flip to and fro (#824). Taken here, before
        # the menu's accelerator; a Mac's menu bar takes it before this.
        if (self.keymap.command_for(event_key(event)) == "go_to_express"
                and self._express_key_held(event)):
            return
        if self._shifted_digit_command(event, key):
            return
        if self._gtk_list_command(event, focus):
            return
        # Before anything else, and without taking the key: it goes on as usual.
        self._list_end_cue(event, key, focus)
        # The window's access keys, from anywhere in it (#795): before
        # Windows' dialog manager, GTK or a list's type-ahead can have them.
        if self._window_access_key(event):
            return
        if (self._express_open and focus is self.chat_list
                and self._express_key(event, key, ctrl)):
            return  # Express navigation, reply, copy, hide and permanent deletion

        if key in (wx.WXK_RETURN, wx.WXK_NUMPAD_ENTER):
            if ctrl and event.AltDown() and not event.ShiftDown():
                # Steer (#238, #239). Checked first, so it can never become
                # a plain Send (Ctrl+Enter) or Properties (Alt+Enter).
                if focus is self.reply_text:
                    self.on_steer()
                    return
                if focus is self.chat_list and self._selected_queued() is not None:
                    self.steer_queued()
                    return
            # A command on an Enter key (Properties' Alt+Enter, #214, or one
            # you chose, #635). Here rather than left to the menu's
            # accelerator: this hook runs first, and Enter in the messages
            # list below would read the message instead.
            pressed = "+".join([name for name, down in (
                ("Ctrl", ctrl), ("Alt", event.AltDown()), ("Shift", event.ShiftDown())) if down]
                + ["Enter"])
            command_id = self.keymap.command_for(pressed)
            if command_id is not None:
                self._run_command(command_id)
                return
            if ctrl and focus is self.reply_text:
                if event.ShiftDown():
                    self.on_send_and_save()  # #131
                else:
                    self.on_send()
                return
            if ctrl and focus is self.chat_list and self._selected_queued() is not None:
                self.send_queued_now()  # Send Now on a queued message
                return
            if (ctrl and not event.AltDown() and not event.ShiftDown()
                    and self._says_no_reply_box(focus, key)):
                return
            if not ctrl and not event.AltDown() and focus is self.session_list:
                self.on_open_session()
                return
            if not ctrl and focus is self.chat_list:
                self.on_read_message()
                return
            if press_focused_button_on_a_mac(event):
                # Return did nothing on Send and the rest on a Mac.
                return
        if (sys.platform == "darwin" and self.keymap.key(_RETRY.id) == _RETRY.key
                and key == ord("Z") and ctrl and event.ShiftDown()
                and not event.AltDown() and focus is self.chat_list):
            # Retry from Here (#468) on a Mac, only from the messages list:
            # Cmd+Shift+Z is Redo there, so it can't be a menu accelerator.
            wx.CallAfter(self.on_rewind_to_here)
            return
        if (key == wx.WXK_INSERT and event.ShiftDown() and not ctrl
                and focus is self.reply_text):
            # Shift+Insert pastes like Ctrl+V, so a picture is attached
            # rather than dropped into the text.
            self.reply_text.Paste()
            return
        if key == wx.WXK_F6 and not ctrl and not event.AltDown():
            self.cycle_focus(forward=not event.ShiftDown())
            return
        if self._is_menu_key(event) and focus in (self.session_list, self.chat_list):
            # Opened here, on key-down, rather than left to Windows (#89).
            # The session list had no menu of its own, so Windows took
            # Shift+F10 as F10 and started the menu bar: focus went to the
            # File menu for a moment and a screen reader said so.
            if focus is self.session_list:
                self._on_session_menu()
            else:
                self._on_message_menu()
            return
        if self.status_parts.contains(focus) and not ctrl and key in (
                wx.WXK_LEFT, wx.WXK_RIGHT, wx.WXK_HOME, wx.WXK_END):
            # Between the status bar's parts, as in QuickMail.
            self.status_parts.move(focus, -1 if key in (wx.WXK_LEFT, wx.WXK_HOME) else 1,
                                   to_end=key in (wx.WXK_HOME, wx.WXK_END))
            return
        if key == wx.WXK_TAB and not ctrl and self.status_parts.contains(focus):
            # The status bar isn't in the panel's Tab order, so wx would leave
            # Tab nowhere to go. It sits after everything else: Tab wraps to
            # the session list, Shift+Tab goes back to the last control.
            if event.ShiftDown():
                self.refresh_btn.SetFocus()
            else:
                self.focus_sessions()
            return
        if key == wx.WXK_ESCAPE and in_session:
            self.focus_sessions()
            self._settle_aim(say=True)  # a new topic you wrote nothing in (#780)
            return
        if key == wx.WXK_ESCAPE and focus is self.session_list and self._session_search:
            self._set_session_search("")
            return
        if key == wx.WXK_BACK and not ctrl and focus is self.chat_list:
            self.focus_sessions()
            self._settle_aim(say=True)
            return
        if (key == wx.WXK_TAB and focus is self.chat_list and not ctrl
                and not event.AltDown() and not event.ShiftDown()):
            self._aim_from_row()  # from a topic's row to its reply box (#780)
            event.Skip()
            return
        if (key == wx.WXK_DELETE and focus is self.session_list
                and not ctrl and not event.AltDown()):
            if event.ShiftDown():
                self.on_delete_permanently()  # as Shift+Delete is in Explorer
            else:
                self.on_hide()
            return
        if (key == wx.WXK_DELETE and focus is self.chat_list and event.ShiftDown()
                and not ctrl and not event.AltDown() and self._on_topic_row()):
            self.on_delete_topic()  # as Shift+Delete is on a session's row
            return
        if key == wx.WXK_DELETE and focus is self.chat_list \
                and self._selected_queued() is not None:
            self.remove_queued()
            return
        if (ctrl and key in (ord("C"), ord("c")) and not event.AltDown()
                and focus is self.chat_list):
            if event.ShiftDown():
                self.copy_last_code_block()
            else:
                self._copy_message()
            return
        if (ctrl and event.ShiftDown() and key in (ord("B"), ord("b"))
                and not event.AltDown() and focus is self.chat_list):
            self.on_code_blocks()  # straight to the list, as Ctrl+Shift+C copies the last one
            return
        event.Skip()

    @staticmethod
    def _is_menu_key(event: wx.KeyEvent) -> bool:
        """Shift+F10 or the Applications key, the keyboard's right-click."""
        key = event.GetKeyCode()
        plain = not event.ControlDown() and not event.AltDown()
        return plain and ((key == wx.WXK_F10 and event.ShiftDown())
                          or (key == wx.WXK_WINDOWS_MENU and not event.ShiftDown()))

    # F6 and Shift+F6 (#10), as in QuickMail: the window's parts in order,
    # wrapping round. The reply stop is the reply box for The Chat Place's own
    # sessions, the "About replying" note for desktop ones, and is skipped
    # when nothing is loaded.
    PANE_SESSIONS, PANE_MESSAGES, PANE_REPLY, PANE_STATUS = range(4)

    def _panes(self) -> List[int]:
        panes = [self.PANE_SESSIONS, self.PANE_MESSAGES]
        if self._open is not None or self._express_open:
            panes.append(self.PANE_REPLY)
        panes.append(self.PANE_STATUS)
        return panes

    def _current_pane(self) -> int:
        focus = wx.Window.FindFocus()
        if focus is self.session_list:
            return self.PANE_SESSIONS
        if focus is self.chat_list:
            return self.PANE_MESSAGES
        if self.status_parts.contains(focus):
            return self.PANE_STATUS
        # Anything else in the window comes after the messages in Tab order:
        # the reply area, its buttons, Show tool activity, New and Refresh.
        return self.PANE_REPLY if focus is not None else self.PANE_SESSIONS

    def cycle_focus(self, forward: bool = True):
        panes = self._panes()
        current = self._current_pane()
        if current not in panes:  # the reply stop, with nothing loaded
            current = self.PANE_MESSAGES
        step = 1 if forward else -1
        self.focus_pane(panes[(panes.index(current) + step) % len(panes)])

    def focus_pane(self, pane: int):
        if pane == self.PANE_SESSIONS:
            self.focus_sessions()
        elif pane == self.PANE_MESSAGES:
            self.focus_messages()
        elif pane == self.PANE_REPLY:
            self.focus_reply()
        else:
            self.focus_status()

    def focus_status(self):
        """Ctrl+9, and the last F6 stop: the status bar's first part."""
        self.status_parts.focus_first()

    @staticmethod
    def no_reply_box_text() -> str:
        """Said for Alt+Y or Ctrl+Enter in a chat with no reply box (bld13),
        with Go to Reply's key as you have it (#635), Cmd on a Mac."""
        return ("This chat has no reply box: it can't be replied to here. "
                f"{key_name(your_key('Ctrl+3'))} goes to About replying, which says why "
                "and what you can do.")

    def _says_no_reply_box(self, focus, key: int) -> bool:
        """Ctrl+Enter in the open chat when it can't be replied to here: say
        so, and leave focus where it is (bld13's acceptance test, where
        Ctrl+Enter did nothing). Alt+Y says the same from anywhere in the
        window, through the window's access keys (``_window_access_key``).
        Only from the chat itself, its messages list or the About replying
        area where the reply box would be: from the session list the row may
        be another chat. Not from a box you can type in, which may want the
        key, nor Ctrl+Enter from Open in Claude or Continue Here, which a
        button takes as Enter and is pressed by. Once per press: a key held
        down repeats, and the rest are taken quietly until it's let go, focus
        moves or the window loses focus. On a Mac every press is said: no
        key-up comes for Return while Command is held. True if the key was
        taken."""
        if self._open is None or self._can_edit(self._open) or not self.desktop_reply.IsShown():
            return False
        if isinstance(focus, wx.TextCtrl) and focus.IsEditable():
            return False
        if focus is None or not (focus is self.chat_list
                                 or self._is_within(focus, self.desktop_reply)):
            return False
        if key in (wx.WXK_RETURN, wx.WXK_NUMPAD_ENTER) and isinstance(focus, wx.Button):
            return False
        if wx.Platform == "__WXMAC__" or self._no_reply_box_held != (focus, key):
            self._no_reply_box_held = (focus, key)
            self._feedback(self.no_reply_box_text())
        return True

    def _forget_no_reply_box_key(self, event=None):
        """A key held for _says_no_reply_box is let go of as far as it's
        concerned when focus moves or the window loses focus: its key-up may
        go elsewhere (Alt+Tab before letting go), and the next press would be
        taken without a word."""
        self._no_reply_box_held = None
        if event is not None:
            event.Skip()

    def _bind_no_reply_box_keys(self) -> None:
        """Letting go of a key lets the no-reply-box line be said again
        (``_says_no_reply_box``), as does focus moving or the window losing
        focus."""
        for control in self.desktop_reply.GetChildren():
            control.Bind(wx.EVT_KEY_UP, self._on_list_key_up)
        # (The window losing focus is seen to in _on_activate.)
        for control in list(self.desktop_reply.GetChildren()) + [self.chat_list]:
            control.Bind(wx.EVT_KILL_FOCUS, self._forget_no_reply_box_key)

    # -- the window's access keys (#795) -------------------------------------

    def _window_access_key(self, event: wx.KeyEvent) -> bool:
        """Alt and one of the window's access keys (``window_keys.KEYS``),
        from wherever the focus is in the window: the lists, the reply area,
        the buttons and the status bar alike. Taken here, before Windows'
        dialog manager or GTK see it: each found a label only from some
        places (not from the reply area's own panel on Windows, #785, nor from
        the status bar, #870), and a hidden one's letter went on to a list's
        type-ahead (#794). dev-notes/main-window-access-keys.md has the design.

        A label's key moves the focus to its control; Show tool activity's
        changes it in place, as Ctrl+T does (#812); a button's presses it and
        leaves the focus where it was. With its control not there now, the
        key says why and the focus stays. A held key acts once. True if the
        key was the window's (and so taken). A Mac has no access keys."""
        if wx.Platform == "__WXMAC__":
            return False
        letter = window_keys.letter_for(event.GetKeyCode(), event.AltDown(),
                                        event.ControlDown(), event.ShiftDown(),
                                        wx.Platform == "__WXMSW__")
        if letter is None:
            return False
        if self._window_key_held(event):
            return True  # held down: it acted on the first press
        live = [entry for entry in window_keys.entries(letter)
                if self._window_key_live(entry)]
        if not live:
            self._feedback(window_keys.reason(letter, self._window_key_state(),
                                              self.no_reply_box_text()))
            return True
        entry = live[0]
        control = getattr(self, entry.control)
        if entry.kind == window_keys.FOCUS:
            if control is self.session_list:
                self._focus_open_row()
            elif control is self.chat_list:
                self.focus_messages()
            else:
                if control is self.reply_text:
                    self._aim_from_row()  # as Tab does (#780)
                control.SetFocus()
        elif entry.kind == window_keys.TOGGLE:
            self._run_command("show_tool_activity")
        elif control is self.reply_claude_btn:
            # The open chat's, not the session list's row you may be on: the
            # button's handler takes the selected row when the list has the
            # focus, as it never did when a click had moved the focus to it.
            self.on_open_in_claude(info=self._open)
        elif control is self.continue_btn:
            self.on_continue_here(source=self._open)
        elif control is self.attach_btn:
            self.on_attach_files(return_to=wx.Window.FindFocus())
        elif control is self.send_btn:
            # Ctrl+Enter's and the button's send ends in the reply box; Alt+D
            # leaves you where you were, as the other button keys do.
            self.on_send(keep_focus=True)
        else:
            # The button's own handler, as a click would run it, without the
            # click's moving the focus to it.
            pressed = wx.CommandEvent(wx.wxEVT_BUTTON, control.GetId())
            pressed.SetEventObject(control)
            control.GetEventHandler().ProcessEvent(pressed)
        return True

    def _window_key_held(self, event: wx.KeyEvent) -> bool:
        """Whether this press of a window key is a held key repeating. wxGTK
        never says so (as Go to Express found, ``_express_key_held``), so on
        Linux the key is asked after until it's let go; without this, a held
        Alt+A turned tool activity on and off at the repeat rate. Nor is
        IsAutoRepeat asked there: its flag is never set by wxGTK, and on CI
        a first press now and then came back as a repeat and did nothing."""
        if not gtk_a11y.IS_LINUX and event.IsAutoRepeat():
            return True
        if self._window_held is not None:
            # Asked now too, not only by the timer: let go before it noticed,
            # this is a new press.
            if self._key_down(self._window_held):
                return True
            self._window_held = None
        if gtk_a11y.IS_LINUX:
            self._window_held = event.GetKeyCode()
            self._later(50, self._window_check_held)
        return False

    def _window_check_held(self):
        if self._gone():
            return
        if self._window_held is not None and self._key_down(self._window_held):
            self._later(50, self._window_check_held)
        else:
            self._window_held = None

    @staticmethod
    def _key_down(key_code: int) -> bool:
        """Whether ``key_code`` is down now; False when wx can't tell (under
        Wayland), so each press counts."""
        try:
            return bool(wx.GetKeyState(key_code))
        except Exception:  # noqa: BLE001 - wx can't tell here: taken as let go
            return False

    def _window_key_live(self, entry) -> bool:
        """Whether ``entry``'s control is there to act on: shown, with every
        panel it's in, and enabled (_control_there)."""
        return self._control_there(getattr(self, entry.control))

    def _window_key_state(self) -> str:
        """What the messages list holds, for ``window_keys.reason``."""
        if self._open is None:
            return window_keys.EXPRESS if self._express_open else window_keys.NO_CHAT
        return window_keys.OWN if self.own_reply.IsShown() else window_keys.READ_ONLY

    def _focus_open_row(self) -> None:
        """Alt+L: the focus in the session list, on the open chat's row
        (#830), or Express's row when Express is open; on the row you were on
        if the list doesn't have the open chat's (no chat is open, or the view
        or filter leaves it out). Read once: the list control moves the focus
        and the row together (``focus_on``, #876). It
        replaces #933's wait of 150 ms between selecting the row and focusing
        the list, which rested on timing (dev-notes/main-window-access-keys.md,
        section 7)."""
        self.focus_sessions(
            EXPRESS_KEY if self._express_open else self._open.key if self._open else None)

    @staticmethod
    def _is_within(window, panel) -> bool:
        while window is not None:
            if window is panel:
                return True
            if window.IsTopLevel():
                return False
            window = window.GetParent()
        return False

    def _is_in_session_view(self, window) -> bool:
        """True for the messages list, the reply area and the controls after
        them (everything but the sessions list)."""
        return window is not None and window.GetTopLevelParent() is self

    def _copy_message(self):
        message = self._selected_message()
        if message is None:
            return
        if self._copy_text(message.copy_text()):  # without its cost line (#692)
            self._feedback("Message copied.")
        else:
            self._feedback("Couldn't open the clipboard.")

    # ---------------------------------------------------------------- close

    def _on_close(self, event: wx.CloseEvent):
        # Chats kept open only for Claude's checks for later (#749) aren't
        # work running: they're named apart, in the same question, with the
        # same answers and default.
        scheduled = self._scheduled_chat_count()
        count = self._running_turn_count() - scheduled
        waiting = self._relay_waiting_text()
        if (count or waiting or scheduled) and event.CanVeto():
            queued = (bool(self._queued) or bool(self._muse_queued)
                      or any(state.queued for state in self._codex_states.values())
                      or any(getattr(runner, "steering", ()) for runner in self._runners.values()))
            if count:
                question = (f"Work is running in {count} Chat Place session"
                            f"{'s' if count != 1 else ''}. Quit anyway? The running turn"
                            f"{'s' if count != 1 else ''} will be stopped"
                            f"{', and messages still waiting will not be sent.' if queued else '.'}")
                if waiting:
                    question += f" {waiting[0].upper()}{waiting[1:]} will not be sent."
                if scheduled:
                    question += f" {scheduled_waits.quit_words(scheduled)}"
            elif scheduled:
                question = f"{scheduled_waits.quit_words(scheduled)} Quit anyway?"
                if waiting:
                    question += f" {waiting[0].upper()}{waiting[1:]} will not be sent."
            else:
                # Not a running turn (#248): a reply forwarded to a Codex
                # chat that is still getting ready, held only in memory.
                question = (f"{waiting[0].upper()}{waiting[1:]} is waiting for that chat to be "
                            "ready. Quit anyway? It will not be sent.")
            answer = ask_yes_no(question, f"Quit {APP_NAME}", self)
            if not answer:
                event.Veto()
                return
        # Closing cancels one still queued and can cut a running one short, so
        # the folder could be left half restored with nothing said (#468).
        if self._rewinding_files and event.CanVeto() and not ask_yes_no(
                "Retry from Here is still putting files back. Quit anyway? It may not finish, "
                "so some files may go back and others not; check them before carrying on.",
                f"Quit {APP_NAME}", self):
            event.Veto()
            return
        export_job = getattr(self, "_export_many_job", None)
        if export_job is not None and not export_job.get("listing"):
            if event.CanVeto() and not ask_yes_no(
                    "Chats are being exported. Quit anyway? Files already written stay.",
                    f"Quit {APP_NAME}", self):
                event.Veto()
                return
            export_job["cancel"] = True   # stopped before the next chat (#462 review)
        job = getattr(self, "_backup_job", None)
        if job is not None:
            kind = ("A restore" if job.get("restore") else
                    "A scheduled backup" if job.get("scheduled") else "A backup")
            if event.CanVeto() and not ask_yes_no(
                    f"{kind} is running. Quit anyway? It will be stopped"
                    + ("; chats already restored stay." if job.get("restore")
                       else ", and nothing saved."),
                    f"Quit {APP_NAME}", self):
                event.Veto()
                return
            # Stopped between chunks, which removes the unfinished archive;
            # a few seconds at most, for one large file to finish.
            job["cancel"] = True
            if job.get("thread") is not None:
                job["thread"].join(timeout=10)
        self._closing = True
        self._cancel_muse_login()
        for cancelled in self._muse_monitors.values():
            cancelled.set()
        self._muse_monitors.clear()
        self._muse_turn_seen.clear()
        self._muse_turn_ids.clear()
        self._muse_answered.clear()
        self._muse_announced.clear()
        self._muse_compacting.clear()
        monitor = getattr(self, "_muse_monitor_thread", None)
        if monitor is not None:
            monitor.close()  # its thread ends; nothing more is delivered
        runners = list(self._runners.values())
        for runner in runners:
            runner.cancel()
        # So how each turn ended is queued before the window goes, and saved
        # (#545). Cancelling kills the process, so this is usually at once.
        deadline = time.monotonic() + 1.0
        for runner in runners:
            runner.join(max(0.0, deadline - time.monotonic()))
        self.stop_timers()
        self._sound_close()
        speaker.stop()
        speaker.on_problem = None
        speaker.window_announcer = None
        self._notifier.close()  # its icon would keep the app running
        for pool in (self._pool, self._muse_pool, self._muse_stop_pool):
            pool.shutdown(wait=False, cancel_futures=True)
        self._stop_image_work()
        self._close_session_tools()
        self._close_providers()
        self._forget_long_messages()  # no turn of this run will read them now (#625)
        clipboard.keep_after_quit(self)  # what was copied outlives the app (Linux; see there)
        event.Skip()

    def _close_providers(self):
        """Keep backend cleanup alive after wx exits, without blocking it.

        A dedicated worker cannot be cancelled along with queued history reads.
        It never calls wx or schedules a callback to the closing window
        (#184) (#171).
        """
        if self._provider_cleanup is not None:
            return
        controller = self.sessions

        def close():
            try:
                controller.close()
            except Exception:  # noqa: BLE001 - controller already tried every backend
                self._provider_cleanup_failed = True

        self._provider_cleanup = threading.Thread(
            target=close, name="provider-cleanup", daemon=False)
        self._provider_cleanup.start()

    def _gone(self) -> bool:
        """True once the window is destroyed or being destroyed. A Mac
        destroys a window later, at idle time: until then it still looks
        alive, and a queued call or timer tick that reaches it crashes wx."""
        try:
            return not self or self.IsBeingDeleted()
        except RuntimeError:
            return True

    def stop_timers(self):
        """Every timer and delayed call the window has, stopped: none may
        fire once it's gone. A Mac destroys a window later, at idle time,
        and a call that reaches it then can crash the app."""
        self._clear_activity()
        self._list_timer.Stop()
        self._chat_timer.Stop()
        self._link_timer.Stop()
        self._backup_timer.Stop()
        for name in ("_startup_sign_in", "_startup_update_check", "_startup_backup_check",
                     "_startup_update_notice", "_update_notice_wait", "_find_all_timer"):
            timer = getattr(self, name, None)
            if timer is not None:
                timer.Stop()
        for timer in list(self._delayed):
            timer.Stop()
        self._delayed.clear()

    def _later(self, milliseconds: int, call, *args) -> wx.CallLater:
        """``call(*args)`` in ``milliseconds``, as wx.CallLater, but kept so
        stop_timers stops it, and never run once the window is closing or
        gone (#766). A delayed call nothing kept could fire into a window a
        Mac had scheduled for deletion but not yet deleted. The timer is
        returned for tests; one stopped through it stays in ``_delayed``
        until stop_timers, so a caller that needs to cancel one should keep
        its own attribute that stop_timers stops instead."""
        state = {}

        def fire():
            state["fired"] = True
            self._delayed.discard(state.get("timer"))
            if not self._gone() and not self._closing:
                call(*args)
        timer = wx.CallLater(milliseconds, fire)
        # Kept only while still to come: a stand-in that calls at once (as
        # some tests use) has already fired.
        if timer is not None and not state.get("fired"):
            state["timer"] = timer
            self._delayed.add(timer)
        return timer


def _active_top_level() -> Optional[wx.Window]:
    """The active window, or None. ``wx.GetActiveWindow`` on Linux (wxGTK)
    answers with the control that has the focus, not its window, so the main
    window always looked covered by a dialog and an update never installed.
    On a drop-down you came to with Tab it says None there, though the
    window is in front, so what the app said went to another voice than
    Orca's (#996)."""
    active = wx.GetActiveWindow()
    if active is not None:
        return wx.GetTopLevelParent(active)
    if not gtk_a11y.IS_LINUX:
        return None
    return next((window for window in wx.GetTopLevelWindows()
                 if isinstance(window, wx.TopLevelWindow) and window.IsActive()), None)


def _folder_key(cwd: str) -> str:
    """One key per folder, whatever its case or a trailing slash."""
    return os.path.normcase(os.path.normpath(cwd)) if cwd else ""


def _fitting_size(width: int, height: int):
    """The preferred size in design pixels, in the screen's pixels (#185),
    shrunk to fit a small screen (such as 1024 by 768)."""
    try:
        size = dialog_size(None, width, height)
        return (size.width, size.height)
    except Exception:  # noqa: BLE001
        return (width, height)


def _delete_transcript(path, tries: int = 5) -> None:
    """Delete a transcript and its folder (its subagents' transcripts and tool
    output). A background read that was already under way when the session
    was unloaded can hold the file open for a moment, and Windows won't delete
    an open file, so a refusal is tried again briefly before it's reported."""
    if path is None:
        return
    folder = path.with_suffix("")
    for attempt in range(tries):
        try:
            if path.exists():
                path.unlink()
            if folder.is_dir():
                shutil.rmtree(folder)
            return
        except PermissionError:
            if attempt == tries - 1:
                raise
            time.sleep(0.1)


def _sample_message(provider: str = "") -> ChatMessage:
    """A made-up reply for the Message List Columns preview when no message
    is selected, with something to say in every column, from ``provider``'s
    AI ("Codex: Done…"), or Claude when no chat is selected."""
    from ..agents import provider_name
    stamp = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
    return ChatMessage(ASSISTANT, "Done. The tests pass.", stamp, key="sample",
                       cost="Cost: 19 cents",
                       assistant_name=provider_name(provider) if provider else "Claude")


def _sample_session() -> SessionInfo:
    """A made-up session for the Session List Columns preview when none is
    selected, with something to say in every column."""
    return SessionInfo(source=OWN, key="own:sample", title="Example session",
                       cwd="Projects/Example", cli_session_id="", state=NEEDS_YOU,
                       detail="Choose a version number", unread=True,
                       last_activity_ms=int(time.time() * 1000) - 120_000, remote=True,
                       groups=("Work",), favorite=True,
                       last_message="Claude: Which version number should this release be?")
