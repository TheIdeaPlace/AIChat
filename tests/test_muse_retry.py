"""Retry from Here for a Muse chat started here: a new chat forked from the
turn before your message, shaped like installed Muse Code 1.4.20.

Natively, session/fork with cutPoint.lastTurnId copies the history through
that completed turn, leaves the original untouched, and refuses an unfinished
turn (-32023 forkBoundaryInvalid). The fork starts in approval mode onRequest,
so it's set to promptUnmatched before anything can be sent. Synthetic only.
"""
import copy
import uuid

import pytest

from test_muse_execution import NATIVE_ID, REVIEWERS, Execution, owned, policy, record  # noqa: F401

from thechatplace.providers.muse_connection import MuseHistoryError, MuseRequestError
from thechatplace.providers.muse import _command_id

FORK_ID = "019a84c2-a1f0-7e3b-9c1e-0000000000f0"
TURN_A, TURN_B = _command_id(), _command_id()


class ForkHost(Execution):
    """The main chat with two finished turns, and the forks made from it."""

    def __init__(self):
        super().__init__()
        self.last_turn = {"turnId": TURN_B, "terminal": "completed"}
        self.items = [
            {"kind": "userMessage", "itemId": "u-a", "turnId": TURN_A, "revision": 1, "status": "completed",
             "text": "Synthetic first message."},
            {"kind": "agentMessage", "itemId": "r-a", "turnId": TURN_A, "revision": 1, "status": "completed",
             "text": "Synthetic first reply."},
            {"kind": "userMessage", "itemId": "u-b", "turnId": TURN_B, "revision": 1, "status": "completed",
             "text": "Synthetic second message."},
            {"kind": "agentMessage", "itemId": "r-b", "turnId": TURN_B, "revision": 1, "status": "completed",
             "text": "Synthetic second reply."}]
        self.fork = None
        self.refuse_cut = False

    def request(self, method, params, *, limit=None):
        sid = params.get("sessionId")
        if sid == NATIVE_ID and method == "session/read" and not params.get("excludeItems"):
            result = super().request(method, params)
            result["history"] = {"mode": "inline", "snapshot": None, "items": copy.deepcopy(self.items)}
            return result
        if method == "session/fork":
            self.messages.append((method, copy.deepcopy(params)))
            assert sid == NATIVE_ID and uuid.UUID(params["commandId"]).version == 7
            assert set(params) <= {"sessionId", "commandId", "cutPoint", "excludeItems"}
            if self.refuse_cut:  # True: -32023; or the code to refuse with
                raise MuseRequestError(-32023 if self.refuse_cut is True else self.refuse_cut)
            self.fork = {"sessionId": FORK_ID, "status": "idle", "activeTurnId": None, "kind": "root",
                         "forkedFrom": {"sessionId": NATIVE_ID},
                         "approvalMode": {"mode": "onRequest"},
                         "permissionState": copy.deepcopy(self.session["permissionState"])}
            return {"session": copy.deepcopy(self.fork), "viewCursor": "v:1", "pendingRequests": [],
                    "history": {"mode": "inline", "items": []}}
        if sid == FORK_ID:
            self.messages.append((method, copy.deepcopy(params)))
            if method == "session/setApprovalMode":
                assert params["mode"] in ("promptUnmatched", "allowAll")
                self.fork["approvalMode"] = {"mode": params["mode"]}
                return {"commandId": params["commandId"], "status": "accepted", "applyOutcome": "completed",
                        "effectiveMode": copy.deepcopy(self.fork["approvalMode"])}
            if method == "session/setPermissionProfile":
                self.fork.update(policy(params["profileId"]))
                return {"commandId": params["commandId"], "status": "accepted", "applyOutcome": "completed",
                        "permissionState": copy.deepcopy(self.fork["permissionState"])}
            if method == "session/read":
                return {"session": copy.deepcopy(self.fork), "viewCursor": "v:1", "pendingRequests": [],
                        "history": {"mode": "inline", "items": []}}
            raise AssertionError(method)
        return super().request(method, params)


@pytest.fixture
def host(owned):
    owned.execution = ForkHost()
    return owned


def key(item_id):
    return f"muse:{NATIVE_ID}:{item_id}"


