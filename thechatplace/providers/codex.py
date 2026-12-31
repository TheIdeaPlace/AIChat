"""Codex history and optional owned execution through app-server (#184).

The caller supplies an initialized RPC connection. This adapter deliberately
uses a separate verified runtime for start/fork/resume and text turns.
Externally discovered chats remain read-only; raw rollout files are never read.
"""
from __future__ import annotations

from datetime import datetime, timezone
from collections import OrderedDict
import threading
import time
from typing import Protocol

from .. import codex_long_messages
from ..sessions import IDLE, NEEDS_YOU, WORKING, STATUS_UNAVAILABLE, TERMINAL, SessionInfo
from ..transcript import (ASSISTANT, ERROR, PLAN, REPLY_KINDS, TOOL, TOOL_RESULT, USER, THINKING,
                          AgentCall, ChatMessage, Transcript)
from ..ui_text import last_message_line, reply_line
from ..changes import FileEdit, Hunk, parse_unified_diff
from .base import Snapshot
from .codex_connection import ManagedCodexConnection
from .codex_rpc import thread_list_pages
from .codex_models import read_picker_models
from .codex_usage import read_usage, read_warnings
from .codex_tokens import context_lines


class RpcConnection(Protocol):
    def request(self, method: str, params: dict) -> dict:
        ...


def _text(value) -> str:
    return value if isinstance(value, str) else ""


def _time(value) -> int:
    return value * 1000 if isinstance(value, int) and not isinstance(value, bool) and value >= 0 else 0


def _turn_ms(turn) -> int:
    """How long a finished turn took, as Codex has it, or 0 (#1014)."""
    if turn.get("status") not in ("completed", "failed", "interrupted"):
        return 0
    took, started, ended = (turn.get(k) for k in ("durationMs", "startedAt", "completedAt"))
    if type(took) is int and took > 0:
        return took
    if type(started) in (int, float) and type(ended) in (int, float) and ended > started > 0:
        return int((ended - started) * 1000)
    return 0


def _timestamp(value) -> str:
    if not _time(value):
        return ""
    try:
        return datetime.fromtimestamp(value, timezone.utc).isoformat()
    except (ValueError, OverflowError, OSError):
        return ""


def _file_edits(item: dict, turn: int):
    """Only completed fileChange items describe edits that were made.

    Updates carry unified hunks; additions and deletions carry the whole
    content. Read app-server's records, never the file's current contents or
    a working-tree diff, which could include somebody else's work.
    """
    if item.get("status") != "completed":
        return
    for change in item["changes"]:
        if not isinstance(change, dict):
            continue
        path, diff, kind = change.get("path"), change.get("diff"), change.get("kind")
        if (not isinstance(path, str) or not path.strip() or not isinstance(diff, str)
                or not isinstance(kind, dict) or kind.get("type") not in ("add", "delete", "update")):
            continue
        operation = kind["type"]
        moved = kind.get("move_path") if operation == "update" else None
        if moved is not None and (not isinstance(moved, str) or not moved.strip()):
            continue
        if operation == "update":
            hunks = parse_unified_diff(diff)
        else:
            content = diff.replace("\r\n", "\n")
            lines = content.removesuffix("\n").split("\n") if content else []
            mark = "+" if operation == "add" else "-"
            hunks = [Hunk(0 if operation == "add" else 1,
                          1 if operation == "add" else 0,
                          [mark + line for line in lines])] if lines else []
        yield FileEdit(moved or path, "Codex", turn, hunks,
                       created=operation == "add", deleted=operation == "delete",
                       moved_from=path if moved else "")


def session_from_thread(thread: dict, archived: bool) -> SessionInfo:
    native_id = _text(thread.get("id"))
    if not native_id:
        raise ValueError("Codex thread has no id")
    status = thread.get("status")
    status = status if isinstance(status, dict) else {}
    kind = status.get("type")
    # This process cannot prove that a thread not loaded here is idle in
    # another client. Keep that uncertainty visible, never guess from age.
    state, detail = STATUS_UNAVAILABLE, ""
    if kind == "idle":
        state = IDLE
    elif kind == "active":
        flags = status.get("activeFlags")
        flags = flags if isinstance(flags, list) else []
        if "waitingOnApproval" in flags or "waitingOnUserInput" in flags:
            state, detail = NEEDS_YOU, "waiting in Codex"
        else:
            state = WORKING
    elif kind == "systemError":
        state, detail = NEEDS_YOU, "Codex reported an error"
    title = _text(thread.get("name")) or _text(thread.get("preview"))
    origin = thread.get("source")
    source = ({"cli": TERMINAL, "vscode": "editor", "exec": "command_line",
               "appServer": "app_server"}.get(origin, "external")
              if isinstance(origin, str) else "external")
    return SessionInfo(source, f"codex:{native_id}", title.split("\n", 1)[0] or "Untitled session",
                       _text(thread.get("cwd")), native_id, provider="codex",
                       model_provider=_text(thread.get("modelProvider"))[:64],
                       state=state, detail=detail, archived=archived,
                       created_ms=_time(thread.get("createdAt")),
                       last_activity_ms=_time(thread.get("updatedAt")))


