"""Chat, Topics (#780): the window's side of ``topics.py``.

A new topic gives the loaded chat a new native session: the next message
starts it, through the same path as a chat whose first message never got going
(``_send_now``). The messages list then shows every topic, each under a row of
its own, and the chat keeps its row, name, groups and settings.
"""
from __future__ import annotations

import dataclasses
from typing import List, Optional, Tuple

import wx

from .. import topics
from ..claude_cli import new_session_id
from ..list_model import Landing
from ..sessions import IDLE, KEPT, OWN, WORKING
from ..transcript import TOPIC, ChatMessage
from .dialogs import single_choice_dialog


class TopicChats:
    """Mixed into MainFrame."""

    #: The row to put the list on once a new topic's divider is in it.
    _topic_landing: Optional[str] = None

    # -- New Topic ---------------------------------------------------------------

    def _new_topic_problem(self, info) -> str:
        """Why the loaded chat can't start a topic now, or ""."""
        if info is None:
            return "Load a chat first, then start a new topic in it."
        # One whose original Claude Code has cleaned up is read-only, but a new
        # topic never needs it, so the chat goes on.
        if info.provider != "claude" or not (
                info.is_own or (info.source == KEPT and info.kept_from == OWN)):
            return "Topics are only for Claude chats started in The Chat Place."
        session_id = info.cli_session_id
        own = self.store.get(session_id)
        if own is None:
            return f"Couldn't start a topic in {info.title} just now. Try again in a moment."
        conversation = self.agents.containing("claude", session_id)
        if conversation is not None:
            return (f"{info.title} is in the agent conversation {conversation.title}, so it "
                    "can't start a new topic.")
        runner = self._runners.get(session_id)
        if runner is not None and not self._online_only(runner):
            return self._running_refusal(
                session_id, "Claude is still working in this chat. Let it finish, or stop it, "
                            "then start a new topic.")
        if session_id in self._rewinding_files:
            return "Still putting the files back. Try again in a moment."
        if runner is None and info.state == WORKING:
            return f"{info.title} is working outside The Chat Place. Let it finish first."
        if not self._session_exists(own):
            return ("This topic has no messages yet." if own.topics else
                    "This chat has no messages yet.") + " Send one before you start a new topic."
        return ""

    def on_new_topic(self):
        """Chat, Topics, New Topic (Ctrl+Shift+M)."""
        info = self._open
        problem = self._new_topic_problem(info)
        if problem:
            self._feedback(problem)
            return
        self._start_topic(info)

    def _start_topic(self, info) -> None:
        old_id, new_id = info.cli_session_id, new_session_id()
        self._clear_suggestions(old_id)  # it was about the topic before
        if not self._store_write(self.store.start_topic, old_id, new_id):
            return
        # One only online for Remote Control goes offline: its process has the
        # old topic open. It ends by itself, and nothing waits for it, as what
        # you send next is the new topic's, under an id that process never had.
        self._take_offline(old_id)
        # What you've typed and attached is for the message you send next.
        for table in (self._drafts, self._attachments, self._windows):
            if old_id in table:
                table[new_id] = table.pop(old_id)
        if old_id in self._api_confirmed:  # asked once a run for the chat (#658)
            self._api_confirmed.add(new_id)
        for table in (self._denials, self._said_problems, self._compaction_tokens,
                      self._compaction_notices, self._api_cost_said):
            table.pop(old_id, None)
        self._aside_histories.pop(("claude", old_id), None)
        self._rename_spend(old_id, new_id, new_topic=True)
        own = self.store.get(new_id)
        fresh = own.to_info()
        self._open = dataclasses.replace(
            info, source=OWN, kept_from="", kept_transcript=None,
            cli_session_id=new_id, topics=fresh.topics, state=IDLE, detail="",
            desktop_session_id="", last_activity_ms=fresh.last_activity_ms,
            remote=self._remote_shown(own))
        self._snapshot.sessions = [self._open if s.key == info.key else s
                                   for s in self._snapshot.sessions]
        self._topic_landing = topics.KEY_PREFIX + new_id
        self._chat_tasks, self._task_statuses = [], None
        self._reset_subagents()
        self._reread_topics()
        if info.source == KEPT:  # its note goes, and the reply box is back
            self.desktop_reply.Hide()
            self.own_reply.Show()
            self.session_view.Layout()
        self._update_heading()
        self._update_messages_label()
        self._show_attachments()
        self._update_send_state()
        self.refresh_sessions()
        self._reply_box_instead()
        self._feedback("New topic. Earlier messages stay here for you and aren't sent to Claude.")

    def _reread_topics(self) -> None:
        """Read the loaded chat again with its topics as they are now. Its rows
        stay as they are until it's read, so you keep your place."""
        self._reader = None
        self._open_generation += 1
        self._refresh_chat()

    def _land_on_new_topic(self) -> None:
        """The new topic's row is in the list: be on it when you next come to
        the messages. Never moved while you're in them."""
        key = self._topic_landing
        if key is None or key not in self._chat_row_keys:
            return
        self._topic_landing = None
        if not self.chat_rows.has_focus():
            self.chat_rows.update(self.chat_rows.rows, Landing.on(key))

    def _topics_changed_since(self, snap) -> bool:
        """``snap`` was read before a new topic started: it has the chat by the
        topic before, and taking it would send your next message there."""
        current = {own.list_key: own.cli_session_id for own in self.store.all() if own.topics}
        return any(current.get(info.key, info.cli_session_id) != info.cli_session_id
                   for info in snap.sessions)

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
        self.chat_rows.focus_on(self._chat_row_keys[after])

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
        self.chat_rows.focus_on(self._chat_row_keys[before])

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
            self.chat_rows.focus_on(key)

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
        self.on_export((f"{self._open.title}, topic {index + 1}", messages))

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
            title = topics.clean_title(text)
            problem = self._rename_topic(info, native_id, title)
            (problems if problem else renamed).append(problem or title)
        try:
            self._ask_text(
                "Rename Topic",
                # The label last, on its own line: it's what the box is named from.
                f"Leave it empty to use its first message.\nNew name for topic {index + 1}:",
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
        self._feedback(f"Topic {index + 1} is now {title}." if title else
                       f"Topic {index + 1} goes by its first message.")

    def _rename_topic(self, info, native_id: str, title: str) -> str:
        """Keep a topic's name and write its row. "", or why it couldn't be
        kept, to be said once the box has closed."""
        problem = self._store_problem(self.store.name_topic, info.cli_session_id, native_id, title)
        if problem:
            return problem
        own = self.store.get(info.cli_session_id)
        if own is None or self._open is None or self._open.key != info.key:
            return ""
        self._open.topics = own.to_info().topics
        numbered = {t.native_id: (n, t) for n, t in enumerate(self._open.topics, start=1)}
        number, topic = numbered[native_id]
        key = topics.KEY_PREFIX + native_id
        self._chat_messages = [
            dataclasses.replace(
                topics.divider(number, topic, [m for m in self._chat_messages
                                               if m.topic == native_id]), turn=message.turn)
            if message.key == key else message for message in self._chat_messages]
        self._rebuild_chat_list()
        self._reread_topics()
        return ""
