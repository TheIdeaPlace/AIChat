# Muse Code: every Chat menu action handled

Plan written 2026-11-14; no issue number assigned. Follows the execution
milestone ([muse-code-execution.md](muse-code-execution.md)).

## What "handled" means

For every Chat menu command, a Muse Code chat either gets the action, done
through Muse itself, or is told plainly why not, naming Muse Code and where to
do it instead when there is a place. A command never does the wrong thing
quietly, and never reaches Claude's runner or Codex's backend. Four cases are
checked for each command: a Muse chat started here that is idle, one with a
running turn, one waiting for an answer, and a Muse chat started elsewhere.

## Where it stood when planned (from reading the code)

| Command | Muse chat started here | Notes |
| --- | --- | --- |
| Answer | Works | Checked natively |
| Stop Running Turn | Works | Checked natively |
| Chat Settings, Chat Permissions | Works | Explains Muse's own rules |
| Chat Settings, Change Permission Mode | Says why not | Muse's own mode |
| Turn Status | Bug | Reads `_codex_states`, so a running Muse turn is "not running" |
| Stop Background Task | Wrong message | Names Claude |
| Insert Command or Skill | Says why not | "isn't available for Muse Code chats yet" |
| Attach Files, Ask Aside, Chat Options, Other Machines | Says why not | Capability refusals; wording to check |
| Change Model, Change Effort | Says why not | `options` capability refusal |
| Retry from Here, Branch from Here | To check | Only Codex has a branch; may reach Claude's rewind |
| Steer | To check | With no Muse state it falls through to Send |
| Prompts, Send and Save as Prompt | To check | Probably provider-neutral |
| Send Reply to Another Chat | To check | Muse as destination or new chat |

## Steps

1. **A sweep test of the whole menu.** A hidden-window test runs every Chat
   menu command against the four Muse cases with the fake environment and a
   fake Muse provider. It checks that nothing raises, nothing reaches the
   Claude runner or a Codex backend, what is said names Muse Code and not
   Claude or Codex, and the enabled state agrees with the result. A guard test
   fails when a new Chat menu command has no Muse expectation, as
   `tests/test_ui_probe.py` does for dialogs. Its results replace the "to
   check" rows above.
2. **Fix what is wrong.** Turn Status reads `_muse_runtime` and
   `_muse_approvals`; Stop Background Task gets neutral wording; Retry and
   Branch refuse a Muse chat before any Claude path; plus whatever the sweep
   finds. Each fix starts from a failing test.
