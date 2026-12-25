"""One monitor for every Muse Code chat with a turn running (#701).

Each chat used to keep one of the window's three shared workers for its whole
turn, and the session list, Stop and permission answers use those same three:
three busy chats stopped them all. These tests drive the monitor's own steps
with a made-up clock, so no test waits on real time."""
import threading
import time
from concurrent.futures import ThreadPoolExecutor

import pytest

from thechatplace.muse_monitor import (BACKGROUND_SECONDS, COMPACTION_LIMIT, COMPACTION_SECONDS,
                                       POLL_SECONDS, UNKNOWN_SECONDS, MuseMonitor)


class Chat:
    def __init__(self, ident):
        self.cli_session_id = ident


def monitor(states, delivered, clock):
    """A monitor whose chats report ``states[ident]`` (a list, one per check)."""
    def work(record, entry):
        queue = states[record.cli_session_id]
        return queue.pop(0) if len(queue) > 1 else queue[0]
    return MuseMonitor(work, lambda record, update, token: delivered.append(
        (record.cli_session_id, update.get("state"))), clock=lambda: clock[0], start=False)


def test_every_chat_is_checked_by_the_one_monitor():
    clock, delivered = [0.0], []
    states = {name: [{"state": "running"}] for name in ("a", "b", "c")}
    m = monitor(states, delivered, clock)
    for name in states:
        assert m.watch(Chat(name)) is not None
    m.run_due()
    assert sorted(delivered) == [("a", "running"), ("b", "running"), ("c", "running")]


def test_a_chat_already_watched_isnt_watched_twice():
    clock, delivered = [0.0], []
    m = monitor({"a": [{"state": "running"}]}, delivered, clock)
    first = m.watch(Chat("a"))
    assert m.watch(Chat("a")) is None and m.token("a") is first
    m.run_due()
    assert delivered == [("a", "running")]


def test_running_chats_are_checked_often_and_background_work_less_often():
    clock, delivered = [0.0], []
    states = {"run": [{"state": "running"}],
              "bg": [{"state": "idle", "background": True}]}
    m = monitor(states, delivered, clock)
    m.watch(Chat("run"))
    m.watch(Chat("bg"))
    m.run_due()
    assert m.next_due() == POLL_SECONDS
    clock[0] = POLL_SECONDS
    delivered.clear()
    m.run_due()
    assert delivered == [("run", "running")]  # the background chat isn't due yet
    clock[0] = BACKGROUND_SECONDS
    delivered.clear()
    m.run_due()
    assert ("bg", "idle") in delivered


@pytest.mark.parametrize("state", ["idle", "completed", "failed"])
def test_a_turn_that_ended_is_no_longer_watched(state):
    clock, delivered = [0.0], []
    m = monitor({"a": [{"state": state}]}, delivered, clock)
    m.watch(Chat("a"))
    m.run_due()
    assert not m.watching("a") and m.next_due() is None
    assert m.watch(Chat("a")) is not None  # its next turn is watched afresh


def test_a_cancelled_chat_is_dropped_without_another_check():
    clock, delivered = [0.0], []
    m = monitor({"a": [{"state": "running"}]}, delivered, clock)
    m.watch(Chat("a")).set()
    m.run_due()
    assert delivered == [] and not m.watching("a")


def test_a_check_that_fails_reads_as_unknown_and_is_asked_again_later():
    """One failed check isn't the end of the turn: the chat stays watched,
    checked less often, so its status comes right once Muse Code answers."""
    clock, delivered = [0.0], []
    answers = [RuntimeError("synthetic"), {"state": "running"}]

    def flaky(record, entry):
        answer = answers.pop(0)
        if isinstance(answer, Exception):
            raise answer
        return answer
    m = MuseMonitor(flaky, lambda record, update, token: delivered.append(update),
                    clock=lambda: clock[0], start=False)
    m.watch(Chat("a"))
    m.run_due()
    assert delivered[0]["state"] == "unknown" and "notice" in delivered[0]
    assert m.watching("a") and m.next_due() == UNKNOWN_SECONDS
    clock[0] = UNKNOWN_SECONDS
    m.run_due()
    assert delivered[-1]["state"] == "running"


