"""A stuck Muse Code holds up only the chat it's stuck on (#701, second
review): not the session list, whose rows are every provider's, and not
another chat's Stop. Synthetic host only."""
import copy
import threading
import time

import pytest

from test_muse_execution import (NATIVE_ID, Execution, approval, question, record)
from thechatplace.providers.base import Snapshot
from thechatplace.providers.muse import MuseOwnedChats, MuseProvider
from thechatplace.session_controller import SessionController
from thechatplace.sessions import IDLE, NEEDS_YOU, SORT_STATUS, WORKING

OTHER_ID = "019a84c2-a1f0-7e3b-9c1e-0000000000bb"


def _renamed(value, old, new):
    """``value`` with one chat's id for another's, all the way down."""
    if isinstance(value, dict):
        return {key: _renamed(item, old, new) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return type(value)(_renamed(item, old, new) for item in value)
    return new if value == old else value


class TwoChats(Execution):
    """Two chats on one host; listing the first one's requests gets stuck."""

    def __init__(self):
        super().__init__()
        self.second = Execution()
        self.stick = False
        self.stuck, self.release = threading.Event(), threading.Event()

    def request(self, method, params, *, limit=None):
        if params.get("sessionId") == OTHER_ID:
            return _renamed(self.second.request(method, _renamed(params, OTHER_ID, NATIVE_ID)),
                            NATIVE_ID, OTHER_ID)
        if self.stick and method == "approval/listPending":
            self.stuck.set()
            assert self.release.wait(10)
        return super().request(method, params)


@pytest.fixture
def stuck():
    """(chats, the chat whose check is stuck, another with a turn running)."""
    chats = MuseOwnedChats(TwoChats())
    chats.set_persistence(lambda record: None)
    first = record(chats)
    second = copy.deepcopy(first)
    second.cli_session_id = OTHER_ID
    chats.send(first, "Synthetic question")
    chats.send(second, "Synthetic question")
    chats.execution.stick = True
    poller = threading.Thread(target=lambda: chats.poll(first))
    poller.start()
    assert chats.execution.stuck.wait(5)
    yield chats, first, second
    chats.execution.release.set()
    poller.join(10)
    assert not poller.is_alive()


def _done_meanwhile(action, seconds=2):
    got = []
    worker = threading.Thread(target=lambda: got.append(action()), daemon=True)
    worker.start()
    worker.join(seconds)
    return got


def test_a_refresh_doesnt_wait_for_a_check_stuck_on_its_requests(stuck):
    chats, first, second = stuck

    class History:
        def request(self, method, params, *, limit=None):
            return {"sessions": [], "nextCursor": None}
    provider = MuseProvider(connection=History(), execution=chats.execution)
    provider._owned = chats
    controller = SessionController([provider])
    started = time.monotonic()
    rows = _done_meanwhile(lambda: controller.collect(
        lambda: Snapshot(), SORT_STATUS, owned=[first, second]))
    assert rows and time.monotonic() - started < 2


def test_another_chats_stop_doesnt_wait_for_a_check_stuck_on_its_requests(stuck):
    chats, _first, second = stuck
    assert _done_meanwhile(lambda: chats.stop(second)) == ["cancelling"]


def test_a_chats_own_stop_doesnt_wait_for_its_stuck_check(stuck):
    """The chat that's stuck is the one you'd most want to stop."""
    chats, first, _second = stuck
    assert _done_meanwhile(lambda: chats.stop(first)) == ["cancelling"]


class Unheld(Execution):
    """A host that notes any request made while the shared lock is held."""
    chats = None

    def __init__(self):
        super().__init__()
        self.held = []

    def request(self, method, params, *, limit=None):
        free = []

        def another_chat():
            got = self.chats._lock.acquire(timeout=.2)
            if got:
                self.chats._lock.release()
            free.append(got)
        if self.chats is not None:
            probe = threading.Thread(target=another_chat)
            probe.start()
            probe.join()
            if not free[0]:
                self.held.append(method)
        return super().request(method, params)


def _started(chats, own):
    chats.send(own, "Synthetic question")


def _asked(chats, own, kind):
    _started(chats, own)
    if kind == "approval":
        chats.execution.approvals = [approval()]
        return chats.pending_approvals(own)[0], None
    chats.execution.questions = [question()]
    return chats.pending_approvals(own)[0], [{"questionId": "folder", "selectedLabel": "One"}]


def _answer(chats, own, kind):
    asked, answers = _asked(chats, own, kind)
    chats.answer(own, asked, "allow", answers)


OPERATIONS = {
    "new_chat_choices": lambda chats, own: chats.new_chat_choices(),
    "prepare": lambda chats, own: chats.prepare(own),
    "send": lambda chats, own: chats.send(own, "Synthetic question"),
    "send a skill": lambda chats, own: chats.send(own, "/synthetic-plan Synthetic change"),
    "steer": lambda chats, own: (_started(chats, own), chats.steer(own, "Synthetic steer")),
    "compact": lambda chats, own: chats.compaction_state(own, chats.compact(own)),
    "models": lambda chats, own: chats.models(own),
    "set_model": lambda chats, own: chats.set_model(own, "synthetic-model-a"),
    "efforts": lambda chats, own: chats.efforts(own),
    "set_effort": lambda chats, own: chats.set_effort(own, "high"),
    "skills": lambda chats, own: chats.skills(own),
    "modes": lambda chats, own: chats.modes(own),
    "set_mode": lambda chats, own: chats.set_mode(own, ":read-only"),
    "tasks": lambda chats, own: chats.tasks(own),
    "stop_task": lambda chats, own: chats.stop_task(own, "synthetic-task"),
    "turn_result": lambda chats, own: chats.turn_result(own),
    "usage_events": lambda chats, own: chats.usage_events(own.cli_session_id),
    "plan_usage": lambda chats, own: chats.plan_usage(),
    "poll": lambda chats, own: chats.poll(own),
    "poll a running turn": lambda chats, own: (_started(chats, own), chats.poll(own)),
    "stop": lambda chats, own: (_started(chats, own), chats.stop(own)),
    "answer a permission": lambda chats, own: _answer(chats, own, "approval"),
    "answer a question": lambda chats, own: _answer(chats, own, "question"),
}


@pytest.mark.parametrize("name", OPERATIONS)
def test_no_request_is_made_while_the_shared_lock_is_held(name):
    execution = Unheld()
    chats = MuseOwnedChats(execution)
    chats.set_persistence(lambda record: None)
    own = record(chats)
    execution.chats = chats
    execution.messages.clear()
    OPERATIONS[name](chats, own)
    assert execution.messages, "asked nothing, so this shows nothing"
    assert execution.held == []


class SlowStart(Execution):
    """Starting a turn takes a while."""

    def __init__(self):
        super().__init__()
        self.starting, self.release = threading.Event(), threading.Event()

    def request(self, method, params, *, limit=None):
        if method == "turn/start":
            self.starting.set()
            assert self.release.wait(10)
        return super().request(method, params)


def test_a_chats_own_actions_still_go_one_at_a_time():
    """What the shared lock gave a chat, its own lock still does: a change of
    model waits for a send under way in the same chat."""
    chats = MuseOwnedChats(SlowStart())
    chats.set_persistence(lambda record: None)
    own = record(chats)
    sender = threading.Thread(target=lambda: chats.send(own, "Synthetic question"))
    sender.start()
    try:
        assert chats.execution.starting.wait(5)
        changer = threading.Thread(target=lambda: chats.set_model(own, "synthetic-model-a"))
        changer.start()
        changer.join(.3)
        assert changer.is_alive()
        assert not any(m == "session/setModel" for m, _ in chats.execution.messages)
    finally:
        chats.execution.release.set()
        sender.join(10)
        changer.join(10)
    assert chats._chat_locks == {}  # forgotten once nothing holds them


@pytest.mark.parametrize("taken", [True, False])
def test_a_check_during_a_send_in_the_same_chat_says_what_came_of_it(taken):
    """It can read "idle" just before the turn starts: that send is noticed,
    and the chat read again, so the turn isn't called over or unknown."""
    from thechatplace.providers.muse_connection import MuseRequestError
    chats = MuseOwnedChats(SlowStart())
    chats.set_persistence(lambda record: None)
    own = record(chats)
    if not taken:
        chats.execution.error = ("turn/start", MuseRequestError(-32000))

    def send():
        try:
            chats.send(own, "Synthetic question")
        except MuseRequestError:
            assert not taken
    sender = threading.Thread(target=send)
    sender.start()
    polled = []
    try:
        assert chats.execution.starting.wait(5)
        poller = threading.Thread(target=lambda: polled.append(chats.poll(own)))
        poller.start()
        poller.join(.3)
        assert not polled  # nothing said until the send is settled
    finally:
        chats.execution.release.set()
        sender.join(10)
        poller.join(10)
    assert polled[0]["state"] == ("running" if taken else "idle")
    assert polled[0]["notice"] == ""


class SlowAnswer(Execution):
    """Lists the chat's requests, then takes a while to say so, once."""

    def __init__(self):
        super().__init__()
        self.listed, self.release = threading.Event(), threading.Event()
        self.slow = False

    def request(self, method, params, *, limit=None):
        result = super().request(method, params)
        if self.slow and method == "approval/listPending":
            self.slow = False
            self.listed.set()
            assert self.release.wait(10)
        return result


def _checked_across(change, approvals=(), questions=()):
    """What a check says that listed these requests before ``change``."""
    chats = MuseOwnedChats(SlowAnswer())
    chats.set_persistence(lambda record: None)
    own = record(chats)
    chats.send(own, "Synthetic question")
    host = chats.execution
    host.approvals, host.questions, host.slow = list(approvals), list(questions), True
    got = []
    poller = threading.Thread(target=lambda: got.append(chats.poll(own)))
    poller.start()
    try:
        assert host.listed.wait(5)
        change(chats, own)
    finally:
        host.release.set()
        poller.join(10)
    return chats, own, got[0]


@pytest.mark.parametrize("asked", [{"approvals": [approval()]}, {"questions": [question()]}],
                         ids=["permission", "question"])
def test_a_check_doesnt_report_a_request_that_went_with_a_stopped_turn(asked):
    """Listed just before Stop, gone with the turn: the chat has stopped, so
    it doesn't need you, for a few seconds or at all."""
    def stopped(chats, own):
        assert chats.stop(own) == "cancelling"
        chats.execution.complete("cancelled")
        chats.execution.approvals, chats.execution.questions = [], []
    chats, own, update = _checked_across(stopped, **asked)
    assert (update["state"], update["pending"], update["terminal"]) == ("idle", (), "cancelled")
    assert chats.last_status(own) == IDLE


def test_a_check_reports_a_request_that_came_with_a_turn_started_meanwhile():
    """The other way round: nothing asked when it was listed, but the next
    turn, sent before the check ended, is waiting for you now."""
    def next_turn(chats, own):
        chats.execution.complete()
        chats.send(own, "Synthetic follow-up")
        chats.execution.approvals = [approval()]
    chats, own, update = _checked_across(next_turn)
    assert update["state"] == "waiting" and len(update["pending"]) == 1
    assert chats.last_status(own) == NEEDS_YOU


def test_stop_never_notes_an_older_status_over_a_checks_newer_one():
    """The turn can end, and a check say Idle, the moment Muse Code takes the
    Stop: Stop's own "Working" is noted before that check can be, not after."""
    chats = MuseOwnedChats(Execution())
    chats.set_persistence(lambda record: None)
    own = record(chats)
    chats.send(own, "Synthetic question")
    cancel = chats._stop_open

    def then_a_check(rec, result):
        said = cancel(rec, result)
        assert chats.last_status(rec) == WORKING  # cancelling: not over yet
        chats.execution.complete("cancelled")
        assert chats.poll(rec)["state"] == "idle"
        return said
    chats._stop_open = then_a_check
    assert chats.stop(own) == "cancelling"
    assert chats.last_status(own) == IDLE
