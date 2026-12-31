"""The Chat Place's own sessions: the ones it started, and so the only ones it
may send messages into.

Claude sessions stay in the version-1 ``sessions.json`` understood by 0.1.6.
Codex uses ``provider-sessions.json``, which older releases never read.
Providers added later each have a file of their own
(``provider-sessions-copilot.json``), because releases that read
``provider-sessions.json`` refuse the whole of it over a provider they don't
know, and would then save nothing (#352). Each file is replaced atomically;
mixed-format migration preserves an exact backup and writes foreign records
before removing them from the old file.

Claude chats on API credits (#658) are kept apart too, in
``provider-sessions-claude-api.json`` (#663): a release from before API
credits reads ``sessions.json`` without knowing ``billing``, and would run
such a chat on the subscription, without its spending limits. Kept where it
never looks, it doesn't list them at all. One written into ``sessions.json``
by a build before this is moved out on load, as the mixed format is.
"""
from __future__ import annotations

import functools
import json
import os
import threading
import time
import uuid
from dataclasses import asdict, dataclass, field, fields, replace
from pathlib import Path
from typing import Dict, List, Optional

from . import platform_paths
from .provider_storage import PartitionedFile, CodexPlanStore, atomic_write_json
from .chat_options import (ChatOptions, clean_instructions, is_safe_agent,
                           is_safe_style)
from .billing import normalize_route
from .claude_cli import CHROME_STATES, EFFORT_LABELS, is_safe_dir, is_safe_rule, model_allowed
from .claude_mcp import is_safe_server_name
from .sessions import IDLE, OWN, SessionInfo


@dataclass
class OwnSession:
    cli_session_id: str
    title: str
    cwd: str
    permission_mode: str = "auto"
    created_ms: int = 0
    last_activity_ms: int = 0
    desktop_session_id: str = ""   # set only if the desktop app ever adopts it
    state: str = IDLE              # idle / needs you (working is never stored)
    detail: str = ""
    unread: bool = False
    #: False until the CLI has reported the session (its first turn got as far
    #: as system/init). Until then the session doesn't exist in Claude Code,
    #: and the next Send starts it again instead of resuming it.
    started: bool = True
    #: ``--model`` for every turn ("" is Claude Code's own default). Older
    #: stores don't have it and load as the default.
    model: str = ""
    #: ``--effort`` for every turn (#189), "" for Claude Code's own setting.
    effort: str = ""
    #: Permission rules chosen with "Allow for This Chat" (#187, #329), given
    #: to every later turn as ``--allowedTools``.
    allowed_tools: List[str] = field(default_factory=list)
    #: When each of those rules was allowed, in ms (#329), for Chat,
    #: Chat Settings, Chat Permissions. Older releases don't write it, so a rule may have no time;
    #: none is ever made up for it.
    allowed_tools_at: Dict[str, int] = field(default_factory=dict)
    #: Folders kept with "Allow for This Chat" beside a rule (#332), given to
    #: every later turn as ``--add-dir``, and when each was allowed.
    allowed_dirs: List[str] = field(default_factory=list)
    allowed_dirs_at: Dict[str, int] = field(default_factory=dict)
    #: Continued from another session (#189): its Claude Code id, used to
    #: start the copy again if the first turn never got going, and its title,
    #: for the heading.
    fork_source: str = ""
    forked_from: str = ""
    #: Quoted subscription history, sent only with the first explicit API Send.
    api_context: str = ""
    #: Rewind to Here and Branch from Here (#468): the uuid of the last
    #: record of ``fork_source`` the copy keeps (``--resume-session-at``).
    #: "" copies the whole history, as Continue Here does.
    fork_at: str = ""
    #: Remote Control (#72): "on" or "off" for this session, "" for the
    #: Settings default. The Remote Control session it was given, joined again
    #: every turn, and its claude.ai address.
    remote_control: str = ""
    bridge_session_id: str = ""
    remote_url: str = ""
    #: MCP servers and claude.ai connectors turned off for this chat (#468),
    #: by the names Claude Code gives them; kept out of every turn with
    #: ``--settings`` (claude_mcp.settings_args). Older releases ignore it.
    disabled_mcp: List[str] = field(default_factory=list)
    provider: str = "claude"
    provider_options: dict = field(default_factory=dict)
    #: Chat options (#468), given to every turn: ``--agent``, instructions
    #: (``--append-system-prompt``) and an output style. "" passes nothing.
    #: Older releases ignore these fields (they read only the fields they
    #: know), so their turns simply run without them.
    agent: str = ""
    instructions: str = ""
    output_style: str = ""
    #: True once those changed after the chat's first turn: Claude Code would
    #: otherwise keep the system prompt it recorded then (chat_options.py).
    prompt_fresh: bool = False
    #: Whether the chat's last turn had Claude in Chrome, as
    #: ``claude_cli.CHROME_STATES`` (#319); "" before #319 or before its first
    #: turn. When the next turn's differs, the note Claude is given about
    #: Chrome changes too, so the chat's prompt is made afresh from then on
    #: (prompt_fresh). Older releases ignore it.
    prompt_note: str = ""
    #: How the chat is charged (#658): "subscription", or "api" for API
    #: credits. Fixed when the chat is made. Anything else reads as the
    #: subscription. An API chat is kept in a file of its own that older
    #: releases never read (#663), so none of them runs it on the
    #: subscription.
    billing: str = "subscription"
    #: A chat on API credits: what each reply cost, as its last line
    #: ("Cost: 19 cents"), by the reply it belongs to (#692,
    #: ``reply_costs``). Kept here, never in Claude Code's or Codex's files;
    #: only the newest ``reply_costs.MAX_REPLY_COSTS``. Older releases ignore it.
    reply_costs: Dict[str, str] = field(default_factory=dict)
    #: A Claude chat's replies after which Claude's timers or watches ended
    #: with its process: the line saying which won't run, by the reply it
    #: follows (#749, ``scheduled_waits``). Kept here, never in Claude
    #: Code's files; only the newest ``scheduled_waits.MAX_NOTES``. Older
    #: releases ignore it.
    reply_notes: Dict[str, str] = field(default_factory=dict)
    #: When its ``detail`` became "stopped" (#915), in ms; 0 otherwise. A
    #: turn run elsewhere after it (the transcript or thread written later)
    #: means the row no longer says how it stands, so "stopped" isn't shown
    #: then. Older releases ignore it.
    stopped_ms: int = 0
    #: Topics (#780): the chat's others, in the order they were last current,
    #: each a native session that's only read until you send to it again
    #: (``topics.clean``). ``cli_session_id`` is always the current topic's.
    #: Claude chats only. Older releases ignore these fields and save them
    #: back, and show the current topic.
    topics: List[dict] = field(default_factory=list)
    #: The current topic's name, if you gave it one, when it began, and its
    #: number (0: ``topics.every`` works it out).
    topic_title: str = ""
    topic_started_ms: int = 0
    topic_number: int = 0
    #: The native session ``list_key`` is named for, once the chat has had
    #: another topic: its first one, which you can go back to or delete.
    topic_key: str = ""

    @property
    def identity(self) -> tuple[str, str]:
        return self.provider, self.cli_session_id

    def chat_options(self) -> ChatOptions:
        """What this chat passes every turn besides model, effort and mode."""
        return ChatOptions(self.agent, self.instructions, self.output_style,
                           fresh=self.prompt_fresh)

    @property
    def list_key(self) -> str:
        """The chat's key in the lists, groups and hidden sessions. Named for
        its first native session, so no topic (#780) coming, going or being
        gone back to ever changes it."""
        first = self.topic_key or (
            self.topics[0]["native_id"] if self.topics else self.cli_session_id)
        return f"own:{first}" if self.provider == "claude" else f"{self.provider}:{first}"

    def native_ids(self) -> List[str]:
        """Every native session that is this chat's: its other topics'
        (#780), then the current one's."""
        return [item["native_id"] for item in self.topics] + [self.cli_session_id]

    def to_info(self) -> SessionInfo:
        from .topics import of_record
        return SessionInfo(
            source=OWN,
            key=self.list_key,
            title=self.title,
            cwd=self.cwd,
            cli_session_id=self.cli_session_id,
            desktop_session_id=self.desktop_session_id,
            last_activity_ms=self.last_activity_ms or self.created_ms,
            created_ms=self.created_ms,
            state=self.state,
            detail=self.detail,
            permission_mode=self.permission_mode,
            unread=self.unread,
            provider=self.provider,
            provider_label='Codex' if self.provider == 'codex-api' else '',
            continued_from=self.forked_from,
            api_credits=self.billing == "api" and self.provider in ('claude', 'codex-api'),
            topics=of_record(self),
        )


