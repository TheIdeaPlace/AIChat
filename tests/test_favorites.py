"""Favorites (#312): what's kept, finding a message again, and what a
deleted chat and a restored backup do to them."""
import json
from dataclasses import replace

import pytest

from thechatplace import favorites, message_columns
from thechatplace import session_filter as sf
from thechatplace.favorites import FavoritesStore, find_all, from_backup, locate, message_favorite
from thechatplace.message_columns import DEFAULT_MESSAGE_FIELDS, join_row
from thechatplace.sessions import DEFAULT_EXPRESS_FIELDS, DEFAULT_FIELDS, SessionInfo
from thechatplace.transcript import ASSISTANT, USER, ChatMessage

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
    store.set_chat("own:a", True)
    store.add(message_favorite(chat(), messages, messages[1]))
    loaded = again(store)
    assert loaded.chats() == ["own:a"] and loaded.has_chat("own:a")
    [kept] = loaded.messages()
    assert (kept.text, kept.title, kept.who, kept.message_key) == (CODE, "Radar", "Claude", "m1")
    # The code is exactly as written, tabs and all.
    assert [b.code for b in kept.code_blocks()] == ["git status\n\tgit log -1", "print('hi')"]
    loaded.set_chat("own:a", False)
    loaded.remove(kept.id)
    assert not again(store).chats() and not again(store).messages()


def test_the_one_marked_last_is_first(store):
    one, two = message("one", "1"), message("two", "2")
    store.add(replace(message_favorite(chat(), [one, two], two), added_ms=1))
    store.add(replace(message_favorite(chat(), [one, two], one), added_ms=2))
    assert [m.text for m in store.messages()] == ["one", "two"]


@pytest.mark.parametrize("text", [
    "not json", "[]", '{"version": 1, "chats": {}, "messages": []}',
    '{"version": 2, "chats": [], "messages": []}',
    '{"version": 1, "chats": ["own:a"], "messages": [{"id": "x"}]}',
    '{"version": 1, "chats": [], "messages": [{"id": "x", "chat_key": "own:a", "provider": "claude",'
    ' "native_id": "a", "title": "t", "message_key": 5}]}'])
def test_a_file_it_cant_read_is_never_written_over(tmp_path, text):
    path = tmp_path / "favorites.json"
    path.write_text(text, encoding="utf-8")
    store = FavoritesStore(path)
    assert store.load_error
    with pytest.raises(OSError):
        store.set_chat("own:b", True)
    assert not store.has_chat("own:b") and path.read_text(encoding="utf-8") == text


def test_a_change_that_cant_be_saved_isnt_made(store, monkeypatch):
    def refuse(path, payload):
        raise OSError("disk full")
    monkeypatch.setattr(favorites, "atomic_write_json", refuse)
    with pytest.raises(OSError):
        store.set_chat("own:a", True)
    assert not store.has_chat("own:a") and store.revision == 0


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
    store.set_chat("own:a", True)
    store.add(message_favorite(chat(), [m], m))
    store.rename_key("own:a", "own:b", "b")
    assert store.chats() == ["own:b"]
    assert store.in_chat(chat("own:b", "b")) and not store.in_chat(chat())


def test_a_chat_is_known_by_its_own_id_when_its_row_has_another_key(store):
    m = message("x", "1")
    store.add(message_favorite(chat("terminal:a"), [m], m))
    assert store.in_chat(chat("local_9", "a"))
    # Two restored chats can have one id, so those go by their key alone.
    assert not store.in_chat(chat("imported:1", "a", provider="imported"))
    assert not store.in_chat(chat("codex:a", "a", provider="codex"))


def test_deleting_a_chat_keeps_its_messages(store):
    m = message(CODE, "1")
    store.set_chat("own:a", True)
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


def test_a_restore_brings_back_what_belongs_to_the_chats_restored(tmp_path, store):
    theirs = FavoritesStore(tmp_path / "theirs.json")
    m = message("x", "1")
    for key in ("terminal:one", "terminal:two", "own:gone"):
        theirs.set_chat(key, True)
        theirs.add(message_favorite(chat(key, key.split(":")[1]), [m], m))
    given = from_backup(theirs, {"terminal:one": "imported:1"}, ["terminal:one", "terminal:two"])
    assert store.restore(*given) == 2
    # One's with its restored chat; two wasn't chosen; the third's chat was
    # gone before the backup, so its copy is all there is.
    assert store.chats() == ["imported:1"]
    assert {f.chat_key for f in store.messages()} == {"imported:1", "own:gone"}
    # Again adds nothing.
    assert store.restore(*given) == 0 and len(again(store).messages()) == 2


def test_a_restore_on_the_same_computer_doesnt_add_what_is_there(tmp_path, store):
    m = message("x", "1")
    store.add(message_favorite(chat(), [m], m))
    theirs = FavoritesStore(tmp_path / "theirs.json")
    theirs.add(message_favorite(chat(), [m], m))
    assert store.restore(*from_backup(theirs, {"own:a": "imported:1"}, ["own:a"])) == 0
    assert len(store.messages()) == 1


def test_back_up_now_has_them(tmp_path, monkeypatch):
    from thechatplace import backup, platform_paths
    monkeypatch.setattr(platform_paths, "app_data_dir", lambda: tmp_path)
    monkeypatch.setattr(platform_paths, "claude_home", lambda: tmp_path / "claude")
    FavoritesStore().set_chat("own:a", True)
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
