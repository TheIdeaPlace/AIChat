"""Favorites (#312): what's kept, finding a message again, and what a
deleted chat and a restored backup do to them."""
import json
from dataclasses import replace
from types import SimpleNamespace

import pytest

from thechatplace import favorites, message_columns
from thechatplace import session_filter as sf
from thechatplace.favorites import (FavoriteChat, FavoritesStore, find_all, from_backup, locate,
                                    message_favorite)
from thechatplace.message_columns import DEFAULT_MESSAGE_FIELDS, join_row
from thechatplace.sessions import DEFAULT_EXPRESS_FIELDS, DEFAULT_FIELDS, SessionInfo
from thechatplace.topics import Topic
from thechatplace.transcript import ASSISTANT, RELAY, USER, ChatMessage

CODE = "Handy commands:\n\n```bash\ngit status\n\tgit log -1\n```\n\nand\n\n```python\nprint('hi')\n```"


def chat(key="own:a", native="a", provider="claude", title="Radar"):
    return SessionInfo(source=key.split(":")[0], key=key, title=title, cwd="", cli_session_id=native,
                       provider=provider)


def message(text, key, kind=ASSISTANT, stamp="2026-03-03T10:42:00Z", **more):
    return ChatMessage(kind, text, stamp, key, **more)


@pytest.fixture
def store(tmp_path):
    return FavoritesStore(tmp_path / "favorites.json")


def again(store):
    return FavoritesStore(store.path)


def test_they_are_there_after_a_restart(store):
    messages = [message("Go", "u1", USER), message(CODE, "m1")]
    store.set_chat(chat(), True)
    store.add(message_favorite(chat(), messages, messages[1]))
    loaded = again(store)
    assert loaded.chats() == [FavoriteChat("own:a", "claude", "a")] and loaded.has_chat(chat())
    [kept] = loaded.messages()
    assert (kept.text, kept.title, kept.who, kept.message_key) == (CODE, "Radar", "Claude", "m1")
    # The code is exactly as written, tabs and all.
    assert [b.code for b in kept.code_blocks()] == ["git status\n\tgit log -1", "print('hi')"]
    loaded.set_chat(chat(), False)
    loaded.remove(kept.id)
    assert not again(store).chats() and not again(store).messages()


def test_the_one_marked_last_is_first(store):
    one, two = message("one", "1"), message("two", "2")
    store.add(replace(message_favorite(chat(), [one, two], two), added_ms=1))
    store.add(replace(message_favorite(chat(), [one, two], one), added_ms=2))
    assert [m.text for m in store.messages()] == ["one", "two"]
    # In the same millisecond too.
    three = message("three", "3")
    store.add(replace(message_favorite(chat(), [three], three), added_ms=2))
    assert [m.text for m in store.messages()] == ["three", "one", "two"]


@pytest.mark.parametrize("text", [
    "not json", "[]", '{"version": 1, "chats": {}, "messages": []}',
    '{"version": 2, "chats": [], "messages": []}',
    '{"version": 1, "chats": [], "messages": [{"id": "x"}]}',
    '{"version": 1, "chats": ["own:a"], "messages": []}',
    '{"version": 1, "chats": [], "messages": [{"id": "x", "chat_key": "own:a", "provider": "claude",'
    ' "native_id": "a", "title": "t", "message_key": 5}]}'])
def test_a_file_it_cant_read_is_never_written_over(tmp_path, text):
    path = tmp_path / "favorites.json"
    path.write_text(text, encoding="utf-8")
    store = FavoritesStore(path)
    assert store.load_error
    with pytest.raises(OSError):
        store.set_chat(chat("own:b", "b"), True)
    assert not store.has_chat(chat("own:b", "b")) and path.read_text(encoding="utf-8") == text


def test_a_change_that_cant_be_saved_isnt_made(store, monkeypatch):
    def refuse(path, payload):
        raise OSError("disk full")
    monkeypatch.setattr(favorites, "atomic_write_json", refuse)
    with pytest.raises(OSError):
        store.set_chat(chat(), True)
    assert not store.has_chat(chat()) and store.revision == 0


def test_text_no_file_can_hold_is_a_failed_save_too(store):
    """Half of a surrogate pair, from a cut-off emoji: said, not a crash."""
    m = message("half \ud83d", "1")
    with pytest.raises(OSError):
        store.add(message_favorite(chat(), [m], m))
    assert store.messages() == []


