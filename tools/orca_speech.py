"""What Orca says as you use The Chat Place (Linux), checked a key at a time.

The Windows counterpart is the sr-test skill, which listens to NVDA in a test
VM. On Linux Orca can run with no desktop at all: a virtual screen (Xvfb), an
accessibility bus and Orca's debug log, which records every string it would
speak ("SPEECH OUTPUT: '...'"). So this needs no person, no sound and no VM,
and runs in CI (#230).

    tools/orca_speech.sh                    run the steps, report, exit 1 on a failure
    tools/orca_speech.sh --record           say what each step spoke, check nothing
    tools/orca_speech.sh --json out.json    and save every step's speech
    tools/orca_speech.sh --keep DIR         and keep Orca's debug log and the app's output

Orca 46 took new objects for dead ones now and then, and said nothing about
them, which failed a different step on each run; tools/orca-customizations.py
puts that right, and the report says how often it did (#579). It also stops
Orca 46 quietly moving its focus into a dialog a key has just opened, which
left the dialog's first control unsaid now and then (#751).

``orca_speech.sh`` makes the session bus, virtual screen and accessibility bus
and then runs ``check`` here. ``check`` starts Orca with a debug log, starts
the app (``serve``) on the visual probe's made-up sessions (``tools/ui_probe.py``,
``tests/fake_env.py``: no real sessions, settings or claude), and presses each
step's keys with xdotool. A step passes when everything it expects was
spoken, in any order, before speech went quiet.

The app's own speech isn't faked, unlike the window tests': announcements go
to Orca as they would for a user, through D-Bus on Orca 49 and later.

Orca runs one copy per user, so on a PC where you use Orca, run this as
another user (the test VM has ``tcptest``). It refuses to start beside an
Orca it didn't start.

Needs: Orca, xdotool, Xvfb, at-spi2-core, dbus and a window manager
(``sudo apt install orca xdotool xvfb at-spi2-core dbus-x11 openbox``), and
``.venv`` (``linuxsetup.sh``).
"""
from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import List, Optional

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent

#: Orca's debug log line for each string it speaks: the text in quotes, then
#: the voice (50) or nothing (older), and the next line's time. The text can
#: run over several lines (a message with line breaks).
_SPOKEN = re.compile(r"SPEECH OUTPUT: '(.*?)'(?:[ \t][^\n]*)?(?:\n(?=\d\d:\d\d:\d\d)|\n?\Z)",
                     re.S)
#: Orca echoing a key you pressed: not what the app said.
_KEY_ECHO = {"tab", "escape", "return", "enter", "down", "up", "left", "right", "space",
             "left control", "right control", "left alt", "right alt", "left shift",
             "right shift", "f1", "f5", "f10", "home", "end"}
#: Quiet this long after a key, and its speech is taken as finished.
SETTLE = 1.2
#: The longest a step waits for what it expects to be said.
STEP_TIMEOUT = 15.0
#: The first step waits for the app to start, which a slow runner takes a while over.
START_TIMEOUT = 60.0
#: How long a silent step listens for anything said. A pressed button's box
#: or a moved focus is said within a second or two (SETTLE, and most steps
#: finish within 3 seconds of their key).
SILENT_WAIT = 4.0
#: Once Orca's debug log has been quiet this long, Orca has handled the events
#: the app sent it, and a key can be pressed (#754). It logs every event it
#: takes off its queue, and while idle only a line about every 1.5 seconds.
#: The app's events reach it within milliseconds.
TRIGGER_QUIET = 0.5
#: What a step's report says when Orca never went quiet before its keys.
UNSETTLED = "Orca hadn't caught up with the app's events when the keys were pressed"
#: What tools/orca-customizations.py writes in Orca's debug log as it loads,
#: and each time it puts right a live object Orca 46 took for dead (#579).
LOADED = "TCP #579: dead objects are asked again"
CORRECTED = "TCP #579: an object Orca had taken for dead answers"
#: What it writes as it loads its other correction, and each time that one
#: acts: Orca 46 had a window for the focus while handling a key, and was kept
#: from quietly moving to the control focused in it, which then went unsaid
#: (#751).
KEY_LOADED = "TCP #751: no quiet move of the focus from a window on a key"
KEY_KEPT = "TCP #751: the focus stays on the window while Orca handles a key"
#: More corrections than this in one step is warned about. Six runs of every
#: step (#605) made 16 to 27 a run, none more than 8 in a step (Backup
#: Schedule), nearly all as a dialog opened: three times that is a real change.
CORRECTIONS_CEILING = 25


@dataclass
class Step:
    name: str
    #: xdotool's names; "hold:ctrl+4" holds one for a second, repeating.
    keys: List[str]
    #: Each must be in what's spoken (case-insensitive), in any order.
    expect: List[str] = field(default_factory=list)
    #: None of these may be.
    refuse: List[str] = field(default_factory=list)
    #: Nothing may be said at all, apart from Orca echoing a key: the keys
    #: must do nothing (Alt+O where no button has that key, #729). The step
    #: listens for SILENT_WAIT seconds.
    silent: bool = False
    #: Only with Orca 49 and later, which take announcements from the app
    #: through D-Bus whatever window is active.
    expect_dbus: List[str] = field(default_factory=list)
    #: Only with Orca 50 and later, which say the window's and the list's
    #: name as the app starts; 46 says only the row it lands on.
    expect_50: List[str] = field(default_factory=list)
    #: Something to happen in the app before the keys: "question" has Claude
    #: ask one in the open chat, as a turn would; "copilot" opens a Copilot
    #: chat of the app's own that asks to run a command (``serve`` watches
    #: for them, TRIGGERS).
    trigger: str = ""
    #: Press the keys only once the trigger has finished (``serve`` writes
    #: <name>.done), not straight away, and then, as before every key, once
    #: Orca has caught up (``OrcaLog.wait_idle``), its quiet counted from
    #: then. Not for one that opens a dialog, which finishes only when the
    #: dialog closes.
    after_trigger: bool = False
    #: What NVDA must say instead (tools/nvda_speech.py), when it isn't
    #: ``expect`` plus ``expect_dbus`` (the app's own announcements, which
    #: reach NVDA through its controller client): a role in NVDA's words
    #: ("button", not Orca's "push button"), or [] for a step whose speech is
    #: GTK's and only its keys matter on Windows. Say why beside it.
    expect_nvda: Optional[List[str]] = None
    #: What NVDA mustn't say, when it isn't ``refuse``.
    refuse_nvda: Optional[List[str]] = None
    #: The keys on Windows, where its own controls take different ones: an
    #: open menu that Escape closes back to the menu bar, which takes another
    #: Escape; OK before Cancel; an editable dropdown that's one Tab stop.
    keys_nvda: Optional[List[str]] = None
    #: After the keys, the reply box must hold exactly this, read from the
    #: app (the "reply-text" trigger): typing landing there proves the focus
    #: was there, which speech alone doesn't.
    reply_is: Optional[str] = None
    #: Each must be said exactly once in the step, not twice and not never:
    #: a row read once as the focus lands on it (the session list's Alt+L,
    #: #876, where NVDA read it twice before the list control, #933).
    once: List[str] = field(default_factory=list)
    #: The issue that explains something said twice in a row in this step,
    #: under NVDA; anywhere else that fails the step (tools/nvda_speech.py).
    doubles_ok: str = ""
    #: Which screen readers run the step. A step one of them can't check is
    #: left out of its run only where that leaves the app as the next step
    #: expects (a Tab walk inside a dialog that's closed by Escape after it).
    orca: bool = True
    nvda: bool = True


#: The probe's sessions (tools/ui_probe.py build_world): "Fix the flaky upload
#: test" first, as it needs you, then "Visual probe", the app's own, whose
#: messages are the user's request and Claude's long reply.
#: The Copilot chat "copilot" opens (tools/ui_probe.py s_main_copilot's).
COPILOT_TITLE = "Copilot history preview"
#: The chat just above "Visual probe", which the "above-..." triggers take
#: out of the list and bring back (#954).
NEIGHBOUR = "Fix the flaky upload test"
#: Visual probe's row, not the window's title, which has its name too.
YOUR_ROW = "Visual probe, Claude"

