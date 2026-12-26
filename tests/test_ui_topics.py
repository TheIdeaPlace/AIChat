"""Topics (#780) in the window. These tests construct windows: run them in
the VM or CI only."""
import pytest

wx = pytest.importorskip("wx")

from test_ui_hidden import (_edge_key, env, fake_runner, frame, in_messages,  # noqa: F401,E402
                            messages_state, select, settle)
import fake_env  # noqa: E402
from fake_env import add_transcript, now_ms, pump  # noqa: E402
from markers import msaa  # noqa: E402
from records import assistant_block, text_block, user_text  # noqa: E402
from thechatplace.claude_cli import TurnEvent, new_session_id  # noqa: E402
from thechatplace import history_keeper, platform_paths, sound_events as se, topics  # noqa: E402
from thechatplace.own_store import OwnSession  # noqa: E402
from thechatplace.sessions import KEPT  # noqa: E402
from thechatplace.transcript import TOPIC, USER  # noqa: E402
from thechatplace.ui import rewind_chats  # noqa: E402
from thechatplace.ui import main_frame  # noqa: E402
from thechatplace.ui.dialogs import CHOICE_DIALOG  # noqa: E402

SAID = ("Your next message starts topic 2. Earlier messages stay here for you and aren't sent to "
        "Claude.")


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
    """The loaded chat with a new topic that has no messages yet, as builds
    before bld10 left one, and as one is for a moment once it's been sent to."""
    old, current = frame._open.cli_session_id, new_session_id()
    frame.store.start_topic(old, current)
    frame._change_topic(frame._open, old, current)
    frame._topic_changed(current)
    assert pump(lambda: frame._visible_messages()
                and frame._visible_messages()[-1].topic == current)
    settle(frame)
    return current


def second_topic(frame, env, folder):
    current = new_topic(frame)
    add_transcript(env, str(folder), current, [
        user_text("Second question"), assistant_block(text_block("Second answer"), "m2")])
    frame.store.update(current, started=True)
    frame._refresh_chat()
    assert pump(lambda: len(rows(frame)) == 6)
    return current


def name_box(frame):
    """What the reply box is called: its label and its accessible name agree."""
    shown = wx.Control.RemoveMnemonics(frame.reply_label.GetLabel())
    assert shown == getattr(frame, "_reply_name", "Your message")
    return shown


def nothing_changed(frame):
    own = frame.store.get("own-t")
    return own is not None and own.topics == [] and frame._open.cli_session_id == "own-t"


def type_a_name(monkeypatch, name, selected=None, after=lambda: None, asked=None):
    """New Topic's dialog, or Rename Topic's, never shown: ``name`` typed in it,
    then OK, or Escape for None. ``asked`` gets what the box is called and
    holds. ``selected`` gets what was selected as it opened; ``after`` runs while it's
    still up."""
    class Entry(wx.TextEntryDialog):
        def __init__(self, *a, **k):
            super().__init__(*a, **k)
            self.message = a[1]
            # Bound first, so it runs last: the click stops before wx's own
            # handler would end a modal loop that isn't running (GTK asserts).
            self.Bind(wx.EVT_BUTTON, lambda event: None, id=wx.ID_OK)

        def ShowModal(self):
            box = next(c for c in self.GetChildren() if isinstance(c, wx.TextCtrl))
            if selected is not None:
                selected.append(box.GetStringSelection())
            if asked is not None:
                asked.append((self.GetTitle(), self.message, box.GetValue()))
            if name is None:
                return wx.ID_CANCEL
            box.WriteText(name)  # as typing does: over what's selected
            click = wx.CommandEvent(wx.wxEVT_BUTTON, wx.ID_OK)
            click.SetEventObject(self.FindWindow(wx.ID_OK))
            self.GetEventHandler().ProcessEvent(click)
            after()
            return wx.ID_OK
    monkeypatch.setattr(wx, "TextEntryDialog", Entry)


def start(frame, monkeypatch, name=""):
    """New Topic, with ``name`` typed over the one offered."""
    type_a_name(monkeypatch, name or f"Topic {topics.next_number(topics_record(frame))}")
    frame.on_new_topic()


def topics_record(frame):
    return frame.store.get(frame._open.cli_session_id)


def send(frame, text):
    frame.reply_text.SetValue(text)
    frame.on_send()


# -- New Topic --------------------------------------------------------------------


def test_escape_in_new_topic_changes_nothing(frame, env, monkeypatch):
    """Kelly, Dec 26: it made the topic all the same."""
    chat(frame, env)
    before, said = topics_record(frame), len(env["feedback"])
    asked, selected = [], []
    type_a_name(monkeypatch, None, selected, asked=asked)
    frame.on_new_topic()
    assert asked == [("New Topic", "Topic name:", "Topic 2")]
    assert selected == ["Topic 2"]  # so typing replaces it
    assert topics_record(frame) == before and nothing_changed(frame)
    assert frame._aims == {} and name_box(frame) == "Your message"
    assert TOPIC not in rows(frame) and len(env["feedback"]) == said


