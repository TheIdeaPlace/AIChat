"""Topics (#780) in the window. These tests construct windows: run them in
the VM or CI only."""
import pytest

wx = pytest.importorskip("wx")

from test_ui_hidden import (env, fake_runner, frame, messages_state,  # noqa: F401,E402
                            select, settle)
import fake_env  # noqa: E402
from fake_env import add_transcript, now_ms, pump  # noqa: E402
from markers import msaa  # noqa: E402
from records import assistant_block, text_block, user_text  # noqa: E402
from thechatplace.claude_cli import TurnEvent  # noqa: E402
from thechatplace import history_keeper, platform_paths  # noqa: E402
from thechatplace.own_store import OwnSession  # noqa: E402
from thechatplace.sessions import KEPT  # noqa: E402
from thechatplace.transcript import TOPIC, USER  # noqa: E402
from thechatplace.ui import rewind_chats  # noqa: E402
from thechatplace.ui.dialogs import CHOICE_DIALOG  # noqa: E402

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


def open_other(frame, title):
    """Another chat, opened as you would: from the session list."""
    frame.session_list.SetFocus()
    select(frame, title)
    frame.on_open_session()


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
    open_other(frame, "Quiet one")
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
    monkeypatch.setattr(CHOICE_DIALOG, "ShowModal", answer)
    frame.chat_list.SetSelection(5)
    frame.on_go_to_topic()
    assert seen["at"] == 1
    assert frame.chat_list.GetSelection() == 0


def type_a_name(monkeypatch, name, selected=None, after=lambda: None):
    """Rename Topic's dialog, never shown: ``name`` typed in it, then OK.
    ``selected`` gets what was selected as it opened; ``after`` runs while it's
    still up."""
    class Entry(wx.TextEntryDialog):
        def __init__(self, *a, **k):
            super().__init__(*a, **k)
            # Bound first, so it runs last: the click stops before wx's own
            # handler would end a modal loop that isn't running (GTK asserts).
            self.Bind(wx.EVT_BUTTON, lambda event: None, id=wx.ID_OK)

        def ShowModal(self):
            box = next(c for c in self.GetChildren() if isinstance(c, wx.TextCtrl))
            if selected is not None:
                selected.append(box.GetStringSelection())
            box.WriteText(name)  # as typing does: over what's selected
            click = wx.CommandEvent(wx.wxEVT_BUTTON, wx.ID_OK)
            click.SetEventObject(self.FindWindow(wx.ID_OK))
            self.GetEventHandler().ProcessEvent(click)
            after()
            return wx.ID_OK
    monkeypatch.setattr(wx, "TextEntryDialog", Entry)


def test_renaming_a_topic_changes_its_row(frame, env, monkeypatch):
    folder = chat(frame, env)
    current = second_topic(frame, env, folder)
    frame.chat_list.SetSelection(1)
    type_a_name(monkeypatch, "Sounds")
    frame.on_rename_topic()
    assert env["feedback"][-1] == "Topic 1 is now Sounds."
    assert pump(lambda: "Sounds" in frame.chat_list.GetString(0))
    assert frame.store.get(current).topics[0]["title"] == "Sounds"


def test_a_topic_name_that_cant_be_kept_is_told_once_the_box_has_closed(frame, env, monkeypatch):
    folder = chat(frame, env)
    second_topic(frame, env, folder)

    def fail(*_args, **_kwargs):
        raise OSError("disk full")
    monkeypatch.setattr(frame.store, "save", fail)

    def told():
        return [t for t in env["spoken"] if "disk full" in str(t)]
    seen = []
    type_a_name(monkeypatch, "Sounds", after=lambda: seen.append(told()))
    frame.on_rename_topic()
    assert seen == [[]] and len(told()) == 1
    own = frame.store.get(frame._open.cli_session_id)
    assert "Sounds" not in [own.topic_title] + [t["title"] for t in own.topics]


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
    open_other(frame, "Quiet one")
    assert pump(lambda: frame._chat_loaded)
    open_other(frame, "Support")
    assert pump(lambda: any("4 messages in 2 topics" in said for said in env["feedback"]))
    assert sum(1 for kind in rows(frame) if kind == USER) == 2


def online(frame, monkeypatch):
    """The loaded chat kept open, idle, only for Remote Control."""
    runner = frame._runners["own-t"] = fake_env.FakeRunner([], "", "", None)
    monkeypatch.setattr(type(frame), "_online_only", lambda self, r: r is runner)
    offline = []
    monkeypatch.setattr(type(frame), "_take_offline", lambda self, sid: offline.append(sid))
    return offline


def test_a_chat_only_online_starts_its_topic_at_once(frame, env, fake_runner, monkeypatch):
    # Waiting for its process to end left time to send to the old topic.
    chat(frame, env)
    offline = online(frame, monkeypatch)
    frame.on_new_topic()
    assert offline == ["own-t"] and env["feedback"][-1] == SAID
    current = frame._open.cli_session_id
    frame.reply_text.SetValue("Second question")
    frame.on_send()
    command = fake_runner.instances[-1].command
    assert "--resume" not in command
    assert command[command.index("--session-id") + 1] == current


def test_a_topic_that_cant_be_saved_leaves_the_chat_online(frame, env, monkeypatch):
    chat(frame, env)
    offline = online(frame, monkeypatch)

    def refuse(*_args):
        raise OSError("disk full")
    monkeypatch.setattr(frame.store, "start_topic", refuse)
    frame.on_new_topic()
    assert offline == [] and SAID not in env["feedback"]
    assert frame._open.cli_session_id == "own-t"


