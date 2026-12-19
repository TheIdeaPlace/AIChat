"""A Muse Code build the app hasn't checked (#701 review, point 7).

Muse Code updates itself, and a build the app didn't know turned Muse Code
off altogether, reading old chats included, until The Chat Place had a new
release. Now an unknown build (an unknown pair of fingerprints on schema
version 1) is read-only: its chats are read, Stop and answering requests
still work, and anything that would start or change work is refused before
it's sent, with a warning said once. A different schema version is still
refused outright. compatibilityEpoch isn't used: 1.5.0 raised it from 0 to 1
and still works. Synthetic host only.
"""
import pytest

import test_muse_account
from test_muse_account import Host
from test_muse_aside import host  # noqa: F401 - fixture
from test_muse_execution import owned  # noqa: F401 - fixture
from thechatplace.providers import muse_connection
from thechatplace.providers.muse_connection import (
    ExecutionConnection, HistoryConnection, ManagedMuseConnection, MuseReadOnlyBuild,
    MuseRequestNotSent, MuseUnsupportedBuild, SCHEMA_FINGERPRINT, EXPERIMENTAL_FINGERPRINT,
)

UNKNOWN = ("sha256:" + "1" * 64, "sha256:" + "2" * 64)


@pytest.fixture
def unknown(monkeypatch):
    """A host saying it's a build the app hasn't checked: Muse Code 1.5.9."""
    monkeypatch.setitem(test_muse_account.HANDSHAKE, "schema", {
        "version": 1, "fingerprint": UNKNOWN[0], "experimentalFingerprint": UNKNOWN[1],
        "compatibilityEpoch": 2})
    monkeypatch.setitem(test_muse_account.HANDSHAKE, "serverInfo", {"name": "muse", "version": "1.5.9"})
    return Host(lambda message: {"ok": True})


@pytest.fixture
def known(monkeypatch):
    monkeypatch.setitem(test_muse_account.HANDSHAKE, "schema", {
        "version": 1, "fingerprint": SCHEMA_FINGERPRINT,
        "experimentalFingerprint": EXPERIMENTAL_FINGERPRINT})
    return Host(lambda message: {"ok": True})


def sent(host):
    return [message["method"] for message in host.messages]


def test_an_unknown_build_opens_for_reading_and_says_it_isnt_checked(unknown):
    with HistoryConnection("fake", start=lambda exe: unknown) as connection:
        assert connection.verified is False and connection.server_version == "1.5.9"
        assert connection.request("session/read", {"sessionId": "synthetic"}) == {"ok": True}


def test_a_known_build_is_verified(known):
    with HistoryConnection("fake", start=lambda exe: known) as connection:
        assert connection.verified is True


def test_a_different_schema_version_is_still_refused(unknown, monkeypatch):
    monkeypatch.setitem(test_muse_account.HANDSHAKE["schema"], "version", 2)
    with pytest.raises(MuseUnsupportedBuild):
        HistoryConnection("fake", start=lambda exe: unknown)


@pytest.mark.parametrize("method", sorted(muse_connection.UNVERIFIED_REFUSED))
def test_an_unknown_build_refuses_what_would_start_or_change_work(unknown, method):
    with ExecutionConnection("fake", start=lambda exe: unknown) as connection:
        with pytest.raises(MuseReadOnlyBuild) as refused:
            connection.request(method, {"sessionId": "synthetic"})
        assert method not in sent(unknown)  # refused before it was written
        assert isinstance(refused.value, MuseRequestNotSent)
        text = str(refused.value)
        assert "Muse Code 1.5.9" in text and "read-only" in text
        assert "Stop" in text and "Help, Check for Updates" in text


def test_the_refused_list_covers_starting_and_changing_work():
    assert {"turn/start", "turn/steer", "session/start", "session/fork", "session/sideChat",
            "session/compact", "session/setModel", "session/setReasoningEffort",
            "session/setPermissionProfile", "session/setApprovalMode"} <= muse_connection.UNVERIFIED_REFUSED


@pytest.mark.parametrize("method", ["turn/cancel", "turn/interrupt", "approval/decide",
                                    "userInput/answer", "userInput/cancel", "session/read",
                                    "approval/listPending", "session/resume", "account/read",
                                    "task/stop"])
def test_stop_answers_and_reading_still_work_on_an_unknown_build(unknown, method):
    with ExecutionConnection("fake", start=lambda exe: unknown) as connection:
        assert connection.request(method, {"sessionId": "synthetic"}) == {"ok": True}
        assert method in sent(unknown)


def test_a_known_build_sends(known):
    with ExecutionConnection("fake", start=lambda exe: known) as connection:
        assert connection.request("turn/start", {"sessionId": "synthetic"}) == {"ok": True}


def test_the_managed_connection_says_whether_its_host_is_checked(unknown):
    managed = ManagedMuseConnection(
        "fake", factory=lambda exe: HistoryConnection(exe, start=lambda ignored: unknown,
                                                      initialize=False))
    try:
        assert managed.verified is True  # nothing started yet: nothing to warn of
        managed.request("session/read", {"sessionId": "synthetic"})
        assert managed.verified is False and managed.server_version == "1.5.9"
    finally:
        managed.close()


def test_the_warning_names_the_build_and_says_what_still_works():
    text = muse_connection.unverified_notice("1.5.9")
    assert "Muse Code 1.5.9" in text and "read" in text
    assert "Stop" in text and "Help, Check for Updates" in text
    # An odd version isn't repeated.
    assert "Muse Code build" in muse_connection.unverified_notice("1.5.9-beta<b>")


def test_changing_the_permission_mode_says_the_build_is_read_only(owned):
    """Not "didn't confirm the permission change": nothing was sent, and
    the chat's permissions are as they were. (A guard: the request is made
    outside the check of Muse Code's reply, so this held already.)"""
    from test_muse_execution import record
    own = record(owned)
    owned.execution.error = ("session/setPermissionProfile", MuseReadOnlyBuild("1.5.9"))
    with pytest.raises(MuseReadOnlyBuild) as refused:
        owned.set_mode(own, ":read-only")
    assert str(refused.value) == str(MuseReadOnlyBuild("1.5.9"))


def test_ask_aside_says_the_build_is_read_only(host):
    """Not "Check its sign-in and connection": neither is wrong."""
    from test_muse_aside import SideHost, ask

    class Unchecked(SideHost):
        """Refuses the side chat as the connection does on such a build."""

        def request(self, method, params, *, limit=None):
            if method == "session/sideChat":
                raise MuseReadOnlyBuild("1.5.9")
            return super().request(method, params, limit=limit)
    host.execution = Unchecked()
    _runner, events, sides, _messages = ask(host)
    assert events[-1] == ("failed", str(MuseReadOnlyBuild("1.5.9")))
    assert sides == []


def test_discovery_carries_the_warning_once_reading_works(unknown):
    """Muse Code's list says it, through discovery's merge, for the window
    to say once."""
    from thechatplace.providers.discovery import DiscoveryRegistry
    from thechatplace.providers.muse import MuseProvider

    class Listing:
        verified, server_version = False, "1.5.9"

        def request(self, method, params, *, limit=None):
            return {"sessions": [], "nextCursor": None}
    provider = MuseProvider(Listing())
    snapshot = provider.collect()
    assert snapshot.provider_notices == {"muse": muse_connection.unverified_notice("1.5.9")}
    Listing.verified = True
    assert provider.collect().provider_notices == {}
