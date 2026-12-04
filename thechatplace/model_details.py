"""Model information for the chooser, without importing a window toolkit.

Availability comes from the execution adapter; explanatory data never adds
choices or changes billing policy. Unknown provider fields stay unknown.
"""
from dataclasses import dataclass
import re

CLAUDE_SOURCE = "https://code.claude.com/docs/en/model-config"
CLAUDE_CHECKED = "2026-12-03"
EFFORT_GUIDANCE = (
    "About effort: Effort controls how much reasoning the model spends before answering; "
    "it is not a request to care less or ignore instructions. More reasoning can mean a slower "
    "response and more token or allowance usage, and does not guarantee a better answer. "
    "Try lower effort for a straightforward question, a small edit or a quick draft. "
    "Try higher effort for a difficult bug, a multi-step plan or comparing complicated tradeoffs. "
    "Default leaves the choice to the provider's configuration. Levels are model-specific: "
    "high on one model is not a measured equivalent of high on another."
)
MISSING_MODELS = (
    "Missing a model you heard about? A public announcement does not mean the model is offered "
    "through this provider's CLI or your account. Check the selected provider, Charge to, sign-in, "
    "plan and organization policy, and whether your provider CLI and TCP are current. "
    "A model available directly from its maker may not yet be available through Codex or Copilot."
)
CLAUDE_DESCRIPTIONS = {
    "opus": "For complex reasoning tasks.",
    "sonnet": "For everyday coding tasks.",
    "haiku": "For simpler tasks where speed matters.",
    "fable": "For difficult, long-running tasks. Subscription availability depends on the plan.",
}


COMPARISON_SOURCE = "https://docs.github.com/en/copilot/reference/ai-models/model-comparison"
# Exact IDs only: a new model does not inherit an older model's claims.
MODEL_GUIDANCE = {
    "gpt-5.3-codex": "For coding work involving several steps and tools.",
    "gpt-5.6-luna": "For quick answers and smaller coding tasks.",
    "gpt-5.6-sol": "For demanding debugging across a large codebase.",
    "gpt-6-astra": "For substantial coding work needing planning and verification.",
    "gpt-6-luna": "For quick answers and smaller tasks.",
    "gpt-6-sol": "For general development with several validation steps.",
    "gpt-6.1-sol": "For complicated coding and reasoning tasks.",
    "gpt-6.1-terra": "For everyday coding and terminal work.",
    "gpt-6.2-astra": "For substantial coding work needing planning and verification.",
    "gpt-6.2-sol": "For complicated coding and reasoning tasks.",
    "gemini-3.8-flash": "For quick help with lightweight coding questions.",
    "gemini-4-argon": "For complicated coding and careful edge-case analysis.",
    "gemini-4-carbon": "For security-focused coding work.",
    "gemini-4-hydrogen": "For fast coding workflows using tools.",
}


OPENAI_GUIDANCE = {
    "gpt-5-nano": ("For short summarization and classification tasks.", True),
    "gpt-5.4-nano": ("For classification, extraction and ranking tasks.", True),
    "gpt-5.4-mini": ("For efficient, high-volume coding tasks.", False),
    "gpt-5.5": ("For complicated coding and professional work.", False),
}


def comparison(model):
    from .openai_prices import SOURCES
    source = SOURCES.get(model, "")
    # SOURCES explicitly maps known dated snapshots to their model page.
    base = source.rsplit("/", 1)[-1]
    if base in OPENAI_GUIDANCE:
        task, retired = OPENAI_GUIDANCE[base]
        warning = (" The provider marked this model deprecated when checked; review its current "
                   "availability before starting new work." if retired else "")
        return (f"When to choose it: {task}{warning} Explanation checked: 2026-12-04. "
                f"Reference: {source}")
    guidance = MODEL_GUIDANCE.get(model)
    if guidance:
        return f"When to choose it: {guidance} Comparison checked: 2026-12-03. Reference: {COMPARISON_SOURCE}"
    # These are family descriptions, never version-specific performance claims.
    family = re.fullmatch(r"claude-(opus|sonnet|haiku|fable)(?:-[0-9]+(?:[.-][0-9]+)*)?", model)
    if family:
        return ("Family guidance: " + CLAUDE_DESCRIPTIONS[family[1]] +
                f" Explanation checked: {CLAUDE_CHECKED}. Reference: {CLAUDE_SOURCE}")
    return ("Choosing this model: no verified comparison is available in TCP for this identifier. "
            "Compare the provider's description, effort choices and any known price; "
            "start with the provider default if you have no specific requirement.")


@dataclass(frozen=True)
class ModelDetails:
    model: str
    label: str
    text: str


