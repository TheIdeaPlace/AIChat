# Usage and Spending (Ctrl+Shift+4)

Written 2026-12-21 against origin/main (0.6.8 open). Stage 1 is built; the original spec (its
working name was "Cost") follows the decisions and the contract, kept as research.

## The owner's decisions (final, 2026-12-21)

1. **Name:** "Usage and Spending", on the Tools menu and as the dialog's title.
   Ctrl+Shift+4 on Windows and Linux; Cmd+Option+4 on a Mac, where Cmd+Shift+4 takes a
   screenshot (`commands.Command.mac_key`, `commands.default_key`).
2. **Claude subscription limits:** saved from each turn's `rate_limit_event`
   (`MainFrame._note_limits` → `usage_sources.save_claude_report`, into `usage-reports.json`) so
   they survive a restart, and shown with their age. A **Check Claude now** button runs one tiny
   subscription turn (`claude_usage_check.py`): `claude -p` on Haiku, a one-word prompt, no
   tools, no MCP, no hooks, `--no-session-persistence`, in `<app data>/usage-check`.
   - It says before it runs that it uses a little of the plan's limit (and, when the last report
     said turns are charged to usage credits, that it may be charged to them).
   - It's an ordinary subscription `TurnRunner`, so every claude_cli invariant holds: stripped
     environment, abort on an API-key credential source, never `--bare`, never a resume.
   - Its session isn't written (`--no-session-persistence`), so it never appears in the list.
3. **Promotional API credit:** a starting balance per API ledger (Claude API, OpenAI API), with
   an amount and a start date, in `credit-balances.json`. The row reads "About $X left of $Y,
   from spending recorded in The Chat Place since <date>. Spending outside The Chat Place isn't
   counted." It's settled spending from local midnight of the start date on, across Resets,
   corrections included (`SpendLedger.spent_since`); a damaged ledger gives no estimate. The
   spending limits in Tools, API Keys are unchanged.
4. **No Admin API keys.** The app never reads a provider's credential files and never calls
   undocumented endpoints with their tokens.

The dialog is modal, as Usage and Context and API Keys are: it's opened to read and closed, and
nothing in the main window needs to change while it's open.

## The contract (`thechatplace/providers/usage_figures.py`)

The window knows no provider by name. A provider adds its figures by registering a source:

```python
from thechatplace.providers import usage_figures

class MySource:
    id = "muse-plan"            # stable, never shown
    name = "Muse plan"          # the group's heading row

    def figures(self, now):     # on a worker thread; [] when not set up (no group)
        return [usage_figures.Figure(self.name, "Weekly limit", "40% used", share=0.4,
                                     source=usage_figures.SOURCE_SAVED, as_of=saved_at,
                                     origin="your last Muse turn")]

usage_figures.register(MySource())
```

