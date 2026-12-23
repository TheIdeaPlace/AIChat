"""Usage and Spending's contract and its built-in sources, without wx."""
import datetime
import json
import sys
import threading
import time
from pathlib import Path

import pytest

from thechatplace import platform_paths
from thechatplace.claude_cli import TurnRunner, child_environment
from thechatplace.providers import usage_figures as uf
from thechatplace.providers import usage_sources
from thechatplace.spend_ledger import SpendLedger

NOW = time.mktime((2026, 12, 21, 15, 0, 0, 0, 0, -1))
FAKE_CLAUDE = Path(__file__).with_name("fake_claude.py")


@pytest.fixture(autouse=True)
def data_dir(tmp_path, monkeypatch):
    monkeypatch.setattr(platform_paths, "app_data_dir", lambda: tmp_path)
    monkeypatch.setattr(platform_paths, "has_secret", lambda name: False)
    # Claude Code is here unless a test says not.
    monkeypatch.setattr(platform_paths, "find_claude",
                        lambda: platform_paths.ClaudeLookup("claude"))
    return tmp_path


class FakeSource:
    id = "fake-provider"
    name = "Fake plan"

    def figures(self, now):
        return [uf.Figure(self.name, "Monthly allowance", "30% used", share=0.3,
                          source=uf.SOURCE_LIVE, as_of=now - 120)]


@pytest.fixture
def fake_source():
    source = FakeSource()
    uf.register(source)
    yield source
    uf.unregister(source.id)


# -- the command and its key ----------------------------------------------------------

def test_the_command_is_ctrl_shift_4_and_cmd_option_4_on_a_mac():
    from thechatplace import commands, keymap
    from thechatplace.ui_text import key_name
    command = commands.command("usage_and_spending")
    assert commands.menu_path("usage_and_spending") == "Tools, Usage and Spending"
    assert commands.menu_label(command, "win32") == "Usag&e and Spending...\tCtrl+Shift+4"
    # wx makes Ctrl Cmd and Alt Option in a Mac's accelerator.
    assert commands.menu_label(command, "darwin") == "Usag&e and Spending...\tCtrl+Alt+4"
    assert commands.default_key(command, "linux") == "Ctrl+Shift+4"
    assert key_name("Ctrl+Shift+4", "darwin") == "Cmd+Option+4"
    assert key_name("Win+Shift+S", "darwin") == "Control+Cmd+Shift+4"
    assert keymap.refusal(keymap.normalize("Ctrl+Alt+4"), "darwin") == ""


def test_a_mac_is_never_told_the_screenshot_key():
    import re
    from thechatplace.ui_text import SHORTCUTS, key_name
    screenshot = re.compile(r"(?<!Control\+)Cmd\+Shift\+4")
    rows = [(key, text) for _section, entries in SHORTCUTS for key, text in entries]
    assert ("Ctrl+Shift+4" in [key for key, _ in rows])
    for key, text in rows:
        assert not screenshot.search(key_name(key, "darwin")), key
        assert not screenshot.search(key_name(text, "darwin")), key
    guide = (Path(__file__).parents[1] / "thechatplace" / "assets" / "user-guide.md").read_text(
        encoding="utf-8")
    assert "Cmd+Option+4 on a Mac" in guide and not screenshot.search(guide)
    # Only the whole key is changed: another key with Shift and a digit isn't.
    assert key_name("Ctrl+Shift+3", "darwin") == "Cmd+Shift+3"


def test_no_command_may_take_a_macs_screenshot_keys():
    from thechatplace import keymap
    for digit in "345":
        assert "screenshot" in keymap.refusal(keymap.normalize(f"Ctrl+Shift+{digit}"), "darwin")
    assert keymap.refusal(keymap.normalize("Ctrl+Shift+4"), "linux") == ""


def test_the_published_shortcuts_give_a_mac_its_own_key():
    from thechatplace.ui_text import shortcuts_text
    published = shortcuts_text(platform="all")
    assert "Ctrl+Shift+4: Usage and Spending (Cmd+Option+4 on a Mac):" in published
    mac = shortcuts_text(platform="darwin")
    assert "Cmd+Option+4: Usage and Spending:" in mac
    assert "on a Mac)" not in mac.split("Cmd+Option+4: Usage and Spending")[1].split("\n")[0]
    docs = Path(__file__).parents[1] / "docs"
    for name in ("keyboard-shortcuts.md", "keyboard-shortcuts.txt", "keyboard-shortcuts.html"):
        assert "Cmd+Option+4 on a Mac" in (docs / name).read_text(encoding="utf-8"), name


def test_a_macs_changed_key_for_usage_and_spending_shows_in_f1(tmp_path, monkeypatch):
    import sys as system
    from thechatplace import keymap
    from thechatplace.ui_text import shortcuts_text
    monkeypatch.setattr(system, "platform", "darwin")
    keys = keymap.KeyMap(tmp_path / "keys.json")
    assert keys.default("usage_and_spending") == "Ctrl+Alt+4"
    assert keys.set("usage_and_spending", "Ctrl+Shift+F12") is None
    text = shortcuts_text(platform="darwin", keys=keys)
    assert "Cmd+Shift+F12: Usage and Spending" in text
    assert "(changed from Cmd+Option+4)" in text
    assert "Cmd+Option+4: Usage and Spending" not in text


# -- the contract -------------------------------------------------------------------

def test_a_registered_provider_appears_with_no_other_change(fake_source):
    groups = uf.gather(NOW)
    group = next(g for g in groups if g.source_id == "fake-provider")
    assert group.name == "Fake plan"
    rows = uf.rows(groups, NOW)
    assert "Fake plan" in rows
    assert "Monthly allowance: 30% used. Read 2 minutes ago." in rows


def test_a_source_needs_an_id_a_name_and_figures():
    class Nameless:
        id, name = "x", ""

        def figures(self, now):
            return []
    with pytest.raises(ValueError):
        uf.register(Nameless())


