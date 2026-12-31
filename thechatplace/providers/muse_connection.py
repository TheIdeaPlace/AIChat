"""Bounded read-only MSP connection for verified Muse history schemas.

Account setup keeps its separate allowlist. History never attaches, resumes,
subscribes, answers permissions or submits a turn. Experimental wire changes
must be verified before accepting a different fingerprint.
"""
from __future__ import annotations

from collections import OrderedDict, deque
from dataclasses import dataclass, field
import json
import queue
import re
import threading
import time

from .. import __version__, platform_paths
from .base import ShownReason


SCHEMA_FINGERPRINT = "sha256:77dda18550adef14e257b015fe4e6490b722723f7d526df5ba4867939fff68a3"
EXPERIMENTAL_FINGERPRINT = "sha256:43a76702a69cdfe355db9edac2c7efdc8f75ae40daaae28789ad1d6ec68c3603"

# Muse's launcher can update the binary when the user starts a CLI chat. A
# different stable or experimental fingerprint needs native schema/read checks;
# accept verified pairs together, never an arbitrary mix of their components.
VERIFIED_SCHEMAS = frozenset({
    (SCHEMA_FINGERPRINT, EXPERIMENTAL_FINGERPRINT),  # 1.4.18
    ("sha256:283b1b125dcc9172928fb5d6711a92a353796d030a7c186988ed527a13cf07f0",
     "sha256:c2f9255c3e027d8c167a64f638429655f2121d5b28d7b5f6b5da437a99dbe57a"),  # 1.4.20
    # 1.4.24 only adds to what the app uses (dev-notes/muse-code-history.md),
    # and is the first build whose serve sandbox runs allowed commands on
    # Windows (meta-models/muse-code-sdk#149).
    ("sha256:b7fb9137267aa35c92424df37a5ac56287006a0e546b197bf0930d593fecbdb1",
     "sha256:a9f08f8960b531bf661b54c4a48f8fc3968f7af508a70e16c821ee553e06a8ed"),  # 1.4.24
    # 1.4.25 only adds to what the app uses too (dev-notes/muse-code-history.md).
    ("sha256:6bf518067b065a503ea7d4f081a44fc056b532cf4b362a1894024863b25fb2aa",
     "sha256:47a1c9ffd261dc7b0ca216aff5864e1b5bd33a52a7d9c4bc1897e4e3f3d98753"),  # 1.4.25
    # 1.4.28 adds to what the app uses, and changes nothing it sends or reads
    # (dev-notes/muse-code-history.md).
    ("sha256:ae5eb5f0dea7d3019da71f157f9e703120d4d43648fdd367bef9d15218e21ed5",
     "sha256:1ba3f8029685a56a7c39c2154bc03a19806cf2849b9bf3896c0257baaf134ba4"),  # 1.4.28
    # 1.5.0: its send paths run natively on 2026-12-19; what changed that the
    # app uses is a null effort (cleared to the default), session/compact's
    # noop, queued and steered, and a copy refused for an unreadable record
    # (dev-notes/muse-code-history.md). compatibilityEpoch went from 0 to 1.
    ("sha256:933b5a50660e6538ab1c9614b01adcce2f8e0659bfa1c6d6fd9edfbc8a1da391",
     "sha256:0251a12c0c7b246b76f8c1b12ab28387707090f6f53dd30ae58ab9823ebaba53"),  # 1.5.0
    # 1.5.1: its send paths run natively on 2026-12-21. It drops the
    # experimental node fields, which the app never sent or read, and only
    # adds otherwise (dev-notes/muse-code-history.md). compatibilityEpoch 2.
    ("sha256:33703b4303bfe0605a52bb2b29607a34709f1cc25acc4e429b320079c97759d2",
     "sha256:25544b836f94c986c64e57467dbcd5b09c1db58aaba0e863dab51f479b2aa9cf"),  # 1.5.1
    # 1.5.5: its paths run natively on 2026-12-29. It only adds; the one
    # field made required (an approval rule's sandboxEscalation) is in a
    # record the app never reads (dev-notes/muse-code-history.md). Epoch 2.
    ("sha256:3021e84b1e324a9e5b68e24ad3434460aaee7c2c767f0bfe8fc862901f4b54d1",
     "sha256:845735969780366b80decce70a18c0a78ac69dee5123489489304354fae309a0"),  # 1.5.5
})


#: Notifications the execution connection asks Muse not to send at all.
OPTED_OUT_NOTIFICATIONS = ("item/delta",)


#: From this Muse Code on, a running host lists a chat another process made
#: (checked on 1.4.28 and 1.5.0, 2026-12-19, and 1.5.1, 2026-12-21), so the
#: app keeps it running.
LISTS_NEW_CHATS = (1, 4, 28)
#: A plain version number, as MuseUnsupportedBuild repeats one: Latin digits
#: only (Python's \d takes other scripts' too), no pre-release suffix.
_PLAIN_VERSION = re.compile(r"[0-9]{1,4}(?:\.[0-9]{1,4}){1,3}")