def test_a_new_topic_isnt_in_the_chat_until_its_first_message_is_sent(frame, env, fake_runner,
                                                                      monkeypatch):
    chat(frame, env)
    key, count = frame._open.key, frame.session_list.GetCount()
    frame.reply_text.SetValue("Second question")
    start(frame, monkeypatch, "Billing")
    assert env["feedback"][-1] == SAID
    assert name_box(frame) == "Your message to new topic 2: Billing"
    assert messages_state(frame).endswith(", your message goes to new topic 2")
    assert nothing_changed(frame) and TOPIC not in rows(frame)
    assert frame.reply_text.GetValue() == "Second question"  # what you'd typed is kept
    settle(frame)
    frame.refresh_sessions(force=True)  # nor by a refresh
    settle(frame)
    assert nothing_changed(frame) and TOPIC not in rows(frame)
    frame.on_send()
    own = topics_record(frame)
    assert own.cli_session_id != "own-t" and [t["native_id"] for t in own.topics] == ["own-t"]
    assert (own.topic_title, own.topic_number) == ("Billing", 2)
    assert frame._open.key == key and frame.session_list.GetCount() == count
    command = fake_runner.instances[-1].command
    assert "--resume" not in command
    assert command[command.index("--session-id") + 1] == own.cli_session_id
    assert command[command.index("--model") + 1] == "sonnet"
    assert fake_runner.instances[-1].prompt == "Second question"
    assert frame.reply_text.GetValue() == "" and frame._aims == {}
    assert pump(lambda: rows(frame)[-1] == TOPIC and rows(frame)[0] == TOPIC)
    assert frame.chat_list.GetString(frame.chat_list.GetCount() - 1).startswith("Topic 2: Billing")
    assert messages_state(frame).endswith(", topic 2")
    in_messages(frame, monkeypatch)
    frame._update_heading()
    assert name_box(frame) == "Your message to topic 2: Billing"


def test_a_topic_left_with_the_name_offered_goes_by_its_first_message(frame, env, fake_runner,
                                                                      monkeypatch):
    chat(frame, env)
    start(frame, monkeypatch)
    assert name_box(frame) == "Your message to new topic 2"
    send(frame, "Second question")
    assert topics_record(frame).topic_title == ""  # never "Topic 2: Topic 2"


def test_leaving_a_new_topic_you_wrote_nothing_in_leaves_nothing(frame, env, monkeypatch):
    chat(frame, env)
    start(frame, monkeypatch, "Billing")
    monkeypatch.setattr(wx.Window, "FindFocus", staticmethod(lambda: frame.reply_text))
    frame._window_key(_edge_key(wx.WXK_ESCAPE))
    assert env["feedback"][-1] == "Topic 2 wasn't started."
    assert nothing_changed(frame) and frame._aims == {}
    assert name_box(frame) == "Your message"


def test_what_you_wrote_for_a_new_topic_is_still_for_it_when_you_come_back(
        frame, env, fake_runner, monkeypatch):
    chat(frame, env)
    start(frame, monkeypatch, "Billing")
    frame.reply_text.SetValue("Second question")
    open_other(frame, "Quiet one")
    assert pump(lambda: frame._chat_loaded)
    open_other(frame, "Support")
    assert pump(lambda: frame._chat_loaded)
    assert frame.reply_text.GetValue() == "Second question"
    assert name_box(frame) == "Your message to new topic 2: Billing"
    asked = []
    type_a_name(monkeypatch, "Invoices", asked=asked)  # and it can be named again
    frame.on_new_topic()
    assert asked[0][2] == "Billing"
    frame.on_send()
    assert topics_record(frame).topic_title == "Invoices"


def test_a_message_refused_leaves_the_chat_and_the_message(frame, env, fake_runner, monkeypatch):
    chat(frame, env)
    start(frame, monkeypatch, "Billing")
    before = topics_record(frame)
    monkeypatch.setattr(type(frame), "_send_now", lambda self, *a, **k: "No Claude Code.")
    monkeypatch.setattr(wx, "MessageBox", lambda *a, **k: wx.OK)
    send(frame, "Second question")
    assert topics_record(frame) == before and nothing_changed(frame)
    assert frame.reply_text.GetValue() == "Second question"
    assert name_box(frame) == "Your message to new topic 2: Billing"
    settle(frame)
    assert nothing_changed(frame) and TOPIC not in rows(frame)


def test_a_first_message_that_never_reached_claude_leaves_no_topic(frame, env, fake_runner,
                                                                   monkeypatch):
    chat(frame, env)
    start(frame, monkeypatch, "Billing")
    send(frame, "Second question")
    current = frame._open.cli_session_id
    frame._on_turn_event({"id": current}, "Support", TurnEvent("failed", text="No network."))
    assert pump(lambda: nothing_changed(frame))
    assert frame.reply_text.GetValue() == "Second question"
    assert name_box(frame) == "Your message to new topic 2: Billing"
    assert pump(lambda: TOPIC not in rows(frame))


# -- to an earlier topic -------------------------------------------------------------


def press(frame, monkeypatch, code, **mods):
    in_messages(frame, monkeypatch)
    frame._window_key(_edge_key(code, **mods))


