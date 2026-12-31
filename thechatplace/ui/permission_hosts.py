"""What Chat, Chat Settings, Chat Permissions does for each provider (#307, #329).

``ChatPermissionsDialog`` shows; these do the work. Claude's kept rules are in
The Chat Place's session store and given to each later turn as
``--allowedTools``. Codex consent records stay in TCP and authorize one-time
answers, separately from Codex's native rule files (#307).
"""
from __future__ import annotations

from .. import chat_permissions, claude_settings, codex_saved_rules
from ..claude_cli import PERMISSION_MODES, normalize_permission_mode
from ..sessions import NEEDS_YOU, WORKING
from ..ui_text import MUSE_UNRESTRICTED_REACH, key_name, your_key

#: Codex's sandbox choices, also used by agent-conversation templates.
CODEX_MODES = [(('read-only', 'on-request'), 'Read-only; asks before allowing changes'),
               (('workspace-write', 'on-request'),
                'Can edit files in this folder; asks before anything else')]

# Human review comes first so agent-conversation templates choose it for
# either sandbox; automatic review is an explicit choice (#358).
CODEX_REVIEW_MODES = [(value + ('user',), label) for value, label in CODEX_MODES] + [
    (('read-only', 'on-request', 'auto_review'), 'Read-only; automatic approval review'),
    (('workspace-write', 'on-request', 'auto_review'), 'Can edit files in this folder; automatic approval review')]

#: Change Permission Mode's last row for a Codex chat (#596, decision 17):
#: Codex's Plan mode, offered where Claude's is. Plan is a mode of its own
#: (what /plan chooses) on top of the chat's file access, which it keeps;
#: choosing a file access row takes the chat out of Plan.
CODEX_PLAN = 'plan'
CODEX_PLAN_LABEL = 'Plan: discuss and produce a plan first, keeping its file access'


def codex_mode_label(options) -> str:
    """A Codex chat's saved permission mode in words, ending ", in Plan
    mode" when /plan or Change Permission Mode put it there."""
    current = (options.get('sandbox', 'read-only'), options.get('approval_policy', 'on-request'))
    label = dict(CODEX_REVIEW_MODES).get(current + (options.get('approvals_reviewer', 'user'),),
                                         dict(CODEX_MODES).get(current, 'not recorded'))
    return label + (', in Plan mode' if options.get('collaboration') == CODEX_PLAN else '')


CODEX_REVIEW_NOTE = ('Automatic approval review lets Codex review eligible requests instead of asking you. '
                     'It can deny requests, and does not grant unrestricted access. Human review remains available. '
                     'Network access and access to temporary folders outside this folder require approval. '
                     'The Chat Place overrides these boundaries for this chat only; saved Codex rules still apply.')


#: Chat Permissions' heading for a Codex chat's decision history. Not "your
#: saved rules", which sat just below Codex's own "saved command rules" in the
#: same text (#596).
REVIEW_HISTORY_HEADING = ('Recent decisions made for you, by automatic review and by Allow for '
                          'This Chat (newest first):')


def review_history_text(reviews) -> str:
    """The decisions ``review_history`` gives, ``(turn, identity, text)``
    oldest first, as Chat Permissions shows them: newest first, the order
    Lists' Approvals has (lists.approval_items), so the same history doesn't
    read in two orders (#596)."""
    return REVIEW_HISTORY_HEADING + '\n\n' + '\n\n'.join(row[2] for row in reversed(list(reviews)))


class MusePermissions:
    """Chat Permissions for an owned Muse Code chat: nothing is kept here.

    Muse enforces the native prompt-unmatched policy, including its native
    rules. Requests are announced even while another conversation is open.
    """
    can_remove = False
    empty_text = "This Muse Code chat keeps no always-allow rules here."

    def __init__(self, frame, info, record):
        self.frame = frame
        self.info = info
        self.record = record

    def _profile(self) -> str:
        from ..providers.muse import PROFILES
        chosen = self.record.provider_options.get("muse_profile") if self.record else None
        return chosen if chosen in PROFILES else ":ask-me"

    def mode_text(self) -> str:
        from ..providers.muse import PROFILE_LABELS
        return f"Muse Code: {PROFILE_LABELS[self._profile()]}"

    def can_change_mode(self):
        return True, ""

    def change_mode(self, done):
        self.frame._change_muse_mode(self.info, after=done)

    def note(self) -> str:
        who = {":read-only": "It only reads files, and asks you about anything restricted.",
               ":ask-me": "It asks you before restricted actions.",
               ":auto-review": "An AI reviewer may approve restricted actions without asking you.",
               ":unrestricted": ("Nothing asks you: it has no file sandbox and no approval prompts, "
                                 "and its commands " + MUSE_UNRESTRICTED_REACH + ".")}
        return (f"{who[self._profile()]} Requests are announced even while you read another chat: "
                f"press {key_name(your_key('Ctrl+Shift+A'))} to review a permission or answer a "
                "question, or Stop to cancel the turn. The Chat Place keeps no always-allow rules here.")

    def load(self, done):
        done([], None)


