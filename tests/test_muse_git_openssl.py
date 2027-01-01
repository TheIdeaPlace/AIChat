"""Muse Code chats: git over HTTPS in Windows' sandbox, and no GitHub sign-in.

Muse Code runs a chat's commands as a sandbox account (``muse-sbx-r1``) with
no Windows profile. Checked against Muse Code 1.4.28 on 2026-12-09: git's
Windows TLS (schannel) fails there before any sign-in, and OpenSSL works;
variables set on ``muse serve`` reach the commands. So the app gives the chat
process git's OpenSSL setting on Windows unless Settings turns it off.

Your GitHub sign-in is never passed on (#701): any command in any Muse Code
chat could read it, not only git. Someone who needs it sets a limited
GH_TOKEN themselves. Every token here is made up.
"""
from __future__ import annotations

import pytest

from thechatplace import platform_paths

#: Made up, in the shape of a GitHub OAuth token.
FAKE = "gho_" + "A1b2C3d4E5" * 3 + "xyz123"


def git_config(env: dict) -> list[tuple[str, str]]:
    count = int(env.get("GIT_CONFIG_COUNT", "0"))
    return [(env[f"GIT_CONFIG_KEY_{i}"], env[f"GIT_CONFIG_VALUE_{i}"]) for i in range(count)]


def build(environ=None, *, windows=True, git_openssl=True):
    return platform_paths.muse_execution_environment(
        environ={"PATH": "x"} if environ is None else environ, windows=windows,
        git_openssl=git_openssl)


# -- no GitHub sign-in ---------------------------------------------------------------


def test_the_app_has_no_way_to_read_a_github_sign_in():
    """Nothing reads Credential Manager for a GitHub token any more."""
    assert not hasattr(platform_paths, "read_github_token")
    assert not hasattr(platform_paths, "_read_windows_credential")


def test_no_github_token_or_git_helper_is_added():
    env = build()
    assert "GH_TOKEN" not in env and "GITHUB_TOKEN" not in env
    assert not any(key.startswith("credential") for key, _ in git_config(env))


def test_a_gh_token_you_set_yourself_reaches_chats_as_it_is():
    """The way to use GitHub from a Muse Code chat: a limited token of your
    own, which the app passes on unchanged and never adds to git's config."""
    env = build({"GH_TOKEN": FAKE})
    assert env["GH_TOKEN"] == FAKE
    assert git_config(env) == [("http.sslBackend", "openssl")]


def test_the_settings_choice_is_gone(tmp_path):
    """A choice saved by an earlier build isn't read. Like any setting this
    release doesn't know, it stays in the file, and nothing uses it."""
    import json
    from thechatplace.speech import SpeechSettings
    assert not hasattr(SpeechSettings(), "muse_github_sign_in")
    path = tmp_path / "speech.json"
    path.write_text(json.dumps({"muse_github_sign_in": True}), encoding="utf-8")
    assert not hasattr(SpeechSettings.load(path), "muse_github_sign_in")


def test_the_execution_connection_takes_no_sign_in_choice():
    from thechatplace.providers import muse_connection
    with pytest.raises(TypeError):
        muse_connection.ManagedMuseExecution("muse.exe", github_sign_in=True)


# -- the chat process's environment ------------------------------------------------------


def test_windows_gets_git_openssl():
    assert git_config(build()) == [("http.sslBackend", "openssl")]


def test_other_platforms_get_nothing_added():
    env = build(windows=False)
    assert "GIT_CONFIG_COUNT" not in env


def test_existing_git_config_entries_are_kept_and_appended_to():
    environ = {"GIT_CONFIG_COUNT": "1", "GIT_CONFIG_KEY_0": "core.autocrlf",
               "GIT_CONFIG_VALUE_0": "false"}
    env = build(environ)
    assert git_config(env) == [("core.autocrlf", "false"), ("http.sslBackend", "openssl")]


def test_an_unreadable_git_config_count_starts_afresh():
    env = build({"GIT_CONFIG_COUNT": "lots"})
    assert git_config(env) == [("http.sslBackend", "openssl")]


def test_meta_api_key_is_still_removed():
    env = build({"META_API_KEY": "secret"})
    assert "META_API_KEY" not in env


def test_the_callers_environment_is_not_changed():
    environ = {"PATH": "x"}
    build(environ)
    assert environ == {"PATH": "x"}


# -- the OpenSSL choice ---------------------------------------------------------------


def test_openssl_off_leaves_gits_own_connection():
    """For someone whose organization's certificates are only in Windows' store
    and who runs chats outside the sandbox: git keeps its own choice."""
    env = build(git_openssl=False)
    assert "GIT_CONFIG_COUNT" not in env


def test_openssl_off_keeps_existing_git_config_as_it_is():
    environ = {"GIT_CONFIG_COUNT": "1", "GIT_CONFIG_KEY_0": "core.autocrlf",
               "GIT_CONFIG_VALUE_0": "false"}
    env = build(environ, git_openssl=False)
    assert git_config(env) == [("core.autocrlf", "false")]


def test_the_execution_server_is_started_with_that_environment(monkeypatch):
    seen = {}
    monkeypatch.setattr(platform_paths, "_verified_muse", lambda exe: "muse.exe")
    monkeypatch.setattr(platform_paths, "muse_execution_environment",
                        lambda **kwargs: seen.setdefault("kwargs", kwargs) and {"MARK": "1"})
    monkeypatch.setattr(platform_paths, "start_muse_server",
                        lambda exe=None, env=None: seen.setdefault("start", (exe, env)))
    platform_paths.start_muse_execution_server(git_openssl=False)
    assert seen["kwargs"] == {"git_openssl": False}
    assert seen["start"] == ("muse.exe", {"MARK": "1"})


def test_the_execution_connection_passes_the_openssl_choice(monkeypatch):
    from thechatplace.providers import muse_connection
    used = {}

    class Stop(Exception):
        pass

    def fake_start(exe, *, git_openssl=True):
        used["args"] = (exe, git_openssl)
        raise Stop
    monkeypatch.setattr(platform_paths, "start_muse_execution_server", fake_start)
    execution = muse_connection.ManagedMuseExecution("muse.exe", git_openssl=False)
    with pytest.raises(Exception):
        execution.request("skill/list", {})
    execution.close()
    assert used["args"] == ("muse.exe", False)


@pytest.mark.parametrize("saved, loaded", [(False, False), (True, True), ("no", True), (None, True)])
def test_openssl_is_on_unless_turned_off(tmp_path, saved, loaded):
    import json
    from thechatplace.speech import SpeechSettings
    assert SpeechSettings().muse_git_openssl is True
    path = tmp_path / "speech.json"
    path.write_text(json.dumps({} if saved is None else {"muse_git_openssl": saved}),
                    encoding="utf-8")
    settings = SpeechSettings.load(path)
    assert settings.muse_git_openssl is loaded
    settings.save(path)
    assert SpeechSettings.load(path).muse_git_openssl is loaded
