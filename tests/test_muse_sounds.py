"""Sounds and notifications for Muse Code chats (#701 review, point 4).

Codex and Copilot chats sound and notify when a chat needs you and when a
turn finishes, fails or is stopped; Muse Code chats only spoke. These drive
the window's Muse Code update handler (CodexChats) in a stand-in window,
with no wx window, recording what it sounds, notifies and says.
Synthetic only."""
import threading
from types import SimpleNamespace

import pytest

pytest.importorskip("wx")

from thechatplace import sound_events  # noqa: E402
from thechatplace.own_store import OwnSession  # noqa: E402
from thechatplace.providers.muse import MuseApproval  # noqa: E402
from thechatplace.ui.codex_chats import CodexChats  # noqa: E402

IDENT = "019a84c2-a1f0-7e3b-9c1e-00000000c0de"


class Window(CodexChats):
    """Just enough of the main window for _apply_muse_owned_update."""

    def __init__(self, loaded=False):
        self.record = OwnSession(IDENT, "Synthetic Muse", r"C:\work", provider="muse", started=True)
        self.store = SimpleNamespace(get=lambda ident, provider=None: self.record,
                                     update=lambda ident, provider=None, **fields: None)
        self._muse_runtime, self._muse_approvals = {}, {}
        self.token = threading.Event()
        self._muse_monitors = {IDENT: self.token}
        self._closing, self._open = False, self.record.to_info() if loaded else None
        self.sounds, self.notified, self.said = [], [], []
        # What MainFrame sets up for Muse Code chats.
        self._muse_turn_seen, self._muse_turn_ids, self._muse_answered = {}, {}, set()
        self._muse_announced, self._muse_compacting = set(), {}
        self._open_generation = 1
        self._sound_stops_asked, self._codex_send_pending = None, {}

    def _gone(self):
        return False

    def _store_write(self, write, *args, **kwargs):
        write(*args, **kwargs)
        return True

    def _sound(self, event, key=None, own=True, **kwargs):
        self.sounds.append(event)

    def _sound_turn_end(self, key, own=True):
        self.sounds.append("turn end")

    def _notify(self, key, title, text, needs_you=False):
        self.notified.append((title, needs_you))

    def _say(self, text, **kwargs):
        self.said.append(text)

    def _status(self, text):
        pass

    def _refresh_chat(self, *args, **kwargs):
        pass

    def _update_send_state(self):
        pass

    def update(self, **fields):
        self._apply_muse_owned_update(self.record, {"pending": (), **fields}, self.token)

    def failed_check(self):
        """A check that failed outright: unknown, and nothing said of requests."""
        self._apply_muse_owned_update(self.record, {
            "state": "unknown", "notice": "Muse Code's running state could not be confirmed."},
            self.token)

    def _muse_monitor(self):
        """A monitor that watches nothing by itself: the test says when a
        watch ends and starts."""
        monitor = self.__dict__.get("_fake_monitor")
        if monitor is None:
            monitor = self._fake_monitor = SimpleNamespace(active=False)
            monitor.watching = lambda ident: monitor.active
            monitor.watch = lambda record: (setattr(monitor, "active", True), threading.Event())[1]
        return monitor

    def replace_watch(self):
        """The watch ended without its last update reaching the window, and a
        new one starts (opening the chat, say)."""
        self._muse_monitor().active = False
        self._poll_muse_owned(self.record)
        self.token = self._muse_monitors[IDENT]

    def start_turn(self):
        """A send started a turn, and the chat is watched for it."""
        self._muse_monitor().active = False
        self._poll_muse_owned(self.record, started=True)
        self.token = self._muse_monitors[IDENT]

    def answered(self, request):
        self._muse_note_answered(request)


def approval(request_id="permission-1", kind="approval"):
    return MuseApproval(IDENT, request_id, kind, "Synthetic command",
                        choices=({"choiceId": "allow", "label": "Allow once", "scope": "once",
                                  "decision": "approved"},))


