"""A message sent to a Muse Code chat while its turn runs waits for the turn
to end, as in every other chat here (#701; Kelly's try of 0.7.0 bld02, where
it was refused). The window's own code (CodexChats, MuseQueue) in a stand-in
window, with Muse Code's side made up. Synthetic only."""
from types import SimpleNamespace

import pytest

pytest.importorskip("wx")

from test_muse_sounds import IDENT, Window  # noqa: E402

from thechatplace import sound_events  # noqa: E402
from thechatplace.providers.muse_connection import (MuseHistoryError, MuseSendUncertain,  # noqa: E402
                                                    MuseTurnRunning)
from thechatplace.providers.muse_input import MuseInput  # noqa: E402
from thechatplace.speech import SpeechSettings  # noqa: E402
from thechatplace.ui.muse_queue import MUSE_QUEUE_LIMIT  # noqa: E402

KEY = f"muse:{IDENT}"


class QueueWindow(Window):
    """The window with a reply box, and Muse Code saying what it's asked."""

    def __init__(self, loaded=True):
        super().__init__(loaded=loaded)
        self.box, self.sent, self.heard = [""], [], []
        self.reply_text = SimpleNamespace(GetValue=lambda: self.box[0],
                                          SetValue=lambda v: self.box.__setitem__(0, v),
                                          SetInsertionPointEnd=lambda: None,
                                          SetFocus=lambda: self.heard.append("focus"))
        self._codex_drafts, self._attachments, self._codex_states = {}, {}, {}
        self._codex_delayed_updates, self._codex_readying, self._api_read_back = {}, {}, {}
        self.speech = SpeechSettings()
        self.answers, self.selected, self.later = {}, None, None
        self.sessions = SimpleNamespace(owned_action=self._owned)

    def _owned(self, action, record, *args):
        answer = self.answers.get(action)
        answer = answer.pop(0) if isinstance(answer, list) and answer else answer
        if isinstance(answer, Exception):
            raise answer
        self.sent.append((action, *args))
        return answer

    def _codex_work(self, action, done, plain=(), pool=None):
        def run():
            try:
                result, error = action(), False
            except Exception as problem:  # noqa: BLE001 - as the window's worker does
                result, error = str(problem), True
            done(result, error)
        if self.later is not None:
            self.later.append(run)  # the worker hasn't got to it yet
        else:
            run()

    def _feedback(self, text, **kwargs):
        self.heard.append(text)

    def _is_readying(self, key):
        return False

    def _rebuild_chat_list(self):
        pass

    def _show_attachments(self):
        pass

    def _selected_queued(self):
        return self.selected

    def _codex_sendable(self, record, text, steer=False):
        return text, None

    def send(self, text, attached=()):
        self.box[0] = ""
        self._send_codex_owned(self.record, text, attached=list(attached), typed=str(text))

    def went(self):
        return [str(args[0]) for action, *args in self.sent if action == "send"]

    def waiting(self):
        return [str(item.text) for item in self._muse_waiting(KEY)]


@pytest.fixture
def w():
    window = QueueWindow()
    window.start_turn()
    window.update(state="running", turn_id="turn-1")
    window.sounds.clear()
    return window


def test_a_message_sent_during_a_turn_waits_and_goes_when_it_ends(w):
    w.send("Synthetic second message")
    assert w.waiting() == ["Synthetic second message"] and w.went() == [] and w.box == [""]
    assert w.sounds == [sound_events.QUEUED]
    assert w.heard[-1].startswith("Queued")
    w.update(state="running", turn_id="turn-1")
    assert w.went() == []
    w.update(state="idle", terminal="completed")
    assert w.went() == ["Synthetic second message"] and w.waiting() == []
    assert w.sounds[-1] == sound_events.QUEUED_SENT
    assert w.heard[-1].startswith("Sent your queued message.")
    assert any("Muse Code finished" in said for said in w.said)  # the first turn's end, as ever


