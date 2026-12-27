"""The Chat Place's side of the Duet mailbox (#878; relay/index.php). Standard
library only.

The mailbox sits on the user's own web host. Duet reads and answers it as a
connector on the user's Claude account; this module sends what was typed and
fetches the answers. No model runs here and no Claude sign-in is touched, and
the words go exactly as typed.
"""
from __future__ import annotations

import json
import urllib.error
import urllib.parse
import urllib.request
import uuid
from typing import List, NamedTuple

TIMEOUT = 20


class MailboxError(Exception):
    """What went wrong, in words for the user."""


class Reply(NamedTuple):
    number: int
    text: str
    to: str  # the id of the message it answers, or ""
    at: int


class News(NamedTuple):
    replies: List[Reply]
    delivered: frozenset  # ids of the messages Duet has had
    listening: bool  # Duet has a wait open


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *_args, **_kwargs):
        return None  # the key must not follow a redirect to another address


class Mailbox:
    def __init__(self, address: str, key: str) -> None:
        parts = urllib.parse.urlsplit(address)
        local = parts.hostname in ("127.0.0.1", "localhost")
        if not parts.hostname or not (parts.scheme == "https" or parts.scheme == "http" and local):
            raise ValueError("The mailbox's address has to start with https://.")
        self._address = urllib.parse.urlunsplit((parts.scheme, parts.netloc, parts.path, "", ""))
        self._key = key
        self._opener = urllib.request.build_opener(_NoRedirect)

    @staticmethod
    def new_id() -> str:
        """A message's id. Send the same id again to retry the same message."""
        return str(uuid.uuid4())

    def send(self, text: str, message_id: str) -> None:
        self._ask("send", body={"id": message_id, "text": text})

    def news(self, after: int = 0) -> News:
        answer = self._ask("replies", after=after)
        return News([Reply(int(r["n"]), str(r["text"]), str(r.get("to") or ""), int(r["at"]))
                     for r in answer["replies"]],
                    frozenset(answer["delivered"]), bool(answer["listening"]))

    def _ask(self, app: str, body=None, **query) -> dict:
        request = urllib.request.Request(
            f"{self._address}?{urllib.parse.urlencode({'app': app, **query})}",
            data=None if body is None else json.dumps(body).encode("utf-8"),
            headers={"X-Chat-Place-Key": self._key, "Content-Type": "application/json"})
        try:
            with self._opener.open(request, timeout=TIMEOUT) as response:
                answer = json.load(response)
        except urllib.error.HTTPError as error:
            if error.code == 403:
                raise MailboxError("The Duet mailbox refused The Chat Place's key.") from None
            raise MailboxError(f"The Duet mailbox answered with an error ({error.code}).") from None
        except (OSError, ValueError):
            raise MailboxError("The Duet mailbox can't be reached.") from None
        if not isinstance(answer, dict) or not answer.get("ok"):
            raise MailboxError("The Duet mailbox gave an answer The Chat Place can't read.")
        return answer
