"""One monitor for every Muse Code chat with a turn running (#701).

Each chat used to keep one of the window's three shared workers for its whole
turn, checking Muse Code every few seconds. The session list, Stop and
permission answers use those same three, so three busy Muse Code chats
stopped all of them. Now one thread of its own takes turns checking each
watched chat when it's due, and hands each answer to the window
(``deliver``), which publishes it on its own thread.

Each check is bounded by the provider's own time limits, so a slow chat only
delays the next one's check by that much, never the window's work.

No wx here: the window gives ``deliver`` (through wx.CallAfter) and ``work``
(the provider's checks), so this is tested without a window.
"""
from __future__ import annotations

import threading
import time
from typing import Callable, Dict, Optional

#: How often a chat with a turn running is checked.
POLL_SECONDS = 2.5
#: How often a chat is checked while only background work (a workflow, a
#: background command) runs after its turn: it can be long, and its
#: sub-agents' requests still need to reach you.
BACKGROUND_SECONDS = 5.0
#: How often a chat is checked while its state is unknown (a check failed,
#: or a send's outcome isn't known): still watched, so its status comes
#: right once Muse Code answers, but not pressed.
UNKNOWN_SECONDS = 15.0
#: Said when a check fails: the provider's own words stay out of the window.
UNKNOWN = {"state": "unknown", "notice": "Muse Code's running state could not be confirmed. "
                                         "Check the chat before sending again."}


def _ended_states():
    # The provider's list, shared with the Status column and the window.
    from .providers.muse import ENDED_STATES
    return ENDED_STATES


class MuseMonitor:
    """Watches Muse Code chats on one thread.

    ``work(record, entry)``: one check of the chat, on the monitor's thread;
    ``entry`` is a dict kept for the chat while it's watched, for the
    caller's own notes (whether a reply was read). Returns the update.
    ``deliver(record, update, token)``: called with each update, on the
    monitor's thread; the window passes it on to its own.
    ``start=False`` and ``run_due()`` drive it step by step, for tests."""

    def __init__(self, work: Callable, deliver: Callable, *,
                 clock: Callable[[], float] = time.monotonic, start: bool = True):
        self._work, self._deliver, self._clock = work, deliver, clock
        self._start = start
        self._chats: Dict[str, dict] = {}
        self._condition = threading.Condition()
        self._closed = False
        self._thread: Optional[threading.Thread] = None

    def watch(self, record) -> Optional[threading.Event]:
        """Start watching ``record``'s chat, checked at once. Its token (set
        it to stop watching), or None if it's already watched or the monitor
        is closed."""
        ident = record.cli_session_id
        with self._condition:
            if self._closed or ident in self._chats:
                return None
            token = threading.Event()
            self._chats[ident] = {"record": record, "token": token, "due": self._clock(),
                                  "notes": {}}
            if self._start and self._thread is None:
                self._thread = threading.Thread(target=self._run, name="muse-monitor",
                                                daemon=True)
                self._thread.start()
            self._condition.notify_all()
            return token

    def watching(self, ident: str) -> bool:
        with self._condition:
            return ident in self._chats

    def token(self, ident: str) -> Optional[threading.Event]:
        with self._condition:
            chat = self._chats.get(ident)
            return chat["token"] if chat else None

    def next_due(self) -> Optional[float]:
        """When the next check is due, or None with no chat watched."""
        with self._condition:
            return min((chat["due"] for chat in self._chats.values()), default=None)

    def close(self) -> None:
        """Stop watching every chat; nothing more is watched or delivered."""
        with self._condition:
            self._closed = True
            for chat in self._chats.values():
                chat["token"].set()
            self._chats.clear()
            self._condition.notify_all()

    def run_due(self) -> None:
        """Check every chat that's due, once each, in the order they fell due."""
        now = self._clock()
        with self._condition:
            due = sorted((chat for chat in self._chats.values() if chat["due"] <= now),
                         key=lambda chat: chat["due"])
        for chat in due:
            self._check(chat)

    def _check(self, chat) -> None:
        record, token = chat["record"], chat["token"]
        ident = record.cli_session_id
        if token.is_set():
            self._forget(ident, chat)
            return
        try:
            update = self._work(record, chat["notes"])
        except Exception:  # noqa: BLE001 - private transport details stay out of the window
            update = dict(UNKNOWN)
        if token.is_set():  # stopped while checking: its answer is late
            self._forget(ident, chat)
            return
        self._deliver(record, update, token)
        background = bool(update.get("background"))
        if not background and update.get("state") in _ended_states():
            self._forget(ident, chat)
            return
        if update.get("state") == "unknown":
            wait = UNKNOWN_SECONDS
        else:
            wait = BACKGROUND_SECONDS if background else POLL_SECONDS
        with self._condition:
            if self._chats.get(ident) is chat:
                chat["due"] = self._clock() + wait

    def _forget(self, ident, chat) -> None:
        with self._condition:
            if self._chats.get(ident) is chat:
                del self._chats[ident]

    def _run(self) -> None:
        while True:
            with self._condition:
                while not self._closed:
                    due = min((chat["due"] for chat in self._chats.values()), default=None)
                    wait = None if due is None else due - self._clock()
                    if wait is not None and wait <= 0:
                        break
                    self._condition.wait(wait)
                if self._closed:
                    return
            self.run_due()