def test_a_field_from_a_newer_release_doesnt_stop_it_loading(store):
    m = message("x", "1")
    store.add(message_favorite(chat(), [m], m))
    raw = json.loads(store.path.read_text(encoding="utf-8"))
    raw["messages"][0]["note"] = "new"
    store.path.write_text(json.dumps(raw), encoding="utf-8")
    assert not again(store).load_error and len(again(store).messages()) == 1


# -- finding a message again -------------------------------------------------


def test_text_either_side_of_a_tool_call_is_told_apart():
    messages = [message("before", "m"), message("after", "m"), message("after", "m")]
    for index in range(3):
        assert locate(messages, message_favorite(chat(), messages, messages[index])) == index


def test_a_reply_marked_while_it_was_being_written_is_still_found():
    first = [message("Half", "m")]
    favorite = message_favorite(chat(), first, first[0])
    grown = [message("Half a reply, then all of it.", "m"), message("After the tool.", "m")]
    assert locate(grown, favorite) == 0
    # Only one with the key, and its words are quite different: still that one.
    assert locate([message("Changed", "m")], favorite) == 0
    # Several, none of which says it: not one of them at a guess.
    assert locate([message("x", "m"), message("y", "m")], favorite) == -1


def test_the_second_part_alone_isnt_taken_for_the_first():
    messages = [message("before", "m"), message("after", "m")]
    second = message_favorite(chat(), messages, messages[1])
    assert locate([messages[0]], second) == -1


def test_a_renumbered_message_is_found_by_its_words_and_time():
    old = [message("The list", "turn1:item1")]
    favorite = message_favorite(chat(), old, old[0])
    assert locate([message("No", "x"), message("The list", "turn1:item9")], favorite) == 1
    twice = [message("The list", "a"), message("The list", "b")]
    assert locate(twice, favorite) == -1
    assert locate([message("The list", "a", stamp="2026-03-04T10:42:00Z")], favorite) == -1


def test_a_key_given_to_another_message_isnt_gone_to():
    old = [message("The list", "turn1:3")]
    favorite = message_favorite(chat(), old, old[0])
    assert locate([message("Other", "turn1:3"), message("The list", "turn1:4")], favorite) == 1


def test_find_all_gives_each_place(store):
    messages = [message(str(i), f"k{i}") for i in range(5)]
    marked = [message_favorite(chat(), messages, messages[i]) for i in (4, 1)]
    assert {i: f.text for i, f in find_all(messages, marked).items()} == {4: "4", 1: "1"}
    assert find_all(messages, []) == {}


# -- keeping up with the chat ------------------------------------------------


def test_the_copy_grows_with_the_reply_and_never_shrinks(store):
    half = [message("Half", "m")]
    store.add(message_favorite(chat(), half, half[0]))
    store.keep_up(chat(title="Renamed"), [message("Half and whole", "m")])
    [kept] = again(store).messages()
    assert (kept.text, kept.title) == ("Half and whole", "Renamed")
    revision = store.revision
    store.keep_up(chat(title="Renamed"), [message("Half", "m")])
    assert store.messages()[0].text == "Half and whole" and store.revision == revision


def test_a_new_id_for_a_chat_takes_its_favorites_with_it(store):
    m = message("x", "1")
    store.set_chat(chat(), True)
    store.add(message_favorite(chat(), [m], m))
    store.rename_id("own:a", "own:b", "a", "b")
    assert store.chats() == [FavoriteChat("own:b", "claude", "b")]
    assert store.in_chat(chat("own:b", "b")) and not store.in_chat(chat())


def test_a_chat_is_known_by_its_own_id_when_its_row_has_another_key(store):
    m = message("x", "1")
    store.add(message_favorite(chat("terminal:a"), [m], m))
    store.set_chat(chat("terminal:a"), True)
    assert store.in_chat(chat("local_9", "a")) and store.has_chat(chat("local_9", "a"))
    # Two restored chats can have one id, so those go by their key alone.
    assert not store.in_chat(chat("imported:1", "a", provider="imported"))
    assert not store.has_chat(chat("imported:1", "a", provider="imported"))
    assert not store.in_chat(chat("codex:a", "a", provider="codex"))
    store.set_chat(chat("local_9", "a"), False)
    assert not again(store).has_chat(chat("terminal:a"))


def test_deleting_a_conversation_leaves_its_favorites_with_the_chats_in_it(store):
    talk = chat("agents:t", "t", provider="agents", title="Talk")
    ours = [message("Built it.", "1:m1"), message("Claude passed it on.", "0:m2", RELAY)]
    for m in ours:
        store.add(message_favorite(talk, ours, m))
    store.conversation_deleted(talk, [("claude", "a"), ("codex", "b")])
    store.chat_deleted(talk)
    codex = chat("codex:b", "b", provider="codex")
    [kept] = again(store).in_chat(codex)
    assert locate([message("x", "m0"), message("Built it.", "m1")], kept) == 1
    # The conversation's own line went with it, but for this copy.
    [relay] = again(store).in_chat(talk)
    assert relay.chat_deleted and not kept.chat_deleted


