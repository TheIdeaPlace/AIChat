"""The read-only host and client for reading another computer's chats (#171).

The protocol and its refusals are tested in-process; the round trips start
the real host as a child process (``python -m thechatplace --host-stdio``)
against synthetic sessions. A child process can't be monkeypatched, so it is
pointed at temporary folders through the environment variables the app
already reads for its paths (APPDATA, LOCALAPPDATA, XDG_CONFIG_HOME, HOME,
USERPROFILE and CLAUDE_CONFIG_DIR); nothing test-only was added to the app.
Every transcript here is invented (records.py).
"""
from __future__ import annotations

import io
import json
import os
import sys
from pathlib import Path

import pytest

import records
from thechatplace import __version__, platform_paths, remote_client, remote_host
from thechatplace.own_store import OwnSession, OwnSessionStore
from thechatplace.remote_client import HostClient, RemoteError
from thechatplace.remote_host import Host
from thechatplace.sessions import IDLE, OWN, TERMINAL, SessionInfo
from thechatplace.speech import SpeechSettings
from thechatplace.transcript import ChatMessage

REPO = Path(__file__).resolve().parent.parent
CLAUDE_ID = "aaaaaaaa-1111-4222-8333-444444444444"
TERMINAL_ID = "bbbbbbbb-1111-4222-8333-444444444444"
CODEX_ID = "019a0000-0000-7000-8000-000000000001"


# -- in-process: the protocol ---------------------------------------------------

def _info(cli_id, title, provider="claude", source=OWN, activity=1_000):
    return SessionInfo(source=source, key=f"{source}:{cli_id}", title=title, cwd="/work/example",
                       cli_session_id=cli_id, last_activity_ms=activity, state=IDLE, provider=provider)


def _host(messages=None):
    sessions = [_info(CLAUDE_ID, "Plan the garden"),
                _info(CODEX_ID, "Sort the photos", provider="codex", activity=500)]
    read_calls = []

    def read(info):
        read_calls.append(info.cli_session_id)
        return messages if messages is not None else [
            ChatMessage("user", "How deep should the beds be?", timestamp="2026-12-01T10:00:00Z"),
            ChatMessage("assistant", "About thirty centimeters.", timestamp="2026-12-01T10:00:05Z")]
    host = Host(collect=lambda: sessions, read=read, computer="TESTPC")
    host.read_calls = read_calls
    return host


def _ask(host, message):
    line = message if isinstance(message, bytes) else json.dumps(message).encode("utf-8")
    return host.handle_line(line)


def _listed(host):
    response = _ask(host, {"id": 1, "op": "list_sessions"})
    assert response["ok"], response
    return response["result"]["sessions"]


def test_hello_says_protocol_version_and_computer():
    response = _ask(_host(), {"id": "a", "op": "hello"})
    assert response == {"id": "a", "ok": True, "result": {
        "protocol": remote_host.PROTOCOL_VERSION, "app": "The Chat Place", "version": __version__,
        "computer": "TESTPC", "operations": ["hello", "list_sessions", "read_session"],
        "limits": {"request_bytes": remote_host.MAX_REQUEST_BYTES,
                   "messages": remote_host.MAX_MESSAGES, "text_chars": remote_host.MAX_TEXT_CHARS}}}


def test_list_gives_opaque_ids_never_paths_or_native_ids():
    rows = _listed(_host())
    assert [r["title"] for r in rows] == ["Plan the garden", "Sort the photos"]
    claude, codex = rows
    assert claude["provider"] == "claude" and claude["readable"] is True
    assert claude["kind"] == "Chat Place session" and claude["state"] == IDLE
    assert claude["last_activity_ms"] == 1_000 and claude["last_activity"] == "1970-01-01T00:00:01Z"
    assert codex["provider"] == "codex" and codex["readable"] is False
    text = json.dumps(rows)
    assert CLAUDE_ID not in text and CODEX_ID not in text and "/work/example" not in text
    assert len({r["id"] for r in rows}) == 2


