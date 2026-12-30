# The Chat Place keyboard shortcuts

One window, three parts, in Tab order: the session list; the messages of the loaded session; and the reply box with Send and Stop (for a desktop app or terminal session, a read-only note saying where you reply, with provider-specific actions and Continue Here as they apply, in the same place). Shift+Tab goes back the same way. Provider (which AI) and Kind (where the session started) are default session-list columns; View, Session List Columns can remove or reorder them.

This guide uses Windows key names. On a Mac, use Command (Cmd) for Ctrl, Option for Alt and Return for Enter. Open menus from the menu bar (VoiceOver: VO+M), rather than Windows Alt menu sequences.

## Moving around

| Keys | What it does |
| --- | --- |
| Tab, Shift+Tab | Session list, messages, reply box, and back |
| Ctrl+1 | Go to the session list |
| Ctrl+2 | Go to the messages |
| Ctrl+3 | Go to the reply box (or the note, for a read-only session) |
| Ctrl+4 | Go to Express, or from Express back to where you were |
| F6, Shift+F6 | Next or previous part of the window: session list, messages, reply box (when a session is loaded), status bar, and round again |
| Ctrl+9 | Go to the status bar: what was last said, the loaded session, and buttons for how full the context is, sessions that need you and an update; Left and Right move between them, Tab leaves |
| Escape in the messages or the reply box | Back to the session list, on the same session |
| Backspace in the messages | Also back to the session list |

## Access keys, from anywhere in the window, the status bar included (Windows and Linux)

| Keys | What it does |
| --- | --- |
| Alt+L | Go to the session list, on the chat you have open |
| Alt+M | Go to the messages |
| Alt+Y | Go to the reply box; in a chat you can't reply to here, it says so |
| Alt+D, Alt+P | Send, Stop; you stay where you were |
| Alt+O, Alt+I | Commands, Attach Files (Open in Claude in a desktop app chat) |
| Alt+E | Continue Here, in a chat you reply to somewhere else |
| Alt+A | Show or hide tool activity, as Ctrl+T does; you stay where you were |
| Alt+N, Alt+R | New Session, Refresh |

## Session list

