"""Agent conversations (#248, phase 2): the relay's decisions, on a stand-in
window with recorded sends; no native window, no real provider."""
from types import SimpleNamespace

import pytest

pytest.importorskip('wx')
from thechatplace import agents
from thechatplace.agents import (MODE_APPROVE, MODE_AUTO, AgentConversationStore, Member, Pending)
from thechatplace.own_store import OwnSession
from thechatplace.sessions import NEEDS_YOU, WORKING
from thechatplace.ui.agent_chats import AgentChats
from thechatplace.transcript import USER, ChatMessage
from thechatplace.ui_text import key_name


class Text:
    def __init__(self, value=''):
        self.value = value

    def GetValue(self):
        return self.value

    def SetValue(self, value):
        self.value, self.caret = value, 0  # as on Windows

    def SetInsertionPointEnd(self):
        self.caret = len(self.value)

    def SetFocus(self):
        pass


class Window(AgentChats):
    def __init__(self, tmp_path, mode='approve', auto_setting=False, codex_ready=True):
        self.records = {
            ('claude', 'c1'): OwnSession('c1', 'Builder chat', '/work'),
            ('codex', 'x1'): OwnSession('x1', 'Reviewer chat', '/work', provider='codex'),
        }
        self.store = SimpleNamespace(
            get=lambda native, provider='claude': self.records.get((provider, native)))
        self.agents = AgentConversationStore(tmp_path / 'agents.json')
        members = [Member('claude', 'c1', 'Claude', 'Build'), Member('codex', 'x1', 'Codex', 'Review')]
        self.conversation = agents.new_conversation('Fix 247', members, mode=mode, turn_limit=3)
        self.agents.add(self.conversation)
        self.cid = self.conversation.conversation_id
        self.speech = SimpleNamespace(announce='full', announce_own=True,
                                      agent_auto_mode=auto_setting,
                                      session_order='newest', mcp_off_for_new_chats=[])
        self._runners, self._pending, self._codex_states = {}, {}, {}
        self._agent_awaiting, self._agent_asked = {}, set()
        self._agent_last_reply, self._agent_last_heard = {}, {}
        self._agent_codex_waiting = {}
        self._agent_send_refusals = {}
        self._agent_unconfirmed, self._agent_last_sent = set(), {}
        self._agent_sent_texts = {}
        self._agent_codex_preparing, self._agent_answered_early = set(), set()
        self._agent_turn_files = {}
        self._agent_refused, self._agent_spoke = set(), {}
        self._agent_unseen, self._agent_planning, self._agent_plan_held = {}, set(), set()
        self._codex_send_pending, self._queued = {}, {}
        self._open = agents.rows([], [self.conversation])[-1]
        self.reply_text = Text()
        self._snapshot = SimpleNamespace(sessions=[self._open])
        self.codex_ready = codex_ready
        self.actions = []
        self.sessions = SimpleNamespace(owned_action=self._owned_action)
        self.claude_sent, self.codex_sent, self.work = [], [], []
        self.said, self.feedback, self.notified, self.copied = [], [], [], []
        self.claude_accepts = True
        self.refreshes = 0
        self._agent_sound_owed = set()
        self.sounds, self.hushed = [], set()

    def _modal_open(self):
        return False

    # favorites (FavoritesHost's, #312): none
    def _favorites_kept_note(self, info):
        return ''

    def _favorites_to_members(self, info, conversation):
        pass

    def _own_key(self, session_id):
        own = self.store.get(session_id)
        return own.list_key if own is not None else f"own:{session_id}"

    # MainFrame's, for the open conversation
    def _command_chat(self):
        return self._open

    def _usage_still_for(self, info):
        return self._open is not None and self._open.key == info.key

    # sounds (SoundHost's, recorded)
    def _sound(self, event_id, key=None, own=True, on_its_own=False):
        self.sounds.append((event_id, key))

    def _sound_turn_end(self, key, own=True):
        self.sounds.append(('reply', key))

    pass_plays = True  # whether the scheme has Agent reply handed on

    def _sound_scheme_has(self, event_id):
        return self.pass_plays

    def _sound_hush_send(self, key):
        self.hushed.add(key)

    def _sound_unhush_send(self, key):
        self.hushed.discard(key)

    def member_replied(self, provider, native, reply, failed=False, **kw):
        """What a member chat does at a turn's end: hold its reply sound back
        if the conversation started the turn, let the conversation decide,
        then play what it didn't take."""
        if not failed and reply.strip():
            if not self._agent_owe_reply_sound(provider, native):
                self._sound_turn_end(self._agent_sound_key(provider, native))
        self._agent_turn_ended(provider, native, reply, failed, **kw)
        self._agent_pay_reply_sound(provider, native)

    def _owned_action(self, action, record, *args):
        self.actions.append(action)
        return self.codex_ready if action == 'ready' else None

    # what the mixin calls on the window
    def _send_claude(self, info, text, attached, announce_send=True):
        assert announce_send is False
        self.claude_sent.append((info.cli_session_id, text))
        return self.claude_accepts

    def _send_codex_owned(self, record, text, announce_send=True, restore=True, on_result=None):
        assert announce_send is False and restore is False
        self.codex_sent.append((record.cli_session_id, text, on_result))

    def _codex_work(self, action, done):
        self.work.append((action, done))

    def _ask_then(self, text, title, act, warning=False):
        from thechatplace.ui.dialogs import ask_yes_no
        ask_yes_no(text, title, self, warning=warning, on_yes=act)

    def _feedback(self, text):
        self.feedback.append(text)

    def _say(self, text, interrupt=True):
        self.said.append(text)

    def _status(self, text):
        self.said.append('status: ' + text)

    def _notify(self, key, title, text, needs_you=False):
        self.notified.append((title, text, needs_you))

    def _refresh_chat(self):
        self.refreshes += 1

    def _update_send_state(self):
        pass

    def refresh_sessions(self, **_kw):
        pass

    def _copy_text(self, text):
        self.copied.append(text)
        return True

    def _can_edit(self, info):
        return True

    def _take_queued(self, native):
        queued = self._queued.pop(native, None)
        return "\n\n".join(queued) if queued else None

    def _current_info(self, key):
        return None

    # helpers
    @property
    def saved(self):
        return self.agents.get(self.cid)

    def send(self, text):
        return self._agent_send_from_box(self._open, text)


def test_your_first_message_goes_to_the_first_member_with_the_setup(tmp_path):
    w = Window(tmp_path)
    assert w.send('Build the uploader fix.')
    [(native, text)] = w.claude_sent
    assert native == 'c1' and text.startswith(agents.SETUP_START)
    assert text.endswith('\n\nBuild the uploader fix.')
    assert w.feedback[-1] == 'Sent to Claude.'
    saved = w.saved
    assert saved.briefed == [0] and saved.next_index == 1
    assert w._agent_awaiting[('claude', 'c1')] == (w.cid, True)
    w.send('And the tests.')  # no setup the second time; to Codex now
    assert w.codex_sent[-1][1].startswith(agents.SETUP_START)


def test_addressing_picks_the_member_and_all_goes_to_both_without_relaying(tmp_path):
    w = Window(tmp_path)
    w.send('@Codex what do you think?')
    assert w.codex_sent and not w.claude_sent
    assert w.codex_sent[-1][1].endswith('what do you think?')
    w.send('@all status?')
    assert w._agent_awaiting[('claude', 'c1')] == (w.cid, False)
    assert w._agent_awaiting[('codex', 'x1')] == (w.cid, False)
    assert not w.send('@Claude   ')
    assert w.feedback[-1] == 'Type a message after the name.'


def test_approve_mode_waits_for_you_and_says_how_to_hand_it_on(tmp_path):
    w = Window(tmp_path)
    w.send('Build it.')
    w._agent_turn_ended('claude', 'c1', 'Built it. Tests pass.', False)
    saved = w.saved
    assert saved.pending == Pending(0, 1, 'Built it. Tests pass.')
    assert not w.codex_sent
    assert w.said[-1].startswith('Claude in Fix 247 replied. Built it. Tests pass.')
    assert w.said[-1].endswith(key_name('Ctrl+Shift+E') + ' hands it to Codex.')
    assert w.notified[-1][2] is True
    row = agents.rows([], [saved])[-1]
    assert row.state == NEEDS_YOU and "Claude's reply waiting to go to Codex" in row.detail


def test_handing_on_sends_the_labelled_reply_and_restarts_a_stopped_relay(tmp_path, monkeypatch):
    from thechatplace.ui import agent_chats
    w = Window(tmp_path)
    w.send('Build it.')
    w._agent_turn_ended('claude', 'c1', 'Built it.', False)
    seen = {}

    class Dialog:
        def __init__(self, parent, source, choices, text, check, title=''):
            seen.update(choices=choices, text=text, title=title)
            self.chosen = (0, text + '\n\nFocus on locking.')

        def ShowModal(self):
            return agent_chats.wx.ID_OK

        def Destroy(self):
            pass
    monkeypatch.setattr(agent_chats, 'RelayDialog', Dialog)
    w.on_agent_hand_off()
    assert seen['title'] == 'Hand Off: Fix 247'
    assert seen['choices'] == ['Codex, Reviewer chat']
    assert seen['text'] == 'From Claude (agent conversation "Fix 247"):\n\nBuilt it.'
    sent = w.codex_sent[-1][1]
    assert sent.startswith(agents.SETUP_START)
    assert sent.endswith('From Claude (agent conversation "Fix 247"):\n\nBuilt it.\n\nFocus on locking.')
    saved = w.saved
    assert saved.pending is None and saved.next_index == 0
    assert not saved.notes  # the receiving chat's history shows the hand-off
    assert w.feedback[-1] == "Passed Claude's reply to Codex."


def test_nothing_waiting_to_hand_on(tmp_path):
    w = Window(tmp_path)
    w.on_agent_hand_off()
    assert w.feedback[-1].startswith('No reply is waiting to be handed on.')


def test_automatic_mode_needs_the_setting(tmp_path):
    w = Window(tmp_path, mode=MODE_AUTO, auto_setting=False)
    w.send('Build it.')
    w._agent_turn_ended('claude', 'c1', 'Built it.', False)
    assert not w.codex_sent and w.saved.pending is not None


def test_automatic_mode_passes_replies_up_to_the_limit(tmp_path):
    w = Window(tmp_path, mode=MODE_AUTO, auto_setting=True)
    w.send('Build it.')
    replies = ['Built v1.', 'Bug in v1: the lock.', 'Fixed the lock in v2.', 'v2 looks right now.']
    speakers = [('claude', 'c1'), ('codex', 'x1'), ('claude', 'c1'), ('codex', 'x1')]
    for (provider, native), reply in zip(speakers, replies):
        w._agent_turn_ended(provider, native, reply, False)
    # Three exchanges (the limit), then the fourth reply waits for you.
    assert [t.split('\n\n')[-1] for _n, t, _r in w.codex_sent] == ['Built v1.', 'Fixed the lock in v2.']
    assert w.claude_sent[-1][1].endswith('Bug in v1: the lock.')
    saved = w.saved
    assert saved.exchanges == 3 and saved.paused
    assert saved.stop_reason == 'Stopped after 3 exchanges, the turn limit.'
    assert saved.pending == Pending(1, 0, 'v2 looks right now.')
    assert [n.text for n in saved.notes] == ['Stopped after 3 exchanges, the turn limit.']
    assert w.said[-1].endswith(key_name('Ctrl+Shift+E') + ' hands it to Claude.')
    # Your next message starts a fresh run.
    w.send('Carry on.')
    assert w.saved.exchanges == 0 and not w.saved.paused


def test_the_done_marker_stops_the_relay(tmp_path):
    w = Window(tmp_path, mode=MODE_AUTO, auto_setting=True)
    w.send('Build it.')
    w._agent_turn_ended('claude', 'c1', 'Built v1.', False)
    w._agent_turn_ended('codex', 'x1', 'One nit: rename x.', False)
    sent = len(w.codex_sent)
    w._agent_turn_ended('claude', 'c1', 'All fixed and tested.\n\nDONE', False)
    assert len(w.codex_sent) == sent
    saved = w.saved
    assert saved.paused and saved.stop_reason == 'Claude said the work is done.'
    assert w.said[-1].endswith('Claude said the work is done. ' + key_name('Ctrl+Shift+E')
                               + " hands Claude's last reply to Codex.")


def test_repeating_replies_stop_the_relay(tmp_path):
    w = Window(tmp_path, mode=MODE_AUTO, auto_setting=True)
    w.send('Build it.')
    w._agent_turn_ended('claude', 'c1', 'Thanks, that all looks right to me.', False)
    w._agent_turn_ended('codex', 'x1', 'Thanks, that all looks right to me!', False)
    assert w.saved.stop_reason == 'The replies were repeating, so the relay stopped.'
    assert len(w.codex_sent) == 1 and not w.claude_sent[1:]


def test_a_question_left_unanswered_mid_turn_pauses_automatic_mode(tmp_path):
    w = Window(tmp_path, mode=MODE_AUTO, auto_setting=True)
    w.send('Build it.')
    w._agent_member_asked('claude', 'c1')
    w._agent_turn_ended('claude', 'c1', 'Built it; the question was answered elsewhere.', False)
    assert not w.codex_sent
    assert w.saved.stop_reason == "Paused: Claude asked you something that wasn't answered."


