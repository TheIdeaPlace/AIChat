"""Quitting, and installing an update, notice a Muse Code chat at work
(#701, second review): its process ends with the app, and its turn with it.
Windowless: MainFrame's own counts, on a stand-in window."""
import pytest

from test_muse_sounds import IDENT, Window, approval

pytest.importorskip("wx")

from thechatplace.ui.main_frame import MainFrame  # noqa: E402


@pytest.fixture
def w():
    window = Window()
    window._runners, window._codex_states, window._relay_waiting = {}, {}, {}
    window._running_codex_keys = lambda: MainFrame._running_codex_keys(window)
    window._active_owned_turn_count = lambda: MainFrame._active_owned_turn_count(window)
    window._scheduled_chat_count = lambda: MainFrame._scheduled_chat_count(window)
    return window


def _counted(w):
    """(chats the quit question counts, whether an update is held back)."""
    return MainFrame._running_turn_count(w), MainFrame._update_blocked_by_turns(w)


def test_a_muse_chat_at_work_counts(w):
    assert _counted(w) == (0, False)
    w.update(state="running", turn_id="turn-1")
    assert _counted(w) == (1, True)
    w.update(state="idle", terminal="completed")
    assert _counted(w) == (0, False)


def test_a_muse_chat_waiting_for_an_answer_counts_once(w):
    w.update(state="waiting", turn_id="turn-1", pending=(approval(),))
    assert _counted(w) == (1, True)


def test_a_muse_chat_working_in_the_background_counts(w):
    """Its turn has ended, but a command or workflow it left running would
    stop with the app."""
    w.update(state="running", turn_id="turn-1")
    w.update(state="idle", background=True, terminal="completed")
    assert _counted(w) == (1, True)


def test_a_turn_just_sent_counts_before_its_first_check(w):
    """Muse Code took the message; the window still holds the last turn's
    idle state for a few seconds."""
    w.update(state="idle")
    w.start_turn()
    assert _counted(w) == (1, True)
    w.update(state="idle", terminal="completed")
    assert _counted(w) == (0, False)


def test_a_turn_whose_last_check_failed_still_counts(w):
    w.update(state="running", turn_id="turn-1")
    w.failed_check()
    assert _counted(w) == (1, True)


def test_a_chat_only_unknown_from_before_doesnt_hold_an_update_back(w):
    """No turn was seen here: a send an earlier run left unsettled would
    otherwise ask at every quit."""
    w.update(state="unknown", notice="Muse Code's turn outcome is unknown.")
    assert _counted(w) == (0, False)


def test_a_message_on_its_way_isnt_counted_twice(w):
    w._codex_send_pending[f"muse:{IDENT}"] = 1
    w.start_turn()
    assert _counted(w) == (1, True)
