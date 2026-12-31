"""Owned execution fixtures use installed Muse 1.4.20 MSP shapes.

No native process or real conversation is used. The fake validates the wire
contract, while these tests exercise ownership, state and durable ordering.
"""
import copy
import threading
import uuid

import pytest

from thechatplace.own_store import OwnSession
from thechatplace.providers.base import SessionCapabilities
from thechatplace.providers.muse import (
    MuseApproval, MuseOwnedChats, MuseProvider, approvals_from_muse, session_from_muse,
)
from thechatplace.providers.muse_connection import MuseHistoryError, MuseRequestError

NATIVE_ID = "019a84c2-a1f0-7e3b-9c1e-2f6a8b4d5e7f"


#: Each profile's reviewer, as installed 1.4.20 reports it.
REVIEWERS = {":read-only": "human", ":ask-me": "human", ":auto-review": "autoReview", ":unrestricted": "none"}
LABELS = {":read-only": "Read only", ":ask-me": "Ask me", ":auto-review": "Auto-review", ":unrestricted": "Unrestricted"}


def asks(mode):
    return {"mode": mode, "source": "startup", "lastCommandId": None}


def policy(profile=":ask-me"):
    # The approval mode is its own setting: no profile changes it.
    return {"permissionState": {"profileId": profile, "reviewerAuthority": REVIEWERS[profile],
                                "reviewerAttached": True}}


def approval():
    return {"sessionId": NATIVE_ID, "approvalId": "permission-1", "toolName": "shell",
            "rawArgs": "Synthetic arguments", "subject": {"kind": "shell", "command": "Synthetic command"},
            "currentRequirementId": {"approvalId": "permission-1", "sourceIndex": 2},
            "availableChoices": [
                {"choiceId": "grant", "decision": "approved", "label": "Allow once", "scope": "once"},
                {"choiceId": "reject", "decision": "denied", "label": "Deny", "scope": "once"},
                {"choiceId": "keep", "decision": "approvedForSession", "label": "Always allow", "scope": "session"}]}


def question():
    return {"sessionId": NATIVE_ID, "userInputId": "question-1", "questions": [
        {"id": "folder", "header": "Folder", "question": "Which synthetic folder?",
         "options": [{"label": "One"}, {"label": "Two"}], "selection": {"mode": "single"}}]}


class Execution:
    closed = False

    def __init__(self):
        self.messages = []
        self.session = {"sessionId": NATIVE_ID, "status": "idle", "activeTurnId": None,
                        "modelId": "synthetic-model-b", "approvalMode": asks("promptUnmatched"), **policy()}
        self.items = []  # history items, for full (not excludeItems) reads
        self.queued = []  # session/read's queuedInputs, when there are any
        # Shaped like installed 1.4.20's catalog (ids synthetic).
        self.catalog = [
            {"modelId": "synthetic-model-a", "displayLabel": "synthetic-model-a", "providerId": "meta",
             "profileId": "tbh", "isDefault": True,
             "variants": ["low", "medium", "high"], "defaultReasoningEffort": "medium"},
            {"modelId": "synthetic-model-b", "displayLabel": "synthetic-model-b", "providerId": "meta",
             "profileId": "tbh", "isDefault": False,
             "variants": ["low", "medium", "high", "max"], "defaultReasoningEffort": "max"}]
        # The session's view, oldest first; view/page reads it newest page first.
        self.view = [{"method": "session/approvalModeChanged", "params": {"sessionId": NATIVE_ID}}]
        self.last_turn = None
        self.approvals, self.questions = [], []
        self.error = None
        self.profile_available = True
        self.ignore_profile = False  # setPermissionProfile accepted but not applied
        self.always_asks = False  # allowAll refused
        self.resumed_with = None
        self.events = []
        self.receipts = []
        # Shaped like installed 1.4.20's skill/list rows (names synthetic).
        self.plan = {"tierName": "Synthetic Tier", "subscriptionActive": True}
        self.refresh_refused = False
        # account/read as installed 1.5.0 answers it for a browser sign-in
        # (label synthetic). An exception here is raised instead (#701).
        self.account = {"state": "accountLogin", "credentialRequired": True,
                        "label": "synthetic@example.invalid", "avatarUrl": None}
        self.skills = [
            {"selector": "synthetic-plan", "displayName": "synthetic-plan", "source": "bundled",
             "description": "Plan a synthetic change."},
            {"selector": "acme:deploy", "displayName": "deploy", "source": "plugin", "pluginId": "acme",
             "description": "Deploy synthetically.", "argumentHint": "[target]"}]

    def request(self, method, params, *, limit=None):
        self.messages.append((method, copy.deepcopy(params)))
        if self.error and method == self.error[0]:
            raise self.error[1]
        if method.startswith("admission/"):
            # The installed 1.4.20 host refuses admission/* on Windows with
            # capabilityRequired: it belongs to peerMessaging, never requested.
            raise MuseRequestError(-32010)
        if method == "permissionProfile/list":
            assert params == {}
            return {"profiles": [{"profileId": p, "label": LABELS[p], "reviewerAuthority": REVIEWERS[p],
                                  "available": self.profile_available if p == ":ask-me" else True}
                                 for p in REVIEWERS]}
        if method == "session/setPermissionProfile":
            assert set(params) == {"sessionId", "commandId", "profileId"} and params["sessionId"] == NATIVE_ID
            assert uuid.UUID(params["commandId"]).version == 7
            if not self.ignore_profile:
                self.session.update(policy(params["profileId"]))
            return {"commandId": params["commandId"], "status": "accepted", "applyOutcome": "completed",
                    "permissionState": copy.deepcopy(self.session["permissionState"])}
        if method == "session/setApprovalMode":
            assert set(params) == {"sessionId", "commandId", "mode"} and params["sessionId"] == NATIVE_ID
            assert uuid.UUID(params["commandId"]).version == 7
            if params["mode"] == "allowAll" and self.always_asks:
                raise MuseRequestError(-32030)  # approval_mode_ceiling, as MSP documents it
            self.session["approvalMode"] = {**asks(params["mode"]), "source": "approvalReconfigure"}
            return {"commandId": params["commandId"], "status": "accepted", "applyOutcome": "completed",
                    "effectiveMode": copy.deepcopy(self.session["approvalMode"])}
        if method == "session/start":
            assert set(params) == {"commandId", "workspaceRoot", "approvalMode", "permissionProfile"}
            assert uuid.UUID(params["commandId"]).version == 7
            assert params["approvalMode"] in ("promptUnmatched", "allowAll")
            assert params["permissionProfile"] in REVIEWERS
            self.session.update(policy(params["permissionProfile"]), approvalMode=asks(params["approvalMode"]))
            return {"session": copy.deepcopy(self.session), "viewCursor": "v:1"}
        if method == "session/read":
            assert params["sessionId"] == NATIVE_ID
            items = [] if params.get("excludeItems") else copy.deepcopy(self.items)
            result = {"session": copy.deepcopy(self.session), "viewCursor": "v:1", "pendingRequests": [],
                      "history": {"mode": "inline", "items": items}}
            if self.last_turn:
                result["lastTurn"] = self.last_turn
            if self.queued:
                result["queuedInputs"] = copy.deepcopy(self.queued)
            return result
        if method == "session/resume":
            assert params["sessionId"] == NATIVE_ID and params["autoRecover"] is False
            # permissionProfile is optional (the schema's): without it, the
            # chat opens on its own.
            assert params.get("permissionProfile", ":ask-me") in REVIEWERS
            assert uuid.UUID(params["commandId"]).version == 7
            self.resumed_with = params.get("permissionProfile")
            self.session.update(status="idle", activeTurnId=None)
            if "permissionProfile" in params:
                self.session.update(policy(params["permissionProfile"]))
            return {"session": copy.deepcopy(self.session), "viewCursor": "v:1", "pendingRequests": [],
                    "history": {"mode": "inline", "items": []}}
        if method == "skill/list":
            assert params == {"sessionId": NATIVE_ID}
            return {"skills": copy.deepcopy(self.skills)}
        if method == "turn/start":
            assert set(params) == {"sessionId", "commandId", "input"}
            part = params["input"][0]
            if part["type"] == "skill":
                # Installed 1.4.20: the host resolves the selector; an unknown
                # one is skillNotFound (-32032) and no turn starts.
                assert set(part) <= {"type", "selector", "source", "arguments"}
                if not any(s["selector"] == part["selector"] and s["source"] == part["source"]
                           for s in self.skills):
                    raise MuseRequestError(-32032)
            else:
                assert part["type"] == "text" and part["text"].strip()
            for extra in params["input"][1:]:
                # Installed 1.4.20 takes images after the text; bad base64 is -32602.
                assert extra["type"] == "image" and set(extra) <= {
                    "type", "base64Data", "mediaType", "clientRef", "width", "height"}
                assert extra["base64Data"] and extra["mediaType"].startswith("image/")
            assert uuid.UUID(params["commandId"]).version == 7
            self.session.update(status="running", activeTurnId=params["commandId"])
            return {"commandId": params["commandId"], "turnId": params["commandId"], "status": "accepted",
                    "disposition": "started", "startedNewTurn": True}
        if method == "model/list":
            active = self.session["modelId"] if params.get("sessionId") == NATIVE_ID else None
            return {"providerId": "meta", "profileId": "tbh", "source": "providerCatalog",
                    "models": [{**m, "isActive": m["modelId"] == active, "contextLimit": None,
                                "outputLimit": None, "cost": None, "description": None,
                                "releaseDate": None} for m in self.catalog]}
        if method == "view/page":
            # Installed 1.4.20: backward pages run newest first, each page in
            # order, and nextCursor steps towards the start.
            assert params["direction"] == "backward" and params["sessionId"] == NATIVE_ID
            end = int(params["cursor"]) if params.get("cursor") else len(self.view)
            start = max(0, end - params["limit"])
            return {"events": copy.deepcopy(self.view[start:end]),
                    "nextCursor": str(start) if start else None}
        if method == "session/setReasoningEffort":
            # Installed 1.4.20 accepts any tier, even one the model doesn't offer.
            assert set(params) == {"sessionId", "commandId", "reasoningEffort"}
            assert uuid.UUID(params["commandId"]).version == 7
            self.view.append({"method": "session/reasoningEffortChanged",
                              "params": {"sessionId": NATIVE_ID, "reasoningEffort": params["reasoningEffort"],
                                         "source": "client"}})
            return {"commandId": params["commandId"], "status": "accepted"}
        if method == "session/setModel":
            # Installed 1.4.20 accepts any id, even one not in its catalog.
            assert set(params) == {"sessionId", "commandId", "model"}
            assert uuid.UUID(params["commandId"]).version == 7
            self.session["modelId"] = params["model"]["modelId"]
            return {"commandId": params["commandId"], "status": "accepted"}
        if method == "session/compact":
            # Installed 1.4.24: accepted at once; the compaction runs in the
            # background as a history item, inProgress, then completed.
            assert set(params) == {"sessionId", "commandId"} and params["sessionId"] == NATIVE_ID
            assert uuid.UUID(params["commandId"]).version == 7
            # Its answer: accepted, or (MSP's CompactStatus) noop, nothing to
            # compact, or queued or steered, for a run already under way.
            status = getattr(self, "compact_status", "accepted")
            if status != "noop":
                self.items.append({"kind": "compaction", "itemId": f"compaction-{len(self.items)}",
                                   "turnId": None, "revision": 1, "status": "inProgress",
                                   "trigger": "manual", "fallbackText": "Compacted."})
            return {"commandId": params["commandId"], "status": status}
        if method == "usage/refresh":
            # Installed 1.4.24: tier and state; usage only once observed.
            assert params == {}
            if self.refresh_refused:
                raise MuseRequestError(-32029)  # asked again within a minute
            return copy.deepcopy(self.plan)
        if method == "usage/read":
            assert params == {}
            return {"usage": copy.deepcopy(self.plan["usage"])} if "usage" in self.plan else {}
        if method == "task/list":
            return {"tasks": []}  # installed 1.4.20 with nothing running
        if method == "account/read":
            assert params == {}
            if isinstance(self.account, Exception):
                raise self.account
            return copy.deepcopy(self.account)
        if method == "turn/steer":
            # Installed 1.4.20: accepted only for the turn still running,
            # else commandRejected (-32030); the ack names that turn.
            assert set(params) == {"sessionId", "commandId", "expectedTurnId", "input"}
            assert uuid.UUID(params["commandId"]).version == 7
            assert params["input"] and params["input"][0]["type"] == "text"
            if (self.session["status"] != "running"
                    or params["expectedTurnId"] != self.session["activeTurnId"]):
                raise MuseRequestError(-32030)
            return {"commandId": params["commandId"], "status": "accepted",
                    "turnId": params["expectedTurnId"]}
        if method == "turn/cancel":
            assert uuid.UUID(params["commandId"]).version == 7
            assert params["turnId"] == self.session["activeTurnId"]
            return {"commandId": params["commandId"], "turnId": params["turnId"], "status": "accepted"}
        if method == "approval/listPending":
            return {"approvals": copy.deepcopy(self.approvals), "userInputs": copy.deepcopy(self.questions)}
        for operation, field in [("approval/decide", "approvalId"),
                                 ("userInput/answer", "userInputId"), ("userInput/cancel", "userInputId")]:
            if method == operation:
                assert uuid.UUID(params["commandId"]).version == 7
                assert params["sessionId"] == NATIVE_ID and params[field]
                return {"commandId": params["commandId"], field: params[field], "status": "accepted", "terminal": True}
        raise AssertionError(method)

    def complete(self, terminal="completed", error_kind=None):
        self.last_turn = {"turnId": self.session["activeTurnId"], "terminal": terminal}
        if error_kind:
            # As installed 1.4.20 ends a turn on a model the account can't use.
            self.last_turn.update(reason="synthetic host text [request_id=x]",
                                  error={"kind": error_kind, "message": "synthetic host text",
                                         "retryable": False})
        self.session.update(status="idle", activeTurnId=None)

    def drain_events(self):
        result, self.events = self.events, []
        return result

    def respond_receipt(self, ident):
        self.receipts.append(ident)

    def close(self):
        self.closed = True