_FIELDS = {f.name for f in fields(OwnSession)}
_TYPES = {f.name: f.type for f in fields(OwnSession)}
_DEFAULTS = {f.name: f.default for f in fields(OwnSession)}
#: Every provider a record may name.
PROVIDERS = ("claude", "codex", "copilot", "codex-api", "muse")
#: Providers kept in a companion file of their own, never in
#: provider-sessions.json (see the module docstring).
SEPARATE_PROVIDERS = ("copilot", "codex-api", "muse")
#: The name Claude's API-credit chats' own file goes by (#663), in the
#: place a separate provider's would.
API_CHATS = "claude-api"


def _is_api_chat(session: "OwnSession") -> bool:
    return session.provider == "claude" and session.billing == "api"
#: Codex settings newer than 0.4 (#467). On disk they sit beside
#: ``provider_options`` as ``provider_extras``, because 0.4 refuses all of
#: provider-sessions.json over a provider option it doesn't know, and then
#: saves nothing. It ignores a field it doesn't know. In memory they're
#: ordinary provider options. A later release's new per-chat setting must go
#: in provider_extras or a field of its own, never in provider_options: this
#: release refuses, and won't save, a file with an option it doesn't know,
#: but keeps unknown fields and provider_extras settings as they were (#614).
CODEX_EXTRAS =("collaboration", "mcp_servers", "instructions", "extra_roots", "apps")


def _valid_codex_extra(name: str, value) -> bool:
    if name == 'instructions':
        return isinstance(value, str) and len(value) <= 8000 and '\x00' not in value
    if name == 'apps':
        from .providers.codex_tools import app_ids
        try:
            app_ids(value)
            return isinstance(value, list)
        except ValueError:
            return False
    if name == 'extra_roots':
        return isinstance(value, list) and len(value) <= 32 and all(isinstance(p, str) and p and '\x00' not in p for p in value)
    if name == "collaboration":
        return value in ("default", "plan")
    return (isinstance(value, list) and len(value) <= 100
            and len(set(map(str, value))) == len(value)
            and all(is_safe_server_name(n) and n.strip() for n in value))


