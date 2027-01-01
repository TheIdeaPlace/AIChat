"""Agent conversations (#248, phase 2): the window's side of agents.py.

A conversation is one row in the session list. Loaded, its messages list is
every member's messages in order (providers/agents.py), and what you type
goes to the member whose turn it is, or to the one you address ("@Codex ...").
When a member answers a message the conversation sent it, its reply is handed
to the other member: after you approve it (Ctrl+Shift+E, the default), or by
itself in automatic mode, up to the turn limit.

Every message goes through each member's own send path, as if you'd typed it
in that chat, so nothing here can answer a question or approve a tool: those
still come to you through Answer (Ctrl+Shift+A). Sends, replies and stops
reach this module from the Claude turn handler and the update handler of the
providers with a runtime, Codex and Copilot (main_frame.py, codex_chats.py),
which keep everything else they do. Names with "codex" in them here date
from before Copilot could be a member (#369), and cover both.
"""
import time

import wx

from .. import agents, announce, sound_events
from ..agents import AGENTS, MODE_APPROVE, MODE_AUTO, AgentConversation, Member, Pending
from ..claude_cli import (EFFORT_LABELS, describe_elapsed, is_pinned_model, model_label,
                          model_spoken, new_session_id)
from ..provider_storage import why as save_problem
from ..own_store import OwnSession
from ..sessions import NEEDS_YOU, RUNTIME_PROVIDERS, WORKING, end_sentence
from ..ui_text import CODEX_DEFAULT, codex_effort_label, key_name, your_key
from . import muse_workers
from .codex_chats import muse_working
from .dialogs import AgentConversationDialog, HandOffsDialog, RelayDialog, ask_yes_no


#: The first of Codex's account usage lines (codex_usage.usage_lines).
CODEX_ACCOUNT_LINE = "Codex account usage is shared"
#: Copilot's first account-wide usage line (copilot.usage_lines).
COPILOT_ACCOUNT_LINE = "Copilot account usage is shared"
#: For each runtime provider, the first of its usage lines that are about
#: the account, not the chat (listed once in a conversation's usage, not
#: under each member), and how they're labelled there.
#: Muse Code's plan lines (muse_usage.plan_lines) each name Muse Code already.
MUSE_ACCOUNT_LINE = "Muse Code "
ACCOUNT_LINES = {"codex": (CODEX_ACCOUNT_LINE, "Codex account: "),
                 "copilot": (COPILOT_ACCOUNT_LINE, "Copilot account: "),
                 "muse": (MUSE_ACCOUNT_LINE, "")}


