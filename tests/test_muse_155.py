"""Muse Code 1.5.5, checked (#701).

Muse Code updated itself to 1.5.5 by 2026-12-29. Its protocol was compared
with 1.5.1's, and its paths run natively through the app's own code: history,
a shell approval, Steer, Stop, compacting, Change Model and Effort, Retry,
Branch, Continue Here and a read-only chat. It only adds: what became required
(an approval rule's sandboxEscalation) is in a record the app never reads.
compatibilityEpoch stays 2. Synthetic only.
"""
import pytest

import test_muse_account
from test_muse_account import Host

from test_muse_provider import NATIVE_ID, history, item

from thechatplace.providers import muse_connection
from thechatplace.providers.muse import transcript_from_muse
from thechatplace.transcript import TOOL, USER
from thechatplace.providers.muse_connection import HistoryConnection

FINGERPRINTS_1_5_5 = (
    "sha256:3021e84b1e324a9e5b68e24ad3434460aaee7c2c767f0bfe8fc862901f4b54d1",
    "sha256:845735969780366b80decce70a18c0a78ac69dee5123489489304354fae309a0")


def test_1_5_5_is_a_checked_build():
    assert FINGERPRINTS_1_5_5 in muse_connection.VERIFIED_SCHEMAS


@pytest.fixture
def host_1_5_5(monkeypatch):
    monkeypatch.setitem(test_muse_account.HANDSHAKE, "schema", {
        "version": 1, "fingerprint": FINGERPRINTS_1_5_5[0],
        "experimentalFingerprint": FINGERPRINTS_1_5_5[1], "compatibilityEpoch": 2})
    monkeypatch.setitem(test_muse_account.HANDSHAKE, "serverInfo", {"name": "muse", "version": "1.5.5"})
    return Host(lambda message: {"ok": True})


def test_1_5_5_opens_as_a_checked_build_with_no_warning(host_1_5_5):
    with HistoryConnection("fake", start=lambda exe: host_1_5_5) as connection:
        assert connection.verified is True and connection.server_version == "1.5.5"


@pytest.mark.parametrize("status", ["inProgress", "completed", "failed"])
def test_a_tool_calls_arguments_item_is_passed_over_quietly(status):
    """1.5.5's toolCallArguments item is a tool call's arguments as they're
    written, sent only to a connection with experimentalApi (the app's). The
    toolCall that follows is authoritative, so the item isn't shown, and a
    read in the middle of a turn raises no unreadable warning."""
    transcript = transcript_from_muse(history([
        item("userMessage", "u", text="Synthetic request"),
        item("toolCallArguments", "ta", status=status, callId="call-1", tool="shell",
             args='{"command": "synth', fallbackText="Tool call arguments"),
        item("toolCall", "t", callId="call-1", tool="shell", args="synthetic")]), NATIVE_ID)
    assert [(m.kind, m.text) for m in transcript.messages] == [
        (USER, "Synthetic request"), (TOOL, "shell: synthetic")]
    assert transcript.unreadable_lines == 0
