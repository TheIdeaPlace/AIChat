# Muse Code: session discovery and read-only history

Second milestone; no issue number assigned. The plan below is implemented in
this checkout, with validation limits recorded at the end. Builds on
[Muse onboarding](muse-code-onboarding.md).

## Outcome

Existing Muse conversations appear in the shared session list and can be read
through the existing conversation controls. Opening or refreshing a conversation
must not start a turn, request workspace trust, execute tools or change Muse's
history. New chats and execution remain a later milestone.

## Work order

1. **Verify the history interface first.** Inspect the official protocol and
   installed Muse 1.4.18 behavior for session listing, pagination, history reads,
   stable identity, timestamps, archived sessions and status. Establish whether
   those operations are available without authentication and whether reading
   requires a session load/resume with side effects. Use synthetic conversations
   in a disposable workspace; record evidence without private history. Do not
   assume Codex-shaped methods or parse undocumented storage as a fallback.
   If no side-effect-free read interface exists, record that blocker before
   implementing discovery.
2. **Add a dedicated history connection.** Preserve the account connection's
   strict account-only method allowlist. Reuse safe process/framing primitives
   where appropriate, but give history its own verified method allowlist and
   lifecycle. Bound frames, pagination, request times and shutdown; fail safely
   on incompatible schemas, malformed responses and process exit. No account
   polling, browser offers or login prompts from background discovery.
3. **Implement the provider and reader.** Add a Muse adapter under
   `thechatplace/providers/`, using `Snapshot`, `SessionInfo`, `Transcript` and
   the conversation-provider contracts. Map native IDs to provider-qualified
   identities; do not infer TCP ownership from an external session. Preserve
   message order, roles and readable tool/error content. Unknown records must
   not crash the reader or imply supported actions. Use status unavailable
   unless Muse establishes a fresh live state.
4. **Integrate existing discovery and presentation.** Register through
   `SessionController` and the existing discovery registry. Audit provider
   selectors, filters, labels and settings for hard-coded provider lists.
   Enable reading only: send, create, stop, fork, delete, approvals and other
   unsupported operations stay unavailable. Do not add Muse to
   `RUNTIME_PROVIDERS` as a shortcut (the execution milestone later added it,
   behind ownership checks). Reuse the session list and conversation
   controls, preserving selection and focus during background refresh.
   Name the provider Muse Code and provide a keyboard-readable explanation
   that replies must be made in Muse Code. Preserve the existing Enter-to-open
   and return-to-list workflow. Do not guess whether a session originated in
   a terminal or editor when the protocol cannot establish its source.
5. **Handle failure and recovery.** Keep healthy providers usable when Muse
   is missing, signed out, incompatible or unavailable. Retain cached rows as
   stale using the existing discovery behavior; distinguish an outage from an
   empty session list. Provide safe persistent status and a concise announcement
   when a failure first occurs. A successful refresh clears it. Retry must not
   repeatedly speak the same error, steal focus or expose raw protocol errors.
6. **Validate and document.** Write failing synthetic tests before each
   implementation slice. Cover pagination, malformed/unknown records, duplicate
   IDs across providers, empty/missing history, outages and recovery, late
   callbacks, shutdown and explicitly denied write operations. Run focused
   provider/controller/UI tests, then the full suite. Update README, generated
   guides, open release notes, smoke imports and a manual history testing guide.

## Acceptance criteria

- A synthetic Muse conversation can be listed, opened, read, refreshed and
  reopened after restarting The Chat Place, without creating or running a turn.
- All discovered Muse sessions remain externally owned and read-only, with no
  route into another provider's runner or storage.
- Multiple pages load without silent truncation or unbounded loops; a partial
  failure is distinguishable from complete history.
- Missing or unavailable Muse does not block startup, other providers or app
  shutdown. Late results cannot replace another conversation or reach a closed
  window. Unknown live state cannot trigger a false finished-turn announcement.
- Keyboard navigation, existing conversation reading, copy and focus restoration
  work with NVDA and JAWS. User-reported passes are recorded separately from
  tests.
