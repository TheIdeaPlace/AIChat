"""The NVDA CI job's own logic (#936), without NVDA or a window: that every
shared step's keys can be pressed on Windows, how NVDA's log is read, which
expectations a step gives NVDA, and what counts as a result that changed."""
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))

import nvda_speech  # noqa: E402
import orca_speech  # noqa: E402
from orca_speech import Step  # noqa: E402


def test_every_nvda_step_has_keys_windows_can_press():
    """A key name the Windows side can't map would stop the job mid-run."""
    for step in nvda_speech.steps():
        for key in nvda_speech.keys(step):
            assert nvda_speech.chord(key), (step.name, key)


def test_windows_keys_replace_orcas_only_where_given():
    assert nvda_speech.keys(Step("x", ["Escape"])) == ["Escape"]
    assert nvda_speech.keys(Step("x", ["Escape"], keys_nvda=["Escape", "Escape"])) == \
        ["Escape", "Escape"]


def test_orcas_role_words_become_nvdas():
    step = Step("x", ["Tab"], expect=["OK push button"], refuse=["Cancel Push Button"])
    assert nvda_speech.expected(step) == ["OK button"]
    assert nvda_speech.refused(step) == ["Cancel button"]


def test_a_chord_is_its_modifiers_then_its_key():
    assert nvda_speech.chord("ctrl+shift+v") == [0x11, 0x10, ord("V")]
    assert nvda_speech.chord("hold:ctrl+4") == [0x11, ord("4")]
    assert nvda_speech.chord("shift+Tab") == [0x10, 0x09]
    assert nvda_speech.chord("F10") == [0x79]
    assert nvda_speech.chord("ctrl+comma") == [0x11, 0xBC]
    with pytest.raises(ValueError):
        nvda_speech.chord("ctrl+é")


def test_steps_names_are_unique_enough_to_report():
    """A changed-between-runs report names steps; two of one name in a row
    would be ambiguous, but the list may reuse a name far apart."""
    names = [s.name for s in nvda_speech.steps()]
    assert all(a != b for a, b in zip(names, names[1:]))


def test_nvda_expects_the_app_announcements_unless_told_otherwise():
    plain = Step("x", ["Tab"], expect=["Close"], expect_dbus=["Saved"], expect_50=["Orca 50 only"],
                 refuse=["unlabeled"])
    assert nvda_speech.expected(plain) == ["Close", "Saved"]
    assert nvda_speech.refused(plain) == ["unlabeled"]
    own = Step("x", ["Tab"], expect=["Close push button"], expect_nvda=["Close", "button"],
               refuse_nvda=[])
    assert nvda_speech.expected(own) == ["Close", "button"]
    assert nvda_speech.refused(own) == []
    # [] is "check nothing", not "use Orca's".
    assert nvda_speech.expected(Step("x", ["Tab"], expect=["GTK's"], expect_nvda=[])) == []


def test_steps_left_out_for_one_reader_are_left_out():
    nvda_only = [s.name for s in orca_speech.STEPS if not s.orca]
    assert "F5, the counts" in nvda_only
    assert all(s.nvda for s in orca_speech.STEPS if not s.orca)
    assert set(nvda_only) <= {s.name for s in nvda_speech.steps()}


def test_focus_is_proven_by_typing_for_both_readers():
    typed = [s for s in orca_speech.STEPS if s.reply_is]
    assert typed and all(s.orca and s.nvda for s in typed)
    assert "reply-text" in orca_speech.TRIGGERS


def test_nvda_log_lines_become_what_was_said():
    log = ("IO - speech.speech.speak (07:21:15.959) - MainThread (5188):\n"
           "Speaking [LangChangeCommand ('en'), 'Session list', 'list', 'Alt+ l', "
           "CancellableSpeech (still valid)]\n"
           "IO - inputCore.InputManager.executeGesture (07:21:29.718) - winInputHook (2468):\n"
           "Input: kb(desktop):control+1\n"
           "IO - speech.speech.speak (07:21:16.000) - MainThread (5188):\n"
           "Speaking [\"It's  done\", BreakCommand(time=100), 'next']\n")
    assert nvda_speech.spoken_in(log) == ["Session list list Alt+ l", "It's done next"]


def test_found_ignores_case_and_spacing_and_takes_a_pattern():
    said = ["4 sessions: 1 needs you,", "0   working."]
    assert nvda_speech.found("4 SESSIONS: 1 needs you, 0 working", said)
    assert nvda_speech.found(r"re:\d+ sessions?:", said)
    assert not nvda_speech.found("5 sessions", said)


def test_doubled_speech_is_said_again_straight_after():
    assert nvda_speech.doubled(["a", "a", "b", "a"]) == ["a"]
    assert nvda_speech.doubled(["a", "b", "a"]) == []


def test_a_step_that_passes_once_and_fails_once_changed():
    def run(*outcomes):
        return {"steps": [{"passed": p} for p in outcomes]}
    runs = [run(True, True, False), run(True, False, False), run(True)]
    assert nvda_speech.changed_between_runs(runs, 3) == [1]


def _step(passed=True, missing=(), refused=(), exited=None):
    return {"passed": passed, "missing": list(missing), "refused": list(refused),
            "app_exited": exited}


def test_the_self_test_passes_only_on_its_own_mismatch():
    never = nvda_speech.NEVER_SAID
    caught = {"steps": [_step(), _step(False, [never])]}
    assert nvda_speech.mismatch_caught([caught])
    # The step before failing too, or the last failing for another reason,
    # is the check broken, not the mismatch caught.
    assert not nvda_speech.mismatch_caught([{"steps": [_step(False, ["x"]),
                                                       _step(False, [never])]}])
    assert not nvda_speech.mismatch_caught([{"steps": [_step(), _step(False, [never, "y"])]}])
    assert not nvda_speech.mismatch_caught([{"steps": [_step(), _step(False, [never],
                                                                      exited=1)]}])
    assert not nvda_speech.mismatch_caught([{"steps": [_step(), _step(True)]}])
    assert not nvda_speech.mismatch_caught([])


def test_only_steps_with_a_filed_reason_may_say_something_twice():
    allowed = [s for s in orca_speech.STEPS if s.doubles_ok]
    assert allowed
    for step in allowed:
        assert step.doubles_ok.startswith("#") or "probe" in step.doubles_ok \
            or "copilot_chat" in step.doubles_ok, step.name


def test_it_refuses_to_run_outside_ci_without_here(monkeypatch):
    monkeypatch.delenv("GITHUB_ACTIONS", raising=False)
    with pytest.raises(SystemExit, match="never on a PC someone is using"):
        nvda_speech.main(["check"])


def test_once_fails_a_phrase_said_twice_or_not_at_all():
    """``Step.once`` (#876): the session list's Alt+L reads the open chat's row
    once; NVDA reading it twice (#933) fails the step, under Orca too."""
    step = Step("Alt+L", ["alt+l"], once=["Visual probe"])
    assert orca_speech.not_once(step, ["Session list", "Visual probe, needs you"]) == []
    assert orca_speech.not_once(step, ["Visual probe", "Visual  probe"]) == [
        "'Visual probe' said 2 times"]
    assert orca_speech.not_once(step, ["Fix the flaky upload test"]) == [
        "'Visual probe' said 0 times"]
    alt_l = [s for s in orca_speech.STEPS if s.keys == ["alt+l"]]
    assert alt_l and all(s.once == ["Visual probe"] for s in alt_l)
