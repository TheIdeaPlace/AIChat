"""Muse Code session discovery and point-in-time read-only history.

Uses session/list and session/read, never session/resume or raw log files.
External history is not evidence of ownership, a live turn, or permission to
send. Experimental schema compatibility is enforced by the connection.
"""
from __future__ import annotations

import contextlib
import functools
from collections import OrderedDict
from dataclasses import dataclass, field, replace
from datetime import datetime
import re
import threading
import time
import uuid

from ..aside import NOTHING_FINISHED, AsideEvent
from ..own_store import OwnSession
from ..sessions import IDLE, NEEDS_YOU, SessionInfo, STATUS_UNAVAILABLE, WORKING
from ..titles import clean_title
from ..transcript import (Transcript, ChatMessage, USER, ASSISTANT, TOOL,
                          TOOL_RESULT, THINKING, ERROR, EVENT, COMPACTION, REPLY_KINDS)
from ..ui_text import last_message_line, reply_line
from .base import Snapshot, SessionCapabilities
from . import muse_changes, muse_rawlog, muse_subagents, muse_usage
from .muse_connection import (ExecutionConnection, HistoryConnection, ManagedMuseConnection, MuseHistoryError,
                              MuseRequestError, MuseRequestMisrouted, MuseRequestNotSent,
                              MuseRequestTooLarge, MuseSendUncertain, MuseUnsupportedBuild,
                              MuseBlockedBuild, MuseTurnRunning, blocked_notice, unverified_notice)


def _text(value):
    return value if isinstance(value, str) else ""


def shown(text: str) -> str:
    """``text`` as shown and said: a control character as an escape (Muse
    Code sends a socket path, for one, unescaped, and a question comes from
    the model), lines and tabs kept. Only for showing: what goes back to
    Muse Code, an answer's label, goes as it came."""
    return "".join(char if char in "\n\t" or not (ord(char) < 32 or 0x7f <= ord(char) <= 0x9f)
                   else f"\\x{ord(char):02x}" for char in text)


def _identity(value):
    return (isinstance(value, str) and 0 < len(value) <= 256
            and not any(ord(char) < 32 for char in value))


#: Items with no turn that a new chat can do without: notices and reminders
#: Muse Code puts before a chat's first message, skill reads, reasoning, and
#: a tool call's arguments as they stream. Any other kind, one this app
#: doesn't know included, is shown in the chat, so a copy would lose it (#701).
_HARMLESS_TURNLESS = ("systemNotice", "reminderChild", "skillRead", "reasoning",
                      "toolCallArguments")
#: A compaction in these folded nothing.
_FOLDED_NOTHING = ("failed", "cancelled")


def _lost_before(items, unreadable=False):
    """What a copy stopping at turns would lose from ``items``, the history
    before a message: "compacted" for what a compaction left (earlier
    history, or a compaction that didn't fail: one running may yet fold what
    came before), "unreadable" when something there couldn't be read (it may
    be anything), "turnless" for anything else shown with no turn of its
    own, or None. ``items`` are folded, as the chat shows them; retracted
    ones aren't shown, so they aren't lost (#701)."""
    lost = "unreadable" if unreadable else None
    for item in items:
        if item.get("retracted") is True:
            continue
        kind = item.get("kind")
        if kind == "earlierHistory" or (kind == "compaction"
                                        and item.get("status") not in _FOLDED_NOTHING):
            return "compacted"
        if (kind != "compaction" and kind not in _HARMLESS_TURNLESS
                and not _identity(item.get("turnId")) and lost is None):
            lost = "turnless"
    return lost


def _milliseconds(value):
    if not isinstance(value, str):
        return 0
    try:
        stamp = datetime.fromisoformat(value.replace("Z", "+00:00"))
        return max(0, int(stamp.timestamp() * 1000)) if stamp.tzinfo else 0
    except (ValueError, OverflowError, OSError):
        return 0


def session_from_muse(value):
    if not isinstance(value, dict) or not _identity(value.get("sessionId")):
        raise MuseHistoryError("Muse Code returned unreadable session metadata. Try refreshing.")
    ident = value["sessionId"]
    title = next((_text(value.get(field)).strip() for field in ("name", "title", "firstUserPrompt")
                  if _text(value.get(field)).strip()), "Untitled Muse Code chat")
    title = clean_title("".join(char if char.isprintable() else " " for char in title))
    title = title or "Untitled Muse Code chat"
    return SessionInfo(source="app_server", key=f"muse:{ident}", title=title,
                       cwd=_text(value.get("workspaceRoot")), cli_session_id=ident,
                       provider="muse", provider_label="Muse Code",
                       created_ms=_milliseconds(value.get("createdAt")),
                       last_activity_ms=_milliseconds(value.get("updatedAt")),
                       # A stored fold's idle/notLoaded is not a live assertion
                       # about another host. Never invent finished turns from it.
                       state=STATUS_UNAVAILABLE)


#: What a usage/refresh says of the plan itself; usage/read gives neither.
PLAN_KEYS = ("tierName", "subscriptionActive")

#: Why Muse Code served a history of "none" (HistoryNoneReason), in words
#: that end "Muse Code didn't give this chat's history: ...". Its list is open:
#: a reason not here is named only when it's a plain word (#701 review).
NO_HISTORY_REASONS = {
    "excluded": "it left the history out of its reply",
    "cursorSuffix": "it sent only what changed since an earlier read",
    "historyBudget": "the chat is longer than it sends in one reply",
    "projectionUnavailable": "it couldn't build the chat's history view",
    "projectionReadLimit": "the chat's history is larger than it reads at once",
    "projectionRebuildFailed": "it couldn't rebuild the chat's history view",
}
_REASON_NAME = re.compile(r"[A-Za-z]{1,64}")


class MuseNoHistory(MuseHistoryError):
    """Muse Code answered with no history at all (mode "none"), with its
    reason: seen on 1.5.1, where the chat had looked empty, its reason lost
    (#701 review). ``reason``: Muse Code's own name for it, a plain word, or
    "" when it gave none the app can repeat."""

    def __init__(self, reason=None):
        plain = isinstance(reason, str) and _REASON_NAME.fullmatch(reason) is not None
        self.reason = reason if plain else ""
        if reason is None:
            why = ", and didn't say why."
        elif plain and reason in NO_HISTORY_REASONS:  # a list isn't looked up
            why = f": {NO_HISTORY_REASONS[reason]} ({reason})."
        elif plain:
            why = f", for a reason this version of The Chat Place doesn't know ({reason})."
        else:
            why = ", for a reason this version of The Chat Place doesn't know."
        super().__init__(f"Muse Code didn't give this chat's history{why} Read it in Muse Code, "
                         "or try refreshing.")


def _history_items(result):
    history = result.get("history")
    if not isinstance(history, dict):
        raise MuseHistoryError("Muse Code didn't return readable history. Try refreshing.")
    mode = history.get("mode")
    if mode == "none":
        raise MuseNoHistory(history.get("noneReason"))
    if mode == "inline" and history.get("snapshot") is None:
        items = history.get("items")
    elif mode == "snapshot" and history.get("items") is None:
        snapshot = history.get("snapshot")
        if (not isinstance(snapshot, dict) or type(snapshot.get("schemaVersion")) is not int
                or snapshot["schemaVersion"] != 1
                or snapshot.get("viewCursor") != result.get("viewCursor")
                or not isinstance(snapshot.get("state"), dict)):
            raise MuseHistoryError("Muse Code returned an unsupported history snapshot. Read it in Muse Code.")
        items = snapshot["state"].get("items")
    else:
        # An anchored snapshot can omit older items. Do not silently present
        # that tail as complete, or attach to a session to recover its history.
        raise MuseHistoryError("Complete history isn't available from Muse Code. Read it in Muse Code or try refreshing.")
    if not isinstance(items, list):
        raise MuseHistoryError("Muse Code returned unreadable history. Try refreshing.")
    return items


#: How a workflow item's status is said after its description.
#: Said after the conversation Muse Code kept from before a compaction (#701).
EARLIER_TOOLS_NOTE = ("Muse Code compacted this chat here. The messages above are what it kept "
                      "from before; its tool calls from then weren't kept, so their file changes "
                      "and commands aren't listed.")
#: The same once its tool calls were rebuilt from Muse Code's log (#701).
EARLIER_TOOLS_REBUILT = ("Muse Code compacted this chat here. The messages above are what it kept "
                         "from before; their file changes and commands are listed from Muse Code's "
                         "own log.")
#: The same while Muse Code's log hasn't been read to its end: still being
#: read, or it stopped answering part-way (#701).
EARLIER_TOOLS_PARTIAL = ("Muse Code compacted this chat here. The messages above are what it kept "
                         "from before; Muse Code's own log hasn't been read to its end, so their "
                         "file changes and commands may not all be listed.")

WORKFLOW_STATUS = {"inProgress": " (running in the background)", "completed": " (finished)",
                   "failed": " (failed)", "cancelled": " (stopped)"}


def background_work(result) -> bool:
    """Whether a full session/read shows a workflow still running: Muse ends
    the turn that starts one, then starts another with its results (1.4.24).
    Its sub-agents' permission requests come in between, on this chat."""
    try:
        items = _history_items(result)
    except MuseHistoryError:
        return False
    latest = {}  # the newest revision of each workflow, as the transcript folds them
    for item in items:
        if (isinstance(item, dict) and item.get("kind") == "workflow" and _identity(item.get("itemId"))
                and type(item.get("revision")) is int):
            old = latest.get(item["itemId"])
            if old is None or item["revision"] > old["revision"]:
                latest[item["itemId"]] = item
    return any(item.get("status") == "inProgress" and item.get("retracted") is not True
               for item in latest.values())


def _foldable(item) -> bool:
    """Whether a history item can be read at all: one that can't is counted,
    not shown."""
    return (isinstance(item, dict) and _identity(item.get("itemId"))
            and isinstance(item.get("kind"), str)
            and type(item.get("revision")) is int and item["revision"] >= 0
            and isinstance(item.get("status"), str))


def _fold_items(items):
    """History items as the chat shows them: each item at its newest
    revision, in order, and how many couldn't be read. Retracted items are
    kept (marked), for the caller to leave out. The transcript and the check
    of which turn a reply is from both read it so (#701)."""
    folded, unreadable = OrderedDict(), 0
    for item in items:
        if not _foldable(item):
            unreadable += 1
            continue
        old = folded.get(item["itemId"])
        if old is None or item["revision"] > old["revision"]:
            folded[item["itemId"]] = item
        elif item != old:
            # A conflicting or regressing revision cannot replace newer data.
            unreadable += 1
    return folded, unreadable


def _reply_is_from(items, ends) -> bool:
    """Whether the reply an agent conversation reads (what follows your last
    message, turn_result) is from one of the turns ``ends`` (#701): your
    last message, as the transcript folds them, is that turn's, and nothing
    of another turn follows it but a compaction (a turn started in Muse Code
    by a skill or shell command has no message of yours). Anything
    doubtful is no: handing on the wrong reply is worse than none."""
    shown = [item for item in _fold_items(items)[0].values() if item.get("retracted") is not True]
    last = max((i for i, item in enumerate(shown)
                if item["kind"] == "userMessage" and isinstance(item.get("text"), str)),
               default=None)
    if last is None or shown[last].get("turnId") not in ends:
        return False
    # After it, only the turn's own items (each with one of its IDs) and
    # compactions: an item with no turn ID, or another's, isn't surely its
    # own. Earlier history holds messages of yours, after this one.
    return all(item["kind"] == "compaction" or item.get("turnId") in ends
               for item in shown[last + 1:])


def transcript_from_muse(result, native_id):
    if (not isinstance(result, dict) or not isinstance(result.get("session"), dict)
            or result["session"].get("sessionId") != native_id
            or not isinstance(result.get("viewCursor"), str) or not result["viewCursor"]):
        raise MuseHistoryError("Muse Code didn't return the requested chat's history. Try refreshing.")
    transcript = Transcript(model=_text(result["session"].get("modelId")))
    # What an edit's relative path is relative to (#701).
    cwd = _text(result["session"].get("workspaceRoot"))
    items = _history_items(result)
    folded, transcript.unreadable_lines = _fold_items(items)
    for ident, item in folded.items():
        if item.get("retracted") is True:
            continue
        kind = item["kind"]
        key = f"muse:{native_id}:{ident}"
        stamp = _text(item.get("recordedAt"))
        if stamp:
            if not transcript.first_time:
                transcript.first_time = stamp
            transcript.last_time = stamp
        # Muse keeps a very long item cut short in its history: say so on
        # the text that was cut (not the command line), rather than count
        # it against the whole chat.
        shortened = item.get("truncated") is True

        def add(message_kind, text, suffix="", whole=False):
            if shortened and not whole:
                text = text.rstrip() + "\n\n(Shortened by Muse Code.)"
            transcript.messages.append(ChatMessage(message_kind, text, timestamp=stamp,
                key=key + suffix, assistant_name="Muse Code", turn=transcript.turns))
        if kind in ("userMessage", "agentMessage"):
            if not isinstance(item.get("text"), str):
                transcript.unreadable_lines += 1
                continue
            if kind == "userMessage":
                transcript.turns += 1
            add(USER if kind == "userMessage" else ASSISTANT, item["text"])
        elif kind in ("toolCall", "userShell"):
            tool = _text(item.get("tool")) or ("Shell" if kind == "userShell" else "Tool")
            args = _text(item.get("args")) or _text(item.get("commandText"))
            add(TOOL, f"{tool}: {args}" if args else tool, whole=isinstance(item.get("visibleOutput"), str))
            if isinstance(item.get("visibleOutput"), str):
                add(TOOL_RESULT, item["visibleOutput"], ":output")
            # Changed Files and Lists' Commands tab (#701), keyed to the
            # tool call's own message, as Claude's are.
            edit = muse_changes.file_edit(item, transcript.turns, cwd)
            if edit is not None:
                transcript.edits.append(edit)
            ran = muse_changes.command(item, transcript.turns, stamp, key)
            if ran is not None:
                transcript.commands.append(ran)
        elif kind == "reasoning":
            summary = item.get("summary")
            text = _text(item.get("text"))
            if not text and isinstance(summary, list) and all(isinstance(s, str) for s in summary):
                text = "\n".join(summary)
            if text:
                add(THINKING, text)
        elif kind == "systemNotice" and isinstance(item.get("fallbackText"), str):
            add(ERROR if item.get("noticeSeverity") == "error" else EVENT, item["fallbackText"])
        elif kind == "reminderChild" and isinstance(item.get("fallbackText"), str):
            # A reminder's child summary is activity, not unreadable content.
            add(EVENT, item["fallbackText"])
        elif kind == "skillRead":
            # Muse loaded a skill (installed 1.4.20): activity, like a reminder.
            selector = _text(item.get("selector"))
            for source in ("bundled:", "user:", "project:", "plugin:"):
                if selector.startswith(source):
                    selector = selector[len(source):]
                    break
            add(EVENT, f"Muse Code read the {selector} skill." if selector else "Muse Code read a skill.",
                whole=True)
        elif kind == "compaction":
            add(COMPACTION, _text(item.get("fallbackText")) or "Muse Code compacted the conversation.")
        elif kind == "earlierHistory":
            # After a compaction, the conversation before it (installed
            # 1.4.24): its messages only, as role and text. Its tool calls,
            # and so the file changes and commands they made, aren't kept.
            earlier = item.get("earlierHistory")
            messages = earlier.get("messages") if isinstance(earlier, dict) else None
            if not isinstance(messages, list):
                transcript.unreadable_lines += 1
                continue
            for index, message in enumerate(messages):
                if not isinstance(message, dict) or not isinstance(message.get("text"), str):
                    transcript.unreadable_lines += 1
                    continue
                role = message.get("role")
                if role == "user":
                    transcript.turns += 1
                elif role != "assistant":
                    continue
                add(USER if role == "user" else ASSISTANT, message["text"], f":{index}")
            add(EVENT, EARLIER_TOOLS_NOTE, ":tools", whole=True)
        elif kind == "toolCallArguments":
            # A tool call's arguments as the model writes them (1.5.5,
            # experimental, so sent to the app): the toolCall that follows is
            # authoritative, so this is passed over, not counted unreadable.
            continue
        elif kind in ("workflow", "subagent") and _text(item.get("fallbackText")).strip():
            # A workflow runs in the background after its turn ends, and its
            # sub-agents are its parts (1.4.24). Their result comes as Muse's
            # next reply. Only the workflow's status is said: installed 1.4.24
            # leaves a sub-agent item in progress after its workflow completes.
            text = _text(item["fallbackText"]).strip()
            if kind == "workflow":
                text += WORKFLOW_STATUS.get(item["status"], "")
            add(EVENT, text, whole=True)
        else:
            # The wire's fallbackText is explicitly intended for unknown kinds.
            # Never dump an unrecognized object as JSON into the conversation.
            fallback = _text(item.get("fallbackText"))
            if fallback:
                add(EVENT, fallback)
            transcript.unreadable_lines += 1
    transcript.lines_read = len(items)
    if transcript.unreadable_lines:
        transcript.messages.append(ChatMessage(ERROR,
            "Some Muse Code history items couldn't be displayed completely. Read the full history in Muse Code.",
            key=f"muse:{native_id}:history-warning", assistant_name="Muse Code"))
    return transcript


