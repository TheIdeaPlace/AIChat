# Development notes

Working documents for developing The Chat Place: research, investigations and design notes
written while working on an issue, before or alongside the code. They record what was found and
the choices weighed, so the reasoning isn't lost once the issue is closed.

These are for people working on the app, not for its users. The user guide and the published
pages are in `docs/`, which GitHub Pages serves; this folder isn't published there. Guides for
testing a change by hand are in `testing/`.

Name each file for its subject, and start it with the issue it was written for. A note may go out
of date once the work is done: the code, the README and the release notes are the record of what
shipped.

| Note | Issue |
|---|---|
| [codex-browser-524.md](codex-browser-524.md): supported browser interfaces, installed 0.163.0 schema and live capability checks | #524 |
| [codex-more-models-review.md](codex-more-models-review.md): review fixes, model sources and native service-tier blocker | #685 |
| [codex-feature-gaps.md](codex-feature-gaps.md): shared workflows, native boundaries and remaining work | #467, #468 |
| [codex-auto-review.md](codex-auto-review.md): per-chat reviewer verification, independent review fixes and validation limits | #358, #374 |
| [steering.md](steering.md): what `claude -p` does with a message mid-turn, how `--replay-user-messages` tells the cases apart, and Codex's `turn/steer` | #238, #239 |
| [peer-messages.md](peer-messages.md): the shapes a message from another Claude session takes in the transcript and on `claude -p`'s output, what was seen with Claude Code 2.1.333, and what hasn't been captured | #123, #891, #906 |
| [sound-design.md](sound-design.md): the rules for The Chat Place's sounds, the families, and every event's sound and notes | #250 |
| [speech-routing.md](speech-routing.md): how The Chat Place chooses what speaks, why NVDA users hear a Windows voice, and the options for fixing it | #98 |
| [main-window-access-keys.md](main-window-access-keys.md): every Alt key in the main window in each state, the rules for labels, check boxes, buttons and hidden targets, the status bar, and the plan | #795, #830, #812 |
| [list-control.md](list-control.md): the one list control: why, the requirements and accessibility contract, the prototype's measurements under JAWS, NVDA, VoiceOver and Orca, the owner's decisions, and the plan for moving every list, one pull request each | #876 |
| [usage-and-spending.md](usage-and-spending.md): Usage and Spending (Ctrl+Shift+4): what each provider can report and how fresh, the owner's decisions, and the provider-neutral contract a new provider implements | Usage and Spending |
| [linux-port.md](linux-port.md): Linux and Orca: naming controls through ATK, reading message rows, which way announcements reach Orca, the formatted page, and what the AppImage keeps of the system's libraries | Linux port |

- [Provider integration review slices](provider-integration-slices.md): release scope, layer boundaries and review gates (#184, #171, #225).

- [Owned Codex chats](codex-owned-chats.md): execution, policy and review evidence (#184, #171, #225).

- [Codex saved command rules](codex-command-rules.md): native boundary reproduction, conservative refusal candidate and release decision (#257).

- [Codex CLI discovery](codex-cli-discovery.md): Finder launches, native npm/bundle lookup, three-state settings and Windows evidence (#277).

- [Codex live task lists](codex-live-tasks.md): installed history checks, event routing, saved snapshots and visual review (#318).

- [TCP-owned remembered approvals](codex-remembered-approvals.md): consent authority, matching and revocation for #307.

- [GitHub Copilot CLI probe](copilot-cli-probe.md): what Copilot CLI's JSON output, saved sessions and ACP permission requests look like, and how the app could use them (#352).

- [Muse Code onboarding plan](muse-code-onboarding.md): first milestone for executable detection, missing-agent guidance, installation instructions and sign-in assistance (issue not yet assigned).

- [Muse Code history plan and implementation](muse-code-history.md): second milestone for session discovery and read-only conversation history, with validation limits (issue not yet assigned).

- [Muse Code execution plan](muse-code-execution.md): third milestone for owned chat creation, turn streaming and native permissions (issue not yet assigned).

- [Muse Code Chat menu plan](muse-code-chat-menu.md): making every Chat menu command either work for a Muse Code chat or say why not, starting with a sweep test (issue not yet assigned).

- [Release notes waiting for Muse Code's release](muse-code-release-notes.md): every user-visible change on the Muse Code branch, held until the release it ships in is chosen (after 0.6.9 at the earliest), then moved into that release's notes (#701).

- [Muse Code chats: Git over HTTPS and your GitHub sign-in](muse-code-github-sign-in.md): what Muse's Windows sandbox account can reach, why Git's schannel fails there, where `gh` and Git Credential Manager keep the sign-in, what Muse's secret scanner hides, and why the app doesn't pass the sign-in on (#701).

- [Connecting another agent](connecting-an-agent/README.md): the Muse Code notes above, turned into a process for connecting the next AI agent (#701). It covers the same milestones in order (detection and sign-in, read-only history, chats of the app's own with native permissions, then every menu command) and the rule behind all of them: check each feature against the installed agent before building it, because the Muse Code schema promised things the installed build refused. Alongside the guide are what went wrong with Muse Code and how each was fixed ([lessons](connecting-an-agent/lessons.md)), which files each milestone touches ([codebase map](connecting-an-agent/codebase-map.md)), and four scripts to copy: a check of the methods and fields the app sends against the agent's schema, a comparison of two builds' schemas, a harness for checking the real agent with made-up content, and the Chat menu sweep test.

- [User guide review](user-guide-review.md): agreed corrections and improvements to the user guide, and decisions for Kelly, from a Claude and Codex review against 0.2.0.

- [Backup history reader](backup-reader-436.md): the #436 UI contract and isolated Codex recovery.
- [Approval noise post-mortem](approval-noise-postmortem.md): how automatic approval review buried the chat, the cross-project changes (#566), and the fix (#564).

- [Codex workflow follow-up](codex-workflows.md): queue identities, subagent turn attribution, standalone OAuth and real protocol limits (#526, #569, #570, #597, #598, #536).


- [Model information in New Session](model-information.md): sources, discovery boundaries and acceptance criteria.
- [Settings' focus](settings-focus.md): the one design for where focus starts and where the tab keys take it in Settings, with the path on each platform (#939).
