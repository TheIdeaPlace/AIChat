# Developing The Chat Place

How to run The Chat Place from source, test it, build it and release it, and where its code
lives. For what the app does and how to use it, see the [README](README.md) and the
[user guide](thechatplace/assets/user-guide.md). [CLAUDE.md](CLAUDE.md) has the project's
conventions and the architecture in more detail.

## Run from source

You need Python 3.11 to 3.13 (wxPython has wheels for those on Windows and the Mac; on Linux,
see below). The repo's virtual environment is
`.venv` (ignored by git). The setup scripts make it, install everything the app, the tests and
the build need (`requirements-build.txt`), and check it all imports, as Image Description
Toolkit's do. Each replaces an existing `.venv`.

| | Set up | Run | Test |
|---|---|---|---|
| Windows | `winsetup.bat` | `.venv\Scripts\pythonw TheChatPlace.pyw` | `.venv\Scripts\python -m pytest tests` |
| Mac | `./macsetup.sh`, or double-click `macsetup.command` | `.venv/bin/python -m thechatplace` | `.venv/bin/python -m pytest tests` |
| Linux | `./linuxsetup.sh` | `.venv/bin/python -m thechatplace` | `.venv/bin/python -m pytest tests` |

On Linux the app is tested and built on your distribution's wxPython (PyPI has Linux wheels
only from 4.4.0, for x86_64, and building wxPython takes an hour or more, longer on an Arm
board), so `.venv` uses it: `linuxsetup.sh` makes it with
`--system-site-packages` from the system's Python, and says what to install first if it's missing
(`sudo apt install python3-venv python3-wxgtk4.0 python3-wxgtk-webview4.0` on Debian and Ubuntu).
`tests/test_orca.py` makes its real D-Bus calls on a bus of its own, so it needs `dbus-daemon`
(skipped without it, except on CI). The window tests need a display; without one, run them under `GDK_BACKEND=x11 xvfb-run -a` (the
`GDK_BACKEND` keeps GTK off a Wayland desktop you're logged in to elsewhere).

On Windows and the Mac, `requirements.txt` holds wxPython at one version (4.3.2), so the tests
and a release build use the wxPython the app was last tested with, not whatever PyPI published
that day. Dependabot leaves wxPython alone. To take a newer one, change that line and run the
tests on every platform, the visual probe and a screen reader pass before it merges. 4.4.0 needs
#922 done first: under it a formatted page opens empty on a Mac.

`python -m thechatplace` works on Windows too. A copy run from source doesn't update itself; Help, Check
for Updates says so, and names the newest release.

One package comes from The Idea Place's own [app-kit](https://github.com/TheIdeaPlace/app-kit):
`theideaplace-appkit`, which Changed Files and GHManage share (#174). Finding and running
`claude` and `codex` is also app-kit's, shared with Image Description Toolkit (#910): its
`cli_agents` (finding the native programs, the child environments, the sign-in checks and
`ProcessTree`) and `codex_app_server` (`CodexServerProcess`, the account check and the model
list). `platform_paths`, `claude_cli`, `signin`, `codex_signin` and `providers/codex_models` reach
them through thin wrappers that keep The Chat Place's wording, so tests can still replace them
there. `requirements.txt` pins app-kit to an archive of one commit (the one tag `python-v0.5.0` points
to), so installing it needs no git. Moving it is a safety change: `tests/test_appkit_cli_agents.py`
must pass and app-kit's diff gets a review. To take a newer app-kit, change that commit, then run the setup script again or
`pip install -r requirements.txt`. An existing `.venv` made before #174 needs that too.

## Build it yourself

The build scripts are in `BuildAndRelease/`, laid out as in Image Description Toolkit:
`MacBuilds/`, `WinBuilds/` and `LinuxBuilds/`. Each does what the release workflow's job for that platform does:
makes `.venv` if it isn't there, runs the tests, builds the app with PyInstaller, smoke-tests it,
and packs it with Velopack, whose tool `vpk` needs the .NET SDK (the scripts install `vpk` at the
version the workflow uses). Results go in `releases\` and `dist\`; give a folder to copy the
installer or disk image there too, relative to where you ran the script.

**Windows.** `BuildAndRelease\WinBuilds\build_windows.cmd`, from a command prompt or by
double-clicking (the window then stays open to read the result). It makes the installer and
portable zip, **unsigned**: Windows signing is Azure Artifact Signing, which only the workflow
does, so SmartScreen may warn when you run Setup (More info, then Run anyway). Without the .NET SDK
it builds just the app, says why, and exits with an error.

```
BuildAndRelease\WinBuilds\build_windows.cmd
BuildAndRelease\WinBuilds\build_windows.cmd C:\Users\kelly\OneDrive\thehub
```

**Mac.** `BuildAndRelease/MacBuilds/build_macos.sh`, or double-click `build_macos.command`. It
makes `releases/TheChatPlace-macos-arm64.dmg` and the `osx` update feed, for Apple silicon. Like
IDT's, a local Mac build is **signed** with your Developer ID Application certificate when the
keychain has one; notarizing is up to you. The .NET SDK comes from `brew install dotnet`.

```
BuildAndRelease/MacBuilds/build_macos.sh                    signed if you have the certificate
BuildAndRelease/MacBuilds/build_macos.sh ~/Desktop/builds   and copy the .dmg there
TCP_SIGN_CODE=0 BuildAndRelease/MacBuilds/build_macos.sh    unsigned
TCP_NOTARIZE=1 BuildAndRelease/MacBuilds/build_macos.sh     signed and notarized (credentials: notarize.sh)
```

**Linux.** `BuildAndRelease/LinuxBuilds/build_linux.sh` makes
`releases/TheChatPlace-linux-<arch>.AppImage` and the `linux-<arch>` update feed, for the
processor it runs on (x64 or arm64). It also needs objdump, the Python shared library and
mksquashfs (`sudo apt install binutils libpython3-dev squashfs-tools`), and the .NET SDK
(Microsoft's `dotnet-install.sh`, or your distribution's `dotnet-sdk` package).

```
BuildAndRelease/LinuxBuilds/build_linux.sh
BuildAndRelease/LinuxBuilds/build_linux.sh ~/Desktop/builds   and copy the AppImage there
```

The app uses the desktop's own GTK, accessibility bridge, WebKitGTK and speech-dispatcher, never
copies of them: those are what Orca reads, and what the desktop's theme and settings apply to. So
after PyInstaller, the build takes back out every library it copied except Python's,
wxWidgets' and a few small ones each distribution names differently. That makes the PC it's built
on set the oldest Linux it runs on; the workflow builds on Ubuntu 24.04. Linux builds aren't
signed.

The Mac build follows GHManage's: the app is signed inside-out (`sign.sh`), `vpk pack` adds
Velopack's updater (`UpdateMac`) and signs that and the bundle, and the disk image is made from
the packed app, never from `dist/`. An app without `UpdateMac` runs perfectly and never updates
again, so the build checks that Velopack inside the packed app finds its updater. An unsigned
disk image's README.txt says how to open it (System Settings, Privacy & Security, Open Anyway).

### Build internals

- Linux build: after PyInstaller, `build_linux.sh` deletes every bundled library except Python's,
  wxWidgets' and the image ones distributions name differently, so the app runs on the system's
  GTK, accessibility bridge and WebKitGTK (what Orca reads). The build machine is then the oldest
  Linux it runs on (Ubuntu 24.04 in CI). Never keep a library every distribution names alike
  (OpenSSL broke Debian 13's libcurl). The AppImage needs FUSE 2 to run; the build smoke-tests it
  with `APPIMAGE_EXTRACT_AND_RUN=1` and requires `"updater": "<version>"`.
- Mac build (follows GHManage): sign inside-out with `sign.sh` (never `codesign --deep`), then
  `vpk pack --signDisableDeep` adds `Contents/MacOS/UpdateMac` and signs it and the bundle; the
  `.dmg` is made from the app in `TheChatPlace-osx-Portable.zip` (named "The Chat Place.app"),
  never from `dist/`, and the build fails unless the packed app's smoke test reports
  `"updater": "<version>"`. `TCP_SIGN_CODE=0|1` (default: sign if a certificate exists),
  `TCP_NOTARIZE=1`. `TheChatPlace.entitlements` (vpk insists on the extension) includes Apple
  Events, which VoiceOver speech (`osascript`) needs under the hardened runtime.

## Releasing

The version lives in one place, `__version__` in `thechatplace/__init__.py`. It's always the
version being worked on, not the one last released:

1. **Right after a release,** the next commit on main sets `__version__` to the next patch
   version and starts its `release-notes/v<version>.md` (the intro and the footers, copied from
   the release just made). Every PR after that adds its entry there. Kelly can choose a minor
   version instead at any point, by renaming the file and changing `__version__`.
2. **To release,** finish the notes (what it is, what's new, downloads, requirements) on main,
   then tag `v<version>` and push the tag. No version change is needed then.

**Which build is which.** Every build writes `thechatplace/_build.py` (never committed) with
`tools/write_build_info.py` before PyInstaller runs: the commit, the branch, the date, and
`TCP_BUILD_LABEL` if one is set. Help, About, bug reports and the smoke test say it, through
`thechatplace/build_info.py`; a source run reads the commit from `.git`. A test build for Kelly is
a hand run of the release workflow with **build label** set to its folder's name (`bld05` for
`testing\tcp\<version>\bld05`). It's packed as `<version>-<label>` (`tools/check_version.py
--pack`), a pre-release that Velopack and `updater._version_key` sort before `<version>`, so an
installed test build still updates to the real release. The Windows file version and the Mac
bundle version stay `<version>`, as both need plain numbers. A tag never takes a label: the
version check refuses one.

`.github/workflows/release-thechatplace.yml` then builds every platform side by side, and
publishes one GitHub release (a pre-release before 1.0) only if Windows and macOS succeed. For
now a Linux build that fails doesn't hold the release up: it goes out without that AppImage and
feed, and Linux copies stay on the release before.

- **Windows:** runs the tests, fails if the tag and `__version__` disagree, builds the app with
  PyInstaller, smoke-tests the built exe, signs it with Azure Artifact Signing, packs the Velopack
  installer, portable zip and update feed (signing Setup, the updater and the launcher too),
  checks that the portable zip holds only what its updater accepts beside it
  (`tools/check_portable_zip.py`, #747), and checks every signature.
- **Mac:** runs `build_macos.sh` with the Developer ID certificate in a throwaway keychain, so the
  app is signed, packed with its updater and notarized, the disk image notarized and stapled, and
  Gatekeeper's verdict checked. It needs the repository secrets `MACOS_CERTIFICATE_P12`,
  `MACOS_CERTIFICATE_PASSWORD`, `NOTARY_KEY_P8`, `NOTARY_KEY_ID` and `NOTARY_ISSUER_ID`, which
  `The-Idea-Place-Projects/signing/sync-secrets.py` sets from the signing kit; a tag fails without
  them rather than publish an unsigned app.
- **Linux:** runs `build_linux.sh` twice, on GitHub's Ubuntu 24.04 x64 and arm64 runners, with
  Ubuntu's own wxPython, so each makes its AppImage and update feed. The AppImage must start and
  know its version before it's kept.

Run by hand or for a pull request, it does everything but publish, and keeps the files as
workflow artifacts; check "sign" on a hand run, or label a pull request `sign-build`, to sign (and
notarize) and check them too.

A pull request's unsigned Mac build leaves the tests out (`TCP_SKIP_TESTS=1`), because its required
`pytest (macOS)` job runs the same tests and Macs are scarce (#815). So a pull request's Mac app can
exist while that job fails: check the job before giving anyone the app. A tag, a hand run and a
`sign-build` pull request run the tests before building.

Releases come from tags named `v<version>`, and
each release carries four Velopack update feeds, `windows` (`releases.windows.json`), `osx`
(`releases.osx.json`), `linux-x64` and `linux-arm64` (one for each processor, since an AppImage
holds programs for one). The updater finds the newest `v*` release in this repository itself
and reads the feed from that release only (`REPO_URL`, `RELEASES_API`, `TAG_PREFIX` and `CHANNEL`
in `thechatplace/updater.py`).

## How it's been tested

The Chat Place is used with JAWS on Kelly's PC; the
installer, uninstaller and update check have been tested in the vmtest VM. Downloading and
installing an update needs two published releases, so it is first tried with 0.1.1. It has not
yet had a full hand pass with NVDA, though CI checks what NVDA says (below). The Mac build is used with VoiceOver on Kelly's Mac, and since 0.1.2
the release workflow signs and notarizes it. The Linux build (AppImages for x64 and arm64) is a
preview. It has been tested with Orca 51 on an MNT Pocket Reform, with Orca 48 on Debian 13
(arm64) in a virtual machine, and on Ubuntu 26.04 (arm64) in a virtual machine. The
AppImage's own update (#420) is checked by `tools/linux_update_check.sh OLD_VERSION`: it starts
that release's AppImage on a virtual screen, uses Help, Check for Updates, answers Yes, and
checks that the AppImage was replaced in place by the latest release and started again. 0.6.4
to 0.6.5 passed on Ubuntu 24.04 (arm64).

**What NVDA says is checked in CI.** The non-blocking **NVDA (Windows)** job runs real NVDA
on a GitHub-hosted Windows runner (#936), so an NVDA speech pass doesn't wait for the test VM:

- The runner has a real desktop (session 2, input desktop "Default", 1024x768).
  `tools/nvda_ci_install.ps1` installs a pinned NVDA, with its SHA-256 and NV Access's
  signature checked. Its settings are seeded: no welcome dialog, no update check, and the
  `silence` synth, as the runner has no sound card.
- `tools/nvda_speech.py check` starts NVDA with its input/output log (`--log-level=12`), the
  log the sr-test rig reads in the VM, which has every utterance as text. It runs the app from
  source on the visual probe's made-up sessions, through `orca_speech.py`'s `serve`. It presses
  real keys with `SendInput`, and never brings the window forward between keys.
- **One list of steps drives both screen readers.** It runs `STEPS` from
  `tools/orca_speech.py`, each step with `nvda=True`. NVDA's words differ from Orca's in places
  ("button", not "push button"). There a step's `expect_nvda` and `refuse_nvda` say what NVDA
  must and mustn't say, otherwise it's `expect` plus `expect_dbus`, the app's own
  announcements. A step only one reader can check has `orca=False` or `nvda=False`, and only
  where leaving it out leaves the app as the next step expects.
- **Focus is proven by typing.** A step with `reply_is` reads the reply box's text back from
  the app after its keys. Both readers run those steps.
- **A step passes** only if NVDA says everything expected and nothing refused, the reply box
  holds `reply_is`, the app is still running and still in front, and speech went quiet.
- **The whole list runs three times**, each on a machine of its own (`NVDA (Windows, pass 1)` to
  `pass 3`), and a step that fails in any of them fails the check, so an unstable one is found.
  A pass takes about 16 minutes. Three on one machine took 49, longer than every other check.
  `--repeat 3` does the same on one machine, with a fresh app each time, and says which results
  changed.
- Something said twice in a row fails a step, unless its `doubles_ok` names the issue or the
  probe setup that explains it (Filter Sessions' lists, #938). Those are listed as warnings.
- A self-test step gives a step an expectation the app never says. The job fails unless the
  check exits 3, which it does only when that mismatch is all that failed.
- If the app crashes, Windows Error Reporting keeps a minidump in the job's artifact, and the run
  stops, saying so.
- `orca_speech.serve` doesn't turn on Python's `faulthandler` on Windows. There, it dumps every
  thread's stack on each first-chance exception, even one COM then handles, and a dump hit an
  access violation that killed the app in two runs of three. The app never turns it on.

It never runs on Kelly's PC: it presses keys into whatever window is in front. It refuses to run outside
GitHub Actions unless given `--here`; in the test VM, run it with `--here`, as the sr-test
skill runs NVDA.

**What CI can't replace.** These still need the test VM or a person:

- JAWS, which needs a licence. Run the same keys under JAWS in the VM before a keyboard, focus
  or speech change reaches Kelly.
- Braille.
- The owner's own screen reader settings, voices and verbosity, and how speech sounds or gets
  cut off.
- Anything that needs a real signed-in Claude, Codex or Copilot session.

**What VoiceOver lands on is tested, not tried by hand.** `tests/test_mac_voiceover.py` runs on
a Mac (CI's macOS job included): it focuses each control on every surface the visual probe
opens, and runs each Go to command and F6 stop, and asks macOS for the app's focused
accessibility element, the one VoiceOver reads. It fails if that is the window or has no
name. It also selects and copies on a real formatted page in WebKit. Both of 0.6.3's Mac
reports (#725, #726) were found and fixed this way; how VoiceOver sounds is still heard by a
person. The windows come to the front, so run it with the screen unlocked and the Mac left alone.

**Every test leaves no window behind (#757).** The tests run wx with no event loop, so
`tests/conftest.py` does after each test what a running app does after each event: it deletes
the windows the test destroyed and, on a Mac, drains an autorelease pool of the test's own,
which releases what AppKit made for them. Without that, a full macOS run piled up hundreds of
hidden native windows and thousands of Mach ports, and window creation sometimes hung. A test
that leaves a window open, or a window's thread pool running, fails. Close a test's main window
with `fake_env.close_frame`.

**API credits are checked against the real API before a build reaches anyone.**
`tests/test_live_api.py` runs Test Key, a new chat and its second message, and Stop through
the app's own code, on a real key, for about a cent on Haiku:
`TCP_LIVE_API=1 TCP_LIVE_API_KEY_FILE=<file with the key> python -m pytest tests/test_live_api.py`.
With `TCP_LIVE_API_KEY_FILE=app` it uses the key The Chat Place already keeps on this computer.
It's skipped otherwise, and never runs in CI. The other API-credit tests use a fake Claude
Code, which is only as right as what we believe the real one says: #662 reached a test build
because every fake reported a key the way the real one doesn't.

OpenAI's separate `codex-api` backend (#661) has windowless tests in
`tests/test_codex_api.py` and opt-in real app-server checks in `tests/test_live_openai.py`:

```powershell
$env:TCP_LIVE_OPENAI='1'
$env:TCP_LIVE_OPENAI_KEY_FILE='C:\Users\kelly\OneDrive\testing\idt\keys\openai.txt'
& 'C:\Users\kelly\GitHub\AIChat\.venv\Scripts\python.exe' -m pytest -q -x -s -p no:cacheprovider tests/test_live_openai.py
```

Run paid checks outside the coding agent's network sandbox; don't add CA overrides for
its TLS failure. The tests use temporary homes and memory-only login, never the default
Codex home or the saved system-store secret. They print token counters and estimated
costs, never the key. For the free real-CLI redirect and dropped-stream checks, set
`TCP_LIVE_OPENAI_FREE=1` and use `-k "redirect or cut_stream"` without enabling the paid flag.

OpenAI's ledger lives in `openai-billing/`, separate from Claude's unchanged files. Its
defaults are Claude's: $20 overall and about $2 per message. The API runtime home `codex-api/`
is excluded from backups. The app's single-instance guard remains part of spending
safety: the ledger lock protects concurrent chats within that app process.

API route invariants are applied after all per-thread settings. In CLI 0.163 the
`turn/start` schema has no `config` field; sending a matching field there is not proof
of server enforcement. Safety depends on the verified start/resume/fork configuration,
fresh route checks, and the transport's strict turn-field validation. A caller cannot
submit a different endpoint through the API transport. Hosted search, connected services,
automatic review, native compaction/goals, and subagents are blocked until their costs
can be accounted for. Side questions and copies cut at an earlier turn are not enabled
for this backend yet. A full-history copy requires a known source usage baseline.
Starts and full forks save their token baselines. A possible paid write invalidates
the durable baseline until settlement; Stop/refusal retain the latest valid counters.
Missing baselines recover from a matching turn's first `total - last` report. A
counter regression, turn mismatch or model reroute invalidates the baseline.
Any stream error keeps uncertain spending held, including a successful retry; a retry
does not interrupt the turn. Completed-turn trackers accept late matching usage. If an
earlier final snapshot overlaps a later turn, the earlier usage is charged first, then
an append-only correction removes the duplicate later settlement. A crash between these
writes can only over-count. Corrections retain original settlement dates and Reset scope.
A confirmed key refusal frees the unspent reservation. Stop can settle an estimated
maximum of recorded usage plus one request's context and maximum output, using the
dated table; if that exceeds the reservation, the remaining hold stays.
A timed-out Stop retains its tracker while other chats run; process cleanup claims
a draining state before rejecting new sends and closing, so it cannot kill a new turn.

Checkpoint 3 exposes these routes in Tools, API Keys with a Provider choice and in
New Session's Charge to. OpenAI key updates run off the UI thread; each paid write
checks the key generation, so replacement affects existing processes and removal
blocks queued messages. Model changes use the API-key home's catalog plus dated priced
choices, not ChatGPT's. Models without valid prices require mandatory consent and retain
per-message allowances; token snapshots are separate from dollar settlements. Steers also
reserve an allowance for unpriced sends. Consent is stored per connection, thread, model
and standard tier, and checked by the backend before every paid send, including queue
advancement. GPT-5.6 Sol's page specifies no end time or zone: the conservative cutoff is
2026-11-29 10:00 UTC (the start of November 30 in UTC+14), tested with a fake clock.
Active turns continue without a dollar stop after expiry and keep their allowances. A frozen
priced token prefix prevents duplicate unpriced accounting; later updates keep all new tokens.
Reply events and speech use only that unpriced delta and explain that the price expired.
The finished event carries stopping even when no terminal outcome arrived, so speech says
stopped after a timed-out Stop or a disconnect while stopping.
Queued messages return unsent with the confirmation reason if consent is missing.
Unknown per-chat spending is read from reservations, never displayed as zero. Live priced
reservations do not set priced-cost-unknown flags. Release Held and Reset do not resolve
uncertain costs; a later complete accounting does.
Subscription-to-API continuation stores quoted history in `api_context`; no turn is sent
until the user sends a message. Failed or cancelled sends restore only user text. Native
attachment parts survive the prefix. The writer event clears the deferred context.

Codex estimates assume OpenAI's standard pricing. Standard intent stays selected at
thread and turn boundaries, but CLI 0.163 omits the explicit standard tier from its
Responses request. The API defaults to `auto`: the Project's configured tier, normally
`default`. Kelly's decision is to keep API-credit sends enabled and document that
Priority projects cost more than the app estimates. There is no send block.

The free native completion fixture supplies upstream `service_tier: priority`, then
checks usage, turn and raw-response events. CLI 0.163 does not forward that actual tier,
even with `experimentalRawEvents`; its generated usage/turn schemas have no actual-tier
field. Raw response usage metadata is opaque and is not evidence of a tier without an
explicit service-provided value. Consequently the current adapter cannot convert a
message to unpriced mode on an unreported tier. If a future app-server exposes an actual
nonstandard tier, mark that message price unknown, announce it and retain its allowance;
do not confuse the requested/configured tier with the tier actually used. See
[the review evidence](dev-notes/codex-more-models-review.md).

The visual probe includes `new-session-openai`, `openai-keys-empty`,
`openai-keys-held`, `openai-keys-testing`, `openai-keys-failed`,
`openai-keys-updating`, `openai-properties`, and
`openai-usage`, `new-session-unpriced`, `openai-unpriced-confirm`, and
`main-openai-unpriced`. Each uses made-up keys and fake data. The optional first-send question is
a native `wx.MessageDialog`, not an app-defined dialog surface: native message
boxes do not use the probe's modal capture hook. Run them through the existing
VM workflow, for example `tools/ui_probe_vm.ps1 -Variant light-100 -Surface openai-keys-held`,
and inspect the other variants for wrapping and focus. Window tests and these
surfaces run in CI; do not run window tests on Kelly's PC during this work.

Orca's automated steps switch API Keys to OpenAI and check the key box, limits and
estimated total. Run `tools/orca_speech.sh --keep /tmp/tcp-openai-orca` in the existing
isolated Linux accessibility session. To check manually with Orca, NVDA or JAWS:

1. Open Tools, API Keys (Alt+T, P), use Alt+P, and choose Codex (OpenAI). Listen for
   Provider, OpenAI, Key status, and the masked OpenAI API key field. Tab through
   limits, Total and Release Held; a live reservation must not be releasable.
2. Add a test key, then Test Key. Listen for Testing and its result with estimated
   cost, or the refusal. Replace or remove the key while a request is delayed;
   the dialog must remain usable and say the update is pending before it finishes.
3. In New Session choose Codex, then API credits. Confirm that dated priced models
   and API-home models marked price unknown are offered, with human approval modes.
   Choose a price-unknown model. Listen for the warning that dollar limits cannot stop
   a message. Enter on the warning must cancel. Reopen it, Tab to Cancel,
   Tab to Send on API credits, Shift+Tab back to Cancel, and Escape; the message must stay in the reply box.
   Change models and verify that the warning returns. The required warning must still
   appear with the optional first-send setting off. Cancel the ordinary first-send question: the
   message stays in the reply box. Send it, then listen for one guaranteed
   Sent on API credits notice, including with ordinary announcements off.
4. Read the row, window title, messages name, reply field, Properties and Usage.
   All identify API credits; costs say estimated, or cost not known for missing
   usage. Stop a reply, check the estimated maximum or retained hold, and send
   again. Check a second chat can continue while the first Stop is delayed.

Real tool-environment and fork semantics require the paid suite outside the agent
sandbox. Tool isolation tries priced nano models then mini, and skips explicitly
if no actual environment output was returned. Fork is tested independently of it.

Linux isn't tested by hand for each release. CI's **Orca (Linux)** job runs real Orca in a
desktop of its own (`tools/linux_a11y_session.sh`: a session bus, Xvfb, a window manager and an
accessibility bus), with no person, sound or VM:

- `tools/orca_speech.sh` starts the app on the visual probe's made-up sessions, presses keys
  through the session list, a chat's messages, Settings, the menu bar (F10 and Alt on its own)
  and Keyboard Shortcuts, and checks what Orca said for each from its debug log. `--record`
  says what each step spoke without checking; add a step to `STEPS` in `tools/orca_speech.py`
  when a keyboard path changes. A step waits, up to 15 seconds, for everything it expects and
  then for a moment's quiet, so it doesn't depend on how fast the runner is. `--keep DIR`
  writes Orca's debug log and the app's output there from the start, so a run that fails or
  runs out of time keeps them (CI uploads them), and each step's line gives the time it
  started, to find it in the log.
- The visual probe's Orca audit, run and checked by `tools/orca_names.py --run DIR`, fails on
  any control on any surface that Orca reaches without a name.
- The ATK tests in `tests/test_linux.py` run with an accessibility bus.

The job used to fail on a different step from run to run on the same code (#579). Orca 46,
which Ubuntu 24.04 and so CI has, remembers the objects it has found dead by their address in
its memory. When a dead one is freed, a new object (a dialog just opened, a row just arrowed
to) can get the same address, and Orca then takes it for dead and says nothing about it until
it clears what it remembers, a minute later: a dialog read without its title or not at all, a
row arrowed to and not read. The debug logs of the failed runs showed it every time, apart from
the Copilot chat's step (the last point below).
`tools/orca-customizations.py`, which `linux_a11y_session.sh` gives the test Orca
only, has Orca ask such an object again before believing it dead, as newer Orca does
(`revalidate_if_known_dead`). It asks the app itself, not AT-SPI's cache, and an object the app
says is defunct stays dead, so an object that really is gone still fails the question. That
puts Orca right about 20 times a run, nearly always as a dialog opens. This fixes Orca 46's mistake in CI only: people using
Orca 46 still meet it, and #606 asks whether the app can replace fewer rows and windows to make
it rarer for them. The speech report ends with how often Orca was corrected, step by step (also
`corrected` in the JSON), with a warning for a step above `CORRECTIONS_CEILING`, so a change
that makes the app replace many more objects shows. So:

- No step is run again after a failure. A failed step is a real difference in what Orca said,
  or a new kind of flakiness to investigate, not to retry.
- The one exception is the names audit's probe crashing (a segfault in GTK or AT-SPI, seen
  twice in 2026): `orca_names.py --run` starts it again on the surface it crashed on and those
  after it, with a warning in the log. That happens once a run: a second crash anywhere fails,
  as does a crash after the last surface (the app's windows closing), and a control without a
  name is never run again. What the probe printed, GTK's thousands of CRITICAL warnings
  included, is in `probe-linux/probe.log`.
- The audit used to take about 2.4 seconds a surface, waiting on the probe's 20 ms sleeps to
  answer each of AT-SPI's questions; the probe now answers at once, and the audit takes about
  0.2 seconds a surface, the whole step about 5 minutes for 131 surfaces.
- A trigger that sets up a lot at once (the Copilot chat) lets the window settle before it
  moves the focus, and what happens next (Copilot asking) is a step of its own. That setup
  opened the chat twice, which no one does; an update and a refresh with the focus in the
  messages, which do happen, have a step of their own that checks the arrows still read the
  rows around it. A step with `after_trigger` presses its keys only once its trigger has
  finished.
- **No key is pressed until Orca has caught up with the app's events** (#754): its debug log
  has to have been quiet for half a second (`OrcaLog.wait_idle`). Orca logs every event it
  takes off its queue, and while idle only a line about every 1.5 seconds. Before most keys
  Orca is already quiet, so there's no wait. After a trigger the half second is counted from
  when the trigger finished, since its events may still be on their way. If Orca hasn't caught
  up within the step timeout, the keys go anyway and the step fails, saying why. Orca 46
  handles a key as soon as it comes, ahead of events still in its queue, and then handles
  those events by what's true *after* the key. #751 and #754 were both that, so this is one
  rule for every step rather than a fix for each step that meets it. It does mean the check no
  longer presses a key while Orca is still busy with the app's events, which people using
  Orca 46 can meet (#751's one held-chord failure came during a session list refresh). That
  case is covered only by `orca-customizations.py`'s #751 correction, so a change that keeps
  Orca busier around a key won't show here.
- "a suggestion, then Tab to the message box" failed now and then (#754): Orca said "Write the
  script, selected" but not "Your message". All five failures (in four runs) had the same
  cause. The trigger puts the suggestion in the message box and selects it while the box
  isn't focused. The keys used to go as soon as the check saw the trigger's `.done` file,
  which it looked for every 0.1 seconds, so the Tab came anywhere from a few to about 100 ms
  later; in the failures it came 6 to 13 ms later. Orca handled the Tab before the box's caret
  move. By the time it got to the caret move, the Tab had focused the box, and
  `default.onCaretMoved` checks whether the box is focused *now*. It found it was and quietly
  took the box for its focus. When the box's own focus event came, Orca already had it and
  said nothing. In a passing run the Tab came 40 ms later, after Orca had handled the caret
  move and passed over it because the box wasn't focused. The app's focus and names were
  right every time, and nobody presses Tab within milliseconds of a suggestion appearing. In
  360 repeats of the step each way, it failed 19 times without the wait and never with it.
- "answer the tool" and "answer Copilot" failed now and then (3 of about 45 runs looked at,
  #751): Orca said the Answer dialog's title and "frame", but not the box the focus was in. Orca
  46 asks which window is active as it handles each key. When the key opened a dialog that was
  already active by the time Orca got to it, Orca took the dialog's frame for the focus, then
  quietly moved its focus to the control focused in it (`presentKeyboardEvent`). It said nothing
  then, and nothing when that control's own focus event came. The app's focus and names were
  right every time. Holding chords as a person does didn't help: in 400 repeats each, held
  chords failed once and instant chords not at all, and in the held failure Orca had been busy
  with the app's own events (a session list refresh) when the key came. Later Orca doesn't make the quiet move, and
  `orca-customizations.py` stops Orca 46 making it too (in CI only; `TCP_ORCA_KEEP_QUIET_MOVE=1`
  leaves Orca as it is). People using Orca 46 can still hear a dialog's title without its first
  control; Orca's Where Am I, or Tab then Shift+Tab, then says it. The app could only make that
  rarer by opening dialogs later, or work round it by moving the focus away and back, which
  would slow dialogs or say things twice for everyone. The report ends with how often the
  correction acted, and which failed steps it acted in (most of its acts are Escape or Return
  closing a dialog, which are harmless).

  Orca 46 also remembers each list row's number for up to a minute, so after a row goes from above
  it can read the row below yours (#954); `orca-customizations.py` has it ask each time, in CI only.

`build_linux.sh`, and so the release workflow's Linux jobs, also start the packed AppImage on a
virtual screen and wait for its window. Orca runs one copy per user, so to run these on a PC
where you use Orca, run them as another user (the Ubuntu test VM has `tcptest`). They need
`sudo apt install orca xdotool xvfb at-spi2-core dbus-x11 openbox x11-xserver-utils python3-gi
gir1.2-atspi-2.0`.

The rule for finding a session's conversation file (its folder with every character that
isn't a letter or digit turned into `-`) was checked against every transcript on Kelly's PC.

## Test coverage

The **Coverage** workflow runs every Monday (or by hand: Actions, Coverage, Run workflow). It
measures how much of `thechatplace` the tests run on Windows, macOS and Linux, lines and
branches, and combines the three (#628). `tools/coverage_check.py` compares the result with
`testing/coverage/baseline.json` and flags:

- the whole app falling more than 1 point;
- a file of 50 statements or more falling more than 5 points;
- any file, a new one included, with 25 or more statements more that no test runs.

A drop files an issue labelled `coverage-regression`, or comments on the one already open. Each
run's summary page shows the report, and its `coverage-report` download has the per-line HTML.

The baseline changes only when it's accepted, so a slow slide is still caught. When a drop is
expected (code moved, tests removed on purpose), or coverage rose and the bar should rise with it,
download `coverage.json` from a run's `coverage-report` and accept it in a pull request:

```
gh run download RUN_ID -n coverage-report -D cov
.venv/bin/python tools/coverage_check.py cov/coverage.json --accept --measured "main at SHA, DATE, run RUN_ID"
```

To measure locally: `pip install pytest-cov`, then `python -m pytest -q tests --cov
--cov-report=term-missing` (`.coveragerc` has the settings). One platform alone reads lower than
the combined figure, because each skips the others' tests.

## Files

| Path | What |
|---|---|
| `TheChatPlace.pyw` | Double-click launcher |
| `thechatplace/transcript.py` | Transcript parser |
| `thechatplace/sessions.py` | Desktop metadata, terminal sessions, live state, sorting, the list wording |
| `thechatplace/own_store.py` | The Chat Place's own sessions |
| `thechatplace/titles.py` | Names you've given desktop app sessions |
| `thechatplace/prompts.py` | Your saved prompts |
| `thechatplace/about_you.py` | Finding Claude and Codex local customization files |
| `thechatplace/claude_cli.py` | `claude` commands, the `--resume` guard, the environment, stream-json events, running a turn |
| `thechatplace/billing.py` | How a Claude chat is charged (#658): the subscription or API credits, the check of initialize's `account` before anything is sent, the key's `apiKeyHelper` settings, budgets, the key scrubber and the words for API failures |
| `thechatplace/spend_ledger.py` | What API credits have cost (#658): `api-spend.jsonl` (reservations, settlements, resets, appended only) and `api-limits.json`, under one lock so two chats can't spend the same money |
| `thechatplace/scheduled_waits.py` | Claude's timers, wakeups and watches (#749): `WaitBook` keeps them from the stream (`CronCreate`, `CronDelete`, `ScheduleWakeup`, `Monitor`), `next_cron_time` works out a 5-field cron's next local time, and `lost_sentence` says which won't run when the turn ends, kept after the reply in `OwnSession.reply_notes`. Part 2: `held_waits` (which keep a turn open, up to `MAX_HOLD_DAYS`), `WaitSlots` (Settings' limit on chats kept open), and the words for the row, Turn Status, Stop and quitting. No wx |
| `thechatplace/reply_costs.py` | What chats on API credits cost where you read them (#692): each reply's "Cost: …" last line, kept by reply in `OwnSession.reply_costs`, and the Session list's Cost column from the ledgers, replayed only when they change |
| `thechatplace/model_details.py` | Provider and billing-specific model explanations, dated task guidance, unknown metadata and effort tradeoffs for New Session (#843) |
| `thechatplace/openai_billing.py`, `thechatplace/openai_prices.py` | OpenAI's named system secret and one dated table for estimated standard text-token costs (#661) |
| `thechatplace/providers/codex_api.py`, `codex_billing.py` | The isolated API-credit Codex backend: ephemeral login, route checks and pins, send events, provider-specific reservations, token settlement and bounded Stop (#661) |
| `thechatplace/rewind.py`, `thechatplace/ui/rewind_chats.py` | Retry from Here (named Rewind to Here until #596) and Branch from Here (#468): where to cut a Claude chat's history, what each choice does, putting files back with `--rewind-files` |
| `thechatplace/express.py`, `thechatplace/ui/express.py` | Express (#737): which chats it lists and in what order, its rows' words, and the window's side: the pinned row, the list in the messages, its keys, Go to Express and back, and R's reply through the reply box's own sends |
| `thechatplace/ui/typing_box.py` | `TypingBox` (#841), every rich edit box you type in (the reply box, a first message, a prompt's text, Ask Aside's question and the rest): a multi-line box whose text reads with a line break where Shift+Enter, in a Windows rich edit box, puts a vertical tab |
| `thechatplace/ui/clipboard.py` | The one way text is put on the clipboard, so it's still there after the app quits: `wx.TheClipboard.Flush()` with each copy on Windows, once as the app quits on Linux (GTK waits on the clipboard manager), and not at all on a Mac, which needs none |
| `thechatplace/ui/message_rows.py` | The rows of the messages list and of a subagent's conversation (#799): each message in words, its first line if Settings says so, and the row you're on held while its message grows |
| `thechatplace/list_model.py`, `thechatplace/list_target.py`, `thechatplace/ui/list_control.py`, `thechatplace/ui/list_accessible.py` | The one list control (#876, `dev-notes/list-control.md`): rows by key and the plan from what a list shows to what it should (no wx), the chat a menu command acts on (#826), the list box that keeps the accessibility contract, and its MSAA accessible on Windows, rows answered as objects. The app's lists move to it one at a time in 0.6.8 |
| `thechatplace/favorites.py`, `thechatplace/ui/favorites_host.py`, `thechatplace/ui/favorites_dialog.py` | Favorites (#312): the chats and messages you've marked and the copies kept of the messages, marking them and what their rows say, and the Favorite Messages list |
| `thechatplace/subagents.py`, `thechatplace/ui/subagent_host.py`, `thechatplace/ui/subagent_chat.py` | Subagents (#468): finding and reading them, keeping the loaded chat's up to date and saying when one ends, and the window that shows one's conversation |
| `thechatplace/hub.py` | Gathering the list, noticing finished turns |
| `thechatplace/announce.py` | What gets announced |
| `thechatplace/console_paste.py`, `thechatplace/ui/paste.py` | Console output pasted into the reply box or New Session's First message goes in as a trimmed `console` code block (#701) |
| `thechatplace/commands.py` | Every menu command once (#575): its id, label, access key, key, and which menu it's in. `MainFrame._build_menu` builds the menu bar from it, and `_command_handlers` says what each id does. Ids are kept once released: customizable keys (#635) store them |
| `thechatplace/keymap.py` | Your keyboard shortcuts (#635): `keys.json` (only the keys you changed, by command id, in Windows names; ids it doesn't know are kept), the one name for a key, which keys can't be given and why (`FIXED`, `refusal`), and which command a key runs. `MainFrame.apply_keys` shows a change at once, and feeds `ui_text.your_key`, through which everything the app says names a changeable key (`test_key_names` fails on a default key said any other way) |
| `thechatplace/ui/keys_dialog.py` | Tools, Customize Keyboard Shortcuts and Change Key (#635), and `event_key`, a key press in keymap's names |
| `thechatplace/ui/mac_keys.py` | No Command+letter on a Mac's buttons (#675): `mac_a11y.stop_button_command_keys` keeps wx from giving a button with "&" in its label Command and that letter (which took Command+V from text boxes), keeping Return on the default button and Escape on Cancel, and each window's buttons are swept as it's shown. A Mac dialog has no letter shortcuts. `install` runs before the first window; nothing runs on Windows or Linux |
| `thechatplace/sound_events.py`, `thechatplace/ui/sound_host.py`, `thechatplace/ui/sounds_dialog.py` | Sounds: each event's sound, sound schemes, what the window plays, and Tools, Sounds. `thechatplace/assets/sounds` holds copies of app-kit's WAVs; app-kit plays them. Schemes, scheme files and the gallery follow app-kit's `sounds/SCHEMES.md`, through its `soundschemes` and `soundgallery`; app-kit's `apps.json` is bundled with `--collect-data theideaplace_appkit` |
| `thechatplace/sound_gallery.py`, `thechatplace/ui/sound_gallery_dialog.py` | Tools, Sounds, Browse Gallery: the signed gallery of sound schemes. `--sound-gallery <folder or address>` points it at a gallery of your own for testing |
| `thechatplace/rendering.py` | A message's markdown as a safe HTML page, for the formatted view |
| `thechatplace/speech.py`, `thechatplace/speech/` | Speech, adapted from Image Description Toolkit (ClaudeSpeak's engine scripts) |
| `thechatplace/screen_readers.py` | Speaking through JAWS and NVDA on Windows |
| `thechatplace/orca.py` | Speaking through Orca on Linux |
| `thechatplace/nvda/` | NV Access's NVDA Controller Client (LGPL 2.1, unmodified; see its README and `license.txt`) |
| `thechatplace/platform_paths.py` | Every path and OS call |
| `thechatplace/muse_signin.py`, `thechatplace/muse_account.py` | Muse Code setup: native identity/version checks, account-only MSP connection and browser device-code sign-in; no session execution |
| `thechatplace/providers/muse.py`, `thechatplace/providers/muse_connection.py`, `thechatplace/providers/muse_input.py`, `thechatplace/providers/muse_usage.py`, `thechatplace/providers/muse_changes.py`, `thechatplace/providers/muse_subagents.py`, `thechatplace/providers/muse_rawlog.py` | Muse Code: read-only discovery and history for chats started in Muse Code; for chats started here, create, send, stop, steer, approvals and questions, model and effort, skills, Ask Aside and attachments; Usage and Context, Changed Files, commands and subagents for every chat; bounded native MSP transport with verified schema fingerprints and separate history and execution allowlists |
| `thechatplace/links.py` | `thechatplace://` links to sessions: making, reading and registering them |
| `thechatplace/session_tools.py`, `thechatplace/session_tools_mcp.py` | The session tools Claude turns get (`/wrap` and the like, #165): the tools' answers, the connection to the window, and the MCP server (`--session-tools-mcp`), whose stdio the built app's smoke test checks |
| `thechatplace/ui/` | The wxPython window and dialogs |
| `tests/` | pytest tests, built on made-up records shaped like the real ones |
| `thechatplace/build_info.py` | Which build this is, for Help, About, bug reports and the smoke test |
| `thechatplace/updater.py` | Velopack updates, adapted from GHManage's updater |
| `tools/check_version.py` | Prints the version (`--pack`: with a test build's label); checks a release tag against it |
| `tools/check_portable_zip.py` | Fails a Windows build whose portable zip holds a name the updater would refuse beside it (`updater.PORTABLE_ENTRIES`, #747) |
| `tools/make_version_info.py` | The Windows version resource for the built exe |
| `tools/write_build_info.py` | Writes `thechatplace/_build.py`: which build this is (label, commit, branch, date) |
| `tools/coverage_check.py`, `testing/coverage/baseline.json`, `.coveragerc` | The weekly coverage check, its baseline and its settings |
| `winsetup.bat`, `macsetup.sh` (`.command`), `linuxsetup.sh` | Set up `.venv` on Windows, a Mac or Linux |
| `BuildAndRelease/WinBuilds/build_windows.cmd` | Build on Windows (unsigned) |
| `BuildAndRelease/MacBuilds/` | Build on a Mac (`build_macos.sh`, `.command`), and its signing, notarizing, entitlements and disk image |
| `BuildAndRelease/LinuxBuilds/build_linux.sh` | Build on Linux: the AppImage and update feed for the PC's processor |
| `requirements-build.txt` | Everything a build needs; pins PyInstaller |
| `release-notes/` | One file per release, used as the GitHub release's notes and the update's notes |
