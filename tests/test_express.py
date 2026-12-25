"""Express (#737) without wx: which chats it lists and in what order, what
its rows and the session list's row say, each provider's latest reply (never
your own message), its settings and its menu command."""
import json

import pytest

from records import assistant_block, lines, text_block, user_text
from thechatplace import agents, express, hub
from thechatplace.commands import MENU_BAR, command, menu_path
from thechatplace.express import EXPRESS_KEY, ExpressRow
from thechatplace.sessions import (DEFAULT_EXPRESS_FIELDS, EXPRESS_FIELD_IDS, FIELD_ACTIVITY,
                                   FIELD_IDS, FIELD_LAST_MESSAGE, FIELD_LAST_REPLY,
                                   FIELD_PROVIDER, FIELD_STATUS,
                                   FIELD_FAVORITE, FIELD_TITLE, IDLE, OWN, WORKING, SessionInfo,
                                   clean_express_fields)
from old_views import in_view
from thechatplace.speech import (EXPRESS_COUNT_DEFAULT, EXPRESS_COUNT_MAX, SpeechSettings)
from thechatplace.transcript import ASSISTANT, LastMessages
from thechatplace.ui_text import LAST_MESSAGE_LIMIT, REPLY_LIMIT


def chat(key, activity, reply="", message="", state=IDLE, provider="claude", **extra):
    extra.setdefault("title", key.title())
    return SessionInfo(source=OWN, key=key, cwd=f"C:\\work\\{key}",
                       cli_session_id=key, last_activity_ms=activity, state=state,
                       last_reply=reply, last_message=message or (f"Claude: {reply}" if reply else ""),
                       provider=provider, **extra)


# -- which chats, and in what order ---------------------------------------------------


def test_newest_first_capped_and_empty_chats_left_out():
    shown = [chat("old", 1, "Done."), chat("new", 9, "Ready."), chat("empty", 20),
             chat("middle", 5, "", message="You: Hi")]
    rows = express.chats(shown, 10)
    # "empty" has nothing in it yet; "middle" has your message, so it's in.
    assert [r.key for r in rows] == ["new", "middle", "old"]
    assert [r.key for r in express.chats(shown, 2)] == ["new", "middle"]
    assert express.chats(shown, 0) == []


def test_only_the_chats_the_session_list_shows():
    """Express takes what the list shows (view, groups, hidden, filter):
    the window passes ``_in_current_view``'s result. A chat out of the view
    is out of Express; the Express row itself never becomes a chat."""
    codex = chat("codex", 3, "Tests pass.", provider="codex")
    claude = chat("claude", 4, "Fixed.")
    shown = [s for s in (codex, claude) if in_view(s, "provider:codex")]
    assert [r.key for r in express.chats(shown, 10)] == ["codex"]
    pinned = ExpressRow("Express, 1 chat")
    assert express.chats([pinned, claude], 10) == [claude]


def test_a_working_chat_shows_what_its_chat_shows_now():
    """Nothing is held back: a working chat's row is its newest line, as the
    end of the chat says it, never the reply from before the turn (bld01 held
    that, so a row lagged behind its chat)."""
    working = chat("a", 2, "Let me check the tests", state=WORKING)
    line = express.row_text(working, DEFAULT_EXPRESS_FIELDS, now_ms=2)
    assert line.startswith("A, Claude, working, Claude: Let me check the tests")


@pytest.mark.parametrize("order, list_order, keys", [
    # The session list's own order, whichever it is (#848).
    (express.ORDER_LIST, "newest", ["zed", "busy", "ask", "old"]),
    (express.ORDER_LIST, "status", ["ask", "busy", "zed", "old"]),
    # Any of the session list's orders, whatever the list's is.
    ("status", "newest", ["ask", "busy", "zed", "old"]),
    ("newest", "status", ["zed", "busy", "ask", "old"]),
    ("oldest", "status", ["old", "ask", "busy", "zed"]),
    ("title", "newest", ["ask", "busy", "old", "zed"]),
    ("folder", "newest", ["ask", "busy", "old", "zed"]),
])
def test_express_sorts_its_own_way(order, list_order, keys):
    from thechatplace.sessions import NEEDS_YOU
    rows = [chat("old", 1, "x"), chat("zed", 9, "x"), chat("busy", 5, "x", state=WORKING),
            chat("ask", 3, "x", state=NEEDS_YOU)]
    assert [r.key for r in express.sort(rows, order, list_order)] == keys