def test_a_request_sounds_needs_you_and_notifies():
    w = Window()
    w.update(state="running")
    w.update(state="waiting", pending=(approval(),))
    assert w.sounds == [sound_events.NEEDS_YOU]
    assert w.notified == [("Synthetic Muse needs you", True)]


def test_a_request_already_announced_doesnt_sound_again():
    w = Window()
    w.update(state="waiting", pending=(approval(),))
    w.update(state="waiting", pending=(approval(),))
    assert w.sounds == [sound_events.NEEDS_YOU] and len(w.notified) == 1


def test_two_new_requests_at_once_sound_once():
    w = Window()
    w.update(state="waiting", pending=(approval("p-1"), approval("p-2", kind="question")))
    assert w.sounds == [sound_events.NEEDS_YOU] and len(w.notified) == 1


def test_a_finished_turn_sounds_and_notifies():
    w = Window()
    w.update(state="running")
    w.update(state="idle", terminal="completed")
    assert w.sounds == ["turn end"]
    assert w.notified == [("Synthetic Muse: Muse Code answered", False)]


def test_a_failed_turn_sounds_failed_and_notifies_as_needing_you():
    w = Window()
    w.update(state="running")
    w.update(state="idle", terminal="failed")
    assert w.sounds == [sound_events.FAILED]
    assert w.notified == [("Synthetic Muse: Muse Code turn failed", True)]


def test_a_stopped_turn_sounds_stopped_without_a_notification():
    """Your Stop, recorded as you pressed it: you did it, so it's said and
    sounded, not notified."""
    w = Window()
    w.update(state="running", turn_id="turn-1")
    stop(w)
    w.update(state="cancelling")
    w.update(state="idle", terminal="cancelled")
    assert w.sounds == [sound_events.STOPPED] and w.notified == []


def test_background_work_beginning_isnt_a_finished_turn():
    w = Window()
    w.update(state="running")
    w.update(state="idle", background=True, terminal="completed")
    assert w.sounds == [] and w.notified == []
    w.update(state="running", background=False)
    w.update(state="idle", terminal="completed")
    assert w.sounds == ["turn end"] and len(w.notified) == 1


def test_an_agent_conversations_member_leaves_the_ending_to_the_conversation():
    """The conversation sounds it as it hands the reply on, and says it by
    its own name, as for its Codex and Copilot members."""
    w = Window()
    w._agent_quiet = lambda provider, ident: True
    owed = []
    w._agent_owe_reply_sound = lambda provider, ident: owed.append(ident) or True
    w._agent_pay_reply_sound = lambda provider, ident: None
    w._agent_turn_ended = lambda *a, **k: None
    w.update(state="running")
    w.update(state="idle", terminal="completed")
    assert w.sounds == [] and w.notified == [] and owed == [IDENT]


def test_a_request_in_an_agent_conversation_still_sounds_needs_you():
    """It's waiting for you, whichever conversation it's in, as for Codex."""
    w = Window()
    w._agent_quiet = lambda provider, ident: True
    w._agent_member_asked = lambda provider, ident: None
    w.update(state="waiting", pending=(approval(),))
    assert w.sounds == [sound_events.NEEDS_YOU]


# -- the review of the sounds commit (#701) ------------------------------------------------


def _member(w):
    w._agent_quiet = lambda provider, ident: True
    w._agent_owe_reply_sound = lambda provider, ident: True
    w._agent_pay_reply_sound = lambda provider, ident: None
    w._agent_turn_ended = lambda *a, **k: None
    w._agent_member_asked = lambda provider, ident: None


