"""Topics (#780), without a window: the record, the joined history, and what
reads it. The window's side is in test_ui_topics.py."""
import json
import time
from datetime import datetime
from types import SimpleNamespace

import pytest

from records import assistant_block, lines, text_block, user_text

from thechatplace import export, history_keeper, links, platform_paths, properties, session_tools, topics
from thechatplace.own_store import OwnSession, OwnSessionStore
from thechatplace.providers.claude import (ClaudeConversations, each_topic, kept_identity,
                                           preserve_sessions)
from thechatplace.spend_ledger import SpendLedger
from thechatplace.session_tools import View, call_tool
from thechatplace.sessions import SessionInfo
from thechatplace.transcript import (ASSISTANT, TOPIC, USER, ChatMessage, Transcript,
                                     TranscriptReader)

NOVEMBER = int(datetime(2026, 11, 27, 9, 30).timestamp() * 1000)


@pytest.fixture
def projects(tmp_path, monkeypatch):
    folder = tmp_path / "projects"
    folder.mkdir()
    monkeypatch.setattr(platform_paths, "projects_dir", lambda: folder)
    monkeypatch.setattr(platform_paths, "app_data_dir", lambda: tmp_path / "appdata")
    history_keeper.close_all()
    yield folder
    history_keeper.close_all()


def write(projects, cwd, native_id, *records):
    folder = projects / platform_paths.encode_cwd(cwd)
    folder.mkdir(exist_ok=True)
    path = folder / f"{native_id}.jsonl"
    path.write_text("\n".join(lines(*records)) + "\n", encoding="utf-8")
    return path


def exchange(question, answer, message_id):
    return user_text(question), assistant_block(text_block(answer), message_id)


@pytest.fixture
def store(tmp_path):
    store = OwnSessionStore(tmp_path / "own.json")
    store.add(OwnSession("one", "Support", str(tmp_path), model="opus", effort="high",
                         permission_mode="acceptEdits", instructions="Be brief.",
                         allowed_tools=["Bash(npm test)"],
                         started=True, created_ms=NOVEMBER))
    return store


# -- the record ---------------------------------------------------------------


def test_a_new_topic_keeps_the_chat_and_its_settings(store):
    key = store.get("one").to_info().key
    store.start_topic("one", "two")
    assert store.get("one") is None
    own = store.get("two")
    assert own.native_ids() == ["one", "two"]
    assert (own.title, own.model, own.effort, own.permission_mode, own.instructions) == (
        "Support", "opus", "high", "acceptEdits", "Be brief.")
    assert own.allowed_tools == ["Bash(npm test)"]
    assert own.started is False  # so the first message starts a new session
    info = own.to_info()
    assert info.key == key == "own:one"  # its row, groups and hiding never move
    assert [t.native_id for t in info.topics] == ["one", "two"]


def test_a_new_topic_drops_what_belonged_to_the_last_session(store):
    store.update("one", fork_source="else", fork_at="x", bridge_session_id="b",
                 remote_url="https://example.com")
    store.start_topic("one", "two")
    own = store.get("two")
    assert (own.fork_source, own.fork_at, own.bridge_session_id, own.remote_url) == ("",) * 4


def test_topics_survive_a_restart_and_rename(store, tmp_path):
    store.start_topic("one", "two")
    store.start_topic("two", "three")
    store.name_topic("three", "one", "  First\nquestion ")
    store.name_topic("three", "three", "Now")
    again = OwnSessionStore(tmp_path / "own.json").get("three")
    assert again.native_ids() == ["one", "two", "three"]
    assert [t.title for t in again.to_info().topics] == ["First question", "", "Now"]
    assert again.to_info().key == "own:one"


def test_a_failed_save_leaves_the_chat_on_its_topic(store, monkeypatch):
    def refuse(*_a, **_k):
        raise OSError("disk full")
    monkeypatch.setattr(store, "save", refuse)
    with pytest.raises(OSError):
        store.start_topic("one", "two")
    assert store.get("two") is None
    assert store.get("one").topics == [] and store.get("one").started is True


def test_claude_renaming_the_current_topic_keeps_the_key(store):
    store.start_topic("one", "two")
    store.rename_id("two", "other")
    assert store.get("other").to_info().key == "own:one"
    assert store.get("other").native_ids() == ["one", "other"]


def test_bad_entries_on_disk_are_dropped():
    assert topics.clean("nonsense") == []
    kept = topics.clean([None, {"native_id": "../x"}, {"native_id": "ok", "started_ms": "soon"},
                         {"native_id": "ok"}])
    assert kept == [{"native_id": "ok", "cwd": "", "title": "", "started_ms": 0}]


