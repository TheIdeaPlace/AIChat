"""Muse Code's requests run on workers of their own (#701).

The window has three shared workers, which the session list, chat loading and
every provider's sends use. A Muse Code that stopped answering held one for
each request until its time limit, so a few stuck requests held up the list
and every other chat. Stop has workers of its own again, so it gets through
when Muse Code's are all stuck. Synthetic only; no Muse Code runs.
"""
import threading
import time
from types import SimpleNamespace

import pytest

wx = pytest.importorskip("wx")

import fake_env  # noqa: E402
from test_muse_chat_menu import CASES, chat_menu_ids, put_in_case, world  # noqa: E402,F401
from test_muse_execution import Execution  # noqa: E402
from test_muse_history_ui import _MuseHistoryConnection  # noqa: E402
from test_ui_hidden import env, frame  # noqa: E402,F401

from thechatplace import agents  # noqa: E402
from thechatplace.own_store import OwnSession  # noqa: E402
from thechatplace.transcript import ASSISTANT, USER, ChatMessage, Transcript  # noqa: E402

MUSE_WORKER = "muse_"  # how their threads are named: Stop's are "muse-stop_"
STUCK = 6  # more than the shared workers and Muse Code's own together would take


class Stuck:
    """A Muse Code that takes requests and doesn't answer until ``release``."""

    def __init__(self, monkeypatch, frame):  # noqa: F811
        self.answer, self.asked, self.stopped, self.sent = threading.Event(), [], [], []
        self.workers = {}  # action: the worker it was asked on
        real = frame.sessions.owned_action

        def owned_action(action, record, *args, **kwargs):
            if record.provider != "muse":
                return real(action, record, *args, **kwargs)
            if action == "ready":
                return True  # asked on the window's thread; reads nothing
            if action == "stop":
                self.stopped.append(record.cli_session_id)
                return "cancelling" if record.cli_session_id in self.sent else "idle"
            self.workers[action] = threading.current_thread().name
            self.asked.append(action)
            if action == "send":
                self.sent.append(record.cli_session_id)
            self.answer.wait(20)
            return None
        monkeypatch.setattr(frame.sessions, "owned_action", owned_action)
        monkeypatch.setattr(frame, "_poll_muse_owned", lambda record, started=False: None)


@pytest.fixture
def stuck(frame, monkeypatch):  # noqa: F811
    held = Stuck(monkeypatch, frame)
    yield held
    held.answer.set()


def muse_chats(frame, count=STUCK):  # noqa: F811
    records = [OwnSession(f"019a84c2-a1f0-7e3b-9c1e-0000000001{n:02d}", f"Synthetic {n}", r"C:\work",
                          provider="muse", started=True) for n in range(count)]
    for record in records:
        frame.store.add(record)
    return records


def shared_worker_is_free(frame) -> bool:  # noqa: F811
    ran = threading.Event()
    frame._pool.submit(ran.set)
    return ran.wait(3)


def test_chats_being_got_ready_leave_the_shared_workers_free(frame, stuck):  # noqa: F811
    for record in muse_chats(frame):
        frame._prepare_runtime_chat(record.to_info())
    assert fake_env.pump(lambda: stuck.asked)
    assert shared_worker_is_free(frame)


def test_messages_being_sent_leave_the_shared_workers_free(frame, stuck):  # noqa: F811
    for record in muse_chats(frame):
        frame._send_codex_owned(record, "Synthetic message.")
    assert fake_env.pump(lambda: "send" in stuck.asked)
    assert shared_worker_is_free(frame)


def test_stop_gets_through_when_muse_codes_workers_are_all_stuck(frame, stuck):  # noqa: F811
    records = muse_chats(frame)
    for record in records:
        frame._prepare_runtime_chat(record.to_info())
    assert fake_env.pump(lambda: stuck.asked)
    frame._stop_codex_owned(records[0].to_info())
    assert fake_env.pump(lambda: stuck.stopped == [records[0].cli_session_id])


@pytest.fixture
def heard(frame, monkeypatch):  # noqa: F811
    said = []
    monkeypatch.setattr(frame, "_feedback", lambda text, *a, **k: said.append(text))
    return said


def fill_workers(frame, stuck, records):  # noqa: F811
    for record in records:
        frame._prepare_runtime_chat(record.to_info())
    assert fake_env.pump(lambda: len(stuck.asked) == 3)


def let_muse_code_answer(frame, stuck):  # noqa: F811
    """Everything that was waiting for one of its workers has had its turn."""
    stuck.answer.set()
    frame._muse_pool.submit(lambda: None).result(10)
    fake_env.pump(lambda: not frame._codex_send_pending)


def test_stop_withdraws_a_message_still_waiting_for_a_worker(frame, stuck, heard):  # noqa: F811
    """Stop has workers of its own, so it came before the message: it found
    nothing running, and the message then went, its turn not stopped."""
    record, *others = muse_chats(frame, 4)
    fill_workers(frame, stuck, others)
    frame._send_codex_owned(record, "Synthetic message.")
    frame._stop_codex_owned(record.to_info(), yours=True)
    assert frame._codex_drafts[record.to_info().key] == "Synthetic message."
    assert not frame._codex_send_pending
    # Said at once, not once Muse Code answers the Stop. Not the chat on
    # screen (Express): which one, and whose reply box.
    assert heard == ["Your message to Synthetic 0 wasn't sent, as the chat was stopped. "
                     "It's back in its reply box."]
    # Asked all the same: a turn may have started that no check has seen.
    assert fake_env.pump(lambda: heard[1:] == ["Nothing is running in Synthetic 0."])
    assert stuck.stopped == [record.cli_session_id]
    let_muse_code_answer(frame, stuck)
    assert stuck.sent == []
    frame._send_codex_owned(record, "Synthetic message.")  # and it can be sent again
    assert fake_env.pump(lambda: stuck.sent == [record.cli_session_id])


def test_stop_withdraws_a_queued_message_on_its_way_and_those_behind_it(frame, stuck, heard):  # noqa: F811
    record, *others = muse_chats(frame, 4)
    key = record.to_info().key
    fill_workers(frame, stuck, others)
    first, second = (frame._muse_item(text, text, ()) for text in ("First.", "Second."))
    frame._muse_put(key, second)
    frame._send_codex_owned(record, "First.", typed="First.", attached=(), readied=True, waited=first)
    frame._stop_codex_owned(record.to_info(), yours=True)
    assert frame._codex_drafts[key] == "First.\n\nSecond."  # in the order you wrote them
    let_muse_code_answer(frame, stuck)
    assert stuck.sent == [] and not frame._muse_waiting(key)


