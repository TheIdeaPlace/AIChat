"""#118: a Claude chat on Remote Control stays online after its turn, so a
message sent from claude.ai or the Claude app starts a turn. The runner
against tests/fake_claude.py's remote mode (the probe's sequence, Claude Code
2.1.331, 2026-12-10), the stream parser, and the words. No wx: runs on every
platform's CI."""
import sys
import threading
import time
from datetime import datetime

from thechatplace import announce
from thechatplace import claude_cli as cli
from thechatplace import scheduled_waits as sw
from thechatplace.billing import ROUTE_API
from thechatplace.claude_cli import REMOTE_WAKE, StreamParser, TurnRunner
from thechatplace.scheduled_waits import WaitSlots

from test_claude_cli import FAKE_CLAUDE, FakeTimers
from test_keep_waits import fake_log

#: Thursday, December 10 2026, 6:30 PM local time.
NOW = datetime(2026, 12, 10, 18, 30)
HOURS = 3
RC = {"name": "PR 118", "reattach": ""}


def at(dt: datetime) -> float:
    return dt.timestamp()


class Run:
    """A turn against fake_claude.py's remote mode, events collected."""

    def __init__(self, tmp_path, monkeypatch, limit=3, slots=None, timer=None,
                 remote_control=RC, online_hours=HOURS, billing="subscription",
                 online_seconds=None, clock=None, **env):
        self.clock = [at(NOW)]
        monkeypatch.setattr(sw, "wall_clock", lambda: self.clock[0])
        self.log = tmp_path / "fake.log"
        self.signal = tmp_path / "remote-signal"
        variables = {"FAKE_CLAUDE_LOG": str(self.log), "FAKE_CLAUDE_MODE": "remote",
                     "FAKE_CLAUDE_RC": "1", **env}
        if variables.pop("signalled", False):
            variables["FAKE_CLAUDE_REMOTE_SIGNAL"] = str(self.signal)
        self.events = []
        self.changed = threading.Condition()
        self.slots = slots if slots is not None else WaitSlots(lambda: limit)
        kwargs = {"timer": timer} if timer is not None else {}
        if clock is not None:
            kwargs["clock"] = clock
        if billing == ROUTE_API:
            kwargs["ledger"] = object()
        self.runner = TurnRunner([sys.executable, str(FAKE_CLAUDE)], str(tmp_path), "go",
                                 self.on_event,
                                 env=cli.child_environment({**cli.child_environment(),
                                                            **variables}),
                                 remote_control=remote_control, wait_slots=self.slots,
                                 online_seconds=(online_seconds if online_seconds is not None
                                                 else online_hours * 3600), billing=billing,
                                 **kwargs)
        self.runner.start()

    def on_event(self, event):
        with self.changed:
            self.events.append(event)
            self.changed.notify_all()

    def wait_for(self, test, timeout=30):
        deadline = time.monotonic() + timeout
        with self.changed:
            while not test(self.events):
                left = deadline - time.monotonic()
                assert left > 0, [e.kind for e in self.events]
                self.changed.wait(left)

    def count(self, kind):
        return sum(1 for e in self.events if e.kind == kind)

    def waiting(self):
        return [e for e in self.events if e.kind == "waiting"]

    def send_remote(self, number=1):
        """Let fake_claude.py's message ``number`` come now
        (FAKE_CLAUDE_REMOTE_SIGNAL)."""
        (self.signal.parent / f"{self.signal.name}.{number}").write_text("go")

    def online(self):
        self.wait_for(lambda events: self.runner.waiting_for_waits
                      and self.runner.online_until_now() is not None)

    def done(self, timeout=30):
        self.wait_for(lambda events: events and events[-1].kind in ("finished", "failed"),
                      timeout)
        self.runner.join(10)
        return self.events[-1]


# -- The stream parser ------------------------------------------------------------------


