"""Whether Claude Code is signed in (#52), from ``claude auth status``.

That command answers in JSON, at once and at no cost:
``{"loggedIn": true, "authMethod": "claude.ai", "subscriptionType": "max",
"email": …, "orgName": …}``. Sessions on disk are listed either way; only
sending needs a sign-in. Signing in is ``claude auth login``, which opens
the browser, so it runs in its own window.

Asking and reading the answer is app-kit's ``cli_agents.check_claude_sign_in``
(#910), shared with Image Description Toolkit: it gives the child the
environment turns get, so an API key or cloud provider set for other tools
doesn't count, and it reads the answer past notices and terminal control
codes. This module puts what it found into The Chat Place's words.
"""
from __future__ import annotations

import re
import subprocess
from dataclasses import dataclass
from typing import List, Optional

from theideaplace_appkit import cli_agents

from . import platform_paths

_PLANS = {"max": "Max", "pro": "Pro", "team": "Team", "enterprise": "Enterprise",
          "ultra": "Ultra"}

#: How long ``claude auth status`` is given to answer.
TIMEOUT_SECONDS = 20

#: Terminal control codes: CSI ("ESC [2G", cursor to column 2), OSC (a
#: window title, ended by BEL or ESC \) and other escapes ("ESC 7" and
#: "ESC 8" save and restore the cursor, "ESC ( B" picks a character set).
#: app-kit strips the same from sign-in answers; this copy is for command
#: output shown in a chat (transcript.clean_command_output, #249).
_TERMINAL_CODES = re.compile(r"\x1b(?:\[[0-?]*[ -/]*[@-~]|\][^\x07\x1b]*(?:\x07|\x1b\\)|[ -/]*[0-~])")


def plan_name(plan: str) -> str:
    """How a ``subscriptionType`` is named ("Max"), or "" for one not known."""
    return _PLANS.get((plan or "").strip().lower(), "")
_PROVIDERS = {"bedrock": "Amazon Bedrock", "vertex": "Google Vertex AI",
              "foundry": "Microsoft Foundry"}


@dataclass
class SignIn:
    known: bool  # False when Claude Code couldn't be asked
    signed_in: bool = False
    method: str = ""  # "claude.ai" for a Claude subscription
    provider: str = ""  # "firstParty", or "bedrock" and the like
    plan: str = ""
    email: str = ""
    problem: str = ""
    missing: bool = False  # no claude it can use at all: offer to install one
    install_help: str = ""  # with ``missing``, the install commands

    @property
    def subscription(self) -> bool:
        """A Claude subscription: a sign-in, or a long-lived token made from
        one (``claude setup-token``)."""
        return self.method in ("claude.ai", "oauth_token")


def check(executable: Optional[str] = None, run=subprocess.run,
          timeout: float = TIMEOUT_SECONDS) -> SignIn:
    if not executable:
        # Found here, not by app-kit, so the words (and tests' stand-ins)
        # are The Chat Place's.
        lookup = platform_paths.find_claude()
        if not lookup.path:
            return SignIn(False, missing=True, problem=lookup.reason,
                          install_help=lookup.install_help)
        executable = lookup.path
    status = cli_agents.check_claude_sign_in(executable, run=run, timeout=timeout)
    if not status.known:
        return SignIn(False, problem=_problem(executable, status))
    return SignIn(True, signed_in=status.logged_in, method=status.auth_method,
                  provider=status.api_provider, plan=status.subscription_type,
                  email=status.email)


def _problem(executable: str, status: "cli_agents.ClaudeSignIn") -> str:
    """Why Claude Code couldn't say, in words. A version from before
    ``auth status`` existed says "unknown command". An answer in JSON is
    spread over lines whose first is just "{", so when the JSON couldn't be
    read, quoting it would say nothing."""
    who = f"Claude Code ({executable})"
    if status.problem == cli_agents.TIMED_OUT:
        return f"{who} didn't answer in {status.detail}"
    if status.problem == cli_agents.NOT_STARTED:
        return f"{who} couldn't be started: {status.detail}"
    if status.problem == cli_agents.TOO_OLD:
        return (f"{who} is too old to say. Update it by running claude update in a "
                "terminal, then try again")
    if status.problem == cli_agents.UNREADABLE:
        return (f"{who} gave an answer The Chat Place couldn't read ({status.detail}). "
                "Run claude auth status in a terminal to see it")
    said = status.detail
    if said.startswith("exit code "):
        return f"{who} gave no answer ({said})"
    return f"{who} said \"{said}\""


def describe(status: SignIn) -> str:
    if status.missing:
        return "\n\n".join(part for part in (status.problem, status.install_help) if part)
    if not status.known:
        return f"Couldn't tell whether Claude Code is signed in: {status.problem}."
    if not status.signed_in:
        return ("Claude Code isn't signed in. Your sessions still show, but sending a message "
                "needs you to sign in.")
    who = f" as {status.email}" if status.email else ""
    if status.method == "oauth_token":
        return "Claude Code is using a long-lived token from your Claude subscription."
    if status.subscription:
        plan = _PLANS.get(status.plan.lower(), "")
        plan = f"your Claude {plan} plan" if plan else "your Claude subscription"
        return f"Claude Code is signed in to {plan}{who}."
    if status.method == "third_party":
        how = _PROVIDERS.get(status.provider.lower(), "a cloud provider")
    elif status.method == "api_key":
        how = "an Anthropic API key"
    else:
        how = "something other than your Claude account"
    return (f"Claude Code is set up to use {how}, not a Claude subscription. The Chat Place "
            "only runs turns on a subscription, so sign in with your Claude account.")


def login_command(executable: Optional[str] = None) -> Optional[List[str]]:
    executable = executable or platform_paths.claude_executable()
    return [executable, "auth", "login", "--claudeai"] if executable else None
