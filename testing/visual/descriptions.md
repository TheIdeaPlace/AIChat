# How The Chat Place looks

Written from the visual probe's pictures (#155), on made-up data, on 2026-10-10.
Updated on 2026-10-16 for 0.1.7 (#283, #226) from light-100 and hc-aquatic-100 pictures of
every screen changed or added since 0.1.6: the Codex screens, Lists, Settings, Session List
Columns, the help pages and the main window.
Regenerate it with `tools/ui_review_prompt.md` whenever screens change.
Updated on 2026-11-02 for 0.5 (#468) from light-100 and hc-aquatic-100 pictures of every screen changed or added: the Lists dialog's Subagents kind, Chat Options, the connected-tool forms, Rewind to Here, Stop Background Task, a subagent's conversation and what fills the context. The 0.5 pictures are from the probe run at commit 9e97c5b.
Updated on 2026-11-03 for 0.5 (#468) from light-100 and hc-aquatic-100 pictures of every screen changed or added since: Continue Here's Folder box in its three dialogs, the connected-tool form, Rewind to Here and its warning, and the settings that lost their underlined letter when turned off. In the same run the High Contrast Aquatic main-window pictures lost the one-pixel black line under the menu bar: that row is now #202020, like the window. Nothing else in them moved.

**Since 0.1.6, in every main-window picture:** each session row now says which AI it is
straight after the title ("Fix the flaky upload test, Claude, AIChat, needs you: ..."), so
less of the rest of the row fits in the 378-wide list. Nothing else in those windows moved.

Every light-100 picture was opened, along with the dark, High Contrast and scaled pictures named below. Sizes come from the probe's JSON and are in pixels at 100% scale. Colours were sampled from the pictures; contrast ratios are WCAG ratios.

**Since #181 (2026-12-30), in every main-window picture but High Contrast's:** the session list and the messages list are drawn in rows of two and three lines, from pictures on GitHub's Windows at light-100, dark-100, light-125, light-150, light-175, hc-aquatic-100 and hc-desert-100. What each says is as it was; the older descriptions below give each row's words as one line, which is still its text.
- A session row is 47 tall: its title in bold (#1B1B1B, 10 point) and its details under it in grey (#5C5C5C, 9 point), parted by small dots. "needs you" and why are bold rust (#9D3C00) and "working" and "new reply" bold blue (#005494), first on their line. Whatever doesn't fit ends in "…". About 12 sessions show in the 1000 by 720 window, where 39 did.
- A message row is 66 tall: who said it in bold, blue for the AI and near-black for you, with its cost or time beside it in grey, then two lines of the message (10 point). Yours are on light grey (#F5F5F5), a topic's first row on a darker grey (#E9E9E9), and tool activity is grey throughout. About 5 messages show, where 21 did.
- The list with the focus has its row in Windows' highlight colours, white on solid blue (#0078D4, 4.5:1), all its words alike; the other list's is light grey (#E4E4E4) with a dark grey bar at its left.
- Your message and About replying have 10-point text.
- High Contrast's rows are one plain line each, as before, and dark-100 is the same as light-100 (#177).
- Contrast, worked out from the colours: every word is at least 4.5:1 on each background it can be on (`tests/test_row_look.py`).

## The app at a glance

The Chat Place looks like a plain, older-style Windows program built from standard Windows controls. The window background is light grey (#F0F0F0), lists and text boxes are white with thin grey borders, text is black, and buttons are small, near-white rectangles with a thin grey border and slightly rounded corners. Everything uses the standard Windows interface font (Segoe UI, about 9 point), so the text is small and the layout is dense, with 6 to 10 pixels between controls. There are no icons, toolbars, colours or pictures apart from the small blue speech-bubble icon in the main window's title bar. The selected row in every list is a solid blue bar (#0078D4) with white text (4.5:1). The list that has keyboard focus differs only by a thin dotted outline around its selected row, which shows as orange and blue dots (#FF872B on #0078D4, 1.9:1). The default button in a dialog has a blue outline. The three pages shown in a web view (Keyboard Shortcuts, User Guide and a formatted message) look quite different: larger text (about 12 point), bold black headings, tables with thin grey lines and a pale grey code box, like a simple web page.

The main window in the pictures is 1000 by 720, with a 984 by 630 inside area. A menu bar with File, Session, Chat, View, Tools and Help is at the top and a status bar is at the bottom. Dialogs range from 272 by 126 (Update Installed) to 860 by 640 (What Claude Knows About You); most are between 620 and 760 wide.

### Themes and scaling

- **Dark mode:** In Windows dark mode for apps (dark-100), the main window and Settings are identical to light mode, pixel for pixel: light grey and white with black text (#177). Only the web view pages turn dark. The formatted message has a near-black page (#1E1E1E) with light grey text (#E8E8E8, 13.6:1), mid-grey table lines, a light blue link (#8AB4F8, 7.9:1) and a code box only slightly lighter than the page (#2B2B2B). The dialog's frame and its two buttons stay light grey around it, so a dark page sits inside a light frame.
- **High Contrast Aquatic:** High Contrast Aquatic (hc-aquatic-100) repaints everything near-black (#202020) with white text (16.3:1). Buttons, text boxes, lists, dropdowns and group frames get thin white outlines, and dropdown arrows and scroll bars turn into classic square boxes. Selected rows are light aqua (#8EE3F0) with near-black text (11.2:1), and the default button (OK in Settings) is filled light aqua. The formatted message follows the theme too: near-black page, white text, white table lines and an aqua link (#75E9FC).
- **High Contrast Desert:** High Contrast Desert (hc-desert-100) is the light version of the same thing: a cream background (#FFFAEF) everywhere with near-black text (#202020, 15.7:1) and thin black outlines. Selected rows and the default button are rust brown (#903909) with cream text (7.3:1). Its formatted message has dark grey text (#3D3D3D), dark grey table lines and a dark teal link (#1C5E75, 6.9:1). In Desert the title bars are mid-grey with pale grey title text (1.2:1), so the window titles almost vanish; the probe pictures windows while they aren't the active window, and this is how Windows draws an inactive title in that theme.
- **150% and 175% scaling:** At 150% and 175% display scaling (light-150, light-175), the app draws itself at the screen's scaling, so the letters are as sharp as at 100% (#185 fixed this: Windows used to stretch a 100% picture, and the text was soft). Sizes grow with the scaling: the main window is 1500 by 968 at 150% and 1750 by 956 at 175%, each as big as the screen allows less a 40-pixel margin, and no window or dialog runs under the taskbar (#186). The gaps between controls are still the 100% ones, so controls sit a little closer together than at 100%.

**Since 0.5 (#468), in every Lists picture:** Kinds has a seventh row, Subagents, so it is 111 tall (it was 96) and shows all seven rows with no scroll bar. Everything below it starts 15 pixels lower. The chosen kind's list is 120 tall (it was 140), about seven and a half rows, and Details 170 (it was 165). The dialog stays 820 by 660, and the gaps between controls are as before. Each Claude chat's Kinds ends "Subagents" and a count; a Codex chat's reads "Subagents (0)", as the probe's Codex chats have none (#558).

**Since #564, in every Lists picture:** Kinds has an eighth row, Auto Approvals (named Approvals until #596), last, so it is 126 tall (it was 111) and shows all eight rows with no scroll bar. Everything below it starts 15 pixels lower, and the chosen kind's list is 105 tall (it was 120), about six and a half rows. The dialog stays 820 by 660. A Claude chat's Kinds ends "Auto Approvals, not available"; a Codex chat started here ends "Auto Approvals" and a count. The Lists pictures in the baseline took this row only on 2026-11-09 (#596, #608): the ones before it still had seven rows.

**Since #596 (2026-11-09, #608):** light-100 and hc-aquatic-100 pictures of every screen whose words changed: Retry from Here (was Rewind to Here) and its new Files only picture, codex-rewind, Chat Options ("Run as agent"), Settings' task-list check box ("from the next turn"), the About permissions notes of New Session (Claude, Codex and Copilot), which now name File, Chat Settings, Copilot's Chat Permissions note, the plain-text shortcuts, and every Lists picture. Contrast was measured from the pixels; nothing new fell below 4.5:1. The formatted shortcuts page's first screen didn't change (its High Contrast picture didn't draw in the VM twice, a WebView2 blank, so its baseline was kept).

**Since #658 (2026-11-17):** chats on API credits. New pictures, each in all six variants: API Keys (with and without a key), New Session with Charge to, and the main window on an API chat. Settings (all four kinds), New Session, Continue Here, Properties ("Charged to: Claude subscription"), Report a Bug ("Claude API key: not set") and Usage were accepted again from the same run, at commit eb7f1a1. Contrast was measured from the pixels; nothing new fell below 4.5:1 except the disabled Release Held button (3.6:1 in light), drawn as Windows draws every disabled button. The rest of that run differed from the baseline because much of the baseline predates #575's menus and later changes (main-empty still shows only File, View and Help); those weren't accepted here (#660).

**Since #575 (2026-11-12, #638):** light-100 and hc-aquatic-100 pictures of the main window (main-start, main-own, main-desktop) and of every screen whose words name a menu. The menu bar reads File, Session, Chat, View, Tools and Help, each with its first letter underlined. The buttons' underlines moved: Attach Files has I, Open in Claude has I, Continue Here has E; their sizes and places didn't change. New Session's About permissions notes (Claude, Codex and Copilot) now name Chat, Chat Settings, and Copilot's still shows all seven lines; Copilot's Chat Permissions note names Chat, Chat Settings; the Sound Tutorial's first line ends "Change sounds in Tools, Sounds.", still two lines; the plain-text shortcuts name the new menus. Only text changed, so contrast is as before.

**Since #799 (2026-12-02, #810):** light-100 and hc-aquatic-100 pictures of every main-window screen that shows a chat's messages, and of a subagent's conversation, from commit fd3c3a05 (2026-12-03; the same pixels as at 68a07898). A message's row is the whole message in words, on one line with no markdown marks: "Claude: What changed. The upload test failed one run in ten because it read the progress file before the writ", cut off mid-word at the list's right edge with no scroll bar, as a long session row is. Short messages read as before, some with a full stop added at the end ("Tool result: Bash returned: 1 failed, 11 passed."); a command has none ("Tool: Bash: pytest tests/test_upload.py -q"). Sizes and places didn't change. Contrast was measured from the pixels: black on white 21:1 and white on #0078D4 4.5:1 in light; white on #202020 16.3:1 and #263B50 on aqua #8EE3F0 7.9:1 in High Contrast Aquatic. Accepted into the baseline in those two variants: the 24 main-window screens whose message rows changed. They took older changes with them: the six menus and the moved underlines (#575), the Charged to column in the session rows (#684), the heading's stop in the Last message column (#744, main-codex-last-message), and, in High Contrast Aquatic, the line under the menu bar that went in 0.5 (#468). Not accepted, as this change doesn't alter them: main-api-chat and main-copilot-copy, which are still behind (#660). main-express and subagent-chat matched the baseline already.

## main-start: Main window as it opens: session list, no session loaded

The window is split into two columns. On the left, "Session list:" heads a white list box 378 wide that runs the full height (590 tall), about 38% of the width. It holds four one-line sessions, the last with a deliberately long title ("A session whose title goes on and on to show what a very long title doe..."). The first is selected in blue with the dotted focus outline, and long rows are cut off at the list's right edge with no horizontal scroll bar. On the right, after a 16-pixel gap, "Messages:" heads a white list 574 wide and 512 tall. Its only row, "No session loaded. Choose one in the session list and press Enter.", is also selected in blue. Below that list are a "Show tool activity" check box and, side by side, "New Session..." and "Refresh" buttons. The status bar is split into three parts: "4 sessions: 1 needs you, 0 working." on the left (464 wide), "No session loaded" in the middle (312 wide), and a button "1 session needs you" on the right (146 wide).

**What looks off:** Both lists show a solid blue selected row, so it is hard to tell which one has focus (#181). Most of the right column is empty white space.

## main-own: An own session loaded: messages and the reply box

This picture has the same two columns as main-start, with the session list 378 wide. At the top right, a plain-text line reads "Visual probe, Scratch, idle. Chat Place session on the default model." It fits on one line. Under it, "Messages in Visual probe:" heads the messages list (574 by 323, about half the height). Its two rows are "You: Make the uploader flush before it signals." and the selected "Claude: What changed. The upload test failed one run in ten because it read the progress file before the writ", cut off at the list's edge, which has the focus outline. Below the list, "Your message (Ctrl+Enter sends):" heads a white multi-line box 120 tall with a vertical scroll bar. Under that is a row of four buttons, "Send", "Stop", "Commands..." and "Attach Files...", and under the buttons, on a line of its own, the word "Ready." (#179 moved it there from beside the buttons). Then come "Show tool activity", "New Session..." and "Refresh" as before. The status bar reads "Loaded Visual probe, 2 messages." and "Visual probe: idle", with the "1 session needs you" button on the right.

**Fixed:** The message row used to show the raw Markdown "## What changed" (#799).

**What looks off:** The session list's selected row is just as blue as the focused messages row (#181). The message area's buttons are all the same small grey size, so Send doesn't stand out.

## main-own-working: An own session mid-turn, one more message queued and a draft typed

The layout matches main-own, and the split stays where it is: the session list is 378 wide and the right column 574, as in main-own. The status line under the buttons is longer, "1 message queued. Claude is working (1 minute 15 seconds).", and fits on its line. The heading line and the label above the messages now say "working": "Visual probe, Scratch, working. Chat Place session on the default model." and "Messages in Visual probe:". The session's own row in the list says "working" too, and the status bar's left part reads "4 sessions: 1 needs you, 1 working.". The messages list gains a third row, "Queued: And then open a PR.". The reply box holds "Draft of a message still being typed" with the text cursor in it. The middle part of the status bar is too short for "Visual probe: 1 message queued. Claude is working (1 minute 15 seconds).", so it ends in "..." before the "1 session needs you" button.

**Fixed:** The column split used to jump 110 pixels when the status text changed length, so the session list lost almost a third of its width while a turn ran; the status bar's middle text was cut mid-word (#179). The split now stays put, and text that doesn't fit ends in "...".

## main-own-steering: An own session mid-turn with a steered message not yet taken in

The layout matches main-own-working, with the split in the same place. The messages list has three rows: "You: Make the uploader flush before it signals.", "Claude: What changed. The upload test failed one run in ten because…" cut off at the list's edge (selected), and, at the end where a queued message would be, "Steering, waiting for Claude: Also update the README while you're there." in the same plain text as the rows above it. There's no "Queued:" row, because a steered message goes into the turn rather than waiting. The reply box is empty with the text cursor in it. The status line under the buttons reads "1 steered message not taken in yet. Claude is working (1 minute 15 seconds)." and fits on its line. As in main-own-working, the middle part of the status bar is too short for the whole sentence, so "Visual probe: 1 steered message not taken in yet. Claude..." ends in "...". In High Contrast Aquatic the line is light text on black, like the rest of the window.

## main-attachments: An own session with two files attached to the next message

This picture is the same as main-own, except that a small white list 48 tall appears under the Send/Stop/Commands/Attach Files row and the "Ready." line below it. It shows "screenshot of the error.png" (selected in blue) and "upload.log". To make room, the messages list drops to 269 tall. The attachment list has no heading of its own, so it looks like a third, unlabelled list sitting under the buttons.

**What looks off:** There is no visible label for the attachments list. The bottom of its border sits 6 pixels from the "Show tool activity" check box, which is tighter than the spacing elsewhere. Three lists now show a blue selected row at once (#181).

## main-suggestion: An own session whose last reply came with a suggested next message

#474, taken again on 2026-11-23 for the design where the suggestion goes in the message box. From light-100 and hc-aquatic-100. The same as main-own, except that the message box holds one line, "Write the script, and add a --dry-run option", in its ordinary text: black on white in light (21:1, measured from the pixels), white on #202020 in High Contrast Aquatic. It's selected, so typing replaces it, but the picture doesn't show that: Windows draws a text box's selection only while the box has the focus, and here the messages list has it. Nothing else is added under the box; the earlier picture's "Suggested messages" label and list are gone, and the layout is main-own's.

**What looks off:** Nothing. On screen, nothing marks the text as a suggestion rather than something you typed until you reach the box; the sound is the cue (Kelly's choice).

## main-desktop: A desktop app session loaded: the read-only panel instead of a reply box

Here the session list is 378 wide and the right column 574 wide, the same split as main-own. The heading at the top right, "Fix the flaky upload test, AIChat, needs you: Pick a name for the release branch. Claude desktop app session, read-only.", is too long for one line, so it wraps onto two (574 by 31), breaking before "session, read-only.". Everything below moves down 15 pixels to make room. "Messages in Fix the flaky upload test:" heads the messages list and fits on its line in full, so it shows no "...". The messages list is 574 by 328 and shows four rows, with the last one, "You: Thanks. Which branch name should the release use?", selected. Where the reply box would be, "About replying:" heads a read-only box of the same size. It holds a four-line paragraph explaining that the session belongs to the Claude desktop app. Under it are two buttons, "Open in Claude" and "Continue Here...". The rest matches main-own. The status bar's middle part is too short for its text and ends in "..." (#179).

**What looks off:** The read-only box looks just like an editable reply box. The status-bar text doesn't fit, though it now ends in "..." rather than mid-word (#179). The column split matches main-own, so the list doesn't move sideways between kinds of session.

## main-activity: Show tool activity turned on

This picture is the same as main-desktop, but the "Show tool activity" box is checked (a blue check box), and the messages list has six rows. Two new rows appear between Claude's messages: "Tool: Bash: pytest tests/test_upload.py -q" and "Tool result: Bash returned: 1 failed, 11 passed.". They look exactly like the other rows, in the same font and colour with no indent. The status bar's left part reads "Tool activity shown in Fix the flaky upload test." (#162: the setting is per session now).

**What looks off:** Tool rows can't be told apart from messages at a glance, apart from the "Tool:" word at the start. The status bar's middle text ends in "..." as in main-desktop.

## main-last-message: The session list with the Last message column (#146)

This picture is identical to main-start except for the session rows. The second row now ends "...Chat Place session, Claude:", the start of the last-message text, and is cut off at the list's right edge. Nothing else in the picture shows the new column, because the list is too narrow to show more than the start of it.

**What looks off:** The last-message text is cut off after one word, because each row already fills the 378-pixel list (#180).

## main-status-bar: The status bar with every button showing: context, needs you, update

The window matches main-own. The status bar now has five parts: "Loaded Visual probe, 2 messages." (248 wide), "Visual probe: idle" (168), and three buttons 155, 175 and 166 wide: "Context 42% full", "1 session needs you" and "Update 0.2.0 ready". The buttons look like near-white boxes with a thin grey border and centred text, filling the right 51% of the status bar.

**What looks off:** The status bar is 31 tall, so all three buttons show their whole text (#175 fixed this: they were 16 tall and cut the bottoms off letters). The buttons sit close together with a gap of only 5 pixels.

## main-narrow: An own session in a 640 by 480 window

The same layout is squeezed into 640 by 480. The session list is 234 wide and 350 tall, and its rows are cut after about 40 characters ("Fix the flaky upload test, AIChat, needs you:"). The right column is 358 wide; the heading line wraps onto two lines, and "Messages in Visual probe:" fits on one. The messages list shrinks to 68 tall, enough for about four rows, and the reply box stays 120 tall. The button row "Send / Stop / Commands... / Attach Files..." fills the column, and "Ready." sits whole on its own line under it (#179). The status bar holds "Loaded Visual probe, 2 messages.", "Visual probe: idle" and the "1 session needs you" button.

**What looks off:** The reply box is almost twice as tall as the messages list, so the conversation gets less room than the draft. #179 made this worse (the list was 103 tall): the status line under the buttons and the wrapped heading take two more lines. "Ready." is no longer cut off.

## main-compacted: Compaction and command output with tool activity off (#249)

The same window as main-own, with two more rows in the messages list after Claude's: "Context: Conversation compacted (you asked), from 968,000 to 9,000 tokens." and "Claude Code: Compacted", which is selected. They look like every other row. In High Contrast Aquatic the window is near-black with white text and the selected rows light aqua.

**What looks off:** Nothing. The status bar still says "Loaded Visual probe, 2 messages." with four rows showing, because the two new rows aren't messages.

## main-codex: A Codex chat read from Codex, in the shared window

The same two columns as main-desktop. The session list has a fifth row, "Codex history preview, Codex, Scratch, active 2 hours ago, external sess...", selected. The heading reads "Codex history preview, Scratch, status unavailable. Codex chat, read-only." and "Messages in Codex history preview:" heads two rows, "You: Explain the upload test." and "Codex: What changed. The upload test failed one run in ten because…" cut off at the list's edge (selected). Where the reply box would be, "About replying:" heads a read-only box with one line, "This is a Codex chat. The Chat Place currently reads its local history. Reply in Codex.", and there are no Open in Claude or Continue Here buttons. The status bar reads "Loaded Codex history preview, 2 messages." and "Codex history preview: status unavailable". High Contrast Aquatic follows the theme like the other main-window pictures.

**What looks off:** The About replying box is 150 tall for one line.

## main-codex-owned: A Codex chat started here, mid-turn, with a message queued and a draft

Like main-own. The chat's row has moved to second place in the session list and reads "Codex history preview, Codex, ChatGPT subscription, Scratch, working,..." (cut at the list's edge; a chat started here names how it's charged after the provider, #682), and the status bar's left part reads "5 sessions: 1 needs you, 1 working.". The heading is "Codex history preview, Scratch, working. Codex chat." and the label "Messages in Codex history preview:". The messages are "You: Explain the upload test.", "Codex: What changed. The upload test failed one run in ten because…" cut off at the list's edge (selected) and "Queued: Run the unit tests next.". The reply is selected; the queued message remains immediately below it without selection. The reply box holds "Draft of a message still being typed", with Send, Stop, Commands... and Attach Files... under it and "Codex is working. 1 message queued." below them. The status bar's middle part reads "Codex history preview: working".

**What looks off:** Nothing.

## main-codex-interrupted: A Codex chat whose connection was interrupted

The owned chat after Codex sent a request the app can't answer. The heading wraps onto two lines: "Codex history preview, Scratch, status unavailable: Codex connection interrupted: an unsupported approval or question was received. Use Stop to reconnect. Codex chat.", with one full stop after "reconnect". The session row and the status bar say the same, cut with "...". The line under the buttons shows whole at every size: "Codex connection interrupted: an unsupported approval or question was received. Use Stop to reconnect." The Messages label reads "Messages in Codex history preview:": the label is the chat's title alone, and its state is in the heading above (#870). The messages are the two history rows; the queued message is gone.

**What looks off:** Nothing.

## main-codex-request-declined: A working Codex chat after a request was declined

Like main-codex-owned. As there, the Codex reply "Codex: ## What changed" is the selected message and "Queued: Run the unit tests next." sits unselected below it (#343; the earlier picture had the queued row selected). The status bar's left part reads "Codex history preview: An unsupported Codex request was declined. No permission ..." (cut with "..."), and the middle "Codex history preview: working".

**What looks off:** The notice is visible only in the status bar's left part, and cut off there. A screen reader speaks it when it arrives.

## main-codex-context: A working Codex chat with its context reported

Like main-codex-request-declined, with the reply selected and the queued row below it, and a fourth status-bar part, a button "Context 85% reported", between the middle part and "1 session needs you". The left part reads "Codex history preview: Codex's latest reported model request uses ..." (cut with "..."), and the middle "Codex history preview: working".

**What looks off:** Nothing beyond the cut status text, which is normal for that part.

## main-codex-filter: The session list showing only Codex chats, with a Provider column

The list's label reads "Session list:" (what the filter shows is the list's description, which isn't drawn, #872), and the list holds one row, "Codex history preview, Codex, Scratch, status unavailable" (selected). The right column is as in main-codex.

**What looks off:** The rest of the list is empty white. Nothing else.

## main-codex-last-message: Codex chats with the Last message column

The same filtered list with the Last message column: "Codex history preview, Codex, Codex: What changed The upload test fa..." cut at the list's edge. The heading's "## " shows as "What changed" here, without the hashes, and runs straight into the next sentence.

**What looks off:** The row is cut off at the list's edge (#180).

## main-codex-unavailable: Codex chats listed from before Codex discovery failed

The same as main-codex, except that the status bar's left part reads "Codex session discovery is unavailable. Its listed chats may be out of date."

**What looks off:** Nothing.

## main-copilot: A GitHub Copilot CLI chat in the shared window

The main window with a synthetic Copilot CLI chat added to the list and opened (#352, #355). The session list's fifth and last row, selected, reads "Copilot history preview, Copilot, Scratch, idle, active just now, external" (cut there) and is cut at the list's edge like the rows above it; the other four are Claude's. The right column's summary reads "Copilot history preview, Scratch, idle. Copilot chat, read-only." The messages list, labelled "Messages in Copilot history preview:", holds "You: Explain the upload test." and "Copilot: What changed. The upload test failed one run in ten because…" cut off at the list's edge (selected, white on Windows blue, 4.5:1). The heading's hashes show here just as they do for Claude in main-own. In place of a reply box, a read-only "About replying:" box says "This is a Copilot chat. The Chat Place currently reads its local history. Reply in Copilot CLI." Below it are "Show tool activity" (unchecked), "New Session..." and "Refresh", with no Send or Cancel. The status bar reads "Loaded Copilot history preview, 2 messages.", "Copilot history preview: idle" and a "1 session needs you" button. In High Contrast Aquatic the selected message is dark blue-grey on light aqua (#263B50 on #8EE3F0, 7.9:1), and in Desert cream on brown (#FFF5E3 on #903909, 7.0:1). The About replying text is 16.3:1 in Aquatic and 10.4:1 in Desert. dark-100 looks the same as light-100 (#177). At 175% everything is in view, larger.

**What looks off:** Nothing beyond the cut session rows, which is normal for that list.

## main-copilot-filter: The session list showing only Copilot CLI chats

View, Show Sessions, GitHub Copilot Chats. The list's label reads "Session list:" (what the filter shows is the list's description, which isn't drawn, #872), and the list holds one row, "Copilot history preview, Copilot, Scratch, idle" (selected), with the Provider column shown. The right column is as in main-copilot.

**What looks off:** The rest of the list is empty, as in main-codex-filter. Nothing else.

## main-copilot-owned: A Copilot chat started here, mid-turn, with a message queued and a draft

Like main-codex-owned, for Copilot (#352, #372). The chat's row is second in the session list and reads "Copilot history preview, Copilot, Copilot plan, Scratch, working, active..." (cut at the list's edge). The heading is "Copilot history preview, Scratch, working. Copilot chat." and the label "Messages in Copilot history preview:". The messages are "You: Explain the upload test.", "Copilot: What changed. The upload test failed one run in ten because…" cut off at the list's edge (selected, white on Windows blue, #FFFFFF on #0078D4, 4.5:1) and "Queued: Run the unit tests next.". The reply box holds "Draft of a message still being typed", with Send, Stop, Commands... and Attach Files... under it and "Copilot is working. 1 message queued." below them. The status bar reads "5 sessions: 1 needs you, 1 working.", "Copilot history preview: working", a "Context 32% reported" button and "1 session needs you". In High Contrast Aquatic the selected message is #263B50 on light aqua #8EE3F0 (7.9:1), with the usual white outlines on near-black.

**What looks off:** Nothing beyond the cut session rows, which is normal for that list.

## main-copilot-copy: A Copilot Continue Here copy, with the carried history as one row

The main window with a Copilot chat made by Continue Here opened (#423). Its row is last in the session list, selected, and reads "Copilot history preview (continued), Copilot, Scratch, idle, active just n..." (cut at the list's edge, as the other rows are). The heading is "Copilot history preview (continued), Scratch, idle. Copilot chat." and the label "Messages in Copilot history preview (continued):". The messages list holds three rows: "Earlier conversation: 2 messages from "Copilot history preview".", then "You: Now make the upload test faster." and "Copilot: It waits a fixed two seconds; I'll wait for the upload's own signal instead." (selected, white on Windows blue, #FFFFFF on #0078D4, 4.5:1). The carried history doesn't show inside the You row. Below are the reply box, Send, Stop, Commands... and Attach Files..., "Ready.", "Show tool activity", "New Session..." and "Refresh", as in main-copilot-owned. The status bar reads "Loaded Copilot history preview (continued), 3 messages.", "Copilot history preview (continued): idle" and "1 session needs you". In High Contrast Aquatic the rows are white on #202020 (16.3:1) and the selected ones dark on light aqua (#202020 on #8EE3F0, 11.2:1).

**What looks off:** Nothing beyond the cut session rows, which is normal for that list.

## shortcuts-page: Help, Keyboard Shortcuts (formatted page)

This is an 820 by 620 dialog. A web page fills almost all of it (796 by 534) inside a thin grey border, with a grey vertical scroll bar on the right. The page has a large bold "Keyboard shortcuts" heading, an intro paragraph (five lines in 0.1.7, now naming the Provider and Kind columns), then a "Moving around" heading and a two-column table, "Keys" and "What it does". Keys are in bold, and the table has thin grey grid lines and generous row padding. The text is about 12 point, noticeably bigger than the rest of the app. At the bottom right are two small buttons, "Read as Plain Text" (115 wide) and "Close".

The 2026-12-03 light and High Contrast Aquatic captures add a row to the Moving around table, "Ctrl+4" and "Go to Express, or from Express back to where you were" (#824), on one line between Ctrl+3 and F6. Nothing else moves but the rows below it. Measured contrast of the text: black on white 21:1 in light, white on #202020 16.3:1 in High Contrast Aquatic.

**What looks off:** The table's last visible row is cut through mid-line at the bottom, which is normal for a page that scrolls. The buttons look tiny next to the large page text. Nothing else.

## shortcuts-plain: Keyboard Shortcuts as plain text

The 2026-10-27 light and High Contrast Aquatic captures include Codex in the
Changed Files shortcut's text. The opening viewport and layout are unchanged;
the High Contrast scrollbar thumb shifts slightly with the new text length.
The 2026-11-02 text adds Rewind to Here (Ctrl+Shift+Z), Ask Aside (Ctrl+Shift+Y), Codex to Insert a Command, Attach Files and pasting a picture, subagents to Lists, and restored or kept chats to Shift+Delete. All of it is below the first screenful, so the pictures look as before except that the scroll thumb is a little shorter.
The 2026-11-09 light and High Contrast Aquatic captures reword the Ctrl+Shift+Z line: Codex doesn't restore files, and a Codex copy can't change files without asking (#602). It's below the first screenful, so the pictures look as before. Measured contrast of the text: black on white 21:1 in light, white on #202020 16.3:1 in High Contrast Aquatic.
The 2026-12-03 light and High Contrast Aquatic captures catch the baseline up with earlier changes: the Express section (#737, #741) and the fuller Ctrl+L Links line (#687). This PR's own change is the wording, R's "Ctrl+Enter sends, Enter starts a new line", and Ctrl+Shift+A's "a plan's note, or a reason for Deny, Enter starts a new line and Ctrl+Enter sends" (#834). All of it is below the first screenful, so the pictures look as before but for the scroll thumb.

The 2026-12-03 light and High Contrast Aquatic captures add the line "Ctrl+4: Go to Express, or from Express back to where you were" after Ctrl+3 (#824), so the lines below are one lower. Same measured contrast.

This is a smaller 620 by 520 dialog. "Shortcuts:" heads a white read-only text box 588 by 402 that fills most of the dialog. It holds the same content as plain text. It opens with a five-line paragraph about the window's three parts in Tab order, ending with Provider and Kind as default session-list columns, then section names such as "Moving around:" and "Session list:" on their own lines, and each shortcut indented two spaces, as in "Ctrl+1: Go to the session list". Long lines wrap with no hanging indent, so continuation lines start at the left margin. The text is the small standard font. A single "Close" button sits at the bottom right. The 2026-10-25 run's text adds New Agent Conversation (Ctrl+Shift+G) and the agent-conversation use of Ctrl+Shift+E (#347), What AI Knows About You with Claude or Codex (Ctrl+Shift+K, #371) and Codex's approval reviewer under Change Permission Mode (Ctrl+Shift+O, #374); all of these are below the first screenful, so the light-100 and hc-aquatic-100 pictures look as before. At 175% the first screenful now shows the longer opening paragraph, five lines, so everything below it starts two lines lower. Since the user guide review (#392), the Session list section's Ctrl+Shift+L line reads "Copy Session Link (Claude chats): ..." and wraps onto three lines at 100% (two at 150% and 175%). "Ctrl+N: New Chat Place session" is gone from that section, so Ctrl+Shift+N follows Ctrl+Shift+L directly; Ctrl+N is now listed among the shortcuts that work from anywhere, below the first screenful.

**What looks off:** Wrapped lines aren't indented, so they run into the next shortcut visually. The bottom line is cut through, as the box scrolls. Nothing else.

## user-guide: Help, User Guide (formatted page)

This dialog is laid out exactly like shortcuts-page, 820 by 620, with the web page filling the dialog and "Read as Plain Text" and "Close" at the bottom right. The page starts with a large bold heading, "The Chat Place User Guide", then five paragraphs: Windows and Mac key names; what the app is (Claude, Codex and GitHub Copilot CLI chats in one list, with **Provider** and **Kind** in bold, more providers planned, and a pointer to the "What works for each provider" table); that the app's menus say "session" where the guide says "chat"; how the guide is arranged, ending with its glossary; and the independence line naming Anthropic and OpenAI, whose second line is cut through by the bottom of the view, as the page scrolls. Since the user guide review (#392) no heading after the title is in view at 100%, 150% or 175%; the earlier picture had "Before you start" at the bottom. The scroll thumb is short, showing that the page is long. In dark-100 the page is dark grey (#1e1e1e) with light grey text (#e8e8e8, 13.6:1). In High Contrast Aquatic the page is near-black (#202020) with white text (16.3:1); in Desert, cream (#fffaef) with dark grey text (#3d3d3d, 10.4:1).

**What looks off:** Nothing.

## message-formatted: A message read as a formatted page: heading, list, code, table, link

This uses the same 820 by 620 frame as the other formatted pages, titled "Message: Claude" (it was "Message from Claude"). The page starts with a large bold "Claude" heading, who wrote the message (heading 1, #341). Below it is a smaller bold "What changed" heading, one level down, and a paragraph. In the 2026-10-22 probe only light-100 and hc-aquatic-100 were taken again; the other variants' pictures still show the page without the "Claude" heading. Next is a two-item bulleted list whose file names are in a monospaced font, then a code block of four Python lines on a pale grey (#F3F3F3) rounded box with no border. Then comes a small three-column table (File, Lines added, Lines removed) with bold headers and thin grey grid lines, which takes about half the page width. Last is a paragraph with a blue underlined link, "the issue", followed by many repeated words that wrap across the full width.

**What looks off:** Nothing in light mode, where the link is #0000EE on white (9.4:1); in High Contrast Aquatic it is #75E9FC on #202020 (11.5:1). The code box is very faint against the white page (1.1:1), so the code is set apart mainly by its font. In dark mode the page turns near-black but the dialog around it and its buttons stay light grey (#177).

## message-plain: The same message as plain text

This is a 720 by 520 dialog titled "Message: Claude" (it was "Message from Claude"; #255 named the speaker by provider). "Claude:" (it was "Claude said:") heads a white read-only text box 688 by 402, with a single "Close" button below it on the right. The box shows the raw Markdown in the small standard font: "## What changed", list lines starting with "- " and backticks, the code fenced with three backticks and "python", the table as pipe characters and dashes, and the link written out in full, "[the issue](https://github.com/example/repo/issues/42)". The text wraps at about 80 characters in places and runs wider in others. The code is in the same proportional font as everything else.

**What looks off:** The line lengths are uneven: the first paragraph wraps early, around 430 pixels, while the long paragraph uses the full width. Nothing else.

## whole-chat: View, Read Full Chat as a Web Page: every message on one page, on the selected one (#538)

This uses the same 820 by 620 frame as the other formatted pages, titled "Full chat: Fix the flaky upload test", with "Read as Plain Text" and "Close" at the bottom right. The page has already scrolled to the selected message, not its top: the scroll bar's thumb is in the middle of its track, and the first line in view, right against the top edge, is that message's large bold heading, "Claude, 07:00", in a thin rounded focus ring as wide as the text column. Below it is the same message as message-formatted: a smaller bold "What changed", a paragraph, the two-item list, the grey code block, the three-column table, then the paragraph with the blue link, whose third line is cut by the page's bottom edge as it scrolls.

**What looks off:** Nothing. The ring is #101010 on white (19:1) in light mode and #8EE3F0 on #202020 (11:1) in High Contrast Aquatic, where the page text is white on #202020 (16.3:1) and the link #75E9FC (11.5:1). The buttons look small beside the page text, as on every formatted page.

## settings: Settings, Speech tab

The 680 by 394 dialog has seven tabs across the top. Speech, Reading, Chats, Claude, API Credits and Updates keep their positions. Codex is last, with the X underlined. The pages are 640 by 280. OK and Cancel sit at the bottom right. Moving the Codex checkbox out of Chats saved 40 pixels of height on a computer without Codex. The selected tab is slightly taller and opens into the page. This update covers light and High Contrast Aquatic at 100%. Other scales and themes below describe earlier runs.

The Speech tab, selected, is the one Settings opens on. From the top: an "Announcements" group, framed, the full width of the page (620 by 91), with three choices, "Full: read the whole reply" (chosen, with the focus), "Summary: the session's name and the reply's first sentence" and "Silent: status bar only". Below the group are two checked boxes, "Announce when any listed session finishes a turn, not just the open one" (W underlined) and "Read your own messages back when they're sent" (M underlined). Then a form of three rows, labels at the left and controls lined up at x=152: "Speech engine:" with a dropdown reaching the right edge of the page (490 wide), "Automatic (your screen reader, or a system voice when none is running)"; "Speaking rate:" (T underlined) with a small greyed dropdown, "Default", and beside it "Voice and rate follow your screen reader's own settings."; and "Windows notifications:" with a dropdown, "When your sessions finish a turn, or any session needs you". About 50 pixels of empty page remain below. Text is black on #F9F9F9 (19.95:1); the focus rectangle's dots are #060606 (19.25:1); the greyed "Default" is #6D6D6D on #FAFAFA (4.96:1). At 150% (1020 by 609) and 175% (1190 by 695) everything scales up in place and fits. dark-100 is identical to light-100, pixel for pixel (#177). In High Contrast Aquatic the page is #202020 with white text (16.29:1), white outlines on the tabs, the group and the dropdowns, a solid #DFDFDF focus outline (12.23:1), the greyed "Default" #A6A6A6 (6.69:1), and OK filled light aqua (#202020 on #8EE3F0, 11.17:1). In Desert it's #202020 on cream #FFFAEF (15.65:1), the focus dots #000510 (19.6:1), and OK rust brown with cream text (7.27:1).

**What looks off:** Only Windows' own drawing. The selected tab is told apart mainly by being taller and open into the page; the Chats tab has extra space after its label. In Desert the inactive title bar's text almost vanishes.

## settings-reading: Settings, Reading tab

The same 680 by 394 dialog with Reading selected. A framed "Reading messages" group, the full width of the page (620 by 70), holds two checked boxes: "Open full messages as a formatted page (headings, lists and tables), not plain text" (P underlined, with the focus) and "Read the whole message on each item in the messages list (otherwise just its first line)" (W underlined). Below the group, "Mark changed lines with:" (M underlined) has a dropdown at its right showing "Words (Added, Removed, Unchanged)". The rest of the page, about 150 pixels, is empty. Contrast is as on the Speech tab: black on #F9F9F9, 19.95:1; white on #202020, 16.29:1, in Aquatic; #202020 on cream, 15.65:1, in Desert. At 175% both check boxes still fit on one line each.

**What looks off:** A tall empty space below the dropdown, because every page is the height of the Chats page.

## settings-chats: Settings, Chats tab

The same 680 by 394 dialog with Chats selected; this is the tallest page, and the dialog is sized for it. From the top: "Show Express at the top of the session list" (unchecked, with the focus), and on the same row "Chats Express shows at most:" with a number box showing 10; then "Recent folders New Session offers:" (F underlined) with a number box showing 20 and a "Clear Recent Folders" button (E underlined); then the unchecked box "Let agent conversations hand replies across automatically" (G underlined). Below them "History retention and kept copies:" (Y underlined) heads a read-only white box, 620 by 110 (it was 58 on the single page), showing about seven lines of the retention text with a scroll bar, and under it "Open Claude's retention settings" at the left. The button ends 10 pixels above the bottom of the page. Text is black on #F9F9F9 (19.95:1) and black on white in the box (21:1). In Aquatic the box is white on #202020 (16.29:1); in Desert, #3D3D3D on cream (10.43:1). At 175% (1190 by 695) everything fits; the box's last visible line is cut through at its bottom edge, as a scrolling box shows it.

**What looks off:** Nothing.

## settings-claude: Settings, Claude tab

The same 680 by 394 dialog with Claude selected. From the top: "Turn on Remote Control for The Chat Place's sessions, so you can reach them from claude.ai and other devices. Their conversations are copied to claude.ai and kept there. (Session, Remote Control changes one session.)" (unchecked, T underlined, with the focus), wrapped onto three lines at 100%, the last only "session.)", with its box beside the middle line. Then one row: "Claude chats kept open at once:" with a number box showing 3, and "Hours a Remote Control chat stays online:" with a number box showing 3. Then "Let Claude keep a task list in The Chat Place's sessions, as it does in the desktop app, so Tools, Tasks shows how far along it is (from the next turn)" (checked, K underlined) on two lines; "Let Claude use Chrome in Claude chats on your subscription (needs the Claude in Chrome extension; from the next turn)" (unchecked) on two lines; and "Suggest what to send next after each reply in Claude chats on your subscription (from the next turn)" (unchecked) on one line. The long labels wrap to the page's width: at 100% they're 595 to 618 wide on a 640-wide page; at 150%, 908 to 937 of 974; at 175%, 1064 to 1103 of 1142, where Remote Control takes two lines. About 125 pixels of page remain empty below. Contrast is as on the Speech tab (19.95:1 light, 16.29:1 Aquatic, 15.65:1 Desert).

**What looks off:** Nothing. Each check box sits centered beside its label's lines, so the Remote Control box is beside its middle line, as Windows draws a check box with more than one line.

## settings-api-credits: Settings, API Credits tab

The same 680 by 394 dialog with API Credits selected. Two checked boxes at the top left: "Ask before the first API-credit message in each chat" (B underlined, with the focus) and "Give the cost of each API-credit reply" (V underlined). The rest of the page, about 250 pixels, is empty. Contrast is as on the Speech tab.

**What looks off:** Mostly empty page, because every page is the height of the Chats page.

## settings-updates: Settings, Updates tab

The same 680 by 394 dialog with Updates selected. Two checked boxes at the top left: "Check for updates when The Chat Place starts" (D underlined, with the focus) and "Tell me when an update has been installed, with a link to what's new" (T underlined). The rest of the page, about 250 pixels, is empty. Contrast is as on the Speech tab.

**What looks off:** Mostly empty page, as on API Credits.

## api-keys: Tools, API Keys, with no key (#658)

600 by 680. From the top: "Key status:" over a two-line read-only box saying "Claude: No
key"; "Claude API key:" (K underlined) over a single-line box the width of the dialog less
the Add Key button at its right; Test Key and Remove Key below it at the left, both greyed
(3.6:1, Windows' usual disabled text); "Test result:" over a 100-high read-only box that
explains what Test Key does. A framed "Spending limits" group holds "Stop API chats once
The Chat Place has spent $" and "Stop any one message at about $" with their boxes (190.00
and 5.00) at the right, then "Total:" over a two-line read-only box ("Spent since the total
was reset: nothing. Held for running messages: nothing. Left: $190.00."), then Save Limits,
Reset Total... and a greyed Release Held.... Below the group, "About spending:" over a
100-high read-only note, and at the bottom Billing Page at the left and Close at the right.
Every label is above or beside its control, nothing is cut off or overlapping, and every
button has an underlined letter. Text is black on white or grey, 21:1; High Contrast
Aquatic is white on #202020 with white outlines (16.3:1), the disabled buttons #A6A6A6
(6.7:1), and Desert is #202020 on cream (15.7:1).

## api-keys-with-key: Tools, API Keys, with a key kept (#658)

The same layout. Key status says "Claude: key ending in 7Q2x, added November 16", the
button beside the key box reads Replace Key, Test Key (focused, so in High Contrast it's
filled aqua) and Remove Key are on, the Test result box says "Your key works. That test
cost less than a cent.", and the Total reads "Spent since the total was reset: $12.34. Held
for running messages: $5.00. Left: $172.66." Release Held stays greyed: nothing held is
left over from an earlier run.

## new-session-fable-plan: New Session on a Max plan (#722)

680 by 651, the New Session dialog with no API key, signed in to a Max plan: the same rows as
new-session, with Model showing Fable. The About permissions box is taller and starts with
"Fable uses your plan's Fable allowance. If a turn would go past it and be charged to usage
credits, The Chat Place stops the turn as soon as Claude Code says so, and asks each time you
send whether to use them." before the usual permissions text, all of it showing without a
scroll. On another plan (new-session), Fable isn't offered and the dialog is as before.

## new-session-api-credits: New Session with Charge to (#658)

680 by 637, the New Session dialog with a key kept: a "Charge to:" row between Title and
Model, its dropdown showing "API credits", lined up with the rows above and below. Model
shows Fable, offered on API credits (and on a Max or Ultra plan, #722). The About permissions box starts with
"Every message in this chat is charged to your Claude API key, and Fable is offered.
Claude.ai connectors aren't available on API credits. A chat's charging can't be changed
once it's made." before the usual permissions text. Without a key (new-session), there's
no Charge to row and the dialog is as before.

**Since #661 (2026-11-17), API Keys has a provider choice.** Every API Keys picture gains a "Provider:" row at the top, with a dropdown ("Claude (Anthropic)" or "Codex (OpenAI)", P underlined). The dialog stays 600 by 680: everything below moves down to make room, and the read-only boxes (Test result, About spending) are a little shorter. Nothing else in its layout changed, and nothing is cut off. The rest of the dialog follows the provider chosen: its own key, Test Key, limits, total and Release Held. Accepted in all six variants from the probe run at commit a988c51, along with New Session and New Session with Charge to. Contrast was measured as before: the text is unchanged in colour.

**Since 2026-11-18, the limit boxes start at 20.00 and 2.00 for both providers** (they were 190.00 and 5.00 for Claude, 5.00 and 0.50 for OpenAI), so the amounts in the API Keys, OpenAI and Usage pictures below change too; the pictures will be updated in the next probe run.

**Since #680 (2026-11-19), API Keys opens on Provider, and each choice says whether that provider has a key** ("Claude (Anthropic), no key", "Claude (Anthropic), key added", "Codex (OpenAI), no key"). In every API Keys picture the Provider dropdown has the focus (its dotted focus outline; in High Contrast the selected text is highlighted), and Test Key is no longer focused in api-keys-with-key. A VM screenshot at 100% shows the longer text fits the dropdown with room to spare. The probe couldn't be run for this change (the only free VM had no network to install Python), so the pictures will be retaken with the next API Keys change (#668). Usage on a chat on the subscription now has one "API credits: ..." line just before the plan's limits, instead of the full API credits section at the end.

## openai-keys-empty, -held, -testing, -failed, -updating: API Keys on Codex (OpenAI) (#661)

The same dialog with "Codex (OpenAI)" chosen. The key box is labelled "OpenAI API key:", and Key status reads "OpenAI: No key" or "OpenAI: key ending in ...".
- **The limits start at 5.00 and 0.50.**
- **The Total box begins "Estimated OpenAI costs."**, then spent, held (with how much is held for messages no longer running) and left. Release Held is on when something is held that nothing is running for.
- **Testing:** "Testing the key..." while a test runs. **Failed:** the refusal in plain words. **Updating:** saving a new key.
- **"About spending"** names the OpenAI account.

The keyboard walk in the VM (ClaudeTesting-2 on THESTADIUM) reached every control by Tab, wrapped round to Provider, reversed with Shift+Tab, and left with Escape.

## openai-usage and openai-properties: an OpenAI API chat (#661)

- **Usage** lists "OpenAI API credits: estimated spending ... of $5.00", the chat's cost, the date of the prices, what's held and what's left (written "$0.50" here, but "50 cents" in API Keys), the last stopped message's at-most estimate, and that limits are approximate.
- **Properties** adds "Charged to: OpenAI API credits", "Spending on API credits by this chat", and the model chosen (gpt-5-nano).

## main-api-chat: A chat on API credits (#658)

The main window, 1000 by 720, with a chat on API credits loaded. The title bar reads
"Release notes on credits, API credits — The Chat Place"; its session row reads "Release
notes on credits, Claude, Claude API credits, Scratch, idle, ..." (since #684, Charged to is
shown at first and the title no longer has ", API credits"; every own chat's row also gains
"Claude subscription" or similar after Provider, so every main-window picture with one of The
Chat Place's own chats in the list is wider in that row, and Session List Columns shows twelve
columns with Charged to third. The probe couldn't run for #684 (no networked VM was free);
these pictures are retaken with #668's run); the heading above the messages
ends "on API credits."; the messages list's label ends "API credits)". The status bar gains
a button between the chat's state and "1 session needs you": "API credits: this chat
$0.42, The Chat Place $0.42 of $190", black on white (20.6:1; 15.7:1 in Desert). The
visible "Your message (Ctrl+Enter sends):" label doesn't say API credits; the box's
accessible name does.

Since #692 the session row gains the Cost column after Charged to ("…, Claude API credits, 42
cents, Scratch, …"), the reply's row in the messages list ends "Cost: 42 cents", and Session
List Columns shows thirteen columns with Cost fourth. The probe wasn't run for #692 (no VM
from that session); these pictures are retaken with the next run.

## sounds: Tools, Sounds

A dialog titled "Sounds", 546 by 633 at 100%. At the top, two check boxes, "Play sounds" and "Disable Windows sound for The Chat Place's notifications" (Mute all sounds left the dialog in #596: Tools, Mute All Sounds is the place for it). Below them, four labeled drop-down lists in a column: Volume (80%), Sound scheme (Glass), Tool sounds play for (The open chat only) and Other sounds play for (The open chat and every chat in the list). Then three buttons side by side, "Scheme Actions...", "Browse Gallery..." and "Sound Tutorial..." (U underlined). Then "Sound events (28 of 28 events have a sound):" over a list filling the middle, its first row "Tool ran: Tick" selected. The list shows about 18 rows ("Tool ran: Tick", "File changed: Write", "Still working: Hum", "Message sent: Send", "Message queued: Hold", "Message steered into the turn: Bend", "Steered message taken: Taken", "Queued message sent: Release", "Queued message removed: Withdraw", "You stopped a turn: Stop", "Reply finished: Rise", "Another chat finished: Low rise", "Agent reply handed on: Pass", "Ask Aside answered: Aside", "Needs you: Call", "Answer sent: Answer", "Turn failed: Fall", "Message not sent: Bump", with "Ask Aside not answered: Aside fall" half shown at the bottom edge) and a vertical scroll bar for the rest ("Ask Aside not answered: Aside fall", "Service trouble: Waver", "Usage or context warning: Alert", "Conversation compacted: Settle", "Message from another session: Knock", "Prompt suggested: Taps", "Reached the end of a list: Edge", "Moved into another topic: Open", "Top of a topic: Ceiling", "Bottom of a topic: Floor"). Below it a row with "Sound:" and a drop-down (Tick), then Preview, Choose File... and Remove File..., the last greyed because Tick isn't a file of your own. OK and Cancel at the bottom right. (#250, sound schemes; the remade sounds, 2026-11-07, and Queued message deleted, #581, renamed Queued message removed in #599; Tool sounds play for, Write and Answer sent, #588; Agent reply handed on, #590; no mute check box and the Sound Tutorial button, #596; Prompt suggested, #474; Reached the end of a list, #714)

**What looks off:** Nothing at 100%: every row fits its width and no text is cut off, and "Tool sounds play for:" fits its column; the half-shown last row is the list scrolling, not clipping. The three buttons fit in a row at 100% and 175%, and "Sound Tutorial..." measures black on #FDFDFD (20.6:1), white on #202020 in High Contrast Aquatic (16.3:1), on the #596 run. The labels are black on #F0F0F0 (18.4:1), the drop-downs black on #FDFDFD (20.7:1), the selected row white on #0078D4 (4.5:1) and the other rows black on white (21:1), measured on the #588 run. At 175% (960 by 946) nothing is cut off; the events list shows about 13 rows and scrolls for the rest. High Contrast Aquatic keeps every control visible, the list white on #202020 (16.3:1), the selected row #202020 on aqua #8EE3F0 (11.2:1), the scroll bar drawn with arrows, and Remove File visibly greyed.

## sounds-own-scheme: Tools, Sounds on a scheme of your own

The same dialog on "Quiet evenings", a scheme of your own. The events label reads "Sound events (4 of 28 events have a sound):". Rows read "Tool ran: Tick (Soft bell)", "Reply finished: Rise (Wood)", "Needs you: Call (Glass)" and "Turn failed: Fall"; the other twenty-four, "Queued message removed", "Agent reply handed on" and "Answer sent" among them, say "None". The third drop-down is labeled "Tool sounds play for". The list scrolls as in sounds. The Sound drop-down shows "Tick (Soft bell)".

**What looks off:** Nothing. The longest row ("Message steered into the turn: None") and the drop-down's "Tick (Soft bell)" fit without cutting off. High Contrast Aquatic as in sounds.

## sound-gallery: Tools, Sounds, Browse Gallery

A 546 by 433 dialog titled "Sound Scheme Gallery". At the top, a status line "2 schemes.". "Sound schemes:" labels a list with two rows: "Rain at Night, by Synthetic Author. 12 of 28 events have a sound." (selected) and "Bright Bells, by Another Author. 15 of 28 events have a sound. Added." "Details:" labels a read-only box below with the selected scheme's description, author and license on two lines. Add, Reload and Close sit at the bottom right.

**What looks off:** Nothing. Both rows and the details fit at 100% and at 175% (960 by 760). High Contrast Aquatic draws the list, the details box and the buttons in the theme's colors, the selected row in aqua with dark text.

## sound-tutorial: Help, Sound Tutorial

A 440 by 560 dialog titled "Sound Tutorial", resizable. At the top, two lines of black text on the dialog's light grey: "Arrow to an event and press Space to hear it in the Glass scheme. Change sounds in Tools, Sounds." Below, "Sound events:" (E underlined) labels a white list filling most of the window, with the 28 event names one per row, from "Tool ran" (selected, white on blue, 4.5:1) through "Agent reply handed on" (after "Another chat finished") and "Answer sent" (after "Needs you") to "Message from another session", "Prompt suggested", "Reached the end of a list", "Moved into another topic", "Top of a topic" and "Bottom of a topic". 26 rows fit, with a scroll bar for the last two (#780; with 25 the list was just full, #474, #714). A single Close button sits at the bottom right. Text is black on #f0f0f0 (18.4:1) and on the list's white (21:1). (#250)

## sound-tutorial-from-sounds: Tools, Sounds, Sound Tutorial

The same dialog, opened by Tools, Sounds' Sound Tutorial button, on the Wood scheme. The top text reads "Arrow to an event and press Space to hear it in the Wood scheme. Changes you've made in Sounds play here, even before you choose OK.", two lines at 100% and at 175% (750 by 946), wrapping after "Changes" at 100%. Everything else is as in sound-tutorial. (#596)

**What looks off:** Nothing. The longer second sentence fits on its line without cutting off at 100% and 175%. High Contrast Aquatic shows it white on the theme's dark background, the selected row dark on aqua, and Close drawn in the theme's colors.

**What looks off:** Nothing. Every name fits without cutting off, at 175% too, where the window is 750 by 946 and all 23 rows still show, with no scroll bar. High Contrast Aquatic draws it white on #202020 (16.3:1), the selected row aqua with dark text (11.2:1).

## settings-codex, Codex installed

The seventh tab has three checkboxes at the upper left. Include Codex chats is checked and has the focus rectangle. Start new Codex chats read-only and Remember the model and effort for new Codex chats on my ChatGPT subscription are unchecked. The rest of the page is clear. Text is black on #F9F9F9 (19.95:1) and the focus dots are #060606 (19.25:1). In Aquatic the text is white on #202020 (16.29:1) with a #DFDFDF outline (12.23:1). The native light tab frames and inactive button borders remain faint (1.20:1 and 1.35:1).

At 150% the window is 1020 by 549. The longest checkbox, Remember the model and effort, fits on one line in 689 by 25 pixels. The three labels and the focus rectangle are fully visible. OK and Cancel are 114 by 36 at the lower right.

## settings-codex-missing, Codex unavailable

The first box is unchecked. A labeled, read-only field 72 pixels high shows the installation instructions. The page keeps the same size. The field has a faint grey Windows border (#ABADB3 on #F9F9F9, 2.13:1). In Aquatic the border is white.

At 150% the installation message fits on one line in the 954 by 108 field. It ends well before the scroll bar.

## new-session-codex-remembered, waiting for the model list

The New Session form has Codex selected at the top. Below Title, Model shows “gpt-5.5 (remembered)”. About models sits below it, then Effort shows “High”. The permissions text and first message fill the lower part of the window. Start and Cancel are at the lower right.

At 150% the window is 1020 by 968. The two choices are 639 by 33 and both values fit. The long test folder extends beyond its field. About permissions shows five complete lines and part of a sixth, with a vertical scroll bar. At 100% all of the permissions text is visible. Light uses black on white (21:1) and faint native field borders (#ABADB3 on #F0F0F0, 1.97:1). Aquatic uses white on #202020 (16.29:1).

## settings-copilot: Settings once Copilot CLI has a session

Since #939, Settings opens on the Chats tab in this picture. The dialog is 680 by 459, 25 pixels taller than settings, for the unchecked "Include GitHub Copilot CLI chats (preview; restart required)" (I underlined) between the Codex box (two lines, Codex not installed) and the agent-conversation box. Every page grows with it, so nothing scrolls; the retention button ends 10 pixels above the page's bottom. At 175% the dialog is 1190 by 735 and everything fits.

**What looks off:** Nothing.

## settings-speech-problem: Settings after an announcement wasn't spoken

Since #939, the Speech tab. The same 680 by 394 dialog, with a read-only box (490 by 44) under the Speaking rate row, lined up with the dropdowns, reading "Last announcement not spoken: JAWS is running but refused the text." "Windows notifications:" and its dropdown move down below it and end 12 pixels above the bottom of the page, so the page doesn't scroll (the single page scrolled here). The box is 2 pixels right of the dropdowns (154 against 152), as Windows draws a text box beside a dropdown. In High Contrast the box has a white (Aquatic) or dark (Desert) outline, with the theme's text colors. At 175% everything fits.

**What looks off:** Nothing.

## new-session: File, New Session

This is a 680 by 635 dialog laid out as a two-column form. The labels on the left are Folder, Work in, Branch, Start from (#561), Title, Model, Effort (#189) and Permission mode. Start from sits between Branch and Title, greyed out like Branch until a new worktree and a new branch are chosen, showing "The remote's main branch, fetched first". The row makes the dialog 15 pixels taller, and the First message box 16 pixels shorter, 87 high. Every field starts at x=241, because the Branch label, "Branch (choose one, or type a new name):", is long. The Folder dropdown is 413 wide, as wide as the other fields, showing a long path highlighted in blue; "Browse..." and "From GitHub..." sit on their own row under it, lined up with the field (#178 moved them there from beside it). Work in shows "The folder as it is (not a git repository, so no worktree)". Branch and its field are greyed out, and the greyed label has no underlined letter (#515): #A0A0A0 on #F0F0F0, 2.3:1, and #A6A6A6 on #202020, 6.7:1, in High Contrast Aquatic. Effort's dropdown shows "Default (your Claude Code setting)", like Model's, and Permission mode shows "Auto: Claude decides what is safe to run without asking". Under Permission mode, lined up with the fields, is a "Chat Options..." button (h underlined) with "None chosen" beside it (#468). Below the form, "About permissions:" heads a read-only box 72 tall, which shows its whole four-line explanation, effort included, with a scroll bar. "First message:" heads an empty box (644 by 117) that takes about a fifth of the dialog, room for seven lines (it was 148 tall). "Start" (default) and "Cancel" are at the bottom right.

**What looks off:** The label column is about 230 wide for mostly one-word labels, which leaves a wide empty gutter. A long path still shows only its end in the Folder box. The Title box is 2 pixels right of the dropdowns above and below it (243 against 241); that is how Windows draws a text box beside a dropdown (#178 leaves it).

## github-repos: New Session, From GitHub: your repositories

This is a 720 by 520 dialog. "Search your repositories:" heads a full-width search box with a blue underline (it has focus). "Repositories (3 of 3):" heads a white list 688 by 347 that takes about two thirds of the height. It shows "probe/AIChat: The Chat Place: a reader for Claude Code sessions" (selected), "probe/website: The Idea Place website" and "probe/notes, private: Private notes". Under the list, one line says "For any other repository, type owner/name in the search box.", and the next gives the folder the repository will be cloned into, a long path ending "...Projects\AIChat, if it isn't there yet." "Use" (default) and "Cancel" are at the bottom right.

**What looks off:** The list is mostly empty with three rows, and private repositories are marked only by the word "private" in the row. Nothing else.

## continue-here: Continue Here (a desktop session)

This uses the same 680 by 620 frame and form style as New Session, but with a narrower label column (fields start at x=114). The rows are Folder (since #468 a one-line read-only box showing a full path, with no scroll bar or arrows, filled the dialog's own light grey inside a thin grey border, where the Title box below it is white; black on #F0F0F0, 18.4:1, and white on #202020, 16.3:1, with a white outline, in High Contrast Aquatic), Title ("Fix the flaky upload test (continued)"), Model, Effort (both "Default (your Claude Code setting)") and Permission mode ("Auto: Claude decides what is safe to run without asking"). Under Permission mode, lined up with the fields, is a "Chat Options..." button (h underlined) with "None chosen" beside it (#468). "About continuing:" heads a 132-tall read-only box that shows both paragraphs of its note whole, the first now ending "The copy starts with nothing allowed beyond its permission mode." (#332), and "First message:" heads a large empty box 150 tall, about a quarter of the dialog (it was 181; the new row took the rest), with the text cursor in it. "Start" (default) and "Cancel" are at the bottom right.

**What looks off:** The Title box now shows the title from its start, and the About box its whole note (#178 fixed both). The fields' left edges differ by 2 pixels (Folder and Title 116 to 656, the three dropdowns 114 to 654, Chat Options starting at 114). In High Contrast Aquatic Folder and Title look alike, both #202020 with a white outline, because that theme's button colour and box colour are the same. Its label column also differs from New Session's, although the two dialogs look like a pair (#178).

## update-installed: After an update is installed

This is a tiny 272 by 126 dialog. One line of text reads "The Chat Place was updated to 0.2.0." Below it are two buttons side by side: "See what's new in 0.2.0" (141 wide, the default, outlined in blue) and "Close". The margins are 16 pixels, wider than the 8 to 10 used in the other dialogs.

**What looks off:** Nothing. It is compact and tidy, and it is the only dialog with 16-pixel margins.

## permission: Claude asks permission to run a command

This is a 700 by 540 dialog. "Request:" heads a large read-only box (668 by 340, about 63% of the dialog). It holds "Claude wants to run git push origin release/0.2.", a blank line, "Bash command:" and the command, and the rest of the box is empty. "Reason to give Claude if you deny (optional):" heads a box 668 by 50, room for two or three lines, with a scroll bar (Enter starts a new line in it, #591). It looks as the one-line box did, only taller: white, with the system's gray line along the bottom, #838383 on #F0F0F0 (3.33:1); its outline is white on #202020 in High Contrast Aquatic (16.29:1) and #202020 on #FFFAEF in Desert (15.65:1). At the bottom right are three buttons: "Allow", "Deny" and "Answer Later". Deny is outlined in blue as the default button. A small resize grip sits in the bottom-right corner.

**What looks off:** The request box is mostly empty white space for a four-line request. The default button is Deny, not Allow (this may be intended). The command is in the same proportional font as the prose, so it doesn't stand out as code.

## question: Claude asks questions (one choice and several choices)

This is a 700 by 591 dialog. At the top, "Question:" labels a read-only box 671 pixels wide and 120 tall, with the focus (a caret at its start). It holds both questions in full, one per line: "Branch: Which name should the release branch use?" and "Checks: Which checks should run first?" (#415). Below it, the first framed group, titled "Branch" (only the short name since 0.6.9), holds three radio buttons, "release/0.2: Matches the last release", "v0.2-prep: Shorter" and "Other (type below)", with a full-width text box below them, 646 by 50: room for two or three lines, with a scroll bar, as Enter starts a new line in it (#591). The second framed group, "Checks", holds four unchecked check boxes (Unit tests, Smoke test, Lint, Other (type below)) and its own box of the same size. The boxes look as the one-line boxes did, only taller: white, with the system's gray line along the bottom, #838383 on #F0F0F0 (3.33:1). "Send Answers" (default), "Don't Answer" and "Answer Later" sit at the bottom right. Label contrast is measured at 18.43:1 in light (#000000/#F0F0F0), 16.29:1 in High Contrast Aquatic (#FFFFFF/#202020) and 15.65:1 in Desert (#202020/#FFFAEF).

**What looks off:** Nothing. The Question box has room to spare for two short questions; it's sized for the text a chat writes before asking. At 175% it stays inside the dialog, with the buttons in view.

## question-preview: Claude asks about text it wrote just before, with an option's preview (#415)

A 700 by 582 dialog titled "Claude asks: Visual probe". The Question box at the top, with the focus, shows what Claude wrote before asking: "Here's the announcement for the release:", a blank line, the one-paragraph announcement, a blank line, then "Mastodon: Post this announcement to Mastodon?". One framed group follows with "Post it: Post it publicly", "Change it: Say what to change", "Don't post" and "Other (type below)" with its text box, 50 pixels tall (two or three lines, #591). Then "Preview:" (V underlined) labels a second read-only box, 120 pixels tall, showing Post it's preview: the announcement, a blank line and the release link. Send Answers (default), Don't Answer and Answer Later are at the bottom right. In High Contrast Aquatic both boxes have white text on near-black with white outlines, and the group box is outlined in white; in Desert they're dark on cream. At 175% everything scales up and still fits, with the buttons in view. Contrast is as in question.

**What looks off:** Nothing. Long text wraps inside each box rather than widening the dialog.

## usage-credits: Use usage credits? (#722, #745)

A 512 by 128 dialog titled "Use usage credits?". Its question wraps onto two lines: "Turns on Fable are now charged to usage credits, past your plan's Fable allowance. Send this message to Visual probe on usage credits, change the model, or cancel?" Three buttons sit at the bottom right: "Use Usage Credits" (no underlined letter, on purpose, so no key spends), "Change Model" (M underlined) and "Cancel", which is the default and has the focus (blue-outlined; in High Contrast Aquatic filled aqua). In High Contrast Aquatic the text and the other buttons are white on near-black. Seen in light-100 and hc-aquatic-100 at commit ad93ec27.

**What looks off:** Nothing.

## plan: Claude's plan to approve

This is a 760 by 600 dialog. "Plan:" heads a large read-only box (728 by 385, about 64% of the height) showing the plan as raw Markdown: "# Plan" and three numbered steps, with the rest of the box empty. Below it are two form rows. The first is "With Approve, carry on in:" (it was "If approved, carry on in:" until #738) with a dropdown reading "Auto: Claude decides what is safe to run without asking". The second is "Note (for Keep Planning or Don't Start):" (was "What to change (for Keep Planning):"), its label level with the top of a box room for two or three lines, with a scroll bar (Enter starts a new line in it, #591). Five buttons sit at the bottom right: "Read Formatted...", "Approve", "Approve, Don't Start" (new in #738, D underlined), "Keep Planning" (outlined in blue as the default) and "Answer Later"; the new button moved Read Formatted and Approve 134 pixels to the left. In High Contrast Aquatic the buttons are white-outlined on near-black and Keep Planning is filled aqua. At 175% all five labels fit their buttons, with the row still inside the dialog. Seen in light-100, hc-aquatic-100 and light-175 at commit c8e4791d.

**What looks off:** The default button is Keep Planning, not Approve (on purpose: Enter never approves). There is a larger gap between Read Formatted and Approve than between the others. The plan box is mostly empty.

## manage-groups: Session, Manage Groups

This is a small 480 by 420 dialog. "Groups:" heads a white list (448 by 302, about three quarters of the dialog). It holds "Releases, 2 sessions" (selected) and "Website, 0 sessions". Along the bottom, "New...", "Rename..." and "Delete..." sit at the left and "Close" at the right, all the standard 75-wide buttons.

**What looks off:** Nothing.

## command-picker: Insert Command or Skill

This is a 720 by 520 dialog laid out like From GitHub. "Search:" heads a full-width focused search box. "Commands and skills (3 of 3):" heads a white list 688 by 371 that fills most of the dialog. Its rows are "/blog-publish: Publish a post to the blog" (selected), "/compact <optional instructions>, Claude Code: Clear history but keep a summary" and "/context, Claude Code: Show what's using the context". "Insert" (default) and "Cancel" are at the bottom right.

**What looks off:** The row format isn't consistent: the first row uses a colon after the name, and the others use a comma and "Claude Code:". Nothing else.

## bug-report: Help, Report a Bug

This is a 660 by 640 dialog. It is a stack of labelled boxes, each the full width (628): "Summary (the issue's title):" with a single line (focused, blue underline), then three empty 95-tall boxes, "What happened", "What you expected (optional)" and "Steps to reproduce (optional)". Below them, "What the report includes besides your words (no session titles, folders or messages):" heads a read-only box of the same height listing the version ("The Chat Place: 0.3.3 (run from source)" in the 2026-10-31 run), Windows, Python, wxPython ("4.3.2 msw (phoenix) wxWidgets 3.3.4"), "Claude Code: 2.1.286 (Claude Code); signed in (Max plan)" and, on its sixth line, the Codex line (#464), with a scroll bar for the rest: Copilot CLI, the announcements, list and display lines, and the session counts by provider. A note in the small standard font follows on two lines, "Open on GitHub needs access to the app's repository on GitHub. Without it, use Copy Report and email the report to" and "support@theideaplace.net.", and then "Open on GitHub" (default), "Copy Report" and "Cancel" at the bottom right.

**What looks off:** Nothing. The note now wraps, so the support address shows in full, and the read-only box shows its six lines whole. The version lines change with every release and every wxPython the test VM installs, so this screen shows as changed after each one.

## find-all: View, Find in All Sessions: the results (#109)

This is an 820 by 520 dialog titled 'The Chat Place: 6 results for "the", Find in All Sessions'. "Results:" heads a white list that takes most of the dialog, with six rows, the first selected in blue. Each row is the session, who wrote the message, when, and the words around the match, such as "Fix the flaky upload test, You, 6 October 07:00: Thanks. Which branch name should the release use?". "Searched:" heads a two-line read-only box: '6 messages in 2 sessions contain "the". Searched 2 sessions. 2 had no transcript to read.' "Go to Message" (the default) and "Close" are at the bottom right. In High Contrast Aquatic it follows the theme: a dark background, outlined controls, the selected row and the default button in the theme's highlight.

**What looks off:** Long rows are cut at the list's right edge, with no horizontal scroll bar, as in the other lists (a screen reader reads the whole row). A heading and the text after it run together ("What changed The upload test…"). Nothing else.

## code-blocks: Tools, Lists: a message's code blocks (#279)

Code blocks, links and changed files are now kinds in one dialog, Tools, Lists, 820 by 660 and titled "Lists: " and the session's name ("Lists: Fix the flaky upload test"). From the top: "Show items from:" beside a small dropdown, "This message"; then "Kinds:", a white list the full width (788 by 111) with seven rows, each with its count: "Code Blocks (1)" (selected in blue), "Links (1)", "Changed Files (0)", "Commands (1)", "Decisions (0)", "Tasks (0)" (#231) and "Subagents (0)" (#468), all seven in view. Below that the chosen kind's page, lined up with Kinds at the same left and right edges: "Filter:" over an empty one-line box, "List: Code Blocks (1):" over a white list 788 by 120 holding "Python, 4 lines: def finish(self):", selected, and "Details:" over a box 788 by 170 showing the four lines of code in a monospaced font with their indentation. "Copy" sits at the right under the page, and "Close" directly below it, the same width and right-aligned with it. In High Contrast Aquatic the dialog is near-black (#202020) with white text (16.3:1) and white outlines; the selected rows are light aqua (#8EE3F0) with dark text (#263B50 at the letters' cores, 7.9:1); the code is white.

**What looks off:** Close is 14 pixels further right than the page's buttons above it (#288). Most of the list is empty with one item.

## links: Tools, Lists: Links (#190, #279)

The same Lists dialog, opened on Links with "Show items from" set to "The whole chat". "Links (1)" is selected in Kinds. "List: Links (1):" holds one row, "the issue, github.com/example/repo/issues/42. Claude, 1 message ago", selected, and Details shows "the issue" and the full address on the next line. Under the page are "Open", "Copy" and "Copy as Markdown", and "Close" below them. High Contrast Aquatic follows the theme as in code-blocks. Over the whole chat, Kinds now also says "Changed Files (1)" (it was 0: the made-up session's code-reviewer subagent changed a file, #468) and "Subagents (2)".

**What looks off:** Nothing; the page lines up with Kinds and Close lines up with the buttons above it (#288).

## changes: Tools, Lists: Changed Files (#279)

The Lists dialog on "Changed Files (1)", for "Visual probe". The list holds "uploader.py, 2 lines added", selected. Details is in a monospaced font: the file's full path followed by ": 2 lines", with "added." wrapped onto the next line, a blank line, "A change:", two "Added:" lines and an "Unchanged:" line. "Copy" is under the page and "Close" below it. High Contrast Aquatic follows the theme as in code-blocks. Kinds' last row is "Subagents (0)" (#468).

**What looks off:** The path's line wraps before "added.". Close now lines up with Copy (#288).

## lists-commands: Tools, Lists: Commands (#279)

The Lists dialog on "Commands (1)", for "Fix the flaky upload test", over the whole chat. "List: Commands (1):" holds "pytest tests/test_upload.py -q. done", selected, and Details, in a monospaced font, shows "Command:", the command, a blank line, "Output:" and "1 failed, 11 passed". Copy is under the page and Close below it. High Contrast Aquatic follows the theme as in code-blocks. Over the whole chat, Kinds now also says "Changed Files (1)" (it was 0: the made-up session's code-reviewer subagent changed a file, #468) and "Subagents (2)".

**What looks off:** Nothing; Close lines up with Copy (#288).

## lists-decisions: Tools, Lists: Decisions (#279)

The Lists dialog on "Decisions (2)", over the whole chat. The list holds two rows, newest first: "Run the slow tests too? Not answered" (selected) and "Which branch should the release use? You answered: release/0.2". Details shows "Run the slow tests too?", a blank line and "Not answered." in the standard font. Copy is under the page and Close below it. High Contrast Aquatic follows the theme as in code-blocks. Over the whole chat, Kinds now also says "Changed Files (1)" (it was 0: the made-up session's code-reviewer subagent changed a file, #468) and "Subagents (2)".

**What looks off:** Nothing; Close lines up with Copy (#288).


## lists-tasks: Tools, Tasks: Claude's task list (#231)

The Lists dialog opened with Tools, Tasks, on "Tasks (3)" over the whole chat, for "Fix the flaky upload test"; Tasks is the sixth row of Kinds, selected. "List: Tasks (3):" holds the steps in Claude's order, each its name then its state: "Find why the upload test fails. Done" (selected), "Make the retry wait for the server. In progress" and "Run the whole test suite. To do". Details shows "Find why the upload test fails", a blank line and "Done. Task 1 of 3." in the standard font. Copy is under the page and Close below it. High Contrast Aquatic follows the theme as in code-blocks. Over the whole chat, Kinds now also says "Changed Files (1)" (it was 0: the made-up session's code-reviewer subagent changed a file, #468) and "Subagents (2)".

**What looks off:** Nothing.
## usage: Tools, Usage and Context

This is a 751 by 360 dialog, one of the smallest. "Usage and context:" heads a white list 722 by 258 with two rows. The first, selected, is "Visual probe: Context: 2 tokens used; the window's size isn't known until this session or another on the same model runs a turn here.", and it fits in full, ending a few pixels short of the list's right edge. The second is "Usage limits: not known until a Chat Place session runs a turn." "Copy", "Copy All" and "Close" are at the bottom right.

**What looks off:** Most of the list is empty. The dialog is now wide enough for the first row, but only just.

## about-you: Tools, What AI Knows About You (Claude)

This is the largest dialog, 860 by 700, titled "What AI Knows About You" (#305). Two lines of black text run across the top: "Local customization files, not an account-wide memory or active-context report." and "Edit opens a file in your editor; Reload reads your changes." Neither reaches the right edge. "Provider:" heads a dropdown the full width of the dialog showing "Claude". "Kind:" heads a list (828 by 120) with seven rows, such as "Instructions, 1 item: What you've told Claude to do in every session (CLAUDE.md), and in each project" (selected, with the focus outline), "Memories, 0 items..." and "Skills, 1 item...". "Items:" heads a second list (80 tall, room for five rows) with one selected row. A "Location:" row has a read-only grey box with a path. "Contents:" heads a text box (233 tall) showing "# How I like to work" and "Test everything.". Five buttons sit at the bottom right: "Edit in Your Editor", "Show in Folder", "Copy Path", "Reload" and "Close". In High Contrast Aquatic the dialog is near-black with white text (16.3:1) and the selected rows dark blue-grey on light aqua (7.9:1); in Desert, near-black on cream (15.7:1) with cream on brown selected rows (7.0:1). dark-100 looks the same as light-100 (#177).

**At 150% and 175%:** all five buttons stay in view. At 175% (1505 by 956, as tall as the screen allows) Contents is 175 tall and shows both lines of the file; before #368 the Provider row had left it 70 tall, two lines, because the Items list kept 140. The Kind list cuts its seventh row, "Settings", at 175% and scrolls, as before #305.

**What looks off:** Both lists show a selected row at once, so it isn't clear which has focus (as in #181). The Location row puts its label beside the box while every other field has its label above. The five buttons have uneven widths (75 to 116).

## about-you-codex: What AI Knows About You with Codex chosen

The same dialog with "Codex" in the Provider dropdown, reading a synthetic Codex folder. The Kind list has five rows, all naming Codex: "Instructions, 1 item: Instructions for Codex (AGENTS.md and AGENTS.override.md)" (selected), "Memories, 0 items: Local Markdown memories saved in Codex's memories folder", "Skills, 1 item: Packaged instructions for Codex tasks", "Prompts, 0 items: Saved prompts in Codex's prompts folder" and "Settings, 0 items: Codex configuration; project settings apply only to trusted projects", leaving two empty rows. Items holds "AGENTS.md — How I like to work" (selected), the Location box ends "codex\AGENTS.md", and Contents shows "# How I like to work" and "Test everything.". No Claude wording is left on screen. The variants differ as in about-you.

**What looks off:** As in about-you.

## properties: Session, Properties of a session (#214)

This is a 976 by 360 dialog titled "Properties of Visual probe", laid out like Usage and Context. "Properties:" heads a white list 944 by 258 with one fact per row: "Title: Visual probe" (selected), "Provider: Claude" (#255), "Kind: Chat Place session", the folder's full path, "Status: Idle", "Started" and "Last activity" with a date and "(just now)", the model of the latest reply and the model chosen, effort, "Agent: none", "Output style: your setting" and "Instructions for this chat: none" (#468), permission mode, then counts: messages, your messages, Claude's replies, tool calls, links, code blocks and files changed. More rows than fit, so it has a vertical scroll bar. "Copy", "Copy All" and "Close" are at the bottom right. The probe shows a fixed date and time, so the picture is the same every run.

**What looks off:** Nothing in particular: every row fits the width.

## codex-new: File, New Session with Codex chosen as Provider

The New Chat Place Session dialog, 680 by 635 (15 taller than for Claude, #368). Labels sit in a column on the left and their controls in a column from x=243 to the right edge: "Provider" (a dropdown showing "Codex", with the focus outline), "Folder" (a dropdown with the folder's path, cut at the right edge), "Browse..." and "From GitHub..." under it, "Work in" ("The folder as it is (not a git repository, so no worktree)"), "Branch" (greyed out and empty), "Title" (an empty box), "Model" and "Effort" (greyed out, both "Codex's default" since #596, which were "Configured Codex model" and "Configured Codex effort"; their labels stay black, 18.4:1, and neither they nor Branch's greyed label has an underlined letter, #515), and "Permission mode" ("Can edit files in this folder; asks before anything else"). Since #570 and #558 a greyed "Start from" row sits under Branch and a "Chat Options..." button with "None chosen" under Permission mode, as in codex-models (the 2026-11-09 pictures are 680 by 697). Below them "About permissions:" heads a read-only box the full width, 132 tall (it was 102; #374), with an eight-line paragraph: ChatGPT sign-in, "Choose a model and effort level, or leave them on Codex's default." (#596), "Choose read-only or allow edits in this folder, with human or automatic approval review. Human requests appear in Answer.", what automatic approval review does and doesn't do, that network access and temporary folders outside the folder still need approval, "Saved user/system rule files in effect: 2", the saved always-allow commands, refused project rules and "Model choices load in the background." The text fills the box, which has a scroll bar. "First message:" heads an empty box 72 tall, four lines (it was 87 before #374, and 57 after it until #368 made the dialog grow to keep four lines), and "Start" (default) and "Cancel" are at the bottom right. The greyed text is #6D6D6D on #FAFAFA (5.0:1); in High Contrast Aquatic it is #A6A6A6 on #202020 (6.7:1), and the default Start button is light aqua (#8EE3F0) with dark text (#263B50, 7.9:1).

At 175% the dialog is 1190 by 956, as tall as the screen allows. The About box gives up height so First message keeps four lines (#368): it is 171 tall, shows five lines of the paragraph with the sixth cut through at its bottom edge, and has a scroll bar for the rest. First message is 141 tall, with Start and Cancel below it. Before #368 the About box showed the whole paragraph and left First message one line tall.

**What looks off:** The folder path is cut at the dropdown's edge, as long paths are in any dropdown. At 175% the About box's last visible line is cut through, as in any box that scrolls.

## codex-models: New Codex chat with the models Codex offers

Updated from the 2026-11-06 light-100 and hc-aquatic-100 pictures. The dialog is
680 by 697, 62 pixels taller than the prior 680 by 635 baseline. Provider, with
Codex selected and a dotted focus rectangle, is at the top. Then come Folder,
Browse and From GitHub, Work in, Branch, and the new Start from dropdown,
which is greyed out and reads "The remote's main branch, fetched first".
Title, Model ("Synthetic Codex model"), Effort ("Extra high") and Permission
mode follow. Under Permission mode, Chat Options and "None chosen" occupy a
new row. The two added rows each take 31 pixels. The About permissions box
remains 132 tall, with all eight lines visible; the empty First message box
remains 72 tall. Start and Cancel sit at the bottom right. The lower content
and buttons moved down 62 pixels. No controls overlap or run outside the window.

Light uses black text on white (21:1) and light grey #F0F0F0 (18.4273:1).
Provider's dotted focus is #020202 on #FDFDFD (20.3974:1). High Contrast Aquatic
uses white text and outlines on #202020 (16.2933:1), with a light #DFDFDF focus
mark (12.2263:1) and an aqua Start button. Disabled rows remain subdued.

**What looks off:** The long folder path is clipped at its dropdown edge, as
before. Native light text-box borders remain #ABADB3 against #F0F0F0 (1.9687:1)
and white (2.2436:1), below the review's 3:1 target; this is the existing native
border limitation tracked in [#532](https://github.com/TheIdeaPlace/AIChat/issues/532).
No new layout defect was observed. The resized pictures cannot produce a pixel
diff, so the new pictures and prior baselines were inspected directly. Higher
display scales were not recaptured for these changes.

## codex-auto-review: New Codex chat with automatic approval review selected (#374)

The same New Chat Place Session dialog, offered for Codex only, so it has no Provider row and every row sits 31 pixels higher than in codex-new; since #570 and #558 it is 680 by 666 (the 2026-11-09 pictures, which brought this surface's baseline up to date). The Folder dropdown has the focus: its path is selected in blue and scrolled to its end, so it reads "...er\AppData\Local\Temp\tcp-probe\codex-auto-review\Projects\Scratch" with the start cut off. Browse... and From GitHub... are under it, then Work in, Branch (greyed out), Start from (greyed out, "The remote's main branch, fetched first"), Title, Model and Effort (greyed out, both "Codex's default" since #596) and "Permission mode" showing "Can edit files in this folder; automatic approval review", then "Chat Options..." with "None chosen". The About paragraph starts "Codex uses your ChatGPT sign-in. Choose a model and effort level, or leave them on Codex's default." The labels of Branch, Model and Effort have no underlined letter (#515). "About permissions:" heads a read-only box 117 tall with the codex-new paragraph in seven lines; with no saved rule files it says "Saved user/system rule files in effect: 0." and goes straight on to "Model choices load in the background." (with one space between them since #368; there were two). The seven lines just fit the box. "First message:" heads an empty box 87 tall (it was 103 before the two added rows), and "Start" (default) and "Cancel" are at the bottom right.

Light mode is black on #F0F0F0 and white, the selected folder text white on #0078D4 (4.5:1), the greyed Branch label #A0A0A0 on #F0F0F0 (2.3:1, as for any disabled label) and the greyed dropdown text #6D6D6D on #FAFAFA (5.0:1). In High Contrast Aquatic everything is white on #202020 (16.3:1), the selected folder text near-black on aqua (#202020 on #8EE3F0, 11.2:1), the greyed text #A6A6A6 (6.7:1) and Start light aqua with #263B50 text (7.9:1). In High Contrast Desert it is near-black on cream (#FFFAEF), the selected folder text and Start rust brown (#903909) with cream text (7.0 to 7.3:1) and the greyed text #676767 (5.4:1). At 175% the dialog is 1190 by 956; the About box (201 tall, whole lines) shows the whole paragraph in six lines with a scroll bar, and First message is 157 tall (#368).

**What looks off:** Nothing is cut off or overlapping.

## codex-continue: Continue Here from a Codex chat that may still be working

Updated from the 2026-11-06 light-100 and hc-aquatic-100 pictures. This remains
a 680 by 620 dialog titled "Continue Here: Codex still working". Folder is a
one-line read-only box showing its full path. Below are Title ("Codex still
working (continued)"), greyed Model and Effort (both "Codex's default" since #596, which
were "Configured Codex model" and "Configured Codex effort"; the About paragraph says
"or leave them on Codex's default"), and Permission mode ("Read-only;
asks before allowing changes"). The new Chat Options button and "None chosen"
row sit under Permission mode. About continuing moved down 31 pixels; its
177-tall read-only box shows both paragraphs in full, including the note about
copying the last saved point and the permissions explanation. First message
also moved down 31 pixels and shrank from 136 to 105 tall. Start and Cancel
remain at the bottom right. The new row fits without overlap or clipped text.

Light uses black text on white (21:1) or light grey #F0F0F0 (18.4273:1). Folder
has a grey interior while Title is white. High Contrast Aquatic uses white
text and outlines on #202020 (16.2933:1), grey disabled dropdown text and an
aqua Start button. Native light text-box borders are #ABADB3 against #F0F0F0
(1.9687:1) and white (2.2436:1), the existing below-target limitation in
[#532](https://github.com/TheIdeaPlace/AIChat/issues/532).

**What looks off:** No new layout or theme defect. Neither static capture
shows a caret in First message, so these pictures alone cannot establish its
focus visibility; keyboard observation is separate. Both new pictures, their
prior baselines and pixel diffs were inspected. Higher display scales were
not recaptured for these changes.

## codex-change-mode: Change permissions for a Codex chat

A 596 by 394 dialog (it was 300 tall), "Change Permission Mode" (Windows' own single-choice dialog). Its text, in the dialog's background: "Codex permissions for Review saved command rules for a deliberately long synthetic chat title.", "Folder:", the folder's path, which wraps mid-word ("long-syntheti" / "c-project-folder"), "Finish or Stop active work first.", a blank line, a new four-line paragraph (#374), "Automatic approval review lets Codex review eligible requests instead of asking you. It can deny requests, and does not grant unrestricted access. Human review remains available. Network access and access to temporary folders outside this folder require approval. The Chat Place overrides these boundaries for this chat only; saved Codex rules still apply.", another blank line, then two lines: "Commands you've told Codex to always allow will run without asking and outside this folder's limits," and "including the network. Project-supplied command rules are refused.". Below is a list 64 tall holding exactly its four choices: "Read-only; asks before allowing changes", "Can edit files in this folder; asks before anything else", "Read-only; automatic approval review" and "Can edit files in this folder; automatic approval review" (selected, white on #0078D4, 4.5:1). "OK" (default) and "Cancel" are at the bottom right under a separator line. In High Contrast Aquatic the text is white on #202020 (16.3:1) and the selected row #263B50 on aqua (7.9:1); in Desert the selected row and OK are rust brown with cream text. At 175% (1038 by 739) the path wraps after "long-synthetic-", the paragraphs keep their line breaks, and all four choices fit.

**What looks off:** The path breaks in the middle of a word at 100%, because it has no spaces. The list shows a scroll bar though all four rows fit.

Since #609 (#596, decision 17) the dialog is 596 by 409 and the list 79 tall, with a fifth choice, "Plan: discuss and produce a plan first, keeping its file access". The chat's own mode is marked "(now)": here "Can edit files in this folder; automatic approval review (now)", selected. All five rows fit; OK, Cancel and the separator moved down 15. Nothing else changed.

## codex-change-mode-plan: Change Permission Mode for a Codex chat in Plan mode

New in #609 (#596, decision 17). The same dialog for a chat in Plan mode, 600 by 441 at 100%. Under the folder's path, one more line wraps to two: "In Plan mode, with file access: Can edit files in this folder; automatic approval review. Choosing another" / "mode ends Plan.", then "Finish or Stop active work first." and the same two paragraphs. The list holds the same five choices. The fourth reads "Can edit files in this folder; automatic approval review (file access now)", and the fifth, "Plan: discuss and produce a plan first, keeping its file access (now)", is selected (white on #0078D4). All five fit, and nothing is cut off. In High Contrast Aquatic the text is white on near-black and the selected row is dark on aqua, as in codex-change-mode.

**What looks off:** As in codex-change-mode, the path breaks mid-word, and the list shows a scroll bar though every row fits.

## codex-permission: Codex asks to run a command

A 700 by 540 dialog titled "Codex needs permission: Codex preview". "Request:" heads a read-only box that fills the dialog (about 670 by 420), holding, with blank lines between: "Command:" and "git checkout -b fix"; "Folder:" and the folder's path; "This also needs:" with "Write access to" the folder's `.git` and "Network access to any site"; "Reason:" and "The sandbox blocked writing Git's HEAD.lock."; and "Codex also offered to keep allowing this, for the rest of the session or from now on. The Chat Place leaves that out: your answer covers this request only. Allow for This Chat isn't offered for this request, so approving it keeps nothing in Chat Permissions. The Chat Place can keep only some Git commands, with their usual options: status, switch, add, commit, push, fetch, diff and log.", wrapped onto four lines (#307). Every line fits the box. Four buttons sit at the bottom right: "Allow Once", "Deny" (the default, blue-outlined), "Deny and Stop Turn" and "Answer Later" (#284). In High Contrast Aquatic the box and buttons are white-outlined on near-black, and Deny is filled light aqua.

**What looks off:** The box is mostly empty for a short request. Nothing else.

## codex-files: Codex file changes to review before allowing

The same dialog, showing a file change: "Update: app.py", "@@ -1 +1 @@", "-print('old')" and "+print('new')", in the standard font. Four buttons at the bottom right, with Deny the default: "Allow Once", "Deny", "Deny and Stop Turn" (it was "Stop Turn"; #284, #295) and "Answer Later". The longer third label moved Allow Once and Deny 51 pixels to the left. In High Contrast Aquatic the buttons are white-outlined on near-black and Deny is filled light aqua. At 175% all four labels fit their buttons.

**What looks off:** The diff isn't in a monospaced font, unlike the Lists dialog's Details. The box is mostly empty.

## copilot-new: File, New Session with Copilot chosen as Provider

The New Chat Place Session dialog, 680 by 620, laid out as in codex-new (#352, #372), before any Copilot chat here has listed its models. "Provider" shows "Copilot" with the focus outline. "Model" and "Effort" are greyed out and read "Copilot's configured model" and "Copilot's own setting" (#6D6D6D on #FAFAFA, 5.0:1); their labels and Branch's have no underlined letter (#515). Since #424 "Permission mode" is enabled and reads "Agent: asks before running commands or changing files", black on white (20.6:1); its other choice is Plan. "About permissions:" heads a read-only box, 644 by 117 since #424 (30 taller), that shows its whole seven-line paragraph, with a scroll bar: Copilot uses your GitHub Copilot sign-in and your plan's requests; Model lists the models Copilot offered your last Copilot chat here, each with the premium requests a message costs, with Copilot's own choice first, and Change Model, in Chat, Chat Settings, changes it later; effort is Copilot's own; Permission mode chooses agent mode, which can change your files, or plan mode, which plans first and doesn't edit them, and Change Permission Mode, in Chat, Chat Settings, switches it later (#596: the seven lines still all show); in both, Copilot asks before it runs a command or changes a file (each request appears in Answer, to allow once or deny); and The Chat Place won't send to Copilot in a folder whose Copilot hooks could act without asking. The paragraph's text is black on white (21:1). "First message:" heads an empty box, 644 by 72 (30 shorter since #424), and "Start" (default) and "Cancel" are at the bottom right. In High Contrast Aquatic Permission mode is white on #202020 (16.3:1), the greyed text is #A6A6A6 on #202020 (6.7:1), the paragraph white on #202020 (16.3:1), and Start is filled light aqua with dark text (#202020 on #8EE3F0, 11.2:1).

**What looks off:** Nothing.

## new-session-worktree: New Session making a new worktree, with Start from on

The same 680 by 635 dialog as new-session, with a described repository (the test VM has no git): Work in shows "A new worktree", Branch "fix/login", and Start from (#561), now enabled with its label in full black and "St&art from" underlined, shows "origin/main, fetched first". The other choice, read from the list, is "work, what the folder has checked out". Everything else matches new-session. In High Contrast Aquatic the enabled Start from field is white text on black with the same white border as the fields around it.

**What looks off:** nothing new; the label column's gutter is as in new-session.

## new-session-branch-in-use: New Session with a branch that's in use in another worktree

The same dialog as new-session-worktree, 680 by 620, on a described repository whose main is checked out in another worktree (#587). Work in shows "A new worktree". Branch shows "main (in use in another worktree)" in full, black on white (21:1), with about a third of its 413-wide field to spare; no path appears anywhere. Start from is greyed out, its label with no underlined letter (#A0A0A0 on #F0F0F0, 2.3:1, as every greyed label in this dialog) and its field showing "origin/main, fetched first" (#6D6D6D on #FAFAFA, 5.0:1). The Branch label is black on #F0F0F0 (18.4:1) with its underlined r. Everything below matches new-session. In High Contrast Aquatic Branch is white on #202020 (16.3:1) and Start from's greyed label and field #A6A6A6 on #202020 (6.7:1).

**What looks off:** nothing new. The greyed Start from label is below 4.5:1 in light, as greyed labels already are in new-session; disabled controls are exempt.

## new-session-copilot: New Session for Copilot, with the models Copilot offered

The same dialog as copilot-new, 680 by 620, once a Copilot chat here has listed its models (#422), with synthetic model names. "Model" is enabled and shows the longest of them, "Probe Sonnet Long Model Name (preview) (1x)", in full, black on white (20.6:1), with about a third of the 413-wide field to spare (it needs 275). "Effort" stays greyed out, as in copilot-new (#6D6D6D on #FAFAFA, 5.0:1). Model's label has its underlined d; Effort's and Branch's have no underlined letter (#515). "Permission mode" is enabled on Plan, the longer of its two labels (#424): "Plan: plans first and doesn't edit your files; asks before anything else" shows in full, black on white (20.6:1), ending a few pixels short of the drop-down arrow. The "About permissions:" box and everything below it are exactly as in copilot-new. In High Contrast Aquatic the Model field is white on #202020 (16.3:1), the greyed fields #A6A6A6 on #202020 (6.7:1), and Start light aqua with dark text (11.2:1).

**What looks off:** Nothing.

## copilot-continue: Continue Here from a Copilot CLI chat that may still be working

The same 680 by 620 dialog as copilot-new, titled "Continue Here: Copilot still working" (#423). It has no Provider row: "Folder" (the chat's own folder, in a one-line read-only box, light grey with no arrows, as in continue-here, #468) and "Title" ("Copilot still working (continued)") come first, then "Model" (enabled, "Copilot's configured model"), "Effort" greyed out as in copilot-new (#6D6D6D on #FAFAFA, 5.0:1), its black label with no underlined letter (#515), and, since #424, "Permission mode" enabled on "Agent: asks before running commands or changing files" (20.6:1), with Plan as its other choice. "About continuing:" heads a read-only box, 644 by 192 (30 taller since #424), holding two paragraphs with a scroll bar: the first starts "This chat may still be working in Copilot CLI." and says the copy is a new Copilot chat of The Chat Place's own, in the same folder, whose first message carries the conversation so far (your messages and Copilot's replies, newest kept if it's long, not the commands it ran or their output), and that the original isn't changed; the second is copilot-new's paragraph about the Copilot sign-in, models, effort, permissions and hooks. Both show in full, black on white (21:1). "First message:" heads an empty box, 644 by 121 (30 shorter), and "Start" (default) and "Cancel" are at the bottom right. In High Contrast Aquatic the text and Permission mode are white on #202020 (16.3:1), the greyed fields #A6A6A6 on #202020 (6.7:1), and Start light aqua with dark text (#202020 on #8EE3F0, 11.2:1).

**What looks off:** Nothing.

## chat-permissions-copilot: Chat, Chat Settings, Chat Permissions for a Copilot chat in Auto (#426)

A 666 by 513 dialog titled "Chat Permissions: Copilot preview". "Permission mode:" with a read-only box, "Auto: reads and edits inside its folder without asking", and Change... to its right. "Allowed for this chat:" heads a list taking about a third of the height, with two rows ("Exactly this command: npm run build. Allowed 19 October 2026 at 03:53."), the first selected, white on blue. Below it, in a row, Remove..., Remove All... and Restart Copilot on the left, Close on the right. "About these permissions:" heads a read-only box filling the rest, scrolled to its top. At 150% everything is larger and the four buttons still fit in the row with room to spare. In High Contrast Aquatic the dialog is near-black with white text and the selected row cyan with dark text (#8EE3F0 and #061B4D, 11.3:1 measured).

**What looks off:** Nothing.

## chat-permissions-copilot-moved: Chat Permissions while a chat's commands ask until Restart Copilot (#426)

The same dialog, with "Commands in this chat ask until you use Restart Copilot, in Chat, Chat Settings, Chat Permissions, since a command you allowed may have moved Copilot's shell. Auto's file changes are still answered for you." as the first paragraph of the About box.

**What looks off:** Nothing.

## copilot-permission-keep: Copilot asks to run a command that can be kept for the chat (#426)

Like copilot-permission, with "Run the tests", "Command:", "npm test" and a paragraph about Allow for This Chat in the box. "Allow for This Chat" sits alone, right-aligned, between the box and the row of Allow Once, Deny (the default, outlined) and Answer Later.

**What looks off:** The box is mostly empty for a short request, as in copilot-permission.

## main-copilot-auto: A Copilot chat started here in Auto (#426)

Like main-copilot-owned, with the heading ending "Copilot chat, Auto." and "Copilot is working." under the buttons.

**What looks off:** Nothing beyond the cut session rows, which is normal for that list.

## copilot-change-mode: Change Permission Mode for an owned Copilot chat in plan mode

wx's standard single-choice dialog, 647 by 189 so the Auto row fits, titled "Change Permission Mode" (#424, #426). It lists Agent, Plan and Auto, with Auto selected and marked "(now)". The prompt reads "Mode for Plan the synthetic probe project's long refactor:" (the list marks the current mode), black on #F0F0F0 (18.4:1). Below it a list with two rows: "Agent: asks before running commands or changing files", black on white (21:1), and, selected, "Plan: plans first and doesn't edit your files; asks before anything else (now)", white on the system blue (#FFFFFF on #0078D4, 4.5:1). The selected row's text ends just short of the list's scroll bar, in full. "OK" (default) and "Cancel" sit at the bottom right. In High Contrast Aquatic the dialog is near-black with white text (16.3:1), the selected row is light aqua with dark text (#202020 on #8EE3F0, 11.2:1), and OK is filled light aqua.

**What looks off:** The list keeps a scroll bar though both rows fit, which is wx's own list. Nothing else.

## copilot-permission: Copilot asks to run a command

A 700 by 540 dialog titled "Copilot needs permission: Copilot preview", like codex-permission (#352, #372). "Request:" heads a read-only box that fills the dialog, holding "Run the upload tests on a new branch", a blank line, "Command:" and "git checkout -b fix-upload-test && python -m pytest tests/test_upload.py" (black on white, 21:1). Three buttons sit at the bottom right: "Allow Once", "Deny" (the default, blue-outlined) and "Answer Later". There is no Allow for This Chat and no Deny and Stop Turn, as Copilot's requests offer only these. In High Contrast Aquatic the text is white on near-black (16.3:1) and Deny is filled light aqua (#263B50 on #8EE3F0, 7.9:1).

**What looks off:** The box is mostly empty for a short request, as in codex-permission. Nothing else.

## copilot-files: Copilot asks to create a file, with its diff

The same dialog, showing a file change: "Create notes.txt", "File:" and the file's path, then "Changes:" with "--- a/dev/null", "+++ b/" and the path, "+First synthetic line" and "+Second synthetic line", in the standard font. The same three buttons, with Deny the default. In High Contrast Aquatic it follows the theme as copilot-permission does.

**What looks off:** As in codex-files, the diff isn't in a monospaced font and the box is mostly empty.

## codex-question: Codex asks questions

A 700 by 414 dialog titled "Codex asks: Codex preview". The Question box (#415) is at the top, with the focus, holding "Checks: Which checks should run?" and "Secret: Enter the test secret." on two lines; nothing was written before asking in this probe. A framed group "Checks: Which checks should run?" holds two radio buttons, "Unit tests" and "Smoke test". A second group, "Secret: Enter the test secret.", holds one radio button, "Other (type below)", and an empty one-line box under it. "Send Answers" (default), "Decline and Stop Turn" and "Answer Later" are at the bottom right. Everything below the Question box moved down 160 pixels.

**What looks off:** The secret question shows its box under a lone "Other (type below)" choice, which looks like a choice question with one option. Nothing is cut off.

## usage-copilot: Tools, Usage and Context for a Copilot chat

A 640 by 360 dialog. "Usage and context:" heads a list that fills it, with six rows: "Context 50% full: 64,000 of 128,000 tokens." (selected), "Premium requests used in this chat: 3.", "Copilot account usage is shared across your chats.", "Chat messages: 2% used (3 of 200); 98% remaining; reset time not reported." (rounded from 98.5), "Premium requests: 100% used (350 of 300); 0% remaining; 50 past the allowance; reset time not reported." and "Completions: unlimited.". "Copy", "Copy All" and "Close" are at the bottom right.

**What looks off:** Nothing.

## usage-codex: Tools, Usage and Context for a Codex chat

A 640 by 360 dialog. "Usage and context:" heads a list that fills it, with seven rows: "Latest reported model request: 75,000 tokens (70,000 input, 5,000 output)." (selected), "Latest request uses 75% of the reported 100,000-token context window.", "Cumulative token usage: 250,000. This is not the current context size.", "Codex account usage is shared across your chats.", "Codex:", "5-hour limit: 25% used, 75% remaining; reset time not reported." and "168-hour limit: 40% used, 60% remaining; reset time not reported.". "Copy", "Copy All" and "Close" are at the bottom right.

**What looks off:** "Codex:" on its own row reads like a heading in a list of facts. Nothing else.

## properties-codex: Properties of a Codex chat read from Codex

A 640 by 360 dialog, "Properties of Codex history preview", laid out like properties. The list's rows: Title, "Provider: Codex", "Kind: External session", the folder, "Status: Unavailable", Started and Last activity ("11 October 2026 at 14:05 (2 hours ago)", a fixed date with a real "ago"), "Saved command rules check: Codex command rules could not be checked.", Messages 2, Your messages 1, "Codex's replies: 1", Tool calls 0, Links 1, Code blocks 1, Groups none, Session ID and "History: read from Codex". There are more rows than fit, so it has a scroll bar.

**What looks off:** Nothing (#290 fixed the repeated "Status").

## properties-codex-owned: Properties of a Codex chat started here

The same dialog for "Codex policy preview", a Codex chat the app started: "Kind: Chat Place session", "Status: Idle", Started and Last activity "not recorded", "Model chosen: Synthetic model", "Effort: High", "Sandbox: can edit files in its folder", "Approval policy: on request", "Approval reviewer: human" (#374), "Writable folder:" and the path, "Saved user/system rule files in effect: 2", Groups, Session ID and "History: unavailable from Codex". Every row fits; the new row pushes "History: unavailable from Codex" to the list's last visible line. At 175% (1120 by 630) the rows to "Groups: none" show, with Session ID cut by the list's bottom edge as it scrolls.

**What looks off:** Nothing.

## session-columns: View, Session List Columns

This is a 700 by 560 dialog. A two-line intro runs across the top (668 by 31): "Each session in the list is read as one line. Choose what it says, and in what order: put Status first to hear what each session is" and "doing before its title.". Below it are two equal lists side by side, each 326 by 294: "Available columns:" with two rows, "Started (when the session began)" (selected) and "Last message", and "Shown columns, in the order they're read:" with eleven rows: Title, "Provider (Claude, Codex or Copilot)" (#355), Folder, "Status (needs you, working or idle)", New reply, Last activity, "Kind (desktop app, Cowork, terminal or The Chat Place)", Remote Control, Archived, Hidden and Groups. Every row fits, the Kind row with its closing bracket. Both have a selected row; the right one has the focus outline. Under them is one row of seven ordinary-sized buttons: "Add", "Remove", "Move Up", "Move Down", "Move to Top", "Move to Bottom" and "Reset to Default", the last ending near the right list's edge. "Preview of the selected session's line:" heads a 60-tall read-only box whose text wraps onto two lines: "Fix the flaky upload test, Claude, AIChat, needs you: Pick a name for the release branch, active 1 minute ago, desktop app" and "session". "OK" (default) and "Cancel" are at the bottom right. At 175% the dialog is 1190 by 956 (the earlier 175% picture was 1120 wide, from before #300): the two lists are 567 wide, all seven buttons fit on one row with Reset to Default at its end, and the preview wraps onto two lines, ending "desktop app session".

**Since #682 (2026-11-19):** "Charged to (subscription, plan or API credits)" is a column; a VM screenshot at 100% showed it fits in either list. **Since #684,** it's shown at first, third in "Shown columns" (twelve rows), and "Available columns" is back to Started and Last message. The probe couldn't be run for this change (the only free VM had no network), so the picture will be retaken with #668's probe run. Retaken 2026-12-04 (#845): the Shown list now has Charged to and Cost.

**What looks off:** Nothing (#289).

## message-columns: View, Message List Columns (#845)

The Session List Columns dialog with the messages list's columns, 626 by 553 at 100%, with no chat open. A two-line intro: "Each message in the messages list is read as one line. Choose what it says, and in what order: remove Who if you" and "don't need to hear who sent each one, or put Cost first." "Available columns:" holds one row, "Time (when it was sent)", selected. "Shown columns, in the order they're read:" holds "Who (you, the AI, a tool)" (selected, focus outline), "Message" and "Cost (what a reply on API credits cost)". The dialog is narrower than Session List Columns, so six buttons (Add to Move to Bottom) fill one row and "Reset to Default" wraps to its own row, stretched to the row's width. "Preview of a message's line:" heads a read-only box with "Claude: Done. The tests pass. Cost: 19 cents". OK (default) and Cancel at the bottom right. In High Contrast Aquatic the lists are white on black with light aqua selections, and OK is filled light aqua. The probe flagged no layout problems.

**What looks off:** Nothing.

## keyboard-shortcuts: Tools, Customize Keyboard Shortcuts (#635)

A dialog, 666 by 553 at 100%. "Filter:" (F underlined) over an empty box the dialog's width. "Commands:" (m underlined) over a list filling the middle, with a vertical scroll bar: the first row, "New Session, Ctrl+N, File menu", selected, then New Agent Conversation, Continue Here, Export Session, Export Chats, the four Backup items ("Back Up Now, no key, File, Backup"), Exit, then the Session menu's commands, and Answer to Turn Status of the Chat menu at the bottom edge. In one row along the bottom, "Change Key...", "Remove Key", "Reset to Default" and "Reset All..." (C, R, D, A underlined), and "Close" (l underlined) at the right. In High Contrast Aquatic the list is white on #202020 and the selected row light aqua with dark text.

The 2026-12-03 light and High Contrast Aquatic captures (#834) have 76 commands where the baseline had 73, from changes on main. Only the scroll thumb looks different.
Later the same day, Go to Express makes it 77 commands (#824); it's below the first screenful, so again only the scroll thumb differs.

**What looks off:** Nothing.

## key-capture: Change Key, a key another command has (#635)

A dialog titled "Change Key: Sounds", 506 by 253 at 100%. "Press the keys you want for Sounds. Its key now: no key." on one line; "Key:" (K underlined) over a read-only box reading "Ctrl+Shift+P"; under it "Prompts has it now. Assign moves it to Sounds, and Prompts will have no key." on one line; then "Assign" (default, A underlined), "Try Another" (T underlined) and, at the right, "Cancel". In High Contrast Aquatic the text is white on #202020 and Assign is filled light aqua with dark text.

**What looks off:** Nothing.

## key-capture-refused: Change Key, the longest reason (#640)

As key-capture, with "Ctrl+Alt+Q" in the box and the AltGr reason under it, wrapped to two lines inside the dialog: "On many keyboards, Ctrl and Alt together with a letter, number or mark type a character (AltGr). Use Ctrl and Shift, or an F key." The buttons sit below it, nothing cut off, with room to spare.

**What looks off:** Nothing.

## prompts: Chat, Prompts

This is a 680 by 560 dialog. "Prompts:" heads a white list 648 by 217 with "Review" (selected) and "Release notes". "Text:" heads a read-only text box of the same size showing "Review this change for bugs, then for accessibility." The two boxes split the dialog about evenly. Along the bottom are seven buttons: "Use" (default), "New...", "Edit...", "Delete...", "Move Up", "Move Down" and, at the far right, "Close".

**What looks off:** The Text box shows "...then for accessibility." while the Edit Prompt dialog for the same prompt shows only "Review this change for bugs.". This is probably different test data, but the two don't match. Both areas are mostly empty.

## prompt-edit: Editing a saved prompt

This is a 620 by 460 dialog. "Name:" heads a single-line box holding "Review". "Text:" heads a large multi-line box (588 by 311, about three quarters of the dialog) holding "Review this change for bugs.". "Save" (default) and "Cancel" are at the bottom right.

**What looks off:** Nothing. It is simple and matches the other dialogs.

## main-agents: An agent conversation loaded, a reply waiting to be handed on (#248)

The main window with the agent conversation "Uploader fix" loaded. Its row, the fifth in the session list, reads "Uploader fix, Claude, Scratch, needs you: Claude 2's reply waiting to go..." and is selected; its two member chats ("Uploader build" and "Uploader review", the conversation's own since #885) aren't in the list, and "Visual probe" stays there as the second row. The heading reads "Uploader fix, Scratch, needs you: Claude 2's reply waiting to go to Claude 1. Agent conversation, Claude." The messages list is labelled "Messages in Uploader fix:" and has five rows: "You, to Claude 1: Make the uploader flush before it signals.", "Claude 1: What changed. The upload test failed one run in ten because…" cut off at the list's edge, "Relay: Setup sent to Claude 2: who the other agent is, the roles, and to end with DONE when the work is finished." (cut off at the right edge, as long rows are), "Relay: Claude 1's reply passed to Claude 2, with your changes. Enter reads what went." (the probe's hand-off differs from Claude 1's reply), and, selected, "Claude 2: One problem: close() can run twice when the upload is cancelled. Guard it with a flag." Under Send and Stop the status line reads "Claude 2's reply is waiting to go to Claude 1. Ctrl+Shift+E hands it on." Measured contrast: 4.53:1 for the light selected row (Windows' highlight), 7.89:1 in High Contrast, 16:1 or more for the rest.

**What looks off:** Nothing new: long rows run off the list's right edge, as everywhere in the messages list.

## agent-new: File, New Agent Conversation (#248)

A 720 by 760 dialog titled "New Agent Conversation". From the top: "Kind of conversation:" showing "Your own roles" with a dotted focus outline; an empty Title box; a new Claude first agent with an empty role and Auto permission; a new Codex second agent with an empty role and "Read-only; asks before allowing changes"; and "No third agent". "About Codex permissions:" now follows the agent choices, above a read-only box 671 by 110 pixels. Its three lines explain automatic review, that it can deny requests, human review, network and outside-folder temporary access requiring approval, and the chat-only override with saved rules still applying. The whole explanation is visible. Folder and Browse follow, then Hand-offs set to approving each hand-off. The Who goes first label sits at the bottom of the scrolling view; its dropdown and the opening message are below the fold. Start and Cancel stay at the bottom right. The new label and box move the folder and everything after it down 134 pixels. Light uses black text on light grey (#000000/#F0F0F0, 18.43:1); High Contrast Aquatic uses white text and control outlines on near-black (#FFFFFF/#202020, 16.29:1), with an aqua Start button. Both variants have no layout problems flagged.

**What looks off:** Nothing. When an existing chat is chosen, its permission row and (with no new chat) the folder row disappear, and the rows below move up.

**At 175%:** the controls are taller than the screen allows, so they scroll above Start and Cancel, which stay in view; the opening message box is below the fold until you scroll, as in Settings.

## agent-new-copilot: New Agent Conversation with a new Claude chat and a new Copilot chat (#369, #412)

The same 720 by 760 dialog, with "Your own roles" focused at the top and an empty title. The first agent is a new Claude chat with an empty role and "Auto: Claude decides what is safe to run without asking". The second agent's chat reads "New Copilot chat", with an empty role, and its permission dropdown reads "Asks you before it changes files or runs commands", the only item, which fits in the 671-pixel dropdown. Then "No third agent". There's no "About Codex permissions" box, so Folder, Hand-offs, Who goes first and the top of the opening message all show above the fold; Start and Cancel stay at the bottom right. Light uses black text on light grey (#000000/#F0F0F0, 18.43:1); High Contrast Aquatic uses white on near-black (#FFFFFF/#202020, 16.29:1), with an aqua Start button. Both have the dotted focus outline and underlined access keys, and neither has layout problems flagged.

**What looks off:** Nothing.

## agent-new-auto-review: Three new Codex chats with automatic approval review

The same 720 by 760 dialog, with "Your own roles" focused at the top, an empty title and three new Codex chats with empty roles. The first and third permission dropdowns read "Read-only; automatic approval review"; the second reads "Can edit files in this folder; automatic approval review". Each dropdown is 671 by 23 pixels and its selected text fits. Under the third permission, "About Codex permissions:" heads a 671 by 110 read-only box containing the complete explanation in three lines, as in agent-new. Folder's label is at the bottom of the scrolling view, with its dropdown, Hand-offs, Who goes first and the opening message below the fold. The folder and everything after it moved down 134 pixels. Start and Cancel remain at the bottom right. Both variants keep the dotted focus outline and follow their theme. Measured label contrast is 18.43:1 in light (#000000/#F0F0F0) and 16.29:1 in Aquatic (#FFFFFF/#202020); neither has layout problems flagged.

## agent-new-three: New Agent Conversation with the Builder and reviewer template and a third agent (#248)

The same dialog, filled in by "Builder and reviewer" and with a third agent. The first agent is a new Claude chat with the builder role and Accept edits permission. The second is a new Codex chat with the reviewer role and "Read-only; asks before allowing changes". The third is a new Claude chat with "Check the facts" and Plan permission. After that permission, "About Codex permissions:" now heads the same 671 by 110 read-only explanation box as in agent-new; the whole paragraph is visible in three lines. Folder's label sits at the bottom of the scrolling view; the folder dropdown, Hand-offs, Who goes first and the opening message are below the fold. They moved down 134 pixels. Start and Cancel stay at the bottom right. Each access key is underlined, the template has a dotted focus outline, and neither variant has layout problems flagged. Measured label contrast is 18.43:1 in light (#000000/#F0F0F0) and 16.29:1 in High Contrast Aquatic (#FFFFFF/#202020).

**What looks off:** Nothing. The kind's description runs to the dropdown's right edge at 100%; it's read in full by the screen reader.

## agent-hand-off: An agent conversation's hand-off, Ctrl+Shift+E (#248)

The Send Reply to Another Chat dialog with its own title, "Hand Off: Uploader fix", 700 by 560. "Send to:" lists one row, "Claude 1, Uploader build", selected. "Message:" holds "From Claude 2 (agent conversation "Uploader fix"):", a blank line, and "One problem: close() can run twice when the upload is cancelled. Guard it with a flag." "Send" (default) and "Cancel" are at the bottom right. In High Contrast Aquatic the boxes are dark with white text, and the selected row and Send are cyan with dark text.

**What looks off:** Nothing; with one possible target the list is mostly empty, as in the relay surface.

## agent-members-own: Agent Conversation Members from an agent's own chat (#885)

wx's own single-choice dialog, 432 by 189, titled "Members: Uploader fix". "Go to the whole conversation, or another member's own chat?" sits above a list 386 by 49 with three rows: "The whole conversation: Uploader fix" (selected), "Claude 1: Uploader build (you're here), role: Build the uploader fix" and "Claude 2: Uploader review, role: Review each change". The list is just tall enough for the three rows; the third sits on its bottom edge. A divider, then "OK" and "Cancel" at the bottom right. In High Contrast Aquatic the list is white on near-black with the selected row aqua, and the list shows a scroll bar's arrows. System colors throughout, as in the app's other single-choice questions. Seen in light-100 and hc-aquatic-100 at commit 1b2618a0.

**What looks off:** Nothing; the list fits its rows with no room to spare.

## agent-model: Change Model on an agent conversation asks which agent (#885)

The same kind of dialog, 446 by 189, titled "Change Model: Uploader fix", with "Model for which agent?" above a 400 by 49 list: "Claude 1: Uploader build, now the default model, the default effort" (selected) and "Claude 2: Uploader review, now the default model, the default effort". Both rows fit. "OK" and "Cancel" at the bottom right; High Contrast Aquatic as in agent-members-own. Seen in light-100 and hc-aquatic-100 at commit 1b2618a0.

**What looks off:** Nothing.

## agent-effort: Change Effort on an agent conversation asks which agent (#885)

The same kind of dialog, 346 by 189, titled "Change Effort: Uploader fix", with "Effort for which agent?" above a 300 by 49 list: "Claude 1: Uploader build, now the default effort" (selected) and "Claude 2: Uploader review, now the default effort". "OK" and "Cancel" at the bottom right; High Contrast Aquatic as in agent-members-own. Seen in light-100 and hc-aquatic-100 at commit 1b2618a0.

**What looks off:** Nothing.

## main-express: Express open: what each chat is doing (#737)

The main window, about 986 by 713, titled "Express — The Chat Place". In the session list on the left, the first row is "Express, 2 chats, 1 needs you", selected, above the probe's four chats. On the right, a line reads "Express: what each chat is doing. Enter opens a chat, R replies to it." "Messages in Express:" heads the list, 574 by 481, with one row per chat, needs you first, the first selected: "Fix the flaky upload test, Claude, needs you: Pick a name for the release branch, You: Thanks. Which branch…" and "Visual probe, Claude, idle, Claude: What changed. The upload test failed one run in ten because it read the p…". Each row is name, provider, status and newest line, and runs past the list's right edge, as long session rows do. A heading in a reply ends with a stop (#744). Below the list, where the reply box would be, "About replying:" sits beside a read-only box one line high, 485 wide, white-backed (it is a multi-line box sized to one line, so Tab stops on it), saying "Press R to reply to the chat you're on." It was a tall box until #741's fixes, and the list took its room. Show tool activity, New Session and Refresh are under it as usual. The status bar's middle part reads "Express, 2 chats". In High Contrast Aquatic the list's selected row is aqua with dark text and the rest white on near-black. Seen in light-100 and hc-aquatic-100 at commit dd0974eb.

**What looks off:** The Express rows run past the list's right edge, as the session list's long rows do; a screen reader reads the whole row.

## express-continue: Express, R on a chat you can't reply to here (#737)

A small dialog, 506 by 197 in the picture, titled "Reply to Fix the flaky upload test (Claude)". A five-line paragraph, 480 wide, says the session belongs to the Claude desktop app, that The Chat Place only reads it, what Open in Claude does, and that Continue Here starts a copy you can reply to. A blank line under it comes before "Continue it here, as a copy you can reply to?" "Continue Here..." (C underlined) and "Cancel" are at the bottom right. Cancel has the focus and is the default, outlined in blue. All the text shows whole. Text is #000000 on #F0F0F0 (18.4:1), and the blue outline is #006BBE on #F0F0F0 (4.8:1). In High Contrast Aquatic the dialog is near-black with white text (16.3:1), Continue Here is outlined in white, and Cancel is filled aqua (#8EE3F0) with dark text (#263B50, 7.9:1) and a dotted focus outline. Seen in light-100 and hc-aquatic-100 at commit 0d487124.

**What looks off:** Nothing.

## yes-no: A Yes or No question, Delete Session Permanently (#774)

A small dialog, 466 by 122 in the picture, titled "Delete Session Permanently". Two lines ask 'Delete "Visual probe" permanently? Its conversation (Claude Code's transcript) is deleted from this computer and can't be brought back.' "Yes" and "No" are at the bottom right. No has the focus and is the default, outlined in blue. All the text shows whole, black on light gray. Every Yes or No question in the app is this dialog with other words. Seen in light at 100% on a GitHub Windows machine at commit 59e97a77; not yet in High Contrast.

**What looks off:** Nothing.

## express-reply: Express, R: the reply box for one chat (#737)

A 546 by 313 dialog titled "Reply to Visual probe (Claude)". The same words label a multi-line text box, with its caret at the start and a scroll bar, filling most of the dialog. Under the box, on a line of its own at the left, "Ctrl+Enter sends. Enter starts a new line." in the standard label font (#834; the box is 24 pixels shorter to make room). Send (default, S underlined) and Cancel are at the bottom right. Seen in light-100 and hc-aquatic-100 at commit 3483f7ee; in High Contrast Aquatic the box and buttons are white-outlined on near-black. Measured contrast of the line under the box: #000000 on #F0F0F0 18.4:1 in light, #FFFFFF on #202020 16.3:1 in High Contrast Aquatic.

**What looks off:** Nothing.

## relay: Send Reply to Another Chat: a Codex reply going to a Claude chat (#248)

This is a 700 by 560 dialog titled "Send Reply to Another Chat: Codex history preview (still working; this is its latest reply so far)", since the probe's Codex chat is mid-turn. "Send to:" heads a list about 120 high with three rows: "Visual probe, Claude, Scratch, idle", selected, then "New Claude chat" and "New Codex chat" (#378). Under it are two radio buttons, "Just send it" (chosen) and "Start an agent conversation with both chats (unavailable: this chat is still working)", on one line that fits the dialog, then "Agent conversation title:" over a one-line box holding "Codex history preview", both greyed while Just send it is chosen. "Message:" heads a large multi-line box filling the rest of the dialog: its first line is "From Codex, another AI agent, forwarded by the user from their chat "Codex history preview":", then the reply's Markdown as plain text, with a scroll bar. "Send" (default) and "Cancel" are at the bottom right. In High Contrast Aquatic the boxes are dark with white text, and the selected row and Send button are cyan with dark text. Measured contrast: 4.53:1 for the light theme's selected row (Windows' highlight), 7.89:1 for High Contrast's, 16:1 or more for the rest.

**What looks off:** Nothing. The list is mostly empty with one chat, as it would be with few chats.

## rename: Rename Session (wx's own text entry dialog)

This is a small 346 by 153 dialog. The line "New name for Visual probe:" sits above a text box 300 wide holding "Visual probe", which is selected in blue. A thin divider line runs below it, and then "OK" and "Cancel" sit at the bottom right.

**What looks off:** It is the only dialog with a divider line above its buttons, and its text box is inset 17 pixels, while other dialogs use 10. These are minor differences from the app's own dialogs.

## rename-other: Rename Session on a Claude desktop app session (#1003; probe run 2026-12-26, light-100 and hc-aquatic-100)

The same dialog as rename, 683 by 169 to fit its longer text. Two lines are above the box: "It shows only in The Chat Place; the Claude desktop app keeps its own name for it. Leave it empty to go back to that name." and, under it, "New name for Fix the flaky upload test:". The box is as wide as the longer line and holds "Fix the flaky upload test", all of it selected. A thin line, then OK (the default) and Cancel at the bottom right. The colors are as in rename-topic.

**What looks off:** Nothing.

## main-empty: Main window with no sessions at all (a first run)

This picture has the same layout as main-start. The session list on the left is completely empty white, apart from a thin dotted focus rectangle across its top row. The messages list on the right says "No sessions yet. Start one with File, New Session (Ctrl+N), in a supported desktop app or in a terminal." (selected in blue; it said "the Claude desktop app" before #255), on one line that fits the list. The status bar shows two parts: "0 sessions: 0 need you, 0 working." and "No session loaded". It has no needs-you button, and its left part is wider (572).

**What looks off:** The session list itself stays empty white, with no words of its own; the line about how to start is in the messages list (#182 put it there).

## High Contrast and scaling, surface by surface

Only surfaces where a variant differs in a way worth knowing are listed. Everywhere else, the dark-100 picture is identical to light-100, and the High Contrast pictures are the same layout in the theme colours described above.

- **message-formatted:** In the 2026-10-16 hc-aquatic-100 picture the code block has a thin white rounded outline round it, on the page's near-black; hc-desert-100 wasn't taken again, and the earlier note follows. In both High Contrast themes the code block had no background and no edge at all. The four lines are only indented and set in a monospaced font, on the same near-black (Aquatic) or cream (Desert) as the page. The table keeps visible lines, white in Aquatic and dark grey in Desert. In dark mode the code box is near-black on near-black (#2B2B2B on #1E1E1E, 1.2:1), so it barely shows either (#177).
- **shortcuts-page, user-guide, message-formatted:** In dark mode only the page turns dark and the frame and buttons stay light (#177). At 175% their "Read as Plain Text" and "Close" buttons are in view (#186 fixed this: they were hidden behind the taskbar).
- **new-session, continue-here, plan, bug-report, about-you:** At 175% these dialogs are made as tall as the screen allows (956) and keep their bottom row in view: Start and Cancel, the Report a Bug note and buttons, the five About You buttons and the Plan dialog's five buttons (#186 fixed this: the taskbar covered them). Their boxes are a little shorter to fit.
- **All main-window pictures:** At 150% the messages list is 398 tall and the reply box 180; at 175%, 302 and 210. The screen is 1080 pixels tall, so at 175% the window can't be as tall as its design (720 at 100%), and the conversation gets less room than at 150%.
- **main-status-bar:** In High Contrast the three status-bar buttons are outlined in white (Aquatic) or black (Desert), with the whole text inside the outline.
- **All surfaces in hc-desert-100:** The title bars show pale grey text on mid grey (1.2:1), so window titles almost disappear. This is Windows' own inactive title bar, not the app's drawing.
- **Lists in every variant:** The focused list is marked only by the thin dotted outline. In High Contrast the selected rows of focused and unfocused lists are the same aqua or rust brown, just as they are the same blue in light mode (#181).


## lists-codex-files: Tools, Changed Files in a Codex chat

Reviewed from light-100 and hc-aquatic-100 screenshots on 2026-10-27. The 820 by
660 dialog is titled "Lists: Codex history preview". Show items from is set to
This message. The seven-row Kinds list (788 by 111) has Changed Files (4) selected,
and its Subagents row reads "Subagents (0)" (#468).
Below an empty Filter box, the 788 by 120 file list shows upload.py with two lines
added and one removed, notes.txt created with one line, unused.txt deleted, and
test_upload.py renamed. The first file is selected. Its 788 by 170 Details box
shows lines 8 to 10, with Unchanged, Removed and Added prefixes. Copy and Close
are at the lower right. No controls are clipped or overlapping in either theme.

Light mode has white boxes on light grey, black text on white (21:1), and white
selected text on blue #0078D4 (4.53:1). High Contrast Aquatic uses white text on
#202020 (16.29:1), navy #202074 on aqua #8EE3F0 for selected rows (9.47:1), and
white control outlines. Colours and ratios were measured from the screenshots.

**What looks off:** The existing shared-list focus issue (#181) remains. Both
Kinds and the file list have selected rows; the file list's dotted focus outline
is orange #FF872B on blue in light mode (1.89:1). In High Contrast Aquatic it is
#711C0F on aqua (7.68:1). There are no new layout or theme problems.

## lists-codex-deleted-file: Codex Changed Files with a deletion selected

Reviewed in light-100 and hc-aquatic-100 on 2026-10-27. This is the same 820 by
660 layout as lists-codex-files, with the third row, "unused.txt, deleted",
selected. Details says "unused.txt: deleted.", then "Lines 1 to 2:" and the two
removed lines. Both lines fit fully in the details box. Copy remains enabled.
No text is clipped and no controls overlap in either theme.

The measured colours match lists-codex-files: black on white (21:1), white on
blue #0078D4 (4.53:1), High Contrast white on #202020 (16.29:1), and selected
navy #202074 on aqua #8EE3F0 (9.47:1). The existing #181 focus-outline contrast
issue remains in light mode; there are no new layout or theme problems.

## lists-codex-tasks: Tools, Tasks: Codex's live plan (#318)

In the 2026-10-27 light and High Contrast Aquatic pictures, Kinds now says
"Changed Files (0)" instead of "Changed Files, not available". The comparison
shows only that label changing; the task list, details and layout are unchanged.

The 820 by 660 Lists dialog, titled "Lists: Codex history preview", uses the same
layout as Claude's Tasks. A scope dropdown is above the seven-row Kinds list (788 by
111), whose Subagents row reads "Subagents (0)" (#468). Tasks (3) is selected.
Below Filter is the 788 by 120 task list with a done
step, an in-progress step and a to-do step. The first step is selected; the Details
box (788 by 170) says "Find why the upload test fails" and "Done. Task 1 of 3."
Copy and Close are at the lower right. All three task names fit on single lines.

Light mode has black text on white (21:1), with white selected text on blue
#0078D4 (4.53:1). High Contrast Aquatic uses white on #202020 (16.29:1), and dark
navy #202074 on aqua #8EE3F0 for selected rows (9.47:1). Colours were sampled from
the screenshots. Both themes keep the same spacing and button positions.

**What looks off:** The existing shared-list focus distinction (#181) remains:
both Kinds and the task list keep selected rows, and the focused row has a thin
dotted outline. In light mode its #FF872B dots against #0078D4 measure 1.89:1.
There are no new clipping, overlap or theme problems in these pictures.

## lists-codex-no-tasks: Tools, Tasks in an external Codex chat (#318)

The 2026-10-27 pictures in both themes change the Kinds entry to "Changed Files
(0)". The task's unavailable message, disabled Copy button and layout are unchanged.

The same 820 by 660 layout. Kinds says "Tasks, not available" and, below it, "Subagents (0)" (#468), and the list label
says "Tasks (0)". The single selected row reads "No task list. Task lists are kept
only for Codex chats run in The Chat Place." It fits fully on one line. Details is empty,
Copy is disabled, and Close remains enabled. High Contrast Aquatic changes the
colours as described for lists-codex-tasks and preserves the layout.

**What looks off:** Only the existing list-focus distinction (#181), as above.

## Shortcuts text update for task lists (#318)

The light-100 and hc-aquatic-100 plain-text shortcut pictures retain the previous
620 by 520 layout. The comparison reports changed shortcut text, with no controls
moved or resized; the changed task wording is below the photographed viewport.
The High Contrast diff shows a small scrollbar-thumb change. The formatted
shortcuts and user-guide pictures render their headings, tables or paragraphs and
bottom buttons normally and compare unchanged in the initial viewport. No blank
page was accepted: the initial blank WebView capture was rerun successfully.


## properties-codex-tasks: session Properties with task progress (#318)

A 640 by 360 Properties dialog for "Codex history preview". The 608 by 258
properties list is scrolled to the selected line "Tasks: Task 2 of 3: Make the
retry wait for the server. 1 done." (row 19; "Approval reviewer: human", added by
#374 after "Approval policy: on request", moved it down one). The full line fits.
Status: Working, "Model chosen: Codex's default" and "Effort: Codex's default" (since
#596; they were "configured Codex model" and "configured Codex effort"), sandbox,
approval policy, approval reviewer, the
saved-command-rules check, message counts and Code blocks are visible above it,
with Groups below it. Copy, Copy All and Close are aligned along the lower
right. The probe selects this row to show progress rather than the earlier rows
about title and provider. High Contrast Aquatic preserves the layout and uses the
same near-black, white and aqua colours as the Codex Tasks screenshots.

**What looks off:** No new clipping, overlap, theme or spacing problems in these
pictures. The saved-command-rules check says it could not be checked because this
is the synthetic probe connection, which does not supply that unrelated API.

## lists-codex-owned-no-tasks: Tools, Tasks in an owned Codex chat without tasks (#323)

The 2026-10-27 pictures in both themes change the Kinds entry to "Changed Files
(0)". The empty task list, details and button positions are unchanged.

The same 820 by 660 dialog uses the shared empty-list wording. Kinds says
"Tasks (0)" without an unavailable warning, and "Subagents (0)" below it
(#468). The selected row in the 788 by 120
list says "No tasks in this chat." The 788 by 170 Details box is empty. Copy is
disabled and Close is enabled. Both light and High Contrast Aquatic keep the
same layout and colours described for lists-codex-tasks.

**What looks off:** Only the existing list-focus distinction (#181), as above.

## chat-permissions: Chat, Chat Settings, Chat Permissions for a Claude chat (#332)

A 680 by 520 dialog titled "Chat Permissions: Visual probe". At the top, "Permission mode:" labels a grey read-only box showing "Auto: Claude decides what is safe to run without asking", with "Change..." to its right. "Allowed for this chat:" heads a white list that takes about half the dialog. It has three rows: "Run git push (any arguments). Bash(git push:*). Allowed: time not recorded." (selected, white on blue), "Fetch pages from docs.python.org. WebFetch(domain:docs.python.org). Allowed 19 October 2026 at 03:53." and a kept folder, "Work in the folder" and the probe's Scratch folder path with its time (#334). The folder row is wider than the list, so a horizontal scroll bar runs along the list's bottom. Below the list, "Remove..." and "Remove All..." sit at the left and "Close" at the right. "About these permissions:" heads a read-only box that now shares the height with the list (about 169 tall, the list 186; #307): "Removing a rule applies from this chat's next turn." After a blank line it lists Claude Code's own settings for the chat's folder (#336): "From Claude Code's own settings. These apply to every Claude session working in this folder, here, in the desktop app or a terminal. The Chat Place only reads them; change them in Claude Code, for example with /permissions." and, for the probe's made-up folder, "Claude Code's own settings allow nothing extra for this folder." Every line fits; the box scrolls when there are more. The selected row measures 4.53:1 (white on Windows' blue, #0078D4), and unselected rows are black on white. In High Contrast Aquatic the boxes and buttons are white-outlined on near-black (#202020, 16.3:1 for the text), and the selected row is dark text on light aqua (#8EE3F0, 7.9:1).

**What looks off:** The list is mostly empty with two rules. Nothing else.

## chat-permissions-empty: Chat, Chat Settings, Chat Permissions with nothing kept (#332)

The same dialog with one row in the list, "Nothing is allowed beyond the permission mode.", selected. Everything else is as above.

**What looks off:** Nothing.

## chat-permissions-codex: Chat, Chat Settings, Chat Permissions for a Codex chat (#332)

The same 680 by 520 dialog, titled "Chat Permissions: Codex preview". The mode box reads "Can edit files in this folder; asks before anything else", with Change beside it. The selected list entry reads "No command approvals are remembered for this chat." Remove and Remove All now sit below the list on the left, with Close on the right. The About box shares the dialog's height with the list (list 186 tall, About box 169). Since #374 it opens with "Selected reviewer: human review. Can read files and edit the chat folder:" and the folder's path (wrapping after "tcp-"), then a four-line paragraph on automatic approval review and its boundaries, as in codex-change-mode. After a blank line comes the earlier text: when removal counts, that remembered commands may run outside the sandbox, and that only this chat in The Chat Place keeps the approval, ending "No Codex or Claude settings or rules are changed." at the box's bottom edge. The Codex saved-rules paragraph (#307) is now below the first view, so the scroll thumb is shorter. High Contrast Aquatic uses white outlines and text on near-black, and an aqua selected row. Control sizes and positions match the earlier dialog; only the two buttons and the text changed.

**What looks off:** Nothing in these pictures.

## codex-permission-kept: Answer with a TCP remembered approval (#307)

A 700 by 540 dialog. Request heads a 668 by 391 read-only box showing the command, starting folder, execution authority and remembered approval scope. A two-line paragraph explains that Allow for This Chat remembers the approval, while Allow Once keeps none. Allow for This Chat sits just below that box on the right. The bottom row contains Allow Once, Deny, Deny and Stop Turn, and Answer Later. Deny retains the default outline. Light mode uses black text and a white request box on a pale-grey dialog. High Contrast uses white outlines and text on near-black, with aqua Deny. All labels fit, with substantial empty space below the request explanation. Pixel measurements give 21:1 for ordinary light text and 16.29:1 for ordinary High Contrast text; the light default-button outline is 3.97:1 against the dialog background.

**What looks off:** Nothing in these pictures.

## chat-permissions-codex-kept: Review remembered Codex commands (#307)

A 680 by 520 dialog. Permission mode and Change run across the top. A 648 by 186 list takes the middle, with git commit selected above git push. Long rows continue beyond the initial horizontal viewport; a horizontal scrollbar runs below them. Remove and Remove All sit below the list at the left, and Close at the right. A 648 by 169 About box opens with "Selected reviewer: human review. Can read files; changes require approval." and the automatic-review paragraph (#374), then explains removal, mode changes and command authority; the Codex saved-rules paragraph and "Codex's own saved rules allow nothing extra." are now below the first view, reached by scrolling. High Contrast uses white outlines, near-black backgrounds and an aqua selected row. The selected light text measures 4.53:1 (#FFFFFF on #0078D4); High Contrast selected glyph cores measure 7.89:1 (#263B50 on #8EE3F0).

**What looks off:** Nothing in these pictures; long rules use the scrollbar.

## codex-review-history: Chat Permissions for a Codex chat with automatic approval review (#374)

The 680 by 520 Chat Permissions dialog, titled "Chat Permissions: Automatic review preview", laid out exactly like chat-permissions-codex. The mode box reads "Can edit files in this folder; automatic approval review", with Change... beside it. The list holds one selected row, "No command approvals are remembered for this chat.", and Remove..., Remove All... and Close sit below it. The About box (648 by 169) is scrolled to its end, which reads "Recent decisions made for you, by automatic review and by Allow for This Chat (newest first):" on one line that fits (the code's own heading since #596, which lists newest first as Lists does), a blank line, "Codex automatic review allowed the request.", "Command: git status", "Reason: Read the project status.", a blank line, "Codex automatic review denied the request." and "Reason: Access was outside the requested task.", leaving about a third of the box empty below. The scroll thumb sits at the bottom of its track.

Text is black on white (21:1) and the selected row white on #0078D4 (4.5:1). In High Contrast Aquatic the text is white on #202020 (16.3:1) and the selected row #263B50 on aqua #8EE3F0 (7.9:1); in Desert the text is dark on cream (#FFFAEF, 10.4:1 or better) and the selected row cream on rust brown (#FFF5E3 on #903909, 7.0:1). At 175% (1190 by 910) the same lines show larger, with more space below them.

**What looks off:** Nothing.

## backup-schedule: File, Backup, Backup Schedule, daily, encrypted, after a failure (#437, #442)

The 606 by 493 Backup Schedule dialog. From the top: "Back up automatically:" over a full-width box reading "Every day". "Folder for the backups:" over the folder path, with Browse... beside it. "Backups to keep:" over a narrow spin box reading 5. Then a row with the checked box "Encrypt them with a passphrase kept on this computer" and, at the right, Change Passphrase.... Below is a read-only box filling the width and most of the remaining height, with three paragraphs: how scheduled backups run and are pruned; what the kept passphrase means; and the last backup and the last failure. All of it wraps inside the box, with about a third of it empty below. Save (the default) and Cancel are at the bottom right. Nothing is cut off or overlapping.

**Since #118's number boxes (2026-12-13):** the "Backups to keep" box is framed as the Folder box above it is, and now matches it: white, a faint edge at the top and left and the same grey line along the bottom (#838383 on #F0F0F0, 3.3:1), in place of its dark outline; one white line all round in High Contrast Aquatic and one dark line in Desert, as the Folder box has there. It is 4 pixels wider (50 by 23), and nothing else moved. Run in every variant with no layout problems flagged; accepted in light-100, hc-aquatic-100 and hc-desert-100, the variants with a baseline.

Labels are black on #F0F0F0 (18.4:1), the box text black on white (21:1), and the buttons' text black on #FDFDFD (20.6:1). In High Contrast Desert, text is #202020 on cream #FFFAEF (15.7:1), and the default Save button is cream on rust brown (#FFF5E3 on #903909, 7.0:1).

**What looks off:** Nothing.

## main-kept: Claude history after its original transcript disappears

The two reviewed 100% pictures show a 1000 by 720 window. The session list
fills the left two fifths and the chat fills the right. The selected row and
heading say the original transcript is gone; the heading identifies a kept
Claude chat as read-only. Four invented messages remain readable. Below them,
About replying contains a read-only note explaining the kept copy and backups;
there is no reply box, Continue Here or Open in Claude button. Show tool activity,
New Session and Refresh remain below the note. The note has generous space beneath
its three visible lines and the controls do not overlap.

The light picture uses black text on white in the messages and note, with blue
selection. High Contrast uses white text on #202020, white outlines and aqua
selection; its dotted selection focus is visible. The probe reported no layout
problems in either picture. No new visual defect was found.

## restore-chooser: Restore from Backup, choosing chats (#450)

The 666 by 513 Restore from Backup chooser. At the top, "About this backup:" (its B underlined, since 0.6.9) labels a read-only box with the backup's description: "Restore 4 chats from SURFACEPRO7, backed up on 31 October 2026 at 09:00? Claude 3, Codex 1.", a blank line, then what restored chats are, wrapped to four lines with a scroll bar. Below it, "Chat list:" over a list filling most of the dialog, with "Space switches a chat between Restore and Skip." under it: four rows, the first selected, each starting "Restore:" or "Skip:" (the third is "Skip: Release notes for 0.3.3, Codex, AIChat, last active 28 October 2026"). Select All and Select None at the bottom left; "Restore 3 Chats" (the default) and Cancel at the bottom right. Nothing is cut off or overlapping.

Text is black on white (21:1), the label black on #F0F0F0 (18.4:1), and the selected row white on #0078D4 (4.5:1). In High Contrast Desert, rows are #3D3D3D on cream (10.4:1), the selected row cream on rust brown (#FFFAEF on #903909, 7.3:1), and the default button #FFF5E3 on #903909 (7.0:1).

**What looks off:** Nothing.

## Codex conversation workflows (#467)

Reviewed from all 16 final Light and Aquatic High Contrast PNGs on 2026-11-01.
The probe reported no cut-off controls, overlaps or controls outside the window.
An independent reviewer also opened all 16 captures. Pixel samples give white
on blue (#FFFFFF on #0078D4) 4.5285:1 for Light selection; dark text on aqua
(#202020 on #8EE3F0) 11.1694:1 in High Contrast. Body text is black on white
(21:1), or white on #202020 (16.2933:1). Focus outlines follow those system colors.

**codex-attachments:** The main window has sessions on the left and messages on
the right. Below the reply box and Send/Stop/Commands/Attach Files buttons, a
short list shows reference-diagram.png and requirements.txt. The attachment list
takes space from the conversation area without overlapping the tool-activity
checkbox or bottom buttons. Long session and history rows scroll horizontally.

**codex-tools (2026-11-06, #558):** The 700 by 540 Connected Tools dialog has
five rows in a 668 by 211 list: project-notes (connected, 1 tool), build-reports
(needs sign-in), reference-search (off), The Chat Place session tools (available
while running), and Project documents (off, Codex app). Below are Sign In,
Reconnect, Copy with Tool Off, Refresh and Close. A large read-only Details box
fills the lower half; its four lines and all button labels fit. Compared with
the previous pictures, two rows were added, Reconnect replaced Read Status,
and Copy with Tool Off and Refresh moved 5 pixels left. No controls overlap.

Since 2026-11-09 (#596), the Details box's note is plainer and starts with what
changing a tool does in Codex ("In a Codex chat, a tool can't be turned on or off
in the chat itself..."). It wraps to five lines, ending "...it's declined for
you.", with room to spare: the box's scroll bar has no thumb. Nothing else
moved. Measured again: black on white 21:1 in light, white on #202020 16.29:1
in High Contrast Aquatic.

Light has black text on white (21:1), with white selected text on blue #0078D4
(4.5285:1). The existing dotted focus mark remains #FF872B on that blue,
1.8874:1, below 3:1 ([#181](https://github.com/TheIdeaPlace/AIChat/issues/181)).
High Contrast Aquatic uses white on #202020 (16.2933:1), selected text #263B50
on aqua #8EE3F0 (7.8933:1), and focus #711C0F on aqua (7.6773:1). The native
focus defect is unchanged from the prior baseline; accepting this layout does
not mark that defect fixed.

**codex-tools-empty (2026-12-02, #746):** The same 700 by 540 dialog with two rows at the top
of the 668 by 211 list: The Chat Place session tools, then, selected, "Codex has no connected
tools set up yet. The last Claude chat you checked has 4 connected tools. Details (Alt+D) says
how to add one." That row is wider than the list, which cuts it off after "says how to" at
100% (inside "add" at 175%), with a horizontal scroll bar below. Change Tool sits between Reconnect and Refresh. Details starts
with the whole selected row. The last visible line of the note, ending in "it's declined
for you.", sits partly below the edge of the scrolling box at 100%.
In Light, text is black on white (21:1), the selected row white on #0078D4 (4.53:1) and button text
black on #FDFDFD (20.65:1), the same at 175%. In High Contrast Aquatic, text and button labels are
white on #202020 (16.29:1) and the selected row is #263B50 on #8EE3F0 (7.89:1). Its dotted focus
mark is the one described for codex-tools (#181).

**connected-tools-empty (2026-12-02, #746):** The Claude dialog with one row, selected: "Claude has
no connected tools in this chat's folder. The last Codex chat you checked has 2 connected tools.
Details (Alt+D) says how to add one." The list cuts it off inside "says", with a horizontal scroll bar
below. The button row is connected-tools', every label whole. Details has the row's whole text on
two lines, a blank line, four lines on where Claude's tools come from, a blank line, and the note,
whose fifth line is cut through by the box's bottom edge, with the rest below it; the box has a vertical
scroll bar. The colours and ratios are codex-tools-empty's, in both Light and High Contrast Aquatic.

**codex-commands:** Search at the top, a large command/skill list below, and
Insert/Cancel at the lower right. The twelve synthetic rows include /plan,
Goal/memory/background controls and an explicit $code-reviewer skill. Since #596 no row
says "native" or "terminal": /plan reads "Choose Plan mode, or go back to Default mode.",
/goal "Read this chat's Codex goal and its usage." and /background "List background tasks
and stop one."; the longest row, /skills, still fits. All rows
fit without vertical scrolling at the captured size. Search has a visible focus
border; the selected first row uses the system selection color.

**codex-collaboration:** A compact single-choice dialog, 374 by 189 pixels in
Light, titled "Plan Mode" (it was "Codex Collaboration Mode" before #596), with the
prompt "Mode for Codex review, from its next turn:", two rows (Default and Plan), then
OK and Cancel. The prompt is black on #F0F0F0 (18.4:1). The title is Windows' inactive
caption, #919191 on #F3F3F3 (2.8:1), as every probe dialog's is, since the probe's window
isn't in the foreground. The
first row is selected. Neither choice nor button is clipped in either variant.

**codex-rewind:** Retry from Here, titled "Retry Codex review from before your message:
Review the parser before editing it." (#596, #608). Conversation Only is selected in the
three-choice group "What goes back". The other two choices say unavailable. The large What
Happens box says a new chat, "Codex review (retry)", starts with the conversation up to just
before your message, and its second paragraph, on two lines, reads "The files stay as they are.
Codex doesn't put files back, so only the conversation goes back. A retried Codex chat keeps the
original's settings." (it says "a retried chat" because Files only, which makes no chat, shows
it too). Text is black on white (21:1), white on #202020 in High Contrast Aquatic (16.3:1).
Retry (the default, sized for Put Files Back, so wider than Cancel) and Cancel are aligned at
the bottom right, with generous space above them. With Conversation only chosen the button
reads Retry; Files only is unavailable here, so it never reads Put Files Back in a Codex chat
except while that unavailable choice is selected.

**codex-aside:** The shared 680 by 600 Ask Aside dialog has a question box, Stop,
two history rows, a large Answer box, then Copy Answer, Clear List and Close in a
row at the bottom right, each whole, with Clear List 75 by 23 pixels between the
other two. Clear List is greyed in this picture, as a question is being answered:
its text measures 3.6:1 on its button in Light and 6.7:1 in High Contrast Aquatic,
Windows' own colours for a turned-off button. Copy Answer and Close measure 20.6:1
in Light and 16.3:1 in High Contrast Aquatic. With nothing asked, which the probe
doesn't photograph (seen in a screenshot of the keyboard walk), the Answer box's
intro takes four lines at the top of the box, whole. The selected history row is long and scrolls horizontally; its
complete answer is readable below. The question has the insertion caret. The Claude
**ask-aside** regression capture has the same layout. Claude **connected-tools** retains Reconnect and
Turn Off for This Chat in its unchanged layout. Since #468 its Details paragraph
ends "Reading this list starts the tools that are on; a tool turned off for this
chat isn't started.", and says "You can't add one here: add or remove them in Claude
Code or on claude.ai."

Since 2026-11-11, the Claude **connected-tools** button row has Turn Off for New Chats
(144 by 23 pixels, its N underlined) between Turn Off for This Chat and Refresh, which
moved 150 pixels right, from x=315 to x=465. The row is Sign In, Reconnect, Turn Off for
This Chat, Turn Off for New Chats and Refresh on the left, and Close at the right. Every
label is whole, and 61 pixels are left between Refresh and Close in the 684-pixel-wide
window's client area. At 175% the new button is 252 by 42 and 138 pixels are left. Its
text measures 20.65:1 in Light (#000000 on #FDFDFD) and 16.29:1 in High Contrast Aquatic
(#FFFFFF on #202020). The Details paragraph grew by a sentence about new chats and is now
six lines: at 100% its last line, "on; a tool turned off for this chat isn't started.",
is cut through by the box's bottom edge, and the box's scroll bar now has a thumb. At
175% the paragraph runs on past the box's bottom edge, its visible last line ending
"...that are on; a". No controls overlap.

All six Codex surfaces and the two Claude regression surfaces render in the
selected system theme. No new visual defect was found.
The main attachment surface retains the existing native-list focus ambiguity
tracked in [#181](https://github.com/TheIdeaPlace/AIChat/issues/181): inactive
selected rows stay blue. That existing focus-indicator defect is not resolved
by the passing text-contrast measurements above.

## export-chats: Export Chats, choosing chats and a format (#461)

The 666 by 513 Export Chats dialog, made from the same chooser as Restore from Backup. At the top, "About this export:" (its x underlined, since 0.6.9) labels a read-only box: "5 chats in the session list's current view, newest first. Choose the ones to export and the format; the folder comes next. Each chat becomes its own file, and no file is ever replaced.", wrapped to two lines. Below it, "Chat list:" over a list filling most of the dialog, with "Space switches a chat between Export and Skip." under it: five rows, the first selected, the first and third starting "Export:" and the rest "Skip:" (the fourth is "Skip: Try plan mode, GitHub Copilot CLI, AIChat, last active 28 October 2026"). Under the list, "Format:" and a Markdown choice box. Select All and Select None at the bottom left; "Export 2 Chats" (the default) and Cancel at the bottom right. Nothing is cut off or overlapping.

Text is black on white (21:1), the labels black on #F0F0F0 (18.4:1), and the selected row white on #0078D4 (4.5:1). In High Contrast Desert, the heading, labels and Format box are #202020 on cream (15.7:1), rows #3D3D3D on cream (10.4:1), the selected row cream on rust brown (#FFFAEF on #903909, 7.3:1), and the default button #FFF5E3 on #903909 (7.0:1).

**What looks off:** Nothing.

## lists-subagents: Tools, Subagents: one still working, one finished (#468)

The 820 by 660 Lists dialog, titled "Lists: Fix the flaky upload test", with "The whole chat" in Show items from. Kinds holds seven rows, 788 by 111, all in view, the last, "Subagents (2)", selected. Below an empty Filter box, "List: Subagents (2):" heads a list 788 by 120 with two rows: "Explore: Find where uploads signal done. Running, 1 message, 1 tool call, under a minute so far" (selected, with the focus outline) and "code-reviewer: Review the retry change. Done, 2 messages, 2 tool calls, 4 minutes". Details, 788 by 170, in the standard font, says "Explore: Find where uploads signal done", "Running, 1 message, 1 tool call, under a minute so far.", then "Prompt:" with the prompt and "Final report:" with "No report yet.", with blank lines between. Read Conversation (120 wide) and Copy sit at the right under the page, and Close below Copy, the same width and right-aligned with it.

Rows and Details are black on white (21:1) and selected rows white on #0078D4 (4.5:1). In High Contrast Aquatic the text is white on #202020 (16.3:1) and selected rows #263B50 on aqua #8EE3F0 (7.9:1), with white outlines. Nothing is cut off or overlapping.

**What looks off:** Only the existing focus mark (#181): Kinds and the list both show a selected row, and the focused row differs by a dotted outline, #FF872B on #0078D4 (1.9:1) in light, #711C0F on aqua (7.7:1) in High Contrast.

## subagent-chat: A subagent's conversation, read like a chat (#468)

A 760 by 560 dialog titled "Subagent code-reviewer, in Fix the flaky upload test". "Messages:" heads a white list, 728 by 458, that fills the dialog, with two rows: "Claude: Review the retry change in the uploader against main. Report anything that could make the upload test fail." and, selected, "code-reviewer: The retry waits too little: the server can take ten seconds to be ready. I raised the test's retries to three." Both fit with room to spare. Along the bottom, "Show tool activity (Ctrl+T)", unchecked, at the left and Close at the right. No button is the default, as in Lists. Selected row white on #0078D4 (4.5:1); in High Contrast Aquatic #263B50 on aqua #8EE3F0 (7.9:1), other text white on #202020 (16.3:1).

**What looks off:** The list is mostly empty with two messages, as it would be for a short subagent.

## usage-breakdown: Usage and Context, with what fills the context (#468)

The same 751 by 360 dialog as usage. "Usage and context:" heads a white list, 719 by 258, with eleven rows, all in view. The first, selected, is the context line, as in usage, whose text ends about 20 pixels short of the list's edge. Then "What fills the context, when the latest turn ended:", and on a row each, with no indent: "System prompt: 3,183 tokens", "System tools: 8,019 tokens", "MCP tools: 30,577 tokens (loaded when needed)", "Memory files: 1,279 tokens", "Skills: 9,056 tokens", "Messages: 14,431 tokens", "Autocompact buffer: 33,000 tokens (kept free for compacting)" and "Free space: 927,833 tokens". The last row is "Usage limits: not known until a Chat Place session runs a turn." Copy, Copy All and Close (the default) are at the bottom right. Selected row white on #0078D4 (4.5:1); High Contrast Aquatic rows white on #202020 (16.3:1), selected #263B50 on aqua (7.9:1), and Close filled aqua.

**What looks off:** The probe's first row says 2 tokens used and that the window's size isn't known, right above a breakdown with 14,431 tokens of messages and a free space figure. That's the made-up data: the breakdown is added to a session that has run no turn here.

## stop-background-task: Chat, Stop Background Task (#468; in File until #596, then in View until #575)

wx's standard single-choice dialog, 578 by 189. "Background work in Visual probe. Stop which?", then a list 532 by 49 with two rows: "Run the synthetic probe project's full Windows build and tests, running 3 minutes 10 seconds" (selected) and "Watch CI, running 1 minute 5 seconds". The long row fits, ending short of the scroll bar. A separator line, then OK (default) and Cancel at the bottom right. Selected row white on #0078D4 (4.5:1), the other black on white (21:1); in High Contrast Aquatic #263B50 on aqua (7.9:1) and white on #202020 (16.3:1), with OK filled aqua.

**What looks off:** The list keeps a scroll bar though both rows fit, which is wx's own list, as in copilot-change-mode. The button that stops the task says OK.

## chat-options: Chat, Chat Settings, Chat Options (#468, #596, #664)

A 620 by 670 dialog titled "Chat Options: Visual probe" (70 taller than before #664). At the top, label on the left: "Run as agent:" with a dropdown, focused, reading only the agent's name and model, "code-reviewer (uses its own model, opus)"; its description no longer follows it in the list. Under it, "Agent description:" labels a new read-only box, 478 by 56, with a scroll bar, holding the chosen agent's whole description, "Independent review of a change." Then "Output style:" reading "Concise". The three controls line up at x=116 and are 478 wide (they were 504 wide at x=90, before the longer "Agent description:" label). "Instructions for this chat:" heads a text box with two lines, the largest part of the dialog. "More folders:" heads a list with one selected row, a folder's full path. "Add Folder..." and "Remove" sit under it at the left. "About these options:" heads a read-only box whose four lines show whole. OK (default) and Cancel are at the bottom right. In High Contrast Aquatic the text is white on a dark background, the selected folder row dark on aqua, and OK filled aqua, as before. Seen in light-100 and hc-aquatic-100 at commit d02ec131; the colors are the same as before #664 and weren't measured again.

**What looks off:** Nothing.

## elicitation-form: A connected tool asks for input with a form (#468)

A 680 by 522 dialog titled "trip-planner asks: Visual probe". The probe's form has long text in it, to show how it wraps. "Message:" heads a read-only box, 648 by 110, with one line, "Where would you like to go, and for how long?", the text cursor at its start and a scroll bar. Below it the form, top to bottom. "City (required):" over a text box, with its description under the box on two lines: "Which city to plan for, written the way the local tourist office writes it, so that the hotels, trains and restaurants we" and "look up are all in the right place". "Nights (required):" over a text box, with "Between 1 and 14" under the box. Each label sits 2 pixels above its box, as Message's does. A check box, unchecked, whose label takes two lines: "Bringing pets, which some places charge extra for and a few don't allow at all, even when their own website says" and "they're welcome". A framed group, "Extras", with two unchecked check boxes: "Breakfast each morning, served in your room or downstairs, for everyone staying with you, and for anyone" and "who joins you later on", on two lines, then "Parking". The two text boxes line up with the Message box, starting at x=10 and 648 wide. C, N, B and E are underlined in City, Nights, Bringing pets and Extras, as M is in Message and S, D and L in the buttons. Send (default), Decline and Answer Later are at the bottom right. The form fits whole, with no scroll bar: the group ends 6 pixels above the form's lower edge, and every wrapped line shows whole, tails of letters included. Text is black on #F0F0F0 (18.4:1); the group's frame is pale, #DCDCDC, as in every group here. In High Contrast Aquatic the text and the frame are white on #202020 (16.3:1), and Send is filled aqua with #263B50 text (7.9:1).

**What looks off:** Wrapped text still stops short of the boxes' right edge: City's description by 50 pixels, the Bringing pets label by 42 and the Breakfast label by about 60 (the first two were 68 and 67, and Breakfast's hasn't moved). Breakfast and Parking have no underlined letter of their own. The Message box is mostly empty for one line.

## elicitation-url: A connected tool asks you to open a web page (#468)

A 680 by 380 dialog titled "notes (from the probe-tools plugin) asks: Visual probe". "Address:" heads a read-only box, 648 by 44, with the host and address on one line, "Opens example.com: https://example.com/sign-in?session=probe". "Message:" heads a second read-only box, 648 by 194, with "Open this page to finish signing in." Open in Browser, Decline (the default, outlined in blue) and Answer Later are at the bottom right. Text is black on white (21:1). In High Contrast Aquatic it is white on #202020 (16.3:1), and Decline is filled aqua with #263B50 text (7.9:1).

**What looks off:** The Message box is mostly empty for one line.

## elicitation-cant-show: A connected tool's form that can only be declined (#468)

The same 680 by 380 layout as elicitation-url, titled "trip-planner asks: Visual probe". "Note:" heads the top box, with the text cursor in it: "This form asks for something The Chat Place can't show (Trip), so you can only decline it or answer later. Decline tells the tool no. Answer Later leaves the turn waiting until you come back and decline, or stop the turn.", wrapped to two lines that fit with room for a third (black on white, 21:1; white on #202020 in High Contrast Aquatic, 16.3:1) (#599). "Message:" heads the lower box, with "Where would you like to go?". Only Decline (the default) and Answer Later are at the bottom right. Colors are as in elicitation-url.

**What looks off:** The Message box is mostly empty for one line.

## rewind: Retry from Here on your first message, with files (#468, #596)

A 640 by 460 dialog titled "Retry Visual probe from before your message: Make the uploader flush before it signals.", which fits the title bar. A framed group, "What goes back", 608 by 91, holds three radio buttons: "Conversation and files", "Conversation only" (chosen, with a dotted focus outline) and "Files only". "What happens:" heads a read-only box, 608 by 259, with two paragraphs. The first, on three lines: the new chat, "Visual probe (retry)", starts with no history, as your message was the first, your message goes in its reply box to change and send, and Visual probe is kept as it is, in the list. The second, on two lines: "The files stay as they are. Claude changed 1 file since this message: uploader.py. Choose Conversation and files or Files only to put it back." The lower two thirds of the box are empty, with a scroll bar. Retry (the default) and Cancel are at the bottom right; Retry is wider than Cancel, as it is sized for Put Files Back, its name when Files only is chosen, so the row doesn't move. The button text is black on #FDFDFD (20.6:1). Labels are black on #F0F0F0 (18.4:1), the box black on white (21:1), and the focus outline #0F0F0F on #F0F0F0 (16.8:1). In High Contrast Aquatic text is white on #202020 (16.3:1), the group's frame is white, the focus outline #DFDFDF (12.2:1), and Retry is filled aqua with #263B50 text (7.9:1). codex-rewind is the same dialog, as described under Codex conversation workflows.

**What looks off:** The box is mostly empty for two short paragraphs.

## rewind-files: Retry from Here with Conversation and files chosen, and its warning (#468, #596)

The same 640 by 460 dialog and title as rewind, with "Conversation and files" chosen and carrying the dotted focus outline. "What happens:" heads the same 608 by 259 box, with three paragraphs. The first is rewind's. The second, on four lines: "Every file Claude changed with its edit tools anywhere in this chat goes back to the last version Claude Code saved before your message, which is usually Claude's own. Anything you edited by hand since Claude last changed that file is lost, even edits from before this message. Files Claude created since your message are removed, and files Claude never touched stay as they are. This can't be undone." The third, on two lines: "Claude changed 1 file since this message: uploader.py. Changes made by commands it ran (a build, a script) are never put back." All of it fits, with about 90 pixels of the box empty below it, and the words read whole with nothing cut off. Retry (the default) and Cancel are at the bottom right. The text is black on white (21:1). In High Contrast Aquatic it is white on #202020 (16.3:1), the group's frame is white and Retry is filled aqua with #263B50 text.

**What looks off:** Nothing. "This can't be undone." sits at the end of the second paragraph in the same plain text as the rest.

## rewind-files-only: Retry from Here with Files only chosen, and Put Files Back (#596)

The same 640 by 460 dialog and title as rewind, with "Files only" chosen and carrying the dotted focus outline. "What happens:" heads the same 608 by 259 box, with three paragraphs: rewind-files' warning, on four lines; "Claude changed 1 file since this message: uploader.py. Changes made by commands it ran (a build, a script) are never put back.", on two; and "The conversation in Visual probe isn't changed." About 110 pixels of the box are empty below them. The default button reads "Put Files Back", with P underlined, and fits its button with room to spare; Cancel is beside it at the bottom right. Text is black on white (21:1), the buttons black on #FDFDFD (20.6:1). In High Contrast Aquatic text is white on #202020 (16.3:1) and Put Files Back is filled aqua with #263B50 text (7.9:1).

**What looks off:** Nothing.

## codex-chat-options: Codex instructions and additional folders (#558)

Reviewed on 2026-11-06 in light-100 and hc-aquatic-100. This 620 by 600 dialog
has an Instructions for this chat label and a 584 by 261 text box at the top.
Two short instruction lines sit at its top left, with a visible insertion caret
and generous blank space below. More folders labels a 584 by 70 list with one
selected full path, ending Projects\Website. Add Folder and Remove sit below
it on the left. About these options labels a 584 by 90 read-only box explaining
per-turn instructions and the folder-editing permission scope. Since #596 it reads,
on three lines: "Instructions are sent with each Codex turn. Codex can change files in
these folders only when its permission mode lets it edit files. A folder you remove is
left out of the next turn. Changes apply when you choose OK." The third line ends at
"choose OK." with the rest of the box empty, and no scroll is needed.
OK and Cancel sit at the lower right. There are no Claude agent or output-style
fields. All labels and the full folder path fit; no controls overlap.

Light has black text on white (21:1) and light grey #F0F0F0 (18.4273:1).
The selected path is white on blue #0078D4 (4.5285:1). Its native text-box border
is #ABADB3: 1.9687:1 against the outer #F0F0F0 and 2.2436:1 against inner white,
below the review's 3:1 border target (the same native-border limitation tracked
in [#532](https://github.com/TheIdeaPlace/AIChat/issues/532)). These are unmodified Windows control
colours, for which WCAG's native-control exception is relevant; this measurement
does not establish an application-specific regression. High Contrast Aquatic
uses white text and outlines on near-black #202020 (16.2933:1), dark #263B50 text
on the selected aqua #8EE3F0 row (7.8933:1), and a visible light caret (12.2263:1).
No new layout or theme defect was observed. Higher display scales were not
captured in this review.

## lists-codex-approvals: Tools, Lists: Auto Approvals in a Codex chat (#564, #596)

The Lists dialog for "Codex history preview", on "Auto Approvals (5)", the eighth and last row of Kinds, selected. Above it, Commands and Decisions say "not available", and Subagents reads "Subagents (0)" (#558). "List: Auto Approvals (5):" holds five rows, newest first: "Allowed: git diff. You allowed it for this chat." (selected; "Saved rule for this chat" until #596), "Allowed: rg -n "def build" thechatplace. Automatic review.", "Denied: curl https://example.com/install.sh. Automatic review.", "Allowed: python -m pytest -q tests/test_lists.py. Automatic review." and "Allowed: git status --short. Automatic review." All fit the 788 wide list without cutting off. Details shows the selected notice, "Allowed git diff, as you said for this chat." Copy is under the page and Close below it. High Contrast Aquatic follows the theme as in code-blocks.

**What looks off:** Nothing. The denied row is told apart by its first word only, as the list has no colours of its own.



## About models and New Session (#843, 2026-12-03; Claude re-captured 2026-12-05)

## New surfaces

### About models: Claude

A 740 by 620 dialog. Models is a full-width list near the top, 704 by 130, with six rows:
Default (your Claude Code setting, currently Opus 5.5), Opus (currently Opus 5.5), Sonnet (currently Sonnet 5.5),
Haiku (currently Haiku 5.5), Opus 4.8 and Haiku 4.5. Sonnet is selected. Model details below is 704 by
256 with a vertical scrollbar; its text names Sonnet, its identifier, the version now, Claude
Code's own line, the effort levels, fast mode and thinking, that it is always the newest Sonnet,
the subscription, then one paragraph about effort, with room to spare. List status beneath is
704 by 74 and says Claude Code's own list was read at 2:41 PM. Use selected model, Refresh model
list and Close sit in a right-aligned bottom row, each with its access key
underlined. White boxes and black text on light gray; HC uses dark fields, white text and aqua
selection and Close fill. Nothing is clipped (#843, re-captured 2026-12-05).

### About models: Codex

The same 740 by 620 arrangement and field sizes. Two synthetic models occupy the list's first
two rows; Synthetic fast model is selected. Details shows probe-fast, Codex's description for
small quick tasks, low and high effort with default low, text input and the ChatGPT
subscription, then the effort paragraph. The bottom field says this is a synthetic provider
catalog for the probe. Colors, scrollbars and button row match the Claude surface in both themes.

### About models: Copilot

The same arrangement and dimensions. The list contains Copilot's configured model and Synthetic
Copilot model (1x), with the second selected. Details names probe, says Copilot offered it to the
latest chat, explains the request multiplier and Copilot's own effort. List status says these are
the models Copilot offered its latest chat, and that Refresh doesn't start a chat. The light and
HC palettes match the other About models surfaces. No clipping or crowding.

### About models: Codex, API credits

The same 740 by 620 arrangement. GPT-5 nano is selected above a synthetic unpriced model.
Details shows gpt-5-nano, what it suits with OpenAI's deprecation and check date, low to high
effort, that it comes from TCP's own price table, the price per million tokens, the largest input
and output, and the API-key billing line, then the effort paragraph, all wrapping cleanly with
room below. Status says these are dated API choices. Light: white and light gray with blue
selection; HC: dark with white text and aqua selection and Close.

### New Session with Claude Code's list read

New Session. Model shows Haiku 4.5, a pinned version chosen in About models; the
About models... button (L underlined) is under it. Effort is disabled and reads Not offered for
this model in gray text. Permission mode, Chat Options and the permission note follow, then the
empty First message and Start and Cancel. No clipping in either theme (#843, 2026-12-05).

## Changed and newly captured New Session forms

### Claude New Session

The form is 680 by 637, 17 taller than its baseline. About models is a 105 by 23 button under
Model, aligned with the input fields. Effort and subsequent fields move down 31 pixels. The
First message field is 644 by 72, 14 shorter than before; Start/Cancel move down 17 pixels.
The existing two-column alignment and full-width permission note remain. Light uses black text
on white/light gray; HC uses white on dark and aqua for the selected folder and Start. No overlap.

### Codex New Session with models

The form grows from 680 by 697 to 680 by 728. About models appears under the selected Synthetic
Codex model. Effort, permissions, note, First message and bottom buttons all move down 31 pixels.
Effort shows Extra high. The permission note is fully readable in its allotted field, and First
message remains 644 by 72. Both themes follow their native colors with visible selected Provider
focus and Start outline/fill. No clipping or unusual spacing.

### Copilot New Session

The form grows from 680 by 651 to 680 by 682. About models sits under the long preview model
name, which still fits. Effort, permissions and everything beneath move down 31 pixels; the
First message field stays 644 by 72. Copilot's effort field is gray/disabled. Its permission note
fits in both themes. The previous alignment and button sizes remain.

### Codex New Session on API credits

This run supplies its first baseline: 680 by 728. Charge to sits above Model and reads API
credits; Model shows gpt-5-nano. About models is directly below it. Effort reads Codex's default;
Permission mode allows edits in this folder. The API-credit permission note spans the form under
Chat Options. First message is 644 by 117, above Start and Cancel. All labels and buttons fit.
The light form uses white fields on gray; HC is dark with white text and aqua selected folder
and Start button. There is no prior baseline for comparison in this run.

## codex-auto-review

The provider is fixed to Codex, with folder, work-in, disabled branch/start-from, title and disabled default model/effort fields. About models remains enabled beneath Model. Permission mode shows automatic approval review. The permission note and empty first message follow, with Start and Cancel at bottom right.

Current dialog: 680 by 697. About models is 105 by 23 at (241, 227); First message is 644 by 87.
Previous dialog: 680 by 666; First message was 644 by 87. The added row moves effort and subsequent fields down 31 pixels. Bottom controls remain in the window.

## codex-continue

Continue Here fixes the folder and fills the title with Codex still working (continued). The form starts at x=114 rather than the wider branch-column alignment. About models sits below the disabled default model, above effort and read-only permission mode. About continuing includes the still-working warning and saved-rule explanation; first message and bottom buttons remain visible.

Current dialog: 680 by 620. About models is 105 by 23 at (114, 103); First message is 644 by 74.
Previous dialog: 680 by 620; First message was 644 by 105. The added row moves effort and subsequent fields down 31 pixels. Bottom controls remain in the window.

## codex-new

Provider has Codex selected. The default Model and Effort are disabled while choices load, but About models is enabled. Permission mode allows edits, followed by Chat Options, the saved-rule note and an empty message field.

Current dialog: 680 by 728. About models is 105 by 23 at (241, 258); First message is 644 by 72.
Previous dialog: 680 by 697; First message was 644 by 72. The added row moves effort and subsequent fields down 31 pixels. Bottom controls remain in the window.

## continue-here

Continue Here fixes the folder and fills the upload-test title. Model and Effort show Claude Code defaults. About models is the new button under Model; auto permission mode and Chat Options remain. The continuing note and message field sit below, with no controls pushed off the form.

Current dialog: 680 by 620. About models is 105 by 23 at (114, 103); First message is 644 by 119.
Previous dialog: 680 by 620; First message was 644 by 150. The added row moves effort and subsequent fields down 31 pixels. Bottom controls remain in the window.

## copilot-continue

Continue Here fixes the folder and fills Copilot still working (continued). Copilot's configured model and disabled own-effort field are separated by About models. Agent permission mode precedes the large continuing note. The first message field and Start/Cancel remain visible below.

Current dialog: 680 by 620. About models is 105 by 23 at (114, 103); First message is 644 by 90.
Previous dialog: 680 by 620; First message was 644 by 121. The added row moves effort and subsequent fields down 31 pixels. Bottom controls remain in the window.

## copilot-new

Provider shows Copilot; default Model and own-effort fields are disabled. About models is enabled between them. Agent permission mode, the multi-line Copilot explanation and empty message field follow. No Chat Options row appears.

Current dialog: 680 by 682. About models is 105 by 23 at (241, 258); First message is 644 by 72.
Previous dialog: 680 by 651; First message was 644 by 72. The added row moves effort and subsequent fields down 31 pixels. Bottom controls remain in the window.

## new-session-api-credits

Charge to shows API credits above the selected Fable model. About models is below it. The API-key explanation appears in the scrollable permission note, with more text below the initially visible portion. First message and the bottom buttons fit. This scrolling also occurred in the previous baseline.

Current dialog: 680 by 668. About models is 105 by 23 at (241, 258); First message is 644 by 72.
Previous dialog: 680 by 637; First message was 644 by 72. The added row moves effort and subsequent fields down 31 pixels. Bottom controls remain in the window.

## new-session-branch-in-use

Work in shows A new worktree, Branch shows main (in use in another worktree), and Start from is disabled. About models sits under the default Claude model. Effort and auto permission mode are followed by the permission note and empty message field.

Current dialog: 680 by 637. About models is 105 by 23 at (241, 227); First message is 644 by 72.
Previous dialog: 680 by 620; First message was 644 by 86. The added row moves effort and subsequent fields down 31 pixels. Bottom controls remain in the window.

## new-session-fable-plan

The subscription form selects Fable, with About models beneath. Its permission note starts with the plan allowance and usage-credit explanation, then ordinary permissions. The note fits, and the message field remains fully inside the dialog.

Current dialog: 680 by 682. About models is 105 by 23 at (241, 227); First message is 644 by 72.
Previous dialog: 680 by 651; First message was 644 by 72. The added row moves effort and subsequent fields down 31 pixels. Bottom controls remain in the window.

## new-session-unpriced

The final picture displays API credits and selects Future model (price unknown), fully visible in the Model field. About models is directly below it. Permission and billing explanations sit above the large empty First message field; Start/Cancel remain at bottom right. Both themes fit and follow their native colors.

Current dialog: 680 by 728. About models is 105 by 23 at (241, 258); First message is 644 by 117.
No prior baseline exists for this surface in this checkout.

## new-session-worktree

Work in shows A new worktree; Branch reads fix/login and Start from reads origin/main, fetched first, both enabled. About models appears below the default Claude model. Effort, permission mode, note, message and Start/Cancel retain the two-column/full-width alignment.

Current dialog: 680 by 637. About models is 105 by 23 at (241, 227); First message is 644 by 72.
Previous dialog: 680 by 620; First message was 644 by 86. The added row moves effort and subsequent fields down 31 pixels. Bottom controls remain in the window.


## About models before Copilot has saved choices

A 740 by 620 dialog with the same 704 by 130 Models list, 704 by 256 scrollable Model details
field and 704 by 74 List status field as the other About Models surfaces. The sole row,
Copilot's configured model, is selected. Details says Identifier: Provider default, explains that
the actual model is known when the chat starts, and attributes the default to Copilot's
configuration rather than a cached model response. The start of About effort remains visible
at the bottom and continues through the scrollbar. List status fits in two lines and explicitly
says no model list has been saved, only the configured model is available, and opening a
Copilot chat then refreshing obtains choices. Use selected model, Refresh model list and Close
remain at the bottom right. Light uses black text on white fields, gray form background and a
blue selected row; HC uses white text/dark fields with aqua selection and Close fill. Both pass;
zero JSON flags and no visible clipping, crowding, overlap or theme mismatch. This is a new
surface, with no prior baseline to compare.

## 0.6.7 batch fixes (#816, #828; probe run 2026-12-08, light-100 and hc-aquatic-100)

- **main-express:** the pixels are unchanged: each row is still one line, cut off at the list's right edge. What changed is the row's text, which now holds as much of the reply as a screen reader reads (#816), so the row's text and its accessible name match.
- **lists-decisions, lists-subagents:** only the Kinds list's "Links" count changed, from 1 to 3. That comes from the probe's sample reply gaining local file links in #687 (2026-11-20); these two pictures hadn't been re-taken since. No layout change.
- The other 12 pictures matched the baseline. No layout problems were flagged in any of the 18.

## starting-balance: Usage and Spending, Set Starting Balance (#970; probe run 2026-12-22, light-100 and hc-aquatic-100)

A small dialog, 464 by 266, titled "Set Starting Balance". Three labeled fields run down it, each label above its field and each field the dialog's full width: "Provider:" with a dropdown showing "Claude API credits", "Amount in dollars:" with a text box holding "50.00", and "Start date (year-month-day):" (access key D, so Alt+S is Save's alone) with a text box holding "2026-12-01". Two lines of plain text follow: "Spending The Chat Place records from the start date on is taken from the balance." and "Spending outside The Chat Place isn't counted." Both fit, the first ending a few pixels short of the right edge. "Save" (the default button, with a blue outline), "Remove Balance" and "Cancel" sit at the bottom right. Light is black text on the gray form and on white fields (18.4:1 and 21:1). High Contrast Aquatic is white on near-black (16.3:1), with Save filled light aqua and dark text (7.9:1). No layout problems were flagged.

**What looks off:** Nothing.

Retaken at bb421183 with the access key moved from "&Start date" to "Start &date"; nothing else changed.

## usage-spending: Usage and Spending (#970, #976; #996, light-100 and hc-aquatic-100)

A dialog about 871 by 420, titled "Usage and Spending". A label, "Usage and spending:", sits above a list that fills most of the dialog (839 wide). The list has 14 rows, grouped under plain heading rows: "Claude plan" (selected, with its 5-hour and weekly limits), "Claude API credits" (spent today, in the last 7 days, since the total was reset, left of the $20.00 limit, and the starting balance), "Codex plan" (its 5-hour limit, read six hours ago, so longer ago than its window: "Codex 5-hour limit: 40% used when read, may have changed since; resets on March 1 at 9:00 AM. From the last Codex usage read, 6 hours ago.") and "GitHub Copilot" (chat messages and premium requests). Reset dates read month first ("resets on March 1 at 9:00 AM"). The longest row, "Starting balance: About $18.60 left of $50.00, from spending recorded in The Chat Place since December 1. Spending outside The Chat Place isn't counted.", is shown in full, ending about 20 pixels short of the list's right edge. Five buttons sit at the bottom right. They are "Check Claude now", "Check Codex now", "Set Starting Balance...", "Refresh" and "Close" (the default). Light is black on white rows (21:1), with the selected row white on blue (4.53:1) and buttons 20.7:1. High Contrast Aquatic is white on near-black (16.3:1), the selected row and Close dark on light aqua (7.9:1 and 11.2:1), and an inactive grey title bar in the new capture. No layout problems were flagged.

At 150% the window is 1301 by 630 and the list is 1263 by 488. The Starting balance row leaves 39 pixels before the right border and the Codex row leaves 58. All five buttons fit. Check Codex now is 174 by 36. The selected row is white on #0078D4 (4.53:1). The native secondary button borders remain faint (#D0D0D0 against #F0F0F0, 1.35:1).

**What looks off:** Nothing. The earlier run's cut-off Starting balance row (the list was 728 wide) is fixed. The stale Codex row (#976) is the second longest and ends well inside the list.

## main-topics: A chat with two topics (#780; probe run 2026-12-26 at eb5d149 on GitHub's Windows, light-100)

The main window with the usual layout: the session list on the left, the messages and the reply box on the right. The messages list has six rows. The first is "Topic 1: Where is the log kept? Started December 26.", followed by a question and its answer. The fourth is "Topic 2: Can the new mail sound be turned off? Started December 26.", followed by its own question and answer. The topic rows use the same font, size and indent as the messages around them. Under the list, the reply box's label says which topic it's for: "Your message to topic 2: Can the new mail sound be…", cut at a word, on one line about half as wide as the box.

Text is black on white (21:1) and the selected row white on #0078D4 (4.5:1). In High Contrast Aquatic (run of 2026-12-25), text is white on #202020 (16.3:1) and the selected row is light aqua with near-black text (7.9:1 measured, with smoothed text).

**What looks off:** Nothing is cut off or overlapping. A topic row is told from a message only by its words.

## main-topic-reply: The reply box for an earlier topic (#780; probe run 2026-12-26 at eb5d149 on GitHub's Windows, light-100)

As main-topics, with topic 1 renamed "Where the log is kept, and how to send it to support". Its row is selected, and says the whole name. The text cursor is in the empty reply box, whose label reads "Your message to topic 1: Where the log is kept, and how…". Send, Stop, Commands and Attach Files are under it, where they always are.

**What looks off:** Nothing. The label has room for its longest name. In High Contrast (2026-12-26) the text is white on dark grey, the selected row dark on light blue, and nothing is cut off.

## new-topic: Chat, Topics, New Topic (#780; probe run 2026-12-26 at eb5d149 on GitHub's Windows, light-100)

A small dialog, 332 by 146, titled "New Topic". "Topic name:" is above a text box holding "Topic 2", all of it selected, white on blue, with a blue underline for focus. A thin line, then OK (the default) and Cancel at the bottom right.

**What looks off:** Nothing. In High Contrast (2026-12-26) the selected name is dark on light blue, and both buttons have a border.

## go-to-topic: Chat, Topics, Go to Topic (#780; probe run 2026-12-25 at fb14f22c, light-100 and hc-aquatic-100)

A small dialog, 453 by 189, titled "Go to Topic". The label "Topics:" is above a list, 407 by 49, with one row for each topic, worded as in the messages list. The topic you're in, Topic 2, is selected, with a thin dotted focus outline. A thin line runs under the list, with OK (the default) and Cancel at the bottom right. The colors match the main window's, and High Contrast Aquatic fills OK with light aqua.

**What looks off:** Nothing is cut off. The list is three rows tall and shows a grayed scroll bar when both topics already fit.

## rename-topic: Chat, Topics, Rename Topic (#780, #1003; probe run 2026-12-26 at 34cf12e0, light-100 and hc-aquatic-100)

A small dialog, 346 by 169, titled "Rename Topic". Two lines, "Leave it empty to use its first message." and under it "New name for topic 2:", are above a text box, 300 wide, holding "Can the new mail sound be turned off?", all of it selected. In light colors the box has a blue underline for focus. A thin line, then OK (the default) and Cancel at the bottom right. The label is black on #F0F0F0 (18.4:1) and the selected text white on #0078D4 (4.5:1); in High Contrast Aquatic they are white on #202020 (16.3:1) and dark blue on light aqua (7.9:1).

**What looks off:** Nothing.

## Codex workflows (2026-11-25, #729)

The light and High Contrast Aquatic pictures at 100% were captured in the Windows
VM. All eight pictures have zero measured clipping, overlap or outside-window
problems. The independent review opened every picture, changed baseline and diff.

**main-codex-queue-edited:** The main window retains the session list on the left,
messages at upper right and reply box below. The queued row has gone; its returned
request appears above the previous draft in the 574 by 120 reply box, separated by a
blank line. The caret is at the start of the request. The Messages heading gives the
chat name. The selected reply shows formatted text without Markdown heading marks.
The running status remains visible. The owned-chat picture has the same layout;
compared with its baseline the menus include Session, Chat and Tools, session text
mentions subscription and Attach Files has a different mnemonic.

**codex-tool-approval:** Message fills most of the dialog above Send, Decline and
Answer Later at lower right. It shows the server and tool name, the complete JSON
arguments, and “Your answer covers this call only.” The Send button has the default
blue outline in light and cyan in High Contrast. Nothing overlaps or is clipped.

**codex-tools:** The existing list and lower Details box retain their positions.
The note adds that an off tool can be signed in and an enabled tool should be
reconnected afterward; its extra lines fit fully.

Measured normal text is black on white, 21:1, or black on #F0F0F0, 18.43:1.
Light selected white text on #0078D4 is 4.53:1. High Contrast uses white on
#202020, 16.29:1, selected #202074 on #8EE3F0, 9.47:1, and cyan focus against
dark, 11.17:1. All four High Contrast pictures pass the checklist. All four
light pictures retain the existing native text-control border #ABADB3 against
white, 2.24:1 (1.97:1 against dialog gray), below the 3:1 border criterion.
Accepting these baselines records the reviewed layout, without claiming this
existing contrast defect is fixed.

## codex-tools-apps-unavailable: Connected Tools when Codex can't list apps (#729)

A 686 by 533 dialog titled "Connected Tools: Codex review". "Connected tools:" heads a list of
three rows: "project-notes: connected, configured Codex MCP server, 1 tool", "reference-search:
off for this chat, configured Codex MCP server", and the selected "Apps unavailable: Codex timed
out while listing apps. This does not mean your account has no apps. Press Refresh to try
again." The last row is longer than the list, so a horizontal scroll bar shows under it, as in
other lists with long rows. Under the list, left to right: Sign In, Reconnect, "Change Tool"
(the button that reads "Copy with Tool On" or "Off" for a real tool; neutral for this row) and
Refresh, with Close at the right. "Details:" heads a read-only box with the whole message, then
the usual paragraph about turning tools on or off in a Codex chat. Seen in light-100 and
hc-aquatic-100 at commit 730f3cb4; in High Contrast Aquatic the selected row is aqua with dark
text and everything else white on near-black.

**What looks off:** Nothing beyond the long row's scroll bar.

## codex-tools-more-apps: Connected Tools with the ChatGPT apps not connected as one row (#729)

The same 700 by 540 dialog, "Connected Tools: Codex review", in the same layout. The
"Connected tools:" list takes the top half and shows five rows: "project-notes: connected,
configured Codex MCP server, 1 tool", "reference-search: off for this chat, configured Codex MCP
server", "Project documents: off for this chat, Codex app", "Trail maps: off for this chat, Codex
app", and, selected, "More ChatGPT apps: 5,022 more aren't connected to your account. To use one,
connect it in ChatGPT's settings, under Apps, then press Refresh here." That last row is wider
than the list, so it runs to the list's right edge and a horizontal scroll bar shows under the
rows, as on the apps-unavailable screen. Under the list, left to right: Sign In, Reconnect, Change
Tool (the neutral label for an information row) and Refresh, with Close at the right. "Details:"
heads a read-only box that fills the lower half: the whole More ChatGPT apps sentence, a blank
line, then the paragraph about turning tools on or off in a Codex chat. Nothing is cut off apart
from the scrolled row, and nothing overlaps.

Measured at commit 27f691a9: light text is black on white (21:1) in the list and Details, and on
#F0F0F0 (18.43:1) for the labels; button text is black on #FDFDFD (20.65:1); the selected row is
white on #0078D4 (4.53:1). The list's border is #828790 on #F0F0F0 (3.17:1). High Contrast Aquatic
has white on #202020 (16.29:1) for all text and buttons, the selected row #202020 on aqua #8EE3F0
(11.17:1), and #A6A6A6 borders (6.69:1).

**What looks off:** The light Details box keeps the native text-box border, #ABADB3 on #F0F0F0
(1.97:1), below 3:1; this is the native-border limitation tracked in
[#532](https://github.com/TheIdeaPlace/AIChat/issues/532), not something this screen adds.

## codex-tools-read-only: Connected Tools in a Codex chat started elsewhere (#729)

The 700 by 540 "Connected Tools: Codex review" dialog for a chat started in another Codex client.
The "Connected tools:" list takes the top half with two rows: "project-notes: configured Codex MCP server"
(selected) and "everything: configured Codex MCP server".
Under the list, left to right: Sign In, Reconnect and Refresh, with Close at the right. There's no
Turn Off for This Chat (or Copy with Tool) button: a chat started elsewhere can't change its tools
here, so the button is hidden and Refresh moves up beside Reconnect (#729's acceptance test).
"Details:" heads a read-only box with the selected row, a blank line, and the read-only note: the
chat wasn't started in The Chat Place, so its tools can't be changed here and how each server is
doing isn't shown; Sign In connects your account without changing the chat's tools. Nothing is cut
off and nothing overlaps.

Measured at commit f934d4f9: list and Details text black on white (21:1), button text black on
#FDFDFD (20.65:1), the selected row white on #0078D4 (4.53:1). High Contrast Aquatic: white on
#202020 (16.29:1) for text and buttons, the selected row #263B50 on aqua #8EE3F0 (7.89:1).

**What looks off:** Nothing new; the light Details box's native border is the #532 limitation.

## codex-tools-sign-in: Connected Tools' Sign In asks before opening a page (#598, #729)

A 680 by 380 dialog titled "Sign In to project-notes", the question Sign In asks before it opens a
server's sign-in page. "Address:" heads a white read-only box, 648 by 44: one line of text over a
sideways scroll bar. The line starts with "Opens notes.example:
https://notes.example/authorize?response_type=code&client_id=probe-client&redirect_uri=http%…"
running past its right edge. The screenshot does not show the caret. "Message:" heads a second read-only box, 648 by 194: "Open in Browser opens the
address above, where you sign in to project-notes. Decline leaves it unopened." At the bottom
right: Open in Browser and Decline (the default, outlined in blue). There's no Answer Later:
nothing waits on this answer, and Escape declines.

Measured at commit 3a47d696: Address and Message text black on white (21:1). High Contrast
Aquatic: white on #202020 (16.29:1), and Decline filled aqua #8EE3F0 with #263B50 text (7.89:1).

**What looks off:** Nothing; a long address runs past the box's right edge, and the scroll bar,
Home and End reach it all.

## openai-unpriced-confirm, API credits warning (#729)

The 600 by 340 window has a 560 by 230 read-only box with two paragraphs on price and
allowance. Cancel is the default at the lower right, beside Send on API credits. Light uses
black on white (21:1). Aquatic uses white on #202020 (16.29:1). The light field border is
#ABADB3 against #F0F0F0 (1.97:1). The inactive button border is #D0D0D0 (1.35:1).