3. **Decide which commands Muse supports rather than refuses.** Suggested
   order, each with a native check of the protocol before any code:
   - Done or nearly: Answer, Stop, Turn Status, Chat Permissions, Change
     Permission Mode, Prompts, Send and Save, Send Reply to Another Chat.
   - Next: Steer (`turn/steer`), Change Model (`model/list` is allowlisted;
     the setter isn't verified), Insert Command or Skill (Muse skills), Ask
     Aside (Muse side chats, `sideFrom`), Attach Files (what `turn/start`
     input accepts).
   - Refused for now, as in the execution plan's deferred list: Retry and
     Branch (rewind and fork), Stop Background Task, Chat Options, Other
     Machines, and Change Effort unless Muse lets a session change it.
4. **Docs and accessibility with each change.** README and the built-in
   guide say per provider what works (regenerate `docs/`), the open release
   notes get an entry, the Muse testing guide gets a step per newly supported
   command, Orca steps cover changed keyboard paths, and new dialogs get probe
   surfaces, VM pictures, a real keyboard walk and NVDA/JAWS passes.

## Progress

### Step 1 done (2026-11-14): `tests/test_muse_chat_menu.py`

The sweep runs all 19 Chat menu commands (including the Chat Settings
submenu) against the four cases: 76 pairs, plus Steer with text typed. It uses
the real `MuseProvider` and `SessionController` over the fake history and
execution hosts, with dialogs that close themselves unanswered.

- **Invariants hold everywhere:** nothing raises, no Claude turn starts, and a
  chat started in Muse Code never reaches the execution host.
- `EXPECTED` pins each pair's result. The known-wrong pairs are strict
  xfails, so fixing one fails the test until its expectation is updated.
- `test_every_chat_menu_command_has_a_muse_expectation` fails when a Chat
  menu command is added without a row.

What the sweep found (replacing the "to check" rows above):

| Command | Result |
| --- | --- |
| Answer | Works: opens the Muse dialog when a request waits; otherwise "No session is waiting for an answer." |
| Stop Running Turn | Works while running or waiting (`turn/cancel`). **Wrong when idle:** says "Stop requested… Send again once it has stopped." |
| Stop Background Task | **Wrong in all cases:** "Load one of your Claude chats…" |
| Turn Status | **Wrong while running or waiting:** "No Muse Code turn is running." |
| Steer | Idle with text: sends as a normal message. **Wrong while running:** says "could not confirm this send" though nothing was sent. |
| Chat Permissions | Works for a chat started here. **Wrong for a chat started elsewhere:** "is an other app session… Its desktop app decides". |
| Retry from Here, Branch from Here | Refused cleanly; no Claude rewind path is reached. |
| Prompts, Send and Save as Prompt | Work (provider-neutral); Send and Save refuses a chat started elsewhere. |
| Send Reply to Another Chat | Works in all four cases (relay dialog). |
| Change Permission Mode | Says Muse uses its own mode (also for a chat started elsewhere, where "answer each request" doesn't apply). |
| Ask Aside, Attach Files, Insert Command or Skill, Change Model, Change Effort, Chat Options, Other Machines | Refused: "This action isn't available for Muse Code chats yet." |

Worth deciding in step 2 as well as the bugs: the generic refusal says "yet"
even for a chat started elsewhere, where Stop and Steer will never be
available here; "It's read-only here; do that in Muse Code" would be truer.

### Step 2 done (2026-11-14)

Each fix started as a failing row in `EXPECTED`; the sweep now has no xfails.

- **Turn Status** says Muse's own state (`_muse_state_text`, shared with the
  turn-status line): "Muse Code is working.", "Muse Code is waiting for you.
  Ctrl+Shift+A answers.", "Ready."
- **Stop with nothing running:** `MuseOwnedChats.stop()` returns "idle" or
  "cancelling", passed through `stop_or_recover` unchanged (it used to be
  folded into Codex's tuple), and the window says "Nothing is running in
  *title*."
- **Stop Background Task:** "Muse Code chats have no background tasks to stop.
  Stop Running Turn stops the whole turn."
- **Send during a turn queues** (`ui/muse_queue.py`), after Kelly's try of 0.7.0
  bld02 found it refused. The window holds the queue. Muse Code has one of its
  own (`turn/start`'s `ifBusy: "queue"`, `turn/unqueue`), and it isn't used: it
  would send after a Stop or a failure, can't be edited, and its messages
  outlive the app. A send that finds a turn running that the window hasn't heard
  of raises `MuseTurnRunning`, and only that is queued.
- **Steer during a turn:** reads `_muse_runtime`, and says "Muse Code can't
  take a message during its turn. Wait for it to finish, or press Ctrl+. to
  stop it." Nothing is sent. Idle Steer still sends.
- **Chats started in Muse Code:** every capability refusal (and Insert
  Command, Change Permission Mode and Stop Background Task) says "*title* was
  started in Muse Code, so it's read-only here. Do that in Muse Code." Chat
  Permissions says "Muse Code decides what it may do." Limited to Muse; the
  same wording could serve Codex and Copilot chats started elsewhere
  (`HOME_APPS`), which `tests/test_ui_rewind.py` pins today.

### Step 3, Steer done (2026-11-14)

Native check first (installed 1.4.20): `turn/steer` takes `sessionId`,
`commandId` (UUIDv7), `expectedTurnId` and `input`; accepted while the named
turn runs (the ack names it), refused with -32030 `commandRejected` once it
has ended. Muse records the steer as **its own turn**, id = the steer's
`commandId`, after the steered one, so the chat's last turn may be the steer's.

- `turn/steer` is allowlisted; `MuseProvider.capabilities()` grants `steer`
  to chats started here only.
- `MuseOwnedChats.steer()` saves the steer id with the turn (`steers`, at most
  16, UUIDv7, allowed by `own_store`) before sending, forgets it if Muse
  refuses, and `_reconcile` accepts the turn's end from the steered turn or
  any saved steer. Checked natively with no polling during the steer's turn.
- The window (`_steer_muse_owned`) steers a running turn, asks you to answer
  first while a request waits, and puts refused or unconfirmed text back in
  the reply box with Muse's reason.
- Found on the way: `codex_diagnostics.safe_reason` passed no Muse message, so
  every Muse refusal reached the window as a generic one. Muse errors are all
  the app's own words, so they now pass (same length and control-character
  guard as Copilot's).

### Step 3, Change Model done (2026-11-14)

Native check first (installed 1.4.20): `model/list` with `sessionId` lists
the catalog (four models on the checking account) and marks the session's
model `isActive`; `session/setModel` takes `{modelId, providerId,
profileId}`, applies from the next model call (also mid-turn), and lasts
across a host restart. Two surprises:

- Muse **accepts any `modelId`**, even "not-a-model", and keeps it, leaving
  the chat with no usable model. `MuseOwnedChats.set_model()` sends only an id
  from the catalog it has just read, and reads the session back to confirm.
- The catalog lists models an account **can't use**: a turn on muse-ember-1.0
  failed with `lastTurn.error.kind` `modelError`. `poll()` now returns that
  kind (only a short identifier; Muse's message has a request id and is never
  shown), and the window says the chat's model may not be available to you
  and to choose another with Change Model.

`session/setModel` is allowlisted; Change Model uses the existing
`prepare_settings` / `set_model` owned actions and the shared single-choice
dialog. Muse also has `session/setReasoningEffort`, so Change Effort could
follow the same path.

### Step 3, Change Effort done (2026-11-14)

Native check first (installed 1.4.20): `session/setReasoningEffort` takes
`{sessionId, commandId, reasoningEffort}` from the closed eight-tier list.
`session/read` never carries the effort; the view does, as
`session/reasoningEffortChanged` events, and `view/page` with `direction:
backward` returns the newest page first (each page in order, `nextCursor`
towards the start). No event means none was set: the model's
`defaultReasoningEffort` applies. Each catalog model lists its tiers
(`variants`). Two surprises, as with models:

- Muse **accepts a tier the model doesn't offer** ("max" on muse-spark-1.2),
  and the next turn fails with `modelError`. `set_effort()` sends only one of
  the chat's model's tiers and reads the view back to confirm.
- So does a model switch: a chat set to "max" switched to a model without it
  fails every turn. `set_model()` now sets the new model's default in that
  case and says so ("Its effort is now high, since muse-spark-1.2 doesn't
  offer maximum."). Checked natively: the turn after the switch completed.

The current effort is read from at most 10 backward pages of 200 events;
beyond that it's "unknown" rather than a guess. `session/setReasoningEffort`
is allowlisted, and the owned actions `prepare_effort` / `set_effort` are
added to `SessionController.owned_action`.

### Step 3, Insert Command or Skill done (2026-11-14)

Native check first (installed 1.4.20): `skill/list` with `sessionId` lists
the chat's user-invocable skills (81 on the checking account: 67 user, 12
bundled, 2 plugin), each with `selector`, `source`, `description` and an
optional `argumentHint`. A skill runs only as a `skill` input part,
`{type, selector, source, arguments?}`: "/name" in a text part reaches the
model as words, and an unknown selector is refused with -32032
`skillNotFound` before any turn starts. History records the message as
"/name arguments" followed by a `skillRead` item.

- `skill/list` is allowlisted; the `skills` owned action lists rows.
- The window reuses `CommandPickerDialog` (with its search box): the chosen
  skill goes before your draft as "/name ".
- `MuseOwnedChats.send()` reads the skill list only for a message starting
  with "/", and sends a listed name as a skill part with the rest as its
  arguments; anything else is sent as typed. A skill removed in Muse since it
  was listed says so and leaves the command rejected, not unknown.

Checked natively through `send()`: "/plan ..." loaded the plan skill and the
reply followed it; "/not-a-skill ..." was answered as plain text.


### Step 3, sub-agents' status from prunedSubagents (2026-12-05)

Found comparing 1.4.25's schema with 1.4.24's: after a compaction,
`session/read` lists the sub-agents it pruned in `prunedSubagents` (in
1.4.24 too): each one's chat (`sessionId`), `label` (its role, or agent path)
and `status` (`running`, `completed` or `failed`; absent is running; 1.4.25
adds `subagentId` and `parentSubagentId`). On the Workflow probe both read
completed, as the rebuild said. That status is Muse Code's own, so it's used
(`muse_subagents.with_pruned`); the raw log still gives the name, task and
turn. One it lists that the log didn't give (a refused log) is listed by its
label, in no known turn. A running one whose own chat isn't working is still
stopped, as for the history's own items.

### Step 3, review fixes to the rebuild (2026-12-05)

A code review of the rebuild found ten problems; checked on installed 1.4.25:

- **Turns.** Counting every run's `started` as a turn matched the history in
  76 of 80 chats. A workflow's result starts a run with no prompt (its
  `inbox_item_drained` comes from `background_task_terminal`) and no user
  message; a steered message's run has no prompt either, but is a turn (its
  `inbox_item_drained` comes from `user_steer`). Counting a run with a
  prompt or a steer matched all 80. The Subagents tracker counted turns
  after a compaction from 1 again; it now counts the earlier messages first,
  as the chat does.
- **The compaction's place.** It's the run event
  `context_compaction_installed` (a cancelled attempt has a candidate but no
  installed record). Only calls and sub-agents before the last one are
  rebuilt; the history has the rest, even when the log, read a moment later,
  has a newer one first.
- **Sub-agent status.** Across all chats, `status_updated` only ever says
  running, and the history's failed sub-agents are all `recoveryPending`
  (status failed, as the rebuild now says too). No record follows a recovery
  fact, but a later status record now clears it. An earlier sub-agent never
  said finished counts as stopped when its own chat has no active turn, even
  while the parent works, and isn't read again; one whose spawn record wasn't
  read is still listed, in the turn of its first record.
- Also: a cancel with no task id no longer marks calls failed; the earlier
  sub-agents go when the log is refused later; one UTC time helper
  (`providers.base.utc_iso`) for Muse, Codex and agent conversations.

Gates after the fixes: sub-agents 24 of 24 in 8 chats, every field now
including status and reason; files and commands 77 of 78 (the same known
command). Natively: the compacted Workflow probe's sub-agents are Done in
turn 1; the Changes probe's three edits are in turns 1 to 3 and its failed
command in turn 4.

### Step 3, sub-agents from before a compaction rebuilt (2026-12-04)

Native check on the Workflow probe scratch chat: compacted, its two sub-agent
items left the history; both sub-agents' own chats stayed readable.

The parent's raw log has each sub-agent's life as `subagent.control.*`
records: `spawn_accepted` (`agent_path`, `objective`, `role`, `depth`,
`workflow_run_id`, `parent_run_id`, which gives the turn),
`child_session_bound` (`child_session_id`), `status_updated`
(`control_status`) and `result_ready`. Two rules made the rebuild match:
`result_ready` finishes a sub-agent (its last `status_updated` still says
running); and `recoveryPending` (reason `crash_inferred`) isn't recorded but
inferred by `session/read` from a `runtime.retained_fact` wrapping a
`workflow.execution.recovery_outcome`, whose `in_flight_children` are those
sub-agents. Go/no-go: 24 sub-agents in 8 chats never compacted, every field
(chat, name, task, role, depth, workflow, status, turn) equal.

Also: the background command that differed was cancelled while it ran; its
task's `cancelled` record (the call's task from `tool_batch.effect.started`)
now makes it failed, as the history says. Files and commands: 76 of 77
chats exact; the last differs only in that command's wording.

