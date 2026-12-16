# Lessons from connecting Muse Code

Each entry: what happened, how it showed up, what fixed it, and the general
rule. Muse Code 1.4.20 to 1.4.28 on Windows, November and December 2026.
Expect a new agent to surprise you in the same places.

## Contents

1. Protocol versus the installed build
2. Permissions and safety
3. State, completion and restarts
4. Window and menus
5. History display and status
6. History after compaction: rebuilding from a second source
7. Consistency across providers
8. Process, docs, CI and release
9. When the agent updates itself
10. A chat that gets no reply
11. Security review

## 1. Protocol versus the installed build

- **A capability the client never asked for.** `admission/listPending` was in
  the schema, but every call failed with "capability required" (-32010): it
  belongs to peer messaging, granted only on Unix hosts. Because the status
  poll asked for it, every running turn looked "unknown". Fix: don't call it.
  Rule: check which features need a capability granted at connect time, and
  don't let an optional call fail a whole poll.
- **Capabilities are asked for by name.** `log/page` also answered -32010
  until the connection asked for `rawLog` in `capabilities.requestedCapabilities`
  at `initialize`; the handshake's `grantedCapabilities` says what was given.
  The names are in the binary's capability registry (`rawLog`, `peerMessaging`,
  `sessionRename`, ...). Rule: when a method says "capability required", look
  for the capability's name and ask for it at connect, then handle its absence.
