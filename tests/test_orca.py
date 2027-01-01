"""Speaking through Orca on Linux (orca.py): its D-Bus remote controller, then
the app's window, and speech-dispatcher when neither takes the text. Made-up
D-Bus answers throughout, so these run on every platform."""
import inspect
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

from thechatplace import orca
from thechatplace.orca import NO_SERVICE, Orca, OrcaClient


UNKNOWN = (False, "GDBus.Error:org.freedesktop.DBus.Error.ServiceUnknown: The name "
                  "org.gnome.Orca1.Service was not provided by any .service files")


class FakeGio:
    """_gio_present that answers each call from a list, in turn."""

    def __init__(self, *answers):
        self.answers = list(answers)
        self.calls = []

    def __call__(self, name, path, interface, text, timeout):
        self.calls.append((name, text, timeout))
        return self.answers.pop(0) if self.answers else (False, "no answer")


def test_presentmessage_speaks_through_orca_newest_name_first():
    gio = FakeGio((True, ""))
    client = OrcaClient(gio=gio, orca_pids=lambda: {10})
    assert client.present("Hello") is None
    assert [(name, text) for name, text, _s in gio.calls] == [("org.gnome.Orca1.Service", "Hello")]


def test_without_libgio_orca_cant_be_reached_and_no_command_is_run():
    """The text is never put on a command line (/proc is readable by other
    users): without libgio, speech-dispatcher speaks it instead."""
    client = OrcaClient(gio=lambda *a: None, orca_pids=lambda: {10})
    assert client.present("Hello") == "can't be reached: libgio couldn't be loaded"
    source = inspect.getsource(orca)
    assert "subprocess" not in source
    for tool in ("busctl", "gdbus", "dbus-send"):
        assert f'"{tool}"' not in source


def test_an_orca_without_the_service_is_asked_once():
    gio = FakeGio(UNKNOWN, UNKNOWN)
    client = OrcaClient(gio=gio, orca_pids=lambda: {10})
    assert client.present("One") == NO_SERVICE
    assert client.present("Two") == NO_SERVICE
    assert [name for name, _t, _s in gio.calls] == [
        "org.gnome.Orca1.Service", "org.gnome.Orca.Service"]  # each name once, then not again
    # A new Orca (another process) is asked afresh.
    client.orca_pids = lambda: {11}
    gio.answers = [(True, "")]
    assert client.present("Three") is None


def test_a_timeout_isnt_taken_for_an_old_orca():
    gio = FakeGio((False, "GDBus.Error:org.freedesktop.DBus.Error.NoReply: Timeout was reached"),
                  UNKNOWN)
    client = OrcaClient(gio=gio, orca_pids=lambda: {10})
    assert client.present("One") == "didn't answer on D-Bus"
    gio.answers = [(True, "")]
    assert client.present("Two") is None


class FakeClient:
    def __init__(self, problem=None, service=False):
        self.problem, self.texts, self.service = problem, [], service

    def service_running(self):
        return self.service

    def present(self, text, pids=None):
        self.texts.append(text)
        return self.problem


def test_orca_not_running_leaves_it_to_a_system_voice():
    reader = Orca(FakeClient(), processes=lambda: {"bash"})
    outcome = reader.speak("Hello", "auto", True)
    assert outcome.running == [] and outcome.voice_allowed
    assert outcome.describe() == "no screen reader running"


def test_orca_takes_it_on_dbus():
    client = FakeClient()
    outcome = Orca(client, processes=lambda: {"orca"}).speak("Hello", "auto", True)
    assert outcome.spoke == "D-Bus" and not outcome.voice_allowed
    assert outcome.describe() == "spoke through Orca (D-Bus)"
    assert client.texts == ["Hello"]


def test_an_older_orca_takes_it_from_the_active_window():
    reader = Orca(FakeClient(NO_SERVICE), processes=lambda: {"orca"})
    sent = []
    reader.window_announcer = lambda text, interrupt: sent.append((text, interrupt)) or True
    outcome = reader.speak("Sent.", "orca", False)
    assert outcome.spoke == "the window" and sent == [("Sent.", False)]


