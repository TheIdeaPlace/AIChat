"""Claude Code's own model list (#843): read from initialize, checked, and
pinned versions kept to the same billing rules as the aliases (#658, #722)."""
import io
import json

from thechatplace import claude_cli
from thechatplace.claude_cli import (claude_models_from_init, fetch_claude_models,
                                     is_pinned_model, model_allowed, model_label, model_spoken,
                                     model_offered)


def entry(value, resolved="", efforts=("low", "high"), **extra):
    return {"value": value, "resolvedModel": resolved or value, "displayName": value.title(),
            "description": "Synthetic line", "supportsEffort": bool(efforts),
            "supportedEffortLevels": list(efforts), **extra}


def test_models_are_read_and_default_is_the_empty_value():
    models = claude_models_from_init({"models": [
        entry("default", "claude-opus-5-5", supportsFastMode=True),
        entry("opus", "claude-opus-5-5"),
        entry("claude-haiku-4-5-20251001", efforts=(), supportsThinkingOff=True)]})
    assert [m.value for m in models] == ["", "opus", "claude-haiku-4-5-20251001"]
    assert models[0].resolved == "claude-opus-5-5" and models[0].fast_mode
    assert models[1].efforts == ("low", "high")
    assert models[2].efforts == () and models[2].thinking_off


def test_unsafe_or_unknown_entries_are_left_out():
    models = claude_models_from_init({"models": [
        entry("claude-sonnet-4-6[1m]"),     # 1M context: usage credits on every plan
        entry("--dangerously-skip"),        # could read as a switch
        entry("gpt-6"),                     # not a Claude family offered
        entry("opus"), entry("opus"),       # a repeat
        {"value": 7}, "not a dict", None]})
    assert [m.value for m in models] == ["opus"]


def test_effort_levels_are_only_ones_effort_takes():
    model, = claude_models_from_init({"models": [entry("sonnet", efforts=("low", "ultra", ""))]})
    assert model.efforts == ("low",)
    model, = claude_models_from_init({"models": [
        {**entry("sonnet"), "supportsEffort": "yes"}]})
    assert model.efforts == ()


def test_a_bad_answer_is_no_list():
    for body in (None, {}, {"models": "x"}, {"models": []}, []):
        assert claude_models_from_init(body) == ()


def test_pinned_versions_are_allowed_and_named():
    assert is_pinned_model("claude-opus-4-8") and is_pinned_model("claude-haiku-4-5-20251001")
    assert not is_pinned_model("claude-sonnet-4-6[1m]") and not is_pinned_model("opus")
    assert model_allowed("claude-opus-4-8", "subscription")
    assert not model_allowed("claude-sonnet-4-6[1m]", "subscription")
    assert model_spoken("claude-opus-4-8") == "Opus 4.8"
    assert model_label("opus") == "Opus" and model_label("") == "the default model"


def test_pinned_fable_follows_the_plan_like_the_alias():
    assert not model_offered("claude-fable-5-1", "subscription", "pro")
    assert not model_offered("fable", "subscription", "pro")
    assert model_offered("claude-fable-5-1", "subscription", "max")
    assert model_offered("claude-fable-5-1", "api", "pro")
    assert model_offered("claude-opus-4-8", "subscription", "pro")
    assert not model_offered("claude-opus-4-8[1m]", "api")


class FakeProcess:
    def __init__(self, command, env, body):
        self.command, self.env = command, env
        self.stdin = io.BytesIO()
        self.stdin.close = lambda: None
        self.stdout = io.BytesIO((json.dumps({
            "type": "control_response", "response": {
                "request_id": claude_cli.INIT_REQUEST_ID, "subtype": "success",
                "response": body}}) + "\n").encode())

    def wait(self, timeout=None):
        return 0

    def kill(self):
        pass


def fetch(tmp_path, billing, monkeypatch):
    monkeypatch.setenv("NODE_EXTRA_CA_CERTS", "proxy.pem")
    started = []

    def popen(command, cwd, env, **kwargs):
        started.append(FakeProcess(command, env, {"models": [entry("opus", "claude-opus-5-5")]}))
        return started[-1]
    models = fetch_claude_models("claude", str(tmp_path), billing, popen=popen)
    return models, started[0]


def test_subscription_list_is_asked_for_without_a_turn(tmp_path, monkeypatch):
    models, process = fetch(tmp_path, "subscription", monkeypatch)
    assert [m.value for m in models] == ["opus"]
    sent = process.stdin.getvalue().decode()
    assert '"subtype": "initialize"' in sent and '"type": "user"' not in sent
    assert "--settings" not in process.command


def test_api_list_is_asked_for_as_an_api_chat_would(tmp_path, monkeypatch):
    models, process = fetch(tmp_path, "api", monkeypatch)
    assert [m.value for m in models] == ["opus"]
    settings = json.loads(process.command[process.command.index("--settings") + 1])
    assert "apiKeyHelper" in settings and settings["env"]["NODE_EXTRA_CA_CERTS"] == ""
    assert "NODE_EXTRA_CA_CERTS" not in process.env  # read as Node starts (#663)


def test_no_folder_or_no_answer_is_none(tmp_path):
    assert fetch_claude_models("claude", str(tmp_path / "missing")) is None


def test_malformed_effort_levels_are_skipped_not_raised():
    model, = claude_models_from_init({"models": [
        {"value": "opus", "supportsEffort": True,
         "supportedEffortLevels": [{"a": 1}, ["low"], 3, None, "high"]}]})
    assert model.efforts == ("high",)
