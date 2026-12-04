"""Reading another computer's chats (#171): the client side.

A prototype. Starts ``thechatplace --host-stdio`` (``remote_host.py``) as a
child process, on this computer or on another one through OpenSSH, and asks
it things one request at a time, each with a timeout. The command is always
an argument list, never a string a shell reads.

No wx imports. The window that uses it is milestone 2.
"""
from __future__ import annotations

import json
import queue
import re
import subprocess
import sys
import threading
from collections import deque
from typing import Any, Dict, List, Optional, Sequence

from . import platform_paths

#: How long one request may take before the host is given up on.
DEFAULT_TIMEOUT = 30.0
#: The longest response line read, in bytes. The host keeps a read under
#: about a million characters, sent as ASCII with escapes: up to 12 bytes a
#: character for one outside the Basic Multilingual Plane.
MAX_RESPONSE_BYTES = 16 * 1024 * 1024
#: What's kept of the host's stderr, for saying why it failed.
STDERR_KEEP = 4096

#: A host name or address OpenSSH is given, optionally with ``user@``: no
#: spaces, nothing an option could start with, nothing a shell would read.
_HOST = re.compile(r"^(?:[A-Za-z0-9._-]{1,64}@)?(?:[A-Za-z0-9](?:[A-Za-z0-9.-]{0,252})|\[[0-9A-Fa-f:.]{2,45}\])$")
#: Each word of the command run on the other computer. OpenSSH joins them
#: with spaces for the remote shell, so none may contain one or anything
#: else a shell reads.
#: No backslash either: a POSIX shell would read it as an escape.
_REMOTE_WORD = re.compile(r"^[A-Za-z0-9_./:=+-]{1,260}$")

#: What runs on the other computer when its key doesn't fix the command.
DEFAULT_REMOTE_COMMAND = ("thechatplace",)


class RemoteError(Exception):
    """The host answered with an error, or couldn't be reached. ``code`` is
    the host's error code, or one of the client's own: ``timeout``,
    ``host_exited``, ``bad_response``, ``ssh_missing``, ``invalid_host``."""

    def __init__(self, code: str, message: str):
        super().__init__(f"{code}: {message}")
        self.code = code
        self.message = message


def local_command() -> List[str]:
    """The host on this computer: for tests and trying the protocol."""
    if getattr(sys, "frozen", False):
        return [sys.executable, "--host-stdio"]
    return [sys.executable, "-m", "thechatplace", "--host-stdio"]


def valid_host(host: str) -> bool:
    return isinstance(host, str) and not host.startswith("-") and bool(_HOST.match(host))


def ssh_command(host: str, remote_command: Sequence[str] = DEFAULT_REMOTE_COMMAND,
                ssh: Optional[str] = None, connect_timeout: int = 15) -> List[str]:
    """``ssh -o BatchMode=yes -T <host> <command> --host-stdio`` as an
    argument list. BatchMode means it never asks for a password or to trust
    a new host key: a key that's already set up works, anything else fails.
    In milestone 2 the other computer's ``authorized_keys`` fixes the
    command (``command=`` and ``restrict``), so what's sent here is only
    what it would run otherwise."""
    if not valid_host(host):
        raise RemoteError("invalid_host", "That isn't a computer name or address.")
    words = list(remote_command)
    if not words or not all(isinstance(w, str) and _REMOTE_WORD.match(w) for w in words):
        raise RemoteError("invalid_host", "The command to run there has characters that can't be sent.")
    program = ssh or platform_paths.ssh_program()
    if not program:
        raise RemoteError("ssh_missing", "OpenSSH's client (ssh) isn't installed on this computer.")
    return [program, "-o", "BatchMode=yes", "-o", f"ConnectTimeout={int(connect_timeout)}",
            "-T", "--", host, *words, "--host-stdio"]


