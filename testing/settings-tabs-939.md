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
5. **Alt+U on the Speech tab** (Remote Control's key, on the Claude tab): nothing happens and
   nothing is said. Focus stays put.
6. **Alt+M** (own messages) unchecks the check box, and again checks it.
7. **Ctrl+Tab, Ctrl+Shift+Tab, Ctrl+Page Down, Ctrl+Page Up, and Ctrl+1 to Ctrl+6** from inside a
   page: each says only the new tab ("Reading tab selected"; JAWS: "Reading Tab selected"), with
   no setting from the new page read first. Tab then goes to the page's first setting (NVDA adds
   "Reading property page").
8. **Tab round Chats and Claude** from the tab: every setting, OK, Cancel and the tab, in order.
9. **Saving.** On Speech, Alt+M; on Chats (Ctrl+3), Alt+F, Ctrl+A, type 7, Enter. Open Settings
   again: own messages is not checked, and Recent folders reads 7, so the keys reached the boxes.
10. **Lists** (main window): Ctrl+Tab goes to the next kind of list ("Auto Approvals") without
    stopping on the filter. Covered by the NVDA CI job's steps.

## Results, 2026-12-18 (PR #939's final code)

| Step | NVDA | JAWS |
| --- | --- | --- |
| 1 Open | Passed, says "Speech property page" | Passed; no tab name, as native |
| 2 Tab round Speech | Passed | Passed |
| 3 Shift+Tab | Passed | Passed |
| 4 Arrows | Passed | Passed |
| 5 Alt+U on Speech | Passed, silent | Passed, silent |
| 6 Alt+M | Passed | Passed |
| 7 Tab keys | Passed, tab only | Passed, tab only |
| 8 Chats and Claude | Passed | Passed |
| 9 Saving | Passed | Keys passed (7 saved, own messages unchecked); speech not read, JAWS's 40 minutes ran out first |
| 10 Lists | Passed (NVDA CI job) | Not run |

## Compared with Internet Options

- **Opening.** NVDA says "property page" and its name in both. JAWS names neither page on opening.
- **Ctrl+Tab.** In Internet Options the focus goes into the new page, and NVDA says "Security
  property page" and its first control; JAWS says "Security Page" and the control. Settings leaves
  the focus on the tab ("Reading tab selected"), and Tab goes into the page. This is a question for
  review, not a bug.
- **Labels that wrap** (Remote Control's check box on Claude) are read with their line breaks, as
  before the tabs.