def test_stop_withdraws_an_agent_conversations_message_too(frame, stuck, heard):  # noqa: F811
    """It's told, so its message goes back to the conversation."""
    record, *others = muse_chats(frame, 4)
    fill_workers(frame, stuck, others)
    results = []
    frame._send_codex_owned(record, "Synthetic hand-off.", announce_send=False, restore=False,
                            on_result=lambda reason, error: results.append((reason, error)))
    frame._stop_codex_owned(record.to_info())
    assert results == [("The chat was stopped before it went", True)]
    assert record.to_info().key not in frame._codex_drafts
    let_muse_code_answer(frame, stuck)
    assert stuck.sent == []


def test_a_withdrawn_message_of_the_open_chat_is_in_the_reply_box(frame, stuck, heard):  # noqa: F811
    record, *others = muse_chats(frame, 4)
    fill_workers(frame, stuck, others)
    frame._open = record.to_info()
    frame._send_codex_owned(record, "Synthetic message.")
    frame._stop_codex_owned(record.to_info(), yours=True)
    assert frame.reply_text.GetValue() == "Synthetic message."
    assert frame.reply_text.GetInsertionPoint() == frame.reply_text.GetLastPosition()
    assert heard == ["Your message wasn't sent, as the chat was stopped. It's back in the reply box."]


def test_stop_reaches_a_turn_just_started_that_no_check_has_seen(frame, stuck, heard):  # noqa: F811
    """Your first message went, so nothing is on its way, and the window still
    has the chat as idle: your second was withdrawn, and the first's turn
    ran on."""
    record, *others = muse_chats(frame, 4)
    fill_workers(frame, stuck, others)
    stuck.sent.append(record.cli_session_id)  # the first, its turn running
    frame._send_codex_owned(record, "Second.")
    frame._stop_codex_owned(record.to_info(), yours=True)
    assert frame._codex_drafts[record.to_info().key] == "Second."
    assert fake_env.pump(lambda: stuck.stopped == [record.cli_session_id])
    assert fake_env.pump(lambda: heard[1:] == [
        "Stop requested for Synthetic 0. Send again once it has stopped."])


def test_a_withdrawn_message_is_said_with_one_whose_images_were_being_readied(  # noqa: F811
        frame, stuck, heard, monkeypatch):
    """Stop ended at the second, and never said the first had come back."""
    record, *others = muse_chats(frame, 4)
    fill_workers(frame, stuck, others)
    frame._send_codex_owned(record, "Synthetic message.")
    quiet = []
    monkeypatch.setattr(frame, "_stop_readying", lambda key, quiet=False: quiet_was(quiet))

    def quiet_was(value):
        quiet.append(value)
        return ""
    frame._stop_codex_owned(record.to_info(), yours=True)
    assert quiet == [True]  # said here, once
    assert heard[:1] == ["Your message to Synthetic 0 wasn't sent, as the chat was stopped. It's back in "
                     "its reply box. Your message with images wasn't sent: it's back in the reply box."]


def test_stop_reaches_your_message_when_only_another_was_withdrawn(frame, stuck, heard):  # noqa: F811
    """Yours has gone to a worker, and no check has seen its turn yet: the
    agent conversation's behind it is withdrawn, and yours still stopped."""
    record, *others = muse_chats(frame, 3)
    frame._send_codex_owned(record, "Yours.")
    for other in others:
        frame._prepare_runtime_chat(other.to_info())
    assert fake_env.pump(lambda: len(stuck.asked) == 3)
    results = []
    frame._send_codex_owned(record, "Theirs.", announce_send=False, restore=False,
                            on_result=lambda reason, error: results.append(error))
    frame._stop_codex_owned(record.to_info(), yours=True)
    assert results == [True]
    assert fake_env.pump(lambda: stuck.stopped == [record.cli_session_id])


@pytest.fixture
def conversation(frame, stuck, monkeypatch):  # noqa: F811
    """An agent conversation whose Muse Code member is ``record``, its
    workers all stuck; ``copied``: what went to the clipboard."""
    record, *others = muse_chats(frame, 4)
    fill_workers(frame, stuck, others)
    made = agents.new_conversation("Synthetic conversation", [
        agents.Member("claude", "c1", "Claude"),
        agents.Member("muse", record.cli_session_id, "Muse Code")])
    frame.agents.add(made)
    copied = []
    monkeypatch.setattr(frame, "_copy_text", lambda text: copied.append(text) or True)
    return SimpleNamespace(made=made, record=record, copied=copied,
                           info=agents.rows([], [made])[0])


def test_stopping_an_agent_conversation_takes_its_waiting_message_back(frame, stuck, heard,  # noqa: F811
                                                                        conversation):
    """Said once, with the Stop, as a Claude member's is: it isn't a send
    that failed, and the clipboard is left alone."""
    made = conversation.made
    frame._agent_send_codex(made.conversation_id, 1, conversation.record, "Synthetic hand-off.")
    frame._agent_stop(conversation.info)
    assert conversation.copied == []
    assert [note.text for note in frame.agents.get(made.conversation_id).notes] == ["Stopped Muse Code."]
    assert frame._codex_drafts[conversation.info.key] == "Synthetic hand-off."
    assert heard == ["Synthetic conversation: Stopping Muse Code. The relay is stopped. "
                     "A message that hadn't gone yet is back in its reply box."]
    assert fake_env.pump(lambda: stuck.stopped == [conversation.record.cli_session_id])
    let_muse_code_answer(frame, stuck)
    assert stuck.sent == []


def test_what_you_send_next_goes_to_the_agent_the_message_came_back_from(frame, stuck, heard,  # noqa: F811
                                                                           conversation):
    """Both were stopped. The text comes back without its @name, and went to
    Claude, which had it already."""
    frame.store.add(OwnSession("c1", "Synthetic Claude", r"C:\work", started=True))
    made = frame.agents.get(conversation.made.conversation_id)
    made.next_index = 0
    frame.agents.put(made)
    frame._runners["c1"] = SimpleNamespace(cancel=lambda: None)
    try:
        frame._agent_send_codex(made.conversation_id, 1, conversation.record, "For Muse Code.")
        frame._agent_stop(conversation.info)
    finally:
        frame._runners.pop("c1", None)
    assert heard[0].startswith("Synthetic conversation: Stopping Claude and Muse Code.")
    assert frame._codex_drafts[conversation.info.key] == "For Muse Code."
    assert frame.agents.get(made.conversation_id).next_index == 1


