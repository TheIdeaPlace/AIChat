"""A managed, read-only app-server connection for background workers.

Concurrent list/history requests share one reader and are matched by ID, not
arrival order. Notifications are discarded in this phase. Unexpected server
requests close the connection rather than granting tools or credentials.
No inference or automatic request replay is supported (#184) (#171).
"""
from __future__ import annotations

from dataclasses import dataclass, field, replace
import json
import queue
import re
import threading

from theideaplace_appkit import codex_app_server

from .. import __version__, platform_paths
from .codex_billing import account_matches, config_matches
from .codex_events import decode_event, CodexTokenUsageEvent, CodexEvent, _text
from .codex_requests import (decode_request, decode_resolved, CodexRequestDeclined, COMMAND, FILES, QUESTIONS, ELICITATION,
                             ACCEPT, ACCEPT_SESSION)


class CodexRpcError(RuntimeError):
    """Public diagnostics never include raw RPC payloads or stderr."""


class CodexNotSent(CodexRpcError):
    """Refused before anything was written: the chat needs reopening, or the
    connection isn't ready. Nothing went, so the window gives back what was
    attached (#701). Fixed, app-written words."""


class CodexRuntimeProblem(CodexNotSent):
    """A latched, app-written runtime reason that may be shown to the user.
    Raised before anything is sent, so it's a CodexNotSent too (#701)."""


class CodexApprovalNotSent(CodexRpcError):
    """Approval failed before queueing bytes; manual Answer is still usable."""


class CodexRememberedApprovalError(CodexRpcError):
    REASONS = {
        'not_sent': 'The answer was not sent and no new approval was kept. Open Answer to try again.',
        'kept_uncertain': 'The approval was kept, but its answer could not be confirmed. Use Stop to end any running turn and recheck this chat; the answer will not be resent.',
        'removed_uncertain': 'The approval was removed, but its earlier answer could not be confirmed. Use Stop to end any running turn and recheck this chat; the answer will not be resent.',
        'cleanup_failed': 'The answer was not sent, but removing the new approval failed. Check Chat, Chat Settings, Chat Permissions before continuing.',
    }

    def __init__(self, code):
        self.code = code
        super().__init__(self.REASONS[code])


#: Said after any lost connection: Stop checks the chat's turn and reconnects (#390).
STOP_TO_RECONNECT = "Use Stop to reconnect."


class CodexConnectionFailure(CodexRpcError):
    """Fixed connection reasons, never server payloads or exception text."""
    REASONS = {
        'stream_closed': 'Codex connection interrupted: the stream closed. ' + STOP_TO_RECONNECT,
        'request_timeout': 'Codex connection interrupted: a request timed out. ' + STOP_TO_RECONNECT,
        'write_failed': 'Codex connection interrupted: a request could not be written. ' + STOP_TO_RECONNECT,
        'invalid_protocol': 'Codex connection interrupted: an invalid protocol message was received. ' + STOP_TO_RECONNECT,
        'unsupported_request': 'Codex connection interrupted: an unsupported approval or question was received. ' + STOP_TO_RECONNECT,
    }

    def __init__(self, code):
        self.code = code if code in self.REASONS else 'invalid_protocol'
        super().__init__(self.REASONS[self.code])


#: One Codex message, at most; longer is refused before anything is sent.
MAX_MESSAGE_CHARS = 32_000
#: How long The Chat Place waits for Codex to answer a request, Stop's
#: turn/interrupt included, before treating it as unanswered. Also how long
#: after a Stop Codex may take to end the turn before that's said (#915).
REQUEST_SECONDS = 20.0

#: Every source a chat can come from, for thread/list (it defaults to
#: interactive sources only).
THREAD_SOURCE_KINDS = ('cli', 'vscode', 'exec', 'appServer', 'unknown')


def thread_list_pages(connection, archived, **extra):
    """Each page of thread/list's threads, active or archived, following
    its cursor. ValueError on a malformed page or a bad or repeated cursor,
    so a caller never takes half a list for the whole. ``extra`` adds
    request fields (sortKey, modelProviders)."""
    cursor, cursors = None, set()
    while True:
        params = {'archived': archived, 'limit': 100, 'sourceKinds': list(THREAD_SOURCE_KINDS), **extra}
        if cursor is not None:
            params['cursor'] = cursor
        response = connection.request('thread/list', params)
        data = response.get('data') if isinstance(response, dict) else None
        if not isinstance(data, list):
            raise ValueError('Codex returned an invalid thread list')
        yield data
        cursor = response.get('nextCursor')
        if cursor is None:
            return
        if not isinstance(cursor, str) or not cursor or cursor in cursors:
            raise ValueError('Codex returned invalid or repeated pagination cursor')
        cursors.add(cursor)


class CodexMessageTooLong(CodexRpcError, ValueError):
    """A message over MAX_MESSAGE_CHARS, refused before anything was sent.
    Its words are written to be shown, like CopilotChatError's (#370), so
    safe_reason passes them through; it carries only a character count."""

    def __init__(self, length):
        self.length = length
        super().__init__(f'This message is too long ({length:,} characters; the limit is '
                         f'{MAX_MESSAGE_CHARS:,}). Nothing was sent. Shorten it, or put '
                         "the long part in a file in the chat's folder and ask Codex to read it.")