def test_read_returns_messages_by_listed_id():
    host = _host()
    session = _listed(host)[0]["id"]
    response = _ask(host, {"id": 2, "op": "read_session", "params": {"session": session}})
    assert response["ok"] and response["id"] == 2
    result = response["result"]
    assert result["title"] == "Plan the garden" and result["total"] == 2 and result["omitted"] == 0
    assert [(m["kind"], m["text"]) for m in result["messages"]] == [
        ("user", "How deep should the beds be?"), ("assistant", "About thirty centimeters.")]
    assert host.read_calls == [CLAUDE_ID]


def test_read_keeps_the_newest_messages_within_the_limit():
    messages = [ChatMessage("user", f"message {n}") for n in range(10)]
    host = _host(messages)
    session = _listed(host)[0]["id"]
    result = _ask(host, {"id": 2, "op": "read_session",
                         "params": {"session": session, "limit": 3}})["result"]
    assert [m["text"] for m in result["messages"]] == ["message 7", "message 8", "message 9"]
    assert result["total"] == 10 and result["omitted"] == 7


def test_read_cuts_long_text_and_keeps_within_the_size_budget(monkeypatch):
    monkeypatch.setattr(remote_host, "MAX_RESPONSE_CHARS", remote_host.MAX_TEXT_CHARS * 2)
    long = "x" * (remote_host.MAX_TEXT_CHARS + 50)
    host = _host([ChatMessage("assistant", long) for _ in range(5)])
    session = _listed(host)[0]["id"]
    result = _ask(host, {"id": 2, "op": "read_session", "params": {"session": session}})["result"]
    assert len(result["messages"]) == 2 and result["omitted"] == 3
    assert all(m["cut"] and len(m["text"]) == remote_host.MAX_TEXT_CHARS for m in result["messages"])


def test_read_needs_an_id_from_the_latest_listing():
    host = _host()
    old = _listed(host)[0]["id"]
    _listed(host)
    response = _ask(host, {"id": 3, "op": "read_session", "params": {"session": old}})
    assert response["error"]["code"] == remote_host.UNKNOWN_SESSION and host.read_calls == []


def test_read_before_any_listing_and_paths_are_unknown_sessions():
    host = _host()
    for session in (CLAUDE_ID, "../../.ssh/id_rsa", "C:\\Users\\x\\a.jsonl", ""):
        response = _ask(host, {"id": 4, "op": "read_session", "params": {"session": session}})
        assert response["error"]["code"] == remote_host.UNKNOWN_SESSION
    assert host.read_calls == []


def test_codex_chats_are_listed_but_not_read_yet():
    host = _host()
    codex = _listed(host)[1]["id"]
    response = _ask(host, {"id": 5, "op": "read_session", "params": {"session": codex}})
    assert response["error"]["code"] == remote_host.NOT_SUPPORTED and host.read_calls == []


def test_a_session_with_no_history_says_so():
    host = Host(collect=lambda: [_info(CLAUDE_ID, "Gone")], read=lambda info: None, computer="X")
    session = _listed(host)[0]["id"]
    response = _ask(host, {"id": 6, "op": "read_session", "params": {"session": session}})
    assert response["error"]["code"] == remote_host.NOT_SUPPORTED