def plain_version(version) -> bool:
    """Whether ``version`` is only a version number, safe to repeat."""
    return isinstance(version, str) and _PLAIN_VERSION.fullmatch(version) is not None


def lists_new_chats(version) -> bool:
    """Whether a Muse Code that says it is ``version`` lists new chats
    itself while it runs. An unnamed or odd version is taken for an older
    build, which is restarted now and then instead (#701)."""
    if not isinstance(version, str) or not _PLAIN_VERSION.fullmatch(version):
        return False
    parts = [int(part) for part in version.split(".")[:3]]
    return tuple(parts + [0] * (3 - len(parts))) >= LISTS_NEW_CHATS


class MuseHistoryError(RuntimeError):
    """Public diagnostics never contain raw host errors or private history."""


class MuseUnsupportedBuild(MuseHistoryError, ShownReason):
    """A Muse Code build whose protocol the app hasn't checked: Muse Code
    updates itself, so this is the usual cause of an outage (1.4.28 on
    2026-12-08), and it's said as such (#701). Only a plain version number
    from the handshake is repeated."""

    def __init__(self, version=None):
        if isinstance(version, str) and re.fullmatch(r"[0-9]{1,4}(\.[0-9]{1,4}){1,3}", version):
            build = f"Muse Code {version}"
        else:
            build = "This Muse Code build"
        super().__init__(f"{build} isn't compatible with this version of The Chat Place yet.")


class MuseRequestError(MuseHistoryError):
    """A rejected request leaves the transport usable; retain only its code."""

    def __init__(self, code: int):
        super().__init__("Muse Code could not perform that request. Check the chat and try again.")
        self.code = code


class MuseRequestNotSent(MuseHistoryError):
    """A request that never left the app: the connection was closed or
    broken, or couldn't take it. A refusal, so nothing is left unknown
    (#701)."""

    def __init__(self, message="Muse Code wasn't reachable just now, so nothing was sent. "
                               "Try again."):
        super().__init__(message)


def _build_name(version) -> str:
    """"Muse Code 1.5.9", or "This Muse Code build" for a version that
    isn't a plain number: only a plain one is repeated (#701)."""
    if isinstance(version, str) and _PLAIN_VERSION.fullmatch(version):
        return f"Muse Code {version}"
    return "This Muse Code build"


#: Muse Code versions known to be harmful, each with why, said to you as the
#: end of a sentence ("it loses ... ."). Only these refuse work: a build the
#: app hasn't checked works as a checked one does, with a warning (#701
#: review, point 7), as Muse Code updates itself often and what protects you
#: (the billing check before each send, a refused send giving its text back,
#: Stop and answers) doesn't depend on the version. By the version Muse Code
#: reports, so a checked build can be blocked too.
BLOCKED_BUILDS: dict = {}

#: On a blocked build, what an owned chat may not do: start or steer a turn,
#: make a chat (new, forked, side), compact one, or change its model, effort
#: or permissions. Reading, Stop and answering requests still work, so a turn
#: under way can be seen to its end.
BLOCKED_REFUSED = frozenset({
    "turn/start", "turn/steer", "session/start", "session/fork", "session/sideChat",
    "session/compact", "session/setModel", "session/setReasoningEffort",
    "session/setPermissionProfile", "session/setApprovalMode",
})


def unverified_notice(version) -> str:
    """Said once when the app first finds a build it hasn't checked."""
    return (f"{_build_name(version)} hasn't been checked with this version of The Chat Place yet. "
            "Muse Code chats started here should work as usual; if something doesn't, the app "
            "says why. "
            "A version of The Chat Place checked with it may be ready: Help, Check for Updates.")


def blocked_reason(version) -> str:
    """Why ``version`` is blocked (BLOCKED_BUILDS), or "" if it isn't."""
    return BLOCKED_BUILDS.get(version, "") if isinstance(version, str) else ""


def _blocked_text(version, why) -> str:
    return f"{_build_name(version)} is known not to work with The Chat Place: {why}"


def blocked_notice(version, why) -> str:
    """Said once when the app first finds a blocked build."""
    return (f"{_blocked_text(version, why)} Its chats can be read, and Stop and answering "
            "requests still work, but Muse Code chats can't send until Muse Code updates "
            "past it or The Chat Place is updated (Help, Check for Updates).")


class MuseBlockedBuild(MuseRequestNotSent):
    """Refused before it was written: a blocked build takes no new work
    (BLOCKED_REFUSED). Said in its own words."""

    def __init__(self, version=None, why=""):
        super().__init__(f"{_blocked_text(version, why)} Nothing was sent. Stop and answering "
                         "requests still work.")


