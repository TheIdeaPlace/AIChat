"""Muse Code chats: git over HTTPS in Windows' sandbox, and your GitHub sign-in.

Muse Code runs a chat's commands as a sandbox account (``muse-sbx-r1``) with
no Windows profile and an empty Credential Manager. Checked against Muse Code
1.4.28 on 2026-12-09: git's Windows TLS (schannel) fails there before any
sign-in, and OpenSSL works; variables set on ``muse serve`` reach the
commands. So the app always gives the chat process git's OpenSSL setting on
Windows, and, only with Settings' option on, your own GitHub token, read from
your Credential Manager. Every token here is made up.
"""
from __future__ import annotations

import pytest

from thechatplace import platform_paths

#: Made up, in the shape of a GitHub OAuth token.
FAKE = "gho_" + "A1b2C3d4E5" * 3 + "xyz123"
OTHER = "ghp_" + "Z9y8X7w6V5" * 3 + "abc456"


def git_config(env: dict) -> list[tuple[str, str]]:
    count = int(env.get("GIT_CONFIG_COUNT", "0"))
    return [(env[f"GIT_CONFIG_KEY_{i}"], env[f"GIT_CONFIG_VALUE_{i}"]) for i in range(count)]


def build(environ=None, *, windows=True, github_sign_in=False, token=FAKE):
    return platform_paths.muse_execution_environment(
        environ={"PATH": "x"} if environ is None else environ, windows=windows,
        github_sign_in=github_sign_in, read_token=lambda: token)


# -- reading the token ---------------------------------------------------------------


def test_gh_active_account_comes_first():
    stored = {"gh:github.com:": FAKE.encode("utf-8"),
              "git:https://github.com": OTHER.encode("utf-16-le")}
    assert platform_paths.read_github_token(stored.get) == FAKE


def test_git_credential_manager_is_the_fallback_and_is_utf16():
    stored = {"git:https://github.com": OTHER.encode("utf-16-le")}
    assert platform_paths.read_github_token(stored.get) == OTHER


def test_no_entry_means_no_token():
    assert platform_paths.read_github_token({}.get) == ""


@pytest.mark.parametrize("blob", [
    b"", b"not a token", b"gho_short", (FAKE + "\n").encode(), (FAKE + "; rm -rf /").encode(),
    ("gho_" + "é" * 36).encode("utf-8"), b"\xff\xfe\x00"])
def test_anything_not_shaped_like_a_github_token_is_refused(blob):
    """It goes into an environment variable a shell function reads: only a
    token's own characters are passed on, never a newline or a command."""
    assert platform_paths.read_github_token({"gh:github.com:": blob}.get) == ""


def test_a_refused_entry_falls_through_to_the_next():
    stored = {"gh:github.com:": b"garbage", "git:https://github.com": OTHER.encode("utf-16-le")}
    assert platform_paths.read_github_token(stored.get) == OTHER


def test_a_failing_reader_means_no_token():
    def broken(_target):
        raise OSError("Credential Manager unavailable")
    assert platform_paths.read_github_token(broken) == ""


def test_classic_tokens_from_before_2021_are_accepted():
    """40 hex digits, still valid unless revoked: only the token's own
    characters, so nothing else gets into git's credential answer."""
    legacy = "0123456789abcdef" * 2 + "01234567"
    assert platform_paths.read_github_token({"gh:github.com:": legacy.encode()}.get) == legacy
    env = build({"GH_TOKEN": legacy}, github_sign_in=True)
    assert any(key == "credential.https://github.com.helper" and value
               for key, value in git_config(env))


def test_fine_grained_tokens_are_accepted():
    pat = "github_pat_" + "A" * 22 + "_" + "b" * 59
    assert platform_paths.read_github_token({"gh:github.com:": pat.encode()}.get) == pat


def test_off_windows_nothing_is_read(monkeypatch):
    monkeypatch.setattr(platform_paths.sys, "platform", "darwin")
    assert platform_paths._read_windows_credential("gh:github.com:") is None


# -- the chat process's environment ------------------------------------------------------


def test_windows_always_gets_git_openssl_without_any_token():
    env = build()
    assert git_config(env) == [("http.sslBackend", "openssl")]
    assert "GH_TOKEN" not in env


def test_other_platforms_get_nothing_added():
    env = build(windows=False, github_sign_in=True)
    assert "GIT_CONFIG_COUNT" not in env and "GH_TOKEN" not in env


