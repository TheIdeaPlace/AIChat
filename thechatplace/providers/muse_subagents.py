"""The sub-agents of a Muse Code chat (#701), for Tools, Subagents and the
Lists dialog's Subagents tab, shaped as Codex's (CodexSubagentTracker).

Read through the same read-only history connection as the chat: a workflow's
sub-agents each have a chat of their own (kind ``subagent``), not listed with
the others and never loaded. Checked on installed Muse Code 1.4.24
(2026-12-03), across 26 sub-agents and a workflow run natively:

- The parent's ``subagent`` item has ``childSessionId``, ``objective`` (its
  task), ``agentPath`` ("main/workflow-agent/2"), ``role``,
  ``workflowRunId`` and its ``turnId``.
- Its ``status`` stays ``inProgress`` after the work is done. Its
  ``controlStatus`` says how it went: ``running``, then ``resultReady``; or
  ``recoveryPending`` with ``reason`` ``crash_inferred`` when Muse Code found
  it had stopped. A ``running`` one whose chat is no longer working was left
  behind by a workflow that ended without saying so (nine in old chats).
- Its own chat starts with its task, has its tool calls and replies, and
  ends with a ``submit_result`` call whose ``text`` (and sometimes
  ``notes``) is its report.
- After a compaction, the history has no item for those from before it, but
  ``session/read`` lists them in ``prunedSubagents``: each one's chat
  (``sessionId``), ``label`` and ``status`` (``running``, ``completed`` or
  ``failed``; absent is running). That status is Muse Code's own, so it's the
  one used; the raw log adds the name, task and turn (``earlier_subagents``).
"""
from __future__ import annotations

import json
from dataclasses import replace
from typing import Dict, List, Optional

from ..subagents import DONE, FAILED, RUNNING, STOPPED, Subagent
from ..transcript import ASSISTANT, TOOL

#: More than any workflow seen (five agents); a bound on what's read.
MAX_SUBAGENTS = 256
STOPPED_NOTE = ("Muse Code never said this sub-agent finished; its workflow is no longer "
                "running.")
FAILED_NOTE = "Muse Code found this sub-agent had stopped unexpectedly."


def _text(value) -> str:
    return value if isinstance(value, str) else ""


def _latest(items) -> List[dict]:
    """Each item at its newest revision, in the order first seen."""
    folded: Dict[str, dict] = {}
    for item in items:
        if not isinstance(item, dict) or not isinstance(item.get("itemId"), str):
            continue
        old = folded.get(item["itemId"])
        if old is None or (type(item.get("revision")) is int
                           and item["revision"] > (old.get("revision") or 0)):
            folded[item["itemId"]] = item
    return list(folded.values())


def agent_name(item: dict) -> str:
    """"workflow-agent 2", from its agentPath, as Muse Code names it."""
    parts = [p for p in _text(item.get("agentPath")).split("/") if p and p != "main"]
    if len(parts) >= 2 and parts[-1].isdigit():
        return f"{parts[-2]} {parts[-1]}"
    return parts[-1] if parts else (_text(item.get("role")) or "Muse Code sub-agent")


def _earlier_turns(item: dict) -> int:
    """The turns in an earlierHistory item: its user messages, counted as
    the chat counts them (``transcript_from_muse``)."""
    earlier = item.get("earlierHistory")
    messages = earlier.get("messages") if isinstance(earlier, dict) else None
    return sum(1 for m in messages if isinstance(m, dict) and m.get("role") == "user"
               and isinstance(m.get("text"), str)) if isinstance(messages, list) else 0


def report_of(items: List[dict]) -> str:
    """Its report: submit_result's text, with its notes after."""
    for item in reversed(items):
        if item.get("kind") == "toolCall" and item.get("tool") == "submit_result":
            try:
                args = json.loads(item.get("args") or "{}")
            except (TypeError, ValueError):
                continue
            if isinstance(args, dict):
                text, notes = _text(args.get("text")).strip(), _text(args.get("notes")).strip()
                return text + (f"\n\nNotes:\n{notes}" if notes else "")
    return ""


#: prunedSubagents' statuses (absent reads as running), as the app's.
PRUNED_STATUS = {"running": RUNNING, "completed": DONE, "failed": FAILED}


def pruned_of(result) -> List[dict]:
    """session/read's ``prunedSubagents``: those with a chat, at most
    MAX_SUBAGENTS; [] for none or a shape this app doesn't know."""
    pruned = result.get("prunedSubagents") if isinstance(result, dict) else None
    if not isinstance(pruned, list):
        return []
    return [p for p in pruned if isinstance(p, dict) and _text(p.get("sessionId"))
            and (p.get("status") is None or isinstance(p.get("status"), str))][:MAX_SUBAGENTS]


def with_pruned(rebuilt, pruned) -> tuple:
    """The sub-agents from before a compaction: the raw log's (``rebuilt``,
    with their names, tasks and turns), each with Muse Code's own status from
    ``prunedSubagents``; then any it lists that the log didn't give (refused,
    or a log that doesn't have it), named by its label, in no known turn."""
    by_child = {_text(p.get("sessionId")): p for p in pruned}
    found, seen = [], set()
    for sub in rebuilt:
        child = _text(sub.get("childSessionId"))
        status = (by_child[child].get("status") or "running") if child in by_child else None
        found.append(dict(sub, prunedStatus=status) if status in PRUNED_STATUS else sub)
        seen.add(child)
    for p in pruned:
        child = _text(p.get("sessionId"))
        if child in seen:
            continue
        seen.add(child)
        label = _text(p.get("label"))
        item = {"kind": "subagent", "childSessionId": child, "turn": 0, "status": "inProgress",
                "subagentId": _text(p.get("subagentId"))}
        item["agentPath" if "/" in label else "role"] = label
        status = p.get("status") or "running"
        if status in PRUNED_STATUS:
            item["prunedStatus"] = status
        found.append(item)
    return tuple(found)