- Any new status/error notice uses the application's native OK-dialog pattern;
  persistent read-only history remains in the normal conversation controls.
- Changed visual states have probe coverage and reviewed light/High Contrast
  screenshots; real keyboard walkthrough, Mac checks and Linux Orca CI are
  recorded separately. No screenshot means no visual-pass claim.

## Boundaries and remaining onboarding evidence

Real browser sign-in has not yet been recorded as verified. Include successful
sign-in and recheck in end-to-end history validation wherever authentication is
required; backend work with synthetic responses can proceed independently.
The later conversion of status notices to native OK dialogs also still needs
live screen-reader confirmation. Existing manual menu-flow passes remain valid
for the paths actually tested.

Owned Muse chat creation, streaming replies, cancellation and permissions were
deferred to the execution milestone, which has since implemented and natively
checked them ([muse-code-execution.md](muse-code-execution.md)). Model
selection, attachments and file changes remain deferred.

## Starting implementation locations

- `thechatplace/providers/base.py`: discovery and reader contracts/capabilities.
- `thechatplace/providers/discovery.py`: provider isolation and stale snapshots.
- `thechatplace/session_controller.py`: routing and identity/ownership boundary.
- `thechatplace/sessions.py`: listed versus runtime providers and labels.
- `thechatplace/muse_account.py`: existing account-only connection boundary.
- `thechatplace/platform_paths.py`: native executable and process management.
- `thechatplace/ui/main_frame.py`: provider setup and existing conversation UI.

## Implementation and protocol evidence

`providers/muse_connection.py` owns a lazy, read-only host with a method
allowlist containing only session/list and session/read. AccountConnection's
separate allowlist remains unchanged. Native executable/version verification
precedes serve startup. MSP envelope schema 1 and both fingerprints must match
one of the installed, verified Muse builds (`VERIFIED_SCHEMAS` in
`providers/muse_connection.py`):

- 1.4.18 stable: `sha256:77dda18550adef14e257b015fe4e6490b722723f7d526df5ba4867939fff68a3`.
- 1.4.18 experimental: `sha256:43a76702a69cdfe355db9edac2c7efdc8f75ae40daaae28789ad1d6ec68c3603`.
- 1.4.20 stable: `sha256:283b1b125dcc9172928fb5d6711a92a353796d030a7c186988ed527a13cf07f0`.
- 1.4.20 experimental: `sha256:c2f9255c3e027d8c167a64f638429655f2121d5b28d7b5f6b5da437a99dbe57a`.
- 1.4.24 stable: `sha256:b7fb9137267aa35c92424df37a5ac56287006a0e546b197bf0930d593fecbdb1`.
- 1.4.24 experimental: `sha256:a9f08f8960b531bf661b54c4a48f8fc3968f7af508a70e16c821ee553e06a8ed`.
- 1.4.25 stable: `sha256:6bf518067b065a503ea7d4f081a44fc056b532cf4b362a1894024863b25fb2aa`.
- 1.4.25 experimental: `sha256:47a1c9ffd261dc7b0ca216aff5864e1b5bd33a52a7d9c4bc1897e4e3f3d98753`.
- 1.4.28 stable: `sha256:ae5eb5f0dea7d3019da71f157f9e703120d4d43648fdd367bef9d15218e21ed5`.
- 1.4.28 experimental: `sha256:1ba3f8029685a56a7c39c2154bc03a19806cf2849b9bf3896c0257baaf134ba4`.
- 1.5.0 stable: `sha256:933b5a50660e6538ab1c9614b01adcce2f8e0659bfa1c6d6fd9edfbc8a1da391`.
- 1.5.0 experimental: `sha256:0251a12c0c7b246b76f8c1b12ab28387707090f6f53dd30ae58ab9823ebaba53`.
- 1.5.1 stable: `sha256:33703b4303bfe0605a52bb2b29607a34709f1cc25acc4e429b320079c97759d2`.
- 1.5.1 experimental: `sha256:25544b836f94c986c64e57467dbcd5b09c1db58aaba0e863dab51f479b2aa9cf`.
- 1.5.5 stable: `sha256:3021e84b1e324a9e5b68e24ad3434460aaee7c2c767f0bfe8fc862901f4b54d1`.
- 1.5.5 experimental: `sha256:845735969780366b80decce70a18c0a78ac69dee5123489489304354fae309a0`.

