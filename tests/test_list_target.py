"""The chat a menu command acts on (thechatplace/list_target.py), with no window:
every path the review of bld04's first commits traced, on a fake clock."""
import pytest

from thechatplace.list_target import WX_MENU_MAX_S, CommandTarget


class Clock:
    def __init__(self):
        self.now = 1000.0

    def __call__(self):
        return self.now


def windows():
    return CommandTarget(watch_wx=False, clock=Clock())


def linux():
    clock = Clock()
    return CommandTarget(watch_wx=True, clock=clock), clock


def test_nothing_captured_ends_nothing():
    t = windows()
    assert not t.active and t.tick(False, True) is None and not t.command_running(False)


def test_menu_bar_drop_down_command_then_the_tick():
    """Alt+V (menu mode, then the drop-down), your chat goes, W chosen."""
    t = windows()
    t.menu_mode_started("c", menu_mode_on=True)
    t.wx_menu_opened("d", menu_mode_on=True)   # rows moved; the drop-down keeps "c"
    assert t.key == "c"
    assert t.tick(True, True) is None          # still in the menus
    assert not t.command_running(True)
    t.wx_menu_closed()
    assert t.command_running(False)            # menu mode over: the command runs
    assert t.key == "c"
    assert t.tick(False, True) is True and not t.active


def test_a_late_menu_start_event_keeps_the_first_capture():
    t = windows()
    t.wx_menu_opened("c", menu_mode_on=True)   # wx's open seen first
    t.menu_mode_started("d", menu_mode_on=True)
    assert t.key == "c" and t.real


def test_a_shortcut_key_alone_is_not_a_real_menu():
    t = windows()
    t.wx_menu_opened("c", menu_mode_on=False)
    assert t.active and not t.real and not t.command_running(False)
    assert t.tick(False, True) is False        # ended; no held row to write
    t.wx_menu_closed()                         # its late close: nothing left


def test_a_dialog_the_command_opens_keeps_the_capture():
    """A command that asks first: the chat goes under the dialog; after Yes
    the command still acts on yours (bld04's review, finding 3)."""
    t = windows()
    t.wx_menu_opened("c", menu_mode_on=False)  # Ctrl+Delete, say
    assert t.tick(False, ready=False) is None  # the dialog is up
    assert t.tick(False, ready=False) is None
    assert t.key == "c"
    assert t.tick(False, ready=True) is False  # the command has returned


def test_a_capture_that_outlives_its_menu_is_replaced_by_the_next():
    """A shortcut key whose menu-close never came, then Alt+V on another row
    (bld04's review, finding 2). On Windows the close isn't waited for: the
    tick after the command ends the capture, and the next menu captures afresh."""
    t = windows()
    t.wx_menu_opened("a", menu_mode_on=False)
    assert t.tick(False, True) is False
    t.menu_mode_started("b", menu_mode_on=True)
    assert t.key == "b"


def test_where_wx_menus_are_counted_arrowing_ends_a_stale_capture():
    t, _ = linux()
    t.wx_menu_opened("a", menu_mode_on=False)   # its close never comes
    assert t.tick(False, True) is None
    t.moved_to("b")                              # you arrowed: no menu is open
    t.wx_menu_opened("b", menu_mode_on=False)
    assert t.key == "b"


def test_arrowing_to_another_row_ends_a_capture():
    t = windows()
    t.wx_menu_opened("a", menu_mode_on=False)
    t.moved_to("a")
    assert t.active
    t.moved_to("b")
    assert not t.active and t.key is None


def test_a_context_menu():
    t = windows()
    t.popup(True, "c", menu_mode_on=False)
    t.menu_mode_started("d", menu_mode_on=True)   # its menu mode
    assert t.key == "c" and t.real
    assert not t.command_running(True)             # the menu is up
    assert t.tick(False, True) is None             # PopupMenu hasn't returned
    # Its command runs inside PopupMenu with menu mode off: an update now
    # writes the held row (the review of c90c8245, finding 1).
    assert t.command_running(False)
    t.wrote()
    assert not t.command_running(False)            # once
    t.popup(False)
    assert t.tick(False, True) is False            # written already


def test_the_held_row_is_written_once_after_a_real_menu():
    t = windows()
    t.menu_mode_started("c", menu_mode_on=True)
    assert t.command_running(False)
    t.wrote()
    assert not t.command_running(False)            # a streamed piece next holds as usual
    assert t.tick(False, True) is False