class HostClient:
    """One host, started by ``command``. Use as a context manager, or call
    ``close``. Requests are answered in order; one that times out stops the
    host, since whatever it answers later would be out of step."""

    def __init__(self, command: Sequence[str], timeout: float = DEFAULT_TIMEOUT,
                 env: Optional[Dict[str, str]] = None):
        self.command = list(command)
        self.timeout = timeout
        self._env = env
        self._process: Optional[subprocess.Popen] = None
        self._lines: "queue.Queue[Optional[bytes]]" = queue.Queue()
        self._stderr: deque = deque(maxlen=STDERR_KEEP)
        self._next_id = 1
        self._lock = threading.Lock()
        self._threads: List[threading.Thread] = []

    # -- lifetime --------------------------------------------------------------

    def start(self) -> "HostClient":
        self._process = subprocess.Popen(
            self.command, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
            env=self._env, creationflags=platform_paths.hidden_window_flags())
        self._threads = [threading.Thread(target=self._read_stdout, name="remote-host-out", daemon=True),
                         threading.Thread(target=self._read_stderr, name="remote-host-err", daemon=True)]
        for thread in self._threads:
            thread.start()
        return self

    def __enter__(self) -> "HostClient":
        return self.start() if self._process is None else self

    def __exit__(self, *exc) -> None:
        self.close()

    def close(self, wait: float = 5.0) -> Optional[int]:
        """Closes the host's stdin, which ends it; stops it if it doesn't.
        Returns its exit code."""
        process = self._process
        if process is None:
            return None
        try:
            if process.stdin and not process.stdin.closed:
                process.stdin.close()
        except OSError:
            pass
        try:
            code = process.wait(timeout=wait)
        except subprocess.TimeoutExpired:
            process.kill()
            code = process.wait()
        # The readers reach the end of the pipes once the host has ended
        # (unless something it started still holds them); then they're closed.
        for thread in self._threads:
            thread.join(timeout=2.0)
        for stream in (process.stdout, process.stderr):
            if stream is not None and not any(t.is_alive() for t in self._threads):
                try:
                    stream.close()
                except OSError:
                    pass
        return code

    @property
    def stderr_text(self) -> str:
        return bytes(self._stderr).decode("utf-8", "replace")

    def _read_stdout(self) -> None:
        stream = self._process.stdout
        try:
            while True:
                line = stream.readline(MAX_RESPONSE_BYTES + 1)
                if not line:
                    break
                if len(line) > MAX_RESPONSE_BYTES and not line.endswith(b"\n"):
                    # Out of step from here on: treated as the host failing.
                    self._lines.put(b"")
                    break
                self._lines.put(line)
        except (OSError, ValueError):
            pass
        self._lines.put(None)

    def _read_stderr(self) -> None:
        stream = self._process.stderr
        try:
            for chunk in iter(lambda: stream.read1(1024), b""):
                self._stderr.extend(chunk)
        except (OSError, ValueError):
            pass

    # -- requests --------------------------------------------------------------

    def request(self, op: str, params: Optional[dict] = None,
                timeout: Optional[float] = None) -> dict:
        """The result of ``op``, or RemoteError."""
        with self._lock:
            if self._process is None:
                self.start()
            request_id = self._next_id
            self._next_id += 1
            message: Dict[str, Any] = {"id": request_id, "op": op}
            if params:
                message["params"] = params
            try:
                self._process.stdin.write(json.dumps(message).encode("utf-8") + b"\n")
                self._process.stdin.flush()
            except (OSError, ValueError):
                # The host already ended; what it said (hosting off) may be waiting.
                pass
            return self._response(request_id, self.timeout if timeout is None else timeout)

    def _response(self, request_id: int, timeout: float) -> dict:
        try:
            line = self._lines.get(timeout=timeout)
        except queue.Empty:
            self._process.kill()
            raise RemoteError("timeout", f"No answer in {timeout:g} seconds.") from None
        if line is None:
            self._lines.put(None)  # every later request sees it too
            detail = self.stderr_text.strip().splitlines()[-1:] or [""]
            raise RemoteError("host_exited", ("The host ended. " + detail[0]).strip())
        try:
            response = json.loads(line.decode("utf-8"))
        except (UnicodeDecodeError, ValueError):
            self._process.kill()
            raise RemoteError("bad_response", "The host's answer wasn't valid JSON.") from None
        if not isinstance(response, dict) or type(response.get("ok")) is not bool:
            self._process.kill()
            raise RemoteError("bad_response", "The host's answer wasn't in the expected form.")
        if not response["ok"]:
            # An error with no id answers nothing in particular: the host
            # refusing to start (hosting off), or a line it couldn't read.
            # One with another request's id is out of step.
            if response.get("id") not in (None, request_id):
                self._process.kill()
                raise RemoteError("bad_response", "The host answered a different request.")
            error = response.get("error") if isinstance(response.get("error"), dict) else {}
            raise RemoteError(str(error.get("code", "error")), str(error.get("message", "")))
        if response.get("id") != request_id or not isinstance(response.get("result"), dict):
            self._process.kill()
            raise RemoteError("bad_response", "The host answered a different request.")
        return response["result"]

    def hello(self) -> dict:
        return self.request("hello")

    def list_sessions(self) -> List[dict]:
        return self.request("list_sessions")["sessions"]

    def read_session(self, session_id: str, limit: Optional[int] = None) -> dict:
        params: Dict[str, Any] = {"session": session_id}
        if limit is not None:
            params["limit"] = limit
        return self.request("read_session", params)


def _demo(argv: List[str]) -> int:
    """``python -m thechatplace.remote_client [host]``: hello, the list and
    the newest chat's last few messages, as JSON, for trying it by hand."""
    command = ssh_command(argv[0]) if argv else local_command()
    with HostClient(command) as client:
        out: Dict[str, Any] = {"hello": client.hello()}
        sessions = client.list_sessions()
        out["sessions"] = sessions
        first = next((s for s in sessions if s["readable"]), None)
        if first is not None:
            out["read"] = client.read_session(first["id"], limit=5)
    print(json.dumps(out, indent=2, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    try:
        sys.exit(_demo(sys.argv[1:]))
    except RemoteError as exc:
        print(exc, file=sys.stderr)
        sys.exit(1)