class CodexRequestTimeout(CodexRpcError):
    REASONS = {'request_timeout': 'Codex request timed out. The connection is still available.'}
    code = 'request_timeout'

    def __init__(self):
        super().__init__(self.REASONS[self.code])


class CodexSteerRefused(CodexRpcError):
    """A steer (#239) refused before anything was sent; fixed reasons are safe to report."""
    REASONS = {
        'not_running': 'Codex had already finished that turn, so the message was not sent.',
        'busy': 'Codex is still taking your last steered message, so this one was not sent. Try again in a moment.',
        'stopping': 'This Codex turn is stopping, so the message was not sent.',
        'changed': 'That queued message changed before it could be steered.',
        'refused': 'Codex did not take the message into its turn, so it was not sent.',
        'unavailable': "This Codex chat isn't ready, so the message was not sent. Use Stop to recheck it.",
    }

    def __init__(self, code):
        self.code = code if code in self.REASONS else 'refused'
        super().__init__(self.REASONS[self.code])


class CodexTurnRejected(CodexRpcError):
    """The inference request was never queued; fixed reasons are safe to report."""
    REASONS = {
        'auto_review_unavailable': ('Codex could not confirm automatic approval review. This Codex version or managed policy '
                                  'may not allow it. No message was sent. Update Codex or choose human review.'),
        'chatgpt_required': 'Codex turns require ChatGPT sign-in.',
        'not_idle': 'Codex is still working on a turn in this chat. No new turn was sent.',
        'awaiting_approval': 'Codex is waiting for you to approve something in this chat. Answer it, then send again. No new turn was sent.',
        'awaiting_input': 'Codex is waiting for your answer to a question in this chat. Answer it, then send again. No new turn was sent.',
        # Anything else: a reply TCP can't read, or a state it doesn't know.
        'status_unclear': "The Chat Place couldn't confirm this Codex chat is free to take a message. If it keeps happening, quit and restart The Chat Place. No new turn was sent.",
        # Not seen yet; Stop can't reload it in place (#448 follow-up).
        'not_loaded': 'Codex closed this chat in the background. Quit and restart The Chat Place to reopen it. No new turn was sent.',
        # #644: copying it would send its history through ChatGPT, which
        # someone who chose another provider (a local model) may not want.
        'other_provider': "This Codex chat was made with a model provider other than ChatGPT, so The Chat Place won't copy it into a ChatGPT chat or ask about it there. Nothing was sent.",
        # #625: confirmed against Codex's own thread list. Stop can't help;
        # Delete Session Permanently removes the entry (#634).
        'thread_gone': "Codex no longer has this chat, so it can't be reopened here. It was deleted in Codex, or it was created here and no message was ever sent in it. Delete Session Permanently, on the Session menu, removes it here. No message was sent.",
        'preflight_failed': 'Codex could not verify this chat before sending. No new turn was sent.',
        'billing_route': 'Codex turns require the default ChatGPT billing route',
        'verified_thread': 'Codex turn requires a verified thread',
        'configuration': 'Codex turn configuration is unavailable',
        'provider': 'Codex turns require the built-in OpenAI provider',
        'command_rules': 'The Chat Place could not check Codex saved command rules. No new turn was sent.',
        'project_rules': 'This folder supplies Codex saved command rules. Choose a folder without project rules, or move those rules out of the project before trying again. No new turn was sent.',
        'mcp_tools': 'Codex external tools could not be verified against this chat\'s selection. No new turn was sent.',
        'mcp_server_removed': 'A connected tool this chat uses is no longer in your Codex configuration. No new turn was sent. Tools, Connected Tools lists it and can make a copy of this chat without it, or you can add it back to Codex\'s config.toml.',
        'input_unavailable': 'An attached image or skill is no longer available. No message was sent. Check the attachments and try again.',
        'input_size': 'This message and its attachments exceed Codex\'s request size limit. Shorten the message or remove attachments. No message was sent.',
        # Likely, not certain: Codex also falls back to read-only when managed
        # requirements allow only read-only, or a profile can't be met (#257).
        'sandbox_unavailable': "Codex reported this chat as read-only, so it can't edit its folder. This usually means Codex's Windows sandbox isn't set up: set it up with Set up Agent sandbox in the Codex app, or with the windows sandbox setting in Codex's config.toml. Otherwise your Codex settings may allow only read-only. Try again, or choose read-only. No new turn was sent.",
    }

    def __init__(self, code, status=''):
        self.code = code if code in self.REASONS else 'preflight_failed'
        # What Codex reported, for the diagnostics log (#448): fixed tokens only.
        self.status = status if isinstance(status, str) and re.fullmatch(r'[A-Za-z, ]{0,120}', status) else ''
        super().__init__(self.REASONS[self.code])


class ApiCreditsRefused(CodexTurnRejected):
    """An app-worded paid refusal, never arbitrary server text (#661)."""
    def __init__(self, text):
        from ..billing import scrub
        super().__init__('billing_route')
        self.text = scrub(text)[:1000]

    def __str__(self):
        return self.text


