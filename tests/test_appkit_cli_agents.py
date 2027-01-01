"""The Chat Place on app-kit's shared claude and codex code (#910).

``cli_agents`` and ``codex_app_server`` came from this app, so moving onto
them is mostly deletion. These tests prove, through the imported code, the
safety rules in CLAUDE.md that the moved code carries, and the five bugs in
the old copies that the move fixed. The rules this app still keeps in its
own code (never ``--bare``, desktop sessions read-only, refusing a resume)
keep their tests in test_claude_cli.py.
"""
import json
import subprocess
import sys
import threading
import time
from types import SimpleNamespace

import pytest
from theideaplace_appkit import cli_agents, codex_app_server

from thechatplace import billing, codex_signin, platform_paths, signin
from thechatplace import claude_cli as cli
from thechatplace.providers import codex_models
from thechatplace.providers.codex_rpc import (CodexRpcError, ReadOnlyCodexConnection, _Pending,
                                              is_chatgpt_account)


# -- what's imported -----------------------------------------------------------------------


def test_the_moved_code_is_app_kits():
    """platform_paths and claude_cli reach app-kit's code, so a fix there
    reaches this app; tests can still replace the names here."""
    assert platform_paths.ProcessTree is cli_agents.ProcessTree
    assert platform_paths.CodexServerProcess is codex_app_server.CodexServerProcess
    assert platform_paths.CODEX_BILLING_VARS is cli_agents.CODEX_BILLING_VARS
    assert cli.STRIPPED_VARS is cli_agents.CLAUDE_STRIPPED_VARS
    assert cli.SESSION_INJECTED_PREFIXES is cli_agents.CLAUDE_SESSION_INJECTED_PREFIXES
    assert is_chatgpt_account is codex_app_server.is_chatgpt_account
    assert billing.SUBSCRIPTION_TOKEN_SOURCES == ("claude.ai", "CLAUDE_CODE_OAUTH_TOKEN")


# -- safety rules, through the imported code ----------------------------------------------


def test_a_claude_child_never_gets_billing_or_host_session_variables():
    env = cli.child_environment({
        "PATH": "p", "CLAUDE_CONFIG_DIR": "c",
        # Billing: a key, a token, another endpoint, a cloud provider.
        "ANTHROPIC_API_KEY": "k", "anthropic_auth_token": "t", "ANTHROPIC_BASE_URL": "u",
        "CLAUDE_CODE_USE_BEDROCK": "1", "ANTHROPIC_FOUNDRY_API_KEY": "f",
        # A host Claude Code session's, by name and by family (CLAUDECODE is
        # app-kit's addition to the old list's users).
        "CLAUDECODE": "1", "CLAUDE_CODE_OAUTH_TOKEN": "o", "CLAUDE_CODE_SDK_NEW": "1",
        "Claude_Code_Host_Anything": "1"})
    assert env == {"PATH": "p", "CLAUDE_CONFIG_DIR": "c"}


def test_a_codex_child_never_gets_another_billing_route():
    env = platform_paths.codex_child_environment({
        "PATH": "p", "CODEX_HOME": "h", "HOME": "~",
        "OPENAI_API_KEY": "k", "openai_base_url": "u", "CODEX_API_KEY": "c",
        "AZURE_OPENAI_ENDPOINT": "a", "AZURE_API_KEY": "z", "CHATGPT_BASE_URL": "g"})
    assert env == {"PATH": "p", "CODEX_HOME": "h", "HOME": "~"}


@pytest.mark.parametrize("source", ["ANTHROPIC_API_KEY", "apiKeyHelper", "/login managed key"])
def test_a_turn_stops_on_any_api_key_source(source):
    assert "instead of your subscription" in cli.api_key_problem(source)
    assert source in cli.api_key_problem(source)
    assert billing.source_problem("subscription", source) == cli.api_key_problem(source)


@pytest.mark.parametrize("source", [None, "", "none"])
def test_a_subscription_turn_goes_ahead(source):
    assert cli.api_key_problem(source) is None


def test_a_turn_stops_when_the_parser_sees_a_key_in_system_init():
    parser = cli.StreamParser()
    parser.feed('{"type":"system","subtype":"init","apiKeySource":"ANTHROPIC_API_KEY",'
                     '"session_id":"s","model":"m"}')
    assert cli.api_key_problem(parser.api_key_source)