@pytest.fixture
def owned():
    execution = Execution()
    chats = MuseOwnedChats(execution)
    chats.set_persistence(lambda record: None)
    return chats


def record(owned):
    return owned.create("C:\\synthetic", "Synthetic chat")


def test_create_uses_native_contract_and_checks_human_catalog(owned):
    own = record(owned)
    assert own.provider == "muse" and own.started and own.cli_session_id == NATIVE_ID
    owned.execution.profile_available = False
    with pytest.raises(MuseHistoryError, match="profile is unavailable"):
        record(owned)
    assert len([m for m, _ in owned.execution.messages if m == "session/start"]) == 1


def test_new_chat_choices_list_models_and_profiles_before_any_chat(owned):
    """New Session's choices: installed 1.4.24 answers model/list with no
    sessionId, and lists each model's tiers and default."""
    choices = owned.new_chat_choices()
    assert ("model/list", {}) in owned.execution.messages
    assert choices["models"] == (
        ("synthetic-model-a", "synthetic-model-a", ("low", "medium", "high"), "medium"),
        ("synthetic-model-b", "synthetic-model-b", ("low", "medium", "high", "max"), "max"))
    assert choices["profiles"] == ((":read-only", "Read only"), (":ask-me", "Ask me"),
                                   (":auto-review", "Auto-review"), (":unrestricted", "Unrestricted"))
    assert not any(m == "session/start" for m, _ in owned.execution.messages)


def test_create_starts_on_the_chosen_profile_and_keeps_it(owned):
    own = owned.create("C:\\synthetic", "Synthetic chat", ":read-only")
    start = next(p for m, p in owned.execution.messages if m == "session/start")
    assert start["permissionProfile"] == ":read-only"
    assert own.provider_options["muse_profile"] == ":read-only"
    assert owned.prepare(own)  # its sends check Read only, not Ask me
    plain = owned.create("C:\\synthetic", "Synthetic chat")
    assert "muse_profile" not in plain.provider_options


def test_create_refuses_an_unknown_profile(owned):
    with pytest.raises(MuseHistoryError):
        owned.create("C:\\synthetic", "Synthetic chat", ":everything")
    assert not any(m == "session/start" for m, _ in owned.execution.messages)


@pytest.mark.parametrize("cwd,title", [(" ", "Title"), ("C:\\synthetic", " ")])
def test_create_rejects_missing_folder_or_title(owned, cwd, title):
    with pytest.raises(MuseHistoryError):
        owned.create(cwd, title)
    assert not owned.execution.messages


def test_send_is_durable_before_wire_and_native_completion_is_required(owned):
    own = record(owned)
    saved = []
    owned.set_persistence(lambda item: saved.append(copy.deepcopy(item.provider_options["muse_command"])))
    key = owned.send(own, "Synthetic question")
    assert saved[0] == {"command_id": key, "turn_id": "", "state": "submitting"}
    assert saved[-1]["state"] == "running" and uuid.UUID(key).version == 7
    for _ in range(5):
        assert owned.poll(own)["state"] == "running"
    with pytest.raises(MuseHistoryError, match="has a turn running"):
        owned.send(own, "Another question")
    owned.settle(own)
    assert owned.in_flight(NATIVE_ID)
    owned.execution.complete()
    assert owned.poll(own)["state"] == "idle"
    assert not owned.in_flight(NATIVE_ID)
    assert own.provider_options["muse_command"]["state"] == "completed"
    assert owned.send(own, "Next question") != key


def test_send_refuses_without_durable_storage_and_does_not_submit(owned):
    own = record(owned)
    owned._persistence = None
    with pytest.raises(MuseHistoryError, match="save this turn before sending"):
        owned.send(own, "Synthetic question")
    assert "muse_command" not in own.provider_options
    assert not any(m == "turn/start" for m, _ in owned.execution.messages)


def test_save_failure_rolls_back_before_submission(owned):
    own = record(owned)
    owned.set_persistence(lambda item: (_ for _ in ()).throw(OSError("private detail")))
    with pytest.raises(MuseHistoryError, match="couldn't save") as error:
        owned.send(own, "Synthetic question")
    assert "private" not in str(error.value)
    assert "muse_command" not in own.provider_options
    assert not any(m == "turn/start" for m, _ in owned.execution.messages)


OTHER_TURN = "019a84c2-a1f0-7e3b-9c1e-0000000a0001"


def uncertain_send(owned):
    """A send whose outcome isn't known: written, then the connection lost."""
    own = record(owned)
    owned.execution.error = ("turn/start", MuseHistoryError("Unavailable"))
    with pytest.raises(MuseHistoryError):
        owned.send(own, "Synthetic question")
    owned.execution.error = None
    return own, own.provider_options["muse_command"]["command_id"]


def restarted_chats(owned):
    """The app started again: the send's connection is gone."""
    restarted = MuseOwnedChats(owned.execution)
    restarted.set_persistence(lambda item: None)
    return restarted


def test_ambiguous_send_stays_unknown_in_the_same_run_until_matching_terminal(owned):
    """Its connection may still deliver it, so no trace proves nothing yet."""
    own, key = uncertain_send(owned)
    assert owned.poll(own)["state"] == "unknown"
    with pytest.raises(MuseHistoryError, match="isn.t known yet"):
        owned.send(own, "Retry")
    owned.execution.last_turn = {"turnId": key, "terminal": "failed"}
    assert owned.poll(own)["state"] == "idle"
    assert own.provider_options["muse_command"]["state"] == "completed"


def test_an_unknown_send_from_before_a_restart_with_no_trace_settles_as_not_sent(owned):
    """#701 review, December 30, point 2: the app ended before the message was
    taken. Idle, nothing queued, and no item of its turn (a turn's ID is its
    command's, natively): it wasn't taken, so the chat can send again."""
    own, key = uncertain_send(owned)
    restarted = restarted_chats(owned)
    assert restarted.poll(own)["state"] == "idle"
    assert own.provider_options["muse_command"]["state"] == "rejected"
    restarted.send(own, "Synthetic question again")
    assert [m for m, _ in owned.execution.messages].count("turn/start") == 2


def test_an_unknown_send_that_ran_before_another_turn_settles_as_ended(owned):
    """It was taken and ran, then another turn ran (in Muse Code, say), so
    lastTurn is that one: its own items show it ran, and idle, it ended."""
    own, key = uncertain_send(owned)
    owned.execution.items = [
        {"kind": "userMessage", "itemId": "u-1", "turnId": key, "revision": 1,
         "status": "completed", "text": "Synthetic question"},
        {"kind": "userMessage", "itemId": "u-2", "turnId": OTHER_TURN, "revision": 1,
         "status": "completed", "text": "Synthetic other"}]
    owned.execution.last_turn = {"turnId": OTHER_TURN, "terminal": "completed"}
    restarted = restarted_chats(owned)
    assert restarted.poll(own)["state"] == "idle"
    assert own.provider_options["muse_command"]["state"] == "completed"


def test_an_unknown_send_in_a_compacted_chat_settles_as_ended_not_as_not_sent(owned):
    """A compaction keeps the messages before it with no turn IDs, so its
    turn may be in there: said as ended, never as not sent."""
    own, key = uncertain_send(owned)
    owned.execution.items = [
        {"kind": "earlierHistory", "itemId": "e-1", "revision": 1, "status": "completed",
         "earlierHistory": {"messages": [{"role": "user", "text": "Synthetic question"}]}}]
    restarted = restarted_chats(owned)
    assert restarted.poll(own)["state"] == "idle"
    assert own.provider_options["muse_command"]["state"] == "completed"


@pytest.mark.parametrize("items", [
    [],  # no trace: not sent
    [{"kind": "userMessage", "itemId": "u-1", "turnId": None, "revision": 1,
      "status": "completed", "text": "Synthetic question"}],
])
def test_a_settled_unknown_send_is_still_kept_after_a_restart(owned, items):
    """What's saved must pass the store's check, or the chat's state is lost
    when the app starts again."""
    from thechatplace.own_store import _valid_muse_options
    own, key = uncertain_send(owned)
    for item in items:
        item["turnId"] = key
    owned.execution.items = items
    restarted_chats(owned).poll(own)
    assert own.provider_options["muse_command"]["state"] in ("rejected", "completed")
    assert _valid_muse_options(own.provider_options)


def full_reads(owned):
    return sum(1 for m, p in owned.execution.messages
               if m == "session/read" and not p.get("excludeItems"))


def test_an_unknown_send_reads_the_whole_history_once_while_nothing_changes(owned):
    """A full read holds the chat's lock and can take seconds in a long chat,
    so it isn't repeated on every check while its answer can't change: only
    when Muse Code's last turn or its host does."""
    own, key = uncertain_send(owned)
    for _ in range(3):
        assert owned.poll(own)["state"] == "unknown"
    assert full_reads(owned) == 1
    owned.execution.items = [
        {"kind": "userMessage", "itemId": "u-1", "turnId": key, "revision": 1,
         "status": "completed", "text": "Synthetic question"},
        {"kind": "userMessage", "itemId": "u-2", "turnId": OTHER_TURN, "revision": 1,
         "status": "completed", "text": "Synthetic other"}]
    owned.execution.last_turn = {"turnId": OTHER_TURN, "terminal": "completed"}
    assert owned.poll(own)["state"] == "idle"  # read again: another turn ran
    # That read, and the background-work check every idle chat gets, outside
    # the chat's lock.
    assert full_reads(owned) == 3


def test_a_send_settled_as_not_sent_says_so_once(owned):
    """Not a finished turn: the window says Muse Code didn't get it, rather
    than "Muse Code finished" (terminal notSent), once."""
    own, key = uncertain_send(owned)
    restarted = restarted_chats(owned)
    first = restarted.poll(own)
    assert first["state"] == "idle" and first["terminal"] == "notSent"
    assert restarted.poll(own)["terminal"] == ""