def test_tab_from_a_topics_row_sends_to_that_topic(frame, env, fake_runner, monkeypatch):
    folder = chat(frame, env)
    current = second_topic(frame, env, folder)
    assert name_box(frame) == "Your message to topic 2: Second question"
    frame.chat_list.SetSelection(0)
    press(frame, monkeypatch, wx.WXK_TAB)
    assert name_box(frame) == "Your message to topic 1: First question"
    assert messages_state(frame).endswith(", your message goes to topic 1")
    assert frame._open.cli_session_id == current  # until you send
    send(frame, "More about the first")
    runner = fake_runner.instances[-1]
    assert runner.command[runner.command.index("--resume") + 1] == "own-t"
    assert "--fork-session" not in runner.command and runner.prompt == "More about the first"
    own = topics_record(frame)
    assert own.cli_session_id == "own-t"
    assert [(t.native_id, t.number) for t in frame._open.topics] == [(current, 2), ("own-t", 1)]
    # It's the newest now, so it's last, with its number.
    assert pump(lambda: frame.chat_list.GetString(3).startswith("Topic 1"))
    assert frame.chat_list.GetString(0).startswith("Topic 2")
    assert messages_state(frame).endswith(", topic 1") and frame._aims == {}
    assert frame._open.key == "own:own-t"


def test_a_message_or_shift_tab_doesnt_change_where_it_goes(frame, env, monkeypatch):
    folder = chat(frame, env)
    second_topic(frame, env, folder)
    frame.chat_list.SetSelection(1)  # a message in topic 1
    press(frame, monkeypatch, wx.WXK_TAB)
    assert name_box(frame) == "Your message to topic 2: Second question"
    frame.chat_list.SetSelection(0)
    press(frame, monkeypatch, wx.WXK_TAB, Shift=True)
    assert frame._aims == {}
    press(frame, monkeypatch, wx.WXK_TAB)
    frame.chat_list.SetSelection(4)  # once chosen, it stays so
    press(frame, monkeypatch, wx.WXK_TAB)
    assert name_box(frame) == "Your message to topic 1: First question"
    frame.chat_list.SetSelection(3)  # until you choose another
    press(frame, monkeypatch, wx.WXK_TAB)
    assert frame._aims == {} and name_box(frame) == "Your message to topic 2: Second question"


def test_every_way_to_the_reply_box_from_a_topics_row(frame, env, monkeypatch):
    folder = chat(frame, env)
    second_topic(frame, env, folder)
    for go in (frame.focus_reply, frame._on_reply_click, frame.on_reply_in_topic):
        frame._set_aim(None)
        in_messages(frame, monkeypatch)
        frame.chat_list.SetSelection(0)
        go(*([wx.MouseEvent(wx.wxEVT_LEFT_DOWN)] if go == frame._on_reply_click else []))
        assert frame._aim is not None and frame._aim.number == 1, go
    # Reply in This Topic works from a message in it too.
    frame._set_aim(None)
    frame.chat_list.SetSelection(2)
    frame.on_reply_in_topic()
    assert frame._aim.native_id == "own-t"


def test_a_title_you_were_put_on_doesnt_change_where_your_message_goes(frame, env, monkeypatch):
    """A topic just sent to is where the list is when you next go there. A new
    one named meanwhile stays the one you're writing for, there and back."""
    folder = chat(frame, env)
    second_topic(frame, env, folder)
    frame.chat_list.SetSelection(3)
    start(frame, monkeypatch, "Third")
    frame.reply_text.SetValue("Third question")
    press(frame, monkeypatch, wx.WXK_TAB)
    assert name_box(frame) == "Your message to new topic 3: Third"
    # Gone to by you, away and back, it's chosen.
    moved = wx.CommandEvent(wx.wxEVT_LISTBOX, frame.chat_list.GetId())
    moved.SetEventObject(frame.chat_list)
    frame._on_moved_in_messages(moved)
    press(frame, monkeypatch, wx.WXK_TAB)
    assert name_box(frame) == "Your message to topic 2: Second question"
    assert pump(lambda: env["feedback"][-1] == "Topic 3 wasn't started.")
    assert frame.reply_text.GetValue() == "Third question"


def test_a_topic_that_never_started_leaves_where_youve_aimed_since(frame, env, fake_runner,
                                                                   monkeypatch):
    folder = chat(frame, env)
    second_topic(frame, env, folder)
    start(frame, monkeypatch, "Third")
    send(frame, "Third question")
    current = frame._open.cli_session_id
    frame._aim_at("own-t")
    frame.reply_text.SetValue("For the first")
    frame._on_turn_event({"id": current}, "Support", TurnEvent("failed", text="No network."))
    assert pump(lambda: frame._open.cli_session_id != current)
    assert frame._aim.native_id == "own-t"
    assert frame.reply_text.GetValue() == "Third question\n\nFor the first"
    assert pump(lambda: ("Your message box also has what you wrote for topic 1, and sends to that "
                         "topic.") in env["feedback"])


def test_stop_before_a_topic_starts_gives_the_message_back(frame, env, fake_runner, monkeypatch):
    chat(frame, env)
    start(frame, monkeypatch, "Billing")
    send(frame, "Second question")
    current = frame._open.cli_session_id
    frame.on_stop()
    assert fake_runner.instances[-1].cancelled
    frame._on_turn_event({"id": current}, "Support", TurnEvent("failed", text="Stopped."))
    assert pump(lambda: nothing_changed(frame))
    assert frame.reply_text.GetValue() == "Second question"
    assert name_box(frame) == "Your message to new topic 2: Billing"


