"""The built-in sources of Usage and Spending's figures (usage_figures).

Each provider's knowledge stays here and in its own modules; the window only
sees ``usage_figures.Figure`` records. A new provider registers its own
source the same way and needs nothing else changed.
"""
from __future__ import annotations

import datetime
from typing import Callable, List, Optional

from .. import platform_paths, usage
from . import usage_figures as uf
from .usage_figures import SOURCE_RECORDS, SOURCE_SAVED, Figure, FigureAction

#: The keys reports are saved under in usage-reports.json.
CLAUDE_REPORT = "claude"
#: The latest report from a turn on a model with its own allowance (#722,
#: Fable), kept apart as MainFrame keeps ``_fable_limits``.
CLAUDE_FABLE_REPORT = "claude-fable"


def save_claude_report(info: dict, paused_model: bool = False, now=None) -> None:
    """A Claude turn's rate_limit_event info, kept so it outlives a restart.
    ``paused_model``: it came from a turn on a model that pauses at usage
    credits (Fable), so it's also kept as that model's own."""
    if not isinstance(info, dict):
        return
    uf.save_report(CLAUDE_REPORT, info, now)
    if paused_model:
        uf.save_report(CLAUDE_FABLE_REPORT, info, now)


class ClaudePlanSource:
    """Claude's subscription limits: saved from each Claude turn The Chat
    Place runs, with the time they came, and a Check Claude now action."""

    id = "claude-plan"
    name = "Claude plan"
    CHECK = "claude-plan.check"
    ORIGIN = "your last Claude turn"
    FABLE_ORIGIN = "your last Fable turn"

    def __init__(self, find: Optional[Callable] = None, runner_factory: Optional[Callable] = None):
        self.find = find
        self.runner_factory = runner_factory

    def _report(self, now=None):
        """(when, merged report, what came from the Fable report and when).
        The merged report adds what only a Fable turn reports (#722) to the
        latest; ``fable`` is (time of the Fable report, the window keys and
        fields that came from it), so those rows say their own age."""
        saved = uf.load_report(CLAUDE_REPORT)
        if saved is None or not isinstance(saved[1], dict):
            return None, None, (None, set())
        at, latest = saved
        fable = uf.load_report(CLAUDE_FABLE_REPORT)
        fable_info = fable[1] if fable and isinstance(fable[1], dict) else None
        merged = usage.with_fable_window(latest, fable_info, now)
        added = set()
        if merged is not latest:
            windows = latest.get("unifiedWindows")
            windows = windows if isinstance(windows, dict) else {}
            if usage.FABLE_WINDOW in (merged.get("unifiedWindows") or {}) \
                    and usage.FABLE_WINDOW not in windows:
                added.add("window")
            if merged.get("isUsingOverage") is True and latest.get("isUsingOverage") is not True:
                added.add("overage")
        return at, merged, (fable[0] if fable else None, added)

    def _has_claude(self) -> bool:
        """Claude Code is here to run turns (and the check) with."""
        try:
            return bool((self.find or platform_paths.find_claude)().path)
        except Exception:  # noqa: BLE001 - unknown reads as not here
            return False

    def figures(self, now: float) -> List[Figure]:
        at, info, (fable_at, from_fable) = self._report(now)
        if info is None:
            if not self._has_claude():
                return []  # never used here, and can't be: no group
            return [Figure(self.name, "Usage limits",
                           "not known yet. They come with each Claude turn in The Chat Place, "
                           "or choose Check Claude now", note="")]

        def figure(label, value, share=None, fable=False):
            # What only the Fable report gave says that report's own age.
            return Figure(self.name, label, value, share=share, source=SOURCE_SAVED,
                          as_of=fable_at if fable else at,
                          origin=self.FABLE_ORIGIN if fable else self.ORIGIN)
        fable_name = usage.limit_windows(
            {"unifiedWindows": {usage.FABLE_WINDOW: {"utilization": 0}}})[0][0]
        found = []
        if info.get("status") not in (None, "allowed", "allowed_warning"):
            reset = info.get("resetsAt")
            if type(reset) in (int, float) and reset <= now:
                found.append(figure("Usage limit reached", "it has reset since"))
            else:
                found.append(figure("Usage limit reached", "it resets " + usage.when(float(reset), now)
                                    if type(reset) in (int, float) else "reset time not reported"))
        for name, used, resets in usage.limit_windows(info):
            label = name[0].upper() + name[1:]
            fable = name == fable_name and "window" in from_fable
            if resets and resets <= now:
                found.append(figure(label, "reset since; not known until the next Claude turn",
                                    fable=fable))
                continue
            value = f"{round(used * 100)}% used"
            if resets:
                value += f", resets {usage.when(resets, now)}"
            found.append(figure(label, value, share=max(0.0, min(1.0, used)), fable=fable))
        if info.get("isUsingOverage") is True:
            found.append(figure("Usage credits", "turns are now charged to usage credits",
                                fable="overage" in from_fable))
        return found or [figure("Usage limits", "Claude Code didn't say")]

    def actions(self, now: float):
        from ..claude_usage_check import WARNING, WARNING_OVERAGE
        _, info, _fable = self._report(now)
        if info is None and not self._has_claude():
            return ()
        overage = isinstance(info, dict) and info.get("isUsingOverage") is True
        return (FigureAction(self.CHECK, "Check &Claude now", uses_plan_limit=True,
                             warning=WARNING + (WARNING_OVERAGE if overage else "")),)

    def run_action(self, action_id: str) -> str:
        if action_id != self.CHECK:
            raise KeyError(action_id)
        from ..claude_cli import overage_paused
        from ..claude_usage_check import run_check
        kwargs = {}
        if self.runner_factory is not None:
            kwargs["runner_factory"] = self.runner_factory
        return run_check(lambda info: save_claude_report(info, overage_paused("haiku")),
                         find=self.find, **kwargs)


