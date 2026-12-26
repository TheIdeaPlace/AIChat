# Checking test build bld09 (0.6.9) in the test VM

What changed since bld08. The check changes no code, and merges, releases and posts nothing.

The build is unsigned: `thechatplace-windows-0.6.9-bld09-unsigned` on
https://github.com/TheIdeaPlace/AIChat/actions/runs/51911282890
Help, About should say 0.6.9, build bld09, commit 51db7fc7 on build/069-bld09.

It is bld08 with: the gallery and Express fixes (#1005), and the names and renaming fixes (#1003 at 5d389415).

## Its check, real keys, JAWS and NVDA, raw speech kept
Five tries each unless it says otherwise.
1. Tools, Sounds, Browse Gallery: the first scheme once. NVDA 25 tries.
2. Connected Tools in one of The Chat Place's own Codex chats, the first opening after the app starts: the first tool once. NVDA 15 tries, with the event log on. bld06 read it twice in 1 of 45.
   "Reading this chat's connected tools..." may be heard if the tools take longer than 0.8 seconds.
3. Express, without opening the chat:
   - Ctrl+Shift+U on a Codex chat and a Copilot chat: the first line begins with the chat's name.
   - Ctrl+Shift+T on an idle Claude chat, with another working: "Nothing is running here in" and its name, then what is working.
   - Ctrl+Shift+T and Ctrl+Period on a Codex chat started elsewhere: its name, and that it was started outside The Chat Place.
4. Codex chat, Change Permission Mode: the list is named "Permission mode", the right row read once.
5. F2 on a desktop app session: the box is named "New name for" and its name, said once, with the old name selected. Typing replaces it.
6. F2 there, clear the box, Enter: its own name is back at once, the row read once. JAWS 15 tries.
   Then an ordinary rename of a desktop session, a Chat Place chat and an agent conversation: the new row once, never the old one, then "Renamed ... to ...". JAWS 15 tries of each kind. Renaming with the list sorted by title too.
   Chat, Topics, Rename Topic (Alt+C, O, R; F2 renames the session): the box is named "New name for topic 2:".
   A new name that can't be saved: told after the box closes, the row keeps its old name, and the new one doesn't turn up later.
7. Still right: Go to Topic, New Topic, Rename Topic; a Chat Place session renamed; Express arrived at, and after a menu; an 8,000-message chat with JAWS and a 6,000-message one with NVDA.

Known, not faults of the build: JAWS reads a row twice after Ctrl+Period in Express, and a plain Windows list does too.

Still to run before 0.6.9 ships, not part of this check: what the real Claude says about topics, a real working Codex chat, the installer, the update from inside the app, and the Mac and Linux files.
