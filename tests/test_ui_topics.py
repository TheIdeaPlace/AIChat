"""Topics (#780) in the window. These tests construct windows: run them in
the VM or CI only."""
import pytest

wx = pytest.importorskip("wx")

from test_ui_hidden import (env, fake_runner, frame, messages_state,  # noqa: F401,E402
                            select, settle)
from fake_env import add_transcript, now_ms, pump  # noqa: E402
from records import assistant_block, text_block, user_text  # noqa: E402
from thechatplace.claude_cli import TurnEvent  # noqa: E402
from thechatplace.own_store import OwnSession  # noqa: E402
from thechatplace.transcript import TOPIC, USER  # noqa: E402

SAID = "New topic. Earlier messages stay here for you and aren't sent to Claude."


def chat(frame, env, records=None, title="Support"):
    folder = env["tmp"] / "work"
    folder.mkdir(exist_ok=True)
    frame.store.add(OwnSession("own-t", title, str(folder), model="sonnet", started=True,
                               permission_mode="acceptEdits", last_activity_ms=now_ms()))
    if records is None:
        records = [user_text("First question"),
                   assistant_block(text_block("First answer"), "m1")]
    if records:
        add_transcript(env, str(folder), "own-t", records)
    frame.refresh_sessions(force=True, resort=True)
    settle(frame)
    select(frame, title)
    frame.on_open_session()
    assert pump(lambda: frame._chat_loaded)
    return folder


def rows(frame):
    return [m.kind for m in frame._visible_messages()]


def new_topic(frame):
    frame.on_new_topic()
    current = frame._open.cli_session_id
    assert pump(lambda: frame._visible_messages()
                and frame._visible_messages()[-1].topic == current)
    settle(frame)
    return current


def second_topic(frame, env, folder):
    current = new_topic(frame)
    add_transcript(env, str(folder), current, [
        user_text("Second question"), assistant_block(text_block("Second answer"), "m2")])
    frame._refresh_chat()
    assert pump(lambda: len(rows(frame)) == 6)
    return current


def test_a_new_topic_keeps_the_row_and_sends_nothing_earlier(frame, env, fake_runner):
    chat(frame, env)
    key, count = frame._open.key, frame.session_list.GetCount()
    frame.reply_text.SetValue("Second question")
    current = new_topic(frame)
    assert env["feedback"][-1] == SAID
    assert current != "own-t" and frame._open.key == key
    assert frame.session_list.GetCount() == count  # no second row for it
    assert rows(frame)[0] == TOPIC and rows(frame)[-1] == TOPIC
    assert "topic 2" in messages_state(frame)
    assert frame.reply_text.GetValue() == "Second question"  # what you'd typed is kept
    frame.on_send()
    command = fake_runner.instances[-1].command
    assert "--resume" not in command
    assert command[command.index("--session-id") + 1] == current
    assert command[command.index("--model") + 1] == "sonnet"


def test_new_topic_is_refused_while_a_turn_runs(frame, env, fake_runner):
    chat(frame, env)
    frame.reply_text.SetValue("Go")
    frame.on_send()
    frame.on_new_topic()
    assert SAID not in env["feedback"]
    assert frame._open.cli_session_id == "own-t" and frame.store.get("own-t").topics == []


def test_new_topic_is_refused_in_an_empty_topic_and_in_other_chats(frame, env):
    chat(frame, env)
    current = new_topic(frame)
    frame.on_new_topic()
    assert env["feedback"][-1] == ("This topic has no messages yet. Send one before you start "
                                   "a new topic.")
    assert frame._open.cli_session_id == current
    select(frame, "Quiet one")
    frame.on_open_session()
    assert pump(lambda: frame._chat_loaded)
    frame.on_new_topic()
    assert env["feedback"][-1] == ("Topics are only for Claude chats started in "
                                   "The Chat Place.")


def test_a_list_read_before_the_topic_never_takes_the_chat_back(frame, env):
    chat(frame, env)
    old = frame._snapshot
    old_info = frame.store.get("own-t").to_info()
    current = new_topic(frame)
    old.sessions = [old_info if s.key == old_info.key else s for s in old.sessions]
    frame._snapshot_busy = True
    frame._apply_snapshot(old, [], {}, True, False, running=set())
    assert frame._open.cli_session_id == current
    settle(frame)
    assert frame._open.cli_session_id == current


