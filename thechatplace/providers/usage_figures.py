"""Usage and Spending (Ctrl+Shift+4): the provider-neutral contract.

Every figure The Chat Place can give about what you've used, for every
provider, comes through here as plain data, so the window never knows a
provider by name. A provider adds its figures by registering a source:

    from thechatplace.providers import usage_figures
    usage_figures.register(MySource())

A source has ``id`` (stable, never shown), ``name`` (its group's heading),
and ``figures(now)``, returning ``Figure`` records, or an empty list when the
provider isn't set up (then it gets no group). Optional parts:

- ``actions()``: ``FigureAction`` buttons the window offers, such as a check
  that runs now; ``run_action(action_id)`` runs one, blocking, on a worker
  thread, and returns what to say when it's done.
- ``starting_balance = True``: Set Starting Balance offers this source, and
  its figures may use ``starting_balance(source.id)``.
- ``live_figures(now)``: figures read live from the provider, without a chat
  loaded (stage 2's hook). When a source has it, the window's background
  read uses it, falling back to ``figures(now)`` if it raises.

``figures`` and ``live_figures`` run on a worker thread, never the UI's.
dev-notes/usage-and-spending.md has the design and the owner's decisions.
"""
from __future__ import annotations

import datetime
import json
import math
import re
import threading
import time
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Tuple

from .. import platform_paths

#: Where a figure came from.
SOURCE_LIVE = "live"          # read from the provider just now
SOURCE_SAVED = "saved"        # the provider's own report, kept from earlier
SOURCE_RECORDS = "records"    # The Chat Place's own record (the API ledgers)
SOURCES = (SOURCE_LIVE, SOURCE_SAVED, SOURCE_RECORDS)

REPORTS_FILE = "usage-reports.json"
BALANCES_FILE = "credit-balances.json"
#: A saved report bigger than this is damage, not a report.
MAX_REPORT_BYTES = 64_000
#: Largest starting balance accepted, in dollars.
MAX_BALANCE = 1_000_000.0

_LOCK = threading.RLock()


@dataclass(frozen=True)
class FigureAction:
    """A button the window offers for a source."""
    #: Unique across sources ("claude-plan.check").
    id: str
    #: The button's label, with its access key ("Check &Claude now").
    label: str
    #: Running it uses some of the plan's limit it measures: the window says
    #: ``warning`` and asks before it runs.
    uses_plan_limit: bool = False
    warning: str = ""


@dataclass(frozen=True)
class Figure:
    """One row of the view."""
    #: The group it's listed under, as shown ("Claude plan").
    provider: str
    #: What it is ("Weekly limit", "Spent today").
    label: str
    #: The figure in words ("85% used, resets on Friday at 3:00 PM").
    value: str
    #: How much of an allowance is used, 0 to 1, where there is one.
    share: Optional[float] = None
    #: The period it covers, in words, where the label doesn't say it.
    period: str = ""
    #: SOURCE_LIVE, SOURCE_SAVED or SOURCE_RECORDS.
    source: str = SOURCE_SAVED
    #: When the provider reported it (epoch seconds), if known.
    as_of: Optional[float] = None
    #: For a saved figure, where it came from ("your last Claude turn").
    origin: str = ""
    #: Words that replace the source-and-age words; "" says none.
    note: Optional[str] = None


@dataclass
class Group:
    """A source's rows, as the window lists them."""
    source_id: str
    name: str
    figures: List[Figure] = field(default_factory=list)
    actions: Tuple[FigureAction, ...] = ()
    #: Why the figures couldn't be had, or "".
    error: str = ""


# -- the registry ---------------------------------------------------------------

_SOURCES: Dict[str, object] = {}
_BUILTINS_LOADED = False


def register(source) -> None:
    """Add a source, or replace one with the same id (keeping its place)."""
    if not getattr(source, "id", "") or not getattr(source, "name", ""):
        raise ValueError("A usage source needs an id and a name.")
    if not callable(getattr(source, "figures", None)):
        raise ValueError("A usage source needs figures(now).")
    with _LOCK:
        _SOURCES[source.id] = source


def unregister(source_id: str) -> None:
    with _LOCK:
        _SOURCES.pop(source_id, None)


