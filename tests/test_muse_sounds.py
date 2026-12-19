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
        self.store = SimpleNamespace(get=lambda ident, provider=None: self.record)
        self._muse_runtime, self._muse_approvals = {}, {}
        self.token = threading.Event()
        self._muse_monitors = {IDENT: self.token}
        self._closing, self._open = False, self.record.to_info() if loaded else None
        self.sounds, self.notified, self.said = [], [], []

    def _gone(self):
        return False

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
    """Muse Code ends a turn as cancelled only for your Stop: you did it, so
    it's said and sounded, not notified."""
    w = Window()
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
    w.update(state=before)
    w.update(state="idle", terminal=terminal)
    assert w.sounds == [sound]


def test_a_turn_ends_with_its_sound_after_a_check_that_failed():
    """One check failed mid-turn ("unknown"): the turn still ends as itself."""
    w = Window()
    w.update(state="running")
    w.update(state="unknown", notice="Muse Code's running state could not be confirmed.")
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