- `Figure`: provider (group name), label, value text, share 0 to 1 where there is one, period,
  source (`SOURCE_LIVE`, `SOURCE_SAVED`, or `SOURCE_RECORDS` for the app's own ledger), as-of
  time, origin (for a saved figure, where it came from), and `note`, which replaces the
  source-and-age words. The row is "Label period: value. Source words."
- Optional `actions(now)` returns `FigureAction`s (id, label with its access key,
  `uses_plan_limit`, `warning`), and `run_action(action_id)` runs one, blocking, on a worker
  thread, returning what to say. The window makes a button for each as it opens, so the Tab
  order never changes under you, and asks first when `uses_plan_limit`.
- Optional `starting_balance = True` puts the source in Set Starting Balance; its figures read
  `usage_figures.starting_balance(source.id)` and `balance_text`.
- Optional `live_figures(now)`: figures read live without a loaded chat. When a source has it,
  the window's read uses it, falling back to `figures(now)` if it raises. **This is stage 2's
  hook** for Codex (`account/rateLimits/read` from a standing app-server connection) and Copilot
  (`account.getQuota`).
- Saved reports: `save_report(key, payload)` and `load_report(key)` keep a provider's latest
  report in `usage-reports.json` with its time; a damaged file or entry reads as none.
- `tests/test_usage_figures.py` and `tests/test_ui_usage_spending.py` register a fake provider
  and check it appears in the view with no other change.

Built-in sources (`usage_sources.py`): `ClaudePlanSource`, a `LedgerSource` each for the Claude
and OpenAI API ledgers, and a `SavedReportSource` each for Codex and Copilot, which keep the raw
report from their last read in a chat (`codex_usage._read_report`,
`copilot_usage.read_usage_lines`) and word it again on each look, so reset times stay right and a
passed reset says "reset since".

## Stage 2 (not built)

Live Codex and Copilot reads without a loaded chat (`live_figures`), listening for Codex's
`account/rateLimits/updated`, Codex `credits` when sent, and rows replaced in place as reads
finish. A Muse Code provider (#701) registers its own source.

---

# The original spec

## What it is

One window, opened from anywhere with **Ctrl+Shift+4** (the $ key on a US keyboard), that lists every usage figure The Chat Place can get, for every provider, whichever chat is loaded. Each figure says what period it covers and whether it is live or saved, and how old. It replaces chasing four places; it does not replace Usage and Context (Ctrl+Shift+U), which stays about the loaded chat.

## The figures

| Provider | What it is | Source | Live or saved | How fresh | Cost to fetch | TCP has it today |
|---|---|---|---|---|---|---|
| Claude plan | Share of the 5-hour limit, the weekly limit, weekly per-model limits (Opus, Sonnet, Fable), and reset times | `rate_limit_event` in each `claude -p` turn (`usage.py`, `MainFrame._limits`, `_fable_limits`) | Saved from the last Claude turn TCP ran | As old as that turn. Held in memory only, so lost on restart | Free to read. A fresh figure needs a turn, which uses plan usage | Yes, in Usage and Context, this run only |
| Claude plan | Usage credits in use ("turns are now charged to usage credits") | Same event (`isUsingOverage`, `overage` window) | Saved | Same | Same | Yes |
| Claude API | API spending today, last 7 days, since the total was reset, held for running messages, left of the overall limit, by model, by chat | TCP's ledger, `api-spend.jsonl` and `api-limits.json` (`spend_ledger.py`) | Saved, TCP's own record | Up to the last settled turn | Free (local file) | Yes. Full section only when an API chat is loaded |
| Claude API | Remaining credit balance (promotional or bought) | None. No documented endpoint reads a balance | Can't be had | n/a | n/a | No |
| Claude API | Whole-organization spending, including use of the same key outside TCP | Admin API cost report (`/v1/organizations/cost_report`) | Live from Anthropic | Daily buckets. The current UTC day isn't in it until it ends | Free, but needs an Admin API key or an org-scoped personal key held by an org admin | No |
| Codex plan (ChatGPT) | Share used of each Codex allowance's short and long windows, with reset times | App-server `account/rateLimits/read` (`codex_usage.py`) | Live | Read when asked | Free. Needs the Codex app-server running and ChatGPT sign-in | Yes, from a loaded Codex chat only |
| Codex plan | Workspace credits | Optional `credits` field of the same response | Live, when sent | Same | Free | No (ignored today) |
| OpenAI API | API spending since reset, held, left of the overall allowance, per chat | TCP's ledger in `openai-billing/` (`openai_billing.py`) | Saved, TCP's own record | Up to the last settled turn | Free (local file) | Yes, from a loaded Codex API chat only |
| OpenAI API | Remaining credit balance | None documented for an ordinary key | Can't be had | n/a | n/a | No |
| OpenAI API | Organization costs | `GET /v1/organization/costs` | Live | Daily buckets | Needs an Admin key, which only an org Owner can create | No |
| Copilot | Premium requests used of the monthly allowance, chat and completions, with reset date | Copilot CLI `account.getQuota` (`copilot_usage.py`), cached 60 seconds | Live | Read when asked | Starts `copilot --headless` for up to 15 seconds. No chat, no requests used | Yes, from a loaded Copilot chat only |
| Copilot | Premium requests by model and their dollar amounts this month | GitHub REST `GET /users/{username}/settings/billing/premium_request/usage` | Live | Not stated by GitHub | Needs a GitHub token with billing read. Only for a plan bought personally | No |
| Claude plan (subscription chats) | What a subscription chat would have cost at API prices | `claude-cost-baselines.json`, `transcript.saved_cost` | Saved | Per chat | Free | Recorded, not shown (issue #962) |

### What each provider can give live, without a turn

- **Claude subscription limits: no documented way.** No `claude` subcommand reports usage (`claude auth status` gives the sign-in only). `/usage` isn't among the commands that work with `-p`. The status line's `rate_limits.five_hour` and `seven_day` fields arrive only "after the first API response in the session", and only in an interactive terminal. The SDK's `rate_limit_event` comes with a turn. The `unifiedWindows` detail TCP reads is not in the documented `SDKRateLimitEvent` type; it is observed, and read defensively. Claude Code keeps a last-known copy on this machine (shown by `/usage` as "Showing last-known usage"), but its location and format are undocumented. The only other routes are Claude's credential files or an undocumented endpoint with Claude's tokens, which TCP must never use. So the honest options are the last turn's figure, or a deliberate small turn that uses a little of the limit it measures. Sources: code.claude.com/docs/en/statusline, /costs, /cli-reference, /headless, /agent-sdk/typescript.
- **Claude API:** an ordinary key can't read a balance or spending. The cost report needs an Admin API key. "An individual Claude Console account can't create an Admin API key" until it sets up an organization in Console settings. An org-scoped personal key held by an org admin also works. For one person, that means making an organization and a second, more powerful key. Data is daily and lags. Source: platform.claude.com/docs/en/manage-claude/usage-cost-api, /admin-api, /api-keys.
- **Codex app-server:** `account/rateLimits/read` is documented ("fetch ChatGPT rate limits") with `rateLimits` and `rateLimitsByLimitId`, each with `primary` and `secondary` windows (`usedPercent`, `windowDurationMins`, `resetsAt`). `credits` appears "when the server returns remaining workspace credit details". The `account/rateLimits/updated` notification fires when limits change; TCP doesn't listen for it yet. `account/usage/read` gives daily token counts (ChatGPT sign-in only). Source: learn.chatgpt.com/docs/app-server.
- **OpenAI API:** no documented balance read. Costs need an Admin key (org Owners only).
- **Copilot:** TCP's route is the CLI's `account.getQuota`, which the CLI's schema marks experimental. GitHub documents a REST premium-request usage report per user; the token permission it needs isn't stated on the page and must be checked before building on it. Usage on a license an organization manages isn't included.

## What the view shows

A dialog titled **Cost** (name to be decided), built on the existing `LinesDialog` so it reads like Usage and Context.

Tab order:

1. **The list** (label "Usage and spending"). Focus starts on its first row. One row per figure, grouped by provider, each group starting with a heading row. A screen reader reads the row text and its position. Example rows:
   - "Claude plan"
   - "Weekly limit 85% used, resets Friday at 3:00 PM. From your last Claude turn, 2 hours ago."
   - "5-hour limit 12% used, resets at 4:00 PM. From your last Claude turn, 2 hours ago."
   - "Claude API credits"
   - "Spent since the total was reset on December 1: $31.40. Left of your $50.00 limit: $18.60. Recorded by The Chat Place; spending elsewhere with the same key isn't counted."
   - "Spent today: $2.10. Last 7 days: $14.75."
   - "Codex plan"
   - "5-hour limit 40% used, resets at 6:10 PM. Read just now."
   - "OpenAI API credits"
   - "Copilot"
   - "Premium requests 62% used (186 of 300), resets January 1. Read just now."
   - A row for anything not available, in words: "Codex plan: not signed in to ChatGPT in Codex."
2. **Refresh** button (Alt+R). Reads the live figures again.
3. **Copy** button: copies the selected row; Ctrl+C in the list does the same, Ctrl+Shift+C copies all (as the existing dialog does).
4. **Close** (Escape).

Providers the user hasn't set up don't get a group, so the list stays short. Detail by model and by chat stays in Usage and Context; this view gives totals.

## Refresh

- **On open:** saved figures show at once. Live reads (Codex, Copilot) start in the background. Their rows say "Codex plan: reading." The dialog never waits on them.
- **When a read finishes**, its rows are replaced in place. Focus stays on the same row number, and nothing is spoken per row, so arrowing isn't interrupted. When all reads finish, the status bar says "Usage read." A failed read says so in its row: "Copilot: couldn't read usage. Check Copilot CLI sign-in." This needs checking with JAWS and NVDA, since a list changing under focus can be read twice.
- **Claude plan figures** are updated whenever any Claude turn reports them, as now. New: TCP saves the latest report with its time to its own folder (`usage-reports.json`), so it survives a restart. A figure whose reset time has passed is shown as "reset since; not known until the next Claude turn", never the old number.
- **Age** is said in words, from the saved time: "Read just now", "From your last Claude turn, 2 hours ago", "From your last Claude turn yesterday at 9:40 PM". Ledger figures say "Recorded by The Chat Place" and the date of the last reset.
- **Refresh** repeats the live reads. It never starts a Claude turn unless the owner chooses that (decision 2).

## What it can't do

- **It can't read Claude's weekly percentage without a turn.** The figure is as old as your last Claude turn in TCP. Turns in the desktop app or the terminal don't update it.
- **It can't read remaining API credit, promotional or bought,** for Claude or OpenAI. The closest honest figure is what TCP has recorded since a starting point you give. TCP already has this shape: set the overall limit to your promotional balance and Reset on the day the credits started, and "left of your limit" is your estimate of what's left. It misses anything spent with the same key outside TCP. The view says so in that row.
- **It can't see spending outside TCP** without an Admin key, and even then only by the day, a day late.
- **Copilot through the CLI is experimental** and may stop working with a CLI update; the row then says it isn't available.

## Decisions for the owner

1. **The keyboard shortcut on a Mac.** Cmd+Shift+4 is the system screenshot key. Recommended: Ctrl+Shift+4 on Windows and Linux, Cmd+Option+4 on a Mac. Other: no Mac shortcut, menu only.
2. **Refreshing Claude plan limits.** Recommended: never spend usage; show the last turn's figure and its age. Other: a "Check Claude now" button that runs a tiny turn on the cheapest model, saying first that it uses a little of the limit.
3. **Promotional credit balance.** Recommended: reuse the overall limit and Reset (no new setting), and word the row as "left of your limit". Other: a separate "starting balance and date" field in API Keys, kept apart from the safety limit.
4. **Admin keys for whole-account spending.** Recommended: not now; revisit if the ledger's gap matters. Other: an optional Admin key field for Claude and OpenAI, stored in Credential Manager.
5. **Name.** Recommended: "Usage and Spending" on the Tools menu. Others: "Cost", "Money".

## Build plan

**Stage 1 (fits 0.6.8):** a new Tools menu command in `commands.py` with Ctrl+Shift+4, a `CostDialog` built on `LinesDialog`, and a `cost_view.py` that gathers lines without wx. Claude plan rows from `_limits` with the time they arrived (new), the Claude API ledger totals, the OpenAI ledger totals, and a short "isn't available" row for each live source not yet wired. Save the Claude report to `usage-reports.json`. Tests for the line builder (ages, reset passed, missing figures). README, `ui_text.SHORTCUTS`, docs, a probe surface in `tools/ui_probe.py`, and a VM keyboard walk.

**Stage 2:** live Codex and Copilot reads from the view without a loaded chat (account-level calls on the backends rather than `usage_lines(session)`), background loading with in-place row updates, the Refresh button, and Codex `credits` when sent. Listen for `account/rateLimits/updated` to keep Codex rows current. Orca step in `tools/orca_speech.py`.

**Stage 3, if decided:** decision 2's "Check Claude now", decision 3's starting balance, decision 4's Admin keys, Copilot's REST report.

**Later:** once #962 ships, one row per period, "Subscription chats would have cost about $X at API prices this week; you aren't charged this," taken from #962's figure, never recomputed here and never added to API spending. #962 owns per-chat display and wording; this view only totals it.