STEPS = [
    Step("start", [], expect=["Fix the flaky upload test", "needs you"],
         expect_50=["The Chat Place", "Session list"]),
    Step("next session", ["Down"], expect=["Visual probe", "Chat Place session"]),
    # The reply in words, not its raw first line (#799).
    Step("open it", ["Return"], expect=["Messages in Visual probe", "What changed."],
         refuse=["# What changed"],
         expect_dbus=["Loaded Visual probe"]),
    # Message List Columns (#845): Who taken off, the row you're on read again
    # without it, then the default put back. Back on the same message after each.
    # From Shown, Shift+Tab goes Add, Available, then OK (#860: Tab in reading
    # order; GTK puts OK last).
    # It opens on Favorite, the first column (#312); Who is next.
    Step("Message List Columns", ["alt+v", "u"], expect=["Message List Columns", "Favorite"],
         refuse=["unlabeled", "unlabelled"]),
    Step("Down and Delete, Who off", ["Down", "Delete"], expect=["Who removed"]),
    # Windows puts Cancel after OK: back from Available it's Cancel, then OK.
    Step("Shift+Tab round to OK, columns", ["shift+Tab"] * 3, keys_nvda=["shift+Tab"] * 4,
         expect=["OK push button"], refuse=["Cancel push button"],
         refuse_nvda=[]),
    Step("OK, the message without who", ["Return"],
         expect=["What changed", "Message list columns saved"],
         refuse=["Claude: What changed", "Claude What changed"]),
    Step("Message List Columns, to put it back", ["alt+v", "u"],
         expect=["Message List Columns"]),
    Step("Alt+E, Reset to Default, columns", ["alt+e"], expect=["Columns reset to the default"]),
    Step("Shift+Tab round to OK, columns again", ["shift+Tab"] * 3, keys_nvda=["shift+Tab"] * 4,
         expect=["OK push button"], refuse=["Cancel push button"],
         refuse_nvda=[]),
    Step("OK, the message with who again", ["Return"],
         expect=["Claude", "What changed", "Message list columns saved"]),
    Step("previous message", ["Up"], expect=["Make the uploader flush before it signals"]),
    # Prompt suggestions (#474): the reply came with one, put in the empty
    # message box and selected. Tab there reads it. Then the box is emptied
    # and the focus put back on that message, so the steps after this one
    # start where they always have.
    Step("a suggestion, then Tab to the message box", ["Tab"], trigger="suggestion",
         after_trigger=True, expect=["Your message", "Write the script"]),
    Step("back to the message", [], trigger="suggestion-done",
         expect=["Make the uploader flush before it signals"]),
    # Retry from Here (#468, #596) on that message of yours: it opens on the
    # chosen option of What Goes Back, Tab reads What Happens, Shift+Tab goes
    # back to the option, Escape comes back. The option is checked after
    # Shift+Tab: as it opens, Orca's echo of the key can cut its reading short.
    Step("retry from here", ["ctrl+shift+z"],
         expect=["Retry Visual probe from before your message"],
         refuse=["unlabeled", "unlabelled"]),
    Step("retry, what happens", ["Tab"], expect=["What happens"]),
    Step("retry, the button", ["Tab"], expect=["Retry", "push button"]),
    Step("retry, back to the chosen option", ["shift+Tab", "shift+Tab"],
         expect=["Conversation only"]),
    Step("retry closed, back in the messages", ["Escape"],
         expect=["Messages in Visual probe"]),
    # On Windows each tab's page is a property page named as its tab, so NVDA
    # says which tab is showing as Settings opens (#939), never "panel".
    Step("settings", ["ctrl+comma"], expect=["Settings", "Announcements", "Full"],
         expect_nvda=["Settings", "Speech property page", "Announcements", "Full"],
         refuse=["unlabeled", "unlabelled"],
         refuse_nvda=["unlabeled", "unlabelled", "panel"]),
    Step("settings, tab", ["Tab"], expect=["Announce when any listed session", "check box"]),
    # A setting's access key reaches only the tab showing: Alt+K is the task
    # list's, on Claude: on Speech it does nothing, as Windows' dialog keys
    # reach only the tab showing (test_a_hidden_tabs_letter_changes_nothing).
    Step("settings, another tab's access key does nothing", ["alt+k"], expect=[],
         refuse=["task list", "Claude"]),
    # Settings is in tabs. Ctrl+Tab (or Ctrl+Page Down, or Ctrl+1 to Ctrl+7)
    # from a setting goes into the next tab's page, to its first setting, as a
    # Windows property sheet's does: NVDA says "Reading property page" and the
    # setting, with no other setting, and not the old tab, said first (#939).
    Step("settings, Reading tab", ["ctrl+Tab"],
         expect=["Reading", "Open full messages"],
         expect_nvda=["Reading property page", "Open full messages"],
         refuse=["unlabeled", "unlabelled", "Speech tab", "Speech page tab",
                 "Read the whole message"]),
    # From the tab strip, on Windows, a tab key stays on the strip, which says
    # the new tab, as Windows' does; Tab then goes into the page. On Linux it
    # goes into the page, as from a setting.
    Step("settings, the tab strip", ["shift+Tab"], expect=["Reading", "tab"]),
    Step("settings, Chats tab from the strip", ["ctrl+Tab"],
         expect=["Chats", "Show Express"], expect_nvda=["Chats", "tab"],
         refuse=["Open full messages", "Reading tab", "Reading page tab"],
         refuse_nvda=["Show Express", "Open full messages", "Reading tab"]),
    Step("settings, into Chats", ["Tab"], expect=["Express shows at most"],
         expect_nvda=["Show Express"]),
    Step("settings, recent folders", ["alt+f"], expect=["Recent folders New Session offers"]),
    Step("settings, history retention", ["alt+y"],
         expect=["History retention and kept copies"]),
    # The limit on chats kept open for Claude's checks or Remote Control
    # (#749) and how long a Remote Control chat stays online (#118) have no
    # access keys: Tab reaches them after Remote Control's check box.
    Step("settings, Claude tab", ["ctrl+Page_Down"],
         expect=["Claude", "Turn on Remote Control"],
         expect_nvda=["Claude property page", "Turn on Remote Control"],
         refuse=["Chats tab", "Chats page tab", "History retention", "copied to claude.ai"]),
    Step("settings, about Remote Control", ["Tab"],
         expect=["About Remote Control", "copied to claude.ai"],
         refuse=["unlabeled", "unlabelled"]),
    Step("settings, chats kept open at once", ["Tab"],
         expect=["Claude chats kept open at once"],
         refuse=["unlabeled", "unlabelled"]),
    Step("settings, hours online for Remote Control", ["Tab"],
         expect=["Hours a Remote Control chat stays online"],
         refuse=["unlabeled", "unlabelled"]),
    # Back to a tab already visited, from a later setting: its first setting
    # again, not the one it last had (history retention, on Chats), which a
    # notebook gives the focus to on its own (#939's review).
    Step("settings, back to Chats", ["ctrl+shift+Tab"],
         expect=["Chats", "Show Express"],
         expect_nvda=["Chats property page", "Show Express"],
         refuse=["History retention", "Hours a Remote Control"]),
    Step("settings, Claude again", ["ctrl+Tab"],
         expect=["Claude", "Turn on Remote Control"],
         expect_nvda=["Claude property page", "Turn on Remote Control"],
         refuse=["Hours a Remote Control", "Show Express"]),
    Step("settings, Codex tab", ["ctrl+7"],
         expect=["Codex", "Include Codex chats"],
         expect_nvda=["Codex property page", "Include Codex chats"]),
    Step("settings, Codex file access", ["Tab"], expect=["Start new Codex chats"]),
    Step("settings, Codex model", ["Tab"], expect=["Remember the model and effort"]),
    Step("settings, Updates tab", ["ctrl+6"],
         expect=["Updates", "Check for updates when The Chat Place starts"],
         expect_nvda=["Updates property page", "Check for updates when The Chat Place starts"],
         refuse=["Claude tab", "Claude page tab", "Hours a Remote Control",
                 "Turn on Remote Control"]),
    # Each tab has an access key, which goes to it from any tab, into its
    # page as Ctrl+Tab does; a setting's letter works on its own tab, and
    # may be another setting's on another tab (#939's decision): Alt+M is
    # Mark changed lines on Reading, Read your own messages on Speech.
    Step("settings, Reading by its letter", ["alt+r"],
         expect=["Reading", "Open full messages"],
         expect_nvda=["Reading property page", "Open full messages"],
         refuse=["Updates tab", "Check for updates"]),
    Step("settings, Mark changed lines on Reading", ["alt+m"],
         expect=["Mark changed lines with"],
         refuse=["Read your own messages"]),
    Step("settings, Speech by its letter", ["alt+s"],
         expect=["Full"], expect_nvda=["Speech property page", "Full"],
         refuse=["Mark changed lines"]),
    Step("settings closed", ["Escape"], expect=["Messages in Visual probe"]),
    # The lists' access keys from Your message land on the lists themselves,
    # on their selected rows, as Ctrl+1 and Ctrl+2 do, never on the scroll
    # panes around them (#786). Alt+Y is a guard; it was never broken.
    Step("Your message", ["ctrl+3"], expect=["Your message"]),
    Step("Alt+M from the message box, back in the messages", ["alt+m"],
         expect=["Make the uploader flush before it signals"], refuse=["scroll pane"]),
    Step("Alt+Y, Your message again", ["alt+y"], expect=["Your message"],
         refuse=["scroll pane"]),
    Step("Alt+L from the message box, the session list", ["alt+l"], expect=["Visual probe"],
         refuse=["scroll pane"], once=["Visual probe"]),
    # On the open chat's row, whatever row you'd gone to (#830): from within
    # the list, and from the message box. The arrow keys go on from that row.
    # Read once, with no other row read on the way (the list control's
    # focus_on, #876; #933 had NVDA read it twice, or the old row first).
    Step("Up, another chat's row", ["Up"], expect=["Fix the flaky upload test"]),
    Step("Alt+L in the list, the open chat's row", ["alt+l"], expect=["Visual probe"],
         refuse=["Fix the flaky upload test", "scroll pane"], once=["Visual probe"]),
    Step("Up again", ["Up"], expect=["Fix the flaky upload test"]),
    Step("Your message, from another chat's row", ["ctrl+3"], expect=["Your message"]),
    Step("Alt+L from the message box, the open chat's row", ["alt+l"], expect=["Visual probe"],
         refuse=["Fix the flaky upload test", "scroll pane"], once=["Visual probe"]),
    Step("Up from the open chat's row", ["Up"], expect=["Fix the flaky upload test"]),
    Step("Alt+L, the open chat's row once more", ["alt+l"], expect=["Visual probe"],
         refuse=["Fix the flaky upload test"], once=["Visual probe"]),
    # The window's access keys from the status bar (#795, #870): they did
    # nothing there on Windows. Orca reads the status bar's text there: the
    # last message, which is still the columns' from the steps above.
    Step("the status bar", ["ctrl+9"], expect=["Message list columns saved"],
         refuse=["Session list", "Messages in"]),
    Step("Alt+M from the status bar, the messages", ["alt+m"],
         expect=["Make the uploader flush before it signals"], refuse=["scroll pane"]),
    Step("the status bar again", ["ctrl+9"], expect=["Message list columns saved"],
         refuse=["Messages in"]),
    Step("Alt+Y from the status bar, Your message", ["alt+y"], expect=["Your message"]),
    Step("the status bar once more", ["ctrl+9"], expect=["Message list columns saved"],
         refuse=["Your message"]),
    Step("Alt+L from the status bar, the open chat's row", ["alt+l"], expect=["Visual probe"],
         refuse=["Fix the flaky upload test", "scroll pane"], once=["Visual probe"]),
    # Show tool activity changes in place, as Ctrl+T does (#812): the check
    # box isn't focused, and the arrow keys still move in the messages.
    Step("back in the messages for Alt+A", ["ctrl+2"], expect=["Messages in Visual probe"]),
    Step("Alt+A, tool activity shown", ["alt+a"], refuse=["check box"],
         expect_dbus=["Tool activity shown in Visual probe"]),
    Step("Alt+A again, hidden", ["alt+a"], refuse=["check box"],
         expect_dbus=["Tool activity hidden in Visual probe"]),
    Step("still in the messages", ["Down"], expect=["What changed."]),
    Step("and back up", ["Up"], expect=["Make the uploader flush before it signals"]),
    # Stop with nothing running says so, and the focus stays (#795).
    Step("Alt+P with nothing running", ["alt+p"], refuse=["push button"],
         expect_dbus=["Nothing is running"]),
    Step("still in the messages after Stop", ["Down"], expect=["What changed."]),
    Step("and back up again", ["Up"], expect=["Make the uploader flush before it signals"]),
    # Favorites (#312): marking says so once, without the message being read
    # again; its row says it from then on. The list of them reads its first
    # row, Enter goes to the message in its chat, and Ctrl+D takes it back.
    Step("Ctrl+D, the message is a favorite", ["ctrl+d"],
         refuse=["Make the uploader flush", "removed"],
         expect_dbus=["Message added to favorites"]),
    Step("off the favorite", ["Down"], expect=["What changed."], refuse=["Favorite"]),
    Step("on the favorite, which says so", ["Up"],
         expect=["Favorite", "Make the uploader flush before it signals"],
         once=["Make the uploader flush before it signals"]),
    Step("Favorite Messages", ["ctrl+b"],
         expect=["Favorite Messages", "Make the uploader flush before it signals",
                 "Visual probe, You"],
         refuse=["unlabeled", "unlabelled"], once=["Visual probe, You"]),
    Step("Favorite Messages, Tab to the message", ["Tab"], expect=["Message"],
         refuse=["unlabeled", "unlabelled"]),
    Step("Favorite Messages, back to the list", ["shift+Tab"], expect=["Visual probe, You"]),
    Step("Enter goes to it in its chat", ["Return"],
         expect=["Favorite", "Make the uploader flush before it signals"],
         expect_dbus=["Message 1 of 2."],
         refuse=["Favorite Messages"], once=["Make the uploader flush before it signals"]),
    # From another chat's messages: that chat's message was read on the way
    # (JAWS, favorites02).
    Step("the session list, for another chat", ["ctrl+1"], expect=["Visual probe"]),
    Step("another chat's row", ["Up"], expect=["Fix the flaky upload test"]),
    Step("another chat open", ["Return"],
         expect=["Messages in Fix the flaky upload test", "Which branch name"]),
    Step("Favorite Messages from another chat", ["ctrl+b"],
         expect=["Favorite Messages", "Visual probe, You"]),
    Step("Enter goes to its chat, not by way of the other", ["Return"],
         expect=["Messages in Visual probe", "Make the uploader flush before it signals"],
         expect_dbus=["Message 1 of 2."], refuse=["Which branch name", "Messages in Fix"],
         once=["Make the uploader flush before it signals"]),
    Step("Ctrl+D again takes it back", ["ctrl+d"], refuse=["added"],
         expect_dbus=["Message removed from favorites"]),
    Step("off it", ["Down"], expect=["What changed."]),
    Step("on it, a favorite no more", ["Up"],
         expect=["Make the uploader flush before it signals"], refuse=["Favorite"]),
    Step("Favorite Messages with none", ["ctrl+b"],
         expect=["Favorite Messages", "No favorite messages yet"],
         once=["No favorite messages yet"]),
    Step("no favorites, back in the messages", ["Escape"],
         expect=["Make the uploader flush before it signals"]),
    Step("the session list, to mark the chat", ["ctrl+1"], expect=["Visual probe"]),
    Step("Ctrl+D, the chat is a favorite", ["ctrl+d"], refuse=["Chat Place session"],
         expect_dbus=["Visual probe added to favorites"]),
    Step("off the favorite chat", ["Up"], expect=["Fix the flaky upload test"],
         refuse=["favorite"]),
    Step("on the favorite chat, which says so", ["Down"], expect=["Visual probe, favorite"],
         once=["Visual probe, favorite"]),
    Step("Ctrl+D again takes the chat back", ["ctrl+d"], refuse=["Chat Place session"],
         expect_dbus=["Visual probe removed from favorites"]),
    Step("back in the messages after favorites", ["ctrl+2"],
         expect=["Make the uploader flush before it signals"]),
    Step("F10, the menu bar", ["F10"], expect=["File", "menu"]),
    Step("menu closed, back in the messages", ["Escape"], expect=["Messages in Visual probe"]),
    Step("Alt alone, the menu bar", ["alt"], expect=["File", "menu"]),
    Step("menu closed again, back in the messages", ["Escape"],
         expect=["Messages in Visual probe"]),
    # Into a submenu and back out: Escape must still close the menu, not go
    # back to the session list (#230).
    Step("View menu", ["alt+v"], expect=["Go to Sessions"]),
    Step("Sort Sessions submenu", ["o"], expect=["radio menu item"],
         expect_nvda=["By Status", "re:(?<!not )checked"]),
    Step("back to View", ["Left"], expect=["Sort Sessions"]),
    Step("View closed, back in the messages", ["Escape"], keys_nvda=["Escape"] * 2,
         expect=["Messages in Visual probe"],
         refuse=["Session list"]),
    # View, Show Sessions, Filter Sessions (#548): it opens on the AI list, and
    # Escape changes nothing, back where you were. Space ticking a row and Tab
    # to the next list aren't heard yet with GTK's checked list (#873): their
    # steps come back with its fix.
    Step("Filter Sessions", ["ctrl+shift+v"], expect=["Filter Sessions", "AI", "Claude"],
         refuse=["unlabeled", "unlabelled"]),
    # Its Tab order all the way round (README, Filter Sessions), under NVDA
    # only until GTK's checked list is heard (#873). Each list is said with
    # its row; NVDA says that row twice, now and then (#938).
    Step("Filter, Session type", ["Tab"], expect=["Session type", "Desktop app"],
         orca=False, doubles_ok="#938"),
    Step("Filter, Status", ["Tab"], expect=["Status", "Needs you"], orca=False, doubles_ok="#938"),
    Step("Filter, New reply", ["Tab"], expect=["New reply", "With a new reply"],
         orca=False, doubles_ok="#938"),
    Step("Filter, Remote Control", ["Tab"], expect=["Remote Control", "On Remote Control"],
         orca=False, doubles_ok="#938"),
    Step("Filter, Favorites", ["Tab"], expect=["Favorites", "Favorites check box"],
         orca=False, doubles_ok="#938"),
    Step("Filter, Group", ["Tab"], expect=["Group", "Ungrouped"], orca=False, doubles_ok="#938"),
    Step("Filter, Show", ["Tab"], expect=["Show", "Current chats"], orca=False, doubles_ok="#938"),
    Step("Filter, Count", ["Tab"], expect=["Count", "Shows 4 of 4 chats"], orca=False),
    Step("Filter, Reset", ["Tab"], expect=["Reset button"], orca=False),
    Step("Filter, OK", ["Tab"], expect=["OK button"], orca=False),
    Step("Filter, Cancel", ["Tab"], expect=["Cancel button"], orca=False),
    Step("Filter, round to AI", ["Tab"], expect=["AI", "Claude"], orca=False, doubles_ok="#938"),
    Step("Filter, Shift+Tab back to Cancel", ["shift+Tab"], expect=["Cancel"], orca=False),
    Step("Filter Sessions closed, back in the messages", ["Escape"],
         expect=["Messages in Visual probe"]),
    # The three menus #575 added, each by its own letter: none is taken by a
    # control in the window, so each opens on its first item.
    Step("Session menu", ["alt+s"], expect=["Load Session"]),
    Step("Session closed, back in the messages", ["Escape"], keys_nvda=["Escape"] * 2,
         expect=["Messages in Visual probe"], refuse=["Session list"]),
    Step("Chat menu", ["alt+c"], expect=["Answer"]),
    Step("Chat closed, back in the messages", ["Escape"], keys_nvda=["Escape"] * 2,
         expect=["Messages in Visual probe"], refuse=["Session list"]),
    Step("Tools menu", ["alt+t"], expect=["Lists"]),
    Step("Tools closed, back in the messages", ["Escape"], keys_nvda=["Escape"] * 2,
         expect=["Messages in Visual probe"], refuse=["Session list"]),
    # Customize Keyboard Shortcuts (#635): the list starts on New Session;
    # Change Key starts in the Key box, a pressed key is said with what
    # Assign would do, and Escape twice changes nothing.
    Step("Customize Keyboard Shortcuts", ["alt+t", "k"],
         expect=["Customize Keyboard Shortcuts", "New Session, Ctrl+N, File menu"]),
    # Orca names the box by its visible label (GTK's labelled-by), so "Key:"
    # then the text role is what shows focus reached the box, not the title.
    Step("Change Key", ["Return"], expect=["Change Key: New Session", "Key: text"],
         expect_nvda=["Change Key: New Session", r"re:\bKey\b[\w ,]* edit\b"]),
    Step("a key pressed in Change Key", ["ctrl+shift+q"],
         expect=["Ctrl+Shift+Q", "Nobody has it"]),
    Step("Change Key closed, back in the list", ["Escape"],
         expect=["New Session, Ctrl+N, File menu"]),
    Step("Customize Keyboard Shortcuts closed, back in the messages", ["Escape"],
         expect=["Messages in Visual probe"]),
    # Tools, API Keys (#658), by its access key. It opens on Provider, which
    # says whether each provider has a key. The probe's world has no key, so
    # Test Key and Remove Key are off: Tab goes past them, through every
    # other control in turn, to Close.
    Step("API Keys", ["alt+t", "p"],
         expect=["API Keys", "Provider", "Claude (Anthropic), no key"],
         refuse=["unlabeled", "unlabelled"]),
    Step("API Keys, key status", ["Tab"], expect=["Key status", "Claude: No key"]),
    Step("API Keys, key box", ["Tab"], expect=["Claude API key"],
         refuse=["unlabeled", "unlabelled"]),
    Step("API Keys, Add Key", ["Tab"], expect=["Add Key", "push button"]),
    Step("API Keys, test result", ["Tab"], expect=["Test result"],
         # The buttons, not the words: the box's own help names Test Key.
         refuse=["Test Key push button", "Remove Key push button"]),
    Step("API Keys, overall limit", ["Tab"],
         expect=["Stop API chats once The Chat Place has spent"]),
    Step("API Keys, per-message limit", ["Tab"], expect=["Stop any one message at about"]),
    # The total, a read-only box right after the limits (#658 review).
    Step("API Keys, total", ["Tab"], expect=["Total"]),
    Step("API Keys, Save Limits", ["Tab"], expect=["Save Limits", "push button"]),
    # Release Held is off with nothing held, so Tab goes past it.
    Step("API Keys, Reset Total", ["Tab"], expect=["Reset Total", "push button"]),
    Step("API Keys, about spending", ["Tab"], expect=["About spending"],
         refuse=["Release Held push button"]),
    Step("API Keys, Billing Page", ["Tab"], expect=["Billing Page", "push button"]),
    Step("API Keys, Close", ["Tab"], expect=["Close", "push button"]),
    # Round to Provider, then verify the separate OpenAI state with no key.
    Step('API Keys, Provider', ['Tab'], expect=['Provider', 'Claude']),
    Step('API Keys, OpenAI provider', ['Down'], expect=['OpenAI']),
    Step('API Keys, OpenAI key status', ['Tab'], expect=['Key status', 'OpenAI: No key']),
    Step('API Keys, OpenAI key box', ['Tab'], expect=['OpenAI API key'], refuse=['unlabeled', 'unlabelled']),
    Step('API Keys, OpenAI Add Key', ['Tab'], expect=['Add Key', 'push button']),
    Step('API Keys, OpenAI test result', ['Tab'], expect=['Test result']),
    Step('API Keys, OpenAI overall limit', ['Tab'], expect=['Stop API chats once The Chat Place has spent', '20.00']),
    Step('API Keys, OpenAI message limit', ['Tab'], expect=['Stop any one message at about', '2.00']),
    Step('API Keys, OpenAI total', ['Tab'], expect=['Total', 'Estimated OpenAI costs']),
    Step("API Keys closed, back in the messages", ["Escape"],
         expect=["Messages in Visual probe"]),
    # Usage and Spending (Ctrl+Shift+4): Ctrl+4 first, Go to Express (off
    # here, so it says so), then Ctrl+Shift+4, which must open Usage and
    # Spending and not be taken for Ctrl+4. It opens on its list, Tab goes
    # round its buttons and back to the list, and Escape comes back.
    Step("Ctrl+4, Go to Express, which is off", ["ctrl+4"],
         expect_dbus=["Express is off"]),
    Step("Usage and Spending", ["ctrl+shift+4"], expect=["Usage and Spending", "Claude plan"],
         refuse=["unlabeled", "unlabelled", "Express is off", "Messages in Express"]),
    Step("Usage and Spending, Check Claude now", ["Tab"],
         expect=["Check Claude now", "push button"],
         expect_nvda=["Check Claude now", "button"]),
    Step("Usage and Spending, Set Starting Balance", ["Tab"],
         expect=["Set Starting Balance", "push button"],
         expect_nvda=["Set Starting Balance", "button"]),
    Step("Usage and Spending, Refresh", ["Tab"], expect=["Refresh", "push button"],
         expect_nvda=["Refresh", "button"]),
    Step("Usage and Spending, Close", ["Tab"], expect=["Close", "push button"],
         expect_nvda=["Close", "button"]),
    Step("Usage and Spending, back to the list", ["Tab"], expect=["Usage and spending"]),
    Step("Usage and Spending closed, back in the messages", ["Escape"],
         expect=["Messages in Visual probe"]),
    Step('Price unknown question', [], trigger='openai-unpriced-confirm',
         expect=['Price unknown warning', 'This spends OpenAI API credits'],
         refuse=['unlabeled', 'unlabelled']),
    # Re-focus the read-only warning: selecting it only says document selected.
    Step('Read the price unknown warning by focus', ['Tab', 'shift+Tab'],
         expect=['Price unknown warning', 'This spends OpenAI API credits']),
    Step('Price unknown Cancel button', ['Tab'], expect=['Cancel', 'push button']),
    Step('Price unknown Send button', ['Tab'], expect=['Send on API credits', 'push button']),
    Step('Price unknown back to Cancel', ['shift+Tab'], expect=['Cancel']),
    Step('Price unknown Escape cancels', ['Escape'], expect=['Messages in Visual probe']),
    Step('Price unknown asks again', [], trigger='openai-unpriced-confirm',
         expect=['Price unknown warning', 'This spends OpenAI API credits']),
    Step('Price unknown Enter cancels', ['Return'], expect=['Messages in Visual probe']),
    # "Use usage credits?" (#722), asked through the app's own _ask_overage,
    # whose answer the trigger then says: it opens on Cancel, the default;
    # Tab goes round the three buttons; Escape and Return both cancel.
    Step("Use usage credits question", [], trigger="usage-credits",
         expect=["Use usage credits?", "Turns on Fable are now charged to usage credits",
                 "Cancel", "push button"],
         refuse=["unlabeled", "unlabelled"]),
    Step("Use usage credits, Tab to Use Usage Credits", ["Tab"],
         expect=["Use Usage Credits", "push button"]),
    Step("Use usage credits, Change Model", ["Tab"], expect=["Change Model", "push button"]),
    Step("Use usage credits, back to Cancel", ["Tab"], expect=["Cancel", "push button"]),
    # The refusals tell a wrong answer on an Orca before 49 too, which says
    # the answer only from the active window, if at all.
    Step("Use usage credits, Escape cancels", ["Escape"], expect=["Messages in Visual probe"],
         expect_dbus=["Usage credits answer: cancel"],
         refuse=["answer: credits", "answer: model"]),
    Step("Use usage credits asks again", [], trigger="usage-credits",
         expect=["Use usage credits?", "Cancel", "push button"]),
    Step("Use usage credits, Return cancels", ["Return"], expect=["Messages in Visual probe"],
         expect_dbus=["Usage credits answer: cancel"],
         refuse=["answer: credits", "answer: model"]),
    Step("keyboard shortcuts", ["F1"], expect=["Keyboard Shortcuts"]),
    Step("shortcuts closed, back in the messages", ["Escape"],
         expect=["Messages in Visual probe"]),
    # Missing Muse uses the same native OK warning as missing Copilot.
    Step("Muse Code sign-in", ["alt+t", "n", "m"], trigger="muse-real-notice",
         after_trigger=True, expect=["Muse Code", "wasn't found", "muse --version"]),
    Step("Muse guidance acknowledged, back in the messages", ["Return"],
         expect=["Messages in Visual probe"]),
    Step("Muse device sign-in", [], trigger="muse-device",
         expect=["Muse Code Sign-in", "Browser address"], refuse=["unlabeled", "unlabelled"]),
    Step("Muse device code", ["Tab"], expect=["Device code", "ABCD-EFGH"]),
    Step("Muse Open Browser", ["Tab"], expect=["Open Browser", "push button"]),
    Step("Muse Cancel", ["Tab"], expect=["Cancel", "push button"]),
    Step("Muse back to Open Browser", ["shift+Tab"], expect=["Open Browser"]),
    Step("Muse device sign-in closed", ["Escape"], expect=["Messages in Visual probe"]),
    # The focus stays in the messages while they change to Muse's, so Orca
    # says the window's new title and the row, not the list's name again.
    Step("Muse Code history", [], trigger="muse-history",
         expect=["Muse Code history preview", "The upload waits for the server"]),
    # Said as an announcement, which Orca 49 and later take through D-Bus;
    # Orca 46 has nothing new to read, since the focus doesn't move.
    Step("Muse Code history outage", [], trigger="muse-outage",
         expect_dbus=["Muse Code", "history is unavailable"]),
    # Filter Sessions (#548) changes the list without a word, its OK says
    # what it shows; the list keeps its name and says it's empty, and Enter
    # in it says why (the next step, #701).
    Step("Empty Muse Code filter", [], trigger="muse-empty",
         expect=["Session list", "0 of"]),
    Step("Enter in empty Muse Code filter", ["Return"],
         expect_dbus=["No Muse Code conversations were found"], refuse=["No session selected"]),
    Step("Muse Code history restored", [], trigger="muse-restore",
         expect=["Messages in Visual probe", "What changed"]),
    # New Session with Muse Code selected: Model, Effort and Permission mode
    # list what Muse Code offers (#701). Escape closes it unchanged.
    Step("Muse New Session", [], trigger="muse-new",
         expect=["New Chat Place Session", "Muse Code"],
         refuse=["unlabeled", "unlabelled"]),
    Step("Muse New Session closed, back in the messages", ["Escape"],
         expect=["Messages in Visual probe"]),
    # New Agent Conversation with a new Muse Code chat as the second agent
    # (#701): named, with its permission profiles. Escape closes it unchanged.
    Step("Muse agent conversation", [], trigger="agent-new-muse",
         expect=["New Agent Conversation"],
         refuse=["unlabeled", "unlabelled"]),
    Step("Muse agent conversation closed, back in the messages", ["Escape"],
         expect=["Messages in Visual probe"]),
    # Continue Here from a chat started in Muse Code (#701): named, focus in
    # First message. Escape closes it and makes no copy.
    Step("Muse Continue Here", [], trigger="muse-continue",
         expect=["Continue Here: Muse Code still working"],
         refuse=["unlabeled", "unlabelled"]),
    Step("Muse Continue Here closed, back in the messages", ["Escape"],
         expect=["Messages in Visual probe"]),
    # Review the request before its decisions; Escape leaves it unanswered.
    Step("Muse asks permission", [], trigger="muse-approval",
         expect=["Permission: Muse probe chat", "Muse Code wants to run"],
         refuse=["unlabeled", "unlabelled"]),
    Step("Muse permission details", ["Tab"], expect=["Details"]),
    Step("Muse Allow Once", ["Tab"], expect=["Allow Once"]),
    Step("Muse Deny", ["Tab"], expect=["Deny"]),
    Step("Muse Not Yet", ["Tab"], expect=["Not Yet"]),
    Step("Muse permission dialog closed, back in the messages", ["Escape"],
         expect=["Messages in Visual probe"]),
    Step("Muse asks a question", [], trigger="muse-question",
         expect=["Question: Muse probe chat", "Muse Code asks"],
         refuse=["unlabeled", "unlabelled"]),
    Step("Muse question text", ["Tab"], expect=["Question"]),
    # Each is named by the short label shown before it, not by the question
    # again, which has its own box (#701).
    Step("Muse question choices", ["Tab"], expect=["Choices"],
         refuse=["Which synthetic checks?"]),
    Step("Muse typed answer", ["Tab"], expect=["Your own answer"],
         refuse=["Which synthetic checks?"], expect_nvda=["Your own answer", "edit"]),
    Step("Muse Send Answers", ["Tab"], expect=["Send Answers"]),
    Step("Muse Cancel Question", ["Tab"], expect=["Cancel Question"]),
    Step("Muse question Not Yet", ["Tab"], expect=["Not Yet"]),
    Step("Muse question closed, back in the messages", ["Escape"],
         expect=["Messages in Visual probe"]),
    # One that takes several answers: a checked list, whose rows say they can
    # be checked and that Space checked one (#701).
    Step("Muse asks a question with several answers", [], trigger="muse-question-several",
         expect=["Question: Muse probe chat", "Muse Code asks"],
         refuse=["unlabeled", "unlabelled"]),
    # The Filter dialog's list, so NVDA can say its first row twice here too (#938).
    Step("Muse checked choices", ["Tab", "Tab"], expect=["Choices", "Focused tests", "not checked"],
         doubles_ok="#938"),
    Step("Muse checked choices, Space", ["space"], expect=["checked"], refuse=["not checked"]),
    Step("Muse checked choices, the next one", ["Down"], expect=["All tests", "not checked"]),
    Step("Muse checked choices closed, back in the messages", ["Escape"],
         expect=["Messages in Visual probe"]),
    Step("Muse Chat Permissions", [], trigger="muse-permissions",
         expect=["Chat Permissions", "Allowed for this chat"],
         refuse=["unlabeled", "unlabelled"]),
    # The mode is first in Tab order, before Change and the list.
    Step("Muse Chat Permissions mode", ["shift+Tab", "shift+Tab"],
         expect=["Permission mode", "Muse Code: Ask me"]),
    Step("Muse Chat Permissions closed, back in the messages", ["Escape"],
         expect=["Messages in Visual probe"]),
    # Change Permission Mode warns before a Muse profile you don't review
    # yourself: the warning is read with No focused, and Enter (No) keeps
    # the chat's profile, said, then focus is back in the messages.
    Step("Muse warns before Auto-review", [], trigger="muse-mode-auto-review",
         expect=["AI reviewer", "without asking you", "Use Auto-review?", "No"],
         refuse=["unlabeled", "unlabelled"]),
    Step("Muse Auto-review declined, back in the messages", ["Return"],
         expect=["Messages in Visual probe"], expect_dbus=["keeps Ask me"]),
    Step("Muse warns before Unrestricted", [], trigger="muse-mode-unrestricted",
         expect=["nothing asks you", "no approval prompts", "your computer has saved",
                 "Use Unrestricted?", "No"],
         refuse=["unlabeled", "unlabelled"]),
    Step("Muse Unrestricted declined, back in the messages", ["Return"],
         expect=["Messages in Visual probe"], expect_dbus=["keeps Ask me"]),
    # Help, Sound Tutorial (#250): it opens on the first event, arrows move
    # through them by name, and Escape comes back.
    Step("sound tutorial", ["alt+h", "t"], expect=["Sound Tutorial", "Tool ran"],
         refuse=["unlabeled", "unlabelled"]),
    Step("sound tutorial, next event", ["Down"], expect=["File changed"]),
    Step("sound tutorial closed, back in the messages", ["Escape"],
         expect=["Messages in Visual probe"]),
    # Answer (#415): it opens on the Question box, and Tab goes to the first
    # question's choices, not past them to its answer box (#428).
    Step("Claude asks a question", [], trigger="question", expect=["needs you"]),
    # Orca reads the Question box's first line as it lands there.
    Step("answer it", ["ctrl+shift+a"], expect=["Question", "Here's the draft"]),
    # Send Answers with nothing chosen asks for a choice, and OK goes back to
    # the question's line in the Question box, not to an option, which
    # Windows would choose as it got the focus (#946). On Linux too: no
    # option starts chosen there either (#429), so nothing is sent.
    # The warning is a real message box for these steps (the probe's stand-in
    # answers at once), and the stand-in again from the next.
    Step("Send Answers with nothing chosen", ["alt+s"], trigger="real-boxes", after_trigger=True,
         expect=["Choose an answer for: How should it read?"]),
    Step("OK goes back to the question, nothing chosen", ["Return"],
         expect=["Question", "How should it read?"], refuse=["radio button", "Keep it as is"]),
    # On Linux the first choice is still not chosen as Tab lands on it (#429);
    # Windows chooses a radio button as it gets the focus.
    Step("Tab to the choices", ["Tab"], trigger="stand-in-boxes", after_trigger=True,
         expect=["Keep it as is", "not selected"], expect_nvda=["Keep it as is"],
         refuse=["your own answer"]),
    # Up and Down move through the choices and wrap at the ends, as on
    # Windows, never to the hidden radio button that holds "none chosen" on
    # Linux (#429): Up from the first goes to Other, Down from Other back to
    # the first. Orca only, so Windows stays on the first.
    Step("Up from the first choice, none chosen", ["Up"], expect=["Other"],
         refuse=["not answered"], nvda=False),
    Step("Down back to the first choice", ["Down"], expect=["Keep it as is"],
         refuse=["not answered"], nvda=False),
    # The own answer is a multi-line box now (Enter starts a new line): Tab
    # still reaches it, and leaves it for the Preview box.
    Step("Tab to its own answer", ["Tab"], expect=["your own answer"]),
    Step("Tab out of the answer box", ["Tab"], expect=["Preview", "The Chat Place now runs on Linux"]),
    # Escape from inside it still answers later.
    Step("Shift+Tab back to its own answer", ["shift+Tab"], expect=["your own answer"]),
    Step("answer later, back in the messages", ["Escape"], expect=["Messages in Visual probe"]),
    # Back to it, to answer in your own words over two lines (#591):
    # Enter starts a new line and the dialog stays open (Up reads the first
    # line back); Ctrl+Enter sends.
    Step("answer it again", ["ctrl+shift+a"], expect=["Question", "Here's the draft"]),
    Step("Tab twice to its own answer", ["Tab", "Tab"], expect=["your own answer"]),
    Step("type a word", ["z", "e", "b", "r", "a"]),
    Step("Enter starts a new line", ["Return"],
         refuse=["Messages in Visual probe", "Answer sent"]),
    Step("Up reads the first line: still in the box", ["Up"], expect=["zebra"],
         refuse=["Messages in Visual probe"]),
    # Back in the messages. Whether Claude is working again or still needs
    # you (#596) is the list's description now (#870), which Orca doesn't
    # say as focus lands on a row: tests/test_ui_hidden.py checks what the
    # description is, through ATK and for the Answer dialog.
    Step("Ctrl+Enter sends the answer", ["ctrl+Return"], expect=["Messages in Visual probe"],
         refuse=["needs you"], expect_dbus=["Answer sent"]),
    # A question of check boxes may be sent with none checked (#943): once
    # you've been to them, Send Answers closes the dialog.
    Step("Claude asks which checks", [], trigger="question-checks", expect=["needs you"]),
    # The Question box is read from its first line: what Claude wrote.
    Step("answer the check boxes", ["ctrl+shift+a"], expect=["Question", "Before the release"]),
    # Orca hears the group's label for the first check box, not "Lint" (#945).
    Step("Tab to the first check box", ["Tab"], expect=["check box"],
         expect_nvda=["Lint", "check box"]),
    Step("Send Answers with none checked", ["alt+s"], expect=["Messages in Visual probe"],
         refuse=["Choose an answer", "Nothing is checked"], expect_dbus=["Answer sent"]),
    # Sent before you've been to the check boxes, it asks first: one Enter in
    # the Question box used to answer them unread. OK goes back to the
    # question, and Send Answers again sends it.
    Step("Claude asks which checks again", [], trigger="question-checks", expect=["needs you"]),
    Step("answer the check boxes again", ["ctrl+shift+a"], expect=["Question", "Before the release"]),
    Step("Send Answers before the check boxes", ["alt+s"], trigger="real-boxes",
         after_trigger=True, expect=["Nothing is checked for: Which checks should run first?"],
         refuse=["Messages in Visual probe"]),
    Step("OK goes back to the check boxes' question", ["Return"],
         expect=["Question", "Which checks should run first?"], refuse=["check box"]),
    Step("Send Answers again with none checked", ["alt+s"], trigger="stand-in-boxes",
         after_trigger=True, expect=["Messages in Visual probe"],
         refuse=["Nothing is checked"], expect_dbus=["Answer sent"]),
    # Claude's plan: Answer opens on the Plan box, and Enter there presses
    # Keep Planning, the default button, even after a round of the buttons
    # (Shift+Tab to Answer Later and back), as in Windows' own dialogs
    # (bld12's acceptance test).
    Step("Claude has a plan", [], trigger="plan", expect=["needs you"]),
    Step("answer the plan", ["ctrl+shift+a"], expect=["Claude's plan", "Add a note for Linux"]),
    Step("Shift+Tab to Answer Later", ["shift+Tab"], expect=["Answer Later", "push button"]),
    Step("Tab back to the plan", ["Tab"], expect=["Plan", "Add a note for Linux"]),
    Step("Enter in the plan keeps planning", ["Return"],
         expect=["Messages in Visual probe"], refuse=["Plan approved"],
         expect_dbus=["Claude will keep planning"]),
    # A connected tool asks for input (#468): Answer opens on its message,
    # and Tab goes to the form's first box.
    Step("a connected tool asks", [], trigger="elicitation", expect=["needs you"]),
    Step("answer the tool", ["ctrl+shift+a"], expect=["Message", "Where would you like to go"]),
    # Enter in the read-only box sends nothing, and says so.
    Step("Enter in the message says where to go", ["Return"],
         expect_dbus=["Tab to the form, or to Send"]),
    Step("Tab to the form", ["Tab"], expect=["City", "required"]),
    # What a form's check box and list are called has to reach Orca (#468).
    Step("Tab to a check box", ["Tab"], expect=["Bringing pets", "check box"]),
    Step("Tab to a list", ["Tab"], expect=["Budget"]),
    # Each field has an access key of its own (#468).
    Step("Alt+C goes back to City", ["alt+c"], expect=["City"]),
    # A check box's key moves to it and doesn't tick it (#468).
    Step("Alt+B goes to the check box, leaving it unticked", ["alt+b"],
         expect=["Bringing pets", "not checked"]),
    # Not answered, so it still needs you (#596).
    Step("tool answered later, back in the messages", ["Escape"],
         expect=["Messages in Visual probe"], refuse=["working"]),
    # Tools, Connected Tools (#468).
    # Its first row once, as it opens (#861).
    Step("Connected Tools", ["alt+t", "c"], expect=["Connected tools"],
         refuse=["unlabeled", "unlabelled", "Details"],
         once=["claude.ai Microsoft Learn: connected"]),
    # Sign In, Reconnect, Turn Off for This Chat, then this one (#626).
    Step("Connected Tools, Turn Off for New Chats", ["Tab", "Tab", "Tab", "Tab"],
         expect=["Turn Off for New Chats"]),
    Step("Connected Tools closed, back in the messages", ["Escape"],
         expect=["Messages in Visual probe"]),
    # Ask Aside (#468): it opens on the question box; Escape closes it. From
    # the Chat menu, not Ctrl+Shift+Y: that key's Y could land in the question
    # box once the dialog had focus, so Orca said "Y" instead of the box's
    # name (a race lost every run once #658's steps ran first).
    Step("Ask Aside", ["alt+c", "i"], expect=["Ask Aside about Visual probe", "Your question"]),
    Step("Ask Aside closed, back in the messages", ["Escape"],
         expect=["Messages in Visual probe"]),
    # Chat, Chat Settings (#596), by its access key: the submenu opens on
    # Change Model. On GTK one Escape closes it and the Chat menu together.
    # NVDA names the submenu only when Windows' focus event for the Chat
    # Settings item reaches it before the submenu's: one pass in three on CI
    # it said just "Change Model" (#936). The native menu is the same either
    # way, so under NVDA the submenu's first item is what proves it opened.
    Step("Chat, Chat Settings", ["alt+c", "n"], expect=["Chat Settings", "Change Model"],
         expect_nvda=["Change Model"]),
    Step("Chat Settings closed, back in the messages", ["Escape"], keys_nvda=["Escape"] * 3,
         expect=["Messages in Visual probe"], refuse=["Session list"]),
    # Change Permission Mode for a Codex chat (#596, decision 17): Plan is its
    # last choice. It starts on the chat's own mode, marked "(now)"; in Plan,
    # on Plan, and Up reaches the file access rows. Before the Chat Options
    # steps, not between them: Claude's Chat Options loads its folder's
    # agents in the background, and right after these its first Tab came
    # before that, so focus went back to Run as agent (#609's CI).
    Step("Codex Change Permission Mode", [], trigger="codex-change-mode",
         expect=["automatic approval review", "(now)"]),
    Step("Codex Plan choice", ["Down"], expect=["Plan: discuss and produce a plan first"]),
    Step("Close Codex Change Permission Mode", ["Escape"], expect=["Messages in Visual probe"]),
    Step("Codex Change Permission Mode in Plan", [], trigger="codex-change-mode-plan",
         expect=["Plan: discuss and produce a plan first", "(now)"]),
    Step("Codex file access from Plan", ["Up"],
         expect=["Can edit files in this folder", "(file access now)"]),
    Step("Close Codex Change Permission Mode in Plan", ["Escape"], expect=["Messages in Visual probe"]),
    # Chat Options (#468), opened by the trigger: opened from the menu, the
    # menu's closing put Orca's reading a Tab behind on GTK. It opens on Run
    # as agent, and Tab goes through every control in turn, the agent's
    # description box (#664) next. The
    # list has no folders yet, so its one row says so. Add Folder's picker
    # comes back to Add Folder, as there's no folder to go to in the list.
    Step("Codex Chat Options", [], trigger="codex-chat-options",
         expect=["Chat Options: Codex review", "Instructions for this chat"]),
    # Its hint is its description: JAWS and NVDA read it after the name, and
    # Orca, as for a native GTK list, reads the name and the row only (bld13).
    Step("Codex more folders", ["Tab"], expect=["More folders"], refuse=["Delete removes one"],
         refuse_nvda=[]),
    Step("Codex add folder", ["Tab"], expect=["Add Folder"]),
    Step("Close Codex Chat Options", ["Escape"]),
    Step("Chat Options", [], trigger="chat-options", expect=["Chat Options: Visual probe", "Run as agent"],
         refuse=["unlabeled", "unlabelled"]),
    Step("Chat Options, agent description", ["Tab"], expect=["Agent description"]),
    Step("Chat Options, output style", ["Tab"], expect=["Output style"]),
    Step("Chat Options, instructions", ["Tab"], expect=["Instructions for this chat"]),
    Step("Chat Options, more folders", ["Tab"], expect=["No more folders"]),
    Step("Chat Options, Add Folder", ["Tab"], expect=["Add Folder"]),
    Step("Add Folder's picker", ["space"], expect=["Choose an additional folder for this chat"]),
    Step("picker closed, back on Add Folder", ["Escape"], expect=["Add Folder"]),
    Step("Chat Options closed, back in the messages", ["Escape"],
         expect=["Messages in Visual probe"]),
    # Mute All Sounds (#250), said whatever the announcements level, and Tools, Sounds, by the
    # trigger: Tab through every control, then Escape back out.
    Step("Mute All Sounds", ["ctrl+shift+x"], expect=["Sounds muted"]),
    Step("Mute All Sounds again", ["ctrl+shift+x"], expect=["Sounds not muted"]),
    Step("Sounds", [], trigger="sounds", expect=["Sounds", "Play sounds"],
         refuse=["unlabeled", "unlabelled"]),
    Step("Sounds, Windows notification sound", ["Tab"],
         expect=["Disable Windows sound for The Chat Place's notifications", "check box"],
         orca=False),
    Step("Sounds, volume", ["Tab"], expect=["Volume"]),
    Step("Sounds, scheme", ["Tab"], expect=["Sound scheme"]),
    Step("Sounds, tool sounds", ["Tab"], expect=["Tool sounds play for"]),
    Step("Sounds, other sounds", ["Tab"], expect=["Other sounds play for"]),
    Step("Sounds, Scheme Actions", ["Tab"], expect=["Scheme Actions"]),
    Step("Sounds, Browse Gallery", ["Tab"], expect=["Browse Gallery"]),
    Step("Sounds, Sound Tutorial", ["Tab"], expect=["Sound Tutorial"]),
    Step("Sounds, events", ["Tab"], expect=["Tool ran: Tick"]),
    Step("Sounds, next event", ["Down"], expect=["File changed: Write"]),
    Step("Sounds, its sound", ["Tab"], expect=["Sound"]),
    Step("Sounds, Preview", ["Tab"], expect=["Preview"]),
    Step("Sounds, Choose File", ["Tab"], expect=["Choose File"]),
    # Sound schemes: the Scheme Actions menu, and the gallery opened and closed (#250).
    # GTK opens the menu with no item highlighted, so Orca says only that it's a menu.
    Step("Sounds, Scheme Actions menu", ["alt+a"], expect=["menu"]),
    Step("Scheme Actions menu closed, focus where it was", ["Escape"], expect=["Choose File"]),
    # Its first scheme once: NVDA read it twice in 12 of 25 tries of 0.6.9's bld06.
    Step("Sound Scheme Gallery", ["alt+b"], expect=["Sound Scheme Gallery"],
         refuse=["unlabeled", "unlabelled"], once=["Rain at Night, by"]),
    Step("Gallery closed, back on Browse Gallery", ["Escape"], expect=["Browse Gallery"]),
    # The Sound Tutorial from Sounds (#596), and back on its button.
    Step("Sound Tutorial from Sounds", ["alt+u"], expect=["Sound Tutorial", "Tool ran"],
         refuse=["unlabeled", "unlabelled"]),
    Step("Tutorial closed, back on Sound Tutorial", ["Escape"], expect=["Sound Tutorial"]),
    # Back on the message that had focus: Orca reads the window and that message.
    Step("Sounds closed, back in the messages", ["Escape"],
         expect=["Visual probe — The Chat Place"]),
    # Back Up Now (#433, #435): the folder question, and Escape back out.
    Step("Back Up Now", ["alt+f", "b", "n"], expect=["Back up to which folder"]),
    Step("folder question closed, back in the messages", ["Escape"],
         expect=["Messages in Visual probe"]),
    # Backup Schedule (#437) and Restore from Backup (#436), in File, Backup,
    # and Export Chats (#461), each by its access key (#575).
    # Lands on the schedule's choice box, which Orca reads with or without
    # its name depending on timing (#454): until that's fixed, only that the
    # menu reached Backup Schedule is checked.
    Step("Backup Schedule", ["alt+f", "b", "s"],
         expect=["Backup Schedule"]),
    Step("Backup Schedule closed, back in the messages", ["Escape"],
         expect=["Messages in Visual probe"]),
    # GTK's file picker is announced by its file list, not its title, and
    # its access key chooses the item without Orca reading it (#575), so
    # the Backup submenu it came from is what's checked.
    Step("Restore from Backup", ["alt+f", "b", "r"], expect_nvda=["Restore which backup?"],
         expect=["Backup menu", "Files"]),
    Step("restore's file question closed, back in the messages", ["Escape"],
         expect=["Messages in Visual probe"]),
    # Lands on the chat list, none chosen: its first row starts "Skip".
    Step("Export Chats", ["alt+f", "h"],
         expect=["Export Chats", "Skip"]),
    # The box above it, by its own name only. JAWS said the dialog's title
    # first in the test VM (#1010), but not on a GitHub runner, with this box
    # or a plain one.
    Step("Shift+Tab, the box at the top", ["shift+Tab"],
         expect=["About this export", "in the session list"], refuse=["Export Chats"]),
    Step("Tab, back to the chats", ["Tab"], expect=["Skip"]),
    Step("Space chooses the chat", ["space"], expect=["Export", "1 of"]),
    Step("Select None from the list", ["alt+n"], expect=["0 of"],
         expect_nvda=["Skip", "0 of"]),
    Step("Export Chats closed, back in the messages", ["Escape"],
         expect=["Messages in Visual probe"]),
    # Chat, Stop Background Task (#468, #596), opened by the trigger once the
    # open chat's turn has background work, which only the trigger can make.
    Step("Stop Background Task", [], trigger="background",
         expect=["Stop Background Task", "Windows build, running"], doubles_ok="#938"),
    Step("the next task", ["Down"], expect=["Watch CI"]),
    Step("Stop Background Task closed, back in the messages", ["Escape"],
         expect=["Messages in Visual probe"]),
    # The page's plain text here: serve has no web view. Built off the window's thread.
    Step("Read Full Chat", ["alt+v", "w"], expect=["Full chat: Visual probe"]),
    Step("full chat closed, back in the messages", ["Escape"],
         expect=["Messages in Visual probe"]),
    # Subagents (#468): "Fix the flaky upload test" has two, a code-reviewer
    # that finished and an Explore at work. Tools, Subagents opens Lists on
    # them, newest first; Enter reads one's conversation, and Escape goes
    # back a step at a time.
    # Sorted by title, so where it is doesn't depend on which sessions the
    # steps before left needing you. (Ctrl+F in a GTK list is the list's own
    # type-ahead search, not Find.) "A session whose title goes on…" is first.
    Step("back to the session list", ["ctrl+1"], expect=["Session list"]),
    # F5 says the list's counts (announce.session_counts). NVDA only: Orca 46
    # has the announcement only from the active window, if at all, and the
    # sort that follows puts the list in the same order either way.
    Step("F5, the counts", ["F5"], expect=[r"re:4 sessions: \d+ needs? you, \d+ working"],
         orca=False),
    Step("sort by title", ["alt+v", "o", "t"], expect=["Sessions sorted by title"]),
    Step("the session with subagents", ["Home", "Down"], expect=["Fix the flaky upload test"]),
    Step("open the session with subagents", ["Return"],
         expect=["Messages in Fix the flaky upload test"]),
    Step("Tools, Subagents", ["alt+t", "g"], expect=["Subagents (2)", "Explore", "Running"]),
    Step("a subagent's conversation", ["Down", "Return"],
         expect=["Subagent code-reviewer", "The retry waits too little"]),
    # Ctrl+T writes every row and selects yours once (#828).
    Step("Ctrl+T in the conversation", ["ctrl+t"], expect=["Showing tool activity"]),
    Step("Ctrl+T again", ["ctrl+t"], expect=["Hiding tool activity"]),
    Step("conversation closed, back in Lists", ["Escape"],
         expect=["code-reviewer: Review the retry change"]),
    # The next kind and back, from the list: each lands on its list, with no
    # stop on the kind's Filter box on the way, as Settings' tabs once had on
    # Windows (#939).
    Step("Lists, the next kind", ["ctrl+Tab"], expect=["Auto Approvals"],
         refuse=["Filter auto approvals", "Filter subagents"]),
    Step("Lists, back to Subagents", ["ctrl+shift+Tab"],
         expect=["Subagents", "code-reviewer: Review the retry change"],
         refuse=["Filter subagents", "Filter auto approvals"]),
    # Orca says the window and the message you were on, not the list's name.
    Step("Lists closed, back in the messages", ["Escape"],
         expect=["Fix the flaky upload test", "Which branch name should the release use"]),
    # Local file links (#253): native buttons supply their roles/states;
    # no extra announcement should repeat them. Never activate a file here.
    Step('Local file links', [], trigger='local-file-links',
         expect=['Lists: Local files', 'notes.txt', 'file'],
         refuse=['unlabeled', 'unlabelled']),
    Step('Local file details', ['Tab'], expect=['notes.txt']),
    Step('Local file Open', ['Tab'], expect=['Open', 'push button']),
    Step('Local file containing folder', ['Tab'], expect=['Open containing folder']),
    Step('Local file Copy', ['Tab'], expect=['Copy', 'push button']),
    Step('Local file links closed', ['Escape'], expect=['Fix the flaky upload test']),
    Step('Codex command and skill picker', [], trigger='codex-commands',
         expect=['Insert Command or Skill'], refuse=['unlabeled', 'unlabelled']),
    Step('Codex commands, into the list', ['Tab'], expect=['Codex']),
    Step('Codex commands closed', ['Escape'], expect=['Fix the flaky upload test']),
    Step('Codex temporary side question', [], trigger='codex-aside',
         expect=['Ask Aside about Visual probe', 'Your question'],
         doubles_ok="the probe asks two questions to set it up"),
    # The probe's second question is still being answered: the first Escape
    # stops it and stays, as the guide says, and the next closes the dialog.
    Step('Codex side question stopped', ['Escape'], expect_dbus=['Stopped asking']),
    Step('Codex side question closed', ['Escape'], expect=['Fix the flaky upload test']),
    # Connected Tools in a Codex chat started here (#596): Delete in the list
    # makes no copy of the chat, and says which button does.
    Step("Codex Connected Tools", [], trigger="codex-tools",
         expect=["Connected Tools: Codex review"], refuse=["unlabeled", "unlabelled"],
         once=["project-notes"]),
    Step("Delete says which button makes a copy", ["Delete"],
         expect=["a tool changes only in a new copy", "Copy with Tool Off"],
         refuse=["Make a new copy of this chat"]),
    Step("message closed, back on the tool", ["Return"], once=["project-notes"]),
    Step("Codex Connected Tools closed", ["Escape"], expect=["Fix the flaky upload test"]),
    # Sign In asks first, titled for what it is, on the address's line; Escape
    # declines, a box says so, and focus goes back to Sign In, not Refresh
    # (#729's acceptance test). A chat started elsewhere: no Turn Off button.
    Step("Codex Connected Tools, chat started elsewhere", [], trigger="codex-tools-sign-in",
         expect=["Connected Tools: Codex review", "notes"], refuse=["unlabeled", "unlabelled"]),
    Step("Sign In asks before opening the page", ["alt+s"],
         expect=["Sign In to notes", "Opens notes.example"]),
    Step("Escape declines, and says so", ["Escape"], expect=["Sign-in page was not opened"]),
    Step("back on Sign In", ["Return"], expect=["Sign In"], refuse=["Refresh"]),
    Step("Tab to Reconnect", ["Tab"], expect=["Reconnect"]),
    Step("then Refresh, with no Turn Off button between", ["Tab"], expect=["Refresh"],
         refuse=["Turn Off for This Chat"]),
    # Alt+O, Turn Off for This Chat's key elsewhere, does nothing here: the
    # hidden button was still pressed by it on Windows, seen under NVDA in
    # the test VM, so it's disabled and has no access key there (#729).
    Step("Alt+O does nothing, with no Turn Off button", ["alt+o"], silent=True),
    Step("Codex Connected Tools closed again", ["Escape"], expect=["Fix the flaky upload test"]),
    # In a Codex chat started elsewhere, Delete says tools can't be turned off,
    # and focus goes back to the list, not to Turn Off for This Chat (bld12's
    # acceptance test).
    Step("Codex Connected Tools, a chat from elsewhere", [], trigger="codex-tools-elsewhere",
         expect=["Connected Tools: Codex review", "project-notes"],
         refuse=["unlabeled", "unlabelled"]),
    Step("Delete says only chats started here", ["Delete"],
         expect=["This chat wasn't started in The Chat Place", "tools can't be turned"]),
    Step("message closed, back on the tool, not the button", ["Return"],
         expect=["project-notes"], refuse=["Turn Off for This Chat"]),
    Step("Connected Tools from elsewhere closed", ["Escape"], expect=["Fix the flaky upload test"]),
    # With none set up (#746) it opens on the line saying why, after the
    # session tools, and Details says it again, as it does any row's text, then
    # how to add one. Orca reads the line the cursor is on, so that's further
    # down: past the rest of the text, which wraps, and a blank line.
    Step("Codex Connected Tools, none set up", [], trigger="codex-tools-empty",
         expect=["Connected Tools: Codex review", "Codex has no connected tools set up yet"],
         refuse=["unlabeled", "unlabelled"]),
    Step("Details starts with the row's text", ["alt+d"],
         expect=["Details", "Codex has no connected tools set up yet"],
         refuse=["unlabeled", "unlabelled"]),
    Step("Down in Details to how to add one", ["Down", "Down", "Down", "Down"],
         expect=["Codex's connected tools come from", "codex mcp add"]),
    Step("Connected Tools with none closed", ["Escape"], expect=["Fix the flaky upload test"]),
    # Find in All Sessions' results, the first list on the one list control
    # (#876): named Results, its label (what was searched is its
    # description), on arriving and again on coming back by Shift+Tab.
    Step("Find in All Sessions' results", [], trigger="find-all",
         expect=["Find in All Sessions", "Results"], refuse=["unlabeled", "unlabelled"]),
    Step("Find results, Tab to Searched", ["Tab"], expect=["Searched"]),
    Step("Find results, Shift+Tab back to the list", ["shift+Tab"], expect=["Results"],
         refuse=["unlabeled", "unlabelled"]),
    Step("Find results closed", ["Escape"], expect=["Fix the flaky upload test"]),
    # A connected tool asking before it runs (#536): Escape leaves it waiting.
    Step("Codex tool-call approval", [], trigger="codex-tool-approval",
         expect=["Message", "Allow project-notes"], refuse=["unlabeled", "unlabelled"]),
    Step("Codex tool-call approval, Send", ["Tab"], expect=["Send"]),
    Step("Codex tool-call approval, Decline", ["Tab"], expect=["Decline"]),
    Step("Codex tool-call approval, Answer Later", ["Tab"], expect=["Answer Later"]),
    Step("Codex tool-call approval closed", ["Escape"], expect=["Fix the flaky upload test"]),
    # A GTK message box is read as "alert Warning" and its text, not its title
    # (CI on #634), so the question is checked, and No, the default, focused.
    Step("Codex permanent deletion confirmation", [], trigger="codex-delete",
         expect=["permanently?", "subagent chats", "No push button"],
         refuse=["unlabeled", "unlabelled"]),
    # Windows' Yes/No box has no Cancel, so Escape does nothing there, as in
    # every Windows app; Return takes the default, No.
    Step("Cancel Codex deletion", ["Escape"], expect=["Fix the flaky upload test"],
         keys_nvda=["Return"]),
    # New Session's Start from (#561), on a made-up repository whose remote
    # has a main branch, with A new worktree chosen and a new branch typed.
    Step("New Session, a new branch in a new worktree", [], trigger="start-from",
         expect=["Branch", "fix/orca"]),
    # GTK gives an editable dropdown two Tab stops, its text and its button,
    # so Start from is two Tabs on from Branch's text (CI on #562).
    Step("Start from", ["Tab", "Tab"], expect=["Start from", "origin/main, fetched first"],
         keys_nvda=["Tab"]),
    Step("Start from, the current branch", ["Down"], expect=["work, what the folder has"]),
    # Start begins work, so Enter in About permissions doesn't press it: it
    # says where to go, and New Session stays open (Kelly, on #785).
    Step("About permissions", ["alt+p"], expect=["About permissions"]),
    Step("Enter there says where to go", ["Return"],
         expect_dbus=["Tab to First message, or on to Start"], refuse=["Sent to"]),
    Step("Model choice", ["alt+d"], expect=["Model"]),
    Step("About models button", ["Tab"], expect=["About models", "push button"]),
    Step("About models opens", ["space"], expect=["About models", "Models"],
         refuse=["unlabeled", "unlabelled"]),
    Step("Next model", ["Down"], expect=["Opus"]),
    Step("Model details", ["Tab"], expect=["Model details", "Opus"]),
    Step("Read the model's identifier", ["ctrl+Home", "Down"], expect=["Identifier: opus"]),
    Step("Model list status", ["Tab"], expect=["List status", "Claude Code"]),
    Step("Use model button", ["Tab"], expect=["Use selected model", "push button"]),
    Step("Refresh model list button", ["Tab"], expect=["Refresh model list", "push button"]),
    Step("Refresh asks Claude Code again", ["space"], expect_dbus=["Reading the model list again"]),
    Step("Close models", ["Escape"], expect=["About models", "push button"]),
    Step("New Session closed", ["Escape"], expect=["Fix the flaky upload test"]),
    # A branch checked out in another worktree is listed, saying so (#587).
    Step("New Session, a branch in use in another worktree", [], trigger="branch-in-use",
         expect=["Branch", "main (in use in another worktree)"]),
    # A branch only the remote has is listed before those in use (#622).
    Step("Branch, a branch only on the remote", ["Up", "Up"],
         expect=["release/next (on origin)"]),
    Step("New Session closed again", ["Escape"], expect=["Fix the flaky upload test"]),
    # Codex, with Remember the model and effort on (#996): the last choice is
    # there while Codex's list loads, and stays, by its own name, once it's in.
    Step("New Session, a remembered Codex model", [], trigger="codex-remembered",
         expect=["New Chat Place Session"]),
    Step("The remembered model", ["alt+d"], expect=["Model", "gpt-5.5 (remembered)"]),
    Step("The remembered effort", ["Tab", "Tab"], expect=["Effort", "High"]),
    Step("Codex's list comes in", [], trigger="codex-models-in", after_trigger=True,
         expect=["Codex model choices are available"], refuse=["no longer offered"]),
    # The list refilled Effort, which on Linux took the focus from it.
    Step("Shift+Tab from Effort, where you still are", ["shift+Tab"], expect=["About models"]),
    Step("The model by its own name", ["alt+d"], expect=["Model", "GPT-5.5"],
         refuse=["remembered"]),
    Step("The effort is kept", ["Tab", "Tab"], expect=["Effort", "High"]),
    Step("New Session for Codex closed", ["Escape"], expect=["Fix the flaky upload test"]),
    # Check Codex now (#972), on a stand-in for Codex that answers after a moment.
    Step("Usage and Spending with Codex", [], trigger="codex-plan-check",
         expect=["Usage and Spending", "Claude plan"]),
    Step("Check Codex now", ["Tab", "Tab"], expect=["Check Codex now", "push button"]),
    Step("Check Codex now, pressed", ["space"],
         expect=["Running Check Codex now", "Codex usage report updated"]),
    Step("Usage and Spending with Codex closed", ["Escape"], expect=["Fix the flaky upload test"]),
    # Express (#737), turned on as View, Express does: the session list's
    # first row. Enter opens it on its first chat, Down reads the next, View,
    # Sort Express sorts it by folder (a radio submenu), R opens a reply box
    # named for that chat, Escape closes it, and Escape again goes back to
    # the Express row. Then it's off again.
    Step("Express on, back to the session list", ["ctrl+1"], trigger="express-on",
         after_trigger=True, expect=["Session list"]),
    Step("Home, the Express row", ["Home"], expect=["Express", "chats"]),
    Step("Enter opens Express", ["Return"], expect=["Messages in Express"],
         refuse=["No session loaded"]),
    Step("Down, the next chat", ["Down"], expect=["active"]),
    # Tab reaches the one-line note in the reply box's place, and comes back.
    Step("Tab, the note on replying", ["Tab"], expect=["About replying", "Press R"],
         refuse=["unlabeled", "unlabelled"]),
    Step("Shift+Tab, back to the chat", ["shift+Tab"], expect=["active"]),
    Step("View, Sort Express", ["alt+v", "p"], expect=["Same as the Session List"],
         refuse=["unlabeled", "unlabelled"]),
    # End did nothing in Windows' menu under NVDA (CI on #936); Up from the
    # first item wraps to the last, as in any Windows menu.
    Step("By Folder, the last order", ["End"], expect=["By Folder"], keys_nvda=["Up"]),
    Step("choosing it sorts Express", ["Return"], expect_dbus=["Express sorted by folder"]),
    Step("R, the reply box for that chat", ["r"], expect=["Reply to", "Ctrl+Enter sends"],
         refuse=["unlabeled", "unlabelled"]),
    # Enter starts a new line, as in the reply box: Up is back on the first.
    Step("Enter in it starts a new line", ["z", "e", "b", "r", "a", "Return", "o", "x", "Up"],
         expect=["zebra"], refuse=["Type a message first", "Messages in Express", "working"]),
    Step("reply box closed, back in Express", ["Escape"], expect=["Express"]),
    # R on a desktop app chat (first by folder): why it can't be replied to,
    # Cancel focused, and Escape closes it (bld02).
    Step("Home, the desktop app chat", ["Home"], expect=["Fix the flaky upload test"]),
    Step("R, can't be replied to here", ["r"], expect=["Cancel"],
         refuse=["unlabeled", "unlabelled"]),
    Step("Escape closes it, back in Express", ["Escape"], expect=["Express"]),
    # Express Columns, opened in Express, then from the session list, where
    # it's the session list's own (#820): each way out goes back to where it
    # was opened (#802). The messages' name is what says it went to Express
    # instead.
    Step("Express Columns, from Express", ["alt+v", "c"], expect=["Express Columns"],
         refuse=["unlabeled", "unlabelled"]),
    Step("Escape closes it, back in Express", ["Escape"],
         expect=["Fix the flaky upload test", "active"]),
    # Only Last activity taken off: the row you come back to is read without
    # it at once, then with it again after Reset to Default.
    Step("Express Columns again", ["alt+v", "c"], expect=["Express Columns"]),
    Step("End and Delete, Last activity off", ["End", "Delete"],
         expect=["Last activity removed"]),
    Step("Shift+Tab round to OK", ["shift+Tab"] * 3, expect=["OK push button"],
         keys_nvda=["shift+Tab"] * 4),
    Step("OK, the row without its age", ["Return"],
         expect=["Fix the flaky upload test", "Express columns saved"],
         refuse=["active", "Last activity"]),
    Step("Express Columns, to put it back", ["alt+v", "c"], expect=["Express Columns"]),
    Step("Alt+E, Reset to Default", ["alt+e"],
         expect=["Columns reset to the default"]),
    Step("Shift+Tab round to OK again", ["shift+Tab"] * 3, expect=["OK push button"],
         keys_nvda=["shift+Tab"] * 4),
    Step("OK, the row with its age", ["Return"],
         expect=["Fix the flaky upload test", "active", "Express columns saved"]),
    Step("Escape, back on the Express row", ["Escape"], expect=["Express", "chats"]),
    Step("Session List Columns, from the session list", ["alt+v", "c"],
         expect=["Session List Columns"],
         refuse=["unlabeled", "unlabelled", "Express Columns"]),
    Step("Escape closes it, back on the Express row", ["Escape"], expect=["Express", "chats"],
         refuse=["Messages in Express"]),
    Step("Session List Columns, from the session list again", ["alt+v", "c"],
         expect=["Session List Columns"]),
    # The button itself: on GTK, Enter in Shown columns also removes the column.
    # GTK puts OK last, after Cancel, and only OK says "unchanged", so this
    # can't pass on Cancel.
    Step("Shift+Tab round to OK", ["shift+Tab"] * 3, keys_nvda=["shift+Tab"] * 4,
         expect=["OK push button"], refuse=["Cancel push button"],
         refuse_nvda=[]),
    Step("OK, back on the Express row", ["Return"],
         expect=["Express", "chats", "Session list columns unchanged"],
         refuse=["Messages in Express", "removed", "columns saved"]),
    # Go to Express (#824), there and back from the session list, a message
    # and the reply box. What's typed after each way back is what proves it:
    # an arrow reads the row above or below, and letters go in the box.
    # Between a chat's messages and Express the focus stays in the one list,
    # whose rows all change: Orca 46 says the window's new title but not the
    # row (nor, opening a chat from Express with Enter, the message), so there
    # the next key's row is what shows you're in the right place (#825).
    Step("Down, a chat's row", ["Down"], expect=["A session whose title goes on"]),
    Step("Ctrl+4, Express from the session list", ["ctrl+4"],
         expect=["Messages in Express", "active"], refuse=["No session loaded"]),
    Step("Ctrl+4, back to the session list", ["ctrl+4"],
         expect=["A session whose title goes on"], refuse=["Messages in", "Loading messages"]),
    Step("Up, the Express row above it", ["Up"], expect=["Express", "chats"]),
    Step("Ctrl+4, Express again", ["ctrl+4"], expect=["Messages in Express"]),
    Step("End, the app's own chat", ["End"], expect=["Visual probe"]),
    # NVDA doesn't read a window's new title, as Orca 46 does; in one list
    # the app's own "Loaded" says the chat opened, and into Express from a
    # message only the row is said yet (#940).
    Step("Enter opens it", ["Return"], expect=["Visual probe — The Chat Place"],
         expect_dbus=["Loaded Visual probe"],
         expect_nvda=["Loaded Visual probe", "Claude: What changed"]),
    # From the first message Up has nothing to read: it was on the newest.
    Step("Up, the message above the newest", ["Up"],
         expect=["Make the uploader flush before it signals"]),
    Step("Ctrl+4, Express from a message", ["ctrl+4"], expect=["Express — The Chat Place"],
         refuse=["No session loaded", "Loading"],
         expect_nvda=["Fix the flaky upload test", "needs you"]),
    Step("Down, Express's second chat", ["Down"], expect=["Visual probe", "active"]),
    # GTK's list turns every Enter, and Space, into a double-click. Space does
    # nothing, as on Windows; the dialogs' own titles say what the others did.
    Step("Space, nothing", ["space"], refuse=["Visual probe — The Chat Place", "Latest reply",
                                              "Loaded Visual probe"]),
    Step("Shift+Enter, its latest reply", ["shift+Return"],
         expect=["Latest reply in Visual probe"], refuse=["Loaded Visual probe"]),
    Step("reply closed, back in Express", ["Escape"], expect=["Express — The Chat Place"]),
    Step("Alt+Enter, its properties", ["alt+Return"], expect=["Properties"],
         refuse=["Loaded Visual probe", "Latest reply"]),
    Step("properties closed, back in Express", ["Escape"], expect=["Express — The Chat Place"]),
    Step("Ctrl+4, back on that message", ["ctrl+4"], expect=["Visual probe — The Chat Place"],
         expect_dbus=["Loaded Visual probe"],
         expect_nvda=["Loaded Visual probe", "Make the uploader flush before it signals"]),
    Step("Down, the message after it", ["Down"], expect=["What changed"]),
    # Held, its repeats don't flip to and fro: one way, so Express is where it
    # ends, then back. A letter held in the reply box shows that keys held
    # this way do repeat here.
    # Only the row, under NVDA, as for Ctrl+4 above (#940).
    Step("Ctrl+4 held, Express once", ["hold:ctrl+4"], expect=["Express — The Chat Place"],
         expect_nvda=["Fix the flaky upload test", "needs you"],
         refuse=["Loaded Visual probe", "Visual probe — The Chat Place"]),
    Step("Down, Express's second chat again", ["Down"], expect=["Visual probe", "active"]),
    Step("Ctrl+4 held, back once", ["hold:ctrl+4"], expect=["Visual probe — The Chat Place"],
         expect_dbus=["Loaded Visual probe"], refuse=["Express — The Chat Place"],
         expect_nvda=["Loaded Visual probe", "Claude: What changed"],
         refuse_nvda=["Fix the flaky upload test"]),
    Step("Up, the message above", ["Up"], expect=["Make the uploader flush before it signals"]),
    # Back from Express's note, the focus comes to the messages while the chat
    # loads: the message is read once, never "Loading messages…" first, though
    # both are row 1 (#954). From another control, Orca says the list and the
    # row, not the window's title.
    Step("Ctrl+4, Express, for its note", ["ctrl+4"], expect=["Express — The Chat Place"],
         expect_nvda=["Fix the flaky upload test", "needs you"]),
    Step("Ctrl+3, the note", ["ctrl+3"], expect=["Press R to reply"]),
    Step("Ctrl+4, from the note to that message", ["ctrl+4"],
         expect=["Messages in Visual probe", "Make the uploader flush before it signals"],
         expect_dbus=["Loaded Visual probe"], refuse=["Loading messages"],
         refuse_nvda=["Loading messages", "blank", "unknown"],
         once=["Make the uploader flush before it signals"]),
    Step("Down, the message after it again", ["Down"], expect=["What changed"]),
    # From the second message, the first isn't read on the way: the focus
    # comes only once the chat is read and the message selected.
    Step("Ctrl+4, Express, from the second message", ["ctrl+4"],
         expect=["Express — The Chat Place"],
         expect_nvda=["Fix the flaky upload test", "needs you"]),
    Step("Ctrl+3, the note again", ["ctrl+3"], expect=["Press R to reply"]),
    Step("Ctrl+4, from the note to the second message", ["ctrl+4"],
         expect=["Messages in Visual probe", "Claude: What changed"],
         expect_dbus=["Loaded Visual probe"],
         refuse=["Loading messages", "You: Make the uploader"],
         once=["Claude: What changed"]),
    # The reply you're on grows as it's written (#851): nothing is read, and
    # the whole of it is there once you come back to it.
    Step("the reply you're on grows", [], trigger="reply-grows", after_trigger=True,
         refuse=["What changed", "pineapples"]),
    Step("Up, off it", ["Up"], expect=["Make the uploader flush"], refuse=["pineapples"]),
    Step("Down, all of it", ["Down"], expect=["What changed", "pineapples"],
         once=["pineapples"]),
    Step("the reply as it was", [], trigger="reply-as-it-was", after_trigger=True),
    Step("Ctrl+3, the reply box", ["ctrl+3"], expect=["Your message"]),
    Step("a letter held", ["hold:x"]),
    # Left and come back to, as Orca reads what's in the box then.
    Step("it repeated", ["ctrl+2", "ctrl+3"], expect=["Your message", "xxx"]),
    Step("the letters deleted", ["ctrl+a", "Delete"], expect=["Selection deleted"],
         reply_is="", expect_nvda=["selected"]),  # "Selection deleted" is Orca's
    # What's typed lands in the reply box: the focus was really there.
    Step("a draft typed", ["q", "z"], expect=[], reply_is="qz"),
    Step("Ctrl+4, Express from the reply box", ["ctrl+4"],
         expect=["Messages in Express", "Fix the flaky upload test"],
         refuse=["No session loaded", "Show tool activity"]),
    Step("Ctrl+4, back in the reply box", ["ctrl+4"],
         expect=["Your message"], expect_dbus=["Loaded Visual probe"],
         refuse=["Show tool activity", "Loading messages", "Messages in"], reply_is="qz"),
    Step("Left, in the draft, before the z", ["Left"], expect=["z"]),
    Step("the draft cleared", ["ctrl+a", "Delete"], expect=[], reply_is=""),
    Step("Escape, the session list", ["Escape"], expect=["Session list", "Visual probe"]),
    # With a chat open, from another chat's row: that row again, once, never
    # the open chat's on the way (the list control, #876). Loaded is said for
    # the open chat, so what's refused is the rest of its row. The list is
    # Express, then by title: "A session whose title goes on", "Fix the flaky
    # upload test", "Visual probe" (open, and working), "Write the release
    # notes".
    Step("Down, another chat's row, a chat open", ["Home", "Down"],
         expect=["A session whose title goes on"]),
    Step("Ctrl+4, Express, a chat open", ["ctrl+4"], expect=["Messages in Express"]),
    Step("Ctrl+4, back to that row, a chat open", ["ctrl+4"],
         expect=["A session whose title goes on"], expect_dbus=["Loaded Visual probe"],
         refuse=["Chat Place session", "Messages in", "Loading messages"],
         once=["A session whose title goes on"]),
    # A turn ending and another starting while you're in the reply box: the
    # session list's selected row changes under no focus, and isn't read. On
    # the way back it's read once, as it is now.
    Step("Up, the open chat's row", ["End", "Up"], expect=["Visual probe", "working"]),
    Step("Ctrl+3, the reply box for a turn", ["ctrl+3"], expect=["Your message"]),
    Step("a turn ends, you're in the reply box", ["k"], trigger="turn-ends", after_trigger=True,
         refuse=["Chat Place session", "Session list"], reply_is="k"),
    Step("the letter deleted", ["ctrl+a", "Delete"], reply_is=""),
    Step("Escape, the session list, the turn over", ["Escape"],
         expect=["Session list", "Visual probe", "idle"], once=["Visual probe"]),
    Step("Express, to manage the idle chats", ["ctrl+4"], trigger="real-boxes",
         after_trigger=True, expect=["Fix the flaky upload test"]),
    Step("Down to the idle Chat Place chat", ["Down"], expect=["Visual probe"]),
    Step("Applications key on an Express chat", ["Menu"], expect=["menu"]),
    # NVDA too, since Express is on the one list control (#876): it said only
    # the list's name after a menu closed over it (#800).
    Step("Escape returns to the same Express chat", ["Escape"], expect=["Visual probe"],
         refuse=["Fix the flaky upload test"], once=["Visual probe"]),
    # Its age changes under the menu: read as the menu ends, and not again as
    # what waited for the menu is written.
    Step("Applications key, its age changes under the menu", ["Menu"], expect=["menu"],
         trigger="express-ages-soon", refuse=["Visual probe"]),
    Step("Escape, the chat once", ["Escape"], expect=["Visual probe"],
         refuse=["Fix the flaky upload test"], once=["Visual probe"]),
    Step("Shift+Delete asks about that chat", ["shift+Delete"],
         expect=["permanently?", "No push button"],  # GTK's box says no title
         expect_nvda=["Delete Session Permanently", "permanently?", "No", "button"]),
    Step("Enter keeps that chat in Express", ["Return"], expect=["Visual probe"]),
    Step("Home to the desktop chat to hide", ["Home"], expect=["Fix the flaky upload test"]),
    Step("Delete hides it and selects its neighbour", ["Delete"], expect=["Visual probe"],
         expect_dbus=["Hid Fix the flaky upload test"], refuse=["Which branch name", "needs you"],
         once=["Visual probe"]),
    Step("Back to the open chat's session row", ["ctrl+4"], trigger="restore-express-chat",
         after_trigger=True, expect=["Visual probe"]),
    Step("Ctrl+3, the reply box for another turn", ["ctrl+3"], expect=["Your message"]),
    Step("a turn starts, you're in the reply box", ["k"], trigger="turn-starts",
         after_trigger=True, refuse=["Chat Place session", "Session list"], reply_is="k"),
    Step("the letter deleted again", ["ctrl+a", "Delete"], reply_is=""),
    Step("Escape, the session list, a turn going", ["Escape"],
         expect=["Session list", "Visual probe", "working"], once=["Visual probe"]),
    Step("Express off", [], trigger="express-off", after_trigger=True,
         expect_dbus=["Express is off"]),
    # A chat slow to load (#954): you stay on its row, told it's loading, and
    # the focus comes with its messages.
    Step("Up, a chat slow to load", ["Up"], expect=["Fix the flaky upload test"]),
    Step("Enter, it's loading", ["Return"], trigger="slow-load", after_trigger=True,
         expect_dbus=["Loading messages"], refuse=["Messages in"]),
    Step("its messages are in", [], trigger="slow-load-done", after_trigger=True,
         expect=["Messages in Fix the flaky upload test"],
         expect_dbus=["Loaded Fix the flaky upload test"], refuse=["Loading messages"]),
    Step("Escape, the session list, that chat's row", ["Escape"],
         expect=["Fix the flaky upload test"]),
    # Gone into while it loads, the list reads as loading, then its message.
    Step("Down, another slow to load", ["Down"], expect=["Visual probe"]),
    Step("Enter, it's loading too", ["Return"], trigger="slow-load", after_trigger=True,
         expect_dbus=["Loading messages"], refuse=["Messages in"]),
    Step("Ctrl+2, into it as it loads", ["ctrl+2"], expect=["Messages in Visual probe"],
         expect_nvda=["Messages in Visual probe", "Loading messages"],
         once=["Loading messages"]),
    Step("its message, once", [], trigger="slow-load-done", after_trigger=True,
         expect=["Claude: What changed"], expect_dbus=["Loaded Visual probe"],
         refuse=["Loading messages", "You: Make the uploader"], once=["Claude: What changed"]),
    Step("Escape, the session list once more", ["Escape"], expect=["Visual probe"]),
    # A chat above yours goes, or comes, while a menu is open over your row
    # (#954): about 0.6 s after the keys, so under the menu. Nothing of the
    # list's is read over the menu (it opens with no item chosen: only "menu"),
    # and as it closes your row is, never the neighbour now at your row's old
    # place. NVDA reads your row again as the
    # list is written a moment after the menu: the same row, twice.
    Step("Apps, a chat above goes under the menu", ["Menu"], trigger="above-goes-soon",
         expect=["menu"], refuse=[NEIGHBOUR, "Visual probe"]),
    Step("Escape, your row", ["Escape"], expect=["Visual probe"], refuse=[NEIGHBOUR],
         doubles_ok="#954: your row, read as the menu ends and as it's written after"),
    Step("Apps, it comes back under the menu", ["Menu"], trigger="above-comes-soon",
         expect=["menu"], refuse=[NEIGHBOUR, "Visual probe"]),
    Step("Escape, your row after it came", ["Escape"], expect=["Visual probe"],
         refuse=[NEIGHBOUR],
         doubles_ok="#954: your row, read as the menu ends and as it's written after"),
    Step("Apps, it goes and your row changes under the menu", ["Menu"],
         trigger="above-goes-yours-changes-soon",
         expect=["menu"], refuse=[NEIGHBOUR, "Visual probe"]),
    Step("Escape, your row rewritten", ["Escape"], expect=["Visual probe"], refuse=[NEIGHBOUR],
         doubles_ok="#954: your row, read as the menu ends and as it's written after"),
    Step("Apps, it comes back again", ["Menu"], trigger="above-comes-soon",
         expect=["menu"], refuse=[NEIGHBOUR, "Visual probe"]),
    Step("Escape, your row once more", ["Escape"], expect=["Visual probe"],
         refuse=[NEIGHBOUR],
         doubles_ok="#954: your row, read as the menu ends and as it's written after"),
    # Rename's dialog takes the focus a moment after the menu: nothing of the
    # list's under it, and back from it, your row once.
    Step("Apps, a chat above goes before Rename", ["Menu"], trigger="above-goes-soon",
         expect=["menu"], refuse=[NEIGHBOUR, "Visual probe"]),
    Step("Rename", ["n"], expect=["Rename Session"], refuse=[NEIGHBOUR]),
    Step("Rename cancelled, your row once", ["Escape"], expect=["Visual probe"],
         refuse=[NEIGHBOUR], once=[YOUR_ROW]),
    Step("Apps, it comes back before Rename", ["Menu"], trigger="above-comes-soon",
         expect=["menu"], refuse=[NEIGHBOUR, "Visual probe"]),
    Step("Rename again", ["n"], expect=["Rename Session"], refuse=[NEIGHBOUR]),
    Step("Rename cancelled again, your row once", ["Escape"], expect=["Visual probe"],
         refuse=[NEIGHBOUR], once=[YOUR_ROW]),
    # The menu bar the same.
    Step("Session menu, a chat above goes under it", ["alt+s"], trigger="above-goes-soon",
         expect=["Load Session"], refuse=[NEIGHBOUR, "Visual probe"]),
    # Orca 46 reads the list there, not its row.
    Step("Session menu closed, your row", ["Escape"], keys_nvda=["Escape"] * 2,
         expect=["Session list"], expect_nvda=["Session list", "Visual probe"],
         refuse=[NEIGHBOUR],
         doubles_ok="#954: your row, read as the menu ends and as it's written after"),
    # A row coming in above yours: Windows' list box reports yours once at its
    # new place; GTK's cursor stays on your row, and Orca says nothing, as for
    # any GTK list.
    Step("it comes back above your row", [], trigger="above-comes", after_trigger=True,
         expect=[], expect_nvda=["Visual probe"], refuse=[NEIGHBOUR]),
    # A chat renamed so that the find leaves it out stays while a dialog is
    # up, and in its own place: 0.6.9's bld12 moved it to the end of the list
    # at the first read, so End had nowhere to go. "y" finds two chats, and
    # "ship" is neither; the list is by title here, so its own order would
    # put "ship" last too. Off it, the next read takes it away.
    Step("Ctrl+F, Find Sessions", ["ctrl+f"], expect=["Find Sessions"]),
    Step("two chats found", ["y", "Return"], expect_dbus=['2 sessions matching "y"']),
    Step("the first of them", ["End", "Home"], expect=["A session whose title"]),
    Step("F2 on it", ["F2"], expect=["Rename Session"]),
    Step("a name the find leaves out", ["ctrl+a", "s", "h", "i", "p", "Return"],
         expect=["ship, Claude"], expect_dbus=["to ship."]),
    Step("F2 again", ["F2"], expect=["Rename Session"]),
    Step("the list is read again, then Escape, still on it", ["Escape"], trigger="refresh",
         after_trigger=True, expect=["ship, Claude"], refuse=[NEIGHBOUR],
         once=["ship, Claude"]),
    Step("End, the other one, below it", ["End"], expect=[NEIGHBOUR], refuse=["ship, Claude"]),
    Step("Escape shows every chat, by its own name", ["Escape"], trigger="own-names",
         after_trigger=True, expect_dbus=["Showing all 4 sessions"]),
    # An agent conversation deleted: the list is written once, so only the
    # row you land on is read, never the chat that came to be where it was
    # (#954). Yes is answered for the probe.
    Step("End, an agent conversation", ["End"], trigger="agents", after_trigger=True,
         expect=["Uploader fix"]),
    Step("Shift+Delete, it's gone", ["shift+Delete"], expect=["Write the release notes"],
         expect_dbus=["Deleted Uploader fix"],
         refuse=["Visual probe", "Fix the flaky upload test", "Uploader build", "Uploader review"],
         once=["Write the release notes"]),
    Step("its members gone too", [], trigger="agents-gone", after_trigger=True),
    # Copilot's Auto (#426), last, as the Copilot chat replaces the session
    # list's discovery (copilot_chat below): a chat of the app's own in agent
    # mode, with Copilot asking to run npm test and npm run lint already
    # allowed for the chat.
    # Orca 46 reads the row the focus lands on, not the list's name.
    Step("a Copilot chat", [], trigger="copilot", expect=["What changed"],
         doubles_ok="copilot_chat opens the chat twice"),
    # Orca 46 says it too, from the window, as the chat is in front.
    Step("it asks to run a command", [], trigger="copilot-asks",
         expect=["Copilot needs your answer", "npm test"]),
    # That update, and a refresh after it, came with the focus in the
    # messages: the rows are updated in place, so the arrows still move from
    # the row Orca was on, and Orca reads each (#579).
    Step("a refresh, then Up to the request", ["Up"], trigger="refresh", after_trigger=True,
         expect=["Explain the upload test"]),
    Step("Down, back to the reply", ["Down"], expect=["What changed"]),
    # Agent, marked "(now)", is selected; Auto is the third choice.
    # Orca 46 reads the choice the list starts on, not the dialog's title
    # (CI on #426: worth a look for the choice dialog in general).
    Step("Change Permission Mode", ["ctrl+shift+o"],
         expect=["Agent: asks before running commands", "(now)"],
         doubles_ok="#938"),
    Step("Auto", ["Down", "Down"], expect=["Auto: reads, and changes files"]),
    # The warning is a Yes or No question (YesNoDialog), No the default.
    Step("the Auto warning", ["Return"],
         expect=["In Auto, Copilot reads in"], once=["Turn on Auto for this chat"]),
    # Escape is No (#774): the chat still asks.
    Step("Escape is No, so it still asks", ["Escape"],
         expect=[f"Messages in {COPILOT_TITLE}"],
         expect_dbus=["still asks before Copilot acts"], refuse=["Auto. It reads"]),
    # Answer opens on the Request box; Tab goes to Allow for This Chat, whose
    # description says what it keeps (#941).
    Step("answer Copilot", ["ctrl+shift+a"], expect=["Copilot needs permission", "Request"]),
    Step("Tab to Allow for This Chat", ["Tab"],
         expect=["Allow for This Chat", "Exactly this command: npm test"]),
    # Copilot carries on (#596); its state is the list's description (#870).
    Step("Alt+C allows it for this chat", ["alt+c"],
         expect=[f"Messages in {COPILOT_TITLE}"], refuse=["needs you"],
         expect_dbus=["Approval kept for this chat and answer sent to Copilot"]),
    # Chat Permissions lists npm run lint, kept before, then npm test.
    Step("Copilot's Chat Permissions", ["ctrl+shift+h"],
         expect=["Chat Permissions", "Allowed for this chat", "npm run lint"]),
    Step("the command just kept", ["Down"], expect=["Exactly this command: npm test"]),
    # Past Remove and Remove All, Restart Copilot, whose name says what it does.
    Step("Tab to Restart Copilot", ["Tab", "Tab", "Tab"], expect=["Restart Copilot"]),
    # Another chat is running something: a Yes or No question, No the default.
    Step("Restart Copilot warns first", ["space"],
         expect=["1 other Copilot chat is running", "Restart it anyway"]),
    # Return takes the default, No: nothing's said to have stopped, and the
    # focus is back on the button.
    Step("No, the default, so nothing stops", ["Return"], expect=["Restart Copilot"],
         refuse=["Copilot stopped"]),
    # The other chat has finished by now: it stops, and says so.
    # The focus stays on the button, so only the announcement is new.
    Step("Restart Copilot", ["space"], expect_dbus=["Copilot stopped"]),
    # Back on the row it left, which Orca 46 reads without the list's name.
    Step("Chat Permissions closed, back in the messages", ["Escape"],
         expect=[f"{COPILOT_TITLE} — The Chat Place", "What changed"]),
    # F5 (#908): with a filter on, the filter's line with one total, then how
    # many of the chats shown need you and are working; nothing about every
    # chat or what's left out. Without one, every chat's counts, as ever.
    Step("F5 with a filter on", ["F5"], trigger="filter-needs", after_trigger=True,
         expect_dbus=["Showing needs you:", "you, 0 working."],
         refuse=["archived or hidden not shown", "sessions:"]),
    Step("F5 with no filter", ["F5"], trigger="filter-clear", after_trigger=True,
         expect_dbus=["sessions:", "working."], refuse=["Showing"]),
    Step("Members from an agent's own chat", [], trigger="agent-members-own",
         expect=["Members: Uploader fix", "The whole conversation: Uploader fix"]),
    Step("Enter returns to the whole conversation", ["Return"],
         expect=["Messages in Uploader fix"]),
    # Topics (#780), in a chat of their own. New Topic asks for a name, and
    # Escape there leaves the chat as it was. Named, it puts you in the reply
    # box, which says which topic it's for, and typing there proves it; the
    # topic's in the messages once its first message is sent.
    Step("a chat for topics", [], trigger="topics", expect=["In the app's own folder"],
         expect_dbus=["Loaded Support desk"]),
    Step("New Topic asks for a name", ["ctrl+shift+m"],
         expect=["New Topic", "Topic name", "Topic 2"]),
    Step("Escape, no new topic", ["Escape"], expect=["In the app's own folder"],
         refuse=["Topic 2", "Your next message starts"]),
    Step("so there's nothing to go to", ["F8"], expect_dbus=["This chat has only one topic"]),
    Step("New Topic again", ["ctrl+shift+m"], expect=["New Topic", "Topic name", "Topic 2"]),
    Step("a name typed over the one offered", ["b", "i", "l", "l", "s"]),
    Step("Enter, to its reply box", ["Return"], expect=["Your message to new topic 2: bills"],
         refuse=["In the app's own folder"],
         expect_dbus=["Your next message starts topic 2. Earlier messages stay here for you"]),
    Step("Escape, it was never started", ["Escape"], expect=["Support desk"],
         expect_dbus=["Topic 2 wasn't started"]),
    Step("back to its messages", ["Return"], expect=["In the app's own folder"]),
    Step("New Topic, to be sent to", ["ctrl+shift+m"], expect=["Topic name", "Topic 2"]),
    Step("another name", ["b", "i", "l", "l", "s"]),
    Step("Enter, to its reply box again", ["Return"],
         expect=["Your message to new topic 2: bills"]),
    Step("typing goes in the reply box", ["h", "i"], reply_is="hi"),
    Step("Send starts the topic", ["ctrl+Return"], expect_dbus=["hi"], reply_is=""),
    Step("Previous Topic", ["shift+F8"], expect=["Topic 1", "Where is the log"]),
    Step("Next Topic", ["F8"], expect=["Topic 2: bills"]),
    Step("no topic after it", ["F8"], expect_dbus=["No next topic"]),
    Step("Go to Topic", ["alt+c", "o", "g"], expect=["Go to Topic", "Topic 2"],
         refuse=["unlabeled", "unlabelled"]),
    Step("the first one", ["Up"], expect=["Topic 1"]),
    Step("Enter goes to it", ["Return"], expect=["Topic 1"]),
    # A favorite in an earlier topic (#312): the row a topic starts with can't
    # be one, a message under it can, and Enter in Favorite Messages goes back
    # to it from the current topic.
    Step("Ctrl+D on a topic's row", ["ctrl+d"], refuse=["added"],
         expect_dbus=["This is where a topic starts, not a message"]),
    Step("a message in the first topic", ["Down"], expect=["Where is the log kept?"]),
    Step("Ctrl+D, it's a favorite", ["ctrl+d"], refuse=["Where is the log"],
         expect_dbus=["Message added to favorites"]),
    Step("on to the current topic", ["F8"], expect=["Topic 2"]),
    Step("Favorite Messages, the one in the first topic", ["ctrl+b"],
         expect=["Favorite Messages", "Where is the log kept? Support desk, You"]),
    Step("Enter goes back to it in its topic", ["Return"],
         expect=["Favorite", "Where is the log kept?"], expect_dbus=["Message 2 of 4."],
         once=["Where is the log kept?"]),
    Step("Ctrl+D takes it back in its topic", ["ctrl+d"], refuse=["added"],
         expect_dbus=["Message removed from favorites"]),
    # From a topic's title, Tab goes to the reply box for that topic; from a
    # message it doesn't change where your message goes.
    Step("Tab from a message, still the current topic", ["Tab"],
         expect=["Your message to topic 2: bills"]),
    Step("back to the message", ["shift+Tab"], expect=["Where is the log kept?"]),
    Step("up to its topic's title", ["Up"], expect=["Topic 1: Where is the log kept?"]),
    Step("Tab, to that topic's reply box", ["Tab"],
         expect=["Your message to topic 1: Where is the log kept?"]),
    Step("Usage and Context, for that topic", ["ctrl+shift+u"],
         expect=["Usage and Context", "Support desk, topic 1, Where is the log kept?"]),
    Step("which topic Claude is sent", ["Down"],
         expect=["This chat has 2 topics", "Your next message goes to topic 1"]),
    Step("Escape, back to that reply box", ["Escape"],
         expect=["Your message to topic 1: Where is the log kept?"]),
    Step("Shift+Tab to its title", ["shift+Tab"], expect=["Topic 1: Where is the log kept?"]),
    Step("Applications key on a topic's title", ["Menu"], expect=["menu"]),
    Step("Reply in This Topic", ["Down"], expect=["Reply in This Topic"]),
    Step("Escape, its title once", ["Escape"], expect=["Topic 1"], once=["Topic 1: Where is the log kept?"]),
    Step("Shift+Delete asks about that topic", ["shift+Delete"], trigger="real-boxes",
         after_trigger=True,
         expect=["Delete topic 1, Where is the log kept?, from Support desk"]),
    Step("Return, No, keeps it", ["Return"], expect=["Topic 1"], refuse=["Deleted"]),
    Step("Shift+Delete again", ["shift+Delete"], expect=["Delete topic 1"]),
    Step("Yes deletes it, and you're on the next one", ["alt+y"], keys_nvda=["y"],
         expect=["Topic 2: bills"], expect_dbus=["Deleted topic 1"]),
    # A message queued in a Codex chat that's working (#526): Edit Queued
    # Message on its menu takes it back to the reply box, and Delete removes
    # the other, with Codex never stopped. Last, as it swaps Codex for the
    # probe's stand-in.
    Step("a queued Codex message", ["Down"], trigger="codex-queue", after_trigger=True,
         expect=["Run the unit tests next."]),
    Step("Applications key on it", ["Menu"], expect=["menu"]),
    Step("Edit Queued Message", ["Down"] * 5, expect=["Send Now", "Steer", "Edit Queued Message"]),
    # Orca 46 is still leaving the menu when the reply box has the focus, and
    # doesn't say it; its text and the Shift+Tab after it prove you're there.
    Step("it's back in the reply box", ["Return"],
         expect=["Queued message back in the message box"],
         expect_nvda=["Queued message back in the message box", "Your message"],
         reply_is="Run the unit tests next."),
    Step("back to the messages, on the other one", ["shift+Tab"],
         expect=["Then update the notes."]),
    Step("Delete removes it", ["Delete"], refuse=["Then update the notes."],
         expect=["Queued message removed from Codex history preview"],
         reply_is="Run the unit tests next."),
    # What Codex writes as it works is said as it comes, and not again with
    # its answer (#1013). Then how long the turn took (#1014), as Codex has it.
    Step("Codex writes as it works", [], trigger="codex-writes", after_trigger=True,
         expect=["I'm reading the tests first."], once=["I'm reading the tests first."]),
    Step("then its answer", [], trigger="codex-answers", after_trigger=True,
         expect=["Codex history preview replied", "All of them pass."],
         refuse=["reading the tests first"]),
    Step("Turn Status, with nothing running", ["ctrl+shift+t"],
         expect=["No Codex turn is running", "The last turn took 10 minutes."]),
    # Codex refuses to delete a chat (#1011): you're back on it, and nothing
    # else is read. NVDA once said the row after it, "not selected", though
    # these steps didn't bring that out before the change either.
    Step("Escape, the session list, on the Codex chat", ["Escape"], expect=["Codex history preview"]),
    # In its own place, above another: that one is where you are meanwhile.
    Step("F5, the list in order", ["F5"], refuse_nvda=["not selected"]),
    Step("Shift+Delete asks about it", ["shift+Delete"], trigger="codex-wont-delete",
         after_trigger=True, expect=["Codex history preview", "permanently?"]),
    Step("Yes, and its row goes as Codex is asked", ["alt+y"], keys_nvda=["y"],
         expect_dbus=["Deleting Codex history preview"]),
    Step("Codex refuses, and you're back on it", [], trigger="codex-refuses", after_trigger=True,
         expect=["Codex history preview"], expect_dbus=["Couldn't delete Codex history preview"],
         refuse_nvda=["not selected"]),
    # Messages queued behind a Muse Code chat's turn (#701), as Codex's are
    # above. Last, as it swaps Muse Code for the probe's stand-in.
    Step("a queued Muse Code message", ["Down"], trigger="muse-queue", after_trigger=True,
         expect=["Run the unit tests next."]),
    Step("Turn Status counts what's queued", ["ctrl+shift+t"],
         expect=["Muse Code is working.", "2 messages queued."]),
    Step("Applications key on a queued Muse Code message", ["Menu"], expect=["menu"]),
    Step("Edit Queued Message in a Muse Code chat", ["Down"] * 5,
         expect=["Send Now", "Steer", "Edit Queued Message"]),
    Step("it's back in the Muse Code chat's reply box", ["Return"],
         expect=["Queued message back in the message box"],
         reply_is="Run the unit tests next."),
    Step("back to the messages, on the other queued one", ["shift+Tab"],
         expect=["Then update the notes."]),
    Step("Delete removes the other queued one", ["Delete"], refuse=["Then update the notes."],
         expect=["Queued message removed. Nothing is queued now."]),
]