def test_a_lifecycle_with_no_wakeup_source_is_a_message_from_remote_control():
    parser = StreamParser()
    [event] = parser.feed('{"type": "command_lifecycle", "command_uuid": "c1", '
                          '"state": "started", "session_id": "s"}')
    assert (event.kind, event.data) == ("woke", {"source": REMOTE_WAKE})
    # Queued and completed say nothing; a timer's wake is still a timer's.
    assert parser.feed('{"type": "command_lifecycle", "command_uuid": "c1", '
                       '"state": "queued"}') == []
    assert parser.feed('{"type": "command_lifecycle", "command_uuid": "c1", '
                       '"state": "completed"}') == []
    [timer] = parser.feed('{"type": "command_lifecycle", "state": "started", '
                          '"wakeup_source": "schedule_wakeup"}')
    assert timer.data == {"source": "schedule_wakeup"}
    # A source that isn't text is ignored, as before.
    assert parser.feed('{"type": "command_lifecycle", "state": "started", '
                       '"wakeup_source": 5}') == []


# -- Staying online ---------------------------------------------------------------------


def test_a_remote_control_chat_stays_online_for_hours_after_its_turn(tmp_path, monkeypatch):
    run = Run(tmp_path, monkeypatch)
    run.online()
    [waiting] = run.waiting()
    assert waiting.text == "READY" and waiting.data["scheduled"] is True
    assert waiting.data["waits"] == [] and "woke" not in waiting.data
    assert waiting.data["online_until"] == at(NOW) + HOURS * 3600
    assert run.runner.online_until_now() == at(NOW) + HOURS * 3600
    assert run.runner.held_waits() == [] and run.runner.kept_open
    assert run.runner.last_activity == "online for Remote Control"
    assert len(run.slots) == 1
    run.runner.cancel()
    final = run.done()
    # Stop takes it offline: no check of Claude's is said to be lost. No
    # turn was running, so none failed (0.6.7 bld12's real run): it ends
    # as it does when its time is up, with nothing new to say.
    assert final.kind == "finished" and not final.is_error and not final.text
    assert final.data == {"after_background": True, "idle_end": True}
    assert run.runner.cancelled and run.runner.idle_end
    assert len(run.slots) == 0 and run.runner.online_until_now() is None


def test_a_message_from_claude_ai_runs_as_a_turn_of_its_own(tmp_path, monkeypatch):
    run = Run(tmp_path, monkeypatch, FAKE_CLAUDE_REMOTE="0.3", FAKE_CLAUDE_REMOTES="2")
    run.wait_for(lambda events: len([e for e in events if e.kind == "waiting"]) == 3)
    first, second, third = run.waiting()
    assert "woke" not in first.data
    assert (second.text, second.data["woke"]) == ("Remote reply 1", REMOTE_WAKE)
    assert (third.text, third.data["woke"]) == ("Remote reply 2", REMOTE_WAKE)
    assert [e.data["source"] for e in run.events if e.kind == "woke"] == [REMOTE_WAKE] * 2
    assert fake_log(run, "remotes") == 2
    # A message from claude.ai is no other chat's: nothing says it is.
    assert run.count("peer") == 0
    run.online()  # still online, and still holding one place
    assert len(run.slots) == 1
    run.runner.cancel()
    assert run.done().kind == "finished"


def test_a_message_from_another_chat_is_said_as_one_not_as_remote_control(tmp_path,
                                                                          monkeypatch):
    """0.6.7 bld12's real run: another chat's SendMessage started a turn in
    a chat that was only online, and its reply was announced as "replied
    over Remote Control". The message's origin says whose it is."""
    run = Run(tmp_path, monkeypatch, FAKE_CLAUDE_REMOTE="0.3", FAKE_CLAUDE_REMOTES="2",
              FAKE_CLAUDE_REMOTE_FROM="Check B")
    run.wait_for(lambda events: len([e for e in events if e.kind == "waiting"]) == 3)
    first, second, third = run.waiting()
    # Each is a turn of its own, as one from claude.ai is, and its reply is
    # a reply like any other: not one "over Remote Control".
    assert (second.text, third.text) == ("Remote reply 1", "Remote reply 2")
    assert "woke" not in second.data and "woke" not in third.data
    # Marked as an answer to another chat's message, for a chat that's a
    # member of an agent conversation: nobody there asked for it.
    assert (second.data["peer"], third.data["peer"]) == ("Check B", "Check B")
    assert "peer" not in first.data
    peers = [e for e in run.events if e.kind == "peer"]
    assert [(e.text, e.data) for e in peers] == [
        ("Peer message 1", {"sender": "Check B"}), ("Peer message 2", {"sender": "Check B"})]
    # Said after the turn starts and before its reply.
    kinds = [e.kind for e in run.events if e.kind in ("woke", "peer", "waiting")]
    assert kinds == ["waiting", "woke", "peer", "waiting", "woke", "peer", "waiting"]
    run.online()
    run.runner.cancel()
    assert run.done().kind == "finished"


