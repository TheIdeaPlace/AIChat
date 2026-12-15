# Messages from other Claude sessions: the shapes

How a message another Claude Code session sends (SendMessage) reaches a session's transcript and
`claude -p`'s output, and what The Chat Place does with each (#123, #891, #906). The parsing is in
`transcript.py` (`peer_message`, `_attachment`, `_cross_session`); `claude_cli.py` asks it too.

## In the transcript

Three shapes, all read as a "From <name>" message:

1. **One that starts a turn, Claude Code 2.1.333** (a real run of 2026-12-14, 0.6.7 bld12). A
   `user` record with `isMeta: true` and a top-level `origin`:
   `{kind: "peer", from: "uds:…", msg_id, name, fromMode, body, verifiedLocal}`. Its text is a line
   of Claude Code's ("Another Claude session sent a message:"), the
   `<cross-session-message from="…" from-name="…" from-mode="…">` wrapper, and a line after it.
   `isMeta` would make it hidden context and the text doesn't start with the wrapper, so the
   `origin` is looked at first. The name and body come from `origin`; if either is missing or
   isn't text, from the wrapper, read up to its last closing tag.
2. **One that starts a turn, older versions.** A plain `user` record whose text is the wrapper
   alone (`from-name`, or `name` and `encoded="1"` in still older ones).
3. **One that arrives while Claude is working.** An `attachment` record, `queued_command`, with
   `origin.kind == "peer"`. Seen with 2.1.333 in the second run of 2026-12-14 (0.6.7 bld14):
   `attachment` has `type`, `prompt`, `source_uuid`, `delivery_id`, `commandMode`, `origin`,
   `timestamp`, `isMeta` and `reminderId`, and its `origin` is the same object as shape 1's.
   The chat stayed in one turn and answered within it, with one "From" row.

A subagent's report coming back has a peer origin too (`handback`, `senderTaskId`, an
`<agent-message>` prompt) and is left out. Any other `origin.kind`, or an `origin` that isn't an
object, changes nothing: the record is read as it would be without it.

## On `claude -p`'s output

A message that arrives while the process is kept open and idle starts a turn: `command_lifecycle`
"queued" and "started" with no `wakeup_source`, a fresh `system/init`, the message, the reply,
`result`, "completed". Seen with 2.1.331 for a message typed on claude.ai, which is replayed as a
`user` record with `isReplay` and an `origin`.

**A message from another session, captured with 2.1.333** (2026-12-14, 0.6.7 bld14; the stream
is kept with that build's acceptance results). The runner's assumption, that the replayed record
carries the transcript's `origin`, is confirmed:

- `session_state_changed` "running", then `command_lifecycle` "started" with no `wakeup_source`
  and no "queued" before it (a message from claude.ai has "queued" first).
- A fresh `system/init`.
- The replayed `user` record: `type`, `message`, `session_id`, `parent_tool_use_id`, `uuid`,
  `timestamp`, `isReplay: true`, `isSynthetic: true`, and a top-level `origin` of
  `{kind: "peer", from: "uds:…" (a named pipe), msg_id, name, fromMode, body, verifiedLocal: true}`.
  No `isMeta` here, unlike the transcript's record. `message.content` is a plain string: Claude
  Code's line, the wrapper, and a paragraph after it. The record's `uuid` is the `command_uuid`
  of the "started" lifecycle.
- The reply, then a `result` record that carries the same top-level `origin`; `command_lifecycle`
  "completed"; idle.

So "started" with no `wakeup_source` gives the runner's "woke" for Remote Control, and this
record then gives its "peer" event: the message is said as one from that session and its reply
as a plain reply. `tests/fake_claude.py`'s remote mode (`FAKE_CLAUDE_REMOTE_FROM`) has the same
events, but marks its record `isMeta` as the transcript does and sends "queued" first; neither
matters to the parser, which reads the `origin`.

A message from another session doesn't need Remote Control, so it also wakes a chat kept open
only for a check Claude set. The runner doesn't take that `command_lifecycle` as a message (Remote
Control isn't on), so there's no "woke"; from "running" while idle it still times the turn from
its start, and the peer `origin` on the first message taken in still gives the "peer" event.
Seen on 2026-12-14: with Remote Control off and the process kept open for a check, the message
arrived and started a turn in the kept process; the chat said "message from" the sender, then
its reply with "Scheduled check at 3:31 PM."; a From row; and the check still ran at its time.

## What was seen on 2026-12-14

Two runs with Claude Code 2.1.333: 0.6.7 bld12 in the morning, bld14 in the afternoon.

- A message to a chat that was only online reached it and started a turn (both runs).
- One that arrived mid-turn joined the turn (bld14; shape 3 above).
- One to a chat kept open only for a check, with Remote Control off, started a turn (bld14).
- With both chats online, the answer got back and started a turn in the sender (both runs).
- With the asking chat offline, two outcomes, both Claude Code's doing. In bld12's run the asked
  chat said it couldn't reply: the sender's socket had no inbox. In bld14's run it found the
  offline chat's Remote Control session, which is kept on claude.ai between turns, in
  ListAgents, sent its answer there, and said it was queued until that machine reconnects.
  Nothing arrived in The Chat Place either time. Whether such an answer turns up when the chat
  next goes online wasn't seen.
