"""Tools, Usage and Spending (Ctrl+Shift+4) in a window that's never shown.
Nothing touches the real app data folder, a real claude or the speakers:
tests/fake_env.py stands in for all of them."""
import datetime
import sys
import threading

import pytest

wx = pytest.importorskip("wx")

from thechatplace.providers import usage_figures as uf  # noqa: E402
from thechatplace.providers import usage_sources  # noqa: E402

import fake_env  # noqa: E402
from fake_env import pump  # noqa: E402


@pytest.fixture
def env(tmp_path, monkeypatch, app):
    return fake_env.install(tmp_path, monkeypatch.setattr)


@pytest.fixture
def frame(env):
    from thechatplace.ui.main_frame import MainFrame
    window = MainFrame(check_updates_at_start=False)
    yield window
    fake_env.close_frame(window)


@pytest.fixture
def opened(frame, monkeypatch):
    """The dialog Usage and Spending opens, kept rather than shown."""
    shown = []
    monkeypatch.setattr(frame, "_modal", lambda dialog: shown.append(dialog))
    yield shown
    for dialog in shown:
        if dialog:
            dialog.Destroy()


def loaded(dialog):
    from thechatplace.ui.usage_spending_dialog import READING
    assert pump(lambda: dialog.lines and dialog.lines[0] != READING)
    return dialog.lines


class FakeSource:
    id, name = "fake-provider", "Fake plan"

    def figures(self, now):
        return [uf.Figure(self.name, "Monthly allowance", "30% used", share=0.3,
                          source=uf.SOURCE_LIVE, as_of=now)]


def test_the_command_opens_the_dialog_with_claudes_figures(frame, opened, env):
    usage_sources.save_claude_report({"status": "allowed", "unifiedWindows": {
        "seven_day": {"utilization": 0.85, "resetsAt": 4102444800}}})
    frame._command_handlers()["usage_and_spending"](None)
    dialog = opened[0]
    from thechatplace.ui.usage_spending_dialog import UsageSpendingDialog
    assert isinstance(dialog, UsageSpendingDialog)
    assert dialog.GetTitle() == "Usage and Spending"
    lines = loaded(dialog)
    assert lines[0] == "Claude plan"
    assert lines[1].startswith("Weekly limit: 85% used, resets ")
    assert lines[1].endswith("From your last Claude turn, just now.")


def test_a_new_provider_appears_with_no_change_to_the_window(frame, opened):
    uf.register(FakeSource())
    try:
        frame.on_usage_and_spending()
        lines = loaded(opened[0])
    finally:
        uf.unregister("fake-provider")
    assert "Fake plan" in lines
    assert "Monthly allowance: 30% used. Read just now." in lines


def test_figures_read_at_once_are_there_when_the_window_opens(frame):
    """No reading row to be replaced under the focus: NVDA said the first row
    twice when it was."""
    from thechatplace.ui.usage_spending_dialog import UsageSpendingDialog
    calls = []

    def quick():
        calls.append(1)
        return [uf.Group("x", "Quick plan", [uf.Figure("Quick plan", "Limit", "2% used",
                                                       note="")])]
    dialog = UsageSpendingDialog(frame, lambda *a: None, lambda text: None, gather=quick,
                                 actions=[], balance_sources=[])
    try:
        assert dialog.lines == ["Quick plan", "Limit: 2% used."]
        shown = dialog._shown
        pump(lambda: False, 0.3)  # the read's own CallAfter comes and changes nothing
        assert dialog._shown == shown and calls == [1]
    finally:
        dialog.Destroy()


def test_the_list_says_its_reading_until_the_figures_come(frame):
    from thechatplace.ui.usage_spending_dialog import READING, UsageSpendingDialog
    release = threading.Event()

    def slow():
        release.wait(5)
        return [uf.Group("x", "Slow plan", [uf.Figure("Slow plan", "Limit", "1% used",
                                                      note="")])]
    dialog = UsageSpendingDialog(frame, lambda *a: None, lambda text: None, gather=slow,
                                 actions=[], balance_sources=[])
    try:
        assert dialog.lines == [READING]
        assert dialog.list.GetString(0) == READING
        release.set()
        assert loaded(dialog) == ["Slow plan", "Limit: 1% used."]
    finally:
        dialog.Destroy()