def test_a_failed_turn_or_empty_reply_stops_the_relay(tmp_path):
    w = Window(tmp_path, mode=MODE_AUTO, auto_setting=True)
    w.send('Build it.')
    w._agent_turn_ended('claude', 'c1', 'usage limit', True)
    assert w.saved.stop_reason == "Claude's turn failed."
    assert w.said[-1] == "Fix 247: Claude's turn failed. The relay stopped."
    w.send('Try again.')  # to Claude again, whose turn failed, not on to Codex
    assert len(w.claude_sent) == 2 and not w.codex_sent
    w._agent_turn_ended('claude', 'c1', '   ', False)
    assert w.saved.stop_reason == "Claude's turn ended without a reply."


def test_a_turn_you_started_in_the_member_chat_is_not_relayed(tmp_path):
    w = Window(tmp_path, mode=MODE_AUTO, auto_setting=True)
    w._agent_turn_ended('claude', 'c1', 'Something you asked it directly.', False)
    assert not w.codex_sent and w.saved.pending is None


def test_more_queued_waits_for_the_last_turn(tmp_path):
    w = Window(tmp_path)
    w.send('Build it.')
    w._agent_turn_ended('claude', 'c1', 'Part one.', False, more_queued=True)
    assert w.saved.pending is None and ('claude', 'c1') in w._agent_awaiting
    w._agent_turn_ended('claude', 'c1', 'All of it.', False)
    assert w.saved.pending.text == 'All of it.'


def test_both_replies_to_at_all_are_said_but_not_passed_on(tmp_path):
    w = Window(tmp_path, mode=MODE_AUTO, auto_setting=True)
    w.send('@all ready?')
    w._agent_turn_ended('claude', 'c1', 'Ready.', False)
    w._agent_turn_ended('codex', 'x1', 'Ready too.', False)
    assert len(w.claude_sent) == 1 and len(w.codex_sent) == 1
    assert w.saved.pending is None
    assert w.said[-1] == 'Codex in Fix 247 replied. Ready too.'


def test_a_quiet_member_turn_is_one_the_conversation_started(tmp_path):
    w = Window(tmp_path)
    assert not w._agent_quiet('claude', 'c1')
    w.send('Build it.')
    assert w._agent_quiet('claude', 'c1')


def test_a_codex_member_that_isnt_ready_is_got_ready_first(tmp_path):
    w = Window(tmp_path, codex_ready=False)
    w.send('@Codex review this')
    assert not w.codex_sent and len(w.work) == 1
    row = w._agent_rows([])[-1]
    assert row.state == WORKING  # getting ready counts
    w.send('@Codex and this')  # joins the wait; not a second preparation
    assert len(w.work) == 1
    action, done = w.work.pop()
    action()
    assert w.actions[-1] == 'prepare'
    done(None, False)
    assert [t.split('\n\n')[-1] for _n, t, _r in w.codex_sent] == ['review this', 'and this']
    assert not w._agent_codex_waiting


def test_a_codex_member_that_cant_get_ready_gives_the_message_back(tmp_path):
    w = Window(tmp_path, codex_ready=False)
    w.reply_text.SetValue('half typed')
    w.send('@Codex review this')
    w.work.pop()[1]('Codex connection interrupted.', True)
    assert w.reply_text.value == 'review this\n\nhalf typed'
    assert w.reply_text.caret == len(w.reply_text.value)  # at the end, to type on
    saved = w.saved
    assert saved.paused and saved.stop_reason == "Couldn't send to Codex."
    assert ('codex', 'x1') not in w._agent_awaiting


def test_a_codex_send_that_fails_later_gives_the_message_back(tmp_path):
    w = Window(tmp_path)
    w.send('@Codex review this')
    _native, _text, on_result = w.codex_sent[-1]
    on_result('Codex could not confirm this send.', True)
    assert w.reply_text.value == 'review this'


def test_the_same_send_failure_again_adds_no_new_line(tmp_path):
    """#448: every later hand-off met the same refusal and noted it again."""
    w = Window(tmp_path)
    for _ in range(3):
        w.send('@Codex review this')
        w.codex_sent[-1][2]('Codex is still working on a turn in this chat.', True)
    notes = [n.text for n in w.saved.notes if n.text.startswith("Couldn't send")]
    assert notes == ["Couldn't send to Codex: Codex is still working on a turn in this chat."]
    w.send('@Codex review this')
    w.codex_sent[-1][2]('Codex connection interrupted.', True)   # a different one is noted
    assert w.saved.notes[-1].text == "Couldn't send to Codex: Codex connection interrupted."
    # Once a hand-off goes, the same refusal later is noted where it happens.
    w.send('@Codex review this')
    w.codex_sent[-1][2](False, None)
    w.send('@Codex review this')
    w.codex_sent[-1][2]('Codex connection interrupted.', True)
    assert [n.text for n in w.saved.notes].count(
        "Couldn't send to Codex: Codex connection interrupted.") == 2


def test_a_conversation_not_loaded_puts_a_failed_message_on_the_clipboard(tmp_path):
    w = Window(tmp_path, codex_ready=False)
    w.send('@Codex review this')
    w._open = None
    w.work.pop()[1]('Codex connection interrupted.', True)
    assert w.copied == ['review this']


def test_a_claude_member_that_cant_take_it(tmp_path):
    w = Window(tmp_path)
    w.claude_accepts = False
    assert not w.send('Build it.')
    assert ('claude', 'c1') not in w._agent_awaiting
    assert w.saved.notes[-1].text == "Couldn't send to Claude."


def test_a_gone_member_chat_is_said(tmp_path):
    w = Window(tmp_path)
    del w.records[('claude', 'c1')]
    assert not w.send('Build it.')
    assert w.feedback[-1] == "Claude's chat is gone. Nothing was sent to it."


def test_stop_stops_running_members_and_the_relay(tmp_path):
    from thechatplace.providers.codex_runtime import CodexChatState
    w = Window(tmp_path, mode=MODE_AUTO, auto_setting=True)
    runner = SimpleNamespace(cancelled=False)
    runner.cancel = lambda: setattr(runner, 'cancelled', True)
    w._runners['c1'] = runner
    stopped = []
    w._stop_codex_owned = lambda info, take_back=None: stopped.append(info.cli_session_id)
    w._codex_states['codex:x1'] = CodexChatState('x1', 'working', 't', 'inProgress')
    w.send('Build it.')
    w._agent_stop(w._open)
    assert runner.cancelled and stopped == ['x1']
    assert not w._agent_awaiting
    assert w.saved.paused and w.saved.stop_reason == 'Stopped.'
    assert w.feedback[-1] == 'Stopping Claude and Codex. The relay is stopped.'
    # The stopped turn ending is not relayed or called a failure.
    w._agent_turn_ended('claude', 'c1', '', True)
    assert w.saved.stop_reason == 'Stopped.'


def test_status_ends_what_a_member_asks_once(tmp_path):
    """"Claude is waiting for you: Claude asks: Which test?." had a full
    stop after the question mark (0.6.7 bld12's acceptance test)."""
    from thechatplace.claude_cli import PermissionRequest
    w = Window(tmp_path, mode=MODE_AUTO, auto_setting=True)
    w._runners['c1'] = SimpleNamespace(elapsed=lambda: 75.0)
    w._pending['c1'] = [PermissionRequest('q1', 'AskUserQuestion', {'questions': [
        {'question': 'Which test should run on every push?'}]})]
    text = w._agent_status_text(w._open)
    assert ('Claude is waiting for you: Claude asks: Which test should run on every push? '
            'Codex is idle.') in text
    w._pending['c1'] = [PermissionRequest('r1', 'Bash', {'command': 'git push'})]
    assert ('Claude is waiting for you: Claude wants to run git push. Codex is idle.'
            in w._agent_status_text(w._open))


def test_status_says_who_is_doing_what_and_where_your_words_go(tmp_path):
    w = Window(tmp_path, mode=MODE_AUTO, auto_setting=True)
    w._runners['c1'] = SimpleNamespace(elapsed=lambda: 75.0)
    text = w._agent_status_text(w._open)
    assert text.startswith('Fix 247: Claude is working (1 minute 15 seconds). Codex is idle.')
    assert 'Hand-offs: automatic, 0 of 3 exchanges.' in text
    assert text.endswith('What you type goes to Claude.')
    w.speech.agent_auto_mode = False
    assert '(off in Settings, so you approve each hand-off)' in w._agent_status_text(w._open)
    assert w._agent_send_state(w._open) == 'Claude is working.'


def test_a_new_claude_chats_id_change_is_followed(tmp_path):
    w = Window(tmp_path)
    w.send('Build it.')
    w._agent_rename_member('claude', 'c1', 'c2')
    assert w.saved.members[0].native_id == 'c2'
    assert ('claude', 'c2') in w._agent_awaiting
    w.records[('claude', 'c2')] = w.records.pop(('claude', 'c1'))
    w._agent_turn_ended('claude', 'c2', 'Built it.', False)
    assert w.saved.pending.text == 'Built it.'


def test_a_rename_that_cant_be_saved_says_why_without_file_paths(tmp_path, monkeypatch):
    w = Window(tmp_path, mode=MODE_AUTO, auto_setting=True)

    def refused(conversation):
        raise PermissionError(13, 'Access is denied', 'C:\\data\\agents-x1.tmp')
    monkeypatch.setattr(w.agents, 'put', refused)
    assert w._agent_rename(w._open, 'New name') == (
        "Couldn't save the agent conversation: Access is denied")


def test_rename_and_properties(tmp_path):
    w = Window(tmp_path, mode=MODE_AUTO, auto_setting=True)
    assert w._agent_rename(w._open, '  Fix   248 ') == ''
    assert w.saved.title == 'Fix 248'
    lines = w._agent_properties(w._open)
    assert lines[:4] == ['Title: Fix 248', 'Kind: agent conversation', 'Hand-offs: automatic',
                         'Turn limit: 3 exchanges (0 so far)']
    assert 'Claude: Builder chat; role: Build' in lines
    assert 'Codex: Reviewer chat; role: Review' in lines
    # Each agent's settings, in the app's usual words (#885).
    assert 'Claude: the default model, the default effort' in lines
    assert "Codex: Codex's default, Codex's default effort" in lines


def test_the_mixin_never_answers_a_request(tmp_path):
    """Relayed words are only ever sent as a message: the mixin has no path
    to a member's permission or question answers."""
    import inspect
    from thechatplace.ui import agent_chats
    source = inspect.getsource(agent_chats)
    for forbidden in ('_apply_answer', 'respond(', "'answer'", '"answer"', 'allow_response'):
        assert forbidden not in source


# -- found in review --------------------------------------------------------------------


def test_a_reply_given_before_background_work_is_the_one_handed_on(tmp_path):
    w = Window(tmp_path)
    w.send('Build it.')
    w._agent_answered('claude', 'c1', 'Built it; the tests run in the background.')
    w._agent_turn_ended('claude', 'c1', '', False)  # the turn ends later with no text
    assert w.saved.pending.text == 'Built it; the tests run in the background.'
    assert not w.saved.paused


def test_conversation_rows_take_their_place_in_the_list(tmp_path):
    from thechatplace.sessions import OWN, SessionInfo
    w = Window(tmp_path)
    old = SessionInfo(OWN, 'own:old', 'Old chat', '/w', 'old', last_activity_ms=1)
    rows = w._agent_rows([old])
    assert [r.title for r in rows] == ['Fix 247', 'Old chat']  # newest first


def test_stop_stops_a_codex_send_in_flight_and_takes_back_claudes_queue(tmp_path):
    w = Window(tmp_path)
    stopped = []
    w._stop_codex_owned = lambda info, take_back=None: stopped.append(info.cli_session_id)
    runner = SimpleNamespace(cancel=lambda: None)
    w._runners['c1'] = runner
    w._queued['c1'] = [agents.SETUP_START + '\nsetup\n' + agents.SETUP_END + '\n\nQueued words']
    w._codex_send_pending['codex:x1'] = 1
    w._agent_stop(w._open)
    assert stopped == ['x1']
    assert w.reply_text.value == 'Queued words'
    assert w.reply_text.caret == len(w.reply_text.value)  # at the end, to type on
    assert w.feedback[-1].endswith("A message that hadn't gone yet is back in the reply box.")


def test_stop_ends_a_waiting_reply(tmp_path):
    w = Window(tmp_path)
    w.send('Build it.')
    w._agent_turn_ended('claude', 'c1', 'Built it.', False)
    w._agent_stop(w._open)
    assert w.saved.pending is None
    assert w.feedback[-1].endswith("The waiting reply wasn't passed on.")


@pytest.mark.parametrize(("express_open", "sessions_focused", "refocus"), [
    (True, False, False), (True, True, True), (False, True, True)])
def test_deleting_a_conversation_forgets_what_waits_for_codex(
        tmp_path, monkeypatch, express_open, sessions_focused, refocus):
    from thechatplace.ui import agent_chats
    w = Window(tmp_path, codex_ready=False)
    from thechatplace.ui.express import ExpressView
    w._express_open = express_open
    w.session_list = object()
    monkeypatch.setattr(agent_chats.wx.Window, "FindFocus",
                        lambda: w.session_list if sessions_focused else None)
    w._express_command_target = lambda: ExpressView._express_command_target(w)
    left = []
    w._leave_list = lambda info, **how: left.append(how)
    w._agent_members_back = lambda info: None
    monkeypatch.setattr(agent_chats.wx, 'MessageBox', lambda *a, **k: agent_chats.wx.YES)
    w.send('@Codex review this')
    w._agent_delete(w._open)
    assert left == [dict(refocus=refocus, deleted=True)]
    action, done = w.work.pop()
    done(None, False)
    assert w.codex_sent == []
    assert w.agents.all() == []


