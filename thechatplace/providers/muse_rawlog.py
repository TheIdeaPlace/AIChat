"""A Muse Code chat's tool calls rebuilt from its raw log (#701), for the part
of a chat before a compaction, which ``session/read`` no longer has.

After a compaction, ``session/read`` keeps the earlier conversation's
messages (``earlierHistory``) but not its tool calls, and the view is reset
too. The raw log keeps every record. It's read through Muse Code's protocol
(``log/page``, with the experimental ``rawLog`` capability asked for when
connecting), never from Muse Code's files. Checked on installed 1.4.24
(2026-12-04) against the history of 78 chats never compacted: the rebuild
matched every file change and command of 77 exactly. The other one had a
command Muse Code left running in the background, whose rebuilt result is
what Muse Code said when it moved it there. 15 older chats refuse log/page
with an internal error; they show what session/read keeps.

- A turn is a run's ``started`` record; some turns have no user-intent
  record, and a compaction starts no run.
- A tool call is in ``assistant_tool_calls_committed`` (call id, name,
  arguments as the history has them); its result in
  ``tool_result_batch_committed``, by call id.
- How it ended is ``tool_batch.effect.terminal``'s outcome: failed when it,
  or its task's terminal kind, is failed. A shell or file call that never
  started an effect was refused. A call never answered is left out, as the
  history leaves it out.

Calls come out in the history's item shape, so ``muse_changes`` reads both
the same way. No wx.
"""
from __future__ import annotations

from typing import Dict, List

#: Records per page (the most log/page serves) and pages per read: a bound
#: on one read, as a chat's log only grows.
PAGE = 1000
MAX_PAGES = 200
#: Tools that run as effects, so one that never started was refused. Others
#: (write_todos, request_user_input) never have effect records.
RUN_AS_EFFECTS = ("powershell", "bash", "shell", "sh", "zsh", "cmd", "edit_file", "write_file",
                  "read_file", "search")


def _dict(value) -> dict:
    return value if isinstance(value, dict) else {}


def _iso(microseconds) -> str:
    """A record's recorded_at (microseconds since 1970) as the history's time."""
    if type(microseconds) is not int or microseconds <= 0:
        return ""
    from datetime import datetime, timezone
    try:
        stamp = datetime.fromtimestamp(microseconds / 1_000_000, timezone.utc)
    except (OverflowError, OSError, ValueError):
        return ""
    return stamp.isoformat().replace("+00:00", "Z")


def _failed(outcome) -> bool:
    outcome = _dict(outcome)
    if outcome.get("kind") == "failed":
        return True
    return _dict(_dict(outcome.get("task_completion")).get("terminal")).get("kind") == "failed"