def test_an_unknown_turn_is_still_watched():
    clock, delivered = [0.0], []
    m = monitor({"a": [{"state": "unknown"}]}, delivered, clock)
    m.watch(Chat("a"))
    m.run_due()
    assert m.watching("a") and m.next_due() == UNKNOWN_SECONDS


def test_closing_cancels_every_chat_and_refuses_new_ones():
    clock, delivered = [0.0], []
    m = monitor({"a": [{"state": "running"}]}, delivered, clock)
    token = m.watch(Chat("a"))
    m.close()
    assert token.is_set() and m.watch(Chat("b")) is None


def test_three_waiting_chats_leave_the_windows_workers_free():
    """The point of it: three Muse Code chats waiting for you, each check
    slow, and the window's three workers (the session list, Stop, answers)
    still take work at once."""
    release = threading.Event()
    checks = []

    def slow(record, entry):
        checks.append(record.cli_session_id)
        release.wait(5)
        return {"state": "waiting"}
    m = MuseMonitor(slow, lambda *a: None)
    pool = ThreadPoolExecutor(max_workers=3)
    try:
        for name in ("a", "b", "c"):
            m.watch(Chat(name))
        deadline = time.monotonic() + 5
        while not checks and time.monotonic() < deadline:
            time.sleep(.01)
        assert checks  # the monitor is busy with a chat
        done = [pool.submit(lambda n=n: n) for n in range(3)]
        assert [f.result(timeout=2) for f in done] == [0, 1, 2]
        assert sum(t.name == "muse-monitor" for t in threading.enumerate()) == 1
    finally:
        release.set()
        m.close()
        pool.shutdown(wait=False)


def _until(condition, seconds=5):
    deadline = time.monotonic() + seconds
    while not condition() and time.monotonic() < deadline:
        time.sleep(.01)
    return condition()


def test_a_slow_chat_doesnt_hold_up_anothers_request():
    """A long chat's read can take a minute. Another chat's permission
    request is still found at once, not once that read is over."""
    release, delivered = threading.Event(), []

    def work(record, entry):
        if record.cli_session_id == "slow":
            release.wait(10)
        return {"state": "waiting"}
    m = MuseMonitor(work, lambda record, update, token: delivered.append(record.cli_session_id))
    try:
        m.watch(Chat("slow"))
        assert _until(lambda: m.token("slow") is not None)
        m.watch(Chat("asks"))
        assert _until(lambda: "asks" in delivered, 3)
        assert "slow" not in delivered
        release.set()
        assert _until(lambda: "slow" in delivered)
    finally:
        release.set()
        m.close()


def test_a_chat_is_never_checked_twice_at_once(monkeypatch):
    """However overdue it gets, a chat's next check waits for its last."""
    from thechatplace import muse_monitor
    monkeypatch.setattr(muse_monitor, "POLL_SECONDS", .01)
    guard, now, most, checks = threading.Lock(), [0], [0], []

    def work(record, entry):
        with guard:
            now[0] += 1
            most[0] = max(most[0], now[0])
        time.sleep(.03)
        with guard:
            now[0] -= 1
            checks.append(1)
        return {"state": "running"}
    m = MuseMonitor(work, lambda *a: None)
    try:
        m.watch(Chat("a"))
        assert _until(lambda: len(checks) >= 4)
        assert most[0] == 1
    finally:
        m.close()


def test_a_window_that_refuses_an_update_doesnt_end_the_watch(monkeypatch):
    from thechatplace import muse_monitor
    monkeypatch.setattr(muse_monitor, "POLL_SECONDS", .01)
    delivered = []

    def deliver(record, update, token):
        delivered.append(update)
        if len(delivered) == 1:
            raise AssertionError("synthetic")
    monkeypatch.setattr(threading, "excepthook", lambda args: None)
    m = MuseMonitor(lambda record, entry: {"state": "running"}, deliver)
    try:
        m.watch(Chat("a"))
        assert _until(lambda: len(delivered) >= 2)
    finally:
        m.close()