def test_tab_order_names_and_escape(frame):
    from thechatplace.ui.usage_spending_dialog import UsageSpendingDialog
    action = uf.FigureAction("a.check", "Check &Fake now", uses_plan_limit=True, warning="W")
    dialog = UsageSpendingDialog(frame, lambda *a: None, lambda text: None,
                                 gather=lambda: [], actions=[action],
                                 balance_sources=[usage_sources.ClaudePlanSource()])
    try:
        stops = [w for w in dialog.GetChildren() if w.AcceptsFocusFromKeyboard()]
        assert [type(w).__name__ for w in stops] == ["ListBox", "Button", "Button", "Button",
                                                     "Button"]
        assert [w.GetLabel() for w in stops[1:]] == [
            "Check &Fake now", "Set Starting &Balance...", "&Refresh", "C&lose"]
        assert dialog.GetEscapeId() == wx.ID_CANCEL
        assert loaded(dialog) == ["No usage or spending figures yet."]
    finally:
        dialog.Destroy()


def test_check_now_asks_first_and_says_when_its_done(frame):
    from thechatplace.ui.usage_spending_dialog import UsageSpendingDialog
    action = uf.FigureAction("fake.check", "Check &Fake now", uses_plan_limit=True,
                             warning="It uses a little of your plan's limit.")
    group = uf.Group("fake", "Fake plan", [uf.Figure("Fake plan", "Limit", "5% used", note="")],
                     actions=(action,))
    asked, said, ran = [], [], []
    release = threading.Event()
    answer = [False]

    def run(action_id):
        ran.append(action_id)
        release.wait(5)
        return "Fake's figures are up to date."
    dialog = UsageSpendingDialog(frame, lambda *a: None, said.append, gather=lambda: [group],
                                 run_action=run, actions=[action], balance_sources=[],
                                 confirm=lambda text, title: asked.append((text, title))
                                 or answer[0])
    try:
        loaded(dialog)
        assert not dialog.on_action(action)
        assert asked == [("It uses a little of your plan's limit.\n\nDo you want to continue?",
                          "Check Fake now")]
        assert ran == []
        answer[0] = True
        assert dialog.on_action(action)
        assert dialog.lines == ["Fake plan", "Fake plan: checking now."]
        # Pressed again while it runs, it says so rather than running twice.
        assert not dialog.on_action(action)
        assert said == ["Still running Check Fake now."]
        release.set()
        assert pump(lambda: "Fake's figures are up to date." in said)
        assert pump(lambda: dialog.lines == ["Fake plan", "Limit: 5% used."])
        assert ran == ["fake.check"]
    finally:
        dialog.Destroy()


def test_a_check_that_ends_after_its_dialog_closed_is_said_once(frame):
    from thechatplace.ui.usage_spending_dialog import UsageSpendingDialog
    action = uf.FigureAction("fake.closing", "Check &Fake now", uses_plan_limit=True,
                             warning="W")
    said, ran = [], []
    release = threading.Event()

    def run(action_id):
        ran.append(action_id)
        release.wait(5)
        return "Fake's figures are up to date."

    def make():
        return UsageSpendingDialog(frame, lambda *a: None, said.append, gather=lambda: [],
                                   run_action=run, actions=[action], balance_sources=[],
                                   confirm=lambda text, title: True)
    first = make()
    assert first.on_action(action)
    first.Destroy()
    second = make()
    try:
        # Opened again while it runs: it says so, and no second check starts.
        assert not second.on_action(action)
        assert said == ["Still running Check Fake now."]
        release.set()
        assert pump(lambda: "Fake's figures are up to date." in said)
        pump(lambda: False, timeout=0.3)
        assert said.count("Fake's figures are up to date.") == 1
        assert ran == ["fake.closing"]
        assert not uf.action_running("fake.closing")
    finally:
        release.set()
        uf.finish_action("fake.closing")
        second.Destroy()


