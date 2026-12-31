"""A Muse Code build the app hasn't checked, and one it blocks (#701 review,
point 7).

Muse Code updates itself, often. A build the app didn't know first turned
Muse Code off altogether, then made its chats read-only, until The Chat Place
had a new release: much of the time, for the preview. Now an unknown build (an
unknown pair of fingerprints on schema version 1) works as a checked one does,
with a warning said once, as Claude, Codex and Copilot do; what protects you
(the billing check before each send, a refused send giving its text back,
Stop and answers) doesn't depend on the version. Only a version known to be
harmful (BLOCKED_BUILDS) refuses what would start or change work, before it's
sent, saying why. A different schema version is still refused outright.
compatibilityEpoch isn't used: 1.5.0 and 1.5.1 raised it and still work.
Synthetic host only.
"""
import pytest

import test_muse_account
from test_muse_account import Host
from test_muse_aside import host  # noqa: F401 - fixture
from test_muse_execution import owned  # noqa: F401 - fixture
from thechatplace.providers import muse_connection
from thechatplace.providers.muse_connection import (
    ExecutionConnection, HistoryConnection, ManagedMuseConnection, ManagedMuseExecution,
    MuseRequestNotSent, MuseUnsupportedBuild, SCHEMA_FINGERPRINT, EXPERIMENTAL_FINGERPRINT,
)

UNKNOWN = ("sha256:" + "1" * 64, "sha256:" + "2" * 64)
#: What starts or changes work: refused on a blocked build, sent on any other.
STARTS_OR_CHANGES_WORK = ("turn/start", "turn/steer", "session/start", "session/fork",
                          "session/sideChat", "session/compact", "session/setModel",
                          "session/setReasoningEffort", "session/setPermissionProfile",
                          "session/setApprovalMode")
STOP_ANSWERS_AND_READING = ("turn/cancel", "turn/interrupt", "approval/decide", "userInput/answer",
                            "userInput/cancel", "session/read", "approval/listPending",
                            "session/resume", "account/read", "task/stop")
WHY = "it loses a chat's history when it's compacted (a made-up reason)."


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


@pytest.fixture
def blocked(unknown, monkeypatch):
    """Muse Code 1.5.9, now on the block list."""
    monkeypatch.setattr(muse_connection, "BLOCKED_BUILDS", {"1.5.9": WHY})
    return unknown


def sent(host):
    return [message["method"] for message in host.messages]


def test_an_unknown_build_opens_and_says_it_isnt_checked(unknown):
    with HistoryConnection("fake", start=lambda exe: unknown) as connection:
        assert connection.verified is False and connection.server_version == "1.5.9"
        assert connection.blocked == ""
        assert connection.request("session/read", {"sessionId": "synthetic"}) == {"ok": True}


def test_a_known_build_is_verified(known):
    with HistoryConnection("fake", start=lambda exe: known) as connection:
        assert connection.verified is True and connection.blocked == ""


def test_a_different_schema_version_is_still_refused(unknown, monkeypatch):
    monkeypatch.setitem(test_muse_account.HANDSHAKE["schema"], "version", 2)
    with pytest.raises(MuseUnsupportedBuild):
        HistoryConnection("fake", start=lambda exe: unknown)


@pytest.mark.parametrize("method", STARTS_OR_CHANGES_WORK)
def test_an_unknown_build_starts_and_changes_work_as_a_checked_one_does(unknown, method):
    """Point 7 of the review, changed on 2026-12-21: read-only cost more than
    it protected."""
    with ExecutionConnection("fake", start=lambda exe: unknown) as connection:
        assert connection.request(method, {"sessionId": "synthetic"}) == {"ok": True}
    assert method in sent(unknown)


def test_the_warning_says_the_build_isnt_checked_yet_not_that_sending_is_refused():
    text = muse_connection.unverified_notice("1.5.9")
    assert text.startswith("Muse Code 1.5.9 hasn't been checked with this version of The Chat Place yet.")
    for refused in ("read-only", "can't send", "refused"):
        assert refused not in text
    assert "says why" in text and "Help, Check for Updates" in text
    # Chats started outside the app stay read-only here on every version.
    assert "Muse Code chats started here should work as usual" in text
    # An odd version isn't repeated.
    assert "Muse Code build" in muse_connection.unverified_notice("1.5.9-beta<b>")


@pytest.mark.parametrize("method", STARTS_OR_CHANGES_WORK)
def test_a_blocked_build_refuses_what_would_start_or_change_work(blocked, method):
    with ExecutionConnection("fake", start=lambda exe: blocked) as connection:
        assert connection.blocked == WHY
        with pytest.raises(muse_connection.MuseBlockedBuild) as refused:
            connection.request(method, {"sessionId": "synthetic"})
    assert method not in sent(blocked)  # refused before it was written
    assert isinstance(refused.value, MuseRequestNotSent)
    text = str(refused.value)
    assert text.startswith("Muse Code 1.5.9 is known not to work with The Chat Place: " + WHY)
    assert "Nothing was sent" in text and "Stop" in text


@pytest.mark.parametrize("method", STOP_ANSWERS_AND_READING)
def test_stop_answers_and_reading_still_work_on_a_blocked_build(blocked, method):
    with ExecutionConnection("fake", start=lambda exe: blocked) as connection:
        assert connection.request(method, {"sessionId": "synthetic"}) == {"ok": True}
    assert method in sent(blocked)


