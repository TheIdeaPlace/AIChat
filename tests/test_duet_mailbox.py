"""The Duet mailbox (#878): relay/index.php under PHP's own web server, with
The Chat Place's side on one end and an MCP client's requests on the other."""
import hashlib
import json
import os
import shutil
import signal
import socket
import subprocess
import time
import urllib.error
import urllib.request
from pathlib import Path

import pytest

from thechatplace.duet_mailbox import Mailbox, MailboxError

PHP = shutil.which("php")
pytestmark = pytest.mark.skipif(not PHP or os.name == "nt", reason="needs PHP")
RELAY = Path(__file__).resolve().parent.parent / "relay" / "index.php"
TASKS = "io.modelcontextprotocol/tasks"


def _hash(key):
    return hashlib.sha256(key.encode()).hexdigest()


class Duet:
    def __init__(self, address, key="for-duet", tasks=True):
        self.address, self.tasks = f"{address}?key={key}", tasks

    def ask(self, method, **params):
        extensions = {"extensions": {TASKS: {}}} if self.tasks else {}
        params["_meta"] = {"io.modelcontextprotocol/protocolVersion": "2026-07-28",
                           "io.modelcontextprotocol/clientCapabilities": extensions}
        body = {"jsonrpc": "2.0", "id": 1, "method": method, "params": params}
        with urllib.request.urlopen(urllib.request.Request(
                self.address, json.dumps(body).encode()), timeout=10) as response:
            return json.load(response)

    def call(self, name, **arguments):
        return self.ask("tools/call", name=name, arguments=arguments)["result"]

    def get(self, task):
        return self.ask("tasks/get", taskId=task["taskId"])["result"]


@pytest.fixture
def server(tmp_path):
    config, data = tmp_path / "config.php", tmp_path / "data"
    config.write_text(f"<?php return ['duet_key_sha256' => '{_hash('for-duet')}', "
                      f"'app_key_sha256' => '{_hash('for-app')}', 'data' => '{data}'];")
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        port = probe.getsockname()[1]
    process = subprocess.Popen(
        [PHP, "-S", f"127.0.0.1:{port}", str(RELAY)], start_new_session=True,
        env={**os.environ, "DUET_MAILBOX_CONFIG": str(config), "NO_PROXY": "127.0.0.1"},
        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    for _ in range(100):
        try:
            socket.create_connection(("127.0.0.1", port), 0.1).close()
            break
        except OSError:
            time.sleep(0.05)
    yield f"http://127.0.0.1:{port}/", data
    os.killpg(process.pid, signal.SIGKILL)
    process.wait(10)


@pytest.fixture(autouse=True)
def direct(monkeypatch):
    monkeypatch.setenv("NO_PROXY", "127.0.0.1")


def test_a_conversation(server):
    app, duet = Mailbox(server[0], "for-app"), Duet(server[0])
    assert not app.news().listening
    wait = duet.call("wait_for_message")
    assert wait["resultType"] == "task" and wait["status"] == "working"
    assert duet.get(wait)["status"] == "working" and app.news().listening
    words = 'Line one\n"quoted" & <b>é</b>'
    first = app.new_id()
    app.send(words, first)
    done = duet.get(wait)
    assert done["status"] == "completed" and words in done["result"]["content"][0]["text"]
    assert first in app.news().delivered
    assert duet.get(wait) == {**done, "lastUpdatedAt": duet.get(wait)["lastUpdatedAt"]}  # asked twice
    after = duet.call("reply_and_wait", text="Hello back", message_id=first)
    assert after["status"] == "working"
    replies = app.news().replies
    assert [(r.number, r.text, r.to) for r in replies] == [(1, "Hello back", first)]
    assert app.news(after=1).replies == []


def test_retries_say_nothing_twice(server):
    app, duet = Mailbox(server[0], "for-app"), Duet(server[0])
    one = app.new_id()
    app.send("Hello", one)
    app.send("Hello", one)
    duet.call("reply_and_wait", text="Hi", message_id=one)
    wait = duet.call("reply_and_wait", text="Hi", message_id=one)
    assert len(app.news().replies) == 1
    assert duet.get(wait)["status"] == "completed"
    assert duet.get(duet.call("wait_for_message"))["status"] == "working"


def test_a_newer_wait_takes_over_and_loses_nothing(server):
    app, duet = Mailbox(server[0], "for-app"), Duet(server[0])
    old, new = duet.call("wait_for_message"), duet.call("wait_for_message")
    app.send("Hello", app.new_id())
    assert duet.get(old)["status"] == "cancelled"
    assert duet.get(new)["status"] == "completed"
    last = duet.call("wait_for_message")
    duet.ask("tasks/cancel", taskId=last["taskId"])
    assert not app.news().listening


def test_messages_wait_their_turn_while_nobody_listens(server):
    app, duet = Mailbox(server[0], "for-app"), Duet(server[0])
    app.send("First", app.new_id())
    app.send("Second", app.new_id())
    assert "First" in duet.get(duet.call("wait_for_message"))["result"]["content"][0]["text"]
    assert "Second" in duet.get(duet.call("wait_for_message"))["result"]["content"][0]["text"]


def test_a_client_that_cannot_wait_is_told_so(server):
    app, duet = Mailbox(server[0], "for-app"), Duet(server[0], tasks=False)
    assert "No message yet" in duet.call("wait_for_message")["content"][0]["text"]
    app.send("Hello", app.new_id())
    assert "Hello" in duet.call("wait_for_message")["content"][0]["text"]


def test_neither_side_has_the_others_key(server):
    with pytest.raises(MailboxError, match="key"):
        Mailbox(server[0], "for-duet").news()
    for key in ("for-app", "", "wrong"):
        with pytest.raises(urllib.error.HTTPError) as refused:
            Duet(server[0], key).call("wait_for_message")
        assert refused.value.code == 404


def test_what_it_refuses(server):
    app, duet = Mailbox(server[0], "for-app"), Duet(server[0])
    with pytest.raises(MailboxError):
        app.send("   ", app.new_id())
    assert duet.call("reply_and_wait", text=" ")["isError"]
    assert duet.ask("tools/call", name="other")["error"]["code"] == -32602
    assert duet.ask("tasks/get", taskId="other")["error"]["code"] == -32602
    assert app.news().replies == []


def test_a_damaged_conversation_is_never_written_over(server):
    app = Mailbox(server[0], "for-app")
    app.send("Hello", app.new_id())
    (server[1] / "conversation.json").write_text("{half")
    with pytest.raises(MailboxError):
        app.news()
    assert (server[1] / "conversation.json").read_text() == "{half"


@pytest.mark.parametrize("address", ["http://example.com/duet/", "ftp://example.com", "example.com", ""])
def test_the_address_must_be_https(address):
    with pytest.raises(ValueError):
        Mailbox(address, "k")
