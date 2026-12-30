"""Muse Code's pickers that wait for Muse Code don't open late (#701 review,
December 30, point 4).

Change Model, Change Effort, Change Permission Mode, Stop Background Task and
Insert Command or Skill each ask Muse Code first. Opening when it answers,
wherever you are by then, would take what you're typing, so they go through
_codex_may_open as Codex's and Copilot's do, and say something while you
wait. Synthetic only; no Muse Code process is started."""
import pytest

wx = pytest.importorskip("wx")
import fake_env  # noqa: E402
from test_muse_chat_menu import world  # noqa: E402,F401  (the fixture)

#: Each command, and what Muse Code answers it with.
COMMANDS = [
    ("_change_muse_model", [("synthetic-model", "Synthetic model", True)]),
    ("_change_muse_effort", ((("low", "Low"),), "low")),
    ("_change_muse_mode", (((":ask-me", "Ask me"),), ":ask-me")),
    ("_stop_muse_task", [{"id": "task-1", "label": "Synthetic task"}]),
    ("_muse_skills", []),
]


def asked(world, method):
    """Ask for ``method`` in the open owned chat, holding Muse Code's answer."""
    frame = world.frame
    frame.open_session(world.owned)
    assert fake_env.pump(lambda: frame._chat_loaded and not frame._reader_busy)
    held = []
    frame._codex_work = lambda action, done, *a, **k: held.append(done)
    world.reset()
    getattr(frame, method)(world.owned)
    assert len(held) == 1
    return held[0]


@pytest.mark.parametrize("method,answer", COMMANDS)
def test_it_says_its_waiting_for_muse_code(world, method, answer):
    asked(world, method)
    assert any(text.startswith("Getting") for text in world.said), world.said


@pytest.mark.parametrize("method,answer", COMMANDS)
def test_it_doesnt_open_once_youve_moved_on(world, method, answer):
    done = asked(world, method)
    world.frame.reply_text.SetValue("Synthetic words typed meanwhile")
    done(answer, False)
    assert world.dialogs == []
    assert "you've moved on, so nothing opened" in world.said[-1]


@pytest.mark.parametrize("method,answer", COMMANDS)
def test_it_opens_if_you_havent(world, method, answer):
    done = asked(world, method)
    done(answer, False)
    assert world.dialogs
