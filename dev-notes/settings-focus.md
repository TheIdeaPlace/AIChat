# Settings' focus: one design (#939)

Where focus starts in Settings, and where it goes when the tab changes, had six or more local
fixes while Settings moved into tabs. This note records the design they add up to, and the path
the focus takes on each platform. A bug in it means changing this design, not adding another
special case.

## The design

1. **One start control.** `SettingsDialog._start_control` picks it: the `focus` setting asked for,
   else the first setting of the `page` asked for, else Speech's Announcements. `__init__` focuses
   it before the dialog shows.
2. **One settle, on first activation.** `_on_activate` runs `_settle_focus` once, through
   `CallAfter`. It corrects focus only where the toolkit left it: nowhere, the dialog, the notebook,
   a page, or another window. It does nothing once a key has been pressed or the tab has changed,
   so a click on a setting, or a tab you've moved to, stays put.
3. **Tab keys go into the page** (`show_page`), as a Windows property sheet's do. From a setting
   (or OK, or Cancel), a tab key goes to the new page's first setting. On Windows, from the tab
   strip, the focus stays on the strip. On Linux and a Mac it's always the page.
   `page_switch_step` decides which key is which. Lists shares it and already lands in the new
   kind's list.

## The path, per platform

- **Windows.** When the tab changes, `show_page` sends the new page a `wx.ChildFocusEvent` for its
  first setting, then calls `SetSelection`, then focuses that setting.
  - wxMSW's `UpdateSelection` gives the new page the focus when it was in the old one.
  - A page (a scrolled panel) passes the focus to the control it last had, which it learns from
    that event. Without the event, a page visited before got the focus on its old control first,
    and a screen reader said it.
  - With the event, the only real focus move is to the first setting. The focus is still in the
    old page when the event comes.
  - wxMSW moves the focus a moment before the strip itself shows the new tab (`TabCtrl_SetCurSel`
    comes after `UpdateSelection`). NVDA reads the page's own name, "Reading property page", so
    the old tab isn't said. Measured in the test VM with NVDA and JAWS.
  - The page is a property page named as its tab (`make_property_page`), so NVDA says
    "Reading property page" and then the setting, as in Internet Options. JAWS says the setting
    alone.
  - From the strip, `UpdateSelection` leaves the focus on the strip. The strip says the new tab.
- **Linux (GTK).** GtkNotebook, switching pages while a page has the focus, gives it to the
  control the new page last had, or else its first. So `show_page` takes the focus off
  (`gtk_a11y.clear_focus`), and GtkNotebook then leaves it alone. Then it focuses the first
  setting. A tab key on the strip goes into the page too: the Orca step showed it going in even
  when the strip was tested for, and wxGTK's `FindFocus` doesn't report the strip. Orca says the
  page tab and the setting. The Orca steps revisit pages to check for the old control.
- **Mac.** The strip isn't a Tab stop, so the page's first setting always gets the focus.

## Given up: strip first

Before this, a tab key on Windows focused the tab strip and then changed the page. To stop the old
tab being said, it first sent `TCM_SETCURSEL` (`platform_paths.tab_strip_select`). That changed
the native strip behind wx's own `m_selection`. It was safe only while nothing vetoed
`EVT_NOTEBOOK_PAGE_CHANGING`: a veto would have left the strip showing a tab whose page wasn't
shown. Going into the page needs none of that, so it's gone.

## Access keys

The decision on #939: a letter need only be different on its own tab, and only the tab showing
answers it. Each tab has its own letter too, as a property sheet's tabs do, and it works from any
tab, landing in the page as Ctrl+Tab does.

| Tab | Tab's letter | Settings' letters |
| --- | --- | --- |
| Speech | S | W (Announce when any), M (own messages), E (Speech engine), T (Speaking rate), N (Windows notifications) |
| Reading | R | P (formatted page), W (whole message), M (Mark changed lines) |
| Chats | H (C as GTK's Cancel) | F (Recent folders), E (Clear Recent Folders), X (Codex), I (Copilot), G (agent conversations), Y (History retention) |
| Claude | L | T (Turn on Remote Control), K (task list) |
| API Credits | A | N (say each send), B (Ask before), V (Give the cost) |
| Updates | U | D (Check for updates), T (Tell me when) |

Six settings changed letter, because a tab's letter works on every tab: Announce when any (A to
W), Speaking rate (R to T), Mark changed lines (H to M), Clear Recent Folders (L to E), Turn on
Remote Control (U to T) and say each send (S to N).

- **Windows.** The dialog manager would find a letter on a hidden tab's control, and wouldn't
  know a tab's letter, so `SettingsDialog._access_key` answers every letter itself, from
  `_access_key_targets` (a label's letter belongs to the control after it). One control: a check
  box changes, a radio button is chosen, a button is pressed, anything else gets the focus. Several
  on the showing tab (none today, but allowed): each press moves the focus to the next of them and
  changes nothing, as Windows' dialog keys do with duplicates; a tab's letter among them is one
  stop. A letter only on hidden tabs is dropped (`_hidden_access_key`).
- **Linux.** GTK only answers mnemonics of widgets on screen, and moves between duplicates itself,
  so Settings answers only the tabs' letters there.
- **Mac.** No access keys; the tabs show their plain names.

## Tests

- `tests/test_settings_focus.py` (Windows, shown):
  - every tab key from inside a page, revisits included, makes one focus move, to the new page's
    first setting, and the strip then shows the new tab;
  - from the strip, the focus stays on the strip.
- `tests/test_linux.py`: Orca reads Reading's first check box by its own name, not its group's.
- `tests/test_ui_hidden.py`: the order of telling the page, selecting it and focusing it, on each
  platform; tabs' letters, a setting's letter on its own tab only, moving between duplicates, and
  each tab's letters different (`SETTINGS_SAME_TAB_DUPLICATES`, `SETTINGS_SHARED_LETTERS`).
- `tests/test_mac_voiceover.py`: every tab, with VoiceOver's view of the focus.
- `tools/orca_speech.py`: what NVDA and Orca say for each step.
- `testing/settings-tabs-939.md`: the screen reader walk, compared with Internet Options.