def test_express_offers_every_session_list_order_after_the_lists_own():
    """Sort Express is Same as the Session List, then Sort Sessions' orders
    with their own labels and words, so the two menus never disagree."""
    from thechatplace.sessions import SORT_ORDERS, SORT_SPOKEN
    assert express.ORDERS[0][0] == express.ORDER_LIST
    assert express.ORDERS[1:] == SORT_ORDERS
    assert all(express.ORDER_SPOKEN[value] == SORT_SPOKEN[value] for value, _ in SORT_ORDERS)
    access = [label[label.index("&") + 1].lower() for _value, label in express.ORDERS]
    assert len(set(access)) == len(access)


def test_sorting_never_changes_which_chats_are_in_express():
    """By title, a chat named "Zed" with the newest activity stays in, and an
    old "Aardvark" stays out: the count picks the newest, then they're sorted."""
    rows = [chat("aardvark", 1, "x"), chat("zed", 9, "x"), chat("mid", 5, "x")]
    shown = express.sort(express.chats(rows, 2), "title", "status")
    assert [r.key for r in shown] == ["mid", "zed"]


@pytest.mark.parametrize("saved, loaded", [
    # Unchosen or unknown: the session list's order.
    (None, express.ORDER_LIST),
    ("sideways", express.ORDER_LIST),
    (7, express.ORDER_LIST),
    # 0.6.5 test builds saved their default whole, so it's no choice (#848),
    # and By Name is By Title now.
    ("needs_you", express.ORDER_LIST),
    ("name", "title"),
    # Chosen orders stay.
    ("newest", "newest"),
    ("folder", "folder"),
    ("list", express.ORDER_LIST),
])
def test_a_saved_order_loads_as_the_session_list_unless_chosen(tmp_path, saved, loaded):
    assert SpeechSettings().express_order == express.DEFAULT_ORDER == express.ORDER_LIST
    path = tmp_path / "settings.json"
    path.write_text(json.dumps({} if saved is None else {"express_order": saved}),
                    encoding="utf-8")
    assert SpeechSettings.load(path).express_order == loaded


def test_a_chosen_order_survives_a_restart(tmp_path):
    path = tmp_path / "settings.json"
    settings = SpeechSettings()
    settings.express_order = "oldest"
    settings.save(path)
    assert SpeechSettings.load(path).express_order == "oldest"


def test_codex_reads_chats_active_since_first():
    """Codex reads a few histories a pass: a chat active since it was read
    is read before the round of unchanged ones, so its row isn't left blank
    behind them, and the round's place isn't moved by it."""
    from test_codex_provider import thread
    from thechatplace.providers.codex import CodexProvider, session_from_thread
    connection = _Histories()
    provider = CodexProvider(connection)
    provider.LAST_READ_BUDGET = 2
    rows = [session_from_thread(thread(str(i)), False) for i in range(4)]
    for _ in range(2):
        provider.fill_last_messages(rows)
    assert sorted(connection.calls) == ["0", "1", "2", "3"]
    cursor = provider._last_cursor
    # Every row is due its routine re-read; "3" has been active since, so
    # it goes first, and the round reads one more from where it was.
    provider.LAST_MESSAGE_SECONDS = 0
    rows[3].last_activity_ms += 1
    provider.fill_last_messages(rows)
    assert connection.calls[-2] == "3"
    assert connection.calls[-1] == str(cursor % 4)
    assert rows[3].last_message == "Codex: Ready"


