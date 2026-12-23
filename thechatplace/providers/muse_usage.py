"""Usage and Context (Ctrl+Shift+U) for Muse Code chats (#701).

Worded as Codex's and Copilot's lines are: the chat's context first, then the
account's plan. Shapes are installed Muse Code 1.4.24's:

- the chat's view carries ``session/contextUsage`` events (``windowTokens``,
  ``usedTokens``, ``pressure``) and ``session/tokenUsage`` events (a turn's
  ``usage``: input, output, cached, reasoning tokens);
- ``usage/refresh`` answers ``tierName`` and ``subscriptionActive``, and a
  ``usage`` member (``window`` and ``weekly``, each ``usedPercent`` and
  ``resetsAtMs``; the window its ``windowDurationMins``) only once Muse Code
  has observed the plan's usage. Checked on 2026-11-25 it had none, so the
  percentages are read when they come and never required.
"""
from __future__ import annotations

import math
import time
from typing import List, Optional

from ..usage import when
from .codex_usage import MAY_HAVE_CHANGED

#: Said for a chat started in Muse Code itself: the app reads only its history,
#: which doesn't carry context. Copilot's read-only chats say the same.
CONTEXT_ONLY_HERE = "Context: known only for chats started in The Chat Place."
CONTEXT_NOT_YET = "Context: not known until Muse Code answers here."
PLAN_UNAVAILABLE = ("Muse Code plan usage isn't available. Check Muse Code sign-in "
                    "and try again.")

#: The key its last plan report is kept under, for Usage and Spending
#: (Ctrl+Shift+4), which shows it with its age (#701).
SAVED_REPORT = "muse"

#: The weekly limit's window, when Muse Code doesn't give one (1.4.24 gives
#: only the shorter window's length): how long a kept weekly figure is current.
WEEK_MINUTES = 7 * 24 * 60

#: Muse Code's context pressure levels (1.4.24: below its soft threshold, at
#: or above it, at or above its hard one), in plain words.
PRESSURE = {"normal": "normal", "warning": "nearly full", "blocked": "full"}


def _count(value) -> Optional[int]:
    return value if type(value) is int and value >= 0 else None


def context_lines(context: Optional[dict], tokens: Optional[dict]) -> List[str]:
    """The chat's context, from its newest ``session/contextUsage`` event, and
    its last turn's tokens, from its newest ``session/tokenUsage`` event."""
    lines = []
    window = _count((context or {}).get("windowTokens"))
    used = _count((context or {}).get("usedTokens"))
    if window and used is not None:
        share = min(1.0, used / window)
        line = f"Context {round(share * 100)}% full: {used:,} of {window:,} tokens"
        pressure = (context or {}).get("pressure")
        if isinstance(pressure, str) and pressure in PRESSURE:
            line += f", {PRESSURE[pressure]}"
        lines.append(line + ".")
    else:
        lines.append(CONTEXT_NOT_YET)
    usage = (tokens or {}).get("usage")
    if isinstance(usage, dict):
        parts = []
        sent, cached = _count(usage.get("inputTokens")), _count(usage.get("cachedTokens"))
        if sent is not None:
            parts.append(f"{sent:,} input" + (f" ({cached:,} cached)" if cached else ""))
        for key, name in (("outputTokens", "output"), ("reasoningTokens", "reasoning")):
            value = _count(usage.get(key))
            if value is not None:
                parts.append(f"{value:,} {name}")
        if parts:
            lines.append("Last turn: " + ", ".join(parts) + " tokens.")
    return lines


def _percent(block) -> Optional[float]:
    value = block.get("usedPercent") if isinstance(block, dict) else None
    if type(value) in (int, float) and math.isfinite(value) and 0 <= value <= 100:
        return float(value)
    return None


def _limit(name: str, block, now, read_at=None, minutes=None) -> Optional[str]:
    used = _percent(block)
    if used is None:
        return None
    before_reset = ", "
    if (read_at is not None and type(minutes) is int and minutes > 0
            and (now if now is not None else time.time()) - read_at > minutes * 60):
        # A kept report read longer ago than its window lasts (a 5-hour
        # limit read 16 hours ago): the usage it counted has rolled out, so
        # it's given as it was then, never as current, as Codex's is (#976).
        # usage/read can leave the reset out, so the reset alone can't tell.
        # A semicolon, so "since" and "resets" aren't heard as one clause.
        text = f"{name}: {used:g}% used {MAY_HAVE_CHANGED}"
        before_reset = "; "
    else:
        text = f"{name}: {used:g}% used, {100 - used:g}% remaining"
    reset = block.get("resetsAtMs")
    if type(reset) is int and 0 < reset < 253402300800000:
        try:
            text += before_reset + "resets " + when(reset / 1000, now)
        except (ValueError, OverflowError, OSError):
            pass
    return text + "."


def _limits(result, now, read_at=None) -> List[str]:
    usage = result.get("usage") if isinstance(result.get("usage"), dict) else {}
    window = usage.get("window") if isinstance(usage.get("window"), dict) else None
    minutes = window.get("windowDurationMins") if window else None
    name = (f"{minutes // 60}-hour limit" if type(minutes) is int and minutes > 0 and minutes % 60 == 0
            else f"{minutes}-minute limit" if type(minutes) is int and minutes > 0 else "Usage limit")
    weekly = usage.get("weekly") if isinstance(usage.get("weekly"), dict) else None
    week = weekly.get("windowDurationMins") if weekly else None
    if type(week) is not int or week <= 0:
        week = WEEK_MINUTES
    return [line for line in (_limit(name, window, now, read_at, minutes),
                              _limit("Weekly limit", weekly, now, read_at, week)) if line]


def has_limits(result) -> bool:
    """Whether an answer gives a limit that can be read. One that doesn't
    (none observed yet, or unreadable) isn't kept for Usage and Spending,
    where it would replace the last good figures with "not reported"."""
    return isinstance(result, dict) and bool(_limits(result, None))


def plan_lines(result, *, now=None, read_at=None) -> List[str]:
    """The plan's lines from a ``usage/refresh`` (or ``usage/read``) answer.
    ``read_at`` is when a kept report was read (Usage and Spending); a live
    read leaves it out."""
    if not isinstance(result, dict):
        return [PLAN_UNAVAILABLE]
    tier = result.get("tierName")
    active = result.get("subscriptionActive")
    if isinstance(tier, str) and tier.strip() and len(tier) <= 200:
        state = ", active" if active is True else ", not active" if active is False else ""
        lines = [f"Muse Code plan: {' '.join(tier.split())}{state}."]
    elif active is False:
        lines = ["Muse Code plan: not active."]
    else:
        lines = []
    return lines + (_limits(result, now, read_at) or ["Muse Code usage limits: not reported."])


def saved_plan_lines(report, now=None, read_at=None) -> List[str]:
    """Usage and Spending's lines for a kept report: its group already says
    whose plan it is, so the tier's line is just "Plan". A report that isn't
    one is no lines at all, never "isn't available" given as a figure."""
    if not isinstance(report, dict):
        raise ValueError("not a Muse Code plan report")
    prefix = "Muse Code plan: "
    return ["Plan: " + line[len(prefix):] if line.startswith(prefix) else line
            for line in plan_lines(report, now=now, read_at=read_at)]