class ClaudePermissions:
    can_remove = True
    empty_text = chat_permissions.EMPTY
    native_pending = "Checking Claude Code's own settings for this folder..."

    def __init__(self, frame, info):
        self.frame = frame
        # The record, not its id: a new chat's id can change on its first
        # turn (Claude reports its own), and the dialog may be open then.
        self.record = frame.store.get(info.cli_session_id)

    def _own(self):
        record = self.record
        if record is None or self.frame.store.get(record.cli_session_id) is not record:
            return None
        return record

    def mode_text(self) -> str:
        own = self._own()
        mode = normalize_permission_mode(own.permission_mode) if own is not None else ""
        return dict(PERMISSION_MODES).get(mode, mode or "not recorded")

    def can_change_mode(self):
        # A Claude chat's mode counts from its next turn, so it can change
        # at any time, as Chat, Chat Settings, Change Permission Mode already allows.
        return True, ""

    def change_mode(self, done):
        own = self._own()
        if own is not None:
            self.frame.on_change_permission_mode(own.to_info())
        done()

    def note(self) -> str:
        own = self._own()
        running = own is not None and own.cli_session_id in self.frame._runners
        return chat_permissions.CLAUDE_RUNNING if running else chat_permissions.CLAUDE_TAKES_EFFECT

    def load(self, done):
        own = self._own()
        if own is None:
            done(None, "This chat is no longer in The Chat Place.")
            return
        done(chat_permissions.claude_rows(own.allowed_tools, own.allowed_tools_at,
                                          own.allowed_dirs, own.allowed_dirs_at), None)

    def native(self, done):
        """The rules in Claude Code's own settings for this chat's folder,
        read on a worker (a folder on a network drive can be slow), #336."""
        own = self._own()
        folder = own.cwd if own is not None else ""

        def read():
            return claude_settings.describe(*claude_settings.rules_for(folder))
        self.frame._codex_work(read, lambda text, error: done(
            "Claude Code's own settings couldn't be read." if error else text))

    def remove(self, rule_id, done):
        own = self._own()
        if own is None:
            done(None, "This chat is no longer in The Chat Place.")
            return
        folder = rule_id[len(chat_permissions.FOLDER):] if rule_id and rule_id.startswith(
            chat_permissions.FOLDER) else None
        if rule_id is not None and folder is None and rule_id not in own.allowed_tools \
                or folder is not None and folder not in own.allowed_dirs:
            done(None, "That is no longer kept.")
            return
        if rule_id is None:
            kept, folders = [], []
        elif folder is None:
            kept, folders = [r for r in own.allowed_tools if r != rule_id], list(own.allowed_dirs)
        else:
            kept, folders = list(own.allowed_tools), [d for d in own.allowed_dirs if d != folder]
        times = {r: t for r, t in own.allowed_tools_at.items() if r in kept}
        folder_times = {d: t for d, t in own.allowed_dirs_at.items() if d in folders}
        if not self.frame._store_write(self.frame.store.update, own.cli_session_id,
                                       allowed_tools=kept, allowed_tools_at=times,
                                       allowed_dirs=folders, allowed_dirs_at=folder_times):
            done(None, "It couldn't be saved, so the chat still keeps it.")
            return
        self.frame._feedback("Removed. Claude will ask again from the next turn."
                             if rule_id is not None else
                             "Removed all. Claude will ask again from the next turn.")
        done(chat_permissions.claude_rows(kept, times, folders, folder_times), None)