def test_stopping_an_agent_conversation_says_your_own_message_is_back_too(frame, stuck, heard,  # noqa: F811
                                                                           conversation):
    """Any Stop of a Muse Code chat gives back what you have waiting there;
    where it is, is said with the conversation's Stop, not talked over by it."""
    frame._send_codex_owned(conversation.record, "Yours.")
    frame._agent_stop(conversation.info)
    assert frame._codex_drafts[conversation.record.to_info().key] == "Yours."
    assert heard == ["Synthetic conversation: Stopping Muse Code. The relay is stopped. "
                     "Your message to Synthetic 0 wasn't sent, as the chat was stopped. "
                     "It's back in its reply box."]
    let_muse_code_answer(frame, stuck)
    assert stuck.sent == []


def test_a_message_already_on_its_way_is_stopped_as_before(frame, stuck, heard):  # noqa: F811
    record = muse_chats(frame, 1)[0]
    frame._send_codex_owned(record, "Synthetic message.")
    assert fake_env.pump(lambda: stuck.sent)
    frame._stop_codex_owned(record.to_info(), yours=True)
    assert fake_env.pump(lambda: stuck.stopped == [record.cli_session_id])
    assert record.to_info().key not in frame._codex_drafts


class Reader:
    """A chat's history: ``wait`` is set when Muse Code answers."""

    def __init__(self, text, wait=None, error=None):
        self.text, self.wait, self.error, self.worker = text, wait, error, ""
        self.transcript, self.reads = Transcript(), 0

    def refresh(self):
        self.reads += 1
        self.worker = threading.current_thread().name
        texts = [self.text] if isinstance(self.text, str) else self.text  # as the read began
        if self.wait is not None:
            self.wait.wait(20)
        if self.error is not None:
            raise self.error
        before = list(self.transcript.messages)
        self.transcript.messages[:] = [
            ChatMessage(USER if text.startswith("You:") else ASSISTANT, text, key=f"k-{text}")
            for text in texts]
        return self.transcript.messages != before


@pytest.fixture
def readers(frame, stuck, monkeypatch):  # noqa: F811
    """``readers[native id]``: what opening that chat reads."""
    from thechatplace.providers.muse import MuseProvider
    frame.sessions.add_provider(MuseProvider(connection=_MuseHistoryConnection(), execution=Execution()))
    made = {}
    monkeypatch.setattr(frame.sessions, "open_reader", lambda info: made[info.cli_session_id])
    return made


def claude_chat(frame, readers):  # noqa: F811
    record = OwnSession("11111111-1111-4111-8111-111111111111", "Synthetic Claude", r"C:\work",
                        started=True)
    frame.store.add(record)
    readers[record.cli_session_id] = Reader("Claude's reply")
    return record.to_info()


def shown(frame):  # noqa: F811
    return [m.text for m in frame._chat_messages]


def test_another_chat_opens_while_a_muse_chats_history_is_stuck(frame, stuck, readers):  # noqa: F811
    """One read at a time is the rule for a chat, not for the next one: it
    waited for the stuck read's time limit before it was read at all."""
    record = muse_chats(frame, 1)[0]
    readers[record.cli_session_id] = Reader("Muse Code's reply", stuck.answer)
    claude = claude_chat(frame, readers)
    frame.open_session(record.to_info())
    assert fake_env.pump(lambda: readers[record.cli_session_id].reads)
    frame.open_session(claude)
    assert fake_env.pump(lambda: shown(frame) == ["Claude's reply"])


@pytest.mark.parametrize("error", [None, RuntimeError("Synthetic time limit.")])
def test_the_stuck_read_ending_later_changes_nothing(frame, stuck, readers, error):  # noqa: F811
    """Its chat isn't open any more: its messages don't appear in the one
    that is, and the one that is goes on being read one read at a time."""
    record = muse_chats(frame, 1)[0]
    readers[record.cli_session_id] = Reader("Muse Code's reply", stuck.answer, error)
    claude = claude_chat(frame, readers)
    frame.open_session(record.to_info())
    assert fake_env.pump(lambda: readers[record.cli_session_id].reads)
    hold = threading.Event()
    readers[claude.cli_session_id].wait = hold
    try:
        frame.open_session(claude)
        assert fake_env.pump(lambda: readers[claude.cli_session_id].reads == 1)
        stuck.answer.set()
        fake_env.pump(lambda: False, timeout=0.5)
        assert frame._reader_busy and readers[claude.cli_session_id].reads == 1
    finally:
        hold.set()
    assert fake_env.pump(lambda: shown(frame) == ["Claude's reply"])


def test_a_stuck_muse_chat_is_read_once_however_often_its_looked_at(frame, stuck, readers):  # noqa: F811
    record = muse_chats(frame, 1)[0]
    reader = readers[record.cli_session_id] = Reader("Muse Code's reply", stuck.answer)
    frame.open_session(record.to_info())
    assert fake_env.pump(lambda: reader.reads)
    for _ in range(5):
        frame._refresh_chat()
    fake_env.pump(lambda: False, timeout=0.3)
    assert reader.reads == 1


@pytest.mark.parametrize("error", [None, RuntimeError("Synthetic time limit.")])
def test_going_back_to_a_stuck_chat_waits_for_the_read_it_has(frame, stuck, readers, error):  # noqa: F811
    """Each return started another read of it, until they held all of Muse
    Code's workers. It's read again once that one ends, however it does."""
    record = muse_chats(frame, 1)[0]
    reader = readers[record.cli_session_id] = Reader("Muse Code's reply", stuck.answer, error)
    claude = claude_chat(frame, readers)
    frame.open_session(record.to_info())
    assert fake_env.pump(lambda: reader.reads)
    for _ in range(3):
        frame.open_session(claude)
        assert fake_env.pump(lambda: shown(frame) == ["Claude's reply"])
        frame.open_session(record.to_info())
        fake_env.pump(lambda: reader.reads > 1, timeout=0.3)
    assert reader.reads == 1
    # That it failed is shown at once, as the next read can take as long
    # again. What it read isn't: it may be from before the newest reply.
    reader.wait = again = threading.Event()
    try:
        stuck.answer.set()
        if error is not None:
            assert fake_env.pump(lambda: frame._chat_loaded and not frame._history_known)
            assert "Couldn't load this Muse Code chat" in frame.chat_list.GetString(0)
        assert fake_env.pump(lambda: reader.reads == 2)
        if error is None:
            assert not frame._chat_loaded
    finally:
        reader.error = None
        again.set()
    assert fake_env.pump(lambda: shown(frame) == ["Muse Code's reply"])