_ENDED_TURNS = ('completed', 'failed', 'interrupted')
#: How a server says it doesn't know a method. App-server's own parser answers
#: an unknown one with -32600 and serde's "unknown variant", not -32601.
_UNKNOWN_METHOD = re.compile(r'unknown variant|unknown method|method not found', re.IGNORECASE)
#: How thread/delete says it has no such thread: an invalid request (-32600),
#: "thread not found: <id>" (Codex 0.163, codex-rs thread_delete.rs), said
#: only when the thread is neither loaded, saved (archived included) nor in
#: Codex's state database (#634). Other methods' "not loaded" or "no
#: rollout" answers don't count: thread/resume refuses an archived chat, and
#: a chat that exists mustn't be taken for gone.
_MISSING_THREAD = re.compile(r'thread not found: ([A-Za-z0-9_-]{1,128})')
#: Why mcpServer/oauth/login refused, as Codex 0.163 words it, so Sign In can
#: say a fixed sentence of the app's own rather than "could not start" (#729).
#: A server with no dynamic client registration (GitHub's): -32603 "...
#: Dynamic client registration not supported". A stdio server: -32600
#: "OAuth login is only supported for streamable HTTP servers."
_SIGN_IN_REFUSALS = (
    ('no_registration', re.compile(r'dynamic client registration not supported', re.IGNORECASE)),
    ('not_needed', re.compile(r'oauth login is only supported for streamable http', re.IGNORECASE)),
)


class CodexSignInRefused(CodexRpcError):
    """Why Sign In for a configured server can't go ahead, in the app's own
    words (#729). Never Codex's or the server's text."""
    REASONS = {
        'no_registration': ("This service doesn't support signing in through Codex. Give Codex a "
                            "token for it instead: set one in an environment variable and add the "
                            "server with codex mcp add and --bearer-token-env-var, or follow the "
                            "service's own instructions for Codex."),
        'not_needed': ("This tool doesn't need signing in: Codex starts it on this computer "
                       "without an account."),
        'token': ("This tool signs in with a token set up in Codex's configuration, so there's "
                  "nothing to sign in to here. To change the token, change its environment variable."),
        'not_configured': "This server is no longer configured for the chat folder.",
    }

    def __init__(self, code):
        self.code = code if code in self.REASONS else 'not_configured'
        super().__init__(self.REASONS[self.code])


class CodexReconnectRefused(CodexRpcError):
    """Why Reconnect in Connected Tools didn't reconnect a server, in the
    app's own words, each with a next step (#729's acceptance test). Never
    Codex's or the server's text, which can carry the server's own."""
    REASONS = {
        'not_own': ("This chat wasn't started in The Chat Place, so its tools aren't connected "
                    "here and there's nothing to reconnect. Sign In still works. To use a tool "
                    "here, start a Codex chat in The Chat Place and turn the tool on for it."),
        'not_enabled': ("This tool is off for this chat, so there's nothing to reconnect. Copy "
                        "with Tool On makes a copy of the chat with it on."),
        'timeout': ("Codex took too long to reconnect its tools. Press Reconnect to try again; "
                    "a server that has to be downloaded first can take a while the first time."),
        'failed': ("Codex couldn't reconnect its tools. Check the server's settings in Codex "
                   "(codex mcp list, in a terminal, shows them), then press Reconnect again."),
    }

    def __init__(self, code):
        self.code = code if code in self.REASONS else 'failed'
        super().__init__(self.REASONS[self.code])


class CodexDeleteUnanswered(CodexRpcError):
    """thread/delete went to Codex and no answer came back (a timeout, the
    connection closing): it may have been deleted (#634). Raised only once the
    request was sent; a failure before that is raised as it was."""

    def __init__(self):
        super().__init__('Codex did not answer the delete')


def missing_thread(error, native_id) -> bool:
    """Whether Codex answered that ``native_id`` doesn't exist. Only its own
    answer counts: a timeout or a lost connection says nothing either way."""
    return (isinstance(error, CodexRpcError) and getattr(error, 'rpc_code', None) == -32600
            and isinstance(native_id, str) and getattr(error, 'missing_thread', None) == native_id)


def _token(value):
    return value if isinstance(value, str) and re.fullmatch(r'[A-Za-z]{1,40}', value) else 'unknown'


