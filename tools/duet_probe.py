"""Try the round trip to Claude Duet with a real Claude Code (#878).

    python tools/duet_probe.py --to SESSION_ID --check    # sends nothing
    python tools/duet_probe.py --to SESSION_ID            # sends ONE message
    python tools/duet_probe.py --to SESSION_ID --again 780   # and one 13 minutes later

Standard library only: any Python 3.10 or later runs it, with nothing to
install. It starts one `claude -p` chat on Haiku, on the subscription as the
app does, with Remote Control on, has it carry one message to the Duet chat
(thechatplace/duet.py), and waits for the answer. --check goes as far as
Claude Code's own account answer and stops, so nothing is sent and no turn
runs.

It prints what happened, in order, and a last line that starts RESULT:. Exit
code 0 is an answer with the right word in it."""
from __future__ import annotations

import argparse
import json
import os
import queue
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import uuid
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from thechatplace import duet  # noqa: E402

#: Its own name each run: Duet can't answer a session whose name another has.
TITLE = f"Duet live check {uuid.uuid4().hex[:4]} (The Chat Place)"
#: Kept from Claude Code's own variables; every other one is dropped, so the
#: chat isn't taken for part of the session this runs in, and nothing moves
#: it off the subscription.
KEEP = {"CLAUDE_CONFIG_DIR", "CLAUDE_CODE_GIT_BASH_PATH"}


def environment() -> dict:
    env = {name: value for name, value in os.environ.items()
           if name.upper() in KEEP
           or not name.upper().startswith(("ANTHROPIC_", "CLAUDE_", "CLAUDECODE"))}
    env["CLAUDE_CODE_EMIT_SESSION_STATE_EVENTS"] = "1"
    return env


def find_claude() -> str:
    """The native program, never a script: a .cmd would go through cmd.exe."""
    names = ["claude.exe"] if os.name == "nt" else ["claude"]
    places = [shutil.which(name) for name in names]
    places += [str(Path.home() / ".local" / "bin" / name) for name in names]
    if os.name == "nt" and os.environ.get("APPDATA"):
        places.append(str(Path(os.environ["APPDATA"], "npm", "node_modules", "@anthropic-ai",
                               "claude-code", "bin", "claude.exe")))
    return next((place for place in places if place and os.path.isfile(place)), "")


def command(executable: list) -> list:
    return [*executable, "-p", "--input-format", "stream-json", "--output-format", "stream-json",
            "--verbose", "--replay-user-messages", "--permission-mode", "default",
            "--permission-prompts", "host", "--permission-prompt-tool", "stdio",
            "--model", "haiku", "--no-chrome", *duet.command_args(),
            "--session-id", str(uuid.uuid4()), "--name", TITLE]


def account_problem(body: dict) -> str:
    """Why this isn't the subscription, from initialize's answer, or ""."""
    account = body.get("account")
    if not isinstance(account, dict):
        return "Claude Code didn't say which account it's on"
    if account.get("apiKeySource") not in (None, "", "none"):
        return "it would use an API key"
    if account.get("tokenSource") not in (None, "", "none", "claude.ai"):
        return "it would use another sign-in token"
    if account.get("apiProvider") not in (None, "firstParty"):
        return "it would use another provider"
    return "" if account.get("subscriptionType") else "no Claude subscription is signed in"