class MuseRequestMisrouted(MuseRequestNotSent):
    """A request this connection can never make (a method it doesn't take):
    the app's own mistake, nothing written. Said in its own words, as trying
    again can't help (#701)."""


class MuseRequestTooLarge(MuseRequestNotSent):
    """A request too large to write: refused before anything reached Muse
    Code, so the host is kept and the caller knows nothing went (#701)."""

    def __init__(self):
        super().__init__("This is too large for Muse Code to take in one request.")


class MuseSendUncertain(MuseHistoryError):
    """A message that may have reached Muse Code: written, then no answer.
    Not a refusal, so the window doesn't put its images back to go twice
    (#701)."""

    def __init__(self):
        super().__init__("Muse Code didn't confirm the message. It may have gone: check the "
                         "chat before sending it again.")


class MuseTurnRunning(MuseHistoryError):
    """A message for a chat with a turn running, refused before anything was
    written: the window queues it for when the turn ends (#701)."""

    def __init__(self):
        super().__init__("This chat has a turn running, so nothing was sent. Send it once the "
                         "turn has ended.")


class MuseRequestTimeout(MuseHistoryError):
    """A request Muse Code didn't answer in time while it went on answering
    others: the host is kept, with every chat's running turn, and the late
    answer is ignored (#701)."""

    def __init__(self):
        super().__init__("Muse Code is taking longer than usual. Try again in a moment.")


#: How many unanswered requests a host may owe before it counts as stuck,
#: and how long one is owed: a late answer that never comes is forgotten.
MAX_ABANDONED = 64
ABANDONED_SECONDS = 600.
#: How many requests given up on are remembered, so a late answer to one is
#: ignored while any other unexpected answer still means a broken host.
MAX_GIVEN_UP = 1024
#: The longest a request that makes something is waited for, however busy
#: the host is with others' answers.
PATIENT_SECONDS = 600.


@dataclass
class _Pending:
    ready: threading.Event = field(default_factory=threading.Event)
    result: dict | None = None
    error_code: int | None = None
    #: The host's answer count when this request was written to it (None
    #: until then): no answer since means the host has stopped answering.
    answers_at_send: int | None = None