class LedgerSource:
    """API spending from The Chat Place's own ledger, and how much of a
    starting balance (promotional credit) is left."""

    starting_balance = True

    def __init__(self, source_id: str, name: str, ledger: Callable, has_key: Callable[[], bool]):
        self.id, self.name = source_id, name
        self._ledger, self._has_key = ledger, has_key

    def figures(self, now: float) -> List[Figure]:
        from ..billing import money
        try:
            has_key = bool(self._has_key())
        except Exception:  # noqa: BLE001 - unknown reads as none
            has_key = False
        ledger = self._ledger()
        totals = ledger.totals(now)
        balance = uf.starting_balance(self.id)
        if not (has_key or balance or totals.spent or totals.today or totals.last_7_days
                or totals.held or totals.problem):
            return []

        def figure(label, value, period="", note=None):
            return Figure(self.name, label, value, period=period, source=SOURCE_RECORDS,
                          as_of=now, note=note)
        found = []
        if totals.problem:
            found.append(figure("Spending record", totals.problem, note=""))
        elif totals.last_7_days_short:
            found.append(figure("Spending record", usage.DAMAGE_UNCOUNTED, note=""))
        found.append(figure("Spent", usage.counted(totals.today, totals.today_short, money),
                            period="today"))
        found.append(figure("Spent", usage.counted(totals.last_7_days, totals.last_7_days_short,
                                                   money), period="in the last 7 days"))
        since = (f"since the total was reset on "
                 f"{uf.date_words(datetime.date.fromtimestamp(totals.reset_at))}"
                 if totals.reset_at else "since the total was reset")
        found.append(figure("Spent", money(totals.spent), period=since))
        if totals.held:
            found.append(figure("Held for running messages", money(totals.held)))
        found.append(figure(f"Left of your {money(totals.limits.overall)} limit",
                            money(totals.left)))
        if balance is not None:
            spending = ledger.spending_since(balance.start_epoch)
            if spending is None:
                found.append(figure("Starting balance",
                                    "not worked out: the record of spending can't be read",
                                    note=""))
            else:
                spent, short = spending
                found.append(Figure(self.name, "Starting balance",
                                    uf.balance_text(balance, spent, short=short),
                                    source=SOURCE_RECORDS, as_of=now, note=""))
        return found