class CodexPermissions:
    #: TCP consent records, separate from native saved rule files (#307).
    can_remove = True
    empty_text = 'No command approvals are remembered for this chat.'
    native_pending = "Checking Codex's own saved rules..."

    def __init__(self, frame, info, record):
        self.frame, self.info, self.record = frame, info, record
        self.removal_effect = 'Codex will ask again on the next matching request. Work already approved may finish.'

    def mode_text(self) -> str:
        return codex_mode_label(self.record.provider_options)

    def can_change_mode(self):
        state = self.frame._codex_states.get(self.info.key)
        working = state is not None and (state.state in (WORKING, NEEDS_YOU)
                                         or state.outcome == 'inProgress')
        if working or self.info.key in self.frame._codex_policy_pending:
            return False, ("Codex is working in this chat. The permission mode can change once "
                           "it's idle: finish or stop the turn first.")
        return True, ""

    def change_mode(self, done):
        self.frame._change_codex_permissions(self.info, after=done)

    def note(self) -> str:
        from ..providers.codex_permissions import NOTICE
        options = self.record.provider_options
        reviewer = 'automatic approval review' if options.get('approvals_reviewer') == 'auto_review' else 'human review'
        files = ('Can read files and edit the chat folder: ' + self.record.cwd
                 if options.get('sandbox') == 'workspace-write' else 'Can read files; changes require approval.')
        if options.get('extra_roots'):
            files += (' Additional writable folders: ' if options.get('sandbox') == 'workspace-write'
                      else ' Additional folders saved for folder editing: ') + '; '.join(options['extra_roots'])
        return (f'Selected reviewer: {reviewer}. {files}\n' + CODEX_REVIEW_NOTE + '\n\n'
                'Removal applies before the next approval is sent; work already approved may finish. '
                'Changing mode clears remembered approvals. ' + NOTICE)

    def load(self, done):
        self.frame._codex_work(lambda: self.frame.sessions.owned_action('chat_rules', self.record),
                               lambda rules, error: done(None if error else self._rows(rules),
                                                        (rules or 'Remembered approvals could not be read. No approvals were changed; close and reopen this dialog to retry.') if error else None))

    @staticmethod
    def _rows(rules):
        return [chat_permissions.PermissionRow(r.rule_id, r.description, ' '.join(r.prefix), r.allowed_at_ms)
                for r in rules]

    def remove(self, rule_id, done):
        def removed(rules, error):
            if not error:
                self.frame._feedback('Removed. The next matching request will ask again; work already approved may finish.')
            done(None if error else self._rows(rules),
                 (rules or 'The removal could not be saved. Open Chat Permissions to check what is still kept.') if error else None)
        self.frame._codex_work(lambda: self.frame.sessions.owned_action('remove_chat_rule', self.record, rule_id), removed)

    def native(self, done):
        """Codex's own saved rules, listed read only, so a command that runs
        without asking here says why (#307). Read on a worker."""
        def listed(result, error):
            if error:
                text = codex_saved_rules.ERROR + (result or "Codex didn't say why.")
            else:
                never = self.record.provider_options.get('approval_policy') == 'never'
                text = codex_saved_rules.describe(*result, never_asks=never)
            # Local decisions remain readable even when the app-server cannot
            # list native rules. A server failure cannot hide the audit history.
            def history_ready(reviews, failed):
                if failed:
                    done(text + '\n\nAutomatic review history could not be read. Original records were preserved.')
                elif reviews:
                    done(text + '\n\n' + review_history_text(reviews))
                else:
                    done(text)
            self.frame._codex_work(lambda: self.frame.sessions.owned_action('review_history', self.record), history_ready)
        if self.info.provider == 'codex-api':
            self.frame._codex_work(lambda: self.frame.sessions.saved_rules('codex-api', self.record.cwd), listed)
        else:
            self.frame._load_codex_saved_rules(self.record.cwd, listed)


#: What Restart Copilot says.
RESTARTING = "Restarting Copilot."
RESTART_UNKNOWN = ("The Chat Place couldn't check what other Copilot chats are doing. Restarting "
                   "Copilot ends anything they're running. Restart it anyway?")
RESTARTED = ("Copilot stopped, and commands no longer ask because of what it was running or where "
             "its shell was. It starts again when a chat needs it.")
NOT_RESTARTED = "Copilot wasn't running. It starts when a chat needs it."


