"""Read-only MSP transport, with no real Muse account or history."""
import json
import threading
import time

import pytest

from test_muse_account import Host, HANDSHAKE
from thechatplace.providers.muse_connection import (
    ExecutionConnection, HistoryConnection, ManagedMuseConnection,
    ManagedMuseExecution, MuseHistoryError, MuseRequestTimeout, MuseUnsupportedBuild,
    SCHEMA_FINGERPRINT, EXPERIMENTAL_FINGERPRINT,
)


@pytest.fixture
def host(monkeypatch):
    monkeypatch.setitem(HANDSHAKE, "schema", {
        "version": 1, "fingerprint": SCHEMA_FINGERPRINT,
        "experimentalFingerprint": EXPERIMENTAL_FINGERPRINT})
    return Host(lambda message: {"sessions": [], "nextCursor": None})


def test_managed_execution_first_request_reaches_execution_host_and_keeps_allowlist(host):
    built = []
    def factory(executable):
        built.append(True)
        return ExecutionConnection(executable, start=lambda ignored: host, initialize=False)
    managed = ManagedMuseExecution("fake", factory=factory)
    try:
        assert managed.drain_events() == [] and not built
        assert managed.request("session/start", {"cwd": "synthetic"}) == {
            "sessions": [], "nextCursor": None}
        assert built == [True]
        for method in ("session/read", "session/resume", "approval/listPending",
                       "userInput/answer", "userInput/cancel", "permissionProfile/list",
                       "turn/steer", "session/setModel", "session/setReasoningEffort",
                       "skill/list", "session/sideChat", "session/setPermissionProfile",
                       "session/fork", "session/setApprovalMode", "task/list", "task/stop",
                       # Read only, before each billed request: which account pays (#701).
                       "account/read"):
            managed.request(method, {})
        # admission/* belongs to peerMessaging, which this app never asks for.
        # Signing in or out stays with Tools, Sign In's own connection.
        for method in ("session/rewind", "task/stopAll", "settings/writeValue", "admission/listPending",
                       "admission/decide", "approval/listpending", "userinput/answer",
                       "permissionprofile/list", "account/loginStart", "account/loginCancel",
                       "account/logout", "account/read/"):
            with pytest.raises(MuseHistoryError):
                managed.request(method, {})
        assert not managed.closed
    finally:
        managed.close()


@pytest.mark.parametrize("connection_class,method", [
    (HistoryConnection, "session/read"), (ExecutionConnection, "turn/start")])
def test_request_rejection_is_redacted_and_keeps_host_usable(host, connection_class, method):
    def reject(message):
        return json.dumps({"jsonrpc": "2.0", "id": message["id"],
            "error": {"code": -32602, "message": "PRIVATE TOKEN",
                      "data": {"private": "PRIVATE PATH"}}}).encode() + b"\n"
    host.answer = reject
    with connection_class("fake", start=lambda exe: host) as connection:
        with pytest.raises(MuseHistoryError) as error:
            connection.request(method, {})
        assert "PRIVATE" not in str(error.value)
        assert error.value.code == -32602
        assert not connection.closed and not host.closed
        host.answer = lambda message: {"ok": True}
        assert connection.request(method, {}) == {"ok": True}


@pytest.mark.parametrize("managed", [False, True])
def test_execution_keeps_requests_once_in_wire_order_and_no_notifications(host, managed):
    """Polls read Muse's whole state, so a notification is never acted on and
    none is kept; Muse's requests to the app are, in the order they came."""
    first = {"jsonrpc": "2.0", "id": "server-1", "method": "approval/request", "params": {"n": 1}}
    second = {"jsonrpc": "2.0", "id": "server-2", "method": "userInput/request", "params": {"n": 2}}
    events = [
        {"jsonrpc": "2.0", "method": "turn/started", "params": {"sessionId": "synthetic"}},
        first,
        {"jsonrpc": "2.0", "method": "view/changed", "params": {"revision": 2}},
        second,
    ]
    def answer(message):
        if message["method"] == "turn/start":
            for event in events:
                host.stdout.lines.put(json.dumps(event).encode() + b"\n")
        return {}
    host.answer = answer
    factory = lambda exe: ExecutionConnection(exe, start=lambda ignored: host, initialize=False)
    connection = ManagedMuseExecution("fake", factory=factory) if managed else factory("fake")
    if not managed:
        connection.initialize()
    try:
        connection.request("turn/start", {})
        connection.request("usage/read", {})  # answered after all four arrive
        assert connection.drain_events() == [first, second]
        assert connection.drain_events() == []
        assert not connection.closed
    finally:
        connection.close()


@pytest.mark.parametrize("bounds", [{"event_limit": 1}, {"event_bytes_limit": 128}])
def test_a_flood_of_streamed_output_never_fails_the_connection(host, bounds):
    """A test suite's output once streamed as hundreds of item/delta between
    polls; the queue overflowed and the host, the turn running in it and its
    permission request were lost (#701). Notifications aren't kept now."""
    def answer(message):
        for _ in range(500):
            event = {"jsonrpc": "2.0", "method": "item/delta",
                     "params": {"field": "output", "delta": "x" * 128}}
            host.stdout.lines.put(json.dumps(event).encode() + b"\n")
        return {}
    host.answer = answer
    with ExecutionConnection("fake", start=lambda exe: host, **bounds) as connection:
        connection.request("turn/start", {})
        connection.request("usage/read", {})
        assert connection.drain_events() == [] and not connection.closed


@pytest.mark.parametrize("bounds", [{"event_limit": 1}, {"event_bytes_limit": 300}])
def test_request_overflow_fails_instead_of_losing_a_question(host, bounds):
    def answer(message):
        for n in range(2):
            event = {"jsonrpc": "2.0", "id": f"server-{n}", "method": "approval/request",
                     "params": {"text": "x" * 128}}
            host.stdout.lines.put(json.dumps(event).encode() + b"\n")
        return {}
    host.answer = answer
    with ExecutionConnection("fake", start=lambda exe: host, **bounds) as connection:
        with pytest.raises(MuseHistoryError):
            connection.request("turn/start", {})
        assert connection.closed
        with pytest.raises(MuseHistoryError):
            connection.drain_events()


def test_execution_declines_streamed_deltas_and_history_asks_nothing_new(host):
    with ExecutionConnection("fake", start=lambda exe: host) as connection:
        assert connection.request("usage/read", {}) is not None
    sent = host.messages[0]["params"]["capabilities"]
    assert sent["optOutNotificationMethods"] == ["item/delta"]