def test_a_failing_source_says_so_and_the_rest_still_show(fake_source):
    class Broken:
        id, name = "broken", "Broken plan"

        def figures(self, now):
            raise RuntimeError("no")
    uf.register(Broken())
    try:
        groups = {g.source_id: g for g in uf.gather(NOW)}
    finally:
        uf.unregister("broken")
    assert groups["broken"].error == "Broken plan: couldn't read these figures."
    assert groups["fake-provider"].figures


def test_live_figures_are_used_and_saved_ones_when_live_fails():
    class Live:
        id, name = "live-one", "Live plan"
        fail = False

        def figures(self, now):
            return [uf.Figure(self.name, "Limit", "saved", as_of=now - 7200, origin="a chat")]

        def live_figures(self, now):
            if self.fail:
                raise OSError
            return [uf.Figure(self.name, "Limit", "live", source=uf.SOURCE_LIVE, as_of=now)]
    source = Live()
    uf.register(source)
    try:
        assert uf.rows([g for g in uf.gather(NOW) if g.source_id == "live-one"], NOW)[1] \
            == "Limit: live. Read just now."
        assert uf.gather(NOW, live=False)[-1].figures[0].value == "saved"
        source.fail = True
        assert uf.rows([g for g in uf.gather(NOW) if g.source_id == "live-one"], NOW)[1] \
            == "Limit: saved. From a chat, 2 hours ago."
    finally:
        uf.unregister("live-one")


def test_providers_not_set_up_get_no_group():
    ids = [g.source_id for g in uf.gather(NOW)]
    # Claude Code is here, so its plan says something; nothing else is set up.
    assert ids == ["claude-plan"]


def test_without_claude_code_and_no_report_there_is_no_claude_group(monkeypatch):
    monkeypatch.setattr(platform_paths, "find_claude",
                        lambda: platform_paths.ClaudeLookup(None, "Claude Code wasn't found."))
    assert [g.source_id for g in uf.gather(NOW)] == []
    assert uf.all_actions(NOW) == []
    # A report kept from before still shows, with its button.
    usage_sources.save_claude_report({"status": "allowed"}, now=NOW)
    assert [g.source_id for g in uf.gather(NOW)] == ["claude-plan"]
    assert [a.id for a in uf.all_actions(NOW)] == ["claude-plan.check"]


def test_a_running_action_is_known_app_wide():
    assert uf.start_action("x.check")
    try:
        assert uf.action_running("x.check")
        assert not uf.start_action("x.check")
    finally:
        uf.finish_action("x.check")
    assert not uf.action_running("x.check")


def test_ages_in_words():
    assert uf.age_words(NOW - 10, NOW) == "just now"
    assert uf.age_words(NOW - 60, NOW) == "1 minute ago"
    assert uf.age_words(NOW - 7200, NOW) == "2 hours ago"
    yesterday = time.mktime((2026, 12, 20, 21, 40, 0, 0, 0, -1))
    assert uf.age_words(yesterday, NOW) == "yesterday at 9:40 PM"
    older = time.mktime((2026, 12, 3, 9, 5, 0, 0, 0, -1))
    assert uf.age_words(older, NOW) == "on December 3 at 9:05 AM"
    assert uf.date_words(datetime.date(2025, 6, 1), datetime.date(2026, 1, 1)) == "June 1, 2025"


def test_row_words_by_source():
    saved = uf.Figure("P", "Weekly limit", "85% used", as_of=NOW - 7200,
                      origin="your last Claude turn")
    assert uf.row_text(saved, NOW) == ("Weekly limit: 85% used. From your last Claude turn, "
                                       "2 hours ago.")
    yesterday = time.mktime((2026, 12, 20, 21, 40, 0, 0, 0, -1))
    assert uf.row_text(uf.Figure("P", "Weekly limit", "85% used", as_of=yesterday,
                                 origin="your last Claude turn"), NOW).endswith(
        "From your last Claude turn yesterday at 9:40 PM.")
    assert uf.row_text(uf.Figure("P", "Spent", "$2.10", period="today",
                                 source=uf.SOURCE_RECORDS), NOW) \
        == "Spent today: $2.10. Recorded by The Chat Place."
    assert uf.row_text(uf.Figure("P", "", "Something", note=""), NOW) == "Something."


# -- saved reports -------------------------------------------------------------------

def test_reports_are_kept_and_damaged_ones_read_as_none(data_dir):
    assert uf.load_report("claude") is None
    assert uf.save_report("claude", {"status": "allowed"}, NOW)
    assert uf.load_report("claude") == (NOW, {"status": "allowed"})
    (data_dir / uf.REPORTS_FILE).write_text("{not json", encoding="utf-8")
    assert uf.load_report("claude") is None
    (data_dir / uf.REPORTS_FILE).write_text(json.dumps(
        {"reports": {"claude": {"at": "yesterday", "report": {}}}}), encoding="utf-8")
    assert uf.load_report("claude") is None
    # A damaged file is replaced by the next report.
    assert uf.save_report("claude", {"status": "allowed"}, NOW)
    assert uf.load_report("claude")[1] == {"status": "allowed"}


def test_an_oversized_report_is_not_kept():
    assert not uf.save_report("claude", {"x": "y" * (uf.MAX_REPORT_BYTES + 1)}, NOW)
    assert uf.load_report("claude") is None


# -- Claude's plan ---------------------------------------------------------------------

def plan_rows(now=NOW):
    group = next(g for g in uf.gather(now) if g.source_id == "claude-plan")
    return uf.rows([group], now)[1:], group


def report(five=0.12, week=0.85, resets=None, **extra):
    resets = resets or NOW + 3600
    return {"status": "allowed", "unifiedWindows": {
        "five_hour": {"utilization": five, "resetsAt": resets},
        "seven_day": {"utilization": week, "resetsAt": resets + 86400 * 3}}, **extra}


def test_claude_plan_with_nothing_saved():
    rows, group = plan_rows()
    assert rows == ["Usage limits: not known yet. They come with each Claude turn in The Chat "
                    "Place, or choose Check Claude now."]
    assert group.actions[0].label == "Check &Claude now"
    assert group.actions[0].uses_plan_limit