def test_deleting_a_chat_keeps_its_messages(store):
    m = message(CODE, "1")
    store.set_chat(chat(), True)
    store.add(message_favorite(chat(), [m], m))
    store.add(message_favorite(chat("own:b", "b"), [m], m))
    store.chat_deleted(chat(title="Its last name"))
    assert not again(store).chats()
    deleted = {f.chat_key: f for f in again(store).messages()}
    assert deleted["own:a"].chat_deleted and deleted["own:a"].title == "Its last name"
    assert deleted["own:a"].text == CODE and not deleted["own:b"].chat_deleted


@pytest.mark.parametrize("count,note", [
    (0, ""), (1, " Its favorite message stays in Tools, Favorite Messages."),
    (3, " Its 3 favorite messages stay in Tools, Favorite Messages.")])
def test_what_the_delete_question_adds(count, note):
    assert favorites.kept_note(count) == note


# -- a chat with topics (#780) ---------------------------------------------


def with_topics(*ids, key="own:a"):
    """The chat ``key``, on the last of its topics ``ids``."""
    return replace(chat(key, ids[-1]), topics=tuple(Topic(native) for native in ids))


def test_favorites_stay_with_a_chat_that_starts_a_topic(store):
    one = message("one", "1")
    store.set_chat(chat("terminal:a"), True)  # marked before it was The Chat Place's own
    store.add(message_favorite(chat("terminal:a"), [one], one))
    now = with_topics("a", "b")
    assert store.has_chat(now) and len(store.in_chat(now)) == 1
    assert not store.has_chat(with_topics("c", "d", key="own:c"))
    store.set_chat(now, False)
    assert store.chats() == []


def test_a_favorite_knows_its_topic(store):
    one, two = message("one", "1", topic="a"), message("two", "2", topic="b")
    now = with_topics("a", "b")
    for each in (one, two):
        store.add(message_favorite(now, [one, two], each))
    first, second = sorted(again(store).messages(), key=lambda m: m.text)
    assert (first.topic, first.native_id, first.session_id) == ("a", "b", "a")
    # The chat is gone, and its first topic is a chat of its own: only what
    # was said in it is there.
    alone = chat("topic:a", "a")
    assert [m.text for m in store.in_chat(alone)] == ["one"]
    # Claude gave the current topic another id: the first keeps its own.
    store.rename_id("own:a", "own:a", "b", "b2")
    first, second = sorted(again(store).messages(), key=lambda m: m.text)
    assert (first.topic, first.native_id) == ("a", "b2")
    assert (second.topic, second.native_id) == ("b2", "b2")


def test_a_renamed_id_leaves_what_was_marked_in_an_earlier_topic(store):
    """Marked before the chat had a second topic, so only its id says where."""
    one = message("one", "1")
    store.set_chat(chat(), True)
    store.add(message_favorite(chat(), [one], one))
    store.rename_id("own:a", "own:a", "b", "b2")
    assert store.messages()[0].session_id == "a" and store.chats()[0].native_id == "a"


def test_a_conversations_favorite_is_the_conversations_whatever_its_topic(store):
    """An agent conversation can hold a chat with topics. The topic's session
    is that chat's, never the conversation's own id."""
    one = message("one", "0:1", topic="a")
    talk = chat("agents:t", "t", provider="agents")
    store.add(message_favorite(talk, [one], one))
    assert store.messages()[0].session_id == "t" and len(store.in_chat(talk)) == 1
    store.conversation_deleted(talk, [("claude", "b"), ("codex", "c")])
    [kept] = store.in_chat(with_topics("a", "b"))
    assert kept.message_key == "1" and kept.session_id == "a"


def test_each_topics_favorites_are_restored_with_it(tmp_path, store):
    """A backup's topics come back as a chat each; the chat's key there is its
    current topic's."""
    theirs = FavoritesStore(tmp_path / "theirs.json")
    before, one, two = message("before", "0"), message("one", "1", topic="a"), message(
        "two", "2", topic="b")
    theirs.add(message_favorite(chat(), [before], before))  # when it had one topic
    now = with_topics("a", "b")
    theirs.set_chat(now, True)
    for each in (one, two):
        theirs.add(message_favorite(now, [one, two], each))
    store.restore(*from_backup(
        theirs, [backed_up("terminal:a", "a"), backed_up("own:a", "b")],
        {"terminal:a": "imported:1", "own:a": "imported:2"}, [], {}))
    assert {m.text: m.chat_key for m in store.messages()} == {
        "before": "imported:1", "one": "imported:1", "two": "imported:2"}
    assert [c.chat_key for c in store.chats()] == ["imported:2"]