class Keys:
    def __init__(self, ctrl=True, shift=True, alt=False):
        self.ctrl, self.shift, self.alt = ctrl, shift, alt

    def ControlDown(self):
        return self.ctrl

    def ShiftDown(self):
        return self.shift

    def AltDown(self):
        return self.alt


def test_ctrl_shift_4_on_linux_where_gtk_gives_a_dollar_sign(frame, monkeypatch):
    from thechatplace.ui import gtk_a11y
    ran = []
    monkeypatch.setattr(frame, "_run_command", ran.append)
    monkeypatch.setattr(gtk_a11y, "IS_LINUX", True)
    if sys.platform == "darwin":
        # A Mac's keymap has Cmd+Option+4 instead, the shifted key being a
        # screenshot there; this is Linux's keymap.
        monkeypatch.setattr(frame.keymap, "command_for",
                            {"Ctrl+Shift+4": "usage_and_spending"}.get)
    assert frame._shifted_digit_command(Keys(), ord("$"))
    assert ran == ["usage_and_spending"]
    # wxGTK more often reports the unshifted key, which GTK's accelerator misses.
    assert frame._shifted_digit_command(Keys(), ord("4"))
    assert ran == ["usage_and_spending"] * 2
    ran.clear()
    ran.append("usage_and_spending")
    # Without Shift, or with Alt, or a shifted digit no command has: left alone.
    assert not frame._shifted_digit_command(Keys(shift=False), ord("$"))
    assert not frame._shifted_digit_command(Keys(alt=True), ord("$"))
    assert not frame._shifted_digit_command(Keys(), ord("^"))
    monkeypatch.setattr(gtk_a11y, "IS_LINUX", False)
    assert not frame._shifted_digit_command(Keys(), ord("$"))
    assert ran == ["usage_and_spending"]


def test_ctrl_shift_u_on_linux_where_gtk_types_a_u(frame, monkeypatch):
    from thechatplace.ui import gtk_a11y
    ran = []
    monkeypatch.setattr(frame, "_run_command", ran.append)
    monkeypatch.setattr(frame.keymap, "command_for", {"Ctrl+Shift+U": "usage_and_context"}.get)
    monkeypatch.setattr(gtk_a11y, "IS_LINUX", True)
    assert frame._shifted_digit_command(Keys(), ord("U"))
    assert ran == ["usage_and_context"]
    assert not frame._shifted_digit_command(Keys(shift=False), ord("U"))
    assert not frame._shifted_digit_command(Keys(), ord("T"))
    monkeypatch.setattr(gtk_a11y, "IS_LINUX", False)
    assert not frame._shifted_digit_command(Keys(), ord("U"))
    assert ran == ["usage_and_context"]


def test_a_turn_on_api_credits_is_never_kept_as_the_plans_limits(frame, env):
    from thechatplace.own_store import OwnSession
    frame.store.add(OwnSession("api-1", "Paid", str(env["tmp"]), billing="api"))
    frame._note_limits("api-1", {"status": "allowed"})
    assert uf.load_report(usage_sources.CLAUDE_REPORT) is None


def test_set_starting_balance_saves_and_shows_whats_left(frame, env):
    from thechatplace.ui.usage_spending_dialog import UsageSpendingDialog
    from thechatplace import spend_ledger
    ledger = spend_ledger.default_ledger("claude")
    done = ledger.reserve("own-1")
    ledger.settle(done, 12.5)
    ledger.close(done, complete=True)
    said = []
    today = datetime.date.today()
    dialog = UsageSpendingDialog(
        frame, lambda *a: None, said.append,
        edit_balance=lambda sources, keep: keep("claude-api", uf.Balance(50.0, today)))
    try:
        loaded(dialog)
        assert dialog.on_balance()
        assert said == ["Starting balance saved."]
        assert uf.starting_balance("claude-api") == uf.Balance(50.0, today)
        assert pump(lambda: any(line.startswith("Starting balance: About $37.50 left of $50.00")
                                for line in dialog.lines))
    finally:
        dialog.Destroy()


