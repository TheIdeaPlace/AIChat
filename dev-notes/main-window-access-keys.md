# Main window access keys: one design for every state

For #795, with #830 (Alt+L lands on the open chat's row), #812 (Alt+A toggles in place; Stop when
nothing runs) and the status bar gap found by 0.6.7's acceptance test (#870, parked in #795's
comments). #618 (JAWS reads the status bar doubled) is in the same area and is covered where it
touches this.

This note is the design only. No app code changes with it. Nothing here is decided until the
owner answers the open questions at the end.

## Why a design

The main window's Alt keys had three local fixes in three builds (#785, #786/#792, #794), and a
fourth (the status bar, #870) was written and taken out again. Each fixed one key where one
path broke:

- wx gives an Alt letter to the dialog manager of the innermost panel. The reply area is two
  panels of its own (`own_reply`, `desktop_reply`), so from there Alt+L and Alt+M found nothing
  until `_access_key_from_reply_area` re-asked Windows' dialog manager for the whole window
  (#785).
- The status bar is the frame's child, outside the window's panel (`session_view`). No dialog
  manager is asked for a key pressed there, so every access key goes to the menu bar and beeps.
  The parked patch made it work by handing the key to the dialog manager *as if it came from the
  session list*.
- A hidden target (Your message in a read-only chat) isn't found, so the letter went to the
  messages list's type-ahead (#794); now `_says_no_reply_box` catches Alt+Y first, and the order
  of checks in `_on_char_hook` matters.
- The native behavior on a check box is to move focus to it and click it. #812 asks for Alt+A to
  toggle in place, like Ctrl+T.
- Alt+L arrives on whatever row the list was on, possibly one read as "not selected" (#830).

Each of these is a fact about *where focus is* deciding *which code answers the key*. The design
below makes the answer the same from everywhere in the window.

## 1. Inventory

From `thechatplace/ui/main_frame.py` (`_build_ui`, `_build_status_bar`, `open_session`,
`_show_no_session`, `_update_send_state`), `express.py` (`_express_arrive`,
`_express_build_note`), `commands.py` (`MENU_BAR`), `ui_text.py` (`SHORTCUTS`) and the README.
`tests/test_commands.py`'s `WINDOW_ACCESS_KEYS = set("lmydpoinera")` matches it.

### The keys and their controls

| Key | Control (label as written) | Kind | Parent | Where today's key goes |
|---|---|---|---|---|
| Alt+L | "Session &list:" before the session list | label | window panel | focus to the list, on the row it was on |
| Alt+M | "&Messages:", "&Messages in <title>:", "&Messages in Express:" before the messages list | label | window panel | focus to the list, on its selected row |
| Alt+Y | "&Your message (Ctrl+Enter sends):" before the reply box | label | `own_reply` | focus to the reply box |
| Alt+D | "Sen&d" | button | `own_reply` | focus moves to Send and it's pressed |
| Alt+P | "Sto&p" | button | `own_reply` | focus moves to Stop and it's pressed |
| Alt+O | "C&ommands..." | button | `own_reply` | focus to Commands, opens the picker |
| Alt+I | "Attach F&iles..." | button | `own_reply` | focus to Attach Files, opens the file dialog |
| Alt+I | "Open &in Claude" | button | `desktop_reply` | focus to it, opens the desktop app |
| Alt+E | "Continue H&ere..." | button | `desktop_reply` | focus to it, opens Continue Here |
| Alt+A | "Show tool &activity" | check box | window panel | focus moves to the box and it's toggled (#812) |
| Alt+N | "&New Session..." | button | window panel | focus to it, opens New Session |
| Alt+R | "&Refresh" | button | window panel | focus to it, refreshes |

Labels with no access key: the session heading, "About replying:" (both the read-only chats' and
Express's), the turn status line, the Attachments list (named, no label) and every status bar
part (Status, Loaded session, and the Context, API credits, needs-you and update buttons).

### Menu bar letters

File, Session, Chat, View, Tools, Help: Alt+F, S, C, V, T, H. `test_no_menu_shares_a_letter_with_a_control_in_the_window`
already fails if a window key takes one. **No conflicts today.**

### Duplicates

- **Alt+I** is on Attach Files (`own_reply`) and Open in Claude (`desktop_reply`). The two panels
  are never shown together (`own_reply.Show(editable)`, `desktop_reply.Show(not editable)`), so
  only one is ever live. This is a deliberate duplicate (#575); the design keeps it but makes it
  explicit in one table.
- A chat's title with "&" in it would add a second key to the messages label; `_messages_label_text`
  escapes it (#539).
- Ctrl+T (View, Show Tool Activity) and Alt+A do the same job in different ways today (#812).

### Which keys are live in each state (Windows and Linux)

"Live" means the control is shown and enabled, so the platform finds it. A dash means the
control is hidden and the letter falls through (on Windows to the menu bar, which beeps; on Linux
nothing happens).

| State | L | M | Y | D | P | O | I | E | A | N | R |
|---|---|---|---|---|---|---|---|---|---|---|---|
| No chat open | yes | yes | – | – | – | – | – | – | box toggles, then "No session loaded…" and it's cleared again | yes | yes |
| Own Claude chat, idle | yes | yes | yes | yes | yes ("Nothing is running.") | yes | Attach Files | – | yes | yes | yes |
| Own chat, turn running | yes | yes | yes | yes (queues) | yes (stops) | yes | Attach Files | – | yes | yes | yes |
| Own Codex or Copilot chat | yes | yes | yes | yes | yes | yes (Codex; Copilot says not yet) | Attach Files (where the capability allows) | – | yes | yes | yes |
| Agent conversation | yes | yes | yes | yes | yes | shown; says it isn't available | shown; says it isn't available | – | yes | yes | yes |
| Read-only chat (desktop app, terminal, Codex elsewhere) | yes | yes | "This chat has no reply box…" (#794) | – | – | – | Open in Claude, only when `can_open_in_claude` | only when the backend can fork | yes | yes | yes |
| Kept chat | yes | yes | as read-only | – | – | – | – | – | yes | yes | yes |
| Express open | yes | yes ("Messages in Express") | – | – | – | – | – | – | box toggles, then "No session loaded…" | yes | yes |
| Focus in the status bar (any state) | no key works on Windows (#870) | | | | | | | | | | |

Notes on that table:

- Send and Stop are always enabled in an own chat (`_update_send_state`: "a disabled button drops
  out of the Tab order, and Send and Stop must stay where Kelly's fingers expect them"). So Stop
  is a Tab stop when nothing runs, and pressing it says "Nothing is running." (#812's second point).
- Alt+Y's "no reply box" line is said only from the messages list or the About replying area; from
  the session list, the check box, New, Refresh or the status bar it falls through (the parked
  patch's known gap).
- In Express and with no chat, Alt+A checks the box, moves focus there, and `_set_activity` then
  says "No session loaded. Show Tool Activity is set for each session." and clears it again. Focus
  is left on a check box that did nothing.

### Platform differences

- **Windows.** Labels and buttons are found by Windows' dialog manager (`IsDialogMessage`), asked by
  wx for the innermost panel, and again for the whole window by `_access_key_from_reply_area` from
  the reply area. The dialog manager moves focus for a label; for a button or check box it sends
  `BM_CLICK`, which moves focus to it and clicks it (that is #812's "the check box is focused").
  It accepts Alt+Shift+letter as the same key. It skips hidden and disabled controls.
- **Linux (GTK).** GTK finds a mnemonic anywhere in the toplevel window, from any focus, the status
  bar included, and ignores widgets that aren't shown or are insensitive. #786/#792 fixed Alt+L and
  Alt+M landing on the lists' scroll panes (`gtk_a11y.focus_inside`). GTK mnemonics take Alt alone,
  not Alt+Shift. Orca's speech for each is checked by `tools/orca_speech.py`.
- **macOS.** No access keys. Option+letter types characters, and `mac_keys.install` removes the
  Command key equivalents wx would give each "&" button (#675). The same jobs are the Go to
  commands (Cmd+1 sessions, Cmd+2 messages, Cmd+3 reply, Cmd+9 status bar), Cmd+T, Cmd+Return and
  the menus. The "&" in a label is still written, and is harmless there.

## 2. Rules

These are for the **main window only**. Dialogs keep the platform's own behavior; they are short,
modal, and their labels are where a screen reader user expects Windows' or GTK's mnemonics to act
natively.

1. **An access key works from every control in the window,** including the reply area and the
   status bar. Where focus is never changes what a key does.
2. **On a label before a control,** it moves focus to that control.
   - The session list lands on the open chat's row, selected (Express's row when Express is open);
     with no chat open, or its row filtered out, on the row you were on (#830). Already on the open
     chat's row: nothing is read again.
   - The messages list lands on its selected row, as today.
   - The reply box keeps its caret and text as they were.
3. **On a check box (a setting that toggles),** it toggles in place: focus stays where it was, and the
   new state is said in the same words its menu command uses (#812, decided). It is the menu
   command: Alt+A and Ctrl+T run the same code.
4. **On a button,** it presses the button, and focus stays where it was, as the same command from the
   menu does. A button that opens a dialog returns focus to where you were when the dialog closes.
   (This is a change from Windows' native `BM_CLICK`, which moves focus to the button. See open
   question 3.)
5. **When the key's target is hidden or disabled in this state,** the key is still the window's: it
   says in one line why there's nothing there and leaves focus where it is, as Alt+Y already does
   (#794). For example: "No chat is open." or "This chat has no reply box: it can't be replied to
   here. Ctrl+3 goes to About replying…" It never falls through to a list's type-ahead or the menu
   bar.
6. **A letter that isn't one of the window's** is left alone: it goes on to the menus (F, S, C, V,
   T, H) or to the focused control (Your message's Alt+X keeps working), as today.
7. **The label stays the source of the letter.** Every control keeps its "&" so the letter is
   underlined and exposed as the control's keyboard shortcut in MSAA, UI Automation and ATK
   (`a11y.label_shortcut`). The table of keys is checked against the labels by a test, so the two
   can't drift.
8. **No access key on a Mac.** Nothing changes there; the Go to commands and the menus are the way.
9. **Alt+Shift+letter** counts on Windows, as in any Windows dialog; on Linux only Alt+letter, as GTK.
   Ctrl+Alt (AltGr on many keyboards) is never an access key.

### How this compares

- **Windows dialogs.** The same as rule 2 for labels. For buttons and check boxes, Windows moves
  focus to the control as it clicks it. That fits a dialog, where the next thing you do is usually
  the next control. In a main window with lists and a reply box, the menu-command behavior fits
  better: Word's and Outlook's ribbon key tips toggle a setting or run a command and leave you in
  the document; Ctrl+T already does this here.
- **File Explorer.** Its main window has almost no mnemonics; it reaches panes with F6, Tab and
  named keys (Alt+D the address bar, Ctrl+E search), and its commands through the menu or command
  bar, which leave focus in the file list. That supports rule 4: commands don't drag focus.
- **macOS.** Option+letter isn't a convention; full keyboard access and VoiceOver reach controls,
  and commands are Command keys. Rule 8.
- **GTK and Orca.** GTK's mnemonics are window-wide, as rule 1 asks; GTK activates a button or
  check box on its mnemonic. Whether GTK also moves focus to it in our wx build is to be checked on
  the Ubuntu VM (step 1 below); either way the app takes the key before GTK does (see section 5).

## 3. Proposed keys

No key moves. The letters stay as they are; what changes is what they do and where they work.

| Key | Control | What it does | When it isn't there |
|---|---|---|---|
| Alt+L | Session list | Focus to the list, on the open chat's row, selected (Express's row in Express); else the row you were on (#830) | always there |
| Alt+M | Messages | Focus to the messages list, on its selected row | always there |
| Alt+Y | Your message | Focus to the reply box | Read-only or kept chat: "This chat has no reply box…" (#794). No chat or Express: "No chat is open." Focus stays |
| Alt+D | Send | Sends, as Ctrl+Enter; focus stays (in the reply box, you stay there) | "No chat is open." / the read-only line |
| Alt+P | Stop | Stops the running turn, as Ctrl+Period; focus stays. Nothing running: "Nothing is running." | "No chat is open." / the read-only line |
| Alt+O | Commands | Opens the command and skill picker; focus returns where you were | the read-only line / "No chat is open." / the provider's own "isn't available" line |
| Alt+I | Attach Files (own chat) or Open in Claude (read-only desktop chat) | Opens the file dialog, or the desktop app; focus returns where you were | The capability's existing line ("Attachments are for…"), or a new one-line reason for Open in Claude (wording to agree) |
| Alt+E | Continue Here | Opens Continue Here; focus returns where you were | A new one-line reason, such as "This chat can't be continued here." (wording to agree; the button shows only when the backend can fork) |
| Alt+A | Show tool activity | Toggles it in place and says "Tool activity shown in <chat>." or "…hidden in <chat>.", as Ctrl+T (#812) | No chat or Express: "No session loaded. Show Tool Activity is set for each session.", the box untouched, focus stays |
| Alt+N | New Session | Opens New Session; focus returns where you were if it's cancelled | always there |
| Alt+R | Refresh | Refreshes, as F5; focus stays | always there |

**The status bar.** Every key in this table works with focus in the status bar, in every state,
on Windows and Linux (rule 1). The status bar gets no letter of its own: it has no visible label to
carry one, and Ctrl+9 and F6 already go there. (Open question 4.)

**Stop when nothing runs (#812).** Proposed: unchanged. Stop stays shown, enabled and a Tab stop
in every own chat, and says "Nothing is running." when pressed with nothing to stop. Hiding or
disabling it would move Commands and Attach Files in the Tab order between a running turn and an
idle one, which is the reason it's always enabled today. (Open question 2.)

**#618.** This design doesn't change what the status bar shows or how its fields are read. Its one
dependency: the key hook recognizes the status bar by `status_parts.contains(focus)`. Whatever #618's
fix does to the parts (owner-drawn fields, controls covering the field, or no field text), that test
must still be true for each focusable part. The two can ship separately.

## 4. What it changes for users

- Alt+L, Alt+M, Alt+Y and the rest work from the status bar (after Ctrl+9 or F6). Today they do
  nothing there.
- Alt+A turns Show tool activity on or off and leaves you where you were, as Ctrl+T does.
- Alt+L goes to the open chat's row in the session list, selected.
- Alt+D, Alt+P and Alt+R act without moving you to the button. Alt+O, Alt+I, Alt+E and Alt+N open
  their dialogs, and you come back to where you were, not to the button. (If open question 3 is
  answered the other way, this bullet goes.)
- A key whose control isn't there now says why in one line and leaves you where you are. Today some
  beep and some say nothing.
- No key moves to another letter. Nothing changes on a Mac.

**How the README would say it.** A short paragraph after "One window, three parts, in Tab order" in
"What it does", in place of the Alt+Y sentence under Reply box (which it covers):

> **Access keys** (Windows and Linux) work from anywhere in the window, the status bar included:
> **Alt+L** the session list, on the chat you have open; **Alt+M** the messages; **Alt+Y** your
> message. **Alt+D** sends and **Alt+P** stops. **Alt+O** is Commands and **Alt+I** Attach Files
> (Open in Claude in a desktop app chat), **Alt+E** Continue Here, **Alt+N** New Session and
> **Alt+R** Refresh; you stay where you were. **Alt+A** turns Show tool activity on or off, as
> Ctrl+T does. When a key's control isn't there, such as Alt+Y in a chat you can't reply to here,
> it says so and you stay where you are. On a Mac, use the Go to commands (Cmd+1, Cmd+2, Cmd+3,
> Cmd+9) instead.

The Keyboard shortcuts table (`ui_text.SHORTCUTS`) gets the same keys in one row group, and
`tools/make_docs.py` regenerates `docs/`. The release note for the version that ships it lists the
first four bullets above under Changed or Fixed.

## 5. Implementation outline

### Shape

One table and one hook.

- **`thechatplace/ui/window_keys.py`** (new, no wx at import, testable alone): the table. Each entry
  is the letter, the control's attribute name on `MainFrame`, its kind (`focus`, `toggle`, `press`),
  the command it runs (`commands.py` id where one exists: `go_to_sessions`, `go_to_messages`,
  `go_to_reply`, `stop_running_turn`, `insert_command`, `attach_files`, `show_tool_activity`,
  `new_session`, `refresh`; Send, Open in Claude and Continue Here call their handlers), and a function of the window's state that says whether it's live and,
  if not, the line to say. Alt+I's two entries are distinguished by state.
- **`MainFrame._window_access_key(event, focus) -> bool`**, the only place an Alt letter is decided,
  called first in `_on_char_hook` after `_list_end_cue`, on Windows and Linux. It takes only the
  table's letters with Alt (Alt+Shift on Windows), never Ctrl. It runs the entry: `focus` entries
  call the Go to code (`focus_sessions` with #831's `_select_open_row`, `focus_messages`,
  `focus_reply`), `toggle` and `press` entries run the command. It returns True for every table
  letter, live or not.
- **What it replaces:** `_access_key_from_reply_area`, `_on_reply_area_char` and
  `_bind_reply_area_access_keys`' char binding, the Alt+Y branch of `_says_no_reply_box` (the
  Ctrl+Enter branch stays), and `platform_paths.press_access_key` (kept only if a dialog still needs
  it; today only the main window calls it). The parked status bar patch isn't needed.
- **What it leaves to the platform:** the "&" in each label (underline and the exposed keyboard
  shortcut), the menu bar's letters, Alt alone and F10, and everything in dialogs.

Why the app takes the keys rather than steering the platform's handling: the four bugs so far were
all about which dialog manager wx asked from where; two of the keys (A, Y) need behavior the
platform doesn't have, and L needs the row chosen first. Taking the eleven letters in one place
makes every state and every focus the same code, testable without a screen. The cost is that focus
moves through `SetFocus` rather than `WM_NEXTDLGCTL`. The focus event a screen reader gets is the
same; one difference to check is that the dialog manager selects an edit box's text on arrival,
which Alt+Y should not do (step 1). (Open question 1 has the alternative.)

### Steps

Sizes: S is under half a day, M a day or so.

0. **Rebase or close #831.** Its `_select_open_row` is reused in step 2; its tests and Orca steps
   move into this work. Size S.
1. **Spike, on CI and the VMs (S).** Confirm, before building on it:
   - Windows: a char hook that returns without `Skip()` for Alt+L stops the dialog manager and the
     menu bar (no beep), from a list, the reply box, a reply-area button and a status bar part.
   - Linux: the same stops GTK's mnemonic (#831's Orca run shows the hook runs first; this checks
     that not skipping prevents GTK's action).
   - Windows: whether Alt+Y today selects the draft in the reply box (dialog manager's
     `DLGC_HASSETSEL`). The design keeps the caret as it was.
   Tests: a `windows_paths`-style real-call test on the Windows job, an `atk` test on Linux.
2. **The table and the hook (M).** `window_keys.py`, `_window_access_key`, wiring in
   `_on_char_hook`; remove the code it replaces. Tests (`tests/test_window_keys.py`, using
   `fake_env`'s `env`):
   - the table's letters equal the labels' access keys (`a11y.access_key`) in every state, and
     `WINDOW_ACCESS_KEYS` is derived from the table;
   - no table letter is a menu letter (keep `test_no_menu_shares_a_letter_with_a_control_in_the_window`);
   - for each state (no chat, own idle, own running, Codex own, agent conversation, read-only,
     kept, Express) × each letter × each focus (session list, messages, reply box, a reply button,
     the check box, New, Refresh, a status bar text part, a status bar button): the expected
     focus after, the command run (spied) and the line said (`feedback` recorder);
   - letters not in the table are not taken (Alt+X in the reply box, Alt+V, Alt+F);
   - Ctrl+Alt+letter isn't taken; Alt+Shift+letter is on Windows only.
   Fold in `tests/test_access_keys.py`'s cases that still apply; drop the dialog-manager ones.
3. **Alt+A as Ctrl+T (S).** The `toggle` entry runs `show_tool_activity`; the check box's own
   `EVT_CHECKBOX` stays for Space on the box. Tests: focus unchanged, value flipped, the line said,
   the menu item checked to match; no chat and Express leave the box unchecked and untouched.
4. **Buttons press in place (S).** Depends on open question 3. Dialogs opened from a key restore
   focus to where you were (the same helper Go to Express uses). Tests per button.
5. **Status bar (S, falls out of step 2).** Tests in step 2's matrix; add the parked patch's real
   Windows test reworked to the new path (focus on a status bar part, real `WM_SYSKEYDOWN` through
   the window, the expected control focused).
6. **Docs (S).** README paragraph, `SHORTCUTS`, `tools/make_docs.py` output, release note entry.
   Update the comments that cite `WINDOW_ACCESS_KEYS` (main_frame.py's Attach Files comment).

### Orca STEPS (`tools/orca_speech.py`)

Add or update, after the existing "Alt+M from the message box" steps:

- Alt+A from the messages: expect "Tool activity shown in Visual probe"; refuse "check box".
  Alt+A again: "hidden". Then Up: the message you were on (focus stayed).
- Ctrl+9, then Alt+L: expect "Visual probe" (the open chat's row); refuse "Status", "scroll pane".
- Ctrl+9, then Alt+M: expect "Messages in Visual probe".
- Ctrl+9, then Alt+Y: expect "Your message".
- From another chat's row (#831's steps): Alt+L to the open chat's row, from the list and the box.
- Alt+P with nothing running: expect "Nothing is running"; refuse "Stop button".
- Load a read-only chat, Alt+Y from the session list: expect "no reply box".
- With no chat open (Escape to the session list after unloading, or the start): Alt+Y, expect
  "No chat is open".

### VM key walks (Windows, JAWS and NVDA, vmtest and sr-test)

Real keys, focus proved by typing: after each key that should leave you in the reply box or put you
there, type a few letters and read them back from the box.

- Each state in the inventory table (no chat, own idle, own running, read-only, kept, Express, an
  agent conversation) × the eleven letters, from the session list, the messages, the reply box, Send,
  the check box and a status bar part. Record what each screen reader says, compared with Ctrl+T,
  Ctrl+1/2/3 and the menu commands.
- Alt+A from the messages under JAWS and NVDA: the state is said once, and the next Down arrow moves
  in the messages.
- Alt+L with the open chat's row filtered out: the row you were on, nothing extra said.
- Tab and Shift+Tab all the way round in an own chat, idle and running, to confirm Stop's place is
  unchanged.
- The status bar read with each screen reader's read-status-bar key, narrow and maximized, as a
  check that nothing here regressed #618 (not a fix for it).

## 6. Open questions

1. **Who acts on the keys.**
   - **The app, from one table (recommended).** One hook takes the window's eleven letters
     everywhere; the labels keep their "&" for underline and the exposed shortcut.
   - The platform, with exceptions. Windows' dialog manager and GTK keep moving focus (as #830's
     text asked); the hook only adds the row for Alt+L, the toggle for Alt+A, the status bar routing
     and the hidden-target lines. Smaller change, but it keeps the order-of-checks problem #795
     was filed about.
2. **Stop when nothing is running (#812).**
   - **Leave it shown, enabled and a Tab stop; it says "Nothing is running." (recommended).**
   - Disable it when nothing runs, so Tab skips it (Commands and Attach Files then shift by one
     stop between idle and running).
   - Hide it when nothing runs.
3. **Buttons pressed by their access key.**
   - **Press in place; focus stays, or comes back from the dialog to where you were (recommended).**
   - As Windows dialogs do: focus moves to the button as it's pressed (today's behavior).
4. **A key for the status bar.**
   - **None; Ctrl+9 and F6 go there (recommended).**
   - Give it one (a free letter such as Alt+B), which needs a visible label for it.
5. **Hidden targets.**
   - **Say one line and stay put (recommended),** as Alt+Y does since #794.
   - Leave it to the platform: a beep on Windows, nothing on Linux.