def _valid_muse_options(options: dict) -> bool:
    """Keep only bounded command recovery state, never a prompt or policy grant."""
    if not options:
        return True
    if not set(options) <= {"muse_command", "muse_profile"}:
        return False
    # The permission profile chosen with Change Permission Mode: one of Muse
    # Code's four, passed when the chat is reopened and checked before sends.
    if "muse_profile" in options and options["muse_profile"] not in {
            ":read-only", ":ask-me", ":auto-review", ":unrestricted"}:
        return False
    if "muse_command" not in options:
        return True
    command = options["muse_command"]
    if not isinstance(command, dict) or not (
            {"command_id", "turn_id", "state"} <= set(command)
            <= {"command_id", "turn_id", "state", "terminal", "steers"}):
        return False
    # Steers sent into the turn: Muse makes each its own turn (id = its
    # commandId), so the turn's end may be a steer's. Bounded UUIDv7 ids only.
    if "steers" in command:
        steers = command["steers"]
        if not isinstance(steers, list) or len(steers) > 16:
            return False
        for steer in steers:
            try:
                parsed = uuid.UUID(steer)
            except (ValueError, TypeError, AttributeError):
                return False
            if parsed.version != 7 or str(parsed) != steer:
                return False
    # How native Muse ended a finished turn, so Stop isn't said as finished.
    if "terminal" in command and (command["state"] != "completed"
                                  or command["terminal"] not in {"completed", "cancelled", "failed"}):
        return False
    try:
        ident = uuid.UUID(command["command_id"])
        if ident.version != 7 or str(ident) != command["command_id"]:
            return False
    except (ValueError, TypeError, AttributeError):
        return False
    turn = command["turn_id"]
    return (isinstance(turn, str) and len(turn) <= 128 and not any(ord(c) < 32 for c in turn)
            and isinstance(command["state"], str)
            and command["state"] in {"submitting", "running", "waiting", "cancelling",
                                      "unknown", "completed", "rejected"})


def _stored_record(session: "OwnSession") -> dict:
    """A foreign session as it's written to its file."""
    item = asdict(session)
    extras = {name: item["provider_options"].pop(name) for name in CODEX_EXTRAS
              if name in item["provider_options"]}
    if extras:
        item["provider_extras"] = extras
    return item


def _unknown_fields(item: dict) -> dict:
    """What a record holds that this release doesn't know: fields a newer
    release added. Kept as they were and written back with the record, so
    going back to an older release and up again loses none of them (0.4.1,
    #611). ``provider_extras`` is this release's own for Codex, read into
    ``provider_options``; only the settings in it that this release doesn't
    know are kept from it, so one cleared here isn't brought back."""
    unknown = {name: value for name, value in item.items()
               if name not in _FIELDS and name != "provider_extras"}
    extras = item.get("provider_extras")
    if "provider_extras" in item:
        if item.get("provider", "claude") not in ("codex", "codex-api") or not isinstance(extras, dict):
            unknown["provider_extras"] = extras
        else:
            later = {name: value for name, value in extras.items() if name not in CODEX_EXTRAS}
            if later:
                unknown["provider_extras"] = later
    return unknown