def test_several_go_one_at_a_time_in_order(w):
    for text in ("one", "two", "three"):
        w.send(text)
    assert w.waiting() == ["one", "two", "three"] and w.heard[-1].startswith("Also queued")
    for sent in (["one"], ["one", "two"], ["one", "two", "three"]):
        w.update(state="idle", terminal="completed")
        assert w.went() == sent
        w.token = w._muse_monitors[IDENT]
        w.update(state="running", turn_id=f"turn-{len(sent) + 1}")
    assert w.waiting() == []


@pytest.mark.parametrize("state", ["waiting", "submitting"])
def test_it_waits_while_a_request_waits_for_you_too(state):
    w = QueueWindow()
    w.start_turn()
    w.update(state=state, turn_id="turn-1")
    w.send("Synthetic message")
    assert w.waiting() == ["Synthetic message"] and w.went() == []


def test_a_turn_the_window_hadnt_seen_queues_it_all_the_same():
    """Muse Code says a turn runs; the last check here found it idle."""
    w = QueueWindow()
    w.answers["send"] = MuseTurnRunning()
    w.send("Synthetic message")
    assert w.waiting() == ["Synthetic message"] and w.box == [""]
    assert w.sounds == [sound_events.QUEUED] and w.heard[-1].startswith("Queued")
    assert IDENT in w._muse_monitors  # watched, so the turn's end is noticed
    w.answers.clear()
    w.token = w._muse_monitors[IDENT]
    w.update(state="idle")
    assert w.went() == ["Synthetic message"]


def test_a_turn_that_ended_just_before_doesnt_leave_it_waiting(w):
    """Queued on the last check's word, though the turn has ended: the next
    check, asked for at once, sends it."""
    w._muse_monitor().active = False  # the monitor has let go of that turn
    w.send("Synthetic message")
    w.token = w._muse_monitors[IDENT]
    w.update(state="idle", terminal="completed")
    assert w.went() == ["Synthetic message"]


def test_one_that_finds_another_turn_running_keeps_its_place(w):
    w.send("one")
    w.send("two")
    w.answers["send"] = [MuseTurnRunning()]
    w.heard.clear()
    w.update(state="idle", terminal="completed")
    assert w.waiting() == ["one", "two"] and w.went() == [] and w.heard == []


def test_it_goes_while_background_work_runs_as_a_send_does(w):
    w.send("Synthetic message")
    w.update(state="idle", terminal="completed", background=True)
    assert w.went() == ["Synthetic message"]


@pytest.mark.parametrize("terminal", ["failed", "cancelled", "notSent", "ended"])
def test_nothing_goes_after_a_turn_that_didnt_finish(w, terminal):
    w.box[0] = "typed since"
    w.send("one")
    w.send("two")
    w.box[0] = "typed since"
    w.update(state="idle", terminal=terminal)
    assert w.went() == [] and w.waiting() == []
    assert w.box[0] == "one\n\ntwo\n\ntyped since"
    assert "2 queued messages are back in the reply box" in w.heard[-1]


def test_a_state_not_known_keeps_it_waiting(w):
    w.send("Synthetic message")
    w.failed_check()
    assert w.waiting() == ["Synthetic message"] and w.went() == []


def test_stop_gives_them_back_at_once_and_nothing_follows(w):
    w.send("one")
    w.send("two")
    w.answers["stop"] = "cancelling"
    w._stop_codex_owned(w.record.to_info(), yours=False)
    assert w.waiting() == [] and w.box[0] == "one\n\ntwo"
    assert "2 queued messages are back in the reply box" in w.heard[-1]
    w.box[0] = ""
    w.send("sent while stopping")
    assert w.waiting() == [] and w.box[0] == "sent while stopping"
    assert w.heard[-1].startswith("Still stopping.")
    w.update(state="idle", terminal="cancelled")
    assert w.went() == []
    w.box[0] = ""
    w.send("after it")
    assert w.went() == ["after it"]