def test_claude_plan_survives_a_restart_with_its_age():
    usage_sources.save_claude_report(report(), now=NOW - 7200)
    rows, group = plan_rows()
    assert rows[0] == ("5-hour limit: 12% used, resets at 4:00 PM. From your last Claude "
                       "turn, 2 hours ago.")
    assert rows[1].startswith("Weekly limit: 85% used, resets on ")
    assert [f.share for f in group.figures] == [0.12, 0.85]
    assert "usage credits" not in group.actions[0].warning


def test_claude_plan_after_a_reset_never_gives_the_old_number():
    usage_sources.save_claude_report(report(resets=NOW - 60), now=NOW - 7200)
    rows, _ = plan_rows()
    assert rows[0].startswith("5-hour limit: reset since; not known until the next Claude turn.")
    assert "85%" in rows[1]


def test_claude_plan_limit_reached_and_usage_credits():
    usage_sources.save_claude_report({**report(), "status": "rejected", "resetsAt": NOW + 3600,
                                      "isUsingOverage": True}, now=NOW)
    rows, group = plan_rows()
    assert rows[0] == "Usage limit reached: it resets at 4:00 PM. From your last Claude turn, just now."
    assert rows[-1].startswith("Usage credits: turns are now charged to usage credits.")
    assert "charged to them" in group.actions[0].warning


def test_claude_plan_keeps_fables_weekly_window():
    fable = {"status": "allowed", "unifiedWindows": {usage_sources.usage.FABLE_WINDOW: {
        "utilization": 0.5, "resetsAt": NOW + 86400}}}
    usage_sources.save_claude_report(fable, paused_model=True, now=NOW - 60)
    usage_sources.save_claude_report(report(), now=NOW)
    rows, _ = plan_rows()
    assert any(row.startswith("Weekly Fable limit: 50% used") for row in rows)


def test_an_old_fable_report_keeps_its_own_age_beside_a_new_haiku_one():
    five_days = NOW - 5 * 86400
    fable = {"status": "allowed", "isUsingOverage": True, "resetsAt": NOW + 86400,
             "unifiedWindows": {usage_sources.usage.FABLE_WINDOW: {
                 "utilization": 0.5, "resetsAt": NOW + 86400}}}
    usage_sources.save_claude_report(fable, paused_model=True, now=five_days)
    # Then Check Claude now, on Haiku, five minutes ago.
    usage_sources.save_claude_report(report(), now=NOW - 300)
    rows, group = plan_rows()
    fable_row = next(row for row in rows if row.startswith("Weekly Fable limit: 50% used"))
    assert fable_row.endswith("From your last Fable turn on December 16 at 3:00 PM.")
    credits = next(row for row in rows if row.startswith("Usage credits:"))
    assert credits.endswith("From your last Fable turn on December 16 at 3:00 PM.")
    others = [row for row in rows if row not in (fable_row, credits)]
    assert others and all(row.endswith("From your last Claude turn, 5 minutes ago.")
                          for row in others)


def test_claude_plan_with_a_corrupt_report_says_not_known(data_dir):
    (data_dir / uf.REPORTS_FILE).write_text(json.dumps(
        {"reports": {"claude": {"at": NOW, "report": ["not", "a", "dict"]}}}), encoding="utf-8")
    rows, _ = plan_rows()
    assert rows[0].startswith("Usage limits: not known yet.")


# -- Check Claude now -------------------------------------------------------------------

class Lookup:
    def __init__(self, path=None, problem=""):
        self.path, self.problem = path, problem


def fake_runner(env_extra):
    def factory(command, cwd, prompt, on_event, **kwargs):
        env = child_environment({**child_environment(), **env_extra})
        return TurnRunner([sys.executable, str(FAKE_CLAUDE), *command[1:]], cwd, prompt,
                          on_event, env=env, **kwargs)
    return factory


def test_check_command_keeps_no_session_and_resumes_none():
    from thechatplace.claude_usage_check import build_check_command
    command = build_check_command("claude")
    assert "--no-session-persistence" in command
    assert "--bare" not in command and "--resume" not in command
    assert command[command.index("--model") + 1] == "haiku"
    assert command[command.index("--tools") + 1] == ""


def test_check_claude_now_saves_fresh_figures(data_dir):
    limits = json.dumps(report(five=0.2))
    source = usage_sources.ClaudePlanSource(
        find=lambda: Lookup("claude"), runner_factory=fake_runner({"FAKE_CLAUDE_LIMITS": limits}))
    said = source.run_action(source.CHECK)
    assert said == "Claude's figures are up to date."
    assert uf.load_report("claude")[1]["unifiedWindows"]["five_hour"]["utilization"] == 0.2
    # It ran in the app's own folder, which keeps no session.
    assert (data_dir / "usage-check").is_dir()


def test_check_claude_now_refuses_an_api_key_credential_source(data_dir):
    source = usage_sources.ClaudePlanSource(
        find=lambda: Lookup("claude"),
        runner_factory=fake_runner({"FAKE_CLAUDE_ACCOUNT": "apikey_env",
                                    "FAKE_CLAUDE_LIMITS": json.dumps(report())}))
    said = source.run_action(source.CHECK)
    assert said.startswith("Couldn't check Claude:")
    assert "API key" in said
    assert uf.load_report("claude") is None


def test_check_claude_now_without_claude():
    source = usage_sources.ClaudePlanSource(
        find=lambda: Lookup(None, "Claude Code wasn't found. To install it, choose Tools, "
                                  "Sign In, Claude Code."))
    assert source.run_action(source.CHECK).startswith("Claude Code wasn't found.")


def test_check_claude_now_when_the_turn_fails():
    source = usage_sources.ClaudePlanSource(
        find=lambda: Lookup("claude"), runner_factory=fake_runner({"FAKE_CLAUDE_MODE": "stderr-key"}))
    said = source.run_action(source.CHECK)
    assert said.startswith("Couldn't check Claude:")
    assert "SECRETSECRET" not in said


def test_check_claude_now_without_a_report():
    source = usage_sources.ClaudePlanSource(find=lambda: Lookup("claude"),
                                            runner_factory=fake_runner({}))
    assert source.run_action(source.CHECK) == (
        "Claude didn't report its usage figures this time, so they weren't updated.")