def _session_from_dict(item: dict) -> Optional[OwnSession]:
    """A stored session, or None. Wrong-typed optional fields fall back to
    their defaults; a wrong-typed id, title or folder drops the entry."""
    cli_id = item.get("cli_session_id")
    provider = item.get("provider", "claude")
    if provider not in PROVIDERS:
        return None
    if not isinstance(cli_id, str) or not platform_paths.is_safe_id(cli_id):
        return None
    if not isinstance(item.get("title"), str) or not isinstance(item.get("cwd"), str):
        return None
    values = {}
    for name in _FIELDS:
        if name not in item:
            continue
        if name == "provider_options":
            options = item[name]
            if not isinstance(options, dict):
                return None
            if provider == "muse":
                if not _valid_muse_options(options):
                    return None
                values[name] = json.loads(json.dumps(options))
                continue
            # Separate backend settings; never interpret Codex policy names as
            # Claude permission modes. Runtime model support needs validation.
            allowed = {"model", "effort", "sandbox", "approval_policy", "workspace_root", "approvals_reviewer"}
            if (provider in ("claude", "copilot") and options
                    or any(not _valid_codex_extra(k, v) if k in CODEX_EXTRAS
                           else k not in allowed or not isinstance(v, str)
                           for k, v in options.items())):
                return None
            values[name] = dict(options)
            continue
        if name == "allowed_tools":
            # Only rules Claude Code itself could have suggested; anything
            # else in a hand-edited file is dropped.
            rules = item[name] if isinstance(item[name], list) else []
            values[name] = [r for r in rules if is_safe_rule(r)]
            continue
        if name == "allowed_tools_at":
            times = item[name] if isinstance(item[name], dict) else {}
            values[name] = {r: t for r, t in times.items()
                            if is_safe_rule(r) and type(t) is int and t > 0}
            continue
        if name == "allowed_dirs":
            # Only full paths that can't read as a flag.
            dirs = item[name] if isinstance(item[name], list) else []
            values[name] = [d for d in dirs if is_safe_dir(d)]
            continue
        if name == "disabled_mcp":
            names = item[name] if isinstance(item[name], list) else []
            values[name] = list(dict.fromkeys(n for n in names if is_safe_server_name(n)))
            continue
        if name == "reply_costs":
            from .reply_costs import clean as clean_reply_costs
            values[name] = clean_reply_costs(item[name])
            continue
        if name == "topics":
            from .topics import clean as clean_topics
            values[name] = [t for t in clean_topics(item[name]) if t["native_id"] != cli_id]
            continue
        if name == "topic_key":
            key = item[name]
            values[name] = key if platform_paths.is_safe_id(key) else ""
            continue
        if name == "topic_title":
            from .topics import clean_title as clean_topic_title
            values[name] = clean_topic_title(item[name])
            continue
        if name == "reply_notes":
            from .scheduled_waits import clean_notes
            values[name] = clean_notes(item[name])
            continue
        if name == "allowed_dirs_at":
            times = item[name] if isinstance(item[name], dict) else {}
            values[name] = {d: t for d, t in times.items()
                            if is_safe_dir(d) and type(t) is int and t > 0}
            continue
        value = item[name]
        kind = _TYPES[name]
        if kind in ("str", str):
            ok = isinstance(value, str)
        elif kind in ("bool", bool):
            ok = isinstance(value, bool)
        elif kind in ("int", int):
            ok = isinstance(value, int) and not isinstance(value, bool)
        else:
            ok = True
        values[name] = value if ok else _DEFAULTS[name]
    extras = item.get("provider_extras")
    if provider in ("codex", "codex-api") and isinstance(extras, dict):
        # A hand edit that isn't valid is dropped, which only leaves the chat
        # in Default mode with no extra tools, rather than refusing the file.
        kept_extras = {k: extras[k] for k in CODEX_EXTRAS
                       if k in extras and _valid_codex_extra(k, extras[k])}
        if kept_extras:
            values["provider_options"] = {**values.get("provider_options", {}), **kept_extras}
    # Charged one way or the other (#658); an unknown value is the subscription.
    values["billing"] = normalize_route(values.get("billing"))
    # Only a model the picker can offer: anything else (a hand edit, or a
    # 1M context model, which bills usage credits on every subscription)
    # would fail or cost extra on every turn. Fable is kept on the
    # subscription (#722): the plan decides whether it's offered, and its
    # turns stop at usage credits.
    if not model_allowed(values.get("model", ""), values["billing"]):
        values["model"] = ""
    if values.get("effort") not in EFFORT_LABELS:
        values["effort"] = ""
    # A time only for a rule the chat still keeps.
    kept = values.get("allowed_tools", [])
    values["allowed_tools_at"] = {r: t for r, t in values.get("allowed_tools_at", {}).items()
                                  if r in kept}
    folders = values.get("allowed_dirs", [])
    values["allowed_dirs_at"] = {d: t for d, t in values.get("allowed_dirs_at", {}).items()
                                 if d in folders}
    if values.get("fork_source") and not platform_paths.is_safe_id(values["fork_source"]):
        values["fork_source"] = ""
    if values.get("fork_at") and not (values.get("fork_source")
                                      and platform_paths.is_safe_id(values["fork_at"])):
        values["fork_at"] = ""
    # Chat options (#468): only what could be passed back safely; a hand
    # edit that couldn't is dropped rather than refused every turn.
    if not is_safe_agent(values.get("agent", "")):
        values["agent"] = ""
    if not is_safe_style(values.get("output_style", "")):
        values["output_style"] = ""
    if "instructions" in values:
        values["instructions"] = clean_instructions(values["instructions"])
    if values.get("prompt_note", "") not in CHROME_STATES:
        values["prompt_note"] = ""
    if provider != "claude":
        # These values drive only Claude runners. A foreign record must never
        # carry permissions or Remote Control into that legacy path.
        for name in ("model", "effort", "fork_source", "fork_at", "remote_control",
                     "bridge_session_id", "remote_url", "desktop_session_id",
                     "agent", "instructions", "output_style"):
            values[name] = ""
        values["prompt_fresh"] = False
        values["prompt_note"] = ""
        # Each Codex backend has a fixed billing route (#661).
        values["billing"] = "api" if provider == 'codex-api' else "subscription"
        values["allowed_tools"] = []
        values["allowed_tools_at"] = {}
        values["allowed_dirs"] = []
        values["allowed_dirs_at"] = {}
        values["disabled_mcp"] = []
        values["permission_mode"] = "auto"
        values["reply_notes"] = {}  # Claude's waits only (#749)
        values["topics"], values["topic_title"], values["topic_started_ms"] = [], "", 0
        values["topic_number"], values["topic_key"] = 0, ""
    if values["billing"] != "api":
        values["reply_costs"] = {}  # only chats on API credits have them (#692)
    return OwnSession(**values)


def _one_at_a_time(method):
    """A change to the store, or a save, with no other under way: Muse Code
    saves a turn's state from worker and monitor threads (#701), and a save
    writes every provider's file, so two at once could write an older list
    over a newer one."""
    @functools.wraps(method)
    def run(self, *args, **kwargs):
        with self._changing:
            return method(self, *args, **kwargs)
    return run