def test_codex_reads_a_new_chat_on_the_next_pass():
    """A chat never read, the newest, is read next, not when the round
    reaches it: until then it has no line and isn't in Express."""
    from test_codex_provider import thread
    from thechatplace.providers.codex import CodexProvider, session_from_thread
    connection = _Histories()
    provider = CodexProvider(connection)
    provider.LAST_READ_BUDGET = 8
    rows = [session_from_thread(thread(str(i)), False) for i in range(200)]
    for _ in range(40):
        provider.fill_last_messages(rows)
    mark = len(connection.calls)
    new = session_from_thread(thread("new"), False)
    new.last_activity_ms = max(r.last_activity_ms for r in rows) + 1
    provider.fill_last_messages([new] + rows)
    assert connection.calls[mark] == "new" and new.last_message == "Codex: Ready"


def test_codex_busy_chats_never_stop_the_round():
    """However many chats are working (each active since its last read),
    one read a pass always goes to the round, so the rest are still read."""
    from test_codex_provider import thread
    from thechatplace.providers.codex import CodexProvider, session_from_thread
    connection = _Histories()
    provider = CodexProvider(connection)
    provider.LAST_READ_BUDGET = 8
    rows = [session_from_thread(thread(str(i)), False) for i in range(40)]
    for _ in range(10):
        provider.fill_last_messages(rows)
    provider.LAST_MESSAGE_SECONDS = 0
    mark = len(connection.calls)
    # Twelve chats busy, more than a pass's budget, for as many passes as
    # there are chats: the round still gets to every quiet one.
    for _ in range(len(rows)):
        for busy in rows[:12]:
            busy.last_activity_ms += 1
        provider.fill_last_messages(rows)
    quiet = {str(i) for i in range(12, 40)}
    assert quiet <= set(connection.calls[mark:])


class _Histories:
    """Codex's history reads, answered from ``history``; ``failing`` ids fail."""

    def __init__(self, failing=()):
        self.calls, self.failing = [], set(failing)

    def request(self, method, params):
        from test_codex_provider import history, history_pages
        if method == "thread/read":
            self.calls.append(params["threadId"])
            if params["threadId"] in self.failing:
                raise RuntimeError("read failed")
        pages = history_pages(history(params["threadId"]))
        return pages[{"thread/read": 0, "thread/turns/list": 1, "thread/items/list": 2}[method]]


def test_codex_a_read_newer_than_the_snapshot_keeps_the_row():
    """Discovery can hand out the previous snapshot while a job reads on: a
    read newer than the row isn't older text, so the row keeps it rather
    than drop out of Express for a pass."""
    from test_codex_provider import thread
    from thechatplace.providers.codex import CodexProvider, session_from_thread
    provider = CodexProvider(_Histories())
    newer = [session_from_thread(thread("one"), False)]
    newer[0].last_activity_ms += 5
    provider.fill_last_messages(newer)
    older = [session_from_thread(thread("one"), False)]  # the previous snapshot
    provider.cached_last_messages(older)
    assert older[0].last_message == "Codex: Ready"
    assert [r.key for r in express.chats(older, 10)] == [older[0].key]


def test_codex_more_chats_than_it_remembers_are_all_read_in_turn():
    """Past MAX_LAST_MESSAGES, chats pushed out of the cache wait their turn
    in the round, rather than go first every pass and starve the rest."""
    from test_codex_provider import thread
    from thechatplace.providers.codex import CodexProvider, session_from_thread
    connection = _Histories()
    provider = CodexProvider(connection)
    provider.LAST_READ_BUDGET, provider.MAX_LAST_MESSAGES = 8, 256
    rows = [session_from_thread(thread(str(i)), False) for i in range(300)]
    for _ in range(80):
        provider.fill_last_messages(rows)
    assert set(connection.calls) == {str(i) for i in range(300)}


def test_codex_a_failed_read_is_tried_first_again_after_a_backoff():
    """One failed read (a brief drop of the connection) doesn't leave a
    working chat out of Express for a whole round: after the backoff it's
    among the first reads again, after chats that never failed."""
    from test_codex_provider import thread
    from thechatplace.providers.codex import CodexProvider, session_from_thread
    connection = _Histories()
    provider = CodexProvider(connection)
    provider.LAST_READ_BUDGET = 2
    rows = [session_from_thread(thread(str(i)), False) for i in range(50)]
    for _ in range(30):
        provider.fill_last_messages(rows)  # every chat read once
    # A chat far from where the round is, so only going first reads it.
    target = (provider._last_cursor + 25) % len(rows)
    name = str(target)
    connection.failing.add(name)
    rows[target].last_activity_ms += 10  # the newest, working
    mark = len(connection.calls)
    provider.fill_last_messages(rows)
    assert connection.calls[mark:] == [name]  # first, and it failed
    connection.failing.clear()
    provider.LAST_MESSAGE_SECONDS = 0  # the backoff has passed
    rows[target].last_activity_ms += 1
    mark = len(connection.calls)
    provider.fill_last_messages(rows)
    assert connection.calls[mark] == name and rows[target].last_message == "Codex: Ready"