def _load_builtins() -> None:
    global _BUILTINS_LOADED
    with _LOCK:  # reentrant: register() takes it too
        if _BUILTINS_LOADED:
            return
        from . import usage_sources
        usage_sources.register_builtins()
        _BUILTINS_LOADED = True


def sources() -> list:
    """Every registered source, in the order registered."""
    _load_builtins()
    with _LOCK:
        return list(_SOURCES.values())


def source(source_id: str):
    _load_builtins()
    with _LOCK:
        return _SOURCES.get(source_id)


def balance_sources() -> list:
    """The sources Set Starting Balance offers."""
    return [s for s in sources() if getattr(s, "starting_balance", False)]


def _figures_of(src, now: float, live: bool) -> List[Figure]:
    reader = getattr(src, "live_figures", None) if live else None
    if callable(reader):
        try:
            return list(reader(now))
        except Exception:  # noqa: BLE001 - the saved figures are still worth showing
            pass
    return list(src.figures(now))


def gather(now: Optional[float] = None, live: bool = True) -> List[Group]:
    """Every source's group. Blocking: call it on a worker thread. A source
    with nothing to show gets no group; one that fails says so in its own
    group, and the rest are listed as usual."""
    now = time.time() if now is None else now
    groups = []
    for src in sources():
        group = Group(src.id, src.name)
        try:
            group.figures = [f for f in _figures_of(src, now, live) if isinstance(f, Figure)]
        except Exception:  # noqa: BLE001 - one provider never hides the others
            group.error = f"{src.name}: couldn't read these figures."
        if not group.figures and not group.error:
            continue
        actions = getattr(src, "actions", None)
        if callable(actions) and not group.error:
            try:
                group.actions = tuple(a for a in actions(now) if isinstance(a, FigureAction))
            except Exception:  # noqa: BLE001 - no buttons rather than no figures
                group.actions = ()
        groups.append(group)
    return groups


def all_actions(now: Optional[float] = None) -> List[FigureAction]:
    """Every source's actions, in order: the window's buttons, made once as
    it opens, so the Tab order never changes under you."""
    now = time.time() if now is None else now
    found = []
    for src in sources():
        actions = getattr(src, "actions", None)
        if not callable(actions):
            continue
        try:
            found += [a for a in actions(now) if isinstance(a, FigureAction)]
        except Exception:  # noqa: BLE001 - no button rather than no window
            continue
    return found


#: Actions running now, for the whole app rather than one window: a check
#: still running after its window closed keeps a new window from starting
#: another (which would use the plan's limit twice).
_RUNNING: set = set()
_ON_FINISH: dict = {}


def when_running_action_finishes(action_id: str, callback) -> None:
    """Notify an open window once if this check is already in progress."""
    from weakref import WeakMethod
    with _LOCK:
        if action_id in _RUNNING:
            _ON_FINISH.setdefault(action_id, []).append(WeakMethod(callback))


def start_action(action_id: str) -> bool:
    """Mark an action running; False if it already is."""
    with _LOCK:
        if action_id in _RUNNING:
            return False
        _RUNNING.add(action_id)
        return True


def finish_action(action_id: str) -> None:
    with _LOCK:
        _RUNNING.discard(action_id)
        waiting = _ON_FINISH.pop(action_id, ())
    for reference in waiting:
        callback = reference()
        if callback is not None:
            callback()


def action_running(action_id: str) -> bool:
    with _LOCK:
        return action_id in _RUNNING


def run_action(action_id: str) -> str:
    """Run a source's action (blocking) and return what to say."""
    for src in sources():
        actions = getattr(src, "actions", None)
        if not callable(actions):
            continue
        if any(a.id == action_id for a in actions(time.time())):
            return src.run_action(action_id)
    raise KeyError(action_id)


# -- words ------------------------------------------------------------------------

def clock(moment: float) -> str:
    """"9:40 PM", by hand: %p is empty under some locales."""
    local = time.localtime(moment)
    return f"{(local.tm_hour % 12) or 12}:{local.tm_min:02d} {'AM' if local.tm_hour < 12 else 'PM'}"


def date_words(day: datetime.date, today: Optional[datetime.date] = None) -> str:
    """"December 1", with the year when it isn't this one."""
    today = today or datetime.date.today()
    words = f"{day.strftime('%B')} {day.day}"
    return words if day.year == today.year else f"{words}, {day.year}"


