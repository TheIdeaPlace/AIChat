# Claude Duet in The Chat Place (#878)

What was tried and read from 2026-12-25 to 27. "Tried" and "read" are kept apart.

## Ways in

- **Claude Code's own messaging tool: tried, works one way so far.** A chat of The Chat Place's on
  a PC, with Remote Control on, called `SendMessage` with a Duet task's session id. It arrived in
  the task within seconds, marked as a message from another Claude session, with the chat's name.
  The sender was told only "accepted by the server", not that it was read. Documented at
  code.claude.com/docs/en/cross-session-messaging. An answer coming back from Duet has **not**
  been tried.
- **`claude -p "message" --cloud <session id>`: tried, refused.** Documented for cloud sessions,
  but a Duet chat limited to trusted devices answers "elevated session requires a trusted device
  (HTTP 403)". That limit is the account's protection: don't look for a way round it. Without an
  id, `--cloud` starts a new cloud session, so never pass an empty one.
- **A scheduled task's API trigger: read, not tried.** A POST with that task's own token starts a
  run. 30 an hour for each task, and nothing comes back but a link.
- **A connector of our own: works with the real Claude Code here, not yet with Duet.** See "The
  mailbox" below. It carries a conversation both ways and needs a public https address.
- **claude.ai's private endpoints, or its sign-in token: no.** Anthropic's Consumer Terms, section
  3, bar automated access "except when you are accessing our Services via an Anthropic API Key or
  where we otherwise explicitly permit it", and Claude Code's legal page says developers may not
  collect or store Claude.ai credentials or session tokens.

## What Duet makes of it

A message sent this way is marked as another session's, not the user's. Duet is told it can't
approve anything: a send, a purchase or a permission still has to be answered in Duet's own app.

## The carrying chat (`thechatplace/duet.py`)

Claude makes the `SendMessage` call, so it could reword the message. `isolatePeerMachines` has
Claude Code ask first, and The Chat Place's answer puts the user's words and the address in, as
the Agent SDK's "approve with changes" allows. Claude is asked to send a placeholder and never
gets the words. Each message is one call allowed; everything else is refused.

The address goes back exactly as Claude Code asked with it. By then it has turned the session id
into its own form (`bridge:cse_...`), and answering with the bare id gets "No agent named ... is
reachable", so nothing is sent. That is what the first real run of `tools/duet_probe.py` found, on
2026-12-27 with 2.1.354. The same run showed that Claude Code does ask before `SendMessage` and
takes a changed input. The second run, the same night, found that it then asks **again**, showing
the changed message, so `Relay` lets that one repeat through if nothing in it differs.

Both are reproduced without an account: the real 2.1.358, a made-up model on localhost
(`ANTHROPIC_BASE_URL`) that calls `SendMessage` with a `bridge:session_...` address. It asks twice,
then stops only at "Cloud sessions need a claude.ai sign-in". Try a change that way first.

`tools/duet_probe.py` tries the whole round trip with a real Claude Code. It needs only Python, and
`--check` stops before anything is sent.

**Sending works** (2026-12-27, 11:56 UTC, 2.1.354): the message reached Duet's main chat within
seconds. **The answer didn't come back in the 8 minutes.** Duet addresses a session by its name as
well as its id, and earlier test chats had the same name, so it needed a card, which wasn't
answered in time. So a Duet chat here needs a name that no other session has.

## Why messaging alone isn't enough

Duet can answer a session only while its person wrote to it recently, or with a card each time, and
words typed here don't count as writing to it. The card also closes when something else wakes Duet.
So `SendMessage` can deliver a message but can't hold a conversation. Those limits are deliberate:
don't look for a way round them.

## The mailbox (`relay/index.php`, `thechatplace/duet_mailbox.py`)

One PHP file on the user's own web host, added to their Claude account as a custom connector
(claude.com/docs/connectors/custom/add-unlisted). Two tools: `wait_for_message` and
`reply_and_wait`. A wait is an MCP task (code.claude.com/docs/en/mcp, "MCP tasks"): Claude's side
asks for its state every couple of seconds, no model runs meanwhile, and the result starts a turn.
The Chat Place sends and fetches with two plain requests and a key of its own. No model runs on
the PC, Remote Control isn't needed, and the words go exactly as typed.

Tried on 2026-12-27 with the real Claude Code 2.1.358 and a made-up model on localhost: two
messages went out and both answers came back, each in about 1.2 seconds with a model that answers
at once. In `claude -p` tasks need `--input-format stream-json` and `CLAUDE_AUTO_BACKGROUND_TASKS=1`.

Not tried, and needs the user's own account: Duet itself; whether each tool can be set to run without
asking; how long a wait lasts (Claude's documentation says it's followed for seven days); and what
happens when Duet's main chat is replaced by a new session, which will need to start a wait again.

What it can't do, by design or by nature: approve anything in Duet, show what was said in Duet's own
app, or carry cards, buttons and files. The conversation is kept on the web host for seven days, in a
folder outside the web site. Before release: sign-in by OAuth rather than a key in the address, and
a host for people without a web site.
