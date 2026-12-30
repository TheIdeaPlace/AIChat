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


def test_no_turn_seen_ending_changes_nothing():
    w = Window()
    w.update(state="idle")
    assert w.saved == []
