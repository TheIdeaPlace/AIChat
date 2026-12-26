# Settings in tabs (#939): keyboard and speech walk

How Settings' tabs were walked on Windows with NVDA and JAWS in the test VM, what each said, and how
that compares with a native Windows property sheet (Internet Options). Run it again after any change
to Settings' focus, tabs or page names.

## Setup

- The app from source in a test VM, with `tools/nvda_speech.py serve --root C:\vmtest\world` (the
  sample world the NVDA CI job uses).
- NVDA with its log at level 12 (speech), and JAWS in 40-minute mode, read through Speech History.
- Keys sent with real key presses, one batch per walk. The window is never brought forward between
  keys.

## Steps and what to hear

1. **Open Settings** (Ctrl+Comma).
   - NVDA: "Settings dialog, tab control, Speech property page, Announcements grouping, Full: read
     the whole reply radio button checked".
   - JAWS: "Settings dialog, Announcements Full: read the whole reply radio button checked, 1 of 3".
     JAWS doesn't say the tab's name here. It doesn't for Internet Options either.
2. **Tab all the way round the Speech tab.** Each setting once, then OK, Cancel, "Speech tab
   selected", and back to Announcements. NVDA says "Speech property page" as the focus goes back
   into the page; JAWS doesn't.
3. **Shift+Tab back** to Announcements: the same stops in reverse.
4. **Down Arrow, Up Arrow in Announcements** move between Full and Summary, one tab stop for the
   group.
5. **Another tab's setting letters on Speech.** Alt+K (Claude's task list): nothing happens and
   nothing is said. With the Automatic engine (Speaking rate unavailable), Tab to Read your own
   messages, press Alt+T (Speaking rate here; Remote Control on Claude) and then K alone: Alt+T
   goes to Windows notifications, K does nothing, and on Claude (Ctrl+4) Remote Control and the
   task list are as they were. (From there Windows meets Speaking rate's label first. The harder
   start, the last check box on Chats, where the search goes on past every control on the tab, is
   measured in `tests/test_settings_focus.py` rather than walked.)
6. **Alt+M** (own messages) unchecks the check box, and again checks it.
6a. **Tab letters** from a setting: Alt+R, Alt+H, Alt+L, Alt+A, Alt+U and Alt+S each go to their
   tab's first setting. NVDA: "Reading property page, Reading messages grouping, Open full
   messages… check box checked Alt+p". From the tab strip (Shift+Tab from Speech's first
   setting), Alt+R stays on the strip: "Reading tab selected Alt+r", as Ctrl+Tab does.
