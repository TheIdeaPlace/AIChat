"""A Muse Code request with several steps (#701 review, December 30, point 1).

A command with several stages keeps its approvalId and moves
currentRequirementId.sourceIndex on after each answer
(dev-notes/muse-code-execution.md). Each step is a request of its own: the
second is announced, Answer lists it, and the chat needs you, though the
first was answered. Synthetic only."""
import pytest

pytest.importorskip("wx")

from test_muse_sounds import IDENT, Window  # noqa: E402

from thechatplace import sound_events  # noqa: E402
from thechatplace.providers.muse import MuseApproval  # noqa: E402


def step(index, request_id="permission-1"):
    return MuseApproval(IDENT, request_id, "approval", f"Synthetic stage {index + 1}",
                        choices=({"choiceId": "allow", "label": "Allow once", "scope": "once",
                                  "decision": "approved"},),
                        requirement={"approvalId": request_id, "sourceIndex": index})


def waiting(window):
    """What Answer offers and Needs you is shown for: the window's waiting requests."""
    return [approval for approval in window._muse_approvals.values()]


def test_the_second_step_of_a_request_is_a_new_request():
    w = Window()
    w.update(state="waiting", pending=(step(0),))
    w.answered(step(0))
    w.update(state="waiting", pending=(step(1),))
    assert w.sounds == [sound_events.NEEDS_YOU, sound_events.NEEDS_YOU]
    assert len(w.notified) == 2
    assert [a.summary for a in waiting(w)] == ["Synthetic stage 2"]


def test_an_answered_step_still_listed_a_moment_isnt_new_again():
    w = Window()
    w.update(state="waiting", pending=(step(0),))
    w.answered(step(0))
    w.update(state="waiting", pending=(step(0),))
    assert w.sounds == [sound_events.NEEDS_YOU] and waiting(w) == []


def test_a_question_with_no_steps_is_still_answered_once():
    w = Window()
    question = MuseApproval(IDENT, "question-1", "question", "Synthetic question")
    w.update(state="waiting", pending=(question,))
    w.answered(question)
    w.update(state="waiting", pending=(question,))
    assert w.sounds == [sound_events.NEEDS_YOU] and waiting(w) == []
