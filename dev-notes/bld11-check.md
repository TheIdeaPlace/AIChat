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
6. Continue on Subscription and on API Credits (JAWS or NVDA, 3 each, made up, nothing sent): the new chat
   says it carries on from the old one, never that a message didn't reach Claude.
7. Stop on an idle Codex chat (NVDA 5, JAWS 5; bld10 2), open and from Express: "Nothing is running.", or
   "Nothing is running in …" from Express. On a working one: "Stopping …" and then that it stopped.
8. The AI's question, with a long question and three choices, and one with two questions (JAWS 5, NVDA 3;
   bld10 2): the whole question once, in the box at the top; each choice with the short group name at most.
9. Restore from Backup and Export Chats as they open (JAWS 20 and 10, NVDA 5): the first chat once, the list
   named "Chat list". From GitHub's box is "Search your repositories" only.
10. The testing guide's corrections: Favorites in Filter Sessions (clear Not favorites), Ctrl+D on a message
   that isn't the newest, Shift+Delete to delete a chat, and View, Find.

Known, for after 0.6.9, not faults of this build: "idle" for up to 4 seconds after sending; JAWS reading twice
the first row in Links and Code Blocks, things in Connected Tools, and "Express, 10 chats" as the app starts;
a row read twice after a menu when a queued message was sent while it was open.