@pytest.mark.parametrize("token,off", [("claude.ai", False), ("CLAUDE_CODE_OAUTH_TOKEN", False),
                                       ("none", False), (None, False),
                                       ("ANTHROPIC_AUTH_TOKEN", True), ("something new", True)])
def test_a_token_that_isnt_the_subscription_stops_a_message(token, off):
    account = {} if token is None else {"tokenSource": token}
    assert (billing.token_problem_source(account) is not None) is off
    assert (billing.account_problem("subscription", {"account": account}) is not None) is off


def test_claude_cmd_is_never_found_or_run(tmp_path):
    for name in ("claude.cmd", "claude.bat", "claude.ps1"):
        script = tmp_path / name
        script.write_bytes(b"MZ")  # even with a program's header
        lookup = platform_paths.find_claude(which=lambda n, s=script: str(s),
                                            native_candidates=[script])
        assert lookup.path is None and "script" in lookup.problem


# -- the five bugs #910 found in the old copies -------------------------------------------


def _connection():
    """A real ReadOnlyCodexConnection's reading side, with no Codex behind it."""
    connection = object.__new__(ReadOnlyCodexConnection)
    connection._lock, connection._closed = threading.Lock(), False
    connection._pending, connection._next_id = {}, 0
    return connection


class _Wire:
    """An app-server's pipes, in this process: what's written is kept, and
    ``answer`` puts a line on its output."""

    def __init__(self):
        import queue
        self.lines = queue.Queue()
        self.stdin = SimpleNamespace(write=lambda data: None, flush=lambda: None)
        self.stdout = SimpleNamespace(readline=lambda limit=-1: self.lines.get())

    def answer(self, message):
        self.lines.put((json.dumps(message) + "\n").encode())

    def close(self):
        self.lines.put(b"")


def test_1_a_waiting_request_gets_its_answer_after_1100_timeouts():
    """The abandoned-id set was trimmed past 1024 into a watermark, and every
    answer at or below it was dropped: a request still waiting with a lower
    id lost its real answer and hung until it timed out. Through the real
    request path: one request waits while 1100 later ones time out."""
    from concurrent.futures import ThreadPoolExecutor
    from thechatplace.providers.codex_rpc import CodexRequestTimeout
    wire = _Wire()
    connection = ReadOnlyCodexConnection(start=lambda executable: wire, initialize=False,
                                         timeout=60)
    try:
        with ThreadPoolExecutor(1) as pool:
            first = pool.submit(connection._request, "thread/read", {"n": 1})
            while connection._next_id < 1:
                time.sleep(0.01)
            connection._timeout = 0.001
            for _ in range(1100):
                with pytest.raises(CodexRequestTimeout):
                    connection._request("thread/read", {})
            wire.answer({"id": 1, "result": {"real": True}})
            assert first.result(timeout=10) == {"real": True}
        for late in range(2, 1102):
            wire.answer({"id": late, "result": {"late": True}})
        connection._timeout = 10
        def answer_once_sent():
            while connection._next_id < 1102:
                time.sleep(0.01)
            wire.answer({"id": 1102, "result": {}})
        # Still usable: the next request gets its own answer.
        request = threading.Thread(target=answer_once_sent)
        request.start()
        assert connection._request("thread/read", {}) == {}
        request.join()
        assert not connection.closed
    finally:
        try:
            connection.close()
        except CodexRpcError:
            pass


def test_1_late_and_unknown_answers():
    connection = _connection()
    waiting = _Pending()
    connection._pending[1] = waiting
    # 1100 requests sent after it that timed out: nothing waits for them.
    connection._next_id = 1101
    for late in range(2, 1102):
        connection._receive({"id": late, "result": {"late": True}})
    assert not waiting.ready.is_set()
    connection._receive({"id": 1, "result": {"real": True}})
    assert waiting.ready.is_set() and waiting.result == {"real": True}
    # A late answer is still dropped, and an id never sent still ends it.
    connection._receive({"id": 1, "result": {"again": True}})
    with pytest.raises(ValueError, match="Unknown response id"):
        connection._receive({"id": 1102, "result": {}})