@pytest.mark.parametrize("before,terminal,sound", [
    ("running", "failed", sound_events.FAILED),
    ("cancelling", "cancelled", sound_events.STOPPED),
])
def test_an_agent_conversations_member_still_sounds_a_failed_or_stopped_turn(before, terminal, sound):
    """As a Codex member does: only a reply's sound is the conversation's."""
    w = Window()
    _member(w)
    w.update(state=before, turn_id="turn-1")
    if terminal == "cancelled":
        stop(w)
    w.update(state="idle", terminal=terminal)
    assert w.sounds == [sound]


def test_a_turn_ends_with_its_sound_after_a_check_that_failed():
    """One check failed mid-turn ("unknown"): the turn still ends as itself."""
    w = Window()
    w.update(state="running")
    w.failed_check()
    w.update(state="idle", terminal="completed")
    assert w.sounds == ["turn end"] and len(w.notified) == 1


def test_background_work_finishing_sounds_and_notifies_the_reply():
    """"You'll hear its reply when the work is done": so you do."""
    w = Window()
    w.update(state="running")
    w.update(state="idle", background=True, terminal="completed")
    w.update(state="idle", background=False, terminal="completed")
    assert w.sounds == ["turn end"] and len(w.notified) == 1


def test_a_failed_state_sounds_failed_too():
    w = Window()
    w.update(state="running")
    w.update(state="failed", terminal="failed")
    assert w.sounds == [sound_events.FAILED]
    assert w.notified == [("Synthetic Muse: Muse Code turn failed", True)]


def test_a_turn_cancelled_without_your_stop_is_trouble_and_notified():
    """Muse Code ended it itself (its host restarted, say): not your Stop, so
    not "Stopped", and you're told while in another window."""
    w = Window()
    w.update(state="running")
    w.update(state="idle", terminal="cancelled")
    assert w.sounds == [sound_events.TROUBLE]
    assert w.notified == [("Synthetic Muse: Muse Code turn cancelled", True)]


def test_a_requests_notification_is_scrubbed_and_short():
    """What a command holds can be a token: the notification shows it as the
    announcement does, scrubbed and cut short, as for Codex."""
    w = Window()
    notified = []
    w._notify = lambda key, title, text, needs_you=False: notified.append(text)
    secret = "sk-ant-" + "A" * 40
    long = "curl -H 'Authorization: Bearer " + secret + "' " + "x" * 400
    w.update(state="waiting", pending=(MuseApproval(
        IDENT, "permission-9", "approval", long,
        choices=({"choiceId": "allow", "label": "Allow once", "scope": "once",
                  "decision": "approved"},)),))
    # 200 characters and an ellipsis, as cut_line makes Codex's.
    assert secret not in notified[0] and len(notified[0]) <= 201 and notified[0].endswith("…")


def test_a_notification_doesnt_say_the_chats_title_twice():
    w = Window()
    texts = []
    w._notify = lambda key, title, text, needs_you=False: texts.append((title, text))
    w.update(state="running")
    w.update(state="idle", terminal="completed")
    title, text = texts[0]
    assert title.startswith("Synthetic Muse") and "Synthetic Muse" not in text


# -- the second review of the sounds work (#701) -----------------------------------------


def stop(w, sending=False):
    """You press Stop on the chat, as Stop records it before Muse Code answers."""
    w._muse_note_stop(w.record.to_info(), sending=sending)


def test_your_stop_is_yours_even_if_cancelling_is_never_seen():
    """The turn ended before any check saw "cancelling": the Stop was
    recorded when you pressed it, so it's still Stopped, not Trouble."""
    w = Window()
    w.update(state="running", turn_id="turn-1")
    stop(w)
    w.update(state="idle", terminal="cancelled")
    assert w.sounds == [sound_events.STOPPED] and w.notified == []


def test_a_stop_pressed_as_a_message_goes_counts_for_its_turn():
    w = Window()
    stop(w, sending=True)  # no turn known yet: the one being sent
    w.update(state="running", turn_id="turn-2")
    w.update(state="idle", terminal="cancelled")
    assert w.sounds == [sound_events.STOPPED]