#: The question "question" asks (STEPS above).
QUESTION = {"questions": [{
    "header": "Linux notes", "question": "How should it read?",
    "options": [{"label": "Keep it as is", "description": "As drafted",
                 "preview": "Linux (preview). The Chat Place now runs on Linux."},
                {"label": "Shorter", "description": "Just the essentials"}]}]}

#: The question "question-checks" asks: one of check boxes (#943).
QUESTION_CHECKS = {"questions": [{
    "header": "Checks", "question": "Which checks should run first?", "multiSelect": True,
    "options": [{"label": "Lint", "description": "Style only"},
                {"label": "Tests", "description": "The whole suite"}]}]}


# -- the app --------------------------------------------------------------------------------

def serve(root: Path) -> int:
    """The app on the probe's made-up sessions, shown and focused, until it's
    closed. Its speech is real, so Orca gets the announcements."""
    if sys.platform != "win32":
        # A crash in GTK or ATK says where, in app.log. Not on Windows: there
        # faulthandler dumps every thread's stack on each first-chance SEH
        # exception, even one COM goes on to handle (0x8001010d, as NVDA asks
        # the window something while the speech thread imports comtypes), and
        # a dump reading a thread's frames as they changed hit an access
        # violation that killed the app in two NVDA runs of three (#936). The
        # app itself never turns it on; the NVDA job keeps Windows Error
        # Reporting's crash dumps instead.
        import faulthandler
        faulthandler.enable()
    global _WORLD
    _WORLD = root
    sys.path.insert(0, str(ROOT))
    sys.path.insert(0, str(ROOT / "tests"))
    sys.path.insert(0, str(HERE))
    import wx
    from thechatplace import speech
    app = wx.App(False)
    import ui_probe

    def patch(target, name, value):
        # fake_env records speech for the window tests; here it must reach Orca.
        if target is speech.speaker and name == "speak":
            return
        setattr(target, name, value)
    env = ui_probe.build_world(root, patch, formatted_view=False)
    # Tools, Sounds, Browse Gallery: made-up schemes, there at once, not the network's.
    from thechatplace.ui import sounds_dialog
    sounds_dialog._default_gallery = ui_probe.probe_gallery
    frame = ui_probe.build_frame(env)
    frame.SetSize((1000, 720))
    frame.Show()
    frame.Raise()
    frame.session_list.SetFocus()

    def watch(_event):
        # A step's trigger: check writes ROOT/<name>.trigger before its keys.
        for name, action in TRIGGERS.items():
            trigger = root / f"{name}.trigger"
            if trigger.exists():
                trigger.unlink()
                action(frame, env)
                (root / f"{name}.done").write_text("", encoding="utf-8")
    timer = wx.Timer(frame)
    frame.Bind(wx.EVT_TIMER, watch, timer)
    timer.Start(200)
    app.MainLoop()
    return 0