def test_a_favorite_whose_topic_isnt_in_the_backup_comes_back_on_its_own(tmp_path, store):
    theirs = FavoritesStore(tmp_path / "theirs.json")
    one = message("one", "1", topic="a")
    theirs.add(message_favorite(with_topics("a", "b"), [one], one))
    for added in ({"own:a": "imported:2"}, {}):  # the current topic, restored or not
        [(was, now)] = from_backup(theirs, [backed_up("own:a", "b")], added, [], {})[1]
        assert now == was


def test_one_marked_again_after_a_new_topic_isnt_restored_twice(tmp_path, store):
    theirs = FavoritesStore(tmp_path / "theirs.json")
    one = message("one", "1")
    theirs.add(message_favorite(chat(), [one], one))
    now = replace(one, topic="a")
    store.add(message_favorite(with_topics("a", "b"), [now], now))
    assert store.restore(*from_backup(theirs, [], {}, [], {})) == 0


# -- its line in the list ----------------------------------------------------


def test_a_row_is_how_it_starts_then_its_chat_who_and_when():
    m = message("## Handy commands\n\nmore", "1", stamp="")
    favorite = message_favorite(chat(), [m], m)
    assert favorite.row() == "Handy commands. Radar, Claude"
    assert favorite.row("Radar two", gone=True) == "Handy commands. Radar two, Claude, chat gone"
    question = message("Which one?", "2", USER, stamp="")
    assert message_favorite(chat(), [question], question).row() == "Which one? Radar, You"
    code = message("```bash\nls\n```", "3", stamp="")
    assert message_favorite(chat(), [code], code).row() == "Code block, Bash, 1 line. Radar, Claude"


def test_copy_has_the_message_and_its_detail_without_the_apps_own_lines():
    m = message("Setup sent", "1", detail="Exactly this", cost="Cost: 1 cent", note="A timer won't run.")
    assert message_favorite(chat(), [m], m).whole == "Setup sent\n\nExactly this"


# -- a backup ----------------------------------------------------------------


def backed_up(key, native, provider="claude"):
    return SimpleNamespace(source_key=key, native_id=native, provider=provider)


def test_a_restore_brings_back_what_belongs_to_the_chats_restored(tmp_path, store):
    theirs = FavoritesStore(tmp_path / "theirs.json")
    m = message("x", "1")
    for key in ("terminal:one", "terminal:two", "own:gone", "own:bad"):
        info = chat(key, key.split(":")[1])
        theirs.set_chat(info, True)
        theirs.add(message_favorite(info, [m], m))
    sessions = [backed_up("terminal:one", "one"), backed_up("terminal:two", "two"),
                backed_up("own:bad", "bad")]
    given = from_backup(theirs, sessions, {"terminal:one": "imported:1"}, ["own:bad"], {})
    assert store.restore(*given) == 3
    # One's with its restored chat; two wasn't chosen; the third's chat was
    # gone before the backup and the last couldn't be read, so their copies
    # are all there is.
    assert [c.chat_key for c in store.chats()] == ["imported:1"]
    assert {f.chat_key for f in store.messages()} == {"imported:1", "own:gone", "own:bad"}
    # Again adds nothing.
    assert store.restore(*given) == 0 and len(again(store).messages()) == 3
    assert len(store.chats()) == 1


def test_a_restore_finds_a_chat_whose_key_changed_since_it_was_marked(tmp_path, store):
    theirs = FavoritesStore(tmp_path / "theirs.json")
    m = message("x", "1")
    theirs.set_chat(chat("terminal:a"), True)
    theirs.add(message_favorite(chat("terminal:a"), [m], m))
    store.restore(*from_backup(theirs, [backed_up("local_9", "a")], {"local_9": "imported:1"},
                               [], {}))
    restored = chat("imported:1", "a", provider="imported")
    assert store.has_chat(restored) and len(store.in_chat(restored)) == 1