class OwnSessionStore:
    def __init__(self, path: Optional[Path] = None) -> None:
        #: Held by each change and save (_one_at_a_time). Reading (``all``,
        #: ``get``, ``contains``) never takes it: the window lists chats on
        #: its own thread, which mustn't wait for a slow disk.
        self._changing = threading.RLock()
        self.path = Path(path) if path else platform_paths.app_data_dir() / "sessions.json"
        self._files = PartitionedFile(self.path)
        #: provider -> its own companion file (SEPARATE_PROVIDERS).
        self._separate = {name: self.path.with_name(f"provider-{self.path.stem}-{name}{self.path.suffix}")
                          for name in (*SEPARATE_PROVIDERS, API_CHATS)}
        self._sessions: Dict[tuple[str, str], OwnSession] = {}
        #: identity -> the record's fields a newer release wrote, which this
        #: one doesn't read but saves back (see _unknown_fields).
        self._extras: Dict[tuple[str, str], dict] = {}
        self._needs_backup = False
        self.migration_backup: Optional[Path] = None
        self.load_error = ""
        self._save_blocked = False
        self.load()

    # -- persistence ----------------------------------------------------------

    @_one_at_a_time
    def load(self) -> None:
        self._sessions = {}
        self._extras = {}
        self.load_error = ""
        self._save_blocked = False
        try:
            foreign = self._files.read_foreign()
        except (OSError, ValueError) as exc:
            self.load_error = f"Couldn't read provider sessions ({self._files.foreign_path}): {exc}. Changes won't be saved."
            self._save_blocked = True
            foreign = None
        try:
            raw = json.loads(self.path.read_text(encoding="utf-8"))
        except FileNotFoundError:
            raw = {"version": 1, "sessions": []}
        except OSError as exc:
            # Locked or unreadable right now (antivirus, a sync tool): the
            # data may be fine, so never save over it this run.
            self.load_error = (f"Couldn't read The Chat Place's session list ({self.path}): "
                               f"{exc}. Changes won't be saved until The Chat Place is "
                               "restarted and can read it.")
            self._save_blocked = True
            return
        except ValueError as exc:
            self._set_aside(f"isn't valid JSON ({exc})")
            if self._save_blocked:
                return
            raw = {"version": 1, "sessions": []}
        items = raw.get("sessions") if isinstance(raw, dict) else None
        if not isinstance(items, list):
            self._set_aside("isn't in the expected format")
            if self._save_blocked:
                return
            raw, items = {"version": 1, "sessions": []}, []
        version = raw.get("version", 1)
        if type(version) is not int or version not in (1, 2):
            self.load_error = "Unsupported session store version. Changes won't be saved."
            self._save_blocked = True
            return
        self._needs_backup = version == 2
        mixed = False
        for item in items:
            if not isinstance(item, dict):
                if version == 2:
                    self._sessions = {}
                    self.load_error = "Invalid provider session store. Changes won't be saved."
                    self._save_blocked = True
                    return
                continue
            if item.get("provider", "claude") not in ("claude", "codex"):
                self.load_error = "Unsupported provider session. Changes won't be saved."
                self._save_blocked = True
                return
            session = _session_from_dict(item)
            if (version == 2 or item.get("provider", "claude") != "claude") and (
                    session is None or session.identity in self._sessions):
                self._sessions = {}
                self.load_error = "Invalid provider session store. Changes won't be saved."
                self._save_blocked = True
                return
            if session is not None:
                # An API chat written here by a build before its own file
                # (#663) is moved out too, before an older release reads it.
                mixed |= session.provider != "claude" or _is_api_chat(session)
                self._sessions[session.identity] = session
                self._keep_extras(session, item)
        if foreign is not None:
            entries = foreign.get("sessions")
            if foreign.get("version") != 2 or not isinstance(entries, list):
                self.load_error = "Invalid separate provider session store. Changes won't be saved."
                self._save_blocked = True
                return
            seen = set()
            for item in entries:
                session = _session_from_dict(item) if isinstance(item, dict) else None
                if session is None or session.provider == "claude" or session.identity in seen:
                    self.load_error = "Invalid separate provider session store. Changes won't be saved."
                    self._save_blocked = True
                    return
                seen.add(session.identity)
                existing = self._sessions.get(session.identity)
                if existing is not None and existing != session:
                    self.load_error = "Conflicting provider sessions. Changes won't be saved."
                    self._save_blocked = True
                    return
                self._sessions[session.identity] = session
                self._keep_extras(session, item)
        for name, path in self._separate.items():
            if not self._load_separate(name, path):
                return
        self._files.baseline(self._legacy_payload())
        # Evacuate the experimental mixed format before an older app can read
        # it again. Write the provider file first; a retry can merge duplicates.
        if (version == 2 or mixed) and not self._save_blocked:
            self._needs_backup = True
            try:
                self.save(force_legacy=True)
            except OSError as exc:
                self.load_error = f"Couldn't separate provider sessions: {exc}. Changes won't be saved."
                self._save_blocked = True

    def _load_separate(self, provider: str, path: Path) -> bool:
        """Read one provider's own companion file; False (with saving
        blocked) if it can't be trusted."""
        try:
            raw = json.loads(path.read_text(encoding="utf-8"))
        except FileNotFoundError:
            return True
        except (OSError, ValueError) as exc:
            self.load_error = f"Couldn't read {provider} sessions ({path}): {exc}. Changes won't be saved."
            self._save_blocked = True
            return False
        entries = raw.get("sessions") if isinstance(raw, dict) else None
        if not isinstance(raw, dict) or raw.get("version") != 2 or not isinstance(entries, list):
            self.load_error = f"Invalid {provider} session store ({path}). Changes won't be saved."
            self._save_blocked = True
            return False
        seen = set()
        for item in entries:
            session = _session_from_dict(item) if isinstance(item, dict) else None
            if session is None or not self._belongs(session, provider) \
                    or session.identity in seen:
                self.load_error = f"Invalid {provider} session store ({path}). Changes won't be saved."
                self._save_blocked = True
                return False
            seen.add(session.identity)
            existing = self._sessions.get(session.identity)
            if existing is not None and existing != session:
                self.load_error = "Conflicting provider sessions. Changes won't be saved."
                self._save_blocked = True
                return False
            self._sessions[session.identity] = session
            self._keep_extras(session, item)
        return True

    @staticmethod
    def _belongs(session: OwnSession, name: str) -> bool:
        """Whether a session is kept in the companion file ``name``: a
        separate provider's, or Claude's API chats' (#663)."""
        if name == API_CHATS:
            return _is_api_chat(session)
        return session.provider == name

    def _keep_extras(self, session: OwnSession, item: dict) -> None:
        extras = _unknown_fields(item)
        if extras:
            kept = self._extras.setdefault(session.identity, {})
            earlier, later = kept.get("provider_extras"), extras.get("provider_extras")
            kept.update(extras)
            if isinstance(earlier, dict) and isinstance(later, dict):
                # The same chat in two files (a mixed sessions.json and its
                # companion): keep the later settings from both.
                kept["provider_extras"] = {**earlier, **later}

    def _record(self, session: OwnSession) -> dict:
        """A session as it's written: a newer release's fields first, then
        this release's, which win if a name is in both. Codex's
        ``provider_extras`` is merged the same way, setting by setting."""
        kept = self._extras.get(session.identity, {})
        item = _stored_record(session)
        record = {**kept, **item}
        later = kept.get("provider_extras")
        if session.provider in ("codex", "codex-api") and isinstance(later, dict):
            record["provider_extras"] = {**later, **item.get("provider_extras", {})}
        return record

    def _set_aside(self, why: str) -> None:
        """Move an unreadable store out of the way, so the next save can't
        overwrite whatever is in it, and say where it went."""
        stamp = time.strftime("%Y%m%d-%H%M%S")
        backup = self.path.with_name(f"{self.path.name}.bad-{stamp}")
        try:
            os.replace(self.path, backup)
            self.load_error = (f"The Chat Place's session list ({self.path}) {why}. It was "
                               f"moved to {backup.name} in the same folder, and The Chat Place "
                               "started a new list. Its sessions' transcripts are untouched.")
        except OSError as exc:
            self.load_error = (f"The Chat Place's session list ({self.path}) {why}, and it "
                               f"couldn't be moved aside ({exc}). Changes won't be saved "
                               "until it is fixed or removed.")
            self._save_blocked = True

    def _legacy_payload(self) -> dict:
        records = []
        for session in self._sessions.values():
            # Never an API chat (#663): an older release reads this file.
            if session.provider == "claude" and not _is_api_chat(session):
                item = self._record(session)
                item.pop("provider")
                item.pop("provider_options")
                records.append(item)
        return {"version": 1, "sessions": records}

    @_one_at_a_time
    def save(self, *, force_legacy: bool = False) -> None:
        if self._save_blocked:
            raise OSError(f"Changes cannot be saved: {self.load_error}")
        if self._needs_backup and self.path.exists():
            self.migration_backup = platform_paths.backup_session_store(self.path)
        foreign = {"version": 2, "sessions": [self._record(s) for s in self._sessions.values()
                                                if s.provider not in ("claude", *SEPARATE_PROVIDERS)]}
        # Each separate provider's file first, as the provider file goes
        # before the legacy one: put back as it was if the rest fails.
        previous = {}
        try:
            for name, path in self._separate.items():
                records = [self._record(s) for s in self._sessions.values()
                           if self._belongs(s, name)]
                try:
                    previous[path] = path.read_bytes()
                except FileNotFoundError:
                    previous[path] = None
                if records or previous[path] is not None:
                    atomic_write_json(path, {"version": 2, "sessions": records})
            self._files.save(self._legacy_payload(), foreign, force_legacy=force_legacy)
        except Exception:
            # A migration keeps what it copied out (PartitionedFile keeps the
            # new provider file too), so a record moved out of the old file is
            # never left in neither (Kelly, #372).
            if not force_legacy:
                for path, contents in previous.items():
                    try:
                        if contents is None:
                            path.unlink(missing_ok=True)
                        else:
                            PartitionedFile._replace(path, contents)
                    except OSError:
                        pass
            raise
        self._needs_backup = False

    # -- access -----------------------------------------------------------------

    def all(self, provider: Optional[str] = "claude") -> List[OwnSession]:
        """Legacy callers see only Claude; None explicitly requests all agents."""
        # Copied first, in one step: another thread may add a chat meanwhile.
        return [s for s in list(self._sessions.values())
                if provider is None or s.provider == provider]

    def get(self, cli_session_id: str, provider: str = "claude") -> Optional[OwnSession]:
        return self._sessions.get((provider, cli_session_id))

    def contains(self, cli_session_id: str, provider: str = "claude") -> bool:
        return (provider, cli_session_id) in self._sessions

    @_one_at_a_time
    def add(self, session: OwnSession) -> None:
        if not platform_paths.is_safe_id(session.cli_session_id):
            raise ValueError("Not a valid session id.")
        validated = _session_from_dict(asdict(session))
        if validated is None or validated != session:
            raise ValueError("Not valid provider session settings.")
        now = int(time.time() * 1000)
        session.created_ms = session.created_ms or now
        session.last_activity_ms = session.last_activity_ms or now
        self._sessions[session.identity] = session
        self.save()

    @_one_at_a_time
    def rename_id(self, old_id: str, new_id: str, provider: str = "claude") -> None:
        """Claude reported a different session id than the one we asked for."""
        if not platform_paths.is_safe_id(new_id):
            return
        session = self._sessions.get((provider, old_id))
        if session is None:
            return
        if new_id != old_id and (provider, new_id) in self._sessions:
            raise ValueError("Session identity already exists.")
        self._sessions.pop((provider, old_id))
        extras = self._extras.pop((provider, old_id), None)
        session.cli_session_id = new_id
        self._sessions[session.identity] = session
        if extras:
            self._extras[session.identity] = extras
        self.save()

    @_one_at_a_time
    def start_topic(self, old_id: str, new_id: str, title: str = "") -> None:
        """A Claude chat goes on in a new native session, and the one it had
        becomes its latest earlier topic (#780). What belongs to the chat
        stays (its name, folder, model, Chat Options, permissions); what
        belongs to that session doesn't. If it can't be saved, nothing
        changes."""
        from .topics import clean_title, next_number
        session = self._with_topics(old_id)
        if not platform_paths.is_safe_id(new_id) or self.contains(new_id) \
                or new_id in session.native_ids():
            raise ValueError("Not a new session id.")
        self._replace(session, self._on_topic(
            session, new_id, topics=[*session.topics, self._as_earlier(session)],
            topic_title=clean_title(title), topic_started_ms=int(time.time() * 1000),
            topic_number=next_number(session), started=False))

    @_one_at_a_time
    def return_to_topic(self, current_id: str, native_id: str) -> None:
        """An earlier topic is the current one again, and the one it was
        becomes the latest of the others (#780). If it can't be saved, nothing
        changes."""
        session = self._with_topics(current_id)
        item = next((t for t in session.topics if t["native_id"] == native_id), None)
        if item is None:
            raise ValueError("That topic is no longer in the chat.")
        others = [t for t in session.topics if t is not item]
        self._replace(session, self._as_current(
            session, item, [*others, self._as_earlier(session)]))

    @_one_at_a_time
    def delete_topic(self, current_id: str, native_id: str) -> str:
        """A topic leaves the chat's record; its transcript is left alone. The
        id of the topic that's current now: the last one that was, if it was
        the current one that went. ValueError for a chat's only topic."""
        session = self._with_topics(current_id)
        if native_id not in session.native_ids():
            raise ValueError("That topic is no longer in the chat.")
        if not session.topics:
            raise ValueError("That is the chat's only topic.")
        if native_id == current_id:
            changed = self._as_current(session, session.topics[-1], session.topics[:-1])
        else:
            changed = replace(session, topics=[t for t in session.topics
                                               if t["native_id"] != native_id])
        self._replace(session, changed)
        return changed.cli_session_id

    @_one_at_a_time
    def undo_topic(self, current_id: str, before: OwnSession) -> None:
        """A chat's record as it was (``before``): its message for another
        topic didn't go."""
        session = self.get(current_id)
        if session is None or session.list_key != before.list_key:
            raise ValueError("That chat is no longer in The Chat Place's list.")
        self._replace(session, before)

    def _with_topics(self, current_id: str) -> OwnSession:
        """The chat whose current topic this is, as a copy that says the
        numbers and the key that were only worked out until now."""
        from .topics import every
        session = self.get(current_id)
        if session is None:
            raise ValueError("That chat is no longer in The Chat Place's list.")
        numbers = {topic.native_id: topic.number for topic in every(session)}
        return replace(session, topic_key=session.list_key.partition(":")[2],
                       topic_number=numbers[current_id],
                       topics=[{**item, "number": numbers[item["native_id"]]}
                               for item in session.topics])

    @staticmethod
    def _as_earlier(session: OwnSession) -> dict:
        return {"native_id": session.cli_session_id, "cwd": session.cwd,
                "title": session.topic_title, "number": session.topic_number,
                "started_ms": session.topic_started_ms or session.created_ms}

    def _as_current(self, session: OwnSession, item: dict, topics: List[dict]) -> OwnSession:
        # Its options may have changed while another topic was current, and
        # Claude Code would keep the prompt it recorded for it, so that's made
        # afresh (chat_options.py).
        return self._on_topic(session, item["native_id"], topics=topics,
                              cwd=item["cwd"] or session.cwd, topic_title=item["title"],
                              topic_started_ms=item["started_ms"], topic_number=item["number"],
                              started=True, prompt_fresh=True)

    @staticmethod
    def _on_topic(session: OwnSession, native_id: str, **changes) -> OwnSession:
        """``session`` with another native session as its current one: nothing
        that belonged to the last one is kept."""
        return replace(session, **{
            "last_activity_ms": int(time.time() * 1000), "state": IDLE, "detail": "",
            "stopped_ms": 0,
            # Copying the source again would bring its history back.
            "fork_source": "", "fork_at": "", "api_context": "",
            # Claude Code records a new system prompt for a new session.
            "prompt_fresh": False, "prompt_note": "",
            # claude.ai's copy, and the desktop app's, are of the old one.
            "bridge_session_id": "", "remote_url": "", "desktop_session_id": "",
            **changes, "cli_session_id": native_id})

    @_one_at_a_time
    def _replace(self, session: OwnSession, changed: OwnSession) -> None:
        """``changed`` in the place of the chat ``session`` is, or was copied
        from, and saved; if it can't be, nothing changes."""
        old, new = session.identity, changed.identity
        if new != old and new in self._sessions:
            raise ValueError("Session identity already exists.")
        extras = self._extras.get(old)
        # Rebuilt in order, so the chat keeps its place in the file.
        before = self._sessions
        self._sessions = {(new if key == old else key): (changed if key == old else each)
                          for key, each in before.items()}
        if extras:
            self._extras[new] = extras
        try:
            self.save()
        except Exception:
            self._sessions = before
            if new != old:
                self._extras.pop(new, None)
            raise
        if new != old:
            self._extras.pop(old, None)

    @_one_at_a_time
    def name_topic(self, cli_session_id: str, native_id: str, title: str) -> bool:
        """Name one of a chat's topics (#780); "", or the name New Topic
        offered, goes by its first message. False if the chat has no such
        topic."""
        from .topics import every, given_title
        session = self.get(cli_session_id)
        if session is None or native_id not in session.native_ids():
            return False
        title = given_title(title, next(topic.number for topic in every(session)
                                        if topic.native_id == native_id))
        if native_id == session.cli_session_id:
            self._update_name(cli_session_id, topic_title=title)
        else:
            self._update_name(cli_session_id, topics=[
                {**item, "title": title} if item["native_id"] == native_id else item
                for item in session.topics])
        return True

    @_one_at_a_time
    def rename(self, cli_session_id: str, title: str, *, provider: str = "claude") -> None:
        """The chat's own name, or an OSError with its old one still in place."""
        self._update_name(cli_session_id, provider=provider, title=title)

    @_one_at_a_time
    def _update_name(self, cli_session_id: str, *, provider: str = "claude", **changes) -> None:
        """``update``, put back if it can't be saved: you're told it wasn't,
        so the name mustn't turn up at the next read (#1003). Only for names:
        what a turn reports (its session id) is worth keeping unsaved."""
        session = self.get(cli_session_id, provider)
        before = {name: getattr(session, name) for name in changes} if session else {}
        try:
            self.update(cli_session_id, provider=provider, **changes)
        except OSError:
            for name, value in before.items():
                setattr(session, name, value)
            raise

    @_one_at_a_time
    def update(self, cli_session_id: str, *, provider: str = "claude", **changes) -> None:
        session = self.get(cli_session_id, provider)
        if session is None:
            return
        allowed = {name: value for name, value in changes.items()
                   if name in _FIELDS and name not in ("cli_session_id", "provider")}
        if "billing" in allowed and normalize_route(allowed["billing"]) != session.billing:
            # Fixed when the chat is made (#658, Kelly's decision): a chat
            # is never moved between the subscription and API credits.
            # Continuing it as a new chat is how it changes.
            raise ValueError("How a chat is charged can't be changed.")
        updated = replace(session, **allowed)
        validated = _session_from_dict(asdict(updated))
        if validated is None or validated != updated:
            raise ValueError("Not valid provider session settings.")
        for name, value in allowed.items():
            setattr(session, name, value)
        self.save()

    @_one_at_a_time
    def add_reply_cost(self, cli_session_id: str, key: str, line: str,
                       provider: str = "claude") -> bool:
        """Keep what a reply in a chat on API credits cost (#692), as its
        last line, and save. False when there's no such chat on API credits
        or nothing to keep; the oldest go once there are too many."""
        from .reply_costs import remember
        session = self.get(cli_session_id, provider)
        if session is None or session.billing != "api":
            return False
        costs = remember(session.reply_costs, key, line)
        if costs == session.reply_costs:
            return False
        self.update(cli_session_id, provider=provider, reply_costs=costs)
        return True

    @_one_at_a_time
    def add_reply_note(self, cli_session_id: str, key: str, line: str) -> bool:
        """Keep the line saying which of Claude's waits won't run (#749)
        with the reply it follows, and save. False when there's no such
        Claude chat or nothing to keep; the oldest go once there are too many."""
        from .scheduled_waits import remember_note
        session = self.get(cli_session_id, "claude")
        if session is None:
            return False
        notes = remember_note(session.reply_notes, key, line)
        if notes == session.reply_notes:
            return False
        self.update(cli_session_id, provider="claude", reply_notes=notes)
        return True

    @_one_at_a_time
    def _remove_entry(self, cli_session_id: str, provider: str) -> None:
        """The entry itself, put back if that can't be saved. The rest of
        ``remove`` has files and a lock of its own, so it isn't held here."""
        session = self._sessions.pop((provider, cli_session_id), None)
        extras = self._extras.pop((provider, cli_session_id), None)
        if session is not None:
            try:
                self.save()
            except Exception:
                self._sessions[session.identity] = session
                if extras:
                    self._extras[session.identity] = extras
                raise

    def remove(self, cli_session_id: str, provider: str = "claude") -> None:
        """Remove a session (Session, Delete Session Permanently) (its transcript is left alone)."""
        self._remove_entry(cli_session_id, provider)
        if provider in ('codex', 'codex-api'):
            # What The Chat Place saved for the chat goes with its entry: its
            # task list, its Allow for This Chat rules and its automatic
            # review history (#634). Delete Session Permanently comes here
            # whether Codex deleted the chat or no longer had it.
            # Repeating removal also retries cleanup after a sharing violation.
            CodexPlanStore(self.path.parent / 'provider-tasks' / provider).remove(cli_session_id)
            from .providers.codex_permissions import CodexPermissionStore, CodexReviewStore
            permissions = self.path.parent / 'provider-permissions' / provider
            CodexPermissionStore(permissions).remove(cli_session_id)
            CodexReviewStore(permissions).remove(cli_session_id)
            if provider == 'codex-api':
                from .providers.codex_api import _BASELINES_LOCK
                from .provider_storage import atomic_write_json
                with _BASELINES_LOCK:
                    path = self.path.parent / 'openai-billing' / 'codex-token-baselines.json'
                    try:
                        saved = json.loads(path.read_text(encoding='utf-8'))
                    except (FileNotFoundError, ValueError):
                        saved = {}
                    if isinstance(saved, dict) and cli_session_id in saved:
                        saved.pop(cli_session_id)
                        atomic_write_json(path, saved)
