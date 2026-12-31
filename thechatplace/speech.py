"""Speak announcements through the user's screen reader or a system voice.

Adapted from Image Description Toolkit's ``shared/speech_engine.py`` (Kelly's
own code), which in turn bundles ClaudeSpeak's engine scripts. Changes for
The Chat Place: settings live in ``%APPDATA%/TheChatPlace/speech.json`` and
carry the announcement level (full / summary / silent) and whether turn
endings in every listed session are announced; the temp folder is
``thechatplace-speak``. Speech is on by default, through the screen reader
when one is running, because announcements are the point of this app.

On Windows, JAWS and NVDA are called from this process by
``screen_readers.py``, with NV Access's controller client bundled, because
NVDA doesn't install it and its absence sent every NVDA user to a Windows
voice (#98). When a screen reader is running, a Windows voice never speaks
over it. Windows voices, and VoiceOver and ``say`` on macOS, go through
ClaudeSpeak's engine scripts (TheWorkBench repo), bundled verbatim (IDT's
copy, with its middle-of-the-scale default rates):
``thechatplace/speech/speak-engine.ps1`` and ``speak-engine.sh``. On Linux,
Orca is called from this process by ``orca.py``, and the system voice is
speech-dispatcher, through ``speak-engine-linux.sh``. This module
is the harness around them — settings, engine/voice enumeration, the
detached speaker process, and interruption by killing the previous speaker
before starting the next (the same process model ClaudeSpeak uses for its
Claude Code hook).

Design rules inherited from that investigation, kept on purpose:

* **Screen-reader routes never set voice or rate.** The user already chose
  those in JAWS/NVDA/VoiceOver/Orca; overriding them is an accessibility defect,
  not a feature.
* **Speech never blocks and never raises.** The speaker is a detached hidden
  process; a failure leaves at most ``last-route.log`` in the temp dir.
* **A clean exit only proves something spoke.** ``speech.log`` records which
  route took each screen-reader announcement, because a broken route falling
  back to a system voice is indistinguishable by ear (that's how #98 hid).

No wx imports here: the module is used by the wx app but testable without it.
"""
from __future__ import annotations

import atexit
import itertools
import json
import os
import re
import shutil
import signal
import stat
import subprocess
import sys
import tempfile
import threading
import time
from bisect import bisect_left
from collections import deque
from dataclasses import asdict, dataclass, field, fields
from pathlib import Path
from typing import Callable, Dict, List, Optional

__all__ = [
    "SpeechOption",
    "SpeechSettings",
    "Speaker",
    "RATE_PRESETS",
    "default_options",
    "list_speech_options",
    "strip_for_speech",
    "speaker",
    "ANNOUNCE_FULL",
    "ANNOUNCE_SUMMARY",
    "ANNOUNCE_SILENT",
    "ANNOUNCE_LEVELS",
    "ANNOUNCE_LABELS",
]

from . import platform_paths  # noqa: E402
from .platform_paths import app_data_dir  # noqa: E402

DEFAULT_SETTINGS_PATH = app_data_dir() / "speech.json"

#: Numbers each utterance's file pair (#113). ``time.time_ns()`` alone is not
#: unique: on Windows it ticks every 15.6 ms, so two utterances queued back to
#: back got the same name, and the second overwrote the first's text and
#: config, sometimes while the first engine was still reading them.
_UTTERANCE_NUMBERS = itertools.count()

#: Bytes ``speech.log`` may reach before its older half is dropped.
LOG_LIMIT = 200_000

#: How much is said when a session replies or finishes a turn.
ANNOUNCE_FULL = "full"
ANNOUNCE_SUMMARY = "summary"
ANNOUNCE_SILENT = "silent"
ANNOUNCE_LEVELS = [ANNOUNCE_FULL, ANNOUNCE_SUMMARY, ANNOUNCE_SILENT]
ANNOUNCE_LABELS = {
    ANNOUNCE_FULL: "Full: read the whole reply",
    ANNOUNCE_SUMMARY: "Summary: the session's name and the reply's first sentence",
    ANNOUNCE_SILENT: "Silent: status bar only",
}

#: Preset -> per-engine rate value. Scales differ per engine (OneCore 0.5–6,
#: SAPI -10..10, `say` words per minute), so presets are the shared language
#: and the number is resolved at speak time. "default" means "let the engine
#: decide", and screen-reader routes ignore rate entirely.
RATE_PRESETS = {
    "onecore": {"slow": 1.0, "normal": 3.0, "fast": 4.5, "fastest": 6.0},
    "sapi": {"slow": -5, "normal": 0, "fast": 5, "fastest": 10},
    "say": {"slow": 120, "normal": 175, "fast": 300, "fastest": 450},
    # speech-dispatcher's own scale, -100 to 100 around the voice's default.
    "speechd": {"slow": -40, "normal": 0, "fast": 40, "fastest": 80},
}

RATE_PRESET_LABELS = ["default", "slow", "normal", "fast", "fastest"]

#: Windows notifications while The Chat Place isn't the active window (#20).
NOTIFY_ALL = "all"
NOTIFY_NEEDS_YOU = "needs_you"
NOTIFY_OFF = "off"
NOTIFY_LEVELS = [NOTIFY_ALL, NOTIFY_NEEDS_YOU, NOTIFY_OFF]
NOTIFY_LABELS = {
    NOTIFY_ALL: "When your sessions finish a turn, or any session needs you",
    NOTIFY_NEEDS_YOU: "Only when a session needs you",
    NOTIFY_OFF: "Off",
}

#: How a send on API credits says so (#658).
API_NOTICE_SPEECH = "speech"
API_NOTICE_SOUND = "sound"
API_NOTICES = [API_NOTICE_SPEECH, API_NOTICE_SOUND]
API_NOTICE_LABELS = {
    API_NOTICE_SPEECH: "Say \"Sent on API credits\"",
    API_NOTICE_SOUND: "Play the API credits sound",
}

_SCREEN_READER_ENGINES = {"auto", "jaws", "nvda", "voiceover", "orca"}
#: Seconds a JAWS or NVDA call may take before the screen reader is treated
#: as not answering. Both take the text in well under a tenth of a second.
SCREEN_READER_TIMEOUT = 3.0
#: The first call also imports comtypes, loads NVDA's client and scans the
#: processes, which a busy machine at start-up can make slow.
SCREEN_READER_FIRST_TIMEOUT = 15.0
#: What a hung JAWS or NVDA call is reported as, the same each time, so one
#: hang is one notification.
NOT_ANSWERING = "not spoken: the screen reader isn't answering"
#: The engine settings that speak through JAWS or NVDA from this process (#98).
_WINDOWS_SCREEN_READER_ENGINES = {"auto", "jaws", "nvda"}
#: The engine settings that speak through Orca from this process (Linux).
_LINUX_SCREEN_READER_ENGINES = {"auto", "orca"}
IS_LINUX = sys.platform.startswith("linux")
#: Linux: seconds an answer to "is Orca running" is reused (#418). It's asked
#: only when The Chat Place's own voice is cut off, but announcements can
#: come in a burst.
ORCA_CHECK_SECONDS = 2.0
#: Linux: the longest line, in UTF-8 bytes, handed to ``spd-say -e`` (#418).
#: spd-say reads stdin with ``fgets(line, MAX_LINELEN, stdin)``, and
#: MAX_LINELEN has been 16384 in speech-dispatcher's say.c from 0.8.8 to
#: now, so a longer line reaches it in pieces, and a piece that starts with
#: ``!-!`` is run as a command. Lines are split well under that, at a
#: sentence or word where there is one; the script then escapes each line.
SPEECHD_LINE_BYTES = 8000
#: Full messages open as a formatted page unless you choose plain text. Not
#: on Linux: Orca 48 with WebKitGTK read a page's headings but not its lines
#: when tested, and the plain text box reads by line, word and character.
FORMATTED_BY_DEFAULT = not IS_LINUX
#: What speaks when no screen reader takes an announcement, for the log.
SYSTEM_VOICE = "a Windows voice" if sys.platform == "win32" else "a system voice"


@dataclass
class SpeechOption:
    """One selectable entry for the Speech settings tab."""

    engine: str  # auto | jaws | nvda | onecore | sapi | voiceover | say | orca | speechd
    voice: str  # match string for voice engines, "" otherwise
    label: str  # what the picker shows

    @property
    def is_screen_reader(self) -> bool:
        return self.engine in _SCREEN_READER_ENGINES

    @property
    def has_rate(self) -> bool:
        return self.engine in RATE_PRESETS


def _default_fields() -> List[str]:
    from .sessions import DEFAULT_FIELDS
    return list(DEFAULT_FIELDS)