#: Said in place of a reset time that has passed since a report was saved.
RESET_SINCE = "reset since; not known until it's read again"


def report_figures(name: str, lines: List[str], at: float, origin: str) -> List[Figure]:
    """A provider's usage lines ("5-hour limit: 40% used, resets at 6:10
    PM.") as figures. A line that ends in a colon names the allowance the
    lines after it belong to; a reset time that has passed says so rather
    than giving the old figure."""
    found, prefix = [], ""
    for line in lines:
        label, sep, value = line.partition(":")
        label, value = label.strip(), value.strip()
        if sep and not value:
            prefix = label
            continue
        if not sep:
            label, value = "", line.strip()
        elif prefix:
            label = f"{prefix} {label[:1].lower()}{label[1:]}"
        if ", resets now" in value or "; resets now" in value:
            value = RESET_SINCE
        found.append(Figure(name, label, value, source=SOURCE_SAVED, as_of=at, origin=origin))
    return found


class SavedReportSource:
    """A provider whose figures, today, come from the account report read
    when a chat of its own is loaded (Codex's and Copilot's): the latest
    report, saved with its time and worded again on each look, so reset
    times stay right. Reading live without a loaded chat is stage 2: give
    such a source ``live_figures(now)`` and the window uses it."""

    def __init__(self, source_id: str, name: str, report_key: str, origin: str,
                 render: Callable[[object, float, float], List[str]]):
        self.id, self.name = source_id, name
        self.report_key, self.origin, self._render = report_key, origin, render

    def figures(self, now: float) -> List[Figure]:
        saved = uf.load_report(self.report_key)
        if saved is None:
            return []
        at, report = saved
        try:
            # With when it was read, so a figure older than its own window
            # isn't given as current.
            lines = self._render(report, now, at)
        except Exception:  # noqa: BLE001 - a damaged saved report is no report
            return []
        return report_figures(self.name, lines, at, self.origin)


def plan_checks(sessions):
    """Actions that use an enabled provider's existing connection. Keep
    these local to its window, separate from the global saved reports."""
    check = sessions.plan_check("codex")
    if check is None:
        return {}
    return {"codex-plan": (FigureAction("codex-plan.check", "Check Code&x now"), check)}


def _codex_lines(report, now, at=None):
    from .codex_usage import usage_lines
    # Its first line says the usage is shared across your chats: the group says whose.
    return usage_lines(report, now=now, read_at=at)[1:]


def _copilot_lines(report, now, at=None):
    from .copilot_usage import usage_lines
    return usage_lines(report, now=now)[1:]


def _muse_lines(report, now, at=None):
    from .muse_usage import saved_plan_lines
    return saved_plan_lines(report, now=now, read_at=at)


def _claude_ledger():
    from ..spend_ledger import default_ledger
    return default_ledger("claude")


def _openai_ledger():
    from ..spend_ledger import default_ledger
    return default_ledger("openai")


def _has_secret(name):
    return lambda: platform_paths.has_secret(name)


def register_builtins() -> None:
    uf.register(ClaudePlanSource())
    uf.register(LedgerSource("claude-api", "Claude API credits", _claude_ledger,
                             _has_secret(platform_paths.CLAUDE_API_KEY_SECRET)))
    uf.register(SavedReportSource("codex-plan", "Codex plan", "codex",
                                  "the last Codex usage read", _codex_lines))
    uf.register(LedgerSource("openai-api", "OpenAI API credits", _openai_ledger,
                             _has_secret(platform_paths.OPENAI_API_KEY_SECRET)))
    uf.register(SavedReportSource("copilot", "GitHub Copilot", "copilot",
                                  "the last Copilot usage read", _copilot_lines))
    uf.register(SavedReportSource("muse-plan", "Muse Code plan", "muse",
                                  "the last Muse Code usage read", _muse_lines))