1.4.24 (2026-11-20) was checked by exporting both builds' schemas
(`muse schema generate-json-schema`, stable and `--experimental`) and
comparing every method, notification and server request the app uses, with
every definition they reach. Every change is an addition: `skillProvider` (a
client-provided skill source; the app never offers that capability, so it
gets no `skillProvider/*` requests), `Item.terminalRowBeforeItemId`,
`SessionResumeParams.worktree`, `SchemaInfo.compatibilityEpoch`, and a
browser on Computer Use approval facts. `initialize` now reports
`sandboxAvailability`. Natively, the app's own code listed and read history,
and ran an owned Ask me chat through create, send, a shell approval allowed
once, and completion.

1.4.25 (2026-12-05) was checked the same way, both builds' schemas exported
from the installed binaries side by side, every method, notification and
server request the app uses compared with every definition they reach.
Every change is an addition and nothing became required: stable adds
`subagentId` and `parentSubagentId` to `PrunedSubagent` (session/read's
`prunedSubagents`, the sub-agents a compaction pruned); experimental adds
the unused `session/reportClientRecords`, an optional `modelId` and
`config` on `session/fork` (not sent) with `modelIdRefusal` and
`warnings` on its result, and a workflow item's `phasePlan` or
`phasePlanUnreadable`. `rawLog` is still grantable. Natively, with the
app's own unpatched code: history listed (95 chats) and read, an owned Ask
me chat ran through create, send, a shell approval allowed once and
completion, its command listed, and log/page was granted.

1.4.28 (2026-12-08; Muse Code updated itself to it that afternoon) was
checked the same way against 1.4.25. Stable adds `ReleaseCause` (a tool
call's `releaseCause`), `outputRef` on image content, `setupRequired` as a
sandbox-unavailable reason, skill `aliases`, a workflow child's `modelId`,
and `ResumedPrunedSubagent` for session/resume's `prunedSubagents` (the
session/read entry plus `endedWorkflowRunId`; the app reads that list from
session/read, which still uses `PrunedSubagent`). Experimental adds the
unused `computerUse/preview/*` and `plugin/*` methods and their
notifications, `session/runningHooksChanged`, per-tool MCP call policy, a
`sourcePath` on image and video input parts, and `ifBusy` and
`instructions` on session/compact. With `ifBusy` (not sent) compact can
answer `queued`; without it, it still answers `accepted` or `noop`. A
workflow item's `phasePlan` and `phasePlanUnreadable` gave way to
`scriptFacts` and `currentPhase`; the app never read either. `rawLog` is
still grantable. Natively, with the app's own code: history listed (101
chats) and read, an owned Ask me chat ran through create, send, a shell
approval allowed once and completion, its command listed, and log/page was
granted. The first `session/list` on a fresh 1.4.28 host after the update
took 28 seconds, beyond the 15-second limit; every one after, on new
hosts too, took 0.1 seconds. So `session/list` has 60 seconds
(`SLOW_REQUESTS`), and discovery's deadline for the whole list
(`MuseProvider.DISCOVERY_SECONDS`) went from 30 to 90 seconds, to leave
room for the pages after a slow one. Each page is given only the time
left before it, at most the 60, so the list never runs past the 90.

