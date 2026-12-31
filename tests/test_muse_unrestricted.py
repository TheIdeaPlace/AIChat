"""Unrestricted asks you nothing (#701). Muse Code keeps a chat's approval mode
apart from its permission profile, and the mode decides: Unrestricted with
promptUnmatched still asked about every command, dozens in one chat (found on
a real account, 0.7.0 bld01). The mode is allowAll on Unrestricted and
promptUnmatched on every other profile, whichever way a chat gets there.
Synthetic only."""
import copy

import pytest

from test_muse_execution import NATIVE_ID, Execution, approval, asks, policy, question
from test_muse_retry import FORK_ID, ForkHost, key

from thechatplace.providers.muse import MuseOwnedChats
from thechatplace.providers.muse_connection import MuseHistoryError

FOLDER = "C:\\Synthetic"


def chats(execution=None):
    owned = MuseOwnedChats(execution or Execution())
    owned.set_persistence(lambda record: None)
    return owned


def mode(owned):
    return owned.execution.session["approvalMode"]["mode"]


def sent(owned, method):
    return [params for name, params in owned.execution.messages if name == method]


@pytest.mark.parametrize("profile,wanted", [
    ("", "promptUnmatched"), (":read-only", "promptUnmatched"), (":ask-me", "promptUnmatched"),
    (":auto-review", "promptUnmatched"), (":unrestricted", "allowAll")])
def test_a_new_chat_asks_unless_its_on_unrestricted(profile, wanted):
    owned = chats()
    own = owned.create(FOLDER, "Synthetic chat", profile)
    assert sent(owned, "session/start")[0]["approvalMode"] == wanted
    owned.prepare(own)  # it can be sent to
    assert mode(owned) == wanted and not sent(owned, "session/setApprovalMode")


def test_a_chat_already_on_unrestricted_stops_asking_when_its_next_used():
    owned = chats()
    own = owned.create(FOLDER, "Synthetic chat", ":unrestricted")
    owned.execution.session["approvalMode"] = asks("promptUnmatched")  # as bld01 made it
    owned.prepare(own)
    assert mode(owned) == "allowAll"
    # After a restart too: Muse Code opens it as it was left.
    owned = chats(owned.execution)
    owned.execution.session.update(status="notLoaded", approvalMode=asks("promptUnmatched"))
    owned.prepare(own)
    assert mode(owned) == "allowAll" and owned.execution.resumed_with == ":unrestricted"


def test_changing_to_unrestricted_and_back():
    owned = chats()
    own = owned.create(FOLDER, "Synthetic chat")
    assert owned.set_mode(own, ":unrestricted") == "Unrestricted"
    assert mode(owned) == "allowAll"
    owned.execution.messages.clear()
    assert owned.set_mode(own, ":ask-me") == "Ask me"
    assert mode(owned) == "promptUnmatched"
    # It asks again before it leaves Unrestricted, never after.
    order = [m for m, _p in owned.execution.messages if m.startswith("session/set")]
    assert order == ["session/setApprovalMode", "session/setPermissionProfile"]


def test_a_chat_that_asks_you_never_runs_on_allow_all():
    owned = chats()
    own = owned.create(FOLDER, "Synthetic chat")
    owned.execution.session["approvalMode"] = asks("allowAll")  # changed behind the app's back
    owned.prepare(own)
    assert mode(owned) == "promptUnmatched"
    real = owned.execution.request

    def refuse(method, params, *, limit=None):
        if method == "session/setApprovalMode":
            return {"status": "rejected"}
        return real(method, params, limit=limit)
    owned.execution.request = refuse
    owned.execution.session["approvalMode"] = asks("allowAll")
    with pytest.raises(MuseHistoryError, match="Sending is disabled"):
        owned.prepare(own)


def test_allow_all_is_never_set_before_the_profile_is_unrestricted():
    owned = chats()
    own = owned.create(FOLDER, "Synthetic chat", ":unrestricted")
    owned.execution.session.update(policy(":ask-me"), approvalMode=asks("promptUnmatched"))
    with pytest.raises(MuseHistoryError, match="Sending is disabled"):
        owned.prepare(own)
    assert mode(owned) == "promptUnmatched"


def test_when_muse_code_wont_stop_asking_you_hear_so_and_can_still_send():
    owned = chats()
    own = owned.create(FOLDER, "Synthetic chat")
    owned.execution.always_asks = True
    with pytest.raises(MuseHistoryError, match="on Unrestricted now, but Muse Code wouldn't stop asking"):
        owned.set_mode(own, ":unrestricted")
    assert own.provider_options["muse_profile"] == ":unrestricted"
    owned.execution.messages.clear()
    owned.prepare(own)
    owned.prepare(own)
    assert not sent(owned, "session/setApprovalMode")  # not asked for each time


@pytest.mark.parametrize("copies", ["retry", "branch", "continue"])
def test_a_copy_on_unrestricted_asks_nothing_either(copies):
    execution = ForkHost()
    owned = chats(execution)
    own = owned.create(FOLDER, "Synthetic chat", ":unrestricted")
    if copies == "continue":
        made = owned.continue_copy(NATIVE_ID, FOLDER, "Copy", ":unrestricted")
    else:
        made = getattr(owned, copies)(own, key("u-b"), "Copy")
    assert made.cli_session_id == FORK_ID
    assert execution.fork["approvalMode"]["mode"] == "allowAll"
    assert execution.fork["permissionState"]["profileId"] == ":unrestricted"


