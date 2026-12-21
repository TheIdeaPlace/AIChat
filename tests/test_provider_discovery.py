import pytest

from thechatplace.desktop_groups import DesktopGroups
from thechatplace.providers.base import ShownReason, Snapshot
from thechatplace.providers.discovery import DiscoveryRegistry
from thechatplace.sessions import IDLE, NEEDS_YOU, WORKING, SessionInfo, SORT_NEWEST, SORT_VALUES
from thechatplace.hub import finished_turns


class Provider:
    def __init__(self, provider_id, snapshot):
        self.provider_id = provider_id
        self.snapshot = snapshot
        self.error = None

    def collect(self):
        if self.error:
            raise self.error
        return self.snapshot


def session(provider, time=1):
    return SessionInfo("external", f"{provider}:same", provider, "", "same",
                       provider=provider, last_activity_ms=time)


def test_mixed_sorting_and_colliding_ids_preserve_claude_ownership():
    groups = DesktopGroups(names=["Desktop group"], by_session={"claude:same": "Desktop group"})
    claude = Provider("claude", Snapshot(sessions=[session("claude")],
                      desktop_cli_ids={"same"}, cowork_cli_ids={"cowork"}, desktop_groups=groups,
                      unreadable_files=2))
    codex = Provider("codex", Snapshot(sessions=[session("codex", 20)]))
    result = DiscoveryRegistry([claude, codex]).collect(SORT_NEWEST)
    assert [s.identity for s in result.sessions] == [("codex", "same"), ("claude", "same")]
    assert result.desktop_cli_ids == {"same"}
    assert result.cowork_cli_ids == {"cowork"}
    assert result.desktop_groups == groups
    assert result.unreadable_files == 2
    assert not result.stale_providers


def test_failed_backend_keeps_private_cache_and_announces_each_outage_once():
    claude = Provider("claude", Snapshot(sessions=[session("claude")]))
    codex = Provider("codex", Snapshot(sessions=[session("codex")]))
    registry = DiscoveryRegistry([claude, codex])
    first = registry.collect()
    first.sessions[0].title = "Changed by UI"
    codex.snapshot.sessions[0].title = "Changed by backend"
    codex.error = RuntimeError("private credential: do not publish")
    claude.snapshot.sessions[0].last_activity_ms = 30
    failed = registry.collect()
    assert {s.provider: s.title for s in failed.sessions} == {"claude": "claude", "codex": "codex"}
    assert failed.stale_providers == {"codex"}
    assert failed.newly_failed_providers == {"codex"}
    assert failed.provider_errors == {"codex": "Session discovery unavailable"}
    assert not registry.collect().newly_failed_providers
    codex.error = None
    recovered = registry.collect()
    assert not recovered.stale_providers and not recovered.provider_errors
    assert next(s for s in recovered.sessions if s.provider == "codex").title == "Changed by backend"
    codex.error = OSError("disconnected again")
    assert registry.collect().newly_failed_providers == {"codex"}


def test_first_failure_does_not_remove_other_provider():
    claude = Provider("claude", Snapshot(sessions=[session("claude")]))
    codex = Provider("codex", Snapshot())
    codex.error = OSError("not installed")
    result = DiscoveryRegistry([codex, claude]).collect()
    assert [s.provider for s in result.sessions] == ["claude"]
    assert result.stale_providers == {"codex"}


@pytest.mark.parametrize("bad", [None, Snapshot(sessions=[session("claude")]),
    Snapshot(desktop_cli_ids={"same"}), Snapshot(cowork_cli_ids={"same"}),
    Snapshot(desktop_groups=DesktopGroups(names=["Foreign group"])),
    Snapshot(desktop_groups=DesktopGroups(by_session={"same": "Foreign group"})),
    Snapshot(desktop_groups=DesktopGroups(read_ok=False)), Snapshot(live={"same": object()})])
def test_invalid_foreign_snapshot_cannot_replace_good_cache(bad):
    codex = Provider("codex", Snapshot(sessions=[session("codex")]))
    registry = DiscoveryRegistry([codex])
    registry.collect()
    codex.snapshot = bad
    result = registry.collect()
    assert [s.identity for s in result.sessions] == [("codex", "same")]
    assert result.stale_providers == {"codex"}
    assert not result.desktop_cli_ids and not result.cowork_cli_ids and not result.live
    assert result.desktop_groups == DesktopGroups()


