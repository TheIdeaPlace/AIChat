# One list control (design)

For the umbrella issue (#876). The prototype and its measurements are in draft PR #875
(`tools/listproto/`, not part of the app, not for merging). The owner approved backing 2 by
ear in bld05 (2026-12-18), and every list in the app moves to it in 0.6.8, one pull request per
list ("Migration plan" below). The control in the app is described under "In the app".

## Why

Every list in the app is a `wx.ListBox` with its own refresh, selection, focus, held-row and naming
code layered over it: `a11y.set_row_text`, `delete_rows`, `select_row`, `set_rows` and
`ListAccessible` in `ui/a11y.py`; `MessageRows` in `ui/message_rows.py`; `_express_write_rows`
and `_express_on_select` in `ui/express.py`; `_write_session_rows`, `_leave_list` and
`_rebuild_chat_list` in `ui/main_frame.py`; and each dialog's own `fill` (`ListsPage.fill` and
`closed`, Connected Tools, the Columns dialogs, Find results, Ask Aside). Live rows plus the way
Windows' list box works keep producing one class of bug, list after list:

| Symptom | Issues |
|---|---|
| A row read twice | #807, #828, #857, #861, P3 and P4 (0.6.7 bld01), #805, Lists' Kinds list (bld04) |
| "Not selected", or a stale row read, as a list fills | #858, #803 |
| A neighbour read, or the focus left on one | #822, #853, #856 |
| Nothing read after a menu or a sort (NVDA) | #800, #854 |
| A stale row on say-line | #851, #856, P5 (bld01) |
| A row read again by itself when it changes | #855, #851 question, bld01 Q1 and Q2 |
| A changed list name read or brailled, or a stale one | #372, P2 (bld04) |
| A command acting on the next row | #826 |
| A placeholder read as a row ("Loading messages…", "Unavailable") | #858, #861, #862, #801 |