class HistoryConnection:
    #: log/page reads a chat's raw log, read-only, for the tool calls from
    #: before a compaction, which session/read no longer has (#701).
    METHODS = frozenset({"session/list", "session/read", "log/page"})
    EVENTS = False
    #: Requests that may take longer than the connection's timeout, and how
    #: long each may take (seconds). Reading a long chat's items, or a page
    #: of its raw log, can take as long as opening it (#701); a quick status
    #: read (excludeItems) keeps the usual limit (_limit). The first chat
    #: list after Muse Code updated itself to 1.4.28 took 28 seconds, and
    #: every one after 0.1: with the usual limit, discovery failed until
    #: whatever Muse Code was doing finished.
    SLOW_REQUESTS = {"session/list": 60., "session/read": 60., "log/page": 60.}
    #: Requests that make something, waited for while the host goes on
    #: answering others: given up on, Muse Code would still make it, and the
    #: app would never know of it (a chat never recorded as its own, or a
    #: side chat never hidden), so a retry would make another.
    PATIENT_REQUESTS = frozenset()

    def __init__(self, executable, *, start=None, timeout=15.,
                 frame_limit=10 * 1024 * 1024, initialize=True,
                 event_limit=256, event_bytes_limit=10 * 1024 * 1024, slow_requests=None):
        if (type(event_limit) is not int or event_limit < 1
                or type(event_bytes_limit) is not int or event_bytes_limit < 1):
            raise ValueError("Muse event bounds must be positive integers.")
        self._timeout, self._frame_limit = timeout, frame_limit
        self._slow = dict(self.SLOW_REQUESTS if slow_requests is None else slow_requests)
        self._lock = threading.Lock()
        #: Requests that timed out while the host went on answering others:
        #: their late answers are ignored, not taken for a broken host.
        self._abandoned = {}  # id: when it was given up on, while it's owed
        #: Every request given up on, oldest first, up to MAX_GIVEN_UP.
        self._given_up = OrderedDict()
        #: How many answers the host has sent, to any request: one that times
        #: out with none since it was written means the host has stopped
        #: answering. Only answers count, not notifications or blank lines,
        #: which a host can go on sending with its requests stuck. A count of
        #: answers after the write, not times: comparing when the host last
        #: spoke with when a request was queued took equal times, and frames
        #: sent before the request, for signs of life.
        self._answers = 0
        self._close_lock = threading.Lock()
        self._cleanup_complete = False
        self._pending = {}
        self._next_id = 0
        self._error = ""
        self._closed = False
        self._initialized = False
        #: Which Muse Code this is, from the handshake: "" and False until
        #: then, as an older build is (#701).
        self.server_version = ""
        self.lists_new_chats = False
        #: Whether the app has checked this build's protocol (VERIFIED_SCHEMAS).
        #: One it hasn't is read-only for owned chats (#701).
        self.verified = True
        #: Why this build is blocked (BLOCKED_BUILDS), or "".
        self.blocked = ""
        self._events = deque()
        self._server_requests = set()
        self._event_bytes = 0
        self._event_limit, self._event_bytes_limit = event_limit, event_bytes_limit
        self._outgoing = queue.Queue(maxsize=8)
        try:
            self._host = (start or platform_paths.start_muse_history_server)(executable)
        except Exception:
            raise MuseHistoryError("Muse Code history couldn't be started. Check its installation and refresh.") from None
        self._reader = threading.Thread(target=self._read, name="muse-history-read", daemon=True)
        self._writer = threading.Thread(target=self._write, name="muse-history-write", daemon=True)
        if hasattr(self._host, "reader_thread"):
            # app-kit's process then waits for this reader before closing the
            # pipe it reads, rather than hang on its lock while a program
            # Muse Code started still holds the pipe, as Codex's does (#701).
            self._host.reader_thread = self._reader
        self._reader.start()
        self._writer.start()
        if initialize:
            self.initialize()

    @property
    def closed(self):
        with self._lock:
            return self._closed or bool(self._error)

    def initialize(self):
        capabilities = {"experimentalApi": True, "userInputDialogs": self.EVENTS,
                        # log/page needs it; experimental. Not granted, a
                        # compacted chat shows only what session/read keeps.
                        "requestedCapabilities": ["rawLog"]}
        if self.EVENTS:
            # A running command's output streams as item/delta, chunk by
            # chunk: a test suite can send hundreds a second. The app reads
            # whole items instead, so it declines them (Muse allows that).
            capabilities["optOutNotificationMethods"] = list(OPTED_OUT_NOTIFICATIONS)
        try:
            handshake = self._request("initialize", {
                "clientInfo": {"name": "thechatplace", "version": __version__},
                "capabilities": capabilities})
            schema = handshake.get("schema")
            if (not isinstance(schema, dict) or type(schema.get("version")) is not int
                    or not isinstance(schema.get("fingerprint"), str)
                    or not isinstance(schema.get("experimentalFingerprint"), str)
                    or not isinstance(handshake.get("serverInfo"), dict)
                    or handshake.get("experimentalApi") is not True):
                # Not a build waiting on an app update: a handshake missing
                # what every build sends, or the experimental API refused.
                raise MuseHistoryError("Muse Code's history protocol isn't compatible with this app. "
                                       "Use a supported Muse Code build and refresh.")
            if schema["version"] != 1:
                # A different protocol altogether: nothing of it is read.
                raise MuseUnsupportedBuild(handshake["serverInfo"].get("version"))
            # A build not checked yet (Muse Code updates itself) works, with a
            # warning, rather than waiting on an app update (#701); only a
            # blocked one refuses new work (BLOCKED_REFUSED).
            # compatibilityEpoch doesn't decide it: 1.5.0 raised it and works.
            self.verified = ((schema["fingerprint"], schema["experimentalFingerprint"])
                             in VERIFIED_SCHEMAS)
            # Which Muse Code this is, for what it does itself (whether it
            # lists chats other processes make while it runs, #701).
            version = handshake["serverInfo"].get("version")
            self.server_version = version if isinstance(version, str) else ""
            self.blocked = blocked_reason(version)
            self.lists_new_chats = lists_new_chats(version)
            self._outgoing.put_nowait(b'{"jsonrpc":"2.0","method":"initialized","params":{}}\n')
            self._initialized = True
        except Exception:
            self.close()
            raise

    def __enter__(self):
        return self

    def __exit__(self, *args):
        self.close()

    def request(self, method, params, *, limit=None):
        """``limit``: how long this request may take, instead of its usual."""
        # Refused before anything's written: not sent, in its own words (#701).
        if method not in self.METHODS or not isinstance(params, dict):
            raise MuseRequestMisrouted("This is a read-only Muse Code history connection.")
        if not self._initialized:
            raise MuseRequestNotSent("Muse Code history isn't initialized.")
        return self._request(method, params, limit)

    def _limit(self, method, params) -> float:
        if method == "session/read" and params.get("excludeItems") is True:
            return self._timeout  # a status read, often under its chat's lock
        return max(self._timeout, self._slow.get(method, 0))

    def _request(self, method, params, limit=None):
        # Requests go side by side, each matched to its answer by id: Muse
        # Code answers others while it opens a long chat (installed 1.4.25:
        # a read in 0.2 seconds during a 21-second resume), so one chat
        # opening doesn't hold up another's Stop, poll or answer (#701).
        with self._lock:
            if self._closed or self._error:
                # Nothing written (#701), in the connection's own words: a
                # read says its installation hint, not "nothing was sent".
                raise MuseRequestNotSent(self._error or "Muse Code history is closed.")
            self._next_id += 1
            ident = self._next_id
            pending = _Pending()
            self._pending[ident] = pending
        try:
            data = json.dumps({"jsonrpc": "2.0", "id": ident,
                               "method": method, "params": params},
                              separators=(",", ":")).encode("utf-8") + b"\n"
            if len(data) > self._frame_limit:
                raise MuseRequestTooLarge()
            self._outgoing.put((ident, data), timeout=self._timeout)
            limit = limit or self._limit(method, params)
            patient_until = time.monotonic() + PATIENT_SECONDS
            while not pending.ready.wait(
                    min(limit, max(patient_until - time.monotonic(), .001))
                    if method in self.PATIENT_REQUESTS else limit):
                with self._lock:
                    # Answered just as the wait ran out: it's here, so use it.
                    if pending.ready.is_set():
                        break
                    now = time.monotonic()
                    for old in [i for i, at in self._abandoned.items()
                                if now - at > ABANDONED_SECONDS]:
                        del self._abandoned[old]
                    alive = (pending.answers_at_send is not None
                             and self._answers != pending.answers_at_send
                             and not self._closed and not self._error)
                    if (alive and method in self.PATIENT_REQUESTS
                            and time.monotonic() < patient_until):
                        # Still answering: wait another round, judged afresh,
                        # unless what's left is shorter than a round. A sliver
                        # (a wait can wake a millisecond early) holds no
                        # answer, and judged alone it closed a host that
                        # answered all along (#701), so it's judged with the
                        # round before it.
                        if patient_until - time.monotonic() >= limit:
                            pending.answers_at_send = self._answers
                        continue
                    stuck = not alive or len(self._abandoned) >= MAX_ABANDONED
                    if not stuck:
                        self._abandoned[ident] = now
                        self._given_up[ident] = None
                        while len(self._given_up) > MAX_GIVEN_UP:
                            self._given_up.popitem(last=False)
                if not stuck:
                    raise MuseRequestTimeout()
                raise MuseHistoryError("Muse Code history timed out. Try refreshing.")
            with self._lock:
                error = self._error
            if pending.error_code is not None and not error:
                raise MuseRequestError(pending.error_code)
            if error or pending.result is None:
                raise MuseHistoryError(error or "Muse Code history is unavailable. Try refreshing.")
            return pending.result
        except (queue.Full, ValueError, TypeError):
            self.close()
            raise MuseRequestNotSent() from None  # nothing written (#701)
        except (MuseRequestError, MuseRequestTimeout, MuseRequestNotSent):
            raise
        except MuseHistoryError:
            self.close()
            raise
        finally:
            with self._lock:
                self._pending.pop(ident, None)

    def _fail(self):
        with self._lock:
            self._error = "Muse Code history is unavailable. Check its installation and try refreshing."
            for pending in self._pending.values():
                pending.ready.set()

    def _write(self):
        try:
            while True:
                data = self._outgoing.get()
                if data is None:
                    return
                ident = None
                if isinstance(data, tuple):
                    ident, data = data
                self._host.stdin.write(data)
                self._host.stdin.flush()
                if ident is not None:
                    with self._lock:
                        pending = self._pending.get(ident)
                        if pending is not None:
                            pending.answers_at_send = self._answers
        except Exception:
            self._fail()

    def _read(self):
        try:
            while True:
                raw = self._host.stdout.readline(self._frame_limit + 1)
                if not raw or len(raw) > self._frame_limit or not raw.endswith(b"\n"):
                    raise ValueError("frame")
                if not raw.strip():
                    continue
                message = json.loads(raw.decode("utf-8"))
                if not isinstance(message, dict) or message.get("jsonrpc") != "2.0":
                    raise ValueError("envelope")
                if "method" in message:
                    if self.EVENTS:
                        self._receive_event(message, len(raw))
                    elif "id" in message:
                        raise ValueError("server request")
                    # No subscriptions on this connection. Ignore unsolicited
                    # notifications without storing unbounded private content.
                    continue
                ident = message.get("id")
                if type(ident) is not int:
                    raise ValueError("id")
                with self._lock:
                    self._answers += 1
                    pending = self._pending.get(ident)
                    if pending is None and ident in self._given_up:
                        # A late answer to a request given up on, even one
                        # no longer owed: ignored, never taken for a broken
                        # host that would end every chat's turn. Any other
                        # unexpected answer (a second answer to one already
                        # answered) still means a broken host.
                        del self._given_up[ident]
                        self._abandoned.pop(ident, None)
                        continue
                    if pending is None or pending.ready.is_set():
                        raise ValueError("response")
                    if "error" in message:
                        error = message["error"]
                        if ("result" in message or not isinstance(error, dict)
                                or type(error.get("code")) is not int
                                or not isinstance(error.get("message"), str)):
                            raise ValueError("request error")
                        pending.error_code = error["code"]
                    elif isinstance(message.get("result"), dict):
                        pending.result = message["result"]
                    else:
                        raise ValueError("history response")
                    pending.ready.set()
        except Exception:
            self._fail()

    def close(self):
        with self._close_lock:
            if self._cleanup_complete:
                return
            with self._lock:
                self._closed = True
                self._events.clear()
                self._server_requests.clear()
                self._event_bytes = 0
                for pending in self._pending.values():
                    pending.ready.set()
            try:
                self._outgoing.put_nowait(None)
            except queue.Full:
                pass
            try:
                self._host.close()
                self._cleanup_complete = True
            except Exception:
                raise MuseHistoryError("Muse Code history cleanup failed. Restart The Chat Place.") from None
            finally:
                for thread in (self._reader, self._writer):
                    if thread is not threading.current_thread():
                        thread.join(timeout=1.)