def describe_models(provider, billing, choices):
    """Describe exactly the caller's choices, including its default entry."""
    result = []
    for choice in choices:
        if provider in ("codex", "codex-api"):
            from . import openai_prices as prices
            model, label = choice.model, choice.label
            description = choice.description or "Not reported by the provider. Any dated task guidance above is separate from the live catalog."
            efforts = ", ".join(choice.efforts) or "Not reported by the provider."
            inputs = ", ".join(choice.input_modalities) or "Not reported by the provider."
            source = ("TCP's built-in API table, checked " + prices.PRICE_DATE +
                      ". Not returned by live discovery. Effort choices are TCP's fallback choices."
                      if choice.catalog_source == "dated" else
                      "Codex app-server model/list. Listing does not guarantee account access.")
            if not model:
                source = "Provider configuration, resolved when the chat starts. TCP supplies this default entry."
            body = [f"Description: {description}", f"Effort choices offered here: {efforts}",
                    f"Default effort reported: {choice.default_effort or 'Provider setting'}" if choice.catalog_source != "dated" else "Default effort: not reported; TCP has fallback choices.",
                    "Higher effort can take longer and use more tokens.",
                    f"Provider-reported inputs: {inputs}",
                    "Input support here also depends on TCP and the chat connection.",
                    "Context window: Not reported by the provider.",
                    "Maximum output: Not reported by the provider.", f"Source: {source}"]
            if billing == "api":
                from . import openai_prices as prices
                if prices.is_priced(model):
                    rates = prices.require_price(model)
                    body += [f"Standard API prices in USD per million tokens: input {rates[0]}, "
                             f"cached input {rates[1]}, output {rates[2]}.",
                             f"Price table checked: {prices.PRICE_DATE}.",
                             "TCP estimates may use conservative long-context surcharges."]
                else:
                    body += ["Price unknown. Confirmation is required before sending; "
                             "dollar limits cannot stop an unpriced message."]
                if model in prices.TOKEN_LIMITS:
                    inp, out = prices.TOKEN_LIMITS[model]
                    body += [f"Dated API maximum input: {inp:,} tokens; maximum output: {out:,} tokens.",
                             f"Limits checked: {prices.LIMITS_CHECKED}."]
                if model in prices.SOURCES:
                    body += [f"API reference: {prices.SOURCES[model]}"]
                body += ["Charged to your OpenAI API key, separately from a ChatGPT subscription.",
                         "TCP API restrictions still apply, including no subagents or ultra effort."]
            else:
                body += ["Uses your ChatGPT subscription. API token prices do not describe subscription usage."]
            if not model:
                body = ["Uses Codex's configured default. The actual model may only be known when the chat starts.",
                        "Effort and limits follow that model. No specific model identifier is selected."] + body
        else:
            model, label = choice
            if provider == "claude":
                body = ["Uses Claude Code's configured default; the actual model is known when the chat starts."
                        if not model else CLAUDE_DESCRIPTIONS.get(model, "No description available."),
                        "Identifier is a family alias, not a pinned model version." if model else
                        "No specific model identifier is selected.",
                        "Effort choices: low, medium, high, extra high, max. Models that do not support them ignore them.",
                        "Higher effort can take longer and use more tokens.",
                        "Context window and maximum output: depend on the resolved model; not reported here.",
                        "Inputs: depend on the resolved model and TCP's attachment support.",
                        "API prices: depend on the resolved model; consult TCP's API estimate before sending."
                        if billing == "api" else "Uses your Claude subscription and its model allowances.",
                        "These built-in choices are filtered by billing and the last known subscription plan.",
                        f"Reference: {CLAUDE_SOURCE}", f"Explanation checked: {CLAUDE_CHECKED}."]
            else:
                body = ["Model offered by the latest Copilot chat saved here." if model else
                        "Uses Copilot's configured model. The actual model is known when the chat starts.",
                        "Request multiplier: shown in the model's name when Copilot supplies it.",
                        "Uses requests from your GitHub Copilot plan; account policies may restrict access.",
                        "Description, context window, output limit and supported inputs: not reported here.",
                        "Effort: Copilot's own setting.",
                        "Source: Copilot ACP session configuration saved by TCP; it may be out of date."
                        if model else "Source: Copilot's configuration, resolved when the chat starts. TCP supplies this default entry."]
        if model and provider != "claude":
            body.insert(0, comparison(model))
        body += [EFFORT_GUIDANCE, MISSING_MODELS]
        result.append(ModelDetails(model, label, f"{label}\nIdentifier: {model or 'Provider default'}\n\n" + "\n\n".join(body)))
    return tuple(result)