@pytest.mark.parametrize("line, code", [
    (b"not json", remote_host.PARSE_ERROR),
    (b"\xff\xfe", remote_host.PARSE_ERROR),
    (b"[" * 4000, remote_host.PARSE_ERROR),
    (b"[1, 2]", remote_host.INVALID_REQUEST),
    (b'"hello"', remote_host.INVALID_REQUEST),
    (b'{"op": "hello"}', remote_host.INVALID_REQUEST),
    (b'{"id": true, "op": "hello"}', remote_host.INVALID_REQUEST),
    (b'{"id": -1, "op": "hello"}', remote_host.INVALID_REQUEST),
    (b'{"id": 1.5, "op": "hello"}', remote_host.INVALID_REQUEST),
    (b'{"id": "", "op": "hello"}', remote_host.INVALID_REQUEST),
    (b'{"id": [1], "op": "hello"}', remote_host.INVALID_REQUEST),
    (('{"id": "' + "a" * 65 + '", "op": "hello"}').encode(), remote_host.INVALID_REQUEST),
    (b'{"id": 1}', remote_host.INVALID_REQUEST),
    (b'{"id": 1, "op": 7}', remote_host.INVALID_REQUEST),
    (b'{"id": 1, "op": "hello", "extra": 1}', remote_host.INVALID_REQUEST),
    (b'{"id": 1, "op": "send_message"}', remote_host.UNKNOWN_OPERATION),
    (b'{"id": 1, "op": "delete_session"}', remote_host.UNKNOWN_OPERATION),
    (b'{"id": 1, "op": "__init__"}', remote_host.UNKNOWN_OPERATION),
    (b'{"id": 1, "op": "hello", "params": []}', remote_host.INVALID_PARAMS),
    (b'{"id": 1, "op": "hello", "params": {"path": "/etc"}}', remote_host.INVALID_PARAMS),
    (b'{"id": 1, "op": "read_session"}', remote_host.INVALID_PARAMS),
    (b'{"id": 1, "op": "read_session", "params": {"session": 5}}', remote_host.INVALID_PARAMS),
    (b'{"id": 1, "op": "read_session", "params": {"session": "s", "limit": "9"}}', remote_host.INVALID_PARAMS),
    (b'{"id": 1, "op": "read_session", "params": {"session": "s", "limit": true}}', remote_host.INVALID_PARAMS),
    (b'{"id": 1, "op": "read_session", "params": {"session": "s", "limit": 0}}', remote_host.INVALID_PARAMS),
    (b'{"id": 1, "op": "read_session", "params": {"session": "s", "limit": 501}}', remote_host.INVALID_PARAMS),
    (b'{"id": 1, "op": "read_session", "params": {"session": "s", "path": "x"}}', remote_host.INVALID_PARAMS),
])
def test_bad_requests_are_refused_with_a_code(line, code):
    response = _host().handle_line(line)
    assert response["ok"] is False and response["error"]["code"] == code
    assert response["error"]["message"]


def test_a_refusal_echoes_a_valid_id_only():
    host = _host()
    assert _ask(host, {"id": 9, "op": "nope"})["id"] == 9
    assert _ask(host, {"id": True, "op": "nope"})["id"] is None
    assert host.handle_line(b"garbage")["id"] is None


def test_a_failing_data_source_is_an_error_not_a_crash():
    def broken():
        raise OSError("disk on fire at C:\\secret\\place")
    response = Host(collect=broken, computer="X").handle_line(b'{"id": 1, "op": "list_sessions"}')
    assert response["error"]["code"] == remote_host.INTERNAL
    assert "secret" not in response["error"]["message"]


def test_serve_answers_each_line_and_refuses_an_overlong_one():
    host = _host()
    long = b'{"id": 1, "op": "hello", "params": {"x": "' + b"y" * 10_000 + b'"}}'
    data = b'{"id": 1, "op": "hello"}\n\n' + long + b'\n{"id": 2, "op": "hello"}\r\n{"id": 3, "op": "hello"}'
    out = io.BytesIO()
    remote_host.serve(host, io.BytesIO(data), out)
    replies = [json.loads(line) for line in out.getvalue().splitlines()]
    assert [(r["id"], r["ok"]) for r in replies] == [(1, True), (None, False), (2, True), (3, True)]
    assert replies[1]["error"]["code"] == remote_host.TOO_LONG