def test_a_failed_first_send_sends_the_setup_again_next_time(tmp_path):
    w = Window(tmp_path, codex_ready=False)
    w.send('@Codex review this')
    w.work.pop()[1]('Codex connection interrupted.', True)
    assert 1 not in w.saved.briefed
    w.codex_ready = True
    w.send('@Codex review this')
    assert w.codex_sent[-1][1].startswith(agents.SETUP_START)


def test_a_failed_first_claude_turn_sends_the_setup_again(tmp_path):
    w = Window(tmp_path)
    w.send('Build it.')
    w._agent_turn_ended('claude', 'c1', 'Not signed in', True, detail='Claude Code is not signed in.')
    assert 0 not in w.saved.briefed
    assert w.said[-1] == ("Fix 247: Claude's turn failed. Claude Code is not signed in. "
                          "The relay stopped.")
    w.send('@Claude try again')
    assert w.claude_sent[-1][1].startswith(agents.SETUP_START)


def test_a_good_first_turn_keeps_the_setup_sent(tmp_path):
    w = Window(tmp_path)
    w.send('Build it.')
    w._agent_turn_ended('claude', 'c1', 'Built.', False)
    w._agent_turn_ended('claude', 'c1', 'oops', True)  # a later failure, not awaited
    assert 0 in w.saved.briefed


def test_typing_to_the_agent_a_reply_waits_for_sends_the_reply_too(tmp_path):
    w = Window(tmp_path)
    w.send('Build it.')
    w._agent_turn_ended('claude', 'c1', 'Built v1.', False)
    w.send('Also check performance.')
    sent = w.codex_sent[-1][1]
    assert sent.endswith('From Claude (agent conversation "Fix 247"):\n\nBuilt v1.\n\n'
                         'The user adds:\n\nAlso check performance.')
    assert w.saved.pending is None
    assert w.feedback[-1] == "Sent Claude's reply and your message to Codex."
    assert not w.saved.notes


def test_refused_tools_are_said_and_pause_automatic_mode(tmp_path):
    w = Window(tmp_path, mode=MODE_AUTO, auto_setting=True)
    w.send('Build it.')
    w._agent_turn_ended('claude', 'c1', 'Built it, but could not push.', False,
                        detail='1 tool was refused: Bash')
    assert not w.codex_sent
    assert w.saved.stop_reason == 'Paused: 1 tool was refused: Bash'
    assert '1 tool was refused: Bash' in w.said[-1]


def test_done_finishes_without_leaving_the_row_needing_you(tmp_path):
    w = Window(tmp_path)
    w.send('Build it.')
    w._agent_spoke[w.cid] = {1}  # Codex has had its say since
    w._agent_turn_ended('claude', 'c1', 'Finished.\nDONE', False)
    saved = w.saved
    # The last reply can still go on, but the row doesn't need you for it.
    assert saved.pending == Pending(0, 1, 'Finished.\nDONE', finished=True) and saved.paused
    row = agents.rows([], [saved])[-1]
    assert row.state != NEEDS_YOU
    assert row.detail == "finished; Claude's last reply can go to Codex"
    assert w.notified[-1][2] is False
    assert w._agent_send_state(w._open) == ('Claude said the work is done. '
                                            + key_name('Ctrl+Shift+E')
                                            + " hands Claude's last reply to Codex.")


def test_the_status_line_says_when_a_member_waits_for_you(tmp_path):
    from thechatplace.providers.codex_runtime import CodexChatState
    w = Window(tmp_path)
    w._pending['c1'] = [object()]
    assert w._agent_send_state(w._open) == 'Claude is waiting for you. ' + key_name('Ctrl+Shift+A') + ' answers.'
    w._pending.clear()
    w._codex_states['codex:x1'] = CodexChatState('x1', 'needs_you', 't', 'inProgress',
                                                 requests=(object(),))
    assert w._agent_send_state(w._open) == 'Codex is waiting for you. ' + key_name('Ctrl+Shift+A') + ' answers.'


def test_a_hand_off_whose_reply_changed_meanwhile_sends_nothing(tmp_path, monkeypatch):
    from thechatplace.ui import agent_chats
    w = Window(tmp_path)
    w.send('Build it.')
    w._agent_turn_ended('claude', 'c1', 'Built v1.', False)

    class Dialog:
        def __init__(self, parent, source, choices, text, check, title=''):
            self.chosen = (0, text)
            # A newer reply arrives while the dialog is open.
            conversation = w.agents.get(w.cid)
            conversation.pending = Pending(0, 1, 'Built v2.')
            w.agents.put(conversation)

        def ShowModal(self):
            return agent_chats.wx.ID_OK

        def Destroy(self):
            pass
    monkeypatch.setattr(agent_chats, 'RelayDialog', Dialog)
    sent_before = len(w.codex_sent)
    w.on_agent_hand_off()
    assert len(w.codex_sent) == sent_before
    assert w.saved.pending.text == 'Built v2.'
    assert w.feedback[-1].startswith('The waiting reply changed while the dialog was open.')


def test_a_message_given_back_unsent_ends_the_wait(tmp_path):
    w = Window(tmp_path)
    w.send('@Codex review')
    w._agent_unsent('codex', 'x1')
    assert ('codex', 'x1') not in w._agent_awaiting
    assert w.saved.stop_reason == "Codex didn't take the message."


def test_quitting_counts_a_message_waiting_for_a_codex_member(tmp_path):
    from thechatplace.ui.main_frame import MainFrame
    w = Window(tmp_path, codex_ready=False)
    w._relay_waiting, w._drafts, w._codex_drafts = {}, {}, {}
    w._save_draft = lambda: None
    w._running_codex_keys = lambda: set()
    assert MainFrame._active_owned_turn_count(w) == 0 and not MainFrame._unsent_text(w)
    w.send('@Codex review this')
    assert MainFrame._active_owned_turn_count(w) == 1
    assert MainFrame._unsent_text(w)
    assert w._agent_waiting_names() == ['Codex in Fix 247']


def test_opening_or_renaming_doesnt_move_a_conversation_up(tmp_path):
    w = Window(tmp_path)
    before = w.saved.last_activity_ms
    import time
    time.sleep(0.01)
    w._agent_rename(w._open, 'New name')
    assert w.saved.last_activity_ms == before
    w.send('Hello')
    assert w.saved.last_activity_ms > before



# -- found in the second review -------------------------------------------------------------


def test_a_background_reply_goes_through_the_conversation_at_once(tmp_path):
    w = Window(tmp_path, mode=MODE_AUTO, auto_setting=True)
    w.send('Build it.')
    w._agent_answered('claude', 'c1', 'Built; the server keeps running.')
    assert w.codex_sent[-1][1].endswith('Built; the server keeps running.')  # handed on now
    w._agent_turn_ended('claude', 'c1', '', False)  # the turn's real end, an hour later
    assert len(w.codex_sent) == 1 and not w.saved.paused


def test_tools_refused_before_background_work_pause_automatic_mode(tmp_path):
    w = Window(tmp_path, mode=MODE_AUTO, auto_setting=True)
    w.send('Build it.')
    w._agent_answered('claude', 'c1', 'Built.', detail='1 tool was refused: Bash')
    assert not w.codex_sent
    assert w.saved.stop_reason == 'Paused: 1 tool was refused: Bash'


def test_text_you_queued_yourself_isnt_the_conversations(tmp_path):
    w = Window(tmp_path)
    w.send('@Codex review')
    w._agent_unsent('codex', 'x1', ('Something you typed in the Codex chat',))
    assert ('codex', 'x1') in w._agent_awaiting and not w.saved.paused
    sent = w._agent_last_sent[('codex', 'x1')]
    w._agent_unsent('codex', 'x1', (sent,))
    assert ('codex', 'x1') not in w._agent_awaiting


def test_a_message_that_never_reached_claude_comes_back_to_the_conversation(tmp_path):
    w = Window(tmp_path)
    w.reply_text.SetValue('typed since')
    w.send('Build it.')
    sent = w.claude_sent[-1][1]
    assert w._agent_take_unsent('claude', 'c1', sent)
    assert w.reply_text.value == 'Build it.\n\ntyped since'
    assert w.reply_text.caret == len(w.reply_text.value)  # at the end, to type on
    assert not w._agent_take_unsent('claude', 'nobody', 'x')


def test_a_new_ids_state_follows_it(tmp_path):
    w = Window(tmp_path)
    w.send('Build it.')
    w._agent_rename_member('claude', 'c1', 'c2')
    assert ('claude', 'c2') in w._agent_unconfirmed and ('claude', 'c2') in w._agent_last_sent


def test_one_preparation_per_codex_member_and_nothing_left_after_stop(tmp_path):
    w = Window(tmp_path, codex_ready=False)
    w._stop_codex_owned = lambda info, take_back=None: None
    w.send('@Codex one')
    w._agent_stop(w._open)
    assert 'codex:x1' not in w._agent_codex_waiting
    w.send('@Codex two')  # the first preparation is still running
    assert len(w.work) == 1
    w.work.pop()[1](None, False)
    assert [t.split('\n\n')[-1] for _n, t, _r in w.codex_sent] == ['two']


@pytest.mark.parametrize('sandbox', ['read-only', 'workspace-write'])
@pytest.mark.parametrize('reviewer', ['user', 'auto_review'])
def test_new_codex_members_use_their_selected_permissions(tmp_path, sandbox, reviewer):
    w = Window(tmp_path)
    added, created = [], []
    w.store.add = added.append
    w._store_write = lambda method, *a, **k: method(*a, **k) or True
    w.refresh_sessions = lambda **k: None
    w._agent_open = lambda conversation: None

    def create(provider, folder, title, **options):
        assert provider == 'codex' and folder == str(tmp_path)
        created.append(options)
        return OwnSession(f'new-{len(created)}', title, folder, provider=provider,
                          provider_options={key: value for key, value in options.items()
                                            if value is not None})
    w.sessions.create_owned = create
    plan = SimpleNamespace(
        title='Pair', folder=str(tmp_path), mode='approve', turn_limit=6, message='',
        first=0, to_all=False,
        members=[SimpleNamespace(info=None, provider='codex', role='', permission=sandbox,
                                 approval_policy='on-request', approvals_reviewer=reviewer),
                 SimpleNamespace(info=None, provider='codex', role='', permission='read-only',
                                 approval_policy='on-request', approvals_reviewer='user')])
    w._agent_create(plan)
    while w.work:
        action, done = w.work.pop(0)
        done(action(), False)
    assert created == [
        {'sandbox': sandbox, 'approval_policy': 'on-request',
         'approvals_reviewer': reviewer if reviewer != 'user' else None},
        {'sandbox': 'read-only', 'approval_policy': 'on-request', 'approvals_reviewer': None}]
    expected = {'sandbox': sandbox, 'approval_policy': 'on-request'}
    if reviewer != 'user':
        expected['approvals_reviewer'] = reviewer
    assert [record.provider_options for record in added] == [
        expected, {'sandbox': 'read-only', 'approval_policy': 'on-request'}]
    made = next(c for c in w.agents.all() if c.title == 'Pair')
    assert [m.native_id for m in made.members] == ['new-1', 'new-2']


def test_a_failed_codex_member_leaves_no_unsaved_claude_chat(tmp_path):
    w = Window(tmp_path)
    w.store.add = lambda record: pytest.fail('nothing should be saved')
    w._store_write = lambda method, *a, **k: method(*a, **k) or True
    plan = SimpleNamespace(
        title='Pair', folder=str(tmp_path), mode='approve', turn_limit=6, message='Hello',
        first=0, to_all=False,
        members=[SimpleNamespace(info=None, provider='claude', role='', permission='auto'),
                 SimpleNamespace(info=None, provider='codex', role='', permission='read-only',
                                 approval_policy='on-request', approvals_reviewer='user')])
    w.sessions.create_owned = lambda *a, **k: None
    w._agent_create(plan)
    w.work.pop()[1]('Codex is not signed in.', True)
    assert w.copied == ['Hello']
    assert w.feedback[-1] == ("Couldn't start the Codex chat for the agent conversation, so it "
                              "wasn't started. Codex is not signed in. Your opening message is "
                              "copied to the clipboard.")


def test_a_claude_member_starts_with_the_tools_off_for_new_chats(tmp_path):
    w = Window(tmp_path)
    w.speech.mcp_off_for_new_chats = ['claude.ai Shop']
    added = []
    w.store.add = added.append
    w._store_write = lambda method, *a, **k: method(*a, **k) or True
    w.refresh_sessions = lambda **k: None
    w._agent_open = lambda conversation: None
    plan = SimpleNamespace(
        title='Pair', folder=str(tmp_path), mode='approve', turn_limit=6, message='',
        first=0, to_all=False,
        members=[SimpleNamespace(info=None, provider='claude', role='', permission='plan'),
                 SimpleNamespace(info=None, provider='claude', role='', permission='plan')])
    w._agent_create(plan)
    assert [r.disabled_mcp for r in added] == [['claude.ai Shop'], ['claude.ai Shop']]


# -- found in the final review -----------------------------------------------------------------


def test_queued_conversation_text_keeps_the_wait_after_a_background_answer(tmp_path):
    w = Window(tmp_path)
    w.send('Build it.')
    w._agent_answered('claude', 'c1', 'Built; tests run in the background.', more_queued=True)
    assert ('claude', 'c1') in w._agent_awaiting  # the queued follow-up's answer is awaited
    assert w.saved.pending is None
    w._agent_turn_ended('claude', 'c1', 'Also checked X.', False)
    assert w.saved.pending.text == 'Also checked X.'


