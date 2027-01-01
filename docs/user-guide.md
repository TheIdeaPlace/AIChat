# The Chat Place User Guide

This guide uses Windows key names. On a Mac, use Command (Cmd) for Ctrl,
Option for Alt and Return for Enter. Open menus from the menu bar (VoiceOver:
VO+M). The Alt keys listed beside a dialog's settings work on Windows and Linux only. On a Mac,
dialogs follow the Mac's own keys: Return presses the default button, Escape cancels, and Tab or
VoiceOver reach the rest.

The Chat Place is a keyboard and screen reader friendly home for your AI chats. Claude, Codex
and GitHub Copilot CLI chats share one list: read, find and export conversations, hear replies,
send messages in chats started here, and back them up and restore them. **Provider** is which AI a chat uses; **Kind** is where
the chat started, such as the Claude desktop app, a terminal or The Chat Place. More providers,
including Ollama, are planned. Not every feature works for every provider yet: "What works for
each provider" has a table, and each part of this guide says when something is for one provider.

The app's menus and labels say "session", as in File, New Session and the Session List. This
guide says "chat". They mean the same thing: one conversation with an AI.

This guide starts with the everyday things and goes deeper as it goes on. Each part has its own
heading, so your screen reader's heading keys move between them. For every key in one list, use
Help, Keyboard Shortcuts (F1). A glossary at the end explains the terms the guide uses.

The Chat Place is an independent project by Kelly Ford and other contributors, not made, sponsored or endorsed by
Anthropic, OpenAI, Microsoft, GitHub or Meta. Claude and Claude Code are trademarks of Anthropic; ChatGPT and Codex are
OpenAI products; GitHub Copilot is a product of GitHub, a Microsoft company; Muse Code is a product of Meta.

## Before you start

You need:

- Windows 10 or 11, a Mac with Apple silicon, or a Linux PC (x64 or arm64, a preview) at least as
  new as Ubuntu 24.04, Debian 13 or Fedora 40, with Orca for speech.
- For Codex chats: a native Codex CLI and either a ChatGPT sign-in or an OpenAI API key
  for chats on API credits. Codex chats are listed once Codex is
  found; Settings, Codex, Include Codex chats turns them off or on. Claude Code is not required.
- For GitHub Copilot CLI chats (a preview): the native GitHub Copilot CLI, signed in with
  `copilot login` to a GitHub account that has Copilot, and **Include GitHub Copilot CLI chats**
  turned on in Settings. On Windows, install it with `winget install GitHub.Copilot`; on a Mac,
  with `brew install copilot-cli`; on a Mac or Linux, with GitHub's install script
  (`curl -fsSL https://gh.io/copilot-install | bash`). An npm install isn't used. Tools,
  Sign In, **Copilot** says whether it's installed and signed in.
- For Muse Code chats (a preview): Muse Code, installed and signed in, and
  **Include Muse Code chats** turned on in Settings. See "Muse Code chats (preview)".
- For Claude chats: Claude Code, installed with its native installer and signed in to your
  Claude subscription. This is the `claude` command, using the same sign-in as the Claude
  desktop app. The desktop app's own copy of Claude Code isn't meant for other programs, so the
  command is needed even if you use the desktop app. An old npm install of Claude Code isn't
  used.

For Claude chats, install Claude Code by running its installer in a terminal, then run `claude`
once to sign in:

- Mac (Terminal) and Linux: `curl -fsSL https://claude.ai/install.sh | bash`
- Windows (PowerShell): `irm https://claude.ai/install.ps1 | iex`
- Windows (Command Prompt):
  `curl -fsSL https://claude.ai/install.cmd -o install.cmd && install.cmd && del install.cmd`

Or let The Chat Place do it: Tools, Sign In, Claude Code offers to install Claude Code when it
can't find it, and to sign you in when it isn't signed in.

Reading chats costs nothing, because everything the app reads is on your own computer. Each
message you send, and the work the AI does to answer it, is a **turn**. Subscription Codex turns
use your ChatGPT sign-in. Subscription Claude turns count against your plan's monthly Agent SDK
credit; past that credit, turns stop unless you've turned on extra usage, which is billed.
You can instead choose API credits for a new Claude or Codex chat and charge turns to that
provider's key. Tools, Usage and Context (Ctrl+Shift+U) shows where you stand; API costs are
estimated. See Chats on API credits for setup and limits.

### Installing

**Windows:** download `TheChatPlace-windows-Setup.exe` from the newest release on the
[releases page](https://github.com/TheIdeaPlace/AIChat/releases) and run it. It installs for you
only, needs no administrator rights, adds The Chat Place to the Start menu, and starts it. The
portable zip from the same release runs without installing. Unzip it into a new, empty folder of
its own, such as `C:\Users\you\Apps\TheChatPlace`, and it updates itself there (see "Updates").

**Mac:** download `TheChatPlace-macos-arm64.dmg`, open it, and drag The Chat Place onto
Applications. The first time it speaks through VoiceOver, macOS asks whether The Chat Place may
control VoiceOver: allow it, and turn on "Allow VoiceOver to be controlled with AppleScript" in
VoiceOver Utility, General.

**Linux** (a preview): download `TheChatPlace-linux-x64.AppImage`, or
`TheChatPlace-linux-arm64.AppImage` for an Arm PC such as the MNT Reform, put it where you keep
programs, make it executable (`chmod +x`) and run it. Its first start adds The Chat Place to your
desktop's menu. It needs FUSE 2 to run (`sudo apt install libfuse2t64` on Debian 13 and Ubuntu
24.04), and Orca and speech-dispatcher for speech. Claude Code's sign-in opens a web page; without
a web browser, open the link the terminal shows on another computer or phone.

If Claude Code isn't signed in, your chats are still listed; only sending a message needs a
sign-in. Tools, Sign In, Claude Code says whether it is signed in, and offers to sign you in if not.
The sign-in opens in its own window (Terminal, on a Mac; your terminal, on Linux), and The Chat Place checks again when
you've finished. If it can't tell, it says why, for example that Claude Code is too old to ask:
running `claude update` in a terminal fixes that.

A Claude subscription's sign-in runs out after a while, however much you use it. When Claude Code
says when (2.1.318 and later), The Chat Place tells you once a day from 5 days before, and Tools,
Sign In, Claude Code says when too, and offers to sign you in again. If it runs out while chats are
working, the first one that stops says what to do, and any others only that they stopped too. Once
you've signed in, you hear which chats those were. Nothing is sent again by itself.

For Codex, choose Tools, Sign In, **Codex**. It says whether Codex is signed in to ChatGPT. If it
isn't, or is using another kind of credential, it offers to open `codex login` in its own window.
Your browser shows ChatGPT's sign-in page, and The Chat Place checks again when you've finished.
If Codex isn't installed or its status can't be read, it says what is needed.

For GitHub Copilot CLI, choose Tools, Sign In, **Copilot**. It says which GitHub account Copilot
CLI is signed in to. If it isn't signed in, it offers to open `copilot login` in its own window.
Follow its steps, which may give you a code to enter on GitHub's sign-in page, and The Chat Place
checks again when you've finished.
If Copilot CLI isn't installed, it gives the command to install it, and it says so when the only
copy it finds is an npm install, which isn't used. It shows the account Copilot CLI has
recorded; whether that sign-in still works is only known once a Copilot chat sends a message.

## Your first chat

1. Install The Chat Place, and Claude Code, Codex or Copilot CLI, and sign in, as in "Before you start".
2. Start The Chat Place. You're in the session list, which lists the chats already on your
   computer.
3. Press **Ctrl+N** (File, New Session). If more than one provider is available, choose one in
   **Provider**. Check the **Folder** the chat will work in, type what you'd like done in
   **First message**, and press **Ctrl+Enter** (or Start).
4. The chat is loaded and the AI starts work. When it finishes, its answer is announced.
5. If you hear that the chat needs you, the AI is asking permission or asking a question. Press
   **Ctrl+Shift+A** to read it and answer.
6. To reply, go to the reply box (**Ctrl+3**), type, and press **Ctrl+Enter**.
7. Press **Escape** to go back to the session list, on the same chat. Press **Enter** on any
   chat in the list to load it and read its messages.

Next, "Getting more out of Claude" goes through what else you can do, when you'd want it, and
where it is. Codex and Copilot have parts of their own after it.

## Getting more out of Claude

Starting a chat and saying what you want goes a long way, and it's fine to stop there. These
sections are for when you want to know what else you can do. Each starts from a situation you
might be in, says what would help and why, and gives the menu path and key.