def test_half_an_emoji_in_a_title_or_message_is_sent_not_a_crash():
    """A transcript can hold a lone surrogate (an emoji cut in half); strict
    UTF-8 can't encode it, so answers go out as ASCII with escapes."""
    host = Host(collect=lambda: [_info(CLAUDE_ID, "Plants \ud83d")],
                read=lambda info: [ChatMessage("assistant", "Done \ud83d!")], computer="X")
    out = io.BytesIO()
    remote_host.serve(host, io.BytesIO(b'{"id": 1, "op": "list_sessions"}\n'), out)
    listed = json.loads(out.getvalue())
    assert listed["ok"] and listed["result"]["sessions"][0]["title"] == "Plants \ud83d"
    out = io.BytesIO()
    request = {"id": 2, "op": "read_session", "params": {"session": listed["result"]["sessions"][0]["id"]}}
    remote_host.serve(host, io.BytesIO(json.dumps(request).encode() + b"\n"), out)
    assert json.loads(out.getvalue())["result"]["messages"][0]["text"] == "Done \ud83d!"


def test_an_answer_that_cannot_be_encoded_becomes_an_error():
    line = remote_host.encode({"id": 4, "ok": True, "result": {"bad": object()}})
    assert json.loads(line) == remote_host.error_response(
        4, remote_host.INTERNAL, "Internal error (the answer couldn't be encoded).")


def test_listing_leaves_an_old_format_store_untouched(tmp_path, monkeypatch):
    """Loading the store as the window does would migrate a mixed one; the
    host opens it read-only, so a remote listing writes nothing."""
    data = tmp_path / "data"
    data.mkdir()
    store_file = data / "sessions.json"
    store_file.write_text(json.dumps({"version": 1, "sessions": [
        {"cli_session_id": CODEX_ID, "title": "Photo sorting", "cwd": "C:\\work", "provider": "codex"}]}),
        encoding="utf-8")
    before = {p.name: p.read_bytes() for p in data.iterdir() if p.is_file()}
    monkeypatch.setattr(platform_paths, "app_data_dir", lambda: data)
    sessions = remote_host.collect_sessions()
    assert [s.title for s in sessions if s.provider == "codex"] == ["Photo sorting"]
    assert {p.name: p.read_bytes() for p in data.iterdir() if p.is_file()} == before
    with pytest.raises(OSError):
        OwnSessionStore(store_file, read_only=True).save()


def test_a_damaged_store_is_not_moved_aside_by_the_host(tmp_path):
    store_file = tmp_path / "sessions.json"
    store_file.write_text("{not json", encoding="utf-8")
    store = OwnSessionStore(store_file, read_only=True)
    assert store.all(provider=None) == [] and store.load_error
    assert [p.name for p in tmp_path.iterdir()] == ["sessions.json"]


def test_a_request_exactly_at_the_limit_is_read():
    padding = remote_host.MAX_REQUEST_BYTES - len(b'{"id": "", "op": "hello"}')
    line = b'{"id": "' + b"a" * 64 + b'", "op": "hello"}'
    line = line[:-1] + b" " * (padding - 64) + b"}"
    assert len(line) == remote_host.MAX_REQUEST_BYTES
    out = io.BytesIO()
    remote_host.serve(_host(), io.BytesIO(line + b"\n"), out)
    assert json.loads(out.getvalue())["ok"] is True


def test_hosting_setting_is_off_unless_truly_on(tmp_path):
    path = tmp_path / "speech.json"
    assert SpeechSettings().remote_hosting_enabled is False
    assert remote_host.hosting_enabled(path) is False
    for value in ("true", 1, "yes", None):
        path.write_text(json.dumps({remote_host.SETTING: value}), encoding="utf-8")
        assert remote_host.hosting_enabled(path) is False
    path.write_text("{not json", encoding="utf-8")
    assert remote_host.hosting_enabled(path) is False
    path.write_text(json.dumps({remote_host.SETTING: True}), encoding="utf-8")
    assert remote_host.hosting_enabled(path) is True
    settings = SpeechSettings.load(path)
    settings.save(path)
    assert json.loads(path.read_text(encoding="utf-8"))[remote_host.SETTING] is True


