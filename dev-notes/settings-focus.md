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
   (or OK, or Cancel), a tab key goes to the new page's first setting. From the tab strip, the
   focus stays on the strip. On a Mac the strip takes no focus, so it's always the page.
   `page_switch_step` decides which key is which. Lists shares it and already lands in the new
   kind's list.

## The path, per platform

- **Windows.** `show_page` sends the new page a `wx.ChildFocusEvent` for its first setting, then
  calls `SetSelection`, then focuses that setting.
  - wxMSW's `UpdateSelection` gives the new page the focus when it was in the old one.
  - A page (a scrolled panel) passes the focus to the control it last had, which it learns from
    that event. Without the event, a page visited before got the focus on its old control first,
    and a screen reader said it.
  - With the event, the only real focus move is to the first setting. The page is hidden when it
    gets the event, and nothing hidden has the focus.
  - The page is a property page named as its tab (`make_property_page`), so NVDA says
    "Reading property page" and then the setting, as in Internet Options.
  - From the strip, `UpdateSelection` leaves the focus on the strip. The strip says the new tab.
- **Linux (GTK).** The notebook doesn't move the focus itself. `show_page` focuses the first
  setting, or leaves the strip focused. Orca says the page tab and the setting.
- **Mac.** The strip isn't a Tab stop, so the page's first setting always gets the focus.

## Given up: strip first

Before this, a tab key on Windows focused the tab strip and then changed the page. To stop the old
tab being said, it first sent `TCM_SETCURSEL` (`platform_paths.tab_strip_select`). That changed
the native strip behind wx's own `m_selection`. It was safe only while nothing vetoed
`EVT_NOTEBOOK_PAGE_CHANGING`: a veto would have left the strip showing a tab whose page wasn't
shown. Going into the page needs none of that, so it's gone.

## Tests

- `tests/test_settings_focus.py` (Windows, shown):
  - every tab key from inside a page makes one focus move, to the new page's first setting, with
    the strip already showing the new tab;
  - from the strip, the focus stays on the strip.
- `tests/test_ui_hidden.py`: the order of telling the page, selecting it and focusing it, on each
  platform.
- `tests/test_mac_voiceover.py`: every tab, with VoiceOver's view of the focus.
- `tools/orca_speech.py`: what NVDA and Orca say for each step.
- `testing/settings-tabs-939.md`: the screen reader walk, compared with Internet Options.