`RawLogRebuild.subagents()` gives them in the history's item shape;
`MuseReader.earlier_subagents` is the snapshot `MuseSubagentTracker` reads.

### Step 3, tool calls from before a compaction rebuilt (2026-12-04)

`view/page` is reset by a compaction (2 events left), so it can't help. The
raw log keeps every record: `log/page`, read-only, with the experimental
`rawLog` capability asked for at connect (`requestedCapabilities`; granted).
Its parameters come from `muse schema generate-json-schema --experimental`:
`sessionId`, `stream {kind: "session", id}`, `limit` (up to 1000), `from`
(`nextCursor.after`).

Go or no-go, against the history of every chat never compacted (78 chats,
102 file changes, 139 commands): 77 matched exactly once turns were counted
from each run's `started` record (20 chats have turns with no user-intent
record) and outcomes from `tool_batch.effect.terminal` (failed when it, or its
task's terminal kind, is failed; a shell or file call with no effect started
was refused; an unanswered call is left out, as the history leaves it). The
other chat had a command left running in the background, whose rebuilt
result is what Muse Code said when it moved it there. 15 older chats (no
client recorded) refuse `log/page` with -32603: they keep the note that their
tool calls weren't kept. On a compacted chat, the raw log's turns lined up
with the history's (a compaction starts no run).

