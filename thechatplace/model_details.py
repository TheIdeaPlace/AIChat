"""What About models says about each model (#843), without a window toolkit.

Which models are offered comes from the provider (Claude Code's
``initialize``, Codex's model/list, Copilot's saved list); this module only
describes them. It never adds a choice, and what a provider didn't report is
left out rather than guessed.
"""
from dataclasses import dataclass
import re

#: Said once, at the end of every model's details.
EFFORT_GUIDANCE = (
    "About effort: more effort means more thinking before the answer, so it's slower and uses "
    "more of your plan or credits. It doesn't guarantee a better answer. Low suits a quick "
    "question or small edit; high suits a hard bug or a plan with many steps. Levels are each "
    "model's own: high on one model isn't the same as high on another.")

CLAUDE_DESCRIPTIONS = {
    "opus": "For complex reasoning tasks.",
    "sonnet": "For everyday coding tasks.",
    "haiku": "For simpler tasks where speed matters.",
    "fable": "For difficult, long-running tasks.",
}
_EFFORT_WORDS = {"xhigh": "extra high"}

COMPARISON_CHECKED = "2026-12-03"
#: Exact identifiers only: a new model doesn't inherit an older one's line.
#: From GitHub's model comparison (docs.github.com, Copilot, AI models).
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

OPENAI_CHECKED = "2026-12-04"
#: OpenAI's own model pages: (what it's for, marked deprecated when checked).
OPENAI_GUIDANCE = {
    "gpt-5-nano": ("For short summarization and classification tasks.", True),
    "gpt-5.4-nano": ("For classification, extraction and ranking tasks.", True),
    "gpt-5.4-mini": ("For efficient, high-volume coding tasks.", False),
    "gpt-5.5": ("For complicated coding and professional work.", False),
}


def comparison(model):
    """A dated line on what ``model`` suits, or "" when none is known."""
    from .openai_prices import SOURCES
    base = SOURCES.get(model, "").rsplit("/", 1)[-1]  # dated snapshots: their model's page
    if base in OPENAI_GUIDANCE:
        task, deprecated = OPENAI_GUIDANCE[base]
        return (f"Suited to: {task}" + (" OpenAI marked it deprecated." if deprecated else "")
                + f" (OpenAI, checked {OPENAI_CHECKED}.)")
    if model in MODEL_GUIDANCE:
        return f"Suited to: {MODEL_GUIDANCE[model]} (GitHub's comparison, checked {COMPARISON_CHECKED}.)"
    return ""


def _efforts(levels):
    return ", ".join(_EFFORT_WORDS.get(level, level) for level in levels)


@dataclass(frozen=True)
class ModelDetails:
    model: str
    label: str
    text: str


def _claude(model, billing, catalog):
    found = next((m for m in catalog if m.value == model), None)
    family = re.sub(r"^claude-|-.*$", "", model) if model else ""
    lines = []
    if found is not None:
        if found.resolved and found.resolved != model:
            from .claude_cli import model_spoken
            lines.append(f"Currently: {model_spoken(found.resolved)} ({found.resolved}).")
        if found.description:
            lines.append(f"Claude Code says: {found.description}")
        lines.append(f"Effort: {_efforts(found.efforts)}." if found.efforts
                     else "Effort: not offered for this model.")
        lines.append("Fast mode: " + ("yes." if found.fast_mode else "no.")
                     + " Thinking can be turned off: " + ("yes." if found.thinking_off else "no."))
    else:
        if family in CLAUDE_DESCRIPTIONS:
            lines.append(CLAUDE_DESCRIPTIONS[family])
        lines.append("Claude Code's own list hasn't been read, so its version and effort "
                     "levels aren't known here.")
    if not model:
        lines.append("Claude Code's default: whichever model your Claude Code setting chooses.")
    elif model in CLAUDE_DESCRIPTIONS:
        lines.append(f"Always the newest {model.capitalize()}: the version can change "
                     "when Claude Code updates.")
    else:
        lines.append("A pinned version: it stays the same when newer ones come out.")
    lines.append("Charged to your API credits, at that model's price." if billing == "api"
                 else "Uses your Claude subscription's allowance.")
    return lines


