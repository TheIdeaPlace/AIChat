"""One monitor for every Muse Code chat with a turn running (#701).

Each chat used to keep one of the window's three shared workers for its whole
turn, checking Muse Code every few seconds. The session list, Stop and
permission answers use those same three, so three busy Muse Code chats
stopped all of them. Now one thread of its own says when each watched chat is
due, each check runs on a short-lived thread, and its answer goes to the
window (``deliver``), which publishes it on its own thread. A compaction is
followed here too, for the same reason (``watch_compaction``).

A slow chat delays only itself: a long chat's read can take a minute, and
another's permission request mustn't wait for it. The provider's time limits
aren't made shorter instead: a request nothing is answered within is taken
for a stuck Muse Code, which is then closed, with every chat's turn.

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
#: How often a compaction is asked after, and how long for: natively it
#: takes seconds, so four minutes is plenty.
COMPACTION_SECONDS = 2.0
COMPACTION_LIMIT = 240.0
#: Said when a check fails: the provider's own words stay out of the window.
UNKNOWN = {"state": "unknown", "notice": "Muse Code's running state could not be confirmed. "
                                         "Check the chat before sending again."}


def _ended_states():
    # The provider's list, shared with the Status column and the window.
    from .providers.muse import ENDED_STATES
    return ENDED_STATES


class MuseMonitor:
    """Watches Muse Code chats, each checked apart from the others and never
    twice at once.

    ``work(record, entry)``: one check of the chat, on a thread of its own;
    ``entry`` is a dict kept for the chat while it's watched, for the
    caller's own notes (whether a reply was read). Returns the update.
    ``deliver(record, update, token)``: called with each update, on that
    thread; the window passes it on to its own.
    ``start=False`` and ``run_due()`` drive it step by step, for tests."""

    def __init__(self, work: Callable, deliver: Callable, *,
                 clock: Callable[[], float] = time.monotonic, start: bool = True):
        self._work, self._deliver, self._clock = work, deliver, clock
        self._start = start
        #: By chat id; a compaction's by its token, as its chat may have a
        #: turn watched too.
        self._chats: Dict[object, dict] = {}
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
            return self._add_locked(ident, record)

    def watch_compaction(self, record, check: Callable[[], str],
                         ended: Callable[[str], None]) -> Optional[threading.Event]:
        """Follow a compaction of ``record``'s chat, which stays idle
        meanwhile, so its turn's watch can't tell. ``check()`` is asked for
        its state until that's "completed" or "failed", or COMPACTION_LIMIT
        is up, and ``ended(state)`` is called once with the last ("" if a
        check failed). Its token, or None if the monitor is closed."""
        with self._condition:
            if self._closed:
                return None
            return self._add_locked(None, record, check=check, ended=ended,
                                    until=self._clock() + COMPACTION_LIMIT)

    def _add_locked(self, ident, record, **more) -> threading.Event:
        """Watch from now, with the condition held."""
        token = threading.Event()
        ident = token if ident is None else ident
        self._chats[ident] = {"ident": ident, "record": record, "token": token,
                              "due": self._clock(), "notes": {}, "busy": False, **more}
        if self._start and self._thread is None:
            self._thread = threading.Thread(target=self._run, name="muse-monitor", daemon=True)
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
        """Check every chat that's due, once each, in the order they fell
        due, one after another here (tests; ``_run`` gives each a thread)."""
        for chat in self._take_due():
            self._check_taken(chat)

    def _take_due(self) -> list:
        """The chats due now, marked busy so none is checked twice at once."""
        now = self._clock()
        with self._condition:
            due = sorted((chat for chat in self._chats.values()
                          if chat["due"] <= now and not chat["busy"]),
                         key=lambda chat: chat["due"])
            for chat in due:
                chat["busy"] = True
                # Should its check end in an error of its own, it's asked
                # again later rather than at once, over and over.
                chat["due"] = now + POLL_SECONDS
        return due

    def _check_taken(self, chat) -> None:
        try:
            if "check" in chat:
                self._check_compaction(chat)
            else:
                self._check(chat)
        finally:
            with self._condition:
                chat["busy"] = False
                self._condition.notify_all()

    def _check_compaction(self, chat) -> None:
        token = chat["token"]
        over = token.is_set()
        state = ""
        if not over:
            try:
                state = chat["check"]()
                over = state in ("completed", "failed") or self._clock() >= chat["until"]
            except Exception:  # noqa: BLE001 - said as not known
                over = True
        if not over:
            with self._condition:
                chat["due"] = self._clock() + COMPACTION_SECONDS
            return
        self._forget(token, chat)
        if not token.is_set():
            chat["ended"](state)

    def _check(self, chat) -> None:
        record, token, ident = chat["record"], chat["token"], chat["ident"]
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
                    due = min((chat["due"] for chat in self._chats.values()
                               if not chat["busy"]), default=None)
                    wait = None if due is None else due - self._clock()
                    if wait is not None and wait <= 0:
                        break
                    self._condition.wait(wait)
                if self._closed:
                    return
            for chat in self._take_due():
                try:
                    threading.Thread(target=self._check_taken, args=(chat,), name="muse-check",
                                     daemon=True).start()
                except RuntimeError:  # no thread to be had: later, not never
                    with self._condition:
                        chat["busy"] = False