def test_check_claude_now_that_hangs_is_stopped():
    from thechatplace import claude_usage_check
    stopped = threading.Event()

    class Hangs:
        def __init__(self, *args, **kwargs):
            pass

        def start(self):
            pass

        def cancel(self):
            stopped.set()
    said = claude_usage_check.run_check(lambda info: None, find=lambda: Lookup("claude"),
                                        runner_factory=Hangs, timeout=0.05)
    assert said == "Claude didn't answer in time, so the figures weren't updated."
    assert stopped.is_set()


# -- API ledgers and starting balances ------------------------------------------------------

def settle(ledger, cost, chat="c1"):
    reservation = ledger.reserve(chat)
    ledger.settle(reservation, cost)
    ledger.close(reservation, True)


@pytest.fixture
def ledgers(data_dir, monkeypatch):
    claude = SpendLedger(data_dir)
    openai = SpendLedger(data_dir / "openai-billing")
    monkeypatch.setattr(usage_sources, "_claude_ledger", lambda: claude)
    monkeypatch.setattr(usage_sources, "_openai_ledger", lambda: openai)
    fresh_registry()
    yield claude, openai
    fresh_registry()


def fresh_registry():
    """The built-in sources, made again with whatever ledgers are patched in."""
    uf._SOURCES.clear()
    uf._BUILTINS_LOADED = False


def test_ledger_figures_show_once_anything_is_spent(ledgers):
    claude, _ = ledgers
    assert "claude-api" not in [g.source_id for g in uf.gather()]
    settle(claude, 1.25)
    group = next(g for g in uf.gather() if g.source_id == "claude-api")
    rows = uf.rows([group])
    assert rows[0] == "Claude API credits"
    assert "Spent today: $1.25. Recorded by The Chat Place." in rows
    assert "Left of your $20.00 limit: $18.75. Recorded by The Chat Place." in rows


def test_balance_arithmetic():
    balance = uf.Balance(50.0, datetime.date(2026, 12, 1))
    assert uf.balance_left(balance, 31.4) == pytest.approx(18.6)
    assert uf.balance_left(balance, 80) == 0.0
    assert uf.balance_left(balance, -5) == 50.0
    assert uf.balance_text(balance, 31.4, datetime.date(2026, 12, 21)) == (
        "About $18.60 left of $50.00, from spending recorded in The Chat Place since "
        "December 1. Spending outside The Chat Place isn't counted.")


def test_check_balance_says_which_field_is_wrong():
    today = datetime.date(2026, 12, 21)
    for amount in ("50,50", "fifty", "0", "nan", "1e12"):
        assert uf.check_balance(amount, "2026-12-01", today)[2] == uf.AMOUNT_FIELD, amount
    for start in ("yesterday", "2027-01-01"):
        assert uf.check_balance("50", start, today)[2] == uf.START_FIELD, start
    assert uf.check_balance("50", "2026-12-01", today)[2] is None


def test_parse_balance():
    today = datetime.date(2026, 12, 21)
    assert uf.parse_balance("$1,000", "2026-12-01", today) == (
        uf.Balance(1000.0, datetime.date(2026, 12, 1)), "")
    assert uf.parse_balance("50", "12/1/2026", today)[0].start == datetime.date(2026, 12, 1)
    assert uf.parse_balance("fifty", "2026-12-01", today)[0] is None
    assert uf.parse_balance("0", "2026-12-01", today)[1] == "The starting balance must be more than nothing."
    assert uf.parse_balance("50", "yesterday", today)[1].startswith("Type the start date")
    assert uf.parse_balance("50", "2027-01-01", today)[1] == "The start date can't be in the future."
    assert uf.parse_balance("nan", "2026-12-01", today)[0] is None


def test_starting_balance_counts_spending_since_its_date_across_resets(ledgers, data_dir):
    claude, openai = ledgers
    start = datetime.date.fromtimestamp(time.time())
    uf.set_starting_balance("claude-api", uf.Balance(50.0, start))
    settle(claude, 10.0)
    claude.reset()
    settle(claude, 2.5)
    group = next(g for g in uf.gather() if g.source_id == "claude-api")
    assert group.figures[-1].value.startswith("About $37.50 left of $50.00, from spending recorded")
    # The OpenAI ledger's balance is its own.
    assert "openai-api" not in [g.source_id for g in uf.gather()]
    uf.set_starting_balance("openai-api", uf.Balance(5.0, start))
    group = next(g for g in uf.gather() if g.source_id == "openai-api")
    assert group.figures[-1].value.startswith("About $5.00 left of $5.00")
    uf.set_starting_balance("openai-api", None)
    assert uf.starting_balance("openai-api") is None


def test_spending_before_the_start_date_is_not_counted(ledgers, data_dir):
    claude, _ = ledgers
    settle(claude, 4.0)
    assert claude.spent_since(time.time() + 3600) == 0.0
    assert claude.spent_since(0) == pytest.approx(4.0)


def test_a_balance_is_worked_out_again_once_reset_puts_damage_behind_you(ledgers, data_dir):
    claude, _ = ledgers
    settle(claude, 2.0)
    with open(claude.path, "ab") as handle:
        handle.write(b"{damaged\n")
    assert claude.spent_since(0) is None
    claude.reset()
    settle(claude, 1.0)
    assert not claude.totals().problem
    # Across the Reset, from the start: both settlements, not the damage.
    assert claude.spent_since(0) == pytest.approx(3.0)
    # What the damaged line held isn't known, so nothing counted across it is
    # given as the whole of it (#972).
    assert claude.spending_since(0) == (pytest.approx(3.0), True)
    uf.set_starting_balance("claude-api", uf.Balance(50.0, datetime.date(2026, 1, 1)))
    group = next(g for g in uf.gather() if g.source_id == "claude-api")
    assert group.figures[-1].value == (
        "About $47.00 left of $50.00, from spending recorded in The Chat Place since "
        f"{uf.date_words(datetime.date(2026, 1, 1))}. A damaged part of that record can't be "
        "counted, so this may be wrong. Spending outside The Chat Place isn't counted.")
    rows = uf.rows([group])
    assert "Spending record: a damaged part of the spending record can't be counted." in rows
    assert "Spent today: $3.00, without the damaged part. Recorded by The Chat Place." in rows
    assert ("Spent in the last 7 days: $3.00, without the damaged part. "
            "Recorded by The Chat Place.") in rows
    # The total since the Reset has no damage in it.
    assert any(row.startswith("Spent since the total was reset on ")
               and row.endswith(": $1.00. Recorded by The Chat Place.") for row in rows)