def compacted(result) -> bool:
    """Whether session/read's history starts after a compaction."""
    try:
        return any(isinstance(item, dict) and item.get("kind") == "earlierHistory"
                   for item in _history_items(result))
    except MuseHistoryError:
        return False


def _compactions(result) -> frozenset:
    """Which compactions session/read's history shows, to tell when there's a
    newer one: its earlier history and its compactions, by ID and revision.
    One running, failed or stopped has folded nothing (#701)."""
    return frozenset(
        (item["itemId"], item["revision"])
        for item in _fold_items(_history_items(result))[0].values()
        if item["kind"] == "earlierHistory"
        or (item["kind"] == "compaction" and item["status"] != "inProgress"
            and item["status"] not in _FOLDED_NOTHING))


def fill_earlier(transcript, result, calls, native_id, whole: bool = True,
                 asking: bool = True) -> None:
    """Add the file changes and commands from before a compaction, rebuilt
    from the raw log (``calls``, in the history's item shape), to
    ``transcript``: those the history no longer has, in their own turns. The
    note after the earlier messages then says where they came from, and the
    Commands tab's rows go to it, as their tool calls have no message.
    ``whole`` is False when the last read didn't get to the log's end: the
    note then says they may not all be listed, unless none were rebuilt and
    the log is no longer ``asking`` (and was never read to its end), when it
    says they weren't kept (#701)."""
    have = {item.get("callId") for item in _history_items(result)
            if isinstance(item, dict) and item.get("kind") == "toolCall"}
    cwd = _text(result["session"].get("workspaceRoot"))
    note = next((m for m in transcript.messages if m.text == EARLIER_TOOLS_NOTE), None)
    key = note.key if note is not None else f"muse:{native_id}:earlier"
    edits, commands = [], []
    for call in calls:
        if call.get("callId") in have:
            continue
        edit = muse_changes.file_edit(call, call["turn"], cwd)
        if edit is not None:
            edits.append(edit)
        ran = muse_changes.command(call, call["turn"], "", key)
        if ran is not None:
            commands.append(ran)
    transcript.edits[:0] = edits
    transcript.commands[:0] = commands
    if note is not None and (whole or calls or asking):
        index = transcript.messages.index(note)
        text = EARLIER_TOOLS_REBUILT if whole else EARLIER_TOOLS_PARTIAL
        transcript.messages[index] = replace(note, text=text)


#: Muse Code's answers to log/page that say it won't serve this chat's raw
#: log, as opposed to a read that failed once: -32603, an older chat's log
#: (1.4.24 to 1.5.5); -32010, the rawLog capability not granted; -32601, a
#: build without log/page (#701).
RAW_LOG_REFUSALS = (-32603, -32010, -32601)
#: Failures in a row, not refusals, after which the raw log isn't asked again
#: while the chat is open: each try can hold up the chat's refresh (a long
#: log timing out), so a failure that repeats is treated as one (#701).
RAW_LOG_TRIES = 3


class MuseReader:
    def __init__(self, connection, native_id, *, closed=None, on_read=None):
        self.connection, self.native_id = connection, native_id
        self.transcript = Transcript()
        self._closed = closed or threading.Event()
        self._on_read = on_read
        self._loaded = False
        #: The raw log's rebuild, kept so only new records are read (#701);
        #: refused once, it isn't asked again for this reader.
        self._raw = None
        self._raw_refused = False
        self._raw_failures = 0
        #: The compactions the history showed when the log was last read to
        #: its end: a newer one's calls may not have been read (#701).
        self._raw_compactions = None
        #: Sub-agents from before a compaction, rebuilt from the raw log: a
        #: snapshot the Subagents tracker reads from its own worker (#701).
        self.earlier_subagents = ()

    def refresh(self):
        if self._closed.is_set():
            raise MuseHistoryError("Muse Code history is closed.")
        result = self.connection.request("session/read", {"sessionId": self.native_id, "excludeItems": False})
        candidate = transcript_from_muse(result, self.native_id)
        # Sub-agents from before a compaction: Muse Code lists them, with how
        # each went (prunedSubagents); the raw log adds their names, tasks
        # and turns, when it can be read.
        pruned = muse_subagents.pruned_of(result) if compacted(result) else []
        rebuilt = ()
        if compacted(result) and not self._raw_refused:
            # Its tool calls from before a compaction, from the raw log (#701).
            if self._raw is None:
                self._raw = muse_rawlog.RawLogRebuild()
            reached = self._raw.position
            try:
                self._raw.read(self.connection, self.native_id)
                self._raw_failures = 0
                if self._raw.reached_end:
                    self._raw_compactions = _compactions(result)
            except Exception as error:  # noqa: BLE001 - a refusal, or a failure: see below
                if isinstance(error, MuseRequestError) and error.code in RAW_LOG_REFUSALS:
                    # Not granted, or an older chat's log: what Muse Code
                    # kept shows, and it isn't asked again. -32603 is also
                    # its internal error, so pages already read stay shown.
                    self._raw_refused = True
                    if not self._raw.fed:
                        self._raw = None
                elif self._raw.position != reached:
                    # Further than last time (a long log, read a page at a
                    # time): getting on, not failing the same way.
                    self._raw_failures = 0
                else:
                    # Read again next time, unless it keeps failing.
                    self._raw_failures += 1
                    if self._raw_failures >= RAW_LOG_TRIES:
                        self._raw_refused = True
        if compacted(result) and self._raw is not None:
            # What's been rebuilt so far stays on show, even when this read
            # failed or the log has stopped being asked (#701).
            fill_earlier(candidate, result, self._raw.items(), self.native_id,
                         whole=(self._raw.reached_end
                                and self._raw_compactions == _compactions(result)),
                         asking=not self._raw_refused or self._raw.ever_reached_end)
            rebuilt = tuple(self._raw.subagents())
        self.earlier_subagents = muse_subagents.with_pruned(rebuilt, pruned)
        if self._closed.is_set():
            raise MuseHistoryError("Muse Code history is closed.")
        changed = not self._loaded or candidate != self.transcript
        if changed:
            self.transcript = candidate
        self._loaded = True
        if self._on_read is not None:
            self._on_read(self.native_id, candidate)
        return changed


class MuseProvider:
    provider_id = "muse"
    MAX_PAGES = 1000
    #: The whole list's deadline: room for one page as slow as session/list's
    #: own limit (60 seconds, #701), and the rest. Each page is given only
    #: the time left, so the list never runs past it.
    DISCOVERY_SECONDS = 90.
    PLAN_CACHE_SECONDS = 60

    def __init__(self, connection=None, *, executable=None, execution=None):
        self.connection = connection if connection is not None else ManagedMuseConnection(executable)
        self._execution = execution
        self._owned = MuseOwnedChats(execution) if execution is not None else None
        self._closed = threading.Event()
        self._previews = OrderedDict()
        self._preview_lock = threading.Lock()
        self._plan, self._plan_until = None, 0.0
        self._plan_lock = threading.Lock()

    def running_build(self) -> tuple:
        """The Muse Code running now, for a bug report: (its version, whether
        the app was checked with it); ("", True) when none is. The one that
        runs chats first. Nothing is asked or started."""
        for connection in (self._execution, self.connection):
            version = getattr(connection, "server_version", "")
            if version:
                return version, getattr(connection, "verified", True) is not False
        return "", True

    def _check(self, session):
        if self._closed.is_set():
            raise MuseHistoryError("Muse Code history is closed.")
        if session.provider != "muse" or not _identity(session.cli_session_id):
            raise MuseHistoryError("Not a Muse Code session.")

    def collect(self):
        if self._closed.is_set():
            raise MuseHistoryError("Muse Code history is closed.")
        # Lists chats other processes made since the host started: a 1.4.28
        # or later host does that itself, so this restarts only an older
        # one, and only now and then (refresh_catalog, #701).
        refresh = getattr(self.connection, "refresh_catalog", None)
        if callable(refresh):
            refresh()
        sessions, identities, cursors = [], set(), set()
        cursor = None
        deadline = time.monotonic() + self.DISCOVERY_SECONDS
        for _ in range(self.MAX_PAGES):
            if self._closed.is_set() or time.monotonic() >= deadline:
                raise MuseHistoryError("Muse Code session discovery didn't finish. Try refreshing.")
            params = {"limit": 200}
            if cursor is not None:
                params["cursor"] = cursor
            left = deadline - time.monotonic()
            result = self.connection.request(
                "session/list", params, limit=min(HistoryConnection.SLOW_REQUESTS["session/list"], left))
            if (not isinstance(result, dict) or not isinstance(result.get("sessions"), list)
                    or "nextCursor" not in result or len(result["sessions"]) > 200):
                raise MuseHistoryError("Muse Code returned an incomplete session list. Try refreshing.")
            for raw in result["sessions"]:
                if isinstance(raw, dict) and isinstance(raw.get("sideFrom"), dict):
                    continue  # a side chat (Ask Aside's): Muse Code marks them
                info = session_from_muse(raw)
                if info.identity not in identities:
                    identities.add(info.identity)
                    sessions.append(info)
            cursor = result["nextCursor"]
            if cursor is None:
                if self._closed.is_set():
                    raise MuseHistoryError("Muse Code history is closed.")
                # A blocked build, or one the app hasn't checked: a warning (#701).
                version = getattr(self.connection, "server_version", "")
                why = getattr(self.connection, "blocked", "")
                notices = ({"muse": blocked_notice(version, why)} if why else
                           {} if getattr(self.connection, "verified", True) is not False else
                           {"muse": unverified_notice(version)})
                return Snapshot(sessions=sessions, provider_notices=notices)
            if not isinstance(cursor, str) or not cursor or len(cursor) > 8192 or cursor in cursors:
                raise MuseHistoryError("Muse Code returned an incomplete session list. Try refreshing.")
            cursors.add(cursor)
        raise MuseHistoryError("Muse Code's session list is too large to finish. Read it in Muse Code.")

    def capabilities(self, session):
        self._check(session)
        # Foreign chats stay read-only even when execution exists; only
        # chats started here can send, stop, or answer permissions.
        enabled = self._owned is not None and session.is_own
        # Usage and Context is for every chat, read-only ones too, as for the
        # other providers: a chat started elsewhere gets the plan's lines and
        # says its context is known only for chats started here (#701).
        # Continue Here copies a chat started elsewhere into one of this app's
        # own (#701), as Copilot's does; one started here is replied to.
        fork = self._owned is not None and not session.is_own
        # Changed Files is read from the history, so every Muse Code chat has
        # it, read-only ones too, as Copilot's do (#701).
        return SessionCapabilities(send=enabled, approvals=enabled, steer=enabled, aside=enabled,
                                   attachments=enabled, usage=True, fork=fork, changes=True)

    def fork_owned(self, source, title, profile=""):
        """Continue Here for a chat started in Muse Code (continue_copy)."""
        self._check(source)
        if source.is_own:
            raise MuseHistoryError(f"{source.title} was started here; reply to it instead.")
        return self._owned_chats().continue_copy(source.cli_session_id, source.cwd, title, profile)

    def usage_lines(self, session):
        """Usage and Context (Ctrl+Shift+U, #701): the chat's context and last
        turn's tokens, for a chat started here, from its view; then the
        account's plan, kept a minute as Copilot's quota is (Muse Code
        refreshes it at most once a minute anyway)."""
        self._check(session)
        if not session.is_own:
            lines = [muse_usage.CONTEXT_ONLY_HERE]
        else:
            try:
                lines = muse_usage.context_lines(*self._owned_chats().usage_events(session.cli_session_id))
            except MuseHistoryError:
                lines = ["Context: Muse Code couldn't say how full it is. Try again."]
        return lines + self._plan_lines()

    def _plan_lines(self):
        with self._plan_lock:
            if self._plan is None or time.monotonic() >= self._plan_until:
                try:
                    self._plan = tuple(muse_usage.plan_lines(self._owned_chats().plan_usage()))
                except MuseHistoryError:
                    self._plan = (muse_usage.PLAN_UNAVAILABLE,)
                self._plan_until = time.monotonic() + self.PLAN_CACHE_SECONDS
            return list(self._plan)

    def owned_state(self, record):
        """The Status column for a chat started here: what its last check
        found (MuseOwnedChats.last_status), asking Muse Code nothing. The
        monitor checks every chat with a turn running, and a send says
        Working at once; asking each chat in turn on every refresh held up
        the whole list, Claude's and Codex's rows included (#701). Not
        checked since the app started, a chat is idle: its turns run only in
        the app's own host. Unknown when that host isn't available."""
        if self._owned is None or not self._owned.available():
            return STATUS_UNAVAILABLE
        return self._owned.last_status(record)

    def execution_available(self):
        return self._owned is not None and self._owned.available()

    def can_create(self):
        return self.execution_available()

    def turn_in_flight_owned(self, record):
        """Whether a turn the window started is still using this chat."""
        if (not isinstance(record, OwnSession) or record.provider != "muse"
                or not _identity(record.cli_session_id)):
            raise MuseHistoryError("Not a Muse Code chat started here.")
        return self._owned is not None and self._owned.in_flight(record.cli_session_id)

    def owned_ready(self, record):
        if (not isinstance(record, OwnSession) or record.provider != "muse"
                or not _identity(record.cli_session_id)):
            raise MuseHistoryError("Not a Muse Code chat started here.")
        return self.execution_available()

    def prepare_owned(self, record):
        if not self.owned_ready(record):
            raise MuseHistoryError("Muse Code execution is unavailable. Check its installation and refresh.")
        return self._owned_chats().prepare(record)

    def set_owned_persistence(self, callback):
        self._owned_chats().set_persistence(callback)

    def poll_owned(self, record):
        return self._owned_chats().poll(record)

    def _owned_chats(self):
        if self._closed.is_set() or self._owned is None or not self._owned.available():
            raise MuseHistoryError("Muse Code execution is unavailable. Check its installation and refresh.")
        return self._owned

    def create_owned(self, cwd, title, profile=""):
        if self._closed.is_set():
            raise MuseHistoryError("Muse Code history is closed.")
        return self._owned_chats().create(cwd, title, profile)

    def model_choices(self):
        """New Session's models and permission profiles (new_chat_choices)."""
        return self._owned_chats().new_chat_choices()

    def send_owned(self, record, text, *, idempotency_key=None):
        return self._owned_chats().send(record, text, idempotency_key=idempotency_key)

    def settle_owned(self, record):
        if self._owned is not None:
            self._owned.settle(record)

    def prepare_settings_owned(self, record):
        """This chat's models for Change Model: (id, label, active) each."""
        return self._owned_chats().models(record)

    def set_model_owned(self, record, model_id):
        return self._owned_chats().set_model(record, model_id)

    def aside_owned(self, record, question, on_event, on_side=None):
        """Ask Aside: a started MuseAsideRunner for this chat."""
        return MuseAsideRunner(self._owned_chats(), record, question, on_event, on_side=on_side).start()

    def retry_owned(self, record, message_key, title):
        """Retry from Here: a new chat of this one's history before your message."""
        return self._owned_chats().retry(record, message_key, title)

    def branch_owned(self, record, message_key, title):
        """Branch from Here: a new chat of this one's history through a message's turn."""
        return self._owned_chats().branch(record, message_key, title)

    def tasks_owned(self, record):
        """Stop Background Task's choices: this chat's running background work."""
        return self._owned_chats().tasks(record)

    def stop_task_owned(self, record, task_id):
        return self._owned_chats().stop_task(record, task_id)

    def skills_owned(self, record):
        """This chat's skills for Insert Command or Skill."""
        return self._owned_chats().skills(record)

    def prepare_mode_owned(self, record):
        """Change Permission Mode's choices: ((profile, label), ...), now."""
        return self._owned_chats().modes(record)

    def set_mode_owned(self, record, profile):
        return self._owned_chats().set_mode(record, profile)

    def prepare_effort_owned(self, record):
        """This chat's efforts for Change Effort: ((tier, label), ...), now."""
        return self._owned_chats().efforts(record)

    def compact_owned(self, record):
        """Compact this chat's context (#701): the compactions already there."""
        return self._owned_chats().compact(record)

    def compaction_state_owned(self, record, before):
        return self._owned_chats().compaction_state(record, before)

    def turn_reply_owned(self, record):
        """The ended turn's reply and changed files, for an agent conversation (#701)."""
        return self._owned_chats().turn_result(record)

    def set_effort_owned(self, record, tier):
        return self._owned_chats().set_effort(record, tier)

    def steer_owned(self, record, text):
        return self._owned_chats().steer(record, text)

    def stop_owned(self, record):
        return self._owned_chats().stop(record)

    def pending_approvals_owned(self, record):
        return self._owned_chats().pending_approvals(record)

    def answer_owned(self, record, approval, decision, answers=None):
        return self._owned_chats().answer(record, approval, decision, answers)

    def has_history(self, session):
        self._check(session)
        return True

    def open_reader(self, session):
        self._check(session)
        connection = self._execution if session.is_own and self._execution is not None else self.connection
        return MuseReader(connection, session.cli_session_id,
                          closed=self._closed, on_read=self._remember)

    def last_reply(self, session):
        reader = self.open_reader(session)
        reader.refresh()
        reply = reader.transcript.last_reply()
        return reply.text if reply else ""

    def _remember(self, ident, transcript):
        message = next((m for m in reversed(transcript.messages) if m.kind in (USER, ASSISTANT)), None)
        # Express's latest reply too, as Codex keeps it: Links, Lists, Code
        # Blocks, Shift+Enter and Ctrl+C there need one, and the newest line
        # may be your own message (#701).
        reply = next((m for m in reversed(transcript.messages)
                      if m.kind in REPLY_KINDS and m.text.strip()), None)
        with self._preview_lock:
            self._previews[ident] = (
                last_message_line(message.label, message.text) if message else "",
                reply_line(reply.text) if reply is not None else "")
            self._previews.move_to_end(ident)
            while len(self._previews) > 128:
                self._previews.popitem(last=False)

    def cached_last_messages(self, sessions):
        with self._preview_lock:
            for session in sessions:
                session.last_message, session.last_reply = self._previews.get(
                    session.cli_session_id, ("", ""))

    def ask_for_new_chats(self):
        """F5: an older Muse Code's history host is restarted at the next
        pass, to list chats made in Muse Code itself (#701)."""
        ask = getattr(self.connection, "ask_for_new_chats", None)
        if callable(ask):
            ask()

    def forget_last_messages(self):
        with self._preview_lock:
            self._previews.clear()

    def close(self):
        self._closed.set()
        try:
            self.connection.close()
        finally:
            # Even if that failed: left running, the chats' process would go
            # on with a turn nobody can see or stop (#701).
            execution = getattr(self, "_execution", None)
            if execution is not None:
                execution.close()