def test_the_late_end_of_a_handled_turn_stays_quiet(tmp_path):
    w = Window(tmp_path)
    w.send('Build it.')
    w._agent_answered('claude', 'c1', 'Built.')
    assert ('claude', 'c1') not in w._agent_awaiting
    assert w._agent_quiet('claude', 'c1')  # its "finished" an hour later says nothing
    w._agent_turn_ended('claude', 'c1', '', False)
    assert not w._agent_quiet('claude', 'c1')


def test_a_message_that_cant_be_kept_anywhere_stays_with_the_member(tmp_path):
    w = Window(tmp_path)
    w.send('Build it.')
    w._open = None
    w._copy_text = lambda text: False
    assert not w._agent_take_unsent('claude', 'c1', w.claude_sent[-1][1])


def test_a_codex_message_given_back_goes_to_the_conversation(tmp_path):
    w = Window(tmp_path)
    w.send('@Codex review this')
    sent = w._agent_last_sent[('codex', 'x1')]
    left = w._agent_unsent('codex', 'x1', ('Mine', sent))
    assert left == ('Mine',)  # only your own text goes to the member chat's box
    assert w.reply_text.value == 'review this'
    assert w.saved.notes[-1].text == "Codex didn't take the message."



# -- a real conversation, 2026-10-22 ------------------------------------------------------------


def test_a_reviewers_findings_with_done_still_reach_the_builder(tmp_path):
    """Codex reviewed Claude's page and ended with its findings and DONE.
    Nothing went to Claude, which read Codex's session file to find them.
    Now the findings wait, and what you write to Claude takes them along."""
    w = Window(tmp_path)
    w.send('@Codex review the page')
    review = '1. Minor: make the transcript link self-contained.\n\nDONE'
    w._agent_turn_ended('codex', 'x1', review, False)
    # Claude hasn't spoken since you wrote, so the DONE doesn't end it: the
    # findings wait for Claude as any reply does.
    assert w.saved.pending.to_index == 0 and not w.saved.pending.finished
    w.send('@Claude see if codex replies')
    sent = w.claude_sent[-1][1]
    assert 'From Codex (agent conversation "Fix 247"):' in sent
    assert 'make the transcript link self-contained' in sent
    assert sent.endswith('The user adds:\n\nsee if codex replies')
    assert w.saved.pending is None


def test_addressing_by_name_and_a_comma(tmp_path):
    """"Codex, what is broken about your tools" went to Claude: only @
    addressed anyone. A name and a comma or colon does now."""
    w = Window(tmp_path)
    w.send('Codex, what is broken about your tools')
    assert w.codex_sent and not w.claude_sent
    assert w.codex_sent[-1][1].endswith('Codex, what is broken about your tools')



# -- found reviewing the DONE fix ---------------------------------------------------------------


def test_writing_to_the_agent_that_said_done_sets_its_reply_aside(tmp_path):
    """Claude said DONE; you carry on with Claude. Its old reply mustn't
    later ride along to Codex, or be offered by Ctrl+Shift+E."""
    w = Window(tmp_path, mode=MODE_AUTO, auto_setting=True)
    w.send('Build it.')
    w._agent_spoke[w.cid] = {1}  # Codex has had its say since
    w._agent_turn_ended('claude', 'c1', 'Finished v1.\nDONE', False)
    w.send('@Claude also add X')
    saved = w.saved
    assert saved.pending is None
    assert saved.notes[-1].text == "Claude's waiting reply was set aside: you wrote to Claude."
    w._agent_turn_ended('claude', 'c1', 'Added X.', False)  # goes across automatically
    assert w.codex_sent[-1][1].endswith('Added X.')
    w._agent_turn_ended('codex', 'x1', 'oops', True)
    w.send('@Codex try again')
    assert 'Finished v1.' not in w.codex_sent[-1][1]


def test_a_newer_reply_passed_on_clears_an_older_waiting_one(tmp_path):
    w = Window(tmp_path, mode=MODE_AUTO, auto_setting=True)
    w.send('Build it.')
    conversation = w.agents.get(w.cid)
    conversation.pending = Pending(1, 0, 'old', finished=True)
    w.agents.put(conversation)
    w._agent_turn_ended('claude', 'c1', 'Newer reply.', False)
    assert w.codex_sent[-1][1].endswith('Newer reply.')
    assert w.saved.pending is None


def test_the_status_line_after_the_relay_restarts(tmp_path):
    w = Window(tmp_path)
    w.send('@Codex review')
    w._agent_spoke[w.cid] = {0}  # Claude has had its say since
    w._agent_turn_ended('codex', 'x1', 'Fine.\nDONE', False)
    w._runners['c1'] = SimpleNamespace(elapsed=lambda: 1.0)  # Claude busy on something else
    assert w._agent_send_state(w._open) == 'Claude is working.'
    w._runners.clear()
    w._pending['c1'] = [object()]
    assert w._agent_send_state(w._open).startswith('Claude is waiting for you.')
    w._pending.clear()
    conversation = w.agents.get(w.cid)
    conversation.stop_reason = ''
    w.agents.put(conversation)
    assert w._agent_send_state(w._open) == (key_name('Ctrl+Shift+E')
                                            + " hands Codex's last reply to Claude.")


def test_repeating_keeps_the_last_reply_as_finished(tmp_path):
    w = Window(tmp_path, mode=MODE_AUTO, auto_setting=True)
    w.send('Build it.')
    w._agent_turn_ended('claude', 'c1', 'All good to me, thanks.', False)
    w._agent_turn_ended('codex', 'x1', 'All good to me, thanks!', False)
    assert w.saved.pending == Pending(1, 0, 'All good to me, thanks!', finished=True)


def test_stop_drops_a_finished_reply_and_says_so(tmp_path):
    w = Window(tmp_path)
    w.send('Build it.')
    w._agent_turn_ended('claude', 'c1', 'Done here.\nDONE', False)
    w._agent_stop(w._open)
    assert w.saved.pending is None
    assert w.feedback[-1].endswith("The waiting reply wasn't passed on.")


def test_at_all_takes_a_waiting_reply_along(tmp_path):
    w = Window(tmp_path)
    w.send('Build it.')
    w._agent_turn_ended('claude', 'c1', 'Built it.', False)
    w.send('@all status?')
    assert 'Built it.' in w.codex_sent[-1][1] and w.codex_sent[-1][1].endswith('status?')
    assert w.saved.pending is None
    assert not any('set aside' in n.text for n in w.saved.notes)


def test_a_failed_send_to_the_sender_keeps_the_waiting_reply(tmp_path):
    w = Window(tmp_path)
    w.send('Build it.')
    w._agent_turn_ended('claude', 'c1', 'Built it.', False)
    w.claude_accepts = False
    w.send('@Claude also add tests')
    assert w.saved.pending.text == 'Built it.'
    w.claude_accepts = True
    w.send('@Claude also add tests')
    assert w.saved.pending is None
    assert w.feedback[-1] == "Sent to Claude. Claude's waiting reply was set aside."



# -- phase 2's last pieces ------------------------------------------------------------------


def test_the_agents_only_thanking_each_other_stops_the_relay(tmp_path):
    w = Window(tmp_path, mode=MODE_AUTO, auto_setting=True)
    w.send('Build it.')
    w._agent_turn_ended('claude', 'c1', 'Thanks for the review, that all sounds good.', False)
    w._agent_turn_ended('codex', 'x1', 'Glad to help, nothing more from me.', False)
    assert w.saved.stop_reason == 'The agents were only thanking each other, so the relay stopped.'
    assert len(w.codex_sent) == 1 and len(w.claude_sent) == 1


def test_automatic_can_say_only_stops(tmp_path):
    w = Window(tmp_path, mode=MODE_AUTO, auto_setting=True)
    conversation = w.agents.get(w.cid)
    conversation.announce_each = False
    w.agents.put(conversation)
    w._status = lambda text: w.said.append('status: ' + text)
    w.send('Build it.')
    w._agent_turn_ended('claude', 'c1', 'Built v1.', False)
    assert w.said[-1].startswith('status: Claude in Fix 247 replied.')
    w._agent_turn_ended('codex', 'x1', 'All fine.\nDONE', False)
    assert not w.said[-1].startswith('status:')  # a stop is always said


def test_hand_offs_offers_automatic_saying_only_stops(tmp_path, monkeypatch):
    w = Window(tmp_path, auto_setting=True)
    w._selected_session = lambda: None
    w._ask_hand_offs = lambda conversation: ("stops", 3)
    w._agent_check_usage = lambda members, then: then()
    w.on_agent_mode()
    saved = w.saved
    assert saved.mode == MODE_AUTO and saved.turn_limit == 3 and saved.announce_each is False
    assert w.feedback[-1].endswith("you'll hear when it stops or needs you.")


def test_hand_offs_with_automatic_off_open_settings_on_that_setting(tmp_path):
    """Automatic is off in Settings: choosing it opens Settings on Agent
    conversations itself, not six Tab stops before it (#939's review)."""
    w = Window(tmp_path, auto_setting=False)
    w._selected_session = lambda: None
    w._ask_hand_offs = lambda conversation: ("settings", 6)
    opened = []
    w.on_settings = lambda **kwargs: opened.append(kwargs)
    w.on_agent_mode()
    assert opened == [{"focus": "agent_auto"}]


@pytest.mark.parametrize("mode, each, opens_on", [
    (MODE_APPROVE, True, "approve"), (MODE_AUTO, True, "each"), (MODE_AUTO, False, "stops")])
def test_hand_offs_opens_on_what_it_is_and_cancel_changes_nothing(tmp_path, monkeypatch, mode, each,
                                                                  opens_on):
    from thechatplace.ui import agent_chats
    w = Window(tmp_path, mode=mode, auto_setting=True)
    w._selected_session = lambda: None
    conversation = w.agents.get(w.cid)
    conversation.announce_each, conversation.turn_limit = each, 9
    w.agents.put(conversation)
    opened = []

    class Cancelled:
        choice, turn_limit = "stops", 2  # chosen, then Escape

        def __init__(self, parent, title, choice, turn_limit, auto_allowed):
            opened.append((choice, turn_limit, auto_allowed))

        def ShowModal(self):
            return agent_chats.wx.ID_CANCEL

        def Destroy(self):
            pass
    monkeypatch.setattr(agent_chats, "HandOffsDialog", Cancelled)
    said = len(w.feedback)
    w.on_agent_mode()
    assert opened == [(opens_on, 9, True)]
    assert (w.saved.mode, w.saved.announce_each, w.saved.turn_limit) == (mode, each, 9)
    assert len(w.feedback) == said


def test_automatic_asks_first_near_a_limit(tmp_path, monkeypatch):
    from thechatplace.ui import agent_chats
    w = Window(tmp_path, auto_setting=True)
    w._limits = {"status": "allowed_warning",
                 "rateLimits": [{"type": "five_hour", "utilization": 0.95}]}
    asked = []
    monkeypatch.setattr(agent_chats.wx, 'MessageBox',
                        lambda text, *a, **k: asked.append(text) or agent_chats.wx.NO)
    monkeypatch.setattr('thechatplace.usage.limit_warning', lambda limits: "You've used 95% of your 5-hour limit.")
    from thechatplace.providers.codex_usage import CodexUsageWarning
    # The shape they really come in: the text is said, not the object.
    w.sessions.usage_warnings = lambda info: [CodexUsageWarning(("codex", 1),
                                                                "Weekly limit 91% used.")]
    ran = []
    w._agent_check_usage(w.saved.members, lambda: ran.append(True))
    action, done = w.work.pop()
    done(action(), False)
    assert asked and "Claude: You've used 95% of your 5-hour limit." in asked[0]
    assert "Codex: Weekly limit 91% used." in asked[0]
    assert not ran and w.feedback[-1] == "Automatic hand-offs weren't turned on."


def test_conversation_usage_lists_each_member(tmp_path, monkeypatch):
    from types import SimpleNamespace as NS
    from thechatplace.ui import dialogs
    w = Window(tmp_path)
    w._limits, w._windows, w._model_windows = None, {}, {}
    w._copy_usage = lambda text, one: None
    transcript = NS(context_tokens=50000, model="claude-opus-5-5")
    w.sessions.open_reader = lambda info: NS(refresh=lambda: True, transcript=transcript)
    w.sessions.usage_lines = lambda info: ["Context 10% full.", "Weekly limit 20% used."]
    shown = []
    w._modal = lambda dialog: shown.append(dialog)
    monkeypatch.setattr(dialogs, 'UsageDialog', lambda parent, lines, copy: lines)
    w.on_agent_usage()
    action, done = w.work.pop()
    done(action(), False)
    lines = shown[-1]
    assert lines[0].startswith('Claude (Builder chat): Context')
    assert lines[1:3] == ['Codex (Reviewer chat): Context 10% full.',
                          'Codex (Reviewer chat): Weekly limit 20% used.']
    assert lines[-1].startswith('Claude plan: Usage limits: not known')



def test_a_new_conversation_answered_no_starts_approving_each(tmp_path, monkeypatch):
    """Both chats new: Claude's known limits are still checked, and No
    starts the conversation approving each hand-off rather than losing it."""
    from thechatplace.ui import agent_chats
    w = Window(tmp_path, auto_setting=True)
    w._limits = {}
    monkeypatch.setattr(agent_chats.wx, 'MessageBox', lambda *a, **k: agent_chats.wx.NO)
    monkeypatch.setattr('thechatplace.usage.limit_warning', lambda limits: "95% used.")
    declined, ran = [], []
    members = [Member('claude', '', ''), Member('codex', '', '')]
    w._agent_check_usage(members, lambda: ran.append(True), declined=lambda: declined.append(1))
    assert w.said[-1] == 'status: Checking usage before automatic hand-offs.'
    w._agent_check_usage(members, lambda: ran.append(True))  # one check at a time
    assert w.feedback[-1] == "Still checking usage."
    action, done = w.work.pop()
    done(action(), False)
    assert declined == [1] and not ran


