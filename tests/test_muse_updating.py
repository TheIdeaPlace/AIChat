"""Muse Code updating itself while the app runs (#701, second review): the
process that runs chats is the new build when it next starts, as history's is.
Synthetic programs only: nothing is run."""
import pytest

pytest.importorskip("wx")

import sys  # noqa: E402

from thechatplace import platform_paths  # noqa: E402
from thechatplace.speech import SpeechSettings  # noqa: E402


# Installed as on this platform: a CMD launcher and .exe on Windows, a bash
# launcher and a bare program name on a Mac or Linux.
SUFFIX = ".exe" if sys.platform == "win32" else ""
LAUNCHER = "muse.cmd" if sys.platform == "win32" else "muse"


def _installed(folder, version):
    binary = folder / f"muse-bin-{version}{SUFFIX}"
    binary.write_bytes(b"MZ synthetic")
    # Off Windows the app runs only an executable file, as an installed one is.
    binary.chmod(0o755)
    (folder / ".muse-version").write_text(version, encoding="utf-8")
    return str(binary)


def test_a_chat_process_started_after_muse_code_updates_runs_the_new_one(tmp_path, monkeypatch):
    """Muse Code updates itself while the app runs, and can remove the old
    program. The next chat process is the new one, as history's is."""
    from thechatplace.providers import muse_connection
    from thechatplace.ui import main_frame
    launcher = tmp_path / LAUNCHER
    launcher.write_text("@echo off", encoding="utf-8")
    old = _installed(tmp_path, "1.4.28-R1.1")
    real = platform_paths.find_muse
    monkeypatch.setattr(platform_paths, "find_muse", lambda: real(
        which=lambda name: str(launcher), native_candidates=[]))
    started = []
    monkeypatch.setattr(platform_paths, "_verify_muse_history_executable",
                        lambda exe: started.append(exe))

    class Host:
        closed = False

        def initialize(self):
            pass

        def request(self, method, params, *, limit=None):
            return {"data": []}

        def close(self):
            self.closed = True
    monkeypatch.setattr(platform_paths, "start_muse_server", lambda exe=None, env=None: Host())
    monkeypatch.setattr(muse_connection, "ExecutionConnection",
                        lambda exe, initialize=True, start=None: start(exe))
    provider = main_frame._muse_provider(SpeechSettings(muse_enabled=True), lambda: None)
    execution = provider._execution
    try:
        execution.request("skill/list", {})
        assert started == [old]
        new = _installed(tmp_path, "1.5.0-R2.1")
        execution.request("skill/list", {})
        assert started == [old]  # the one running goes on, turns and all
        (tmp_path / f"muse-bin-1.4.28-R1.1{SUFFIX}").unlink()
        execution._connection.close()  # it ended
        execution.request("skill/list", {})
        assert started == [old, new]
    finally:
        provider.close()