0.6.7 has had three rounds of local fixes to this class (#869, #870 and the P1 to P6 batch). The
project's rule is that the third local fix to the same kind of problem means stopping to rethink the
design. This is that rethink.

### What actually causes them

Measured on CI (#870's `tests/test_list_events.py`, and this prototype's `measure.py`) and heard in
the 0.6.5 and 0.6.7 acceptance runs:

1. **Windows' list box can't say "this row's text changed".** It has no message for that. wx rewrites
   a row by deleting and inserting it, and re-selects it if it was selected, which reports focus on
   it again. So a change to the row you're on is either read again or left stale. Every "read again
   by itself" and every stale say-line comes from this choice being made list by list.
2. **Identity is an index.** MSAA names a list box's rows by number. A row coming or going above
   yours changes your row's number without a word, and the list box moves its selection but not its
   caret (#822). A screen reader holding the old number reads a neighbour (#856, P5).
3. **Placeholder rows take the focus.** A list focused while it shows "Loading messages…" (or is
   empty) reports focus on row 1; the screen reader handles that event a moment later, after the
   real rows are in, and reads whatever row 1 is now ("not selected"). No order of `Set` and
   `SetSelection` fixes that (#870).
4. **Extra focus moves on return.** Windows gives focus back to a list after a dialog or menu; code
   that then calls `SetFocus`, `SetSelection` or rewrites the row adds a second report (#805, #828,
   #857, P3).
5. **State in names.** The messages list's name carried "working"; changing it under the user was
   read and brailled (#372), and holding it went stale (P2).
6. **`accFocus` answers "the list".** #647 made it so, to stop NVDA's double read on arrival. It
   also means that after a menu closes, with no focus event, NVDA asks the list who has focus, gets
   the list, and reads no row (#800, #854).
7. **Every list does it differently.** The same three tricks (keep the caret, avoid the last-row
   caret jump, don't reselect) are applied in some lists and not others, and each new list starts
   over.

## The lists

| List | Where | Live? | Today's special handling |
|---|---|---|---|
| Session list | `main_frame.session_list` | yes: snapshots every few seconds | keep-order refresh, quiet clock ticks, held selected row while working, `_leave_list`, #826 menu hold (#869) |
| A chat's messages | `main_frame.chat_list` | yes: transcript and runtime updates, streaming | `MessageRows` held row, queued tail, sent rows (P1), name held while focused (#372, P2) |
| Express | `chat_list` in Express mode (`express.py`) | yes | held rows while working, re-sort in place (#853), delete_rows, menu hold |
| Attachments | `main_frame.attach_list` | no | |
| Tools, Lists (each page) and its Kinds list | `ListsPage`, `ListsDialog.kinds` | yes, from the open chat | `fill(keep=…)` (#870), close-back (#828) |
| A subagent's conversation | `SubagentChatDialog.list` | yes | Ctrl+T `set_rows` (#870) |
| Columns dialogs: Available, Shown | `SessionColumnsDialog` | no | rewrites under the dialog (P3, #857) |
| Filter Sessions (draft #872) | `filter_dialog.CheckedList` | no | Windows list view with check boxes on Windows; CheckListBox elsewhere |
| Find results, Find in All Sessions | `FindResultsDialog` | no | |
| Connected Tools | `ConnectedToolsDialog.list` | loads, then fills | placeholder row (#861) |
| Ask Aside history | `AskAsideDialog.history` | grows | placeholder row |
| Prompts, Groups, Command picker, Chat chooser, Relay targets, Model details, GitHub repos, Chat permissions, About You, Chat Options folders, Lines, Keys, Sounds (two), Sound gallery | `dialogs.py`, `keys_dialog.py`, `sounds_dialog.py`, `sound_gallery_dialog.py` | no | `set_accessible_name`, description hints |

## Requirements

Each comes from an issue or an acceptance finding. "Native" means what the same scenario does in
Windows' own control, and the standards are MSAA and UI Automation on Windows, NSAccessibility on a
Mac and ATK/AT-SPI on Linux.

- **R1. One read per arrival.** Tab, Shift+Tab, an access key, F6, a Go to command, a dialog closing,
  a menu closing: the focused row is read once, as a native list's is (#807, #857, #861, #828).
  NVDA reads a native list box's row twice on some arrivals (MMC's list on #800: 2 to 7 in 8); our
  lists must not add to that.
- **R2. A row after a menu.** When a menu closes over the list, every screen reader can read the row
  (NVDA: #800, #854). accFocus and UI Automation's focused element are the row.
- **R3. You stay on your row.** Rows added, removed, re-sorted or filtered around yours leave you on
  it; Enter, the context menu and say-line act on it and read it (#822, #853, #856). If it goes, you
  land on its neighbour, which is read once.
- **R4. No unasked reads.** A refresh doesn't read the row you're on again unless the list says this
  change should be heard, and then once (#851, #855, #828, #805).
- **R5. Fresh on request.** Say-line, NVDA+Tab, Insert+Tab, NVDA+Up, braille and VoiceOver's VO+F3
  give the row as it is now (#851, #856, P5), and the list's name and description as they are now
  (P2's JAWS Insert+Tab).
- **R6. Name is the row's text.** A row's accessible name is the text on screen (#799, #816). The
  list's name is its label and doesn't change while you're in it (#372); what changes (state,
  counts, "Enter adds one") is its description.
- **R7. Nothing to land on that isn't a row.** Loading is the list's state, not a row (#858, #861,
  #862, #801). An empty list reads its empty text (#648, #649).
- **R8. Menus act on what you heard.** A command chosen from a menu acts on the chat you were on
  when the menu opened, even if a refresh moved the rows under it (#826). The rows themselves change
  live, as in Windows' own list box (decided after bld03).
- **R9. Columns.** A row's parts are chosen and ordered (#134, #845); multi-column display must not
  change what's read unless that's chosen.
- **R10. Check boxes** where a list is a set of choices (Filter Sessions, #548): checked and not
  checked states, Space toggles, read as in any native checked list.
- **R11. Every platform.** The same API works with VoiceOver (NSTableView or NSOutlineView rows),
  Orca (GtkTreeView, ATK), JAWS, NVDA and Narrator (MSAA and UI Automation).
- **R12. Threads.** Data is gathered off the window's thread; rows reach the list only through
  `wx.CallAfter`. A burst of updates writes once.
- **R13. Size.** Hundreds of sessions, thousands of messages, rows up to 40,000 characters
  (`ROW_LIMIT`). The diff is linear in the list's length (it compares every row); what's written
  should be only what changed. The prototype doesn't meet that yet on Windows' list box, whose
  caret trick rewrites every row below yours when one above goes, and it looks keys up by scanning:
  a key-to-index map and a timing test with thousands of large rows come with step 1 of the
  migration.
- **R14. Testable.** The change logic runs without a window; the events each backing sends are
  measured on CI; Orca's speech on CI; VoiceOver's tree on CI; JAWS and NVDA by ear in the VM.
- **R15. Keyboard basics.** One Tab stop; arrows, Home, End, Page Up and Down, type-ahead; Enter
  activates; the Applications key and Shift+F10 open the row's menu.

## The accessibility contract

What the list tells the platform for each operation. "Focus" means EVENT_OBJECT_FOCUS on the row
(UI Automation: AutomationFocusChanged; ATK: `state-changed:focused` on the row and
`active-descendant-changed` on the list; macOS: `NSAccessibilitySelectedRowsChangedNotification`
on the table, and VoiceOver reads the selected row). A focus report that moves the selection is
paired with the selection's (EVENT_OBJECT_SELECTION; UIA SelectionItem_ElementSelected; ATK
`selection-changed`); the one report that doesn't move it (your row renumbered, below) has no
selection event.

| Operation | The list has focus | The list doesn't have focus | Native comparison |
|---|---|---|---|
| Arrival (Tab, access key, F6, dialog or menu return) | Windows' own pair: focus on the list, then on the row, once each. Nothing added: no SetFocus if it's already there, no reselect | n/a | Windows' list box and list view send the same pair |
| First fill, or fill after busy | One focus report, on the landing row | Selection set, no focus report | List box: Set then one SetSelection sends one report (#870) |
| Rows appended below yours | Nothing about focus. Rows added (CREATE / `children-changed:add` / row count changed) | Same | Both native controls: nothing about focus |
| Rows added or removed above yours | Your row keeps the focus and the selection. Its MSAA child id changes, so one focus report at its new place (0.6.7 P5, approved after bld01), with rows as objects too: without it, the next focus report repeats the old child id and NVDA drops it (bld01's acceptance test). The session list reports nothing for a row going, and once for a row coming in (`renumber="silent"`, 2026-12-21). Never a report on a neighbour | Nothing | List box: selection moves, caret doesn't (#822). List view: both stay with the item, no event |
| Your row's text changes, "quiet" (the default) | No event. The next question (say-line, Insert+Tab, braille refresh) gets the new text. Where the backing can't change text without an event (Windows' list box), the row is held as it was and written when you leave it | Written, no event | List box can't. List view: LVM_SETITEMTEXT (see Measurements). Virtual list view: no event, new text on request |
| Your row's text changes, "announce" | One name change (EVENT_OBJECT_NAMECHANGE / `property-change:accessible-name`), or where the backing has no name change, one focus report | Written, no event | |
| Other rows' text changes | No event that a screen reader reads; the row is written | Same | |
| Re-sort | Every row written, then one focus report on your row at its new place. If your row stays where it was, unchanged, the other rows are rewritten in place and nothing is reported (decided after bld02) | Rows written, selection moved, no report | Native list box refilled and reselected: one report at the new place |
| Filter change | As re-sort; your row if it stays, else the landing row, once | As re-sort | |
| Your row goes | One focus report, on the row that takes its place | Selection moved, no report | |
| The list empties while focused | The list's state and description say it's empty; no report on a row that isn't there (today's #649 fix reports focus on child 1, which a screen reader can read late as whatever real row 1 is by then: the review of #875) | Nothing | List box says nothing (#649) |
| A row's state changes (checked, sent) | EVENT_OBJECT_STATECHANGE on the row (ATK `state-changed:checked`) | Same | List view with check boxes: state change |
| The list's description changes | No event while focused (it's read on request); EVENT_OBJECT_DESCRIPTIONCHANGE is allowed, never a name change | Same | |
| The list's name | Never changes while the list has focus | Changes allowed | |
| Busy | The list's state is busy (STATE_SYSTEM_BUSY, answered when asked for and never reported: JAWS read the list and the row again for an EVENT_OBJECT_STATECHANGE on the list you're in, 0.6.9 bld03; ATK `busy`); no rows. Any update ends it, once its rows are in and before one is selected, since JAWS asks from inside the process while they go in. Coming into it, the busy text is read once: Windows reports focus on a row 1 that isn't there, which answers with it, so it isn't the list's description too, and accFocus answers the list (NVDA read it three times over, #876) | The busy text is the list's description | |
| Menu open over the list | Nothing is written or reported until it closes, then once ("While a menu is open"; changed 2026-12-21, #954). A command acts on the row you were on as its menu started (`command_key`, #826) | n/a | Windows' list box changes rows under an open menu, and a screen reader reads them over it |

What every answer gives (MSAA. UI Automation reads the list box and wx's generic data view through
its MSAA proxy. Windows' list view has a UI Automation proxy of its own; whether wx's IAccessible
over it is what UIA reads is still to be checked with Inspect, and is listed under open questions):

- **The list:** role list (ROLE_SYSTEM_LIST; UIA List; ATK `list` or `table`; AXTable or AXOutline);
  name = its label; description = its hint or state; state focusable, focused, busy while loading;
  accFocus = the focused row (R2), except where #647's answer is kept (see Open questions).
- **A row:** role list item; name = its text, exactly as shown; description = anything more
  ("sent, not in the chat yet"); state selectable, focusable, selected, focused, checked where it
  has a check box; location its rectangle.

### Never

- Detect a screen reader, or change anything because one is running.
- Put content in a name to make it speak, or change the list's name while you're in it.
- Call SetFocus on a list that has focus, or select a row that's already selected.
- Show a row that isn't an item (a placeholder) where the focus can land on it.
- Act on the row selected when a menu's command runs, rather than the one you were on as the menu started (#826).

## The API

The prototype's API (`tools/listproto/listcontrol/`). The model is plain Python; the control owns
everything the lists do for themselves today; a backing knows its native control.

```python
from listcontrol import AccessibleList, Row, ListState, Landing, Policy, LAST

messages = AccessibleList(panel, ListState("Messages", empty_text="No messages yet."),
                          backing="…", policy=Policy(focused_row="quiet", renumber="report"),
                          on_activate=open_message, on_move=moved)
messages.set_busy("Loading messages…")            # a state, not a row
# ...on a worker thread, read the chat, then:
messages.post([Row(m.key, words(m)) for m in visible], landing=Landing(LAST))
# ...each refresh gives every row again; only what changed is written:
messages.update(rows)                              # you stay on your key
messages.update(rows, announce={finished_key})     # this change is to be heard, once
messages.set_description("working")                # never the name
```

- **`Row(key, text, cells=(), description="", checked=None, inert=False)`**, immutable. `key` is the
  row's identity: the message key, the session key, the column id. `text` is what it shows and its
  accessible name (R6). `cells` are the same words by column, for backings that show columns.
  `description` is read after the name. `checked` gives the row a check box. A row's text is
  compared to decide what to hold or announce; a change to its description alone is a description
  change, not a rewrite.
- **`ListState(label, description, empty_text, busy_text)`**: what the list says about itself.
- **`plan(old, new, focused_key, landing, was_empty)`** (`model.py`): the diff. It says which rows go, which come,
  which changed, whether the survivors changed order (`reorder`), whether it's a first fill, where
  the focus lands, and whether your row was renumbered or changed. Tested without a window, including
  random edits (`tests/test_model.py`).
- **`Landing`**: `KEEP` (your key; its neighbour if it's gone), `FIRST`, `LAST`, or `Landing.on(key)`.
- **`Policy`**: the choices the contract leaves to each list: what a change to your row does
  (`quiet` or `announce`), what rows above you do (`report` or `silent`), and whether menus hold
  updates (`hold_during_menus`, off by default since bld03).
- **`AccessibleList`**:
  - `update(rows, landing, announce)`: the window's thread only; it raises otherwise. `post(...)` from
    any thread: the newest rows are written once, through `wx.CallAfter`.
  - `set_state`, `set_busy`, `set_description`.
  - `focused_key`, `selected_key`, `row(key)`, `rows` (as last given), `shown_rows()` (as shown,
    with a held row as it was).
  - `command_key()`: the chat a command acts on: the one you were on when its menu (or shortcut
    key) started, until its command has finished (a dialog it opens included); otherwise the row
    you're on (#826). It may be a chat no longer in the list. (On a Mac's menu bar too, since #954.)
  - `focus()`: focus into the list unless it's there.
  - `popup_menu(menu)`: a context menu, with the chat you're on captured for its command (and
    updates held while it's open, under `hold_during_menus`). The menu bar's menus are tracked through the window's EVT_MENU_OPEN and EVT_MENU_CLOSE, except on a Mac, which sends
    menu-open with no close to match when it checks a menu's items (measured on CI: every update
    waited); there only context menus count. A hold longer than 60 seconds is let go, and whatever
    waited is written then even if nothing else happens.
  - Under `hold_during_menus`, `set_state` and the held row's write wait for a menu too.
  - `on_activate(key)`, `on_move(key)`: by key, never by index.
- **Held rows** are the control's, not each list's: with a backing that can't write quietly, the
  focused row's new text waits in `rows` while `shown_rows()` keeps the old; leaving the row writes
  it (`_settle`). A streaming reply is just a row whose text keeps changing.

### Where it goes from here (not in the prototype)

- **Row templates and columns.** A list declares its columns once (id, label, how to make the text
  from the item); `Row.cells` follows the chosen columns and `text` is them joined as today's
  `join_row` does. A one-column backing shows `text`; a multi-column one shows `cells` with a header.
  The Columns dialogs edit the column list, not the rows.
- **Row kinds.** A `kind` on `Row` (message, tool, queued, sent, placeholder-free "No messages
  yet") selects a template and the commands that apply; `inert` rows are skipped by commands.
- **Filters and groups.** A filter is a function of the items; the list gets the filtered rows, so
  Filter Sessions (#548), Find (Ctrl+F) and groups compose before the list sees them. The list's
  description says what's left out.
- **Live sources.** A list's owner turns a snapshot into rows (`Row`s are cheap to compare); the
  diff makes "update everything every time" cost only what changed.
- **Check boxes.** `checked` plus an `on_check(key, value)` callback; the backing gives the native
  checked state (the list view's check boxes on Windows, NSButton cells, GtkCellRendererToggle).
- **Multi-select.** Not needed by any list now. If one does, `selected_keys` and a `Landing` for a
  range; the contract's events for it are the native control's.
- **New platforms.** A backing is one class; the contract tests run against it unchanged.

## The backing

A backing (`backings/base.py`) shows rows and applies a plan with the fewest and right events for
its control, and says what it can do (`caps`): write a row quietly (`quiet-rewrite`), rows as
objects of their own (`row-objects`), steady ids (`steady-ids`), columns, check boxes.

Candidates built in the prototype:

| Backing | Windows | macOS | Linux |
|---|---|---|---|
| `listbox`: wx.ListBox, contract enforced (today's tricks, in one place) | LISTBOX (native), MSAA via wx's accessible over Windows' proxy | NSTableView (native) | GtkTreeView (native) |
| `listbox-rows`: the same, rows answered as objects by key (#800's prototype) | as above | as above | as above |
| `listctrl`: wx.ListCtrl, report mode | SysListView32 (native) | wx's generic list (drawn by wx) | wx's generic list |
| `listctrl-virtual`: the same, owner data | SysListView32, LVS_OWNERDATA | generic | generic |
| `dataview`: wx.dataview.DataViewCtrl with a list model (what DataViewListCtrl is) | wx's generic data view, MSAA by wx (wxDataViewCtrlAccessible) | NSOutlineView (native) | GtkTreeView (native) |

Considered and not built:

- **A custom owner-drawn control with an accessible of our own** (a `wx.VListBox` with a full
  `wx.Accessible`). It would give complete control of every event on Windows, but we would own the
  drawing, keyboard, High Contrast, DPI, type-ahead and every MSAA/UIA answer, forever, and it would
  still need a native backing on a Mac and Linux. `dataview` on Windows is exactly that kind of
  control, already maintained by wx; if it measures well, ours adds nothing; if it measures badly,
  that tells us what ours would face. `listbox-rows` takes the one part of it that's cheap: rows as
  objects.
- **A UI Automation provider of our own.** wxPython has no UIA support; it would be a native
  extension. Out of scope unless Narrator needs it.
- **Community-Access/wx-accessible-grid**: ruled out as a dependency (maintenance). Learnable: keep
  the model plain Python and test it headless; set the current item before taking focus so a row is
  read once. Its README says `DataViewListCtrl` is "the native list view" on Windows; on Windows
  it's wx's generic data view (measured below).

### Choosing a backing: the criteria

In order:

1. **No extra or missing reads** across the scenarios, with JAWS and NVDA, by ear in the VM (R1, R2,
   R4): the count of reads per step, against the native control's.
2. **Fresh on request** (R5): say-line after each change reads your row as it is now.
3. **Standards**: roles, names, states and events as the contract says, checked on CI.
4. **Cross-platform**: VoiceOver and Orca read it (R11); one backing everywhere, or a clear split.
5. **Native, or maintained by wx**: the less of it is ours, the better.
6. **Cost to adopt**: what the app's lists would have to change.

## Scenarios

`tools/listproto/app.py` runs each on any backing; `native.ps1` runs them on Windows' own list box
and list view; `measure.py` and `orca_run.py` run them for CI. You start on "Fix the radar loop",
the third row.

| Key | Scenario | Should be heard |
|---|---|---|
| Ctrl+1 | Load again: busy, then rows | The busy text, then the landing row, once |
| Ctrl+2 | Two rows added above yours | Nothing, or your row once at its new place |
| Ctrl+3 | A row above yours goes | Nothing, or your row once; say-line reads your row |
| Ctrl+4 | Your row's status changes (quiet) | Nothing; say-line reads the new status |
| Ctrl+5 | Your row grows in five pieces (quiet) | Nothing; say-line after reads the whole reply |
| Ctrl+6 | Your row changes, announced | Your row once, new text |
| Ctrl+7 | Filter, or back | Your row once if it stays |
| Ctrl+8 | Re-sort, or back | Your row once at its new place |
| Ctrl+9 | The list's description changes | Nothing; the description on request |
| Ctrl+0 | Rows below yours come and go | Nothing |
| Ctrl+D | Rows rewritten under a dialog | On closing: your row once, new text |
| Ctrl+M | Your row goes while a context menu is open | Nothing while open; on closing, the landing row once |
| Alt+V, T | Re-sort from the menu | Your row once, at its new place |
| Alt+V, Escape, Escape | A menu opened and closed | Your row (NVDA too) |

## Measurements

All measured on 2026-12-10, on the prototype at #875 (the VM runs on commit 513894a7, the
build in `testing\tcp\listcontrol\bld01`, except NVDA run 1 and JAWS run 1, on ab41fb63, which
differs in the rows-as-objects backing's say-line answer only). Evidence is in the build folder's
`evidence` and in the CI runs' artifacts.

### By ear: JAWS 2027 and NVDA 2026.2 in the test VM

Real keys (`tools/listproto/vm`: `scenarios.steps` through `drive.ps1`, the window brought to the
front once and never again), two runs of every target under each screen reader. NVDA's speech from
its log, per key; JAWS's from Speech History, split at marks spoken through JAWS's API (its capture
lagged and was cut at about 200 lines, so a few JAWS cells weren't captured).

Each cell gives the reads of your row: **N** NVDA's (run 1, run 2), **J** JAWS's. 1 is once, 2 twice,
0 nothing, **X** no row or the wrong row. For say-line, **new** is the row as it is now, **old** as it
was before the change. "Windows LB" and "Windows LV" are Windows' own list box and list view
(`native.ps1`). Two changes between runs: the data view's inner-window fix (`_Forward`) took effect
from run 2, and rows as objects answer say-line with the current text from run 2.

| Step | List box | List box, rows as objects | List view | Virtual list view | Data view | Windows LB | Windows LV |
|---|---|---|---|---|---|---|---|
| 1 Arrive by Tab | N 1,1 · J 1 | N 1,1 · J 1 | N 1,**2** · J 1 | N **2,2** · J 1 | N **X**,1 · J 1 | N **2,2** · J **2** | N **2,2** · J 1 |
| 2 Rows added above; say-line | N 1,1 · J 1; right row | N 1,1 · J 1; right row | N 1,1 · J 1; right row | N **2,2** · J 1; right row | N 1,1 · J 1; right row | N 0 · J 0; NVDA say-line **X** (neighbour) | N 0 · J 0; NVDA say-line **X** |
| 3 Row above goes; say-line | N 1,1 · J 1; right row | N 0,0 · J 0; right row | N 1,1 · J 1; right row | N **2,2** · J 1; right row | N 1,1 · J 1; right row | N 0 · J 0; NVDA say-line **X** | N 0 · J 0; NVDA say-line **X** |
| 4 Your row's status changes; say-line | 0; N old · J old | 0; N old, **new** · J old | 0; N old · J old | 0; N **new** · J **new** | 0; N new · J old | read 1; new | 0; J new |
| 5 Your row grows, 5 pieces; say-line | 0; N old · J old | 0; N old, **new** · J old | 0; N old · J old | 0; N **new** · J **new** | 0; N new · J old | N **3,3** · J **12**; new | 0; J new |
| 6 Your row changes, announced | N 1,1 · J **2** | N 1,1 · J 1 | N 1,1 · J **2** | N 1,1 · J **2** | **0** (no event) | N 1 · J **2** | 0 |
| 7 Filter, then all again | N 1,1 · J 1 | 0 (your row stayed) | N 1,1 · J 1 | N 1 then **2** · J 1 | N 1,1 · J 1 | 1 | 1 |
| 8 Re-sort, and back | 1 | 1 | 1 | 1 | 1 | 1 | 1 |
| 9 Description changes | 0 | 0 | 0 | 0 | 0 | 0 | 0 |
| 10 Rows below come and go | 0 | 0 | 0 | 0 | 0 | 0 | 0 |
| 11 Menu opened and closed | N **X,X** (#800) · J 1 | N 1,1 · J 1 | 1 | 1 | N **X**,1 · J 1 | 1 | 1 |
| 12 Re-sort from the menu | N 1 · J **2** | N 1 · J **2** | N 1 · J **2** | N 1 · J **2** | N 1 · J **2** | N 1 · J **2** | N 1 · J **2** |
| 13 Rows rewritten under a dialog | N 1,1 · J 1 | N 1,1 · J 1 | N **2,2** · J not captured | N **2,2** · J 1 | N **X**,1 · J 1 | N 1,**2** · J 1 | N 1,**2** · J 1 |
| 14 Your row goes under a context menu | N 1,1 · J old row, then 2 | N 1,1 · J old row, then 2 | N 1,1 · J not captured | N 1,1 · J **3** | N 1,1 · J old row, then 1 | N **2,2** · J 2 | N **2,2** · J 2 |
| 15 Load again (busy, then rows) | N busy, 1 · J "0 items", 1 | N busy, 1 · J "0 items", 1 | 1 | 1 | 1 | 1 | 1 |

What it says:

- **No backing is clean under both, and neither is Windows.** Every one, Windows' own included,
  reads your row twice under JAWS after a re-sort from a menu (12): JAWS reads the row as the menu
  closes, and the sort moves it. That's P4, and it's native. Windows' own controls are worse than
  ours in places: NVDA reads a row twice on arriving (as #800's comparison found), NVDA's say-line
  reads a neighbour after rows come or go above (#856), and the list box reads a growing row for
  every piece.
- **Rows as objects** fixes #800 (11) without #647's double read on arriving (1), makes rows going
  above you silent with say-line still right (3), and from run 2 gives NVDA's say-line the new text
  of a held row (4, 5). It's the only backing with no extra read in steps 1 to 11 under both, in both
  runs. Its gap, as every list box's: JAWS reads the list box's own text for say-line, and on coming back
  from a dialog or menu, which is held while you're on the row, so JAWS gives the old text until you
  move. And it needs P5's report when rows above go (the acceptance test below).
- **The virtual list view** is the only backing whose say-line is new under both after a quiet
  change (4, 5) with nothing spoken. But every change in the number of rows makes Windows' list view
  report the whole list again, and NVDA reads your row twice (1, 2, 3, 7, 13), in both runs.
- **The data view** on Windows needed the inner-window fix: without it (run 1) NVDA read the window's
  class name on arriving and no row after a menu or dialog; with it (run 2) it read like rows as
  objects, with NVDA's say-line new and JAWS's old after a quiet change. "Announced" is silent: wx's
  generic data view sends no name change. One run with the fix isn't enough to rely on.
- **The list view** reads your row twice under NVDA after a dialog (13), and on arriving in one run of
  two; deleting your row reports focus on the wrong child id (CI); it's silent on a Mac and Linux.
- **Results that changed between runs** (each a bug until explained): the list view's arrival (1, 2)
  and Windows' own controls after the dialog (13). Both look like NVDA's race between the list's
  focus report and the row's (#800's comparison), but that isn't shown yet.

### On CI: what each backing tells the platform

Windows: WinEvents per step (`tools/listproto/report.py`): F focus reports on rows, S selection, N
name changes, L the list itself focused, and what say-line would read (the object the last focus
report pointed at, asked afterwards: ok, stale, WRONG). The rows-as-objects column's WRONG is the
measurement's limit, not the backing's: asked again by child id it resolves to whatever row has that
number now, where NVDA keeps the object it got (the VM shows the right row). The data view's
arrive and dialog WRONG mean only the list itself was reported focused, with no report on a row;
with the inner-window fix NVDA asks the list which row has focus, and read the right one in run 2.

| Step | List box | Rows as objects | List view | Virtual list view | Data view |
|---|---|---|---|---|---|
| arrive | F1 L, ok | F1 L, ok | F1 L, ok | F1 L, ok | F0 L, WRONG |
| load | F1 S1, ok | F1 S1, ok | F1 S1, ok | F1 S1, ok | F1, ok |
| add-above | F1 S1, ok | F1 S1, ok | F1, ok | F2 S1, ok | F1, ok |
| remove-above | F1, ok | F0 | F1, ok | F2 S1, ok | F1, ok |
| status | F0, stale | F0 | F0, stale | F0, ok | F0, ok |
| stream | F0, stale | F0 | F0, stale | F0, ok | F0, ok |
| announced | F1 S1, ok | F1 S1, ok | N1, ok | N1, ok | F0 (no event) |
| filter | F1, ok | F0 | F1, ok | F1 S1, ok | F2, ok |
| sort | F1 S1, ok | F1 S1, ok | F1 S1, ok | F1 S1, ok | F1, ok |
| description, below | nothing | nothing | nothing | nothing | nothing |
| dialog | F2 S1 L, ok | F2 S1 L, ok | F1 N9 L, ok | F1 L, ok | F0 L, WRONG |
| yours-goes | F1 S1, ok | F1 S1, ok | F1 S1, WRONG | F1, ok | F1, ok |

macOS (VoiceOver's accessibility tree, `mac_a11y.focused_element`, the app made active):

| | List box (both) | List view (both) | Data view |
|---|---|---|---|
| What VoiceOver lands on | AXTable "Chats", 8 rows | an element with no name and **no rows** (wx draws it) | AXOutline "Chats", 8 rows |

Linux (Orca 46.1, real speech, `orca_run.py`):

| | List box (both) | List view (both) | Data view |
|---|---|---|---|
| Arrival | "table with 8 rows 1 column", your row, once | **nothing** (wx draws it; no ATK) | as the list box |
| Say-line after a quiet change | new text | nothing | new text |
| Re-sort, filter | nothing said; say-line right | nothing | nothing said |
| Menu closed | "table with 9 rows", no row (as NVDA's #800) | nothing | the same |
| Load again | nothing said | nothing | nothing said |

What's left to measure: Narrator (rows as objects have no UI Automation runtime id of their own);
JAWS's list view in steps 13 to 15 (its Speech History capture was cut short); Inspect's view of
which UI Automation proxy the list view uses; braille; a third run of each.

### Acceptance test of bld01 (independent, JAWS 2027 and NVDA 2026.2)

The `acceptance-tester` followed the build's guide on backings 2 and 1 under both screen readers and 5
under NVDA (61 checks, `testing\tcp\listcontrol\bld01\acceptance\results.html`). It found, beyond
the table above:

- **Rows as objects, Down after a row above yours goes: NVDA silent (7 of 8), JAWS twice (5 of 5).**
  With no focus report after the removal, the next focus report carries the child id your row had
  before, and NVDA drops it as a repeat. So rows as objects still need P5's report on renumbering;
  `steady-ids` is wrong for them. Fixed on the branch after bld01 (the backing no longer claims it);
  not yet heard.
- **Rows as objects under JAWS, a held row comes back old after a dialog (13) and a context menu (14).**
  JAWS reads the list box's own row text, which is held; NVDA reads the object's current name. The
  same on today's list box under both. A dialog or menu closing now writes the held row before
  focus comes back (proposal 1, approved for bld02).
- **Step 14 under JAWS:** the chat that went is read, then its replacement twice (Windows' list box:
  once). Varies between presses.
- **Loading (15):** NVDA never says busy (the list's busy state and description are there; NVDA
  doesn't speak them); JAWS says "0 items" and, started from the last row, reads the last chat three
  times. And while loading, accFocus still answers a phantom child 1 named "Loading chats…" in a list
  with 0 children: the empty-row answer from #648 should go when busy is the list's state.
- **The data view:** arriving, and after a menu or dialog, NVDA reads the list twice; after rows come or
  go above yours, Down lands on the wrong row (the current item stays at the old position): a plain
  bug in the backing.
- **The description (9)** isn't in Insert+Tab under either screen reader, on any backing or Windows'
  own; NVDA speaks it when focus comes back into the list.
- No screen-reader detection: properties are identical with no screen reader, NVDA and JAWS.

## Decision

**Chosen (2026-12-11), after bld01: backing 2, the list box with rows as objects** (`listbox-rows`):
wx.ListBox with each row an accessible object found by key on Windows, and the plain wx.ListBox on a
Mac and on Linux. The other open questions below stay open, with today's behavior in the meantime.

Made for bld02 on top of the choice:

- A row going above yours reports your row's new place once (P5), with rows as objects too
  (8878e9bb; bld01's acceptance test found Down silent under NVDA without it).
- A held row is written the moment a menu or dialog over the list closes, before a screen reader
  reads your row again (acceptance proposal 1): a dialog closing reactivates the list's window, and
  the row is written then, before wx gives the list its focus back; the last menu closing writes it
  after the menu's command has run (#826). While the list's window isn't the active one (a dialog is
  up) nothing is held at all.
- **Why the row came back old after the dialog in bld01** (found in the VM with the control's log,
  `LISTPROTO_LOG`): Windows sends a menu-open (WM_INITMENUPOPUP, which wx turns into EVT_MENU_OPEN)
  for every key that's a menu item's accelerator, Ctrl+D included, and the close comes only after
  the dialog the command opened has closed. So the menu hold (#826) held the rows rewritten under
  the dialog until focus was back on the list. Now a dialog taking the focus while a menu holds the
  list ends the hold, and the rows are written under the dialog. The app's own menu hold (#869) has
  the same exposure: every accelerator of a menu item counts as a menu opening.

Decided after bld02's acceptance test (2026-12-11), made for bld03:

1. **A held row is written when Windows' menu mode ends**, not when a drop-down closes: you've left
   the menu bar (Escape, Alt, F10, F10 then Escape included) or chosen a command, which has run by
   then. While menu mode is on, updates wait too (#826 widened to the menu bar with no drop-down
   open). The watch is a short Windows timer reading GetGUIThreadInfo's menu-mode flags; its tick
   comes after the menu's command, where a wx.CallAfter had come before it.
2. **A row object answers like Windows' own row:** an empty value (accValue), and a new object when
   the row is re-created (the list box rewrites a row by deleting and inserting it). With the old
   object kept, NVDA took an announced change for no change (step 6).
3. **A held row written after a command moved rows** is written by its key, at its new place.
4. **A re-sort that leaves your row where it was stays silent**, as now.

Decided after bld03's acceptance test (2026-12-12), made for bld04:

1. **An announced rewrite keeps the row's object, and is told as a name change on it.** This revises
   decision 2's new object per rewrite: with a new object, NVDA's say-line still held the old one and
   read "blank" (bld03, step 6). A rewrite that isn't announced still gets a new object, as Windows' own
   row does. **An announced change ends any hold on its row**: if the row was held showing what's now
   given (Ctrl+R's reset was held, then Ctrl+6 gave "needs you" back), the screen doesn't change, but
   the change from what was given before is told once, as a name change.
2. **Rows change live while a menu is open** (since changed: they wait, "While a menu is open"), as Windows' own list box does (bld03's step 14: JAWS read
   the chat that went, because we held the removal). `Policy.hold_during_menus` is now off by default;
   the menu hold (`hold.py`) is fed only under that policy. #826's safety moves to the command: the
   list captures the chat you're on as a menu starts (a drop-down, a context menu, a menu item's
   shortcut key, or Windows' menu mode), and a command asks `command_key()` for the chat to act on,
   not the row selected when it runs. A command finding that chat gone says so; it never acts on
   another.

### The command target, its own design (bld04's review)

The first cut kept the capture on the menu hold, and the review counted five local fixes to the hold
since its redesign, with two more cases found: a capture that outlived its menu (a menu shortcut's
close that never comes) and one that ended under a dialog the command opened (a command that asks
first then acted on the neighbour). So the capture is its own small state machine
(`listcontrol/target.py`, tested without a window in `tests/test_target.py`):

- **Captured** when a menu starts afresh: not a drop-down or submenu of the menu still open, or
  starting after the last menu was over (Escape, then Alt+F before the tick, captures again).
- **Lasts** until the command has finished: the list's next timer tick with no menu open and no
  dialog of the command's up (no other modal wx dialog, and on Windows the list's window active, which
  also covers a native message box). A dialog the command opens keeps it. Arrowing to another row
  ends it at once (no menu can be open then); the list losing the focus, or being emptied by a
  reload, doesn't. A command reads it as it runs, not from a CallAfter.
- **A held row** (since changed: it stays held, "While a menu is open") is written once a real menu (menu mode, or a context menu) is over: by the first
  update after it, usually the command's own (a context menu's runs inside PopupMenu, with menu mode
  already off), wherever that update puts the row; or at the capture's end if no update came. Later
  updates hold as usual. A menu shortcut key alone writes nothing.
- Where Windows' menu mode can't be read (Linux), wx's balanced menu-open and close say a menu is
  open, with a 60-second failsafe. **A Mac's menu bar wasn't watched** in the prototype: it sends
  menu-open with no close when it checks items. It is since #954 ("Who writes, selects and focuses").
  Context menus are watched everywhere.

### The menu hold, redesigned (after the third local fix)

Three rounds of local fixes to when a held row is written after a menu (114fa2c8, 74650ebe,
822b6c26) each found a new ordering case: the menu bar, F10 with no drop-down, a wx.CallAfter running
before the menu's command, menu shortcut keys that Windows announces as menus. By the project's rule,
the review stopped the patching. The hold is now one state machine (`listcontrol/hold.py`, tested
without a window in `tests/test_hold.py`):

- **Idle**, or **Menu** (updates wait, merged into one). It enters Menu on wx's menu-open (a drop-down,
  a context menu, or a menu item's shortcut key) or when Windows' menu mode starts (EVENT_SYSTEM_MENUSTART,
  hooked out of context in `listcontrol/menumode.py`, so a quick F10 then Escape isn't missed).
- It leaves Menu at the list's next timer tick once every menu and menu mode has ended (Windows delivers
  WM_TIMER only when no other message waits, so after the menu's command; the command's own update came
  while still in Menu and is merged, so the list is written once), when a dialog takes the focus (written
  under it), when a context menu returns (wx has run its command by then), or at the 60-second failsafe.
- Leaving writes what waited, and the held row too, but only after a real menu (menu mode or a context
  menu): a menu shortcut key alone doesn't end a hold.

### Step 14 under JAWS (a chat goes while a context menu is open)

Traced in the VM with the WinEvents a screen reader sees (`tools/listproto/vm/trace.ps1`):

- **Windows' own list box** removes the row while the menu is open: focus moves to another row then, and
  nothing is fired when the menu ends. JAWS reads the new row as the menu ends.
- **Backing 2** held the removal until after the menu (#826, so a command acts on the row you heard): the
  menu ended, JAWS re-read the focused row, which was still the chat that went, and then the change came
  about 50 ms later and was read again. The cause is ours: the hold. The release now happens the moment
  PopupMenu returns, a few milliseconds after the menu ends, which narrows the race but may not close it.
  Keeping #826's hold means JAWS may still read the old row first now and then; dropping the hold for
  context menus would match Windows' list box but loses #826's protection. A question for the owner if
  bld03 still shows it. It did; decided after bld03 (above): rows change live, and #826 is kept by the
  command acting on the chat captured as the menu opened.

### Your row goes and the next takes its place (bld04's NVDA fault, fixed in bld05)

bld04's acceptance test: with no menu open, your chat goes and the next row takes its index (so its
child id). JAWS reads the new row; NVDA on backing 2 says nothing, and its say-line reads "blank".
Measured for bld05 in the test VM (NVDA 2026.2, five runs each, all alike):

- **Events.** Backing 2 and the plain list box (wx's own accessible, `LISTPROTO_NO_ACC=1`) send the same
  ones: destroy child 3, focus child 3, selection child 3.
- **Plain list box:** NVDA reads the new row once, and say-line reads it. So NVDA does read a focus report
  that repeats the last child id. The fault is in how the rows-as-objects accessible
  (`backings/accessible.py`) answers for that child just after the delete, not in the reports.
- **Two patches that were tried, now off** (`LISTPROTO_GOES`, kept for measuring):
  - A focus report on the list itself. Windows delivers it after the list box's own reports, on
    whichever side of the delete it's sent. A name change keeps its order; a focus report doesn't. NVDA
    acts on the last focus report of a burst, so it said only "Chats, list", and say-line said "Chats".
  - The list, then the row again 100 ms later. NVDA read the new row, but steps 14 and 23 to 25 gained
    "Chats, list" and the row a second time while the context menu was still open. It was also the
    third local patch on this symptom.
- **The cause, in NVDA's source** (`NVDAObjects/IAccessible/__init__.py`, `isDuplicateIAccessibleEvent`,
  release 2026.2). NVDA drops a focus report as a repeat when its window, object and child id match the
  ones its focus came from. It never does that when what it holds is a simple MSAA child (child id above
  0), "as a childID could be reused if an element was deleted". Backing 2 answered `accChild(n)` with a
  row object, which NVDA holds with child id 0, so the report on the reused child id was a "repeat" and
  dropped. NVDA kept the gone row's object, which then failed (say-line "blank"). The plain list box's
  rows are simple children, so its report was read. bld01's finding (rows going above yours needed a
  report at the new child id, or the next Down was dropped) is the same cause.
- **The fix** (`accessible.ListAccessible.GetChild`): accChild no longer hands out row objects, so the
  rows NVDA takes from focus reports are Windows' own simple child ids, as on backing 1. accFocus still
  answers the focused row as an object (#800: NVDA reads the row after a menu closes). A row's name, asked
  by child id, is its text as last given, so say-line stays right while a change is held. No extra
  reports. Backing 2 keeps its name; its rows are objects only where accFocus answers.
- **Tried first:** accFocus answering the row's child id too. NVDA then followed it from the list's
  focus report and took the list box's own report on the row as well: your row was read twice on Tab
  into the list (step 9) and after the Columns dialog (step 13), as on Windows' own list box.
- **Measured on the fix (NVDA, the test VM):** your chat going, read once and say-line reads the new
  row, 5 of 5, and 4 of 4 in a second run; guide steps 1 to 25 word for word as bld04; step 26 now as
  the guide says. Steps 14 and 23 to 26 five times, twice: the same each time, as bld04, except one
  run of step 24 in ten that read the new row a third time while the View menu was open. It didn't
  come back in 34 more runs of step 24 with the WinEvent trace, including 26 that moved when the menu
  opened against when the chat went, in steps down to 20 milliseconds; each of those showed one
  list-box focus report for the new row. It's open, and noted in bld05's guide.
- **JAWS 2027 on the fix** (the test VM, Speech History): guide steps 1 to 26 and the repeat runs
  as bld04, except step 26 (now as the guide says) and two wording changes JAWS makes on its own
  timing (step 12's "Leaving menus", step 6's "3 of 8" said a moment later). Your chat going, with
  no menu or just after a context menu closed: the new row twice and "3 of 7", as bld04, and
  say-line gives it.
- **bld04's off-script checks under NVDA** (the Columns dialog, About, the Backing menu, Alt+Tab away
  and back, Ctrl+9 twice, Shift+F10, Hide on a chat that stays, the held reset) and the Tab walk: as
  bld04.

## Recommendation (as made before the decision)

**Recommended: the list box with rows as objects** (`listbox-rows`): wx.ListBox everywhere, with
the contract in `AccessibleList`, and on Windows each row answering screen readers as an object of
its own, found by key.

Why, against the criteria above:

1. **Reads.** It's the only backing with no extra and no missing read under both JAWS and NVDA from
   arrival to a menu closing (steps 1 to 11), in both runs, and it reads the row after a menu under NVDA (#800,
   #854) without bringing back #647's double read on arrival. Its remaining extra reads are ones
   Windows' own controls have too (12, and 14 under JAWS).
2. **Fresh on request.** Right after rows come or go and after sorts and filters. Not after a quiet
   change to the row you're on: that's held, and JAWS's say-line gives the old text until you move.
   This is #851's trade-off, unchanged; the alternative is announcing such changes (`announce`), which
   is a policy choice per list (question 2).
3. **Standards.** The list and rows answer role, name, state and location as a list box's do; the
   row object is a standard MSAA object returned from accFocus (and from accChild until bld05; see
   "Your row goes and the next takes its place").
4. **Every platform.** It's NSTableView on a Mac and GtkTreeView on Linux, both read (the row
   objects are Windows-only). The list view is silent on both.
5. **Ours vs native.** The control is Windows' own list box; what's ours is the accessible over it,
   about 150 lines, which we have today in another form (`ListAccessible`). Under NVDA, say-line gives
   a held row's new text (run 2), through the row object's name (question 4).
6. **Cost.** The app's lists are list boxes now, so the migration changes how they're written, not
   what they are, and nothing changes on screen (no visual probe changes expected).

**Runner-up: the data view**, once its inner-window fix has more runs behind it: native on a Mac and
Linux, and in run 2 it read like rows as objects under NVDA. Against it: it's wx-drawn on Windows
(how it looks, High Contrast and type-ahead are wx's), "announce" needs a name change we'd send
ourselves, and JAWS's say-line is old after a quiet change too.

**Worth keeping in mind:** the virtual list view is the one backing that keeps say-line right
through a quiet change with nothing spoken, under both. If, for the messages list in particular,
a stale say-line on a growing reply matters more than NVDA's double read on arrival, a Windows-only
list view for that one list (with the list box elsewhere, and on a Mac and Linux) is the
alternative. That's question 3.

**Not recommended:** the list view (double reads after a dialog, silent on a Mac and Linux), today's
list box without row objects (#800 stays).

## In the app

Brought in by the first pull request of the migration (#937), from the prototype's backing 2 only:

- `thechatplace/list_model.py`: `Row`, `ListState`, `Landing`, `Plan` and `plan`, as in the
  prototype, plus `unique_keys` for lists whose items can repeat a key. No wx; tested in
  `tests/test_list_model.py`.
- `thechatplace/list_target.py`: the command target (`CommandTarget`), as in the prototype. No wx;
  tested in `tests/test_list_target.py`.
- `thechatplace/ui/list_control.py`: `AccessibleList` and `Policy`, with the list box itself as
  `_ListBox`. Rows are found by key through a map, never by scanning (R13): a screen reader's
  question about a row costs nothing however long the list. On Linux a row's `description` goes
  where Orca reads it, after the row's text.
- `thechatplace/ui/list_accessible.py`: the MSAA accessible on Windows, with bld05's fix
  (`GetChild` leaves rows as child ids; accFocus answers the row as an object). Every answer checks
  that the list box is still there: a screen reader can hold a row after its dialog has closed.
- `platform_paths.py`: `list_box_item_rect`, `in_menu_mode` and `watch_menu_mode` (the prototype's
  `menumode.py`), as OS calls belong there.
- Window tests, with the prototype's contract tests that apply, in `tests/test_list_control.py`.

Left out, on purpose:

- **The menu hold** (`hold.py`, `Policy.hold_during_menus`). #826's safety is the command target. The
  control does hold rows while a menu is open since #954, more simply ("While a menu is open").
- **The other backings** and the prototype's measuring switches (`LISTPROTO_GOES`,
  `LISTPROTO_NO_ACC`, `LISTPROTO_LOG`).
- **Menus are opt-in** (`Policy(menus=True)`): only a list whose menus' commands act on its row
  watches menus (a timer, wx's menu events on its window, and Windows' menu-mode hook). A dialog's
  list doesn't need them. The session list, Express and the messages list will turn them on.

Added with the session list (#954):

- **`focus_on(key)`** and **`remove(key, focus)`**: the focus into the list on a row, and a row
  out with the focus into the list after. See "Who writes, selects and focuses" below, which
  replaces #933's 150 ms wait and the order "focus, then select" this pull request first had.
- **`menu_choice(menu, position)`**: a context menu whose choice the window runs after it closes
  (`GetPopupMenuSelectionFromUser`), with the chat captured for `command_key` until the list's next
  tick.
- **`renumber="silent"`** (the session list): rows gone from above yours report nothing, as Windows'
  own list box does. Rows come in above report your row once ("A row coming in above yours" below). The owner's decision, 2026-12-21, in place of P5's report there. Known, and the
  same with Windows' own list box: a screen reader that keeps the child id it was last given (NVDA's
  say-line) can get the next row until you arrow; one that asks the list for its focus gets yours.
- **`focus_when_ready()`**: the app's own move into a list that may be loading. See "The focus and a list
  that's loading" below.
- **`report_empty()`**: #649's focus report on an emptied list's empty row, through
  `NotifyWinEvent` (#942).
- The session list's own #869 menu hold is gone: the control waits for menus itself ("Menus", below).

Added with Express and a chat's messages (0.6.9), which are one list box:

- **`switch(state, rows, landing)`**: the list becomes another one in place: a chat's messages,
  another chat's, Express. Its label and state change before its rows (#824), the rows are written at
  once, and one report is made, on the row landed on. With `busy_text`, there are no rows until the
  next `update`. Nothing given for the last list is written after it. After a menu over the list
  (opening a chat is often a menu's command) it waits with everything else, so the row a screen
  reader reads as the menu ends is still there.
- **`update(..., fresh=True)`**: every row written at once, one report on yours: for other columns, tool
  activity shown or hidden, and Settings' whole messages, where most rows change or come and go.
- **`on_ready`**: the window's own work once a busy list's rows are in. It brings the focus itself
  (`arrival.land`), after hiding what you came from.
- **`Policy(steady_description=True)`**: a chat's state is the description and changes with every turn. On
  Linux, where ATK tells Orca of each change, it waits while you're in the list, as
  `a11y.set_list_state` had it.
- **An update that fails part way** leaves no row anyone's, and the next one writes them all.

How the two lists use it:

- **A message's row key** (`MainFrame._row_keys`) is its own key, numbered where several messages share
  one (text either side of a tool call). A queued or steered message's own key is its place in the
  queue, which the next one takes as it goes, so its row is known by its words. A menu opened on a
  queued message that's sent meanwhile acts on nothing, not on the one that took its place.
- **What's heard**: a reply growing under you is held until you leave it or its turn ends (#851). Any other
  change to your row is announced: the finished reply, its first line, what became of a queued or
  steered message. In Express, a change of status is; a clock tick, or a working chat's next line,
  isn't. Rows gone from above yours tell nothing (`renumber="silent"`), as in the session list.
- **A queued message you're on** stays your row as it's sent and as the chat gets it (#822): the landing.
- **A line in place of messages** ("No messages yet.", why a chat can't be read, "No session loaded.")
  is a row, there to see and read again, but not one of the chat's: a command on it says no message is
  selected. "Loading messages..." isn't: it's the busy state.
- **A row and its name are one text**, also past `ROW_LIMIT`, where both end in "…"; the name used to go on.
  Enter reads the whole message.

### Who writes, selects and focuses (#954)

The order of selecting a row and focusing the list was changed four times on the session list's
paths (#830, #933 twice, #954), each time at one call site, with the others left as they were. So
the order is no caller's business now. **Callers say which row. The control decides when the row is
written, when the selection and the focus move, and what's reported.**

What a caller may do: `update` (the rows, always with their true text, and which row's change should
be heard), `focus_on(key)`, `focus()`, `remove(key, focus)`. Never the list box's own
`SetSelection`, `SetString` or `Delete`.

What the control does:

| | The list has the focus | It doesn't |
|---|---|---|
| Your row's text changes | Held until you leave the row or the list, or a menu is over; or announced once, if the caller says so. A sort that moves your row brings its new text: it reports your row once anyway | Written at once, nothing reported |
| The selection moves | One report, on the new row | Moved at once, no focus reported; one selection event if it's another chat now. GTK's cursor goes with it (#830) |
| Rows go from above yours | Nothing on the session list (`renumber="silent"`), until a moment after a menu ("Menus"); else one report at its new place | Nothing |
| Rows come in above yours | One report, on your row at its new place | Nothing |
| A menu is open | It all waits until a moment after the menu ("Menus") | The same |
| The focus arrives (`focus_on`, `focus`, Tab, a dialog closing) | Nothing: it's here | The list's own report only: the list, then your row, as for any Windows list box |

So "select, then focus" is always right, whichever call does which part: what's done before the focus
arrives is silent, and the arrival reads the row once, with its text as it is now. Nothing is held
while the list doesn't have the focus, so nothing has to be written as it arrives.

**How it's silent on Windows** (`platform_paths.list_box_unheard`). A list box reports focus on a row
it selects even without the focus, and wx selects the selected row again when it rewrites it. Measured
in the test VM (2026-12-20, wx 4.3.2), focus reports on rows only, 0 being the list itself:

| | Reported |
|---|---|
| Select or rewrite, no focus | the row |
| The same, with the list counted as not visible (WM_SETREDRAW to DefWindowProc) | nothing |
| The same, with the focus | the row, either way |
| Focus arrives | 0, the row |
| Focus arrives, then select | 0, the old row, the new row |
| Focus arrives, the row written or selected in the list's focus event | 0, the row, the row |
| Select or write unheard, then focus arrives | 0, the row |

Two things follow. Writing a held row as the focus arrives can't be done without a second report, which
is why it's written before. And with the focus the hold is still needed: the same trick doesn't work
there. No show or hide is reported, and nothing changes on screen; the list is shown again and repainted,
its scroll bar too, even if something fails inside. The trick drops the selection event with the focus
one, so the control sends that itself when the selected chat changed. `tests/test_list_control.py` checks
the exact reports for every kind of change, so a Windows or wx that behaves differently fails there.

**A Mac's menu bar** (#826). A Mac says a menu is opening, sometimes only to check its items for a key,
and never says it closed. So menu-open captures your chat, and whether a menu is still open is read from
AppKit's run loop, which is in its event-tracking mode while one is (`in_menu_mode`). Nothing says
whether a menu's command or the list's next tick comes first once it closes, so a capture lasts 0.3
seconds more (`MAC_MENU_GRACE_S`), counted from the first tick that finds no menu and no dialog up: counted
from the last tick that saw one, a stall longer than that ended it before its command. Another menu in
that time captures afresh, and arrowing ends it, as does the app moving you (`focus_on`). A key the window
takes itself (Enter, Delete) is about the row you're on, whatever is captured (`_session_command_key`).

**Menus** (redesigned 2026-12-21, after JAWS failed two steps on 2e8faacf). From the moment a menu starts
until 80 ms after Windows says it has ended (`MENU_END_REPORT_MS`), the list box doesn't change at all: no
create, destroy, focus, selection or name events (`_holding`). The newest rows wait (`_under_menu`), with
any landing and announcement asked for, and the menu's command's own update with them. Then one write sends
whatever the net change needs (`_after_menu`): what waited, and, if your row's number is still not the one
last reported (rows went from above it, which reports nothing), focus on your row where it is now. The
command acts on the chat you opened the menu on (`command_key`).

- **A held row stays held after a menu** (changed 2026-12-24 for 0.6.9), unless what waited moves you or the
  rows above yours, which reports your row once anyway, or its change is announced. Until then every menu
  ending wrote it. Since #954 that came after the screen reader had read the row as the menu ended, and
  Windows can't write the selected row without reporting it, so NVDA read the row twice whenever its age had
  changed since you came to it (21 of 420 menus in a trace on CI, all from this). A held change is one the
  list's owner has said isn't to be heard (R4), and the row's name is its newest text all the while.

- **Why the list must not change.** As a menu ends, JAWS reads the row it held before the menu, by its child
  id. Anything written between the menu's start and its end, or between wx's menu-close and Windows'
  menu-end, gave that id to another row: JAWS read the neighbour (a chat above yours gone, your row rewritten
  at its new place), or "No selected item" (your old number past the end, with Rename's dialog then up). Both
  JAWS failures on 2e8faacf had this one cause: the list was written at wx's menu-close, before menu-end.
- **What counts as told.** `told_index` (the index your row was last reported at: an arrival, your own move,
  or a report of ours) changes only for reports made outside menu mode. One made in menu mode isn't the one
  a screen reader has afterwards, since it goes back to the row it held before the menu.
- **The 80 ms** is a margin measured in the test VM: JAWS and NVDA act on Windows' menu-end, and the write
  must come after they've read the row. Nothing Windows sends says a screen reader has finished. Each menu
  end restarts it (a context menu's command runs as `menu_choice` returns, and Windows' menu-end can come
  later).
- **Cut short.** A dialog the command opens takes the focus: what waited is written at once, unheard, and
  coming back to the list reports your row where it is. The same if the window loses the activation.
  Rename's dialog over the list is the case that read "No selected item".
- **Only Windows waits the 80 ms.** On Linux and a Mac what waited is written at the list's first timer
  tick with no menu open.
- **Accepted:** your own row going under a menu reads the gone chat as the menu ends, then the row you land
  on, as main did. NVDA reads your row twice when it moved (once as the menu ends, once at its new place).
  JAWS does too (bld04). Kept for 0.6.9: written under the menu, or not reported after it, JAWS goes by
  your old number and reads another chat. Windows' own list box read once in the same check, but with you on
  its last row, where the old number is past the end.
- **Known, filed separately:** after a chat above yours goes with no menu open, the next context menu's
  close reads the old neighbour before correcting itself. Reporting your place before the menu opens was
  considered and not done.

`UNDER_A_MENU` in `tests/test_list_control.py` checks the exact events with a real menu: nothing of any
kind from the list between menu start and menu end, then exactly the expected reports. The speech steps
(`tools/orca_speech.py`, which NVDA runs too) change the list about 0.6 s after the Applications key,
Rename and the menu bar, and refuse the neighbour.

**A dialog that changes your row** changes it before it closes (Remote Control, #920:
`_choose(before_close=...)`). Changed after, the focus came back to the old text, then the new was read.

**A row coming in above yours** (F5 with a new chat sorted first) reports your row once, at its new place.
Windows' list box moves the selection with its row but leaves the caret, and with the focus in it, the caret
can't be moved without a report (measured in the test VM, 2026-12-21: not while it's counted as not visible,
nor after WM_KILLFOCUS to the list box alone; LB_SETCARETINDEX does nothing). So your row is selected again,
which brings the caret along and reports it. Leaving the caret behind, unreported, was built and taken out
the same day: the dotted focus rectangle sat above the highlight, a letter key searched from the old row, and
the control had to handle the arrow and page keys itself. That was worse than hearing your row once more. A
row going from above needs none of it: the caret stays with your row (`_delete`), and Windows' keys go on.

**The focus and a list that's loading** (approved 2026-12-21; `ui/arrival.py`). The messages list had no rows
while a chat loaded, and the focus went there first. Windows' list box reports focus on row 1 of an empty
list as the focus arrives, and nothing stops it (not WM_SETREDRAW, nor keeping WM_SETFOCUS from it without
losing its focus rectangle). A screen reader that asked late found the first message there, and read that
before the one you landed on, or twice. Leaving the empty row unnamed and waiting 0.25 seconds covered most
of that, and is gone. The rule now depends on who moves the focus:

- **The app moves it** (a chat opened, Ctrl+4 back from Express's note, a notification, a link, Find in All
  Sessions): the focus stays where it was. The chat is read, its rows go in unheard with the right one
  selected (the message found, the one you were on, or the newest), and then the focus goes to the list:
  one report. A failed read or an empty chat lands on the line that says so.
- **You did something else meanwhile**: a key other than a modifier, the focus somewhere else, a menu or
  dialog open, or the window left. The focus isn't moved. Another chat opened takes over from the first.
- **The exception: you're in the reply box** (or anything else in its panel) as another chat opens, which
  can happen by itself: a new Codex chat opens when it's ready, while you type in the one before. The focus
  goes to the messages at once, as it always did, and you're in the loading list. The box is the new chat's
  from that moment, so waiting left what you were typing going into the wrong chat, for Ctrl+Enter to send
  there, or lost if the new chat has no reply box. What you'd typed is the old chat's draft.
- **What you're on goes with the old view** (Express's note, a read-only chat's note): it stays until
  the chat is read, then the focus goes to the messages whatever you pressed there, and it's hidden.
- **Another window or a dialog is in front** and the focus would come back to one of those two: the window
  remembers what last had the focus (`_last_focus`; `FindFocus` says nothing then), leaves it shown, and
  sends the focus to the messages as you come back, before wx gives it to the old place.
- **You move in yourself** (Tab, Ctrl+2, Alt+M): you're in an empty list whose state is "Loading
  messages…". Rows that arrive just then wait for a timer started as your focus arrived (`SETTLE_MS`).
  Windows delivers a timer only when no other message waits, so its firing says the arrival was dealt with,
  and the first row can't be read for it. Rows that come later wait for nothing. In a dialog that has just
  opened, NVDA reads the dialog first and the row after that timer, about 0.25 seconds after the focus came
  (Connected Tools, whose tools can be read at once: the first was read twice, #861). So while a screen
  reader is still asking about the list and hasn't read the empty row, the rows wait a little longer, a
  second at most. NVDA asks the empty row's description only as it reads it, which is what says it has.
- **JAWS and a row that comes to a list you're already in** (0.6.9). JAWS read Connected Tools' first tool
  three times (bld03, bld04). A probe of 12 versions of the dialog (Dec 25, JAWS 2027.2610, 3 tries each)
  showed what does it: selecting the first row while the focus is already in the list. All three readings
  followed that one step. Slow or quick tools, side scrolling, the buttons and Details, and the app's own
  accessible answers made no difference. A "Reading..." row was read, and then the tool twice; landing on the
  second row, once. Windows' own list box, filled the same way, once: not explained. With the focus elsewhere
  until the rows were in, once. So the dialog opens with the focus on Close, as in the probe, and it comes to
  the list after its rows (`focus_when_ready`). The Chat Place says "Reading this chat's connected tools..."
  itself if they take longer than `SAY_LOADING_MS`. Waiting in Details instead, with that as its text, was
  tried (bld05): with quick tools, Orca read Details late, when its text was the first tool's, and then the
  tool in the list. Not on a Mac, whose buttons take the focus only with Full Keyboard Access on: the focus was
  elsewhere in the dialog, and someone who had chosen to be there was taken to the list (a Mac's tests, Dec 25).
  There the focus goes to the list at once, as it did. If you go to the list yourself while it's empty, JAWS may still read it three times.
- **A screen reader held up for longer than that** (0.6.9). NVDA had been told of the empty row, asked its
  state, and then did nothing for 5 to 7 seconds; by the time it read the row, the chat's first message was
  there, and it read that and then yours (9 of 35 in bld04; every time on CI with NVDA stopped for 3 seconds
  at that point). Waiting longer would keep the messages from everyone. So once the rows are in, child 1 goes
  on answering as the empty row until it has been read, you move there, or 15 seconds pass
  (`keep_empty_row`): NVDA says "Loading messages…" and then your message. Not if the first row is yours.
- **You were in the list all along** (Enter on a chat in Express, Ctrl+4 from its list): nothing arrives, so
  nothing waits; one report, on the row landed on.
- **On Linux, in the list as its rows come**: GTK reports its cursor on a row's accessible, made only when
  something asks for that row. Nothing has for rows this new, so Orca heard only that the selection changed
  and read nothing. The row is asked for, then the cursor put on it (`gtk_a11y.report_row`): one report.

A load over 0.4 seconds is announced, "Loading messages…", once, if you're waiting to be taken there or are
in the list and haven't just read it there; never for a chat already read. Opening another chat drops rows
that were waiting, and its own read starts at once.

It's the list control's busy state: `set_busy` or `switch`, `focus_when_ready` for the app's moves, `focus`
for yours, and any `update` ends it. The main window holds the whole of a chat's read back for `Arrival`,
not only its rows, as what it says of the chat ("Loaded ...") comes after them.

Rows written while you're elsewhere are unheard there too, focus and selection both; the selection event
comes with the control.

Still not there:

- **A row description on a Mac** (VoiceOver). Nothing needs it: a sent or queued message says so in its
  text. (`mac_a11y.set_row_text` isn't needed for the messages list either: its rows are never held
  there, so what's drawn is what's read.)
- **The caret trick's cost.** A row going above yours rewrites every row below it, to keep
  Windows' caret on yours (R13). Fine for dialogs; to be timed with the messages list's thousands
  of rows, with a test.

## Migration plan

One pull request per list, so each issue it settles points at one change (the owner's choice,
2026-12-18). Lists are combined only where they're one widget or one dialog's code, which can't be
moved apart. Everything ships in 0.6.8. Each pull request: the list on `AccessibleList`, named by
its label alone with any count, state or hint in its description (#797); a placeholder row becomes
`set_busy` or the empty text; its hidden-window tests on `fake_env`; an Orca step for its key path;
the visual probe where its surface changes; a JAWS and NVDA walk in the test VM; release notes for
what people will notice; the issues it settles cited in the pull request and closed by it.

Quiet dialog lists come first, the big three last; the order within each group is by risk.

| # | List (where) | What it needs | Settles |
|---|---|---|---|
| 1 | Find in All Sessions' results (`FindResultsDialog`) | The module itself; static rows by index; Enter by key; the summary moves from the name to the description | #797 (its "Results. summary" name) |
| 2 | Connected Tools (`ConnectedToolsDialog`, Claude and Codex) | `set_busy` for "Reading this chat's connected tools...", which today is a row read and then replaced; the none-set-up line (#746) and a failed read as inert rows; rows keyed by tool name (`unique_keys`); Reconnect and Turn Off as row updates, announced when you caused them in the list (not Turn Off for New Chats, which says so itself). **Done in 0.6.9** | #861 (#775 is only with #729's hidden button) |
| 3 | Ask Aside history (`AskAsideDialog.history`) | "None yet" placeholder row becomes the empty text; the list grows by appending | Its placeholder row, read as a row (R7) |
| 4 | Lists (`ListsDialog`: each `ListsPage` and the Kinds list) | One dialog, so one pull request; live from the open chat (`fill(keep=...)` becomes `update`); close-back writes nothing (#828) | #828, the Kinds double read (0.6.7 bld04) |
| 5 | A subagent's conversation (`SubagentChatDialog`) | Live; Ctrl+T's whole rewrite becomes one `update`; its status leaves the name for the description (#797); its context menu through `popup_menu` with `Policy(menus=True)` | #797 (its name) |
| 6 | The Columns dialogs (`SessionColumnsDialog`: Session List, Express and Message List Columns) | One class, two lists (Available, Shown); rows by column id; Move Up and Down as re-sorts; nothing rewritten under the dialog in the list it changes (P3) | #820 (which list's columns open, decided with it) |
| 7 | Filter Sessions (`filter_dialog.CheckedList`) | Check boxes: `Row.checked` and an `on_check`, and a checked list backing (today Windows' list view with check boxes, CheckListBox elsewhere); decide whether it stays a list view on Windows | #873 (VoiceOver and Orca, with its own fix) |
| 8 | Export Chats' and Restore's chooser (`ChatChooserDialog`) | One class for both; Space marks a row chosen: a state change on the row, not a rewrite. **Done in 0.6.9**, with the row's own text still saying Export or Skip (#450): one announced change | #493 (the chooser half) |
| 9 | Prompts (`PromptsDialog`) | "Prompts, N" leaves the name (#797) | #797 (its name) |
| 10 | Customize Keyboard Shortcuts (`KeyboardShortcutsDialog`) | "Commands, N" leaves the name (#797); a changed key rewrites its row, announced | #797 (its name) |
| 11 | Chat permissions (`ChatPermissionsDialog`) | "Allowed for this chat, N" leaves the name (#797) | #797 (its name) |
| 12 | Manage Groups (`ManageGroupsDialog`) | Rename and delete as updates by key | |
| 13 | Command picker (`CommandPickerDialog`) | "Commands and skills, x of y" leaves the name (#797); typing filters: a filter change | #797 (its name) |
| 14 | GitHub repositories (`GitHubRepoDialog`) | "Repositories, x of y" leaves the name (#797); loads: `set_busy` | #797 (its name) |
| 15 | About You (`AboutYouDialog`: Kinds and Items) | One dialog, two lists; "<kind>, N" leaves the name | #797 (its name) |
| 16 | Relay targets (`RelayDialog`) | Static | |
| 17 | Model details (`ModelDetailsDialog`) | Static | |
| 18 | Chat Options' more folders (`ChatOptionsDialog.folders`) | The "no more folders" row becomes the empty text | |
| 19 | Usage and Properties (`LinesDialog` and its two subclasses) | One class | |
| 20 | Sounds (`SoundsDialog.events`) and the sound tutorial (`SoundTutorialDialog.events`) | One file and the same event rows; two dialogs, but the same code | |
| 21 | Sound gallery (`SoundGalleryDialog`) | Static. **Done in 0.6.9** | #938 |
| 22 | Attachments (`main_frame.attach_list`) | In the main window, but quiet; Delete removes one: your row goes | |
| 23 | Express and a chat's messages (`main_frame.chat_list`, `express.py`, `message_rows.py`) | One widget for both, so one pull request: `switch` between them; `Policy(menus=True)`; `MessageRows`' held row, the queued tail and sent rows become rows and descriptions; "Loading messages..." becomes `set_busy`; the name becomes the label and the chat's state the description (#372, P2); Express's own order and re-sorts (#853) as `update`s; held rows while working. **Done in 0.6.9** | #803, #858, #807, #854, #856, #857 (Ctrl+4 into Express, Express Columns' OK), #863, #911, #800 (with 24) |
| 24 | The session list (`main_frame.session_list`), #954 | `Policy(menus=True)` replaces #869's menu hold and #826's capture; clock ticks are quiet changes; `_leave_list` becomes "your row goes"; Clear Filter and a hidden chat brought back as `update`s; Remote Control's change written once | #800 (closed by this, the last), #857 (three reads at start, Ctrl+4 back), #495, #920 |
| 25 | Remove the old helpers | `set_row_text`, `delete_rows`, `select_row`, `set_rows`, `ListAccessible`, `announce_list_emptied` and the list helpers in `a11y.py` that nothing uses any more | |

Issues in 0.6.8's read-twice set that a list move won't settle by itself, and where they go:

- **#801 and #862** (Shift+Enter's message window starts with "pane" or "Unavailable"): the
  formatted message window's web view taking focus before its page is ready, not a list. Checked
  with the messages list's pull request (23), since that's where Shift+Enter starts; if the list
  move doesn't change them, they get their own fix in 0.6.8.
- **#852** (Express's reply box hint not spoken): a text box's description, not a list. Fixed on
  its own, alongside 23 as it's Express's.
- **#493's second half** (between Back Up Now's passphrase dialogs the last message is read): focus
  returning to the main window between two dialogs, not a list; with 8 or on its own.

The order may change where a pull request finds the control needs something first; the table is
kept up to date as each one merges.

## Testing

In the app (from #937):

- **Windowless, everywhere:** `plan` (`tests/test_list_model.py`: every scenario's plan, random
  edits replayed as a backing would, landing rules) and the command target
  (`tests/test_list_target.py`, on a fake clock).
- **Windows, macOS and Linux, on CI:** `tests/test_list_control.py` builds the control in a real
  window: rows by key, held rows, announced changes, busy, menus and the command target, and on
  Windows the WinEvents sent for each (`tests/win_events.py`), what accFocus answers, and what a
  screen reader asking about the last focus report gets (`name_from_event`, as NVDA's say-line
  asks it). Each list that moves adds its own tests on `fake_env`.
- **Linux, on CI:** ATK names and descriptions (`atk` tests); real Orca's speech for each moved
  list's key path, as steps in `tools/orca_speech.py`.
- **macOS, on CI:** VoiceOver's names (`voiceover` tests); `tests/test_mac_voiceover.py` for each
  list's surface.
- **The visual probe:** each list's surface, unchanged unless its look changes.
- **The VM, by ear:** JAWS and NVDA, with real keys, each step at least three times (a result that
  changes between runs is a bug), compared with the build before the move. Then a Tab and
  Shift+Tab walk round every window whose list changes.

The prototype's measuring tools (`measure.py`, `orca_run.py`, `native.ps1`) stay on #875.

## Risks

- **The list view and data view read differently from a list box.** JAWS and NVDA say "list view" or
  "table", may read column headers, and handle type-ahead and Home/End their own way. That's a
  change people will hear, even where it's more standard.
- **wx's generic data view on Windows** depends on wx's own accessible, which wx maintains but few
  apps exercise with JAWS. A wx upgrade could change it. The contract tests catch that on CI.
- **A list box backing keeps its one limit:** your row can't change quietly, so it's held, and
  say-line is stale until you move (#851's trade-off) unless the change is announced.
- **Rows as objects** rest on how NVDA treats an object from accFocus and accChild; NVDA could change
  it. JAWS and Narrator must be measured with it (#800's open question).
- **Migration size.** The messages list and session list carry years of fixes; each moves only with
  its tests moved first.

## Open questions for the owner

1. **The backing.** Decided: the list box with rows as objects (see Decision), confirmed by ear
   on bld05 (2026-12-18).
2. **A change to the row you're on, by default.** Quiet (held on screen until you leave it; JAWS's
   say-line gives the old text meanwhile) or announced (read once, as Windows' own list box does)?
   Per list: for example, announce a chat's status change in Express (#855) but keep a growing reply
   quiet (#851)?
3. **The messages list's say-line.** Accept the held reply's stale say-line under JAWS, or use the
   virtual list view for that list on Windows only, and accept NVDA's double reads on arriving and
   when rows are added?
4. **Rows as objects' say-line under NVDA.** In this build the row object's name is the row's text as
   last given, so NVDA's say-line can be right while the row on screen still shows the held text.
   That's a name that differs from the text shown, for as long as the row is held (#799 asked for
   them to match). Keep it, or keep them always equal (say-line old under NVDA too)?
5. **Rows coming or going above yours.** Decided for the session list (2026-12-21, #954): a row going
   reports nothing, as Windows' own list box; a row coming in reports yours once, with the caret on it. As asked: Rows as objects make removals silent. Today's list box
   reports focus once at the row's new place (P5, approved after bld01). Keep P5 where row objects
   can't help (a row inserted above yours still moves Windows' caret)?
6. **Loading.** "Loading messages…" becomes the list's busy state and description, not a row; NVDA
   says "busy" and JAWS "0 items" before the rows. That replaces the "focus once the rows are in"
   wait (bld01 question 4). OK? The same goes for an emptied list (#649's report on a row that
   isn't there is replaced by the list's state).
7. **A re-sort from a menu reads twice under JAWS (P4), on every backing and Windows' own.** Leave it
   as native, or keep your row where it is on a re-sort (the list moves around you), which avoids
   the second read but isn't how native lists behave?
8. **Context menus.** Decided (2026-12-21, #954): nothing is read over an open menu, and a command acts
   on the chat captured as the menu opened ("While a menu is open").
9. **Narrator and braille.** Not run. Should Narrator be part of acceptance for this (rows as objects
   have no UI Automation runtime id of their own)?
10. **The migration order.** Decided (2026-12-18): every list in 0.6.8, one pull request per list,
    quiet dialog lists first (Migration plan).
