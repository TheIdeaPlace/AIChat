"""A Muse Code chat's sub-agents (#701), from records shaped as installed
Muse Code 1.4.24 writes them (checked natively 2026-12-03). Synthetic only;
no Muse Code runs."""
import json

import pytest

from thechatplace.providers.muse_subagents import (FAILED_NOTE, STOPPED_NOTE, MuseSubagentTracker,
                                                   agent_name, report_of)
from thechatplace.subagents import DONE, FAILED, RUNNING, STOPPED

PARENT = "019a84c2-a1f0-7e3b-9c1e-0000000000a0"
CHILD_A = "019a84c2-a1f0-7e3b-9c1e-0000000000a1"
CHILD_B = "019a84c2-a1f0-7e3b-9c1e-0000000000a2"


def item(kind, ident, **fields):
    return {"kind": kind, "itemId": ident, "revision": 1, "status": "completed",
            "recordedAt": "2026-12-03T10:00:00Z", **fields}


def subagent(ident, child, n, control, **fields):
    return item("subagent", ident, status="inProgress", childSessionId=child, controlStatus=control,
                agentPath=f"main/workflow-agent/{n}", role="workflow-agent", depth=1,
                objective=f"Synthetic task {n}.", workflowRunId="run-1", turnId="t2", **fields)


def child_items(report=None, edit=False):
    items = [item("userMessage", "c-u", text="Synthetic task."),
             item("toolCall", "c-r", tool="read_file", args=json.dumps({"path": "a.txt"}),
                  visibleOutput="alpha")]
    if edit:
        items.append(item("toolCall", "c-e", tool="edit_file",
                          args=json.dumps({"path": "a.txt", "find": "alpha", "replace": "beta"}),
                          visibleOutput="edited"))
    if report is not None:
        items.append(item("toolCall", "c-s", tool="submit_result", args=json.dumps(report),
                          visibleOutput="ok"))
    items.append(item("agentMessage", "c-a", text="Finished."))
    return items


class Host:
    """Answers session/read for the parent and its sub-agents' chats."""

    def __init__(self, chats):
        self.chats, self.reads = chats, []

    def request(self, method, params, *, limit=None):
        assert method == "session/read" and params["excludeItems"] is False
        sid = params["sessionId"]
        self.reads.append(sid)
        if sid not in self.chats:
            raise RuntimeError("no such chat")
        return {"session": {"sessionId": sid, "workspaceRoot": "synthetic-work"}, "viewCursor": "v:1",
                "history": {"mode": "inline", "snapshot": None, "items": self.chats[sid]}}


class Reader:
    def __init__(self, connection, native_id):
        self.connection, self.native_id = connection, native_id


def tracker(chats):
    host = Host(chats)
    return MuseSubagentTracker(Reader(host, PARENT)), host


PARENT_ITEMS = [
    item("userMessage", "u1", text="First."), item("agentMessage", "a1", text="Hi."),
    item("userMessage", "u2", text="Review it."),
    subagent("s1", CHILD_A, 1, "resultReady"),
    subagent("s2", CHILD_B, 2, "running")]


def test_each_sub_agent_with_its_task_report_turn_and_counts():
    t, _host = tracker({PARENT: PARENT_ITEMS,
                        CHILD_A: child_items({"text": "No bugs.", "notes": "Checked a.txt."}),
                        CHILD_B: child_items()})
    t.refresh()
    first, second = t.subagents(None, live=True)
    assert (first.name, first.status, first.turn, first.provider) == ("workflow-agent 1", DONE, 2, "muse")
    assert first.prompt == "Synthetic task 1." and first.background and first.native_id == CHILD_A
    assert first.report == "No bugs.\n\nNotes:\nChecked a.txt."
    assert first.tool_calls == 2 and first.messages > first.tool_calls
    # Still working while the chat is: running, with no report yet but its last word.
    assert second.status == RUNNING and second.report == "Finished."


def test_a_running_one_is_stopped_once_the_chat_isnt_working():
    t, _host = tracker({PARENT: PARENT_ITEMS, CHILD_A: child_items(), CHILD_B: child_items()})
    t.refresh()
    stopped = t.subagents(None, live=False)[1]
    assert stopped.status == STOPPED and stopped.note == STOPPED_NOTE


@pytest.mark.parametrize("fields", [{"reason": "crash_inferred"}, {"status": "failed"}])
def test_one_muse_found_stopped_unexpectedly_failed(fields):
    items = [item("userMessage", "u1", text="Go."),
             subagent("s1", CHILD_A, 1, "recoveryPending" if "reason" in fields else "running")]
    items[1].update(fields)
    t, _host = tracker({PARENT: items, CHILD_A: child_items()})
    t.refresh()
    sub = t.subagents(None, live=True)[0]
    assert sub.status == FAILED and sub.note == FAILED_NOTE


def test_its_changes_are_marked_with_who_made_them_in_the_parents_turn():
    t, _host = tracker({PARENT: PARENT_ITEMS, CHILD_A: child_items(edit=True), CHILD_B: child_items()})
    t.refresh()
    edit = t.subagents(None, live=True)[0].edits[0]
    assert edit.by == "workflow-agent 1" and edit.turn == 2 and edit.path.endswith("a.txt")


def test_a_finished_one_is_read_once_and_a_running_one_each_time():
    t, host = tracker({PARENT: PARENT_ITEMS, CHILD_A: child_items(), CHILD_B: child_items()})
    t.refresh()
    t.refresh()
    assert host.reads.count(CHILD_A) == 1 and host.reads.count(CHILD_B) == 2


def test_one_whose_chat_cant_be_read_is_listed_from_what_the_parent_says():
    t, _host = tracker({PARENT: PARENT_ITEMS, CHILD_A: child_items()})  # CHILD_B missing
    t.refresh()
    sub = t.subagents(None, live=True)[1]
    assert sub.name == "workflow-agent 2" and sub.prompt == "Synthetic task 2."
    assert "couldn't be read" in sub.note and sub.messages == 0


def test_its_conversation_opens_read_only_on_the_same_connection():
    t, host = tracker({PARENT: PARENT_ITEMS, CHILD_A: child_items(), CHILD_B: child_items()})
    t.refresh()
    reader = t.open_conversation(t.subagents(None, live=True)[0])
    assert reader.connection is host and reader.native_id == CHILD_A


def test_names_and_reports():
    assert agent_name({"agentPath": "main/workflow-agent/3"}) == "workflow-agent 3"
    assert agent_name({"role": "reviewer"}) == "reviewer"
    assert report_of([item("toolCall", "s", tool="submit_result", args=json.dumps({"text": "Done."}))]) == "Done."
    assert report_of([item("agentMessage", "a", text="Nothing submitted.")]) == ""
