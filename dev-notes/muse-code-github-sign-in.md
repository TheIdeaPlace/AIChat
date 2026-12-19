# Muse Code chats: Git over HTTPS and your GitHub sign-in (Windows)

Research and design for #701, December 2026. Checked against Muse Code 1.4.28
(`muse-bin-1.4.28-R10562.1`) on Windows 11, with Muse's sandbox on.

## What the sandbox is

`muse sandbox windows check` reports `backend=windows_elevated` and
`sandbox_users_ready=true`. A chat's commands run as a local sandbox account
(`whoami` said `<computer>\muse-sbx-r1`), not as the user. Muse's own docs
don't describe this; their sandbox page is a 404, and Permissions says only
that Windows uses "a Windows sandbox". What we found by running commands in it:

| Check | Result |
|---|---|
| Account | `muse-sbx-r1` |
| `USERPROFILE` | still the user's (the environment is inherited) |
| A variable set on `muse serve` | reaches the command, unchanged |
| Credential Manager (`cmdkey /list`) | 0 entries; the user's own has 40 |
| `git ls-remote https://github.com/...` | fails: `schannel: AcquireCredentialsHandle failed: SEC_E_NO_CREDENTIALS` |
| The same with `-c http.sslBackend=openssl` | works |
| `gh` (honours `HTTPS_PROXY`) | reaches api.github.com |
| `curl.exe`, Windows PowerShell `Invoke-WebRequest` | don't get through Muse's proxy (`proxy-only`, the default network mode) |
| `gh api user` without a token | `Requires authentication (HTTP 401)` |
| With `GH_TOKEN` and a git helper passed in | `gh api user` gives the login; `git ls-remote` of a private repo works |

Schannel fails because the sandbox account has no loaded Windows profile, so
it fails for public repositories as well: Git over HTTPS from a Muse chat
never worked on Windows. That's the separate SSL fix.

## Where the sign-in is

Read with `CredEnumerateW`, listing names and sizes only:

- `gh:github.com:` (GitHub CLI's active account) and `gh:github.com:<login>`:
  UTF-8 `gho_` OAuth tokens. The scopes were `repo`, `workflow`, `gist`,
  `read:org`.
- `git:https://github.com` (Git Credential Manager): UTF-16-LE, user name set.

## Muse Code's secret scanner

We printed a made-up `ghp_` token with a valid checksum from a command:

- Plain, it showed as `[REDACTED]` in the tool result the model got, in the
  run's output and in the final answer. Read through Muse's file tool, it was
  `[REDACTED]` too.
- Base64-encoded, or with spaces between the characters, it reached the model
  whole.

So the scanner stops accidents, not a model that wants the token. The
setting's label and the guide say plainly that the AI can read it.

## What the app does

All in `platform_paths` (`muse_execution_environment`,
`start_muse_execution_server`), only for the Muse process that runs chats
(`ManagedMuseExecution`), never history's or the sign-in check's:

- **On Windows, unless Settings turns it off** (`muse_git_openssl`, on by
  default): `http.sslBackend=openssl`, through `GIT_CONFIG_COUNT` /
  `GIT_CONFIG_KEY_n` / `GIT_CONFIG_VALUE_n` (added after any you've set), so no
  config file is written. Off, nothing is added.
- **Your GitHub sign-in is never passed on.** An earlier version of this
  branch read it from Credential Manager and gave it to the chats' Muse
  process as `GH_TOKEN`, with a git helper scoped to github.com, behind a
  Settings option that was off by default. It was taken out at review (#701):
  every command in every Muse Code chat gets that environment, so any of them
  could read the token, not only git, and Muse Code's secret scanner hides a
  token in output but not one a command encodes. A `GH_TOKEN` someone sets
  themselves, ideally a fine-grained token, reaches the chats as any variable
  does; the README and the user guide say so.
- It's read each time the chats' Muse process starts. All the app's Muse chats
  share that one process, so the setting is for all of them, and a change
  counts from the next start (the label says "from the next restart").

## OpenSSL is a setting, on by default

The OpenSSL setting overrides `http.sslBackend=schannel`, which is Git for
Windows' installer default. In the sandbox schannel always fails, so the
override is needed. Muse's Unrestricted profile runs commands as the user,
outside the sandbox, where schannel works. Someone whose company's root
certificate is only in the Windows certificate store could then lose git over
HTTPS in an Unrestricted chat. So it's Settings' **Use Git's OpenSSL connection in Muse Code chats**
(`muse_git_openssl`, Alt+C, on by default, Windows only, from the next start),
so that person can turn it off. Off, nothing is added to git's
settings.

Checked by hand on 2026-12-10 (one `muse exec --permission-profile
:unrestricted` turn; `--approval-mode` can't be combined with a profile, and
Unrestricted approves everything anyway):

| Check | Unrestricted | Sandboxed |
|---|---|---|
| Account | the user | `muse-sbx-r1` |
| git with schannel | works | fails |
| git with OpenSSL | works | works |
| Credential Manager entries visible | all 40 of the user's | 0 |

So Unrestricted chats can already use the user's own `gh` and Git Credential
Manager sign-ins. A command in an Unrestricted chat can reach every saved
credential the user has, not only GitHub's. That's Muse Code's design; the app
asks before a chat switches to Unrestricted, and the question says so.

## If it's ever offered again

- A per-chat choice needs a second Muse process for chats with the sign-in.
- A helper that asks you before each use (a named pipe back to the app) would
  announce each use, but the model could still read what it was given.
- Ask Meta for a way for a client to supply a credential (an MSP request the
  client answers), or for the sandbox to reach the user's sign-in itself.
