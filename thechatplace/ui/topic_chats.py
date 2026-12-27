"""Chat, Topics (#780): the window's side of ``topics.py``.

The reply box says which topic your message goes to: the chat's current one,
or the one it's been aimed at (``topics.Aim``), an earlier topic or a new one
you've named. Nothing in the chat changes until you send. Then that topic
becomes the current one, and the message goes as any message does
(``_send_claude``); if it can't, the chat is put back as it was. The messages
list shows every topic, each under a row of its own, and the chat keeps its
row, name, groups and settings.
"""
from __future__ import annotations

import dataclasses
from typing import Dict, List, Optional, Tuple

import wx

from .. import hub, platform_paths, sound_events, topics, usage
from ..claude_cli import new_session_id
from ..favorites import kept_note
from ..list_model import Landing
from ..sessions import IDLE, KEPT, OWN, WORKING, SessionInfo
from ..topics import Aim, Topic, spoken_name
from ..transcript import TAIL_KINDS, TOPIC, ChatMessage
from ..ui_text import end_sentence
from .dialogs import single_choice_dialog


class TopicChats:
    """Mixed into MainFrame."""

    #: The row to put the list on once a new topic's divider is in it.
    _topic_landing: Optional[str] = None
    #: Where each chat's reply box is aimed, by the chat's key, when that isn't
    #: its current topic. Not kept over a restart.
    _aims: Dict[str, Aim]
    #: What the reply box is named for now: (chat, topic number, API credits).
    _reply_named_for: Tuple = ()
    #: The messages list's row as the reply box was aimed, until you move from
    #: it: a topic's title you haven't gone to yourself doesn't change the aim.
    _aimed_on: Optional[str] = None
    #: New Topic is closing, and the focus goes to the reply box.
    _reply_on_return = False

    # -- which topic your message goes to -------------------------------------------

    @property
    def _aim(self) -> Optional[Aim]:
        return self._aims.get(self._open.key) if self._open is not None else None

    def _as_aimed(self, info: SessionInfo) -> SessionInfo:
        """A chat whose original Claude Code has cleaned up is read-only, but
        not while your message starts a new topic in it, or goes to one Claude
        Code still has."""
        if info.source == KEPT and info.kept_from == OWN and info.key in self._aims:
            return dataclasses.replace(info, source=OWN, kept_from="", kept_transcript=None)
        return info

    def _reply_topic(self) -> Optional[Tuple[int, str]]:
        """The number and name of the topic your message goes to, or None in a
        chat that has only ever had one."""
        aim = self._aim
        if aim is not None:
            return aim.number, aim.title
        if self._open is None or not self._open.topics:
            return None
        topic = self._open.topics[-1]
        return topic.number, self._topic_name(topic)

    def _topic_name(self, topic: Topic) -> str:
        return topics.name_of(topic, (m for m in self._chat_messages
                                      if m.topic == topic.native_id))

    def _reply_words(self) -> str:
        """" to topic 2: Billing", for the reply box's name; "" where there's
        only one it could go to."""
        found = self._reply_topic()
        if found is None:
            return ""
        aim = self._aim
        return (" to new " if aim is not None and aim.new else " to ") + spoken_name(
            *found, limit=topics.MAX_REPLY_NAME)

    def _reply_state(self) -> str:
        """Where a message goes, for the messages list's description."""
        aim, info = self._aim, self._open
        if aim is not None:
            return f", your message goes to {'new ' if aim.new else ''}topic {aim.number}"
        return f", topic {info.topics[-1].number}" if info.topics else ""

    def _set_aim(self, aim: Optional[Aim]) -> None:
        """Your next message in the open chat goes to ``aim``, or to its
        current topic again. What you've typed and attached stays."""
        key = self._open.key
        if aim is None:
            self._aims.pop(key, None)
        else:
            self._aims[key] = aim
        self._aimed_on = self.chat_rows.selected_key
        listed = self._current_info(key)
        if listed is not None and listed.source == KEPT:
            self._open = self._as_aimed(listed)  # _update_send_state shows its reply box, or not
            draft = self._drafts.get(self._open.cli_session_id, "")
            if self._open.is_own and draft and not self.reply_text.GetValue():
                self.reply_text.SetValue(draft)  # from when it could last be written in
                self.reply_text.SetInsertionPointEnd()
        # A suggestion was about the current topic: it's in the box only while
        # that's where the box sends (#474).
        native = self._open.cli_session_id
        if aim is None:
            self._place_suggestion(sound=False)
        elif self.reply_text.GetValue() == self._suggestions.get(native):
            self.reply_text.ChangeValue("")
        self._update_send_state()
        self._update_heading()
        self._update_status_context()

    def _aim_at(self, native_id: str) -> None:
        """The reply box is for this topic of the open chat. Said, once the
        focus has moved, when it can't be, or when a new topic you'd named is
        let go of; the box's own name says the rest."""
        own = self._topics_own(self._open)
        topic = next((t for t in topics.every(own) if t.native_id == native_id),
                     None) if own is not None else None
        if topic is None:
            return
        was = self._aim
        current = native_id == own.cli_session_id
        aim = None if current else Aim(topic.number, self._topic_name(topic), native_id)
        if was is not None and current and self._is_kept_now():
            # Nothing can be sent to this one, and the box would go, with what's in it.
            wx.CallAfter(self._feedback, self._topic_gone_text(topic))
            return
        if not current and platform_paths.transcript_path(
                topic.cwd or own.cwd, native_id) is None:
            wx.CallAfter(self._feedback, self._topic_gone_text(topic))
            return
        if aim == was:
            return
        self._set_aim(aim)
        if was is not None and was.new:
            wx.CallAfter(self._feedback, self._not_started_text(was))

    def _is_kept_now(self) -> bool:
        """The open chat is read-only but for where your message is going."""
        listed = self._current_info(self._open.key)
        return listed is not None and listed.source == KEPT

    def _topic_gone_text(self, topic: Topic) -> str:
        found = self._reply_topic()
        where = f" Your message goes to topic {found[0]}." if (
            found is not None and found[0] != topic.number and self._can_edit(self._open)) else ""
        return (f"Claude Code no longer has topic {topic.number}, so nothing more can be sent to "
                f"it. You can still read it here, and in a new topic Claude can look it up if you "
                f"ask.{where}")

    @staticmethod
    def _not_started_text(aim: Aim) -> str:
        return f"Topic {aim.number} wasn't started."

    def _aim_from_row(self) -> None:
        """You're on your way to the reply box. From a topic's own row, as from
        a session's, it's that topic's; from a message, it stays as it was. So
        it does from a row you haven't moved to since the box was aimed: The
        Chat Place may have put you there, on a topic it had just added."""
        if (wx.Window.FindFocus() is self.chat_list and self._on_topic_row()
                and not (self._aim is not None
                         and self._aimed_on == self.chat_rows.selected_key)):
            self._aim_at(self._selected_message().topic)

    def _on_moved_in_messages(self, event: wx.CommandEvent) -> None:
        self._aimed_on = None
        event.Skip()

    def _on_topic_row(self) -> bool:
        """You're on a topic's own row, in the open chat's messages."""
        message = self._selected_message() if self._open is not None else None
        return message is not None and message.kind == TOPIC

    def _on_reply_click(self, event: wx.MouseEvent) -> None:
        self._aim_from_row()
        event.Skip()

    def _settle_aim(self, say: bool = False) -> None:
        """You're leaving the open chat. With nothing written for it, the topic
        the box was aimed at is let go of: a new one was never started, and
        leaves nothing behind."""
        aim = self._aim
        if (aim is None or self.reply_text.GetValue().strip()
                or self._attachments.get(self._open.cli_session_id)):
            return
        self._set_aim(None)
        if say and aim.new:
            self._feedback(self._not_started_text(aim))

    # -- whether it can change -------------------------------------------------------

    def _topics_own(self, info: Optional[SessionInfo]):
        """The record of a chat that can have topics, or None."""
        if info is None or info.provider != "claude" or not (
                info.is_own or (info.source == KEPT and info.kept_from == OWN)):
            return None
        return self.store.get(info.cli_session_id)

    def _topics_problem(self, info: Optional[SessionInfo], then: str) -> str:
        """Why the loaded chat's topic can't change now, or "". ``then``: what
        to do once it can."""
        if info is None:
            return "Load a chat first, then " + then + " in it."
        # One whose original Claude Code has cleaned up is read-only, but a new
        # topic never needs it, so the chat goes on.
        if info.provider != "claude" or not (
                info.is_own or (info.source == KEPT and info.kept_from == OWN)):
            return "Topics are only for Claude chats started in The Chat Place."
        session_id = info.cli_session_id
        if self.store.get(session_id) is None:
            return f"Couldn't change topics in {info.title} just now. Try again in a moment."
        conversation = self.agents.containing("claude", session_id)
        if conversation is not None:
            return (f"{info.title} is in the agent conversation {conversation.title}, so it "
                    "can't change topics.")
        runner = self._runners.get(session_id)
        if runner is not None and not self._online_only(runner):
            return self._running_refusal(
                session_id, "Claude is still working in this chat. Let it finish, or stop it, "
                            f"then {then}.")
        if session_id in self._rewinding_files:
            return "Still putting the files back. Try again in a moment."
        if runner is None and info.state == WORKING:
            return f"{info.title} is working outside The Chat Place. Let it finish first."
        return ""

    def _new_topic_problem(self, info) -> str:
        """Why the loaded chat can't start a topic now, or ""."""
        problem = self._topics_problem(info, "start a new topic")
        if problem:
            return problem
        own = self.store.get(info.cli_session_id)
        if not self._session_exists(own):
            return ("This topic has no messages yet." if own.topics else
                    "This chat has no messages yet.") + " Send one before you start a new topic."
        return ""

    # -- New Topic ---------------------------------------------------------------

    def on_new_topic(self):
        """Chat, Topics, New Topic (Ctrl+Shift+M): name it, then write its
        first message, which starts it. Until that's sent, the chat has no
        such topic; Escape here changes nothing at all."""
        info = self._open
        problem = self._new_topic_problem(info)
        if problem:
            self._feedback(problem)
            return
        aim = self._aim
        number = topics.next_number(self.store.get(info.cli_session_id))
        name = aim.title if aim is not None and aim.new else ""
        returning_to, opened_on = wx.Window.FindFocus(), self._open_key()
        named: List[str] = []

        def ok(text: str) -> None:
            # While the dialog is up, so the reply box you come back to is
            # named for the topic already, and is what the focus goes to.
            if self._open_key() != opened_on:
                return
            named.append(text)
            self._set_aim(Aim(number, topics.given_title(text, number)))
            self._reply_on_return = True
        self._ask_text("New Topic", "Topic name:", name or topics.suggested_name(number),
                       on_ok=ok, max_length=topics.MAX_TOPIC_TITLE)
        self._reply_on_return = False
        if not named:
            if returning_to:
                self._back_from_dialog(opened_on, returning_to)
            return
        self._reply_box_instead()
        self._feedback(f"Your next message starts topic {number}. Earlier messages stay here for "
                       "you and aren't sent to Claude.")

    def _back_to_reply(self) -> bool:
        """The window is active again after New Topic: to the reply box, not by
        way of what had the focus before. True if it went."""
        if not self._reply_on_return:
            return False
        self._reply_on_return = False
        self._reply_box_instead()
        self._last_focus = self.reply_text
        return True

    def on_reply_in_topic(self):
        """Chat, Topics, Reply in This Topic: as Tab from its row."""
        info = self._open
        own = self._topics_own(info)
        if own is None or self._express_open:
            self._feedback(self._topics_problem(info, "choose a topic") or "No session loaded.")
            return
        self._aim_at(self._native_here(own))
        self._focus_reply_box()

    def _native_here(self, own) -> str:
        """The topic you're in, by its session: the one whose messages you're
        among, or the current one."""
        message = self._chat_shown.get(self._chat_command_key())
        ids = own.native_ids()
        return message.topic if message is not None and message.topic in ids else ids[-1]

    # -- sending to it -----------------------------------------------------------------

    def _send_to_aim(self, info: SessionInfo, aim: Aim, message: str, attached: List[str]) -> bool:
        """Send, with the reply box aimed at a topic that isn't the current
        one: that topic is current from now on. True once it's on its way;
        else the chat is as it was, and the message is still yours."""
        problem = (self._new_topic_problem(info) if aim.new else
                   self._topics_problem(info, "send this"))
        if problem:
            self._feedback(problem)
            return False
        old_id, new_id = info.cli_session_id, aim.native_id or new_session_id()
        gone = None if aim.new else next(
            (t for t in info.topics if t.native_id == aim.native_id
             and platform_paths.transcript_path(t.cwd or info.cwd, t.native_id) is None), None)
        if gone is not None:
            if not self._is_kept_now():  # else the box would go, with your message in it
                self._set_aim(None)
            self._feedback("Not sent. " + self._topic_gone_text(gone))
            return False
        before, listed = self.store.get(old_id), self._current_info(info.key)
        changed = (self._store_write(self.store.start_topic, old_id, new_id, aim.title)
                   if aim.new else self._store_write(self.store.return_to_topic, old_id, new_id))
        if not changed:
            return False
        self._change_topic(info, old_id, new_id)
        if not self._send_claude(self._open, message, attached):
            if self._store_write(self.store.undo_topic, new_id, before):
                self._carry_topic(new_id, old_id)
                self._open = info
                if listed is not None:
                    self._list_as(listed)
                self._show_attachments()
                self._update_send_state()
                self._update_heading()
            else:  # not saved either: it's the topic's from now on
                self._aims.pop(info.key, None)
                self._topic_changed(new_id)
            return False
        self._aims.pop(info.key, None)
        self._clear_suggestions(old_id)  # it was about the topic before
        # One only online for Remote Control goes offline: its process has the
        # old topic open. It ends by itself, and nothing waits for it.
        self._take_offline(old_id)
        self._topic_changed(new_id)
        return True

    def _carry_topic(self, old_id: str, new_id: str) -> None:
        """What's kept by the chat's current session goes with it to another."""
        for table in (self._drafts, self._attachments):
            if old_id in table:
                table[new_id] = table.pop(old_id)
        if old_id in self._windows:
            self._windows.setdefault(new_id, self._windows[old_id])
        if old_id in self._api_confirmed:  # asked once a run for the chat (#658)
            self._api_confirmed.add(new_id)
        self._rename_spend(old_id, new_id, new_topic=True)

    def _change_topic(self, info: SessionInfo, old_id: str, new_id: str) -> None:
        """The open chat's record has another current topic now, and so does
        the window, but for the messages list, which reads it again."""
        self._carry_topic(old_id, new_id)
        own = self.store.get(new_id)
        fresh = own.to_info()
        self._open = dataclasses.replace(
            info, source=OWN, kept_from="", kept_transcript=None,
            cli_session_id=new_id, cwd=own.cwd, topics=fresh.topics, state=IDLE, detail="",
            desktop_session_id="", last_activity_ms=fresh.last_activity_ms,
            remote=self._remote_shown(own))
        self._list_as(self._open)

    def _list_as(self, info: SessionInfo) -> None:
        self._snapshot.sessions = [info if s.key == info.key else s
                                   for s in self._snapshot.sessions]

    def _topic_changed(self, current: str) -> None:
        """The open chat is read again with its topics as they are, to be on
        the current one's row when you next come to its messages."""
        self._topic_landing = topics.KEY_PREFIX + current
        self._chat_tasks, self._task_statuses = [], None
        self._reset_subagents()
        self._reread_topics()
        self._show_attachments()
        self._update_send_state()
        self._update_heading()
        self.refresh_sessions()

    def _unstarted_topic(self, session_id: str) -> bool:
        """A topic whose first message hasn't reached Claude, in a chat with others."""
        own = self.store.get(session_id)
        return own is not None and bool(own.topics) and not self._session_exists(own)

    def _undo_unstarted_topic(self, session_id: str) -> None:
        """A new topic's first message never reached Claude, so the chat has no
        such topic: it's one your message will start again, if you have it
        back."""
        if session_id in self._runners or not self._unstarted_topic(session_id):
            return
        own = self.store.get(session_id)
        info = self._open if (self._open is not None
                              and self._open.cli_session_id == session_id) else None
        aim, key = Aim(own.topic_number, own.topic_title), own.list_key
        back_to = own.topics[-1]["native_id"]
        if not self._store_write(self.store.delete_topic, session_id, session_id):
            return
        if info is None:
            self._carry_topic(session_id, back_to)
            if self._drafts.get(back_to, "").strip() or self._attachments.get(back_to):
                self._aims.setdefault(key, aim)
            self.refresh_sessions()
            return
        self._change_topic(info, session_id, back_to)
        since = self._aim  # where you've aimed the box while it was starting
        kept = bool(self.reply_text.GetValue().strip() or self._attachments.get(back_to))
        now = (None if since.native_id == back_to else since) if since is not None else (
            aim if kept else None)
        # Before the chat is read: whether it's read-only hangs on this.
        self._set_aim(now)
        self._topic_changed(back_to)
        if since is None and not kept:
            self._feedback(self._not_started_text(aim))

    def _reread_topics(self) -> None:
        """Read the loaded chat again with its topics as they are now. Its rows
        stay as they are until it's read, so you keep your place."""
        self._reader = None
        self._open_generation += 1
        self._refresh_chat()

    def _land_on_new_topic(self) -> None:
        """The current topic's row is in the list: be on it when you next come
        to the messages. Never moved while you're in them."""
        key = self._topic_landing
        if key is None or key not in self._chat_row_keys:
            return
        self._topic_landing = None
        if not self.chat_rows.has_focus():
            self.chat_rows.update(self.chat_rows.rows, Landing.on(key))
            self._aimed_on = self.chat_rows.selected_key

    def _topics_changed_since(self, snap) -> bool:
        """``snap`` was read before a chat's topic changed: it has the chat by
        the topic before, and taking it would send your next message there."""
        current = {own.list_key: own.cli_session_id for own in self.store.all()}
        return any(current.get(info.key, info.cli_session_id) != info.cli_session_id
                   for info in snap.sessions)

    # -- Delete Topic ------------------------------------------------------------------

    def _delete_topic_problem(self, info, own, topic: Topic) -> str:
        native = topic.native_id
        if native in self._snapshot.desktop_cli_ids or native.startswith("local_"):
            return (f"Topic {topic.number} shares its id with a desktop app session, so its files "
                    "aren't deleted here.")
        if native in self._rewinding_files:
            return "Still putting the files back. Try again in a moment."
        if native != own.cli_session_id:
            # Another topic at work doesn't stop this one going.
            if native in self._runners:
                return self._running_refusal(native, "Claude is still working in that topic.")
            live = hub.load_live_status().get(native)
            return (f"Topic {topic.number} is working outside The Chat Place. Let it finish first."
                    if live is not None and live.status == "busy" else "")
        if native in self._runners:
            return self._running_refusal(
                native, f"Claude is still working in topic {topic.number}. Let it finish, or stop "
                        "it, then delete it.")
        return self._topics_problem(info, "delete the topic")

    def on_delete_topic(self):
        """Chat, Topics, Delete Topic (Shift+Delete on its row): the one you're
        in, for good, after a question."""
        info = self._open
        own = self._topics_own(info)
        if own is None or self._express_open:
            self._feedback(self._topics_problem(info, "choose a topic") or "No session loaded.")
            return
        if not own.topics:
            self._feedback("This is the chat's only topic. Delete Session Permanently, in the "
                           "Session menu, deletes the chat.")
            return
        if not self._chat_loaded or self._reader is None:
            self._feedback("The messages are still loading.")  # the question says how many go
            return
        native = self._native_here(own)
        every = topics.every(own)
        topic = next(t for t in every if t.native_id == native)
        problem = self._delete_topic_problem(info, own, topic)
        if problem:
            self._feedback(problem)
            return
        name = self._topic_name(topic)
        said = f"topic {topic.number}" + (f", {name}," if name else "")
        count = sum(1 for m in self._chat_messages if m.topic == native
                    and m.kind not in (*TAIL_KINDS, TOPIC) and not m.is_activity)
        what = ("It has no messages." if not count else
                f"Its {'message is' if count == 1 else f'{count:,} messages are'} deleted from "
                "this computer, with Claude Code's transcript, and can't be brought back.")
        kept = kept_note(sum(
            1 for favorite in self.favorites.in_chat(info) if favorite.session_id == native))
        self._ask_then(f"Delete {said} from {info.title}? {what}{kept}"
                       f"{self._after_deleting(own, topic, every)}", "Delete Topic",
                       lambda: self._delete_topic_asked(info, own, topic, every), warning=True)

    def _delete_topic_asked(self, info: SessionInfo, own, topic: Topic,
                            every: Tuple[Topic, ...]) -> None:
        """``on_delete_topic``, once you've said Yes."""
        native = topic.native_id
        if self._open is None or self._open.key != info.key:
            return  # another chat opened while it was asked
        now = self._topics_own(self._open)
        if now is None or now.cli_session_id != own.cli_session_id \
                or now.native_ids() != own.native_ids() \
                or self._delete_topic_problem(self._open, now, topic):
            self._feedback("The chat changed while you were asked, so nothing was deleted. Try "
                           "again.")
            return
        self._delete_topic(self._open, topic, every[-2] if native == own.cli_session_id else None,
                           every)

    def _after_deleting(self, own, topic: Topic, every: Tuple[Topic, ...]) -> str:
        """Where your next message goes once ``topic`` is deleted, for the
        question, when that changes; "" when it doesn't."""
        aim, current = self._aim, topic.native_id == own.cli_session_id
        if not (current and aim is None or aim is not None and aim.native_id == topic.native_id):
            return ""
        next_one = every[-2] if current else every[-1]
        name = spoken_name(next_one.number, self._topic_name(next_one))
        if platform_paths.transcript_path(next_one.cwd or own.cwd, next_one.native_id) is None:
            return (f" Claude Code no longer has {name}, the last one left, so you can then read "
                    "this chat, and write in it once you start a new topic.")
        return end_sentence(
            f" What you've written then goes to {name}" if self.reply_text.GetValue().strip()
            else f" Your next message in this chat then goes to {name}")

    def _delete_topic(self, info: SessionInfo, topic: Topic, after: Optional[Topic],
                      every: Tuple[Topic, ...]) -> None:
        """``after``: the topic that's current once the current one goes."""
        native, current = topic.native_id, info.cli_session_id
        # Out of the chat first: if that can't be saved, nothing is lost.
        if not self._store_write(self.store.delete_topic, current, native):
            return
        aim = self._aim
        if after is not None:
            self._clear_suggestions(native)
            self._change_topic(info, native, after.native_id)
            self._chat_tasks, self._task_statuses = [], None
            self._reset_subagents()
        else:
            left = self.store.get(current).to_info().topics
            # The listed one too: a read-only chat being written in is a copy of it.
            for each in (self._open, self._current_info(info.key)):
                if each is not None:
                    each.topics = left
        # Nothing reads it any more: Windows won't delete a file that's open.
        self._reader = None
        self._open_generation += 1
        failed = self._delete_topic_files(info, topic)
        for table in (self._drafts, self._attachments, self._queued, self._pending,
                      self._denials, self._windows, self._compaction_tokens,
                      self._compaction_notices, self._said_problems, self._context_usage):
            table.pop(native, None)
        self._aside_histories.pop(("claude", native), None)
        # What you wrote for it goes to the current topic now, so be on that one.
        written_for = aim is not None and aim.native_id == native
        self._remove_topic_rows(native, every, self._open.cli_session_id if written_for else "")
        if aim is not None and aim.new:
            self._set_aim(dataclasses.replace(aim, number=topics.next_number(
                self.store.get(self._open.cli_session_id))))
        elif aim is not None and aim.native_id in (native, self._open.cli_session_id):
            self._set_aim(None)
        self._refresh_chat()
        self._show_attachments()
        self._update_send_state()
        self._update_heading()
        self._update_status_context()
        self.refresh_sessions()
        if failed:
            problem = (f"Topic {topic.number} is gone from {info.title}, but its files couldn't "
                       f"all be deleted: {failed}")
            self._when_answered(lambda: wx.MessageBox(problem, "Delete Topic",
                                                      wx.OK | wx.ICON_WARNING, self))
        self._feedback(f"Deleted topic {topic.number}.")

    def _delete_topic_files(self, info: SessionInfo, topic: Topic) -> str:
        """Its transcript, and The Chat Place's copy of it; why, if either is
        still there."""
        from ..history_keeper import keeper
        from ..providers.claude import kept_identity
        from . import main_frame
        failed = ""
        try:
            main_frame._delete_transcript(platform_paths.transcript_path(
                topic.cwd or info.cwd, topic.native_id))
        except OSError as exc:
            failed = str(exc)
        try:
            keeper().forget(kept_identity(dataclasses.replace(
                info, cli_session_id=topic.native_id)))
        except (OSError, ValueError):
            pass  # being read just now; it's never listed again
        return failed

    def _remove_topic_rows(self, native: str, every: Tuple[Topic, ...], land: str = "") -> None:
        """A deleted topic's rows leave the list, and you're on the row of the
        topic after it, or of the one before if it was the last; or of ``land``."""
        places = [t.native_id for t in every]
        gone = places.index(native)
        next_to = land or (places[gone + 1:] or places[gone - 1:gone])[0]
        left = [m for m in self._chat_messages if m.topic != native]
        if not self._open.topics:  # one left, without a name: no rows of its own
            left = [m for m in left if m.kind != TOPIC]
        landing = next((m for m in left if m.topic == next_to), None)
        self._chat_messages = left
        self._rebuild_chat_list(land_on=landing)

    def _add_topic_items(self, menu: wx.Menu) -> None:
        """What a topic's own row offers, first in its menu."""
        for text, command, act in (
                ("Reply in This &Topic", "reply_in_topic", self.on_reply_in_topic),
                ("Rena&me Topic...", "rename_topic", self.on_rename_topic),
                ("E&xport Topic...", "export_topic", self.on_export_topic)):
            item = menu.Append(wx.ID_ANY, self._keyed(text, command))
            menu.Bind(wx.EVT_MENU, lambda e, act=act: act(), item)
        item = menu.Append(wx.ID_ANY, "&Delete Topic...\tShift+Delete")
        menu.Bind(wx.EVT_MENU, lambda e: self.on_delete_topic(), item)
        menu.AppendSeparator()

    # -- Usage and Context ---------------------------------------------------------------

    def _usage_topic(self, info: SessionInfo, transcript):
        """The topic Usage and Context is about in a chat with several, or with
        a new one waiting for its first message: the one you're in, from the
        messages, or the one your message goes to. As (number, name, the topic
        as a session of its own, its transcript); None for any other chat."""
        own = self._topics_own(info)
        if own is None or not (own.topics or info.key in self._aims):
            return None
        every = topics.every(own)
        is_open = self._open is not None and self._open.key == info.key
        aim = self._aim if is_open else None
        if is_open and wx.Window.FindFocus() is self.chat_list:
            native, aim = self._native_here(own), None
        elif aim is not None:
            native = aim.native_id
        else:
            native = own.cli_session_id
        if aim is not None and aim.new:
            return aim.number, aim.title, None, None
        topic = next(t for t in every if t.native_id == native)
        read = transcript if transcript is not None else self._transcript_of(info)
        # With only one topic so far, its messages name none.
        messages = [m for m in read.messages if m.topic in (native, "")] if read is not None else []
        if native != own.cli_session_id or read is None:
            # The chat's transcript has the current topic's figures.
            part = getattr(self._reader, "part", None) if is_open else None
            read = part(native) if part is not None else None
        return (topic.number, topics.name_of(topic, messages),
                dataclasses.replace(info, cli_session_id=native), read)

    def _topic_usage_lines(self, info: SessionInfo, found) -> List[str]:
        """The lines about its context that open Usage and Context, saying
        which topic they're about (#780)."""
        number, name, part, transcript = found
        title = f"{info.title}, topic {number}" + (f", {name}" if name else "")
        if part is None:
            first = [f"{title}: nothing has been sent in this topic yet, so its context is empty."]
        elif transcript is None:
            first = [f"{title}: its messages are still being read. Open this again in a moment."
                     if self._open is not None and self._reader is None else
                     f"{title}: {usage.context_text(0, 0)}"]
        else:
            first = [f"{title}: {usage.context_text(*self._context(part, transcript))}"]
            first += (self._context_breakdown(part)
                      + self._cache_line(part, transcript, "this topic"))
        count = len(topics.every(self._topics_own(info)))
        goes_to = self._reply_topic() if (self._open is not None
                                          and self._open.key == info.key) else None
        which = f" Your next message goes to topic {goes_to[0]}." if goes_to is not None else ""
        about = (f"This chat has {count} topics, each with a context of its own. Claude is sent "
                 f"only the topic your message goes to.{which}" if count > 1 else
                 f"The chat's other topic has a context of its own, which isn't sent.{which}"
                 if part is None else
                 f"A new topic is waiting for its first message. It has a context of its own.{which}")
        return [first[0], about, *first[1:]]

    # -- its sounds ----------------------------------------------------------------------

    #: Where each key that moves by a row, or to an end, goes from ``row`` of ``count``.
    _GOES_TO = {
        **dict.fromkeys((wx.WXK_UP, wx.WXK_NUMPAD_UP), lambda row, count: row - 1),
        **dict.fromkeys((wx.WXK_DOWN, wx.WXK_NUMPAD_DOWN), lambda row, count: row + 1),
        **dict.fromkeys((wx.WXK_HOME, wx.WXK_NUMPAD_HOME), lambda row, count: 0),
        **dict.fromkeys((wx.WXK_END, wx.WXK_NUMPAD_END), lambda row, count: count - 1)}
    #: On a Mac, Home and End only scroll a list.
    _SCROLLS_ON_A_MAC = (wx.WXK_HOME, wx.WXK_NUMPAD_HOME, wx.WXK_END, wx.WXK_NUMPAD_END)

    def _topic_cue(self, key: int, row: int) -> None:
        """This key moves you from ``row`` of the messages: the sound for where
        it lands among the chat's topics, if it has several. Another topic's
        title is a new topic, the title of the one you're in its top, and a
        topic's last message its bottom."""
        if (self._open is None or len(self._open.topics) < 2
                or wx.Platform == "__WXMAC__" and key in self._SCROLLS_ON_A_MAC):
            return
        rows = [self._chat_shown[each] for each in self._chat_row_keys]
        to = self._GOES_TO[key](row, len(rows))
        if not (0 <= row < len(rows) and 0 <= to < len(rows)) or to == row:
            return
        before, after = rows[row], rows[to + 1] if to + 1 < len(rows) else None
        if rows[to].kind == TOPIC:
            # What's queued, after the last message, is for the current topic.
            here = before.topic or self._open.cli_session_id
            self._sound(sound_events.TOPIC_TOP if rows[to].topic == here
                        else sound_events.TOPIC_NEW)
        elif rows[to].kind not in TAIL_KINDS and (
                after is None or after.kind == TOPIC or after.kind in TAIL_KINDS):
            self._sound(sound_events.TOPIC_BOTTOM)

    # -- moving between them -------------------------------------------------------

    def _topic_rows(self) -> List[Tuple[int, ChatMessage]]:
        """Each topic's row in the messages list, or [] once it's said why
        there are none."""
        if self._open is None or self._express_open:
            self._feedback("No session loaded.")
            return []
        if not self._chat_loaded:
            self._feedback("The messages are still loading.")
            return []
        shown = [self._chat_shown[key] for key in self._chat_row_keys]
        rows = [(row, message) for row, message in enumerate(shown) if message.kind == TOPIC]
        if not rows:
            self._feedback("This chat has only one topic.")
        return rows

    def on_next_topic(self):
        """Chat, Topics, Next Topic (F8)."""
        rows = self._topic_rows()
        if not rows:
            return
        here = self._chat_row()
        after = next((row for row, _message in rows if row > here), None)
        if after is None:
            self._feedback("No next topic.")
            return
        self._go_to_row(self._chat_row_keys[after])

    def on_previous_topic(self):
        """Chat, Topics, Previous Topic (Shift+F8): the start of the one
        you're in, then the one before, as a heading key goes."""
        rows = self._topic_rows()
        if not rows:
            return
        here = self._chat_row()
        before = next((row for row, _message in reversed(rows) if row < here), None)
        if before is None:
            self._feedback("No previous topic.")
            return
        self._go_to_row(self._chat_row_keys[before])

    def _go_to_row(self, key) -> None:
        """You've gone to a topic's title, so Tab is for that topic."""
        self._aimed_on = None
        self.chat_rows.focus_on(key)

    def _topic_here(self, rows) -> int:
        """Which of ``rows`` you're in; the current topic if you're on none."""
        here = self._chat_row()
        return max((index for index, (row, _m) in enumerate(rows) if row <= here),
                   default=len(rows) - 1)

    def on_go_to_topic(self):
        """Chat, Topics, Go to Topic: choose one from a list."""
        rows = self._topic_rows()
        if not rows:
            return
        returning_to = wx.Window.FindFocus()
        dialog = single_choice_dialog(self, "Topics:", "Go to Topic",
                                      [self._message_rows.short_line(m) for _row, m in rows],
                                      selection=self._topic_here(rows))
        try:
            chosen = dialog.GetSelection() if dialog.ShowModal() == wx.ID_OK else None
        finally:
            dialog.Destroy()
        if chosen is None or chosen == wx.NOT_FOUND:
            if returning_to:
                returning_to.SetFocus()
            return
        # By key: the chat may have been read again while the list was open.
        key = rows[chosen][1].key
        if key in self._chat_row_keys:
            self._go_to_row(key)

    def on_export_topic(self):
        """Chat, Topics, Export Topic: the one you're in, as Export Session
        saves a whole chat."""
        rows = self._topic_rows()
        if not rows:
            return
        index = self._topic_here(rows)
        native_id = rows[index][1].topic
        messages = [m for m in self._visible_messages() if m.topic == native_id]
        if all(m.kind == TOPIC for m in messages):  # only its own row
            self._feedback("This topic has no messages to export.")
            return
        self.on_export((f"{self._open.title}, {rows[index][1].speaker.lower()}", messages))

    def on_rename_topic(self):
        """Chat, Topics, Rename Topic: the one you're in."""
        rows = self._topic_rows()
        if not rows:
            return
        index = self._topic_here(rows)
        native_id, info = rows[index][1].topic, self._open
        topic = next((t for t in info.topics if t.native_id == native_id), None)
        if topic is None:
            return
        messages = [m for m in self._chat_messages if m.topic == native_id]
        returning_to = wx.Window.FindFocus()
        renamed: List[str] = []
        problems: List[str] = []

        def rename(text: str) -> None:
            # Written while the dialog is up, so the row you come back to is
            # read once, with its new name (as #920).
            title = topics.given_title(text, topic.number)
            problem = self._rename_topic(info, native_id, title)
            (problems if problem else renamed).append(problem or title)
        try:
            self._ask_text(
                "Rename Topic",
                # The label last, on its own line: it's what the box is named from.
                f"Leave it empty to use its first message.\nNew name for topic {topic.number}:",
                topics.name_of(topic, messages), on_ok=rename,
                max_length=topics.MAX_TOPIC_TITLE)
        finally:
            if returning_to:
                returning_to.SetFocus()
        if problems:
            self._say(problems[0])
        if not renamed:
            return
        title = renamed[0]
        self._feedback(f"Topic {topic.number} is now {title}." if title else
                       f"Topic {topic.number} goes by its first message.")

    def _rename_topic(self, info, native_id: str, title: str) -> str:
        """Keep a topic's name and write its row. "", or why it couldn't be
        kept, to be said once the box has closed."""
        is_open = self._open is not None and self._open.key == info.key
        # As it is now: its current topic can change while the box is up.
        current = self._open.cli_session_id if is_open else info.cli_session_id
        named: List[bool] = []
        problem = self._store_problem(lambda: named.append(
            self.store.name_topic(current, native_id, title)))
        if problem or not named[0]:
            return problem or "That topic is no longer in the chat, so it wasn't renamed."
        own = self.store.get(current)
        if own is None or not is_open:
            return ""
        self._open.topics = own.to_info().topics
        key = topics.KEY_PREFIX + native_id
        topic = next((t for t in self._open.topics if t.native_id == native_id), None)
        if topic is None:  # the only one left, and nameless again: no row of its own
            self._chat_messages = [m for m in self._chat_messages if m.kind != TOPIC]
        else:
            row = topics.divider(topic, [m for m in self._chat_messages if m.topic == native_id])
            self._chat_messages = [
                dataclasses.replace(row, turn=message.turn) if message.key == key else message
                for message in self._chat_messages]
        self._rebuild_chat_list()
        aim = self._aim
        if aim is not None and aim.native_id == native_id:
            self._aims[info.key] = dataclasses.replace(aim, title=self._topic_name(topic))
        self._update_heading()
        self._reread_topics()
        return ""