@pytest.mark.parametrize("error", [None, RuntimeError("Synthetic time limit.")])
def test_back_in_a_slow_chat_youre_on_its_newest_message_and_its_not_read_out(  # noqa: F811
        frame, stuck, readers, monkeypatch, error):
    """The old read was from before the newest reply. Shown first, it put you
    on an older message, and the next read then spoke that reply as if it had
    just come: you had heard it when its turn ended."""
    spoken = []
    monkeypatch.setattr(frame, "_say", lambda text, *a, **k: spoken.append(text))
    record = muse_chats(frame, 1)[0]
    reader = readers[record.cli_session_id] = Reader("Older reply.", stuck.answer, error)
    claude = claude_chat(frame, readers)
    frame.open_session(record.to_info())
    assert fake_env.pump(lambda: reader.reads == 1)
    frame.open_session(claude)
    assert fake_env.pump(lambda: shown(frame) == ["Claude's reply"])
    reader.text, reader.wait = ["Older reply.", "Newest reply."], threading.Event()
    frame.open_session(record.to_info())
    again = reader.wait
    try:
        stuck.answer.set()
        assert fake_env.pump(lambda: reader.reads == 2)
    finally:
        reader.error = None
        again.set()
    assert fake_env.pump(lambda: shown(frame) == ["Older reply.", "Newest reply."])
    assert frame._selected_message().text == "Newest reply."
    assert spoken == []


def test_back_in_a_chat_while_anothers_read_runs_its_still_read_once_at_a_time(  # noqa: F811
        frame, stuck, readers):
    """The old read's result was taken while the other chat's read ran, and
    that one's end then let a second read of this chat start beside it."""
    record = muse_chats(frame, 1)[0]
    reader = readers[record.cli_session_id] = Reader("Muse Code's reply", stuck.answer)
    claude = claude_chat(frame, readers)
    claudes, again = threading.Event(), threading.Event()
    readers[claude.cli_session_id].wait = claudes
    try:
        frame.open_session(record.to_info())
        assert fake_env.pump(lambda: reader.reads == 1)
        frame.open_session(claude)
        assert fake_env.pump(lambda: readers[claude.cli_session_id].reads == 1)
        frame.open_session(record.to_info())
        reader.wait = again
        stuck.answer.set()
        fake_env.pump(lambda: reader.reads == 2, timeout=0.5)
        claudes.set()
        assert fake_env.pump(lambda: reader.reads == 2)
        fake_env.pump(lambda: reader.reads > 2, timeout=0.5)
        assert reader.reads == 2
    finally:
        claudes.set()
        again.set()
    assert fake_env.pump(lambda: shown(frame) == ["Muse Code's reply"])


@pytest.fixture
def back_in_slow_chat(frame, stuck, readers, monkeypatch):  # noqa: F811
    """Left and come back to while it's read. That read has ended well, and
    the next one is held: ``end(error)`` ends it."""
    spoken, made = [], []
    monkeypatch.setattr(frame, "_say", lambda text, *a, **k: spoken.append(text))
    record = muse_chats(frame, 1)[0]
    reader = readers[record.cli_session_id] = Reader(["First reply.", "Older reply."], stuck.answer)
    claude = claude_chat(frame, readers)
    opening = frame.sessions.open_reader
    monkeypatch.setattr(frame.sessions, "open_reader",
                        lambda info: made.append(info.key) or opening(info))

    def leave():
        frame.open_session(claude)
        assert fake_env.pump(lambda: shown(frame) == ["Claude's reply"])

    def end(error=None):
        reader.error = error
        held.set()
    frame.open_session(record.to_info())
    assert fake_env.pump(lambda: reader.reads == 1)
    leave()
    reader.wait = held = threading.Event()
    frame.open_session(record.to_info())
    stuck.answer.set()
    assert fake_env.pump(lambda: reader.reads == 2)
    yield SimpleNamespace(end=end, leave=leave, spoken=spoken, reader=reader, info=record.to_info(),
                          made=made)
    held.set()


OUTAGE = RuntimeError("Synthetic time limit.")


def test_the_next_read_carries_on_from_the_old_one(frame, back_in_slow_chat):  # noqa: F811
    """A new reader went through a compacted chat's whole raw log again."""
    slow = back_in_slow_chat
    slow.end()
    assert fake_env.pump(lambda: shown(frame) == ["First reply.", "Older reply."])
    assert slow.made.count(slow.info.key) == 1


@pytest.mark.parametrize("left_again", [False, True])
def test_what_the_old_read_found_shows_if_the_next_one_fails(frame, heard, back_in_slow_chat,  # noqa: F811
                                                             left_again):
    """It was dropped, leaving only an error line for a chat just read."""
    slow = back_in_slow_chat
    if left_again:
        slow.leave()
        frame.open_session(slow.info)
    slow.end(OUTAGE)
    assert fake_env.pump(lambda: shown(frame) == ["First reply.", "Older reply."])
    assert frame._selected_message().text == "Older reply."
    assert any("Muse Code history" in text for text in heard)  # and the failure is said
    assert slow.spoken == []


@pytest.mark.parametrize("moved", [False, True])
def test_the_read_after_that_isnt_read_out_as_new(frame, heard, back_in_slow_chat, moved):  # noqa: F811
    """Still on the last message, you go to the newest; moved, you stay."""
    slow = back_in_slow_chat
    slow.end(OUTAGE)
    assert fake_env.pump(lambda: shown(frame) == ["First reply.", "Older reply."])
    fake_env.pump(lambda: False, timeout=0.3)
    if moved:
        frame.chat_list.SetSelection(0)
    slow.reader.text, slow.reader.error = ["First reply.", "Older reply.", "Newest reply."], None
    frame._refresh_chat()
    assert fake_env.pump(lambda: shown(frame)[-1] == "Newest reply.")
    assert frame._selected_message().text == ("First reply." if moved else "Newest reply.")
    assert slow.spoken == []
    # But that something came is said: you may not have heard it, after a
    # long outage, and if you moved nothing else would tell you.
    assert heard[-1] == "Synthetic 0: 1 more message."
    slow.reader.text = [*slow.reader.text, "Just come."]  # from then on it is news
    frame._refresh_chat()
    assert fake_env.pump(lambda: len(slow.spoken) == 1)
    assert "Just come." in slow.spoken[0]


def turn_ends(frame, slow, quiet=False, stopped=False, **update):  # noqa: F811
    record = frame.store.get(slow.info.cli_session_id, provider="muse")
    frame._muse_turn_ended_sounds(record, {"state": "completed", "terminal": "completed", **update},
                                  slow.info.key, quiet, stopped=stopped)