def test_a_message_with_an_origin_not_known_stays_a_remote_control_one(tmp_path, monkeypatch):
    run = Run(tmp_path, monkeypatch, FAKE_CLAUDE_REMOTE="0.3",
              FAKE_CLAUDE_REMOTE_ORIGIN="something-new")
    run.wait_for(lambda events: len([e for e in events if e.kind == "waiting"]) == 2)
    assert run.waiting()[1].data["woke"] == REMOTE_WAKE and run.count("peer") == 0
    run.online()
    run.runner.cancel()
    run.done()


def test_the_stream_says_a_message_taken_in_is_another_chats():
    parser = StreamParser()
    record = {"type": "user", "uuid": "u-1", "isReplay": True, "isMeta": True,
              "origin": {"kind": "peer", "from": "uds:fake", "name": "Check B",
                         "body": "Is the build green?"},
              "message": {"role": "user", "content": "Another Claude session sent a message:"}}
    [event] = parser.feed(cli.json.dumps(record))
    assert (event.kind, event.text) == ("taken", "u-1")
    assert event.data == {"peer": {"sender": "Check B", "text": "Is the build green?"}}
    # Without the replay mark too: the origin is what says it.
    del record["isReplay"]
    assert parser.feed(cli.json.dumps(record))[0].data["peer"]["sender"] == "Check B"
    # One of ours, one from claude.ai, an origin that isn't a dict: as before.
    for origin in (None, {"kind": "remote"}, {"kind": "new"}, "peer", ["peer"], {"kind": 5}):
        plain = {"type": "user", "uuid": "u-2", "isReplay": True, "origin": origin,
                 "message": {"role": "user", "content": "hello"}}
        [taken] = parser.feed(cli.json.dumps(plain))
        assert taken.kind == "taken" and not taken.data


def test_each_turn_in_a_chat_kept_online_is_timed_from_its_own_start(tmp_path, monkeypatch):
    """0.6.7 bld12's real run: the status bar said "Claude is working (3
    minutes 3 seconds)" a second into a turn sent to a chat kept online,
    counting from when its process started."""
    ticks = [100.0]
    run = Run(tmp_path, monkeypatch, clock=lambda: ticks[0])
    run.online()
    ticks[0] = 283.0  # online, idle, for three minutes
    assert run.runner.send_follow_up("Any news?")
    assert run.runner.elapsed() == 0.0
    ticks[0] = 285.0
    assert run.runner.elapsed() == 2.0
    run.wait_for(lambda events: len([e for e in events if e.kind == "waiting"]) == 2)
    run.online()
    run.runner.cancel()
    run.done()


def test_a_turn_a_message_from_elsewhere_starts_is_timed_from_its_start(tmp_path, monkeypatch):
    ticks = [100.0]
    run = Run(tmp_path, monkeypatch, clock=lambda: ticks[0], FAKE_CLAUDE_REMOTE="0",
              signalled=True)
    run.online()
    assert run.runner.started_at == 100.0
    ticks[0] = 500.0
    run.send_remote()  # only now: the clock can't be read too early
    run.wait_for(lambda events: any(e.kind == "woke" for e in events))
    assert run.runner.started_at == 500.0 and run.runner.elapsed() == 0.0
    assert run.runner.now() == 500.0
    run.wait_for(lambda events: len([e for e in events if e.kind == "waiting"]) == 2)
    run.online()
    run.runner.cancel()
    run.done()


