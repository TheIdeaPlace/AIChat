"""Tool calls from before a compaction, rebuilt from Muse Code's raw log
(#701). Records are synthetic, shaped as installed Muse Code 1.4.24 writes
them (checked natively 2026-12-04); no Muse Code runs."""
import json
import os

import pytest

from thechatplace.providers.muse import (EARLIER_TOOLS_NOTE, EARLIER_TOOLS_REBUILT, MuseReader,
                                         fill_earlier, transcript_from_muse)
from thechatplace.providers.muse_connection import MuseHistoryError, MuseRequestError
from thechatplace.providers.muse_rawlog import RawLogRebuild

NATIVE = "019a84c2-a1f0-7e3b-9c1e-0000000000d0"
FOLDER = os.path.abspath("synthetic-work")
_seq = [0]


def record(payload_type, payload):
    _seq[0] += 1
    return {"schema_version": 1, "id": f"r{_seq[0]}", "stream": {"kind": "session", "id": NATIVE},
            "sequence": _seq[0], "recorded_at": 0, "record_type": "event", "durability": "durable",
            "causation_id": None, "payload_type": payload_type, "payload_schema_version": 1,
            "payload": payload}


def run(event):
    return record("runtime.session", {"kind": "run", "run_id": "run", "event": event})


def turn(prompt="Synthetic message."):
    return run({"kind": "started", "prompt": prompt})


def calls(*pairs):
    return run({"kind": "assistant_tool_calls_committed", "message_id": "m", "response_id": "r",
                "tool_calls": [{"id": f"fc_{cid}", "call_id": cid, "name": name,
                                "args": json.dumps(args)} for cid, name, args in pairs]})


def results(*pairs):
    return run({"kind": "tool_result_batch_committed", "batch_id": "b",
                "results": [{"tool_call_index": i, "tool_call_id": cid, "text": text}
                            for i, (cid, text) in enumerate(pairs)]})


def effect(cid, kind, outcome=None):
    body = {"kind": kind, "effect_id": "e", "call_id": cid, "task_id": "t"}
    if outcome is not None:
        body["outcome"] = outcome
    return record(f"tool_batch.effect.{kind}", {"kind": "tool_batch_effect", "run_id": "run",
                                                "record": body})


DONE = {"kind": "completed", "task_completion": {"kind": "complete"}, "output_ref_count": 0}
FAILED_TASK = {"kind": "completed", "task_completion": {"kind": "terminal",
                                                        "terminal": {"kind": "failed", "reason": "x"}}}
EDIT_RESULT = "edited\nchanged lines: line 2\n--- original\n+++ updated\n@@\n-beta\n+gamma\n"
COMMAND_RESULT = json.dumps({"exit_code": 1, "terminal_status": "failed", "output": "Not found."})


def log():
    """Two turns before a compaction: a write and an edit, then a command
    that failed, a refused one and one never answered."""
    return [
        record("runtime.user_intent.accepted", {"surface": "main"}),
        turn(),
        calls(("c1", "write_file", {"path": "notes.txt", "content": "alpha\nbeta\n"})),
        effect("c1", "started"), effect("c1", "terminal", DONE),
        results(("c1", "wrote 11 bytes to notes.txt")),
        calls(("c2", "edit_file", {"path": "notes.txt", "find": "beta", "replace": "gamma"})),
        effect("c2", "started"), effect("c2", "terminal", DONE),
        results(("c2", EDIT_RESULT)),
        turn(),  # no user-intent record: some turns have none
        calls(("c3", "powershell", {"command": "Get-Item x", "description": "Look"}),
              ("c4", "powershell", {"command": "Remove-Item y"})),
        effect("c3", "started"), effect("c3", "terminal", FAILED_TASK),
        results(("c3", COMMAND_RESULT), ("c4", "The user declined.")),  # c4 never started
        calls(("c5", "read_file", {"path": "a.txt"})),  # never answered
        {"marker": "retained-gap"},
    ]


def test_tool_calls_their_turns_and_how_each_ended():
    rebuild = RawLogRebuild()
    rebuild.feed(log())
    got = [(c["callId"], c["tool"], c["turn"], c["status"]) for c in rebuild.items()]
    assert got == [("c1", "write_file", 1, "completed"), ("c2", "edit_file", 1, "completed"),
                   ("c3", "powershell", 2, "failed"), ("c4", "powershell", 2, "rejected")]
    assert rebuild.items()[1]["visibleOutput"] == EDIT_RESULT


def test_an_internal_tool_without_effects_isnt_counted_refused():
    rebuild = RawLogRebuild()
    rebuild.feed([turn(), calls(("t1", "write_todos", {"todos": []})), results(("t1", "ok"))])
    assert rebuild.items()[0]["status"] == "completed"


