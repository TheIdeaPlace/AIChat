"""Chooser explanations use real catalog data without inventing availability."""
import pytest
from thechatplace.model_details import describe_models, comparison, EFFORT_GUIDANCE, MISSING_MODELS
from thechatplace.providers.codex_models import CodexModel


def test_claude_comparisons_have_distinct_uses_and_keep_aliases():
    models = describe_models("claude", "subscription", (("opus", "Opus"), ("sonnet", "Sonnet"), ("haiku", "Haiku")))
    assert [m.model for m in models] == ["opus", "sonnet", "haiku"]
    for item, words in zip(models, ("complex reasoning", "everyday coding", "speed matters")):
        assert words in item.text
        assert "family alias" in item.text
        assert EFFORT_GUIDANCE in item.text
        assert MISSING_MODELS in item.text


def test_codex_description_and_modalities_are_preserved():
    item, = describe_models("codex", "subscription", (
        CodexModel("future-model", "Future", ("low", "future"), "future", False,
                   "For detailed code review.", ("text",)),))
    assert "For detailed code review." in item.text
    assert "low, future" in item.text
    assert "Provider-reported inputs: text" in item.text
    assert "No provider comparison" not in item.text
    assert "API prices in USD" not in item.text


def test_unknown_model_is_not_given_a_familiar_models_claims():
    assert "no verified comparison" in comparison("gpt-6-sol-unannounced")
    item, = describe_models("codex", "api", (CodexModel("unknown", "Unknown", (), "", False),))
    assert "Price unknown" in item.text
    assert "dollar limits cannot stop" in item.text
    assert "Not reported" in item.text


def test_dated_api_prices_are_exact_and_never_shown_as_subscription_prices():
    item, = describe_models("codex", "api", (CodexModel("gpt-5-nano", "Nano", (), "", True),))
    assert "input 0.05" in item.text and "output 0.40" in item.text
    assert "Price table checked:" in item.text
    assert "maximum output: 128,000" in item.text


def test_expired_price_is_unknown(monkeypatch):
    from datetime import datetime, timezone
    from thechatplace import openai_prices
    monkeypatch.setattr(openai_prices, "pricing_time", lambda: datetime(2027, 1, 1, tzinfo=timezone.utc))
    item, = describe_models("codex", "api", (CodexModel("gpt-5.6-sol", "Sol", (), "", False),))
    assert "Price unknown" in item.text
    assert "Standard API prices" not in item.text


@pytest.mark.parametrize("provider", ["claude", "copilot"])
def test_default_never_pretends_to_be_a_specific_model(provider):
    item, = describe_models(provider, "subscription", (("", "Default"),))
    assert item.model == ""
    assert "Identifier: Provider default" in item.text
    assert "actual model" in item.text


def test_copilot_cost_and_sourced_guidance_remain_distinct():
    item, = describe_models("copilot", "subscription", (("gpt-6-luna", "GPT-6 Luna (0.5x)"),))
    assert "(0.5x)" in item.text
    assert "quick answers" in item.text
    assert "Comparison checked:" in item.text
    assert "saved by TCP" in item.text


def test_dated_fallback_is_not_labeled_as_live_provider_information():
    from thechatplace.openai_prices import model_choices
    choices = model_choices()
    item = next(m for m in describe_models("codex", "api", choices) if m.model == "gpt-5-nano")
    assert "Not returned by live discovery" in item.text
    assert "fallback choices" in item.text
    assert "Source: Codex app-server" not in item.text


def test_codex_default_source_does_not_claim_a_live_catalog_response():
    item, = describe_models("codex", "subscription", (CodexModel("", "Default", (), "", False),))
    assert "Provider configuration, resolved when the chat starts" in item.text
    assert "Source: Codex app-server" not in item.text


def test_common_dated_api_choices_explain_distinct_tasks_and_retirement():
    from thechatplace.openai_prices import model_choices
    by_id = {m.model: m.text for m in describe_models("codex", "api", model_choices())}
    assert "summarization and classification" in by_id["gpt-5-nano"]
    assert "extraction and ranking" in by_id["gpt-5.4-nano"]
    assert "high-volume coding" in by_id["gpt-5.4-mini"]
    assert "deprecated when checked" in by_id["gpt-5-nano"]
    assert "Explanation checked: 2026-12-04" in by_id["gpt-5.4-mini"]
    assert "no verified comparison" not in by_id["gpt-5.4-mini"]


def test_copilot_default_does_not_claim_saved_model_metadata():
    item, = describe_models("copilot", "subscription", (("", "Default"),))
    assert "Source: Copilot's configuration, resolved when the chat starts" in item.text
    assert "Copilot ACP session configuration saved" not in item.text
