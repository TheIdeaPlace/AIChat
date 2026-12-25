# Checking test build bld05 (0.6.9) in the test VM

A short check of what changed since bld04. It changes no code, and merges, releases and posts
nothing. This file is on the build's branch only.

The build is the unsigned Windows artifact, `thechatplace-windows-0.6.9-bld05-unsigned`, on
https://github.com/TheIdeaPlace/AIChat/actions/runs/51742925866

Real keys, with JAWS and then NVDA, five tries of each step unless it says otherwise. Write down
exactly what's said, and keep the raw speech logs.

## 1. What bld04 got wrong

- Tools, Connected Tools, in a Claude chat: with tools that are ready quickly, and with tools that
  take 4 seconds. The dialog now opens in Details, and goes to the list once the tools are in.
  - The first tool is read once.
  - With slow tools, "Reading this chat's connected tools..." is heard, once, from Details.
  - With quick tools, what's said before the list? Is it more than a few words?
  - Once with each: press Tab while the tools are being read. You stay where you went.
  - The same dialog in a Codex chat, and in a Claude chat with no tools (the line saying so, once).
- NVDA only, a chat of 6,000 messages, Enter then Ctrl+2 at once, 35 tries: never the chat's first
  message before yours. "Loading messages..." and then your message is right.
- JAWS only, a chat of 8,000 messages, the same keys: never "No messages", and the last message once.

## 2. New: commands in Express

With at least three chats in Express, one of them Codex, and one Claude chat working on something long.
On each chat's row, without opening it:

- Ctrl+Shift+U: the list's first line names that chat and gives its own figures, the same as when
  it's opened. Escape goes back to the same row, read once.
- Ctrl+Shift+T: names that chat.
- On the working chat, Ctrl+Period: "Stopping", that chat's name, and it stops. On an idle Claude chat:
  "Nothing is running here in", its name, and the working chat carries on.
- Ctrl+F, Ctrl+Shift+F and Ctrl+/: "Open", the chat's name, "first to..." and nothing opens.

## 3. Still right

- In Express and in the session list: stay on a row for 65 seconds, then the Applications key and
  Escape. The row once.
- Tools, Sounds, Browse Gallery: the first scheme once.

Known, and not to be reported again: a row read twice after a menu if a chat above it went meanwhile;
JAWS twice after Space in Export Chats, after a sort that moves your row, and after a delete; JAWS
reading only the name of Allow for This Chat.

## Results

In `testing\tcp\0.6.9\bld05`, starting with a short summary: which steps read a row twice or said the
wrong thing, and the exact words.