1.5.0 (2026-12-19) was checked the same way against 1.4.28, and its send
paths run natively. Its `compatibilityEpoch` went from 0 to 1, though what
the app uses still works, which is why the epoch doesn't decide whether a
build is read-only. On the stable surface the one breaking change is that
`reasoningEffort` can be null, in `session/reasoningEffortChanged` among
others: the chat's own effort was cleared and the default applies again,
which the app reads as none set (`_standing_effort` returns ""), not as
unknown. `SessionClosedReason` gains `journalError`, which the app doesn't
read. session/compact's answers are `accepted` or `noop` (nothing to
compact, a success, now said as that rather than refused); `queued` and
`steered`, which need `ifBusy` (not sent), are taken as accepted should one
come. Natively, copying a chat after a compaction (Retry, Branch, Continue
Here) was refused with -32023, `forkBoundaryInvalid`, because Muse Code
couldn't read its own record at the cut (`MalformedJsonl`), not because a
turn was running; and an old chat with a log line longer than Muse Code
reads was refused with -32603 (1.4.25 did the same). The app's messages for
both now say what's possible (`_copy_refused`), as a refusal's code is all
it keeps.

1.5.1 (2026-12-21; Muse Code updated itself to it that afternoon) was
checked the same way against 1.5.0. `compatibilityEpoch` went from 1 to 2.
The stable surface only adds: a `sort` on session/list with `appliedSort`
and `otherWorkspacesHaveSessions` on its result, and `reportedModelId` on
`session/tokenUsage`. Experimental drops the `node` fields (`node` on an
approval request and an item, `nodes` and `defaultNode` on session/start,
`nodeRoster` on its result), which the app never sent or read, and adds
optional `reply` on turn/start and turn/steer, `origin` on an input part,
`missingInputAssets` on session/fork with `unavailableInputAssets` on its
result, and the unused `bundledSkills/*` and `plugin/marketplaceList`.
Nothing became required, and every method the app uses is still there.
`rawLog` is still grantable. Natively, with the app's own unpatched code:
history listed (200 chats, a full page) and read, both connections took
1.5.1 as checked, a shell approval was allowed once and the turn completed,
and log/page was granted and rebuilt. A running host listed a chat another
process made, at the top, straight away (`LISTS_NEW_CHATS`), once that chat
had a message: a chat with none isn't listed by any host, a fresh one too,
which doesn't matter here, as the app keeps its own record of a chat it
makes. With the fingerprints added by hand before that, a chat ran through
a question (cancelled and answered), a stopped turn, a steered turn,
read-only with a refused write, compaction and copying. Copying after a
compaction still fails as on 1.5.0 when the chat had a refused write in
read-only before it; that is reported as meta-models/muse-code-sdk#170.

1.5.5 (installed by 2026-12-29, updated by Muse Code itself) was checked the
same way against 1.5.1. `compatibilityEpoch` stays 2, and no method,
notification or server request was removed. The stable surface adds only
`localTrim` on a compaction item and `totalTokens` on a workflow child.
Experimental adds the unused `plugin/reportStarts`,
`session/setApprovalRules`, `plugin/copyStopped` and
`session/hookDiagnostic`; a `toolCallArguments` item kind (a tool call's
arguments as they're written, sent to the app since it opts into
`experimentalApi`; the history reader passes over it, because the `toolCall`
after it is authoritative, where a kind it doesn't know would be counted
unreadable); `discoveryStatus` on a listed session (a chat
whose record Muse Code can't resume: still listed, with no turns, and
refused when opened); `logFormatGeneration` on `initialize`'s result; a
`document` input part; more model-fallback triggers; and `force` on
session/leave (not sent). The one field made required,
`ClientApprovalRuleState.sandboxEscalation`, is in a session's approval
rules, which the app never reads. `rawLog` is still grantable. Natively,
with the app's own unpatched code: history listed (282 chats) and read, an
owned Ask me chat ran through a shell approval allowed once and completion,
log/page was granted and rebuilt, Usage and Context gave its lines, and a
running host listed the new chat. Change Model and Change Effort switched
the chat; Steer reached a running turn, and Muse Code's limit on steered
messages came back as the app's own refusal; Stop cancelled a turn;
compaction completed; Retry, Branch and Continue Here made their copies;
and a read-only chat asked before a write, which was denied, and wrote
nothing. Copies' ids start with `00000000-0000`, as every copy's has.