def balance_rows(rows):
    return [row for row in rows if row.startswith("Starting balance: ")]


@pytest.fixture
def rows_at_close(monkeypatch):
    """Usage and Spending's list, as it is when Set Starting Balance closes:
    what the focus comes back to. Only the showing is stood in for:
    ``type_in(dialog)`` does what the user does in it."""
    from thechatplace.ui import usage_spending_dialog as module
    seen, typed = [], []

    def show(dialog):
        typed.pop()(dialog)
        return dialog.GetReturnCode()

    def end(dialog, code):
        seen.append(dialog.GetParent().list.GetStrings())
        dialog.SetReturnCode(code)
    monkeypatch.setattr(module.StartingBalanceDialog, "ShowModal", show)
    monkeypatch.setattr(module, "_end_modal", end)
    return seen, typed


def save_50(dialog):
    dialog.amount.SetValue("50")
    assert dialog.on_save()


def test_the_list_has_a_new_balance_before_the_focus_comes_back(frame, env, rows_at_close,
                                                                monkeypatch):
    """JAWS read the row there was before: "No usage or spending figures yet."
    after a balance was saved, and the balance itself after it was removed."""
    from thechatplace.ui import usage_spending_dialog as module
    seen, typed = rows_at_close
    monkeypatch.setattr(module, "FIRST_READ_WAIT", 10)  # a slow test machine's read too
    said = []
    dialog = module.UsageSpendingDialog(frame, lambda *a: None, said.append)
    try:
        assert not balance_rows(loaded(dialog))
        typed.append(save_50)
        assert dialog.on_balance()
        assert len(seen) == 1
        assert balance_rows(seen[0])[0].startswith("Starting balance: About $50.00 left of $50.00")
        assert said == ["Starting balance saved."]
        typed.append(lambda balance: balance.on_remove())
        assert dialog.on_balance()
        assert len(seen) == 2 and seen[1] != [module.READING] and not balance_rows(seen[1])
        assert said[1:] == ["Starting balance removed."]
        # The read is shown once: nothing rewrites the list under the focus.
        rows = []
        dialog.list.Set = rows.append
        pump(lambda: rows, 0.3)
        assert rows == []
    finally:
        dialog.Destroy()


def test_a_slow_read_after_a_balance_leaves_no_old_row(frame, env, rows_at_close, monkeypatch):
    from thechatplace.ui import usage_spending_dialog as module
    seen, typed = rows_at_close
    go = threading.Event()
    go.set()

    def gather():
        assert go.wait(10)
        return uf.gather()
    monkeypatch.setattr(module, "FIRST_READ_WAIT", 0.05)
    uf.set_starting_balance("claude-api", uf.Balance(25.0, datetime.date(2026, 11, 3)))
    dialog = module.UsageSpendingDialog(frame, lambda *a: None, lambda text: None, gather=gather)
    try:
        assert len(loaded(dialog)) > 1
        dialog.list.SetSelection(1)
        go.clear()
        typed.append(save_50)
        assert dialog.on_balance()
        assert seen == [[module.READING]]
        go.set()
        assert balance_rows(loaded(dialog))
        assert dialog.list.GetSelection() == 1  # the row you were on
    finally:
        go.set()
        dialog.Destroy()


def test_a_balance_that_cant_be_saved_says_so(frame, env, rows_at_close, monkeypatch):
    from thechatplace.ui.usage_spending_dialog import UsageSpendingDialog
    seen, typed = rows_at_close

    def refuse(source_id, balance):
        raise OSError("disk full")
    said = []
    dialog = UsageSpendingDialog(frame, lambda *a: None, said.append)
    try:
        before = list(loaded(dialog))
        monkeypatch.setattr(uf, "set_starting_balance", refuse)
        typed.append(save_50)
        assert not dialog.on_balance()
        assert said == ["The Chat Place couldn't save the starting balance: disk full"]
        assert dialog.lines == before
    finally:
        dialog.Destroy()


