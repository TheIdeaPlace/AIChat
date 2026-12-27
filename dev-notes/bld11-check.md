# Checking test build bld11 (0.6.9) in the test VM

bld10 with what its check found put right. Only what changed is checked again, with real keys and the raw
speech kept; `bld10-check.md`'s results stand for the rest. The check changes no code, and merges,
releases and posts nothing.

Run each step on bld10 too, a few times, where it says so: if bld10's fault isn't heard, silence on bld11
means nothing.

1. Escape while a very long chat opens (JAWS 9, NVDA 9; bld10 3). Favorite Messages, Enter on a favorite in
   the 8,000-message chat, Escape 0.5, 1 and 2 seconds later. You're in the messages, on the favorite, once,
   and never in the session list. Then the same with no Escape: the dialog closes by itself, every time.
2. A renamed chat that no longer matches (JAWS 20, NVDA 10; bld10 5). Only favorites shown and a find on.
   F2 on a match, a name that doesn't match, Enter: you're on the renamed row. Tab away and back at once: it
   isn't in the list, and the row you're on is read once. Alt+Tab away and back instead: you're still on it.
   Again with the find alone.
3. Deleting (JAWS 15 of each, NVDA 5; bld10 5). Shift+Delete on a chat in the session list and in Express,
   and Delete Topic in a chat with three topics, then Yes. The next row once, "Deleted … permanently." once,
   never the deleted row. With No and with Escape nothing goes. A deleted chat's or topic's transcript is
   gone from the disk, and no other file has changed.
   The same on a Codex chat (NVDA 10, bld10 5): "Deleting …", the next row once, "Deleted … permanently.",
   never the deleted row. With the stand-in refusing, "Couldn't delete …" and the row is back.
4. Delete Topic's question, for a topic whose name ends in a question mark: no "?.".
5. With the data folder locked (JAWS or NVDA, once each; put the permission back every time): Sort Sessions,
   Filter Sessions, Express off, Session List Columns, Sort Express and Settings. Each says it couldn't be
   saved, why ("Permission denied"), and no error number; Settings doesn't say "Settings saved.".