class Host:
    """Serves session/read and log/page a page at a time."""

    def __init__(self, items, records, refuse=None):
        self.items, self.records, self.refuse, self.pages = items, records, refuse, []

    def request(self, method, params, *, limit=None):
        if method == "session/read":
            return {"session": {"sessionId": NATIVE, "workspaceRoot": FOLDER}, "viewCursor": "v:1",
                    "history": {"mode": "inline", "snapshot": None, "items": self.items}}
        assert method == "log/page" and params["stream"] == {"kind": "session", "id": NATIVE}
        if self.refuse is not None:
            raise MuseRequestError(self.refuse)
        self.pages.append(params.get("from"))
        start = params.get("from") or 0
        batch = [r for r in self.records if r.get("sequence", start + 1) > start][:params["limit"]]
        last = max((r["sequence"] for r in batch if "sequence" in r), default=None)
        return {"records": batch,
                "nextCursor": {"stream": params["stream"], "after": last} if batch else None}


COMPACTED = [
    {"kind": "earlierHistory", "itemId": "eh", "turnId": None, "revision": 1, "status": "completed",
     "earlierHistory": {"messages": [{"role": "user", "text": "Write notes."},
                                     {"role": "assistant", "text": "Written."},
                                     {"role": "user", "text": "Check them."},
                                     {"role": "assistant", "text": "One check failed."}]}},
    {"kind": "compaction", "itemId": "cp", "turnId": None, "revision": 1, "status": "completed",
     "fallbackText": "Compacted."},
    {"kind": "userMessage", "itemId": "u3", "turnId": "t3", "revision": 1, "status": "completed",
     "text": "Carry on."},
    {"kind": "toolCall", "itemId": "i6", "callId": "c6", "turnId": "t3", "revision": 1,
     "status": "completed", "tool": "edit_file", "visibleOutput": "edited",
     "args": json.dumps({"path": "b.txt", "find": "x", "replace": "y"})}]


def after_compaction():
    """The raw log goes on after the compaction, with the history's own call."""
    return log() + [turn(), calls(("c6", "edit_file", {"path": "b.txt", "find": "x", "replace": "y"})),
                    effect("c6", "started"), effect("c6", "terminal", DONE), results(("c6", "edited"))]


def test_a_compacted_chat_lists_its_earlier_changes_and_commands_in_their_turns():
    reader = MuseReader(Host(COMPACTED, after_compaction()), NATIVE)
    reader.refresh()
    t = reader.transcript
    assert [(os.path.basename(e.path), e.turn, e.tool) for e in t.edits] == [
        ("notes.txt", 1, "write_file"), ("notes.txt", 1, "edit_file"), ("b.txt", 3, "edit_file")]
    assert t.edits[1].hunks[0].old_start == 2  # Muse Code's own diff, line number and all
    assert [(c.command, c.turn, c.failed) for c in t.commands] == [
        ("Get-Item x", 2, True), ("Remove-Item y", 2, True)]
    note = next(m for m in t.messages if m.text == EARLIER_TOOLS_REBUILT)
    assert all(c.key == note.key for c in t.commands)  # Lists goes to where they were


def test_the_raw_log_is_read_once_and_then_only_whats_new():
    host = Host(COMPACTED, after_compaction())
    reader = MuseReader(host, NATIVE)
    reader.refresh()
    first = list(host.pages)
    reader.refresh()
    assert host.pages[len(first)] == reader._raw.position  # from where it got to
    assert len(reader.transcript.edits) == 3  # nothing counted twice


def test_without_the_raw_log_a_compacted_chat_shows_what_muse_kept():
    host = Host(COMPACTED, after_compaction(), refuse=-32603)  # an older chat's log
    reader = MuseReader(host, NATIVE)
    reader.refresh()
    assert any(m.text == EARLIER_TOOLS_NOTE for m in reader.transcript.messages)
    assert [os.path.basename(e.path) for e in reader.transcript.edits] == ["b.txt"]
    reader.refresh()
    assert reader._raw_refused  # not asked again for this chat


class Flaky(Host):
    """Fails log/page once, as a dropped connection or a timeout would."""

    def __init__(self, *args, fail_on=1, **kwargs):
        super().__init__(*args, **kwargs)
        self.calls, self.fail_on = 0, fail_on

    def request(self, method, params, *, limit=None):
        if method == "log/page":
            self.calls += 1
            if self.calls == self.fail_on:
                raise MuseHistoryError("Muse Code wasn't reachable just now.")
        return super().request(method, params, limit=limit)


def test_one_failed_raw_log_read_keeps_the_earlier_changes_shown():
    """Kelly's December 30 review: a read that fails once, not a refusal,
    leaves what was rebuilt on show, and the log is read again next time
    (#701)."""
    host = Flaky(COMPACTED, after_compaction(), fail_on=2)
    reader = MuseReader(host, NATIVE)
    reader.refresh()
    assert len(reader.transcript.edits) == 3
    reader.refresh()  # this read fails
    assert len(reader.transcript.edits) == 3 and not reader._raw_refused
    reader.refresh()
    assert host.calls >= 3 and len(reader.transcript.edits) == 3