# -- its divider rows ---------------------------------------------------------


def test_a_divider_says_its_number_name_and_date():
    now = datetime(2026, 12, 25)
    asked = [ChatMessage(USER, "New mail sound\nmore")]
    row = topics.divider(3, topics.Topic("t", started_ms=NOVEMBER), asked, now)
    assert (row.kind, row.label, row.text) == (
        TOPIC, "Topic 3", "New mail sound. Started November 27.")
    named = topics.divider(3, topics.Topic("t", title="Sounds?", started_ms=NOVEMBER), asked, now)
    assert named.text == "Sounds? Started November 27."
    assert named.key == row.key  # a rename doesn't make it another row
    assert topics.started_text(NOVEMBER, datetime(2027, 1, 2)) == "Started November 27, 2026."
    assert topics.divider(2, topics.Topic("t"), []).text == "New topic."


# -- the joined history --------------------------------------------------------


def reader_of(projects, store, native):
    return ClaudeConversations().open_reader(store.get(native).to_info())


def test_every_topic_is_read_in_order_and_new_replies_arrive(projects, store, tmp_path):
    write(projects, str(tmp_path), "one", *exchange("First?", "One.", "m1"),
          *exchange("Again?", "One more.", "m2"))
    store.start_topic("one", "two")
    reader = reader_of(projects, store, "two")
    reader.refresh()
    # Nothing written for the new topic yet: its row is there all the same.
    assert [m.kind for m in reader.transcript.messages] == [
        TOPIC, USER, ASSISTANT, USER, ASSISTANT, TOPIC]
    assert reader.refresh() is False
    write(projects, str(tmp_path), "two", *exchange("Second?", "Two.", "m3"))
    assert reader.refresh() is True
    messages = reader.transcript.messages
    assert [m.text for m in messages if m.kind == USER] == ["First?", "Again?", "Second?"]
    assert [m.topic for m in messages] == ["one"] * 5 + ["two"] * 3
    assert reader.path.stem == "two"


def test_turn_numbers_never_mix_topics(projects, store, tmp_path):
    write(projects, str(tmp_path), "one", *exchange("First?", "One.", "m1"),
          *exchange("Again?", "One more.", "m2"))
    path = write(projects, str(tmp_path), "two", *exchange("Second?", "Two.", "m3"))
    store.start_topic("one", "two")
    reader = reader_of(projects, store, "two")
    reader.refresh()
    messages = reader.transcript.messages
    alone = TranscriptReader(path)
    alone.refresh()
    earlier = {m.turn for m in messages if m.topic == "one"}
    current = {m.turn for m in messages if m.topic == "two" and m.kind != TOPIC}
    assert current == {m.turn for m in alone.transcript.messages}
    assert max(earlier) < 0 and not earlier & current
    # Going back to the topic's own transcript gives its own numbers again.
    asked = next(m for m in messages if m.text == "Again?")
    transcript, own = reader.source_of(asked)
    assert [m.text for m in transcript.messages if m.kind == USER] == ["First?", "Again?"]
    assert own.turn > 0 and own.uuid == asked.uuid


def test_context_is_the_current_topics_alone():
    readers = {"one": Transcript(context_tokens=90_000), "two": Transcript(context_tokens=5)}
    reader = topics.TopicsReader(
        [topics.Topic("one"), topics.Topic("two")],
        lambda topic: SimpleNamespace(transcript=readers[topic.native_id], path=None,
                                      refresh=lambda: False))
    reader.refresh()
    assert reader.transcript.context_tokens == 5


def test_a_chat_without_topics_reads_as_it_did(projects, store, tmp_path):
    write(projects, str(tmp_path), "one", *exchange("First?", "One.", "m1"))
    reader = reader_of(projects, store, "one")
    reader.refresh()
    assert not isinstance(reader, topics.TopicsReader)
    assert [m.kind for m in reader.transcript.messages] == [USER, ASSISTANT]


# -- what reads it -------------------------------------------------------------


def read(info):
    reader = ClaudeConversations().open_reader(info)
    reader.refresh()
    return reader.transcript


def joined(projects, store, tmp_path):
    write(projects, str(tmp_path), "one", *exchange("The marten sound?", "Fixed.", "m1"))
    store.start_topic("one", "two")
    write(projects, str(tmp_path), "two", *exchange("Second?", "Two.", "m2"))
    info = store.get("two").to_info()
    return info, read(info)