def _codex(choice, billing):
    from . import openai_prices as prices
    model = choice.model
    lines = []
    if not model:
        lines.append("Codex's default: whichever model Codex is set to use. "
                     "Which one is known when the chat starts.")
    else:
        if choice.description:
            lines.append(f"Codex says: {choice.description}")
        if choice.efforts:
            default = (f" (default {_efforts((choice.default_effort,))})"
                       if choice.default_effort and choice.catalog_source != "dated" else "")
            lines.append(f"Effort: {_efforts(choice.efforts)}{default}.")
        if choice.input_modalities:
            lines.append(f"Takes: {', '.join(choice.input_modalities)}.")
        if choice.catalog_source == "dated":
            lines.append(f"From TCP's own API price table (checked {prices.PRICE_DATE}), "
                         "not Codex's list.")
    if billing == "api":
        if prices.is_priced(model):
            rates = prices.require_price(model)
            lines.append(f"API price per million tokens: input ${rates[0]}, cached input "
                         f"${rates[1]}, output ${rates[2]} (checked {prices.PRICE_DATE}).")
        elif model:
            lines.append("Price not known: each message asks first, and dollar limits "
                         "can't stop it.")
        if model in prices.TOKEN_LIMITS:
            most_in, most_out = prices.TOKEN_LIMITS[model]
            lines.append(f"Largest input {most_in:,} tokens; largest output {most_out:,} "
                         f"(checked {prices.LIMITS_CHECKED}).")
        lines.append("Charged to your OpenAI API key, not your ChatGPT subscription.")
    else:
        lines.append("Uses your ChatGPT subscription.")
    return lines


def _copilot(model):
    if not model:
        return ["Copilot's default: whichever model Copilot is set to use. "
                "Which one is known when the chat starts."]
    return ["Offered by Copilot to the latest Copilot chat here.",
            "Uses requests from your GitHub Copilot plan; a multiplier in the name, "
            "such as 0.5x, is what each request counts as.",
            "Effort is Copilot's own setting."]


def _muse(model, tiers, default):
    """Muse Code's models (#701): what model/list says, nothing guessed."""
    if not model:
        return ["Muse Code's default: whichever model Muse Code's own settings choose. "
                "Which one is known when the chat starts.",
                "Effort offers the levels every listed model takes."]
    from .providers.muse import EFFORT_LABELS  # as New Session's Effort says them
    lines = ["Offered by Muse Code to your Meta account."]
    if tiers:
        levels = ", ".join(EFFORT_LABELS.get(t, t) for t in tiers)
        lines.append(f"Effort levels: {levels}" + (f"; its default is {EFFORT_LABELS.get(default, default)}."
                                                    if default else "."))
    else:
        lines.append("Muse Code lists no effort levels for it.")
    return lines


def describe_models(provider, billing, choices, catalog=()):
    """Details for exactly the caller's choices, default entry included.
    ``choices``: CodexModel for Codex, (value, label) for Claude and
    Copilot, (value, label, tiers, default tier) for Muse Code.
    ``catalog``: the ClaudeModel tuple Claude Code listed."""
    result = []
    for choice in choices:
        if provider in ("codex", "codex-api"):
            model, label = choice.model, choice.label
            lines = _codex(choice, billing)
        elif provider == "muse":
            model, label, tiers, default = choice
            lines = _muse(model, tiers, default)
        else:
            model, label = choice
            lines = _claude(model, billing, catalog) if provider == "claude" else _copilot(model)
        line = comparison(model) if model and provider != "claude" else ""
        if line:
            lines.insert(0, line)
        heading = f"{label}\nIdentifier: {model or 'none (the default)'}"
        result.append(ModelDetails(model, label, heading + "\n\n" + "\n".join(lines)
                                   + "\n\n" + EFFORT_GUIDANCE))
    return tuple(result)