def test_a_cleaned_up_chat_goes_on_in_a_new_topic(frame, env, fake_runner):
    folder = chat(frame, env)
    keeper = history_keeper.keeper()
    assert pump(lambda: keeper.wait_idle() and keeper.records())
    platform_paths.transcript_path(str(folder), "own-t").unlink()
    frame.store.update("own-t", last_activity_ms=now_ms() + 1)
    frame.refresh_sessions(force=True)
    settle(frame)
    frame._on_chat_timer()  # each tick matches the reply box to the chat
    assert frame._open.source == KEPT and not frame.own_reply.IsShown()
    new_topic(frame)
    assert frame._open.is_own and frame.own_reply.IsShown() and not frame.desktop_reply.IsShown()
    assert "First question" in [m.text for m in frame._visible_messages()]
    frame.reply_text.SetValue("Second question")
    frame.on_send()
    assert "--resume" not in fake_runner.instances[-1].command


def test_an_earlier_topic_claude_code_no_longer_has_isnt_branched(frame, env, monkeypatch):
    folder = chat(frame, env)
    second_topic(frame, env, folder)
    platform_paths.transcript_path(str(folder), "own-t").unlink()
    said = []
    monkeypatch.setattr(wx, "MessageBox", lambda text, *a, **k: said.append(text) or wx.OK)
    before = len(frame.store.all())
    frame.chat_list.SetSelection(2)
    frame.on_branch_from_here()
    assert said == [rewind_chats.EARLIER_TOPIC_GONE]
    assert len(frame.store.all()) == before


def test_retry_in_an_earlier_topic_never_offers_its_files(frame, env, monkeypatch):
    folder = chat(frame, env, [
        user_text("First question"), assistant_block(text_block("First answer"), "m1"),
        user_text("Another"), assistant_block(text_block("Another answer"), "m2")])
    current = new_topic(frame)
    add_transcript(env, str(folder), current, [user_text("Second question")])
    plans = []

    class Answers(rewind_chats.RewindDialog):
        def __init__(self, parent, plan, **options):
            plans.append(plan)
            super().__init__(parent, plan, **options)

        def ShowModal(self):
            return wx.ID_CANCEL
    monkeypatch.setattr(rewind_chats, "RewindDialog", Answers)
    frame.chat_list.SetSelection(3)
    assert frame._selected_message().text == "Another"
    frame.on_rewind_to_here()
    assert plans[0].files_problem == rewind_chats.EARLIER_TOPIC_FILES


def test_a_topics_new_name_is_in_its_row_before_you_are_back_on_it(frame, env, monkeypatch):
    folder = chat(frame, env)
    second_topic(frame, env, folder)
    frame.chat_list.SetSelection(0)
    seen, selected = [], []
    type_a_name(monkeypatch, "Sounds", selected, lambda: seen.append(frame.chat_list.GetString(0)))
    frame.on_rename_topic()
    assert selected == ["First question"]
    assert len(seen) == 1 and seen[0].startswith("Topic 1: Sounds")
    assert env["feedback"].count("Topic 1 is now Sounds.") == 1


def test_a_landing_isnt_kept_for_another_chat(frame, env):
    chat(frame, env)
    frame.on_new_topic()
    open_other(frame, "Quiet one")
    assert frame._topic_landing is None


def test_a_topic_with_no_messages_isnt_exported(frame, env, monkeypatch):
    chat(frame, env)
    new_topic(frame)
    monkeypatch.setattr(wx.FileDialog, "ShowModal", lambda self: pytest.fail("nothing to save"))
    frame.chat_list.SetSelection(frame.chat_list.GetCount() - 1)
    frame.on_export_topic()
    assert env["feedback"][-1] == "This topic has no messages to export."


def test_exporting_counts_messages_not_dividers(frame, env, monkeypatch, tmp_path):
    folder = chat(frame, env)
    second_topic(frame, env, folder)
    out = tmp_path / "topic.md"
    monkeypatch.setattr(wx.FileDialog, "ShowModal", lambda self: wx.ID_OK)
    monkeypatch.setattr(wx.FileDialog, "GetPath", lambda self: str(out))
    monkeypatch.setattr(wx.FileDialog, "GetFilterIndex", lambda self: 0)
    frame.chat_list.SetSelection(1)
    frame.on_export_topic()
    assert pump(lambda: any("Exported Support, topic 1, 2 messages" in f
                            for f in env["feedback"]))
    text = out.read_text(encoding="utf-8")
    assert "First answer" in text and "Second answer" not in text


@msaa
def test_rename_topics_box_is_named_by_its_label_alone(frame, env, monkeypatch):
    """As Rename Session's (#1003): not by what an empty name does as well."""
    folder = chat(frame, env)
    second_topic(frame, env, folder)
    seen = []

    class Entry(wx.TextEntryDialog):
        def ShowModal(self):
            box = next(c for c in self.GetChildren() if isinstance(c, wx.TextCtrl))
            seen.append(box.GetPrevSibling().GetLabel())
            return wx.ID_CANCEL
    monkeypatch.setattr(wx, "TextEntryDialog", Entry)
    frame.on_rename_topic()
    assert seen == ["New name for topic 2:"]
