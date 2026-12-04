# Reading another computer's chats: the host and client prototype (#171)

Milestones 1 and 2 of the prototype planned on #171 ("Prototype plan (decided 2026-12-03)"), on
the `experiment/remote-host` branch. Not for merging as is: it proves the shape before the full
build is planned. Milestone 1 is the host and client; milestone 2 adds the window (File, Connect
to Computer), the Settings check box and the smoke test's check, below.

## Pieces

- `thechatplace/remote_host.py`: `thechatplace --host-stdio` (`python -m thechatplace
  --host-stdio` from source). No window, no updater; started from `app.main` before anything else,
  like `--session-tools-mcp`. stdout carries only the protocol (`sys.stdout` is pointed at stderr).
- `thechatplace/remote_client.py`: `HostClient` starts the host as a child process and makes one
  request at a time with a timeout. `local_command()` runs it on this computer;
  `ssh_command(host)` builds `ssh -o BatchMode=yes -o ConnectTimeout=15 -T -- <host> thechatplace
  --host-stdio` as an argument list. `python -m thechatplace.remote_client [host]` prints hello,
  the list and the newest readable chat's last five messages, for trying it by hand.
- `platform_paths.computer_name()` and `platform_paths.ssh_program()` (Windows' own
  `System32\OpenSSH\ssh.exe` first, then PATH).
- The setting `remote_hosting_enabled` in the app's settings file (`speech.json` in the app's data
  folder, `SpeechSettings`). Off by default; only a JSON `true` turns it on. Settings has its check
  box (below). `remote_recent_computers` keeps Connect to Computer's recent computers, newest
  first, at most 10, each checked as a name ssh can be given (`remote_client.clean_recent`).

## The window (milestone 2)

- **File, Connect to Computer...** (`commands.py`: `connect_to_computer`, access key M, no
  shortcut key; `MainFrame.on_connect_to_computer`). One modal dialog,
  `ui/remote_computer.py`'s `RemoteComputerDialog`, in Tab order: Computer (a combo box of the
  recent computers, the newest filled in), Connect, Chats, Read, Messages, Show tool activity,
  Status (a read-only box, so it can be read again) and Close. Escape closes it.
- Focus starts on Computer. Enter there connects; once connected the title is "Chats on <name>,
  read-only" (the name the host gave in `hello`) and focus moves to Chats, the first selected.
  Enter (or Read) on a chat reads its newest 200 messages into Messages, focus there on the newest;
  Enter on a message opens it in full (the window's own reader, formatted or plain, as Settings
  says, with paths left as text: they're the other computer's), Ctrl+C copies it. F5 lists the
  chats again on the same connection, staying on the chat you were on. Tool activity is hidden
  unless Show tool activity is checked.
- Connecting, connected, failed and lost are put in Status and spoken: answers to what you did
  through the window's `_feedback` (not interrupting, after focus has moved), a failed or lost
  connection through `_say`. A lost connection empties Chats and says so in the title. A failure is one plain sentence about what to do (`remote_client.explain`), worked out
  from the error code and everything ssh wrote to stderr: hosting off ("On <computer>, open The
  Chat Place's Settings, check ..."), an unknown or changed host key, a refused sign-in, an
  unknown name, a refused or unreachable connection, The Chat Place not starting there, no ssh.
- **Threads and lifetime.** ssh is started and every request made on a thread; results come back
  only through `wx.CallAfter`, and are dropped when the window has gone or another computer was
  chosen since. The connection lives in a holder apart from the window: `Destroy` and the
  window's own destroy event (told apart by class) close it, off the UI thread. A connection that finishes
  starting after the window closed is closed as it's handed back (`_Connection.adopt`). A failure
  that ends the connection closes the client on its thread first, so all of ssh's stderr is there
  to explain it. An error the host gave in answer to the request's own id (`not_supported`,
  `unknown_session`, `internal_error` reading one chat; `RemoteError.answered`) keeps the
  connection.
- Not noticed until the next request: a host that ends while nothing is being asked. One request
  at a time; Read while another is out says so and does nothing.
- **Settings**: a check box, off by default, whose label is its spoken name and says what it
  allows: "Let other computers read this computer's chats, read-only, over SSH. Anyone who can
  sign in to this computer with an SSH key you've added can then read all of its chats". No
  access key (every letter is taken in Settings). The host's `hosting_off` answer names it.
- **Smoke test**: `--smoke-test` reports `remote_host`: the host answers `hello` in-process, and
  started as a child (`local_command()`: the built app with `--host-stdio`) answers on its stdin
  and stdout, `hosting_off` (the usual answer where builds run) or `hello`. `remote_host`,
  `remote_client` and `ui.remote_computer` are named with `--hidden-import` in the four
  PyInstaller command lines, though static analysis finds them too.
- **Probe**: `connect-computer`, `connect-computer-chats` and `connect-computer-failed` in
  `tools/ui_probe.py`, on a made-up host (`ProbeComputer`), no ssh. `fake_env` replaces
  `remote_client.connect` with one that refuses, so no test or probe run can start ssh. Orca's
  steps open it, Tab to Connect and Escape out.