class ExecutionConnection(HistoryConnection):
    """Owned-turn connection: session start, turns, approvals, views.

    Same handshake, framing, and shutdown as history. The allowlist covers
    only starting an owned session, running and cancelling its turns,
    deciding its approvals/questions, and reading its views and models.
    Owned resume is needed to reopen an app-created chat. The provider must
    verify ownership before calling it. History keeps its separate allowlist.
    Of the account methods only account/read, which changes nothing, is
    allowed: which account a request would bill, asked before each one
    (#701). Signing in and out stays with Tools, Sign In's own connection.
    Fork, rewind, settings, plugins, hooks and credentials remain refused,
    as does admission/* (peerMessaging: another chat asking to message this
    one), which this app never requests.
    """

    METHODS = frozenset({
        "session/start",
        "session/resume",
        "session/read",
        "session/leave",
        "turn/start",
        "turn/cancel",
        "turn/steer",
        "session/setModel",
        "session/setReasoningEffort",
        "skill/list",
        # Ask Aside only: a side chat, made read-only before it is asked
        # (muse.MuseAsideRunner). The profile is only set on that side chat.
        "session/sideChat",
        "session/setPermissionProfile",
        # Retry and Branch from Here only: a new chat forked from this one, set
        # to prompt for unmatched requests before anything can be sent there.
        "session/fork",
        # allowAll only for a chat you put on Unrestricted (muse._asks).
        "session/setApprovalMode",
        # Stop Background Task: list, and stop one you chose (not task/stopAll).
        "task/list",
        "task/stop",
        "turn/interrupt",
        "approval/listPending",
        "approval/decide",
        "userInput/answer",
        "userInput/cancel",
        "view/subscribe",
        "view/unsubscribe",
        "view/page",
        "model/list",
        "usage/read",
        # Usage and Context: the plan's usage, fetched fresh at most once a
        # minute by Muse Code, with no model call and no chat touched.
        "usage/refresh",
        # Compacting a chat started here, asked for with /compact (#701).
        "session/compact",
        # Which account a request would bill: read before each one that runs
        # the model, so anything but your sign-in is refused first (#701).
        "account/read",
        # A chat's raw log, read-only (rawLog): its tool calls from before a
        # compaction (#701).
        "log/page",
        "permissionProfile/list",
    })
    EVENTS = True
    #: Opening a chat loads its whole log: a 17-turn Auto-review chat took 18
    #: to 19 seconds to resume on installed 1.4.25 (2026-12-07), over the
    #: 15-second limit, and closing the host then lost the chat, so every
    #: send timed out the same way. Forking and side chats load the source
    #: chat too; starting one sets up its profile. Past these, the request
    #: is given up on, not the host (MuseRequestTimeout).
    SLOW_REQUESTS = {**HistoryConnection.SLOW_REQUESTS, "session/resume": 120.,
                     "session/fork": 120., "session/sideChat": 120., "session/start": 60.}
    PATIENT_REQUESTS = frozenset({"session/start", "session/fork", "session/sideChat"})

    def _receive_event(self, message: dict, size: int) -> None:
        if (not isinstance(message.get("method"), str) or not message["method"]
                or not isinstance(message.get("params", {}), dict)
                or ("id" in message and type(message["id"]) not in (int, str))
                or (isinstance(message.get("id"), str) and len(message["id"]) > 8192)):
            raise ValueError("event envelope")
        if "id" not in message:
            # A notification. The app never acts on one: every poll reads
            # Muse's whole state instead, which already folds them in. So
            # none is kept. Keeping them let a command's streamed output
            # overflow the queue between polls, and overflow fails the
            # connection, which ends the host and the turn running in it,
            # with its permission request unanswerable (#701).
            return
        with self._lock:
            if self._closed:
                return
            if "id" in message:
                if (message["method"] not in {
                        "approval/request", "userInput/request"}
                        or message["id"] in self._server_requests
                        or len(self._server_requests) >= self._event_limit):
                    raise ValueError("server request")
            if (len(self._events) >= self._event_limit
                    or self._event_bytes + size > self._event_bytes_limit):
                # Losing an approval or question would leave one nobody can
                # answer. Fail the connection so the caller must reconcile.
                raise ValueError("event overflow")
            if "id" in message:
                self._server_requests.add(message["id"])
            self._events.append(message)
            self._event_bytes += size

    def drain_events(self) -> list[dict]:
        """Return pending wire events once, without waiting or answering them."""
        with self._lock:
            if self._closed or self._error:
                raise MuseHistoryError(self._error or "Muse Code execution is closed.")
            events = list(self._events)
            self._events.clear()
            self._event_bytes = 0
            return events

    def respond_receipt(self, request_id: str | int) -> None:
        """Acknowledge presentation only; native decisions use separate commands."""
        with self._lock:
            if self._closed or self._error:
                raise MuseHistoryError(self._error or "Muse Code execution is closed.")
            if type(request_id) not in (int, str) or request_id not in self._server_requests:
                raise MuseHistoryError("That Muse Code request is no longer awaiting presentation.")
            data = json.dumps({"jsonrpc": "2.0", "id": request_id,
                               "result": {}}, separators=(",", ":")).encode() + b"\n"
            try:
                self._outgoing.put_nowait(data)
            except queue.Full:
                # Keep the id pending, so a successful later receipt still
                # corresponds to a request this connection actually received.
                raise MuseHistoryError("Muse Code's presentation receipt couldn't be sent.") from None
            self._server_requests.remove(request_id)

    def request(self, method, params, *, limit=None):
        if method not in self.METHODS or not isinstance(params, dict):
            raise MuseRequestMisrouted("This Muse Code execution connection cannot perform that action.")
        if self.blocked and method in BLOCKED_REFUSED:
            raise MuseBlockedBuild(self.server_version, self.blocked)  # nothing written
        return super().request(method, params, limit=limit)