def check_startable(connection, native_id, thread, *, not_loaded=False, check_turns=True):
    """Refuse a new turn unless Codex reports nothing running in the thread.

    'idle' is startable. So is 'systemError' (#448): Codex reports it after a
    turn that ended in an error (a usage limit, a model at capacity) and
    keeps it until the next turn/start, so refusing it left the chat stuck
    for as long as the app-server lived. It's accepted only once the latest
    turn is confirmed ended. 'notLoaded' is startable only where the caller
    resumes the thread itself. 'active' always refuses, saying why."""
    status = thread.get('status') if isinstance(thread, dict) else None
    kind = status.get('type') if isinstance(status, dict) else None
    flags = status.get('activeFlags') if isinstance(status, dict) else None
    flags = [f for f in flags if isinstance(f, str)] if isinstance(flags, list) else []
    said = ' '.join([_token(kind)] + [_token(f) for f in flags[:4]])
    if kind == 'systemError':
        check_turns = True
    elif kind not in (('idle', 'notLoaded') if not_loaded else ('idle',)):
        code = ('awaiting_approval' if 'waitingOnApproval' in flags
                else 'awaiting_input' if 'waitingOnUserInput' in flags
                else 'not_loaded' if kind == 'notLoaded'
                else 'not_idle' if kind == 'active' else 'status_unclear')
        raise CodexTurnRejected(code, said)
    if not check_turns:
        return
    latest = connection.request('thread/turns/list', {
        'threadId': native_id, 'limit': 1, 'sortDirection': 'desc', 'itemsView': 'notLoaded'})
    turns = latest.get('data') if isinstance(latest, dict) else None
    if (not isinstance(turns, list) or len(turns) > 1
            or any(not isinstance(turn, dict) or turn.get('status') not in _ENDED_TURNS for turn in turns)):
        last = turns[0].get('status') if isinstance(turns, list) and turns and isinstance(turns[0], dict) else None
        raise CodexTurnRejected('not_idle' if last == 'inProgress' else 'status_unclear',
                                f'{said}, latest turn {_token(last)}')
    # An error status with no turn at all isn't one a turn ended in.
    if kind == 'systemError' and not turns:
        raise CodexTurnRejected('status_unclear', f'{said}, no turns')


#: Whether an ``account/read`` answer is the account turns accept: a ChatGPT
#: sign-in with the default model provider (app-kit's, #910).
is_chatgpt_account = codex_app_server.is_chatgpt_account


def verify_codex_rule_layers(result):
    count, blocked = platform_paths.codex_rule_inventory(result.get('layers'))
    if count is None:
        raise CodexTurnRejected('command_rules')
    if blocked:
        error = CodexTurnRejected('project_rules')
        error.rules_folder = blocked
        raise error
    return count


def codex_tool_overrides(config, allowed=(), apps=()):
    from .codex_tools import server_names
    allowed = server_names(allowed)
    if 'codex_apps' in allowed:
        raise CodexTurnRejected('mcp_tools')
    servers = config.get('mcp_servers')
    if servers is None:
        servers = {}
    if not isinstance(servers, dict) or any(not isinstance(v, dict) for v in servers.values()):
        raise CodexTurnRejected('mcp_tools')
    if set(allowed) - set(servers):
        raise CodexTurnRejected('mcp_server_removed')
    # External services are outside the selected folder's sandbox. Disable them
    # in this thread only, including app/plugin-provided servers (#255).
    result = {'mcp_servers': {name: {'enabled': name in allowed} for name in servers},
              'features': {'plugins': False, 'apps': bool(apps)}}
    if apps:
        from .codex_tools import app_overrides
        result['apps'] = app_overrides(config, apps)
    return result


def verify_codex_tools(connection, thread_id, allowed=()):
    result = connection.request('mcpServerStatus/list', {
        'threadId': thread_id, 'limit': 100, 'detail': 'toolsAndAuthOnly'})
    rows = result.get('data')
    # A partial inventory cannot prove isolation. Fail closed on older CLIs,
    # an unknown status, active tools, or an unexpectedly large inventory.
    if (not isinstance(rows, list) or len(rows) > 100
            or result.get('nextCursor') not in (None, '')
            or (result.get('nextCursor') is not None and type(result.get('nextCursor')) is not str)
            or any(not isinstance(row, dict) or not isinstance(row.get('tools'), dict)
                   or (row.get('name') not in allowed and
                       (row.get('runtimeStatus') != 'disabled' or row.get('tools') != {}))
                   or (row.get('name') in allowed and (row.get('pluginId') is not None
                       or row.get('runtimeStatus') not in ('notStarted', 'starting', 'connected',
                           'authenticationRequired', 'failed', 'cancelled', 'disabled')))
                   for row in rows)):
        raise CodexTurnRejected('mcp_tools')


@dataclass
class _Pending:
    ready: threading.Event = field(default_factory=threading.Event)
    result: dict | None = None
    error: CodexRpcError | None = None


