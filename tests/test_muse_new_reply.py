"""A Muse Code turn that ends in a chat that isn't open marks it unread, so
the New reply column and filter show it, and one you stopped says it was
stopped, as a Codex or Copilot chat's does (#701 review, December 30,
point 5). Drives the window's Muse Code update handler in a stand-in.
Synthetic only."""
import pytest

pytest.importorskip("wx")

import test_muse_sounds  # noqa: E402

from thechatplace.sessions import IDLE, STOPPED_DETAIL  # noqa: E402


class Window(test_muse_sounds.Window):
    def __init__(self, loaded=False):
        super().__init__(loaded=loaded)
        self.saved = []
        self.store.update = lambda ident, provider=None, **fields: self.saved.append(fields)


def test_a_turn_that_ends_in_a_chat_not_open_marks_it_unread():
    w = Window()
    w.update(state="running")
    w.update(state="idle", terminal="completed")
    assert w.saved and w.saved[-1]["unread"] is True
    assert w.saved[-1]["state"] == IDLE and w.saved[-1]["detail"] == ""


def test_a_turn_that_ends_in_the_open_chat_isnt_unread():
    w = Window(loaded=True)
    w.update(state="running")
    w.update(state="idle", terminal="completed")
    assert w.saved and w.saved[-1]["unread"] is False


def test_a_turn_you_stopped_says_stopped():
    w = Window()
    w.update(state="running", turn_id="turn-1")
    w._sound_stop_was_asked = lambda key, turn: True  # you pressed Stop for it
    w.update(state="idle", terminal="cancelled")
    assert w.saved and w.saved[-1]["detail"] == STOPPED_DETAIL
    assert w.saved[-1]["stopped_ms"] > 0


def test_a_message_muse_code_never_got_isnt_a_finished_turn():
    """Settled as not sent (terminal notSent): said as such, with no reply
    sound, no "answered" notification and no new reply."""
    w = Window()
    w.update(state="running")
    w.update(state="idle", terminal="notSent")
    assert not any("finished" in text for text in w.said)
    assert any("didn't get your last message" in text for text in w.said)
    assert "turn end" not in w.sounds and w.notified == []
    assert not any(fields.get("unread") for fields in w.saved)


def test_a_new_turn_clears_the_last_ones_stopped():
    """As Codex's and Copilot's do (#915): the last turn's "stopped" no
    longer says how the chat stands once another starts."""
    w = Window()
    w.record.detail, w.record.stopped_ms = STOPPED_DETAIL, 1
    w.update(state="running", turn_id="turn-2")
    assert {"detail": "", "stopped_ms": 0} in w.saved


def test_a_turn_whose_ending_isnt_known_isnt_said_as_finished():
    """Settled from history (terminal "ended"): it ran, but how it ended
    isn't known, so it isn't "Muse Code finished". Its messages may be new."""
    w = Window()
    w.update(state="running")
    w.update(state="idle", terminal="ended")
    assert not any("finished" in text for text in w.said)
    assert any("how it ended isn't known" in text for text in w.said)
    assert "turn end" not in w.sounds
    assert w.saved[-1]["unread"] is True


@pytest.mark.parametrize("terminal", ["notSent", "ended"])
def test_an_agent_conversation_doesnt_hand_on_a_message_never_answered(terminal):
    """Not as an answer: the reply read is the turn before's (#701)."""
    w = Window()
    ended = []
    w._agent_quiet = lambda provider, ident: True
    w._agent_owe_reply_sound = lambda provider, ident: True
    w._agent_pay_reply_sound = lambda provider, ident: None
    w._agent_turn_ended = lambda provider, ident, reply, failed, **k: ended.append((reply, failed))
    w.update(state="running")
    w.update(state="idle", terminal=terminal, reply="Synthetic earlier reply")
    assert ended == [("", True)]


def test_an_agent_conversation_hands_on_the_reply_of_a_turn_that_ran():
    """Ended with no known ending, but its items are the chat's latest
    (``ran``): what it wrote is its answer, and goes on (#701)."""
    w = Window()
    ended = []
    w._agent_quiet = lambda provider, ident: True
    w._agent_owe_reply_sound = lambda provider, ident: True
    w._agent_pay_reply_sound = lambda provider, ident: None
    w._agent_turn_ended = lambda provider, ident, reply, failed, **k: ended.append((reply, failed))
    w.update(state="running")
    w.update(state="idle", terminal="ended", ran=True, reply="Synthetic answer it wrote")
    assert ended == [("Synthetic answer it wrote", False)]