class CopilotPermissions:
    """A Copilot chat started here (#426): its mode (agent, plan or Auto),
    the commands allowed for it with Allow for This Chat, to read and
    remove, and your own rules for Copilot, listed read only."""
    can_remove = True
    empty_text = ('No commands are allowed for this chat. Allow for This Chat, in Answer, '
                  'keeps one.')
    native_pending = 'Reading your rules for Copilot...'
    #: What Remove's confirmation says happens next.
    removal_effect = 'Copilot asks again the next time it wants to run it.'

    def __init__(self, frame, info, record):
        self.frame, self.info, self.record = frame, info, record

    def _state(self):
        return self.frame._codex_states.get(self.info.key)

    def mode_text(self) -> str:
        from .dialogs import copilot_mode_name
        state = self._state()
        if state is None or not getattr(state, 'mode', ''):
            return 'not known until the chat is open'
        if getattr(state, 'auto', False):
            return 'Auto: reads and edits inside its folder without asking'
        return copilot_mode_name(state.mode).capitalize() + ': asks before acting'

    def can_change_mode(self):
        return True, ''

    def change_mode(self, done):
        self.frame._change_copilot_mode(self.info, after=done)

    def note(self) -> str:
        from ..providers.copilot_auto_store import rules_file
        state = self._state()
        lines = [
            'Commands allowed for this chat run without asking only when Copilot writes them '
            'exactly the same way, and only while every path in them stays inside the chat\'s '
            'folder. Removing one counts from the next request.',
            'Auto, a Permission mode, also allows reading, listing and searching inside the '
            'folder, changing to a folder inside it, reading git, and Copilot\'s own file '
            'changes there. It never deletes, moves or writes through a command, and never '
            'changes files that can make a program run, such as .git, .github, .vscode and '
            '.mcp.json. After Auto changes a file, your rules and the commands below ask once '
            'before running.',
            f'Your own rules for Copilot are in {rules_file()}: "allow" lists commands that run '
            'without asking in any agent-mode chat, each exactly as it will run, and "ask" lists '
            'ones that always ask, matching the start of a command. A command you allow can run '
            'what is in the folder, which Copilot may have changed.',
            'Restart Copilot stops Copilot, for every chat, and what it started. That clears '
            'what makes commands ask after a command that may have moved its shell, or a '
            'program that never ended. It starts again when a chat needs it.',
        ]
        # What's making commands ask right now comes first: it's what you'd
        # open this for.
        from ..providers.copilot_runtime import asks_now
        asks = asks_now(state, detail=True) if state is not None else ''
        if asks:
            lines.insert(0, asks)
        return '\n\n'.join(lines)

    def note_last(self) -> str:
        """What goes after your rules, as it can run to 200 lines."""
        answered = getattr(self._state(), 'auto_allowed', ())
        if not answered:
            return ''
        return ('Answered for you since Copilot started, newest first:\n'
                + '\n'.join(summary for _n, summary in reversed(answered)))

    def restart_warning(self, done):
        """``done(what to warn about or "")``, read on a worker. Can't tell:
        warned about anyway, since it ends other chats' work."""
        self.frame._codex_work(
            lambda: self.frame.sessions.owned_action('restart_warning', self.record),
            lambda text, error: done(RESTART_UNKNOWN if error else text))

    def restart(self, done):
        """Restart Copilot on a worker, the chat open in the window opened
        again after it, and ``done(the problem or None)`` on the UI thread."""
        def finished(result, error):
            if error:
                problem = result or "Copilot couldn't be stopped."
                # Closed meanwhile, the dialog can't say so.
                if not done(problem):
                    self.frame._feedback(problem)
                return
            self.frame._feedback(RESTARTED if result else NOT_RESTARTED)
            done(None)
            self.frame._reopen_copilot_chat()
        self.frame._feedback(RESTARTING)
        self.frame._codex_work(
            lambda: self.frame.sessions.owned_action('restart', self.record), finished)

    @staticmethod
    def _rows(kept):
        return [chat_permissions.PermissionRow(k.rule_id, k.description[:1].upper()
                                               + k.description[1:] + '.', '', k.allowed_at_ms)
                for k in kept]

    def load(self, done):
        self.frame._codex_work(
            lambda: self.frame.sessions.owned_action('chat_rules', self.record),
            lambda rules, error: done(
                None if error else self._rows(rules),
                "The commands allowed for this chat couldn't be read." if error else None))

    def remove(self, rule_id, done):
        def removed(rules, error):
            if not error:
                self.frame._feedback('Removed. Copilot asks again the next time it wants to run '
                                     'it.' if rule_id is not None else
                                     'Removed all. Copilot asks again before each command.')
            done(None if error else self._rows(rules),
                 (str(rules) if rules else 'The removal could not be saved. Open Chat '
                  'Permissions to check what is still kept.') if error else None)
        self.frame._codex_work(
            lambda: self.frame.sessions.owned_action('remove_chat_rule', self.record, rule_id),
            removed)

    def native(self, done):
        """Your rules for Copilot, read on a worker."""
        from ..providers import copilot_folder
        from ..providers.copilot_auto_store import rules_file

        def read():
            return copilot_folder.read_rules(rules_file())

        def ready(rules, error):
            if error or rules is None:
                done("Your rules for Copilot couldn't be read.")
            elif rules.problem:
                done(f"Your rules file {rules.problem}, so every command asks until it's fixed.")
            elif not rules.allow and not rules.ask and not rules.unread:
                done('You have no rules for Copilot.')
            else:
                parts = []
                if rules.allow:
                    parts.append('Your rules, allowed without asking:\n'
                                 + '\n'.join(r.text for r in rules.allow))
                if rules.ask:
                    parts.append('Your rules, always asked:\n'
                                 + '\n'.join(r.text for r in rules.ask))
                if not rules.can_answer_commands:
                    parts.append("An always-asked rule can't be read, so every command asks until "
                                 "it's fixed.")
                if rules.unread:
                    parts.append("Rules that aren't used, and why:\n"
                                 + '\n'.join(rules.unread))
                done('\n\n'.join(parts))
        self.frame._codex_work(read, ready)