def test_moving_between_topics(frame, env):
    folder = chat(frame, env)
    second_topic(frame, env, folder)
    frame.chat_list.SetSelection(5)
    frame.on_previous_topic()
    assert frame.chat_list.GetSelection() == 3  # the start of the one you're in
    frame.on_previous_topic()
    assert frame.chat_list.GetSelection() == 0
    frame.on_previous_topic()
    assert env["feedback"][-1] == "No previous topic."
    frame.on_next_topic()
    assert frame.chat_list.GetSelection() == 3
    frame.on_next_topic()
    assert env["feedback"][-1] == "No next topic."


def test_a_chat_with_one_topic_says_so(frame, env):
    chat(frame, env)
    frame.on_next_topic()
    assert env["feedback"][-1] == "This chat has only one topic."


def test_go_to_topic_lists_them_on_the_one_youre_in(frame, env, monkeypatch):
    folder = chat(frame, env)
    second_topic(frame, env, folder)
    seen = {}

    def answer(dialog):
        seen["at"] = dialog.GetSelection()
        dialog.SetSelection(0)
        return wx.ID_OK
    monkeypatch.setattr(wx.SingleChoiceDialog, "ShowModal", answer)
    frame.chat_list.SetSelection(5)
    frame.on_go_to_topic()
    assert seen["at"] == 1
    assert frame.chat_list.GetSelection() == 0


def test_renaming_a_topic_changes_its_row(frame, env, monkeypatch):
    folder = chat(frame, env)
    current = second_topic(frame, env, folder)
    frame.chat_list.SetSelection(1)
    monkeypatch.setattr(wx.TextEntryDialog, "ShowModal", lambda self: wx.ID_OK)
    monkeypatch.setattr(wx.TextEntryDialog, "GetValue", lambda self: "Sounds")
    frame.on_rename_topic()
    assert env["feedback"][-1] == "Topic 1 is now Sounds."
    assert pump(lambda: "Sounds" in frame.chat_list.GetString(0))
    assert frame.store.get(current).topics[0]["title"] == "Sounds"


def test_branch_from_an_earlier_topic_copies_that_session(frame, env, fake_runner):
    folder = chat(frame, env)
    second_topic(frame, env, folder)
    frame.chat_list.SetSelection(2)
    frame.on_branch_from_here()
    own = frame.store.get(frame._open.cli_session_id)
    assert own.fork_source == "own-t" and own.topics == []


def test_claude_choosing_another_id_keeps_the_topics(frame, env, fake_runner):
    chat(frame, env)
    current = new_topic(frame)
    key = frame._open.key
    frame.reply_text.SetValue("Second question")
    frame.on_send()
    frame._on_turn_event({"id": current}, "Support",
                         TurnEvent("started", session_id="chosen"))
    assert frame._open.key == key
    assert frame.store.get("chosen").native_ids() == ["own-t", "chosen"]


def test_deleting_permanently_deletes_every_topic(frame, env, monkeypatch):
    folder = chat(frame, env)
    current = second_topic(frame, env, folder)
    gone = []
    monkeypatch.setattr("thechatplace.ui.main_frame._delete_transcript",
                        lambda path: gone.append(path.stem))
    asked = []
    monkeypatch.setattr(wx, "MessageBox", lambda text, *a, **k: asked.append(text) or wx.YES)
    frame.on_delete_permanently()
    assert "All 2 of its topics" in asked[0]
    assert pump(lambda: sorted(gone) == sorted(["own-t", current]))


def test_dividers_arent_counted_as_messages(frame, env):
    folder = chat(frame, env)
    second_topic(frame, env, folder)
    select(frame, "Quiet one")
    frame.on_open_session()
    assert pump(lambda: frame._chat_loaded)
    select(frame, "Support")
    frame.on_open_session()
    assert pump(lambda: any("4 messages in 2 topics" in said for said in env["feedback"]))
    assert sum(1 for kind in rows(frame) if kind == USER) == 2
