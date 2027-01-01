"""Merge discovery without letting one unavailable backend erase the list.

Used on a background worker. Cached snapshots are private copies because the
window fills presentation fields on the sessions it receives (#184) (#171).
"""
from __future__ import annotations

from copy import deepcopy
import threading
from typing import Iterable

from ..sessions import SORT_STATUS, SessionInfo, sort_sessions
from .base import SessionProvider, ShownReason, Snapshot

#: What a failed provider's discovery says unless its failure says why.
UNAVAILABLE = "Session discovery unavailable"


class _DiscoveryPending(Exception):
    """An in-flight refresh is not evidence of a provider outage."""


class _DiscoveryFailed(Exception):
    """A provider's worker failed; ``reason`` is what to say, if it said."""

    def __init__(self, reason=""):
        super().__init__("Provider discovery unavailable")
        self.reason = reason


def shown_reason(error) -> str:
    """A failure's own words, if they were written to be shown (#701):
    short, one line. Any other failure says only that it's unavailable."""
    if not isinstance(error, ShownReason):
        return ""
    text = str(error)
    return text if 0 < len(text) <= 500 and text.isprintable() else ""


class DiscoveryRegistry:
    def __init__(self, providers: Iterable[SessionProvider]):
        self._providers = {}
        for provider in providers:
            if provider.provider_id in self._providers:
                raise ValueError(f"Duplicate provider: {provider.provider_id}")
            self._providers[provider.provider_id] = provider
        self._cache: dict[str, Snapshot] = {}
        self._failed: set[str] = set()
        #: What each failed provider's last failure said (UNAVAILABLE if it
        #: didn't say why), for refreshes that find it still failing.
        self._reasons: dict[str, str] = {}
        #: What each failed provider's outage was last reported as.
        self._said: dict[str, str] = {}
        #: Each failing provider's failure as last logged: the line it made,
        #: but for the time, and the reason shown.
        self._logged: dict[str, tuple] = {}
        self._lock = threading.Lock()
        self._jobs = {}

    PROVIDER_WAIT_SECONDS = 0.05

    def _foreign_snapshot(self, provider_id, provider, last_messages):
        # At most one worker per provider. A stalled RPC cannot accumulate timer
        # workers or hold up Claude updates, including optional history columns.
        job = self._jobs.get(provider_id)
        if job is None:
            done, result, reasons = threading.Event(), [], []
            def run():
                try:
                    snapshot = deepcopy(provider.collect())
                    self._validate(provider_id, snapshot)
                    if last_messages:
                        fill = getattr(provider, "fill_last_messages", None)
                        if fill is not None:
                            fill(snapshot.sessions)
                    self._logged.pop(provider_id, None)
                    result.append(snapshot)
                except Exception as error:  # backend errors never enter UI diagnostics
                    reasons.append(shown_reason(error))
                    # Only the error's type and the app's own words reach the
                    # log, so a "discovery unavailable" can be explained later.
                    # Once for each outage, and again if its reason changes:
                    # the list refreshes every few seconds (#701).
                    try:
                        from .. import codex_diagnostics
                        failure = (codex_diagnostics.discovery_failure_line(
                            provider_id, error, stamp="2000-01-01T00:00:00Z"), reasons[0])
                        if self._logged.get(provider_id) != failure:
                            self._logged[provider_id] = failure
                            codex_diagnostics.record_discovery_failure(provider_id, error)
                    except Exception:
                        pass
                finally:
                    done.set()
            job = done, result, reasons
            self._jobs[provider_id] = job
            threading.Thread(target=run, daemon=True,
                             name=f"{provider_id}-discovery").start()
        done, result, reasons = job
        if not done.wait(self.PROVIDER_WAIT_SECONDS):
            raise _DiscoveryPending()
        del self._jobs[provider_id]
        if not result:
            raise _DiscoveryFailed(reasons[0] if reasons else "")
        return result[0]

    @staticmethod
    def _validate(provider_id: str, snapshot: Snapshot) -> None:
        if not isinstance(snapshot, Snapshot):
            raise ValueError("Invalid provider snapshot")
        if not isinstance(snapshot.sessions, list):
            raise ValueError("Invalid provider session list")
        if type(snapshot.unreadable_files) is not int or snapshot.unreadable_files < 0:
            raise ValueError("Invalid provider unreadable file count")
        for session in snapshot.sessions:
            if not isinstance(session, SessionInfo) or session.provider != provider_id:
                raise ValueError("Provider returned another backend's session")
            # Check fields used in every sort mode before replacing the last
            # good cache. A malformed backend must not break the merged list.
            if (any(not isinstance(value, str) for value in
                    (session.key, session.title, session.repo, session.state))
                    or type(session.last_activity_ms) is not int
                    or session.last_activity_ms < 0):
                raise ValueError("Invalid provider session metadata")
        if provider_id != "claude" and (snapshot.desktop_cli_ids or snapshot.cowork_cli_ids
                                         or snapshot.live or snapshot.desktop_groups.names
                                         or snapshot.desktop_groups.by_session
                                         or not snapshot.desktop_groups.read_ok):
            raise ValueError("Foreign provider returned Claude ownership metadata")

    def collect(self, order: str = SORT_STATUS, *, last_messages=False) -> Snapshot:
        # Serialize overlapping timer refreshes so an older failure cannot
        # overwrite newer successful data or duplicate failure announcements.
        with self._lock:
            return self._collect(order, last_messages)

    def _collect(self, order: str, last_messages) -> Snapshot:
        merged = Snapshot()
        failed = set()
        for provider_id, provider in self._providers.items():
            try:
                snapshot = (deepcopy(provider.collect()) if provider_id == "claude"
                            else self._foreign_snapshot(provider_id, provider, last_messages))
                self._validate(provider_id, snapshot)
                self._cache[provider_id] = snapshot
            except _DiscoveryPending:
                merged.stale_providers.add(provider_id)
                snapshot = self._cache.get(provider_id, Snapshot())
                if provider_id not in self._failed:
                    merged.pending_providers.add(provider_id)
                if provider_id in self._failed:
                    failed.add(provider_id)
                    merged.provider_errors[provider_id] = self._reasons.get(provider_id, UNAVAILABLE)
            except Exception as error:  # noqa: BLE001 - isolate backend and malformed data
                if provider_id == "claude":
                    # Preserve the original snapshot-failed path: previous rows,
                    # desktop groups and first-summary state belong to the UI.
                    raise
                failed.add(provider_id)
                merged.stale_providers.add(provider_id)
                # RPC error bodies can contain private paths or credentials.
                # UI diagnostics report the backend, never the raw exception.
                reason = (error.reason if isinstance(error, _DiscoveryFailed)
                          else shown_reason(error)) or UNAVAILABLE
                self._reasons[provider_id] = reason
                merged.provider_errors[provider_id] = reason
                snapshot = self._cache.get(provider_id, Snapshot())
            snapshot = deepcopy(snapshot)
            merged.sessions.extend(snapshot.sessions)
            merged.unreadable_files += snapshot.unreadable_files
            # Only a provider's own warning, under its own name (#701).
            if snapshot.provider_notices.get(provider_id):
                merged.provider_notices[provider_id] = snapshot.provider_notices[provider_id]
            if provider_id == "claude":
                merged.desktop_cli_ids = snapshot.desktop_cli_ids
                merged.cowork_cli_ids = snapshot.cowork_cli_ids
                merged.live = snapshot.live
                merged.desktop_groups = snapshot.desktop_groups
        # A new outage, or one whose reason changed (a timeout, then a Muse
        # Code build the app hasn't checked): each is said once (#701).
        changed = {p for p in failed & self._failed
                   if merged.provider_errors[p] != self._said.get(p)}
        merged.newly_failed_providers = (failed - self._failed) | changed
        self._failed = failed
        self._said = {p: merged.provider_errors[p] for p in failed}
        merged.sessions = sort_sessions(merged.sessions, order)
        return merged