def test_quitting_before_a_topic_starts_leaves_none(frame, env, fake_runner, monkeypatch):
    chat(frame, env)
    start(frame, monkeypatch, "Billing")
    send(frame, "Second question")
    frame._save_turn_end_while_closing(frame._open.cli_session_id,
                                       TurnEvent("failed", text="Stopped."))
    own = frame.store.get("own-t")
    assert own is not None and own.topics == []


def test_a_sent_message_isnt_a_draft(frame, env, fake_runner, monkeypatch):
    chat(frame, env)
    start(frame, monkeypatch, "Billing")
    frame.reply_text.SetValue("Second question")
    frame._save_draft()
    frame.on_send()
    assert not any(frame._drafts.values())


def test_a_list_read_during_a_refused_send_never_takes_the_chat(frame, env, fake_runner,
                                                                monkeypatch):
    """The refusal's box is up while the list is read, with the topic in it
    that's undone once the box closes."""
    chat(frame, env)
    start(frame, monkeypatch, "Billing")
    read = []

    def refused(*_a, **_k):
        read.append(topics_record(frame).to_info())
        return wx.OK
    monkeypatch.setattr(type(frame), "_send_now", lambda self, *a, **k: "No Claude Code.")
    monkeypatch.setattr(wx, "MessageBox", refused)
    send(frame, "Second question")
    stale = frame._snapshot
    stale.sessions = [read[0] if s.key == read[0].key else s for s in stale.sessions]
    assert read[0].cli_session_id != "own-t" and frame._topics_changed_since(stale)


def test_an_earlier_topic_waits_while_claude_works_in_this_one(frame, env, fake_runner,
                                                               monkeypatch):
    folder = chat(frame, env)
    current = second_topic(frame, env, folder)
    send(frame, "Go on")
    frame._aim_at("own-t")
    count = len(fake_runner.instances)
    send(frame, "More about the first")
    assert "Claude is still working in this chat" in env["feedback"][-1]
    assert frame.reply_text.GetValue() == "More about the first"
    assert len(fake_runner.instances) == count and frame._open.cli_session_id == current


def test_a_refused_message_to_an_earlier_topic_changes_nothing(frame, env, fake_runner,
                                                               monkeypatch):
    folder = chat(frame, env)
    current = second_topic(frame, env, folder)
    before = topics_record(frame)
    frame._aim_at("own-t")
    monkeypatch.setattr(type(frame), "_send_now", lambda self, *a, **k: "No Claude Code.")
    monkeypatch.setattr(wx, "MessageBox", lambda *a, **k: wx.OK)
    send(frame, "More about the first")
    assert topics_record(frame) == before and frame._open.cli_session_id == current
    assert frame.reply_text.GetValue() == "More about the first"
    assert name_box(frame) == "Your message to topic 1: First question"


def test_an_earlier_topic_claude_code_no_longer_has(frame, env, fake_runner, monkeypatch):
    folder = chat(frame, env)
    current = second_topic(frame, env, folder)
    platform_paths.transcript_path(str(folder), "own-t").unlink()
    frame.chat_list.SetSelection(0)
    press(frame, monkeypatch, wx.WXK_TAB)
    assert frame._aims == {}
    assert pump(lambda: env["feedback"][-1].startswith("Claude Code no longer has topic 1"))
    assert env["feedback"][-1].endswith("Your message goes to topic 2.")
    # Gone after you'd chosen it: it isn't sent to the other one instead.
    frame._aims[frame._open.key] = topics.Aim(1, "", "own-t")
    count = len(fake_runner.instances)
    send(frame, "More about the first")
    assert env["feedback"][-1].startswith("Not sent. Claude Code no longer has topic 1")
    assert len(fake_runner.instances) == count and frame._open.cli_session_id == current
    assert frame.reply_text.GetValue() == "More about the first"


def test_a_suggested_message_is_only_for_the_topic_it_was_about(frame, env, monkeypatch):
    folder = chat(frame, env)
    current = second_topic(frame, env, folder)
    frame._suggestions[current] = "write the script"
    frame._place_suggestion(sound=False)
    assert frame.reply_text.GetValue() == "write the script"
    frame._aim_at("own-t")
    assert frame.reply_text.GetValue() == ""
    assert frame._place_suggestion(sound=False) is False
    frame._aim_at(current)
    assert frame.reply_text.GetValue() == "write the script"


def test_the_reply_box_isnt_renamed_under_you(frame, env, fake_runner, monkeypatch):
    """Its name changes as the topic starts; heard again as you go on typing,
    it would be read over your keys."""
    chat(frame, env)
    start(frame, monkeypatch, "Billing")
    monkeypatch.setattr(wx.Window, "FindFocus", staticmethod(lambda: frame.reply_text))
    send(frame, "Second question")
    settle(frame)
    assert name_box(frame) == "Your message to new topic 2: Billing"
    frame._last_focus = frame.reply_text
    monkeypatch.setattr(wx.Window, "FindFocus", staticmethod(lambda: frame.chat_list))
    frame._on_child_focus(wx.ChildFocusEvent(frame.chat_list))
    assert name_box(frame) == "Your message to topic 2: Billing"