def test_the_usage_question_never_opens_over_a_dialog(tmp_path, monkeypatch):
    from thechatplace.ui import agent_chats
    w = Window(tmp_path, auto_setting=True)
    w._limits = {}
    monkeypatch.setattr(agent_chats.wx, 'MessageBox', lambda *a, **k: pytest.fail("asked"))
    monkeypatch.setattr('thechatplace.usage.limit_warning', lambda limits: "95% used.")
    w._modal_open = lambda: True
    ran = []
    w._agent_check_usage(w.saved.members, lambda: ran.append(True))
    action, done = w.work.pop()
    done(action(), False)
    assert not ran and w.feedback[-1].startswith("Automatic hand-offs weren't turned on")


def test_your_message_starts_the_thanks_check_afresh(tmp_path):
    """Thanks, then your new request, then a short polite reply to it: the
    relay carries on (the review's case)."""
    w = Window(tmp_path, mode=MODE_AUTO, auto_setting=True)
    w.send('Build it.')
    w._agent_turn_ended('claude', 'c1', 'Built v1.', False)
    w._agent_turn_ended('codex', 'x1', 'Thanks, looks good.', False)
    w.send('@Claude Now add docs')
    w._agent_turn_ended('claude', 'c1', 'Glad to help.', False)
    assert not w.saved.paused


def test_conversation_usage_lists_the_codex_account_once(tmp_path, monkeypatch):
    from types import SimpleNamespace as NS
    from thechatplace.ui import dialogs
    w = Window(tmp_path)
    second = Member('codex', 'x2', 'Codex 2', '')
    w.records[('codex', 'x2')] = OwnSession('x2', 'Second chat', '/work', provider='codex')
    conversation = w.agents.get(w.cid)
    conversation.members[0] = second
    w.agents.put(conversation)
    w._limits, w._windows, w._model_windows = None, {}, {}
    w._copy_usage = lambda text, one: None
    w.sessions.usage_lines = lambda info: ["Context 10% full.",
                                           "Codex account usage is shared across your chats.",
                                           "Weekly limit 20% used."]
    shown = []
    w._modal = lambda dialog: shown.append(dialog)
    monkeypatch.setattr(dialogs, 'UsageDialog', lambda parent, lines, copy: lines)
    w.on_agent_usage()
    action, done = w.work.pop()
    done(action(), False)
    assert shown[-1] == ['Codex 2 (Second chat): Context 10% full.',
                         'Codex (Reviewer chat): Context 10% full.',
                         'Codex account: Codex account usage is shared across your chats.',
                         'Codex account: Weekly limit 20% used.']


def test_conversation_usage_isnt_shown_once_you_move_on(tmp_path, monkeypatch):
    from thechatplace.ui import dialogs
    w = Window(tmp_path)
    w._limits, w._windows, w._model_windows = None, {}, {}
    w.sessions.usage_lines = lambda info: ["Context 10% full."]
    w.sessions.open_reader = lambda info: None
    w._modal = lambda dialog: pytest.fail("shown")
    monkeypatch.setattr(dialogs, 'UsageDialog', lambda parent, lines, copy: lines)
    w.on_agent_usage()
    action, done = w.work.pop()
    w._open = None
    done(action(), False)
    assert not w._agent_usage_busy


# -- phase 3 -------------------------------------------------------------------------------


def _three(w):
    """The window's conversation with a third agent, a second Claude chat."""
    w.records[('claude', 'c2')] = OwnSession('c2', 'Fact chat', '/work')
    conversation = w.agents.get(w.cid)
    conversation.members.append(Member('claude', 'c2', 'Claude 2', 'Check the facts'))
    w.agents.put(conversation)
    return conversation


def test_three_agents_hand_on_round_in_turn(tmp_path):
    w = Window(tmp_path, mode=MODE_AUTO, auto_setting=True)
    _three(w)
    w.turn_limit = 6
    w.send('Plan it.')
    w._agent_turn_ended('claude', 'c1', 'Plan v1.', False)
    assert w.codex_sent[-1][1].split('\n\n')[-1] == 'Plan v1.'
    w._agent_turn_ended('codex', 'x1', 'Codex notes.', False)
    assert [n for n, _t in w.claude_sent] == ['c1', 'c2']
    assert w.claude_sent[-1][1].endswith('Codex notes.')
    w._agent_turn_ended('claude', 'c2', 'Facts checked.', False)
    assert [n for n, _t in w.claude_sent][-1] == 'c1'


def test_three_agents_approve_mode_waits_for_the_next_in_turn(tmp_path):
    w = Window(tmp_path)
    _three(w)
    w.send('@Codex review it.')
    w._agent_turn_ended('codex', 'x1', 'One bug.', False)
    assert (w.saved.pending.from_index, w.saved.pending.to_index) == (1, 2)


def test_files_claude_edited_go_with_its_reply(tmp_path):
    w = Window(tmp_path, mode=MODE_AUTO, auto_setting=True)
    w.send('Build it.')
    w._agent_tool_used('claude', 'c1', 'C:/work/app.py')
    w._agent_tool_used('claude', 'c1', 'C:/work/app.py')
    w._agent_tool_used('claude', 'c1', '')
    w._agent_tool_used('codex', 'nobody', 'C:/work/other.py')  # not awaited
    w._agent_turn_ended('claude', 'c1', 'Built it.', False)
    sent = w.codex_sent[-1][1]
    assert sent.endswith('Built it.\n\nFiles Claude changed in that turn:\n- C:/work/app.py')
    assert w._agent_turn_files == {}


def test_files_codex_changed_wait_with_its_reply(tmp_path):
    w = Window(tmp_path)
    w.send('@Codex fix it.')
    w._agent_turn_ended('codex', 'x1', 'Fixed.', False, files=['src/a.py'])
    assert w.saved.pending.files == ('src/a.py',)
    w.send('Thanks, check it.')
    assert w.claude_sent[-1][1].split(agents.USER_ADDS)[0].endswith('- src/a.py')


def test_a_new_turn_starts_its_own_file_list(tmp_path):
    w = Window(tmp_path, mode=MODE_AUTO, auto_setting=True)
    w.send('Build it.')
    w._agent_tool_used('claude', 'c1', 'old.py')
    w._agent_stop(w._open)
    w.send('Build it again.')
    w._agent_turn_ended('claude', 'c1', 'Built.', False)
    assert 'old.py' not in w.codex_sent[-1][1]


def test_three_new_chats_are_named_apart(tmp_path):
    w = Window(tmp_path)
    w.records[('codex', 'x9')] = OwnSession('x9', 'Spare chat', '/work', provider='codex')
    added = []
    w.store.add = added.append
    w._store_write = lambda method, *a, **k: method(*a, **k) or True
    w.refresh_sessions = lambda **k: None
    w._agent_open = lambda conversation: None
    plan = SimpleNamespace(
        title='Pair', folder=str(tmp_path), mode='approve', turn_limit=6, message='',
        first=0, to_all=False,
        members=[SimpleNamespace(info=None, provider='claude', role='Build', permission='auto'),
                 SimpleNamespace(info=w.records[('codex', 'x9')].to_info(), provider='codex',
                                 role='Review', permission=''),
                 SimpleNamespace(info=None, provider='claude', role='Facts', permission='plan')])
    w._agent_create(plan)
    assert [r.title for r in added] == ['Pair: Claude 1', 'Pair: Claude 2']
    assert [r.permission_mode for r in added] == ['auto', 'plan']
    made = [c for c in w.agents.all() if c.title == 'Pair'][0]
    assert [m.name for m in made.members] == ['Claude 1', 'Codex', 'Claude 2']
    assert [m.role for m in made.members] == ['Build', 'Review', 'Facts']



def test_writing_to_the_third_agent_sets_a_waiting_reply_aside_and_says_so(tmp_path):
    """Claude's reply waits for Codex; you write to Claude 2 instead. It's
    set aside, with a note and said, not lost silently (review)."""
    w = Window(tmp_path)
    _three(w)
    w.send('Build it.')
    w._agent_turn_ended('claude', 'c1', 'Built v1.', False)
    assert (w.saved.pending.from_index, w.saved.pending.to_index) == (0, 1)
    w.send('@Claude 2 check the facts')
    assert w.saved.pending is None
    # Claude 2 missed it, so it went along ahead of your words.
    assert w.feedback[-1] == "Sent to Claude 2, with Claude's reply; it no longer waits for Codex."
    assert w.saved.notes[-1].text == ("Claude's reply went to Claude 2 with your message, "
                                      "not on to Codex.")


def test_codex_files_from_a_turn_with_more_queued_go_with_the_final_reply(tmp_path):
    w = Window(tmp_path, mode=MODE_AUTO, auto_setting=True)
    w.send('@Codex fix it.')
    w._agent_turn_ended('codex', 'x1', 'First part.', False, more_queued=True, files=['a.py'])
    w._agent_turn_ended('codex', 'x1', 'Fixed.', False, files=['b.py'])
    assert w.claude_sent[-1][1].endswith('- a.py\n- b.py')


def test_writing_mid_turn_keeps_what_the_turn_edited(tmp_path):
    w = Window(tmp_path, mode=MODE_AUTO, auto_setting=True)
    w.send('Build it.')
    w._agent_tool_used('claude', 'c1', 'early.py')
    w.send('@Claude also the docs')  # Claude is still working
    w._agent_tool_used('claude', 'c1', 'docs.md')
    w._agent_turn_ended('claude', 'c1', 'Built.', False)
    assert w.codex_sent[-1][1].endswith('- early.py\n- docs.md')


def test_claudes_own_plan_file_isnt_listed(tmp_path):
    w = Window(tmp_path, mode=MODE_AUTO, auto_setting=True)
    w.send('Plan it.')
    w._agent_tool_used('claude', 'c1', 'C:\\Users\\k\\.claude\\plans\\plan.md')
    w._agent_turn_ended('claude', 'c1', 'Here is the plan.', False)
    assert 'Files' not in w.codex_sent[-1][1]



# -- found in the bug bash with real models ---------------------------------------------------


def test_done_before_the_other_agent_has_spoken_goes_on(tmp_path):
    """Agents ended their first answer with DONE, and the relay stopped
    before the reviewer saw anything. DONE ends it only once the others have
    had their say since your message."""
    w = Window(tmp_path, mode=MODE_AUTO, auto_setting=True)
    w.send('Build it.')
    w._agent_turn_ended('claude', 'c1', 'Built and tested.\n\nDONE', False)
    assert w.codex_sent and w.codex_sent[-1][1].endswith('Built and tested.\n\nDONE')
    assert not w.saved.paused
    w._agent_turn_ended('codex', 'x1', 'Looks right.\n\nDONE', False)
    assert w.saved.stop_reason == 'Codex said the work is done.'
    # Your next message: everyone has their say again first.
    w.send('@Codex one more look at the tests')
    w._agent_turn_ended('codex', 'x1', 'Tests are fine.\n\nDONE', False)
    assert not w.saved.paused and w.claude_sent[-1][1].endswith('Tests are fine.\n\nDONE')


def test_an_approved_request_doesnt_pause_automatic_hand_offs(tmp_path):
    """A builder that runs its tests asks every turn; each approval paused
    the relay. An approval or an answered question lets it go on; a refusal
    pauses it."""
    w = Window(tmp_path, mode=MODE_AUTO, auto_setting=True)
    w.send('Build it.')
    w._agent_member_asked('claude', 'c1')
    w._agent_member_answered('claude', 'c1', True)
    w._agent_turn_ended('claude', 'c1', 'Built; tests pass.', False)
    assert w.codex_sent and not w.saved.paused
    w._agent_member_asked('codex', 'x1')
    w._agent_member_answered('codex', 'x1', False)
    w._agent_member_asked('codex', 'x1')
    w._agent_member_answered('codex', 'x1', True)  # one refusal is enough to pause
    w._agent_turn_ended('codex', 'x1', 'Reviewed.', False)
    assert w.saved.paused and w.saved.stop_reason == "Paused: something was refused during Codex's turn."
    # The next turn starts clean.
    w.send('@Claude carry on')
    w._agent_member_asked('claude', 'c1')
    w._agent_member_answered('claude', 'c1', True)
    w._agent_turn_ended('claude', 'c1', 'Carried on.', False)
    assert not w.saved.paused


def test_an_unanswered_request_still_pauses(tmp_path):
    w = Window(tmp_path, mode=MODE_AUTO, auto_setting=True)
    w.send('Build it.')
    w._agent_member_asked('claude', 'c1')  # cancelled, or answered elsewhere
    w._agent_turn_ended('claude', 'c1', 'Built.', False)
    assert w.saved.paused and not w.codex_sent


def test_after_stop_your_next_message_goes_to_the_agent_you_stopped(tmp_path):
    w = Window(tmp_path)
    w._runners['c1'] = SimpleNamespace(cancel=lambda: None, cancelled=False)
    w.send('Write a long story.')
    w._take_queued = lambda native: ''
    w._agent_stop(w._open)
    assert w.saved.next_index == 0
    w._runners.clear()
    w.send('Shorter, please.')
    assert len(w.claude_sent) == 2 and not w.codex_sent