def test_not_sent_isnt_said_of_the_next_turn_once_a_send_settled_it(owned):
    """Sending again settles the old message as not sent, then starts a turn
    that does answer: its ending is that turn's, not "notSent"."""
    own, key = uncertain_send(owned)
    restarted = restarted_chats(owned)
    restarted.send(own, "Synthetic question again")
    owned.execution.complete("completed")
    update = restarted.poll(own)
    assert update["state"] == "idle" and update["terminal"] == "completed"


@pytest.mark.parametrize("last", [None, "named without an ending"])
def test_a_turn_that_ran_with_no_known_ending_isnt_said_as_finished(owned, last):
    """Its items show it ran, but Muse Code doesn't say how it ended (its host
    was killed partway): "ended", not a finished turn."""
    own, key = uncertain_send(owned)
    owned.execution.items = [
        {"kind": "userMessage", "itemId": "u-1", "turnId": key, "revision": 1,
         "status": "completed", "text": "Synthetic question"}]
    if last:
        owned.execution.last_turn = {"turnId": key}
    update = restarted_chats(owned).poll(own)
    assert update["state"] == "idle" and update["terminal"] == "ended"


def test_the_settling_read_holds_no_lock_of_the_chats(owned):
    """A long chat takes a while to read whole, and Stop and sending in it
    mustn't wait for that (as for poll's other full read)."""
    own, key = uncertain_send(owned)
    restarted = restarted_chats(owned)
    locked = []
    answer = owned.execution.request

    def request(method, params, *, limit=None):
        if method == "session/read" and not params.get("excludeItems"):
            locked.append(("state", NATIVE_ID) in restarted._chat_locks)
        return answer(method, params, limit=limit)
    owned.execution.request = request
    assert restarted.poll(own)["state"] == "idle"
    assert locked and not locked[0]


def test_not_sent_isnt_said_of_a_turn_whose_send_failed_too(owned):
    """The new message's own send goes unknown as well (its answer lost),
    then that turn runs and finishes: its ending is "completed", not the
    old message's "notSent" (#701, third review)."""
    own, key = uncertain_send(owned)
    restarted = restarted_chats(owned)
    owned.execution.error = ("turn/start", MuseHistoryError("Unavailable"))
    with pytest.raises(MuseHistoryError):
        restarted.send(own, "Synthetic question again")
    owned.execution.error = None
    second = own.provider_options["muse_command"]["command_id"]
    assert second != key
    owned.execution.last_turn = {"turnId": second, "terminal": "completed"}
    update = restarted.poll(own)
    assert update["state"] == "idle" and update["terminal"] == "completed"


def test_not_sent_is_still_said_after_an_action_refused_before_sending(owned):
    """Settled by the check before an action that's then refused (here a
    send of a command already sent), nothing new went: the old message is
    still said as not sent (#701, fourth review)."""
    own, key = uncertain_send(owned)
    restarted = restarted_chats(owned)
    with pytest.raises(MuseHistoryError, match="already submitted"):
        restarted.send(own, "Synthetic question again", idempotency_key=key)
    update = restarted.poll(own)
    assert update["state"] == "idle" and update["terminal"] == "notSent"


def test_not_sent_is_still_said_after_a_compaction(owned):
    """A compaction isn't a turn of yours (the chat stays idle), so it
    doesn't stand in for the old message's ending, even with nothing to
    compact."""
    own, key = uncertain_send(owned)
    restarted = restarted_chats(owned)
    owned.execution.compact_status = "noop"
    with pytest.raises(MuseHistoryError, match="nothing to compact"):
        restarted.compact(own)
    update = restarted.poll(own)
    assert update["state"] == "idle" and update["terminal"] == "notSent"


@pytest.mark.parametrize("refusal", ["not sent", "request error"])
def test_not_sent_is_still_said_after_a_send_refused_as_it_went(owned, refusal):
    """Refused by the request itself, nothing went (too large, say, or a
    request Muse Code turns down): the old message is still said as not
    sent (#701, fifth review)."""
    from thechatplace.providers.muse_connection import MuseRequestNotSent
    own, key = uncertain_send(owned)
    restarted = restarted_chats(owned)
    owned.execution.error = ("turn/start", MuseRequestNotSent() if refusal == "not sent"
                             else MuseRequestError(-32602))
    with pytest.raises(MuseHistoryError):
        restarted.send(own, "Synthetic question again")
    owned.execution.error = None
    update = restarted.poll(own)
    assert update["state"] == "idle" and update["terminal"] == "notSent"


def test_not_sent_isnt_said_of_a_turn_that_ran_in_muse_code_since(owned):
    """Compact settles the old message, then answers "queued": a turn began
    in Muse Code. Once that turn ends, the old message's ending isn't said
    of it."""
    own, key = uncertain_send(owned)
    restarted = restarted_chats(owned)
    owned.execution.compact_status = "queued"
    restarted.compact(own)
    owned.execution.last_turn = {"turnId": OTHER_TURN, "terminal": "completed"}
    assert restarted.poll(own)["terminal"] != "notSent"


def test_a_compaction_means_a_turn_that_ran_has_no_reply_to_read(owned):
    """Settled as the chat's latest turn, then compacted: your message is
    folded into earlier history, so what's read after it isn't this turn's."""
    own, key = uncertain_send(owned)
    owned.execution.items = [
        {"kind": "userMessage", "itemId": "u-1", "turnId": key, "revision": 1,
         "status": "completed", "text": "Synthetic question"}]
    restarted = restarted_chats(owned)
    restarted.compact(own)
    update = restarted.poll(own)
    assert update["terminal"] == "ended" and not update.get("ran")


@pytest.mark.parametrize("later", [
    # A turn started in Muse Code by a skill or shell command: no message of
    # yours, but its own turn ID.
    [{"kind": "agentMessage", "itemId": "a-2", "turnId": OTHER_TURN, "revision": 1,
      "status": "completed", "text": "Synthetic other reply"}],
    # An item with no turn ID after your message: not surely this turn's.
    [{"kind": "agentMessage", "itemId": "a-2", "turnId": None, "revision": 1,
      "status": "completed", "text": "Synthetic unowned text"}],
    # Your message withdrawn: the reply read follows the one before it.
    [{"kind": "userMessage", "itemId": "u-1", "turnId": "SELF", "revision": 2,
      "status": "completed", "text": "Synthetic question", "retracted": True}],
])
def test_a_turn_isnt_called_the_latest_when_the_reply_read_wouldnt_be_its(owned, later):
    own, key = uncertain_send(owned)
    for item in later:
        if item["turnId"] == "SELF":
            item["turnId"] = key
    owned.execution.items = [
        {"kind": "userMessage", "itemId": "u-0", "turnId": OTHER_TURN, "revision": 1,
         "status": "completed", "text": "Synthetic earlier"},
        {"kind": "userMessage", "itemId": "u-1", "turnId": key, "revision": 1,
         "status": "completed", "text": "Synthetic question"}, *later]
    update = restarted_chats(owned).poll(own)
    assert update["terminal"] == "ended" and not update.get("ran")


def test_a_refused_message_isnt_answered_with_an_earlier_turns_reply(owned):
    """The earlier message settles as having run and being the latest, then
    the new one is refused. Its ending is still said, but no reply is read
    for it: the one there answers the earlier message (#701, sixth review)."""
    own, key = uncertain_send(owned)
    owned.execution.items = [
        {"kind": "userMessage", "itemId": "u-1", "turnId": key, "revision": 1,
         "status": "completed", "text": "Synthetic question"}]
    restarted = restarted_chats(owned)
    owned.execution.error = ("turn/start", MuseRequestError(-32602))
    with pytest.raises(MuseRequestError):
        restarted.send(own, "Synthetic question again")
    owned.execution.error = None
    update = restarted.poll(own)
    assert update["terminal"] == "ended" and not update.get("ran")


def test_a_check_during_the_settling_read_doesnt_undo_it(owned):
    """The monitor checks the chat while a send's settling read is under way.
    Nothing changed, so the read still settles the old message and the send
    goes, rather than being refused as of unknown outcome."""
    own, key = uncertain_send(owned)
    restarted = restarted_chats(owned)
    answer = owned.execution.request
    checked = []

    def request(method, params, *, limit=None):
        result = answer(method, params, limit=limit)
        if method == "session/read" and not params.get("excludeItems") and not checked:
            checked.append(True)
            quick = answer("session/read", {"sessionId": NATIVE_ID, "excludeItems": True})
            with restarted._alone(own):
                restarted._reconcile(own, quick)
        return result
    owned.execution.request = request
    restarted.send(own, "Synthetic question again")
    assert checked
    assert [m for m, _ in owned.execution.messages].count("turn/start") == 2


@pytest.mark.parametrize("items,ran", [
    # Its items are the chat's latest: what it wrote is its answer.
    ([("userMessage", "own")], True),
    # Another turn ran after it: what comes after your last message is that one's.
    ([("userMessage", "own"), ("userMessage", "other")], False),
    # Compacted: nothing of its own to read.
    ([("earlierHistory", None)], False),
    # A later item that isn't a message of yours, under a turn ID of its
    # own: what follows your last message is still this turn's.
    ([("userMessage", "own"), ("compaction", "other")], True),
])
def test_a_turn_with_no_known_ending_says_whether_its_reply_can_be_read(owned, items, ran):
    own, key = uncertain_send(owned)
    turns = {"own": key, "other": OTHER_TURN, None: None}
    owned.execution.items = [
        {"kind": kind, "itemId": f"i-{n}", "turnId": turns[turn], "revision": 1,
         "status": "completed", "text": "Synthetic"} for n, (kind, turn) in enumerate(items)]
    if any(turn == "other" for _, turn in items):
        owned.execution.last_turn = {"turnId": OTHER_TURN, "terminal": "completed"}
    update = restarted_chats(owned).poll(own)
    assert update["terminal"] == "ended" and update.get("ran", False) is ran


def test_an_unknown_send_stays_unknown_while_input_is_queued(owned):
    own, key = uncertain_send(owned)
    restarted = restarted_chats(owned)
    owned.execution.queued = [{"commandId": key}]
    assert restarted.poll(own)["state"] == "unknown"


def test_rejected_send_does_not_poison_connection_or_claim_running(owned):
    own = record(owned)
    owned.execution.error = ("turn/start", MuseRequestError(-32602))
    with pytest.raises(MuseRequestError):
        owned.send(own, "Synthetic question")
    assert not owned.in_flight(NATIVE_ID)
    assert own.provider_options["muse_command"]["state"] == "rejected"
    assert owned.poll(own)["state"] == "idle"


def test_stop_waits_for_confirmation_and_failed_stop_keeps_running(owned):
    own = record(owned)
    owned.send(own, "Synthetic question")
    owned.execution.error = ("turn/cancel", MuseHistoryError("Unavailable"))
    with pytest.raises(MuseHistoryError):
        owned.stop(own)
    assert owned.in_flight(NATIVE_ID)
    owned.execution.error = None
    owned.stop(own)
    assert owned.poll(own)["state"] == "cancelling"
    owned.execution.complete("cancelled")
    assert owned.poll(own)["state"] == "idle"


def test_the_turn_after_a_stopped_one_isnt_said_as_stopping(owned):
    """Kelly's December 30 review: the stopped turn ends and another starts
    (in Muse Code, say) before the app checks again. That turn's own state
    is what's said: waiting for you, not "Stopping" (#701)."""
    own = record(owned)
    owned.send(own, "Synthetic question")
    owned.stop(own)
    owned.execution.session.update(status="needsInput", activeTurnId=OTHER_TURN)
    assert owned.poll(own)["state"] == "waiting"


def test_a_steer_of_a_stopped_turn_is_still_stopping(owned):
    """A steer becomes its own turn after the steered one (1.4.20), so a
    stopped turn may go on as its steer's: still being stopped."""
    own = record(owned)
    owned.send(own, "Synthetic question")
    steer = owned.steer(own, "Synthetic steer")
    owned.stop(own)
    owned.execution.session.update(status="running", activeTurnId=steer)
    assert owned.poll(own)["state"] == "cancelling"