@pytest.mark.parametrize("terminal,ran,read", [
    ("notSent", False, False), ("ended", False, False), ("ended", True, True),
    ("completed", False, True)])
def test_the_monitor_reads_a_reply_only_for_a_turn_that_has_one(terminal, ran, read):
    """An ended turn whose items are the chat's latest has its own reply to
    read; one never sent, or with no items of its own, has only the turn
    before's (#701)."""
    from types import SimpleNamespace
    from thechatplace.ui.codex_chats import CodexChats
    asked = []

    def owned_action(action, record):
        asked.append(action)
        if action == "poll":
            return {"state": "idle", "terminal": terminal, "ran": ran}
        return {"reply": "Synthetic reply", "files": ()}
    window = SimpleNamespace(sessions=SimpleNamespace(owned_action=owned_action),
                             agents=SimpleNamespace(containing=lambda provider, ident: object()))
    record = SimpleNamespace(cli_session_id=test_muse_sounds.IDENT)
    CodexChats._check_muse_owned(window, record, {})
    assert ("turn_reply" in asked) is read


# -- what's said in a chat that isn't open: Kelly's December 30 review (#701) ---------------

def _speaking(level, loaded=False):
    from types import SimpleNamespace
    w = Window(loaded=loaded)
    w.speech = SimpleNamespace(announce=level)
    return w


@pytest.mark.parametrize("level,said", [
    ("full", "Synthetic Muse replied. Synthetic answer. Second sentence."),
    ("summary", "Synthetic Muse replied: Synthetic answer. 4 words."),
])
def test_a_reply_in_a_chat_not_open_is_said_at_the_announcement_level(level, said):
    """As a Codex chat's is, not only "Muse Code finished."."""
    w = _speaking(level)
    w.update(state="running")
    w.update(state="idle", terminal="completed", reply="Synthetic answer. Second sentence.")
    assert said in w.said, w.said
    assert "turn end" in w.sounds


def test_with_no_reply_read_it_still_says_finished():
    w = _speaking("full")
    w.update(state="running")
    w.update(state="idle", terminal="completed")
    assert any("Muse Code finished." in text for text in w.said)


@pytest.mark.parametrize("open_,level,read", [
    (False, "full", True), (False, "summary", True),
    (True, "full", False),    # the open chat's reader says its reply
    (False, "silent", False),  # nothing is said, so nothing is read
])
def test_the_monitor_reads_the_reply_of_a_chat_not_open(open_, level, read):
    from types import SimpleNamespace
    from thechatplace.ui.codex_chats import CodexChats
    asked = []

    def owned_action(action, record):
        asked.append(action)
        if action == "poll":
            return {"state": "idle", "terminal": "completed"}
        return {"reply": "Synthetic reply", "files": ()}
    record = SimpleNamespace(cli_session_id=test_muse_sounds.IDENT,
                             identity=("muse", test_muse_sounds.IDENT))
    window = SimpleNamespace(sessions=SimpleNamespace(owned_action=owned_action), agents=None,
                             speech=SimpleNamespace(announce=level),
                             _open=SimpleNamespace(identity=record.identity) if open_ else None)
    update = CodexChats._check_muse_owned(window, record, {})
    assert ("turn_reply" in asked) is read
    assert (update.get("reply") == "Synthetic reply") is read


def test_stopped_is_cleared_from_the_stores_record():
    """The record the watch began with may be older than the store's, where
    the Stop was written."""
    w = Window()
    stored = test_muse_sounds.OwnSession(test_muse_sounds.IDENT, "Synthetic Muse", r"C:\work",
                                         provider="muse", started=True)
    stored.detail, stored.stopped_ms = STOPPED_DETAIL, 1
    w.store.get = lambda ident, provider=None: stored
    w.update(state="running", turn_id="turn-2")
    assert {"detail": "", "stopped_ms": 0} in w.saved


def test_no_turn_seen_ending_changes_nothing():
    w = Window()
    w.update(state="idle")
    assert w.saved == []
