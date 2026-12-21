"""Muse Code 1.5.1, checked (#701).

Muse Code updated itself to 1.5.1 on 2026-12-21. Its protocol was compared
with 1.5.0's, and its send paths run natively through the app's own code.
Everything the app uses is still there: what it removed (the experimental
`node` fields) the app never sent or read, and what it added is optional.
Its compatibilityEpoch went from 1 to 2, which doesn't decide whether a build
is read-only. Synthetic only.
"""
import pytest

import test_muse_account
from test_muse_account import Host

from thechatplace.providers import muse_connection
from thechatplace.providers.muse_connection import HistoryConnection

FINGERPRINTS_1_5_1 = (
    "sha256:33703b4303bfe0605a52bb2b29607a34709f1cc25acc4e429b320079c97759d2",
    "sha256:25544b836f94c986c64e57467dbcd5b09c1db58aaba0e863dab51f479b2aa9cf")


def test_1_5_1_is_a_checked_build():
    assert FINGERPRINTS_1_5_1 in muse_connection.VERIFIED_SCHEMAS


@pytest.fixture
def host_1_5_1(monkeypatch):
    monkeypatch.setitem(test_muse_account.HANDSHAKE, "schema", {
        "version": 1, "fingerprint": FINGERPRINTS_1_5_1[0],
        "experimentalFingerprint": FINGERPRINTS_1_5_1[1], "compatibilityEpoch": 2})
    monkeypatch.setitem(test_muse_account.HANDSHAKE, "serverInfo", {"name": "muse", "version": "1.5.1"})
    return Host(lambda message: {"ok": True})


def test_1_5_1_opens_as_a_checked_build_so_its_chats_can_send(host_1_5_1):
    with HistoryConnection("fake", start=lambda exe: host_1_5_1) as connection:
        assert connection.verified is True and connection.server_version == "1.5.1"