# -- in-process: the real data sources ---------------------------------------------

def _write_transcript(projects: Path, cli_id: str, entrypoint: str, texts):
    folder = projects / "C--work-example"
    folder.mkdir(parents=True, exist_ok=True)
    chain = []
    for index, text in enumerate(texts):
        if index % 2 == 0:
            chain.append(records.user_text(text, sessionId=cli_id, entrypoint=entrypoint,
                                           cwd="C:\\work\\example"))
        else:
            chain.append(records.assistant_block(records.text_block(text), message_id=f"msg_{index}",
                                                 sessionId=cli_id, entrypoint=entrypoint,
                                                 cwd="C:\\work\\example"))
    (folder / f"{cli_id}.jsonl").write_text("\n".join(records.lines(*chain)) + "\n", encoding="utf-8")


def _synthetic_computer(root: Path) -> dict:
    """Folders like a computer's, with an own Claude chat, a terminal session
    and an own Codex chat, and the environment that points the app at them."""
    appdata, local, home, claude = (root / "appdata", root / "local", root / "home", root / "claude")
    for folder in (appdata, local, home, claude):
        folder.mkdir(parents=True, exist_ok=True)
    env = {"APPDATA": str(appdata), "LOCALAPPDATA": str(local), "XDG_CONFIG_HOME": str(appdata),
           "HOME": str(home), "USERPROFILE": str(home), "CLAUDE_CONFIG_DIR": str(claude)}
    data = Path(env["APPDATA"]) / platform_paths.APP_DIR_NAME
    if sys.platform == "darwin":
        data = home / "Library" / "Application Support" / platform_paths.APP_DIR_NAME
    data.mkdir(parents=True, exist_ok=True)
    _write_transcript(claude / "projects", CLAUDE_ID, "sdk-cli",
                      ["Plan a small vegetable garden.", "Start with three raised beds.",
                       "What goes in the first bed?", "Tomatoes and basil."])
    _write_transcript(claude / "projects", TERMINAL_ID, "cli",
                      ["Count the words in the notes.", "There are forty-two."])
    store = OwnSessionStore(data / "sessions.json")
    store.add(OwnSession(CLAUDE_ID, "Garden plan", "C:\\work\\example",
                         created_ms=1_700_000_000_000, last_activity_ms=1_700_000_100_000))
    store.add(OwnSession(CODEX_ID, "Photo sorting", "C:\\work\\example", provider="codex",
                         created_ms=1_700_000_000_000, last_activity_ms=1_600_000_000_000))
    store.save()
    return {"env": env, "data": data}


def _point_at(monkeypatch, computer):
    for name, value in computer["env"].items():
        monkeypatch.setenv(name, value)
    monkeypatch.setattr(platform_paths, "app_data_dir", lambda: computer["data"])
    # conftest keeps every test away from real terminal sessions; these are invented.
    from thechatplace import hub
    projects = Path(computer["env"]["CLAUDE_CONFIG_DIR"]) / "projects"
    monkeypatch.setattr(hub, "terminal_projects_dir", lambda: projects)


def test_real_sources_list_and_read_synthetic_sessions(tmp_path, monkeypatch):
    computer = _synthetic_computer(tmp_path)
    _point_at(monkeypatch, computer)
    host = Host(computer="X")
    rows = _listed(host)
    by_title = {r["title"]: r for r in rows}
    assert by_title["Garden plan"]["provider"] == "claude" and by_title["Garden plan"]["readable"]
    assert by_title["Photo sorting"]["provider"] == "codex" and not by_title["Photo sorting"]["readable"]
    terminal = [r for r in rows if r["kind"] == "terminal session"]
    assert len(terminal) == 1 and terminal[0]["readable"]
    garden = _ask(host, {"id": 2, "op": "read_session",
                         "params": {"session": by_title["Garden plan"]["id"]}})["result"]
    assert [m["text"] for m in garden["messages"]] == [
        "Plan a small vegetable garden.", "Start with three raised beds.",
        "What goes in the first bed?", "Tomatoes and basil."]
    assert garden["messages"][0]["kind"] == "user" and garden["messages"][1]["kind"] == "assistant"