def replies_said(slow):
    return [text for text in slow.spoken if "reply." in text]


@pytest.mark.parametrize("when", ["loading", "kept shown"])
def test_the_reply_of_a_turn_that_ended_during_an_outage_is_said(frame, heard, back_in_slow_chat, when):  # noqa: F811
    """"Muse Code finished." leaves an open chat's reply to its reader, which
    said only how many messages came."""
    slow = back_in_slow_chat
    if when == "loading":
        turn_ends(frame, slow)
    slow.end(OUTAGE)
    assert fake_env.pump(lambda: shown(frame) == ["First reply.", "Older reply."])
    fake_env.pump(lambda: False, timeout=0.3)
    if when != "loading":
        turn_ends(frame, slow)
    assert slow.spoken == ["Synthetic 0: Muse Code finished."]
    slow.reader.text = ["First reply.", "Older reply.", "Heard reply.", "Newest reply."]
    slow.reader.error = None
    frame._refresh_chat()
    assert fake_env.pump(lambda: replies_said(slow))
    frame._refresh_chat()
    fake_env.pump(lambda: False, timeout=0.3)
    assert len(replies_said(slow)) == 1 and "Newest reply." in replies_said(slow)[0]
    assert heard[-1] == "Synthetic 0: 2 more messages."


@pytest.mark.parametrize("ending, said", [
    ({"state": "failed", "terminal": "failed"}, False),
    ({"terminal": "cancelled"}, False),
    ({"terminal": "cancelled", "stopped": True}, False),
    ({"terminal": "ended"}, False),
    ({"terminal": "ended", "ran": True}, True)])
def test_an_earlier_reply_isnt_said_for_a_turn_that_gave_none(frame, heard, back_in_slow_chat,  # noqa: F811
                                                             ending, said):
    """One you'd heard sounded like the answer to a turn that failed."""
    slow = back_in_slow_chat
    slow.end(OUTAGE)
    assert fake_env.pump(lambda: shown(frame) == ["First reply.", "Older reply."])
    fake_env.pump(lambda: False, timeout=0.3)
    turn_ends(frame, slow, **ending)
    slow.reader.text, slow.reader.error = ["First reply.", "Older reply.", "Heard reply."], None
    frame._refresh_chat()
    assert fake_env.pump(lambda: heard[-1] == "Synthetic 0: 1 more message.")
    fake_env.pump(lambda: False, timeout=0.3)
    assert len(replies_said(slow)) == said


@pytest.mark.parametrize("has_it", [False, True])
def test_a_read_begun_before_the_turn_ended_doesnt_lose_its_reply(frame, heard, back_in_slow_chat,  # noqa: F811
                                                                  has_it):
    """Without it, the reply before it, which you've heard, isn't said for it."""
    slow = back_in_slow_chat
    slow.end(OUTAGE)
    assert fake_env.pump(lambda: shown(frame) == ["First reply.", "Older reply."])
    fake_env.pump(lambda: False, timeout=0.3)
    whole = ["First reply.", "Older reply.", "Heard reply.", "Newest reply."]
    slow.reader.text, slow.reader.error = whole if has_it else whole[:3], None
    slow.reader.wait = held = threading.Event()
    reads = slow.reader.reads
    try:
        frame._refresh_chat()
        assert fake_env.pump(lambda: slow.reader.reads == reads + 1)
        slow.reader.text = whole
        turn_ends(frame, slow)
        frame._refresh_chat()  # as the turn's end asks: it's read again after this one
    finally:
        held.set()
    assert fake_env.pump(lambda: shown(frame) == whole and replies_said(slow))
    frame._refresh_chat()
    fake_env.pump(lambda: False, timeout=0.3)
    assert len(replies_said(slow)) == 1 and "Newest reply." in replies_said(slow)[0]


@pytest.fixture
def caught_up(frame, heard, back_in_slow_chat):  # noqa: F811
    """Muse Code is back: a reply came with the first good read, which said
    only that one more message did. ``read(*texts)``: more, read."""
    slow = back_in_slow_chat
    slow.end(OUTAGE)
    assert fake_env.pump(lambda: shown(frame) == ["First reply.", "Older reply."])
    fake_env.pump(lambda: False, timeout=0.3)
    slow.reader.text, slow.reader.error = ["First reply.", "Older reply."], None

    def read(*texts):
        slow.reader.text = [*slow.reader.text, *texts]
        reads = slow.reader.reads
        frame._refresh_chat()
        assert fake_env.pump(lambda: slow.reader.reads > reads and not frame._reader_busy)
    slow.read = read
    read("Newest reply.")
    assert heard[-1] == "Synthetic 0: 1 more message." and slow.spoken == []
    return slow


@pytest.mark.parametrize("came_with_the_end", [(), ("You: and then?",)])
def test_a_reply_is_said_if_its_turns_end_is_heard_after_it_was_read(frame, caught_up, came_with_the_end):  # noqa: F811
    """The app asks Muse Code for a turn's end too, so an outage can delay
    that past the read that has the reply. What was sent next changes nothing."""
    turn_ends(frame, caught_up)
    caught_up.read(*came_with_the_end)
    caught_up.read()
    assert replies_said(caught_up) == ["Synthetic 0 replied. Newest reply."]


@pytest.mark.parametrize("since, ending, said", [
    (("Just come reply.",), {}, ["Synthetic 0 replied. Just come reply."]),  # said as it came
    ((), {"terminal": "failed"}, []),
    ((), {"terminal": "cancelled", "stopped": True}, []),
    ((), {"quiet": True}, []),  # its agent conversation says it
    (("You: and then?",), {}, [])])  # a later turn, which gave none
def test_a_reply_read_quietly_isnt_said_for_anything_else(frame, caught_up, since, ending, said):  # noqa: F811
    if since:
        caught_up.read(*since)
    turn_ends(frame, caught_up, **ending)
    caught_up.read()
    turn_ends(frame, caught_up)  # nor for the next turn, if that gives none
    caught_up.read()
    assert replies_said(caught_up) == said


def test_an_agent_conversations_reply_isnt_said_again_by_its_member(frame, heard, back_in_slow_chat):  # noqa: F811
    """The conversation says it."""
    slow = back_in_slow_chat
    slow.end(OUTAGE)
    assert fake_env.pump(lambda: shown(frame) == ["First reply.", "Older reply."])
    fake_env.pump(lambda: False, timeout=0.3)
    turn_ends(frame, slow, quiet=True)
    slow.reader.text, slow.reader.error = ["First reply.", "Older reply.", "Newest reply."], None
    frame._refresh_chat()
    assert fake_env.pump(lambda: heard[-1] == "Synthetic 0: 1 more message.")
    assert slow.spoken == []


