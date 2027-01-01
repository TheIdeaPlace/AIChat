"""Turn a Claude Code transcript (``<session>.jsonl``) into a readable chat.

The transcript format is internal to Claude Code and changes between
versions (https://code.claude.com/docs/en/sessions), so this module is the one
place that knows it, and it is written to survive change:

* **Unknown record types are skipped silently.** There are many (attachment,
  custom-title, pr-link, queue-operation, mode, ...) and new ones appear; none
  of them is conversation.
* **A line that will not parse, or a user/assistant record shaped in a way we
  do not expect, is counted, never raised.** The UI says "couldn't read N
  lines" instead of crashing.
* ``message.content`` may be a plain string or a list of blocks; both work.

What the chat shows, and why:

* ``You`` and ``Claude`` text. Assistant replies are written one content block
  per record, so records sharing a ``message.id`` are merged back into one
  message.
* Question cards (``AskUserQuestion``) and their answers, permission denials,
  plans (``ExitPlanMode``), API errors and interruptions are shown, because
  they explain where the conversation went.
* Tool calls, tool results, thinking, meta/context records, compaction
  summaries and harness events (``<task-notification>`` and friends) are
  "activity": hidden unless the reader turns on Show Tool Activity.
* Sidechain (subagent) records are left out; they live in their own files,
  which ``subagents.py`` reads with ``TranscriptParser(sidechain=True)``
  (#468). The parent's Agent calls, their results and the notifications
  that say a background one ended are kept as ``Transcript.agents``.
* Messages from other Claude sessions (``SendMessage``), on this computer or
  another one through Remote Control, are shown as from that session (#123),
  not as something you typed. One that arrives while Claude is working is an
  ``attachment`` record (``queued_command`` with ``origin.kind == "peer"``);
  one that starts a turn is a user record with a top-level ``origin`` of
  that kind, ``isMeta`` and a line of Claude Code's before the
  ``<cross-session-message from="..." from-name="...">`` wrapper (Claude
  Code 2.1.333), or, from older versions, a plain user message that starts
  with the wrapper.

No wx imports: everything here is testable on its own.
"""
from __future__ import annotations

import html
import json
import os
import re
import threading
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Dict, Iterable, List, Optional, Set, Tuple

from .tasklist import TaskStep, TASK_PENDING, TASK_IN_PROGRESS, TASK_COMPLETED, TASK_STATUSES

from .changes import EDIT_TOOLS, FileEdit, edit_from_tool

# Message kinds. The label is what a screen reader hears first on each line.
USER = "user"
ASSISTANT = "assistant"
QUESTION = "question"
ANSWER = "answer"
DENIED = "denied"
PLAN = "plan"
ERROR = "error"
INTERRUPTED = "interrupted"
TOOL = "tool"
#: A message from another Claude session (#123). ``ChatMessage.sender`` names it.
PEER = "peer"
#: Not from the transcript: a message of yours waiting for the turn to end
#: (#50), shown at the end of the messages list.
QUEUED = "queued"
#: Not from the transcript either: a message you steered into the running
#: turn (#238, #239), shown at the end of the messages list until the chat's
#: own history has it. ``ChatMessage.sender`` says where it is.
STEERING = "steering"
PERMISSION_NOTICE = "permission_notice"
TAIL_KINDS = frozenset({QUEUED, STEERING, PERMISSION_NOTICE})
TOOL_RESULT = "tool_result"
CONTEXT = "context"
EVENT = "event"
COMPACTION = "compaction"
COMMAND_OUTPUT = "command_output"
COMMAND_ERROR = "command_error"
#: What counts as a chat's latest reply: anything from the AI's side, never
#: your own message (``Transcript.last_reply``, and Express's Last reply,
#: #737, so the row and its whole text agree).
REPLY_KINDS = (ASSISTANT, QUESTION, PLAN, ERROR, COMMAND_OUTPUT, COMMAND_ERROR)
#: An agent conversation's own line (#248): the relay passing a reply on, the
#: setup it sent, or why it stopped. Never from a transcript.
RELAY = "relay"
#: Continue Here's carried-over history in a Copilot copy (#352, #423): one
#: short row ahead of your first message, the history itself as its
#: ``detail`` (Enter reads it). Copilot records it in your message's text.
CARRIED = "carried"
#: Claude's thinking before it answers (#468): only the blocks that carry
#: text (most are signed and empty). Activity: hidden unless Show Tool
#: Activity is on, never spoken live, never a reply.
THINKING = "thinking"
#: The row a topic starts with, in a chat with several (#780, ``topics``).
#: The Chat Place's own, never in a transcript, and not a message.
TOPIC = "topic"
MAX_COMMAND_OUTPUT = 16_384

LABELS = {
    USER: "You",
    ASSISTANT: "Claude",
    QUESTION: "Claude asked",
    ANSWER: "You answered",
    DENIED: "Permission denied",
    PLAN: "Claude's plan",
    ERROR: "Error",
    INTERRUPTED: "Interrupted",
    TOOL: "Tool",
    PEER: "From another session",
    QUEUED: "Queued",
    STEERING: "Steering",
    PERMISSION_NOTICE: "The Chat Place",
    TOOL_RESULT: "Tool result",
    CONTEXT: "Context",
    EVENT: "Event",
    COMPACTION: "Context",
    COMMAND_OUTPUT: "Claude Code",
    COMMAND_ERROR: "Claude Code error",
    RELAY: "Relay",
    CARRIED: "Earlier conversation",
    THINKING: "Claude, thinking",
    TOPIC: "Topic",
}

#: Kinds hidden unless "show tool activity" is on.
ACTIVITY_KINDS = frozenset({TOOL, TOOL_RESULT, CONTEXT, EVENT, THINKING})


@dataclass
class ChatMessage:
    kind: str
    text: str
    timestamp: str = ""
    key: str = ""  # stable identity (record uuid, or message id for merged replies)
    #: For PEER messages: the session it came from, as that session named itself.
    sender: str = ""
    #: Backend's spoken assistant name; Claude stays the default for legacy
    #: transcripts. Keep it on the message for export and cross-session Find.
    assistant_name: str = "Claude"
    #: The turn it belongs to: your message that started it and everything
    #: up to your next one share a number (Transcript.turns). The Lists
    #: dialog's "This message" scope uses it for files, commands and
    #: decisions (#279).
    turn: int = 0
    #: More to read with Read Full Message, Copy, Find and Export, but not in
    #: the messages list's row: an agent conversation's exact setup, or the
    #: exact text a reply was passed on with (#248).
    detail: str = ""
    #: Where it is in Claude Code's record chain (#468): the uuid of the
    #: last transcript record it came from (a reply merged from several
    #: records has the latest), and the ``parentUuid`` of the first, which
    #: for your message is the last record before it. Branch from Here cuts
    #: the history at ``uuid``; Rewind to Here at ``parent_uuid``, and puts
    #: files back to the checkpoint taken at ``uuid``. "" when not known.
    uuid: str = ""
    parent_uuid: str = ""
    #: Who it's from, said in place of the kind's label. In a subagent's
    #: conversation (#468) the words that start it come from Claude, not you.
    speaker: str = ""
    #: A reply on API credits: what it cost, as its last line ("Cost: 19
    #: cents", #692). From The Chat Place's own store, never the transcript.
    cost: str = ""
    #: A reply after which Claude's timers or watches ended with the chat's
    #: process: which ones won't run (#749), said after the reply, before
    #: its cost. From The Chat Place's own store, never the transcript.
    note: str = ""
    #: In a chat with topics (#780): the native id of the one it's in, ""
    #: in any other chat. Branch from Here copies from that session.
    topic: str = ""

    @property
    def whole_without_cost(self) -> str:
        """The text with its detail: what Copy copies. A reply's cost line
        is left out (#692), as a copied reply is pasted elsewhere, often
        into a prompt; so is its note (#749), which isn't Claude's words."""
        return f"{self.text}\n\n{self.detail}" if self.detail else self.text

    @property
    def trailer(self) -> str:
        """What The Chat Place adds after a reply: its note, then its cost."""
        return " ".join(part for part in (self.note, self.cost) if part)

    @property
    def whole(self) -> str:
        """The text with its detail, then a reply's note and cost as its last
        lines: what Enter shows, Export saves and Find searches."""
        parts = [self.whole_without_cost] + [p for p in (self.note, self.cost) if p]
        return "\n\n".join(parts)

    @property
    def label(self) -> str:
        if self.speaker:
            return self.speaker
        if self.kind == PEER and self.sender:
            return f"From {self.sender}"
        if self.kind == STEERING and self.sender:
            return f"Steering, {self.sender}"
        if self.kind == USER and self.sender:
            # In an agent conversation (#248): who your words went to.
            return f"You, to {self.sender}"
        if self.kind == ASSISTANT:
            return self.assistant_name
        if self.kind == THINKING:
            return f"{self.assistant_name}, thinking"
        return LABELS.get(self.kind, self.kind.capitalize())

    @property
    def is_activity(self) -> bool:
        return self.kind in ACTIVITY_KINDS

    def first_line(self, limit: int = 300) -> str:
        for line in self.text.splitlines():
            line = line.strip()
            if line:
                return line if len(line) <= limit else line[: limit - 1] + "…"
        return "(empty)"

    def list_line(self) -> str:
        """One line for the chat list: who spoke, then the first line, and a
        reply's note (#749) and cost (#692) at its end."""
        line = f"{self.label}: {self.first_line()}"
        if not self.trailer:
            return line
        return f"{line}{'' if line.endswith(('.', '!', '?', '…', ':')) else '.'} {self.trailer}"

    def full_text(self) -> str:
        return f"{self.label}:\n{self.whole}"

    def copy_text(self) -> str:
        """What Copy Message puts on the clipboard: ``full_text`` without a
        reply's cost line (#692)."""
        return f"{self.label}:\n{self.whole_without_cost}"