def ask_question(frame, question=None, said="Here's the draft release note for Linux.") -> None:
    """Claude, in the probe's own session (open by then), writes a line and
    asks QUESTION (or ``question``), as a turn reports them
    (tools/ui_probe.py's _waiting)."""
    import fake_env
    from thechatplace.claude_cli import PermissionRequest, TurnEvent
    frame._pending.clear()
    frame._runners["own-1"] = fake_env.FakeRunner([], "", "", None)
    for kind, text in [("text", said), ("tool", "AskUserQuestion")]:
        frame._on_turn_event({"id": "own-1"}, "Visual probe", TurnEvent(kind, text=text))
    request = PermissionRequest("q1", "AskUserQuestion", question or QUESTION, suggestions=[])
    frame._on_turn_event({"id": "own-1"}, "Visual probe",
                         TurnEvent("permission", text=request.summary(), request=request))


_STAND_IN_BOX = []


def real_message_boxes(real: bool) -> None:
    """Real message boxes from now (``real``), or the probe's stand-in back,
    which answers Yes at once so a box is never shown or read. The Answer
    dialog's "Choose an answer" has to be seen and closed by a key (#946)."""
    import wx
    import wx._core
    if real:
        if not _STAND_IN_BOX:
            _STAND_IN_BOX.append(wx.MessageBox)
        wx.MessageBox = wx._core.MessageBox
    elif _STAND_IN_BOX:
        wx.MessageBox = _STAND_IN_BOX.pop()


