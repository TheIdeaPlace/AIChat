"""Reading this computer's chats from another one (#171): the host side.

A prototype. ``thechatplace --host-stdio`` opens no window: it answers JSON
lines on stdin with JSON lines on stdout, one response for each request, and
ends when stdin closes. Another computer reaches it over SSH
(``remote_client.py``), so whatever can sign in to SSH as you can ask it
these things, and nothing more:

* ``hello``: the protocol and app version and the computer's name.
* ``list_sessions``: every chat the session list would show, each with an id
  the host made up for this listing.
* ``read_session``: one listed chat's messages, by that id, capped in count
  and size.

Read-only by design: no operation starts, changes or sends anything. The
client never sends a path or a provider's own id, only an id from the host's
latest listing, so it can't name a file. Hosting is off until
``remote_hosting_enabled`` is set in the app's settings; when it's off the
host answers once to say so and exits.

The protocol is in dev-notes/remote-host.md. No wx imports.
"""
from __future__ import annotations

import json
import secrets
import sys
from datetime import datetime, timezone
from typing import Any, BinaryIO, Callable, Dict, List, Optional, Tuple

from . import __version__

#: Bumped whenever a request or response changes shape.
PROTOCOL_VERSION = 1
#: The longest request line read, in bytes, newline not counted. Every valid
#: request is far shorter; a longer one is refused without being parsed.
MAX_REQUEST_BYTES = 4096
#: The most messages one ``read_session`` returns, and how many it returns
#: when the request doesn't say.
MAX_MESSAGES = 500
DEFAULT_MESSAGES = 100
#: A message's text longer than this is cut, and marked as cut.
MAX_TEXT_CHARS = 16_000
#: Roughly the most text one ``read_session`` response carries, in
#: characters: older messages beyond it are left out, as a count.
MAX_RESPONSE_CHARS = 1_000_000
#: A request's ``id``: a whole number in JSON's safe range or a short string.
MAX_ID_CHARS = 64
MAX_SAFE_INT = 2 ** 53 - 1

OPERATIONS = ("hello", "list_sessions", "read_session")
#: Each operation's parameters: name -> (types allowed, required).
_PARAMS: Dict[str, Dict[str, Tuple[tuple, bool]]] = {
    "hello": {},
    "list_sessions": {},
    "read_session": {"session": ((str,), True), "limit": ((int,), False)},
}
_REQUEST_FIELDS = {"id", "op", "params"}

#: Error codes. A client can rely on these; the messages are for people.
PARSE_ERROR = "parse_error"
TOO_LONG = "too_long"
INVALID_REQUEST = "invalid_request"
UNKNOWN_OPERATION = "unknown_operation"
INVALID_PARAMS = "invalid_params"
UNKNOWN_SESSION = "unknown_session"
NOT_SUPPORTED = "not_supported"
HOSTING_OFF = "hosting_off"
INTERNAL = "internal_error"

#: The setting, in the app's settings file, that lets this computer host.
SETTING = "remote_hosting_enabled"
#: How Settings names it, which the hosting-off answer repeats so the other
#: computer can say what to turn on.
SETTING_LABEL = "Let other computers read this computer's chats"


class RequestError(Exception):
    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code
        self.message = message


def error_response(request_id, code: str, message: str) -> dict:
    return {"id": request_id, "ok": False, "error": {"code": code, "message": message}}


def ok_response(request_id, result: dict) -> dict:
    return {"id": request_id, "ok": True, "result": result}


def _valid_id(value) -> bool:
    if type(value) is int:
        return 0 <= value <= MAX_SAFE_INT
    return type(value) is str and 0 < len(value) <= MAX_ID_CHARS


def validate(message) -> Tuple[Any, str, dict]:
    """(id, operation, params) from a parsed request, or RequestError.
    ``bool`` is never taken for ``int``, though Python's types allow it."""
    if not isinstance(message, dict):
        raise RequestError(INVALID_REQUEST, "A request must be a JSON object.")
    request_id = message.get("id")
    if not _valid_id(request_id):
        raise RequestError(INVALID_REQUEST,
                           f"A request needs an id: a whole number or a string of 1 to {MAX_ID_CHARS} characters.")
    extra = set(message) - _REQUEST_FIELDS
    if extra:
        raise RequestError(INVALID_REQUEST, f"Unknown request field: {sorted(extra)[0]}.")
    op = message.get("op")
    if type(op) is not str:
        raise RequestError(INVALID_REQUEST, "A request needs an op, a string.")
    if op not in _PARAMS:
        raise RequestError(UNKNOWN_OPERATION, f"Unknown operation. This host answers: {', '.join(OPERATIONS)}.")
    params = message.get("params", {})
    if not isinstance(params, dict):
        raise RequestError(INVALID_PARAMS, "params must be a JSON object.")
    schema = _PARAMS[op]
    for name in params:
        if name not in schema:
            raise RequestError(INVALID_PARAMS, f"{op} takes no parameter {name!r}.")
    for name, (types, required) in schema.items():
        if name not in params:
            if required:
                raise RequestError(INVALID_PARAMS, f"{op} needs {name!r}.")
            continue
        if type(params[name]) not in types:
            raise RequestError(INVALID_PARAMS, f"{name!r} has the wrong type.")
    return request_id, op, params