def test_stop_then_a_message_waking_the_chat_still_ends_as_stop_said(tmp_path, monkeypatch):
    """Stop found the chat idle and said so. A turn that starts between
    that and the process's end can't make the end a failed turn: what was
    said and how it ends agree."""
    run = Run(tmp_path, monkeypatch)
    run.online()
    kill = run.runner._kill

    def woken_first():
        run.runner._turn_starts()  # the reader thread, after Stop's flag
        kill()
    monkeypatch.setattr(run.runner, "_kill", woken_first)
    run.runner.cancel()
    assert run.runner.idle_end  # what the window reads for its words
    final = run.done()
    assert final.kind == "finished" and final.data == {"after_background": True,
                                                       "idle_end": True}
    assert run.runner.idle_end


def test_what_was_still_in_the_pipe_after_stop_on_an_online_chat_isnt_passed_on(tmp_path,
                                                                               monkeypatch):
    """Stop said "is offline now.". A message that reached the process
    before it died is read after: it mustn't put "a message came in over
    Remote Control" in the status bar, or play a tool's sound."""
    ticks = [100.0]
    run = Run(tmp_path, monkeypatch, clock=lambda: ticks[0], FAKE_CLAUDE_REMOTE="0",
              signalled=True)
    run.online()
    kill, calls = run.runner._kill, []

    def late_kill():
        calls.append(1)
        if len(calls) > 1:
            return kill()
        ticks[0] = 900.0
        run.send_remote()  # arrives after Stop's flag, before the process ends
        deadline = time.monotonic() + 20
        while time.monotonic() < deadline and run.runner.started_at != 900.0:
            time.sleep(0.02)
        assert run.runner.started_at == 900.0  # the reader did take it in
        # And what came behind it (the reply, the result): the process may
        # end by itself once that's read, so wait for that, briefly.
        process = run.runner._process
        while time.monotonic() < deadline - 17 and process.poll() is None:
            time.sleep(0.02)
        kill()
    monkeypatch.setattr(run.runner, "_kill", late_kill)
    before = len(run.events)
    run.runner.cancel()
    final = run.done()
    late = [e.kind for e in run.events[before:]]
    # The session's own bookkeeping ("started", its id) still goes through;
    # nothing that's said or sounded as work does.
    assert late[-1] == "finished" and not set(late) & cli.TurnRunner._WORK_EVENTS
    assert set(late) <= {"started", "finished", "limits", "context", "mode"}, late
    assert final.data == {"after_background": True, "idle_end": True} and not final.text
    # The filter is for an idle stop alone: the same kinds go through in
    # any other turn (every other test here), and never the last event.
    assert "finished" not in cli.TurnRunner._WORK_EVENTS
    assert not {"failed", "limits", "api_sent", "waiting"} & cli.TurnRunner._WORK_EVENTS


def test_a_usage_credits_refusal_on_its_way_at_stop_is_still_said(tmp_path, monkeypatch):
    """A refusal to go on usage credits already in the pipe when Stop was
    pressed isn't replaced by a clean idle end: the ending still says the
    turn was stopped."""
    run = Run(tmp_path, monkeypatch)
    run.online()
    kill = run.runner._kill

    def refused_first():
        run.runner.stopped_for_overage = True  # as the limits branch sets it
        kill()
    monkeypatch.setattr(run.runner, "_kill", refused_first)
    run.runner.cancel()
    final = run.done()
    assert run.runner.idle_end and run.runner.stopped_for_overage
    assert final.kind == "failed" and not (final.data or {}).get("idle_end")


def test_a_message_that_woke_the_chat_before_stop_is_a_turn_stopped(tmp_path, monkeypatch):
    """The other order: the turn had really started when Stop reached the
    runner, so it's stopped as any turn is, and Stop says "Stopping."."""
    run = Run(tmp_path, monkeypatch)
    run.online()
    with run.runner._lock:  # as the reader does for "running" and "woke"
        run.runner._turn_starts()
        run.runner.waiting_for_waits = False
    run.runner.cancel()
    assert not run.runner.idle_end
    final = run.done()
    assert final.kind == "failed" and final.text == "Stopped." and not run.runner.idle_end