#: The tools whose calls are listed as commands (#279): Claude Code's shell.
COMMAND_TOOLS = frozenset({"Bash", "PowerShell"})


@dataclass
class ToolCommand:
    """A shell command Claude ran (#279): what it said it was doing, the
    command, and its output once the result arrives."""
    command: str
    description: str = ""
    output: str = ""
    failed: bool = False
    finished: bool = False
    turn: int = 0
    timestamp: str = ""
    key: str = ""


#: Claude's task list (#231). TaskCreate and TaskUpdate keep it one task at a
#: time; TodoWrite, the older tool (CLAUDE_CODE_ENABLE_TASKS=0), writes the
#: whole list each time.
TASK_CREATE, TASK_UPDATE, TODO_WRITE = "TaskCreate", "TaskUpdate", "TodoWrite"
_TASK_CREATED = re.compile(r"\bTask #(\w+) created", re.IGNORECASE)

#: The tools that hand work to a subagent (#468): Agent, and Task before it.
AGENT_TOOLS = frozenset({"Agent", "Task"})
#: A background subagent's last call: its final report, as ``message``.
HANDBACK_TOOL = "SubagentHandback"
#: How a subagent call stands, as far as the parent's transcript says.
AGENT_LAUNCHED = "launched"    # running in the background; its result comes later
AGENT_COMPLETED = "completed"
AGENT_FAILED = "failed"
AGENT_STOPPED = "stopped"
#: A ``<task-notification>``'s status, in those words. "killed" is how
#: TaskStop's ending is reported; "stopped" is one that never finished.
_NOTE_STATUSES = {"completed": AGENT_COMPLETED, "failed": AGENT_FAILED,
                  "killed": AGENT_STOPPED, "stopped": AGENT_STOPPED}
_NOTE_FIELD = re.compile(r"<(task-id|tool-use-id|status|result|summary)>(.*?)</\1>", re.DOTALL)
_AGENT_ID = re.compile(r"\bagentId:\s*([A-Za-z0-9_-]+)")
_USAGE_BLOCK = re.compile(r"<usage>.*?</usage>", re.DOTALL)


@dataclass
class AgentCall:
    """Claude handing work to a subagent (#468), as the parent's transcript
    records it: the Agent call's input, then its result, and for one run in
    the background, the ``<task-notification>`` that says it ended."""
    tool_id: str
    agent_type: str = ""
    description: str = ""
    prompt: str = ""
    background: bool = False
    turn: int = 0
    timestamp: str = ""
    #: The subagent's id ("a96659c3fe66a6130"): its file is agent-<id>.jsonl.
    agent_id: str = ""
    status: str = ""
    report: str = ""
    finished_at: str = ""


@dataclass
class AgentNote:
    """What a ``<task-notification>`` or a hand-back said about a subagent
    that ran in the background (#468)."""
    status: str
    report: str = ""
    timestamp: str = ""


@dataclass
class Transcript:
    messages: List[ChatMessage] = field(default_factory=list)
    unreadable_lines: int = 0
    lines_read: int = 0
    #: How full the context was after Claude's latest reply (#19): its input,
    #: cached input and output tokens. 0 until a reply says, and again after
    #: the conversation is compacted.
    context_tokens: int = 0
    #: Input tokens of every reply so far, by where they came from (#978):
    #: read from the cache, written to it, and neither.
    cache_read: int = 0
    cache_written: int = 0
    uncached_input: int = 0
    #: The model of Claude's latest reply ("claude-opus-5-5").
    model: str = ""
    compactions: int = 0
    #: How many messages you've sent: the turn a file change belongs to.
    turns: int = 0
    #: Files Claude changed, in order (#18).
    edits: List[FileEdit] = field(default_factory=list)
    #: Shell commands Claude ran, in order (#279).
    commands: List[ToolCommand] = field(default_factory=list)
    #: The task list, in provider order (#231, #318).
    tasks: List[TaskStep] = field(default_factory=list)
    #: Your messages Claude Code kept a file checkpoint for (#468), by
    #: uuid: the ``messageId`` of each ``file-history-snapshot`` record.
    #: Only those can have their files put back (Rewind to Here).
    checkpoints: Set[str] = field(default_factory=set)
    #: Work Claude handed to subagents, in order (#468).
    agents: List[AgentCall] = field(default_factory=list)
    #: What notifications said of background subagents, by their id.
    agent_notes: Dict[str, AgentNote] = field(default_factory=dict)
    #: The first and latest records' times, as written (ISO 8601).
    first_time: str = ""
    last_time: str = ""
    #: A subagent's own transcript (#468): the report it handed back, and
    #: whether its latest reply ended its turn (no tool call after it).
    handback: str = ""
    ended: bool = False
    #: How long the latest turn took, in milliseconds, where the provider
    #: wrote it down (#1014). 0 while it runs, or when it didn't.
    turn_ms: int = 0

    def latest_turn_edits(self) -> List[FileEdit]:
        """The changes made since your latest message."""
        return [e for e in self.edits if e.turn == self.turns]

    def visible(self, show_activity: bool = False) -> List[ChatMessage]:
        if show_activity:
            return list(self.messages)
        return [m for m in self.messages if not m.is_activity]

    def last_reply(self) -> Optional[ChatMessage]:
        for message in reversed(self.messages):
            if message.kind in REPLY_KINDS:
                return message
        return None


# ---------------------------------------------------------------------------
# Parsing
# ---------------------------------------------------------------------------

_HARNESS_TAG = re.compile(r"^\s*<([A-Za-z][A-Za-z0-9_-]*)>")
#: Messages Claude Code itself puts in a session's queue, never yours. Named,
#: so words of yours that start with some other tag still show.
_TAGGED_HARNESS = re.compile(
    r"^\s*<(agent-message|cross-session-message|task-notification|teammate-message)[\s>]")
_SYSTEM_REMINDER = re.compile(r"<system-reminder>.*?</system-reminder>", re.DOTALL)
_ANY_TAG = re.compile(r"</?[A-Za-z][A-Za-z0-9_-]*>")
_INTERRUPT = re.compile(r"^\[Request interrupted by user[^\]]*\]", re.IGNORECASE)
_CROSS_SESSION = re.compile(r"^\s*<cross-session-message\b([^>]*)>(.*?)(?:</cross-session-message>\s*)?$",
                            re.DOTALL)
#: The wrapper with Claude Code's own lines around it (2.1.333). Up to the
#: last closing tag, as the wrapper alone is read: a message that quotes the
#: tag, or holds another, isn't cut at the first.
_CROSS_SESSION_INSIDE = re.compile(
    r"<cross-session-message\b([^>]*)>(.*)</cross-session-message>", re.DOTALL)
_ATTRIBUTE = re.compile(r'([A-Za-z][A-Za-z0-9_-]*)="([^"]*)"')

# Tool input fields worth naming in a one-line activity summary, in order.
_TOOL_SUMMARY_FIELDS = ("description", "command", "file_path", "path", "pattern",
                        "url", "query", "prompt", "skill", "subject")


def clean_command_output(text):
    """Keep terminal formatting out of GUI text and bound its display (#249)."""
    # Sign-in imports the CLI adapter, so share its pattern after module loading.
    from .signin import _TERMINAL_CODES
    if not isinstance(text, str):
        return ""
    text = _TERMINAL_CODES.sub('', text).replace('\r\n', '\n').replace('\r', '\n')
    text = re.sub(r'[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]', '', text).strip()
    marker = '\n[Command output shortened for display.]'
    if len(text) > MAX_COMMAND_OUTPUT:
        text = text[:MAX_COMMAND_OUTPUT - len(marker)].rstrip() + marker
    return text


def compaction_text(meta=None):
    """Describe verified compaction metadata shared by history and live events."""
    meta = meta if isinstance(meta, dict) else {}
    trigger = meta.get("trigger")
    how = {"manual": " (you asked)", "auto": " (the context was full)"}.get(trigger, "") if isinstance(trigger, str) else ""
    before, after = meta.get('preTokens'), meta.get('postTokens')
    amount = (f", from {before:,} to {after:,} tokens"
              if type(before) is int and type(after) is int and 0 <= after <= before else '')
    return f"Conversation compacted{how}{amount}."


class _Unreadable(Exception):
    """A user/assistant record whose shape we do not understand."""