def test_duplicate_provider_is_rejected():
    provider = Provider("claude", Snapshot())
    with pytest.raises(ValueError, match="Duplicate provider"):
        DiscoveryRegistry([provider, provider])


@pytest.mark.parametrize("field,value", [("last_activity_ms", "bad"),
    ("last_activity_ms", None), ("last_activity_ms", True), ("last_activity_ms", -1),
    ("key", 7), ("title", []), ("cwd", 7), ("state", {})])
@pytest.mark.parametrize("order", SORT_VALUES)
def test_bad_sort_fields_preserve_good_cache_and_other_provider(field, value, order):
    codex = Provider("codex", Snapshot(sessions=[session("codex")]))
    claude = Provider("claude", Snapshot(sessions=[session("claude")]))
    registry = DiscoveryRegistry([codex, claude])
    registry.collect(order)
    setattr(codex.snapshot.sessions[0], field, value)
    result = registry.collect(order)
    assert {s.identity for s in result.sessions} == {("codex", "same"), ("claude", "same")}
    assert result.stale_providers == {"codex"}
    assert next(s for s in result.sessions if s.provider == "codex").last_activity_ms == 1


@pytest.mark.parametrize("bad", [Snapshot(unreadable_files="bad"),
    Snapshot(unreadable_files=True), Snapshot(unreadable_files=-1),
    Snapshot(sessions=None), Snapshot(sessions=[object()])])
def test_bad_merge_fields_do_not_poison_cache(bad):
    codex = Provider("codex", Snapshot(sessions=[session("codex")]))
    registry = DiscoveryRegistry([codex])
    registry.collect()
    codex.snapshot = bad
    result = registry.collect()
    assert [s.identity for s in result.sessions] == [("codex", "same")]
    assert result.unreadable_files == 0
    assert result.stale_providers == {"codex"}


def test_stale_snapshot_cannot_complete_turns_or_carry_live_state_into_recovery():
    claude, codex = session("claude"), session("codex")
    claude.state = codex.state = WORKING
    running = Snapshot(sessions=[claude, codex])
    previous = running.fresh_states()
    codex.state = IDLE
    outage = Snapshot(sessions=[claude, codex], stale_providers={"codex"})
    assert not finished_turns(previous, outage.sessions, stale_providers=outage.stale_providers)
    assert outage.fresh_states() == {claude.key: WORKING}
    recovered = Snapshot(sessions=[claude, codex])
    assert not finished_turns(outage.fresh_states(), recovered.sessions)
    # An outage on Claude is treated the same way, without affecting Codex.
    claude.state, codex.state = IDLE, WORKING
    stale_claude = Snapshot(sessions=[claude, codex], stale_providers={"claude"})
    assert stale_claude.fresh_states() == {codex.key: WORKING}
    assert not finished_turns(previous, stale_claude.sessions,
                              stale_providers=stale_claude.stale_providers)


@pytest.mark.parametrize("state", ["status unavailable", NEEDS_YOU, WORKING])
def test_codex_unknown_or_waiting_state_is_not_a_finished_turn(state):
    codex = session("codex")
    codex.state = state
    assert not finished_turns({codex.key: WORKING}, [codex])
    snapshot = Snapshot(sessions=[codex])
    assert (codex.key in snapshot.fresh_states()) == (state != "status unavailable")


def test_fresh_codex_idle_can_complete_but_claude_waiting_keeps_existing_behavior():
    codex, claude = session("codex"), session("claude")
    claude.state = NEEDS_YOU
    result = finished_turns({codex.key: WORKING, claude.key: WORKING}, [codex, claude])
    assert result == [codex, claude]