# -- the client --------------------------------------------------------------------

@pytest.mark.parametrize("host", ["devbox", "devbox.local", "user@devbox", "10.0.0.5", "a-b_c@host-2",
                                  "[fe80::1]"])
def test_ssh_command_is_an_argument_list(host):
    command = remote_client.ssh_command(host, ssh="ssh")
    assert command == ["ssh", "-o", "BatchMode=yes", "-o", "ConnectTimeout=15", "-T", "--", host,
                       "thechatplace", "--host-stdio"]


@pytest.mark.parametrize("host", ["", "-oProxyCommand=calc", "dev box", "dev;calc", "a@b@c", "dev$(x)",
                                  "dev`x`", "dev|x", "dev\nbox", "-", "@host", "x" * 300, None, 5])
def test_ssh_command_refuses_bad_host_names(host):
    with pytest.raises(RemoteError) as caught:
        remote_client.ssh_command(host, ssh="ssh")
    assert caught.value.code == "invalid_host"


@pytest.mark.parametrize("words", [[], ["the chat place"], ["tcp;rm"], ["tcp", "&&", "x"], ["$HOME/tcp"],
                                   ["the\\ chat"]])
def test_ssh_command_refuses_bad_remote_words(words):
    with pytest.raises(RemoteError):
        remote_client.ssh_command("devbox", words, ssh="ssh")


def test_ssh_command_needs_ssh(monkeypatch):
    monkeypatch.setattr(platform_paths, "ssh_program", lambda: None)
    with pytest.raises(RemoteError) as caught:
        remote_client.ssh_command("devbox")
    assert caught.value.code == "ssh_missing"


def test_local_command_runs_this_python():
    assert remote_client.local_command() == [sys.executable, "-m", "thechatplace", "--host-stdio"]


def _fake_host(tmp_path, body):
    script = tmp_path / "fake_host.py"
    script.write_text(body, encoding="utf-8")
    return [sys.executable, "-I", str(script)]


def test_client_times_out_and_stops_a_silent_host(tmp_path):
    command = _fake_host(tmp_path, "import time\ntime.sleep(60)\n")
    client = HostClient(command, timeout=0.5).start()
    with pytest.raises(RemoteError) as caught:
        client.hello()
    assert caught.value.code == "timeout"
    assert client.close(wait=10) is not None


def test_client_reports_a_host_that_ends(tmp_path):
    command = _fake_host(tmp_path, "import sys\nsys.stderr.write('no luck here\\n')\n")
    with HostClient(command, timeout=10) as client:
        with pytest.raises(RemoteError) as caught:
            client.hello()
        assert caught.value.code == "host_exited" and "no luck here" in caught.value.message
        with pytest.raises(RemoteError):
            client.hello()


@pytest.mark.parametrize("answer", ['not json', '[1]', '{"id": 99, "ok": true, "result": {}}',
                                    '{"id": 1, "ok": "yes"}',
                                    '{"id": 99, "ok": false, "error": {"code": "x", "message": "y"}}'])
def test_client_refuses_a_bad_answer(tmp_path, answer):
    command = _fake_host(tmp_path, f"import sys\nsys.stdin.readline()\nprint({answer!r}, flush=True)\n"
                                   "sys.stdin.readline()\n")
    with HostClient(command, timeout=10) as client:
        with pytest.raises(RemoteError) as caught:
            client.hello()
    assert caught.value.code == "bad_response"


# -- round trips: the real host as a child process ----------------------------------

def _child_env(computer, hosting: bool) -> dict:
    env = dict(os.environ, **computer["env"], PYTHONPATH=str(REPO))
    env.pop("PYTHONHOME", None)
    if hosting:
        (computer["data"] / "speech.json").write_text(
            json.dumps({remote_host.SETTING: True}), encoding="utf-8")
    return env