@pytest.mark.parametrize("text", ["First reply.", "Newest reply."])
def test_a_favorite_the_old_read_lacks_isnt_said_to_be_gone(frame, heard, back_in_slow_chat,  # noqa: F811
                                                            monkeypatch, text):
    """It may be newer than what that read found."""
    slow, placed = back_in_slow_chat, []
    monkeypatch.setattr(frame, "_say_favorite_place", placed.append)
    frame._select_on_load = SimpleNamespace(
        key=slow.info.key, message_key=f"k-{text}", text=text, index=0, title=slow.info.title,
        favorite=SimpleNamespace(message_key=f"k-{text}", part=0, text=text))
    slow.end(OUTAGE)
    assert fake_env.pump(lambda: shown(frame) == ["First reply.", "Older reply."])
    assert any("Muse Code history" in said for said in heard)
    if text == "First reply.":  # it has this one
        assert placed == ["Message 1 of 2."]
        assert frame._selected_message().text == text
    else:
        assert placed == []
        assert frame._selected_message().text == "Older reply."


def test_what_was_kept_stays_when_the_next_read_was_skipped(frame, stuck, readers, heard, monkeypatch):  # noqa: F811
    """It was waiting for a worker when you left again, and you were back
    before the window was told it had been skipped."""
    record, *others = muse_chats(frame, 4)
    first, made = threading.Event(), []
    reader = readers[record.cli_session_id] = Reader("Older reply.", first)
    claude = claude_chat(frame, readers)
    opening = frame.sessions.open_reader
    monkeypatch.setattr(frame.sessions, "open_reader",
                        lambda info: made.append(info.key) or opening(info))
    info = record.to_info()
    try:
        frame.open_session(info)
        assert fake_env.pump(lambda: reader.reads == 1)
        frame.open_session(claude)
        assert fake_env.pump(lambda: shown(frame) == ["Claude's reply"])
        for other in others:
            frame._prepare_runtime_chat(other.to_info())
        assert fake_env.pump(lambda: len(stuck.asked) == 2)
        frame.open_session(info)
        first.set()  # kept, and its worker goes to the third of the others
        assert fake_env.pump(lambda: len(stuck.asked) == 3 and not frame._left_reads)
        frame.open_session(claude)
        assert fake_env.pump(lambda: shown(frame) == ["Claude's reply"])
        reader.error = OUTAGE
        stuck.answer.set()
        frame._muse_pool.submit(lambda: None).result(10)
        time.sleep(0.2)  # skipped, and the window hasn't been told
        assert reader.reads == 1
        frame.open_session(info)
    finally:
        first.set()
    assert fake_env.pump(lambda: frame._chat_loaded)
    assert shown(frame) == ["Older reply."]
    assert made.count(info.key) == 1


def test_a_chats_title_isnt_taken_for_a_key_on_a_mac(frame, heard, monkeypatch):  # noqa: F811
    from thechatplace.ui import main_frame
    real = main_frame.key_name
    monkeypatch.setattr(main_frame, "key_name", lambda text, *a: real(text, "darwin"))
    monkeypatch.setattr(frame, "_open_modal", lambda: frame)
    info = OwnSession("019a84c2-a1f0-7e3b-9c1e-000000000098", "Fix Ctrl+C and Enter", r"C:\work",
                      provider="muse", started=True).to_info()
    frame._session_properties_read(info, None, "", 0, "", None)
    assert heard == ["Properties of Fix Ctrl+C and Enter: another window is open. Close it and "
                     "press Option+Return on that chat again."]


@pytest.mark.parametrize("target", ["_select_on_load", "_land_on_load"])
def test_the_old_read_doesnt_use_up_the_message_youre_to_land_on(frame, stuck, readers, target):  # noqa: F811
    """Back from a search, a favorite or Express: a read that failed, or from
    before that message, would leave the next with nowhere to land."""
    record = muse_chats(frame, 1)[0]
    reader = readers[record.cli_session_id] = Reader(
        "Muse Code's reply", stuck.answer, RuntimeError("Synthetic time limit."))
    claude = claude_chat(frame, readers)
    frame.open_session(record.to_info())
    assert fake_env.pump(lambda: reader.reads == 1)
    frame.open_session(claude)
    assert fake_env.pump(lambda: shown(frame) == ["Claude's reply"])
    frame.open_session(record.to_info())
    key = record.to_info().key
    wanted = (SimpleNamespace(key=key, message_key="k-Muse Code's reply", text="") if target == "_select_on_load"
              else (key, "k-Muse Code's reply", 0))
    setattr(frame, target, wanted)
    reader.wait = again = threading.Event()
    try:
        stuck.answer.set()
        assert fake_env.pump(lambda: reader.reads == 2)
        assert getattr(frame, target) is wanted  # still there for the read that's fresh
    finally:
        setattr(frame, target, None)
        reader.error = None
        again.set()
    assert fake_env.pump(lambda: shown(frame) == ["Muse Code's reply"])


def test_back_in_a_chat_whose_read_waits_for_a_worker_it_keeps_its_place(frame, stuck, readers):  # noqa: F811
    """It was skipped as its chat had been left, and asked for again behind
    everything else waiting."""
    record, *others = muse_chats(frame, 4)
    fill_workers(frame, stuck, others)
    reader = readers[record.cli_session_id] = Reader("Muse Code's reply")
    claude = claude_chat(frame, readers)
    frame.open_session(record.to_info())
    frame.open_session(claude)
    assert fake_env.pump(lambda: shown(frame) == ["Claude's reply"])
    frame.open_session(record.to_info())
    stuck.answer.set()
    deadline = time.monotonic() + 3
    while not reader.reads and time.monotonic() < deadline:
        time.sleep(0.01)  # the window does nothing meanwhile: no new read is asked for
    assert reader.reads == 1
    assert fake_env.pump(lambda: shown(frame) == ["Muse Code's reply"])


def test_a_read_left_waiting_for_a_worker_isnt_made_once_its_chat_is_left(frame, stuck, readers):  # noqa: F811
    """Arrowing through Muse Code chats while it's stuck: those you've left
    aren't read when a worker comes free."""
    records = muse_chats(frame)
    for record in records:
        readers[record.cli_session_id] = Reader(record.title, stuck.answer)
        frame.open_session(record.to_info())
    last = readers[records[-1].cli_session_id]
    stuck.answer.set()
    assert fake_env.pump(lambda: shown(frame) == [records[-1].title])
    assert last.reads and not readers[records[-2].cli_session_id].reads