def _default_message_fields() -> List[str]:
    from .message_columns import DEFAULT_MESSAGE_FIELDS
    return list(DEFAULT_MESSAGE_FIELDS)


def _default_express_fields() -> List[str]:
    from .sessions import DEFAULT_EXPRESS_FIELDS
    return list(DEFAULT_EXPRESS_FIELDS)


def _default_express_order() -> str:
    from .express import DEFAULT_ORDER
    return DEFAULT_ORDER


#: Express (#737): how many chats it shows at most, and the range Settings allows.
EXPRESS_COUNT_DEFAULT = 10
EXPRESS_COUNT_MIN = 1
EXPRESS_COUNT_MAX = 50


@dataclass
class SpeechSettings:
    """What the user chose. Persisted as one small JSON file."""

    announce: str = ANNOUNCE_FULL
    announce_all_sessions: bool = True
    #: Read Kelly's own message back when it's sent or queued (issue #178).
    announce_own: bool = True
    engine: str = "auto"
    voice: str = ""
    rate_preset: str = "default"
    #: Read Full Message opens a formatted page (headings, lists, tables) when
    #: Edge WebView2 (or on Linux WebKitGTK) is there, rather than the plain
    #: text box (issue #190).
    formatted_messages: bool = FORMATTED_BY_DEFAULT
    #: How the session list is sorted (View, Sort Sessions): a value from
    #: ``sessions.SORT_VALUES``. Kept here so the choice survives a restart.
    session_order: str = "status"
    #: Each message's row in the messages list is the whole message in words,
    #: not just its first line (#11, #799).
    full_messages_in_list: bool = True
    #: Which sessions the list showed in releases before the filter (View,
    #: Show Sessions, #32): "all", "needs", "provider:codex", "group:<name>"
    #: and so on. Read once, to make the first filter
    #: (``session_filter.from_old_view``), and kept as it was, so an older
    #: release still finds the view it saved.
    session_view: str = "all"
    #: Which sessions the list shows (View, Show Sessions, Filter Sessions,
    #: #548): ``SessionFilter.to_json``, what's cleared in each category.
    #: None until the first filter is made.
    session_filter: Optional[dict] = None
    #: Windows notifications when The Chat Place isn't the active window: a
    #: value from ``NOTIFY_LEVELS``.
    notifications: str = NOTIFY_ALL
    #: Remote Control for The Chat Place's sessions unless a session says
    #: otherwise (#72).
    remote_control: bool = False
    #: Give The Chat Place's own Claude sessions Claude's task list (#231), as
    #: the desktop app's sessions have it. On unless turned off.
    task_list: bool = True
    #: Claude in Chrome in The Chat Place's Claude chats (#319): True or
    #: False as Settings chose, None to follow whether Claude Code has found
    #: the extension (``chrome_on``).
    claude_in_chrome: Optional[bool] = None
    #: Suggested next messages after each reply in Claude chats (#474). Off
    #: until turned on: it adds a list and an announcement after replies.
    prompt_suggestions: bool = False
    #: The session list's columns, in the order each row reads them (View,
    #: Session List Columns, #134): ids from ``sessions.FIELD_IDS``.
    session_fields: List[str] = field(default_factory=_default_fields)
    #: The messages list's columns, in the order each row reads them (View,
    #: Message List Columns): ids from ``message_columns.MESSAGE_FIELD_IDS``.
    message_fields: List[str] = field(default_factory=_default_message_fields)
    #: One-time Provider-column upgrade (#184). Save this even if the user
    #: removes Provider, so later starts respect that choice.
    provider_column_added: bool = True
    #: One-time Charged to upgrade (#658), kept the same way.
    charged_column_added: bool = True
    #: One-time Cost upgrade (#692), kept the same way.
    cost_column_added: bool = True
    #: Favorite (#312) has been added to saved columns, the session list's,
    #: Express's and the messages list's.
    favorite_column_added: bool = True
    #: "The Chat Place Update Installed" after an update (#141); Settings
    #: turns it off.
    update_installed_notice: bool = True
    #: The version that last started, recorded by installed copies only, so
    #: the first start after an update can say so (#141).
    last_run_version: str = ""
    #: Each portable copy's folder, with the version an update to it was
    #: downloaded to, recorded before it's applied, so that copy can tell its
    #: own update from someone unzipping another (#747). Cleared once that
    #: copy starts on that version or a newer one.
    portable_updates: Dict[str, str] = field(default_factory=dict)
    #: How many recent folders New Session offers (#215); 0 offers none.
    recent_folder_limit: int = 20
    #: How many Claude chats may stay open at once for the checks Claude set
    #: for later (#749), or to stay online for Remote Control (#118): the
    #: rest end with the reply, saying which checks won't run. 0 keeps none
    #: open. Default in ``scheduled_waits.DEFAULT_WAIT_LIMIT``.
    wait_limit: int = 3
    #: How many hours a chat on Remote Control stays online after each turn
    #: (#118), so a message sent from claude.ai or the Claude app starts a
    #: turn. 0 keeps none online between turns. Default in
    #: ``scheduled_waits.DEFAULT_ONLINE_HOURS``.
    online_hours: int = 3
    #: Claude connected tools that new chats start without and that are never
    #: warned about (Connected Tools, Turn Off for New Chats). The server names.
    mcp_off_for_new_chats: List[str] = field(default_factory=list)
    #: None follows native CLI discovery; booleans preserve the user choice (#277).
    codex_enabled: Optional[bool] = None
    codex_read_only: bool = False
    codex_remember_model: bool = False
    codex_last_model: str = ""
    codex_last_effort: str = ""
    #: Local GitHub Copilot CLI history (read-only), opt-in (#352).
    copilot_enabled: bool = False
    #: Muse Code, a preview: off until turned on, as Copilot's was (#701).
    muse_enabled: bool = False
    #: Muse Code chats' git uses OpenSSL (Windows), which works in Muse's
    #: sandbox where Windows' own TLS doesn't. On unless turned off.
    muse_git_openssl: bool = True
    new_session_provider: str = "claude"
    #: Agent conversations (#248): replies may go across by themselves only
    #: once this is on. Each conversation chooses its own turn limit.
    agent_auto_mode: bool = False
    #: How Changed Files marks each line of a change (#174): a value from
    #: app-kit's ``difftext.STYLES``.
    change_marks: str = "words"
    #: Sounds (#250), off until turned on: an update adds no noises nobody asked
    #: for. ``sounds_muted`` is Mute All Sounds, which silences them all at once
    #: and leaves every other choice alone.
    sounds_on: bool = False
    sounds_muted: bool = False
    sound_volume: int = 80
    #: The sound scheme playing: a pack's id (glass, softbell, wood) or one of your own.
    sound_scheme: str = "glass"
    #: Which chats' tools make a sound, and whether others' other sounds play:
    #: values from ``sound_events``.
    sound_tools: str = "loaded"
    sound_others: str = "all"
    #: Schemes by id, as ``sound_events.save_schemes`` writes them: a built-in one only
    #: with what you changed, one of your own with every event (app-kit's SCHEMES.md).
    sound_schemes: dict = field(default_factory=dict)
    #: Windows notifications without Windows' own sound. Only if you choose it: what Windows does
    #: for your notifications is yours to change, and turning on these sounds doesn't change it.
    sound_silent_notifications: bool = False
    #: Look for a newer release a few seconds after starting (Settings). Off
    #: leaves only Help, Check for Updates. The same name and default as
    #: 0.4.1's, which added it, so a choice made there is kept here.
    check_updates_at_start: bool = True
    #: Chats on API credits (#658). How each send says it's on API credits:
    #: API_NOTICE_SPEECH ("Sent on API credits") or API_NOTICE_SOUND (its
    #: own sound, once Sounds has one; until then it's said).
    api_send_notice: str = API_NOTICE_SPEECH
    #: Ask "Send on API credits?" before the first message in each API chat
    #: each time the app runs.
    api_confirm_first: bool = True
    #: Say what each reply on API credits cost ("Reply finished, 6 cents").
    api_say_cost: bool = True
    #: Express (#737): one row at the top of the session list that opens a
    #: list of what each chat is doing. Off until turned on.
    express_enabled: bool = False
    #: How many chats Express shows at most: the ones with the newest activity.
    express_count: int = EXPRESS_COUNT_DEFAULT
    #: Express's own columns, ids from ``sessions.EXPRESS_FIELD_IDS``.
    express_fields: List[str] = field(default_factory=_default_express_fields)
    #: View, Sort Express: one of ``express.ORDER_VALUES``, the same as the
    #: session list unless chosen (#848).
    express_order: str = field(default_factory=_default_express_order)

    def includes_codex(self) -> bool:
        """Only a found native CLI enables discovery, even with an explicit on."""
        if self.codex_enabled is False:
            return False
        from . import platform_paths
        return bool(platform_paths.find_codex())

    def chrome_on(self) -> bool:
        """Whether Claude chats on the subscription get Claude in Chrome
        (#319): Settings' choice, or until one is made, whether Claude Code
        has found the extension, so nobody without it gets tools that can't
        connect."""
        if self.claude_in_chrome is not None:
            return self.claude_in_chrome
        from . import platform_paths
        return platform_paths.claude_chrome_extension_installed()

    @property
    def enabled(self) -> bool:
        return self.announce != ANNOUNCE_SILENT

    def resolved_rate(self):
        """The engine-scale rate number, or None for "engine default"."""
        return RATE_PRESETS.get(self.engine, {}).get(self.rate_preset)

    @classmethod
    def load(cls, path: Optional[Path] = None) -> "SpeechSettings":
        path = path or DEFAULT_SETTINGS_PATH
        try:
            raw = json.loads(Path(path).read_text(encoding="utf-8"))
        except FileNotFoundError:
            return cls()
        except Exception:
            return cls._unreadable()
        if not isinstance(raw, dict):
            return cls._unreadable()
        settings = cls()
        level = str(raw.get("announce", ANNOUNCE_FULL))
        settings.announce = level if level in ANNOUNCE_LEVELS else ANNOUNCE_FULL
        settings.announce_all_sessions = bool(raw.get("announce_all_sessions", True))
        settings.announce_own = bool(raw.get("announce_own", True))
        settings.engine = str(raw.get("engine", "auto")) or "auto"
        settings.voice = str(raw.get("voice", ""))
        preset = str(raw.get("rate_preset", "default"))
        settings.rate_preset = preset if preset in RATE_PRESET_LABELS else "default"
        settings.formatted_messages = bool(raw.get("formatted_messages", FORMATTED_BY_DEFAULT))
        from .sessions import SORT_STATUS, SORT_VALUES
        order = str(raw.get("session_order", SORT_STATUS))
        settings.session_order = order if order in SORT_VALUES else SORT_STATUS
        settings.full_messages_in_list = bool(raw.get("full_messages_in_list", True))
        view = raw.get("session_view", "all")
        settings.session_view = view if isinstance(view, str) and view else "all"
        saved_filter = raw.get("session_filter")
        settings.session_filter = saved_filter if isinstance(saved_filter, dict) else None
        notify = str(raw.get("notifications", NOTIFY_ALL))
        settings.notifications = notify if notify in NOTIFY_LEVELS else NOTIFY_ALL
        settings.remote_control = raw.get("remote_control") is True
        settings.task_list = raw.get("task_list") is not False
        chrome = raw.get("claude_in_chrome")
        settings.claude_in_chrome = chrome if type(chrome) is bool else None
        settings.prompt_suggestions = raw.get("prompt_suggestions") is True
        choice = raw.get("codex_enabled")
        settings.codex_enabled = choice if type(choice) is bool else None
        settings.codex_read_only = raw.get("codex_read_only") is True
        settings.codex_remember_model = raw.get("codex_remember_model") is True
        if settings.codex_remember_model:
            for name in ("codex_last_model", "codex_last_effort"):
                value = raw.get(name)
                if isinstance(value, str) and value.isprintable() and len(value) <= 256:
                    setattr(settings, name, value)
        settings.copilot_enabled = raw.get("copilot_enabled") is True
        settings.muse_enabled = raw.get("muse_enabled") is True
        settings.muse_git_openssl = raw.get("muse_git_openssl") is not False
        settings.new_session_provider = (raw.get("new_session_provider")
                                         if raw.get("new_session_provider") in ("codex", "copilot", "muse")
                                         else "claude")
        settings.agent_auto_mode = raw.get("agent_auto_mode") is True
        from .sessions import clean_fields, FIELD_CHARGED, FIELD_COST, FIELD_PROVIDER, FIELD_TITLE
        settings.session_fields = clean_fields(raw.get("session_fields"))
        if raw.get("provider_column_added") is not True and FIELD_PROVIDER not in settings.session_fields:
            index = (settings.session_fields.index(FIELD_TITLE) + 1
                     if FIELD_TITLE in settings.session_fields else 0)
            settings.session_fields.insert(index, FIELD_PROVIDER)
        # Charged to (#658) once, after Provider (or Title, or first), so a
        # chat on API credits says so; removing it later is remembered.
        if raw.get("charged_column_added") is not True and FIELD_CHARGED not in settings.session_fields:
            fields_now = settings.session_fields
            index = (fields_now.index(FIELD_PROVIDER) + 1 if FIELD_PROVIDER in fields_now
                     else fields_now.index(FIELD_TITLE) + 1 if FIELD_TITLE in fields_now else 0)
            fields_now.insert(index, FIELD_CHARGED)
        # Cost (#692) once, just after Charged to (or where Charged to would
        # go), so what a chat on API credits has spent is in its row;
        # removing it later is remembered.
        if raw.get("cost_column_added") is not True and FIELD_COST not in settings.session_fields:
            fields_now = settings.session_fields
            index = (fields_now.index(FIELD_CHARGED) + 1 if FIELD_CHARGED in fields_now
                     else fields_now.index(FIELD_PROVIDER) + 1 if FIELD_PROVIDER in fields_now
                     else fields_now.index(FIELD_TITLE) + 1 if FIELD_TITLE in fields_now else 0)
            fields_now.insert(index, FIELD_COST)
        settings.update_installed_notice = raw.get("update_installed_notice") is not False
        last = raw.get("last_run_version", "")
        settings.last_run_version = last.strip() if isinstance(last, str) else ""
        from .updater import portable_update_records
        settings.portable_updates = portable_update_records(raw.get("portable_updates"))
        from .workplaces import RECENT_LIMIT, RECENT_MAX
        limit = raw.get("recent_folder_limit", RECENT_LIMIT)
        settings.recent_folder_limit = limit if isinstance(limit, int) \
            and not isinstance(limit, bool) and 0 <= limit <= RECENT_MAX else RECENT_LIMIT
        from .scheduled_waits import DEFAULT_WAIT_LIMIT, MAX_WAIT_LIMIT
        waits = raw.get("wait_limit", DEFAULT_WAIT_LIMIT)
        settings.wait_limit = waits if isinstance(waits, int) \
            and not isinstance(waits, bool) and 0 <= waits <= MAX_WAIT_LIMIT \
            else DEFAULT_WAIT_LIMIT
        from .scheduled_waits import DEFAULT_ONLINE_HOURS, MAX_ONLINE_HOURS
        hours = raw.get("online_hours", DEFAULT_ONLINE_HOURS)
        settings.online_hours = hours if isinstance(hours, int) \
            and not isinstance(hours, bool) and 0 <= hours <= MAX_ONLINE_HOURS \
            else DEFAULT_ONLINE_HOURS
        from .claude_mcp import is_safe_server_name
        names = raw.get("mcp_off_for_new_chats")
        settings.mcp_off_for_new_chats = list(dict.fromkeys(
            n for n in (names if isinstance(names, list) else ())
            if isinstance(n, str) and is_safe_server_name(n)))
        from theideaplace_appkit.difftext import DEFAULT as MARKS_DEFAULT, STYLES as MARKS
        marks = raw.get("change_marks", MARKS_DEFAULT)
        settings.change_marks = marks if marks in MARKS else MARKS_DEFAULT
        from . import sound_events
        settings.sounds_on = raw.get("sounds_on") is True
        settings.sounds_muted = raw.get("sounds_muted") is True
        volume = raw.get("sound_volume")
        settings.sound_volume = (volume if type(volume) is int and volume in sound_events.VOLUMES
                                 else sound_events.DEFAULT_VOLUME)
        if "sound_scheme" in raw or "sound_schemes" in raw:
            scheme_id, saved = raw.get("sound_scheme"), raw.get("sound_schemes")
        else:  # a 0.5 preview's style and choices
            scheme_id, saved = sound_events.migrate(raw.get("sound_style"), raw.get("sound_choices"))
        schemes = sound_events.load_schemes(saved)
        settings.sound_schemes = sound_events.save_schemes(schemes)
        settings.sound_scheme = sound_events.find(schemes, scheme_id if isinstance(scheme_id, str) else "").id
        tools = raw.get("sound_tools")
        settings.sound_tools = (tools if isinstance(tools, str) and tools in sound_events.TOOLS_LABELS
                                else sound_events.TOOLS_LOADED)
        others = raw.get("sound_others")
        settings.sound_others = (others if isinstance(others, str) and others in sound_events.OTHERS_LABELS
                                 else sound_events.OTHERS_ALL)
        settings.sound_silent_notifications = raw.get("sound_silent_notifications") is True
        settings.check_updates_at_start = raw.get("check_updates_at_start") is not False
        # API credits (#658): anything unreadable keeps the side that says more.
        notice = raw.get("api_send_notice")
        settings.api_send_notice = notice if notice in API_NOTICES else API_NOTICE_SPEECH
        settings.api_confirm_first = raw.get("api_confirm_first") is not False
        settings.api_say_cost = raw.get("api_say_cost") is not False
        # Express (#737): off unless turned on; a count out of range is the default.
        settings.express_enabled = raw.get("express_enabled") is True
        count = raw.get("express_count", EXPRESS_COUNT_DEFAULT)
        settings.express_count = (count if type(count) is int
                                  and EXPRESS_COUNT_MIN <= count <= EXPRESS_COUNT_MAX
                                  else EXPRESS_COUNT_DEFAULT)
        from .sessions import clean_express_fields, upgrade_express_fields
        settings.express_fields = upgrade_express_fields(
            clean_express_fields(raw.get("express_fields")), "express_order" not in raw)
        from .message_columns import MESSAGE_FIELD_FAVORITE, clean_message_fields
        settings.message_fields = clean_message_fields(raw.get("message_fields"))
        # Favorite (#312) once, after the title or first on a message, so a
        # favorite says it is; removing it later is remembered.
        if raw.get("favorite_column_added") is not True:
            from .sessions import FIELD_FAVORITE
            for columns in (settings.session_fields, settings.express_fields):
                if FIELD_FAVORITE not in columns:
                    columns.insert(columns.index(FIELD_TITLE) + 1 if FIELD_TITLE in columns else 0,
                                   FIELD_FAVORITE)
            if MESSAGE_FIELD_FAVORITE not in settings.message_fields:
                settings.message_fields.insert(0, MESSAGE_FIELD_FAVORITE)
        from .express import clean_order
        settings.express_order = clean_order(raw.get("express_order"))
        return settings

    #: True when settings.json was there but couldn't be read, so these are
    #: defaults standing in for it. Not a field: never saved. Nothing saves
    #: on its own over such a file (#141), only a choice you make.
    unreadable = False

    @classmethod
    def _unreadable(cls) -> "SpeechSettings":
        settings = cls()
        settings.unreadable = True
        return settings

    def save(self, path: Optional[Path] = None) -> None:
        path = Path(path or DEFAULT_SETTINGS_PATH)
        path.parent.mkdir(parents=True, exist_ok=True)
        # Replaced whole, never left half written: what a newer release saved
        # here (see _unknown_settings) couldn't be kept from a damaged file.
        from .provider_storage import atomic_write_json
        atomic_write_json(path, {**_unknown_settings(path), **asdict(self)})