def test_only_totals_that_reach_back_past_the_damage_say_so(data_dir):
    import json as js
    day = 86400
    midnight = datetime.datetime.fromtimestamp(NOW).replace(
        hour=0, minute=0, second=0, microsecond=0).timestamp()
    noon = midnight + day / 2

    def line(at, **kept):
        return js.dumps(dict(kept, at=at)) + "\n"

    def totals(*lines, now=noon):
        ledger = SpendLedger(data_dir, clock=lambda: now)
        ledger.path.write_text("".join(lines), encoding="utf-8")
        return ledger, ledger.totals()
    old = line(noon - 9 * day, type="settle", id="a", cost=1.0)
    reset = line(noon - 2 * day, type="reset", keep=[])
    new = line(noon - 60, type="settle", id="b", cost=0.5)
    # Damaged between nine and two days ago: in the last 7 days, perhaps.
    ledger, found = totals(old, "{damaged\n", reset, new)
    assert not found.problem
    assert (found.today_short, found.last_7_days_short) == (False, True)
    assert ledger.spending_since(noon - 10 * day) == (pytest.approx(1.5), True)
    assert ledger.spending_since(noon - day) == (pytest.approx(0.5), False)
    # No damage at all, and damage nothing now reaches back to.
    assert not totals(old, reset, new)[1].last_7_days_short
    longer_ago = line(noon - 8 * day, type="reset", keep=[])
    assert not totals(old, "{damaged\n", longer_ago, new)[1].last_7_days_short
    # The clock was put back after it: dated by the good line before it.
    put_back = line(noon - 20 * day, type="reset", keep=[])
    assert totals(new, "{damaged\n", put_back)[1].today_short
    # The last line, with nothing after it to say when.
    found = totals(old, reset, new, "{damaged\n")[1]
    assert found.problem and found.today_short
    # A line that reads but can't be right is dated by itself.
    wrong = line(noon - 3 * day, type="correction", id="a", cost=-5.0)
    found = totals(old, wrong, reset, new)[1]
    assert (found.today_short, found.last_7_days_short) == (False, True)


def test_usage_and_context_says_when_spending_cant_all_be_counted(ledgers, data_dir):
    from thechatplace import usage
    claude, _ = ledgers
    with open(claude.path, "ab") as handle:
        handle.write(b"{damaged\n")
    claude.reset()
    lines = usage.api_credit_lines(claude.totals())
    assert lines[:3] == [
        "API credits: a damaged part of the spending record can't be counted",
        "API credits today: not known", "API credits in the last 7 days: not known"]
    assert "API credits since the total was reset: nothing" in lines


def test_a_correction_is_dated_by_the_spending_it_takes_back(data_dir):
    import json as js
    ledger = SpendLedger(data_dir)
    start = NOW
    lines = [{"type": "reserve", "id": "r1", "amount": 5.0, "chat": "codex-api:c", "at": start - 86400},
             {"type": "settle", "id": "r1", "cost": 4.0, "chat": "codex-api:c", "at": start - 86400},
             {"type": "settle", "id": "r1", "cost": 1.0, "chat": "codex-api:c", "at": start + 60},
             {"type": "correction", "id": "r1", "cost": -0.5, "chat": "codex-api:c",
              "at": start + 120}]
    ledger.path.write_text("".join(js.dumps(line) + "\n" for line in lines), encoding="utf-8")
    # The correction takes back the latest spending (after the start).
    assert ledger.spent_since(start) == pytest.approx(0.5)
    lines[-1]["cost"] = -1.5  # more than was spent since: some from before
    ledger.path.write_text("".join(js.dumps(line) + "\n" for line in lines), encoding="utf-8")
    assert ledger.spent_since(start) == pytest.approx(0.0)


def test_a_decimal_comma_is_refused():
    today = datetime.date(2026, 12, 21)
    assert uf.parse_balance("50,50", "2026-12-01", today)[0] is None
    assert "period before the cents" in uf.parse_balance("50,50", "2026-12-01", today)[1]
    assert uf.parse_balance("1,000,000", "2026-12-01", today)[0].amount == 1_000_000
    assert uf.parse_balance("1,000.50", "2026-12-01", today)[0].amount == 1000.5
    assert uf.parse_balance("10,00", "2026-12-01", today)[0] is None


def test_a_damaged_ledger_gives_no_balance_estimate(ledgers, data_dir):
    claude, _ = ledgers
    uf.set_starting_balance("claude-api", uf.Balance(50.0, datetime.date(2026, 1, 1)))
    settle(claude, 1.0)
    with open(claude.path, "ab") as handle:
        handle.write(b"{damaged\n")
    group = next(g for g in uf.gather() if g.source_id == "claude-api")
    rows = uf.rows([group])
    assert any(row.startswith("Spending record:") for row in rows)
    assert "Starting balance: not worked out: the record of spending can't be read." in rows


def test_damaged_balances_file_reads_as_none(data_dir):
    (data_dir / uf.BALANCES_FILE).write_text("[]", encoding="utf-8")
    assert uf.starting_balance("claude-api") is None
    (data_dir / uf.BALANCES_FILE).write_text(json.dumps(
        {"balances": {"claude-api": {"amount": -3, "start": "2026-12-01"}}}), encoding="utf-8")
    assert uf.starting_balance("claude-api") is None
    (data_dir / uf.BALANCES_FILE).write_text(json.dumps(
        {"balances": {"claude-api": {"amount": 3, "start": "soon"}}}), encoding="utf-8")
    assert uf.starting_balance("claude-api") is None


def test_balance_sources_are_the_ledgers():
    assert [s.id for s in uf.balance_sources()] == ["claude-api", "openai-api"]