class TranscriptParser:
    """Incremental parser: ``feed`` lines as the file grows.

    State carried between calls lets a tail of new lines be parsed without
    re-reading a 20 MB file: which tool calls were question cards, and which
    assistant message id the last reply belonged to.
    """

    def __init__(self, sidechain: bool = False, assistant_name: str = "Claude",
                 user_name: str = "") -> None:
        """``sidechain`` reads a subagent's own transcript (#468), whose
        records are all sidechain ones: they're kept rather than skipped.
        There ``assistant_name`` is the subagent ("code-reviewer") and
        ``user_name`` who gave it its work ("Claude")."""
        self.transcript = Transcript()
        self.sidechain = sidechain
        self.assistant_name = assistant_name
        self.user_name = user_name
        self._agent_calls: Dict[str, AgentCall] = {}  # tool_use_id -> its call
        self._tool_names: Dict[str, str] = {}  # tool_use_id -> tool name
        self._edit_inputs: Dict[str, Tuple[str, dict]] = {}  # file-changing calls
        self._commands: Dict[str, ToolCommand] = {}  # shell calls awaiting a result
        #: Task-list calls awaiting their result (#231): a call that failed
        #: changed nothing, so it's applied only once it succeeds.
        self._task_calls: Dict[str, Tuple[str, dict]] = {}
        self._last_assistant_id: Optional[str] = None
        #: The reply last counted in the cache totals, and what it added: each
        #: part of a reply is a record of its own, with the reply's usage.
        self._counted: tuple = (None, (0, 0, 0))

    # -- public -------------------------------------------------------------

    def feed(self, lines: Iterable[str]) -> List[ChatMessage]:
        """Parse more lines; returns the messages added or changed by them."""
        touched: List[ChatMessage] = []
        for line in lines:
            if not line.strip():
                continue
            self.transcript.lines_read += 1
            try:
                record = json.loads(line)
            except (ValueError, TypeError):
                self.transcript.unreadable_lines += 1
                continue
            if not isinstance(record, dict):
                self.transcript.unreadable_lines += 1
                continue
            try:
                touched.extend(self._record(record))
            except _Unreadable:
                self.transcript.unreadable_lines += 1
            except Exception:  # noqa: BLE001 - a format change must never crash the app
                self.transcript.unreadable_lines += 1
        return touched

    # -- records ------------------------------------------------------------

    def _record(self, record: dict) -> List[ChatMessage]:
        kind = record.get("type")
        if record.get("isSidechain") and not self.sidechain:
            return []
        stamp = record.get("timestamp")
        if isinstance(stamp, str) and stamp:
            if not self.transcript.first_time:
                self.transcript.first_time = stamp
            self.transcript.last_time = stamp
        if kind == "system" and record.get("subtype") == "compact_boundary":
            # Claude Code summarised the conversation to free the context.
            self.transcript.compactions += 1
            meta = record.get("compactMetadata")
            post = meta.get('postTokens') if isinstance(meta, dict) else None
            self.transcript.context_tokens = post if type(post) is int and post >= 0 else 0
            return [self._add(COMPACTION, compaction_text(meta), record)]
        if kind == "system" and record.get("subtype") == "turn_duration":
            # Written as a turn ends, though not by every way of running
            # Claude Code: turn_length_ms works it out for the others.
            took = record.get("durationMs")
            self.transcript.turn_ms = took if type(took) is int and took > 0 else 0
            return []
        if kind == "attachment":
            return self._attachment(record)
        if kind == "file-history-snapshot":
            # Checked with Claude Code 2.1.296: one per message of yours
            # while checkpoints are on, ``messageId`` being its uuid.
            message_id = record.get("messageId")
            if isinstance(message_id, str) and message_id:
                self.transcript.checkpoints.add(message_id)
            return []
        if kind not in ("user", "assistant"):
            return []  # custom-title, pr-link, ...: not conversation
        message = record.get("message")
        if not isinstance(message, dict):
            raise _Unreadable()
        content = message.get("content")
        if kind == "user":
            self._last_assistant_id = None
            self.transcript.ended = False
            return self._user(record, content)
        self._note_usage(message)
        self.transcript.ended = message.get("stop_reason") == "end_turn"
        return self._assistant(record, message, content)

    def _note_usage(self, message: dict) -> None:
        usage = message.get("usage")
        if isinstance(usage, dict):
            total = sum(int(usage.get(k) or 0) for k in (
                "input_tokens", "cache_read_input_tokens", "cache_creation_input_tokens",
                "output_tokens") if isinstance(usage.get(k), (int, float)))
            if total:
                self.transcript.context_tokens = total
            self._count_input(message.get("id"), usage)
        model = message.get("model")
        if isinstance(model, str) and model and not model.startswith("<"):
            self.transcript.model = model

    def _count_input(self, reply, usage: dict) -> None:
        new = tuple(n if type(n) is int and n > 0 else 0 for n in (
            usage.get("cache_read_input_tokens"), usage.get("cache_creation_input_tokens"),
            usage.get("input_tokens")))
        last, old = self._counted
        if not reply or reply != last:
            old = (0, 0, 0)
        t = self.transcript
        t.cache_read += new[0] - old[0]
        t.cache_written += new[1] - old[1]
        t.uncached_input += new[2] - old[2]
        self._counted = (reply, new)

    def _add(self, kind: str, text: str, record: dict, key: str = "") -> ChatMessage:
        item = ChatMessage(kind=kind, text=text.strip(),
                           timestamp=str(record.get("timestamp") or ""),
                           key=key or str(record.get("uuid") or ""),
                           turn=self.transcript.turns,
                           uuid=_chain_id(record.get("uuid")),
                           parent_uuid=_chain_id(record.get("parentUuid")))
        if kind in (ASSISTANT, THINKING):
            item.assistant_name = self.assistant_name
        elif kind == USER and self.user_name:
            item.speaker = self.user_name
        self.transcript.messages.append(item)
        return item

    # user ------------------------------------------------------------------

    def _user(self, record: dict, content) -> List[ChatMessage]:
        added: List[ChatMessage] = []
        if record.get("isCompactSummary"):
            added.append(self._add(CONTEXT, "Summary of the earlier conversation:\n"
                                   + _plain_text(content), record))
            return added
        peer = peer_message(record)
        if peer is not None:
            # Another session's message that started this turn (#123), as
            # Claude Code 2.1.333 writes it: marked isMeta, so looked for
            # before that makes it hidden context.
            return self._peer_turn(peer[0], peer[1], record)
        if record.get("isMeta"):
            text = _plain_text(content)
            if text.strip():
                added.append(self._add(CONTEXT, text, record))
            return added

        if isinstance(content, str):
            added.extend(self._user_text(content, record))
            return added
        if not isinstance(content, list):
            raise _Unreadable()

        texts: List[str] = []
        for block in content:
            if not isinstance(block, dict):
                continue
            btype = block.get("type")
            if btype == "text":
                texts.append(str(block.get("text") or ""))
            elif btype == "image":
                texts.append("(image attached)")
            elif btype == "tool_result":
                added.append(self._tool_result(block, record))
        if texts:
            added.extend(self._user_text("\n".join(texts), record))
        return added

    def _attachment(self, record: dict) -> List[ChatMessage]:
        """Two kinds of attachment are conversation: a message from another
        session that arrived while Claude was working (#123), and your own
        message taken in while Claude was working, which Claude Code records
        this way rather than as a user record (a steer, #238; checked with
        Claude Code 2.1.296, queue-operation reason absorbed_mid_turn)."""
        attachment = record.get("attachment")
        if not isinstance(attachment, dict) or attachment.get("type") != "queued_command":
            return []
        origin = attachment.get("origin")
        queued = attachment.get("prompt")
        if isinstance(queued, str) and queued.lstrip().startswith("<task-notification"):
            # A background subagent ending (#468): not shown, but its status.
            self._agent_notification(queued, record)
        if isinstance(origin, dict) and origin.get("handback"):
            # A subagent's report coming back (#468): it finished.
            self._note_agent(str(origin.get("senderTaskId") or attachment.get("senderTaskId")
                                 or origin.get("from") or ""),
                             "", AGENT_COMPLETED, "", record)
        if origin is None:
            prompt = attachment.get("prompt")
            if (attachment.get("commandMode") != "prompt" or not isinstance(prompt, str)
                    or not prompt.strip() or _TAGGED_HARNESS.match(prompt)):
                # A harness message with attributes (<agent-message from=…>,
                # say) is never yours; a bare <ci-monitor-event> becomes an
                # Event in _user_text.
                return []
            # Part of the turn it joined, not a turn of its own: Changes and
            # the task list for that turn still cover all its work. First in
            # what's readable (after compaction, say), it starts turn 1.
            added = self._user_text(prompt, record, new_turn=self.transcript.turns == 0)
            for item in added:
                # Mid-turn, with no file checkpoint of its own: not a place
                # Rewind to Here or Branch from Here goes back to (#468).
                item.uuid = item.parent_uuid = ""
            return added
        if not isinstance(origin, dict) or origin.get("kind") != "peer":
            return []
        # A subagent's report coming back to its session has the same shape
        # (origin.handback, senderTaskId, an <agent-message> prompt). That's
        # Claude's own helper, not another session: leave it out.
        prompt = str(attachment.get("prompt") or "")
        if (origin.get("handback") or origin.get("senderTaskId")
                or attachment.get("senderTaskId")
                or prompt.lstrip().startswith("<agent-message")):
            return []
        parsed = _cross_session(prompt)
        body = origin.get("body")
        if not isinstance(body, str) or not body.strip():
            if parsed is None:
                return []
            body = parsed[1]
        # The session's own name. An address ("bridge:session_...", a pipe)
        # is noise to listen to, so without a name it's "another session".
        sender = str(origin.get("name") or (parsed[0] if parsed else "") or "")
        key = str(attachment.get("delivery_id") or record.get("uuid") or "")
        return self._peer(sender, body, record, key)

    def _peer(self, sender: str, body: str, record: dict, key: str = "") -> List[ChatMessage]:
        body = _SYSTEM_REMINDER.sub("", body).strip()
        if not body:
            return []
        item = self._add(PEER, body, record, key=key)
        item.sender = " ".join(sender.split()) or "another session"
        return [item]

    def _peer_turn(self, sender: str, body: str, record: dict) -> List[ChatMessage]:
        """Another session's message started this turn. It counts as a
        turn, so the files Claude changes for it are listed with it."""
        added = self._peer(sender, body, record)
        if added:
            self.transcript.turns += 1
            self.transcript.turn_ms = 0
            for item in added:
                item.turn = self.transcript.turns  # it starts the new turn
        return added

    def _user_text(self, text: str, record: dict, new_turn: bool = True) -> List[ChatMessage]:
        peer = _cross_session(text)
        if peer is not None:
            return self._peer_turn(peer[0], peer[1], record)
        output = re.fullmatch(r"\s*<local-command-(stdout|stderr)>(.*?)</local-command-\1>\s*", text, re.DOTALL)
        if output:
            body = clean_command_output(_SYSTEM_REMINDER.sub("", output.group(2)))
            kind = COMMAND_ERROR if output.group(1) == 'stderr' else COMMAND_OUTPUT
            return [self._add(kind, body, record)] if body else []
        tag = _HARNESS_TAG.match(text)
        if tag:
            # <task-notification>, <ci-monitor-event>, <command-name>, ...:
            # written by the harness, not typed by the person.
            if tag.group(1) == "task-notification":
                self._agent_notification(text, record)
            body = _ANY_TAG.sub(" ", _SYSTEM_REMINDER.sub("", text))
            body = re.sub(r"[ \t]+", " ", body).strip()
            name = tag.group(1).replace("-", " ")
            return [self._add(EVENT, f"{name}: {body}" if body else name, record)]
        text = _SYSTEM_REMINDER.sub("", text).strip()
        if not text:
            return []
        if _INTERRUPT.match(text):
            return [self._add(INTERRUPTED, "You stopped Claude.", record)]
        if new_turn:
            self.transcript.turns += 1
            self.transcript.turn_ms = 0
        return [self._add(USER, text, record)]

    def _tool_result(self, block: dict, record: dict) -> ChatMessage:
        tool_id = str(block.get("tool_use_id") or "")
        name = self._tool_names.get(tool_id, "")
        body = _plain_text(block.get("content"))
        command = self._commands.pop(tool_id, None)
        if command is not None:
            # Cleaned and bounded as command output is in the messages list.
            command.output = clean_command_output(body)
            command.failed = bool(block.get("is_error"))
            command.finished = True
        edit_call = self._edit_inputs.pop(tool_id, None)
        if edit_call is not None and not block.get("is_error"):
            edit = edit_from_tool(edit_call[0], edit_call[1], record.get("toolUseResult"),
                                  self.transcript.turns)
            if edit is not None:
                self.transcript.edits.append(edit)
        task_call = self._task_calls.pop(tool_id, None)
        if task_call is not None and not block.get("is_error"):
            self._apply_task_call(task_call[0], task_call[1], record.get("toolUseResult"), body)
        agent_call = self._agent_calls.get(tool_id)
        if agent_call is not None:
            self._agent_result(agent_call, block, record, body)
        if name == "AskUserQuestion":
            return self._add(ANSWER, _format_answers(record.get("toolUseResult"), body),
                             record, key=f"{record.get('uuid')}:{tool_id}")
        denial = record.get("toolDenialKind")
        if block.get("is_error") and denial:
            reason = _first_nonblank(body) or str(denial)
            what = f"{name}: " if name else ""
            return self._add(DENIED, f"{what}{reason}", record,
                             key=f"{record.get('uuid')}:{tool_id}")
        label = f"{name} " if name else ""
        prefix = "failed" if block.get("is_error") else "returned"
        return self._add(TOOL_RESULT, f"{label}{prefix}: {body}".strip(), record,
                         key=f"{record.get('uuid')}:{tool_id}")

    # assistant ---------------------------------------------------------------

    def _assistant(self, record: dict, message: dict, content) -> List[ChatMessage]:
        msg_id = str(message.get("id") or record.get("uuid") or "")
        if record.get("isApiErrorMessage"):
            self._last_assistant_id = None
            return [self._add(ERROR, _plain_text(content) or "Claude reported an error.",
                              record)]
        if isinstance(content, str):
            blocks = [{"type": "text", "text": content}]
        elif isinstance(content, list):
            blocks = content
        else:
            raise _Unreadable()

        touched: List[ChatMessage] = []
        for block in blocks:
            if not isinstance(block, dict):
                continue
            btype = block.get("type")
            if btype == "text":
                text = str(block.get("text") or "")
                if not text.strip():
                    continue
                # Past any thinking of the same reply (#468): with it hidden,
                # the reply reads as one message, as it did before.
                messages = self.transcript.messages
                back = len(messages) - 1
                while back >= 0 and messages[back].kind == THINKING:
                    back -= 1
                last = messages[back] if back >= 0 else None
                if (last is not None and last.kind == ASSISTANT
                        and self._last_assistant_id == msg_id and msg_id):
                    last.text = f"{last.text}\n\n{text.strip()}"
                    last.uuid = _chain_id(record.get("uuid")) or last.uuid
                    touched.append(last)
                else:
                    touched.append(self._add(ASSISTANT, text, record, key=msg_id))
                    self._last_assistant_id = msg_id
            elif btype == "tool_use":
                touched.append(self._tool_use(block, record))
                # A tool call ends the text run: text after it is a new message.
                self._last_assistant_id = None
            elif btype == "thinking":
                # Shown as activity when it has text (#468). Most blocks
                # are only a signature: nothing to read, so nothing shown.
                thought = str(block.get("thinking") or "")
                if thought.strip():
                    touched.append(self._add(THINKING, thought, record,
                                             key=f"{record.get('uuid') or msg_id}:thinking"))
            # redacted_thinking and unknown blocks: not shown
        return touched

    def _tool_use(self, block: dict, record: dict) -> ChatMessage:
        name = str(block.get("name") or "tool")
        tool_id = str(block.get("id") or "")
        if tool_id:
            self._tool_names[tool_id] = name
        tool_input = block.get("input") if isinstance(block.get("input"), dict) else {}
        if tool_id and name in EDIT_TOOLS:
            self._edit_inputs[tool_id] = (name, tool_input)
        if tool_id and name in (TASK_CREATE, TASK_UPDATE, TODO_WRITE):
            self._task_calls[tool_id] = (name, tool_input)
        if (name in COMMAND_TOOLS and isinstance(tool_input.get("command"), str)
                and tool_input["command"].strip()):
            command = ToolCommand(command=tool_input["command"].strip(),
                                  description=str(tool_input.get("description") or "").strip(),
                                  turn=self.transcript.turns,
                                  timestamp=str(record.get("timestamp") or ""),
                                  key=f"{record.get('uuid')}:{tool_id}")
            self.transcript.commands.append(command)
            if tool_id:
                self._commands[tool_id] = command
        key = f"{record.get('uuid')}:{tool_id}"
        if name in AGENT_TOOLS and tool_id:
            call = AgentCall(tool_id=tool_id,
                             agent_type=_text_field(tool_input.get("subagent_type")),
                             description=_text_field(tool_input.get("description")),
                             prompt=_text_field(tool_input.get("prompt")),
                             background=tool_input.get("run_in_background") is True,
                             turn=self.transcript.turns,
                             timestamp=str(record.get("timestamp") or ""))
            self.transcript.agents.append(call)
            self._agent_calls[tool_id] = call
        if name == HANDBACK_TOOL and self.sidechain:
            # A background subagent's final report (#468): what it said last,
            # so it's a reply, not tool activity.
            report = _text_field(tool_input.get("message"))
            if report:
                self.transcript.handback = report
                return self._add(ASSISTANT, report, record, key=key)
        if name == "AskUserQuestion":
            return self._add(QUESTION, _format_questions(tool_input), record, key=key)
        if name == "ExitPlanMode":
            plan = str(tool_input.get("plan") or "").strip()
            return self._add(PLAN, plan or "Claude proposed a plan.", record, key=key)
        return self._add(TOOL, _summarize_tool(name, tool_input), record, key=key)

    # task list (#231) --------------------------------------------------------

    def _apply_task_call(self, name: str, tool_input: dict, result, body: str) -> None:
        """A task-list call that succeeded. Shapes seen on Claude Code 2.1.296:
        TaskCreate takes subject, description and activeForm, and its result
        is ``{"task": {"id", "subject"}}`` ("Task #3 created successfully");
        TaskUpdate takes taskId plus the fields that change (status pending,
        in_progress, completed or deleted); TodoWrite takes the whole list as
        ``todos``. Anything else is skipped: an unknown shape changes nothing."""
        turn = self.transcript.turns
        tasks = self.transcript.tasks
        if name == TASK_CREATE:
            created = result.get("task") if isinstance(result, dict) else None
            created = created if isinstance(created, dict) else {}
            task_id = _text_field(created.get("id"))
            if not task_id:
                match = _TASK_CREATED.search(body or "")
                task_id = match.group(1) if match else ""
            subject = _text_field(tool_input.get("subject")) or _text_field(created.get("subject"))
            if not task_id or not subject:
                return
            task = TaskStep(task_id=task_id, subject=subject,
                              description=_text_field(tool_input.get("description")),
                              active_form=_text_field(tool_input.get("activeForm")),
                              turn=turn, changed_turn=turn)
            # Ids only grow within a list, so an id that's already there means
            # Claude started a new list (a copy made by Continue Here starts
            # again at 1 while its transcript holds the old one): the old
            # list goes, rather than being merged into the new one.
            if any(t.task_id == task_id for t in tasks):
                tasks.clear()
            tasks.append(task)
        elif name == TASK_UPDATE:
            if isinstance(result, dict) and result.get("success") is False:
                return
            task_id = _text_field(tool_input.get("taskId"))
            task = next((t for t in tasks if t.task_id == task_id), None)
            if task is None:
                return  # made before this transcript starts: nothing to name it by
            status = _text_field(tool_input.get("status"))
            if status == "deleted":
                tasks.remove(task)
                return
            changed = False
            for attribute, key in (("subject", "subject"), ("description", "description"),
                                   ("active_form", "activeForm")):
                value = _text_field(tool_input.get(key))
                if value and value != getattr(task, attribute):
                    setattr(task, attribute, value)
                    changed = True
            if status in TASK_STATUSES and status != task.status:
                task.status = status
                changed = True
            if changed:
                task.changed_turn = turn
        elif name == TODO_WRITE:
            todos = tool_input.get("todos")
            if not isinstance(todos, list):
                return
            before = {t.task_id: t for t in tasks}
            seen: Dict[str, int] = {}
            fresh: List[TaskStep] = []
            for todo in todos:
                if not isinstance(todo, dict):
                    continue
                subject = _text_field(todo.get("content"))
                if not subject:
                    continue
                status = _text_field(todo.get("status"))
                status = status if status in TASK_STATUSES else TASK_PENDING
                # TodoWrite has no ids; the step's own words stand in, so a
                # list that's reordered still matches what was done before,
                # numbered when the same words come again.
                seen[subject] = seen.get(subject, 0) + 1
                task_id = f"todo:{subject}" if seen[subject] == 1 else f"todo:{subject}#{seen[subject]}"
                old = before.get(task_id)
                fresh.append(TaskStep(
                    task_id=task_id, subject=subject,
                    active_form=_text_field(todo.get("activeForm")), status=status,
                    turn=old.turn if old is not None else turn,
                    changed_turn=(old.changed_turn if old is not None and old.status == status
                                  else turn)))
            tasks[:] = fresh

    # subagents (#468) ----------------------------------------------------------

    def _agent_result(self, call: AgentCall, block: dict, record: dict, body: str) -> None:
        """An Agent call's result. Shapes seen on Claude Code 2.1.296: one
        that waited for the subagent has ``toolUseResult`` status
        "completed", its ``agentId`` and the report as ``content`` blocks;
        one sent to the background has status "async_launched" and the
        ``agentId``, and its ending comes later as a notification. Older
        versions' plain-text result is the report."""
        result = record.get("toolUseResult")
        result = result if isinstance(result, dict) else {}
        agent_id = _text_field(result.get("agentId"))
        if not agent_id:
            match = _AGENT_ID.search(body or "")
            agent_id = match.group(1) if match else ""
        call.agent_id = call.agent_id or agent_id
        stamp = str(record.get("timestamp") or "")
        if block.get("is_error"):
            call.status, call.report, call.finished_at = AGENT_FAILED, body.strip(), stamp
            return
        status = result.get("status")
        if status == "async_launched":
            call.background = True
            if call.status in ("", AGENT_LAUNCHED):
                call.status = AGENT_LAUNCHED
            return
        report = _plain_text(result.get("content")) if result.get("content") else ""
        if not report:
            # The text the parent was given, without the id and usage lines
            # Claude Code adds after the report.
            report = _USAGE_BLOCK.sub("", body or "")
            report = "\n".join(line for line in report.splitlines()
                               if not line.strip().startswith("agentId:")).strip()
        call.status, call.report, call.finished_at = AGENT_COMPLETED, report.strip(), stamp

    def _agent_notification(self, text: str, record: dict) -> None:
        fields = {name: value.strip() for name, value in _NOTE_FIELD.findall(text)}
        status = _NOTE_STATUSES.get(fields.get("status", ""))
        if status is None:
            return
        report = fields.get("result", "")
        if status != AGENT_COMPLETED and not report:
            report = fields.get("summary", "")
        self._note_agent(fields.get("task-id", ""), fields.get("tool-use-id", ""), status,
                         report, record)

    def _note_agent(self, agent_id: str, tool_id: str, status: str, report: str,
                    record: dict) -> None:
        """A background subagent ended (``status``), from a notification or
        its hand-back. The latest word stands: a subagent sent on again with
        SendMessage reports again."""
        stamp = str(record.get("timestamp") or "")
        call = self._agent_calls.get(tool_id) if tool_id else None
        if call is None and agent_id:
            call = next((c for c in reversed(self.transcript.agents)
                         if c.agent_id == agent_id), None)
        if call is not None:
            agent_id = agent_id or call.agent_id
            call.agent_id = call.agent_id or agent_id
            # A hand-back carries no text of its own here; keep a report
            # already known rather than blank it.
            call.status, call.finished_at = status, stamp
            call.report = report or call.report
        if agent_id:
            before = self.transcript.agent_notes.get(agent_id)
            self.transcript.agent_notes[agent_id] = AgentNote(
                status, report or (before.report if before is not None else ""), stamp)


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _chain_id(value) -> str:
    """A record uuid fit to hand back to Claude Code as an argument, or ""."""
    return value if isinstance(value, str) and _CHAIN_ID.fullmatch(value) else ""