def test_a_first_raw_log_read_that_fails_once_is_tried_again():
    host = Flaky(COMPACTED, after_compaction(), fail_on=1)
    reader = MuseReader(host, NATIVE)
    reader.refresh()
    assert not reader._raw_refused
    reader.refresh()
    assert len(reader.transcript.edits) == 3


class AlwaysFails(Host):
    """A read that fails the same way every time (a long log timing out)."""

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.calls = 0

    def request(self, method, params, *, limit=None):
        if method == "log/page":
            self.calls += 1
            raise MuseHistoryError("Muse Code took too long to answer.")
        return super().request(method, params, limit=limit)


def test_a_raw_log_read_that_keeps_failing_stops_being_asked():
    """Retried after a failure, but not without end: each try can hold up the
    chat's refresh, so after a few in a row it isn't asked again while the
    chat is open (#701, batch 6 review)."""
    host = AlwaysFails(COMPACTED, after_compaction())
    reader = MuseReader(host, NATIVE)
    for _ in range(6):
        reader.refresh()
    assert host.calls == 3 and reader._raw_refused


class FailsAfterFirst(Host):
    """Reads whole once, then fails every time."""

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.calls = 0

    def request(self, method, params, *, limit=None):
        if method == "log/page":
            self.calls += 1
            if self.calls > 1:
                raise MuseHistoryError("Muse Code took too long to answer.")
        return super().request(method, params, limit=limit)


def test_the_earlier_changes_stay_shown_once_the_raw_log_stops_being_asked():
    """Given up on after failing in a row, what was rebuilt before still
    shows: only the asking stops (#701, batch 6 review)."""
    host = FailsAfterFirst(COMPACTED, after_compaction())
    reader = MuseReader(host, NATIVE)
    for _ in range(6):
        reader.refresh()
    assert reader._raw_refused and host.calls == 4
    assert len(reader.transcript.edits) == 3


class OnePagePerRefresh(Host):
    """A long log: each refresh reads one more page, then the next times out."""

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.calls, self.failing = 0, True

    def request(self, method, params, *, limit=None):
        if method == "log/page":
            self.calls += 1
            if self.failing and self.calls % 2 == 0:
                raise MuseHistoryError("Muse Code took too long to answer.")
        return super().request(method, params, limit=limit)


def test_a_long_raw_log_read_further_each_time_isnt_given_up_on(monkeypatch):
    """Getting further on each try isn't failing the same way: it goes on."""
    from thechatplace.providers import muse_rawlog
    monkeypatch.setattr(muse_rawlog, "PAGE", 1)
    host = OnePagePerRefresh(COMPACTED, after_compaction())
    reader = MuseReader(host, NATIVE)
    for _ in range(6):
        reader.refresh()
    assert not reader._raw_refused and host.calls == 12


class RefusesFrom(Host):
    """Serves log/page until call ``refuse_on``, then answers -32603 (#701)."""

    def __init__(self, *args, refuse_on=2, **kwargs):
        super().__init__(*args, **kwargs)
        self.calls, self.refuse_on = 0, refuse_on

    def request(self, method, params, *, limit=None):
        if method == "log/page":
            self.calls += 1
            if self.calls >= self.refuse_on:
                raise MuseRequestError(-32603)
        return super().request(method, params, limit=limit)


def test_a_refusal_after_the_log_was_read_keeps_what_was_rebuilt():
    """-32603 is also Muse Code's internal error: said after the log was read,
    it stops the asking, but what was rebuilt stays shown (#701)."""
    host = RefusesFrom(COMPACTED, after_compaction(), refuse_on=2)
    reader = MuseReader(host, NATIVE)
    for _ in range(3):
        reader.refresh()
    assert reader._raw_refused and host.calls == 2
    assert len(reader.transcript.edits) == 3
    # Refused before anything new was read: the log read before is whole.
    assert any(m.text == EARLIER_TOOLS_REBUILT for m in reader.transcript.messages)


def test_a_refusal_part_way_through_keeps_the_pages_read_and_says_only_some(monkeypatch):
    """Refused after six pages, one a record: the write they hold stays
    listed, and the note says only some are (#701)."""
    from thechatplace.providers import muse as muse_provider
    from thechatplace.providers import muse_rawlog
    monkeypatch.setattr(muse_rawlog, "PAGE", 1)
    host = RefusesFrom(COMPACTED, after_compaction(), refuse_on=7)
    reader = MuseReader(host, NATIVE)
    reader.refresh()
    assert reader._raw_refused
    assert [os.path.basename(e.path) for e in reader.transcript.edits] == ["notes.txt", "b.txt"]
    texts = [m.text for m in reader.transcript.messages]
    assert muse_provider.EARLIER_TOOLS_PARTIAL in texts


def test_a_raw_log_never_read_says_the_earlier_tool_calls_werent_kept():
    """Given up on with nothing read, the note doesn't claim a list (#701)."""
    host = AlwaysFails(COMPACTED, after_compaction())
    reader = MuseReader(host, NATIVE)
    for _ in range(6):
        reader.refresh()
    texts = [m.text for m in reader.transcript.messages]
    assert EARLIER_TOOLS_NOTE in texts and EARLIER_TOOLS_REBUILT not in texts