def test_history_ignores_notifications_without_enabling_execution(host):
    def answer(message):
        for _ in range(4):
            host.stdout.lines.put(b'{"jsonrpc":"2.0","method":"turn/started","params":{}}\n')
        return {"sessions": [], "nextCursor": None}
    host.answer = answer
    with HistoryConnection("fake", start=lambda exe: host, event_limit=1) as connection:
        assert connection.request("session/list", {})["sessions"] == []
        assert not connection.closed
        with pytest.raises(MuseHistoryError, match="read-only"):
            connection.request("turn/start", {})


@pytest.mark.parametrize("managed", [False, True])
def test_execution_receipts_only_record_presented_server_requests_without_approving(host, managed):
    request = {"jsonrpc": "2.0", "id": "server-1", "method": "approval/request",
               "params": {"requestId": "synthetic", "summary": "Synthetic request"}}
    original_write = host.write
    receipts = []
    def write(data):
        message = json.loads(data)
        if "method" not in message:
            receipts.append(message)
        else:
            original_write(data)
    host.write = write
    def answer(message):
        if message["method"] == "turn/start":
            host.stdout.lines.put(json.dumps(request).encode() + b"\n")
        return {}
    host.answer = answer
    factory = lambda exe: ExecutionConnection(exe, start=lambda ignored: host, initialize=False)
    connection = ManagedMuseExecution("fake", factory=factory) if managed else factory("fake")
    if not managed:
        connection.initialize()
    try:
        connection.request("turn/start", {})
        assert host.messages[0]["params"]["capabilities"]["userInputDialogs"] is True
        assert connection.drain_events() == [request]
        assert not receipts
        connection.respond_receipt("server-1")
        connection.request("usage/read", {})
        assert receipts == [{"jsonrpc": "2.0", "id": "server-1", "result": {}}]
        assert "approval/decide" not in [message["method"] for message in host.messages]
        with pytest.raises(MuseHistoryError):
            connection.respond_receipt("server-1")
        with pytest.raises(MuseHistoryError):
            connection.respond_receipt("unknown")
        assert not connection.closed
    finally:
        connection.close()


def test_unreceipted_requests_remain_bounded_after_events_are_drained(host):
    def answer(message):
        event = {"jsonrpc": "2.0", "id": f"server-{message['id']}",
                 "method": "approval/request", "params": {}}
        host.stdout.lines.put(json.dumps(event).encode() + b"\n")
        return {}
    host.answer = answer
    with ExecutionConnection("fake", start=lambda exe: host, event_limit=1) as connection:
        connection.request("turn/start", {})
        assert len(connection.drain_events()) == 1
        with pytest.raises(MuseHistoryError):
            connection.request("usage/read", {})
        assert connection.closed


@pytest.mark.parametrize("event", [
    {"method": "approval/request", "id": True, "params": {}},
    {"method": "approval/request", "id": "x" * 8193, "params": {}},
    {"method": "tool/run", "id": "unknown", "params": {}},
    {"method": "admission/request", "id": "peer-1", "params": {}},
    {"method": "view/changed", "params": []},
])
def test_unusable_execution_events_fail_without_exposing_private_data(host, event):
    def answer(message):
        host.stdout.lines.put(json.dumps({"jsonrpc": "2.0", **event}).encode() + b"\n")
        return {}
    host.answer = answer
    with ExecutionConnection("fake", start=lambda exe: host) as connection:
        with pytest.raises(MuseHistoryError):
            connection.request("turn/start", {})
        assert connection.closed


def test_history_handshake_and_allowlist_leave_account_and_execution_unavailable(host):
    with HistoryConnection("fake", start=lambda exe: host) as connection:
        assert connection.request("session/list", {"limit": 200})["sessions"] == []
        connection.request("session/read", {"sessionId": "synthetic", "excludeItems": False})
        for method in ("account/read", "account/loginStart", "session/start", "session/resume",
                       "session/fork", "turn/start", "approval/decide", "view/subscribe"):
            with pytest.raises(MuseHistoryError, match="read-only"):
                connection.request(method, {})
    assert [m["method"] for m in host.messages] == [
        "initialize", "initialized", "session/list", "session/read"]
    assert host.closed


NEW_SCHEMA = ("sha256:283b1b125dcc9172928fb5d6711a92a353796d030a7c186988ed527a13cf07f0",
              "sha256:c2f9255c3e027d8c167a64f638429655f2121d5b28d7b5f6b5da437a99dbe57a")
SCHEMA_1_4_24 = ("sha256:b7fb9137267aa35c92424df37a5ac56287006a0e546b197bf0930d593fecbdb1",
                 "sha256:a9f08f8960b531bf661b54c4a48f8fc3968f7af508a70e16c821ee553e06a8ed")
SCHEMA_1_4_25 = ("sha256:6bf518067b065a503ea7d4f081a44fc056b532cf4b362a1894024863b25fb2aa",
                 "sha256:47a1c9ffd261dc7b0ca216aff5864e1b5bd33a52a7d9c4bc1897e4e3f3d98753")
SCHEMA_1_4_28 = ("sha256:ae5eb5f0dea7d3019da71f157f9e703120d4d43648fdd367bef9d15218e21ed5",
                 "sha256:1ba3f8029685a56a7c39c2154bc03a19806cf2849b9bf3896c0257baaf134ba4")


@pytest.mark.parametrize("pair", [(SCHEMA_FINGERPRINT, EXPERIMENTAL_FINGERPRINT), NEW_SCHEMA, SCHEMA_1_4_24,
                                  SCHEMA_1_4_25, SCHEMA_1_4_28])
def test_verified_history_schema_pairs_keep_read_only_boundary(host, monkeypatch, pair):
    monkeypatch.setitem(HANDSHAKE, "schema", {
        "version": 1, "fingerprint": pair[0], "experimentalFingerprint": pair[1]})
    with HistoryConnection("fake", start=lambda exe: host) as connection:
        assert connection.request("session/list", {"limit": 200}) == {"sessions": [], "nextCursor": None}
        for method in ("session/start", "session/resume", "turn/start", "account/loginStart"):
            with pytest.raises(MuseHistoryError, match="read-only"):
                connection.request(method, {})
    assert host.closed


@pytest.mark.parametrize("pair", [
    (SCHEMA_FINGERPRINT, NEW_SCHEMA[1]), (NEW_SCHEMA[0], EXPERIMENTAL_FINGERPRINT),
    (SCHEMA_1_4_24[0], NEW_SCHEMA[1]), (NEW_SCHEMA[0], SCHEMA_1_4_24[1]),
    (SCHEMA_1_4_25[0], SCHEMA_1_4_24[1]), (SCHEMA_1_4_24[0], SCHEMA_1_4_25[1]),
    (SCHEMA_1_4_28[0], SCHEMA_1_4_25[1]), (SCHEMA_1_4_25[0], SCHEMA_1_4_28[1])])