def test_round_trip_lists_and_reads_through_a_child_host(tmp_path):
    computer = _synthetic_computer(tmp_path)
    env = _child_env(computer, hosting=True)
    with HostClient(remote_client.local_command(), timeout=60, env=env) as client:
        hello = client.hello()
        sessions = client.list_sessions()
        by_title = {s["title"]: s for s in sessions}
        garden = client.read_session(by_title["Garden plan"]["id"], limit=2)
        with pytest.raises(RemoteError) as codex:
            client.read_session(by_title["Photo sorting"]["id"])
        with pytest.raises(RemoteError) as unknown:
            client.read_session(CLAUDE_ID)
        with pytest.raises(RemoteError) as op:
            client.request("send_message", {"session": by_title["Garden plan"]["id"]})
        again = client.hello()
    assert client.close() == 0
    assert hello["protocol"] == remote_host.PROTOCOL_VERSION and hello["version"] == __version__
    assert hello["computer"] and again == hello
    assert set(by_title) >= {"Garden plan", "Photo sorting"}
    assert any(s["kind"] == "terminal session" for s in sessions)
    assert [m["text"] for m in garden["messages"]] == ["What goes in the first bed?", "Tomatoes and basil."]
    assert garden["total"] == 4 and garden["omitted"] == 2
    assert codex.value.code == remote_host.NOT_SUPPORTED
    assert unknown.value.code == remote_host.UNKNOWN_SESSION
    assert unknown.value.answered and codex.value.answered  # the connection is fine
    assert op.value.code == remote_host.UNKNOWN_OPERATION


def test_child_host_refuses_to_start_with_hosting_off(tmp_path):
    computer = _synthetic_computer(tmp_path)
    env = _child_env(computer, hosting=False)
    with HostClient(remote_client.local_command(), timeout=60, env=env) as client:
        with pytest.raises(RemoteError) as caught:
            client.hello()
    assert caught.value.code == remote_host.HOSTING_OFF
    assert not caught.value.answered  # it answered nothing in particular
    assert remote_host.SETTING_LABEL in caught.value.message
    assert client.close() == 3


# -- the smoke test's check -------------------------------------------------------

@pytest.mark.parametrize("hosting, child", [(False, "hosting_off"), (True, "hello")])
def test_self_test_answers_in_process_and_as_a_child(tmp_path, hosting, child):
    # Either answer from the child proves its stdin and stdout work.
    env = _child_env(_synthetic_computer(tmp_path), hosting=hosting)
    assert remote_host.self_test(timeout=60, env=env) == {
        "protocol": remote_host.PROTOCOL_VERSION, "in_process": "hello", "child": child}


def test_self_test_fails_when_the_child_cannot_answer(monkeypatch):
    monkeypatch.setattr(remote_client, "local_command",
                        lambda: [sys.executable, "-c", "import sys; sys.exit(5)"])
    with pytest.raises(RuntimeError, match="child process"):
        remote_host.self_test(timeout=30)


# -- recent computers and the settings file ---------------------------------------

def test_recent_computers_keep_only_names_ssh_can_use():
    assert remote_client.clean_recent(
        ["studio-pc", " lab-mac.local ", "-oProxyCommand=x", "two words", 7, "studio-pc",
         "me@studio-pc", ""]) == ["studio-pc", "lab-mac.local", "me@studio-pc"]
    assert remote_client.clean_recent(["Studio-PC", "studio-pc"]) == ["Studio-PC"]
    assert remote_client.clean_recent("studio-pc") == []
    assert remote_client.clean_recent(None) == []
    many = [f"pc-{i}" for i in range(15)]
    assert remote_client.clean_recent(many) == many[:remote_client.RECENT_COMPUTERS]