def test_a_raw_log_read_part_way_says_only_some_are_listed(monkeypatch):
    """Still being read a page a refresh: only some are listed, and the note
    says so until the log's end is reached (#701)."""
    from thechatplace.providers import muse as muse_provider
    from thechatplace.providers import muse_rawlog
    monkeypatch.setattr(muse_rawlog, "PAGE", 1)
    host = OnePagePerRefresh(COMPACTED, after_compaction())
    reader = MuseReader(host, NATIVE)
    for _ in range(6):
        reader.refresh()
    texts = [m.text for m in reader.transcript.messages]
    assert muse_provider.EARLIER_TOOLS_PARTIAL in texts and EARLIER_TOOLS_REBUILT not in texts
    host.failing = False  # Muse Code answers again: the next read gets to the end
    reader.refresh()
    texts = [m.text for m in reader.transcript.messages]
    assert EARLIER_TOOLS_REBUILT in texts and len(reader.transcript.edits) == 3


class NoCursor(RefusesFrom):
    """A short log: one page, with no cursor after it."""

    def request(self, method, params, *, limit=None):
        page = super().request(method, params, limit=limit)
        if method == "log/page":
            page = dict(page, nextCursor=None)
        return page


def test_a_refusal_after_a_short_log_was_read_whole_keeps_it():
    """A log read in one page, with no cursor, has no place kept, but was
    read: a refusal after it doesn't drop what was rebuilt (#701)."""
    host = NoCursor(COMPACTED, after_compaction(), refuse_on=2)
    reader = MuseReader(host, NATIVE)
    reader.refresh()
    reader.refresh()
    assert reader._raw_refused and len(reader.transcript.edits) == 3
    assert not any(m.text == EARLIER_TOOLS_NOTE for m in reader.transcript.messages)


class FailsFromNow(Host):
    """Serves log/page until ``failing`` is set, then times out; ``allow``
    more pages are served first, if set."""

    failing, allow = False, 0
    error = MuseHistoryError("Muse Code took too long to answer.")

    def request(self, method, params, *, limit=None):
        if method == "log/page" and self.failing:
            if self.allow <= 0:
                raise self.error
            self.allow -= 1
        return super().request(method, params, limit=limit)


def test_a_read_that_fails_after_the_log_went_on_says_only_some_are_listed(monkeypatch):
    """Read to its end once, then the chat goes on and compacts again: a read
    that gets some of the new records and then fails may have missed the
    calls from before the newer compaction, so the note says they may not
    all be listed (#701)."""
    from thechatplace.providers import muse as muse_provider
    from thechatplace.providers import muse_rawlog
    # Without the gap marker, which this fake serves on every read.
    host = FailsFromNow(COMPACTED, [r for r in after_compaction() if "sequence" in r])
    reader = MuseReader(host, NATIVE)
    reader.refresh()
    assert any(m.text == EARLIER_TOOLS_REBUILT for m in reader.transcript.messages)
    host.records += [turn(), calls(("c7", "write_file", {"path": "c.txt", "content": "z\n"})),
                     effect("c7", "started"), effect("c7", "terminal", DONE),
                     results(("c7", "wrote 2 bytes to c.txt")), compaction_installed()]
    monkeypatch.setattr(muse_rawlog, "PAGE", 1)
    host.failing, host.allow = True, 1  # one new page, then a timeout
    reader.refresh()
    texts = [m.text for m in reader.transcript.messages]
    assert muse_provider.EARLIER_TOOLS_PARTIAL in texts and EARLIER_TOOLS_REBUILT not in texts


def compacted_again(**compaction):
    """The history once the chat has compacted a second time."""
    return [dict(COMPACTED[0], itemId="eh2"), dict(COMPACTED[1], itemId="cp2", **compaction)]


@pytest.mark.parametrize("error", [MuseHistoryError("Muse Code took too long to answer."),
                                   MuseRequestError(-32603)])
def test_a_newer_compaction_whose_log_isnt_read_isnt_said_to_be_listed(error):
    """Read to its end once, then the chat compacts again and the first
    request after it fails: the calls between the two are in neither the
    history nor the rebuild, so the note says they may not all be listed,
    after the asking stops as well (#701)."""
    from thechatplace.providers import muse as muse_provider
    host = FailsFromNow(COMPACTED, after_compaction())
    reader = MuseReader(host, NATIVE)
    reader.refresh()
    assert any(m.text == EARLIER_TOOLS_REBUILT for m in reader.transcript.messages)
    host.records += [compaction_installed()]
    host.items, host.failing, host.error = compacted_again(), True, error
    for _ in range(4):
        reader.refresh()
        texts = [m.text for m in reader.transcript.messages]
        assert muse_provider.EARLIER_TOOLS_PARTIAL in texts and EARLIER_TOOLS_REBUILT not in texts
    assert reader._raw_refused