On one computer, 1.5.1 answered every session/read with `history.mode:
"none"`: `noneReason` "projectionUnavailable" for chats started in the
terminal, "excluded" for one with no turns. Here it reads normally. The
app had called any history it couldn't take "Complete history isn't
available", and the window showed only "Couldn't load this Muse Code chat".
Now a history of "none" raises `MuseNoHistory`, whose text gives the reason
in plain words with Muse Code's own name for it (`NO_HISTORY_REASONS`; a
reason not listed is named only when it's a plain word), and the window
shows and says that text. The session's `probeDegradedReason`
("skippedSandboxUnavailable" there) is about Muse Code's workspace status
check, not the history, so it isn't used.

A build the app hasn't checked (an unknown fingerprint pair on schema
version 1) works as a checked one does, with a warning: `initialize` marks
the connection `verified = False`, and discovery adds the warning
(`Snapshot.provider_notices`, said once by the window and shown in an empty
Muse Code list). It was read-only from 2026-12-20 until point 7 of the
review changed on 2026-12-21: Muse Code updates itself often, so the
preview would have been read-only much of the time, what broke on 1.5.1 on
the computer it was reported from was reading, which read-only didn't cover
(it reads normally on another computer), and what protects you (the billing
check before each send, a refused send giving its text back, Stop and
answers) doesn't depend on the version. Only a version in `BLOCKED_BUILDS`
(by `serverInfo.version`, each with why; empty so far) refuses: the
execution connection refuses `BLOCKED_REFUSED` (starting, steering or
making a chat, compacting, changing its model, effort or permissions) with
`MuseBlockedBuild` before writing anything, and discovery's warning is
`blocked_notice`. Stop, answers and reads still go, so a turn under way is
seen to its end. `compatibilityEpoch` doesn't decide it: 1.5.0 raised it
from 0 to 1 and still works. A different schema
version fails `initialize` with `MuseUnsupportedBuild`, which names the
build from `serverInfo.version` (a plain version number only) and is a
`ShownReason`: discovery says it ("Muse Code 1.4.99 isn't compatible with
this version of The Chat Place yet") instead of "session discovery is
unavailable", which is all the app said when 1.4.28 arrived. A handshake
missing what every build sends, or with the experimental API refused,
keeps the general refusal, as an app update won't help. Discovery says an outage again when its reason changes (a
timeout, then the unchecked build), and the Muse Code view gives the
reason and Help, Check for Updates instead of F5 and Sign In.

