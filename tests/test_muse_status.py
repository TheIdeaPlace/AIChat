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
