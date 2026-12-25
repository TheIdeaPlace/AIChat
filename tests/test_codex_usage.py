import pytest

from thechatplace.providers.codex_usage import read_usage, usage_lines
from thechatplace.providers.codex_rpc import CodexRpcError, ReadOnlyCodexConnection

# Realistic epoch seconds (#286): tiny values like 1000 turn into a local time
# before 1970 on a PC west of UTC, which Windows refuses to convert.
NOW = 1_800_000_000
RESET = NOW + 3 * 3600
LATER = NOW + 6 * 3600


def bucket(percent=25):
    return {'primary': {'usedPercent': percent, 'windowDurationMins': 300, 'resetsAt': RESET}}


def test_named_buckets_take_precedence_over_legacy_duplicate():
    lines = usage_lines({'rateLimits': bucket(99), 'rateLimitsByLimitId': {
        'one': dict(bucket(), limitName='Codex'), 'two': bucket(50)}}, now=NOW)
    assert sum('5-hour limit' in line for line in lines) == 2
    assert any('25% used, 75% remaining' in line for line in lines)
    assert not any('99%' in line for line in lines)


@pytest.mark.parametrize('value', [None, True, -1, 101, float('nan'), 10**1000, '25'])
def test_missing_or_invalid_usage_is_not_zero(value):
    lines = usage_lines({'rateLimits': bucket(value)}, now=NOW)
    assert any('usage not reported' in line for line in lines)
    assert not any('0% used' in line for line in lines)


def test_missing_windows_and_control_character_labels_are_honest():
    lines = usage_lines({'rateLimits': {'limitName': 'private\x1btext'}})
    assert lines[-2:] == ['Codex:', 'Usage windows: not reported.']
    assert usage_lines({})[-1] == 'Codex usage limits: not reported.'


def test_a_saved_read_older_than_its_window_says_so_and_a_live_one_does_not():
    report = {'rateLimits': bucket(25)}
    live = usage_lines(report, now=NOW)
    assert live[-1].startswith('5-hour limit: 25% used, 75% remaining, resets ')
    old = usage_lines(report, now=NOW, read_at=NOW - 5 * 3600 - 1)[-1]
    assert old.startswith('5-hour limit: 25% used when read, may have changed since; resets ')
    # Exactly as long ago as the window lasts is still within it.
    assert 'remaining' in usage_lines(report, now=NOW, read_at=NOW - 5 * 3600)[-1]


def test_read_is_subscription_only_and_never_starts_a_chat():
    class Connection:
        calls = []
        def request(self, method, params):
            self.calls.append(method)
            return ({'account': {'type': 'chatgpt'}, 'requiresOpenaiAuth': True}
                    if method == 'account/read' else {'rateLimits': bucket()})
    connection = Connection()
    assert read_usage(connection)
    assert connection.calls == ['account/read', 'account/rateLimits/read']
    assert 'account/rateLimits/read' in ReadOnlyCodexConnection.METHODS


def test_other_auth_refused_before_quota_query():
    class Connection:
        def request(self, method, params):
            assert method == 'account/read'
            return {'account': {'type': 'apiKey'}, 'requiresOpenaiAuth': True}
    with pytest.raises(CodexRpcError, match='ChatGPT'):
        read_usage(Connection())


def test_account_warning_thresholds_reset_and_named_buckets():
    from thechatplace.providers.codex_usage import usage_warnings
    response = {'rateLimits': bucket(100), 'rateLimitsByLimitId': {
        'main': dict(bucket(80), limitName='Codex', secondary={
            'usedPercent': 100, 'windowDurationMins': 10080, 'resetsAt': LATER})}}
    warnings = usage_warnings(response, now=NOW)
    assert len(warnings) == 2
    assert warnings[0].key == ('main', 'primary', 300, RESET, 80)
    assert warnings[1].key[-1] == 100
    assert '80% used, 20% remaining' in warnings[0].text
    assert '100% used, 0% remaining' in warnings[1].text
    assert 'resets' in warnings[0].text
    assert usage_warnings(response, now=LATER + 1) == ()


@pytest.mark.parametrize('value', [None, True, -1, 79.9, 101, float('nan'), float('inf'), 10**1000, '80'])
def test_unreported_invalid_or_low_account_usage_never_warns(value):
    from thechatplace.providers.codex_usage import usage_warnings
    assert usage_warnings({'rateLimits': bucket(value)}, now=NOW) == ()


def test_warning_identity_changes_only_at_threshold_or_reset():
    from thechatplace.providers.codex_usage import usage_warnings
    def warning(percent, reset=RESET):
        data = bucket(percent)
        data['primary']['resetsAt'] = reset
        return usage_warnings({'rateLimits': data}, now=NOW)[0]
    assert warning(80).key == warning(99).key
    assert warning(100).key != warning(99).key
    assert warning(80, LATER).key != warning(80).key
    assert warning(80, None).key[-2] is None


def test_warning_labels_cannot_inject_terminal_controls():
    from thechatplace.providers.codex_usage import usage_warnings
    warning, = usage_warnings({'rateLimits': dict(bucket(90), limitName='private\x1bvalue')}, now=NOW)
    assert warning.text.startswith('Codex account usage:')
    assert 'private' not in warning.text


def test_warning_read_refuses_other_auth_before_quota_request():
    from thechatplace.providers.codex_usage import read_warnings
    class Connection:
        def request(self, method, params):
            assert method == 'account/read'
            return {'account': {'type': 'apiKey'}, 'requiresOpenaiAuth': True}
    with pytest.raises(CodexRpcError, match='ChatGPT'):
        read_warnings(Connection())


def test_plan_check_uses_only_subscription_account_without_any_chat(tmp_path, monkeypatch):
    from thechatplace import platform_paths
    from thechatplace.providers.codex import CodexProvider
    from thechatplace.providers import usage_sources, usage_figures
    from thechatplace.session_controller import SessionController
    monkeypatch.setattr(platform_paths, "app_data_dir", lambda: tmp_path)

    class Account:
        kind = "chatgpt"
        report = {"rateLimits": bucket(42)}
        calls = []

        def request(self, method, params):
            self.calls.append((method, params))
            if method == "account/read":
                return {"account": {"type": self.kind}, "requiresOpenaiAuth": True}
            assert method == "account/rateLimits/read"
            return self.report

    account = Account()
    sessions = SessionController([CodexProvider(account)])
    from thechatplace.providers.codex_api import CodexApiProvider
    assert CodexApiProvider.check_plan is None
    assert not usage_sources.plan_checks(SessionController([]))
    action, check = usage_sources.plan_checks(sessions)["codex-plan"]
    assert not action.uses_plan_limit
    assert "updated" in check()
    assert account.calls == [("account/read", {"refreshToken": True}), ("account/rateLimits/read", {})]
    saved = usage_figures.load_report("codex")
    assert saved[1]["rateLimits"] == bucket(42)
    account.kind = "apiKey"
    assert "Couldn't" in check()
    assert len(account.calls) == 3
    assert usage_figures.load_report("codex") == saved
    account.kind = "chatgpt"
    account.report = {"rateLimitsByLimitId": {"bad": "invalid"}}
    assert "Couldn't" in check()
    assert usage_figures.load_report("codex") == saved
    account.report = {"rateLimits": bucket(20)}
    monkeypatch.setattr(usage_figures, "save_report", lambda *args: False)
    assert "couldn't be saved" in check()
    assert usage_figures.load_report("codex") == saved
