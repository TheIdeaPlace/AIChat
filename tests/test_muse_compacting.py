"""Compacting a Muse Code chat (#701, second review): followed by the monitor
rather than one of the window's shared workers, and counted when quitting.
Windowless: MainFrame's own methods, on a stand-in window. Synthetic only."""
from types import SimpleNamespace

import pytest

pytest.importorskip("wx")

from test_muse_quit import w as quit_window  # noqa: E402,F401

from thechatplace import sound_events  # noqa: E402
from thechatplace.muse_monitor import COMPACTION_SECONDS, MuseMonitor  # noqa: E402
from thechatplace.providers.muse_connection import MuseHistoryError, MuseRequestTimeout  # noqa: E402
from thechatplace.ui import codex_chats  # noqa: E402
from thechatplace.ui.main_frame import MainFrame  # noqa: E402


@pytest.fixture
def compacting(quit_window, monkeypatch):  # noqa: F811
    """A chat being compacted: ``states`` is what each check finds."""
    window = quit_window
    window.clock, window.states = [0.0], ["inProgress"]
    window.pool_used = []
    window._pool = SimpleNamespace(submit=lambda fn, *a: window.pool_used.append(fn))
    window._refuse_while_readying = lambda key: False
    window._feedback = window.said.append
    monkeypatch.setattr(codex_chats.wx, "CallAfter", lambda fn, *args: fn(*args))

    def owned(action, record, *args):
        if action == "compact":
            return ("old",)
        assert (action, args) == ("compaction_state", (("old",),))
        state = window.states.pop(0) if len(window.states) > 1 else window.states[0]
        if isinstance(state, Exception):
            raise state
        return state
    window.sessions = SimpleNamespace(owned_action=owned)
    monitor = MuseMonitor(lambda *a: {"state": "idle"}, lambda *a: None,
                          clock=lambda: window.clock[0], start=False)
    window._muse_monitor = lambda: monitor

    def check():
        window.clock[0] += COMPACTION_SECONDS
        monitor.run_due()
    window.check = check
    return window


def _compact(window):
    """/compact, and what the window asked its workers to do, done."""
    window._muse_compact(window.record.to_info())
    while window.pool_used:
        window.pool_used.pop(0)()
        if len(window.pool_used) > 5:
            break


def test_following_a_compaction_leaves_the_windows_workers_free(compacting):
    window = compacting
    window._muse_compact(window.record.to_info())
    asking = window.pool_used.pop(0)  # asking Muse Code to compact: seconds
    asking()
    assert not window.pool_used  # and nothing kept a worker to follow it
    window.states[:] = ["completed"]
    window.check()
    assert window.said[-1] == "Synthetic Muse: context compacted."
    assert window.sounds == [sound_events.COMPACTED]


def test_a_compacting_chat_counts_when_quitting(compacting):
    """Its compaction would end with the app, as a turn would."""
    window = compacting
    counted = lambda: (MainFrame._running_turn_count(window),  # noqa: E731
                       MainFrame._update_blocked_by_turns(window))
    assert counted() == (0, False)
    window._muse_compact(window.record.to_info())
    assert counted() == (1, True)  # being asked for
    window.pool_used.pop(0)()
    window.check()
    assert counted() == (1, True)
    window.states[:] = ["completed"]
    window.check()
    assert counted() == (0, False)


def test_a_compaction_muse_code_refuses_isnt_counted(compacting):
    window = compacting

    def refuse(action, record, *args):
        raise MuseHistoryError("Synthetic refusal.")
    window.sessions = SimpleNamespace(owned_action=refuse)
    _compact(window)
    assert window.said[-1] == "Synthetic refusal."
    assert MainFrame._running_turn_count(window) == 0


def test_a_long_chats_slow_check_doesnt_end_the_compactions_watch(compacting):
    """The check reads the whole chat. One that ran out of time while Muse
    Code answers others says nothing of the compaction."""
    window = compacting
    window.states[:] = [MuseRequestTimeout(), "completed"]
    _compact(window)
    window.check()
    assert not any("hasn't said" in text for text in window.said)
    window.check()
    assert window.said[-1] == "Synthetic Muse: context compacted."


def test_a_compaction_that_cant_be_checked_is_said_and_not_counted(compacting):
    window = compacting
    window.states[:] = [MuseHistoryError("Synthetic failure.")]
    _compact(window)
    window.check()
    assert "hasn't said whether it compacted" in window.said[-1]
    assert MainFrame._running_turn_count(window) == 0
