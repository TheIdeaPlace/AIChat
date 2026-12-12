"""The menu hold's state machine (listcontrol/hold.py), with no window: every
path bld02's acceptance test and review found, on a fake clock."""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from listcontrol.hold import IDLE, MENU, MENU_HOLD_MAX_S, MenuHold  # noqa: E402


class Clock:
    def __init__(self):
        self.now = 1000.0

    def __call__(self):
        return self.now


def hold():
    clock = Clock()
    return MenuHold(clock), clock


def test_idle_holds_nothing_and_ticks_release_nothing():
    h, _ = hold()
    assert not h.holding and h.tick() is None and h.dialog_took_focus() is None


def test_menu_bar_drop_down_then_escape_then_escape():
    """bld02 step 18: Alt+V opens a drop-down; the first Escape closes it but
    leaves the menu bar; only the second leaves menu mode."""
    h, _ = hold()
    h.menu_mode(True)
    h.menu_opened()
    h.menu_closed()            # first Escape: drop-down closed
    assert h.tick() is None and h.holding   # still in the menu bar
    h.menu_mode(False)         # second Escape
    release = h.tick()
    assert release is not None and release.write_held and h.state == IDLE


def test_f10_then_escape_with_no_drop_down():
    """bld02: F10, Escape never wrote the held row."""
    h, _ = hold()
    h.menu_mode(True)
    assert h.holding
    h.menu_mode(False)
    assert h.tick().write_held


def test_a_command_from_the_menu_is_still_held_until_the_tick():
    """The command runs after menu mode ends and before the tick: its own
    update must still be held, to be written once with what waited (review
    findings 2 and 5)."""
    h, _ = hold()
    h.menu_mode(True)
    h.menu_opened()
    h.menu_closed()
    h.menu_mode(False)         # a command chosen: menu mode over, WM_COMMAND posted
    assert h.holding           # the command's update arrives now: held
    assert h.tick().write_held


def test_an_accelerator_alone_releases_without_writing_the_held_row():
    """Windows announces an accelerator as a menu opening (WM_INITMENUPOPUP);
    no menu was shown, so a held row stays held (review finding 3)."""
    h, _ = hold()
    h.menu_opened()
    assert h.holding and h.tick() is None
    h.menu_closed()
    release = h.tick()
    assert release is not None and not release.write_held


def test_an_accelerator_that_opens_a_dialog_releases_under_it():
    h, _ = hold()
    h.menu_opened()            # Ctrl+D: its menu-open; the close comes after the dialog
    release = h.dialog_took_focus()
    assert release is not None and not release.write_held and h.state == IDLE
    h.menu_closed()            # the late close does nothing
    assert h.tick() is None and not h.holding


def test_a_context_menu_is_a_real_menu():
    h, _ = hold()
    h.popup(True)
    h.popup(False)
    assert h.tick().write_held


def test_the_clock_starts_again_with_each_hold():
    """Review finding 1: a stale start time made a later menu's hold expire
    at once."""
    h, clock = hold()
    h.menu_opened()
    h.menu_closed()
    h.tick()
    clock.now += MENU_HOLD_MAX_S * 3
    h.menu_mode(True)
    h.menu_opened()
    assert h.holding and h.tick() is None


def test_the_failsafe_lets_a_lost_close_go():
    h, clock = hold()
    h.menu_opened()
    clock.now += MENU_HOLD_MAX_S + 1
    release = h.tick()
    assert release is not None and release.why == "failsafe" and h.state == IDLE


def test_nested_menus_wait_for_the_last():
    h, _ = hold()
    h.menu_mode(True)
    h.menu_opened()
    h.menu_opened()            # a submenu
    h.menu_closed()
    assert h.tick() is None    # menu mode on: the menu bar's still open
    h.menu_closed()
    assert h.tick() is None
    h.menu_mode(False)         # Windows says no menu is open: that's the end
    assert h.tick() is not None


def test_a_context_menu_opened_by_an_accelerator_releases_when_it_returns():
    """Review of d4383249, finding 1: Ctrl+M's own menu-open is still counted
    when the popup it opened has returned."""
    h, _ = hold()
    h.menu_opened()            # Ctrl+M's accelerator
    h.popup(True)
    h.menu_opened()            # wx's for the popup itself
    h.menu_closed()
    h.popup(False)
    release = h.tick()
    assert release is not None and release.write_held
    h.menu_closed()            # the accelerator's late close
    assert h.tick() is None and not h.holding


def test_no_failsafe_while_a_menu_is_really_open():
    """Review finding 5: sixty seconds in the menu bar keeps holding."""
    h, clock = hold()
    h.menu_mode(True)
    clock.now += MENU_HOLD_MAX_S * 2
    assert h.tick() is None and h.holding
    h.menu_mode(False)
    assert h.tick().write_held


def test_a_late_menu_start_after_a_release_holds_again_and_lets_go():
    h, _ = hold()
    h.menu_mode(True)
    h.menu_mode(False)
    assert h.tick() is not None
    h.menu_mode(True)          # a hook event delivered late
    assert h.holding
    h.menu_mode(False)
    assert h.tick() is not None and not h.holding


def test_state_names():
    h, _ = hold()
    assert h.state == IDLE
    h.menu_opened()
    assert h.state == MENU


def test_real_is_a_menu_whose_release_writes_the_held_row():
    """``real``: a menu command's own update can write the held row once,
    rather than leaving it to the release just after (bld03's step 22)."""
    h, _ = hold()
    assert not h.real
    h.menu_opened()            # an accelerator's menu-open alone
    assert not h.real
    h.menu_mode(True)
    assert h.real
    h.menu_mode(False)
    assert h.real              # the command runs before the tick
    h.tick()
    assert not h.real
    h.popup(True)
    assert h.real
    h.popup(False)
    h.tick()
    assert not h.real