def test_retry_forks_at_the_turn_before_your_message(host):
    own = record(host)
    copy_ = host.retry(own, key("u-b"), "Synthetic chat (retry)")
    fork = [p for m, p in host.execution.messages if m == "session/fork"]
    assert fork == [{"sessionId": NATIVE_ID, "commandId": fork[0]["commandId"],
                     "cutPoint": {"lastTurnId": TURN_A}, "excludeItems": True}]
    assert copy_.cli_session_id == FORK_ID and copy_.provider == "muse" and copy_.started
    assert copy_.title == "Synthetic chat (retry)" and copy_.cwd == own.cwd
    assert host.execution.fork["approvalMode"]["mode"] == "promptUnmatched"
    host.prepare(copy_)  # sending is allowed: the fork passes the policy check
    assert not any(m == "turn/start" for m, _ in host.execution.messages)  # nothing sent for you


def test_retry_from_the_first_message_starts_a_new_chat(host):
    own = record(host)
    copy_ = host.retry(own, key("u-a"), "Synthetic chat (retry)")
    assert not any(m == "session/fork" for m, _ in host.execution.messages)
    assert [m for m, _ in host.execution.messages].count("session/start") == 2  # the original and this
    assert copy_.cli_session_id != FORK_ID and copy_.title == "Synthetic chat (retry)"


def test_retry_keeps_the_originals_permission_profile(host):
    own = record(host)
    host.set_mode(own, ":read-only")
    copy_ = host.retry(own, key("u-b"), "Synthetic chat (retry)")
    assert host.execution.fork["permissionState"]["profileId"] == ":read-only"
    assert copy_.provider_options == {"muse_profile": ":read-only"}
    host.prepare(copy_)


@pytest.mark.parametrize("item", ["r-b", "not-there"])
def test_only_your_own_message_can_be_retried(host, item):
    own = record(host)
    with pytest.raises(MuseHistoryError, match="your own messages"):
        host.retry(own, key(item), "Synthetic chat (retry)")
    assert not any(m == "session/fork" for m, _ in host.execution.messages)


def test_another_chats_message_is_refused(host):
    own = record(host)
    with pytest.raises(MuseHistoryError):
        host.retry(own, "muse:another-chat:u-b", "Synthetic chat (retry)")
    assert not any(m == "session/fork" for m, _ in host.execution.messages)


def test_an_unfinished_turn_is_refused_with_why(host):
    own = record(host)
    host.execution.refuse_cut = True
    host.execution.session.update(status="running", activeTurnId=TURN_B)  # its turn runs on
    with pytest.raises(MuseHistoryError, match="still running"):
        host.retry(own, key("u-b"), "Synthetic chat (retry)")



@pytest.mark.parametrize("item,cut", [("r-a", TURN_A), ("u-b", TURN_B), ("r-b", TURN_B)])
def test_branch_copies_through_the_whole_turn_of_the_message(host, item, cut):
    """session/fork's cut is inclusive (native): a branch keeps the message's turn."""
    own = record(host)
    copy_ = host.branch(own, key(item), "Synthetic chat (branch)")
    fork = [p for m, p in host.execution.messages if m == "session/fork"]
    assert [f["cutPoint"] for f in fork] == [{"lastTurnId": cut}]
    assert copy_.cli_session_id == FORK_ID and copy_.title == "Synthetic chat (branch)"
    assert host.execution.fork["approvalMode"]["mode"] == "promptUnmatched"
    host.prepare(copy_)
    assert not any(m == "turn/start" for m, _ in host.execution.messages)


def test_branch_keeps_the_originals_permission_profile(host):
    own = record(host)
    host.set_mode(own, ":read-only")
    copy_ = host.branch(own, key("r-a"), "Synthetic chat (branch)")
    assert copy_.provider_options == {"muse_profile": ":read-only"}
    host.prepare(copy_)


@pytest.mark.parametrize("item", ["not-there"])
def test_only_your_messages_and_replies_can_be_branched_from(host, item):
    own = record(host)
    with pytest.raises(MuseHistoryError, match="one of Muse Code's replies"):
        host.branch(own, key(item), "Synthetic chat (branch)")
    assert not any(m == "session/fork" for m, _ in host.execution.messages)


def test_branching_from_an_unfinished_turn_is_refused_with_why(host):
    own = record(host)
    host.execution.refuse_cut = True
    host.execution.session.update(status="running", activeTurnId=TURN_B)  # its turn runs on
    with pytest.raises(MuseHistoryError, match="still running"):
        host.branch(own, key("r-b"), "Synthetic chat (branch)")