def transcript_from_thread(thread: dict) -> Transcript:
    """Convert known protocol items; future item types are skipped safely."""
    transcript = Transcript(model=_text(thread.get("model")))
    if thread.get("historyMode") == "paginated":
        raise ValueError("Paginated Codex history needs a supported pagination reader")
    turns = thread.get("turns")
    if not isinstance(turns, list):
        raise ValueError("Codex did not return readable turn history")
    seen = set()
    for turn in turns:
        if not isinstance(turn, dict) or not isinstance(turn.get("items"), list):
            transcript.unreadable_lines += 1
            continue
        if turn.get("itemsView") in ("notLoaded", "summary"):
            raise ValueError("Codex returned incomplete turn history")
        transcript.turns += 1
        first_message = len(transcript.messages)
        timestamp = _timestamp(turn.get("startedAt"))
        for item in turn["items"]:
            if not isinstance(item, dict):
                transcript.unreadable_lines += 1
                continue
            item_id = _text(item.get("id"))
            key = f'{_text(turn.get("id"))}:{item_id}' if item_id else ""
            if key and key in seen:
                continue
            if key:
                seen.add(key)
            kind, text = item.get("type"), ""
            if kind in ("agentMessage", "plan"):
                text = _text(item.get("text"))
                message_kind = ASSISTANT if kind == "agentMessage" else PLAN
            elif kind == 'collabAgentToolCall':
                if item.get('tool') == 'spawnAgent':
                    children = item.get('receiverThreadIds')
                    for child in children if isinstance(children, list) else ():
                        if isinstance(child, str) and child:
                            transcript.agents.append(AgentCall(tool_id=item_id, agent_id=child,
                                prompt=_text(item.get('prompt')), turn=transcript.turns, timestamp=timestamp))
                text, message_kind = 'Subagent: ' + _text(item.get('tool')), TOOL
            elif kind == "reasoning":
                summary = item.get('summary')
                # Only readable content supplied by the provider, never encrypted content.
                text = '\n\n'.join(part for part in summary if isinstance(part, str)) if isinstance(summary, list) else ''
                message_kind = THINKING
            elif kind == "userMessage":
                content = item.get("content")
                if not isinstance(content, list):
                    transcript.unreadable_lines += 1
                    continue
                pieces = []
                for part in content:
                    if not isinstance(part, dict):
                        continue
                    if part.get("type") == "text":
                        pieces.append(_text(part.get("text")))
                    elif part.get("type") in ("image", "localImage"):
                        pieces.append("[Image]")
                    elif part.get("type") in ("skill", "mention"):
                        pieces.append(_text(part.get("name")) or _text(part.get("path")))
                text, message_kind = "\n".join(pieces), USER
            elif kind == "commandExecution":
                text = _text(item.get("command"))
                message_kind = TOOL
            elif kind == "fileChange":
                changes = item.get("changes")
                if not isinstance(changes, list):
                    transcript.unreadable_lines += 1
                    continue
                text = "\n".join(_text(c.get("path")) + "\n" + _text(c.get("diff"))
                                 for c in changes if isinstance(c, dict))
                transcript.edits.extend(_file_edits(item, transcript.turns))
                message_kind = TOOL
            elif kind == "mcpToolCall":
                text = f'{_text(item.get("server"))}: {_text(item.get("tool"))}'
                message_kind = TOOL
            else:
                continue
            if text:
                transcript.messages.append(ChatMessage(message_kind, text, timestamp, key,
                                                       assistant_name="Codex"))
            if kind == "commandExecution" and _text(item.get("aggregatedOutput")):
                transcript.messages.append(ChatMessage(TOOL_RESULT, item["aggregatedOutput"],
                                                       timestamp, key + ":output"))
            if kind == "mcpToolCall":
                result = item.get("result")
                content = result.get("content") if isinstance(result, dict) else None
                if isinstance(content, list):
                    output = "\n".join(_text(part.get("text")) for part in content
                                       if isinstance(part, dict) and part.get("type") == "text")
                    if output:
                        transcript.messages.append(ChatMessage(TOOL_RESULT, output, timestamp,
                                                               key + ":output"))
                error = item.get("error")
                if isinstance(error, dict) and _text(error.get("message")):
                    transcript.messages.append(ChatMessage(ERROR, error["message"], timestamp,
                                                           key + ":error"))
        error = turn.get("error")
        if isinstance(error, dict) and _text(error.get("message")):
            transcript.messages.append(ChatMessage(ERROR, error["message"], timestamp,
                                                   _text(turn.get("id")) + ":error"))
        # Every item, tool output and error belongs to the same 1-based turn
        # used by saved task snapshots and the Lists message scope (#318).
        for message in transcript.messages[first_message:]:
            message.turn = transcript.turns
        transcript.turn_ms = _turn_ms(turn)
    return transcript


# A sentinel the runtime returns for a chat it created that has no turn yet.
EMPTY_HISTORY = object()