def test_codex_keeps_the_newest_chats_when_its_cache_is_full():
    """Past MAX_LAST_MESSAGES the oldest chats' lines are dropped, never the
    newest ones', which would leave them blank in Express for a pass."""
    from test_codex_provider import thread
    from thechatplace.providers.codex import CodexProvider, session_from_thread
    provider = CodexProvider(_Histories())
    provider.LAST_READ_BUDGET, provider.MAX_LAST_MESSAGES = 8, 20
    rows = [session_from_thread(thread(str(i)), False) for i in range(60)]
    for i, row in enumerate(rows):
        row.last_activity_ms += i  # "59" is the newest
    newest = {r.identity for r in rows[-10:]}
    provider.LAST_MESSAGE_SECONDS = 0  # every pass re-reads, as after half a minute
    for passes in range(40):
        provider.fill_last_messages(rows)
        if passes >= 2:  # by now each of the newest has been read once
            assert newest <= set(provider._last_messages), passes
            again = [session_from_thread(thread(str(i)), False) for i in range(60)]
            for i, row in enumerate(again):
                row.last_activity_ms += i
            provider.cached_last_messages(again)
            assert all(r.last_message for r in again[-10:]), passes


def test_codex_a_chat_whose_read_keeps_failing_doesnt_stop_the_rest():
    from test_codex_provider import thread
    from thechatplace.providers.codex import CodexProvider, session_from_thread
    connection = _Histories()
    provider = CodexProvider(connection)
    provider.LAST_READ_BUDGET = 2
    rows = [session_from_thread(thread(str(i)), False) for i in range(3)]
    for _ in range(3):
        provider.fill_last_messages(rows)
    connection.failing.add("0")
    rows[0].last_activity_ms += 1
    provider.fill_last_messages(rows)      # "0" goes first, and fails
    assert connection.calls[-1] == "0"
    # Within its backoff it isn't first, so new chats are still read while
    # it works and its reads keep failing.
    new = [session_from_thread(thread(f"n{i}"), False) for i in range(3)]
    mark = len(connection.calls)
    for _ in range(3):
        rows[0].last_activity_ms += 1
        provider.fill_last_messages(new + rows)
    assert {"n0", "n1", "n2"} <= set(connection.calls[mark:])


def test_frozen_order_keeps_your_row_and_adds_new_chats_at_the_end():
    before = ["b", "a", "c"]
    a, b, c, d = (chat(k, t, "x") for k, t in (("a", 10), ("b", 5), ("c", 1), ("d", 20)))
    listed = [d, a, b, c]
    rows = listed[:3]  # c has dropped out of the newest three
    frozen = express.ordered(before, rows, listed, frozen=True)
    assert [r.key for r in frozen] == ["b", "a", "c", "d"]
    unfrozen = express.ordered(before, rows, listed, frozen=False)
    assert [r.key for r in unfrozen] == ["d", "a", "b"]
    # A chat gone from the list goes from Express too, even frozen.
    assert [r.key for r in express.ordered(before, [a, b], [a, b], True)] == ["b", "a"]


# -- what it says -----------------------------------------------------------------------


