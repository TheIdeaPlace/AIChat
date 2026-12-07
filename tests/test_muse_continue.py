"""Continue Here for a chat started in Muse Code (#701): a copy of its whole
history, Muse Code's tool calls included, made with session/fork.

Natively (installed 1.4.24), a fork with no cut point copies the whole
history, isn't resumed or sent anything, and starts on the profile the
original ran on (Auto-review, for a terminal chat checked), in approval mode
onRequest. Muse Code notes the copy in the original's record. Synthetic only.
"""
import pytest

from test_muse_execution import NATIVE_ID, Execution, policy  # noqa: F401
from test_muse_retry import FORK_ID, ForkHost

from thechatplace.own_store import OwnSession
from thechatplace.providers.muse import MuseOwnedChats, MuseProvider, session_from_muse
from thechatplace.providers.muse_connection import MuseHistoryError

FOLDER = r"C:\synthetic"


@pytest.fixture
def host():
    execution = ForkHost()
    # A chat started in Muse Code's terminal, on whatever profile it ran on.
    execution.session.update(policy(":auto-review"))
    chats = MuseOwnedChats(execution)
    chats.set_persistence(lambda record: None)
    return chats


def foreign():
    return session_from_muse({"sessionId": NATIVE_ID, "name": "Synthetic terminal chat",
                              "workspaceRoot": FOLDER})


def test_the_copy_is_the_whole_chat_on_ask_me_and_never_touches_the_original(host):
    copy = host.continue_copy(NATIVE_ID, FOLDER, "Synthetic chat (continued)")
    fork = [p for m, p in host.execution.messages if m == "session/fork"]
    assert len(fork) == 1 and "cutPoint" not in fork[0]  # the whole history
    # The original is only forked: never resumed, read, sent to or set.
    on_original = [m for m, p in host.execution.messages if p.get("sessionId") == NATIVE_ID]
    assert on_original == ["session/fork"]
    assert copy.cli_session_id == FORK_ID and copy.provider == "muse" and copy.started
    assert copy.title == "Synthetic chat (continued)" and copy.cwd == FOLDER
    # Ask me, set though the fork started on the original's Auto-review.
    assert host.execution.fork["permissionState"]["profileId"] == ":ask-me"
    assert host.execution.fork["approvalMode"]["mode"] == "promptUnmatched"
    assert "muse_profile" not in copy.provider_options
    host.prepare(copy)  # sending is allowed: the copy passes the policy check
    assert not any(m == "turn/start" for m, _ in host.execution.messages)


def test_the_copy_keeps_the_profile_chosen(host):
    copy = host.continue_copy(NATIVE_ID, FOLDER, "Copy", ":read-only")
    assert host.execution.fork["permissionState"]["profileId"] == ":read-only"
    assert copy.provider_options["muse_profile"] == ":read-only"


def test_a_turn_still_running_in_muse_code_is_said_and_nothing_made(host):
    host.execution.refuse_cut = True
    with pytest.raises(MuseHistoryError, match="hasn't finished in Muse Code"):
        host.continue_copy(NATIVE_ID, FOLDER, "Copy")


def test_something_that_isnt_a_copy_of_the_chat_is_refused(host, monkeypatch):
    real = host.execution.request

    def request(method, params, *, limit=None):
        result = real(method, params)
        if method == "session/fork":
            result["session"]["forkedFrom"] = {"sessionId": "another-chat"}
        return result
    monkeypatch.setattr(host.execution, "request", request)
    with pytest.raises(MuseHistoryError, match="didn't make a copy"):
        host.continue_copy(NATIVE_ID, FOLDER, "Copy")


def test_an_unknown_profile_is_refused_before_anything_is_made(host):
    with pytest.raises(MuseHistoryError):
        host.continue_copy(NATIVE_ID, FOLDER, "Copy", ":everything")
    assert not any(m == "session/fork" for m, _ in host.execution.messages)


def test_continue_here_is_for_chats_started_elsewhere(host):
    provider = MuseProvider(connection=Execution(), execution=host.execution)
    provider.set_owned_persistence(lambda record: None)
    chat = foreign()
    assert provider.capabilities(chat).fork
    own = OwnSession("019a84c2-a1f0-7e3b-9c1e-00000000000a", "Mine", FOLDER,
                     provider="muse", started=True).to_info()
    assert not provider.capabilities(own).fork  # one started here is replied to
    with pytest.raises(MuseHistoryError, match="reply to it instead"):
        provider.fork_owned(own, "Copy")
    copy = provider.fork_owned(chat, "Synthetic chat (continued)", profile=":read-only")
    assert copy.cli_session_id == FORK_ID and copy.cwd == chat.cwd
    provider.close()
    # Without Muse Code to run it, nothing is offered.
    assert not MuseProvider(connection=Execution()).capabilities(chat).fork