#: The plan "plan" has Claude send (STEPS above).
PLAN = "Add a note for Linux to the README.\n\n1. Write it.\n2. Run the tests."


def _open_topics_chat(frame, env) -> None:
    """A chat with one exchange, ready for its second topic (#780)."""
    import ui_probe
    ui_probe.add_topics_chat(frame, env)
    frame.chat_list.SetFocus()


def ask_plan(frame) -> None:
    """Claude, in the probe's own session, sends PLAN for approval, as a turn
    in plan mode reports it."""
    import fake_env
    from thechatplace.claude_cli import PermissionRequest, TurnEvent
    frame._pending.clear()
    frame._runners["own-1"] = fake_env.FakeRunner([], "", "", None)
    request = PermissionRequest("p1", "ExitPlanMode", {"plan": PLAN}, suggestions=[])
    frame._on_turn_event({"id": "own-1"}, "Visual probe",
                         TurnEvent("permission", text=request.summary(), request=request))


#: What the "elicitation" trigger's connected tool asks (#468), shaped as
#: Claude Code 2.1.296 sends it.
ELICITATION = {
    "subtype": "elicitation", "mcp_server_name": "trip-planner",
    "message": "Where would you like to go, and for how long?", "mode": "form",
    "requested_schema": {"type": "object", "required": ["city"], "properties": {
        "city": {"type": "string", "title": "City"},
        "pets": {"type": "boolean", "title": "Bringing pets"},
        "budget": {"type": "string", "title": "Budget", "enum": ["low", "high"]}}}}