@pytest.mark.parametrize("rows, said", [
    ([], "Express, no chats"),
    ([chat("a", 1, "x")], "Express, 1 chat"),
    ([chat("a", 1, "x", unread=True), chat("b", 2, "y")], "Express, 2 chats, 1 with a new reply"),
    ([chat("a", 1, "x", unread=True), chat("b", 2, "y", unread=True)],
     "Express, 2 chats, 2 with new replies"),
    ([chat("a", 1, "x", state="needs you"), chat("b", 2, "y", state=WORKING),
      chat("c", 3, "z", state=WORKING, unread=True)],
     "Express, 3 chats, 1 needs you, 2 working, 1 with a new reply"),
    ([chat("a", 1, "x", state="needs you"), chat("b", 2, "y", state="needs you")],
     "Express, 2 chats, 2 need you"),
])
def test_the_session_lists_express_row(rows, said):
    assert express.summary(rows) == said


def test_heading_and_reply_title():
    assert express.heading(7) == "Express, 7 chats"
    assert express.heading(1) == "Express, 1 chat"
    info = chat("notes", 1, "x", title="Release & notes")
    assert express.reply_title(info) == "Reply to Release & notes (Claude)"
    assert express.reply_title(chat("c", 1, "x", provider="codex-api")) == "Reply to C (Codex)"
    conversation = chat("j", 1, "x", provider="agents", provider_label="Claude + Codex")
    assert express.reply_title(conversation) == "Reply to J (Claude + Codex)"


def test_rows_read_the_chosen_columns_and_the_reply_cut_short():
    long = " ".join(["word"] * 400)
    info = chat("build", 1, long)
    columns = [FIELD_TITLE, FIELD_PROVIDER, FIELD_LAST_REPLY, FIELD_ACTIVITY]
    line = express.row_text(info, columns, now_ms=60_001)
    assert line.startswith("Build, Claude, word word")
    assert line.endswith(", active 1 minute ago")
    reply_part = line.split(", ")[2]
    assert len(reply_part) <= LAST_MESSAGE_LIMIT + 1
    whole = express.row_text(info, columns, now_ms=60_001, whole=True)
    assert long in whole
    # The default: name, provider, what it's doing, its newest line, when.
    assert express.row_text(chat("t", 1, "Done."), DEFAULT_EXPRESS_FIELDS, now_ms=60_001) == (
        "T, Claude, idle, Claude: Done., active 1 minute ago")
    assert express.row_text(info, [FIELD_STATUS, FIELD_TITLE]) == "idle, Build"
    # Never empty: with nothing in any shown column, the name.
    assert express.row_text(chat("quiet", 0), [FIELD_LAST_REPLY]) == "Quiet"


def test_express_row_stands_in_for_a_session_row():
    row = ExpressRow("Express, 3 chats")
    assert row.key == EXPRESS_KEY and row.list_line(0, ["title"]) == "Express, 3 chats"
    assert not isinstance(row, SessionInfo)


# -- each provider's latest reply ------------------------------------------------------


def write(path, records):
    path.write_text("\n".join(lines(*records)) + "\n", encoding="utf-8")
    return path


def test_claude_reply_is_never_your_own_message(tmp_path, monkeypatch):
    path = write(tmp_path / "t.jsonl", [user_text("Fix it"),
                                        assistant_block(text_block("**Fixed** it."), "m1"),
                                        user_text("Now the tests")])
    cache = LastMessages()
    message, reply = cache.get_both(path)
    assert message.text == "Now the tests"
    assert (reply.kind, reply.text) == (ASSISTANT, "**Fixed** it.")
    info = chat("a", 1)
    monkeypatch.setattr(SessionInfo, "transcript_path", lambda self: path)
    monkeypatch.setattr(hub, "_NO_TRANSCRIPT", {})
    hub.fill_last_messages([info], cache)
    assert info.last_message == "You: Now the tests"
    assert info.last_reply == "Fixed it."  # one plain line, no marks
    assert cache.reads == 1  # one read for both


def test_claude_reply_found_past_a_long_run_of_your_messages(tmp_path):
    from thechatplace.transcript import _tail_messages
    records = [assistant_block(text_block("The answer."), "m1")]
    records += [user_text("more " * 40) for _ in range(30)]
    path = write(tmp_path / "t.jsonl", records)
    with open(path, "rb") as handle:
        message, reply = _tail_messages(handle, path.stat().st_size, (512, 2048, 1 << 20))
    assert message.text.startswith("more") and reply.text == "The answer."