def test_a_newer_compaction_is_said_to_be_listed_once_its_log_is_read():
    host = FailsFromNow(COMPACTED, after_compaction())
    reader = MuseReader(host, NATIVE)
    reader.refresh()
    host.records += [compaction_installed()]
    host.items, host.failing = compacted_again(), True
    reader.refresh()
    host.failing = False
    reader.refresh()
    assert any(m.text == EARLIER_TOOLS_REBUILT for m in reader.transcript.messages)


@pytest.mark.parametrize("status", ["inProgress", "failed", "cancelled"])
def test_a_compaction_that_folded_nothing_leaves_a_whole_log_whole(status):
    host = FailsFromNow(COMPACTED, after_compaction())
    reader = MuseReader(host, NATIVE)
    reader.refresh()
    host.items = COMPACTED + [compacted_again(status=status)[1]]
    host.failing = True
    reader.refresh()
    assert any(m.text == EARLIER_TOOLS_REBUILT for m in reader.transcript.messages)


class BadPage(Host):
    """Answers log/page with ``page``, as no log would."""

    page, calls = None, 0

    def request(self, method, params, *, limit=None):
        if method == "log/page" and self.page is not None:
            self.calls += 1
            return self.page
        return super().request(method, params, limit=limit)


@pytest.mark.parametrize("page", [{}, {"records": None}, {"records": [], "nextCursor": None}])
def test_an_answer_with_no_records_isnt_a_log_read_to_its_end(page):
    """A compacted chat's log has records: an answer without any is a read
    that failed, so nothing is said to be listed from it (#701)."""
    host = BadPage(COMPACTED, after_compaction())
    host.page = page
    reader = MuseReader(host, NATIVE)
    for _ in range(5):
        reader.refresh()
        assert not any(m.text == EARLIER_TOOLS_REBUILT for m in reader.transcript.messages)
    assert host.calls == 3 and reader._raw_refused
    assert any(m.text == EARLIER_TOOLS_NOTE for m in reader.transcript.messages)


def test_an_empty_page_after_a_whole_read_is_nothing_new():
    host = BadPage(COMPACTED, after_compaction())
    reader = MuseReader(host, NATIVE)
    reader.refresh()
    host.page = {"records": [], "nextCursor": None}
    for _ in range(4):
        reader.refresh()
    assert not reader._raw_refused
    assert any(m.text == EARLIER_TOOLS_REBUILT for m in reader.transcript.messages)


def test_reads_that_fail_with_nothing_new_leave_a_whole_log_whole():
    """Read to its end, then timeouts with nothing new read: nothing was
    missed, so the note stays, until the asking stops and after (#701)."""
    host = FailsFromNow(COMPACTED, after_compaction())
    reader = MuseReader(host, NATIVE)
    reader.refresh()
    host.failing = True
    for _ in range(4):
        reader.refresh()
        assert any(m.text == EARLIER_TOOLS_REBUILT for m in reader.transcript.messages)
    assert reader._raw_refused


def test_a_whole_log_with_no_earlier_calls_never_says_they_werent_kept():
    """No tool calls before the compaction, the log read to its end, then
    given up on: nothing was lost, so the note never says otherwise (#701)."""
    host = FailsFromNow(COMPACTED, [turn(), compaction_installed()])
    reader = MuseReader(host, NATIVE)
    reader.refresh()
    host.failing = True
    for _ in range(4):
        reader.refresh()
    assert not any(m.text == EARLIER_TOOLS_NOTE for m in reader.transcript.messages)


def test_a_first_read_that_fails_says_only_some_are_listed_while_still_asked():
    """The log is still being asked: its calls aren't gone for good, so the
    note doesn't say they weren't kept (#701)."""
    from thechatplace.providers import muse as muse_provider
    reader = MuseReader(Flaky(COMPACTED, after_compaction(), fail_on=1), NATIVE)
    reader.refresh()
    texts = [m.text for m in reader.transcript.messages]
    assert muse_provider.EARLIER_TOOLS_PARTIAL in texts and EARLIER_TOOLS_NOTE not in texts


def test_a_chat_never_compacted_never_reads_the_raw_log():
    host = Host(COMPACTED[2:], after_compaction())
    MuseReader(host, NATIVE).refresh()
    assert host.pages == []


def test_fill_earlier_skips_what_the_history_already_has():
    result = {"session": {"sessionId": NATIVE, "workspaceRoot": FOLDER}, "viewCursor": "v:1",
              "history": {"mode": "inline", "snapshot": None, "items": COMPACTED}}
    transcript = transcript_from_muse(result, NATIVE)
    rebuild = RawLogRebuild()
    rebuild.feed(after_compaction())
    fill_earlier(transcript, result, rebuild.items(), NATIVE)
    assert [os.path.basename(e.path) for e in transcript.edits].count("b.txt") == 1



# -- sub-agents, and a command stopped in the background (#701) -------------------------------