def test_muse_codes_own_cancel_is_trouble_even_after_an_earlier_stop():
    """A Stop is for its turn only: one that ended unseen doesn't make a
    later cancel yours."""
    w = Window()
    w.update(state="running", turn_id="turn-1")
    stop(w)
    w.replace_watch()  # turn-1's ending update was dropped
    w.start_turn()
    w.update(state="running", turn_id="turn-2")
    w.update(state="idle", terminal="cancelled")
    assert w.sounds == [sound_events.TROUBLE]


def test_a_turn_whose_ending_was_missed_sounds_once_late():
    """Its ending update never reached the window: the next watch's first
    check finds it over, and says so once, rather than never."""
    w = Window()
    w.update(state="running", turn_id="turn-1")
    w.replace_watch()
    w.update(state="idle", terminal="completed")
    w.update(state="idle", terminal="completed")
    assert w.sounds == ["turn end"] and len(w.notified) == 1


def test_a_sent_turn_that_ends_before_its_first_check_still_sounds():
    w = Window()
    w.start_turn()
    w.update(state="idle", terminal="completed")
    assert w.sounds == ["turn end"] and len(w.notified) == 1


def test_an_answered_request_still_listed_doesnt_sound_again():
    """Muse Code drops an answered request a moment after the answer: until
    then it's listed, and isn't a new request."""
    w = Window()
    w.update(state="waiting", pending=(approval(),))
    w.answered(approval())
    w.update(state="waiting", pending=(approval(),))
    assert w.sounds == [sound_events.NEEDS_YOU] and len(w.notified) == 1
    assert sum("Muse Code asks" in text for text in w.said) == 1


def test_the_spoken_request_is_scrubbed_too():
    w = Window()
    statuses = []
    w._status = statuses.append
    secret = "sk-ant-" + "B" * 40
    w.update(state="waiting", pending=(MuseApproval(
        IDENT, "permission-7", "approval", "curl -H 'Authorization: Bearer " + secret + "'",
        choices=({"choiceId": "allow", "label": "Allow once", "scope": "once",
                  "decision": "approved"},)),))
    assert w.said and all(secret not in text for text in w.said)
    assert statuses and all(secret not in text for text in statuses)


def test_an_agent_conversation_hears_muse_codes_own_cancel_as_such():
    w = Window()
    w._agent_quiet = lambda provider, ident: True
    w._agent_owe_reply_sound = lambda provider, ident: True
    w._agent_pay_reply_sound = lambda provider, ident: None
    told = []
    w._agent_turn_ended = lambda *a, **k: told.append(k.get("detail"))
    w.update(state="running", turn_id="turn-1")
    w.update(state="idle", terminal="cancelled")
    assert told and told[-1] != "It was stopped." and "cancelled" in told[-1]


# -- the third review of the sounds work (#701) --------------------------------------------


def test_a_stop_pressed_before_the_first_check_is_yours():
    """The send is done, but no check has seen its turn yet: the window still
    holds the last turn's idle state. A Stop then is for the turn just sent."""
    w = Window()
    w.update(state="idle")
    w.start_turn()
    stop(w)
    w.update(state="running", turn_id="turn-3")
    w.update(state="idle", terminal="cancelled")
    assert w.sounds == [sound_events.STOPPED] and w.notified == []


def test_a_failed_check_doesnt_announce_a_request_again():
    """A check that fails says nothing about requests: the one already
    announced isn't new when the next check lists it again."""
    w = Window()
    w.update(state="waiting", pending=(approval(),))
    w.failed_check()
    w.update(state="waiting", pending=(approval(),))
    assert w.sounds == [sound_events.NEEDS_YOU] and len(w.notified) == 1
    assert sum("Muse Code asks" in text for text in w.said) == 1
    # Back where the Answer command finds it, quietly.
    assert (IDENT, "permission-1", None) in w._muse_approvals


