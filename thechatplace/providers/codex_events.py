"""Typed streaming data; no UI calls, tool permissions or inference (#184)."""
from dataclasses import dataclass
import time
import hashlib
from ..tasklist import TaskStep
from .codex_tokens import CodexTokenUsage, decode_tokens


@dataclass(frozen=True)
class CodexTokenUsageEvent:
    thread_id: str
    turn_id: str
    usage: CodexTokenUsage


@dataclass(frozen=True)
class CodexEvent:
    kind: str
    thread_id: str
    turn_id: str
    item_id: str = ""
    text: str = ""
    status: str = ""
    plan: tuple = ()
    #: A file change's paths, once Codex says it was made (agent
    #: conversations pass them on with the reply).
    paths: tuple = ()
    part: int = 0
    sequence: int = 0
    #: A tool starting, as against Codex thinking or writing (#250).
    tool: bool = False
    #: Owned turns observed when a child notification arrived, never server-supplied.
    parent_turns: tuple = ()
    #: What Codex says a message is: "commentary", "partial_answer" or
    #: "final_answer". "" when it doesn't say, which is allowed.
    phase: str = ""


def _id(value):
    if not isinstance(value, str) or not value.strip() or len(value) > 256:
        raise ValueError("Invalid Codex event identity")
    return value


DISPLAY_NOTE = '\n[Display truncated; open the chat history to read the rest.]'


def _text(value, limit=256 * 1024):
    if not isinstance(value, str):
        raise ValueError("Invalid Codex event text")
    return value if len(value) <= limit else value[:max(0, limit-len(DISPLAY_NOTE))] + DISPLAY_NOTE[:limit]