They're about Claude chats started here. "Getting more out of Codex" and "Getting more out of
GitHub Copilot CLI" follow. For more detail, see Anthropic's
[Claude Code documentation](https://code.claude.com/docs) and its
[best practices](https://code.claude.com/docs/en/best-practices).

### Claude isn't doing what you meant

Claude finds its own way around your folder, so you don't need to say where things are. Tell it
what it can't find there: what you're after, what you've tried, and what you've already decided.
Compare "fix the login bug" with "people report login fails after the session times out; write a
failing test that reproduces it, then fix it".

- **When you can't tell whether it really worked,** say how to check. Claude does better with
  something it can run that passes or fails, such as a test or a build. Ask it to run the check
  and report what happened.
- **When the job is large or you're not sure what you want,** try "ask me questions until you
  understand this, then write it up in a file". Then start a new chat to build from that file, so
  the building starts clean.
- **When words won't do it,** show it: **Ctrl+Shift+F** (Chat, Attach Files) adds files and pictures
  to your next message, and **Ctrl+V** in the reply box attaches a picture on the clipboard or
  files you copied.
- **When you keep typing the same message,** save it: **Ctrl+Shift+P** (Chat, Prompts) lists saved
  messages, and **Ctrl+Shift+Enter** in the reply box saves what you've typed and sends it.
- **When you've corrected the same thing twice and it's still wrong,** start again. A new chat
  (**Ctrl+N**) with a better first message usually beats a third correction, because the old chat
  still holds the failed attempts. The same goes for a new, unrelated job.

### You want to agree on the approach before anything changes

Use **Plan** mode when a change is large, touches things you care about, or could go several ways.
Claude reads and thinks, doesn't edit your files, and gives you a plan to approve. It's cheaper to correct
a plan than finished work. For a small, obvious change, skip it.

- For a new chat, choose **Plan** under **Permission mode** in New Session (Ctrl+N). For one you've
  started, press **Ctrl+Shift+O** (Chat, Chat Settings, Change Permission Mode).
- When the plan is ready, you hear that the chat needs you. Press **Ctrl+Shift+A** to read it, then
  **Approve**, **Approve, Don't Start** (the plan is right, but build it another day), or
  **Keep Planning** with what to change.

### You keep telling Claude the same things

Each new chat starts knowing only what's written down, so anything you find yourself repeating
belongs in one of two places. Both are ordinary files you can read and change.

- **Instructions (CLAUDE.md files)** are yours to write, for how you always want things done.
  `.claude\CLAUDE.md` in your user folder applies to every chat, and `CLAUDE.md` in a project's
  folder applies to chats in that folder. Put in what Claude can't work out for itself, such as
  how you like replies written or how this project is released, and keep them short, as long ones
  are followed less reliably. Send `/init` in a project's chat and Claude writes a first one for
  that folder. When Claude gets something wrong, you can also say "add that to CLAUDE.md".
- **Memories** are notes Claude keeps for itself as it learns. Say "remember that I prefer…" to add
  one.

**Ctrl+Shift+K** (Tools, What AI Knows About You) lists all of this, along with your skills,
subagents, commands and settings. Enter reads one, and Edit in Your Editor opens it to change it.
If Claude has picked up something wrong, that's where to fix it.

For something only one chat needs, such as "never change the tests" for this job, use
**Instructions for this chat** in Chat Options (Alt+H in New Session, or Chat, Chat Settings, Chat
Options).

### You keep explaining the same procedure

Turn it into a **skill**: instructions Claude follows when you ask for that thing, or send its name
with a slash, such as `/update-projects`. Use one when a job has several steps you'd otherwise
spell out each time, such as publishing a release or writing up the week's work. CLAUDE.md is for
how you always work; a skill is for a particular job, and costs little until it's needed.

- **To see what you have,** press **Ctrl+/** (Chat, Insert Command or Skill) in the reply box. It
  lists your skills and commands, then Claude Code's own, each with its description. Type to
  filter, and Enter puts your choice in the reply box.
- **To make one,** finish the job once, then say "turn what we just did into a skill called
  update-projects". It's saved in `.claude\skills` in your user folder for every chat, or in a
  project's folder for that project. It's listed after your next message.
- **Worth trying from that list:** `/code-review` reviews your changes, and `/verify` has Claude run
  your app to check its work. `/goal` keeps Claude going until a condition you set is met, using
  your plan with every turn; send `/goal clear` to end it, as stopping the turn may not. What's
  there depends on your version of Claude Code.
- **To use what others have written,** a plugin packages skills and agents together. Install one
  with `claude plugin` in a terminal, and what it adds is listed after your next message. A plugin
  can run commands on your computer, so check where it comes from first.

Learn more in Anthropic's guide to [skills](https://code.claude.com/docs/en/skills).

### You want a job done apart from your chat

A **subagent** is a helper with its own instructions, which works separately and reports back only
a summary. Claude uses them by itself, and you can ask, such as "use a subagent to find everywhere
this setting is read".

- **When a job would fill your chat** with searching or long output, a subagent keeps that out and
  brings back only what you need. It still uses your plan, so don't hand off small jobs.
- **When you want an independent look,** a reviewer that didn't write the code hasn't seen the
  reasoning behind it, so it's more likely to question it.
- **To see what they did,** **Tools, Subagents** (Alt+T, G) lists them, and Enter opens one's own
  conversation.
- **To make your own,** ask Claude, such as "make me a code-reviewer agent that reports problems
  and never edits files". It's saved in `.claude\agents`, in your user folder or a project's.
- **To run a whole chat as one,** choose it under **Run as agent** in Chat Options (Alt+H in New
  Session, or Chat, Chat Settings, Chat Options).

Learn more in Anthropic's guide to [subagents](https://code.claude.com/docs/en/sub-agents).

### You want Claude to use another service

**Connected tools** (MCP servers and claude.ai connectors) let Claude act on services outside your
computer, such as WordPress, Notion, GitHub or a calendar. Use one when you're copying things
between Claude and a website, so you can say "post this as a draft" instead.

- **Tools, Connected Tools (MCP)** (Alt+T, C) lists what the chat has, and whether each is
  working. Sign In (Alt+S) signs one in, and Details (Alt+D) names what it can do.
- You add new ones outside The Chat Place, on [claude.ai's connector settings](https://claude.ai/customize/connectors)
  or with `claude mcp` in a terminal. "Getting started with connected tools" walks through
  adding one to try.
- If a command-line tool does the job, such as `gh` for GitHub, Claude can use that without
  connecting anything. Just ask.

### You want Claude to use your browser

**Claude in Chrome** lets Claude use your Chrome or Edge browser: open pages, read them, fill in
forms and click. Claude chats here can use it once you have the Claude in Chrome extension
installed and signed in to the same claude.ai account as Claude Code. Then:

- It's on in Claude chats on your subscription, new and old, from their next message.
  **Settings, "Let Claude use Chrome"** turns it off or on. Until you change it, it's on if
  Claude Code has found the extension on your computer.
- Ask for it by name the first time, for example "Using Chrome, open example.com and tell me
  what's on it." Keep Chrome open while Claude works in it.
- The first time in a chat, Claude in Chrome asks to "create a browser window and read your
  tabs", and often to "open a new browser tab". Then each website asks your permission, as
  "Claude in Chrome wants to navigate on example.com", and again for reading, clicking or typing
  there. **Allow for This Chat** lets it use that site for the rest of the chat. A local address
  counts with its port, such as 127.0.0.1:8765. In Auto mode, sites Claude Code judges safe may
  not ask at all.
- Claude keeps the tabs it opens in a tab group of the chat's own, and finds them again on your
  next message, as long as Chrome stays open. A copy of the chat starts with a group of its own.
  Claude often closes its tabs when it's done: ask it to leave a tab open if you want to come
  back to it. It sees only its own tabs, not the ones you opened.
- It isn't available in chats on API credits: Claude Code keeps it off with an API key. Claude is
  told so, so it says so rather than sending you to a setting.

**You stay in The Chat Place.** You ask, answer Claude's permission requests and hear its
answer here. Claude works in the browser in the background. You go to the browser mainly to sign
in to a site, solve a CAPTCHA or close a pop-up box. Claude stops when it needs you; ask it to
say what to do there (see "Working from here, not in Chrome"). The browser does need to be open:
open it yourself, maximized (see "Known problems"), or ask Claude to start it. Claude asks to run
a command to do that.

**When the site doesn't need a sign-in:**

1. In a Claude chat, ask for what you want, such as "Using Chrome, find today's opening hours on
   the library's website."
2. Answer the permission requests here as they come (see above). **Allow for This Chat** covers
   that site for the rest of the chat.
3. Claude gives you the answer in the chat. Before you let it send, submit or buy anything, check
   what it's about to do (see "What it won't do").

**When the site needs you to sign in:**

1. Ask the same way, such as "Using Edge, tell me how my bank accounts are doing today."
2. If the site isn't signed in, Claude stops at its sign-in page and says so in its reply.
3. Switch to the browser with Alt+Tab and sign in yourself, including any security code. Claude
   never types passwords, codes or account numbers.
4. Come back to The Chat Place and tell Claude you're signed in. It carries on from there.

While the browser stays open, you may not need to sign in again: Claude works in the site as you
until the site signs you out. Some sites sign you out after a while idle, and some when you close
the browser, so leave it open between tasks.

**More than one browser.** If the extension is in more than one browser, such as Chrome and Edge,
or on another computer, Claude asks you here which one to use, and usually sticks with it for
later messages in the chat. Pick the one where you're already signed in to the sites you need. A
browser on another computer can stay in the list for hours after you've closed it there. If you
can't tell the browsers apart by their names, ask Claude to send a Connect request to every
browser, then go to the one you want and choose Connect in its Claude in Chrome extension.

**Keep the work in a chat here.** The extension also has its own Claude panel in the browser.
Chats you start in that panel are claude.ai chats: they're listed in your claude.ai chat history,
and The Chat Place can't list or search them. Start web tasks in a Claude chat here instead, and
they stay in the session list with your other chats. With Remote Control on, you can also reach
that chat from claude.ai or the Claude app on your phone (see "Remote Control").

**What Claude can do in Chrome.** More than open pages and click. Its tools let it:

- Go to pages, go back and forward, and open, switch between and close its own tabs.
- Read a page: its text, its layout as a list of the things on it (links, buttons, fields), or a
  search of it for something you describe ("the Submit button").
- Click, type, press keys, scroll, drag, and fill in form fields, check boxes and lists.
- Take screenshots, and record what it does as an animated GIF.
- Read the page's console messages and the network requests it made, and run JavaScript in it:
  useful for checking a web page you're building.
- Upload a file to a page's upload field, up to 10 MB. The file has to be one the chat can read:
  in its folder, or a folder you've added to the chat. It refuses key and password files, such as
  `.env`, `.pem` and `.key` files and anything in `.ssh`.
- Resize the window, and choose between browsers when more than one has the extension (see "More
  than one browser" above).
- Work in sites you're already signed in to, such as Gmail, Google Docs or GitHub, as you.

Things to ask, for example: "In Chrome, open my calendar and list tomorrow's meetings", "Fill in
this form from contacts.csv", "Check the console on localhost:3000 for errors", "Copy the prices
on this page into a CSV file" or "Record a GIF of signing up on my test site".

**Working from here, not in Chrome.** You can stay in The Chat Place and let Claude tell you what's
in Chrome, switching to Chrome with Alt+Tab only when you have to. Ask Claude:

- **To describe a page in words:** "What's on the page you have open? List the headings, links and
  form fields", or "Read me the main article". Claude usually tells you an article in its own
  words rather than reading it out word for word.
- **What tabs it's using:** "Which tabs have you got open, and what's in each?" It knows only the
  tabs it opened.
- **To tell you when it needs you:** "Tell me when you need me to go to Chrome and do something,
  and what." Claude stops at a sign-in page, a CAPTCHA or a pop-up box anyway; this way its reply,
  which The Chat Place announces as usual, says what to do there.
- **To save what it sees:** "Take a screenshot and save it in my Documents folder", then open the
  file yourself. Claude may ask to run a command to copy it there. "Record a GIF of what you do"
  saves the GIF where Chrome saves downloads, usually your Downloads folder.
- **What size it's working at:** "What size is the page in the tab you're using? Check
  window.innerWidth and window.innerHeight." With Chrome maximized it's your screen's width and a little less than its height;
  something like 400 by 500 means the tab is too small (see "Known problems").

**What it won't do.** It stops and asks you to sign in, type passwords or solve CAPTCHAs yourself.
It won't trade stocks, enter sensitive information such as card or ID numbers, or follow
instructions it finds on a page or in an email. It can fill in a signup or checkout form if you
ask, so check what it's about to do. Adult and pirated-content sites are blocked; banking and
other financial sites ask your permission first, like any other site. If a page puts up a
pop-up message box, Claude can't get past it: close it yourself and tell Claude to go on. Browser
work counts against your plan's usage, and more than ordinary chat.

**Known problems.** These are Claude in Chrome's, and happen in Claude Code too:

- **Maximize Chrome before you ask Claude to browse.** Claude works in its own tabs in the
  background, and each keeps the size Chrome's window had when Claude opened it. If the window was
  small then, sites show their phone layout and screenshots are tiny. Resizing and reloading
  doesn't fix a tab that's already open: maximize Chrome and ask Claude to open a new tab.
  Windows 11 is adding a setting that does this for you: **Open apps maximized**, in Settings,
  Accessibility, Visual effects, which maximizes every app's window as it opens. It came to Windows
  Insiders in August 2026 and to Release Preview in September 2026, so your Windows may not have
  it yet.
- **A tab opened by a link can be left behind.** If a link opens a new tab, Claude may not be able
  to close it afterwards. The same can happen to a blank tab when Claude closes its other tabs.
  Close it yourself with Ctrl+W.

The extension keeps its own list of sites you've always allowed: open the extension, then its
menu (three dots), **Extension settings**, Permissions. Anthropic describes it all in more detail:

- [Get started with Claude in Chrome](https://support.claude.com/en/articles/12012173-getting-started-with-claude-in-chrome)
- [Use Claude Code with Chrome](https://code.claude.com/docs/en/chrome), which is how chats here use it
- [Claude in Chrome permissions guide](https://support.claude.com/en/articles/12902446-claude-in-chrome-permissions-guide)
  and [Use Claude in Chrome safely](https://support.claude.com/en/articles/12902428-use-claude-in-chrome-safely)
- [Claude in Chrome troubleshooting](https://support.claude.com/en/articles/12902405-claude-in-chrome-troubleshooting)

Computer use, which lets Claude use your other apps, isn't available in chats The Chat Place runs.
Claude is told so, so it says so plainly and uses what it has, such as Chrome or web search,
rather than asking you to turn it on. Computer use is a preview in the desktop app, off until you
turn it on, and not on every plan.

### You want Codex to use your browser

Codex chats run here cannot use the Codex or ChatGPT desktop app's built-in browser,
browser extension, native computer use or Codex Cloud. This applies to subscription and
API-credit chats. No setting here turns these features on for Codex; **Let Claude use Chrome**
applies only to Claude. Codex is told these limits in each chat, including reopened chats
and copies, so it can explain them instead of sending you to a setting.

An MCP browser server you have configured and explicitly enabled through
**Tools, Connected Tools (MCP)** is a separate tool. Codex can use tools actually available in that chat, or ask you to
check a page in your own browser.

### You're asked too often, or you want more control

- **Asked too often:** **Auto**, the default for a new chat, has a separate check review each action.
  It runs what passes and blocks the rest, and asks you when one of your own rules says to, or
  after repeated blocks. That means fewer questions, not a guarantee of safety. **Accept edits**
  changes files without asking, for when you'll review the changes afterwards. Press **Ctrl+Shift+O** to change a chat's mode, even during a turn. When Claude asks
  the same thing again and again, **Allow for This Chat** keeps a rule for that chat, and
  **Ctrl+Shift+H** (Chat, Chat Settings, Chat Permissions) lists those rules.
- **Want to watch each step:** **Manual** asks before anything that needs approval. Use it in a
  folder you don't know well, or for work you can't easily undo.
- **Something must never be skipped:** put it in Claude Code's settings, not in instructions.
  Instructions are requests that Claude reads and usually follows. A "never allowed" rule, or a
  **hook** (a command Claude Code runs itself at a set moment, every time), is enforced whatever
  Claude decides. If you keep adding emphasis to an instruction and it's still missed, this is what
  you need. Ask Claude to add one, and see
  [Anthropic's guide to hooks](https://code.claude.com/docs/en/hooks-guide).
- **Claude stops to ask about small decisions:** an **output style** changes how it writes and works.
  **Proactive** starts work and makes reasonable assumptions instead of asking. Choose one in Chat
  Options (Alt+H in New Session, or Chat, Chat Settings, Chat Options), or set it for every chat in your Claude Code
  settings.

For how all of this fits together, see "Permissions and questions".

### Claude's heading the wrong way while it works

You don't have to wait for a turn to end, and which key to use depends on how far off it is.

- **Slightly off, or you've thought of something:** steer. **Ctrl+Alt+Enter** sends your message into
  the running turn, such as "not that file" or "also update the README", and Claude carries on
  with it in mind.
- **It can wait:** queue. **Ctrl+Enter** during a turn sends your message when the turn finishes. If
  it can't wait after all, Ctrl+Enter on the queued message sends it now.
- **Badly off:** stop. **Ctrl+Period** ends the turn and anything it started, and you can then say
  what you want instead. To end just one thing, such as a build, and keep the turn, use Chat,
  Stop Background Task, just below Stop Running Turn.
- **Not sure what it's doing:** **Ctrl+Shift+T** (Chat, Turn Status) says, **Ctrl+T** (View, Show Tool
  Activity) adds each step to the messages, and **Ctrl+Shift+J** (Tools, Tasks) lists its steps.

### You want to go back, or try something else

Going back in the conversation, and branching, each make a new chat and keep the original as it
was, so neither loses anything. The difference is whether you want to take something back or to
try something as well.

**Use Retry from Here** (**Ctrl+Shift+Z**, on one of your own messages) when you'd ask differently
if you could do it again. It goes back to just before that message, with your message in the reply
box to change and send. It asks what to take back:

- **Conversation only:** the conversation went astray but the files are fine, or nothing changed.
  Long wrong turns also leave clutter in the context, and this clears them out. It's the choice
  to begin with, as it changes no files. Tell Claude about any files that have changed since, as
  its conversation no longer says.
- **Conversation and files:** Claude went the wrong way and changed files you don't want, and you
  haven't changed them yourself. For example, you asked it to rework a dialog, and you wish you'd
  asked for something smaller.
- **Files only:** the discussion was useful and you want to keep what Claude now understands, but not
  what it did. No new chat is made, and the dialog's button reads **Put Files Back**. Tell Claude
  the files were put back, and what to do differently.

**Use Branch from Here** (**Alt+C, F**, or a message's menu) when you want to try something else from
that point and keep what you have. It works on your messages and Claude's replies, and changes no
files. For example:

- Claude has laid out two options. Carry on with one, then branch from that reply to explore the
  other.
- You've had a long discussion and want to start a side job that needs all of it, without cluttering
  the chat you're working in.
- You want to ask "what if we did it this way?" and may well throw the answer away.

A branch copies the conversation, not the files. Both chats work in the same folder, so if both
are changing files, they can overwrite each other's work. Have only one change files at a time, or
ask the branch to work in its own git worktree. After branching, neither chat learns what the other
does unless you tell it.

**Use Ask Aside** (**Ctrl+Shift+Y**) instead when you only have a question, such as "which file did
you change for the login bug?". Nothing is added to the chat, and it works during a turn.

**Use Continue Here** (**Ctrl+Shift+N**) when the chat you want started in the desktop app or a
terminal. Those are read-only here, so this makes a copy of your own to carry on with.

**Read this before going back in the files.** It can't be undone. It affects every file Claude
edited anywhere in the chat, not only since that message, and anything you've changed by hand since
Claude last changed those files is lost. It doesn't put back what a build or script changed, or files
only a subagent changed. It works only in chats started here, for messages sent with this version or
later, and not while another chat is working in that folder. The dialog's What Happens box names the
files, and "Going back: Retry from Here and Branch from Here" has the details. For work you care
about, also ask Claude to commit to git as it goes, as that's a history you can always go back to.

### You need to find something in a chat, or which chat it's in

- **What changed:** **Ctrl+Shift+D** (Tools, Changed Files) lists the files Claude changed with its own
  edit tools, so you can read the changes. Files changed by a command, such as a script, aren't
  listed: ask Claude, or use git, to see those.
- **Something in this chat:** **Ctrl+Shift+I** (Tools, Lists) gathers its code blocks, links, files,
  commands and decisions, and **Ctrl+Shift+W** (View, Read Full Chat as a Web Page) opens the whole
  chat as one page, to move through by heading.
- **Which chat it was in:** **Ctrl+Shift+S** (View, Find in All Sessions) searches the chats the list is
  showing. You can also ask Claude, such as "find the chat where we fixed the upload test".
- **Something you'll want again:** **Ctrl+D** on a message makes it a favorite, and
  **Ctrl+B** (Tools, Favorite Messages) lists your favorites from every chat (see
  "Favorites").

### A chat has grown long

A chat's **context** is what Claude has in front of it, and it has a limit. Claude Code makes room
by itself when it's nearly full, by replacing earlier messages with a summary, and details can be
lost along the way.

- **To see where you stand:** **Ctrl+Shift+U** (Tools, Usage and Context) says how full it is, what
  fills it, and how much of your plan's limits you've used.
- **To make room on your terms:** send `/compact` at a break in a long job, and say what matters,
  such as `/compact keep the test results`.
- **To keep it from filling up:** start a new chat for a new job, and ask a subagent to do very large
  searches and reports.
- **To ask about something else in the same chat:** Chat, Topics, New Topic (**Ctrl+Shift+M**). What
  came before stays in the messages for you and isn't sent to Claude. See "Topics".

### You want better answers, or to use less of your plan

**Model** and **Effort** can be set in New Session, or changed with **Change Model** and
**Change Effort** in Chat, Chat Settings. Stronger models and more effort use your plan faster, so match them to the
job.

- **Opus** suits most hard work, **Sonnet** costs less on everyday work, and **Haiku** suits small,
  well-defined jobs. Default uses your Claude Code setting.
- **Raise the effort** when details are easy to miss, such as a bug in code you didn't write, and
  lower it for quick jobs.

### You want to use API credits instead of your plan

Tools, API Keys opens on **Provider**, whose choices say whether each has a key, for example
"Claude (Anthropic), key added" and "Codex (OpenAI), no key". The rest of the dialog is about
the provider chosen there.

For **Codex**, open **Tools, API Keys** (Alt+T, P), choose **Codex (OpenAI)** under
**Provider** (Alt+P), paste your OpenAI key into the masked box, and choose **Add Key**.
**Test Key** checks it with a small paid request. Each provider has its own limits and total:
both start at $20 overall and about $2 a message. **Save Limits**, **Reset Total** and
**Release Held** apply to the provider selected here. Release Held asks first, because the
released money may represent spending that could not be counted.

In **New Session**, choose **Codex**, then **API credits** under **Charge to**. The subscription
is the default and a chat's billing never changes. The app uses a separate Codex home and
keeps your ChatGPT sign-in separate. Continue on API Credits waits for your first Send; the conversation is a hidden prefix to your message. Cancelling Send keeps only your message in the reply box. **Continue on API Credits** makes a new chat with a text
copy of the earlier conversation; that first message may cost more.

The model list offers priced models and other models advertised by Codex's API-key home.
Priced models are gpt-5-nano, gpt-5.4-nano, gpt-5.4-mini, gpt-5.4, gpt-5.5,
gpt-5.6-sol, gpt-5.6-terra, gpt-5.6-luna, gpt-6-astra, gpt-6-sol, gpt-6-luna and
gpt-6.1-sol. Other models say **price unknown**. Availability depends on your OpenAI account.
Ultra effort is not offered on API credits.

Every priced OpenAI cost says **estimated**, using prices checked November 19, 2026.
Codex costs assume OpenAI's standard pricing. If your OpenAI project is set to use Priority processing, Codex chats cost more than The Chat Place estimates.
Reasoning is included in output, and cache writes are counted
where reported. Long-context models use conservative surcharge rates: twice input and cache,
one and a half times output, because cumulative counters cannot prove the request's band.
Each model uses its own maximum input and output. GPT-5.6 Sol's promotional price expires
at 10:00 UTC on November 29, 2026; after that it says price unknown unless the table is updated.

Before your first message with **price unknown**, a required question explains that your
OpenAI key will be charged and your dollar limits cannot stop a message. Cancel is the
default. Enter or Escape on the warning keeps your message; Tab reaches Cancel,
then Send on API credits. Changing the model or restarting the app requires the question again.
Turning off the optional first-message question in Settings does not turn this warning off.

Every paid send still says **Sent on API credits to** the chat's name, even with announcements
off. After an unpriced reply, you hear, for example, **testing replied; used 12,400 tokens, cost unknown**. This notice stays spoken with the cost setting off. Tokens count input plus
output; cached input and reasoning are included in those figures.

Each unpriced message keeps a per-message **allowance** against the overall limit, normally
$2, or the remaining overall allowance. This can block later messages but cannot cap a
message's actual cost. Send Now (Ctrl+Enter) holds another allowance for a steer.
Usage and Context (Ctrl+Shift+U), Properties (Alt+Enter), the status
bar and Tools, API Keys identify unpriced usage. Unknown-only spending says **cost unknown**.
Mixed spending says **priced spending $X, plus unpriced usage**. The status bar gives a short
total; Usage and Context gives the token details.
Input, cached-input, cache-write and output tokens are saved across restarts. Reset Total
starts a new overall usage total; Properties keeps the chat's history. Release Held frees
inactive allowances without deleting token history.

**Stop** counts reported usage and, when possible, adds a ceiling for one interrupted request:
**estimated, at most**. With price unknown, Stop says cost unknown and keeps the allowance;
it cannot give a dollar ceiling. Missing usage or a stream error can keep credit held. Release Held
becomes available once that message is no longer running. A refused key releases the unused
hold; replace it in API Keys and send again. Connected services, hosted search, automatic
review, subagents, compaction, goals, Ask Aside and copies cut at an earlier turn are not
available on OpenAI credits. Human approvals and full-history API copies are available.

If a price expires during a turn, the turn continues with cost unknown and its allowance
held. Only later tokens enter unpriced usage. The reply notice says the price expired
and counts only those unpriced tokens. Queued messages come back unsent with a
confirmation reason. Stopped or failed unpriced replies say **stopped** or **failed**;
incomplete counts say **at least** or **tokens not reported**.

For **Claude**, the existing Anthropic API options work as follows.

If you have prepaid credit on an Anthropic API key, a Claude chat can spend that instead of
your Claude subscription.

1. Add the key in **Tools, API Keys** (Alt+T, P): paste it in the Claude API key box and choose
   **Add Key**. **Test Key** checks it with a request that costs less than a cent. The same
   dialog sets the limits: The Chat Place stops API chats once it has spent $20, and stops any
   one message at about $2, until you change them. On a Mac, the first message on API credits
   may bring up a keychain question for "security": choose **Always Allow**.
2. In **New Session** (Ctrl+N) choose **API credits** under **Charge to**. Fable is offered for
   these chats. To carry on a chat you already have, use **Chat, Continue on API Credits**: it
   makes a new chat that picks up from the old one, whose first message costs more because the
   whole conversation goes again. **Chat, Continue on Subscription** is the way back once your
   plan has room again: another new chat, on your subscription, that picks up from the one on
   API credits. The first chat always stays as it was. If your plan hasn't reset and usage
   credits are on in your Claude account, they pay for it, and the question before it says so.

You always know when a message is on API credits: the chat's row says "Claude API credits" in
its Charged to column, the window's title says "API credits", each message you send is said to have gone on API credits once Claude Code has
it ("Sent on API credits to Budget", with your message read back after it; always said, even
when announcements are off, and said once more if another announcement cuts it off before
Budget says anything of its own. Until it's said, the status bar shows "Sending on API
credits…"), the first one in each
chat asks "Send on API credits?" (Enter sends, Escape doesn't), each reply, stopped message and
Ask Aside answer says what it cost, and
the status bar shows what the chat and The Chat Place have spent in a Claude chat. In a
Codex chat it shows The Chat Place's estimated priced total and any unpriced token count.
Usage and Context (Ctrl+Shift+U) gives the Codex chat's figure and what's held.

**What each chat and each reply cost.** The Session list's **Cost** column, just after Charged
to, says what a chat on API credits has spent in all, in the words Properties (Alt+Enter) uses:
"$1.42" for a Claude chat, "an estimated 3 cents" for a Codex chat, or "cost unknown for 12,400
tokens" for a Codex model with no known price. It's left out for chats on a subscription,
chats started outside The Chat Place, and chats that haven't spent anything yet. Each reply in a
chat on API credits ends with what it cost, in the words you heard: "Cost: 19 cents", "Cost: an
estimated 3 cents", or "Cost: unknown, 12,400 tokens". It's at the end of the reply's line in the
messages list, and the last line when you read the whole message (Enter) or its formatted page.
It's kept with the chat in The Chat Place's own files, never in Claude Code's or Codex's, so it's
still there after a restart. Copy leaves out the cost line, so a reply you paste elsewhere doesn't
carry it; an exported chat keeps it. It's there even with "Give the cost of each API-credit reply"
turned off in Tools, Settings; that setting only changes what you hear. A reply's cost covers
the whole turn it ended, tool calls included.

A chat's charging can't be
changed once it's made. Your key only goes to Anthropic, whatever a settings file says, and a
key Anthropic refuses is said within seconds. Claude.ai connectors and Remote Control aren't
available in Claude API chats. Copilot chats cannot use API credits. Older releases of
The Chat Place don't list chats on API credits.

**When a limit is reached**, for Claude and Codex alike: a message that reaches the per-message
limit stops and says so, and you can send another. Once the overall limit is used up, a message
stops at what was left of it and says it was the overall limit. After that, nothing is sent
on API credits until you raise the limit or reset the total in Tools, API Keys; your message
stays in the reply box. If other chats' messages were holding part of the limit, you can send
again once they finish.

In a Claude chat on API credits, Usage and Context (Ctrl+Shift+U) ends with the API credits
details. In a chat on your subscription, they're one line just before your plan's limits, which
stay last: what's been spent and what's left of the limit. For the rest (today, the last 7 days,
and spending by model and by chat), open Usage and Context from a chat that uses API credits.

These totals count only what The Chat Place spends. The Claude Console and the OpenAI dashboard
show everything charged to your account, including other apps using the same key, so their
totals can be higher. To see The Chat Place's spending there too, make a key just for it: both
let you create several keys and show spending for each.

### Seeing all your usage and spending at once

**Ctrl+Shift+4** (Cmd+Option+4 on a Mac), or Tools, Usage and Spending, lists every usage and
spending figure The Chat Place has, for every provider, whichever chat is loaded. Each provider
has a heading row, then one row per figure. Each row says what period it covers and how old it
is, such as "Weekly limit: 85% used, resets on Friday at 3:00 PM. From your last Claude turn,
2 hours ago." Providers you haven't used here aren't listed. Usage and Context (Ctrl+Shift+U)
stays about the loaded chat.

- **Claude plan:** your plan's limits, as the last Claude turn in The Chat Place reported them.
  They're kept when you close The Chat Place. A limit that has reset since says so rather than
  giving the old figure. Turns in the Claude desktop app or a terminal don't update them.
- **Check Claude now** gets fresh figures by sending one short message on Haiku, the cheapest
  model, with no tools. It uses a little of your plan's limit, so it asks first. The message
  isn't kept, and doesn't appear in the session list.
- **Claude API credits** and **OpenAI API credits:** what The Chat Place has recorded spending
  today, in the last 7 days and since the total was reset, and what's left of your limit.
- **Check Codex now** (Alt+X) reads your ChatGPT limits without sending a message or opening
  a chat. It's available when Codex is enabled. If the check fails, earlier figures stay listed.
- **Codex plan** and **GitHub Copilot:** the latest figures read, with how long ago that was. A Codex limit read longer ago than it
  lasts, such as a 5-hour limit read yesterday, gives the figure as it was then and says it may
  have changed since.
- **Muse Code plan:** your plan and its limits, from the last time Usage and Context read them in
  a Muse Code chat, with how long ago that was. A limit that has reset since says so rather than
  giving the old figure, and one read longer ago than it lasts gives the figure as it was then and
  says it may have changed since. If Muse Code answers with no limits, the last figures stay,
  unless your plan has changed (it's no longer active, or it's a different plan): then the new
  plan is shown, with its limits not yet reported.
- **Set Starting Balance** (Alt+B) is for promotional or bought API credit. Choose the provider,
  type the amount and the date it started (such as 2026-12-01), and choose Save. The list then
  says, for example, "About $18.60 left of $50.00, from spending recorded in The Chat Place
  since December 1. Spending outside The Chat Place isn't counted." Remove Balance takes it away.
  This is separate from the spending limits in Tools, API Keys, which are unchanged.
  If part of the spending record was damaged since that date, it says the damaged part can't be
  counted, so the amount may be wrong.
- **Refresh** (Alt+R) reads the figures again. Ctrl+C copies the selected row, and Ctrl+Shift+C
  copies every row. Escape closes.

### Understanding model costs

The costs The Chat Place shows in the Cost column, at the end of each reply, in the status bar,
in Usage and Context, in Properties and in Tools, API Keys are a guide to what you're spending,
not a bill.

- **They're this copy's own count.** The Chat Place counts only what this copy of it sends, on
  this computer. It doesn't see other computers, other apps, or anything else using the same key.
  **Reset Total** in Tools, API Keys starts its count again.
- **They're estimates.**
  - A Claude cost is what Claude Code reports for each message, from Anthropic's prices.
  - A Codex cost is worked out by The Chat Place from OpenAI's prices, checked November 19, 2026,
    and the usage Codex reports. That's why Codex costs are always said as "estimated".
  - A Codex model with no known price shows the tokens it used instead of a cost.
- **Input read from the cache costs much less.** Each message sends the whole conversation again,
  and the provider keeps a copy of it for a while, called a cache, so it needn't work through it
  all each time. Claude charges a little more to write to its cache. That happens on a chat's first
  message, for what each message adds, after a change of model or effort, and once the copy has
  expired. Usage and Context has a chat's figures.
- **Your actual charge can differ.** Price changes, discounts, taxes, credits, OpenAI's Priority
  processing, and usage that couldn't be counted (a message stopped partway, say) all make the bill
  differ from The Chat Place's figures.
- **The final word is your provider's.** For Claude chats, that's the Claude Console's usage and
  billing pages (Anthropic). For Codex chats, it's the OpenAI dashboard's usage and billing pages.
  To find The Chat Place's own spending there, give it a key of its own.

### You want several chats or agents working at once

- **Several jobs:** start another chat with **Ctrl+N** and leave the first working. You hear when each
  finishes or needs you, and **Ctrl+Shift+A** goes to whichever is waiting.
- **Several chats changing one repository:** in New Session, choose **A new worktree** under **Work in**
  (Alt+I), so each works on its own copy and branch and they can't overwrite each other.
- **A second opinion on one reply:** **Ctrl+Shift+E** (Chat, Send Reply to Another Chat) sends it to
  another chat, Claude's to Codex, say.
- **Two agents working together:** **Ctrl+Shift+G** (File, New Agent Conversation) passes each one's
  replies to the other, such as one building while the other reviews. Builder and reviewer, Second
  opinion, Debate, and Plan and do are ready-made.
- **Seeing what every chat is doing:** turn on **Express** with View, Express (Alt+V, X). A row at the
  top of the session list says how many chats need you and how many are working; Enter on it lists
  them, in the session list's order, each with what it's doing and its newest line. Enter opens one, R
  replies to it in a box named for it, and Escape goes back. View, Sort Express (Alt+V, P) gives it
  an order of its own instead, newest first, say. Ctrl+L there lists the links in the latest reply of the
  chat you're on, and Ctrl+Shift+B its code blocks. Once it's on, **Ctrl+4** (View, Go to Express)
  goes to Express from anywhere in the window, and pressed again there goes back to where you were:
  the same chat, on the same message or in the reply box. The Applications key or Shift+F10 opens
  the selected chat's menu. Delete hides the chat. Shift+Delete asks before permanently deleting
  a supported chat. On a Mac use Fn+Delete and Fn+Shift+Delete. See "Express" in the README for the rest.
- **Checking in when you're away:** Session, Remote Control lets you follow a chat started here on
  claude.ai or your phone. It copies the conversation to claude.ai, where it stays. See "Remote
  Control".

When Claude sets a check for later in a Claude chat on your subscription ("I'll look at the pull
request again at 2:00 PM", or a `/loop`) or a watch, the chat stays open for it while The Chat
Place is open, and Claude's answer is announced when the check runs. See "Replying" for what you
hear, and when a check can't be kept. Scheduling your own prompts, and checks that run while The
Chat Place is closed, aren't something it does yet; the Claude desktop app has scheduled tasks.

## Getting more out of Codex

Much of "Getting more out of Claude" is true of Codex too: say what it can't find for itself, say
how to check the work, and use one chat for one job. These sections are what's different in a Codex
chat started here. See also OpenAI's [Codex documentation](https://developers.openai.com/codex).

Some of the Claude part doesn't apply: Claude's Run as agent and Output style choices, Claude Code's own commands such
as `/init` and `/code-review`, restoring files and Remote Control.

### Codex: agree on the approach first

Press **Ctrl+Shift+O** (Chat, Chat Settings, Change Permission Mode) and choose **Plan**, as for Claude, or press
**Ctrl+/**, choose `/plan` and press **Ctrl+Enter**, then choose **Plan**. Codex then makes a plan
in later turns, keeping the file access it had. When you're ready for it to carry the plan out,
choose one of the other modes in Change Permission Mode, or **Default** in `/plan`.

### Codex: decide what it may do

A new chat can edit files in its folder, and asks you about anything beyond that. To have it look
around first, choose read-only under **Permission mode** in New Session, or press **Ctrl+Shift+O**
(Chat, Chat Settings, Change Permission Mode), and allow editing when you're ready. **Automatic approval review**
asks you less. On Windows, editing needs Codex's sandbox set up: see "Setting up the Windows
sandbox". For the rest, see "Permissions and questions".

### Codex: stop repeating yourself

Instructions go in `AGENTS.md` files, as CLAUDE.md does for Claude: `.codex\AGENTS.md` in your user
folder for every chat, and `AGENTS.md` in a project's folder for that project. **Ctrl+Shift+K** (Tools,
What AI Knows About You, with Codex chosen in Provider) lists them with its memories, skills and saved
prompts.

For a procedure you keep explaining, make a skill. **Ctrl+/** lists your enabled skills, and the one
you choose goes in as `$name` and is sent with your next message. If one chat shouldn't use or add to
memories, choose `/memories off` from Ctrl+/ and send it.

For this chat alone, use **Chat Options** (Alt+H in New Session or Continue Here;
Chat, Chat Settings, Chat Options later). Instructions are sent with each Codex turn. Codex can change files in
the more folders only when its permission mode lets it edit files. Codex takes the changes between
turns: choose OK during a turn and the dialog stays open with what you typed, saying to press OK
again once Codex has finished. A folder you remove is left out of the next turn.

### Codex: follow delegated work and progress

**Tools, Subagents** lists the work Codex handed to subagents, including ones another subagent
started and ones Codex has archived. Read Conversation opens one. A subagent's request says which
subagent is asking, and you can allow its commands only once at a time.

**Show Tool Activity** (Ctrl+T) shows the summaries of its reasoning that Codex gives, as it works
and later. They aren't read out as replies. When Codex retries, you hear it once, with the Service
trouble sound, and Turn Status
says why until the turn moves on. Your message isn't sent again.

Codex can list, search and read the chats in The Chat Place's list, and hide an idle one. It can't
hide its own chat, an open chat or one that's working. This works only while The Chat Place is
running, and not in Ask Aside.

### Codex: change course or go back

- **Heading the wrong way:** **Ctrl+Alt+Enter** steers the running turn. **Ctrl+Period** stops it, and
  queued messages come back to the reply box. They can't be changed while they wait, so stop first
  if you need to.
- **Taking something back or trying something else:** Retry from Here and Branch from Here each make a
  new copy and keep the original, for the same reasons as in Claude. They take back the conversation
  only, so your files stay as they are. The copy keeps the original's permission mode, model,
  effort, Chat Options, connected tools and Plan mode, as a Claude copy does. A branch includes the
  whole turn containing the message you chose.
- **Just a question:** **Ctrl+Shift+Y** (Chat, Ask Aside) asks without adding to the chat, and works
  for Codex chats started elsewhere too.

### Codex: long chats, other services and models

- **A long chat:** choose `/compact` from Ctrl+/ and send it while the chat is idle. **Ctrl+Shift+U**
  shows how full the context is and your account's limits.
- **Other services:** **Tools, Connected Tools (MCP)** lists the servers set up in Codex and apps from
  ChatGPT. Add a server with `codex mcp add` in a terminal. A tool can't be turned on or off in the
  chat itself: **Copy with Tool On** or **Copy with Tool Off** (Alt+O) makes a new copy of the chat
  with that choice, and the original keeps its tools. Like any Codex copy, it keeps the original's
  other settings. Sign In reads you the real web address before
  opening it; finish signing in in the browser, then press Refresh if needed. Reconnect tries the
  servers again. A tool's forms and web pages come up in Answer (Ctrl+Shift+A), as for Claude; a
  request The Chat Place can't show at all is declined for you.
- **A harder or lighter job:** **Change Model** and **Change Effort** (Chat, Chat Settings) work while the chat is idle.
  Each starts with **Codex's default**. Change Model's names the model that is now, and a chat on
  Codex's default moves with it at each turn if it changes later. On a chat with no model chosen, Change
  Effort offers the efforts of Codex's default model, and choosing one puts the chat on that model.
  A model Codex no longer lists can't take an effort: Change Effort says so, and Change Model
  chooses another.
  See [Choosing a model in Codex](https://github.com/TheIdeaPlace/AIChat/blob/main/docs/codex-model-guide.md).
- **Pictures and files:** **Ctrl+Shift+F** (Chat, Attach Files) adds them to your next message.

## Getting more out of GitHub Copilot CLI

Copilot chats are a preview here. Turn them on in Settings first: see "Turning them on". See also
GitHub's [Copilot CLI documentation](https://docs.github.com/copilot/how-tos/copilot-cli).

They offer less so far. Not yet available in Copilot chats: **Ctrl+/** (and a message starting with a
slash is refused), attachments, steering, Retry from Here and Branch from Here, Ask Aside, Chat Options,
Change Effort, Connected Tools and What AI Knows About You.

### Copilot: agree on the approach first

Use plan mode. Choose it under **Permission mode** in New Session, or press **Ctrl+Shift+O**. Copilot
works out a plan and doesn't edit your files. When you're happy with it, press **Ctrl+Shift+O** and
choose **Agent**.

### Copilot: stop repeating yourself

Put instructions in `.copilot\copilot-instructions.md` in your user folder for every chat, or in
`.github\copilot-instructions.md` or `AGENTS.md` in a project's folder for that project.

### Copilot: be asked less often

Copilot asks before every command and file change, even ones that only read. Press **Ctrl+Shift+O** and
choose **Auto**, or keep a rule with Allow for This Chat. See "Fewer questions: Auto, your rules and
Allow for This Chat" for what these will and won't answer.

### Copilot: use less of your allowance

Different models cost different numbers of premium requests, so choose a lighter one for small jobs
with **Change Model** (Chat, Chat Settings), which shows each one's cost. **Ctrl+Shift+U** shows what's been used.

### Copilot: change course, or get another view

- **Heading the wrong way:** **Ctrl+Period** stops the turn, and queued messages come back to the reply
  box.
- **Stuck:** try Ctrl+Period first. If commands keep asking, or that doesn't help, **Restart Copilot**
  (Alt+S, in Chat, Chat Settings, Chat Permissions) stops Copilot and what it started, in every Copilot chat.
- **A chat started in Copilot CLI:** press **Ctrl+Shift+N** (Continue Here) to carry on here. Your first
  message goes with the conversation so far, as text.
- **Another view:** bring Copilot into an agent conversation with **Ctrl+Shift+G**, or send it another
  AI's reply with **Ctrl+Shift+E**.

## The window

The window has three parts, in Tab order:

1. The **session list**: every chat, one per line.
2. The **messages** of the chat you've loaded.
3. The **reply box**, with Send and Stop. For a chat you reply to somewhere else (the desktop
   app, a terminal, Codex or Copilot CLI), the same place holds a short note saying where you
   reply, followed by the Open in Claude and Continue Here buttons that apply to it (see Kinds
   of chat).

Tab and Shift+Tab move between them, and Ctrl+1, Ctrl+2 and Ctrl+3 go straight to each one.
Ctrl+4 goes to Express, if it's on, and from there back to where you were. F6
and Shift+F6 move between the parts and the **status bar**; Ctrl+9 goes straight to the status
bar. Escape in the messages, the reply box or the status bar takes you back to the session
list, on the same chat.

**Access keys** (Windows and Linux) work from anywhere in the window, the status bar included:

- **Alt+L** goes to the session list, on the chat you have open. **Alt+M** goes to the messages,
  and **Alt+Y** to the reply box.
- **Alt+D** sends and **Alt+P** stops. **Alt+O** is Commands, **Alt+I** is Attach Files (Open in
  Claude in a desktop app chat), **Alt+E** is Continue Here, **Alt+N** is New Session and
  **Alt+R** is Refresh. You stay where you were, and come back there when a dialog closes.
  After attaching files, you're in the reply box with them.
- **Alt+A** turns Show tool activity on or off, as Ctrl+T does, and you stay where you were.
- When a key's control isn't there, such as Alt+Y in a chat you can't reply to here, it says so
  and you stay where you are.

On a Mac, use Cmd+1, Cmd+2, Cmd+3 and Cmd+9 and the menus instead.

If you haven't started any supported chats yet, the session list is empty and the messages say
so: start a chat with File, New Session (Ctrl+N), or in a supported desktop app or a terminal,
and it appears in the list.

### The menus

Every menu item has an underlined letter, so Alt, the menu's letter and the item's letter reach
any command.

- **File** (Alt+F): new chats and agent conversations, Continue Here, exporting, Backup, and Exit.
- **Session** (Alt+S): the chat selected in the session list: load it, open it in Claude,
  Properties, Favorite, copy its link, rename it, Remote Control, groups, hiding and deleting, and
  an agent conversation's members and hand-offs.
- **Chat** (Alt+C): the chat you've loaded, and replying to it: Answer, Ask Aside, stopping a
  turn, Turn Status, commands, attachments, prompts, Steer, sending a reply to another chat,
  Retry and Branch from Here, and Chat Settings.
- **View** (Alt+V): moving between the parts of the window, what the session list shows and in
  what order, tool activity, Refresh, reading a whole message or chat, Find, and repeating the
  last announcement.
- **Tools** (Alt+T): Lists, Links, Tasks, Subagents, Favorite Messages, Changed Files, Usage and Context, Usage and
  Spending, What AI
  Knows About You, Connected Tools, signing in to Claude Code, Codex and Copilot, Sounds, Mute All
  Sounds, Customize Keyboard Shortcuts and Settings.
- **Help** (Alt+H): the user guide, Keyboard Shortcuts, Sound Tutorial, Check for Updates, Report
  a Bug and About.

### Changing keyboard shortcuts

**Tools, Customize Keyboard Shortcuts** (Alt+T, K) lists every command whose key you can change,
in menu order. Each row says the command, its key or "no key", "changed" if you changed it, and
which menu it's on, such as "Prompts, Ctrl+Shift+P, Chat menu". Type in **Filter** (Alt+F) to
narrow the list by name, key or menu.

- **Change Key** (Alt+C, or Enter on a command) opens a small dialog with the focus in a **Key**
  box. Press the keys you want. What you pressed is said and shown, with what would happen: that
  nobody has it, that another command has it now (it moves to this one, and that one has no key),
  or why it can't be used. **Assign** (Enter) gives it; **Try Another** clears it; Escape changes
  nothing. In the Key box, Tab and Shift+Tab still move on, and (not on a Mac) Alt with a letter
  still presses a button. A key that can't be a shortcut at all is answered as such.
- **Remove Key** (Alt+R, or Delete on a command) leaves a command with no key; it's still on its
  menu.
- **Reset to Default** (Alt+D) gives a command its own key back, and **Reset All** (Alt+A) does it
  for every command, after asking.

A change works at once: the menus show the new key, Help, Keyboard Shortcuts (F1) lists your
keys and says which you changed, and what The Chat Place says, such as "Ctrl+Shift+A answers",
names your key. Your keys are kept in `keys.json` in The Chat Place's folder, so Back Up Now
includes them.

Some keys can't be given to a command, and the dialog says why: keys the window keeps for itself
(Enter, Ctrl+Enter, Delete, Ctrl+C, F6, Shift+F10, Alt+F4 and the like), Insert, the arrow and
other moving keys, a letter on its own or with only Shift, Alt with a letter (the menus' and
buttons' letters), Ctrl+X, Ctrl+V, Ctrl+A, Ctrl+Z and Ctrl+Y, and on Windows Ctrl+Alt with a
letter, number or mark, which types a character on many keyboards (AltGr). On a Mac, Command+Q,
H, M and W and Command+Shift+Q and Z belong to macOS, and Settings, About and Quit keep their
keys in the app menu. A few commands keep their keys for one part of the window, and aren't in
the list: Hide Session (Delete), Delete Session Permanently (Shift+Delete), Send and Save as
Prompt (Ctrl+Shift+Enter) and Steer (Ctrl+Alt+Enter).

A screen reader may take a key before The Chat Place sees it. To give a command a key your
screen reader uses, tell it to pass the next key on first: Insert+3 in JAWS, Insert+F2 in NVDA.

### The status bar

The status bar has several parts. **Left Arrow** and **Right Arrow** move between them, **Home**
and **End** go to the first and last, and **Tab** leaves the status bar. Your screen reader's
read-status-bar key reads all the parts at once.

- **What was said last**, or "Ready".
- **The loaded chat** and what it's doing, or "No session loaded".
- Buttons, shown only when there's something to act on:
    - **How full the context is**, such as "Context 62% full": it opens Usage and Context.
    - **How many chats need you**, such as "2 sessions need you": it selects the first one in the
      session list.
    - **An available update**, such as "Update available: 0.4.1": it offers to install it.

### On a Mac

This guide gives the Windows keys. On a Mac:

- Ctrl is the Command key: Command+N for a new chat, Command+Enter to send, and so on.
- Menus are in the menu bar, which VoiceOver reaches with VO+M. Where this
  guide says View, Show Sessions, Filter Sessions, that's the View menu's Show Sessions, then
  Filter Sessions. Settings is in the app
  menu, The Chat Place.
- A context menu, the Applications key on Windows, is VO+Shift+M.
- The Delete key differs from place to place. In the session list, and on a queued message, use
  the forward Delete key, Fn+Delete. Each place this guide mentions Delete says which Mac key
  works there.

### On Linux

The keys are the Windows ones: Ctrl+N, Alt for the menus (F10 works too), and the Menu key or
Shift+F10 for a context menu.
Orca reads each message whole as you arrow through the messages. Orca
before version 50 doesn't say a list's name as you move into it; Orca's Where Am I says it.

## Reading a chat

### Finding it in the list

Each line in the session list reads the chat's title, its folder, its state and when it was
last active, for example: "Fix the release build, QuickMail, needs you: Choose a version number,
active 1 minute ago". To hear the state first, or to leave some parts out, see "Choosing what
each line says" below.

The states are:

- **Needs you:** the chat is waiting for you, for a permission, a question or a plan. Its line
  says what for when it knows. In a Claude chat started here, a turn that failed, or tools that
  were refused, also show as needs you until the next turn starts, and so does an error Codex
  reports in a Codex chat.
- **Working:** the AI is working on a turn.
- **Idle:** the chat is waiting for your next message.
- **Status unavailable:** The Chat Place can't check what a Codex or Copilot chat is doing right
  now, for example a chat that may be open in another app, or a chat whose connection was lost.
  It doesn't mean the work has finished, and nothing is announced when it does. In a Codex chat
  started here, Stop (Ctrl+Period) checks it again. With the default columns, a Codex or Copilot
  chat's line leaves this state out unless there's more to say.

For a Claude desktop app chat, "needs you" means the desktop app's summary of its latest turn
says it's waiting on you. Answer it in the desktop app (Ctrl+O). The desktop app doesn't write
that summary after every turn, so a desktop chat can be waiting on you and still show as idle.

By default, chats that need you come first, then the ones that are working, then the rest,
newest first. The list refreshes itself every few seconds. While you're in it, rows stay where
they are, so nothing moves under you; F5 puts the list back in order.

F5 also says how many chats there are: "10 sessions: 2 need you, 0 working." With a filter on,
every count is about the chats in the list: what the filter shows and how many of all your chats
that is, then how many of those need you and are working, such as "Showing needs you: 2 of 14. 2
need you, 0 working."

To find one chat among many, press **Ctrl+F** in the list and type part of its title, its
folder or what it needs. The list shows only the matches, you hear how many, and the list's
description says so ("matching "build", 3 of 139"). Escape shows them all again. Press Ctrl+F
again while a find is on and the box holds that text, selected: type to replace it.

### Loading it

Arrowing through the list doesn't load anything, for any provider. Press **Enter** on a chat to
load it: you move to its messages and hear, for example, "Loaded Fix the build, 12 messages."
Pressing Enter on the chat that's already loaded takes you back to where you were in it.

### Reading the messages

The newest message is last, and you start on it. Each line is "You:" or the provider's name,
such as "Claude:" or "Codex:", and the **whole message** in words. On screen it's cut off at the
list's edge. Headings and list items are sentences, and a code block is what it is, such as "Code
block, Python, 14 lines". With Show Tool Activity on, marks such as stars, underscores, pipes and
backticks stay in a command. If you'd rather have just the first line, turn that off in Settings,
Reading messages. While a reply is being written, the line you're on stays as it is until you
leave it, unless the message's first line changes.

To read a full chat that way, press **Ctrl+Shift+W** (View, **Read Full Chat as a Web Page**). It
works for every provider and opens on the selected message. Each message is a level 2 heading
saying who wrote it and when, so **2** moves from message to message, and **H** also stops at the
headings inside a reply. It shows the messages in the list, so tool activity is there only with Show
Tool Activity on, as level 3 headings naming what each did. It's a snapshot: close it and press the
key again to see later messages. Escape puts you back where you pressed the key.
**Read as Plain Text** (Alt+P) shows the same chat in a text box, at the same message.

Press **Enter** on a message to read it as a formatted page. There, your screen reader's browse
mode moves by heading (H), table (T), list (L) and code block (each code block is a region: R in
JAWS, D in NVDA). Web links open in your browser; safe local files open in their default app. **Read as Plain Text** (Alt+P) shows the message in
a plain text box instead, to read by line, word and character. Escape closes either one and puts
you back on the same message. On Windows the formatted page needs Microsoft's Edge WebView2
runtime, which comes with Windows 11; without it, Enter opens the plain text box. On Windows,
closing the page hides and empties its window rather than closing it, and the next message loads
into it. While hidden it holds an empty page, and nothing is on screen or reachable until you open
another message. If WebView2
stops working, the formatted page closes within half a minute, the message opens in the plain
text box, and you hear that the formatted view stopped working. Messages then open as plain text
until you restart The Chat Place. On Linux,
Enter opens the plain text box unless you turn on the formatted page in Settings, Reading
messages; it needs WebKitGTK, and Orca 48 moved through its headings but didn't read it line by
line.

On a Mac the page works the same way. VoiceOver's rotor (VO+U) lists its headings, tables, links
and landmarks, VO+Command+H moves by heading, and with Quick Nav on, H, T and L work as above.
Read as Plain Text is Option+P, and Command+W closes the page as well as Escape.

Other things you can do with a message:

- **Ctrl+C** copies the whole message.
- **Ctrl+Shift+B** lists the message's code blocks, by language and size, with each one's code to
  read and copy. **Ctrl+Shift+C** copies the last code block at once.
- **Ctrl+Shift+I** lists code blocks, links, changed files, commands, decisions, tasks and
  subagents, for this message or the whole chat, and **Ctrl+L** goes straight to its links: see "Lists" below.
  **Ctrl+F** and **Ctrl+Shift+S** find text in this chat or in all of them: see "Finding
  things" below.
- The Applications key (or Shift+F10) opens the message's menu.

Claude's questions to you appear as "Claude asked: …" followed by "You answered: …". Tools Claude
was refused appear as "Permission denied: …".

### Seeing what the AI is doing

**Tool activity** is what the AI does between messages: the commands it runs, the files it reads
and changes, and what came back. It's hidden until you turn on **Show Tool Activity** (Ctrl+T,
View, Show Tool Activity, or the "Show tool activity" check box below the messages). With it on,
the tool calls appear among the messages, and the open chat's are also spoken as they happen, so
a long turn isn't silent: "Using Bash: git status; Read: main.py." A run of calls is gathered up
and said together ("Using Read 4 times, then Bash."), and it never cuts off your screen reader.

Show Tool Activity belongs to each chat, and it's remembered. Turn it on in one chat to follow
its work, and the others stay as they were; load that chat again, even after closing The Chat
Place, and its tool calls are shown again. You hear which chat it changed: "Tool activity shown
in Fix the build." Continue Here keeps it on in the copy if it was on in the chat you continued.
With no chat loaded, Ctrl+T says so and changes nothing. A chat's tool calls also count in
Links, Export and Find in All Sessions only when it's on for that chat.

With Show Tool Activity on, a Claude chat also shows Claude's **thinking**, where Claude Code
kept its text: "Claude, thinking: …" before the reply it led to. Most thinking is kept without
text, so many chats have none to show. Thinking is never spoken as it happens; Enter reads it in
full, and Copy, Find and Export treat it like the other tool activity. It never counts as Claude's
reply, so the Last message column and the reply announced at the end of a turn leave it out.

### Command results and compaction

A chat's **context** is the part of the conversation the AI has in front of it as it works. It
has a limit, and **compaction** makes room: it replaces the earlier conversation with a summary.
Claude Code does this by itself when the context is nearly full, or when you send `/compact`.

In Claude chats:

- Claude Code's own commands, such as `/compact` and `/context`, show their output as
  **Claude Code** messages, even with Show Tool Activity off. A command that fails shows as a
  **Claude Code error** message.
- After a compaction you hear that it happened, and the messages have a
  **Conversation compacted** row. When Claude Code reports how many tokens the context used
  before and after, the row and the announcement say so, and Usage and Context shows the new
  figure. The announcement waits until the read-back of a message you've just sent has
  finished.
- The summary that replaced the earlier conversation is shown only with Show Tool Activity on.
- Long command output is shortened, with a note saying so, in the app and in exports. Terminal
  colors and formatting codes are taken out. The conversation itself isn't changed.
- When a command's result is announced, you hear a short summary of it, even at the Full
  announcement level. At Silent, it's on the status bar only.

### The task list

On longer work, Claude keeps a list of its steps: what it plans to do, which step it's on, and
which are done. The Chat Place reads that list for any Claude chat, including desktop app and
terminal chats. In Codex chats started here, it keeps the steps Codex reports, so they're still
there when you open the chat again. Codex chats started elsewhere have no task list here. A
plan Codex proposes in the conversation is separate from the task list.

- **Ctrl+Shift+J** (Tools, Tasks) lists the steps in the provider's order, each with "to do", "in
  progress" or "done". Enter reads a step in full.
- **Ctrl+Shift+T** (Turn Status) and **Properties** say how far along it is: "Task 3 of 7:
  Running the tests. 2 done." Once work has stopped, they say where: "Stopped at task 3 of 7".
  Turn Status leaves out a list that's finished or from an earlier turn.
- When a step is marked done in the loaded chat, you hear it: "Done: Run the tests. 4 of 7."
  That's only at the Full announcement level, and it never cuts off what's being read.

The AI decides when work is worth a list, so short turns usually have none. The list keeps its
last reported states after a turn finishes, fails or is stopped, or a later message has no task
update. In Claude chats started here, Claude keeps a list only because The Chat Place asks it to,
as the desktop app does. **Settings, "Let Claude keep a task list"** (Alt+K) turns that off from
the next turn. That setting applies only to Claude.

### Suggested messages

After a reply, Claude can suggest what you might send next, such as "write the script" after it
has proposed one. Turn it on with **Settings, "Suggest what to send next after each reply"**. It's
off at first.

- **When a reply comes with a suggestion,** it's put in your message box, selected, and the
  **Prompt suggested** sound plays. The suggestion itself isn't read aloud. With sounds off or
  muted, or when the sound is held back during a presentation, you hear "Prompt suggested"
  instead (unless announcements are set to Silent), and the status bar says a suggested message
  is in your message box. Not every reply has one: Claude suggests something only when there's a
  likely next step.
- **Type to replace it.** Because it's selected, whatever you type takes its place. An arrow key
  keeps it and moves the cursor, so you can change it. **Ctrl+Enter** sends it as it stands, with
  anything you've attached.
- **Only into an empty box.** If you've typed something, or the chat has a draft waiting, your text
  is left alone and the suggestion isn't put in.
- **It isn't your draft.** Leave the chat with the suggestion untouched and it's offered again
  when you come back. Change it and it's your draft like anything you typed; delete it and it's
  gone.
- Your next message clears it, and each chat keeps its own.
- It works in Claude chats started here on your subscription. Chats on API credits don't ask for
  suggestions, because each one is an extra request that the reply's cost wouldn't include. Codex
  and Copilot chats don't have them: neither offers suggestions to other apps yet.
- **It needs a recent Claude Code:** 2.1.326 sends suggestions, 2.1.286 doesn't. In a terminal,
  `claude update` brings yours up to date. If Claude Code's own record says suggestions aren't on
  for your account, the setting says so, and a chat tells you once, after a reply.

## Sounds

Sounds tell you what a chat is doing without a word being said: you can hear tools running with tool activity off, and know a chat needs you from across the room. They're off until you turn them on. A sound adds to what's announced or on the status bar, and never replaces it, so nothing is lost with sounds off.

This is a first version, and we'd like to hear which sounds help, which annoy, and what's missing. **Report a Bug** on the Help menu reaches us.

### Turning them on

Open Tools, **Sounds**, turn on **Play sounds**, and choose OK. In the same dialog:

- **Disable Windows sound for The Chat Place's notifications** is off to start. Windows plays its own sound with each notification, so with these sounds on you can hear two when a chat finishes while you're in another window. Turn this on if you'd rather hear only The Chat Place's. On Windows only.
- **Volume** starts at 80%. It's separate from your system and screen reader volume.
- **Sound scheme** is Glass, Soft bell, Wood, or a scheme of your own (below). Glass, Soft bell and Wood play the same melodies in a different tone, so a sound means the same thing in any of them.
- The chat you have open always makes every sound, and Answer sent plays whenever you answer, for any chat. The next two settings decide what else you hear from the other chats.
- **Tool sounds play for** is for Tick, which plays each time a chat runs a tool: **The open chat only** (to start), or **The open chat and chats started in The Chat Place**, which also hears the ones working in the background. A busy chat makes many, so several at once are hard to follow. A desktop app, Cowork or terminal session ticks only while it's open, as that's when its transcript is being read.
- **Other sounds play for** is for every other sound but Answer sent, such as a file changing, a chat finishing, needing you or failing: **The open chat and every chat in the list** (to start), **The open chat and chats started in The Chat Place**, or **The open chat only**.

To mute every sound for a while, use **Mute All Sounds** (Ctrl+Shift+X), below.

### What you'll hear

Every event has a sound of its own, and events that belong together sound alike: work going on is a soft tick, your messages leap up an octave (and drop one when you take one back), answers rise, something wrong falls or wavers, and a chat needing you repeats one note fast and then leaps up. Arrowing through a chat's topics, you hear one short, soft sound at most for a key.

| Event | Sound |
| --- | --- |
| Tool ran | Tick: one very soft, very short high note, whether tool activity is on or not |
| File changed | Write: two notes together settling onto a lower one, soft and short, once the change has worked |
| Still working | Hum: one faint low note, after 20 quiet seconds of a turn in the loaded chat. A long command or long thinking reports nothing, so this tells you it hasn't stopped |
| Message sent | Send: a quick leap up an octave |
| Message queued | Hold: one note three times, each softer |
| Message steered into the turn | Bend: the send with a step on the way up, for a message that goes into the running turn without stopping it |
| Steered message taken | Taken: a soft, quick climb of four notes, when Claude has your steered message |
| Queued message sent | Release: the held note leaping up into a send, when a waiting message goes on its own |
| Queued message removed | Withdraw: the held note dropping down instead, quietly, when you remove a queued message |
| You stopped a turn | Stop: a quick, damped drop, low |
| Reply finished | Rise: three notes rising |
| Another chat finished | Low rise: the same rise, lower and softer |
| Agent reply handed on | Pass: the rise's start, then a leap up like a send, a little softer, when an agent conversation passes one agent's reply to the next by itself. A reply that waits for you is Reply finished (or Another chat finished) |
| Ask Aside answered | Aside: three quiet notes, down and back |
| Needs you | Call: one note three times fast, then a leap up, for a permission, a question or a plan to approve |
| Answer sent | Answer: the send's leap, then a step down to the call's note, when your answer to a question, a permission, a plan or a form has gone. It plays for any chat |
| Turn failed | Fall: four notes falling |
| Message not sent | Bump: a note slipping down, then dropping, when a message comes back to you |
| Ask Aside not answered | Aside fall: the aside's start, bending down instead of coming back |
| Service trouble | Waver: two low notes wavering, when Claude is retrying or has moved to another model, or a Codex or Copilot chat has a connection problem or its turn was cut short without you stopping it, and with each retry a Codex or Copilot chat says. A turn that ends with an error is Turn failed |
| Usage or context warning | Alert: high notes, alternating |
| Conversation compacted | Settle: a chord settling down into one low note |
| Message from another session | Knock: two knocks, then a lower note answering, when another Claude Code session sends a message into this chat (shown as "From another session") |
| Prompt suggested | Taps: two light high taps, when Claude's suggested next prompt is put in your message box (see "Suggested messages") |
| Reached the end of a list | Edge: one soft, short note, when Up or Home on the first row of the session list or the messages list, or Down or End on the last, has nowhere to go. The same sound as QuickMail's |
| Moved into another topic | Open: one low note opening into a bright chord, when you arrow onto the title of a different topic from the one you were in (see "Topics: many questions in one chat") |
| Top of a topic | Ceiling: the end of a list's note, then up, resting high, when you arrow up onto the title of the topic you're in |
| Bottom of a topic | Floor: the end of a list's note, then down, resting low, when you arrow onto a topic's last message |

When a lot happens at once, some sounds are left out so it never turns into noise. A tick is skipped if another sound is playing, and there's at most one every fifth of a second. The same sound doesn't repeat within a second. **Needs you** and **Turn failed** go first.

### Sound Tutorial

Help, **Sound Tutorial** (Alt+H, T) lists every event by name. Arrow to one and press **Space** or **Enter** to hear its sound, in the scheme and at the volume you use, even when sounds are off or muted. If the event has no sound, it says "No sound"; if its sound file of your own is missing, it says so and plays the built-in sound instead, as the event would. Escape or **Close** closes it. It changes nothing: to choose sounds or another scheme, use Tools, **Sounds**.

Tools, **Sounds** has a **Sound Tutorial** button too (Alt+U). From there it plays the scheme and volume showing in Sounds, with changes you haven't kept yet, so you can hear them before you choose OK. Closing it takes you back to the button.

### Changing a sound

In **Sound events**, arrow to an event: each row says the event and its sound, and the list's name says how many events have a sound. **Sound** chooses another, or None. **Preview** plays what's showing, at the volume and in the scheme showing, even when sounds are muted or off. **Space** on an event plays its sound the same way, so you can arrow through the list and hear each one. **Sound Tutorial** (Alt+U) plays every sound too, even with sounds off. **Choose File** uses your own WAV file, which has to be 16-bit, at most 30 seconds and 5 MB. It's copied into the scheme's own folder, so it goes with your backups and doesn't matter if the original moves. If it can't be played later, the event's usual sound plays instead.

**Remove File** takes your sound file off the event, which goes back to its built-in sound. The file is deleted when you choose OK, unless another event in the scheme still uses it.

Changes belong to the scheme showing: changing an event in Glass leaves Wood as it was.

Each scheme keeps its sound files in a folder of its own, inside the `sounds` folder in The Chat Place's data folder (`%APPDATA%\TheChatPlace\sounds` on Windows), including Glass, Soft bell and Wood when you give them files of your own. A scheme only uses the files in its own folder.

### Sound schemes

A sound scheme is a sound for each event. Glass, Soft bell and Wood come with The Chat Place, and you can make your own, share them, and take ones others have made. **Scheme Actions** (Alt+A in Tools, Sounds) has:

- **New Scheme** starts a scheme of your own with every event silent, so you give sounds only to the events you want. A scheme of your own can use any built-in sound in any tone, such as "Rise (Soft bell)", and your own files.
- **Copy Scheme** starts from the scheme showing instead, with copies of its sound files.
- **Rename Scheme** and **Delete Scheme**, for schemes of your own. Deleting a scheme deletes its sound files too.
- **Reset Scheme** puts Glass, Soft bell or Wood back to how it comes, and deletes your sound files for it.
- **Export Scheme** saves the scheme showing, and any sound files of yours it uses, as one `.tcpsounds` file. **Import Scheme** adds one as a new scheme of your own. If one of its sound files can't be used, you're told how many events now have no sound.

QuickMail has sound schemes too, but its events are different, so a QuickMail scheme can't be imported here, and you're told so.

**Browse Gallery** (Alt+B) lists schemes others have made and shared, each listened to before it's published. Each row says the scheme, who made it, and how many events have a sound; **Details** has its description and license. **Add** (or Enter on a row) takes one as a new scheme of your own. A scheme you've added says "Added", and one with a newer version in the gallery says "Update available", where **Update** replaces your copy. For The Chat Place it has two so far: **Essentials**, only the sounds you'd otherwise miss, and **River Voicing Glass**, where each Glass sound is followed by a voice saying what happened, which helps while you learn the sounds. If the gallery can't be reached, it says so, and **Reload** tries again. The Chat Place checks the gallery's signature and every file before using anything from it.

Nothing you do with schemes is kept until you choose OK, and no sound file is deleted until then. Files you choose, or a scheme brings in, are copied straight away; choose Cancel and they're deleted again.

### Mute All Sounds

**Ctrl+Shift+X**, or Tools, **Mute All Sounds**, silences everything at once, including a sound that's playing. Press it again to bring them back. It says "Sounds muted" or "Sounds on", even with announcements set to silent.

### When sounds hold back

On Windows, sounds that happen on their own hold back during a presentation or while a program is full screen. Sounds that answer what you just did still play. Windows doesn't let apps tell when Do Not Disturb is on, so sounds still play then: use Mute All Sounds.

## Finding things

### In this chat

**Ctrl+F** in the messages (View, Find) finds the next message containing some text. It searches
each message's whole text, not just what its line shows. **F3** and **Shift+F3** find the next
and previous match, going round from the other end when they reach one, and saying so. The Find
box opens with the text you last looked for selected, so typing replaces it.

### In every chat

When you can't remember which chat you talked about something in, press **Ctrl+Shift+S**
(View, Find in All Sessions) and type a word or phrase. It works from anywhere in the window. The
Chat Place searches the whole text of every message in every chat the session list shows, so
if you've narrowed the list with Filter Sessions (Ctrl+Shift+V) or Ctrl+F, only those are
searched. Case doesn't matter. Tool calls and their results are searched only in chats with
Show Tool Activity on.

You hear "Searching 32 sessions for "migration"" and can carry on while it works. A long search
says how far it's got every ten seconds ("Searched 12 of 32 sessions"). Press Ctrl+Shift+S again
to stop it.

When it's done, a list of the messages found opens. Its title says how many and for what first:
"The Chat Place: 6 results for "migration", Find in All Sessions". Each line gives the chat,
who wrote the message, when, and the words around the match, such as "Fix the build, Claude,
yesterday 10:42: …the database migration ran…". Within a chat the newest message comes first.
The list's name, and the Searched box under it (Alt+S), say how many messages were found in how
many chats, how many chats were searched, and how many had no transcript to read (Claude
Code deletes old ones). It stops at 500 messages.

Press **Enter** (or Go to Message) to load that chat on that message: you hear "Loaded Fix
the build. Message 14 of 30: …". If the message isn't shown there, for example because it was a
tool call and Show Tool Activity is off in that chat, you hear so. Escape closes the list
without loading anything.

If you've moved on by the time the search finishes (to another dialog, another place in the
window, or another app), the list doesn't jump in front of you. You hear how many were found and
"Press Ctrl+Shift+S to see them", and Ctrl+Shift+S then opens them. They wait for ten minutes,
until you change the list's filter, or until you start a new search. With no match, you
hear "No messages contain …" and no list opens.

### Favorites: chats and messages to come back to

Some messages are worth keeping to hand: a short list of commands, say, that you go back to and
copy from. **Ctrl+D** (Session, Favorite: Alt+S, V) makes what you're on a favorite:

- **On a message** in a chat's messages, that message. You hear "Message added to favorites."
- **On a chat** in the session list or Express, that chat. Anywhere else, such as the reply box,
  it's the chat you have open.

Ctrl+D again takes it back. Favorite is also on the menu of a chat and of a message (the
Applications key or Shift+F10), checked when it's one. Any chat you can open can have favorites,
from any AI, including read-only ones from desktop apps and terminals.

A favorite message's line starts with "Favorite", so F goes to the next one in the list. A
favorite chat's line says "favorite" after its title. The line you're on isn't read again when you
mark it; you hear it there when you come back to it. Favorite chats stay where they are in the
list. To see only them, clear Not favorites under Favorites in Filter Sessions (Ctrl+Shift+V).

**Ctrl+B** (Tools, Favorite Messages: Alt+T, F) lists your favorite messages from every
chat, the one you marked last first. Each line gives how the message starts, its chat, who wrote
it and when. The **Message** box below it (Alt+M) has the whole message, to read by line.

- **Enter** (or Go to Message) opens its chat on that message. An archived or hidden chat opens
  too, and stays out of the session list.
- **Ctrl+C** (or Copy Message) copies the whole message as it was written.
- **Copy Code Block** (Alt+B) copies one of its code blocks, exactly as written. With more than
  one, you choose which.
- **Delete** (or Remove from Favorites, Alt+R) takes it out of your favorites. The message stays
  in its chat.

The same commands are on the list's menu.

**If a chat goes, its favorite messages stay.** The Chat Place keeps a copy of a message when you
make it a favorite. If you delete the chat, the message is still in the list to read and copy, and
Enter says the chat is gone. When Claude Code removes an old chat's transcript, Enter still opens
The Chat Place's kept copy of the chat (see "Chats Claude has deleted"), if there is one. The
question before a chat is deleted says how many favorite messages stay. Removing one whose chat can't be opened asks
first, since that copy may be the only one.

Favorites are kept on this computer and aren't shared with your others. Back Up Now saves them, and
Restore from Backup brings them back.

### Lists: code blocks, links, files, commands, decisions, tasks, subagents and auto approvals

**Ctrl+Shift+I** (Tools, Lists) opens one dialog listing each kind of thing in a chat, from the
session list, the messages or the reply box:

- **Code Blocks:** each code block, by language and size, with its code to read.
- **Links:** each link, its words and where it goes, then who wrote it and roughly when.
- **Changed Files** (Claude, Codex, Copilot and Muse Code chats): each file changed, with how many lines were added
  and removed, and its changes to read line by line (see "Reviewing changed files" below). A deleted file says "deleted". A renamed file
  says "renamed", with the old path in its details; Copy copies the new path. This works for
  desktop app chats and chats started in Codex or Copilot CLI too. Codex lists its completed file
  changes: pending, declined and failed edits aren't counted, nor are changes made through shell
  commands or other tools that don't report file changes. Muse Code lists its completed edits and
  whole-file writes, in chats started anywhere. Muse Code doesn't say whether a write created a
  file or replaced one, so a write counts only the lines it wrote, not those it replaced.
- **Commands** (Claude and Muse Code chats): each command the AI ran, or you ran in Muse Code: what
  it said it was doing, then "done", "failed" or "no result yet". Its full text shows the command and its output.
- **Decisions** (Claude chats): each question Claude asked you, with your answer.
- **Tasks** (Claude chats, and Codex chats started here): the task list, each step with "to do",
  "in progress" or "done" (see "The task list" above).
- **Subagents** (Claude, Codex and Muse Code chats): the work the AI handed to a subagent (for Claude,
  code-reviewer, Explore or one of your own), newest first: "code-reviewer: Review the branch. Done, 34 messages, 12 tool calls,
  4 minutes". One still working says "Running" and how long so far; one that ended early says
  "Failed" or "Stopped". Its details are the prompt Claude gave it and its final report. **Enter**
  (or **Read Conversation**, Alt+R) opens its conversation (see "Subagent conversations" below).
- **Auto Approvals** (Codex chats started here): the requests decided for you, newest first: each
  one Codex's automatic review allowed or didn't, and each one Allow for This Chat answered. Requests
  you answered yourself aren't listed. It always lists the whole chat, whichever Show items from
  says: "Allowed: git log --oneline. Automatic review." or "Allowed: npm test. You allowed it for
  this chat." Its details have the reviewer's reason, and **Copy** copies the command.

Code Blocks and Links work in every chat. A kind that isn't available for a chat's provider says
so, such as "Commands aren't listed for Codex chats yet."

**Show items from** (Alt+S) chooses **This message** or **The whole chat**. For code blocks and
links, "this message" is the selected message. For files, commands, decisions, tasks and
subagents, it's the selected message's turn: from your message to the AI's reply (for tasks, the
steps added or changed in it). Links, commands, decisions and subagents list the newest first;
code blocks and files are in the order they appear.

The kinds are a list of their own, **Kinds** (Alt+K), above the items, each with how many it
has: "Commands (12)". Tab and Shift+Tab reach it like any other list. Arrow through it and the
items below change to that kind; **Enter** moves to that kind's list. From anywhere in Lists,
these change the kind and leave you on its list:

- **On Windows:** **Ctrl+Tab** and **Ctrl+Shift+Tab**, or **Ctrl+Page Down** and **Ctrl+Page Up**.
- **On a Mac:** **Cmd+Shift+]** and **Cmd+Shift+[**, as for tabs in Safari and Finder, or
  **Cmd+Page Down** and **Cmd+Page Up** (with fn on a laptop). Control+Tab is left to macOS, which
  uses it to move between groups of controls. On keyboard layouts where ] and [ need Option, use
  Cmd+Page Down and Page Up.
- **On Windows, Ctrl+1** to **Ctrl+8** go straight to Code Blocks, Links, Changed Files, Commands,
  Decisions, Tasks, Subagents or Auto Approvals. (On a Mac, Cmd+1 to Cmd+4 stay the main window's Go To keys.)

Lists opens on the kind you used last. Some keys open it on their own kind:

- **Ctrl+Shift+B** in the messages: Code Blocks, for the selected message.
- **Ctrl+L** (Tools, Links): Links, for the whole chat. In Express, this and Ctrl+Shift+B list from
  the latest reply of the chat you're on.
- **Ctrl+Shift+J** (Tools, Tasks): Tasks, for the whole chat.
- **Tools, Subagents** (Alt+T, G): Subagents, for the whole chat. In the messages, the context menu
  (Applications key) of a turn that used subagents, on Claude's reply or its Agent tool call, has
  **Subagents** (G): Subagents, for that turn.
- **Ctrl+Shift+D** (Tools, Changed Files): Changed Files, for the selected message's turn (your
  latest message's, if none is selected) if it changed any files, otherwise for the whole chat.

For every kind:

- **Enter** reads the item in full in the Details box below the list. For links, Enter (or
  Open) opens the link and closes Lists. For subagents, Enter (or Read
  Conversation) opens the subagent's conversation over Lists.
- **Ctrl+C** (or Copy) copies the item: the code, the link's address, the file's path, the
  command, your answer, or a subagent's final report. You hear what was copied. For links, **Ctrl+Shift+C** (or Copy as
  Markdown) copies a Markdown link.
- **Type** to narrow the list: the letters go into the Filter box (Alt+F), and the list's label
  says how many match, such as "Links (2 of 12)". Down Arrow goes back to the list. When what
  you type matches nothing, you hear so once, such as "No links match.", and the list holds
  that one line.
- **Escape** closes Lists and puts you back where you were.

A kind with nothing to list says so, for example "No commands in this chat." Each link is listed
once, at its newest mention. A long address is shortened to its site and its end, but the whole
address is always what's opened or copied. A link in a code block or in inline code says "in
code". Local paths are listed as **file**: Windows drive paths, network paths and file: URLs,
bare or in inline code, quotes, angle brackets or Markdown link targets. Paths containing spaces
need one of those delimiters. A line suffix such as `:12` means the file itself. Clear relative
file references use the session's working folder when it is known.

Inline code with a space in it is listed as a file only if that file or folder is on this
computer, such as `My Notes.txt` in the chat's folder. Otherwise it can't be told from a
command, such as `winget install Kitware.CMake`, so it stays code. So does a path among a
command's words. A program named on its own, such as `app.exe` or `./build.sh`, stays code too,
unless it's in the chat's folder. A full path with no space, such as `C:\Tools\app.exe`, is
always a file. Folders on another computer aren't looked in.

- **Open** opens an existing safe file in its default app.
- **Open containing folder** selects the file in File Explorer or Finder. On Linux it uses the
  file manager, or opens the containing folder.
- A folder offers **Open folder** and Copy. Executable, script and shortcut types offer folder
  access and Copy, with the reason in the row. Missing files say **File not found. Copy only.**
- Existence and safety are checked again when you choose an action.
- A network path (`\\server\share\…`) isn't checked while the list or page is shown, so an
  unreachable computer can't hold up The Chat Place; it's checked when you choose Open.
- In formatted reading, activate a file link with your usual screen-reader link key. It uses
  the same rules. Use **Ctrl+L** for folder access and Copy.
- A code block containing just one local path offers Open and folder access too. Enter still
  reads the code; Copy keeps its original text.

Other unsupported link types are copy-only. Links in tool calls and results are listed only
with Show Tool Activity on.

### Subagent conversations

Claude, Codex and Muse Code can hand part of their work to a subagent, which works in a conversation of its
own. The examples here are Claude's; a Codex or Muse Code chat's subagents are listed and read the same way. Enter on
a subagent in Lists opens that conversation, titled "Subagent code-reviewer, in" and the chat's
name. It reads like the messages list: each row is who spoke and the whole message (or its first
line, if Settings says so for the messages list), where Claude is the one who asked and the
subagent answers ("Claude: Review the branch…", "code-reviewer: Found two problems…"). **Enter** reads a message in full, **Ctrl+C** copies it, the
Applications key offers both, and **Ctrl+T** shows or hides its tool activity (here only, not in
the main window). While the subagent is still working, its new messages arrive at the end without
moving you, and you hear "Subagent code-reviewer finished." when it ends. **Escape** goes back to
Lists. A long conversation takes a moment to read: Enter again says "Still reading that subagent's
conversation", and it opens by itself only if you haven't moved on. If you have, you hear so and
press Enter on it again. It's read-only, for desktop app, terminal and Chat Place chats alike.

With a Claude chat loaded, a subagent finishing is also announced at the full announcement level
("Subagent code-reviewer finished.", or "failed" or "stopped"). Properties (Alt+Enter) on a Claude
chat says how many subagents it has.

## Reviewing changed files

Changed Files lists each file the AI changed in a chat and lets you read each change a line at
a time. It works for Claude, Codex, Copilot and Muse Code chats, including desktop app chats and
chats started in Codex or Copilot CLI or in Muse Code. It's built from the chat's own record, so it needs no git.

### Opening it

Press **Ctrl+Shift+D** (on a Mac, Cmd+Shift+D), or choose Tools, Changed Files. It opens Lists on
Changed Files, for the selected message's turn: everything from your message to the AI's reply.
With no message selected, it shows your latest message's turn. If that turn changed nothing, it
shows the whole chat. **Show items from** (Alt+S) switches between **This message** and
**The whole chat**.

When a turn in the chat you have open finishes and changed files, you hear a summary after the
reply, at the Full announcement level; otherwise it goes to the status bar:

    Fix the greeting: Changed 2 files: greet.py, 2 lines added, 1 removed; NOTES.md, created, 3 lines. Ctrl+Shift+D shows the changes.

### The file list

Each file is one row: its name, how many lines were added and removed, and its folder within the
chat's folder. Files are in the order they were first changed.

    greet.py, 2 lines added, 1 removed, in src
    NOTES.md, created, 3 lines
    old-notes.txt, deleted
    settings.json, no lines changed

- **"created"** is a new file, with how many lines it has.
- **"deleted"** is a file Codex or Copilot deleted.
- **"renamed"** is a file moved to a new path; its details include the old path.
- **"no lines changed"** is a file that was written again with the same text.

**Type** to narrow the list by name. **Ctrl+C** (or Copy) copies the selected file's full path.

### Reading a file's changes

Press **Enter** on a file to read its changes in the **Details** box below the list. Arrow
through it a line at a time.

- The first line is the file's full path and its counts.
- Each change then starts with a blank line and where it is in the file, after the change:
  "At line 5:" for one line, or "Lines 12 to 16:" for several.
  - "A change:" means the place in the file wasn't recorded. That happens with some older
    chats.
  - For a file Copilot deleted, the lines are where they were before.
- Then come the change's lines, each starting with a mark that says whether it was added,
  removed or left as it was. The unchanged lines around a change are there to show where it is.
- An empty line reads "blank line", after its mark, so it isn't silent.
- "Note: No newline at end of file" means the line before it is the last in the file, with no
  line break after it.

### How lines are marked

Settings (Ctrl+Comma), **Mark changed lines with** (Alt+M), chooses how each line starts. Every
style gives one line for each line of the change, with the mark first. Here is the same change in
each: a greeting function whose print line was replaced with two lines.

**Words** (the default): the plainest, and spoken at any punctuation level.

    C:\Projects\app\src\greet.py: 2 lines added, 1 removed.

    Lines 12 to 16:
    Unchanged: def greet(name):
    Removed:     print('Hello ' + name)
    Added:     message = f'Hello, {name}!'
    Added:     print(message)
    Unchanged: blank line
    Unchanged: def main():

**Short words:** the same, with shorter words that are still spoken at any punctuation level.

    Lines 12 to 16:
    Same def greet(name):
    Del     print('Hello ' + name)
    Add     message = f'Hello, {name}!'
    Add     print(message)
    Same blank line
    Same def main():

**Diff symbols:** the marks git and GitHub use, "+" for added and "-" for removed, with "=" for
an unchanged line, where git leaves a space.

    Lines 12 to 16:
    = def greet(name):
    -     print('Hello ' + name)
    +     message = f'Hello, {name}!'
    +     print(message)
    = blank line
    = def main():

**Diff symbols with changed lines:** as Diff symbols, but a removed line followed by the line
that replaced it reads as a pair, "!-" for the old line, then "!+" for the new one. Lines with
no partner keep "+" or "-". Here the old print line pairs with the first new line, and the second
new line is simply added.

    Lines 12 to 16:
    = def greet(name):
    !-     print('Hello ' + name)
    !+     message = f'Hello, {name}!'
    +     print(message)
    = blank line
    = def main():

When several lines are replaced, the pairs come one after another, each old line followed by
its new one: "!- old 1", "!+ new 1", "!- old 2", "!+ new 2". So these lines aren't in the order
the file has them, which they are in every other style.

Symbols are spoken only if your screen reader's punctuation level reads them. At a lower level,
"+", "-", "=" or "!" may be skipped, and a line can sound unchanged when it isn't. Settings says so
when you move the choice onto a symbol style. If you'd like symbols, raise the punctuation level
while you read changes, or use Short words.

A new file is all added lines:

    C:\Projects\app\NOTES.md: created, 3 lines.

    Lines 1 to 3:
    Added: # Notes
    Added: blank line
    Added: First draft.

### Copying changes

Select text in the Details box and copy it as usual; it's marked in the style you chose. Ctrl+C
in the file list copies the file's path instead.

### What isn't listed

- Files the AI changed by running a command (a script, `sed`, or `cat > file`) rather than with
  its own editing tools. For Copilot chats every change is listed, whichever tool made it.
- Edits to notebooks.

Changes a subagent made are listed, with which subagent made them: "main.py, 4 lines added, by
code-reviewer". They count in the whole chat and in the turn that started the subagent.

## Kinds of chat

A chat's **Kind** says where it was started. You read every kind the same way: arrow to it and
press **Enter**. What differs is where you reply.

Only chats started here can be replied to here. The others are read-only. That's deliberate: if
two programs both worked in one chat at the same time, its conversation would get tangled. Where
the reply box would be, a read-only chat has a short note saying where you reply, followed by
the buttons that apply to it. **Ctrl+3** moves to that note.

To list one kind, use Filter Sessions (Ctrl+Shift+V) and check only it under Session type:
**Desktop app**, **Cowork**, **Chat Place** or **Terminal**. Remote Control has a list of its
own. For Code and Cowork together, check both Desktop app and Cowork. Ctrl+F in
the session list also finds chats by "cowork" or "terminal".

### Desktop app sessions

You can read, search, export and see what changed in the Claude desktop app's chats, but you
reply in the desktop app. **Open in Claude** (Ctrl+O) switches the desktop app to the chat, to
answer it, approve a permission or answer a question card.

### Cowork sessions

The desktop app's **Cowork** chats are listed too, and like its other chats they're read-only
here. Where a chat's folder would be, its line names the folder you gave Cowork to work on, or
says "no folder". **Open in Claude** (Ctrl+O) answers it in the desktop app.

A Cowork chat can't be continued here: Cowork keeps its conversation inside the desktop app's
own files and its tools were run by the desktop app, so Continue Here isn't offered for it (on
the chat's menu it's unavailable). Whether The Chat Place can tell that a Cowork chat is
working, and so announce when it answers, depends on the version of Claude Code the desktop app
runs it with; older versions don't record it. The desktop app's Chat conversations are kept on
Anthropic's servers rather than on your computer, so they aren't listed.

### Terminal sessions

Chats you started by typing `claude` in a terminal are listed too, read-only, and so are
Copilot CLI chats started in a terminal. Codex chats started in a terminal are listed read-only
as well, but their Kind is whatever Codex reports: often "editor session" rather than "terminal
session" (see "The kinds side by side"). Each one's line names the folder you started it in.
A Claude chat's title is the name you gave it with `/rename`, or else the one Claude Code gave it,
or else the start of your first message. The session list shows one as working while the AI
works in it, and as needing you while it waits on you in the terminal (a permission or a
question), and announces both. When it needs you, its line says what for, such as "needs you:
dialog open".

The AI often makes many tool calls in a terminal chat. Their messages are hidden unless you
turn on **Show Tool Activity** (Ctrl+T), which also speaks each one as it happens; press Ctrl+T
again to hide them.

You reply to a terminal chat in its terminal, or carry a Claude or Codex chat on here with
**Continue Here**. The desktop app doesn't list terminal chats, so Open in Claude isn't offered
for them. Chats that scripts run with `claude -p`, and those of Claude's VS Code extension,
aren't listed.

A terminal chat you load while it's working is one you're watching over someone's shoulder.
Claude writes short notes to whoever is at the terminal as it goes, such as "The issue view
printed nothing; trying again with JSON." That's Claude saying what it's doing about a step that
didn't work, not an error from The Chat Place, and Claude usually carries on by itself. The step
it means is hidden unless **Show Tool Activity** (Ctrl+T) is on: with it on, you also hear each
command Claude runs and what came back, so a note like that follows on from what you've just
heard. See Following a chat as it works.

### Chats started here

These are the chats you start here, with File, New Session (Ctrl+N) or Continue Here. Their Kind
is "Chat Place session". You read and reply to them entirely in The Chat Place, and they don't
appear in the desktop app. If Claude starts something in the background, such as a build or a
wait for GitHub checks, the chat keeps running while it does, and Claude carries on by itself
when it finishes (see Replying).

### Claude chats that aren't listed

The Chat Place reads Claude chats from the computer it's running on. It lists the Claude desktop
app's Code and Cowork chats, terminal chats and the ones started here.

These are kept somewhere else, so they aren't listed, even when the desktop app, claude.ai or your
phone shows them:

- **Ordinary Claude chats**, from the desktop app's Chat tab, claude.ai or your phone. They're on
  Anthropic's servers.
- **Code sessions that run in the cloud.** They run on Anthropic's computers.
- **Sessions running on another computer** that you reach through Remote Control, such as one
  started with `claude remote-control` on a Mac and opened in the desktop app on a Linux PC.

Open these in the desktop app, on claude.ai or in the Claude app on your phone.

These can be on this computer, but aren't listed either:

- **Chats in Claude's VS Code extension.** Open them in VS Code.
- **Chats that scripts run** with `claude -p`.

### Session commands in Claude chats

Commands and skills that manage your sessions, such as `/wrap`, work in Claude chats started
here, as they do in the desktop app. Claude can list the sessions in The Chat Place's list
(desktop app sessions, chats started here, terminal sessions and Codex and Copilot chats), look
one up, and search their messages, like Find in All Sessions but across every chat.

Archiving works for chats started here and for terminal sessions: it hides the chat, as
Session, **Hide Session** does. It's then listed only when Hidden is checked under Show in
Filter Sessions, and Session, **Bring Back Session** returns it. A desktop app session is never changed from here: Claude is
told to archive it in the desktop app's sidebar instead. A chat with a turn running, including
the one you're asking from, isn't archived, and neither is the chat you have open, so nothing
you're reading or typing disappears; hide it yourself once you're done. Archiving never moves
you in the list. Claude can't switch the desktop app to another session from here, but it can
give you the session's link.

### Continue Here

To carry on a chat that was started elsewhere, use **Continue Here** (Ctrl+Shift+N, or the
button after the note, where the reply box would be). It makes a new chat here in the same
folder, with the whole conversation so far, and you type its first message. Its title starts as
the original's, followed by "(continued)". The original chat isn't changed, and what you do in
the copy doesn't appear in it. Continue Here works for Claude desktop app and terminal chats, for
Codex chats and for Copilot chats; not for Cowork chats. A Copilot copy is a little different:
Copilot can't copy a chat, so your first message goes with the conversation so far, as text (see
"Continuing a Copilot chat here").

### Following a chat as it works

You can follow any kind of chat while the AI works in it, wherever it was started. Load it, and
its new messages appear as they're written. Turn on **Show Tool Activity** (Ctrl+T) to hear each
tool call as it happens, so you know what the AI is doing between messages: "Using Bash: git
status; Read: main.py." Without it, the newest message can be a short note the AI wrote before
its next step, such as "Trying again with JSON", followed by a pause while it works: the note is
about a step you didn't hear. When the turn ends, or the chat needs you, it's announced.

### The kinds side by side

Kind is separate from Provider: a terminal chat can be Claude, Codex or Copilot. A Codex chat's
Kind comes from what Codex reports about where it started. Codex often reports chats from its
own app, from an editor and from `codex` in a terminal all the same way, so they show as
"editor session". Only the ones Codex reports as terminal chats are terminal sessions, and only
those match Terminal under Session type in Filter Sessions. A chat from another app, or one Codex
doesn't name, is an "other app session" or an "external session".

| Kind | Started in | You reply | Open in Claude | Continue Here |
|---|---|---|---|---|
| **Desktop app session** | The Claude desktop app's Code tab | in the desktop app | yes | yes |
| **Cowork session** | The desktop app's Cowork tab | in the desktop app | yes | no |
| **Terminal session** | A terminal, with `claude` or `copilot`, and some Codex terminal chats | in that terminal | no | yes |
| **Editor session** | Codex in an editor or the Codex app, and often Codex in a terminal | where it was started | no | yes |
| **Command-line session** | Codex run as a command | in Codex | no | yes |
| **Other app session** or **external session** | Another app | in that app | no | Codex and Copilot |
| **Chat Place session** | The Chat Place (File, New Session) | here, in the reply box | no | not needed |
| **Imported chat** | Restored from a backup | nowhere: read-only | no | no |
| **Kept chat (read-only)** | A Claude chat whose transcript Claude Code deleted | nowhere: read-only | no | no |
| **Agent conversation** | The Chat Place (File, New Agent Conversation) | here, in the reply box | no | no |

## What works for each provider

Reading, Find, Find in All Sessions, export, Show Tool Activity, Properties and the Code Blocks
and Links lists work for every provider. The rest depends on the provider, and on
whether the chat was started here:

| Feature | Claude | Codex | GitHub Copilot CLI |
|---|---|---|---|
| Start chats here and reply | yes | yes | yes |
| Send Now, edit or remove a queued message | yes | yes: Send Now steers into the turn | no: Stop returns it |
| Steer a running turn (Ctrl+Alt+Enter) | yes | yes | no: queue it instead |
| Answer requests (Ctrl+Shift+A) | permissions, questions and plans | permissions and questions | permissions |
| Change Model or Change Effort later | yes | yes, when idle | Change Model only |
| Change Permission Mode | yes | yes | agent mode, plan mode or Auto |
| Chat Options: instructions and more folders | yes | yes | no |
| Chat Options: run as agent and output style | yes | no | no |
| Ask Aside (Ctrl+Shift+Y) | yes, but not Cowork chats | yes, including chats started elsewhere | no |
| Chat Permissions | yes | yes | chats started here |
| Continue Here | desktop app and terminal chats | yes | yes, with the conversation as text |
| Retry from Here and Branch from Here | yes; files only in chats started here | conversation only, in a copy | no |
| Commands and skills (Ctrl+/) | yes | enabled skills and chat controls | no |
| Attachments | yes | yes | no |
| Connected Tools (MCP) | manage servers and connectors | turn tools on or off in a new copy | no |
| Stop one background task | yes | yes | no |
| Changed Files in Lists | yes | yes | yes |
| Commands and Decisions in Lists | yes | no | no |
| Tasks in Lists | yes | chats started here | no |
| Subagents in Lists | yes | yes | no |
| Auto Approvals in Lists | no | chats started here | no |
| Sounds | yes | yes | yes |
| Usage and Context | yes | yes | context, premium requests used and account allowances |
| Delete Session Permanently | yes | chats started here | no |
| Copy Session Link | yes | no | no |
| Remote Control | yes | no | no |
| Agent conversations | yes | yes | chats started here |
| What AI Knows About You | yes | yes | no |

The parts of this guide that describe each feature say the same.

## Codex chats

### Seeing Codex chats

Codex chats are listed once The Chat Place finds a native Codex CLI: the Codex app's copy on
Windows, the copy bundled with the ChatGPT app on a Mac, or the copy Codex's own installer keeps
in your `.codex` folder. Existing chats are listed even when Codex isn't signed in; starting
chats, sending and usage need the sign-in for subscription chats. API-credit chats use their separate OpenAI key. Settings, Codex offers
**Include Codex chats (restart required)** to turn them off or on, and your choice is kept. If
Codex isn't found, that tab says to install the Codex app or CLI, then restart. Turning the
option off and restarting hides Codex chats without deleting anything.

Press **Enter** on a Codex chat to load its history. Reading, formatted reading, Find and export
work as for any chat. Codex chats started elsewhere are read-only here: reply in Codex.

### Starting one and replying

In New Session (Ctrl+N), choose **Codex** as the Provider (see "A new chat"). You can then send,
queue and stop as in any chat started here, and answer its permissions and questions with
Ctrl+Shift+A. **Continue Here** copies a Codex chat started elsewhere into a new chat here.

- Choose the model and effort when you start the chat; Continue Here offers the same choices as
  New Session. **Change Model** and **Change Effort** (Chat, Chat Settings) also change an idle
  chat started here, from its next turn. The choice must be checked with Codex and saved before you can send.
- **Turn Status** (Ctrl+Shift+T) says how long Codex has been working and what it did last.
- In the open chat, what Codex writes as it works is announced as it comes, if announcements are
  set to Full. Its answer is announced at the end of the turn. At Summary, only the answer's first
  sentence is. In any other chat, it's all said at the end.
- Your messages are read back as in Claude chats, following the same setting.
- Loading another chat and coming back doesn't stop a turn that's running.
- Quitting The Chat Place asks Codex to stop the turns it's running in chats started here.
- If a new Codex chat can't be started, your first message is kept: in the open chat's message
  box if you can type there, otherwise on the clipboard.
- If Codex asks for something The Chat Place can't show you safely, it's refused for you, and you
  hear why. The chat stays connected, and Turn Status keeps the notice to read again.

A Continue Here copy of a Codex chat starts with the Read-only permission mode chosen, so it asks
before changing files. You can choose folder editing instead, for
a project folder: your home folder, the folders above it and the top of a drive can't be made
editable.

### More controls for Codex chats started here

- **Attach Files** (Ctrl+Shift+F) adds files and pictures to your next message. **Ctrl+V** in the
  reply box attaches a picture on the clipboard, such as a screenshot, or files you copied in
  File Explorer (the Finder on a Mac). Pictures reach Codex as
  images; other files are named for it to read. You can send attachments with an empty reply box,
  and queued messages keep their image and skill inputs. If a message you send or steer is refused
  before it goes (the chat needs reopening, a turn is still stopping, or you cancel the question
  before a message on API credits), your text, your attachments and the skills you picked come
  back, ready to send again. If Codex may have had it, the message comes back as it was sent,
  naming its files without attaching them again, so they aren't sent twice, and you hear so.
- **Insert Command or Skill** (Ctrl+/) lists enabled skills for the folder and Codex chat
  controls. Type to filter, Down to the list, Enter to choose. A skill inserts `$name` in the
  reply box and sends the skill with your next message. Controls include `/model`, `/reasoning`,
  `/plan`, `/compact`, `/goal`, `/goal pause`, `/goal clear`, `/memories on`, `/memories off` and
  `/background`. Send a control on its own first line; any draft below it stays in the reply
  box. These controls are handled here rather than sent as prompts, and the same goes for a
  message to a Codex chat from Express (R) or Send Reply to Another Chat (Ctrl+Shift+E).
- **Plan mode.** `/plan` opens **Plan Mode**, where you choose Codex's **Plan** or **Default** mode
  for later turns. **Plan** is also the last choice in **Change Permission Mode**
  (Ctrl+Shift+O; Chat, Chat Settings), as for Claude, and the two always agree. The chat's heading says when Plan is
  selected. Plan mode keeps the chat's file access; choose Default, or another mode in Change
  Permission Mode, when you're ready for it to carry out the plan. If you open
  the chat on a version of Codex without Plan mode, you hear so and it runs in Default; Plan stays
  saved for when you update.
- **Changing the model, effort or mode.** You hear "Checking the new model with Codex." (or
  effort, or mode) while The Chat Place checks the change with Codex. If Codex doesn't confirm it,
  you hear so and the chat keeps what it had. If The Chat Place can't tell what was saved, sending
  waits: press **Stop** (Ctrl+Period) to have it check the chat with Codex before you send again.
- **Lists from Codex.** Models, commands and skills, background tasks and the Goal take a moment to
  fetch, and you hear that they're on the way. They open by themselves only if you haven't
  moved on; if you have, you hear so, and choose the command again when you want it.
- **Compaction.** `/compact` asks Codex to shorten an idle chat's context, and you hear "context
  compacted" when it's done. After changing the chat's settings, send a normal message before
  compacting so Codex has applied those settings to the loaded conversation.
- **Memory controls.** `/memories on` and `/memories off` choose whether this chat uses and
  contributes to Codex memories.
- **Goal controls.** `/goal` reads the chat's Goal, set in Codex, and its usage; `/goal pause`
  pauses it and `/goal clear` clears it. Starting a Goal, or carrying one on, isn't available here.
- **Background work.** Chat, **Stop Background Task** lists the commands running in the background
  and stops just the one you choose; you hear if it had already finished. It's available in any
  Codex chat started here, and says if none are running. `/background` opens the same list; the
  turn and other background tasks carry on.

Retry from Here, Branch from Here and Ask Aside also work for Codex; see their sections below.
Connected tools can be turned on or off in a new copy, as described under "Connected tools".

### If the connection is lost

If a Codex chat started here loses its connection, or you can't tell whether a message was sent:

1. Press **Stop** (Ctrl+Period). The Chat Place checks the turn Codex saved. Nothing is resent.
2. Once Codex shows that turn has ended, The Chat Place reconnects and says so.
3. If Codex still reports the turn as unfinished, you hear why. Press Stop again later.
4. Read the chat's history before sending a message again, so you don't send it twice.

Loading the chat again doesn't reconnect it; Stop does. The Chat Place won't carry on a chat
whose last turn didn't finish, or that Codex can't say finished, until Codex shows it has ended.

### What a Codex chat may do

How a Codex chat asks before it acts, and automatic approval review, are in "Permissions and
questions". These limits apply to every Codex chat started here:

- **Connected tools start off.** Tools, Connected Tools (MCP) can make a new copy of the chat with
  a tool on, after asking. Tools can reach websites and services outside the chat's folder, so
  turn on only tools you trust. The Chat Place checks the chat's tools before each turn and keeps
  every other server, app and plugin off. Your Codex settings aren't changed.
- **No Goals that run by themselves.** You can read, pause or clear a Goal set in Codex,
  but can't start one or carry it on here. Codex's own Goal tools are turned off, so a later turn
  can't get around the chat's sign-in and permission checks.
- **Your saved command rules still apply.** These are the commands you've told Codex to always
  allow, ask about or never allow, in files such as `~/.codex/rules/default.rules` and in rules
  installed for your whole computer. A command you've told Codex to always allow runs without
  asking and outside the folder's limits: it can change files elsewhere and use the network.
  New Session and Change Permission Mode say so. Properties says how many rule files are in
  effect, and Chat Permissions (Ctrl+Shift+H) lists their commands.
- **No project rules.** The Chat Place won't start or send in a folder that has its own rules
  (`.codex/rules` in the folder or a project folder above it): choose another folder, or move
  those rules out, and try again. It also won't start or send if it can't read your saved rules.
  Existing chats can still be read.

The Chat Place never removes or edits rules, never changes your Codex settings, and never adds a
rule when you answer a request.

### Setting up the Windows sandbox

On Windows, Codex can edit a folder only after its Windows sandbox is set up. The simplest way
is Set up Agent sandbox in the Codex app. With only the command-line tool, add `[windows]` and
`sandbox = "unelevated"` to `~/.codex/config.toml`: that is the setting checked with The Chat
Place, and OpenAI's fallback for when administrator setup isn't possible. OpenAI's
[Windows sandbox guide](https://developers.openai.com/codex/windows) describes its preferred
choices, MXC on compatible PCs and `"elevated"` (which needs setup approved by an
administrator); they haven't been tried with The Chat Place yet.

Until the sandbox is set up, Codex reports chats as read-only, and The Chat Place says so
instead of giving the chat folder editing; choose read-only, or set up the sandbox and try
again. Codex also reports read-only when your Codex settings allow only read-only, such as
requirements an administrator set.

## GitHub Copilot CLI chats (preview)

### Turning them on

Turn on **Include GitHub Copilot CLI chats (preview; restart required)** in Settings (Alt+I),
save and restart. The option appears once Copilot CLI is installed or has saved a session on
this computer: Settings looks for the Copilot CLI program, and checks the names of the folders in
Copilot's session folder and whether each has a conversation log, never what's in them. With the
option off, nothing else of Copilot's is read. Turn the option off and restart to hide Copilot
chats again.

Your Copilot CLI chats are then listed with your other chats. To list only them, use Filter
Sessions (Ctrl+Shift+V) and check only GitHub Copilot under AI. The Chat Place reads the chats
Copilot CLI keeps on this computer; reading never starts Copilot, so it uses none of your Copilot requests. Press Enter on
a Copilot chat to load its messages; formatted reading, Find and export work too. Show Tool
Activity also shows the commands and file changes Copilot ran, and a change you refused shows as
Permission denied, with what was refused.

Chats started in Copilot CLI, or in another app, are read-only here: reply in Copilot CLI.
A Copilot chat that's answering says working, even while Copilot runs a command between steps,
and you hear it once when its answer is finished. If Copilot hasn't written anything for 10
minutes (a long command, or Copilot closed partway through), it still says working and adds "no
activity from Copilot for 10 minutes"; after 2 hours it says status unavailable instead. A chat
waiting for your permission stays needs you for up to a day; after that it says status
unavailable, "waiting in Copilot for over a day", since Copilot may have been closed while
asking. Chats started in Copilot CLI in a terminal are listed as terminal sessions, so Terminal
under Session type in Filter Sessions includes them; ones started from another app aren't.

### Starting a Copilot chat

In New Session (Ctrl+N), choose **Copilot** as the Provider, then a folder and your first
message. **Model** lists the models Copilot offered your last Copilot chat here, each with the
premium requests a message costs, such as "GPT-5 (1x)". Copilot lists its models only for a
chat, so before your first Copilot chat here only its configured model is offered. Choose one, and
the chat switches to it before your first message goes; if Copilot won't, the chat says so and
uses Copilot's own. Effort and Copilot's other settings are its own. Each message uses requests
from your Copilot plan. Type and send as in any chat started here. Messages you send while Copilot is
answering wait their turn, and Stop (Ctrl+Period) cancels the answer and puts any waiting
messages back in the message box, unsent.

Copilot asks before it runs a command or changes a file. You hear that the chat needs you, and
Answer (Ctrl+Shift+A) shows the whole command or change, with **Allow Once**, **Allow for This Chat** when it's offered, and
**Deny**, the default button. A command or change too long to
show in full can only be denied: ask Copilot to do it in smaller steps.

The Chat Place won't send to Copilot:

- in a folder whose Copilot hooks could act without asking you. That's any hook in the project,
  or one of your own or your organization's that can approve a request. The message names the
  file; you can still use Copilot CLI there.
- if it can't confirm an answer was billed to GitHub Copilot.
- after the chat was used in Copilot CLI in a terminal since you opened it here. Open it again
  first.
- with a message that starts with `/`, because some of Copilot's commands turn off its
  questions.

### Copilot plan mode

A Copilot chat started here is in Copilot's agent mode or its plan mode. In plan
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

### Continuing a Copilot chat here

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

### Fewer questions: Auto, your rules and Allow for This Chat

Copilot asks before every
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

### How Copilot commands are checked

Whichever allows it, every part of a command (split at `|`, `;`, `&&`)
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

### Restart Copilot, Chat Permissions and agent conversations

**Restart Copilot** (Alt+S), a button in Chat, Chat Settings, Chat Permissions (Ctrl+Shift+H) for a Copilot chat,
is the way out of all that without closing The Chat Place. It stops Copilot and what Copilot
started, for every chat, as they share one Copilot, and commands stop asking because of a shell
that may have moved or a program that never ended. If another Copilot chat is running a turn or a
program, or this chat a turn, it warns you first, saying how many, with No the default. Copilot
starts again, afresh in each chat's own folder, when a chat needs it: at once for the chat that's
open. Your rules and kept commands ask once after that, as in any chat opened again.

Auto, your rules and kept commands rely on Copilot asking about every command: commands your own Copilot settings
already allow never come to The Chat Place at all. None of them is offered on a computer where
your organization has installed GitHub Copilot policy (in `C:\ProgramData\GitHub\Copilot\policy.d`,
the registry's `Software\Policies\GitHub\Copilot`, or `/etc/github-copilot/policy.d`): there
each request asks. Use Auto only in a folder that's backed up or under version control, and not
with files you haven't checked: instructions hidden in a file Copilot reads could steer what it
changes there.

**Chat Permissions** (Ctrl+Shift+H) for a Copilot chat started here shows its mode, with Change,
the commands allowed for it, to remove, your rules, and what was answered for you since Copilot
started, newest first.

A Copilot chat started here can be in an agent conversation, and Send Reply to Another
Chat can send a reply into it.

## Muse Code chats (preview)

### Turning them on

Muse Code is a preview, off at first, contributed and maintained by Doug Lawlor. Turn on
**Include Muse Code chats (preview; restart required)** in Settings (Alt+Q, on its Chats tab), save and restart: then its chats are
listed and read, and chats of your own run here. The option appears once Muse Code is
installed. With it off, nothing else of Muse Code's is looked for, started or read.

Muse Code needs a Meta account, and its chats use your own Muse Code plan. The preview has
been used on Windows. On Linux, the app's own code has found Muse Code, listed its chats and
run a turn in Ubuntu, but the app hasn't been used there by hand. It hasn't been tried on a
Mac, and signing in through Tools, Sign In, Muse Code hasn't been tried yet. A Muse Code
version the app hasn't been checked with still works, with a warning that says which
version it is (see Muse Code versions, below).

### Signing in

Tools, **Sign In**, **Muse Code** provides setup assistance for Muse Code. It checks
installation and sign-in, shows status, errors and installation instructions in
standard OK dialogs, and helps you sign in and check again. You run the installer yourself.
If sign-in is needed, confirm the offer, read or copy the browser address and
device code, then choose **Open Browser** to sign in. **Cancel** stops waiting;
the app checks your status again afterward. An older Muse build may need an
update before the app can check its account. If Muse reports a stored API key,
manage it in Muse Code first: it takes precedence over browser sign-in.

Muse Code chats send only on your sign-in: before each message, Ask Aside or `/compact`,
The Chat Place asks Muse Code which account it would use. If that's an API key, a service
set up to need no sign-in, no sign-in at all, or something it can't confirm, nothing is
sent and it says why. A message you sent goes back in the reply box.

Signing in to Muse Code does not create a saved conversation.

### Reading Muse Code's chats

With Muse Code installed and its preview on, its stored conversations appear automatically in the
session list. **Filter Sessions** (Ctrl+Shift+V) with only Muse Code checked under AI
shows only those chats.
Press Enter to open one, then read, copy, find or export its messages using the
existing conversation controls. The read-only reply area explains that replies
to those chats must be made in Muse Code. Reading does not resume a session or start a turn.

In the Status column, a Muse Code chat started
here says Working, Needs you or Idle. One started in Muse Code says status unavailable:
The Chat Place can't see what another Muse Code program is doing. If a refresh fails, the
last good session list and loaded messages stay available; press F5 to retry. An item Muse
Code shortened says so where it is, history the app can't read is identified, and a history
format the app cannot read safely must be opened in Muse Code. If Muse Code gives no history
for a chat, the chat says so and gives Muse Code's reason, and the app says it once. Background discovery does not start sign-in.
The Last message column uses a cached preview after you read a conversation;
it does not fetch every chat in the background.

If Muse has no stored conversations, a list filtered to Muse Code alone explains that none were
found. Start a conversation in Muse Code, then press F5 to refresh the list.
Pending or unavailable discovery is reported separately. With no rows listed,
Enter repeats this guidance. Deleting Muse chats here is not available yet.

### Starting a Muse Code chat

File, New Session offers Muse Code as the Provider to start a chat here.
After Title, Model lists the models Muse Code offers, after Muse Code's default;
Effort lists the efforts the chosen model offers, after the model's default (with
Muse Code's default model, only the efforts every model offers); and Permission mode
lists Muse Code's Read only, Ask me (the default), Auto-review and Unrestricted. Start
asks you first, with No as the default, before Auto-review or Unrestricted. If Muse
Code doesn't take the model or effort you chose, you hear that the chat started on its
default instead, before your first message is sent.

The chat streams replies, and each
pending request is announced with its chat title, even while you read another
conversation. It says what Muse Code would do and which tool is asking: run a command,
read or write a file, connect to a site or a local socket, control a process, use a tool or
take over computer use, for example "Muse Code asks to write src/app.py, using write_file".
Press Ctrl+Shift+A in that chat to choose Muse Code's one-time Allow once
or Reject for a request (Reject also ends the turn), or to answer its questions.
For a question with choices, what you type in Your own answer is sent as your answer if
you choose nothing, or as a note with your choice if you choose one. Your own answer can
have several lines: Enter starts a new line, and Ctrl+Enter sends the answers.

### Steering, model and effort

Send a message while a turn runs and it's queued: it goes when the turn finishes, as the next one.
On a queued message's row, its menu sends it now into the running turn, edits it or removes it.
Stop, or a turn that fails, puts queued messages back in the reply box.

While a turn runs, Chat, Steer (Ctrl+Alt+Enter) sends what you've typed into it; if
the turn ends just then, Muse Code refuses it and your message comes back to the
reply box. Steer sends only text: files you've attached stay for your next message,
and you hear so.

Chat, Chat Settings, Change Model lists the models Muse Code offers the chat,
with its own marked "(now)", and switches it from Muse's next model call, even during a
turn. Muse lists some models an account can't use: if a turn then fails, you hear that
the chat's model may not be available to you. Change Effort lists the efforts the
chat's model offers, with the one it uses marked "(now)". Switching to a model that
doesn't offer the chat's effort sets that model's default, and you hear which.

### Skills and compacting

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

### Ask Aside and attachments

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

### Permissions

A chat starts on the permissions chosen in New Session. Chat, Chat Settings, Change Permission
Mode (Ctrl+Shift+O) switches it between Read only, Ask me, Auto-review and Unrestricted,
and asks you first, with No as the default, before the two that don't ask you: with
Auto-review an AI reviewer may approve restricted actions, and Unrestricted has no file
sandbox and no approval prompts. In Unrestricted, commands can use
anything your account can, including the sign-ins and passwords your computer has saved.
If Muse Code asks there anyway, as it may about a file it protects, the request says why.
Muse's **Ask me** policy prompts for restricted actions; safe actions can run without asking.

On Windows, a command you allow runs in Muse's sandbox from Muse
Code 1.4.24; with 1.4.20 it doesn't run, because Muse reports that its sandbox is
unavailable. If a command in a Muse Code chat says "Access is denied", Git says a folder has
"dubious ownership", or `git` and `gh` aren't signed in to GitHub there, see Troubleshooting,
Muse Code.

### Retry and Branch

Chat, Retry from Here (Ctrl+Shift+Z), also on the messages list's menu, makes a new
chat of the history before one of your messages and opens it with that message in the
reply box to change and send; the original chat is kept. Files aren't put back, and
the copy keeps the chat's permission profile.

Branch from Here, on the Chat menu and the messages list's menu, asks first, then
makes a new chat through the whole turn of your message or Muse Code's reply, ready for
your next message; the original is kept.

Neither works on a message from before Muse Code compacted the chat, since the copy
can't start inside the compacted part; you're told so, and can choose a message after it.
Retry from Here on your first message after a compaction can be refused too, saying so, if
the compaction left nothing for a copy to stop at, or if something before it isn't part of
any turn or can't be read.

### Usage and Context

Tools, Usage and Context (Ctrl+Shift+U) works for every Muse Code chat. For a chat started
here it says how full the context is, such as "Context 5% full: 47,956 of 1,007,997 tokens,
normal" ("nearly full" or "full" as it fills), and the last turn's tokens. A chat started in
Muse Code itself says its context is known only for chats started in The Chat Place. Then
come your Muse Code plan and whether it's active, and the 5-hour and weekly limits when
Muse Code reports them.

### Agent conversations and Continue Here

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

### Workflows and background work

For bigger jobs, such as reviewing a whole code base, Muse Code can start a workflow:
several sub-agents that work in the background after its reply. You hear that Muse Code
is working in the background; each sub-agent's permission request is announced like any
other (Ctrl+Shift+A), and when the work is done Muse Code replies with the results and
you hear that it finished. The conversation shows the workflow, whether it's still
running, and each sub-agent's task. Meanwhile the chat's Status is Working, and Needs
you while a sub-agent waits for your answer.

A Muse Code chat's sub-agents are those of its workflows, named as Muse Code names them
("workflow-agent 2"), with the task each was given and its report. One Muse Code found had stopped
unexpectedly says "Failed"; one Muse Code never said had finished, in a chat that's no longer
working, says "Stopped". Their file changes are in Changed Files, marked with the sub-agent's name.

A command Muse Code leaves running after its
reply, such as a test suite, keeps the chat Working in the same way, and you hear that it's
working in the background, until the command ends.
Chat, Stop Background Task lists the chat's running background work by tool and
command, asks before stopping the one you choose, and the turn carries on.

### Stopping and quitting

Stop waits for Muse to confirm cancellation, and when a turn ends you hear whether it
finished or stopped. Quitting The Chat Place stops the turns it's running in Muse Code
chats, so it asks first while one is working, in the background too, being compacted, or waiting
for you, and an update waits until it's done.

### Muse Code versions

History supports Muse Code 1.4.18, 1.4.20, 1.4.24, 1.4.25, 1.4.28, 1.5.0, 1.5.1 and 1.5.5; execution
targets 1.4.24, 1.4.25, 1.4.28, 1.5.0, 1.5.1 and 1.5.5. To update, run `muse` in a terminal: it
updates itself.

Sending is unavailable if Muse Code can't confirm the chat's permission profile. Muse Code
updates itself. If it updates to a version The Chat Place hasn't been checked with yet, the
app says once which version it is, and shows it in an empty Muse Code list, and Muse Code
chats started here work as usual; if something fails, the app says why, and Help, Check for
Updates may have a version of The Chat Place checked with it.

If a version is known not to
work with the app, the app says so and why: its chats are listed and read, and Stop and
answering requests still work, but sending, Steer, a new Muse Code chat, Retry, Branch, Ask
Aside, `/compact` and changing a chat's model, effort or permissions are refused before
anything is sent, until Muse Code updates past it or The Chat Place is updated (Help, Check
for Updates). If Muse Code changes its protocol altogether, the app says that
version isn't compatible with this version of The Chat Place yet: chats listed before stay
but may be out of date, new ones don't appear, and the Muse Code view points to Help, Check
for Updates.

## Starting a chat and replying

### A new chat

Press **Ctrl+N** (File, New Session). It works from anywhere in the window. Then fill in:

- **Provider:** Claude, Codex or Copilot, when more than one is available. Your last choice is
  remembered. The fields below change to suit it.
- **Folder:** the project folder the chat works in. It starts at the folder you used most
  recently. The list holds the folders your chats have used, The Chat Place's and the desktop
  app's, newest first: on Windows, Up and Down Arrow move through it, and Alt+Down Arrow opens
  it. Delete on a folder chosen from the list takes it off the list (on a Mac, Fn+Delete); it
  comes back once a chat works in it again. You can also type a folder, or choose one with
  **Browse** (Alt+B).
- **From GitHub** (Alt+G) lists your GitHub repositories, and you hear how many. Type to narrow
  the list, or type owner/name (or a GitHub address) for that repository, even one that isn't
  yours, then press Enter. If the repository is already in your GitHub folder, that folder is
  used; otherwise it's cloned there first, and you hear "Cloning" and then "Cloned". Cancel
  stops a clone and leaves nothing behind. This uses the GitHub CLI (gh), signed in with gh auth
  login; if it can't list your repositories, the list says why.
- **Work in** (Alt+I): **The folder as it is** (it says which branch the folder is on), or
  **A new worktree**. A **worktree** is a separate copy of the repository on a branch of its
  own, so the chat's changes stay apart from the folder and from your other chats. With a
  worktree, choose a branch in **Branch** (Alt+R), or type a new name. Branch lists every
  branch, your own first, then those only on the remote, such as "release/next (on origin)",
  which the new worktree's branch then follows. Choosing A new worktree checks the remote first,
  so a branch pushed a moment ago is there; if it can't be reached, you hear that the list may be
  out of date. A branch can be checked
  out in only one place, so a branch that already is comes last in the list, saying why, such
  as "main (in use in another worktree)" or "work (checked out in this folder)". Pressing Start
  with one says where it's checked out and what to do instead. For a new name,
  **Start from** (Alt+A) chooses where the branch starts: the remote's main branch, such as
  origin/main, fetched first, or what the folder has checked out. When you press Start, you hear
  "Making the worktree", then what was made, such as "Made worktree fix-login on new branch
  fix/login, from origin/main." The chat starts inside the repository's .claude folder, where
  Claude Code and the desktop app make theirs. It stays there when you're done; remove it with
  git worktree remove. See "Branches and worktrees".
- **Title:** optional; without one, it's made from the first words of your message.
- **Model:**
    - Claude: Default (your Claude Code setting), Opus, Sonnet or Haiku, each the latest of its
      kind, and Fable on a Max or Ultra plan. Change Model (Chat, Chat Settings) changes it later,
      from the next turn. On Pro, or a plan The Chat Place doesn't recognize, Fable isn't offered,
      because every Fable message would be charged to usage credits. See "Fable and usage
      credits". If a turn would run on a Fable you didn't choose, The Chat Place stops it before
      anything is sent, and says why.
      Opus, Sonnet, Haiku and Fable are family names, not fixed models: each always means the
      newest model of its family, so the model behind it changes when a new one comes out. Once
      The Chat Place has asked Claude Code for its list (in the background, sending nothing),
      each name says which model it is currently, such as "Opus (currently Opus 5.5)"; Default
      says which model your Claude Code setting currently gives. A chat on Opus moves to the next
      Opus when Claude Code does. To stay on one model, choose a pinned version, such as Opus
      4.8, in About models (below): it stays the same when newer ones come out.
    - Codex: **Codex's default** (your Codex settings), or one of the models Codex offers. Unlike
      Claude's family names, each Codex model in the list is one exact model, such as GPT-6.2 Sol,
      so it has no "currently": a newer model appears as an entry of its own. A chat
      on Codex's default uses whatever that is at each turn, so it moves with it if it changes. The
      list loads in the background; if it can't be loaded, Codex's default is still there.
      For which model suits which task, see [Choosing a model in Codex](https://github.com/TheIdeaPlace/AIChat/blob/main/docs/codex-model-guide.md).
    - Copilot: the models Copilot offered your last Copilot chat here, each with its premium
      requests; before your first, only its configured model. Change Model (Chat, Chat Settings)
      changes it later.
- **Effort:** how hard the AI thinks.
    - Claude: Default (your Claude Code setting), Low, Medium, High, Extra high or Max; once
      Claude Code's list is read, only the levels the chosen model takes, or "Not offered for
      this model". When you choose another model, Effort keeps its level if the new model takes
      it; if not, Effort goes back to Default and you hear why ("Effort changed to Not offered
      for this model: Haiku 4.5 doesn't offer Max."). It doesn't go back to your earlier level
      when you return to a model that takes it: choose it again. Change Effort (Chat, Chat
      Settings) changes it later, from the next turn.
    - Codex: **Codex's default**, or one of the efforts the chosen model supports. Change Effort
      (Chat, Chat Settings) changes it later, from the next turn.
    - Copilot: Copilot's own setting.
- **Permission mode:** how much the AI may do without asking.
    - Claude: **Auto**, the default, lets Claude decide what's safe to run. **Accept edits** lets
      it change files without asking. **Manual** asks before anything that needs approval.
      **Plan** has Claude make a plan, without changing anything, for you to approve.
    - Codex: read-only, or able to edit files in this folder (the default for a new chat), each
      with you reviewing requests or with **automatic approval review** (see "Permissions and
      questions").
    - Copilot: agent mode or plan mode. See "Copilot plan mode".
- **Chat Options** (Alt+H), for Claude and Codex: instructions for this chat and more folders the
  AI may work in, and for Claude an agent to run the chat as (Run as agent) and an output style. See "Chat options" below.
- **About models** (Alt+L), after Model: the chosen provider's models, with what each is for,
  its version, the effort levels it takes and, on API credits, its price. Arrow through the
  list; the details are in a read-only box below it. **Use selected model** chooses the model
  you're on; **Close** or Escape leaves Model as it was. For Claude it also lists Claude Code's
  older, pinned versions, such as Opus 4.8, which stay the same when newer ones come out;
  choosing one adds it to Model. **Refresh model list** asks again without sending anything.
  Copilot lists its models only when a chat starts, so before your first Copilot chat only its
  configured model is there.
- **About permissions:** a note on what the choices mean for the chosen provider.
- **First message:** what you'd like the AI to do.

Press **Ctrl+Enter** from anywhere in the dialog (or Start). For Codex, the model and effort
are checked again as the chat starts. If the first message never reaches Claude (Claude Code
isn't signed in, for example), it goes back into the reply box, and Send starts the chat again.

### Branches and worktrees

A new branch starts from some point in the repository's history, and where depends on how you
asked for it. This is where each way starts, and how to say which you want.

- **New Session, A new worktree, with a new branch name:** **Start from** (Alt+A) chooses.
    - **The remote's main branch, fetched first**, such as origin/main, is chosen to begin with.
      It's fetched just before the worktree is made, so the branch starts from the newest main,
      not an old copy. It's what Claude Code's own worktrees do.
    - **What the folder has checked out**, named, such as "work, what the folder has checked
      out", starts from the branch the folder is on now, with any changes it has that main
      doesn't.
    - For a Claude chat, if your Claude Code settings say `"worktree": {"baseRef": "head"}`, the
      folder's branch is chosen to begin with instead.
    - If the repository has no remote, or the fetch fails, the branch starts from the folder's
      branch, and you hear that and why. It never starts from an old copy of main.
    - Start from is off for a branch that already exists, which is used as it is, and for one
      only the remote has, which tracks it. Its name says why it's off. If the fetch takes a
      while, you hear "Fetching origin/main, then making the worktree."
    - The new branch doesn't track main, so pushing it never goes to main.
    - A branch checked out somewhere already, such as main in another worktree, can't have a new
      worktree too: git allows a branch in only one place. Branch lists it last, saying so, and
      Start says where it is. To work from main, type a new branch name and start it from
      origin/main. A branch whose worktree folder was deleted without git worktree remove is
      listed as "held by a removed worktree": git still holds it until you run git worktree
      prune in the repository.
    - This works whichever AI the chat is with: The Chat Place makes the worktree.
- **Asking Claude for a new worktree during a chat,** such as "make a new worktree called fix-x":
  Claude Code makes `.claude\worktrees\fix-x` on a branch called `worktree-fix-x`, from the
  remote's main branch (or the current branch with `"baseRef": "head"`). The chat carries on
  there in later turns, and The Chat Place follows it: you hear "Fix it moved to worktree fix-x,
  on branch worktree-fix-x, from origin/main." The chat's folder in the list changes to match.
  Asking Claude to leave the worktree moves the chat back, and you hear that too. A command that
  only changes folder, such as cd, doesn't move the chat.
- **Asking any AI for a new branch, without a worktree:** it starts from the branch the folder is
  on now, in the same folder.
- **Codex and Copilot** run git themselves for a worktree, so where it starts depends on the
  command they run. The Chat Place doesn't follow a Codex or Copilot chat into a worktree yet.

To be sure, say which you want, such as "make a new worktree called fix-x from origin/main" or
"...from the current branch". To check afterwards, **Properties** (Alt+Enter) lists the chat's
**Branch**, its **Worktree** if it's in one, and what the branch **started from**, when git
still records it.

### Changing a chat's model, effort or permission mode

For a Claude chat started here, these items in **Chat, Chat Settings** (Alt+C, N) change what its
next turns use. Each opens a list that starts on the current choice, marked "(now)"; choose
another and press Enter, or Escape to leave it as it is. Chat Settings also has
**Chat Permissions** (C, or Ctrl+Shift+H) and **Chat Options** (O).

- **Change Model** (Alt+C, N, M): Default, Opus, Sonnet or Haiku.
- **Change Effort** (Alt+C, N, E): Default, Low, Medium, High, Extra high or Max. Models that don't
  support effort levels ignore it.
- **Change Permission Mode** (Ctrl+Shift+O, or Alt+C, N, P): auto, accept edits, manual or plan.

You hear the change and when it counts, such as "Permission mode for Fix the build: plan, from its
next turn." In a Claude chat with a turn running, Change Model and Change Permission Mode change
that turn too, and you hear "Permission mode for Fix the build: accept edits, now and for later
turns." If Claude Code can't change the running turn, it carries on as it started, the change
counts from the next turn, and you hear that instead. Change Effort always counts from the next
turn. The chat's heading, at the top of its messages, says its model, and its effort and mode
when they aren't the defaults: "on Opus at high effort, plan mode". Approving a plan, or allowing something
"for this chat" that switches mode, changes the mode as well; approving a plan starts on the
mode you chose here, unless that was plan. If Claude switches to plan mode by itself, the chat
stays in plan mode for later turns too, and approving the plan starts on the mode it had before.

In a Copilot chat started here, **Change Model** lists the models Copilot offers that chat, with
the premium requests a message costs, and you hear the change, such as "Fix the build now uses GPT
Mini (0.33x), from its next turn." The chat must be open in Copilot first: select it and wait
until it's ready. Once it is, the chat's heading says the model Copilot reports for it, such as
"on GPT Mini (0.33x)". Change Effort doesn't apply: effort is Copilot's own. Change Permission
Mode switches between agent mode, plan mode and Auto (see "Copilot plan mode" and "Fewer questions:
Auto, your rules and Allow for This Chat").

For a Codex chat started here, **Change Permission Mode** switches between read-only and editing
files in its folder, with you or automatic approval review checking requests, and its last choice
is **Plan**, as for Claude. Plan keeps the file access the chat has: the text above the list says
which, and that choice is marked "(file access now)". Choosing any other mode, that one included,
takes the chat out of Plan. Finish or stop the
turn first. The chat keeps its history, and the new mode applies from its next turn, even
before its first. Until the new mode has been checked with Codex and saved, the old one stays in
effect. If that fails, sending stays off: press **Stop** (Ctrl+Period) to have The Chat Place
check the chat with Codex, or try Change Permission Mode again. Nothing is sent while it checks.
**Change Model** and **Change Effort** also work when the chat is idle, with choices from Codex;
once checked with Codex and saved, they apply from the next turn. Change Effort's first choice
is **Codex's default**, and so is Change Model's, which names the model that is now, such as
"Codex's default (GPT-5.5)". Choosing it puts the chat on Codex's default and its default effort,
and the chat follows that default at each turn, so it moves to a new one if Codex's default
changes. Properties (Alt+Enter) says "Model chosen: Codex's default (last used …)" with the model
it was last on. On a chat with no model chosen, Change Effort offers the efforts of Codex's default model, and
choosing one puts the chat on that model.
A model Codex no longer lists can't take an effort: Change Effort says so, and Change Model chooses
another. `/plan` in Insert Command or Skill (Ctrl+/) also chooses Plan or Default, and agrees with
Change Permission Mode.

Chats started elsewhere are set in the app or terminal where they run, so for them these items
say so and change nothing.

### Chat options: run as agent, instructions, output style and more folders

A Claude chat can run as one of your agents, with instructions of its own, in an output style,
and with more folders to work in. A Codex chat can have instructions and more folders. Choose them
with **Chat Options** (Alt+H) in New Session or Continue Here, or for a Claude or Codex chat
started here, with **Chat, Chat Settings, Chat Options** (Alt+C, N, O). For Claude, the dialog has:

- **Run as agent** (Alt+A): None (Claude Code's default), or one of the agents Claude Code knows for the
  chat's folder, such as your code-reviewer, each listed by name. The chat
  then runs as that agent, with its instructions and tools. An agent with a model of its own uses
  that model whatever the chat's is, and the list says so, such as "code-reviewer (uses its own
  model, opus)"; the chat's heading still names the chat's model. OK refuses, and says why, an
  agent whose own model can bill usage credits: a 1M context model, or Fable unless the chat is
  on Fable too.
- **Agent description** (Alt+P): a read-only box with the whole description of the agent chosen
  above, to read by line. It changes as you choose another agent.
- **Output style** (Alt+S): your setting (named, such as "Your setting (Proactive)"), or one of
  the styles Claude Code offers, yours included. It changes how Claude writes its replies.
- **Instructions for this chat** (Alt+I): anything Claude should always do in this chat, such as
  "Answer in British English" or "Never change the tests". Enter starts a new line. They're added
  to Claude's own instructions for every turn. The limit is 8,000 characters, and OK says if
  they're longer.
- **More folders** (Alt+F): folders Claude may also work in. **Add Folder** (Alt+D) chooses one,
  though not a whole drive; **Remove** (Alt+R), or Delete in the list, takes one off. They show in
  Chat Permissions as "Work in the folder …", where you can also take one back.
- **About these options** (Alt+B): what each one does.

The agents and styles are the folder's own, asked of Claude Code in the background each time the
dialog opens, which costs nothing. The ones last known show until the answer comes, and you hear
when they're ready or if they changed. Press **OK** (or Ctrl+Enter) to keep your choices. In New
Session, what you chose follows the button and you hear it, such as "Chat options: agent
code-reviewer, instructions."

For a chat that already exists, changes apply from its next turn, and you hear what changed,
such as "Fix the build: agent code-reviewer, from its next turn." A turn that's running
carries on as it started. The chat's heading says the agent when its name is short ("as
code-reviewer"), and Properties (Alt+Enter) lists the agent, the output style and the
instructions.

For Codex, the dialog has **Instructions for this chat** and **More folders** only, and its note
says how they work: instructions are sent with each Codex turn, and Codex can change files in
the more folders only when its permission mode lets it edit files. For a chat already started,
a folder you remove is left out of the next turn. Codex takes the changes between turns: choose OK
during a turn and the dialog stays open with what you typed, saying "Codex is still working in this
chat, and Chat Options change only between turns. Press OK again once it has finished; what you
typed stays here." Changes apply when you choose OK, once they've been checked with Codex and
saved.

### Ask Aside: a question about a chat

To ask Claude something about a chat without adding to it, such as "which file did you change
for the login bug?", press **Ctrl+Shift+Y** (Chat, Ask Aside, or Ask Aside on a chat's menu in
the list). It's like Claude Code's /btw. It works for Claude chats started here, desktop app
chats and terminal chats, even while a turn is running. Claude answers from the chat up to its
last finished reply, so a turn that's running or didn't finish (it was stopped, or ended in an
error) isn't included, and until something in the chat has finished, there's nothing to ask
about. A chat compacted after its last finished reply (during a long turn, or by /compact
after a turn that didn't finish) can be asked about again after Claude's next reply.
It also works for local Codex chats,
including chats started elsewhere. It isn't available for Cowork chats, kept copies or Copilot
chats.

- Type in **Your question** (Alt+Q). Enter starts a new line; **Ctrl+Enter** asks, as does
  **Ask** (Alt+A). You hear which provider is answering, such as "Asking Codex."
- The answer appears in the **Answer** box (Alt+W), in words without markdown marks (a code
  block says what it is, with its code on the lines after). Focus moves there to read it by line,
  and it's read out as a reply is, by your announcement level.
- Ask as many questions as you like. **Questions and answers** (Alt+N) lists them, newest last;
  arrowing shows each one in the Answer box, and Enter takes you there. Each new question is
  sent with the newest 20 earlier answers, a long one shortened, so you can ask a follow-up such
  as "what did you mean by that?".
- A chat's newest 50 questions stay listed when you close the dialog and come back, until you
  quit The Chat Place. They're kept in memory only, never saved. **Clear List** (Alt+R) removes them.
- **Copy Answer** (Alt+C) copies the selected answer as it was written.
- While the provider is answering, Ask becomes **Stop** (Alt+S), and Escape stops it too. Otherwise
  Escape, or Close, closes the dialog.

Nothing is added to the chat, and nothing in its folders changes: Claude answers in a copy of the
conversation that's never saved, with the chat's model, and can only read files, in the chat's
folder and its More folders (no commands, skills, edits, hooks or connected tools, so a question
starting with a slash is just a question). Each question uses your Claude plan, as a message does.

For Codex, each question uses a temporary copy of the chat that can only read files, in a separate
Codex process, and your ChatGPT plan. Commands, connected tools, hooks, memories, Goals and
subagents are turned off in that copy. It holds the chat up to its last finished turn, so a turn
that's running or didn't finish is left out. Closing the dialog cancels it. Its questions and
answers aren't saved in the chat.

### Replying

In a chat started here, type in the reply box and press **Ctrl+Enter** (or Send). You stay in
the reply box, and you hear what was sent and where, such as "Sent to Fix the build: Run the
tests." When the AI finishes, its answer is announced.

While the AI is working, you can still send. Your message is **queued** ("Queued for Fix the
build: …"), shown at the end of the messages as "Queued: …", and sent once the current turn
finishes. **Stop** (Ctrl+Period) ends the turn, and anything it started, such as a build; queued
messages then go back into the reply box, to change and send again. You hear "Stopping.", then
"Fix the build: stopped." once it has. The chat isn't moved to the top of the list or marked as new, its row says
"idle: stopped", and it isn't counted as needing you. A turn that ends for a reason you didn't ask
for, such as the AI's program closing or a charge being refused, says the turn failed, and needs
you. If the answer finishes just as you press Stop, you hear the answer instead. If Codex still hasn't
stopped about 20 seconds later, you hear "Fix the build: Codex hasn't stopped yet. Press Stop again
to check." Once the chat has a turn somewhere else, such as in a terminal, its row no longer says
"stopped". What else you
can do with a queued message depends on the provider:

- **Claude:** on a queued message, Ctrl+Enter sends it now, and Claude answers it straight away,
  in the same turn. Its menu can also edit or remove it, and Delete removes it (on a Mac,
  Fn+Delete).
- **Codex:** **Edit Queued Message** brings the selected message back to the message box,
  keeping its images, skills and full text. The text box shows what you typed; restored files
  and skills appear in Attachments, where Delete removes one. A skill token you typed stays
  in your text. **Remove Queued Message** or **Delete** removes
  just that message. Sending an edited message again puts it after any others still queued.
  **Send Now** (**Ctrl+Enter** on its row) steers it into the running turn, as **Ctrl+Alt+Enter**
  does, without interrupting a command. A refused steer stays queued; if delivery is uncertain,
  it comes back with a warning to check history before sending again.
- **Muse Code:** queued messages go one at a time. **Send Now** (**Ctrl+Enter** on its row),
  **Edit Queued Message** and **Remove Queued Message** (**Delete**) work as in a Codex chat.
  Send Now takes only text: a message with an image stays queued.
- **Copilot:** queued messages go after the reply. Stop returns them for editing.

To change what the AI is doing without stopping it, **steer** instead: type your message and
press **Ctrl+Alt+Enter** (Cmd+Option+Return on a Mac), or choose Chat, Steer: Send into the
Running Turn. Your message goes into the turn that's running, and the AI takes it in at its next
step and carries on with it in mind, such as "also update the README" or "use the other test
file". You hear "Steering Fix the build: …", then "Fix the build has your message" once Claude
takes it in, or "Steered Fix the build: …" once Codex accepts it. Ctrl+Alt+Enter on a queued
message steers that one instead of waiting. With no turn running, Ctrl+Alt+Enter just sends.
Until the chat's own history shows it, a steered message is at the end of the messages list as
"Steering, waiting for Claude: …", and the row says where it is as that changes, such as
"taken in by Claude" or "accepted by Codex".

- If Claude had already finished its reply, you hear that reply, then that it's answering your
  message now.
- If the turn ends or you press Stop before the message is taken in, it comes back to the reply
  box (a queued one stays queued, or comes back with the rest when you press Stop). It's never
  lost or sent twice. A message sent with Send Now comes back the same way. If your Claude Code
  is too old to say what it took in, you hear that the message "may not have been taken in":
  check the chat before sending it again.
- If Codex doesn't confirm a steered message (an error, or the connection is lost), it comes back
  to the reply box, even a queued one, with a warning to check the chat's history first, since
  Codex may have it. It's never sent again on its own.
- Copilot chats can't steer yet: Ctrl+Enter queues the message.

Sometimes Claude starts a command that runs in the background, such as a build or a wait for
GitHub checks, and answers while it runs. You hear the answer and what is still
running ("Still running in the background: Windows build"), but the turn stays open. When the work
finishes, Claude carries on by itself, and its next answer is announced as usual. While Claude is
waiting, what you send goes to it at once instead of being queued. Stop ends the turn and the
background work with it.

Claude can also set a check for later: "I'll look at the pull request again at 2:00 PM", a `/loop`,
or a watch on a command's output. In a Claude chat on your subscription, the chat stays open for it
while The Chat Place is open. You hear the reply and what's next ("Scheduled check at 2:00 PM", or
"Scheduled check at 1:30 PM, and every 30 minutes after that"). The chat's row stays working,
with "next check at 2:00 PM" (or "watching: Watch PR 749") as its detail, and Turn Status
(Ctrl+Shift+T) and Properties (Alt+Enter) say each check that's waiting. At that time Claude
starts by itself, the row says it's working, and its answer is announced like any reply, with
"scheduled check" before it: "PR 749, scheduled check: The checks passed." The finished sound
plays, and a notification appears if The Chat Place isn't in front. If the check needs your
permission, it asks as any turn does and waits for you, however long that takes; nothing is
answered for you. Once nothing more is waiting, the chat closes as usual. What you send meanwhile
goes to Claude at once, and the checks stay set.

Each check is held to the same rules as a message you send: the same sign-in, never an API key in
your environment, and never usage credits unless you said yes for that message, as Send asks. If
one of those is wrong when a check starts, it's stopped and you hear why.

A check isn't kept, and you hear which ones won't run when Claude's reply ends, when:
- the chat is on API credits: "This chat ends when Claude's reply does, so the check Claude set
  for 2:00 PM won't run";
- as many chats as Settings allows are already waiting for checks (3 at first; see "Settings");
- it's more than 7 days away: "That's more than 7 days away, too long to keep the chat open, so
  the check Claude set for 2:00 PM on Thursday, December 10 won't run."

A repeating one is said by how often ("the repeating check Claude set to run every 30 minutes"),
and a watch by what it watches ("the watch Claude started (Watch PR 749) stops"). Stop ends the
chat's checks too, and says so first: "Stopping ends the check Claude set for 2:00 PM too." There's
no stopping one check alone; ask Claude to cancel it. Taking a folder away from a waiting chat in
Chat Options stops it at once, and its checks with it, so the folder can't be reached; you hear
"stopped for its new chat options" and which checks won't run. Taken away while Claude is still
answering, the chat ends with that answer instead of waiting. Other changes to its settings count
once its checks end, or after Stop. Hide, Delete and Put Files Back don't work on a waiting chat:
they say "That chat is waiting for a check Claude set. Stop ends it." Quitting asks first, as it does when work is
running: "1 chat is waiting for checks Claude set, which won't run if you quit. Quit anyway?", with No as the
default. The line saying which checks won't run stays after that reply, with the date, in the
messages list, in the full message and in exports, so it's there when you come back to the chat;
Copy Message leaves it out. Checks only run while The Chat Place is open.

To end just one piece of background work and keep the turn, choose
**Chat, Stop Background Task**, just below Stop Running Turn. It's available while the loaded Claude chat has background work running. It lists each
one with how long it has run ("Windows build, running 3 minutes"); choose one, press Enter, and
answer Yes to stop it. You hear "Stopped Windows build." The rest keeps running. If that was the
last of it and Claude had already answered, the turn ends as it would when the work finished. If
it finishes while you're choosing, you hear "Windows build has already finished" and nothing else
happens.

If Claude Code can't reach Claude's service, or the service is busy, it tries again by itself.
You hear a retry once per turn for each reason, such as "Claude is retrying: the service is
overloaded. Attempt 2 of 10, next in 8 seconds"; the status bar shows each one. Other reasons
include "the service is busy", "the service had a problem (error 503)", "signing in failed" and
"the service refused the request (error 403)". If Claude Code moves a turn to another model because the first one failed, you
hear that too: "Claude switched to Sonnet 5.5 because Opus 5.5 was overloaded." It goes back to
the chat's model on the next turn. A turn that would move to Fable is still stopped. When Claude
saves a memory, you hear "Claude saved a memory: build steps" if announcements are set to Full;
otherwise it's on the status bar.

You also hear when Claude changes a chat's permission mode by itself, such as when it starts
planning: "Claude switched to plan mode." A change to plan mode, or to one that asks more often,
stays with the chat. A mode that lets Claude do more without asking, such as one you chose from
your phone over Remote Control, applies to that turn only:
"Claude switched to auto mode for this turn. Later turns start in manual mode."

**Ctrl+Shift+T** (Turn Status) says how long the AI has been working on this turn and what it last
did, or what is still running in the background, whether Claude is retrying, and how far along
the task list is. There's no time limit on a turn. When nothing is running in the open chat, it says
how long the last turn took, "The last turn took 2 hours 15 minutes.", unless that isn't known.

### Commands, skills and attachments

These are for Claude and Codex chats started here:

- In a Claude chat, **Ctrl+/** (or the Commands button) lists your skills and slash commands, then Claude Code's
  own, such as /compact and /context, each with its description. Type to filter, Down to the list,
  Enter to choose: it goes at the start of the reply box, ready to finish and send. In a Codex
  chat, the same picker offers enabled skills and chat controls, such as `/plan` and `/compact`;
  see "More controls for Codex chats started here". Copilot doesn't have this picker yet.
- **Console output you paste** (Ctrl+V), in the reply box or New Session's First message, goes
  in as a code block, whichever AI the chat uses: output with a prompt such as `PS C:\work>`,
  an error from PowerShell or Python, or lines padded with spaces as a console window copies
  them. The padding is trimmed, and you hear "Pasted console output as a code block" with its
  lines. It's in the box before you send, so you can change it; to send it as plain text,
  delete the two lines of backticks around it. Other text pastes as it is.
- **Ctrl+Shift+F** (or Attach Files) adds files and pictures to your next message, and **Ctrl+V**
  in the reply box attaches a picture on the clipboard, such as a screenshot, or files you
  copied. The attachments are
  listed under the reply box, and Delete there removes one (on a Mac, Delete or Fn+Delete).
  The provider sees pictures as pictures, and reads other files from where they are. Queued
  Codex messages keep their image and skill inputs. Editing, Stop and recovery after a failed
  send keep images in the attachment list and selected skills with the draft.

### Saved prompts

Keep messages you send often as prompts, each with a name, and put one in the reply box when you
need it:

- **Ctrl+Shift+P** (Chat, Prompts) lists your prompts by name, with the selected one's text below
  it (Alt+X to read it). **Enter**, or Use, puts the prompt in the reply box of the loaded chat,
  at the cursor, ready to change and send.
- In the same dialog, **New** and **Edit** ask for a name and the text (Enter starts a new line in
  the text, and Ctrl+Enter saves). **Delete** asks first; so does the Delete key on a prompt (on
  a Mac, Fn+Delete). **Move Up** and **Move Down** change the order. Each change is saved straight
  away, and you hear what happened, such as "Prompt saved: Review". Escape closes.
- **Ctrl+Shift+Enter** in the reply box saves what you've typed as a prompt and sends it. It asks
  for the prompt's name first, starting with the message's first few words. Press Escape there
  and nothing is saved or sent: your message stays in the reply box.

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
  It isn't kept once you close The Chat Place.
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
- A message in any topic can be a favorite (Ctrl+D). It stays one when you start a new topic, and
  Enter in Favorite Messages goes to it in the topic it's in. The row a topic starts with isn't a
  message, so it can't be a favorite.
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
  - **Files only**. The button then reads **Put Files Back** instead of **Retry**, as no new chat is
    made.

  **What happens** (Alt+H) says what the choice will do, naming the files. Enter in that box
  only says where to go, so nothing starts by accident: Tab to Retry (or Put Files Back) and press
  Enter to go ahead, or press Escape to change nothing.

  Going back in the conversation makes a new chat of your own, "<title> (retry)", in the
  same folder. Its conversation is the original's up to just before your message, and your
  message is in its reply box to change and send. Until you send it, the messages list has a
  message that begins "No messages yet. This chat is a new copy of <title>, up to the point you chose. Send a
  message to start it." Retrying from your first message instead says "No messages yet. This
  chat goes back to before your first message in <title>, so it starts with no history. Send a
  message to start it." It starts on the original's model,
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
  choice says "(unavailable)", and What Happens says why, such as "The Chat Place has no saved
  copies of your files from before this message, so they can't be put back." For a desktop app
  or terminal session it says files can be put back only for chats started in The Chat Place,
  and Conversation only makes a new chat of your own from it. If Claude Code itself can't put
  the files back, you hear why, such as "it didn't save copies of the files for this chat". It isn't available while Claude is
  working in the chat, or while another chat of yours is working or waiting on you in the same
  folder. Until the files are back, nothing in that folder sends: not this chat, and not New
  Session or Continue Here.
- **Branch from Here** (Alt+C, F; or Branch from Here on a message's menu) works on any of your
  messages or Claude's replies: a new chat, "<title> (branch)", whose conversation ends with
  that message, opened with an empty reply box, to try another way from there. It changes no
  files.

In a **Codex chat**, Retry from Here makes a new copy ending before the selected message of
yours, with that message ready to change and send. Only the conversation goes back: Codex
doesn't put files back, so they stay as they are, and Conversation only is the choice offered.
Branch from Here makes a new copy with the whole turn containing the message you chose, yours or
Codex's, including any later messages in that turn. It works only on a turn Codex has saved, so
branching from a turn that's running waits for it to finish. Both keep the original chat.

A Codex copy keeps the original's permission mode, model, effort, Chat Options, connected tools
and Plan mode, as a Claude copy does. What you allowed in the original with Allow for This Chat
stays with the original. Branch from Here says so before it makes one, and you hear it again when the copy
opens, for example after Retry from Here: "Opened <title> (retry). It keeps the original's
settings. The original chat is kept. Change your message and send when ready." No copy is made,
and you hear why, if the chat's folder or one of its additional folders is no longer the one it
was allowed to edit, or if a change to its permissions hasn't been confirmed; press **Stop**
(Ctrl+Period) to have it checked.

A copy of a Codex chat started elsewhere, such as in the Codex app or CLI, has no settings here to
keep: it asks before changing files and uses Codex's default model and effort, as the question
and the message when it opens say. Change Permission Mode (Ctrl+Shift+O; Chat, Chat Settings) in it lets it edit.

Copilot chats don't have these yet.

### Sending a reply to another chat

Two agents can work on the same thing, with you passing their words between them: Claude builds
and Codex reviews, say, or you ask both and let each answer the other. **Ctrl+Shift+E** (Chat,
Send Reply to Another Chat, also on a reply's menu in the messages list) does the copying and
pasting.

1. In the chat with the reply, select it in the messages list. If a message of yours is
   selected instead, the latest reply is used.
2. Press **Ctrl+Shift+E**. **Send to** lists your Claude, Codex and Copilot chats started here,
   other than this one. Desktop app, terminal and hidden chats aren't offered. At the end of the
   list are **New Claude chat**, **New Codex chat** and **New Copilot chat** (each when that
   provider can start one), to start a new chat with the reply.
3. Below it, **Message** has the reply, starting with a line that says which agent wrote it and
   in which chat, so the agent reading it knows these are another agent's words, not yours.
   Change it or add your own words; Enter there starts a new line.
4. Press **Ctrl+Enter** (or **Enter** in the list, or Send). The Chat Place goes to that chat and
   sends it, just as if you'd typed it there: you hear what was sent and where, as when you send,
   and it's queued if that chat is working. A Codex or Copilot chat that isn't ready yet gets
   ready first ("Getting Reviewer ready"), and the message goes when it is; if you go to another chat before
   then, it isn't sent and stays in that chat's reply box.

To a new chat, New Session opens next, with the message as the first message, the folder of
the chat the reply came from, and the title "Forwarded from" and that chat's title. Choose the
permission and model, then press Start.

**Just send it** (Alt+J) is chosen under Send to. Choose
**Start an agent conversation with both chats** (Alt+C) instead to make the two chats an agent
conversation (see the next section), and give it a title in **Agent conversation title** (Alt+I).
The reply goes as its first hand-off and the chat you sent it to answers first; you approve each
hand-off. When it can't be done, because a chat wasn't started in The Chat Place, is already in
an agent conversation, or is still working, the option says "unavailable" and why,
and Send says it in full.

When the answer comes, press **Ctrl+Shift+E** again: the chat the reply came from is first in the
list, so **Enter** sends the answer back. If a message can't be sent, it's left in that chat's
reply box, so nothing is lost. If the dialog's title says the chat is still working, the reply
you're sending may be a step on the way rather than its answer.

A forwarded message is only ever a message. It can't answer a question or approve a tool for the
other agent: those still come to you, in each chat, as they always do.

### Agent conversations

An **agent conversation** puts two chats, any of Claude, Codex, Copilot and Muse Code or two of one, in one
conversation with you, and passes each one's replies to the other. A third chat can join, and then replies
go round in turn: the first agent's to the second, the second's to the third, the third's back
to the first, and each agent is sent the replies it missed along with the one passed to it.
It's Send Reply to Another Chat done for you, turn after turn.

**Starting one:** press **Ctrl+Shift+G** (File, New Agent Conversation).

- **Kind of conversation:** "Your own roles", or a ready-made kind that fills in the roles,
  new chats' permissions and who goes first, which you can still change:
    - **Builder and reviewer:** one builds; the other reviews each change without editing, and
      the builder fixes what it finds. A new reviewer chat starts read-only: Claude in Plan
      mode, Codex asking before any change.
    - **Second opinion:** one answers; the other gives its own answer and says where it agrees
      or differs. Both start read-only.
    - **Debate:** each argues for a different approach and answers the other's points; you
      decide.
    - **Plan and do:** one makes a plan without changing anything; the other carries it out.
- **Title:** the conversation's name. Left empty, it's the opening message's first line.
- **First agent's chat** and **Second agent's chat:** a new Claude, Codex, Copilot or Muse Code chat, or
  one of your chats started here, which keeps its history. New Copilot chats are offered once
  the Copilot preview is on in Settings and Copilot CLI is installed. A chat can be in one conversation at a time.
- **Third agent's chat** (optional): "No third agent" unless you choose one.
- **Role** (optional) for each, such as "Build the fix" and "Review each change; don't edit
  files". Each agent is told its role and the others'.
- **New chat's permission:** for a new chat, its permission mode, as in New Session.
  Codex offers four choices: read-only or edits in its folder, each with human or automatic
  approval review. Templates keep human review unless you explicitly choose automatic review.
  Copilot has one, "Asks you before it changes files or runs commands": it asks you about each
  edit and command that your rules, Auto or a kept command doesn't answer, whatever the template, so a reviewer told not to edit files is trusting
  Copilot to keep to its role, and you to refuse if it asks.
  A new Muse Code chat offers the four profiles New Session does: Read only, Ask me (where it
  starts), Auto-review and Unrestricted; a template's reviewer starts on Read only. Start asks
  you first, with No as the default, before Auto-review or Unrestricted, since in a
  conversation that hands work on by itself nothing would ask you.
  **Folder for new chats** is where they work.
- **Hand-offs:** approve each one, or automatic (offered once it's on in Settings), with a
  **Turn limit**.
- **Who goes first:** any one agent, or all of them (Both, or Everyone with three).
- **Opening message**, then **Ctrl+Enter** (or Start).

The conversation is one row in the session list, with Provider "Claude + Codex" and Kind "agent
conversation". Its chats leave the list while they're in it;
**Session, Agent Conversation Members** goes to any of them.

**Each agent's own chat, and getting back:** the conversation's row shows every agent's
messages together. Each agent also keeps a chat of its own, which isn't a row in the session
list while it's in the conversation.

1. To open one, choose **Session, Agent Conversation Members**, arrow to the agent and press
   Enter. You hear whose chat it is: "Claude 1's own chat, in Uploader fix."
2. To get back, choose **Session, Agent Conversation Members** again from the chat's
   messages or reply box. Its first entry, **The whole conversation**, is already selected,
   so Enter takes you back to the conversation and selects its row.

In that list, the agents follow The whole conversation, in order, with the chat you're in
marked "(you're here)"; choose another agent to go straight to its chat. The session list's
highlight stays on the conversation's row while you're in an agent's chat, so Enter on that
row takes you back too. While you're in an agent's own chat, Properties (Alt+Enter) and Turn Status (Ctrl+Shift+T)
also say which conversation it belongs to.

**Changing an agent's model or effort:** on the conversation,
**Chat, Chat Settings, Change Model** and **Change Effort** first ask which agent ("Model for which agent?"), listing each
agent's name, chat title and current setting. Choose one, and that agent's usual model or
effort list follows. When only one agent can take the setting, the question is skipped.
Copilot agents are offered for model only. In an agent's own chat, the commands change that
agent directly. Each provider keeps its usual behavior for a running turn, and the message
says when the change takes effect. Properties on the conversation lists each agent's model
and effort.

**Reading it:** the messages list has every agent's messages in order. Each starts with who said
it: "Claude: …", "Codex: …", "You, to Codex: …". The relay's own lines start with "Relay", such as
"Relay: Claude's reply passed to Codex." If you changed a reply before handing it on, that line
adds "with your changes". Each is one line in the list, and Enter reads exactly what was sent:
the setup each agent got, word for word, or the reply as it went. When you type with a reply
waiting, your words follow that line as your own message.

**Files that changed:** when an agent edits files in its turn, the reply that's passed on ends
with a list of them, "Files Claude changed in that turn", so a reviewer knows what to look at.
For Copilot, the list is read from Copilot's own log when its turn ends.
The list is part of what was sent, so Enter on the relay line reads it.

**Writing in it:** what you type goes to the agent whose turn it is (Turn Status says which).
Start with @ and a name to choose: "@Codex check the tests", or with the name and a comma, as
you'd write to someone: "Codex, what's broken?". "@all" goes to every agent (their replies
are then shown but not passed on). If a reply is waiting to go to the agent you write to, it goes
along with your words, ahead of them, instead of being dropped; "@all" takes it along too. If you
write only to the agent that sent it, you've carried on with that agent instead, so the waiting
reply is set aside, and you hear so.

**Hand-offs:**

- **Approve each** (the default): when an agent answers, you hear its reply, and it waits to go
  to the other agent; the row says so. Most of the time you just type your next message, as in
  any chat: it goes to the other agent, with the waiting reply ahead of your words.
  **Ctrl+Shift+E** is there when you want to pass the reply on without adding anything, or read
  and change it first: it shows the reply, labeled with who wrote it, and Ctrl+Enter sends it.
- **Automatic:** turn on "Let agent conversations hand replies across automatically" in
  Settings, then choose Automatic in New Agent Conversation, or for a conversation with
  **Session, Agent Conversation Hand-offs**, which can also make it say only when it stops or needs
  you. If Claude or Codex is near a usage limit, you're asked first: every exchange uses both
  subscriptions. Copilot's account allowance is shown in Usage and Context, but automatic
  hand-offs don't check it: check it before enabling them, since each Copilot turn uses premium
  requests. Replies go across by themselves until the turn limit (6 exchanges unless you
  choose another). Approving what an agent asks, such as running its tests, doesn't stop it.
  It pauses when you refused something during a turn, or a request went unanswered: you hear
  why, and the last reply waits for Ctrl+Shift+E. It stops when a turn fails, and you hear
  why; your next message goes back to that agent. A message from you, or a reply you hand on,
  starts it again with a fresh count.

With sounds on, a reply that goes across by itself plays **Agent reply handed on**, so you can
follow an automatic conversation with nothing said. A reply that waits for you, in either mode,
plays **Reply finished** (**Another chat finished** if the conversation isn't open). In a scheme
with no sound for Agent reply handed on, such as Essentials, one of your own made before it,
or one where you chose None for it, a reply that goes across sounds as a reply, followed by
**Message sent** if the scheme has it.

In either mode, the relay finishes when an agent ends its reply with DONE once the others have
replied since your last message, when the replies start repeating each other, or when the
agents are only thanking each other. A DONE before the others have had their say goes on to
them like any reply. You hear that,
and the last reply still waits for **Ctrl+Shift+E**, because a reviewer's DONE usually comes
with its findings, which the other agent needs. The row doesn't say it needs you for it.
Anything you write to the agent it waits for takes it along.

An agent that answers and leaves work running in the background, such as a build, is handed on
when it answers, not when the work finishes.

**Stopping:** **Ctrl+Period** stops every agent and the relay. A reply that was waiting to be
handed on isn't passed on, a message that hadn't gone yet comes back to the reply box, and your
next message goes to the agent you stopped.
**Ctrl+Shift+T** says what each agent is doing, how far the count has got, and who your next
message goes to. **Ctrl+Shift+U** lists each agent's context and each provider's limits,
including Copilot account allowances and each Copilot chat's premium requests used.

**Safety:** questions and requests needing human approval come to you through **Ctrl+Shift+A**.
Codex uses the approval reviewer selected for its chat; Copilot asks you, apart from what its rules, Auto or a kept command answer. A message from one agent goes to the
other only as a message, labeled as another agent's words; it can never answer a question or
approve anything. Each agent is told to take instructions only from you. Every message uses
that agent's own subscription, so
automatic mode spends both.

**Rename** (F2), **Properties** (Alt+Enter) and **Delete** (Shift+Delete) work on the
conversation's row. Deleting it keeps both chats, with everything said in them, and puts them
back in the list. A chat can't be deleted while it's in a conversation: delete the conversation
first.

## Permissions and questions

In a chat started here, the AI may need your permission before it acts, ask you a question, or
(Claude) have a plan for you to approve. Chats started elsewhere are answered where they run.

### Answer a request

1. You hear that the chat needs you, for example "Fix the build needs you. Claude wants to run
   git push. Ctrl+Shift+A answers." The chat shows as "needs you" in the list.
2. Press **Ctrl+Shift+A** (Chat, Answer). It answers the loaded chat first, then any other chat
   that's waiting.
3. Read the whole request: the command, or the file and what would change.
4. Choose an answer. The safe answer is the default button, so pressing Enter by mistake never
   allows anything. Enter in the request or plan box itself presses it too.

**Escape answers later.** Nothing is allowed or refused by waiting: the turn keeps waiting, and
Ctrl+Shift+A brings the same request back.

**A question in a reply isn't a request.** Claude and Codex decide how to ask you something:
with their question tool, which Ctrl+Shift+A shows with its choices, or in the text of a reply.
Copilot's requests here are permissions only, so Copilot asks its questions in its replies. With
nothing waiting, Ctrl+Shift+A says so and where to type your answer: in the reply box
(**Ctrl+3**); in Express, press **R** on the chat's row; in a chat that's read-only here, it says
where that chat is replied to. To be asked with choices more often, ask the AI to use its
question tool when it needs a decision from you, in a chat or in its instructions file
(CLAUDE.md for Claude, AGENTS.md for Codex).

Once you've answered and nothing else is waiting in the chat, the messages list says the chat is
working again as soon as you're back in it.

**Enter starts a new line and Ctrl+Enter sends, as in the reply box,** in your own answer to a
question, a plan's note, or a reason for Deny. Ctrl+Enter presses the default button: Send
Answers, Keep Planning or Deny. A one-line box, such as a secret answer or a connected tool's
text field, has no new line to start: Enter sends there, and Shift+Enter does nothing but beep.

What each provider offers:

- **Claude, a permission:** **Allow** (this request only), **Allow for This Chat** (keep a rule so
  it doesn't ask again in this chat; shown when Claude Code suggests one; a screen reader
  reads what it would keep after the button's name) or
  **Deny**, the default, with a reason Claude reads if you like.
- **Claude, a question:** it opens on the Question box, to read by line: what Claude wrote just
  before asking (often the thing it's asking about, such as a draft to approve), then each
  question in full. Below it, each question is a group of choices, with Other and a box for your
  own answer. When a choice comes with a preview, the Preview box after the questions shows the
  preview of the choice you're on. Send Answers, or Don't Answer. A question with one answer is a
  single Tab stop, on your choice, or on its first choice until you've made one (the arrow keys
  move between choices); in a question with several answers, each choice is a stop.
  A question with several answers has check boxes, and you can leave them all unchecked: Claude
  is told "None of these". If you haven't been to its check boxes, Send Answers first says that
  nothing is checked, and for which question; press Send Answers again to send it.
  A question with one answer needs a choice: if you press Send Answers
  without one, you're told which question, and OK takes you to that question in the
  Question box, with nothing chosen for you. Tab goes to its choices. If you choose or check
  Other and type nothing, you're asked to type your answer before anything is sent.
- **Claude, a plan:** read it (Read Formatted shows it as a page, by heading), then **Approve**,
  choosing how Claude carries on; **Approve, Don't Start** (Alt+D), when the plan is right but
  you'll build it another day, so Claude stays in plan mode, makes no changes and stops; or
  **Keep Planning**, the default, with what to change. The Note box goes with Keep Planning or
  Approve, Don't Start, for something like "file it as an issue".
- **Codex, a permission:** the request shows the command, its folder and Codex's reason, and a
  "This also needs" list when Codex names extra access, such as writing to another folder or
  using the network. When it names none, the dialog says the command may run outside the chat's
  folder sandbox, where it can change any file you can. It offers the answers Codex allows for
  that request: **Allow Once**, **Deny** (Codex carries on without it), **Deny and Stop Turn**,
  and always **Answer Later**. Enter chooses Deny, or Answer Later when Deny isn't offered.
  Codex's own "for the rest of the session" and "from now on" choices are never offered: the
  dialog says when Codex offered one, and your answer covers this request only. When Codex asks
  for write access to a whole folder for the rest of the session, Allow isn't offered, since The
  Chat Place can't grant that; deny it, or deny and stop the turn. For some Git commands,
  **Allow for This Chat** remembers your approval for this chat (see "For a Codex chat"
  below).
- **Codex, a question:** the question shows which provider is asking, and a secret answer stays
  hidden as you type it. The Question box starts with what Codex wrote in this turn before
  asking, as for Claude.
- **Copilot:** the whole command or change, with **Allow Once**, **Deny**, the default, and
  **Allow for This Chat** for a command it can keep (see "Fewer questions: Auto, your rules and
  Allow for This Chat").
- **A connected tool asks (Claude):** one of Claude's connected tools (see "Connected tools")
  can ask you for something while it works, such as details for a booking. You hear, for
  example, "Plan trip needs you. Trip planner asks: Where would you like to go?". Answer opens on
  the tool's message, to read by line. A form follows, one labeled box per thing it asks for:
  a text box for words and numbers, a check box for yes or no, a list to choose one from, and
  check boxes to choose several; "(required)" marks the ones it needs, a number's limits are
  said with its box, and each has an Alt key of its own, which moves to it without changing it.
  **Send** checks what you
  entered and says what's missing or wrong, then sends it; **Decline** refuses. Enter sends
  from inside the form or on Send. In the message it says "Tab to the form, or to Send", so a
  stray Enter can't send what the server filled in; with nothing to fill in, it says "Tab to Send,
  or to Decline", as sending is then your whole answer. A form The Chat
  Place can't show, such as one with fields inside fields, too many to go through or no proper
  list of fields, says so and
  has only **Decline** and **Answer Later**: Decline tells the tool no, and Answer Later leaves
  the turn waiting until you come back and decline, or stop the turn. Enter in its boxes says
  "Tab to Decline". When the
  tool asks you to open a web page instead,
  Answer opens on the **Address** box, above the tool's message: its line says where the page
  really is, then gives the whole address ("Opens example.com: https://example.com/…"). **Open in Browser** opens it;
  finish there and the tool carries on. Enter in either box says "Tab to Open in Browser, or to
  Decline", so it never opens a page by itself. The Chat Place opens only plain web addresses: https, or http to this computer, with
  no name or password before the host and no hidden characters, and a host in plain letters.

### Review or change permissions

- **Chat Permissions** (Ctrl+Shift+H; Chat, Chat Settings) shows what a Claude, Codex or Copilot chat started here may do
  without asking, working or idle, and lets you remove what you allowed for that chat.
- **Change Permission Mode** (Ctrl+Shift+O; Chat, Chat Settings), or **Change** in Chat Permissions, changes a
  chat's permission mode (see "Changing a chat's model, effort or permission mode").

Desktop app and terminal chats have no Chat Permissions here. The Chat Place never
changes Claude Code's or Codex's own settings files.

### For a Claude chat

Several things together decide whether a Claude chat asks you before it acts:

1. **Your answer to one request.**

    - **Allow** lets this one request run. Nothing is kept; the same request asks again next time.
    - **Allow for This Chat** lets it run and keeps a rule with this chat, so later requests the
      rule covers don't ask. It's shown only when Claude Code suggests something to keep, and what
      it keeps is its description, such as "Allow, and don't ask again in this chat for
      `Bash(git push:*)`". NVDA reads that after the button's name; JAWS says only the name. For a command that writes, such as `mkdir`, it also keeps the folder
      the command works in ("…, and let Claude work in the folder …"), because Claude Code asks
      again without it; Claude can then use that folder as it uses the chat's own. When Claude
      Code suggests only accepting file edits, it switches the chat to Accept edits instead.
    - **Deny** refuses, and can carry a reason Claude reads. It's the default button.

2. **Rules kept with this chat.** What you kept with Allow for This Chat. They last across turns
   and restarts until you remove them in Chat Permissions. No other chat gets them, and a
   Continue Here copy starts with none.

3. **The chat's permission mode.** Auto: Claude decides what is safe to run without asking.
   Accept edits: file edits don't ask; commands that need approval do. Manual: anything that
   needs approval asks. Plan: Claude plans and changes nothing. It counts from the next turn.

4. **Claude Code's own settings.** These apply to every Claude chat in the folder: here, in the
   desktop app and in a terminal. The Chat Place only reads them; change them in Claude Code,
   for example with `/permissions`. They come from:

    - your settings: `.claude\settings.json` in your user folder;
    - the chat's folder: its `.claude\settings.local.json`, and its shared
      `.claude\settings.json`, whose allow rules count only once that exact folder is trusted in
      Claude Code (see below);
    - an administrator's policy file, if your computer has one.

    A parent folder's settings don't count.

#### How the levels combine

- A "never allowed" rule in Claude Code's settings refuses without asking, even if you allowed it
  for this chat or the mode would allow it.
- An "always asks" rule in Claude Code's settings asks every time, even after Allow for This Chat.
- Otherwise, anything allowed at any level runs without asking.
- Claude Code never asks about commands it knows only read, such as `git status`, even in Manual.

#### Trusting a folder in Claude Code

A folder's shared `.claude\settings.json` usually comes with the project, so Claude Code ignores
its allow rules until you've said you trust that folder. To trust it, open a terminal in that
exact folder, run `claude`, and answer yes when it asks whether you trust the files in this
folder. Trust is for that folder only: trusting a parent folder, or the repository a worktree was
made from, doesn't count. Until then, Chat Permissions lists those rules as waiting.

#### Chat Permissions for a Claude chat

- **Permission mode**, in words, with **Change...**.
- **Allowed for this chat:** one row per kept rule or folder, read in full: what it allows, the
  rule itself and when it was allowed, such as "Run git push (any arguments). Bash(git push:*).
  Allowed 19 October 2026 at 14:05." A rule kept before this release says "Allowed: time not
  recorded". With nothing kept, the list says "Nothing is allowed beyond the permission mode."
- Folders chosen in Chat Options are kept the same way, and listed here too.
- **Remove** (or Delete in the list; on a Mac, Delete or Fn+Delete) takes the selected row back,
  and **Remove All** takes them all. Each asks once, naming what goes; No is the default.
  Removing a rule leaves a folder kept with it; remove the folder's row too. A removal counts
  from the next turn: a turn that's running keeps the rules it started with, and the dialog says
  so.
- **About these permissions** (Alt+T) says when a removal counts, then lists the rules from
  Claude Code's own settings that apply to this chat's folder, each with its file, and any shared
  rules waiting for the folder to be trusted. These can't be removed here.

### For a Codex chat

A Codex chat's permission mode is read-only or editing files in its folder, with you reviewing
requests or with automatic approval review. "What a Codex chat may do" lists the limits that
apply to every Codex chat started here.

**Automatic approval review.** Choose it in Permission mode in New Session or Continue Here, or
for a chat started here with Change Permission Mode once its turn has finished. Codex then
reviews the requests that would otherwise ask you, and can allow or deny them. You reviewing requests is the
default, and existing chats keep the mode they have. "Never ask" doesn't mean automatic
approval.

- Before each turn, The Chat Place checks that Codex will use the reviewer you chose. If your
  Codex version or an administrator's policy doesn't allow it, nothing is sent, and you're told
  how to update Codex or choose to review requests yourself. Your Codex settings aren't changed.
- The chat can read files; folder editing covers its own folder. Network access, and temporary
  folders outside its folder, still need approval, and your saved Codex command rules still
  apply. Chat Permissions explains these limits.
- A request that isn't allowed (denied, timed out or stopped) is said once and shown in the
  chat. Allowed requests, which can be dozens in a turn, are said and shown in the chat only
  with **Show Tool Activity** on (Ctrl+T), like tool calls. Either way, Lists, **Auto Approvals**
  (Ctrl+Shift+I, then Ctrl+8 on Windows, or the Kinds list) lists them all, and Turn Status (Ctrl+Shift+T) counts this turn's.
  A subagent's automatic review decisions are included too, with "Codex subagent" in the
  details. A subagent's tool calls and successful file changes also use the parent chat's
  sound settings.
- The latest 128 decisions for each chat, including those Allow for This Chat made, are kept on
  this computer, so Lists and Chat Permissions show them after a restart, even if Codex isn't
  running. Both list them newest first: Chat Permissions under "Recent decisions made for you, by
  automatic review and by Allow for This Chat (newest first)".

**Allow for This Chat** remembers a Git command for this chat and its exact working folder:
ordinary uses of `git status`, `switch`, `add`, `commit`, `push`, `fetch`, `diff` and `log`. It
isn't offered for a command run through a shell The Chat Place doesn't recognize, or one with force or delete options, unknown options, several commands
joined together, shell expansions, another working folder, or extra access listed separately:
those still ask. The button appears only when the request can be remembered.
Codex usually proposes the whole command, so what's kept is often that exact command: a commit with
another message asks again, and a commit message of several words isn't offered the button yet.

A remembered approval is as powerful as **Allow Once**. The command may run outside the sandbox,
reach other files and the network, and run Git hooks or other programs Git is set up to run. The
working folder is where it starts, not a limit on what it can do. A plain push follows the
repository's own settings, which can themselves force or delete.

Approvals survive restarting the app. A Continue Here copy starts with none. The Chat Place
answers Codex for you when a remembered approval covers a request. Like automatic review's,
these approvals are said and shown with Show Tool Activity on, and always listed in Lists,
**Auto Approvals**, as "You allowed it for this chat"; Turn Status counts the current turn's. Codex
itself keeps none of them, and neither Codex's nor Claude's settings are changed.

**Chat Permissions** lists each kept approval and its date, with **Remove** (or Delete in the
list; on a Mac, Delete or Fn+Delete) and **Remove All**. A removal counts from the next approval
The Chat Place sends, even during a running turn; work already approved may finish. Changing
the mode clears the kept approvals. The mode can change once the turn has finished.

Below the list, **About these permissions** (Alt+T) also lists Codex's own saved rules: the
commands you've told Codex to always allow, and any it always asks about or never allows,
with the file each comes from. Each rule covers any command that starts with its words, so
a rule for `git push` also covers `git push --force`. They apply to every Codex chat, so a
command there runs without asking even with nothing kept in this chat. In a chat set never to
ask, Codex refuses a command that a rule says to ask about. The Chat Place only reads them;
change them in Codex or edit the file. Removing The Chat Place's own approval does not remove a
Codex rule.

## Connected tools

Tools, **Connected Tools (MCP)** works for Claude and Codex chats. In a Claude chat you can turn a
tool off or on for the chat itself; in a Codex chat, a tool can be turned on or off only in a new
copy of the chat.

**You can't add a new tool from The Chat Place.** It works with the tools already set up in each
provider. Add or remove Claude's with Claude Code (`claude mcp`) or on claude.ai, and Codex's with
Codex in a terminal (`codex mcp add`), then press **Refresh** (Alt+F). Copilot chats don't have Connected
Tools yet. Claude in Chrome shows in a Claude chat's list as `claude-in-chrome` when it's on (see
"You want Claude to use your browser").

**"3 tools" on a row** means that server or connector offers three separate things the AI can use,
such as searching or fetching a page. **Details** (Alt+D) lists their names, as the server gives
them; The Chat Place doesn't say what each one does. The count is only known once it's connected.
The AI decides when to use them as it works. In a Claude chat, you're asked first if your
permissions say to.

**When a chat has none,** the list says so and why, for example "Codex has no connected tools set
up yet. The last Claude chat you checked has 4 connected tools." **Details** (Alt+D) then says
where that provider's tools come from and how to add one. If Codex couldn't list ChatGPT's apps,
it says that instead: "No servers are set up in Codex, and its ChatGPT apps couldn't be listed."

### Getting started with connected tools

A **connected tool** is a small program, or a web service, that gives the AI more things it can
do: search a site's documentation, read your calendar, post to a blog. They're also called MCP
servers, after the Model Context Protocol they all speak. Claude and Codex use the same kind, so
a tool server that works with one works with the other, though each has to be set up in each.

**Where Claude's come from:**

- Claude Code's settings, which you add to with `claude mcp add` in a terminal.
- A project's `.mcp.json` file, shared with everyone who works in that folder.
- Claude Code plugins that include one.
- Connectors you add on claude.ai ([Settings, Connectors](https://claude.ai/customize/connectors)).
  These need no setup on your computer, and every Claude chat can use them once you've signed in.

**Where Codex's come from:**

- Codex's own settings, which you add to with `codex mcp add` in a terminal.
- Apps you've connected in ChatGPT.

The Chat Place can't add a tool for you yet. Add it in a terminal (PowerShell or Command Prompt
on Windows, Terminal on a Mac or Linux), then press **Refresh** (Alt+F) in Connected Tools.

**One to try.** MCP's "everything" test server is made for trying tools out: `get-sum` adds two
numbers and `echo` repeats what it's given. It signs in to nothing and holds none of your data.
It's for testing, though, not for keeping: one of its tools can download a web address it's
given, and another shows the environment it runs in, which can include your computer's
settings, so remove it when you've finished. It needs [Node.js](https://nodejs.org). The commands
below were checked against Claude Code 2.1.331 and Codex 0.172.

- **For Claude,** in the folder your chats are in:
  `claude mcp add everything -- npx -y @modelcontextprotocol/server-everything@2.4.0`

    That adds it for that folder only. To have it in every folder, add `--scope user` before
    `everything`. `claude mcp list` shows it, and `claude mcp remove everything` takes it out.
    Every chat in that folder has it from its next turn; open Connected Tools, or press Refresh
    there, to see it connect.

- **For Codex,** from any folder:
  `codex mcp add everything -- npx -y @modelcontextprotocol/server-everything@2.4.0`

    `codex mcp list` shows it, and `codex mcp remove everything` takes it out. A Codex chat starts
    with its tools off, so turn it on in a copy of the chat, as in "Use a tool in a Codex chat, step
    by step" below.

Then ask, for example: "Use the everything tool's get-sum tool to add 2 and 3." Only add tools you
trust: a tool is a program of its own, and can reach whatever its program or service can.

### Claude's connected tools

Claude can use tools from outside Claude Code: MCP servers from your Claude Code settings, the
project or plugins, and the connectors you've added on claude.ai. A connector that needs signing
in again is quietly left out until it is, so The Chat Place shows them.

### See a chat's connected tools

Select or load a Claude chat and choose **Tools, Connected Tools (MCP)** (Alt+T,
C). While Claude Code is asked, you're on the Close button (on a Mac, in the list), and if it
takes a moment you hear "Reading this chat's connected tools...". Then you're taken to the list, unless you've
moved. Each tool is one row, read
in full:

- "claude.ai Microsoft Learn: connected, claude.ai connector, 3 tools"
- "claude.ai Morningstar: needs sign-in, claude.ai connector"
- "github: failed: Connection closed, your settings"
- "notes (from the probe-tools plugin): off for this chat"

Where it comes from is one of: your settings, your settings for this folder, this project (its
`.mcp.json`), a plugin, a claude.ai connector, or your organization.
For a chat started here, **The Chat Place's session tools** are listed too: they're The Chat
Place's own (see "Session commands in Claude chats").
**Details** (Alt+D) says more about the row you're on, such as the names of its tools or why it
failed. Asking costs nothing: no message is sent. It does start the tools that are on, for as
long as the dialog is open; a tool turned off for the chat isn't started.

### Sign in, reconnect or turn one off

- **Sign In** (Alt+S) opens the sign-in page in your browser. For a claude.ai connector that's
  claude.ai, and once you've signed in, every chat's next turn can use it. A server with its own
  sign-in waits up to 15 minutes for your browser to come back to it, so keep Connected Tools
  open until you've finished; past that, you're told it expired and can press Sign In again.
  Then press **Refresh** (Alt+F), which stays on the same tool and says the result, for example
  "3 connected tools, 1 needs sign-in".
- **Refresh** also finds tools you've added or removed since the list was read, as it starts Claude
  Code again to ask. The one time it doesn't is while a server's own sign-in is still waiting for
  your browser, as starting again would lose the sign-in. Finish the sign-in and press Refresh
  twice, or close Connected Tools and open it again.
- **Reconnect** (Alt+R) tries a tool that failed again, and says how it's doing now.
- **Turn Off for This Chat** (Alt+O), or Delete in the list, keeps the tool out of this chat's
  turns from the next one; the row then says "off for this chat", and the button becomes
  **Turn On for This Chat**. Other chats, the desktop app and Claude Code's own settings are left alone.
  Only chats started here have this button; in a chat started elsewhere it isn't there, and
  Delete in the list says why. The Chat Place's session tools can't be turned off. While
  another tool's sign-in is still waiting for your browser, a tool can't be turned on, as that
  would lose the sign-in; a message says so.
- A message these buttons show is titled for what it answers, such as "Sign In: notion" or
  "Reconnect: github".
- **Turn Off for New Chats** (Alt+N), in a Claude chat, is for a tool you don't plan to use. Every
  new chat from then on has it off, and The Chat Place stops telling you Claude can't use it.
  Chats you already have, and Retry and Branch copies of them, keep their own setting. The row says "off for new chats", and the
  button becomes **Turn On for New Chats**. The desktop app, Claude Code's own settings and your
  claude.ai account are left alone.

### When a Claude turn starts

If a tool in the chat needs sign-in or failed to connect, The Chat Place says so when a turn
starts, for example "Claude can't use claude.ai Morningstar: it needs sign-in. To sign in, or
stop hearing this, use Tools, Connected Tools." It's on the status bar, and spoken at the Full
announcement level without cutting anything off. Each tool is mentioned once each time The Chat
Place runs, and a tool turned off for the chat or for new chats isn't mentioned.

### Use a tool in a Codex chat, step by step

This is The Chat Place's first support for Codex's tools, and work to make it easier is under way.

A Codex chat starts with its tools off, and The Chat Place can't add a tool to Codex. So using one
takes two things: adding it to Codex once, in a terminal, and then turning it on in a copy of your
chat.

1. **Add the tool to Codex.** In PowerShell, Command Prompt or Terminal, run Codex's own command
   for the tool you want. For example, MCP's "everything" test server, whose tools echo text and
   add numbers (it needs Node.js; see "Getting started with connected tools" for what else it does):
   `codex mcp add everything -- npx -y @modelcontextprotocol/server-everything@2.4.0`

    `codex mcp list` then shows it. You only do this once for each tool.
    `codex mcp remove everything` takes it out again.

2. **Open a Codex chat started in The Chat Place,** and choose **Tools, Connected Tools (MCP)**
   (Alt+T, C). The tool is listed as "off for this chat". If it isn't listed, press **Refresh**
   (Alt+F).
3. **Select it and press Copy with Tool On** (Alt+O), then answer Yes. A copy of the chat opens
   with the tool on, keeping the original's settings; the original chat is left as it was. It's a
   copy because Codex fixes a chat's tools when the chat is made.
4. **Ask in the copy.** For example: "Use the everything tool's get-sum tool to add 2 and 3."
   Connected Tools in the copy now says the tool is connected and how many tools it offers.

Codex decides whether to ask you before it uses a tool, from what the tool says about itself. It
uses one that says it only reads, such as get-sum, without asking. It asks first for one that says
it can change things or reach the internet: **Answer** (Ctrl+Shift+A) opens the question, and
**Send** lets that one call run.

Each new Codex chat starts with its tools off again, so a new chat needs its own tools copy.

### Codex's connected tools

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

Select or load a Codex chat started here, then choose **Tools, Connected Tools (MCP)**. It lists
the servers set up in Codex for the chat's folder, with how each is doing. **Details** (Alt+D)
says more about the selected one. The dialog's note starts by saying that a tool can't be turned
on or off in the chat itself.

- **Copy with Tool On** or **Copy with Tool Off** (Alt+O) asks, then makes a new copy of the chat
  with that tool on or off. The original chat keeps its tools, as Codex sets a chat's tools when
  the chat is made. The copy's tools are saved with it and checked before every turn; every
  other server, app and plugin stays off. Like any Codex copy, it keeps the original's permission
  mode, model, effort, Chat Options and Plan mode; only that one tool differs. The question
  before the copy says so, and when the copy opens you hear "Opened … (tools copy). It keeps the
  original's settings. The original chat is kept."
- **Delete** in the list makes no copy. It says which button to press instead, such as "In a
  Codex chat, a tool changes only in a new copy: press Copy with Tool On (Alt+O) to make one."
- A tool can reach websites, services and files outside the chat's folder, so turn on only tools
  you trust. The question before a copy with a tool on says so.
- The list also has the apps from ChatGPT you can use, and **The Chat Place's session tools**,
  which stay on while The Chat Place is running. An app is turned on in a copy the same way as a
  server.
- **Sign In** (Alt+S) asks first, in **Sign In to** and the tool's name. It opens on the Address
  box, whose one line says where the page is and gives its whole address, for example "Opens
  mcp.notion.com: https://...". If JAWS says "Contains text", press Home and then
  Insert+Up Arrow to hear the line. **Open in Browser** (Alt+O) opens the address. Finish in your browser and
  keep Connected Tools open to hear the result. **Decline** (Alt+D) or Escape opens nothing:
  you hear "Sign-in page was not opened." and are back on Sign In. It works with a
  server off and in chats started elsewhere, without making a chat or turning the tool on.
  Sign-in waits up to three minutes and needs a recent Codex. An app asks in **Connect** and the
  app's name, and opens its app page instead; declining says "App page was not opened."
  A server Codex starts on this computer, or one set up with a token, has nothing to sign in
  to, and Sign In says so. Some services, GitHub's among them, don't let Codex sign in for you:
  Sign In says to give Codex a token instead (`codex mcp add` with `--bearer-token-env-var`) or
  to follow the service's own instructions for Codex. When Codex gives no reason, Sign In says
  to run `codex mcp login` with the tool's name in a terminal, which shows Codex's own reason.
  **Reconnect** (Alt+R) tries a server again and lets an enabled tool use its new sign-in. If it
  can't, it says why and what to do next, such as checking the server with `codex mcp list` in
  a terminal. The Chat Place leaves your Codex settings alone.
- If a server the chat uses is later removed from Codex's settings, the chat can't send and says
  why. The server is first in this list, and **Copy with Tool Off** makes a copy without it. Or
  add it back to Codex's `config.toml`.
- When Codex asks permission to run a connected tool, **Answer** shows the tool's request and
  arguments. Long arguments show a preview and the number of characters not shown. Accept covers this call only. Whether a tool asks depends on Codex's configuration;
  enabling a tool does not guarantee that every call asks. Its file and service access can extend
  beyond the chat folder.
- When a connected tool asks for something, **Answer** (Ctrl+Shift+A) shows its form or the web
  page it wants opened, as for Claude. A request The Chat Place can't show at all is declined
  for you, with a notice.

For a Codex chat started elsewhere, the list shows the servers set up in Codex for its folder,
without how each is doing, and tools can't be changed for it here, so there's no Copy with Tool
On or Off button. Sign In still works for its configured servers; it leaves the chat's tools as
they are. Reconnect says there's nothing to reconnect there, since the chat's tools aren't
connected in The Chat Place.

## Organizing your chats

With many chats, these keep the list manageable.

### Choosing which chats are listed

**Filter Sessions** (Ctrl+Shift+V, or View, Show Sessions, Filter Sessions: Alt+V, H, F)
chooses what the list shows. Its dialog has one checked list for each kind of choice, in this
order:

- **AI** (Alt+A): Claude, Codex, GitHub Copilot, and any other AI whose chats are listed, such
  as Muse Code, whose chats are listed when it's installed as The Chat Place starts.
- **Session type** (Alt+T): Desktop app, Cowork, Chat Place and Terminal, plus any other kind a
  chat has, such as agent conversation, imported or kept chat.
- **Status** (Alt+S): Needs you, Working and Idle.
- **New reply** (Alt+P): With a new reply, Without a new reply.
- **Remote Control** (Alt+M): On Remote Control, Not on Remote Control.
- **Favorites** (Alt+F): Favorites, Not favorites.
- **Group** (Alt+G): Ungrouped, then each group, yours and the desktop app's.
- **Show** (Alt+W): Current chats (not archived or hidden), Archived and Hidden.

Each list is one Tab stop. Use the arrow keys to move through it and Space to check or clear an
item. After the lists, the **Count** box (Alt+C) says how many chats your choices show, such as
"Shows 3 of 369 chats.", or why there are none ("Shows 0 chats: nothing checked under AI.").
**Reset** (Alt+R) checks everything again except Archived and Hidden. **Enter** keeps your
choices, even from inside a list, and **Escape** leaves the filter as it was.

A chat is listed when it matches at least one checked item in every list. So checking Claude and
Codex under AI, and only Needs you under Status, lists the Claude and Codex chats that need you.
A filter can't mix them further, such as Claude chats that need you together with Codex chats
that are idle. To see Cowork chats with the other desktop app chats, check both Desktop app and
Cowork. For chats that need you or are working, check both under Status.

At first everything is checked except Archived and Hidden, so the list shows every chat that
isn't archived or hidden. **View, Show Sessions, Clear Filter** (Alt+V, H, C) goes back to that
from anywhere. Archived means the AI's own app archived the chat, such as in the desktop app's
sidebar; The Chat Place never changes that. Hidden means you hid it here (see "Renaming, hiding
and deleting"). Archived and hidden chats are listed only when checked under Show, in a group as
anywhere else, and their lines say "archived" or "hidden".

After OK you're in the session list on its first chat, and you hear what it shows, such as
"Showing Claude or Codex, needs you: 5 of 369 chats, 357 archived or hidden not shown." The
list's name stays "Session list". What it shows is its description (a hint, with VoiceOver),
such as "Codex, needs you, 3 of 369, 357 archived or hidden not shown". NVDA reads it after the
name. JAWS doesn't read a list's description, here or in Windows' own lists.
With the first filter, and some chats archived or hidden, it's "12 of 369, 357 archived or
hidden not shown", and when nothing is left out there's no description. Counts that change by
themselves, as chats come and go, change the description without being said. A saved filter
other than the first one is said once when The Chat Place starts, and opening a chat the filter
leaves out says what was added and what's shown now. Ctrl+F in the list narrows whatever the
filter shows, and the description adds "matching" and your words. Escape in the list clears
only the Ctrl+F text, not the filter.

The filter is remembered when you restart. A new AI, session type or group you haven't seen yet
starts checked, even if you cleared others. If you were showing one group by itself and delete
it, the filter goes back to every group, and the status bar says so once. A view chosen in an
older release, such as Needs You or one of your groups, becomes the matching filter the first
time you start this one.

Opening a chat the filter leaves out, from a link, a notification or the status bar's needs-you
button, widens the filter only as much as it takes and says so, such as "Including archived
chats, to show Fix the build."

**View, Sort Sessions** (Alt+V, O) chooses the order: by status, newest first, oldest first, by
title, or by folder. It's remembered too, and you stay on the same chat when it's still
listed.

### Choosing what each line says

**View, Session List Columns** (Alt+V, C) chooses which parts each chat's line reads, and in
what order. Move Status to the top, for example, and each line starts with "needs you", "working"
or "idle", so you can stop on the one you want before hearing its title.

The parts are called columns: Title, Favorite, Provider (Claude, Codex, Copilot or Muse Code), Charged to, Cost, Folder,
Status, New reply, Last activity, Kind (desktop app, Cowork, terminal, The Chat Place and the
others in "The kinds side by side"), Remote Control, Archived, Hidden and Groups, all read at
first. Started and Last message are read only once you add them. Charged to says how each of
The Chat Place's own chats is paid for: "Claude subscription", "Claude API credits", "ChatGPT
subscription", "OpenAI API credits" or "Copilot plan". It's the one place a chat's line says
it's on API credits. It's left out for chats started outside The Chat Place and for agent
conversations. Cost says what a chat on API credits has spent in all ("$1.42", or "an estimated
3 cents" for Codex), and is left out when it hasn't spent anything. Older saved choices gain
Favorite and Provider once, just after Title (or first if Title is hidden), Charged to once, just
after Provider, and Cost once, just after Charged to, without changing their other columns. If you
remove one afterward, it stays removed. A column with nothing to say for a chat, such as New reply
when there isn't one, is simply left out of that line.

**Last activity** ("active 5 minutes ago") is the last time the chat did anything, even in the
middle of a long turn, or while it's being run outside The Chat Place. How long the turn now
running has taken is in Turn Status (Ctrl+Shift+T). **Started** ("started 2 days ago") is when
the chat began.

**Last message** tells you where each conversation ended without loading it: the provider's
name ("Claude:" or "Codex:") or "You:" and the start of the last message either of you wrote, in
the words the open chat reads it in, on one line, cut at about 150 characters with "…". A link
reads as its words, a bare web address as its site, a heading or a list item ends with a full
stop ("What changed. The upload test…"), and a code block is said as what it is ("Code block,
Python, 3 lines"). Tool calls and their results don't count. To read the whole
message, press Enter to load the chat, then Enter on the message. A chat whose conversation is
missing or can't be read says nothing in this column. While a chat is working, the line you're
on keeps its last message until the status changes, so you don't hear the line again each time
the AI writes; the other lines change at once, and you hear the new message when you arrow back.

The dialog has two lists. **Available columns** (Alt+V in the dialog) are the ones not read;
**Shown columns** (Alt+S) are the ones read, in order. The buttons Add, Remove, Move Up, Move
Down, Move to Top, Move to Bottom and Reset to Default do what they say, and each tells you what
happened ("Status moved to top, 1 of 11"). The keys work too:

- **Enter** in Available columns adds the column to the end of the line.
- **Delete** in Shown columns removes one (on a Mac, Delete or Fn+Delete). At least one column
  is always shown.
- **Alt+Up** and **Alt+Down** in Shown columns move the column up or down; **Alt+Home** and
  **Alt+End** move it to the top or bottom. On a Mac these use Option.

You stay on the column you moved. The preview at the bottom reads the selected chat's line as
it will be. **OK** saves your choice and changes the list at once, still on the same chat;
**Escape** or Cancel leaves it as it was.

With Status first, every line starts with "needs you", "working" or "idle"; with Last message
first, it starts with the provider's name or "You". Either way, typing a letter in the list no
longer jumps to a title starting with it. **Ctrl+F** still finds a chat by its title or folder,
whichever columns you show.

### Choosing what each message says

**View, Message List Columns** (Alt+V, U) does the same for the messages list, with the same
dialog and keys. Its columns are **Favorite** (on a message you've made one), **Who** (You, the provider's name, or a tool), **Message**,
**Cost** (what a reply on API credits cost) and **Time** (when it was sent: "3:42 PM" today,
"Dec 2, 3:42 PM" before). All but Time are read at first; Time is read once you add it. Remove Who to hear only the messages, or move Cost to
the top to hear each reply's cost first. Message can be moved but not removed. In a Codex chat a
message's time is when its turn started, the only time Codex gives, so a prompt and its reply
show the same time. Your choice is remembered, and a subagent's conversation and Find (F3) read
messages the same way.

### Groups

A group collects related chats, such as everything for one project or everything you're
waiting to hear back on, so you can show just those.

- **Ctrl+G** (Session, Add to Group) puts the selected chat in a group, or in a new one.
- Session, Remove from Group takes it out.
- Session, Manage Groups lists your groups, with how many chats each has, to make, rename or
  delete them. Deleting a group never deletes its chats.

A chat can be in several groups, and its line in the list says which ("group Work"). To see
one group, check only it under Group in Filter Sessions (Ctrl+Shift+V). Ungrouped, in the same
list, is for the chats that aren't in any group yet.

The desktop app's own groups show here too: in Filter Sessions, in each chat's line, and in
Add to Group. They can only be changed in the desktop app. Choosing one of them in Add to Group
makes a Chat Place group of the same name, which is shown together with the desktop app's.

### Renaming, hiding and deleting

- **F2** renames the selected chat. A chat started here is renamed outright. Any other chat's new
  name shows only here, since its own files are never changed; clear the name to go back to its
  own.
- **Delete** hides a chat without changing it (on a Mac, Fn+Delete), and you hear how to bring
  it back. To see hidden chats, check Hidden under Show in Filter Sessions (Ctrl+Shift+V); then
  select one and choose Session, Bring Back Session.
- **Shift+Delete** deletes a Claude or Codex chat started here permanently, conversation and all,
  after you confirm (No is the default; on a Mac, Fn+Shift+Delete). Stop or finish its turn first.
  A Codex chat is deleted by Codex itself, along with any subagent chats it started, even if it's
  archived or its folder has gone. The Chat Place also deletes what it saved for the chat: its
  task list, its Allow for This Chat rules and its automatic review history. If Codex no longer
  has the chat (it was deleted already, say), it just leaves the list, and you hear that it was
  already gone. If Codex doesn't answer, the chat stays, and can't be sent to until you delete it
  again, which finishes the job. The Chat Place can only see a Codex chat working here, not in
  the Codex app or a terminal. Copilot chats and chats started elsewhere can
  only be hidden; delete those where they were started. A restored or kept chat can be deleted:
  that deletes only The Chat Place's copy. Favorite messages from a deleted chat are kept (see
  "Favorites").
- **Shift+Delete on an agent conversation's row** deletes the conversation, not its chats: they
  come back to the list with everything said in them. A chat that's in a conversation can't be
  deleted until the conversation is.

The chat's menu (the Applications key or Shift+F10 in the session list) has all of these, and
the other commands for the selected chat. In Express, the same menu key opens a shorter menu
with Favorite, Hide Session (Bring Back Session on a hidden row) and Delete Session Permanently for
supported chats.

## Announcements and notifications

When the open chat gets a reply, when one of the chats started here finishes a turn, or when
any listed chat stops working, it's announced through your screen reader (or a system voice
when no screen reader is running) and put on the status bar. **Ctrl+Shift+R** repeats the last
announcement; before there's been one, it says "No announcement to repeat yet."

**Settings** (Ctrl+Comma) chooses how much is said:

- **Full** reads the whole reply.
- **Summary** reads the chat's name and the reply's first sentence.
- **Silent** puts it on the status bar only.

Settings also chooses whether every listed chat is announced or just the open one, which speech
engine and rate to use, whether your own messages are read back when they're sent, and whether
you get notifications: see "Settings" below.

On Windows, **Automatic** speaks through JAWS or NVDA, whichever is running, in your screen
reader's own voice and rate. NVDA works without installing anything else. A system voice speaks
only when no screen reader is running, so you never hear a second voice over your screen reader.
If your screen reader is running but The Chat Place can't reach it, a Windows notification says
announcements aren't being spoken, the status bar gives the reason beside the announcement, and
Settings shows it in a Speech problem box after Speaking rate.

On Linux, **Automatic** speaks through Orca, in Orca's voice and rate. Orca 49 and later take
every announcement, whatever window you're in. Orca 48 and earlier take them while you're in The
Chat Place; while you're in another window, speech-dispatcher speaks them, the speech server
Orca uses too, which never talks over Orca. Another screen reader that accepts
Orca's messages, such as Linda, takes announcements whatever window you're in, in its own voice
and rate. With no such screen reader, Automatic is a speech-dispatcher voice, and Settings chooses
the voice and rate.

When you're in another window, The Chat Place can show a notification: when one of the chats
started here finishes a turn, fails or needs you, when the chat you have loaded finishes, or when
a desktop app chat starts needing you. Choosing the notification brings The Chat Place forward
with that chat loaded. Settings, Windows notifications (on a Mac and on Linux, Notifications) chooses every
finished turn (the default), only when a chat needs you, or off. While you're in The Chat Place,
the announcement is enough and no notification is shown.

## Settings

Press **Ctrl+Comma** (Tools, Settings; on a Mac, Command+Comma, in the app menu, The Chat Place).
Each setting applies to every chat, unless it says otherwise below. **OK** saves them and you
hear "Settings saved."; they count straight away unless it says otherwise. **Cancel** or Escape
leaves everything as it was, except Clear Recent Folders.

Settings is in seven tabs: Speech, Reading, Chats, Claude, API Credits, Updates and Codex. It opens on
the Speech tab, on Announcements.

- **Ctrl+Tab** and **Ctrl+Shift+Tab** go to the next or previous tab from anywhere in Settings,
  and so do **Ctrl+Page Down** and **Ctrl+Page Up**. **Ctrl+1** to **Ctrl+7** go straight to one.
- From a setting, each takes you to the new tab's first setting, as in a Windows property sheet.
  On Windows, from the tab itself, you stay on the tab, and Tab goes on into it.
- On a Mac, **Command+Shift+]** and **Command+Shift+[** (or Command+Page Down and Command+Page
  Up) change tab and leave you on its first setting.
- On Windows and Linux, each tab has an Alt key too: **Alt+S** Speech, **Alt+R** Reading,
  **Alt+H** Chats, **Alt+L** Claude, **Alt+A** API Credits, **Alt+U** Updates and **Alt+X** Codex. It works from
  any tab, as Ctrl+Tab does.
- The Alt key after a setting moves straight to it, on its own tab: go to the tab first. A
  letter can belong to one setting on one tab and another setting on another, and only the tab
  showing answers it. An Alt key for a setting on another tab does nothing.

### Settings: Speech tab

- **Announcements:** Full, Summary or Silent (see "Announcements and notifications"). Settings
  opens here.
- **Announce when any listed session finishes a turn, not just the open one** (Alt+W). On at
  first.
- **Read your own messages back when they're sent** (Alt+M). At Full, you hear the message; at
  Summary, its first sentence; at Silent, nothing. On at first.
- **Speech engine** (Alt+E): Automatic, the default, speaks through your screen reader when one
  is running, otherwise a system voice. You can also choose a screen reader (JAWS or NVDA on
  Windows, VoiceOver on a Mac, "Orca, or a compatible screen reader" on Linux) or one system
  voice. A compatible one accepts Orca's messages, as Linda does. With both JAWS and NVDA running, choosing one
  decides which is tried first.
- **Speaking rate** (Alt+T): Default, Slow, Normal, Fast or Fastest, for a system voice. A screen
  reader uses its own voice and rate, and the note beside the rate says so.
- **Speech problem** (Windows): shown only when the last announcement couldn't be spoken, saying
  why.
- **Windows notifications** (Alt+N; on a Mac and on Linux, **Notifications**): "When your sessions finish a
  turn, or any session needs you" (the default), "Only when a session needs you", or "Off".

### Settings: Reading tab

- **Open full messages as a formatted page** (Alt+P): Enter on a message opens the formatted
  page. Off, it opens the plain text box. On at first (off on Linux).
- **Read the whole message on each item in the messages list** (Alt+W): off, each item is
  only the message's first line. On at first.
- **Mark changed lines with** (Alt+M): how Changed Files starts each line of a change.
    - **Words**, the default: "Added: x", "Removed: x", "Unchanged: x".
    - **Short words:** "Add x", "Del x", "Same x".
    - **Diff symbols:** "+ x", "- x", and "= x" for a line that didn't change.
    - **Diff symbols with changed lines:** as Diff symbols, but a line and the line that
      replaced it read one after the other, "!- old" then "!+ new".

  Symbols are spoken only if your screen reader's punctuation level reads them, and you hear that
  when you move the choice onto one. Text you copy from Changed Files is marked the same way.
  "Reviewing changed files" has an example of each.

### Settings: Chats tab

- **Show Express at the top of the session list** (no access key; Tab to it): the same as
  View, Express (Alt+V, X). Off at first. See "You want several chats or agents working at once".
- **Chats Express shows at most** (no access key; on the same row, Tab to it next): 10 at first,
  1 to 50.
- **Recent folders New Session offers** (Alt+F): how many of your recent folders New Session's
  Folder list offers, 20 at first, up to 100; 0 offers none. It counts the next time New Session
  opens.
- **Clear Recent Folders** (Alt+E) asks first, with No as the default, and then clears the list
  at once: Cancel in Settings doesn't bring it back. A folder comes back when a chat works in it
  again.
- **Include GitHub Copilot CLI chats (preview; restart required)** (Alt+I): shown only once
  Copilot CLI is installed or has saved a session on your computer. Off at first. Restart for a
  change to count.
- **Include Muse Code chats (preview; restart required)** (Alt+Q): shown only once Muse Code is
  installed. Off at first. Restart for a change to count. Muse Code support is contributed and
  maintained by Doug Lawlor.
- **Use Git's OpenSSL connection in Muse Code chats (restart required)** (Alt+C):
  Windows only, shown once Muse Code is installed and its preview is on. On at first, as Git needs
  it in Muse Code's sandbox. Turn it off only if your organization's certificates are in Windows
  alone and you run Muse Code chats Unrestricted. Restart for a change to count. See
  Troubleshooting, Muse Code.
- **Let agent conversations hand replies across automatically** (Alt+G): off at first. With it
  on, each agent conversation can choose automatic hand-offs.
- **History retention and kept copies** (Alt+Y): how long each AI keeps chats, and what The Chat
  Place has kept. **Open Claude's retention settings** opens Claude's settings file in your editor.

### Settings: Claude tab

- **Turn on Remote Control for The Chat Place's sessions** (Alt+T): Claude chats started here
  only, and off at first. It counts from each chat's next turn. Session, Remote Control can set one
  chat on or off instead (see "Remote Control").
- **About Remote Control** (read-only; Tab to it from the check box): what turning it on means.
- **Claude chats kept open at once** (no access key; Tab to it): how many Claude chats can stay
  open waiting for a check Claude set, or online for Remote Control, 3 at first, up to 20; 0 keeps
  none open. Each one keeps its own copy of Claude Code running, about 250 MB of memory. A chat
  past the limit ends with its reply: you hear which checks won't run, and a Remote Control chat
  goes offline. A chat with a check Claude set takes the place of one that's only online, which
  goes offline. It counts for the next chat that asks. See "Replying" and "Remote Control".
- **Hours a Remote Control chat stays online** (no access key; on the same row, Tab to it next):
  how long a chat stays online after each turn, 3 at first, 0 to 24. 0 keeps none online after a
  turn. A change counts at once, for chats already online too. See "Remote Control".
- **Let Claude keep a task list** (Alt+K): Claude chats started here only, from your next
  message. On at first.
- **Let Claude use Chrome** (no access key; Tab to it): Claude in Chrome in Claude chats started here on your
  subscription, from each chat's next message. On at first if Claude Code has found the Claude in
  Chrome extension (see "You want Claude to use your browser").
- **Suggest what to send next after each reply** (no access key; Tab to it): suggested messages in
  Claude chats started here on your subscription, from each chat's next message. Off at first
  (see "Suggested messages").

### Settings: API Credits tab

- **On API credits, say each send by** (Alt+N): Say "Sent on API credits", or Play the API
  credits sound. Shown once Sounds has that sound; until then every send is said.
- **Ask before the first API-credit message in each chat** (Alt+B). On at first. See "You want
  to use API credits instead of your plan".
- **Give the cost of each API-credit reply** (Alt+V). On at first; the cost is said even when
  announcements are off, unless you turn this off.

### Settings: Updates tab

- **Check for updates when The Chat Place starts** (Alt+D). On at first. Off, The Chat Place
  checks only when you choose Help, Check for Updates (see "Updates").
- **Tell me when an update has been installed, with a link to what's new** (Alt+T). On at first.

### Settings: Codex tab

- **Include Codex chats (restart required)** is on when Codex is found. Restart The Chat Place
  after changing this setting. Turning it off keeps the chats and your choices.
- **Start new Codex chats read-only** (Alt+Y) starts New Session on Read-only. Off at first,
  so Codex can edit files in the folder you choose. You can change the choice in New Session.
- **Remember the model and effort for new Codex chats on my ChatGPT subscription** (Alt+M)
  starts New Session with your last choices there. Off at first. Turn it off to forget them.
  You can press Start with the remembered model and effort while the list loads or if it
  can't be read. Codex still checks that choice before creating the chat. If the new list
  leaves out that model, choose another before starting.
  Choosing Codex's default follows Codex when its default changes. Chats on API credits
  keep their own model choices.

These defaults leave existing chats and Continue Here alone.

## Usage and context

**Ctrl+Shift+U** (Tools, Usage and Context) opens a list to read with the arrow keys. Ctrl+C
copies the selected line, Copy All (Alt+A) copies every line, and Escape closes the list. The
status bar's context button opens it too. In Express it's for the chat you're on, without opening
it, and so are **Ctrl+Shift+T** (Turn Status), **Ctrl+Shift+A** (Answer) and **Ctrl+Period**
(Stop). Commands that need the chat's messages or its reply box, such as Find in Messages, say to
open it first.

- **In a Claude chat:** how full the chat's context is ("Context 62% full: 124,000 of 200,000
  tokens"), then each of your plan's usage limits on its own line. Once a Fable turn has run, that
  includes "Weekly Fable limit", from the latest Fable turn, since turns on other models don't
  report it. It's also said once, unasked,
  when the context passes 80%, or a limit passes 90%. In a Claude chat started here, once a turn
  has run since The Chat Place started, lines after the context say what fills it, as Claude Code
  reported at the end of that turn: "System prompt: 2,362 tokens", "Memory files: 1,279 tokens",
  "Skills: 9,056 tokens", "Messages: …", "Free space: …". Tools Claude loads only when it needs
  them say "(loaded when needed)". A line after those says how much of the chat's input came from
  the cache: "Cache: 95% of this chat's input was read from the cache, 5% written to it."
  "Understanding model costs" says what that means.
- **In a Codex chat:** your Codex account's limits: how much of each is used and left, and when
  it resets. They're shared by all your Codex chats, and anything Codex doesn't report says "not
  reported". A Codex chat started here also shows how many tokens its latest request used, and
  how full its context is when Codex reports it; the status bar shows that too. It says how much
  of the chat's input was read from the cache as well. Until Codex
  reports them, that line says "not reported on this connection yet". The Chat Place never fills
  them in with Claude's figures.
- **In a Copilot chat:** how full its context is, once Copilot has answered in it since The
  Chat Place started ("Context: not known until Copilot answers here" before that), how many
  premium requests the chat has used, from its log, and the account's chat-message,
  premium-request and completion allowances, and when each resets if Copilot says. The account
  report is shared across Copilot chats.
  To get it, The Chat Place runs Copilot CLI briefly in the background; that starts no chat and
  uses no request.
  If the CLI can't provide it, Usage and Context says so.
- **In an agent conversation:** each agent's context and each provider's limits.

In Codex chats started here, The Chat Place also warns you, without cutting off what's being
read:

- when the context reaches 80%, once until the next compaction;
- when an account limit reaches 80%, and again at 100%, once each until the limit resets. The
  limits are checked in the background after each turn ends.

## Exporting a chat

1. Select the chat in the session list, or load it. **Ctrl+E** (File, Export Session) exports
   the selected chat, or in the messages or the reply box, the loaded one.
2. A save dialog opens in your Documents folder, when there is one, with a file name made of the
   chat's title and today's date, such as "Fix the build 2026-10-26.md".
3. Choose the folder, and the format in **Save as type**: **Markdown**, **Web page** or
   **Plain text**. A file name ending in .md, .html or .txt chooses that format instead.
4. Press **Enter** (or Save). If the file is already there, you're asked whether to replace it.

You hear "Exporting", then where it was saved, such as "Exported Fix the build, 30 messages, to
Fix the build 2026-10-26.md in C:\Users\you\Documents". Each message is a heading with who wrote
it and when, then its text. Tool activity is included only when Show Tool Activity is on for
that chat.

### Exporting many chats

**File, Export Chats** (Alt+F, H) exports as many chats as you choose, each to its own file.

1. A list of the chats the session list shows opens (use Filter Sessions first to narrow it,
   or to include archived or hidden chats), newest first.
   None are chosen to begin with. Each chat starts with **Skip** or **Export**; **Space**
   switches the one you're on, and you hear how many are chosen. **Select All** (Alt+A) and
   **Select None** (Alt+N) do every chat.
2. Choose the **Format** (Alt+F): Markdown, Web page or Plain text.
3. Press **Enter** (Export). A folder dialog asks where to save them.

Each chat is saved as Export Session would save it, named after its title and the date. If a
name is already taken, the new file gets a number, such as "Fix the build 2026-10-31 (2).md":
nothing is ever replaced. Export Chats works in the background, and the status bar shows how far
it has got. To stop it, choose **Export Chats** again. When it's done, a message says how many
chats were exported and where, and lists any that couldn't be.

A backup (below) is the complete copy, for restoring on the same computer or another. Exported chats
are for reading, sharing or keeping as ordinary files.

## Backing up your chats

Your chats with Claude, Codex and Copilot are kept on the computer where you use them, not in your account.
Signing in on a new computer doesn't bring them back, and neither does reinstalling.
**File, Backup, Back Up Now** saves them in one file you can keep somewhere else.

**Backups are designed to stay out of your way.** Back Up Now, Check Backup and Restore from
Backup work in the background: once you've started one, nothing takes focus while it runs, and
you can go on using The Chat Place. To see how it's going, read the status bar: Back Up Now and
Restore from Backup show how far they've got, and Check Backup says it's checking. Press
**Ctrl+9** (or **F6** until you reach it), use **Left** and **Right** to move between its parts,
and **Escape** to go back, or use your screen reader's read-status-bar key. When a backup, check
or restore is finished, a message box tells you what happened. Scheduled backups don't show one,
since nobody may be there: you hear when they finish (unless announcements are set to silent),
and the status bar keeps the result.

1. Choose **File, Backup, Back Up Now**. A folder dialog opens, with when and where you last backed up.
2. Choose a folder, ideally on another drive, a USB stick or a cloud folder such as OneDrive.
   A backup on the same disk won't survive losing the computer, and the summary says so.
3. Press **Enter**. A box asks for a **passphrase** to encrypt the backup. Type one, then type
   it again, or leave it empty and press Enter for no encryption.
4. You hear "Backing up". It works in the background, and the status bar shows how far it has
   got. To stop it, choose **Back Up Now** again and answer Yes.
5. When it's done, a message says how many files it saved, how big the backup is and where it
   went, and whether anything couldn't be copied.

The backup is one zip file named after the computer and the time, such as
"TheChatPlace-backup-MyPC-2026-10-30-194301.zip". An earlier backup is never replaced.
It holds:

- **Claude:** every Claude Code conversation (from Claude Code, the desktop app's Code tab and
  The Chat Place), memory, CLAUDE.md, settings, skills, agents, commands, plans and file
  checkpoints, and the desktop app's list of Code and Cowork sessions.
- **Codex:** conversations, archived conversations, Codex's own databases of chat names and
  history (wherever `sqlite_home` or `CODEX_SQLITE_HOME` puts them), memories, rules, skills,
  settings, and the skills you share between agents in `~/.agents/skills`.
- **GitHub Copilot CLI:** each session's folder, settings, custom agents and skills. Its
  `config.json` is left out if it holds a sign-in token, as it can where there's no keychain.
- **The Chat Place:** which chats were started here, names, groups, hidden chats, agent
  conversations, speech settings and permissions.

It leaves out sign-ins (you sign in again on a new computer), caches, logs, and plugins you can
reinstall.

**Encrypt it if it's leaving your computer.** Conversations can include file contents, command
output and anything pasted into them. With a passphrase, everything in the backup is encrypted
(AES-256), the names of its files and folders too. The passphrase isn't kept anywhere:
**if you forget it, nobody can open the backup.** Without one, keep the backup somewhere private.

To open an encrypted backup by hand, use 7-Zip or WinZip (on a Mac, Keka): with the passphrase
you get `backup.zip`, an ordinary zip of the backup. Windows' own zip folders and the Mac's
Archive Utility can't open encrypted zips.

**Check Backup** (File, Backup) reads a backup back and compares every file with the list of what it
should hold, so you can trust a copy before you need it. An encrypted backup asks for its
passphrase, and asks again if it's wrong. It says whether the backup is good, where and when it
was made, and what's wrong if it isn't.

### Backing up by itself

**File, Backup, Backup Schedule** backs up every day or every week without asking.

1. Choose **File, Backup, Backup Schedule**. Focus starts on **Back up automatically**: choose Every day
   or Every week.
2. In **Folder for the backups**, type a folder or choose **Browse**. Another drive, a USB stick or
   a cloud folder is best. A folder inside one the backup copies is refused.
3. **Backups to keep** is how many of the backups made by that computer to keep in that folder (5 unless you
   change it). Older ones are deleted, but only after a new backup has been made and checked.
   Only that computer's backups are counted: scheduled ones, and unencrypted ones made by
   hand. Other computers' backups and anything else in the folder are never touched.
4. To encrypt them, check **Encrypt them with a passphrase kept on this computer** (Alt+E).
   When you save, you type a passphrase twice. **Change Passphrase** (Alt+P) changes it later;
   backups already made keep the passphrase they were made with.
5. Press **Enter** (Save). A folder on the same disk as your chats is allowed, but you're asked
   first, since it won't survive losing the computer. If a backup is due, one starts straight
   away.

Scheduled backups run while The Chat Place is open. One that came due while it was closed runs
a couple of minutes after it starts. Each runs in the background, with its progress in the
status bar, and you hear when it's finished. If one fails, for example because the USB stick
isn't plugged in, you hear why. A failure is said at most once a day, and it's tried again an
hour later or as soon as you save the schedule. A backup made by hand counts too: the next
scheduled one comes a day or a week after it. The box at the bottom of Backup Schedule shows
the last backup and the last failure. To stop one, choose **File, Backup, Back Up Now**.

**About the scheduled backups' passphrase.** Nobody is there to type it when a backup runs, so
it's kept where the system protects it: on Windows, tied to your Windows sign-in; on a Mac, in
your login keychain; on Linux, in your keyring through secret-tool (without secret-tool,
scheduled backups can't be encrypted). It's never in plain text in The Chat Place's files, or
in a backup. A
backup that leaves your computer needs the passphrase to open, but anyone signed in as you
here could make or open one. If you forget it, the backups can't be opened anywhere else.
Turning encryption off forgets the kept passphrase.

### Restoring from a backup

**File, Backup, Restore from Backup** brings the chats in a backup back into the session list, on the
same computer or a new one.

1. Choose **File, Backup, Restore from Backup**, then the backup's zip file.
2. It's checked first. An encrypted backup asks for its passphrase, and a damaged one is said
   and not used.
3. A list of the backup's chats opens, all chosen. The box at the top says how many it holds,
   for each AI, and which computer they came from. Each chat starts with **Restore** or
   **Skip**; **Space** switches the one you're on, and you hear how many are chosen.
   **Select All** (Alt+A) and **Select None** (Alt+N) do every chat.
4. Press **Enter** (Restore). The status bar shows how far it has got, and when it's done a
   message says how many were restored. They're in the session list.

Chats come back in the groups they were in on the computer they came from, and ones that were
hidden there are hidden here. A group with the same name is used, or made; your other groups
aren't changed. Favorite chats are favorites here, and favorite messages come back with the chats
they're in: Enter on one of those opens the restored, read-only chat, even if the original is here
too. Ones whose chat was gone, or couldn't be read, come back too. A chat that was restored here
before keeps the favorites it has now.

Restored chats are **read-only**. You can read them, find in them (Find in All Sessions too),
export them and list their changes, but not reply to them or continue them. Each row says
"imported chat", the Provider column says which AI it was with, and Filter Sessions lists it
under that AI. Session type has Imported for these chats. Properties says which computer it came from.

Restoring writes nothing to Claude's, Codex's or Copilot's folders: the chats are kept in The
Chat Place's own folder. Restoring the same backup again, or a newer one from the same computer,
updates chats instead of adding copies. The same chat from two computers shows twice.
**Delete Session Permanently** (Shift+Delete) on a restored chat deletes only The Chat Place's
copy of it.

Reading a backup's Codex chats needs the Codex app or command-line tool installed. Without it,
the other chats are restored and you're told the Codex ones couldn't be read. To stop a restore,
choose **File, Backup, Back Up Now**. Chats already restored stay, and restoring the backup again finishes
the rest.

**Claude deletes old conversations.** Claude Code removes conversations older than its
`cleanupPeriodDays` setting, 30 days unless you change it. Desktop app and Cowork sessions are
exempt in recent versions. Chats started in The Chat Place and in a terminal aren't. To keep
them longer, set a larger number in `~/.claude/settings.json`, such as
`"cleanupPeriodDays": 36500`. A backup keeps what was there when it was made.

### Chats Claude has deleted

The Chat Place keeps its own copy of every Claude chat it lists, and adds to it as the chat
grows. When Claude Code deletes a chat's transcript, the chat stays in the list as a
**kept chat (read-only)**: you can read, find and export it, but not reply to it or continue it. It
keeps the session type it had before, such as Terminal or Chat Place, in Filter Sessions. A chat
deleted before its first copy was made can't be recovered.

**Settings** (Ctrl+Comma) shows how long each AI keeps chats. **History retention and kept copies** (Alt+Y, on its Chats tab) is that
report, and the button after it opens Claude's settings file in your editor; The Chat Place
never changes it.

**Delete Session Permanently** (Shift+Delete) on a kept chat deletes The Chat Place's copy, and
on one of The Chat Place's own chats deletes its copy along with the transcript. To take a kept
chat out of the list without deleting it, hide it.

The copies are in `kept-history/claude` in The Chat Place's folder, aren't encrypted and never
expire. If Claude rewrites a transcript, the earlier copy is kept too. Back Up Now includes the
copies of chats whose transcript Claude has deleted, so a backup isn't twice the size of your
Claude history. The copies are on your computer's disk: keep a backup elsewhere for a lost
computer.


## More things you can do

- **Properties** (Alt+Enter, Session menu, or the context menu) lists what can be known about a
  chat or a message, one "Property: value" line each. In the session list it's the selected
  chat: its kind, folder, status, when it started and was last active, its model, how many
  messages, tool calls, links, code blocks and changed files it has, how full its context is, its
  groups, its IDs and its transcript file. In the messages it's the selected message: who it's
  from, when, where it is in the list, how many lines, words and characters, links and code blocks
  it has. Elsewhere it's the loaded chat. Ctrl+C copies the selected line, Copy All (Alt+A)
  copies every line, and Escape closes the list. On a Mac the key is Option+Return.
- **What AI Knows About You** (Ctrl+Shift+K) lists the files on this computer that shape an AI's
  work for you. Choose Claude or Codex in the Provider list (Alt+V). For Claude: your instructions
  (CLAUDE.md files), the memories it saved, your skills, subagents, commands and settings. For
  Codex: your instructions (AGENTS.md files), memories, skills, saved prompts and settings.
  Enter reads one, and Edit in Your Editor opens it in your own editor.

## Links to chats

These are for Claude chats. A link to a chat takes you straight to it, from anywhere you can
paste one: a note, an email, a message to another chat.

**Copying one.** In the session list, press **Ctrl+Shift+L** (or Session, Copy Session Link, or
Copy Session Link on the chat's menu). A list offers the links that apply, best first, and
Enter copies the first: a Markdown link, with the chat's title as its text, that opens the
chat in The Chat Place. Arrow down for the others:

- the same link without the Markdown, just the address;
- for a Claude desktop app chat, its Open in Claude link, which opens it in the desktop app;
- for a chat started here that's on Remote Control, its claude.ai address, for another
  computer or your phone.

What was copied is said, such as "Copied a Markdown link to Fix the build, to open it in The
Chat Place." Escape copies nothing. For a Codex or Copilot chat, Copy Session Link says it isn't
available yet. Like anything you copy in The Chat Place, the link is still on the clipboard
after The Chat Place closes (on Linux, only if your desktop runs a clipboard manager).

**Following one.** A link that starts `thechatplace://session/` opens The Chat Place, or brings
it forward if it's running, with that chat selected and its messages loaded, and you in the
messages, just as if you'd pressed Enter on it. If the list's filter or a search leaves it out,
the filter widens only as much as it takes and says so, such as "Including archived chats, to
show Fix the build."
A link in a message works too, from the message's formatted page. If a dialog is open, the link
waits until you close it.

A link only finds a chat, as Enter on it does. It never sends a message, runs a turn or changes a
conversation, so it's safe to follow one from anywhere. A link to a chat that's gone says "No
session with that link", and anything else that starts `thechatplace:` says "That link isn't one
The Chat Place knows."

**Where links work.** On Windows, the installed copy of The Chat Place sets up
`thechatplace://` links for your Windows account when it's installed and each time it starts,
and uninstalling it removes them. The portable copy doesn't, so links open the installed copy
if you have one. On a Mac, links work once The Chat Place is in Applications. On Linux, the
AppImage sets up links when it starts; if you move the AppImage, start it once from its new
place. A link copied on
one computer opens the chat only on that computer.

## Remote Control

Remote Control is for Claude chats started here. It lets you keep an eye on one when you're away
from your computer, on claude.ai or in the Claude app on your phone. Turn it on with Session, Remote
Control, or from the chat's menu. Its line in the session list then says "Remote Control", and
Session, Remote Control copies the chat's claude.ai address. On claude.ai and in the Claude app,
the chat's name ends in "(The Chat Place)", such as "PR 118 (The Chat Place)", so you can tell it
from a Claude desktop app chat there. Its title here doesn't change. A chat that was already on
Remote Control before 0.6.7 keeps the name it had there: claude.ai names a chat the first time it
goes on Remote Control.

**What you can do today:**

- While Claude is working on a message you sent from The Chat Place, open the chat on
  claude.ai or your phone to follow what it's doing.
- Answer Claude there. If it asks a question or wants permission, you can answer on your phone
  instead of at your computer, and it can ask again later in the same answer, as often as it
  needs. Whichever place you answer first counts, and the other one stops waiting.
- Type to Claude there while it's working.
- Start a new message from your phone or claude.ai after Claude has answered. The chat stays
  online for 3 hours after each turn. Claude answers your message here, and The Chat Place
  announces the reply: "PR 118 replied over Remote Control." The chat's line in the session list
  says until when it's online ("Remote Control, online until 9:30 PM"), and so do Turn Status
  (Ctrl+Shift+T) and Properties (Alt+Enter). Each turn starts the 3 hours again.

**When it goes offline:**

- When its time is up. Settings, "Hours a Remote Control chat stays online", sets how long
  (0 to 24 hours; 0 keeps none online after a turn).
- When you turn Remote Control off for it, in Session, Remote Control or in Settings.
- When you press Stop on it, quit The Chat Place, or install an update. Stop says the chat's
  title and "is offline now."; Remote Control stays on for its next turn. Being online doesn't
  hold up quitting; nothing asks first.
- When the computer sleeps or The Chat Place isn't open. Keep both going while you're away.
- When too many chats are kept open already. Settings, "Claude chats kept open at once", sets
  how many (3 at first). A chat over the limit goes offline after its turn, as before. A chat
  with a check Claude set takes the place of one that's only online, which goes offline.

Once it's offline, the chat shows as offline on claude.ai until you send your next message from
The Chat Place. Anything Claude started in it, such as a server, ends when it goes offline.

**What you can't do yet:**

- See the chat from another computer's copy of The Chat Place. The chat lives on the
  computer that started it; claude.ai is how you reach it from elsewhere.
- Read a chat on another computer from here. Use claude.ai, the Claude app on your
  phone or the Claude desktop app (see "Claude chats that aren't listed").

**Good to know:** turning Remote Control on copies the conversation to claude.ai, and it stays
there even if you turn Remote Control off or delete the chat here (you can archive it on
claude.ai). While the chat is online, anyone signed in to your Claude account can type into it.
A message from there is checked as one you send here is, and it never runs on an API key. It
never goes on usage credits either: if your plan's allowance has run out, The Chat Place ends that
turn and says why, since there's nobody here to say yes.
Settings can turn Remote Control on for all Claude chats started here; then a chat's line
says so once it has connected.

For a Claude desktop app chat, Session, Remote Control offers to open it in the desktop app, where
you turn Remote Control on, or to continue it here as a copy with Remote Control on. Codex and
Copilot chats don't have Remote Control.

## Messages from other chats

Claude can send a message to another Claude Code chat, on this computer or another one, when you
ask in your own words: "send the chat called Mac Hub a message asking what it's working on", for
example. To reach a chat on another computer, both chats need Remote Control on (Session,
Remote Control), and the other computer has to be awake.

- **A message from another chat shows as "From"** and that chat's name, not as something you
  typed.
- **A message to a chat that's online starts a turn.** A chat started here stays online after
  its turn with Remote Control on, for 3 hours at first, unless too many chats are kept open
  (see Remote Control, above). A message another chat sends it then reaches it and starts a
  turn. So does one sent to a chat that's waiting for a check Claude set, with or without
  Remote Control. You hear the chat's title, "message from", the other chat's name, then the
  message, whether or not that chat is open. Claude's reply is announced like any other reply.
- **A message that arrives while Claude is working** joins that turn. It shows as "From" when
  Claude takes it in, and it's announced only if that chat is open.
- **A message may not reach a chat that's offline.** A chat started here is running while
  Claude is working in it, while it's online, and while it waits for a check. For the answer to
  a message your chat sent to get back, your chat has to be online too. If it has gone offline,
  the answer doesn't arrive here. The chat that was asked may say it couldn't reply, or may
  leave its answer for your chat's claude.ai session. A chat in the Claude desktop app or a
  terminal keeps running between turns instead.
- **Other chats find yours by its name.** A chat started here keeps the same name every turn,
  so rename it (F2) to something easy to ask for. On Remote Control its name has
  "(The Chat Place)" after its title, and it keeps the name it first had there.
- **A message from another chat isn't you.** Claude treats it as information, not as your
  say-so, so it still asks you before anything that needs your permission.

## Updates

The app (installed, or the Windows portable zip) checks for a new version shortly after it starts, and says so only if there is
one. **Help, Check for Updates** asks right away and offers to install it (No is the default). It
won't install while any provider is working in one of its chats, and it warns you about a reply
you haven't sent. Updating never touches your chats or settings.

The Help menu's update item always says which version you're running, such as
**Check for Updates (running 0.1.4)**. When a newer version has been found, it says so instead,
such as **Update to 0.1.5 Available**, and choosing it offers the update. Alt+H, U reaches it
either way. The status bar's update button does the same.

**The Windows portable zip** updates itself in the folder you unzipped it into. That folder must
be its own: an update closes every program running from anywhere in it, so in a folder shared
with other portable apps (NVDA portable, say) it would close them too. If the folder holds
anything else, or it can't change the folder (a read-only drive, say, or one in Program Files),
Check for Updates says so instead of offering the update: unzip it into a new, empty folder in
your user folder, such as `C:\Users\you\Apps\TheChatPlace`. If the folder changes after the
update is downloaded, you hear why it can't be installed, and nothing restarts. A test build (Help, About names its build, such as "build bld05") never updates
itself from the zip, and Check for Updates says it's a test build.

**Stay on the version you have.** In Settings (Ctrl+Comma), clear
**Check for updates when The Chat Place starts** (Alt+D). The Chat Place then doesn't look for new versions or offer you one,
so it stays on this version until you decide. Nothing is ever downloaded or installed on its own:
an update is downloaded only after you say Yes to it. (One you said Yes to that couldn't be
installed right away is installed the next time The Chat Place starts.) To update later, choose
Help, Check for Updates, which still works with the setting off. The setting is on to start.

**Going back to an older version.** If this version doesn't work for you, clear
**Check for updates when The Chat Place starts** here first. Then uninstall The Chat Place (see
"Uninstalling") and install 0.4.1 from the
[releases page](https://github.com/TheIdeaPlace/AIChat/releases). 0.4.1 reads the same setting,
so it won't offer this version again. (If you clear it only in 0.4.1, you may hear about this
version once, at 0.4.1's first start.) Uninstalling leaves your chats, groups and settings in the data folder. 0.4.1 uses them and
keeps what it doesn't know about, such as your sounds and each chat's options, so they're all
still there if you update again later. Use 0.4.1 rather than an earlier version, which would lose them.
This version does the same if you go back to it from a later one.

The first time The Chat Place starts after an update, **The Chat Place Update Installed** says
which version you now have. **See what's new** (Alt+W) opens that version's release notes in your
browser; **Close** or Escape goes back to the app. The portable zip says it only after it updated
itself, not when you unzip a different version. To stop it appearing, clear "Tell me when an
update has been installed, with a link to what's new" in Settings (Ctrl+Comma).

## Uninstalling

Quit The Chat Place first.

**Windows, installed copy:** open Settings, Apps, Installed apps (on Windows 10, Apps &
features), choose The Chat Place, then Uninstall. That removes the program, in `%LOCALAPPDATA%\TheChatPlace`, and its Start menu entry,
and takes away the `thechatplace://` links it set up for your Windows account (see "Links to
chats").

**Windows, portable copy:** delete the folder you unzipped it into. The portable copy never sets
up links, so there's nothing else to undo.

**Mac:** drag The Chat Place from Applications (or wherever you keep it) to the Trash. Its
`thechatplace://` links are declared inside the app itself.

**Linux:** delete the AppImage, and the desktop menu entry it made,
`~/.local/share/applications/thechatplace.desktop`, which also holds its `thechatplace://` links.

**What's left behind.** Uninstalling keeps your settings and records, in case you install The
Chat Place again. To remove them too, delete these folders, the main things it leaves:

- The Chat Place's own folder: `%APPDATA%\TheChatPlace` on Windows,
  `~/Library/Application Support/TheChatPlace` on a Mac, `~/.config/TheChatPlace` on Linux. It holds its records of the chats started
  here, your settings, groups, names, hidden chats, saved prompts, pasted pictures, agent
  conversations, remembered approvals, kept and restored copies of your chats, and its logs.
- On Windows, the formatted page's WebView2 profile, `%LOCALAPPDATA%\TheChatPlace WebView2`.
- Its speech folder: `%TEMP%\thechatplace-speak` on Windows, `$TMPDIR/thechatplace-speak` on a
  Mac, `$XDG_RUNTIME_DIR/thechatplace-speak` on Linux (emptied when you log out; without a
  runtime folder, `/tmp/thechatplace-speak-` and your user number). On Windows and the Mac its
  speech scripts also keep small logs in `claude-speak` (and, on Windows, `claude-speak-nvda`) in
  the same temporary folder. ClaudeSpeak uses those folders too, so keep them if you use
  ClaudeSpeak. On Linux the speech script's log is in the speech folder itself.

**What it never removes**, because none of it belongs to The Chat Place:

- Your Claude, Codex and GitHub Copilot CLI chats and settings, including the conversations of
  chats you started here. Claude Code keeps them in the `.claude` folder in your home folder,
  Codex in `.codex`, and Copilot CLI in `.copilot`. Claude Code, Codex and Copilot CLI themselves
  stay installed, and so does the Claude desktop app.
- Backups and exports you saved, repositories cloned with From GitHub, and worktrees made with A new
  worktree (in the repository's `.claude/worktrees` folder). Delete them yourself if you no longer
  want them.

## Troubleshooting

Problems are grouped under the headings below. Each starts with what you notice, then says what
causes it and what to do.

### Chats and the list

**I don't see a chat I expected.** The session list's description says what the filter shows
and what it leaves out, such as "Codex, 3 of 369, 357 archived or hidden not shown".
View, Show Sessions, Clear Filter (Alt+V, H, C) shows every chat that isn't archived or hidden;
for those, check Archived or Hidden under Show in Filter Sessions (Ctrl+Shift+V). A Find (Ctrl+F)
also narrows the list; Escape in the list clears it. F5 refreshes the list at once. Some Claude chats
are never listed, even if the desktop app or your phone shows them, such as ordinary Claude chats
and sessions running in the cloud or on another computer: see "Claude chats that aren't listed".

**An old chat's messages are gone.** Claude Code deletes old conversations after a while (its
`cleanupPeriodDays` setting), but The Chat Place keeps a copy of each Claude chat it lists (see
"Chats Claude has deleted"). Only a chat deleted before its first copy was made has lost its
messages: it can still be listed, and the messages list says its conversation is no longer there.

### Sending and replies

**I can't reply to a chat.** Chats started elsewhere are read-only here. Reply in the app or
terminal they were started in, or use Continue Here (Ctrl+Shift+N) when it's offered. Ctrl+O
opens a Claude desktop app chat in the desktop app; there's no such command for Codex.

**The AI is waiting and nothing is happening.** It may need you: press Ctrl+Shift+A.
Ctrl+Shift+T says what the turn is doing.

**A turn stopped with a usage limit.** The announcement says when the limit resets.
Ctrl+Shift+U shows which limits are used, and how much of each.

### Speech and announcements

**I don't hear announcements.** Check Settings (Ctrl+Comma) first: Silent puts announcements on
the status bar only, and Settings also chooses whether every listed chat is announced or just
the open one. Ctrl+Shift+R repeats the last announcement. On Windows, if your screen reader is
running but The Chat Place can't reach it, the status bar gives the reason beside the
announcement, a notification says announcements aren't being spoken (unless notifications are
off in Settings), and Settings shows the reason in a Speech problem box after Speaking rate.

Everything spoken is also written to `speech.log` (nothing is written while Silent is chosen),
in `%TEMP%\thechatplace-speak` on Windows, `$TMPDIR/thechatplace-speak` on a Mac and
`$XDG_RUNTIME_DIR/thechatplace-speak` on Linux: one line
each, with the time, the speech engine and the opening words. A line means the text was handed
to the speech engine, not that it was heard. On Windows, with a screen reader setting, a `route:`
line usually follows, saying which screen reader or voice spoke it, or why a running screen
reader didn't.

**A reply is spoken twice.** If you've installed ClaudeSpeak, its hook also speaks The Chat
Place's turns.

### Claude Code

**Claude Code can't be found, or is "an older npm install".** The Chat Place uses only the
native `claude` program. An old npm install of Claude Code runs as a script, and isn't used.
Install Claude Code with its native installer (see Before you start), or choose Tools, Sign In,
Claude Code, which offers to install it.

**I'm not sure Claude Code is signed in.** Choose Tools, Sign In, Claude Code. It says whether
Claude Code is signed in, and offers to sign you in if not. If it says Claude Code is too old to
say, run `claude update` in a terminal, then try again.

**A turn says Claude Code is too old for The Chat Place.** Claude Code doesn't know an option
The Chat Place uses. Run `claude update` in a terminal, then send again.

**A turn stopped because Claude Code would have used Fable.** Claude Code was about to answer
with Fable, which the chat didn't choose: its default model, or a fallback from the model you
chose. Some plans bill Fable to usage credits, so The Chat Place stops the turn, usually before
your message is sent, and puts your message back in the message box. Choose another model with
Chat, Chat Settings, Change Model, then send again. To use Fable on purpose, choose it with
Change Model; it's offered on Max and Ultra plans.

**Fable and usage credits.** Max and Ultra plans include a weekly Fable allowance. Past it,
Fable stops working, or, if usage credits are turned on for your account, Claude Code charges
Fable turns to them without asking. So The Chat Place stops a Fable turn as soon as Claude Code
says it's being charged to usage credits, and says so. The request that went past the allowance,
and any already under way, may be charged.

From then on, each time you send to a chat on Fable (Send, Steer, Ask Aside, or a new
chat's first message), it asks **Use usage credits?**:
- **Use Usage Credits** sends it on usage credits, for that one turn.
- **Change Model** opens Change Model for that chat.
- **Cancel** (the default, and Escape) sends nothing; your message stays in the message box.

It asks every time and never remembers your answer. A queued message, or an agent
conversation's message, isn't sent on usage credits: it comes back with the reason.

A chat on Fable isn't sent at all while Claude Code isn't signed in to a plan that includes
Fable: on Pro, Team or Enterprise, or before The Chat Place has checked your plan. Choose another
model with Change Model, or check the sign-in with Tools, Sign In, Claude Code.

**Claude doesn't use one of my connectors or MCP servers.** Choose Tools, Connected Tools (MCP)
with the chat selected. A tool that needs sign-in has Sign In; one that failed has Reconnect and
says why in Details; one turned off for the chat has Turn On for This Chat. A tool that isn't
listed isn't set up for that folder: add it in Claude Code or on claude.ai.

**A turn stopped because Claude would have used an API key.** Claude Code was set up to use an
API key instead of your subscription sign-in, so The Chat Place stopped the turn before anything
was sent. Remove that key from the environment or settings that set it, then try again.

### Codex

**Codex chats don't appear.** They're listed once The Chat Place finds a native Codex CLI: the
Codex app's copy, the copy in the ChatGPT app on a Mac, or a Codex CLI you installed. In
Settings (Ctrl+Comma), check **Include Codex chats (restart required)** (on its Codex tab, Alt+X), save and
restart. If Codex isn't found, that tab says to install the Codex app or CLI, then restart.
Existing chats are listed even when Codex isn't signed in; only starting chats, sending and
usage need the sign-in for subscription chats. API-credit chats use their separate OpenAI key.

**I'm not sure Codex is signed in.** Choose Tools, Sign In, Codex. It says whether Codex is signed
in to ChatGPT and, if it isn't or uses another kind of credential, offers to open `codex login`
in its own window. This checks subscription chats. For API-credit chats, use Tools, API Keys,
Codex (OpenAI), Test Key.

**A Codex chat is read-only and can't edit its folder.** On Windows, Codex can edit a folder only
after its Windows sandbox is set up: choose Set up Agent sandbox in the Codex app, or add
`[windows]` and `sandbox = "unelevated"` to `~/.codex/config.toml` (see Setting up the Windows
sandbox). Codex also reports read-only when your Codex settings allow only read-only, such as
requirements an administrator set. Nothing is sent; choose read-only, or set up the sandbox and
try again.

**A Codex chat says its connection was interrupted.** Press Stop (Ctrl+Period). The Chat Place
checks Codex's saved turn and, once it has ended, reconnects and says so. No message is resent.
If Codex hasn't confirmed that the turn stopped, press Stop again later. Selecting the chat
again doesn't reconnect it.

### GitHub Copilot CLI

**Copilot chats aren't listed, or Copilot isn't offered in New Session.** Turn on
**Include GitHub Copilot CLI chats (preview; restart required)** in Settings (Alt+I, on its Chats tab), save and
restart. The option appears only once Copilot CLI is installed or has saved a session on this
computer. If the option is on and Copilot still isn't offered in New Session, The Chat Place
hasn't found a native Copilot CLI: install it as below. New Session checks again each time.

**Starting a Copilot chat says to install GitHub Copilot CLI.** The Chat Place uses only the
native Copilot CLI: on Windows from winget (`winget install GitHub.Copilot`), on a Mac from
Homebrew (`brew install copilot-cli`), or on a Mac or Linux from GitHub's install script
(`curl -fsSL https://gh.io/copilot-install | bash`). A copy installed with
npm (`npm install -g @github/copilot`) is never used. Install the native one, then restart.

**Copilot CLI in a terminal says the requested model is not supported.** This is in Copilot
CLI itself, not The Chat Place. An old npm copy of Copilot CLI can come first on your PATH, so
typing `copilot` in a terminal runs it instead of the native one.
An old copy's default model may be one GitHub no longer accepts, so every request fails with
"The requested model is not supported" or "Failed to get response from the AI model". Remove
it with `npm uninstall -g @github/copilot`, then open a new terminal: `copilot --version` should
report the newer version. The Chat Place's own Copilot chats never use the npm copy.

**Copilot isn't signed in.** A Copilot chat says so when you start or open one, or send to it.
The message it refused isn't sent again, and messages still waiting come back to the message
box unsent. Choose Tools, Sign In, Copilot. It
says which account Copilot CLI is signed in to and, if it isn't, offers to open `copilot login`
in its own window; sign in to a GitHub account that has Copilot. Chats started here use that
sign-in: The Chat Place starts Copilot without token variables such as `GH_TOKEN`,
`GITHUB_TOKEN` and `COPILOT_GITHUB_TOKEN`, so a token set for the terminal isn't used.

**A Copilot chat says this version of Copilot CLI isn't supported.** Your Copilot CLI doesn't
work the way The Chat Place expects. Update Copilot CLI, then try again; if it still says so,
report it (see Reporting a problem).

**The Chat Place won't send to a Copilot chat.** The message says why. If it couldn't confirm an
answer was billed to GitHub Copilot, open the chat again, or restart The Chat Place if it has
stopped sending to Copilot altogether. The other reasons (a folder's Copilot hooks, a chat used
in Copilot CLI since you opened it, a message starting with `/`) are in Starting a Copilot chat.

### Muse Code

**A Muse Code command fails with "Access is denied", such as when it runs Python.** On Windows,
Muse's sandbox runs the commands you allow as a separate Windows account of its own, not as you.
A command that is an app shortcut installed for your account only can't start for that account.
The Python install manager's `python` is one: it's in `C:\Program Files\WindowsApps`, so Muse
reports that the sandbox denied launching Python. Python itself is reachable: make a virtual
environment in the chat's folder, in a terminal of your own (`py -m venv .venv`, then install
the project's packages with `.venv\Scripts\python -m pip install`), and ask Muse to run
`.venv\Scripts\python` instead of `python`. Putting that in the project's instructions for
agents saves asking again.

**Git in a Muse Code chat says the folder has "dubious ownership".** It's the same separate
account: the folder belongs to you, and Git trusts another account's folder only if told to.
In a terminal run as administrator, run
`git config --system --add safe.directory C:/path/to/folder`, with the chat's folder written
with forward slashes.

**Git in a Muse Code chat can't reach GitHub.** The separate account has no Windows profile, so
Git's usual Windows connection fails there before it reaches the site. Muse Code chats started in
The Chat Place use Git's other connection (OpenSSL), which works there, so `git clone`, `pull`
and `push` over HTTPS reach GitHub and other sites. A chat started in Muse Code itself doesn't
get this. It's **Use Git's OpenSSL connection in Muse Code chats** in Tools, Settings (Alt+C),
on unless you turn it off. If it's off, turn it on and restart.

**Git in a Muse Code chat says a site's certificate isn't trusted.** OpenSSL doesn't use the
Windows certificate store. If your organization's certificates are only there, and you run the
chat Unrestricted (outside Muse Code's sandbox), turn off
**Use Git's OpenSSL connection in Muse Code chats** in Tools, Settings (Alt+C), then restart. Git then uses its own choice again. In the
sandbox it can't, so with it off, Git in sandboxed chats can't reach any site over HTTPS.

**`git` or `gh` in a Muse Code chat isn't signed in to GitHub.** The separate account can't see
your Windows Credential Manager, where `gh` and Git Credential Manager keep your GitHub sign-in,
and The Chat Place doesn't pass your sign-in on: any command in any Muse Code chat could read
it, not only Git. To use GitHub from a sandboxed chat, set a `GH_TOKEN` of your own before you
start The Chat Place, ideally a fine-grained token limited to the repositories you want. It
reaches the chats as any variable does, and the AI in them can read it. A chat on Unrestricted
runs outside the sandbox and can use your own sign-in.

### Reporting a problem

**Something else.** Help, Report a Bug asks what happened and shows exactly what the report
includes before it goes anywhere: version numbers and settings, whether Claude, Codex and Copilot
are turned on and signed in, on Windows whether Muse Code chats use Git's OpenSSL connection,
their recent errors and how long ago they happened, and how many
chats of each it lists. Never your chats' titles, folders or messages, or your account. It checks
each sign-in first, which takes a moment. Open on GitHub files it, with your GitHub account; Copy
Report copies it, to email to support@theideaplace.net.

## Good to know

- Reading a chat never changes it, and The Chat Place never writes to the desktop app's files.
  Each provider keeps its own conversations: when you send a message, the provider saves it as
  usual.
- The Chat Place keeps its own settings and records on Windows in `%APPDATA%\TheChatPlace`, on a
  Mac in `~/Library/Application Support/TheChatPlace`, and on Linux in `~/.config/TheChatPlace`.
- It also writes a few things of its own elsewhere:
    - its speech files and `speech.log`, in `%TEMP%\thechatplace-speak` on Windows,
      `$TMPDIR/thechatplace-speak` on a Mac and `$XDG_RUNTIME_DIR/thechatplace-speak` on Linux;
    - on Windows, the formatted page's WebView2 profile, in
      `%LOCALAPPDATA%\TheChatPlace WebView2`;
    - on Windows, the installed copy sets up `thechatplace://` links for your Windows account
      each time it starts (see "Links to chats").
- Otherwise it writes only when you ask it to, apart from the desktop entry a Linux AppImage adds
  at its first start: an export goes where you save it, From GitHub
  clones into your GitHub folder, A new worktree is made in the repository's `.claude\worktrees`
  folder, and Shift+Delete deletes a Claude chat's conversation file, or asks Codex to delete a
  Codex chat (Codex removes its own files).
- Copilot CLI keeps its chats in `%USERPROFILE%\.copilot\session-state` (on a Mac or Linux,
  `~/.copilot/session-state`), or under `COPILOT_HOME` if you've set it. The Chat Place only
  reads them.
- The desktop app's file formats aren't documented, so a desktop app update could change what The
  Chat Place can read.

## Glossary

- **Agent:** used in three ways. In Chat Options, **Run as agent** chooses a Claude Code agent file
  for the chat to run as, with its own instructions and tools. An **agent conversation** is chats talking to each
  other (below). A **subagent** is a helper the AI starts for part of its work (below).
- **Agent conversation:** two or three chats started here that pass their replies to each other,
  with you in the conversation.
- **Ask Aside:** a quick question about a chat (Ctrl+Shift+Y) that isn't added to it.
- **Auto approvals:** requests decided for you in a Codex chat started here, by automatic review
  or by Allow for This Chat ("You allowed it for this chat"). Lists, Auto Approvals lists them;
  requests you answered yourself aren't among them.
- **Chat:** one conversation with an AI. Many of the app's labels call it a session. The Session
  menu acts on the chat selected in the list, and the Chat menu on the chat you've loaded.
- **Chat Settings:** the Chat menu's submenu (Alt+C, N) for the loaded chat's model, effort,
  permission mode, Chat Permissions and Chat Options.
- **Chat started here:** a chat you started in The Chat Place, with New Session, Continue Here or
  an agent conversation. Only these can be replied to here. Its Kind is "Chat Place session".
- **Compaction:** replacing the earlier part of a conversation with a summary, to make room in
  the context.
- **Connected tool (MCP):** a server or connector that gives the AI more tools, such as searching
  a service or reading your notes. MCP (Model Context Protocol) is the standard they use. Tools,
  Connected Tools (MCP) lists a chat's.
- **Context:** the part of a conversation the AI has in front of it as it works. It has a limit.
- **Kind:** where a chat was started, such as the desktop app, a terminal or The Chat Place.
- **Needs you:** the chat is waiting for your answer to a permission, a question or a plan, or a
  turn that went wrong.
- **Provider:** which AI a chat uses: Claude, Codex or GitHub Copilot CLI.
- **Queued message:** a message you sent while the AI was working, waiting to go when the turn
  ends.
- **Read-only:** a chat you can read here but reply to only where it was started, or, for a restored
  or kept chat, nowhere. (Codex's **Read-only** permission mode is something else: the chat can be
  replied to, but asks before changing files.)
- **Retry from Here and Branch from Here:** two ways to start a new chat from an earlier point,
  keeping the original. Retry from Here starts just before one of your messages, with it ready to
  change and send, and in a Claude chat can put files back too (Put Files Back); Branch from Here
  includes the message you chose.
- **Sound scheme:** a set of sounds for every event, such as Glass, Soft bell or Wood, or one of
  your own (Tools, Sounds).
- **Status unavailable:** The Chat Place can't check what a chat is doing right now.
- **Subagent:** a helper Claude or Codex starts for part of its work, in a conversation of its
  own. Tools, Subagents lists them.
- **Tool activity:** what the AI does between messages: the commands it runs, the files it reads
  and changes, and what came back. Show Tool Activity (Ctrl+T) shows it.
- **Turn:** one message you send, and all the work the AI does to answer it. A change to a chat's
  model, effort, permission mode or options applies "from its next turn": the next time you send,
  not part way through the turn running now, unless it says "now".
- **Worktree:** a separate copy of a repository on a branch of its own, so a chat's changes stay
  apart from your folder.

For every keyboard shortcut, see Help, Keyboard Shortcuts (F1), or the
[keyboard shortcuts page](https://theideaplace.github.io/AIChat/keyboard-shortcuts.html).
The [README](https://github.com/TheIdeaPlace/AIChat#readme) has the full details of everything here.
