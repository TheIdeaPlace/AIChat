"""File, Connect to Computer (#171, prototype): another computer's chats,
read-only, over SSH.

One window: the computer to reach (a box remembering recent ones) and
Connect; that computer's chats; and the chosen chat's messages. Enter on a
chat reads it, Enter on a message reads it in full, Ctrl+C copies one, F5
lists the chats again.
Nothing here can change or send anything: the host on the other computer
answers only ``hello``, ``list_sessions`` and ``read_session``
(``remote_host.py``).

Every ssh and host call runs on a thread and comes back only through
``wx.CallAfter``. A connection belongs to the window: closing the window
closes it, and a connection that finishes starting after the window has
gone (or after another computer was chosen) is closed as soon as it's back.
"""
from __future__ import annotations

import threading
from typing import Any, Callable, List, Optional

import wx

from .. import remote_client
from ..remote_client import RemoteError
from ..transcript import ACTIVITY_KINDS, ChatMessage
from .a11y import set_accessible_name, set_empty_list_text
from .dialogs import press_focused_button_on_a_mac
from .sizes import dialog_size, dip

#: The most messages one Read asks for (the host allows 500).
READ_LIMIT = 200
TITLE = "Connect to Computer"

PROVIDER_NAMES = {"claude": "Claude", "codex": "Codex", "copilot": "Copilot"}


def chat_row(session: dict) -> str:
    """A chat's row: title, provider, kind and state, as the main list
    says them, and whether it can be read from here."""
    provider = str(session.get("provider") or "")
    parts = [str(session.get("title") or "Untitled"),
             PROVIDER_NAMES.get(provider, provider.capitalize()),
             str(session.get("kind") or ""), str(session.get("state") or "")]
    if session.get("archived"):
        parts.append("archived")
    if not session.get("readable"):
        parts.append("can't be read from here yet")
    return ", ".join(p for p in parts if p)


def to_messages(rows: List[dict]) -> List[ChatMessage]:
    """The host's messages as the app's own, so they read and copy as the
    main window's do. A message cut short on the other computer says so when
    read in full."""
    messages = []
    for index, row in enumerate(rows):
        if not isinstance(row, dict):
            continue
        message = ChatMessage(kind=str(row.get("kind") or "assistant"),
                              text=str(row.get("text") or ""),
                              timestamp=str(row.get("timestamp") or ""), key=str(index),
                              assistant_name=str(row.get("assistant") or "Claude"),
                              speaker=str(row.get("speaker") or ""))
        if row.get("cut"):
            message.detail = "(Cut short: the other computer sent only the start of this message.)"
        messages.append(message)
    return messages


class _Connection:
    """One computer's host, as long as it's wanted. Shared with the threads
    that use it; ``shutdown`` (from any thread) closes it once."""

    def __init__(self, host: str):
        self.host = host
        self.client: Any = None
        self.closed = False
        self.lock = threading.Lock()

    def adopt(self, client) -> bool:
        """Keep ``client``, started on a thread; False (and it's closed) if
        the connection was given up meanwhile."""
        with self.lock:
            if not self.closed:
                self.client = client
                return True
        _close_quietly(client)
        return False

    def current(self):
        with self.lock:
            return None if self.closed else self.client

    def shutdown(self) -> None:
        with self.lock:
            if self.closed:
                return
            self.closed = True
            client, self.client = self.client, None
        if client is not None:
            # Off the UI thread: closing waits for the host (and ssh) to end.
            threading.Thread(target=_close_quietly, args=(client,), name="remote-close",
                             daemon=True).start()

    def close_now(self) -> str:
        """From a worker thread, when the connection has failed: close it
        there and then, and return what ssh and the host wrote to stderr,
        which is only complete once the host has ended."""
        with self.lock:
            self.closed = True
            client, self.client = self.client, None
        if client is None:
            return ""
        _close_quietly(client)
        return str(getattr(client, "stderr_text", "") or "")


#: Errors that leave the connection working: the host refused one request.
def _ends_connection(error: BaseException) -> bool:
    """Anything but the host refusing one request by its id (not
    supported, an unknown chat, an internal error reading it) ends the
    connection: a timeout, the host ending, an answer out of step."""
    return not (isinstance(error, RemoteError) and error.answered)


class _Holder:
    conn: Optional[_Connection] = None


def _drop(holder: _Holder) -> None:
    """Give up the window's connection, if it has one: closed off the UI
    thread. Safe to call more than once."""
    conn, holder.conn = holder.conn, None
    if conn is not None:
        conn.shutdown()


