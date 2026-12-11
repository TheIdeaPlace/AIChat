"""Live check of #118 through the app's own runner: a real `claude -p` (on
the subscription, as the app runs it) with Remote Control on answers, stays
online, idle, and then:

- with nobody writing to it, goes offline by itself when its time is up;
- with TCP_LIVE_REMOTE_TYPED=1, takes a message a person types on claude.ai
  or the Claude app, runs it as a turn of its own, and stays online.

Skipped unless TCP_LIVE_REMOTE=1; never in CI. Each run is a few short Haiku
turns on the subscription. The typed check waits up to 15 minutes for the
message and writes the chat's claude.ai address to TCP_LIVE_REMOTE_URL_FILE
(a path) as soon as Remote Control answers, so the person knows where to
type. Run it before a build with a change to Remote Control goes to a person:
the fakes are only as right as what we believe Claude Code sends."""
import os
import shutil
import threading
import time
import uuid

import pytest

from thechatplace import claude_cli
from thechatplace.scheduled_waits import WaitSlots

LIVE = os.environ.get("TCP_LIVE_REMOTE") == "1"
TYPED = os.environ.get("TCP_LIVE_REMOTE_TYPED") == "1"
pytestmark = pytest.mark.skipif(not LIVE, reason="live Remote Control check: set TCP_LIVE_REMOTE=1")


class Live:
    def __init__(self, tmp_path, title, online_seconds):
        exe = shutil.which("claude")
        assert exe, "claude isn't on PATH"
        command = claude_cli.build_new_command(exe, str(uuid.uuid4()), title, "default",
                                               model="haiku")
        self.events = []
        self.changed = threading.Condition()
        self.slots = WaitSlots(lambda: 3)
        self.runner = claude_cli.TurnRunner(
            command, str(tmp_path), "Reply with exactly the word READY and nothing else.",
            self.on_event, remote_control={"name": title, "reattach": ""},
            wait_slots=self.slots, online_seconds=online_seconds)
        self.runner.start()

    def on_event(self, event):
        if event.kind == "remote_control":
            path = os.environ.get("TCP_LIVE_REMOTE_URL_FILE")
            if path:
                with open(path, "w", encoding="utf-8") as handle:
                    handle.write(str((event.data or {}).get("session_url", "")))
        with self.changed:
            self.events.append(event)
            self.changed.notify_all()

    def wait_for(self, test, timeout):
        deadline = time.monotonic() + timeout
        with self.changed:
            while not test(self.events):
                left = deadline - time.monotonic()
                assert left > 0, [e.kind for e in self.events]
                self.changed.wait(left)

    def kinds(self):
        return [e.kind for e in self.events]

    def stop(self):
        if not (self.events and self.events[-1].kind in ("finished", "failed")):
            self.runner.cancel()
        self.runner.join(30)


def test_a_real_remote_control_chat_stays_online_then_goes_offline(tmp_path):
    live = Live(tmp_path, "TCP 118 live check, offline", online_seconds=45)
    try:
        live.wait_for(lambda events: any(e.kind == "waiting" for e in events), 180)
        waiting = next(e for e in live.events if e.kind == "waiting")
        assert waiting.text.strip().upper().startswith("READY")
        assert waiting.data["scheduled"] is True and waiting.data["waits"] == []
        assert live.runner.online_until_now() is not None and len(live.slots) == 1
        [answer] = [e for e in live.events if e.kind == "remote_control"]
        assert (answer.data or {}).get("session_url", "").startswith("https://claude.ai/")
        # Its time is up 45 seconds after the reply: it closes by itself.
        live.wait_for(lambda events: events[-1].kind in ("finished", "failed"), 180)
        final = live.events[-1]
        print(live.kinds())
        assert final.kind == "finished", (final.kind, final.text)
        assert final.data.get("after_background") and "waits" not in final.data
        assert len(live.slots) == 0
    finally:
        live.stop()


@pytest.mark.skipif(not TYPED, reason="needs a person: set TCP_LIVE_REMOTE_TYPED=1")
def test_a_real_message_typed_on_claude_ai_runs_as_a_turn(tmp_path):
    live = Live(tmp_path, "TCP 118 live check, type here", online_seconds=1800)
    try:
        live.wait_for(lambda events: any(e.kind == "waiting" for e in events), 180)
        # A person types "Reply with exactly the word PONG." on claude.ai.
        live.wait_for(lambda events: any(e.kind == "woke" for e in events), 900)
        woke = next(e for e in live.events if e.kind == "woke")
        assert woke.data["source"] == claude_cli.REMOTE_WAKE
        live.wait_for(lambda events: len([e for e in events if e.kind == "waiting"]) == 2, 300)
        reply = [e for e in live.events if e.kind == "waiting"][1]
        print(live.kinds(), reply.text)
        assert reply.data.get("woke") == claude_cli.REMOTE_WAKE
        assert "PONG" in reply.text.upper()
        assert live.runner.waiting_for_waits and live.runner.online_until_now() is not None
    finally:
        live.stop()