class CodexReader:
    def __init__(self, connection: RpcConnection, native_id: str, *, route=None, plan_store=None, live_state=None):
        self.connection, self.native_id = connection, native_id
        # route(native_id) -> EMPTY_HISTORY, an owner connection, or None for
        # the reconnecting discovery connection. Asked on every refresh, since
        # the open chat keeps its reader while the runtime's state changes.
        self._plan_store = plan_store
        self._live_state = live_state
        self._live_keys = set()
        self._live_base = None
        self._turn_ids = []
        self.last_turn_status = ''
        self._route = route
        self._discovery = connection
        self.transcript = Transcript()
        self._history_stamp = None
        self._history_checked = 0.0
        self._failed_stamp = None

    def _pages(self, method, **options):
        cursor, seen = None, set()
        for _ in range(10000):
            params = {"threadId": self.native_id, "sortDirection": "asc", "limit": 100,
                      **options}
            if cursor is not None:
                params["cursor"] = cursor
            page = self.connection.request(method, params)
            if not isinstance(page, dict) or not isinstance(page.get("data"), list):
                raise ValueError("Incomplete Codex history page")
            yield from page["data"]
            cursor = page.get("nextCursor")
            if cursor is None:
                return
            if not isinstance(cursor, str) or not cursor or cursor in seen:
                raise ValueError("Invalid Codex history cursor")
            seen.add(cursor)
        raise ValueError("Codex history page limit exceeded")

    def _paginated_thread(self, thread):
        # A legacy store has bounded pages of whole turns, and answers
        # thread/items/list with "not supported yet". Whole turns hold commands'
        # output and diffs, and a page too big for the connection closes it for
        # every read sharing it, so these pages are small.
        if thread.get("historyMode") == "legacy":
            turns = list(self._pages("thread/turns/list", itemsView="full", limit=10))
            return {**thread, "turns": turns}
        # Official generated protocol: turns supply metadata, item entries
        # carry turnId; item cursors can split a turn across any page boundary.
        turns = {}
        for turn in self._pages("thread/turns/list", itemsView="notLoaded"):
            if not isinstance(turn, dict) or not isinstance(turn.get("id"), str) or not turn["id"]:
                raise ValueError("Invalid Codex turn history")
            if turn["id"] not in turns:
                turns[turn["id"]] = {**turn, "items": [], "itemsView": "full"}
        seen = set()
        for entry in self._pages("thread/items/list"):
            if not isinstance(entry, dict) or entry.get("turnId") not in turns:
                raise ValueError("Invalid Codex item history")
            item = entry.get("item")
            if not isinstance(item, dict) or not isinstance(item.get("id"), str) or not item["id"]:
                raise ValueError("Invalid Codex item history")
            key = (entry["turnId"], item["id"])
            if key not in seen:
                turns[entry["turnId"]]["items"].append(item)
                seen.add(key)
        return {**thread, "historyMode": "legacy", "turns": list(turns.values())}

    def refresh(self) -> bool:
        try:
            before = list(self.transcript.messages)
            if self._live_base is not None:
                self.transcript.messages = self._live_base
            self._live_base = None
            self._live_keys.clear()
            changed = self._refresh()
            if self._live_state is not None:
                state = self._live_state(self.native_id)
                self._live_base = list(self.transcript.messages)
                self.transcript.messages = list(self.transcript.messages)
                positions = {m.key: i for i, m in enumerate(self.transcript.messages)}
                turn = self._turn_ids.index(state.turn_id) + 1 if state.turn_id in self._turn_ids else len(self._turn_ids) + 1
                for identity, text in getattr(state, 'reasoning', ()):
                    key = state.turn_id + ':' + identity
                    if text and (key not in positions or getattr(state, 'outcome', '') == 'inProgress'):
                        message = ChatMessage(THINKING, text, key=key, turn=turn, assistant_name='Codex')
                        if key in positions:
                            message.timestamp = self.transcript.messages[positions[key]].timestamp
                            self.transcript.messages[positions[key]] = message
                        else:
                            self.transcript.messages.append(message)
            return changed or before != self.transcript.messages
        except Exception:
            # This reader is also used by Find, export and Properties. Never
            # let backend details or private payloads enter their error text.
            raise ValueError("Couldn't load this Codex chat. Try again, or open it in Codex to read it.") from None

    def _restore_tasks(self, history):
        if self._plan_store is None:
            return
        turn_id, tasks = self._plan_store.load(self.native_id)
        if turn_id in self._turn_ids:
            position = self._turn_ids.index(turn_id) + 1
            for task in tasks:
                task.turn = task.changed_turn = position
            history.tasks = list(tasks)
        else:
            history.tasks = []

    def _refresh(self) -> bool:
        # Codex saves a new thread only at its first turn, so until then only
        # the process that created it knows it. Only positive lifecycle
        # knowledge from the runtime allows an empty history here.
        route = self._route(self.native_id) if self._route is not None else None
        if route is EMPTY_HISTORY:
            return False
        connection = route or self._discovery
        if connection is not self.connection:
            # Another process's stamps and failures say nothing about this one.
            self.connection = connection
            self._history_stamp = self._failed_stamp = None
            self._history_checked = 0.0
        response = self.connection.request("thread/read", {"threadId": self.native_id,
                                                         "includeTurns": False})
        thread = response.get("thread")
        if not isinstance(thread, dict) or thread.get("id") != self.native_id:
            raise ValueError("Codex returned a different or missing thread")
        stamp = (thread.get("updatedAt"), thread.get("status"))
        if (self._history_stamp == stamp and self._history_checked
                and time.monotonic() - self._history_checked < 30):
            before = self.transcript.tasks
            self._restore_tasks(self.transcript)
            scrub_history(self.transcript)
            return before != self.transcript.tasks
        if self._failed_stamp == stamp:
            raise ValueError("History unavailable until the chat changes")
        # Legacy threads can be enormous too. Never ask for an unbounded inline
        # transcript: both history modes use the official bounded page APIs.
        try:
            thread = self._paginated_thread(thread)
            history = transcript_from_thread(thread)
            self._turn_ids = [turn["id"] for turn in thread["turns"]]
            self.last_turn_status = thread["turns"][-1].get("status", "") if thread["turns"] else ""
            self._restore_tasks(history)
            scrub_history(history)
        except Exception:
            self._failed_stamp = stamp
            raise
        self._failed_stamp = None
        changed = history != self.transcript
        self.transcript = history
        self._history_stamp = stamp
        self._history_checked = time.monotonic()
        return changed