def test_a_mixed_pair_is_never_taken_for_a_checked_build(host, monkeypatch, pair):
    """Checked pairs count only together: a mix of their halves is a build
    not checked (#701), with its warning, never taken for one that was."""
    monkeypatch.setitem(HANDSHAKE, "schema", {
        "version": 1, "fingerprint": pair[0], "experimentalFingerprint": pair[1]})
    with HistoryConnection("fake", start=lambda exe: host) as connection:
        assert connection.verified is False


@pytest.mark.parametrize("pair", [(["not-a-fingerprint"], EXPERIMENTAL_FINGERPRINT),
                                  (SCHEMA_FINGERPRINT, {"not": "a fingerprint"})])
def test_a_malformed_pair_is_rejected_safely(host, monkeypatch, pair):
    monkeypatch.setitem(HANDSHAKE, "schema", {
        "version": 1, "fingerprint": pair[0], "experimentalFingerprint": pair[1]})
    with pytest.raises(MuseHistoryError, match="compatible"):
        HistoryConnection("fake", start=lambda exe: host)
    assert host.closed and len(host.messages) == 1


@pytest.mark.parametrize("version,said", [
    ("1.4.99", "Muse Code 1.4.99 isn't compatible with this version of The Chat Place yet."),
    # Only a plain version number is repeated: anything else could be anything.
    (r"1.4.99 C:\private\path", "This Muse Code build isn't compatible with this version of The Chat Place yet."),
    ("", "This Muse Code build isn't compatible with this version of The Chat Place yet."),
    # Digits from other scripts (Python's \d matches them) aren't a plain version number.
    ("１.４.２８", "This Muse Code build isn't compatible with this version of The Chat Place yet."),
    ("١.٤", "This Muse Code build isn't compatible with this version of The Chat Place yet."),
    (None, "This Muse Code build isn't compatible with this version of The Chat Place yet.")])
def test_an_unchecked_build_is_named_as_not_compatible_yet(host, monkeypatch, version, said):
    """Muse Code updates itself: 1.4.28 arrived mid-afternoon on 2026-12-08,
    and all the app said was that discovery was unavailable. Say which build
    it is, and that it's waiting on the app, not broken (#701). A build on
    another schema version is still refused outright; one only not checked
    works, with a warning naming it the same way, and a blocked one too."""
    monkeypatch.setitem(HANDSHAKE, "serverInfo", {"name": "muse", "version": version})
    monkeypatch.setitem(HANDSHAKE["schema"], "version", 2)
    with pytest.raises(MuseUnsupportedBuild) as error:
        HistoryConnection("fake", start=lambda exe: host)
    assert str(error.value) == said
    assert "private" not in str(error.value) and host.closed
    from thechatplace.providers.muse_connection import (
        MuseBlockedBuild, blocked_notice, unverified_notice)
    name = said.split(" isn't")[0]
    assert unverified_notice(version).startswith(name + " hasn't been checked")
    for text in (str(MuseBlockedBuild(version, "why.")), blocked_notice(version, "why.")):
        assert text.startswith(name + " is known not to work")
    for text in (unverified_notice(version), str(MuseBlockedBuild(version, "why.")),
                 blocked_notice(version, "why.")):
        assert "private" not in text


@pytest.mark.parametrize("change", [
    {"experimentalApi": False}, {"experimentalApi": None}, {"serverInfo": None},
    {"schema": {"version": 1, "fingerprint": ["not-a-fingerprint"],
                "experimentalFingerprint": EXPERIMENTAL_FINGERPRINT}},
    {"schema": None}])
def test_a_handshake_that_is_wrong_another_way_isnt_called_an_unchecked_build(host, monkeypatch, change):
    """Only a build whose fingerprints the app hasn't checked is "not
    compatible yet". A checked build that turns its experimental API off, or
    a handshake missing what it should have, isn't waiting on an app update,
    so it keeps the general refusal (#701 review)."""
    monkeypatch.setitem(HANDSHAKE, "serverInfo", {"name": "muse", "version": "1.4.28"})
    for key, value in change.items():
        monkeypatch.setitem(HANDSHAKE, key, value)
    with pytest.raises(MuseHistoryError, match="compatible") as error:
        HistoryConnection("fake", start=lambda exe: host)
    assert not isinstance(error.value, MuseUnsupportedBuild)
    assert "1.4.28" not in str(error.value) and host.closed


def test_a_newer_schema_version_is_an_unchecked_build(host, monkeypatch):
    monkeypatch.setitem(HANDSHAKE, "serverInfo", {"name": "muse", "version": "2.0.0"})
    monkeypatch.setitem(HANDSHAKE["schema"], "version", 2)
    with pytest.raises(MuseUnsupportedBuild, match="Muse Code 2.0.0 isn't compatible"):
        HistoryConnection("fake", start=lambda exe: host)


def test_managed_connection_says_why_an_unchecked_build_cant_be_used(host, monkeypatch):
    """The managed connection turned every failure to connect into "history
    is unavailable. Check its installation", which hid the reason (#701)."""
    monkeypatch.setitem(HANDSHAKE, "serverInfo", {"name": "muse", "version": "1.4.99"})
    monkeypatch.setitem(HANDSHAKE["schema"], "version", 2)  # refused outright (#701)
    managed = ManagedMuseConnection("fake", factory=lambda exe: HistoryConnection("fake", start=lambda e: host))
    try:
        with pytest.raises(MuseUnsupportedBuild, match="Muse Code 1.4.99 isn't compatible"):
            managed.request("session/list", {})
    finally:
        managed.close()


def test_a_schema_version_that_isnt_one_fails_before_reading_history(host, monkeypatch):
    monkeypatch.setitem(HANDSHAKE["schema"], "version", "incompatible")
    with pytest.raises(MuseHistoryError, match="compatible"):
        HistoryConnection("fake", start=lambda exe: host)
    assert host.closed and len(host.messages) == 1


@pytest.mark.parametrize("field", ["fingerprint", "experimentalFingerprint"])
def test_an_unknown_fingerprint_reads_as_a_build_not_checked(host, monkeypatch, field):
    """Not refused any more: it works, with a warning (#701)."""
    monkeypatch.setitem(HANDSHAKE["schema"], field, "incompatible")
    with HistoryConnection("fake", start=lambda exe: host) as connection:
        assert connection.verified is False


@pytest.mark.parametrize("answer", [b'no json\n', b'',
    b'{"jsonrpc":"2.0","id":2,"error":{"code":-32601,"message":"PRIVATE"}}\n',
    b'{"jsonrpc":"2.0","id":"wrong","result":{}}\n',
    b'{"jsonrpc":"2.0","method":"tool/run","id":99,"params":{}}\n',
    b'x' * 1025])
def test_unreadable_response_is_bounded_redacted_and_closes(host, answer):
    host.answer = lambda message: answer
    with pytest.raises(MuseHistoryError) as error:
        with HistoryConnection("fake", start=lambda exe: host, frame_limit=1024) as connection:
            connection.request("session/list", {})
    assert "PRIVATE" not in str(error.value) and host.closed