# -- Codex and Copilot, from their last read --------------------------------------------------

CODEX_REPORT = {"rateLimitsByLimitId": {"codex": {"limitName": "Codex", "primary": {
    "usedPercent": 40, "windowDurationMins": 300, "resetsAt": int(NOW + 3600)}}}}


def test_codex_figures_come_from_its_last_read_with_their_age():
    uf.save_report("codex", CODEX_REPORT, NOW - 300)
    group = next(g for g in uf.gather(NOW) if g.source_id == "codex-plan")
    assert uf.rows([group], NOW) == [
        "Codex plan",
        "Codex 5-hour limit: 40% used, 60% remaining, resets at 4:00 PM. From the last Codex "
        "usage read, 5 minutes ago."]


def test_codex_figure_whose_reset_has_passed():
    uf.save_report("codex", CODEX_REPORT, NOW - 300)
    later = NOW + 7200
    group = next(g for g in uf.gather(later) if g.source_id == "codex-plan")
    assert group.figures[0].value == usage_sources.RESET_SINCE


def test_a_codex_figure_older_than_its_window_is_not_given_as_current():
    """A 5-hour limit read 16 hours ago, whose reset Codex put 24 days off
    (as one real read did): the figure is as it was, never "remaining"."""
    report = {"rateLimits": {"primary": {"usedPercent": 25, "windowDurationMins": 300,
                                         "resetsAt": int(NOW + 24 * 86400)}}}
    uf.save_report("codex", report, NOW - 16 * 3600)
    group = next(g for g in uf.gather(NOW) if g.source_id == "codex-plan")
    value = group.figures[0].value
    assert value.startswith("25% used when read, may have changed since; resets on ")
    assert "remaining" not in value
    # Read within the window, it's given as current.
    uf.save_report("codex", report, NOW - 4 * 3600)
    group = next(g for g in uf.gather(NOW) if g.source_id == "codex-plan")
    assert group.figures[0].value.startswith("25% used, 75% remaining, resets on ")
    # Old, and its reset gone by too: it says it has reset, as a fresh one does.
    group = next(g for g in uf.gather(NOW + 25 * 86400) if g.source_id == "codex-plan")
    assert group.figures[0].value == usage_sources.RESET_SINCE


def test_a_corrupt_codex_or_copilot_report_is_no_group():
    uf.save_report("codex", {"rateLimitsByLimitId": {"x": "not a bucket"}}, NOW)
    uf.save_report("copilot", ["not", "snapshots"], NOW)
    assert {g.source_id for g in uf.gather(NOW)} == {"claude-plan"}


def test_copilot_figures_come_from_its_last_read():
    uf.save_report("copilot", {"premium_interactions": {
        "usedRequests": 186, "entitlementRequests": 300}, "chat": {
        "isUnlimitedEntitlement": True}}, NOW - 60)
    group = next(g for g in uf.gather(NOW) if g.source_id == "copilot")
    rows = uf.rows([group], NOW)
    assert rows[0] == "GitHub Copilot"
    assert rows[1] == "Chat messages: unlimited. From the last Copilot usage read, 1 minute ago."
    assert rows[2].startswith("Premium requests: 62% used (186 of 300); 38% remaining")


MUSE_REPORT = {"tierName": "Synthetic Tier", "subscriptionActive": True, "usage": {
    "window": {"usedPercent": 40, "windowDurationMins": 300, "resetsAtMs": int((NOW + 3600) * 1000)},
    "weekly": {"usedPercent": 10, "resetsAtMs": int((NOW + 3 * 86400) * 1000)}}}


def test_muse_figures_come_from_its_last_read_with_their_age():
    """Muse Code's plan (#701), as Codex's: its last read, with its age. The
    group says whose plan it is, so its first row is "Plan"."""
    uf.save_report("muse", MUSE_REPORT, NOW - 300)
    group = next(g for g in uf.gather(NOW) if g.source_id == "muse-plan")
    rows = uf.rows([group], NOW)
    origin = "From the last Muse Code usage read, 5 minutes ago."
    assert rows[:3] == [
        "Muse Code plan",
        f"Plan: Synthetic Tier, active. {origin}",
        f"5-hour limit: 40% used, 60% remaining, resets at 4:00 PM. {origin}"]
    assert rows[3].startswith("Weekly limit: 10% used, 90% remaining, resets on ")
    assert rows[3].endswith(origin) and len(rows) == 4


def test_muse_figure_whose_reset_has_passed():
    uf.save_report("muse", MUSE_REPORT, NOW - 300)
    group = next(g for g in uf.gather(NOW + 7200) if g.source_id == "muse-plan")
    by_label = {f.label: f.value for f in group.figures}
    assert by_label["5-hour limit"] == usage_sources.RESET_SINCE
    assert by_label["Weekly limit"].startswith("10% used")


def test_a_muse_figure_older_than_its_window_is_not_given_as_current():
    """A 5-hour limit read 16 hours ago with no reset time, as usage/read can
    give it: the usage has rolled out of the window, so it's given as it was
    then, never as "remaining" (as Codex's, #976; #701)."""
    report = {"usage": {"window": {"usedPercent": 55, "windowDurationMins": 300}}}
    uf.save_report("muse", report, NOW - 16 * 3600)
    group = next(g for g in uf.gather(NOW) if g.source_id == "muse-plan")
    by_label = {f.label: f.value for f in group.figures}
    assert by_label["5-hour limit"] == "55% used when read, may have changed since."
    # Read within the window, it's given as current.
    uf.save_report("muse", report, NOW - 4 * 3600)
    group = next(g for g in uf.gather(NOW) if g.source_id == "muse-plan")
    assert {f.label: f.value for f in group.figures}["5-hour limit"] == "55% used, 45% remaining."


