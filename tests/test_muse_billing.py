"""Which account a Muse Code chat bills (#701 review, point 5).

Muse Code bills a stored API key, or one from its environment, ahead of your
browser sign-in. The Chat Place's Muse Code chats are for the sign-in, so
each request that runs the model (a send, a message into a running turn,
Ask Aside, a compaction) asks Muse Code's account status first, on the
connection it sends on, and refuses before anything starts if it's a key or
can't be confirmed. Synthetic host only, shaped like installed 1.5.0's
account/read.
"""
import pytest

from test_muse_aside import SIDE_ID, ask, host  # noqa: F401 - fixture
from test_muse_execution import NATIVE_ID, owned, record  # noqa: F401 - fixture

from thechatplace.providers.muse_connection import MuseHistoryError, MuseRequestError

KEY_STATES = ["apiKey", "envKey"]


def account(state, required=True):
    return {"state": state, "credentialRequired": required, "label": "", "avatarUrl": None}


def methods(chats):
    return [method for method, _ in chats.execution.messages]


@pytest.mark.parametrize("state", KEY_STATES)
def test_a_key_refuses_the_send_before_anything_starts(owned, state):
    own = record(owned)
    owned.execution.account = account(state)
    owned.execution.messages.clear()
    with pytest.raises(MuseHistoryError, match="API key") as refused:
        owned.send(own, "Synthetic question")
    assert "Nothing was sent" in str(refused.value)
    assert "turn/start" not in methods(owned)
    # Nothing was left half-sent: once the key is gone, the send goes.
    owned.execution.account = account("accountLogin")
    owned.send(own, "Synthetic question")
    assert methods(owned).count("turn/start") == 1


@pytest.mark.parametrize("answer", [
    MuseRequestError(-32601),                 # an account status it won't give
    account("somethingNew"),                  # a state this app doesn't know
    {"credentialRequired": True},             # no state at all
    "not an account",
])
def test_a_send_is_refused_when_the_account_cant_be_confirmed(owned, answer):
    own = record(owned)
    owned.execution.account = answer
    owned.execution.messages.clear()
    with pytest.raises(MuseHistoryError, match="couldn't confirm") as refused:
        owned.send(own, "Synthetic question")
    assert "Nothing was sent" in str(refused.value)
    assert "turn/start" not in methods(owned)


@pytest.mark.parametrize("answer", [account("accountLogin"), account("loggedOut", required=False)])
def test_a_sign_in_or_a_service_needing_none_sends(owned, answer):
    """Signed in, or a configured service that needs no sign-in (no key):
    the send goes, after the check."""
    own = record(owned)
    owned.execution.account = answer
    owned.execution.messages.clear()
    owned.send(own, "Synthetic question")
    sent = methods(owned)
    assert sent.index("account/read") < sent.index("turn/start")


def test_each_send_is_checked_so_a_key_added_later_is_caught(owned):
    own = record(owned)
    owned.send(own, "Synthetic question")
    owned.execution.complete()
    owned.execution.account = account("apiKey")
    with pytest.raises(MuseHistoryError, match="API key"):
        owned.send(own, "Synthetic follow-up")
    assert methods(owned).count("turn/start") == 1


def test_a_message_into_a_running_turn_is_checked_too(owned):
    own = record(owned)
    owned.send(own, "Synthetic question")
    owned.execution.account = account("apiKey")
    owned.execution.messages.clear()
    with pytest.raises(MuseHistoryError, match="API key"):
        owned.steer(own, "Synthetic steer")
    assert "turn/steer" not in methods(owned)


def test_compacting_is_checked_too(owned):
    """A compaction runs the model, so it's billed like a turn."""
    own = record(owned)
    owned.execution.account = account("apiKey")
    owned.execution.messages.clear()
    with pytest.raises(MuseHistoryError, match="API key"):
        owned.compact(own)
    assert "session/compact" not in methods(owned)


def test_ask_aside_is_checked_before_a_side_chat_is_made(host):
    host.execution.account = account("apiKey")
    _runner, events, sides, messages = ask(host)
    assert events[-1][0] == "failed" and "API key" in events[-1][1]
    sent = [method for method, _ in messages]
    assert "session/sideChat" not in sent and "turn/start" not in sent
    assert sides == []
