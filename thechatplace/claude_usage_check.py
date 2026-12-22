"""Check Claude now (Usage and Spending): one tiny subscription turn, run only
to get fresh plan-limit figures.

Claude Code has no documented way to read the plan's limits without a turn
(dev-notes/usage-and-spending.md): its ``rate_limit_event`` comes with one.
So this sends one one-word question on Haiku, the cheapest model, with no
tools, no MCP servers, no hooks or slash commands, and no session kept
(``--no-session-persistence``), from a folder The Chat Place owns. Nothing is
written to a transcript, so the check never appears in the session list.

It's an ordinary subscription TurnRunner, so every safety rule of
claude_cli applies: the environment is stripped of host-session and billing
variables, the npm ``claude.cmd`` is refused, ``--bare`` is never used, it
never resumes anything, and the run stops if Claude reports an API-key
credential source. It uses a little of the plan's limit it measures, which
the window says before it runs.
"""
from __future__ import annotations

import threading
from typing import Callable, List, Optional

from . import platform_paths
from .claude_cli import KEY_TEST_PROMPT, TurnRunner, build_key_test_command

#: The folder the check runs in, inside the app's own data folder.
CHECK_FOLDER = "usage-check"
#: The longest a check may take before it's stopped.
TIMEOUT = 120.0
#: Said in the confirmation before it runs.
WARNING = ("Check Claude now sends one short message on Haiku, the cheapest model, to get "
           "fresh figures for your plan's limits. It uses a little of your plan's limit.")
WARNING_OVERAGE = (" Your last report said turns are charged to usage credits, so this "
                   "check may be charged to them.")


def build_check_command(executable: str) -> List[str]:
    """The same request as Test Key (one question on Haiku, nothing kept, no
    tools), run on the subscription rather than an API key."""
    command = build_key_test_command(executable)
    if "--no-session-persistence" not in command or "--bare" in command \
            or "--resume" in command or "--session-id" in command:
        raise ValueError("The usage check must keep no session and resume none.")
    return command


def check_folder():
    folder = platform_paths.app_data_dir() / CHECK_FOLDER
    folder.mkdir(parents=True, exist_ok=True)
    return folder


def run_check(on_limits: Callable[[dict], None],
              find: Optional[Callable] = None,
              runner_factory: Callable = TurnRunner,
              timeout: float = TIMEOUT) -> str:
    """Run the check (blocking; call it on a worker thread). ``on_limits``
    gets each usage report the turn brings. Returns what to say: that the
    figures are up to date, or why they aren't."""
    lookup = (find or platform_paths.find_claude)()
    if not lookup.path:
        return lookup.problem or "Claude Code wasn't found."
    reports = []
    outcome = {}
    done = threading.Event()

    def on_event(event):
        # On the turn's worker thread.
        if event.kind == "limits" and isinstance(event.data, dict):
            reports.append(event.data)
            try:
                on_limits(event.data)
            except Exception:  # noqa: BLE001 - keeping it is a nicety; the turn goes on
                pass
        elif event.kind in ("finished", "failed"):
            outcome.setdefault("event", event)
            done.set()
    try:
        runner = runner_factory(build_check_command(lookup.path), str(check_folder()),
                                KEY_TEST_PROMPT, on_event, billing="subscription",
                                purpose="test")
    except (OSError, ValueError) as exc:
        return f"Couldn't check Claude: {exc}"
    runner.start()
    if not done.wait(timeout):
        try:
            runner.cancel()
        except Exception:  # noqa: BLE001 - it's being given up on either way
            pass
        return "Claude didn't answer in time, so the figures weren't updated."
    event = outcome["event"]
    if event.kind == "failed" or getattr(event, "is_error", False):
        return f"Couldn't check Claude: {event.text or 'the check failed.'}"
    if not reports:
        return "Claude didn't report its usage figures this time, so they weren't updated."
    return "Claude's figures are up to date."
