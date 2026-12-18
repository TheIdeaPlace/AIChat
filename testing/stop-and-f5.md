# Stop during a turn, and F5's counts (#915, #908)

A pass for JAWS and then NVDA, on Windows, with the build from the pull request. Every step is
the same for both screen readers: what you hear is the app's own announcement, which each one
speaks. Write down anything said differently, or not at all, against the step's number.

## Before you start

1. Have at least one Claude chat started in The Chat Place, plus one Codex chat and, if you can,
   one GitHub Copilot chat started here. Keep the messages short; each one is a real turn.
2. Have at least one chat that needs you (a Claude desktop chat waiting on you is enough), and
   some archived or hidden chats, so a filter leaves some out.
3. Note how many chats the list shows with no filter, and how many need you.

## Stop during a Claude turn (#915)

1. Open your Claude chat. Send `Count slowly from 1 to 200, one number per line.`
2. While it's answering, press **Ctrl+Period**. You hear "Stopping.", then
   "<chat title>: stopped." You never hear "the turn failed".
3. Press **Ctrl+1** to go to the session list. The chat's row hasn't jumped to the top (with
   the default sort it's among the idle chats now, by when you sent the message), and it reads
   "<title>, Claude, …, idle: stopped, …". It doesn't say "needs you" or "new reply".
4. Press **F5**. The needs-you count is what it was in "Before you start", step 3: the stopped
   chat isn't counted.
5. Send another message in the same chat and let it finish. Its row now says "idle" with no
   "stopped".

## Stop during a Codex turn, and a Copilot turn (#915)

6. Open your Codex chat. Send the same counting message, and while it's answering press
   **Ctrl+Period**. You hear "Stopping.", then "<chat title>: stopped." You don't hear "Codex
   turn interrupted", or the part of the answer it had written.
7. In the session list, its row reads "idle: stopped", and it hasn't jumped to the top.
8. Do the same in your Copilot chat. If you sent a second message while it was answering, the
   first thing you hear is "Stopping. 1 waiting message is back in the message box, unsent.",
   then "<chat title>: stopped." Its row reads "idle: stopped" too; if it still says
   "working" after a few seconds, write that down.
9. Observe only, if it happens; there's no way to make it happen. If a Codex turn is still
   running about 20 seconds after a Stop, you hear "<chat title>: Codex hasn't stopped yet.
   Press Stop again to check." once. Usually the turn stops sooner, and you don't hear it.
10. Optional, if you use Claude Code in a terminal: stop a Claude turn as in step 2, then resume that chat
    there (`claude --resume`) and send one short message. Back in The Chat Place, within a few
    seconds its row no longer says "stopped".

## A turn that ends without Stop still says it failed (#915)

11. Only if you can do it safely: start a long Claude turn, then end `claude.exe` from Task
   Manager (Details tab, End task). You hear "<chat title>: the turn failed." followed by why,
   and the row says "needs you". This is the one case that should still say failed.
   If you'd rather not, mark this step "not run".

## Stop as the answer finishes (#915)

12. Send `Say just the word: ready`, and press **Ctrl+Period** as soon as you hear it sent.
    Either the answer had already come, and you hear it ("<chat title> replied. ready."), or
    the Stop got there first, and you hear "<chat title>: stopped." Never both, and never
    "the turn failed".

## F5 with and without a filter (#908)

13. In the session list, with no filter (View, Show Sessions, Clear Filter: Alt+V, H, C),
    press **F5**. You hear one line, such as "10 sessions: 2 need you, 0 working.", with no
    "Showing".
14. Press **Ctrl+Shift+V** (Filter Sessions). Under Status, clear everything but Needs you,
    then press Enter on OK. You hear "Showing needs you: 2 of 14 chats, 4 archived or hidden not
    shown." (what a filter says as you choose it is unchanged).
15. Press **F5**. You hear "Showing needs you: 2 of 14. 2 need you, 0 working." The first
    number is how many rows the list has, the second how many chats there are in all, and the
    counts after it are only about the rows in the list. You don't hear "10 sessions" or
    "archived or hidden not shown".
16. Press **Ctrl+F** in the list, type part of the title of one of the chats it shows, and
    press Enter. Press **F5**.
    You hear "Showing needs you, matching "<what you typed>": 1 of 14. …" with the counts for
    that one row. Press Escape to clear the search.
17. Clear the filter again (Alt+V, H, C) and press **F5**: you're back to step 13's line.

## Run in the test VM, 2026-12-17 and 18 (app code at commit 91786bd2)

This was run in a test VM, with real keys and no harness bringing the window forward. Focus was
proved by typing after each step. The world was the visual probe's. Claude turns came from
`tests/fake_claude.py`, Codex from a scripted stand-in, and Copilot from the real runtime with
`tests/fake_copilot_acp.py`. Results: `OneDrive\testing\tcp\stop-and-f5-2026-12-17`; raw speech in `moreaudio\sr-932-2026-12-17`.

| Steps | NVDA | JAWS |
|---|---|---|
| 1-5: Claude Stop, three times; F5 three times; a normal turn after | passed, 19 of 19 checks | passed, the same lines |
| 6-9: Codex Stop three times; the 20-second line once; Copilot Stop three times | passed, 28 of 28 | passed, the same lines |
| 10: a turn elsewhere after Stop | passed | passed |
| 11: claude.exe ends mid-turn | passed ("the turn failed", needs you) | passed |
| 12: Stop as the answer finishes, three times | passed (stopped each time, never both, never failed) | passed |
| 13-17: F5 without a filter, with one, and with a search, three times at each stage | passed, 17 of 17 | passed |

Not run with this data: "archived or hidden not shown" (the probe has no archived chats) and a
real `claude --resume` in a terminal (step 10 wrote the terminal's turn into the transcript).
JAWS read the window title and the message box again just after "the turn failed" (step 11); NVDA didn't.