On 1.4.20 a connected host kept its first catalog: a conversation saved by
another process while the host was open stayed invisible until restart. So
`MuseProvider.collect()` asks for a rotation (`refresh_catalog()`) before each
`session/list`, and the rotation waits for any in-flight history read before
closing the old host. Checked again on 2026-12-19: a running host lists a chat
another process made without a restart, at once on 1.5.0 and after about
five seconds on 1.4.28, while a fresh host's first list takes about half a
minute for 130 chats. So from 1.4.28 (`LISTS_NEW_CHATS`, read from the
handshake's version) the host is kept running; an older or unnamed build is
rotated at most every five minutes (`CATALOG_SECONDS`), not on every pass,
or at once after F5 (`ask_for_new_chats`, through the session controller).
The version is read once, at the handshake (`lists_new_chats`: Latin digits
only, as `MuseUnsupportedBuild` has it, "2.0" counting as 2.0.0). A host
counts as new from when it's made, not when it finishes starting, and the
choice to rotate is made again after waiting for reads, so a host started
meanwhile is never closed for being the old one.

Native verification on 2026-11-13 succeeded while signed out: session/list
returned an empty catalog, and session/read for a nonexistent valid synthetic
UUID returned sessionNotFound (-32020). No turn, session creation, trust request
or sign-in was initiated in that check. On 2026-11-14, a separate isolated
echo-provider fixture verified native persistence, discovery of one conversation
and reading of its two messages, with zero unreadable items. The host's museHome
was verified inside the temporary profile before fixture creation. No user Meta
account or history was used. On 2026-11-14 the 1.4.20 fingerprints above were
verified natively: the updated provider discovered a real user-created session
by ID and its metadata read succeeded. See the validation guide for the
distinction from manual screen-reader and real Meta-provider testing.

The official method references explicitly describe both operations as read-only
and not attaching to a session:

- [Session listing](https://meta-models.github.io/muse-code-sdk/next/generated/msp/methods/session-list/).
- [Session reading](https://meta-models.github.io/muse-code-sdk/next/generated/msp/methods/session-read/).
- [History envelope](https://meta-models.github.io/muse-code-sdk/next/generated/msp/types/sessionhistory/).
- [Item fields](https://meta-models.github.io/muse-code-sdk/next/generated/msp/types/item/).
- [Snapshot fields](https://meta-models.github.io/muse-code-sdk/next/generated/msp/types/viewsnapshot/).

`providers/muse.py` pages the catalog with cursor-loop, page-count and elapsed-time
limits, qualifies session identity by provider, normalizes titles and reads
history into the existing Transcript model. Metadata never grants ownership or
fresh live state. Retracted content is omitted, item revisions preserve first
appearance order, and unsupported or truncated items produce a persistent
visible warning. Conversation history stays untouched on a failed refresh.

History accepts inline item arrays and complete snapshots with supported
snapshot schema 1 and a matching view cursor. Snapshot schema version is checked
independently of the MSP envelope version. Anchored snapshots, unsupported
snapshot versions and no-history envelopes are reported as unavailable rather
than silently showing a partial or empty chat. Recovering those formats through
view/page is a future extension; it must not introduce a resume fallback.
Tool output is the transcript-visible output Muse supplies; truncated or unknown
content is identified, rather than fetching arbitrary output references.

The window registers the lazy provider when Muse is found, offers a Muse Code
Chats filter, and reuses the normal read-only conversation view. For this
milestone Muse was a listed provider only; the execution milestone later added
it to `RUNTIME_PROVIDERS` for chats started here, and `capabilities()` still
keeps every externally created chat read-only. The first history-read failure is announced
with a persistent safe status; repeated failures do not repeat the announcement.
Loaded messages and focus are preserved. Probe surfaces and Orca steps use
synthetic data. The four packaging entry points include Muse modules explicitly,
and the app's smoke check imports them without starting a host.

See [manual history validation](../testing/muse-code-history.md). A populated
conversation from the user's Meta account, the new history flow with NVDA/JAWS, light/High Contrast VM pictures,
Mac runtime and Linux Orca CI remain separate validation work. No VM tooling is
available in this environment; no visual baseline was accepted or desktop theme
changed. Existing onboarding reader passes do not establish a history-flow pass.

Update (2026-11-16): a long conversation made in Muse Code showed the
chat-wide warning for two reasons, found by counting kinds only: `skillRead`
items (installed 1.4.20 records one when a skill is loaded; the reader didn't
know the kind) and `truncated` items (3 reasoning, 1 tool call; Muse keeps
very long items cut short). `skillRead` now shows as an activity line naming
the skill, and a shortened item ends "(Shortened by Muse Code.)" on the text
that was cut instead of counting against the whole chat. The warning (still
the Error kind, since Properties would describe a permission notice as an
allowed rule) remains for unknown, malformed, conflicting or text-less items
only. Rechecked read-only: that conversation now opens with no warning.


Status column (2026-11-16): a Muse session's `status` (`notLoaded`, `idle`,
`running`, `needsInput`) is its load state in the host that's asked. A chat
started here runs in The Chat Place's own host, so `MuseProvider.owned_state()`
reads it there (`session/read`, nothing loaded) and the controller's
`_merge_owned` shows Working, Needs you or Idle (`notLoaded` is Idle: no turn of
it runs in this host); unreadable stays unavailable. Checked natively through
the list's collect path: Idle, Working during a turn, Idle after. Its turns are
announced once (`_runtime_announces` covers a Muse chat started here).

A chat started in Muse Code runs in another process this host can't see.
`muse sessions --json` reads a "local session registry" of running sessions,
but on Windows it listed none: not a `muse serve` host's sessions, and not a
terminal session that had just replied (checked 2026-11-16, two terminals).
So those rows keep "status unavailable"; recheck the registry on a newer
build or on Mac/Linux.