6b. **The same letter on another tab.** On Reading, Alt+M is Mark changed lines ("Mark changed
   lines with combo box"); on Speech it's Read your own messages.
6c. **Alt+F on Chats** puts the focus in Recent folders with its number selected ("selected 20");
   typing 7 replaces it. **Alt+E** presses Clear Recent Folders.
6d. **Two settings with one letter** (none in Settings today; the probe relabels Announce when any
   to share M, `dup_launch.py` in the walk's scratch folder): Alt+M moves to one, then the other,
   then back, and neither check box changes.
7. **Ctrl+Tab, Ctrl+Shift+Tab, Ctrl+Page Down, Ctrl+Page Up, and Ctrl+1 to Ctrl+7** from a
   setting (or OK or Cancel) go to the new tab's first setting, as in Internet Options. NVDA:
   "Reading property page, Reading messages grouping, Open full messages… check box checked".
   JAWS: "Reading messages Open full messages… check box checked". No other setting, and not the
   old tab, is said first.
   - Going back to a tab already visited lands on its first setting too, not the one it last had.
   - **From the tab itself, on Windows** (Shift+Tab from a page's first setting), the focus stays on the tab:
     "Reading tab selected" (JAWS: "Reading Tab selected"). Tab then goes into the page.
8. **Tab round Chats and Claude** from the tab: every setting, OK, Cancel and the tab, in order.
9. **Saving.** On Speech, Alt+M; on Chats (Ctrl+3), Alt+F, Ctrl+A, type 7, Enter. Open Settings
   again: own messages is not checked, and Recent folders reads 7, so the keys reached the boxes.
10. **Lists** (Tools, Subagents on a chat with subagents): Ctrl+Tab, Ctrl+Shift+Tab, Ctrl+Page
    Down and Ctrl+3 each land on the new kind's list, which names the kind ("List: Auto Approvals
    (0): list"), with no stop on its filter. They do so from the Kinds list and "Show items from"
    too.

## Results, 2026-12-19 (tab keys into the page; other steps from 2026-12-18)

| Step | NVDA | JAWS |
| --- | --- | --- |
| 1 Open | Passed, says "Speech property page" | Passed; no tab name, as native |
| 2 Tab round Speech | Passed | Passed |
| 3 Shift+Tab | Passed | Passed |
| 4 Arrows | Passed | Passed |
| 5 Other tabs' letters | Passed | Passed |
| 6 Alt+M | Passed | Passed (2026-12-18) |
| 6a Tab letters | Passed; the tab says its key, "Alt+r" | Passed; first setting, no page name or key, as for settings |
| 6b Same letter, other tab | Passed | Passed |
| 6c Alt+F, Alt+E | Passed, "selected 20", then 7 | Passed, 20 then 7 |
| 6d Two with one letter | Passed, both stay checked | Passed, both stay checked |
| 7 Tab keys | Passed, page name and first setting | Passed, first setting (no page name) |
| 8 Chats and Claude | Passed | Passed |
| 9 Saving | Passed | Keys passed (7 saved, own messages unchecked); speech not read, JAWS's 40 minutes ran out first |
| 10 Lists | Passed | Passed; the first Ctrl+Tab said "List: Auto Approvals" twice |

### Final commit, 2026-12-19 (setting letters left to Windows)

Steps 5, 6, 6a, 6b and 6c again, on the code as merged. Step 6d (a probe build) wasn't run again;
its code didn't change.

| Check | NVDA | JAWS |
| --- | --- | --- |
| Alt+R, H, L, A, U, S from a setting | Passed: each says "<tab> property page" and its first setting | Passed: each first setting |
| The same from the tab strip | Passed: "Reading tab selected Alt+r" and so on; Tab then goes into Speech | Passed: "Reading Tab selected" and so on |
| Alt+M on Speech, then on Reading | Passed: own messages unchecked; then "Mark changed lines with combo box" | Passed |
| Alt+T on Speech | Passed: goes to Windows notifications; on Claude (Ctrl+4) Remote Control still "not checked" | Passed, the same |
| Alt+F, then 7 | Passed: "selected 20", then "selected 7" | Passed: 20, then 7 |

## Compared with Internet Options

- **Opening.** NVDA says "property page" and its name in both. JAWS names neither page on opening.
- **Ctrl+Tab from a control.** Both go into the new page. NVDA says "Security property page",
  the page's text and the first control in Internet Options, and "Reading property page" and the
  first setting in Settings. From Cancel, NVDA also says "tab control" first in Settings (the pages
  are inside the tab control there), which it doesn't in Internet Options. JAWS says "Security
  Page" and the page's text in Internet Options, but no page name in Settings, only the setting.
- **Ctrl+Tab from the tab strip.** Both stay on the strip and say the new tab ("Security Tab",
  "Reading Tab selected").
- **Ctrl+1 to Ctrl+7** are Settings' own; Internet Options has none.
- **Tabs' access keys.** Internet Options' tabs have none, so there's nothing native to compare.
  Settings' tabs report theirs through the Windows tab control itself, and NVDA says it after the
  tab ("Reading tab selected Alt+r"), as it does a setting's.
- **Labels that wrap** (Remote Control's check box on Claude) are read with their line breaks, as
  before the tabs.

## Codex defaults and usage

With each screen reader, press Ctrl+Comma, then Ctrl+7. Listen for Codex and Include Codex chats.
Tab to Start new Codex chats read-only, then Remember the model and effort. Shift+Tab returns
to read-only. Alt+X goes to the tab from any page. Check each setting and cancel to verify the
changes are discarded. Repeat with OK and reopen to verify both choices were kept. Ctrl+6 still
goes to Updates. In New Session, choose Codex. Check that Read-only is selected. Choose a model
and effort, type a distinctive draft and verify it in the message box. Start a disposable chat
without sending a paid message. Open New Session again. While Codex is fetching models,
listen for the saved model followed by "remembered" and the saved effort. Start should accept
that selection even if the list fails to load. With a successful refresh the live name replaces
the temporary label. If you chose Codex's default during the wait, it stays selected. Switch
to API credits if available and verify the subscription choice has not selected a paid model.
Cancel. Press Ctrl+Shift+4, Alt+X with Codex enabled. With a signed-in account, listen for the
updated report and read the Codex limits. Signed out, expect a sign-in hint and any earlier
figures kept with their age. No new chat should appear.