def test_at_all_with_a_carried_reply_says_where_it_went(tmp_path):
    w = Window(tmp_path)
    w.send('Build it.')
    w._agent_turn_ended('claude', 'c1', 'Built v1.', False)
    w.send('@all say hello')
    assert w.feedback[-1] == "Sent to Claude and Codex, with Claude's reply to Codex."



# -- the review of the bug-bash fixes ---------------------------------------------------------


def test_a_refusal_doesnt_carry_into_the_next_queued_turn(tmp_path):
    w = Window(tmp_path, mode=MODE_AUTO, auto_setting=True)
    w.send('Build it.')
    w._agent_member_asked('claude', 'c1')
    w._agent_member_answered('claude', 'c1', False)
    w._agent_turn_ended('claude', 'c1', 'Part one.', False, more_queued=True)
    w._agent_member_asked('claude', 'c1')
    w._agent_member_answered('claude', 'c1', True)
    w._agent_turn_ended('claude', 'c1', 'Part two.', False)
    assert not w.saved.paused and w.codex_sent


def test_a_failed_send_leaves_your_next_message_for_that_agent(tmp_path):
    w = Window(tmp_path)
    w.send('@Codex check the tests')
    w._agent_send_failed(w.cid, 1, 'check the tests', 'Codex is not signed in.')
    assert w.saved.next_index == 1


def test_a_handed_on_reply_counts_as_its_senders_say(tmp_path, monkeypatch):
    from thechatplace.ui import agent_chats
    w = Window(tmp_path)
    w.send('Build it.')
    w._agent_spoke[w.cid] = {1}
    w._agent_turn_ended('claude', 'c1', 'Built.\nDONE', False)  # finished, waits for Codex
    w._agent_spoke.clear()  # as after a restart

    class Dialog:
        def __init__(self, *a, **k):
            self.chosen = None

        def ShowModal(self):
            self.chosen = (0, 'From Claude: Built.')
            return agent_chats.wx.ID_OK

        def Destroy(self):
            pass
    monkeypatch.setattr(agent_chats, 'RelayDialog', Dialog)
    w.on_agent_hand_off()
    w._agent_turn_ended('codex', 'x1', 'Agreed.\nDONE', False)
    assert w.saved.stop_reason == 'Codex said the work is done.'


def test_three_agents_catch_up_on_what_they_missed(tmp_path):
    """Claude 2 got Codex's review but never Claude 1's message saying what
    was built (bug bash). The reply it missed goes first, each its own row."""
    w = Window(tmp_path, mode=MODE_AUTO, auto_setting=True)
    _three(w)
    w.send('Build it.')
    w._agent_turn_ended('claude', 'c1', 'Built roman.py.', False)       # to Codex
    w._agent_turn_ended('codex', 'x1', 'No findings.', False)            # to Claude 2
    to_claude2 = w.claude_sent[-1][1]
    assert to_claude2.index('From Claude (agent conversation') < to_claude2.index(
        'From Codex (agent conversation')
    assert 'Built roman.py.' in to_claude2 and to_claude2.endswith('No findings.')
    w._agent_turn_ended('claude', 'c2', 'Tests pass.', False)            # to Claude 1
    to_claude1 = w.claude_sent[-1][1]
    assert 'No findings.' in to_claude1 and to_claude1.endswith('Tests pass.')
    assert 'Built roman.py.' not in to_claude1  # its own reply isn't sent back
    from thechatplace.transcript import ASSISTANT
    shown = agents.combine(w.saved, [
        [ChatMessage(ASSISTANT, 'Built roman.py.', '2026-10-22T10:00:01Z', 'a')],
        [ChatMessage(ASSISTANT, 'No findings.', '2026-10-22T10:00:03Z', 'b')],
        [ChatMessage(USER, to_claude2.partition(
        agents.SETUP_END)[2].strip(), '2026-10-22T10:00:05Z', 'u')]])
    assert [m.text for m in shown if m.kind == 'relay'] == [
        "Claude's earlier reply passed to Claude 2.", "Codex's reply passed to Claude 2."]


def test_two_agents_catch_up_on_a_queued_turns_first_reply(tmp_path):
    w = Window(tmp_path, mode=MODE_AUTO, auto_setting=True)
    w.send('Build it.')
    w._agent_turn_ended('claude', 'c1', 'First part done.', False, more_queued=True)
    w._agent_turn_ended('claude', 'c1', 'Second part done.', False)
    sent = w.codex_sent[-1][1]
    assert 'First part done.' in sent and sent.endswith('Second part done.')


def test_a_catch_up_that_didnt_go_is_kept(tmp_path):
    w = Window(tmp_path)
    _three(w)
    w._agent_unseen[(w.cid, 2)] = [agents.relay_text(w.saved, 0, 'Built it.', missed=True)]
    w.send('@Claude 2 check it')
    sent = w.claude_sent[-1][1].partition(agents.SETUP_END)[2].strip()
    assert sent.endswith(agents.USER_ADDS + 'check it')
    w._agent_send_failed(w.cid, 2, w.claude_sent[-1][1], 'failed')
    assert w.reply_text.GetValue() == 'check it'
    assert w._agent_unseen[(w.cid, 2)] == [agents.relay_text(w.saved, 0, 'Built it.',
                                                              missed=True)]



def test_a_reply_quoting_another_agents_message_stays_one_row():
    """Splitting at any "From X (agent conversation" line broke a reply that
    quoted one (second review): only the app's own missed-reply labels split."""
    conversation = agents.new_conversation('Fix 247', [Member('claude', 'c1', 'Claude', ''),
                                                       Member('codex', 'x1', 'Codex', '')])
    reply = ('You said earlier:\n\nFrom Codex (agent conversation "Fix 247"):\n\n'
             'rename x\n\nDone that.')
    from thechatplace.transcript import ASSISTANT
    shown = agents.combine(conversation, [
        [ChatMessage(ASSISTANT, reply, '2026-10-22T10:00:01Z', 'a')],
        [ChatMessage(USER, agents.relay_text(conversation, 0, reply), '2026-10-22T10:00:02Z', 'u')]])
    assert [m.text for m in shown if m.kind == 'relay'] == ["Claude's reply passed to Codex."]


def test_a_queued_turns_first_reply_reads_unchanged(tmp_path):
    from thechatplace.transcript import ASSISTANT
    w = Window(tmp_path, mode=MODE_AUTO, auto_setting=True)
    w.send('Build it.')
    w._agent_turn_ended('claude', 'c1', 'First part.', False, more_queued=True)
    w._agent_turn_ended('claude', 'c1', 'Second part.', False)
    sent = w.codex_sent[-1][1].partition(agents.SETUP_END)[2].strip()
    shown = agents.combine(w.saved, [
        [ChatMessage(ASSISTANT, 'First part.', '2026-10-22T10:00:01Z', 'a'),
         ChatMessage(USER, 'and more', '2026-10-22T10:00:02Z', 'q'),
         ChatMessage(ASSISTANT, 'Second part.', '2026-10-22T10:00:03Z', 'b')],
        [ChatMessage(USER, sent, '2026-10-22T10:00:04Z', 'u')]])
    assert [m.text for m in shown if m.kind == 'relay'][-2:] == [
        "Claude's earlier reply passed to Codex.", "Claude's reply passed to Codex."]


def test_stop_gives_back_your_words_and_keeps_the_missed_replies(tmp_path):
    w = Window(tmp_path)
    _three(w)
    missed = agents.relay_text(w.saved, 0, 'Built it.', missed=True)
    w._agent_unseen[(w.cid, 2)] = [missed]
    w._runners['c2'] = SimpleNamespace(cancel=lambda: None, cancelled=False)
    w.send('@Claude 2 check it')  # queued behind Claude 2's running turn
    queued = w.claude_sent[-1][1]
    w._take_queued = lambda native: queued if native == 'c2' else ''
    w._open = agents.rows([], [w.saved])[-1]
    w._agent_stop(w._open)
    assert 'check it' in w.reply_text.GetValue() and 'Built it.' not in w.reply_text.GetValue()
    assert w._agent_unseen[(w.cid, 2)] == [missed]


def test_writing_to_the_third_agent_who_missed_the_waiting_reply_says_it_went(tmp_path):
    w = Window(tmp_path)
    _three(w)
    w.send('Build it.')
    w._agent_turn_ended('claude', 'c1', 'Built v1.', False)  # waits for Codex; Claude 2 missed it
    w.send('@Claude 2 go')
    assert 'Built v1.' in w.claude_sent[-1][1]
    assert w.feedback[-1] == "Sent to Claude 2, with Claude's reply; it no longer waits for Codex."


def test_keep_planning_pauses_with_its_own_reason(tmp_path):
    w = Window(tmp_path, mode=MODE_AUTO, auto_setting=True)
    w.send('Plan it.')
    w._agent_member_asked('claude', 'c1')
    w._agent_member_answered('claude', 'c1', False, planning=True)
    w._agent_turn_ended('claude', 'c1', 'Revised plan.', False)
    assert w.saved.stop_reason == "Paused: Claude's plan isn't approved yet."


def test_a_plan_approved_but_not_started_pauses_saying_so(tmp_path):
    """#738: Approve, Don't Start is a deny underneath, but the plan is
    approved; the relay waits for you to say when to start."""
    w = Window(tmp_path, mode=MODE_AUTO, auto_setting=True)
    w.send('Plan it.')
    w._agent_member_asked('claude', 'c1')
    w._agent_member_answered('claude', 'c1', False, planning=True, held=True)
    w._agent_turn_ended('claude', 'c1', 'The plan is done.', False)
    assert w.saved.stop_reason == "Paused: Claude's plan is approved, but not to be started yet."
    # It doesn't carry over to a later turn.
    assert not w._agent_plan_held and not w._agent_planning
    # Keep Planning on a later plan in the same turn: the last answer counts.
    w = Window(tmp_path / 'again', mode=MODE_AUTO, auto_setting=True)
    w.send('Plan it.')
    w._agent_member_asked('claude', 'c1')
    w._agent_member_answered('claude', 'c1', False, planning=True, held=True)
    w._agent_member_answered('claude', 'c1', False, planning=True)
    w._agent_turn_ended('claude', 'c1', 'Revised plan.', False)
    assert w.saved.stop_reason == "Paused: Claude's plan isn't approved yet."



def test_a_missed_reply_quoting_another_agents_message_stays_whole(tmp_path):
    """Third review: a missed reply quoting a relay label was cut in two.
    Missed replies end with a line only the app writes."""
    from thechatplace.transcript import ASSISTANT
    w = Window(tmp_path, mode=MODE_AUTO, auto_setting=True)
    _three(w)
    quoting = ('I read your note:\n\nFrom Codex (agent conversation "Fix 247"):\n\n'
               'rename x\n\nRenamed.')
    w.send('Build it.')
    w._agent_turn_ended('claude', 'c1', quoting, False)      # to Codex; Claude 2 misses it
    w._agent_turn_ended('codex', 'x1', 'Reviewed.', False)   # to Claude 2, missed reply first
    sent = w.claude_sent[-1][1].partition(agents.SETUP_END)[2].strip()
    missed, rest = agents.split_missed(w.saved, sent)
    assert len(missed) == 1 and 'Renamed.' in missed[0]
    assert rest.startswith('From Codex (agent conversation "Fix 247"):') and rest.endswith('Reviewed.')
    shown = agents.combine(w.saved, [
        [ChatMessage(ASSISTANT, quoting, '2026-10-22T10:00:01Z', 'a')],
        [ChatMessage(ASSISTANT, 'Reviewed.', '2026-10-22T10:00:03Z', 'b')],
        [ChatMessage(USER, sent, '2026-10-22T10:00:05Z', 'u')]])
    relays = [m.text for m in shown if m.kind == 'relay' and 'Claude 2' in m.text]
    assert relays == ["Claude's earlier reply passed to Claude 2.",
                      "Codex's reply passed to Claude 2."]


def test_a_hand_off_that_doesnt_go_keeps_the_missed_replies(tmp_path, monkeypatch):
    from thechatplace.ui import agent_chats
    w = Window(tmp_path)
    _three(w)
    w.send('Build it.')
    w._agent_turn_ended('claude', 'c1', 'Built.', False)      # waits for Codex
    missed = agents.relay_text(w.saved, 2, 'Facts fine.', missed=True)
    w._agent_unseen[(w.cid, 1)] = [missed]

    class Dialog:
        def __init__(self, parent, source_title, labels, text, check, **k):
            assert text.startswith(missed)  # shown to read and change
            self.chosen = None

        def ShowModal(self):
            conversation = w.agents.get(w.cid)
            conversation.pending = None    # it went meanwhile
            w.agents.put(conversation)
            self.chosen = (0, 'edited')
            return agent_chats.wx.ID_OK

        def Destroy(self):
            pass
    monkeypatch.setattr(agent_chats, 'RelayDialog', Dialog)
    w.on_agent_hand_off()
    assert w._agent_unseen[(w.cid, 1)] == [missed]


# -- Copilot members (#369) ------------------------------------------------------------------


def _with_copilot(w, index=1):
    """Make member ``index`` a Copilot chat, as one started here."""
    w.records[('copilot', 'p1')] = OwnSession('p1', 'Pilot chat', '/work', provider='copilot')
    conversation = w.agents.get(w.cid)
    conversation.members[index] = Member('copilot', 'p1', 'Copilot', 'Review')
    w.agents.remove(w.cid)
    w.agents.add(conversation)
    return conversation