def test_a_restore_puts_a_conversations_favorites_in_its_members_chats(tmp_path, store):
    theirs = FavoritesStore(tmp_path / "theirs.json")
    talk = chat("agents:t", "t", provider="agents")
    ours = [message("Built it.", "1:m1")]
    theirs.add(message_favorite(talk, ours, ours[0]))
    store.restore(*from_backup(
        theirs, [backed_up("own:a", "a"), backed_up("codex:b", "b", "codex")],
        {"own:a": "imported:1", "codex:b": "imported:2"}, [],
        {"agents:t": [("claude", "a"), ("codex", "b")]}))
    [kept] = store.in_chat(chat("imported:2", "b", provider="imported"))
    assert locate([message("Built it.", "m1")], kept) == 0


def test_a_restore_on_the_same_computer_doesnt_add_what_is_there(tmp_path, store):
    m = message("x", "1")
    store.add(message_favorite(chat(), [m], m))
    theirs = FavoritesStore(tmp_path / "theirs.json")
    theirs.add(message_favorite(chat(), [m], m))
    assert store.restore(*from_backup(theirs, [backed_up("own:a", "a")],
                                      {"own:a": "imported:1"}, [], {})) == 0
    assert len(store.messages()) == 1


def test_what_a_restore_says_of_favorites():
    from thechatplace.imported_store import RestoreOutcome, restore_summary
    none = {"added": 0, "updated": 0, "unchanged": 0, "failed": 0}
    assert restore_summary(RestoreOutcome({**none, "added": 1}, favorites_added=2)).endswith(
        "2 favorite messages are in Tools, Favorite Messages.")
    assert restore_summary(RestoreOutcome(none, favorites_added=1)) == (
        "The backup has no chats to restore. 1 favorite message is in Tools, Favorite Messages.")
    assert restore_summary(RestoreOutcome({**none, "added": 1})).endswith("marked as imported.")


def test_back_up_now_has_them(tmp_path, monkeypatch):
    from thechatplace import backup, platform_paths
    monkeypatch.setattr(platform_paths, "app_data_dir", lambda: tmp_path)
    monkeypatch.setattr(platform_paths, "claude_home", lambda: tmp_path / "claude")
    FavoritesStore().set_chat(chat(), True)
    assert "thechatplace/data/favorites.json" in [i.arcname for i in backup.tcp_inventory().items]


# -- rows and the filter -----------------------------------------------------


def test_a_favorite_chat_says_so_after_its_title():
    info = chat()
    plain = info.list_line(0)
    info.favorite = True
    assert "favorite" not in plain and info.list_line(0) == plain.replace("Radar, ", "Radar, favorite, ")
    assert DEFAULT_FIELDS[:2] == DEFAULT_EXPRESS_FIELDS[:2] == ["title", "favorite"]


def test_a_favorite_message_says_so_first():
    parts = {"speaker": "Claude", "message": "Done.", "favorite": "Favorite"}
    assert join_row(parts, DEFAULT_MESSAGE_FIELDS) == "Favorite. Claude: Done."
    parts["favorite"] = ""
    assert join_row(parts, DEFAULT_MESSAGE_FIELDS) == "Claude: Done."
    assert message_columns.MESSAGE_FIELD_IDS[0] == "favorite"


def test_the_filter_can_show_only_favorites():
    yes, no = chat("own:a", "a"), chat("own:b", "b")
    yes.favorite = True
    context = sf.Context([yes, no])
    only = sf.DEFAULT.with_cleared(sf.FAVORITE, {"no"})
    assert [s.key for s in (yes, no) if sf.matches(s, only)] == ["own:a"]
    assert sf.said(only, context, 1) == "Showing favorites: 1 of 2 chats."
    others = sf.DEFAULT.with_cleared(sf.FAVORITE, {"yes"})
    assert sf.describe(others, context) == "chats that aren't favorites"
    # A filter saved before there were favorites shows them all.
    assert sf.SessionFilter.from_json({"status": []}).cleared_in(sf.FAVORITE) == frozenset()


def test_saved_columns_gain_it_once(tmp_path):
    from thechatplace.speech import SpeechSettings
    path = tmp_path / "settings.json"
    path.write_text(json.dumps({
        "session_fields": ["status", "title"], "provider_column_added": True,
        "charged_column_added": True, "cost_column_added": True,
        "express_fields": ["status"], "message_fields": ["message", "speaker"]}))
    settings = SpeechSettings.load(path)
    assert settings.session_fields == ["status", "title", "favorite"]
    assert settings.express_fields == ["favorite", "status"]
    assert settings.message_fields == ["favorite", "message", "speaker"]
    for columns in (settings.session_fields, settings.express_fields, settings.message_fields):
        columns.remove("favorite")
    settings.save(path)
    kept = SpeechSettings.load(path)
    assert "favorite" not in kept.session_fields + kept.express_fields + kept.message_fields