- Tests: `tests/test_ui_remote_computer.py` (windows; CI only) and the windowless ones in
  `tests/test_remote_host.py` (recent computers, the settings round trip, every explanation, the
  smoke test's check against a child host).

## Protocol (version 1)

JSON lines, UTF-8 in; responses are ASCII with `\u` escapes, so a lone surrogate in a transcript
(half an emoji) can still be sent. One request, one response, in order. The host ends when stdin closes.

Request: `{"id": <id>, "op": "<operation>", "params": {...}}`. `id` is a whole number from 0 to
2^53-1 or a string of 1 to 64 characters; `params` is optional; no other fields.

Response: `{"id": <id>, "ok": true, "result": {...}}` or
`{"id": <id or null>, "ok": false, "error": {"code": "...", "message": "..."}}`. The id is echoed
when the request had a valid one; null otherwise.

| Operation | Params | Result |
|---|---|---|
| `hello` | none | `protocol`, `app`, `version`, `computer`, `operations`, `limits` |
| `list_sessions` | none | `sessions`: `id`, `title`, `provider`, `kind`, `state`, `detail`, `last_activity_ms`, `last_activity` (ISO 8601, UTC), `archived`, `readable` |
| `read_session` | `session` (an id from the latest listing), `limit` (1 to 500, default 100) | `session`, `title`, `total`, `omitted`, `messages`: `kind`, `text`, `timestamp`, `assistant`, and `speaker` and `cut` when they apply |

Error codes: `parse_error`, `too_long` (a line over 4096 bytes, refused unparsed and the rest of
the line thrown away), `invalid_request`, `unknown_operation`, `invalid_params` (unknown, missing
or wrongly typed parameter; `true` is never taken for a number), `unknown_session`,
`not_supported`, `hosting_off`, `internal_error` (the exception's type only, never its text,
which can hold paths). The client adds `timeout`, `host_exited`, `bad_response`, `ssh_missing` and
`invalid_host`.

When hosting is off the host writes one `hosting_off` response with a null id and exits with 3;
any argument after `--host-stdio` gets `invalid_request` and exit 2.

## What it reads, and what it doesn't

- **Claude**: the list is `hub.collect`, the same gathering the window uses (desktop app, Cowork,
  terminal and the app's own chats), with the app's own records from `OwnSessionStore`. A chat is
  read through `SessionController([ClaudeConversations()]).read`, the window's reader, so kept
  history and transcript quirks behave as in the window.
- **Codex and Copilot**: the app's own chats are listed from its store with state `status
  unavailable` and `readable: false`; `read_session` answers `not_supported`. Codex history comes
  through its app-server, which the host doesn't start. Other Codex chats (not started in The
  Chat Place) aren't listed.
- **Sizes**: a message's text over 16,000 characters is cut and marked `cut`; a read returns the
  newest `limit` messages and stops adding older ones past about a million characters, counting
  what it left out in `omitted`.
- **Ids**: each listing makes new random ids (16 hex characters) and forgets the last listing's.
  The client never sends a path, a provider's id or a folder, so it can't name a file.
- **Writes**: none. The app's own store is opened read-only (`OwnSessionStore(read_only=True)`):
  an old-format store isn't migrated and a damaged one isn't moved aside, as the window would.

## Tests

`tests/test_remote_host.py`: the protocol and each refusal in-process with fake data sources;
the real data sources against invented sessions (`tests/records.py`); the client's argument
lists, host-name checks, timeout, a host that ends and bad answers (against small fake hosts);
and two round trips that start the real host as a child process.

A child process can't be monkeypatched, so it's pointed at temporary folders through the
environment variables the app already reads: `APPDATA`, `LOCALAPPDATA`, `XDG_CONFIG_HOME`, `HOME`,
`USERPROFILE` and `CLAUDE_CONFIG_DIR`. Nothing test-only was added to the app.

## Still to do for milestone 2

- The window's keyboard walk in the test VM (Tab and Shift+Tab all the way round, Enter, Escape)
  and the visual probe's pictures of its three surfaces, per CLAUDE.md.
- OpenSSH server in the test VM, and a key in its `authorized_keys` locked to the host:
  `command="<path to TheChatPlace.exe> --host-stdio",restrict ssh-ed25519 ...`. With `command=`
  the remote words the client sends are ignored, so a path with spaces on the other computer is
  no problem (the client refuses spaces in the words it sends).
- A built app must be able to use stdin and stdout without a console (the Windows build is
  `--noconsole`); the smoke test's check (above) proves it on the next build of this branch.
- Host keys: `BatchMode=yes` refuses an unknown host key, so the first connection needs the key
  accepted outside the app (or in-app host-key confirmation, which is later).
- Codex reading needs the host to start Codex's app-server, or a reader that works without it.
- A test build for trying it.