def scrub_history(history):
    """Redact display text only; protocol replies and executable paths stay exact."""
    from ..billing import scrub
    for entry in (*history.messages, *history.commands, *history.tasks, *history.agents):
        for name in ('text', 'detail', 'command', 'description', 'output', 'prompt', 'report', 'subject', 'active_form'):
            value = getattr(entry, name, None)
            if isinstance(value, str):
                setattr(entry, name, scrub(value))
    for edit in history.edits:
        for hunk in edit.hunks:
            hunk.lines = [scrub(line) for line in hunk.lines]


class CodexChildReader(CodexReader):
    def __init__(self, connection, native_id, name, giver):
        super().__init__(connection, native_id)
        self.name, self.giver = name, giver

    def refresh(self):
        from dataclasses import replace
        changed = super().refresh()
        self.transcript.messages = [replace(m, assistant_name=self.name,
            speaker=self.giver if m.kind == USER else m.speaker) for m in self.transcript.messages]
        return changed


class CodexSubagentTracker:
    """Read child threads through app-server; discovery grants no ownership."""
    def __init__(self, parent_reader):
        self.parent_reader = parent_reader
        self._rows = []
        self._readers = {}
        self._parents = {}

    def refresh(self):
        from dataclasses import replace
        from ..subagents import Subagent, RUNNING, DONE, FAILED, STOPPED
        root = self.parent_reader.native_id
        connection = self.parent_reader.connection
        calls = {call.agent_id: call for call in self.parent_reader.transcript.agents}
        pending, seen, found = [(root, 0, '')], {root}, []
        while pending and len(seen) < 256:
            parent, inherited_turn, parent_name = pending.pop(0)
            for archived in (False, True):
                cursor, cursors = None, set()
                for _ in range(100):
                    # Every model provider's (#644): a chat made before the
                    # provider changed keeps its subagents.
                    params = {'parentThreadId': parent, 'limit': 100, 'archived': archived, 'modelProviders': [],
                              'sourceKinds': ['subAgentThreadSpawn', 'subAgentReview', 'subAgentOther']}
                    if cursor:
                        params['cursor'] = cursor
                    page = connection.request('thread/list', params)
                    if not isinstance(page.get('data'), list):
                        raise ValueError('Codex did not return child threads')
                    for row in page['data']:
                        if not isinstance(row, dict) or row.get('parentThreadId') != parent:
                            continue
                        identity = row.get('id')
                        if not isinstance(identity, str) or not identity or identity in seen:
                            continue
                        seen.add(identity)
                        if len(seen) > 256:
                            break
                        self._parents[identity] = parent
                        reader = self._readers.get(identity)
                        if reader is None or reader.connection is not connection:
                            reader = self._readers[identity] = CodexReader(connection, identity)
                        read_problem = False
                        try:
                            reader.refresh()
                        except (ValueError, OSError, RuntimeError):
                            read_problem = True
                        transcript = reader.transcript
                        call = calls.get(identity)
                        turn = call.turn if call else inherited_turn
                        name = _text(row.get('agentRole')) or _text(row.get('agentNickname')) or 'Codex subagent'
                        status = row.get('status', {}).get('type') if isinstance(row.get('status'), dict) else None
                        state = (RUNNING if status == 'active' else FAILED if status == 'systemError' else
                                 {'completed': DONE, 'failed': FAILED, 'interrupted': STOPPED}.get(reader.last_turn_status, 'unknown'))
                        if read_problem:
                            state = 'unknown'
                        note = ('This child conversation could not be refreshed; showing the last readable history.'
                                if read_problem else 'Codex has not reported its current running state.' if state == 'unknown' else '')
                        messages = transcript.messages
                        prompt = next((m.text for m in messages if m.kind == USER), _text(row.get('preview')))
                        report = next((m.text for m in reversed(messages) if m.kind == ASSISTANT), '')
                        sub = Subagent(identity, agent_type=name, prompt=call.prompt if call and call.prompt else prompt,
                            status=state, note=note, started=_timestamp(row.get('createdAt')),
                            finished=_timestamp(row.get('updatedAt')) if state in (DONE, FAILED, STOPPED) else '',
                            messages=len(messages), tool_calls=sum(m.kind == TOOL for m in messages), report=report,
                            edits=[replace(e, by=name, turn=turn) for e in transcript.edits], turn=turn,
                            started_by=parent_name, native_id=identity, provider='codex')
                        found.append(sub)
                        pending.append((identity, turn, name))
                    cursor = page.get('nextCursor')
                    if cursor is None:
                        break
                    if not isinstance(cursor, str) or not cursor or cursor in cursors:
                        raise ValueError('Invalid Codex child cursor')
                    cursors.add(cursor)
        self._rows = found
        self._readers = {k: v for k, v in self._readers.items() if k in seen}

    def subagents(self, parent, live):
        return self._rows

    def open_conversation(self, sub):
        if sub.native_id not in self._readers:
            raise ValueError('This child thread is no longer listed')
        # Separate reader: the dialog and summary refresh run on different workers.
        return CodexChildReader(self.parent_reader.connection, sub.native_id, sub.name, sub.started_by or 'Codex')