@pytest.mark.parametrize("content", [b"#!/bin/sh\nexec claude-real \"$@\"\n", b""])
def test_2_a_wrapper_script_or_an_empty_file_isnt_claude(content, tmp_path):
    wrapper = tmp_path / "claude"
    wrapper.write_bytes(content)
    wrapper.chmod(0o755)
    lookup = platform_paths.find_claude(which=lambda n: str(wrapper), native_candidates=[wrapper])
    assert lookup.path is None


class _StuckProcess:
    """A child that never ends: every wait times out."""
    pid, _handle, returncode = 4242, None, None

    def __init__(self, *args, **kwargs):
        self.stdin, self.stdout = _Pipe(), _Pipe()

    def wait(self, timeout=None):
        raise subprocess.TimeoutExpired("codex", timeout)

    def kill(self):
        pass

    def poll(self):
        return None


class _Pipe:
    closed = False

    def close(self):
        self.closed = True


class _UnattachableTree:
    closed = False

    @staticmethod
    def popen_kwargs():
        return {}

    def attach(self, process):
        raise OSError("Couldn't start the program (it could not be resumed).")

    def kill(self):
        raise OSError("no such process")

    def close(self):
        self.closed = True


def test_3_a_failed_start_reports_the_start_not_the_cleanups_timeout(monkeypatch, tmp_path):
    """When the child couldn't be put in its tree and the fallback kill's
    wait timed out, a raw TimeoutExpired reached the caller in place of
    the reason it didn't start."""
    trees = []
    monkeypatch.setattr(platform_paths, "_native_codex", lambda path: True)
    monkeypatch.setattr(platform_paths, "ProcessTree", lambda: trees.append(_UnattachableTree())
                        or trees[-1])
    monkeypatch.setattr(subprocess, "Popen", _StuckProcess)
    with pytest.raises(OSError, match="could not be resumed"):
        platform_paths.start_codex_server(str(tmp_path / "codex.exe"))
    assert trees and trees[0].closed


def test_3_cleanup_finishes_even_when_the_fallback_kill_times_out():
    process, tree = _StuckProcess(), _UnattachableTree()
    server = platform_paths.CodexServerProcess(process, tree)
    with pytest.raises(subprocess.TimeoutExpired):
        server.close()  # reported, after the tree and both pipes are closed
    assert tree.closed and process.stdin.closed and process.stdout.closed
    server.close()  # once only


@pytest.mark.skipif(sys.platform != "win32", reason="Windows resumes a suspended child")
def test_4_a_child_that_cant_be_resumed_isnt_called_claude(monkeypatch):
    """The error said "Couldn't start claude" for codex and copilot too."""
    killed = []

    class Suspended:
        pid, _handle = 4242, 99

        def kill(self):
            killed.append(True)

    monkeypatch.setattr(cli_agents, "_create_kill_on_close_job", lambda: None)
    monkeypatch.setattr(cli_agents, "_resume_process", lambda handle: False)
    tree = platform_paths.ProcessTree()
    with pytest.raises(OSError) as raised:
        tree.attach(Suspended())
    assert "claude" not in str(raised.value) and killed


def test_5_a_sign_in_check_that_times_out_says_how_long_it_waited():
    """The message said "20 seconds" whatever the timeout was."""
    def hang(*args, timeout=None, **kwargs):
        raise subprocess.TimeoutExpired(args[0], timeout)

    status = signin.check("claude.exe", run=hang, timeout=7)
    assert not status.known and "didn't answer in 7 seconds" in status.problem
    status = signin.check("claude.exe", run=hang)
    assert "didn't answer in 20 seconds" in status.problem


# -- Codex sign-in: only a readable ChatGPT sign-in counts --------------------------------


class _Account:
    def __init__(self, answer):
        self.answer, self.closed = answer, False

    def request(self, method, params):
        assert (method, params) == ("account/read", {"refreshToken": True})
        return self.answer

    def close(self):
        self.closed = True