@pytest.mark.parametrize("member, workers", [("muse", MUSE_WORKER), ("codex", "hub")])
def test_an_agent_conversation_is_read_where_its_members_are(frame, stuck, readers, member, workers):  # noqa: F811
    """Opening one reads its members' chats, so a Muse Code member's request
    would hold a shared worker under the conversation's own provider."""
    conversation = agents.new_conversation("Synthetic conversation", [
        agents.Member("claude", "c1", "Claude"), agents.Member(member, "m1", "Other")])
    frame.agents.add(conversation)
    reader = readers["conversation"] = Reader("Synthetic reply.")
    info = agents.rows([], [conversation])[0]
    frame.sessions.open_reader = lambda _info: reader
    frame.open_session(info)
    assert fake_env.pump(lambda: reader.reads)
    assert reader.worker.startswith(workers)


@pytest.mark.parametrize("provider, workers", [("muse", MUSE_WORKER), ("claude", "hub")])
def test_expresss_whole_reply_is_read_on_its_providers_workers(frame, stuck, monkeypatch,  # noqa: F811
                                                                provider, workers):
    read_on = []
    monkeypatch.setattr(frame.sessions, "last_reply",
                        lambda info: read_on.append(threading.current_thread().name) or "")
    record = OwnSession("019a84c2-a1f0-7e3b-9c1e-000000000099", "Synthetic", r"C:\work",
                        provider=provider, started=True)
    frame._express_whole_reply(record.to_info(), lambda text: None)
    assert fake_env.pump(lambda: read_on)
    assert read_on[0].startswith(workers)


def test_expresss_reply_for_an_agent_conversation_doesnt_wait_for_muse_code(frame, stuck, monkeypatch):  # noqa: F811
    """A conversation's latest reply is the line Express has: nothing is
    asked of its Muse Code member, so a stuck one mustn't hold it up."""
    fill_workers(frame, stuck, muse_chats(frame, 3))
    conversation = agents.new_conversation("Synthetic conversation", [
        agents.Member("claude", "c1", "Claude"), agents.Member("muse", "m1", "Muse Code")])
    frame.agents.add(conversation)
    info = agents.rows([], [conversation])[0]
    info.last_reply = "Claude: Synthetic reply."
    monkeypatch.setattr(frame, "_express_open", True)
    monkeypatch.setattr(frame, "_express_selected", lambda: info)
    replies = []
    frame._express_whole_reply(info, replies.append)
    assert fake_env.pump(lambda: replies == ["Claude: Synthetic reply."])


@pytest.fixture
def properties_of(frame, stuck, monkeypatch):  # noqa: F811
    """Alt+Enter on a chat, a Muse Code one's read stuck. ``opened``: the
    titles of the dialogs; ``workers``: which worker read each chat."""
    opened, workers = [], {}

    def facts(info):
        workers[info.key] = threading.current_thread().name
        if info.provider in ("muse", "codex"):
            stuck.answer.wait(20)
        return None, "", 0
    monkeypatch.setattr(frame.sessions, "open_reader_with_facts", facts)
    monkeypatch.setattr(frame, "_show_properties", lambda title, *a, **k: opened.append(title))
    monkeypatch.setattr(wx.Window, "FindFocus", staticmethod(lambda: frame.session_list))

    def press(info):
        monkeypatch.setattr(frame, "_selected_session", lambda *a, **k: info)
        frame.on_properties()
    return SimpleNamespace(press=press, opened=opened, workers=workers)


def test_another_chats_properties_open_while_a_muse_chats_are_stuck(frame, stuck, readers, heard,  # noqa: F811
                                                                     properties_of):
    """One flag for the whole window: Alt+Enter on any other chat did nothing
    until Muse Code's time limit, and said nothing."""
    muse, other = (record.to_info() for record in muse_chats(frame, 2))
    claude = claude_chat(frame, readers)
    properties_of.press(muse)
    assert fake_env.pump(lambda: muse.key in properties_of.workers)
    properties_of.press(claude)
    assert fake_env.pump(lambda: properties_of.opened == ["Properties of Synthetic Claude"])
    assert heard == []
    # Another Muse Code chat's would only wait as well, holding a second of
    # its three workers: a few, and no chat of its could be sent to or opened.
    properties_of.press(other)
    assert heard == ["Still reading the properties of Synthetic 0. Muse Code chats are read "
                     "one at a time."]
    stuck.answer.set()
    assert fake_env.pump(lambda: len(properties_of.opened) == 2)
    assert other.key not in properties_of.workers
    properties_of.press(other)
    assert fake_env.pump(lambda: properties_of.opened[2:] == ["Properties of Synthetic 1"])


def test_properties_hold_one_shared_worker_for_each_provider(frame, stuck, heard, properties_of):  # noqa: F811
    """Three Codex chats' while Codex was stuck held all three, which the
    session list and every other AI's chats need."""
    chats = [OwnSession(f"019a84c2-a1f0-7e3b-9c1e-0000000002{n:02d}", f"Codex {n}", r"C:\work",
                        provider="codex", started=True).to_info() for n in range(3)]
    for info in chats:
        properties_of.press(info)
    assert fake_env.pump(lambda: properties_of.workers)
    assert shared_worker_is_free(frame)
    assert list(properties_of.workers) == [chats[0].key]
    assert heard == ["Still reading the properties of Codex 0. Codex chats are read one at a time."] * 2
    stuck.answer.set()
    assert fake_env.pump(lambda: properties_of.opened == ["Properties of Codex 0"])


def test_a_chat_given_a_new_id_as_its_properties_are_read_holds_up_no_other(frame, stuck, heard,  # noqa: F811
                                                                            properties_of):
    """Claude can name a chat anew as it starts, on the open chat itself: its
    mark was never cleared, and no other chat's Properties opened again."""
    first, other = (record.to_info() for record in muse_chats(frame, 2))
    properties_of.press(first)
    assert fake_env.pump(lambda: properties_of.workers)
    first.key = "muse:synthetic-new-id"
    stuck.answer.set()
    assert fake_env.pump(lambda: properties_of.opened == ["Properties of Synthetic 0"])
    properties_of.press(other)
    assert fake_env.pump(lambda: properties_of.opened[1:] == ["Properties of Synthetic 1"])
    assert heard == [] and not frame._properties_busy