@pytest.mark.parametrize("last_messages", [False, True])
def test_pending_foreign_worker_never_delays_claude_or_announces_false_outage(last_messages):
    import threading
    import time
    entered, release = threading.Event(), threading.Event()
    class Slow(Provider):
        calls = 0
        def collect(self):
            self.calls += 1
            if not last_messages:
                entered.set()
                assert release.wait(5)
            return self.snapshot
        def fill_last_messages(self, rows):
            entered.set()
            assert release.wait(5)
            rows[0].last_message = "Codex: cached"
    codex = Slow("codex", Snapshot(sessions=[session("codex")]))
    claude = Provider("claude", Snapshot(sessions=[session("claude")]))
    registry = DiscoveryRegistry([claude, codex])
    try:
        for i in range(3):
            claude.snapshot.sessions[0].last_activity_ms = i
            start = time.monotonic()
            result = registry.collect(last_messages=last_messages)
            assert time.monotonic() - start < 1
            assert result.sessions[0].last_activity_ms == i
            assert result.stale_providers == {"codex"}
            assert not result.newly_failed_providers and not result.provider_errors
        assert entered.is_set() and codex.calls == 1
    finally:
        release.set()
    assert registry._jobs["codex"][0].wait(2)
    result = registry.collect(last_messages=last_messages)
    assert not result.stale_providers and len(result.sessions) == 2
    if last_messages:
        assert next(s for s in result.sessions if s.provider == "codex").last_message == "Codex: cached"


@pytest.mark.parametrize("cached", [False, True])
def test_claude_failure_reaches_original_snapshot_failure_path(cached):
    claude = Provider("claude", Snapshot(sessions=[session("claude")]))
    registry = DiscoveryRegistry([claude])
    if cached:
        registry.collect()
    claude.error = OSError("synthetic Claude read failure")
    with pytest.raises(OSError, match="synthetic Claude read failure"):
        registry.collect()


def test_normal_pending_refresh_keeps_completion_comparison_but_outage_drops_it():
    codex = session("codex")
    codex.state = WORKING
    previous = Snapshot(sessions=[codex]).fresh_states()
    pending = Snapshot(sessions=[codex], stale_providers={"codex"}, pending_providers={"codex"})
    assert not finished_turns(previous, pending.sessions, stale_providers=pending.stale_providers)
    previous = pending.fresh_states(previous)
    codex.state = IDLE
    assert finished_turns(previous, [codex]) == [codex]
    outage = Snapshot(sessions=[codex], stale_providers={"codex"})
    assert not outage.fresh_states(previous)


def test_a_failed_discovery_is_logged_with_its_provider(tmp_path, monkeypatch):
    """Discovery hides the error from the window, but logs its type (#184)."""
    import time
    from thechatplace import platform_paths
    path = tmp_path / "codex-errors.log"
    monkeypatch.setattr(platform_paths, "codex_diagnostic_path", lambda: path)
    claude = Provider("claude", Snapshot())
    muse = Provider("muse", Snapshot())
    muse.error = TimeoutError(r"C:\private\path")
    registry = DiscoveryRegistry([claude, muse])
    for _ in range(100):  # the worker thread reports on a later refresh
        if registry.collect().provider_errors:
            break
        time.sleep(0.01)
    text = path.read_text(encoding="utf-8")
    assert "muse discovery failed: TimeoutError; details redacted." in text and "private" not in text


class _Shown(ShownReason):
    pass


@pytest.mark.parametrize("provider_id", ["codex", "copilot", "muse"])
def test_a_failure_is_logged_once_until_it_changes(provider_id, monkeypatch):
    """The list refreshes every few seconds: a provider that stays down would
    fill the log with one line over and over, pushing out what matters. It's
    logged when it starts, when its reason changes, and when it's back and
    fails again (#701)."""
    import time
    from thechatplace import codex_diagnostics
    logged = []
    monkeypatch.setattr(codex_diagnostics, "record_discovery_failure",
                        lambda ident, error: logged.append((ident, str(error))))
    foreign = Provider(provider_id, Snapshot())
    registry = DiscoveryRegistry([Provider("claude", Snapshot()), foreign])
    monkeypatch.setattr(registry, "PROVIDER_WAIT_SECONDS", 5)

    def refresh(error):
        foreign.error = error
        for _ in range(3):
            assert bool(registry.collect().provider_errors) == (error is not None)
    refresh(TimeoutError("first"))
    refresh(TimeoutError("another path, the same failure"))
    assert logged == [(provider_id, "first")]
    refresh(OSError("a new kind"))
    refresh(_Shown("Reason one."))
    refresh(_Shown("Reason two."))
    assert [text for _, text in logged[1:]] == ["a new kind", "Reason one.", "Reason two."]
    refresh(None)
    refresh(_Shown("Reason two."))
    assert len(logged) == 5