def _unknown_settings(path: Path) -> dict:
    """Settings in the file that this release doesn't know: ones a newer
    release saved. Saving writes them back as they were, so going back to an
    older release and up again loses none of them (as 0.4.1 does, #611). Read from
    the file each time, as the Settings dialog hands back a copy rather than
    what was loaded."""
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return {}
    if not isinstance(raw, dict):
        return {}
    known = {f.name for f in fields(SpeechSettings)}
    return {name: value for name, value in raw.items() if name not in known}


# ---------------------------------------------------------------------------
# Bundled script location
# ---------------------------------------------------------------------------


def engine_script_names() -> List[str]:
    """The speech scripts this platform runs, which a build must carry."""
    if sys.platform == "win32":
        return ["speak-engine.ps1", "speak-voices.ps1"]
    if IS_LINUX:
        return ["speak-engine-linux.sh"]
    return ["speak-engine.sh", "speak-voices.sh"]


def _script_dir() -> Path:
    if getattr(sys, "frozen", False):
        # `Path(x) or fallback` never reaches the fallback: Path("") is
        # Path("."), which is truthy, so a missing _MEIPASS resolved the
        # scripts against the current working directory. Test the string.
        meipass = getattr(sys, "_MEIPASS", "")
        base = Path(meipass) if meipass else Path(sys.executable).parent
        return base / "thechatplace" / "speech"
    return Path(__file__).resolve().parent / "speech"