def test_a_chat_not_on_remote_control_woken_by_another_chat_says_so(tmp_path, monkeypatch):
    """A message from another chat needs no Remote Control, so it may wake a
    chat the runner doesn't take a lifecycle as a message for (one kept
    open only for a check). Here that's a chat whose Remote Control stopped
    answering as on. The turn is timed from its start, the message is said
    as another chat's, and its reply is an ordinary reply, never silent."""
    ticks = [100.0]
    run = Run(tmp_path, monkeypatch, clock=lambda: ticks[0], FAKE_CLAUDE_REMOTE="0",
              signalled=True, FAKE_CLAUDE_REMOTE_FROM="Check B " + "x" * 200)
    run.online()
    with run.runner._lock:
        run.runner._rc_online = False
    ticks[0] = 700.0
    run.send_remote()
    final = run.done()
    assert run.count("woke") == 0          # not taken as one from claude.ai
    [peer] = [e for e in run.events if e.kind == "peer"]
    assert peer.text == "Peer message 1"
    # The name is another session's words: cut, in what's kept and shown.
    assert len(peer.data["sender"]) == 100 and peer.data["sender"].startswith("Check B x")
    assert run.runner.started_at == 700.0
    assert (final.kind, final.text) == ("finished", "Remote reply 1")
    assert "woke" not in final.data and final.data["peer"] == peer.data["sender"]


def test_each_turn_counts_the_hours_again(tmp_path, monkeypatch):
    run = Run(tmp_path, monkeypatch, FAKE_CLAUDE_REMOTE="1")
    run.online()
    assert run.runner.online_until_now() == at(NOW) + HOURS * 3600
    run.clock[0] = at(NOW) + 3600  # an hour later, the message from claude.ai comes
    run.wait_for(lambda events: len([e for e in events if e.kind == "waiting"]) == 2)
    run.online()
    assert run.runner.online_until_now() == at(NOW) + 3600 + HOURS * 3600
    run.runner.cancel()
    run.done()


def test_the_chat_goes_offline_when_its_time_is_up(tmp_path, monkeypatch):
    timers = FakeTimers()
    run = Run(tmp_path, monkeypatch, timer=timers)
    run.online()

    def rechecks():
        return [t for t in timers.made if t.started and not t.cancelled
                and t.function == run.runner._recheck_waits]
    [recheck] = rechecks()
    # Due when its time is up, at the most an hour away, as for any wait.
    assert recheck.interval == 3600.0
    recheck.function()  # early: still online
    assert run.runner.waiting_for_waits
    run.clock[0] = at(NOW) + HOURS * 3600 + 1
    rechecks()[-1].function()
    final = run.done()
    assert final.kind == "finished" and final.data.get("after_background")
    assert "waits" not in final.data
    assert fake_log(run, "closed") is True  # stdin closed, the process ended itself
    assert len(run.slots) == 0


def test_a_message_sent_here_while_online_goes_straight_in(tmp_path, monkeypatch):
    # Even when Claude Code marks it with a command_lifecycle of its own, it's
    # ours: never said as one from Remote Control.
    run = Run(tmp_path, monkeypatch, FAKE_CLAUDE_FOLLOW_LIFECYCLE="1")
    run.online()
    assert run.runner.send_follow_up("Any news?")
    run.wait_for(lambda events: len([e for e in events if e.kind == "waiting"]) == 2)
    assert run.waiting()[1].text == "Got it: Any news?"
    assert "woke" not in run.waiting()[1].data and run.count("woke") == 0
    run.online()
    run.runner.cancel()
    run.done()


def test_a_message_from_claude_ai_on_an_api_key_is_refused(tmp_path, monkeypatch):
    run = Run(tmp_path, monkeypatch, FAKE_CLAUDE_REMOTE="0.3",
              FAKE_CLAUDE_REMOTE_SOURCE="ANTHROPIC_API_KEY")
    final = run.done()
    assert run.count("woke") == 1
    assert final.kind == "failed" and final.is_error
    assert "API" in final.text or "key" in final.text.lower()
    assert run.runner.stopped_mid_turn and not run.runner.stopped_before_answer
    assert len(run.slots) == 0


# -- When it doesn't stay online --------------------------------------------------------