def test_export_heads_each_topic(projects, store, tmp_path):
    info, history = joined(projects, store, tmp_path)
    text = export.render(export.MARKDOWN, info.title, history.messages)
    assert text.index("## Topic 1") < text.index("The marten sound?\n") < text.index("## Topic 2")


def test_properties_counts_messages_not_dividers(projects, store, tmp_path):
    info, history = joined(projects, store, tmp_path)
    said = properties.session_properties(info, history)
    assert "Topics: 2" in said and "Messages: 4" in said


def test_a_link_made_in_an_earlier_topic_finds_the_chat(store):
    link = links.session_link(store.get("one").to_info())
    store.start_topic("one", "two")
    info = store.get("two").to_info()
    assert link.endswith("one")
    assert links.find_session([info], "ONE") is info
    assert links.find_session([info], "two") is info


def test_the_ai_can_search_this_chats_earlier_topics(projects, store, tmp_path):
    info, _history = joined(projects, store, tmp_path)
    store.name_topic("two", "one", "Marten")
    info = store.get("two").to_info()
    view = View(sessions=[info], hidden=set(), current=info,
                read_history=read)
    result = call_tool("search_session_transcripts", {"query": "marten"}, view, lambda _i: None)
    found = json.loads(result.text[result.text.index("["):])
    assert len(found) == 1
    assert found[0]["earlierTopic"] == "topic 1: Marten"
    assert found[0]["transcriptPath"].endswith("one.jsonl")
    # What's in its context already isn't offered back to it.
    none = call_tool("search_session_transcripts", {"query": "Second?"}, view, lambda _i: None)
    assert "No matching sessions" in none.text


def test_each_topic_names_every_session(store):
    store.start_topic("one", "two")
    assert [part.cli_session_id for part in each_topic(store.get("two").to_info())] == [
        "one", "two"]
    plain = SessionInfo("own", "own:x", "X", "", "x", "", int(time.time()))
    assert each_topic(plain) == [plain]


# -- kept copies ----------------------------------------------------------------


def kept_topics(projects, store, tmp_path):
    """A chat with two topics, both kept while each was its current one."""
    first = write(projects, str(tmp_path), "one", *exchange("First?", "One.", "m1"))
    preserve_sessions([store.get("one").to_info()])
    assert history_keeper.keeper().wait_idle()
    store.start_topic("one", "two")
    write(projects, str(tmp_path), "two", *exchange("Second?", "Two.", "m2"))
    info = store.get("two").to_info()
    assert [s.key for s in preserve_sessions([info])] == ["own:one"]
    assert history_keeper.keeper().wait_idle()
    return info, first


def test_an_earlier_topic_is_never_a_row_and_outlives_its_original(projects, store, tmp_path):
    info, first = kept_topics(projects, store, tmp_path)
    first.unlink()
    history_keeper.close_all()  # a restart
    listed = preserve_sessions([info])
    assert [s.key for s in listed] == ["own:one"] and listed[0].is_own
    assert [m.text for m in read(info).messages if m.kind == USER] == ["First?", "Second?"]


def test_reading_an_earlier_topic_keeps_its_copy_marked(projects, store, tmp_path):
    # A release before topics lists every copy whose created_ms is a number.
    info, _first = kept_topics(projects, store, tmp_path)
    read(info)
    assert history_keeper.keeper().wait_idle()
    marks = {m["cli_session_id"]: (m["key"], m["created_ms"])
             for _token, m in history_keeper.keeper().records()}
    assert marks["one"] == ("topic:one", None)
    assert marks["two"][0] == "own:one" and type(marks["two"][1]) is int


def test_a_topic_whose_chat_is_gone_from_the_list_can_still_be_read(projects, store, tmp_path):
    kept_topics(projects, store, tmp_path)
    assert "topic:one" in {s.key for s in preserve_sessions([])}


def test_a_new_topics_cost_counts_from_nothing(tmp_path):
    ledger = SpendLedger(tmp_path / "ledger")
    ledger.set_baseline("one", 5.0)
    ledger.rename_chat("one", "two", keep_baseline=True)
    assert ledger.recorded_baseline("two") is None
    assert ledger.recorded_baseline("one")[0] == 5.0


def test_kept_identity_is_the_topics_own(store):
    store.start_topic("one", "two")
    assert [kept_identity(part)[1] for part in each_topic(store.get("two").to_info())] == [
        "one", "two"]