def test_claude_with_no_reply_yet(tmp_path):
    path = write(tmp_path / "t.jsonl", [user_text("Hello?")])
    message, reply = LastMessages().get_both(path)
    assert message.text == "Hello?" and reply is None


def test_a_long_reply_is_kept_to_its_limit(tmp_path, monkeypatch):
    path = write(tmp_path / "t.jsonl", [assistant_block(text_block("word " * 2000), "m1")])
    info = chat("a", 1)
    monkeypatch.setattr(SessionInfo, "transcript_path", lambda self: path)
    monkeypatch.setattr(hub, "_NO_TRANSCRIPT", {})
    hub.fill_last_messages([info], LastMessages())
    assert 0 < len(info.last_reply) <= REPLY_LIMIT + 1


def test_codex_reply_is_never_your_own_message():
    from test_codex_provider import Connection, thread
    from thechatplace.providers.codex import CodexProvider, session_from_thread
    data = thread("one", turns=[{"id": "turn-1", "startedAt": 100, "items": [
        {"type": "userMessage", "id": "u1", "content": [{"type": "text", "text": "Hi"}]},
        {"type": "agentMessage", "id": "a", "text": "Ready when you are"},
        {"type": "userMessage", "id": "u2", "content": [{"type": "text", "text": "Go"}]},
    ]}])
    provider = CodexProvider(Connection([{"thread": data}]))
    rows = [session_from_thread(thread("one"), False)]
    provider.fill_last_messages(rows)
    assert rows[0].last_message == "You: Go"
    assert rows[0].last_reply == "Ready when you are"
    again = [session_from_thread(thread("one"), False)]
    provider.cached_last_messages(again)  # what discovery's outage keeps
    assert again[0].last_reply == "Ready when you are"
    again[0].last_activity_ms += 1
    provider.cached_last_messages(again)  # active since: not known
    assert again[0].last_reply == ""


def test_copilot_reply(tmp_path):
    from test_copilot_provider import ONE, answered_turn, write_session
    from thechatplace.providers.copilot import CopilotProvider
    write_session(tmp_path, ONE, answered_turn(answer="All done"))
    provider = CopilotProvider(tmp_path)
    sessions = provider.collect().sessions
    provider.fill_last_messages(sessions)
    assert sessions[0].last_reply == "All done"
    again = provider.collect().sessions
    provider.cached_last_messages(again)
    assert again[0].last_reply == "All done"


def test_an_agent_conversations_reply_is_its_latest_members():
    claude = chat("c1", 10, "Plan written.")
    codex = chat("x1", 20, "Tests pass.", provider="codex")
    members = [agents.Member("claude", "c1", "Claude"), agents.Member("codex", "x1", "Codex")]
    conversation = agents.new_conversation("Pair", members)
    rows = agents.rows([claude, codex], [conversation])
    row = next(r for r in rows if r.provider == agents.AGENTS)
    assert row.last_reply == "Codex: Tests pass."
    assert [r.key for r in express.chats(rows, 10)] == [row.key]


# -- settings and the menu ---------------------------------------------------------------


def test_settings_off_by_default_and_kept(tmp_path):
    settings = SpeechSettings()
    assert not settings.express_enabled
    assert settings.express_count == EXPRESS_COUNT_DEFAULT == 10
    assert settings.express_fields == DEFAULT_EXPRESS_FIELDS == [
        FIELD_TITLE, FIELD_FAVORITE, FIELD_PROVIDER, FIELD_STATUS, FIELD_LAST_MESSAGE,
        FIELD_ACTIVITY]
    path = tmp_path / "settings.json"
    settings.express_enabled, settings.express_count = True, 25
    settings.express_fields = [FIELD_STATUS, FIELD_TITLE]
    settings.save(path)
    loaded = SpeechSettings.load(path)
    assert (loaded.express_enabled, loaded.express_count, loaded.express_fields) == (
        True, 25, [FIELD_STATUS, FIELD_TITLE])