`providers/muse_rawlog.py` rebuilds the calls a page at a time and keeps its
place; `MuseReader` reads it only for a compacted chat, adds the calls the
history no longer has (by `callId`), and changes the note to say where they
came from. `/compact` no longer asks first, as Codex's doesn't. Sub-agents
from before a compaction (in their own streams) are still to do.

### Step 3, compacting done (2026-12-04)

Native check first (installed 1.4.24), on the Changes probe scratch chat:

- `session/compact` takes `{sessionId, commandId}` (no turn id needed) and is
  accepted at once. The chat stays idle; a `compaction` history item (trigger
  `manual`, `tokensBefore`) goes `inProgress`, then `completed`, in about
  4-7 seconds while the host runs. One whose host stopped partway is marked
  `failed` when the chat is next loaded.
- Muse Code has no "compact" skill of its own (81 listed).
- Afterwards `session/read` returns only an `earlierHistory` item and the
  compaction: `earlierHistory.messages` is the conversation before it as
  `{role, text}`, with no tool calls. So Changed Files, Commands and
  sub-agents lose what came before a compaction, and the context figure is
  gone until the next turn.

The reader now shows `earlierHistory`'s messages, then a line saying their
tool calls weren't kept (no "couldn't be displayed" warning). `/compact`, a
chat control listed first in Insert Command or Skill, asks first (No the
default), then `compact()` and `compaction_state()` follow the new item on the
pool until it ends, as the chat's state can't tell. Next: rebuild the tool
calls from before a compaction from Muse Code's event log (`view/page`), if it
keeps them.

### Step 3, Subagents done (2026-12-03)

Native check first (installed 1.4.24): a two-agent workflow in a scratch chat,
watched every few seconds, and the 26 sub-agents in older chats.

- Each `subagent` item's `controlStatus` went `running`, then `resultReady`;
  its `status` stayed `inProgress` throughout and after. The `workflow` item
  went `inProgress`, then `completed`; Muse Code then replied in a new turn.
- Every sub-agent matches a `workflow` item by `workflowRunId`. In older chats
  the nine still `running` belong to workflows still marked `inProgress` in
  chats that aren't working: Muse Code never closed them.
- Five were `recoveryPending` with reason `crash_inferred`.
- A sub-agent's chat (kind `subagent`) isn't in `session/list` and is read
  with `session/read` on the history connection, never loaded. It starts with
  its task, and its report is `submit_result`'s `text` (and `notes`).