def test_a_long_name_with_an_ampersand_shows_and_reads_alike(frame, env, monkeypatch):
    chat(frame, env)
    start(frame, monkeypatch, "Q&A about the invoices from November and December")
    assert name_box(frame) == "Your message to new topic 2: Q&A about the invoices from…"


# -- Usage and Context ------------------------------------------------------------------


def usage_lines(frame, monkeypatch):
    seen = []
    monkeypatch.setattr(frame, "_modal", lambda dialog: (seen.extend(dialog.list.GetStrings()),
                                                         dialog.Destroy()))
    frame.on_usage()
    return seen


def spent(message_id, text, tokens):
    record = assistant_block(text_block(text), message_id)
    record["message"]["usage"] = {"input_tokens": tokens, "cache_read_input_tokens": 0,
                                  "cache_creation_input_tokens": 0, "output_tokens": 5}
    record["message"]["model"] = "claude-sonnet-4-5"
    return record


def test_usage_says_which_topic_its_figures_are_for(frame, env, monkeypatch):
    """Kelly, Dec 26: after a message in the new topic, it read as the first's."""
    folder = chat(frame, env, [user_text("First question"), spent("m1", "First answer", 90_000)])
    monkeypatch.setattr(wx.Window, "FindFocus", staticmethod(lambda: frame.reply_text))
    [first] = [line for line in usage_lines(frame, monkeypatch) if "tokens" in line]
    assert first.startswith("Support: Context") and "90,005" in first  # as in any chat
    current = new_topic(frame)
    add_transcript(env, str(folder), current, [user_text("Second question"),
                                               spent("m2", "Second answer", 21_000)])
    frame._refresh_chat()
    assert pump(lambda: len(rows(frame)) == 6)
    lines = usage_lines(frame, monkeypatch)
    assert lines[0].startswith("Support, topic 2, Second question: Context")
    assert "21,005" in lines[0] and "90,005" not in " ".join(lines)
    assert lines[1] == ("This chat has 2 topics, each with a context of its own. Claude is sent "
                        "only the topic your message goes to. Your next message goes to topic 2.")
    assert any("of this topic's input" in line for line in lines)
    # Among the first topic's messages, it's that one's.
    in_messages(frame, monkeypatch)
    frame.chat_list.SetSelection(1)
    lines = usage_lines(frame, monkeypatch)
    assert lines[0].startswith("Support, topic 1, First question: Context") and "90,005" in lines[0]
    assert lines[1].endswith("Your next message goes to topic 2.")
    # And from the reply box, once it's for that one.
    frame._aim_at("own-t")
    monkeypatch.setattr(wx.Window, "FindFocus", staticmethod(lambda: frame.reply_text))
    lines = usage_lines(frame, monkeypatch)
    assert "90,005" in lines[0] and lines[1].endswith("Your next message goes to topic 1.")


def test_usage_while_a_topic_is_still_being_read(frame, env, monkeypatch):
    folder = chat(frame, env)
    second_topic(frame, env, folder)
    frame._reader = None  # as after a rename, or a message to another topic
    lines = usage_lines(frame, monkeypatch)
    assert lines[0].endswith("its messages are still being read. Open this again in a moment.")


def test_usage_for_a_topic_nothing_is_sent_in_yet(frame, env, monkeypatch):
    chat(frame, env, [user_text("First question"), spent("m1", "First answer", 90_000)])
    start(frame, monkeypatch, "Billing")
    monkeypatch.setattr(wx.Window, "FindFocus", staticmethod(lambda: frame.reply_text))
    lines = usage_lines(frame, monkeypatch)
    assert lines[0] == ("Support, topic 2, Billing: nothing has been sent in this topic yet, so "
                        "its context is empty.")
    assert "90,005" not in " ".join(lines)
    in_messages(frame, monkeypatch)  # among the first topic's messages
    lines = usage_lines(frame, monkeypatch)
    assert lines[0].startswith("Support, topic 1, First question: Context") and "90,005" in lines[0]
    assert lines[1] == ("A new topic is waiting for its first message. It has a context of its "
                        "own. Your next message goes to topic 2.")


# -- Delete Topic ----------------------------------------------------------------------------


@pytest.fixture
def answers(monkeypatch):
    """What's asked, and the answer to it, Yes unless changed."""
    class Asked(list):
        answer = wx.YES
    asked = Asked()
    monkeypatch.setattr(wx, "MessageBox",
                        lambda text, *a, **k: asked.append(text) or asked.answer)
    return asked