def test_starting_balance_dialog_checks_what_was_typed(frame, env):
    from thechatplace.ui.usage_spending_dialog import StartingBalanceDialog
    told = []
    sources = uf.balance_sources()
    dialog = StartingBalanceDialog(frame, sources, tell=told.append,
                                   today=datetime.date(2026, 12, 21))
    try:
        assert [dialog.provider.GetString(i) for i in range(dialog.provider.GetCount())] == [
            "Claude API credits", "OpenAI API credits"]
        assert dialog.start.GetValue() == "2026-12-21"
        dialog.amount.SetValue("lots")
        assert not dialog.on_save()
        assert told == ["Type the starting balance as a number of dollars, such as 50."]
        assert dialog.result is None
        dialog.amount.SetValue("$50")
        dialog.start.SetValue("2026-12-01")
        dialog.provider.SetSelection(1)
        assert dialog.on_save()
        assert dialog.result == ("openai-api", uf.Balance(50.0, datetime.date(2026, 12, 1)))
        assert dialog.on_remove()
        assert dialog.result == ("openai-api", None)
        assert dialog.GetEscapeId() == wx.ID_CANCEL
    finally:
        dialog.Destroy()


@pytest.mark.parametrize("amount, start, field", [
    ("50,50", "2026-12-01", "amount"),   # "Type the starting balance...": once sent to Start date
    ("lots", "2026-12-01", "amount"),
    ("0", "2026-12-01", "amount"),
    ("50", "yesterday", "start"),
    ("50", "2027-01-01", "start"),
])
def test_a_refusal_moves_the_focus_to_the_field_that_was_wrong_once(frame, env, monkeypatch,
                                                                       amount, start, field):
    from thechatplace.ui.usage_spending_dialog import StartingBalanceDialog
    told, focused = [], []
    dialog = StartingBalanceDialog(frame, uf.balance_sources(), tell=told.append,
                                   today=datetime.date(2026, 12, 21))
    try:
        pump(lambda: False, 0.2)  # its own first focus, on Provider, out of the way
        dialog.amount.SetFocus = lambda: focused.append("amount")
        dialog.start.SetFocus = lambda: focused.append("start")
        # As if Windows had put the focus back on Save, where it was.
        monkeypatch.setattr(wx.Window, "FindFocus", staticmethod(lambda: None))
        dialog.amount.SetValue(amount)
        dialog.start.SetValue(start)
        assert not dialog.on_save()
        assert len(told) == 1
        # Not straight away: after the message has closed and Windows has
        # put the focus back.
        assert focused == []
        pump(lambda: bool(focused), 2)
        assert focused == [field]
        # Already there: no second move.
        there = dialog.amount if field == "amount" else dialog.start
        monkeypatch.setattr(wx.Window, "FindFocus", staticmethod(lambda: there))
        dialog._focus_field(field)
        assert focused == [field]
    finally:
        dialog.Destroy()


def _access_keys(window):
    keys = []
    for child in window.GetChildren():
        label = child.GetLabel() if isinstance(child, (wx.StaticText, wx.Button)) else ""
        if "&" in label.replace("&&", ""):
            keys.append(label[label.replace("&&", "  ").index("&") + 1].lower())
    return keys


def test_no_two_controls_share_an_access_key(frame, env):
    """Alt+S was on both Start date and Save."""
    from thechatplace.ui.usage_spending_dialog import StartingBalanceDialog, UsageSpendingDialog
    balance = StartingBalanceDialog(frame, uf.balance_sources())
    usage = UsageSpendingDialog(frame, lambda *a: None, lambda text: None)
    try:
        for dialog in (balance, usage):
            keys = _access_keys(dialog)
            assert len(keys) == len(set(keys)), keys
        assert "d" in _access_keys(balance) and "s" in _access_keys(balance)
    finally:
        balance.Destroy()
        usage.Destroy()