`providers/muse_subagents.py` (`MuseSubagentTracker`, shaped as Codex's)
fills the shared `Subagent` record: `resultReady` is done, `recoveryPending`
or failed is failed, and `running` is running only while the chat is working
(the window's `live`), otherwise stopped with a note. A finished one is read
once. Its edits are marked with its name, so they're in Changed Files. Not
added: an Orca step for it, as the Lists dialog's keyboard path is unchanged
and its Claude steps already walk the tab; and stopping one sub-agent, which
`task/list` doesn't offer for workflow agents.

### Step 3, Changed Files and Commands done (2026-12-03)

Native check first (installed 1.4.24), on a scratch chat on Ask me that
created, edited and overwrote `notes.txt` and ran a failing command:

- `write_file` `{path, content}`; result `wrote N bytes to \\?\<full path>`,
  the same for a new file and a replaced one, so a write is listed as its
  content added, never as created, and an overwrite doesn't count what it
  replaced.
- `edit_file` `{path, find, replace}`, the path relative to the chat's
  folder; result `edited`, `changed lines: line 2`, then its own diff with a
  bare `@@`. That diff and line number are used; otherwise the diff is worked
  out from find and replace, as for Claude's Edit without a patch.
- `powershell` `{command, description}`; result JSON with `output`,
  `exit_code` and `terminal_status`. Each call says `completed`, `failed`,
  `rejected` or `inProgress`; only completed edits count.
- No delete or rename tool was seen, across 97 tool calls in 40 chats either:
  files a command changes aren't listed, as for Claude.

`providers/muse_changes.py` reads them into the transcript's `edits` and
`commands`, keyed to the tool call's message, so Changed Files and Lists'
Files and Commands tabs need nothing else. `changes=True` for every Muse
Code chat. An agent conversation member's reply goes on with its turn's files
(`turn_result`). Lists' Subagents tab is still to do.

### Step 3, Continue Here done (2026-12-03)

Native check first (installed 1.4.24), on a one-turn chat started in Muse
Code's terminal (`01a1da72-...`), forked with no cut point and never resumed:

- The original stayed `notLoaded`, with the same items (12), turns and
  `lastActivityAt`. But its `updatedAt` moved to the fork's time and its
  `logBytes` grew by about 2.6 KB: Muse Code records the fork in the
  original's log. It's still used rather than a text copy, as it's the
  only way to keep Muse Code's own tool calls in the copy.
- The copy has `forkedFrom` the original, the user message, the three tool
  calls and the final reply; not the original's five `reminderChild` items
  or its two intermediate replies.
- The copy started on the original's profile, Auto-review (the terminal
  chat's), in approval mode `onRequest`. So `continue_copy` always sets the
  profile chosen, unlike Retry's `_keep_profile`, which can rely on a copy of
  a chat started here keeping its Ask me (checked: it does).
- Not checked: a fork while the original has a turn running in Muse Code.
  -32023 is taken to mean that, as it does for Retry's cut points.

The original is reached only through `session/fork`; the read-only note for
chats started elsewhere is unchanged, as Codex's and Copilot's are. The
Continue Here dialog offers "Same as the original chat" first for Model and
Effort, and New Session's four profiles on Ask me.

### Step 3, agent conversations done (2026-12-03)

Native check first (installed 1.4.24), on a scratch chat started on Ask me:

- The relay's setup, then "end with DONE": the turn completed and the reply's
  last line was exactly `DONE`.
- A request needing permission (a shell command): the chat went to `waiting`
  with one request whose choices were `approved`, `approvedPolicyAmendment`
  and `abort` (no plain `denied`). Denying it still let the turn complete,
  with a reply written around the request.
- A background workflow wasn't rechecked here; the monitor's detection of one
  was checked natively earlier in #701, and the relay uses it.

What changed:

- `agents.py`: Muse Code is a member provider. A conversation with a Muse Code
  member goes in `provider-agent-conversations-muse.json`, and the file is
  chosen by provider, newest first, not by the first member: in Copilot's
  file, a release that knew Copilot but not Muse Code would drop it.
- The relay learns of a member's turn from Codex's and Copilot's runtime
  state, which Muse Code chats don't have. Muse Code's monitor
  (`_apply_muse_owned_update`) now calls the same hooks: a request
  (`_agent_member_asked`), an answer (`_agent_member_answered`, a denial
  pausing hand-offs), work left in the background (`_agent_answered`) and the
  turn's end (`_agent_turn_ended`). The reply is read once, on the monitor's
  worker, with the new `turn_reply` owned action: what Muse Code said after the
  last message, without the speaker's label (the relay adds its own).
- Status, Turn Status, Answer and Stop read a Muse Code member's state from
  `_muse_runtime` and `_muse_approvals` (`_agent_muse_state`).
- New Agent Conversation offers a new Muse Code chat with New Session's four
  profiles, on Ask me (a template's reviewer on Read only), and the Change
  Permission Mode warning at Start for Auto-review and Unrestricted.
  `relay.NEW_KINDS` includes Muse Code, so Send Reply to Another Chat agrees.
- Not done: the usage check before automatic hand-offs has no Muse Code
  warning, as Muse Code reports no percentages for the checking account.

### Step 3, Usage and Context done (2026-11-25)

Native check first (installed 1.4.24):

- A chat's view carries `session/contextUsage` (`windowTokens`, `usedTokens`,
  `pressure`: `normal`, `warning` at the soft threshold, `blocked` at the hard
  one) and `session/tokenUsage` (a turn's `usage`: input, output, cached and
  reasoning tokens). `view/page` reads them backwards with no resume, as the
  effort is read. `session/read` carries neither.
- `usage/refresh` (now allowlisted) answers `tierName` and
  `subscriptionActive`, with a `usage` member (`window` and `weekly`, each
  `usedPercent` and `resetsAtMs`; the window its `windowDurationMins`) only
  once Muse Code has observed the plan's usage. On the checking account it had
  none. A second refresh within a minute is refused; `usage/read` then
  answers what was observed, without the tier, so the last tier is kept.

As the other providers do, Usage and Context is on for every chat
(`usage=True`): a chat started in Muse Code gets the plan's lines and says its
context is known only for chats started here, as Copilot's read-only chats do,
since only the execution connection can read a view. The plan's lines are kept
a minute, as Copilot's quota is. Lines are worded in `providers/muse_usage.py`.

### Step 3, Ask Aside: checked natively, waiting on a decision (2026-11-14)

`session/sideChat` (from a loaded main session, `{sessionId, commandId}`)
returns a new session that sees the main chat's history (asked which word to
remember, it answered from the main chat) and leaves the main chat
untouched. It also opens while the main chat has a turn running. Its policy
is `:ask-me` with a human reviewer but approval mode `onRequest`, and
`session/setPermissionProfile` to `:read-only` works on it (filesystem
sandboxed, network restricted). `session/leave` is accepted.

The catch: a side chat is **durable**. `session/list` lists it as an
ordinary `kind: root` session, and a later `session/read` shows no
`sideFrom`, so each Ask Aside would leave a new chat (a copy of the
conversation) in Muse Code's list and in The Chat Place's Muse list.
Codex's Ask Aside is ephemeral and leaves nothing; the app can't delete Muse
chats. Not implemented until it's decided whether that's acceptable.

### Step 3, Ask Aside done (2026-11-14): build it, hide the side chats

Decided: build it and hide each side chat here (it still appears in Muse
Code's own list). `MuseAsideRunner` (interface as `CodexAsideRunner`):

- refuses a chat with no finished turn (`NOTHING_FINISHED`);
- opens `session/sideChat` from the main chat, checks `sideFrom` names it,
  and gives the side id to the window at once (`_hide_muse_aside` hides
  `muse:<id>` in `HiddenStore`);
- sets `:read-only` with `session/setPermissionProfile` and asks nothing
  unless the reply confirms it (with a human reviewer);
- sends the question to the side chat only, streams the side turn's replies,
  and cancels the turn on any pending approval or question: nothing is ever
  decided for you;
- always cancels an unfinished side turn and leaves the side chat.

`session/sideChat` and `session/setPermissionProfile` are allowlisted, the
latter only ever sent for the side chat just made; `aside` is granted to
chats started here only, and Ask Aside's Muse branch comes before its
capability check so a Muse chat can never reach the Claude path.

Checked natively: idle and mid-turn asides both answered from the main
chat's history (mid-turn, only the question, not the running turn's
request); a question needing a shell command made no request (the read-only
side chat couldn't run it, the #149 sandbox problem) and the model said so;
no decision was sent and the main chat got only its own messages.

### Step 3, several screenshots in one message (2026-12-12)

Seven 1920x1080 screenshots reached Muse Code as their names only. The
history's userMessage had no `attachments` (the one-screenshot message
before it had one); the raw log's `user_intent.accepted` had text blocks
only. The app had refused the message (over its own 8 MB), then put back
the built text, "Attached image" lines and all, after clearing the
attachments; sent again, only the names went.

Measured on installed 1.4.28 with raw `turn/start` on a scratch chat: a
message over 10 MiB of images as sent (base64) is refused with
`inputTooLarge` (-32002, `limitBytes` 10485760), from one image of 12 MiB
or two of 6; two of 9.6 MiB in all were taken. Seven screenshots are about
11 MiB. An image Muse Code reads by `@"path"` is seen (`read_file` gives
the model the image), but on Read only one outside the chat's folder is
refused, and Ask me would ask for each: no answer for screenshots.

So `muse_input.build_input` fits images to `MUSE_INPUT_LIMIT` (less room
for the text): the largest first, only as many as need it, re-saved as a
JPEG by the window's `ui/image_shrink.Shrinker` (wx, in memory; the
originals are never touched), then scaled down. One `Shrinker` serves one
message, on the window's image worker: it keeps decoded images within a
pixel budget, so each is decoded at most twice, and it stops (as
`build_input` does between files) once Stop or the app closing says so.
`shrink_image` is a one-off form for the smoke test. Attaching says when the
images are over the limit together; a refused send puts back what you
typed and your attachments. Natively: seven synthetic screenshots (10.6
MiB) went with one made smaller (9.5 MiB); Muse Code recorded seven
attachments and named each one's colour.