@pytest.mark.parametrize("answer", [
    {"account": "API key configured"},           # a status it can't read
    {"account": {"type": "apiKey"}, "requiresOpenaiAuth": True},
    {"account": {"type": "API key configured"}, "requiresOpenaiAuth": True},
    {"account": {"type": "chatgpt"}},            # no default model provider said
    {"account": {"type": "chatgpt"}, "requiresOpenaiAuth": "true"},
    {"account": None},
    ["not", "an", "answer"],
])
def test_a_codex_status_that_isnt_a_readable_chatgpt_sign_in_doesnt_count(answer):
    """app-kit#55: Codex 0.172 says "API key configured" for an API-key
    sign-in. The Chat Place asks app-server's account/read, never ``codex
    login status``, and anything it can't read as a ChatGPT sign-in with the
    default model provider isn't one: turns stay off."""
    connections = []
    status = codex_signin.check("codex", connection_factory=lambda exe: connections.append(
        _Account(answer)) or connections[-1])
    assert not status.usable
    assert codex_signin.describe(status) != "Codex is signed in to ChatGPT."
    assert connections[0].closed


def test_codex_login_status_api_key_configured_isnt_chatgpt():
    """The pinned app-kit's ``codex login status`` reader, which this app
    doesn't call yet: Codex 0.172's API-key lines aren't a ChatGPT sign-in
    (app-kit#55 says it should also call them an API key)."""
    def run(*args, **kwargs):
        return subprocess.CompletedProcess(args[0], 0, "", (
            "API key configured - sk-proj-***ABCDE\n"
            "Authentication is checked when you send a request.\n"))

    status = cli_agents.check_codex_login("codex", run=run)
    assert not status.chatgpt
    assert "sk-" not in status.detail + status.text


def test_codex_signed_in_to_chatgpt_introduces_itself_as_the_chat_place(monkeypatch):
    seen = {}

    class Server:
        def __init__(self, executable, **kwargs):
            seen.update(kwargs, executable=executable)

        def request(self, method, params):
            return {"account": {"type": "chatgpt"}, "requiresOpenaiAuth": True}

        def close(self):
            seen["closed"] = True

    monkeypatch.setattr(codex_app_server, "CodexAppServer", Server)
    status = codex_signin.check("codex")
    assert status.usable and codex_signin.describe(status) == "Codex is signed in to ChatGPT."
    from thechatplace import __version__
    assert seen["client_name"] == "thechatplace" and seen["client_version"] == __version__
    assert seen["start"] is platform_paths.start_codex_server and seen["closed"]


# -- Codex models --------------------------------------------------------------------------


class _Catalog:
    def __init__(self, *pages):
        self.pages = list(pages)

    def request(self, method, params):
        assert method == "model/list"
        return self.pages.pop(0)


def _row(model, **extra):
    return {"id": model, "model": model, "displayName": model.upper(), "hidden": False,
            "isDefault": False, "supportedReasoningEfforts": [], **extra}


def test_models_keep_codexs_description_and_only_the_input_it_states():
    models = codex_models.read_models(_Catalog({"data": [
        _row("a", description="Fast.", inputModalities=["text"]),
        _row("b"),
        _row("c", hidden=True),
    ], "nextCursor": None}))
    assert [(m.model, m.label, m.description, m.input_modalities) for m in models] == [
        ("a", "A", "Fast.", ("text",)), ("b", "B", "", ())]


def test_a_bad_catalog_is_this_apps_codex_error():
    with pytest.raises(CodexRpcError, match="duplicate"):
        codex_models.read_models(_Catalog({"data": [_row("a"), _row("a")], "nextCursor": None}))


# -- every variable a child must never get, named here (#910 review) ---------------------
#
# These lists are this app's, written out by name rather than read from app-kit,
# so moving the app-kit pin can't quietly drop one: a variable app-kit stops
# stripping fails here. Each was stripped before #910 moved the lists.

