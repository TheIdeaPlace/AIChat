"""The Status column for Muse Code chats.

A chat started here runs in The Chat Place's own Muse host, which knows its
state. The list shows what the last check of the chat found (the monitor
checks every chat with a turn running), and asks Muse Code nothing itself:
asking each chat in turn, on every refresh, held up the whole list, Claude
and Codex rows included (#701). A chat not checked since the app started has
no turn running, as its turns run only in the app's own host. A chat started
in Muse Code runs in another process, which this host can't see. Synthetic
only.
"""
import threading
import time

import pytest

from test_muse_execution import NATIVE_ID, Execution, approval, owned, question, record, workflow_item  # noqa: F401
from test_muse_provider import Connection, session

from thechatplace.providers.muse import MuseProvider
from thechatplace.providers.muse_connection import MuseHistoryError
from thechatplace.providers.base import Snapshot
from thechatplace.session_controller import SessionController
from thechatplace.sessions import IDLE, NEEDS_YOU, SORT_STATUS, STATUS_UNAVAILABLE, WORKING


def provider_for(owned):
    provider = MuseProvider(connection=Connection(), execution=owned.execution)
    provider._owned = owned
    return provider


def test_a_chat_started_here_shows_what_its_last_check_found(owned):
    own = record(owned)
    provider = provider_for(owned)
    owned.send(own, "Synthetic question")
    owned.poll(own)
    assert provider.owned_state(own) == WORKING
    owned.execution.complete("completed")
    owned.poll(own)
    assert provider.owned_state(own) == IDLE


def test_reading_the_status_asks_muse_code_nothing(owned):
    own = record(owned)
    provider = provider_for(owned)
    owned.poll(own)
    owned.execution.messages.clear()
    provider.owned_state(own)
    assert owned.execution.messages == []


def test_a_chat_not_checked_since_the_app_started_is_idle(owned):
    own = record(owned)
    owned.execution.messages.clear()
    assert provider_for(owned).owned_state(own) == IDLE
    assert owned.execution.messages == []


def test_a_chat_is_working_as_soon_as_a_message_goes(owned):
    own = record(owned)
    provider = provider_for(owned)
    owned.send(own, "Synthetic question")
    assert provider.owned_state(own) == WORKING


def test_a_check_that_failed_reads_as_unavailable(owned):
    own = record(owned)
    provider = provider_for(owned)
    owned.execution.error = ("session/read", MuseHistoryError("synthetic outage"))
    owned.poll(own)
    assert provider.owned_state(own) == STATUS_UNAVAILABLE


def test_the_list_shows_a_chat_started_heres_status_and_not_another_processes(owned):
    own = record(owned)
    history = Connection(pages=[{"sessions": [session(), session(sessionId="external-1")], "nextCursor": None}])
    provider = MuseProvider(connection=history, execution=owned.execution)
    provider._owned = owned
    owned.send(own, "Synthetic question")
    owned.poll(own)
    controller = SessionController([provider])
    snapshot = controller.collect(lambda: Snapshot(), SORT_STATUS, owned=[own])
    states = {info.cli_session_id: info.state for info in snapshot.sessions}
    assert states[NATIVE_ID] == WORKING
    assert states["external-1"] == STATUS_UNAVAILABLE  # another process: not seen from here


def test_the_list_doesnt_wait_for_a_muse_code_that_doesnt_answer(owned):
    """Muse Code's host stuck: the list (Claude's rows with it) still comes
    straight away, showing what was last found."""
    own = record(owned)
    stuck = threading.Event()

    def never(method, params, *, limit=None):
        stuck.wait(10)
        return {}
    owned.execution.request = never
    history = Connection(pages=[{"sessions": [session()], "nextCursor": None}])
    controller = SessionController([MuseProvider(connection=history, execution=owned.execution)])
    started = time.monotonic()
    try:
        controller.collect(lambda: Snapshot(), SORT_STATUS, owned=[own])
        assert time.monotonic() - started < 2
    finally:
        stuck.set()


@pytest.mark.parametrize("waiting", ["approval", "question"])
def test_an_idle_chat_with_a_sub_agent_waiting_needs_you(owned, waiting):
    """Installed 1.4.24 calls a chat idle while its workflow's sub-agents wait
    for you, with their requests listed on the chat (subagentOrigin)."""
    own = record(owned)
    owned.execution.session["status"] = "idle"
    raw = approval() if waiting == "approval" else question()
    raw["subagentOrigin"] = {"subagentId": "sub-1", "childSessionId": "child-1", "childRunId": "run-1"}
    setattr(owned.execution, "approvals" if waiting == "approval" else "questions", [raw])
    provider = provider_for(owned)
    owned.poll(own)
    assert provider.owned_state(own) == NEEDS_YOU


def test_an_idle_chat_with_background_work_is_working_until_it_ends(owned):
    own = record(owned)
    owned.send(own, "Synthetic review request")
    owned.execution.items = [workflow_item("inProgress")]
    owned.execution.complete("completed")
    provider = provider_for(owned)
    owned.poll(own)
    assert provider.owned_state(own) == WORKING
    owned.execution.items = [workflow_item("completed", revision=5)]
    owned.poll(own)
    assert provider.owned_state(own) == IDLE