_CHAIN_ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9_-]{0,99}")


def peer_message(record) -> Optional[Tuple[str, str]]:
    """``(sender, body)`` if a user record is a message from another Claude
    session (#123), or None: a top-level ``origin`` whose ``kind`` is
    "peer", as Claude Code 2.1.333 writes one that starts a turn. The
    record is marked ``isMeta``, and its text has a line of Claude Code's
    before the ``<cross-session-message>`` wrapper and one after, so
    neither the text's start nor ``isMeta`` says what it is. The same
    shape comes on ``claude -p``'s output as the message is taken in, so
    ``claude_cli`` asks here too.

    The sender is the session's name, or "" when it has none (an address is
    noise to listen to). Any other ``origin``, or a record that isn't one,
    is None: it's read as it always was. Never raises."""
    if not isinstance(record, dict):
        return None
    origin = record.get("origin")
    if not isinstance(origin, dict) or origin.get("kind") != "peer":
        return None
    message = record.get("message")
    text = _plain_text(message.get("content") if isinstance(message, dict) else None)
    # A subagent's report coming back has the same origin (``_attachment``):
    # Claude's own helper, not another session.
    if (origin.get("handback") or origin.get("senderTaskId")
            or text.lstrip().startswith("<agent-message")):
        return None
    parsed = _cross_session(text, anywhere=True)
    body = origin.get("body")
    if not isinstance(body, str) or not body.strip():
        body = parsed[1] if parsed else ""
    body = _SYSTEM_REMINDER.sub("", body).strip()
    if not body:
        return None
    name = origin.get("name")
    sender = name if isinstance(name, str) and name.strip() else (parsed[0] if parsed else "")
    return " ".join(sender.split()), body


