"""The main window's access keys table (#795), checked without wx."""
import pytest

from thechatplace import window_keys
from thechatplace.window_keys import EXPRESS, NO_CHAT, OWN, READ_ONLY

def test_the_table_has_each_letter_once_but_i_which_is_two_buttons_never_shown_together():
    letters = [key.letter for key in window_keys.KEYS]
    assert set(letters) == set("lmydpoinera") == window_keys.LETTERS
    assert sorted(l for l in letters if letters.count(l) > 1) == ["i", "i"]
    assert [k.control for k in window_keys.entries("I")] == ["attach_btn", "reply_claude_btn"]
    assert window_keys.entries("q") == ()


def test_no_letter_is_a_menus():
    from thechatplace import commands
    menus = {commands.access_key(m.label) for m in commands.MENU_BAR}
    assert menus == set("fscvth")
    assert not menus & window_keys.LETTERS


@pytest.mark.parametrize("code, alt, ctrl, shift, windows, letter", [
    (ord("L"), True, False, False, True, "l"),
    (ord("L"), True, False, False, False, "l"),
    (ord("L"), True, False, True, True, "l"),      # Alt+Shift, as any Windows dialog
    (ord("L"), True, False, True, False, None),    # but not GTK's
    (ord("L"), True, True, False, True, None),     # Ctrl+Alt is AltGr
    (ord("L"), False, False, False, True, None),   # typing
    (ord("F"), True, False, False, True, None),    # the File menu's
    (ord("X"), True, False, False, True, None),    # the reply box's own Alt+X
    (ord("7"), True, False, False, True, None),
    (13, True, False, False, True, None),          # Alt+Enter, Properties
    (32, True, False, False, True, None),          # Alt+Space, the window's menu
    (315, True, False, False, True, None),         # an arrow (WXK_UP)
])
def test_which_keys_are_the_windows(code, alt, ctrl, shift, windows, letter):
    assert window_keys.letter_for(code, alt, ctrl, shift, windows) == letter


def test_the_shortcuts_list_has_every_key_but_not_on_a_mac():
    from thechatplace import ui_text
    group = dict(ui_text.SHORTCUTS)[ui_text.ACCESS_KEYS_GROUP]
    listed = "".join(key for key, _ in group).lower()
    for letter in window_keys.LETTERS:
        assert f"alt+{letter}" in listed, letter
    windows = ui_text.shortcuts_text(platform="win32")
    assert ui_text.ACCESS_KEYS_GROUP in windows and "Alt+L:" in windows
    mac = ui_text.shortcuts_text(platform="darwin")
    assert ui_text.ACCESS_KEYS_GROUP not in mac and "Option+L" not in mac
    assert ui_text.ACCESS_KEYS_GROUP not in ui_text.shortcuts_html(platform="darwin")
    # The published pages, for every platform, keep it.
    assert ui_text.ACCESS_KEYS_GROUP in ui_text.shortcuts_text(platform="all")


def test_what_a_key_with_nothing_to_act_on_says():
    said = "This chat has no reply box."
    reason = window_keys.reason
    for letter in "ydpoie":
        assert reason(letter, NO_CHAT, said) == "No session loaded."
    assert reason("y", EXPRESS, said).startswith("Express has no reply box.")
    assert reason("d", EXPRESS, said).startswith("Express has no reply box.")
    assert reason("p", EXPRESS, said).startswith("No chat is open. Press Enter")
    for letter in "ydpo":
        assert reason(letter, READ_ONLY, said) == said
    assert reason("i", READ_ONLY, said) == "Open in Claude isn't available for this chat."
    assert reason("e", READ_ONLY, said) == "Continue Here isn't available for this chat."
    assert reason("e", OWN, said) == "Continue Here isn't available for this chat."
    assert reason("d", OWN, said) == "Send isn't available for this chat."
