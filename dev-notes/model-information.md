# Model information in New Session

Acceptance criteria: explain missing announced models, distinguish choices by use, explain effort
as a time/usage tradeoff, preserve billing and form choices, handle outages and stale replies,
and provide keyboard and screen-reader access across all supported platforms.

Discovery never sends a prompt. Codex uses the existing model/list adapter for the selected
billing route. Optional descriptions and explicit input modalities now survive parsing. Claude
retains its billing/plan-filtered aliases; no new model IDs or changed entitlement policy are
inferred from documentation. Copilot uses ACP session configOptions and the existing saved list;
refresh rereads that list rather than creating an otherwise unwanted session. This does not use
the unrelated Copilot SDK model-list API. Model list refresh does not install provider software,
update TCP, or download new price tables. A future independent metadata-update mechanism needs
its own design for trusted sources, expiry, cache and offline failure.

Research checked 2026-12-03:

- https://code.claude.com/docs/en/model-config — alias behavior and family task guidance.
- https://docs.github.com/en/copilot/reference/ai-models/model-comparison — task comparisons
  for exact supported identifiers. Unrecognized IDs do not inherit another model's comparison.
- https://agentclientprotocol.com/protocol/v1/session-config-options — session configuration,
  not a global model discovery request.
- https://developers.openai.com/api/docs/models/gpt-5.4-mini — efficiency/latency tradeoffs.
- https://developers.openai.com/api/docs/models/gpt-5.5 — advanced reasoning and effort choices.

Runtime descriptions and dated explanatory data are separate from availability. API prices
reuse openai_prices and its expiry policy; this feature does not revise billing data. API maximum
input is labeled as input, never relabeled as a combined context window. Defaults make no claim
about a concrete model until execution resolves them. Unknown limits remain unknown.

Tests: tests/test_model_details.py, test_codex_models.py, test_ui_model_details.py;
visual surfaces about-models, about-models-codex, about-models-copilot, about-models-api;
Orca keyboard steps in tools/orca_speech.py. Existing New Session surfaces cover the new button.


Additional exact-model API guidance checked 2026-12-04 UTC: gpt-5-nano (summarization/
classification), gpt-5.4-nano (classification/extraction/ranking), gpt-5.4-mini (efficient coding),
and gpt-5.5 (complex professional work), on their official SOURCES pages. The two nano pages
were marked deprecated, so the explanation notes that dated status instead of recommending
these older models for general new work. This feature does not change the API default or prices.


Catalog discovery now uses a short-lived connection registered with the owning ManagedCodexConnection.
It preserves the exact executable/factory (including API route home and credential checks), does
not replace history or turn connections, and is closed on success/failure or provider shutdown.
This avoids reusing an older in-memory discovery snapshot. Codex may still use its own disk cache
or bundled catalog; the UI read timestamp does not claim upstream network freshness. User reports
of missing 6.2 models motivated this distinction; fresh real subscription/API discovery returned
6.2 Sol and Astra, but the exact cause in a user's earlier running server is not asserted.

Upstream cache policy reference: https://github.com/openai/codex/blob/main/codex-rs/models-manager/src/manager.rs
and https://github.com/openai/codex/blob/main/codex-rs/app-server/src/models_refresh_worker.rs.