def test_in_the_background_an_older_orca_leaves_it_to_speech_dispatcher():
    """Not the Windows rule (#98): speech-dispatcher, which Orca speaks
    through too, says one thing at a time, so nothing talks over Orca."""
    reader = Orca(FakeClient(NO_SERVICE), processes=lambda: {"orca"})
    reader.window_announcer = lambda text, interrupt: False
    outcome = reader.speak("Garden finished.", "auto", True)
    assert outcome.running == ["orca"] and outcome.voice_allowed and not outcome.unreachable
    assert outcome.describe() == (
        "Orca is running but has no D-Bus remote controller (Orca 49 and later have one), "
        "and The Chat Place isn't the active window, so speech-dispatcher")


def test_a_failing_window_announcer_never_raises():
    reader = Orca(FakeClient(NO_SERVICE), processes=lambda: {"orca"})

    def broken(text, interrupt):
        raise RuntimeError("gone")
    reader.window_announcer = broken
    assert reader.speak("Hello", "auto", True).voice_allowed


# -- review findings (1, 4, 9) -------------------------------------------------------------

def test_the_text_is_cut_in_bytes_not_characters():
    text = "日本語" * 40_000  # 120,000 characters, 360,000 bytes
    cut = orca._truncated(text)
    assert len(cut.encode("utf-8")) <= orca.MESSAGE_LIMIT
    assert text.startswith(cut) and len(cut) > 30_000


def test_the_name_that_worked_is_tried_first_next_time():
    gio = FakeGio((False, "no"), (True, ""), (True, ""))
    client = OrcaClient(gio=gio, orca_pids=lambda: {10})
    assert client.present("One") is None  # Orca1 failed, then Orca spoke
    assert client.present("Two") is None
    assert gio.calls[2][0] == "org.gnome.Orca.Service"


def test_both_calls_together_stay_within_the_deadline():
    now = [0.0]
    calls = []

    def gio(name, path, interface, text, timeout):
        calls.append(timeout)
        now[0] += timeout  # each call hangs until it times out
        return False, "Timeout was reached"
    client = OrcaClient(gio=gio, orca_pids=lambda: {10}, clock=lambda: now[0])
    assert client.present("Hello") == "didn't answer on D-Bus"
    assert now[0] <= orca.DEADLINE + 0.2
    assert len(calls) == 1  # the first used the whole deadline


def test_orca_is_looked_up_once_per_announcement():
    scans = []
    client = FakeClient()
    client.orca_pids = lambda: scans.append(1) or {10}
    outcome = Orca(client).speak("Hello", "auto", True)
    assert outcome.spoke == "D-Bus" and len(scans) == 1


# -- another screen reader in Orca's place (#1026) ------------------------------------------

def test_another_screen_reader_that_answers_orcas_service_speaks():
    client = FakeClient(service=True)
    outcome = Orca(client, processes=lambda: {"linda"}).speak("Hello", "auto", True)
    assert client.texts == ["Hello"] and not outcome.voice_allowed
    assert outcome.describe() == "spoke through another screen reader (D-Bus)"


def test_one_that_doesnt_take_it_leaves_it_to_speech_dispatcher_not_the_window():
    """Whether it reads the window's notifications isn't known, so one could
    be lost. It's still running, so its speech isn't cancelled."""
    reader = Orca(FakeClient("didn't answer on D-Bus", service=True), processes=lambda: set())
    sent = []
    reader.window_announcer = lambda text, interrupt: sent.append(text) or True
    outcome = reader.speak("Hello", "auto", True)
    assert not sent and outcome.running and outcome.voice_allowed
    assert outcome.describe() == ("another screen reader is running but didn't answer on D-Bus, "
                                  "so speech-dispatcher")


def owner(answers):
    return lambda name, timeout: answers.get(name)


NEW, OLD = "org.gnome.Orca1.Service", "org.gnome.Orca.Service"


def test_either_service_name_counts():
    assert OrcaClient(has_owner=owner({NEW: True})).service_running()
    assert OrcaClient(has_owner=owner({NEW: False, OLD: True})).service_running()
    assert not OrcaClient(has_owner=owner({NEW: False, OLD: False})).service_running()


def test_a_busy_bus_isnt_a_no():
    answers = {NEW: False, OLD: True}
    client = OrcaClient(has_owner=owner(answers))
    assert client.service_running()
    answers.clear()  # it says nothing in time
    assert client.service_running()
    answers.update({NEW: False, OLD: False})
    assert not client.service_running()
    answers.clear()
    assert not client.service_running()