def ask_elicitation(frame) -> None:
    """A connected tool asks for input in the probe's own session, as a turn
    reports it."""
    import fake_env
    from thechatplace.claude_cli import TurnEvent
    from thechatplace.claude_mcp import elicitation_from
    frame._pending.clear()
    frame._runners["own-1"] = fake_env.FakeRunner([], "", "", None)
    request = elicitation_from("e1", ELICITATION)
    frame._on_turn_event({"id": "own-1"}, "Visual probe",
                         TurnEvent("permission", text=request.summary(), request=request))


def stop_background_task(frame) -> None:
    """The probe's own session's turn, with two background tasks running,
    and Chat, Stop Background Task opened on it (#468)."""
    import wx
    import fake_env
    frame._pending.clear()
    runner = fake_env.FakeRunner([], "", "", None)
    runner.background_entries = [{"task_id": "b1", "description": "Windows build", "since": 0.0},
                                 {"task_id": "b2", "description": "Watch CI", "since": 60.0}]
    runner.background_tasks = ["Windows build", "Watch CI"]
    frame._runners["own-1"] = runner
    frame._update_send_state()
    wx.CallAfter(frame.on_stop_background_task)


def chat_options(frame) -> None:
    """Chat, Chat Settings, Chat Options on the probe's own session, open by
    then (#468, #596). After the timer's call, as the dialog is modal."""
    import wx
    wx.CallAfter(frame.on_chat_options)


def new_session_start_from(frame, in_use: bool = False) -> None:
    """New Session on a made-up repository with a remote (#561): A new
    worktree chosen and a new branch typed, so Start from is on, and the
    focus on Branch, one Tab before it. Opened once the folder is read.
    ``in_use``: main is checked out in a worktree of its own and chosen
    instead (#587), so Branch shows it saying so. The remote also has a
    branch of its own, listed as on origin (#622)."""
    import subprocess
    import tempfile
    import wx
    from thechatplace.ui.dialogs import NewSessionDialog, WORK_IN_WORKTREE
    base = Path(tempfile.mkdtemp(prefix="tcp-orca-"))
    origin, clone = base / "Origin", base / "Clone"
    origin.mkdir()
    author = ["-c", "user.name=probe", "-c", "user.email=probe@example.invalid"]
    for args, folder in ((["init", "-q", "-b", "main"], origin),
                         ([*author, "commit", "-q", "--allow-empty", "-m", "first"], origin),
                         (["branch", "release/next"], origin),
                         (["clone", "-q", str(origin), str(clone)], base),
                         (["checkout", "-q", "-b", "work"], clone)):
        subprocess.run(["git", *args], cwd=folder, check=True, capture_output=True)
    if in_use:
        subprocess.run(["git", "worktree", "add", "-q", str(base / "MainTree"), "main"],
                       cwd=clone, check=True, capture_output=True)
    dialog = NewSessionDialog(frame, str(clone), feedback=frame._feedback)

    def ready(tries=100):
        if not dialog._repo_known and tries:
            wx.CallLater(100, ready, tries - 1)
            return
        dialog.work_in.SetSelection(WORK_IN_WORKTREE)
        # The clone was just made, so no fetch (#622): one finishing later
        # would list Branch again while Orca is reading it.
        dialog._fetches[dialog._repo_for] = None
        dialog._on_work_in()
        if in_use:
            dialog.branch.SetStringSelection("main (in use in another worktree)")
        else:
            dialog.branch.SetValue("fix/orca")
        dialog._sync_start_from()
        dialog.branch.SetFocus()
        frame._modal(dialog)
    wx.CallAfter(ready)


#: What gives New Session Codex's list, once "codex-remembered" has opened it.
_CODEX_LIST: list = []


def codex_remembered(frame, env) -> None:
    """New Session for Codex with a remembered model and effort (#996),
    Codex's list still loading: "codex-models-in" brings it."""
    import wx
    from thechatplace.ui.dialogs import NewSessionDialog
    prefs = frame.speech
    kept = (prefs.codex_remember_model, prefs.codex_last_model, prefs.codex_last_effort)
    prefs.codex_remember_model = True
    prefs.codex_last_model, prefs.codex_last_effort = "gpt-5.5", "high"
    try:
        dialog = NewSessionDialog(frame, str(env["folders"]["Scratch"]), feedback=frame._feedback,
                                  providers=("claude", "codex"), provider="codex",
                                  load_models=_CODEX_LIST.append)
    finally:
        (prefs.codex_remember_model, prefs.codex_last_model, prefs.codex_last_effort) = kept
    # After the timer's call: GTK runs no trigger under a dialog one opened.
    wx.CallAfter(frame._modal, dialog)


def codex_models_in(frame) -> None:
    """Codex's list, for the New Session "codex-remembered" opened."""
    from thechatplace.providers.codex_models import CodexModel
    levels = ("low", "medium", "high")
    _CODEX_LIST.pop()((CodexModel("gpt-5.5", "GPT-5.5", levels, "medium", True),
                       CodexModel("gpt-5.5-mini", "GPT-5.5 Mini", levels, "medium", False)), False)


def codex_plan_check(frame) -> None:
    """Usage and Spending with Check Codex now (#972). Codex is a stand-in
    that answers after two seconds, as a real one takes a moment."""
    import time
    from types import SimpleNamespace
    from thechatplace.providers.usage_sources import plan_checks
    from thechatplace.ui.usage_spending_dialog import UsageSpendingDialog

    def check():
        time.sleep(2)
        return "Codex usage report updated."
    sessions = SimpleNamespace(plan_check=lambda provider: check)
    frame._modal(UsageSpendingDialog(frame, frame._copy_usage_spending, frame._feedback,
                                     plan_checks=plan_checks(sessions)))


def _codex_dialog(name, frame, env) -> None:
    """Opens one of the probe's Codex dialogs (#467)."""
    import ui_probe
    getattr(ui_probe, name)(frame, env)()


def codex_delete_confirmation(frame, env) -> None:
    """A synthetic chat: exercise only the native confirmation's No path.
    Its message box is real while it's open, as Connected Tools' are: the
    probe's stand-in answers Yes at once, so the confirmation was never shown
    or read (#634 CI). Nothing is sent to Codex even if Yes were pressed."""
    import wx
    import wx._core
    from thechatplace.own_store import OwnSession
    record = OwnSession('orca-delete-preview', 'Codex deletion preview', str(env['tmp']),
                        provider='codex', started=True)
    frame.store.add(record)
    stand_in, work = wx.MessageBox, frame._codex_work
    wx.MessageBox = wx._core.MessageBox
    frame._codex_work = lambda action, done: None
    try:
        frame._delete_codex(record.to_info())
    finally:
        wx.MessageBox, frame._codex_work = stand_in, work
        frame._codex_deleting.discard(record.to_info().key)
        frame.store.remove(record.cli_session_id, provider='codex')


def codex_tools(frame, env, elsewhere: bool = False, empty: bool = False) -> None:
    """Connected Tools for a Codex chat started here (#596), over the window
    without opening a Codex chat in it, so the steps after still have the
    probe's sessions as they were. Its message boxes are real while it's
    open: Delete says, in one, which button makes a copy. ``elsewhere``: a
    chat started elsewhere, whose tools can't be turned off here. ``empty``:
    nothing set up in Codex, only The Chat Place's session tools (#746)."""
    from types import SimpleNamespace
    import wx
    import wx._core
    from thechatplace.providers.codex_tools import CodexTool
    from thechatplace.ui.codex_tools_host import CodexConnectedTools
    from thechatplace.ui.dialogs import ConnectedToolsDialog
    host = CodexConnectedTools(frame, SimpleNamespace(cli_session_id="codex-orca", is_own=False,
                                                      title="Codex review"))
    host.record = SimpleNamespace(cli_session_id="codex-orca", provider_options={})
    host.can_turn_off = not elsewhere
    row = (CodexTool("ccd_session_mgmt", "connected", off_for_chat=False, is_session_tools=True) if empty
           else CodexTool("project-notes", "connected", ("find_notes",), False))
    host.load = lambda done: done([row], "")
    stand_in = wx.MessageBox
    wx.MessageBox = wx._core.MessageBox
    try:
        frame._modal(ConnectedToolsDialog(frame, "Codex review", host))
    finally:
        wx.MessageBox = stand_in


def codex_tools_sign_in(frame, env) -> None:
    """Connected Tools' Sign In on a server that needs it, through the host's
    real path (#729's acceptance test): its sign-in question, Escape, the box
    that says so, and focus back on Sign In. Codex is a stand-in that answers
    with a sign-in address; nothing is opened. The boxes are real."""
    from types import SimpleNamespace
    import wx
    import wx._core
    from thechatplace.providers.codex_tools import CodexTool
    from thechatplace.ui.codex_tools_host import CodexConnectedTools
    from thechatplace.ui.dialogs import ConnectedToolsDialog

    class Codex:
        """The window, but Codex's sign-in answers at once."""
        def __getattr__(self, name):
            return getattr(frame, name)

        def _codex_work(self, action, done):
            wx.CallAfter(done, {"authorizationUrl": "https://notes.example/authorize?state=orca",
                                "loginId": "orca-login"}, False)
    host = CodexConnectedTools(Codex(), SimpleNamespace(cli_session_id="codex-orca", is_own=False,
                                                        title="Codex review"))
    host.load = lambda done: done([CodexTool("notes", "configured", off_for_chat=False,
                                             read_only=True)], "")
    stand_in = wx.MessageBox
    wx.MessageBox = wx._core.MessageBox
    try:
        frame._modal(ConnectedToolsDialog(frame, "Codex review", host))
    finally:
        wx.MessageBox = stand_in


