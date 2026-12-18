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
| 1 | Ctrl+Shift+S, type `the`, Enter | "Searching N sessions", then the dialog's title ("The Chat Place: N results for "the", Find in All Sessions"), "Results list", the first row, "1 of N". The row once | The title, "Results list", the summary (description), the first row, "1 of N". The row once | NVDA: the summary is new. JAWS: the same |
| 2 | Down, Down | Each row once, with its position | Each row once | The same |
| 3 | End, then Home | The last row, then the first, once each | The same | The same |
| 4 | Insert+Up (JAWS), NVDA+Up (NVDA) | The row you're on | The row you're on | The same |
| 5 | Insert+Tab (JAWS), NVDA+Tab (NVDA) | "Results list", the row, its position | "Results list", the summary, the row | NVDA: the summary is new |
| 6 | Tab | "Searched", read-only edit, the summary | The same | The same |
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
- Whether NVDA speaks the summary on arriving (steps 1, 5, 7). If it's too much to hear each time,
  that's a question for the owner: the description could be dropped, as the Searched box has it.

## Not run

Nothing above has been run under JAWS or NVDA yet: the test VM was busy. The control's tests and
Orca's steps for this dialog run on CI for pull request #937; see its checks for their results.
