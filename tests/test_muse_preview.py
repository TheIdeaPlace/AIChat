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


def test_the_git_option_is_named_shortly_and_the_guide_explains_it():
    """A check box is read whole each time it's reached: when to turn it off
    is the user guide's to say (#701, second review)."""
    pytest.importorskip("wx")
    from pathlib import Path
    from thechatplace.ui.dialogs import MUSE_OPENSSL_SETTING_LABEL
    label = MUSE_OPENSSL_SETTING_LABEL.replace("&", "")
    assert label == "Use Git's OpenSSL connection in Muse Code chats (restart required)"
    assert _key(MUSE_OPENSSL_SETTING_LABEL) == "c"
    root = Path(__file__).resolve().parent.parent
    guide = (root / "thechatplace" / "assets" / "user-guide.md").read_text(encoding="utf-8")
    entry = guide.partition(f"**{label}** (Alt+C):")[2].partition("\n- ")[0]
    assert "sandbox" in " ".join(entry.split()) and "organization's certificates" in entry
    from thechatplace.ui.main_frame import _muse_preview_off
    # Settings has tabs (#939): Alt+Q works on the Chats tab, so it's named.
    said = _muse_preview_off(platform="win32")
    assert "Chats tab (Alt+H)" in said and "Include Muse Code chats (Alt+Q)" in said
    assert "Alt+N" not in said


def test_on_a_mac_the_way_to_the_preview_names_no_keys():
    """A Mac has no access keys (Settings' own note): "Option+H" and
    "Option+Q" would type characters, so the tab and the option are named
    alone."""
    pytest.importorskip("wx")
    from thechatplace.ui.main_frame import _muse_preview_off
    said = _muse_preview_off(platform="darwin")
    assert "Tools, Settings, Chats tab, Include Muse Code chats, then restart" in said
    assert "Option+" not in said and "Alt+" not in said


def test_the_probes_muse_settings_show_both_options(monkeypatch):
    """The probe's Settings with Muse Code installed shows its preview and its
    Git option, which is hidden while the preview is off (#701): the preview
    is on while it shows, so the layout check and the pictures measure both,
    and put back afterwards."""
    pytest.importorskip("wx")
    import sys
    from pathlib import Path
    from types import SimpleNamespace
    tools = str(Path(__file__).resolve().parent.parent / "tools")  # whatever folder it's run from
    sys.path.insert(0, tools)
    try:
        import ui_probe
    finally:
        sys.path.remove(tools)
    from thechatplace import platform_paths
    frame = SimpleNamespace(speech=SimpleNamespace(muse_enabled=False))
    seen = []

    def opened(frame_, env, page=None):
        assert page == "chats"  # the tab the Muse Code options are on (#939)
        return lambda: seen.append((frame_.speech.muse_enabled,
                                    platform_paths.offers_muse_git_options(),
                                    bool(platform_paths.find_muse().path)))
    monkeypatch.setattr(ui_probe, "d_settings", opened)
    ui_probe.d_settings_muse(frame, {})()
    assert seen == [(True, True, True)]
    assert frame.speech.muse_enabled is False  # put back


@pytest.mark.parametrize("enabled, said", [(True, "preview on"), (False, "preview off")])
def test_the_report_says_whether_the_preview_is_on(enabled, said):
    """So "preview off" reads apart from "not installed" (#464, #701)."""
    facts = dict(bugreport.environment(SpeechSettings(muse_enabled=enabled), {},
                                       claude_version="x"))
    assert facts["Muse Code"] == said


@pytest.mark.parametrize("saved, loaded", [
    ("muse", "muse"), ("codex", "codex"), ("copilot", "copilot"), ("claude", "claude"),
    ("synthetic", "claude"), (None, "claude"), (["muse"], "claude")])
def test_new_session_starts_on_the_ai_you_last_used(tmp_path, saved, loaded):
    path = tmp_path / "speech.json"
    path.write_text(json.dumps({"new_session_provider": saved}), encoding="utf-8")
    assert SpeechSettings.load(path).new_session_provider == loaded


def test_muse_code_is_still_new_sessions_ai_after_a_restart(tmp_path):
    settings = SpeechSettings(new_session_provider="muse")
    settings.save(tmp_path / "speech.json")
    assert SpeechSettings.load(tmp_path / "speech.json").new_session_provider == "muse"