def codex_queue(frame, env) -> None:
    """A Codex chat of the app's own that's working, with two messages queued
    (#526), on the reply before them. Codex is the probe's stand-in, which gives a
    queued message back as the real one does."""
    from dataclasses import replace
    import wx
    import ui_probe
    from thechatplace.providers.codex_input import CodexInput
    ui_probe.s_main_codex_owned(frame, env)
    frame.reply_text.SetValue("")
    info, runtime = frame._open, frame.sessions._providers["codex"].runtime
    now = {"state": replace(frame._codex_states[info.key], queued=(
        CodexInput("Run the unit tests next."), CodexInput("Then update the notes.")))}

    def take(record, index, expected):
        queued = now["state"].queued
        assert queued[index] is expected
        now["state"] = replace(now["state"], queued=queued[:index] + queued[index + 1:])
        wx.CallAfter(frame._on_owned_update, "codex", now["state"])
        return expected
    runtime.snapshot = lambda native: now["state"]
    runtime.take_queued = take
    frame._on_owned_update("codex", now["state"])
    frame._rebuild_chat_list()
    before = len(frame._visible_messages()) - 3
    if frame.chat_list.GetSelection() != before:  # opening the chat may land there: read once
        frame.chat_list.SetSelection(before)
    frame.chat_list.SetFocus()


def muse_queue(frame, env) -> None:
    """A Muse Code chat of the app's own at work, with two messages queued
    behind its turn (#701), on the reply before them."""
    import ui_probe
    ui_probe.s_main_muse_owned(frame, env, ("Run the unit tests next.", "Then update the notes."))
    frame.reply_text.SetValue("")
    before = len(frame._visible_messages()) - 3
    if frame.chat_list.GetSelection() != before:
        frame.chat_list.SetSelection(before)
    frame.chat_list.SetFocus()


def codex_turn_moves_on(frame, env, *replies, progress=(), outcome="inProgress") -> None:
    """The queued-message chat's turn goes on: what Codex has written."""
    from dataclasses import replace
    from thechatplace.sessions import IDLE, WORKING
    info, runtime = frame._open, frame.sessions._providers["codex"].runtime
    state = replace(runtime.snapshot(info.cli_session_id), replies=replies, progress=progress,
                    outcome=outcome, state=WORKING if outcome == "inProgress" else IDLE)
    runtime.snapshot = lambda native: state
    frame._on_owned_update("codex", state)


#: What Codex writes in codex_turn_moves_on.
CODEX_WRITES = (("first", "I'm reading the tests first."), ("answer", "All of them pass."))


def codex_wont_delete(frame, env) -> None:
    """Codex asked to delete a chat, with its answer kept back for
    codex-refuses. The question before it is real; nothing is deleted."""
    real_message_boxes(True)
    info = frame._current_info(frame._session_row_key())
    frame.store.update(info.cli_session_id, provider="codex", started=True)
    frame._codex_work = lambda action, done: env.update(codex_refuses=lambda: done(
        "Codex refused this, so nothing changed.", True))


def copilot_chat(frame, env) -> None:
    """A Copilot chat of the app's own (tools/ui_probe.py's made-up Copilot
    session), open in agent mode, with npm run lint allowed for it and Copilot
    asking to run npm test, as copilot_runtime reports a request. Copilot is a
    stand-in: nothing is run. The Chat Place's own record of the commands
    allowed for a chat (in the made-up app data folder) is real, so Allow for
    This Chat keeps npm test and Chat Permissions lists it."""
    import dataclasses
    from types import SimpleNamespace
    import wx
    import fake_env
    import ui_probe
    from thechatplace.own_store import OwnSession
    from thechatplace.providers import copilot_auto_store
    from thechatplace.providers.copilot_runtime import AGENT_MODE, CopilotChatState
    from thechatplace.sessions import IDLE, NEEDS_YOU, WORKING

    # The real message box from here on (these steps are last): the probe's
    # stand-in answers Yes at once, so Auto's warning would never be shown
    # or read, and Return couldn't take its default, No.
    import wx._core
    wx.MessageBox = wx._core.MessageBox
    # Opening it moves the focus to its messages, which Orca says.
    frame.session_list.SetFocus()
    ui_probe.s_main_copilot(frame, env, title=COPILOT_TITLE)
    info = frame._open
    native = info.cli_session_id
    record = OwnSession(native, info.title, info.cwd, provider="copilot", started=True)
    frame.store.add(record)
    copilot_auto_store.add(native, "npm run lint")
    request = ui_probe._copilot_request({
        "toolCallId": "call-1", "kind": "execute", "title": "Run the tests",
        "rawInput": {"command": "npm test",
                     "commands": [{"identifier": "npm test", "readOnly": False}]}})
    now = {"state": CopilotChatState(native, IDLE, "1", "completed", mode=AGENT_MODE)}
    allowed = set()

    def answer(_native, _request_id, _choice):
        # Copilot goes on with its turn, the request answered.
        now["state"] = dataclasses.replace(now["state"], state=WORKING, requests=())
        wx.CallAfter(frame._on_owned_update, "copilot", now["state"])

    def keep_allowed(_native, commands):
        allowed.clear()
        allowed.update(commands)

    # Warned about once, as if another chat then finished.
    warnings = ["1 other Copilot chat is running a turn or a program. Restarting Copilot ends "
                "them, and what they were doing isn't picked up again. Restart it anyway?"]

    frame.sessions._providers["copilot"].runtime = SimpleNamespace(
        known=lambda: [(native, info.cwd)], snapshot=lambda _native: now["state"],
        ready=lambda _native: True, adopt=lambda _native: None,
        prepare=lambda _native, _cwd: None, close=lambda: None,
        chat_candidate=lambda _native, _request_id: request.command,
        allowed_here=lambda _native: set(allowed), keep_allowed=keep_allowed, answer=answer,
        set_mode=lambda _native, mode: mode, set_auto=lambda _native, on: None,
        restart_warning=lambda _native: warnings.pop() if warnings else "",
        restart=lambda: True)
    frame._codex_states[info.key] = now["state"]
    frame.open_session(dataclasses.replace(record.to_info(), state=IDLE))
    fake_env.pump(lambda: frame._chat_loaded and not frame._reader_busy
                  and not frame._codex_preparing, timeout=10)
    # The row is the app's own from the next refresh (as
    # ui_probe.s_main_copilot_owned), which the Session and Chat menus' items go by.
    frame.refresh_sessions(force=True)
    fake_env.pump(lambda: not frame._snapshot_busy and frame._pending_refresh is None,
                  timeout=10)
    # Opened twice and refreshed, the messages were filled three times in
    # half a second with the focus in them, which no one opening a chat
    # does: Orca was often still on a row already replaced, and read none
    # (#579). So the focus goes there again now that they're settled, as
    # Ctrl+2 would, and Copilot asks in a step of its own ("copilot-asks").
    frame.session_list.SetFocus()
    fake_env.pump(lambda: False, timeout=0.3)
    frame.focus_messages()

    def asks():
        now["state"] = dataclasses.replace(now["state"], state=NEEDS_YOU, turn_id="2",
                                           outcome="inProgress", requests=(request,))
        frame._on_owned_update("copilot", now["state"])
    env["copilot_asks"] = asks


def refresh(frame) -> None:
    """The session list refreshed, as its timer does, wherever the focus is,
    and finished before the step's keys (#579): the messages, updated in
    place, must keep the row Orca is on."""
    import fake_env
    frame.refresh_sessions(force=True)
    fake_env.pump(lambda: not frame._snapshot_busy and frame._pending_refresh is None,
                  timeout=10)


def own_names(frame) -> None:
    """Every chat renamed by a step back to its own name."""
    for info in frame._snapshot.sessions:
        if info.key in frame.titles:
            frame.titles.set(info.key, "")
    refresh(frame)


def muse_device(frame, env) -> None:
    """Review a synthetic device code without starting Muse or a browser."""
    import ui_probe
    ui_probe.d_muse_login(frame, env)()


def muse_history(frame, env) -> None:
    """Switch to the in-memory Muse history probe without starting a host."""
    import ui_probe
    frame.focus_sessions()
    ui_probe.s_main_muse(frame, env)


def muse_outage(frame, env) -> None:
    """Keep the loaded Muse history and announce a safe history-read failure."""
    import ui_probe
    ui_probe.s_main_muse_unavailable(frame, env)


def muse_restore(frame, env) -> None:
    """Return to the original synthetic chat before the next Orca step."""
    import ui_probe
    frame.focus_sessions()
    ui_probe.s_main_muse_restore(frame, env)


def muse_empty(frame, env) -> None:
    """Explain a synthetic empty Muse catalog without starting a host."""
    import ui_probe
    ui_probe.s_main_muse_empty(frame, env)


def muse_new(frame, env) -> None:
    """New Session with Muse Code selected, its models, efforts and
    permission profiles listed from synthetic choices, as the visual probe
    shows it (#701)."""
    import wx
    import ui_probe
    wx.CallAfter(ui_probe.d_muse_new(frame, env))


def _agent_new_muse(frame, env) -> None:
    """New Agent Conversation with a new Muse Code chat, as the visual
    probe shows it (#701)."""
    import wx
    import ui_probe
    wx.CallAfter(ui_probe.d_agent_new_muse(frame, env))


def _muse_continue(frame, env) -> None:
    """Continue Here from a chat started in Muse Code, as the visual probe
    shows it (#701)."""
    import wx
    import ui_probe
    wx.CallAfter(ui_probe.d_muse_continue(frame, env))


def muse_approval(frame, env) -> None:
    """A Muse Code permission request in a chat started here: Allow Once,
    Deny or Not Yet, with the request read-only for review."""
    import wx
    from thechatplace.ui.dialogs import MuseApprovalDialog
    # As the window builds it from a 1.5.0 request (and as ui_probe's
    # surface is): the heading says what it would do and the tool, the box
    # holds the command (#701).
    dialog = MuseApprovalDialog(frame, "Muse probe chat",
                                "pytest -q tests/test_muse_execution.py",
                                '{"command": "pytest -q tests/test_muse_execution.py"}', "approval",
                                heading="Muse Code wants to run a command, using powershell")
    wx.CallAfter(frame._modal, dialog)


def muse_permissions(frame, env) -> None:
    """Chat Permissions for an owned Muse Code chat: its own mode, no kept
    rules, and how answering works."""
    import wx
    from thechatplace.own_store import OwnSession
    from thechatplace.ui.dialogs import ChatPermissionsDialog
    from thechatplace.ui.permission_hosts import MusePermissions
    record = OwnSession("orca-muse", "Muse probe chat",
                        str(env["folders"]["Scratch"]), provider="muse", started=True)
    host = MusePermissions(frame, record.to_info(), record)
    wx.CallAfter(frame._modal, ChatPermissionsDialog(frame, record.title, host))


def muse_mode_warning(profile):
    """Change Permission Mode's warning before ``profile``, exactly as the
    app shows it (CodexChats._confirm_muse_mode), for a Muse probe chat."""
    def open_warning(frame, env) -> None:
        import wx
        import wx._core

        def show():
            # The real message box while it's open: the probe's stand-in
            # answers Yes at once, so the warning would never be shown or
            # read, and Return couldn't take its default, No.
            stand_in = wx.MessageBox
            wx.MessageBox = wx._core.MessageBox
            try:
                frame._confirm_muse_mode("Muse probe chat", profile, "Ask me")
            finally:
                wx.MessageBox = stand_in
        wx.CallAfter(show)
    return open_warning


def muse_real_notice(frame, env) -> None:
    """Muse Code's sign-in notices in the real message box. The check answers
    from the background, so the box opens after the keys, not inside a
    trigger: the probe's stand-in would only record it, and Orca would hear
    nothing but "Checking Muse Code's sign-in"."""
    import wx
    import wx._core
    notice = frame._muse_notice

    def real(text, icon=wx.ICON_INFORMATION):
        stand_in = wx.MessageBox
        wx.MessageBox = wx._core.MessageBox
        try:
            return notice(text, icon)
        finally:
            wx.MessageBox = stand_in
    frame._muse_notice = real


def muse_question(frame, env, mode="single") -> None:
    """Actual question controls, not permission buttons posing as an answer."""
    import wx
    from thechatplace.ui.dialogs import MuseApprovalDialog
    questions = ({"id": "scope", "header": "Scope", "question": "Which synthetic checks?",
                  "selection": {"mode": mode},
                  "options": [{"label": "Focused tests"}, {"label": "All tests"}]},)
    dialog = MuseApprovalDialog(frame, "Muse probe chat", "Choose the checks", "",
                                "question", questions=questions)
    wx.CallAfter(frame._modal, dialog)


def muse_question_several(frame, env) -> None:
    """The same question, taking several answers."""
    muse_question(frame, env, mode="multiple")


def turn(frame, running: bool) -> None:
    """The open chat's turn started or over, as the session list's next read
    finds it: its status only, with nothing said for the turn itself, so
    anything a step hears is the list's."""
    import fake_env
    before = list(frame.session_list.GetStrings())
    session = frame._open_claude_id()
    if running:
        frame._runners[session] = fake_env.FakeRunner([], "", "", None)
    else:
        frame._runners.pop(session, None)
    frame.refresh_sessions()
    fake_env.pump(lambda: not frame._snapshot_busy and frame._pending_refresh is None,
                  timeout=10)
    if list(frame.session_list.GetStrings()) == before:
        raise RuntimeError("the turn didn't change the session list's rows")


#: What lets the chats held by "slow-load" be read, and the real reader.
_SLOW = {}


def slow_load(frame, slow: bool) -> None:
    """Chats take as long to read as the test says (#954): with ``slow``, no
    chat opened is read until the "slow-load-done" trigger."""
    import threading
    if not slow:
        frame.sessions.open_reader = _SLOW.pop("real")
        _SLOW.pop("gate").set()
        return
    gate, real = threading.Event(), frame.sessions.open_reader
    _SLOW.update(gate=gate, real=real)

    def open_reader(info):
        gate.wait(60)
        return real(info)
    frame.sessions.open_reader = open_reader


def agent_conversation(frame, env, there: bool) -> None:
    """The probe's agent conversation in the list, or, once it's been
    deleted, its members' chats out of it again."""
    import fake_env
    import ui_probe
    if there:
        ui_probe._agents_world(frame, env, pending=False)
    else:
        for native in ("probe-builder", "probe-review"):
            frame.store.remove(native)
        frame.refresh_sessions()
    fake_env.pump(lambda: not frame._snapshot_busy and frame._pending_refresh is None,
                  timeout=10)


def usage_credits(frame) -> None:
    """"Use usage credits?" (#722), asked as Send asks it, through the app's
    own ``_ask_overage``, then its answer said ("credits", "model" or
    "cancel"), so a step can check which button a key pressed."""
    answer = frame._ask_overage("Visual probe", "fable")
    frame._say(f"Usage credits answer: {answer}", force=True)


#: The neighbour's key, kept as it's hidden.
_ABOVE = {}


def above(frame, there: bool, yours_working: bool = False,
          soon: bool = True) -> None:
    """NEIGHBOUR out of the session list (hidden) or back in, and with
    ``yours_working``, Visual probe's row changed too (a turn running or
    not, the other way round from now, until it comes back), as the list's
    next read finds them (#954). ``soon``: about 0.6 s
    from now, so under a menu the step's keys open; else now, read before
    the step's keys."""
    import fake_env
    import wx

    def change():
        sessions = {info.title: info for info in frame._snapshot.sessions}
        if NEIGHBOUR in sessions:
            _ABOVE["key"] = sessions[NEIGHBOUR].key
        if there:
            frame.hidden.show(_ABOVE["key"])
        else:
            frame.hidden.hide(_ABOVE["key"])
        session = sessions["Visual probe"].cli_session_id
        if yours_working:
            # Its status the other way round, put back as NEIGHBOUR comes back.
            _ABOVE["runner"] = frame._runners.pop(session, None)
            if _ABOVE["runner"] is None:
                frame._runners[session] = fake_env.FakeRunner([], "", "", None)
        elif there and "runner" in _ABOVE:
            runner = _ABOVE.pop("runner")
            if runner is None:
                frame._runners.pop(session, None)
            else:
                frame._runners[session] = runner
        # Re-sorted, as F5 does: a list with the focus keeps its order
        # otherwise, and the chat would come back last, not above yours.
        # Not forced: that says the totals.
        frame.refresh_sessions(resort=True)
    if soon:
        wx.CallLater(600, change)
        return
    change()
    fake_env.pump(lambda: not frame._snapshot_busy and frame._pending_refresh is None,
                  timeout=10)


def grow_reply(frame, on: bool) -> None:
    """The open chat's last message, a reply being written, grows by a few
    pieces, each as a read of its history brings it; or is as it was."""
    import dataclasses
    message = frame._chat_messages[-1]
    if on:
        _GROWN["was"] = message
        frame._chat_still_writing = lambda: True
        for piece in ("One more thing.", "I counted", "the pineapples."):
            message = dataclasses.replace(message, text=f"{message.text}\n\n{piece}")
            frame._chat_messages[-1] = message
            frame._rebuild_chat_list()
        return
    del frame._chat_still_writing
    frame._chat_messages[-1] = _GROWN.pop("was")
    frame._rebuild_chat_list()


#: The reply before ``grow_reply``.
_GROWN: dict = {}


def express(frame, on: bool) -> None:
    """Express (#737) on or off, as View, Express does, and on, the chats'
    latest replies read before the step's keys."""
    import fake_env
    frame._express_set(on)
    fake_env.pump(lambda: not frame._snapshot_busy and frame._pending_refresh is None,
                  timeout=10)


def express_ages(frame) -> None:
    """Every chat in Express two hours older, about 0.6 s from now, under the
    menu the step's keys open, as a minute going by changes their rows."""
    import wx
    from unittest import mock
    from thechatplace import express as rows
    real = rows.row_text

    def change():
        with mock.patch.object(rows, "row_text", lambda row, fields, now, **how: real(
                row, fields, now + 2 * 60 * 60 * 1000, **how)):
            frame._express_fill()
    wx.CallLater(600, change)


def restore_express_chat(frame, env):
    """Restore the fixture chat hidden by Delete before the next session-list steps."""
    real_message_boxes(False)
    frame.hidden.show("local_a")
    frame._refresh_list_in_place()


def suggestion(frame) -> None:
    """The open chat's last reply came with a suggested next message (#474)."""
    frame._suggestions[frame._open_claude_id()] = "Write the script"
    frame._place_suggestion(sound=False)


def suggestion_done(frame) -> None:
    """Put things back as they were before ``suggestion``: no draft, no
    suggestion, and the focus on the message it started from."""
    frame._suggestions.clear()
    frame.reply_text.ChangeValue("")
    frame.chat_list.SetFocus()


#: The world ``serve`` is running on, for triggers that write a file back.
_WORLD: Optional[Path] = None


def reply_text(frame) -> None:
    """The reply box's text, written for a step's ``reply_is`` to read."""
    (_WORLD / "reply-text.value").write_text(frame.reply_text.GetValue(), encoding="utf-8")


def read_reply(world: Path) -> Optional[str]:
    """What's in the reply box now, asked of ``serve`` through its trigger,
    or None if it didn't answer within the step timeout."""
    value, done = world / "reply-text.value", world / "reply-text.done"
    value.unlink(missing_ok=True)
    done.unlink(missing_ok=True)
    (world / "reply-text.trigger").write_text("", encoding="utf-8")
    end = time.time() + STEP_TIMEOUT
    while not done.exists() and time.time() < end:
        time.sleep(0.1)
    return value.read_text("utf-8") if value.exists() else None


def filter_needs(frame, on: bool) -> None:
    """The list narrowed to chats that need you (on), or every chat but
    archived and hidden (off), as Filter Sessions and Clear Filter leave it,
    without saying anything: the step's F5 says it (#908)."""
    from thechatplace import session_filter as sf
    frame._apply_filter(sf.DEFAULT.with_cleared(sf.STATUS, {"working", "idle"}) if on
                        else sf.DEFAULT)


