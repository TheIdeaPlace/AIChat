"""Whether Codex app-server reports the ChatGPT account turns require (#301).

Asking is app-kit's ``codex_app_server.check_account`` (#910), shared with
Image Description Toolkit: ``account/read`` over a read-only app-server
connection, judged by ``is_chatgpt_account``. Anything it can't read as a
ChatGPT sign-in with the default model provider isn't one, so it never lets
a turn run. This module puts the answer into The Chat Place's words.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import List, Optional

from theideaplace_appkit import codex_app_server

from . import __version__, platform_paths


@dataclass
class SignIn:
    known: bool
    signed_in: bool = False
    method: str = ""
    problem: str = ""
    missing: bool = False
    settings_problem: bool = False
    #: Codex answered, but the app-server started to ask couldn't be ended
    #: (app-kit's ``cleanup_failed``): it may still be running.
    cleanup_failed: bool = False

    @property
    def usable(self) -> bool:
        return self.signed_in and self.method == "ChatGPT" and not self.settings_problem


def _connect(executable):
    """A read-only app-server connection that introduces itself as The Chat
    Place, started the way every Codex app-server here is."""
    return codex_app_server.CodexAppServer(
        executable, client_name="thechatplace", client_title="The Chat Place",
        client_version=__version__, start=platform_paths.start_codex_server)


def check(executable: Optional[str] = None, connection_factory=None) -> SignIn:
    executable = executable or platform_paths.find_codex()
    if not executable:
        return SignIn(False, missing=True,
                      problem="Codex isn't installed. Install the Codex app or CLI, then restart.")
    connections = []

    def connect(executable):
        connection = (connection_factory or _connect)(executable)
        connections.append(connection)
        return connection
    status = _status(executable, codex_app_server.check_account(executable,
                                                                connection_factory=connect))
    # check_account keeps what it read even when closing then fails, so a
    # server that couldn't be ended is said here, never hidden behind it.
    status.cleanup_failed = any(getattr(c, "cleanup_failed", False) for c in connections)
    return status


def _status(executable: str, account) -> SignIn:
    if not account.known:
        if account.problem == codex_app_server.FAILED:
            # app-kit's and this app's errors are their own words, never Codex's.
            return SignIn(False, problem=f"Codex ({executable}) couldn't report its account: "
                                         f"{account.detail or 'it failed'}")
        return SignIn(False, problem=f"Codex ({executable}) returned an unreadable account status")
    if account.usable:
        return SignIn(True, signed_in=True, method="ChatGPT")
    if not account.signed_in:
        return SignIn(True)
    if account.account_type == "chatgpt":
        return SignIn(True, signed_in=True, method="ChatGPT", settings_problem=True)
    method = "an API key" if account.account_type == "apiKey" else "another credential"
    return SignIn(True, signed_in=True, method=method)


def describe(status: SignIn) -> str:
    text = _describe(status)
    if status.cleanup_failed:
        text += (" The Codex process The Chat Place started to check couldn't be ended, so it "
                 "may still be running. If Codex keeps running, quit and restart The Chat Place.")
    return text


def _describe(status: SignIn) -> str:
    if status.missing:
        return status.problem
    if not status.known:
        return f"Couldn't tell whether Codex is signed in: {status.problem}."
    if status.usable:
        return "Codex is signed in to ChatGPT."
    if status.settings_problem:
        return ("Codex is signed in to ChatGPT, but its settings use a different model provider, "
                "so The Chat Place can't send messages with it.")
    if status.signed_in:
        return (f"Codex is signed in using {status.method}, not ChatGPT. The Chat Place only "
                "runs Codex turns with your ChatGPT sign-in.")
    return ("Codex isn't signed in. Existing chats can still appear, but sending a message "
            "needs you to sign in to ChatGPT.")


def login_command(executable: Optional[str] = None) -> Optional[List[str]]:
    executable = executable or platform_paths.find_codex()
    return [executable, "login"] if executable else None