def test_stop_doesnt_wait_for_a_copy_of_the_same_chat(host):
    """Branch from an earlier turn while a later one runs, then Stop: Stop
    doesn't wait for the copy to be made (#701)."""
    import threading
    own = record(host)
    making, release = threading.Event(), threading.Event()
    forward = host.execution.request

    def slow_fork(method, params, *, limit=None):
        if method == "session/fork":
            making.set()
            assert release.wait(5)
        return forward(method, params)
    host.execution.request = slow_fork
    brancher = threading.Thread(target=lambda: host.branch(own, key("r-a"), "Synthetic chat (branch)"))
    brancher.start()
    try:
        assert making.wait(5)
        stopped = []
        stopper = threading.Thread(target=lambda: stopped.append(host.stop(own)))
        stopper.start()
        stopper.join(1)
        assert stopped == ["idle"]  # answered while the copy is still being made
    finally:
        release.set()
        brancher.join(5)


EARLIER_ID = "earlier-1"


def _compacted(host):
    """The chat after a compaction, as installed 1.5.5 reads it: one
    earlierHistory item holding the messages before it, as role and text,
    with no turn of its own, then the compaction, then a turn after it."""
    host.execution.items = [
        {"kind": "earlierHistory", "itemId": EARLIER_ID, "revision": 1, "status": "completed",
         "earlierHistory": {"messages": [
             {"role": "user", "text": "Synthetic first message."},
             {"role": "assistant", "text": "Synthetic first reply."}]}},
        {"kind": "compaction", "itemId": "c-1", "turnId": TURN_A, "revision": 1, "status": "completed",
         "fallbackText": "Synthetic compaction."},
        {"kind": "userMessage", "itemId": "u-b", "turnId": TURN_B, "revision": 1, "status": "completed",
         "text": "Synthetic second message."},
        {"kind": "agentMessage", "itemId": "r-b", "turnId": TURN_B, "revision": 1, "status": "completed",
         "text": "Synthetic second reply."}]


@pytest.mark.parametrize("part", [0, 1])
def test_a_message_from_before_a_compaction_is_refused_saying_so(host, part):
    """Its key is the earlier history's part (muse:<chat>:<item>:<index>):
    it can't be copied from, so the refusal says why, rather than that it
    isn't one of yours (seen on 1.5.5, 2026-12-29)."""
    _compacted(host)
    own = record(host)
    actions = [host.branch] if part == 1 else [host.retry, host.branch]  # a reply isn't offered for Retry
    for action in actions:
        with pytest.raises(MuseHistoryError, match="before Muse Code compacted this chat"):
            action(own, key(f"{EARLIER_ID}:{part}"), "Synthetic chat (copy)")
    assert not any(m == "session/fork" for m, _ in host.execution.messages)


def test_retry_on_the_first_message_after_a_turnless_compaction_starts_no_empty_chat(host):
    """Kelly's December 30 review: with a compaction that has no turn ID,
    your first message after it is the first turn there is, but not the
    chat's first message. A new empty chat would drop all before it, so
    Retry says why it can't, and makes nothing (#701)."""
    _compacted(host)
    host.execution.items[1]["turnId"] = None
    own = record(host)
    host.execution.messages.clear()
    with pytest.raises(MuseHistoryError, match="first message since Muse Code compacted"):
        host.retry(own, key("u-b"), "Synthetic chat (retry)")
    assert not any(m in ("session/fork", "session/start") for m, _ in host.execution.messages)


def test_retry_on_a_first_message_after_only_a_notice_starts_a_new_chat(host):
    """Muse Code can put a notice before a chat's first message: never
    compacted, so Retry from Here makes a new chat as it always has (#701,
    batch 6 review)."""
    host.execution.items = [
        {"kind": "systemNotice", "itemId": "n-1", "turnId": None, "revision": 1,
         "status": "completed", "text": "Synthetic notice."},
        {"kind": "userMessage", "itemId": "u-b", "turnId": TURN_B, "revision": 1,
         "status": "completed", "text": "Synthetic first message."}]
    own = record(host)
    host.execution.messages.clear()
    copy_ = host.retry(own, key("u-b"), "Synthetic chat (retry)")
    # The fake gives every new chat the same ID: a new one is its start.
    assert copy_.title == "Synthetic chat (retry)"
    assert any(m == "session/start" for m, _ in host.execution.messages)
    assert not any(m == "session/fork" for m, _ in host.execution.messages)


