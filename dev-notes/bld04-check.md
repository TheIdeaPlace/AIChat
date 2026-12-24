# Checking test build bld04 (0.6.9) in the test VM

A short check of what changed since bld03. It changes no code, and merges, releases and posts
nothing. This file is on the build's branch only.

The build is the unsigned Windows artifact, `thechatplace-windows-0.6.9-bld04-unsigned`, on
https://github.com/TheIdeaPlace/AIChat/actions/runs/51682553300

Real keys, five tries of each step, with JAWS and then NVDA. Write down exactly what's said, and
keep the raw speech logs. The row you're on should be read once each time.

## 1. What bld03 got wrong

- Tools, Connected Tools, with tools that are ready quickly and tools that take 4 seconds. The first
  tool once. JAWS may say "0 items" first; with slow tools, "Reading this chat's connected tools..."
  should then be heard, once.
- A chat of 8,000 messages, Enter then Ctrl+2 at once: never "No messages", and the last message
  once. "Loading messages..." may be heard, once at most.
- The same with 6,000 messages and NVDA, twenty tries: it read the chat's first message before yours
  in 1 of 5. Keep NVDA's log with event times.
- In Express, and in the session list: stay on a row for 65 seconds, then the Applications key and
  Escape. The row once.
- The same after a chat above yours has gone while the menu was open.

## 2. New since bld03

- Tools, Sounds, Browse Gallery: the first scheme once.
- File, Export Chats: Space on a chat, then Alt+N from the list. Your row once each time.
- Settings, Claude tab: About Remote Control starts with a whole sentence about the copying.
- A question with a long title: the answer box and its scroll bar stay inside the window (pictures,
  light, 100% and 150%).

## 3. Compared with Windows' own controls, JAWS only

- An ordinary Windows button with an MSAA description, beside Allow for This Chat: does JAWS read
  the description of either?
- An ordinary Windows list box: the selected row deleted, and rows re-sorted so that yours moves. Is
  the row you're on read twice there too?

## Results

In `testing\tcp\0.6.9\bld04`, starting with a short summary: which steps read a row twice or said the
wrong thing, and the exact words.