def _cross_session(text: str, anywhere: bool = False) -> Optional[Tuple[str, str]]:
    """``(sender, body)`` from a ``<cross-session-message ...>`` wrapper, or None.
    ``anywhere``: the wrapper may have text before and after it, for a
    record already known to be another session's (``peer_message``).

    The sender is ``from-name`` (``name`` in older versions), or "" when the
    message doesn't name it. ``encoded="1"`` means the body is HTML-escaped.
    Claude Code always writes a ``from`` address, so text you typed that merely
    starts with the tag isn't taken for a message from another session.
    """
    match = (_CROSS_SESSION_INSIDE.search(text) if anywhere
             else _CROSS_SESSION.match(text))
    if not match:
        return None
    attributes = {k: html.unescape(v) for k, v in _ATTRIBUTE.findall(match.group(1))}
    if not attributes.get("from"):
        return None
    sender = attributes.get("from-name") or attributes.get("name") or ""
    body = match.group(2)
    if attributes.get("encoded") == "1":
        body = html.unescape(body)
    return sender, body.strip()


def _plain_text(content) -> str:
    """Text out of a string, a list of blocks, or anything else."""
    if content is None:
        return ""
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        parts = []
        for block in content:
            if isinstance(block, str):
                parts.append(block)
            elif isinstance(block, dict):
                if block.get("type") == "text":
                    parts.append(str(block.get("text") or ""))
                elif block.get("type") == "image":
                    parts.append("(image attached)")
                elif block.get("type") == "tool_reference":
                    parts.append(f"[tool {block.get('tool_name', '')}]")
        return "\n".join(p for p in parts if p)
    return str(content)