@pytest.mark.parametrize("profile", ["", ":read-only", ":auto-review"])
@pytest.mark.parametrize("copies", ["retry", "branch", "continue"])
def test_a_copy_on_any_other_profile_asks_even_when_its_original_didnt(copies, profile):
    execution = ForkHost()
    owned = chats(execution)
    own = owned.create(FOLDER, "Synthetic chat", ":unrestricted")
    if copies == "continue":
        owned.continue_copy(NATIVE_ID, FOLDER, "Copy", profile)
    else:
        owned.set_mode(own, profile or ":ask-me")
        getattr(owned, copies)(own, key("u-b"), "Copy")
    assert execution.fork["approvalMode"]["mode"] == "promptUnmatched"
    assert execution.fork["permissionState"]["profileId"] == (profile or ":ask-me")


@pytest.mark.parametrize("profile", [":read-only", ":ask-me", ":auto-review"])
def test_after_switching_back_down_a_restart_still_asks(profile):
    owned = chats()
    own = owned.create(FOLDER, "Synthetic chat", ":unrestricted")
    owned.set_mode(own, profile)
    # The app closed with Muse Code still on allowAll, however that came about.
    owned.execution.session.update(status="notLoaded", approvalMode=asks("allowAll"))
    owned.execution.messages.clear()
    again = chats(owned.execution)
    again.prepare(own, sending=True)
    assert mode(again) == "promptUnmatched" and again.execution.resumed_with == profile
    assert all(p["mode"] == "promptUnmatched" for p in sent(again, "session/setApprovalMode"))


def test_leaving_unrestricted_stays_put_when_muse_code_wont_ask_again():
    owned = chats()
    own = owned.create(FOLDER, "Synthetic chat", ":unrestricted")
    owned.execution.error = ("session/setApprovalMode", MuseHistoryError("synthetic"))
    with pytest.raises(MuseHistoryError):
        owned.set_mode(own, ":ask-me")
    assert not sent(owned, "session/setPermissionProfile")
    assert own.provider_options["muse_profile"] == ":unrestricted"


def running(owned, profile):
    own = owned.create(FOLDER, "Synthetic chat", profile)
    owned.execution.session.update(status="running", activeTurnId="turn-1")
    return own


def from_a_subagent():
    return {**approval(), "subagentOrigin": {"subagentId": "synthetic-sub"}}


class Answers(Execution):
    """Takes decisions, and forgets a request once it's decided."""

    def request(self, method, params, *, limit=None):
        if method == "approval/listPending":
            self.messages.append((method, copy.deepcopy(params)))
            return {"approvals": copy.deepcopy(self.approvals), "userInputs": copy.deepcopy(self.questions)}
        if method == "approval/decide":
            self.messages.append((method, copy.deepcopy(params)))
            if self.error:
                raise self.error[1]
            self.approvals = [a for a in self.approvals if a["approvalId"] != params["approvalId"]]
            return {"commandId": params["commandId"], "status": "accepted", "approvalId": params["approvalId"]}
        return super().request(method, params, limit=limit)


def test_a_sub_agents_request_on_unrestricted_is_allowed_once_and_never_reaches_you():
    owned = chats(Answers())
    own = running(owned, ":unrestricted")
    owned.execution.approvals = [from_a_subagent()]
    update = owned.poll(own)
    assert update["pending"] == () and update["state"] == "running"
    decided = sent(owned, "approval/decide")
    assert [d["choiceId"] for d in decided] == ["grant"]  # Allow once, nothing lasting


@pytest.mark.parametrize("profile", ["", ":read-only", ":auto-review"])
def test_a_sub_agents_request_is_yours_on_any_other_profile(profile):
    owned = chats(Answers())
    own = running(owned, profile)
    owned.execution.approvals = [from_a_subagent()]
    update = owned.poll(own)
    assert len(update["pending"]) == 1 and update["state"] == "waiting"
    assert not sent(owned, "approval/decide")


def test_the_chats_own_request_and_a_question_are_yours_on_unrestricted():
    owned = chats(Answers())
    own = running(owned, ":unrestricted")
    owned.execution.approvals, owned.execution.questions = [approval()], [question()]
    assert [p.kind for p in owned.poll(own)["pending"]] == ["approval", "question"]
    assert not sent(owned, "approval/decide")


def test_a_sub_agents_request_that_cant_be_allowed_is_yours():
    owned = chats(Answers())
    own = running(owned, ":unrestricted")
    owned.execution.approvals = [from_a_subagent()]
    owned.execution.error = ("approval/decide", RuntimeError("synthetic"))
    update = owned.poll(own)
    assert len(update["pending"]) == 1 and update["state"] == "waiting"


def test_nothing_is_allowed_for_you_while_the_chat_still_asks():
    owned = chats(Answers())
    own = running(owned, ":unrestricted")
    owned.execution.session["approvalMode"] = asks("promptUnmatched")
    owned.execution.approvals = [from_a_subagent()]
    assert len(owned.poll(own)["pending"]) == 1
    assert not sent(owned, "approval/decide")
