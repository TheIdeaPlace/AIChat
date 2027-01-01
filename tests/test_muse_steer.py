"""Steering a Muse Code chat with files attached (#701, second review): only
the text goes, and you're told. Windowless: MainFrame's own method, on a
stand-in window. Synthetic only."""
from types import SimpleNamespace

import pytest

pytest.importorskip("wx")

from test_muse_sounds import IDENT  # noqa: E402

from thechatplace.speech import SpeechSettings  # noqa: E402
from thechatplace.ui.main_frame import MainFrame  # noqa: E402


def _steering(attached, text="Synthetic change of plan", refuse=False):
    info = SimpleNamespace(key=f"muse:{IDENT}", cli_session_id=IDENT, provider="muse",
                           title="Synthetic Muse")
    record = SimpleNamespace(title="Synthetic Muse", cli_session_id=IDENT)
    said, box = [], [text]
    window = SimpleNamespace(
        _refuse_while_readying=lambda key: False,
        _muse_runtime={IDENT: {"state": "running"}}, _feedback=said.append,
        reply_text=SimpleNamespace(GetValue=lambda: box[0],
                                   SetValue=lambda value: box.__setitem__(0, value)),
        store=SimpleNamespace(get=lambda ident, provider=None: record),
        _codex_drafts={}, _sound=lambda *a: None, _update_send_state=lambda: None,
        _poll_muse_owned=lambda record: None, _attachments={info.key: list(attached)},
        _attachment_key=MainFrame._attachment_key, speech=SpeechSettings(),
        _restore_codex_text=lambda key, texts: box.__setitem__(0, texts[0]),
        sessions=SimpleNamespace(owned_action=lambda *a: None),
        _codex_work=lambda action, done: done("Synthetic refusal." if refuse else action(), refuse))
    MainFrame._steer_muse_owned(window, info)
    return window, said, info.key


def test_a_steer_says_the_files_you_attached_are_still_waiting():
    window, said, key = _steering(["C:/synthetic/a.png", "C:/synthetic/b.txt"])
    assert len(said) == 1 and said[0].startswith("Steered Synthetic Muse")
    assert said[0].endswith("Only your text went. 2 attachments are still waiting for your "
                            "next message.")
    assert window._attachments[key]  # and they are


def test_one_file_is_said_as_one():
    _window, said, _key = _steering(["C:/synthetic/a.png"])
    assert said[0].endswith("Only your text went. 1 attachment is still waiting for your "
                            "next message.")


def test_a_steer_without_files_says_nothing_of_them():
    _window, said, _key = _steering([])
    assert len(said) == 1 and "attachment" not in said[0]


def test_a_refused_steer_says_nothing_of_files():
    """Nothing went, and your text is back beside them."""
    _window, said, _key = _steering(["C:/synthetic/a.png"], refuse=True)
    assert said == ["Synthetic refusal. Your message is back in the reply box."]


def test_steering_with_only_files_says_they_cant_go_into_a_turn():
    _window, said, _key = _steering(["C:/synthetic/a.png"], text="")
    assert said == ["Type a message first. Files can't go into a running Muse Code turn: "
                    "1 attachment is still waiting for your next message."]