@dataclass(frozen=True)
class MuseApproval:
    """A native request, with the host's exact choice and question identities."""
    native_id: str
    request_id: str
    kind: str
    summary: str
    details: str = ""
    choices: tuple = ()
    questions: tuple = ()
    requirement: dict = field(default_factory=dict)
    #: What it's for, as Muse Code says (its ApprovalSubject), and the tool
    #: asking, for request_words and request_heading (#701).
    subject: dict = field(default_factory=dict)
    tool: str = ""
    #: One of the chat's sub-agents asks (Muse Code's subagentOrigin).
    subagent: bool = False
    #: Always yours to answer: a write to a file Muse Code protects, or a
    #: step in computer use.
    guarded: bool = False


#: What a sub-agent on Unrestricted may be allowed without you. Any other
#: kind, one Muse Code adds later included, is yours to answer: its protocol
#: says never to approve one you don't recognize.
_ALLOWED_KINDS = frozenset({"shell", "fileAccess", "network", "unixSocket", "process", "tool"})


#: The heading of each request kind's dialog: "Muse Code wants to ...".
#: Muse Code's subject kinds (MSP ApprovalSubject); a file's is by its
#: access. Any other kind is said generally, never as something it isn't.
_REQUEST_HEADINGS = {"shell": "run a command", "fileAccess:read": "read a file",
                     "fileAccess:write": "write a file", "fileAccess": "use a file",
                     "network": "connect to the network", "unixSocket": "connect to a local socket",
                     "process": "control a process", "tool": "use a tool",
                     "computerUseTakeover": "take over computer use"}


def _request_kind(approval: "MuseApproval") -> str:
    subject = getattr(approval, "subject", None) or {}  # none on a stand-in: said generally
    kind = _text(subject.get("kind"))
    access = _text(subject.get("access"))
    if kind == "fileAccess" and access in ("read", "write"):
        return f"{kind}:{access}"
    if kind == "process" and access != "control":
        # The only access Muse Code lists for a process: any other is said
        # generally, not as control.
        return f"{kind}:{access}"
    return kind


def request_words(approval: "MuseApproval") -> str:
    """What a permission request would do, after "Muse Code": run, read,
    write, connect, control or use, and the tool asking (#701: every request
    had been "asks permission to run")."""
    subject = getattr(approval, "subject", None) or {}  # none on a stand-in: said generally
    kind = _request_kind(approval)
    tool = getattr(approval, "tool", "") or ""
    using = f", using {tool}" if tool else ""

    def field_or_summary(name):
        return shown(_text(subject.get(name)).strip()) or approval.summary
    if kind == "shell":
        return f"asks to run a command{using}: {approval.summary}"
    if kind in ("fileAccess:read", "fileAccess:write"):
        return f"asks to {kind.partition(':')[2]} {field_or_summary('path')}{using}"
    if kind == "fileAccess":
        return f"asks to use the file {field_or_summary('path')}{using}"
    if kind == "network":
        port = subject.get("port")
        on = f" on port {port}" if type(port) is int and port > 0 else ""
        return f"asks to connect to {field_or_summary('host')}{on}{using}"
    if kind == "unixSocket":
        return f"asks to connect to the local socket {field_or_summary('path')}{using}"
    if kind == "process":
        return f"asks to control {field_or_summary('target')}{using}"
    if kind == "tool":
        return f"asks to use the tool {tool or approval.summary}"
    if kind == "computerUseTakeover":
        return f"asks to take over computer use{using}"
    return f"asks permission for {approval.summary}{using}"


def request_heading(approval: "MuseApproval") -> str:
    """The answer dialog's heading for a permission request, over the box
    that holds what it's for (the command, the path, the host)."""
    kind = _request_kind(approval)
    tool = getattr(approval, "tool", "") or ""
    if kind == "tool":
        return "Muse Code wants to use a tool"
    using = f", using {tool}" if tool else ""
    if kind in _REQUEST_HEADINGS:
        return f"Muse Code wants to {_REQUEST_HEADINGS[kind]}{using}"
    return f"Muse Code asks permission{using}"


def why_still_asks(approval: "MuseApproval", profile: str) -> str:
    """Why a chat on Unrestricted, where nothing should ask, has a request
    for you all the same; "" for a question, or on any other setting (#701)."""
    if PROFILES.get(profile) != "none" or approval.kind != "approval":
        return ""
    if getattr(approval, "guarded", False):
        why = "it always asks about this one, such as a file it protects or a step in computer use."
    elif getattr(approval, "subagent", False):
        why = "a subagent asks, and this kind of request is always yours to answer."
    else:
        why = "it hasn't turned its requests off in this chat."
    return f"This chat is on Unrestricted, but Muse Code asks anyway: {why}"


def approval_decision_text(approval: MuseApproval, decision: str) -> str:
    choice = next((c for c in approval.choices if c.get("choiceId") == decision), {})
    allowed = decision == "allow" or choice.get("decision") == "approved" or decision == "allow_once"
    head = "Allowed the request" if allowed else "Denied the request"
    if approval.kind == "question":
        head = "Answered the question" if decision != "deny" else "Cancelled the question"
    # "Summary:" is what Lists Approvals shows and copies (approvals.parse);
    # a request's own line says what it was, in the announcement's words:
    # what it would do and the tool (#701).
    lines = [head, f"Summary: {approval.summary}"]
    if approval.kind != "question":
        lines.append(f"Request: Muse Code {request_words(approval)}")
    if approval.details:
        lines.append(f"Details: {approval.details}")
    return "\n".join(lines)


def _request_array(result: dict, name: str) -> list:
    value = result.get(name)
    if not isinstance(value, list) or len(value) > 200:
        raise MuseHistoryError("Muse Code returned unreadable pending requests. Try refreshing.")
    return value


def _request_identity(raw: dict, native_id: str, name: str) -> str:
    if (not isinstance(raw, dict) or raw.get("sessionId") != native_id
            or not _identity(raw.get(name))):
        raise MuseHistoryError("Muse Code returned a request for an unreadable or different chat.")
    return raw[name]


def _choices(raw: dict) -> tuple:
    choices = _request_array(raw, "availableChoices")
    seen = set()
    for choice in choices:
        if (not isinstance(choice, dict) or not _identity(choice.get("choiceId"))
                or not isinstance(choice.get("label"), str) or not choice["label"].strip()
                or not isinstance(choice.get("scope"), str) or choice["choiceId"] in seen
                or not isinstance(choice.get("decision"), str)):
            raise MuseHistoryError("Muse Code returned an unreadable permission choice.")
        seen.add(choice["choiceId"])
    if not choices:
        raise MuseHistoryError("Muse Code supplied no permission choices. Stop the turn or check Muse Code.")
    return tuple(dict(choice) for choice in choices)


def approvals_from_muse(result: dict, native_id: str) -> tuple:
    """Parse the exact 1.4.20 approval/listPending envelope, failing closed."""
    if not isinstance(result, dict):
        raise MuseHistoryError("Muse Code returned unreadable pending requests.")
    requests = []
    for raw in _request_array(result, "approvals"):
        ident = _request_identity(raw, native_id, "approvalId")
        requirement = raw.get("currentRequirementId")
        subject = raw.get("subject")
        if (not isinstance(requirement, dict) or requirement.get("approvalId") != ident
                or type(requirement.get("sourceIndex")) is not int
                or requirement["sourceIndex"] < 0 or not isinstance(subject, dict)
                or not isinstance(subject.get("kind"), str)):
            raise MuseHistoryError("Muse Code returned an unreadable permission requirement.")
        summary = next((_text(subject.get(key)).strip() for key in
                        ("command", "path", "host", "target", "toolName")
                        if _text(subject.get(key)).strip()), _text(raw.get("toolName")))
        if not summary:
            raise MuseHistoryError("Muse Code asked permission without readable details.")
        # The tool asking: the request's own, else its subject's (MSP puts
        # one on every kind but shell, and the request's on all).
        tool = _text(raw.get("toolName")).strip() or _text(subject.get("toolName")).strip()
        requests.append(MuseApproval(native_id, ident, "approval", shown(summary),
            shown(_text(raw.get("rawArgs"))), _choices(raw), requirement=dict(requirement),
            subject=dict(subject), tool=shown(tool),
            subagent=isinstance(raw.get("subagentOrigin"), dict),
            guarded=raw.get("protectedWrite") not in (None, False) or raw.get("cuaCardFacts") is not None))
    for raw in _request_array(result, "userInputs"):
        ident = _request_identity(raw, native_id, "userInputId")
        questions = _request_array(raw, "questions")
        seen = set()
        for question in questions:
            if (not isinstance(question, dict) or not _identity(question.get("id"))
                    or question["id"] in seen or not _text(question.get("question")).strip()
                    or not isinstance(question.get("selection"), dict)
                    or question["selection"].get("mode") not in ("single", "multiple")):
                raise MuseHistoryError("Muse Code returned an unreadable question.")
            seen.add(question["id"])
            options = _request_array(question, "options")
            labels = [option.get("label") if isinstance(option, dict) else None for option in options]
            if any(not isinstance(label, str) or not label for label in labels) or len(set(labels)) != len(labels):
                raise MuseHistoryError("Muse Code returned unreadable question choices.")
            selection = question["selection"]
            for name in ("minSelections", "maxSelections"):
                if name in selection and (type(selection[name]) is not int or selection[name] < 0):
                    raise MuseHistoryError("Muse Code returned unreadable question selection bounds.")
        if not questions:
            raise MuseHistoryError("Muse Code supplied an empty question.")
        # Shown escaped; the questions themselves are kept as they came, as
        # an answer's labels are checked against them (#701).
        requests.append(MuseApproval(native_id, ident, "question",
            shown("\n".join(q["question"] for q in questions)), questions=tuple(questions)))
    return tuple(requests)