def test_without_remote_control_the_turn_ends_with_its_reply(tmp_path, monkeypatch):
    run = Run(tmp_path, monkeypatch, remote_control=None)
    final = run.done()
    assert final.kind == "finished" and final.text == "READY"
    assert run.count("waiting") == 0 and len(run.slots) == 0


def test_remote_control_refused_means_no_staying_online(tmp_path, monkeypatch):
    run = Run(tmp_path, monkeypatch, FAKE_CLAUDE_RC="error")
    final = run.done()
    assert final.kind == "finished" and run.count("waiting") == 0
    [answer] = [e for e in run.events if e.kind == "remote_control"]
    assert answer.data.get("error")


def test_zero_hours_in_settings_keeps_none_online(tmp_path, monkeypatch):
    run = Run(tmp_path, monkeypatch, online_hours=0)
    assert run.done().kind == "finished" and run.count("waiting") == 0


def test_no_place_under_the_limit_means_offline_after_the_turn(tmp_path, monkeypatch):
    run = Run(tmp_path, monkeypatch, limit=0)
    assert run.done().kind == "finished" and run.count("waiting") == 0
    slots = WaitSlots(lambda: 1)
    slots.take("another chat")
    run = Run(tmp_path, monkeypatch, slots=slots)
    assert run.done().kind == "finished" and run.count("waiting") == 0
    assert run.runner.online_until is None


def test_an_api_credit_chat_never_stays_online():
    # Remote Control is never on API credits (#658); and the hold is refused
    # even if it somehow were.
    runner = TurnRunner(["claude"], ".", "go", lambda e: None, billing=ROUTE_API,
                        ledger=object(), remote_control=RC, wait_slots=WaitSlots(lambda: 3),
                        online_seconds=3600)
    assert runner.remote_control is None
    runner.remote_control = RC
    runner._rc_online = True
    runner._stdin_open = True
    assert not runner._hold_for_waits_locked() and runner.online_until is None
    runner.billing = "subscription"
    assert runner._hold_for_waits_locked() and runner.online_until is not None


# -- What's said ------------------------------------------------------------------------


def test_the_words_for_a_chat_online_for_remote_control():
    until = at(datetime(2026, 12, 10, 21, 30))
    assert sw.online_detail(until, NOW) == "Remote Control, online until 9:30 PM"
    assert sw.online_words(until, NOW) == (
        "Online on Remote Control until 9:30 PM: a message sent from claude.ai or the "
        "Claude app starts a turn.")
    late = at(datetime(2026, 12, 11, 0, 30))  # past midnight: its day is said
    assert sw.online_detail(late, NOW) == ("Remote Control, online until 12:30 AM on "
                                           "Friday, December 11")
    assert sw.online_detail(None, NOW) == "" and sw.online_words(None, NOW) == ""
    assert sw.DEFAULT_ONLINE_HOURS == 3 and sw.DEFAULT_WAIT_LIMIT == 3


def test_a_reply_to_a_message_from_remote_control_is_announced_as_one():
    assert announce.reply_text("PR 118", "Done.", announce.ANNOUNCE_FULL, remote=True) == \
        "PR 118 replied over Remote Control. Done."
    said = announce.reply_text("PR 118", "Done. The rest.", announce.ANNOUNCE_SUMMARY,
                               remote=True)
    assert said.startswith("PR 118 replied over Remote Control: Done.")
    assert announce.reply_text("PR 118", "Done.", announce.ANNOUNCE_SILENT, remote=True) is None


# -- The orders Claude Code may send a message in (#118 review) -------------------------


def test_a_message_from_claude_ai_is_its_own_turn_whatever_the_order(tmp_path, monkeypatch):
    for order in ("", "lifecycle-first"):
        run = Run(tmp_path, monkeypatch, FAKE_CLAUDE_REMOTE="0.3", FAKE_CLAUDE_REMOTE_ORDER=order)
        run.wait_for(lambda events: len([e for e in events if e.kind == "waiting"]) == 2)
        assert run.count("woke") == 1, order
        assert run.waiting()[1].data["woke"] == REMOTE_WAKE, order
        assert run.runner.last_activity == "online for Remote Control", order
        run.online()
        run.runner.cancel()
        run.done()


