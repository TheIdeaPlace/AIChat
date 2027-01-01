"""Worker-owned Codex lifecycle, streaming and queued sends for the controller."""
from dataclasses import dataclass, field, replace
from contextlib import contextmanager
import threading

from .codex_connection import ManagedCodexConnection
from .codex_execution import CodexExecutionConnection, CodexTurnExecutor
from .codex_owned import CodexOwnedThreads
from .codex_policy import CodexPolicy
from .codex_rpc import (CodexMessageTooLong, MAX_MESSAGE_CHARS, CodexNotSent, CodexRpcError, CodexTurnRejected, CodexConnectionFailure, CodexApprovalNotSent,
                        CodexRememberedApprovalError, CodexSteerRefused, CodexRuntimeProblem, STOP_TO_RECONNECT)
from .codex_permissions import CodexPermissionStore, CodexReviewStore, candidate, matches
from .codex_tokens import CodexTokenUsage
from ..codex_diagnostics import record_failure, safe_reason
from ..sessions import IDLE, NEEDS_YOU, WORKING, STATUS_UNAVAILABLE
from ..own_store import OwnSession
from .. import platform_paths

#: What a latched problem ends with: Stop is the recheck (#385), so say what
#: pressing it does (#596). The window adds Stop's key (ui_text.with_stop_key),
#: which is the UI's to name, not the provider's.
STOP_TO_RECHECK = 'Press Stop to have The Chat Place check this chat with Codex before you send again.'


class CodexThreadGone(CodexRpcError):
    """Delete Session Permanently found nothing in Codex to delete (#634):
    Codex said it has no such chat, or it was never sent to. The Chat Place
    can remove its own entry."""

    def __init__(self):
        super().__init__('Codex has no such chat')


#: What each kind of change is called when it can't be confirmed.
_CHANGING = {'permissions': 'permissions', 'settings': 'model or effort', 'mode': 'mode'}
_KEEP = object()


class _Problems(dict):
    """Each chat's latched problem text, counting every change to it, so a
    recheck can tell its own problem from the same text set again (#385)."""
    def __init__(self):
        super().__init__()
        self._changes = {}

    def __setitem__(self, native_id, text):
        self._changes[native_id] = self._changes.get(native_id, 0) + 1
        super().__setitem__(native_id, text)

    def pop(self, native_id, *default):
        self._changes[native_id] = self._changes.get(native_id, 0) + 1
        return super().pop(native_id, *default)

    def token(self, native_id):
        return self.get(native_id), self._changes.get(native_id, 0)


@dataclass(frozen=True)
class CodexChatState:
    native_id: str
    state: str
    turn_id: str = ''
    outcome: str = ''
    replies: tuple = field(default=(), repr=False)
    requests: tuple = field(default=(), repr=False)
    queued: tuple = field(default=(), repr=False)
    unsent: tuple = field(default=(), repr=False)
    problem: str = ''
    file_changes: tuple = field(default=(), repr=False)
    started_at: float = 0
    activity: str = field(default='', repr=False)
    notice: str = ''
    token_usage: CodexTokenUsage | None = None
    context_epoch: int = 0
    tasks: tuple = field(default=(), repr=False)
    plan_received: bool = False
    permission_notices: tuple = field(default=(), repr=False)
    changed_paths: tuple = field(default=(), repr=False)
    #: A steered message Codex hasn't accepted yet (#239): at most one.
    steering: tuple = field(default=(), repr=False)
    #: The running turn is /compact's (#467), so there's no reply to announce.
    compaction: bool = False
    #: Plan is saved, but this Codex can't offer it, so turns run in Default.
    plan_unavailable: bool = False
    retry: str = ''
    reasoning: tuple = field(default=(), repr=False)
    #: This turn's tools started and file changes made, for sounds (#250).
    tools_started: int = 0
    edits_made: int = 0
    #: The model Codex reports this chat on now, for Properties to name when
    #: the chat follows Codex's default (#596, decision 19).
    model: str = ''
    #: Only the first recovered item could have reached Codex. The
    #: remaining items were waiting in the queue and never dispatched.
    uncertain_first: bool = False
    #: Which of ``replies`` Codex wrote as it worked, before its answer (#1013).
    progress: tuple = ()


@dataclass(frozen=True)
class PreparedCodexPolicy:
    proof: object = field(repr=False)
    previous: object = field(repr=False)
    saved_record: OwnSession = field(repr=False)
    problem: str | None = None
    #: A key of _CHANGING.
    subject: str = 'permissions'

    def record(self):
        return self.proof.record()


