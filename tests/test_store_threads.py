"""The chat store saved from several threads (#701, second review).

Muse Code saves a turn's state from worker and monitor threads, while the
window saves everything else. A save writes every provider's file, so two at
once could write an older list over a newer one."""
import json
import threading

from thechatplace import own_store
from thechatplace.own_store import OwnSession, OwnSessionStore

FIRST = "019a84c2-a1f0-7e3b-9c1e-2f6a8b4d5e01"
SECOND = "019a84c2-a1f0-7e3b-9c1e-2f6a8b4d5e02"


def _store(tmp_path):
    store = OwnSessionStore(tmp_path / "sessions.json")
    for ident, title in ((FIRST, "First"), (SECOND, "Second")):
        store.add(OwnSession(ident, title, "C:\\synthetic", provider="muse", started=True))
    return store


def _held_write(store, monkeypatch):
    """The next write of Muse Code's file waits for ``go``, its list already
    made: a save caught partway."""
    path = store._separate["muse"]
    writing, go = threading.Event(), threading.Event()
    write = own_store.atomic_write_json

    def held(target, payload, *args, **kwargs):
        if target == path and not writing.is_set():
            writing.set()
            assert go.wait(10)
        return write(target, payload, *args, **kwargs)
    monkeypatch.setattr(own_store, "atomic_write_json", held)
    return path, writing, go


def test_a_save_in_progress_never_writes_an_older_list_over_a_newer_one(tmp_path, monkeypatch):
    store = _store(tmp_path)
    path, writing, go = _held_write(store, monkeypatch)
    slow = threading.Thread(target=lambda: store.update(FIRST, provider="muse", title="First, renamed"))
    slow.start()
    assert writing.wait(10)  # its list has the second chat's old title
    other = threading.Thread(target=lambda: store.update(SECOND, provider="muse", title="Second, renamed"))
    other.start()
    other.join(.5)  # done already without a lock; waiting with one
    go.set()
    slow.join(10)
    other.join(10)
    assert not slow.is_alive() and not other.is_alive()
    saved = {item["cli_session_id"]: item["title"]
             for item in json.loads(path.read_text(encoding="utf-8"))["sessions"]}
    assert saved == {FIRST: "First, renamed", SECOND: "Second, renamed"}


def test_reading_the_list_never_waits_for_a_save(tmp_path, monkeypatch):
    """The window lists chats on its own thread: a slow disk mustn't hold it."""
    store = _store(tmp_path)
    _path, writing, go = _held_write(store, monkeypatch)
    slow = threading.Thread(target=lambda: store.update(FIRST, provider="muse", title="First, renamed"))
    slow.start()
    assert writing.wait(10)
    read = []
    reader = threading.Thread(target=lambda: read.append(
        (len(store.all("muse")), store.get(SECOND, "muse").title, store.contains(FIRST, "muse"))))
    reader.start()
    reader.join(2)
    try:
        assert read == [(2, "Second", True)]
    finally:
        go.set()
        slow.join(10)


def test_a_muse_turn_replaces_a_chats_settings_rather_than_changing_them(tmp_path):
    """A save on another thread may be walking the old ones: adding to a
    dictionary being walked is an error, and that save would fail."""
    from test_muse_execution import Execution
    from thechatplace.providers.muse import MuseOwnedChats
    chats = MuseOwnedChats(Execution())
    chats.set_persistence(lambda record: None)
    own = chats.create("C:\\synthetic", "Synthetic chat")
    walked = own.provider_options
    before = dict(walked)
    chats.send(own, "Synthetic question")
    chats.execution.complete()
    chats.set_mode(own, ":read-only")
    assert walked == before
    assert own.provider_options["muse_command"] and own.provider_options["muse_profile"] == ":read-only"