class CodexProvider:
    provider_id = "codex"
    LAST_READ_BUDGET = 8
    MAX_LAST_MESSAGES = 256
    LAST_MESSAGE_SECONDS = 30

    def __init__(self, connection: RpcConnection | None = None, *, executable=None,
                 execution=False, on_update=lambda state: None, runtime=None, session_tools=False):
        self.connection = (connection if connection is not None
                           else ManagedCodexConnection(executable))
        from .codex_tools import CodexToolLogins
        self._tool_logins = CodexToolLogins(executable) if self.provider_id == 'codex' else None
        self._last_messages = OrderedDict()
        self._last_lock = threading.Lock()
        self._last_cursor = 0
        self._last_generation = 0
        self._last_closed = False
        self.runtime = runtime
        if execution and runtime is None:
            from .codex_runtime import CodexChatRuntime
            self.runtime = CodexChatRuntime(on_update, executable=executable, session_tools=session_tools)

    def session_tool_owner(self, caller):
        return self.runtime.session_tool_owner(caller) if self.runtime else None

    def saved_rule_count(self, cwd):
        """Worker-only inventory; never creates or resumes a chat."""
        from .codex_rpc import verify_codex_rule_layers
        result = self.connection.request('config/read', {'cwd': cwd, 'includeLayers': True})
        return verify_codex_rule_layers(result)

    def saved_rules(self, cwd):
        """Worker-only: the rules in Codex's saved rule files, read only (#307),
        as ``codex_saved_rules.describe`` takes them. One scan of the folders,
        so the list can't claim nothing is allowed when they weren't read."""
        from .. import codex_saved_rules, platform_paths
        result = self.connection.request('config/read', {'cwd': cwd, 'includeLayers': True})
        layers = result.get('layers') if isinstance(result, dict) else None
        files, blocked = platform_paths.codex_saved_rule_files(layers)
        if files is None:
            return [], [], 0, codex_saved_rules.UNCHECKED
        problem = codex_saved_rules.project_rules(blocked) if blocked else ''
        return (*codex_saved_rules.rules_in(files), problem)

    def model_choices(self):
        """Worker-only discovery; never creates or resumes an owned chat."""
        return read_picker_models(self.connection)

    def close(self):
        with self._last_lock:
            self._last_closed = True
        self.forget_last_messages()
        failures = []
        for owner in (self.connection, self.runtime, self._tool_logins):
            close = getattr(owner, "close", None)
            if close is not None:
                try:
                    close()
                except Exception:
                    failures.append(True)
        if failures:
            raise ValueError("Codex cleanup failed")

    def forget_last_messages(self):
        with self._last_lock:
            self._last_messages.clear()
            self._last_cursor = 0
            self._last_generation += 1

    def cached_last_messages(self, sessions):
        """Keep known display lines during an outage without making RPC calls."""
        with self._last_lock:
            if self._last_closed:
                return
            cache = dict(self._last_messages)
        for info in sessions:
            self._check(info)
            self._from_cache(info, cache.get(info.identity))

    @staticmethod
    def _from_cache(info, cached):
        """A row's Last message and latest reply (Express, #737) from what's
        remembered for it, or nothing if it's been active since. A read
        newer than the row counts too: discovery can hand out the previous
        snapshot while a job reads on, and a newer read is never older text
        (a working chat would otherwise drop out of Express for a pass)."""
        fresh = cached and cached[0] >= info.last_activity_ms
        info.last_message = cached[2] if fresh else ""
        info.last_reply = cached[4] if fresh else ""

    def fill_last_messages(self, sessions):
        """Warm the optional column fairly, without reading every history at once.

        Cache only a short display line, not private full transcripts. Activity
        changes invalidate it immediately; unchanged rows are periodically
        refreshed. Round-robin budgeting prevents a large catalog starving old
        rows. A read failure stops this pass rather than spawning reconnects for
        every remaining history (#184) (#171).

        Which first (#737): chats with no line to show (never read, pushed out
        of the cache, or active since a read that worked), newest activity
        first, take up to ``LAST_READ_BUDGET - 1`` reads, so a new or working
        chat has its line by the next pass. The rest of the budget, always at
        least one read, goes to the round-robin, which alone moves the cursor:
        however many chats are busy, every chat is still read in turn. A chat
        whose last read failed goes after those, and only once
        ``LAST_MESSAGE_SECONDS`` have passed, so it can't end every pass first
        and a passing failure costs half a minute, not a whole round.

        The cache keeps the newest chats: before reading, its entries are put
        in the order of their chats' activity, so the ones pushed out past
        ``MAX_LAST_MESSAGES`` are the oldest chats', not the newest ones read
        least lately (they'd drop out of Express for a pass).
        """
        rows = list(sessions)
        now = time.monotonic()
        with self._last_lock:
            if self._last_closed:
                return
            for info in sorted(rows, key=lambda s: s.last_activity_ms):
                if info.identity in self._last_messages:
                    self._last_messages.move_to_end(info.identity)
            cache = dict(self._last_messages)
            start = self._last_cursor % len(rows) if rows else 0
            generation = self._last_generation
        for info in rows:
            self._check(info)
            self._from_cache(info, cache.get(info.identity))
        reads = 0
        turn = [(start + offset) % len(rows) for offset in range(len(rows))]
        def no_line_yet(i):
            """0: read first; 1: a failed read, due again after a backoff,
            after those; None: not first."""
            cached = cache.get(rows[i].identity)
            if cached is None:
                return 0
            if cached[0] == rows[i].last_activity_ms:
                return None
            if not cached[3]:
                return 0
            return 1 if now - cached[1] >= self.LAST_MESSAGE_SECONDS else None
        due = [(no_line_yet(i), -rows[i].last_activity_ms, i) for i in range(len(rows))]
        first = [i for rank, _, i in sorted(d for d in due if d[0] is not None)]
        first = first[:max(self.LAST_READ_BUDGET - 1, 0)]
        moved = set(first)
        for index in first + [i for i in turn if i not in moved]:
            info = rows[index]
            cached = cache.get(info.identity)
            if (cached and cached[0] == info.last_activity_ms
                    and (cached[3] or now - cached[1] < self.LAST_MESSAGE_SECONDS)):
                continue
            failed = False
            try:
                reader = self.open_reader(info)
                reader.refresh()
                message = next((m for m in reversed(reader.transcript.messages)
                                if m.kind in (USER, ASSISTANT) and m.text.strip()), None)
                if message is not None:
                    # A long message sent as a file reads as written (#625).
                    message = codex_long_messages.expand_messages([message])[0]
                line = last_message_line(message.label, message.text) if message else ""
                # Express's latest reply (#737): one plain line, not the
                # history; never your own message.
                reply = next((m for m in reversed(reader.transcript.messages)
                              if m.kind in REPLY_KINDS and m.text.strip()), None)
                reply_text = reply_line(reply.text) if reply is not None else ""
            except Exception:  # noqa: BLE001 - optional history cannot erase the catalog
                line, reply_text, failed = "", "", True
            with self._last_lock:
                if self._last_closed or generation != self._last_generation:
                    return  # a hidden column/closed owner cannot regain old reads
                info.last_message, info.last_reply = line, reply_text
                self._last_messages[info.identity] = (info.last_activity_ms, now, line, failed,
                                                      reply_text)
                self._last_messages.move_to_end(info.identity)
                while len(self._last_messages) > self.MAX_LAST_MESSAGES:
                    self._last_messages.popitem(last=False)
                if index not in moved:
                    self._last_cursor = index + 1
            reads += 1
            if failed or reads >= self.LAST_READ_BUDGET:
                break

    def collect(self) -> Snapshot:
        sessions, ids = [], set()
        for archived in (False, True):
            # Every model provider's chats (#644): left out, Codex lists only
            # the provider it's set to now (codex-rs thread_processor.rs), so
            # chats made in Codex before a switch dropped out of the list
            # (ours stayed, merged back by SessionController._merge_owned).
            for data in thread_list_pages(self.connection, archived, sortKey="updated_at",
                                          modelProviders=[]):
                for thread in data:
                    if not isinstance(thread, dict):
                        raise ValueError("Codex returned invalid thread metadata")
                    if thread.get("parentThreadId"):
                        continue
                    info = session_from_thread(thread, archived)
                    if info.identity not in ids:
                        ids.add(info.identity)
                        sessions.append(info)
        if self.runtime is not None:
            for info in sessions:
                if self.runtime.known(info.cli_session_id):
                    state = self.runtime.snapshot(info.cli_session_id)
                    info.state = state.state
                    if getattr(state, 'problem', ''):
                        info.detail = state.problem
        return Snapshot(sessions=sessions)

    def _check(self, session):
        if session.provider != self.provider_id or not session.cli_session_id:
            raise ValueError("Not a Codex session")

    def capabilities(self, session):
        from .base import SessionCapabilities

        self._check(session)
        # Persisted ownership alone cannot send: runtime proofs and fresh
        # subscription/configuration/concurrency gates remain at execution.
        enabled = self.runtime is not None
        return SessionCapabilities(usage=True, changes=True, send=enabled and session.is_own, fork=enabled,
                                   delete=enabled and session.is_own,
                                   approvals=enabled and session.is_own,
                                   steer=enabled and session.is_own, attachments=enabled and session.is_own,
                                   options=enabled and session.is_own, chat_options=enabled and session.is_own, branch=enabled, aside=enabled)

    def check_plan(self):
        from .codex_usage import check_plan
        return check_plan(self.connection)

    def usage_lines(self, session):
        self._check(session)
        state = (self.runtime.snapshot(session.cli_session_id) if self.runtime is not None
                 and self.runtime.known(session.cli_session_id) else None)
        tokens = state.token_usage if state is not None else None
        lines = context_lines(tokens)
        if state is not None and (state.problem or state.state == STATUS_UNAVAILABLE) and tokens is not None:
            lines.append('Last reported usage before the connection became unavailable; it may be out of date.')
        return lines + read_usage(self.connection)

    def usage_warnings(self, session):
        self._check(session)
        return read_warnings(self.connection)

    def can_create(self):
        return self.runtime is not None

    def create_owned(self, cwd, title, *, model=None, effort=None, sandbox=None, approval_policy=None, approvals_reviewer=None, instructions=None, extra_roots=()):
        options = {key: value for key, value in (('sandbox', sandbox), ('approval_policy', approval_policy))
                   if value is not None}
        if approvals_reviewer is not None:
            options['approvals_reviewer'] = approvals_reviewer
        return self.runtime.create(cwd, title, model=model, effort=effort, instructions=instructions, extra_roots=extra_roots, **options)

    def fork_owned(self, source, title, *, model=None, effort=None, sandbox=None, approval_policy=None, approvals_reviewer=None, instructions=None, extra_roots=()):
        options = {key: value for key, value in (('sandbox', sandbox), ('approval_policy', approval_policy))
                   if value is not None}
        if approvals_reviewer is not None:
            options['approvals_reviewer'] = approvals_reviewer
        return self.runtime.fork(source, title, model=model, effort=effort, instructions=instructions, extra_roots=extra_roots, **options)

    def prepare_policy_owned(self, record, sandbox, approval_policy, approvals_reviewer='user', mode=None):
        """``mode``: Change Permission Mode's grant rows also take a chat out
        of Plan ('default'), as its Plan row puts one in (#596, decision 17)."""
        if mode is None:
            return self.runtime.prepare_policy(record, sandbox, approval_policy, approvals_reviewer)
        return self.runtime.prepare_policy(record, sandbox, approval_policy, approvals_reviewer, collaboration=mode)

    def prepare_chat_options_owned(self, record, instructions, folders):
        return self.runtime.prepare_chat_options(record, instructions, folders)

    def prepare_settings_owned(self, record, model, effort):
        return self.runtime.prepare_settings(record, model, effort)

    def prepare_mode_owned(self, record, mode):
        return self.runtime.prepare_mode(record, mode)

    def feature_owned(self, record, method, arguments=None):
        return self.runtime.feature(record, method, arguments)

    def delete_owned(self, record) -> dict:
        return self.runtime.delete(record)

    def branch(self, source, title, turn_id, before=False, own=None):
        self._check(source)
        if self.runtime is None:
            raise ValueError('Codex execution is unavailable')
        return self.runtime.fork_at(source, title, turn_id, before, own=own)

    def skills(self, session):
        self._check(session)
        result = self.connection.request('skills/list', {'cwds': [session.cwd], 'forceReload': True})
        if not isinstance(result.get('data'), list):
            raise ValueError('Codex did not return a skill inventory')
        skills = []
        from pathlib import Path
        for group in result['data']:
            if not isinstance(group, dict) or group.get('cwd') != session.cwd:
                continue
            if not isinstance(group.get('skills'), list):
                raise ValueError('Codex did not return a skill inventory')
            for skill in group['skills'][:1000]:
                if (isinstance(skill, dict) and skill.get('enabled') is True
                        and isinstance(skill.get('name'), str) and skill['name'].strip()
                        and isinstance(skill.get('path'), str) and Path(skill['path']).is_absolute()
                        and Path(skill['path']).is_file()):
                    skills.append({'name': skill['name'], 'path': skill['path'],
                                   'description': str(skill.get('description') or '')[:2000]})
        return skills

    def connected_tools(self, session, selected=None, apps=(), refresh=False):
        """``refresh``: fetch ChatGPT's app catalog again, which takes most of
        a minute; only Connected Tools' Refresh button asks (#729). Reconnect
        and the reads after a copy or a sign-in take what Codex has."""
        self._check(session)
        from .codex_features import CodexFeatureError
        from .codex_tools import inventory, app_inventory, apps_unavailable
        from .codex_rpc import CodexRpcError, CodexRequestTimeout
        connection, allowed = self.connection, tuple(selected or ())
        optional = False
        if session.is_own and self.runtime is not None:
            try:
                connection, allowed = self.runtime.tools_context(session.cli_session_id)
                apps = self.runtime.selected_apps(session.cli_session_id)
            except CodexFeatureError:
                if selected is None:
                    raise
                optional = True
        rows = inventory(connection, session, allowed, read_only=not session.is_own, status_optional=optional)
        try:
            rows.extend(app_inventory(self.connection, session, apps, read_only=not session.is_own,
                                     refresh=refresh))
        except CodexRpcError as exc:
            # An unavailable inventory is information, never a selectable server.
            # Keep server-provided messages out of the UI.
            reason = ('Codex timed out while listing apps.' if isinstance(exc, CodexRequestTimeout)
                      else 'This Codex version does not support listing apps.' if getattr(exc, 'unknown_method', False)
                      else 'Codex could not list apps.')
            rows.append(apps_unavailable(reason))
        return rows

    def connected_tool_action(self, session, name, action, login_id=None):
        self._check(session)
        if self.provider_id != 'codex':
            raise ValueError('Connected tools are not available for this provider.')
        if action == 'login':
            return self._tool_logins.start(session.cwd, name)
        if action == 'cancel_login':
            return self._tool_logins.cancel(session.cwd, name, login_id)
        if action == 'login_status':
            return self._tool_logins.result(session.cwd, name, login_id)
        if action != 'reconnect':
            raise ValueError('Unknown connected tool action')
        # Reconnect's refusals are the app's own words, each with a next step
        # (#729's acceptance test): "Codex could not reconnect this tool"
        # alone left nothing to do.
        from .codex_rpc import (CodexConnectionFailure, CodexReconnectRefused, CodexRequestTimeout,
                                CodexRpcError)
        if not session.is_own:
            raise CodexReconnectRefused('not_own')
        if self.runtime is None:
            raise CodexReconnectRefused('failed')
        connection, allowed = self.runtime.tools_context(session.cli_session_id)
        if name not in allowed:
            raise CodexReconnectRefused('not_enabled')
        try:
            connection.request('config/mcpServer/reload', {})
        except CodexConnectionFailure:
            raise  # its own words already say what to do (Stop reconnects)
        except CodexRequestTimeout:
            raise CodexReconnectRefused('timeout') from None
        except CodexRpcError:
            raise CodexReconnectRefused('failed') from None
        return self.connected_tools(session)

    def copy_with_tools(self, source, title, names, apps=(), own=None):
        self._check(source)
        if self.runtime is None or not source.is_own:
            raise ValueError('Open a Codex chat started here first')
        return self.runtime.copy_with_tools(source, title, names, apps, own=own)

    def finish_policy_owned(self, record, change, saved):
        if record.cli_session_id != change.proof.native_id:
            raise ValueError('Codex permission change belongs to another chat')
        return self.runtime.finish_policy(change, saved)

    def reopen_owned(self, record):
        return self.runtime.reopen(record)

    def recover_owned(self, record):
        return self.runtime.recover(record)

    def prepare_owned(self, record):
        return self.runtime.prepare(record)

    def send_owned(self, record, text):
        return self.runtime.send(record, text)

    def stop_owned(self, record):
        return self.runtime.stop(record)

    def steer_owned(self, record, text):
        return self.runtime.steer(record, text)

    def take_queued_owned(self, record, index, expected):
        return self.runtime.take_queued(record, index, expected)

    def steer_queued_owned(self, record, index, text):
        return self.runtime.steer(record, text, index=index)

    def answer_owned(self, record, request, result):
        return self.runtime.answer(record, request, result)

    def chat_rule_candidate_owned(self, record, request):
        return self.runtime.chat_rule_candidate(record, request)

    def allow_for_chat_owned(self, record, request):
        return self.runtime.allow_for_chat(record, request)

    def chat_rules_owned(self, record):
        return self.runtime.chat_rules(record)

    def review_history_owned(self, record):
        return self.runtime.review_store.load(record.cli_session_id)

    def remove_chat_rule_owned(self, record, rule_id):
        return self.runtime.remove_chat_rule(record, rule_id)

    def owned_ready(self, record):
        return self.runtime is not None and self.runtime.ready(record)

    def has_history(self, session) -> bool:
        self._check(session)
        return True  # availability is verified by the background thread/read

    def open_reader(self, session) -> CodexReader:
        self._check(session)
        route = self.runtime.history_route if session.is_own and self.runtime is not None else None
        from ..provider_storage import CodexPlanStore
        return CodexReader(self.connection, session.cli_session_id, route=route,
                           plan_store=CodexPlanStore() if session.is_own else None,
                           live_state=self.runtime.snapshot if route is not None else None)

    def last_reply(self, session) -> str:
        reader = self.open_reader(session)
        reader.refresh()
        reply = reader.transcript.last_reply()
        return reply.text if reply else ""