def test_sign_in_off_never_reads_the_token():
    def must_not_read():
        raise AssertionError("read the token with the option off")
    env = platform_paths.muse_execution_environment(
        environ={}, windows=True, github_sign_in=False, read_token=must_not_read)
    assert "GH_TOKEN" not in env


def test_sign_in_on_passes_the_token_and_a_git_helper_that_reads_it():
    env = build(github_sign_in=True)
    assert env["GH_TOKEN"] == FAKE
    config = git_config(env)
    assert ("http.sslBackend", "openssl") in config
    # Only for github.com: a helper for every host would hand your GitHub
    # token to whatever remote a command names.
    assert not any(key == "credential.helper" for key, _ in config)
    helpers = [value for key, value in config if key == "credential.https://github.com.helper"]
    # The empty one first clears Git Credential Manager, which can't work in
    # the sandbox; the helper reads the variable, never holds the token, and
    # answers only git's "get" (not "store" or "erase").
    assert helpers[0] == ""
    assert len(helpers) == 2 and "${GH_TOKEN:-$GITHUB_TOKEN}" in helpers[1] and FAKE not in helpers[1]
    assert '"$1" = get' in helpers[1]


def test_sign_in_on_with_no_token_found_adds_only_the_ssl_fix():
    env = build(github_sign_in=True, token="")
    assert "GH_TOKEN" not in env
    assert git_config(env) == [("http.sslBackend", "openssl")]


def test_a_gh_token_you_set_yourself_wins():
    env = build({"GH_TOKEN": OTHER}, github_sign_in=True)
    assert env["GH_TOKEN"] == OTHER
    assert any(key == "credential.https://github.com.helper" and "${GH_TOKEN:-$GITHUB_TOKEN}" in value
               for key, value in git_config(env))


def test_a_github_token_you_set_yourself_wins_too():
    """gh reads GH_TOKEN before GITHUB_TOKEN: setting GH_TOKEN from
    Credential Manager would quietly replace the token you chose."""
    env = build({"GITHUB_TOKEN": OTHER}, github_sign_in=True,
                token=FAKE)
    assert "GH_TOKEN" not in env and env["GITHUB_TOKEN"] == OTHER
    helper = [value for key, value in git_config(env)
              if key == "credential.https://github.com.helper"][-1]
    assert "${GH_TOKEN:-$GITHUB_TOKEN}" in helper


@pytest.mark.parametrize("name", ["GH_TOKEN", "GITHUB_TOKEN"])
def test_a_token_of_yours_not_shaped_like_one_gets_no_git_helper(name):
    """The helper writes it into git's credential answer, where a newline
    would add lines of its own; yours stays in the environment as before."""
    env = build({name: OTHER + "\nhost=elsewhere.example"}, github_sign_in=True)
    assert git_config(env) == [("http.sslBackend", "openssl")]
    assert "GH_TOKEN" not in env or name == "GH_TOKEN"


def test_existing_git_config_entries_are_kept_and_appended_to():
    environ = {"GIT_CONFIG_COUNT": "1", "GIT_CONFIG_KEY_0": "core.autocrlf",
               "GIT_CONFIG_VALUE_0": "false"}
    env = build(environ)
    assert git_config(env) == [("core.autocrlf", "false"), ("http.sslBackend", "openssl")]


def test_an_unreadable_git_config_count_starts_afresh():
    env = build({"GIT_CONFIG_COUNT": "lots"})
    assert git_config(env) == [("http.sslBackend", "openssl")]


def test_meta_api_key_is_still_removed():
    env = build({"META_API_KEY": "secret"}, github_sign_in=True)
    assert "META_API_KEY" not in env


def test_the_callers_environment_is_not_changed():
    environ = {"PATH": "x"}
    build(environ, github_sign_in=True)
    assert environ == {"PATH": "x"}


# -- which process gets it -------------------------------------------------------------


def test_the_execution_server_is_started_with_that_environment(monkeypatch):
    seen = {}
    monkeypatch.setattr(platform_paths, "find_muse",
                        lambda: platform_paths.MuseLookup(path="muse.exe"))
    monkeypatch.setattr(platform_paths, "_verify_muse_history_executable", lambda exe: None)
    monkeypatch.setattr(platform_paths, "muse_execution_environment",
                        lambda **kwargs: seen.setdefault("kwargs", kwargs) and {"MARK": "1"})
    monkeypatch.setattr(platform_paths, "start_muse_server",
                        lambda exe=None, env=None: seen.setdefault("start", (exe, env)))
    platform_paths.start_muse_execution_server(github_sign_in=True)
    assert seen["kwargs"]["github_sign_in"] is True
    assert seen["start"] == ("muse.exe", {"MARK": "1"})


