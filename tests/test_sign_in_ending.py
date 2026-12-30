"""When the Claude Code sign-in runs out (#1009)."""
from datetime import date
from types import SimpleNamespace

import pytest

from thechatplace import signin, usage

TODAY = date(2026, 11, 17)


@pytest.mark.parametrize("text, words", [
    ("Login method: Claude Max\nSign-in ends: between 2026-11-20 and 2026-11-23 "
     "(2026-11-23T17:04:11.000Z)\n", "ends between 20 November and 23 November."),
    ("Sign-in ends: on 2027-01-02 (2027-01-02T00:00:00.000Z)", "ends on 2 January 2027."),
    ("\x1b[1mSign-in ends:\x1b[0m any day now", "could end any day now."),
    ("Sign-in may have ended", "could end any day now."),
    ("Sign-in ends: between 2026-11-16 and 2026-11-19", "could end any day now."),
])
def test_the_end_as_claude_code_says_it(text, words):
    assert signin.read_ending(text).words(TODAY) == f"Your Claude Code sign-in {words}"


@pytest.mark.parametrize("text", ["", None, "Login method: Claude Max", "Sign-in ends: soon",
                                  "Sign-in ends: 2026-13-45", "Not signed in"])
def test_no_date_that_can_be_read_is_no_warning(text):
    assert signin.read_ending(text) is None


@pytest.mark.parametrize("text, near", [
    ("Sign-in ends: between 2026-11-22 and 2026-11-25", True),
    ("Sign-in ends: between 2026-11-23 and 2026-11-26", False),
    ("Sign-in ends: any day now", True)])
def test_a_few_days_ahead_is_near(text, near):
    assert signin.read_ending(text).near(TODAY) == near


@pytest.mark.parametrize("text, ended", [
    ("Failed to authenticate: this login reached its time limit and cannot be renewed. Run "
     "`claude auth login`", True),
    ("Login expired \u00b7 Please run /login", True),
    ("API Error: 401 the token expired", False), ("", False), (None, False)])
def test_a_sign_in_that_ran_out_is_told_from_other_errors(text, ended):
    assert signin.ran_out(text) == ended
    assert usage.friendly_error(text).startswith("Your Claude Code sign-in has ended") == ended \
        if text else usage.friendly_error(text) == text


def test_only_a_subscriptions_sign_in_is_asked_when_it_ends(monkeypatch):
    asked = []

    def run(argv, **options):
        asked.append((argv, options))
        return SimpleNamespace(stdout="Sign-in ends: any day now")
    monkeypatch.setattr(signin.platform_paths, "claude_executable", lambda: "claude")
    for method, ending in (("claude.ai", signin.Ending()), ("oauth_token", None), ("api_key", None)):
        monkeypatch.setattr(signin, "check", lambda m=method: signin.SignIn(True, True, m))
        assert signin.check_with_ending(run=run).ending == ending
    assert [argv for argv, _options in asked] == [["claude", "auth", "status", "--text"]]
    assert "ANTHROPIC_API_KEY" not in asked[0][1]["env"]


def test_a_claude_code_that_doesnt_answer_gives_no_date(monkeypatch):
    def run(argv, **options):
        raise OSError("gone")
    monkeypatch.setattr(signin.platform_paths, "claude_executable", lambda: "claude")
    monkeypatch.setattr(signin, "check", lambda: signin.SignIn(True, True, "claude.ai"))
    assert signin.check_with_ending(run=run).ending is None
