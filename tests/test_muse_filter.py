"""An empty session list's words when Filter Sessions leaves only Muse Code's
chats (#701, second review). Windowless: MainFrame's own methods, on a
stand-in window; test_muse_history_ui.py has the window's side."""
from types import SimpleNamespace

import pytest

pytest.importorskip("wx")

from test_session_filter import _info  # noqa: E402

from thechatplace import session_filter as sf  # noqa: E402
from thechatplace.ui.main_frame import MainFrame  # noqa: E402


def _filtered(enabled, found, cleared):
    """A window whose list shows no chat, with these AIs cleared."""
    window = SimpleNamespace(
        speech=SimpleNamespace(muse_enabled=enabled), _session_search="", _list_keys=[],
        _first_snapshot=False, _snapshot=SimpleNamespace(sessions=[]),
        sessions=SimpleNamespace(has_provider=lambda provider: found),
        _current_filter=lambda: sf.SessionFilter({sf.AI: frozenset(cleared)}),
        _muse_empty_view_message=lambda: "about Muse Code")
    window._muse_only_filter = lambda: MainFrame._muse_only_filter(window)
    return window


OTHERS = {ai for ai, _name in sf.KNOWN_AIS if ai != "muse"}


def test_with_muse_code_off_an_empty_list_says_what_the_filter_hides():
    """Clearing Claude, Codex and Copilot hides your chats. Muse Code being
    a preview you haven't turned on isn't why."""
    window = _filtered(False, False, OTHERS)
    context = sf.Context(sessions=[_info("a")])
    said = MainFrame._empty_list_text(window, context)
    assert "Muse Code's chats are a preview" not in said and said != "about Muse Code"
    assert said.startswith("No chats match") and "Clear Filter" in said
    assert MainFrame._no_session_line(window) != "about Muse Code"


@pytest.mark.parametrize("enabled, found", [
    (True, True), (True, False),
    (False, True)])  # just turned off: listed until the restart
def test_with_muse_code_on_its_own_filter_says_why_none_are_listed(enabled, found):
    window = _filtered(enabled, found, OTHERS)
    assert MainFrame._empty_list_text(window, sf.Context()) == "about Muse Code"
    assert not MainFrame._muse_only_filter(_filtered(enabled, found, {"claude"}))