# ---------------------------------------------------------------------------
# Enumeration
# ---------------------------------------------------------------------------


#: A Windows voice speaks only when no screen reader is running (#98).
AUTO_LABEL = "Automatic (your screen reader, or a system voice when none is running)"


def default_options() -> List[SpeechOption]:
    """What the picker offers when probing fails or has not finished.

    "Automatic" always works — the running screen reader, else a system
    voice — so a failed probe degrades to fewer choices, never to a broken
    feature.
    """
    options = [
        SpeechOption("auto", "", AUTO_LABEL)
    ]
    if sys.platform == "win32":
        options += [
            SpeechOption("jaws", "", "JAWS screen reader"),
            SpeechOption("nvda", "", "NVDA screen reader"),
        ]
    elif sys.platform == "darwin":
        options += [
            SpeechOption("voiceover", "", "VoiceOver"),
            SpeechOption("say", "", "macOS system voice (default)"),
        ]
    elif IS_LINUX:
        options += [
            SpeechOption("orca", "", "Orca, or a compatible screen reader"),
            SpeechOption("speechd", "", "speech-dispatcher voice (default)"),
        ]
    return options


def _parse_windows_probe(raw: str) -> List[SpeechOption]:
    data = json.loads(raw)
    options = [
        SpeechOption("auto", "", AUTO_LABEL)
    ]

    def _as_list(value):
        # PowerShell 5.1 serialises a one-element array as a bare object.
        if isinstance(value, dict):
            return [value]
        return value or []

    for reader in _as_list(data.get("screenReaders")):
        # "available" means the probe found NVDA's controller client itself.
        # The app ships its own now (#98), so installed is enough; leaving
        # NVDA out of the list, with no reason given, hid the #98 bug.
        usable = reader.get("available") or (
            reader.get("engine") == "nvda" and (reader.get("installed") or reader.get("running")))
        if not usable:
            continue
        name = reader.get("name") or reader.get("engine", "").upper()
        suffix = "" if reader.get("running") else " (not running right now)"
        options.append(
            SpeechOption(reader.get("engine", ""), "", f"{name} screen reader{suffix}")
        )

    for voice in _as_list(data.get("systemVoices")):
        engine = voice.get("engine", "")
        if engine not in ("onecore", "sapi"):
            continue
        display = voice.get("displayName", "") or voice.get("match", "")
        kind = "OneCore" if engine == "onecore" else "SAPI"
        options.append(
            SpeechOption(engine, voice.get("match", display),
                         f"{display} — Windows voice ({kind})")
        )
    return options


def _parse_mac_voices(raw: str) -> List[SpeechOption]:
    """Voices out of ``say -v '?'`` lines, English only (there are 400+)."""
    options: List[SpeechOption] = []
    for line in raw.splitlines():
        match = re.match(r"^(.*?)\s{2,}([a-z]{2}[_-][A-Z]{2})\s+#", line)
        if not match:
            continue
        name, locale = match.group(1).strip(), match.group(2)
        if not locale.startswith("en"):
            continue
        options.append(SpeechOption("say", name, f"{name} ({locale}) — macOS voice"))
    return options


def _voice_language() -> str:
    """The two-letter language voices are offered in: the user's own
    (``LANG``), or English when it's unset or "C"."""
    for name in ("LC_ALL", "LC_MESSAGES", "LANG"):
        value = os.environ.get(name, "")
        if value:  # the first one set decides, as it does for the system
            if value in ("C", "POSIX") or value.startswith("C."):
                return "en"
            return value[:2].lower()
    return "en"


def _parse_speechd_voices(raw: str, language: str = "en") -> List[SpeechOption]:
    """Voices out of ``spd-say -L``: a NAME LANGUAGE VARIANT table. Only the
    user's language, and no "+Variant" voices: espeak-ng alone lists over a
    thousand."""
    options: List[SpeechOption] = []
    for line in raw.splitlines():
        match = re.match(r"^\s*(.+?)\s{2,}([A-Za-z]{2,3}(?:[-_][A-Za-z0-9]+)*)\s+(\S+)\s*$", line)
        if not match or match.group(1) == "NAME":
            continue
        name, locale = match.group(1).strip(), match.group(2)
        if not locale.lower().startswith(language) or "+" in name:
            continue
        options.append(SpeechOption("speechd", name, f"{name} ({locale}) — speech-dispatcher voice"))
    return options