def _iso(ms: int) -> str:
    if not ms or ms <= 0:
        return ""
    try:
        return datetime.fromtimestamp(ms / 1000, tz=timezone.utc).isoformat().replace("+00:00", "Z")
    except (OverflowError, OSError, ValueError):
        return ""


def collect_sessions() -> list:
    """Every chat the window's list would have, as ``SessionInfo``: Claude's
    from the same gathering the window uses (``hub.collect``), and The Chat
    Place's own Codex and Copilot chats from its store, without starting
    their app-servers. Those are listed, but can't be read yet."""
    from . import hub
    from .own_store import OwnSessionStore
    from .sessions import STATUS_UNAVAILABLE

    own = OwnSessionStore(read_only=True).all(provider=None)
    snapshot = hub.collect([o for o in own if o.provider == "claude"], set())
    sessions = list(snapshot.sessions)
    for record in own:
        if record.provider != "claude":
            info = record.to_info()
            # Whether it's working is known only to the app running it.
            info.state, info.detail = STATUS_UNAVAILABLE, ""
            sessions.append(info)
    sessions.sort(key=lambda s: s.last_activity_ms, reverse=True)
    return sessions


def read_messages(info) -> Optional[list]:
    """A Claude session's messages, through the window's own reader
    (``SessionController``), or None when it has no transcript."""
    from .providers.claude import ClaudeConversations
    from .session_controller import SessionController

    transcript = SessionController([ClaudeConversations()]).read(info)
    return None if transcript is None else list(transcript.messages)


def readable(info) -> bool:
    """Only Claude's chats can be read in this prototype: Codex history
    comes through its app-server, which the host doesn't start."""
    return getattr(info, "provider", "") == "claude"


class Host:
    """Answers one request at a time. ``collect`` and ``read`` are the data
    sources, replaced in tests."""

    def __init__(self, collect: Callable[[], list] = collect_sessions,
                 read: Callable[[Any], Optional[list]] = read_messages,
                 computer: Optional[str] = None):
        self._collect = collect
        self._read = read
        self._computer = computer
        #: id -> SessionInfo, from the latest listing only.
        self._listed: Dict[str, Any] = {}

    def handle_line(self, line: bytes) -> dict:
        """The response to one request line (its newline already removed)."""
        if len(line) > MAX_REQUEST_BYTES:
            return error_response(None, TOO_LONG, f"Requests are limited to {MAX_REQUEST_BYTES} bytes.")
        try:
            message = json.loads(line.decode("utf-8"))
        except (UnicodeDecodeError, ValueError, RecursionError):
            # RecursionError: "[[[[..." nested deeper than Python parses.
            return error_response(None, PARSE_ERROR, "Not valid JSON.")
        request_id = message.get("id") if isinstance(message, dict) else None
        if not _valid_id(request_id):
            request_id = None
        try:
            request_id, op, params = validate(message)
            return ok_response(request_id, getattr(self, "_op_" + op)(params))
        except RequestError as exc:
            return error_response(request_id, exc.code, exc.message)
        except Exception as exc:  # noqa: BLE001 - one bad request mustn't end the host
            return error_response(request_id, INTERNAL, f"Internal error ({type(exc).__name__}).")

    def _op_hello(self, params: dict) -> dict:
        if self._computer is None:
            from . import platform_paths
            self._computer = platform_paths.computer_name()
        return {"protocol": PROTOCOL_VERSION, "app": "The Chat Place", "version": __version__,
                "computer": self._computer, "operations": list(OPERATIONS),
                "limits": {"request_bytes": MAX_REQUEST_BYTES, "messages": MAX_MESSAGES,
                           "text_chars": MAX_TEXT_CHARS}}

    def _op_list_sessions(self, params: dict) -> dict:
        listed: Dict[str, Any] = {}
        rows = []
        for info in self._collect():
            session_id = secrets.token_hex(8)
            listed[session_id] = info
            rows.append({
                "id": session_id,
                "title": info.title,
                "provider": info.provider,
                "kind": info.kind_label,
                "state": info.state,
                "detail": info.detail,
                "last_activity_ms": int(info.last_activity_ms or 0),
                "last_activity": _iso(info.last_activity_ms),
                "archived": bool(info.archived),
                "readable": readable(info),
            })
        # Ids from an earlier listing stop working: only what was just
        # listed can be read.
        self._listed = listed
        return {"sessions": rows}

    def _op_read_session(self, params: dict) -> dict:
        limit = params.get("limit", DEFAULT_MESSAGES)
        if not 1 <= limit <= MAX_MESSAGES:
            raise RequestError(INVALID_PARAMS, f"'limit' must be from 1 to {MAX_MESSAGES}.")
        info = self._listed.get(params["session"])
        if info is None:
            raise RequestError(UNKNOWN_SESSION, "No such session in the latest listing. List sessions again.")
        if not readable(info):
            raise RequestError(NOT_SUPPORTED, "Reading this provider's chats from another computer isn't supported yet.")
        messages = self._read(info)
        if messages is None:
            raise RequestError(NOT_SUPPORTED, "This session has no history on this computer.")
        # The newest ``limit`` messages, oldest first, within the size budget.
        chosen: List[dict] = []
        budget = MAX_RESPONSE_CHARS
        for message in reversed(messages[-limit:]):
            text = message.text or ""
            cut = len(text) > MAX_TEXT_CHARS
            if cut:
                text = text[:MAX_TEXT_CHARS]
            if len(text) > budget and chosen:
                break
            budget -= len(text)
            row = {"kind": message.kind, "text": text, "timestamp": message.timestamp,
                   "assistant": message.assistant_name}
            if message.speaker:
                row["speaker"] = message.speaker
            if cut:
                row["cut"] = True
            chosen.append(row)
        chosen.reverse()
        return {"session": params["session"], "title": info.title, "total": len(messages),
                "omitted": len(messages) - len(chosen), "messages": chosen}