class AgentChats:
    # -- finding things -----------------------------------------------------------------

    def _agent_conversation(self, info=None):
        info = self._open if info is None else info
        if info is None or info.provider != AGENTS:
            return None
        return self.agents.by_key(info.key)

    def _agent_member_info(self, member):
        record = self.store.get(member.native_id, provider=member.provider)
        return record.to_info() if record is not None else None

    def _agent_membership(self, info):
        if info is not None:
            conversation = self.agents.containing(*info.identity)
            if conversation is not None:
                return conversation, next(m for m in conversation.members if m.identity == info.identity)
        return None

    def _agent_own_chat_sentence(self, info):
        membership = self._agent_membership(info)
        if membership is None:
            return ""
        conversation, member = membership
        return f"{member.name}'s own chat, in {conversation.title}."

    #: The providers whose chats have a model to change here, and those with
    #: an effort too: a Copilot chat's effort is Copilot's own setting (#885).
    _AGENT_MODEL_PROVIDERS = ("claude", "codex", "codex-api", "copilot")
    _AGENT_EFFORT_PROVIDERS = ("claude", "codex", "codex-api")

    def _agent_model(self, member):
        """A member's model as Change Model and Properties say it (#885):
        "the default model", "Codex's default" or "Copilot's own" for one
        that hasn't been chosen. "not known" only when the app can't say: the
        chat is gone, or Copilot hasn't reported on it yet. A Codex model is
        the one chosen, as Properties shows it, never the one last used."""
        record = self.store.get(member.native_id, provider=member.provider)
        if record is None:
            return "not known"
        if member.provider == "claude":
            # As Change Model says it (MainFrame._model_said): a pinned
            # version by its name.
            return (model_spoken(record.model) if is_pinned_model(record.model)
                    else model_label(record.model))
        if member.provider == "copilot":
            state = self._codex_states.get(member.key)
            if state is None:
                return "not known"
            now = getattr(state, "model", "")
            return dict(getattr(state, "models", ()) or ()).get(now, now or "Copilot's own")
        return record.provider_options.get("model") or CODEX_DEFAULT

    def _agent_effort(self, member):
        """A member's effort as its Change Effort list names it, in lower
        case for the middle of a sentence ("extra high"), and whether one is
        chosen; None for a chat that's gone."""
        record = self.store.get(member.native_id, provider=member.provider)
        if record is None:
            return None
        if member.provider == "claude":
            return EFFORT_LABELS.get(record.effort, record.effort).lower(), bool(record.effort)
        value = record.provider_options.get("effort") or ""
        return codex_effort_label(value).lower(), bool(value)

    def _agent_setting(self, member, what, properties=False):
        """What the which-agent question says after "now" (#885): the model
        and then the effort for Change Model ("the default model, extra
        high"), the effort alone for Change Effort. ``properties``: the same
        for the conversation's Properties, which names the effort ("Opus 5.5,
        effort high"). A Copilot member has a model only."""
        model = self._agent_model(member)
        if member.provider not in self._AGENT_EFFORT_PROVIDERS:
            return model
        said = self._agent_effort(member)
        if said is None:
            return "not known"
        effort, chosen = said
        codex = member.provider != "claude"
        if what == "effort":
            return effort if chosen else CODEX_DEFAULT if codex else "the default effort"
        if not chosen:
            return f"{model}, {CODEX_DEFAULT + ' effort' if codex else 'the default effort'}"
        return f"{model}, effort {effort}" if properties else f"{model}, {effort}"

    def _agent_setting_target(self, info, what):
        """Keep the chosen member fixed even if a hand-off arrives in a dialog (#885)."""
        if info is None:
            self._feedback("No session selected.")
            return None
        conversation = self._agent_conversation(info)
        if conversation is None:
            return info
        members = [m for m in conversation.members
                   if m.provider in (self._AGENT_MODEL_PROVIDERS if what == "model"
                                     else self._AGENT_EFFORT_PROVIDERS)]
        if not members:
            article = "an" if what == "effort" else "a"
            self._feedback(f"No agent in {conversation.title} has {article} {what} setting.")
            return None
        if len(members) == 1:
            member = members[0]
        else:
            choices = []
            for member in members:
                chat = self._agent_member_info(member)
                title = chat.title if chat is not None else "its chat is gone"
                choices.append(f"{member.name}: {title}, now {self._agent_setting(member, what)}")
            # Where the keyboard was. Windows puts the focus back as the
            # question closes; GTK and macOS do it a moment later, and the
            # Codex and Copilot lists that follow open only if the focus is
            # where it was when they were asked for (_codex_mark), so it is
            # put back here, as Ask Aside does (#885 review).
            focus = wx.Window.FindFocus()
            index = self._choose(f"Change {what.title()}: {conversation.title}",
                                 f"{what.title()} for which agent?", choices)
            if focus and wx.Window.FindFocus() is not focus:
                focus.SetFocus()
            if index is None:
                return None
            member = members[index]
        target = self._agent_member_info(member)
        if target is None:
            self._feedback("That chat is gone.")
        return target

    def _agent_quiet(self, provider, native_id) -> bool:
        """A member's turn that the conversation started: the conversation
        announces its reply, by the conversation's name, not the member chat."""
        identity = (provider, native_id)
        return identity in self._agent_awaiting or identity in self._agent_answered_early

    # -- sounds ---------------------------------------------------------------------------

    def _agent_sound_key(self, provider, native_id) -> str:
        """A member chat's key for sounds, so Other sounds play for applies to it."""
        return (self._own_key(native_id) if provider == "claude"
                else f"{provider}:{native_id}")

    def _agent_owe_reply_sound(self, provider, native_id) -> bool:
        """A member's turn that the conversation started ended with a reply. Whether that's
        Reply finished (the conversation waits for you) or Agent reply handed on (it goes on
        by itself) is the conversation's to say, so the member chat holds its sound back
        (#248). True when it does."""
        if not self._agent_quiet(provider, native_id):
            return False
        self._agent_sound_owed.add((provider, native_id))
        return True

    def _agent_pay_reply_sound(self, provider, native_id):
        """After the conversation has had the turn's end: a held-back sound it didn't play,
        because it had nothing to decide, plays as the member chat's reply."""
        self._agent_reply_sound((provider, native_id))

    def _agent_queued_is_ours(self, provider, native_id, texts) -> bool:
        """Whether the text queued for a member, going in now, holds a message
        the conversation sent it, as opposed to only text you queued in the
        member chat yourself."""
        joined = "\n\n".join(t for t in texts if isinstance(t, str))
        # Claude's queue holds the text stripped (attachments.build).
        return any(sent.strip() and sent.strip() in joined
                   for sent in self._agent_sent_texts.get((provider, native_id), ()))

    def _agent_reply_sound(self, identity, handed_on=False):
        if identity not in self._agent_sound_owed:
            return  # the member chat played its own (failed, refused, stopped...)
        self._agent_sound_owed.discard(identity)
        key = self._agent_sound_key(*identity)
        if handed_on:
            self._sound(sound_events.HANDED_ON, key)
        else:
            self._sound_turn_end(key)

    def _agent_rename_member(self, provider, old_id, new_id):
        """Claude chose another id for a new member chat on its first turn:
        the conversation follows it."""
        conversation = self.agents.containing(provider, old_id)
        if conversation is not None:
            index = conversation.member_index(provider, old_id)
            conversation.members[index].native_id = new_id
            self._agent_save(conversation)
        for table in (self._agent_awaiting, self._agent_last_reply, self._agent_last_sent,
                      self._agent_sent_texts):
            if (provider, old_id) in table:
                table[(provider, new_id)] = table.pop((provider, old_id))
        for found in (self._agent_asked, self._agent_unconfirmed, self._agent_refused,
                      self._agent_planning, self._agent_plan_held, self._agent_sound_owed):
            if (provider, old_id) in found:
                found.discard((provider, old_id))
                found.add((provider, new_id))

    def _agent_muse_state(self, member) -> str:
        """A Muse Code member's "waiting" (a request for you), "working",
        "unknown" (its last check failed, so its turn may still be running)
        or "idle" (#701). Muse Code's state is its monitor's, not the runtime
        state Codex's and Copilot's come from. Unknown isn't working: a Muse
        Code that stopped answering mustn't hold a conversation up, but Stop
        still reaches it, as the window's own Stop does."""
        native_id = member.native_id
        if any(key[0] == native_id for key in getattr(self, "_muse_approvals", {})):
            return "waiting"
        runtime = getattr(self, "_muse_runtime", {}).get(native_id, {})
        if (muse_working(runtime)
                or f"muse:{native_id}" in getattr(self, "_codex_send_pending", ())
                or f"muse:{native_id}" in self._agent_codex_waiting):
            return "working"
        if runtime.get("state") == "unknown":
            return "unknown"
        return "idle"

    def _agent_send_state(self, info) -> str:
        """The one-line status under the reply box for a conversation."""
        conversation = self._agent_conversation(info)
        if conversation is None:
            return "This agent conversation is gone."
        pending = conversation.pending
        if pending is not None and not pending.finished:
            frm = conversation.members[pending.from_index].name
            to = conversation.members[pending.to_index].name
            return f"{frm}'s reply is waiting to go to {to}. {key_name(your_key('Ctrl+Shift+E'))} hands it on."
        for member in conversation.members:
            state = (self._codex_states.get(member.key)
                     if member.provider in RUNTIME_PROVIDERS else None)
            if (member.provider == "claude" and self._pending.get(member.native_id)) or (
                    state is not None and state.requests) or (
                    member.provider == "muse" and self._agent_muse_state(member) == "waiting"):
                return (f"{member.name} is waiting for you. "
                        f"{key_name(your_key('Ctrl+Shift+A'))} answers.")
        working = []
        for member in conversation.members:
            if member.provider == "claude" and member.native_id in self._runners:
                working.append(member.name)
            elif member.provider == "muse":
                if self._agent_muse_state(member) == "working":
                    working.append(member.name)
            elif member.provider in RUNTIME_PROVIDERS:
                state = self._codex_states.get(member.key)
                if member.key in self._agent_codex_waiting or (
                        state is not None and (state.outcome == "inProgress"
                                               or state.state == WORKING)):
                    working.append(member.name)
        if working:
            return f"{agents.join_names(working)} {'is' if len(working) == 1 else 'are'} working."
        if pending is not None:
            # Finished: the last reply can still go on (a reviewer's DONE
            # comes with its findings).
            frm = conversation.members[pending.from_index].name
            to = conversation.members[pending.to_index].name
            reason = f"{conversation.stop_reason} " if conversation.stop_reason else ""
            return f"{reason}{key_name(your_key('Ctrl+Shift+E'))} hands {frm}'s last reply to {to}."
        if conversation.paused and conversation.stop_reason:
            return conversation.stop_reason
        return f"Ready. What you type goes to {conversation.members[conversation.next_index].name}."

    #: Members' chats, taken out of the list by the last read (``_agent_rows``).
    _agent_members_out = ()

    def _agent_rows(self, sessions):
        self._agent_members_out = ()
        if not self.agents.all():
            return list(sessions)
        inside = agents.member_identities(self.agents.all())
        self._agent_members_out = tuple(s for s in sessions if s.identity in inside)
        from ..sessions import sort_sessions
        waiting = {cid for cid, _index, _text in self._agent_codex_waiting_items()}
        rows = agents.rows(sessions, self.agents.all(),
                           waiting_keys={f"{AGENTS}:{cid}" for cid in waiting})
        return sort_sessions(rows, self.speech.session_order)

    def _agent_waiting_names(self):
        """Conversations with a message waiting for a Codex or Copilot member to be
        ready, for quitting and updating to name (they'd lose it)."""
        names = []
        for cid, index, _text in self._agent_codex_waiting_items():
            conversation = self.agents.get(cid)
            if conversation is not None:
                name = f"{conversation.members[index].name} in {conversation.title}"
                if name not in names:
                    names.append(name)
        return names

    def _agent_codex_waiting_items(self):
        for _key, items in self._agent_codex_waiting.items():
            yield from items

    def _agent_save(self, conversation: AgentConversation, touch: bool = False) -> bool:
        """``touch``: something happened (a send, a reply, a hand-off), so it
        moves up a newest-first list; opening or renaming it doesn't."""
        if touch:
            conversation.last_activity_ms = agents.now_ms()
        try:
            self.agents.put(conversation)
            return True
        except Exception as exc:  # noqa: BLE001
            self._feedback(f"Couldn't save the agent conversation: {save_problem(exc)}")
            return False

    def _agent_note(self, conversation, text):
        conversation.add_note(text)

    def _agent_is_open(self, conversation) -> bool:
        return self._open is not None and self._open.key == conversation.key

    def _agent_after_change(self, conversation, touch: bool = True):
        """Save, then bring the list and (if loaded) the messages up to date."""
        self._agent_save(conversation, touch=touch)
        if self._agent_is_open(conversation):
            self._refresh_chat()
            self._update_send_state()
        self.refresh_sessions()

    # -- starting one -------------------------------------------------------------------

    def on_new_agent_conversation(self):
        """File, New Agent Conversation (Ctrl+Shift+G)."""
        if self.agents.load_error and self.agents._save_blocked:
            wx.MessageBox(self.agents.load_error, "New Agent Conversation",
                          wx.OK | wx.ICON_WARNING, self)
            return
        taken = agents.member_identities(self.agents.all())
        existing = []
        for record in sorted(self.store.all(provider=None),
                             key=lambda r: -(r.last_activity_ms or r.created_ms)):
            info = record.to_info()
            if record.identity in taken or record.provider not in agents.MEMBER_PROVIDERS:
                continue
            if not self._can_edit(info):
                continue
            if getattr(record, "billing", "subscription") == "api":
                # Agent conversations stay on the subscription for now: an
                # automatic exchange would spend API credits without you
                # sending each message (#658).
                continue
            existing.append(info)
        new_kinds = [kind for kind in agents.MEMBER_PROVIDERS if self._agent_can_start(kind)]
        if len(existing) + 2 * len(new_kinds) < 2 or (not new_kinds and len(existing) < 2):
            wx.MessageBox("An agent conversation needs two of The Chat Place's own chats, and "
                          "there aren't two free to use. Start one with File, New Session, or "
                          "make sure Claude Code, Codex or GitHub Copilot CLI is installed.",
                          "New Agent Conversation", wx.OK | wx.ICON_INFORMATION, self)
            return
        folders = []
        for info in [s for s in self._snapshot.sessions if s.cwd] + existing:
            if info.cwd and info.cwd not in folders:
                folders.append(info.cwd)
        dialog = AgentConversationDialog(
            self, existing, new_kinds, folders=folders[:20],
            auto_allowed=self.speech.agent_auto_mode, feedback=self._feedback)
        try:
            if dialog.ShowModal() != wx.ID_OK or dialog.result is None:
                return
            plan = dialog.result
        finally:
            dialog.Destroy()
        if plan.mode == MODE_AUTO:
            members = [Member(c.provider, c.info.cli_session_id if c.info else "", "")
                       for c in plan.members]

            def approve():
                plan.mode = MODE_APPROVE
                self._feedback("Starting it with you approving each hand-off.")
                self._agent_create(plan)
            self._agent_check_usage(members, lambda: self._agent_create(plan), declined=approve)
        else:
            self._agent_create(plan)

    def _agent_can_start(self, provider) -> bool:
        if provider in RUNTIME_PROVIDERS:
            return self.sessions.can_create(provider)
        from .. import platform_paths
        return provider == "claude" and bool(platform_paths.find_claude().path)

    def _agent_create(self, plan):
        """Make any new member chats, then the conversation, then send the
        opening message. A Codex or Copilot chat is made on a worker, as New
        Session makes one; nothing is saved until every member exists."""
        members, records = [], []
        pending_codex = []
        names = agents.member_names([Member(c.provider, str(slot), "")
                                     for slot, c in enumerate(plan.members)])
        for slot, choice in enumerate(plan.members):
            if choice.info is not None:
                members.append(Member(choice.info.provider, choice.info.cli_session_id, "",
                                      choice.role))
                continue
            title = f"{plan.title}: {names[slot]}"
            if choice.provider == "claude":
                record = OwnSession(cli_session_id=new_session_id(), title=title,
                                    cwd=plan.folder, permission_mode=choice.permission,
                                    disabled_mcp=list(self.speech.mcp_off_for_new_chats),
                                    started=False)
                records.append(record)
                members.append(Member("claude", record.cli_session_id, "", choice.role))
            else:
                members.append(None)
                pending_codex.append((slot, title, choice))

        def finish():
            for record in records:
                if not self._store_write(self.store.add, record):
                    return
            for member, name in zip(members, agents.member_names(members)):
                member.name = name
            try:
                conversation = agents.new_conversation(plan.title, members, plan.mode,
                                                       plan.turn_limit)
                conversation.next_index = plan.first
                self.agents.add(conversation)
            except Exception as exc:  # noqa: BLE001
                self._feedback(f"Couldn't start the agent conversation: {exc}")
                return
            self.refresh_sessions()
            self._agent_open(conversation)
            if plan.message.strip():
                self._agent_send(conversation.conversation_id, plan.message, [plan.first]
                                 if not plan.to_all else list(range(len(members))))
            else:
                self._feedback(f"Started {conversation.title}. Type the first message.")

        def make_codex(remaining):
            if not remaining:
                finish()
                return
            slot, title, choice = remaining[0]
            provider, name = choice.provider, agents.provider_name(choice.provider)
            options = {}
            if provider == "codex":
                # Copilot has no permission choice: it always asks before it
                # acts, and the runtime makes sure it still does (#364).
                options = dict(sandbox=choice.permission or "read-only",
                               approval_policy=choice.approval_policy,
                               approvals_reviewer=(None if choice.approvals_reviewer == "user"
                                                   else choice.approvals_reviewer))
            elif provider == "copilot":
                # Agent mode, asked for: Copilot's own default needn't be, and
                # a conversation hands work between its chats (#424).
                from ..providers.copilot_runtime import AGENT_MODE
                options = dict(copilot_mode=AGENT_MODE)
            elif provider == "muse":
                # The permission profile chosen, Ask me unless another was
                # (#701); model and effort are Muse Code's own.
                options = dict(profile=choice.permission or ":ask-me")

            def create():
                return self.sessions.create_owned(provider, plan.folder, title, **options)

            def done(record, error):
                if error:
                    # New Claude chats aren't saved until every member exists,
                    # so only Codex and Copilot chats already made are left
                    # behind.
                    kept = ""
                    if plan.message.strip() and self._copy_text(plan.message):
                        kept = " Your opening message is copied to the clipboard."
                    left = (f" {agents.join_names(made_codex)} "
                            f"{'was' if len(made_codex) == 1 else 'were'} made and "
                            f"{'stays' if len(made_codex) == 1 else 'stay'} in the list."
                            if made_codex else "")
                    self._feedback(f"Couldn't start the {name} chat for the agent conversation, "
                                   "so it wasn't started. " + (record or f"Check {name} sign-in.")
                                   + kept + left)
                    self.refresh_sessions()
                    return
                if not self._store_write(self.store.add, record):
                    return
                members[slot] = Member(provider, record.cli_session_id, "", choice.role)
                made_codex.append(record.title)
                make_codex(remaining[1:])
            self._codex_work(create, done, **muse_workers.workers(self, provider))

        made_codex = []
        if pending_codex:
            starting = agents.join_names(dict.fromkeys(
                agents.provider_name(choice.provider) for _slot, _title, choice in pending_codex))
            self._feedback(f"Starting the {starting} "
                           f"{'chat' if len(pending_codex) == 1 else 'chats'} for the agent "
                           "conversation.")
        make_codex(pending_codex)

    def _agent_open(self, conversation):
        rows = [s for s in self._snapshot.sessions if s.key == conversation.key]
        info = rows[0] if rows else agents.rows([], [conversation])[-1]
        self.open_session(info)

    # -- sending ------------------------------------------------------------------------

    def _agent_send_from_box(self, info, text):
        """Send what's in the reply box. "@Codex ..." goes to Codex only, and
        "@all ..." to every member; otherwise to the member whose turn it is."""
        conversation = self._agent_conversation(info)
        if conversation is None:
            self._feedback("This agent conversation is gone.")
            return False
        targets, body = agents.address(text, conversation.members)
        if not body.strip():
            self._feedback("Type a message after the name.")
            return False
        if targets is None:
            targets = [conversation.next_index]
        return self._agent_send(conversation.conversation_id, body, targets)

    def _agent_send(self, conversation_id, text, targets) -> bool:
        conversation = self.agents.get(conversation_id)
        if conversation is None:
            return False
        # Your message starts the relay again, with a fresh count, and the
        # replies before it aren't compared with the ones after (repeat and
        # thanks checks).
        conversation.paused, conversation.stop_reason, conversation.exchanges = False, "", 0
        self._agent_last_heard.pop(conversation.conversation_id, None)
        self._agent_spoke[conversation.conversation_id] = set()
        pending = conversation.pending
        # Writing to the agent that sent a waiting reply, or (with three) to
        # neither, and not to the one it waits for, carries on past it: it's
        # set aside once your words have gone, and you hear so. With @all,
        # it goes along to the agent it waits for.
        set_aside = pending is not None and pending.to_index not in targets
        relay = len(targets) == 1
        sent, carried, dropped, carried_to = [], "", "", ""
        # Who among those you wrote to has the waiting reply among the ones
        # it missed (three agents), so it goes to them anyway.
        missed_by = [conversation.members[t].name for t in targets
                     if pending is not None and t != pending.to_index
                     and agents.relay_text(conversation, pending.from_index, pending.text,
                                           pending.files, missed=True)
                     in self._agent_unseen.get((conversation_id, t), ())]
        for index in targets:
            message = text
            if pending is not None and pending.to_index == index:
                # A reply was waiting to go to this agent: it goes with your
                # words, ahead of them, rather than being dropped.
                relayed = agents.relay_text(conversation, pending.from_index, pending.text,
                                            pending.files)
                message = f"{relayed}{agents.USER_ADDS}{text}"
            if self._agent_deliver(conversation, index, message, relay=relay):
                sent.append(conversation.members[index].name)
                if message is not text:
                    # The receiving chat's history shows it went; no note too.
                    carried = conversation.members[pending.from_index].name
                    carried_to = conversation.members[index].name
                    conversation.pending = None
        if set_aside and sent and conversation.pending is pending:
            dropped = conversation.members[pending.from_index].name
            conversation.pending = None
            if missed_by:
                # A third agent was sent it ahead of your words, as a reply
                # it missed; it no longer waits for the one it was going to.
                waiting_for = conversation.members[pending.to_index].name
                self._agent_note(conversation, f"{dropped}'s reply went to "
                                               f"{agents.join_names(missed_by)} with your "
                                               f"message, not on to {waiting_for}.")
            else:
                self._agent_note(conversation, f"{dropped}'s waiting reply was set aside: "
                                               f"you wrote to {agents.join_names(sent)}.")
        if len(targets) == 1 and sent:
            conversation.next_index = conversation.next_after(targets[0])
        self._agent_after_change(conversation)
        if sent:
            names = agents.join_names(sent)
            if carried and len(sent) > 1:
                said = f"Sent to {names}, with {carried}'s reply to {carried_to}."
            elif carried:
                said = f"Sent {carried}'s reply and your message to {names}."
            else:
                said = f"Sent to {names}."
            if dropped and missed_by:
                said = (f"Sent to {names}, with {dropped}'s reply; it no longer waits for "
                        f"{conversation.members[pending.to_index].name}.")
            elif dropped:
                said += f" {dropped}'s waiting reply was set aside."
            self._feedback(said)
        return bool(sent)

    def _agent_deliver(self, conversation, index, text, *, relay=True, hush=False) -> bool:
        """Send ``text`` to member ``index`` through its own provider, with
        the setup the first time. ``relay``: hand its reply on when it comes.
        ``hush``: a reply handed on by itself, which Agent reply handed on
        sounds for, so the send itself makes no sound (#248).
        Changes ``conversation`` (briefed); the caller saves it."""
        member = conversation.members[index]
        sound_key = self._agent_sound_key(member.provider, member.native_id)
        # Any other send to it sounds as ever, even if a hushed one never came back.
        (self._sound_hush_send if hush else self._sound_unhush_send)(sound_key)
        delivered = False
        try:
            delivered = self._agent_deliver_unhushed(conversation, index, text, relay=relay)
        finally:
            # Claude's send has sounded (or not) by now; Codex's and Copilot's
            # comes back later, from a worker (_agent_send_failed if it fails).
            # A hush left behind would silence a later send of yours.
            if not delivered or member.provider not in RUNTIME_PROVIDERS:
                self._sound_unhush_send(sound_key)
        return delivered

    def _agent_deliver_unhushed(self, conversation, index, text, *, relay=True) -> bool:
        member = conversation.members[index]
        info = self._agent_member_info(member)
        if info is None:
            self._agent_note(conversation, f"{member.name}'s chat is gone, so nothing was sent "
                                           "to it.")
            self._feedback(f"{member.name}'s chat is gone. Nothing was sent to it.")
            return False
        identity = member.identity
        unseen = self._agent_unseen.pop((conversation.conversation_id, index), [])
        catchup = "\n\n".join(unseen)
        if catchup:
            # With three, an agent hears only the one before it: the builder's
            # message never reached the third agent, which went looking
            # through the folder (bug bash). The replies it missed go first.
            joined = "\n\n" if agents.is_relay(text) else agents.USER_ADDS
            text = catchup + joined + text
        message = agents.outgoing(conversation, index, text)
        if identity not in self._agent_awaiting:
            # A new turn: its own files. Written to mid-turn, it's the same
            # turn going on, and keeps what it has edited so far.
            self._agent_turn_files.pop(identity, None)
        self._agent_awaiting[identity] = (conversation.conversation_id, relay)
        self._agent_last_sent[identity] = message
        sent = self._agent_sent_texts.setdefault(identity, [])
        sent.append(message)
        del sent[:-20]  # more than ever wait at once
        if index not in conversation.briefed:
            # Until its first turn ends well, a failure takes "briefed" back,
            # so the setup goes again with the next message.
            self._agent_unconfirmed.add(identity)
        if member.provider == "claude":
            if not self._send_claude(info, message, [], announce_send=False):
                self._agent_awaiting.pop(identity, None)
                self._agent_keep_unseen(conversation.conversation_id, index, text)
                self._agent_note(conversation, f"Couldn't send to {member.name}.")
                return False
        elif member.provider in RUNTIME_PROVIDERS:
            record = self.store.get(member.native_id, provider=member.provider)
            self._agent_send_codex(conversation.conversation_id, index, record, message)
        else:
            self._agent_awaiting.pop(identity, None)
            return False
        if index not in conversation.briefed:
            conversation.briefed.append(index)
        return True

    def _agent_keep_unseen(self, conversation_id, index, body):
        """A message didn't go: the replies it carried that the agent missed
        are still unseen, and what comes back to you is the rest."""
        conversation = self.agents.get(conversation_id)
        if conversation is None or not body:
            return body
        missed, rest = agents.split_missed(conversation, body)
        if missed:
            self._agent_unseen[(conversation_id, index)] = (
                missed + self._agent_unseen.get((conversation_id, index), []))
            if rest.startswith(agents.USER_ADDS):
                rest = rest[len(agents.USER_ADDS):]
            body = rest.strip()
        return body

    def _agent_send_codex(self, conversation_id, index, record, message):
        """A Codex or Copilot member must be ready (its chat opened here)
        before it takes a message; one that isn't is got ready first, on a
        worker."""
        key = record.to_info().key

        def result(queued, error):
            if error:
                self._agent_send_failed(conversation_id, index, message, queued)
            else:
                self._agent_send_refusals.pop((conversation_id, index), None)

        try:
            ready = self.sessions.owned_action("ready", record)
        except Exception:  # noqa: BLE001
            ready = False
        if ready:
            self._send_codex_owned(record, message, announce_send=False, restore=False,
                                   on_result=result)
            return
        self._agent_codex_waiting.setdefault(key, []).append((conversation_id, index, message))
        if key in self._agent_codex_preparing:
            return  # already being got ready
        self._agent_codex_preparing.add(key)

        def prepare():
            self.sessions.owned_action("prepare", record)

        def done(problem, error):
            # Anything Stop or Delete took out of the list doesn't go.
            self._agent_codex_preparing.discard(key)
            items = self._agent_codex_waiting.pop(key, [])
            for cid, slot, text in items:
                if error:
                    self._agent_send_failed(cid, slot, text, problem)
                else:
                    self._send_codex_owned(record, text, announce_send=False, restore=False,
                                           on_result=lambda q, e, cid=cid, slot=slot, text=text:
                                           self._agent_send_failed(cid, slot, text, q) if e
                                           else self._agent_send_refusals.pop((cid, slot), None))
            self.refresh_sessions()
        self._codex_work(prepare, done, **muse_workers.workers(self, record))
        self.refresh_sessions()

    def _agent_forget_waiting(self, conversation_id):
        """Stop or Delete: its messages waiting for a Codex or Copilot member don't go.
        A preparation already running finishes, and sends nothing of these."""
        conversation = self.agents.get(conversation_id)
        for member in conversation.members if conversation is not None else ():
            self._sound_unhush_send(self._agent_sound_key(member.provider, member.native_id))
        for key in list(self._agent_codex_waiting):
            items = [item for item in self._agent_codex_waiting[key]
                     if item[0] != conversation_id]
            if items:
                self._agent_codex_waiting[key] = items
            else:
                del self._agent_codex_waiting[key]

    def _agent_send_failed(self, conversation_id, index, text, problem):
        """Nothing goes missing: the message comes back to the conversation's
        reply box (or the clipboard when it isn't loaded), and the relay stops."""
        conversation = self.agents.get(conversation_id)
        if conversation is None:
            return
        member = conversation.members[index]
        self._agent_awaiting.pop(member.identity, None)
        self._sound_unhush_send(self._agent_sound_key(member.provider, member.native_id))
        self._agent_unbrief(conversation, index)
        reason = problem if isinstance(problem, str) and problem else "it couldn't be sent"
        conversation.paused, conversation.stop_reason = True, f"Couldn't send to {member.name}."
        conversation.next_index = index  # the text comes back without its @name
        note = f"Couldn't send to {member.name}: {reason}"
        # The same refusal again, with nothing sent to this member since,
        # adds no new line: 18 identical ones filled a conversation (#448).
        if self._agent_send_refusals.get((conversation_id, index)) != note:
            self._agent_note(conversation, note)
            self._agent_send_refusals[(conversation_id, index)] = note
        self._agent_after_change(conversation)
        body = text.partition(agents.SETUP_END)[2].strip() or text
        body = self._agent_keep_unseen(conversation_id, index, body)
        if self._agent_is_open(conversation):
            current = self.reply_text.GetValue()
            self.reply_text.SetValue(body + ("\n\n" + current if current.strip() else ""))
            self.reply_text.SetInsertionPointEnd()
            self._feedback(f"{conversation.title}: couldn't send to {member.name}. "
                           f"{reason}. The message is back in the reply box.")
        elif self._copy_text(body):
            self._feedback(f"{conversation.title}: couldn't send to {member.name}. "
                           f"{reason}. The message is copied to the clipboard.")
        else:
            self._feedback(f"{conversation.title}: couldn't send to {member.name}. {reason}.")

    def _agent_unbrief(self, conversation, index):
        identity = conversation.members[index].identity
        if identity in self._agent_unconfirmed:
            self._agent_unconfirmed.discard(identity)
            if index in conversation.briefed:
                conversation.briefed.remove(index)

    # -- replies ----------------------------------------------------------------------

    def _agent_member_asked(self, provider, native_id):
        """A member needs you mid-turn (a permission or question): the relay
        doesn't go on by itself after this turn."""
        if (provider, native_id) in self._agent_awaiting:
            self._agent_asked.add((provider, native_id))

    def _agent_member_answered(self, provider, native_id, allowed, planning=False, held=False):
        """You answered a member's request mid-turn. An approval or an
        answered question lets automatic hand-offs go on after the turn: a
        builder that runs its tests asks every turn, and each approval
        paused the relay (bug bash). A refusal still pauses it. ``held``:
        the plan was approved but not to be started (#738)."""
        identity = (provider, native_id)
        if identity not in self._agent_awaiting:
            return
        if planning:
            # You chose to keep planning, or approved the plan without
            # starting on it: not a refusal, but nothing is to be built yet,
            # so the relay waits for you.
            self._agent_planning.add(identity)
            if held:
                self._agent_plan_held.add(identity)
            else:
                self._agent_plan_held.discard(identity)
            self._agent_asked.add(identity)
        elif not allowed:
            self._agent_refused.add(identity)
            self._agent_asked.add(identity)
        elif identity not in self._agent_refused:
            self._agent_planning.discard(identity)
            self._agent_plan_held.discard(identity)
            self._agent_asked.discard(identity)

    def _agent_tool_used(self, provider, native_id, path):
        """A member's turn edited ``path`` (Claude reports each edit that
        worked): listed with its reply when it's passed on, for a reviewer.
        Claude's own plan file, which Plan mode writes, isn't the work."""
        identity = (provider, native_id)
        if "/.claude/plans/" in (path or "").replace("\\", "/"):
            return
        if identity in self._agent_awaiting and path:
            files = self._agent_turn_files.setdefault(identity, [])
            if path not in files:
                files.append(path)

    def _agent_answered(self, provider, native_id, reply, failed=False, detail="",
                        more_queued=False, queued_ours=True):
        """A member answered and left work running in the background (#161),
        which can take an hour: its reply goes through the conversation now
        (said, handed on or waiting for you). When the turn finally ends,
        that's no longer the conversation's news."""
        identity = (provider, native_id)
        if identity in self._agent_awaiting and (reply or "").strip():
            # More of the conversation's text queued for it goes in as a
            # follow-up: the wait carries on for that answer instead.
            self._agent_turn_ended(provider, native_id, reply, failed, detail=detail,
                                   more_queued=more_queued, queued_ours=queued_ours)
            if not more_queued:
                self._agent_answered_early.add(identity)

    def _agent_take_unsent(self, provider, native_id, text) -> bool:
        """A member's turn ended before its message reached it: a message the
        conversation sent comes back to the conversation, not to the hidden
        member chat. True if it was the conversation's."""
        awaited = self._agent_awaiting.get((provider, native_id))
        if awaited is None:
            return False
        conversation = self.agents.get(awaited[0])
        if conversation is None:
            return False
        body = text.partition(agents.SETUP_END)[2].strip() if agents.SETUP_END in text else text
        index = conversation.member_index(provider, native_id)
        if index is not None:
            body = self._agent_keep_unseen(conversation.conversation_id, index, body)
            conversation.next_index = index  # it comes back without its @name
            self._agent_save(conversation, touch=False)
        if self._agent_is_open(conversation):
            current = self.reply_text.GetValue()
            self.reply_text.SetValue(body + ("\n\n" + current if current.strip() else ""))
            self.reply_text.SetInsertionPointEnd()
            self._feedback("The message that didn't go is back in the reply box.")
        elif self._copy_text(body):
            self._feedback(f"{conversation.title}: the message that didn't go is copied to the "
                           "clipboard.")
        else:
            return False  # it stays in the member chat's own reply box, not lost
        return True

    def _agent_unsent(self, provider, native_id, texts=()):
        """A member gave a conversation's message back unsent: the turn it
        was waiting for won't come. Only when it's the conversation's own
        message: text you queued in the member chat yourself isn't. Returns
        the texts left for the member chat's own reply box: the
        conversation's goes back to the conversation instead."""
        texts = tuple(texts)
        awaited = self._agent_awaiting.get((provider, native_id))
        if awaited is None:
            # Stopped just as the conversation's next message was starting:
            # Stop no longer awaits the member, and the runtime gives the
            # message back here rather than in what its Stop returned. The
            # conversation's own texts still go back to it (#412 review).
            conversation = self.agents.containing(provider, native_id)
            index = (conversation.member_index(provider, native_id)
                     if conversation is not None else None)
            if index is None or not texts:
                return texts
            return self._agent_take_back(conversation.conversation_id, index, texts)
        sent = self._agent_last_sent.get((provider, native_id))
        if sent is None or (texts and sent not in texts):
            return texts
        conversation = self.agents.get(awaited[0])
        kept = self._agent_take_unsent(provider, native_id, sent)
        self._agent_awaiting.pop((provider, native_id), None)
        if conversation is None:
            return texts
        index = conversation.member_index(provider, native_id)
        if index is not None:
            self._agent_unbrief(conversation, index)
            name = conversation.members[index].name
            conversation.paused, conversation.stop_reason = True, f"{name} didn't take the message."
            self._agent_note(conversation, f"{name} didn't take the message." if kept
                             else f"{name} didn't take the message; it's in {name}'s own chat's "
                                  "reply box (Session, Agent Conversation Members).")
            self._agent_after_change(conversation)
        return tuple(t for t in texts if t != sent) if kept else texts

    def _agent_stopped_by_quit(self, provider, native_id):
        """Quitting stopped a member's turn (#545). The conversation is saved
        as a Stop would leave it, so what you type next goes to that agent and
        not on past it. Nothing is said or refreshed: the app is going."""
        identity = (provider, native_id)
        awaited = self._agent_awaiting.pop(identity, None)
        conversation = self.agents.containing(provider, native_id)
        if (conversation is None or awaited is None
                or awaited[0] != conversation.conversation_id):
            return
        index = conversation.member_index(provider, native_id)
        self._agent_unbrief(conversation, index)
        self._agent_turn_files.pop(identity, None)
        conversation.next_index = index
        conversation.paused, conversation.stop_reason = True, "Stopped."
        conversation.unread = not self._agent_is_open(conversation)
        self._agent_note(conversation, f"Stopped {conversation.members[index].name}.")
        self._agent_save(conversation, touch=False)

    def _agent_turn_ended(self, provider, native_id, reply, failed, *, more_queued=False,
                          detail="", files=(), queued_ours=True):
        """A member's turn ended. If the conversation started it, hand the
        reply on (or wait for you to), or stop, and say so. ``detail``: why it
        failed, or what was refused, which the member chat would have said.
        ``queued_ours``: with ``more_queued``, whether what goes in next is the
        conversation's text (``_agent_queued_is_ours``) rather than yours."""
        identity = (provider, native_id)
        conversation = self.agents.containing(provider, native_id)
        if not more_queued:
            # The real end of a turn the conversation already handled (#161).
            self._agent_answered_early.discard(identity)
        if conversation is None:
            self._agent_awaiting.pop(identity, None)
            return
        if self._agent_is_open(conversation):
            self._refresh_chat()
        if more_queued:
            # Another of the conversation's messages goes in first; what this
            # turn asked you doesn't carry over to that one. Its files go on
            # with the reply that's passed on in the end, and the reply itself
            # goes with the next message each of the others is sent.
            self._agent_asked.discard(identity)
            self._agent_refused.discard(identity)
            self._agent_planning.discard(identity)
            self._agent_plan_held.discard(identity)
            awaited = self._agent_awaiting.get(identity)
            index = conversation.member_index(provider, native_id)
            if (awaited is not None and awaited[1] and index is not None
                    and not failed and (reply or "").strip()):
                for other in conversation.others(index):
                    self._agent_unseen.setdefault((conversation.conversation_id, other), []).append(
                        agents.relay_text(conversation, index, reply, missed=True))
            if files:
                gathered = self._agent_turn_files.setdefault(identity, [])
                gathered += [f for f in files if f not in gathered]
            # The conversation's own text goes in next: nothing is said, and
            # nobody waits on this reply, so it has no sound either. Text you
            # queued in the member chat yourself is yours: the reply sounds.
            if queued_ours:
                self._agent_sound_owed.discard(identity)
            return
        awaited = self._agent_awaiting.pop(identity, None)
        # Nothing of the conversation's waits for it now: a text you queue in
        # the member chat yourself later, even in the same words, is yours.
        # Unless one is still on its way to the member, sent just as this
        # turn ended (#412 review).
        on_its_way = f"{provider}:{native_id}"
        if (on_its_way not in self._codex_send_pending
                and on_its_way not in self._agent_codex_waiting):
            self._agent_sent_texts.pop(identity, None)
        files = tuple(dict.fromkeys(list(self._agent_turn_files.pop(identity, ())) + list(files)))
        asked = identity in self._agent_asked
        was_refused = identity in self._agent_refused
        was_planning = identity in self._agent_planning
        plan_held = identity in self._agent_plan_held
        self._agent_asked.discard(identity)
        self._agent_refused.discard(identity)
        self._agent_planning.discard(identity)
        self._agent_plan_held.discard(identity)
        index = conversation.member_index(provider, native_id)
        member = conversation.members[index]
        conversation.unread = not self._agent_is_open(conversation)
        if awaited is None or awaited[0] != conversation.conversation_id:
            # You wrote in the member chat itself: nothing to hand on.
            self._agent_after_change(conversation)
            return
        title = conversation.title
        if failed or not (reply or "").strip():
            if failed:
                self._agent_unbrief(conversation, index)
            what = "turn failed" if failed else "turn ended without a reply"
            conversation.next_index = index  # try it again, not the next agent
            why = f" {detail.strip().rstrip('.')}." if detail and detail.strip() else ""
            conversation.paused, conversation.stop_reason = True, f"{member.name}'s {what}.{why}"
            self._agent_note(conversation, f"{member.name}'s {what}.{why} The relay stopped.")
            self._agent_after_change(conversation)
            self._agent_reply_sound(identity)  # a failure had its own, from the member chat
            self._say(f"{title}: {member.name}'s {what}.{why} The relay stopped.")
            self._notify(conversation.key, f"{title}: the relay stopped",
                         f"{member.name}'s {what}.{why}", needs_you=True)
            return
        self._agent_unconfirmed.discard(identity)
        refused = f" {detail.strip()}" if detail and detail.strip() else ""
        previous = self._agent_last_reply.get(identity, "")
        heard = self._agent_last_heard.get(conversation.conversation_id, "")
        self._agent_last_reply[identity] = reply
        self._agent_last_heard[conversation.conversation_id] = reply
        said = announce.reply_text(f"{member.name} in {title}", reply, self.speech.announce)
        spoke = self._agent_spoke.setdefault(conversation.conversation_id, set())
        spoke.add(index)
        if not awaited[1]:
            # One of several you wrote to at once: nothing goes across.
            self._agent_after_change(conversation)
            self._agent_reply_sound(identity)
            self._agent_say(conversation, said, always=True)
            return
        to = conversation.next_after(index)
        conversation.next_index = to
        target = conversation.members[to].name
        for other in conversation.others(index):
            if other != to:  # with three: the reply waits for the others' next turn
                self._agent_unseen.setdefault((conversation.conversation_id, other), []).append(
                    agents.relay_text(conversation, index, reply, files, missed=True))
        stop = ""
        if agents.said_done(reply) and set(conversation.others(index)) <= spoke:
            # Only once the others have had their say since your message:
            # agents said DONE after answering the first question, and the
            # reviewer never saw the work (bug bash). Until then it goes on.
            stop = f"{member.name} said the work is done."
        elif agents.repeating(previous, reply) or agents.repeating(heard, reply):
            stop = "The replies were repeating, so the relay stopped."
        elif agents.courtesy(reply) and agents.courtesy(heard):
            stop = "The agents were only thanking each other, so the relay stopped."
        auto = (conversation.mode == MODE_AUTO and self.speech.agent_auto_mode
                and not conversation.paused)
        if stop:
            # Finished (or going round): the relay stops, but the last reply
            # still waits to be handed on, without the row needing you. A
            # reviewer's findings come with its DONE, and the builder needs
            # them: in a real conversation they were never passed on, and
            # Claude read Codex's session file to find them.
            conversation.paused, conversation.stop_reason = True, stop
            conversation.pending = Pending(index, to, reply, finished=True, files=files)
            self._agent_note(conversation, stop)
            self._agent_after_change(conversation)
            hint = f"{key_name(your_key('Ctrl+Shift+E'))} hands {member.name}'s last reply to {target}."
            self._agent_reply_sound(identity)
            self._agent_say(conversation, " ".join(p for p in (said, refused.strip(), stop, hint)
                                                   if p), always=True)
            self._notify(conversation.key, f"{title}: the relay stopped", f"{stop} {hint}")
            return
        if auto and conversation.exchanges >= conversation.turn_limit:
            stop = (f"Stopped after {conversation.exchanges} exchange"
                    f"{'s' if conversation.exchanges != 1 else ''}, the turn limit.")
        elif auto and (asked or refused):
            stop = (f"Paused: {refused.strip()}" if refused
                    else f"Paused: something was refused during {member.name}'s turn."
                    if was_refused
                    else f"Paused: {member.name}'s plan is approved, but not to be started yet."
                    if plan_held
                    else f"Paused: {member.name}'s plan isn't approved yet."
                    if was_planning
                    else f"Paused: {member.name} asked you something that wasn't answered.")
        if auto and not stop:
            text = agents.relay_text(conversation, index, reply, files)
            conversation.exchanges += 1
            # Agent reply handed on says the reply went: the send to the next
            # agent makes no sound of its own (#248). A scheme without it (one
            # of your own from before it, or with None chosen) hears a hand-off
            # as it did before: the reply, then the send. Never quieter.
            pass_plays = self._sound_scheme_has(sound_events.HANDED_ON)
            if not pass_plays:
                self._agent_reply_sound(identity)  # before the send, as it was
            receiver = conversation.members[to].identity
            if self._agent_deliver(conversation, to, text, relay=True, hush=pass_plays):
                if receiver not in self._agent_awaiting:
                    # Refused at once (a Codex or Copilot send while Rewind puts
                    # files back): _agent_send_failed has paused the conversation,
                    # saved it and said so. Saving this copy would undo that.
                    self._agent_reply_sound(identity)
                    return
                # Shown by the receiving chat's history; Turn Status has the count.
                # A newer reply went across, so nothing older still waits.
                conversation.pending = None
                self._agent_after_change(conversation)
                self._agent_reply_sound(identity, handed_on=pass_plays)
                self._agent_say(conversation, said)
                return
            stop = f"Couldn't pass {member.name}'s reply to {target}."
        conversation.pending = Pending(index, to, reply, files=files)
        if stop:
            conversation.paused, conversation.stop_reason = True, stop
            self._agent_note(conversation, stop)
        self._agent_after_change(conversation)
        hint = f"{key_name(your_key('Ctrl+Shift+E'))} hands it to {target}."
        spoken = " ".join(part for part in (said, refused.strip(), stop, hint) if part)
        self._agent_reply_sound(identity)
        self._agent_say(conversation, spoken, always=True)
        self._notify(conversation.key, f"{title}: {member.name} replied",
                     f"{stop} {hint}".strip(), needs_you=True)

    def _agent_say(self, conversation, text, always=False):
        """Each reply is news, queued behind what you're hearing rather than
        cutting it off; the announcement level (Settings) applies as ever.
        An automatic conversation can say only stops and what needs you
        (Session, Agent Conversation Hand-offs); the rest goes to the status bar."""
        if not text:
            return
        if (not always and conversation.mode == MODE_AUTO and not conversation.announce_each):
            self._status(text)
        else:
            self._say(text, interrupt=False)

    # -- handing on -----------------------------------------------------------------------

    def on_agent_hand_off(self):
        """Ctrl+Shift+E in a conversation: hand the waiting reply on, after
        reading and changing it if you like. It restarts a stopped relay."""
        conversation = self._agent_conversation(self._command_chat())
        if conversation is None:
            return
        pending = conversation.pending
        if pending is None:
            self._feedback("No reply is waiting to be handed on. Type a message to send one, "
                           "or @ and a name to choose who it goes to.")
            return
        to = conversation.members[pending.to_index]
        text = agents.relay_text(conversation, pending.from_index, pending.text, pending.files)
        # Replies it missed (three agents) go first: shown here, to read and
        # change with the rest, and not added again when it goes.
        unseen_key = (conversation.conversation_id, pending.to_index)
        missed = self._agent_unseen.pop(unseen_key, [])
        if missed:
            text = "\n\n".join(missed + [text])
        target = self._agent_member_info(to)
        label = f"{to.name}, {target.title}" if target is not None else to.name
        dialog = RelayDialog(self, conversation.title, [label], text,
                             lambda _i, t: agents_too_long(to.provider, t),
                             title=f"Hand Off: {conversation.title}")
        try:
            if dialog.ShowModal() != wx.ID_OK or dialog.chosen is None:
                if missed:
                    self._agent_unseen[unseen_key] = missed + self._agent_unseen.get(unseen_key, [])
                return
            _index, edited = dialog.chosen
        finally:
            dialog.Destroy()
        conversation = self.agents.get(conversation.conversation_id)
        if conversation is None or conversation.pending != pending:
            if missed:  # not sent, so still missed
                self._agent_unseen[unseen_key] = missed + self._agent_unseen.get(unseen_key, [])
            self._feedback("The waiting reply changed while the dialog was open. Nothing was "
                           f"sent; press {key_name(your_key('Ctrl+Shift+E'))} again for the new one."
                           if conversation is not None and conversation.pending is not None
                           else "Nothing was sent: the reply is no longer waiting.")
            return
        frm = conversation.members[conversation.pending.from_index]
        conversation.pending = None
        conversation.paused, conversation.stop_reason, conversation.exchanges = False, "", 1
        if self._agent_deliver(conversation, pending.to_index, edited, relay=True):
            self._agent_spoke.setdefault(conversation.conversation_id, set()).add(
                pending.from_index)
            conversation.next_index = conversation.next_after(pending.to_index)
            self._feedback(f"Passed {frm.name}'s reply to {to.name}.")
        else:
            conversation.pending = pending
        self._agent_after_change(conversation)

    # -- stopping, status, members --------------------------------------------------------

    def _agent_stop(self, info):
        """Ctrl+Period: stop every member's running turn and the relay."""
        conversation = self._agent_conversation(info)
        if conversation is None:
            return
        stopped, taken_back, stopped_at, notes = [], [], [], []
        back_from = set()

        def take_back(index, texts):
            """Messages that hadn't gone to member ``index``."""
            back_from.add(index)
            for text in texts:
                if agents.SETUP_END in text:
                    # The setup never reached it: it goes again.
                    self._agent_unbrief(conversation, index)
                body = text.partition(agents.SETUP_END)[2].strip() or text
                taken_back.append(self._agent_keep_unseen(
                    conversation.conversation_id, index, body))
            return ()
        for index, member in enumerate(conversation.members):
            awaited = self._agent_awaiting.pop(member.identity, None) is not None
            member_info = self._agent_member_info(member)
            if member_info is None:
                continue
            if member.provider == "claude":
                runner = self._runners.get(member.native_id)
                if runner is not None:
                    runner.cancel()
                    stopped.append(member.name)
                    stopped_at.append(index)
                    queued = self._take_queued(member.native_id)
                    if queued:
                        take_back(index, (queued,))
            elif member.provider == "muse":
                # Muse Code's state is its monitor's (#701); one the
                # conversation is waiting on is stopped anyway, as the
                # window's view can lag a turn just starting.
                if awaited or self._agent_muse_state(member) != "idle":
                    # One of its own that hadn't gone comes back with this
                    # Stop, not as a send that failed; ``note``: yours (#701).
                    note = self._stop_codex_owned(
                        member_info, take_back=lambda texts, index=index: take_back(index, texts))
                    self._sound_unhush_send(member_info.key)
                    if note:
                        notes.append(note)
                    stopped.append(member.name)
                    stopped_at.append(index)
            elif member.provider in RUNTIME_PROVIDERS:
                state = self._codex_states.get(member_info.key)
                # The window's state can lag Copilot's runtime (a turn ended
                # and the conversation's next message is just starting), so a
                # Copilot member the conversation is waiting on, or with
                # messages queued, is stopped anyway: the runtime says what
                # it found (Kelly, #372, #386).
                lagging = member.provider == "copilot" and (
                    awaited or (state is not None and bool(state.queued)))
                if (member_info.key in self._codex_send_pending or lagging
                        or (state is not None and (state.outcome == "inProgress"
                                                   or state.state == WORKING))):
                    # Copilot's Stop gives back the messages still waiting
                    # for it: the conversation's come back to it, not to the
                    # member chat's own reply box.
                    self._stop_codex_owned(member_info, take_back=lambda texts, index=index: (
                        self._agent_take_back(conversation.conversation_id, index, texts)))
                    stopped.append(member.name)
                    stopped_at.append(index)
        self._agent_forget_waiting(conversation.conversation_id)
        for member in conversation.members:
            # What a stopped turn edited isn't passed on with a later reply.
            self._agent_turn_files.pop(member.identity, None)
        conversation.paused, conversation.stop_reason = True, "Stopped."
        if len(stopped_at) == 1:
            # What you type next goes to the agent you stopped, not on past
            # it: its turn never finished (bug bash).
            conversation.next_index = stopped_at[0]
        elif len(back_from) == 1:
            # It comes back without its @name, so it goes to the same one.
            conversation.next_index = next(iter(back_from))
        dropped = conversation.pending is not None
        conversation.pending = None
        self._agent_note(conversation, "Stopped." if not stopped
                         else f"Stopped {agents.join_names(stopped)}.")
        self._agent_after_change(conversation, touch=False)
        said = (f"Stopping {agents.join_names(stopped)}. The relay is stopped." if stopped
                else "The relay is stopped. Nothing was running.")
        if not self._agent_is_open(conversation):
            said = f"{conversation.title}: {said}"
        if dropped:
            said += " The waiting reply wasn't passed on."
        if taken_back and self._agent_is_open(conversation):
            current = self.reply_text.GetValue()
            self.reply_text.SetValue("\n\n".join(taken_back)
                                     + ("\n\n" + current if current.strip() else ""))
            self.reply_text.SetInsertionPointEnd()
            said += " A message that hadn't gone yet is back in the reply box."
        elif taken_back:  # stopped from Express: kept for when it's opened
            self._restore_codex_text(info.key, taken_back)
            said += " A message that hadn't gone yet is back in its reply box."
        self._feedback(" ".join([said, *notes]))

    def _agent_take_back(self, conversation_id, index, texts):
        """A Stop gave back ``texts`` that were waiting for member ``index``
        (Copilot's, after the Stop was said): the conversation's own go back
        in its reply box, or on the clipboard. Returns the rest, such as one
        you queued in the member chat yourself, for that chat's own reply
        box, and all of them if neither works."""
        conversation = self.agents.get(conversation_id)
        if conversation is None or not texts:
            return tuple(texts)
        sent = self._agent_sent_texts.get(conversation.members[index].identity, [])
        ours = [text for text in texts if text in sent]
        rest = tuple(text for text in texts if text not in sent)
        if not ours:
            return rest
        unseen_key = (conversation_id, index)
        unseen_before = self._agent_unseen.get(unseen_key)
        bodies = [self._agent_keep_unseen(conversation_id, index,
                                          text.partition(agents.SETUP_END)[2].strip() or text)
                  for text in ours]
        joined = "\n\n".join(body for body in bodies if body)
        if joined and self._agent_is_open(conversation):
            current = self.reply_text.GetValue()
            self.reply_text.SetValue(joined + ("\n\n" + current if current.strip() else ""))
            self.reply_text.SetInsertionPointEnd()
            self._feedback("A message that hadn't gone yet is back in the reply box.")
        elif joined and self._copy_text(joined):
            self._feedback(f"{conversation.title}: a message that hadn't gone yet is copied to "
                           "the clipboard.")
        elif joined:
            # Neither worked: the texts go whole to the member chat's own
            # reply box, so the replies they carry mustn't also wait to be
            # sent again (#412 review).
            if unseen_before is None:
                self._agent_unseen.pop(unseen_key, None)
            else:
                self._agent_unseen[unseen_key] = unseen_before
            return tuple(texts)
        for text in ours:
            sent.remove(text)
        if any(agents.SETUP_END in text for text in ours):
            # The setup never reached it: it goes again with the next message.
            self._agent_unbrief(conversation, index)
            self._agent_save(conversation, touch=False)
        return rest

    def _agent_status_text(self, info) -> str:
        conversation = self._agent_conversation(info)
        if conversation is None:
            return "This agent conversation is gone."
        parts = []
        for member in conversation.members:
            member_info = self._agent_member_info(member)
            if member_info is None:
                parts.append(f"{member.name}'s chat is gone.")
                continue
            if member.provider == "claude":
                runner = self._runners.get(member.native_id)
                if runner is not None and self._pending.get(member.native_id):
                    parts.append(end_sentence(
                        f"{member.name} is waiting for you: "
                        f"{self._pending[member.native_id][0].summary()}"))
                elif runner is not None:
                    parts.append(f"{member.name} is working ({describe_elapsed(runner.elapsed())}).")
                else:
                    parts.append(f"{member.name} is idle.")
            elif member.provider == "muse":
                now = self._agent_muse_state(member)
                parts.append(f"{member.name} is getting ready." if member_info.key in
                             self._agent_codex_waiting else f"{member.name} is waiting for you."
                             if now == "waiting" else f"{member.name}'s state couldn't be confirmed."
                             if now == "unknown" else f"{member.name} is {now}.")
            else:
                state = self._codex_states.get(member_info.key)
                if member_info.key in self._agent_codex_waiting:
                    parts.append(f"{member.name} is getting ready.")
                elif state is not None and state.requests:
                    parts.append(f"{member.name} is waiting for you.")
                elif state is not None and (state.outcome == "inProgress" or state.state == WORKING):
                    parts.append(f"{member.name} is working.")
                else:
                    parts.append(f"{member.name} is idle.")
        mode = agents.MODE_NAMES[conversation.mode]
        if conversation.mode == MODE_AUTO and not self.speech.agent_auto_mode:
            mode += " (off in Settings, so you approve each hand-off)"
        relay = (f"Hand-offs: {mode}, {conversation.exchanges} of {conversation.turn_limit} "
                 "exchanges." if conversation.mode == MODE_AUTO else f"Hand-offs: {mode}.")
        if conversation.pending is not None:
            frm = conversation.members[conversation.pending.from_index].name
            to = conversation.members[conversation.pending.to_index].name
            if not conversation.pending.finished:
                parts.append(f"{frm}'s reply is waiting to go to {to}; "
                             f"{key_name(your_key('Ctrl+Shift+E'))} hands it on.")
        if conversation.paused and conversation.stop_reason:
            parts.append(conversation.stop_reason)
        if conversation.pending is not None and conversation.pending.finished:
            # After the reason: "Codex said the work is done. Ctrl+Shift+E ..."
            parts.append(f"{key_name(your_key('Ctrl+Shift+E'))} hands {frm}'s last reply to {to}.")
        nxt = conversation.members[conversation.next_index].name
        return f"{conversation.title}: {' '.join(parts)} {relay} What you type goes to {nxt}."

    def on_agent_members(self):
        """Session, Agent Conversation Members: who's in it, their roles, and
        going to one of their chats (they aren't in the list on their own)."""
        here = self._selected_session()
        conversation = self._agent_conversation(here) if here is not None else None
        membership = self._agent_membership(here) if conversation is None else None
        if conversation is None and membership is None:
            # Neither is selected (the session list is on another row): the
            # conversation that's loaded, or the member's chat that is.
            conversation = self._agent_conversation()
            if conversation is None:
                here = self._open
                membership = self._agent_membership(here)
        if membership is not None:
            conversation = membership[0]
        if conversation is None:
            self._feedback("Load an agent conversation first.")
            return
        in_member = membership is not None
        choices = [f"The whole conversation: {conversation.title}"] if in_member else []
        for member in conversation.members:
            info = self._agent_member_info(member)
            where = info.title if info is not None else "its chat is gone"
            if in_member and member.identity == here.identity:
                where += " (you're here)"
            role = f", role: {member.role}" if member.role else ""
            choices.append(f"{member.name}: {where}{role}")
        index = self._choose(f"Members: {conversation.title}",
                             "Go to the whole conversation, or another member's own chat?"
                             if in_member else
                             "Go to which member's own chat? (Its messages are also in the "
                             "conversation.)", choices)
        if index is None:
            return
        if in_member:
            if index == 0:
                self._agent_open(conversation)
                return
            index -= 1
            if conversation.members[index].identity == here.identity:
                # Loading it again would lose your place in it.
                self._feedback(f"You're already in {conversation.members[index].name}'s own chat.")
                return
        info = self._agent_member_info(conversation.members[index])
        if info is None:
            self._feedback("That chat is gone.")
            return
        self.open_session(info)

    def _ask_hand_offs(self, conversation):
        """How ``conversation``'s hand-offs go and its turn limit, asked in
        one dialog (#909): (choice, limit), as ``HandOffsDialog``'s, or None."""
        current = ("approve" if conversation.mode != MODE_AUTO
                   else "each" if conversation.announce_each else "stops")
        dialog = HandOffsDialog(self, conversation.title, current, conversation.turn_limit,
                                self.speech.agent_auto_mode)
        try:
            if dialog.ShowModal() != wx.ID_OK:
                return None
            return dialog.choice, dialog.turn_limit
        finally:
            dialog.Destroy()

    def on_agent_mode(self):
        """Session, Agent Conversation Hand-offs: approve each, or automatic up
        to a limit (automatic only once Settings allows it)."""
        selected = self._selected_session()
        conversation = self._agent_conversation(selected) if selected is not None else None
        if conversation is None:
            conversation = self._agent_conversation()
        if conversation is None:
            self._feedback("Load an agent conversation first.")
            return
        chosen = self._ask_hand_offs(conversation)
        if chosen is None:
            return
        choice, limit = chosen
        if choice == "settings":
            self.on_settings(focus="agent_auto")  # on Agent conversations itself
            return
        mode = MODE_APPROVE if choice == "approve" else MODE_AUTO
        announce_each = choice != "stops"
        if mode == MODE_APPROVE:
            limit = conversation.turn_limit
        cid = conversation.conversation_id

        def apply():
            conversation = self.agents.get(cid)
            if conversation is None:
                return
            conversation.mode, conversation.turn_limit = mode, agents.clamp_limit(limit)
            conversation.announce_each = announce_each
            self._agent_note(conversation, "Hand-offs: approve each." if mode == MODE_APPROVE
                             else f"Hand-offs: automatic, up to {conversation.turn_limit} "
                                  "exchanges.")
            self._agent_after_change(conversation, touch=False)
            self._feedback(f"{conversation.title}: " + (
                "you approve each hand-off." if mode == MODE_APPROVE
                else f"replies go across by themselves, up to {conversation.turn_limit} "
                     "exchanges" + ("." if announce_each
                                    else "; you'll hear when it stops or needs you.")))
        if mode == MODE_AUTO:
            self._agent_check_usage(conversation.members, apply)
        else:
            apply()

    # -- usage (Ctrl+Shift+U) ---------------------------------------------------------

    def on_agent_usage(self, info=None):
        """Ctrl+Shift+U in a conversation: each member's context, and each
        provider's plan limits, in one list. Read on a worker (a Claude
        member's transcript, Codex's usage report, Copilot's log). ``info``:
        the conversation you're on in Express."""
        info = self._open if info is None else info
        conversation = self._agent_conversation(info)
        if conversation is None:
            return
        if getattr(self, "_agent_usage_busy", False):
            return
        self._agent_usage_busy = True
        members = [(m, self._agent_member_info(m)) for m in conversation.members]
        from .. import usage
        # The weekly Fable limit kept as Usage keeps it (#722).
        limits = usage.with_fable_window(self._limits, getattr(self, "_fable_limits", None))
        windows, model_windows = dict(self._windows), dict(self._model_windows)
        compacted = dict(getattr(self, "_compaction_tokens", {}))

        def read():
            from .. import usage
            lines, account = [], {}
            for member, info in members:
                if info is None:
                    lines.append(f"{member.name}: its chat is gone.")
                    continue
                prefix = f"{member.name} ({info.title})"
                if member.provider == "claude":
                    tokens = window = 0
                    try:
                        reader = self.sessions.open_reader(info)
                        if reader is not None:
                            reader.refresh()
                            # Right after compacting, the size it reported.
                            tokens = compacted.get(info.cli_session_id,
                                                   reader.transcript.context_tokens)
                            model = reader.transcript.model
                            window = usage.context_window(
                                model, tokens,
                                windows.get(info.cli_session_id, 0) or model_windows.get(model, 0))
                    except Exception:  # noqa: BLE001 - say what's known
                        pass
                    lines.append(f"{prefix}: {usage.context_text(tokens, window)}")
                else:
                    name = agents.provider_name(member.provider)
                    try:
                        found = list(self.sessions.usage_lines(info))
                    except Exception:  # noqa: BLE001
                        found = [f"{name} usage couldn't be read. Check {name} sign-in."]
                    # The account's limits come after the chat's context,
                    # and are shared: listed once, not under each member.
                    marker, label = ACCOUNT_LINES.get(member.provider, (None, ""))
                    shared = next((i for i, line in enumerate(found)
                                   if marker and line.startswith(marker)), len(found))
                    lines += [f"{prefix}: {line}" for line in found[:shared]]
                    if not account.get(member.provider):
                        account[member.provider] = [label + line for line in found[shared:]]
            for found in account.values():
                lines += found
            if any(m.provider == "claude" for m, _i in members):
                lines += [f"Claude plan: {line}" for line in usage.limit_lines(limits)]
            return lines

        def done(lines, error):
            self._agent_usage_busy = False
            if not self._usage_still_for(info):
                return  # you've moved on; it's not this chat's usage
            if error or not lines:
                self._feedback("Couldn't read the conversation's usage.")
                return
            from .dialogs import UsageDialog
            self._modal(UsageDialog(self, lines, self._copy_usage))
        self._codex_work(read, done, **muse_workers.workers(self, info))

    def _agent_check_usage(self, members, then, declined=None):
        """Before automatic hand-offs: if either provider is near a limit,
        say so and ask, since every exchange uses each agent's subscription. No
        runs ``declined`` (a new conversation starts approving each
        hand-off instead) or says they weren't turned on."""
        from .. import usage
        if getattr(self, "_agent_usage_busy", False):
            self._feedback("Still checking usage.")
            return
        limits = self._limits
        claude = any(m.provider == "claude" for m in members)
        # Codex's limits are the account's, so any of its chats can say;
        # looked up here, on the UI thread.
        codex = None
        if any(m.provider == "codex" for m in members):
            codex = next((info for info in (self._agent_member_info(m) for m in members
                                            if m.provider == "codex" and m.native_id)
                          if info is not None), None)
            if codex is None:
                codex = next((s for s in self._snapshot.sessions
                              if s.provider == "codex" and s.is_own), None)
        self._agent_usage_busy = True
        self._status("Checking usage before automatic hand-offs.")

        def read():
            warnings = []
            if claude:
                warning = usage.limit_warning(limits)
                if warning:
                    warnings.append(f"Claude: {warning}")
            if codex is not None:
                try:
                    warnings += [f"Codex: {getattr(w, 'text', w)}"
                                 for w in self.sessions.usage_warnings(codex)]
                except Exception:  # noqa: BLE001 - no report, no warning
                    pass
            return warnings

        def done(warnings, error):
            self._agent_usage_busy = False
            if not error and warnings:
                if self._modal_open():
                    # Not over another dialog, nor turned on unasked.
                    self._feedback("Automatic hand-offs weren't turned on: a provider is near a "
                                   "usage limit. Choose them again to be asked.")
                    return
                answer = ask_yes_no(
                    "\n".join(warnings) + "\n\nAutomatic hand-offs use each agent's subscription "
                    "for every exchange. Turn them on anyway?", "Automatic Hand-offs", self)
                if not answer:
                    if declined is not None:
                        declined()
                    else:
                        self._feedback("Automatic hand-offs weren't turned on.")
                    return
            then()
        self._codex_work(read, done)

    def _agent_rename(self, info, title) -> str:
        """"" once it has its new name, or why it hasn't, for the caller to
        say: Rename Session's box is still up as this runs (#1003)."""
        conversation = self._agent_conversation(info)
        if conversation is None:
            return "This agent conversation is gone."
        old = conversation.title
        conversation.title = agents.clean_title(title) or old
        try:
            self.agents.put(conversation)
        except Exception as exc:  # noqa: BLE001
            conversation.title = old
            return f"Couldn't save the agent conversation: {save_problem(exc)}"
        if self._agent_is_open(conversation):
            self._refresh_chat()
            self._update_send_state()
        self.refresh_sessions()
        return ""

    def _agent_delete(self, info):
        """Delete the conversation record. Its member chats stay, with their
        histories, and come back to the list."""
        conversation = self._agent_conversation(info)
        if conversation is None:
            return
        refocus = not self._express_command_target()
        names = agents.join_names(m.name for m in conversation.members)
        self._ask_then(
            f"Delete the agent conversation {conversation.title}? Its member chats ({names}) "
            "stay, with everything said in them, and come back to the session list."
            + self._favorites_kept_note(info), "Delete Agent Conversation",
            lambda: self._agent_delete_now(info, conversation, refocus))

    def _agent_delete_now(self, info, conversation, refocus: bool):
        for member in conversation.members:
            for table in (self._agent_awaiting, self._agent_last_reply, self._agent_last_sent,
                      self._agent_sent_texts):
                table.pop(member.identity, None)
            self._agent_asked.discard(member.identity)
            self._agent_unconfirmed.discard(member.identity)
            self._agent_refused.discard(member.identity)
            self._agent_planning.discard(member.identity)
            self._agent_plan_held.discard(member.identity)
        self._agent_forget_waiting(conversation.conversation_id)
        self._agent_last_heard.pop(conversation.conversation_id, None)
        self._agent_spoke.pop(conversation.conversation_id, None)
        for index in range(len(conversation.members)):
            self._agent_unseen.pop((conversation.conversation_id, index), None)
        try:
            self.agents.remove(conversation.conversation_id)
        except Exception as exc:  # noqa: BLE001
            self._feedback(f"Couldn't delete the agent conversation: {save_problem(exc)}")
            return
        # Its row out and its members' in, in order, in one update; then the
        # focus: the row that takes its place is read, once, never another.
        self._agent_members_back(info)
        self._favorites_to_members(info, conversation)  # #312
        self._leave_list(info, refocus=refocus, deleted=True)
        self.refresh_sessions(force=False, resort=True)
        self._feedback(f"Deleted {conversation.title}. Its member chats are back in the list.")

    def _agent_members_back(self, info):
        """The session list as it is without the conversation ``info``, just
        deleted: its row gone, its members' chats back, sorted, all written at
        once. Left to the next read, the members came in after its row went:
        two moves, and NVDA read the chat that was where yours had been (#954).
        The read that follows finds the list as it already is."""
        from ..sessions import sort_sessions
        still_inside = agents.member_identities(self.agents.all())
        back = [s for s in self._agent_members_out if s.identity not in still_inside]
        self._agent_members_out = tuple(s for s in self._agent_members_out if s not in back)
        for chat in back:
            chat.hidden = chat.key in self.hidden
            record = self.store.get(chat.cli_session_id, provider=chat.provider) \
                if chat.is_own else None
            if record is not None:
                chat.title = record.title  # as it is now, if you've renamed it since
                chat.remote = chat.provider == "claude" and self._remote_shown(record)
            elif chat.key in self.titles:
                chat.title = self.titles.get(chat.key)
        self._snapshot.sessions = sort_sessions(
            [s for s in self._snapshot.sessions if s.key != info.key] + back,
            self.speech.session_order)
        self._update_session_list(self._in_current_view(self._snapshot.sessions))

    def _agent_properties(self, info):
        conversation = self._agent_conversation(info)
        if conversation is None:
            return None
        lines = [f"Title: {conversation.title}", "Kind: agent conversation",
                 f"Hand-offs: {agents.MODE_NAMES[conversation.mode]}"]
        if conversation.mode == MODE_AUTO:
            lines.append(f"Turn limit: {conversation.turn_limit} exchanges "
                         f"({conversation.exchanges} so far)")
            lines.append("Says: every reply" if conversation.announce_each
                         else "Says: only when it stops or needs you")
        for member in conversation.members:
            member_info = self._agent_member_info(member)
            where = member_info.title if member_info is not None else "chat gone"
            lines.append(f"{member.name}: {where}" + (f"; role: {member.role}" if member.role else ""))
            lines.append(f"{member.name}: {self._agent_setting(member, 'model', properties=True)}")
        if conversation.paused and conversation.stop_reason:
            lines.append(f"Relay: {conversation.stop_reason}")
        lines.append("Started: " + time.strftime("%Y-%m-%d %H:%M",
                                                 time.localtime(conversation.created_ms / 1000)))
        return lines


def agents_too_long(provider, text):
    from .. import relay
    return relay.too_long(provider, text)
