# The one list control: the first list (Find in All Sessions' results)

For #876, pull request #937. Find in All Sessions' results list is the first list on the new list
control (`thechatplace/ui/list_control.py`, the prototype's backing 2 approved in bld05). Nothing
on screen changes. What a screen reader is told changes in two ways:

- The list is named **Results**, its label, on every platform. On Windows that's what it was (from
  the label in front of it); on a Mac and Linux the name used to be "Results." followed by the
  summary.
- The summary (how many found, in how many chats, what was searched) is now the list's
  **description**. NVDA speaks a list's description as you arrive; JAWS doesn't speak list
  descriptions (measured in 0.6.7: 0 of 15, Windows' own lists alike), so under JAWS nothing
  changes. The same text is in the Searched box after the list.
- Behind that, on Windows: accFocus answers the focused row as an object, so NVDA reads the row
  after a menu closes (#800). This dialog has no menus, so nothing should change there.

Compare each step with the build before this change (0.6.8 bld before #937, or 0.6.7). Each step
should be the same as before except where it says otherwise. Run each step at least three times:
a result that changes between runs is a bug.

## Setup

- The test VM, JAWS and NVDA, a build of this pull request (a `build/bldNN` hand run of the
  release workflow) and the build before it.
- Chats with a word in several messages, such as formatted replies from real use (a backup of
  real chats, or the probe's chats). The steps use "the"; any word found in three or more messages
  will do.
- Start in the session list.

## Steps

Each step: what to press, and what each screen reader should say. "Row" means a result's text,
such as "Build, Claude, yesterday 10:42: ...the database migration ran...".

| # | Press | JAWS should say | NVDA should say | Compared with before |
|---|---|---|---|---|
| 1 | Ctrl+Shift+S, type `the`, Enter | "Searching N sessions", then the dialog's title ("The Chat Place: N results for "the", Find in All Sessions dialog"), "Results List box", the first row, "1 of N". The row once | The title, "Results list", the summary (description), the first row. The row once | NVDA: the summary is new. JAWS: "Results" where it said "Results:" |
| 2 | Down, Down | Each row once, with its position | Each row once | The same |
| 3 | End, then Home | The last row, then the first, once each | The same | The same |
| 4 | Insert+Up (JAWS), NVDA+Up (NVDA) | The row you're on | The row you're on | The same |
| 5 | Insert+Tab (JAWS), NVDA+Tab (NVDA) | "Results List box", the row, its position, "To move to an item press the Arrow keys." | The row, "list item focused selected" | The same |
| 6 | Tab | "Searched: edit Read Only", "Contains text" (not the summary) | "Searched edit read only multi line", the summary | The same |
| 7 | Shift+Tab | "Results list", the row you were on, once | "Results list", the summary, the row, once | NVDA: the summary is new |
| 8 | Tab, then Alt+R | Back in the list: "Results list", your row, once | The same, with the summary | As step 7 |
| 9 | Tab, Tab (to Go to Message), Shift+Tab, Shift+Tab | Each control once; back in the list, your row once | The same | The same |
| 10 | Down to the second row, Enter | The dialog closes; the chat loads on that message ("Loaded <chat>. Message n of m: ..."); the message read once | The same | The same |
| 11 | Ctrl+Shift+S, `the`, Enter, then Escape | The dialog closes; back where you were (the session list's row, or the message), read once | The same | The same |
| 12 | Ctrl+Shift+S, a word in no message, Enter | "No messages contain ..." and no dialog | The same | The same |
| 13 | In the list, Alt+Tab to another window and back | The list, your row once (JAWS has read the list's name as a row on Alt+Tab back before, #876's note; note it if so) | Your row once (NVDA may say the window title; bld05's open question) | Note any difference |
| 14 | Tab and Shift+Tab all the way round the dialog | Results, Searched, Go to Message, Close, back to Results; nothing skipped, the menu bar never reached | The same | The same |

## What to note

- Any row read twice, or not read, and the count of runs it happened in.
- Any "not selected", "blank" or "unknown".
- Whether NVDA speaks the summary on arriving (steps 1, 7, 8, 13). If it's too much to hear each time,
  that's a question for the owner: the description could be dropped, as the Searched box has it.

## Run in the test VM

Run in the test VM on 2026-12-18 with NVDA and JAWS (40-minute mode). The app ran from source on the
visual probe's made-up chats (`nvda_speech.py serve`), for this pull request and for main before it.
Every step was pressed as real keys, with nothing brought to the front between keys.

- **NVDA**: 3 runs of each build. Every step said the same in every run, except step 12 on main,
  where the window title and "No messages contain ..." came in either order. The table above is what
  was said.
- **JAWS**: 4 full runs of each build, 2 more of the first 22 steps on this pull request, and the
  open, Down and Enter steps 5 more times on this pull request and 6 more on main.
  - Steps 1 to 9 and 11 to 14 said the same in every run, apart from "Searching N sessions"
    coming before or after the dialog.
  - Step 10 varied on both builds. Usually JAWS said the session list, then "Loaded ...", then the
    message. Sometimes it said the message list, then "Loaded ...", then the message list again (2
    runs on this pull request, 1 on main). Once on main it skipped the session list.
- **A native list**: a Windows Forms dialog of the same shape. Its list has the summary as its
  description, followed by a read-only Searched box.
  - NVDA read it the same way as this pull request's list: "Results: list", the summary, the row.
  - JAWS didn't read the description either. JAWS read that dialog's Searched box text, where in The
    Chat Place it says only "Contains text".

Tab and Shift+Tab went Results, Searched, Go to Message, Close and back, with nothing skipped. A
letter in the list moved to the next row starting with it, under both screen readers. Not run: the
steps with a backup of real chats, and the steps on a Mac or Linux. Orca's steps for this dialog run
on CI.