def test_every_row_fits_the_list(frame, env):
    """The starting balance row was cut off at "Spending outside The Chat Pla"."""
    from thechatplace.ui.usage_spending_dialog import UsageSpendingDialog
    long_row = ("About $18.60 left of $50.00, from spending recorded in The Chat Place "
                "since December 1. Spending outside The Chat Place isn't counted.")

    def figures():
        return [uf.Group("x", "Claude API credits",
                         [uf.Figure("Claude API credits", "Starting balance", long_row,
                                    note="")])]
    dialog = UsageSpendingDialog(frame, lambda *a: None, lambda text: None, gather=figures,
                                 actions=[], balance_sources=[])
    try:
        assert any(long_row in line for line in dialog.lines)
        screen = wx.Display(max(wx.Display.GetFromWindow(dialog), 0)).GetClientArea()
        if dialog.GetSize().width < screen.width:
            from thechatplace.ui.a11y import widest_row
            assert widest_row(dialog.list) <= dialog.list.GetClientSize().width
    finally:
        dialog.Destroy()


def test_a_saved_balance_fills_the_dialog(frame, env):
    from thechatplace.ui.usage_spending_dialog import StartingBalanceDialog
    uf.set_starting_balance("claude-api", uf.Balance(25.0, datetime.date(2026, 11, 3)))
    dialog = StartingBalanceDialog(frame, uf.balance_sources())
    try:
        assert dialog.amount.GetValue() == "25.00"
        assert dialog.start.GetValue() == "2026-11-03"
    finally:
        dialog.Destroy()


def test_copy_a_row_or_every_row(frame):
    from thechatplace.ui.usage_spending_dialog import UsageSpendingDialog
    copied = []
    group = uf.Group("fake", "Fake plan", [uf.Figure("Fake plan", "Limit", "5% used", note="")])
    dialog = UsageSpendingDialog(frame, lambda text, one: copied.append((text, one)),
                                 lambda text: None, gather=lambda: [group], actions=[],
                                 balance_sources=[])
    try:
        loaded(dialog)
        dialog.list.SetSelection(1)
        dialog.copy_selected()
        dialog.copy_all()
        assert copied == [("Limit: 5% used.", True), ("Fake plan\nLimit: 5% used.", False)]
    finally:
        dialog.Destroy()


def test_each_claude_turns_report_is_kept_for_after_a_restart(frame, env):
    info = {"status": "allowed", "unifiedWindows": {"five_hour": {"utilization": 0.3}}}
    frame._note_limits("own-1", info)
    assert uf.load_report(usage_sources.CLAUDE_REPORT)[1] == info
    assert uf.load_report(usage_sources.CLAUDE_FABLE_REPORT) is None
    frame._note_limits("own-1", info, model="fable")
    assert uf.load_report(usage_sources.CLAUDE_FABLE_REPORT)[1] == info


def test_codex_plan_check_without_a_chat_refreshes_the_list(frame, opened, monkeypatch):
    def check():
        assert threading.current_thread() is not threading.main_thread()
        assert uf.save_report("codex", {"rateLimits": {"primary": {"usedPercent": 27}}})
        return "Updated."

    monkeypatch.setattr(frame.sessions, "plan_check", lambda provider: check if provider == "codex" else None)
    frame.on_usage_and_spending()
    dialog = opened[0]
    loaded(dialog)
    action = next(a for a in dialog._actions if a.id == "codex-plan.check")
    assert dialog.on_action(action)
    assert not dialog.on_action(action)
    assert pump(lambda: any("27% used" in line for line in dialog.lines))


def test_reopened_usage_window_picks_up_a_check_from_the_previous_one(frame, opened, monkeypatch):
    monkeypatch.setattr(frame.sessions, "plan_check", lambda provider: lambda: "Updated.")
    assert uf.save_report("codex", {"rateLimits": {"primary": {"usedPercent": 10}}})
    assert uf.start_action("codex-plan.check")
    try:
        frame.on_usage_and_spending()
        dialog = opened[0]
        assert any("checking now" in row for row in loaded(dialog))
        assert uf.save_report("codex", {"rateLimits": {"primary": {"usedPercent": 43}}})
    finally:
        uf.finish_action("codex-plan.check")
    assert pump(lambda: any("43% used" in row for row in dialog.lines))
