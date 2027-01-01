# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

**Keep both `CLAUDE.md` and `AGENTS.md`.** Other AI assistants (Codex, Muse Code) read
`AGENTS.md`, which points here. Never delete, rename or merge either file into the other;
`tests/test_project_files.py` checks both are there.

## What this is

The Chat Place: a wxPython desktop app for Windows, macOS and Linux (Windows came first) that is a keyboard- and screen-reader-friendly
home for AI sessions in one list, with Claude and Codex now and more providers planned. It shows
arrowable conversations, announces replies and drives sessions of its own through provider
adapters. Claude uses `claude -p`; Codex uses app-server. Subscription chats keep their
subscription sign-in; API-credit chats use separate provider keys and app-owned homes. Shared UI and guide text must be neutral or name the provider. Provider is which AI;
Kind is where the session started. Preserve legacy Claude storage/defaults only at its adapter
and compatibility boundaries. Accessibility with
JAWS and NVDA (VoiceOver on a Mac, Orca on Linux) is the point of the app, so every UI change has
to work by keyboard and be named and announced for a screen reader.

The README is the user-facing spec. It is long and detailed, and it lists the shortcuts, file
locations and behaviour. Keep it in step with behaviour changes. Developer material (running
from source, building, releasing, the source file list) is in `DEVELOPING.md`, not the README:
keep that in step with the build and release scripts.

## Commands

```
./macsetup.sh  |  winsetup.bat  |  ./linuxsetup.sh   # make .venv from requirements-build.txt (replaces an existing one)
.venv/bin/python -m thechatplace                   # run from source (Windows: .venv\Scripts\pythonw TheChatPlace.pyw)
.venv/bin/python -m pytest -q tests                # what CI runs, on Windows, macOS and Linux (under xvfb-run); not on a developer's PC, see below
.venv/bin/python -m pytest tests/test_claude_cli.py -k resume   # one file / one test
BuildAndRelease/MacBuilds/build_macos.sh           # tests, app, Velopack osx feed, .dmg; signed if the keychain has a Developer ID
BuildAndRelease\WinBuilds\build_windows.cmd         # Windows: tests, app, Velopack installer and feed (always unsigned)
BuildAndRelease/LinuxBuilds/build_linux.sh         # Linux: tests, app, Velopack AppImage and linux-<arch> feed (unsigned)
python tools/check_version.py [vTAG]               # print version / check a tag against it
powershell -File tools\ui_probe_vm.ps1 [-Variant light-100] [-Surface settings]  # visual probe, in the test VM (vmtest begin first)
.venv/bin/python tools/ui_compare.py RUN_FOLDER [--accept]   # what changed against testing/visual/baseline/windows
.venv/bin/python tools/coverage_check.py coverage.json [--accept]   # weekly Coverage run against testing/coverage/baseline.json
```

- The full suite builds wx windows (`test_ui_hidden.py`, `test_layout.py`, `test_ui_probe.py` and
  others), hidden but still windows that can take focus and be read aloud. On a developer's own PC
  run only windowless files (for example `test_tasks.py`, `test_transcript.py`, `test_lists.py`,
  `test_claude_cli.py`); run the whole suite in the test VM or let CI run it on the pull request.