def _read_request(reader: BinaryIO) -> Optional[bytes]:
    """The next request line without its line ending, b"" for one that's too
    long (the rest of it is read and thrown away), or None at the end."""
    line = reader.readline(MAX_REQUEST_BYTES + 2)
    if not line:
        return None
    if line.endswith(b"\n"):
        return line.rstrip(b"\r\n")
    if len(line) <= MAX_REQUEST_BYTES:
        return line  # the last line, with no newline after it
    while True:
        more = reader.readline(65536)
        if not more or more.endswith(b"\n"):
            break
    return b"x" * (MAX_REQUEST_BYTES + 1)


def serve(host: Host, reader: BinaryIO, writer: BinaryIO) -> None:
    """Answer requests from ``reader`` until it closes."""
    while True:
        line = _read_request(reader)
        if line is None:
            return
        if not line.strip():
            continue
        write(writer, host.handle_line(line))


def encode(response: dict) -> bytes:
    """One response line. ASCII with escapes: a transcript can hold a lone
    surrogate (half an emoji, cut by a JavaScript slice), which strict UTF-8
    can't encode, but a ``\\ud83d`` escape is still JSON."""
    try:
        return json.dumps(response, ensure_ascii=True).encode("ascii") + b"\n"
    except (TypeError, ValueError, RecursionError):
        failed = error_response(response.get("id"), INTERNAL, "Internal error (the answer couldn't be encoded).")
        return json.dumps(failed).encode("ascii") + b"\n"


def write(writer: BinaryIO, response: dict) -> None:
    writer.write(encode(response))
    writer.flush()


def hosting_enabled(settings_path=None) -> bool:
    from .speech import SpeechSettings
    return SpeechSettings.load(settings_path).remote_hosting_enabled


def self_test(timeout: float = 60.0, env: Optional[Dict[str, str]] = None) -> dict:
    """For the built app's ``--smoke-test``: the host answers ``hello``
    in-process, and started as another computer starts it (this app with
    ``--host-stdio``, as a child) it answers on its stdin and stdout, which a
    Windows app built without a console must open itself. Hosting is
    normally off where the smoke test runs, so "hosting_off" is a good
    answer from the child too: it proves the pipes work. Raises
    RuntimeError with what went wrong."""
    hello = Host(collect=lambda: [], read=lambda info: None, computer="smoke-test").handle_line(
        json.dumps({"id": 1, "op": "hello"}).encode("utf-8"))
    if not hello.get("ok") or hello["result"].get("protocol") != PROTOCOL_VERSION:
        raise RuntimeError(f"the host didn't answer hello in-process: {hello}")
    from .remote_client import HostClient, RemoteError, local_command
    client = HostClient(local_command(), timeout=timeout, env=env)
    try:
        try:
            answer = "hello" if client.hello().get("protocol") == PROTOCOL_VERSION else "other"
        except RemoteError as exc:
            if exc.code != HOSTING_OFF:
                raise RuntimeError(f"the host as a child process: {exc}") from None
            answer = HOSTING_OFF
    finally:
        client.close()
    if answer == "other":
        raise RuntimeError("the host as a child process answered hello with another protocol")
    return {"protocol": PROTOCOL_VERSION, "in_process": "hello", "child": answer}


def main(argv: List[str]) -> int:
    # The session tools server's: a built Windows app has no console, so
    # the pipes are opened from file descriptors 0 and 1.
    from .session_tools_mcp import _std_streams
    reader, writer = _std_streams()
    # Anything printed by mistake would break the protocol on stdout.
    sys.stdout = sys.stderr
    if argv:
        write(writer, error_response(None, INVALID_REQUEST, "--host-stdio takes no other arguments."))
        return 2
    if not hosting_enabled():
        write(writer, error_response(
            None, HOSTING_OFF,
            f"Hosting is off on this computer. Check \"{SETTING_LABEL}\" in The Chat Place's "
            "Settings to allow it."))
        return 3
    serve(Host(), reader, writer)
    return 0