def test_stop_with_nothing_running_doesnt_hold_up_the_next_message():
    w = QueueWindow()
    w.answers["stop"] = "idle"
    w._stop_codex_owned(w.record.to_info())
    w.send("Synthetic message")
    assert w.went() == ["Synthetic message"]


def test_stop_as_a_queued_one_is_going_leaves_the_rest_with_you(w):
    w.send("one")
    w.send("two")
    w.later = []
    w.update(state="idle", terminal="completed")  # "one" is on its way
    w.answers["stop"] = "cancelling"
    w._stop_codex_owned(w.record.to_info())
    assert w.waiting() == [] and w.box[0] == "two"


def test_a_second_message_sent_as_the_first_goes_waits_behind_it():
    w = QueueWindow()
    w.later = []
    w.send("one")
    w.send("two")
    assert w.waiting() == ["two"]
    first, w.later = w.later[0], None
    first()
    assert w.went() == ["one"] and w.waiting() == ["two"]


def test_when_the_first_is_refused_the_one_behind_comes_back_too():
    w = QueueWindow()
    w.answers["send"] = MuseHistoryError("Synthetic refusal.")
    w.later = []
    w.send("one")
    w.send("two")
    w.box[0] = ""
    w.later.pop(0)()
    assert w.waiting() == [] and w.box[0] == "one\n\ntwo"
    assert w.heard[-1].startswith("Synthetic refusal.") and "queued message is back" in w.heard[-1]


def test_one_that_may_have_gone_is_never_queued_again(w):
    w.send("one")
    w.send("two")
    w.answers["send"] = MuseSendUncertain()
    w.update(state="idle", terminal="completed")
    assert w.waiting() == [] and w.box[0] == "one\n\ntwo"
    assert "It may have gone" in w.heard[-1]


def test_its_files_go_with_it_and_come_back_with_it(w):
    picture = MuseInput("Look", ({"type": "image"},), typed="Look", attached=("C:/s/a.png",))
    w.send(picture, attached=["C:/s/a.png"])
    assert [w._muse_row_text(i) for i in w._muse_waiting(KEY)] == ["Look\n\nWith a.png."]
    w.selected = 0
    w._take_muse_queued(w.record.to_info(), editing=True)
    assert w.box[0] == "Look" and w._attachments[KEY] == ["C:/s/a.png"] and w.waiting() == []


def test_edit_and_remove_take_the_one_youre_on(w):
    for text in ("one", "two", "three"):
        w.send(text)
    w.box[0] = "typed"
    w.selected = 1
    w._take_muse_queued(w.record.to_info(), editing=True)
    assert w.box[0] == "two\n\ntyped" and w.waiting() == ["one", "three"]
    assert w.heard[-2:][0] == "focus" and w.heard[-1].startswith("Queued message back")
    w.selected = 0
    w._take_muse_queued(w.record.to_info(), editing=False)
    assert w.waiting() == ["three"] and w.heard[-1] == "Queued message removed. 1 still queued."
    assert w.sounds[-1] == sound_events.QUEUED_DELETED
    w._take_muse_queued(w.record.to_info(), editing=False)
    assert KEY not in w._muse_queued and w.heard[-1].endswith("Nothing is queued now.")


def test_send_now_steers_it_into_the_turn(w):
    w.send("one")
    w.send("two")
    w.selected = 1
    w._steer_muse_queued(w.record.to_info())
    assert ("steer", "two") in w.sent and w.waiting() == ["one"]
    assert w.sounds[-1] == sound_events.STEERED


def test_a_refused_send_now_keeps_its_place(w):
    for text in ("one", "two", "three"):
        w.send(text)
    w.answers["steer"] = MuseHistoryError("That turn has already ended.")
    w.selected = 1
    w._steer_muse_queued(w.record.to_info())
    assert w.waiting() == ["one", "two", "three"]
    assert w.heard[-1] == "That turn has already ended. It's still queued."