def test_a_message_started_before_our_idle_says_our_answer_first(tmp_path, monkeypatch):
    # Claude Code starts the queued message straight after our result: our
    # answer is said first, then the message's, as a turn of its own; and a
    # yes to usage credits for our message isn't kept for it.
    run = Run(tmp_path, monkeypatch, FAKE_CLAUDE_REMOTE="0.05", FAKE_CLAUDE_REMOTE_ORDER="no-idle")
    run.runner.allow_overage = True
    run.wait_for(lambda events: len([e for e in events if e.kind == "waiting"]) == 2)
    first, second = run.waiting()
    assert first.text == "READY" and "woke" not in first.data
    assert (second.text, second.data["woke"]) == ("Remote reply 1", REMOTE_WAKE)
    assert run.count("woke") == 1 and run.runner.allow_overage is False
    run.runner.cancel()
    run.done()


def test_a_message_from_claude_ai_never_goes_on_usage_credits(tmp_path, monkeypatch):
    run = Run(tmp_path, monkeypatch, FAKE_CLAUDE_REMOTE="0.5")
    run.online()
    # Claude Code said last that the plan's allowance is used up (#722): the
    # message's turn is stopped before it runs on usage credits.
    run.runner._limits_info = {"status": "allowed_warning", "isUsingOverage": True,
                               "overageStatus": "allowed", "rateLimitType": "five_hour"}
    run.runner.chosen = "fable"
    monkeypatch.setattr(cli, "overage_problem",
                        lambda info, model, billing, allowed: "" if allowed or not info
                        else "This went on to usage credits.")
    final = run.done()
    # Stopped as it starts, before it's said to be working (as a timer's wake
    # is, in test_keep_waits).
    assert run.count("woke") == 0
    assert final.kind == "failed" and "usage credits" in final.text
    assert run.runner.stopped_for_overage and len(run.slots) == 0


def test_without_remote_control_a_lifecycle_isnt_taken_for_a_message(tmp_path, monkeypatch):
    # A process that never turned Remote Control on: nothing from there can
    # come, so a lifecycle with no source starts no turn of its own.
    run = Run(tmp_path, monkeypatch, FAKE_CLAUDE_RC="", FAKE_CLAUDE_REMOTE="0.05",
              FAKE_CLAUDE_REMOTE_ORDER="no-idle")
    run.wait_for(lambda events: any(e.kind in ("finished", "failed") for e in events)
                 or len([e for e in events if e.text == "Remote reply 1"]) >= 1)
    assert run.count("woke") == 0
    run.runner.cancel()
    run.done()


# -- Going offline early (#118 review) --------------------------------------------------


def test_remote_control_turned_off_takes_the_chat_offline_now(tmp_path, monkeypatch):
    run = Run(tmp_path, monkeypatch)
    run.online()
    assert run.runner.online_only_now()
    run.runner.go_offline()
    final = run.done()
    assert final.kind == "finished" and final.data.get("after_background")
    assert len(run.slots) == 0 and run.runner.online_until is None


def test_a_change_to_the_hours_counts_for_a_chat_already_online(tmp_path, monkeypatch):
    hours = [3.0]
    # As the window gives it: a function that reads Settings each time.
    run = Run(tmp_path, monkeypatch, online_seconds=lambda: hours[0] * 3600)
    run.online()
    assert run.runner.online_until_now() == at(NOW) + 3 * 3600
    hours[0] = 1
    assert run.runner.online_until_now() == at(NOW) + 3600
    run.clock[0] = at(NOW) + 3600 + 1
    run.runner.refresh_online()  # Settings saved: its new time is up
    assert run.done().kind == "finished"


def test_a_check_takes_the_place_of_a_chat_only_online():
    class Holder:
        def __init__(self, online):
            self.online, self.offline = online, threading.Event()

        def online_only_now(self):
            return self.online

        def go_offline(self, reason=""):
            self.reason = reason
            self.offline.set()

    slots = WaitSlots(lambda: 1)
    online = Holder(True)
    assert slots.take(online, checks=False)
    # Another chat only online doesn't push it out.
    assert not slots.take(Holder(True), checks=False)
    # One with a check does, and it goes offline.
    checker = Holder(False)
    assert slots.take(checker, checks=True)
    assert online.offline.wait(5) and online.reason == "check" and len(slots) == 1
    # A chat waiting for a check is never pushed out.
    assert not slots.take(Holder(False), checks=True)
    # Nor with a limit of 0.
    assert not WaitSlots(lambda: 0).take(Holder(False), checks=True)