def control(kind, sub_id, **fields):
    return record(f"subagent.control.{kind}", {"kind": "subagent_control",
                                               "record": dict(kind=kind, subagent_id=sub_id, **fields)})


def started_run(run_id):
    return record("runtime.session", {"kind": "run", "run_id": run_id,
                                      "event": {"kind": "started", "prompt": "Go."}})


def spawned(sub_id, child, n, run_id):
    return [control("spawn_accepted", sub_id, agent_path=f"main/workflow-agent/{n}",
                    objective=f"Synthetic task {n}.", role="workflow-agent", depth=1,
                    workflow_run_id="wf", parent_run_id=run_id),
            control("child_session_bound", sub_id, child_session_id=child),
            control("status_updated", sub_id, control_status="running")]


def subagent_log():
    return ([started_run("run-1"), started_run("run-2")]
            + spawned("s1", "child-1", 1, "run-2") + [control("result_ready", "s1", text="No bugs.")]
            + spawned("s2", "child-2", 2, "run-2")
            + spawned("s3", "child-3", 3, "run-2")
            + [record("runtime.retained_fact", {"kind": "retained_runtime_fact", "record": {
                "payload_type": "workflow.execution.recovery_outcome",
                "payload": {"status": "manual_recovery",
                            "in_flight_children": [{"child_id": "s3"}]}}})])


def test_sub_agents_are_rebuilt_in_the_historys_shape_and_turns():
    rebuild = RawLogRebuild()
    rebuild.feed(subagent_log())
    found = {s["childSessionId"]: s for s in rebuild.subagents()}
    assert found["child-1"]["controlStatus"] == "resultReady"  # its result finishes it
    assert found["child-2"]["controlStatus"] == "running"
    assert found["child-3"]["controlStatus"] == "recoveryPending"  # a recovered workflow's
    assert found["child-3"]["reason"] == "crash_inferred"
    first = found["child-1"]
    assert (first["agentPath"], first["objective"], first["role"], first["turn"]) == (
        "main/workflow-agent/1", "Synthetic task 1.", "workflow-agent", 2)
    assert first["kind"] == "subagent"
    # recorded_at is microseconds since 1970, as on installed 1.4.24.
    from thechatplace.providers.muse_rawlog import _iso
    assert _iso(1796343148002080).startswith("2026-") and _iso(1796343148002080).endswith("Z")
    assert _iso(0) == "" and _iso(None) == ""


def test_a_command_stopped_in_the_background_failed():
    rebuild = RawLogRebuild()
    rebuild.feed([turn(),
                  calls(("c9", "powershell", {"command": "pytest -q"})),
                  record("tool_batch.effect.started", {"kind": "tool_batch_effect", "record": {
                      "kind": "started", "call_id": "c9", "task_id": "task-9"}}),
                  results(("c9", "Moved to the background.")),
                  record("runtime.session", {"kind": "task", "task_id": "task-9",
                                             "event": {"kind": "cancelled", "task_id": "task-9"}})])
    assert rebuild.items()[0]["status"] == "failed"


def test_a_compacted_chats_tracker_lists_its_earlier_sub_agents():
    from thechatplace.providers.muse_subagents import MuseSubagentTracker
    from thechatplace.subagents import DONE

    class Children(Host):
        def request(self, method, params, *, limit=None):
            if method == "session/read" and params["sessionId"] != NATIVE:
                return {"session": {"sessionId": params["sessionId"]}, "viewCursor": "v:1",
                        "history": {"mode": "inline", "snapshot": None, "items": [
                            {"kind": "userMessage", "itemId": "u", "revision": 1,
                             "status": "completed", "text": "Synthetic task."},
                            {"kind": "agentMessage", "itemId": "a", "revision": 1,
                             "status": "completed", "text": "No bugs."}]}}
            return super().request(method, params)

    host = Children(COMPACTED, log() + subagent_log())
    reader = MuseReader(host, NATIVE)
    reader.refresh()
    assert {s["childSessionId"] for s in reader.earlier_subagents} == {"child-1", "child-2", "child-3"}
    tracker = MuseSubagentTracker(reader)
    tracker.refresh()
    subs = {s.native_id: s for s in tracker.subagents(None, live=False)}
    assert subs["child-1"].status == DONE and subs["child-1"].name == "workflow-agent 1"
    assert subs["child-1"].turn == 4  # the log's own turns: two runs in log(), then two here
    assert subs["child-1"].report == "No bugs."


# -- review fixes: the compaction's place, turns, and settled sub-agents (#701) ---------------

def compaction_installed():
    return run({"kind": "context_compaction_installed"})


def steered_run(run_id):
    """A steered message's run: its prompt is empty; the inbox says whose it is."""
    return [record("runtime.session", {"kind": "run", "run_id": run_id, "event": {
                "kind": "inbox_item_drained", "item_id": "i",
                "delivery_snapshot": {"source": {"source": "user_steer"}, "disposition": "steer"}}}),
            record("runtime.session", {"kind": "run", "run_id": run_id,
                                       "event": {"kind": "started", "prompt": ""}})]