def test_history_and_sign_in_checks_never_get_the_token(monkeypatch):
    """Only the process that runs a chat's commands needs it: history and
    the sign-in check keep the plain environment."""
    def must_not_read(_target):
        raise AssertionError("read a credential for history or sign-in")
    monkeypatch.setattr(platform_paths, "_read_windows_credential", must_not_read)
    assert platform_paths.muse_child_environment({"PATH": "x"}) == {"PATH": "x"}


@pytest.mark.parametrize("saved, loaded", [(True, True), ("yes", False), (None, False)])
def test_settings_keep_the_choice_and_default_to_off(tmp_path, saved, loaded):
    import json
    from thechatplace.speech import SpeechSettings
    assert SpeechSettings().muse_github_sign_in is False
    path = tmp_path / "speech.json"
    path.write_text(json.dumps({} if saved is None else {"muse_github_sign_in": saved}),
                    encoding="utf-8")
    settings = SpeechSettings.load(path)
    assert settings.muse_github_sign_in is loaded
    settings.save(path)
    assert SpeechSettings.load(path).muse_github_sign_in is loaded


def test_the_execution_connection_uses_the_execution_server(monkeypatch):
    from thechatplace.providers import muse_connection
    used = {}

    class Stop(Exception):
        pass

    def fake_start(exe, *, github_sign_in=False, git_openssl=True):
        used["args"] = (exe, github_sign_in)
        raise Stop
    monkeypatch.setattr(platform_paths, "start_muse_execution_server", fake_start)
    execution = muse_connection.ManagedMuseExecution("muse.exe", github_sign_in=True)
    with pytest.raises(Exception):
        execution.request("skill/list", {})
    execution.close()
    assert used["args"] == ("muse.exe", True)


# -- the OpenSSL choice ---------------------------------------------------------------


def test_openssl_off_leaves_gits_own_connection():
    """For someone whose organisation's certificates are only in Windows' store
    and who runs chats outside the sandbox: git keeps its own choice."""
    env = platform_paths.muse_execution_environment(
        environ={"PATH": "x"}, windows=True, git_openssl=False)
    assert "GIT_CONFIG_COUNT" not in env


def test_openssl_off_still_passes_the_sign_in():
    env = platform_paths.muse_execution_environment(
        environ={}, windows=True, git_openssl=False, github_sign_in=True,
        read_token=lambda: FAKE)
    assert env["GH_TOKEN"] == FAKE
    keys = [key for key, _ in git_config(env)]
    assert "http.sslBackend" not in keys
    assert keys == ["credential.https://github.com.helper"] * 2


def test_openssl_off_keeps_existing_git_config_as_it_is():
    environ = {"GIT_CONFIG_COUNT": "1", "GIT_CONFIG_KEY_0": "core.autocrlf",
               "GIT_CONFIG_VALUE_0": "false"}
    env = platform_paths.muse_execution_environment(
        environ=environ, windows=True, git_openssl=False)
    assert git_config(env) == [("core.autocrlf", "false")]


def test_the_execution_server_passes_the_openssl_choice(monkeypatch):
    seen = {}
    monkeypatch.setattr(platform_paths, "_verified_muse", lambda exe: "muse.exe")
    monkeypatch.setattr(platform_paths, "muse_execution_environment",
                        lambda **kwargs: seen.setdefault("kwargs", kwargs) and {})
    monkeypatch.setattr(platform_paths, "start_muse_server", lambda exe=None, env=None: None)
    platform_paths.start_muse_execution_server(git_openssl=False)
    assert seen["kwargs"]["git_openssl"] is False


def test_the_execution_connection_passes_the_openssl_choice(monkeypatch):
    from thechatplace.providers import muse_connection
    used = {}

    class Stop(Exception):
        pass

    def fake_start(exe, *, github_sign_in=False, git_openssl=True):
        used["args"] = (github_sign_in, git_openssl)
        raise Stop
    monkeypatch.setattr(platform_paths, "start_muse_execution_server", fake_start)
    execution = muse_connection.ManagedMuseExecution("muse.exe", git_openssl=False)
    with pytest.raises(Exception):
        execution.request("skill/list", {})
    execution.close()
    assert used["args"] == (False, False)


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
