"""Talking to Claude Duet from a Claude chat here (#878). Standard library only,
so tools/duet_probe.py runs without the app's packages.

Duet has no public interface for other apps. What Anthropic documents is one
Claude Code session messaging another of the same person's
(code.claude.com/docs/en/cross-session-messaging), and a Duet chat takes those:
tried on 2026-12-26 with Claude Code 2.1.354, from a chat of The Chat Place's
to a Duet task. So a chat kept online by Remote Control carries the words:
Claude calls SendMessage, and what Duet sends back arrives as any message from
another session does (dev-notes/peer-messages.md).

Claude has to make the call, so it could change the words. It never gets them:
it's asked to send a placeholder, Claude Code asks The Chat Place before the
message leaves this computer (``isolatePeerMachines``), and the answer puts
your words in ("approve with changes",
code.claude.com/docs/en/agent-sdk/user-input). One message sent is one call
allowed; anything else the chat asks for is refused.

Duet is told the message came from another session, not from you, so it can
never approve anything there. Nothing here changes that or works round it.
"""
from __future__ import annotations

import json
import re
import threading
from typing import List, Optional

SEND_TOOL = "SendMessage"

#: What Claude is asked to send. If Duet ever receives this, the words weren't
#: put in.
PLACEHOLDER = "The Chat Place fills this in."

#: A Claude session's id as Anthropic writes it. An empty or wrong one must
#: never reach a command or a tool.
_SESSION_ID = re.compile(r"(?:session|cse)_[A-Za-z0-9]{8,64}")

#: The first line Duet reads: whose words they are, as far as this app can
#: say, and how an answer gets back.
LABEL = ("Typed in The Chat Place by the person using it, for you. "
         "To answer, send a message back to this session.")

REFUSED = "This chat only carries messages to and from Claude Duet."


def is_session_id(value: str) -> bool:
    return bool(_SESSION_ID.fullmatch(value or ""))


def address(value: str) -> str:
    """The id as other sessions are addressed: ``session_...``. The same
    session is also written ``cse_...``."""
    if not is_session_id(value):
        raise ValueError("That isn't a Claude session's id.")
    return "session_" + value.split("_", 1)[1]


def _same_session(to: object, target: str) -> bool:
    value = str(to or "")
    value = value[len("bridge:"):] if value.startswith("bridge:") else value
    return is_session_id(value) and address(value) == target


def settings() -> str:
    """The chat's own ``--settings``: ask before a message leaves this
    computer, and take what other sessions send. For this chat alone, never
    written to the user's settings."""
    return json.dumps({"isolatePeerMachines": True, "crossSessionInbound": "accept"})


def command_args() -> List[str]:
    return ["--settings", settings()]


def message_text(words: str) -> str:
    return f"{LABEL}\n\n{words.strip()}"


def prompt(target: str) -> str:
    """What the carrying chat's Claude is asked to do. Your words aren't in it."""
    return (f"Use the {SEND_TOOL} tool once, with to set to {address(target)} and message set to "
            f'"{PLACEHOLDER}" The Chat Place puts the real message in before it goes, so '
            "don't write one, and don't send it again. Then reply with only the word SENT, or "
            "with the tool's error if it fails. Later, when a message from another session "
            "arrives, use no tools and reply with only the word RECEIVED.")


class Relay:
    """Answers the carrying chat's permission requests: your words go in place
    of the placeholder, once for each message."""

    def __init__(self, target: str) -> None:
        self.target = address(target)
        self._lock = threading.Lock()
        self._words: Optional[str] = None
        #: What was just let through. Claude Code asks once more with it,
        #: because it isn't what Claude asked for.
        self._changed: Optional[dict] = None
        #: How many messages Claude Code was let send.
        self.sent = 0

    def queue(self, words: str) -> str:
        """Your next message; returns the prompt that has it sent."""
        if not words.strip():
            raise ValueError("There's no message to send.")
        with self._lock:
            if self._words is not None:
                raise RuntimeError("The message before this one hasn't gone yet.")
            self._words = words
        return prompt(self.target)

    def drop(self) -> Optional[str]:
        """Take back a message that hasn't gone, as when its turn ends without
        sending it, so a later turn can't send it."""
        with self._lock:
            words, self._words = self._words, None
        return words

    def answer(self, tool_name: str, tool_input: Optional[dict] = None) -> dict:
        """The response to a permission request for ``tool_name``.

        ``to`` goes back exactly as Claude Code asked with it: by then it has
        turned the id into its own address (``bridge:...``), and the bare id
        put back in its place is taken for a name nobody has (tried
        2026-12-27, 2.1.354). Any other session than Duet's is refused.

        Claude Code then asks again, showing the changed message; that one
        repeat is allowed, as it is and only if nothing in it differs."""
        asked = tool_input or {}
        to = asked.get("to")
        with self._lock:
            changed, self._changed = self._changed, None
            if tool_name != SEND_TOOL or not _same_session(to, self.target):
                return {"behavior": "deny", "message": REFUSED}
            if changed is not None and all(asked.get(key) == value
                                           for key, value in changed.items()):
                return {"behavior": "allow", "updatedInput": asked}
            words, self._words = self._words, None
            if words is None:
                return {"behavior": "deny", "message": REFUSED}
            self.sent += 1
            self._changed = {"to": to, "summary": "Message from The Chat Place",
                             "message": message_text(words)}
            return {"behavior": "allow", "updatedInput": dict(self._changed)}