There's no limit on one image of its own below the message's: a single
7 MB image went as it was, and its turn completed (installed 1.4.28,
2026-12-13). So nothing is shrunk for being large on its own, only for the
message being over 10 MiB.

Nor does a message near the limit leave the connection short of room: Muse
Code doesn't send the images back. After seven screenshots (9.5 MiB as
sent), the chat's whole history read was 0.05 MiB, with no image data in
it, well under the 10 MiB a read can be (installed 1.4.28, 2026-12-13).

### Step 3, Attach Files done (2026-11-14)

Native check first (installed 1.4.20): an `image` input part
(`base64Data`, `mediaType`, optional `clientRef`) reaches the model (128 px
red and blue squares named correctly; an 8 px one was called grey, so tiny
images say little); bad base64 is -32602 before any turn starts. A file goes
as `@"path"` in the text: Muse reads it with `read_file`, inside the chat's
folder and outside it (only writes are confined to the workspace).

- `providers/muse_input.py`: `MuseInput` (a `str`, as `CodexInput` is, so
  the send path, announcements and recovery keep working) carries image
  parts; `build_input()` makes images that pass the app's checks (signature,
  `fits_inline`) image parts named in the text, and every other file an
  `Attached: @"path"` line. At most 20; a file gone is refused.
- `MuseOwnedChats.send()` appends the images after the text (or skill) part,
  and refuses more than `MAX_INPUT_BYTES` (8 MB, under the 10 MB frame)
  before saving or sending anything. A skill message keeps its attachments:
  the lines join its arguments.