def list_speech_options(timeout: float = 25.0) -> List[SpeechOption]:
    """Probe this machine for speech routes. Falls back to defaults on error.

    Windows runs the bundled ClaudeSpeak probe (JAWS COM registration, NVDA
    controller DLL with a PE-architecture check, OneCore and SAPI voice
    lists). macOS asks ``say`` directly and checks for VoiceOver — no shell
    probe, so there is no jq dependency for enumeration. Linux asks
    speech-dispatcher (``spd-say -L``).
    """
    try:
        if sys.platform == "win32":
            probe = _script_dir() / "speak-voices.ps1"
            result = subprocess.run(
                ["powershell.exe", "-NoProfile", "-ExecutionPolicy", "Bypass",
                 "-File", str(probe)],
                capture_output=True, text=True, timeout=timeout,
                creationflags=subprocess.CREATE_NO_WINDOW,
            )
            if result.returncode == 0 and result.stdout.strip():
                return _parse_windows_probe(result.stdout)
        elif sys.platform == "darwin":
            options = [
                SpeechOption("auto", "",
                             "Automatic (VoiceOver if running, else a system voice)"),
                SpeechOption("voiceover", "", "VoiceOver"),
            ]
            result = subprocess.run(
                ["/usr/bin/say", "-v", "?"],
                capture_output=True, text=True, timeout=timeout,
            )
            if result.returncode == 0:
                options.extend(_parse_mac_voices(result.stdout))
            return options
        elif IS_LINUX:
            options = default_options()
            result = subprocess.run(["spd-say", "-L"], capture_output=True, text=True,
                                    timeout=timeout)
            if result.returncode == 0:
                options.extend(_parse_speechd_voices(result.stdout, _voice_language()))
            return options
    except Exception:
        # A failed probe (no PowerShell, timeout, malformed JSON) must
        # degrade to the static defaults below, never break the settings UI.
        pass
    return default_options()


# ---------------------------------------------------------------------------
# Speaking
# ---------------------------------------------------------------------------

#: What a code block is read as.
CODE_NOTE = "Code block omitted."
# An unclosed fence (a pasted, truncated snippet) runs to the end of the text.
_INLINE_CODE = re.compile(r"`([^`\n]+)`")
_HEADING = re.compile(r"^#{1,6}\s*", re.MULTILINE)
_QUOTE = re.compile(r"^[ \t]*(?:>[ \t]?)+", re.MULTILINE)
_RULE = re.compile(r"^[ \t]*(?:[-*_][ \t]*){3,}$", re.MULTILINE)
# Underscores only count as emphasis at a word boundary. Without the
# lookarounds this ate the internal underscores of snake_case identifiers:
# "MAX_TOOL_ROUNDS" was spoken as "MAXTOOLROUNDS" and "some_var_name" as
# "somevarname" — names that do not exist in the code being discussed.
#
# Where an emphasis of each width can end: these marks, after something that
# isn't a space (and, for underscores, at a word's end).
_EMPHASIS_ENDS = {
    "*": [re.compile(r"(?<=\S)(?=\*{%d})" % width) for width in (1, 2, 3)],
    "_": [re.compile(r"(?<=\S)(?=_{%d}(?!\w))" % width) for width in (1, 2, 3)],
}
#: Anything strip_for_speech could take out.
_MARKS = re.compile(r"[`\[#>\-*_|]")
_EMPHASIS_STARTS = {"*": re.compile(r"\*\S"), "_": re.compile(r"(?<!\w)_\S")}
_WORD_CHARACTER = re.compile(r"\w")


def _without_emphasis(text: str, mark: str) -> str:
    """``text`` without its ``mark`` emphasis: one to three marks, words that
    neither start nor end with a space, and the same marks, all on one line.
    The same as substituting ``(\\*{1,3})(\\S(?:.*?\\S)?)\\1`` away, but that
    searched to the end of the text for every mark with no partner: a long
    message of C pointers or _private names took seconds, and held up the
    whole window (#799). Here the ends are found once."""
    if text.count(mark) < 2 or not _EMPHASIS_STARTS[mark].search(text):
        return text  # most lines, snake_case names and all
    ends = [[m.start() for m in pattern.finditer(text)] for pattern in _EMPHASIS_ENDS[mark]]
    newlines = [m.start() for m in re.finditer("\n", text)]
    parts, done, at = [], 0, text.find(mark)
    while at != -1:
        after = at + 1
        if mark == "*" or not (at and _WORD_CHARACTER.match(text[at - 1])):
            for width in (3, 2, 1):
                start = at + width
                if (not text.startswith(mark * width, at) or start >= len(text)
                        or text[start].isspace()):
                    continue
                here = ends[width - 1]
                found = bisect_left(here, start + 2)
                if (found < len(here)
                        and bisect_left(newlines, start) == bisect_left(newlines, here[found])):
                    end = here[found]  # on the same line
                elif found and here[found - 1] == start + 1:
                    end = start + 1  # one character, as the pattern tried it: last
                else:
                    continue
                parts += [text[done:at], text[start:end]]
                done = after = end + width
                break
        at = text.find(mark, after)
    return "".join(parts) + text[done:]


def _without_links(text: str) -> str:
    """``text`` with each "[words](address)" as its words. In one pass, where
    ``\\[([^\\]]+)\\]\\([^)]+\\)`` searched on from every "[" (#799)."""
    parts, done, at = [], 0, text.find("[")
    close = stop = -1
    while at != -1:
        if close <= at:
            close = text.find("]", at + 1)
        if close == -1:
            break
        after = at + 1
        if close > at + 1 and text.startswith("(", close + 1):
            if stop < close + 2:
                stop = text.find(")", close + 2)
            if stop == -1:
                break
            if stop > close + 2:
                parts += [text[done:at], text[at + 1:close]]
                done = after = stop + 1
        at = text.find("[", after)
    return "".join(parts) + text[done:]


def without_code_blocks(text: str, replacement: str) -> str:
    """Fenced code blocks (backticks or tildes), closed or not, replaced by
    ``replacement``."""
    from .codeblocks import replace_code_blocks
    return replace_code_blocks(text, lambda block: replacement)


def strip_for_speech(text: str) -> str:
    """Markdown → something worth hearing.

    Code blocks become a short note instead of minutes of punctuation
    soup; links keep their text and lose their URL; heading and emphasis
    markers vanish, and so do quote markers and horizontal rules.
    Deliberately light-handed — the goal is listenable, not a full renderer.
    """
    text = text or ""
    # Asked for every line of every message in a chat (#799), and most lines
    # have no marks at all.
    if "```" in text or "~~~" in text:
        text = without_code_blocks(text, f" {CODE_NOTE} ")
    else:
        text = text.replace("\r\n", "\n")  # as that does
    if not _MARKS.search(text):
        return text.strip()
    text = _INLINE_CODE.sub(r"\1", text)
    text = _without_links(text)
    text = _HEADING.sub("", text)
    text = _QUOTE.sub("", text)
    text = _RULE.sub("", text)
    text = _without_emphasis(_without_emphasis(text, "*"), "_")
    text = text.replace("|", " ")
    return text.strip()


class _Kept:
    """A kept utterance (Speaker, #663): what it's about, what's said (in
    full, and if it's said again), and how. ``resay``: this is the one
    saying again, after an interruption, which is never owed itself.
    Compared by identity, so a newer one about the same thing is never
    taken for it."""

    __slots__ = ("about", "text", "again", "settings", "resay")

    def __init__(self, about: str, text: str, again: str, settings: "SpeechSettings",
                 resay: bool = False) -> None:
        self.about, self.text, self.again, self.settings = about, text, again, settings
        self.resay = resay

    def said_again(self) -> "_Kept":
        return _Kept(self.about, self.again, self.again, self.settings, resay=True)


