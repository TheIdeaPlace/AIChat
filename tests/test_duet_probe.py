"""tools/duet_probe.py (#878) against a made-up claude, so the one real run
isn't spent on a mistake in it."""
import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "tools"))

import duet_probe  # noqa: E402

TARGET = "session_01TestTestTestTest"

FAKE = r'''
import json, re, sys
MODE, again, sent_count = sys.argv[1], False, 0
def out(**k): sys.stdout.write(json.dumps(k) + "\n"); sys.stdout.flush()
for raw in iter(sys.stdin.readline, ""):
    m = json.loads(raw)
    open(sys.argv[2], "a", encoding="utf-8").write(raw)
    if m["type"] == "control_request":
        sub, answer = m["request"]["subtype"], {"request_id": m["request_id"], "subtype": "success"}
        if sub == "initialize":
            account = {"subscriptionType": "max", "apiProvider": "firstParty"}
            if MODE == "key": account["apiKeySource"] = "ANTHROPIC_API_KEY"
            answer["response"] = {"account": account}
        elif MODE == "offline":
            answer.update(subtype="error", error="not available")
        out(type="control_response", response=answer)
    elif m["type"] == "user":
        out(type="system", subtype="init", apiKeySource="none")
        if MODE == "unasked":
            out(type="result", result="SENT"); continue
        out(type="control_request", request_id="r1", request={"subtype": "can_use_tool",
            "tool_name": "SendMessage", "input": {
                "to": "bridge:session_01TestTestTestTest",
                "message": "The Chat Place fills this in."}})
    elif m["type"] == "control_response":
        sent = m["response"]["response"].get("updatedInput")
        if sent and "heron" in sent["message"] and not again:
            again = True  # a changed input is asked about once more
            out(type="control_request", request_id="r2", request={"subtype": "can_use_tool",
                "tool_name": "SendMessage", "input": sent})
            continue
        sent = sent or {"to": "", "message": "heron-refused"}
        text = sent["message"]
        if MODE == "refused" or not sent["to"].startswith("bridge:"):
            # As 2.1.354 says it, before the turn ends as any other does.
            out(type="user", message={"role": "user", "content": []}, tool_use_result={
                "success": False, "message": "No agent named 'x' is reachable."})
        out(type="result", result="SENT")
        sent_count += 1
        if MODE != "silent" and (MODE != "once" or sent_count == 1):
            out(type="user", message={"role": "user", "content": "x"}, origin={"kind": "peer",
                "name": "Duet", "from": "bridge:x", "body": re.search(r"heron-\w+", text).group()})
            out(type="result", result="RECEIVED")  # the turn the answer started
        again = False
'''


@pytest.fixture
def probe(tmp_path):
    fake, log, said = tmp_path / "fake.py", tmp_path / "log", []
    fake.write_text(FAKE, encoding="utf-8")

    def go(mode, wait=5.0, check=False, again=0):
        code = duet_probe.run([sys.executable, str(fake), mode, str(log)], TARGET, wait, check,
                              say=lambda text, **_: said.append(text), again=again)
        sent = [json.loads(line) for line in log.read_text(encoding="utf-8").splitlines()]
        return code, said, [m["type"] for m in sent]
    return go


def test_an_answer_with_the_word_passes(probe):
    code, said, sent = probe("answers")
    assert code == 0 and said[-1].endswith("RESULT: Duet's answer came back")
    assert sent == ["control_request", "control_request", "user", "control_response",
                    "control_response"]


@pytest.mark.parametrize("mode,code,first,second", [
    ("answers", 0, "Duet's answer came back", "Duet's answer came back"),
    ("once", 1, "Duet's answer came back", "no answer from Duet in time"),
    ("silent", 1, "no answer from Duet in time", "no answer from Duet in time")])
def test_a_second_message_later_has_its_own_outcome(probe, mode, code, first, second):
    got, said, sent = probe(mode, wait=0.3, again=0.8)
    assert got == code
    assert said[-1].endswith(f"RESULT: message 1: {first}; message 2: {second}")
    assert sent.count("user") == 2


def test_the_check_sends_nothing(probe):
    code, said, sent = probe("answers", check=True)
    assert code == 0 and "nothing was sent" in said[-1] and sent == ["control_request"]


@pytest.mark.parametrize("mode,words", [("key", "an API key"), ("offline", "Remote Control is off")])
def test_nothing_is_sent_when_it_could_not_work(probe, mode, words):
    code, said, sent = probe(mode)
    assert code == 1 and "nothing sent" in said[-1] and words in said[-1]
    assert "user" not in sent


@pytest.mark.parametrize("mode,words", [("silent", "no answer from Duet in time"),
                                        ("unasked", "never asked")])
def test_other_endings_say_which(probe, mode, words):
    code, said, _sent = probe(mode, wait=0.5)
    assert code == 1 and words in said[-1]


def test_a_message_that_was_not_taken_ends_at_once_and_says_why(probe):
    code, said, _sent = probe("refused", wait=60)
    assert code == 1 and "not sent: No agent named" in said[-1]


def test_the_environment_keeps_nothing_of_the_session_it_runs_in(monkeypatch):
    for name in ("ANTHROPIC_API_KEY", "CLAUDECODE", "CLAUDE_CODE_SESSION_ID"):
        monkeypatch.setenv(name, "x")
    monkeypatch.setenv("CLAUDE_CONFIG_DIR", "c")
    env = duet_probe.environment()
    assert not {"ANTHROPIC_API_KEY", "CLAUDECODE", "CLAUDE_CODE_SESSION_ID"} & set(env)
    assert env["CLAUDE_CONFIG_DIR"] == "c"