def test_prepare_only_owned_and_reopens_native_unloaded_chat(owned):
    own = record(owned)
    owned.execution.session["status"] = "notLoaded"
    assert owned.prepare(own)
    assert any(m == "session/resume" for m, _ in owned.execution.messages)
    with pytest.raises(MuseHistoryError, match="started here"):
        owned.prepare(OwnSession("foreign", "Other", "", provider="codex"))


def test_effective_auto_review_policy_blocks_send(owned):
    own = record(owned)
    owned.execution.session["permissionState"]["reviewerAuthority"] = "autoReview"
    with pytest.raises(MuseHistoryError, match="couldn't confirm"):
        owned.send(own, "Synthetic question")
    assert not any(m == "turn/start" for m, _ in owned.execution.messages)


def test_parses_exact_native_approval_and_question_without_asking_for_admissions(owned):
    own = record(owned)
    owned.execution.approvals = [approval()]
    owned.execution.questions = [question()]
    pending = owned.pending_approvals(own)
    assert [p.kind for p in pending] == ["approval", "question"]
    assert not any(m.startswith("admission/") for m, _ in owned.execution.messages)
    assert pending[0].requirement == {"approvalId": "permission-1", "sourceIndex": 2}
    assert pending[1].questions[0]["id"] == "folder"


@pytest.mark.parametrize("change", [
    lambda raw: raw.update(sessionId="another-chat"),
    lambda raw: raw.update(currentRequirementId={"approvalId": "wrong", "sourceIndex": 1}),
    lambda raw: raw.update(availableChoices=[]),
    lambda raw: raw.update(subject={}),
])
def test_malformed_permissions_fail_closed(change):
    raw = approval()
    change(raw)
    with pytest.raises(MuseHistoryError):
        approvals_from_muse({"approvals": [raw], "userInputs": []}, NATIVE_ID)


def test_native_choice_and_requirement_are_sent_and_lasting_grants_refused(owned):
    own = record(owned)
    owned.execution.approvals = [approval()]
    pending = owned.pending_approvals(own)[0]
    owned.answer(own, pending, "grant")
    method, params = owned.execution.messages[-1]
    assert method == "approval/decide" and params["choiceId"] == "grant"
    assert params["approvalId"] == pending.request_id and params["requirementId"] == pending.requirement
    assert "decision" not in params
    with pytest.raises(MuseHistoryError, match="one-time"):
        owned.answer(own, pending, "keep")
    owned.execution.approvals[0]["currentRequirementId"]["sourceIndex"] = 3
    with pytest.raises(MuseHistoryError, match="changed"):
        owned.answer(own, pending, "grant")


def test_question_submits_actual_answer_and_cancellation_is_distinct(owned):
    own = record(owned)
    owned.execution.questions = [question()]
    request = owned.pending_approvals(own)[0]
    with pytest.raises(MuseHistoryError, match="Answer each"):
        owned.answer(own, request, "allow")
    answers = [{"questionId": "folder", "selectedLabel": "Two"}]
    owned.answer(own, request, "answer", answers)
    method, params = owned.execution.messages[-1]
    assert method == "userInput/answer" and params["answers"] == answers
    assert "answer" not in params and "cancelled" not in params
    owned.answer(own, request, "deny")
    assert owned.execution.messages[-1][0] == "userInput/cancel"


@pytest.mark.parametrize("answers", [
    [{"questionId": "wrong", "freeText": "Text"}],
    [{"questionId": "folder", "selectedLabel": "Invented"}],
    [{"questionId": "folder", "freeText": "x" * 501}],
    [{"questionId": "folder", "selectedLabels": ["One"]}],
    [{"questionId": "folder", "freeText": "Text", "selectedLabel": "One"}],
])
def test_invalid_question_answers_are_not_sent(owned, answers):
    own = record(owned)
    owned.execution.questions = [question()]
    request = owned.pending_approvals(own)[0]
    with pytest.raises(MuseHistoryError):
        owned.answer(own, request, "answer", answers)
    assert not any(m == "userInput/answer" for m, _ in owned.execution.messages)


def test_server_request_receipt_is_sent_only_after_request_recorded(owned):
    own = record(owned)
    owned.execution.approvals = [approval()]
    owned.execution.events = [{"jsonrpc": "2.0", "method": "approval/request", "id": "server-1", "params": approval()}]
    assert owned.poll(own)["pending"]
    assert owned.execution.receipts == ["server-1"]
    assert owned.poll(own)["pending"]
    assert owned.execution.receipts == ["server-1"]


def test_history_and_foreign_actions_remain_read_only(owned):
    provider = MuseProvider(connection=Execution(), execution=owned.execution)
    provider.set_owned_persistence(lambda record: None)
    foreign = session_from_muse({"sessionId": NATIVE_ID, "name": "Synthetic foreign chat"})
    assert provider.capabilities(foreign) == SessionCapabilities(usage=True, fork=True, changes=True)  # reads, and Continue Here (#701)
    own = provider.create_owned("C:\\synthetic", "Synthetic own chat")
    assert provider.capabilities(own.to_info()) == SessionCapabilities(send=True, approvals=True, steer=True, aside=True, attachments=True, usage=True, changes=True)
    assert provider.open_reader(foreign).connection is provider.connection
    assert provider.open_reader(own.to_info()).connection is owned.execution
    provider.close()


def test_unavailable_execution_never_creates(owned):
    provider = MuseProvider(connection=Execution())
    assert not provider.can_create()
    with pytest.raises(MuseHistoryError, match="unavailable"):
        provider.create_owned("C:\\synthetic", "Synthetic chat")
    provider.close()


def test_running_turn_polls_as_running_when_admissions_need_a_capability(owned):
    """Native 1.4.20 on Windows: admission/listPending answers
    capabilityRequired (-32010) because peerMessaging isn't granted. That
    must not turn a running turn into "unknown, execution unavailable"."""
    chat = record(owned)
    owned.send(chat, "Synthetic message")
    owned.execution.approvals = [approval()]
    polled = owned.poll(chat)
    assert polled["state"] == "waiting"
    assert [p.kind for p in polled["pending"]] == ["approval"]
    assert polled["notice"] == ""
    assert not any(m.startswith("admission/") for m, _ in owned.execution.messages)


def native_shell_approval():
    """Shaped like the request installed 1.4.20 sent for a network command:
    Reject is decision "abort", and the only lasting choice is a saved rule."""
    return {"sessionId": NATIVE_ID, "approvalId": "permission-2", "toolName": "powershell",
            "rawArgs": "Synthetic arguments",
            "subject": {"kind": "shell", "command": "synthetic-tool --flag"},
            "currentRequirementId": {"approvalId": "permission-2", "sourceIndex": 0},
            "availableChoices": [
                {"choiceId": "allow_once", "label": "Allow once", "decision": "approved", "scope": "once"},
                {"choiceId": "allow_local_prefix", "label": "Always allow in this workspace: synthetic-tool ...",
                 "decision": "approvedPolicyAmendment", "scope": "localPersistent",
                 "rulePreview": "Always allow in this workspace: synthetic-tool ..."},
                {"choiceId": "abort", "label": "Reject", "decision": "abort", "scope": "once",
                 "acceptsFeedback": True}],
            "protectedWrite": False, "judgeEscalated": False}


@pytest.mark.parametrize("decision,choice", [("deny", "abort"), ("allow", "allow_once"), ("abort", "abort")])
def test_native_shell_approval_decisions_reach_muse(owned, decision, choice):
    own = record(owned)
    owned.execution.approvals = [native_shell_approval()]
    request = owned.pending_approvals(own)[0]
    owned.answer(own, request, decision)
    method, params = owned.execution.messages[-1]
    assert method == "approval/decide" and params["choiceId"] == choice
    assert params["requirementId"] == {"approvalId": "permission-2", "sourceIndex": 0}


def test_deny_prefers_a_plain_denial_over_ending_the_turn(owned):
    raw = native_shell_approval()
    raw["availableChoices"].append({"choiceId": "reject", "label": "Deny", "decision": "denied", "scope": "once"})
    own = record(owned)
    owned.execution.approvals = [raw]
    owned.answer(own, owned.pending_approvals(own)[0], "deny")
    assert owned.execution.messages[-1][1]["choiceId"] == "reject"


def test_saved_rule_choice_is_never_sent(owned):
    own = record(owned)
    owned.execution.approvals = [native_shell_approval()]
    with pytest.raises(MuseHistoryError):
        owned.answer(own, owned.pending_approvals(own)[0], "allow_local_prefix")
    assert not any(m == "approval/decide" for m, _ in owned.execution.messages)


@pytest.mark.parametrize("terminal", ["completed", "cancelled", "failed"])
def test_poll_reports_how_the_native_turn_ended(owned, terminal):
    """Native 1.4.20 reports a stopped turn as lastTurn.terminal "cancelled";
    the window must not hear that as finished."""
    own = record(owned)
    owned.send(own, "Synthetic question")
    if terminal == "cancelled":
        owned.stop(own)
    owned.execution.complete(terminal)
    polled = owned.poll(own)
    assert polled["state"] == "idle" and polled["terminal"] == terminal
    assert own.provider_options["muse_command"]["terminal"] == terminal


@pytest.mark.parametrize("terminal", ["completed", "cancelled"])
def test_turn_end_saves_through_the_real_store(tmp_path, terminal):
    """The window saves through OwnSessionStore, which validates every key.
    A save it refused made poll() report "execution unavailable" for every
    completed turn, so exercise the real store, not a do-nothing callback."""
    from thechatplace.own_store import OwnSessionStore
    store = OwnSessionStore(tmp_path / "sessions.json")
    chats = MuseOwnedChats(Execution())
    chats.set_persistence(lambda item: store.update(
        item.cli_session_id, provider="muse", provider_options=dict(item.provider_options)))
    own = record(chats)
    store.add(own)
    chats.send(own, "Synthetic question")
    if terminal == "cancelled":
        chats.stop(own)
    chats.execution.complete(terminal)
    polled = chats.poll(own)
    assert polled["state"] == "idle" and polled["notice"] == ""
    saved = OwnSessionStore(tmp_path / "sessions.json").get(NATIVE_ID, "muse")
    assert saved.provider_options["muse_command"]["terminal"] == terminal


def test_a_failed_save_says_so_instead_of_execution_unavailable(owned):
    own = record(owned)
    owned.send(own, "Synthetic question")
    owned.execution.complete()
    def refuse(item):
        raise ValueError("refused")
    owned.set_persistence(refuse)
    polled = owned.poll(own)
    assert polled["state"] == "unknown"
    assert "couldn't save" in polled["notice"] and "unavailable" not in polled["notice"]


def test_stop_says_whether_anything_was_running(owned):
    """The window words Stop from Muse's answer, not its own guess."""
    own = record(owned)
    assert owned.stop(own) == "idle"
    assert not any(m == "turn/cancel" for m, _ in owned.execution.messages)
    owned.send(own, "Synthetic question")
    assert owned.stop(own) == "cancelling"



def test_steer_reaches_the_running_turn_and_its_turn_counts_as_the_end(owned):
    """Native 1.4.20 records a steer as its own turn, id = the steer's
    commandId, after the steered one: that turn ending ends the chat's turn."""
    own = record(owned)
    saved = []
    owned.set_persistence(lambda item: saved.append(copy.deepcopy(item.provider_options["muse_command"])))
    owned.send(own, "Synthetic question")
    turn = owned.execution.session["activeTurnId"]
    steer = owned.steer(own, "Synthetic change of plan")
    method, params = owned.execution.messages[-1]
    assert method == "turn/steer" and params["expectedTurnId"] == turn
    assert params["input"] == [{"type": "text", "text": "Synthetic change of plan"}]
    assert steer in saved[-1]["steers"]  # saved before it went
    owned.execution.last_turn = {"turnId": steer, "terminal": "completed"}
    owned.execution.session.update(status="idle", activeTurnId=None)
    polled = owned.poll(own)
    assert polled["state"] == "idle" and polled["terminal"] == "completed"