class Speaker:
    """Runs the bundled engine script, one utterance at a time.

    Utterances are queued and spoken in order by a background thread, each
    engine process finishing before the next starts, so two system-voice
    utterances never talk over each other. An interrupting utterance (an
    announcement) first stops everything: the queue is emptied and every
    engine process still running is killed (ClaudeSpeak's model, held
    in-process). A non-interrupting one (a short confirmation) waits its turn.
    For screen-reader routes the interrupt also happens at the API level —
    ``SayString(text, true)`` / ``nvdaController_cancelSpeech()`` — because
    killing our process cannot silence speech the reader already queued.

    A *kept* utterance (``speak(keep=True)``, "Sent on API credits to
    Budget", #663) waits its turn like any non-interrupting one, but an
    interruption can't lose it. It's about something (``about``, a chat),
    and stays owed until something else about that is said (the chat's
    reply with its cost, its "needs you", its ending), a system voice has
    said it in full, a newer one about the same thing replaces it,
    ``forget`` lets it go (the chat's turn or aside is over) or ``stop()``
    closes the app.

    An interruption never loses one still waiting in the queue: it was
    never said, so it keeps its place after the announcement that cut in.
    One already handed to a screen reader may have been cut off, and
    whether it finished can't be told, so after the first interrupting
    announcement about anything else it's said once more (``again``, its
    short form) and is then settled: a long turn with lots of other news
    hears it at most twice, not after every announcement. An interruption
    you set off yourself (``resay=False``: Repeat Last Announcement) leaves
    it owed without saying it again. One about another chat never stands
    in for it.
    """

    def __init__(self, popen=subprocess.Popen, screen_readers=None):
        self._popen = popen
        self._screen_readers = screen_readers
        self._lock = threading.Lock()
        self._queue: "deque[tuple]" = deque()
        self._running: List[subprocess.Popen] = []
        #: Linux: speech-dispatcher must cancel what the killed voice left.
        self._cancel_owed = False
        #: Linux: the voice now speaking does so with Orca running (Orca 48
        #: and earlier, from another window). Then nothing is cancelled:
        #: speech-dispatcher's cancel would cut Orca off too, and Orca's
        #: own next words cut off this "text"-priority voice anyway.
        self._voice_beside_orca = False
        self._beside_orca = False  # the same, for the utterance being started
        self._worker: Optional[threading.Thread] = None
        self._generation = 0
        #: Called on the speech thread with a one-line reason when a screen
        #: reader is running but didn't take an announcement (#98).
        self.on_problem: Optional[Callable[[str], None]] = None
        #: What the last screen-reader announcement did, for the bug report.
        self.last_route = ""
        #: Why the last one wasn't spoken while a screen reader was running;
        #: "" once one is spoken again (Settings shows it).
        self.last_problem = ""
        self._reader_call: Optional[threading.Thread] = None
        self._readers_warm = False
        #: Linux: ``(text, interrupt) -> bool``, which the window sets so
        #: Orca can be reached through it while it's active (orca.py).
        self.window_announcer: Optional[Callable[[str, bool], bool]] = None
        #: Kept utterances still owed, by what they're about (#663).
        self._kept: Dict[str, _Kept] = {}

    def _readers(self):
        if self._screen_readers is None:
            if IS_LINUX:
                from .orca import Orca
                self._screen_readers = Orca()
            else:
                from .screen_readers import ScreenReaders
                self._screen_readers = ScreenReaders()
        if hasattr(self._screen_readers, "window_announcer"):
            self._screen_readers.window_announcer = self.window_announcer
        return self._screen_readers

    @property
    def workdir(self) -> Path:
        if not IS_LINUX or not hasattr(os, "getuid"):
            # Windows' %TEMP% and the Mac's $TMPDIR are the user's own. (The
            # getuid check is for tests on Windows that stand in for Linux.)
            path = Path(tempfile.gettempdir()) / "thechatplace-speak"
            path.mkdir(parents=True, exist_ok=True)
            return path
        return _linux_speech_dir()

    def _command(self, text_file: Path, config_file: Path) -> Optional[list]:
        script_dir = _script_dir()
        if sys.platform == "win32":
            return [
                "powershell.exe", "-NoProfile", "-ExecutionPolicy", "Bypass",
                "-File", str(script_dir / "speak-engine.ps1"),
                "-Path", str(text_file), "-ConfigPath", str(config_file),
            ]
        if sys.platform == "darwin":
            return [
                "/bin/bash", str(script_dir / "speak-engine.sh"),
                "--path", str(text_file), "--config", str(config_file),
            ]
        if IS_LINUX:
            return [
                "/bin/bash", str(script_dir / "speak-engine-linux.sh"),
                "--path", str(text_file), "--config", str(config_file),
            ]
        return None

    def speak(self, text: str, settings: SpeechSettings, interrupt: bool = True,
              keep: bool = False, about: str = "", again: str = "",
              resay: bool = True) -> bool:
        """Queue ``text``; returns False when speech is unavailable.

        Never raises and never blocks. ``interrupt=True`` stops whatever is
        being said or waiting first; ``interrupt=False`` (The Chat Place's short
        confirmations) waits for it, and asks a screen reader to queue rather
        than cut itself off. ``keep`` (never with ``interrupt``): owed until
        heard, so a later interruption doesn't lose it (see the class), and
        said as ``again`` if it's said again. ``about``: what it's about (a
        chat), which settles a kept utterance about the same thing.
        ``resay=False``: an interruption you set off yourself (Repeat Last
        Announcement), after which a kept utterance already handed over
        isn't said again.
        """
        spoken = strip_for_speech(text)
        if not spoken:
            return False
        kept = None
        if keep and not interrupt:
            kept = _Kept(about or spoken, spoken, strip_for_speech(again) or spoken, settings)
        with self._lock:
            if about:
                # Something about it is said now, or a newer notice
                # replaces it: either way the one before isn't owed.
                self._kept.pop(about, None)
        survivors = []
        if interrupt:
            survivors = self._stop(cancel_now=False, resay=resay, about=about)
        queued = self._queue_utterance(spoken, settings, interrupt, kept=kept,
                                       owed=kept is not None)
        if not queued:
            self._cancel_if_owed()
        for owed in survivors:
            # After the announcement that cut in.
            self._queue_utterance(owed.text, owed.settings, False, kept=owed)
        return queued

    def forget(self, about: str) -> None:
        """A kept utterance about ``about`` isn't owed any more (#663): the
        chat's turn or aside is over, so saying it again later would be
        stale. One still waiting in the queue, or saying it again already
        due there, is still said: it's true, and was never heard."""
        with self._lock:
            self._kept.pop(about, None)

    def rename(self, old: str, new: str) -> None:
        """What a kept utterance is about has a new name (a chat given
        another id, #663), so what's said about it under that settles it."""
        if not old or not new:
            return
        with self._lock:
            kept = self._kept.pop(old, None)
            if kept is not None:
                kept.about = new
                self._kept[new] = kept
            for _command, _request, queued in self._queue:
                if queued is not None and queued.about == old:
                    queued.about = new

    def _queue_utterance(self, spoken: str, settings: SpeechSettings, interrupt: bool,
                         kept: Optional["_Kept"] = None, owed: bool = False) -> bool:
        """``kept``: the kept utterance (or its saying again) this is, to be
        known in the queue; ``owed``: a new one, owed from now (#663)."""
        try:
            # One file pair per utterance: two utterances close together
            # must not overwrite each other's text before it is read. The
            # pid and counter keep names unique within a clock tick and
            # between two copies of the app sharing the folder (#113).
            self._sweep_old_files()
            stem = f"say-{time.time_ns()}-{os.getpid()}-{next(_UTTERANCE_NUMBERS)}"
            text_file = self.workdir / f"{stem}.txt"
            config_file = self.workdir / f"{stem}.json"
            # UTF-8 without BOM on purpose: the engine scripts read UTF-8,
            # and a BOM breaks ConvertFrom-Json in Windows PowerShell.
            text_file.write_text(_speechd_lines(spoken) if IS_LINUX else spoken,
                                 encoding="utf-8")
            engine, voice, rate = settings.engine, settings.voice, settings.resolved_rate()
            request = None
            if sys.platform == "win32" and settings.engine in _WINDOWS_SCREEN_READER_ENGINES:
                # JAWS and NVDA are called from this process (#98). The engine
                # script only runs if no screen reader is, so it gets a plain
                # Windows voice and can't reach for a screen reader itself.
                request = (spoken, settings.engine, interrupt)
                engine, voice, rate = "onecore", "", None
            elif IS_LINUX and settings.engine in _LINUX_SCREEN_READER_ENGINES:
                # Orca is called from this process; the script is the
                # speech-dispatcher voice for when it isn't running or
                # can't take the text.
                request = (spoken, settings.engine, interrupt)
                engine, voice, rate = "speechd", "", None
            config_file.write_text(
                json.dumps(
                    {
                        "engine": engine,
                        "voice": voice,
                        "rate": rate,
                        "interrupt": interrupt,
                        "nvdaClientDll": "",
                    }
                ),
                encoding="utf-8",
            )
            command = self._command(text_file, config_file)
            if command is None:
                return False
        except Exception:
            return False
        self._log(spoken, settings, interrupt)
        with self._lock:
            self._queue.append((command, request, kept))
            if kept is not None and owed:
                self._kept[kept.about] = kept
            if self._worker is None or not self._worker.is_alive():
                self._worker = threading.Thread(target=self._drain, name="speech",
                                                daemon=True)
                self._worker.start()
        return True

    def _drain(self) -> None:
        self._drain_queue()

    def _drain_queue(self) -> None:
        while True:
            with self._lock:
                if not self._queue:
                    self._worker = None
                    return
                command, request, kept = self._queue.popleft()
                generation = self._generation
                cancel, self._cancel_owed = self._cancel_owed, False
            if cancel:
                # Before this utterance reaches Orca or speech-dispatcher,
                # so the cancel can't land on it.
                self._cancel_unless_orca(wait=True)
            self._beside_orca = False  # _to_screen_reader sets it
            if request is not None:
                if generation != self._generation:
                    continue  # stop() ran after it left the queue
                if self._to_screen_reader(request):
                    # A kept one stays owed: the reader may still be saying
                    # it, and whether it finished can't be told (#663).
                    continue
            kwargs = {}
            if sys.platform == "win32":
                kwargs["creationflags"] = subprocess.CREATE_NO_WINDOW
            else:
                # Its own process group, so stopping it stops what it started
                # too: speak-engine.sh runs osascript as a child (to fall back
                # to say when VoiceOver refuses), and killing only the script
                # left osascript to hand VoiceOver stale text.
                kwargs["start_new_session"] = True
            try:
                process = self._popen(command, stdout=subprocess.DEVNULL,
                                      stderr=subprocess.DEVNULL,
                                      stdin=subprocess.DEVNULL, **kwargs)
            except Exception:
                self._settle_kept(kept)  # no voice: nothing to say again
                continue
            with self._lock:
                if generation != self._generation:
                    # stop() ran while this one was starting.
                    _kill_quietly(process)
                    continue
                self._running.append(process)
                self._voice_beside_orca = self._beside_orca
            # No timeout: a system voice reading a long reply at the "Full"
            # level can take minutes, and cutting it off mid-sentence is worse
            # than waiting. stop() (an interrupting announcement, or closing
            # the app) kills it when it needs to end early.
            try:
                process.wait()
            except Exception:
                _kill_quietly(process)
            with self._lock:
                if process in self._running:
                    self._running.remove(process)
                    if kept is not None and self._kept.get(kept.about) is kept:
                        del self._kept[kept.about]  # said in full: heard

    def _settle_kept(self, kept: Optional["_Kept"]) -> None:
        with self._lock:
            if kept is not None and self._kept.get(kept.about) is kept:
                del self._kept[kept.about]

    def _to_screen_reader(self, request) -> bool:
        """Hand an announcement to the running screen reader. True when that
        settles it, so the Windows voice must not speak; False when no screen
        reader is running and it may.

        A screen reader that's running but didn't answer also settles it: a
        Windows voice talking over the user's screen reader, in a voice they
        didn't choose, is the defect in #98. The reason goes to
        ``on_problem`` instead, once until speech works again, and the
        announcement is still in the status bar.
        """
        outcome, failure = self._ask_screen_readers(request)
        if failure:
            self._settle(failure, problem=failure)
            return True
        if outcome is None:
            self._settle(f"screen readers couldn't be checked, so {SYSTEM_VOICE}")
            return False
        if not outcome.running:
            self._settle(f"no screen reader running, so {SYSTEM_VOICE}")
            return False
        if getattr(outcome, "voice_allowed", False):
            # Linux: Orca couldn't take it, and speech-dispatcher, which
            # speaks one message at a time, may (orca.py).
            # Beside another screen reader the voice is cancelled as with
            # none: see _cancel_unless_orca.
            self._beside_orca = "orca" in outcome.running
            self._settle(outcome.describe())
            return False
        self._settle(outcome.describe(),
                     problem=outcome.describe() if outcome.unreachable else "")
        return True

    def _ask_screen_readers(self, request):
        """(outcome, "") from screen_readers, or (None, why) when a screen
        reader hung, or (None, "") when asking failed outright.

        On a thread of its own with a deadline: the old model ran every
        utterance in a process stop() could kill, but these are calls into
        JAWS and NVDA, and one that hangs mustn't stop all speech. While a
        hung call is still out, the next announcements aren't sent at all,
        so hung threads can't pile up.
        """
        with self._lock:
            if self._reader_call is not None and self._reader_call.is_alive():
                return None, NOT_ANSWERING
        result = {}

        def call():
            # JAWS is a COM object, so COM is set up on the thread that calls
            # it. (Importing comtypes first may set it up too; the thread's
            # end undoes both.)
            com = None
            if sys.platform == "win32":
                try:
                    import comtypes
                    comtypes.CoInitialize()
                    com = comtypes
                except Exception:  # noqa: BLE001 - JAWS then reports why it failed
                    com = None
            try:
                result["outcome"] = self._readers().speak(*request)
            except Exception:  # noqa: BLE001 - speech never raises
                pass
            finally:
                if com is not None:
                    try:
                        com.CoUninitialize()
                    except Exception:  # noqa: BLE001
                        pass

        thread = threading.Thread(target=call, name="screen-reader", daemon=True)
        with self._lock:
            self._reader_call = thread
        thread.start()
        thread.join(SCREEN_READER_TIMEOUT if self._readers_warm else SCREEN_READER_FIRST_TIMEOUT)
        if thread.is_alive():
            return None, NOT_ANSWERING
        self._readers_warm = True
        return result.get("outcome"), ""

    def _settle(self, route: str, problem: str = "") -> None:
        """Record what happened to a screen-reader announcement, and tell
        ``on_problem`` about a new problem, once until speech works again."""
        self.last_route = route
        self._log_route(route)
        if not problem:
            self.last_problem = ""
            return
        if problem == self.last_problem:
            return
        self.last_problem = problem
        if self.on_problem is not None:
            try:
                self.on_problem(problem)
            except Exception:  # noqa: BLE001
                pass

    def busy(self) -> bool:
        with self._lock:
            return bool(self._queue or self._running)

    def stop(self) -> None:
        """Empty the queue and kill every engine process. Never raises.

        Stops system-voice audio immediately (the synthesizer lives in those
        processes). Speech already queued inside JAWS/NVDA/VoiceOver/Orca
        keeps their own silence key as the off switch — same behaviour as
        ClaudeSpeak.
        """
        self._stop(cancel_now=True)

    def _stop(self, cancel_now: bool, resay: bool = True, about: str = "") -> List["_Kept"]:
        """``stop``. Linux: killing ``spd-say`` leaves the text with
        speech-dispatcher, so it's told to cancel, but only when The Chat
        Place's own voice was speaking, and Orca wasn't running beside it
        (``_cancel_unless_orca``, #418): speech-dispatcher's cancel stops
        every client's speech, Orca's too.
        An interrupting announcement leaves the cancel to the speech thread
        (``cancel_now=False``), which makes it before the next utterance,
        never after.

        Returns what ``speak`` says after the interrupting announcement
        (``about`` it, and so not owed now), oldest first (#663): kept
        utterances, and sayings again, still waiting in the queue, never
        said; then, unless ``resay`` is False, each one owed that was
        already handed over, once more, in its short form, no longer owed
        after that. ``stop`` drops them all."""
        with self._lock:
            self._generation += 1
            survivors: List[_Kept] = []
            if cancel_now:
                self._kept.clear()
            else:
                # A saying again about the interrupting chat is settled by
                # it; an original never yet said isn't: it keeps its place,
                # or a paid send would go unannounced (#663 review 5).
                waiting = [kept for _command, _request, kept in self._queue
                           if kept is not None
                           and not (kept.resay and about and kept.about == about)]
                survivors.extend(waiting)
                if resay:
                    for owed in list(self._kept.values()):
                        if any(owed is kept for kept in waiting):
                            continue  # never handed over: it keeps its place
                        del self._kept[owed.about]
                        if not any(kept.resay and kept.about == owed.about
                                   for kept in waiting):
                            survivors.append(owed.said_again())
            self._queue.clear()
            running, self._running = self._running, []
            if running and IS_LINUX and not self._voice_beside_orca:
                self._cancel_owed = True
        for process in running:
            _kill_quietly(process)
        if cancel_now:
            self._cancel_if_owed(closing=True)
        return survivors

    def _cancel_if_owed(self, closing: bool = False) -> None:
        """``closing``: ``stop``, as The Chat Place closes or updates. It's
        cancelled even beside Orca then: a whole reply is one message to
        speech-dispatcher, so what's left of it would be read on with the app
        gone, and Orca has yet to say where you land (#418)."""
        with self._lock:
            cancel, self._cancel_owed = self._cancel_owed, False
        if cancel and closing:
            _cancel_speech_dispatcher()
        elif cancel:
            self._cancel_unless_orca()

    def _cancel_unless_orca(self, wait: bool = False) -> None:
        """Cancel speech-dispatcher, unless Orca is running (#418). Its
        cancel stops every client's speech, so beside Orca it would cut Orca
        off. ``_voice_beside_orca`` knows Orca was running only when Orca was
        asked to speak first (Automatic, Orca), so a chosen speech-dispatcher
        voice also asks whether an Orca process is running. Another screen
        reader that takes announcements (#1026) doesn't count: it may not
        speak through speech-dispatcher (Linda's own voice doesn't), so its
        words wouldn't cut the killed voice off and both would talk. Beside
        Orca, what the killed voice left is then cut off by Orca's next words,
        or by the next utterance: speech-dispatcher's "text" priority interrupts itself."""
        if _orca_running():
            return
        _cancel_speech_dispatcher(wait=wait)

    def _log(self, text: str, settings: SpeechSettings, interrupt: bool) -> None:
        """One line per utterance in ``speech.log`` beside the engine files.

        The Chat Place's own record of what it handed to the engine and when;
        a later interrupting utterance can still cut one off, so a line is not
        proof it was heard. The engine script's ``last-route.log`` can't
        serve: ClaudeSpeak's hook
        writes the same file, and it holds only the latest utterance. Kept
        under ``LOG_LIMIT`` bytes by dropping the older half.
        """
        try:
            path = self.workdir / "speech.log"
            flat = " ".join(text.split())
            opening = flat if len(flat) <= 80 else flat[:79] + "…"
            line = (f"{time.strftime('%Y-%m-%d %H:%M:%S')} "
                    f"{'interrupt' if interrupt else 'queue'} {settings.engine} "
                    f"{len(text)} chars: {opening}\n")
            if path.exists() and path.stat().st_size > LOG_LIMIT:
                kept = path.read_text(encoding="utf-8", errors="replace")[-(LOG_LIMIT // 2):]
                kept = kept[kept.find("\n") + 1:]  # start on a whole line
                path.write_text(kept, encoding="utf-8")
            with path.open("a", encoding="utf-8") as log:
                log.write(line)
        except Exception:  # noqa: BLE001 - a log must never stop speech
            pass

    def _log_route(self, route: str) -> None:
        """What happened to the announcement logged just before, so a bug
        report can say whether the screen reader spoke (#98)."""
        try:
            with (self.workdir / "speech.log").open("a", encoding="utf-8") as log:
                log.write(f"{time.strftime('%Y-%m-%d %H:%M:%S')} route: {route}\n")
        except Exception:  # noqa: BLE001 - a log must never stop speech
            pass

    def _sweep_old_files(self, max_age: float = 300.0) -> None:
        cutoff = time.time() - max_age
        try:
            for old in self.workdir.glob("say-*"):
                try:
                    if old.stat().st_mtime < cutoff:
                        old.unlink()
                except OSError:
                    pass
        except OSError:
            pass


def _linux_speech_dir() -> Path:
    """Linux: where the text of each announcement waits for the speech
    script. Not /tmp/thechatplace-speak: /tmp is every user's, so the first
    user to speak owned it, everyone else's speech failed, and anyone who
    made it first could read the announcements, which are chat replies
    (#230). The session's runtime folder is the user's alone (0700) and is
    emptied at logout; without one, a folder of the user's id in /tmp. That
    one must be a real folder of the user's: anything else there (someone
    else's folder, or a link they planted to send the files elsewhere) is
    passed over for a private folder of this run's."""
    runtime = os.environ.get("XDG_RUNTIME_DIR", "")
    if runtime and os.path.isdir(runtime) and os.access(runtime, os.W_OK):
        path = Path(runtime) / "thechatplace-speak"
    else:
        path = Path(tempfile.gettempdir()) / f"thechatplace-speak-{os.getuid()}"
    try:
        try:
            os.mkdir(path, 0o700)
        except FileExistsError:
            pass
        info = os.lstat(path)  # the link itself, never what it points to
        if not stat.S_ISDIR(info.st_mode) or info.st_uid != os.getuid():
            return _private_speech_dir()
        if info.st_mode & 0o077:
            os.chmod(path, 0o700)
        return path
    except OSError:
        return _private_speech_dir()


_PRIVATE_SPEECH_DIR: Optional[Path] = None


def _private_speech_dir() -> Path:
    """A folder of this run's alone, removed when the app ends."""
    global _PRIVATE_SPEECH_DIR
    if _PRIVATE_SPEECH_DIR is None:
        _PRIVATE_SPEECH_DIR = Path(tempfile.mkdtemp(prefix="thechatplace-speak-"))
        atexit.register(shutil.rmtree, _PRIVATE_SPEECH_DIR, ignore_errors=True)
    return _PRIVATE_SPEECH_DIR


_orca_seen = (float("-inf"), False)  # (when, running)


def _orca_running(clock=time.monotonic) -> bool:
    """Linux: whether one of this user's processes is Orca, the answer
    reused for ``ORCA_CHECK_SECONDS`` (#418). Never raises; False when it
    can't tell, so the cancel is made, as before #418."""
    global _orca_seen
    now = clock()
    when, running = _orca_seen
    if 0 <= now - when < ORCA_CHECK_SECONDS:
        return running
    try:
        running = bool(platform_paths.process_ids("orca"))
    except Exception:  # noqa: BLE001 - speech never raises
        running = False
    _orca_seen = (now, running)
    return running


#: A line of speech ending in none of these gets a full stop when it's
#: joined to the next, so the voice still pauses where the line ended.
_CLAUSE_ENDS = ".!?:;,"


def _speechd_lines(text: str, limit: Optional[int] = None) -> str:
    """``text`` as few lines as possible for ``spd-say -e``, which sends each
    line as a message of its own and, with ``-w``, waits for it to end before
    sending the next. Where the end of a message is reported late, as through
    some audio outputs, a reply sent line by line stopped after every line
    until another program spoke. So the lines are joined into one, with a full
    stop after any line but the last that has no punctuation at its end, for
    the pause. Text of one line is left as it is.

    A line longer than ``limit`` UTF-8 bytes is then split (#418), so
    ``spd-say -e`` reads each line whole, never a piece starting in the middle
    of one (see ``SPEECHD_LINE_BYTES``). It is split after the last sentence
    end that fits, else at the last space, else at the last whole character;
    the space at a split is replaced by the line break."""
    limit = max(4, SPEECHD_LINE_BYTES if limit is None else limit)  # a whole character
    if "\n" in text:
        clauses = [line.strip() for line in text.split("\n") if line.strip()]
        text = " ".join([c if c[-1] in _CLAUSE_ENDS else c + "." for c in clauses[:-1]]
                        + clauses[-1:])
    out = []
    for line in [text] if text else []:
        while len(line.encode("utf-8")) > limit:
            fits = line.encode("utf-8")[:limit].decode("utf-8", "ignore")
            # The space at a split is dropped, so it may be just past the end.
            probe = line[:len(fits) + 1]
            sentence = max(probe.rfind(end) for end in (". ", "? ", "! "))
            if sentence > 0:
                out.append(line[:sentence + 1])
                line = line[sentence + 2:]
                continue
            space = probe.rfind(" ")
            if space > 0:
                out.append(line[:space])
                line = line[space + 1:]
                continue
            out.append(fits)
            line = line[len(fits):]
        out.append(line)
    return "\n".join(out)


def _cancel_speech_dispatcher(wait: bool = False) -> None:
    """Linux: killing ``spd-say`` doesn't stop text speech-dispatcher already
    has, so it's told to cancel. Never raises. ``wait`` (the speech thread
    only) waits up to 2 s for it; otherwise it doesn't wait."""
    tool = shutil.which("spd-say")
    if not tool:
        return
    try:
        if wait:
            subprocess.run([tool, "-C"], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                           stderr=subprocess.DEVNULL, timeout=2)
        else:
            subprocess.Popen([tool, "-C"], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                             stderr=subprocess.DEVNULL, start_new_session=True)
    except (OSError, subprocess.SubprocessError):
        pass


def _kill_quietly(process) -> None:
    try:
        if process.poll() is None:
            if sys.platform != "win32":
                try:
                    # The whole group (see start_new_session where it starts).
                    os.killpg(process.pid, signal.SIGKILL)
                    return
                except (OSError, AttributeError, TypeError):
                    pass
            process.kill()
    except Exception:
        # It may have exited between poll and kill, or the OS may refuse;
        # either way there is nothing further to stop.
        pass


#: Module-level speaker shared by the app — one voice at a time is the point.
speaker = Speaker()
