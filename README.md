# The Chat Place

This guide uses Windows key names. On a Mac, use Command (Cmd) for Ctrl,
Option for Alt and Return for Enter. Open menus from the menu bar (VoiceOver:
VO+M), rather than Windows Alt menu sequences. On a Mac, dialogs follow the Mac's own keys:
Return presses the default button, Escape cancels, and Tab or VoiceOver reach the rest.

A keyboard and screen reader friendly home for your AI chats, together in one session list.

The Chat Place is an independent project by Kelly Ford and other contributors, not made, sponsored or endorsed by
Anthropic, OpenAI, Microsoft, GitHub or Meta. Claude and Claude Code are trademarks of Anthropic; ChatGPT and Codex are
OpenAI products; GitHub Copilot is a product of GitHub, a Microsoft company; Muse Code is a product of Meta.

New to The Chat Place? The [user guide](https://theideaplace.github.io/AIChat/user-guide.html) starts
with the everyday things and goes deeper; it's also in the app, under Help, User Guide. This README
has the full details.

Keyboard shortcuts: [a web page](https://theideaplace.github.io/AIChat/keyboard-shortcuts.html), also as
[Markdown](docs/keyboard-shortcuts.md) and [plain text](docs/keyboard-shortcuts.txt): the same list
as Help, Keyboard Shortcuts (F1) in the app.

> **Status: version 0.5.0, a pre-release** (0.1.0, the first release, came out on 7 October 2026). The Linux
> build is a preview. How it has been tested is in [DEVELOPING.md](DEVELOPING.md#how-its-been-tested).

The Chat Place brings Claude and Codex chats into one accessible list. Read each conversation,
find or export its messages, hear when it answers, and reply to chats started here. Provider
identifies the AI; Kind identifies where a session started. Support for other providers, such as
Ollama, is planned. Provider-specific features name their provider and are available where that
provider supports them.

Muse Code chats are a preview, off until you turn on **Include Muse Code chats (preview; restart required)** in
Settings (Alt+Q, on its Chats tab) and restart. Then Muse Code's conversations are listed and read, and Muse
Code chats of your own run here. Muse Code support is contributed and maintained by Doug
Lawlor.

For Claude chats, replies use your existing Claude subscription, signed in to Claude Code, and never use an API
key, unless you make a chat on API credits (see [Chats on API credits](#chats-on-api-credits)). Its own sessions' turns are Claude Code turns in headless mode (`claude -p`). Anthropic's
help article [Use the Claude Agent SDK with your Claude plan](https://support.claude.com/en/articles/15036540-use-the-claude-agent-sdk-with-your-claude-plan)
says those count against a monthly credit; past it, turns stop unless you've turned on extra
usage, which is billed. Tools, Usage and Context (Ctrl+Shift+U) shows where you
stand. Reading the desktop app's sessions costs nothing.

## What it does

One window, three parts, in Tab order: the **session list**, the **messages** of the loaded
session, and the **reply box** with Send and Stop. Shift+Tab goes back the same way, and the
session list is always there. **F6** and **Shift+F6** move between those parts and the **status
bar**, which holds whatever was said last ("12 sessions: 1 needs you", "Claude is using Bash.") in
a read-only box to read by line, word and character; **Ctrl+9** goes straight there. The status
bar isn't a Tab stop, and your screen reader's own read-status-bar key still works (Orca's
too).

**Access keys** (Windows and Linux) work from anywhere in the window, the status bar included:
**Alt+L** the session list, on the chat you have open; **Alt+M** the messages; **Alt+Y** your
message. **Alt+D** sends and **Alt+P** stops. **Alt+O** is Commands and **Alt+I** Attach Files
(Open in Claude in a desktop app chat), **Alt+E** Continue Here, **Alt+N** New Session and
**Alt+R** Refresh; you stay where you were, and come back there when a dialog closes (after
attaching files, you're in the reply box with them). **Alt+A**
turns Show tool activity on or off, as Ctrl+T does, and you stay where you were. When a key's
control isn't there, such as Alt+Y in a chat you can't reply to here, it says so and you stay
where you are. On a Mac, use the Go to commands (Cmd+1, Cmd+2, Cmd+3, Cmd+9) instead.

### The session list

- **Session list.** Each item reads its title, its repo folder, its state (needs you, working or
  idle), and when it was last active: "Fix the release build, QuickMail, needs you: Choose a
  version number, active 1 minute ago". By default sessions that need you come first, then
  working ones, then the rest, newest first. **View, Sort Sessions** (Alt+V, O) chooses another
  order: by status (that default), newest first, oldest first, by title, or by folder (A to Z,
  newest first within one title or folder). The choice is remembered, and choosing it reorders
  the list at once, keeping you on the same session. The list refreshes itself every five
  seconds. While you're in the list, rows don't move: a changed session is updated where it is
  and a new one is added at the end. F5, or a refresh while you're elsewhere, puts it back in
  order, keeping you on the same session. If discovery becomes unavailable, the last
  known chats stay listed and a notice warns that they may be out of date. F5 reports
  whether discovery is still unavailable. F5 also says the list's counts: "10 sessions: 2 need
  you, 0 working." With a filter on, every count is about the chats in the list: "Showing needs
  you: 2 of 14. 2 need you, 0 working."
  **Filter Sessions** (Ctrl+Shift+V; View, Show Sessions, Filter Sessions, Alt+V, H, F) chooses
  which sessions are listed. Its dialog has one checked list per category, each one Tab stop:
  arrows move through it and Space checks or clears an item. In Tab order: **AI** (Alt+A:
  Claude, Codex, GitHub Copilot, and any other AI whose chats are listed, such as Muse Code, whose
  chats are listed when it's installed as the app starts); **Session type**
  (Alt+T: Desktop app, Cowork, Chat Place, Terminal, plus any other kind a chat has, such as
  agent conversation, imported or kept chat); **Status** (Alt+S: Needs you, Working, Idle);
  **New reply** (Alt+P: With a new reply, Without a new reply); **Remote Control** (Alt+M: On
  Remote Control, Not on Remote Control); **Favorites** (Alt+F: Favorites, Not favorites);
  **Group** (Alt+G: Ungrouped, then each group, yours
  and the desktop app's);
  and **Show** (Alt+W: Current chats, meaning not archived or hidden, Archived, Hidden). Then
  come a read-only **Count** box (Alt+C: "Shows 3 of 369 chats.", or "Shows 0 chats: nothing
  checked under AI."), **Reset** (Alt+R), OK and Cancel. A session is listed when it matches at
  least one checked item in every category: "any" within a category, "all" across them, so
  "Claude or Codex sessions that need you" can be asked, but not "Claude sessions that need me
  and Codex sessions that are idle". Cowork is a type of its own: check Desktop app and Cowork for
  both. At first everything is checked except Archived and Hidden, which lists every session that
  isn't archived or hidden; Reset puts the lists back to that, and **View, Show Sessions, Clear
  Filter** (Alt+V, H, C) applies it from anywhere. Archived is the AI app's own state (the
  desktop app's archive, say), which The Chat Place never changes; Hidden is The Chat Place's
  own (Delete). Archived and hidden sessions are listed only when checked under Show, in a group
  as anywhere else. Enter keeps the choices, even from a list, and Escape cancels. After OK
  you're in the session list on its first session, and you hear what it shows ("Showing Claude
  or Codex, needs you: 5 of 369 chats, 357 archived or hidden not shown."). The list's name stays
  "Session list"; its description says what it shows and what it leaves out ("Codex, needs you,
  3 of 369, 357 archived or hidden not shown"; with the first filter, "12 of 369, 357 archived
  or hidden not shown"; none when nothing is left out). A count changing by itself changes the
  description quietly. A saved filter other than the first is said once at start-up, and opening
  a chat the filter leaves out says what was added and what's shown. Ctrl+F narrows whatever the
  filter shows ("matching …" in the description), and Escape clears only the Ctrl+F text.
  The filter is remembered. It remembers what you cleared, so a new AI, type or group starts
  checked; if a group the filter was showing by itself is deleted, it goes back to every group and
  the status bar says so once. A view chosen in an older release becomes the matching filter the
  first time this one starts (Needs You becomes only Needs you under Status, a group only that
  group, Archived only Archived under Show, and so on). Opening a session the filter leaves out
  (a link, a notification, the status bar's needs-you button) widens the filter only as much as
  it takes and says so ("Including archived chats, to show Fix the build.").
  **View, Session List Columns** (Alt+V, C) chooses what each line says and in what order, so
  it can start with the status rather than the title. The columns are Title, Favorite, Provider (Claude, Codex, Copilot or Muse Code),
  Charged to, Cost, Folder, Status, New reply, Last activity, Kind (desktop app, Cowork, terminal or The Chat Place),
  Remote Control, Archived, Hidden and Groups, all shown at first, and **Started** and **Last message**,
  which aren't shown until you add them. Provider says which AI; Kind says where the session started.
  **Charged to** says how each of The Chat Place's own chats is paid for: "Claude subscription",
  "Claude API credits", "ChatGPT subscription", "OpenAI API credits" or "Copilot plan". It's the
  one place a row says a chat is on API credits. It's left out of the line for sessions started
  outside The Chat Place, whose charging can't be known for sure, and for agent conversations.
  Saved column choices from before it existed gain it once, just after Provider. **Cost**
  (#692) says what a chat on API credits has spent in all, in the words Properties uses: "$1.42",
  or "an estimated 3 cents" for Codex ("cost unknown for 12,400 tokens" for a model with no known
  price, never $0). It's left out for subscription chats, sessions started elsewhere and chats
  that haven't spent anything; saved choices gain it once, just after Charged to, and removing
  it is remembered. **Favorite** (#312) says "favorite" on the ones you've marked; saved choices
  gain it once, just after Title. Other
  clients may be identified as an editor, command-line or external session. Saved custom choices
  gain Provider immediately after Title (or first if Title is hidden), without changing their other columns; removing it afterward is remembered. A column with nothing to say for a session is left out of its line. Last
  activity is the last time the session did anything. While a session is working or waiting on
  you, that's when its transcript was last written, so one working through a long turn, or run
  outside The Chat Place, reads "active just now" rather than the time the turn began;
  an idle one keeps the time its own record gives. How long a turn has been running is in Turn Status (Ctrl+Shift+T). **Started**
  says when the session began ("started 2 days ago"). Last message says
  where each conversation ended without loading it: the provider's name ("Claude:" or "Codex:") or "You:" and the start of the
  last message either of you wrote, in the words the open chat reads it in, on one line (about
  150 characters, cut at a word with "…"; a link reads as its words, a bare web address as its
  site, a heading or list item ends with a full stop: "What changed. The upload test…", and a
  code block is said as what it is: "Code block, Python, 3 lines"). Tool calls and their results don't count. Press Enter to load the session and
  read the whole message. A session whose conversation is missing or can't be read says nothing
  there. For Claude chats, only the end of each conversation file is read, in the background, and again only when
  the file has changed. Codex reads its supported history API in cached background batches,
  chats active since they were last read first;
  neither provider reads Last message while the column isn't shown and Express (below) is off. While a session is working,
  the line you're on keeps its last message until the status changes, so a screen reader doesn't
  read it again each time the provider writes; other lines change at once. The
  dialog has Available columns and Shown columns (in the order they're read), with Add, Remove,
  Move Up, Move Down, Move to Top, Move to Bottom and Reset to Default, and a preview of the
  selected session's line. Enter in Available adds a column, Delete in Shown removes one (on a
  Mac, Delete or Fn+Delete), and
  Alt+Up, Alt+Down, Alt+Home and Alt+End in Shown move it (Option on a Mac); each is said
  ("Status moved to top, 1 of 11") and you stay on the column you moved. OK saves the choice
  in The Chat Place's settings and rewrites the list at once; Escape cancels. With Status first,
  typing a letter no longer jumps to a title (nor with Last message first, where lines start
  with a provider's name or "You"); Ctrl+F still finds a session by title or folder.
  Arrowing doesn't load anything; **Enter loads that session** into the messages list, moves you
  there, and says "Loaded Quiet one, 12 messages."
- **What "needs you" means.** For a Claude desktop app session: it isn't working right now (it can
  still be open in the desktop app), and the desktop
  app's summary of its latest turn says it's waiting on you, either with a "needs action" note
  (read after "needs you:") or a status such as blocked, needs input or review ready. The desktop
  app doesn't write that summary after every turn, so a session can be waiting on you and still
  show as idle. For a Claude chat started in The Chat Place: Claude is waiting right now for a
  permission, a question or a plan (Ctrl+Shift+A), which ends when you answer; or its last turn
  failed, or tools were refused in it, which is saved with the session and lasts, even across a
  restart, until its next turn starts. Codex chats say needs you for permissions or questions;
  unavailable status means live state could not be verified. After an uncertain send, use Stop
  (Ctrl+Period) to recheck the chat, and check its history before sending again.
- **The session's menu** (Applications key or Shift+F10 in the session list, VO+Shift+M with
  VoiceOver on a Mac, or a right-click) has the commands for the selected session:
  load, open in Claude, continue here, rename, Remote Control, groups, export, and hide or delete.

### Express: what every chat is doing

Express is off until you turn it on, with **View, Express** (Alt+V, X) or the check box **Show
Express at the top of the session list** in Settings (Ctrl+Comma). It works the same for every
kind of chat: Claude, Codex, Copilot and agent conversations.

- **The Express row** is then always the first row of the session list, whatever the sort, the
  filter or what you've typed in Ctrl+F. It reads "Express, 7 chats, 1 needs you, 2 working, 2
  with new replies": how many chats have the newest activity, up to the most Express shows, how
  many are waiting for you or working, and how many have a reply you haven't loaded yet. Each
  part is left out when it's none. The open list can hold more than this says: the chat you're
  on, and any others it's keeping in place, stay after they stop being among the newest.
- **Which chats.** The ones the session list is showing right now (the same filter, so to cover
  only some chats, use Filter Sessions) with the newest activity, up
  to the number Settings gives in **Chats Express shows at most** (10 at first, 1 to 50). Chats
  with nothing in them yet are left out.
- **Enter on the Express row** shows Express in the messages list, one row per chat, on the
  first one. Each row reads the chat's name, its provider, what it's doing (needs you and why,
  working, or idle), its newest line and when it was last active: "Release notes, Claude,
  working, Claude: Running the tests now, active 1 minute ago". The newest line is the same as
  the end of the chat and the session list's Last message column: yours or the AI's, whichever
  came last. The status bar says "Express, 7 chats". The reply box's place says "Press R to
  reply to the chat you're on."
- **Sort Express.** **View, Sort Express** (Alt+V, P) sorts Express **Same as the Session List**
  at first, so it follows the order chosen in View, Sort Sessions. It can have its own order
  instead, any of the session list's: **By Status** (needs you, then working, then the rest),
  **Newest First**, **Oldest First**, **By Title** or **By Folder**. The order doesn't change
  which chats are in Express: they're the ones with the newest activity, and the one you're on.
- **In Express**, Up, Down, Home and End move between the chats. **Enter** opens that chat, as
  Enter on it in the session list does. **Shift+Enter** reads its whole latest reply (the row
  has only the start of it; with Settings reading whole messages in the list, the row has more
  of it, about the first 1,000 characters). **Ctrl+C** copies that reply. **Lists**
  (Ctrl+Shift+I), **Links** (Ctrl+L) and Code Blocks (Ctrl+Shift+B) list the links and code blocks
  in that reply, whole; for the chat's files, tasks and the rest, and for an agent conversation's
  links, open it. **Alt+Enter** shows the chat's Properties. **Escape**
  goes back to the session list, on the Express row; Express stays in the messages until you open
  a chat, and Enter on its row comes back to it, in order again.
  The **Applications key** or **Shift+F10** opens the selected chat's menu. **Delete** hides it.
  To bring it back, include Hidden in Filter Sessions and choose **Bring Back Session** on its row.
  **Shift+Delete** asks before permanently deleting a supported session. On a Mac, use Fn+Delete
  to hide and Fn+Shift+Delete to delete permanently.
- **Go to Express.** **View, Go to Express** (Ctrl+4, Cmd+4 on a Mac) opens Express from anywhere
  in the window, on its first chat. Press it again in Express to go back to where you were: the
  same chat opens again, with focus in the control you left, or the nearest to it, if it's gone.
  In the messages you're on the same message once the chat has loaded (the newest, if that one
  can't be found); in the reply box your draft is there, with the cursor where it was. If you were
  in the session list or somewhere else in the window, you go back there. Going to Express puts a
  message that's waiting for its chat to get ready into that chat's reply box, as opening another
  chat does. If Express is already open and you're elsewhere in the window, the key goes into it.
  After you open a chat from Express with Enter, the key goes to Express, and pressed again it
  comes back to that chat. A chat that the filter no longer shows, or that has been archived,
  still opens. If it was deleted, or you've hidden it since, you go to the session list and hear
  why. If the session list's row you were on has left the list meanwhile, you're on the open chat's row, or the
  Express row with none open. If you opened Express by its row, there's nowhere to go back to, and
  the key goes to the session list, as Escape does. With Express off, it says how to turn it on.
- **R** opens a small box titled "Reply to Release notes (Claude)", the same words as its text
  box's name, so you always know where it's going. Ctrl+Enter in the box, or Send, sends it
  (Enter starts a new line, as in the reply box), the chat starts working, and you're back in
  Express on the same chat. If it can't be
  sent, the box stays open with your text in it and you hear why. A Codex or Copilot chat that
  isn't ready yet is got ready first, and the message goes as soon as it is; if that fails, it's
  put in that chat's reply box. On a chat you can't reply to here (a desktop app, Cowork or
  terminal session, or one The Chat Place only lists), R says why and, where the chat allows it,
  offers Continue Here. In a Codex chat's reply, a chat control on the first line (`/model`,
  `/compact`, `/skills` and the rest), or `/compact` in a Muse Code chat's, is done as in its reply box: anything below it stays in
  the box, and a skill chosen with `/skills` goes with the message. A control needs the chat
  ready; if it isn't, it's got ready and the control stays in the box to send again.
- **Live.** Rows change as chats work and finish. The row you're on changes when its chat's status
  does, not at each new line while it works, so it isn't read again at every step; arrow away
  and back to hear its newest line. While you're in Express, or in one of The Chat Place's
  dialogs, its rows stay in the order they're in: a chat that has something new is updated where
  it is, and a new chat is added at the end. They're put back in order while you're in another
  app or elsewhere in the window, and when you press Enter on the Express row. Whatever arrives,
  you stay on the same chat until it's hidden, archived or deleted, it leaves the group shown, or
  you change the filter or the Ctrl+F text. A chat that only its status takes out of the filter
  (answered, with only Needs you checked) stays while you're on it, in Express, a dialog or another app, or on the window's other
  controls (the note, the buttons, Show tool activity and the status bar). It goes when you move
  to another row, go back to the session list, or press F5 or the Refresh button. If your chat
  goes while you're elsewhere, you hear the row you're on as you come back to Express, and until
  then commands say no session is selected. Enter on the Express row starts at the first chat.
- **Columns.** View, Session List Columns (Alt+V, C) while Express is open chooses Express's own
  columns, with the same dialog: Name, Favorite, Provider, Status (needs you, working or idle), Newest line,
  Last activity, Last reply (the AI's latest, never your own message), Kind and Folder. Name,
  Favorite, Provider, Status, Newest line and Last activity are shown at first. In the session list, the
  same command opens the session list's own columns, with Express open or not (#820).
- The Express row isn't a chat: Rename, Hide, groups, Delete and the rest say no session is
  selected on it.

### Reading a chat

- **Messages:** newest last, with focus on the newest. Each row is "You:" or the provider's name, such as "Claude:" or "Codex:", and the
  **whole message** as words on one line (headings and list items as sentences, and each code block
  as what it is: "Code block, Python, 14 lines"; marks such as stars,
  underscores, pipes and backticks stay in a tool row's command).
  **View, Message List Columns** (Alt+V, U) chooses what each row says and in what order, as
  Session List Columns does for sessions. The columns are **Favorite** (on a message you've made one, #312), **Who** (You, the
  provider's name, or a tool), **Message**, **Cost** (on a chat on API credits, what each reply cost) and **Time**
  (when it was sent: "3:42 PM" today, "Dec 2, 3:42 PM" before; in a Codex chat, when the
  turn started, as that's the time Codex gives). All but Time are shown at first; Time isn't until you add it. Take Who away to hear only the messages, or move Cost
  to the top to hear each reply's cost first. Message can be moved but not removed. The choice
  is remembered, and it's used in a subagent's conversation and by Find (F3) too.
  On screen it's cut off at the list's edge, and a
  row shows at most 40,000 characters; its accessible name is whole. Settings,
  Reading messages turns that off, for just the first line, without its markdown marks. While a
  reply is being written, the row you're on is left as it is until you leave it, unless its first
  line changes. The list's name is only "Messages in" and the chat's title, so it never changes
  while you're there. The session's state, its model and whether it's read-only are the list's
  description, which a screen reader can read. **Enter** (or the context menu's Read Full
  Message, with the Applications key, Shift+F10, VO+Shift+M or a right-click) shows the whole
  message as a formatted page. It starts with who wrote it as heading 1, and your screen reader's
  browse mode moves by heading (H), table (T, then its cell commands), list (L) and code block
  (each is a region: R in JAWS, D in NVDA, named like "Code block, Python, 14 lines"). Web links open in your browser; safe local files open in their default app. **Read as Plain Text** (Alt+P)
  switches to a read-only text box, to read by line, word and character (Option+P on a Mac), and
  Settings can make that the default. Escape closes either, back on the same message. On a Mac the
  page is shown by the system's WebKit, and VoiceOver moves through it with the rotor (VO+U) and its
  heading and table commands; Command+W also closes it. On Windows the page needs Microsoft's Edge
  WebView2 runtime, which comes with Windows 11; without it, the text box opens. On Windows,
  closing the page hides and empties its window rather than closing it, and the next message
  loads into it, so WebView2 is closed only when you exit. While hidden it holds an empty page,
  and nothing is on screen or reachable until you open another message. If WebView2
  stops working (it doesn't load the page, or the page stops answering while its window is in
  front), the page closes within half a minute, the
  message opens in the text box, you hear
  "The formatted view stopped working. Showing plain text until you restart The Chat Place.",
  and messages open as plain text until you restart. Nothing in the
  page is fetched from the internet, and HTML in a message is shown as text, never run. **Lists**
  (Tools, Lists, **Ctrl+Shift+I**, from the session list, the messages or the reply box) is
  one dialog for each kind of thing in a chat: **Code Blocks**, **Links**, **Changed
  Files**, **Commands** (each command Claude ran: what it was for, "done", "failed" or "no result
  yet", and its output), **Decisions** (each question Claude asked, with your answer) and
  **Tasks** (the task list: each step, "to do", "in progress" or "done", in the provider's
  order) and **Subagents** (Claude, Codex and Muse Code chats: work handed to a subagent, "code-reviewer:
  Review the branch. Done, 34 messages, 12 tool calls, 4 minutes", or "Running" with how long so
  far; its details are the prompt it was given and its final report, and Enter or Read
  Conversation, Alt+R, opens its conversation, below) and **Auto Approvals** (Codex chats started here:
  the requests decided for you, each one automatic review allowed or didn't and each one Allow for
  This Chat answered, "You allowed it for this chat", always for the whole chat, with the
  reviewer's reason; requests you answered yourself aren't listed; Copy copies the command). Codex chats also list tasks captured while run here, alongside Code Blocks and Links.
  **Show items from** (Alt+S) chooses This message or The whole chat; for files, commands, decisions,
  tasks and subagents, "this message" is the selected message's turn, from your message to Claude's reply (for
  tasks, the ones added or changed in it); auto approvals are always the whole chat's. Links,
  commands, decisions and subagents list the newest first; code blocks and files are in the order they appear.
  The kinds are a list of their own, **Kinds**
  (Alt+K), each with its count ("Commands (12)"), which Tab and Shift+Tab reach on Windows and on a
  Mac; arrowing it changes the items shown, and Enter goes to them. From anywhere in Lists,
  **Ctrl+Tab** and **Ctrl+Shift+Tab** or **Ctrl+Page Down** and **Page Up** on Windows, and
  **Cmd+Shift+]** and **Cmd+Shift+[** or **Cmd+Page Down** and **Page Up** on a Mac, change the
  kind and stay on its list (Control+Tab is left to macOS, which uses it to move between groups of
  controls; where ] and [ need Option, use Cmd+Page Down and Up); on Windows, **Ctrl+1** to
  **Ctrl+8** go straight to one. It opens on the kind you used last.
  **Ctrl+Shift+B** opens it on Code Blocks for the selected message, **Ctrl+L** on Links for the
  whole chat, **Ctrl+Shift+J** (Tools, Tasks) on Tasks for the whole chat, Tools, Subagents (Alt+T,
  G) on Subagents for the whole chat, the messages' Subagents (G, on the reply or Agent
  tool call of a turn that used subagents) on Subagents for that turn, and **Ctrl+Shift+D** on
  Changed Files, for the selected message's turn (or your
  latest) if it changed any files, else for the whole chat. Enter reads an item in full in the Details box
  (on Links, Enter or Open opens the link and closes Lists); Ctrl+C (or Copy)
  copies it (the code, the address, the file's path, the command or your answer), and on Links
  Ctrl+Shift+C (or Copy as Markdown) copies a Markdown link. Typing narrows the list (the letters go
  to its Filter box); Down Arrow comes back. When what you type matches nothing, you hear so once
  ("No links match."), which is also the list's one line. A kind with nothing says so ("No commands in this
  chat."). **Ctrl+Shift+C** copies the message's last code block straight away. A link reads as
  its words and then where it goes, a bare address as itself (a long one shortened to its site and
  its end), then who wrote it and roughly when, and "in code" for one in a code block or inline
  code: "release notes, github.com/…/tag/v0.1.5. Claude, 3 messages ago". Each address is listed
  once. Local paths are listed as **file**, including Windows drive paths, network paths and
  file: URLs, bare or inside inline code, quotes, angle brackets or Markdown links. Paths with
  spaces need one of those delimiters. A `:12` line number means the file itself. Clear relative
  file references, such as `[main.py](src/main.py)`, use the session's working folder when known.
  Inline code with a space in it is a file only if that file or folder is on this computer,
  such as `My Notes.txt` in the session's folder or `C:\Program Files\Tool`. Otherwise it can't
  be told from a command, such as `winget install Kitware.CMake`, so it stays code, and so does
  any path among its words. A program named on its own, such as `app.exe` or `./build.sh`,
  stays code too, unless it's in the session's folder. A full path with no space, such as
  `C:\Tools\app.exe`, is always a file. Folders on another computer, including mapped drives
  and network shares, aren't looked in.
  **Open** opens an existing safe file in its default app. **Open containing folder** selects
  it in File Explorer or Finder (on Linux, the file manager or its folder). A folder offers
  **Open folder** and Copy. Executable, script and shortcut types offer folder access and Copy;
  the row explains why Open is unavailable. Missing files say **File not found. Copy only.**
  File safety and existence are checked again when you choose an action. A network path
  (`\\server\share\…`) isn't checked while the list or page is shown, so an unreachable
  computer can't hold up The Chat Place; it's checked when you choose Open. The formatted reading
  view uses the same rules when you activate a file link; Ctrl+L provides the folder and Copy
  actions. A code block containing just one path also offers Open and folder access, while
  Enter still reads the code and Copy keeps its original text. Other unsupported link types
  are copy-only. Links in tool calls and results are listed only with Show Tool
  Activity on. Changed files are listed for Claude, Codex, Copilot and Muse Code chats; commands for Claude
  and Muse Code chats, and decisions for Claude chats, for now. Codex chats
  also list live tasks captured while run here; older chats and chats run elsewhere may have no
  saved list. Question cards read as
  "Claude asked: Which version?" with the options in the full text,
  then "You answered: ...". Refused tools read "Permission denied: ...". Tool calls and tool
  results are hidden unless you turn on Show Tool Activity (Ctrl+T); so is Claude's thinking,
  where Claude Code kept its text ("Claude, thinking: …"; most thinking is kept without text). Thinking
  is never spoken as it happens and never counts as Claude's reply or the Last message. It's set for each session and
  remembered, so turning it on for one session leaves the others as they were. With it on, the open session's
  tool calls are also **spoken as they happen**, so a long turn isn't silent: "Using Bash: git
  status; Read: main.py." In The Chat Place's own sessions, what Claude writes between tool calls
  ("Let me check the build.") is spoken too. A run of calls is gathered for a moment and said
  together, counted when there are many ("Using Read 4 times, then Bash."), and never cuts off your
  screen reader. At the summary level tools are always counted; at silent only the status bar shows
  them. Tool results aren't spoken. New messages arrive at the end without moving you.
- **Subagent conversations** (Claude and Codex chats; the examples are Claude's): Enter on a subagent in Lists opens its conversation,
  titled "Subagent code-reviewer, in" and the chat's name, read like the messages list: "Claude:"
  for what Claude asked it, the subagent's name for its replies, the whole message read on arriving
  where Settings says so, Enter to read one in full, Ctrl+C to copy it, the Applications key for
  both, and Ctrl+T for its tool activity (there only). A subagent still working, or sent on again
  by Claude, adds its messages at the end without moving you, and "Subagent code-reviewer finished." is said when it ends;
  Escape goes back to Lists. A long conversation takes a moment to read: Enter again says "Still
  reading that subagent's conversation", and it opens by itself only if you haven't moved on. If
  you have, you hear so and press Enter on it again. Read-only, for desktop app, terminal and Chat Place chats alike. With
  a Claude chat loaded, a subagent ending is also announced at the full level ("finished",
  "failed" or "stopped").
- **Escape** in the messages or the reply box (or Backspace in the messages) goes back to the
  session list, on the same session. Enter there on the session that's already loaded takes you
  back to its messages where you left them, without reloading.
- **Command results and compaction:** local Claude Code output, such as `/context`,
  appears as Claude Code messages with tool activity off. After `/compact`,
  a Conversation compacted row and a queued announcement confirm it happened. Reported
  before/after token counts appear there and update Usage and Context. The earlier
  conversation summary remains available with tool activity on. Terminal formatting is
  removed; long command output is shortened with a notice, including in exports.
  Command-result notifications use a brief summary even in Full announcements;
  Silent keeps them in the status bar.
- **Changed Files** (Ctrl+Shift+D, Tools menu) opens Lists on Changed Files: the files
  Claude, Codex or Copilot changed in the selected message's turn (your latest, if none is selected), or in the
  whole chat, each with its line counts ("main_frame.py, 40 lines added, 12
  removed, in thechatplace\ui"). Enter on a file reads its changes in a text box, a line at a
  time: where each change is, then its lines, each starting with how it changed. Settings, "Mark
  changed lines with" (Alt+M) chooses words ("Removed:", "Added:", "Unchanged:", the default), short
  words ("Del", "Add", "Same"), diff symbols ("-", "+", and "=" for an unchanged line), or diff
  symbols with changed lines, where a line and the line that replaced it read "!- old", then
  "!+ new". Symbols are spoken only at a screen reader punctuation level that reads them. Copied
  text is marked the same way. It's built from the
  transcript, so it works for desktop app sessions too, with no git needed. Changes a subagent
  made are counted, for the whole chat and the turn that started it, with which subagent made them
  ("main.py, 4 lines added, by code-reviewer"); notebook edits aren't counted yet. For Copilot chats it's
  built from Copilot's own log, whichever tool made the change, so chats started in Copilot CLI
  have it too, and reading it never starts Copilot; a deleted file says "deleted". For Codex,
  it uses completed file changes from Codex's own history, including chats started outside The Chat Place.
  Renames say "renamed" and show the old path in the details; Copy copies the new path.
  Pending, declined and failed edits aren't counted. Changes made through shell commands or other
  tools that don't report file changes aren't counted either. When the loaded
  session's turn ends, the announcement (at the full level) is followed by a one-line summary:
  "Changed 3 files: main_frame.py, 40 lines added, 12 removed; …".
- **The task list.** On longer work Claude keeps a list of its steps (Claude Code's
  TaskCreate and TaskUpdate, or the older TodoWrite), and The Chat Place reads it from the
  transcript, for desktop app and terminal sessions as well as its own. Tools, Tasks
  (**Ctrl+Shift+J**) lists it; Turn Status (Ctrl+Shift+T) and Properties say how far along it is
  ("Task 3 of 7: Running the tests. 2 done.", or "Stopped at task 3 of 7: …" once Claude isn't
  working; Turn Status leaves out a list that's finished or from an earlier turn); and when the
  loaded chat marks a step done, it's
  announced ("Done: Run the tests. 4 of 7."), at the Full announcement level only, without
  cutting off anything being read. Claude Code leaves the task list out on its newer models
  unless asked, while the desktop app's sessions have it, so The Chat Place asks for it in its
  own sessions (`CLAUDE_CODE_ENABLE_TODO_TOOLS=1`, from Claude Code 2.1.233). Settings, "Let
  Claude keep a task list" (Alt+K) turns that off, from the next turn; it's on to start
  with. The list costs a little context each turn, and Claude decides when a task is worth a
  list, so short turns usually have none.
  Codex's task list appears in the same Tasks list, Turn Status and Properties while a chat
  runs here. Its latest reported steps are saved in The Chat Place's own data folder
  and restored when that owned chat is reopened. The list keeps its last
  reported states after a turn finishes, fails or is stopped, and remains available if a later
  message produces no task update. Codex task lists from earlier sessions or chats
  run elsewhere are not available. Proposed plan text is separate from this checklist.
  The "Let Claude keep a task list" setting applies only to Claude.

### Finding things

- **Find** (Ctrl+F, View, Find). In the session list it asks for some text and shows only
  sessions whose title, folder or "needs you" note contains it, within what the filter shows; the
  list's description says so ("matching \"build\", 3 of 139") and Escape shows them
  all again. A Find box that opens with the text you last looked for has it selected, so typing
  replaces it. In the messages it finds the next message containing the text, searching each
  message's whole text, not just what its row shows; F3 and Shift+F3 find the next and
  previous, going round from the other end when they reach one (and saying so).
- **Find in All Sessions** (Ctrl+Shift+S, View, Find in All Sessions) answers "which session did
  we talk about that in?". It asks for some text and searches the whole text of every message in
  every session the list shows (its filter, and any Ctrl+F text), in the background,
  ignoring case; tool calls and results count only in sessions with Show Tool Activity on. You
  hear "Searching 32 sessions" (and, in a long search, how far it's got every ten seconds;
  Ctrl+Shift+S again stops it), and then a list of the messages found, each read as the session,
  who wrote it, when, and the words around the match ("Build, Claude, yesterday 10:42: …the
  database migration ran…"), newest first within each session. The list is named Results, and
  its description, like the Searched box after it, says how many sessions were searched and how
  many couldn't be read (a transcript no longer on disk, say).
  Enter (or Go to Message) loads that session on that message. If you've moved on by the time
  it finishes (to another dialog, another place in the window, or another app), the list waits:
  you hear how many were found and "Press Ctrl+Shift+S to see them" (for ten minutes, until the
  list's filter changes or you start another search). With no match, you hear so and no list opens. It stops at 500 messages.
- **Favorites** (#312). **Ctrl+D** (Session, Favorite, or a session's or a message's menu) makes the
  message you're on in the messages, or the session you're on in the session list or Express (the
  loaded one from anywhere else), a favorite, and Ctrl+D again takes it back. You hear "Message
  added to favorites." or "Fix the build added to favorites." A favorite message's row starts with
  "Favorite", and a favorite session's says "favorite" after its title; the row you're on isn't
  read again when you mark it. Any session that can be opened can have favorites, read-only ones
  included, from every provider. Favorite sessions don't move in the list: to see
  only them, clear Not favorites under Favorites in Filter Sessions.
  **Favorite Messages** (Ctrl+B, Tools) lists the favorite messages of every session, the one
  marked last first, each read as how it starts, its session, who wrote it and when, with the whole
  message in a box below. Enter (or Go to Message) opens its session on that message, without
  bringing an archived or hidden one back to the list; Ctrl+C copies the message as it was written;
  Copy Code Block copies one of its code blocks (asking which, when it has several); and Delete
  removes it. A copy of the message is kept when it's marked, so it's still there to read and copy
  if its session is deleted: going to it then says the session is gone. When Claude Code has removed
  the transcript, going to it opens The Chat Place's kept copy, if there is one, and
  the question before a session is deleted says how many favorite messages stay. They're kept in
  `favorites.json` in The Chat Place's own folder, on this computer only; Back Up Now includes
  them, and Restore from Backup brings them back. Nothing is written to a provider's files.

### Desktop app, Cowork and terminal sessions

- **Open in Claude** (Ctrl+O) switches the desktop app to the session, for approving a permission
  prompt or answering a question card in a desktop app session.
- **Cowork sessions.** The desktop app's Cowork sessions are listed too, read-only, as desktop app
  sessions are. Each row says "Cowork session", and in place of a repo folder it names the folder
  you gave Cowork to work on, or says "no folder" if there isn't one. Checking only Cowork under
  Session type in Filter Sessions (Ctrl+Shift+V) lists only them, and Ctrl+F in the list finds them by "Cowork". Enter reads the
  conversation, and Open in Claude switches the desktop app to it. Whether the list can tell that
  a Cowork session is working (and so announce its finished turn) depends on the version of
  Claude Code the desktop app runs it with: older ones don't record it. They can't be continued
  here (see Limitations), so Continue Here isn't offered for them, and on the session menu it's
  unavailable. The desktop app's Chat conversations are kept on Anthropic's servers rather than on
  your PC, so they aren't listed.
- **Terminal sessions.** Sessions you started by typing `claude` in a terminal are listed too,
  read-only, as desktop app sessions are. Each row says "terminal session" and names the folder
  you started it in. Its title is the name you gave it with `/rename`, or else the one Claude Code
  gave it, or else the start of your first message. Checking only Terminal under Session type in
  Filter Sessions (Ctrl+Shift+V) lists only them, and Ctrl+F in the list finds them by "terminal". Enter reads the conversation.
  Claude often makes many tool calls in a terminal session: they're hidden unless you turn on Show
  Tool Activity (Ctrl+T), which also speaks each one as it happens, and Ctrl+T hides them again. The
  list shows one as working while Claude works in it, and as needing you while it waits on you in
  the terminal (a permission or a question), and both are announced. You reply to it in its
  terminal, or carry it on here with Continue Here; Open in Claude isn't offered, since the
  desktop app doesn't list it. Sessions run by scripts with `claude -p`, and those of the VS Code
  extension, aren't listed.
- **Claude sessions that aren't listed.** The Chat Place reads sessions from the computer it's
  running on. These are kept somewhere else, so they aren't listed, even when the desktop app shows
  them:
  - Ordinary Claude chats.
  - Code sessions that run in the cloud.
  - Sessions running on another computer that you reach through Remote Control, such as ones started
    there with `claude remote-control`.
- **Continue Here** (Ctrl+Shift+N, or the Continue Here button after the reply box's note) carries a desktop
  app or terminal session on in The Chat Place, as a copy: a new Chat Place session in the same
  folder, with the whole conversation so far in its messages, that you reply to here. You type its
  first message in the same dialog as New Session; the title starts as "<title> (continued)". The
  original session isn't changed, and what you do in the copy doesn't appear in it. For a
  Copilot chat, the copy's first message carries the conversation so far instead (see GitHub
  Copilot CLI chats).

### Starting a session and replying

- **New Session** (Ctrl+N) starts a session of The Chat Place's own: choose a folder, a title,
  the model (Alt+D), the effort (Alt+E), a permission mode (auto by default; accept edits, manual
  and plan are offered) and the first message. The models are Default (your Claude Code setting), Opus,
  Sonnet and Haiku, each the latest of its family. The model is kept with the session and
  passed to every turn. It's in the messages list's description, which a screen reader can read
  (the list is "Messages in Build"; its description, "idle, on Opus"). **Fable** is offered too when Claude Code is signed in to a Max or Ultra plan,
  whose limits include a Fable allowance (The Chat Place checks the plan at start-up and with
  Tools, Sign In, Claude Code). On Pro, or a plan it doesn't recognize, Fable isn't offered,
  because every Fable message would be charged to usage credits. Past the allowance, with usage
  credits turned on, Claude Code charges Fable turns to them without asking, so The Chat Place
  stops a Fable turn as soon as Claude Code says it's being charged to usage credits, and says
  so. The request that went past the allowance, and any already under way, may be charged.
  From then on, every time you send to a chat on Fable (Send, Steer, Ask Aside, or a new
  chat's first message), it asks **Use usage credits?**: Use Usage Credits (for that
  one turn), Change Model, or Cancel, which is the default. It never remembers the answer. A
  queued message, or an agent conversation's message, isn't sent on usage credits: it comes back
  with the reason. A chat on Fable isn't sent at all while Claude Code isn't signed in to a plan
  that includes it. A Fable you didn't choose is still stopped: if a turn would run on Fable anyway
  (Claude Code's own default, or a fallback), The Chat Place stops it before anything is sent
  and says why. **Change Model** (Chat, Chat Settings: Alt+C, N, M) changes a session's model from its
  next turn, and a running turn's too (below). **Effort** is Default (your Claude Code setting), Low, Medium, High, Extra high or
  Max, passed to every turn as Claude Code's `--effort`; models that don't support effort levels
  ignore it. **Change Effort** (Alt+C, N, E) and **Change Permission Mode**
  (Ctrl+Shift+O, or Alt+C, N, P), also in Chat, Chat Settings, change them from the next turn: the list starts on the current choice, marked
  "(now)", and you hear, for example, "Permission mode for Build: plan, from its next turn." While
  a turn runs, Change Model and Change Permission Mode change it too (Claude Code's `set_model` and
  `set_permission_mode` control requests), and you hear "…, now and for later turns."; if Claude
  Code refuses, or doesn't answer within 10 seconds, the turn carries on as it started and you hear
  "from its next turn" as before. A live model change never goes to a model that resolves to
  Fable. Change Effort always waits for the next turn. When Claude itself changes the mode (it
  enters plan mode, or a plan is approved), the chat keeps that mode for later turns, and
  approving a plan Claude entered by itself starts on the mode the chat had before. The session's heading says its model, and its
  effort and mode when they aren't the defaults ("on Opus at high effort, plan mode"). For desktop app and terminal sessions these are set
  in Claude or the terminal, and the items say so. If that first message never reaches Claude (Claude Code not signed in, say), it goes
  back into the reply box and Send starts the session again.
- **Which version each model is.** New Session asks Claude Code for its model list in the
  background, which sends nothing and costs nothing. Opus, Sonnet, Haiku and Fable are family
  names, each always the newest model of its family, so once it has the list each says which model
  it is currently ("Opus (currently Opus 5.5)"); a chat on Opus moves to the next Opus when Claude
  Code does. Codex's and Copilot's lists are exact models, so theirs have no "currently". Effort
  offers only the levels the chosen model
  takes; a model with no effort setting says "Not offered for this model". Choosing another model
  keeps the level if the new model takes it; otherwise Effort goes back to Default, says so ("Effort
  changed to …"), and stays on Default if you then return to a model that takes your earlier
  level. If Claude Code can't
  be asked, the choices are as above. An API-credits chat's list is asked for with its API key.
- **About models** (Alt+L, after Model in New Session, Continue Here and Codex's and Copilot's
  versions of them) lists the chosen provider's models, with what each is for, its version, the
  effort levels it takes and, on API credits, its price. Arrow through the list; the details
  are in a read-only box below it. **Use selected model** chooses the model you're on;
  **Close** or Escape leaves Model as it was. For Claude the list also has Claude Code's older,
  pinned versions (Opus 4.8, say), which stay the same when newer ones come out; choosing one adds
  it to Model. Fable's pinned versions follow the same plan rule as Fable. **Refresh model list**
  asks again without sending anything: Claude Code, a fresh Codex connection, or the models
  Copilot offered your latest Copilot chat (Copilot lists its models only when a chat starts).
  List status says where the list came from and when. A failed refresh keeps the list there
  was; if the model you chose is no longer offered, Start asks you to choose another.
- **Where a new session works.** The Folder box starts at the folder used most recently,
  and its list (Up and Down Arrow on Windows, or open it with Alt+Down Arrow) is every folder
  your sessions have used, The Chat Place's and the desktop app's, newest first: a worktree
  counts as its repository, and Cowork sessions and folders that no longer exist are left out
  (if checking takes more than a moment, as for a network drive that's gone, the list is offered
  unchecked). Delete (Fn+Delete on a Mac) on a folder from the list, with the list open
  or not, takes it off the list, and the next folder takes its place; a folder you've taken off
  comes back once a session works in it again. Delete still edits a folder you're typing.
  Settings (Ctrl+Comma) sets how many recent folders the list offers (20 at first; 0 for none)
  and has Clear Recent Folders (Alt+E), which asks first and then takes them all off. Just below,
  it sets how many Claude chats can stay open at once for checks Claude sets for later or to stay
  online for Remote Control (3 at first, up to 20; 0 for none; #749, #118), and how many hours a
  Remote Control chat stays online after each turn (3 at first; #118), on the same row.
  Browse (Alt+B) still opens a folder dialog. **From GitHub** (Alt+G) lists your
  repositories, your organizations' and those you're a collaborator on, up to 500, the ones
  pushed to last first (through the GitHub CLI's own sign-in; The Chat Place keeps no token),
  and says how many there are, or in the list why it couldn't get them. Type to filter, or type
  owner/name or a GitHub address for exactly that repository; Enter uses it. A repository
  already in your GitHub folder (checked by its origin) is used as it is; otherwise
  `gh repo clone` clones it in the background into a temporary folder beside it, renamed only
  when the clone has worked. Cancel ends gh and the git it started, and removes only that
  temporary folder; a folder of the repository's name that isn't the repository is never
  touched. Clones go into the GitHub folder (in your home folder or in Documents), made if
  there isn't one. **Work in** (Alt+I) is The folder as it is (naming its branch) or A new
  worktree, which a folder outside a git repository can't have (choosing it says so). **Branch**
  (Alt+R) lists every branch: first the local branches no worktree has checked out, then those
  only a remote has, such as "release/next (on origin)" (the new branch tracks it), then those
  checked out somewhere, saying so. Choosing A new worktree first fetches each remote quietly
  in the background (`git fetch --prune`, once per folder each time New Session opens), so the
  list has branches pushed since and drops deleted ones. The list is changed only if something
  did, keeping the item you're on (or waiting while its list is open). A remote that can't be
  fetched is named, and its branches are as of the last fetch; a remote branch you'd chosen that
  the fetch found deleted is said, as it would now be a new branch. Start waits for the fetch,
  saying so (#622). Choose one, or type any branch's name, or a new name. For a new name,
  **Start from** (Alt+A) is the remote's default branch, fetched first (the default, as Claude
  Code's worktrees; a Claude chat follows Claude Code's `worktree.baseRef` when it's `head`), or
  what the folder has checked out. With no remote, or a failed fetch, it starts from the folder's
  branch and says so, and the new branch never tracks main. Once made, you hear what was made and
  from where (#561). Start makes the worktree in the background with `git worktree
  add`, in `<repo>/.claude/worktrees/<branch>` where Claude Code and the desktop app put theirs
  (beside them even when the folder is a worktree itself), and starts the session in the same
  folder inside it as the one chosen. If git doesn't already ignore `.claude/worktrees/`, it's
  added to the repository's own `.git/info/exclude` (never shared), so worktrees don't show as
  new files. The worktree is left in place afterwards. Continue Here keeps its session's own
  folder, so it has none of these. git and gh are run with no shell and never prompt; branch and
  repository names are checked before either sees them. On a Mac without Apple's Command Line
  Tools, `/usr/bin/git` isn't used, since running it asks to install them.
- **Chat Options** (Alt+H in New Session and Continue Here, for Claude and Codex; Chat, Chat
  Settings, Chat Options (Alt+C, N, O) for a chat started here; Codex's is under **Codex chats** below) chooses, for Claude, what every turn in the chat also gets: an agent to
  **Run as agent** (None, or one of the agents Claude Code knows for the folder, such as your
  code-reviewer, listed by name; under it, **Agent description** (Alt+P) is a read-only box with
  the chosen agent's whole description, to read by line), **Instructions for this chat**
  (added to Claude's own; Enter starts a new line; up to 8,000 characters, and OK says if they're
  longer), an **Output style** (your setting, or one of the styles Claude Code offers, yours
  included), and **More folders** Claude may work in (Add Folder, Remove, or Delete in the list;
  a folder, not a whole drive). An agent with a model of its own uses that model whatever the
  chat's is, and the Run as agent list says so ("code-reviewer (uses its own model, opus)"); the chat's
  heading still names the chat's model. OK refuses, and says why, an agent whose own model can
  bill usage credits (a 1M context model, or Fable unless the chat is on Fable too). The agents
  and styles are Claude Code's own for the folder, asked for in the background each time the
  dialog opens (no turn, no cost); the ones last known show until the answer comes, and you hear
  if they changed. They're kept with the chat and
  passed to every turn (`--agent`, `--append-system-prompt`, an output style through
  `--settings`, and `--add-dir`). More folders show in Chat Permissions, as "Work in the folder
  …", where you can take one back. In New Session the button is followed by what's chosen;
  after OK you hear it ("Chat options: agent code-reviewer, instructions."). Chat, Chat Settings,
  Chat Options changes them from the chat's next turn, and you hear what changed ("Build: agent
  code-reviewer, from its next turn."). Claude Code keeps the system prompt it made for a
  chat's first message, so once a chat's options change, The Chat Place has every later turn
  make it afresh (`--system-prompt-snapshot off`); a turn that's running carries on as it
  started. The heading says the agent when its name is short ("as code-reviewer"), and
  Properties lists all three.
- **Ask Aside** (Ctrl+Shift+Y, Chat, Ask Aside, or Ask Aside on a session's menu) asks Claude a
  quick question about the selected (or loaded) Claude chat, like Claude Code's `/btw`, without
  the question or its answer joining the chat. It works for chats started here, desktop app
  chats and terminal chats, even while a turn is running (it answers from what the chat holds so
  far), but not Cowork chats or kept copies. Type in **Your question** (Enter starts a new line)
  and press Ctrl+Enter or **Ask**; you hear "Asking Claude." The answer appears in the
  **Answer** box (Alt+W), read by line, in words without markdown marks (a code block says what
  it is, with its code on the lines after), focus moves there, and it's read out in the words a reply's
  announcement uses, by your announcement level: no list dashes or markdown marks, and when the
  whole answer is read a code block says what it is. With only the first sentence read, a code
  block is "Code block omitted". Ask again as often as you like: **Questions and answers** (Alt+N)
  lists each one, newest last; arrowing shows each in the Answer box and Enter goes there. Each
  new question is sent with the newest 20 earlier answers, a long one shortened, so follow-ups
  work, and a chat's newest 50 questions stay listed until you quit the app (in memory only) or
  choose **Clear List** (Alt+R).
  **Copy Answer** (Alt+C) copies the selected answer as it was written. While Claude is answering, Ask becomes
  **Stop**, and Escape stops it; otherwise Escape closes. Claude answers in a copy of the
  conversation that is never saved, with the same model as the chat, and can read files in its
  folder and the chat's More folders (Read, Grep and Glob only; no commands, skills, edits, hooks
  or connected tools, so a question starting with a slash is just a question), so nothing in the
  chat or its folders changes. Each question uses your Claude plan, as a message does.
  Ask Aside also works for local Codex chats, including chats started elsewhere; see
  **Codex chats** below for its temporary copy and restrictions.
- **Reply box:** for The Chat Place's own sessions, type and press Ctrl+Enter (or Send). You stay in
  the reply box. While a turn is running, Ctrl+Alt+Enter steers instead (see
  [Steering a running turn](#steering-a-running-turn)). For a desktop app or terminal session the same place holds a read-only note
  saying where you reply, with Open in Claude and Continue Here as they apply. In such a chat,
  Alt+Y (from anywhere in the window) and Ctrl+Enter (from its messages or that note) say it
  has no reply box, and that Ctrl+3 goes to the note; your focus stays where it is.
- **Commands and skills** (Ctrl+/, the Commands button after Stop, or Chat, Insert Command
  or Skill), in The Chat Place's own Claude and Codex sessions (not yet for Copilot chats). Claude offers a searchable list of your skills and custom commands, then Claude Code's own
  (/compact, /context, /code-review and the rest), each with its description and what it
  takes. Type to filter by name or description, Down to the list, Enter to choose: it goes
  at the start of the reply box ("/compact "), replacing a command already there and keeping
  what you typed, ready to finish and send. The list is Claude Code's own for the session's
  folder, asked for in the background when the session loads (no turn, no cost) and kept
  current by each turn. If it isn't there yet, you hear "Commands are ready" when it is; the list
  never opens by itself.
- **Prompts** (Ctrl+Shift+P, Chat, Prompts): a library of messages you send often, each with a
  name. The dialog lists them by name, with the selected one's text below to read (Alt+X). **Use**
  (or Enter on a prompt) closes it and puts the prompt in the reply box of the loaded Chat Place
  session: in place of an empty reply, or at the cursor in what you've typed (replacing any text
  you've selected), ready to change and send. **New** and **Edit** ask for a name and the text (Enter starts a new line in the text;
  Ctrl+Enter saves), **Delete** (or Delete on a prompt) asks first, and **Move Up** and **Move
  Down** put them in the order you want. Each change is saved at once and spoken ("Prompt saved:
  Review", "Prompt deleted: Review"); Close or Escape closes. To save something as you send it,
  press **Ctrl+Shift+Enter** in the reply box (Chat, Send and Save as Prompt): it asks for a name,
  starting with the message's first few words, saves the prompt and then sends the message as
  Ctrl+Enter does. Escape at the name does neither, and leaves your message in the reply box.
  Prompts are kept in `%APPDATA%\TheChatPlace\prompts.json` (on a Mac,
  `~/Library/Application Support/TheChatPlace/prompts.json`). The Chat Place doesn't read Claude
  Code's own history of what you've typed.
- **Console output you paste** (Ctrl+V) into the reply box or New Session's First message goes in
  as a code block, with the console's padding spaces trimmed, for every provider: output with a
  prompt such as `PS C:\work>`, a PowerShell or Python error, or lines padded as a console window
  copies them. You hear "Pasted console output as a code block"; delete the two lines of
  backticks around it to send it as plain text. Other text pastes as it is.
- **Attachments**, in The Chat Place's own Claude and Codex sessions: **Attach Files** (Alt+I, after Commands;
  Ctrl+Shift+F) adds files and images to your next message, and **Ctrl+V** in the reply box
  attaches a picture on the clipboard, such as a screenshot from Win+Shift+S. They're listed
  under the reply box in the Attachments list, one file a row; Delete there removes one.
  Images go to the provider as images, so it can describe what's on screen; other files are named
  in the message for it to read. For Claude, this uses `@"path"`. A message can be
  just attachments. Each session keeps its own until they're sent. A Codex message, sent or
  steered, that's refused before it went gives back your text, its attachments and its skills;
  if Codex may have had it, the message comes back as it was sent, naming its files, without
  attaching them again, so they aren't sent twice. Pasted pictures are saved
  in `%APPDATA%\TheChatPlace\pasted images` (on a Mac,
  `~/Library/Application Support/TheChatPlace/pasted images`).

### Chats on API credits

Claude chats can use an Anthropic API key and Codex chats can use an OpenAI API key
instead of the corresponding subscription. Nothing changes until you add a key and choose
API credits for a new chat. The subscription is still the default. Copilot chats cannot use
API credits.

- **Codex on OpenAI credits.** In **Tools, API Keys**, choose **Codex (OpenAI)** under
  **Provider** (Alt+P). Add your OpenAI key, starting with `sk-`, in the masked key box.
  **Test Key** sends a tiny request and counts its estimated cost. Each provider has its own
  key, limits, total, **Reset Total** and **Release Held**. Both start at $20 overall and
  about $2 per message until you change them. Save limits before switching
  providers, or answer the unsaved-changes question. Release Held warns that spending may
  be left uncounted and never releases money reserved by running messages.
- **Choose Codex, then API credits** under **Charge to** in New Session. Priced models are
  gpt-5-nano, gpt-5.4-nano, gpt-5.4-mini, gpt-5.4, gpt-5.5, gpt-5.6-sol,
  gpt-5.6-terra, gpt-5.6-luna, gpt-6-astra, gpt-6-sol, gpt-6-luna and gpt-6.1-sol.
  Other models advertised by Codex's API-key home say **price unknown** in the model list.
  Model availability still depends on your OpenAI account. Ultra effort is not offered on API credits.
- **Codex costs assume OpenAI's standard pricing.** If your OpenAI project is set to use Priority processing, Codex chats cost more than The Chat Place estimates.
- **Prices are estimates**, from token counts and the table checked November 19, 2026.
  Cache writes are counted where reported; reasoning is included
  in output. Long-context models use conservative surcharge rates (twice input and cache,
  one and a half times output), because cumulative counters cannot prove the request's band.
  Each model uses its own maximum input and output limits. GPT-5.6 Sol's promotional price
  expires conservatively at 10:00 UTC on November 29, 2026; after that it says price unknown
  unless the table is updated. OpenAI's billing page is authoritative. Priced limits are approximate and can be exceeded
  by one request.
- **Before sending with price unknown**, a required question explains that your OpenAI key
  will be charged and dollar limits cannot stop a message. Cancel is the default; Enter or
  Escape on the warning keeps your message. Tab reaches Cancel, then Send on API credits.
  The question returns after changing the model or restarting the app. It is required even if
  the optional first-message question is turned off. Every paid send is still announced.
- **After an unpriced reply**, you hear the chat's name, then **used 12,400 tokens, cost
  unknown**, for example. Tokens count input plus output, including reasoning; cached input
  is part of input. These notices remain spoken with the cost setting off.
- **Unpriced messages keep an allowance** against your overall limit: normally $2 per
  message, or what remains of that overall allowance. This can block later sends; it cannot
  cap what a message costs. Send Now (Ctrl+Enter) holds another allowance for a steer.
  Usage and Context (Ctrl+Shift+U), Properties (Alt+Enter), the
  status bar and API Keys identify unpriced usage. Unknown-only spending says **cost unknown**;
  mixed spending says **priced spending $X, plus unpriced usage**. The status bar gives a short
  total; Usage and Context gives input, cached-input, cache-write and output tokens. Token records survive
  restarting, Reset Total and Release Held; Reset starts a new overall usage total while Properties keeps chat history.
- **Stop in an OpenAI chat** counts reported usage and, when possible, an estimated maximum
  for one interrupted request: **estimated, at most**. For gpt-5-nano that request ceiling is
  about six and a half cents. With price unknown, Stop says cost unknown and keeps the
  allowance; it cannot give a cost ceiling. Missing or inconsistent usage and stream failures can leave credit held;
  Release Held is available after the message is no longer running. It gives the allowance
  back; the actual cost is unknown and may be more than the allowance. You can send again after
  Stop or replace a refused key and continue. A refused request releases its unused hold.
- **When a price expires during a turn**, it continues with cost unknown and its allowance
  held. Only later tokens enter unpriced usage. Queued messages come back unsent with a
  confirmation reason. A reply notice says the price expired and counts only its unpriced
  tokens. Incomplete reply counts say **at least** or **tokens not reported**.
- **OpenAI chat isolation.** Codex runs in an app-owned home, separate from your ChatGPT
  sign-in. Each process receives the protected key through stdin with ephemeral sign-in;
  the app-owned home is excluded from backups. No key is put in tools' environments or on
  command lines. Process and thread checks pin OpenAI's address; a conflicting provider is
  refused. Hosted search, connected services, automatic approval review, subagents,
  compaction, goals, Ask Aside and copies cut at an earlier turn are unavailable on OpenAI
  credits. Human approvals and full-history copies within the API backend remain available.
  Continue Here or Continue on API Credits from a subscription chat makes a new API chat
  that waits for your first Send. The text copy is a hidden prefix to your message; cancelling
  Send keeps only your message in the reply box. Billing never changes on the
  original chat. Agent conversations remain on subscriptions.

The following details describe Claude API chats; the shared send notice, first-message
question, cost setting and API-credit labels also apply to Codex:

- **Add a Claude key** with Tools, API Keys (Alt+T, P). It opens on **Provider**, whose choices
  say whether each has a key ("Claude (Anthropic), key added", "Codex (OpenAI), no key"); the
  rest of the dialog is about the one chosen. With Provider on Claude (Anthropic), its Key status box
  says "Claude: No key", or "Claude: key ending in 7Q2x, added November 16"; it never shows the
  key. Paste the key (it starts with
  `sk-ant-`) into Claude API key (Alt+K) and choose Add Key; the box is cleared once it's saved.
  The key is kept by the system: protected with your Windows sign-in on Windows, in the
  Keychain on a Mac, and with `secret-tool` on Linux. It's never in a backup, a bug report, a
  log or a command line. Like any saved password, a program running as you can read it from
  there. **Test Key** (Alt+T) sends one tiny request on Haiku and says "Your key
  works. That test cost less than a cent.", or why it didn't. **Replace Key** puts in another,
  and **Remove Key** (Alt+M) forgets it after asking. On a Mac, the first message on API
  credits may bring up a keychain question for "security" (the command that hands Claude Code
  the key): choose **Always Allow**, or it asks again each time.
- **Claude spending limits**, in the same dialog: "Stop API chats once The Chat Place has spent $"
  (Alt+S, $20 at first) and "Stop any one message at about $" (Alt+O, $2 at first). The Total
  box right after them says what's been spent since the last reset, what's held for messages
  still running, and what's left. **Save Limits** (Alt+V) keeps them; closing with changes not
  saved asks first. **Reset Total** (Alt+E) starts counting again from nothing, after asking.
  **Release Held** (Alt+H) is on only when something is held for messages that are no longer
  running (left by an earlier run, a crash, or a message you stopped before Claude Code said
  what it cost): after asking, it lets that go, since those messages may have spent up to that
  much, and leaves what was spent counted. The Chat
  Place counts only its own spending: your Anthropic account may have less left if other apps
  use the same key, and a limit can be passed by one request. **Billing Page** (Alt+B) opens
  your account's billing page at console.anthropic.com.
- **Choose it for a chat.** Once a key is added, New Session and Continue Here have **Charge
  to**: Claude subscription (chosen at first) or API credits. How a chat is charged is fixed
  when it's made. To carry on a chat of your own on API credits, use **Chat, Continue on API
  Credits** (Alt+C, E): after asking (Cancel is the default), it makes a new chat that carries
  on from it, named as Continue Here names a copy ("Notes (continued)"), and leaves the first as
  it was. That new chat's first message sends the whole conversation again, so it costs more
  than later ones. **Chat, Continue on Subscription** (Alt+C, U) is the way back, for a Claude
  chat on API credits: a new chat on your subscription that carries on from it, made the same way
  (#707). Retry from Here and Branch from Here in a chat on API credits make chats on
  API credits too. Agent conversations stay on the subscription for now: a chat on API credits
  can't join one, from New Agent Conversation or Send Reply to Another Chat.
- **What's different.** Fable is offered in New Session and Change Model for chats on API
  credits, charged at its own price. Claude.ai connectors aren't available on API credits
  (Claude Code's rule); your own MCP servers still work. Remote Control isn't available in
  chats on API credits either; Session, Remote Control says so. Your plan's usage limits don't apply.
- **Always knowing.** The chat's row in the session list says "Claude API credits" (or "OpenAI
  API credits" for Codex) in its Charged to column, and its Cost column says what it has spent.
  Each reply in it ends with what that reply cost, in the words that were said: "Cost: 19
  cents", "Cost: an estimated 3 cents" for Codex, or "Cost: unknown, 12,400 tokens" for a model
  with no known price. It's at the end of the reply's line in the messages list (or the start,
  with View, Message List Columns) and the last line
  of the full message (Enter) and its formatted page, whether or not Settings has the cost said.
  It's kept with the chat in The Chat Place's own store (the newest 500 replies), never in Claude
  Code's or Codex's files, so it survives a restart (#692). Copy leaves out the cost line;
  Export keeps it. The window's title, the heading and the
  messages list's description say so too, and the reply box is named "Your message, API credits".
  While it's loaded, the status bar shows "API credits: this chat $0.42, The Chat Place $12.30
  of $20" for a Claude chat. In a Codex chat it shows The Chat Place's estimated priced
  total and any unpriced token count. Usage and Context (Ctrl+Shift+U) has the chat's
  figure and what's held. The status bar part is a button: reach it with F6 (or Ctrl+9) and the arrows, and Enter opens
  Tools, API Keys. Every message
  you send in it, Ask Aside, queued messages, steering and Send Now included, is said to have
  gone on API credits once Claude Code has it, always, even when announcements are off. When
  you send, the status bar says "Sending on API credits…" at once, and what's read back a
  moment later says it: "Sent on API credits to Paid chat: Add the totals." Otherwise it's
  "Sent on API credits to Paid chat." If another announcement cuts in over it, it's said once
  more after that, in the short form, unless Paid chat has said something of its own first
  (its reply with what it cost, that it needs you, or how its turn ended). Repeat Last
  Announcement doesn't bring it back. The first message in each
  such chat each time The Chat Place starts asks "Send on API credits?" first: Enter sends,
  Escape keeps the message in the reply box. If that message isn't sent after all, the next one
  asks again. When Claude replies you hear what the reply cost: "Paid chat replied, 6 cents."
  (or "less than a cent", or "at no cost"). A message you stop, one that fails after it was
  sent, an answer that leaves work running in the background, a slash command that cost
  something, and an Ask Aside answer say what they cost too; "at least 6 cents" means Claude
  Code didn't say what the last part cost, and "cost not known" that it isn't known at all
  (the cost is still counted toward your limits).
  Settings (Ctrl+Comma) has the question and the cost on its **API Credits** tab: "Ask before the
  first API-credit message in each chat" (Alt+B) and "Give the cost of each API-credit reply"
  (Alt+V), both on at first. The cost is said even when announcements are off, unless you turn
  that setting off.
- **Before anything is sent** The Chat Place checks with Claude Code that the message will be
  charged to your key at Anthropic, and to nothing else; if not, or if there's no key, the
  spending limit is reached or the total is damaged, the message isn't sent, stays in the reply
  box, and you hear why, before any "Send on API credits?". The key only ever goes to
  Anthropic's API (`https://api.anthropic.com`), even if a settings file of yours or a
  project's points Claude Code somewhere else. A chat on the subscription is checked the same
  way the other round: it never uses a key, or any sign-in but your Claude subscription's. A
  message that reaches its per-message limit stops, says so and what it cost. One that runs out
  of what's left of the overall limit stops at that instead, and says it was the overall limit,
  and, if other chats' messages were holding some of it, that you can send again once they
  finish. Once the overall limit is reached, nothing more is sent on API credits until you raise
  it or reset the total. One refused for no
  credit says that plainly, and a key Anthropic refuses is said within seconds, with the message
  back in the reply box, rather than after minutes of Claude Code trying again.
- **Older releases.** Chats on API credits are kept in a file of their own, which releases of
  The Chat Place from before API credits don't read: they don't list those chats at all, rather
  than run them on your subscription.
- **Usage and Properties.** In a chat on API credits, Tools, Usage and Context (Ctrl+Shift+U)
  has an API credits section at the end: today, the last 7 days, since the total was reset,
  what's held, what's left of the limit, and spending by model and by chat. A chat that also
  spent before the reset has both amounts: "API credits in Fix the build: $3.07 since the total
  was reset, $4.78 in all". The session list, the status bar and Properties give a chat's cost
  in all, which Reset Total doesn't change. In a chat on your
  subscription, API credits are one line (what's spent and what's left) just before your plan's
  limits, so the last line is still a plan limit. Properties (Alt+Enter) on a chat says "Charged to: API
  credits" or "Claude subscription", and for API credits what the chat has spent. Every cost
  The Chat Place shows is an estimate and this copy's own count: a Claude cost is what Claude Code
  reports for each message, and a Codex cost is worked out from OpenAI's prices and the usage
  Codex reports. Price changes, discounts, taxes and usage that couldn't be counted can make the
  real charge differ; the Claude Console's and the OpenAI dashboard's usage and billing pages are
  the final word. These totals
  count only what this copy of The Chat Place spends. The Claude Console and the OpenAI dashboard show
  everything charged to your account, including other apps using the same key, so theirs can
  be higher. To see The Chat Place's spending there too, make a key just for it: both let you
  create several keys and show spending for each.

### Topics: many questions in one chat

A chat can hold several **topics**. You see all of them, one after another, but only the one you're
writing in is sent to Claude. Use it for a chat you keep coming back to with separate questions, such as
one for support mail: the chat keeps its folder, its settings and its history, and an earlier
question doesn't fill the context or get into the next answer.

Topics work in Claude chats started in The Chat Place, on your subscription or on API credits.
Codex and Copilot chats don't have them yet.

- **Chat, Topics, New Topic** (Ctrl+Shift+M) asks for the topic's name, with "Topic 2" (or the next
  number) offered: type over it, or press Enter to have the topic named from your first message.
  Escape changes nothing. Then you're in the reply box, which is called "Your message to new topic
  2: Billing", and your next message starts the topic. Until you send it, the topic isn't in the
  chat. Anything you had typed or attached is still there. The model, effort, permission mode, Chat
  Options and what you allowed with Allow for This Chat stay as they were.
- Changed your mind? Press Escape in the empty reply box, and you hear "Topic 2 wasn't started." If
  you've written something, it's kept, still for that topic, for when you come back to the chat.
- It isn't available while Claude is working in the chat, before the current topic has a message,
  or while the chat is in an agent conversation. A chat that's only staying online for Remote
  Control goes offline when you send to another topic.
- It also works in a chat that has become read-only because Claude Code cleaned up its original.
  The new topic starts from nothing, so the chat can go on.
- Each topic starts with a row of its own in the messages, its title, such as "Topic 3: New mail
  sound. Started November 27." **Rename Topic** gives the one you're in another name. A topic keeps
  its number, whatever happens to the others.
- **To send to an earlier topic**, go to its title and press Tab, as you'd go from a chat in the
  session list to its reply box. The reply box says which topic it's for: "Your message to topic 1:
  Where is the log?" Going to the reply box any other way from a title does the same (Ctrl+3, F6,
  Alt+Y, a click), and **Reply in This Topic**, in the Topics menu, works from any message in the
  topic. Claude gets that topic's messages and yours, and none of the other topics'.
- Once you send, that topic moves to the end of the messages, with its number, as a chat moves in
  the session list when something happens in it. So the newest message is always the last one.
- From a message, Tab goes to the reply box and changes nothing about where your message goes: the
  current topic, the last one in the list, or the one you chose until you send, choose another or
  leave the chat. The messages' description says which, such as "topic 3" or "your message goes to
  topic 1".
- Claude Code deletes old transcripts after a while. When it no longer has a topic, you can still
  read it here, but nothing more can be sent to it, and you hear so when you press Tab on its title.
  In a new topic, Claude can look it up if you ask.
- **Next Topic** (F8) and **Previous Topic** (Shift+F8) move by topic. From a message, Shift+F8 goes
  to the start of its topic first, then to the topic before. **Go to Topic** lists them,
  on the one you're in, and Enter goes to the title of the one you choose.
- With sounds on, arrowing through the messages plays a sound as you move into another topic, reach
  the top of the one you're in, or land on its last message.
- **Delete Topic** (Shift+Delete on its title, or in the Topics menu) deletes the one you're in, for
  good, after a question that names it. The other topics and the chat stay, with what the chat has
  spent, and favorites from it stay in Favorite Messages. If it was the current one, your next
  message goes to the last topic that's left. A chat's only topic can't be deleted: delete the chat.
- Claude can look back when you ask it to, for example "like the reply we wrote last week". It
  searches the chat's other topics with The Chat Place's session tools.
- **Usage and Context** (Ctrl+Shift+U) names the topic it's about: the one you're in, from the
  messages, or the one your message goes to. Each topic has a context of its own. A new one doesn't
  start at nothing, as Claude Code sends its own instructions and tools with every chat.
- **Find** (Ctrl+F), Find in All Sessions, Export Session and Properties cover every topic.
  **Export Topic** saves only the one you're in. The task list, subagents, putting files back,
  Continue on API Credits and Continue on Subscription are for the current topic only. What a chat
  on API credits has spent covers every topic.
- A message in any topic can be a favorite (Ctrl+D), and stays one.
- Deleting the chat permanently deletes every topic. An older version of The Chat Place shows only
  the current topic, outside the chat's groups. All of it is back when you return to this version.

### Going back: Retry from Here and Branch from Here

In a Claude chat, you can go back to an earlier message and try again from there. The chat you
went back from is always kept as it was, in the list.

- **Retry from Here** (Ctrl+Shift+Z; on a Mac, Cmd+Shift+Z in the messages list, as elsewhere it's Redo; Chat, Retry from Here, or Retry from Here on a message's menu)
  works on one of your own messages: select it in the messages list first. **What goes back**
  (Alt+W) asks what to take back:
  - **Conversation and files**,
  - **Conversation only**, chosen to begin with, as it changes no files,
  - **Files only**. The button then reads **Put Files Back** instead of **Retry**, as no new chat
    is made.

  **What happens** (Alt+H) says what the choice will do, naming the files. Enter in that box
  only says where to go, so nothing starts by accident: Tab to Retry (or Put Files Back) and press
  Enter to go ahead, or press Escape to change nothing.

  Going back in the conversation makes a new chat of your own, "<title> (retry)", in the
  same folder. Its conversation is the original's up to just before your message, and your
  message is in its reply box to change and send. Until you send it, the messages list has a
  message that begins "No messages yet. This chat is a new copy of <title>, up to the point you
  chose." Retrying from your first message instead shows "This chat goes back to before your
  first message in <title>, so it starts with no history." It starts on the original's model,
  effort and permission mode, Chat Options (run as agent, instructions, output style and more folders)
  and connected tools turned off, with no commands allowed for the chat yet. This works for any Claude
  chat on this computer, including desktop app and terminal sessions, since the original isn't
  changed.

  Going back in the files puts every file Claude changed with its edit tools anywhere in the
  chat, not only since your message, back to the last version Claude Code saved before that
  message, which is usually Claude's own. It isn't how the file looked at that moment: anything
  you edited by hand since Claude last changed the file is lost, even edits from before this
  message, and it can't be undone. Files Claude created since your message are removed, and files
  Claude never touched stay as they are. You hear "Files in Fixes restored to the versions saved
  before your message …: 2 files", or why they couldn't be; if it fails or takes too
  long, some files may already have gone back, so check them before carrying on. Changes made by
  commands Claude ran (a build, a script) aren't put back, and nor are files only a subagent
  changed: Claude Code doesn't restore those, and What Happens names them. A subagent's changes
  in a file Claude changed too do go back. It works only in Claude chats started here, and only for messages sent with this
  version or later, which keep the copies it needs; for other chats and older messages the
  choice says "(unavailable)", and What Happens says why: "The Chat Place has no saved copies of
  your files from before this message, so they can't be put back. Copies are kept only for
  messages sent in The Chat Place from 0.5 on." For a desktop app or terminal session it says
  "Files can be put back only for chats started in The Chat Place. Conversation only makes a new
  chat of your own from it." If Claude Code refuses, you hear "Claude Code couldn't restore the
  files: it didn't save copies of the files for this chat." (or "for that message"). It isn't available while Claude is
  working in the chat, or while another chat of yours is working or waiting on you in the same
  folder. Until the files are back, nothing in that folder sends: not this chat, and not New
  Session or Continue Here.
- **Branch from Here** (Alt+C, F; or Branch from Here on a message's menu) works on any of your
  messages or Claude's replies: a new chat, "<title> (branch)", whose conversation ends with
  that message, opened with an empty reply box, to try another way from there. It changes no
  files.

Codex supports conversation-only Retry and earlier-turn Branch too: see **Codex chats** below.
Copilot chats don't have these yet.

### Permissions and questions

- **Claude asks, you answer.** In The Chat Place's own sessions, when Claude needs permission
  for something the permission mode doesn't allow, asks you a question, or has a plan for you
  to approve, the turn waits for you. It's announced ("Build needs you. Claude wants to run
  git push. Ctrl+Shift+A answers."), and the session shows as needing you in the list.
  **Ctrl+Shift+A** opens the answer:
  - **Permission:** the whole request (the command, or the file and what would change) to
    read by line, then **Allow**, **Allow for This Chat** (shown when Claude Code suggests
    something to keep; what it keeps is read after its name, such as "don't ask again in this chat
    for Bash(git push:*)"), or **Deny**, which is the default button and can carry a reason Claude
    reads. For a command that writes, such as `mkdir`, Claude Code also suggests the folder it
    works in, and Allow for This Chat keeps both, as it says ("…, and let Claude work
    in the folder …"); without both, Claude Code would ask again next turn. A kept folder is
    given to every later turn as an extra working folder, so Claude can use it as it uses the
    chat's own folder, with any tool. The Chat Place never keeps a whole drive or share. When
    Claude Code suggests no rule, only a switch to accepting edits, Allow for This Chat switches
    the chat's mode instead.
  - **Questions:** a read-only Question box first, where focus starts, with what the chat wrote
    just before asking and each question in full; then each question as a group of options
    with their descriptions, with Other and a box to type your own answer; a Preview box when
    an option has a preview, showing the one for the option you're on (#415); Send Answers, or
    Don't Answer. A question with one answer is a single Tab stop, on its chosen option, or its
    first while none is chosen. A question that takes several answers has check boxes, and you
    can leave them all unchecked: the chat is told "None of these" (#943). If you haven't been to
    its check boxes, Send Answers says nothing is checked and which question it is; Send Answers
    again sends it. A question with one
    answer needs a choice: Send Answers without one says so, and OK takes you to that
    question's line in the Question box, with nothing chosen for you; Tab goes to its options
    (#946). If you choose or check Other and type nothing, you're asked to type
    your answer before anything is sent. Your own answer can have several lines: Enter starts a new
    line and Ctrl+Enter sends the answers, as in the reply box. A secret answer is a one-line
    box, where Enter sends and Shift+Enter does nothing but beep: Shift+Enter never sends an
    answer.
  - **Plan:** the plan to read (Read Formatted shows it as a page, by heading), then **Approve**, choosing the mode to carry on in (accept
    edits, auto or manual); **Approve, Don't Start** (Alt+D, #738), when the plan is right but
    you'll build it another day: Claude stays in plan mode, makes no changes and stops; or
    **Keep Planning** with what to change, which is the default. The Note box goes with Keep
    Planning or Approve, Don't Start ("file it as an issue"). In the Note box, and in a
    permission's reason for Deny, Enter starts a new line, and Ctrl+Enter presses the default
    button.
  - **A connected tool asks** (#468): an MCP server or claude.ai connector can ask for input while
    it works ("Plan trip needs you. Trip planner asks: Where would you like to go?"). Answer
    opens on its message, read-only, then a form with one labeled control per thing it asks for
    (a text box for text and numbers, a check box for yes or no, a list to choose one from, check
    boxes to choose several; "(required)" marks the ones it needs, a number's limits are said with
    its box, and each has an Alt key of its own, which moves to it without changing it), with **Send**, which checks
    what you entered and says what's missing or wrong first, and **Decline**. Enter sends from
    inside the form or on Send; Shift+Enter in a text box does nothing but beep. In the message it says "Tab to the form, or to Send", so a
    stray Enter can't send what the server filled in; with nothing to fill in, it says "Tab to
    Send, or to Decline", as sending is then your whole answer. A form The Chat Place can't show
    (fields inside fields, too many fields or choices, or no proper list of fields) says so, with only **Decline** and
    **Answer Later**: Decline tells the tool no, and Answer Later leaves the turn waiting until you
    come back and decline, or stop the turn. Enter in its boxes says "Tab to Decline". When it asks you to open a web page
    instead, Answer opens on an **Address**
    box above the message, whose one line gives the host and then the whole address ("Opens
    example.com: https://example.com/…"), and **Open in Browser** opens it. Enter in either box says "Tab to Open in Browser, or
    to Decline", so it never opens a page by itself. Only plain web
    addresses are opened: https, or http to this computer, with no name or password before the
    host and no hidden characters, and a host in plain letters.

  Escape in any of them answers later; nothing is approved or refused by waiting. Once you've
  answered and nothing else is waiting in the chat, the messages list says the chat is working
  again as soon as you're back in it (Claude, Codex and Copilot chats, and agent conversations). "Allow for
  This Chat" lasts for the chat, not just the turn: The Chat Place keeps the rule with the
  chat and gives it to every later turn. It never writes Claude Code's settings files.

  **Chat Permissions** (Ctrl+Shift+H; Chat, Chat Settings) shows what a chat started here may do without
  asking: its permission mode in words, with **Change...** (the same choices as Change
  Permission Mode), and the rules and folders kept with the chat, one to a row, each read in
  full (a folder reads "Work in the folder …"). Removing a rule leaves a folder kept with it;
  remove the folder's row too to take that back. Each row says what it allows, the rule itself
  and when it was allowed ("Run git push (any arguments).
  Bash(git push:*). Allowed 19 October 2026 at 14:05."). A rule kept before this release says
  "Allowed: time not recorded". **Remove** (or Delete in the list) takes the selected rule back,
  and **Remove All** takes them all, each after one question that names what goes. With nothing
  kept, the list says "Nothing is allowed beyond the permission mode." For a Claude chat a
  removal counts from the next turn: a running turn keeps the rules it started with, and the
  dialog says so. Its About box (Alt+T) also lists, read only, the rules from Claude Code's own
  settings that apply to the chat's folder: your settings, the folder's
  `.claude\settings.local.json`, its shared `.claude\settings.json` (whose allow rules count
  only once the folder is trusted in Claude Code, and are listed as waiting until then) and any
  administrator's policy; a parent folder's settings don't count. Each is named with its file.
  These apply to every Claude session in that folder, The Chat Place never changes them, and
  you change them in Claude Code (for example with `/permissions`). A "never allowed" rule there
  refuses without asking, and an "always asks" rule asks every time, even after Allow for This
  Chat. For a Codex chat, the dialog lists command approvals kept here and when you allowed
  them, with Remove and Remove All. Removal applies before the next approval is sent, including
  during a running turn; work already approved may finish. Changing mode clears the kept
  approvals. Its About box also lists Codex's own saved rules, read only: the commands you've
  told Codex to always allow (which run without asking in every Codex chat), and any it always
  asks about or never allows, with the file each comes from. Desktop app and terminal
  sessions are read-only here, so they have none, and a Continue Here copy starts with nothing
  kept.

### Connected tools (MCP servers and claude.ai connectors)

- **You can't add a connected tool from The Chat Place.** Add or remove Claude's with Claude Code
  (`claude mcp`) or on claude.ai, and Codex's with Codex in a terminal (`codex mcp add`), then press Refresh.
  "3 tools" on a row means it offers three separate things the AI can use; Details lists their
  names, not what each one does.
- **Tools, Connected Tools (MCP)** (#468; Alt+T, C) lists the
  tools a Claude chat can use in its folder: MCP servers from your Claude Code settings, the
  project's `.mcp.json` and plugins, the connectors you've added on claude.ai, and, for a chat
  started here, The Chat Place's own session tools. One row each, read in full: "claude.ai Microsoft Learn: connected,
  claude.ai connector, 3 tools", "claude.ai Morningstar: needs sign-in, claude.ai connector",
  "github: failed: Connection closed, your settings", or "… : off for this chat". While Claude
  Code is asked, the focus is on Close, and The Chat Place says "Reading this chat's connected tools..." if
  that takes a moment. It goes to the list with the tools, unless you've moved; a tool still connecting
  is asked about again for a few seconds. **Details** (Alt+D) says more about the row you're on:
  its tools' names, or why it failed. Asking runs `claude -p` in the chat's folder with no
  message, so nothing is billed, and that process ends at Refresh, when the dialog closes or after 15
  minutes. It starts the tools that are on; a tool turned off for the chat isn't started.
- **A chat with no tools of your own** (#746) ends its list with a line saying why: "Codex has no
  connected tools set up yet." or "Claude has no connected tools in this chat's folder.", then the
  count from the last chat of the other provider you checked in this run ("The last Claude chat
  you checked has 4 connected tools."), and "Details (Alt+D) says how to add one." The list opens on
  that line, which selects no tool, and Refresh goes back to it if your last tool has gone, or from
  it to the first of your own tools once there is one, wherever it is in the list. When Codex
  couldn't list ChatGPT's apps, the line is "No servers are set up in Codex, and its ChatGPT apps
  couldn't be listed." and no count is kept for that chat. Details repeats the line, then names
  where that provider's tools come from and the user guide's "Getting started with connected tools", which adds MCP's "everything" test server
  with `claude mcp add everything -- npx -y @modelcontextprotocol/server-everything@2.4.0` (or
  `codex mcp add` with the same arguments). The Chat Place's own session tools don't count as
  yours, and nor do ChatGPT's apps until one is connected or chosen for the chat.
- **Sign In** (Alt+S) opens the sign-in page in your browser: claude.ai for a connector, after
  which every chat's next turn can use it, or the server's own page for one with its own
  sign-in, which waits up to 15 minutes for the browser to come back, so keep the dialog open
  until you've finished; past that you're told it expired. **Refresh** (Alt+F) reads the list
  again, stays on the same tool and says the result ("3 connected tools, 1 needs sign-in"). In a
  Claude chat it ends that `claude -p` and starts another, since Claude Code reads its settings only
  as it starts, so a tool added or removed since is found (#746). While a server's own sign-in is
  waiting for the browser it asks the same one instead, which keeps the sign-in but doesn't find
  a tool added since; once the sign-in shows as connected, the next Refresh does.
  **Reconnect** (Alt+R) tries a failed tool again.
- **Turn Off for New Chats** (Alt+N, Claude chats) keeps a tool out of every new chat from then
  on, and stops the message saying Claude can't use it, in every chat. It's saved by The Chat
  Place alone (`mcp_off_for_new_chats`). Chats you already have, and Retry and Branch copies of
  them, keep their own setting. **Turn On for New Chats** brings it back: the tool is listed in
  every chat so that you can, and only that button works on it where the folder doesn't have it (#626).
- **Turn Off for This Chat** (Alt+O, or Delete in the list) keeps a tool out of this chat's turns
  from the next one, and **Turn On for This Chat** brings it back. It's kept with the chat and
  given to each turn as `--settings` with `deniedMcpServers`, which Claude Code applies to that
  turn's process only: other chats, the desktop app and Claude Code's own settings are left
  alone. Only chats started here have this button: in a chat started elsewhere it isn't shown,
  for Claude or Codex, and Delete in the list says why. The session tools can't be turned off.
  While another tool's own sign-in is waiting in your browser, turning one on would end that
  sign-in, so the tool stays off and a message says so (#813).
- Each message these buttons show is titled for what it answers, such as "Sign In: notion" or
  "Reconnect: github", not with the dialog's own title.
- When a turn starts with a tool that needs sign-in or failed, it's said once each time The Chat
  Place runs ("Claude can't use claude.ai Morningstar: it needs sign-in. To sign in, or stop
  hearing this, use Tools, Connected Tools."), on the status bar and spoken at the Full level
  without cutting anything off. A tool turned off for the chat or for new chats isn't mentioned.
- Codex chats also use Connected Tools, with different per-chat controls described below.

### Codex chats

**Codex chats appear automatically** when a native Codex CLI is installed and signed in to
ChatGPT. That includes the copy bundled with the ChatGPT app on Mac, the Codex app's copy on
Windows, and the copy Codex's own installer keeps in your `.codex` folder. Settings, Codex offers
**Include Codex chats (restart required)** to turn them off or on explicitly; your choice
is kept. Without Codex installed, no Codex process starts, and Settings says to install
the Codex app or CLI, then restart. As for any session, press Enter on a Codex chat to load its history; messages,
formatted reading, Find and export use Codex. New Session offers a Provider choice: choose Codex to start a chat here.
Model and Effort offer the model and effort choices available in Codex in New Session and Continue Here. Leave
them on **Codex's default** to use your Codex settings; a chat on Codex's default uses whatever
that is at each turn, so it moves with it if it changes. Effort choices follow the selected
model; choices load in the background and are rechecked before the chat starts. If loading fails,
Codex's defaults remain available. For which model suits which task, see
[Choosing a model in Codex](https://github.com/TheIdeaPlace/AIChat/blob/main/docs/codex-model-guide.md). New Codex chats initially allow editing files in their selected folder with on-request approvals.
Settings, Codex (Ctrl+7) lets you start them read-only instead. It can also remember the model and
effort chosen in New Session for your next Codex chat on your ChatGPT subscription. Neither
setting changes Continue Here or existing chats.
Choose read-only in New Session, or change an idle chat started here with Change
Permission Mode (Ctrl+Shift+O; Chat, Chat Settings). Existing chats retain their saved permissions.
Continue Here copies a local Codex chat into a new chat started here. These chats
support text replies, Stop, queued messages and Answer (Ctrl+Shift+A) for
permissions and questions. Externally started Codex chats remain read-only. Turning the
option off and restarting hides Codex without removing its saved preferences.
Quitting The Chat Place requests a stop for its running Codex replies.

**More controls for Codex chats started here:**

- **Chat Options** (Alt+H in New Session and Continue Here; Chat, Chat Settings, Chat Options later)
  sets instructions for this chat, sent with each Codex turn, and more folders. Codex can change
  files in those folders only when its permission mode lets it edit files. Codex takes the
  changes between turns: OK during a turn keeps the dialog open with what you typed and says
  "Codex is still working in this chat, and Chat Options change only between turns. Press OK
  again once it has finished; what you typed stays here." Changes are checked with Codex and saved
  before they count. A folder you remove
  is left out of the next turn. Codex uses its own agents and styles, so Claude's Agent and
  Output Style choices aren't shown.
- **Tools, Subagents** lists the work Codex handed to subagents, including ones another subagent
  started and ones Codex has archived. Their tool calls and successful file changes also
  contribute to the parent chat's sounds, with the same sound settings. Read Conversation opens one to read; it doesn't become a
  chat you can reply to. A subagent's requests come to the chat that started it while that chat
  is running, and say which subagent is asking; its commands can be allowed only once at a time,
  and a file change that doesn't come with the subagent's own changes to read can't be allowed.
- **Show Tool Activity** (Ctrl+T) includes the summaries of its reasoning that Codex gives, as
  it works and in saved history. They aren't read out as replies.
- When Codex retries, you hear it once, with the Service trouble sound, and Turn Status says why
  until the turn moves on. The
  Chat Place doesn't send your message again.
- Session tools let Codex list, search and read the chats in The Chat Place's list, and hide an
  idle one. It can't hide its own chat, an open chat or one that's working. They work only while
  The Chat Place is running, and not in Ask Aside.

- **Attach Files** (Ctrl+Shift+F) and pasting a copied image work as for Claude. Images are
  sent as images; other files are named for Codex to read using its file tools.
  You can send attachments with an empty reply box. Queued messages keep their image and skill
  inputs. Editing a queued message, Stop, and recovery after a failed send keep its images
  in the attachment list and its selected skills with the draft.
- **Long messages.** Codex takes at most 32,000 characters in a message. A longer one, such as
  a pasted build log, is saved to a file in your temporary folder, and Codex is sent a short
  message asking it to read that file as yours; attached pictures and skills still go with it.
  You hear "It was too long to send directly, so Codex was given it as a file to read." The
  file is deleted when that turn ends, or when The Chat Place closes. In the chat, the message
  reads as you wrote it, labeled "You, sent as a file". To show it that way, The Chat Place
  keeps a copy of your most recent long messages in its own data folder (up to 20, about 2 MB
  in all), and deletes a chat's copies when you delete the chat permanently.
- **Change a queued message without stopping Codex.** On its row, choose **Edit Queued Message**
  from the message menu to bring it back to the message box, or **Remove Queued Message**
  (**Delete**) to discard it. Editing keeps images, skills and long messages. Your text comes
  back without generated file or skill lines; the restored files and skills appear in Attachments,
  where Delete removes one. Any skill token you typed stays in your text. Sending it again
  puts it after any messages still queued. **Send Now** (**Ctrl+Enter** on the row) steers it
  into Codex's running turn, as **Ctrl+Alt+Enter** does: Codex takes it at its next step,
  without interrupting the command it is running. A message Codex refuses stays queued;
  if delivery is uncertain, it comes back with a warning to check history before sending again.
- **Change Model** and **Change Effort** (Chat, Chat Settings) change an idle chat from its next turn. Choices
  come from Codex. Change Model's first choice is **Codex's default**, naming the model that is,
  such as "Codex's default (GPT-5.5)": the chat goes on Codex's default and its default effort,
  and follows that default at each turn, so it moves to a new one if Codex's default changes;
  Properties says "Model chosen: Codex's default (last used …)". Change Effort's first choice is **Codex's
  default** too, and its others read as words, such as "Extra high". On a chat with no model
  chosen, it offers the efforts of Codex's default model, and choosing one puts the chat on that
  model. A model Codex no longer lists can't take an effort: Change Effort says so, and Change
  Model chooses another. You hear "Checking the new
  model with Codex.", and the change must be confirmed and saved before you can send.
- **Retry from Here** (Ctrl+Shift+Z) makes a new copy ending before the selected message of
  yours, with that message ready to change. **Branch from Here** makes a new copy with the whole
  turn containing the selected message, yours or Codex's. It works only on a turn Codex has
  saved, so branching from a running turn waits for it to finish. Both keep the original chat
  and leave files as they are: the Retry dialog says "Codex doesn't put files back, so only the
  conversation goes back." A Codex copy keeps the original's permission mode, model, effort,
  Chat Options, connected tools and Plan mode, as a Claude copy does; what you allowed in the
  original with Allow for This Chat stays with the original. Branch from Here's question says so
  first, and when the copy opens you hear, for example, "Opened Fix the build (branch). It keeps
  the original's settings. The original chat is kept." No copy is made, and you hear why, if the
  chat's folder or one of its additional folders is no longer the one it was allowed to edit, or
  if a change to its permissions hasn't been confirmed (press Stop to have it checked). A copy of
  a Codex chat started elsewhere asks before changing files and uses Codex's default model and
  effort, as the question and the message say.
- **Ask Aside** (Ctrl+Shift+Y) also works for Codex chats on this computer, including ones
  started elsewhere. Each question uses a temporary copy of the chat that can only read files,
  in a separate Codex process, and your ChatGPT plan. Commands, connected tools, hooks,
  memories, Goals and subagents are turned off in that copy. Closing the dialog cancels it; its
  questions and answers aren't saved in the chat.
- **Insert Command or Skill** (Ctrl+/) lists enabled skills for the folder and The Chat Place's
  Codex controls. A selected skill inserts `$name` and sends the skill with the next
  message. Built-in controls include `/model`, `/reasoning`, `/plan`, `/compact`, `/goal`, `/goal pause`,
  `/goal clear`, `/memories on`, `/memories off` and `/background`. Send a control on its own
  first line; any draft below it stays in the reply box. These controls aren't sent as prompts,
  from Express's reply (R) or Send Reply to Another Chat either.
  Compaction requires an idle chat. After changing its settings, send a normal message before
  compacting, so Codex has applied those settings to the loaded chat. You hear "context
  compacted" when it's done.
- Lists that come from Codex (models, commands and skills, background tasks, the Goal) take a moment.
  You hear that they're being fetched, and they open by themselves only if you haven't moved
  on. If you have, you hear so and choose the command again.
- `/plan` opens **Plan Mode**, which chooses Codex's **Plan** or **Default** mode for later
  turns; the heading says when Plan is selected. **Plan** is also the last choice in Chat,
  Chat Settings, **Change Permission Mode** (Ctrl+Shift+O), as for Claude, and the two always agree. Plan keeps
  the chat's file access, which Change Permission Mode names above its list ("In Plan mode, with
  file access: …") and marks "(file access now)" in it. Choose Default, or another mode in Change Permission Mode, to carry out the
  plan; you hear "Plan mode is off." If the chat is opened on a version of Codex without
  Plan mode, you hear so and it runs in Default; Plan stays saved.
- A model, effort or mode Codex doesn't confirm is said and changes nothing; the chat can go on
  sending with what it had. If The Chat Place can't tell what was saved, you hear, for example,
  "The new model or effort couldn't be saved, or Codex didn't confirm the change. Press Stop
  (Ctrl+Period) to have The Chat Place check this chat with Codex before you send again."
- **Stop Background Task** (View) also lists a Codex chat's background tasks, each by its command, and
  stops just the selected one ("Stop COMMAND? The turn and other background tasks carry on."),
  or says it had already finished. It's available in any Codex chat started here, and says "No
  background tasks are running in this Codex chat." when there are none. `/background` opens
  the same list. `/goal` reads the chat's Goal, set in Codex, and its usage; `/goal
  pause` and `/goal clear` pause and clear it ("Goal paused for Fix the build."), but starting a
  Goal or carrying one on isn't available. The Chat Place turns off Codex's own Goal tools so a
  later turn can't get around its sign-in and permission checks. `/memories on` and `/memories
  off` choose whether this chat uses and adds to Codex memories ("Codex memories are off for Fix
  the build.").

Revisiting a chat preserves its running turn. The Chat Place refuses to resume a saved
chat whose latest turn is unfinished or uncertain. If the connection is lost,
use Stop to check the saved turn and reconnect once it has ended. No message
is resent. Selecting the chat again does not automatically reconnect. If
Codex still reports unfinished work, The Chat Place refuses recovery and says why.
If Codex no longer has the chat at all (it was deleted in Codex, or it was started here and its
first message was never sent), you hear so, and that Session, Delete Session Permanently
removes it from the list.
Answer shows the command, its folder and Codex's reason. When Codex names extra access
it needs, such as writing to Git's `.git` folder, another folder or the network, a
"This also needs" list says what, in plain words; a network request names the host. When
it names none, the request is usually to run the command outside the chat's folder
sandbox, and the dialog says so: if you allow it, the command can change any file you can
and use the network. Only the one-time answers Codex offers for that request are shown:
Allow Once, Deny (Codex carries on without it) and Deny and Stop Turn, plus Answer Later.
Deny is the default button when it's offered; otherwise Answer Later is. When Codex offers
to keep an approval itself (for the session or as a saved rule), The Chat Place leaves that
choice out and sends only one-time answers. For a Git command it can remember,
**Allow for This Chat** remembers its prefix only in
The Chat Place's own data, for this chat and its exact working folder. It survives restarting
the app; a Continue Here copy starts empty. Supported operations are `git status`, `switch`,
`add`, `commit`, `push`, `fetch`, `diff` and `log`, with ordinary supported arguments.
Codex usually proposes the whole command, so what's kept is often that exact command: a commit with
another message asks again, and a commit message of several words isn't offered the button yet.
Unknown options, explicit force or delete options in the command, compound commands, shell expansion, a changed
working folder, requests for separately listed extra access, and commands run through a shell The Chat Place doesn't recognize still ask.
Remembering has the same authority as **Allow Once**: the command may run outside the sandbox,
including Git hooks and configured programs, and may access files elsewhere and the network.
The working folder is where it starts, not a confinement boundary. A plain push follows the
repository's configuration, which can itself request forced updates or deletion. The Chat Place sends one-time answers
on your behalf; it never has Codex keep an approval or add a saved rule. Chat
Permissions (Ctrl+Shift+H; Chat, Chat Settings) lists the approvals Allow for This Chat keeps, and removes them.
Requests The Chat Place cannot present safely, such as typing into a command that's
already running or running a command somewhere other than this computer, are declined
with a notice that says which kind and why; they do not disconnect the chat. Turn Status
keeps that notice available.
Turn Status (Ctrl+Shift+T) reports elapsed time and latest activity, and sent
messages follow the same read-back setting as Claude. Only chats in the local Codex catalog are listed. A status Codex cannot verify
is omitted from default rows and remains available in Properties and the Status column.


Continue Here starts a Codex copy with the Read-only permission mode chosen, so it asks before
changing files. You can select folder editing for
a project folder, but the home folder, its parents and volume roots cannot be
used as writable folders. If Stop is acknowledged but the turn stays open,
press Stop again to check Codex's saved turn status without resending anything.

**Automatic approval review.** In New Session or Continue Here, the
Permission mode list offers read-only or folder editing with **automatic approval
review**. For an existing owned Codex chat, finish or stop its turn, then use
**Change Permission Mode**, or **Chat Permissions**, **Change** (both in Chat, Chat Settings).
The new mode applies from the next turn in the same chat, including when you
change it before sending the first message. The chat keeps its history.
You hear "Checking the new permissions with Codex." If the change can't be saved or
Codex doesn't confirm it, sending stays disabled: press **Stop** (Ctrl+Period) to have The
Chat Place check this chat with Codex, or try **Change Permission Mode** again. Checking
sends no message.
Codex's reviewer looks at the requests that would otherwise ask you, and can allow or deny them;
this reduces interruptions without giving unrestricted access. Human review remains
the default, and existing chats keep their selected mode. This is different from
"never ask", which does not automatically approve requests.

The selected reviewer is verified when the chat starts or resumes and is pinned
on every turn. If your Codex version or administrator's policy cannot confirm
automatic review, no message is sent and the app explains how to select human
review or update Codex. There is no silent fallback. Your global settings are not
changed. Read access remains available; folder editing covers the selected project
folder only. Network access and temporary folders outside that folder require
approval. Your saved Codex command rules still apply. Chat Permissions explains
these limits and what The Chat Place adds to them. A request automatic review doesn't allow
(denied, timed out or stopped) is announced once and shown in the chat. Allowed requests,
by automatic review or Allow for This Chat, are announced and shown in the chat only with **Show
Tool Activity** on (Ctrl+T), like tool calls; Lists, **Auto Approvals** (Ctrl+Shift+I, then Ctrl+8 on Windows)
always lists them, those Allow for This Chat answered as "You allowed it for this chat", and Turn Status counts this turn's. The most recent 128 decisions are kept
locally for that chat and can be read again in Lists and Chat Permissions, newest first in both,
including after restarting. Verified subagents' decisions are included, with "Codex subagent"
in their details. Chat Permissions lists them under "Recent decisions made for you, by
automatic review and by Allow for This Chat (newest first):".

Connected tools add access to services beyond Codex's normal file and command tools. For
example, a notes service could let you ask "Find my notes about the conference" or "Create a
note titled Packing list". What you can ask depends on the tools that service supplies;
enabling a connection does not give Codex every feature of the service.

Signing into Codex does not itself configure an external server. Add the service using its
Codex setup instructions, or install/connect an account app available to you. Servers set up
for Claude are not automatically configured for Codex. This dialog uses the connections Codex
reports; it does not currently offer a service directory or an Add Server form.

To use an available connection in a ChatGPT-subscription Codex chat:

1. Open **Tools, Connected Tools (MCP)**, select the service, and read **Details**.
2. If it needs account access, choose **Sign In** and complete the service's steps in your
   browser. Being signed in and being on for this chat are separate states.
3. If it is off for this chat, choose **Copy with Tool On** and confirm the copy. Continue in
   that new chat. **Reconnect** refreshes an enabled server; it does not turn an off tool on.
4. Ask for a specific task in your message, naming the service if helpful. If Codex asks for
   approval, open **Answer** (Ctrl+Shift+A), read the arguments, and Send or Decline. A request
   to create a note needs a tool that can create notes; a search-only connection cannot do it.
5. Check the service's actual result. To remove the connection from the conversation, use
   **Copy with Tool Off** and continue in that copy.

Apps that are on for the chat come first, including one that needs you to sign in again, then
other apps your account can use. The thousands of ChatGPT apps not connected to your account
are one entry at the end, **More ChatGPT apps**, which says how many there are: connect one in
ChatGPT's settings, under Apps, then press **Refresh**. Like **Apps unavailable**, it's information, not a
tool: it isn't counted, and Sign In, Reconnect and Change Tool only say its message. Apps start
off for a chat until you use **Copy with Tool On**. The first time Connected Tools opens after
The Chat Place starts, listing apps can take up to a minute while Codex fetches ChatGPT's app
catalog; after that the list opens in seconds, from what Codex fetched, and **Refresh** fetches
it again. The lookup runs in the background: opening other chats doesn't wait for it, and you
can close the dialog while it is waiting. Opening Connected Tools again for the same chat waits
for that lookup rather than starting another.

An empty list can mean no services have been configured. **Apps unavailable** means the app
inventory could not be retrieved; it does not establish that your account has no apps. That
entry is information, not a server to sign into: with it selected, the button after Reconnect
reads **Change Tool**, and it, Sign In and Reconnect only say the message again. Its message
distinguishes a timeout or an unsupported Codex method when known. **Refresh** retries the
lookup, and any configured servers listed alongside it remain usable. Codex's ordinary file and
command tools are separate from this list.

Connected tools start off in Codex chats started here. Tools, **Connected Tools (MCP)** lists
the servers set up in Codex for the chat's folder, and apps from ChatGPT. Its note starts: "In
a Codex chat, a tool can't be turned on or off in the chat itself: Copy with Tool On or Off
makes a new copy of the chat with that choice, and this chat stays as it is." **Copy with Tool
On** or **Copy with Tool Off** (Alt+O) asks first, then makes the copy; the original chat keeps
its tools, as Codex sets a chat's tools when the chat is made. Like any Codex copy, it keeps the
original's permission mode, model, effort, Chat Options and Plan mode; only that one tool
differs. The question says so, and ends with the question itself: "A new copy of this chat will
be made, and this chat is kept. The new chat keeps the original's permission mode, model, effort
and Chat Options. A tool can reach websites, services and files outside this chat's folder, so
turn on only a tool you trust. Make a new copy of this chat with notes on?" When the copy opens
you hear "Opened … (tools copy). It keeps the original's settings. The original chat is kept."
**Delete** in the list makes no copy: it
says "In a Codex chat, a tool changes only in a new copy: press Copy with Tool On (Alt+O) to
make one." (or Copy with Tool Off; on a Mac it names only the button). The Chat Place checks
the copy's tools before each turn, saves them with the copy, and keeps every other server and
app off. Your Codex settings stay as they are. Add a server with Codex in a terminal (`codex
mcp add`).
**Sign In** asks first, in **Sign In to** and the tool's name. It opens on the Address box, whose
one line says where the page is and gives its whole address ("Opens mcp.notion.com:
https://…"). **Open in Browser** (Alt+O) opens it; finish signing in in your browser. When Codex
says which sign-in it is, keep the dialog open to hear its result; otherwise press **Refresh**
when finished. **Decline** (Alt+D) or Escape opens nothing: you hear "Sign-in page was not
opened." and are back on Sign In. **Reconnect** tries the servers again; if it can't, it says
why and what to do next, and in a chat started elsewhere it says there's nothing to reconnect
there. For apps, Sign In asks in **Connect** and the app's name, opens the app page Codex gives,
and Refresh reads whether it's available now.
**Sign In works with a server off, and in chats started elsewhere.** It uses the servers configured
for the chat's folder, without making a chat or turning the tool on. Keep Connected Tools open
until the result is announced; an enabled tool may need **Reconnect** to use the sign-in.
Sign-in waits up to three minutes. It needs a recent Codex; unsupported sign-ins say they failed.
A server Codex starts on this computer (a stdio server) has nothing to sign in to, and neither
does one set up with a token; Sign In says so. Some services, GitHub's among them, don't let
Codex sign in for you: Sign In says to give Codex a token instead (`codex mcp add` with
`--bearer-token-env-var`) or to follow the service's own instructions for Codex. When Codex
gives no reason, Sign In says to run `codex mcp login` with the tool's name in a terminal, which
shows Codex's own reason.
If a server a chat uses is later removed from Codex's settings, turns are refused and say why;
the list shows it first, and **Copy with Tool Off** makes a copy without it, or you can add it back.
A chat started elsewhere still has its tools left as they are, and has no Copy with Tool On or
Off button: its tools can't change here. When Codex asks permission
for a tool call, Answer shows its arguments and your answer covers only that call. Long arguments
show a preview and the number of characters not shown. Whether
Codex asks depends on its configuration; enabling a tool does not guarantee a question before
every call. **Answer** (Ctrl+Shift+A) shows a tool's forms or a web
address to open. Escape leaves the question waiting; Decline refuses it. A request The Chat
Place can't show at all is declined with a notice.

Codex chats here cannot use the desktop app's built-in browser, browser extension, native
computer use or Codex Cloud, on either subscriptions or API credits. No setting here enables
these for Codex; **Let Claude use Chrome** applies only to Claude. Codex is told these limits
in each chat, including reopened chats and copies. An explicitly enabled MCP browser
server in **Tools, Connected Tools (MCP)** is a separate tool.

Codex keeps your own saved command rules in effect, including user rules such
as `~/.codex/rules/default.rules` and system rules installed for your computer.
Commands you've told Codex to always allow will run without asking and outside
the folder's limits, so they can change files elsewhere and use the network.
New Session and Change Permission Mode explain this. Properties shows how many
user/system rule files are in effect, and Chat Permissions (Ctrl+Shift+H) lists the
commands in them: allowed without asking, always asks, or never allowed.

The Chat Place refuses rules supplied by a project: `.codex/rules` in the selected
folder or its parent projects. Choose a folder without those rules, or move the
project rules out before trying again. It also refuses to start or send when the
rule inventory cannot be checked. Existing chats can still be read. The Chat Place
does not remove or edit rules, change your Codex settings, or save approval amendments.

On Windows, Codex can edit a folder only after its Windows sandbox is set up.
The simplest way is Set up Agent sandbox in the Codex app. With only the command-line
tool, add `[windows]` and `sandbox = "unelevated"` to `~/.codex/config.toml`: that is
the setting checked with The Chat Place, and OpenAI's fallback for when administrator
setup isn't possible. OpenAI's [Windows sandbox guide](https://developers.openai.com/codex/windows)
describes its preferred choices, MXC on compatible PCs and `"elevated"` (which needs
setup approved by an administrator); they haven't been tried with The Chat Place yet.
Until the sandbox is set up, Codex reports chats as read-only, and The Chat Place says so
instead of giving the chat folder editing; choose read-only, or set up the sandbox and
try again. Codex also reports read-only when your Codex settings allow only read-only,
such as requirements an administrator set. If a new Codex chat can't be started, your
first message is kept: in the open chat's message box if you can type there, otherwise
on the clipboard.

### GitHub Copilot CLI chats

**Settings: GitHub Copilot CLI chats.** Enable **Include GitHub Copilot CLI
chats (preview; restart required)** (Alt+I), save and restart to list GitHub Copilot CLI
sessions alongside Claude, and to start Copilot chats of your own. The option appears once
Copilot CLI is installed or has saved a session on your computer: to decide that, Settings looks
for the Copilot CLI program and at the names of the folders in Copilot's session folder and
whether each has a conversation log, never what's in them, even with the option off; with it off
nothing else of Copilot's is read.
The Chat Place reads the session folders Copilot CLI keeps in
`%USERPROFILE%\.copilot\session-state` on Windows and `~/.copilot/session-state` on a Mac (or
under `COPILOT_HOME`); reading never starts Copilot, so it uses none of your Copilot requests. Selecting a Copilot chat opens its messages;
formatted reading, Find and export work too, and Show Tool Activity shows the commands and file
changes Copilot ran. Chats started in Copilot CLI, or in another app, are read-only here: reply
in Copilot CLI.

**Starting a Copilot chat here.** In New Session, choose **Copilot** as the Provider, then a
folder and your first message. **Model** lists the models Copilot offered your last Copilot chat
here (it lists them only for a chat), each with the premium requests a message costs, such as
"GPT-5 (1x)"; leave it on Copilot's configured model, or choose one, and the chat switches to it
before your first message goes; if Copilot won't, the chat says so and uses Copilot's own.
**Change Model** (Chat, Chat Settings: Alt+C, N, M) changes a Copilot chat's model later, from its next turn,
choosing from the models Copilot offers that chat; the chat must be open in Copilot first (select
it and wait until it's ready). Once it is, the chat's heading says its model ("on GPT-5 (1x)").
Effort and Copilot's other
settings are its own. Each message uses requests from your Copilot plan. Type and send as in any chat started here; messages sent while
Copilot is answering wait their turn, and Stop (Ctrl+Period) cancels the answer and
puts any waiting messages back in the message box, unsent. Copilot asks before it runs a command
or changes a file: you hear "needs your answer", and Answer (Ctrl+Shift+A) shows the whole
command or change, with **Allow Once**, **Allow for This Chat** when it's offered, and **Deny**,
the default. A command or change too long to show in full can only be denied. The Chat
Place won't send to Copilot:

- in a folder whose Copilot hooks could act without asking you (a project's hooks of any kind,
  or your own or your organization's hooks that can approve); it names the file, and Copilot CLI
  can still be used there;
- if the answer can't be confirmed as billed to GitHub Copilot;
- after the chat has been used in Copilot CLI in a terminal since it was opened here: open it
  again first;
- with a message starting with `/`, since Copilot's commands include ones that turn off its
  questions.

**Plan mode.** A Copilot chat started here is in Copilot's agent mode or its plan mode. In plan
mode Copilot works out a plan and doesn't edit your files (it keeps the plan in its own session
folder); it still asks before anything that needs your permission. Choose the mode in New Session or Continue Here (Permission mode),
or switch a chat with **Change Permission Mode** (Ctrl+Shift+O), as Shift+Tab does in Copilot
CLI. The chat's heading ends "plan mode" while it's in plan mode, and if Copilot switches modes
by itself you hear it. If Copilot can't start a new chat in plan mode, or reopens a chat in
another mode than the one you chose and won't switch it back, nothing is sent until you choose a
mode with Change Permission Mode; either choice, the one it's in now too, then lets it send. A
chat started for an agent conversation starts in agent mode. When Copilot says to switch out of
plan mode to make the change, that's Change Permission Mode, then Agent. Copilot's autopilot mode, which stops
it asking, is never offered, and a chat Copilot puts in it isn't sent to.

A Copilot chat started in Copilot CLI or another app can be carried on here with
**Continue Here** (Ctrl+Shift+N). Copilot can't copy a chat, so the copy is a new Copilot chat of The Chat
Place's own in the same folder, and your first message goes with the conversation so far: your
messages and Copilot's replies, labeled as history (the newest kept if it's long), but not the
commands Copilot ran or their output. It goes as part of your first message, so it costs no extra
request. If that message doesn't go, the history waits for your next one, but only while The Chat
Place stays open: the chat says so. A first message too long to go with the history is
refused and kept, so you can shorten it. In the copy's messages the history is one row,
"Earlier conversation", just before your first message; Enter reads it in full. Model
and Permission mode offer the same choices as in New Session. The original chat isn't changed.

**Fewer questions: Auto, your rules, and Allow for This Chat.** Copilot asks before every
command and every file change, even one that only reads, such as Get-Item. Three things let The
Chat Place answer some of those for you, as Allow Once, in a chat started here that's in agent
mode. Each one answered goes on the status bar, in full ("allowed for you: Command: Get-Item
notes.txt", with "(your rule)" or "(allowed for this chat)" when one of those allowed it), and
anything else still asks. Nothing is answered for you in a chat whose folder is a whole drive,
your home folder or a folder holding it, the temp folder, a network path (`\\server\share`,
`\\?\C:\...`; a mapped drive letter is fine), or inside one of the places below; nor anything in
your home folder's settings and secrets (`.ssh`, `.copilot`, `.claude`, AppData and the Startup
folder, wherever Windows keeps them, and the like) or your PowerShell profiles, even with
Documents in OneDrive. No file change for you makes a file named `HEAD` (which would make a
folder a git repository) or a git or git-lfs program of its own (`git.cmd`).

- **Auto**, the third choice in Change Permission Mode (Ctrl+Shift+O), after a warning (No is the
  default). Copilot may read, list and search inside the chat's folder and its subfolders
  (Get-ChildItem, Get-Item, Get-Content, Select-String, Test-Path, Select-Object, Sort-Object and a
  few more; on a Mac or Linux, ls, cat, echo and pwd), change to a folder inside it (cd,
  Set-Location; on a Mac or Linux, `cd ./name` or a full path, since a plain `cd name` may follow
  CDPATH elsewhere), read git, and make its own file changes inside the folder. It never deletes,
  moves, copies or writes through a command, never deletes a file through a file change, and never
  changes anything in `.git` or another git repository's own folder, `.githooks`, `.github`,
  `.copilot`, `.claude`, `.codex`, `.vscode`, `.idea`, `.husky` or `.devcontainer`, or `.mcp.json`,
  `.envrc`, `.gitmodules`, `.gitattributes`, `.pre-commit-config.yaml` or a lefthook settings file,
  whose files can make a program run. A Claude Code worktree (`.claude\worktrees\...`) is an ordinary
  folder. The chat's heading ends "Auto", and Auto is kept for the chat, so it's on again when the
  chat is opened again, until you choose Agent or Plan. If Copilot switches to plan mode, Auto ends
  and the chat says so.
- **Your rules**, in `%APPDATA%\TheChatPlace\copilot-rules.json` (on a Mac,
  `~/Library/Application Support/TheChatPlace/copilot-rules.json`; on Linux,
  `~/.config/TheChatPlace/copilot-rules.json`), a file you write yourself, used in every Copilot
  chat started here that's in agent mode, with Auto or without. For example,
  `{"allow": ["npm test", "npm run build"], "ask": ["git push *"]}`.
  An "allow" rule is one whole command, exactly as it will run: `npm test` doesn't cover
  `npm test --watch`. It can't hold a `*`, quotes, `%` or punctuation the shell acts on, such as
  `=`, `>`, `|`, a comma or brackets. `Bash(npm test)` and `shell(npm test)`,
  as Claude Code and Copilot CLI write them, work too. After a rule's command, `2>&1` and a pipe to
  a command that sorts, selects or formats (on a Mac or Linux, only `cat`) may follow
  (`npm test 2>&1 | Select-Object -Last 20`), and nothing else. "ask" always asks, even when Auto or another rule would allow the command. It
  matches the start of each command, so "git push" covers "git push origin main" (and
  "git --no-pager push"), "Remove-Item" covers its aliases, such as ri and del, and it may end
  in `*`. A rule never allows a command that could move Copilot's shell or run a script in it
  (pushd, `.\build.ps1`, source), a shell or something that starts other programs (powershell, cmd,
  bash, Start-Process), or a program git ships other than git (scalar, git-upload-pack). The file is read again for each request, so a change counts at
  once. If the file can't be read, has a key other than "allow" and "ask", or has an "ask" rule that can't
  be read, every command asks until it's fixed, so a typo doesn't turn an "always ask" off (the chat
  says so; a file change in Auto is still answered). An
  "allow" rule that can't be used is left out: Chat Permissions lists it and says why, and a command
  it names says so when it asks.
- **git in every Copilot chat started here:** Copilot starts with git's filesystem monitor off and
  without bare repositories being found by themselves (`core.fsmonitor=false`,
  `safe.bareRepository=explicit`), so a repository can't run a program through them. Git in a very
  large repository can be slower in these chats.
- **Allow for This Chat**, a button in Answer (Ctrl+Shift+A) when Copilot asks to run a command.
  It allows that command and keeps it for the chat: the next time Copilot asks to run exactly the
  same command, letter for letter, it isn't asked again. It's offered only for a command whose
  every path stays inside the folder, and not for a shell or git itself unless it only reads, and Chat Permissions lists what's kept, to remove.

**git.** Auto, a rule or a kept command only reads with git: status, log, diff, show, blame,
ls-files, rev-parse, describe, rev-list, merge-base, branch and remote with no name, and stash
list, with common options such as `--oneline` and `--stat`. A rule may also name `git add` with
paths. Everything else, git commit, push, pull, fetch, merge and rebase included, always asks. A
word in quotes, or ending in a backslash, asks.

Git itself is asked where it is and what it's set to, and it's answered only when:

- the chat's folder is the top of a repository, or a linked worktree of one (as `git worktree
  add` makes), and any subfolder Copilot's shell may be in is the same repository;
- the repository has no submodules and borrows no objects from another;
- its own settings are only ordinary ones (the remote's address, branches, line endings, your name,
  how git shows things, what `git lfs install` writes and the like; anything else, such as a program
  for git to run, asks and says so);
- none of your git settings files is inside the folder, and your global and system settings name
  no program by a relative path (`tools/x`, `./x`), which a file in the folder could stand in for.
  Otherwise your own git settings are yours, including your own hooks folder outside the project;
- no folder on your PATH is inside the chat's folder, where a program there could stand in for git
  (this goes for your rules and kept commands too);
- none of your git settings names a filter program other than git-lfs's, which a repository can
  choose;
- git diff, show, log, blame, `git status -v` and `git stash list` also ask if any of your git
  settings name a program for showing differences, which a repository can choose too.

A repository's hooks run programs, so git asks when one is there that the command can fire. Git
status, git diff and git add can fire `post-index-change`, so they ask in a repository that has
one, and say so. Other hooks don't make these commands ask, so a repository with `pre-commit` or
`pre-push`, husky or lefthook, or git-lfs's hooks leaves them alone. A hooks folder Auto can't
change (`.husky`, `.githooks`) is fine; one it could change asks.

**After Auto changes a file, your rules and kept commands ask once.** A program you've allowed,
such as `npm test` or `python build.py`, runs what's in the folder (settings such as `.npmrc` or
`conftest.py` can make it run anything), so once Auto has let Copilot change a file, the next
command your rules or Allow for This Chat would allow asks you first, and the chat says why.
Allowing such a command yourself, once Copilot asks after that change, lets them be answered again
until Auto changes another file (allowing some other command doesn't). A chat opened again asks
once too, saying so. Every chat in the same folder, or in a folder inside it or holding it, shares
this, and a chat opened later in such a folder starts out asking once too.

**While a program runs.** While a program your rules, a kept command or you allowed may still be
running, Auto's file changes in its folder ask, and the chat says why, until Copilot reports the
program's end. Stopping it with Stop doesn't end the program, so then it's until you use Restart
Copilot. A command Copilot will run in the background, or doesn't describe before asking, always
asks. While a program allowed here runs in the background, later commands ask too.

**How a command is read.** Whichever allows it, every part of a command (split at `|`, `;`, `&&`)
must be allowed, every path in it must stay inside the folder, and anything the check can't follow
asks: other folders and drives (a full path elsewhere, `..`, `~`, `\\server`, `HKLM:`), recursion
(-Recurse, -r) and following links, wildcards (`*`, `?`), making links, variables such as
`$env:USERPROFILE`, brackets, redirection other than `2>&1`, `--%`, comments, characters other than
plain ASCII (such as smart quotes), and anything that runs code (`&`, `iex`, scripts). After a
pipe, a command may only sort, select or format what comes in. After a command a rule or Allow for
This Chat allowed, only a pipe may follow (`npm test; Get-Content x` asks). This is a strict reading
of what the command says, not a lock. A command you allow can run what's in the folder: `npm test`
runs the folder's own scripts, which Copilot may have changed first, so allow only programs you'd
let run on whatever's there. When a request that Auto, a rule or a kept command would answer asks
anyway, the chat says why.

**Where Copilot's shell is.** The Chat Place doesn't count on Copilot's shell going back to the
chat's folder between commands. Changes of folder inside the chat's folder are followed, so paths
are checked from wherever the shell may be, in a command you allow by hand too. Once you allow by hand a command that may have moved it somewhere not followed
(cd .., `cd $HOME`, a script, iex, anything in `{ }` or `$( )`, or one of PowerShell's own commands
that doesn't only read or change files), commands in that chat ask again
until you use Restart Copilot; file changes, which name their full path, are still allowed in Auto.
Commands that only start another program don't count, so `git commit -m "fix(parser): x"` and
`npm test 2>&1 | Select-Object -Last 20` leave things as they were. On Windows a program named by
its path counts only if it's there as named, with `.exe`, `.cmd` or `.bat`, and no `.ps1` of the
same name beside it, since PowerShell could otherwise run a script.

**Restart Copilot** (Alt+S), a button in Chat, Chat Settings, Chat Permissions (Ctrl+Shift+H) for a Copilot chat,
is the way out of all that without closing The Chat Place. It stops Copilot and what Copilot
started, for every chat, as they share one Copilot, and commands stop asking because of a shell
that may have moved or a program that never ended. If another Copilot chat is running a turn or a
program, or this chat a turn, it warns you first, saying how many, with No the default. Copilot
starts again, afresh in each chat's own folder, when a chat needs it: at once for the chat that's
open. Your rules and kept commands ask once after that, as in any chat opened again.

It relies on Copilot asking about every command: commands your own Copilot settings
already allow never come to The Chat Place at all. None of this is offered on a computer where
your organization has installed GitHub Copilot policy (in `C:\ProgramData\GitHub\Copilot\policy.d`,
the registry's `Software\Policies\GitHub\Copilot`, or `/etc/github-copilot/policy.d`): there
each request asks. Use Auto only in a folder that's backed up or under version control, and not
with files you haven't checked: instructions hidden in a file Copilot reads could steer what it
changes there.

**Chat Permissions** (Ctrl+Shift+H) for a Copilot chat started here shows its mode, with Change,
the commands allowed for it, to remove, your rules, and what was answered for you since Copilot
started, newest first.

A Copilot chat started here can be in an agent conversation, and Send Reply to Another
Chat can send a reply into it. Usage and Context (Ctrl+Shift+U) says how full a Copilot chat's
context is (once Copilot has answered in it here), how many premium requests the chat has
used, and your account's chat-message, premium-request and completion allowances. The
account report is shared across your Copilot chats. To get it, The Chat Place runs Copilot CLI
briefly in the background; that starts no chat and uses no request. If your CLI can't provide the report,
Usage and Context says so. A chat started here is kept in The Chat
Place's own list in `provider-sessions-copilot.json`, beside `sessions.json`. A chat that's answering says working, even while Copilot runs a command, and is
announced once when its answer is finished. After 10 minutes with no activity it adds "no
activity from Copilot for 10 minutes", and after 2 hours it's shown as status unavailable (Copilot
may have been closed partway through); one waiting for your permission stays needs you for up to a day, then is shown as status
unavailable ("waiting in Copilot for over a day"). Sessions started in Copilot CLI in a terminal are listed as terminal sessions.

### Passing replies between chats

- **Send a reply to another chat (Chat, Send Reply to Another Chat, Ctrl+Shift+E).** Pass
  what one agent said to another, for example so Codex can review what Claude built, or so
  Claude can answer Codex's review. It sends the selected reply in the messages list, or the
  latest one if a message of yours is selected. Choose the chat it goes to: any of The Chat
  Place's own chats, Claude, Codex or Copilot, other than this one (desktop app, terminal and
  hidden chats aren't offered), or, at the end of the list, New Claude chat, New Codex chat or
  New Copilot chat (Copilot only with its preview on in Settings). A new
  chat opens New Session with the message as its first message, the folder of the chat the
  reply came from, and the title "Forwarded from" that chat; choose its permission and model
  there, then start it. The message starts with a line saying which agent wrote it and in
  which chat, so the agent reading it knows these are another agent's words, not yours. Read
  it and change or add to it in the Message box (Enter there starts a new line), then press
  Ctrl+Enter, or Enter in the list, to send it. The Chat Place goes to that chat and sends it
  as if you'd typed it: queued if that chat is working, and after Codex or Copilot has got the
  chat ready if it wasn't (going to another chat before then leaves it unsent, in that chat's reply box).
  If it can't be sent, it's left in that chat's reply box. Changed to start with a Codex chat
  control (`/compact`, `/model` and the rest), or with `/compact` for a Muse Code chat, it's done as in that chat's reply box, with
  anything below it left there. While the chat it comes from is
  still working, the dialog's title says so: the reply may be a step on the way. The chat it
  came from is first in the list next time, so sending the answer back is Ctrl+Shift+E then
  Enter. It's also on a reply's menu in the messages list (Applications key). A forwarded
  message is only ever a message: it can't answer a question or approve anything, which still
  comes to you.
  - **Just send it, or start an agent conversation.** Under Send to, **Just send it**
    (Alt+J) is chosen; **Start an agent conversation with both chats** (Alt+C)
    instead makes the two chats an agent conversation (below), titled in **Agent conversation
    title** (Alt+I, the chat's title to start with). The reply goes as its first hand-off, the
    chat you sent it to answers first, and you approve each hand-off (change that with Session,
    Agent Conversation Hand-offs). With a new chat, New Session comes first. It can't be done
    with a chat that isn't one of The Chat Place's own, one already in an agent conversation, or
    while either chat is still working: then the option's name ends with
    "unavailable" and why. If the label line of the message is changed, what's sent is your own
    words rather than a hand-off.

### Agent conversations

- **Agent conversations (File, New Agent Conversation, Ctrl+Shift+G).** Two of The Chat
  Place's own chats, any of Claude, Codex, Copilot and Muse Code (or two of one), talk to each other in
  one conversation, with you in it. Choose each agent's chat: one of yours, keeping its
  history, or a new Claude, Codex, Copilot or Muse Code chat (with its permission, in a folder you
  choose; Copilot only with its preview on in Settings), and give each a role if you like
  ("Build the fix", "Review each change; don't edit files"). Each new Codex chat offers four
  permission choices: read-only or edits in its folder, with human or automatic approval
  review, as in New Session. Templates keep human review unless you explicitly choose
  automatic review. A new Muse Code chat offers New Session's four profiles, starting on Ask
  me (a template's reviewer on Read only), and Start asks first before Auto-review or
  Unrestricted. A new Copilot chat has one choice, "Asks you before it changes files or
  runs commands": Copilot asks you about each edit and command that its rules, Auto or a kept command doesn't
  answer, so a reviewer's role ("don't
  edit files") is up to it to keep, and to you when it asks. Kind of conversation fills in the roles, new chats'
  permissions and who goes first for a builder and reviewer, a second opinion, a debate,
  or plan and do. An optional third agent joins in turn: replies go from the first to the
  second, the second to the third, and back, and
  each agent is sent the replies it missed along with the one passed to it. Choose how
  replies go across, who answers first, and write the opening message. The conversation is
  one row in the session list (Provider "Claude + Codex", Kind "agent conversation"); its
  member chats leave the list, and Session, Agent Conversation Members goes to any of them.
  Loaded, its messages list has every agent's messages in order, each starting with who said
  it ("Codex: ...", "You, to Claude: ...") and the relay's own lines ("Relay: Claude's reply
  passed to Codex.", with what went if you changed it on the way, and why the relay
  stopped). What you type goes to the agent whose turn it is; start it with @ and a
  name ("@Codex check the tests"), or the name and a comma ("Codex, what's broken?"), to
  choose, or "@all" for every agent. Each agent is told once, at
  the start, who else is in it, that their messages aren't yours, and to end its reply
  with DONE when they all agree the work is finished.
  - **Approve each hand-off** (the default): when an agent answers, you hear its reply, and
    it waits to go to the other agent. Usually you just type your next message: it goes to
    that agent with the waiting reply ahead of it. Ctrl+Shift+E is for passing the reply on
    without adding anything, or reading and changing it first. The row says a reply is
    waiting.
  - **Automatic**, once turned on in Settings: replies go across by themselves, up to a turn
    limit (6 exchanges unless you choose another, here or with Session, Agent Conversation
    Hand-offs, one dialog for how replies go across and the limit). Approving what an agent asks doesn't stop it; it pauses, with the last reply
    waiting for Ctrl+Shift+E, when you refused something or a request went unanswered. It
    stops when a turn fails, and you hear why; your next message goes back to that agent.
    Sending a message, or handing a reply on, starts it again with a fresh count.
  - In either mode, the relay finishes when an agent says DONE after the others have replied
    since your last message, or the replies start repeating. The last reply still waits for
    Ctrl+Shift+E (a reviewer's DONE comes with its findings), but the row doesn't need you
    for it.
  - A reply given before background work (a build, say) is handed on when it's given.
  - Writing to the agent a reply is waiting for sends that reply too, ahead of your words,
    and so does "@all". Writing only to the agent that sent it sets it aside (you hear so):
    you've carried on with that agent instead.
  - **Stop** (Ctrl+Period) stops every agent and the relay; a waiting reply isn't passed on,
    a message that hadn't gone comes back to the reply box, and your next message goes to
    the agent you stopped. **Turn Status**
    (Ctrl+Shift+T) says what each agent is doing, the count, and who your next message goes
    to. **Usage and Context** (Ctrl+Shift+U) lists each agent's context and each provider's
    limits, including Copilot account allowances and each Copilot chat's premium requests used.
  - The relay also stops when the agents are only thanking each other. Session, Agent
    Conversation Hand-offs can make automatic mode say only when it stops or needs you, and
    asks first if Claude or Codex is near a usage limit. Copilot's account allowance is shown
    in Usage and Context, but automatic hand-offs don't check it: check it before enabling
    them, since each Copilot turn uses premium requests from your plan.
  - The relay's own lines are one line each in the list; Enter reads exactly what was sent
    (the setup each agent got, or the reply as it went).
  - A reply passed on ends with the files its agent changed in that turn, so a reviewer
    knows what to look at. For Copilot, these are read from its log when the turn ends.
  - Questions and requests needing human approval come to you, from each agent, through Answer
    (Ctrl+Shift+A). Codex uses its selected approval reviewer; Copilot asks you, apart from what its rules, Auto or a kept command answer. A message from one agent can
    never answer or approve anything for the other. Rename (F2), Properties (Alt+Enter) and
    Delete (Shift+Delete) work on the row; deleting it keeps both chats and their histories
    and puts them back in the list. A member chat can't be deleted while it's in a conversation.
  - **Each agent's own chat, and getting back.** The conversation's row shows every
    agent's messages together. Each agent also keeps a chat of its own, which isn't a
    row in the session list while it's in the conversation. To open one, choose
    **Session, Agent Conversation Members**, arrow to the agent and press Enter. You
    hear whose chat it is: "Claude 1's own chat, in Uploader fix." To get back, choose
    **Session, Agent Conversation Members** again from the chat's messages or reply
    box. Its first entry, **The whole conversation**, is already selected, so Enter
    takes you back to the conversation and selects its row. The agents follow, in
    order, with the chat you're in marked "(you're here)"; choose another agent to go
    straight to its chat. The session list's highlight stays on the conversation's
    row, so Enter on that row takes you back too. While you're in an agent's own chat,
    Properties (Alt+Enter) and Turn Status (Ctrl+Shift+T) also say which conversation
    it belongs to.
  - **Changing an agent's model or effort.** On the conversation, **Chat, Chat Settings,
    Change Model** and **Change Effort** first ask which agent ("Model for which
    agent?"), listing each agent's name, chat title and current setting. Choose one,
    and that agent's usual model or effort list follows. When only one agent can take
    the setting, the question is skipped. Copilot agents are offered for model only.
    In an agent's own chat, the commands change that agent directly. Each provider
    keeps its usual behavior for a running turn, and the message says when the change
    takes effect. Properties on the conversation lists each agent's model and effort.

### Speech, announcements and notifications

- **Announcements.** When the open session gets a new reply, or one of The Chat Place's sessions
  finishes a turn, or any listed session stops working, it's announced through your screen reader
  (or a system voice when no screen reader is running) and put on the status bar. Settings (Ctrl+Comma) chooses full (the whole
  reply), summary (the session's name and the first sentence) or silent (status bar only), whether
  every listed session is announced or just the open one, and the speech route; its Reading
  messages group chooses whether full messages open as a formatted page or plain text.
  Ctrl+Shift+R repeats the last announcement, or says "No announcement to repeat yet." before there's
  been one.
- **Sounds.** Off until you turn them on, in Tools, **Sounds**. They let you hear what a chat is doing
  without tool activity on: a soft tick for each tool that runs, a soft settling chord when a file
  changes, a faint hum after 20 quiet seconds of a turn still working, and sounds for a message sent,
  queued, steered into the turn, taken in, sent from the queue or removed from it, Ask Aside's
  answer, a reply finishing, another chat finishing, an agent conversation handing one agent's
  reply to the next by itself, a chat needing you, your answer to it going,
  a failed or stopped turn,
  service trouble, compaction, a usage warning and a message from another session. Each event can
  have another sound, your own 16-bit WAV (up to 30 seconds and 5 MB, copied into the scheme's own
  folder inside the data folder's `sounds` folder, so backups carry it and deleting the scheme
  deletes it), or none. The dialog also chooses the volume (80% to start),
  the scheme (Glass, Soft bell, Wood or one of your own; **Scheme Actions** (Alt+A) makes, copies,
  renames, deletes, resets, exports and imports schemes as `.tcpsounds` files, and **Browse Gallery**
  (Alt+B) lists shared schemes to add, for now Essentials and River Voicing Glass), which chats make the tool tick (**Tool sounds play for**)
  and which make the other sounds (**Other sounds play for**); the open chat always makes them all,
  and your answer to a chat that needed you always plays. Help, **Sound Tutorial** lists the events by name: Space or
  Enter on one plays its sound in the scheme you use, even with sounds off or muted, and says
  "No sound" for an event without one, or that its file is missing (and plays the built-in sound,
  as the event would). The **Sound Tutorial** button in Tools, Sounds (Alt+U) opens it too, playing
  the scheme and volume showing in Sounds, changes not yet kept included. **Mute All Sounds**
  (Ctrl+Shift+X, or Tools, Mute All Sounds; Sounds has no mute of its own) silences everything at once. A sound adds to what's said or on the status bar, and never replaces it. Sounds that
  happen on their own hold back during a presentation or a full-screen program on Windows, but not
  under Do Not Disturb, which Windows doesn't let apps detect: use Mute for that. Windows plays its
  own sound with each notification, so you can hear two; **Disable Windows sound for The Chat Place's
  notifications**, off to start, leaves Windows' out.
- **Which voice speaks.** On Windows, Automatic (the default) speaks through JAWS or NVDA,
  whichever is running, in your screen reader's own voice and rate. NVDA needs nothing extra: The
  Chat Place ships NV Access's NVDA Controller Client. A system voice is used only when no screen
  reader is running in your Windows session. If one is running but can't be reached (or takes
  more than 3 seconds to answer), The Chat Place doesn't talk over it in another voice. Instead,
  the status bar shows the announcement with the reason beside it, a Windows notification says
  announcements aren't being spoken (unless notifications are off), and Settings shows a Speech
  problem box after the speaking rate. Each new reason is reported once, until speech works
  again. Nothing is spoken through a screen reader while Windows is locked. Choosing JAWS or NVDA in
  Settings only decides which is tried first when both are running. On a Mac, Automatic speaks
  through VoiceOver when it's running, else a system voice.
- **Which voice speaks on Linux.** Automatic, or "Orca, or a compatible screen reader", speaks
  through Orca when it's running, in Orca's own voice and rate, on its braille display too. Orca 49 and later take every
  announcement through their D-Bus remote controller (`PresentMessage`), whatever window you're
  in. Orca 45.2 to 48 take them only from the active window, so The Chat Place sends them as
  notifications from its window while you're in it; while you're in another window, they're
  spoken by speech-dispatcher, the speech server Orca uses too. speech-dispatcher says one
  thing at a time, so that voice never talks over Orca, and Orca's next words cut it off. Another
  screen reader that answers Orca's D-Bus service in its place, as Linda does, takes
  announcements whatever window you're in, in its own voice and rate. With none running, Automatic is a
  speech-dispatcher voice; Settings lists the voices in your
  language, and the rate. Help, Report a Bug says which way the last announcement went.
- **Answers to what you do are spoken too**, briefly and without cutting off your screen reader:
  "Tool activity shown in Build.", "Message copied.", and so on (unless announcements are set to silent).
- **Your own message is read back when it's sent**, so you hear what actually went to the selected provider,
  and where: "Sent to Hub probe: Fix the build." During a turn it's "Queued for Hub probe: …",
  and when the queued message goes out you hear only "Sent your queued message", not the
  message again. It follows the announcement level: at full, the message up to about 300
  characters, then "… and 412 more words"; at summary, its first sentence; at silent, nothing.
  Markdown is read as words: a code block is "Code block omitted", and headings and list items
  are read as separate sentences. Turn it off in Settings with "Read your own messages back when
  they're sent" (Alt+M), and you hear just "Sent. Hub probe is working."
- **Notifications** while you're in another window: when one of The Chat Place's own
  sessions finishes a turn, fails or needs you (a permission or a question), when a desktop app
  session starts needing you, and when the loaded session finishes. Choosing one brings
  The Chat Place forward with that session loaded. Settings, Windows notifications (on a Mac
  and on Linux, Notifications) chooses every finished turn of its own sessions (the default), only when a
  session needs you, or off. While you're in The Chat Place (or one of its dialogs), the
  announcement is enough and none are shown.
  - On Windows they're ordinary Windows notifications from The Chat Place's icon in the
    notification area: read by your screen reader, and quiet under Do Not Disturb. Choosing the
    icon itself brings The Chat Place forward.
  - On a Mac they're macOS notifications, in Notification Center and under Focus like any other.
    macOS asks once whether The Chat Place may send them (System Settings, Notifications changes
    that). Each one remembers its own session, so choosing an older one still opens the right
    session.
  - On Linux they go to your desktop's notification server (GNOME's, KDE's, or any other that
    follows the freedesktop.org standard), which Orca reads. Choosing one opens its session, as
    on a Mac, where the notification server supports it.
- **The status bar** (F6, or Ctrl+9) has parts, as in QuickMail, and Left and Right move between
  them: what was last said, then the loaded session and what it's doing (read-only text), then
  buttons that appear when there's something to act on: how full the context is (Usage and
  Context), how many sessions need you (goes to the first), and an available update. Tab leaves
  the status bar. Your screen reader's read-status-bar key reads all the parts.

### Usage, Turn Status and Properties

In Tools, Usage and Spending (Ctrl+Shift+4), **Check Codex now** (Alt+X) reads your ChatGPT
limits without opening a chat or sending a message. It is available when Codex is enabled.

- **Usage and Context** (Ctrl+Shift+U, Tools menu) opens a list to read with the arrow keys: first
  how full the loaded session's context is ("Quiet one: Context 62% full: 124,000 of 200,000
  tokens"), then how much of a Claude or Codex chat's input came from the cache, then each of
  your plan's usage limits on a line of its own. In Express it's for the chat you're on, and so
  are Turn Status, Answer and Stop. When something isn't known
  yet, the line says so. Copy (Alt+C), or Ctrl+C in the list, copies the selected line, and Copy
  All (Alt+A) copies every line; Escape or Close (Alt+L) closes it. The context comes from the token counts of Claude's latest
  reply (the percentage only once the window's size is known: Claude Code reports it for a model
  when one of The Chat Place's sessions runs a turn on it, and a session past 200,000 tokens has the
  1,000,000 window), and the limits are as the latest turn reported them ("5-hour limit 8% used,
  resets at 10:00 AM.", then "Weekly limit 34% used, resets on Friday at 9:00 AM."). Once a Fable
  turn has run, "Weekly Fable limit" is listed too, from the latest Fable turn, since turns on
  other models don't report it. It's said once, unasked, when the loaded session's context passes 80%, when a limit passes
  90% or is reached, and when Claude Code compacts a conversation (the messages list shows
  "Conversation compacted" too). A turn that fails on a usage limit says so in plain words,
  with when it resets. For a Claude chat started here, lines after the context line say what
  fills it, as Claude Code reported when the chat's latest turn in this run of The Chat Place
  ended ("System prompt: 2,362 tokens", "MCP tools: 608 tokens (loaded when needed)", "Skills:
  9,056 tokens", "Messages: …", "Free space: …"). The turn asks Claude Code for them
  (`get_context_usage`) as it ends, waiting at most a second and a half; if Claude Code doesn't
  answer, the lines are left out.
  For a Codex chat, the same command reads current ChatGPT account limits in the
  background, including used and remaining percentages and reported reset times.
  Limits are shared across your Codex chats. Missing values are shown as not reported.
  Codex chats started here also show the latest reported model request's input, output
  and total tokens, separately from cumulative usage. When Codex reports its
  context window, the latest request's percentage appears here and in the status
  bar; at 80% The Chat Place warns once until the next compaction. After an owned Codex
  turn ends, The Chat Place checks account limits in the background and warns at 80% and
  100%, once per allowance and reset window, without interrupting read-back. These values become
  available only after this connection receives a usage report. Missing windows
  stay not reported; The Chat Place never substitutes Claude's counts or model defaults.
- **Turn Status** (Ctrl+Shift+T) says how long the provider has been working on the current turn and
  what it last did, and how far along the loaded chat's task list is when available. For Claude
  chats, it also reports background work still running, and whether Claude Code is retrying a
  request ("Claude is retrying: the service is overloaded, attempt 2 of 10."). There's no
  time limit on a turn; Stop (Ctrl+Period) ends it, along with anything it started, such as a
  build. In a Claude, Codex or Copilot chat you hear "Stopping.", then "Fix the build: stopped."
  The chat isn't moved to the top of the list or marked as new, its row says "idle: stopped", and it isn't counted as
  needing you. A turn that ends for a reason you didn't ask for (the AI's program closing, a
  charge refused, an error) says the turn failed, and needs you. If Codex still hasn't
  stopped about 20 seconds later, you hear "Fix the build: Codex hasn't stopped yet. Press Stop
  again to check."
  Once the chat has a turn somewhere else, such as in a terminal, its row no longer says "stopped".
- **Properties** (Alt+Enter, Session menu, or the session's and the message's context menus; Option+Return
  on a Mac) opens a list of "Property: value" lines, read and copied like Usage and Context. In the
  session list it's the selected session; in the messages, the selected message; anywhere else,
  the loaded session. A session's lines are its title, provider, kind, folder, status, when it started and
  was last active, the model of its latest reply (for supported chats started here, the model, effort
  and permission mode chosen), how many messages, your messages, the provider's replies, tool calls,
  links, code blocks and changed files it has, how many subagents (Claude chats), how far along
  the task list is, how full its
  context is, how many times it was
  compacted, its groups, Remote Control, whether it's archived or hidden, its session and desktop
  app IDs where available. Claude chats also show the transcript file and size; Codex history
  comes through its API. Complete history is read for the message counts, so the counts
  don't depend on Show Tool Activity. If that takes a while, pressing Alt+Enter on that
  chat again, or on another of the same AI's, says it's still being read; other AIs' chats
  aren't held up. A message's lines are who it's from, its date and time,
  its position in the list ("12 of 40"), its lines, words and characters, its links and code
  blocks, and its ID.

### Organizing and exporting

- **Rename a session** (F2, Session, Rename Session, or the session's menu). One of The Chat
  Place's own sessions is renamed outright. A desktop app session's new name shows only in The
  Chat Place, since its files are never changed: it's kept in
  `%APPDATA%\TheChatPlace\titles.json` (on a Mac,
  `~/Library/Application Support/TheChatPlace/titles.json`), and the desktop app keeps its own
  name for it. Renaming
  it to nothing (clear the box) goes back to the desktop app's name.
- **Hide or delete a session.** **Delete** (Session, Hide Session) takes the selected session out of
  the list without changing it, and says, for example, "Hid Fix the build. To bring it back, check Hidden under Show
  in Filter Sessions (Ctrl+Shift+V), then choose Session, Bring Back Session." **Shift+Delete**
  (Session, Delete Session Permanently) deletes one of The Chat Place's own sessions for good,
  whatever the filter, hidden or not: after you confirm (No is the
  default), its conversation is deleted from the computer and it leaves the list, its groups and
  the hidden list. A Claude chat's transcript is deleted; a Codex chat is deleted through Codex
  itself, along with any subagent chats it started, even if it's archived or its folder has
  gone. The Chat Place also deletes what it saved for a Codex chat: its task list, its Allow for
  This Chat rules and its automatic review history. A Codex chat Codex no longer has (deleted
  already, say) just leaves the list, and "was already gone" is said. If Codex doesn't answer,
  the chat stays, and can't be sent to until you delete it again, which finishes the job. A
  Claude chat waits while it's working, here or in a terminal; a Codex chat is refused while
  it's working here (The Chat Place can't see the Codex app or a terminal using it).
  Desktop app sessions can only be hidden; delete those in the desktop app. A restored or kept chat
  can be deleted: that deletes only The Chat Place's copy. Its favorite messages are kept, and the
  question says how many.
  On a Mac laptop these are Fn+Delete and Fn+Shift+Delete (the forward-delete key).
- **Groups**, like groups in Claude on the web: **Ctrl+G** (Session, Add to Group) puts the
  selected session in a group, or a new one; Session, Remove from Group takes it out; Session,
  Manage Groups lists your groups with how many sessions each has, to make, rename or delete
  them (deleting a group never touches its sessions). A session can be in several groups, and
  its row says which ("…, group Work"). The Chat Place's groups are kept in
  `%APPDATA%\TheChatPlace\groups.json` (on a Mac,
  `~/Library/Application Support/TheChatPlace/groups.json`); the desktop app's files are never
  changed.
  The **desktop app's own groups** show too: under Group in Filter Sessions, in each session's row,
  and in Add to Group. They're read from the desktop app's settings each refresh, so a change
  there shows here; they're changed in the desktop app. Adding one of The Chat Place's sessions
  to a desktop app group keeps a Chat Place group of the same name, shown together with it.
- **Export** (Ctrl+E, File, Export Session) saves the selected session's conversation,
  or the loaded one's, to a file: **Markdown**, a **web page** (formatted like the full-message
  view, nothing fetched from the internet) or **plain text**, chosen by the Save as type list
  or the file name's extension. Each message is a heading ("Claude, 10:43") and its text as
  written, with the message's own headings moved down two levels so the file's outline stays
  session, message, section. Tool activity is included when Show Tool Activity is on. It
  starts in Documents, named after the session and the date, works in the background (a long
  session never freezes the window), and says where it saved; the status bar keeps that to read
  back. Headings carry the time, and the date whenever the day changes.
- **Export Chats** (File menu, Alt+F, H, #461) exports many chats at once. It
  lists the chats the session list shows that have a history (found off the
  window's thread), newest first (hidden ones only when the filter lists them), each
  row "Export:" or "Skip:" in its own text (title, AI, folder, last active), none chosen to begin
  with: Space switches a row, Select All and Select None do every one, and the button says how
  many ("Export 3 Chats"). A **Format** choice (Markdown, Web page, Plain text) is in the same
  dialog; a folder dialog follows. Each chat becomes its own file, made and named as Export
  Session makes it, following its own Show Tool Activity setting; a name already taken, by a
  file or another chat in the export, gets a number, and nothing is replaced (files are created
  exclusively). It runs in the background with "Exporting chats: N of M" in the status bar;
  choosing it again offers to stop it. It ends with a message box: how many were exported, to
  where, and any that couldn't be (one failing doesn't stop the rest; a failed write leaves no
  partial file). Quitting during one asks first, and stops it before the next chat. The format and
  folder are offered again until the app closes.
- **Back up** (File, Backup, Back Up Now) saves your AI chats, memory and settings in one zip in a
  folder you choose, preferably on another drive or a cloud folder: Claude Code's
  conversations, memory, instructions, settings, skills and plans, the desktop app's Code and
  Cowork session lists, Codex's conversations, databases (also where `sqlite_home` or
  `CODEX_SQLITE_HOME` moves them), memories, rules, settings and `~/.agents/skills`, Copilot
  CLI's sessions and settings (its `config.json` only if it holds no sign-in token), and The Chat
  Place's own folder. Signing in on a new computer
  brings none of these back. Sign-ins, caches, logs and reinstallable plugins are left out, and
  each database is copied with SQLite's own backup, so a chat that's running doesn't spoil it.
  The zip has a `manifest.json` listing every file with its size and SHA-256, where each folder
  came from, what was left out and anything that couldn't be read. It's written under a
  temporary name and renamed only after it reads back correctly, and never replaces an earlier
  backup. After the folder it asks for an optional **passphrase**, typed twice: with one, the
  checked backup goes whole, as `backup.zip`, into a zip whose one entry is AES-256 encrypted
  (WinZip's kind), so file names and folder paths are hidden too; 7-Zip, WinZip or Keka opens it,
  Windows' zip folders and Archive Utility can't. The passphrase is never stored, so a forgotten
  one means a lost backup (#435). Checking one decrypts it to a private temporary folder, deleted
  afterwards. It works in the
  background, taking no focus, with its progress in the status bar (Ctrl+9; Check Backup shows
  only that it's checking); choosing Back Up Now again offers to stop it. Back Up Now, Check
  Backup and Restore from Backup each end with a message box saying what happened; a scheduled
  backup is announced (not when announcements are silent) and kept in the status bar. **Check Backup** (File, Backup) reads a
  backup back, asking for the passphrase of an encrypted one, and
  checks every file against its manifest. The last folder and backup are kept in
  `backup.json` in The Chat Place's folder. **Backup Schedule** (File, Backup, #437) backs up every
  day or week to a folder you choose, keeping the number of this computer's backups you set (5 by
  default). Older ones are pruned only after a complete backup checks out, and only unencrypted
  backups whose manifest names this computer's id (by hand or scheduled); a folder on the same
  disk is allowed after a question. It runs while the app is open (checked every ten minutes and two
  minutes after starting). A failure, such as an unplugged drive, is announced at most once a day
  and retried after an hour. Scheduled backups can be **encrypted** (#442): the passphrase,
  typed twice in Backup Schedule, is kept by the system (DPAPI on Windows in
  `backup-passphrase.dpapi`, the login keychain on a Mac, the Secret Service through
  `secret-tool` on Linux), never in `backup.json` or a backup; a missing passphrase fails the
  backup rather than writing it unencrypted, and turning encryption off deletes it. Scheduled
  backups are remembered by path and size, so encrypted ones can be pruned too. **Restore from Backup** (File
  menu, #436) checks a backup (asking for its passphrase), then lists its chats, each one
  "Restore:" or "Skip:" in its own text (Space switches it; Select All, Select None), under how
  many chats it holds for each AI and from which computer (#450). Restore keeps the chosen ones
  as read-only **imported chats**, in the groups and hidden state the backup's Chat Place had for
  them (mapped by their old keys; a same-named group is used or made), in
  `imported/` in The Chat Place's folder: each one's history as JSON, whichever AI it was with,
  so none needs its provider afterwards. Claude and Copilot histories are read straight from the
  backup; Codex's through the Codex app-server, started against a temporary copy of the backed-up
  profile with no sign-in, never your own. Identity is provider, native id and the source
  computer's id, so restoring again updates rather than duplicates. Imported rows are their own
  backend (`provider "imported"`): they can be read, found, exported and their changes listed,
  never sent to, resumed, forked or linked, and Delete Session Permanently removes only The Chat
  Place's copy. Nothing is written to any provider's folder. Claude Code deletes conversations older than its
  `cleanupPeriodDays` setting (30 days by default), which includes chats started here; set a
  larger number in `~/.claude/settings.json` to keep them.

### Links, Remote Control and other computers

- **Copy Session Link** (Ctrl+Shift+L, Session menu, or the session's menu) copies a link to the
  selected Claude session (not yet for Codex or Copilot chats), to paste into a note, an email or another session. A list offers the links that
  apply, best first; Enter on the first copies a Markdown link, `[Title](thechatplace://session/…)`,
  that opens the session in The Chat Place. Below it are a desktop app session's Open in Claude link
  (`claude://…`) and, for one of The Chat Place's sessions on Remote Control, its claude.ai address,
  each as a Markdown link and then as the bare link. What was copied is said. Following a
  `thechatplace://` link (from a note, Win+R or Terminal's `open`, a link in a message's formatted
  view) brings The Chat Place forward, starting it if it isn't running, selects the session, loads
  its messages and puts you in them, as choosing it yourself does. If the list's filter or search
  leaves the session out, the filter widens only as much as it takes and says so ("Including
  archived chats, to show Fix the build."). A link only
  ever finds a session, as Enter on it does: it never sends a message, runs a turn or changes a
  conversation, and anything that isn't exactly a link to a session gets "That link isn't one The
  Chat Place knows." A session's link uses the id that lasts: the Claude Code session id for The
  Chat Place's own sessions, the desktop app's `local_…` id for its Code and Cowork sessions. On
  Windows the installed copy registers `thechatplace://` for your user account
  (`HKEY_CURRENT_USER\Software\Classes\thechatplace`) when it's installed and at start, and
  uninstalling removes it; the portable copy and a source run never register. On a Mac the app
  declares the link type itself. When The Chat Place is already running, the copy a link starts
  hands the link over (as a small file in its own data folder, `links`, taken within a second) and
  closes.
- **Remote Control.** Settings can turn on Remote Control for The Chat Place's sessions, and
  **Session, Remote Control** turns it on or off for one session (or back to the Settings
  default). It's never on in a chat on API credits, whatever Settings says; there Session,
  Remote Control says it isn't available. A session on Remote Control can be reached from
  claude.ai and your other devices while a turn runs, and for a while after it (#118): its
  Claude Code process is kept open, idle, for the hours Settings says ("Hours a Remote Control
  chat stays online", 3 at first, 0 to 24; 0 keeps none online), counted again from the end of
  every turn. A change to the hours counts at once for a chat already online. A message sent to it from claude.ai or the Claude app meanwhile
  runs here as a turn of its own, checked as one you send is (never on an API key, never on
  usage credits), and its reply is announced as "<chat> replied over Remote Control". While it's
  online its row is idle and says "Remote Control, online until 9:30 PM", and Turn Status and
  Properties say so too. A chat kept online takes one of the places Settings allows for chats
  kept open ("Claude chats kept open at once", 3 at first); with none free, it goes offline
  after its turn as before, and a chat with a check Claude set takes the place of one that's only
  online, which goes offline. Turning Remote Control off for it, in Session, Remote Control or
  Settings, takes it offline at once, and so does Stop, which says "<chat> is offline now."
  (Remote Control stays on for its next turn); quitting or installing an update takes every
  chat offline without asking. Anything
  Claude started in the chat (a dev server, say) ends when it goes offline, as the process's
  job ends it. The computer has to stay awake, with The Chat Place open. After that, it shows as
  offline until its next turn. The same Remote Control session is joined every turn, and
  Session, Remote Control copies its claude.ai address. Its name there is the chat's title with
  " (The Chat Place)" added (`claude_cli.remote_control_name`), so a list of Remote Control
  sessions can tell it from a desktop app session: Claude Code reports both with the same origin
  and has no tag for it. claude.ai takes the name when the Remote Control session is made and
  keeps it when it's joined again (checked with Claude Code 2.1.331), so a chat already on Remote
  Control before 0.6.7 keeps its old name there. Turning it on copies the conversation to claude.ai,
  where it stays (turning Remote Control off, or deleting the session, doesn't remove it;
  archive it on claude.ai). While a turn runs, anyone signed in to your account on claude.ai
  can type into it or answer its questions; a question answered there is cleared here.
  It's also on the session's menu (Applications key). A session on Remote Control says so in
  its row and heading, and matches On Remote Control in Filter Sessions (with only the
  Settings default on, a Chat Place session's row says so once it has connected). For a Claude
  desktop app session, Session, Remote Control offers to open it in the desktop app, where its
  Remote Control is turned on, or to continue it here as a copy with Remote Control on from the
  first turn; The Chat Place never changes the desktop app's session itself.
- **Messages from other sessions.** Claude can send a message to another Claude Code
  session when you ask in your own words, for example "send the session called Mac Hub a
  message saying the build is ready". To reach one on another computer, both sessions need
  Remote Control on. A message from another session shows in the messages list as **From** and the
  session's name ("From Mac Hub: ..."), not as something you typed, and it's announced in
  any open session ("<chat>: message from Mac Hub", then the message). Other sessions reach a
  Chat Place session by its title, which stays the
  same every turn, so rename it to something they can find. On Remote Control its name has
  "(The Chat Place)" after its title, and it keeps the name it first had there. A Chat Place
  session can take a message during one of its turns. After a turn it stays online with
  Remote Control on (above; 3 hours at first), unless too many chats are kept open. Once it's
  offline, a message sent to it may not reach it. A message from another session to one that's
  only online between turns, or kept open for a check Claude set (with or without Remote
  Control), reaches it and starts a turn there. It shows as From and the session's name, is
  announced as a message from that session whether or not the chat is open, and its reply is
  announced as any reply is. One that arrives mid-turn joins that turn: a From row, announced
  only in the open chat. The answer gets back only if the session that asked is online too; if
  it isn't, the answer doesn't arrive here, and Claude may leave it for that session on
  claude.ai. (All checked with Claude Code 2.1.333.) A chat on another computer can't be read
  from here; only what its Claude sends back.

### What AI knows about you

- **What AI knows about you** (Ctrl+Shift+K, Tools, What AI Knows About You). Choose **Claude**
  or **Codex** in the Provider list (Alt+V). This is an inventory of local customization files,
  not an account-wide memory report or a list of everything active in a particular turn. Pick a
  kind, arrow through its items (each with its description), and Enter reads the file in a box
  you can move through by line. **Edit in Your Editor** opens the file in your own editor (on
  Windows, the program set to edit that kind of file, or Notepad); The Chat Place itself never
  writes to these files. Reload shows your changes; Show in Folder and Copy Path (Alt+P) find
  the file. While a provider's files are being read the lists say "Reading…", and if they can't
  be read they say so.
  - **Claude:** Claude Code keeps what it knows about you in plain files, and this lists them by
    kind: your instructions (`CLAUDE.md`, yours and each project's), the memories Claude saved
    for each project, your skills (including ones synced from your account), subagents, slash
    commands, output styles and settings. It includes the project-level ones in the folders your
    sessions work in. Not listed yet: what plugins add, `CLAUDE.md` files in a project's parent
    folders, `.claude/rules`, and an organization's managed settings.
  - **Codex:** `AGENTS.md` and `AGENTS.override.md`, Markdown files under its `memories` folder
    (not the summaries of past chats it keeps in `memories/rollout_summaries`), skills in your
    `.agents/skills` and Codex home's `skills` (including `.system`), saved `prompts`, and
    `config.toml`. It honors `CODEX_HOME` and includes instruction files, `.agents/skills` and
    `.codex/config.toml` in the folders your Codex sessions work in. It never reads Codex's
    sign-in, history or chat files. Parent folders, configured alternate instruction filenames,
    plugins and managed settings are not included; project configuration may require trusting
    the project in Codex.

### Sign-in, the user guide and bug reports

- **Muse Code sign-in** (Tools, Sign In, Muse Code) checks whether Muse Code is installed and
  reports its sign-in status. Status, error and installation notices use standard
  OK dialogs, as the other providers' sign-in commands do. Installation is a step you run
  yourself; the app does not run the installer. The same command helps you sign
  in and check again afterward. When sign-in is needed, it asks first, then
  shows the browser address and device code in boxes you can read and copy.
  **Open Browser** opens the sign-in page; **Cancel** stops waiting. The app
  checks the account again when sign-in ends. If Muse cannot report its account,
  it explains that it could not check and asks you to update Muse Code and retry.
  Stored API keys take precedence over browser sign-in and must be managed in
  Muse Code itself. Muse Code chats send only on your sign-in: before each message, Ask Aside
  or `/compact`, The Chat Place asks Muse Code which account it would use. If that's an API
  key, a service set up to need no sign-in, no sign-in at all, or something it can't confirm,
  nothing is sent and it says why. A message you sent goes back in the reply box.
- **Muse Code is a preview, off at first.** Turn on **Include Muse Code chats (preview; restart required)** in
  Settings (Alt+Q, on its Chats tab), save and restart. The option appears once Muse Code is installed (or while
  it's on, so it can be turned off); with it off, The Chat Place looks for nothing else of Muse
  Code's, and starts and reads none of it. Tools, Sign In, Muse Code still checks the
  installation and sign-in, and says how to turn the preview on. Muse Code support is
  contributed and maintained by Doug Lawlor.
- **What Muse Code needs, and where it's been tried.** Muse Code needs a Meta account, and
  its chats use your own Muse Code plan. The preview has been used on Windows. On Linux, the
  app's own code has found Muse Code, listed its chats and run a turn in Ubuntu, but the app
  hasn't been used there by hand. It hasn't been tried on a Mac, and signing in through
  Tools, Sign In, Muse Code hasn't been tried yet. A Muse Code version the app hasn't been
  checked with still works, with a warning that says which version it is.
- **Muse Code history.** With Muse Code installed and its preview on, its stored conversations appear
  automatically in the session list. **Filter Sessions** (Ctrl+Shift+V) with only Muse Code
  checked under AI lists only those conversations. Open one with Enter and read, copy, find or export its
  messages using the existing conversation controls. Conversations Muse Code
  started are read-only; reply in Muse Code.
  File, New Session offers Muse Code as the Provider to start a chat here.
  After Title, Model lists the models Muse Code offers, after Muse Code's default;
  Effort lists the efforts the chosen model offers, after the model's default (with
  Muse Code's default model, only the efforts every model offers); and Permission mode
  lists Muse Code's Read only, Ask me (the default), Auto-review and Unrestricted. Start
  asks you first, with No as the default, before Auto-review or Unrestricted. If Muse
  Code doesn't take the model or effort you chose, you hear that the chat started on its
  default instead, before your first message is sent. The chat streams replies, and each
  pending request is announced with its chat title, even while you read another
  conversation. It says what Muse Code would do and which tool is asking: run a command,
  read or write a file, connect to a site or a local socket, control a process, use a tool or
  take over computer use, for example "Muse Code asks to write src/app.py, using write_file".
  Press Ctrl+Shift+A in that chat to choose Muse Code's one-time Allow
  once or Reject for a request (Reject also ends the turn), or to answer its questions.
  For a question with choices, what you type in Your own answer is sent as your answer if
  you choose nothing, or as a note with your choice if you choose one. Your own answer can
  have several lines: Enter starts a new line, and Ctrl+Enter sends the answers.
  While a turn runs, Chat, Steer (Ctrl+Alt+Enter) sends what you've typed into it; if
  the turn ends just then, Muse Code refuses it and your message comes back to the
  reply box. Steer sends only text: files you've attached stay for your next message,
  and you hear so. Chat, Chat Settings, Change Model lists the models Muse Code offers the chat,
  with its own marked "(now)", and switches it from Muse's next model call, even during a
  turn. Muse lists some models an account can't use: if a turn then fails, you hear that
  the chat's model may not be available to you. Change Effort lists the efforts the
  chat's model offers, with the one it uses marked "(now)". Switching to a model that
  doesn't offer the chat's effort sets that model's default, and you hear which.
  Chat, Insert Command or Skill (Ctrl+/) lists the chat's Muse Code skills, with a
  search box, and puts the one you choose before your message as "/name ". A message
  starting with a skill's name runs that skill, with the rest as what you ask it; a
  name Muse doesn't list goes as ordinary text.
  **/compact**, listed first, compacts the chat's context instead of sending a message: send
  a message whose first line is `/compact`, and anything after it stays in the reply box. It
  works the same typed in Express's reply or in Send Reply to Another Chat. You
  hear "context compacted" when it's done, usually in seconds. Muse Code also compacts a chat by
  itself when it fills up. Either way, Muse Code keeps the messages from before, and The Chat Place
  reads their tool calls from Muse Code's own log, so Changed Files and the Commands tab still list
  the earlier file changes and commands, and Tools, Subagents its earlier sub-agents; a line after
  the earlier messages says so. For some older
  chats Muse Code can't give its log, and that line says their tool calls weren't kept;
  while a long log is still being read, or if Muse Code stops answering part-way, it says
  they may not all be listed;
  their earlier sub-agents are still listed, with how each went, as Muse Code says.
  Chat, Ask Aside (Ctrl+Shift+Y) asks Muse Code a quick question about the chat in a
  read-only side chat that never asks you anything; the question and answer don't join
  the chat. Muse Code keeps each side chat in its own list, so The Chat Place hides it
  from yours: Filter Sessions with Hidden checked under Show lists them.
  Chat, Attach Files (Ctrl+Shift+F) attaches files to your next message: Muse Code sees
  an image, and reads any other file wherever it is. You can attach several screenshots at
  once. Muse Code takes about 10 MB in one message, so if the images are more than that
  together you hear so when you attach them, and the largest are sent as smaller copies
  until they fit; your files aren't changed. A GIF, or an image that can't be made smaller,
  goes for Muse Code to open itself instead. Attachments are listed under the reply box,
  where Delete removes one. While images are being made smaller you hear so, and Stop then
  keeps the message from going. If a message is refused before it goes, your text and your
  attachments are put back; if it may have gone, the message comes back as it was sent, naming
  each image, but the images aren't attached again, so they aren't sent twice.
  A chat starts on the permissions chosen in New Session. Chat, Chat Settings, Change Permission
  Mode (Ctrl+Shift+O) switches it between Read only, Ask me, Auto-review and Unrestricted,
  and asks you first, with No as the default, before the two that don't ask you: with
  Auto-review an AI reviewer may approve restricted actions, and Unrestricted has no file
  sandbox and no approval prompts. In Unrestricted, commands can use
  anything your account can, including the sign-ins and passwords your computer has saved.
  Chat, Retry from Here (Ctrl+Shift+Z), also on the messages list's menu, makes a new
  chat of the history before one of your messages and opens it with that message in the
  reply box to change and send; the original chat is kept. Files aren't put back, and
  the copy keeps the chat's permission profile.
  Branch from Here, on the Chat menu and the messages list's menu, asks first, then
  makes a new chat through the whole turn of your message or Muse Code's reply, ready for
  your next message; the original is kept. Neither works on a message from before Muse Code
  compacted the chat, since the copy can't start inside the compacted part; choose one after it.
  Retry from Here on your first message after a compaction can be refused too, saying so, if
  the compaction left nothing for a copy to stop at, or if something before it isn't part of
  any turn or can't be read.
  Tools, Usage and Context (Ctrl+Shift+U) works for every Muse Code chat. For a chat started
  here it says how full the context is, such as "Context 5% full: 47,956 of 1,007,997 tokens,
  normal" ("nearly full" or "full" as it fills), and the last turn's tokens. A chat started in
  Muse Code itself says its context is known only for chats started in The Chat Place. Then
  come your Muse Code plan and whether it's active, and the 5-hour and weekly limits when
  Muse Code reports them.
  A Muse Code chat started here can be in an agent conversation (Ctrl+Shift+G), as an
  existing chat or a new one, and Send Reply to Another Chat can send a reply into it. Its
  replies are handed on like any other agent's; a request it makes is announced with the
  chat's title, and denying it pauses the hand-offs.
  A chat started in Muse Code itself is read-only here; to carry it on in The Chat Place, press
  Ctrl+Shift+N (File, Continue Here). The copy is a new Muse Code chat of The Chat Place's
  own, in the same folder, with the whole conversation so far, Muse Code's tool calls included.
  Model and Effort start the same as the original chat's, and Permission mode on Ask me; Start
  asks first before Auto-review or Unrestricted. The original is never sent anything and its
  conversation isn't changed, though Muse Code notes in its record that it was copied. A chat
  with a turn still running in Muse Code can be continued once that turn ends.
  A Muse Code chat's sub-agents are those of its workflows, named as Muse Code names them
  ("workflow-agent 2"), with the task each was given and its report. One Muse Code found had stopped
  unexpectedly says "Failed"; one Muse Code never said had finished, in a chat that's no longer
  working, says "Stopped". Their file changes are in Changed Files, marked with the sub-agent's name.
  For bigger jobs, such as reviewing a whole code base, Muse Code can start a workflow:
  several sub-agents that work in the background after its reply. You hear that Muse Code
  is working in the background; each sub-agent's permission request is announced like any
  other (Ctrl+Shift+A), and when the work is done Muse Code replies with the results and
  you hear that it finished. The conversation shows the workflow, whether it's still
  running, and each sub-agent's task. Meanwhile the chat's Status is Working, and Needs
  you while a sub-agent waits for your answer. A command Muse Code leaves running after its
  reply, such as a test suite, keeps the chat Working in the same way, and you hear that it's
  working in the background, until the command ends.
  Chat, Stop Background Task lists the chat's running background work by tool and
  command, asks before stopping the one you choose, and the turn carries on.
  Muse's **Ask me** policy prompts for restricted actions; safe actions can run without
  asking. Stop waits for Muse to confirm cancellation, and when a turn ends you hear
  whether it finished or stopped. Quitting The Chat Place stops the turns it's running in
  Muse Code chats, so it asks first while one is working, in the background too, being
  compacted, or waiting for you, and an update waits until it's done. On Windows, a command you allow runs in Muse's sandbox
  from Muse Code 1.4.24; with 1.4.20 it doesn't run, because Muse reports that its
  sandbox is unavailable. To update, run `muse` in a terminal: it updates itself.
  The sandbox runs commands as a separate Windows account, so an app shortcut installed
  only for you, such as the Python install manager's `python`, fails there with "Access is
  denied": make a virtual environment in the chat's folder and ask Muse to use
  `.venv\Scripts\python`. Git refuses the folder as "dubious ownership" until an
  administrator runs `git config --system --add safe.directory C:/path/to/folder`.
  That account has no Windows profile, so Git's usual Windows connection fails there
  before it reaches the site. Muse Code chats started here use Git's other connection
  (OpenSSL) instead, so `git clone`, `git pull` and `git push` over HTTPS reach GitHub and
  other sites. That's **Use Git's OpenSSL connection in Muse Code chats** in Tools, Settings
  (Alt+C; Windows only, shown once Muse Code is installed and its preview is on), on unless you turn it off. Turn it
  off only if your organization's certificates are in Windows alone and you run Muse Code
  chats Unrestricted, outside the sandbox: off, Git in sandboxed chats can't reach any site
  over HTTPS. A change counts from the next restart. The account also can't see your Windows
  Credential Manager, where `gh` and Git Credential Manager keep your GitHub sign-in, and The
  Chat Place doesn't pass that sign-in on: any command in any Muse Code chat could read it,
  not only Git. To use `gh` or push to GitHub from a sandboxed chat, set a `GH_TOKEN` of your
  own before starting The Chat Place, ideally a fine-grained token limited to the
  repositories you want; it reaches the chats as any variable does, and the AI can read it.
  Chat, Chat Settings, Chat Permissions
  explains a Muse chat's permissions. Deleting Muse chats here is not available yet.
  Signing in to Muse Code does not create a saved conversation.
  If Muse has no stored conversations, the filter explains that none were found;
  start a conversation in Muse Code, then press F5 to refresh the list. Pending
  or unavailable discovery is reported separately.
  Reading history does not resume a session or start a model
  turn, and background discovery never starts sign-in.
  History supports Muse Code 1.4.18, 1.4.20, 1.4.24, 1.4.25, 1.4.28, 1.5.0, 1.5.1 and 1.5.5; execution
  targets 1.4.24, 1.4.25, 1.4.28, 1.5.0, 1.5.1 and 1.5.5.
  Sending is unavailable if the human permission policy cannot be established.
  Muse Code updates itself. If it updates to a version the app hasn't been checked with yet,
  the app says once which version it is, and shows it in an empty Muse Code list, and Muse
  Code chats started here work as usual; if something fails, the app says why, and Help,
  Check for Updates may have a version of The Chat Place checked with it. If a version is
  known not to work with the app, the app says so and why: its chats are listed and read,
  and Stop and answering requests still work, but sending, Steer, a new Muse Code chat,
  Retry, Branch, Ask Aside, `/compact` and changing a chat's model, effort or permissions
  are refused before anything is sent, until Muse Code updates past it or The Chat Place
  is updated (Help, Check for Updates). If Muse Code changes its protocol
  altogether, the app says that version isn't compatible with this version of The Chat
  Place yet: chats listed before stay but may be out of date, new ones don't appear, and
  the Muse Code view points to Help, Check for Updates. Session status is shown as
  unavailable because stored history cannot establish what another Muse process
  is doing. If a refresh fails, previously listed chats and loaded messages stay
  available; press F5 to retry. Unsupported or shortened history is identified
  rather than presented as complete. If Muse Code gives no history for a chat, the
  chat says so and gives Muse Code's reason, and the app says it once. A history
  format that cannot be read safely
  must be opened in Muse Code. The Last message column shows a cached preview
  after a conversation has been read; it does not fetch every conversation in
  the background.
- **Claude Code sign-in** (Tools, Sign In, Claude Code) says whether Claude Code is signed in, to which plan and
  as whom ("Claude Code is signed in to your Claude Max plan as …"). If it isn't, it offers to
  sign in: `claude auth login` opens in its own window (a Terminal window on a Mac) and your
  browser shows Claude's sign-in page; when you've finished, The Chat Place checks again and
  says the result. If Claude Code isn't installed, or only an old npm install is, it says so,
  gives the install command, and offers to run Claude Code's native installer in its own
  window, then checks again once it's done. If Claude Code is there but can't be asked, it says
  why: no answer in 20 seconds, couldn't be started, too old (`claude update` fixes that), or
  what it printed. The Chat Place also checks at start-up and says so only if there's a problem.
  Your sessions are listed whether or not Claude Code is signed in (they're read from disk);
  only sending a message needs a sign-in.
- **Codex sign-in** (Tools, Sign In, Codex) says whether Codex is signed in to ChatGPT. If it isn't, or is
  using another credential such as an API key, it offers to run `codex login` in its own window;
  your browser shows ChatGPT's sign-in page, and The Chat Place checks again when it finishes.
  If Codex isn't installed or its status can't be read, the same item explains what is needed.
- **Copilot sign-in** (Tools, Sign In, Copilot) says whether GitHub Copilot CLI is installed and which GitHub
  account it's signed in to, as Copilot CLI records it in its own settings file; it never starts
  Copilot or sends a message. If it isn't signed in, it offers to run `copilot login` in its own
  window, with the environment the app's own Copilot chats get (no `GH_TOKEN` or other token
  variables). Follow its steps, which may give you a code to enter on GitHub's sign-in page;
  The Chat Place checks again when it finishes. If Copilot CLI isn't installed, it gives the
  install command, and says when the only copy found is an npm install, which isn't used. When
  Copilot refuses because it isn't signed in, a chat says so and points here, instead of
  "Copilot couldn't do that."; the message it refused isn't sent again, and messages still
  waiting come back to the message box, unsent.
- **User Guide** (Help menu, Alt+H, G) shows the user guide as a page, read by heading like the
  keyboard shortcuts, or as plain text (Alt+P). It's part of the app, so it works offline. It's
  edited in `thechatplace/assets/user-guide.md`; `python tools/make_docs.py` makes the copies in
  `docs/`.
- **Report a Bug** (Help menu) asks for a summary, what happened, what you expected and the
  steps, and shows exactly what else the report includes before it goes anywhere:
  - versions of The Chat Place (and whether it's installed, portable or run from source, with
    its update channel), the system, Python and wxPython;
  - for Claude Code, Codex and GitHub Copilot CLI: the version (or "not found"), whether Codex
    and the Copilot preview are turned on, and whether each is signed in (with the Claude plan
    or ChatGPT, never the account name or email). It asks each one when you choose Report a
    Bug, which takes a moment; Codex is asked only when it's turned on. If you open another
    dialog meanwhile, the report doesn't open over it: it says the details are ready, and
    choosing Report a Bug again within two minutes opens it straight away;
  - whether the Muse Code preview is on and, while it is, Muse Code's version: the one running, and
    whether this version of The Chat Place was checked with it, or else the one installed;
  - Codex's and Copilot's recent errors, up to three each from the last day (or the newest, if
    none is that recent), each saying which provider failed, why in The Chat Place's own words,
    and how long ago;
  - the announcement level and speech engine, what happened to the last announcement (which
    screen reader spoke it, or why none did), which categories the list's filter narrows and its sort, the display scale and
    whether High Contrast is on;
  - how many sessions it lists of each provider and kind, such as "Claude: 2 desktop app, 20
    Chat Place, 0 terminal; Copilot: 6 Chat Place, 3 Copilot CLI".

  Never a session's title, folder or messages, a group's name, an account, a path, or an
  error's raw text. **Open on GitHub** copies the whole report and opens GitHub's new-issue
  page with it filled in; **Copy Report** only copies it. Filing on GitHub needs a GitHub
  account; without one, Copy Report and email it to support@theideaplace.net.

## Install

You need Windows 10 or 11, a Mac with Apple silicon, or a Linux PC (x64 or arm64, a preview; see
**Linux** below). For Codex chats, you need a native Codex CLI and either a ChatGPT sign-in or an OpenAI API key for chats on API credits. Claude Code is not required for Codex chats.

For GitHub Copilot CLI chats (a preview), you need the native GitHub Copilot CLI
(`winget install GitHub.Copilot` on Windows, `brew install copilot-cli` or GitHub's install
script on a Mac), signed in with `copilot login` to a GitHub account that has Copilot. An npm
install (`npm install -g @github/copilot`) is never used. Then turn the preview on in Settings.

If something isn't working, the user guide's
[Troubleshooting](https://theideaplace.github.io/AIChat/user-guide.html#troubleshooting) section
covers the usual problems with each provider, speech and the session list.

For Claude chats, you need **Claude Code installed with its
native installer and signed in** to a Claude subscription (the `claude` command, the same login
the desktop app uses). The Claude desktop app's own copy of Claude Code isn't on the PATH and
isn't meant for other programs, so install the command as well, from a terminal:

- Mac and Linux: `curl -fsSL https://claude.ai/install.sh | bash`
- Windows PowerShell: `irm https://claude.ai/install.ps1 | iex`
- Windows Command Prompt:
  `curl -fsSL https://claude.ai/install.cmd -o install.cmd && install.cmd && del install.cmd`

Then run `claude` once to sign in. Tools, Sign In, Claude Code can run the installer and the
sign-in for you. Homebrew (`brew install --cask claude-code`) and WinGet
(`winget install Anthropic.ClaudeCode`) installs work too.

**Windows.** Download `TheChatPlace-windows-Setup.exe` from the newest release on
[the releases page](https://github.com/TheIdeaPlace/AIChat/releases) and run it.
It installs for you only, with no administrator rights, adds The Chat Place to the Start menu, and
starts it. The portable zip from the same release runs without installing. Unzip it into a new,
empty folder of its own, such as `C:\Users\you\Apps\TheChatPlace`, and it updates itself there as
the installed copy does (see "Updates").

The app is built for x64; Arm PCs run it under Windows's x64 emulation.

**Mac.** Download `TheChatPlace-macos-arm64.dmg` from the same release, open it, and drag
The Chat Place onto Applications (or anywhere you like: it updates itself wherever it is). The
disk image is signed and notarized, so it opens without a warning. The first time speech goes through VoiceOver, macOS asks whether The Chat Place may
control VoiceOver; allow it, and turn on "Allow VoiceOver to be controlled with AppleScript" in
VoiceOver Utility, General. Your sessions and settings are in
`~/Library/Application Support/TheChatPlace`.

**Linux** (a preview). Download `TheChatPlace-linux-x64.AppImage` (most PCs) or
`TheChatPlace-linux-arm64.AppImage` (Arm PCs and boards, such as the MNT Reform and Pocket
Reform) from the same release, put it where you keep programs (`~/Applications`,
say), make it executable, and run it:

```
chmod +x ~/Applications/TheChatPlace-linux-arm64.AppImage
~/Applications/TheChatPlace-linux-arm64.AppImage
```

The first start adds The Chat Place to your desktop's menu (a desktop entry in
`~/.local/share/applications`) and makes it the handler for `thechatplace://` links. Your sessions
and settings are in `~/.config/TheChatPlace`.

It needs a Linux at least as new as Ubuntu 24.04, Debian 13 or Fedora 40, with GTK 3 (any
desktop has it), and these, which most desktops have and the rest install in one line:

- **FUSE 2**, which runs AppImages: `sudo apt install libfuse2t64` on Debian 13 and Ubuntu 24.04
  (`libfuse2` on older ones), `sudo dnf install fuse-libs` on Fedora. Without it, an AppImage
  still runs with `--appimage-extract-and-run`, but slower to start.
- **Orca** (45.2 or later; 49 or later reads announcements from the background) and
  **speech-dispatcher**: `sudo apt install orca speech-dispatcher`.
- For formatted full messages (off by default on Linux; see Limitations), **WebKitGTK 4.1**:
  `sudo apt install libwebkit2gtk-4.1-0`.

Claude sessions are listed as on Windows and the Mac: the Claude desktop app's (Anthropic has a
beta of it for Ubuntu and Debian), the ones you started by typing `claude` in a terminal, and The
Chat Place's own. So are Codex and GitHub Copilot CLI chats.

Claude Code's sign-in (Tools, Sign In, Claude Code) opens a web page. Without a web browser, which
a server install often lacks, the terminal shows only the link: open it on another computer or
phone, or install a browser (`sudo apt install firefox-esr` on Debian).

**Uninstalling.** On Windows, uninstall the installed copy from Settings, Apps, Installed apps (Apps & features on Windows 10);
delete the portable copy's folder. On a Mac, drag The Chat Place to the Trash. On Linux, delete
the AppImage and its desktop entry, `~/.local/share/applications/thechatplace.desktop`. Your settings and
records stay in `%APPDATA%\TheChatPlace` (on a Mac, `~/Library/Application Support/TheChatPlace`;
on Linux, `~/.config/TheChatPlace`)
until you delete them, and your Claude, Codex and Copilot chats are never removed. The user
guide's [Uninstalling](https://theideaplace.github.io/AIChat/user-guide.html#uninstalling)
section lists everything that's left behind.

## Updates

The app (installed, or the Windows portable zip) checks for a new version a few seconds after it starts, and whenever you choose
Help, Check for Updates. At start the check only speaks up when there is a new version, and then
only says so: it never asks you anything you didn't ask for. From Help it always says what it found ("up to
date", "no release has been published yet", or an error), even with announcements set to silent.

**Stay on the version you have.** Clear **Check for updates when The Chat Place starts** (Alt+D)
in Settings (Ctrl+Comma), saved as `check_updates_at_start` in `speech.json`, and The Chat Place
doesn't look for new versions or offer one; it stays on this version until you choose Help, Check
for Updates, which still works. It's on until you turn it off, and 0.4.1, which added it, keeps
the same choice. With it off, nothing is checked or said at start and the status bar shows no
update. Nothing is ever downloaded or installed on its own: a download starts only after you say
Yes to an update, and one you said Yes to that couldn't be installed then is installed at the next
start. Clearing it in the first seconds after a start also stops that start's check if it hasn't
run yet. To go back to 0.4 after this version, clear it here, uninstall, and install 0.4.1 (not
0.4.0, which drops the settings and chat options it doesn't know). This version does the same
for a later one: settings and chat options it doesn't know (in `speech.json`, and fields in the
records of `sessions.json` and its `provider-sessions*.json` companions) are written back as they
were, so a newer version finds them again on the next update.

The Help menu's update item always says which version you're running, as QuickMail's does:
**Check for Updates (running 0.1.4)...** (Alt+H, U). Once a check, at start or from Help, finds a
newer version, the item becomes **Update to 0.1.5 Available...** (still Alt+H, U), and choosing it
offers the update. If a later check finds nothing newer, it goes back to the running version; a
check that fails leaves it as it was.

**After an update.** The first time the updated app starts, a small dialog, **The Chat Place
Update Installed**, says "The Chat Place was updated to 0.1.5." Focus starts on **See what's new
in 0.1.5** (Alt+W), which opens that version's release notes on GitHub
(`https://github.com/TheIdeaPlace/AIChat/releases/tag/v0.1.5`) and closes the dialog; **Close**
(Alt+C) or Escape just closes it. It waits until the main window is in front with no other dialog
open (a warning about a damaged file, say), so it never lands on top of another one; if that
doesn't happen within half an hour, the status bar says it instead. An installed copy shows it
only when the version is newer than the one that last started (recorded as `last_run_version` in
`speech.json` in the data folder), and never on a first run or after a downgrade. The portable zip
shows it only when that copy is running the version it updated itself to (recorded with its
folder, in `portable_updates`, just before the update is installed), never because you unzipped
a different copy, and a test build never shows it. It's never shown from source. Turn it off in Settings with "Tell me when an
update has been installed, with a link to what's new" (Alt+T).

From Help, a new version is offered in a Yes/No dialog where No is the default. If you choose Yes,
it downloads the update, closes, and starts the new version. It won't install while any provider is
working in one of its sessions, and it warns you if a reply box holds text you haven't sent. If a
turn starts, a dialog opens, or you type a reply while it downloads, it asks again or leaves the
update to be installed the next time The Chat Place starts.

The Mac app updates the same way. Velopack's updater is inside the app itself, so it works
wherever you keep it. So does the Linux AppImage: an update replaces the `.AppImage` file where
it is (asking for your password, through pkexec, only if it's in a folder you can't write to).

**The Windows portable zip** updates the same way too: Velopack replaces the `current` folder
inside the folder you unzipped it into. That folder must be the zip's own: before replacing
`current`, Velopack closes every program running from anywhere in it, so unzipped into a USB
stick's root or a folder of other portable apps (NVDA portable, say), an update would close them
too. Help, Check for Updates says so instead of offering an update when that folder holds anything
but the zip's own files (`.portable`, `The Chat Place.exe`, `Update.exe`, `current` and the
`packages` folder updates are downloaded into), or the data folder: unzip it into a new, empty
folder. It says so too when it can't change that folder (a read-only drive, say, or one in Program
Files): unzip it into a new folder in your user folder, such as `C:\Users\you\Apps\TheChatPlace`
(not Documents, which OneDrive may sync and Controlled Folder Access may keep apps out of). And it
says so when the copy is missing the updater it came with (only `current` was copied, say):
download it again. The folder is checked again once the update is downloaded and just before it's
installed: if something was put in it meanwhile, a message box says why the update can't be
installed, such as "The Chat Place 0.2.0 is downloaded, but can't be installed: it isn't in a
folder of its own.", and nothing restarts. The status bar keeps the reason. If another dialog is
open then, the reason is spoken instead of shown in a box; if another app is in front, it's spoken
as well. An update downloaded earlier isn't installed at start where Check for Updates wouldn't
offer one. A test build (one whose Help, About names a build, such as
"build bld05") never updates itself from the portable zip, so its folder and its About box keep
matching; Check for Updates says it's a test build. An installed test build still updates to the
release.

**Updating never touches your sessions or settings.** On Windows the app lives in
`%LOCALAPPDATA%\TheChatPlace`, which Velopack replaces on update and removes on uninstall (the
portable zip's in the `current` folder where you unzipped it), and your data is in
`%APPDATA%\TheChatPlace`. On a Mac, Velopack replaces the app itself, and your
data is in `~/Library/Application Support/TheChatPlace`. On Linux, Velopack replaces the
AppImage, and your data is in `~/.config/TheChatPlace`. The updater refuses to run if the data
were ever inside what it replaces. What the updater did is logged in `update.log` in the data
folder.

The version is in Help, About, with which build it is: for example "0.6.4, build bld05 (commit
487a6d67 on build/bld05, built 2026-11-26)" for a test build, or the version and commit for a
release. Bug reports include the same line.

## Keyboard shortcuts

The same list is in the app under Help, Keyboard Shortcuts (F1), as a page with a heading and a
table for each group, so you can move by heading and read each key with what it does. Alt+P
shows it as plain text instead.

These are the default keys. **Tools, Customize Keyboard Shortcuts** (Alt+T, K) changes them: give
any command a key, move one, take one away, or put the defaults back. Press the keys you want and
you hear what they are, and whether another command has them or why they can't be used. Changes
work at once, in the menus, in the in-app list (which names your keys) and in what's said. They're
kept in `keys.json`. The user guide's "Changing keyboard shortcuts" has the details.

| Where | Key | What it does |
|---|---|---|
| Anywhere | Ctrl+Shift+S | Find in All Sessions: search every listed session's messages, then load one on the message found |
| Anywhere | Ctrl+D | Favorite: make the message you're on (in the messages) or the selected or loaded session a favorite, or take that back |
| Anywhere | Ctrl+B | Favorite Messages: your favorite messages from every session, to go to, copy or remove |
| Anywhere | Tab, Shift+Tab | Session list, messages, reply box, and back |
| Anywhere | Ctrl+1, Ctrl+2, Ctrl+3 | Go to the session list, the messages, the reply box |
| Anywhere | Ctrl+4 | Go to Express; in Express, back to where you were |
| Anywhere | F6, Shift+F6 | Next or previous part: session list, messages, reply box, status bar |
| Anywhere | Ctrl+9 | Go to the status bar; Left and Right move between its parts |
| Anywhere, status bar included (Windows and Linux) | Alt+L, Alt+M, Alt+Y | Go to the session list (on the chat you have open), the messages, the reply box |
| Anywhere, status bar included (Windows and Linux) | Alt+D, Alt+P, Alt+O, Alt+I, Alt+E, Alt+N, Alt+R | Send, Stop, Commands, Attach Files (Open in Claude in a desktop app chat), Continue Here, New Session, Refresh; you stay where you were |
| Anywhere, status bar included (Windows and Linux) | Alt+A | Show or hide tool activity, as Ctrl+T does; you stay where you were |
| Messages, reply box or status bar | Escape | Back to the session list, on the same session |
| Messages | Backspace | Also back to the session list |
| Session list | Enter | Load that session and move to its messages |
| Session list | Ctrl+O | Open the selected session in the Claude desktop app |
| Session list | Ctrl+Shift+L | Copy Session Link (Claude chats): a Markdown link that opens it in The Chat Place, or the other links |
| Anywhere | Ctrl+N | New Chat Place session |
| Session list | Ctrl+G | Add the selected session to a group |
| Session list | F2 | Rename the selected session |
| Session list | Applications key, Shift+F10 | The session's menu |
| Anywhere | Ctrl+Shift+K | What AI knows about you: choose Claude or Codex; local instructions, memories, skills and more |
| Anywhere | Ctrl+Shift+Y | Ask Aside (Claude and Codex chats): a quick question about the chat, not added to it |
| Session list | Ctrl+F | Show only sessions matching some text (Escape shows all) |
| Messages | Ctrl+F, F3, Shift+F3 | Find a message by its text; next; previous |
| Anywhere | Ctrl+E | Export the session to a file |
| Reply box | Ctrl+/ | Insert a slash command or skill |
| Anywhere | Ctrl+Shift+P | Prompts: use, add, edit, reorder or delete your saved prompts |
| Anywhere | Ctrl+Shift+F | Attach files or images to the next message |
| Anywhere | Ctrl+Shift+E | Send Reply to Another Chat: pass the selected (or latest) reply to another Chat Place chat, Claude, Codex or Copilot, or a new one; in an agent conversation, hand the waiting reply on |
| Anywhere | Ctrl+Shift+G | New Agent Conversation: two chats that pass replies to each other |
| Anywhere | Ctrl+Shift+I | Lists: code blocks, links, changed files, commands, decisions, tasks and subagents, for this message or the whole chat |
| Anywhere | Ctrl+Shift+D | Lists, on Changed Files: each change to read by line |
| Anywhere | Ctrl+Shift+U | Usage and context: a list of how full the context is, and each plan limit |
| Anywhere | Ctrl+Shift+4 | Usage and Spending: every provider's usage and spending figures in one list |
| Anywhere | Ctrl+Shift+V | Filter Sessions: choose which sessions are listed, by AI, session type, status, new reply, Remote Control, favorites, group and archived or hidden |
| Anywhere | Alt+V, H | Show Sessions: Filter Sessions (F) and Clear Filter (C), which lists every session that isn't archived or hidden |
| Anywhere | Alt+V, C | Session List Columns: choose what each session's line says, and in what order |
| Anywhere | Alt+V, U | Message List Columns: choose what each message's line says (who sent it, the message, its cost, its time), and in what order |
| Anywhere | Alt+V, X | Express on or off: one row at the top of the session list with what every chat is doing |
| Anywhere | Alt+V, P | Sort Express: the same as the session list, or any order the session list has |
| Express | Enter, Shift+Enter, R | Open that chat; read its whole latest reply; reply to it in a box named for it |
| Express | Applications key or Shift+F10 | Open the selected chat's menu |
| Express | Delete, Shift+Delete | Hide the chat or confirm permanent deletion |
| Express | Ctrl+C, Escape | Copy the chat's latest reply; back to the session list, on the Express row |
| Anywhere | Ctrl+Shift+N | Continue the selected (or loaded) chat from the desktop app, a terminal or another app here, as a copy |
| Anywhere | Ctrl+Shift+O | Change Permission Mode: Claude permission modes, Codex file access, approval reviewer or Plan mode, or Copilot agent mode, plan mode or Auto for the selected (or loaded) Chat Place session |
| Anywhere | Ctrl+Shift+W | Read the loaded chat as one page, starting at the selected message: 2 moves from message to message; Alt+P reads it as plain text instead |
| Anywhere | Ctrl+Shift+H | Chat Permissions: the selected (or loaded) Chat Place chat's permission mode and kept rules (for Copilot, the commands allowed for the chat and your rules), to read and remove |
| Anywhere | Alt+C, N | Chat Settings: Change Model (M), Change Effort (E), Change Permission Mode (P), Chat Permissions (C) and Chat Options (O) |
| Messages | Ctrl+Shift+Z | Retry from Here: a new chat from just before your selected message, with it ready to change; Files only puts files back instead (Put Files Back) |
| Messages | Alt+C, F | Branch from Here: a new chat whose history ends with the selected message |
| Anywhere | Ctrl+Shift+M | New Topic: name it, then send its first message, which starts it. The loaded Claude chat's earlier messages stay in the list but aren't sent any more |
| Anywhere | F8, Shift+F8 | Next or previous topic in the loaded chat |
| Messages, on a topic's title | Tab | The reply box, for that topic |
| Messages, on a topic's title | Shift+Delete | Delete Topic, after a question |
| Anywhere | Alt+C, O | Topics: New, Next, Previous, Go to Topic (G), Reply in This Topic (I), Rename Topic (R), Export Topic (E) and Delete Topic (D) |
| Session list | F5 | Refresh the list now and put it in order |
| Session list | Delete | Hide the selected session (check Hidden under Show in Filter Sessions to list it; Session, Bring Back Session returns it) |
| Session list | Shift+Delete | Delete a Claude or Codex chat started here permanently, conversation and all, after you confirm, or The Chat Place's copy of a restored or kept chat; on an agent conversation, delete the conversation and keep its chats |
| Messages | Enter, or Applications key / Shift+F10 then Read Full Message | Read the whole message; Escape comes back to it |
| Messages | Ctrl+C | Copy the whole message |
| Messages | Ctrl+Shift+B | Lists, on Code Blocks for this message: read and copy each one |
| Messages | Ctrl+L | Lists, on Links: web, email, session and local file links, to open or copy (also from the session list and the reply box) |
| Messages | Ctrl+Shift+J | Lists, on Tasks: the task list, each step to do, in progress or done |
| Messages | Ctrl+Shift+C | Copy the message's last code block |
| Messages | Ctrl+T | Show or hide tool activity in the loaded session |
| Messages | Ctrl+O | Open this session in the Claude desktop app |
| Reply box | Ctrl+Enter | Send (Chat Place sessions only); you stay in the reply box |
| Reply box | Ctrl+Shift+Enter | Send, and save the message as a prompt (asks for its name first) |
| Reply box | Ctrl+Alt+Enter | Steer: during a turn, send the message into it without stopping it |
| Reply box | Ctrl+Period | Stop the running turn (Chat, Stop Background Task, just below it, ends one background task and keeps the turn) |
| Reply box | Ctrl+Shift+T | Turn status: how long it has been working, on what, what is still running in the background, and how far along the task list is |
| Anywhere | Ctrl+Shift+A | Answer: a provider's permission request, a question or a supported plan |
| Anywhere | Alt+Enter | Properties of the selected session, or in the messages the selected message |
| Anywhere | F1 | Keyboard shortcuts |
| Anywhere | Alt+H, G | The user guide |
| Anywhere | Ctrl+Comma | Settings |
| Anywhere | Ctrl+Shift+R | Repeat the last announcement |
| Anywhere | Ctrl+Shift+X | Mute All Sounds |
| Anywhere | Alt+F4 | Quit |

Menus are File (Alt+F), Session (Alt+S), Chat (Alt+C), View (Alt+V), Tools (Alt+T) and Help
(Alt+H). File holds new chats, exporting and backups; Session acts on the chat selected in the
list; Chat on the chat you've loaded and replying to it; View on moving around, the list and
reading; Tools holds Lists, your AI sign-ins, Sounds and Settings. Every item has its own Alt
letter. Controls have their own too (Alt+L the session list, Alt+M the messages, Alt+Y the reply
box, Alt+D Send, Alt+I Attach Files or Open in Claude, Alt+E Continue Here), and none of them
takes a menu's letter.

On a Mac, Ctrl is the Command key, the menus are in the menu bar (VO+M) rather than on Alt, and
Settings is in the app menu.
On Linux, Alt opens the menu bar as on Windows, and so does F10, as in other GTK programs.

**Settings** (Ctrl+Comma) is in seven tabs: **Speech** (announcements, the speech engine and
rate, and notifications), **Reading** (full messages as a formatted page, whole messages in the
list, and how Changed Files marks lines), **Chats** (Express, New Session's recent folders, whether
Copilot chats are listed, agent conversations' hand-offs, and history retention), **Claude**
(Remote Control and its hours, the chats kept open for Claude's checks, the task list, Claude
in Chrome and prompt suggestions), **API Credits** (what's said for each send, the question
before a chat's first one, and each reply's cost), **Updates** and **Codex**.
Codex lets you include Codex chats, start new ones read-only and remember your last subscription
model and effort. It opens on Speech, on
Announcements. Ctrl+Tab and Ctrl+Shift+Tab, or Ctrl+Page Down and Ctrl+Page Up, go to the next
or previous tab, and Ctrl+1 to Ctrl+7 straight to one. From a setting, each takes you to the new
tab's first setting, as in a Windows property sheet. On Windows, from the tab itself, you stay on
the tab, and Tab goes on into it. On Windows and Linux each tab has an Alt letter as well (Alt+S
Speech, Alt+R Reading, Alt+H Chats, Alt+L Claude, Alt+A API Credits, Alt+U Updates, Alt+X Codex), which works
from any tab as Ctrl+Tab does. A setting's Alt letter works on its own tab, so go to
the tab first; the same letter can be another setting's on another tab, and one for a setting on
another tab does nothing. On a Mac, Cmd+Shift+] and Cmd+Shift+[ (or Cmd+Page Down and Cmd+Page Up)
change tab and leave you on its first setting.

## How it works

Everything it reads is on your own computer, so reading costs nothing.

| What | Where |
|---|---|
| The desktop app's sessions | `%APPDATA%\Claude\claude-code-sessions\<id>\<org>\local_<id>.json` (on a Mac, `~/Library/Application Support/Claude/claude-code-sessions/<id>/<org>/local_<id>.json`; on Linux, `~/.config/Claude/claude-code-sessions/<id>/<org>/local_<id>.json`): title, folder, last activity, archived, and sometimes a summary of the last turn that says whether it needs you. Archived sessions are left out. The Microsoft Store version of the desktop app keeps the same files in `%LOCALAPPDATA%\Claude-Data\claude_<id>\claude-code-sessions`, or in `%LOCALAPPDATA%\Packages\Claude_<id>\LocalCache\Roaming\Claude\claude-code-sessions` if it hasn't moved them there yet. All of these places are read, and a session in more than one is read from the newer copy. |
| The desktop app's Cowork sessions | `%APPDATA%\Claude\local-agent-mode-sessions\<id>\<org>\local_<id>.json` (on a Mac, `~/Library/Application Support/Claude/local-agent-mode-sessions/<id>/<org>/local_<id>.json`; on Linux, `~/.config/Claude/local-agent-mode-sessions/<id>/<org>/local_<id>.json`), and the same in the Store version's folders. The `local_<id>` folder beside each is that session's own Claude Code home: its conversation is in `.claude\projects\<folder>\<session>.jsonl` and its busy or idle file in `.claude\sessions`, not in `%USERPROFILE%\.claude` (on a Mac, `~/.claude`). Those paths are longer than Windows' usual 260-character limit, so on Windows they're read with the `\\?\` long-path form. |
| Terminal sessions | Every `%USERPROFILE%\.claude\projects\<folder>\<session>.jsonl` (on a Mac, `~/.claude/projects/<folder>/<session>.jsonl`) that no desktop app or Chat Place session claims and whose records say Claude Code was started interactively (`"entrypoint": "cli"`, where `claude -p` writes `sdk-cli` and the desktop app `claude-desktop`). Its folder and title come from the transcript too. Each is read once, at its start and its last megabyte, and then only what's added to it. |
| Whether a session is working | `%USERPROFILE%\.claude\sessions\<pid>.json` (on a Mac, `~/.claude/sessions/<pid>.json`), which says busy or idle while Claude Code runs it. Files whose process has gone are ignored. |
| The conversation | `%USERPROFILE%\.claude\projects\<folder>\<session>.jsonl` (on a Mac, `~/.claude/projects/<folder>/<session>.jsonl`), where `<folder>` is the session's folder with every character that isn't a letter or digit turned into `-`. If it ever misses, the app searches all the project folders for the session id instead. |
| Saved Codex task lists | `%APPDATA%\TheChatPlace\provider-tasks\codex\<sha256>.json` (on a Mac, `~/Library/Application Support/TheChatPlace/provider-tasks/codex/<sha256>.json`): the latest task list captured for each owned Codex chat, with its turn ID. Deleting the chat permanently (Shift+Delete) deletes its file too, along with its Allow for This Chat rules (`provider-permissions\codex\<sha256>.json`) and its automatic review history (`provider-permissions\codex\automatic-reviews\<sha256>.json`). |
| The Chat Place's own sessions | `%APPDATA%\TheChatPlace\sessions.json` (on a Mac, `~/Library/Application Support/TheChatPlace/sessions.json`), and `speech.json` for settings. If `sessions.json` can't be read, it's renamed to `sessions.json.bad-<date>` rather than overwritten, and the app says so. |
| Your saved prompts | `%APPDATA%\TheChatPlace\prompts.json` (on a Mac, `~/Library/Application Support/TheChatPlace/prompts.json`). If it can't be understood, it's renamed to `prompts.json.bad-<date>` rather than overwritten, and the app says so. |
| The session tools' connection | `%APPDATA%\TheChatPlace\session-tools.json` (on a Mac, `~/Library/Application Support/TheChatPlace/session-tools.json`): where Claude turns' session tools reach the running app, and the key they need (see Session tools for Claude turns). Readable only by you, and deleted when The Chat Place closes. |
| Errors | `%APPDATA%\TheChatPlace\error.log` (on a Mac, `~/Library/Application Support/TheChatPlace/error.log`): anything that went wrong unexpectedly, with its traceback |

Copilot CLI sessions are read from `%USERPROFILE%\.copilot\session-state\<id>\` (`~/.copilot/session-state/<id>/` on a Mac)
(`workspace.yaml` and `events.jsonl`), and only `thechatplace/providers/copilot.py` knows
their format.

Claude sessions stay in `sessions.json`. Codex sessions and their settings use
`provider-sessions.json`; their groups, hidden state, custom names and Show Tool
Activity preferences use separate `provider-*.json` files. Older versions retain
their Claude data without reading or rewriting Codex preferences.

None of these formats is documented, and Claude Code says the transcript format changes between
versions. So all the knowledge of it is in one small module (`thechatplace/transcript.py`) that
skips record types it doesn't know, never crashes on a line it can't read, and says "couldn't read
N lines" instead. A long transcript is read once, then only its new lines as it grows.

**The Chat Place never writes to the desktop app's files or to any transcript.** Its own settings
and records are in `%APPDATA%\TheChatPlace` (on a Mac, `~/Library/Application Support/TheChatPlace`). It also writes its speech files and `speech.log` in
`%TEMP%\thechatplace-speak` (`$TMPDIR/thechatplace-speak` on a Mac, `$XDG_RUNTIME_DIR/thechatplace-speak` on Linux) and, on Windows, the formatted
view's WebView2 profile in `%LOCALAPPDATA%\TheChatPlace WebView2`; the installed Windows copy
registers `thechatplace://` links for your account each time it starts. Otherwise it writes only
when you ask: exports go where you save them, From GitHub clones into your GitHub folder, a new
worktree goes in the repository's `.claude\worktrees` folder, and Delete Session Permanently
deletes a Claude session's transcript, or has Codex delete a Codex chat. Providers save the messages you send, as they always do.
Only one copy runs at a time; starting a second brings the first to the front.

### Its own sessions, and why desktop sessions are read-only

The Chat Place drives its own sessions with the `claude` command in print (headless) mode:
`claude -p --input-format stream-json --output-format stream-json --verbose --permission-mode <mode>
--permission-prompts host --permission-prompt-tool stdio`, with `--session-id` and `--name` for the
first message and `--resume <id>` for each reply, plus `--allowedTools` with any rules you chose
"for this chat". The message goes in on standard input as a stream-json message, and standard
input stays open for the turn so The Chat Place can answer what Claude asks; it's closed when the
turn's result arrives. That runs under the same login as the desktop app, never an API key; it
uses the plan's Agent SDK credit, as any `claude -p` does. The exception is a chat you made on
API credits: its turns get your key only through Claude Code's `apiKeyHelper` setting, a
command that reads the kept key and prints it for Claude Code, and a `--max-budget-usd`
reserved from the spending limits. The key is never in an environment variable, so the
commands Claude runs (Bash), hooks and MCP servers don't get it in their environment; like any
saved password, though, a program running as you can read it from the system's key store. The
same `--settings` sets `ANTHROPIC_BASE_URL` to `https://api.anthropic.com`, which overrides any
settings file that points elsewhere, and keeps TLS certificates checked. Claude Code is started
without `NODE_EXTRA_CA_CERTS` (and `NODE_TLS_REJECT_UNAUTHORIZED`) in its environment, so a
certificate authority added there, such as a company proxy's that decrypts traffic, isn't
trusted with the key. A proxy set with `HTTPS_PROXY` is still used: the connection through it
is encrypted to Anthropic and checked against the usual certificate authorities, so a proxy that
only passes traffic on works and one that decrypts it is refused. Claude Code passes these
settings on to what it runs, so in an API chat the commands Claude runs, hooks and MCP servers
get no extra certificate authority either. Its message goes only once Claude Code's answer to
`initialize` says the turn will use that key at Anthropic's own API.

- It never uses `--bare`, which needs an API key.
- It needs the native `claude.exe`. The npm install's `claude.cmd` is never run, because Windows
  runs a `.cmd` through `cmd.exe`, which would let characters in a session title run a command.
  A newer npm install's `claude.cmd` only starts the same native `claude.exe` from
  `node_modules`, so that program is run directly instead; an old one that runs `cli.js` through
  Node is refused. Only the Claude Code program itself is used. A shell script or wrapper named
  `claude` is refused on every system, including a version manager's shim (asdf's, for one), since
  it could set a key or another address after the app removes them; so is an empty file. Install
  Claude Code with its native installer instead. Off the PATH, it looks in `~/.local/bin` (the native
  installer) and WinGet's `Links` folder on Windows, and in `~/.local/bin`, `/opt/homebrew/bin`,
  `/usr/local/bin` and `~/.npm-global/bin` on a Mac, where an app started from the Finder doesn't
  get your shell's PATH.
- Before starting `claude` it removes two named sets of environment variables, and keeps the rest
  (your `CLAUDE_CODE_GIT_BASH_PATH`, `CLAUDE_CONFIG_DIR`, proxy and timeout settings). The first set
  is what a Claude session puts in the environment of anything started inside it: started from
  there, the app would otherwise pass on variables that point `claude` at the desktop app's local
  proxy and tell it someone else will refresh its sign-in, and the run then waits for a refresh
  that never comes. The second is anything that would move billing off the subscription:
  `ANTHROPIC_API_KEY`, `ANTHROPIC_AUTH_TOKEN`, `ANTHROPIC_BASE_URL`, and the Bedrock, Vertex and
  Foundry switches. Both lists are in `claude_cli.py`.
- Before the message is written, Claude Code's answer to `initialize` says how the turn would
  be charged; a subscription chat that would use any API key, any sign-in token other than your
  subscription's (your claude.ai login, or a token from `claude setup-token` given as
  `CLAUDE_CODE_OAUTH_TOKEN` in a settings file), such as an `ANTHROPIC_AUTH_TOKEN` in a settings
  file or a kind Claude Code reports that The Chat Place doesn't know, or another provider, is
  stopped there, with nothing sent. As a second check, `claude` reports where its credentials came from
  before it sends anything. If that's an API key rather than the subscription login, The Chat
  Place stops the run and says so. (A chat on API credits is checked the other way round.)

Desktop app sessions are read-only because two programs resuming one session run their turns into
the same transcript at once and tangle it. Only the desktop app writes to its sessions, and only
The Chat Place writes to its own. The rule is enforced in code: The Chat Place refuses to build a
`--resume` command for any session it didn't start, any session the desktop app knows about
(archived ones included), or any `local_` id, and there are tests for each. It also won't send
into one of its own sessions while that session is running somewhere else. Continue Here is the
one exception that reads a desktop session through `claude`, and it doesn't write to it:
`--resume <desktop id> --fork-session --session-id <new id>` copies the history into a new
session. Checked with Claude Code 2.1.286: the desktop session's transcript was byte for byte the
same afterwards, and Claude knew the earlier conversation. Retry from Here and Branch from Here
make the same copy with `--resume-session-at <record id>` added, so the copy's history ends at
that record; it's made by the new chat's first turn, when you press Send. Every turn The Chat
Place runs sets `CLAUDE_CODE_ENABLE_SDK_FILE_CHECKPOINTING=1`, so Claude Code keeps copies of
the files Claude changes (in `~/.claude/file-history`) and notes each in the transcript;
putting files back runs `claude -p --resume <id> --rewind-files <message id>`, which needs no
turn but opens the session, so it's refused for any session The Chat Place didn't start.
Checked with Claude Code 2.1.296. One turn runs at a time
per session. Send during a turn queues the message: The Chat Place says "Queued", and once the
turn's reply has been announced, it sends the message. More messages sent while one is waiting
join it, and they go together as one message. Each queued message is at the end of the
messages list as "Queued: …": Delete removes it, and its context menu has Send Now (Ctrl+Enter:
Claude stops what it's doing and answers it straight away, in the same turn), Edit Queued Message
(back into the message box, to change and send again) and Remove Queued Message. If you're on
a queued message when it's sent, its row stays where it is until the chat has your message, then
you're on your message. Turn status
(Ctrl+Shift+T) says when a message is queued. If the turn fails, or you press Stop, the queued text goes back in the message box
instead, ahead of anything typed since, with the cursor left at the end. While one of
The Chat Place's sessions is loaded, Send and Stop are never disabled, so from the message box, Tab
is always Send and the next Tab is always Stop. When a turn is running, Tab doesn't jump past
Send to Stop.

### Session tools for Claude turns

The Claude desktop app gives its sessions tools for managing sessions, which commands and skills
such as `/wrap` call by name: `mcp__ccd_session_mgmt__list_sessions`, `get_session`,
`archive_session`, `search_session_transcripts` and `open_session_in`. A `claude -p` turn has no
desktop app behind it, so The Chat Place gives each Claude turn it runs an MCP server of its own
under the same name, with `--mcp-config` (#165). The server is The Chat Place itself, started with
`--session-tools-mcp`, so the built app needs nothing else installed.

- **list_sessions** and **get_session** answer from The Chat Place's own list, the one its window
  shows: desktop app, Cowork and terminal sessions, its own, and Codex and Copilot chats, with
  your names for them. Each has the desktop app's fields (`sessionId`, `title`, `cwd`,
  `isArchived`, `isRunning`, `lastActivityAt`, and `link`, a `claude://` link, for desktop app
  sessions), and The Chat Place's own (`kind`, `provider`, `repo`, `state`, `isHidden`,
  `chatPlaceLink`). As in the desktop app, the session asking is always left out, and archived
  sessions unless `include_archived` is true; a hidden session counts as archived.
- **archive_session** hides one of The Chat Place's own sessions, or a terminal session, exactly
  as Session, Hide Session does, and the list changes at once. It refuses a desktop app session (The
  Chat Place never changes the desktop app's files) and says to archive it in the desktop app's
  sidebar; another app's chat, in that app. It refuses a session with a turn running, including
  the one asking, and one open in the window, so nothing you're reading or typing disappears; the
  list stays on the session you're on.
- **search_session_transcripts** searches messages like Find in All Sessions, but across every
  session that isn't archived (or every one, with `include_archived`), tool activity included,
  and gives a snippet of the newest match in each.
- **open_session_in** says it isn't available here and points to the session's link.

The server runs as a child of `claude`, but the list (your titles, hidden sessions, running turns,
and the Codex and Copilot chats only the running app can reach) is in the window, and the window
keeps its hidden list in memory, so a change written behind its back would be lost. So the server
asks the window. With the first Claude turn, the window opens a local connection
(`multiprocessing.connection`: a named pipe on Windows, a Unix socket in a private folder on a Mac
and Linux) that needs a random key, and writes its address and key to `session-tools.json` in The
Chat Place's folder, readable only by you, and deletes it on closing. Neither is on any command
line. Each tool call is one JSON request; the list is read and a session hidden on the window's
thread, and a search reads transcripts off it.

### Steering a running turn

Steering sends a message into the turn that's running, without stopping it. The AI takes it in
at its next step and carries on with it in mind: "also update the README", "use the other test
file", "don't touch that folder". Type it in the reply box and press **Ctrl+Alt+Enter**
(Cmd+Option+Return on a Mac), or choose Chat, Steer: Send into the Running Turn. On a queued
message in the messages list, Ctrl+Alt+Enter (or Steer on its context menu) steers that message
instead of waiting. With no turn running, Ctrl+Alt+Enter simply sends, as Ctrl+Enter does.

- **Claude chats:** The Chat Place says "Steering" and the chat's name (reading your message back
  as it does for Send), then "has your message" once Claude takes it in. If Claude had already
  finished its reply, that reply is read, then that Claude is answering your message, straight
  after, in the same turn. A steered message, or one sent with Send Now, that the turn ends (or
  Stop stops) before Claude takes it in comes back to the reply box, never lost, and you hear
  that it wasn't taken in. With a Claude Code too old to say what it has taken in, you hear that
  it "may not have been taken in" instead, so check the chat before you send it again. Attached
  files go as their paths, as for a queued message.
- **Codex chats:** Codex is asked to take the message into the turn, and The Chat Place says
  "Steered" once Codex accepts it. If the turn has just ended, or Codex is still taking an
  earlier steered message, the message comes back to the reply box (a queued one stays queued)
  with the reason. If Codex doesn't confirm it (an error, or the connection is lost), the message
  comes back to the reply box, even a queued one, with a warning to check the chat's history
  first, since Codex may have it. It is never sent as a new turn on its own.
- **Muse Code chats:** Muse Code is asked to take the message into the turn. If it refuses, a typed
  message comes back to the reply box and a queued one stays queued, with the reason. It takes only
  text. If Muse Code doesn't confirm it, the message comes back with a warning to check the chat
  first. Ctrl+Enter during a turn queues the message instead. The Chat Place holds the queue, not
  Muse Code: each goes as its own turn once the last one finishes, and Stop, or a turn that fails,
  puts them all back in the reply box.
- **Copilot chats** can't take a message during a turn yet: Ctrl+Enter queues it.

A steered message is at the end of the messages list at once, as "Steering, waiting for Claude:
…" (or Codex), and the row says where it is as that changes ("taken in by Claude", "accepted by
Codex"), until the chat's own history shows it in its place. Turn status (Ctrl+Shift+T) and the
turn status line say when a steered message hasn't been taken in yet. Send Now (Ctrl+Enter on a queued message) is unchanged: it stops what Claude is doing and
answers the message instead.

Every announcement is also written to `speech.log` in `%TEMP%\thechatplace-speak` (on a Mac,
`$TMPDIR/thechatplace-speak`; on Linux, `$XDG_RUNTIME_DIR/thechatplace-speak`), one line each: the time, whether it interrupts or waits its turn,
the speech engine, and its opening words. On Windows, with a screen reader setting, a `route:` line
usually follows it: "spoke through NVDA", "no screen reader running, so a Windows voice", or why a running
screen reader didn't speak. A line means the text was handed to the speech engine,
not that it was heard: a later announcement that interrupts can cut it off. The log shows
whether a reply went to the screen reader at all when you didn't hear it.

A turn runs `claude` in a Windows job object, so Stop, or quitting the app, ends `claude` and every
program it started (a build or test run, say), not just `claude` itself. The same happens when a
turn finishes. Background commands are the exception: while Claude Code reports a command it ran
in the background still running (a build, or `gh pr checks --watch`, say), the turn stays open
even after Claude answers, because Claude Code starts a turn of its own when the command finishes,
and ending the turn would kill it and leave nothing to pick it up (#161). The answer is announced
at once with what is still running ("Still running in the background: Windows build"), the
session's row says "answered, background work running", and the turn ends when Claude goes idle
with nothing left running. While it waits, Send goes straight to Claude as the next message rather
than queuing, and anything already queued goes in then; Turn Status (Ctrl+Shift+T) names the work
still running. (A background agent is different: Claude Code keeps working until the agent is done,
so the turn runs until then, however long that takes, and Claude's latest answer is said at the end,
as with any turn. Meanwhile the row says working, Turn Status names the agent, and what you send is
queued unless you steer it (Ctrl+Alt+Enter). The answer to a steered message goes in the chat, but
may not be read out until later.)
Something meant to run indefinitely, such as a development server, would keep the turn open until
you press Stop, so ask Claude to start long-running servers in a terminal of your own.
Claude's timers and watches are different again (#749): a `CronCreate` ("check again at 2 PM"),
`ScheduleWakeup` (`/loop`) or `Monitor` isn't a running task, so #161 can't see it. (In Claude
Code 2.1.331 a Monitor's task is listed as `local_bash`, not ambient, so it does keep the turn open
as background work; one listed as *ambient* is kept only while it's listed.) The runner records
each top-level call once its result comes back without an error (`CronDelete` removes a job by the
id CronCreate's result named; a ScheduleWakeup replaces the last one, and `stop` ends it, its time
read from the result's "(in 97s)", as Claude Code rounds the delay up to a whole minute; a Monitor
that leaves the background list has ended; a turn Claude Code starts for a timer, `command_lifecycle`
with a `wakeup_source` of `schedule_wakeup` for a CronCreate or `loop_wakeup` for a ScheduleWakeup,
means the one due by then ran) as `pending_waits`, with a `waits` event after each change.
**Keeping the process open (Part 2).** A Claude turn on the subscription that's answered and idle,
with no background work but with waits due within 7 days (`scheduled_waits.MAX_HOLD_DAYS`; a
watch only while it's listed; a repeating timer until Claude Code's 30-day expiry), isn't closed:
`_end_or_wait` says "scheduled", and the turn waits, "waiting for a scheduled check", for as long as
something holds it, up to Settings' limit on chats kept open at once (3 at first,
`SpeechSettings.wait_limit`, shared through `scheduled_waits.WaitSlots`). The reply is said then,
with what's next ("Scheduled check at 2:00 PM"), and the row's detail is "answered, next check at
2:00 PM" (or "watching: …"); Turn Status and Properties say each wait. When Claude Code starts a
turn by itself, `command_lifecycle` `started` becomes a `woke` event: the row says it's working,
and its answer is said as "Title, scheduled check: …", with the finished sound and a notification.
That turn's own `system/init` gets every check a sent turn's does (`source_problem` on
`apiKeySource`, Fable), and usage credits are checked against the last rate-limit report and never
allowed for it (a yes was for one message); a problem ends the process and says why, and nothing
goes back to the reply box. A permission it asks for waits for you, however long. Each answer
Claude gives by itself while a turn is kept open (a check's, a watch's news, a background agent's
follow-up) is said as it comes, not only the last. What you send meanwhile goes straight in, as
with background work. Once nothing holds it, the process closes as before; one-time waits whose
time passed 10 minutes ago with no wake stop holding it, checked by a timer. API-credit chats
never keep waits: a process has one reservation and one `--max-budget-usd`, so a wake couldn't
be given a fresh, checked budget. Stop ends the process and every wait, saying first "Stopping
ends the check Claude set for 2:00 PM too."; quitting adds "1 chat is waiting for checks Claude
set, which won't run if you quit." to the "Work is running" question (its answers and default
unchanged), and Help, Check for Updates says the same in its question instead of waiting for them.
A one-time check found past its time with no wake gets one more 10-minute grace, from then,
before the chat stops waiting, as Claude Code fires a timer late after the computer sleeps.
Settings changes that count "from the next turn" say that a chat kept open keeps its old settings
for its checks, and what's sent before they end, until Stop.
**Saying what won't happen.** When a wait can't be kept (an API-credit chat, the limit reached),
the window says, once per turn, after however the turn ended: "This chat ends when Claude's reply
does, so the check Claude set for 2:00 PM won't run." One more than 7 days away is said with the
reply instead ("That's more than 7 days away, too long to keep the chat open, so …"), and a chat
that was kept open and then ended (Stop, quitting, Claude Code exiting, a check that never came)
says "This chat stopped waiting, so …". A one-time timer's time is worked out from its cron
expression in local time, or from the wakeup's result; one whose time passed with no wake seen may
never have fired, so it's still named. A repeating one is named in plain words ("the repeating
check Claude set to run every 30 minutes"), never as cron text, and a watch by its description
("the watch Claude started (Watch PR 749) stops"). The notification gives the reply's first
sentence and then the line, so a long reply can't push it out. The line is kept after that reply,
with the date even for a time today (by its message id, in The Chat Place's own store as
`reply_notes`, never in the transcript), so the messages list, the full message, Find and exports
show it later; Copy Message leaves it out. If the turn waited for background work, the line comes
when the turn ends, with the chat's name.
**Chat, Stop Background Task** (just below Stop Running Turn) ends one of them and keeps the turn: it's available while the
loaded Claude chat has background work, lists each piece with how long it has run ("Windows
build, running 3 minutes"), asks Yes or No (No first) naming the one chosen, and says "Stopped
Windows build." If the work finishes while you're choosing or answering, nothing is sent and it
says "Windows build has already finished." It sends Claude Code's `stop_task` with the task's id
from `background_tasks_changed`; checked with Claude Code 2.1.296, the task ends at once and the
rest keep running. If it was the last and Claude had already answered, the turn ends as it would
when the work finished.

While a turn runs, Claude Code's own reports are said too. A request it retries (`api_retry`)
goes on the status bar each time and is said, without cutting off the screen reader, once per
turn for each reason: "Claude is retrying: the service is overloaded. Attempt 2 of 10, next in 8
seconds." A status code is said in words: "the service is busy" (429), "signing in failed" (401),
"the service refused the request (error 403)", and "the service had a problem (error 503)" for
other server errors, or without a number when Claude Code gives none. Claude Code also repeats
these about every 30 seconds while a background agent waits on
a rate limit, so once Claude has answered, Turn Status doesn't count them as the turn retrying. A
permission mode Claude changes by itself is said without cutting off the screen reader: "Claude
switched to plan mode." Plan mode, or one that asks more often, is kept with the chat. One that
lets Claude do more without asking, such as one you chose from your phone over Remote Control,
applies to that turn only, and later turns start in the mode you chose: "Claude
switched to auto mode for this turn. Later turns start in manual mode." A move to the fallback model
(`model_fallback`) is said: "Claude switched to Sonnet 5.5 because Opus 5.5 was overloaded." A
fallback, or any reply, on Fable that wasn't chosen stops the turn as at its start. A saved
memory (`memory_saved`) is said at the Full announcement level ("Claude saved a memory: build
steps") and is on the status bar otherwise.
`claude` is started suspended and only let run once it's in the job, so nothing it starts can
slip out first.

### What headless sessions do with questions and permissions

Checked with Claude Code 2.1.286 (issues #187 and #188):

- **Permission prompts, questions and plans come to The Chat Place.** With
  `--permission-prompts host --permission-prompt-tool stdio`, anything that would ask arrives on
  the turn's output as a `can_use_tool` request, the same control protocol the Agent SDK uses,
  and the turn waits for the answer on its input. AskUserQuestion and ExitPlanMode come the same
  way: a question is answered by allowing the tool with the answers added to its input, a plan
  is approved by allowing it with a switch of permission mode, and Keep Planning denies it with
  your note. Each was checked against the real CLI: an allowed Write wrote its file; a denied
  one didn't, and Claude quoted the reason it was given; an approved plan carried on in accept
  edits without asking again. Approve, Don't Start (#738), added later, denies the plan too,
  since allowing it starts the work, with a message saying the plan is approved and not to be
  started, then your note; the mode stays plan. Checked the same way with Claude Code 2.1.331: Claude
  said the plan was approved, changed nothing and stopped, and answered the note.
- **Refusals still happen without asking** where Claude Code's own rules say so (a write outside
  the session's folder, say, or auto mode's safety check). The Chat Place adds those to the
  announcement ("1 tool was refused: ..."), marks the session "needs you", and the chat shows a
  "Permission denied" line.
- **A connected tool's questions come too** (#468). When an MCP server asks the user for input
  (MCP elicitation), Claude Code sends an `elicitation` control request with the server's name,
  its message, and either a form's schema or a page to open; The Chat Place answers with
  `accept` (and the form's content), or `decline`. Checked with Claude Code 2.1.296 against a
  small stdio server whose tools asked for a form and for a page: both answers were accepted.
- Question cards in desktop app sessions are shown as text in the chat ("Claude asked: ...,
  Options: ...", then "You answered: ...") and answered in Claude.

## Limitations

- wxPython gives a screen reader its names and row text through MSAA, which it has only on
  Windows, so the Mac and Linux are reached another way. On a Mac, edit boxes, lists and choices
  are named for VoiceOver through macOS's own accessibility, and VoiceOver reads each row of the
  messages list as the whole message, as JAWS and NVDA do. On Linux, Orca reads a row's own text
  and then the rest of the message (from the row's accessible description). The OS-specific
  parts are in `thechatplace/platform_paths.py`, `thechatplace/ui/a11y.py`,
  `thechatplace/ui/mac_a11y.py`, `thechatplace/ui/gtk_a11y.py`, `thechatplace/orca.py` and the
  speech scripts.
- On Linux, Orca before 50 doesn't say a list's name ("Session list", "Messages in …") as you move
  into it, only the row you land on; Orca's Where Am I says it. Orca 50 and later say it.
- On Linux, full messages open as plain text unless you turn on the formatted page in Settings.
  Tested with Orca 48 and WebKitGTK 2.50, the page's headings and landmarks could be moved
  between, but Orca didn't read it line by line.
- "Needs you" for desktop sessions depends on the desktop app's turn summary, which it doesn't
  always write. A session without one shows as idle once it stops working.
- Claude Code can delete old transcripts according to `cleanupPeriodDays`. The Chat Place
  keeps copies of Claude transcripts it discovers or reads, under `kept-history/claude` in its
  own data folder. After an original disappears, its chat remains as a **kept chat (read-only)**.
  Copies refresh in the background, including after turns; a transcript deleted before the first
  successful copy cannot be recovered. Rewrites retain the previous copy in `versions`.
  Settings (Ctrl+Comma) shows provider retention on its Chats tab: there Alt+Y reaches the
  report, and Tab reaches the button that opens Claude's settings in your editor.
  Copies have no automatic expiry, are unencrypted, and Back Up Now includes them. They still
  need a backup on another disk. Copies grow by appending what's new, and only a rewritten
  transcript is copied whole (the earlier copy kept in `versions/`). A kept row keeps its
  original session type (Desktop app, Chat Place or Terminal) in Filter Sessions, and Delete Session Permanently on
  it deletes only the copy (on an own chat, the transcript and its copy). Back Up Now leaves out
  kept copies whose original is in the backup too, unless they have earlier versions.
- The Chat Place's own sessions, and terminal sessions, don't appear in the desktop app, so Open in
  Claude doesn't work for them; the app says so.
- Cowork sessions can't be continued here. Their conversation is in the session's own Claude Code
  folder inside the desktop app's files, where `claude -p` on your PC can't resume it, and its
  tools were run by the desktop app. Open in Claude carries on there.
- Claude chats started here have the desktop app's session tools that `/wrap` and similar
  commands use (see Session tools for Claude turns), but not its other tools: reading another
  session's events or stopping it, Remote Control and window tools, the browser pane and computer
  use. Archiving can't change a desktop app session.
- Turns of The Chat Place's own sessions are also spoken by ClaudeSpeak's Stop hook, if that's
  installed, since `claude -p` runs hooks; so a reply can be heard twice.
- The desktop app's file formats are undocumented and could change with any update.

## Developing

Building, testing and releasing: see [DEVELOPING.md](DEVELOPING.md).