def test_a_late_steer_is_refused_and_forgotten(owned):
    own = record(owned)
    owned.send(own, "Synthetic question")
    # Read as running, ended before the steer arrived: Muse refuses it.
    owned.execution.error = ("turn/steer", MuseRequestError(-32030))
    with pytest.raises(MuseHistoryError, match="already ended"):
        owned.steer(own, "Synthetic change of plan")
    assert not own.provider_options["muse_command"].get("steers")


def test_steer_needs_a_running_turn_and_sends_nothing_otherwise(owned):
    own = record(owned)
    with pytest.raises(MuseHistoryError, match="no turn running"):
        owned.steer(own, "Synthetic change of plan")
    assert not any(m == "turn/steer" for m, _ in owned.execution.messages)


def test_steer_is_a_capability_of_chats_started_here_only(owned):
    provider = MuseProvider(connection=object(), execution=owned.execution)
    own_info = record(owned).to_info()
    foreign = session_from_muse({"sessionId": "external-1", "name": "Synthetic"})
    assert provider.capabilities(own_info).steer is True
    assert provider.capabilities(foreign).steer is False


def test_muse_reasons_reach_the_window():
    """The window shows a worker's error only through safe_reason. Muse's
    messages are all the app's own words (MuseRequestError keeps just the
    code), so they're shown; without this every Muse refusal became generic."""
    from thechatplace.codex_diagnostics import safe_reason
    assert safe_reason(MuseHistoryError("That turn has already ended.")) == "That turn has already ended."
    assert safe_reason(MuseRequestError(-32030)) == str(MuseRequestError(-32030))
    assert safe_reason(MuseHistoryError("x" * 1001)) == ""
    assert safe_reason(MuseHistoryError("line\nbreak")) == ""



def test_models_lists_the_catalog_with_this_chats_model_marked(owned):
    own = record(owned)
    assert owned.models(own) == (("synthetic-model-a", "synthetic-model-a", False),
                                 ("synthetic-model-b", "synthetic-model-b", True))
    assert ("model/list", {"sessionId": NATIVE_ID}) in owned.execution.messages


def test_set_model_sends_the_catalog_entry_and_confirms_it(owned):
    own = record(owned)
    assert owned.set_model(own, "synthetic-model-a") == ("synthetic-model-a", "")
    method, params = [m for m in owned.execution.messages if m[0] == "session/setModel"][0]
    assert params["sessionId"] == NATIVE_ID
    assert params["model"] == {"modelId": "synthetic-model-a", "providerId": "meta", "profileId": "tbh"}
    assert owned.execution.session["modelId"] == "synthetic-model-a"


def test_set_model_refuses_a_model_muse_does_not_list(owned):
    """Installed 1.4.20 took "not-a-model" and kept it, leaving the chat with
    no usable model: only a listed id is ever sent."""
    own = record(owned)
    with pytest.raises(MuseHistoryError, match="doesn't offer"):
        owned.set_model(own, "not-a-model")
    assert not any(m == "session/setModel" for m, _ in owned.execution.messages)


def test_set_model_reports_a_change_muse_did_not_make(owned, monkeypatch):
    own = record(owned)
    answer = owned.execution.request
    def ignore_set(method, params, *, limit=None):
        if method == "session/setModel":
            owned.execution.messages.append((method, params))
            return {"commandId": params["commandId"], "status": "accepted"}
        return answer(method, params)
    monkeypatch.setattr(owned.execution, "request", ignore_set)
    with pytest.raises(MuseHistoryError, match="didn't confirm"):
        owned.set_model(own, "synthetic-model-a")



def test_poll_says_why_a_turn_failed_by_kind_never_host_text(owned):
    own = record(owned)
    owned.send(own, "Synthetic question")
    owned.execution.complete("failed", error_kind="modelError")
    polled = owned.poll(own)
    assert polled["terminal"] == "failed" and polled["failure"] == "modelError"
    assert "synthetic host text" not in repr(polled)


def test_a_finished_turn_reports_no_failure(owned):
    own = record(owned)
    owned.send(own, "Synthetic question")
    owned.execution.complete()
    assert owned.poll(own)["failure"] == ""



def test_efforts_offer_this_models_tiers_and_say_its_default_until_one_is_set(owned):
    own = record(owned)
    choices, now = owned.efforts(own)
    assert choices == (("low", "low"), ("medium", "medium"), ("high", "high"), ("max", "maximum"))
    assert now == "max"  # synthetic-model-b's default; none set yet


def test_set_effort_sends_a_tier_this_model_offers_and_confirms_it(owned):
    own = record(owned)
    assert owned.set_effort(own, "low") == "low"
    assert "session/setReasoningEffort" in [m for m, _ in owned.execution.messages]
    assert owned.efforts(own)[1] == "low"


def test_set_effort_refuses_a_tier_the_model_does_not_offer(owned):
    """Installed 1.4.20 took "max" for a model without it; the next turn failed."""
    own = record(owned)
    owned.execution.session["modelId"] = "synthetic-model-a"
    with pytest.raises(MuseHistoryError, match="doesn't offer"):
        owned.set_effort(own, "max")
    assert not any(m == "session/setReasoningEffort" for m, _ in owned.execution.messages)


def test_the_latest_effort_is_found_pages_back(owned):
    own = record(owned)
    owned.set_effort(own, "high")
    owned.execution.view += [{"method": "item/delta", "params": {}}] * 450
    assert owned.efforts(own)[1] == "high"


def test_an_effort_beyond_the_page_bound_is_unknown(owned):
    own = record(owned)
    owned.set_effort(own, "high")
    owned.execution.view += [{"method": "item/delta", "params": {}}] * 2001
    assert owned.efforts(own)[1] is None


def test_changing_to_a_model_without_the_chats_effort_sets_its_default(owned):
    """Otherwise every turn after the switch would fail (seen natively)."""
    own = record(owned)
    owned.set_effort(own, "max")
    label, note = owned.set_model(own, "synthetic-model-a")
    assert label == "synthetic-model-a"
    assert owned.efforts(own)[1] == "medium"
    assert "medium" in note and "maximum" in note


def test_changing_model_keeps_an_effort_the_new_model_offers(owned):
    own = record(owned)
    owned.set_effort(own, "low")
    label, note = owned.set_model(own, "synthetic-model-a")
    assert note == "" and owned.efforts(own)[1] == "low"



def test_skills_lists_this_chats_skills(owned):
    own = record(owned)
    assert owned.skills(own) == (
        {"name": "synthetic-plan", "description": "Plan a synthetic change.", "argumentHint": "",
         "source": "bundled"},
        {"name": "acme:deploy", "description": "Deploy synthetically.", "argumentHint": "[target]",
         "source": "plugin"})


def _started(owned):
    return [p for m, p in owned.execution.messages if m == "turn/start"][-1]["input"]


@pytest.mark.parametrize("text,expected", [
    ("/synthetic-plan Outline it briefly.",
     [{"type": "skill", "selector": "synthetic-plan", "source": "bundled", "arguments": "Outline it briefly."}]),
    ("/acme:deploy\nstaging", [{"type": "skill", "selector": "acme:deploy", "source": "plugin",
                                 "arguments": "staging"}]),
    ("/synthetic-plan", [{"type": "skill", "selector": "synthetic-plan", "source": "bundled"}]),
    # Not a listed skill, or not at the start: sent as you typed it (as Muse does).
    ("/not-a-skill hello", [{"type": "text", "text": "/not-a-skill hello"}]),
    ("Use /synthetic-plan here", [{"type": "text", "text": "Use /synthetic-plan here"}]),
])
def test_a_message_starting_with_a_listed_skill_invokes_it(owned, text, expected):
    """Installed 1.4.20 passes "/name" in a text part to the model as words;
    only a skill part invokes the skill."""
    own = record(owned)
    owned.send(own, text)
    assert _started(owned) == expected


def test_only_a_slash_message_reads_the_skill_list(owned):
    own = record(owned)
    owned.send(own, "Plain synthetic message")
    assert not any(m == "skill/list" for m, _ in owned.execution.messages)


def test_a_skill_gone_since_listing_says_so(owned, monkeypatch):
    own = record(owned)
    listed = copy.deepcopy(owned.execution.skills)
    answer = owned.execution.request
    def stale_list(method, params, *, limit=None):
        if method == "skill/list":
            owned.execution.messages.append((method, params))
            return {"skills": listed}
        return answer(method, params)
    monkeypatch.setattr(owned.execution, "request", stale_list)
    owned.execution.skills = []  # removed in Muse after the list was read
    with pytest.raises(MuseHistoryError, match="doesn't have that skill"):
        owned.send(own, "/synthetic-plan Go")
    assert own.provider_options["muse_command"]["state"] == "rejected"



def test_modes_list_muses_profiles_with_this_chats_marked(owned):
    own = record(owned)
    choices, now = owned.modes(own)
    assert choices == ((":read-only", "Read only"), (":ask-me", "Ask me"),
                       (":auto-review", "Auto-review"), (":unrestricted", "Unrestricted"))
    assert now == ":ask-me"


@pytest.mark.parametrize("profile", [":read-only", ":auto-review", ":unrestricted", ":ask-me"])
def test_set_mode_switches_saves_and_sends_still_work(owned, profile):
    own = record(owned)
    assert owned.set_mode(own, profile) == LABELS[profile]
    assert own.provider_options["muse_profile"] == profile
    assert ("session/setPermissionProfile" in [m for m, _ in owned.execution.messages])
    owned.send(own, "Synthetic question")  # the saved profile is what Muse reports
    assert owned.modes(own)[1] == profile


def test_a_profile_muse_does_not_report_stops_sending(owned):
    """Muse's effective policy must match the chat's saved choice."""
    own = record(owned)
    owned.set_mode(own, ":read-only")
    owned.execution.session.update(policy(":unrestricted"))  # changed behind the app's back
    with pytest.raises(MuseHistoryError, match="couldn't confirm"):
        owned.send(own, "Synthetic question")
    assert not any(m == "turn/start" for m, _ in owned.execution.messages)


def test_reopening_uses_the_saved_profile(owned):
    """After a restart Muse reports no profile until the chat is reopened,
    and reopening sets whichever one the app passes."""
    own = record(owned)
    owned.set_mode(own, ":read-only")
    owned.execution.session["status"] = "notLoaded"
    owned.prepare(own)
    assert owned.execution.resumed_with == ":read-only"


def test_set_mode_refuses_a_profile_muse_does_not_list(owned):
    own = record(owned)
    with pytest.raises(MuseHistoryError, match="doesn't offer"):
        owned.set_mode(own, ":made-up")
    assert not any(m == "session/setPermissionProfile" for m, _ in owned.execution.messages)


def test_a_change_muse_did_not_make_is_not_saved(owned):
    own = record(owned)
    owned.execution.ignore_profile = True
    with pytest.raises(MuseHistoryError, match="didn't confirm"):
        owned.set_mode(own, ":unrestricted")
    assert "muse_profile" not in own.provider_options


def workflow_item(status, revision=2, ident="synthetic-workflow"):
    """Shaped like installed 1.4.24's workflow item (text synthetic)."""
    return {"itemId": ident, "kind": "workflow", "turnId": "turn-1", "revision": revision,
            "status": status, "recordedAt": "2026-11-20T15:59:07Z",
            "fallbackText": "Workflow: synthetic-review", "workflowRunId": "run-1",
            "children": [{"childId": "child-1", "attempt": 1, "status": "started"}]}


def test_an_idle_chat_with_a_running_workflow_has_background_work(owned):
    """Muse 1.4.24 ends the turn that starts a workflow; its sub-agents then
    ask permission on this chat, and Muse replies again with the results.
    The window keeps watching only while poll() says so."""
    own = record(owned)
    owned.send(own, "Synthetic review request")
    owned.execution.items = [workflow_item("inProgress")]
    owned.execution.complete("completed")
    polled = owned.poll(own)
    assert polled["state"] == "idle" and polled["background"] is True
    owned.execution.items = [workflow_item("inProgress"), workflow_item("completed", revision=5)]
    assert owned.poll(own)["background"] is False  # the newest revision decides