def test_timeout_closes_transport(host):
    host.answer = lambda message: None
    with pytest.raises(MuseHistoryError, match="timed out"):
        with HistoryConnection("fake", start=lambda exe: host, timeout=.02,
                               slow_requests={}) as connection:
            connection.request("session/list", {})
    assert host.closed


def test_close_interrupts_request(host):
    host.answer = lambda message: None
    connection = HistoryConnection("fake", start=lambda exe: host)
    errors = []
    def request():
        try:
            connection.request("session/list", {})
        except MuseHistoryError as error:
            errors.append(error)
    worker = threading.Thread(target=request)
    worker.start()
    deadline = time.monotonic() + 2
    while len(host.messages) < 3 and time.monotonic() < deadline:
        time.sleep(.001)
    connection.close()
    worker.join(2)
    assert not worker.is_alive() and errors and host.closed


def test_managed_connection_is_lazy_reconnects_and_never_replays(host):
    built = []
    def factory(executable):
        connection = HistoryConnection("fake", start=lambda exe: host, initialize=False)
        built.append(connection)
        return connection
    managed = ManagedMuseConnection("fake", factory=factory)
    assert not built
    managed.request("session/list", {})
    assert len(built) == 1
    managed.close()
    with pytest.raises(MuseHistoryError):
        managed.request("session/list", {})
    assert len(built) == 1 and host.closed


def test_managed_close_cleans_up_late_factory_result(host):
    started, finish = threading.Event(), threading.Event()
    def factory(executable):
        started.set()
        assert finish.wait(2)
        return HistoryConnection("fake", start=lambda exe: host, initialize=False)
    managed = ManagedMuseConnection("fake", factory=factory)
    errors = []
    def request():
        try:
            managed.request("session/list", {})
        except MuseHistoryError as error:
            errors.append(error)
    worker = threading.Thread(target=request)
    worker.start()
    assert started.wait(2)
    managed.close()
    finish.set()
    worker.join(3)
    assert not worker.is_alive() and errors and host.closed


def test_cleanup_failure_is_redacted_and_can_be_retried(host):
    connection = HistoryConnection("fake", start=lambda exe: host)
    original = host.close
    attempts = []
    def fail_once():
        original()
        attempts.append(True)
        if len(attempts) == 1:
            raise OSError("PRIVATE PATH AND TOKEN")
    host.close = fail_once
    with pytest.raises(MuseHistoryError) as error:
        connection.close()
    assert "PRIVATE" not in str(error.value)
    connection.close()
    assert len(attempts) == 2


def test_managed_reconnects_on_next_operation_without_replaying_failed_read(host):
    replacement = Host(lambda message: {"sessions": [], "nextCursor": None})
    hosts = iter([host, replacement])
    managed = ManagedMuseConnection("fake", factory=lambda exe:
        HistoryConnection(exe, start=lambda ignored: next(hosts), initialize=False))
    host.answer = lambda message: b''
    with pytest.raises(MuseHistoryError):
        managed.request("session/list", {})
    assert len(host.messages) == 3 and not replacement.messages
    assert managed.request("session/list", {}) == {"sessions": [], "nextCursor": None}
    managed.close()
    assert host.closed and replacement.closed


def test_discovery_refreshes_host_catalog_after_external_session_creation(host):
    from copy import deepcopy
    from test_muse_provider import session
    from thechatplace.providers.muse import MuseProvider

    saved_sessions, built = [], []
    def factory(executable):
        catalog = deepcopy(saved_sessions)
        child = Host(lambda message: {"sessions": catalog, "nextCursor": None})
        built.append(child)
        return HistoryConnection(executable, start=lambda ignored: child, initialize=False)
    provider = MuseProvider(connection=ManagedMuseConnection("fake", factory=factory))
    provider.connection.CATALOG_SECONDS = 0  # a build that doesn't say it lists new chats itself
    try:
        assert provider.collect().sessions == []
        saved_sessions.append(session())
        assert len(provider.collect().sessions) == 1
        assert len(built) == 2 and built[0].closed and not built[1].closed
    finally:
        provider.close()
    assert built[-1].closed


def test_catalog_refresh_waits_for_active_read_instead_of_interrupting_it(host):
    host.answer = lambda message: None
    managed = ManagedMuseConnection("fake", factory=lambda exe:
        HistoryConnection(exe, start=lambda ignored: host, initialize=False))
    managed.CATALOG_SECONDS = 0  # an older build: it is restarted
    results, errors = [], []
    refreshed = threading.Event()
    def read():
        try:
            results.append(managed.request("session/read", {}))
        except Exception as error:
            errors.append(error)
    def refresh():
        try:
            managed.refresh_catalog()
        except Exception as error:
            errors.append(error)
        finally:
            refreshed.set()
    reader = threading.Thread(target=read)
    reader.start()
    deadline = time.monotonic() + 2
    while len(host.messages) < 3 and time.monotonic() < deadline:
        time.sleep(.001)
    worker = threading.Thread(target=refresh)
    worker.start()
    try:
        assert not refreshed.wait(.05) and not host.closed
    finally:
        host.stdout.lines.put(b'{"jsonrpc":"2.0","id":2,"result":{}}\n')
        reader.join(2)
        worker.join(2)
        managed.close()
    assert results == [{}] and not errors and refreshed.is_set()
    assert not reader.is_alive() and not worker.is_alive() and host.closed


def test_close_interrupts_active_read_and_queued_catalog_refresh(host):
    host.answer = lambda message: None
    managed = ManagedMuseConnection("fake", factory=lambda exe:
        HistoryConnection(exe, start=lambda ignored: host, initialize=False))
    managed.CATALOG_SECONDS = 0  # an older build: it is restarted
    errors = []
    def run(action):
        try:
            action()
        except MuseHistoryError as error:
            errors.append(error)
    reader = threading.Thread(target=lambda: run(lambda: managed.request("session/read", {})))
    reader.start()
    deadline = time.monotonic() + 2
    while len(host.messages) < 3 and time.monotonic() < deadline:
        time.sleep(.001)
    refresh = threading.Thread(target=lambda: run(managed.refresh_catalog))
    refresh.start()
    managed.close()
    reader.join(2)
    refresh.join(2)
    assert not reader.is_alive() and not refresh.is_alive()
    assert len(errors) == 2 and host.closed