def status_of(item: dict) -> str:
    """Its status: Muse Code's own for one a compaction pruned, else by
    controlStatus; RUNNING may yet be STOPPED (``subagents``)."""
    if item.get("prunedStatus") in PRUNED_STATUS:
        return PRUNED_STATUS[item["prunedStatus"]]
    control = item.get("controlStatus")
    if control == "resultReady":
        return DONE
    if control == "recoveryPending" or item.get("status") == "failed" or item.get("reason"):
        return FAILED
    return RUNNING


class MuseSubagentTracker:
    """Reads a Muse Code chat's sub-agents; discovery grants no ownership."""

    def __init__(self, parent_reader):
        self.parent_reader = parent_reader
        self._rows: List[Subagent] = []
        #: Sub-agents that had finished when last read: not read again.
        self._done: Dict[str, Subagent] = {}

    def _read(self, native_id: str) -> dict:
        return self.parent_reader.connection.request(
            "session/read", {"sessionId": native_id, "excludeItems": False})

    def refresh(self) -> None:
        from .muse import _history_items, transcript_from_muse
        parent = self.parent_reader.native_id
        items = _latest(_history_items(self._read(parent)))
        listed, turn = [], 0
        for item in items:
            if item.get("kind") == "userMessage" and isinstance(item.get("text"), str):
                turn += 1
            elif item.get("kind") == "earlierHistory":
                # After a compaction its turns go on from the earlier ones, as
                # the chat's do, so they don't clash with the rebuilt ones.
                turn += _earlier_turns(item)
            elif item.get("kind") == "subagent":
                listed.append((item, turn, False))
        # After a compaction the history has none from before it: the
        # parent's reader rebuilt those from the raw log (#701), in the same
        # item shape, with their own turns.
        have = {_text(item.get("childSessionId")) for item, _turn, _before in listed}
        earlier = [(sub, sub.get("turn") or 0, True)
                   for sub in getattr(self.parent_reader, "earlier_subagents", ())
                   if isinstance(sub, dict) and _text(sub.get("childSessionId")) not in have]
        found = []
        for item, turn, before in earlier + listed:
            if len(found) >= MAX_SUBAGENTS:
                break
            child = _text(item.get("childSessionId"))
            if not child:
                continue
            if child in self._done:
                found.append(replace(self._done[child], turn=turn))
                continue
            name = agent_name(item)
            status = status_of(item)
            note = FAILED_NOTE if status == FAILED else ""
            messages, tool_calls, report, edits, finished, unreadable = 0, 0, "", [], "", 0
            try:
                result = self._read(child)
                if before and status == RUNNING and not _text((result.get("session") or {}).get("activeTurnId")):
                    # From before the compaction, never said finished, its own
                    # chat not working: stopped, even while the parent works.
                    status, note = STOPPED, STOPPED_NOTE
                child_items = _latest(_history_items(result))
                transcript = transcript_from_muse(result, child)
                messages = len(transcript.messages)
                tool_calls = sum(m.kind == TOOL for m in transcript.messages)
                report = report_of(child_items) or next(
                    (m.text for m in reversed(transcript.messages) if m.kind == ASSISTANT), "")
                # Sub-agents work in the chat's own folder ("shared"): their
                # changes are changes to your files, marked with who made them.
                edits = [replace(e, by=name, turn=turn) for e in transcript.edits]
                finished = transcript.last_time if status in (DONE, FAILED, STOPPED) else ""
                unreadable = transcript.unreadable_lines
            except Exception:  # noqa: BLE001 - listed from what the parent says
                note = "Its own conversation couldn't be read just now."
            sub = Subagent(child, agent_type=name, description=_text(item.get("objective")).strip(),
                           prompt=_text(item.get("objective")), status=status, note=note,
                           started=_text(item.get("recordedAt")), finished=finished,
                           messages=messages, tool_calls=tool_calls, report=report, edits=edits,
                           turn=turn, background=True, unreadable_lines=unreadable,
                           native_id=child, provider="muse")
            # Settled: not read again. A stopped one only from before the
            # compaction, as a later one's workflow may yet say how it went.
            if (status in (DONE, FAILED) or (before and status == STOPPED)) \
                    and not note.startswith("Its own"):
                self._done[child] = sub
            found.append(sub)
        self._rows = found

    def subagents(self, parent, live: bool) -> List[Subagent]:
        """The sub-agents read; one still marked running counts as stopped
        once the chat isn't working, as its workflow has ended (#701)."""
        if live:
            return list(self._rows)
        return [replace(s, status=STOPPED, note=s.note or STOPPED_NOTE) if s.status == RUNNING else s
                for s in self._rows]

    def open_conversation(self, sub: Subagent):
        """A separate read-only reader of its chat, as Codex's: the dialog and
        the list's refresh run on different workers."""
        from .muse import MuseReader
        if sub.provider != "muse" or not sub.native_id:
            raise ValueError("Not a Muse Code sub-agent")
        return MuseReader(self.parent_reader.connection, sub.native_id)