def test_an_old_muse_weekly_figure_keeps_its_reset():
    """A week is the weekly limit's window when Muse Code doesn't give one: read
    eight days ago it's stale, with its reset still said after a semicolon;
    read two days ago it's current."""
    report = {"usage": {"weekly": {"usedPercent": 10,
                                   "resetsAtMs": int((NOW + 3 * 86400) * 1000)}}}
    uf.save_report("muse", report, NOW - 8 * 86400)
    group = next(g for g in uf.gather(NOW) if g.source_id == "muse-plan")
    value = {f.label: f.value for f in group.figures}["Weekly limit"]
    assert value.startswith("10% used when read, may have changed since; resets on ")
    uf.save_report("muse", report, NOW - 2 * 86400)
    group = next(g for g in uf.gather(NOW) if g.source_id == "muse-plan")
    value = {f.label: f.value for f in group.figures}["Weekly limit"]
    assert value.startswith("10% used, 90% remaining, resets on ")
    # Old, and its reset gone by too: it says it has reset.
    group = next(g for g in uf.gather(NOW + 4 * 86400) if g.source_id == "muse-plan")
    assert {f.label: f.value for f in group.figures}["Weekly limit"] == usage_sources.RESET_SINCE


def test_the_live_muse_lines_never_say_stale():
    """Usage and Context reads the plan live: no read time, nothing stale."""
    from thechatplace.providers import muse_usage
    report = {"usage": {"window": {"usedPercent": 55, "windowDurationMins": 300}}}
    assert muse_usage.plan_lines(report, now=NOW) == ["5-hour limit: 55% used, 45% remaining."]


def test_a_corrupt_muse_report_is_no_group():
    uf.save_report("muse", ["not", "a", "plan"], NOW)
    assert "muse-plan" not in {g.source_id for g in uf.gather(NOW)}


def _muse_chats(plan):
    from test_muse_execution import Execution
    from thechatplace.providers.muse import MuseOwnedChats
    execution = Execution()
    execution.plan = plan
    chats = MuseOwnedChats(execution)
    chats.set_persistence(lambda record: None)
    return execution, chats


def test_muse_plan_read_keeps_its_report():
    """Reading the plan for Usage and Context keeps it for Usage and Spending
    (#701)."""
    execution, chats = _muse_chats(dict(MUSE_REPORT))
    chats.plan_usage()
    assert uf.load_report("muse")[1] == MUSE_REPORT


def _muse_clock(monkeypatch, still_monotonic=False):
    """The wall clock, which a test moves on. The monotonic one moves with it,
    or, with ``still_monotonic``, stays put, as it does while a Mac or Linux
    computer sleeps."""
    from thechatplace.providers import muse as muse_module
    clock = [NOW]
    monkeypatch.setattr(muse_module.time, "time", lambda: clock[0])
    monkeypatch.setattr(muse_module.time, "monotonic",
                        (lambda: 1000.0) if still_monotonic else (lambda: clock[0] - NOW + 1000.0))
    return clock


def test_a_tier_read_before_a_sleep_is_not_moments_ago(monkeypatch):
    """Usage and Context opened, then the lid closed for 8 hours: the
    monotonic clock hasn't moved, but the tier is 8 hours old, so a refused
    refresh's read is kept without it."""
    clock = _muse_clock(monkeypatch, still_monotonic=True)
    execution, chats = _muse_chats(dict(MUSE_REPORT))
    chats.plan_usage()
    clock[0] += 8 * 3600
    execution.refresh_refused = True
    execution.plan["usage"] = {"window": {"usedPercent": 55, "windowDurationMins": 300}}
    chats.plan_usage()
    assert uf.load_report("muse")[1] == {"usage": execution.plan["usage"]}


def test_a_tier_read_before_the_clock_went_back_is_not_moments_ago(monkeypatch):
    clock = _muse_clock(monkeypatch)
    execution, chats = _muse_chats(dict(MUSE_REPORT))
    chats.plan_usage()
    clock[0] -= 3600
    execution.refresh_refused = True
    execution.plan["usage"] = {"window": {"usedPercent": 55, "windowDurationMins": 300}}
    chats.plan_usage()
    assert uf.load_report("muse")[1] == {"usage": execution.plan["usage"]}


def test_a_tier_with_no_limits_keeps_limits_kept_without_a_tier(monkeypatch):
    """Limits kept without a tier (a refused refresh, the app's tier too old)
    are the plan's as far as anyone knows: a later answer with a tier and no
    limits isn't a changed plan, so it doesn't replace them."""
    clock = _muse_clock(monkeypatch)
    execution, chats = _muse_chats(dict(MUSE_REPORT))
    chats.plan_usage()
    clock[0] += 3600
    execution.refresh_refused = True
    execution.plan["usage"] = {"window": {"usedPercent": 55, "windowDurationMins": 300}}
    chats.plan_usage()
    kept = {"usage": execution.plan["usage"]}
    assert uf.load_report("muse")[1] == kept
    clock[0] += 120
    execution.refresh_refused = False
    execution.plan = {"tierName": "Synthetic Tier", "subscriptionActive": True}
    chats.plan_usage()
    assert uf.load_report("muse")[1] == kept


def test_a_lapsed_plan_replaces_limits_kept_without_a_tier(monkeypatch):
    """Limits kept without a tier, then the plan lapses with no limits: a
    lapsed plan's limits don't apply, whatever was kept, so it's kept."""
    clock = _muse_clock(monkeypatch)
    execution, chats = _muse_chats(dict(MUSE_REPORT))
    chats.plan_usage()
    clock[0] += 3600
    execution.refresh_refused = True
    execution.plan["usage"] = {"window": {"usedPercent": 55, "windowDurationMins": 300}}
    chats.plan_usage()
    assert "tierName" not in uf.load_report("muse")[1]
    clock[0] += 120
    execution.refresh_refused = False
    execution.plan = {"tierName": "Synthetic Tier", "subscriptionActive": False}
    chats.plan_usage()
    assert uf.load_report("muse")[1] == execution.plan


def test_a_lapsed_plan_replaces_limits_kept_with_a_tier_but_no_state():
    """A kept tier with no state said: "not active" isn't the same plan."""
    uf.save_report("muse", {"tierName": "Synthetic Tier", "usage": MUSE_REPORT["usage"]}, NOW)
    execution, chats = _muse_chats({"tierName": "Synthetic Tier", "subscriptionActive": False})
    chats.plan_usage()
    assert uf.load_report("muse")[1] == execution.plan