def test_a_check_that_gets_no_thread_is_made_later(monkeypatch):
    """The computer can refuse one for a moment: the watch goes on."""
    from thechatplace import muse_monitor
    monkeypatch.setattr(muse_monitor, "POLL_SECONDS", .01)
    real, refused, delivered = threading.Thread, [], []

    def thread(*args, name="", **kwargs):
        if name == "muse-check" and not refused:
            refused.append(True)
            raise RuntimeError("can't start new thread")
        return real(*args, name=name, **kwargs)
    monkeypatch.setattr(muse_monitor.threading, "Thread", thread)
    m = MuseMonitor(lambda record, entry: {"state": "running"},
                    lambda *a: delivered.append(True))
    try:
        m.watch(Chat("a"))
        assert _until(lambda: delivered) and refused
    finally:
        m.close()


def _compaction(states, clock):
    """A monitor following one compaction, and what it's said to end as."""
    ended, asked = [], []

    def check():
        asked.append(clock[0])
        state = states.pop(0) if len(states) > 1 else states[0]
        if isinstance(state, Exception):
            raise state
        return state
    m = MuseMonitor(lambda *a: pytest.fail("no turn to check"), lambda *a: None,
                    clock=lambda: clock[0], start=False)
    m.watch_compaction(Chat("a"), check, ended.append)
    return m, ended, asked


@pytest.mark.parametrize("last", ["completed", "failed"])
def test_a_compaction_is_followed_until_it_ends(last):
    clock = [0.0]
    m, ended, asked = _compaction(["", "inProgress", last], clock)
    for _ in range(5):
        m.run_due()
        clock[0] += COMPACTION_SECONDS
    assert ended == [last] and len(asked) == 3 and m.next_due() is None


def test_a_compaction_that_never_ends_is_given_up_on():
    clock = [0.0]
    m, ended, asked = _compaction(["inProgress"], clock)
    while m.next_due() is not None and clock[0] < 10 * COMPACTION_LIMIT:
        clock[0] = m.next_due()
        m.run_due()
    assert ended == ["inProgress"] and asked[-1] == COMPACTION_LIMIT


def test_a_compaction_that_cant_be_checked_ends_as_not_known():
    m, ended, _asked = _compaction([RuntimeError("synthetic")], [0.0])
    m.run_due()
    assert ended == [""] and m.next_due() is None


def test_a_compacting_chats_turn_is_watched_too():
    """A compaction asked for as a turn begins waits for that turn: each is
    followed on its own."""
    clock, delivered, ended = [0.0], [], []
    m = monitor({"a": [{"state": "idle"}]}, delivered, clock)
    m.watch_compaction(Chat("a"), lambda: "inProgress", ended.append)
    assert not m.watching("a")  # no turn yet
    assert m.watch(Chat("a")) is not None
    m.run_due()
    assert delivered == [("a", "idle")] and not m.watching("a")
    assert m.next_due() == COMPACTION_SECONDS and not ended


def test_closing_ends_a_compactions_watch_silently():
    clock = [0.0]
    m, ended, asked = _compaction(["completed"], clock)
    m.close()
    m.run_due()
    assert not ended and not asked
    assert m.watch_compaction(Chat("a"), lambda: "", ended.append) is None


def test_the_window_watches_muse_chats_without_its_workers(monkeypatch):
    """_poll_muse_owned hands each chat to the one monitor: nothing goes to
    the window's shared workers, however many chats are busy."""
    pytest.importorskip("wx")
    from types import SimpleNamespace
    from test_codex_ui import Window
    from thechatplace.own_store import OwnSession
    from thechatplace.ui import codex_chats
    delivered = []
    monkeypatch.setattr(codex_chats.wx, "CallAfter", lambda fn, *args: delivered.append(args))
    w = Window()
    w._closing, w._muse_monitors = False, {}
    submitted = []
    w._pool = SimpleNamespace(submit=submitted.append)
    w.sessions = SimpleNamespace(owned_action=lambda action, record: {"state": "running"})
    try:
        for name in ("a", "b", "c"):
            w._poll_muse_owned(OwnSession(name, name, "/work", provider="muse", started=True))
        assert not submitted and set(w._muse_monitors) == {"a", "b", "c"}
        deadline = time.monotonic() + 5
        while len({args[0].cli_session_id for args in delivered}) < 3 and time.monotonic() < deadline:
            time.sleep(.01)
        assert {args[0].cli_session_id for args in delivered} == {"a", "b", "c"}
    finally:
        w._muse_monitor().close()