def test_remembering_puts_a_computer_first_once():
    assert remote_client.remember(["a-pc", "b-pc", "c-pc"], "b-pc") == ["b-pc", "a-pc", "c-pc"]
    assert remote_client.remember(["A-PC"], "a-pc") == ["a-pc"]
    full = [f"pc-{i}" for i in range(remote_client.RECENT_COMPUTERS)]
    assert remote_client.remember(full, "new-pc") == ["new-pc"] + full[:-1]


def test_hosting_and_recent_computers_round_trip_through_the_settings_file(tmp_path):
    path = tmp_path / "speech.json"
    assert SpeechSettings.load(path).remote_recent_computers == []
    settings = SpeechSettings(remote_hosting_enabled=True,
                              remote_recent_computers=["studio-pc", "me@lab-mac.local"])
    settings.save(path)
    loaded = SpeechSettings.load(path)
    assert loaded.remote_hosting_enabled is True
    assert loaded.remote_recent_computers == ["studio-pc", "me@lab-mac.local"]
    path.write_text(json.dumps({"remote_recent_computers": ["ok-pc", "-bad", {"x": 1}]}),
                    encoding="utf-8")
    assert SpeechSettings.load(path).remote_recent_computers == ["ok-pc"]


# -- what a person is told ----------------------------------------------------------

def _explained(code, message="", stderr=""):
    return remote_client.explain(RemoteError(code, message), "studio-pc", stderr)


def test_hosting_off_says_what_to_turn_on_over_there():
    text = _explained("hosting_off", "Hosting is off on this computer.")
    assert "On studio-pc" in text and "Settings" in text and remote_host.SETTING_LABEL in text


@pytest.mark.parametrize("stderr, words", [
    ("Host key verification failed.", "connect once with ssh studio-pc in a terminal"),
    ("No ED25519 host key is known for studio-pc and you have requested strict checking.\r\n"
     "Host key verification failed.", "doesn't know studio-pc's SSH host key yet"),
    ("@@@ WARNING: REMOTE HOST IDENTIFICATION HAS CHANGED! @@@\nHost key verification failed.",
     "ssh-keygen -R studio-pc"),
    ("me@studio-pc: Permission denied (publickey,password,keyboard-interactive).",
     "authorized_keys on studio-pc"),
    ("ssh: Could not resolve hostname studio-pc: No such host is known.",
     "Couldn't find a computer called studio-pc"),
    ("ssh: connect to host studio-pc port 22: Connection refused", "OpenSSH server"),
    ("ssh: connect to host studio-pc port 22: Connection timed out", "on the network"),
    ("'thechatplace' is not recognized as an internal or external command,",
     "The Chat Place didn't start on studio-pc"),
    ("bash: line 1: thechatplace: command not found", "--host-stdio"),
])
def test_ssh_failures_say_what_to_do(stderr, words):
    assert words in _explained("host_exited", "The host ended.", stderr)


def test_without_stderr_the_clients_message_is_read():
    # The client's host_exited message carries ssh's last line.
    assert "OpenSSH server" in _explained(
        "host_exited", "The host ended. ssh: connect to host studio-pc port 22: Connection refused")


@pytest.mark.parametrize("error, words", [
    (RemoteError("timeout", "No answer in 30 seconds."), "stopped answering"),
    (RemoteError("ssh_missing", ""), "Install OpenSSH Client"),
    (RemoteError("invalid_host", ""), "isn't a computer name"),
    (RemoteError("bad_response", ""), "same version"),
    (RemoteError("not_supported", "Reading this provider's chats isn't supported yet."),
     "isn't supported yet"),
    (RemoteError("unknown_session", "No such session in the latest listing."),
     "Press F5 to list its chats again"),
    (RemoteError("host_exited", "The host ended. Something else."), "The connection to studio-pc ended"),
    (FileNotFoundError(2, "ssh.exe"), "Couldn't start ssh"),
    (ValueError("x"), "Something went wrong"),
])
def test_other_failures_are_plain_sentences(error, words):
    text = remote_client.explain(error, "studio-pc")
    assert words in text
    assert "Traceback" not in text and "Errno" not in text
