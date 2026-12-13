# Release notes waiting for Muse Code's release (#701)

Muse Code ships as a preview, off by default, in the release after 0.6.9 at the
earliest (Kelly on #701, 2026-12-13; the order is in #884). Its entries wait here, not
in an open release's notes, so they don't conflict each time main's notes change. When
the release is chosen, they go into its `release-notes/vX.Y.Z.md` under Added, Changed
and Fixed, worded for the preview, and named as contributed and maintained by Doug
Lawlor. Every change this branch makes that users notice is here, Muse Code's and
the others it brought (Codex attachments, pasted console output, inline code).

## Added

- **Muse Code chats, a preview.** Turn on Tools, Settings, **Include Muse Code chats
  (preview; restart required)** (Alt+N), save and restart, and Muse Code's chats are listed
  here, and chats of your own run here. It's off at first, and shown once Muse Code is
  installed; with it off, nothing of Muse Code's is looked for, started or read. Tools, Sign
  In, Muse Code still checks the installation and sign-in, and says how to turn it on. Muse
  Code support is contributed and maintained by Doug Lawlor. (#701)

- **Console output you paste becomes a code block.** Paste (Ctrl+V) text copied from a
  console window, such as a command and its error, into the reply box or New Session's First
  message, and it goes in as a code block with the console's padding spaces trimmed, so it
  reads as code in every view, whichever AI the chat uses. You hear that it was pasted as a
  code block. Ordinary text pastes as it is.

**Muse Code**

- **Muse Code setup.** Tools, **Sign In**, **Muse Code** checks installation and
  sign-in, shows status, errors and installation instructions in standard OK dialogs, and
  helps you sign in and check again. You run the installer yourself.

- **Read Muse Code conversations.** Stored Muse chats appear when Muse Code is
  installed. Filter Sessions (Ctrl+Shift+V) lists them by AI, as Muse Code. Open a chat
  with Enter to read, copy, find or export messages. Conversations started
  outside The Chat Place stay read-only. Failed refreshes keep the last
  good history available. An item Muse Code shortened says so where it is,
  and only history that can't be read at all gives a warning.

- **Start Muse Code chats here.** File, New Session offers Muse Code when it is
  installed, with Model, Effort and Permission mode after Title to choose the
  model, effort and permission profile it starts on (Muse Code's own model and
  Ask me unless you choose others). The new chat runs here: it streams replies, and announces each
  pending request with its chat title, even while you read another chat.
  Ctrl+Shift+A offers Muse Code's one-time Allow once or Reject for a
  request (Reject also ends the turn), or answers its questions. Muse's Ask
  me permissions prompt for restricted actions; safe actions can run without
  asking. Stop waits for confirmed cancellation, and you hear whether a turn
  finished or stopped. In the Status column, a chat started here says
  Working, Needs you or Idle. Chats Muse Code started elsewhere stay read-only.

- **Muse Code chats have the Chat menu's commands.** Steer (Ctrl+Alt+Enter)
  sends a message into a running turn. Chat, Chat Settings, Change Model and
  Change Effort switch the chat to another model or effort Muse Code offers,
  and Change Permission Mode (Ctrl+Shift+O) switches between Muse Code's Read
  only, Ask me, Auto-review and Unrestricted, asking first before the last
  two. In Unrestricted, the chat's commands can use anything your account can,
  including the sign-ins and passwords your computer has saved, and the
  question before it says so. Insert Command or Skill (Ctrl+/) lists the chat's Muse Code skills, and
  a message starting with one runs it; its `/compact` compacts the chat's
  context. A chat Muse Code compacted shows the messages from before, and
  Changed Files, the Commands tab and Tools, Subagents still list the earlier
  file changes, commands and sub-agents, read from Muse Code's own log. Attach Files (Ctrl+Shift+F) sends
  images and files with your next message, several screenshots at once, the largest made
  smaller if they're too large together. Ask Aside (Ctrl+Shift+Y) asks a
  read-only side question; Muse Code keeps each side chat in its own list, and
  The Chat Place hides them from yours. Retry from Here (Ctrl+Shift+Z) makes a
  new chat from before one of your messages, with the message ready to change
  and send, and Branch from Here makes one through a message's whole turn.
  Tools, Usage and Context (Ctrl+Shift+U) says how full a chat's context is and
  its last turn's tokens, with your Muse Code plan, for every Muse Code chat.

- **Muse Code in agent conversations.** File, New Agent Conversation
  (Ctrl+Shift+G) offers a new Muse Code chat, or one of yours, as an agent. A
  new one offers the same four permission profiles as New Session, starting on
  Ask me, and asks first before Auto-review or Unrestricted. Its replies are
  handed on like any other agent's, and Send Reply to Another Chat can send a
  reply into a Muse Code chat or start a conversation with one.

- **Continue Here for Muse Code chats.** A chat started in Muse Code itself can
  now be carried on here: Continue Here (Ctrl+Shift+N) makes a new Muse Code
  chat of The Chat Place's own with the whole conversation so far, Muse Code's
  tool calls included. Model and Effort start as the original's, and Permission
  mode on Ask me. The original isn't sent anything or changed, though Muse Code
  notes in its record that it was copied.

- **Changed Files and commands for Muse Code chats.** Tools, Changed Files
  (Ctrl+Shift+D) and the Lists dialog's Files tab list the files Muse Code
  edited or wrote, with each change to read line by line, and the Commands tab
  lists the commands it ran, with whether each failed. This works for chats
  started in Muse Code too. In an agent conversation, a Muse Code reply goes on
  with the files its turn changed.

- **Sub-agents in Muse Code chats.** Tools, Subagents and the Lists dialog's
  Subagents tab list the sub-agents of a Muse Code workflow: each one's task,
  whether it's running, done, failed or stopped, and its report. Enter opens a
  sub-agent's own conversation to read, and the files they changed are in
  Changed Files, marked with each sub-agent's name.
  Stop Background Task stops one piece of background work and lets the turn
  carry on.

- **Muse Code's background work.** For bigger jobs, such as reviewing a
  whole code base, Muse Code starts a workflow whose sub-agents keep working
  after its reply. You hear that it's working in the background, each
  sub-agent's permission request is announced (Ctrl+Shift+A answers it), and
  you hear Muse Code's reply when the work is done. Meanwhile the chat's
  Status is Working, and Needs you while a sub-agent waits for your answer.
  The conversation shows the workflow and each sub-agent's task. A command
  Muse Code leaves running after its reply, such as a test suite, keeps the
  chat Working in the same way until it ends.

- **Long command output no longer stops a Muse Code turn.** A command that
  prints a lot, such as a full test suite, could end Muse Code partway
  through the turn, leaving its permission request where you couldn't answer
  it and the chat saying Idle. Muse Code now carries on.

- **Muse Code 1.4.24.** The Chat Place works with Muse Code 1.4.24, the
  first version where a command you allow runs in Muse's sandbox on Windows.
  With 1.4.20 it doesn't run, because Muse reports that its sandbox is
  unavailable. To update Muse Code, run `muse` in a terminal: it updates
  itself.

- **Muse Code 1.4.25.** The Chat Place works with Muse Code 1.4.25 too.
  Before, once Muse Code updated itself to it, the app said Muse Code's
  history protocol wasn't compatible and listed none of its chats.

- **Muse Code 1.4.28.** The Chat Place works with Muse Code 1.4.28, which
  Muse Code updates itself to. When Muse Code updates to a version the app
  hasn't been checked with yet, the app now says which version it is and
  that it isn't compatible with this version of The Chat Place yet, instead
  of only "Muse Code session discovery is unavailable", and the Muse Code
  view points to Help, Check for Updates. Muse Code can also take half a
  minute to list its chats the first time after it updates; the app now
  waits for it instead of saying discovery is unavailable. (#701)

- **When a Muse Code command is denied on Windows.** Muse's sandbox runs
  commands as a separate Windows account, so a command such as `python` from
  the Python install manager fails with "Access is denied", and Git can refuse
  the folder as "dubious ownership". The user guide's Troubleshooting, Muse
  Code, says how to fix both: a virtual environment in the chat's folder, and
  Git's `safe.directory` setting. (#701)

- **Muse Code chats can use your GitHub sign-in (Windows).** Muse Code runs
  a chat's commands as a separate Windows account, which can't see the GitHub
  sign-in that `gh` and Git keep in your Credential Manager. Turn on Tools,
  Settings, **Let Muse Code chats use my GitHub sign-in from this computer**
  (Alt+O), then restart, and `gh` and `git` in the Muse Code chats you start
  here work on GitHub as you. It's off until you turn it on, because the AI
  in those chats can then read your sign-in. The user guide says what that
  means and how to give it less. (#701)

## Changed

- **Bug reports say why chats couldn't be listed.** When the list says
  Codex, Copilot or Muse Code "discovery unavailable", The Chat Place now
  notes the kind of problem, such as Muse Code not answering in time. Help,
  **Report a Bug** includes those notes for the last day, so a report can say
  what went wrong. As before, they never include your folders, messages or
  the other app's own error text.

## Fixed

- **A Codex message refused before it went gives back its attachments and skills.** Before,
  your text came back to the reply box but the files you'd attached, and any skill you'd
  picked with Insert Command or Skill, were gone, so they had to be added again. This
  includes cancelling the question before a message on API credits, a chat that needed
  reopening first, and a turn still stopping, which now say so rather than that the send
  couldn't be confirmed. If Codex may have had the message, only your text comes back, so
  the files aren't sent twice. (#701)

- **A command in inline code shows as code, not a file link.** In a reply, a command in
  backticks, such as `winget install Kitware.CMake`, or a program named on its own, such as
  `app.exe`, was made a link to a file in the chat's folder that wasn't there. It now shows
  as code. A full path, such as `C:\Tools\app.exe`, is still a file link. (#701)

- **Git can reach GitHub from a Muse Code chat on Windows.** `git clone`,
  `pull` and `push` over HTTPS failed in Muse Code chats started here, before
  even reaching the site, because Muse Code's sandbox account can't use Git's
  usual Windows connection. Those chats now use Git's other one, which works
  there. If your organisation's certificates are only in Windows and you run
  Muse Code chats outside the sandbox, turn off Tools, Settings, **Use Git's
  OpenSSL connection in Muse Code chats** (Alt+C) and restart. (#701)

- Pressing **F5** no longer says Codex or Muse Code "discovery unavailable"
  when their chats are only still being refreshed. That takes a second or
  two, and the list now says it only when listing them actually failed.

- A session list filtered to Muse Code alone that's empty now explains that
  no conversations were found and how to refresh after starting one in Muse
  Code. Pressing Enter in that empty list repeats the guidance. A pending or
  failed history check is identified separately.
