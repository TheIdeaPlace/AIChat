"""About models' text (#843): from what the provider reported, never guessed."""
import pytest
from thechatplace.claude_cli import ClaudeModel
from thechatplace.model_details import EFFORT_GUIDANCE, comparison, describe_models
from thechatplace.providers.codex_models import CodexModel

ALL = ("low", "medium", "high", "xhigh", "max")
CATALOG = (
    ClaudeModel("", "Default (recommended)", "Opus 5.5 · Best for everyday tasks",
                "claude-opus-5-5", ALL, True),
    ClaudeModel("opus", "Opus 5.5", "For complex work", "claude-opus-5-5", ALL, True),
    ClaudeModel("claude-haiku-4-5-20251001", "Haiku 4.5", "Fastest",
                "claude-haiku-4-5-20251001", (), False, True),
)


def text(provider, billing, choice, catalog=()):
    item, = describe_models(provider, billing, (choice,), catalog=catalog)
    return item.text


def test_claude_details_are_claude_codes_own():
    said = text("claude", "subscription", ("opus", "Opus (currently Opus 5.5)"), CATALOG)
    assert "Currently: Opus 5.5 (claude-opus-5-5)." in said
    assert "Claude Code says: For complex work" in said
    assert "Effort: low, medium, high, extra high, max." in said
    assert "Fast mode: yes." in said
    assert "Always the newest Opus" in said
    assert "subscription" in said and said.endswith(EFFORT_GUIDANCE)


def test_a_claude_model_without_effort_says_so_and_a_pinned_one_is_pinned():
    said = text("claude", "subscription", ("claude-haiku-4-5-20251001", "Haiku 4.5"), CATALOG)
    assert "Effort: not offered for this model." in said
    assert "Thinking can be turned off: yes." in said
    assert "A pinned version" in said
    assert "Currently:" not in said  # it is its own version


def test_claude_without_its_list_says_what_isnt_known():
    said = text("claude", "api", ("sonnet", "Sonnet"))
    assert "For everyday coding tasks." in said
    assert "hasn't been read" in said
    assert "Effort:" not in said
    assert "API credits" in said


def test_effort_guidance_is_said_once():
    said = text("claude", "subscription", ("", "Default"), CATALOG)
    assert said.count("About effort") == 1


def test_codex_description_efforts_and_inputs_are_preserved():
    said = text("codex", "subscription", CodexModel(
        "future-model", "Future", ("low", "xhigh"), "low", False,
        "For detailed code review.", ("text", "image")))
    assert "Codex says: For detailed code review." in said
    assert "Effort: low, extra high (default low)." in said
    assert "Takes: text, image." in said
    assert "Suited to" not in said  # no comparison for an unknown identifier
    assert "API price" not in said and "ChatGPT subscription" in said


def test_an_unknown_model_is_not_given_a_familiar_models_line():
    assert comparison("gpt-6-sol-unannounced") == ""
    said = text("codex", "api", CodexModel("unknown", "Unknown", (), "", False))
    assert "Price not known" in said and "dollar limits" in said


def test_dated_api_prices_are_exact():
    said = text("codex", "api", CodexModel("gpt-5-nano", "Nano", (), "", True))
    assert "input $0.05" in said and "output $0.40" in said
    assert "largest output 128,000" in said
    assert "OpenAI marked it deprecated" in said


def test_an_expired_price_is_unknown(monkeypatch):
    from datetime import datetime, timezone
    from thechatplace import openai_prices
    monkeypatch.setattr(openai_prices, "pricing_time",
                        lambda: datetime(2027, 1, 1, tzinfo=timezone.utc))
    said = text("codex", "api", CodexModel("gpt-5.6-sol", "Sol", (), "", False))
    assert "Price not known" in said and "API price per million" not in said


@pytest.mark.parametrize("provider", ["claude", "copilot"])
def test_the_default_never_pretends_to_be_a_specific_model(provider):
    item, = describe_models(provider, "subscription", (("", "Default"),))
    assert item.model == ""
    assert "Identifier: none (the default)" in item.text


def test_codex_default_makes_no_claim_about_its_model():
    said = text("codex", "subscription", CodexModel("", "Default", (), "", False))
    assert "Codex's default" in said and "Codex says" not in said


def test_copilot_multiplier_and_sourced_line():
    said = text("copilot", "subscription", ("gpt-6-luna", "GPT-6 Luna (0.5x)"))
    assert "(0.5x)" in said and "multiplier" in said
    assert "Suited to: For quick answers and smaller tasks." in said
    assert "GitHub's comparison, checked" in said


def test_dated_fallback_is_not_called_codexs_list():
    from thechatplace.openai_prices import model_choices
    by_id = {m.model: m.text for m in describe_models("codex", "api", model_choices())}
    assert "not Codex's list" in by_id["gpt-5-nano"]
    assert "summarization and classification" in by_id["gpt-5-nano"]
    assert "extraction and ranking" in by_id["gpt-5.4-nano"]
    assert "high-volume coding" in by_id["gpt-5.4-mini"]