def workflow_result_run(run_id):
    """The run a workflow's result starts: no prompt, no user message."""
    return [record("runtime.session", {"kind": "run", "run_id": run_id, "event": {
                "kind": "inbox_item_drained", "item_id": "i",
                "delivery_snapshot": {"source": {"source": "background_task_terminal"},
                                      "disposition": "queue"}}}),
            record("runtime.session", {"kind": "run", "run_id": run_id,
                                       "event": {"kind": "started", "prompt": ""}})]


def test_a_steered_message_is_a_turn_and_a_workflows_result_isnt():
    rebuild = RawLogRebuild()
    rebuild.feed([started_run("run-1")] + workflow_result_run("run-2")
                 + spawned("s1", "child-1", 1, "run-2") + steered_run("run-3"))
    assert rebuild.turn == 2
    assert rebuild.subagents()[0]["turn"] == 1  # the workflow's run is still turn 1's


def test_only_what_came_before_the_compaction_is_rebuilt():
    rebuild = RawLogRebuild()
    rebuild.feed(log() + spawned("s1", "child-1", 1, "run") + [compaction_installed()]
                 + after_compaction()[len(log()):] + spawned("s2", "child-2", 2, "run"))
    assert "c6" not in {c["callId"] for c in rebuild.items()}  # the history's to show
    assert [s["childSessionId"] for s in rebuild.subagents()] == ["child-1"]


def test_a_cancel_without_a_task_marks_nothing_failed():
    rebuild = RawLogRebuild()
    rebuild.feed([turn(), calls(("c1", "write_todos", {"todos": []})), results(("c1", "Saved.")),
                  record("runtime.session", {"kind": "task", "event": {"kind": "cancelled"}})])
    assert rebuild.items()[0]["status"] == "completed"


def test_a_recovered_sub_agent_that_ran_on_isnt_stopped_unexpectedly():
    rebuild = RawLogRebuild()
    rebuild.feed(subagent_log() + [control("status_updated", "s3", control_status="running")])
    found = {s["childSessionId"]: s for s in rebuild.subagents()}
    assert found["child-3"]["controlStatus"] == "running" and "reason" not in found["child-3"]


def test_a_recovery_pending_sub_agent_is_failed_as_the_history_says():
    rebuild = RawLogRebuild()
    rebuild.feed(subagent_log())
    child = next(s for s in rebuild.subagents() if s["childSessionId"] == "child-3")
    assert (child["status"], child["controlStatus"], child["reason"]) == (
        "failed", "recoveryPending", "crash_inferred")


def test_a_sub_agent_whose_spawn_record_wasnt_read_is_still_listed():
    rebuild = RawLogRebuild()
    rebuild.feed([turn(), turn(), control("child_session_bound", "s9", child_session_id="child-9"),
                  control("result_ready", "s9")])
    (sub,) = rebuild.subagents()
    assert (sub["childSessionId"], sub["turn"], sub["controlStatus"]) == ("child-9", 2, "resultReady")


class Children(Host):
    """Serves each sub-agent's own chat too; ``active`` ones are working."""

    def __init__(self, items, records, active=()):
        super().__init__(items, records)
        self.active, self.child_reads = set(active), []

    def request(self, method, params, *, limit=None):
        if method == "session/read" and params["sessionId"] != NATIVE:
            self.child_reads.append(params["sessionId"])
            session = {"sessionId": params["sessionId"]}
            if params["sessionId"] in self.active:
                session["activeTurnId"] = "019a84c2-a1f0-7e3b-9c1e-0000000000f1"
            return {"session": session, "viewCursor": "v:1",
                    "history": {"mode": "inline", "snapshot": None, "items": [
                        {"kind": "userMessage", "itemId": "u", "revision": 1,
                         "status": "completed", "text": "Synthetic task."}]}}
        return super().request(method, params)


def test_after_a_compaction_sub_agent_turns_go_on_from_the_earlier_ones():
    from thechatplace.providers.muse_subagents import MuseSubagentTracker
    later = {"kind": "subagent", "itemId": "sa", "turnId": "t3", "revision": 1,
             "status": "inProgress", "controlStatus": "resultReady", "childSessionId": "child-new",
             "agentPath": "main/workflow-agent/1", "objective": "Later task."}
    host = Children(COMPACTED + [later], log() + subagent_log())
    reader = MuseReader(host, NATIVE)
    reader.refresh()
    tracker = MuseSubagentTracker(reader)
    tracker.refresh()
    turns = {s.native_id: s.turn for s in tracker.subagents(None, live=False)}
    assert turns["child-new"] == 3  # two earlier turns, then "Carry on."
    assert turns["child-new"] == reader.transcript.turns