def test_deleting_an_earlier_topic(frame, env, monkeypatch, answers):
    folder = chat(frame, env)
    current = second_topic(frame, env, folder)
    path = platform_paths.transcript_path(str(folder), "own-t")
    frame.chat_list.SetSelection(0)
    press(frame, monkeypatch, wx.WXK_DELETE, Shift=True)
    assert answers == ["Delete topic 1, First question, from Support? Its 2 messages are deleted "
                       "from this computer, with Claude Code's transcript, and can't be brought "
                       "back."]
    assert not path.exists() and env["feedback"][-1] == "Deleted topic 1."
    own = topics_record(frame)
    assert own.cli_session_id == current and own.topics == []
    assert frame._open.key == "own:own-t"  # its groups, hiding and place are the chat's still
    # One topic, never named: a chat without topics again, on what came next.
    assert rows(frame) == [USER, "assistant"] and frame.chat_list.GetSelection() == 0
    settle(frame)
    assert rows(frame) == [USER, "assistant"] and frame._open.cli_session_id == current
    assert name_box(frame) == "Your message"


def test_deleting_the_current_topic_goes_on_in_the_one_before(frame, env, fake_runner,
                                                              monkeypatch, answers):
    folder = chat(frame, env)
    current = second_topic(frame, env, folder)
    frame.reply_text.SetValue("Half a thought")
    frame.chat_list.SetSelection(4)
    in_messages(frame, monkeypatch)
    frame.on_delete_topic()
    assert answers[0].startswith("Delete topic 2, Second question, from Support?")
    assert answers[0].endswith("What you've written then goes to topic 1: First question.")
    assert platform_paths.transcript_path(str(folder), current) is None
    assert frame._open.cli_session_id == "own-t" and rows(frame) == [USER, "assistant"]
    assert frame.reply_text.GetValue() == "Half a thought"
    frame.on_send()
    command = fake_runner.instances[-1].command
    assert command[command.index("--resume") + 1] == "own-t"


def test_deleting_from_the_middle_keeps_the_others_numbers(frame, env, monkeypatch, answers):
    folder = chat(frame, env)
    middle = second_topic(frame, env, folder)
    third = new_topic(frame)
    add_transcript(env, str(folder), third, [user_text("Third question")])
    frame._refresh_chat()
    assert pump(lambda: len(rows(frame)) == 8)
    frame.chat_list.SetSelection(3)
    in_messages(frame, monkeypatch)
    frame.on_delete_topic()
    assert platform_paths.transcript_path(str(folder), middle) is None
    assert [r.text.split(":")[0] for r in frame.chat_rows.rows
            if r.text.startswith("Topic")] == ["Topic 1", "Topic 3"]
    assert frame.chat_list.GetString(frame.chat_list.GetSelection()).startswith("Topic 3")
    settle(frame)
    assert [t.number for t in frame._open.topics] == [1, 3]


def test_no_to_the_question_deletes_nothing(frame, env, monkeypatch, answers):
    folder = chat(frame, env)
    second_topic(frame, env, folder)
    answers.answer = wx.NO
    before = topics_record(frame)
    frame.chat_list.SetSelection(0)
    in_messages(frame, monkeypatch)
    frame.on_delete_topic()
    assert topics_record(frame) == before and len(rows(frame)) == 6
    assert platform_paths.transcript_path(str(folder), "own-t").exists()


def test_a_chat_still_loading_isnt_asked_about(frame, env, answers):
    """Its messages aren't there to count, and it said there were none."""
    folder = chat(frame, env)
    second_topic(frame, env, folder)
    frame._chat_loaded = False
    frame.on_delete_topic()
    assert answers == [] and env["feedback"][-1] == "The messages are still loading."


def test_the_chat_changing_behind_the_question_deletes_nothing(frame, env, monkeypatch, answers):
    folder = chat(frame, env)
    current = second_topic(frame, env, folder)
    frame.chat_list.SetSelection(0)
    in_messages(frame, monkeypatch)
    monkeypatch.setattr(wx, "MessageBox", lambda *a, **k: (
        frame.store.return_to_topic(current, "own-t"), wx.YES)[1])
    before = frame.store.get(current)
    frame.on_delete_topic()
    assert before is not None and len(topics.every(frame.store.get("own-t"))) == 2
    assert platform_paths.transcript_path(str(folder), "own-t").exists()


def test_deleting_the_topic_youre_writing_to_says_where_it_goes(frame, env, monkeypatch, answers):
    folder = chat(frame, env)
    second_topic(frame, env, folder)
    frame._aim_at("own-t")
    frame.reply_text.SetValue("More about the first")
    frame.chat_list.SetSelection(1)
    in_messages(frame, monkeypatch)
    frame.on_delete_topic()
    assert answers[0].endswith("What you've written then goes to topic 2: Second question.")
    assert frame._aims == {} and frame.reply_text.GetValue() == "More about the first"


def test_a_chats_only_topic_isnt_deleted(frame, env, answers):
    chat(frame, env)
    frame.on_delete_topic()
    assert env["feedback"][-1].startswith("This is the chat's only topic.") and answers == []


def test_a_topic_at_work_isnt_deleted_but_another_can_be(frame, env, fake_runner, monkeypatch,
                                                         answers):
    folder = chat(frame, env)
    current = second_topic(frame, env, folder)
    send(frame, "Go on")
    in_messages(frame, monkeypatch)
    frame.chat_list.SetSelection(4)
    frame.on_delete_topic()
    assert "Claude is still working in topic 2" in env["feedback"][-1] and answers == []
    frame.chat_list.SetSelection(1)
    frame.on_delete_topic()
    assert env["feedback"][-1] == "Deleted topic 1."
    assert current in frame._runners and frame._open.cli_session_id == current