def _command_id() -> str:
    # UUIDv7 is the native command identity, not a JSON-RPC request id.
    if hasattr(uuid, "uuid7"):
        return str(uuid.uuid7())
    # Source/build environments before Python 3.14 still need a valid v7.
    import secrets
    bits = ((time.time_ns() // 1_000_000) << 80) | (7 << 76)
    bits |= secrets.randbits(12) << 64 | (2 << 62) | secrets.randbits(62)
    return str(uuid.UUID(int=bits))


def _valid_command(value: str) -> bool:
    try:
        parsed = uuid.UUID(value)
        return parsed.version == 7 and str(parsed) == value
    except (ValueError, TypeError, AttributeError):
        return False


def _failure_kind(result: dict) -> str:
    """Why the last turn failed, as Muse's error kind ("modelError") only:
    its message is the host's own text (with a request id), never shown."""
    last = result.get("lastTurn") if isinstance(result, dict) else None
    error = last.get("error") if isinstance(last, dict) and last.get("terminal") == "failed" else None
    kind = error.get("kind") if isinstance(error, dict) else None
    return kind if isinstance(kind, str) and re.fullmatch(r"[A-Za-z]{1,40}", kind) else ""


class MuseSent(str):
    """A send's command id; ``unsaved`` when Muse Code took it but The Chat
    Place couldn't save that, so the window can say so (#701)."""

    def __new__(cls, key, *, unsaved=False):
        value = super().__new__(cls, key)
        value.unsaved = unsaved
        return value


def _copy_refused(error, running: str = "", whole: bool = False) -> str:
    """Why Muse Code wouldn't copy a chat (Retry, Branch, Continue Here), or
    "" for an error it isn't. -32023 (forkBoundaryInvalid) is a turn still
    running, or, on 1.5.0 and 1.5.1 after a compaction, Muse Code unable to
    read its own record at the cut (MalformedJsonl; meta-models/muse-code-sdk#170):
    which, it doesn't say.
    ``running``: what to do if a turn may be running, "" when the chat was
    read just before with none running, so only the record can be why.
    ``whole``: a copy of the whole chat (Continue Here), with no point
    chosen. -32603 is its internal error: 1.4.25 and 1.5.0 gave it for an
    old chat with a line longer than they read (#701)."""
    if error.code == -32023:
        where = "" if whole else " from there"
        record = ("its own record of the chat" if whole
                  else "its own record of the chat at that point")
        if not running:
            return (f"Muse Code couldn't copy this chat{where}: it couldn't read {record}, "
                    "which can happen after the chat was compacted.")
        return (f"Muse Code couldn't copy this chat{where}. {running} If not, Muse Code "
                f"couldn't read {record}, which can happen after the chat was compacted.")
    if error.code == -32603:
        return ("Muse Code couldn't open this chat to copy it: it reported an internal error, "
                "which a very long chat can cause. Its messages can still be read here.")
    return ""


def _not_sent(error, images=False, steer=False) -> str:
    """What a send or steer that never left the app says: too large, with
    what to shorten, an update Muse Code made itself, or Muse Code not
    reachable (#701). The connection's own words are for reads ("Check its
    installation"), not for a message."""
    if isinstance(error, (MuseUnsupportedBuild, MuseRequestMisrouted, MuseBlockedBuild)):
        return str(error)  # trying again can't help: its own words
    if isinstance(error, MuseRequestTooLarge):
        if steer:  # text only: nothing can be attached to a steer
            return "This message is too large for Muse Code to take. Shorten it."
        if images:
            return "This message is too large for Muse Code to take. Attach fewer or smaller images."
        return "This message is too large for Muse Code to take. Shorten it, or attach the text as a file."
    return "Muse Code wasn't reachable just now, so nothing was sent. Try again."


#: Muse Code's permission profiles and who reviews restricted actions in
#: each, as installed 1.4.20 reports them (permissionProfile/list and the
#: session's permissionState). A chat starts on Ask me.
PROFILES = {":read-only": "human", ":ask-me": "human", ":auto-review": "autoReview",
            ":unrestricted": "none"}
PROFILE_LABELS = {":read-only": "Read only", ":ask-me": "Ask me", ":auto-review": "Auto-review",
                  ":unrestricted": "Unrestricted"}


def _asks(profile: str) -> str:
    """The approval mode that goes with ``profile``. Muse Code keeps the two
    apart, and the mode decides: on Unrestricted with promptUnmatched, it
    still asks about each command. allowAll is only for the profile nobody
    reviews, which you're asked about before it's used."""
    return "allowAll" if PROFILES[profile] == "none" else "promptUnmatched"


#: Muse's closed effort tiers, in plain words.
EFFORT_LABELS = {"none": "none", "minimal": "minimal", "low": "low", "medium": "medium",
                 "high": "high", "xhigh": "extra high", "max": "maximum", "ultra": "ultra"}


def _tiers(entry) -> tuple:
    """The efforts a catalog model offers, in Muse's order."""
    variants = entry.get("variants") if isinstance(entry, dict) else None
    return tuple(t for t in variants if t in EFFORT_LABELS) if isinstance(variants, list) else ()


#: How long a status read made outside a chat's lock may take: as long as
#: a full read, for a long chat that isn't open (#701).
STATUS_OUTSIDE_SECONDS = 60.

#: A chat's turn states, as poll reports them: the one list the Status
#: column, the monitor and the window read (#701). Busy: a turn being sent,
#: running, waiting for you or being stopped. Ended: nothing running (with no
#: background work). "unknown" is neither: the monitor keeps asking.
BUSY_STATES = ("running", "waiting", "submitting", "cancelling")
ENDED_STATES = ("idle", "completed", "failed")
#: A send the last run left in one of these was never settled: its outcome
#: is unknown until the chat is opened again.
UNSETTLED_COMMANDS = ("submitting", "running", "cancelling", "unknown")


class MuseBillingRefused(MuseHistoryError):
    """Muse Code would bill an API key, or couldn't say what it would bill:
    nothing was started (#701). Worded to be shown, as every Muse error is."""


#: account/read states that bill a key rather than your sign-in. Muse Code
#: puts a stored key ahead of the browser sign-in. The app takes
#: META_API_KEY out of the environment it starts Muse Code with, so "envKey"
#: means one Muse Code found some other way: refused all the same.
_KEY_ACCOUNTS = {"apiKey": "a stored API key", "envKey": "an API key from its environment"}
#: The one state a chat sends on: your browser sign-in. Signed out, Muse
#: Code may be set up for a service that needs no sign-in, whose bill The
#: Chat Place can't see, so that's refused too.
_SIGN_IN_ACCOUNT = "accountLogin"


class MuseSaveError(MuseHistoryError):
    """The app couldn't save a turn's state. Said as itself, not as Muse
    being unavailable: Muse may be fine (a refused save once hid that)."""


def _opens_chat(method):
    """An action on a chat that needs it open: it opens the chat first,
    outside the lock every chat shares, under that chat's own lock. Muse
    Code took 18 to 30 seconds to open a 17-turn chat (installed 1.4.25):
    another chat's Stop, poll or answer goes on meanwhile (#701)."""
    @functools.wraps(method)
    def run(self, record, *args, **kwargs):
        self.prepare(record)
        return method(self, record, *args, **kwargs)
    return run


def _starts_turn(method):
    """An action that starts a turn (send, steer, /compact): it holds the
    chat's own lock throughout, so a Stop on the chat waits for it and stops
    the turn it started. Actions that copy the chat or list things don't, so
    Stop never waits on them (#701)."""
    @functools.wraps(method)
    def run(self, record, *args, **kwargs):
        self._check(record)
        with self._chat(record.cli_session_id, "turn"):
            self.prepare(record, sending=True)
            # Each one runs the model: billed to your sign-in, or not done.
            self.check_billing()
            return method(self, record, *args, **kwargs)
    return run


#: Said when a switch to Unrestricted failed and couldn't be undone either.
_MAY_NOT_ASK = "If it's working, it may not ask you first: Stop ends that. "


class _WontStopAsking(MuseHistoryError):
    """Muse Code answered, and kept another approval mode than the one set."""


class MuseOwnedChats:
    """Owned lifecycle using verified wire shapes and confirmed native state.

    A command is durably recorded before it can leave the process. Unknown
    outcomes remain unknown until native state proves what happened; neither
    a quiet transcript nor a failed Stop is evidence of completion.
    """
    PROFILE = ":ask-me"

    def __init__(self, execution):
        self.execution = execution
        #: What every chat shares (the events waiting to be matched to their
        #: chats). Never held while Muse Code is asked anything: a stuck
        #: request held up every other chat, and the session list (#701).
        self._lock = threading.RLock()
        #: Each chat's own locks, while anything holds them (_chat): one
        #: opening, one turn being started or stopped, and one change to what
        #: is known of it (_alone), at a time. Taken in that order: "turn",
        #: "open", then "state".
        self._chat_locks = {}
        self._chat_guard = threading.Lock()
        self._in_flight = {}
        #: Which host (execution.generation) each send of unknown outcome
        #: went to: while it runs, the send may still be taken, so no trace
        #: of it proves nothing yet (#701).
        self._uncertain_on = {}
        #: The (host, last turn) a full read last found no trace under: read
        #: again only once either changes, as it holds the chat's lock.
        self._settle_read = {}
        #: How each chat's last unknown send was just settled, for its next
        #: update to say rather than that the turn finished: "notSent" (never
        #: taken) or "ended" (it ran, but how it ended isn't known). A turn
        #: started since is what the next update is about, so it clears this.
        self._settled = {}
        #: Chats whose unknown send needs a full read to settle: made by
        #: _settle_outside, holding none of the chat's locks (#701).
        self._wants_history = set()
        self._persistence = None
        self._pending_events = []
        # Chats whose last poll found a workflow still running: their turn
        # has ended, so Muse calls them idle (1.4.24), but they're working.
        self._background = set()
        #: Chats on Unrestricted that Muse Code wouldn't stop asking in.
        self._still_asks = set()
        # Each chat's Status column, as its last check (or send) found it:
        # the list reads this, never Muse Code, so a refresh doesn't wait on
        # each chat in turn (#701). A lock of its own, held only to look or
        # note, so the list, every provider's, never waits for Muse Code.
        self._statuses = {}
        self._status_lock = threading.Lock()

    def last_status(self, record: OwnSession) -> str:
        """The chat's Status as last found, without asking Muse Code. Not
        checked since the app started, it's idle (its turns run only in the
        app's own host, which started with no turn running), unless the last
        run left a send unsettled: then its outcome is unknown, as Send says."""
        with self._status_lock:
            status = self._statuses.get(record.cli_session_id)
        if status is not None:
            return status
        saved = self._saved(record)
        return (STATUS_UNAVAILABLE if saved and saved.get("state") in UNSETTLED_COMMANDS
                else IDLE)

    def _note_status(self, native_id: str, update: dict) -> None:
        """Note a chat's Status from a check, a send, Stop or an answer.
        Muse Code chats can't be deleted here, so nothing is left behind for
        a chat that's gone."""
        state = update.get("state")
        if state == "unknown":
            status = STATUS_UNAVAILABLE
        elif state == "waiting":
            status = NEEDS_YOU
        elif state in BUSY_STATES or update.get("background"):
            status = WORKING
        else:
            status = IDLE
        with self._status_lock:
            self._statuses[native_id] = status

    def set_persistence(self, callback) -> None:
        if not callable(callback):
            raise TypeError("Muse owned persistence must be callable")
        self._persistence = callback

    def _check(self, record: OwnSession) -> None:
        if (not isinstance(record, OwnSession) or record.provider != "muse"
                or not _identity(record.cli_session_id)):
            raise MuseHistoryError("Not a Muse Code chat started here.")

    def available(self) -> bool:
        # A managed host can recover after its child exits. Its own _closed
        # flag, unlike .closed, distinguishes app shutdown from child failure.
        return self.execution is not None and not getattr(self.execution, "_closed", self.execution.closed)

    def _require_available(self) -> None:
        if not self.available():
            raise MuseHistoryError("Muse Code execution is unavailable. Check its installation and refresh.")

    def _wanted(self, record) -> str:
        """The profile this chat should be on: the one chosen with Change
        Permission Mode, else Ask me, which every chat starts on."""
        chosen = record.provider_options.get("muse_profile") if record is not None else None
        return chosen if chosen in PROFILES else self.PROFILE

    def _listed_profiles(self) -> list:
        result = self.execution.request("permissionProfile/list", {})
        return [p for p in _request_array(result, "profiles")
                if isinstance(p, dict) and p.get("profileId") in PROFILES and p.get("available") is True
                and p.get("reviewerAuthority") == PROFILES[p["profileId"]]]

    def _profile(self, wanted=None) -> str:
        wanted = wanted or self.PROFILE
        if not any(p["profileId"] == wanted for p in self._listed_profiles()):
            raise MuseHistoryError(f"Muse Code's {PROFILE_LABELS[wanted]} permission profile is "
                                   "unavailable. Sending is disabled.")
        return wanted

    def _session(self, result: dict, native_id: str) -> dict:
        session = result.get("session") if isinstance(result, dict) else None
        if not isinstance(session, dict) or session.get("sessionId") != native_id:
            raise MuseHistoryError("Muse Code didn't return the requested owned chat.")
        return session

    def _policy(self, session: dict, wanted=None) -> None:
        """Muse's effective policy must be the chat's chosen profile, with
        that profile's reviewer: a human for Ask me and Read only. Its
        approval mode may be stricter than the profile's, never looser."""
        wanted = wanted or self.PROFILE
        mode, policy = session.get("approvalMode"), session.get("permissionState")
        if (not isinstance(mode, dict) or mode.get("mode") not in ("promptUnmatched", _asks(wanted))
                or not isinstance(policy, dict) or policy.get("profileId") != wanted
                or policy.get("reviewerAuthority") != PROFILES[wanted]
                or policy.get("reviewerAttached") is not True):
            raise MuseHistoryError(f"Muse Code couldn't confirm this chat's permission profile, "
                                   f"{PROFILE_LABELS[wanted]}. Sending is disabled.")

    def _set_asks(self, native_id: str, mode: str) -> dict:
        """Set a chat's approval mode, confirmed by Muse Code's reply."""
        params = {"sessionId": native_id, "commandId": _command_id(), "mode": mode}
        result = self.execution.request("session/setApprovalMode", params)
        effective = result.get("effectiveMode") if isinstance(result, dict) else None
        if (not isinstance(result, dict) or result.get("status") != "accepted"
                or not isinstance(effective, dict) or effective.get("mode") != mode):
            raise _WontStopAsking("Muse Code didn't confirm the permission change. Check the "
                                  "chat's permissions before sending.")
        return effective

    def _match_asks(self, record: OwnSession, result: dict) -> None:
        """An open chat's approval mode made its profile's: a chat put on
        Unrestricted before this was set asked about everything (#701), and
        one that has left it must ask again. Only between those two modes.
        Muse Code may refuse to stop asking; the chat then works as it did,
        and isn't asked for again until the app restarts. No answer isn't a
        refusal: that's tried again the next time the chat is used."""
        session, wanted = result["session"], self._wanted(record)
        mode, policy = session.get("approvalMode"), session.get("permissionState")
        now, asks = mode.get("mode") if isinstance(mode, dict) else None, _asks(wanted)
        if (now == asks or now not in ("promptUnmatched", "allowAll")
                or not isinstance(policy, dict)):
            return
        if asks == "allowAll" and (policy.get("profileId") != wanted
                                   or record.cli_session_id in self._still_asks):
            return
        try:
            session["approvalMode"] = self._set_asks(record.cli_session_id, asks)
        except MuseHistoryError as error:
            if asks == "allowAll" and isinstance(error, (MuseRequestError, _WontStopAsking)):
                self._still_asks.add(record.cli_session_id)
            # Otherwise _policy refuses to send in it.

    def new_chat_choices(self) -> dict:
        """New Session's choices, read before any chat exists: ``models``,
        ((model id, label, its effort tiers, its default tier), ...), and
        ``profiles``, ((profile, label), ...) Muse offers now. Installed
        1.4.24 answers model/list without a sessionId with the same catalog."""
        self._require_available()
        result = self.execution.request("model/list", {})
        models = _request_array(result, "models")
        if len(models) > 64:
            raise MuseHistoryError("Muse Code listed more models than this app can show.")
        listed = []
        for entry in models:
            if (not isinstance(entry, dict) or not _identity(entry.get("modelId"))
                    or not isinstance(entry.get("displayLabel"), str)):
                raise MuseHistoryError("Muse Code listed a model this app can't read.")
            default = entry.get("defaultReasoningEffort")
            listed.append((entry["modelId"], entry["displayLabel"].strip() or entry["modelId"],
                           _tiers(entry), default if default in EFFORT_LABELS else ""))
        profiles = tuple((p["profileId"], PROFILE_LABELS[p["profileId"]])
                         for p in self._listed_profiles())
        return {"models": tuple(listed), "profiles": profiles}

    def create(self, cwd: str, title: str, profile: str = "") -> OwnSession:
        """A new chat on ``profile`` (Ask me if none), started on it rather
        than changed after, so it never runs a moment on another."""
        self._require_available()
        if not isinstance(cwd, str) or not cwd.strip():
            raise MuseHistoryError("A Muse Code chat needs a working folder.")
        if not isinstance(title, str) or not title.strip():
            raise MuseHistoryError("A Muse Code chat needs a title.")
        if profile and profile not in PROFILES:
            raise MuseHistoryError("Muse Code doesn't have that permission profile.")
        profile = self._profile(profile or None)
        params = {"commandId": _command_id(), "workspaceRoot": cwd,
                  "approvalMode": _asks(profile), "permissionProfile": profile}
        refused = False
        try:
            result = self.execution.request("session/start", params)
        except MuseRequestError:
            # Refused, so there's no chat. An account that isn't let stop
            # asking still gets its chat, which asks.
            if params["approvalMode"] != "allowAll":
                raise
            refused = True
            result = self.execution.request("session/start", {
                **params, "commandId": _command_id(), "approvalMode": "promptUnmatched"})
        session = result.get("session") if isinstance(result, dict) else None
        native_id = session.get("sessionId") if isinstance(session, dict) else None
        if not _identity(native_id) or not _identity(result.get("viewCursor")):
            raise MuseHistoryError("Muse Code didn't start a readable chat. Try again.")
        if refused:
            self._still_asks.add(native_id)
        now_ms = int(time.time() * 1000)
        record = OwnSession(native_id, title, cwd, provider="muse",
            created_ms=now_ms, last_activity_ms=now_ms, started=True)
        if profile != self.PROFILE:
            # Kept with the chat, as Change Permission Mode keeps it, so
            # every send and reopen checks and asks for this profile.
            record.provider_options["muse_profile"] = profile
        # Preserve the created identity even if the host cannot establish
        # policy: prepare/send will explain the refusal without losing it.
        return record

    def _read(self, record: OwnSession, *, outside: bool = False) -> dict:
        """The chat's state. ``outside`` the chat's lock it may take as long
        as a full read (a long chat that isn't open); under it, the usual
        limit, as its other actions wait meanwhile (#701)."""
        params = {"sessionId": record.cli_session_id, "excludeItems": True}
        if outside:
            result = self.execution.request("session/read", params, limit=STATUS_OUTSIDE_SECONDS)
        else:
            result = self.execution.request("session/read", params)
        self._session(result, record.cli_session_id)
        return result

    @contextlib.contextmanager
    def _chat(self, native_id, kind):
        """One of this chat's own locks (re-entrant): "open" while it's
        opened, "turn" while a turn is started or stopped, "state" while
        its state is changed (_alone). Forgotten once nothing holds or
        waits for it."""
        key = (kind, native_id)
        with self._chat_guard:
            entry = self._chat_locks.setdefault(key, [threading.RLock(), 0])
            entry[1] += 1
        try:
            with entry[0]:
                yield
        finally:
            with self._chat_guard:
                entry[1] -= 1
                if not entry[1] and self._chat_locks.get(key) is entry:
                    del self._chat_locks[key]

    def _alone(self, record: OwnSession):
        """This chat's "state" lock: what's known of its turn is read,
        acted on and noted as one step, requests included. Another chat's
        actions, and the session list, go on meanwhile (#701)."""
        return self._chat(record.cli_session_id, "state")

    def prepare(self, record: OwnSession, *, sending: bool = False, stopping: bool = False,
                changing: bool = False, read=None) -> dict:
        """Open the chat if no host has it open, then check its policy and
        state, and hand back what it read (``read``: one just made, so it
        isn't read twice). Never called with the chat's "state" lock held:
        opening a long chat takes a while, and Stop goes on meanwhile (#701).

        The profile is looked up to open the chat, and before a turn starts
        on it (``sending``); listing tasks or skills on an open chat doesn't
        depend on the profile list. ``stopping`` opens it on its own profile
        and checks nothing: Stop only cancels, so it works whatever the
        chat's permissions are. ``changing`` them doesn't check them either:
        that's how a chat that isn't on its own is put right."""
        self._check(record)
        with self._chat(record.cli_session_id, "open"):
            self._require_available()
            result = read if read is not None else self._read(record, outside=True)
            if result["session"].get("status") == "notLoaded":
                params = {"commandId": _command_id(), "sessionId": record.cli_session_id,
                          "excludeItems": True, "autoRecover": False}
                if not stopping:
                    params["permissionProfile"] = self._profile(self._wanted(record))
                self.execution.request("session/resume", params)
                # Its state as a read gives it, with how the last turn ended,
                # which settles a turn left unsettled.
                result = self._read(record, outside=True)
            elif sending:
                self._profile(self._wanted(record))  # still offered, as it runs on it
            with self._alone(record):
                if not stopping:
                    self._session(result, record.cli_session_id)
                    self._match_asks(record, result)
                    if not changing:
                        self._policy(result["session"], self._wanted(record))
                self._reconcile(record, result)
                before = self._in_flight.get(record.cli_session_id)
            self._settle_outside(record, result, before)
            return result

    @staticmethod
    def _set_option(record: OwnSession, name: str, value) -> None:
        """Keep ``value`` (None: forget it) with the chat, in a new
        dictionary: a save on another thread may be walking the old one,
        which can't be added to meanwhile (#701)."""
        options = {key: kept for key, kept in record.provider_options.items() if key != name}
        if value is not None:
            options[name] = value
        record.provider_options = options

    def _remember(self, record: OwnSession, command: dict, *, required: bool = False) -> None:
        previous = record.provider_options.get("muse_command")
        self._set_option(record, "muse_command", dict(command))
        if self._persistence is None:
            if required:
                self._set_option(record, "muse_command", previous)
                raise MuseSaveError("Muse Code couldn't save this turn before sending. Try again.")
            return
        try:
            self._persistence(record)
        except Exception:
            self._set_option(record, "muse_command", previous)
            raise MuseSaveError("The Chat Place couldn't save this Muse Code turn's state. Check the chat before sending again.") from None

    def _saved(self, record: OwnSession) -> dict:
        value = record.provider_options.get("muse_command")
        return dict(value) if isinstance(value, dict) else {}

    def _settle_outside(self, record: OwnSession, result: dict, before):
        """Make the full read an unknown send needs to settle (_reconcile
        asked for it), holding none of the chat's locks: a long chat takes a
        while to read whole, and Stop and sending mustn't wait (#701). Then
        settle it, unless a send or Stop meanwhile changed what's known (the
        next check reads again). Hands back the chat's state, or None if
        nothing was settled here."""
        native_id = record.cli_session_id
        if native_id not in self._wants_history:
            return None
        self._wants_history.discard(native_id)
        try:
            history = self.execution.request("session/read", {"sessionId": native_id,
                                                              "excludeItems": False})
            self._session(history, native_id)
        except MuseHistoryError:
            return None  # still unknown; asked again next time
        with self._alone(record):
            # By what it says, not by which copy: every check of an unknown
            # send writes a fresh one, though nothing changed.
            if self._in_flight.get(native_id) != before:
                return None
            return self._reconcile(record, result, history=history)

    def _reconcile(self, record: OwnSession, result: dict, history=None) -> str:
        session = self._session(result, record.cli_session_id)
        native_id = record.cli_session_id
        command = self._in_flight.get(native_id) or self._saved(record)
        active = session.get("activeTurnId")
        status = session.get("status")
        if status in ("running", "needsInput") and _identity(active):
            state = "waiting" if status == "needsInput" else "running"
            # Still stopping only while the stopped turn (or a steer's turn,
            # its own after it) runs: a turn started since is said as it is,
            # not as "Stopping" (#701).
            if (command.get("state") == "cancelling"
                    and active in (command.get("turn_id"), *command.get("steers", ()))):
                state = "cancelling"
            if command:
                command = {**command, "turn_id": active, "state": state}
                self._in_flight[native_id] = command
            else:
                self._in_flight[native_id] = {"state": state, "turn_id": active}
            return state
        if status != "idle" or active is not None or result.get("queuedInputs"):
            return "unknown"
        if command and command.get("state") not in ("completed", "rejected"):
            last = result.get("lastTurn")
            expected = command.get("turn_id") or command.get("command_id")
            # A steer becomes its own turn after the steered one (installed
            # 1.4.20), so the chat's turn may end with one of them.
            ends = {expected, *command.get("steers", ())}
            if (not isinstance(last, dict) or last.get("turnId") not in ends
                    or last.get("terminal") not in ("completed", "cancelled", "failed")):
                settled = self._settle_from_history(record, command, ends, last, history)
                if settled is None:
                    self._in_flight[native_id] = {**command, "state": "unknown"}
                    return "unknown"
                command, kind = settled
                # Tied to what it's about, so anything since is noticed
                # when it's said (_still_settled).
                self._settled[native_id] = {
                    "kind": kind, "command_id": command.get("command_id"),
                    "last_turn": last.get("turnId") if isinstance(last, dict) else None}
            else:
                # Keep how it ended: a stopped turn is "cancelled", not finished.
                command = {**command, "state": "completed", "turn_id": expected,
                           "terminal": last["terminal"]}
                self._settled.pop(native_id, None)  # this turn's ending is known
            command.pop("steers", None)
            self._uncertain_on.pop(native_id, None)
            self._settle_read.pop(native_id, None)
            self._remember(record, command)
        self._in_flight.pop(native_id, None)
        return "idle"

    def _still_settled(self, record: OwnSession, result: dict, settled: dict) -> bool:
        """Whether how a message was settled is still what the chat's ending
        says (#701): Muse Code's last turn is the one it was then (no turn has
        run since, from the app or in Muse Code), and the saved message is the
        one settled, or a newer one refused before it left (rejected), which
        sent nothing."""
        last = result.get("lastTurn")
        if (last.get("turnId") if isinstance(last, dict) else None) != settled["last_turn"]:
            return False
        saved = self._saved(record)
        if saved.get("command_id") == settled["command_id"]:
            return True
        if saved.get("state") != "rejected":
            return False
        # A newer message, refused: the ending is still said, but the reply
        # there answers the earlier one, so none is read for it.
        if settled["kind"] == "endedRan":
            settled["kind"] = "ended"
        return True

    def _settle_from_history(self, record: OwnSession, command: dict, ends: set, last=None,
                             history=None):
        """A turn the chat's lastTurn doesn't name, with the chat idle and
        nothing queued: another turn ran since, or the app or Muse Code ended
        before the message was taken. A full read says which (#701): a
        turn's ID is its command's (natively), so items of it mean it ran,
        and idle, ended. No trace means it wasn't taken, but only once the
        host it went to has gone: until then it may still be. None: still
        unknown, which a failed read is too. With no ``history`` (the full
        read), it asks _settle_outside for one, made holding no lock. A read
        that found no trace isn't repeated until Muse Code's last turn or
        host changes: in a long chat it takes a while.

        Settled, it hands back the command and how it was settled, for the
        next update to say: "notSent"; "ended", ran but how isn't known; or
        "endedRan", ended so and the chat's latest turn, whose reply (what
        follows your last message) is its own to hand on."""
        native_id = record.cli_session_id
        generation = getattr(self.execution, "generation", None)
        same_host = native_id in self._uncertain_on and self._uncertain_on[native_id] == generation
        seen = (generation, last.get("turnId") if isinstance(last, dict) else None)
        if same_host and self._settle_read.get(native_id) == seen:
            return None
        if history is None:
            self._wants_history.add(native_id)
            return None
        items = [item for item in _history_items(history) if isinstance(item, dict)]
        ran = any(item.get("turnId") in ends for item in items)
        expected = command.get("turn_id") or command.get("command_id")
        if ran:
            # How it ended isn't known. Its reply can be handed on only if
            # the reply read is surely its own.
            latest = _reply_is_from(items, ends)
            return ({**command, "state": "completed", "turn_id": expected},
                    "endedRan" if latest else "ended")
        if same_host:
            self._settle_read[native_id] = seen
            return None
        # A compaction keeps earlier messages with no turn IDs, so the turn
        # may be in there; one Muse Code confirmed started surely ran.
        compacted = any(item.get("kind") == "earlierHistory" for item in items)
        if command.get("turn_id") or compacted:
            return {**command, "state": "completed", "turn_id": expected}, "ended"
        return {**command, "state": "rejected"}, "notSent"

    def check_billing(self) -> None:
        """Refuse before anything that runs the model unless Muse Code would
        bill your sign-in (#701). Muse Code bills a stored API
        key ahead of it, so the sign-in alone doesn't say. Asked each time, on
        the connection the request goes on: a key added since is caught, and
        it costs one short read. Anything but your sign-in, or no answer, is
        refused too: a bill can't be taken back. A slow answer holds up only
        this chat, as for Muse Code's other requests."""
        try:
            account = self.execution.request("account/read", {})
        except MuseRequestError:
            account = None  # a refusal: the connection itself is still fine
        state = account.get("state") if isinstance(account, dict) else None
        if state in _KEY_ACCOUNTS:
            raise MuseBillingRefused(
                f"Muse Code is set to use {_KEY_ACCOUNTS[state]}, which it would bill instead "
                "of your Muse Code sign-in. Nothing was sent. The Chat Place sends only on "
                "your sign-in: remove the key in Muse Code, then try again.")
        if state == "loggedOut" and isinstance(account, dict):
            if account.get("credentialRequired") is False:
                raise MuseBillingRefused(
                    "Muse Code is set up for a service that doesn't use your Muse Code sign-in, "
                    "and The Chat Place can't tell what that service charges. Nothing was sent. "
                    "Muse Code chats here send only on your Muse Code sign-in.")
            raise MuseBillingRefused(
                "Muse Code isn't signed in. Nothing was sent. Choose Tools, Sign In, Muse Code "
                "to sign in, then try again.")
        if state != _SIGN_IN_ACCOUNT:
            raise MuseBillingRefused(
                "Muse Code couldn't confirm which account it would bill. Nothing was sent. "
                "Choose Tools, Sign In, Muse Code to check its sign-in, then try again.")

    @_starts_turn
    def send(self, record: OwnSession, text: str, *, idempotency_key=None) -> str:
        with self._alone(record):
            self._check(record)
            self._require_available()
            if not isinstance(text, str) or not text.strip():
                raise MuseHistoryError("There is no message to send.")
            key = idempotency_key or _command_id()
            if not _valid_command(key):
                raise MuseHistoryError("The turn's idempotency key must be a UUIDv7 command identity.")
            result = self._read(record)
            # Checked again here, on what the turn starts from (#701).
            self._policy(self._session(result, record.cli_session_id), self._wanted(record))
            state = self._reconcile(record, result)
            if state in ("running", "waiting"):
                raise MuseTurnRunning()
            if state == "cancelling":
                raise MuseHistoryError("Muse Code is still stopping this chat's turn, so nothing "
                                       "was sent. Send it again in a moment.")
            if state != "idle":
                raise MuseHistoryError("How this chat's last turn ended isn't known yet, so "
                                       "nothing was sent. Check the chat, then send it again.")
            saved = self._saved(record)
            if saved.get("command_id") == key:
                raise MuseHistoryError("That command was already submitted. Refresh the chat instead of sending it again.")
            parts = self._input(record, str(text))
            # A MuseInput's images, fitted to Muse Code's limit (muse_input's
            # build_input); one still too large is refused by the connection
            # before it's written (MuseRequestTooLarge, below).
            parts += list(getattr(text, "images", ()))
            command = {"command_id": key, "turn_id": "", "state": "submitting"}
            self._remember(record, command, required=True)
            self._in_flight[record.cli_session_id] = command
            self._note_status(record.cli_session_id, command)  # Working as it goes
            try:
                result = self.execution.request("turn/start", {
                    "sessionId": record.cli_session_id, "commandId": key, "input": parts})
            except (MuseRequestNotSent, MuseUnsupportedBuild) as error:
                # Never left the app, too large included, or Muse Code updated
                # itself first: a refusal, not an unknown (#701).
                self._rejected(record, command)
                raise MuseHistoryError(_not_sent(error, images=len(parts) > 1)) from None
            except MuseRequestError as error:
                self._rejected(record, command)
                if error.code == -32032 and parts[0]["type"] == "skill":
                    raise MuseHistoryError("Muse Code doesn't have that skill now. Choose it again "
                                           "with Insert Command or Skill.") from None
                raise
            except Exception as error:
                # Written, then lost: it may have gone (#701). The cause is
                # kept so the error log can name its kind (never its words).
                command = {**command, "state": "unknown"}
                self._uncertain_on[record.cli_session_id] = getattr(self.execution, "generation", None)
                self._in_flight[record.cli_session_id] = command
                self._keep(record, command)
                self._note_status(record.cli_session_id, command)
                raise MuseSendUncertain() from error
            if (not isinstance(result, dict) or result.get("commandId") != key
                    or result.get("status") != "accepted" or not _identity(result.get("turnId"))
                    or result.get("disposition") != "started" or result.get("startedNewTurn") is not True):
                command = {**command, "state": "unknown"}
                self._uncertain_on[record.cli_session_id] = getattr(self.execution, "generation", None)
                self._in_flight[record.cli_session_id] = command
                self._keep(record, command)
                self._note_status(record.cli_session_id, command)
                raise MuseSendUncertain()  # it went: what came of it isn't known
            command = {**command, "state": "running", "turn_id": result["turnId"]}
            self._in_flight[record.cli_session_id] = command
            self._note_status(record.cli_session_id, {"state": "running"})  # the list says so at once
            # Muse Code confirmed it: a send, even if it can't be saved now.
            # Kept here, it's saved with the turn's next change; said as
            # uncertain, its text came back to be sent twice. Not saved,
            # the window says so, as the app closing first loses it (#701).
            return MuseSent(key, unsaved=not self._keep(record, command))

    def _keep(self, record, command):
        """Save ``command``; a save failing keeps it here all the same, so
        neither what went nor why it didn't is lost to a save error (#701)."""
        try:
            self._remember(record, command)
        except MuseSaveError:
            self._set_option(record, "muse_command", dict(command))
            return False
        return True

    def _rejected(self, record, command):
        """A send Muse Code never took: forgotten, so nothing is left
        unknown (#701). Its reason is said even if this can't be saved."""
        self._in_flight.pop(record.cli_session_id, None)
        self._keep(record, {**command, "state": "rejected"})
        self._note_status(record.cli_session_id, {"state": "idle"})

    @_starts_turn
    def steer(self, record: OwnSession, text: str) -> str:
        """Send ``text`` into the running turn. Muse refuses it if that turn
        has ended (expectedTurnId), so it can never land in the next one. The
        steer's id is saved first: its turn may be where the chat's turn ends."""
        with self._alone(record):
            self._check(record)
            self._require_available()
            if not isinstance(text, str) or not text.strip():
                raise MuseHistoryError("There is no message to send.")
            result = self._read(record)
            # Checked again here, on what the steer goes into (#701).
            self._policy(self._session(result, record.cli_session_id), self._wanted(record))
            state = self._reconcile(record, result)
            turn = result["session"].get("activeTurnId")
            if state != "running" or not _identity(turn):
                raise MuseHistoryError("Muse Code has no turn running to send this into. "
                                       "Send it as a new message.")
            command = self._in_flight.get(record.cli_session_id) or self._saved(record)
            steers = list(command.get("steers", ()))
            if len(steers) >= 16:
                raise MuseHistoryError("This turn has taken as many messages as it can. "
                                       "Send this once it ends.")
            ident = _command_id()
            self._remember(record, {**command, "steers": [*steers, ident]}, required=True)
            try:
                result = self.execution.request("turn/steer", {
                    "sessionId": record.cli_session_id, "commandId": ident,
                    "expectedTurnId": turn, "input": [{"type": "text", "text": text}]})
            except (MuseRequestNotSent, MuseUnsupportedBuild) as error:
                # Refused before it was written: nothing went (#701). Kept
                # even if it can't be saved, so the reason is still said.
                self._keep(record, {**command, "steers": steers})
                raise MuseHistoryError(_not_sent(error, steer=True)) from None
            except MuseRequestError as error:
                # Refused, so nothing went: forget the steer.
                self._keep(record, {**command, "steers": steers})
                if error.code == -32030:
                    raise MuseHistoryError("That turn has already ended, so Muse Code didn't take "
                                           "the message. Send it as a new message.") from None
                raise
            except Exception:
                raise MuseSendUncertain() from None  # it may have gone
            if (not isinstance(result, dict) or result.get("commandId") != ident
                    or result.get("status") != "accepted" or result.get("turnId") != turn):
                raise MuseSendUncertain()
            self._in_flight[record.cli_session_id] = {**self._saved(record)}
            return ident

    def _catalog(self, record: OwnSession) -> list:
        result = self.execution.request("model/list", {"sessionId": record.cli_session_id})
        models = _request_array(result, "models")
        if len(models) > 64:
            raise MuseHistoryError("Muse Code listed more models than this app can show.")
        for entry in models:
            if (not isinstance(entry, dict) or not _identity(entry.get("modelId"))
                    or not isinstance(entry.get("displayLabel"), str)
                    or not isinstance(entry.get("providerId"), str)
                    or type(entry.get("isActive")) is not bool
                    or not (entry.get("profileId") is None or isinstance(entry.get("profileId"), str))):
                raise MuseHistoryError("Muse Code listed a model this app can't read.")
        return models

    def models(self, record: OwnSession) -> tuple:
        """(model id, label, this chat's) for each model Muse offers."""
        self._check(record)
        self._require_available()
        return tuple((m["modelId"], m["displayLabel"].strip() or m["modelId"], m["isActive"])
                     for m in self._catalog(record))

    def _active_model(self, record: OwnSession, catalog=None):
        catalog = self._catalog(record) if catalog is None else catalog
        model_id = self._read(record)["session"].get("modelId")
        return next((m for m in catalog if m["modelId"] == model_id), None)

    def _standing_effort(self, record: OwnSession):
        """The effort last set on this chat, from its view (session/read
        doesn't carry it): "" if none was ever set (the model's default
        applies), None if it can't be told within the bound."""
        cursor = None
        for _ in range(10):
            params = {"sessionId": record.cli_session_id, "limit": 200, "direction": "backward"}
            if cursor:
                params["cursor"] = cursor
            result = self.execution.request("view/page", params)
            for event in reversed(_request_array(result, "events")):
                if isinstance(event, dict) and event.get("method") == "session/reasoningEffortChanged":
                    params = event.get("params") or {}
                    tier = params.get("reasoningEffort")
                    if "reasoningEffort" in params and tier is None:
                        return ""  # cleared (1.5.0): the model's default applies again
                    return tier if tier in EFFORT_LABELS else None
            cursor = result.get("nextCursor")
            if cursor is None:
                return ""
            if not isinstance(cursor, str) or not cursor or len(cursor) > 4096:
                raise MuseHistoryError("Muse Code sent an unreadable view page.")
        return None

    def turn_reply(self, record: OwnSession) -> str:
        """What Muse Code said after the last message it was sent (turn_result)."""
        return self.turn_result(record)["reply"]

    def turn_result(self, record: OwnSession) -> dict:
        """The ended turn, for an agent conversation to hand on (#701):
        ``reply``, what Muse Code said after the last message it was sent,
        its replies joined; and ``files``, the files that turn changed, which
        go on with the reply as other members' do. Read once a turn has
        ended, not on each poll: it reads the whole chat."""
        self._check(record)
        self._require_available()
        result = self.execution.request("session/read", {
            "sessionId": record.cli_session_id, "excludeItems": False})
        self._session(result, record.cli_session_id)
        transcript = transcript_from_muse(result, record.cli_session_id)
        messages = transcript.messages
        last_user = max((i for i, m in enumerate(messages) if m.kind == USER), default=-1)
        files = []
        for edit in transcript.edits:
            if edit.turn == transcript.turns and edit.path not in files:
                files.append(edit.path)
        # Its own words: the relay labels the reply with who wrote it.
        return {"reply": "\n\n".join(m.text.strip() for m in messages[last_user + 1:]
                                     if m.kind == ASSISTANT and m.text.strip()),
                "files": tuple(files)}

    def _compactions(self, record: OwnSession) -> dict:
        result = self.execution.request("session/read", {
            "sessionId": record.cli_session_id, "excludeItems": False})
        self._session(result, record.cli_session_id)
        return {item["itemId"]: item.get("status") for item in _history_items(result)
                if isinstance(item, dict) and item.get("kind") == "compaction"
                and isinstance(item.get("itemId"), str)}

    @_starts_turn
    def compact(self, record: OwnSession) -> tuple:
        """Ask Muse Code to compact this chat's context (#701): the ids of
        the compactions already there, so ``compaction_state`` can tell the
        new one. Muse Code runs it in the background, and the chat stays idle
        meanwhile (checked on 1.4.24: done in seconds), so its own history
        item, not the chat's state, says when it ends."""
        with self._alone(record):
            self._check(record)
            self._require_available()
            result = self._read(record)
            # Checked again here, on what the compaction starts from (#701).
            self._policy(self._session(result, record.cli_session_id), self._wanted(record))
            if self._reconcile(record, result) != "idle":
                raise MuseHistoryError("Muse Code is working in this chat. Compact it once "
                                       "the turn ends.")
            before = tuple(self._compactions(record))
            params = {"sessionId": record.cli_session_id, "commandId": _command_id()}
            result = self.execution.request("session/compact", params)
            status = result.get("status") if isinstance(result, dict) else None
            if isinstance(result, dict) and result.get("commandId") == params["commandId"]:
                if status == "noop":
                    # A success, by MSP's CompactStatus: nothing to compact.
                    raise MuseHistoryError("Muse Code says there's nothing to compact in this "
                                           "chat yet.")
                # queued and steered: a turn began just before, and Muse Code
                # compacts once it ends, or at its next model call. Coming,
                # so it's watched for as an accepted one is (#701).
                if status in ("accepted", "queued", "steered"):
                    # Compacting folds your messages into earlier history, so
                    # a turn settled as the latest has no reply left to read
                    # as its own: it's said as ended, with none handed on.
                    settled = self._settled.get(record.cli_session_id)
                    if settled and settled["kind"] == "endedRan":
                        settled["kind"] = "ended"
                    return before
            raise MuseHistoryError("Muse Code didn't confirm it would compact this chat.")

    def compaction_state(self, record: OwnSession, before) -> str:
        """The new compaction's status: "" until it appears, then Muse Code's
        "inProgress", "completed" or "failed" (a compaction its host stopped
        partway is marked failed when the chat is next loaded)."""
        self._check(record)
        self._require_available()
        new = [status for ident, status in self._compactions(record).items()
               if ident not in set(before)]
        return new[-1] if new and isinstance(new[-1], str) else ""

    def usage_events(self, native_id: str) -> tuple:
        """(newest ``session/contextUsage`` params, newest ``session/tokenUsage``
        params) in a chat started here, either None if not found within the
        same bound the effort is read in. Read from the view, as the effort
        is: no resume, no turn."""
        self._require_available()
        if not _identity(native_id):
            raise MuseHistoryError("Not a Muse Code chat started here.")
        found, cursor = {}, None
        wanted = ("session/contextUsage", "session/tokenUsage")
        for _ in range(10):
            params = {"sessionId": native_id, "limit": 200, "direction": "backward"}
            if cursor:
                params["cursor"] = cursor
            result = self.execution.request("view/page", params)
            for event in reversed(_request_array(result, "events")):
                method = event.get("method") if isinstance(event, dict) else None
                if method in wanted and method not in found and isinstance(event.get("params"), dict):
                    found[method] = event["params"]
            cursor = result.get("nextCursor")
            if len(found) == len(wanted) or cursor is None:
                break
            if not isinstance(cursor, str) or not cursor or len(cursor) > 4096:
                raise MuseHistoryError("Muse Code sent an unreadable view page.")
        return found.get(wanted[0]), found.get(wanted[1])

    def plan_usage(self) -> dict:
        """The account's plan usage: ``usage/refresh`` (fresh, without a model
        call), or, when Muse Code refuses it because it was asked under a
        minute ago, what it last observed (``usage/read``). usage/read has no
        tier (checked on 1.4.24), so the last refresh's tier and state go
        with it, rather than the plan's line going missing."""
        self._require_available()
        try:
            result = self.execution.request("usage/refresh", {})
            if isinstance(result, dict):
                self._plan_facts = {key: result[key] for key in PLAN_KEYS if key in result}
                # The wall clock: the monotonic one stops while a Mac or Linux
                # computer sleeps, which would make a tier read before a
                # night's sleep look moments old.
                self._plan_facts_at = time.time()
            kept = result
        except MuseRequestError:
            result = kept = self.execution.request("usage/read", {})
            if isinstance(result, dict):
                facts = getattr(self, "_plan_facts", {})
                result = {**facts, **result}
                # Kept with the tier only if this app read it moments ago (a
                # second look within the minute Muse Code refuses): an older
                # one would be given as being as new as this read. A clock
                # set back since makes its age unknown, so not recent.
                at = getattr(self, "_plan_facts_at", None)
                if at is not None and 0 <= time.time() - at <= self.PLAN_FACTS_FRESH_SECONDS:
                    kept = result
        if not isinstance(result, dict):
            raise MuseHistoryError("Muse Code didn't say how much of the plan is used.")
        self._keep_plan(kept)
        return result

    #: How long a refresh's tier still counts as current, to keep with a
    #: usage/read when Muse Code refuses the next refresh (it refuses one
    #: asked within a minute of the last).
    PLAN_FACTS_FRESH_SECONDS = 120

    @staticmethod
    def _keep_plan(answer):
        """Keep a plan answer for Usage and Spending (Ctrl+Shift+4), which
        shows it with its age once no Muse Code chat is loaded, as Codex's is
        (#701). One with a limit is kept. One with none is kept only if the
        plan has lapsed or been renewed, or its tier differs from a kept
        tier, since the old limits were the old plan's; otherwise the last
        good figures stay, rather than being replaced by "not reported". A
        kept report with no tier (a refused refresh's read) is of a plan
        unknown, not a different one, so its figures stay unless the plan
        has lapsed or been renewed."""
        from .usage_figures import load_report, save_report
        if not isinstance(answer, dict):
            return
        if not muse_usage.has_limits(answer):
            plan = {key: answer[key] for key in PLAN_KEYS if key in answer}
            entry = load_report(muse_usage.SAVED_REPORT)
            if not plan:
                return
            # Nothing kept, or a damaged report: the plan alone is better.
            if entry is not None and isinstance(entry[1], dict):
                last = entry[1]
                # A lapsed plan's limits don't apply, whatever was kept, and
                # a renewed one isn't "not active" any more. A new tier counts
                # only against a kept one: with none kept, it may be the same
                # plan, and its figures stay.
                lapsed = (plan.get("subscriptionActive") is False
                          and last.get("subscriptionActive") is not False)
                renewed = (plan.get("subscriptionActive") is True
                           and last.get("subscriptionActive") is False)
                new_tier = ("tierName" in plan and "tierName" in last
                            and plan["tierName"] != last["tierName"])
                if not (lapsed or renewed or new_tier):
                    return
                # Lapsed or renewed with no tier said: the same plan as far
                # as anyone knows, so its kept tier stays and the Plan line
                # isn't lost.
                if "tierName" not in answer and "tierName" in last:
                    answer = {"tierName": last["tierName"], **answer}
        save_report(muse_usage.SAVED_REPORT, answer)

    def _effort_now(self, record: OwnSession, entry):
        standing = self._standing_effort(record)
        if standing == "":
            default = entry.get("defaultReasoningEffort") if entry else None
            return default if default in EFFORT_LABELS else None
        return standing

    def efforts(self, record: OwnSession) -> tuple:
        """((tier, label), ...) this chat's model offers, and the effort it
        uses now (None if that can't be told)."""
        self._check(record)
        self._require_available()
        entry = self._active_model(record)
        if entry is None:
            raise MuseHistoryError("Muse Code doesn't list this chat's model now. Choose one "
                                   "with Change Model first.")
        tiers = _tiers(entry)
        if not tiers:
            raise MuseHistoryError("Muse Code doesn't say which efforts this chat's model offers.")
        return tuple((t, EFFORT_LABELS[t]) for t in tiers), self._effort_now(record, entry)

    def _send_effort(self, record: OwnSession, tier: str) -> None:
        params = {"sessionId": record.cli_session_id, "commandId": _command_id(), "reasoningEffort": tier}
        result = self.execution.request("session/setReasoningEffort", params)
        if (not isinstance(result, dict) or result.get("commandId") != params["commandId"]
                or result.get("status") != "accepted" or self._standing_effort(record) != tier):
            raise MuseHistoryError("Muse Code didn't confirm the effort change. Check the chat's "
                                   "effort before trying again.")

    @_opens_chat
    def set_effort(self, record: OwnSession, tier: str) -> str:
        """Set ``tier``, from Muse's next model call. Installed 1.4.20 accepts
        a tier the model doesn't offer, then fails the turn, so only one of
        the model's own is sent, and the view is read back to confirm it."""
        with self._alone(record):
            self._check(record)
            self._require_available()
            entry = self._active_model(record)
            if entry is None or tier not in _tiers(entry):
                raise MuseHistoryError("This chat's model doesn't offer that effort. "
                                       "Choose Change Effort again.")
            self._send_effort(record, tier)
            return EFFORT_LABELS[tier]

    @_opens_chat
    def set_model(self, record: OwnSession, model_id: str) -> tuple:
        """Switch to ``model_id``, from Muse's next model call: (its label, a
        note: "" or what happened to the effort). Installed 1.4.20 accepts any
        id, even one it doesn't offer, and keeps it, so only a model from the
        catalog read just now is sent, and the session is read back to confirm
        it took. An effort the new model doesn't offer would fail every turn,
        so it becomes the new model's default."""
        with self._alone(record):
            self._check(record)
            self._require_available()
            entry = next((m for m in self._catalog(record) if m["modelId"] == model_id), None)
            if entry is None:
                raise MuseHistoryError("Muse Code doesn't offer that model for this chat now. "
                                       "Choose Change Model again.")
            model = {"modelId": entry["modelId"], "providerId": entry["providerId"]}
            if entry.get("profileId") is not None:
                model["profileId"] = entry["profileId"]
            params = {"sessionId": record.cli_session_id, "commandId": _command_id(), "model": model}
            result = self.execution.request("session/setModel", params)
            if (not isinstance(result, dict) or result.get("commandId") != params["commandId"]
                    or result.get("status") != "accepted"
                    or self._read(record)["session"].get("modelId") != model_id):
                raise MuseHistoryError("Muse Code didn't confirm the model change. "
                                       "Check the chat's model before trying again.")
            label = entry["displayLabel"].strip() or model_id
            standing = self._standing_effort(record)
            tiers = _tiers(entry)
            default = entry.get("defaultReasoningEffort")
            if standing == "" or standing in tiers or default not in tiers:
                return label, ""  # the new model's default applies, or nothing better to set
            self._send_effort(record, default)
            was = EFFORT_LABELS[standing] if standing else "the chat's unknown effort"
            return label, (f"Its effort is now {EFFORT_LABELS[default]}, since {label} "
                           f"doesn't offer {was}.")

    def _skill_rows(self, record: OwnSession) -> list:
        result = self.execution.request("skill/list", {"sessionId": record.cli_session_id})
        rows = _request_array(result, "skills")
        if len(rows) > 512:
            raise MuseHistoryError("Muse Code listed more skills than this app can show.")
        for row in rows:
            if (not isinstance(row, dict) or not _identity(row.get("selector"))
                    or not isinstance(row.get("source"), str) or not row["source"]
                    or not isinstance(row.get("description"), str)
                    or not (row.get("argumentHint") is None or isinstance(row.get("argumentHint"), str))):
                raise MuseHistoryError("Muse Code listed a skill this app can't read.")
        return rows

    @_opens_chat
    def skills(self, record: OwnSession) -> tuple:
        """This chat's user-invocable skills: name (the selector you type
        after "/"), description, argument hint and source."""
        self._check(record)
        self._require_available()
        return tuple({"name": row["selector"], "description": row["description"],
                      "argumentHint": row.get("argumentHint") or "", "source": row["source"]}
                     for row in self._skill_rows(record))

    def _input(self, record: OwnSession, text: str) -> list:
        """The turn's input parts. Installed 1.4.20 passes "/name" in a text
        part to the model as words, so a message whose first word names one
        of this chat's skills is sent as that skill, the rest its arguments,
        as Muse's own terminal does. Anything else is sent as typed."""
        if text.startswith("/"):
            head = text[1:].split(None, 1)
            name = head[0] if head else ""
            if name:
                row = next((r for r in self._skill_rows(record) if r["selector"] == name), None)
                if row is not None:
                    part = {"type": "skill", "selector": name, "source": row["source"]}
                    arguments = head[1].strip() if len(head) > 1 else ""
                    if arguments:
                        part["arguments"] = arguments
                    return [part]
        return [{"type": "text", "text": text}]

    def modes(self, record: OwnSession) -> tuple:
        """((profile, label), ...) Muse offers, and this chat's profile."""
        self._check(record)
        self._require_available()
        choices = tuple((p["profileId"], PROFILE_LABELS[p["profileId"]]) for p in self._listed_profiles())
        if not choices:
            raise MuseHistoryError("Muse Code didn't list its permission profiles.")
        return choices, self._wanted(record)

    def _back_to(self, record: OwnSession, profile: str) -> bool:
        """After a switch to Unrestricted that failed part way: asking again,
        on the profile the chat was on. False if Muse Code didn't confirm it."""
        params = {"sessionId": record.cli_session_id, "commandId": _command_id(), "profileId": profile}
        for step in (lambda: self._set_asks(record.cli_session_id, "promptUnmatched"),
                     lambda: self.execution.request("session/setPermissionProfile", params)):
            try:
                step()
            except Exception:  # noqa: BLE001 - what it's on is read below
                continue
        try:
            session = self._read(record)["session"]
            self._policy(session, profile)
            return session["approvalMode"]["mode"] == "promptUnmatched"
        except Exception:  # noqa: BLE001 - unknown isn't confirmed
            return False

    def set_mode(self, record: OwnSession, profile: str) -> str:
        """Switch the chat to ``profile``, confirmed by Muse's reply and the
        session read back, then saved, so a reopened chat asks for it and
        each send checks it. Not saved unless Muse made it. A switch to
        Unrestricted that fails is undone, or a turn that's running would go
        on without asking you."""
        self.prepare(record, changing=True)
        with self._alone(record):
            self._check(record)
            self._require_available()
            if profile not in PROFILES or not any(p["profileId"] == profile for p in self._listed_profiles()):
                raise MuseHistoryError("Muse Code doesn't offer that permission profile now. "
                                       "Choose Change Permission Mode again.")
            was, stops = self._wanted(record), _asks(profile) == "allowAll"
            if _asks(was) == "allowAll" and not stops:
                # Asking again comes first, so it's never on a profile that
                # asks you while nothing asks.
                self._set_asks(record.cli_session_id, _asks(profile))
            params = {"sessionId": record.cli_session_id, "commandId": _command_id(), "profileId": profile}
            result = self.execution.request("session/setPermissionProfile", params)
            state = result.get("permissionState") if isinstance(result, dict) else None
            still_asks = False
            try:
                if (not isinstance(result, dict) or result.get("commandId") != params["commandId"]
                        or result.get("status") != "accepted" or not isinstance(state, dict)
                        or state.get("profileId") != profile
                        or state.get("reviewerAuthority") != PROFILES[profile]):
                    raise MuseHistoryError("not applied")
                if stops:
                    try:
                        self._set_asks(record.cli_session_id, "allowAll")
                    except (MuseRequestError, _WontStopAsking):
                        self._still_asks.add(record.cli_session_id)
                    else:
                        self._still_asks.discard(record.cli_session_id)
                session = self._read(record)["session"]
                self._policy(session, profile)
                still_asks = session["approvalMode"]["mode"] != _asks(profile)
            except MuseHistoryError:
                if stops and self._back_to(record, was):
                    raise MuseHistoryError("Muse Code didn't confirm the permission change, so this chat "
                                           f"is still on {PROFILE_LABELS[was]}.") from None
                raise MuseHistoryError("Muse Code didn't confirm the permission change. "
                                       + (_MAY_NOT_ASK if stops else "")
                                       + "Check the chat's permissions before sending.") from None
            previous = record.provider_options.get("muse_profile")
            self._set_option(record, "muse_profile", profile)
            if self._persistence is not None:
                try:
                    self._persistence(record)
                except Exception:
                    self._set_option(record, "muse_profile", previous)
                    if stops and self._back_to(record, was):
                        raise MuseSaveError("The Chat Place couldn't save this chat's permission profile, "
                                            f"so it's still on {PROFILE_LABELS[was]}.") from None
                    raise MuseSaveError("The Chat Place couldn't save this chat's permission profile. "
                                        + (_MAY_NOT_ASK if stops else "")
                                        + "Sending stays disabled until it's set again.") from None
            if still_asks:
                raise MuseHistoryError("This chat is on Unrestricted now, but Muse Code wouldn't stop "
                                       "asking, so you may still get requests.")
            return PROFILE_LABELS[profile]

    def _history_turns(self, record: OwnSession, message_key: str, kinds: tuple, refusal: str):
        """(the chosen history item, the chat's turn ids in order, whether a
        turn was running as it was read, what a copy would lose from before
        the chosen one: ``_lost_before``). The item is found by its key
        ("muse:<chat>:<item>") and must be one of ``kinds``; otherwise
        ``refusal`` is raised."""
        prefix = f"muse:{record.cli_session_id}:"
        if not isinstance(message_key, str) or not message_key.startswith(prefix):
            raise MuseHistoryError(refusal)
        result = self.execution.request("session/read", {"sessionId": record.cli_session_id,
                                                         "excludeItems": False})
        session = self._session(result, record.cli_session_id)
        # Anything but plainly idle counts as running: a refused copy then
        # gives both causes rather than one it can't be sure of (#701).
        running = not (session.get("status") == "idle" and not session.get("activeTurnId"))
        # Each item at its newest revision, as the chat shows it (#701).
        raw = _history_items(result)
        items = list(_fold_items(raw)[0].values())
        target = next((item for item in items if item.get("itemId") == message_key[len(prefix):]
                       and item.get("kind") in kinds), None)
        if target is None or not _identity(target.get("turnId")):
            # A message from before a compaction is a part of the earlier
            # history item ("muse:<chat>:<item>:<index>"), which has no turn
            # to cut at, so the refusal says that rather than that it isn't
            # yours (seen on 1.5.5, #701).
            earlier = message_key[len(prefix):].rpartition(":")[0]
            if earlier and any(item.get("itemId") == earlier and item.get("kind") == "earlierHistory"
                               for item in items):
                raise MuseHistoryError("That message is from before Muse Code compacted this chat, "
                                       "so a copy can't start there. Choose a message after the "
                                       "compaction.")
            raise MuseHistoryError(refusal)
        turns = []
        for item in items:
            turn = item.get("turnId")
            if _identity(turn) and turn not in turns:
                turns.append(turn)
        position = next(i for i, item in enumerate(items) if item is target)
        # Anything before it that couldn't be read may be anything a copy
        # would lose: doubtful is no. Unless a later version of it, still
        # before the message, can be read: that one is judged instead (#701).
        first = next(i for i, item in enumerate(raw)
                     if isinstance(item, dict) and item.get("itemId") == target["itemId"])
        unreadable, later = False, set()
        for item in reversed(raw[:first]):
            if _foldable(item):
                later.add(item["itemId"])
            elif not (isinstance(item, dict) and _identity(item.get("itemId"))
                      and item["itemId"] in later):
                unreadable = True
        return target, turns, running, _lost_before(items[:position], unreadable)

    def _running_now(self, record: OwnSession) -> bool:
        """Whether a turn runs in the chat now, by a status read holding no
        lock, as the copy is made. A read that fails isn't proof of
        idle, so it counts as running: both causes are then given (#701)."""
        try:
            session = self._session(self._read(record, outside=True), record.cli_session_id)
        except MuseHistoryError:
            return True
        return not (session.get("status") == "idle" and not session.get("activeTurnId"))

    def _copy_asks(self, native_id: str) -> None:
        """A copy asks you, whatever it was made from, until it's on its profile."""
        try:
            self._set_asks(native_id, "promptUnmatched")
        except MuseHistoryError:
            raise MuseHistoryError("Muse Code couldn't set the copy to ask about unmatched "
                                   "requests, so nothing can be sent in it.") from None

    def _fork_copy(self, record: OwnSession, last_turn: str, title: str,
                   running: bool = True) -> OwnSession:
        """A new chat of this one's history through ``last_turn`` (session/fork
        cuts inclusively, natively), made safe to send in: a fork starts on
        approval mode onRequest, so it's set to promptUnmatched and to this
        chat's profile, then checked like any chat. Nothing is sent for you."""
        try:
            forked = self.execution.request("session/fork", {
                "sessionId": record.cli_session_id, "commandId": _command_id(),
                "cutPoint": {"lastTurnId": last_turn}, "excludeItems": True})
        except MuseRequestError as error:
            # ``running``: as read just before; idle, only the record is why.
            # The chat isn't held meanwhile (a copy never makes Stop wait),
            # so a turn may have started since: read again to be sure.
            if error.code == -32023 and not running:
                running = self._running_now(record)
            refused = _copy_refused(error, "If its turn is still running, try again once it ends."
                                    if running else "")
            if refused:
                raise MuseHistoryError(refused) from None
            raise
        session = forked.get("session") if isinstance(forked, dict) else None
        fid = session.get("sessionId") if isinstance(session, dict) else None
        source = session.get("forkedFrom") if isinstance(session, dict) else None
        if (not _identity(fid) or fid == record.cli_session_id or not isinstance(source, dict)
                or source.get("sessionId") != record.cli_session_id):
            raise MuseHistoryError("Muse Code didn't make a copy of this chat.")
        self._copy_asks(fid)
        now_ms = int(time.time() * 1000)
        copy = OwnSession(fid, title, record.cwd, provider="muse",
                          created_ms=now_ms, last_activity_ms=now_ms, started=True)
        return self._keep_profile(record, copy)

    def continue_copy(self, native_id: str, cwd: str, title: str, profile: str = "") -> OwnSession:
        """Continue Here (#701): a new chat of the app's own, of the whole
        history of a chat started in Muse Code, on ``profile`` (Ask me if
        none). The original is never resumed or sent to. Muse Code does note
        the copy in the original's record (checked on 1.4.24: its updatedAt
        and log grow; its items, turns and status don't), which is the only
        way to keep Muse Code's own tool calls in the copy.

        Its copy starts on whatever profile the original ran on (Auto-review,
        for a terminal chat checked), so the profile chosen is always set,
        then checked like any chat's before anything can be sent."""
        self._require_available()
        if not _identity(native_id):
            raise MuseHistoryError("Not a Muse Code chat.")
        if not isinstance(cwd, str) or not cwd.strip():
            raise MuseHistoryError("A Muse Code chat needs a working folder.")
        wanted = profile or self.PROFILE
        if wanted not in PROFILES:
            raise MuseHistoryError("Muse Code doesn't have that permission profile.")
        self._profile(wanted)  # offered now, before anything is made
        try:
            forked = self.execution.request("session/fork", {
                "sessionId": native_id, "commandId": _command_id(), "excludeItems": True})
        except MuseRequestError as error:
            # Not read first (the original is only copied), so both causes.
            refused = _copy_refused(error, "If its turn is still running in Muse Code, try again "
                                           "once it ends.", whole=True)
            if refused:
                raise MuseHistoryError(refused) from None
            raise
        session = forked.get("session") if isinstance(forked, dict) else None
        fid = session.get("sessionId") if isinstance(session, dict) else None
        source = session.get("forkedFrom") if isinstance(session, dict) else None
        if (not _identity(fid) or fid == native_id or not isinstance(source, dict)
                or source.get("sessionId") != native_id):
            raise MuseHistoryError("Muse Code didn't make a copy of this chat.")
        self._copy_asks(fid)
        self.execution.request("session/setPermissionProfile", {
            "sessionId": fid, "commandId": _command_id(), "profileId": wanted})
        now_ms = int(time.time() * 1000)
        copy = OwnSession(fid, title, cwd, provider="muse",
                          created_ms=now_ms, last_activity_ms=now_ms, started=True)
        if wanted != self.PROFILE:
            copy.provider_options["muse_profile"] = wanted
        result = self._read(copy)
        self._match_asks(copy, result)  # nothing asks in it, on Unrestricted
        self._policy(result["session"], wanted)
        return copy

    def _keep_profile(self, record: OwnSession, copy: OwnSession) -> OwnSession:
        """``copy`` on ``record``'s permission profile, checked before it's used."""
        wanted = self._wanted(record)
        if wanted != self.PROFILE:
            self.execution.request("session/setPermissionProfile", {
                "sessionId": copy.cli_session_id, "commandId": _command_id(), "profileId": wanted})
            copy.provider_options["muse_profile"] = wanted
        result = self._read(copy)
        self._match_asks(copy, result)  # nothing asks in it, on Unrestricted
        self._policy(result["session"], wanted)
        return copy

    @_opens_chat
    def retry(self, record: OwnSession, message_key: str, title: str) -> OwnSession:
        """Retry from Here: a new chat of this one's history up to just before
        your message, titled ``title``, unstarted. Your first message has no
        turn before it: that's a new chat in the same folder."""
        self._check(record)
        self._require_available()
        target, turns, running, earlier = self._history_turns(
            record, message_key, ("userMessage",),
            "Choose one of your own messages in this chat to retry from.")
        index = turns.index(target["turnId"])
        if index == 0:
            # The first turn there is, but not the chat's first message: what
            # comes before has no turn to stop a copy at, and a new chat
            # would drop it (#701).
            if earlier == "compacted":
                raise MuseHistoryError("That's your first message since Muse Code compacted this "
                                       "chat, and the compaction left nothing a copy can stop at, "
                                       "so Retry from Here can't start just before it.")
            if earlier == "unreadable":
                raise MuseHistoryError("Muse Code's history has something before this message "
                                       "that The Chat Place can't read, so a copy might leave it "
                                       "out, and Retry from Here can't start just before it.")
            if earlier:
                raise MuseHistoryError("Muse Code's history has something before this message "
                                       "that isn't part of any turn, so a copy can't keep it, and "
                                       "Retry from Here can't start just before it.")
            return self._keep_profile(record, self.create(record.cwd, title))
        return self._fork_copy(record, turns[index - 1], title, running)

    @_opens_chat
    def branch(self, record: OwnSession, message_key: str, title: str) -> OwnSession:
        """Branch from Here: a new chat of this one's history through the
        whole turn of your message or Muse Code's reply, titled ``title``,
        unstarted, ready for your next message."""
        self._check(record)
        self._require_available()
        target, _turns, running, _earlier = self._history_turns(
            record, message_key, ("userMessage", "agentMessage"),
            "Choose one of your messages or one of Muse Code's replies in this chat to "
            "branch from.")
        return self._fork_copy(record, target["turnId"], title, running)

    def _task_rows(self, record: OwnSession) -> list:
        result = self.execution.request("task/list", {"sessionId": record.cli_session_id})
        rows = _request_array(result, "tasks")
        if len(rows) > 256:
            raise MuseHistoryError("Muse Code listed more background work than this app can show.")
        # Unknown statuses are ignored, as the schema asks: only work Muse
        # says is in progress can be stopped.
        return [row for row in rows if isinstance(row, dict) and _identity(row.get("taskId"))
                and row.get("status") == "inProgress"]

    @_opens_chat
    def tasks(self, record: OwnSession) -> tuple:
        """This chat's running background work: id and a one-line label, the
        tool (or the task's kind) and its command, shortened."""
        self._check(record)
        self._require_available()
        result = []
        for row in self._task_rows(record):
            name = _text(row.get("tool")) or _text(row.get("kind")) or "Background task"
            command = " ".join(str(row.get("command") or "").split())
            label = f"{name}: {command}" if command else name
            if len(label) > 100:
                label = label[:97].rstrip() + "..."
            result.append({"id": row["taskId"], "label": label})
        return tuple(result)

    @_opens_chat
    def stop_task(self, record: OwnSession, task_id: str) -> str:
        """Stop one background task: "stopping" once Muse accepts it, or
        "finished" if it had already ended (no longer listed, or -32030,
        natively what task/stop answers for a task it doesn't have)."""
        self._check(record)
        self._require_available()
        if not any(row["taskId"] == task_id for row in self._task_rows(record)):
            return "finished"
        params = {"sessionId": record.cli_session_id, "commandId": _command_id(), "taskId": task_id}
        try:
            result = self.execution.request("task/stop", params)
        except MuseRequestError as error:
            if error.code == -32030:
                return "finished"
            raise
        if (not isinstance(result, dict) or result.get("commandId") != params["commandId"]
                or result.get("status") != "accepted" or result.get("taskId") != task_id):
            raise MuseHistoryError("Muse Code didn't confirm stopping that background work. "
                                   "Check the chat before trying again.")
        return "stopping"

    def settle(self, record: OwnSession) -> None:
        # Retained for callers from earlier drafts; only a native read settles.
        self.poll(record)

    def _has_tasks(self, record: OwnSession) -> bool:
        """Whether Muse lists background work still running for this chat.
        A refused or unreadable list isn't proof of either, so the workflow
        check still decides; the chat's own state isn't made unknown by it."""
        try:
            return bool(self._task_rows(record))
        except MuseHistoryError:
            return False

    def has_background_work(self, native_id: str) -> bool:
        """Whether the last poll of this chat found background work running:
        a command Muse lists with task/list, or a workflow."""
        return native_id in self._background

    def in_flight(self, native_id: str) -> bool:
        return native_id in self._in_flight

    def stop(self, record: OwnSession) -> str:
        """"idle" when Muse says nothing is running (nothing is sent), else
        "cancelling" once Muse accepts the cancel. It waits for anything
        under way on this chat, such as a send opening it, so the turn that
        starts is the one stopped (#701)."""
        self._check(record)
        with self._chat(record.cli_session_id, "turn"):
            self._require_available()
            command = self._in_flight.get(record.cli_session_id) or self._saved(record)
            unsettled = command and command.get("state") not in ("completed", "rejected")
            first = self._read(record, outside=True)
            if first["session"].get("status") == "notLoaded" and not unsettled:
                # No host has it open and nothing of ours is unsettled, so it
                # runs nothing: opening a long chat to find that took 20
                # seconds (#701).
                self._note_status(record.cli_session_id, {"state": "idle"})
                return "idle"
            return self._stop_open(record, self.prepare(record, stopping=True, read=first))

    def _stop_open(self, record: OwnSession, result: dict) -> str:
        """Stop, on an open chat. What it says is noted before the chat's
        lock is let go: noted after, it could replace what a check found in
        between, the turn already over (#701)."""
        with self._alone(record):
            if self._reconcile(record, result) == "idle":
                self._note_status(record.cli_session_id, {"state": "idle"})
                return "idle"
            command = self._in_flight.get(record.cli_session_id) or self._saved(record)
            turn_id = command.get("turn_id")
            if not _identity(turn_id):
                raise MuseHistoryError("Muse Code's running turn is unknown. Refresh before trying Stop again.")
            params = {"sessionId": record.cli_session_id, "commandId": _command_id(), "turnId": turn_id}
            try:
                result = self.execution.request("turn/cancel", params)
                if (not isinstance(result, dict) or result.get("commandId") != params["commandId"]
                        or result.get("turnId") != turn_id or result.get("status") != "accepted"):
                    raise MuseHistoryError("Muse Code didn't confirm the cancellation request.")
            except Exception:
                # Retain the live turn even when a cancellation fails.
                self._in_flight[record.cli_session_id] = command
                raise
            command = {**command, "state": "cancelling"}
            self._in_flight[record.cli_session_id] = command
            self._note_status(record.cli_session_id, command)
            self._remember(record, command)
            return "cancelling"

    def pending_approvals(self, record: OwnSession) -> tuple:
        self._check(record)
        self._require_available()
        result = self.execution.request("approval/listPending", {"sessionId": record.cli_session_id})
        # No admission/listPending: admissions are peerMessaging (another
        # chat asking to message this one), which this app never requests
        # at initialize. Native 1.4.20 on Windows refused the call with
        # capabilityRequired (-32010), and asking anyway made every poll
        # of a running turn read as "unknown".
        return approvals_from_muse(result, record.cli_session_id)

    def _yours(self, record: OwnSession, result: dict, state: str, pending: tuple) -> tuple:
        """(what's left for you to answer, what's allowed for you). On
        Unrestricted, confirmed as this read found it, a sub-agent's command
        is allowed once: Muse Code can ask about those even so (a workflow's
        don't take the chat's approval mode), and you chose not to be asked.
        Questions and the chat's own requests are always yours."""
        session = result["session"]
        mode, policy = session.get("approvalMode"), session.get("permissionState")
        if (_asks(self._wanted(record)) != "allowAll" or state in ("unknown", "cancelling")
                or not isinstance(mode, dict) or mode.get("mode") != "allowAll"
                or not isinstance(policy, dict) or policy.get("profileId") != self._wanted(record)):
            return pending, ()
        allowed = tuple(p for p in pending if p.subagent and p.kind == "approval" and not p.guarded
                        and p.subject.get("kind") in _ALLOWED_KINDS)
        return tuple(p for p in pending if p not in allowed), allowed

    def _allow(self, record: OwnSession, state: str, requests: tuple) -> tuple:
        """Allow each once; those that couldn't be are yours after all.
        Checked again for each, with the chat's lock held until it's
        answered: you may have pressed Stop, or left Unrestricted, since."""
        left = []
        for request in requests:
            try:
                with self._alone(record):
                    result = self._read(record)
                    # Only looked at: noting it is the check's, which would
                    # take a change here for a send or Stop of yours.
                    now = (self._in_flight.get(record.cli_session_id) or {}).get("state", state)
                    if request not in self._yours(record, result, now, (request,))[1]:
                        left.append(request)
                        continue
                    self.answer(record, request, "allow")
            except Exception:  # noqa: BLE001 - answered or gone, or yours to answer
                left.append(request)
        return tuple(left)

    def _receipts(self, record: OwnSession, pending: tuple) -> None:
        drain = getattr(self.execution, "drain_events", None)
        if not callable(drain):
            return
        with self._lock:
            self._pending_events.extend(drain())
            if len(self._pending_events) > 2048:
                raise MuseHistoryError("Muse Code sent too many pending events. Reopen the chat to reconcile its state.")
            kept = []
            for event in self._pending_events:
                params = event.get("params", {})
                if not isinstance(params, dict):
                    raise MuseHistoryError("Muse Code sent an unreadable execution event.")
                if "id" not in event:
                    # A full state read above reconciles notifications, including
                    # item revisions and terminal turns, without replaying them.
                    continue
                if params.get("sessionId") != record.cli_session_id:
                    kept.append(event)
                    continue
                request_id = params.get("approvalId") or params.get("userInputId")
                if not any(request.request_id == request_id for request in pending):
                    kept.append(event)
                    continue
                respond = getattr(self.execution, "respond_receipt", None)
                if callable(respond):
                    respond(event["id"])
            self._pending_events = kept

    def poll(self, record: OwnSession) -> dict:
        native_id = getattr(record, "cli_session_id", "")
        try:
            self._check(record)
        except MuseHistoryError:
            # Refused as it stands: the Status column says unknown rather
            # than keep what it last said (#701).
            if isinstance(native_id, str) and native_id:
                self._note_status(native_id, {"state": "unknown"})
            raise
        # What a failure below is about: a send or Stop that starts (or ends)
        # a turn while a read is in flight leaves this behind, and what
        # failed says nothing of it (#701).
        before = self._in_flight.get(native_id)
        try:
            self._require_available()
            # Holding no lock, not even this chat's: a long chat that isn't
            # open takes a while to read, and Stop mustn't wait for it (#701).
            result = self._read(record, outside=True)
            with self._alone(record):
                if self._in_flight.get(native_id) is not before:
                    result = self._read(record)  # a send or Stop meanwhile
                state = self._reconcile(record, result)
                before = self._in_flight.get(native_id)
            settled = self._settle_outside(record, result, before)
            if settled is not None:
                state = settled
                before = self._in_flight.get(native_id)
            # Nor for this: a Stop, or a send, meanwhile is noticed below.
            pending = self.pending_approvals(record)
            self._receipts(record, pending)
            pending, allowed = self._yours(record, result, state, pending)
            pending += self._allow(record, state, allowed)
            # An idle chat can still be working: a command it left running
            # in the background (a test suite, say), which task/list shows,
            # or a workflow, whose sub-agents ask permission here after the
            # turn has ended and which task/list doesn't show. Only an idle
            # chat is asked, and holding no lock: the whole history of a long
            # chat takes a while to read (#701). It failing says
            # nothing of the chat's turn, so that's left as it is.
            background = False
            if state == "idle":
                try:
                    background = self._has_tasks(record) or background_work(
                        self.execution.request("session/read", {"sessionId": native_id,
                                                                "excludeItems": False}))
                except Exception:  # noqa: BLE001 - as last found, until the next poll
                    background = native_id in self._background
            with self._alone(record):
                if self._in_flight.get(native_id) is not before:
                    # A turn started (or ended) meanwhile: what the chat is
                    # and asks now, not what it was. A stopped turn's request
                    # went with it, and would say the chat needs you (#701).
                    result = self._read(record)
                    state = self._reconcile(record, result)
                    # A sub-agent's on Unrestricted is allowed at the next check.
                    pending = self._yours(record, result, state, self.pending_approvals(record))[0]
                    background = background and state == "idle"
                if background:
                    self._background.add(native_id)
                else:
                    self._background.discard(native_id)
                if pending and state not in ("unknown", "cancelling"):
                    state = "waiting"
                terminal = self._saved(record).get("terminal", "") if state == "idle" else ""
                if state == "idle" and native_id in self._settled:
                    # An unknown send just settled: said once, as not sent or
                    # as ended with no known ending, not as finished (#701),
                    # unless a turn has been asked for or run since.
                    settled = self._settled.pop(native_id)
                    if self._still_settled(record, result, settled):
                        terminal = settled["kind"]
                ran = terminal == "endedRan"
                if ran:
                    terminal = "ended"  # its reply can be read (ran)
                update = {"state": state, "pending": pending, "background": background,
                        "turn_id": result["session"].get("activeTurnId") or "",
                        "terminal": terminal, "ran": ran,
                        "failure": _failure_kind(result) if state == "idle" else "",
                        "notice": "" if state != "unknown" else "Muse Code's turn outcome is unknown. Refresh before sending again."}
                self._note_status(native_id, update)
                return update
        except Exception as error:
            with self._alone(record):
                if self._in_flight.get(native_id) is before:
                    # Nothing started (or ended) meanwhile, so the failure is
                    # about this turn: its outcome is unknown (#701). A send
                    # or Stop meanwhile noted its own state, which stays.
                    command = self._in_flight.get(native_id) or self._saved(record)
                    if command and command.get("state") not in ("completed", "rejected"):
                        self._in_flight[native_id] = {**command, "state": "unknown"}
                    self._note_status(native_id, {"state": "unknown"})
            notice = (str(error) if isinstance(error, MuseSaveError) else
                      "Muse Code execution is unavailable. Existing messages remain readable; try refreshing.")
            # No "pending": a failed read says nothing of requests, and the
            # window keeps the ones it announced (#701). An empty list would
            # say they're gone.
            return {"state": "unknown", "turn_id": "", "notice": notice}

    def _answers(self, approval: MuseApproval, answers: list) -> list:
        if not isinstance(answers, list) or len(answers) != len(approval.questions):
            raise MuseHistoryError("Answer each Muse Code question before sending.")
        supplied = {}
        for answer in answers:
            if not isinstance(answer, dict) or not _identity(answer.get("questionId")) or answer["questionId"] in supplied:
                raise MuseHistoryError("Muse Code received an unreadable question answer.")
            supplied[answer["questionId"]] = answer
        result = []
        for question in approval.questions:
            answer = supplied.get(question["id"])
            if answer is None:
                raise MuseHistoryError("Answer each Muse Code question before sending.")
            fields = [name for name in ("freeText", "selectedLabel", "selectedLabels") if name in answer]
            if len(fields) != 1 or set(answer) - {"questionId", "freeText", "selectedLabel", "selectedLabels", "note"}:
                raise MuseHistoryError("Choose one answer form for each Muse Code question.")
            if "note" in answer and (not isinstance(answer["note"], str) or len(answer["note"]) > 500):
                raise MuseHistoryError("A Muse Code answer note must be at most 500 characters.")
            labels = {option["label"] for option in question["options"]}
            field_name = fields[0]
            value = answer[field_name]
            mode = question["selection"]["mode"]
            if field_name == "freeText":
                valid = isinstance(value, str) and bool(value.strip()) and len(value) <= 500
            elif field_name == "selectedLabel":
                valid = mode == "single" and isinstance(value, str) and value in labels
            else:
                selection = question["selection"]
                valid = (mode == "multiple" and isinstance(value, list)
                    and all(isinstance(label, str) and label in labels for label in value)
                    and len(set(value)) == len(value)
                    and selection.get("minSelections", 1) <= len(value) <= selection.get("maxSelections", len(labels)))
            if not valid:
                raise MuseHistoryError("That answer does not match the Muse Code question.")
            result.append(dict(answer))
        return result

    def answer(self, record: OwnSession, approval: MuseApproval, decision: str, answers=None) -> dict:
        self._check(record)
        with self._alone(record):
            self._require_available()
            if not isinstance(approval, MuseApproval) or approval.native_id != record.cli_session_id:
                raise MuseHistoryError("That permission belongs to another chat.")
            pending = self.pending_approvals(record)
            current = next((p for p in pending if p.request_id == approval.request_id and p.kind == approval.kind), None)
            if current != approval:
                raise MuseHistoryError("That Muse Code request changed or is no longer pending. Open it again.")
            params = {"sessionId": record.cli_session_id, "commandId": _command_id()}
            if approval.kind == "question":
                params["userInputId"] = approval.request_id
                if decision == "deny":
                    method = "userInput/cancel"
                elif decision in ("allow", "answer"):
                    method = "userInput/answer"
                    params["answers"] = self._answers(approval, answers)
                else:
                    raise MuseHistoryError("A Muse Code question needs an answer or cancellation.")
            else:
                if decision in ("allow", "deny"):
                    # Act on the choice's decision, never its id (the schema
                    # says ids are open). Installed 1.4.20 offers Reject as
                    # decision "abort", which also ends the turn; a plain
                    # "denied" is preferred when offered, as it doesn't.
                    wanted = ("approved",) if decision == "allow" else ("denied", "abort")
                    choices = []
                    for native_decision in wanted:
                        choices = [c for c in approval.choices
                                   if c["decision"] == native_decision and c["scope"] == "once"]
                        if choices:
                            break
                    if len(choices) != 1:
                        raise MuseHistoryError("Muse Code didn't offer that one-time decision. Review its choices again.")
                    choice_id = choices[0]["choiceId"]
                else:
                    # The milestone deliberately supports one-time decisions
                    # only; a native choice may otherwise grant lasting rights.
                    choices = [c for c in approval.choices if c["choiceId"] == decision and c["scope"] == "once"]
                    if len(choices) != 1:
                        raise MuseHistoryError("Muse Code didn't offer that one-time decision.")
                    choice_id = decision
                params["choiceId"] = choice_id
                method = "approval/decide"
                params["approvalId"] = approval.request_id
                params["requirementId"] = dict(approval.requirement)
            result = self.execution.request(method, params)
            ident_name = "userInputId" if approval.kind == "question" else "approvalId"
            if (not isinstance(result, dict) or result.get("commandId") != params["commandId"]
                    or result.get("status") != "accepted" or result.get(ident_name) != approval.request_id):
                raise MuseHistoryError("Muse Code didn't confirm the decision. Check the chat before deciding again.")
            # Answered, the turn goes on: Working, until the next check says
            # otherwise (another request, or the end).
            self._note_status(record.cli_session_id, {"state": "running"})
            return result


class MuseAsideRunner:
    """Ask Aside for a Muse chat started here (installed 1.4.20's
    session/sideChat): a side chat that sees the main chat's history, made
    read-only before the question goes, and never asks you anything; a
    request in it cancels its turn. The main chat is never sent anything.

    Muse keeps the side chat as an ordinary chat, so ``on_side(id)`` is
    called as soon as it exists, for the window to hide it. It is left when
    the aside ends. Interface as CodexAsideRunner: start(), cancel(), and
    AsideEvent("text" | "done" | "failed", text) to ``on_event``."""
    TIMEOUT = 300.0

    def __init__(self, chats, record, question, on_event, *, on_side=None, poll=1.0):
        self.chats, self.record, self.question = chats, record, question
        self.on_event, self.on_side, self.poll = on_event, on_side or (lambda _side: None), poll
        self._cancel = threading.Event()
        self._event_lock = threading.Lock()
        self._terminal = False

    def start(self):
        threading.Thread(target=self._run, name="muse-aside", daemon=True).start()
        return self

    def cancel(self):
        self._cancel.set()
        self._emit(AsideEvent("failed", "Stopped."))

    def _emit(self, event):
        with self._event_lock:
            if self._terminal:
                return
            if event.kind in ("done", "failed"):
                self._terminal = True
            self.on_event(event)

    def _run(self):
        execution = self.chats.execution
        main = self.record.cli_session_id
        side = turn = None
        try:
            self.chats.prepare(self.record)
            result = self.chats._read(self.record)
            last, count = result.get("lastTurn"), result["session"].get("turnCount")
            if not ((isinstance(last, dict) and last.get("terminal") == "completed")
                    or (type(count) is int and count > 0)):
                self._emit(AsideEvent("failed", NOTHING_FINISHED))
                return
            if self._cancel.is_set():
                return
            # Before the side chat is made: its question is billed (#701).
            self.chats.check_billing()
            opened = execution.request("session/sideChat", {"sessionId": main, "commandId": _command_id()})
            session = opened.get("session") if isinstance(opened, dict) else None
            side = session.get("sessionId") if isinstance(session, dict) else None
            source = session.get("sideFrom") if isinstance(session, dict) else None
            if (not _identity(side) or side == main or not isinstance(source, dict)
                    or source.get("sessionId") != main):
                side = None if side == main else side
                self._emit(AsideEvent("failed", "Muse Code didn't open a side chat for this chat."))
                return
            self.on_side(side)  # hidden even when stopped: it exists now
            if self._cancel.is_set():
                return
            asks = session.get("approvalMode")
            if not (isinstance(asks, dict) and asks.get("mode") == "promptUnmatched"):
                # From an Unrestricted chat, or not said: it must ask, so
                # that it's stopped.
                self.chats._set_asks(side, "promptUnmatched")
            changed = execution.request("session/setPermissionProfile", {
                "sessionId": side, "commandId": _command_id(), "profileId": ":read-only"})
            state = changed.get("permissionState") if isinstance(changed, dict) else None
            if (not isinstance(changed, dict) or changed.get("status") != "accepted"
                    or not isinstance(state, dict) or state.get("profileId") != ":read-only"
                    or state.get("reviewerAuthority") != "human"):
                self._emit(AsideEvent("failed", "Muse Code couldn't make the side chat read-only, "
                                                "so nothing was asked."))
                return
            if self._cancel.is_set():
                return
            command = _command_id()
            started = execution.request("turn/start", {
                "sessionId": side, "commandId": command,
                "input": [{"type": "text", "text": self.question}]})
            if (not isinstance(started, dict) or started.get("status") != "accepted"
                    or not _identity(started.get("turnId"))):
                self._emit(AsideEvent("failed", "Muse Code didn't start the side question."))
                return
            turn = started["turnId"]
            deadline, previous = time.monotonic() + self.TIMEOUT, ""
            while not self._cancel.wait(self.poll):
                pending = execution.request("approval/listPending", {"sessionId": side})
                if _request_array(pending, "approvals") or _request_array(pending, "userInputs"):
                    execution.request("turn/cancel", {"sessionId": side, "commandId": _command_id(),
                                                      "turnId": turn})
                    turn = None
                    self._emit(AsideEvent("failed", "Muse Code needed to do something or ask you "
                                                    "something to answer, so the side question was "
                                                    "stopped. Ask it in the chat instead."))
                    return
                read = execution.request("session/read", {"sessionId": side, "excludeItems": False})
                answer = "\n\n".join(
                    item["text"] for item in _history_items(read)
                    if isinstance(item, dict) and item.get("kind") == "agentMessage"
                    and item.get("turnId") == turn and isinstance(item.get("text"), str)
                    and item["text"].strip())
                if answer != previous:
                    previous = answer
                    self._emit(AsideEvent("text", answer))
                ended = read.get("lastTurn") if isinstance(read, dict) else None
                session = read.get("session") if isinstance(read, dict) else None
                if (isinstance(session, dict) and session.get("status") == "idle"
                        and not session.get("activeTurnId") and isinstance(ended, dict)
                        and ended.get("turnId") == turn):
                    turn = None
                    self._emit(AsideEvent("done", answer) if ended.get("terminal") == "completed" and answer
                               else AsideEvent("failed", "Muse Code did not complete this side question."))
                    return
                if time.monotonic() > deadline:
                    self._emit(AsideEvent("failed", "Muse Code took too long with this side question."))
                    return
        except (MuseBillingRefused, MuseBlockedBuild) as refused:
            # Each says why in its own words: not the sign-in or connection
            # the general message points to (#701).
            if not self._cancel.is_set():
                self._emit(AsideEvent("failed", str(refused)))
        except Exception:
            if not self._cancel.is_set():
                self._emit(AsideEvent("failed", "Could not ask Muse Code. Check its sign-in and connection."))
        finally:
            if side and turn:
                try:
                    execution.request("turn/cancel", {"sessionId": side, "commandId": _command_id(),
                                                      "turnId": turn})
                except Exception:  # noqa: BLE001 - the side chat is left either way
                    pass
            if side:
                try:
                    execution.request("session/leave", {"sessionId": side, "commandId": _command_id()})
                except Exception:  # noqa: BLE001 - best effort; it is hidden here regardless
                    pass