# -- the review of the status change: every way a chat's state changes is noted --


def test_a_failed_check_is_put_right_by_the_next(owned):
    own = record(owned)
    provider = provider_for(owned)
    owned.send(own, "Synthetic question")
    owned.execution.error = ("session/read", MuseHistoryError("synthetic outage"))
    owned.poll(own)
    assert provider.owned_state(own) == STATUS_UNAVAILABLE
    owned.execution.error = None
    owned.poll(own)
    assert provider.owned_state(own) == WORKING


def test_a_check_that_fails_while_a_send_goes_doesnt_hide_the_send(owned, monkeypatch):
    """The send started a turn while the check was reading: its failure is
    about what was there before, not the new turn, which stays Working."""
    own = record(owned)
    provider = provider_for(owned)
    real = owned._read

    def read_then_fail(record_, outside=False):
        monkeypatch.setattr(owned, "_read", real)  # the send reads as usual
        owned.send(own, "Synthetic question")  # a send lands meanwhile
        raise MuseHistoryError("synthetic outage")
    monkeypatch.setattr(owned, "_read", read_then_fail)
    owned.poll(own)
    assert provider.owned_state(own) == WORKING


def test_a_chat_that_fails_its_own_check_reads_as_unavailable(owned, monkeypatch):
    own = record(owned)
    provider = provider_for(owned)
    owned.send(own, "Synthetic question")

    def refused(record_):
        raise MuseHistoryError("Not a Muse Code chat started here.")
    monkeypatch.setattr(owned, "_check", refused)
    with pytest.raises(MuseHistoryError):
        owned.poll(own)
    monkeypatch.undo()
    assert provider.owned_state(own) == STATUS_UNAVAILABLE


@pytest.mark.parametrize("saved", ["submitting", "running", "unknown", "cancelling"])
def test_a_send_left_unsettled_by_the_last_run_isnt_said_idle(owned, saved):
    """After a restart, a chat whose last send wasn't settled shows its
    outcome is unknown, as Send then says, not Idle."""
    own = record(owned)
    own.provider_options["muse_command"] = {"command_id": "c-1", "turn_id": "t-1", "state": saved}
    fresh = MuseProvider(connection=Connection(), execution=owned.execution)
    assert fresh.owned_state(own) == STATUS_UNAVAILABLE


@pytest.mark.parametrize("saved", ["completed", "rejected"])
def test_a_send_settled_by_the_last_run_is_idle(owned, saved):
    own = record(owned)
    own.provider_options["muse_command"] = {"command_id": "c-1", "turn_id": "t-1", "state": saved}
    assert MuseProvider(connection=Connection(), execution=owned.execution).owned_state(own) == IDLE


def test_a_send_that_may_have_gone_reads_as_unavailable(owned):
    from thechatplace.providers.muse_connection import MuseSendUncertain
    own = record(owned)
    provider = provider_for(owned)
    forward = owned.execution.request

    def lost(method, params, *, limit=None):
        if method == "turn/start":
            assert provider.owned_state(own) == WORKING  # said as it goes
            raise RuntimeError("the connection went")
        return forward(method, params)
    owned.execution.request = lost
    with pytest.raises(MuseSendUncertain):
        owned.send(own, "Synthetic question")
    assert provider.owned_state(own) == STATUS_UNAVAILABLE


def test_a_send_muse_code_refused_is_idle_again(owned):
    from thechatplace.providers.muse_connection import MuseRequestNotSent
    own = record(owned)
    provider = provider_for(owned)
    forward = owned.execution.request

    def closed(method, params, *, limit=None):
        if method == "turn/start":
            raise MuseRequestNotSent()
        return forward(method, params)
    owned.execution.request = closed
    with pytest.raises(MuseHistoryError):
        owned.send(own, "Synthetic question")
    assert provider.owned_state(own) == IDLE


def test_stop_says_in_the_list_what_it_says_aloud(owned):
    own = record(owned)
    provider = provider_for(owned)
    assert owned.stop(own) == "idle"
    assert provider.owned_state(own) == IDLE
    owned.send(own, "Synthetic question")
    assert owned.stop(own) == "cancelling"
    assert provider.owned_state(own) == WORKING


def test_an_answered_request_is_working_again(owned):
    own = record(owned)
    provider = provider_for(owned)
    owned.send(own, "Synthetic question")
    owned.execution.approvals = [approval()]
    owned.poll(own)
    assert provider.owned_state(own) == NEEDS_YOU
    pending = owned.pending_approvals(own)
    owned.answer(own, pending[0], "allow")
    assert provider.owned_state(own) == WORKING


def test_f5_asks_muse_code_to_list_chats_made_elsewhere():
    """F5 goes on to every provider that can list what's new, Muse Code's
    history host first among them; a provider without the ask is left alone."""
    asked = []
    history = Connection(pages=[{"sessions": [], "nextCursor": None}])
    history.ask_for_new_chats = lambda: asked.append(True)
    provider = MuseProvider(connection=history)

    class Plain:
        provider_id = "plain"
    controller = SessionController([provider, Plain()])
    controller.ask_for_new_chats()
    assert asked == [True]
