"""Subscription usage reports without starting or resuming chats (#184)."""
import math
import time
from dataclasses import dataclass

from ..usage import when
from .codex_rpc import CodexRpcError

#: Where Usage and Spending keeps the latest report (usage_figures).
SAVED_REPORT = 'codex'


#: Said after the figure when a saved report is older than its window: the
#: usage counted then has rolled out of it, so the figure may be wrong now.
MAY_HAVE_CHANGED = 'when read, may have changed since'


def _window(window, now, read_at=None):
    if not isinstance(window, dict):
        return 'Usage window: not reported.'
    duration, used = window.get('windowDurationMins'), window.get('usedPercent')
    name = (f'{duration // 60}-hour limit' if type(duration) is int and duration > 0 and duration % 60 == 0
            else f'{duration}-minute limit' if type(duration) is int and duration > 0 else 'Usage limit')
    # Before the reset; a semicolon after the stale wording, so "since" and
    # "resets" aren't heard as one clause ("may have changed since, resets").
    before_reset = ', '
    if type(used) not in (int, float) or not 0 <= used <= 100 or not math.isfinite(used):
        text = name + ': usage not reported'
    elif (read_at is not None and type(duration) is int and duration > 0
          and (now if now is not None else time.time()) - read_at > duration * 60):
        # A saved report read longer ago than its window lasts (a 5-hour
        # limit read 16 hours ago): the usage it counted has rolled out, so
        # it's given as it was then, never as if current. Codex's reset time
        # can be far later than the window (one read gave a 5-hour limit
        # resetting in 24 days), so the reset alone can't tell.
        text = f'{name}: {used:g}% used {MAY_HAVE_CHANGED}'
        before_reset = '; '
    else:
        text = f'{name}: {used:g}% used, {100 - used:g}% remaining'
    reset = window.get('resetsAt')
    if type(reset) is int and 0 < reset < 253402300800:
        try:
            text += before_reset + 'resets ' + when(reset, now)
        except (ValueError, OverflowError, OSError):
            text += '; reset time unavailable'
    else:
        text += '; reset time not reported'
    return text + '.'


def usage_lines(response, *, now=None, read_at=None):
    """The report as lines. ``read_at`` is when a saved report was read
    (Usage and Spending); a live read leaves it out."""
    if not isinstance(response, dict):
        raise CodexRpcError('Codex usage report unavailable')
    lines = ['Codex account usage is shared across your chats.']
    buckets = response.get('rateLimitsByLimitId')
    if isinstance(buckets, dict) and buckets:
        if len(buckets) > 32 or any(not isinstance(b, dict) for b in buckets.values()):
            raise CodexRpcError('Codex usage report unavailable')
        values = list(buckets.values())
    elif isinstance(response.get('rateLimits'), dict):
        values = [response['rateLimits']]
    else:
        return lines + ['Codex usage limits: not reported.']
    for index, bucket in enumerate(values, 1):
        label = bucket.get('limitName')
        if not isinstance(label, str) or not label.strip() or len(label) > 80 or any(ord(c) < 32 or ord(c) == 127 for c in label):
            label = 'Codex' if len(values) == 1 else f'Codex allowance {index}'
        lines.append(label.strip() + ':')
        windows = [bucket[key] for key in ('primary', 'secondary') if isinstance(bucket.get(key), dict)]
        lines.extend(_window(window, now, read_at) for window in windows)
        if not windows:
            lines.append('Usage windows: not reported.')
    return lines


def _read_report(connection, *, require_saved=False):
    account = connection.request('account/read', {'refreshToken': True})
    if (not isinstance(account.get('account'), dict) or account['account'].get('type') != 'chatgpt'
            or account.get('requiresOpenaiAuth') is not True):
        raise CodexRpcError('Codex usage requires ChatGPT sign-in')
    report = connection.request('account/rateLimits/read', {})
    # Kept for Usage and Spending (Ctrl+Shift+4), which shows it with its age
    # once no Codex chat is loaded; only a report that reads cleanly.
    try:
        usage_lines(report)
    except CodexRpcError:
        if require_saved:
            raise
        return report
    from .usage_figures import save_report
    if not save_report(SAVED_REPORT, report) and require_saved:
        raise _ReportNotSaved
    return report


class _ReportNotSaved(Exception):
    pass


def check_plan(connection):
    """Usage and Spending rereads the saved report after this action."""
    try:
        _read_report(connection, require_saved=True)
    except _ReportNotSaved:
        return "Codex limits were read but couldn't be saved. Any figures shown are from an earlier check."
    except Exception:  # The account may be signed out or the server gone.
        return ("Couldn't update Codex limits. Check your ChatGPT sign-in in Tools, Sign In, "
                "Codex. Any figures shown are from an earlier check.")
    return "Codex usage report updated."


def read_usage(connection, *, now=None):
    return usage_lines(_read_report(connection), now=now)


@dataclass(frozen=True)
class CodexUsageWarning:
    key: tuple
    text: str


def usage_warnings(response, *, now=None):
    """Warn once per allowance/window/reset and threshold, never from stale data."""
    now = time.time() if now is None else now
    # Reuse report validation and prefer named buckets over a legacy duplicate.
    usage_lines(response, now=now)
    buckets = response.get('rateLimitsByLimitId')
    if not isinstance(buckets, dict) or not buckets:
        buckets = {'codex': response.get('rateLimits')}
    warnings = []
    for limit_id, bucket in buckets.items():
        if not isinstance(limit_id, str) or len(limit_id) > 256 or not isinstance(bucket, dict):
            continue
        label = bucket.get('limitName')
        if (not isinstance(label, str) or not label.strip() or len(label) > 80
                or any(ord(c) < 32 or ord(c) == 127 for c in label)):
            label = 'Codex'
        for name in ('primary', 'secondary'):
            window = bucket.get(name)
            if not isinstance(window, dict):
                continue
            used, reset = window.get('usedPercent'), window.get('resetsAt')
            if type(used) not in (int, float) or not 80 <= used <= 100 or not math.isfinite(used):
                continue
            # An elapsed reset belongs to an old report, not the current limit.
            if type(reset) is int and 0 < reset < 253402300800:
                if reset <= now:
                    continue
            else:
                reset = None
            duration = window.get('windowDurationMins')
            duration = duration if type(duration) is int and duration > 0 else None
            level = 100 if used == 100 else 80
            warnings.append(CodexUsageWarning(
                (limit_id, name, duration, reset, level),
                f'{label.strip()} account usage: ' + _window(window, now)))
    return tuple(warnings)


def read_warnings(connection, *, now=None):
    return usage_warnings(_read_report(connection), now=now)