- `attachments` is granted to chats started here only; the window builds the
  `MuseInput` on Send and clears the attachments once it has gone.
- The new module is in all four PyInstaller command lines and the smoke
  test, as CLAUDE.md requires for a lazily imported one.

Checked natively through `build_input()` and `send()`: a green picture and
a text file from outside the folder in one message; the reply was "green
otter".

### Change Permission Mode done (2026-11-15)

Decided: offer all four Muse Code profiles, warning before the two you
don't review. Native check first (installed 1.4.20): `session/setPermissionProfile`
switches an owned chat between `:read-only`, `:ask-me`, `:auto-review` and
`:unrestricted`; approval mode stays `promptUnmatched`; the reviewer is
human, human, `autoReview` and `none`, attached in each, and Unrestricted
reports filesystem unrestricted, network enabled, approval `allowAll`. After
a host restart a chat reports no profile until reopened, and
`session/resume`'s `permissionProfile` sets it, so the app passing Ask me
would have silently undone a change.

- The chosen profile is saved (`provider_options["muse_profile"]`, one of the
  four, allowed by `own_store`), passed when the chat is reopened, and
  checked before every send: `_policy()` now wants the saved profile with its
  own reviewer, so an Ask me chat whose reviewer turns to `autoReview` is
  still refused.
- `set_mode()` sends only a profile Muse lists with the expected reviewer,
  confirms it from the reply and a read-back, and saves it only then.
- The window offers the four through the shared choice dialog, and asks
  first (Yes/No, No default) before Auto-review or Unrestricted;
  `MusePermissions` names the chat's profile and its Change goes to the same
  flow. The New Session note now says a chat starts on Ask me.

Checked natively through `set_mode()`/`send()`: Read only (sent), kept after
a host restart (sent), Auto-review (sent), Unrestricted (no turn), back to
Ask me. The changed dialog text (New Session note, Chat Permissions) still
needs the VM visual probe.