def test_a_copilot_member_is_sent_to_through_its_runtime(tmp_path):
    w = Window(tmp_path)
    _with_copilot(w)
    w.send('@Copilot review this')
    native, text, _on_result = w.codex_sent[-1]
    assert native == 'p1' and text.startswith(agents.SETUP_START)
    assert text.endswith('review this') and not w.claude_sent
    assert w._agent_awaiting[('copilot', 'p1')] == (w.cid, True)
    # Its reply goes on to Claude, as a Codex member's would.
    w._agent_turn_ended('copilot', 'p1', 'One bug in a.py.', False, files=('C:/w/a.py',))
    pending = w.saved.pending
    assert pending.text == 'One bug in a.py.' and pending.files == ('C:/w/a.py',)
    assert 'Copilot' in agents.relay_text(w.saved, pending.from_index, pending.text, pending.files)


def test_a_copilot_member_that_isnt_ready_is_got_ready_first(tmp_path):
    w = Window(tmp_path, codex_ready=False)
    _with_copilot(w)
    w.send('@Copilot review this')
    assert not w.codex_sent and 'copilot:p1' in w._agent_codex_waiting
    assert w._agent_send_state(w._open) == 'Copilot is working.'
    assert 'Copilot is getting ready.' in w._agent_status_text(w._open)
    action, done = w.work.pop()
    action()
    assert w.actions[-1] == 'prepare'
    done(None, False)
    assert w.codex_sent[-1][0] == 'p1'


def test_stop_takes_back_what_was_waiting_for_a_copilot_member(tmp_path):
    from thechatplace.providers.copilot_runtime import CopilotChatState
    w = Window(tmp_path)
    _with_copilot(w)
    calls = []
    w._stop_codex_owned = lambda info, take_back=None: calls.append((info.key, take_back))
    w._codex_states['copilot:p1'] = CopilotChatState('p1', WORKING, '1', 'inProgress')
    w.send('@Copilot review this')
    w.send('@Copilot and this too')  # queued behind the first
    waiting = w._agent_last_sent[('copilot', 'p1')]
    w.send('@Copilot later')
    later = w._agent_last_sent[('copilot', 'p1')]
    w._agent_stop(w._open)
    assert [key for key, _take in calls] == ['copilot:p1']
    assert w.feedback[-1] == 'Stopping Copilot. The relay is stopped.'
    # Copilot's Stop gives back a message that was still waiting: the
    # conversation's goes in its reply box, without the setup.
    assert calls[0][1]((waiting,)) == ()
    assert w.reply_text.GetValue() == 'and this too'
    assert w.reply_text.caret == len(w.reply_text.value)  # at the end, to type on
    w._open = SimpleNamespace(key='elsewhere')  # not loaded: the clipboard
    assert calls[0][1]((later,)) == () and w.copied[-1] == 'later'


def test_a_new_copilot_member_is_made_with_nothing_to_choose(tmp_path):
    w = Window(tmp_path)
    added, created = [], []
    w.store.add = added.append
    w._store_write = lambda method, *a, **k: method(*a, **k) or True
    w._agent_open = lambda conversation: None

    def create(provider, folder, title, **options):
        created.append((provider, title, options))
        return OwnSession('new-p', title, folder, provider=provider)
    w.sessions.create_owned = create
    plan = SimpleNamespace(
        title='Pair', folder=str(tmp_path), mode='approve', turn_limit=6, message='',
        first=0, to_all=False,
        members=[SimpleNamespace(info=None, provider='claude', role='', permission='plan'),
                 SimpleNamespace(info=None, provider='copilot', role='', permission='',
                                 approval_policy='on-request', approvals_reviewer='user')])
    w._agent_create(plan)
    assert w.feedback[-1] == 'Starting the Copilot chat for the agent conversation.'
    while w.work:
        action, done = w.work.pop(0)
        done(action(), False)
    # Agent mode asked for, whatever Copilot's own default (#424).
    from thechatplace.providers.copilot_runtime import AGENT_MODE
    assert created == [('copilot', 'Pair: Copilot', {'copilot_mode': AGENT_MODE})]
    made = next(c for c in w.agents.all() if c.title == 'Pair')
    assert [(m.provider, m.name) for m in made.members] == [('claude', 'Claude'),
                                                            ('copilot', 'Copilot')]


def test_a_copilot_member_that_cant_be_made_says_so(tmp_path):
    w = Window(tmp_path)
    w._store_write = lambda method, *a, **k: True
    w.sessions.create_owned = lambda *a, **k: None
    plan = SimpleNamespace(
        title='Pair', folder=str(tmp_path), mode='approve', turn_limit=6, message='',
        first=0, to_all=False,
        members=[SimpleNamespace(info=None, provider='copilot', role='', permission=''),
                 SimpleNamespace(info=None, provider='claude', role='', permission='plan')])
    w._agent_create(plan)
    action, done = w.work.pop()
    done(None, True)
    assert w.feedback[-1] == ("Couldn't start the Copilot chat for the agent conversation, so it "
                              "wasn't started. Check Copilot sign-in.")


def test_conversation_usage_lists_copilots_account_limits_once(tmp_path, monkeypatch):
    from thechatplace.ui import dialogs
    w = Window(tmp_path)
    _with_copilot(w)
    w._limits, w._windows, w._model_windows = None, {}, {}
    w._copy_usage = lambda text, one: None
    w.sessions.usage_lines = lambda info: [
        "Context 10% full.", "Premium requests used in this chat: 3.",
        "Copilot account usage is shared across your chats.",
        "Chat messages: 2% used (3 of 200); 98% remaining."]
    w._agent_member_info = lambda m: SimpleNamespace(title=w.records[m.identity].title,
                                                     cli_session_id=m.native_id)
    w.sessions.open_reader = lambda info: None
    shown = []
    w._modal = lambda dialog: shown.append(dialog)
    monkeypatch.setattr(dialogs, 'UsageDialog', lambda parent, lines, copy: lines)
    w.on_agent_usage()
    action, done = w.work.pop()
    done(action(), False)
    lines = shown[-1]
    assert lines[0].startswith('Claude (Builder chat): Context')
    assert lines[1:5] == [
        'Copilot (Pilot chat): Context 10% full.',
        'Copilot (Pilot chat): Premium requests used in this chat: 3.',
        "Copilot account: Copilot account usage is shared across your chats.",
        "Copilot account: Chat messages: 2% used (3 of 200); 98% remaining."]
    assert all(line.startswith('Claude plan: ') for line in lines[5:])


def test_stop_leaves_what_you_queued_in_the_copilot_chat_yourself(tmp_path):
    from thechatplace.providers.copilot_runtime import CopilotChatState
    w = Window(tmp_path)
    _with_copilot(w)
    calls = []
    w._stop_codex_owned = lambda info, take_back=None: calls.append(take_back)
    w._codex_states['copilot:p1'] = CopilotChatState('p1', WORKING, '1', 'inProgress')
    w.send('@Copilot review this')
    ours = w._agent_last_sent[('copilot', 'p1')]
    w._agent_stop(w._open)
    # Yours goes back to the Copilot chat's own reply box; the
    # conversation's to the conversation.
    assert calls[0](('also check X', ours)) == ('also check X',)
    assert w.reply_text.GetValue() == 'review this'
    assert w.reply_text.caret == len(w.reply_text.value)  # at the end, to type on


def test_stop_reaches_a_copilot_member_the_window_thinks_is_idle(tmp_path):
    """The window's state lags Copilot's runtime (Kelly, #372): a member the
    conversation is waiting on is stopped even when it looks idle."""
    from thechatplace.providers.copilot_runtime import CopilotChatState
    w = Window(tmp_path)
    _with_copilot(w)
    stopped = []
    w._stop_codex_owned = lambda info, take_back=None: stopped.append(info.key)
    w.send('@Copilot review this')
    w._codex_states['copilot:p1'] = CopilotChatState('p1', 'idle', '1', 'completed')
    w._agent_stop(w._open)
    assert stopped == ['copilot:p1']
    # Not waited on and idle: nothing to stop.
    stopped.clear()
    w._agent_stop(w._open)
    assert stopped == []


def test_a_message_copilot_gives_back_after_stop_goes_to_the_conversation(tmp_path):
    """Stopped just as the conversation's next message was starting: Stop no
    longer awaits the member, and the runtime gives the message back as
    unsent. It goes back to the conversation, not the member chat's draft
    (#412 review)."""
    from thechatplace.providers.copilot_runtime import CopilotChatState
    w = Window(tmp_path)
    _with_copilot(w)
    w._stop_codex_owned = lambda info, take_back=None: None
    w._codex_states['copilot:p1'] = CopilotChatState('p1', WORKING, '1', 'inProgress')
    w.send('@Copilot review this')
    ours = w._agent_last_sent[('copilot', 'p1')]
    w._agent_stop(w._open)
    assert ('copilot', 'p1') not in w._agent_awaiting
    assert w._agent_unsent('copilot', 'p1', ('mine', ours)) == ('mine',)
    assert w.reply_text.GetValue() == 'review this'


def test_a_taken_back_first_message_sends_the_setup_again(tmp_path):
    """The first message carries the setup: taken back by Stop, it never
    reached the member, so the next message carries it again."""
    from thechatplace.providers.copilot_runtime import CopilotChatState
    w = Window(tmp_path)
    _with_copilot(w)
    calls = []
    w._stop_codex_owned = lambda info, take_back=None: calls.append(take_back)
    w._codex_states['copilot:p1'] = CopilotChatState('p1', WORKING, '1', 'inProgress')
    w.send('@Copilot review this')
    first = w._agent_last_sent[('copilot', 'p1')]
    assert agents.SETUP_END in first and 1 in w.saved.briefed
    w._agent_stop(w._open)
    assert calls[0]((first,)) == ()
    assert 1 not in w.agents.get(w.cid).briefed
    w.send('@Copilot review this')
    assert w.codex_sent[-1][1].startswith(agents.SETUP_START)


def test_a_claude_members_queued_first_message_sends_the_setup_again(tmp_path):
    w = Window(tmp_path)
    w._runners['c1'] = SimpleNamespace(cancel=lambda: None)
    w.send('@Claude build it')
    first = w._agent_last_sent[('claude', 'c1')]
    assert agents.SETUP_END in first and 0 in w.saved.briefed
    w._queued['c1'] = [first]
    w._agent_stop(w._open)
    assert w.reply_text.GetValue() == 'build it'
    assert w.reply_text.caret == len(w.reply_text.value)  # at the end, to type on
    assert 0 not in w.agents.get(w.cid).briefed


def test_take_back_with_no_clipboard_leaves_the_missed_replies_alone(tmp_path):
    """Neither the reply box nor the clipboard: the texts go whole to the
    member chat's own reply box, so the replies they carry aren't also kept
    to be sent again (#412 review)."""
    from thechatplace.providers.copilot_runtime import CopilotChatState
    w = Window(tmp_path)
    conversation = _with_copilot(w)
    calls = []
    w._stop_codex_owned = lambda info, take_back=None: calls.append(take_back)
    w._codex_states['copilot:p1'] = CopilotChatState('p1', WORKING, '1', 'inProgress')
    missed = agents.relay_text(conversation, 0, 'Built it.', missed=True)
    w._agent_unseen[(w.cid, 1)] = [missed]
    w.send('@Copilot review this')
    ours = w._agent_last_sent[('copilot', 'p1')]
    assert missed in ours and (w.cid, 1) not in w._agent_unseen
    w._agent_stop(w._open)
    w._open = SimpleNamespace(key='elsewhere')
    w._copy_text = lambda text: False
    assert calls[0]((ours,)) == (ours,)
    assert (w.cid, 1) not in w._agent_unseen
    assert ours in w._agent_sent_texts[('copilot', 'p1')]


def test_a_finished_turn_forgets_the_conversations_sent_texts(tmp_path):
    """After a turn ends, the same words queued in the member chat yourself
    are yours, and Stop leaves them there."""
    w = Window(tmp_path)
    _with_copilot(w)
    w.send('@Copilot review this')
    assert w._agent_sent_texts[('copilot', 'p1')]
    w._agent_turn_ended('copilot', 'p1', 'Looks fine.', False)
    assert ('copilot', 'p1') not in w._agent_sent_texts


def test_a_message_still_on_its_way_stays_the_conversations(tmp_path):
    """Sent just as the last turn ended: it's still the conversation's."""
    w = Window(tmp_path)
    _with_copilot(w)
    w.send('@Copilot review this')
    w._codex_send_pending['copilot:p1'] = 1
    w._agent_turn_ended('copilot', 'p1', 'Looks fine.', False)
    assert w._agent_sent_texts[('copilot', 'p1')]


def test_quitting_during_a_turn_saves_the_conversation_as_stopped(tmp_path):
    # #545: what you type next goes to the agent that was stopped, not on past it.
    w = Window(tmp_path)
    w.send('Build it.')
    said = list(w.said)
    w._agent_stopped_by_quit('claude', 'c1')
    assert w.saved.paused and w.saved.stop_reason == "Stopped."
    assert w.saved.next_index == 0
    assert w.said == said  # nothing is spoken on the way out
    assert ('claude', 'c1') not in w._agent_awaiting
    w.send('Try again.')
    assert len(w.claude_sent) == 2 and not w.codex_sent


def test_quitting_a_chat_the_conversation_wasnt_waiting_for_changes_nothing(tmp_path):
    w = Window(tmp_path)
    w.send('Build it.')
    w._agent_turn_ended('claude', 'c1', 'Done.', False)
    stopped_before = w.saved.stop_reason
    w._agent_stopped_by_quit('claude', 'c1')
    assert w.saved.stop_reason == stopped_before and w.saved.stop_reason != "Stopped."
    w._agent_stopped_by_quit('claude', 'not-a-member')