@pytest.mark.parametrize("count", [0, 51, -3, "10", True, 2.5, None])
def test_a_count_out_of_range_is_the_default(tmp_path, count):
    path = tmp_path / "settings.json"
    path.write_text(json.dumps({"express_count": count, "express_enabled": "yes"}), encoding="utf-8")
    loaded = SpeechSettings.load(path)
    assert loaded.express_count == EXPRESS_COUNT_DEFAULT
    assert loaded.express_enabled is False  # only a real true turns it on
    path.write_text(json.dumps({"express_count": EXPRESS_COUNT_MAX}), encoding="utf-8")
    assert SpeechSettings.load(path).express_count == EXPRESS_COUNT_MAX


def test_express_columns_are_cleaned_and_separate_from_the_lists():
    assert clean_express_fields(["last_reply", "nonsense", "last_reply", "groups"]) == ["last_reply"]
    assert clean_express_fields("bad") == DEFAULT_EXPRESS_FIELDS
    assert clean_express_fields([]) == DEFAULT_EXPRESS_FIELDS
    # Last reply is Express's only: the session list never offers it.
    assert FIELD_LAST_REPLY in EXPRESS_FIELD_IDS and FIELD_LAST_REPLY not in FIELD_IDS


def test_bld01s_default_columns_become_the_new_default_once(tmp_path):
    """Saved by bld01 (no Express order yet) with exactly the old default:
    that was the default, not a choice, so it becomes the new one. Saved
    again it has an order, and the same columns chosen later are kept."""
    old = [FIELD_TITLE, FIELD_PROVIDER, FIELD_LAST_REPLY, FIELD_ACTIVITY]
    path = tmp_path / "settings.json"
    path.write_text(json.dumps({"express_fields": old}), encoding="utf-8")
    loaded = SpeechSettings.load(path)
    assert loaded.express_fields == DEFAULT_EXPRESS_FIELDS
    loaded.express_fields = list(old)  # chosen in Express Columns
    loaded.save(path)
    assert SpeechSettings.load(path).express_fields == old
    # Another bld01 choice is kept, with Favorite (#312) added once.
    path.write_text(json.dumps({"express_fields": [FIELD_TITLE, FIELD_LAST_REPLY]}),
                    encoding="utf-8")
    assert SpeechSettings.load(path).express_fields == [FIELD_TITLE, FIELD_FAVORITE,
                                                        FIELD_LAST_REPLY]


def test_a_screen_reader_hears_more_of_the_newest_line_when_its_the_reply():
    from thechatplace.ui_text import last_message_line, reply_line
    text = " ".join(["word"] * 300)
    long = reply_line(text)  # as Express keeps it: up to REPLY_LIMIT
    info = chat("build", 1, long, message=last_message_line("Claude", text))
    shown = express.row_text(info, DEFAULT_EXPRESS_FIELDS, now_ms=60_001)
    read = express.row_text(info, DEFAULT_EXPRESS_FIELDS, now_ms=60_001, whole=True)
    assert len(read) > len(shown) and f"Claude: {long}" in read
    # Your own message is only ever its line, even if it starts like the reply.
    yours = chat("mine", 1, "Yes do it and more", message="You: Yes do it")
    assert express.whole_newest_line(yours) == "You: Yes do it"
    # A newest line that isn't the reply stays as it is.
    other = chat("other", 1, "Different reply", message="Codex: Something else")
    assert express.whole_newest_line(other) == "Codex: Something else"


def test_view_sort_express_is_its_own_submenu():
    view = next(m for m in MENU_BAR if m.label == "&View")
    sort_express = next(m for m in view.items if getattr(m, "id", "") == "sort_express")
    assert sort_express.label == "Sort Ex&press"
    assert [v for v, _ in express.ORDERS] == express.ORDER_VALUES
    # Access keys in the View menu don't clash with it, nor in its items.
    keys = [item.label.split("&")[1][0].lower() for item in view.items
            if item is not None and "&" in item.label]
    assert len(keys) == len(set(keys))
    inner = [label.split("&")[1][0].lower() for _, label in express.ORDERS]
    assert len(inner) == len(set(inner)) == len(express.ORDERS)


def test_view_express_is_a_check_item():
    item = command("express_toggle")
    assert item.check and not item.key
    assert menu_path("express_toggle") == "View, Express"
    assert any(m.label == "&View" for m in MENU_BAR)