def test_a_renewed_plan_replaces_a_lapsed_one():
    """Renewed on the same tier, before Muse Code has limits for it: the plan
    is active again, so "not active" doesn't stay."""
    uf.save_report("muse", {"tierName": "Synthetic Tier", "subscriptionActive": False}, NOW)
    execution, chats = _muse_chats({"tierName": "Synthetic Tier", "subscriptionActive": True})
    chats.plan_usage()
    assert uf.load_report("muse")[1] == execution.plan


def test_a_renewed_plan_replaces_a_lapsed_one_kept_without_a_tier():
    uf.save_report("muse", {"subscriptionActive": False}, NOW)
    execution, chats = _muse_chats({"tierName": "Synthetic Tier", "subscriptionActive": True})
    chats.plan_usage()
    assert uf.load_report("muse")[1] == execution.plan


def test_a_renewal_without_a_tier_keeps_the_kept_tier():
    """A renewal or lapse answered without a tier is of the same plan as far
    as anyone knows, so the kept tier stays with it and the Plan line isn't
    lost."""
    uf.save_report("muse", {"tierName": "Synthetic Tier", "subscriptionActive": False}, NOW)
    execution, chats = _muse_chats({"subscriptionActive": True})
    chats.plan_usage()
    assert uf.load_report("muse")[1] == {"tierName": "Synthetic Tier", "subscriptionActive": True}


def test_a_lapse_without_a_tier_keeps_the_kept_tier():
    uf.save_report("muse", MUSE_REPORT, NOW)
    execution, chats = _muse_chats({"subscriptionActive": False})
    chats.plan_usage()
    assert uf.load_report("muse")[1] == {"tierName": "Synthetic Tier", "subscriptionActive": False}
    group = next(g for g in uf.gather(NOW) if g.source_id == "muse-plan")
    assert uf.rows([group], NOW)[1].startswith("Plan: Synthetic Tier, not active.")


def test_a_first_muse_answer_with_a_tier_and_no_limits_is_kept():
    """Nothing kept yet: the plan alone is kept, so Usage and Spending can
    say which plan it is."""
    execution, chats = _muse_chats({"tierName": "Synthetic Tier", "subscriptionActive": True})
    chats.plan_usage()
    assert uf.load_report("muse")[1] == execution.plan


def test_a_muse_usage_read_keeps_a_tier_read_moments_ago(monkeypatch):
    """Usage and Context opened twice within a minute: Muse Code refuses the
    second refresh, and usage/read has no tier. The tier read moments ago is
    still current, so Usage and Spending keeps its Plan line."""
    clock = _muse_clock(monkeypatch)
    execution, chats = _muse_chats(dict(MUSE_REPORT))
    chats.plan_usage()
    clock[0] += 30
    execution.refresh_refused = True  # asked again within a minute
    execution.plan["usage"] = {"window": {"usedPercent": 55, "windowDurationMins": 300}}
    chats.plan_usage()
    assert uf.load_report("muse")[1] == {"tierName": "Synthetic Tier", "subscriptionActive": True,
                                         "usage": execution.plan["usage"]}


def test_a_muse_usage_read_is_kept_without_an_older_tier(monkeypatch):
    """A refresh refused when this app's last one was long ago (another
    program asked within the minute): Usage and Context still shows the old
    tier, but the kept report doesn't, as it would be given as being as new
    as the read, and the plan may have changed."""
    clock = _muse_clock(monkeypatch)
    execution, chats = _muse_chats(dict(MUSE_REPORT))
    chats.plan_usage()
    clock[0] += 3600
    execution.refresh_refused = True
    execution.plan["usage"] = {"window": {"usedPercent": 55, "windowDurationMins": 300}}
    live = chats.plan_usage()
    assert live["tierName"] == "Synthetic Tier"
    assert uf.load_report("muse")[1] == {"usage": execution.plan["usage"]}


def test_a_changed_muse_plan_with_no_limits_is_kept():
    """A plan that lapses, or changes tier, before Muse Code has any limits for
    it: the new plan is kept, with no limits (the old ones were the old
    plan's), rather than the old plan staying as if current."""
    execution, chats = _muse_chats(dict(MUSE_REPORT))
    chats.plan_usage()
    execution.plan = {"tierName": "Synthetic Tier", "subscriptionActive": False}
    chats.plan_usage()
    assert uf.load_report("muse")[1] == execution.plan
    group = next(g for g in uf.gather(NOW) if g.source_id == "muse-plan")
    rows = uf.rows([group], NOW)
    assert rows[1].startswith("Plan: Synthetic Tier, not active.")
    assert not any("remaining" in row for row in rows)
    execution.plan = {"tierName": "Other Synthetic Tier", "subscriptionActive": True}
    chats.plan_usage()
    assert uf.load_report("muse")[1] == execution.plan


def test_a_muse_answer_with_no_limits_keeps_the_last_good_report():
    """An answer giving no limit it can read (none observed yet, or an
    unreadable one) leaves the last good report, rather than replacing its
    figures with "not reported"."""
    execution, chats = _muse_chats(dict(MUSE_REPORT))
    chats.plan_usage()
    for usage in (None, {}, {"window": {"usedPercent": "lots"}}):
        execution.refresh_refused = False
        execution.plan = {"tierName": "Synthetic Tier", "subscriptionActive": True}
        if usage is not None:
            execution.plan["usage"] = usage
        chats.plan_usage()
        assert uf.load_report("muse")[1] == MUSE_REPORT, usage
    execution.refresh_refused = True
    execution.plan = {"tierName": "Synthetic Tier"}  # usage/read gives {}
    chats.plan_usage()
    assert uf.load_report("muse")[1] == MUSE_REPORT


def test_codex_read_keeps_its_report():
    from thechatplace.providers import codex_usage

    class Connection:
        def request(self, method, params):
            if method == "account/read":
                return {"account": {"type": "chatgpt"}, "requiresOpenaiAuth": True}
            return CODEX_REPORT
    codex_usage.read_usage(Connection(), now=NOW)
    assert uf.load_report("codex")[1] == CODEX_REPORT
