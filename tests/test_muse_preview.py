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


@pytest.mark.parametrize("enabled, said", [(True, "preview on"), (False, "preview off")])
def test_the_report_says_whether_the_preview_is_on(enabled, said):
    """So "preview off" reads apart from "not installed" (#464, #701)."""
    facts = dict(bugreport.environment(SpeechSettings(muse_enabled=enabled), {},
                                       claude_version="x"))
    assert facts["Muse Code"] == said