def test_an_earlier_sub_agent_never_said_finished_is_stopped_and_not_read_again():
    from thechatplace.providers.muse_subagents import MuseSubagentTracker
    from thechatplace.subagents import RUNNING, STOPPED
    host = Children(COMPACTED, log() + subagent_log())
    reader = MuseReader(host, NATIVE)
    reader.refresh()
    tracker = MuseSubagentTracker(reader)
    tracker.refresh()
    subs = {s.native_id: s for s in tracker.subagents(None, live=True)}  # the chat is working
    assert subs["child-2"].status == STOPPED
    host.child_reads.clear()
    tracker.refresh()
    assert host.child_reads == []  # each settled: none read again
    host = Children(COMPACTED, log() + subagent_log(), active={"child-2"})
    reader = MuseReader(host, NATIVE)
    reader.refresh()
    tracker = MuseSubagentTracker(reader)
    tracker.refresh()
    subs = {s.native_id: s for s in tracker.subagents(None, live=True)}
    assert subs["child-2"].status == RUNNING  # its own chat is still working


def test_earlier_sub_agents_go_when_the_raw_log_is_refused():
    host = Children(COMPACTED, log() + subagent_log())
    reader = MuseReader(host, NATIVE)
    reader.refresh()
    assert reader.earlier_subagents
    host.refuse = -32603
    reader._raw = None  # as a new read from the start would
    reader.refresh()
    assert reader.earlier_subagents == ()


def test_utc_iso_is_shared_and_says_nothing_for_a_bad_time():
    from thechatplace.providers.base import utc_iso
    assert utc_iso(0) == "1970-01-01T00:00:00+00:00"
    assert utc_iso(0, zulu=True) == "1970-01-01T00:00:00Z"
    assert utc_iso(None) == utc_iso(True) == utc_iso(-1) == utc_iso(1e20) == ""


# -- prunedSubagents: Muse Code's own status for sub-agents a compaction pruned (#701) ------

class Pruned(Children):
    """session/read's prunedSubagents, as installed 1.4.25 serves them."""

    def __init__(self, items, records, pruned, **kw):
        super().__init__(items, records, **kw)
        self.pruned = pruned

    def request(self, method, params, *, limit=None):
        result = super().request(method, params)
        if method == "session/read" and params["sessionId"] == NATIVE and self.pruned is not None:
            result = dict(result, prunedSubagents=self.pruned)
        return result


def tracked(host):
    from thechatplace.providers.muse_subagents import MuseSubagentTracker
    reader = MuseReader(host, NATIVE)
    reader.refresh()
    tracker = MuseSubagentTracker(reader)
    tracker.refresh()
    return reader, {s.native_id: s for s in tracker.subagents(None, live=True)}


def test_muse_codes_own_status_is_used_for_a_pruned_sub_agent():
    from thechatplace.subagents import DONE, FAILED
    pruned = [{"sessionId": "child-1", "status": "failed"},
              {"sessionId": "child-2", "status": "completed", "label": "workflow-agent"},
              {"sessionId": "child-3", "status": "completed"}]
    reader, subs = tracked(Pruned(COMPACTED, log() + subagent_log(), pruned))
    # The log said finished, never said, and recovered; Muse Code's word wins.
    assert [subs[c].status for c in ("child-1", "child-2", "child-3")] == [FAILED, DONE, DONE]
    # The log still gives the name, task and turn.
    assert (subs["child-2"].name, subs["child-2"].description, subs["child-2"].turn) == (
        "workflow-agent 2", "Synthetic task 2.", 4)


def test_a_pruned_sub_agent_with_no_status_is_running_while_its_chat_works():
    from thechatplace.subagents import RUNNING, STOPPED
    pruned = [{"sessionId": "child-1"}, {"sessionId": "child-2"}]
    _reader, subs = tracked(Pruned(COMPACTED, log() + subagent_log(), pruned, active={"child-1"}))
    assert (subs["child-1"].status, subs["child-2"].status) == (RUNNING, STOPPED)


def test_pruned_sub_agents_are_listed_even_when_the_raw_log_is_refused():
    from thechatplace.subagents import DONE
    pruned = [{"sessionId": "child-7", "status": "completed", "label": "reviewer"},
              {"sessionId": "child-8", "status": "completed", "label": "main/workflow-agent/2"},
              {"sessionId": ""}, "not a sub-agent"]
    host = Pruned(COMPACTED, log() + subagent_log(), pruned)
    host.refuse = -32603  # an older chat's log
    reader, subs = tracked(host)
    assert reader._raw_refused
    assert sorted(subs) == ["child-7", "child-8"]
    assert (subs["child-7"].name, subs["child-7"].status, subs["child-7"].turn) == ("reviewer", DONE, 0)
    assert subs["child-8"].name == "workflow-agent 2"


def test_an_unknown_pruned_status_leaves_the_logs():
    from thechatplace.subagents import DONE
    pruned = [{"sessionId": "child-1", "status": "somethingNew"}]
    _reader, subs = tracked(Pruned(COMPACTED, log() + subagent_log(), pruned))
    assert subs["child-1"].status == DONE  # its result_ready