def test_a_topic_claude_code_no_longer_has_can_be_deleted(frame, env, monkeypatch, answers):
    folder = chat(frame, env)
    keeper = history_keeper.keeper()
    assert pump(lambda: keeper.wait_idle() and keeper.records())
    second_topic(frame, env, folder)
    platform_paths.transcript_path(str(folder), "own-t").unlink()
    frame.chat_list.SetSelection(0)
    in_messages(frame, monkeypatch)
    frame.on_delete_topic()
    assert keeper.wait_idle()
    settle(frame)
    assert "First question" not in [m.text for m in frame._visible_messages()]
    assert "own-t" not in {m["cli_session_id"] for _t, m in keeper.records()}
    assert sum(1 for s in frame._snapshot.sessions if s.title.startswith("Support")) == 1


def test_files_that_wont_go_are_said(frame, env, monkeypatch, answers):
    folder = chat(frame, env)
    second_topic(frame, env, folder)

    def refuse(_path):
        raise PermissionError("in use")
    monkeypatch.setattr(main_frame, "_delete_transcript", refuse)
    frame.chat_list.SetSelection(0)
    in_messages(frame, monkeypatch)
    frame.on_delete_topic()
    assert "its files couldn't all be deleted: in use" in answers[-1]


# -- its sounds -------------------------------------------------------------------------------


def test_arrowing_through_topics_plays_one_sound_a_key(frame, env, monkeypatch):
    """Rows: 0 topic 1, 1 question, 2 answer, 3 topic 2, 4 question, 5 answer."""
    folder = chat(frame, env)
    second_topic(frame, env, folder)
    frame.speech.sounds_on = True

    def plays(row, code, **mods):
        env["sounds"].clear()
        frame.chat_list.SetSelection(row)
        frame._list_end_held = None
        frame._list_end_cue(_edge_key(code, **mods), code, frame.chat_list)
        return list(env["sounds"])
    new, top, bottom = [se.TOPIC_NEW], [se.TOPIC_TOP], [se.TOPIC_BOTTOM]
    assert [plays(row, wx.WXK_DOWN) for row in range(6)] == [
        [], bottom, new, [], bottom, [se.LIST_END]]
    assert [plays(row, wx.WXK_UP) for row in range(6)] == [
        [se.LIST_END], top, [], bottom, top, []]
    assert plays(2, wx.WXK_NUMPAD_DOWN) == new
    assert plays(2, wx.WXK_DOWN, Shift=True) == [] and plays(2, wx.WXK_DOWN, Control=True) == []
    if wx.Platform != "__WXMAC__":
        assert plays(4, wx.WXK_HOME) == new and plays(2, wx.WXK_HOME) == top
        assert plays(0, wx.WXK_END) == bottom


def test_no_topic_sounds_in_a_chat_with_one_topic_or_for_f8(frame, env, monkeypatch):
    folder = chat(frame, env)
    frame.speech.sounds_on = True
    env["sounds"].clear()
    frame.chat_list.SetSelection(0)
    frame._list_end_cue(_edge_key(wx.WXK_DOWN), wx.WXK_DOWN, frame.chat_list)
    assert env["sounds"] == []
    second_topic(frame, env, folder)
    env["sounds"].clear()
    frame.chat_list.SetSelection(1)
    frame.on_next_topic()
    assert env["sounds"] == []


# -- the rest --------------------------------------------------------------------------------


def test_new_topic_is_refused_while_a_turn_runs(frame, env, fake_runner, monkeypatch):
    chat(frame, env)
    send(frame, "Go")
    start(frame, monkeypatch, "Billing")
    assert "Claude is still working in this chat" in env["feedback"][-1]
    assert nothing_changed(frame) and frame._aims == {}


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


def test_a_topic_that_went_while_you_named_it_says_so(frame, env, monkeypatch):
    folder = chat(frame, env)
    current = second_topic(frame, env, folder)
    frame.chat_list.SetSelection(0)
    type_a_name(monkeypatch, "Sounds")
    real = frame.store.name_topic
    monkeypatch.setattr(frame.store, "name_topic", lambda now, native, title: (
        frame.store.delete_topic(now, native), real(now, native, title))[1])
    frame.on_rename_topic()
    assert "Topic 1 is now Sounds." not in env["feedback"]
    assert any("it wasn't renamed" in str(said) for said in env["spoken"])
    assert frame.store.get(current).topics == []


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
    start(frame, monkeypatch, "Billing")
    assert offline == []  # nothing changes until you send
    send(frame, "Second question")
    assert offline == ["own-t"]
    current = frame._open.cli_session_id
    command = fake_runner.instances[-1].command
    assert "--resume" not in command
    assert command[command.index("--session-id") + 1] == current != "own-t"


def test_a_topic_that_cant_be_saved_leaves_the_chat_online(frame, env, monkeypatch):
    chat(frame, env)
    offline = online(frame, monkeypatch)
    start(frame, monkeypatch, "Billing")

    def refuse(*_args):
        raise OSError("disk full")
    monkeypatch.setattr(frame.store, "start_topic", refuse)
    send(frame, "Second question")
    assert offline == [] and nothing_changed(frame)
    assert frame.reply_text.GetValue() == "Second question"