# -- sounds (#250, #248) ------------------------------------------------------------------

HANDED_ON = 'handed_on'


def test_each_reply_handed_on_sounds_once_and_the_stop_sounds_as_a_reply(tmp_path):
    """Automatic mode: each reply that goes on by itself is Agent reply handed
    on, never Reply finished; the reply that waits for you at the limit is
    Reply finished, from the member that sent it."""
    w = Window(tmp_path, mode=MODE_AUTO, auto_setting=True)
    w.send('Build it.')
    replies = ['Built v1.', 'Bug in v1: the lock.', 'Fixed the lock in v2.', 'v2 looks right now.']
    speakers = [('claude', 'c1'), ('codex', 'x1'), ('claude', 'c1'), ('codex', 'x1')]
    for (provider, native), reply in zip(speakers, replies):
        w.member_replied(provider, native, reply)
    assert w.sounds == [(HANDED_ON, 'own:c1'), (HANDED_ON, 'codex:x1'),
                        (HANDED_ON, 'own:c1'), ('reply', 'codex:x1')]
    assert not w._agent_sound_owed


def test_the_send_a_hand_off_makes_is_hushed_until_it_has_gone(tmp_path):
    """The send to the next agent makes no sound of its own: Agent reply
    handed on has said it. Claude's sounds at once; Codex's comes back later,
    and only a failure clears the hush early."""
    w = Window(tmp_path, mode=MODE_AUTO, auto_setting=True)
    w.send('Build it.')
    assert not w.hushed  # your own send isn't hushed
    w.member_replied('claude', 'c1', 'Built v1.')
    assert w.hushed == {'codex:x1'}  # its send result comes later
    _native, _text, on_result = w.codex_sent[-1]
    on_result('Codex could not confirm this send.', True)
    assert not w.hushed


def test_a_hand_off_to_claude_leaves_nothing_hushed(tmp_path):
    w = Window(tmp_path, mode=MODE_AUTO, auto_setting=True)
    w.send('@Codex review it.')
    w.member_replied('codex', 'x1', 'One bug.')
    assert w.claude_sent and not w.hushed
    assert w.sounds == [(HANDED_ON, 'codex:x1')]


def test_a_hand_off_that_cant_go_sounds_as_a_reply_waiting(tmp_path):
    w = Window(tmp_path, mode=MODE_AUTO, auto_setting=True)
    w.send('@Codex review it.')
    w.claude_accepts = False
    w.member_replied('codex', 'x1', 'One bug.')
    assert w.saved.stop_reason == "Couldn't pass Codex's reply to Claude."
    assert w.sounds == [('reply', 'codex:x1')] and not w.hushed


def test_approving_each_hand_off_sounds_each_reply_as_a_reply(tmp_path):
    w = Window(tmp_path)
    w.send('Build it.')
    w.member_replied('claude', 'c1', 'Built it.')
    assert w.sounds == [('reply', 'own:c1')]
    assert w.saved.pending is not None


@pytest.mark.parametrize('reply', ['All fixed and tested.\n\nDONE',
                                   'Thanks, that all looks right to me.'])
def test_a_relay_that_stops_itself_sounds_as_a_reply(tmp_path, reply):
    w = Window(tmp_path, mode=MODE_AUTO, auto_setting=True)
    w.send('Build it.')
    w.member_replied('claude', 'c1', 'Thanks, that all looks right to me!')
    w.member_replied('codex', 'x1', reply)
    assert w.sounds[-1] == ('reply', 'codex:x1')
    assert [s for s, _k in w.sounds].count(HANDED_ON) == 1


def test_a_failed_member_has_only_its_own_failure_sound(tmp_path):
    """The member chat plays Turn failed; the conversation adds nothing."""
    w = Window(tmp_path, mode=MODE_AUTO, auto_setting=True)
    w.send('Build it.')
    w.member_replied('claude', 'c1', 'usage limit', failed=True)
    assert w.sounds == [] and not w._agent_sound_owed


def test_replies_to_a_message_you_sent_everyone_each_sound_as_replies(tmp_path):
    w = Window(tmp_path, mode=MODE_AUTO, auto_setting=True)
    w.send('@all Ready?')
    w.member_replied('claude', 'c1', 'Ready.')
    w.member_replied('codex', 'x1', 'Ready too.')
    assert w.sounds == [('reply', 'own:c1'), ('reply', 'codex:x1')]


def test_a_turn_with_more_of_the_conversation_queued_has_no_sound(tmp_path):
    w = Window(tmp_path, mode=MODE_AUTO, auto_setting=True)
    w.send('Build it.')
    w.member_replied('claude', 'c1', 'Part one.', more_queued=True)
    assert w.sounds == [] and not w._agent_sound_owed
    w.member_replied('claude', 'c1', 'All of it.')
    assert w.sounds == [(HANDED_ON, 'own:c1')]


def test_a_reply_in_the_member_chat_itself_sounds_as_ever(tmp_path):
    """You wrote in the member chat: the conversation isn't waiting on it."""
    w = Window(tmp_path, mode=MODE_AUTO, auto_setting=True)
    w.member_replied('claude', 'c1', 'Something you asked it directly.')
    assert w.sounds == [('reply', 'own:c1')]


def test_stop_clears_a_hush_that_never_came_back(tmp_path):
    w = Window(tmp_path, mode=MODE_AUTO, auto_setting=True)
    w._stop_codex_owned = lambda info, take_back=None: None
    w.send('Build it.')
    w.member_replied('claude', 'c1', 'Built v1.')
    assert w.hushed == {'codex:x1'}
    w._agent_stop(w._open)
    assert not w.hushed


def test_your_next_send_to_a_member_clears_a_stale_hush(tmp_path):
    w = Window(tmp_path, mode=MODE_AUTO, auto_setting=True)
    w.hushed.add('codex:x1')
    w.send('@Codex review it.')
    assert not w.hushed


def test_a_renamed_member_keeps_its_held_back_sound(tmp_path):
    w = Window(tmp_path, mode=MODE_AUTO, auto_setting=True)
    w.send('Build it.')
    assert w._agent_owe_reply_sound('claude', 'c1')
    w._agent_rename_member('claude', 'c1', 'c2')
    assert w._agent_sound_owed == {('claude', 'c2')}


def test_a_scheme_without_pass_hears_a_hand_off_as_before(tmp_path):
    """A scheme of your own from before Agent reply handed on, or with None
    chosen for it: never quieter than before, so the reply sounds and the
    send to the next agent isn't hushed."""
    w = Window(tmp_path, mode=MODE_AUTO, auto_setting=True)
    w.pass_plays = False
    w.send('Build it.')
    w.member_replied('claude', 'c1', 'Built v1.')
    assert w.codex_sent and w.sounds == [('reply', 'own:c1')]
    assert not w.hushed


def test_a_hand_off_refused_at_once_is_not_handed_on(tmp_path):
    """A Codex send refused before it went (Rewind putting files back): the
    conversation stays paused as _agent_send_failed left it, with the reply's
    sound, not Agent reply handed on, and nothing hushed."""
    w = Window(tmp_path, mode=MODE_AUTO, auto_setting=True)

    def refused(record, text, announce_send=True, restore=True, on_result=None):
        on_result('Still putting files back in this folder.', True)
    w._send_codex_owned = refused
    w.send('Build it.')
    w.member_replied('claude', 'c1', 'Built v1.')
    assert w.sounds == [('reply', 'own:c1')] and not w.hushed
    saved = w.saved
    assert saved.paused and saved.stop_reason == "Couldn't send to Codex."
    assert saved.exchanges == 0  # this copy wasn't saved over it
    assert 'Built v1.' in w.reply_text.GetValue()


def test_a_send_that_raises_leaves_nothing_hushed(tmp_path):
    w = Window(tmp_path, mode=MODE_AUTO, auto_setting=True)

    def broken(*a, **k):
        raise RuntimeError('boom')
    w._agent_deliver_unhushed = broken
    with pytest.raises(RuntimeError):
        w._agent_deliver(w.saved, 1, 'x', hush=True)
    assert not w.hushed


def test_text_you_queued_in_the_member_chat_keeps_the_reply_sound(tmp_path):
    w = Window(tmp_path, mode=MODE_AUTO, auto_setting=True)
    w.send('Build it.')
    assert not w._agent_queued_is_ours('claude', 'c1', ['My own note'])
    sent = w._agent_last_sent[('claude', 'c1')]
    assert w._agent_queued_is_ours('claude', 'c1', ['My own note\n\n' + sent.strip()])
    w.member_replied('claude', 'c1', 'Part one.', more_queued=True, queued_ours=False)
    assert w.sounds == [('reply', 'own:c1')]


# -- Muse Code members (#701) ----------------------------------------------------------------


def _with_muse(w, index=1):
    """Make member ``index`` a Muse Code chat, as one started here."""
    w.records[('muse', 'm1')] = OwnSession('m1', 'Muse chat', '/work', provider='muse')
    conversation = w.agents.get(w.cid)
    conversation.members[index] = Member('muse', 'm1', 'Muse Code', 'Review')
    w.agents.remove(w.cid)
    w.agents.add(conversation)
    return conversation


def test_a_muse_code_member_is_sent_to_and_hands_its_reply_on(tmp_path):
    w = Window(tmp_path)
    _with_muse(w)
    w.send('@Muse Code review this')
    native, text, _on_result = w.codex_sent[-1]
    assert native == 'm1' and text.startswith(agents.SETUP_START)
    assert w._agent_awaiting[('muse', 'm1')] == (w.cid, True)
    w._agent_turn_ended('muse', 'm1', 'One bug in a.py.', False)
    assert w.saved.pending.text == 'One bug in a.py.'
    assert 'Muse Code' in agents.relay_text(w.saved, w.saved.pending.from_index, w.saved.pending.text)


def test_a_muse_code_members_state_is_its_monitors(tmp_path):
    """Working and waiting come from Muse Code's monitor, not the runtime
    state Codex's and Copilot's come from."""
    w = Window(tmp_path)
    _with_muse(w)
    w._muse_runtime = {'m1': {'state': 'running'}}
    w._muse_approvals = {}
    assert w._agent_send_state(w._open) == 'Muse Code is working.'
    assert 'Muse Code is working.' in w._agent_status_text(w._open)
    w._muse_approvals = {('m1', 'permission-1'): object()}
    assert w._agent_send_state(w._open).startswith('Muse Code is waiting for you.')
    assert 'Muse Code is waiting for you.' in w._agent_status_text(w._open)
    w._muse_approvals, w._muse_runtime = {}, {'m1': {'state': 'idle', 'background': True}}
    assert w._agent_send_state(w._open) == 'Muse Code is working.'  # work left running
    w._muse_runtime = {'m1': {'state': 'idle'}}
    assert 'Muse Code is idle.' in w._agent_status_text(w._open)


def test_stop_reaches_a_muse_code_member_the_conversation_is_waiting_on(tmp_path):
    w = Window(tmp_path)
    _with_muse(w)
    calls = []
    w._stop_codex_owned = lambda info, take_back=None: calls.append(info.key)
    w.send('@Muse Code review this')  # awaited, though the window may still show it idle
    w._agent_stop(w._open)
    assert calls == ['muse:m1']
    assert w.feedback[-1] == 'Stopping Muse Code. The relay is stopped.'


def test_stop_reaches_a_muse_code_member_whose_last_check_failed(tmp_path):
    """Its turn may still be running: the conversation's Stop stops it, as
    the window's own Stop does (#701). Stopping an idle chat costs nothing."""
    w = Window(tmp_path)
    _with_muse(w)
    calls = []
    w._stop_codex_owned = lambda info, take_back=None: calls.append(info.key)
    w._muse_runtime, w._muse_approvals = {'m1': {'state': 'unknown'}}, {}
    w._agent_stop(w._open)  # not one the conversation is waiting on
    assert calls == ['muse:m1']


def test_a_muse_code_member_whose_last_check_failed_isnt_said_idle(tmp_path):
    w = Window(tmp_path)
    _with_muse(w)
    w._muse_runtime, w._muse_approvals = {'m1': {'state': 'unknown'}}, {}
    status = w._agent_status_text(w._open)
    assert 'Muse Code is idle.' not in status
    assert "Muse Code's state couldn't be confirmed." in status


@pytest.mark.parametrize('chosen', [':ask-me', ':read-only'])
def test_a_new_muse_code_member_starts_on_the_profile_chosen(tmp_path, chosen):
    w = Window(tmp_path)
    added, created = [], []
    w.store.add = added.append
    w._store_write = lambda method, *a, **k: method(*a, **k) or True
    w._agent_open = lambda conversation: None

    def create(provider, folder, title, **options):
        created.append((provider, title, options))
        return OwnSession('new-m', title, folder, provider=provider)
    w.sessions.create_owned = create
    plan = SimpleNamespace(
        title='Pair', folder=str(tmp_path), mode='approve', turn_limit=6, message='',
        first=0, to_all=False,
        members=[SimpleNamespace(info=None, provider='claude', role='', permission='plan'),
                 SimpleNamespace(info=None, provider='muse', role='', permission=chosen,
                                 approval_policy='on-request', approvals_reviewer='user')])
    w._agent_create(plan)
    while w.work:
        action, done = w.work.pop(0)
        done(action(), False)
    assert created == [('muse', 'Pair: Muse Code', {'profile': chosen})]
    made = next(c for c in w.agents.all() if c.title == 'Pair')
    assert [(m.provider, m.name) for m in made.members] == [('claude', 'Claude'),
                                                            ('muse', 'Muse Code')]