def decode_event(method, params):
    """Known malformed events fail closed; future notification types are ignored.

    Keep IDs separate for interleaved chats. Final item text is authoritative,
    rather than assuming deltas describe the final reply. Backend error bodies
    are not copied into these displayable events.
    """
    if method == 'item/reasoning/summaryTextDelta':
        try:
            if not isinstance(params, dict) or type(params.get('summaryIndex')) is not int or not 0 <= params['summaryIndex'] < 128:
                return None
            return CodexEvent('reasoning_delta', _id(params.get('threadId')), _id(params.get('turnId')),
                _id(params.get('itemId')), _text(params.get('delta')), part=params['summaryIndex'])
        except ValueError:
            return None
    if method == 'error':
        if not isinstance(params, dict) or type(params.get('willRetry')) is not bool:
            return None
        try:
            thread, turn = _id(params.get('threadId')), _id(params.get('turnId'))
            error = params.get('error')
            if not isinstance(error, dict):
                return None
            # Fixed classifications only: server error messages can contain secrets.
            reason = error.get('codexErrorInfo')
            words = {'serverOverloaded': 'the service is busy',
                     'rateLimitExceeded': 'the service is limiting requests',
                     'usageLimitExceeded': 'a usage limit was reached'}
            reason = words.get(reason, 'the service request failed') if isinstance(reason, str) else 'the connection was interrupted'
            text = ('Codex is retrying: ' if params['willRetry'] else 'Codex reported an error: ') + reason + '.'
            return CodexEvent('retry' if params['willRetry'] else 'service_error', thread, turn, text=text)
        except ValueError:
            return None
    if method in ('item/autoApprovalReview/started', 'item/autoApprovalReview/completed'):
        # Display only: these notifications never authorize a local answer.
        # The installed app-server's experimental schema calls the payload
        # GuardianApprovalReview; its wire methods use autoApprovalReview (#358).
        if not isinstance(params, dict):
            return None
        try:
            thread, turn, review_id = (_id(params.get(key)) for key in ('threadId', 'turnId', 'reviewId'))
            if method.endswith('/started'):
                return CodexEvent('activity', thread, turn, review_id, 'Codex is reviewing a permission request.')
            review = params.get('review')
            if not isinstance(review, dict):
                return None
            status = review.get('status')
            labels = {'approved': 'allowed the request', 'denied': 'denied the request',
                      'timedOut': 'timed out; no approval was confirmed',
                      'aborted': 'stopped; no approval was confirmed'}
            if not isinstance(status, str) or status not in labels:
                return None
            text = 'Codex automatic review ' + labels[status] + '.'
            action = params.get('action')
            if isinstance(action, dict) and isinstance(action.get('command'), str):
                text += '\nCommand: ' + _text(action['command'], 4096)
            if isinstance(review.get('rationale'), str) and review['rationale'].strip():
                text += '\nReason: ' + _text(review['rationale'], 4096)
            return CodexEvent('auto_review', thread, turn, 'auto-review:' + review_id, text, status)
        except ValueError:
            return None
    if method == 'turn/plan/updated':
        # Optional display data must never break execution on a bad shape.
        if not isinstance(params, dict):
            return None
        try:
            thread_id, turn_id = _id(params.get('threadId')), _id(params.get('turnId'))
            plan = params.get('plan')
            if not isinstance(plan, list) or len(plan) > 256:
                return None
            steps = []
            states = {'pending': 'pending', 'inProgress': 'in_progress', 'completed': 'completed'}
            for entry in plan:
                if (not isinstance(entry, dict) or not isinstance(entry.get('step'), str)
                        or not entry['step'].strip() or len(entry['step']) > 4096
                        or not isinstance(entry.get('status'), str)):
                    return None
                steps.append((entry['step'], states.get(entry['status'], 'pending')))
            return CodexEvent('plan_updated', thread_id, turn_id, plan=tuple(steps))
        except ValueError:
            return None
    if method == 'thread/tokenUsage/updated':
        if not isinstance(params, dict):
            return None
        tokens = decode_tokens(params.get('tokenUsage'))
        if tokens is None:
            return None
        try:
            return CodexTokenUsageEvent(_id(params.get('threadId')), _id(params.get('turnId')), tokens)
        except ValueError:
            return None
    deltas = {"item/agentMessage/delta": "text_delta",
              "item/commandExecution/outputDelta": "tool_output_delta"}
    if method not in (*deltas, "turn/started", "turn/completed", "item/completed", "item/started"):
        return None
    if not isinstance(params, dict):
        raise ValueError("Invalid Codex event parameters")
    thread_id = _id(params.get("threadId"))
    if method in deltas:
        return CodexEvent(deltas[method], thread_id, _id(params.get("turnId")),
                          _id(params.get("itemId")), _text(params.get("delta")))
    if method in ("item/completed", "item/started"):
        item = params.get("item")
        if not isinstance(item, dict):
            raise ValueError("Invalid Codex completed item")
        if item.get('type') == 'contextCompaction' and method == 'item/completed':
            try:
                return CodexEvent('context_compacted', thread_id, _id(params.get('turnId')), _id(item.get('id')))
            except ValueError:
                return None
        if item.get('type') == 'reasoning' and method == 'item/completed':
            summary = item.get('summary')
            text = '\n\n'.join(s for s in summary if isinstance(s, str)) if isinstance(summary, list) else ''
            return CodexEvent('reasoning_completed', thread_id, _id(params.get('turnId')), _id(item.get('id')), _text(text))
        activity = {"reasoning": "Thinking.", "mcpToolCall": "Using an MCP tool.",
                    "webSearch": "Searching the web.", "commandExecution": "Running a command.",
                    "agentMessage": "Writing a reply."}
        if item.get("type") in activity and (method == "item/started" or item.get("type") != "agentMessage"):
            text = activity[item["type"]] if method == "item/started" else "Codex is working."
            if item["type"] == "commandExecution" and method == "item/started":
                command = " ".join(_text(item.get("command", "")).split())
                if command:
                    text = "Running command: " + command[:200]
            return CodexEvent("activity", thread_id, _id(params.get("turnId")),
                              _id(item.get("id")), text,
                              tool=(method == "item/started" and item["type"] in
                                    ("mcpToolCall", "webSearch", "commandExecution")))
        if item.get("type") == "fileChange":
            changes = item.get("changes")
            if not isinstance(changes, list):
                raise ValueError("Invalid Codex file changes")
            pieces, paths = [], []
            for change in changes[:128]:
                if not isinstance(change, dict):
                    raise ValueError("Invalid Codex file change")
                kind = change.get("kind")
                if not isinstance(kind, dict) or kind.get("type") not in ("add", "delete", "update"):
                    raise ValueError("Invalid Codex file change kind")
                path = _text(change.get("path"))
                if not path.strip():
                    raise ValueError("Invalid Codex file change path")
                heading = f"{kind['type'].capitalize()}: {path}"
                paths.append(path)
                if kind.get("move_path") is not None:
                    heading += "\nMove to: " + _text(kind["move_path"])
                    paths.append(_text(kind["move_path"]))
                pieces.append(heading + "\n" + _text(change.get("diff")))
            if len(changes) > 128:
                pieces.append(DISPLAY_NOTE)
            # Only a change that was made counts as changed: not one still
            # starting, nor one you declined or that failed.
            made = method == "item/completed" and item.get("status") in (None, "completed")
            return CodexEvent("file_changes", thread_id, _id(params.get("turnId")),
                              _id(item.get("id")), _text("\n\n".join(pieces)),
                              paths=tuple(p for p in paths if p.strip()) if made else ())
        if item.get("type") != "agentMessage" or method == "item/started":
            return None  # tool/question conversion is a separate checkpoint
        phase = item.get("phase")
        return CodexEvent("text_completed", thread_id, _id(params.get("turnId")),
                          _id(item.get("id")), _text(item.get("text")),
                          phase=phase if isinstance(phase, str) else "")
    turn = params.get("turn")
    if not isinstance(turn, dict):
        raise ValueError("Invalid Codex turn event")
    status = turn.get("status")
    allowed = ("inProgress",) if method == "turn/started" else ("completed", "failed", "interrupted")
    if status not in allowed:
        raise ValueError("Invalid Codex turn outcome")
    return CodexEvent("turn_started" if method == "turn/started" else "turn_completed",
                      thread_id, _id(turn.get("id")), status=status)