CLAUDE_HOST_SESSION = [
    "CLAUDECODE", "CLAUDE_PID", "CLAUDE_EFFORT", "CLAUDE_AGENT_SDK_VERSION",
    "CLAUDE_PREVIEW_CLASSIFIER_FLOOR", "CLAUDE_CODE_ENTRYPOINT", "CLAUDE_CODE_SESSION_ID",
    "CLAUDE_CODE_HOST_SESSION_ID", "CLAUDE_CODE_CHILD_SESSION", "CLAUDE_CODE_SESSION_ATTENDED",
    "CLAUDE_CODE_SDK_HAS_HOST_AUTH_REFRESH", "CLAUDE_CODE_OAUTH_TOKEN",
    "CLAUDE_CODE_OAUTH_REFRESH_TOKEN", "CLAUDE_CODE_OAUTH_SCOPES", "CLAUDE_CODE_ACCOUNT_UUID",
    "CLAUDE_CODE_ORGANIZATION_UUID", "CLAUDE_CODE_USER_EMAIL", "CLAUDE_CODE_MESSAGING_SOCKET",
    "CLAUDE_CODE_MESSAGING_TOKEN", "CLAUDE_CODE_DESKTOP_APP_VERSION", "CLAUDE_CODE_EXECPATH",
    "CLAUDE_CODE_EMIT_TOOL_USE_SUMMARIES", "CLAUDE_CODE_ENABLE_ASK_USER_QUESTION_TOOL",
    "CLAUDE_CODE_ENABLE_SDK_FILE_CHECKPOINTING", "CLAUDE_CODE_REPORT_FINDINGS",
    "CLAUDE_CODE_EAGER_FLUSH", "CLAUDE_CODE_DISABLE_CRON", "CLAUDE_CODE_DISABLE_TERMINAL_TITLE",
    "CLAUDE_CODE_TERMINAL_MCP_TOOLS",
]
CLAUDE_BILLING = [
    "ANTHROPIC_API_KEY", "ANTHROPIC_AUTH_TOKEN", "ANTHROPIC_BASE_URL",
    "ANTHROPIC_CUSTOM_HEADERS", "ANTHROPIC_BEDROCK_BASE_URL", "ANTHROPIC_VERTEX_BASE_URL",
    "ANTHROPIC_VERTEX_PROJECT_ID", "ANTHROPIC_FOUNDRY_API_KEY", "ANTHROPIC_FOUNDRY_BASE_URL",
    "ANTHROPIC_FOUNDRY_RESOURCE", "CLAUDE_CODE_USE_BEDROCK", "CLAUDE_CODE_USE_VERTEX",
    "CLAUDE_CODE_USE_FOUNDRY",
]
CLAUDE_HOST_PREFIXES = ["CLAUDE_CODE_SDK_", "CLAUDE_CODE_HOST_", "CLAUDE_CODE_MESSAGING_"]
CODEX_BILLING = ["CODEX_API_KEY", "CODEX_BASE_URL", "CODEX_CHATGPT_BASE_URL", "CODEX_AUTH_TOKEN",
                 "CHATGPT_BASE_URL", "AZURE_API_KEY"]
CODEX_PREFIXES = ["OPENAI_", "AZURE_OPENAI_"]


def _cases(names):
    """Each name as written and in lower case, since Windows' environment
    ignores case."""
    return [pytest.param(spelling, id=spelling) for name in names
            for spelling in (name, name.lower())]


@pytest.mark.parametrize("name", _cases(CLAUDE_HOST_SESSION + CLAUDE_BILLING
                                        + [p + "ANYTHING" for p in CLAUDE_HOST_PREFIXES]))
def test_every_claude_variable_is_stripped_from_a_child(name):
    assert cli.child_environment({"PATH": "p", name: "x"}) == {"PATH": "p"}


@pytest.mark.parametrize("name", _cases(CODEX_BILLING + [p + "ANYTHING" for p in CODEX_PREFIXES]))
def test_every_codex_variable_is_stripped_from_a_child(name):
    assert platform_paths.codex_child_environment({"PATH": "p", name: "x"}) == {"PATH": "p"}


def test_app_kits_lists_hold_at_least_every_variable_named_here():
    assert set(CLAUDE_HOST_SESSION) <= set(cli_agents.CLAUDE_SESSION_INJECTED_VARS)
    assert set(CLAUDE_BILLING) <= set(cli_agents.CLAUDE_BILLING_VARS)
    assert set(CLAUDE_HOST_SESSION + CLAUDE_BILLING) <= set(cli_agents.CLAUDE_STRIPPED_VARS)
    assert set(CLAUDE_HOST_PREFIXES) <= set(cli_agents.CLAUDE_SESSION_INJECTED_PREFIXES)
    assert set(CODEX_BILLING) <= set(cli_agents.CODEX_BILLING_VARS)
    assert set(CODEX_PREFIXES) <= set(cli_agents.CODEX_BILLING_PREFIXES)