def test_a_send_now_that_may_have_gone_is_back_with_you(w):
    w.send("one")
    w.answers["steer"] = MuseSendUncertain()
    w.selected = 0
    w._steer_muse_queued(w.record.to_info())
    assert w.waiting() == [] and w.box[0] == "one" and "may have gone" in w.heard[-1]


def test_the_queue_waits_for_a_send_now_on_its_way(w):
    w.send("one")
    w.send("two")
    w.later, w.selected = [], 1
    w._steer_muse_queued(w.record.to_info())
    w.update(state="idle", terminal="completed")
    assert w.went() == [] and w.waiting() == ["one"]
    steer, w.later = w.later[0], None
    steer()
    w.token = w._muse_monitors[IDENT]
    w.update(state="idle", terminal="completed")
    assert w.went() == ["one"]


def test_a_picture_cant_be_sent_now(w):
    w.send(MuseInput("Look", ({"type": "image"},), attached=("C:/s/a.png",)), ["C:/s/a.png"])
    w.selected = 0
    w._steer_muse_queued(w.record.to_info())
    assert w.waiting() == ["Look"] and not any(a == "steer" for a, *_ in w.sent)
    assert "only text" in w.heard[-1]


def test_the_queue_has_an_end_and_says_so(w):
    for number in range(MUSE_QUEUE_LIMIT):
        w.send(f"message {number}")
    w.send("one too many")
    assert len(w.waiting()) == MUSE_QUEUE_LIMIT and w.box[0] == "one too many"
    assert "already has 20 messages queued" in w.heard[-1]


def test_express_is_told_when_it_cant_be_queued_and_keeps_the_text(w):
    refused = []
    w.answers["stop"] = "cancelling"
    w._stop_codex_owned(w.record.to_info())
    assert w._send_codex_owned(w.record, "text", refused=refused.append) is False
    assert refused == ["Still stopping. Send again in a moment."] and w.box[0] == ""


def test_an_agent_conversations_message_isnt_queued_with_yours(w):
    """It keeps its own, and is told the chat is busy."""
    told = []
    w.answers["send"] = MuseTurnRunning()
    w._send_codex_owned(w.record, "from the conversation", announce_send=False, restore=False,
                        on_result=lambda result, error: told.append((result, error)))
    assert w.waiting() == [] and told and told[0][1] is True


def test_a_member_chats_own_queued_message_keeps_the_conversation_waiting(w):
    ended = []
    w._agent_turn_ended = lambda *args, **kwargs: ended.append(kwargs)
    w._agent_pay_reply_sound = lambda *args: None
    w.send("yours")
    w.update(state="idle", terminal="completed", reply="Synthetic reply")
    assert ended[-1]["more_queued"] is True and ended[-1]["queued_ours"] is False


def test_quitting_counts_a_message_waiting(w):
    w.send("one")
    assert KEY in w._running_muse_keys()
    w._muse_turn_seen.clear()
    w._muse_runtime.clear()
    assert w._running_muse_keys() == {KEY}


def test_a_chat_that_isnt_open_gets_its_messages_back_in_its_draft():
    w = QueueWindow(loaded=False)
    w.start_turn()
    w.update(state="running", turn_id="turn-1")
    w.send("from Express")
    w.update(state="idle", terminal="failed")
    assert w._codex_drafts[KEY] == "from Express" and w.box == [""]


# -- what a second read found (#701) -----------------------------------------------

def test_a_send_refused_after_you_stopped_isnt_queued_to_go_by_itself(w):
    w.send("one")
    w.later = []
    w.update(state="idle", terminal="completed")  # "one" is on its way
    w.answers["stop"], w.answers["send"] = "idle", MuseTurnRunning()
    w._stop_codex_owned(w.record.to_info())
    for run in w.later:
        run()
    assert w.waiting() == [] and w.box[0] == "one"
    w.later, w.answers["send"] = None, None
    w.token = w._muse_monitors[IDENT]
    w.update(state="idle", terminal="completed")
    assert w.went() == []