class RawLogRebuild:
    """A chat's tool calls, rebuilt from its raw log a page at a time; it
    keeps its place, so only new records are read next time."""

    def __init__(self) -> None:
        self.position = None  # log/page's "from": after the last record read
        self.turn = 0
        self._calls: Dict[str, dict] = {}
        self._order: List[str] = []
        self._started = set()
        self._outcomes: Dict[str, object] = {}
        #: Each call's task, and the tasks that were cancelled: a command sent
        #: to the background and then stopped has no terminal outcome, but its
        #: task's cancellation (checked on 1.4.24; the history says failed).
        self._call_tasks: Dict[str, str] = {}
        self._cancelled = set()
        #: Sub-agents by id, and which turn each run is.
        self._subagents: Dict[str, dict] = {}
        self._run_turns: Dict[str, int] = {}

    def _subagent(self, sub_id) -> dict:
        return self._subagents.setdefault(sub_id, {"kind": "subagent", "subagentId": sub_id})

    def _feed_subagent(self, record, payload) -> None:
        """A sub-agent's records (checked on 1.4.24 against 24 sub-agents in
        8 chats): spawn_accepted has its name (agent_path), task (objective),
        role, depth, workflow and parent run; child_session_bound its chat;
        status_updated its control status, which result_ready finishes."""
        body = _dict(payload.get("record"))
        sub_id = body.get("subagent_id")
        if not isinstance(sub_id, str) or not sub_id:
            return
        sub, kind = self._subagent(sub_id), body.get("kind")
        if kind == "spawn_accepted":
            sub.update(agentPath=body.get("agent_path"), objective=body.get("objective"),
                       role=body.get("role"), depth=body.get("depth"),
                       workflowRunId=body.get("workflow_run_id"),
                       turn=self._run_turns.get(body.get("parent_run_id"), self.turn),
                       recordedAt=_iso(record.get("recorded_at")), status="inProgress")
        elif kind == "child_session_bound":
            sub["childSessionId"] = body.get("child_session_id")
        elif kind == "status_updated":
            sub["controlStatus"] = body.get("control_status")
        elif kind == "result_ready":
            sub["resultReady"] = True

    def feed(self, records) -> None:
        for record in records:
            if not isinstance(record, dict) or "sequence" not in record:
                continue  # a retained-gap marker
            payload = _dict(record.get("payload"))
            ptype = str(record.get("payload_type") or "")
            if ptype.startswith("subagent.control."):
                self._feed_subagent(record, payload)
                continue
            if ptype == "runtime.retained_fact":
                # A workflow Muse Code recovered after it was cut off: its
                # sub-agents still in flight are recoveryPending, as
                # session/read infers them ("crash_inferred").
                fact = _dict(payload.get("record"))
                if fact.get("payload_type") == "workflow.execution.recovery_outcome":
                    for child in _dict(fact.get("payload")).get("in_flight_children") or ():
                        child_id = _dict(child).get("child_id")
                        if isinstance(child_id, str) and child_id:
                            self._subagent(child_id)["recovering"] = True
                continue
            if ptype.startswith("tool_batch.effect"):
                effect = _dict(payload.get("record"))
                if effect.get("kind") == "started":
                    self._started.add(effect.get("call_id"))
                    if isinstance(effect.get("task_id"), str):
                        self._call_tasks[effect.get("call_id")] = effect["task_id"]
                elif effect.get("kind") == "terminal":
                    self._outcomes[effect.get("call_id")] = effect.get("outcome")
                continue
            event = _dict(payload.get("event"))
            if payload.get("kind") == "task" and event.get("kind") == "cancelled":
                self._cancelled.add(event.get("task_id"))
                continue
            if payload.get("kind") != "run":
                continue
            kind = event.get("kind")
            if kind == "started":
                self.turn += 1
                if isinstance(payload.get("run_id"), str):
                    self._run_turns[payload["run_id"]] = self.turn
            elif kind == "assistant_tool_calls_committed":
                for call in event.get("tool_calls") or ():
                    call = _dict(call)
                    call_id = call.get("call_id")
                    if isinstance(call_id, str) and call_id and call_id not in self._calls:
                        self._calls[call_id] = {"kind": "toolCall", "tool": call.get("name"),
                                                "args": call.get("args"), "visibleOutput": None,
                                                "turn": self.turn, "callId": call_id}
                        self._order.append(call_id)
            elif kind == "tool_result_batch_committed":
                for result in event.get("results") or ():
                    call = self._calls.get(_dict(result).get("tool_call_id"))
                    if call is not None and isinstance(result.get("text"), str):
                        call["visibleOutput"] = result["text"]

    def items(self) -> List[dict]:
        """Each answered tool call, in order, with ``status`` and ``turn``."""
        found = []
        for call_id in self._order:
            call = dict(self._calls[call_id])
            if call["visibleOutput"] is None:
                continue  # never answered: the history leaves these out
            if call_id not in self._started and call["tool"] in RUN_AS_EFFECTS:
                call["status"] = "rejected"  # refused before it ran
            elif call_id not in self._outcomes and self._call_tasks.get(call_id) in self._cancelled:
                call["status"] = "failed"  # stopped while it ran
            else:
                call["status"] = "failed" if _failed(self._outcomes.get(call_id)) else "completed"
            found.append(call)
        return found

    def subagents(self) -> List[dict]:
        """Each sub-agent with a chat of its own, in the history's subagent
        item shape, ``turn`` the parent's turn that started it."""
        found = []
        for sub in self._subagents.values():
            if not isinstance(sub.get("childSessionId"), str) or "turn" not in sub:
                continue
            sub = dict(sub)
            if sub.pop("resultReady", False):
                sub["controlStatus"] = "resultReady"
            elif sub.pop("recovering", False):
                sub["controlStatus"] = "recoveryPending"
                sub["reason"] = "crash_inferred"
            found.append(sub)
        return found

    def read(self, connection, native_id: str) -> None:
        """Read the chat's new records. Raises what log/page raises: refused
        (rawLog not granted, or an older chat's log Muse Code can't serve)."""
        for _ in range(MAX_PAGES):
            params = {"sessionId": native_id, "stream": {"kind": "session", "id": native_id},
                      "limit": PAGE}
            if self.position is not None:
                params["from"] = self.position
            page = connection.request("log/page", params)
            records = page.get("records") if isinstance(page, dict) else None
            if not isinstance(records, list) or not records:
                return
            self.feed(records)
            cursor = page.get("nextCursor")
            if not isinstance(cursor, dict) or cursor.get("after") is None:
                return
            self.position = cursor["after"]
            if len(records) < PAGE:
                return