def test_a_childs_other_variables_are_kept():
    keep = {"PATH": "p", "HOME": "h", "CLAUDE_CONFIG_DIR": "c", "CODEX_HOME": "x"}
    assert cli.child_environment(dict(keep)) == keep
    assert platform_paths.codex_child_environment(dict(keep)) == keep


# -- why a claude that isn't the program itself is refused, per system ---------------------


def test_on_windows_a_script_claude_is_refused_for_cmd_injection():
    text = platform_paths._not_native_reason("C:\\bin\\claude.cmd", "win32")
    assert "cmd.exe" in text and "C:\\bin\\claude.cmd" in text


@pytest.mark.parametrize("system", ["darwin", "linux"])
def test_elsewhere_a_wrapper_claude_is_refused_with_how_to_fix_it(system):
    text = platform_paths._not_native_reason("/home/u/.asdf/shims/claude", system)
    assert "cmd.exe" not in text
    assert "isn't the Claude Code program itself" in text
    assert "can't be sure what it runs" in text
    assert "native installer" in text and "/home/u/.asdf/shims/claude" in text


# -- a sign-in check whose server can't be ended says so (#910 review) --------------------


class _Unending(_Account):
    cleanup_failed = True


def test_a_codex_server_that_cant_be_ended_isnt_hidden_behind_signed_in():
    status = codex_signin.check("codex", connection_factory=lambda exe: _Unending(
        {"account": {"type": "chatgpt"}, "requiresOpenaiAuth": True}))
    assert status.usable and status.cleanup_failed
    text = codex_signin.describe(status)
    assert text.startswith("Codex is signed in to ChatGPT.")
    assert "couldn't be ended" in text


def test_a_codex_server_that_ends_adds_nothing():
    status = codex_signin.check("codex", connection_factory=lambda exe: _Account(
        {"account": {"type": "chatgpt"}, "requiresOpenaiAuth": True}))
    assert not status.cleanup_failed
    assert codex_signin.describe(status) == "Codex is signed in to ChatGPT."


def _fake_server(started, kind=platform_paths.CodexServerProcess):
    """A start function running tests/fake_codex_server.py in a real process
    tree, wrapped in app-kit's CodexServerProcess (or ``kind``)."""
    from pathlib import Path

    def start(executable):
        tree = platform_paths.ProcessTree()
        argv = [sys.executable, "-u", str(Path(__file__).with_name("fake_codex_server.py"))]
        if executable:
            argv.append(executable)
        process = subprocess.Popen(argv, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                   stderr=subprocess.DEVNULL, **tree.popen_kwargs())
        tree.attach(process)
        started.append(kind(process, tree))
        return started[-1]
    return start


def test_the_real_client_reports_a_server_it_couldnt_end(monkeypatch):
    """Through app-kit's CodexAppServer, whose close never raises: its
    cleanup_failed is what check reads after the answer."""
    class Unending(platform_paths.CodexServerProcess):
        def close(self):
            super().close()
            raise OSError("the tree couldn't be closed")

    started = []
    start = _fake_server(started, Unending)
    monkeypatch.setattr(platform_paths, "start_codex_server", start)
    status = codex_signin.check("account-chatgpt")
    assert status.usable and status.cleanup_failed
    assert "couldn't be ended" in codex_signin.describe(status)
    assert started[0].process.poll() is not None


# -- a read-only connection over app-kit's CodexServerProcess (#910 review) ---------------


def test_a_connection_hands_its_reader_over_and_closes_from_another_thread():
    """The connection's reader is the one CodexServerProcess waits for, so a
    close on another thread ends the child, lets the reader see the pipe end,
    and closes stdout rather than leave it to the garbage collector."""
    started = []
    connection = ReadOnlyCodexConnection(None, start=_fake_server(started))
    child = started[0]
    try:
        assert child.reader_thread is connection._reader
        assert connection._reader.is_alive()
        closing = threading.Thread(target=connection.close)
        closing.start()
        closing.join(codex_app_server.CLOSE_SECONDS + 5)
        assert not closing.is_alive()
        assert not connection._reader.is_alive()
        assert child.stdout.closed and child.stdin.closed
        assert child.process.poll() is not None
    finally:
        child.close()
