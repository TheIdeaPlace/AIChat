"""Live check of #878: a real `claude -p` chat (on the subscription, as the app
runs it) carries a message to a Claude Duet chat and waits for the answer.

Skipped unless TCP_LIVE_DUET names the Duet session to write to; never in CI.
It sends that chat ONE message and is a few short Haiku turns. It needs
Remote Control, so a signed-in Claude Code. TCP_LIVE_DUET_WAIT is how many
seconds to wait for the answer (600). What it proves, in order:

1. Claude Code asks before SendMessage, so the words can be put in;
2. the message goes (Duet's side says how it arrived);
3. an answer from Duet arrives as a "peer" event, with nobody typing here."""
import os
import shutil
import threading
import time
import uuid

import pytest

from thechatplace import claude_cli, duet
from thechatplace.scheduled_waits import WaitSlots

TARGET = os.environ.get("TCP_LIVE_DUET", "")
pytestmark = pytest.mark.skipif(not TARGET, reason="live Duet check: set TCP_LIVE_DUET")

TITLE = "Duet live check"
#: A word only this run knows, so the answer can't be guessed or an old one.
WORD = f"heron-{uuid.uuid4().hex[:6]}"


def test_a_message_goes_to_duet_and_its_answer_comes_back(tmp_path):
    exe = shutil.which("claude")
    assert exe, "claude isn't on PATH"
    relay = duet.Relay(TARGET)
    events, changed, started = [], threading.Condition(), time.monotonic()

    def on_event(event):
        note = event.text.replace("\n", " / ")[:300]
        print(f"{time.monotonic() - started:7.1f}s {event.kind}: {note}")
        if event.kind == "permission":
            print("         asked for", event.request.tool_name, event.request.input)
            runner.respond(event.request.request_id, relay.answer(event.request))
        with changed:
            events.append(event)
            changed.notify_all()

    def wait_for(kind, timeout):
        deadline = time.monotonic() + timeout
        with changed:
            while not any(e.kind == kind for e in events):
                assert not any(e.kind in ("finished", "failed") for e in events), "it ended"
                left = deadline - time.monotonic()
                assert left > 0, f"no {kind} in {timeout} seconds"
                changed.wait(left)
        return next(e for e in events if e.kind == kind)

    command = claude_cli.build_new_command(exe, str(uuid.uuid4()), TITLE, "default",
                                           model="haiku") + duet.command_args()
    wait = int(os.environ.get("TCP_LIVE_DUET_WAIT", "600"))
    words = (f"This is a test from The Chat Place. Please answer this session with one short "
             f"message that has the word {WORD} in it. Nothing else is needed.")
    runner = claude_cli.TurnRunner(
        command, str(tmp_path), relay.queue(words), on_event,
        remote_control={"name": claude_cli.remote_control_name(TITLE), "reattach": ""},
        wait_slots=WaitSlots(lambda: 1), online_seconds=wait + 60)
    runner.start()
    try:
        wait_for("waiting", 180)
        assert relay.sent == 1, "SendMessage ran without asking, or never ran"
        answer = wait_for("peer", wait)
        assert WORD in answer.text, answer.text
        print("ANSWERED by", (answer.data or {}).get("sender"))
    finally:
        if not any(e.kind in ("finished", "failed") for e in events):
            runner.cancel()
        runner.join(30)
