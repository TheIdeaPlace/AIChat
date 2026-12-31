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
from dataclasses import dataclass, replace
from datetime import date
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
    ending: Optional["Ending"] = None  # when it runs out, where Claude Code says

    @property
    def subscription(self) -> bool:
        """A Claude subscription: a sign-in, or a long-lived token made from
        one (``claude setup-token``)."""
        return self.method in ("claude.ai", "oauth_token")


#: How many days ahead of the earliest it could end to say so (#1009).
WARN_DAYS = 5
#: A sign-in that has run out, as Claude Code says it in a turn's error.
_RAN_OUT = re.compile(r"\blogin (?:has )?(?:reached its time limit|expired)\b", re.IGNORECASE)
_ENDS = re.compile(r"^\s*Sign-in\b(.*)$", re.IGNORECASE | re.MULTILINE)


def ran_out(text: str) -> bool:
    """Whether a turn's error says the Claude Code sign-in has run out."""
    return bool(_RAN_OUT.search(text or ""))


@dataclass(frozen=True)
class Ending:
    """When a sign-in runs out: between two days, or with neither, now or any
    day now. Using Claude Code doesn't put it off; signing in again does."""
    first: Optional[date] = None
    last: Optional[date] = None

    def near(self, today: date) -> bool:
        return self.first is None or (self.first - today).days <= WARN_DAYS

    def words(self, today: date) -> str:
        if self.first is None or self.first <= today:
            return "Your Claude Code sign-in could end any day now."
        def day(d):
            return f"{d.day} {d:%B}" + (f" {d.year}" if d.year != today.year else "")
        if self.last is None or self.last <= self.first:
            return f"Your Claude Code sign-in ends on {day(self.first)}."
        return f"Your Claude Code sign-in ends between {day(self.first)} and {day(self.last)}."


def read_ending(text: str) -> Optional[Ending]:
    """From ``claude auth status --text`` (Claude Code 2.1.318 and later):
    "Sign-in ends: between 2026-11-20 and 2026-11-23 (...)", or in words
    "any day now" or "may have ended". None with no such line, or one that
    can't be read."""
    line = _ENDS.search(_TERMINAL_CODES.sub("", text or ""))
    if not line:
        return None
    said = line.group(1).split("(")[0]
    if re.search(r"any day now|may have ended", said, re.IGNORECASE):
        return Ending()
    days = []
    for found in re.findall(r"\b\d{4}-\d\d-\d\d\b", said):
        try:
            days.append(date.fromisoformat(found))
        except ValueError:
            return None
    return Ending(min(days), max(days)) if days else None


def _ending(executable: str, run, timeout: float) -> Optional[Ending]:
    try:
        done = run([executable, "auth", "status", "--text"], capture_output=True,
                   encoding="utf-8", errors="replace", timeout=timeout,
                   stdin=subprocess.DEVNULL, env=cli_agents.claude_child_environment(None),
                   creationflags=platform_paths.hidden_window_flags())
        return read_ending(done.stdout)
    except (OSError, subprocess.SubprocessError, ValueError):
        return None  # only a date that isn't known


def check_with_ending(run=subprocess.run, timeout: float = TIMEOUT_SECONDS) -> SignIn:
    """``check``, and when a subscription's sign-in runs out, which only the
    command's text answer has (#1009)."""
    status = check()
    executable = platform_paths.claude_executable()
    if not (status.known and status.signed_in and status.method == "claude.ai" and executable):
        return status
    return replace(status, ending=_ending(executable, run, timeout))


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