Orca (2026-11-15): `tools/orca_speech.py` has steps for both warnings
(triggers `muse-mode-auto-review` and `muse-mode-unrestricted`, which open
the app's own `_confirm_muse_mode`): the warning is read with its title,
who decides and No; Enter (No) returns to the messages and, with Orca 49+,
says the chat keeps Ask me. `tests/test_orca_tools.py` keeps the steps'
words in the warning's text. The Muse Chat Permissions step now expects
"Muse Code: Ask me". Not yet run against real Orca (Linux CI job or the
Ubuntu VM as `tcptest`).

### Unrestricted asked about everything (found and fixed 2026-12-31)

On a real account (Muse Code 1.5.5, 0.7.0 bld01), a chat started on
Unrestricted asked 38 times about 19 commands, once for each stage of a
combined command. Its record: `permissionState` `:unrestricted`, approval
`allow_all`, reviewer `none`, and the approval mode `prompt_unmatched`, which
the app sent with every profile. "Checked natively" above had started no turn
on Unrestricted, so this wasn't seen.

The profile and the approval mode are two settings: MSP says of
`Session.permissionState` that "`approvalMode` stays the effective-mode
answer", and `session/setPermissionProfile` doesn't change the mode. Two other
open source clients (Helios and T3 Code) send `allowAll` with `:unrestricted`
and `promptUnmatched` with `:ask-me`.

- `muse._asks(profile)`: `allowAll` for `:unrestricted`, `promptUnmatched` for
  the rest. New chats, Change Permission Mode, Retry, Branch and Continue Here
  all use it. Leaving Unrestricted sets the mode first, then the profile.
- `prepare()` makes an open chat's mode its profile's (`_match_asks`), so chats
  bld01 made are put right when next used, and a chat on any other profile is
  taken off `allowAll` or can't be sent to.
- An Ask Aside side chat of an Unrestricted chat is set to ask again first.
- T3 Code notes that a workflow's sub-agents don't take `allowAll`, and allows
  their requests itself. So does `poll()`, once each, only on a chat confirmed
  on both `:unrestricted` and `allowAll`. Not seen on a real account.
  `_allow()` checks that again for each one with the chat's lock held until
  it's answered, so none is allowed after Stop or after leaving Unrestricted.
  Only kinds of request we know (`_ALLOWED_KINDS`) are: never a protected
  write, a step in computer use, or a kind Muse Code adds later.
- `allowAll` may be refused (`approval_mode_ceiling`): the chat still works,
  a new one too, and asks. No answer isn't a refusal: it's tried again the
  next time the chat is used.
- A switch to Unrestricted that fails part way (no answer, or the app can't
  save it) is undone (`_back_to`), or a running turn would go on unasked while
  the app says Ask me. If undoing it fails too, you're told to press Stop.
  `set_mode` opens the chat without checking its profile, so a chat that isn't
  on its own can be put right there.

Tests: `tests/test_muse_unrestricted.py`, with stand-ins that keep the two
settings apart. **Not yet run against a real account.**

### Retry from Here done (2026-11-15)

Native check first (installed 1.4.20): `session/fork` with
`cutPoint.lastTurnId` copies the history through that completed turn and
leaves the original untouched; a cut at a running turn is -32023
`forkBoundaryInvalid`. The fork starts on approval mode `onRequest` (the
app's check refused it), and `session/setApprovalMode` to `promptUnmatched`
(one of allowAll, promptUnmatched, onRequest, denyUnmatched; select only)
makes it sendable. Muse's own `session/rewind` (experimental, opaque
selections, a child session) isn't used.

- `MuseOwnedChats.retry()` finds your message by its key
  (`muse:<chat>:<item>`), forks at the turn before it, sets
  `promptUnmatched` and the original's profile, checks the copy's policy,
  and returns it unstarted for you to send; your first message has no turn
  before it, so that's a new chat in the same folder.
- `session/fork` and `session/setApprovalMode` are allowlisted (Retry only);
  `session/rewind` stays refused.
- The window (`_retry_muse`, before Claude's rewind path) shows the
  RewindDialog with Muse's files note, saves the copy with `forked_from`,
  opens it with your message as the draft. The messages list's menu offers
  Retry from Here for a Muse chat started here; Branch from Here isn't
  offered. Chats started in Muse Code stay read-only.

Checked natively through `retry()`: a retry from the second message knew
only the first ("zebra"); a Read only original gave a Read only copy; a
retry from the first message made a fresh chat; the original kept its four
messages. The RewindDialog with Muse's note still needs the VM visual probe.

### Branch from Here done (2026-11-15)

`session/fork`'s cut is inclusive (checked for Retry), so a branch is a fork
at the chosen message's own turn. Retry's code became shared helpers in
`MuseOwnedChats`: `_history_turns()` (the chosen item and the turn order),
`_fork_copy()` (fork, `promptUnmatched`, the original's profile, the policy
check) and `_keep_profile()`; `retry()` cuts at the turn before your message,
`branch()` at your message's or Muse Code's reply's own turn. The window
(`_branch_muse`, before Claude's branch path) asks first with No the default,
then saves and opens the copy with an empty reply box; the messages list's
menu offers Branch from Here for a Muse chat started here too.

Checked natively: a branch from the first reply knew "zebra"; from the
second message, "zebra otter"; Retry after the refactor, "zebra"; the
original kept its four messages.

### Stop Background Task done (2026-11-15), live stop unverified

Muse 1.4.20 has `task/list` (the chat's background workloads, oldest first:
`taskId`, `kind`, `status` `inProgress`, optional `tool`, raw `command`,
`startedAt`) and `task/stop` (one task). Natively: `task/list` is
`{"tasks": []}` idle and mid-turn, and `task/stop` for a task Muse doesn't
have is -32030. Stopping a live task could not be checked: background work
is mostly commands, and on the checking computer Muse can't start any
(meta-models/muse-code-sdk#149). Recheck it with Allow Once.

- `task/list` and `task/stop` are allowlisted (`task/stopAll`, the subagent
  methods and `task/background` stay refused); `tasks` and `stop_task` owned
  actions.
- `MuseOwnedChats.tasks()` shows in-progress rows only (unknown statuses are
  ignored, as the schema asks), labelled with the tool or kind and the
  command on one line, at most 100 characters. `stop_task()` re-lists first
  and treats a task no longer listed, or -32030, as already finished.
- The window (`_stop_muse_task`) chooses, confirms with No the default, and
  says "Stopping ..." or "... had already finished.", as Claude's does.


### Chat Options: checked natively, nothing to offer yet (2026-11-15)

Chat Options is an agent, standing instructions, an output style and more
folders. Muse Code 1.4.20's protocol has nothing for the first three (no
session or turn parameter, no method; `goal/*` is a different feature). For
more folders the schema has `workspaceRoots` on `session/start`,
`session/resume` and `turn/start` (sticky on a turn), but the installed host
refuses it everywhere: -32602 on `session/start` (with or without
`workspaceRoot`) and on `turn/start` with any spelling of the chat's own
folder (plain, `\?\` long-path, forward slashes, lower case), and -32030 on
`session/resume`. A session reports only its main `workspaceRoot`. So Chat
Options stays refused for Muse chats; recheck `workspaceRoots` on a newer
Muse build.