| Keys | What it does |
| --- | --- |
| Enter | Load that session and move to its messages |
| Ctrl+O | Open the selected session in the Claude desktop app |
| Ctrl+Shift+L | Copy Session Link (Claude chats): Enter copies a Markdown link that opens the session in The Chat Place; the list also has the bare link, and where they apply its Open in Claude link and claude.ai address |
| Ctrl+Shift+N | Continue the selected chat from the desktop app, a terminal or another app here, as a copy you can reply to (the original isn't changed) |
| Ctrl+Shift+O | Change Permission Mode: Claude permission modes, Codex file access, approval reviewer or Plan mode, or Copilot agent mode, plan mode or Auto for the selected (or loaded) Chat Place session (in Chat, Chat Settings, with Change Model and Change Effort) |
| Ctrl+Shift+W | Read the loaded chat as one page, starting at the selected message: 2 moves from message to message; Alt+P reads it as plain text instead |
| Ctrl+Shift+H | Chat Permissions: the selected (or loaded) Chat Place chat's permission mode, and the commands and tools it may use without asking: for a Claude chat, those it keeps and the rules from Claude Code's own settings for its folder; for a Copilot chat, the commands allowed for it and your rules for Copilot (Delete or Remove takes one back, and Remove All takes them all) |
| F5 | Refresh the list now and put it back in order (it also refreshes itself every few seconds, without moving rows while you're in it) |
| Alt+V, O | Sort Sessions: by status, newest first, oldest first, by title or by folder; the choice is remembered |
| Ctrl+Shift+V | Filter Sessions: choose which sessions are listed, by AI, session type, status, new reply, Remote Control, favorites, group, and whether archived or hidden ones show; the choice is remembered |
| Alt+V, H | Show Sessions: Filter Sessions (F), or Clear Filter (C) to list every session that isn't archived or hidden |
| Alt+V, C | Session List Columns: choose what each session's line says and in what order, such as status first; in the dialog, Enter adds, Delete removes, and Alt+Up, Alt+Down, Alt+Home and Alt+End move |
| Alt+V, U | Message List Columns: choose what each message's line says (who sent it, the message, its cost, its time) and in what order |
| Ctrl+E | Export the selected (or loaded) session as Markdown, a web page or plain text |
| F2 | Rename the selected session (a desktop app or terminal session's new name shows only in The Chat Place) |
| Applications key / Shift+F10 | The session's menu: load, provider-specific actions, copy its link, rename, Remote Control, groups, export, hide or delete |
| Alt+C, N | Chat Settings: the selected (or loaded) chat's Change Model (M), Change Effort (E), Change Permission Mode (P), Chat Permissions (C) and Chat Options (O) |
| Alt+S, C | Remote Control (Claude chats): reach the selected session from claude.ai and your phone (a desktop app session can be continued here with it on) |
| Ctrl+G | Add the selected session to a group (or a new one); Remove from Group and Manage Groups are on the Session menu |
| Delete | Hide the selected session; check Hidden under Show in Filter Sessions to list hidden sessions, and Session, Bring Back Session returns one |
| Shift+Delete | Delete a Claude or Codex chat started here permanently, conversation and all, after you confirm, or The Chat Place's copy of a restored or kept chat (other chats can only be hidden); on an agent conversation, delete the conversation and keep its chats |
| Ctrl+D | Favorite: make the selected (or loaded) session a favorite, or take that back; Filter Sessions can list only favorites |
| Ctrl+F | Show only sessions whose title, folder or what they need contains some text; Escape in the list shows them all again |

## Express

| Keys | What it does |
| --- | --- |
| Alt+V, X | Express on or off: one row at the top of the session list that lists what each chat the list is showing is doing, for the chats with the newest activity (Settings sets how many) |
| Alt+V, P | Sort Express: the same as the session list, or any order the session list has |
| Ctrl+4 | Go to Express from anywhere in the window; in Express, back to where you were |
| Enter on the Express row | Open Express in the messages, on its first chat |
| Up, Down, Home and End in Express | Move between the chats, each read with what it's doing and its newest line |
| Enter in Express | Open that chat |
| Applications key / Shift+F10 in Express | Open the selected chat's menu |
| Delete in Express | Hide the selected chat |
| Shift+Delete in Express | Confirm permanent deletion of the selected chat |
| Shift+Enter in Express | Read that chat's whole latest reply |
| R in Express | Reply to that chat, in a box named for it: Ctrl+Enter sends, Enter starts a new line, and you stay in Express |
| Ctrl+C in Express | Copy that chat's latest reply |
| Alt+Enter in Express | That chat's Properties |
| Ctrl+D in Express | Make that chat a favorite, or take that back |
| Escape in Express | Back to the session list, on the Express row |

## Messages

| Keys | What it does |
| --- | --- |
| Enter, or Applications key / Shift+F10 then Read Full Message | Read the whole message as a formatted page (move by heading, table, list and code block); Alt+P reads it as plain text instead; Escape comes back to it |
| Ctrl+C | Copy the whole message |
| Ctrl+Shift+C | Copy the message's last code block |
| Ctrl+D on a message | Favorite: make the message a favorite, or take that back |
| Ctrl+Enter on a queued message | Send it now: Claude interrupts to answer it; Codex steers it into the running turn without interruption |
| Ctrl+Alt+Enter on a queued message | Steer it: into the running turn now, without stopping it |
| Ctrl+Shift+Z on one of your messages | Retry from Here (Claude and Codex chats): start a new chat just before it, with your message ready to change and send. Claude can also restore files changed with its edit tools in chats started here; Codex doesn't. The new chat keeps the original's settings, and the original chat is kept. Branch from Here (Alt+C, F, or on a message's menu) starts a new chat from that point; in Codex it includes the whole turn containing that message |
| Ctrl+Shift+B, or Applications key / Shift+F10 then Code Blocks | Lists, on Code Blocks for this message: read and copy each code block |
| Ctrl+F, then F3 and Shift+F3 | Find a message containing some text (its whole text, not just the first line), then the next or previous one |
| End | Newest message |
| Ctrl+Shift+I | Lists: code blocks, links, changed files, commands, decisions, tasks, subagents and auto approvals, for this message or the whole chat; it opens on the kind you used last, and the Kinds list (Alt+K) chooses another. From anywhere in it, Ctrl+Page Down and Ctrl+Page Up change the kind (also Cmd+Shift+] and Cmd+Shift+[ on a Mac, and Control+Tab on Windows); Enter reads an item in full (a link opens, a subagent's conversation opens), Ctrl+C copies, typing narrows the list (also from the session list and the reply box) |
| Ctrl+L | Lists, on Links for the whole chat: web, email, session and local file links; Enter opens a link, Ctrl+C copies its address (also from the session list and the reply box) |
| Ctrl+Shift+J | Lists, on Tasks for the whole chat: the task list, each step with whether it's to do, in progress or done |
| Ctrl+T | Show or hide tool activity in the loaded session, and in Codex chats started here, the requests allowed for it |
| Ctrl+O | Open the loaded session in the Claude desktop app |

## Reply box

| Keys | What it does |
| --- | --- |
| Ctrl+Enter | Send (Chat Place sessions only); you stay in the reply box. During a turn it queues the message and sends it when the turn ends |
| Ctrl+Shift+Enter | Send and save as a prompt: asks for the prompt's name (its first words to start with), saves it, then sends as Ctrl+Enter does; Escape at the name neither saves nor sends |
| Ctrl+Alt+Enter | Steer: during a turn, send the message into it without stopping it; the AI takes it in at its next step and carries on. With no turn running, it sends as Ctrl+Enter does |
| Ctrl+Period | Stop the running turn; a queued message goes back in the reply box. Chat, Stop Background Task, just below it, ends one background task and lets the turn carry on |
| Ctrl+/ | Insert a command or skill (Claude and Codex chats; type to search); it goes at the start of the reply box. Codex offers enabled skills and chat controls such as /plan and /compact |
| Ctrl+Shift+F | Attach files or images to your next Claude or Codex message (Attach Files button, Alt+I); Delete in the attachments list removes one |
| Ctrl+V with a picture or files copied | Attach the picture (a screenshot from Win+Shift+S, say), or files copied in File Explorer or the Finder, to a Claude or Codex message |
| Ctrl+Shift+E | Send Reply to Another Chat: the selected reply (or the latest one) goes to another Chat Place chat, Claude, Codex or Copilot, or a new one, labelled with who wrote it; read and change it first, then Enter sends and you go to that chat. In an agent conversation, hands the waiting reply to the other agent |
| Ctrl+Shift+G | New Agent Conversation: two chats, Claude, Codex or Copilot, new or your own, that pass replies to each other; you approve each hand-off, or, once Settings allows it, let them go automatically up to a turn limit |
| Ctrl+Shift+D | Lists, on Changed Files (Claude, Codex and Copilot chats): what changed in the selected message's turn (your latest, if none is selected) or in the whole chat; Enter on a file reads its changes line by line |
| Ctrl+Shift+U | Usage and context: read the active provider's reported context and account allowances and reset times; Ctrl+C copies a line |
| Ctrl+Shift+T | Turn status: how long the provider has been working, on what, what is still running in the background, whether a message is queued, and how far along the task list is |

## Anywhere

| Keys | What it does |
| --- | --- |
| Ctrl+Shift+S | Find in All Sessions: search the messages of every session in the list; Enter on a result loads that session on that message. Pressed again while it searches, it stops |
| Ctrl+B | Favorite Messages: every message you've made a favorite, from every chat; Enter goes to it in its chat, Ctrl+C copies it, Delete takes it out |
| Ctrl+N | New Session: start a chat here, from anywhere in the window |
| Ctrl+Shift+M | New Topic, in a Claude chat started here: name it, then send its first message, which starts it. Earlier messages stay in the list for you but aren't sent to Claude any more |
| F8, Shift+F8 | Next or previous topic in the loaded chat. On a topic's title, Tab goes to the reply box for that topic, and Shift+Delete deletes the topic. Chat, Topics (Alt+C, O) also has Go to Topic, Reply in This Topic, Rename Topic, Export Topic and Delete Topic |
| Ctrl+Shift+4 | Usage and Spending (Cmd+Option+4 on a Mac): every provider's plan limits and API spending in one list, whichever chat is loaded, each with how old it is; Ctrl+C copies a line |
| Ctrl+Shift+A | Answer: approve or deny a tool, answer the provider's questions, or approve its plan (the loaded session first, then another chat waiting for an answer). Escape in the dialog answers later. In your own answer, a plan's note, or a reason for Deny, Enter starts a new line and Ctrl+Enter sends |
| Ctrl+Shift+Y | Ask Aside (Claude and Codex chats): a quick question about the selected (or loaded) chat, answered without the question or answer being added to it; Ctrl+Enter asks, and the answer is read and goes in the Answer box |
| Ctrl+Shift+K | What AI knows about you: choose Claude or Codex, then read local instructions, memories, skills and settings, or open them in your editor |
| Ctrl+Shift+P | Prompts: your saved prompts, to use (Enter puts one in the reply box), add, edit, reorder or delete |
| Alt+Enter | Properties: what can be known about the selected session (or, in the messages, the selected message, and in Express, the chat you're on), one line each; Ctrl+C copies a line. Option+Return on a Mac |
| F1 | This list of shortcuts |
| Alt+H, G | The user guide, read by heading |
| Ctrl+Comma | Settings, in seven tabs: Speech, Reading, Chats, Claude, API Credits, Updates and Codex. Ctrl+Page Down and Ctrl+Page Up change the tab (also Cmd+Shift+] and Cmd+Shift+[ on a Mac) |
| Ctrl+Shift+R | Repeat the last announcement |
| Ctrl+Shift+X | Mute All Sounds: silence every sound at once, or bring them back (Tools, Sounds chooses them) |
| Alt+F4 | Quit |