- Tests of Windows-only behaviour (made-up `C:\` paths, MSAA via `wx.Accessible`) are marked with
  `windows_paths` / `msaa` / `windows_layout` from `tests/markers.py` and skip elsewhere; ATK names
  (what Orca reads) with `atk`, which runs on Linux only. Use them for new tests of that kind
  rather than letting another platform's CI job fail.
- On Linux, `.venv` uses the distribution's wxPython (`--system-site-packages`; PyPI has no Linux
  wheels), and the window tests need a display: `xvfb-run -a -s "-screen 0 1920x1080x24"` in CI.
- PyInstaller is pinned in `requirements-build.txt`, and `vpk` must match the `velopack` version in
  `requirements.txt` (1.2.161) everywhere it's installed. The PyInstaller command lines live in
  four places that must agree: `build_windows.cmd`, `build_macos.sh`, `build_linux.sh`, and the
  Windows job of `release-thechatplace.yml` (the Mac and Linux jobs call their scripts).
- The built app supports `--smoke-test out.json`. It imports everything and checks the data files
  (each platform's speech scripts, `speech.engine_script_names()`; `WebView2Loader.dll` on Windows;
  ATK on Linux). A new lazily imported module or data file needs adding to those command lines.
- Linux and Mac build internals (which libraries the AppImage keeps, inside-out Mac signing,
  `UpdateMac`, the entitlements) are in DEVELOPING.md, "Build internals". Read them before
  changing `build_linux.sh`, `build_macos.sh` or `sign.sh`.
- Signing secrets come from the `signing` folder of The-Idea-Place-Projects (`repos.json`,
  `sync-secrets.py`; the `signing` skill explains it), not by hand.

## Releasing

The version lives in one place: `__version__` in `thechatplace/__init__.py`, and it's always the
version being worked on (Kelly, 2026-11-26). **Right after a release is published**, bump it to the
next patch version and start that version's notes file, in one PR, before any other work merges.
To release, finish the notes and push the tag `v<version>`; nothing needs bumping then. A minor
version instead is Kelly's call. The release
workflow fails if the tag and `__version__` disagree, or if the notes file is missing. It builds
Windows, macOS and Linux (x64 and arm64) in parallel jobs, and a `publish` job makes the release only
if Windows and macOS succeed (the Windows installer, portable zip and `windows` feed; the notarized
`.dmg` and `osx` feed), with the AppImages and `linux-x64` / `linux-arm64` feeds of each Linux build
that succeeded. Linux is non-blocking until it has a release or two behind it; the updater passes
over a release without its platform's feed (`updater.latest_published_version`).
Versions below 1.0 publish as pre-releases. Every platform updates through Velopack
(`updater.CHANNEL`: `windows`, `osx`, `linux-x64`, `linux-arm64`). Velopack calls every Mac app portable, so the portable check is Windows-only
(`updater.PORTABLE_COPIES_EXIST`). Applied on a Mac, it would switch off every Mac update: the
zip's folder checks would look at `TheChatPlace.app/Contents`, which never has a `current` folder,
so the write check always fails.

**Test builds for Kelly say which build they are** (2026-11-26). Make one with a hand run of the
release workflow, unsigned, with `build_label` set to the folder it goes in (`bld05` for
`testing\tcp\<version>\bld05`; the next number, never reused):
`gh workflow run "Release The Chat Place" --ref <branch> -f sign=false -f build_label=bld05`.
It's packed as `<version>-bld05` (sorted before the release, so an installed one still updates)
and Help, About says "0.6.4, build bld05 (commit … on <branch>, built <date>)". To build work not
yet on main, merge it with main on a `build/bldNN` branch and run from that; delete the branch once
the work merges or is dropped. `thechatplace/build_info.py` and `tools/write_build_info.py` hold the
details; every build path writes `thechatplace/_build.py` (never committed) before PyInstaller.

Only Kelly can release or sign: tags are admin-only by ruleset, and every
signing run (a tag, a hand run with "sign", a `sign-build` pull request) waits for his approval of
the `azure-signing` environment, where the signing secrets belong. After his "go", approve only the
tag run pushed after his go, never a run on someone else's branch (it runs that branch's workflow with the
secrets), then watch it. The run takes a few seconds to appear after the push; wait until
`gh run list` shows it waiting, or `id` comes back empty:

```
id=$(gh run list -R TheIdeaPlace/AIChat -w "Release The Chat Place" -b v<version> --json databaseId -q '.[0].databaseId')
[ -n "$id" ] && gh api -X POST repos/TheIdeaPlace/AIChat/actions/runs/$id/pending_deployments -F "environment_ids[]=23643397700" -f state=approved -f comment=release
```

Kelly is the only person with write access. Contributors work from forks, and their pull requests
need his merge. Main's ruleset requires a pull request and the Windows and macOS test runs, the
same shape as his other repos; it doesn't require a code-owner review (that was on from 2026-10-23
to 2026-11-11, while a contributor had write access). Releases are no longer immutable either, so
a release can take a file added after publishing; releases published in that window (0.3.0 to
0.5.0) stay locked.

**Release notes and the user guide, with every user-visible change** (the QuickMail process):
- The **open** notes file is the highest `release-notes/vX.Y.Z.md` with no matching tag. Add an
  entry there with each PR, citing it (`(#90)`); if none is open, start the next patch version's
  file. Internal changes (tests, CI, refactors) need no entry. The open file's version is
  `__version__`, bumped right after the last release (above).
- The order: a short intro (what it updates, pre-release or not, that it offers itself as an
  update), then **Added**, **Changed** and **Fixed** as needed (what's new is what most people
  came to read), then **Known issues** if there are any (faults a user may meet in this release,
  each citing its issue; from 0.6.7), then the footers, copied from the last release: **Reporting Issues**, **Downloads**,
  **Requirements**, and the independence line. That line credits "Kelly Ford and other
  contributors" (from 0.6.3 on, since contributions are now sizable); release notes up to 0.6.2
  say "Kelly Ford" alone, so don't copy it from those. The README, the user guide and the About
  box say the same.
- Write for users: say what they'll notice, in plain words, with the menu path and the key. Don't
  name a screen reader unless the change is specific to one; say "screen readers".
- The **README is the user guide**: update it in the same PR whenever behaviour changes, along
  with `ui_text.py` (`SHORTCUTS`) and `tools/make_docs.py`'s output in `docs/` when a key changes.

## Architecture

**Data flow.** The app reads files that belong to the Claude desktop app and Claude Code. Their
formats are undocumented, and it never writes to them:
- `sessions.py`: the desktop app's session metadata (`claude-code-sessions/**/local_*.json`, both
  the regular and the Microsoft Store locations) and live busy/idle state (`~/.claude/sessions/<pid>.json`).
- `transcript.py`: the module that knows Claude's `.jsonl` transcript format. It must skip unknown
  record types and never crash on a bad line (it counts them instead), and it reads incrementally.
  Keep Claude transcript-format knowledge here; other backend formats belong in their adapters.
- `providers/`: backend contracts, Claude discovery/history, and Codex's managed stdio app-server.
  Codex history is read through app-server, never parsed from raw rollout files. Owned Codex
  lifecycle, execution, requests and queues stay in the backend; only verified owned chats can send.
- `session_controller.py`: routes discovery, readers, capabilities and owned actions by backend.
  The window must never route foreign IDs through Claude runners or transcript paths.
- `provider_storage.py`: atomic companion stores keep foreign records out of the legacy Claude
  files understood by older releases. Preserve originals on migration failures; provider-only edits
  must not overwrite another release's newer Claude data.
  Native identity is backend plus native ID, separate from presentation keys and ownership.
  Imported chats (#228) will additionally need source-computer identity; do not collapse them
  into local ownership. Provider readers need not read external files: a tool-free backend such
  as Ollama (#224) can keep TCP-owned history and leave agent capabilities disabled.
- `hub.py`: gathers a whole `Snapshot` on a background thread and notices finished turns. It returns
  plain data.
- `own_store.py`, `groups.py`: the app's own state in `%APPDATA%\TheChatPlace` (`~/.config/TheChatPlace`
  on Linux; the only place it writes, apart from the AppImage's desktop entry).
  `desktop_groups.py` reads the desktop app's groups without changing them.
- `platform_paths.py`: every path and OS call of the app's own (`win32`, `darwin` and Linux
  branches; Linux is `sys.platform.startswith("linux")`): pid checks, opening URLs, data folders,
  and the entry points for finding and starting `claude` and `codex`, which call app-kit (below).
  OS-specific code goes here or in app-kit, so a port changes only those and the speech scripts.
  Tests monkeypatch its functions (`desktop_sessions_dirs`, `projects_dir`, `app_data_dir`,
  `find_claude`, `start_codex_server`, …) to point at `tmp_path` or a fake.

**Shared with app-kit (#910).** The program finders (`find_claude`, `find_codex`, the native-program
check), job objects and process trees (`ProcessTree`), the child environment strip lists and the
API-key checks live in app-kit's `theideaplace_appkit.cli_agents`, and the Codex app-server process,
sign-in check and model list in `codex_app_server`. `platform_paths`, `claude_cli`, `billing`,
`signin`, `codex_signin` and `codex_models` wrap them in this app's words. Bumping the app-kit pin
in `requirements.txt` is a safety change: `tests/test_appkit_cli_agents.py` (which names every
stripped variable itself) must pass, and app-kit's diff since the old pin needs a review.

**Running turns (`claude_cli.py`).** Builds the `claude -p` command lines, runs a turn in a
kill-on-close Windows job (started suspended, then assigned to the job), parses stream-json into
`TurnEvent`s, and answers `can_use_tool` control requests (permissions, AskUserQuestion,
ExitPlanMode) over stdin. Safety invariants that have tests; keep them:
- **Desktop sessions are read-only.** Refuse to build `--resume` for any session the app didn't
  start, any id the desktop app knows (archived included), or any `local_` id. The only exception is
  Continue Here, which uses `--fork-session` into a new id.
- Never use `--bare`. Refuse the npm `claude.cmd`, because a command run through cmd.exe could be
  injected from a session title.
- Strip the environment variables that are inherited from a parent Claude session, and the ones
  that would move billing off the subscription (`ANTHROPIC_API_KEY`, `ANTHROPIC_BASE_URL`,
  Bedrock/Vertex/Foundry …). Abort the run if `claude` reports an API-key credential source.

**UI (`ui/`).** `main_frame.py` is the large `MainFrame`. Background work (snapshots, chat
loading, turns, update checks, sign-in, slash-command fetches) runs on threads and returns to the
UI only through `wx.CallAfter`. Timers drive list and chat refreshes. `a11y.py` gives controls
MSAA names, and through `mac_a11y.py` (ctypes, no PyObjC) VoiceOver names too, because wx's
`SetName` reaches neither. `mac_a11y.py` is the one exception to "OS calls go in
`platform_paths.py`": it needs a control's native view, and it also holds `activate_app`, which
gives the app the menu bar (VO+M) when the window is raised. `gtk_a11y.py` is its Linux
counterpart, for the same reason: names, roles and row descriptions for Orca through ATK on the
native GTK widget (`GetGtkWidget()`), and announcements as ATK notifications from the window. `announce.py` decides what is spoken, and `speech.py` plus `speech/*.ps1|*.sh` speak it
through the screen reader or a system voice. On Windows `screen_readers.py` reaches JAWS and NVDA
from the app's process; on Linux `orca.py` reaches Orca (D-Bus `PresentMessage` on 49+, else the
active window's ATK notification), and `speak-engine-linux.sh` is speech-dispatcher. See
`dev-notes/linux-port.md`. `commands.py` lists every menu command (id, label, key, menu); a new
menu item goes there, with its handler in `MainFrame._command_handlers`, never straight into
`_build_menu`. `ui_text.py` holds UI text that can be tested without wx
(the `LAYOUT` and `SHORTCUTS` lists, which the Help dialog and the README both show).

**Other modules:** `build_info.py` (which build this is, for About, bug reports and the smoke
test), `updater.py` (Velopack updates for built copies, including the Windows portable zip
unless it's a test build, isn't in a folder of its own or can't write its folder (#747); an
update is refused if the data
folder is inside the install folder), `rendering.py` (markdown to safe HTML for the
WebView2 formatted view), `usage.py`, `changes.py`, `codeblocks.py`, `attachments.py`, `export.py`,
`bugreport.py`, `signin.py`, `sound_events.py` (which sound for which event; `ui/sound_host.py` and
`ui/sounds_dialog.py` are its window side, and app-kit's `theideaplace_appkit.sounds` plays them).

## Tests

- `tests/records.py` builds **synthetic** transcript records shaped like Claude Code's. Never copy
  real conversation content into tests.
- `tests/fake_claude.py` stands in for `claude -p` stream-json (`FAKE_CLAUDE_MODE=hang|ask`,
  `FAKE_CLAUDE_LOG`). Use it for turn, cancel and permission tests.
- `test_ui_hidden.py` builds `MainFrame` hidden, with fixtures that monkeypatch paths, speech
  (`spoken`/`feedback` recorders), clipboard, sign-in, `fetch_commands`, `open_url` and the
  formatted view. New UI tests should use its `env` fixture (from `tests/fake_env.py`) so no test
  touches real `%APPDATA%`, real `claude`, or speaks aloud.
- **Close a test's `MainFrame` with `fake_env.close_frame`** (#757). The tests run wx with no
  event loop; `conftest.py`'s autouse guard deletes each test's destroyed windows, drains a
  per-test autorelease pool on a Mac, and fails a test that leaves a window open or a frame's
  pool running. Without it the macOS run piled up native windows and Mach ports and hung.
- **Linux is never tested by hand for a release** (Kelly's rule). CI's non-blocking `Orca (Linux)`
  job runs real Orca headless (`tools/linux_a11y_session.sh`): `tools/orca_speech.sh` checks what
  Orca says for each key step, and `tools/orca_names.py` fails on any unnamed control in the probe's
  Orca audit. To run it on the Ubuntu VM, use the `tcptest` user (Orca runs one copy per user).
- **NVDA in CI too** (#936). The non-blocking `NVDA (Windows)` job runs real NVDA on a hosted
  Windows runner (`tools/nvda_speech.py`, installed by `tools/nvda_ci_install.ps1`), on the same
  `STEPS`, three times over, each on its own machine. A step that fails in any of them fails. Something said twice
  in a row fails too, unless the step's `doubles_ok` cites the issue (#938) or probe setup.
  - **A change to a keyboard path** (focus, menus, dialogs, Escape) adds or updates a step in
    `STEPS` in `tools/orca_speech.py`, which both Orca and NVDA run. Give it `expect_nvda` or
    `refuse_nvda` where NVDA's words differ (it says "button", not "push button"). Give it
    `reply_is` where typing should land in the reply box.
  - **What CI can't replace:** JAWS (licensed; run it in the VM), braille, the owner's own screen
    reader settings, and anything needing a real sign-in.
  - Neither job runs on Kelly's PC. DEVELOPING.md's "How it's been tested" has the details.
- **Kelly is not the manual tester.** On a Mac, `tests/test_mac_voiceover.py` focuses every
  control on every probe surface, and each Go to command and F6 stop, and asks macOS what VoiceOver
  lands on (`mac_a11y.focused_element`): it fails on the bare window or an unnamed element (#726).
  It also copies from a real WebKit formatted page (#725). wx's `FindFocus` isn't enough: it said
  the status bar while VoiceOver stayed put. The windows come to the front, so the app must be
  able to become active (not on a locked screen). When the in-app answer is in doubt, check from
  another process through the AX API, as VoiceOver reads it, without blocking the app's main thread.

## Visual check (#155)

Kelly can't see the screen, so how the app looks is checked by the visual probe, never assumed.
`testing/visual-probe.md` says how it works.
- **A new dialog or main-window state needs a surface in `tools/ui_probe.py`.**
  `tests/test_ui_probe.py` fails on a dialog class without one. `tests/test_layout.py` then measures
  it in CI for cut-off text, overlaps and controls outside the window. Its `KNOWN` list holds only
  problems with a filed issue.
- **Any change that can alter how something looks runs the probe** on the affected surfaces in the
  test VM, at least `light-100` and one High Contrast variant. On Linux the probe draws windows
  through GTK under Xvfb, and `TCP_PROBE_ORCA=1` adds what Orca can reach on each surface
  (`tools/atspi_audit.py`), flagging any control with no name. That's a change to `ui/`,
  `rendering.py`, `statusbar.py`, dialog sizes or labels, or a string a dialog shows.
- **Then compare and review.** Run `tools/ui_compare.py` on the run. Review each changed picture
  with `tools/ui_review_prompt.md`, and say in the PR what changed and its verdict.
  - **No screenshot, no claim:** don't describe a look you haven't seen in a picture.
  - **Contrast is measured** from the pixels, not judged.
  - Give the pictures to the `code-reviewer` too.
- **Accept with care.** Once the change is right, `--accept` the changed pictures into
  `testing/visual/baseline/windows/` in the same PR. Update `testing/visual/descriptions.md` for any
  screen whose look changed.
- **Walk it by keyboard in the VM.** A new dialog, or a change to a dialog's controls or where
  its focus starts, is walked with real Tab, Shift+Tab and arrow presses in the test VM (vmtest
  `keys` and `focused`), every stop checked, before it merges. Tests that call `SetFocus` don't
  catch Tab skipping controls: #415 moved the Answer dialog's start to its Question box, and
  Windows' Tab then skipped every radio group with nothing chosen (#428).
- **Hand the rest to Kelly.** Anything the probe can't see (animation, focus moving, how it sounds)
  goes in the step-4 list for Kelly.

## Conventions

- Comments and docstrings explain *why* in plain prose and often cite GitHub issue numbers (`#190`).
  Commit messages are one plain-English sentence about the user-visible change, ending in issue/PR
  refs, e.g. `Code blocks: list, read and copy each one (#17) (#43)`.
- Never write to the desktop app's files or to any transcript.
- Research and design notes written while working on an issue go in `dev-notes/` (listed in its
  README), not in `docs/`: GitHub Pages publishes everything in `docs/`. Hand-testing guides go in
  `testing/`.
- **Every sound's design is written down when it's made or changed** (Kelly, 2026-11-24). A new
  sound event, or a changed sound, adds or updates its row in `dev-notes/sound-design.md`: what it
  means, its family, its notes and level, why it has that shape, and anything it was changed to
  avoid (another sound app-kit's design test found too alike). Do it in the same PR, alongside
  app-kit's `generate.py` comment and its `sounds/README.md` table, and the voiced schemes in
  TheIdeaPlace/soundgallery (the public one) get the event's clip. Let Kelly hear new sounds before
  they're final: offer him candidates in all three packs.
