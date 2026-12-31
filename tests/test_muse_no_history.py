"""A chat Muse Code gave no history for says so, and why (#701 review).

Muse Code 1.5.1 answered session/read with ``history.mode: "none"`` on one
computer, its ``noneReason`` "projectionUnavailable" for chats started in the
terminal and "excluded" for one with no turns. The app called every history it
couldn't take "Complete history isn't available", and the chat looked empty.
Now a history of "none" is its own error, naming the reason Muse Code gave.
``probeDegradedReason`` on the session is about Muse Code's workspace status
check, not the history, so it isn't used. Synthetic only.
"""
import pytest

from thechatplace.providers import muse
from thechatplace.providers.muse_connection import MuseHistoryError

NATIVE_ID = "019a84c2-a1f0-7e3b-9c1e-0000000000a1"
GUIDE = " Read it in Muse Code, or try refreshing."


def reply(history, **session):
    return {"session": {"sessionId": NATIVE_ID, "status": "notLoaded", "activeTurnId": None, **session},
            "history": history, "viewCursor": "cursor-1", "pendingRequests": []}


def none(reason=None):
    history = {"mode": "none", "items": None, "snapshot": None}
    if reason is not None:
        history["noneReason"] = reason
    return history


def test_the_reply_seen_on_1_5_1_says_muse_code_gave_no_history_and_why():
    """As reported: a terminal chat, with the workspace probe skipped too."""
    with pytest.raises(muse.MuseNoHistory) as refused:
        muse.transcript_from_muse(reply(none("projectionUnavailable"),
                                        probeDegradedReason="skippedSandboxUnavailable"), NATIVE_ID)
    assert str(refused.value) == ("Muse Code didn't give this chat's history: it couldn't build "
                                  "the chat's history view (projectionUnavailable)." + GUIDE)
    assert refused.value.reason == "projectionUnavailable"
    assert isinstance(refused.value, MuseHistoryError)  # every caller that catches these still does


@pytest.mark.parametrize("reason,words", [
    ("excluded", "it left the history out of its reply"),
    ("cursorSuffix", "it sent only what changed since an earlier read"),
    ("historyBudget", "the chat is longer than it sends in one reply"),
    ("projectionUnavailable", "it couldn't build the chat's history view"),
    ("projectionReadLimit", "the chat's history is larger than it reads at once"),
    ("projectionRebuildFailed", "it couldn't rebuild the chat's history view"),
])
def test_each_reason_muse_code_names_is_said_in_plain_words(reason, words):
    with pytest.raises(muse.MuseNoHistory) as refused:
        muse.transcript_from_muse(reply(none(reason)), NATIVE_ID)
    assert str(refused.value) == f"Muse Code didn't give this chat's history: {words} ({reason})." + GUIDE


def test_no_reason_is_said_as_none_given():
    with pytest.raises(muse.MuseNoHistory) as refused:
        muse.transcript_from_muse(reply(none()), NATIVE_ID)
    assert str(refused.value) == "Muse Code didn't give this chat's history, and didn't say why." + GUIDE
    assert refused.value.reason == ""


def test_a_new_reason_is_named_when_it_is_a_plain_word():
    with pytest.raises(muse.MuseNoHistory) as refused:
        muse.transcript_from_muse(reply(none("viewQuarantined")), NATIVE_ID)
    assert str(refused.value) == ("Muse Code didn't give this chat's history, for a reason this "
                                  "version of The Chat Place doesn't know (viewQuarantined)." + GUIDE)


@pytest.mark.parametrize("reason", ["C:\\Users\\private\\chat", "a reason\nwith a line", "x" * 65,
                                    ["projectionUnavailable"], 7, "projection Unavailable"])
def test_anything_else_from_muse_code_is_never_repeated(reason):
    with pytest.raises(muse.MuseNoHistory) as refused:
        muse.transcript_from_muse(reply(none(reason)), NATIVE_ID)
    assert str(refused.value) == ("Muse Code didn't give this chat's history, for a reason this "
                                  "version of The Chat Place doesn't know." + GUIDE)
    assert refused.value.reason == ""


def test_a_partial_history_still_says_complete_history_isnt_available():
    """An anchored snapshot leaves out older items: still not shown as whole,
    and not called a history of none."""
    history = {"mode": "anchoredSnapshot", "items": None, "snapshot": {"schemaVersion": 1}}
    with pytest.raises(MuseHistoryError, match="Complete history isn't available") as refused:
        muse.transcript_from_muse(reply(history), NATIVE_ID)
    assert not isinstance(refused.value, muse.MuseNoHistory)


def test_the_reader_passes_the_reason_on():
    class Connection:
        def request(self, method, params, *, limit=None):
            return reply(none("projectionUnavailable"))
    reader = muse.MuseReader(Connection(), NATIVE_ID)
    with pytest.raises(muse.MuseNoHistory, match=r"\(projectionUnavailable\)"):
        reader.refresh()