def _close_quietly(client) -> None:
    try:
        client.close()
    except Exception:  # noqa: BLE001 - it's being given up either way
        pass


class RemoteComputerDialog(wx.Dialog):
    """``connect(host)`` starts a client (``remote_client.connect``; a fake
    in tests and the probe). ``say(text, window)`` announces;
    ``feedback(text, window)`` answers what you just did, without
    interrupting; ``read_message(message, window)`` shows one in full; ``copy(text)``
    copies; ``remember(host)`` keeps a computer that answered among the
    recent ones. ``host``: connect to it at once."""

    def __init__(self, parent, recent: List[str],
                 connect: Callable[[str], Any] = remote_client.connect,
                 say: Optional[Callable[[str, wx.Window], None]] = None,
                 read_message: Optional[Callable[[ChatMessage, wx.Window], None]] = None,
                 copy: Optional[Callable[[str], bool]] = None,
                 feedback: Optional[Callable[[str, wx.Window], None]] = None,
                 remember: Optional[Callable[[str], None]] = None,
                 host: str = ""):
        super().__init__(parent, title=TITLE, size=dialog_size(parent, 760, 600),
                         style=wx.DEFAULT_DIALOG_STYLE | wx.RESIZE_BORDER)
        self._connect = connect
        self._say = say
        self._feedback = feedback or say
        self._read_message = read_message
        self._copy = copy
        self._remember = remember
        #: The connection, in a holder of its own that outlives the window,
        #: so its closing can't depend on the window still being there.
        self._holder = _Holder()
        #: The computer as it named itself, once connected.
        self._computer = ""
        self._sessions: List[dict] = []
        self._messages: List[ChatMessage] = []
        self._shown: List[ChatMessage] = []
        self._chat_title = ""
        #: A request is out: another waits for it.
        self._busy = False
        self.show_activity = False
        #: The Computer box's list of recent computers is open.
        self._dropped_down = False

        sizer = wx.BoxSizer(wx.VERTICAL)
        row = wx.BoxSizer(wx.HORIZONTAL)
        row.Add(wx.StaticText(self, label="Com&puter:"), 0, wx.ALIGN_CENTER_VERTICAL | wx.RIGHT, 8)
        self.computer = wx.ComboBox(self, value=host or (recent[0] if recent else ""),
                                    choices=list(recent), style=wx.CB_DROPDOWN)
        set_accessible_name(self.computer, "Computer")
        row.Add(self.computer, 1, wx.ALIGN_CENTER_VERTICAL | wx.RIGHT, 8)
        self.connect_btn = wx.Button(self, label="&Connect")
        row.Add(self.connect_btn, 0, wx.ALIGN_CENTER_VERTICAL)
        sizer.Add(row, 0, wx.EXPAND | wx.ALL, 8)

        sizer.Add(wx.StaticText(self, label="C&hats:"), 0, wx.LEFT | wx.RIGHT, 8)
        self.chats = wx.ListBox(self, style=wx.LB_SINGLE)
        set_accessible_name(self.chats, "Chats")
        set_empty_list_text(self.chats, "Not connected")
        sizer.Add(self.chats, 1, wx.EXPAND | wx.LEFT | wx.RIGHT, 8)
        self.read_btn = wx.Button(self, label="&Read")
        sizer.Add(self.read_btn, 0, wx.ALL, 8)

        sizer.Add(wx.StaticText(self, label="&Messages:"), 0, wx.LEFT | wx.RIGHT, 8)
        self.messages = wx.ListBox(self, style=wx.LB_SINGLE)
        set_accessible_name(self.messages, "Messages")
        set_empty_list_text(self.messages, "No chat read")
        sizer.Add(self.messages, 1, wx.EXPAND | wx.LEFT | wx.RIGHT, 8)
        self.activity = wx.CheckBox(self, label="Show &tool activity")
        sizer.Add(self.activity, 0, wx.ALL, 8)

        bottom = wx.BoxSizer(wx.HORIZONTAL)
        bottom.Add(wx.StaticText(self, label="&Status:"), 0, wx.ALIGN_TOP | wx.RIGHT, 8)
        # A read-only box, so Tab reaches it and it can be read again; static
        # text is never read once it changes. Three lines: what to do after
        # a failure is a sentence or two (Settings' speech problem box too).
        self.status = wx.TextCtrl(self, value="Not connected.", size=dip(self, -1, 60),
                                  style=wx.TE_READONLY | wx.TE_MULTILINE | wx.TE_NO_VSCROLL)
        set_accessible_name(self.status, "Status", read_only_box=True)
        bottom.Add(self.status, 1, wx.EXPAND | wx.RIGHT, 8)
        bottom.Add(wx.Button(self, wx.ID_CANCEL, "C&lose"), 0, wx.ALIGN_BOTTOM)
        sizer.Add(bottom, 0, wx.EXPAND | wx.ALL, 8)
        self.SetSizer(sizer)
        self.SetEscapeId(wx.ID_CANCEL)

        self.connect_btn.Bind(wx.EVT_BUTTON, lambda e: self.connect())
        self.read_btn.Bind(wx.EVT_BUTTON, lambda e: self.read_selected_chat())
        self.chats.Bind(wx.EVT_LISTBOX_DCLICK, lambda e: self.read_selected_chat())
        self.chats.Bind(wx.EVT_LISTBOX, lambda e: self._update_buttons())
        self.messages.Bind(wx.EVT_LISTBOX_DCLICK, lambda e: self.read_selected_message())
        self.activity.Bind(wx.EVT_CHECKBOX, lambda e: self.set_activity(self.activity.GetValue()))
        self.Bind(wx.EVT_CHAR_HOOK, self._on_char_hook)
        self.computer.Bind(wx.EVT_COMBOBOX_DROPDOWN, lambda e: self._drop_down(e, True))
        self.computer.Bind(wx.EVT_COMBOBOX_CLOSEUP, lambda e: self._drop_down(e, False))
        # The connection is the window's: it's closed whichever way the
        # window goes (Destroy, below, or its parent taking it down). Not a
        # method, and not the window's attributes: by this event the window
        # itself may have gone. A window opened over this one (a message read
        # in full) sends its own destroy event up here, and a check by id let
        # it close the connection on Windows (CI), so it's told apart by its
        # class. Under GTK the event's object may not come back as this
        # class (SubagentChatDialog); then Destroy, above, is what closes it.
        holder = self._holder

        def on_destroy(event):
            if isinstance(event.GetEventObject(), RemoteComputerDialog):
                _drop(holder)
            event.Skip()
        self.Bind(wx.EVT_WINDOW_DESTROY, on_destroy)
        self._update_buttons()
        wx.CallAfter(lambda: self and self.computer.SetFocus())
        if host:
            wx.CallAfter(lambda: self and self.connect())

    def _drop_down(self, event, shown: bool) -> None:
        self._dropped_down = shown
        event.Skip()

    def Destroy(self):  # noqa: N802 - wx's name
        _drop(self._holder)
        return super().Destroy()

    # -- state ---------------------------------------------------------------

    @property
    def _conn(self) -> Optional[_Connection]:
        return self._holder.conn

    @_conn.setter
    def _conn(self, conn: Optional[_Connection]) -> None:
        self._holder.conn = conn

    @property
    def host(self) -> str:
        return self._conn.host if self._conn is not None else ""

    @property
    def connected(self) -> bool:
        return self._conn is not None and self._conn.current() is not None

    def _alive(self, conn: Optional[_Connection]) -> bool:
        """The window is still here, and ``conn`` is still its connection."""
        return bool(self) and not self.IsBeingDeleted() and conn is not None and conn is self._conn

    def _set_status(self, text: str, how: Optional[str] = "feedback") -> None:
        """Status shows ``text``, which is spoken: "feedback", the answer to
        what you just did, without cutting the screen reader off (said after
        focus has moved, so it follows what focus says); "say", news that
        interrupts (a failed or lost connection); None, not spoken."""
        self.status.SetValue(text)
        speak = self._say if how == "say" else self._feedback if how == "feedback" else None
        if speak is not None:
            speak(text, self)

    def _update_buttons(self) -> None:
        session = self._selected_session()
        self.read_btn.Enable(self.connected and session is not None and bool(session.get("readable")))

    def _drop_connection(self) -> None:
        _drop(self._holder)

    def _run(self, conn: _Connection, work: Callable[[], Any],
             done: Callable[[Any], None], failed: Callable[[BaseException, str], None],
             name: str) -> None:
        """``work()`` on a thread; ``done(result)`` or ``failed(error,
        stderr)`` back on the UI thread, only if the window and ``conn`` are
        both still current. A failure that ends the connection closes it
        here, on the thread, so ``stderr`` has all ssh said."""
        self._busy = True

        def thread():
            try:
                result = work()
            except Exception as exc:  # noqa: BLE001 - every failure is reported
                stderr = conn.close_now() if _ends_connection(exc) else ""
                wx.CallAfter(back, failed, exc, stderr)
                return
            wx.CallAfter(back, done, result)

        def back(callback, *args):
            if not self._alive(conn):
                return
            self._busy = False
            callback(*args)
        threading.Thread(target=thread, name=name, daemon=True).start()

    # -- connecting ----------------------------------------------------------

    def connect(self) -> None:
        host = self.computer.GetValue().strip()
        if not host:
            self._set_status("Type the name or address of the computer to connect to.")
            self.computer.SetFocus()
            return
        if not remote_client.valid_host(host):
            self._set_status(remote_client.explain(RemoteError("invalid_host", ""), host))
            self.computer.SetFocus()
            return
        self._drop_connection()
        conn = self._conn = _Connection(host)
        self._computer = ""
        self._sessions, self._messages, self._shown = [], [], []
        self._chat_title = ""
        self.chats.Set([])
        self.messages.Set([])
        self.SetTitle(f"{TITLE}: {host}")
        set_empty_list_text(self.chats, "Connecting")
        self._update_buttons()
        self._set_status(f"Connecting to {host}...")
        start = self._connect  # read here, not on the thread

        def work():
            client = start(host)
            if not conn.adopt(client):
                return None
            return client.hello(), client.list_sessions()

        def done(result):
            if result is None:
                return
            hello, sessions = result
            self._connected(conn, hello, sessions)

        def failed(error, stderr):
            self._drop_connection()
            set_empty_list_text(self.chats, "Not connected")
            self._update_buttons()
            self.computer.SetFocus()
            self._set_status(f"Couldn't connect to {host}. "
                             + remote_client.explain(error, host, stderr), how="say")
        self._run(conn, work, done, failed, "remote-connect")

    def _connected(self, conn: _Connection, hello: dict, sessions: List[dict]) -> None:
        name = str(hello.get("computer") or "") if isinstance(hello, dict) else ""
        self._computer = name or conn.host
        self.SetTitle(f"Chats on {self._computer}, read-only")
        self._show_sessions(sessions)
        if self._remember is not None:
            self._remember(conn.host)
            self._remember_in_box(conn.host)
        self.chats.SetFocus()
        self._set_status(f"Connected to {self._computer}: {self._count_chats()}")

    def _count_chats(self) -> str:
        count = len(self._sessions)
        return "no chats." if not count else "1 chat." if count == 1 else f"{count} chats."

    def _show_sessions(self, sessions: List[dict], keep_title: str = "") -> None:
        """The chats as listed now; ``keep_title``: the one to stay on."""
        self._sessions = [s for s in sessions if isinstance(s, dict)]
        set_empty_list_text(self.chats, "No chats")
        self.chats.Set([chat_row(s) for s in self._sessions])
        if self._sessions:
            titles = [s.get("title") for s in self._sessions]
            self.chats.SetSelection(titles.index(keep_title) if keep_title in titles else 0)
        self._update_buttons()

    def _remember_in_box(self, host: str) -> None:
        """The box's recent computers as they're now saved."""
        value = self.computer.GetValue()
        self.computer.Set(remote_client.remember(list(self.computer.GetStrings()), host))
        self.computer.SetValue(value)

    def _lost(self, error: BaseException, stderr: str) -> None:
        host = self.host
        self._drop_connection()
        # Its chats can't be read now: not left to arrow through.
        self.SetTitle(f"{TITLE}: {host}, not connected")
        self._sessions = []
        self.chats.Set([])
        set_empty_list_text(self.chats, "Not connected")
        self._update_buttons()
        self._set_status(f"Lost the connection to {host}. "
                         + remote_client.explain(error, host, stderr)
                         + " Connect again to carry on.", how="say")

    def refresh(self) -> None:
        """F5: list the chats again over the same connection, staying on the
        one you were on (by title: each listing gives new ids)."""
        conn = self._conn
        client = conn.current() if conn is not None else None
        if client is None:
            self._set_status("Not connected. Connect first.")
            return
        if self._busy:
            self._set_status(f"Still waiting for {conn.host}.")
            return
        session = self._selected_session()
        keep = str(session.get("title") or "") if session else ""

        def done(sessions):
            self._show_sessions(sessions, keep)
            self._set_status(f"Listed again: {self._count_chats()}")

        def failed(error, stderr):
            if _ends_connection(error):
                self._lost(error, stderr)
            else:
                self._set_status("Couldn't list the chats again. "
                                 + remote_client.explain(error, conn.host))
        self._run(conn, client.list_sessions, done, failed, "remote-list")

    # -- reading -------------------------------------------------------------

    def _selected_session(self) -> Optional[dict]:
        index = self.chats.GetSelection()
        return self._sessions[index] if 0 <= index < len(self._sessions) else None

    def read_selected_chat(self) -> None:
        session = self._selected_session()
        conn = self._conn
        client = conn.current() if conn is not None else None
        if client is None:
            self._set_status("Not connected. Connect first.")
            return
        if session is None:
            self._set_status("No chat selected.")
            return
        if not session.get("readable"):
            self._set_status(f"{session.get('title') or 'That chat'} can't be read from another "
                             "computer yet: only Claude chats can.")
            return
        if self._busy:
            self._set_status(f"Still waiting for {conn.host}.")
            return
        title = str(session.get("title") or "Untitled")
        self._set_status(f"Reading {title}...", how=None)

        def done(result):
            self._chat_read(title, result)

        def failed(error, stderr):
            if not _ends_connection(error):
                self._set_status(f"Couldn't read {title}. " + remote_client.explain(error, conn.host))
            else:
                self._lost(error, stderr)
        self._run(conn, lambda: client.read_session(str(session.get("id")), limit=READ_LIMIT),
                  done, failed, "remote-read")

    def _chat_read(self, title: str, result: dict) -> None:
        rows = result.get("messages") if isinstance(result, dict) else None
        self._messages = to_messages(rows if isinstance(rows, list) else [])
        self._chat_title = title
        self._fill_messages()
        omitted = result.get("omitted", 0) if isinstance(result, dict) else 0
        total = result.get("total", len(self._messages)) if isinstance(result, dict) else 0
        shown = len(self._shown)
        text = f"{title}: " + ("no messages." if not shown else
                               "1 message." if shown == 1 else f"{shown} messages.")
        if isinstance(omitted, int) and omitted > 0:
            text += f" Only the newest {len(self._messages)} of its {total} were sent."
        self.messages.SetFocus()
        self._set_status(text)

    def _visible(self) -> List[ChatMessage]:
        if self.show_activity:
            return list(self._messages)
        return [m for m in self._messages if m.kind not in ACTIVITY_KINDS]

    def _fill_messages(self, keep: Optional[ChatMessage] = None) -> None:
        self._shown = self._visible()
        set_empty_list_text(self.messages, "No messages" if self._chat_title else "No chat read")
        self.messages.Set([m.list_line() for m in self._shown])
        if not self._shown:
            return
        index = len(self._shown) - 1
        if keep is not None:
            at = next((i for i, m in enumerate(self._shown) if int(m.key) >= int(keep.key)), None)
            index = at if at is not None else index
        self.messages.SetSelection(index)

    def selected_message(self) -> Optional[ChatMessage]:
        index = self.messages.GetSelection()
        return self._shown[index] if 0 <= index < len(self._shown) else None

    def read_selected_message(self) -> None:
        message = self.selected_message()
        if message is None:
            self._set_status("No message selected.")
            return
        if self._read_message is not None:
            self._read_message(message, self)
        if self:
            self.messages.SetFocus()

    def copy_selected_message(self) -> None:
        message = self.selected_message()
        if message is None:
            self._set_status("No message selected.")
            return
        copied = self._copy is not None and self._copy(message.copy_text())
        self._set_status("Message copied." if copied else "Couldn't open the clipboard.")

    def set_activity(self, show: bool) -> None:
        self.show_activity = show
        if self.activity.GetValue() != show:
            self.activity.SetValue(show)
        keep = self.selected_message()
        self._fill_messages(keep)

    # -- keys ----------------------------------------------------------------

    def _on_char_hook(self, event):
        key = event.GetKeyCode()
        enter = key in (wx.WXK_RETURN, wx.WXK_NUMPAD_ENTER) and not event.HasAnyModifiers()
        focus = wx.Window.FindFocus()
        # Here, not in each control's own handler: Windows gives a list
        # box's Enter to the dialog first (as in SubagentChatDialog).
        if enter and focus is self.chats:
            self.read_selected_chat()
            return
        if enter and focus is self.messages:
            self.read_selected_message()
            return
        if enter and focus is not None and (focus is self.computer
                                            or focus.GetParent() is self.computer):
            if self._dropped_down:
                event.Skip()  # Enter picks from the open list, as usual
                return
            self.connect()
            return
        if key == wx.WXK_F5 and not event.HasAnyModifiers():
            self.refresh()
            return
        if (focus is self.messages and key == ord("C") and event.ControlDown()
                and not event.AltDown() and not event.ShiftDown()):
            self.copy_selected_message()
            return
        if press_focused_button_on_a_mac(event):
            return
        event.Skip()