def test_a_running_turn_reads_no_history_for_background_work(owned):
    own = record(owned)
    owned.send(own, "Synthetic question")
    owned.execution.items = [workflow_item("inProgress")]
    before = len(owned.execution.messages)
    polled = owned.poll(own)
    assert polled["state"] == "running" and polled["background"] is False
    reads = [p for m, p in owned.execution.messages[before:] if m == "session/read"]
    assert reads and all(p["excludeItems"] for p in reads)


def test_a_sub_agents_request_on_the_parent_is_offered_like_the_chats_own(owned):
    """Installed 1.4.24 lists a workflow sub-agent's request on the parent
    chat, with subagentOrigin; the parent's sessionId, so the same answer."""
    own = record(owned)
    raw = approval()
    raw["subagentOrigin"] = {"subagentId": "sub-1", "childSessionId": "child-1", "childRunId": "run-1"}
    owned.execution.approvals = [raw]
    pending = owned.pending_approvals(own)
    assert [(p.kind, p.summary) for p in pending] == [("approval", "Synthetic command")]


# -- Usage and Context (#701), shapes as installed 1.4.24 sends them -------------

CONTEXT = {"sessionId": NATIVE_ID, "windowTokens": 1007997, "usedTokens": 47956,
           "pressure": "normal"}
TOKENS = {"sessionId": NATIVE_ID, "turnId": "turn-1", "modelId": "synthetic-model-b",
          "usage": {"inputTokens": 47478, "outputTokens": 294, "cachedTokens": 32625,
                    "cacheWriteTokens": 0, "cacheReadTokens": 32625, "reasoningTokens": 60}}


def usage_provider(owned):
    provider = MuseProvider(connection=Execution(), execution=owned.execution)
    provider.set_owned_persistence(lambda record: None)
    return provider


def test_usage_for_a_chat_started_here_reads_its_view_and_the_plan(owned):
    provider = usage_provider(owned)
    own = provider.create_owned("C:\\synthetic", "Synthetic own chat")
    owned.execution.view +=[{"method": "session/tokenUsage", "params": TOKENS},
                             {"method": "session/contextUsage", "params": CONTEXT},
                             {"method": "session/approvalModeChanged", "params": {}}]
    sent_before = len(owned.execution.messages)
    assert provider.usage_lines(own.to_info()) == [
        "Context 5% full: 47,956 of 1,007,997 tokens, normal.",
        "Last turn: 47,478 input (32,625 cached), 294 output, 60 reasoning tokens.",
        "Muse Code plan: Synthetic Tier, active.",
        "Muse Code usage limits: not reported."]
    methods = [m for m, _ in owned.execution.messages[sent_before:]]
    # Read only: no resume, no turn, nothing changed.
    assert set(methods) == {"view/page", "usage/refresh"}
    provider.close()


def test_usage_for_a_chat_started_in_muse_code_never_reads_it(owned):
    """As Copilot's read-only chats: the plan's lines, and context said to be
    known only for chats started here; the chat itself isn't touched."""
    provider = usage_provider(owned)
    foreign = session_from_muse({"sessionId": NATIVE_ID, "name": "Synthetic foreign chat"})
    assert provider.usage_lines(foreign) == [
        "Context: known only for chats started in The Chat Place.",
        "Muse Code plan: Synthetic Tier, active.",
        "Muse Code usage limits: not reported."]
    assert [m for m, _ in owned.execution.messages] == ["usage/refresh"]
    provider.close()


def test_usage_plan_is_kept_a_minute_and_read_when_refresh_is_refused(owned, monkeypatch):
    from thechatplace.providers import muse as muse_module
    provider = usage_provider(owned)
    foreign = session_from_muse({"sessionId": NATIVE_ID, "name": "Synthetic foreign chat"})
    clock = [1000.0]
    monkeypatch.setattr(muse_module.time, "monotonic", lambda: clock[0])
    provider.usage_lines(foreign)
    provider.usage_lines(foreign)
    assert [m for m, _ in owned.execution.messages].count("usage/refresh") == 1
    clock[0] += 61
    owned.execution.refresh_refused = True
    owned.execution.plan["usage"] = {"window": {"usedPercent": 25, "windowDurationMins": 300},
                                     "weekly": {"usedPercent": 10.5}}
    # usage/read has no tier: the last refresh's is kept with it.
    assert provider.usage_lines(foreign)[1:] == [
        "Muse Code plan: Synthetic Tier, active.",
        "5-hour limit: 25% used, 75% remaining.", "Weekly limit: 10.5% used, 89.5% remaining."]
    provider.close()


def test_usage_without_muse_code_execution_still_opens(owned):
    provider = MuseProvider(connection=Execution())
    foreign = session_from_muse({"sessionId": NATIVE_ID, "name": "Synthetic foreign chat"})
    assert provider.usage_lines(foreign)[-1].startswith("Muse Code plan usage isn't available.")
    provider.close()


def test_turn_reply_is_what_muse_said_after_the_last_message(owned):
    """An agent conversation hands on the ended turn's reply (#701): every
    reply after the last message Muse Code was sent, not an earlier turn's."""
    own = record(owned)
    def said(kind, ident, text):
        return {"kind": kind, "itemId": ident, "turnId": "t", "revision": 1,
                "status": "completed", "text": text}
    owned.execution.items = [
        said("userMessage", "u1", "Synthetic first message."),
        said("agentMessage", "a1", "An earlier turn's reply."),
        said("userMessage", "u2", "Synthetic second message."),
        said("agentMessage", "a2", "Checked the change."),
        said("agentMessage", "a3", "Looks right.\nDONE")]
    assert owned.turn_reply(own) == "Checked the change.\n\nLooks right.\nDONE"
    owned.execution.items = [said("userMessage", "u1", "Nothing answered yet.")]
    assert owned.turn_reply(own) == ""


def test_turn_result_has_the_files_only_that_turn_changed(owned):
    """A member's reply goes on with the files its turn changed (#701)."""
    import json
    own = record(owned)
    owned.execution.session["workspaceRoot"] = "synthetic-work"

    def edit(ident, path):
        return {"kind": "toolCall", "itemId": ident, "turnId": "t", "revision": 1,
                "status": "completed", "tool": "edit_file", "visibleOutput": "edited",
                "args": json.dumps({"path": path, "find": "a", "replace": "b"})}
    def said(kind, ident, text):
        return {"kind": kind, "itemId": ident, "turnId": "t", "revision": 1,
                "status": "completed", "text": text}
    owned.execution.items = [
        said("userMessage", "u1", "First."), edit("e1", "old.txt"),
        said("userMessage", "u2", "Second."), edit("e2", "a.txt"), edit("e3", "b.txt"),
        edit("e4", "a.txt"), said("agentMessage", "r2", "Done.")]
    result = owned.turn_result(own)
    assert result["reply"] == "Done."
    import os
    assert result["files"] == (os.path.normpath("synthetic-work/a.txt"),
                               os.path.normpath("synthetic-work/b.txt"))


# -- compacting (#701), as installed 1.4.24 does it ----------------------------------------


def test_compact_is_asked_and_its_new_compaction_followed(owned):
    own = record(owned)
    owned.execution.items = [{"kind": "compaction", "itemId": "old", "turnId": None, "revision": 1,
                              "status": "completed", "fallbackText": "Earlier."}]
    before = owned.compact(own)
    assert before == ("old",)
    assert [m for m, _ in owned.execution.messages].count("session/compact") == 1
    assert owned.compaction_state(own, before) == "inProgress"  # not the old one's
    owned.execution.items[-1]["status"] = "completed"
    assert owned.compaction_state(own, before) == "completed"


def test_compact_waits_for_a_running_turn(owned):
    own = record(owned)
    owned.send(own, "Synthetic question")
    with pytest.raises(MuseHistoryError, match="Compact it once the turn ends"):
        owned.compact(own)
    assert not any(m == "session/compact" for m, _ in owned.execution.messages)


def test_a_compacted_chat_reads_its_earlier_messages_and_says_what_wasnt_kept():
    from thechatplace.providers.muse import EARLIER_TOOLS_NOTE, transcript_from_muse
    from thechatplace.transcript import ASSISTANT, COMPACTION, EVENT, USER
    items = [{"kind": "earlierHistory", "itemId": "e", "turnId": None, "revision": 1,
              "status": "completed", "fallbackText": "Earlier history.",
              "earlierHistory": {"messages": [
                  {"role": "user", "text": "Make notes."}, {"role": "assistant", "text": "Made them."},
                  {"role": "user", "text": "Check them."}, {"role": "assistant", "text": "Fine."}]}},
             {"kind": "compaction", "itemId": "c", "turnId": None, "revision": 1,
              "status": "completed", "fallbackText": "Compacted."}]
    result = {"session": {"sessionId": NATIVE_ID}, "viewCursor": "v:1",
              "history": {"mode": "inline", "snapshot": None, "items": items}}
    transcript = transcript_from_muse(result, NATIVE_ID)
    assert [(m.kind, m.text) for m in transcript.messages] == [
        (USER, "Make notes."), (ASSISTANT, "Made them."), (USER, "Check them."), (ASSISTANT, "Fine."),
        (EVENT, EARLIER_TOOLS_NOTE), (COMPACTION, "Compacted.")]
    assert transcript.turns == 2 and transcript.unreadable_lines == 0


# -- opening a long chat doesn't hold up the others (#701) -----------------------------------

class SlowOpen(Execution):
    """session/resume takes a while, as installed 1.4.25's did for a 17-turn
    chat (18 to 21 seconds); ``opening`` is set while it's under way."""

    def __init__(self):
        super().__init__()
        self.opening, self.release = threading.Event(), threading.Event()

    def request(self, method, params, *, limit=None):
        if method == "session/resume":
            self.opening.set()
            assert self.release.wait(5)
        return super().request(method, params)


def test_a_chat_opening_doesnt_hold_the_lock_every_chat_shares():
    execution = SlowOpen()
    chats = MuseOwnedChats(execution)
    chats.set_persistence(lambda record: None)
    own = record(chats)
    execution.session["status"] = "notLoaded"
    opener = threading.Thread(target=lambda: chats.prepare(own))
    opener.start()
    try:
        assert execution.opening.wait(5)
        # Another chat's Stop, poll or answer takes the shared lock meanwhile.
        took = threading.Event()
        def other():
            with chats._lock:
                took.set()
        threading.Thread(target=other).start()
        assert took.wait(1)
    finally:
        execution.release.set()
        opener.join(5)
    assert [m for m, _ in execution.messages].count("session/resume") == 1  # opened once


def test_stop_never_opens_a_chat_no_host_has_open(owned):
    own = record(owned)
    owned.execution.session["status"] = "notLoaded"
    owned.execution.messages.clear()
    assert owned.stop(own) == "idle"
    assert not any(m in ("session/resume", "turn/cancel") for m, _ in owned.execution.messages)


def test_a_stop_while_a_send_opens_the_chat_stops_the_turn_it_starts():
    """Stop waits for a send still opening its chat, then cancels the turn
    that send started: answering "nothing running" lost the Stop (#701)."""
    execution = SlowOpen()
    chats = MuseOwnedChats(execution)
    chats.set_persistence(lambda record: None)
    own = record(chats)
    execution.session["status"] = "notLoaded"
    sender = threading.Thread(target=lambda: chats.send(own, "Synthetic question"))
    sender.start()
    assert execution.opening.wait(5)
    stopped = []
    stopper = threading.Thread(target=lambda: stopped.append(chats.stop(own)))
    stopper.start()
    stopper.join(.2)
    assert stopper.is_alive()  # waiting for the send, not answering "idle"
    execution.release.set()
    sender.join(5)
    stopper.join(5)
    assert stopped == ["cancelling"]
    assert [m for m, _ in execution.messages].index("turn/start") < \
        [m for m, _ in execution.messages].index("turn/cancel")