def test_history_provider_through_real_synthetic_subprocess_pipes(host, tmp_path):
    import subprocess
    import sys
    from test_muse_provider import history, item, session, NATIVE_ID
    from thechatplace.providers.muse import MuseProvider

    result = history([item("userMessage", "u", text="Synthetic question"),
                      item("agentMessage", "a", text="Synthetic answer")])
    script = tmp_path / "synthetic_muse.py"
    script.write_text(
        "import json,sys\n"
        f"handshake={HANDSHAKE!r}\n"
        f"catalog={{'sessions': [{session()!r}], 'nextCursor': None}}\n"
        f"history={result!r}\n"
        "initialized=False\n"
        "for line in sys.stdin:\n"
        " request=json.loads(line)\n"
        " method=request['method']\n"
        " if method=='initialized':\n"
        "  initialized=True\n"
        "  continue\n"
        " if method=='initialize': result=handshake\n"
        " elif initialized and method=='session/list': result=catalog\n"
        " elif initialized and method=='session/read': result=history\n"
        " else: raise RuntimeError('unapproved method')\n"
        " print(json.dumps({'jsonrpc':'2.0','id':request['id'],'result':result}),flush=True)\n",
        encoding="utf-8")
    process = subprocess.Popen([sys.executable, str(script)], stdin=subprocess.PIPE,
                               stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
    class Owner:
        stdin, stdout = process.stdin, process.stdout
        def close(self):
            process.kill()
            process.wait(timeout=3)
            self.stdin.close()
            self.stdout.close()
    try:
        with HistoryConnection("synthetic", start=lambda exe: Owner()) as connection:
            provider = MuseProvider(connection=connection)
            info = provider.collect().sessions[0]
            assert info.identity == ("muse", NATIVE_ID)
            assert provider.last_reply(info) == "Synthetic answer"
        assert process.poll() is not None
    finally:
        if process.poll() is None:
            process.kill()
            process.wait(timeout=3)


class _Later:
    """Answers chosen requests after a delay, as a slow Muse Code would, on
    timers a test cancels when it ends (#701)."""

    def __init__(self, host, delays, result=None):
        self.host, self.delays, self.result, self.timers = host, delays, result or {}, []
        host.answer = self.answer

    def answer(self, message):
        line = json.dumps({"jsonrpc": "2.0", "id": message["id"],
                           "result": self.result}).encode() + b"\n"
        delay = self.delays.get(message["method"], 0)
        if not delay:
            return line
        timer = threading.Timer(delay, self.host.stdout.lines.put, (line,))
        timer.daemon = True
        self.timers.append(timer)
        timer.start()

    def stop(self):
        for timer in self.timers:
            timer.cancel()
            timer.join(1)


def test_opening_a_chat_may_take_longer_than_other_requests(host):
    # Installed 1.4.25 took 18 to 19 seconds to resume a 17-turn chat, over
    # the 15-second limit (#701).
    later = _Later(host, {"session/resume": .3}, {"session": {}})
    try:
        with ExecutionConnection("fake", start=lambda exe: host, timeout=.1,
                                 slow_requests={"session/resume": 2.}) as connection:
            assert connection.request("session/resume", {}) == {"session": {}}
    finally:
        later.stop()


def test_listing_chats_may_take_longer_than_other_requests(host):
    """The first chat list from Muse Code 1.4.28, just after it updated
    itself, took 28 seconds; every one after took 0.1 (#701). With the usual
    limit, discovery failed until whatever Muse Code was doing finished."""
    later = _Later(host, {"session/list": .3}, {"sessions": [], "nextCursor": None})
    try:
        slow = {"session/list": HistoryConnection.SLOW_REQUESTS["session/list"] / 30}
        with HistoryConnection("fake", start=lambda exe: host, timeout=.1,
                               slow_requests=slow) as connection:
            assert connection.request("session/list", {}) == {"sessions": [], "nextCursor": None}
    finally:
        later.stop()


def test_a_request_answered_late_is_given_up_on_not_the_host(host):
    """The host went on answering others, so only the slow request fails;
    its late answer is ignored and every chat's turn carries on (#701).
    Waits fivefold from tenths of a second, for a loaded machine: a read not
    answered in a tenth closed the host on macOS (2026-12-19)."""
    later = _Later(host, {"session/resume": 2.})
    try:
        with ExecutionConnection("fake", start=lambda exe: host, timeout=.5,
                                 slow_requests={}) as connection:
            errors = []
            slow = threading.Thread(target=lambda: errors.append(
                pytest.raises(MuseRequestTimeout, connection.request, "session/resume", {})))
            slow.start()
            for _ in range(3):  # answered meanwhile: the host is alive
                connection.request("session/read", {})
                time.sleep(.03)
            slow.join(10)
            assert errors and not connection.closed
            time.sleep(2.5)  # the late answer arrives, and is ignored
            assert connection.request("session/read", {}) == {} and not connection.closed
    finally:
        later.stop()


def test_a_host_that_says_nothing_is_closed_as_before(host):
    host.answer = lambda message: None
    with pytest.raises(MuseHistoryError, match="timed out") as error:
        with ExecutionConnection("fake", start=lambda exe: host, timeout=.05,
                                 slow_requests={}) as connection:
            connection.request("session/resume", {})
    assert not isinstance(error.value, MuseRequestTimeout) and host.closed


def test_requests_go_side_by_side_on_one_host(host):
    """One chat opening doesn't hold up another's poll: Muse Code answers
    both at once (installed 1.4.25, #701). The open takes 2.5 seconds and
    the poll must finish in 1.5, room for a loaded machine that still shows
    the poll didn't wait for it."""
    later = _Later(host, {"session/resume": 2.5}, {"session": {}})
    try:
        with ExecutionConnection("fake", start=lambda exe: host, timeout=5.) as connection:
            slow = threading.Thread(target=lambda: connection.request("session/resume", {}))
            slow.start()
            time.sleep(.05)
            start = time.monotonic()
            connection.request("session/read", {})
            assert time.monotonic() - start < 1.5 and slow.is_alive()
            slow.join(10)
    finally:
        later.stop()


def test_managed_requests_go_side_by_side_and_a_catalog_refresh_waits_for_them(host):
    # Room for a loaded machine, as the test above: a 2.5-second open, a
    # poll done within 1.5.
    later = _Later(host, {"session/resume": 2.5}, {"session": {}})
    managed = ManagedMuseExecution("fake", factory=lambda exe: ExecutionConnection(
        exe, start=lambda ignored: host, initialize=False))
    managed.CATALOG_SECONDS = 0  # an older build: it is restarted
    try:
        managed.request("session/read", {})  # starts the host
        slow = threading.Thread(target=lambda: managed.request("session/resume", {}))
        slow.start()
        time.sleep(.05)
        start = time.monotonic()
        managed.request("session/read", {})
        assert time.monotonic() - start < 1.5
        refreshed = threading.Event()
        threading.Thread(target=lambda: (managed.refresh_catalog(), refreshed.set())).start()
        assert not refreshed.wait(.1)  # the resume is still going
        slow.join(10)
        assert refreshed.wait(10)
    finally:
        later.stop()
        managed.close()


def test_reading_and_opening_have_their_own_limits():
    assert HistoryConnection.SLOW_REQUESTS == {"session/list": 60., "session/read": 60., "log/page": 60.}
    for method in ("session/resume", "session/fork", "session/sideChat", "session/start",
                   "session/list", "session/read", "log/page"):
        assert ExecutionConnection.SLOW_REQUESTS[method] > 15


def test_an_answer_that_comes_as_the_wait_runs_out_is_used(host, monkeypatch):
    """Answered in the instant the wait ended: the answer is there, so it's
    the result, and nothing is left owed (#701)."""
    from types import SimpleNamespace
    from thechatplace.providers import muse_connection

    class JustLate(threading.Event):
        def wait(self, timeout=None):
            super().wait(2)
            return False  # as if the deadline passed a moment before

    monkeypatch.setattr(muse_connection, "_Pending", lambda: SimpleNamespace(
        ready=JustLate(), result=None, error_code=None, answers_at_send=None))
    host.answer = lambda message: {"done": True}
    with ExecutionConnection("fake", start=lambda exe: host, timeout=.05) as connection:
        assert connection.request("session/read", {}) == {"done": True}
        assert connection._abandoned == {} and not connection.closed


def test_notifications_alone_dont_keep_a_stuck_host_open(host):
    """A host whose requests are stuck but which still sends notifications
    is closed: only answers show it's answering (#701)."""
    def answer(message):
        return json.dumps({"jsonrpc": "2.0", "method": "item/started",
                           "params": {"sessionId": "synthetic"}}).encode() + b"\n"
    host.answer = answer
    with pytest.raises(MuseHistoryError, match="timed out") as error:
        with ExecutionConnection("fake", start=lambda exe: host, timeout=.1,
                                 slow_requests={}) as connection:
            connection.request("session/read", {})
    assert not isinstance(error.value, MuseRequestTimeout) and host.closed


def test_requests_given_up_on_are_forgotten_after_a_while(host, monkeypatch):
    """A late answer that never comes doesn't count against the host for
    good: without this, the 64th slow request would close it (#701)."""
    from thechatplace.providers import muse_connection
    monkeypatch.setattr(muse_connection, "MAX_ABANDONED", 1)
    monkeypatch.setattr(muse_connection, "ABANDONED_SECONDS", 0.)
    later = _Later(host, {"session/resume": 30})  # never answered in time
    try:
        # Half a second a request, room for a loaded machine (2026-12-19).
        with ExecutionConnection("fake", start=lambda exe: host, timeout=.5,
                                 slow_requests={}) as connection:
            for _ in range(2):
                errors = []
                slow = threading.Thread(target=lambda: errors.append(
                    pytest.raises(MuseRequestTimeout, connection.request, "session/resume", {})))
                slow.start()
                for _ in range(3):  # answered meanwhile: the host is alive
                    connection.request("session/read", {})
                    time.sleep(.03)
                slow.join(10)
                assert errors and not connection.closed
    finally:
        later.stop()


def test_a_new_chat_is_waited_for_while_muse_code_answers_others(host):
    """Given up on, Muse Code would still make the chat, never recorded as
    the app's own: so it's waited for while the host answers others (#701)."""
    # The new chat answers well past every other request's limit; the others
    # have a whole second, so a slow CI runner's pause doesn't time one out
    # (macOS, 2026-12-17).
    later = _Later(host, {"session/start": 2.5}, {"session": {}})
    try:
        with ExecutionConnection("fake", start=lambda exe: host, timeout=1.,
                                 slow_requests={}) as connection:
            got = []
            maker = threading.Thread(target=lambda: got.append(connection.request("session/start", {})))
            maker.start()
            while maker.is_alive():
                connection.request("session/read", {})  # answered meanwhile
                time.sleep(.03)
            assert got == [{"session": {}}] and not connection.closed
    finally:
        later.stop()


def test_a_late_answer_after_its_request_is_forgotten_is_still_ignored(host, monkeypatch):
    """A request given up on is forgotten after a while (when another runs
    out of time); its answer coming even later is still ignored, not taken
    for a broken host that ends every chat's turn (#701)."""
    from thechatplace.providers import muse_connection
    monkeypatch.setattr(muse_connection, "ABANDONED_SECONDS", 0.)
    # Fivefold from tenths of a second, room for a loaded machine
    # (2026-12-19): half a second a request, the resume answered at 3.
    later = _Later(host, {"session/resume": 3., "session/fork": 30})
    try:
        with ExecutionConnection("fake", start=lambda exe: host, timeout=.5,
                                 slow_requests={}) as connection:
            def give_up_on(method):
                errors = []
                slow = threading.Thread(target=lambda: errors.append(pytest.raises(
                    MuseRequestTimeout, connection.request, method, {})))
                slow.start()
                while slow.is_alive():
                    connection.request("session/read", {})  # answered meanwhile
                    time.sleep(.03)
                assert errors
            give_up_on("session/resume")
            # Another one runs out of time: the first is forgotten then.
            connection.PATIENT_REQUESTS = frozenset()
            give_up_on("session/fork")
            time.sleep(3.)  # the forgotten resume's answer comes
            assert connection.request("session/read", {}) == {} and not connection.closed
    finally:
        later.stop()


def test_a_status_read_keeps_the_usual_limit(host):
    with ExecutionConnection("fake", start=lambda exe: host, timeout=15.) as connection:
        assert connection._limit("session/read", {"excludeItems": True}) == 15.
        assert connection._limit("session/read", {"excludeItems": False}) == 60.
        assert connection._limit("session/resume", {}) == 120.


def test_a_new_chat_isnt_waited_for_forever(host, monkeypatch):
    """However busy the host is answering others, a request that makes
    something is given up on after PATIENT_SECONDS (#701). Its waits leave
    room for a loaded machine: a tenth of a second per request failed once
    in the macOS build's run, where a routine read took longer and the
    connection gave up on the host (2026-12-19). Same proportions, so the
    same is tested: each request's own limit well under the patient wait,
    and the host answering the others all along."""
    from thechatplace.providers import muse_connection
    monkeypatch.setattr(muse_connection, "PATIENT_SECONDS", 1.5)
    later = _Later(host, {"session/start": 30})
    try:
        with ExecutionConnection("fake", start=lambda exe: host, timeout=.5,
                                 slow_requests={}) as connection:
            errors = []
            maker = threading.Thread(target=lambda: errors.append(pytest.raises(
                MuseRequestTimeout, connection.request, "session/start", {})))
            maker.start()
            started = time.monotonic()
            while maker.is_alive() and time.monotonic() - started < 15:
                connection.request("session/read", {})  # answered meanwhile
                time.sleep(.03)
            assert errors and not connection.closed
    finally:
        later.stop()


def test_the_last_short_round_of_a_patient_wait_isnt_judged_on_its_own(host, monkeypatch):
    """A new chat is waited for in rounds, each needing an answer to some
    other request. Near the deadline the last round can be a few
    milliseconds (a wait on Windows can wake a millisecond early), and no
    answer comes in a sliver, so a host that answered all along was called
    stuck and closed: CI's pytest (Windows) on 2026-12-09 (#701). The last
    short round is judged together with the full one before it."""
    from types import SimpleNamespace
    from thechatplace.providers import muse_connection
    monkeypatch.setattr(muse_connection, "PATIENT_SECONDS", .3)
    host.answer = lambda message: None  # the new chat is never made in time
    clock = [100.]
    with ExecutionConnection("fake", start=lambda exe: host, timeout=.1,
                             slow_requests={}) as connection:
        made = []

        class Early(threading.Event):
            def wait(self, timeout=None):
                until = time.time() + 2
                while made[-1].answers_at_send is None and time.time() < until:
                    time.sleep(.005)  # wait for the request to be written
                clock[0] += timeout * .98  # woken a little early
                if timeout >= .05:  # a full round: the host answered others
                    with connection._lock:
                        connection._answers += 1
                return False

        def pending():
            made.append(SimpleNamespace(ready=Early(), result=None, error_code=None,
                                        answers_at_send=None))
            return made[-1]

        monkeypatch.setattr(muse_connection, "_Pending", pending)
        monkeypatch.setattr(muse_connection.time, "monotonic", lambda: clock[0])
        with pytest.raises(MuseRequestTimeout):
            connection.request("session/start", {})
        assert not connection.closed


def test_a_second_answer_to_one_already_answered_still_means_a_broken_host(host):
    def answer(message):
        line = json.dumps({"jsonrpc": "2.0", "id": message["id"], "result": {}}).encode() + b"\n"
        # The same answer again, once the request is done with.
        timer = threading.Timer(.05, host.stdout.lines.put, (line,))
        timer.daemon = True
        timer.start()
        return line
    host.answer = answer
    with pytest.raises(MuseHistoryError):
        with ExecutionConnection("fake", start=lambda exe: host, timeout=.5) as connection:
            connection.request("session/read", {})
            # Until the duplicate has come and been read, not a fixed 0.1
            # seconds: on a loaded macOS runner the timer fired later than
            # that, and the next read went through (CI, 2026-12-09, #701).
            until = time.monotonic() + 2
            while not connection.closed and time.monotonic() < until:
                time.sleep(.01)
            connection.request("session/read", {})


def test_a_request_may_have_its_own_limit(host):
    later = _Later(host, {"session/read": .3})
    try:
        with ExecutionConnection("fake", start=lambda exe: host, timeout=.1,
                                 slow_requests={}) as connection:
            assert connection.request("session/read", {"excludeItems": True}, limit=2.) == {}
    finally:
        later.stop()


def test_a_new_chat_is_given_up_on_at_the_deadline_not_a_round_later(host, monkeypatch):
    """The last wait is cut to the time left: a 10-minute deadline doesn't
    become 12 (#701). Scaled up fivefold from tenths of a second, as its
    sister test was, to leave room for a loaded machine (2026-12-19): still
    given up on at the deadline, well before a 5-second round would end."""
    from thechatplace.providers import muse_connection
    monkeypatch.setattr(muse_connection, "PATIENT_SECONDS", 1.5)
    later = _Later(host, {"session/start": 30})
    try:
        with ExecutionConnection("fake", start=lambda exe: host, timeout=.5,
                                 slow_requests={"session/start": 5.}) as connection:
            errors = []
            started = time.monotonic()
            maker = threading.Thread(target=lambda: errors.append(pytest.raises(
                MuseRequestTimeout, connection.request, "session/start", {})))
            maker.start()
            while maker.is_alive() and time.monotonic() - started < 15:
                connection.request("session/read", {})  # answered meanwhile
                time.sleep(.03)
            assert errors and time.monotonic() - started < 4
    finally:
        later.stop()


def test_a_request_too_large_to_send_leaves_muse_code_running(host):
    """Refused before it's written: nothing reached Muse Code, so it isn't
    closed, and the caller can tell nothing went (#701)."""
    from thechatplace.providers.muse_connection import MuseRequestTooLarge
    host.answer = lambda message: {}
    with ExecutionConnection("fake", start=lambda exe: host, frame_limit=2048) as connection:
        with pytest.raises(MuseRequestTooLarge):
            connection.request("turn/start", {"input": [{"type": "text", "text": "x" * 4096}]})
        assert not connection.closed and not host.closed
        assert connection.request("session/read", {}) == {}


def test_a_request_on_a_closed_connection_says_it_wasnt_sent(host):
    from thechatplace.providers.muse_connection import MuseRequestNotSent, MuseRequestTooLarge
    connection = ExecutionConnection("fake", start=lambda exe: host)
    connection.close()
    with pytest.raises(MuseRequestNotSent):
        connection.request("session/read", {})
    assert issubclass(MuseRequestTooLarge, MuseRequestNotSent)  # refused before it's written too


def test_a_closed_connection_says_its_own_reason_to_a_read(host):
    """Not "nothing was sent" for a read: the connection's own words, such
    as its installation hint (#701)."""
    from thechatplace.providers.muse_connection import MuseRequestNotSent
    connection = ExecutionConnection("fake", start=lambda exe: host)
    connection._fail()
    with pytest.raises(MuseRequestNotSent) as error:
        connection.request("session/read", {})
    assert "Check its installation" in str(error.value) and "nothing was sent" not in str(error.value)
    connection.close()


# -- the attachment review, eighth round (#701) ---------------------------------------------

def test_a_host_that_cant_start_is_not_sent_in_its_own_words():
    """Nothing was written when the host couldn't start: a refusal, in the
    connection's own words (#701)."""
    from thechatplace.providers.muse_connection import MuseRequestNotSent

    def broken(exe):
        raise OSError("no host")
    managed = ManagedMuseExecution("fake", factory=broken)
    with pytest.raises(MuseRequestNotSent) as error:
        managed.request("session/read", {})
    assert "Check its installation" in str(error.value)
    managed.close()
    with pytest.raises(MuseRequestNotSent):
        managed.request("session/read", {})


def test_a_connection_not_yet_started_refuses_as_not_sent(host):
    from thechatplace.providers.muse_connection import MuseRequestNotSent
    connection = ExecutionConnection("fake", initialize=False, start=lambda exe: host)
    with pytest.raises(MuseRequestNotSent):
        connection.request("session/read", {})
    connection.close()



def test_a_request_the_connection_cant_make_is_misrouted_not_unreachable(host):
    from thechatplace.providers.muse_connection import MuseRequestMisrouted
    connection = ExecutionConnection("fake", initialize=False, start=lambda exe: host)
    with pytest.raises(MuseRequestMisrouted):
        connection.request("not/a/method", {})
    connection.close()



# -- keeping the history host running (#701 point 3) ---------------------------------------


class _Versioned:
    """A history host that says which Muse Code it is, as initialize reads it.
    ``hold``: an Event initialize waits on, as a host still starting."""

    def __init__(self, version, hold=None):
        from thechatplace.providers.muse_connection import lists_new_chats
        self.server_version, self.closed, self.hold = version or "", False, hold
        self.lists_new_chats = lists_new_chats(version)

    def initialize(self):
        if self.hold is not None:
            self.hold.wait(5)

    def request(self, method, params, *, limit=None):
        return {"sessions": [], "nextCursor": None}

    def close(self):
        self.closed = True


@pytest.mark.parametrize("version,lists", [
    ("1.4.28", True), ("1.5.0", True), ("2.0", True), ("1.5", True), ("10.0.1.2", True),
    ("1.4.27", False), ("1.4.20", False), ("1.4", False),
    # Only a plain version number, as MuseUnsupportedBuild has it: Python's
    # \d matches other scripts' digits, and a pre-release isn't the release.
    ("１.４.２８", False), ("1.4.28-rc0", False), ("build 1.4.28", False),
    ("9" * 5000, False), ("", False), (None, False), (128, False),
])
def test_which_muse_code_lists_new_chats_itself(version, lists):
    from thechatplace.providers.muse_connection import lists_new_chats
    assert lists_new_chats(version) is lists


def test_the_handshake_says_whether_the_host_lists_new_chats(host, monkeypatch):
    monkeypatch.setitem(HANDSHAKE, "serverInfo", {"name": "muse", "version": "1.4.28"})
    connection = HistoryConnection("fake", start=lambda exe: host)
    try:
        assert connection.server_version == "1.4.28" and connection.lists_new_chats
    finally:
        connection.close()


def test_a_host_not_yet_started_lists_no_new_chats():
    connection = HistoryConnection("fake", start=lambda exe: Host(lambda message: {}), initialize=False)
    try:
        assert connection.server_version == "" and connection.lists_new_chats is False
    finally:
        connection.close()


def _managed(built, version, clock, hold=None):
    managed = ManagedMuseConnection("fake", factory=lambda exe: built.append(_Versioned(version, hold)) or built[-1])
    managed._clock = lambda: clock[0]
    return managed


@pytest.mark.parametrize("version", ["1.4.28", "1.5.0", "2.0"])
def test_a_muse_code_that_lists_new_chats_itself_is_kept_running(version):
    """From 1.4.28, a running host lists a chat another process made (checked
    on 1.4.28 and 1.5.0, 2026-12-19): restarting it on every pass only cost a
    slow first list each time. F5 doesn't restart it either."""
    built, clock = [], [1000.0]
    managed = _managed(built, version, clock)
    try:
        managed.request("session/list", {})
        clock[0] += ManagedMuseConnection.CATALOG_SECONDS * 10
        managed.ask_for_new_chats()
        for _ in range(3):
            managed.refresh_catalog()
            managed.request("session/list", {})
        assert len(built) == 1 and not built[0].closed
    finally:
        managed.close()


@pytest.mark.parametrize("version", ["1.4.20", "1.4.25", "", None, "unknown"])
def test_an_older_muse_code_is_restarted_at_most_every_few_minutes(version):
    """1.4.20 kept the chats it started with until restarted; an older or
    unnamed build is still refreshed, but only once in a while, not on every
    pass."""
    built, clock = [], [1000.0]
    managed = _managed(built, version, clock)
    try:
        managed.request("session/list", {})
        managed.refresh_catalog()
        managed.request("session/list", {})
        assert len(built) == 1  # it has only just started: nothing to catch up on
        clock[0] += ManagedMuseConnection.CATALOG_SECONDS + 1
        managed.refresh_catalog()
        managed.request("session/list", {})
        assert len(built) == 2 and built[0].closed
        managed.refresh_catalog()
        managed.request("session/list", {})
        assert len(built) == 2  # not again so soon
    finally:
        managed.close()


def test_f5_restarts_an_older_muse_code_at_once():
    """Asked for (F5), an older build lists a chat made in Muse Code itself
    straight away, not up to five minutes later, and only once."""
    built, clock = [], [1000.0]
    managed = _managed(built, "1.4.25", clock)
    try:
        managed.request("session/list", {})
        managed.ask_for_new_chats()
        managed.refresh_catalog()
        managed.request("session/list", {})
        assert len(built) == 2 and built[0].closed
        managed.refresh_catalog()
        managed.request("session/list", {})
        assert len(built) == 2  # the ask was used up
    finally:
        managed.close()


def test_a_host_still_starting_is_never_taken_for_an_old_one():
    """The first host of an older build fails after a long run and another
    is started: a pass while that one is still starting must not close it
    as though it had run five minutes."""
    built, clock = [], [1000.0]
    hold = threading.Event()
    managed = _managed(built, "1.4.25", clock)
    try:
        managed.request("session/list", {})
        clock[0] += ManagedMuseConnection.CATALOG_SECONDS * 2
        built[0].closed = True  # the old host failed
        managed._factory = lambda exe: built.append(_Versioned("1.4.25", hold)) or built[-1]
        starting = threading.Thread(target=lambda: managed.request("session/list", {}))
        starting.start()
        deadline = time.monotonic() + 2
        while len(built) < 2 and time.monotonic() < deadline:
            time.sleep(.005)
        refresh = threading.Thread(target=managed.refresh_catalog)
        refresh.start()
        time.sleep(.05)
        hold.set()
        starting.join(2)
        refresh.join(2)
        managed.request("session/list", {})
        assert len(built) == 2 and not built[1].closed
    finally:
        hold.set()
        managed.close()


def test_the_choice_to_restart_is_made_after_waiting_for_reads():
    """A pass that has to wait for a read is decided after the wait: a host
    started meanwhile isn't the old one it meant to restart."""
    built, clock = [], [1000.0]
    managed = _managed(built, "1.4.25", clock)
    try:
        managed.request("session/list", {})
        clock[0] += ManagedMuseConnection.CATALOG_SECONDS + 1
        with managed._condition:
            managed._active += 1  # a read under way
        refresh = threading.Thread(target=managed.refresh_catalog)
        refresh.start()
        time.sleep(.05)
        with managed._condition:
            managed._started = clock[0]  # a new host started meanwhile
            managed._active -= 1
            managed._condition.notify_all()
        refresh.join(2)
        assert not built[0].closed  # decided after the wait: not due
    finally:
        managed.close()