def test_asking_for_both_names_shares_one_deadline():
    now, asked = [0.0], []

    def slow(name, timeout):
        asked.append(timeout)
        now[0] += timeout
    OrcaClient(has_owner=slow, clock=lambda: now[0]).service_running()
    assert asked == [orca.OWNER_DEADLINE]
    from thechatplace import speech
    assert orca.OWNER_DEADLINE + orca.DEADLINE + 0.2 < speech.SCREEN_READER_TIMEOUT


def test_a_timeout_is_told_from_a_no(monkeypatch):
    monkeypatch.setenv("DBUS_SESSION_BUS_ADDRESS", "unix:path=/made-up")
    for answer, said in (((True, ""), True), ((False, ""), False),
                         ((False, "Timeout was reached"), None), (None, False)):
        monkeypatch.setattr(orca, "_gio_call", lambda *a, answer=answer: answer)
        assert orca._has_owner(NEW, 1.0) is said


def test_with_no_session_bus_none_is_asked_for(monkeypatch, tmp_path):
    monkeypatch.delenv("DBUS_SESSION_BUS_ADDRESS", raising=False)
    monkeypatch.setenv("XDG_RUNTIME_DIR", str(tmp_path))
    monkeypatch.setattr(orca, "_gio_call", lambda *a: pytest.fail("asked"))
    assert orca._has_owner(NEW, 1.0) is False
    (tmp_path / "bus").touch()
    monkeypatch.setattr(orca, "_gio_call", lambda *a: (True, ""))
    assert orca._has_owner(NEW, 1.0) is True


def test_a_bus_that_never_connects_doesnt_hold_speech_up(monkeypatch):
    import threading
    release = threading.Event()

    class Hangs:
        @staticmethod
        def g_bus_get_sync(*args):
            release.wait(10)
            return 77
    monkeypatch.setattr(orca, "_bus", None)
    monkeypatch.setattr(orca, "_connecting", None)
    try:
        assert orca._session_bus(Hangs, None, 0.05) is None
        thread = orca._connecting
        assert orca._session_bus(Hangs, None, 0.05) is None
        assert orca._connecting is thread  # not one more each time
    finally:
        release.set()
    assert orca._session_bus(Hangs, None, 5) == 77


def test_a_name_without_an_owner_is_no_service():
    gone = (False, "GDBus.Error:org.freedesktop.DBus.Error.NameHasNoOwner: Could not activate")
    client = OrcaClient(gio=FakeGio(gone, gone), orca_pids=lambda: {10})
    assert client.present("Hello") == NO_SERVICE


SPEAK = """
import json, sys
from thechatplace.orca import Orca, OrcaClient
outcome = Orca(OrcaClient(orca_pids=lambda: set())).speak(sys.argv[1], "auto", True)
direct = OrcaClient(orca_pids=lambda: {1}).present(sys.argv[1]) if sys.argv[2:] else None
print(json.dumps([outcome.running, outcome.spoke, outcome.problem, direct]))
"""


@pytest.mark.skipif(not sys.platform.startswith("linux"), reason="Linux's D-Bus")
def test_a_real_service_on_a_real_bus_gets_the_text():
    """The real libgio calls, on a bus of the test's own."""
    if not shutil.which("dbus-daemon"):
        assert not os.environ.get("CI"), "the only test of the real calls needs dbus-daemon"
        pytest.skip("needs dbus-daemon")
    root = Path(__file__).resolve().parent.parent
    bus = subprocess.Popen(["dbus-daemon", "--session", "--nofork", "--print-address"],
                           stdout=subprocess.PIPE, text=True)
    service = None
    try:
        env = {**os.environ, "DBUS_SESSION_BUS_ADDRESS": bus.stdout.readline().strip(),
               "PYTHONPATH": str(root)}

        def speak(*arguments):
            done = subprocess.run([sys.executable, "-c", SPEAK, *arguments], env=env, cwd=root,
                                  capture_output=True, text=True, timeout=30)
            assert done.returncode == 0, done.stderr
            return json.loads(done.stdout)
        assert speak("Nobody", "direct") == [[], None, "", NO_SERVICE]
        service = subprocess.Popen([sys.executable, str(root / "tests" / "orca_service.py")],
                                   env=env, stdout=subprocess.PIPE, text=True)
        assert service.stdout.readline().strip() == "ready"
        text = "Build finished: caf\u00e9."
        assert speak(text) == [[orca.OTHER], "D-Bus", "", None]
        assert json.loads(service.stdout.readline()) == text
    finally:
        for process in (service, bus):
            if process is not None:
                process.kill()
                process.wait()
                process.stdout.close()