def test_a_menu_starting_after_the_last_ended_captures_afresh():
    """Escape, then Alt+F before the tick (the review of c90c8245, finding 4)."""
    t = windows()
    t.menu_mode_started("a", menu_mode_on=True)
    t.menu_mode_ended()
    t.wx_menu_opened("x", menu_mode_on=True)       # Alt+F: a drop-down, in menu mode
    assert t.key == "x"
    t.menu_mode_started("y", menu_mode_on=True)    # its late menu-start event
    assert t.key == "x"


def test_wx_menus_keep_it_where_menu_mode_cant_be_read():
    t, clock = linux()
    t.wx_menu_opened("c", menu_mode_on=False)
    assert t.tick(False, True) is None             # the menu is open
    t.wx_menu_opened("d", menu_mode_on=False)      # a submenu
    t.wx_menu_closed()
    assert t.tick(False, True) is None and t.key == "c"
    t.wx_menu_closed()
    assert t.tick(False, True) is False


def test_the_failsafe_for_a_close_that_never_came():
    t, clock = linux()
    t.wx_menu_opened("c", menu_mode_on=False)
    clock.now += WX_MENU_MAX_S - 1
    assert t.tick(False, True) is None
    clock.now += 2
    assert t.tick(False, True) is False and not t.active


def test_an_owed_write_carries_into_the_next_capture():
    """A real menu, Escape, then a shortcut key before the tick: the held row
    still gets written (the review of 542b00be, finding 2)."""
    t = windows()
    t.menu_mode_started("c", menu_mode_on=True)
    t.menu_mode_ended()
    t.wx_menu_opened("c", menu_mode_on=False)
    assert t.tick(False, True) is True


def test_menu_mode_of_another_window_doesnt_make_a_shortcut_real():
    t = windows()
    t.wx_menu_opened("c", menu_mode_on=False)
    assert t.tick(True, True) is None      # some menu of the thread's is up
    assert t.tick(False, True) is False    # nothing owed


def test_a_carried_write_doesnt_let_a_shortcut_capture_host_a_drop_down():
    """Real menu, Escape, a shortcut key, then Alt+F, all before a tick: Alt+F
    captures afresh, and the write is still made once."""
    t = windows()
    t.menu_mode_started("a", menu_mode_on=True)
    t.menu_mode_ended()
    t.wx_menu_opened("a", menu_mode_on=False)    # the shortcut key: owes the write
    t.wx_menu_opened("x", menu_mode_on=True)     # Alt+F
    assert t.key == "x"


def mac():
    clock = Clock()
    return CommandTarget(watch_wx=False, clock=clock, grace_s=0.3), clock


def test_a_macs_tick_before_the_menus_command_keeps_the_chat():
    """The menu closed, and the list's tick came before its command (#826):
    still your chat, until a moment after."""
    t, clock = mac()
    t.wx_menu_opened("c", menu_mode_on=False)
    assert t.tick(False, True) is None     # said it's opening, not yet tracked
    clock.now += 0.1
    assert t.tick(True, True) is None
    clock.now += 5                         # open for a while
    assert t.tick(True, True) is None
    clock.now += 0.05
    assert t.tick(False, True) is None and t.key == "c"   # closed: the command is to come
    clock.now += 0.31
    assert t.tick(False, True) is not None and not t.active


def test_a_macs_next_menu_in_that_moment_captures_afresh():
    t, clock = mac()
    t.wx_menu_opened("c", menu_mode_on=False)
    t.real = True                          # seen open (the list's tick says so)
    assert t.tick(True, True) is None
    clock.now += 0.05
    assert t.tick(False, True) is None
    t.wx_menu_opened("d", menu_mode_on=False)
    assert t.key == "d"


def test_a_macs_dialog_outlasting_that_moment_ends_it_as_it_closes():
    t, clock = mac()
    t.wx_menu_opened("c", menu_mode_on=False)
    clock.now += 10
    assert t.tick(False, False) is None and t.key == "c"
    assert t.tick(False, True) is None and t.key == "c"   # its time starts now
    clock.now += 0.31
    assert t.tick(False, True) is not None and not t.active


@pytest.mark.parametrize("seen_open", [True, False])
def test_a_macs_stall_longer_than_that_moment_keeps_the_chat(seen_open):
    """The app was busy as the menu closed, or before it was tracked, so the
    next tick comes late: the command is still to come (#954)."""
    t, clock = mac()
    t.wx_menu_opened("c", menu_mode_on=False)
    if seen_open:
        assert t.tick(True, True) is None
    clock.now += 2
    assert t.tick(False, True) is None and t.key == "c"
    clock.now += 0.29
    assert t.tick(False, True) is None and t.key == "c"
    clock.now += 0.02
    assert t.tick(False, True) is not None and not t.active
