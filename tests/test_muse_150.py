"""Muse Code 1.5.0, checked (#701, step 0.5 of the review's plan).

1.5.0's protocol was compared with 1.4.28's and its send paths run natively
(2026-12-19). These are what that found: its fingerprints, an effort cleared
back to the default (null in session/reasoningEffortChanged), copying a chat
refused with -32023 for a reason other than a running turn (its own record
unreadable at the cut, after a compaction: "MalformedJsonl"), an old chat too
long to open (-32603, "physical line exceeds limit"), and session/compact's
other answers (noop, queued, steered). Synthetic only.
"""
import pytest

from test_muse_continue import FOLDER, host as continue_host  # noqa: F401 - fixture
from test_muse_execution import NATIVE_ID, owned, record  # noqa: F401 - fixture
from test_muse_retry import host, key  # noqa: F401 - fixture

from thechatplace.providers import muse_connection
from thechatplace.providers.muse_connection import MuseHistoryError

FINGERPRINTS_1_5_0 = (
    "sha256:933b5a50660e6538ab1c9614b01adcce2f8e0659bfa1c6d6fd9edfbc8a1da391",
    "sha256:0251a12c0c7b246b76f8c1b12ab28387707090f6f53dd30ae58ab9823ebaba53")


def test_1_5_0_is_a_checked_build():
    assert FINGERPRINTS_1_5_0 in muse_connection.VERIFIED_SCHEMAS


def test_an_effort_cleared_back_to_the_default_reads_as_the_default(owned):
    """1.5.0 sends a null effort when the chat's own is cleared: the model's
    default applies again, which the app reads as "" (none set), not as
    "can't tell" (None)."""
    own = record(owned)
    owned.execution.view.append({"method": "session/reasoningEffortChanged",
                                 "params": {"sessionId": NATIVE_ID, "reasoningEffort": "high",
                                            "source": "client"}})
    owned.execution.view.append({"method": "session/reasoningEffortChanged",
                                 "params": {"sessionId": NATIVE_ID, "reasoningEffort": None,
                                            "source": "client"}})
    assert owned._standing_effort(own) == ""


def _refused_copy(host, how):
    own = record(host)
    host.execution.refuse_cut = True
    with pytest.raises(MuseHistoryError) as refused:
        if how == "retry":
            host.retry(own, key("u-b"), "Synthetic chat (retry)")
        else:
            host.branch(own, key("r-b"), "Synthetic chat (branch)")
    return str(refused.value)


@pytest.mark.parametrize("how", ["retry", "branch"])
def test_a_copy_refused_while_a_turn_runs_says_both_reasons(host, how):
    """-32023 is a turn still running, or, on 1.5.0 after a compaction,
    Muse Code unable to read its own record there. With a turn running,
    either could be why."""
    from test_muse_retry import TURN_B
    host.execution.session.update(status="running", activeTurnId=TURN_B)
    text = _refused_copy(host, how)
    assert "couldn't copy" in text and "still running" in text
    assert "couldn't read its own record" in text and "compacted" in text


@pytest.mark.parametrize("how", ["retry", "branch"])
def test_a_copy_refused_with_nothing_running_says_the_one_reason(host, how):
    """Read just before: no turn running, so the cause is Muse Code's
    record, said plainly, not as one of two."""
    text = _refused_copy(host, how)
    assert "couldn't read its own record of the chat at that point" in text
    assert "compacted" in text
    assert "still running" not in text and "If not" not in text


@pytest.mark.parametrize("how", ["retry", "branch"])
def test_a_turn_that_starts_after_the_read_is_still_allowed_for(host, how):
    """Retry and Branch don't hold the chat (a copy never makes Stop wait),
    so a turn can start between their read and the copy, from an agent
    conversation, say. Read again after the refusal: running now, so both
    causes, not the record alone."""
    from test_muse_retry import TURN_B
    real = host.execution.request

    def request(method, params, *, limit=None):
        if method == "session/fork":  # a send lands just before the copy
            host.execution.session.update(status="running", activeTurnId=TURN_B)
        return real(method, params, limit=limit)
    host.execution.request = request
    text = _refused_copy(host, how)
    assert "still running" in text and "couldn't read its own record" in text


def test_continue_here_refused_says_both_reasons_without_a_point(continue_host):
    """Continue Here copies the whole chat, and doesn't read it first (it
    never touches the original but to copy it), so both reasons, and no
    "from there" or "at that point": there's no point chosen."""
    continue_host.execution.refuse_cut = True
    with pytest.raises(MuseHistoryError) as refused:
        continue_host.continue_copy(NATIVE_ID, FOLDER, "Copy")
    text = str(refused.value)
    assert "couldn't copy this chat" in text and "still running in Muse Code" in text
    assert "couldn't read its own record of the chat" in text and "compacted" in text
    assert "from there" not in text and "at that point" not in text


@pytest.mark.parametrize("how", ["retry", "continue"])
def test_a_chat_too_long_to_open_says_so(host, continue_host, how):
    """-32603 is Muse Code's internal error; 1.4.25 and 1.5.0 gave it for an
    old chat with a line longer than they read. Said as that, and that the
    chat can still be read here, not "check the chat and try again"."""
    chats = host if how == "retry" else continue_host
    chats.execution.refuse_cut = -32603
    with pytest.raises(MuseHistoryError) as refused:
        if how == "retry":
            chats.retry(record(chats), key("u-b"), "Synthetic chat (retry)")
        else:
            chats.continue_copy(NATIVE_ID, FOLDER, "Copy")
    text = str(refused.value)
    assert "internal error" in text and "very long chat" in text
    assert "can still be read here" in text and "try again" not in text.lower()


def test_nothing_to_compact_is_said_as_that(owned):
    own = record(owned)
    owned.execution.compact_status = "noop"
    with pytest.raises(MuseHistoryError, match="nothing to compact"):
        owned.compact(own)


@pytest.mark.parametrize("status", ["queued", "steered"])
def test_a_compaction_for_after_a_run_is_taken(owned, status):
    """Answers that need ifBusy, which the app doesn't send: should one come,
    Muse Code compacts once the run ends, or at its next model call. The
    compaction is coming, so it's watched for."""
    own = record(owned)
    owned.execution.compact_status = status
    assert owned.compact(own) == ()  # what was there before: none