class CodexChatRuntime:
    """No wx calls: callers run actions and plan persistence off the UI thread.

    Only explicit lifecycle actions acquire/reconnect a server. Stream failure
    suspends queues; it cannot resume or replay any prompt automatically.
    """
    provider_id = 'codex'

    def __init__(self, on_update=lambda state: None, *, factory=None, executable=None, session_tools=False):
        self._managed = ManagedCodexConnection(executable, factory=factory or (
            lambda exe: CodexExecutionConnection(exe, initialize=False, session_tools=session_tools)))
        self._on_update = on_update
        self._lock = threading.Lock()
        self._binding_lock = threading.Lock()
        self._connection = self._executor = None
        self._proofs = {}
        self._deleted = set()
        #: Chats whose delete went to Codex with no answer (#634): until
        #: deleted again, nothing reopens them, and Stop says so.
        self._delete_unconfirmed = set()
        self._new_threads = set()
        self._settings_pending = set()
        self._queues = {}
        self._sending = set()
        self._stopping = set()
        self._flushed_turns = {}
        self._reopening = set()
        self._policy_changes = {}
        self._policy_recoveries = {}
        self._pending_dispatch = {}
        #: native_id -> (text, queued index or None, stops at the start): the
        #: one steer on its way per chat (#239). A queued message being
        #: steered is held out of its queue, and the queue waits, until
        #: Codex answers, so it can't also go as a turn of its own.
        self._steering = {}
        self._stops = {}
        self._problems = _Problems()
        self._stop = threading.Event()
        self._listeners = []
        from ..provider_storage import CodexPlanStore
        self.plan_store = CodexPlanStore()
        self._saved_plans = {}
        self._plan_lock = threading.Lock()
        self.permission_store = CodexPermissionStore()
        self.review_store = CodexReviewStore()
        self._saved_reviews = {}
        self._permission_lock = threading.RLock()
        self._permission_evaluated = set()
        self._permission_pending = set()
        self._manual_permission_locks = {}
        self._permission_notices = {}

    def _binding(self):
        with self._binding_lock:
            if self._stop.is_set():
                raise CodexRpcError('Codex chats are closing')
            connection = self._managed._get()
            if connection is not self._connection:
                executor = CodexTurnExecutor(connection)
                with self._lock:
                    self._connection, self._executor = connection, executor
                listener = threading.Thread(target=self._listen, args=(connection, executor),
                                            name='codex-events', daemon=True)
                self._listeners.append(listener)
                listener.start()
            return connection, self._executor

    def _remember(self, proof, *, new=False):
        with self._lock:
            if self._stop.is_set():
                raise CodexRpcError('Codex chats are closing')
            self._proofs[proof.native_id] = proof
            self._settings_pending.discard(proof.native_id)
            if new:
                self._new_threads.add(proof.native_id)
            else:
                self._new_threads.discard(proof.native_id)
            self._problems.pop(proof.native_id, None)
            self._policy_recoveries.pop(proof.native_id, None)
            executor = self._executor
        if proof.unavailable_mode == 'plan' and executor is not None:
            executor.note(proof.native_id, "This version of Codex doesn't offer Plan mode, so this "
                          'chat is in Default mode for now. Update Codex to use Plan.')
        self._notify(proof.native_id)
        return proof.record()

    def create(self, cwd, title, *, model=None, effort=None, sandbox='read-only', approval_policy='on-request', approvals_reviewer='user', mcp_servers=(), instructions=None, extra_roots=(), apps=(),
               collaboration=None, keep_mode=False, allow_retired=False):
        connection, _ = self._binding()
        proof = CodexOwnedThreads(connection).start(cwd, title, model=model, effort=effort,
            sandbox=sandbox, approval_policy=approval_policy, approvals_reviewer=approvals_reviewer, mcp_servers=mcp_servers, instructions=instructions, extra_roots=extra_roots, apps=apps,
            collaboration=collaboration, keep_mode=keep_mode, allow_retired=allow_retired)
        return self._remember(proof, new=True)

    def history_route(self, native_id):
        """Where a chat created here reads its history (#285).

        Before the first turn the thread is empty. During the first turn it
        exists only in this runtime's process, so it is read there. After
        that, and whenever this process is gone or had a problem, history is
        read through the reconnecting discovery connection as before, so a
        large history page can't break the stream running turns. That relies
        on Codex saving the transcript before it reports a turn finished."""
        from .codex import EMPTY_HISTORY
        with self._lock:
            proof, executor = self._proofs.get(native_id), self._executor
            new = native_id in self._new_threads
            problem = self._problems.get(native_id)
            policy_recovery = self._policy_recovery(native_id, proof)
        if not new or proof is None or executor is None or (problem and not policy_recovery):
            return None
        if not proof.connection.owns_runtime(proof):
            return None
        state = executor.snapshot(proof)
        if not state.turn_id:
            return EMPTY_HISTORY
        if problem:
            return None
        if state.status == 'inProgress':
            return proof.connection
        return None

    def fork(self, source, title, *, model=None, effort=None, sandbox='read-only', approval_policy='on-request', approvals_reviewer='user',
             last_turn_id=None, before_turn_id=None, mcp_servers=(), instructions=None, extra_roots=(), apps=(),
             collaboration=None, allow_retired=False):
        connection, _ = self._binding()
        return self._remember(CodexOwnedThreads(connection).fork(source, title, model=model, effort=effort,
            sandbox=sandbox, approval_policy=approval_policy, approvals_reviewer=approvals_reviewer,
            last_turn_id=last_turn_id, before_turn_id=before_turn_id, mcp_servers=mcp_servers, instructions=instructions, extra_roots=extra_roots, apps=apps,
            collaboration=collaboration, allow_retired=allow_retired))

    def _kept_settings(self, source, own=None):
        """What a copy of ``source`` (Rewind, Branch, a tools copy) keeps: the
        original's permission mode, model, effort, Plan mode, Chat Options and
        connected tools, as Claude's copies keep theirs (#596, decision 3).

        Nothing carries over that the copy isn't given in its own right: the
        grant goes through CodexPolicy and _create's checks like any new
        chat's, Allow for This Chat's remembered approvals are kept by chat so
        the copy's start empty, and a grant to edit a folder is kept only while
        the folder is still the one it was given for, as resuming the original
        requires (codex_owned._saved_options), extra folders included.

        Only settings that are both saved and confirmed are kept. A chat with
        a latched problem, a permission change in progress or one awaiting
        Stop's recheck may hold a grant on its loaded thread that was never
        saved (#184), so no copy is made from it; nor from a loaded chat whose
        settings differ from ``own``, its saved record. A chat not loaded here
        is copied from ``own``; with neither (a chat started elsewhere) the
        copy starts as any new chat does, read-only on Codex's defaults."""
        from .codex_features import CodexFeatureError
        native_id = source.cli_session_id
        with self._lock:
            proof = self._proofs.get(native_id)
            unsettled = (bool(self._problems.get(native_id)) or native_id in self._policy_changes
                         or native_id in self._policy_recoveries)
        own = own if (isinstance(own, OwnSession) and own.provider == self.provider_id
                      and own.cli_session_id == native_id and own.started is True) else None
        if unsettled:
            raise CodexFeatureError('copy_unconfirmed')
        if proof is not None and proof.connection.owns_runtime(proof):
            options = proof.record().provider_options
            if own is not None and own.provider_options != options:
                raise CodexFeatureError('copy_unconfirmed')
        elif own is not None:
            options = dict(own.provider_options)
        else:
            return {}
        sandbox = options.get('sandbox', 'read-only')
        approval = options.get('approval_policy', 'on-request')
        roots = tuple(options.get('extra_roots', ()))
        try:
            # Every folder the grant names must still be itself: a replaced
            # path must not silently grant a new scope.
            if any(platform_paths.codex_workspace_root(p) != p for p in roots):
                raise CodexFeatureError('copy_folder_moved')
            if sandbox == 'workspace-write':
                CodexPolicy(sandbox, approval, options.get('workspace_root', ''),
                            extra_roots=roots).verify_workspace(source.cwd)
        except (CodexRpcError, ValueError, OSError):
            raise CodexFeatureError('copy_folder_moved') from None
        try:
            CodexOwnedThreads._saved_options(OwnSession(native_id, source.title, source.cwd, provider=self.provider_id,
                                                        started=True, provider_options=dict(options)))
        except (CodexRpcError, ValueError, OSError):
            raise CodexFeatureError('copy_unconfirmed') from None
        return dict(model=options.get('model'), effort=options.get('effort'), sandbox=sandbox,
                    approval_policy=approval, approvals_reviewer=options.get('approvals_reviewer', 'user'),
                    instructions=options.get('instructions'), extra_roots=tuple(options.get('extra_roots', ())),
                    mcp_servers=tuple(options.get('mcp_servers', ())), apps=tuple(options.get('apps', ())),
                    collaboration=options.get('collaboration'))

    def reopen(self, record):
        # Explicit user action only, after the caller has reconciled history.
        return self._reopen(record)[0]

    def recover(self, record):
        """Stop's recovery: reopen, and say which check that made (#385):
        'permissions' rechecked the saved grant after a failed change,
        'rechecked' checked a chat still loaded here in place, and 'resumed'
        resumed it after its previous turn was confirmed ended."""
        return self._reopen(record)[1]

    def _reopen(self, record):
        with self._lock:
            if record.cli_session_id in self._deleted:
                raise CodexRpcError('This Codex chat was deleted')
            if record.cli_session_id in self._delete_unconfirmed:
                # Opening or Stop's recheck would ask about a thread that may
                # be gone, which says nothing useful: deleting again settles
                # it either way (#634).
                from .codex_features import CodexFeatureError
                raise CodexFeatureError('delete_unconfirmed')
            proof = self._proofs.get(record.cli_session_id)
            recovery = self._policy_recovery(record.cli_session_id, proof)
            # A thread still loaded here keeps the settings it was resumed
            # with until a turn pins new ones, so thread/resume would report
            # a grant changed since then as the old one. A chat with a
            # problem (Stop's recovery) is rechecked in place instead,
            # whether or not that problem came from a permission change.
            problem = self._problems.get(record.cli_session_id)
            problem_token = self._problems.token(record.cli_session_id)
            loaded = bool(problem) and proof is not None and proof.connection.owns_runtime(proof)
            state = self._executor.snapshot(proof) if proof is not None and self._executor is not None else None
            if (record.cli_session_id in self._reopening
                    or record.cli_session_id in self._sending or record.cli_session_id in self._stopping
                    or (state is not None and state.status == 'inProgress')
                    or (loaded and (state is None or state.status not in ('idle', 'completed', 'failed', 'interrupted')
                                    or record.cli_session_id in self._pending_dispatch
                                    or self._queues.get(record.cli_session_id)))):
                raise CodexRpcError('This Codex chat already has work in progress')
            empty = record.cli_session_id in self._new_threads and state is not None and not state.turn_id
            saved_record = (self._policy_recoveries[record.cli_session_id][2] if recovery
                            else proof.record() if loaded else None)
            self._reopening.add(record.cli_session_id)
            unsent = tuple(self._queues.pop(record.cli_session_id, ()))
        try:
            connection, executor = self._binding()
            lifecycle = CodexOwnedThreads(connection)
            if loaded and connection.owns_runtime(proof):
                # Reverify the saved grant without resuming an empty
                # rollout or relying on ignored loaded-thread overrides.
                self._require_saved_policy(record, saved_record)
                restored = lifecycle.recheck_saved(proof, record, empty=empty)
                with self._lock:
                    if (self._stop.is_set() or self._problems.token(proof.native_id) != problem_token
                            or self._proofs.get(proof.native_id) is not proof
                            or not connection.owns_runtime(proof)
                            or executor.snapshot(proof).status not in ('idle', 'completed', 'failed', 'interrupted')):
                        raise CodexRpcError('Codex connection or turn status changed while checking permissions')
                    self._problems.pop(proof.native_id, None)
                    self._policy_recoveries.pop(proof.native_id, None)
                    connection._accept_owned_thread(restored)
                    self._proofs[proof.native_id] = restored
                return restored.record(), 'permissions' if recovery else 'rechecked'
            return self._remember(lifecycle.resume(record)), 'resumed'
        finally:
            with self._lock:
                self._reopening.discard(record.cli_session_id)
            self._notify(record.cli_session_id, unsent=unsent)

    def _policy_recovery(self, native_id, proof):
        # Called with the runtime lock held. Any later, unrelated problem
        # invalidates this narrowly scoped recovery path.
        recovery = self._policy_recoveries.get(native_id)
        return (recovery is not None and recovery[0] is proof
                and recovery[1] == self._problems.get(native_id)
                and proof.connection.owns_runtime(proof))

    def _require_saved_policy(self, record, saved):
        if (not isinstance(record, OwnSession) or record.provider != self.provider_id or record.started is not True
                or record.cwd != saved.cwd or record.provider_options != saved.provider_options):
            raise CodexRpcError('Saved Codex permissions no longer match this loaded chat')

    def prepare_policy(self, record, sandbox, approval_policy, approvals_reviewer='user', *, model=_KEEP, effort=_KEEP, collaboration=_KEEP, instructions=_KEEP, extra_roots=_KEEP):
        """Verify an idle chat's new grant, keeping sends blocked until saved.

        The UI persists the returned record on its own thread and then confirms
        it. A failed save must never enable a broader runtime permission (#184).
        """
        if not isinstance(record, OwnSession) or record.provider != self.provider_id or record.started is not True:
            raise CodexRpcError('Only owned Codex chats can change permissions')
        roots = record.provider_options.get('extra_roots', ()) if extra_roots is _KEEP else extra_roots
        for root in roots:
            if root in record.provider_options.get('extra_roots', ()) and platform_paths.codex_workspace_root(root) != root:
                raise CodexRpcError('A saved additional folder moved; remove it before choosing a new grant')
        policy = CodexPolicy.choose(record.cwd, sandbox, approval_policy, approvals_reviewer, roots)
        saved_options = dict(record.provider_options)
        if extra_roots is not _KEEP:
            saved_options['extra_roots'] = [r for r in saved_options.get('extra_roots', ()) if r in policy.extra_roots]
        CodexOwnedThreads._saved_options(replace(record, provider_options=saved_options))
        native_id = record.cli_session_id
        # Change Permission Mode can leave Plan and change the grant at once
        # (#596, decision 17): that's a permission change, with all of one's
        # care (the remembered approvals cleared first, a failure latched).
        grant_changes = (policy.sandbox, policy.approval, policy.reviewer) != (
            saved_options.get('sandbox', 'read-only'), saved_options.get('approval_policy', 'on-request'),
            saved_options.get('approvals_reviewer', 'user'))
        subject = ('mode' if collaboration is not _KEEP and not grant_changes else
                   'settings' if model is not _KEEP or effort is not _KEEP else 'permissions')
        with self._lock:
            proof = self._proofs.get(native_id)
            problem = self._problems.get(native_id)
            state = self._executor.snapshot(proof) if proof is not None and self._executor is not None else None
            if (self._stop.is_set() or native_id in self._reopening or native_id in self._sending
                    or native_id in self._stopping or native_id in self._pending_dispatch
                    or self._queues.get(native_id)
                    or (state is not None and state.status not in ('idle', 'completed', 'failed', 'interrupted'))):
                raise CodexRpcError('Wait until this Codex chat has no work in progress')
            if problem and proof is not None and proof.connection.owns_runtime(proof) and not self._policy_recovery(native_id, proof):
                raise CodexRpcError('Use Stop to recheck this Codex chat\'s connection and turn status first.')
            saved_record = replace(record, provider_options=dict(record.provider_options))
            expected = self._policy_recoveries[native_id][2] if self._policy_recovery(native_id, proof) else (
                proof.record() if proof is not None and proof.connection.owns_runtime(proof) else saved_record)
            saved_record = replace(expected, provider_options=dict(expected.provider_options))
            empty = native_id in self._new_threads and state is not None and not state.turn_id
            self._reopening.add(native_id)
        try:
            if subject == 'permissions':
                # First, on purpose (#184): a resume below can put the new grant
                # on the real thread and then fail, so waiting for the checks
                # could leave old approvals answering under a grant they were
                # never given for. A failed change costs you a question asked
                # again, never a command run without one.
                with self._permission_lock:
                    self.permission_store.clear(native_id)
            connection, _ = self._binding()
            lifecycle = CodexOwnedThreads(connection)
            if proof is not None and connection.owns_runtime(proof):
                self._require_saved_policy(record, expected)
                lifecycle.verify_loaded(proof, empty=empty, retained_roots=tuple(
                    r for r in proof.policy.extra_roots if r in policy.extra_roots))
            else:
                # A saved mode may no longer be available. An unloaded chat
                # can resume directly with the newly selected mode.
                options = dict(record.provider_options, sandbox=policy.sandbox,
                               approval_policy=policy.approval, extra_roots=list(policy.extra_roots))
                if instructions is not _KEEP:
                    options['instructions'] = instructions
                options.pop('workspace_root', None)
                options.pop('approvals_reviewer', None)
                if policy.workspace_root:
                    options['workspace_root'] = policy.workspace_root
                if policy.reviewer != 'user':
                    options['approvals_reviewer'] = policy.reviewer
                proof = lifecycle.resume(replace(record, cwd=policy.workspace_root or record.cwd,
                                                 provider_options=options))
                # Keep the loaded owner available for recovery even if the
                # subsequent verification or persistence fails. Its selected
                # grant stays blocked; recovery independently verifies the
                # original saved record before activating that grant.
                with self._lock:
                    self._proofs[native_id] = proof
                    self._new_threads.discard(native_id)
            # Resuming an already loaded thread returns its old settings and
            # ignores overrides. Verify the requested grant in an empty,
            # ephemeral thread instead; every real turn explicitly pins it.
            # This also works before the owned chat has any saved history.
            checked = lifecycle.start(policy.workspace_root or record.cwd, record.title, ephemeral=True,
                # A chat on Codex's default stays on it (#596, decision 19).
                model=proof.saved_model if model is _KEEP else model,
                effort=proof.saved_effort if effort is _KEEP else effort, sandbox=policy.sandbox,
                approval_policy=policy.approval, approvals_reviewer=policy.reviewer,
                mcp_servers=proof.mcp_servers, apps=proof.apps, extra_roots=policy.extra_roots,
                instructions=proof.instructions if instructions is _KEEP else instructions,
                collaboration=proof.collaboration if collaboration is _KEEP else collaboration,
                allow_retired=model is _KEEP and effort is _KEEP)
            if checked.policy != policy:
                raise CodexRpcError('Changed Codex workspace scope could not be verified')
            if (model is not _KEEP or effort is not _KEEP) and checked.effort is None:
                # A null effective effort means the model default, not the
                # old loaded thread's explicit override. Pin the catalog value.
                from .codex_models import read_models
                from .codex_billing import is_api
                if is_api(connection):
                    from ..openai_prices import model_choices
                    models = model_choices(read_models(connection))
                else:
                    models = read_models(connection)
                choice = next((m for m in models if m.model == checked.model), None)
                if choice is None:
                    raise CodexRpcError('Codex model effort could not be verified')
                checked = replace(checked, effort=choice.default_effort or None)
            updated = replace(proof, cwd=checked.cwd, policy=checked.policy,
                              model=checked.model, effort=checked.effort, saved_effort=checked.saved_effort,
                              saved_model=checked.saved_model,
                              collaboration=checked.collaboration, instructions=checked.instructions,
                              unavailable_mode=proof.unavailable_mode if collaboration is _KEEP else None)
            change = PreparedCodexPolicy(updated, proof, saved_record, problem, subject)
            with self._lock:
                if self._stop.is_set():
                    raise CodexRpcError('Codex chats are closing')
                if self._problems.get(native_id) != problem:
                    raise CodexRpcError('Codex connection or turn status changed while checking permissions')
                self._policy_changes[native_id] = change
            return change
        except Exception as error:
            with self._lock:
                self._reopening.discard(native_id)
                # A model, effort or mode is only tried in an empty temporary
                # thread, and any resume above used the saved settings, so a
                # failure changed nothing and the chat can go on sending. Only
                # a resume can have put a changed grant on the real thread.
                if subject == 'permissions' and self._problems.get(native_id) == problem:
                    # The chat exists here, unlike New Session, so say how to
                    # clear the latch (#257): Stop rechecks the saved grant,
                    # or resumes a chat that is not loaded here.
                    reason = safe_reason(error) or "Codex didn't confirm the new permissions."
                    gone = isinstance(error, CodexTurnRejected) and error.code == 'thread_gone'
                    if STOP_TO_RECHECK not in reason and not gone:  # Stop can't bring it back (#625)
                        reason += ' ' + STOP_TO_RECHECK
                    self._problems[native_id] = reason
                    if proof is not None and self._proofs.get(native_id) is proof and proof.connection.owns_runtime(proof):
                        self._policy_recoveries[native_id] = (proof, reason, saved_record)
            self._notify(native_id)
            raise

    def finish_policy(self, change, saved):
        if not isinstance(change, PreparedCodexPolicy) or type(saved) is not bool:
            raise ValueError('Invalid Codex permission confirmation')
        native_id = change.proof.native_id
        with self._lock:
            if self._policy_changes.get(native_id) is not change:
                raise CodexRpcError('This Codex permission change is no longer pending')
            del self._policy_changes[native_id]
            self._reopening.discard(native_id)
            verified = (not self._stop.is_set() and change.previous.connection.owns_runtime(change.previous)
                        and self._problems.get(native_id) == change.problem)
            if saved and verified:
                if (change.proof.model, change.proof.effort, change.proof.saved_effort, change.proof.policy, change.proof.collaboration, change.proof.instructions) != (
                        change.previous.model, change.previous.effort, change.previous.saved_effort, change.previous.policy, change.previous.collaboration, change.previous.instructions):
                    self._settings_pending.add(native_id)
                change.proof.connection._accept_owned_thread(change.proof)
                self._proofs[native_id] = change.proof
                self._problems.pop(native_id, None)
                self._policy_recoveries.pop(native_id, None)
            elif change.subject != 'permissions' and verified:
                pass  # Not saved: the record went back and the proof never moved.
            elif self._problems.get(native_id) == change.problem:
                reason = (f"The new {_CHANGING[change.subject]} couldn't be saved, or Codex didn't "
                          'confirm the change. ' + STOP_TO_RECHECK)
                self._problems[native_id] = reason
                if verified and self._proofs.get(native_id) is change.previous:
                    self._policy_recoveries[native_id] = (change.previous, reason, change.saved_record)
        self._notify(native_id)

    def prepare_chat_options(self, record, instructions, folders):
        options = record.provider_options
        return self.prepare_policy(record, options.get('sandbox', 'read-only'),
            options.get('approval_policy', 'on-request'), options.get('approvals_reviewer', 'user'),
            instructions=instructions, extra_roots=folders)

    def prepare_settings(self, record, model, effort):
        """The same persistence barrier as a permission change (#467)."""
        options = record.provider_options
        return self.prepare_policy(record, options.get('sandbox', 'read-only'),
            options.get('approval_policy', 'on-request'), options.get('approvals_reviewer', 'user'),
            model=model, effort=effort)

    def fork_at(self, source, title, turn_id, before=False, own=None):
        from .codex_features import verify_anchor
        if source.provider != self.provider_id or type(before) is not bool:
            raise ValueError('A Codex source chat is required')
        connection, _ = self._binding()
        verify_anchor(connection, source.cli_session_id, turn_id, before=before)
        kept = self._kept_settings(source, own)
        # The original's own model counts even if Codex has retired it since:
        # the copy is that chat going on, as Stop's recheck is (#467).
        return self.fork(source, title, allow_retired=True, **kept,
                         **{'before_turn_id' if before else 'last_turn_id': turn_id})

    def prepare_mode(self, record, mode):
        if mode not in ('default', 'plan'):
            raise ValueError('Invalid Codex collaboration mode')
        options = record.provider_options
        return self.prepare_policy(record, options.get('sandbox', 'read-only'),
            options.get('approval_policy', 'on-request'), options.get('approvals_reviewer', 'user'),
            collaboration=mode)

    def copy_with_tools(self, source, title, names, apps=(), own=None):
        """A copy that differs from the original only in its connected tools
        (#596, decision 3): ``names`` and ``apps`` are the copy's whole set."""
        with self._lock:
            proof = self._proofs.get(source.cli_session_id)
            empty = (source.cli_session_id in self._new_threads and proof is not None
                     and not self._executor.snapshot(proof).turn_id and source.cli_session_id not in self._sending)
        kept = dict(self._kept_settings(source, own), mcp_servers=names, apps=apps)
        if empty:
            # A new thread, but the copy keeps the original's mode as a fork
            # would: saved, even if this Codex can't offer it (#596), and its
            # model even if retired since.
            return self.create(source.cwd, title, keep_mode=True, allow_retired=True, **kept)
        return self.fork(source, title, allow_retired=True, **kept)

    def delete(self, record: OwnSession) -> dict:
        """Delete through Codex, never by changing its transcript files (#634).

        The chat isn't reopened first. Codex deletes a thread that isn't
        loaded, or is archived, and shuts down one that is (codex-rs
        thread_delete.rs, 0.163), so a chat is deletable after a restart,
        after a lost reply, archived, or with its folder removed. A chat
        loaded here must be idle, as for any action.

        Raises CodexThreadGone when Codex says it has no such chat (an
        earlier delete whose reply was lost, say), or when it was deleted here
        already and only its entry couldn't be saved. Only Codex's own answer
        counts; a timeout or a lost connection is an ordinary failure, and the
        chat stays."""
        from .codex_features import CodexFeatureError
        from .codex_rpc import missing_thread, CodexDeleteUnanswered
        if not isinstance(record, OwnSession) or record.provider != self.provider_id:
            raise CodexRpcError('Only owned Codex chats can be deleted')
        native_id = record.cli_session_id
        with self._lock:
            deleted = native_id in self._deleted
        if deleted:
            raise CodexThreadGone()
        if record.started is not True:
            # Not for any Codex chat this release makes: it saves them all as
            # started (CodexOwnedThread.record). A guard for an older or
            # hand-edited entry, which has no Codex thread to delete.
            raise CodexThreadGone()
        connection, executor = self._binding()
        with self._lock:
            proof = self._proofs.get(native_id)
            if proof is not None and not connection.owns_runtime(proof):
                proof = None  # loaded on an earlier connection: not loaded on this one
            # As _reopen refuses: anything under way here, or a loaded chat
            # whose turn isn't known to have ended (waiting on an approval,
            # say). Local state only; nothing is asked of Codex first. A chat
            # working in the Codex app or a terminal can't be seen from here.
            state = executor.snapshot(proof) if proof is not None else None
            if (native_id in self._reopening or self._stop.is_set() or native_id in self._sending
                    or native_id in self._stopping or native_id in self._pending_dispatch
                    or self._queues.get(native_id)
                    or (proof is not None and (state is None or state.status not in
                                               ('idle', 'completed', 'failed', 'interrupted')))):
                raise CodexFeatureError('busy')
            # Reserved like any action: Send, Stop and Answer wait.
            self._reopening.add(native_id)
        try:
            result = connection.delete_owned_thread(native_id, proof)
            if not isinstance(result, dict):
                raise CodexFeatureError('failed')
            self._forget_deleted(native_id)
            return result
        except CodexRpcError as error:
            if missing_thread(error, native_id):
                self._forget_deleted(native_id)
                raise CodexThreadGone() from None
            if getattr(error, 'rpc_code', None) is not None:
                # Codex answered and deleted nothing, so the chat is there,
                # whatever an earlier unanswered delete did.
                self._delete_settled(native_id)
                unknown = error.rpc_code == -32601 or getattr(error, 'unknown_method', False)
                raise CodexFeatureError('unsupported' if unknown else 'refused') from None
            if isinstance(error, CodexDeleteUnanswered) or isinstance(error, CodexFeatureError) and error.code == 'failed':
                # Sent, with no answer: it may be gone. Nothing reopens it
                # (to send, or Stop's recheck) until it's deleted again,
                # which is safe to repeat and settles it either way.
                with self._lock:
                    self._delete_unconfirmed.add(native_id)
                    if native_id in self._proofs:
                        self._problems[native_id] = CodexFeatureError.REASONS['delete_unconfirmed']
                raise CodexFeatureError('delete_unconfirmed') from None
            # Not sent (the account check failed, say): nothing changed.
            raise
        finally:
            with self._lock:
                self._reopening.discard(native_id)
            self._notify(native_id)

    def _delete_settled(self, native_id):
        """Codex answered a delete without deleting: the chat is still there,
        so an earlier unanswered delete no longer blocks it."""
        from .codex_features import CodexFeatureError
        with self._lock:
            if native_id in self._delete_unconfirmed:
                self._delete_unconfirmed.discard(native_id)
                if self._problems.get(native_id) == CodexFeatureError.REASONS['delete_unconfirmed']:
                    self._problems.pop(native_id, None)

    def _forget_deleted(self, native_id, proof=None):
        """A deleted thread can authorize nothing more, here or on its connection."""
        with self._lock:
            proof = proof or self._proofs.get(native_id)
            self._deleted.add(native_id)
            self._delete_unconfirmed.discard(native_id)
            self._proofs.pop(native_id, None)
            self._new_threads.discard(native_id)
            self._settings_pending.discard(native_id)
            self._problems.pop(native_id, None)
            self._queues.pop(native_id, None)
        with self._plan_lock:
            self._saved_plans.pop(native_id, None)
            self._saved_reviews.pop(native_id, None)
        if proof is not None:
            proof.connection._forget_owned_thread(proof)

    def feature(self, record, method, arguments=None):
        """Explicit native controls, serialized with sends and policy changes.
        Never deletion: only delete() sends that (#634)."""
        from .codex_features import ACTIVE_SAFE_METHODS, CodexFeatureError, validate_action
        proof, executor = self._context(record, allow_reopening=True)
        params = dict(arguments or {}, threadId=proof.native_id)
        validate_action(method, params)
        # Reserving the chat refuses Stop, Send and Answer, and an RPC can take
        # 20 seconds, so only what really needs an idle chat reserves it.
        idle_only = method not in ACTIVE_SAFE_METHODS
        with self._lock:
            if method == 'thread/compact/start' and proof.native_id in self._settings_pending:
                raise CodexFeatureError('settings_pending')
            if (self._proofs.get(proof.native_id) is not proof
                    or proof.native_id in self._reopening or self._stop.is_set()
                    or (idle_only and (proof.native_id in self._sending or proof.native_id in self._stopping
                        or proof.native_id in self._pending_dispatch or self._queues.get(proof.native_id)
                        or executor.snapshot(proof).status == 'inProgress'))):
                raise CodexFeatureError('busy')
            if idle_only:
                self._reopening.add(proof.native_id)
        starts_turn = method == 'thread/compact/start'
        try:
            if starts_turn:
                executor.expect_native_turns(proof)
            result = proof.connection.request(method, params)
            if not isinstance(result, dict):
                raise CodexFeatureError('failed')
            if method == 'thread/backgroundTerminals/list':
                rows, cursors = [], set()
                for _ in range(100):
                    if not isinstance(result.get('data'), list) or len(result['data']) > 100:
                        raise CodexFeatureError('failed')
                    rows.extend(result['data'])
                    cursor = result.get('nextCursor')
                    if cursor is None:
                        result = {'data': rows}
                        break
                    if not isinstance(cursor, str) or not cursor or cursor in cursors:
                        raise CodexFeatureError('failed')
                    cursors.add(cursor)
                    result = proof.connection.request(method, dict(params, cursor=cursor, limit=100))
                else:
                    raise CodexFeatureError('failed')
            if not proof.connection.owns_runtime(proof):
                raise CodexFeatureError('unavailable')
            return result
        except CodexRpcError as error:
            refused = getattr(error, 'rpc_code', None) is not None  # Codex answered: nothing was done
            if starts_turn and (refused or isinstance(error, CodexTurnRejected)):
                executor.cancel_native_turns(proof)
            if refused:
                unknown = error.rpc_code == -32601 or getattr(error, 'unknown_method', False)
                raise CodexFeatureError('unsupported' if unknown else 'refused') from None
            uncertain = (isinstance(error, CodexFeatureError) and error.code in ('failed', 'unavailable')
                         or not isinstance(error, (CodexFeatureError, CodexTurnRejected)))
            # Not for what's safe beside a turn: a lost answer about a goal or
            # a terminal says nothing about the turn, and latching a problem
            # would throw away its queue and stop its approvals.
            if idle_only and uncertain:
                with self._lock:
                    self._problems[proof.native_id] = 'Codex could not confirm the operation. ' + STOP_TO_RECHECK
            raise
        finally:
            if idle_only:
                with self._lock:
                    self._reopening.discard(proof.native_id)
                self._notify(proof.native_id)

    def _context(self, record, *, allow_problem=False, allow_reopening=False):
        if not isinstance(record, OwnSession) or record.provider != self.provider_id or record.started is not True:
            raise CodexNotSent('Only Codex chats started here can do this.')
        with self._lock:
            proof, executor = self._proofs.get(record.cli_session_id), self._executor
            reopening = record.cli_session_id in self._reopening
            problem = self._problems.get(record.cli_session_id)
        if problem and not allow_problem:
            raise CodexRuntimeProblem(problem)
        if (record.provider != self.provider_id or proof is None or executor is None
                or (reopening and not allow_reopening) or not proof.connection.owns_runtime(proof)):
            # Said for Stop and answers too, not only a send (#701).
            raise CodexNotSent('Reopen this Codex chat first.')
        return proof, executor

    def selected_apps(self, native_id):
        with self._lock:
            proof = self._proofs.get(native_id)
            return proof.apps if proof is not None else ()

    def session_tool_owner(self, caller):
        with self._lock:
            return next((p.native_id for p in self._proofs.values()
                if p.session_tool_caller == caller and p.connection.owns_runtime(p)), None)

    def tools_context(self, native_id):
        with self._lock:
            proof = self._proofs.get(native_id)
        if proof is None or not proof.connection.owns_runtime(proof):
            from .codex_features import CodexFeatureError
            raise CodexFeatureError('unavailable')
        return proof.connection, proof.allowed_tools

    def known(self, native_id):
        with self._lock:
            return native_id in self._proofs

    def prepare(self, record):
        """Opening a known chat must not reconnect or replay its lifecycle.

        A failed readiness check is not evidence that its native turn ended.
        Keep the existing owner/stream intact, including uncertain turns (#247).
        """
        if not isinstance(record, OwnSession) or record.provider != self.provider_id:
            raise CodexRpcError('Only owned Codex chats can be prepared')
        with self._lock:
            unconfirmed = record.cli_session_id in self._delete_unconfirmed
        if unconfirmed:
            # Loaded or not, it may be gone: say what settles it (#634).
            from .codex_features import CodexFeatureError
            raise CodexFeatureError('delete_unconfirmed')
        if self.known(record.cli_session_id):
            if not self.ready(record):
                raise CodexRpcError('Codex connection or turn status is uncertain. Automatic resume is disabled.')
            return record
        return self.reopen(record)

    def ready(self, record):
        try:
            self._context(record)
            return True
        except CodexRpcError:
            return False

    def send(self, record, text):
        if not isinstance(text, str) or not text.strip():
            raise ValueError('Enter a message of at most 32000 characters')
        if len(text) > MAX_MESSAGE_CHARS:
            raise CodexMessageTooLong(len(text))
        from .codex_input import CodexInput
        try:
            # A separate object per occurrence, even for identical text.
            # Validate files before taking the lock shared by all chats.
            parts = text.items()[1:] if isinstance(text, CodexInput) else ()
            occurrence = CodexInput(str(text), parts,
                                    original=getattr(text, "original_text", None),
                                    draft=getattr(text, "draft_text", None),
                                    attachments=getattr(text, "attachment_paths", ()))
        except (ValueError, OSError):
            raise CodexTurnRejected('input_unavailable') from None
        proof, executor = self._context(record)
        native_id = proof.native_id
        with self._lock:
            # _context's checks again, now under the lock: still refusals
            # before anything is written, so the window gives back what was
            # attached (#701).
            if self._stop.is_set():
                raise CodexNotSent('Codex chats are closing, so nothing was sent.')
            if self._problems.get(native_id):
                raise CodexRuntimeProblem(self._problems[native_id])
            if native_id in self._stopping:
                raise CodexNotSent('This Codex turn is still stopping, so nothing was sent. '
                                   'Send it again in a moment.')
            if (native_id in self._reopening or self._proofs.get(native_id) is not proof
                    or self._executor is not executor):
                raise CodexNotSent('Reopen this Codex chat before sending. Nothing was sent.')
            active = executor.snapshot(proof).status == 'inProgress' or native_id in self._sending
            if active:
                queue = self._queues.setdefault(native_id, [])
                if len(queue) >= 20 or sum(map(len, queue)) + len(text) > 128000:
                    raise ValueError('This Codex chat has too many queued messages')
                queue.append(occurrence)
                queued = True
            else:
                self._sending.add(native_id)
                queued = False
        if queued:
            self._notify(native_id)
        else:
            self._start(proof, executor, text)
        return queued

    @staticmethod
    def _codex_default(connection, cwd):
        """The model and effort a new chat in ``cwd`` would get with none
        chosen: the model in the user's Codex settings, else the one Codex's
        catalog marks as its default; the effort set in their settings if
        that model takes it, else the model's own default."""
        from .codex_models import read_models
        config = connection.request('config/read', {'cwd': cwd}).get('config')
        config = config if isinstance(config, dict) else {}
        models = read_models(connection)
        named = config.get('model')
        model = named if isinstance(named, str) and named.strip() else next(
            (m.model for m in models if m.is_default), None)
        if model is None:
            return None, None
        choice = next((m for m in models if m.model == model), None)
        effort = config.get('model_reasoning_effort')
        if choice is not None and effort not in choice.efforts:
            effort = choice.default_effort
        return model, effort if isinstance(effort, str) and effort.strip() else None

    def _follow_default(self, proof):
        """A chat on Codex's default goes to whatever that is now before each
        turn, not the model it had when it started (#596, decision 19). Each
        turn pins its model, so the change needs no new thread. If the default
        can't be read, the turn goes on the model it has: never a refusal."""
        if proof.saved_model is not None:
            return proof
        try:
            model, effort = self._codex_default(proof.connection, proof.cwd)
        except Exception as error:  # noqa: BLE001 - a lookup, never a reason not to send
            record_failure(error)
            return proof
        # The same model keeps the effort Codex gave it; a new one takes the
        # effort Codex would give it in a new chat.
        if model is None or model == proof.model:
            return proof
        followed = replace(proof, model=model, effort=effort)
        with self._lock:
            # Not once Stop has come in: it holds this proof, and the turn
            # it stops goes on the model it had.
            if (self._proofs.get(proof.native_id) is not proof or not proof.connection.owns_runtime(proof)
                    or proof.native_id in self._stopping):
                return proof
            proof.connection._accept_owned_thread(followed)
            self._proofs[proof.native_id] = followed
        return followed

    def _start(self, proof, executor, text, *, automatic=False):
        native_id = proof.native_id
        self._notify(native_id)
        rejected = False
        rejection_reason = ''
        proof = self._follow_default(proof)
        try:
            executor.start(proof, text)
            with self._lock:
                self._settings_pending.discard(native_id)
                stopping = native_id in self._stopping
            if stopping:
                executor.interrupt(proof)
        except (CodexTurnRejected, CodexMessageTooLong, CodexNotSent) as error:
            # No prompt was sent, so a fresh verified retry is safe. Do not
            # latch an uncertain-turn problem or make this chat unrecoverable.
            # CodexNotSent too: refused before the request was written (the
            # connection not ready), so the window gives back what was attached.
            rejected = True
            rejection_reason = str(error)
            raise
        except CodexConnectionFailure as error:
            with self._lock:
                self._problems[native_id] = safe_reason(error)
            raise
        except Exception:
            with self._lock:
                self._problems[native_id] = 'Could not confirm this Codex turn. Use Stop to recheck this chat, and check its reply before sending again.'
            raise CodexRpcError(self._problems[native_id]) from None
        finally:
            with self._lock:
                # Drain rejection recovery and release its reservation together.
                # A concurrent send must not join a queue after it was drained.
                remaining = tuple(self._queues.pop(native_id, ())) if rejected else ()
                self._sending.discard(native_id)
                if executor.snapshot(proof).status != 'inProgress':
                    self._stopping.discard(native_id)
            recovery = (((text,) if automatic else ()) + remaining) if rejected else ()
            self._notify(native_id, unsent=recovery, notice=rejection_reason if automatic else '')
            if not rejected:
                self._advance(proof, executor)

    def _advance(self, proof, executor):
        native_id = proof.native_id
        state = executor.snapshot(proof)
        with self._lock:
            if (self._stop.is_set() or native_id in self._sending or native_id in self._stopping
                    or native_id in self._reopening or self._proofs.get(native_id) is not proof
                    or self._executor is not executor
                    or native_id in self._problems or native_id in self._steering
                    or not self._queues.get(native_id) or state.status != 'completed'):
                return
            text = self._queues[native_id].pop(0)
            if not self._queues[native_id]:
                del self._queues[native_id]
            self._sending.add(native_id)
            reservation = object()
            self._pending_dispatch[native_id] = (reservation, text)
        def send_next():
            with self._lock:
                pending = self._pending_dispatch.get(native_id)
                if pending is None or pending[0] is not reservation:
                    return  # Stop cancelled this reservation; do not touch a later send
                del self._pending_dispatch[native_id]
            try:
                self._start(proof, executor, text, automatic=True)
            except (CodexTurnRejected, CodexMessageTooLong, CodexNotSent):
                # _start recovered this prompt plus its remaining queue FIFO
                # for every refusal it treats as one; giving it back here too
                # returned it twice.
                pass
            except Exception:
                # An automatic queued dispatch has no send-result UI callback
                # to recover its text. Return it for deliberate reconciliation,
                # including uncertain sends, without ever replaying it.
                self._notify(native_id, unsent=(text,), uncertain_first=True)
        self._launch_queued(send_next)

    def take_queued(self, record, index, expected):
        """Remove exactly the occurrence the UI selected (#526), without an RPC.

        The queue belongs to this runtime. Dispatch, Stop and steering share
        its lock; a stale row or a steer in flight leaves the queue untouched.
        Native images and skills travel back with the text for editing.
        """
        proof, executor = self._context(record)
        native_id = proof.native_id
        with self._lock:
            queue = self._queues.get(native_id, [])
            if (self._stop.is_set() or self._proofs.get(native_id) is not proof
                    or self._executor is not executor or native_id in self._reopening
                    or native_id in self._stopping or native_id in self._steering
                    or self._problems.get(native_id)
                    or type(index) is not int or not 0 <= index < len(queue)
                    or queue[index] is not expected):
                raise ValueError('The queued messages changed. Select the message again.')
            text = queue.pop(index)
            if not queue:
                del self._queues[native_id]
        self._notify(native_id)
        return text

    def steer(self, record, text, *, index=None):
        """Steer (#239): ``text``, or the queued message at ``index`` (which
        must still be ``text``), into the running turn without stopping it.
        Returns the turn id Codex accepted it into. CodexSteerRefused if
        nothing was sent or Codex refused it as an invalid request (-32600):
        a queued message goes back where it was. Any other error, a timeout
        or a lost connection is unknown: never queued or sent again."""
        if not isinstance(text, str) or not text.strip():
            raise ValueError('Enter a message of at most 32000 characters')
        if len(text) > MAX_MESSAGE_CHARS:
            raise CodexMessageTooLong(len(text))
        # Every check before turn/steer is written refuses: nothing was sent.
        try:
            proof, executor = self._context(record)
        except CodexRpcError:
            raise CodexSteerRefused('unavailable') from None
        native_id = proof.native_id
        with self._lock:
            if (self._stop.is_set() or self._problems.get(native_id)
                    or native_id in self._reopening or self._proofs.get(native_id) is not proof
                    or self._executor is not executor):
                raise CodexSteerRefused('unavailable')
            if native_id in self._stopping:
                raise CodexSteerRefused('stopping')
            if native_id in self._steering:
                raise CodexSteerRefused('busy')
            if index is not None:
                queue = self._queues.get(native_id, [])
                if type(index) is not int or not 0 <= index < len(queue) or queue[index] is not text:
                    raise CodexSteerRefused('changed')
                del queue[index]
                if not queue:
                    del self._queues[native_id]
            self._steering[native_id] = (text, index, self._stops.get(native_id, 0))
        self._notify(native_id)
        accepted = refused = False
        try:
            turn_id = executor.steer(proof, text)
            accepted = True
            return turn_id
        except (CodexSteerRefused, CodexTurnRejected, CodexNotSent) as error:
            # Nothing was taken (CodexNotSent: refused before turn/steer was
            # written, such as signing in again failing): safe to keep it queued.
            refused = error
            raise
        except CodexConnectionFailure as error:
            with self._lock:
                self._problems[native_id] = safe_reason(error)
            raise
        finally:
            unsent = ()
            with self._lock:
                _text, _index, stops = self._steering.pop(native_id)
                if not accepted and index is not None:
                    if (not refused or self._stops.get(native_id, 0) != stops
                            or native_id in self._problems):
                        # Maybe taken (never queue it to go again), or Stop
                        # or a lost connection returned the queue meanwhile:
                        # it goes back to the reply box, and the caller
                        # is told so (``returned``).
                        unsent = (text,)
                        if refused:
                            refused.returned = True
                    else:
                        queue = self._queues.setdefault(native_id, [])
                        queue.insert(min(index, len(queue)), text)
            self._notify(native_id, unsent=unsent, uncertain_first=bool(unsent and not refused))
            # The turn may have ended while Codex answered: the queue goes on.
            self._advance(proof, executor)

    def _launch_queued(self, target):
        threading.Thread(target=target, name='codex-queued-send', daemon=True).start()

    def stop(self, record):
        """Interrupt its turn: the messages that were waiting, unsent, or None
        when nothing was running, on its way or waiting (Stop says so)."""
        # A recorded send problem forbids more sends/answers, but must not
        # prevent interrupting a turn whose identity is already verified.
        proof, executor = self._context(record, allow_problem=True)
        with self._lock:
            # A turn about to start may have just moved this chat to Codex's
            # current default (_follow_default): the same chat on the same
            # connection, so Stop goes on with that proof. Anything else
            # (another connection, a reopen) still has to be reopened.
            current = self._proofs.get(proof.native_id)
            if (proof.native_id in self._reopening or current is None
                    or current.connection is not proof.connection):
                raise CodexRpcError('Reopen this Codex chat before stopping')
            proof = current
            repeated = proof.native_id in self._stopping and proof.native_id not in self._sending
            self._stops[proof.native_id] = self._stops.get(proof.native_id, 0) + 1
            pending = self._pending_dispatch.pop(proof.native_id, None)
            unsent = ((pending[1],) if pending is not None else ()) + tuple(self._queues.pop(proof.native_id, ()))
            if pending is not None:
                self._sending.discard(proof.native_id)
            running = (proof.native_id in self._sending
                       or executor.snapshot(proof).status == 'inProgress')
            if running:
                self._stopping.add(proof.native_id)
        try:
            if repeated:
                executor.reconcile_stop(proof)
                with self._lock:
                    self._stopping.discard(proof.native_id)
            else:
                executor.interrupt(proof)
        finally:
            if not proof.connection.owns_runtime(proof):
                with self._lock:
                    self._stopping.discard(proof.native_id)
            # Queue recovery does not depend on the interrupt acknowledgement.
            self._notify(proof.native_id, unsent=unsent)
        return unsent if running or repeated or pending is not None or unsent else None

    def answer(self, record, request, result):
        proof, executor = self._context(record)
        with self._permission_lock:
            key = (proof.native_id, request.turn_id, request.request_id)
            self._permission_evaluated.add(key)
            self._permission_pending.discard(key)
        executor.answer(proof, request, result)
        self._notify(proof.native_id)

    def _permission_record(self, record):
        if (not isinstance(record, OwnSession)
                or record.provider != self.provider_id or record.started is not True):
            raise CodexRpcError('Remembered Codex approvals require a chat started in The Chat Place')

    def chat_rule_candidate(self, record, request):
        self._permission_record(record)
        proof, executor = self._context(record)
        if not any(r is request for r in executor.waiting(proof)):
            return None
        return candidate(request, proof.cwd)

    def chat_rules(self, record):
        self._permission_record(record)
        with self._permission_lock:
            return self.permission_store.load(record.cli_session_id)

    def remove_chat_rule(self, record, rule_id):
        self._permission_record(record)
        with self._permission_lock:
            if rule_id is None:
                self.permission_store.clear(record.cli_session_id)
                return ()
            rules = self.permission_store.load(record.cli_session_id)
            kept = tuple(r for r in rules if r.rule_id != rule_id)
            if len(kept) == len(rules):
                raise ValueError('That approval is no longer kept')
            self.permission_store.save(record.cli_session_id, kept)
            return kept

    def allow_for_chat(self, record, request):
        self._permission_record(record)
        with self._permission_lock:
            grant_lock = self._manual_permission_locks.setdefault(record.cli_session_id, threading.Lock())
        # Serialize explicit grants for this chat without holding the dispatch
        # lock during sign-in. A failed grant cannot roll back a later one.
        with grant_lock:
            return self._allow_for_chat(record, request)

    def _allow_for_chat(self, record, request):
        with self._permission_lock:
            rule = self.chat_rule_candidate(record, request)
            if rule is None:
                raise ValueError('This request cannot be remembered; open Answer again')
            proof, executor = self._context(record)
            previous = self.permission_store.load(proof.native_id)
            existing = next((r for r in previous if (r.prefix, r.folder, r.shell) == (rule.prefix, rule.folder, rule.shell)), None)
            added = existing is None
            if added:
                self.permission_store.save(proof.native_id, (*previous, rule))
            else:
                rule = existing
            key = (proof.native_id, request.turn_id, request.request_id)
            self._permission_evaluated.add(key)
            self._permission_pending.discard(key)
        try:
            executor.answer(proof, request, request.approval_answer('accept'),
                            dispatch_guard=lambda: self._approval_dispatch(proof, executor, request, rule))
        except CodexApprovalNotSent as error:
            try:
                if added:
                    with self._permission_lock:
                        current = self.permission_store.load(proof.native_id)
                        if rule in current:
                            self.permission_store.save(proof.native_id, tuple(r for r in current if r != rule))
            except Exception:
                with self._lock:
                    self._problems[proof.native_id] = CodexRememberedApprovalError.REASONS['cleanup_failed']
                self._notify(proof.native_id)
                raise CodexRememberedApprovalError('cleanup_failed') from error
            raise CodexRememberedApprovalError('not_sent') from error
        except Exception as error:
            with self._permission_lock:
                try:
                    kept = rule in self.permission_store.load(proof.native_id)
                except (OSError, ValueError, UnicodeError):
                    kept = True  # A failed read is not evidence of removal.
            problem = CodexRememberedApprovalError('kept_uncertain' if kept else 'removed_uncertain')
            with self._lock:
                self._problems[proof.native_id] = str(problem)
            self._notify(proof.native_id)
            raise problem from error
        # The explicit grant also applies to siblings already waiting now. A
        # later storage recovery or unrelated change must never reconsider one.
        with self._permission_lock:
            for sibling in executor.waiting(proof):
                if (sibling is not request and matches(rule, sibling, proof.cwd)
                        and (proof.native_id, sibling.turn_id, sibling.request_id) not in self._permission_pending):
                    self._permission_evaluated.discard((proof.native_id, sibling.turn_id, sibling.request_id))
        self._auto_answer(proof, executor)
        self._notify(proof.native_id)
        return rule

    @contextmanager
    def _approval_dispatch(self, proof, executor, request, rule, *, automatic=False):
        with self._permission_lock:
            key = (proof.native_id, request.turn_id, request.request_id)
            with self._lock:
                available = (not self._stop.is_set() and not self._problems.get(proof.native_id)
                    and proof.native_id not in self._reopening and proof.native_id not in self._stopping
                    and self._proofs.get(proof.native_id) is proof and self._executor is executor)
            if (not available or not proof.connection.owns_runtime(proof)
                    or not any(r is request for r in executor.waiting(proof))
                    or automatic and key not in self._permission_pending):
                raise CodexApprovalNotSent('Codex request is no longer eligible')
            try:
                kept = rule in self.permission_store.load(proof.native_id)
            except (ValueError, OSError, UnicodeError):
                kept = False
            if not kept:
                raise CodexApprovalNotSent('The remembered approval was removed or could not be read')
            yield  # Removal and the final wire enqueue share this short lock.

    def _launch_approval(self, target):
        threading.Thread(target=target, name='codex-remembered-approval', daemon=True).start()

    def _auto_answer(self, proof, executor):
        with self._permission_lock:
            pending = executor.waiting(proof)
            with self._lock:
                if (self._stop.is_set() or self._problems.get(proof.native_id)
                        or proof.native_id in self._reopening or proof.native_id in self._stopping
                        or executor is not self._executor or self._proofs.get(proof.native_id) is not proof):
                    return False
                # A listener from a replaced binding cannot erase the current
                # executor's already-checked requests (#338).
                live_turns = {r.turn_id for r in pending}
                self._permission_evaluated = {key for key in self._permission_evaluated
                                            if key[0] != proof.native_id or key[1] in live_turns}
                fresh = tuple(r for r in pending if (proof.native_id, r.turn_id, r.request_id) not in self._permission_evaluated)
                if not fresh:
                    return False
                keys = {(proof.native_id, r.turn_id, r.request_id) for r in fresh}
                self._permission_evaluated.update(keys)  # Even a read failure is a final evaluation.
                self._permission_pending.update(keys)
        self._launch_approval(lambda: self._answer_remembered(proof, executor, fresh))
        return True

    def _answer_remembered(self, proof, executor, pending):
        try:
            self._process_remembered(proof, executor, pending)
        except Exception as error:
            record_failure(error)
        finally:
            # Include selection and the first notification: neither can leave
            # a waiting request hidden if it fails unexpectedly (#338).
            with self._permission_lock:
                self._permission_pending.difference_update(
                    (proof.native_id, r.turn_id, r.request_id) for r in pending)
            try:
                self._notify(proof.native_id)
            except Exception as error:
                record_failure(error)

    def _process_remembered(self, proof, executor, pending):
        with self._permission_lock:
            try:
                rules = self.permission_store.load(proof.native_id)
            except (ValueError, OSError, UnicodeError):
                rules = ()
            selected = {}
            for request in pending:
                key = (proof.native_id, request.turn_id, request.request_id)
                rule = next((r for r in rules if matches(r, request, proof.cwd)), None)
                if rule is not None and key in self._permission_pending:
                    selected[key] = rule
                else:
                    self._permission_pending.discard(key)
        # Unmatched requests are available to Answer before any slow sign-in
        # check for a matching sibling begins.
        self._notify(proof.native_id)
        for request in pending:
            key = (proof.native_id, request.turn_id, request.request_id)
            try:
                rule = selected.get(key)
                if rule is None:
                    continue
                try:
                    executor.answer(proof, request, request.approval_answer('accept'), dispatch_guard=lambda:
                                    self._approval_dispatch(proof, executor, request, rule, automatic=True))
                except CodexApprovalNotSent:
                    continue
                except Exception:
                    with self._lock:
                        self._problems[proof.native_id] = 'Could not confirm an automatic approval. Use Stop to end any running turn and recheck this chat; the answer will not be resent.'
                    continue
                with self._lock:
                    notices = self._permission_notices.setdefault(proof.native_id, [])
                    notices.append((request.turn_id, request.request_id,
                                    'Allowed ' + ' '.join(rule.prefix) + ', as you said for this chat.'))
                    del notices[:-128]
            except (ValueError, OSError, UnicodeError):
                pass  # Never infer approval from unreadable state, or retry later.
            finally:
                with self._permission_lock:
                    self._permission_pending.discard(key)
                self._notify(proof.native_id)

    def snapshot(self, native_id, *, unsent=()):
        with self._lock:
            proof, executor = self._proofs.get(native_id), self._executor
            queued = tuple(self._queues.get(native_id, ()))
            steering = (self._steering[native_id][0],) if native_id in self._steering else ()
            problem = self._problems.get(native_id, '')
            sending = native_id in self._sending
            permission_notices = tuple(self._permission_notices.get(native_id, ()))
        if proof is None or executor is None:
            return CodexChatState(native_id, STATUS_UNAVAILABLE)
        state = executor.snapshot(proof)
        permission_notices += tuple((state.turn_id, identity, text)
                                    for identity, text in state.review_notices)
        with self._permission_lock:
            requests = tuple(r for r in state.requests if
                (native_id, r.turn_id, r.request_id) not in self._permission_pending)
        live = proof.connection.owns_runtime(proof) and not problem
        status = (STATUS_UNAVAILABLE if not live or state.status == 'unknown' else
                  NEEDS_YOU if requests else WORKING if sending or state.status == 'inProgress' else IDLE)
        return CodexChatState(native_id, status, state.turn_id, state.status,
                              state.replies, requests, queued, tuple(unsent), problem, state.file_changes,
                              state.started_at, state.activity, state.notice, state.token_usage, state.context_epoch, state.tasks, state.plan_received,
                              permission_notices, getattr(state, 'changed_paths', ()), steering,
                              getattr(state, 'compaction', False), proof.unavailable_mode == 'plan', getattr(state, 'retry', ''), getattr(state, 'reasoning', ()),
                              tools_started=state.tools_started, edits_made=state.edits_made,
                              progress=getattr(state, 'progress', ()), model=proof.model)

    def _notify(self, native_id, *, unsent=(), notice='', uncertain_first=False):
        if not self._stop.is_set():
            state = self.snapshot(native_id)
            with self._lock:
                terminal = (state.turn_id, state.outcome)
                proof = self._proofs.get(native_id)
                current = self._executor.snapshot(proof) if proof is not None and self._executor is not None else None
                same_turn = current is not None and (current.turn_id, current.status) == terminal
                fresh_terminal = (same_turn and native_id not in self._sending
                    and state.outcome in ('failed', 'interrupted', 'unknown')
                    and self._flushed_turns.get(native_id) != terminal)
                if (state.problem and self._problems.get(native_id) == state.problem) or fresh_terminal:
                    self._flushed_turns[native_id] = terminal
                    pending = self._pending_dispatch.pop(native_id, None)
                    if pending is not None:
                        self._sending.discard(native_id)
                    unsent = (tuple(unsent) + ((pending[1],) if pending is not None else ())
                              + tuple(self._queues.pop(native_id, ())))
            with self._plan_lock:
                state = self.snapshot(native_id)
                # Saving is only for showing later. If it fails the window must
                # still hear this, with any message taken from the queue above.
                try:
                    self._save_for_later(native_id, state)
                except Exception as error:
                    record_failure(error)
            if unsent:
                state = self.snapshot(native_id, unsent=unsent)
                if uncertain_first:
                    state = replace(state, uncertain_first=True)
            if notice:
                state = replace(state, notice=notice)
            try:
                self._on_update(state)
            except Exception:
                pass  # a closing UI cannot change execution or replay a prompt

    def _save_for_later(self, native_id, state):
        if native_id in self._deleted:
            # Deleted permanently (#634): its saved task list and reviews are
            # removed with its entry, and a late update mustn't write them
            # back. (_forget_deleted adds to the set before the store goes.)
            return
        # A kept approval's notice is named by Codex's request id, a number,
        # not a review's text. Raising here ended the listener and hung the turn.
        # Saved-rule approvals are kept too, under a "saved-rule:" name, so
        # Lists, Approvals has them after a restart (#564). Each row keeps
        # its own turn: saved-rule notices span the chat's turns.
        from ..approvals import history_identity
        # The history file refuses an empty field, and one bad row would
        # make the whole file unreadable, so only whole rows are kept.
        reviews = tuple((str(row[0]), history_identity(row[1]), row[2])
                        for row in state.permission_notices
                        if row[0] and isinstance(row[2], str) and row[2] and len(row[2]) <= 10000)
        # Only rows this run hasn't written yet: passing them all again
        # would add back rows the file had trimmed, out of order, and
        # rewrite it on every change. Written as they arrive, the file
        # stays in the order things happened (#564 review).
        written = self._saved_reviews.setdefault(native_id, set())
        fresh = [row for row in reviews if row[:2] not in written]
        if fresh:
            try:
                for turn in dict.fromkeys(row[0] for row in fresh):
                    self.review_store.remember(native_id, turn,
                                               [(row[1], row[2]) for row in fresh if row[0] == turn])
                written.update(row[:2] for row in fresh)
            except (OSError, ValueError):
                pass  # Never interrupt execution to save display history.
        if state.plan_received:
            signature = (state.turn_id, tuple((t.task_id, t.subject, t.status) for t in state.tasks))
            if self._saved_plans.get(native_id) != signature:
                try:
                    self.plan_store.save(native_id, state.turn_id, state.tasks)
                    self._saved_plans[native_id] = signature
                except (OSError, ValueError):
                    # Progress persistence must never cancel a running turn.
                    pass

    def _listen(self, connection, executor):
        """One listener serves every chat on the connection, so a failure with
        one chat is recorded and goes no further: if the listener ended, every
        Codex chat would stop updating with nothing said."""
        while not self._stop.wait(.05):
            try:
                changed = executor.drain()
            except Exception as error:
                record_failure(error)
                with self._lock:
                    affected = [p for p in self._proofs.values() if p.connection is connection]
                    for proof in affected:
                        self._stopping.discard(proof.native_id)
                        self._problems[proof.native_id] = safe_reason(error) or 'Codex connection interrupted. ' + STOP_TO_RECONNECT
                for proof in affected:
                    try:
                        self._notify(proof.native_id)
                    except Exception as failure:
                        record_failure(failure)
                return
            with self._lock:
                proofs = {p.native_id: p for p in self._proofs.values() if p.connection is connection}
            for native_id, proof in proofs.items():
                try:
                    self._listen_to(native_id, proof, executor, changed)
                except Exception as error:
                    record_failure(error)

    def _listen_to(self, native_id, proof, executor, changed):
        auto_answered = self._auto_answer(proof, executor)
        if native_id not in changed and not auto_answered:
            return
        if proof is not None:
            if executor.snapshot(proof).status != 'inProgress':
                with self._lock:
                    if native_id not in self._sending:
                        self._stopping.discard(native_id)
            self._notify(native_id)
            self._advance(proof, executor)

    def close(self):
        self._stop.set()
        with self._lock:
            proofs, executor = tuple(self._proofs.values()), self._executor
            self._queues.clear()
            self._pending_dispatch.clear()
            self._policy_changes.clear()
            self._policy_recoveries.clear()
        if executor is not None:
            for proof in proofs:
                try:
                    executor.interrupt(proof)
                except Exception:
                    pass
        self._managed.close()
        for listener in self._listeners:
            listener.join(timeout=1)