def cleaned_up(frame, env):
    """Support, once Claude Code has cleaned up its original: read-only."""
    folder = chat(frame, env)
    keeper = history_keeper.keeper()
    assert pump(lambda: keeper.wait_idle() and keeper.records())
    platform_paths.transcript_path(str(folder), "own-t").unlink()
    frame.store.update("own-t", last_activity_ms=now_ms() + 1)
    frame.refresh_sessions(force=True)
    settle(frame)
    frame._on_chat_timer()  # each tick matches the reply box to the chat
    assert frame._open.source == KEPT and not frame.own_reply.IsShown()
    return folder


def test_a_cleaned_up_chat_goes_on_in_a_new_topic(frame, env, fake_runner, monkeypatch):
    cleaned_up(frame, env)
    start(frame, monkeypatch, "Billing")

    def can_write():
        return (frame._open.is_own and frame.own_reply.IsShown()
                and not frame.desktop_reply.IsShown())
    assert can_write()
    frame._on_chat_timer()
    frame.refresh_sessions(force=True)
    settle(frame)
    assert can_write() and nothing_changed(frame)
    send(frame, "Second question")
    assert "--resume" not in fake_runner.instances[-1].command
    assert can_write() and frame._open.cli_session_id != "own-t"
    assert pump(lambda: rows(frame).count(TOPIC) == 2)
    assert "First question" in [m.text for m in frame._visible_messages()]


def test_a_cleaned_up_chat_keeps_what_you_wrote_for_its_new_topic(frame, env, fake_runner,
                                                                  monkeypatch):
    """Left and come back to: reading its kept copy made it read-only again."""
    cleaned_up(frame, env)
    start(frame, monkeypatch, "Billing")
    frame.reply_text.SetValue("Second question")
    open_other(frame, "Quiet one")
    assert pump(lambda: frame._chat_loaded)
    open_other(frame, "Support")
    assert pump(lambda: frame._chat_loaded)
    for _tick in range(2):
        frame._on_chat_timer()
        settle(frame)
    assert frame.own_reply.IsShown() and not frame.desktop_reply.IsShown()
    assert frame.reply_text.GetValue() == "Second question"
    frame.on_send()
    assert fake_runner.instances[-1].prompt == "Second question"


def test_the_reply_box_stays_while_it_holds_text_a_kept_topic_cant_take(frame, env, fake_runner,
                                                                       monkeypatch):
    folder = cleaned_up(frame, env)
    current = second_topic(frame, env, folder)
    keeper = history_keeper.keeper()
    frame.refresh_sessions(force=True)
    settle(frame)
    assert pump(lambda: keeper.wait_idle() and len(keeper.records()) == 2)
    platform_paths.transcript_path(str(folder), current).unlink()
    frame.store.update(current, last_activity_ms=now_ms() + 1)
    frame.refresh_sessions(force=True)
    settle(frame)
    assert frame._open.source == KEPT
    start(frame, monkeypatch, "Third")
    frame.reply_text.SetValue("Third question")
    frame._aimed_on = None
    frame.chat_list.SetSelection(3)
    press(frame, monkeypatch, wx.WXK_TAB)  # from the current topic's title
    assert pump(lambda: "Claude Code no longer has topic 2" in env["feedback"][-1])
    assert name_box(frame) == "Your message to new topic 3: Third"
    frame._on_chat_timer()
    assert frame.own_reply.IsShown() and frame.reply_text.GetValue() == "Third question"


def test_a_topic_deleted_from_a_cleaned_up_chat_stays_deleted(frame, env, fake_runner, monkeypatch,
                                                              answers):
    """With the box aimed at a new topic, the title came back, empty."""
    folder = cleaned_up(frame, env)
    current = second_topic(frame, env, folder)
    keeper = history_keeper.keeper()
    frame.refresh_sessions(force=True)
    settle(frame)
    assert pump(lambda: keeper.wait_idle() and len(keeper.records()) == 2)
    platform_paths.transcript_path(str(folder), current).unlink()
    frame.store.update(current, last_activity_ms=now_ms() + 1)
    frame.refresh_sessions(force=True)
    settle(frame)
    start(frame, monkeypatch, "Third")
    frame.chat_list.SetSelection(0)
    in_messages(frame, monkeypatch)
    frame.on_delete_topic()
    assert "Delete topic 1" in answers[0]
    settle(frame)
    frame._refresh_chat()
    settle(frame)
    assert [m.text for m in frame._visible_messages() if m.kind == USER] == ["Second question"]
    assert TOPIC not in rows(frame)


def test_a_cleaned_up_chat_is_read_only_again_if_you_leave_its_new_topic(frame, env, monkeypatch):
    cleaned_up(frame, env)
    start(frame, monkeypatch, "Billing")
    frame._settle_aim(say=True)
    assert env["feedback"][-1] == "Topic 2 wasn't started."
    assert frame._open.source == KEPT and frame.desktop_reply.IsShown()
    assert not frame.own_reply.IsShown()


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
    frame._topic_landing = "topic:own-t"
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
    frame.chat_list.SetSelection(3)
    frame.on_rename_topic()
    assert seen == ["New name for topic 2:"]