@pytest.mark.parametrize("terminal", ["ended", "notSent", "failed"])
def test_a_send_now_refused_as_the_turn_failed_is_back_with_you(w, terminal):
    w.send("one")
    w.send("two")
    w.later, w.selected = [], 0
    w._steer_muse_queued(w.record.to_info())
    w.update(state="idle", terminal=terminal)  # said once: what waits comes back now
    assert w.waiting() == [] and w.box[0] == "two"
    steer, w.later = w.later[0], None
    w.answers["steer"] = MuseHistoryError("The turn has ended.")
    steer()
    assert w.waiting() == [] and w.box[0] == "one\n\ntwo"
    w.token = w._muse_monitors[IDENT]
    w.update(state="idle", terminal="")
    assert w.went() == []


def test_a_second_send_now_waits_for_the_first(w):
    for text in ("a", "b", "c"):
        w.send(text)
    w.later, w.selected = [], 0
    w._steer_muse_queued(w.record.to_info())
    w._steer_muse_queued(w.record.to_info())
    assert len(w.later) == 1 and w.waiting() == ["b", "c"]
    assert "still taking another message" in w.heard[-1]


def test_a_file_left_out_as_they_come_back_is_said(w):
    w.send("one")
    w.send("two")
    w._give_back_refused = lambda key, typed, attached, text: " b.txt was left out."
    w.update(state="idle", terminal="failed")
    assert w.heard[-1].endswith("Your 2 queued messages are back in the reply box. b.txt was left out.")


@pytest.mark.parametrize("how", ["refused", "removed", "stopped"])
def test_the_conversation_gets_the_reply_when_your_queued_message_doesnt_go(w, how):
    ended = []
    w._agent_turn_ended = lambda *args, **kwargs: ended.append((args[2], kwargs))
    w._agent_pay_reply_sound = w._agent_owe_reply_sound = lambda *args: None
    w.send("yours")
    if how == "refused":
        w.answers["send"] = ValueError("Sign in first.")
    else:
        w._codex_send_pending[KEY] = 1  # another is being made ready, so it waits
    w.update(state="idle", terminal="completed", reply="Synthetic reply")
    if how == "removed":
        assert ended == []
        w.selected = 0
        w._take_muse_queued(w.record.to_info(), editing=False)
    elif how == "stopped":
        w.answers["stop"] = "idle"
        w._stop_codex_owned(w.record.to_info())
    assert [reply for reply, _more in ended] == ["Synthetic reply"]
    assert "more_queued" not in ended[0][1]


def test_an_image_message_that_doesnt_go_has_the_queue_looked_at_again(w):
    from thechatplace.ui.main_frame import MainFrame
    w.send("one")
    watched = []
    w._poll_muse_owned = lambda record, started=False: watched.append(record.cli_session_id)
    w._codex_send_pending[KEY] = 1
    MainFrame._end_readying(w, KEY, {})
    assert watched == [IDENT] and KEY not in w._codex_send_pending


@pytest.mark.parametrize("options", [{}, {"muse_profile": ":unrestricted"}])
def test_a_request_is_said_whatever_the_chats_setting(w, options):
    """An ordinary chat keeps no setting of its own (Ask me)."""
    from thechatplace.providers.muse import MuseApproval
    said = []
    w._say = lambda text, **kwargs: said.append(text)
    w.record.provider_options.clear()
    w.record.provider_options.update(options)
    asked = MuseApproval(IDENT, "r1", "approval", "npm install", subject={"kind": "shell"})
    w._announce_muse_approval(w.record, asked)
    assert "npm install" in said[-1]
    assert ("on Unrestricted, but" in said[-1]) is bool(options)