def _first_nonblank(text: str) -> str:
    for line in (text or "").splitlines():
        if line.strip():
            return line.strip()
    return ""


def _text_field(value) -> str:
    """A tool input's text (or numeric id) as a stripped string; "" for
    anything else, so an odd shape is skipped rather than shown as "None"."""
    if isinstance(value, bool):
        return ""
    if isinstance(value, (str, int)):
        return str(value).strip()
    return ""


def _format_questions(tool_input: dict) -> str:
    """A question card as words: the question, then its options."""
    questions = tool_input.get("questions")
    if not isinstance(questions, list) or not questions:
        return "Claude asked a question (its contents could not be read)."
    parts = []
    for q in questions:
        if not isinstance(q, dict):
            continue
        text = str(q.get("question") or q.get("header") or "").strip()
        options = []
        for opt in q.get("options") or []:
            if isinstance(opt, dict):
                label = str(opt.get("label") or "").strip()
                desc = str(opt.get("description") or "").strip()
                if label:
                    options.append(f"{label} ({desc})" if desc else label)
            elif isinstance(opt, str):
                options.append(opt)
        line = text
        if options:
            many = " Choose any." if q.get("multiSelect") else ""
            line += f"\nOptions: {'; '.join(options)}.{many}"
        parts.append(line)
    return "\n\n".join(parts) or "Claude asked a question."


def _format_answers(tool_use_result, fallback: str) -> str:
    if isinstance(tool_use_result, dict):
        answers = tool_use_result.get("answers")
        if isinstance(answers, dict) and answers:
            # An answer of several lines (Shift+Enter, #591) has its later
            # lines indented under it, so none reads as a line on its own
            # with no question in front of it.
            return "\n".join(f"{q} — " + "\n    ".join(str(a).splitlines() or [""])
                             for q, a in answers.items())
    text = fallback.strip()
    prefix = "Your questions have been answered:"
    if text.startswith(prefix):
        text = text[len(prefix):].strip()
    return text or "(answered)"


def _summarize_tool(name: str, tool_input: dict) -> str:
    for key in _TOOL_SUMMARY_FIELDS:
        value = tool_input.get(key)
        if isinstance(value, str) and value.strip():
            value = " ".join(value.split())
            if len(value) > 160:
                value = value[:159] + "…"
            return f"{name}: {value}"
    return name


# ---------------------------------------------------------------------------
# Reading files
# ---------------------------------------------------------------------------


class TranscriptReader:
    """Reads a transcript file and keeps up with it as it grows.

    Only whole lines are parsed. A line still being written (no newline yet)
    waits for the next ``refresh``, so a live session never shows a spurious
    "couldn't read" count. Replacements, shrinkage and changes
    to a bounded prefix/consumed tail restart the reader after rewrites (#249).
    Opens the file read-only, always.
    """

    def __init__(self, path: Path, **parser_options) -> None:
        """``parser_options`` go to each ``TranscriptParser`` it makes: a
        subagent's transcript is read with ``sidechain=True`` (#468)."""
        self.path = Path(path)
        self._offset = 0
        self._parser_options = parser_options
        self._parser = TranscriptParser(**parser_options)
        self._file_id = None
        self._anchor = b""
        self._head = b""
        self._stamp = None

    @property
    def transcript(self) -> Transcript:
        return self._parser.transcript

    def refresh(self) -> bool:
        """Read anything new. Returns True if the transcript changed."""
        try:
            stat = self.path.stat()
            stamp = (stat.st_dev, stat.st_ino, stat.st_size, stat.st_mtime_ns, stat.st_ctime_ns)
            if stamp == self._stamp:
                return False
            with open(self.path, "rb") as handle:
                stat = os.fstat(handle.fileno())
                size, identity = stat.st_size, (stat.st_dev, stat.st_ino)
                head = handle.read(min(size, 4096))
                rewritten = (self._file_id is not None and identity != self._file_id
                             or bool(self._head) and head[:len(self._head)] != self._head)
                if not rewritten and self._offset and size >= self._offset:
                    # A compaction can replace bytes without shrinking the file.
                    # Compare a bounded tail of the bytes already consumed (#249).
                    handle.seek(self._offset - len(self._anchor))
                    rewritten = handle.read(len(self._anchor)) != self._anchor
                if rewritten or size < self._offset:
                    rewritten = True
                    self._offset, self._anchor = 0, b""
                    self._parser = TranscriptParser(**self._parser_options)
                self._file_id, self._head = identity, head
                # Keep the path's own stat, the one the next refresh compares
                # against. On Windows fstat of the open handle can differ from
                # stat of the path (#275), so an unchanged file looked changed
                # and was reopened every time. Taken before opening, it is
                # conservative: any later write changes the next path stat.
                self._stamp = stamp
                if size == self._offset:
                    return rewritten
                handle.seek(self._offset)
                data = handle.read(size - self._offset)
        except OSError:
            return False
        end = data.rfind(b"\n")
        if end < 0:
            return False
        complete = data[: end + 1]
        self._offset += len(complete)
        self._anchor = (self._anchor + complete)[-4096:]
        lines = split_jsonl(complete)
        before = (len(self.transcript.messages), self.transcript.unreadable_lines)
        touched = self._parser.feed(lines)
        after = (len(self.transcript.messages), self.transcript.unreadable_lines)
        return bool(rewritten) or bool(touched) or before != after


def split_jsonl(data: bytes) -> List[str]:
    """Lines of a JSONL file, split on newline bytes only.

    Not ``str.splitlines()``: that also splits on U+2028, U+2029 and U+0085,
    which JSON writers leave raw inside strings, and so would cut a record in
    half and lose the message.
    """
    return [raw.decode("utf-8", errors="replace").rstrip("\r")
            for raw in data.split(b"\n")]


def read_transcript(path: Path) -> Transcript:
    reader = TranscriptReader(path)
    reader.refresh()
    return reader.transcript


def parse_lines(lines: Iterable[str]) -> Transcript:
    parser = TranscriptParser()
    parser.feed(lines)
    return parser.transcript


# ---------------------------------------------------------------------------
# The last message, from the end of a file (#146)
# ---------------------------------------------------------------------------

#: How much of a transcript's end is read to find its last message, tried in
#: turn: almost always the first is enough. A tail made only of tool output
#: (a long run of commands) needs more; past the last, the column says
#: nothing rather than read tens of megabytes on every refresh.
TAIL_STEPS = (64 * 1024, 256 * 1024, 1024 * 1024, 4 * 1024 * 1024)
#: What counts as the last message: your text and Claude's, as the messages
#: list shows them, including Claude Code command output/errors. Tool calls and
#: results, thinking, context and harness events, question cards, assistant errors
#: and other sessions' messages don't.
LAST_MESSAGE_KINDS = (USER, ASSISTANT, COMMAND_OUTPUT, COMMAND_ERROR)


def last_message_from_tail(path: Path, steps: Tuple[int, ...] = TAIL_STEPS
                           ) -> Optional[ChatMessage]:
    """The last message of yours or Claude's in a transcript, reading only
    its end, or None (missing, unreadable, or no message in the end read).

    Each step reads the file's last ``steps[i]`` bytes and drops the first,
    cut-off line. A reply written in several records can begin before the
    part read, so one that is the first message found is only taken once
    the start of the file, or the last step, has been reached.
    """
    try:
        with open(path, "rb") as handle:
            return _last_message(handle, os.fstat(handle.fileno()).st_size, steps)
    except OSError:
        return None


def _last_message(handle, size: int, steps: Tuple[int, ...]) -> Optional[ChatMessage]:
    return _tail_messages(handle, size, steps)[0]


