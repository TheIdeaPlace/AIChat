"""#878: carrying your words to Claude Duet through a Claude chat. The rules
alone, and once through the runner against fake_claude.py. No wx."""
import json
import sys
import threading

import pytest

from thechatplace import claude_cli as cli
from thechatplace import duet

from test_claude_cli import FAKE_CLAUDE

TARGET = "session_01TestTestTestTest"


def ask(tool=duet.SEND_TOOL, **tool_input):
    return cli.PermissionRequest("req-1", tool, input=tool_input)


@pytest.mark.parametrize("value", ["", "session_", "--help", "session_01Test Test",
                                   "session_01TestTest\n", "https://claude.ai/code/session_1"])
def test_only_a_session_id_is_an_address(value):
    assert not duet.is_session_id(value)
    with pytest.raises(ValueError):
        duet.Relay(value)
    with pytest.raises(ValueError):
        duet.prompt(value)


def test_your_words_replace_whatever_claude_wrote_and_go_where_you_said():
    relay = duet.Relay(TARGET)
    words = 'Line one\n"quoted" & <b>two</b>'
    prompt = relay.queue(words)
    assert TARGET in prompt and "Line one" not in prompt  # Claude never gets them
    answer = relay.answer(ask(to="session_01SomewhereElse", message="something else",
                              extra="x"))
    assert answer["behavior"] == "allow"
    assert answer["updatedInput"] == {"to": TARGET, "message": f"{duet.LABEL}\n\n{words}",
                                      "summary": "Message from The Chat Place"}
    assert relay.sent == 1


def test_one_message_is_one_call():
    relay = duet.Relay(TARGET)
    relay.queue("Hello")
    assert relay.answer(ask())["behavior"] == "allow"
    # Again, or an answer Claude thinks up to what Duet sent: refused.
    assert relay.answer(ask(to=TARGET, message="Hi!"))["behavior"] == "deny"
    assert relay.sent == 1


def test_any_other_tool_is_refused_and_leaves_the_message_waiting():
    relay = duet.Relay(TARGET)
    relay.queue("Hello")
    assert relay.answer(ask("Bash", command="dir"))["behavior"] == "deny"
    assert relay.answer(ask())["behavior"] == "allow"


def test_a_message_that_did_not_go_is_not_sent_later():
    relay = duet.Relay(TARGET)
    relay.queue("Hello")
    with pytest.raises(RuntimeError):
        relay.queue("Hello again")
    assert relay.drop() == "Hello"
    assert relay.answer(ask())["behavior"] == "deny"
    with pytest.raises(ValueError):
        relay.queue("  ")


def test_the_chat_asks_before_a_message_leaves_and_takes_what_comes_back():
    flag, value = duet.command_args()
    assert flag == "--settings"
    assert json.loads(value) == {"isolatePeerMachines": True, "crossSessionInbound": "accept"}


def test_the_words_reach_claude_code_through_the_runner(tmp_path):
    relay = duet.Relay(TARGET)
    log = tmp_path / "fake.log"
    done = threading.Event()

    def on_event(event):
        if event.kind == "permission":
            runner.respond(event.request.request_id, relay.answer(event.request))
        if event.kind in ("finished", "failed"):
            done.set()
    runner = cli.TurnRunner(
        [sys.executable, str(FAKE_CLAUDE)], str(tmp_path), relay.queue("Good morning"), on_event,
        env=cli.child_environment({**cli.child_environment(), "FAKE_CLAUDE_MODE": "ask",
                                   "FAKE_CLAUDE_ASK_TOOL": duet.SEND_TOOL,
                                   "FAKE_CLAUDE_LOG": str(log)}))
    runner.start()
    assert done.wait(30)
    runner.join(30)
    answer = json.loads(log.read_text(encoding="utf-8"))["answer"]["response"]["response"]
    assert answer["behavior"] == "allow"
    assert answer["updatedInput"]["to"] == TARGET
    assert answer["updatedInput"]["message"].endswith("\n\nGood morning")