def test_the_chat_online_longest_gives_its_place():
    class Holder:
        def __init__(self, since):
            self._online_from, self.offline = since, threading.Event()

        def online_only_now(self):
            return True

        def go_offline(self, reason=""):
            self.offline.set()
    older, newer = Holder(100.0), Holder(200.0)
    slots = WaitSlots(lambda: 2)
    assert slots.take(newer, checks=False) and slots.take(older, checks=False)
    assert slots.take(object(), checks=True)
    assert older.offline.wait(5) and not newer.offline.is_set()


def test_remote_control_off_closes_it_in_claude_code_even_while_a_check_holds(tmp_path,
                                                                             monkeypatch):
    run = Run(tmp_path, monkeypatch, FAKE_CLAUDE_REMOTE="1")
    run.online()
    # A check of Claude's holds the process too.
    held = sw.Wait(sw.CRON, tool_use_id="t1", cron="0 20 10 12 *", set_at=at(NOW))
    with run.runner._lock:
        run.runner.pending_waits = [held]
    events_before = len(run.events)
    run.runner.go_offline("check")
    # Kept open for the check, but off Remote Control in Claude Code itself.
    assert run.runner.waiting_for_waits and run.runner.held_waits() == [held]
    assert run.runner.online_until_now() is None and run.runner.remote_control is None
    assert "remote_control" in fake_log(run, "controls")
    [offline] = [e for e in run.events[events_before:] if e.kind == "offline"]
    assert offline.data == {"reason": "check"}
    # A message that reaches it anyway isn't taken for one from claude.ai.
    run.wait_for(lambda events: len([e for e in events if e.kind == "waiting"]) == 2)
    assert run.count("woke") == 0
    # The next turn's end doesn't bring it back online either.
    run.wait_for(lambda events: run.runner.waiting_for_waits)
    assert run.runner.online_until_now() is None
    run.runner.cancel()
    run.done()


def test_a_chat_started_here_is_marked_as_the_chat_places_on_remote_control():
    assert cli.remote_control_name("PR 118") == "PR 118 (The Chat Place)"
    assert cli.remote_control_name("  PR   118 ") == "PR 118 (The Chat Place)"
    # Never twice, and never empty.
    assert cli.remote_control_name("PR 118 (The Chat Place)") == "PR 118 (The Chat Place)"
    assert cli.remote_control_name("") == "(The Chat Place)"


def test_turned_off_before_claude_code_answers_it_stays_off(tmp_path, monkeypatch):
    # Remote Control is asked for as the process starts; turned off before
    # Claude Code says it's on, the late "on" mustn't bring it back.
    run = Run(tmp_path, monkeypatch, FAKE_CLAUDE_RC_DELAY="1.5")
    run.wait_for(lambda events: run.runner._rc_requested)
    run.runner.go_offline()
    final = run.done()
    # Not kept online: the turn ended with its reply.
    assert final.kind == "finished" and final.text == "READY"
    assert run.count("waiting") == 0 and run.runner.online_until is None
    assert not run.runner._rc_online
    # The window never heard it was on, and it was turned off in Claude Code.
    assert run.count("remote_control") == 0
    assert "remote_control" in fake_log(run, "controls")


def test_a_refusal_to_turn_it_off_ends_the_process(tmp_path, monkeypatch):
    run = Run(tmp_path, monkeypatch, FAKE_CLAUDE_RC_OFF="error")
    run.online()
    held = sw.Wait(sw.CRON, tool_use_id="t1", cron="0 20 10 12 *", set_at=at(NOW))
    with run.runner._lock:
        run.runner.pending_waits = [held]   # a check would keep it open...
    run.runner.go_offline()
    final = run.done()                       # ...but claude.ai could still reach it
    assert final.kind == "finished" and len(run.slots) == 0