def test_retry_is_refused_when_a_message_with_no_turn_comes_before(host):
    """Messages before yours with no turn to stop at would be lost from a new
    chat, whatever brought them: refused, as after a compaction (#701)."""
    host.execution.items = [
        {"kind": "agentMessage", "itemId": "a-0", "turnId": None, "revision": 1,
         "status": "completed", "text": "Synthetic earlier reply."},
        {"kind": "userMessage", "itemId": "u-b", "turnId": TURN_B, "revision": 1,
         "status": "completed", "text": "Synthetic message."}]
    own = record(host)
    host.execution.messages.clear()
    with pytest.raises(MuseHistoryError) as refused:
        host.retry(own, key("u-b"), "Synthetic chat (retry)")
    assert not any(m in ("session/fork", "session/start") for m, _ in host.execution.messages)
    # Never compacted: the reason given doesn't say it was.
    assert "compact" not in str(refused.value)


def _first_after(host, before):
    host.execution.items = [before, {
        "kind": "userMessage", "itemId": "u-b", "turnId": TURN_B, "revision": 1,
        "status": "completed", "text": "Synthetic first message."}]
    own = record(host)
    host.execution.messages.clear()
    return own


@pytest.mark.parametrize("status", ["inProgress", "completed", "somethingNew"])
def test_retry_is_refused_after_a_compaction_that_didnt_fail(host, status):
    """Only a failed or stopped compaction is known to have left everything:
    one still running, or with a status not known, may have folded what came
    before (#701). (One with no status at all isn't readable history: the
    chat doesn't show it, so it's no reason either way.)"""
    own = _first_after(host, {"kind": "compaction", "itemId": "c-0", "turnId": None,
                              "revision": 1, "status": status,
                              "fallbackText": "Synthetic compaction."})
    with pytest.raises(MuseHistoryError):
        host.retry(own, key("u-b"), "Synthetic chat (retry)")
    assert not any(m in ("session/fork", "session/start") for m, _ in host.execution.messages)


def test_retry_is_refused_when_a_tool_call_with_no_turn_comes_before(host):
    """A tool call with no turn would be lost from a new chat as a message
    would (#701)."""
    own = _first_after(host, {"kind": "toolCall", "itemId": "i-0", "callId": "c-0", "turnId": None,
                              "revision": 1, "status": "completed", "tool": "read_file",
                              "visibleOutput": "read"})
    with pytest.raises(MuseHistoryError):
        host.retry(own, key("u-b"), "Synthetic chat (retry)")
    assert not any(m in ("session/fork", "session/start") for m, _ in host.execution.messages)


def test_retry_after_only_a_retracted_message_starts_a_new_chat(host):
    """A retracted message isn't shown, so a new chat loses nothing (#701)."""
    own = _first_after(host, {"kind": "agentMessage", "itemId": "a-0", "turnId": None,
                              "revision": 1, "status": "completed", "retracted": True,
                              "text": "Synthetic retracted reply."})
    host.retry(own, key("u-b"), "Synthetic chat (retry)")
    assert any(m == "session/start" for m, _ in host.execution.messages)


def test_retry_after_only_a_stopped_compaction_starts_a_new_chat(host):
    """A compaction you stopped folded nothing (#701)."""
    own = _first_after(host, {"kind": "compaction", "itemId": "c-0", "turnId": None,
                              "revision": 1, "status": "cancelled",
                              "fallbackText": "Synthetic compaction."})
    host.retry(own, key("u-b"), "Synthetic chat (retry)")
    assert any(m == "session/start" for m, _ in host.execution.messages)


@pytest.mark.parametrize("kind", ["reasoning", "toolCallArguments"])
def test_retry_after_only_the_models_own_working_starts_a_new_chat(host, kind):
    """Reasoning, or a tool call's arguments as they stream, isn't part of the
    conversation a copy keeps: no reason to refuse (#701)."""
    own = _first_after(host, {"kind": kind, "itemId": "x-0", "turnId": None, "revision": 1,
                              "status": "completed", "text": "Synthetic working."})
    host.retry(own, key("u-b"), "Synthetic chat (retry)")
    assert any(m == "session/start" for m, _ in host.execution.messages)


def test_retry_reads_each_item_at_its_newest_revision(host):
    """As the chat shows them: a compaction that went on to fail, and a reply
    later retracted, are no reason to refuse (#701)."""
    host.execution.items = [
        {"kind": "compaction", "itemId": "c-0", "turnId": None, "revision": 1,
         "status": "inProgress", "fallbackText": "Synthetic compaction."},
        {"kind": "compaction", "itemId": "c-0", "turnId": None, "revision": 2,
         "status": "failed", "fallbackText": "Synthetic compaction."},
        {"kind": "agentMessage", "itemId": "a-0", "turnId": None, "revision": 1,
         "status": "completed", "text": "Synthetic reply."},
        {"kind": "agentMessage", "itemId": "a-0", "turnId": None, "revision": 2,
         "status": "completed", "retracted": True, "text": "Synthetic reply."},
        {"kind": "userMessage", "itemId": "u-b", "turnId": TURN_B, "revision": 1,
         "status": "completed", "text": "Synthetic first message."}]
    own = record(host)
    host.execution.messages.clear()
    host.retry(own, key("u-b"), "Synthetic chat (retry)")
    assert any(m == "session/start" for m, _ in host.execution.messages)