class CodexTurnBuffer:
    """One worker's reply state for an explicitly selected thread/turn pair.

    This is not an ownership or billing authorization. The future executor
    supplies IDs from its verified turn response, and handles tool activity
    separately. No restart or prompt retry is performed here.
    """
    MAX_ITEMS = 128
    MAX_TEXT = 1024 * 1024
    #: What shows that the message before it wasn't the end of the turn.
    _MORE_WORK = frozenset({'reasoning_delta', 'reasoning_completed', 'activity', 'file_changes',
                            'text_delta', 'text_completed'})

    def __init__(self, thread_id, turn_id):
        self.thread_id, self.turn_id = _id(thread_id), _id(turn_id)
        self.status = "inProgress"
        self.needs_reconciliation = False
        self._texts = {}
        self._final = set()
        #: Finished messages with more to come after them, in order: what
        #: Codex writes as it works, not its answer (#1013). And the finished
        #: one that may yet be either, as Codex didn't say.
        self.progress = ()
        self._maybe_answer = ''
        self._characters = 0
        self._file_changes = {}
        self._file_paths = {}
        self._file_characters = 0
        self.truncated = False
        self.started_at = time.monotonic()
        self.activity = "Codex is working."
        self.retry = ""
        self._reasoning = {}
        self._reasoning_final = set()
        self.tasks = ()
        self.plan_received = False
        self.review_notices = {}
        #: Counted for sounds (#250), since a state can reach the window merged with the next.
        self.tools_started = 0
        self.edits_made = 0
        self._child_tools = set()
        self._child_edits = set()

    @property
    def replies(self):
        return tuple(self._texts.items()) + ((("display-limit", DISPLAY_NOTE.strip()),) if self.truncated else ())

    @property
    def reasoning(self):
        return tuple((identity, '\n\n'.join(parts[i] for i in sorted(parts)))
                     for identity, parts in self._reasoning.items())

    @property
    def file_changes(self):
        return tuple(self._file_changes.items())

    @property
    def changed_paths(self):
        """Each file a change that was made touched, once, in order."""
        return tuple(dict.fromkeys(p for paths in self._file_paths.values() for p in paths))

    def disconnect(self):
        if self.status == "inProgress":
            self.status = "unknown"
            self.needs_reconciliation = True

    def apply(self, event):
        if not isinstance(event, CodexEvent):
            raise ValueError("Invalid Codex event")
        if event.kind == 'auto_review':
            # A completed review may follow the turn's terminal notification.
            if (event.thread_id, event.turn_id) != (self.thread_id, self.turn_id):
                return False
            if event.item_id in self.review_notices:
                return False
            if len(self.review_notices) >= 128:
                self.review_notices.pop(next(iter(self.review_notices)))
            self.review_notices[event.item_id] = event.text
            return True
        child_activity = event.kind in ("subagent_tool", "subagent_edit")
        if ((event.thread_id, event.turn_id) != (self.thread_id, self.turn_id)
                or (self.status != "inProgress"
                    and not (child_activity and self.status == "completed"))):
            return False
        if event.kind in ('subagent_tool', 'subagent_edit'):
            seen = self._child_tools if event.kind == 'subagent_tool' else self._child_edits
            if event.item_id in seen or len(seen) >= self.MAX_ITEMS:
                return False
            seen.add(event.item_id)
            if event.kind == 'subagent_tool':
                self.tools_started += 1
                if self.status == 'inProgress':
                    self.activity = 'A Codex subagent is using a tool.'
            else:
                self.edits_made += 1
                if self.status == 'inProgress':
                    self.activity = 'A Codex subagent changed a file.'
            return True
        if (self._maybe_answer and event.item_id and event.item_id != self._maybe_answer
                and event.kind in self._MORE_WORK):
            self.progress += (self._maybe_answer,)
            self._maybe_answer = ''
        if event.kind in ('reasoning_delta', 'reasoning_completed'):
            if event.item_id in self._reasoning_final:
                return False
            if event.item_id not in self._reasoning and len(self._reasoning) >= 128:
                return False
            parts = self._reasoning.setdefault(event.item_id, {})
            previous = dict(parts)
            if event.kind == 'reasoning_completed':
                parts.clear()
                self._reasoning_final.add(event.item_id)
            part = event.part if event.kind == 'reasoning_delta' else 0
            if type(part) is not int or not 0 <= part < 128:
                return False
            used = sum(len(s) for p in self._reasoning.values() for s in p.values())
            parts[part] = parts.get(part, '') + event.text[:max(0, self.MAX_TEXT - used)]
            self.retry = ''
            self.activity = 'Thinking.'
            return parts != previous
        if event.kind in ('retry', 'service_error'):
            changed = self.activity != event.text
            self.activity = event.text
            self.retry = event.text if event.kind == 'retry' else ''
            return changed
        self.retry = ''
        if event.kind == 'plan_updated':
            # There are no native step IDs. Text plus occurrence survives a
            # reorder without inventing continuity for renamed steps (#318).
            occurrences, tasks = {}, []
            for subject, status in event.plan:
                occurrence = occurrences.get(subject, 0)
                occurrences[subject] = occurrence + 1
                identity = hashlib.sha256(subject.encode('utf-8')).hexdigest() + ':' + str(occurrence)
                tasks.append(TaskStep(identity, subject, status=status))
            changed = not self.plan_received or self.tasks != tuple(tasks)
            self.tasks, self.plan_received = tuple(tasks), True
            return changed
        if event.kind == 'display_truncated':
            self.truncated = True
            return True
        if event.kind == "turn_completed":
            if event.status not in ("completed", "failed", "interrupted"):
                self.disconnect()
                raise ValueError("Invalid Codex terminal outcome")
            if event.status == "completed" and self._texts.keys() - self._final:
                self.truncated = True  # terminal identity is authoritative; refresh full history
            self.status = event.status
            return True
        if event.kind == "file_changes":
            try:
                item_id, text = _id(event.item_id), _text(event.text)
                if item_id not in self._file_changes and len(self._file_changes) >= self.MAX_ITEMS:
                    self.truncated = True
                    return True
                remaining = max(0, self.MAX_TEXT - self._file_characters + len(self._file_changes.get(item_id, "")))
                if len(text) > remaining:
                    self.truncated = True
                    text = text[:remaining]
                self._file_characters += len(text) - len(self._file_changes.get(item_id, ""))
                self._file_changes[item_id] = text
                if event.paths and not self._file_paths.get(item_id):
                    self.edits_made += 1
                self._file_paths[item_id] = tuple(event.paths)
                self.activity = "Reviewing file changes."
                return True
            except ValueError:
                self.disconnect()
                raise
        if event.kind == "activity":
            try:
                _id(event.item_id)
                self.activity = _text(event.text)
                if event.tool:
                    self.tools_started += 1
                return True
            except ValueError:
                self.disconnect()
                raise
        if event.kind not in ("text_delta", "text_completed"):
            return False
        try:
            item_id, text = _id(event.item_id), _text(event.text)
        except ValueError:
            self.disconnect()
            raise
        if item_id in self._final:
            return False  # completed item is authoritative, including late deltas
        previous = self._texts.get(item_id, "")
        replacement = previous + text if event.kind == "text_delta" else text
        # Keep finished answers available for background speech even after a
        # long commentary stream. Diffs have their own independent budget.
        if event.kind == 'text_completed':
            for old_id in tuple(self._texts):
                if (len(self._texts) < self.MAX_ITEMS or item_id in self._texts) and (
                        self._characters - len(previous) + len(replacement) <= self.MAX_TEXT):
                    break
                if old_id == item_id:
                    continue
                self._characters -= len(self._texts.pop(old_id))
                self._final.discard(old_id)
                self.truncated = True
        if item_id not in self._texts and len(self._texts) >= self.MAX_ITEMS:
            self.truncated = True
            return True
        remaining = max(0, self.MAX_TEXT - self._characters + len(previous))
        if len(replacement) > remaining:
            self.truncated = True
            replacement = replacement[:remaining]
        characters = self._characters - len(previous) + len(replacement)
        self._texts[item_id] = replacement
        self.activity = "Writing a reply."
        self._characters = characters
        if event.kind == "text_completed":
            self._final.add(item_id)
            if event.phase == 'commentary':
                self.progress += (item_id,)
            elif not event.phase:
                self._maybe_answer = item_id
        return replacement != previous or event.kind == "text_completed"
