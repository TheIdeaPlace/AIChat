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
#: As Claude Code 2.1.354 asks: it has made the id its own address by then.
ASKED = {"to": f"bridge:{TARGET}", "message": duet.PLACEHOLDER, "summary": "x"}


@pytest.mark.parametrize("value", ["", "session_", "--help", "session_01Test Test",
                                   "session_01TestTest\n", "https://claude.ai/code/session_1"])
def test_only_a_session_id_is_an_address(value):
    assert not duet.is_session_id(value)
    with pytest.raises(ValueError):
        duet.Relay(value)
    with pytest.raises(ValueError):
        duet.prompt(value)


def test_your_words_go_as_typed_and_where_you_said():
    relay = duet.Relay(TARGET)
    words = 'Line one\n"quoted" & <b>two</b>'
    prompt = relay.queue(words)
    assert TARGET in prompt and "Line one" not in prompt  # Claude never gets them
    answer = relay.answer(duet.SEND_TOOL, ASKED)
    assert answer["behavior"] == "allow"
    assert answer["updatedInput"] == {"to": ASKED["to"], "message": f"{duet.LABEL}\n\n{words}",
                                      "summary": "Message from The Chat Place"}
    assert relay.sent == 1


@pytest.mark.parametrize("to", [TARGET, TARGET.replace("session_", "cse_"),
                                "bridge:" + TARGET.replace("session_", "cse_")])
def test_the_address_goes_back_as_claude_code_asked_with_it(to):
    # The bare id in place of "bridge:..." is "No agent named ..." (tried).
    relay = duet.Relay(TARGET.replace("session_", "cse_"))
    assert TARGET in relay.queue("Hello")
    assert relay.answer(duet.SEND_TOOL, {"to": to})["updatedInput"]["to"] == to


@pytest.mark.parametrize("asked", [None, {}, {"to": "bridge:session_01SomeoneElseElse"},
                                   {"to": "Duet"}, {"to": ["x"]}])
def test_any_other_session_is_refused_and_leaves_the_message_waiting(asked):
    relay = duet.Relay(TARGET)
    relay.queue("Hello")
    assert relay.answer(duet.SEND_TOOL, asked)["behavior"] == "deny"
    assert relay.sent == 0 and relay.drop() == "Hello"


def test_one_message_is_one_call():
    relay = duet.Relay(TARGET)
    relay.queue("Hello")
    assert relay.answer(duet.SEND_TOOL, ASKED)["behavior"] == "allow"
    # Again, or an answer Claude thinks up to what Duet sent: refused.
    assert relay.answer(duet.SEND_TOOL, ASKED)["behavior"] == "deny"
    assert relay.sent == 1


def test_the_repeat_with_your_words_in_it_is_let_through_once():
    # Claude Code asks again when the answer changed the input (2.1.354).
    relay = duet.Relay(TARGET)
    relay.queue("Hello")
    changed = relay.answer(duet.SEND_TOOL, ASKED)["updatedInput"]
    assert relay.answer(duet.SEND_TOOL, changed) == {"behavior": "allow", "updatedInput": changed}
    assert relay.answer(duet.SEND_TOOL, changed)["behavior"] == "deny"
    assert relay.sent == 1


@pytest.mark.parametrize("change", [{"message": "Something else"},
                                    {"to": "bridge:session_01SomeoneElseElse"}])
def test_a_repeat_with_anything_changed_is_refused(change):
    relay = duet.Relay(TARGET)
    relay.queue("Hello")
    changed = relay.answer(duet.SEND_TOOL, ASKED)["updatedInput"]
    assert relay.answer(duet.SEND_TOOL, {**changed, **change})["behavior"] == "deny"
    assert relay.answer(duet.SEND_TOOL, changed)["behavior"] == "deny"


def test_any_other_tool_is_refused_and_leaves_the_message_waiting():
    relay = duet.Relay(TARGET)
    relay.queue("Hello")
    assert relay.answer("Bash", ASKED)["behavior"] == "deny"
    assert relay.answer(duet.SEND_TOOL, ASKED)["behavior"] == "allow"


def test_a_message_that_did_not_go_is_not_sent_later():
    relay = duet.Relay(TARGET)
    relay.queue("Hello")
    with pytest.raises(RuntimeError):
        relay.queue("Hello again")
    assert relay.drop() == "Hello"
    assert relay.answer(duet.SEND_TOOL, ASKED)["behavior"] == "deny"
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
            runner.respond(event.request.request_id, relay.answer(
                event.request.tool_name, event.request.input))
        if event.kind in ("finished", "failed"):
            done.set()
    runner = cli.TurnRunner(
        [sys.executable, str(FAKE_CLAUDE)], str(tmp_path), relay.queue("Good morning"), on_event,
        env=cli.child_environment({**cli.child_environment(), "FAKE_CLAUDE_MODE": "ask",
                                   "FAKE_CLAUDE_ASK_TOOL": duet.SEND_TOOL,
                                   "FAKE_CLAUDE_ASK_INPUT": json.dumps(ASKED),
                                   "FAKE_CLAUDE_LOG": str(log)}))
    runner.start()
    assert done.wait(30)
    runner.join(30)
    answer = json.loads(log.read_text(encoding="utf-8"))["answer"]["response"]["response"]
    assert answer["behavior"] == "allow"
    assert answer["updatedInput"]["to"] == f"bridge:{TARGET}"
    assert answer["updatedInput"]["message"].endswith("\n\nGood morning")