def _tail_messages(handle, size: int, steps: Tuple[int, ...], replies: bool = True
                   ) -> Tuple[Optional[ChatMessage], Optional[ChatMessage]]:
    """(the last message, the last reply) in the file's end, either None
    when the end read has none. One read serves both: the reply is usually
    the last message, or just before it. ``replies`` off (Express is off,
    #737): the reply isn't looked for, so no more is read for it."""
    wanted = 2 if replies else 1
    found: Dict[str, Optional[ChatMessage]] = {}
    for number, limit in enumerate(steps):
        last_step = number == len(steps) - 1
        start = max(0, size - limit)
        if start > 0:
            # One byte more, to tell a whole first line (the byte before it
            # is a newline) from one cut in the middle, which is dropped.
            handle.seek(start - 1)
            data = handle.read(size - start + 1)
            cut = data.find(b"\n")
            if cut < 0 or cut == len(data) - 1:
                continue  # one line longer than this step: read more
            data = data[cut + 1:]
        else:
            handle.seek(0)
            data = handle.read(size)
        # A last line without its newline is parsed too: if it is still
        # being written it won't parse, and is counted, not raised.
        parser = TranscriptParser()
        parser.feed(split_jsonl(data))
        messages = parser.transcript.messages
        for name, kinds in (("message", LAST_MESSAGE_KINDS), ("reply", REPLY_KINDS))[:wanted]:
            if name in found:
                continue
            for index in range(len(messages) - 1, -1, -1):
                message = messages[index]
                if message.kind not in kinds or not message.text.strip():
                    continue
                if index == 0 and start > 0 and message.kind == ASSISTANT and not last_step:
                    break  # may have begun before this step: read more
                found[name] = message
                break
        if len(found) == wanted or start == 0:
            break
    return found.get("message"), found.get("reply")


class LastMessages:
    """``last_message_from_tail`` remembered by file size and modification
    time, so a refresh reads only transcripts that changed. Safe to use from
    the background thread that gathers the session list. The last reply
    (Express, #737) comes from the same read, and is remembered with it."""

    def __init__(self, steps: Tuple[int, ...] = TAIL_STEPS) -> None:
        self._steps = steps
        self._lock = threading.Lock()
        #: path -> (stamp, message, reply, whether the reply was looked for).
        self._entries: Dict[str, Tuple[Tuple[int, int], Optional[ChatMessage],
                                       Optional[ChatMessage], bool]] = {}
        #: How many files were read (not answered from memory); for tests.
        self.reads = 0

    def get(self, path: Optional[Path]) -> Optional[ChatMessage]:
        return self.get_both(path, replies=False)[0]

    def get_both(self, path: Optional[Path], replies: bool = True
                 ) -> Tuple[Optional[ChatMessage], Optional[ChatMessage]]:
        """(the last message, the last reply), each None when there's none.
        ``replies`` off: the reply isn't looked for (it's None)."""
        if path is None:
            return None, None
        name = str(path)
        with self._lock:
            entry = self._entries.get(name)
        try:
            # A stat, not an open, when nothing changed: most refreshes.
            info = os.stat(path)
            if (entry is not None and entry[0] == (info.st_size, info.st_mtime_ns)
                    and (entry[3] or not replies)):
                return entry[1], entry[2] if replies else None
            with open(path, "rb") as handle:
                # The stamp of what is read, from the handle it's read from.
                info = os.fstat(handle.fileno())
                stamp = (info.st_size, info.st_mtime_ns)
                message, reply = _tail_messages(handle, info.st_size, self._steps, replies)
        except FileNotFoundError:
            with self._lock:
                self._entries.pop(name, None)
            return None, None
        except OSError:
            # Busy for a moment (being replaced, scanned): keep what it said,
            # so the row doesn't lose its message and get it back again.
            return (entry[1], entry[2] if replies else None) if entry is not None else (None, None)
        with self._lock:
            self._entries[name] = (stamp, message, reply, replies)
            self.reads += 1
        return message, reply

    def keep_only(self, paths: Iterable[Path]) -> None:
        """Forget files not in ``paths``: sessions gone from the list."""
        keep = {str(p) for p in paths}
        with self._lock:
            for name in [n for n in self._entries if n not in keep]:
                del self._entries[name]


# ---------------------------------------------------------------------------
# Sessions started in a terminal (#158)
# ---------------------------------------------------------------------------

#: The ``entrypoint`` Claude Code records for a session someone started by
#: typing ``claude`` in a terminal. ``claude -p`` (scripts, and The Chat
#: Place's own turns) records "sdk-cli", the desktop app "claude-desktop", and
#: the VS Code extension "claude-vscode".
TERMINAL_ENTRYPOINT = "cli"
#: Records that name a session. ``/rename`` writes a custom title and Claude
#: Code an ai-title of its own, and Claude Code writes them again, with the
#: session's other details, as the session goes on: so the newest is near the
#: end of the file.
_TITLE_RECORDS = (b'"custom-title"', b'"ai-title"')
#: Read at a time. Until it's known whose a transcript is, only a small piece
#: is read: its first records say, and most transcripts aren't a terminal
#: session's, so they're left after that, however long they are.
_FACTS_CHUNK = 1024 * 1024
_FACTS_FIRST_CHUNK = 16 * 1024
#: Of a terminal session's transcript, past its start, only this much of its
#: end is read the first time, for its newest title and folder: a long-used
#: session's transcript can be hundreds of megabytes. After that, only what's
#: added to it is read.
_FACTS_TAIL = 1024 * 1024
#: A first prompt not found in this many records isn't looked for further.
_FIRST_PROMPT_RECORDS = 400


@dataclass
class SessionFacts:
    """What a transcript says about its session, for listing one that no
    metadata file describes: how it was started, its folder and its title."""
    entrypoint: str = ""
    #: Its folder: the one it started in, or the worktree it moved to since.
    #: Not just its newest record's, which follows every ``cd`` Claude runs
    #: into a subfolder, a build folder or a temporary one.
    cwd: str = ""
    custom_title: str = ""
    ai_title: str = ""
    first_prompt: str = ""
    #: When the file last changed, in milliseconds.
    modified_ms: int = 0
    #: When the session began: its first record's time, in milliseconds
    #: since the epoch (0 if none says). The session list's Started (#209).
    started_ms: int = 0

    @property
    def title(self) -> str:
        return self.custom_title or self.ai_title or self.first_prompt

    @property
    def terminal(self) -> bool:
        return self.entrypoint == TERMINAL_ENTRYPOINT


_WORKTREE_FOLDER = re.compile(r"[\\/]\.claude[\\/]worktrees[\\/][^\\/]+")


def _moved_to(record: dict) -> str:
    """The folder a record says the session moved to, if it says one: Claude
    Code's ``relocatedCwd``, or else the worktree a ``cwd`` is in (its top
    folder, not a subfolder Claude has gone into with ``cd``)."""
    moved = record.get("relocatedCwd")
    if isinstance(moved, str) and moved:
        return moved
    cwd = record.get("cwd")
    match = _WORKTREE_FOLDER.search(cwd) if isinstance(cwd, str) else None
    return cwd[:match.end()] if match else ""


def latest_relocation(path: Path, tails=(64 * 1024, 1024 * 1024)) -> str:
    """Where Claude Code last moved a chat (#561), from its newest
    ``relocated`` record's ``relocatedCwd``: into a worktree, or back out.
    "" when the transcript's end says none. Only that record counts: an
    ordinary record's ``cwd`` follows a ``cd`` and a subfolder, and isn't a
    move. Read from the end, a short stretch first, as the move is usually
    in the turn that's just ended; only whole lines."""
    try:
        with open(path, "rb") as handle:
            handle.seek(0, os.SEEK_END)
            size = handle.tell()
            for tail in tails:
                handle.seek(max(0, size - tail))
                data = handle.read()
                if b'"relocatedCwd"' not in data:
                    if size <= tail:
                        return ""
                    continue
                lines = data.split(b"\n")
                if size > tail:
                    lines = lines[1:]  # the first may be cut short
                for line in reversed(lines):
                    if b'"relocatedCwd"' not in line:
                        continue
                    record = _json_line(line)
                    if record is None or record.get("isSidechain"):
                        continue
                    moved = record.get("relocatedCwd")
                    if isinstance(moved, str) and moved:
                        return moved
                if size <= tail:
                    return ""
    except OSError:
        return ""
    return ""


#: The token counts in a model's part of a ``cost-state`` record, the ones
#: claude_cli.result_tokens adds up in a result's modelUsage.
_COST_TOKENS = ("inputTokens", "outputTokens", "cacheReadInputTokens",
                "cacheCreationInputTokens")


def saved_cost(path: Path, block: int = 1024 * 1024
               ) -> Optional[Tuple[float, Dict[str, float], Optional[int]]]:
    """(total dollars, {model: dollars}, tokens) Claude Code last saved as
    what a chat had cost, or None if it saved nothing that can be read
    (#960). It writes a ``cost-state`` record when the chat's process ends,
    and the newest is what a ``--resume`` or a fork restores into its
    ``total_cost_usd`` (checked with 2.1.347). Read from the end, a block at
    a time and all the way if need be: a turn can run for days and write
    many megabytes after the last one."""
    try:
        with open(path, "rb") as handle:
            handle.seek(0, os.SEEK_END)
            offset, rest = handle.tell(), b""
            while offset > 0:
                size = min(block, offset)
                offset -= size
                handle.seek(offset)
                lines = (handle.read(size) + rest).split(b"\n")
                # The first may be cut short: it goes with the block before.
                rest = lines.pop(0) if offset > 0 else b""
                for line in reversed(lines):
                    found = _cost_state(line)
                    if found is not None:
                        return found
    except OSError:
        return None
    return None