def age_words(as_of: float, now: float) -> str:
    """"just now", "5 minutes ago", "2 hours ago", "yesterday at 9:40 PM",
    "on December 3 at 9:40 PM"."""
    seconds = max(0.0, now - as_of)
    if seconds < 60:
        return "just now"
    if seconds < 3600:
        minutes = int(seconds // 60)
        return f"{minutes} minute{'s' if minutes != 1 else ''} ago"
    then, today = datetime.date.fromtimestamp(as_of), datetime.date.fromtimestamp(now)
    if then == today:
        hours = int(seconds // 3600)
        return f"{hours} hour{'s' if hours != 1 else ''} ago"
    if (today - then).days == 1:
        return f"yesterday at {clock(as_of)}"
    return f"on {date_words(then, today)} at {clock(as_of)}"


def source_words(figure: Figure, now: float) -> str:
    """Where the figure came from and how old it is, as a sentence."""
    if figure.note is not None:
        return figure.note
    if figure.source == SOURCE_RECORDS:
        return "Recorded by The Chat Place."
    if figure.as_of is None:
        return ""
    age = age_words(figure.as_of, now)
    if figure.source == SOURCE_LIVE:
        return f"Read {age}."
    origin = figure.origin or "a saved report"
    joiner = ", " if age.endswith("ago") or age == "just now" else " "
    return f"From {origin}{joiner}{age}."


def row_text(figure: Figure, now: Optional[float] = None) -> str:
    """The figure as one row: "Weekly limit: 85% used, resets on Friday at
    3:00 PM. From your last Claude turn, 2 hours ago." """
    now = time.time() if now is None else now
    label = figure.label + (f" {figure.period}" if figure.period else "")
    value = figure.value.rstrip(".")
    text = f"{label}: {value}." if label else f"{value}."
    words = source_words(figure, now)
    return f"{text} {words}" if words else text


def rows(groups: List[Group], now: Optional[float] = None) -> List[str]:
    """The view's rows: each group's heading, then its figures."""
    now = time.time() if now is None else now
    lines = []
    for group in groups:
        lines.append(group.name)
        if group.error:
            lines.append(group.error)
        lines += [row_text(figure, now) for figure in group.figures]
    return lines


# -- saved reports (usage-reports.json) ---------------------------------------------

def _reports_path():
    return platform_paths.app_data_dir() / REPORTS_FILE


def _read_reports() -> dict:
    try:
        data = json.loads(_reports_path().read_text(encoding="utf-8"))
    except (OSError, ValueError, UnicodeDecodeError, RecursionError):
        return {}
    reports = data.get("reports") if isinstance(data, dict) else None
    return reports if isinstance(reports, dict) else {}


def save_report(key: str, payload, now: Optional[float] = None) -> bool:
    """Keep a provider's latest report under ``key`` with the time it came,
    so it outlives a restart. False if it couldn't be kept (too big, or the
    file couldn't be written); never raises."""
    from ..provider_storage import atomic_write_json
    now = time.time() if now is None else now
    try:
        if len(json.dumps(payload)) > MAX_REPORT_BYTES:
            return False
        with _LOCK:
            reports = _read_reports()
            reports[key] = {"at": now, "report": payload}
            _reports_path().parent.mkdir(parents=True, exist_ok=True)
            atomic_write_json(_reports_path(), {"version": 1, "reports": reports})
        return True
    except Exception:  # noqa: BLE001 - a report not kept is no reason to stop a turn
        return False


def load_report(key: str) -> Optional[Tuple[float, object]]:
    """(when it came, the report), or None if there's none or it's damaged."""
    with _LOCK:
        entry = _read_reports().get(key)
    if not isinstance(entry, dict):
        return None
    at = entry.get("at")
    if type(at) not in (int, float) or not math.isfinite(at) or at <= 0:
        return None
    if "report" not in entry:
        return None
    return float(at), entry["report"]


# -- starting balances (credit-balances.json) ---------------------------------------

@dataclass(frozen=True)
class Balance:
    amount: float
    start: datetime.date

    @property
    def start_epoch(self) -> float:
        """Local midnight at the start of ``start``."""
        return time.mktime((self.start.year, self.start.month, self.start.day,
                            0, 0, 0, 0, 0, -1))


def _balances_path():
    return platform_paths.app_data_dir() / BALANCES_FILE


def _read_balances() -> dict:
    try:
        data = json.loads(_balances_path().read_text(encoding="utf-8"))
    except (OSError, ValueError, UnicodeDecodeError, RecursionError):
        return {}
    balances = data.get("balances") if isinstance(data, dict) else None
    return balances if isinstance(balances, dict) else {}


def starting_balance(source_id: str) -> Optional[Balance]:
    with _LOCK:
        entry = _read_balances().get(source_id)
    if not isinstance(entry, dict):
        return None
    amount = entry.get("amount")
    if type(amount) not in (int, float) or not math.isfinite(amount) \
            or not 0 < amount <= MAX_BALANCE:
        return None
    try:
        start = datetime.date.fromisoformat(entry.get("start"))
    except (TypeError, ValueError):
        return None
    return Balance(float(amount), start)


def set_starting_balance(source_id: str, balance: Optional[Balance]) -> None:
    """Keep (or, with None, remove) a source's starting balance. Raises
    OSError if it can't be saved."""
    from ..provider_storage import atomic_write_json
    with _LOCK:
        balances = _read_balances()
        if balance is None:
            balances.pop(source_id, None)
        else:
            balances[source_id] = {"amount": round(balance.amount, 2),
                                   "start": balance.start.isoformat()}
        _balances_path().parent.mkdir(parents=True, exist_ok=True)
        atomic_write_json(_balances_path(), {"version": 1, "balances": balances})


#: Which field check_balance found wrong.
AMOUNT_FIELD, START_FIELD = "amount", "start"


def parse_balance(amount_text: str, date_text: str,
                  today: Optional[datetime.date] = None):
    """(Balance, "") from what was typed, or (None, why not, in words)."""
    balance, why, _field = check_balance(amount_text, date_text, today)
    return balance, why


def check_balance(amount_text: str, date_text: str,
                  today: Optional[datetime.date] = None):
    """(Balance, "", None) from what was typed, or (None, why not in words,
    AMOUNT_FIELD or START_FIELD): the field is said, never guessed from the
    words (a refused amount once sent the focus to the start date)."""
    today = today or datetime.date.today()
    text = (amount_text or "").strip().lstrip("$").strip()
    if "," in text:
        # Only as thousands ("1,000.50"): "50,50" is a decimal comma, and
        # taking it as 5050 would be a hundred times out.
        if not re.fullmatch(r"\d{1,3}(,\d{3})+(\.\d*)?", text):
            return None, ("Type the starting balance as a number of dollars, such as 50 or "
                          "50.50, with a period before the cents."), AMOUNT_FIELD
        text = text.replace(",", "")
    try:
        amount = float(text)
    except ValueError:
        return (None, "Type the starting balance as a number of dollars, such as 50.",
                AMOUNT_FIELD)
    if not math.isfinite(amount) or amount <= 0:
        return None, "The starting balance must be more than nothing.", AMOUNT_FIELD
    if amount > MAX_BALANCE:
        return None, "That starting balance is too large.", AMOUNT_FIELD
    day = parse_date(date_text)
    if day is None:
        return (None, "Type the start date as year-month-day, such as 2026-12-01.",
                START_FIELD)
    if day > today:
        return None, "The start date can't be in the future.", START_FIELD
    return Balance(round(amount, 2), day), "", None


def parse_date(text: str) -> Optional[datetime.date]:
    """2026-12-01, or 12/1/2026."""
    text = (text or "").strip()
    try:
        return datetime.date.fromisoformat(text)
    except ValueError:
        pass
    try:
        return datetime.datetime.strptime(text, "%m/%d/%Y").date()
    except ValueError:
        return None


def balance_left(balance: Balance, spent: float) -> float:
    """What's left of a starting balance after ``spent``, never below nothing."""
    return max(0.0, balance.amount - max(0.0, spent))


def balance_text(balance: Balance, spent: float, today: Optional[datetime.date] = None,
                 short: bool = False) -> str:
    """``short``: some spending in that time was recorded on a damaged line,
    so what's left may be wrong (#972)."""
    from ..billing import money
    damaged = ("A damaged part of that record can't be counted, so this may be wrong. "
               if short else "")
    return (f"About {money(balance_left(balance, spent))} left of {money(balance.amount)}, "
            f"from spending recorded in The Chat Place since "
            f"{date_words(balance.start, today)}. {damaged}Spending outside The Chat Place "
            "isn't counted.")
