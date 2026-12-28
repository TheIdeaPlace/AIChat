# Checking test build bld12 (0.6.9) in the test VM

bld11 with the three fixes the owner chose from its check. Only those are checked again, with real keys and
the raw speech kept; `bld10-check.md`'s and `bld11-check.md`'s results stand for the rest. The check changes
no code, and merges, releases and posts nothing.

Hear bld11's fault on bld11 first (3 each), so that silence on bld12 means something.

1. **A renamed chat that no longer matches a find** (JAWS 10, NVDA 5). F2 on a match, a name that doesn't
   match, Enter. Alt+Tab to another window for 8 seconds and back: you're still on it, read once. Again with
   Help, About open for 8 seconds. Then Tab away and back at once: it's gone, and the row you're on is read
   once (5 of each).
2. **The box at the top of Restore from Backup and Export Chats** (JAWS 5, NVDA 5, each). Shift+Tab to it from
   the list: "About this backup" or "About this export", never the dialog's title. Its name in UI Automation
   is the same. Alt+B and Alt+X go to it. The first chat as they open: as bld11, or better (JAWS 10).
3. **A delete that Codex refuses, from the session list** (JAWS 5, NVDA 5, with the stand-in refusing after 1.5
   seconds). "Couldn't delete ..." once, you're back on that chat, and its row is read once. It's where it was
   in the list. Shift+Delete then asks about that chat. Again, pressing Down before the refusal: you stay on
   the row you moved to. A delete that works still goes to the next row, once.

Known, for after 0.6.9, not faults of this build: with NVDA, a Codex chat deleted in Express is read before
the next one when Codex takes a moment; JAWS doesn't read the AI's question as it opens; JAWS reads Restore
from Backup's first chat twice now and then; and the list in `bld11-check.md`.