def _cost_state(line: bytes) -> Optional[Tuple[float, Dict[str, float], Optional[int]]]:
    """A ``cost-state`` line's cost (``saved_cost``), or None if it isn't one."""
    if b'"cost-state"' not in line:
        return None
    record = _json_line(line)
    if record is None or record.get("type") != "cost-state":
        return None
    total = record.get("totalCostUSD")
    if not _is_cost(total):
        return None
    usage = record.get("modelUsage")
    usage = usage if isinstance(usage, dict) else {}
    models, tokens = {}, 0
    for model, used in usage.items():
        used = used if isinstance(used, dict) else {}
        if _is_cost(used.get("costUSD")):
            models[model] = float(used["costUSD"])
        counts = [used.get(name, 0) for name in _COST_TOKENS]
        if tokens is not None and all(type(n) is int and n >= 0 for n in counts):
            tokens += sum(counts)
        else:
            tokens = None
    return float(total), models, tokens if usage else None


def _is_cost(value) -> bool:
    return (isinstance(value, (int, float)) and not isinstance(value, bool)
            and 0 <= value < float("inf"))


class _FactsReader:
    """One transcript's facts, read as the file grows (whole lines only)."""

    def __init__(self) -> None:
        self.facts = SessionFacts()
        self.offset = 0
        self.records = 0
        self.stamp: Tuple[int, int] = (-1, -1)
        #: The last bytes read, up to ``offset``: if they've changed, the file
        #: was replaced rather than added to.
        self.edge = b""
        self._parser: Optional[TranscriptParser] = TranscriptParser()

    @property
    def done(self) -> bool:
        """Not a terminal session's: nothing more in it matters."""
        return bool(self.facts.entrypoint) and not self.facts.terminal

    @property
    def head_read(self) -> bool:
        """Its start has said all it will: whose it is, and its first prompt."""
        return bool(self.facts.entrypoint) and self._parser is None

    def feed(self, data: bytes) -> None:
        latest_cwd = ""
        for line in data.split(b"\n"):
            if self.done:
                self._parser = None
                return
            if not line.strip():
                continue
            self.records += 1
            # Past its start, only titles matter, and the session's start
            # time if no record so far had one (#209).
            if (self.head_read and not any(marker in line for marker in _TITLE_RECORDS)
                    and (self.facts.started_ms or b'"timestamp"' not in line)):
                continue
            record = _json_line(line)
            if record is not None:
                self._record(record, line)
        if self.head_read:
            # The worktree it moved to, if it did, from the newest record that
            # says: a write often ends with records that don't (titles and such).
            for line in reversed(data.split(b"\n")):
                if b'"cwd"' not in line and b'"relocatedCwd"' not in line:
                    continue
                record = _json_line(line)
                if record is None or record.get("isSidechain"):
                    continue
                latest_cwd = _moved_to(record)
                if latest_cwd:
                    break
            if latest_cwd:
                self.facts.cwd = latest_cwd

    def _record(self, record: dict, line: bytes) -> None:
        facts = self.facts
        kind = record.get("type")
        if kind == "custom-title":
            facts.custom_title = _one_line(record.get("customTitle"))
            return
        if kind == "ai-title":
            facts.ai_title = _one_line(record.get("aiTitle"))
            return
        if record.get("isSidechain"):
            return
        if not facts.started_ms:
            facts.started_ms = record_time_ms(record)
        if not facts.entrypoint and isinstance(record.get("entrypoint"), str):
            facts.entrypoint = record["entrypoint"]
        if not facts.cwd and isinstance(record.get("cwd"), str) and record["cwd"]:
            facts.cwd = record["cwd"]
        elif _moved_to(record):
            facts.cwd = _moved_to(record)
        if self._parser is None:
            return
        if kind == USER:
            for message in self._parser.feed([line.decode("utf-8", errors="replace")]):
                if message.kind == USER:
                    facts.first_prompt = message.first_line(120)
                    self._parser = None
                    return
        if self.records >= _FIRST_PROMPT_RECORDS:
            self._parser = None


def _edge(handle, offset: int, size: int = 64) -> bytes:
    """The ``size`` bytes before ``offset``."""
    start = max(0, offset - size)
    handle.seek(start)
    return handle.read(offset - start)


def record_time_ms(record: dict) -> int:
    """A record's ``timestamp`` (ISO 8601, "Z" for UTC) in milliseconds since
    the epoch, or 0 if it has none that can be read."""
    return stamp_ms(record.get("timestamp"))


#: What an AI's turn is made of, for how long it took.
_WORK_KINDS = frozenset({ASSISTANT, QUESTION, PLAN, ERROR, INTERRUPTED, TOOL, TOOL_RESULT, THINKING})


def turn_length_ms(messages, turn: int) -> int:
    """How long turn ``turn`` took, from the times of its messages: from the
    one that started it to the last thing the AI did (#1014). 0 when that
    can't be told: no times, or something woke the AI after a reply (a timer,
    or background work finishing), which is hours later as often as not."""
    started = ended = 0
    answered = False
    for message in messages:
        if message.turn != turn:
            continue
        if message.kind == EVENT and answered:
            return 0
        if not started and message.kind in (USER, PEER):
            started = stamp_ms(message.timestamp)
        elif started and message.kind in _WORK_KINDS:
            ended = max(ended, stamp_ms(message.timestamp))
            answered = answered or message.kind == ASSISTANT
    return max(0, ended - started)


def stamp_ms(stamp) -> int:
    """An ISO 8601 time in milliseconds since the epoch, or 0."""
    if not isinstance(stamp, str) or not stamp:
        return 0
    try:
        moment = datetime.fromisoformat(stamp.replace("Z", "+00:00"))
    except ValueError:
        return 0
    if moment.tzinfo is None:
        moment = moment.replace(tzinfo=timezone.utc)
    return int(moment.timestamp() * 1000)


def _json_line(line: bytes) -> Optional[dict]:
    try:
        record = json.loads(line.decode("utf-8", errors="replace"))
    except ValueError:
        return None
    return record if isinstance(record, dict) else None


def _one_line(value) -> str:
    return " ".join(str(value or "").split())


class SessionFactsCache:
    """``SessionFacts`` for each transcript, remembered by file size and
    modification time and read on from where it left off, so a refresh
    reads only what was added. A terminal session's transcript is read at its
    start and its last ``_FACTS_TAIL`` bytes, not its middle. Claude Code only
    ever adds to a transcript; one that shrinks, or whose bytes before where
    reading stopped change, was replaced and is read again. For one caller at a time (the thread that gathers the session
    list): each file's reader isn't locked while it reads."""

    def __init__(self, chunk: int = _FACTS_CHUNK,
                 first_chunk: int = _FACTS_FIRST_CHUNK, tail: int = _FACTS_TAIL) -> None:
        self._chunk = chunk
        self._first_chunk = min(first_chunk, chunk)
        self._tail = tail
        self._lock = threading.Lock()
        self._readers: Dict[str, _FactsReader] = {}
        #: Bytes read from files (not answered from memory); for tests.
        self.bytes_read = 0

    def get(self, path: Path) -> Optional[SessionFacts]:
        """Its facts, or None when it can't be read."""
        name = str(path)
        with self._lock:
            reader = self._readers.get(name)
        try:
            info = os.stat(path)
            stamp = (info.st_size, info.st_mtime_ns)
            if reader is not None and reader.stamp == stamp:
                return reader.facts
            with open(path, "rb") as handle:
                if reader is not None and (info.st_size < reader.offset
                                           or _edge(handle, reader.offset) != reader.edge):
                    reader = None  # replaced: start over
                if reader is None:
                    reader = _FactsReader()
                if not reader.done:
                    self._read(handle, reader, info.st_size)
                reader.edge = _edge(handle, reader.offset)
            reader.stamp = stamp
            reader.facts.modified_ms = info.st_mtime_ns // 1_000_000
        except FileNotFoundError:
            with self._lock:
                self._readers.pop(name, None)
            return None
        except OSError:
            # Busy for a moment: keep what it said before.
            return reader.facts if reader is not None and reader.offset else None
        with self._lock:
            self._readers[name] = reader
        return reader.facts

    def _read(self, handle, reader: _FactsReader, size: int) -> None:
        handle.seek(reader.offset)
        while not reader.done:
            want = self._chunk if reader.facts.entrypoint else self._first_chunk
            data = handle.read(want)
            if not data:
                break
            end = data.rfind(b"\n")
            if end < 0:
                # One line longer than the piece read (a pasted log as the
                # first prompt): read the rest of it, once it's all written.
                data += handle.readline()
                if not data.endswith(b"\n"):
                    break
                end = len(data) - 1
            piece = data[:end + 1]
            reader.offset += len(piece)
            self.bytes_read += len(piece)
            reader.feed(piece)
            if (reader.head_read and not reader.done
                    and size - reader.offset > self._tail):
                # Its middle says nothing the end doesn't: skip to the end,
                # at the start of a line.
                # From the byte before, so a line starting just there is kept.
                handle.seek(size - self._tail - 1)
                handle.readline()
                reader.offset = handle.tell()
            else:
                handle.seek(reader.offset)

    def keep_only(self, paths: Iterable[Path]) -> None:
        """Forget files not in ``paths``: transcripts gone from the folder."""
        keep = {str(p) for p in paths}
        with self._lock:
            for name in [n for n in self._readers if n not in keep]:
                del self._readers[name]
