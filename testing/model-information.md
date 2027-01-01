# About Models acceptance

Use the numbered test build in START-HERE.md. Automated results and raw evidence belong in
that build's acceptance folder. A pass below needs evidence; unrun steps stay marked not run.

## Acceptance criteria

1. Missing announced model: About models explains provider/CLI availability, billing, plan,
   sign-in, policy, rollout and cache limitations. It distinguishes a public catalog from the
   choices TCP can execute. Claude shows Claude Code's own list: each alias's version, its effort
   levels and pinned older versions; Copilot explains
   its saved list and how opening a chat obtains new choices; Codex can fetch without a prompt.
2. Model choice: Claude families have distinct task examples; Codex retains provider descriptions;
   known exact models have sourced, dated task guidance. Unknown models explicitly lack a verified
   comparison. No speed/cost/ranking is invented from a new identifier.
3. Effort: explanations distinguish reasoning budget from care or diligence, describe response
   time and usage tradeoffs, give simple and difficult task examples, explain provider defaults,
   and avoid claiming equivalence between models' levels.
4. Billing: every choice belongs to the selected route. Subscription usage is not described by API
   prices. API prices/limits retain their dates and expiry checks. Dated fallback choices are not
   called live provider data. Maximum input is not relabeled as a combined context window.
5. Refresh: a fresh, owned Codex discovery connection is used without restarting active chats.
   Provider cache/bundled data can still be returned; the read timestamp is not an upstream
   publication timestamp. No chat or inference is started, and no provider software or price table is silently
   updated. Keep draft, folder, title, permissions, model ID and effort value across reorderings.
   A removed selected model requires an explicit replacement. Failures retain the usable list.
6. Async lifecycle: late responses cannot touch a destroyed window, overwrite another provider's
   choices, reverse the user's latest browsing selection, or win over a newer request.
7. Accessibility: every control has a name and role; Tab and Shift+Tab reach the list, details,
   status and buttons. Arrows select and update details. Escape returns focus to About models.
   Enter while reading closes without choosing a model. Refresh has an announcement and status; its button keeps focus and repeated presses are ignored
   while a request is in progress. In Orca, read down from the model name to hear the description.
8. Packaging: all four platform builds contain the explanation module; built-app smoke tests
   import it. Visual layouts fit in light and High Contrast; CI covers native platform APIs.

## Keyboard walkthrough

Setup: run the build's Windows portable executable in the test VM. For personal listening checks,
run the same build with JAWS or NVDA; for VoiceOver use its Mac build. A signed-in provider is
needed only for real live discovery. New Session requires an installed provider CLI; reading
Claude's list comes from Claude Code's initialize answer, which sends no message; without Claude
   Code the built-in choices are shown.

1. Open File, New Session (Ctrl+N). Choose a provider. Check that Model says which version each
   Claude model is ("Opus (currently Opus 5.5)") once the list arrives. Press Alt+L (or Tab from Model
   to About models and press Space). Expected: About models dialog; Models list is focused, with the current choice.
2. Arrow through at least three choices. Tab to Model details. Expected: the selected name and
   identifier, task guidance or an explicit unknown, effort explanation, limits and billing facts.
   Use normal reading keys and select/copy text. Listen for the named read-only field.
3. Tab to List status, Use selected model, Refresh model list, Close, then round to Models.
   Shift+Tab back through every stop. Expected: every control is reachable and clearly named.
4. Refresh. Expected: progress is announced, the UI responds, then source/freshness or a clear
   failure is announced. Claude asks Claude Code again; Copilot rereads its saved list;
   Codex fetches its selected billing route. Refresh does not send a first message.
5. Press Escape. Expected: New Session remains open, focus is on About models, and the draft
   and model are unchanged. Reopen, choose another model and press Use selected model.
   Expected: New Session's Model changes, with supported effort choices; no chat starts.
   For Claude, choose Haiku 4.5 (a pinned version): Model shows Haiku 4.5 and Effort reads Not
   offered for this model. On a plan without Fable, no Fable version is listed.
6. Reopen and press Enter while reading details. Expected: dialog closes without applying a
   different model. New Session stays open. Escape cancels New Session.
7. With a configured API key, repeat for API credits. Expected: dated prices or price unknown,
   key-specific route, no subscription pricing claims. Never send a paid test prompt for this check.

## Checks requiring a person or an account

Automated native focus checks do not prove that speech is comfortable or task guidance is useful.
A person can listen for concise names, successful focus return, understandable refresh messages,
and whether the descriptions help choose between models. JAWS/NVDA listening and VoiceOver speech
quality must be marked not heard until performed. Exact model entitlement and billing-route
availability depend on the account used; report which real discovery paths ran without credentials
or conversation content in the evidence. Do not claim untested accounts passed.
