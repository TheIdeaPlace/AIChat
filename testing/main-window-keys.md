# Main window access keys: JAWS and NVDA key walk (#795)

This walk checks the main window's access keys with real keys, under JAWS and then NVDA, in the
test VM. It covers every key from the session list, the messages list, the reply box, the status
bar and Express. The design is in `dev-notes/main-window-access-keys.md`; what CI already checks
is in `tests/test_window_keys.py`, `tests/test_window_keys_real.py` and the Orca steps in
`tools/orca_speech.py`.

Do the whole walk once with JAWS and once with NVDA. Record what each says at every step. A step
passes when the focus ends where it says and the speech says what it says; wording a screen
reader adds of its own (a role, "selected", a position) is fine. A difference from how the same
kind of control sounds in a Windows dialog is a question for the owner, not a failure.

**Prove the focus by typing, never by asking the screen reader where it is.** Where a step says
"type to check", type `xyz` and listen: in the reply box you hear the letters and they appear in
it (take them out again with Backspace); in a list, the selection moves to a row starting with x
or nothing happens; on a button nothing is typed. Don't let a harness bring the window to the
front between keys.

## Before you start

1. Use a build of the pull request for #795, in the VM. Help, About names the build.
2. Have these chats in the session list, with real content (formatted replies, code blocks):
   - **Own chat**: a Claude chat started in The Chat Place, with at least two messages. Call it
     "Mine" below.
   - **Desktop chat**: a chat from the Claude desktop app, read-only here, with Open in Claude and
     Continue Here showing under its note.
   - **Terminal chat**: a Claude Code chat started in a terminal, if you have one: Open in Claude
     doesn't show for it.
   - One more chat above "Mine" in the list, so there is another row to be on.
3. Turn Express on (View, Express) for section 6 only; leave it off before that.
4. Start with no chat loaded: start the app, and stay in the session list.

## 1. No chat loaded

From the **session list** (Ctrl+1), then again from the **status bar** (Ctrl+9):

| Key | Focus after | What's said |
|---|---|---|
| Alt+L | Session list, on the row you were on | The row |
| Alt+M | Messages | "Messages", and "No session loaded. Choose one…" |
| Alt+Y | Stays put | "No session loaded." |
| Alt+D, Alt+P, Alt+O, Alt+I, Alt+E | Stays put | "No session loaded." each time |
| Alt+A | Stays put | "No session loaded. Show Tool Activity is set for each session." The box stays not checked |
| Alt+R | Stays put | The list refreshes; nothing about the button |
| Alt+N | New Session opens | New Session's first field. Press Escape: back where you were (the session list, or the status bar) |

No key beeps, and none opens the menu bar. Alt+F, Alt+V and the other menus still open their menus
from both places.

## 2. Your own chat, nothing running

Load "Mine" (Enter on its row). Run each row from each starting place: the **messages** (Ctrl+2),
the **reply box** (Ctrl+3), the **status bar** (Ctrl+9, then Right to the second part), and the
**session list** on another chat's row (Ctrl+1, then Up).

| Key | Focus after | What's said |
|---|---|---|
| Alt+L | Session list, on "Mine", selected, even from another row | "Mine" row, once. Type to check |
| Alt+M | Messages, on the message you were on | The message |
| Alt+Y | Reply box, with your draft and caret as they were | "Your message" and the draft. Type to check: the letters arrive |
| Alt+D | Stays put | With text in the box: it sends, as Ctrl+Enter. With none: "Type a message first." |
| Alt+P | Stays put | "Nothing is running." |
| Alt+O | The command and skill list opens | Its list. Escape: back where you were, not on Commands |
| Alt+I | The file picker opens | Escape: back where you were, not on Attach Files. Pick a file instead: you're in the reply box, with the Attachments list after it |
| Alt+E | Stays put | "Continue Here isn't available for this chat." |
| Alt+A | Stays put | "Tool activity shown in Mine." Again: "Tool activity hidden in Mine." The check box is never focused; Down and Up still move where you were |
| Alt+N | New Session opens | Escape: back where you were |
| Alt+R | Stays put | The list refreshes |

Also:
- Alt+L when already on "Mine" in the session list: nothing is read again.
- Alt+Shift+L does the same as Alt+L. Ctrl+Alt+L does nothing of this.
- In the reply box, Alt+X still turns a character code into the character (type `2014`, then
  Alt+X: an em dash).
- Hold Alt+P down for two seconds: "Nothing is running." is said once.

## 3. Your own chat, a turn running

Send a message that takes Claude a while (ask for a long list). While it works, from the
messages, the reply box and the status bar:

| Key | Focus after | What's said |
|---|---|---|
| Alt+D | Stays put | With text in the box, it's queued, as Ctrl+Enter during a turn |
| Alt+P | Stays put | The turn stops, as Ctrl+Period |
| Alt+L, Alt+M, Alt+Y, Alt+A | As in section 2 | As in section 2 |

## 4. A desktop app chat (read-only)

Load the desktop chat. From the messages, the "About replying" note (Ctrl+3), the status bar and
the session list:

| Key | Focus after | What's said |
|---|---|---|
| Alt+Y | Stays put | "This chat has no reply box: it can't be replied to here. Ctrl+3 goes to About replying, which says why and what you can do." |
| Alt+D, Alt+P, Alt+O | Stays put | The same line |
| Alt+I | Stays put | The chat opens in the Claude desktop app (come back with Alt+Tab: you're where you were) |
| Alt+E | Continue Here opens | Escape: back where you were, not on Continue Here |
| Alt+L, Alt+M, Alt+A, Alt+N, Alt+R | As in section 2 | As in section 2 |

With the desktop chat still loaded, go to the session list and arrow to another chat's row. Alt+E
and Alt+I still act on the loaded desktop chat, not on the row you're on.

Then load the terminal chat, if you have one: Alt+I says "Open in Claude isn't available for
this chat." and the focus stays.

## 5. The status bar's buttons

With a chat that needs you somewhere in the list, Ctrl+9 then Right until you're on the
"needs you" button. Alt+L, Alt+M and Alt+Y move as in section 2, and Alt+A toggles in place. The
button is never pressed by them.

## 6. Express

Turn Express on and open it (Ctrl+4). From Express's list, and from the status bar:

| Key | Focus after | What's said |
|---|---|---|
| Alt+L | Session list, on the Express row | "Express" row |
| Alt+M | Express's list | The chat you were on |
| Alt+Y, Alt+D | Stays put | "Express has no reply box. Press R on a chat in Express to reply to it." |
| Alt+P, Alt+O, Alt+I, Alt+E | Stays put | "No session loaded." |
| Alt+A | Stays put | "No session loaded. Show Tool Activity is set for each session." |
| Alt+N, Alt+R | As in section 1 | As in section 1 |

## 7. Tab order and the menu bar

In "Mine", nothing running and then with a turn running, press Tab all the way round from the
session list and back, then Shift+Tab all the way round. Stop is a Tab stop in both, after Send;
the menu bar is never reached by Tab. F10 and Alt alone still open the menu bar.

## 8. The status bar read whole

Press the screen reader's read-status-bar key (JAWS Insert+Page Down, NVDA Insert+End) with the
window narrow and then maximized. This is only a check that nothing here changed it; #618 is the
issue for how JAWS reads it.

## Results

| Section | JAWS | NVDA | Notes |
|---|---|---|---|
| 1 | not run | not run | |
| 2 | not run | not run | |
| 3 | not run | not run | |
| 4 | not run | not run | |
| 5 | not run | not run | |
| 6 | not run | not run | |
| 7 | not run | not run | |
| 8 | not run | not run | |
