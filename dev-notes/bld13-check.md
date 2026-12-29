# Checking test build bld13 (0.6.9) in the test VM

bld12 with one fix the owner chose from its check, so this is the short check for a small fix-only build:
only that fix, with JAWS and NVDA, real keys, and the raw speech kept. `bld10-check.md`'s to
`bld12-check.md`'s results stand for the rest. The check changes no code, and merges, releases and posts
nothing.

Read GitHub's NVDA run on this code first. It has steps for this fix, "two chats found" to "Escape shows
every chat, by its own name", three times over, with the list read again under a dialog. The VM adds JAWS,
another program's window, and the installed build.

Use a find that shows at least 6 chats, and one in the middle, such as row 4 of 7.

1. **Hear the fault on bld12 first** (JAWS 3, NVDA 3). F2 on that chat, a name that doesn't match, Enter.
   Alt+Tab to another window for 8 seconds and back: it's the last row.
2. **The same on bld13** (JAWS 10, NVDA 5): you're on it, read once, and it's still row 4 of 7. NVDA doesn't
   say the position, so press Down: the chat after it. Up goes back to it only if you're quick, as it leaves
   the list at the next read, every 5 seconds, once you're off it.
3. **The same with Help, About open for 8 seconds** (JAWS 5, NVDA 5).
4. **Then Tab away and back** (JAWS 5, NVDA 5): it's gone, and the row you're on is read once.
5. **With the list sorted by name** (JAWS 3): it stays where it was while you're away, not where its new name
   would go.

Known, for after 0.6.9, not faults of this build: JAWS says the dialog's title before the box's name in
Restore from Backup and Export Chats; NVDA says "not selected" on the next chat after Codex refuses a
delete; and the lists in `bld12-check.md` and `bld11-check.md`.