def test_a_checked_build_can_be_blocked_too(known, monkeypatch):
    """The list goes by the version Muse Code reports, whatever its fingerprints."""
    monkeypatch.setitem(test_muse_account.HANDSHAKE, "serverInfo", {"name": "muse", "version": "1.4.18"})
    monkeypatch.setattr(muse_connection, "BLOCKED_BUILDS", {"1.4.18": WHY})
    with ExecutionConnection("fake", start=lambda exe: known) as connection:
        assert connection.verified is True
        with pytest.raises(muse_connection.MuseBlockedBuild):
            connection.request("turn/start", {"sessionId": "synthetic"})


def test_the_block_list_names_plain_versions_each_with_a_reason():
    for version, why in muse_connection.BLOCKED_BUILDS.items():
        assert muse_connection._PLAIN_VERSION.fullmatch(version)
        assert isinstance(why, str) and why.strip().endswith(".")


def test_the_managed_connection_says_whether_its_host_is_checked_or_blocked(blocked):
    managed = ManagedMuseConnection(
        "fake", factory=lambda exe: HistoryConnection(exe, start=lambda ignored: blocked,
                                                      initialize=False))
    try:
        assert managed.verified is True and managed.blocked == ""  # nothing started yet
        managed.request("session/read", {"sessionId": "synthetic"})
        assert managed.verified is False and managed.server_version == "1.5.9"
        assert managed.blocked == WHY
    finally:
        managed.close()


def test_changing_the_permission_mode_says_the_build_is_blocked(owned):
    """Not "didn't confirm the permission change": nothing was sent, and
    the chat's permissions are as they were."""
    from test_muse_execution import record
    own = record(owned)
    refusal = muse_connection.MuseBlockedBuild("1.5.9", WHY)
    owned.execution.error = ("session/setPermissionProfile", refusal)
    with pytest.raises(muse_connection.MuseBlockedBuild) as refused:
        owned.set_mode(own, ":read-only")
    assert str(refused.value) == str(refusal)


def test_ask_aside_says_the_build_is_blocked(host):
    """Not "Check its sign-in and connection": neither is wrong."""
    from test_muse_aside import SideHost, ask
    refusal = muse_connection.MuseBlockedBuild("1.5.9", WHY)

    class Blocked(SideHost):
        """Refuses the side chat as the connection does on such a build."""

        def request(self, method, params, *, limit=None):
            if method == "session/sideChat":
                raise refusal
            return super().request(method, params, limit=limit)
    host.execution = Blocked()
    _runner, events, sides, _messages = ask(host)
    assert events[-1] == ("failed", str(refusal))
    assert sides == []


def test_a_message_refused_by_a_blocked_build_says_so():
    from thechatplace.providers.muse import _not_sent
    refusal = muse_connection.MuseBlockedBuild("1.5.9", WHY)
    assert _not_sent(refusal) == str(refusal)


class Listing:
    verified, server_version, blocked = False, "1.5.9", ""

    def request(self, method, params, *, limit=None):
        return {"sessions": [], "nextCursor": None}


def test_discovery_carries_the_warning_once_reading_works():
    """Muse Code's list says it, through discovery's merge, for the window
    to say once."""
    from thechatplace.providers.muse import MuseProvider
    listing = Listing()
    provider = MuseProvider(listing)
    assert provider.collect().provider_notices == {"muse": muse_connection.unverified_notice("1.5.9")}
    listing.verified = True
    assert provider.collect().provider_notices == {}


@pytest.mark.parametrize("verified", [False, True])
def test_discovery_says_a_build_is_blocked_rather_than_unchecked(verified):
    from thechatplace.providers.muse import MuseProvider
    listing = Listing()
    listing.verified, listing.blocked = verified, WHY
    notice = MuseProvider(listing).collect().provider_notices["muse"]
    assert notice == muse_connection.blocked_notice("1.5.9", WHY)
    assert notice.startswith("Muse Code 1.5.9 is known not to work with The Chat Place: " + WHY)
    assert "Stop" in notice and "can be read" in notice
    # An update of either lifts it: Muse Code's past it, or the app's list.
    assert notice.endswith("until Muse Code updates past it or The Chat Place is updated "
                           "(Help, Check for Updates).")


def _managed(host):
    """Muse Code's execution process as the app runs it: started by the first
    request, its handshake read before that request is checked."""
    return ManagedMuseExecution("fake", factory=lambda exe: ExecutionConnection(
        exe, initialize=False, start=lambda ignored: host))


def test_the_first_request_to_a_new_host_is_checked_against_the_block_list(blocked):
    """Not let through as the version isn't known yet: the handshake comes
    first, so a chat isn't made by a host that was only just started."""
    managed = _managed(blocked)
    try:
        with pytest.raises(muse_connection.MuseBlockedBuild):
            managed.request("session/start", {"workspaceRoot": "C:\\synthetic"})
    finally:
        managed.close()
    assert "session/start" not in sent(blocked)


def test_new_session_on_a_blocked_build_makes_no_chat_in_muse_code(blocked):
    """The review's third point (#701): a blocked build never makes a chat.
    Starting one is refused before Muse Code is asked, so New Session can't
    leave an empty chat behind."""
    from test_muse_execution import LABELS, REVIEWERS
    from thechatplace.providers.muse import MuseOwnedChats

    def answer(message):
        if message["method"] == "permissionProfile/list":
            return {"profiles": [{"profileId": p, "label": LABELS[p], "reviewerAuthority": REVIEWERS[p],
                                  "available": True} for p in REVIEWERS]}
        return {"ok": True}
    blocked.answer = answer
    chats = MuseOwnedChats(_managed(blocked))
    chats.set_persistence(lambda record: None)
    try:
        with pytest.raises(muse_connection.MuseBlockedBuild) as refused:
            chats.create("C:\\synthetic", "Synthetic chat")
    finally:
        chats.execution.close()
    assert "session/start" not in sent(blocked)
    assert str(refused.value).startswith("Muse Code 1.5.9 is known not to work")