def run(executable: list, target: str, wait: float, check: bool = False, say=print,
        again: float = 0) -> int:
    """``again``: this many seconds after the first message, send a second
    one. Duet may need a card to answer once its person hasn't written to it
    for a while, so an answer to the first alone proves too little."""
    started = time.monotonic()

    def note(text):
        say(f"{time.monotonic() - started:6.1f}s  {text}", flush=True)

    word = ""
    relay = duet.Relay(target)
    outcomes: list = []
    messages = 2 if again else 1

    def next_prompt() -> str:
        nonlocal word
        word = f"heron-{uuid.uuid4().hex[:6]}"
        return relay.queue(
            f"This is test message {len(outcomes) + 1} of {messages} from The Chat Place that Kelly "
            "asked for. Please answer this session once, with one short message that has the "
            f"word {word} in it. If you can't send it without asking Kelly, don't put up a card: "
            "say why in your own chat. Nothing else is needed.")
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as folder:
        process = subprocess.Popen(
            command(executable), cwd=folder, env=environment(), stdin=subprocess.PIPE,
            stdout=subprocess.PIPE, stderr=subprocess.PIPE,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        lines: queue.Queue = queue.Queue()

        def read(stream, name):
            for raw in iter(stream.readline, b""):
                lines.put((name, raw.decode("utf-8", "replace").rstrip()))
            lines.put((name, None))
        for stream, name in ((process.stdout, "out"), (process.stderr, "err")):
            threading.Thread(target=read, args=(stream, name), daemon=True).start()

        def write(**message):
            process.stdin.write((json.dumps(message) + "\n").encode("utf-8"))
            process.stdin.flush()

        def result(text, code):
            note(f"RESULT: {text}")
            return code
        deadline = time.monotonic() + 120
        turn_done = paused = False
        first_sent = 0.0

        def send():
            nonlocal deadline, turn_done, paused
            turn_done, paused, deadline = False, False, time.monotonic() + 120
            write(type="user", message={"role": "user", "content": next_prompt()},
                  parent_tool_use_id=None)

        def over(text, code):
            """This message's outcome: the result, or None with a second to
            come. Until it goes, what the first set off is only noted."""
            nonlocal deadline, paused
            outcomes.append((text, code))
            if len(outcomes) == messages:
                return result("; ".join(f"message {n}: {said}" if messages > 1 else said
                                        for n, (said, _) in enumerate(outcomes, 1)),
                              max(c for _, c in outcomes))
            note(f"message 1: {text}")
            paused, deadline = True, max(time.monotonic(), first_sent + again)
            note(f"the second message goes in {deadline - time.monotonic():.0f} seconds")
            return None
        try:
            write(type="control_request", request_id="init",
                  request={"subtype": "initialize", "hooks": None})
            while True:
                try:
                    name, line = lines.get(timeout=max(0.0, deadline - time.monotonic()))
                except queue.Empty:
                    if paused:
                        send()
                        continue
                    if not turn_done:
                        return result("Claude Code stopped answering", 1)
                    code = over("no answer from Duet in time", 1)
                    if code is None:
                        continue
                    return code
                if line is None:
                    if name == "err":
                        continue
                    return result("Claude Code ended early", 1)
                if name == "err":
                    note(f"stderr: {line[:300]}")
                    continue
                try:
                    event = json.loads(line)
                except ValueError:
                    continue
                kind, origin = event.get("type"), event.get("origin")
                if kind == "control_response":
                    answer = event.get("response") or {}
                    body = answer.get("response") or {}
                    if answer.get("request_id") == "init":
                        problem = account_problem(body)
                        if problem:
                            return result(f"nothing sent: {problem}", 1)
                        note("signed in on the subscription")
                        if check:
                            return result("ready; nothing was sent", 0)
                        write(type="control_request", request_id="rc", request={
                            "subtype": "remote_control", "enabled": True, "name": TITLE,
                            "keep_session_on_exit": True})
                    elif answer.get("request_id") == "rc":
                        # On before the message goes, or Duet has nowhere to answer.
                        if answer.get("subtype") != "success":
                            return result("nothing sent: Remote Control is off: "
                                          f"{answer.get('error')}", 1)
                        note("Remote Control is on")
                        first_sent = time.monotonic()
                        send()
                elif kind == "control_request":
                    request = event.get("request") or {}
                    tool = str(request.get("tool_name") or request.get("subtype"))
                    note(f"asked before running {tool}, with "
                         f"{json.dumps(request.get('input'))[:300]}")
                    reply = relay.answer(tool, request.get("input"))
                    note(f"answered {reply['behavior']}")
                    write(type="control_response", response={
                        "subtype": "success", "request_id": event.get("request_id"),
                        "response": reply})
                elif kind == "system" and event.get("subtype") == "init":
                    if event.get("apiKeySource") not in (None, "", "none"):
                        return result("stopped: it was on an API key", 1)
                elif isinstance(origin, dict) and origin.get("kind") == "peer" and kind == "user":
                    text = str(origin.get("body") or "")
                    note(f"message from {origin.get('name')!r} at {origin.get('from')}: {text}")
                    if word in text and not paused:
                        code = over("Duet's answer came back", 0)
                        if code is not None:
                            return code
                elif kind in ("user", "assistant"):
                    outcome = event.get("tool_use_result")
                    if (not paused and isinstance(outcome, dict)
                            and outcome.get("success") is False):
                        return result("not sent: " + str(outcome.get("message"))[:300], 1)
                    content = (event.get("message") or {}).get("content")
                    for block in content if isinstance(content, list) else []:
                        shown = block.get("text") or block.get("content") or block.get("input")
                        if shown:
                            note(f"{kind} {block.get('type')}: {json.dumps(shown)[:700]}")
                elif kind == "result" and not turn_done and not paused:
                    note(f"turn over: {str(event.get('result'))[:300]}")
                    if relay.sent == len(outcomes):
                        return result("Claude Code never asked before sending; "
                                      "see above for whether it sent", 1)
                    turn_done = True
                    deadline = time.monotonic() + wait
                    note(f"waiting up to {wait:.0f} seconds for the answer")
        finally:
            try:
                process.stdin.close()
                process.wait(10)
            except (OSError, subprocess.TimeoutExpired):
                process.kill()
                process.wait(10)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--to", required=True, help="the Duet chat's session id")
    parser.add_argument("--wait", type=float, default=600, help="seconds to wait for the answer")
    parser.add_argument("--again", type=float, default=0,
                        help="send a second message this many seconds after the first")
    parser.add_argument("--check", action="store_true", help="send nothing; check it could run")
    args = parser.parse_args()
    if not duet.is_session_id(args.to):
        parser.error("--to isn't a Claude session's id")
    executable = find_claude()
    if not executable:
        print("RESULT: nothing sent: no native claude program found")
        return 1
    print(f"Using {executable}")
    return run([executable], args.to, args.wait, args.check, again=args.again)


if __name__ == "__main__":
    sys.exit(main())
