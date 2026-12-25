"""A Muse Code chat in Express (#701): its row keeps the latest reply as well
as the newest line, as a Codex chat's does, so Links (Ctrl+L), Lists, Code
Blocks, Shift+Enter and Ctrl+C find a reply there instead of saying it has
none. Synthetic messages only; no Muse Code process."""
from types import SimpleNamespace

from thechatplace.providers.muse import MuseProvider
from thechatplace.transcript import ASSISTANT, TOOL, USER
from thechatplace.ui_text import last_message_line, reply_line


def _message(kind, text, label=""):
    return SimpleNamespace(kind=kind, text=text, label=label or kind)


def _row(provider, ident, messages):
    provider._remember(ident, SimpleNamespace(messages=messages))
    session = SimpleNamespace(cli_session_id=ident, last_message="", last_reply="")
    provider.cached_last_messages([session])
    return session


def test_a_read_chat_keeps_its_latest_reply_for_express():
    provider = MuseProvider(connection=object())
    reply = "See [the guide](https://example.com/guide) and run `pytest -q`."
    session = _row(provider, "muse-1", [
        _message(USER, "Where is the guide?"),
        _message(ASSISTANT, reply, "Muse Code"),
    ])
    assert session.last_message == last_message_line("Muse Code", reply)
    assert session.last_reply == reply_line(reply)


def test_your_own_message_after_the_reply_isn_t_the_reply():
    """The newest line can be yours; the latest reply is still the reply."""
    provider = MuseProvider(connection=object())
    session = _row(provider, "muse-2", [
        _message(ASSISTANT, "The build passed.", "Muse Code"),
        _message(TOOL, "pytest -q"),
        _message(USER, "Thanks, and now the docs?"),
    ])
    assert session.last_message == last_message_line(USER, "Thanks, and now the docs?")
    assert session.last_reply == reply_line("The build passed.")


def test_a_chat_with_no_reply_has_none():
    provider = MuseProvider(connection=object())
    session = _row(provider, "muse-3", [_message(USER, "Hello?")])
    assert session.last_reply == ""


def test_a_chat_not_read_yet_has_no_reply_and_forgetting_clears_it():
    provider = MuseProvider(connection=object())
    unread = SimpleNamespace(cli_session_id="muse-4", last_message="", last_reply="")
    provider.cached_last_messages([unread])
    assert unread.last_reply == ""
    _row(provider, "muse-5", [_message(ASSISTANT, "Done.", "Muse Code")])
    provider.forget_last_messages()
    session = SimpleNamespace(cli_session_id="muse-5", last_message="", last_reply="")
    provider.cached_last_messages([session])
    assert session.last_reply == "" and session.last_message == ""
