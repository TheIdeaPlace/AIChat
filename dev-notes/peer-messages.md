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
   `origin.kind == "peer"`. Not seen with 2.1.333 yet: the run of 2026-12-14 had none.

A subagent's report coming back has a peer origin too (`handback`, `senderTaskId`, an
`<agent-message>` prompt) and is left out. Any other `origin.kind`, or an `origin` that isn't an
object, changes nothing: the record is read as it would be without it.

## On `claude -p`'s output

A message that arrives while the process is kept open and idle starts a turn: `command_lifecycle`
"queued" and "started" with no `wakeup_source`, a fresh `system/init`, the message, the reply,
`result`, "completed". Seen with 2.1.331 for a message typed on claude.ai, which is replayed as a
`user` record with `isReplay` and an `origin`.

**Not captured yet:** the output for a message from another session. The runner assumes the
replayed record carries the same `origin` the transcript's does (`kind: "peer"`). If it does, the
runner emits a "peer" event and the reply is a plain reply; if it doesn't, the "From" row still
shows (that's the transcript's), but the reply is announced as one "over Remote Control".
`tests/fake_claude.py`'s remote mode (`FAKE_CLAUDE_REMOTE_FROM`) is built on the assumption.

A message from another session doesn't need Remote Control, so it may also wake a chat kept open
only for a check Claude set. The runner doesn't take that `command_lifecycle` as a message (Remote
Control isn't on), so there's no "woke"; from "running" while idle it still times the turn from
its start, and a peer `origin` on the first message taken in still gives the "peer" event. Whether
Claude Code delivers a message to such a process hasn't been tried.

## What was seen in the run of 2026-12-14

- A message to a chat that was only online reached it and started a turn.
- With the sending chat not online, the answer was turned away (its socket had no inbox). With
  both online, the answer got back and started a turn in the sender.