@pytest.mark.parametrize("before", [
    {"kind": "compaction", "itemId": "c-0", "turnId": None, "revision": 1,
     "fallbackText": "Synthetic compaction."},
    {"kind": "agentMessage", "itemId": "a-0", "turnId": None, "revision": "1",
     "status": "completed", "text": "Synthetic reply."}])
def test_retry_is_refused_when_something_before_cant_be_read(host, before):
    """An item before yours the chat can't read (no status, a bad revision)
    may be anything a copy would lose: doubtful is no (#701)."""
    own = _first_after(host, before)
    with pytest.raises(MuseHistoryError):
        host.retry(own, key("u-b"), "Synthetic chat (retry)")
    assert not any(m in ("session/fork", "session/start") for m, _ in host.execution.messages)


BAD_COMPACTION = {"kind": "compaction", "itemId": "c-0", "turnId": None, "revision": 1,
                  "fallbackText": "Synthetic compaction."}
FIRST = {"kind": "userMessage", "itemId": "u-b", "turnId": TURN_B, "revision": 1,
         "status": "completed", "text": "Synthetic first message."}


def test_retry_goes_by_a_later_version_that_can_be_read(host):
    """An item's first version can't be read, but its next says it failed:
    that's what the chat shows, and it folded nothing (#701)."""
    host.execution.items = [BAD_COMPACTION, dict(BAD_COMPACTION, revision=2, status="failed"), FIRST]
    own = record(host)
    host.execution.messages.clear()
    host.retry(own, key("u-b"), "Synthetic chat (retry)")
    assert any(m == "session/start" for m, _ in host.execution.messages)


@pytest.mark.parametrize("items", [
    # The version that can be read comes after your message, so isn't judged.
    [BAD_COMPACTION, FIRST, dict(BAD_COMPACTION, revision=2, status="completed")],
    # The version that can't be read is the later one: it may say anything.
    [dict(BAD_COMPACTION, status="failed"), dict(BAD_COMPACTION, revision=2), FIRST]])
def test_retry_is_refused_when_no_later_version_before_yours_can_be_read(host, items):
    host.execution.items = items
    own = record(host)
    host.execution.messages.clear()
    with pytest.raises(MuseHistoryError):
        host.retry(own, key("u-b"), "Synthetic chat (retry)")
    assert not any(m in ("session/fork", "session/start") for m, _ in host.execution.messages)


def test_retry_is_refused_when_an_unknown_item_with_no_turn_comes_before(host):
    """A kind this app doesn't know is shown by its fallback text: it's part
    of the chat, and a copy would lose it (#701)."""
    own = _first_after(host, {"kind": "somethingNew", "itemId": "x-0", "turnId": None,
                              "revision": 1, "status": "completed",
                              "fallbackText": "Synthetic new kind."})
    with pytest.raises(MuseHistoryError):
        host.retry(own, key("u-b"), "Synthetic chat (retry)")
    assert not any(m in ("session/fork", "session/start") for m, _ in host.execution.messages)


def test_retry_after_only_a_failed_compaction_starts_a_new_chat(host):
    """A compaction that failed left no earlier history: nothing is lost, so
    it's no reason to say the chat was compacted (#701)."""
    host.execution.items = [
        {"kind": "compaction", "itemId": "c-0", "turnId": None, "revision": 1,
         "status": "failed", "fallbackText": "Synthetic compaction."},
        {"kind": "userMessage", "itemId": "u-b", "turnId": TURN_B, "revision": 1,
         "status": "completed", "text": "Synthetic first message."}]
    own = record(host)
    host.execution.messages.clear()
    host.retry(own, key("u-b"), "Synthetic chat (retry)")
    assert any(m == "session/start" for m, _ in host.execution.messages)


def test_a_message_after_a_compaction_is_still_copied(host):
    _compacted(host)
    own = record(host)
    copy_ = host.branch(own, key("r-b"), "Synthetic chat (branch)")
    assert copy_.cli_session_id == FORK_ID