class ReadOnlyCodexConnection:
    METHODS = frozenset({"account/read", "account/rateLimits/read", "thread/list", "thread/read", "config/read", "app/list", "app/installed",
                         "thread/turns/list", "thread/items/list", "model/list", "mcpServerStatus/list", "skills/list", "collaborationMode/list"})
    MAX_FRAME = 32 * 1024 * 1024
    MAX_REQUEST = 64 * 1024
    MAX_PENDING = 32
    MAX_EVENTS = 32

    def __init__(self, executable=None, *, timeout=REQUEST_SECONDS, start=None, initialize=True,
                 receive_events=False, receive_requests=False):
        if timeout <= 0:
            raise ValueError("Codex request timeout must be positive")
        if type(receive_events) is not bool:
            raise ValueError("Codex event selection must be boolean")
        if type(receive_requests) is not bool or (receive_requests and not receive_events):
            raise ValueError("Codex requests require an event consumer")
        self._receive_requests = receive_requests
        self._server_pending = {}
        self._receive_events = receive_events
        self._events = queue.Queue(maxsize=self.MAX_EVENTS)
        self._token_events = {}
        self._display_events = {}
        self._display_truncated = {}
        self._deferred_event = None
        self._retired_turns = {}
        self._timeout = timeout
        self._lock = threading.Lock()
        self._initialize_lock = threading.Lock()
        self._initialized = False
        self._pending: dict[int, _Pending] = {}
        self._next_id = 0
        self._closed = False
        self._failure = None
        self._cleanup_done = threading.Event()
        self._cleanup_failed = False
        self._outgoing = queue.Queue()
        self._process = (start or platform_paths.start_codex_server)(executable)
        self._reader = threading.Thread(target=self._read, daemon=True)
        self._writer = threading.Thread(target=self._write, daemon=True)
        if hasattr(self._process, "reader_thread"):
            # app-kit's CodexServerProcess waits for this reader before
            # closing the pipe it reads, rather than hang on its lock (#910).
            self._process.reader_thread = self._reader
        self._reader.start()
        self._writer.start()
        if initialize:
            self.initialize()

    @property
    def closed(self) -> bool:
        with self._lock:
            return self._closed

    def initialize(self):
        """Allow the owner to register this process before the handshake.

        Shutdown can then interrupt a blocked handshake instead of waiting
        until the constructor returns to learn which process it owns.
        """
        with self._initialize_lock:
            if self._initialized:
                return
            self._initialize()

    def _initialize(self):
        try:
            self._request("initialize", {"clientInfo": {"name": "thechatplace",
                           "title": "The Chat Place", "version": __version__},
                           "capabilities": {"experimentalApi": True}})
            self._enqueue({"method": "initialized", "params": {}})
            self._initialized = True
        except Exception:
            self.close()
            raise

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.close()

    def request(self, method: str, params: dict, *, on_sent=None) -> dict:
        if method not in self.METHODS:
            raise ValueError("Method is not supported by the read-only Codex connection")
        if not self._initialized:
            raise CodexNotSent("Codex's connection is not initialized yet. Try again in a moment.")
        return self._request(method, params, on_sent=on_sent)

    def pop_event(self):
        """Keep controls prompt, but flush final display data before completion."""
        with self._lock:
            if self._closed:
                raise getattr(self, '_failure', None) or CodexConnectionFailure('stream_closed')
            event = getattr(self, '_deferred_event', None)
            if event is None:
                try:
                    event = self._events.get_nowait()
                except queue.Empty:
                    pass
            displays = getattr(self, '_display_events', {})
            truncated = getattr(self, '_display_truncated', {})
            terminal = getattr(event, 'kind', None) == 'turn_completed'
            pair = (event.thread_id, event.turn_id) if terminal else None
            candidates = [k for k, pending in displays.items() if
                (event is None or terminal and k[:2] == pair or
                 isinstance(event, CodexEvent) and pending.sequence < event.sequence)]
            key = min(candidates, key=lambda k: displays[k].sequence) if candidates else None
            if key is not None:
                self._deferred_event = event
                return displays.pop(key)
            cut = next((k for k in truncated if pair is None or k == pair), None)
            if cut is not None and (event is None or terminal):
                self._deferred_event = event
                truncated.pop(cut)
                return CodexEvent('display_truncated', *cut)
            self._deferred_event = None
            if event is not None:
                return event
            pending = getattr(self, '_token_events', {})
            return pending.pop(next(iter(pending))) if pending else None

    def _display_event(self, event):
        # Presentation volume must never close a healthy inference stream.
        with self._lock:
            pending = self._display_events
            category = 'reply' if event.kind in ('text_delta', 'text_completed') else event.kind
            key = (event.thread_id, event.turn_id, event.item_id, category, event.part)
            previous = pending.get(key)
            if previous is not None and previous.tool:
                event = replace(event, tool=True)  # completed activity must retain its tool-start sound
            if event.kind in ('text_delta', 'reasoning_delta') and previous is not None:
                if previous.kind == 'text_completed':
                    return
                event = replace(event, text=_text(previous.text + event.text))
            if key not in pending and len(pending) >= 128:
                old = pending.pop(next(iter(pending)))
                cuts = self._display_truncated
                if len(cuts) >= 128:
                    cuts.pop(next(iter(cuts)))
                cuts[(old.thread_id, old.turn_id)] = True
            pending[key] = event

    def _prepare_event(self, event):
        return event

    def _bind_server_request(self, request):
        return request

    def _accept_server_request(self, request):
        return False  # read-only callers never receive executable approvals

    def respond_request(self, request, result, *, dispatch_guard=None):
        result = request.validate_answer(result)
        try:
            if result.get("decision") in (ACCEPT, ACCEPT_SESSION) or result.get("action") == ACCEPT:
                account = self.request("account/read", {"refreshToken": True})
                if not account_matches(self, account):
                    raise CodexRpcError("Codex approvals require ChatGPT sign-in")
            payload = self._encode({"id": request.request_id, "result": result})
        except Exception as error:
            raise CodexApprovalNotSent("Codex approval was not sent. Check the connection and ChatGPT sign-in.") from error
        from contextlib import nullcontext
        # Sign-in can take seconds. The caller's revocation lock covers only
        # the final check and enqueue, never the account/read round trip.
        with dispatch_guard() if dispatch_guard is not None else nullcontext():
            with self._lock:
                if self._closed or self._server_pending.get(request.request_id) is not request:
                    raise CodexApprovalNotSent("Codex request is no longer waiting")
                self._outgoing.put(payload)
                del self._server_pending[request.request_id]

    def _request(self, method, params, on_sent=None, on_written=None):
        """``on_sent``: called once the request is queued to go, so a caller
        can tell a failure before sending from one after (#634)."""
        if not isinstance(params, dict):
            raise ValueError("Codex request parameters must be an object")
        if method in ("turn/start", "turn/steer"):
            # Guard the wire boundary even when execution is added to METHODS.
            # Never cache this across turns or check a different connection:
            # sign-in/provider state can change while the server stays alive.
            try:
                account = self.request("account/read", {"refreshToken": True})
                if not account_matches(self, account):
                    raise CodexTurnRejected('chatgpt_required')
                self._verify_turn_route(params)
            except (CodexTurnRejected, CodexSteerRefused):
                raise
            except Exception as error:
                code = next((code for code, message in CodexTurnRejected.REASONS.items()
                             if type(error) is CodexRpcError and str(error) == message), 'preflight_failed')
                raise CodexTurnRejected(code) from None
        pending = _Pending()
        with self._lock:
            if self._closed:
                raise CodexRpcError("Codex connection closed")
            if len(self._pending) >= self.MAX_PENDING:
                raise CodexRpcError("Too many pending Codex requests")
            self._next_id += 1
            request_id = self._next_id
            try:
                payload = self._encode({"id": request_id, "method": method, "params": params})
            except ValueError:
                if method in ('turn/start', 'turn/steer'):
                    raise CodexTurnRejected('input_size') from None
                raise
            self._pending[request_id] = pending
            self._outgoing.put((payload, on_written) if on_written else payload)
        # Outside the lock, so a callback can't deadlock on it or leave the
        # request half-registered if it raises.
        if on_sent is not None:
            on_sent()
        # Account app discovery can spend longer fetching the remote catalog.
        # Keep the ordinary budget for chat/history requests on this connection.
        timeout = self._timeout * 3 if method == "app/list" else self._timeout
        if not pending.ready.wait(timeout):
            with self._lock:
                # Its late answer, if one comes, is dropped by _receive: an
                # id already sent that nothing waits for (#910).
                expired = self._pending.pop(request_id, None) is pending
            if expired:
                # Only an uncertain inference send can poison other turns.
                if method in ('turn/start', 'turn/steer'):
                    self._fail("Codex request timed out")
                    raise CodexConnectionFailure('request_timeout')
                raise CodexRequestTimeout()
        if pending.error:
            raise pending.error
        return pending.result

    def _allowed_codex_tools(self, thread_id):
        return ()

    def _verify_turn_route(self, params):
        """Reject alternate billing routes before any future turn is queued.

        Account type alone cannot establish the target thread's model provider.
        Inspect metadata without loading turns, then resolve configuration for
        its working directory. Production inference remains disabled; execution
        must also pin and validate the active start/resume configuration (#184).
        """
        thread_id = params.get("threadId")
        if not isinstance(thread_id, str) or not thread_id.strip():
            raise CodexRpcError("Codex turn requires a verified thread")
        result = self.request("thread/read", {"threadId": thread_id, "includeTurns": False})
        thread = result.get("thread")
        if (not isinstance(thread, dict) or thread.get("id") != thread_id
                or thread.get("modelProvider") != "openai"):
            raise CodexRpcError("Codex turns require the built-in OpenAI provider")
        cwd = params.get("cwd", thread.get("cwd"))
        if not isinstance(cwd, str) or not cwd.strip():
            raise CodexRpcError("Codex turn configuration is unavailable")
        result = self.request("config/read", {"cwd": cwd, "includeLayers": True})
        config = result.get("config")
        if not isinstance(config, dict):
            raise CodexRpcError("Codex turn configuration is unavailable")
        allowed = self._allowed_codex_tools(thread_id)
        external = tuple(n for n in allowed if not (n == "ccd_session_mgmt" and getattr(self, "session_tools", False)) and n != "codex_apps")
        codex_tool_overrides(config, external)  # selected servers must still be configured
        verify_codex_tools(self, thread_id, allowed)
        providers = config.get("model_providers", {})
        if not config_matches(self, config):
            # Reject rather than silently changing a user's configured route.
            # The older CLI allowed overriding built-in provider definitions.
            raise CodexRpcError("Codex turns require the default ChatGPT billing route")
        verify_codex_rule_layers(result)

    def _encode(self, message):
        payload = (json.dumps(message, ensure_ascii=False, allow_nan=False) + "\n").encode("utf-8")
        if len(payload) > self.MAX_REQUEST:
            raise ValueError("Codex request is too large")
        return payload

    def _enqueue(self, message):
        payload = self._encode(message)
        with self._lock:
            if self._closed:
                raise CodexRpcError("Codex connection closed")
            self._outgoing.put(payload)

    def _write(self):
        try:
            while (payload := self._outgoing.get()) is not None:
                callback = None
                if isinstance(payload, tuple):
                    payload, callback = payload
                self._process.stdin.write(payload)
                self._process.stdin.flush()
                if callback is not None:
                    callback()
        except (OSError, ValueError):
            self._fail("Codex connection write failed")

    def _read(self):
        try:
            while True:
                raw = self._process.stdout.readline(self.MAX_FRAME + 1)
                if not raw:
                    self._fail("Codex connection closed")
                    return
                if len(raw) > self.MAX_FRAME or not raw.endswith(b"\n"):
                    raise ValueError("Invalid frame")
                message = json.loads(raw.decode("utf-8"))
                self._receive(message)
        except (OSError, ValueError, TypeError, RecursionError):
            self._fail("Codex returned an invalid protocol message")

    def _receive(self, message):
        if not isinstance(message, dict):
            raise ValueError("Invalid protocol object")
        if "method" in message:
            if not isinstance(message["method"], str):
                raise ValueError("Unexpected server request")
            if "id" in message:
                if not self._receive_requests:
                    raise ValueError("Unexpected server request")
                try:
                    request = self._bind_server_request(decode_request(message["id"], message["method"], message.get("params")))
                except ValueError as error:
                    self._decline_unsupported_request(message, getattr(error, 'reason', ''))
                    return
                self._receive_server_request(request)
                return
            if self._receive_events:
                if self._receive_requests and message["method"] == "serverRequest/resolved":
                    event = decode_resolved(message.get("params"))
                    with self._lock:
                        request = self._server_pending.get(event.request_id)
                        if request is not None and request.thread_id != event.thread_id:
                            raise ValueError("Codex resolution belongs to another chat")
                        self._server_pending.pop(event.request_id, None)
                else:
                    event = decode_event(message["method"], message.get("params"))
                if event is not None:
                    if isinstance(event, CodexEvent):
                        event = self._prepare_event(event)
                        if getattr(self, 'billing_route', '') == 'api' and event.kind not in ('text_delta', 'reasoning_delta'):
                            from ..billing import scrub
                            event = replace(event, text=scrub(event.text),
                                            plan=tuple((scrub(text), status) for text, status in event.plan))
                        self._event_sequence = getattr(self, '_event_sequence', 0) + 1
                        event = replace(event, sequence=self._event_sequence)
                    if isinstance(event, CodexTokenUsageEvent):
                        # Optional counters are replaceable snapshots. Keep
                        # them out of the bounded approval/completion queue.
                        with self._lock:
                            key = (event.thread_id, event.turn_id)
                            pending = self._token_events
                            if key not in pending and len(pending) >= self.MAX_EVENTS:
                                pending.pop(next(iter(pending)))
                            pending[key] = event
                        return
                    if getattr(event, 'kind', None) == 'context_compacted':
                        with self._lock:
                            self._token_events.pop((event.thread_id, event.turn_id), None)
                    # Command stdout is read from completed history, not this
                    # runtime's reply/approval queue. Unconsumed output bursts
                    # must not crowd out Stop, approvals or completion (#247).
                    if getattr(event, 'kind', None) == 'tool_output_delta':
                        return
                    if getattr(event, 'kind', None) in ('text_delta', 'text_completed', 'activity', 'file_changes', 'plan_updated', 'reasoning_delta', 'reasoning_completed'):
                        self._display_event(event)
                        return
                    if getattr(event, "kind", None) == "turn_completed":
                        with self._lock:
                            self._server_pending = {key: request for key, request in self._server_pending.items()
                                if (request.thread_id, request.turn_id) != (event.thread_id, event.turn_id)}
                    try:
                        self._events.put_nowait(event)
                    except queue.Full:
                        # Losing a terminal event would leave a turn stuck or
                        # invite an unsafe retry. Disconnect for reconciliation.
                        raise ValueError("Codex event queue overflow") from None
            return
        request_id = message.get("id")
        if type(request_id) is not int or request_id <= 0:
            raise ValueError("Invalid response id")
        with self._lock:
            if self._closed:
                return
            pending = self._pending.get(request_id)
            if pending is None:
                # Ids only go up, so one already sent that nothing waits for
                # is a late reply to a timed-out request, and can't resurrect
                # it. Each is recognized by its id alone: a set of abandoned
                # ids, trimmed past 1024, once dropped the real answer of a
                # request still waiting (#910). As in app-kit's CodexAppServer.
                if request_id <= getattr(self, '_next_id', 0):
                    return
                raise ValueError("Unknown response id")
            if "error" in message and "result" not in message:
                pending.error = CodexRpcError("Codex request failed")
                # The JSON-RPC error code only, never the server's message:
                # a steer refused as an invalid request (-32600) is known
                # not to have been taken; anything else may have been (#239).
                details = message.get("error")
                code = details.get("code") if isinstance(details, dict) else None
                pending.error.rpc_code = code if type(code) is int else None
                # A yes or no from the message, which itself is never kept.
                said = details.get("message") if isinstance(details, dict) else None
                pending.error.unknown_method = code == -32601 or (
                    isinstance(said, str) and _UNKNOWN_METHOD.search(said) is not None)
                # Which thread it said doesn't exist, if that's what it said:
                # the id, which the request already had, and nothing else.
                missing = _MISSING_THREAD.fullmatch(said) if isinstance(said, str) else None
                pending.error.missing_thread = missing.group(1) if missing and code == -32600 else None
                # Which known sign-in refusal it was, if any: a code, not the text.
                pending.error.sign_in_refusal = next((name for name, pattern in _SIGN_IN_REFUSALS
                    if isinstance(said, str) and pattern.search(said[:4096])), None)
            elif "error" not in message and isinstance(message.get("result"), dict):
                pending.result = message["result"]
            else:
                raise ValueError("Invalid response")
            del self._pending[request_id]
            pending.ready.set()

    def _receive_server_request(self, request):
        if not self._accept_server_request(request):
            raise ValueError("Unowned Codex request")
        with self._lock:
            if ((request.thread_id, request.turn_id) in self._retired_turns or
                    (request.source_thread_id, request.source_turn_id) in self._retired_turns):
                self._outgoing.put(self._encode({'id': request.request_id, 'error': {
                    'code': -32600, 'message': 'This Codex turn has ended.'}}))
                return
            if (request.request_id in self._server_pending
                    or len(self._server_pending) >= self.MAX_EVENTS):
                raise ValueError("Codex request limit exceeded")
            self._server_pending[request.request_id] = request
            try:
                self._events.put_nowait(request)
            except queue.Full:
                raise ValueError("Codex request queue overflow") from None

    def forget_turn_requests(self, thread_id, turn_id):
        """Confirmed ended turns may not emit serverRequest/resolved."""
        with self._lock:
            if len(self._retired_turns) >= 128:
                self._retired_turns.pop(next(iter(self._retired_turns)))
            self._retired_turns[(thread_id, turn_id)] = True
            self._server_pending = {key: request for key, request in self._server_pending.items()
                if (request.thread_id, request.turn_id) != (thread_id, turn_id)}

    def _decline_unsupported_request(self, message, reason=''):
        identity = message['id']
        if (not (type(identity) is int or isinstance(identity, str))
                or isinstance(identity, str) and (not identity.strip() or len(identity) > 256)):
            raise ValueError('Invalid Codex request identity')
        # Error responses grant nothing. Do not echo params, command text or
        # an untrusted method name into logs or speech (#247).
        code = -32602 if message['method'] in (COMMAND, FILES, QUESTIONS) else -32601
        payload = self._encode({'id': identity, 'error': {
            'code': code, 'message': 'The Chat Place does not support this request or its permission scope.'}})
        with self._lock:
            if self._closed or identity in self._server_pending:
                raise ValueError('Duplicate or expired Codex request identity')
            self._outgoing.put(payload)
        try:
            kind = {COMMAND: 'command approval', FILES: 'file approval', QUESTIONS: 'question'}.get(message['method'], 'request')
            params = message.get('params')
            thread = params.get('threadId') if isinstance(params, dict) else None
            if not isinstance(thread, str) or not thread.strip() or len(thread) > 256:
                thread = ''  # unknown chat: every running chat hears about it
            self._events.put_nowait(CodexRequestDeclined(
                kind, reason if kind == 'command approval' else '', thread))
        except queue.Full:
            raise ValueError('Codex request notice queue overflow') from None

    def _fail(self, reason):
        with self._lock:
            if self._closed:
                return
            self._closed = True
            code = {'Codex request timed out': 'request_timeout',
                    'Codex connection closed': 'stream_closed',
                    'Codex connection write failed': 'write_failed',
                    'Codex unsupported server request': 'unsupported_request'}.get(reason, 'invalid_protocol')
            self._failure = CodexConnectionFailure(code)
            for pending in self._pending.values():
                pending.error = self._failure
                pending.ready.set()
            self._pending.clear()
            self._server_pending.clear()
            getattr(self, '_token_events', {}).clear()
            getattr(self, '_display_events', {}).clear()
            getattr(self, '_display_truncated', {}).clear()
            self._deferred_event = None
            self._outgoing.put(None)
        try:
            self._process.close()
        except Exception:  # noqa: BLE001 - redact cleanup failures too
            self._cleanup_failed = True
        finally:
            self._cleanup_done.set()

    def close(self):
        """Wait for process cleanup, including a failure on another worker."""
        self._fail("Codex connection closed")
        # The cleanup this waits for is app-kit's CodexServerProcess.close,
        # which can take about 25 seconds: a taskkill (10), two process waits
        # (5 each) and the reader's (5). Waiting only 10 would call a slow but
        # successful cleanup a failure; app-kit's own client waits the same (#910).
        if not self._cleanup_done.wait(codex_app_server.CLOSE_SECONDS) or self._cleanup_failed:
            raise CodexRpcError("Codex process cleanup failed")