def test_a_failure_whose_logged_words_change_is_logged_again(tmp_path, monkeypatch):
    """Most of Muse Code's failures are one kind and aren't said in the
    window, but the log gives their words: new words are a new line."""
    from thechatplace import platform_paths
    from thechatplace.providers.muse_connection import MuseHistoryError
    path = tmp_path / "codex-errors.log"
    monkeypatch.setattr(platform_paths, "codex_diagnostic_path", lambda: path)
    muse = Provider("muse", Snapshot())
    registry = DiscoveryRegistry([Provider("claude", Snapshot()), muse])
    monkeypatch.setattr(registry, "PROVIDER_WAIT_SECONDS", 5)
    words = ("Muse Code history timed out. Try refreshing.",
             "Muse Code history is unavailable. Check its installation and refresh.")
    for text in words:
        muse.error = MuseHistoryError(text)
        for _ in range(3):
            registry.collect()
    lines = path.read_text(encoding="utf-8").splitlines()
    assert [line.partition("It said: ")[2] for line in lines] == list(words)


def test_words_the_log_hides_dont_make_new_lines(tmp_path, monkeypatch):
    """Copilot's words can hold a path, so the log leaves them out: a path
    that differs at each refresh would write the same line over and over."""
    from thechatplace import platform_paths
    from thechatplace.providers.copilot_runtime import CopilotChatError
    path = tmp_path / "codex-errors.log"
    monkeypatch.setattr(platform_paths, "codex_diagnostic_path", lambda: path)
    copilot = Provider("copilot", Snapshot())
    registry = DiscoveryRegistry([Provider("claude", Snapshot()), copilot])
    monkeypatch.setattr(registry, "PROVIDER_WAIT_SECONDS", 5)
    for number in range(3):
        copilot.error = CopilotChatError(rf"Couldn't read C:\Users\synthetic\{number}.json")
        registry.collect()
    lines = path.read_text(encoding="utf-8").splitlines()
    assert len(lines) == 1 and lines[0].endswith("CopilotChatError; details redacted.")


def _failing(registry, reason):
    import time
    for _ in range(200):  # the worker thread reports on a later refresh
        result = registry.collect()
        if result.provider_errors.get("muse") == reason:
            return result
        time.sleep(0.01)
    raise AssertionError(f"never failed with {reason!r}")


def test_an_outage_that_comes_to_say_why_is_announced_again():
    """Muse Code updated while the app ran: the first refresh timed out
    (said only as unavailable), and the next found the build unchecked. The
    reason must be said then too, not only on F5 (#701 review). The same
    reason again isn't news."""
    reason = "Muse Code 1.4.99 isn't compatible with this version of The Chat Place yet."
    muse = Provider("muse", Snapshot())
    registry = DiscoveryRegistry([Provider("claude", Snapshot()), muse])
    muse.error = TimeoutError("private")
    assert _failing(registry, "Session discovery unavailable").newly_failed_providers == {"muse"}
    muse.error = _Shown(reason)
    assert _failing(registry, reason).newly_failed_providers == {"muse"}
    assert not _failing(registry, reason).newly_failed_providers


@pytest.mark.parametrize("error,said", [
    (_Shown("Muse Code 1.4.99 isn't compatible with this version of The Chat Place yet."),
     "Muse Code 1.4.99 isn't compatible with this version of The Chat Place yet."),
    # Other errors can carry paths or credentials, so they stay unsaid.
    (RuntimeError("private credential"), "Session discovery unavailable"),
    # A reason too long, or with a line break in it, isn't the app's own words.
    (_Shown("x" * 501), "Session discovery unavailable"),
    (_Shown("first line\nprivate"),"Session discovery unavailable")])
def test_a_failure_that_says_why_keeps_its_reason(error, said):
    """A provider whose failure is worded to be shown (a Muse Code build the
    app hasn't checked yet, #701) keeps that reason, from the worker thread
    foreign providers run on; any other failure stays the generic one."""
    import time
    claude = Provider("claude", Snapshot())
    muse = Provider("muse", Snapshot())
    muse.error = error
    registry = DiscoveryRegistry([claude, muse])
    for _ in range(200):  # the worker thread reports on a later refresh
        result = registry.collect()
        if result.provider_errors:
            break
        time.sleep(0.01)
    assert result.provider_errors == {"muse": said}
    assert result.newly_failed_providers == {"muse"}