def test_alt_enter_again_on_a_chat_still_being_read_says_so(frame, stuck, heard, properties_of):  # noqa: F811
    info = muse_chats(frame, 1)[0].to_info()
    properties_of.press(info)
    properties_of.press(info)
    assert heard == ["Still reading the properties of Synthetic 0."]
    stuck.answer.set()
    assert fake_env.pump(lambda: properties_of.opened)
    fake_env.pump(lambda: False, timeout=0.3)
    assert properties_of.opened == ["Properties of Synthetic 0"]
    properties_of.press(info)  # and it can be asked for again
    assert fake_env.pump(lambda: len(properties_of.opened) == 2)
    assert len(heard) == 1


def test_properties_read_a_muse_chat_on_muse_codes_workers(frame, stuck, properties_of):  # noqa: F811
    info = muse_chats(frame, 1)[0].to_info()
    properties_of.press(info)
    assert fake_env.pump(lambda: properties_of.workers)
    assert properties_of.workers[info.key].startswith(MUSE_WORKER)


@pytest.fixture
def running(frame, stuck, heard):  # noqa: F811
    """A Muse Code chat, open, with a turn running."""
    record = muse_chats(frame, 1)[0]
    frame._open = record.to_info()
    frame._muse_runtime[record.cli_session_id] = {"state": "running"}
    return record


def test_a_steer_goes_on_muse_codes_workers(frame, stuck, running, monkeypatch):  # noqa: F811
    monkeypatch.setattr(frame, "_can_edit", lambda info: True)
    frame.reply_text.SetValue("Synthetic change of plan.")
    frame.on_steer()
    assert fake_env.pump(lambda: stuck.asked == ["steer"])
    assert stuck.workers["steer"].startswith(MUSE_WORKER)


def test_a_queued_message_steered_goes_on_muse_codes_workers(frame, stuck, running, monkeypatch):  # noqa: F811
    info = running.to_info()
    item = frame._muse_item("Synthetic message.", "Synthetic message.", ())
    frame._muse_put(info.key, item)
    monkeypatch.setattr(frame, "_muse_selected", lambda _info: (0, item))
    frame._steer_muse_queued(info)
    assert fake_env.pump(lambda: stuck.asked == ["steer"])
    assert stuck.workers["steer"].startswith(MUSE_WORKER)


def test_export_session_reads_a_muse_chat_on_muse_codes_workers(frame, stuck, heard, monkeypatch,  # noqa: F811
                                                                 tmp_path):
    info = muse_chats(frame, 1)[0].to_info()
    target, read_on = tmp_path / "out.md", []

    class Save:
        def __init__(self, *_args, **_kwargs):
            pass

        def ShowModal(self):
            return wx.ID_OK

        def GetPath(self):
            return str(target)

        def GetFilterIndex(self):
            return 0

        def Destroy(self):
            pass

    def read(_info):
        read_on.append(threading.current_thread().name)
        return Transcript(messages=[ChatMessage(ASSISTANT, "Synthetic reply.", key="k")])
    monkeypatch.setattr(wx, "FileDialog", Save)
    monkeypatch.setattr(frame, "_selected_session", lambda *a, **k: info)
    monkeypatch.setattr(frame.sessions, "has_history", lambda _info: True)
    monkeypatch.setattr(frame.sessions, "read", read)
    frame.on_export()
    assert fake_env.pump(lambda: heard[-1].startswith("Exported Synthetic 0, 1 message,"))
    assert "Synthetic reply." in target.read_text(encoding="utf-8")
    assert len(read_on) == 1 and read_on[0].startswith(MUSE_WORKER)


def test_a_muse_chats_sub_agent_is_read_on_muse_codes_workers(frame, stuck, monkeypatch):  # noqa: F811
    frame._open = muse_chats(frame, 1)[0].to_info()
    read_on, opened = [], []

    def open_conversation(_sub):
        read_on.append(threading.current_thread().name)
        return Reader("Synthetic reply.")
    monkeypatch.setattr(frame, "_subagent_tracker", SimpleNamespace(open_conversation=open_conversation))
    monkeypatch.setattr(frame, "_subagent_read", lambda *a, **k: opened.append(a))
    frame._open_subagent(SimpleNamespace(readable=True, provider="muse", name="Synthetic sub-agent"))
    assert fake_env.pump(lambda: opened)
    assert len(read_on) == 1 and read_on[0].startswith(MUSE_WORKER)


@pytest.mark.parametrize("case", CASES)
@pytest.mark.parametrize("command_id", chat_menu_ids())
def test_no_chat_menu_command_asks_muse_code_on_a_shared_worker(world, monkeypatch, command_id, case):  # noqa: F811
    """Every Chat menu command, in every case: what it asks of Muse Code is
    never asked from the workers the session list needs."""
    put_in_case(world, case)
    on_shared, asked = [], []
    frame, sessions = world.frame, world.frame.sessions

    def submit(fn, *args, **kwargs):
        on_shared.append(True)
        try:
            return fn(*args, **kwargs)
        finally:
            on_shared.pop()
    monkeypatch.setattr(frame._pool, "submit", submit)

    def watched(name, provider_of):
        real = getattr(sessions, name)

        def run(*args, **kwargs):
            if on_shared and provider_of(args) == "muse":
                asked.append((name, args[0] if isinstance(args[0], str) else ""))
            return real(*args, **kwargs)
        monkeypatch.setattr(sessions, name, run)
    watched("owned_action", lambda args: args[1].provider)
    watched("create_owned", lambda args: args[0])
    watched("fork_owned", lambda args: args[0].provider)
    watched("model_choices", lambda args: args[0])
    for name in ("read", "last_reply", "open_reader", "open_reader_with_facts"):
        watched(name, lambda args: args[0].provider)
    frame._command_handlers()[command_id](wx.CommandEvent())
    assert asked == []


def test_closing_ends_muse_codes_workers_without_waiting_for_them(frame, stuck, monkeypatch):  # noqa: F811
    for record in muse_chats(frame):
        frame._prepare_runtime_chat(record.to_info())
    assert fake_env.pump(lambda: stuck.asked)
    monkeypatch.setattr(frame, "_close_providers", lambda: None)
    started = len(stuck.asked)
    frame._on_close(SimpleNamespace(CanVeto=lambda: False, Skip=lambda: None))
    stuck.answer.set()
    for pool in (frame._muse_pool, frame._muse_stop_pool):
        pool.shutdown(wait=True)
        with pytest.raises(RuntimeError):
            pool.submit(lambda: None)
    assert len(stuck.asked) == started  # those still waiting for a worker never went
