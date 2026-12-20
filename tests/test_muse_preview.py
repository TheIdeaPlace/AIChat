"""Muse Code is a preview, off until turned on in Settings, as GitHub Copilot
CLI's was (Kelly on #701, 2026-12-13). Windowless; the window's side is in
test_muse_history_ui.py and test_muse_ui.py."""
import json

import pytest

from thechatplace import bugreport
from thechatplace.speech import SpeechSettings


@pytest.mark.parametrize("saved, loaded", [(True, True), ("yes", False), (None, False)])
def test_the_preview_is_off_until_turned_on(tmp_path, saved, loaded):
    assert SpeechSettings().muse_enabled is False
    path = tmp_path / "speech.json"
    path.write_text(json.dumps({} if saved is None else {"muse_enabled": saved}),
                    encoding="utf-8")
    settings = SpeechSettings.load(path)
    assert settings.muse_enabled is loaded
    settings.save(path)
    assert SpeechSettings.load(path).muse_enabled is loaded


def _key(label):
    """A label's access key: the letter after its "&"."""
    at = label.index("&")
    return label[at + 1].lower()


def test_the_preview_option_has_a_key_of_its_own_in_settings():
    """Alt+N was already Windows notifications in Settings (Kelly's review,
    #701): the preview option is Alt+Q, free there, and said as Alt+Q."""
    pytest.importorskip("wx")
    from thechatplace.ui.dialogs import MUSE_PREVIEW_SETTING_LABEL, MUSE_OPENSSL_SETTING_LABEL
    from thechatplace.ui.notify import SETTING_LABEL as NOTIFY_SETTING_LABEL
    assert _key(MUSE_PREVIEW_SETTING_LABEL) == "q"
    assert _key(MUSE_PREVIEW_SETTING_LABEL) != _key(NOTIFY_SETTING_LABEL)
    assert _key(MUSE_PREVIEW_SETTING_LABEL) != _key(MUSE_OPENSSL_SETTING_LABEL)
    assert MUSE_PREVIEW_SETTING_LABEL.replace("&", "") == (
        "Include Muse Code chats (preview; restart required)")
    from thechatplace.ui.main_frame import _muse_preview_off
    assert "Alt+Q" in _muse_preview_off() or "Option+Q" in _muse_preview_off()
    assert "Alt+N" not in _muse_preview_off()


@pytest.mark.parametrize("enabled, said", [(True, "preview on"), (False, "preview off")])
def test_the_report_says_whether_the_preview_is_on(enabled, said):
    """So "preview off" reads apart from "not installed" (#464, #701)."""
    facts = dict(bugreport.environment(SpeechSettings(muse_enabled=enabled), {},
                                       claude_version="x"))
    assert facts["Muse Code"] == said