def test_a_request_while_a_turns_outcome_is_unknown_is_announced():
    """A good check of a turn whose outcome is unknown (a send that lost its
    connection) still lists real requests: they're announced and answerable."""
    w = Window()
    w.update(state="unknown", pending=(approval(),),
             notice="Muse Code's turn outcome is unknown. Refresh before sending again.")
    assert w.sounds == [sound_events.NEEDS_YOU] and len(w.notified) == 1
    assert (IDENT, "permission-1", None) in w._muse_approvals


def test_a_failed_check_takes_its_requests_off_the_answer_command():
    """Muse Code isn't answering: its requests can't be answered either, so
    the Answer command passes on to other chats' requests."""
    w = Window()
    w.update(state="waiting", pending=(approval(),))
    w.failed_check()
    assert not any(key[0] == IDENT for key in w._muse_approvals)


def test_a_quick_stop_after_a_missed_ending_is_for_the_new_turn():
    """turn-1's ending never reached the window; you send again and press
    Stop before the first check. The Stop is for the turn just sent, not
    turn-1, whose id is still recorded."""
    w = Window()
    w.update(state="running", turn_id="turn-1")
    w.replace_watch()
    w.start_turn()
    stop(w)
    w.update(state="running", turn_id="turn-2")
    w.update(state="idle", terminal="cancelled")
    assert w.sounds == [sound_events.STOPPED] and w.notified == []


def test_a_stop_while_a_check_is_failing_is_yours():
    """The check's notice says to check the chat; Stop then is yours, though
    the last state is unknown rather than running."""
    w = Window()
    w.update(state="running", turn_id="turn-5")
    w.failed_check()
    stop(w)
    w.update(state="idle", terminal="cancelled")
    assert w.sounds == [sound_events.STOPPED] and w.notified == []


def test_a_failed_check_doesnt_forget_a_request_you_answered():
    w = Window()
    w.update(state="waiting", pending=(approval(),))
    w.answered(approval())
    w.failed_check()
    w.update(state="waiting", pending=(approval(),))
    assert w.sounds == [sound_events.NEEDS_YOU] and len(w.notified) == 1


def test_a_stop_whose_ending_arrives_after_a_new_watch_still_sounds():
    """The monitor sent the ending and stopped watching; before the ending
    reached the window, Stop finishing started a new watch, so that ending
    is ignored. The new watch's first check still ends the turn as yours."""
    w = Window()
    w.update(state="running", turn_id="turn-1")
    stop(w)
    w.replace_watch()  # Stop's done: the old watch had ended, its ending still on its way
    w.update(state="idle", terminal="cancelled")  # the new watch's first check
    assert w.sounds == [sound_events.STOPPED] and w.notified == []


@pytest.mark.parametrize("outcome", ["idle", "error"])
def test_a_stop_that_stopped_nothing_isnt_kept(outcome):
    """Muse Code said nothing was running, or Stop failed: a later cancel of
    Muse Code's own is still Trouble, not your Stop."""
    w = Window()
    w._codex_states, w._feedback = {}, lambda text: None

    def owned_action(action, record):
        if outcome == "error":
            raise OSError("synthetic stop failure")
        return "idle"
    w.sessions = SimpleNamespace(owned_action=owned_action)

    def work(action, done, **kwargs):
        try:
            result, error = action(), False
        except Exception:  # noqa: BLE001 - as _codex_work hands it on
            result, error = None, True
        done(result, error)
    w._codex_work = work
    w._muse_monitor().active = True  # still watched: Stop's done changes nothing there
    w._codex_send_pending[w.record.to_info().key] = 1  # a message on its way
    w._stop_codex_owned(w.record.to_info())
    w._codex_send_pending.clear()
    w.update(state="running", turn_id="turn-4")
    w.update(state="idle", terminal="cancelled")
    assert w.sounds == [sound_events.TROUBLE]