- **Get exact parameters from the agent's own schema export.** Guessing
  `log/page`'s parameters gave -32602 seven times; `muse schema
  generate-json-schema --out DIR --experimental` gave the exact shape
  (`sessionId`, `stream {kind, id}`, `limit`, `from`) in seconds. Rule: look
  for a schema export command (`--help`) before probing blind, and use the
  experimental surface when the method is experimental.
- **Documented but refused.** `workspaceRoots` (extra folders) is on three
  methods in the schema; the installed host refused it everywhere (-32602,
  -32030), whatever the path spelling. Rule: a schema field is a promise
  about the protocol, not about this build. Probe it.
- **Accepts anything, fails later.** Muse took a made-up model id and kept it
  (the chat then had no usable model), and took an effort the model doesn't
  offer (the next turn failed). Rule: send only values from a list the agent
  gave you just now, and read the result back.
- **Listed but unusable.** The model catalog listed a model the account
  couldn't use; the turn failed with `error.kind` `modelError`. Rule: map
  known error kinds to your own words; never show the host's raw message
  (it carried a request id).
- **"Default" isn't what a new chat gets.** The catalog marks one model
  `isDefault`, but a new chat started on a different one (the user's own
  setting). New Session's first choice is "Muse Code's default", and Effort
  then offers only the tiers every model has, so whichever it is takes it.
- **Not every setting goes in at creation.** `session/start` takes the
  permission profile but not the model or effort. Start the chat on the
  profile, then set model and effort through the same checked calls the
  Change commands use, before the first message; if one isn't taken, keep the
  chat and say which.
- **Lists that need no session.** `model/list` and `permissionProfile/list`
  answered without a `sessionId`, so New Session can offer real choices
  before a chat exists. Probe that rather than assume a chat is needed.
- **Different names for the same idea.** Reject was decision `abort` (it
  also ends the turn), not `denied`. Rule: act on the decision field, not the
  choice id (the schema said ids are open-ended), and prefer the gentlest
  matching decision.
- **Plain text isn't a command.** `/skill args` in a text part reached the
  model as words; only a structured `skill` part ran it. Rule: convert at
  send time, checking the name against a fresh list. The app's own controls
  (`/compact`) are caught before that, and the agent had no skill of the same
  name (checked).
- **Interdependent settings.** A model and its effort: switching to a model
  without the chat's effort made every turn fail. Rule: when one setting
  constrains another, fix the other in the same change and say so.
- **Rate limits look like refusals.** `usage/refresh` is refused within a
  minute of the last one; its fallback `usage/read` has no tier, so the plan
  line vanished. Keep the last good answer and merge it in; cache for the
  same minute.
- **Results that don't say what you need.** `write_file`'s result is "wrote N
  bytes to <path>" whether it created or replaced the file; `edit_file`'s
  carries its own diff and line number. Use what's there (the edit's line)
  and say plainly what can't be known (a write isn't "created").
- **The agent's CLI has more than its protocol shows.** `muse schema`,
  `muse export` and `muse sessions` exist; read `--help` early.

## 2. Permissions and safety

- **Asking for a policy isn't getting it.** Requesting "prompt for unmatched"
  still left the session on Auto-review; only choosing the Ask me profile
  gave a human reviewer. Rule: read the effective policy back and refuse to
  send unless it matches what's saved for the chat.
- **New sessions the agent makes start differently.** Forks and side chats
  began in approval mode `onRequest`, which the app's check refused. A fork of
  a chat started in the agent's terminal took that chat's profile
  (Auto-review), not Ask me; a fork of one started here kept Ask me. Rule:
  set and confirm mode and profile on every new session before use, and
  always set the profile explicitly when the source isn't yours.
- **Restarts undo unsaved choices.** After a host restart a session reported
  no profile until reopened, and reopening applied whatever the app passed.
  Rule: save each user choice with the chat and pass it when reopening.
- **Profiles without a human, everywhere they can be chosen.** Auto-review and
  Unrestricted get the same Yes/No warning, No the default, in Change
  Permission Mode, New Session, Continue Here and New Agent Conversation (a
  relay that runs by itself is where it matters most). Keep the warning text
  in one place (`ui_text.MUSE_MODE_WARNINGS`).
- **A sandbox problem looks like an app problem.** Allowed commands never ran:
  "windows elevated sandbox setup has not run", even after setup reported
  ready. `muse exec` worked; `muse serve` didn't. Rule: before debugging the
  app, reproduce with the agent's own CLI; report upstream (with the user's
  permission) and record the issue in the dev note.
- **"Read-only" can still change the original's record.** `session/fork` of a
  chat started elsewhere never loads or resumes it, but the agent appends a
  note to the original's log (its `updatedAt` and size grow; its items don't).
  That's a product call: the user chose it (2026-12-03) because a text copy
  loses the tool calls. Rule: measure the original before and after any
  "read-only" action on a chat you didn't start, and ask when it changes.

## 3. State, completion and restarts

- **Silence isn't completion.** Never mark a turn done because polls went
  quiet; wait for the agent's own terminal state (`lastTurn.terminal`).
- **Closing the host ends the work.** A stdio host's turns die with it, and
  so does background work it started: a compaction asked for just before a
  probe closed its connection stayed "in progress", and was marked failed the
  next time the chat loaded. Keep the connection open while watching, as the
  app does.
- **Some work never changes the chat's state.** A compaction runs while the
  chat stays idle; only its own history item goes `inProgress`, then
  `completed`. Watch the item, not the chat (bounded, on the pool).
- **A steer becomes its own turn** (id = the steer's commandId), so the chat's
  last turn may be the steer's. Rule: save the ids of everything you sent into
  a turn, and accept any of them as its end.
- **A shared send path can drop a provider's result.** `stop_or_recover`
  reshaped every provider's Stop result into Codex's tuple, losing Muse's
  "nothing was running". Rule: give the new provider its own branch through
  shared plumbing when its result means something different.
- **The store validates every saved key.** A new field the provider saved
  (`terminal`) was refused by `own_store`, and the catch-all turned that into
  "execution unavailable". Rule: change the validator with the field, test
  through the real store, and give save failures their own error message.
- **Shared features listen to one provider's state.** Agent conversations
  learned a member's turn had ended from Codex's and Copilot's runtime state;
  Muse chats have their own monitor, so a Muse member would never hand its
  reply on. Rule: find every hook the feature calls for other providers
  (`_agent_turn_ended`, `_agent_member_asked`, `_agent_member_answered`,
  `_agent_answered`, reply sounds) and call each from the new provider's
  monitor. Read anything heavy (the reply) once, on the monitor's worker.

## 4. Window and menus

- **Handlers aren't the whole story.** Stop Background Task worked when called
  but its menu item was greyed out by a separate enabling rule. Test the menu
  bar too.
- **Branch order in shared handlers.** Granting a capability (`aside`) would
  have sent the provider into Claude's code below; put its branch first.
- **Wrong provider's words.** "Load one of your Claude chats..." for a Muse
  chat. The sweep checks that what's said doesn't name another provider.
- **Generic refusals mislead.** "Not available yet" on a chat started
  elsewhere suggested it might be one day. Use the read-only wording.
- **Spoken keys follow the user's keys** (`key_name(your_key(...))`); a
  hard-coded "Ctrl+Shift+A" fails `tests/test_key_names.py`.
- **Errors are hidden by default.** `safe_reason` let only Codex and Copilot
  messages through; every Muse refusal became generic until it was added.
- **Double announcements.** Once rows can be Working/Needs you, the list
  announces finished turns too; add the provider to `_runtime_announces`.
- **A turned-off control is a missing control.** New Session showed Model,
  Effort and Permission mode for Muse but disabled, so Tab skipped them and
  the user reported them "missing". Rule: offer real choices, or leave the
  control out; don't show one disabled.
- **Provider lists live in more than one place.** The New Session dialog only
  offered Muse when Codex or Copilot was also available; agent conversations
  had their own list (`agents._PROVIDER_NAMES`) and Send Reply to Another Chat
  another (`relay.NEW_KINDS`). Grep for every hard-coded provider tuple.
- **Companion files for older releases.** A conversation with a new member
  goes in a file of its own, and with two separate providers, in the newest
  one's file: a release that knows the older provider but not the new one
  would otherwise load it, drop it and save over it.

## 5. History display and status

- **Unknown item kinds** (`skillRead`) and **shortened items** (`truncated`)
  each triggered a chat-wide "Error" warning. Fix: show the known kind as an
  activity line, mark a shortened item where it is, warn only for items that
  truly can't be read. Diagnose with counts of kinds, never content.
- **Status is per host.** A session's status was its load state in the host
  asked; the app's own host knows chats started here, not ones running in a
  terminal. The machine-wide registry (`muse sessions --json`) was empty on
  Windows. So: real status for chats started here, "status unavailable" for
  the rest.
- **Durable side effects.** Each side chat was a permanent chat in the
  agent's list; the user chose to build Ask Aside and hide them here.
- **Sub-agents: the status field lies.** A sub-agent item's `status` stayed
  `inProgress` after the work was done; `controlStatus` (`running`,
  `resultReady`, `recoveryPending`) is the truth, and a `running` one in a chat
  that isn't working was left behind by a workflow that ended. Sub-agent chats
  are readable with the history connection but not listed.
- **Tool calls are the data behind several menus.** Changed Files, the
  Commands tab and sub-agents all come from the history's tool-call items;
  read them in one module (`muse_changes`) and key each to its message.

## 6. History after compaction: rebuilding from a second source

- **Compaction rewrites history.** Afterwards `session/read` returned only an
  `earlierHistory` item (the earlier messages as role and text, no tool calls)
  and the compaction, and `view/page` was reset too. Every compacted chat
  showed one line and a warning; Changed Files and Commands lost everything
  before it. The agent also compacts by itself when a chat fills up.
- **The raw log keeps everything.** `log/page` (with `rawLog`) served every
  record, through the protocol, not the agent's files. Its records are the
  runtime's own (snake_case, `payload_type`, nested `event.kind`).
- **Prove a rebuild before building on it.** The method that worked: rebuild
  from the second source for every chat that was never compacted, compare
  field by field with what the history gives, and treat any difference as a
  failure (a go/no-go gate, counts only, no content). The first pass matched
  58 of 78 chats; the differences pointed straight at the two wrong rules
  (turns counted from user intents instead of run starts; outcomes taken from
  the result text instead of `tool_batch.effect.terminal`). After fixing them,
  77 of 78 matched; the last is understood (a command left in the background).
- **Plan for the source refusing.** 15 older chats refused `log/page` with an
  internal error. Fall back to what the history keeps, say so in the
  conversation, and don't ask again on every refresh.
- **Don't add what the history still has.** Skip rebuilt calls whose call id
  the history already lists, and keep the reader's place in the log so a long
  chat is read once.
- **Some states are inferred, not recorded.** A sub-agent's `recoveryPending`
  appears in the history but in no `status_updated` record: `session/read`
  works it out from a workflow's recovery outcome (`in_flight_children`). And a
  finished sub-agent's last status record still says running; `result_ready`
  is what finishes it. The gate found both in one pass. Rule: when a field
  won't match, search the raw records for the item's id near words like
  "recover" or "cancel" before inventing a rule.
- **A stopped command has no terminal outcome.** A command sent to the
  background and then cancelled ends with its task's `cancelled` record, not
  a tool effect's terminal record; link calls to tasks through the effect's
  `task_id`.
- **Not every run is a turn.** A workflow's result starts a run of its own
  with no prompt and no user message; a steered message's run has no prompt
  either, but is a turn. The inbox record that starts each says which
  (`background_task_terminal` or `user_steer`). Check turn counting against
  the history's user messages in every chat, not only the gate's matches:
  the gate passed while 4 chats counted turns differently, as no tool call
  fell in those runs.
- **Rebuild only what came before the compaction.** Find the compaction's
  own record in the log (Muse: `context_compaction_installed`) and stop
  there. The log is read after the history, so it can already have
  something newer the history hasn't; that's the history's to show.
- **Look for the agent's own answer before inferring one.** Muse's
  `session/read` already listed the sub-agents a compaction pruned, with
  their status (`prunedSubagents`); it was found only when a new version's
  schema was compared field by field. Before rebuilding anything, search
  the schema's results for the thing's name ("pruned", "earlier",
  "compact"). Use its word for status, and the rebuild for what it lacks.
- **What's rebuilt has to settle.** Something from before a compaction that
  never said it finished isn't running unless its own chat says it is.
  Settle it once (done, failed or stopped) and stop reading it.

- **Time a long chat's slowest call before choosing limits.** Opening a
  17-turn Muse chat took 18 to 21 seconds against a 15-second limit, and
  closing the host on a timeout lost the chat being opened, so every retry
  timed out the same way. What fixed it, beyond a longer limit for calls that
  load a chat: requests go side by side, matched by id (the agent answered a
  read in 0.2 seconds during a 21-second open, so check that it does); a
  timed-out request is given up on, its late answer ignored, and the host is
  closed only if it said nothing at all meanwhile; and the slow call runs
  outside the lock every chat shares, so another chat's Stop isn't held up.

## 7. Consistency across providers

The user's rule: features behave the same across providers unless the agent
truly can't. Before deciding how a command treats the new provider, check what
Claude, Codex and Copilot do in the same situation, and match it.

- **Read-only chats aren't refused by default.** Usage and Context works for
  every chat of the other providers; a chat started elsewhere shows the plan's
  lines and "Context: known only for chats started in The Chat Place."
- **Same wording, same place.** Codex's and Copilot's read-only notes don't
  mention Continue Here, so Muse's doesn't either; `/compact` is a chat
  control in Insert Command or Skill, as Codex's is, and doesn't ask first, as
  Codex's doesn't.
- **Same visible names.** Lists and dialogs use `provider_label` ("Muse Code"),
  never `provider.capitalize()` ("Muse").

## 8. Process, docs, CI and release

- **Edits through shell heredocs mangle escapes and quotes.** `C:\work`
  became an invalid escape, `\a` became a bell character, `\T` and `\t`
  vanished. Prefer the Edit tool, or a Python edit script written with the
  Write tool; compile with `python -W error` right after.
- **A probe's check can match ordinary text.** Searching every message for
  "couldn't be" hit normal conversation text; check by the warning's own key.
- **Release notes move when a release tags them.** The open notes file is the
  highest version without a tag. Muse's entries moved from 0.6.1 to 0.6.2,
  then 0.6.4, then 0.6.5 as main released; an entry about a change to an
  already-released feature becomes its own Fixed entry.
- **Merging main:** expect conflicts where two features add a branch at the
  same spot; keep both, never just one side.
- **Keep both CLAUDE.md and AGENTS.md.** Muse Code's own instructions call
  AGENTS.md canonical and fold CLAUDE.md into it, and an agent did delete
  CLAUDE.md on this branch. `tests/test_project_files.py` now fails if either
  goes. Never move content between them as part of a provider's work.
- **CI doesn't run on a conflicting pull request.** No checks started after a
  push; the PR had become conflicting with main. Check `mergeStateStatus`
  before assuming GitHub lost the push.
- **Main moves under you.** A test passed locally and failed on CI because
  pull-request checks run on the branch merged with main, which had changed
  the wording under test. Read the failure, merge main, fix forward.
- **macOS runners.** Jobs sat unacquired or hit the time limit. Read the
  annotations ("not acquired", "exceeded the maximum execution time") before
  blaming a test; an empty commit re-runs everything when you can't re-run a
  job.
- **Don't cancel a run you need.** A push cancels the branch's running checks;
  commit locally and push once the run you're waiting on has finished.
- **CI finds timing bugs a fast PC hides.** Two Muse tests that passed every
  time locally failed on CI's first run, and both were about time:
  - **A real bug.** A new chat is waited for in rounds, each needing an
    answer to some other request to show the host is alive. Near the
    deadline the last round could be a few milliseconds (a wait on Windows
    can wake a millisecond early); no answer comes in a sliver, so a host
    that answered all along was called stuck and the whole connection was
    closed. Fix: a round shorter than a full one is judged with the round
    before it. Reproduce such a bug deterministically before fixing it: a
    fake clock (`monkeypatch` the module's `time.monotonic`) and a fake
    `Event` whose `wait` advances the clock a little less than asked.
  - **A test bug.** A test waited a fixed 0.1 seconds for a timer thread's
    0.05-second message; a loaded macOS runner fired it later. Wait for the
    condition itself, with a generous cap (`while not done and time <
    deadline`), so a slow runner only takes longer and a real bug still
    fails.
  - Rule: in tests of concurrent code, never sleep a fixed time for
    something another thread does, and look at any loop whose last
    iteration can be shorter than the others.
- **Reading a failed or stuck CI job.** `gh run view --log-failed` gives
  nothing while other jobs of the run are still going; fetch the job's own
  log with `gh api --allow-escape-sequences
  repos/OWNER/REPO/actions/jobs/ID/logs` and strip the colour codes. The
  check run's annotations say why a job was cancelled: "not acquired"
  (GitHub had no runner) or "exceeded the maximum execution time". A timed-out
  job may be a slow runner or a hang: see how far it got (macOS reached 98%
  of the tests in 45 minutes) and look for a failure before the limit; one
  was there, and the cancelled job never printed its summary, so read the
  test's own line in the log.
- **CRLF warnings aren't CRLF commits.** Check `git show HEAD:<file>` bytes
  before worrying; a shell's `$'\r'` may not reach grep as a carriage return.
- **Native checks leave chats behind.** The agent had no delete call, so every
  scratch chat stayed in its list. Say which ones, so the user can delete them.
- **Tests that fail locally on unchanged code: check the environment first.**
  59 sound, layout and probe tests failed on one PC and passed in CI. Both
  venvs had app-kit from an older pinned commit, and both reported the same
  version (0.3.0), so pip never said. Compare the commit in the package's
  `direct_url.json` with `requirements.txt`; reinstall only that line with
  `pip install --force-reinstall --no-deps`. A local Python newer than CI's
  (3.14 against 3.12) failed one more: `PureWindowsPath.as_uri()` started
  calling `os.path.isabs`, which a test stubs out. Confirm a failure on a
  clean checkout of the base (`git worktree add --detach`) before calling it
  "not ours".

## 9. When the agent updates itself

- **It updates without asking, and the pin refuses the new build.** Muse
  Code went from 1.4.25 to 1.4.28 by itself one afternoon. The app checks the
  handshake's schema fingerprints against `VERIFIED_SCHEMAS`, so every
  connection failed, and all the window said was "Muse Code session
  discovery is unavailable": the managed connection had turned the real
  reason into "unavailable, check its installation". Find out by connecting
  the way the app does and printing the exception, then compare the binary's
  install time (the install folder, `.muse-version`) with when the trouble
  started.
- **Name the unchecked build.** The fix: the handshake raises its own error
  (`MuseUnsupportedBuild`, a `ShownReason`) that says "Muse Code 1.4.28 isn't
  compatible with this version of The Chat Place yet". Discovery keeps a
  `ShownReason`'s text instead of "unavailable"; the window says it on the
  outage and on F5, and the agent's empty view points to Help, Check for
  Updates instead of F5 and Sign In, which can't help. Rules learned in
  review:
  - Only an unknown fingerprint pair or schema version is "not compatible
    yet". A handshake missing what every build sends, or with the
    experimental API refused, keeps the general refusal: an app update won't
    fix it.
  - Repeat the version only if it's plain ASCII digits and dots (`[0-9]`, not
    `\d`, which matches other scripts' digits): it comes from the agent.
  - A reason can change during an outage (a timeout first, then the
    unchecked build). Say it again when it changes, not only when the outage
    starts.
  - Cached rows stay listed (marked possibly out of date) while the agent is
    refused. Don't write "lists none of its chats".
  - In user docs, don't give the newly supported version as the example of
    an unsupported one; describe the message instead.
- **Checking a new build** (about an hour): read the handshake's
  fingerprints; export both schema surfaces from the new and the last
  checked binary; run `scripts/schema_diff.py` with what the app uses;
  explain every change that isn't an addition (1.4.28: compact gained
  `queued`, but only when the request asks to queue; resume's sub-agent list
  moved to a new definition, but the app reads session/read's; a workflow
  field the app never read went away). Then check natively with the app's own
  code: list and read history, an owned chat through create, send, an
  approval allowed once and completion, and any experimental method still
  granted. Add the pair with tests (accepted, and mixed with the previous
  build's halves refused), the dev note's fingerprints and findings, README,
  user guide and release notes.
- **The first request after an update can be slow.** 1.4.28's first chat
  list took 28 seconds (every later one, on new hosts too, 0.1): it was
  doing something once after updating. With a 15-second limit, discovery
  failed until it finished. Give the list its own limit (`SLOW_REQUESTS`),
  and give each page of it only the time left before the whole list's
  deadline, so a page that starts late can't run past it.

## 10. A chat that gets no reply

- **Turns "completed" with nothing in them.** Both turns of a chat ended in
  seconds with no assistant message. The app read the chat correctly; the
  history held only the user's messages and two hidden "goal-reminder"
  items. The agent's own raw log showed why: each model call "succeeded"
  with 3 stream events and no tokens reported, while a side call on the same
  model worked. The agent's own reminder noticed ("no deliverable") and
  retried, also empty, then dropped its next nudge as a duplicate.
- **How to find it.** Read the chat through the agent's protocol first
  (session/read: counts of item kinds, the last turn's terminal state). Then
  read its raw log, records' types and kinds only, and compare a working
  chat's model calls (events seen, tokens) with the silent one's. Look at
  the time line: the silent chat ran on the old build 15 minutes before the
  update installed, and a chat started in the terminal on the new build
  answered. The likely cause was the service changing ahead of the client;
  say it's a guess unless the log proves it.
- **Rule:** when an agent returns nothing, prove where the reply was lost
  (agent, service, or app) from the agent's own records before changing the
  app, and ask the user to try the same prompt in the agent's own terminal.

## 11. Security review

A security review of the whole Muse branch found nothing to fix. These are
the places it traced untrusted text (history, replies, titles, paths, tool
output) into, and what made each safe. Hold a new provider to the same:

- **Starting the agent:** an argument list with fixed arguments, never a
  shell or cmd.exe; refuse script wrappers (check for an executable header);
  validate any version file before it becomes part of a path; nothing from a
  chat on a command line; strip credential variables from the child's
  environment.
- **Allowlists per connection:** history can only list and read; requests
  from the agent are refused on the history connection, and the execution
  connection answers only the ones it shows the user, with an empty
  acknowledgement, never a decision.
- **Ownership:** send, approvals and the rest only for the app's own records;
  resume only those; a chat from elsewhere is copied, and the copy's policy
  set and checked before anything is sent.
- **Approvals:** the decision comes only from the user's button, checked
  against a fresh pending list for the same chat, acting on the decision
  field and one-time scope only. Errors, timeouts and crashes grant nothing.
- **Rendering:** history becomes ordinary messages through the sanitizing
  renderer; nothing passes raw HTML; code fences longer than any backtick
  run inside.
- **URLs:** open only `https` addresses with a host, no credentials and no
  control characters.
- **Logs and the window:** the error's type and the app's own words only;
  numeric codes, never the agent's message text.
