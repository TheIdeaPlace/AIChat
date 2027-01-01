# Muse Code: owned execution (chat creation, turns, permissions)

Third milestone; no issue number assigned. Builds on onboarding
([muse-code-onboarding.md](muse-code-onboarding.md)) and read-only history
([muse-code-history.md](muse-code-history.md)). Read-only history stays as-is:
externally created chats remain read-only, and `session-resume` is never a
history-recovery path.

## Active implementation plan (revised 2026-11-14)

The next milestone is **reliable execution of one app-created Muse chat**:
create, send, stream, answer requests, stop and reopen after restarting.
Existing terminal conversations remain read-only. This plan supersedes the
original approach and progress claims retained below as historical context.

### Status by stage (2026-11-14, end of day)

Committed on the `Muse_Code` branch (`52843ed`, `fdc5eb8`, `058382e`).

- **Stage 1, contract: done except nested shapes.** The installed 1.4.20
  schema was exported (`msp.schema.json`, experimental, schemaVersion 1).
  Every method in `ExecutionConnection.METHODS` and both server requests
  (`approval/request`, `userInput/request`) exist there, case-sensitively,
  and each request `muse.py` sends carries every required top-level field
  and no unknown one. Native runs (tables below) recorded create, send,
  completion, approval, deny, question, Stop and reopen. Nested shapes
  (`input` items, `answers`, `requirementId`) are confirmed only by those
  runs being accepted, not by a schema comparison.
- **Stage 2, transport and state: done.** `ManagedMuseExecution` uses the
  execution allowlist; `ExecutionConnection` queues events and accepts only
  the two server requests. `MuseOwnedChats` reconciles from `session/read`
  (idle/running/waiting/cancelling/unknown); silence is not completion, and
  the window's monitor outlives switching chats.
- **Stage 3, create/send/stream: done natively.** One app-created chat was
  created, sent, completed and sent again through `MuseOwnedChats`. The
  window's own path (`provider-sessions-muse.json`) is exercised by tests
  with the real `OwnSessionStore`; in the real app a completed turn first
  reported "execution unavailable" because the store refused the saved
  `terminal` field (fixed in `058382e`).