class ManagedMuseConnection:
    """One lazy host, published before initialize so shutdown can interrupt it."""
    METHODS = HistoryConnection.METHODS

    #: An older (or unnamed) build kept the chats it started with until it
    #: was restarted (1.4.20): it's restarted, but at most this often, as
    #: each restart makes the next list slow (half a minute for 130 chats).
    CATALOG_SECONDS = 300.

    def __init__(self, executable=None, *, factory=None):
        self._executable = executable
        self._factory = factory or (lambda exe: HistoryConnection(exe, initialize=False))
        self._condition = threading.Condition()
        #: Requests in flight, side by side; a catalog refresh waits for them
        #: and holds new ones until the host is rotated.
        self._active = 0
        self._rotating = False
        self._connection = None
        self._connecting = False
        self._closed = False
        self._clock = time.monotonic
        #: When the current host was made (not when it finished starting): a
        #: host still starting is new, never taken for one that ran a while.
        self._started = 0.0
        #: F5: an older build is restarted at the next pass, whatever its age.
        self._asked = False
        #: How many hosts have been made: a request written to an earlier one
        #: can't be taken now, as its process and tree are gone (#701).
        self._generation = 0

    @property
    def generation(self) -> int:
        with self._condition:
            return self._generation

    @property
    def verified(self) -> bool:
        """Whether the running host is a build the app has checked: True
        until one has started, as there's nothing yet to warn of (#701)."""
        return getattr(self._connection, "verified", True) is not False

    @property
    def server_version(self) -> str:
        return getattr(self._connection, "server_version", "") or ""

    @property
    def blocked(self) -> str:
        """Why the running host's build is blocked, or "" (none yet too)."""
        return getattr(self._connection, "blocked", "") or ""

    def ask_for_new_chats(self) -> None:
        """You asked for a refresh (F5): an older build is restarted at the
        next pass, so a chat made in Muse Code itself is listed at once. A
        build that lists new chats itself has nothing to restart for."""
        with self._condition:
            self._asked = True

    def _needs_refresh_locked(self) -> bool:
        """Whether the running host should be restarted to list chats made
        elsewhere since it started: never from 1.4.28 on, and for an older
        build only when asked (F5) or once it has run a while (#701). Called
        with the condition held, after any read under way has finished."""
        connection = self._connection
        if connection is None:
            return False  # the next host starts afresh anyway
        if getattr(connection, "lists_new_chats", False):
            return False
        return self._asked or self._clock() - self._started >= self.CATALOG_SECONDS

    def request(self, method, params, *, limit=None):
        if method not in self.METHODS or not isinstance(params, dict):
            raise MuseRequestMisrouted("This is a read-only Muse Code history connection.")
        with self._condition:
            while self._rotating and not self._closed:
                self._condition.wait()
            self._active += 1
        try:
            try:
                connection = self._get()
            except MuseUnsupportedBuild:
                raise  # its own kind, said as such; nothing was sent either
            except MuseHistoryError as error:
                # No host, so nothing was written: a refusal, not a send that
                # may have gone (#701), in the host's own words.
                raise MuseRequestNotSent(str(error)) from None
            return connection.request(method, params, limit=limit)
        finally:
            with self._condition:
                self._active -= 1
                self._condition.notify_all()

    @property
    def closed(self):
        """True after close, or when the current host (if any) has failed."""
        with self._condition:
            if self._closed:
                return True
            connection = self._connection
        return connection is not None and connection.closed

    def refresh_catalog(self):
        """Start the next catalog pass on a host that scans newly saved logs.

        Muse 1.4.20's existing host missed an externally created echo session
        until a fresh host initialized the index. Wait for any current history
        request before rotating; closing the app can still interrupt requests.
        From 1.4.28 the running host lists new chats itself, so it's kept
        running; an older one is rotated at most every CATALOG_SECONDS (#701).
        """
        with self._condition:
            if not self._needs_refresh_locked():
                return  # nothing to restart: no wait for reads either
            while self._rotating and not self._closed:
                self._condition.wait()
            self._rotating = True
            try:
                while self._active and not self._closed:
                    self._condition.wait()
                # Decided again now the reads are done: a host started while
                # waiting is new, not the old one this pass meant to restart.
                if not self._needs_refresh_locked():
                    self._rotating = False
                    self._condition.notify_all()
                    return
                self._asked = False
            except BaseException:
                self._rotating = False
                self._condition.notify_all()
                raise
        try:
            with self._condition:
                if self._closed:
                    raise MuseHistoryError("Muse Code history is closed.")
                previous = self._connection
            if previous is not None:
                # Keep ownership until cleanup succeeds, so a later attempt
                # cannot launch a replacement alongside an unclosed host.
                previous.close()
            with self._condition:
                if self._connection is previous:
                    self._connection = None
                if self._closed:
                    raise MuseHistoryError("Muse Code history is closed.")
        finally:
            with self._condition:
                self._rotating = False
                self._condition.notify_all()

    def _get(self):
        with self._condition:
            while self._connecting and not self._closed:
                self._condition.wait()
            if self._closed:
                raise MuseHistoryError("Muse Code history is closed.")
            if self._connection is not None and not self._connection.closed:
                return self._connection
            previous = self._connection
            self._connecting = True
        connection = None
        try:
            if previous is not None:
                previous.close()
            connection = self._factory(self._executable)
            with self._condition:
                self._connection = connection
                self._generation += 1
                self._started = self._clock()  # new from now, while it starts too
                if self._closed:
                    raise MuseHistoryError("Muse Code history is closed.")
            connection.initialize()
            with self._condition:
                if self._closed:
                    raise MuseHistoryError("Muse Code history is closed.")
            return connection
        except Exception as error:
            if connection is not None:
                connection.close()
            if isinstance(error, MuseUnsupportedBuild):
                raise  # its own words say why, without the host's (#701)
            raise MuseHistoryError("Muse Code history is unavailable. Check its installation and refresh.") from None
        finally:
            with self._condition:
                self._connecting = False
                self._condition.notify_all()

    def close(self):
        # A late factory result observes _closed and closes itself. Do not
        # hold up shutdown waiting for an uninterruptible process factory.
        with self._condition:
            self._closed = True
            self._condition.notify_all()
            connection = self._connection
        if connection is not None:
            connection.close()


class ManagedMuseExecution(ManagedMuseConnection):
    """Lazy execution host: nothing starts until the first owned request."""
    METHODS = ExecutionConnection.METHODS

    def __init__(self, executable=None, *, factory=None, git_openssl=True):
        """``git_openssl``: Settings' choice as the app started, for every
        Muse process this starts; never for history's."""
        def start(exe):
            return platform_paths.start_muse_execution_server(
                exe, git_openssl=bool(git_openssl))
        super().__init__(executable, factory=factory
                         or (lambda exe: ExecutionConnection(exe, initialize=False, start=start)))

    def drain_events(self) -> list[dict]:
        """Polling never starts or replaces a host and cannot replay a turn."""
        with self._condition:
            if self._closed:
                raise MuseHistoryError("Muse Code execution is closed.")
            connection = self._connection
        return [] if connection is None else connection.drain_events()

    def respond_receipt(self, request_id: str | int) -> None:
        with self._condition:
            if self._closed or self._connection is None:
                raise MuseHistoryError("Muse Code execution is closed.")
            connection = self._connection
        connection.respond_receipt(request_id)