def test_a_second_action_on_an_opening_chat_doesnt_hold_the_shared_lock():
    execution = SlowOpen()
    chats = MuseOwnedChats(execution)
    chats.set_persistence(lambda record: None)
    own = record(chats)
    execution.session["status"] = "notLoaded"
    first = threading.Thread(target=lambda: chats.prepare(own))
    first.start()
    try:
        assert execution.opening.wait(5)
        second = threading.Thread(target=lambda: chats.tasks(own))  # same chat
        second.start()
        second.join(.2)
        assert second.is_alive()
        took = threading.Event()
        threading.Thread(target=lambda: (chats._lock.acquire(), took.set(), chats._lock.release())).start()
        assert took.wait(1)  # another chat's poll or Stop goes on
    finally:
        execution.release.set()
        first.join(5)
        second.join(5)
    assert chats._chat_locks == {}  # forgotten once nothing holds them


def test_an_open_chat_is_used_without_looking_up_its_profile(owned):
    """The profile is looked up only to open a chat: an open one's actions
    make one status read, and go on if the profile list says otherwise (#701)."""
    own = record(owned)
    owned.execution.messages.clear()
    owned.execution.profile_available = False  # Ask me not offered just now
    owned.tasks(own)
    methods = [m for m, _ in owned.execution.messages]
    assert "permissionProfile/list" not in methods and methods.count("session/read") == 1


def test_a_bad_record_gets_the_apps_own_message(owned):
    for action in (lambda: owned.send(None, "Synthetic"), lambda: owned.stop(None),
                   lambda: owned.tasks(None), lambda: owned.prepare(None), lambda: owned.poll(None)):
        with pytest.raises(MuseHistoryError, match="Not a Muse Code chat started here"):
            action()


def test_sending_checks_the_profile_is_still_offered_even_on_an_open_chat(owned):
    own = record(owned)
    owned.execution.profile_available = False  # Ask me not offered just now
    with pytest.raises(MuseHistoryError, match="unavailable"):
        owned.send(own, "Synthetic question")
    assert not any(m == "turn/start" for m, _ in owned.execution.messages)


def test_stop_reads_an_open_chat_once(owned):
    own = record(owned)
    owned.execution.messages.clear()
    assert owned.stop(own) == "idle"
    assert [m for m, _ in owned.execution.messages].count("session/read") == 1


class FullReadSlow(Execution):
    """A full read (the whole history) takes a while."""

    def __init__(self):
        super().__init__()
        self.reading, self.release = threading.Event(), threading.Event()

    def request(self, method, params, *, limit=None):
        if method == "session/read" and params.get("excludeItems") is False:
            self.reading.set()
            assert self.release.wait(5)
        return super().request(method, params)


def test_polling_reads_the_whole_history_outside_the_shared_lock():
    execution = FullReadSlow()
    chats = MuseOwnedChats(execution)
    chats.set_persistence(lambda record: None)
    own = record(chats)
    poller = threading.Thread(target=lambda: chats.poll(own))
    poller.start()
    try:
        assert execution.reading.wait(5)
        took = threading.Event()
        threading.Thread(target=lambda: (chats._lock.acquire(), took.set(), chats._lock.release())).start()
        assert took.wait(1)  # another chat's Stop or answer goes on
    finally:
        execution.release.set()
        poller.join(5)


class Limits(Execution):
    """A connection that takes a request's own limit, and notes it."""

    def __init__(self):
        super().__init__()
        self.limits = []

    def request(self, method, params, *, limit=None):
        if method == "session/read":
            self.limits.append((params.get("excludeItems"), limit))
        return super().request(method, params)


def test_status_reads_outside_the_shared_lock_may_take_longer():
    from thechatplace.providers.muse import STATUS_OUTSIDE_SECONDS
    execution = Limits()
    chats = MuseOwnedChats(execution)
    chats.set_persistence(lambda record: None)
    own = record(chats)
    execution.limits.clear()
    chats.stop(own)  # its first read is outside the shared lock
    assert execution.limits[0] == (True, STATUS_OUTSIDE_SECONDS)


# -- the fifth review (#701): tests written before the fixes ---------------------------------

def test_a_poll_doesnt_say_idle_for_a_turn_started_while_it_read_the_history():
    """Polling reads an idle chat's whole history outside the shared lock; a
    send that starts a turn meanwhile is what the poll reports (#701)."""
    execution = FullReadSlow()
    chats = MuseOwnedChats(execution)
    chats.set_persistence(lambda record: None)
    own = record(chats)
    got = []
    poller = threading.Thread(target=lambda: got.append(chats.poll(own)))
    poller.start()
    try:
        assert execution.reading.wait(5)
        chats.send(own, "Synthetic question")  # a turn starts meanwhile
    finally:
        execution.release.set()
        poller.join(5)
    assert got[0]["state"] == "running"


def test_a_failed_history_read_in_a_poll_doesnt_make_a_turn_unknown(owned):
    """The background check failing says nothing about the chat's turn: it
    isn't marked unknown, which would block sending (#701)."""
    own = record(owned)
    forward = owned.execution.request

    def failing_full_read(method, params, *, limit=None):
        if method == "session/read" and params.get("excludeItems") is False:
            raise MuseHistoryError("Muse Code is taking longer than usual.")
        return forward(method, params)
    owned.execution.request = failing_full_read
    result = owned.poll(own)
    assert result["state"] == "idle" and not owned.in_flight(NATIVE_ID)


class StatusReadOnce(Execution):
    """The first status read takes a while, then fails; later ones pass."""

    def __init__(self):
        super().__init__()
        self.reading, self.release = threading.Event(), threading.Event()
        self.first = True

    def request(self, method, params, *, limit=None):
        if method == "session/read" and params.get("excludeItems") is True and self.first:
            self.first = False
            self.reading.set()
            assert self.release.wait(5)
            raise MuseHistoryError("Muse Code execution is unavailable.")
        return super().request(method, params)


def test_a_failed_status_read_doesnt_mark_a_turn_started_meanwhile_unknown():
    """Poll's status read fails while a send starts a turn meanwhile: the
    failure says nothing of the new turn, so it isn't marked unknown, which
    would block sending (#701)."""
    execution = StatusReadOnce()
    chats = MuseOwnedChats(execution)
    chats.set_persistence(lambda record: None)
    own = record(chats)
    got = []
    poller = threading.Thread(target=lambda: got.append(chats.poll(own)))
    poller.start()
    try:
        assert execution.reading.wait(5)
        chats.send(own, "Synthetic question")  # a turn starts meanwhile
    finally:
        execution.release.set()
        poller.join(5)
    assert got[0]["state"] == "unknown"
    # A failed read says nothing of requests: none are listed, not an empty
    # list, so the window keeps the ones it announced (#701).
    assert "pending" not in got[0]
    assert chats._in_flight[NATIVE_ID]["state"] == "running"


def test_sending_checks_the_permissions_on_the_state_it_starts_the_turn_from(owned):
    """The policy is checked on the read made just before turn/start, under
    the shared lock: one that changed after the chat was opened stops the
    send (#701)."""
    own = record(owned)
    forward = owned.execution.request

    def changes_after_opening(method, params, *, limit=None):
        result = forward(method, params)
        if method == "permissionProfile/list":
            # Opening is done; the chat's permissions change before the turn.
            owned.execution.session["permissionState"]["reviewerAuthority"] = "autoReview"
        return result
    owned.execution.request = changes_after_opening
    with pytest.raises(MuseHistoryError, match="couldn't confirm"):
        owned.send(own, "Synthetic question")
    assert not any(m == "turn/start" for m, _ in owned.execution.messages)


def test_stop_cancels_a_turn_whose_permissions_no_longer_match(owned):
    """Stop doesn't check the chat's permissions: it only cancels (#701)."""
    own = record(owned)
    owned.send(own, "Synthetic question")
    owned.execution.session["permissionState"]["reviewerAuthority"] = "autoReview"
    assert owned.stop(own) == "cancelling"
    assert any(m == "turn/cancel" for m, _ in owned.execution.messages)


def test_stop_reopens_a_chat_without_asking_for_a_profile(owned):
    """A chat left with a turn to settle, no longer open, whose profile Muse
    Code doesn't offer just now: Stop reopens it on its own profile and
    settles it, rather than failing (#701)."""
    own = record(owned)
    owned.send(own, "Synthetic question")
    owned.execution.complete("completed")
    owned.execution.session["status"] = "notLoaded"
    owned.execution.profile_available = False
    owned.execution.messages.clear()
    assert owned.stop(own) == "idle"
    resumed = [p for m, p in owned.execution.messages if m == "session/resume"]
    assert resumed and "permissionProfile" not in resumed[0]


def test_stop_doesnt_wait_while_another_action_opens_the_chat():
    """Opening a long chat for Tasks or Retry can take two minutes; Stop on
    that chat answers meanwhile (#701)."""
    execution = SlowOpen()
    chats = MuseOwnedChats(execution)
    chats.set_persistence(lambda record: None)
    own = record(chats)
    execution.session["status"] = "notLoaded"
    lister = threading.Thread(target=lambda: chats.tasks(own))
    lister.start()
    try:
        assert execution.opening.wait(5)
        stopped = []
        stopper = threading.Thread(target=lambda: stopped.append(chats.stop(own)))
        stopper.start()
        stopper.join(1)
        assert stopped == ["idle"]
    finally:
        execution.release.set()
        lister.join(5)


class Wrapped:
    """A connection wrapped by another layer that passes everything on."""

    def __init__(self, inner):
        self.inner, self.closed, self.limits = inner, False, []

    def request(self, *args, **kwargs):
        if args[0] == "session/read":
            self.limits.append(kwargs.get("limit"))
        return self.inner.request(*args, **kwargs)

    def __getattr__(self, name):
        return getattr(self.inner, name)


def test_status_reads_outside_the_lock_ask_for_the_longer_limit_through_any_wrapper():
    from thechatplace.providers.muse import STATUS_OUTSIDE_SECONDS
    execution = Wrapped(Execution())
    chats = MuseOwnedChats(execution)
    chats.set_persistence(lambda record: None)
    own = record(chats)
    execution.limits.clear()
    chats.stop(own)
    assert execution.limits[0] == STATUS_OUTSIDE_SECONDS


def test_polling_reads_a_chats_status_with_the_longer_limit_and_the_list_reads_none():
    """Reading the status of a long chat that isn't open may take a while,
    so a poll's read isn't under the shared lock; the Status column reads
    nothing at all, only what the last poll found (#701)."""
    from thechatplace.providers.muse import MuseProvider, STATUS_OUTSIDE_SECONDS
    execution = Limits()
    chats = MuseOwnedChats(execution)
    chats.set_persistence(lambda record: None)
    own = record(chats)
    execution.limits.clear()
    chats.poll(own)
    assert execution.limits[0] == (True, STATUS_OUTSIDE_SECONDS)
    provider = MuseProvider(connection=None)
    provider._owned = chats
    execution.limits.clear()
    provider.owned_state(own)
    assert execution.limits == []


def test_prepare_hands_back_what_it_read_and_keeps_no_record_list(owned):
    """One function opens a chat and gives back its state; nothing keeps a
    list of chats no one reads (#701)."""
    own = record(owned)
    result = owned.prepare(own)
    assert isinstance(result, dict) and result["session"]["sessionId"] == NATIVE_ID
    assert not hasattr(MuseOwnedChats, "_open") and not hasattr(owned, "_records")


def test_a_send_too_large_to_go_is_refused_not_left_unknown(owned):
    """The connection refusing a message too large to write means nothing
    was sent: the chat isn't left saying its outcome is unknown (#701)."""
    from thechatplace.providers.muse_connection import MuseRequestTooLarge
    own = record(owned)
    forward = owned.execution.request

    def too_large(method, params, *, limit=None):
        if method == "turn/start":
            raise MuseRequestTooLarge()
        return forward(method, params)
    owned.execution.request = too_large
    with pytest.raises(MuseHistoryError, match="too large"):
        owned.send(own, "Synthetic question")
    assert not owned.in_flight(NATIVE_ID)
    assert own.provider_options["muse_command"]["state"] == "rejected"