- **Stage 4, permissions and questions: done, except an allowed command
  running.** `prepare()` refuses to send unless the session reports
  `promptUnmatched` with a human reviewer attached on `:ask-me`. Decisions
  act on a choice's `decision`, never its id: allow is the once-only
  `approved` choice; deny prefers once-only `denied`, else `abort` (what
  1.4.20 offers as Reject; it ends the turn). Saved-rule and session choices
  are never sent. Questions submit `freeText`/`selectedLabel(s)` checked
  against the question's options. Admissions are out of scope: they are
  `peerMessaging` (another chat asking to message this one), which the app
  never requests. With 1.4.20 an allowed command couldn't run because of the
  `serve` sandbox problem (meta-models/muse-code-sdk#149); 1.4.24 runs it in
  the sandbox (see "Native run, installed 1.4.24").
- **Stage 5, Stop and recovery: partly.** A UUIDv7 `commandId` is saved
  before `turn/start`; a transport failure marks the turn unknown, not
  idle. With the chat idle, nothing queued and `lastTurn` naming another
  turn (or none), a full read settles it: items with its turn ID mean it
  ran and ended; none mean it wasn't taken, but only once the host it was
  written to has gone (`ManagedMuseConnection.generation`), as until then it
  may still be. A compacted chat, whose earlier turns have no IDs, settles as
  ended. Natively on 1.5.5 (2026-12-30), a saved send Muse Code never got
  had left the chat refusing every message, even after a restart; now it
  settles as not sent and the next message goes. The full read is made
  holding none of the chat's locks, and the next update says "notSent" or
  "ended" (how it ended isn't known) rather than that the turn finished.
  That label is tied to the message it settled and to Muse Code's
  `lastTurn` then: it's said only if neither has changed since, or the
  only newer message was refused before it left, so any turn run since,
  from the app or in Muse Code, drops it. An "ended" turn says `ran` only
  if the reply read (what follows your last message, as the transcript
  folds items) is surely its own, and then an agent conversation hands it
  on; a compaction accepted since folds that away, so it's plain "ended".
  A check while the read is under way doesn't undo it: it compares what's
  known, not which copy. A failed Stop keeps the turn. Stop waits for `lastTurn.terminal`,
  which is saved, so the window says "Muse Code stopped." rather than
  "finished". Muse Code says "cancelled" for its own cancels too, so the
  window records your Stop as you press it, tied to the turn running (as
  Codex's and Copilot's are, #915): only that turn ending cancelled plays
  Stopped; any other cancel plays Trouble and is notified. A save failure says so (`MuseSaveError`) instead of blaming
  Muse. Reopen after a host restart works natively. Not yet run natively:
  a host dying mid-turn or mid-approval, and a lost acknowledgement.
- **Stage 6, validation: automated only.** Full suite with wx: 6908
  passed, 61 skipped. Not yet done: VM light-100 and High Contrast pictures
  for the Muse dialogs, a real keyboard walk, and NVDA/JAWS passes on the
  execution flow.

### Native run, installed 1.4.20 (2026-11-14)

Driven through `MuseOwnedChats` + `ManagedMuseExecution` from a script
outside the repo, with a throwaway workspace under the temp folder, the
signed-in profile and synthetic prompts only.

| Step | Result |
| --- | --- |
| `permissionProfile/list` | `:ask-me` available, `reviewerAuthority: human` |
| `session/start` (`promptUnmatched`, `:ask-me`) | idle; `permissionState` axes: filesystem sandboxed, network off, approval onRequest, reviewer human, `reviewerAttached: true` |
| `turn/start` | `accepted`, `disposition: started`, `startedNewTurn: true`; `turnId` equals the `commandId` |
| Polling | `running` until `lastTurn.terminal: completed`; reply read by `transcript_from_muse` |
| `admission/listPending` | **-32010 capabilityRequired**: admission/* is `peerMessaging` (cross-session messages; served only on Unix hosts). Was making every poll "unknown". Removed: never listed, decided or accepted as a server request. |
| Write outside workspace | No approval: `write_file` refuses ("absolute path is outside the workspace"). A sandbox boundary, not an approvable action. |
| Network shell command | `approval/listPending` returned a `shell` approval with choices Allow once (`approved`/once), Always allow in this workspace (`approvedPolicyAmendment`/localPersistent), Reject (`abort`/once). |
| Deny | Was impossible: the generic deny looked only for `denied`. Now prefers `denied`, else `abort`. Accepted; tool call `rejected`, "approval aborted"; nothing ran. |
| Allow once | Accepted, but Muse refused to start the command: "sandbox enforcement unavailable: windows_elevated setup_required". It looked at first as if the sandbox setup hadn't run; the next row shows setup doesn't fix it. |
| After `muse sandbox windows setup` (elevated; `status=ready`, every part true) | Same error. Also the same with the workspace outside `C:\Users`, with the host outside the app's job object, with plain `Popen` flags, and with `serve --sandbox-network restricted`. Under `serve`, even `echo` asks for approval and then fails; `muse exec --permission-profile :ask-me` runs the same `echo` in the sandbox without asking. **Looks like a Muse 1.4.20 `serve` problem**, not the app's launch; reported as [meta-models/muse-code-sdk#149](https://github.com/meta-models/muse-code-sdk/issues/149). Not worked around: `--disable-sandbox` also lifts file-tool workspace confinement. |
| Closing the host | Ends a running turn; the session reads `notLoaded` afterwards (matters for Stage 5). |

Also seen: each turn adds "Reminder child session" event items, which the
conversation view shows as event lines. Not yet decided whether to hide them.

Run C (same day, workspaces under `C:\dev`, deleted afterwards):

| Step | Result |
| --- | --- |
| Question | `request_user_input` arrived in `approval/listPending` `userInputs` (single-choice Red/Blue); `userInput/answer` with `selectedLabel: Blue` accepted; the model replied "You chose Blue."; turn `completed`. |
| Stop | `turn/cancel` accepted; state held `cancelling` until `lastTurn.terminal: cancelled`, then idle. The window said "finished" for this; it now saves the terminal and says "Muse Code stopped." (or "turn failed" for `failed`). |
| Reopen | After the first host closed, a fresh host's `prepare()` read `notLoaded`, called `session/resume` with `:ask-me`, re-confirmed human review, and a second turn completed in the same chat. |

Still to verify natively: Stop/recovery across a host that dies mid-turn or
mid-approval.

### Native run, installed 1.4.24 (2026-11-20)

Same conditions (throwaway folders under `C:\dev`, synthetic prompts,
signed-in profile), `serve` started as the app starts it (no `cwd`, no
`MUSE_RELEASE_INFO`). `muse sandbox windows check` reported ready on both
1.4.20 and 1.4.24, with and without `MUSE_RELEASE_INFO`.

| Step | Result |
| --- | --- |
| `initialize` | New `sandboxAvailability: available`. `clientInfo.name` must match `^[a-z0-9_]+$`. |
| `session/start` (`:ask-me`) | filesystem sandboxed, network off, approval onRequest, reviewer human, attached |
| `echo`, allowed once | **Ran**: exit 0, output in the tool item's `visibleOutput` and the reply. The 1.4.20 sandbox error is gone. |
| PowerShell write to `C:\dev\…` outside the workspace, allowed once | The sandbox refused it: "Access to the path … is denied", exit 1, no file made. |
| The app's own `MuseOwnedChats` | create, prepare, send, `pending_approvals` (Allow once / Always allow in this workspace / Reject), `answer(allow)`, poll to `idle` with terminal `completed`; the reply read by `transcript_from_muse`. |

### Workflows outlive their turn (1.4.24, 2026-11-20)

A request like "review this code base" makes Muse load the
`workflow-authoring` skill and call its `workflow` tool. The tool's result
says "This launch ended your turn ... its completion is delivered to this
conversation": the turn ends as `completed` within seconds, with a
`workflow` item and one `subagent` item per part, all `inProgress`. Each
sub-agent then proposes its own commands. On Ask me they wait for approval,
and `approval/listPending` on the **parent** lists them with
`subagentOrigin` (`subagentId`, `childSessionId`, `childRunId`) and the
parent's `sessionId`. Only the host running the workflow lists them; another
host's read of the same chat shows none. A multi-stage command keeps its
`approvalId` and moves `currentRequirementId.sourceIndex` on after each
decision. When the workflow completes, Muse starts a turn of its own with the
results.

The window's monitor used to stop at the first idle, so a review's
sub-agents waited for ever, with the chat saying "finished" (seen twice on
the user's own review requests). `poll()` now reports `background` when an
idle chat's newest `workflow` item is `inProgress` (it does a full
`session/read` only then), and the monitor keeps polling every 5 seconds until
it isn't. `task/list` doesn't list workflows, and `subagent` items stay
`inProgress` after their workflow completes, so neither is the signal. Both
item kinds read as events, from `fallbackText`. Natively verified: two
sub-agents asked, were allowed, the workflow completed, Muse's results turn
ran, and polling stopped after it.

Helicon (HarjjotSinghh/helicon) starts the same `muse serve`, with the project
as `cwd` and `MUSE_RELEASE_INFO` set; neither mattered here. It offers
`--disable-sandbox` as a setting instead.

### One monitor for every chat (review, December 2026)

Each chat with a turn running used to keep one of the window's three shared
workers (`MainFrame._pool`) for the whole turn, checking Muse Code every 2.5
seconds (5 while background work ran). The session list, Stop and permission
answers use the same three, so three busy Muse Code chats stopped all of
them. `thechatplace/muse_monitor.py` now watches every chat on one thread of
its own, which says when each is due, and the window's `_check_muse_owned`
does one check, on a short-lived thread. A slow chat delays only itself, and is
never checked twice at once. The checks once took turns on the monitor's
thread, so a long chat's read held up another chat's permission request. The
time limits weren't made shorter to help: a request with nothing answered
within its limit is taken for a stuck Muse Code, which is closed, and every
chat's turn with it. The monitor follows a compaction too
(`watch_compaction`), which used to keep a shared worker for up to four
minutes; a chat being compacted counts as working when you quit.
`tests/test_muse_monitor.py` drives it on a made-up clock, and has three
chats waiting while the window's workers still take work.

The Status column reads what the last check found (`MuseOwnedChats.
last_status`), never Muse Code: `owned_state` used to read each chat's
session and pending requests in turn on every refresh, and a slow or stuck
Muse Code held up the whole list. A send says Working at once, each check
records its state, and a chat not checked since the app started is Idle,
as its turns run only in the app's own host, unless the last run left a send
unsettled (unknown, as Send then says). Stop and answers note theirs too. A
failed check reads as unknown but doesn't end the watch: the monitor asks
again every 15 seconds, so the status comes right once Muse Code answers. A
check that fails while a send or Stop lands leaves their state alone. The
busy and ended states are one list (`BUSY_STATES`, `ENDED_STATES` in
`providers/muse.py`), shared by the column, the monitor and the window. `tests/test_muse_status.py`
has a Muse Code that never answers while the list still comes at once.

**Muse Code's requests have workers of their own** (0.7.1). Everything else
that asked it (opening a chat, sending, answers, Chat menu commands) still ran
on the three shared workers, so three stuck requests held up every provider's
chats until their time limits: 15 seconds for most, 60 to read a chat's history.
`thechatplace/ui/muse_workers.py` now picks
the workers for a chat: three for Muse Code, and two more only for Stop, which
is what you reach for when the others are stuck. An agent conversation with a
Muse Code member counts as Muse Code, as opening it reads that member's chat.

Workers weren't the whole of it. Only one chat is read at a time
(`_reader_busy`), so a stuck read kept the next chat from being read at all.
`_refresh_chat` now starts the next chat's read without waiting for a Muse Code
chat you've left; what the old read ends with is dropped (`_left_reads`), and
one still waiting for a worker isn't made. Each chat is still read one read at
a time: back in a chat whose old read is still running, it's read again once that
ends. What the old read found isn't shown, as it may be from before the newest
reply: you landed on an older message, and the next read spoke that reply a second
time. It's kept, and shown if the next read fails; the good read after that only
says how many messages it added, and the reply of a turn that finished with the chat
open (`_muse_turn_done`), which the turn's end leaves to the reader to say. An
outage can delay news of that end past the read that has the reply, so what was
added quietly is remembered until then (`_kept_unsaid`). The next read carries on with the old one's reader, so a
compacted chat's raw log isn't read from the start again. That the old read failed
is shown, unless another chat's read is running or you're to land on a message, as
the next read can take as long again.

Properties are read one chat at a time for each provider: each holds a worker, and
three chats of one that's stuck would hold all three, Muse Code's own or the shared
ones.

Stop's own workers mean it can run before a message sent just before it, which
would then go with nothing left to stop it. So Stop first withdraws that chat's
messages still waiting for a worker and gives them back
(`_muse_withdraw_sends`); one a worker has begun is stopped as before. Any Stop
of the chat does this, as any gives back your queued messages there. An agent
conversation being stopped takes its own back with its Stop. Muse Code is then
always asked to stop: the window can't tell that nothing runs, as a turn just
started is seen only at the next check.

Still on the shared workers, as each holds one at most: Export Chats,
which reads its chats in turn, and Muse Code's sign-in.
`tests/test_muse_workers.py` has a stuck Muse Code, and runs every Chat menu
command to check none asks it from a shared worker. Tried with the real one too
(1.5.5 on Ubuntu 24.04, its process suspended): before, neither the next chat nor
the session list came until it was resumed; now both come at once.

**The rule for locks in `MuseOwnedChats`:** never ask Muse Code anything while
holding what every chat shares (`_lock`, `_status_lock`). One stuck request
under the shared lock held up every other chat's Stop, and the session list
with it. A chat has locks of its own instead (`_chat`), taken in this order:

1. "turn": a turn being started or stopped, so a Stop waits for the send it's
   meant to stop.
2. "open": the chat being opened, which can take half a minute.
3. "state" (`_alone`): what's known of its turn read, acted on and noted as one
   step, requests included, so only that chat's other actions wait.

A check (`poll`) holds none of them while it reads the chat or lists its
requests, so Stop works on the very chat that's stuck. It sees that a send or
Stop landed meanwhile because the chat's `_in_flight` entry is a new one, and
then reads the state and the requests again. `tests/test_muse_locks.py` runs
every action on a host that notes any request made while the shared lock is
held; a new action belongs in its list.

Saves go through the store's own lock (`OwnSessionStore`), as they come from
worker and monitor threads as well as the window. A chat's `provider_options`
is replaced, never changed in place (`_set_option`), as a save on another
thread may be walking it.

### Blockers found at the 2026-11-14 review, and how each was resolved

- The execution host inherited the history-only request gate. Resolved:
  `ManagedMuseExecution.METHODS` is the execution allowlist, with a
  regression through the managed connection.
- Wrong method names and fields (`prompt`, `idempotencyKey`). Resolved:
  `input`, `commandId` and the schema's case-sensitive names.
- Three quiet polls counted as completion; switching chats stopped
  monitoring. Resolved: completion comes from `lastTurn.terminal`, and the
  monitor is per chat, not per open view.
- Questions were Allow/Deny and sent their own text. Resolved: the dialog
  collects real answers. Admissions were dropped rather than routed (see
  Stage 4 status).
- Failed sends and cancellations cleared running state. Resolved: they stay
  unknown or running until Muse's state says otherwise.
- `RUNTIME_PROVIDERS` included Muse ahead of an audit. Kept: Muse is a
  runtime provider, and `MuseProvider.capabilities()` still allows send and
  approvals only for chats started here. Guide wording now follows the
  verified behaviour. The guide now says allowed commands need 1.4.24.

### Stage 1: Verify the installed execution contract

Record the installed build and fingerprint pair; export its exact schema.
Compare case-sensitive method names, required fields, responses, events and
errors with the official references. A compatible handshake does not prove
that the execution implementation is correct.

Verify only the operations needed to create and reopen an owned chat, submit
and cancel a turn, observe history and terminal state, handle permissions
and questions, and establish effective native permission policy. (Admissions
were first in this list; they turned out to be `peerMessaging`, out of scope.)
Use synthetic content in a disposable profile/workspace, checking the host's
resolved profile before creating fixtures. Do not alter global configuration
or copy real conversation content into tests. Begin with the native echo
provider where supported, followed by a bounded tool-permission fixture.

Acceptance: record a contract table and synthetic fixtures for installed
request/response/event shapes, rejection and completion. Demonstrate permission
enforcement before enabling tool-capable sends. Determine the lifecycle needed
to reopen owned chats; foreign-session resume remains refused. Record any
authentication or trust blocker rather than assuming a compatible operation.

### Stage 2: Correct transport and provider-owned execution state

Fix the managed execution request gate while preserving separate account,
history and execution allowlists. Allow only operations verified in stage 1.
Distinguish normal protocol rejection from transport failure. Add bounded
event handling and provider-owned state for idle, submitting, running,
waiting, cancelling, completed and disconnected/unknown.

Native events or verified state reads drive transitions; silence is not
completion. Monitoring lives for the entire owned turn, independently of
the selected conversation. UI callbacks use `wx.CallAfter`; presentation
generation checks still reject stale updates to the open view.

Acceptance: a regression exercises the first execution request through
`ManagedMuseExecution`, and every connection rejects forbidden methods.
Cover duplicate/out-of-order events, malformed frames, request timeout and
host exit. Switching chats preserves monitoring; shutdown terminates hosts
and prevents late UI updates.

### Stage 3: Complete create, send and streaming

Persist provider-qualified owned identity before sending the first message.
Preserve the draft on creation, storage or send failure. Drive Send and Stop
from confirmed state, preserve reading position/focus during incremental
updates, and announce completion once. Audit the current runtime-provider
integration for assumptions specific to Codex or Copilot.

Acceptance: one synthetic owned chat creates, sends, streams, completes and
sends again through the integration used by the window. A slow or quiet turn
remains running; switching chats does not abandon it. Foreign chats cannot
send, stop, answer or reach another provider's runner. Missing Muse leaves
other providers usable.

### Stage 4: Complete permissions and questions

Establish the verified native policy before tool-capable sends; if it cannot
be established, explain the limitation and keep sending unavailable. Do not
claim every tool needs individual approval unless the effective policy
demonstrates that behavior.

Keep approvals and questions distinct (admissions: see Stage 4 status;
the app never requests `peerMessaging`, so it never lists them). Provide the native
decision choices for permissions and labeled text/choice controls for actual
question answers. Submit only the person's response. Escape/Not Yet leaves
a request pending; explicit denial or question cancellation uses the verified
native operation. Parsing errors, timeout and host death never grant consent.

Pending requests belong to provider state. Announce each once with its chat
title, without stealing focus. Begin dialog review on the readable request,
followed by details/answer controls and decision buttons; restore focus on exit.

Acceptance: native allow/deny fixtures demonstrate permitted and blocked
effects, and question fixtures receive the selected/entered answer. Cover
multiple requests, pagination if supported, stale/duplicate requests, another
chat's ID, malformed payloads and host death. Background-chat requests remain
discoverable and answerable. Lists Approvals records confirmed decisions;
uncertain decisions are not reported as successes.

### Stage 5: Verify Stop, disconnect and restart recovery

Persist command identity before submission, using the verified native format.
Retain enough state to reconcile an uncertain outcome after disconnect or
restart. Retry the same logical command only as the protocol permits; do not
automatically resend with a fresh identity. Stop remains cancelling/unknown
until native confirmation; a failed Stop must not mark the chat idle.
Reopen owned chats through the verified lifecycle and reconcile pending
requests and running state before another send.

Acceptance: cover disconnect before acknowledgement, lost acknowledgement
after acceptance, host death mid-turn/approval, failed cancellation, duplicate
replay and restart. Each logical message starts at most one turn. Uncertain
state has persistent readable feedback and a verified recovery path. Old
content is not announced as a new reply.

### Stage 6: Complete validation and documentation

Run focused failing-first regression checks per stage and the full suite
after integration. Synthetic hosts validate the verified protocol rather
than repeat implementation assumptions. Perform native create/send/stream,
permission allow/deny, question, Stop and restart checks with synthetic content
and confirmed process cleanup.

Bring README, bundled/generated guides, open release notes and the execution
testing guide into agreement with supported behavior. Remove contradictory
availability claims. Update probe surfaces and Orca steps for changed controls.

Acceptance: focused and full tests pass with skips/limitations recorded.
Review Windows VM light-100 and one High Contrast run, compare pictures,
measure contrast, and accept baselines only after review. Update descriptions
from actual pictures. Walk real Tab, Shift+Tab, arrows, Enter and Escape,
checking every stop and focus return. Validate with NVDA and JAWS.
Record Mac runtime and Linux Orca CI separately. Prior onboarding passes do
not establish an execution pass; no screenshot means no visual-pass claim.

### Completion and deferred work

Complete means an app-created chat can create, send, stream, answer, stop
and reopen against the installed build, including native permission
enforcement, recovery without duplicates and accessibility validation.
Terminal chats remain readable throughout. Defer steering, attachments,
branching, deletion, model switching, subagents, background tasks, computer
use and plugin/MCP management until this path works.

Primary files: `providers/muse_connection.py` (transport/gates/events),
`providers/muse.py` (lifecycle and permissions), `own_store.py` and provider
storage (durable identity/recovery), `session_controller.py` and `sessions.py`
(routing/capabilities), UI execution mixins/dialogs/permission hosts, and the
existing Muse, store and hidden-window tests.

Protocol references, to compare against the installed schema:

- [Session creation](https://meta-models.github.io/muse-code-sdk/next/generated/msp/methods/session-start/).
- [Turn submission](https://meta-models.github.io/muse-code-sdk/next/generated/msp/methods/turn-start/).
- [Pending requests](https://meta-models.github.io/muse-code-sdk/next/generated/msp/methods/approval-listpending/).
- [Question answers](https://meta-models.github.io/muse-code-sdk/next/generated/msp/methods/userinput-answer/).

## Original plan and historical progress (superseded)

The material below records the earlier design and draft implementation.
Its completion claims and original decisions do not override the active plan.
In particular, admissions were later removed, the approval dialog shows
Muse's own once-only choices rather than Allow Once/Deny, and quiet polls no
longer settle a turn.

### Original goal

Start Muse chats from inside The Chat Place, stream their replies into the
existing conversation view, and enforce Muse-native permissions before anything
runs — with the same keyboard/screen-reader bar as the Codex execution flow.

## Success criteria

- A new Muse Code chat can be created from the app, streams replies,
  and can be stopped mid-turn.
- Every tool run, shell command, and agent question in an owned chat goes
  through a native Muse permission/approval decision first; nothing executes
  on a default-allow.
- Foreign (externally created) chats stay read-only: no send, stop, fork, or
  permission path can reach them.
- Recovery (restart, outage, host death) never double-submits a turn and
  never announces a stale reply as new.
- NVDA/JAWS pass on the new send/permission/stop flow; light/High Contrast
  VM pictures reviewed; Linux Orca CI recorded separately.

## Approach and key decisions

- **Verify the execution interface first, as history did.** Candidate MSP
  methods (from the official method index): `session-start`, `turn-start`,
  `turn-cancel`, `turn-interrupt`, `turn-steer`, `turn-unqueue`,
  `approval-decide`, `approval-listpending`, `admission-decide`,
  `admission-listpending`, `permissionprofile-list`,
  `session-setpermissionprofile`, `view-subscribe`, `view-page`,
  `userinput-answer`, `model-list`, `usage-read`. Confirm each one's exact
  request/response shape against the installed Muse build with synthetic
  fixtures before wiring it into the app. `session-resume` stays off-limits
  for foreign chats; decide explicitly whether owned chats need it at all.
- **Separate execution connection from history.** Follow the history
  precedent: the account connection stays sign-in-only, the history
  connection stays `session/list` + `session/read` only. Execution gets its
  own connection with its own verified method allowlist (turn + approval +
  view-subscription methods only), its own lifecycle and shutdown. No
  settings-write, plugin, hook, or credential method enters any allowlist.
- **Mirror the Codex execution shape.** `MuseProvider` gains
  `create_owned` / `send_owned` / `stop_owned` alongside `open_reader`,
  `capabilities()` returns `send=True` (plus `stop`, `approvals`) only for
  owned sessions, and runtime updates return through `wx.CallAfter` like the
  Codex `on_update` path. Reuse `SessionInfo` ownership marking and the
  existing send/stop/permission controls; do not add Muse to
  `RUNTIME_PROVIDERS` as a shortcut.
- **Permissions default-deny.** Model on `codex_permissions.py` /
  `codex_requests.py`: every approval/admission/user-input request surfaces
  in the app's permission UI and blocks the turn until decided. A denied or
  unanswered request cancels safely, never silently proceeds. Covered by
  synthetic tests including timeout and host-death mid-approval.
- **Idempotent turns.** Follow the cookbook's retry guidance
  (`retry-without-double-submitting`): client-generated idempotency per turn,
  `turn-unqueue` on recovery paths, and no resend after an ambiguous
  disconnect without reconciling state first.

## Work plan

1. Verify execution methods natively (synthetic fixtures, disposable
   profile): `session-start`, `turn-start`, view subscription/page streaming,
   `approval-decide` + `userinput-answer`, `turn-cancel`/`turn-interrupt`,
   permission-profile listing/selection. Record evidence; block on any
   method whose side effects can't be bounded.
2. Execution connection: new allowlisted connection beside history/account,
   with frame, timeout, and shutdown bounds copied from the history
   connection's proven shape.
3. Owned lifecycle: create/send/stop/steer, owned identity records, and
   capability gating (foreign chats unchanged and still read-only).
4. Permissions UI: approval/admission/question surfacing, default-deny,
   timeout and host-death behavior, announcement text.
5. Streaming into the conversation view: incremental transcript updates that
   preserve focus, selection, and the no-false-new-reply rule from history.
6. Failure/recovery: outage mid-turn, restart with pending turns (no double
   submit), stale-row handling consistent with discovery.
7. Docs and guides: README + generated guides, open release notes entry,
   manual execution testing guide under `testing/`, probe surfaces for new
   dialogs/states.

Each slice lands with focused failing-first tests; the full suite runs once
at the end.

## Validation plan

- Focused synthetic tests per slice (pagination of approvals, malformed
  approval payloads, duplicate/regressing revisions, shutdown during turn,
  reconnect, refused writes to foreign chats).
- Full suite (`python -m pytest -q tests`) green at the end.
- Native smoke against installed Muse (owned create/stream/stop + one
  approval round-trip, synthetic content only) with clean host shutdown.
- Manual: NVDA/JAWS pass on send/permission/stop; VM light + High Contrast
  pictures reviewed; Mac runtime and Linux Orca CI recorded separately.
  No screenshot means no visual-pass claim.

## Progress (2026-11-14)

Provider slice landed and tested: `ExecutionConnection` (owned-only
allowlist), `MuseOwnedChats` (create/send/stop/settle, pending approvals,
answer), capability gating (foreign chats stay read-only), and
`tests/test_muse_execution.py` (synthetic host only).

Window slice landed, unverified live: owned `muse` records persist in
`provider-sessions-muse.json` (older releases never see them);
`ManagedMuseExecution` registers lazily with the window;
`RUNTIME_PROVIDERS` includes `muse` (every runtime-gated site audited:
codex-state lookups are None-safe, usage/model/settings paths stay
capability-gated); New Session offers Muse Code with its own model/effort
note; owned chats send, stop, and answer through Allow Once/Deny/Not Yet
(`MuseApprovalDialog`) with a background poller that announces each new
request once and settles quiet turns; `MusePermissions` backs Chat
Permissions; probe surfaces `muse-new`, `muse-approval`, and
`chat-permissions-muse` exist. Release-notes entry, README and asset guide
updates (generated docs rewritten), and `testing/muse-code-execution.md`
are in.

Still open: native verification of the assumed `session/start`,
`turn/start`, `approval/listpending`, `approval/decide`, and
`userinput/answer` shapes against the installed build (plan step 1);
live NVDA/JAWS passes; VM light/High Contrast pictures and
`descriptions.md` entries written from them; full-suite and Orca CI runs.

Follow-up (2026-11-14, path 2): Lists Approvals now lists Muse requests
answered here (`approvals.parse` reads `muse:<id>` rows as "You decided";
allowed ones are routine, denied ones always shown). Orca steps added for
the three new dialogs (`muse-new`, `muse-approval`, `muse-permissions`
triggers; expectations unconfirmed until the VM run). Sandbox checks:
188 passed, 2 skipped across approvals, all Muse modules, provider store,
docs, and Orca tools. The full wx suite, VM visuals, and native execution
were still to be run then.

## Risks and non-goals

- If Muse's execution methods require workspace trust or sign-in flows the
  app can't broker safely, that blocks owned creation — record it rather
  than working around it.
- Non-goals: Rewind/Branch, Ask Aside, attachments, model switching
  mid-session, subagents, background tasks, computer use, MCP servers,
  skills/plugins. Fork/stop/delete of foreign chats stays refused.
- Fingerprint risk stands: a Muse update can invalidate `VERIFIED_SCHEMAS`
  again; the plan's first step re-verifies against the installed build.