#: What each step's trigger does in ``serve`` (Step.trigger).
TRIGGERS = {
    "muse-real-notice": muse_real_notice,
    "muse-device": muse_device,
    "muse-history": muse_history,
    "muse-outage": muse_outage,
    "muse-restore": muse_restore,
    "muse-empty": muse_empty,
    "muse-new": muse_new,
    "agent-new-muse": lambda frame, env: _agent_new_muse(frame, env),
    "muse-continue": lambda frame, env: _muse_continue(frame, env),
    "muse-approval": muse_approval,
    "muse-question": muse_question,
    "muse-question-several": muse_question_several,
    "muse-permissions": muse_permissions,
    "muse-mode-auto-review": muse_mode_warning(":auto-review"),
    "muse-mode-unrestricted": muse_mode_warning(":unrestricted"),
    "reply-text": lambda frame, env: reply_text(frame),
    "filter-needs": lambda frame, env: filter_needs(frame, True),
    "filter-clear": lambda frame, env: filter_needs(frame, False),
    "agent-members-own": lambda frame, env: _codex_dialog("d_agent_members_own", frame, env),
    "suggestion": lambda frame, env: suggestion(frame),
    "topics": lambda frame, env: _open_topics_chat(frame, env),
    "suggestion-done": lambda frame, env: suggestion_done(frame),
    'local-file-links': lambda frame, env: _codex_dialog('d_local_file_links', frame, env),
    'openai-unpriced-confirm': lambda frame, env: _codex_dialog('d_openai_unpriced', frame, env),
    "usage-credits": lambda frame, env: usage_credits(frame),
    "question": lambda frame, env: ask_question(frame),
    "real-boxes": lambda frame, env: real_message_boxes(True),
    "stand-in-boxes": lambda frame, env: real_message_boxes(False),
    "question-checks": lambda frame, env: ask_question(
        frame, QUESTION_CHECKS, said="Before the release, some checks."),
    "elicitation": lambda frame, env: ask_elicitation(frame),
    "background": lambda frame, env: stop_background_task(frame),
    "codex-change-mode": lambda frame, env: _codex_dialog("d_codex_mode", frame, env),
    "codex-change-mode-plan": lambda frame, env: _codex_dialog("d_codex_mode_plan", frame, env),
    "codex-chat-options": lambda frame, env: _codex_dialog("d_codex_chat_options", frame, env),
    "chat-options": lambda frame, env: chat_options(frame),
    "sounds": lambda frame, env: frame.on_sounds(),
    "start-from": lambda frame, env: new_session_start_from(frame),
    "branch-in-use": lambda frame, env: new_session_start_from(frame, in_use=True),
    "codex-remembered": lambda frame, env: codex_remembered(frame, env),
    "codex-models-in": lambda frame, env: codex_models_in(frame),
    "codex-plan-check": lambda frame, env: codex_plan_check(frame),
    "codex-commands": lambda frame, env: _codex_dialog("d_codex_commands", frame, env),
    "codex-aside": lambda frame, env: _codex_dialog("d_codex_aside", frame, env),
    "codex-tools": codex_tools,
    "codex-tools-sign-in": codex_tools_sign_in,
    "codex-tool-approval": lambda frame, env: _codex_dialog("d_codex_tool_approval", frame, env),
    "codex-queue": lambda frame, env: codex_queue(frame, env),
    "muse-queue": lambda frame, env: muse_queue(frame, env),
    "codex-writes": lambda frame, env: codex_turn_moves_on(
        frame, env, CODEX_WRITES[0], progress=("first",)),
    "codex-answers": lambda frame, env: codex_turn_moves_on(
        frame, env, *CODEX_WRITES, progress=("first",), outcome="completed"),
    "codex-wont-delete": codex_wont_delete,
    "codex-refuses": lambda frame, env: env.pop("codex_refuses")(),
    "codex-tools-elsewhere": lambda frame, env: codex_tools(frame, env, elsewhere=True),
    "codex-tools-empty": lambda frame, env: codex_tools(frame, env, empty=True),
    "find-all": lambda frame, env: _codex_dialog("d_find_all", frame, env),
    "plan": lambda frame, env: ask_plan(frame),
    "codex-delete": codex_delete_confirmation,
    "copilot": copilot_chat,
    "copilot-asks": lambda frame, env: env.pop("copilot_asks")(),
    "refresh": lambda frame, env: refresh(frame),
    "own-names": lambda frame, env: own_names(frame),
    "turn-starts": lambda frame, env: turn(frame, True),
    "turn-ends": lambda frame, env: turn(frame, False),
    "slow-load": lambda frame, env: slow_load(frame, True),
    "slow-load-done": lambda frame, env: slow_load(frame, False),
    "agents": lambda frame, env: agent_conversation(frame, env, True),
    "agents-gone": lambda frame, env: agent_conversation(frame, env, False),
    "express-on": lambda frame, env: express(frame, True),
    "express-ages-soon": lambda frame, env: express_ages(frame),
    "above-goes-soon": lambda frame, env: above(frame, False),
    "above-goes-yours-changes-soon": lambda frame, env: above(frame, False, yours_working=True),
    "above-comes-soon": lambda frame, env: above(frame, True),
    "above-comes": lambda frame, env: above(frame, True, soon=False),
    "restore-express-chat": restore_express_chat,
    "reply-grows": lambda frame, env: grow_reply(frame, True),
    "reply-as-it-was": lambda frame, env: grow_reply(frame, False),
    "express-off": lambda frame, env: express(frame, False),
}


# -- Orca -----------------------------------------------------------------------------------

class OrcaLog:
    """What Orca spoke, read from its debug log as it grows."""

    def __init__(self, path: Path):
        self.path = path
        self.offset = 0

    def size(self) -> int:
        return self.path.stat().st_size if self.path.exists() else 0

    def mark(self) -> None:
        self.offset = self.size()

    def count_since(self, offset: int, needle: str) -> int:
        """How many times ``needle`` is in the log after ``offset``."""
        if not self.path.exists():
            return 0
        with self.path.open("rb") as log:
            log.seek(offset)
            return log.read().decode("utf-8", "replace").count(needle)

    def since_mark(self) -> List[str]:
        if not self.path.exists():
            return []
        with self.path.open("rb") as log:
            log.seek(self.offset)
            text = log.read().decode("utf-8", "replace")
        return [m.group(1) for m in _SPOKEN.finditer(text)]

    def wait_quiet(self, done, timeout: float = STEP_TIMEOUT,
                   settle: float = SETTLE) -> List[str]:
        """Speech since the mark, once ``done(speech)`` and Orca has been quiet
        for ``settle`` seconds, or at ``timeout``. Waiting for what a step
        expects, rather than for the first quiet, lets a slow runner take its
        time without the speech landing in the next step."""
        end = time.time() + timeout
        seen, quiet_since = [], time.time()
        while time.time() < end:
            now = self.since_mark()
            if len(now) != len(seen):
                seen, quiet_since = now, time.time()
            elif time.time() - quiet_since >= settle and done(seen):
                break
            time.sleep(0.1)
        return seen

    def modified(self) -> float:
        return self.path.stat().st_mtime if self.path.exists() else 0.0

    def wait_idle(self, quiet: float = TRIGGER_QUIET, timeout: float = STEP_TIMEOUT,
                  from_now: bool = True, clock=time.monotonic, sleep=time.sleep,
                  wall=time.time) -> bool:
        """Wait until the log hasn't grown for ``quiet`` seconds: Orca has
        taken every event the app sent before now off its queue. True then,
        False at ``timeout``. ``from_now``: the quiet is counted from now,
        for events that may still be on their way; otherwise from the log's
        last change, so an Orca already quiet doesn't wait at all.

        Orca 46 handles events in turn, and a key ahead of the ones before
        it. A text box's caret move, made while the box wasn't focused but
        handled after a Tab had focused it, made Orca take the box for its
        focus quietly (default.onCaretMoved asks whether the box is focused
        now, not when it moved), so the box's own focus event was then
        ignored and the box went unsaid (#754)."""
        end = clock() + timeout
        size = self.size()
        # The log's age is read once, against the wall clock its time is
        # kept in; the waiting itself is timed on ``clock``, which a change
        # to the system's time can't stretch.
        age = 0.0 if from_now else max(0.0, wall() - self.modified())
        since = clock() - age
        while True:
            if clock() - since >= quiet:
                return True
            if clock() >= end:
                return False
            sleep(0.05)
            now = self.size()
            if now != size:
                size, since = now, clock()


def orca_version() -> tuple:
    out = subprocess.run(["orca", "--version"], capture_output=True, text=True).stdout
    match = re.search(r"(\d+)\.(\d+)", out)
    return (int(match.group(1)), int(match.group(2))) if match else (0, 0)


def _our_orcas() -> List[int]:
    out = subprocess.run(["pgrep", "-u", str(os.getuid()), "-x", "orca"],
                         capture_output=True, text=True).stdout
    return [int(p) for p in out.split()]


def start_orca(log_path: Path) -> subprocess.Popen:
    if _our_orcas():
        raise SystemExit("Orca is already running as this user. Run this as another user "
                         "(the test VM has tcptest), so it can't take over your Orca.")
    out = log_path.with_name(log_path.name + ".out")
    orca = subprocess.Popen(["orca", "--debug-file", str(log_path)],
                            stdout=open(out, "w"), stderr=subprocess.STDOUT)
    end = time.time() + 30
    while time.time() < end:
        if log_path.exists() and "SPEECH OUTPUT" in log_path.read_text("utf-8", "replace"):
            return orca
        time.sleep(0.2)
    orca.kill()
    said = out.read_text("utf-8", "replace").strip()[-2000:]
    raise SystemExit("Orca didn't start speaking within 30 seconds. Is the accessibility "
                     "bus running? (orca_speech.sh starts one.)"
                     + (f"\nOrca said:\n{said}" if said else ""))


#: Keys xdotool can't send as themselves: it picked F10's Ctrl+Alt level
#: (switch to virtual terminal 10) on Ubuntu's keyboard map, so Orca heard
#: "left alt" and the app nothing. AT-SPI sends these by key code instead.
_KEYCODE_KEYS = {"F1", "F10"}


def _keycode(name: str) -> int:
    out = subprocess.run(["xmodmap", "-pke"], capture_output=True, text=True).stdout
    for line in out.splitlines():
        parts = line.split()
        if len(parts) > 3 and parts[3] == name:
            return int(parts[1])
    raise SystemExit(f"{name} isn't on this display's keyboard map")


def press(keys: List[str]) -> None:
    for key in keys:
        if key in _KEYCODE_KEYS:
            # The system Python, which has PyGObject; .venv may not.
            subprocess.run(["/usr/bin/python3", "-c",
                            "import sys, gi; gi.require_version('Atspi', '2.0'); "
                            "from gi.repository import Atspi; "
                            "Atspi.generate_keyboard_event(int(sys.argv[1]), None, "
                            "Atspi.KeySynthType.PRESSRELEASE)", str(_keycode(key))],
                           check=True)
        elif key.startswith("hold:"):
            held = key[len("hold:"):]
            subprocess.run(["xdotool", "keydown", held], check=True)
            try:
                time.sleep(1.2)  # X starts repeating after about two thirds of a second
            finally:
                subprocess.run(["xdotool", "keyup", held], check=True)
        else:
            subprocess.run(["xdotool", "key", key], check=True)
        time.sleep(0.3)


# -- the check ------------------------------------------------------------------------------

#: Reported as missing when a step's trigger failed or never ended: a step
#: that only refuses speech would otherwise pass with nothing having happened.
UNFINISHED = "(the step's trigger didn't finish; see the app's output)"


def said_count(needle: str, spoken: List[str]) -> int:
    """How many times ``needle`` was said in ``spoken`` (whitespace collapsed,
    case ignored), for ``Step.once``."""
    text = " ".join(" ".join(spoken).split()).casefold()
    return text.count(" ".join(needle.split()).casefold())


def not_once(step: "Step", spoken: List[str]) -> List[str]:
    """``step.once``'s phrases not said exactly once, each with its count."""
    return [f"{phrase!r} said {said_count(phrase, spoken)} times"
            for phrase in step.once if said_count(phrase, spoken) != 1]


def _found(needle: str, spoken: List[str]) -> bool:
    # Whitespace collapsed: a wrapped paragraph's label (WrappingText) has
    # line breaks wherever the font put them, which mustn't split a phrase.
    text = " ".join(" ".join(spoken).split()).casefold()
    return " ".join(needle.split()).casefold() in text


def run_steps(log: OrcaLog, steps: List[Step], version: tuple, record: bool,
              world: Path) -> List[dict]:
    results = []
    for index, step in enumerate(steps):
        expect = (step.expect + (step.expect_dbus if version >= (49, 0) else [])
                  + (step.expect_50 if version >= (50, 0) else []))

        def done(spoken, expect=expect, silent=step.silent):
            said = [s for s in spoken if s.casefold().rstrip(".") not in _KEY_ECHO]
            if silent:
                return False  # listen the whole SILENT_WAIT
            if expect and not record:
                return all(_found(e, said) for e in expect)
            return bool(spoken)
        if step.keys or step.trigger:
            log.mark()
        # The first step's speech is the app starting, from the mark made
        # before it was started.
        started, before = time.time(), log.size()
        settled = finished = True
        if step.trigger:
            done_file = world / f"{step.trigger}.done"
            done_file.unlink(missing_ok=True)
            (world / f"{step.trigger}.trigger").write_text("", encoding="utf-8")
            end = time.time() + STEP_TIMEOUT
            while step.after_trigger and not done_file.exists() and time.time() < end:
                time.sleep(0.1)
            finished = not step.after_trigger or done_file.exists()
        if step.keys:
            # No key until Orca has caught up with the app's events, as
            # anyone would have heard them by then (#754). After a trigger,
            # the quiet is counted from now, since its events may not have
            # reached Orca yet; otherwise from the log's last line, so an
            # Orca already quiet costs nothing.
            settled = log.wait_idle(from_now=step.after_trigger)
        press(step.keys)
        spoken = log.wait_quiet(done, timeout=(SILENT_WAIT if step.silent else START_TIMEOUT
                                               if index == 0 else STEP_TIMEOUT))
        reply = read_reply(world) if step.reply_is is not None else None
        took = time.time() - started
        said = [s for s in spoken if s.casefold().rstrip(".") not in _KEY_ECHO]
        missing = [] if record else [e for e in expect if not _found(e, said)]
        if not finished and not record:
            missing.append(UNFINISHED)
        refused = [] if record else [r for r in step.refuse if _found(r, said)]
        if step.silent and not record:
            # A letter Orca echoes as it's typed isn't the app saying anything.
            refused += [s for s in said if len(s.strip()) > 1]
        refused += [] if record else not_once(step, said)
        reply_ok = record or step.reply_is is None or reply == step.reply_is
        results.append({"step": step.name, "keys": step.keys, "spoken": said, "heard": spoken,
                         "missing": missing, "refused": refused,
                         "reply": reply, "reply_expected": step.reply_is,
                         # Keys pressed before Orca caught up prove nothing
                         # either way, so the step fails, saying why.
                         "passed": (not missing and not refused and reply_ok
                                    and (settled or record)),
                         "started": time.strftime("%H:%M:%S", time.localtime(started)),
                         "seconds": round(took, 1),
                         "corrected": log.count_since(before, CORRECTED),
                         "focus_kept": log.count_since(before, KEY_KEPT),
                         "settled": settled})
        # As it goes: a job that runs out of time keeps no report at the end.
        # The time it started finds the step in Orca's debug log (--keep).
        print(f"{index + 1}/{len(steps)} {'ok' if results[-1]['passed'] else 'FAIL'} "
              f"[{results[-1]['started']}, {took:.1f}s] "
              f"{step.name}: {' | '.join(said)[:200] or '(nothing)'}"
              + ("" if settled else f" ({UNSETTLED})"), flush=True)
    return results


def report(results: List[dict], version: tuple, record: bool) -> str:
    lines = [f"Orca {version[0]}.{version[1]}: what The Chat Place said, step by step", ""]
    for r in results:
        mark = "    " if record else ("ok  " if r["passed"] else "FAIL")
        keys = " ".join(r["keys"]) or "(start)"
        lines.append(f"{mark} {r['step']} [{keys}]: {' | '.join(r['spoken']) or '(nothing)'}")
        for m in r["missing"]:
            lines.append(f"       not said: {m!r}")
        for m in r["refused"]:
            lines.append(f"       said, and shouldn't be: {m!r}")
        if r.get("reply_expected") is not None and r.get("reply") != r["reply_expected"]:
            lines.append(f"       the reply box holds {r.get('reply')!r}, "
                         f"not {r['reply_expected']!r}: the keys didn't land there")
        if not r.get("settled", True):
            lines.append(f"       {UNSETTLED}")
    if not record:
        failed = sum(not r["passed"] for r in results)
        lines += ["", f"{len(results) - failed} of {len(results)} steps passed."]
    return "\n".join(lines)


def orca_corrections(text: str, results: List[dict],
                     ceiling: int = CORRECTIONS_CEILING) -> List[str]:
    """What tools/orca-customizations.py did in this run (Orca's debug log,
    ``text``): how often Orca 46 took a live object for dead and was put
    right, step by step, with a warning for any step over ``ceiling``, so a
    change that makes many more of them shows (#579)."""
    if LOADED not in text:
        return ["Orca's dead objects weren't corrected: newer Orca checks them itself, and "
                "Orca 46 needs tools/orca-customizations.py to have loaded."]
    lines = [f"Orca took a live object for dead {text.count(CORRECTED)} times, and was put "
             "right each time (tools/orca-customizations.py, #579). By step:"]
    for r in results:
        count = r.get("corrected", 0)
        if count:
            lines.append(f"  {count:5}  {r['step']}")
        if count > ceiling:
            lines.append(f"::warning::{r['step']}: Orca took {count} live objects for dead, "
                         f"more than the {ceiling} any step took in testing (#579). Did the "
                         "app start replacing more of its rows or windows?")
    return lines


def key_focus_kept(text: str, results: List[dict]) -> List[str]:
    """How often tools/orca-customizations.py kept Orca 46 from quietly
    moving its focus from a window to the control in it while handling a key
    (#751), and the failed steps it did so in. Most of its acts are Escape or
    Return closing a dialog, harmless either way, so a failed step named here
    is worth a look in Orca's log, not proof of this."""
    if KEY_LOADED not in text:
        return ["Orca's quiet focus moves on a key weren't stopped: later Orca doesn't make "
                "them, and Orca 46 needs tools/orca-customizations.py to have loaded."]
    lines = [f"Orca had a window for the focus while handling a key {text.count(KEY_KEPT)} "
             "times, and was kept from moving quietly to the control in it "
             "(tools/orca-customizations.py, #751)."]
    lines += [f"  {r['focus_kept']:5}  {r['step']} (failed)" for r in results
              if r.get("focus_kept") and not r.get("passed", True)]
    return lines


def check(args) -> int:
    for tool in ("orca", "xdotool"):
        if not shutil.which(tool):
            raise SystemExit(f"{tool} isn't installed (see this file's docstring).")
    if not os.environ.get("DISPLAY"):
        raise SystemExit("No display: run this through tools/orca_speech.sh.")
    work = Path(tempfile.mkdtemp(prefix="tcp-orca-"))
    # With --keep, the logs are written there from the start, so a run that
    # fails, crashes or runs out of time still leaves them.
    logs = Path(args.keep).resolve() if args.keep else work
    logs.mkdir(parents=True, exist_ok=True)
    log_path = Path(args.orca_log) if args.orca_log else logs / "orca-debug.log"
    app_log = logs / "app.log"
    version = orca_version()
    orca = start_orca(log_path)
    log = OrcaLog(log_path)
    log.mark()
    app = subprocess.Popen([sys.executable, str(Path(__file__)), "serve", "--root",
                            str(work / "world")], cwd=str(ROOT),
                           stdout=open(app_log, "w"), stderr=subprocess.STDOUT)
    try:
        results = run_steps(log, [s for s in STEPS if s.orca], version, record=args.record,
                            world=work / "world")
    finally:
        app.terminate()
        try:
            app.wait(10)
        except subprocess.TimeoutExpired:
            app.kill()
        orca.terminate()
        try:
            orca.wait(10)
        except subprocess.TimeoutExpired:
            orca.kill()
    text = report(results, version, args.record)
    print(text)
    debug_text = log_path.read_text("utf-8", "replace") if log_path.exists() else ""
    print("\n".join(orca_corrections(debug_text, results)))
    print("\n".join(key_focus_kept(debug_text, results)))
    if args.json:
        Path(args.json).write_text(json.dumps({"orca": list(version), "steps": results},
                                              indent=2), encoding="utf-8")
    if app.returncode not in (0, None, -15) and not args.record:
        print(f"\nThe app exited with {app.returncode}; its output is in {app_log}")
        # On a runner the file is gone with the job, so the end of it goes here.
        log = app_log.read_text(encoding="utf-8", errors="replace").splitlines()
        kept = [line for line in log if "-CRITICAL **" not in line and line.strip()]
        print("\n".join(kept[-60:]))
    return 0 if args.record or all(r["passed"] for r in results) else 1


def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    sub = parser.add_subparsers(dest="command", required=True)
    s = sub.add_parser("serve", help="run the app on made-up sessions (check starts it)")
    s.add_argument("--root", required=True)
    c = sub.add_parser("check", help="run the steps against Orca")
    c.add_argument("--record", action="store_true", help="report what was said, check nothing")
    c.add_argument("--json", help="save every step's speech here")
    c.add_argument("--orca-log", help="Orca's debug log (default: a temporary file)")
    c.add_argument("--keep", help="write Orca's debug log and the app's output here")
    args = parser.parse_args(argv)
    if args.command == "serve":
        return serve(Path(args.root))
    return check(args)


if __name__ == "__main__":
    sys.exit(main())