@pytest.mark.parametrize("with_images", [False, True])
def test_a_message_too_large_to_go_is_told_as_it_is(owned, tmp_path, with_images):
    """Only a message with images is told to attach fewer: one of text alone
    is told to be shorter (#701)."""
    from test_muse_input import png
    from thechatplace.providers.muse_connection import MuseRequestTooLarge
    from thechatplace.providers.muse_input import build_input
    own = record(owned)
    forward = owned.execution.request

    def too_large(method, params, *, limit=None):
        if method == "turn/start":
            raise MuseRequestTooLarge()
        return forward(method, params)
    owned.execution.request = too_large
    text = (build_input("Look.", [str(png(tmp_path / "s.png"))]) if with_images else "Look.")
    with pytest.raises(MuseHistoryError) as error:
        owned.send(own, text)
    said = str(error.value)
    assert ("images" in said) == with_images and "too large" in said


def test_a_steer_too_large_to_go_is_refused_and_forgotten(owned):
    """Nothing was written: said so, and not kept as a steer that counts
    towards the turn's 16 (#701)."""
    from thechatplace.providers.muse_connection import MuseRequestTooLarge
    own = record(owned)
    owned.send(own, "Synthetic question")
    forward = owned.execution.request

    def too_large(method, params, *, limit=None):
        if method == "turn/steer":
            raise MuseRequestTooLarge()
        return forward(method, params)
    owned.execution.request = too_large
    with pytest.raises(MuseHistoryError) as error:
        owned.steer(own, "x")
    assert "too large" in str(error.value) and "didn't confirm" not in str(error.value)
    assert not own.provider_options["muse_command"].get("steers")


def test_a_send_muse_code_couldnt_confirm_says_it_may_have_gone(owned):
    """Not a refusal: it may have reached Muse Code, and the error says so,
    so the window knows not to put its images back (#701)."""
    from thechatplace.providers.muse_connection import MuseSendUncertain
    own = record(owned)
    forward = owned.execution.request

    def lost(method, params, *, limit=None):
        if method == "turn/start":
            raise RuntimeError("the connection went")
        return forward(method, params)
    owned.execution.request = lost
    with pytest.raises(MuseSendUncertain):
        owned.send(own, "Synthetic question")


def test_the_provider_doesnt_import_what_it_doesnt_use():
    from thechatplace.providers import muse
    assert "muse_input" not in vars(muse)


def test_a_send_that_couldnt_be_written_is_not_sent_not_unknown(owned):
    """Muse Code's connection was closed, or its queue full: nothing left the
    app, so it's a refusal, the chat isn't left unknown, and its images come
    back (#701)."""
    from thechatplace.providers.muse_connection import MuseRequestNotSent, MuseSendUncertain
    own = record(owned)
    forward = owned.execution.request

    def closed(method, params, *, limit=None):
        if method == "turn/start":
            raise MuseRequestNotSent()
        return forward(method, params)
    owned.execution.request = closed
    with pytest.raises(MuseHistoryError) as error:
        owned.send(own, "Synthetic question")
    assert not isinstance(error.value, MuseSendUncertain) and "nothing was sent" in str(error.value)
    assert not owned.in_flight(NATIVE_ID)
    assert own.provider_options["muse_command"]["state"] == "rejected"


def test_the_cause_of_an_unconfirmed_send_reaches_the_error_log(owned, monkeypatch, tmp_path):
    """What went wrong is kept with it (its kind, never its words), so a bug
    report can say (#701)."""
    from thechatplace import codex_diagnostics
    from thechatplace.providers.muse_connection import MuseSendUncertain
    own = record(owned)
    forward = owned.execution.request

    def broken(method, params, *, limit=None):
        if method == "turn/start":
            raise KeyError("PRIVATE")
        return forward(method, params)
    owned.execution.request = broken
    with pytest.raises(MuseSendUncertain) as error:
        owned.send(own, "Synthetic question")
    lines = []
    monkeypatch.setattr(codex_diagnostics, "_write", lines.append)
    codex_diagnostics.record_failure(error.value)
    assert lines and "KeyError" in lines[0] and "PRIVATE" not in lines[0]


# -- the attachment review, eighth round (#701) ---------------------------------------------

def test_a_muse_code_build_not_checked_refuses_the_send_in_its_own_words(owned):
    """Muse Code updated itself before the message went: nothing was sent,
    and it says why (#701)."""
    from thechatplace.providers.muse_connection import MuseSendUncertain, MuseUnsupportedBuild
    own = record(owned)
    forward = owned.execution.request

    def updated(method, params, *, limit=None):
        if method == "turn/start":
            raise MuseUnsupportedBuild("9.9.9")
        return forward(method, params)
    owned.execution.request = updated
    with pytest.raises(MuseHistoryError) as error:
        owned.send(own, "Synthetic question")
    assert not isinstance(error.value, MuseSendUncertain) and "9.9.9" in str(error.value)
    assert own.provider_options["muse_command"]["state"] == "rejected"


def test_a_steer_too_large_says_to_shorten_it_not_attach_it(owned):
    """A steer is text only: it can't be attached as a file (#701)."""
    from thechatplace.providers.muse_connection import MuseRequestTooLarge
    own = record(owned)
    owned.send(own, "Synthetic question")
    forward = owned.execution.request

    def too_large(method, params, *, limit=None):
        if method == "turn/steer":
            raise MuseRequestTooLarge()
        return forward(method, params)
    owned.execution.request = too_large
    with pytest.raises(MuseHistoryError) as error:
        owned.steer(own, "x")
    assert "Shorten it" in str(error.value) and "attach" not in str(error.value).lower()


# -- the attachment review, ninth round (#701) ----------------------------------------------

def _saves_failing_after_the_write(owned):
    """Saving works until the command is past submitting (#701)."""
    def save(record):
        if record.provider_options.get("muse_command", {}).get("state") not in ("submitting",):
            raise OSError("disk full")
    owned.set_persistence(save)


def test_a_send_lost_after_the_write_and_not_saved_may_have_gone(owned):
    from thechatplace.providers.muse_connection import MuseSendUncertain
    own = record(owned)
    _saves_failing_after_the_write(owned)
    forward = owned.execution.request

    def lost(method, params, *, limit=None):
        if method == "turn/start":
            raise RuntimeError("the connection went")
        return forward(method, params)
    owned.execution.request = lost
    with pytest.raises(MuseSendUncertain):
        owned.send(own, "Synthetic question")
    assert own.provider_options["muse_command"]["state"] == "unknown"


def test_a_refusal_not_saved_still_says_why(owned):
    """Too large, and the save failing too: the reason is still said, and
    the chat isn't left as if the message were on its way (#701)."""
    from thechatplace.providers.muse_connection import MuseRequestTooLarge
    own = record(owned)
    _saves_failing_after_the_write(owned)
    forward = owned.execution.request

    def too_large(method, params, *, limit=None):
        if method == "turn/start":
            raise MuseRequestTooLarge()
        return forward(method, params)
    owned.execution.request = too_large
    with pytest.raises(MuseHistoryError) as error:
        owned.send(own, "Synthetic question")
    assert "too large" in str(error.value)
    assert own.provider_options["muse_command"]["state"] == "rejected"
    assert not owned.in_flight(NATIVE_ID)


# -- the attachment review, tenth round (#701) ----------------------------------------------

def test_a_turn_started_but_not_saved_is_sent_not_uncertain(owned):
    """Muse Code confirmed the turn: it went, so it's a send, and the window
    doesn't hand the text back to be sent twice (#701)."""
    own = record(owned)

    def save(record):
        if record.provider_options.get("muse_command", {}).get("state") == "running":
            raise OSError("disk full")
    owned.set_persistence(save)
    owned.send(own, "Synthetic question")
    assert owned.in_flight(NATIVE_ID)
    assert own.provider_options["muse_command"]["state"] == "running"


# -- the attachment review, eleventh round (#701) -------------------------------------------

def test_a_steer_not_sent_says_so_even_when_it_cant_be_saved(owned):
    """The reason is said, and the steer that never went doesn't count
    towards the turn's 16 (#701)."""
    from thechatplace.providers.muse_connection import MuseRequestNotSent
    own = record(owned)
    owned.send(own, "Synthetic question")
    failing = []

    def save(record):
        if failing:
            raise OSError("disk full")
    owned.set_persistence(save)
    forward = owned.execution.request

    def unreachable(method, params, *, limit=None):
        if method == "turn/steer":
            failing.append(True)
            raise MuseRequestNotSent()
        return forward(method, params)
    owned.execution.request = unreachable
    with pytest.raises(MuseHistoryError) as error:
        owned.steer(own, "And this")
    assert "nothing was sent" in str(error.value)
    assert not own.provider_options["muse_command"].get("steers")


def test_a_turn_started_but_not_saved_says_so(owned):
    """A send, and the window is told its state wasn't saved (#701)."""
    own = record(owned)

    def save(record):
        if record.provider_options.get("muse_command", {}).get("state") == "running":
            raise OSError("disk full")
    owned.set_persistence(save)
    sent = owned.send(own, "Synthetic question")
    assert getattr(sent, "unsaved", False) is True


def test_a_wiring_mistake_keeps_its_own_words(owned):
    """Not "wasn't reachable, try again": trying again can't help (#701)."""
    from thechatplace.providers.muse_connection import MuseRequestMisrouted
    own = record(owned)
    forward = owned.execution.request

    def wrong(method, params, *, limit=None):
        if method == "turn/start":
            raise MuseRequestMisrouted("This is a read-only Muse Code history connection.")
        return forward(method, params)
    owned.execution.request = wrong
    with pytest.raises(MuseHistoryError) as error:
        owned.send(own, "Synthetic question")
    assert "read-only" in str(error.value) and "reachable" not in str(error.value)


@pytest.mark.parametrize("status", ["running", "needsInput"])
def test_a_send_during_a_turn_writes_nothing_and_says_a_turn_runs(status):
    """The window queues it on this, and only this, refusal (#701)."""
    from thechatplace.providers.muse_connection import MuseTurnRunning
    owned = MuseOwnedChats(Execution())
    owned.set_persistence(lambda item: None)
    own = record(owned)
    owned.send(own, "Synthetic question")
    owned.execution.session.update(status=status)
    before = [m for m, _p in owned.execution.messages if m == "turn/start"]
    saved = copy.deepcopy(own.provider_options["muse_command"])
    with pytest.raises(MuseTurnRunning):
        owned.send(own, "Another question")
    assert [m for m, _p in owned.execution.messages if m == "turn/start"] == before
    assert own.provider_options["muse_command"]["command_id"] == saved["command_id"]


def test_a_send_while_a_turn_stops_says_its_stopping():
    from thechatplace.providers.muse_connection import MuseTurnRunning
    owned = MuseOwnedChats(Execution())
    owned.set_persistence(lambda item: None)
    own = record(owned)
    owned.send(own, "Synthetic question")
    owned.stop(own)
    with pytest.raises(MuseHistoryError, match="still stopping") as refused:
        owned.send(own, "Another question")
    assert not isinstance(refused.value, MuseTurnRunning)


@pytest.mark.parametrize("extra, why", [
    ({}, "hasn't turned its requests off"), ({"guarded": True}, "always asks about this one"),
    ({"subagent": True}, "a subagent asks"), ({"subagent": True, "guarded": True}, "always asks")])
def test_a_request_on_unrestricted_says_why_it_still_asks(extra, why):
    from thechatplace.providers.muse import MuseApproval, why_still_asks
    asked = MuseApproval("s", "r", "approval", "npm install", **extra)
    assert why in why_still_asks(asked, ":unrestricted")
    assert why_still_asks(asked, "") == why_still_asks(asked, ":workspace-write") == ""
    assert why_still_asks(MuseApproval("s", "r", "question", "Which?", **extra), ":unrestricted") == ""
